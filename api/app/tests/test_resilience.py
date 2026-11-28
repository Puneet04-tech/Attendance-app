"""A scan burst must degrade gracefully — a retry, never an unhandled 500."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import OperationalError

from app.qr_token import EXPIRED, check_token, make_token
from app.routes import scan as scan_module

from .conftest import STUDENT_REG, current_qr, start_session

SECRET = b"\x01" * 32
SESSION = "11111111-2222-3333-4444-555555555555"


def test_queued_scan_still_lands_after_the_screen_rotated():
    """4 steps of 5 s: a scan queued behind a burst is accepted, a stale one is not."""
    now = 1_700_000_000.0
    token = make_token(SESSION, SECRET, now=now)
    assert check_token(token, SESSION, SECRET, valid_steps=4, now=now + 15.0)[0] is True
    assert check_token(token, SESSION, SECRET, valid_steps=4, now=now + 25.0) == (
        False,
        EXPIRED,
    )


def _busy() -> OperationalError:
    return OperationalError("SELECT 1", {}, Exception("connection pool exhausted"))


def _scan_payload(session_id: str, token: str) -> dict:
    return {"token": token, "reg_no": STUDENT_REG, "device_id": "device-burst"}


def test_scan_is_retried_after_a_transient_database_error(
    client, teacher_headers, student_headers, course_id, monkeypatch
):
    session = start_session(client, teacher_headers, course_id)
    token = current_qr(client, teacher_headers, session["id"])["token"]

    real = scan_module.session_snapshot
    calls = {"count": 0}

    def flaky(db, session_id):
        calls["count"] += 1
        if calls["count"] == 1:
            raise _busy()
        return real(db, session_id)

    monkeypatch.setattr(scan_module, "session_snapshot", flaky)

    response = client.post(
        "/api/scan", headers=student_headers, json=_scan_payload(session["id"], token)
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] in {"present", "late"}
    assert calls["count"] >= 2


def test_scan_answers_503_instead_of_500_when_the_database_stays_down(
    client, teacher_headers, student_headers, course_id, monkeypatch
):
    session = start_session(client, teacher_headers, course_id)
    token = current_qr(client, teacher_headers, session["id"])["token"]

    def always_busy(_db, _session_id):
        raise _busy()

    monkeypatch.setattr(scan_module, "session_snapshot", always_busy)

    response = client.post(
        "/api/scan", headers=student_headers, json=_scan_payload(session["id"], token)
    )
    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"
    assert "scan" in response.json()["detail"].lower()


def test_one_network_can_sign_in_a_whole_lab():
    """150 students behind one campus address must not be throttled out."""
    from app.config import settings
    from app.ratelimit import enforce

    assert settings.login_rate_per_minute >= 150
    for _ in range(150):
        enforce(
            "login:ip:lab-test",
            settings.login_rate_per_minute,
            message="Too many sign-ins from this network — wait a minute and try again.",
        )


def test_retry_budget_is_bounded():
    from app.resilience import DatabaseBusy, run_with_retry

    attempts = {"count": 0}

    def always_fail():
        attempts["count"] += 1
        raise _busy()

    with pytest.raises(DatabaseBusy):
        run_with_retry(always_fail, attempts=2, base_delay=0)
    assert attempts["count"] == 2
