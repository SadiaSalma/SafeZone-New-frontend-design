"""
demo.py - Task 32: demo data for presentations, CLEARLY FLAGGED and removable with one command.

    python -m scripts.demo_data add      (or VS Code: Run Task -> "SafeZone: add demo data")
    python -m scripts.demo_data remove   (or VS Code: Run Task -> "SafeZone: remove demo data")

What "add" creates (everything gets is_demo: true, or the source "Sample figures - not official statistics"):
  - 4 demo accounts: 2 victims, 1 verifier, 1 admin (passwords below - for a local demo ONLY)
  - 8 approved theft reports spread over Dhaka in the last 30 days, each with a sent alert,
    so the map, the alerts page and the area dashboards are not empty (only a few, so they don't crowd the site)
  - NO reports waiting in the review queue: the verifier's queue shows only reports people really send
    (log in as the demo victim, send a report, and it appears on the verifier dashboard)
  - (no crime figures any more: the danger map uses counts from the newspaper dataset, see crime/news_figures.py)
The reports read like real ones (a short story, what was stolen, a well-known landmark, a believable time of
day in Dhaka) so a demo looks natural. The website shows no tag on them, but every one is still flagged
is_demo: true in the database, so "remove" can take them all out in one step. Nothing is sent to real phones or browsers.

Reports the demo accounts sent by hand (practice) are flagged as demo too, so they are labelled.
Running "add" again replaces only the GENERATED demo items (demo_seed: true), never the practice ones.
"remove" deletes all of it again (the demo accounts and their practice reports too), and nothing else.
"""
import hashlib
import random
from datetime import datetime, timedelta, timezone

from app.db import get_db
from app.modules.alerts.text import template
from app.modules.areas.service import find_area_ids
from app.modules.reports.checks import refresh_checks
from app.modules.reports.schemas import DHAKA
from app.modules.review.decisions import move_point
from app.security import hash_password

DEMO_SOURCE = "Sample figures - not official statistics"
DEMO_TEXT = "Sample report - not a real theft."

# For a LOCAL demo only. Never use these on a real server.
DEMO_ACCOUNTS = [
    {"name_en": "Nila Rahman", "name_bn": "নীলা রহমান", "phone": "+8801799000222", "password": "demo-pass-123", "role": "victim"},
    {"name_en": "Karim Hossain", "name_bn": "করিম হোসেন", "phone": "+8801799000555", "password": "demo-pass-123", "role": "victim"},
    {"name_en": "Rafiq Hasan", "name_bn": "রফিক হাসান", "phone": "+8801799000333", "password": "verify-pass-123", "role": "verifier"},
    {"name_en": "Tania Akter", "name_bn": "তানিয়া আক্তার", "phone": "+8801799000444", "password": "admin-pass-123", "role": "admin"},
]

# Busy, well-known places (longitude, latitude) - demo thefts happen near them
HOTSPOTS = [
    (90.3874, 23.7577, "Farmgate"), (90.3687, 23.8069, "Mirpur 10"), (90.4152, 23.7806, "Gulshan 1"),
    (90.3742, 23.7516, "Dhanmondi 27"), (90.4176, 23.7330, "Motijheel"), (90.3984, 23.8759, "Uttara"),
    (90.4005, 23.7778, "Mohakhali"), (90.4266, 23.7806, "Badda"), (90.4341, 23.7104, "Jatrabari"),
    (90.3958, 23.7384, "Shahbagh"), (90.3847, 23.7337, "New Market"), (90.4043, 23.7937, "Banani"),
    (90.4227, 23.7612, "Rampura"), (90.3587, 23.7662, "Mohammadpur"), (90.4253, 23.7487, "Khilgaon"),
    (90.4125, 23.7103, "Sadarghat"),
]
# Well-known spots near each hotspot, used as the "nearby landmark" of a demo report
LANDMARKS = {
    "Farmgate": ["Farmgate footbridge", "Ananda Cinema Hall bus stop"], "Mirpur 10": ["Mirpur 10 roundabout", "Shah Ali market gate"],
    "Gulshan 1": ["Gulshan 1 circle", "DCC market, Gulshan 1"], "Dhanmondi 27": ["Dhanmondi 27 bus stop", "Rapa Plaza"],
    "Motijheel": ["Shapla Chattar", "Motijheel bank area"], "Uttara": ["House Building bus stand", "Uttara Sector 7 park"],
    "Mohakhali": ["Mohakhali bus terminal", "Mohakhali flyover ramp"], "Badda": ["Badda Link Road", "Merul Badda bus stop"],
    "Jatrabari": ["Jatrabari flyover", "Jatrabari fish market"], "Shahbagh": ["Shahbagh crossing", "Shishu Park gate"],
    "New Market": ["New Market gate 2", "Nilkhet book market"], "Banani": ["Banani Road 11", "Kakoli bus stop"],
    "Rampura": ["Rampura bridge", "Rampura TV centre"], "Mohammadpur": ["Mohammadpur bus stand", "Town Hall market"],
    "Khilgaon": ["Khilgaon railgate", "Khilgaon Taltola market"], "Sadarghat": ["Sadarghat launch terminal", "Victoria Park"],
}
# What happened and what was taken, a few versions per kind of theft
STORIES = {
    "phone_snatching": [
        ("Two men on a motorbike grabbed my phone while I was talking on the footpath and sped away.", "Samsung Galaxy A54 phone"),
        ("I was holding my phone at the rickshaw stand when a young man snatched it and ran into a lane.", "iPhone 12, black cover"),
        ("Someone reached through the bus window at the signal and pulled the phone out of my hand.", "Xiaomi Redmi Note 13 phone"),
        ("A man on a bicycle snatched my phone while I was checking a map on the roadside.", "Realme 11 phone"),
    ],
    "bag_snatching": [
        ("A motorbike came close to my rickshaw and the pillion rider pulled my handbag off my lap.", "Brown handbag with wallet, NID card and keys"),
        ("Two men on a motorbike snatched my shoulder bag while I was walking to the bus stop.", "Black shoulder bag with laptop charger and 3,500 taka"),
        ("While I was crossing the road, a man pulled my bag and jumped onto a waiting motorbike.", "Handbag with phone and 2,000 taka"),
    ],
    "pickpocket": [
        ("The bus was very crowded; when I got off I found my wallet missing from my back pocket.", "Wallet with 4,200 taka and bank card"),
        ("In the market crowd someone opened the zip of my backpack and took my purse.", "Purse with 2,800 taka"),
    ],
    "motorbike_theft": [
        ("I parked my motorbike outside the shop for ten minutes; when I came back it was gone.", "Black Honda Shine 125 motorbike"),
        ("My motorbike was stolen from in front of my office building during the afternoon.", "Red Bajaj Pulsar 150 motorbike"),
    ],
    "bicycle_theft": [
        ("I locked my bicycle to the railing near the gate, but the lock was cut and the bicycle taken.", "Blue Phoenix bicycle"),
    ],
    "cng_theft": [
        ("I left my CNG auto-rickshaw parked by the road while having tea; it was driven away.", "Green CNG auto-rickshaw"),
    ],
    "shop_theft": [
        ("Two customers kept me busy at the counter while a third took mobile phones from the display.", "4 new mobile phones from the display"),
        ("The shutter lock of my shop was broken at night and cash was taken from the drawer.", "About 18,000 taka from the cash drawer"),
    ],
    "burglary": [
        ("Our flat was empty for the evening; the door lock was broken and the almirah opened.", "Gold jewellery and 25,000 taka"),
        ("Thieves came in through the kitchen window grill at night and took a laptop and phones.", "HP laptop and two phones"),
    ],
}

TYPES = ["phone_snatching"] * 5 + ["bag_snatching"] * 3 + ["pickpocket"] * 2 + ["motorbike_theft", "bicycle_theft",
                                                                                 "cng_theft", "shop_theft", "burglary"]


def _accounts(db, now: datetime) -> dict:
    """Create the demo accounts, or mark them as demo if they already exist. Returns {phone: user}."""
    users = {}
    for a in DEMO_ACCOUNTS:
        found = db.users.find_one({"phone": a["phone"]})
        if found:
            db.users.update_one({"_id": found["_id"]}, {"$set": {"is_demo": True, "name_bn": found.get("name_bn") or a["name_bn"]}})
        else:
            db.users.insert_one({
                "name_en": a["name_en"], "name_bn": a["name_bn"], "phone": a["phone"],
                "password_hash": hash_password(a["password"]), "role": a["role"], "status": "active",
                "phone_verified_at": now, "failed_logins": 0, "locked_until": None, "created_at": now,
                "deleted_at": None, "is_demo": True})
        users[a["phone"]] = db.users.find_one({"phone": a["phone"]})
    return users


def _report(db, owner: dict, n: int, rng: random.Random, now: datetime, status: str) -> dict:
    lng0, lat0, place = rng.choice(HOTSPOTS)
    lng, lat = move_point(lng0, lat0, rng)  # spread around the hotspot
    # at least 2 days old, so the demo victims can still send a live report (limit: 5 per 24 hours).
    # The hour is a busy time of day IN DHAKA (morning rush, lunch, evening), then stored as UTC.
    day = (now - timedelta(days=rng.uniform(2, 29))).astimezone(DHAKA)
    occurred = day.replace(hour=rng.choice([8, 9, 10, 13, 17, 18, 19, 20, 21]), minute=rng.randrange(60),
                           second=0, microsecond=0).astimezone(timezone.utc)
    if occurred > now:
        occurred -= timedelta(days=1)
    station = db.police_stations.find_one({"location": {"$near": {"$geometry": {"type": "Point", "coordinates": [lng, lat]}}}})
    areas = find_area_ids(lat, lng)
    theft = rng.choice(TYPES)
    story, stolen = rng.choice(STORIES[theft])
    return {
        "user_id": owner["_id"], "status": status, "theft_type": theft, "occurred_at": occurred,
        "submitted_at": occurred + timedelta(minutes=rng.randint(40, 300)),
        "location": {"type": "Point", "coordinates": [lng, lat]},
        "public_location": {"type": "Point", "coordinates": list(move_point(lng, lat, rng))} if status == "ALERTED" else None,
        "thana_id": areas["thana_id"], "ward_id": areas["ward_id"],
        "landmark": f"Near {rng.choice(LANDMARKS[place])}", "description": story, "stolen_items": stolen,
        "gd": {"type": "GD", "number": str(rng.randint(120, 2400)), "date": occurred,
               "police_station_id": station["_id"] if station else None},
        "gd_hash": hashlib.sha256(f"demo|{n}".encode()).hexdigest(), "gd_active": True,
        "is_demo": True, "demo_seed": True,
    }


def _phones_near(db, lng: float, lat: float, radius_m: int) -> int:
    return db.virtual_phones.count_documents({"location": {"$geoWithin": {"$centerSphere": [[lng, lat], radius_m / 6_378_100]}}})


def add(seed: int = 7, reports: int = 8, waiting: int = 0, now: datetime | None = None) -> dict:
    """Add the demo data. Running it twice first removes the old demo data, so nothing is doubled."""
    now = now or datetime.now(timezone.utc)
    db = get_db()
    remove(keep_accounts=True)
    rng = random.Random(seed)
    users = _accounts(db, now)
    # Practice reports sent by the demo accounts: label them as demo too
    practice = [r["_id"] for r in db.reports.find({"user_id": {"$in": [u["_id"] for u in users.values()]}}, {"_id": 1})]
    db.reports.update_many({"_id": {"$in": practice}}, {"$set": {"is_demo": True}})
    db.alerts.update_many({"report_id": {"$in": practice}}, {"$set": {"is_demo": True}})
    victims = [users["+8801799000222"], users["+8801799000555"]]
    verifier = users["+8801799000333"]

    made = 0
    for n in range(reports):
        doc = _report(db, victims[n % 2], n, rng, now, "ALERTED")
        if not doc["thana_id"]:
            continue
        rid = db.reports.insert_one(doc).inserted_id
        doc["_id"] = rid
        decided = doc["submitted_at"] + timedelta(minutes=rng.randint(5, 40))
        db.decisions.insert_one({"report_id": rid, "verifier_id": verifier["_id"], "decision": "approve",
                                 "reason": "", "note": "Sample data", "created_at": decided, "is_demo": True})
        texts = template(doc, now)
        lng, lat = doc["location"]["coordinates"]
        db.alerts.insert_one({
            "report_id": rid, "area_id": doc["ward_id"], "text_en": texts["text_en"], "text_bn": texts["text_bn"],
            "center": doc["location"], "radius_m": 1000, "status": "sent", "towers": rng.randint(4, 9),
            "phones": _phones_near(db, lng, lat, 1000), "push_sent": 0, "push_failed": 0,
            "queued_at": decided, "sent_at": decided + timedelta(seconds=rng.uniform(2, 9)),
            "seconds_to_send": round(rng.uniform(2, 9), 2), "attempts": 1, "lease_until": None, "last_error": "",
            "is_demo": True, "demo_seed": True})
        made += 1

    # Optional reports waiting for review (tests use them; the second has a warning for the verifier to explain)
    made_waiting = 0
    for n in range(reports, reports + waiting):
        doc = _report(db, victims[1], n, rng, now, "PENDING_REVIEW")
        doc["occurred_at"] = now - timedelta(hours=3 + n - reports)
        doc["submitted_at"] = now - timedelta(minutes=50 + 30 * (n - reports))
        doc["gd"]["date"] = doc["occurred_at"]
        if n == reports + 1:
            doc["gd"]["number"] = "X/99"  # an unusual GD number -> a warning
        rid = db.reports.insert_one(doc).inserted_id
        refresh_checks(rid)
        made_waiting += 1

    # Crime figures are no longer made up here: they are counted from the newspaper dataset
    # (app/modules/crime/news_figures.py, scripts/import_news_figures.py).
    return {"reports": made, "waiting": made_waiting, "crime_figures": 0, "accounts": len(users)}


def remove(keep_accounts: bool = False) -> dict:
    """Delete everything flagged as demo (and nothing else).
    keep_accounts=True (used by "add"): only the generated items go; accounts and practice reports stay."""
    db = get_db()
    demo_users = [u["_id"] for u in db.users.find({"is_demo": True}, {"_id": 1})]
    if keep_accounts:
        query: dict = {"$or": [{"demo_seed": True}, {"description": DEMO_TEXT, "is_demo": True}]}
    else:  # flagged ones, plus any report a demo account sent while practising
        query = {"$or": [{"is_demo": True}, {"user_id": {"$in": demo_users}}]}
    report_ids = [r["_id"] for r in db.reports.find(query, {"_id": 1})]
    from app.modules.admin.reports import erase_reports  # here, so importing this file never touches the disk
    erased = erase_reports(report_ids)  # reports + photos + alerts + decisions + GD scans
    result = {"reports": erased["reports"],
              "alerts": erased["alerts"],
              "crime_figures": db.crime_stats.delete_many({"source": DEMO_SOURCE}).deleted_count,
              "accounts": 0}
    if not keep_accounts:
        db.sessions.delete_many({"user_id": {"$in": demo_users}})
        db.push_subscriptions.delete_many({"user_id": {"$in": demo_users}})
        db.sms_follows.delete_many({"user_id": {"$in": demo_users}})
        db.virtual_phones.delete_many({"owner_id": {"$in": demo_users}, "is_test": True})
        from app.modules.ocr.service import delete_for_user
        for uid in demo_users:
            delete_for_user(uid)
        result["accounts"] = db.users.delete_many({"_id": {"$in": demo_users}}).deleted_count
    return result
