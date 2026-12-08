"""
helpers.py - small helpers shared by several test files.

admin_sends_alert(): since 8 Dec 2026 a verifier only VERIFIES a report; the alert goes out when an
admin approves it with "Send alert" (app/modules/admin/reports.py send_alert). Tests that need a sent
alert verify the report as a verifier first, then call this.
"""
from bson import ObjectId

from app.db import get_db
from app.modules.admin.reports import send_alert


def admin_sends_alert(report_id) -> dict:
    """Press the admin's "Send alert" for this verified report (queues the alert for the alert job)."""
    admin = get_db().users.find_one({"role": "admin"}, {"_id": 1}) or {"_id": ObjectId()}
    return send_alert({"_id": admin["_id"], "role": "admin"}, str(report_id))
