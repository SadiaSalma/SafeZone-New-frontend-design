"""
Tests for choosing how alerts arrive, and the admin's "Send alert":
  - a logged-in user picks areas for alerts by SMS (PUT /api/v1/push/sms), only with a verified number;
  - when an alert is sent, those users get an SMS in their language (at most sms_follower_max per alert);
  - an admin's approval does not send the alert; the admin presses "Send alert" afterwards.
No real SMS is sent: the SMS phone is replaced by FakePhone.
"""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.config import settings
from app.db import database_status, get_db
from app.main import app
from app.modules.alerts import sender, sms
from app.modules.areas.service import load_area_file
from app.modules.reports.service import seed_gd_formats
from app.modules.simulator.network import build_network
from app.security import hash_nid, hash_password
from app.setup_db import apply_schema
from helpers import admin_sends_alert  # a verifier verifies, an admin sends (8 Dec 2026)

pytestmark = pytest.mark.skipif(
    not database_status()["ok"],
    reason="Database not running. Start it: Terminal -> Run Task -> 'SafeZone: start database'",
)
SAFE = {"X-SafeZone": "1"}
DHAKA = timezone(timedelta(hours=6))


class FakePhone:
    """Stands in for the SMSGate app: remembers every request."""

    def __init__(self):
        self.calls: list[dict] = []

    def __call__(self, url, json=None, auth=None, timeout=None):
        self.calls.append(json)
        return httpx.Response(202, json={"id": f"msg-{len(self.calls)}"})

    def numbers(self) -> list[str]:
        return [n for call in self.calls for n in call["phoneNumbers"]]


@pytest.fixture(scope="module", autouse=True)
def db():
    database = get_db()
    assert database.name == "safezone_test"
    database.client.drop_database(database.name)
    apply_schema(database)
    load_area_file(database)
    seed_gd_formats(database)
    build_network(database, phones=200, seed=5)
    yield database
    database.client.drop_database(database.name)


@pytest.fixture(autouse=True)
def phone(db, monkeypatch, tmp_path):
    for name in ("reports", "alerts", "virtual_inbox", "alert_deliveries", "sms_follows", "rate_counters", "decisions"):
        db[name].delete_many({})
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(settings, "sms_alerts", True)
    monkeypatch.setattr(settings, "smsgate_url", "http://10.0.0.5:8080/message")
    monkeypatch.setattr(settings, "smsgate_user", "sms")
    monkeypatch.setattr(settings, "smsgate_password", "secret")
    monkeypatch.setattr(settings, "sms_alert_numbers", "01712345678")
    monkeypatch.setattr(settings, "sms_follower_max", 50)
    fake = FakePhone()
    monkeypatch.setattr(sms.httpx, "post", fake)
    return fake


_n = iter(range(100, 999))


def account(db, role="victim", verified=True, status="active"):
    n = next(_n)
    phone = f"+8801799200{n:03d}"
    now = datetime.now(timezone.utc)
    user = {"name_en": "Choice Tester", "phone": phone, "password_hash": hash_password("pass-1234"), "role": role,
            "status": "active", "failed_logins": 0, "locked_until": None, "created_at": now,
            "phone_verified_at": now if verified else None}
    if role == "victim":
        user |= {"nid_hash": hash_nid(f"1990343434{n:03d}"), "nid_last4": f"3{n}"}
    db.users.insert_one(user)
    browser = TestClient(app)
    assert browser.post("/api/v1/auth/login", json={"phone": phone, "password": "pass-1234"}, headers=SAFE).status_code == 200
    if status != "active":
        db.users.update_one({"phone": phone}, {"$set": {"status": status}})
    browser.phone = phone
    return browser


def choose_sms(browser, areas, lang="en"):
    return browser.put("/api/v1/push/sms", headers=SAFE, json={"areas": areas, "lang": lang})


def ramna_report(db) -> str:
    theft = datetime.now(DHAKA) - timedelta(hours=1)
    answer = account(db).post("/api/v1/reports", headers=SAFE, json={
        "theft_type": "bag_snatching", "occurred_at": theft.isoformat(), "lat": 23.7457, "lng": 90.4047,
        "gd": {"type": "GD", "number": str(next(_n)), "date": theft.date().isoformat(), "police_station": "ramna-model-ps"}})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def approve(staff, report_id):
    staff.post(f"/api/v1/review/{report_id}/claim", headers=SAFE)
    return staff.post(f"/api/v1/review/{report_id}/approve", json={}, headers=SAFE)


# ---------------------------------------------------------------- choosing SMS alerts
def test_choosing_sms_areas_needs_a_login_and_a_verified_number(db):
    assert TestClient(app).put("/api/v1/push/sms", headers=SAFE, json={"areas": ["ramna"]}).status_code == 401
    unverified = account(db, verified=False)
    answer = choose_sms(unverified, ["ramna"])
    assert answer.status_code == 409 and answer.json()["error"]["code"] == "phone_not_verified"

    user = account(db)
    answer = choose_sms(user, ["ramna", "gulshan"], "bn")
    assert answer.status_code == 200
    assert {a["code"] for a in answer.json()["areas"]} == {"ramna", "gulshan"} and answer.json()["lang"] == "bn"
    assert answer.json()["phone_verified"] is True and "phone_masked" in answer.json()
    assert user.get("/api/v1/push/sms").json()["lang"] == "bn"
    choose_sms(user, ["ramna"])  # changed, not doubled
    assert db.sms_follows.count_documents({}) == 1
    assert choose_sms(user, ["atlantis"]).status_code == 422
    assert choose_sms(user, [f"dcc-w{i:02d}" for i in range(1, 12)]).status_code == 422  # more than 10
    assert choose_sms(user, []).json()["areas"] == []  # stop
    assert db.sms_follows.count_documents({}) == 0


def test_people_who_chose_sms_for_the_area_get_it_in_their_language(db, phone):
    english, bangla = account(db), account(db)
    choose_sms(english, ["ramna"])
    choose_sms(bangla, ["ramna"], "bn")
    choose_sms(account(db), ["gulshan"])  # another area: nothing
    banned = account(db)
    choose_sms(banned, ["ramna"])
    db.users.update_one({"phone": banned.phone}, {"$set": {"status": "suspended"}})  # banned later: nothing

    report_id = ramna_report(db)
    assert approve(account(db, "verifier"), report_id).json()["alert"] == "not_sent"  # a verifier only verifies
    admin_sends_alert(report_id)  # the admin approves: the alert goes out
    sender.run_once()

    assert sorted(phone.numbers()) == sorted(["+8801712345678", english.phone, bangla.phone])
    texts = {n: call["textMessage"]["text"] for call in phone.calls for n in call["phoneNumbers"]}
    alert = db.alerts.find_one({"report_id": ObjectId(report_id)})
    assert texts[english.phone] == alert["text_en"] and texts[bangla.phone] == alert["text_bn"]
    assert alert["sms_sent"] == 3
    sender.deliver(alert)  # the job running again never texts anyone twice
    assert len(phone.numbers()) == 3


def test_at_most_the_limit_per_alert(db, phone, monkeypatch):
    monkeypatch.setattr(settings, "sms_follower_max", 2)
    for _ in range(3):
        choose_sms(account(db), ["ramna"])
    report_id = ramna_report(db)
    approve(account(db, "verifier"), report_id)
    admin_sends_alert(report_id)
    sender.run_once()
    assert len(phone.numbers()) == 1 + 2  # the test number + 2 followers


# ---------------------------------------------------------------- the admin's "Send alert"
def test_admin_approval_waits_for_send_alert(db, phone):
    admin, verifier = account(db, "admin"), account(db, "verifier")
    report_id = ramna_report(db)
    answer = approve(admin, report_id)
    assert answer.status_code == 200 and answer.json() == {"status": "VERIFIED", "alert": "not_sent"}
    assert db.alerts.count_documents({}) == 0
    row = next(r for r in admin.get("/api/v1/admin/reports").json()["reports"] if r["id"] == report_id)
    assert row["status"] == "VERIFIED" and row["alert"] is None

    assert verifier.post(f"/api/v1/admin/reports/{report_id}/send-alert", json={}, headers=SAFE).status_code == 403
    answer = admin.post(f"/api/v1/admin/reports/{report_id}/send-alert", json={}, headers=SAFE)
    assert answer.status_code == 200 and answer.json()["alert"] == "queued"
    again = admin.post(f"/api/v1/admin/reports/{report_id}/send-alert", json={}, headers=SAFE)
    assert again.status_code == 409 and again.json()["error"]["code"] == "alert_exists"

    sender.run_once()
    assert db.reports.find_one({"_id": ObjectId(report_id)})["status"] == "ALERTED"
    assert db.alerts.find_one({"report_id": ObjectId(report_id)})["phones"] > 0
    timeline = admin.get(f"/api/v1/review/{report_id}").json()["timeline"]
    assert any(line["text"] == "Alert sent by an admin" for line in timeline)


def test_send_alert_checks_the_text_and_the_report(db):
    admin = account(db, "admin")
    report_id = ramna_report(db)
    waiting = admin.post(f"/api/v1/admin/reports/{report_id}/send-alert", json={}, headers=SAFE)
    assert waiting.status_code == 409 and waiting.json()["error"]["code"] == "not_verified"  # not approved yet
    approve(admin, report_id)
    leaky = admin.post(f"/api/v1/admin/reports/{report_id}/send-alert", headers=SAFE,
                       json={"text_en": "Bag snatched near Ramna. Call 01712345678.", "text_bn": "সতর্ক থাকুন।"})
    assert leaky.status_code == 422 and leaky.json()["error"]["code"] == "alert_privacy"
    assert db.alerts.count_documents({}) == 0
    edited = admin.post(f"/api/v1/admin/reports/{report_id}/send-alert", headers=SAFE,
                        json={"text_en": "Bag snatching near Ramna Park this evening. Keep bags close.", "text_bn": "সতর্ক থাকুন।"})
    assert edited.status_code == 200
    assert db.alerts.find_one({})["text_en"].startswith("Bag snatching near Ramna Park")
