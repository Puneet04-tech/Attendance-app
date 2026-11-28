"""Dictionary builders shared by REST responses and the live WebSocket."""

from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import Attendance, ClassSession, Course, Enrollment, SessionRoster, User, to_iso
from .regex_utils import reg_sort_key


def user_out(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "reg_no": user.reg_no,
        "emp_id": user.emp_id,
    }


def course_out(db: Session, course: Course, enrolled: int | None = None) -> dict:
    if enrolled is None:
        enrolled = (
            db.query(func.count(Enrollment.reg_no))
            .filter(Enrollment.course_id == course.id)
            .scalar()
            or 0
        )
    return {
        "id": course.id,
        "code": course.code,
        "title": course.title,
        "teacher_id": course.teacher_id,
        "enrolled": int(enrolled),
    }


def attendance_rows(db: Session, session_id: str) -> list[dict]:
    """Marked students for a session, joined to their profile when available."""
    rows = (
        db.query(Attendance, User)
        .outerjoin(User, User.reg_no == Attendance.reg_no)
        .filter(Attendance.session_id == session_id)
        .order_by(Attendance.reg_no.asc())
        .all()
    )
    result = []
    for record, user in rows:
        result.append(
            {
                "id": record.id,
                "reg_no": record.reg_no,
                "name": user.name if user else "",
                "email": user.email if user else "",
                "status": record.status,
                "method": record.method,
                "marked_at": to_iso(record.marked_at),
                "flagged": bool(record.flagged),
            }
        )
    # The teacher's list, the live feed and the workbook all read like the class
    # register: batch (23 → 24 → 25 → 26), then stream, then number.
    result.sort(key=lambda row: reg_sort_key(row["reg_no"]))
    return result


def attendance_counts(db: Session, session_id: str) -> dict:
    counts = dict(
        db.query(Attendance.status, func.count(Attendance.id))
        .filter(Attendance.session_id == session_id)
        .group_by(Attendance.status)
        .all()
    )
    flagged = (
        db.query(func.count(Attendance.id))
        .filter(Attendance.session_id == session_id, Attendance.flagged.is_(True))
        .scalar()
        or 0
    )
    present = int(counts.get("present", 0))
    late = int(counts.get("late", 0))
    return {
        "present": present,
        "late": late,
        "marked": present + late,
        "flagged": int(flagged),
    }


def session_out(
    db: Session,
    session: ClassSession,
    course: Course | None = None,
    with_rows: bool = False,
) -> dict:
    course = course or db.get(Course, session.course_id)
    slot_size = (
        db.query(func.count(SessionRoster.reg_no))
        .filter(SessionRoster.session_id == session.id)
        .scalar()
        or 0
    )
    if slot_size:
        # The lesson was started from an uploaded list: that is the denominator.
        enrolled = int(slot_size)
    else:
        enrolled = (
            db.query(func.count(Enrollment.reg_no))
            .filter(Enrollment.course_id == session.course_id)
            .scalar()
            or 0
        )
    payload = {
        "id": session.id,
        "course_id": session.course_id,
        "course_code": course.code if course else "",
        "course_title": course.title if course else "",
        "status": session.status,
        "started_at": to_iso(session.started_at),
        "ended_at": to_iso(session.ended_at),
        "late_after_minutes": session.late_after_minutes,
        "enrolled": int(enrolled),
        # True when the count above is the uploaded slot list, not the course.
        "slot_roster": bool(slot_size),
        **attendance_counts(db, session.id),
    }
    if with_rows:
        payload["attendance"] = attendance_rows(db, session.id)
    return payload
