"""
profile.py (admin) - one person's full profile for the admin, and messages from the admin to that person (8 Dec 2026).

  profile()        everything the admin may see about one account:
                     - who: name, phone number, role, status, when they joined, when the phone was confirmed,
                       the last login, a ban reason if banned
                     - NID: whether it was added, its LAST 4 DIGITS and when. The full NID is never stored
                       (only a scrambled copy, see security.hash_nid), so nobody - not even an admin - can see it.
                     - every report they made: theft, time, place, status, the GD details (type, number, date,
                       police station) and the photos of the GD copy (opened through the staff photo link)
                     - the messages the admins sent them
  send_message()   a message from an admin: saved in the person's SafeZone inbox ("Messages" on My reports),
                   sent as a browser notification where they allowed them, and - if the admin ticks it -
                   as an SMS through the SMS phone (alerts/sms.py), only to a confirmed number.

The person's own side (GET /me/messages, mark as read) is in users/routes.py.
Every message is written to the audit log (who sent one to whom - never the text itself).
"""
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId

from app.audit import write_audit
from app.db import get_db
from app.errors import AppError
from app.modules.admin.people import public_user
from app.modules.reports.schemas import THEFT_LABELS
from app.modules.review.service import review_photo_url

MESSAGE_MAX = 500  # letters - about 3 SMS
MESSAGES_SHOWN = 50


def _person(user_id: str) -> dict:
    try:
        oid = ObjectId(user_id)
    except (InvalidId, TypeError):
        raise AppError(404, "user_not_found", "This account does not exist.")
    user = get_db().users.find_one({"_id": oid, "status": {"$ne": "deleted"}})
    if not user:
        raise AppError(404, "user_not_found", "This account does not exist.")
    return user


def _names(ids: set) -> dict:
    ids = {i for i in ids if i}
    return {a["_id"]: {"name_en": a["name_en"], "name_bn": a.get("name_bn", "")}
            for a in get_db().areas.find({"_id": {"$in": list(ids)}}, {"name_en": 1, "name_bn": 1})} if ids else {}


def _stations(ids: set) -> dict:
    ids = {i for i in ids if i}
    return {s["_id"]: s.get("name_en", "") for s in get_db().police_stations.find({"_id": {"$in": list(ids)}},
                                                                                {"name_en": 1})} if ids else {}


def message_view(m: dict, senders: dict | None = None) -> dict:
    return {"id": str(m["_id"]), "text": m["text"], "created_at": m["created_at"], "read_at": m.get("read_at"),
            "sms": m.get("sms", "off"), "from": (senders or {}).get(m.get("from_id"), "SafeZone admin")}


def profile(user_id: str) -> dict:
    db = get_db()
    user = _person(user_id)
    reports = list(db.reports.find({"user_id": user["_id"]}).sort("submitted_at", -1))
    areas = _names({r.get("thana_id") for r in reports} | {r.get("ward_id") for r in reports})
    stations = _stations({(r.get("gd") or {}).get("police_station_id") for r in reports})
    photos: dict = {}
    for p in db.report_photos.find({"report_id": {"$in": [r["_id"] for r in reports]}}).sort("created_at", 1):
        photos.setdefault(p["report_id"], []).append(p)
    alerted = {a["report_id"] for a in db.alerts.find({"report_id": {"$in": [r["_id"] for r in reports]}}, {"report_id": 1})}

    rows = []
    for r in reports:
        gd = r.get("gd") or {}
        own = photos.get(r["_id"], [])
        rows.append({
            "id": str(r["_id"]), "status": r["status"], "theft_type": r["theft_type"],
            "theft_en": THEFT_LABELS[r["theft_type"]][0], "theft_bn": THEFT_LABELS[r["theft_type"]][1],
            "occurred_at": r["occurred_at"], "submitted_at": r["submitted_at"],
            "thana": areas.get(r.get("thana_id")), "ward": areas.get(r.get("ward_id")),
            "landmark": r.get("landmark", ""), "description": r.get("description", ""),
            "stolen_items": r.get("stolen_items", ""),
            "gd": {"type": gd.get("type", ""), "number": gd.get("number", ""), "date": gd.get("date"),
                   "police_station": stations.get(gd.get("police_station_id"), "")},
            "gd_copies": [{"id": str(p["_id"]), "url": review_photo_url(r["_id"], p["_id"])}
                          for p in own if p.get("kind") == "gd_copy"],
            "item_photos": sum(1 for p in own if p.get("kind", "item") == "item"),
            "reason": r.get("reject_reason", ""), "alert_sent": r["_id"] in alerted,
        })

    counts: dict[str, int] = {}
    for r in reports:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    last_login = db.audit_logs.find_one({"action": "user.login", "actor_id": user["_id"]}, {"created_at": 1},
                                        sort=[("created_at", -1)])
    messages = list(db.user_messages.find({"user_id": user["_id"]}).sort("created_at", -1).limit(MESSAGES_SHOWN))
    senders = {u["_id"]: u["name_en"] for u in db.users.find(
        {"_id": {"$in": list({m.get("from_id") for m in messages})}}, {"name_en": 1})}
    return {
        "user": public_user(user, len(reports)) | {
            "phone_verified_at": user.get("phone_verified_at"),
            "last_login_at": (last_login or {}).get("created_at"),
            "nid": {"added": bool(user.get("nid_hash")), "last4": user.get("nid_last4", ""),
                    "added_at": user.get("nid_added_at")},
            "sms_areas": len((db.sms_follows.find_one({"user_id": user["_id"]}, {"area_ids": 1}) or {}).get("area_ids", [])),
            "notifications_on": db.push_subscriptions.count_documents({"user_id": user["_id"]}) > 0,
        },
        "report_counts": counts,
        "reports": rows,
        "messages": [message_view(m, senders) for m in messages],
    }


def send_message(admin: dict, user_id: str, text: str, by_sms: bool = False, now: datetime | None = None) -> dict:
    from app.modules.alerts.sms import gateway_ready, send_via_gateway  # the SMS phone used for alerts
    from app.modules.push.service import notify_user

    now = now or datetime.now(timezone.utc)
    db = get_db()
    user = _person(user_id)
    text = " ".join(text.split())  # one line, no extra spaces
    if not text:
        raise AppError(422, "invalid_input", "Write a message first.", {"text": "Write a message first."})
    if len(text) > MESSAGE_MAX:
        raise AppError(422, "invalid_input", f"Keep it under {MESSAGE_MAX} letters.",
                       {"text": f"Keep it under {MESSAGE_MAX} letters."})

    sms = "off"
    if by_sms:
        if not user.get("phone_verified_at") or user["status"] != "active":
            sms = "no_number"  # never text a number nobody confirmed
        elif not gateway_ready():
            sms = "not_set_up"
        else:
            try:
                send_via_gateway([user["phone"]], f"SafeZone: {text}")
                sms = "sent"
            except AppError:
                sms = "failed"
    message = {"user_id": user["_id"], "from_id": admin["_id"], "text": text, "created_at": now,
               "read_at": None, "sms": sms}
    message["_id"] = db.user_messages.insert_one(message).inserted_id
    pushed = notify_user(user["_id"], "Message from SafeZone", text[:120], "/me/reports")
    write_audit("user.message", "users", entity_id=user["_id"], actor_id=admin["_id"], actor_role="admin",
                after={"sms": sms, "push": pushed, "length": len(text)})
    return message_view(message, {admin["_id"]: admin.get("name_en", "SafeZone admin")}) | {"push_sent": pushed}


# ---------------------------------------------------------------- the person's own inbox
def my_messages(user: dict) -> dict:
    db = get_db()
    messages = list(db.user_messages.find({"user_id": user["_id"]}).sort("created_at", -1).limit(MESSAGES_SHOWN))
    return {"messages": [message_view(m) | {"from": "SafeZone"} for m in messages],
            "unread": db.user_messages.count_documents({"user_id": user["_id"], "read_at": None})}


def mark_read(user: dict, now: datetime | None = None) -> dict:
    get_db().user_messages.update_many({"user_id": user["_id"], "read_at": None},
                                       {"$set": {"read_at": now or datetime.now(timezone.utc)}})
    return {"unread": 0}
