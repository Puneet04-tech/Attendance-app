"""Teacher routes: courses, sessions, rotating QR, live feed, manual override,
Excel export and the end-of-session report."""

from __future__ import annotations

import asyncio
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

from ..auth import require_teacher, user_from_token
from ..config import settings
from ..db import SessionLocal, get_db
from ..export import build_xlsx, export_filename
from ..mailer import report_body, send_report
from ..models import Attendance, ClassSession, Course, Enrollment, ScanLog, User, utcnow
from ..qr_token import token_payload
from ..ratelimit import enforce
from ..regex_utils import normalise_reg_no
from ..schemas import ManualAttendanceIn, SessionCreateIn
from ..serializers import attendance_counts, attendance_rows, course_out, session_out
from ..session_cache import invalidate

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


# ------------------------------------------------------------------------- courses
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
    db.commit()
    db.refresh(sess)
    invalidate(sess.id)
    return session_out(db, sess, course)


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
            db.add(
                Attendance(
                    session_id=sess.id,
                    reg_no=reg_no,
                    marked_at=utcnow(),
                    status="present",
                    method="manual",
                    user_agent=f"teacher:{user.email}",
                    flagged=enrolled is None,
                )
            )
            db.add(
                ScanLog(
                    session_id=sess.id,
                    user_id=user.id,
                    reg_no=reg_no,
                    result="present",
                    reason="manual add by teacher" + ("" if enrolled else " (not on roster)"),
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
def _live_snapshot(db: Session, session_id: str) -> dict:
    db.expire_all()
    sess = db.get(ClassSession, session_id)
    if sess is None:
        return {"gone": True}
    counts = attendance_counts(db, session_id)
    rows = attendance_rows(db, session_id)
    signature = f"{sess.status}:{counts['marked']}:{counts['flagged']}:{rows[-1]['id'] if rows else 0}"
    return {
        "signature": signature,
        "payload": {
            "status": sess.status,
            "enrolled": session_out(db, sess)["enrolled"],
            **counts,
            "attendance": rows,
        },
    }


@router.websocket("/sessions/{session_id}/live")
async def live_feed(websocket: WebSocket, session_id: str, token: str | None = Query(default=None)):
    """Push the live counter and list to the teacher, at most once per second."""
    db = SessionLocal()
    try:
        user = user_from_token(token or "", db)
        sess = db.get(ClassSession, session_id)
        if user is None or user.role != "teacher" or sess is None or sess.teacher_id != user.id:
            await websocket.close(code=4403)
            return

        await websocket.accept()
        last_signature: str | None = None
        while True:
            snapshot = _live_snapshot(db, session_id)
            if snapshot.get("gone"):
                await websocket.send_json({"type": "ended", "reason": "session deleted"})
                break

            if snapshot["signature"] != last_signature:
                last_signature = snapshot["signature"]
                await websocket.send_json({"type": "live", **snapshot["payload"]})
            else:
                await websocket.send_json({"type": "ping"})
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        pass
    except Exception:  # pragma: no cover - client vanished mid-send
        pass
    finally:
        db.close()
