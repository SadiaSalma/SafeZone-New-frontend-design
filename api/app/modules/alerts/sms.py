"""
sms.py (alerts) - SMS alerts through our own Android phone. Two phone apps can do it (SMS_ALERT_GATEWAY in .env):

  smsgate  - the free "SMS Gateway for Android" app (SMSGate), reached over Wi-Fi/hotspot or its cloud
  textbee  - the textbee app (https://textbee.dev): the server asks textbee's website, textbee wakes the
             phone. Works from a cloud server too. Free plan: 50 SMS a day, 300 a month (each number counts).

How it works (the laptop has no SIM card):

    SafeZone backend --> the phone app --phone's SIM--> SMS to the test numbers / followers

  1. When an alert is sent (sender.py), sms_for_alert() takes the alert's English (or Bangla) text.
  2. It sends ONE request to the phone app with the text and the numbers
     (SMSGate: {"textMessage": {"text": ...}, "phoneNumbers": [...]} + username/password;
      textbee: {"recipients": [...], "message": ...} + the x-api-key header).
  3. The app answers with a message id and sends the SMS with the phone's SIM.
  4. We save one delivery record (channel "sms"). If the alert job runs again for the same alert,
     the record shows the SMS already went out, so nobody gets it twice.

Who gets the SMS:
  - the TEST NUMBERS in .env (SMS_ALERT_NUMBERS), for every alert (demo);
  - users who chose "SMS" for the alert's thana or ward (push/sms_follow.py), on their verified number,
    in the language they chose: at most SMS_FOLLOWER_MAX per alert, so the SIM's balance stays safe.
If the phone is off or unreachable, the alert is still sent by push and to the simulated phones;
only the SMS part is marked failed (an SMS problem must never stop an alert).
"""
from datetime import datetime, timezone

import httpx
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from app.config import settings
from app.db import get_db
from app.errors import AppError
from app.modules.auth.schemas import normalize_phone
from app.modules.push.sms_follow import followers_for
from app.notify import mask_phone

TARGET = "test_numbers"  # the delivery record's target: the list of test numbers in .env


def alert_numbers() -> list[str]:
    """The test numbers from .env as '+8801XXXXXXXXX'. Wrong-looking numbers are skipped; repeats removed."""
    numbers: list[str] = []
    for raw in settings.sms_alert_numbers.split(","):
        if not raw.strip():
            continue
        try:
            phone = normalize_phone(raw)
        except ValueError:
            continue
        if phone not in numbers:
            numbers.append(phone)
    return numbers[: max(settings.sms_alert_max, 0)]


def gateway_ready() -> bool:
    if not settings.sms_alerts:
        return False
    if settings.sms_alert_gateway == "textbee":
        return bool(settings.textbee_api_key)
    return bool(settings.smsgate_url and settings.smsgate_user and settings.smsgate_password)


def send_via_gateway(numbers: list[str], text: str) -> str:
    """Ask the phone app to send `text` to `numbers`. Returns the app's message id. Raises AppError on failure."""
    if settings.sms_alert_gateway == "textbee":
        return _send_via_textbee(numbers, text)
    try:
        answer = httpx.post(
            settings.smsgate_url,
            json={"textMessage": {"text": text}, "phoneNumbers": numbers},
            auth=(settings.smsgate_user, settings.smsgate_password),
            timeout=settings.smsgate_timeout_seconds,
        )
    except httpx.HTTPError as error:  # phone off, wrong address, not on the same network ...
        raise AppError(502, "sms_gateway_unreachable", "The SMS phone could not be reached.") from error
    if answer.status_code == 401:
        raise AppError(502, "sms_gateway_login", "The SMS phone refused the username or password.")
    if answer.status_code >= 300:
        raise AppError(502, "sms_gateway_failed", f"The SMS phone answered {answer.status_code}.")
    try:
        return str(answer.json().get("id", ""))
    except ValueError:
        return ""


def _send_via_textbee(numbers: list[str], text: str) -> str:
    """Ask textbee to send `text` to `numbers` from our phone. Returns textbee's batch id ("" if it gives none)."""
    try:
        answer = httpx.post(
            settings.textbee_api_url,
            json={"recipients": numbers, "message": text},
            headers={"x-api-key": settings.textbee_api_key},
            timeout=settings.textbee_timeout_seconds,
        )
    except httpx.HTTPError as error:  # no internet, textbee down, too slow
        raise AppError(502, "sms_gateway_unreachable", "textbee could not be reached.") from error
    if answer.status_code in (401, 403):
        raise AppError(502, "sms_gateway_login", "textbee refused the API key.")
    if answer.status_code == 429:
        raise AppError(502, "sms_gateway_limit", "textbee's SMS limit is used up (free plan: 50 a day, 300 a month).")
    if answer.status_code >= 300:
        raise AppError(502, "sms_gateway_failed", f"textbee answered {answer.status_code}.")
    try:
        data = answer.json().get("data") or {}
        return str(data.get("smsBatchId", "") if isinstance(data, dict) else "")
    except ValueError:
        return ""


def alert_text(alert: dict) -> str:
    return alert["text_bn"] if settings.sms_alert_language == "bn" else alert["text_en"]


def sms_for_alert(alert: dict) -> tuple[int, int]:
    """Send the alert by SMS to the test numbers. Returns (sent, failed). Safe to run again for the same alert.
    Never raises: an SMS problem (phone off, database rule, anything) must not stop the alert itself."""
    if not gateway_ready():
        return 0, 0
    numbers = alert_numbers()
    if not numbers:
        return 0, 0
    try:
        return _send_and_record(alert, numbers, alert_text(alert), TARGET)
    except PyMongoError:
        return 0, len(numbers)


def sms_for_followers(alert: dict) -> tuple[int, int]:
    """Send the alert by SMS to the users who chose SMS for its thana or ward. Returns (sent, failed).
    One gateway request per language. Safe to run again; never raises."""
    if not gateway_ready():
        return 0, 0
    try:
        report = get_db().reports.find_one({"_id": alert["report_id"]}, {"thana_id": 1, "ward_id": 1}) or {}
        area_ids = [i for i in (report.get("thana_id"), report.get("ward_id")) if i]
        if not area_ids:
            return 0, 0
        people = followers_for(area_ids, skip=set(alert_numbers()))  # test numbers already got it
        sent = failed = 0
        for lang in ("en", "bn"):
            numbers = [phone for phone, chosen in people if chosen == lang]
            if numbers:
                ok, bad = _send_and_record(alert, numbers, alert["text_bn" if lang == "bn" else "text_en"],
                                           f"followers_{lang}")
                sent, failed = sent + ok, failed + bad
        return sent, failed
    except PyMongoError:
        return 0, 0


def _send_and_record(alert: dict, numbers: list[str], text: str, target: str) -> tuple[int, int]:
    db = get_db()
    key = {"alert_id": alert["_id"], "channel": "sms", "target": target}
    done = db.alert_deliveries.find_one({**key, "status": "sent"})
    if done:  # an earlier attempt of the alert job already sent it
        return done.get("count", 0), 0
    now = datetime.now(timezone.utc)
    try:
        message_id = send_via_gateway(numbers, text)
    except AppError as error:
        db.alert_deliveries.update_one(key, {"$set": {"count": 0, "status": "failed", "error": error.code,
                                                      "sent_at": None}}, upsert=True)
        return 0, len(numbers)
    db.alert_deliveries.find_one_and_update(
        key, {"$set": {"count": len(numbers), "status": "sent", "error": "", "gateway_id": message_id, "sent_at": now}},
        upsert=True, return_document=ReturnDocument.AFTER)
    return len(numbers), 0


def send_test_sms() -> dict:
    """Admin button / Swagger: one test SMS to the test numbers, to check the settings and the phone."""
    if not gateway_ready():
        needs = ("SMS_ALERTS=true and TEXTBEE_API_KEY" if settings.sms_alert_gateway == "textbee"
                 else "SMS_ALERTS, SMSGATE_URL, SMSGATE_USER and SMSGATE_PASSWORD")
        raise AppError(409, "sms_alerts_off", f"SMS alerts are not set up. Fill {needs} in api/.env.")
    numbers = alert_numbers()
    if not numbers:
        raise AppError(409, "sms_no_numbers", "Add at least one test number to SMS_ALERT_NUMBERS in api/.env.")
    message_id = send_via_gateway(numbers, "SafeZone test: SMS alerts are working. No action needed.")
    return {"sent_to": [mask_phone(n) for n in numbers], "gateway_id": message_id}
