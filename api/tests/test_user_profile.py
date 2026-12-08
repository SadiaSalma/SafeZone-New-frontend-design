"""
Tests for the admin's user profile and messages (8 Dec 2026, admin/profile.py):
the admin sees one person's details, NID (last 4 only), every report with its GD and GD copy photos,
and can message them (inbox + notification, SMS optional). Only admins can do this.
"""
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.config import settings
from app.db import database_status, get_db
from app.main import app
from app.modules.alerts import sms
from app.modules.areas.service import load_area_file
from app.modules.reports.service import seed_gd_formats
from app.security import hash_nid, hash_password
from app.setup_db import apply_schema

pytestmark = pytest.mark.skipif(
    not database_status()["ok"],
    reason="Database not running. Start it: Terminal -> Run Task -> 'SafeZone: start database'",
)
SAFE = {"X-SafeZone": "1"}
DHAKA = timezone(timedelta(hours=6))
RAMNA = (23.7457, 90.4047)


@pytest.fixture(scope="module", autouse=True)
def db():
    database = get_db()
    assert database.name == "safezone_test"
    database.client.drop_database(database.name)
    apply_schema(database)
    load_area_file(database)
    seed_gd_formats(database)
    yield database
    database.client.drop_database(database.name)


@pytest.fixture(autouse=True)
def fresh_limits(db):
    db.rate_counters.delete_many({})
    db.login_attempts.delete_many({})


_n = iter(range(100, 999))


def person(db, role, verified=True):
    n = next(_n)
    phone = f"+8801799700{n:03d}"
    user = {"name_en": f"{role.title()} {n}", "phone": phone, "password_hash": hash_password("pass-1234"), "role": role,
            "status": "active", "failed_logins": 0, "locked_until": None, "created_at": datetime.now(timezone.utc),
            "phone_verified_at": datetime.now(timezone.utc) if verified else None}
    if role == "victim":
        user |= {"nid_hash": hash_nid(f"1990888444{n:03d}"), "nid_last4": f"4{n}",
                 "nid_added_at": datetime.now(timezone.utc)}
    uid = db.users.insert_one(user).inserted_id
    browser = TestClient(app)
    assert browser.post("/api/v1/auth/login", json={"phone": phone, "password": "pass-1234"}, headers=SAFE).status_code == 200
    return browser, uid, phone


def new_report(victim, number):
    theft = datetime.now(DHAKA) - timedelta(hours=2)
    answer = victim.post("/api/v1/reports", headers=SAFE, json={
        "theft_type": "phone_snatching", "occurred_at": theft.isoformat(), "lat": RAMNA[0], "lng": RAMNA[1],
        "landmark": "Shishu Park gate", "gd": {"type": "GD", "number": number, "date": theft.date().isoformat(),
                                                 "police_station": "ramna-model-ps"}})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def test_admin_sees_the_whole_profile(db):
    admin, _, _ = person(db, "admin")
    victim, victim_id, phone = person(db, "victim")
    report_id = new_report(victim, "4411")
    db.report_photos.insert_one({"report_id": ObjectId(report_id), "user_id": victim_id, "kind": "gd_copy",
                                 "storage_key": "test/gd.jpg", "size_bytes": 10, "created_at": datetime.now(timezone.utc)})

    answer = admin.get(f"/api/v1/admin/users/{victim_id}/profile")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    user = body["user"]
    assert user["phone"] == phone and user["role"] == "victim" and user["created_at"]
    assert user["phone_verified_at"] and user["last_login_at"]  # they logged in above
    assert user["nid"]["added"] and len(user["nid"]["last4"]) == 4 and "nid_hash" not in str(body)  # never the scrambled NID
    assert body["report_counts"] == {"PENDING_REVIEW": 1}
    report = body["reports"][0]
    assert report["id"] == report_id and report["theft_en"] == "Phone snatching" and report["thana"]["name_en"] == "Ramna"
    assert report["gd"]["type"] == "GD" and report["gd"]["number"] == "4411" and report["gd"]["police_station"]
    assert report["landmark"] == "Shishu Park gate"
    assert len(report["gd_copies"]) == 1 and report["gd_copies"][0]["url"].startswith(f"/api/v1/review/{report_id}/photos/")


def test_only_admins_see_profiles_and_send_messages(db):
    verifier, _, _ = person(db, "verifier")
    victim, victim_id, _ = person(db, "victim")
    assert verifier.get(f"/api/v1/admin/users/{victim_id}/profile").status_code == 403
    assert victim.get(f"/api/v1/admin/users/{victim_id}/profile").status_code == 403
    assert verifier.post(f"/api/v1/admin/users/{victim_id}/messages", json={"text": "Hi"}, headers=SAFE).status_code == 403
    admin, _, _ = person(db, "admin")
    assert admin.get(f"/api/v1/admin/users/{ObjectId()}/profile").status_code == 404


def test_a_message_reaches_the_inbox_and_can_be_read(db):
    admin, admin_id, _ = person(db, "admin")
    victim, victim_id, _ = person(db, "victim")
    answer = admin.post(f"/api/v1/admin/users/{victim_id}/messages", headers=SAFE,
                        json={"text": "  Please upload a clearer   photo of your GD copy. "})
    assert answer.status_code == 201, answer.text
    assert answer.json()["text"] == "Please upload a clearer photo of your GD copy." and answer.json()["sms"] == "off"

    inbox = victim.get("/api/v1/me/messages").json()
    assert inbox["unread"] == 1 and inbox["messages"][0]["text"].startswith("Please upload")
    assert inbox["messages"][0]["from"] == "SafeZone"  # the person never sees which admin wrote it
    assert victim.post("/api/v1/me/messages/read", headers=SAFE).json() == {"unread": 0}
    assert victim.get("/api/v1/me/messages").json()["unread"] == 0

    history = admin.get(f"/api/v1/admin/users/{victim_id}/profile").json()["messages"]
    assert history[0]["text"].startswith("Please upload") and history[0]["read_at"]  # the admin sees it was read
    entry = db.audit_logs.find_one({"action": "user.message", "entity_id": victim_id})
    assert entry["actor_id"] == admin_id and "Please" not in str(entry)  # who and when, never the text


def test_empty_or_too_long_messages_are_refused(db):
    admin, _, _ = person(db, "admin")
    _, victim_id, _ = person(db, "victim")
    assert admin.post(f"/api/v1/admin/users/{victim_id}/messages", json={"text": "   "}, headers=SAFE).status_code == 422
    assert admin.post(f"/api/v1/admin/users/{victim_id}/messages", json={"text": "x" * 501}, headers=SAFE).status_code == 422


class FakeTextbee:
    def __init__(self):
        self.calls = []

    def __call__(self, url, json=None, headers=None, timeout=None):
        import httpx
        self.calls.append(json)
        return httpx.Response(201, json={"data": {"smsBatchId": "b-1"}})


def test_sms_only_to_a_confirmed_number(db, monkeypatch):
    phone = FakeTextbee()
    monkeypatch.setattr(sms.httpx, "post", phone)
    monkeypatch.setattr(settings, "sms_alerts", True)
    monkeypatch.setattr(settings, "sms_alert_gateway", "textbee")
    monkeypatch.setattr(settings, "textbee_api_key", "test-key")
    admin, _, _ = person(db, "admin")
    _, victim_id, victim_phone = person(db, "victim")
    sent = admin.post(f"/api/v1/admin/users/{victim_id}/messages", json={"text": "Your report is verified.", "sms": True},
                      headers=SAFE).json()
    assert sent["sms"] == "sent"
    assert phone.calls == [{"recipients": [victim_phone], "message": "SafeZone: Your report is verified."}]

    _, unconfirmed_id, _ = person(db, "victim", verified=False)
    answer = admin.post(f"/api/v1/admin/users/{unconfirmed_id}/messages", json={"text": "Hello", "sms": True}, headers=SAFE)
    assert answer.json()["sms"] == "no_number" and len(phone.calls) == 1  # saved in the inbox, but no SMS

    monkeypatch.setattr(settings, "textbee_api_key", "")
    assert admin.post(f"/api/v1/admin/users/{victim_id}/messages", json={"text": "Hi", "sms": True},
                      headers=SAFE).json()["sms"] == "not_set_up"
