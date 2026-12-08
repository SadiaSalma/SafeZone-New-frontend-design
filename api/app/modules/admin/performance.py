"""
performance.py (admin) - "Verifier performance": how each verifier (and admin) reviewed reports.

For the chosen period (7, 30 or 90 days) and each staff member:
  approved / asked_info / rejected   how many decisions of each kind
  average_minutes                    average time from "the report arrived" to this person's decision
  removed_later                      reports this person APPROVED that an admin later removed as fake
                                     (the most useful quality number: a high share means approvals need more care)
  last_decision_at                   when they last decided anything (any period)

Every active verifier is listed, even with zero decisions (so an idle verifier is visible).
Admin actions that are not reviews ("Added by an admin", "Removed by an admin") are not counted.
"""
from datetime import datetime, timedelta, timezone

from app.db import get_db

NOT_REVIEWS = ["Added by an admin", "Removed by an admin"]


def verifier_performance(days: int = 30, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    db = get_db()
    since = now - timedelta(days=days)
    decisions = list(db.decisions.find({"created_at": {"$gte": since}, "note": {"$nin": NOT_REVIEWS}},
                                       {"report_id": 1, "verifier_id": 1, "decision": 1, "created_at": 1}))
    reports = {r["_id"]: r for r in db.reports.find({"_id": {"$in": list({d["report_id"] for d in decisions})}},
                                                    {"submitted_at": 1, "removed_as_fake": 1})}
    deciders = {d["verifier_id"] for d in decisions}
    staff = list(db.users.find({"$or": [{"_id": {"$in": list(deciders)}},
                                        {"role": "verifier", "status": {"$ne": "deleted"}}]},
                               {"name_en": 1, "name_bn": 1, "role": 1, "status": 1}))
    last = {row["_id"]: row["at"] for row in db.decisions.aggregate([
        {"$match": {"verifier_id": {"$in": [s["_id"] for s in staff]}, "note": {"$nin": NOT_REVIEWS}}},
        {"$group": {"_id": "$verifier_id", "at": {"$max": "$created_at"}}}])}

    def summary(mine: list[dict]) -> dict:
        minutes = [(d["created_at"] - reports[d["report_id"]]["submitted_at"]).total_seconds() / 60
                   for d in mine if d["report_id"] in reports]
        approved = [d for d in mine if d["decision"] == "approve"]
        return {
            "approved": len(approved),
            "asked_info": sum(d["decision"] == "ask_info" for d in mine),
            "rejected": sum(d["decision"] == "reject" for d in mine),
            "total": len(mine),
            "average_minutes": round(sum(minutes) / len(minutes)) if minutes else None,
            "removed_later": sum(bool(reports.get(d["report_id"], {}).get("removed_as_fake")) for d in approved),
        }

    rows = []
    for person in staff:
        mine = [d for d in decisions if d["verifier_id"] == person["_id"]]
        rows.append({"id": str(person["_id"]), "name_en": person["name_en"], "name_bn": person.get("name_bn", ""),
                     "role": person["role"], "status": person["status"], "last_decision_at": last.get(person["_id"]),
                     **summary(mine)})
    rows.sort(key=lambda r: (-r["total"], r["name_en"]))
    return {"days": days, "since": since, "team": summary(decisions), "people": rows}
