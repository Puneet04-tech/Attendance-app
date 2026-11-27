"""Rotating-token tests: current, previous, expired, tampered, wrong session."""

from __future__ import annotations

import time

import pytest

from app.qr_token import (
    BAD_SIGNATURE,
    EXPIRED,
    MALFORMED,
    WRONG_SESSION,
    check_token,
    current_step,
    make_token,
    session_id_from_token,
    token_payload,
    verify_token,
)

SECRET = b"\x01" * 32
OTHER_SECRET = b"\x02" * 32
SESSION = "11111111-2222-3333-4444-555555555555"


def test_token_shape():
    token = make_token(SESSION, SECRET, now=1_700_000_000)
    assert token.startswith("ATT1.")
    assert token.count(".") == 3
    assert session_id_from_token(token) == SESSION


def test_current_step_is_accepted():
    now = 1_700_000_000.0
    token = make_token(SESSION, SECRET, now=now)
    assert verify_token(token, SESSION, SECRET, now=now) is True


def test_next_step_is_accepted():
    """A scan sent a moment after rotation must still work."""
    now = 1_700_000_000.0
    token = make_token(SESSION, SECRET, now=now)
    assert verify_token(token, SESSION, SECRET, now=now + 5.0) is True


def test_step_two_steps_old_is_rejected():
    now = 1_700_000_000.0
    token = make_token(SESSION, SECRET, now=now)
    ok, reason = check_token(token, SESSION, SECRET, now=now + 10.0)
    assert ok is False
    assert reason == EXPIRED


def test_previous_step_is_rejected_with_single_step_window():
    now = 1_700_000_000.0
    token = make_token(SESSION, SECRET, now=now)
    assert verify_token(token, SESSION, SECRET, valid_steps=1, now=now + 5.0) is False


def test_tampered_signature_is_rejected():
    now = 1_700_000_000.0
    token = make_token(SESSION, SECRET, now=now)
    prefix, session, step, signature = token.split(".")
    forged = ".".join([prefix, session, step, "0" * len(signature)])
    ok, reason = check_token(forged, SESSION, SECRET, now=now)
    assert (ok, reason) == (False, BAD_SIGNATURE)


def test_tampered_step_is_rejected():
    now = 1_700_000_000.0
    token = make_token(SESSION, SECRET, now=now)
    prefix, session, step, signature = token.split(".")
    forged = ".".join([prefix, session, str(int(step) + 1), signature])
    assert verify_token(forged, SESSION, SECRET, now=now) is False


def test_wrong_session_is_rejected():
    now = time.time()
    token = make_token(SESSION, SECRET, now=now)
    ok, reason = check_token(token, "99999999-0000-0000-0000-000000000000", SECRET, now=now)
    assert (ok, reason) == (False, WRONG_SESSION)


def test_other_secret_is_rejected():
    now = time.time()
    token = make_token(SESSION, SECRET, now=now)
    assert verify_token(token, SESSION, OTHER_SECRET, now=now) is False


@pytest.mark.parametrize("token", ["", "ATT1", "ATT1.only.three", "QR2.x.1.abc", "ATT1.x.abc.def", "...."])
def test_malformed_tokens(token):
    ok, reason = check_token(token, SESSION, SECRET, now=time.time())
    assert ok is False
    assert reason in {MALFORMED, WRONG_SESSION}


def test_payload_reports_time_left_in_step():
    payload = token_payload(SESSION, SECRET, step_seconds=5, now=1_700_000_002.0)
    assert 0 < payload["expires_in_ms"] <= 5000
    assert payload["step"] == current_step(5, 1_700_000_002.0)
    assert payload["token"].startswith("ATT1.")
    assert payload["server_time"].endswith("Z")


def test_step_boundary_rotation():
    """Every step produces a different token, exactly like a TOTP."""
    first = make_token(SESSION, SECRET, now=1_700_000_000.0)
    second = make_token(SESSION, SECRET, now=1_700_000_005.0)
    assert first != second
