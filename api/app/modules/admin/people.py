"""
people.py (admin) - every account, for the admin's "Users" tab.

  list_users()     search all accounts (victims, verifiers, admins) by name or phone, filter by role / status
  ban()            block an account: it is logged out everywhere at once and can't log in again.
                   A reason is required (kept for the other admins). Optionally the person's reports that
                   are still waiting for review are removed too (a spammer's fake reports leave the queue).
  unban()          let the account log in again
  remove_staff()   remove a verifier or admin for good: they can never log in again, their phone number
                   is freed, and any report they were holding goes back to the queue. Their NAME stays,
                   so the audit log still shows who did what.

Admins can't ban or remove themselves (so the last admin can't lock everybody out by mistake).
Every action is written to the audit log.
"""
import re
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument

from app.audit import write_audit
from app.db import get_db
from app.errors import AppError
from app.modules.auth.repository import revoke_all_sessions

PER_PAGE = 25
WAITING = ("PENDING_REVIEW", "NEEDS_INFO")


def _target(admin: dict, user_id: str) -> dict:
    try:
        oid = ObjectId(user_id)
    except (InvalidId, TypeError):
        raise AppError(404, "user_not_found", "This account does not exist.")
    if oid == admin["_id"]:
        raise AppError(409, "not_yourself", "You can't do this to your own account.")
    user = get_db().users.find_one({"_id": oid, "status": {"$ne": "deleted"}})
    if not user:
        raise AppError(404, "user_not_found", "This account does not exist.")
    return user


def public_user(u: dict, reports: int = 0) -> dict:
    return {"id": str(u["_id"]), "name_en": u["name_en"], "name_bn": u.get("name_bn", ""), "phone": u["phone"],
            "role": u["role"], "status": u["status"], "created_at": u.get("created_at"),
            "nid_added": bool(u.get("nid_hash")), "reports": reports,
            "ban_reason": u.get("ban_reason", ""), "banned_at": u.get("banned_at")}


def list_users(role: str | None = None, status: str | None = None, q: str = "", page: int = 1) -> dict:
    db = get_db()
    query: dict = {"status": {"$ne": "deleted"}}
    if role:
        query["role"] = role
    if status:
        query["status"] = status
    if q.strip():
        words = re.escape(q.strip())
        query["$or"] = [{"name_en": {"$regex": words, "$options": "i"}}, {"name_bn": {"$regex": words}},
                        {"phone": {"$regex": words}}]
    rows = list(db.users.find(query).sort("created_at", -1).skip((page - 1) * PER_PAGE).limit(PER_PAGE))
    counts = {r["_id"]: r["n"] for r in db.reports.aggregate([
        {"$match": {"user_id": {"$in": [u["_id"] for u in rows]}}}, {"$group": {"_id": "$user_id", "n": {"$sum": 1}}}])}
    return {"page": page, "per_page": PER_PAGE, "total": db.users.count_documents(query),
            "users": [public_user(u, counts.get(u["_id"], 0)) for u in rows]}


def ban(admin: dict, user_id: str, reason: str, remove_waiting: bool = False, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    db = get_db()
    target = _target(admin, user_id)
    updated = db.users.find_one_and_update(
        {"_id": target["_id"]},
        {"$set": {"status": "suspended", "ban_reason": reason.strip(), "banned_at": now, "banned_by": admin["_id"]}},
        return_document=ReturnDocument.AFTER)
    revoke_all_sessions(target["_id"], now)  # logged out everywhere at once
    removed = 0
    if remove_waiting:
        removed = db.reports.update_many(
            {"user_id": target["_id"], "status": {"$in": list(WAITING)}},
            {"$set": {"status": "REJECTED", "gd_active": False, "decided_by": admin["_id"], "removed_as_fake": True,
                      "reject_reason": "Removed by an admin: the account was banned."},
             "$unset": {"claim": ""}}).modified_count
    write_audit("user.ban", "users", entity_id=target["_id"], actor_id=admin["_id"], actor_role="admin",
                after={"status": "suspended", "reports_removed": removed})
    return public_user(updated) | {"reports_removed": removed}


def unban(admin: dict, user_id: str) -> dict:
    db = get_db()
    target = _target(admin, user_id)
    if target["status"] != "suspended":
        raise AppError(409, "not_banned", "This account is not banned.")
    updated = db.users.find_one_and_update(
        {"_id": target["_id"]},
        {"$set": {"status": "active"}, "$unset": {"ban_reason": "", "banned_at": "", "banned_by": ""}},
        return_document=ReturnDocument.AFTER)
    write_audit("user.unban", "users", entity_id=target["_id"], actor_id=admin["_id"], actor_role="admin",
                after={"status": "active"})
    return public_user(updated)


def remove_staff(admin: dict, user_id: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    db = get_db()
    target = _target(admin, user_id)
    if target["role"] not in ("verifier", "admin"):
        raise AppError(409, "not_staff", "Only verifiers and admins can be removed here. Ban a victim's account instead.")
    db.users.update_one({"_id": target["_id"]}, {"$set": {
        "phone": f"deleted:{target['_id']}", "password_hash": "deleted", "status": "deleted", "deleted_at": now}})
    revoke_all_sessions(target["_id"], now)
    db.sessions.delete_many({"user_id": target["_id"]})
    # A report they were holding goes straight back to the queue
    released = db.reports.update_many({"claim.by": target["_id"]}, {"$unset": {"claim": ""}}).modified_count
    write_audit("staff.remove", "users", entity_id=target["_id"], actor_id=admin["_id"], actor_role="admin",
                after={"role": target["role"], "status": "deleted", "reports_released": released})
    return {"id": str(target["_id"]), "removed": True, "reports_released": released}
