"""
sms_follow.py (push) - alerts as an SMS for the areas a logged-in user picked.

Browser notifications (service.py) belong to a browser, so anyone can have them without an account.
An SMS goes to a phone number, so it needs an account with a VERIFIED number (we never text a number
nobody proved they own). One record per user: {user_id, area_ids, lang}.

When an alert is sent, alerts/sms.py asks followers_for() who chose SMS for the alert's thana or ward
and texts them through our SMS phone (at most settings.sms_follower_max per alert, oldest choice first).
"""
from datetime import datetime, timezone

from app.config import settings
from app.db import get_db
from app.errors import AppError
from app.modules.areas.service import public_area
from app.modules.push.service import _areas_from_codes
from app.notify import mask_phone


def status(user: dict) -> dict:
    """The areas this user gets SMS alerts for, and whether their number can get them."""
    db = get_db()
    follow = db.sms_follows.find_one({"user_id": user["_id"]}) or {}
    areas = db.areas.find({"_id": {"$in": follow.get("area_ids", [])}}, {"geom": 0})
    return {"areas": [public_area(a) for a in areas], "lang": follow.get("lang", "en"),
            "phone_masked": mask_phone(user["phone"]), "phone_verified": bool(user.get("phone_verified_at")),
            "max_areas": settings.follow_areas_max}


def save(user: dict, codes: list[str], lang: str, now: datetime | None = None) -> dict:
    """Get SMS alerts for these areas (an empty list stops them)."""
    db = get_db()
    if not codes:
        db.sms_follows.delete_one({"user_id": user["_id"]})
        return status(user)
    if not user.get("phone_verified_at"):
        raise AppError(409, "phone_not_verified", "Verify your mobile number first, then you can get alerts by SMS.")
    areas = _areas_from_codes(codes)
    now = now or datetime.now(timezone.utc)
    db.sms_follows.update_one(
        {"user_id": user["_id"]},
        {"$set": {"area_ids": [a["_id"] for a in areas], "lang": lang, "updated_at": now},
         "$setOnInsert": {"user_id": user["_id"], "created_at": now}},
        upsert=True)
    return status(user)


def followers_for(area_ids: list, skip: set[str] | None = None) -> list[tuple[str, str]]:
    """(phone, lang) of active users with a verified number who chose SMS for one of these areas.
    Oldest choice first, at most settings.sms_follower_max, no number twice, numbers in `skip` left out."""
    db = get_db()
    follows = list(db.sms_follows.find({"area_ids": {"$in": area_ids}}, {"user_id": 1, "lang": 1}).sort("created_at", 1))
    people = {u["_id"]: u for u in db.users.find(
        {"_id": {"$in": [f["user_id"] for f in follows]}, "status": "active", "phone_verified_at": {"$ne": None}},
        {"phone": 1})}
    seen = set(skip or ())
    out: list[tuple[str, str]] = []
    for f in follows:
        person = people.get(f["user_id"])
        if not person or person["phone"] in seen or not person["phone"].startswith("+880"):
            continue
        seen.add(person["phone"])
        out.append((person["phone"], f.get("lang", "en")))
        if len(out) >= max(settings.sms_follower_max, 0):
            break
    return out
