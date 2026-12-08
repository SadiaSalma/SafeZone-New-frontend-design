"""
Tests for Task 20: the alert template, the privacy filter, and creating the alert on approval.
"""
from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

from app.config import settings
from app.db import database_status, get_db
from app.main import app
from app.modules.alerts.privacy import check_text
from app.modules.alerts.text import template
from app.modules.areas.service import load_area_file
from app.modules.reports.service import seed_gd_formats
from app.schema import THEFT_TYPES
from app.security import hash_nid, hash_password
from app.setup_db import apply_schema
from helpers import admin_sends_alert  # a verifier verifies, an admin sends (8 Dec 2026)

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
    yield database
    database.client.drop_database(database.name)


@pytest.fixture(autouse=True)
def clean(db, tmp_path, monkeypatch):
    db.reports.delete_many({})
    db.alerts.delete_many({})
    db.rate_counters.delete_many({})
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))


_n = iter(range(100, 999))


def account(db, role="victim", name="Nila Rahman"):
    n = next(_n)
    phone = f"+8801766000{n:03d}"
    user = {"name_en": name, "name_bn": "নীলা রহমান", "phone": phone,
            "password_hash": hash_password("pass-1234"), "role": role, "status": "active", "failed_logins": 0,
            "locked_until": None, "created_at": datetime.now(timezone.utc)}
    if role == "victim":
        user |= {"nid_hash": hash_nid(f"1990666777{n:03d}"), "nid_last4": f"7{n}"}
    db.users.insert_one(user)
    browser = TestClient(app)
    browser.post("/api/v1/auth/login", json={"phone": phone, "password": "pass-1234"}, headers=SAFE)
    return browser


def new_report(victim, number, theft_type="phone_snatching", landmark="House 12, Road 5"):
    theft = datetime.now(DHAKA) - timedelta(hours=1)
    answer = victim.post("/api/v1/reports", headers=SAFE, json={
        "theft_type": theft_type, "occurred_at": theft.isoformat(), "lat": 23.7932, "lng": 90.4144,
        "landmark": landmark, "stolen_items": "Samsung A54",
        "gd": {"type": "GD", "number": number, "date": theft.date().isoformat(), "police_station": "gulshan-ps"}})
    assert answer.status_code == 201, answer.text
    return answer.json()["id"]


# ---------------------------------------------------------------- the privacy filter
@pytest.mark.parametrize("text, code", [
    ("Call 01712345678 for details", "phone"),
    ("Call +880 1712-345678", "phone"),
    ("ফোন ০১৭১২৩৪৫৬৭৮", "phone"),
    ("Write to someone@example.com", "email"),
    ("GD no. 4512 was filed", "gd_number"),
    ("জিডি নং ৪৫১২", "gd_number"),
    ("Tokai boys did it", "blaming"),
    ("রোহিঙ্গা লোকেরা নিয়েছে", "blaming"),
])
def test_the_filter_catches_private_details(text, code):
    assert code in {p["code"] for p in check_text(text)}


def test_names_and_this_gd_number_are_caught():
    codes = {p["code"] for p in check_text("Nila lost her phone, GD 7788 at night", ["Nila"], "7788")}
    assert {"name", "gd_number"} <= codes


def test_a_normal_warning_is_fine():
    assert check_text("Phone snatching near Gulshan (Ward 19) around 9 PM today. Stay alert.") == []


@pytest.mark.parametrize("text", ["Mugging at Sector 6, Road 6, Uttara at 11 PM", "Near House 12, Road 5",
                                  "Flat 3B was broken into", "বাড়ি ১২, রোড ৬ এর সামনে"])
def test_the_exact_street_is_allowed(text):
    assert check_text(text) == []  # since 8 Dec 2026: alerts say exactly where, so people know which street to avoid


# ---------------------------------------------------------------- the template
def test_template_says_where_from_the_report_but_nothing_about_the_victim(db):
    victim = account(db)
    report = db.reports.find_one({"_id": ObjectId(new_report(victim, "9001"))})
    texts = template(report)
    assert "Phone snatching at House 12, Road 5, Gulshan" in texts["text_en"]  # the landmark the victim wrote
    assert "গুলশান" in texts["text_bn"] and "(House 12, Road 5)" in texts["text_bn"]
    assert "ফোন ছিনতাইয়ের" in texts["text_bn"]
    for text in texts.values():
        assert "9001" not in text and "Samsung" not in text and "Nila" not in text
        assert check_text(text, ["Nila", "Rahman"], "9001") == []


def test_template_exact_time_and_no_landmark(db):
    saved = db.reports.find_one({"_id": ObjectId(new_report(account(db), "9010"))})
    report = dict(saved, landmark="", occurred_at=datetime(2026, 12, 8, 17, 20, tzinfo=timezone.utc))
    texts = template(report, now=datetime(2026, 12, 8, 17, 50, tzinfo=timezone.utc))  # 11:20 PM Dhaka time
    assert "Phone snatching near Gulshan" in texts["text_en"] and "today at 11:20 PM." in texts["text_en"]
    assert "আজ রাত ১১টা ২০ মিনিটে গুলশান" in texts["text_bn"]
    on_the_hour = template(dict(report, occurred_at=datetime(2026, 12, 8, 17, 0, tzinfo=timezone.utc),
                                landmark="near Jamuna Future Park."), now=report["occurred_at"])
    assert "Phone snatching near Jamuna Future Park, Gulshan" in on_the_hour["text_en"]
    assert "today at 11 PM." in on_the_hour["text_en"] and "রাত ১১টায়" in on_the_hour["text_bn"]


def test_template_passes_the_filter_for_every_theft_type(db):
    victim = account(db)
    for i, kind in enumerate(THEFT_TYPES):
        report = db.reports.find_one({"_id": ObjectId(new_report(victim, f"91{i:02d}", kind))}) if i < 5 else None
        if report is None:  # only 5 reports a day per person: build the rest in memory
            report = dict(db.reports.find_one(), theft_type=kind)
        texts = template(report)
        assert check_text(texts["text_en"]) == [] and check_text(texts["text_bn"]) == [], kind


# ---------------------------------------------------------------- the review endpoints
def test_preview_and_check(db):
    report_id = new_report(account(db), "9200")
    staff = account(db, "verifier", "Vera")
    preview = staff.get(f"/api/v1/review/{report_id}/alert-preview").json()
    assert preview["radius_m"] == 1000 and preview["problems"] == {"en": [], "bn": []}
    bad = staff.post(f"/api/v1/review/{report_id}/alert-check", headers=SAFE,
                     json={"text_en": "Nila Rahman (01712345678) lost her phone", "text_bn": preview["text_bn"]}).json()
    assert bad["ok"] is False and {"name", "phone"} <= {p["code"] for p in bad["problems"]["en"]}


def test_a_ward_can_have_its_own_radius(db):
    report_id = new_report(account(db), "9300")
    ward_id = db.reports.find_one({"_id": ObjectId(report_id)})["ward_id"]
    db.areas.update_one({"_id": ward_id}, {"$set": {"alert_radius_m": 1500}})
    staff = account(db, "verifier")
    assert staff.get(f"/api/v1/review/{report_id}/alert-preview").json()["radius_m"] == 1500
    db.areas.update_one({"_id": ward_id}, {"$set": {"alert_radius_m": 1000}})


# ---------------------------------------------------------------- approval creates the alert
def approve(staff, report_id, body=None):
    staff.post(f"/api/v1/review/{report_id}/claim", headers=SAFE)
    return staff.post(f"/api/v1/review/{report_id}/approve", json=body or {}, headers=SAFE)


def test_a_verifier_only_verifies_and_the_admin_sends_the_alert(db):
    report_id = new_report(account(db), "9400")
    answer = approve(account(db, "verifier"), report_id)
    assert answer.status_code == 200 and answer.json() == {"status": "VERIFIED", "alert": "not_sent"}
    assert db.alerts.count_documents({}) == 0  # no alert from a verifier (8 Dec 2026)
    admin_sends_alert(report_id)
    alert = db.alerts.find_one({"report_id": ObjectId(report_id)})
    assert alert["status"] == "queued" and alert["radius_m"] == 1000 and alert["text_en"].startswith("SafeZone alert:")
    assert db.reports.find_one({"_id": ObjectId(report_id)})["alert_text"]["source"] == "template"
    with pytest.raises(DuplicateKeyError):  # NFR-1: a second alert for the same report is impossible
        db.alerts.insert_one(dict(alert, _id=ObjectId()))


def test_an_unsafe_edited_text_blocks_approval(db):
    report_id = new_report(account(db), "9500")
    staff = account(db, "verifier")
    answer = approve(staff, report_id, {"text_en": "Phone stolen from House 12. Call 01712345678.", "text_bn": "সতর্ক থাকুন।"})
    assert answer.status_code == 422 and answer.json()["error"]["code"] == "alert_privacy"
    assert answer.json()["error"]["fields"]["text_en"] == "Phone numbers are not allowed."  # "House 12" itself is fine now
    assert db.reports.find_one({"_id": ObjectId(report_id)})["status"] == "PENDING_REVIEW"
    assert db.alerts.count_documents({}) == 0  # nothing was sent


def test_a_safe_edited_text_is_used(db):
    report_id = new_report(account(db), "9600")
    body = {"text_en": "SafeZone alert: phone snatching near Gulshan 2 circle this morning. Stay alert.",
            "text_bn": "সেফজোন সতর্কবার্তা: আজ সকালে গুলশান ২ গোলচত্বরে ফোন ছিনতাই হয়েছে। সতর্ক থাকুন।"}
    assert approve(account(db, "verifier"), report_id, body).status_code == 200
    admin_sends_alert(report_id)  # uses the text saved at verification
    alert = db.alerts.find_one({"report_id": ObjectId(report_id)})
    assert alert["text_en"] == body["text_en"] and alert["text_bn"] == body["text_bn"]
    assert db.reports.find_one({"_id": ObjectId(report_id)})["alert_text"]["source"] == "edited"


def test_a_name_that_is_also_a_place_does_not_block_the_template(db):
    # Found in a live test: a victim whose name is also a word of the template (here "Gulshan", the area)
    # could never be approved, because the filter saw "her name" in "...near Gulshan...".
    report_id = new_report(account(db, name="Gulshan Akter"), "9700")
    staff = account(db, "verifier")
    assert approve(staff, report_id).status_code == 200  # the template is fine
    # ...but her other name part is still caught when a verifier types it
    other = new_report(account(db, name="Gulshan Akter"), "9701")
    answer = approve(staff, other, {"text_en": "Phone snatched from Akter near Gulshan.", "text_bn": "সতর্ক থাকুন।"})
    assert answer.status_code == 422 and "name" in answer.json()["error"]["fields"]["text_en"]


# ---------------------------------------------------------------- the area named in the details wins (8 Dec 2026)
def area_name(db, area_id):
    return db.areas.find_one({"_id": area_id}, {"name_en": 1})["name_en"] if area_id else None


@pytest.mark.parametrize("landmark, thana", [
    ("Uttara sector 6 , road 6", "Uttara"),   # pin dropped in Gulshan, but the victim wrote Uttara
    ("near Mirpur 10 circle", "Mirpur"),
    ("উত্তরা সেক্টর ৬", "Uttara"),              # written in Bangla
    ("near Banani Road 11", "Gulshan"),        # a well-known place inside a thana
    ("House 12, Road 5", "Gulshan"),           # no place named: the pin decides
])
def test_the_area_named_in_the_details_wins_over_the_pin(db, landmark, thana):
    report = db.reports.find_one({"_id": ObjectId(new_report(account(db), f"95{len(landmark):02d}", landmark=landmark))})
    assert area_name(db, report["thana_id"]) == thana
    if thana != "Gulshan":
        assert thana in template(report)["text_en"]


def test_an_older_report_gets_the_named_area_when_approved(db):
    report_id = new_report(account(db), "9800", landmark="Uttara sector 6, road 6")
    gulshan = db.areas.find_one({"name_en": "Gulshan", "type": "thana"})["_id"]
    db.reports.update_one({"_id": ObjectId(report_id)}, {"$set": {"thana_id": gulshan}})  # as it was saved before
    assert approve(account(db, "admin"), report_id).status_code == 200
    report = db.reports.find_one({"_id": ObjectId(report_id)})
    assert area_name(db, report["thana_id"]) == "Uttara"
    assert "Sector 6, road 6, Uttara" in report["alert_text"]["en"] or "sector 6, road 6, Uttara" in report["alert_text"]["en"]
