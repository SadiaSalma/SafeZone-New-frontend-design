"""
Tests for the admin's "Send alert" screens (8 Dec 2026):
  - GET  /api/v1/admin/reports/{id}/send-alert  the message that will be sent, shown first (the admin can edit it)
  - GET  /api/v1/admin/reports/{id}/alert       after sending: the alert's status and how far it reached
No real SMS is sent (SMS alerts are off in tests).
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import database_status, get_db
from app.main import app
from app.modules.alerts import sender
from app.modules.areas.service import load_area_file
from app.modules.reports.service import seed_gd_formats
from app.modules.simulator.network import build_network
from app.security import hash_nid, hash_password
from app.setup_db import apply_schema

pytestmark = pytest.mark.skipif(
    not database_status()["ok"],
    reason="Database not running. Start it: Terminal -> Run Task -> 'SafeZone: start database'",
)
SAFE = {"X-SafeZone": "1"}
DHAKA = timezone(timedelta(hours=6))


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


_n = iter(range(100, 999))


def account(db, role="victim"):
    n = next(_n)
    phone = f"+8801799300{n:03d}"
    now = datetime.now(timezone.utc)
    user = {"name_en": "Alert Tester", "phone": phone, "password_hash": hash_password("pass-1234"), "role": role,
            "status": "active", "failed_logins": 0, "locked_until": None, "created_at": now, "phone_verified_at": now}
    if role == "victim":
        user |= {"nid_hash": hash_nid(f"1990353535{n:03d}"), "nid_last4": f"5{n}"}
    db.users.insert_one(user)
    browser = TestClient(app)
    assert browser.post("/api/v1/auth/login", json={"phone": phone, "password": "pass-1234"}, headers=SAFE).status_code == 200
    return browser


def approved_ramna_report(db, admin) -> str:
    theft = datetime.now(DHAKA) - timedelta(hours=1)
    answer = account(db).post("/api/v1/reports", headers=SAFE, json={
        "theft_type": "bag_snatching", "occurred_at": theft.isoformat(), "lat": 23.7457, "lng": 90.4047,
        "gd": {"type": "GD", "number": str(next(_n)), "date": theft.date().isoformat(), "police_station": "ramna-model-ps"}})
    assert answer.status_code == 201, answer.text
    report_id = answer.json()["id"]
    admin.post(f"/api/v1/review/{report_id}/claim", headers=SAFE)
    assert admin.post(f"/api/v1/review/{report_id}/approve", json={}, headers=SAFE).status_code == 200
    return report_id


def test_the_admin_sees_the_message_first_then_how_far_it_reached(db):
    admin = account(db, "admin")
    report_id = approved_ramna_report(db, admin)

    draft = admin.get(f"/api/v1/admin/reports/{report_id}/send-alert").json()
    assert draft["text_en"].startswith("SafeZone alert:") and draft["text_bn"] and draft["can_send"] is True
    assert draft["problems"] == {"en": [], "bn": []}
    assert admin.get(f"/api/v1/admin/reports/{report_id}/alert").status_code == 404  # nothing sent yet

    edited = "Bag snatching near Ramna Park this evening. Keep bags close."
    assert admin.post(f"/api/v1/admin/reports/{report_id}/send-alert", headers=SAFE,
                      json={"text_en": edited, "text_bn": draft["text_bn"]}).status_code == 200
    waiting = admin.get(f"/api/v1/admin/reports/{report_id}/alert").json()
    assert waiting["status"] == "queued" and waiting["text_en"] == edited

    sender.run_once()  # the alert job
    sent = admin.get(f"/api/v1/admin/reports/{report_id}/alert").json()
    assert sent["status"] == "sent" and sent["towers"] > 0 and sent["phones"] > 0
    assert {"push_sent", "sms_sent", "sms_failed", "seconds_to_send"} <= set(sent)
    assert admin.get(f"/api/v1/admin/reports/{report_id}/send-alert").json()["can_send"] is False  # already sent


def test_only_admins_see_the_message_and_the_result(db):
    admin = account(db, "admin")
    report_id = approved_ramna_report(db, admin)
    verifier = account(db, "verifier")
    assert verifier.get(f"/api/v1/admin/reports/{report_id}/send-alert").status_code == 403
    assert verifier.get(f"/api/v1/admin/reports/{report_id}/alert").status_code == 403
    assert admin.get("/api/v1/admin/reports/not-an-id/send-alert").status_code == 404
