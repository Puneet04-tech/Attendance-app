"""Teacher routes: courses, sessions, rotating QR, live feed, manual override,
Excel export and the end-of-session report."""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import pretty_name, require_teacher, user_from_token
from ..config import settings
from ..db import SessionLocal, get_db
from ..export import build_xlsx, export_filename
from ..mailer import report_body, send_report
from ..models import Attendance, ClassSession, Course, Enrollment, ScanLog, SessionRoster, User, utcnow
from ..qr_token import token_payload
from ..ratelimit import enforce
from ..regex_utils import normalise_reg_no, split_student_refs
from ..schemas import CourseCreateIn, ManualAttendanceIn, SessionCreateIn, StudentsIn
from ..serializers import attendance_counts, attendance_rows, course_out, session_out
from ..session_cache import invalidate

logger = logging.getLogger("attendance")

router = APIRouter(prefix="/api", tags=["teacher"])


# ------------------------------------------------------------------------- helpers
def _owned_session(db: Session, session_id: str, teacher: User) -> ClassSession:
    sess = db.get(ClassSession, session_id)
    if sess is None or sess.teacher_id != teacher.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return sess


def _send_report_task(session_id: str, to_email: str) -> None:
    """Background: build the workbook and email it (best effort)."""
    db = SessionLocal()
    try:
        sess = db.get(ClassSession, session_id)
        if sess is None:
            return
        course = db.get(Course, sess.course_id)
        rows = attendance_rows(db, sess.id)
        workbook = build_xlsx(sess, course, rows)
        subject, body = report_body(sess, course, attendance_counts(db, sess.id))
        send_report(
            to_email,
            subject,
            body,
            attachment=workbook,
            attachment_name=export_filename(sess, course),
        )
    finally:
        db.close()


def _sync_students(db: Session, course: Course, refs: list[dict], commit: bool = True) -> dict:
    """Create missing accounts and put every listed student on the course roster.

    A pasted address may be new (the student has never signed in) or already
    known. Either way the student ends up enrolled and able to mark, because
    the teacher has just told us they belong to this subject.
    """
    added = known = enrolled = 0
    conflicts: list[str] = []
    for ref in refs:
        reg_no = ref["reg_no"]
        email = ref["email"]
        student: User | None = None
        if email:
            student = db.query(User).filter(func.lower(User.email) == email).first()
            if student is None:
                taken = db.query(User).filter(User.reg_no == reg_no).first()
                if taken is not None:
                    conflicts.append(f"{reg_no} is already linked to {taken.email}")
                    continue
                db.add(
                    User(email=email, name=pretty_name(email), role="student", reg_no=reg_no)
                )
                db.flush()
                added += 1
            else:
                known += 1
        else:
            student = db.query(User).filter(User.reg_no == reg_no).first()
            if student is None:
                conflicts.append(f"{reg_no} has no account — paste the student's email")
                continue
            known += 1

        on_roster = (
            db.query(Enrollment)
            .filter(Enrollment.course_id == course.id, Enrollment.reg_no == reg_no)
            .first()
        )
        if on_roster is None:
            db.add(Enrollment(course_id=course.id, reg_no=reg_no))
            enrolled += 1

    if commit:
        db.commit()
    return {
        "added": added,
        "already_known": known,
        "enrolled": enrolled,
        "invalid": [],
        "conflicts": conflicts,
    }


def _replace_slot_roster(
    db: Session, session: ClassSession, refs: list[dict], commit: bool = True
) -> int:
    """Replace the students allowed to mark in this one slot."""
    db.query(SessionRoster).filter(SessionRoster.session_id == session.id).delete(
        synchronize_session=False
    )
    seen: set[str] = set()
    for ref in refs:
        reg_no = ref["reg_no"]
        if reg_no in seen:
            continue
        seen.add(reg_no)
        db.add(SessionRoster(session_id=session.id, reg_no=reg_no))
    if commit:
        db.commit()
    invalidate(session.id)
    return len(seen)


# ------------------------------------------------------------------------- courses
@router.post("/courses", status_code=status.HTTP_201_CREATED)
def create_course(
    body: CourseCreateIn,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    """A teacher opens a subject, so no admin has to exist first."""
    code = body.code.strip().upper()
    title = body.title.strip()
    if not code or not title:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Code and title are required")
    existing = db.query(Course).filter(func.upper(Course.code) == code).first()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Subject {code} already exists")

    course = Course(code=code, title=title, teacher_id=user.id)
    db.add(course)
    db.commit()
    db.refresh(course)
    return course_out(db, course, 0)


@router.post("/courses/{course_id}/students")
def add_students(
    course_id: int,
    body: StudentsIn,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    """Add students to a subject by email (or registration number).

    Missing accounts are created here; any case spelling of an address or a
    registration number refers to the same student.
    """
    course = db.get(Course, course_id)
    if course is None or course.teacher_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found")

    refs, rejected = split_student_refs(body.students, settings.allowed_domain)
    if not refs and not rejected:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Paste at least one student email")

    summary = _sync_students(db, course, refs)
    summary["invalid"] = rejected
    summary["total_on_roster"] = int(
        db.query(func.count(Enrollment.reg_no))
        .filter(Enrollment.course_id == course.id)
        .scalar()
        or 0
    )
    return summary


@router.get("/courses")

def list_courses(user: User = Depends(require_teacher), db: Session = Depends(get_db)) -> list[dict]:
    courses = (
        db.query(Course)
        .filter(Course.teacher_id == user.id)
        .order_by(Course.code)
        .all()
    )
    counts = dict(
        db.query(Enrollment.course_id, func.count(Enrollment.reg_no))
        .filter(Enrollment.course_id.in_([c.id for c in courses] or [0]))
        .group_by(Enrollment.course_id)
        .all()
    )
    return [course_out(db, c, int(counts.get(c.id, 0))) for c in courses]


# ------------------------------------------------------------------------ sessions
@router.post("/sessions", status_code=status.HTTP_201_CREATED)
def create_session(
    body: SessionCreateIn,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    course = db.get(Course, body.course_id)
    if course is None or course.teacher_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found")

    # Close any session still live for this course: one live QR per class.
    live_sessions = (
        db.query(ClassSession)
        .filter(
            ClassSession.course_id == course.id,
            ClassSession.status == "live",
        )
        .all()
    )
    for stale in live_sessions:
        stale.status = "ended"
        stale.ended_at = utcnow()
        invalidate(stale.id)

    sess = ClassSession(
        id=str(uuid4()),
        course_id=course.id,
        teacher_id=user.id,
        secret=secrets.token_bytes(32),
        status="live",
        started_at=utcnow(),
        late_after_minutes=(
            settings.late_after_minutes if body.late_after_minutes is None else body.late_after_minutes
        ),
    )
    db.add(sess)
    db.flush()

    # A slot may be started from an uploaded list of students: those accounts
    # are created (and enrolled) if needed, and only they can be marked.
    if body.roster:
        refs, _rejected = split_student_refs(body.roster, settings.allowed_domain)
        if refs:
            _sync_students(db, course, refs, commit=False)
            _replace_slot_roster(db, sess, refs, commit=False)

    db.commit()
    db.refresh(sess)
    invalidate(sess.id)
    return session_out(db, sess, course)


@router.post("/sessions/{session_id}/roster")
def set_session_roster(
    session_id: str,
    body: StudentsIn,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    """Replace the slot's student list; an empty list falls back to the course."""
    sess = _owned_session(db, session_id, user)
    course = db.get(Course, sess.course_id)
    refs, rejected = split_student_refs(body.students, settings.allowed_domain)
    if refs:
        if course is not None:
            _sync_students(db, course, refs)
        _replace_slot_roster(db, sess, refs)
    else:
        _replace_slot_roster(db, sess, [])

    payload = session_out(db, sess)
    payload["attendance"] = attendance_rows(db, sess.id)
    payload["invalid"] = rejected
    return payload


@router.get("/sessions")
def list_sessions(
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> list[dict]:
    sessions = (
        db.query(ClassSession)
        .filter(ClassSession.teacher_id == user.id)
        .order_by(ClassSession.started_at.desc())
        .limit(limit)
        .all()
    )
    return [session_out(db, s) for s in sessions]


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    sess = _owned_session(db, session_id, user)
    return session_out(db, sess, with_rows=True)


@router.get("/sessions/{session_id}/qr")
def get_session_qr(
    session_id: str,
    request: Request,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    """Current token + expiry, polled by the teacher screen every step."""
    enforce(f"qr:{user.id}", settings.live_token_rate_per_minute)
    sess = _owned_session(db, session_id, user)
    if sess.status != "live":
        raise HTTPException(status.HTTP_409_CONFLICT, "Session has ended")
    payload = token_payload(
        sess.id,
        sess.secret,
        step_seconds=settings.step_seconds,
        valid_steps=settings.valid_steps,
        now=time.time(),
    )
    payload["session_id"] = sess.id
    # A phone's camera app can only act on a URL, so the QR carries a deep link
    # to the scan route next to the raw token. The origin has to be one the
    # phone can actually reach, hence PUBLIC_BASE_URL.
    base = settings.public_base_url or str(request.base_url).rstrip("/")
    payload["scan_url"] = f"{base}/s/{payload['token']}"
    return payload


@router.post("/sessions/{session_id}/end")
def end_session(
    session_id: str,
    background: BackgroundTasks,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    sess = _owned_session(db, session_id, user)
    if sess.status != "ended":
        sess.status = "ended"
        sess.ended_at = utcnow()
        db.commit()
        invalidate(sess.id)
        background.add_task(_send_report_task, sess.id, user.email)
    db.refresh(sess)
    return session_out(db, sess, with_rows=True)


@router.get("/sessions/{session_id}/attendance")
def session_attendance(
    session_id: str,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    sess = _owned_session(db, session_id, user)
    payload = session_out(db, sess)
    payload["attendance"] = attendance_rows(db, sess.id)
    return payload


@router.get("/sessions/{session_id}/scan-log")
def session_scan_log(
    session_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Audit trail for flagged / rejected attempts."""
    sess = _owned_session(db, session_id, user)
    logs = (
        db.query(ScanLog)
        .filter(ScanLog.session_id == sess.id)
        .order_by(ScanLog.ts.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": log.id,
            "reg_no": log.reg_no,
            "result": log.result,
            "reason": log.reason,
            "ip": log.ip,
            "ts": log.ts.replace(tzinfo=None).isoformat() + "Z",
        }
        for log in logs
    ]


# ------------------------------------------------------------------ manual override
@router.post("/sessions/{session_id}/manual")
def manual_attendance(
    session_id: str,
    body: ManualAttendanceIn,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> dict:
    """Add or remove a student by hand (dead phone, camera broken...)."""
    sess = _owned_session(db, session_id, user)
    reg_no = normalise_reg_no(body.reg_no)
    if reg_no is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid registration number")

    existing = (
        db.query(Attendance)
        .filter(Attendance.session_id == sess.id, Attendance.reg_no == reg_no)
        .first()
    )

    if body.action == "add":
        if existing is None:
            enrolled = (
                db.query(Enrollment)
                .filter(Enrollment.course_id == sess.course_id, Enrollment.reg_no == reg_no)
                .first()
            )
            slot = {
                row
                for (row,) in db.query(SessionRoster.reg_no)
                .filter(SessionRoster.session_id == sess.id)
                .all()
            }
            allowed = reg_no in slot if slot else enrolled is not None
            db.add(
                Attendance(
                    session_id=sess.id,
                    reg_no=reg_no,
                    marked_at=utcnow(),
                    status="present",
                    method="manual",
                    user_agent=f"teacher:{user.email}",
                    flagged=not allowed,
                )
            )
            db.add(
                ScanLog(
                    session_id=sess.id,
                    user_id=user.id,
                    reg_no=reg_no,
                    result="present",
                    reason="manual add by teacher" + ("" if allowed else " (not on this list)"),
                )
            )
            db.commit()
    else:
        if existing is not None:
            db.delete(existing)
            db.add(
                ScanLog(
                    session_id=sess.id,
                    user_id=user.id,
                    reg_no=reg_no,
                    result="removed",
                    reason="manual removal by teacher",
                )
            )
            db.commit()

    payload = session_out(db, sess)
    payload["attendance"] = attendance_rows(db, sess.id)
    return payload


# ------------------------------------------------------------------------- export
@router.get("/sessions/{session_id}/export.xlsx")
def export_session(
    session_id: str,
    user: User = Depends(require_teacher),
    db: Session = Depends(get_db),
) -> Response:
    sess = _owned_session(db, session_id, user)
    course = db.get(Course, sess.course_id)
    rows = attendance_rows(db, sess.id)
    content = build_xlsx(sess, course, rows)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{export_filename(sess, course)}"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------- live feed
# The teacher screen polls once a second for the whole lesson. Two rules keep
# that one screen from taking the class down with it, because this API runs as
# a single Uvicorn process:
#   1. a poll must never run on the event loop - a slow query there stalls every
#      student's scan request, not just the teacher's counter;
#   2. a poll must never hold a pooled connection while it sleeps - a socket
#      that keeps one checked out starves the 40-slot pool the scans share.
MAX_LIVE_SOCKETS = 32
_live_sockets = 0


def _live_snapshot(db: Session, session_id: str) -> dict:
    db.expire_all()
    sess = db.get(ClassSession, session_id)
    if sess is None:
        return {"gone": True}
    # One builder for the session, its counts and its rows: asking
    # attendance_counts again here would double every poll's query count.
    payload = session_out(db, sess, with_rows=True)
    rows = payload.pop("attendance")
    # Rows are in roll order, so "the last one" is not the newest: use the
    # highest id to notice an added or removed mark.
    newest_id = max((row["id"] for row in rows), default=0)
    signature = f"{payload['status']}:{payload['marked']}:{payload['flagged']}:{newest_id}"
    return {"signature": signature, "payload": {**payload, "attendance": rows}}


def _live_snapshot_isolated(session_id: str) -> dict:
    """Poll on a short-lived session, so the connection returns to the pool."""
    db = SessionLocal()
    try:
        return _live_snapshot(db, session_id)
    finally:
        db.close()


def _live_viewer_allowed(token: str, session_id: str) -> bool:
    """Authorise the socket without keeping its database session open."""
    db = SessionLocal()
    try:
        user = user_from_token(token, db)
        if user is None or user.role != "teacher":
            return False
        sess = db.get(ClassSession, session_id)
        return sess is not None and sess.teacher_id == user.id
    finally:
        db.close()


@router.websocket("/sessions/{session_id}/live")
async def live_feed(websocket: WebSocket, session_id: str, token: str | None = Query(default=None)):
    """Push the live counter and list to the teacher, at most once per second."""
    global _live_sockets

    if _live_sockets >= MAX_LIVE_SOCKETS:
        # A reconnect storm must not be able to drain the pool the scans need.
        await websocket.close(code=1013)
        return

    allowed = await asyncio.to_thread(_live_viewer_allowed, token or "", session_id)
    if not allowed:
        await websocket.close(code=4403)
        return

    _live_sockets += 1
    try:
        await websocket.accept()
        last_signature: str | None = None
        failures = 0
        while True:
            try:
                snapshot = await asyncio.to_thread(_live_snapshot_isolated, session_id)
                failures = 0
            except Exception:  # a database hiccup must not blank the counter
                failures += 1
                logger.warning(
                    "Live feed poll failed (%s in a row) for session %s",
                    failures,
                    session_id,
                )
                if failures >= 30:
                    break
                await asyncio.sleep(1.0)
                continue

            if snapshot.get("gone"):
                await websocket.send_json({"type": "ended", "reason": "session deleted"})
                break

            if snapshot["signature"] != last_signature:
                last_signature = snapshot["signature"]
                await websocket.send_json({"type": "live", **snapshot["payload"]})
            else:
                await websocket.send_json({"type": "ping"})

            if snapshot["payload"]["status"] != "live":
                # The final state has been delivered: stop polling a finished class.
                break
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        pass
    except Exception:  # pragma: no cover - client vanished mid-send
        logger.exception("Live feed for session %s ended unexpectedly", session_id)
    finally:
        _live_sockets -= 1
        try:
            # Always close: a feed that stops without a close frame leaves the
            # browser (and any proxy) hanging on a dead connection.
            await websocket.close()
        except Exception:  # pragma: no cover - already closed by the client
            pass
