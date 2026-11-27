"""Rotating QR tokens (TOTP-style HMAC, no database lookup on the scan path).

Token format: ``ATT1.<session_id>.<step>.<signature>``
where ``step = floor(unix_time / step_seconds)`` and
``signature = HMAC-SHA256(session_secret, "<session_id>.<step>")[:16]``.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from datetime import datetime, timezone

PREFIX = "ATT1"
SIG_LEN = 16

# Reasons returned by check_token
OK = "ok"
MALFORMED = "malformed"
WRONG_SESSION = "wrong_session"
EXPIRED = "expired"
BAD_SIGNATURE = "bad_signature"


def current_step(step_seconds: int, now: float | None = None) -> int:
    return int((time.time() if now is None else now) // step_seconds)


def _signature(session_id: str, secret: bytes, step: int) -> str:
    message = f"{session_id}.{step}".encode()
    return hmac.new(secret, message, hashlib.sha256).hexdigest()[:SIG_LEN]


def make_token(session_id: str, secret: bytes, step_seconds: int = 5, now: float | None = None) -> str:
    timestamp = time.time() if now is None else now
    step = int(timestamp // step_seconds)
    return f"{PREFIX}.{session_id}.{step}.{_signature(session_id, secret, step)}"


def check_token(
    token: str,
    session_id: str,
    secret: bytes,
    step_seconds: int = 5,
    valid_steps: int = 2,
    now: float | None = None,
) -> tuple[bool, str]:
    """Validate a token and explain the outcome.

    ``valid_steps=2`` accepts the current step and the one before it, which
    gives a QR code a 5-10 second lifetime (camera focus + network latency).
    """
    if not token or not isinstance(token, str):
        return False, MALFORMED

    parts = token.split(".")
    if len(parts) != 4:
        return False, MALFORMED
    prefix, token_session, step_raw, signature = parts
    if prefix != PREFIX:
        return False, MALFORMED

    try:
        step = int(step_raw)
    except ValueError:
        return False, MALFORMED

    if token_session != session_id:
        return False, WRONG_SESSION

    now_step = current_step(step_seconds, now)
    allowed = {now_step - offset for offset in range(max(1, valid_steps))}
    if step not in allowed:
        return False, EXPIRED

    expected = _signature(token_session, secret, step)
    if not hmac.compare_digest(signature, expected):
        return False, BAD_SIGNATURE

    return True, OK


def verify_token(
    token: str,
    session_id: str,
    secret: bytes,
    step_seconds: int = 5,
    valid_steps: int = 2,
    now: float | None = None,
) -> bool:
    return check_token(token, session_id, secret, step_seconds, valid_steps, now)[0]


def token_payload(
    session_id: str,
    secret: bytes,
    step_seconds: int = 5,
    valid_steps: int = 2,
    now: float | None = None,
) -> dict:
    """Everything the teacher screen needs to draw the QR and its countdown."""
    timestamp = time.time() if now is None else now
    step = int(timestamp // step_seconds)
    expires_in_ms = int(round(((step + 1) * step_seconds - timestamp) * 1000))
    return {
        "token": make_token(session_id, secret, step_seconds, timestamp),
        "step": step,
        "step_seconds": step_seconds,
        "expires_in_ms": max(0, expires_in_ms),
        "valid_steps": valid_steps,
        "server_time": datetime.fromtimestamp(timestamp, timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
    }


def session_id_from_token(token: str) -> str | None:
    """Extract the session id a scanned QR belongs to (structural only)."""
    if not token:
        return None
    parts = token.strip().split(".")
    if len(parts) != 4 or parts[0] != PREFIX:
        return None
    return parts[1] or None
