"""Student self-service routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import require_student
from ..db import get_db
from ..models import Attendance, ClassSession, Course, Enrollment, User, to_iso
from ..serializers import user_out

router = APIRouter(prefix="/api", tags=["student"])


@router.get("/me/profile")
def profile(user: User = Depends(require_student)) -> dict:
    return user_out(user)


@router.get("/me/attendance")
def my_attendance(
    user: User = Depends(require_student),
    db: Session = Depends(get_db),
) -> dict:
    """Per-course attendance percentage plus recent attendance records."""
    enrollments = (
        db.query(Enrollment).filter(Enrollment.reg_no == user.reg_no).all()
    )
    course_ids = [e.course_id for e in enrollments]

    if not course_ids:
        return {"reg_no": user.reg_no, "courses": [], "recent": []}

    courses = {
        course.id: course
        for course in db.query(Course).filter(Course.id.in_(course_ids)).all()
    }
    total_sessions = dict(
        db.query(ClassSession.course_id, func.count(ClassSession.id))
        .filter(ClassSession.course_id.in_(course_ids))
        .group_by(ClassSession.course_id)
        .all()
    )
    attended = dict(
        db.query(ClassSession.course_id, func.count(Attendance.id))
        .join(Attendance, Attendance.session_id == ClassSession.id)
        .filter(
            ClassSession.course_id.in_(course_ids),
            Attendance.reg_no == user.reg_no,
        )
        .group_by(ClassSession.course_id)
        .all()
    )

    payload = []
    for course_id in course_ids:
        course = courses.get(course_id)
        if course is None:
            continue
        total = int(total_sessions.get(course_id, 0))
        present = int(attended.get(course_id, 0))
        payload.append(
            {
                "course_id": course.id,
                "code": course.code,
                "title": course.title,
                "total_sessions": total,
                "attended": present,
                "percentage": round((present / total) * 100, 1) if total else None,
            }
        )
    payload.sort(key=lambda item: item["code"])

    recent_rows = (
        db.query(Attendance, ClassSession, Course)
        .join(ClassSession, ClassSession.id == Attendance.session_id)
        .join(Course, Course.id == ClassSession.course_id)
        .filter(Attendance.reg_no == user.reg_no)
        .order_by(Attendance.marked_at.desc())
        .limit(25)
        .all()
    )
    recent = [
        {
            "session_id": session.id,
            "course_code": course.code,
            "course_title": course.title,
            "status": record.status,
            "method": record.method,
            "marked_at": to_iso(record.marked_at),
        }
        for record, session, course in recent_rows
    ]

    return {"reg_no": user.reg_no, "courses": payload, "recent": recent}
