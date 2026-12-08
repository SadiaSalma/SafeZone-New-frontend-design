"""
Tests for SMS alerts through our own Android phone (SMSGate app).
No real SMS is ever sent: the phone is replaced by a pretend one (FakePhone).
"""
from datetime import datetime, timezone

import httpx
import pytest
from bson import ObjectId
from pymongo.errors import PyMongoError

from app.config import settings
from app.db import database_status, get_db
from app.errors import AppError
from app.modules.alerts import sms
from app.setup_db import apply_schema

pytestmark = pytest.mark.skipif(
    not database_status()["ok"],
    reason="Database not running. Start it: Terminal -> Run Task -> 'SafeZone: start database'",
)


class FakePhone:
    """Stands in for the SMSGate app: remembers every request and answers like the real app."""

    def __init__(self, status=202, fail=False):
        self.calls: list[dict] = []
        self.status = status
        self.fail = fail

    def __call__(self, url, json=None, auth=None, timeout=None):
        if self.fail:
            raise httpx.ConnectError("phone not reachable")
        self.calls.append({"url": url, "json": json, "auth": auth})
        return httpx.Response(self.status, json={"id": "msg-1", "state": "Pending"})


@pytest.fixture(scope="module", autouse=True)
def db():
    database = get_db()
    assert database.name == "safezone_test"
    database.client.drop_database(database.name)
    apply_schema(database)  # the real rules: channel "sms" must be allowed
    yield database
    database.client.drop_database(database.name)


@pytest.fixture(autouse=True)
def sms_on(db, monkeypatch):
    db.alert_deliveries.delete_many({})
    monkeypatch.setattr(settings, "sms_alerts", True)
    monkeypatch.setattr(settings, "sms_alert_gateway", "smsgate")  # .env may say textbee; these tests are SMSGate
    monkeypatch.setattr(settings, "smsgate_url", "http://10.0.0.5:8080/message")
    monkeypatch.setattr(settings, "smsgate_user", "sms")
    monkeypatch.setattr(settings, "smsgate_password", "secret")
    monkeypatch.setattr(settings, "sms_alert_numbers", "01712345678, +8801812345678")
    monkeypatch.setattr(settings, "sms_alert_language", "en")
    monkeypatch.setattr(settings, "sms_alert_max", 20)


def fake_alert() -> dict:
    return {"_id": ObjectId(), "text_en": "SafeZone alert: Phone snatching near Mirpur.",
            "text_bn": "সেফজোন সতর্কবার্তা: মিরপুর", "queued_at": datetime.now(timezone.utc)}


def use_phone(monkeypatch, phone: FakePhone) -> FakePhone:
    monkeypatch.setattr(sms.httpx, "post", phone)
    return phone


def test_numbers_are_cleaned_repeats_and_wrong_ones_dropped(monkeypatch):
    monkeypatch.setattr(settings, "sms_alert_numbers", "01712345678, 8801712345678, 12345, , 01812-345678")
    assert sms.alert_numbers() == ["+8801712345678", "+8801812345678"]
    monkeypatch.setattr(settings, "sms_alert_max", 1)
    assert sms.alert_numbers() == ["+8801712345678"]


def test_switched_off_sends_nothing(monkeypatch):
    phone = use_phone(monkeypatch, FakePhone())
    monkeypatch.setattr(settings, "sms_alerts", False)
    assert sms.sms_for_alert(fake_alert()) == (0, 0)
    assert phone.calls == []


def test_alert_goes_to_the_phone_once(db, monkeypatch):
    phone = use_phone(monkeypatch, FakePhone())
    alert = fake_alert()
    assert sms.sms_for_alert(alert) == (2, 0)
    call = phone.calls[0]
    assert call["url"] == "http://10.0.0.5:8080/message"
    assert call["auth"] == ("sms", "secret")
    assert call["json"] == {"textMessage": {"text": alert["text_en"]}, "phoneNumbers": ["+8801712345678", "+8801812345678"]}
    record = db.alert_deliveries.find_one({"alert_id": alert["_id"], "channel": "sms"})
    assert record["status"] == "sent" and record["count"] == 2 and record["gateway_id"] == "msg-1"

    # the alert job runs again (a retry): nobody gets the SMS twice
    assert sms.sms_for_alert(alert) == (2, 0)
    assert len(phone.calls) == 1


def test_bangla_text_when_chosen(monkeypatch):
    phone = use_phone(monkeypatch, FakePhone())
    monkeypatch.setattr(settings, "sms_alert_language", "bn")
    alert = fake_alert()
    sms.sms_for_alert(alert)
    assert phone.calls[0]["json"]["textMessage"]["text"] == alert["text_bn"]


@pytest.mark.parametrize("phone", [FakePhone(fail=True), FakePhone(status=401), FakePhone(status=500)])
def test_phone_problem_is_recorded_not_raised(db, monkeypatch, phone):
    use_phone(monkeypatch, phone)
    alert = fake_alert()
    assert sms.sms_for_alert(alert) == (0, 2)  # no exception: the rest of the alert still goes out
    record = db.alert_deliveries.find_one({"alert_id": alert["_id"], "channel": "sms"})
    assert record["status"] == "failed" and record["error"].startswith("sms_gateway")


def test_database_problem_never_stops_the_alert(monkeypatch):
    use_phone(monkeypatch, FakePhone())

    def broken(*args, **kwargs):
        raise PyMongoError("document failed validation")

    monkeypatch.setattr(sms, "_send_and_record", broken)
    assert sms.sms_for_alert(fake_alert()) == (0, 2)


def test_failed_sms_is_tried_again_on_the_next_run(db, monkeypatch):
    alert = fake_alert()
    use_phone(monkeypatch, FakePhone(fail=True))
    assert sms.sms_for_alert(alert) == (0, 2)
    phone = use_phone(monkeypatch, FakePhone())
    assert sms.sms_for_alert(alert) == (2, 0)
    assert len(phone.calls) == 1
    assert db.alert_deliveries.count_documents({"alert_id": alert["_id"], "channel": "sms"}) == 1


def test_test_sms_checks_the_settings(monkeypatch):
    phone = use_phone(monkeypatch, FakePhone())
    result = sms.send_test_sms()
    assert result == {"sent_to": ["017*****678", "018*****678"], "gateway_id": "msg-1"}  # numbers masked
    assert len(phone.calls) == 1

    monkeypatch.setattr(settings, "sms_alert_numbers", "")
    with pytest.raises(AppError) as error:
        sms.send_test_sms()
    assert error.value.code == "sms_no_numbers"

    monkeypatch.setattr(settings, "smsgate_password", "")
    with pytest.raises(AppError) as error:
        sms.send_test_sms()
    assert error.value.code == "sms_alerts_off"


# ------------------------- the same alerts through textbee (SMS_ALERT_GATEWAY=textbee) -------------------------
class FakeTextbee:
    """Stands in for textbee's website: remembers every request and answers like the real one."""

    def __init__(self, status=201, fail=False):
        self.calls: list[dict] = []
        self.status = status
        self.fail = fail

    def __call__(self, url, json=None, headers=None, timeout=None):
        if self.fail:
            raise httpx.ConnectError("no internet")
        self.calls.append({"url": url, "json": json, "headers": headers})
        return httpx.Response(self.status, json={"data": {"success": True, "smsBatchId": "batch-7"}})


@pytest.fixture
def textbee_on(monkeypatch):
    monkeypatch.setattr(settings, "sms_alert_gateway", "textbee")
    monkeypatch.setattr(settings, "textbee_api_key", "test-key-123")
    for name in ("smsgate_url", "smsgate_user", "smsgate_password"):  # textbee needs none of these
        monkeypatch.setattr(settings, name, "")


def test_textbee_sends_the_alert_with_the_key(monkeypatch, textbee_on, db):
    phone = use_phone(monkeypatch, FakeTextbee())
    alert = fake_alert()
    assert sms.sms_for_alert(alert) == (2, 0)
    call = phone.calls[0]
    assert call["url"] == "https://api.textbee.dev/api/v1/gateway/send-sms"
    assert call["headers"] == {"x-api-key": "test-key-123"}
    assert call["json"] == {"recipients": ["+8801712345678", "+8801812345678"],
                            "message": "SafeZone alert: Phone snatching near Mirpur."}
    record = db.alert_deliveries.find_one({"alert_id": alert["_id"], "channel": "sms"})
    assert record["status"] == "sent" and record["gateway_id"] == "batch-7"


def test_textbee_without_a_key_sends_nothing(monkeypatch, textbee_on):
    phone = use_phone(monkeypatch, FakeTextbee())
    monkeypatch.setattr(settings, "textbee_api_key", "")
    assert sms.sms_for_alert(fake_alert()) == (0, 0)
    assert phone.calls == []
    with pytest.raises(AppError) as error:
        sms.send_test_sms()
    assert error.value.code == "sms_alerts_off" and "TEXTBEE_API_KEY" in error.value.message


@pytest.mark.parametrize("status, code", [(401, "sms_gateway_login"), (429, "sms_gateway_limit"),
                                          (500, "sms_gateway_failed")])
def test_textbee_problems_are_recorded_not_raised(monkeypatch, textbee_on, db, status, code):
    use_phone(monkeypatch, FakeTextbee(status=status))
    alert = fake_alert()
    assert sms.sms_for_alert(alert) == (0, 2)  # the alert itself still goes out by push
    record = db.alert_deliveries.find_one({"alert_id": alert["_id"], "channel": "sms"})
    assert record["status"] == "failed" and record["error"] == code


def test_textbee_unreachable_is_recorded(monkeypatch, textbee_on, db):
    use_phone(monkeypatch, FakeTextbee(fail=True))
    alert = fake_alert()
    assert sms.sms_for_alert(alert) == (0, 2)
    assert db.alert_deliveries.find_one({"alert_id": alert["_id"]})["error"] == "sms_gateway_unreachable"
