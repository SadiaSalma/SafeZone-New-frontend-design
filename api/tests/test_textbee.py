"""
Tests for SMS through textbee (OTP_CHANNEL=textbee): our own Android phone sends the SMS.

No database and no internet needed: the request to textbee is caught by a fake, so we can check
exactly what would be sent, and how the app reacts when textbee says no.
"""
import io
import json
import urllib.error
import urllib.request

import pytest

from app.config import settings
from app.errors import AppError
from app.notify import send_code, send_notice


class FakeTextbee:
    """Stands in for urllib.request.urlopen and remembers every request."""

    def __init__(self, fail_with=None):
        self.requests = []
        self.fail_with = fail_with

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if self.fail_with:
            raise self.fail_with
        return io.BytesIO(b'{"data": {"success": true}}')  # works as "with ... as answer"


@pytest.fixture
def textbee(monkeypatch):
    monkeypatch.setattr(settings, "otp_channel", "textbee")
    monkeypatch.setattr(settings, "textbee_api_key", "test-key-123")
    fake = FakeTextbee()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return fake


def http_error(code):
    return urllib.error.HTTPError(settings.textbee_api_url, code, "error", {}, io.BytesIO(b"{}"))


def test_a_code_goes_to_textbee_with_the_key_and_the_number(textbee):
    send_code("+8801712345678", "481920", "register")

    assert len(textbee.requests) == 1
    request = textbee.requests[0]
    assert request.full_url == "https://api.textbee.dev/api/v1/gateway/send-sms"
    assert request.get_method() == "POST"
    assert request.get_header("X-api-key") == "test-key-123"
    body = json.loads(request.data)
    assert body["recipients"] == ["+8801712345678"]
    assert "481920" in body["message"] and "confirm your SafeZone account" in body["message"]


def test_a_number_without_plus_gets_the_bangladesh_prefix(textbee):
    send_code("01712345678", "111222", "reset")
    assert json.loads(textbee.requests[0].data)["recipients"] == ["+8801712345678"]


def test_textbee_also_works_on_a_real_server(textbee, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")  # unlike demo_screen, a real SMS is allowed
    send_code("+8801712345678", "481920", "register")
    assert len(textbee.requests) == 1


def test_no_key_means_sms_is_not_set_up(textbee, monkeypatch):
    monkeypatch.setattr(settings, "textbee_api_key", "")
    with pytest.raises(AppError) as error:
        send_code("+8801712345678", "481920", "register")
    assert error.value.code == "sms_not_configured"
    assert textbee.requests == []  # nothing was sent


def test_used_up_free_plan_says_try_later(textbee):
    textbee.fail_with = http_error(429)  # textbee: 50 a day / 300 a month used up
    with pytest.raises(AppError) as error:
        send_code("+8801712345678", "481920", "register")
    assert error.value.status == 503 and error.value.code == "sms_busy"


@pytest.mark.parametrize("problem", [http_error(401), http_error(500), urllib.error.URLError("no internet"),
                                     TimeoutError("too slow")])
def test_other_problems_say_the_sms_failed(textbee, problem):
    textbee.fail_with = problem
    with pytest.raises(AppError) as error:
        send_code("+8801712345678", "481920", "register")
    assert error.value.code == "sms_failed"


def test_notices_go_through_textbee_too(textbee):
    send_notice("+8801712345678", "Your password was just changed.")
    body = json.loads(textbee.requests[0].data)
    assert body["message"] == "SafeZone: Your password was just changed."


def test_a_failed_notice_never_breaks_the_request(textbee):
    textbee.fail_with = urllib.error.URLError("no internet")
    send_notice("+8801712345678", "Your password was just changed.")  # no error raised
