"""The hot path: a single idempotent scan endpoint.

Order of checks (cheapest and most decisive first):

1. rate limits (in-process / Redis counters)
2. structural token parse -> session id
3. cached session snapshot (no PostgreSQL read)
4. HMAC signature + freshness window
5. registration number must equal the one in the signed-in email
6. student must be on the course roster
7. one idempotent ``INSERT ... ON CONFLICT DO NOTHING`` plus its audit row,
   committed atomically
"""

from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..auth import require_student
from ..config import settings
from ..db import get_db
from ..models import Attendance, Enrollment, ScanLog, User, utcnow
from ..qr_token import (
    BAD_SIGNATURE,
    EXPIRED,
    MALFORMED,
    WRONG_SESSION,
    check_token,
    session_id_from_token,
)
from ..ratelimit import client_ip, enforce
from ..regex_utils import extract_reg_no, normalise_reg_no
from ..resilience import DatabaseBusy, run_with_retry
from ..schemas import ScanIn
from ..session_cache import session_snapshot

router = APIRouter(prefix="/api", tags=["scan"])

# SQLite allows exactly one writer, and 150 phones committing at once turn its
# file lock into a 15-second convoy. Serialising the write inside the process
# keeps the queue short. Postgres (production) needs no such lock.
_SQLITE_WRITE_LOCK: threading.Lock | None = (
    threading.Lock() if settings.database_url.startswith("sqlite") else None
)


def _insert_ignore(db: Session, values: dict) -> bool:
    """``INSERT ... ON CONFLICT (session_id, reg_no) DO NOTHING``.

    The database — not the application — guarantees a single row per student,
    so two simultaneous requests can never double-count anyone.
    """
    dialect = db.get_bind().dialect.name
    insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert
    statement = (
        insert_fn(Attendance)
        .values(**values)
        .on_conflict_do_nothing(index_elements=["session_id", "reg_no"])
    )
    result = db.execute(statement)
    return (result.rowcount or 0) > 0


def _log(db: Session, *, session_id, user_id, reg_no, result, reason, ip) -> None:
    """Queue an audit row (committed with whatever else the request did)."""
    db.add(
        ScanLog(
            session_id=session_id,
            user_id=user_id,
            reg_no=reg_no,
            result=result,
            reason=reason,
            ip=ip,
        )
    )


def _to_iso(value) -> str | None:
    return value.isoformat() + "Z" if value else None


@router.post("/scan")
def scan(
    body: ScanIn,
    request: Request,
    user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> dict:
    """Mark the signed-in student present for the session in the scanned token.

    Marking is idempotent, so a connection that drops or waits behind a burst
    is retried instead of being shown to the student as a failure. Only if the
    database stays unreachable does the student get a 503 asking for one more
    scan, never a 500.
    """
    def attempt() -> dict:
        if _SQLITE_WRITE_LOCK is None:
            return _scan_once(body, request, user, db)
        with _SQLITE_WRITE_LOCK:
            return _scan_once(body, request, user, db)

    try:
        return run_with_retry(attempt, reset=db.rollback)
    except DatabaseBusy:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The server is busy right now — scan the newest code again in a second.",
            headers={"Retry-After": "1"},
        ) from None


def _scan_once(body: ScanIn, request: Request, user: User, db: Session) -> dict:
    ip = client_ip(request)
    enforce(f"scan:user:{user.id}", settings.scan_rate_per_minute)
    enforce(f"scan:ip:{ip}", settings.scan_ip_rate_per_minute)

    # The session id lives inside the token, so a QR cannot be replayed
    # against a different class.
    session_id = session_id_from_token(body.token)
    if session_id is None:
        _log(db, session_id=None, user_id=user.id, reg_no=None, result="rejected", reason=MALFORMED, ip=ip)
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This is not an attendance QR code")
    if body.session_id and body.session_id != session_id:
        _log(db, session_id=session_id, user_id=user.id, reg_no=None, result="rejected", reason=WRONG_SESSION, ip=ip)
        db.commit()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This QR belongs to a different session")

    snapshot = session_snapshot(db, session_id)
    if snapshot is None:
        _log(db, session_id=session_id, user_id=user.id, reg_no=None, result="rejected", reason="unknown_session", ip=ip)
        db.commit()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown attendance session")
    if snapshot["status"] != "live":
        _log(db, session_id=session_id, user_id=user.id, reg_no=None, result="rejected", reason="ended", ip=ip)
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "This session has ended")

    ok, reason = check_token(
        body.token,
        session_id,
        bytes.fromhex(snapshot["secret"]),
        step_seconds=settings.step_seconds,
        valid_steps=settings.valid_steps,
    )
    if not ok:
        _log(db, session_id=session_id, user_id=user.id, reg_no=None, result="rejected", reason=reason, ip=ip)
        db.commit()
        if reason == EXPIRED:
            raise HTTPException(
                status.HTTP_410_GONE,
                "QR expired — scan the current code on the screen",
            )
        if reason == BAD_SIGNATURE:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This QR code is not valid")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This QR code is not recognised")

    # Identity: the registration number must come from the signed-in email.
    account_reg = extract_reg_no(user.email)
    claimed = normalise_reg_no(body.reg_no)
    if account_reg is None or claimed is None or account_reg != claimed:
        _log(db, session_id=session_id, user_id=user.id, reg_no=claimed, result="rejected", reason="reg_mismatch", ip=ip)
        db.commit()
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Registration number does not match your account",
        )

    # A teacher can list the students for one slot; that list is authoritative
    # for the lesson. Without a list the whole course roster applies.
    roster = snapshot.get("roster") or []
    if roster:
        if account_reg not in roster:
            _log(db, session_id=session_id, user_id=user.id, reg_no=account_reg, result="rejected", reason="not_in_slot", ip=ip)
            db.commit()
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Your email is not on the student list for this class",
            )
    else:
        enrolled = (
            db.query(Enrollment)
            .filter(Enrollment.course_id == snapshot["course_id"], Enrollment.reg_no == account_reg)
            .first()
        )
        if enrolled is None:
            _log(db, session_id=session_id, user_id=user.id, reg_no=account_reg, result="rejected", reason="not_enrolled", ip=ip)
            db.commit()
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not enrolled in this course")

    now_ts = time.time()
    late_after = snapshot["late_after_minutes"] * 60
    status_value = "late" if now_ts - snapshot["started_ts"] > late_after else "present"

    # Device binding is a soft signal: a device that already marked someone
    # else in this session triggers a flag for the teacher to review.
    flagged = False
    if body.device_id:
        clash = (
            db.query(func.count(Attendance.id))
            .filter(
                Attendance.session_id == session_id,
                Attendance.device_id == body.device_id,
                Attendance.reg_no != account_reg,
            )
            .scalar()
            or 0
        )
        flagged = clash > 0

    marked_at = utcnow()
    inserted = _insert_ignore(
        db,
        {
            "session_id": session_id,
            "reg_no": account_reg,
            "marked_at": marked_at,
            "status": status_value,
            "method": "qr",
            "device_id": (body.device_id or "")[:64] or None,
            "ip": ip,
            "user_agent": (request.headers.get("user-agent") or "")[:255] or None,
            "flagged": flagged,
        },
    )
    outcome = status_value if inserted else "already_marked"
    _log(
        db,
        session_id=session_id,
        user_id=user.id,
        reg_no=account_reg,
        result=outcome,
        reason="device_shared" if (inserted and flagged) else None,
        ip=ip,
    )
    # One commit for the attendance row and its audit entry: atomic.
    db.commit()

    if not inserted:
        existing = (
            db.query(Attendance)
            .filter(Attendance.session_id == session_id, Attendance.reg_no == account_reg)
            .first()
        )
        marked_at = existing.marked_at if existing else marked_at
        flagged = bool(existing.flagged) if existing else flagged

    return {
        "status": outcome,
        "reg_no": account_reg,
        "session_id": session_id,
        "marked_at": _to_iso(marked_at),
        "late_after_minutes": snapshot["late_after_minutes"],
        "flagged": flagged,
    }
