"""
Tests for the admin's "Users" and "Reports" tabs: ban / unban, remove staff, and add / edit / remove-as-fake /
delete a report. A verifier can do none of this (they only review, approve and ask for more information).
"""
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.db import database_status, get_db
from app.main import app
from app.modules.alerts import sender
from app.modules.areas.service import load_area_file
from app.modules.reports.service import seed_gd_formats
from app.security import hash_nid, hash_password
from app.setup_db import apply_schema
from helpers import admin_sends_alert  # a verifier verifies, an admin sends (8 Dec 2026)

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
    db.rate_counters.delete_many({})  # each test logs in several people; the login limit is per device
    db.login_attempts.delete_many({})


_n = iter(range(100, 999))


def person(db, role, password="pass-1234"):
    n = next(_n)
    phone = f"+8801799600{n:03d}"
    user = {"name_en": f"{role.title()} {n}", "phone": phone, "password_hash": hash_password(password), "role": role,
            "status": "active", "failed_logins": 0, "locked_until": None, "created_at": datetime.now(timezone.utc)}
    if role == "victim":
        user |= {"nid_hash": hash_nid(f"1990777555{n:03d}"), "nid_last4": f"5{n}"}
    uid = db.users.insert_one(user).inserted_id
    browser = TestClient(app)
    assert browser.post("/api/v1/auth/login", json={"phone": phone, "password": password}, headers=SAFE).status_code == 200
    return browser, uid, phone


def new_report(victim, number):
    theft = datetime.now(DHAKA) - timedelta(hours=2)
    answer = victim.post("/api/v1/reports", headers=SAFE, json={
        "theft_type": "phone_snatching", "occurred_at": theft.isoformat(), "lat": RAMNA[0], "lng": RAMNA[1],
        "gd": {"type": "GD", "number": number, "date": theft.date().isoformat(), "police_station": "ramna-model-ps"}})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


def admin_report(admin, **extra):
    body = {"theft_type": "bag_snatching", "occurred_at": (datetime.now(DHAKA) - timedelta(hours=3)).isoformat(),
            "lat": RAMNA[0], "lng": RAMNA[1], "landmark": "Near the Shishu Park gate"} | extra
    return admin.post("/api/v1/admin/reports", json=body, headers=SAFE)


# ---------------------------------------------------------------- users
def test_only_admins_manage_users_and_reports(db):
    verifier, _, _ = person(db, "verifier")
    victim, victim_id, _ = person(db, "victim")
    for method, path in (("get", "/api/v1/admin/users"), ("get", "/api/v1/admin/reports"),
                         ("post", f"/api/v1/admin/users/{victim_id}/ban"), ("post", "/api/v1/admin/reports")):
        assert getattr(verifier, method)(path, headers=SAFE).status_code == 403
        assert getattr(victim, method)(path, headers=SAFE).status_code == 403


def test_ban_logs_out_blocks_login_and_unban(db):
    admin, admin_id, _ = person(db, "admin")
    victim, victim_id, phone = person(db, "victim")
    report_id = new_report(victim, "7101")

    assert admin.post(f"/api/v1/admin/users/{victim_id}/ban", json={"reason": "no"}, headers=SAFE).status_code == 422
    assert admin.post(f"/api/v1/admin/users/{admin_id}/ban", json={"reason": "Testing myself"}, headers=SAFE).status_code == 409
    answer = admin.post(f"/api/v1/admin/users/{victim_id}/ban", headers=SAFE,
                        json={"reason": "Sent fake reports", "remove_waiting_reports": True})
    assert answer.status_code == 200 and answer.json()["status"] == "suspended" and answer.json()["reports_removed"] == 1

    assert victim.get("/api/v1/me").status_code == 401  # logged out at once
    again = TestClient(app).post("/api/v1/auth/login", json={"phone": phone, "password": "pass-1234"}, headers=SAFE)
    assert again.status_code == 403 and again.json()["error"]["code"] == "account_unavailable"
    report = db.reports.find_one({"_id": ObjectId(report_id)})
    assert report["status"] == "REJECTED" and report["gd_active"] is False  # left the queue, GD freed

    listed = admin.get("/api/v1/admin/users", params={"status": "suspended"}).json()["users"]
    assert [u["id"] for u in listed] == [str(victim_id)] and listed[0]["ban_reason"] == "Sent fake reports"

    assert admin.post(f"/api/v1/admin/users/{victim_id}/unban", headers=SAFE).json()["status"] == "active"
    assert TestClient(app).post("/api/v1/auth/login", json={"phone": phone, "password": "pass-1234"}, headers=SAFE).status_code == 200
    assert db.audit_logs.count_documents({"action": {"$in": ["user.ban", "user.unban"]}, "entity_id": victim_id}) == 2


def test_search_users_by_name_or_phone(db):
    admin, _, _ = person(db, "admin")
    _, uid, phone = person(db, "victim")
    found = admin.get("/api/v1/admin/users", params={"q": phone[-6:]}).json()
    assert found["total"] == 1 and found["users"][0]["id"] == str(uid) and found["users"][0]["nid_added"]
    verifiers = admin.get("/api/v1/admin/users", params={"role": "verifier"}).json()["users"]
    assert verifiers and all(u["role"] == "verifier" for u in verifiers)


def test_remove_a_verifier(db):
    admin, _, _ = person(db, "admin")
    verifier, verifier_id, phone = person(db, "verifier")
    victim, victim_id, _ = person(db, "victim")
    report_id = new_report(victim, "7202")
    assert verifier.post(f"/api/v1/review/{report_id}/claim", headers=SAFE).status_code == 200

    assert admin.delete(f"/api/v1/admin/staff/{victim_id}", headers=SAFE).status_code == 409  # victims are banned, not removed
    answer = admin.delete(f"/api/v1/admin/staff/{verifier_id}", headers=SAFE)
    assert answer.status_code == 200 and answer.json()["reports_released"] == 1

    assert verifier.get("/api/v1/me").status_code == 401
    assert "claim" not in db.reports.find_one({"_id": ObjectId(report_id)})  # back in the queue for others
    assert str(verifier_id) not in [s["id"] for s in admin.get("/api/v1/admin/staff").json()["staff"]]
    assert db.users.find_one({"_id": verifier_id})["name_en"].startswith("Verifier")  # the audit log still names them
    # The phone number is free again for a new account
    again = admin.post("/api/v1/admin/staff", headers=SAFE,
                       json={"name_en": "New Verifier", "phone": phone, "password": "a-long-pass-123", "role": "verifier"})
    assert again.status_code == 201, again.text


# ---------------------------------------------------------------- reports
def test_admin_adds_a_verified_report(db):
    admin, _, _ = person(db, "admin")
    outside = admin_report(admin, lat=22.3569, lng=91.7832)  # Chattogram
    assert outside.status_code == 422 and "location" in outside.json()["error"]["fields"]

    quiet = admin_report(admin)
    assert quiet.status_code == 201, quiet.text
    assert quiet.json()["status"] == "VERIFIED" and quiet.json()["source"] == "admin"
    saved = db.reports.find_one({"_id": ObjectId(quiet.json()["id"])})
    assert saved["public_location"] and saved["public_location"] != saved["location"]  # the public pin is moved
    assert not db.alerts.find_one({"report_id": saved["_id"]})

    loud = admin_report(admin, send_alert=True, gd={"type": "GD", "number": "7303",
                                                    "date": datetime.now(DHAKA).date().isoformat(), "police_station": "ramna-model-ps"})
    assert loud.status_code == 201, loud.text
    alert = db.alerts.find_one({"report_id": ObjectId(loud.json()["id"])})
    assert alert and alert["status"] == "queued"
    twin = admin_report(admin, gd={"type": "GD", "number": "7303", "date": datetime.now(DHAKA).date().isoformat(),
                                   "police_station": "ramna-model-ps"})
    assert twin.status_code == 409  # one report per GD, for admins too


def test_admin_edits_a_report(db):
    admin, _, _ = person(db, "admin")
    report_id = admin_report(admin).json()["id"]
    answer = admin.put(f"/api/v1/admin/reports/{report_id}", headers=SAFE,
                       json={"theft_type": "pickpocket", "landmark": "  Ramna Park north gate "})
    assert answer.status_code == 200
    assert answer.json()["theft_type"] == "pickpocket" and answer.json()["landmark"] == "Ramna Park north gate"
    future = admin.put(f"/api/v1/admin/reports/{report_id}", headers=SAFE,
                       json={"occurred_at": (datetime.now(DHAKA) + timedelta(days=1)).isoformat()})
    assert future.status_code == 422
    line = db.audit_logs.find_one({"action": "report.edit", "entity_id": ObjectId(report_id)})
    assert line["after"]["changed"] == ["landmark", "theft_type"] and "Ramna" not in str(line["after"])  # names, not values


def test_remove_a_fake_report(db):
    admin, _, _ = person(db, "admin")
    verifier, _, _ = person(db, "verifier")
    victim, victim_id, _ = person(db, "victim")
    report_id = new_report(victim, "7404")
    verifier.post(f"/api/v1/review/{report_id}/claim", headers=SAFE)
    assert verifier.post(f"/api/v1/review/{report_id}/approve", json={}, headers=SAFE).status_code == 200
    admin_sends_alert(report_id)
    sender.run_once()
    alert = db.alerts.find_one({"report_id": ObjectId(report_id)})
    assert alert["status"] == "sent"
    assert any(a["id"] == str(alert["_id"]) for a in TestClient(app).get("/api/v1/public/alerts").json()["alerts"])

    answer = admin.post(f"/api/v1/admin/reports/{report_id}/remove", headers=SAFE,
                        json={"reason": "The GD number does not exist", "ban_reporter": True})
    assert answer.status_code == 200, answer.text
    assert answer.json()["status"] == "REJECTED" and answer.json()["removed_as_fake"] and answer.json()["reporter_banned"]
    report = db.reports.find_one({"_id": ObjectId(report_id)})
    assert report["public_location"] is None and report["gd_active"] is False  # off the public map, GD freed
    assert not db.alerts.find_one({"report_id": ObjectId(report_id)})
    assert not any(a["id"] == str(alert["_id"]) for a in TestClient(app).get("/api/v1/public/alerts").json()["alerts"])
    assert db.users.find_one({"_id": victim_id})["status"] == "suspended"
    assert admin.post(f"/api/v1/admin/reports/{report_id}/remove", headers=SAFE,
                      json={"reason": "Twice by mistake"}).status_code == 409


def test_delete_a_report_for_good(db):
    admin, _, _ = person(db, "admin")
    report_id = admin_report(admin, send_alert=True).json()["id"]
    oid = ObjectId(report_id)
    assert db.alerts.find_one({"report_id": oid}) and db.decisions.find_one({"report_id": oid})
    answer = admin.delete(f"/api/v1/admin/reports/{report_id}", headers=SAFE)
    assert answer.status_code == 200 and answer.json()["reports"] == 1 and answer.json()["alerts"] == 1
    assert not db.reports.find_one({"_id": oid}) and not db.alerts.find_one({"report_id": oid})
    assert not db.decisions.find_one({"report_id": oid})
    assert db.audit_logs.find_one({"action": "report.delete", "entity_id": oid})  # only the audit line stays
    assert admin.delete(f"/api/v1/admin/reports/{report_id}", headers=SAFE).status_code == 404


# ---------------------------------------------------------------- verifier performance
def test_verifier_performance(db):
    admin, admin_id, _ = person(db, "admin")
    verifier, verifier_id, _ = person(db, "verifier")
    _, idle_id, _ = person(db, "verifier")
    victim, _, _ = person(db, "victim")
    first, second = new_report(victim, "7505"), new_report(victim, "7506")
    for report_id, what, body in ((first, "approve", {}), (second, "ask-info", {"question": "Please add a photo of your GD copy."})):
        assert verifier.post(f"/api/v1/review/{report_id}/claim", headers=SAFE).status_code == 200
        assert verifier.post(f"/api/v1/review/{report_id}/{what}", json=body, headers=SAFE).status_code == 200
    # An admin later finds the approved one was fake; adding a report is not a "review" and is not counted
    admin.post(f"/api/v1/admin/reports/{first}/remove", json={"reason": "The GD does not exist"}, headers=SAFE)
    admin_report(admin)

    assert verifier.get("/api/v1/admin/verifier-performance").status_code == 403
    answer = admin.get("/api/v1/admin/verifier-performance", params={"days": 7})
    assert answer.status_code == 200, answer.text
    people = {p["id"]: p for p in answer.json()["people"]}
    mine = people[str(verifier_id)]
    assert (mine["approved"], mine["asked_info"], mine["rejected"], mine["total"]) == (1, 1, 0, 2)
    assert mine["removed_later"] == 1 and mine["average_minutes"] is not None and mine["last_decision_at"]
    assert people[str(idle_id)]["total"] == 0  # an idle verifier is still listed
    assert str(admin_id) not in people  # only its "remove" and "add" actions: not reviews
    assert admin.get("/api/v1/admin/verifier-performance", params={"days": 5}).status_code == 422


# ---------------------------------------------------------------- bulk actions
def test_bulk_remove_and_delete(db):
    admin, _, _ = person(db, "admin")
    victim, victim_id, _ = person(db, "victim")
    fakes = [new_report(victim, "7601"), new_report(victim, "7602")]
    gone = admin_report(admin).json()["id"]
    missing = str(ObjectId())

    no_reason = admin.post("/api/v1/admin/reports/bulk", headers=SAFE, json={"ids": fakes, "action": "remove"})
    assert no_reason.status_code == 422 and "reason" in no_reason.json()["error"]["fields"]
    assert admin.post("/api/v1/admin/reports/bulk", headers=SAFE, json={"ids": [], "action": "delete"}).status_code == 422

    answer = admin.post("/api/v1/admin/reports/bulk", headers=SAFE, json={
        "ids": fakes + [fakes[0], missing], "action": "remove", "reason": "Same made-up story twice", "ban_reporters": True}).json()
    assert answer["done"] == fakes  # the repeated id is handled once
    assert [s["id"] for s in answer["skipped"]] == [missing]  # one bad id doesn't stop the others
    assert all(db.reports.find_one({"_id": ObjectId(i)})["removed_as_fake"] for i in fakes)
    assert db.users.find_one({"_id": victim_id})["status"] == "suspended"

    again = admin.post("/api/v1/admin/reports/bulk", headers=SAFE,
                       json={"ids": fakes, "action": "remove", "reason": "Twice by mistake"}).json()
    assert again["done"] == [] and len(again["skipped"]) == 2  # already removed

    deleted = admin.post("/api/v1/admin/reports/bulk", headers=SAFE, json={"ids": fakes + [gone], "action": "delete"}).json()
    assert len(deleted["done"]) == 3 and db.reports.count_documents({"_id": {"$in": [ObjectId(i) for i in fakes + [gone]]}}) == 0
    verifier, _, _ = person(db, "verifier")
    assert verifier.post("/api/v1/admin/reports/bulk", headers=SAFE, json={"ids": [gone], "action": "delete"}).status_code == 403
