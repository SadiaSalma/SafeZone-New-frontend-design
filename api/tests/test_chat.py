"""
Tests for the AI help chatbot. No internet and no real Google key: httpx.post is replaced by a fake that
records what WOULD have been sent to Google and returns a Gemini-shaped answer.
"""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db import database_status, get_db
from app.main import app
from app.modules.chat import service
from app.modules.chat.privacy import mask_private

pytestmark = pytest.mark.skipif(
    not database_status()["ok"],
    reason="Database not running. Start it: Terminal -> Run Task -> 'SafeZone: start database'",
)
SAFE = {"X-SafeZone": "1"}


# ---------- the privacy filter (no database needed, but kept in this file) ----------

def test_mask_phone_nid_email_gd():
    text, removed = mask_private("my phone 01712-345678 was taken, NID 19901234567890123, mail a.b@x.com, GD no. 845")
    assert "01712" not in text and "1990123" not in text and "a.b@x.com" not in text and "845" not in text
    assert text.count("[number removed]") == 2 and "[email removed]" in text and "[GD number removed]" in text
    assert removed == ["email", "gd_number", "phone"]


def test_mask_bangla_digits_and_keeps_normal_text():
    text, removed = mask_private("আমার ফোন নম্বর ০১৭১২৩৪৫৬৭৮, জিডি নং ১২৩। মিরপুর ১০ এ ছিনতাই হয়েছে")
    assert "০১৭১২৩৪৫৬৭৮" not in text and "১২৩।" not in text
    assert "মিরপুর ১০ এ ছিনতাই হয়েছে" in text  # short numbers (Mirpur 10) stay
    assert removed == ["gd_number", "phone"]
    assert mask_private("My bag was snatched near Road 5, Dhanmondi at 9 pm") == \
        ("My bag was snatched near Road 5, Dhanmondi at 9 pm", [])


def test_mask_overlap_counts_once():
    text, _ = mask_private("GD 1234567890 filed")
    assert "1234567890" not in text and text.count("removed") == 1


# ---------- the endpoint ----------

class FakeGoogle:
    def __init__(self, status=200, answer="Call 999 if you are in danger."):
        self.status, self.answer, self.sent = status, answer, []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.sent.append({"url": url, "headers": headers, "json": json})
        body = {"candidates": [{"content": {"parts": [{"text": self.answer}]}}]} if self.status == 200 else \
            {"error": {"status": "RESOURCE_EXHAUSTED"}}
        return httpx.Response(self.status, json=body, request=httpx.Request("POST", url))


@pytest.fixture
def client(monkeypatch):
    get_db()["rate_counters"].delete_many({"key": {"$regex": "^chat:"}})
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    with TestClient(app) as c:
        yield c
    get_db()["rate_counters"].delete_many({"key": {"$regex": "^chat:"}})


def test_status_and_not_configured(client, monkeypatch):
    assert client.get("/api/v1/chat/status").json()["enabled"] is True
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert client.get("/api/v1/chat/status").json() == {"enabled": False, "model": None}
    r = client.post("/api/v1/chat", json={"message": "hi"}, headers=SAFE)
    assert r.status_code == 503 and r.json()["error"]["code"] == "chat_not_configured"


def test_chat_sends_masked_text_and_returns_reply(client, monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(service.httpx, "post", fake)
    r = client.post("/api/v1/chat", headers=SAFE, json={
        "message": "My phone 01712345678 was snatched in Farmgate. What now?", "lang": "en",
        "history": [{"role": "model", "text": "Hello! How can I help?"},  # a greeting first is dropped
                    {"role": "user", "text": "hi, I am 01899999999"}, {"role": "model", "text": "Hi!"}]})
    assert r.status_code == 200
    assert r.json() == {"reply": "Call 999 if you are in danger.", "removed": ["phone"]}

    sent = fake.sent[0]
    assert sent["url"].endswith(f"/models/{settings.gemini_model}:generateContent")
    assert sent["headers"]["x-goog-api-key"] == "test-key"
    turns = sent["json"]["contents"]
    assert [t["role"] for t in turns] == ["user", "model", "user"]
    everything = str(sent["json"])
    assert "01712345678" not in everything and "01899999999" not in everything
    assert "SafeZone" in sent["json"]["system_instruction"]["parts"][0]["text"]


def test_chat_needs_csrf_header_and_checks_input(client, monkeypatch):
    monkeypatch.setattr(service.httpx, "post", FakeGoogle())
    assert client.post("/api/v1/chat", json={"message": "hi"}).status_code == 403
    assert client.post("/api/v1/chat", json={"message": ""}, headers=SAFE).status_code == 422
    assert client.post("/api/v1/chat", json={"message": "x" * 1001}, headers=SAFE).status_code == 422
    too_long = [{"role": "user", "text": "a"}] * 11
    assert client.post("/api/v1/chat", json={"message": "hi", "history": too_long}, headers=SAFE).status_code == 422


def test_google_limit_and_errors(client, monkeypatch):
    monkeypatch.setattr(service.httpx, "post", FakeGoogle(status=429))
    r = client.post("/api/v1/chat", json={"message": "hi"}, headers=SAFE)
    assert r.status_code == 503 and r.json()["error"]["code"] == "chat_busy"

    monkeypatch.setattr(service.httpx, "post", FakeGoogle(answer=""))  # blocked by Google's safety filter
    r = client.post("/api/v1/chat", json={"message": "hi"}, headers=SAFE)
    assert r.status_code == 422 and r.json()["error"]["code"] == "chat_no_answer"

    def offline(*a, **k):
        raise httpx.ConnectError("no internet")
    monkeypatch.setattr(service.httpx, "post", offline)
    r = client.post("/api/v1/chat", json={"message": "hi"}, headers=SAFE)
    assert r.status_code == 502 and r.json()["error"]["code"] == "chat_failed"


def test_rate_limit_per_computer(client, monkeypatch):
    monkeypatch.setattr(service.httpx, "post", FakeGoogle())
    monkeypatch.setattr(settings, "chat_per_hour_per_ip", 2)
    codes = [client.post("/api/v1/chat", json={"message": "hi"}, headers=SAFE).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert not list(get_db()["chats"].find())  # nothing about the chat is stored
