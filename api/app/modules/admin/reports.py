"""
reports.py (admin) - the admin's "Reports" tab: every report, and what only an admin may do with one.

  list_reports()   all reports (any status), newest first, with search and filters
  add_report()     an admin enters a theft (e.g. one told to the police station or the helpline).
                   It is VERIFIED at once (an admin checked it), its public pin is moved 100-200 m like
                   every approved report, and - if the admin ticks "warn people nearby" - its alert is
                   created in the same transaction and sent by the alert job.
                   A GD is optional here; without one the report holds no GD.
  alert_draft()    the alert message "Send alert" will use (saved at approval, or the template), shown to the admin first
  alert_result()   after "Send alert": how far the alert reached (phones, towers, SMS, browser notifications)
  edit_report()    fix a report's type, time, landmark, description or stolen items
  remove_fake()    take a fake report down: status REJECTED, its GD freed, its pin removed from the public map,
                   and its alert removed from the public alert list (the warning was false). The victim is told.
                   Optionally the reporter's account is banned too.
  delete_report()  delete a report and everything attached to it (photos, alert, decisions) for good.
                   Only the audit log line stays (it holds no personal data).
  bulk()           remove-as-fake or delete many reports at once (up to 100). Each report is handled on its own,
                   so one that can't be changed (already removed, already deleted) is skipped with its reason
                   and the others still go through.

Verifiers can't do any of this: they only review, approve and ask for more information.
"""
import re
from datetime import date, datetime, time, timedelta, timezone

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app import storage
from app.audit import write_audit
from app.db import client, get_db
from app.errors import AppError
from app.jobs import wake_alert_worker
from app.modules.alerts.routes import public_alert
from app.modules.alerts.service import final_texts, new_alert, problems_in
from app.modules.alerts.text import template
from app.modules.areas.service import correct_area, find_area_ids, prefer_named_area
from app.modules.reports.checks import refresh_checks
from app.modules.reports.schemas import DHAKA
from app.modules.reports.service import gd_hash
from app.modules.review.decisions import move_point
from app.modules.review.service import _oid

PER_PAGE = 20
TAKEN_DOWN = ("REJECTED", "WITHDRAWN")


def erase_reports(report_ids: list[ObjectId]) -> dict:
    """Delete these reports and everything attached to them (photos and files, alerts, deliveries,
    simulated phone messages, decisions, GD scans). Used by "Delete" here and by the demo-data cleanup."""
    db = get_db()
    alert_ids = [a["_id"] for a in db.alerts.find({"report_id": {"$in": report_ids}}, {"_id": 1})]
    for photo in db.report_photos.find({"report_id": {"$in": report_ids}}, {"storage_key": 1}):
        storage.delete(photo["storage_key"])
    db.report_photos.delete_many({"report_id": {"$in": report_ids}})
    _erase_alerts(alert_ids)
    db.decisions.delete_many({"report_id": {"$in": report_ids}})
    for scan in db.gd_scans.find({"report_id": {"$in": report_ids}}, {"storage_key": 1}):  # Task 29
        storage.delete(scan["storage_key"])
    db.gd_scans.delete_many({"report_id": {"$in": report_ids}})
    return {"reports": db.reports.delete_many({"_id": {"$in": report_ids}}).deleted_count, "alerts": len(alert_ids)}


def _erase_alerts(alert_ids: list[ObjectId]) -> None:
    db = get_db()
    db.virtual_inbox.delete_many({"alert_id": {"$in": alert_ids}})
    db.alert_deliveries.delete_many({"alert_id": {"$in": alert_ids}})
    db.alerts.delete_many({"_id": {"$in": alert_ids}})


def _row(r: dict, names: dict, people: dict) -> dict:
    lng, lat = r["location"]["coordinates"]
    owner = people.get(r.get("user_id"))
    return {
        "id": str(r["_id"]), "status": r["status"], "theft_type": r["theft_type"],
        "occurred_at": r["occurred_at"], "submitted_at": r["submitted_at"],
        "thana": names.get(r.get("thana_id"), {}), "lat": lat, "lng": lng,
        "landmark": r.get("landmark", ""), "description": r.get("description", ""), "stolen_items": r.get("stolen_items", ""),
        "gd_number": r["gd"].get("number", ""), "risk": (r.get("risk") or {}).get("level", ""),
        "source": "admin" if r.get("added_by") else "victim",
        "reporter": {"id": str(owner["_id"]), "name_en": owner["name_en"], "status": owner["status"]} if owner else None,
        "removed_as_fake": bool(r.get("removed_as_fake")), "reject_reason": r.get("reject_reason", ""),
        "is_demo": bool(r.get("is_demo")),
    }


def list_reports(status: str | None = None, theft_type: str | None = None, q: str = "", page: int = 1) -> dict:
    db = get_db()
    query: dict = {}
    if status:
        query["status"] = status
    if theft_type:
        query["theft_type"] = theft_type
    if q.strip():
        words = re.escape(q.strip())
        query["$or"] = [{"landmark": {"$regex": words, "$options": "i"}}, {"description": {"$regex": words, "$options": "i"}},
                        {"gd.number": {"$regex": words, "$options": "i"}}]
    rows = list(db.reports.find(query).sort("submitted_at", -1).skip((page - 1) * PER_PAGE).limit(PER_PAGE))
    return {"page": page, "per_page": PER_PAGE, "total": db.reports.count_documents(query), "reports": _rows(rows)}


def _rows(rows: list[dict]) -> list[dict]:
    """The rows for the admin list, with the thana's name and the reporter's name and account status."""
    db = get_db()
    names = {a["_id"]: {"name_en": a["name_en"], "name_bn": a.get("name_bn", "")}
             for a in db.areas.find({"_id": {"$in": [r.get("thana_id") for r in rows]}}, {"name_en": 1, "name_bn": 1})}
    people = {u["_id"]: u for u in db.users.find({"_id": {"$in": [r.get("user_id") for r in rows if r.get("user_id")]}},
                                                {"name_en": 1, "status": 1})}
    alerts = {a["report_id"]: a["status"] for a in db.alerts.find({"report_id": {"$in": [r["_id"] for r in rows]}},
                                                                  {"report_id": 1, "status": 1})}
    return [_row(r, names, people) | {"alert": alerts.get(r["_id"])} for r in rows]


def _report(report_id: str) -> dict:
    report = get_db().reports.find_one({"_id": _oid(report_id)})
    if not report:
        raise AppError(404, "report_not_found", "This report does not exist.")
    return report


def _one(report_id: ObjectId) -> dict:
    return _rows([get_db().reports.find_one({"_id": report_id})])[0]


# ---------------------------------------------------------------- add
def add_report(admin: dict, data: dict, now: datetime | None = None) -> dict:
    """data: theft_type, occurred_at (UTC), lat, lng, landmark, description, stolen_items, send_alert,
    gd (None or {type, number, date, police_station})."""
    now = now or datetime.now(timezone.utc)
    db = get_db()
    problems: dict[str, str] = {}
    if data["occurred_at"] > now + timedelta(minutes=5):
        problems["occurred_at"] = "The theft time can't be in the future."
    place = find_area_ids(data["lat"], data["lng"])
    if not place["thana_id"]:
        problems["location"] = "Pick a place inside Dhaka city."
    gd = data.get("gd")
    station = None
    if gd:
        station = db.police_stations.find_one({"code": gd["police_station"], "is_active": True})
        if not station:
            problems["gd_police_station"] = "Choose a police station from the list."
    if problems:
        raise AppError(422, "invalid_input", "Some details need fixing.", problems)

    place = prefer_named_area(place, data.get("landmark", ""), data.get("description", ""))
    oid = ObjectId()
    lng, lat = data["lng"], data["lat"]
    public_lng, public_lat = move_point(lng, lat)
    gd_day: date = gd["date"] if gd else data["occurred_at"].astimezone(DHAKA).date()
    report = {
        "_id": oid, "user_id": None, "status": "VERIFIED", "theft_type": data["theft_type"],
        "occurred_at": data["occurred_at"], "submitted_at": now, "verified_at": now,
        "location": {"type": "Point", "coordinates": [lng, lat]},
        "public_location": {"type": "Point", "coordinates": [public_lng, public_lat]},
        "thana_id": place["thana_id"], "ward_id": place["ward_id"],
        "landmark": data.get("landmark", ""), "description": data.get("description", ""),
        "stolen_items": data.get("stolen_items", ""),
        "gd": {"type": gd["type"] if gd else "GD", "number": gd["number"] if gd else "",
               "date": datetime.combine(gd_day, time(0), tzinfo=DHAKA).astimezone(timezone.utc),
               "police_station_id": station["_id"] if station else None},
        # Without a GD the report holds none (gd_active false), so its made-up key can never clash
        "gd_hash": gd_hash(gd["type"], gd["number"], station["code"], gd_day.year) if gd else f"admin:{oid}",
        "gd_active": bool(gd),
        "checks": [], "risk": {}, "gd_scan_id": None, "is_demo": False,
        "decided_by": admin["_id"], "added_by": admin["_id"],
    }
    texts = final_texts(report, None, None) if data.get("send_alert") else None
    if texts:
        report["alert_text"] = texts
    try:
        with client.start_session() as session, session.start_transaction():
            db.reports.insert_one(report, session=session)
            db.decisions.insert_one({"report_id": oid, "verifier_id": admin["_id"], "decision": "approve",
                                     "reason": "", "note": "Added by an admin", "created_at": now}, session=session)
            write_audit("report.add", "reports", entity_id=oid, actor_id=admin["_id"], actor_role="admin",
                        after={"status": "VERIFIED", "alert": bool(texts)}, session=session)
            if texts:
                db.alerts.insert_one(new_alert(report, texts, now), session=session)
    except DuplicateKeyError:
        raise AppError(409, "gd_already_reported", "This GD is already on another report. Each GD can be reported once.",
                       {"gd_number": "This GD is already on another report."})
    refresh_checks(oid)
    if texts:
        wake_alert_worker()
    return _one(oid)


# ---------------------------------------------------------------- send the alert later
def send_alert(admin: dict, report_id: str, text_en: str | None = None, text_bn: str | None = None,
               now: datetime | None = None) -> dict:
    """The admin's "Send alert" for an approved report that has no alert yet (an admin's approval, or a
    report the admin added without one). Uses the text saved at approval unless a new text is given."""
    now = now or datetime.now(timezone.utc)
    db = get_db()
    report = _report(report_id)
    if report["status"] != "VERIFIED":
        raise AppError(409, "not_verified", "Only an approved report that has no alert yet can send one.")
    if db.alerts.find_one({"report_id": report["_id"]}, {"_id": 1}):
        raise AppError(409, "alert_exists", "This report's alert was already sent.")
    report = correct_area(report)  # the area named in the details (a report made before 8 Dec 2026, or edited)
    saved = report.get("alert_text") or {}
    use_saved = text_en is None and text_bn is None and bool(saved)
    if use_saved:
        text_en, text_bn = saved.get("en"), saved.get("bn")
    texts = final_texts(report, text_en, text_bn)  # privacy-checked again
    if use_saved and saved.get("source"):
        texts["source"] = saved["source"]  # the text saved at verification: still "template" if nobody edited it
    try:
        with client.start_session() as session, session.start_transaction():
            db.reports.update_one({"_id": report["_id"]}, {"$set": {"alert_text": texts}}, session=session)
            db.alerts.insert_one(new_alert(report, texts, now), session=session)
            write_audit("report.send_alert", "reports", entity_id=report["_id"], actor_id=admin["_id"], actor_role="admin",
                        after={"alert": "queued"}, session=session)
    except DuplicateKeyError:  # pressed twice at the same moment
        raise AppError(409, "alert_exists", "This report's alert was already sent.")
    wake_alert_worker()
    return _one(report["_id"])


def alert_draft(report_id: str) -> dict:
    """The message "Send alert" would send now: the text saved at approval, else the template. The admin can edit it."""
    report = correct_area(_report(report_id))
    saved = report.get("alert_text") or {}
    texts = ({"text_en": saved["en"], "text_bn": saved["bn"]} if saved.get("en") and saved.get("bn") else template(report))
    return {**texts, "problems": problems_in(report, texts["text_en"], texts["text_bn"]),
            "can_send": report["status"] == "VERIFIED" and not get_db().alerts.find_one({"report_id": report["_id"]}, {"_id": 1})}


def alert_result(report_id: str) -> dict:
    """The report's alert and how far it reached. The alert job sends it a few seconds after "Send alert"."""
    alert = get_db().alerts.find_one({"report_id": _oid(report_id)})
    if not alert:
        raise AppError(404, "alert_not_found", "This report has no alert yet.")
    return public_alert(alert)


# ---------------------------------------------------------------- edit
def edit_report(admin: dict, report_id: str, changes: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    report = _report(report_id)
    clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in changes.items() if v is not None}
    clean = {k: v for k, v in clean.items() if report.get(k) != v}  # only what really changed (the form sends every field)
    if "occurred_at" in clean and clean["occurred_at"] > now + timedelta(minutes=5):
        raise AppError(422, "invalid_input", "Some details need fixing.", {"occurred_at": "The theft time can't be in the future."})
    if not clean:
        return _one(report["_id"])
    clean["edited_at"] = now
    get_db().reports.update_one({"_id": report["_id"]}, {"$set": clean})
    write_audit("report.edit", "reports", entity_id=report["_id"], actor_id=admin["_id"], actor_role="admin",
                after={"changed": sorted(k for k in clean if k != "edited_at")})  # R8: names of fields, never values
    return _one(report["_id"])


# ---------------------------------------------------------------- remove a fake report
def remove_fake(admin: dict, report_id: str, reason: str, ban_reporter: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    db = get_db()
    report = _report(report_id)
    if report["status"] in TAKEN_DOWN:
        raise AppError(409, "already_removed", "This report is already rejected or withdrawn.")
    text = reason.strip()
    alert_ids = [a["_id"] for a in db.alerts.find({"report_id": report["_id"]}, {"_id": 1})]
    with client.start_session() as session, session.start_transaction():
        db.reports.update_one({"_id": report["_id"]}, {
            "$set": {"status": "REJECTED", "gd_active": False, "public_location": None, "decided_by": admin["_id"],
                     "removed_as_fake": True, "reject_reason": f"Removed as a fake report: {text}"},
            "$unset": {"claim": ""}}, session=session)
        db.decisions.insert_one({"report_id": report["_id"], "verifier_id": admin["_id"], "decision": "reject",
                                 "reason": f"fake: {text}", "note": "Removed by an admin", "created_at": now}, session=session)
        write_audit("report.remove", "reports", entity_id=report["_id"], actor_id=admin["_id"], actor_role="admin",
                    after={"status": "REJECTED", "was": report["status"], "alerts_removed": len(alert_ids)}, session=session)
    _erase_alerts(alert_ids)  # the warning was false: it leaves the public alert list too

    banned = False
    if ban_reporter and report.get("user_id"):
        from app.modules.admin.people import ban
        owner = db.users.find_one({"_id": report["user_id"], "status": "active"}, {"_id": 1})
        if owner and owner["_id"] != admin["_id"]:
            ban(admin, str(owner["_id"]), f"Fake report: {text}", remove_waiting=True, now=now)
            banned = True
    if not banned:  # a banned person is logged out, so the notice only makes sense for the others
        from app.modules.review.decisions import _tell_victim
        _tell_victim(report, "Your SafeZone report was removed", f"An admin removed it. Reason: {text}")
    return _one(report["_id"]) | {"alerts_removed": len(alert_ids), "reporter_banned": banned}


# ---------------------------------------------------------------- delete for good
def delete_report(admin: dict, report_id: str) -> dict:
    report = _report(report_id)
    result = erase_reports([report["_id"]])
    write_audit("report.delete", "reports", entity_id=report["_id"], actor_id=admin["_id"], actor_role="admin",
                after={"status_was": report["status"], "alerts": result["alerts"]})
    return {"id": report_id, "deleted": True, **result}



# ---------------------------------------------------------------- many at once
def bulk(admin: dict, report_ids: list[str], action: str, reason: str = "", ban_reporters: bool = False) -> dict:
    done: list[str] = []
    skipped: list[dict] = []
    reporters: set[str] = set()
    for report_id in dict.fromkeys(report_ids):  # the same id twice counts once
        try:
            if action == "remove":
                row = remove_fake(admin, report_id, reason)
                if row["reporter"]:
                    reporters.add(row["reporter"]["id"])
            else:
                delete_report(admin, report_id)
            done.append(report_id)
        except AppError as error:
            skipped.append({"id": report_id, "reason": error.message})

    # Ban AFTER all the removals: banning also removes that person's waiting reports,
    # which would otherwise make the next reports in the list look "already removed"
    banned = 0
    if ban_reporters:
        from app.modules.admin.people import ban
        for uid in reporters:
            owner = get_db().users.find_one({"_id": ObjectId(uid), "status": "active"}, {"_id": 1})
            if owner and owner["_id"] != admin["_id"]:
                ban(admin, uid, f"Fake reports: {reason.strip()}", remove_waiting=True)
                banned += 1
    return {"action": action, "done": done, "skipped": skipped, "reporters_banned": banned}
