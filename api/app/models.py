"""SQLAlchemy models mirroring section 8 of the design document."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)

from .db import Base


def utcnow() -> datetime:
    """Naive UTC timestamp (portable between SQLite and PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def to_epoch(value: datetime | None) -> float | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc).timestamp()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False, default="")
    role = Column(String(16), nullable=False, default="student")  # student | teacher
    reg_no = Column(String(32), unique=True, nullable=True, index=True)
    # Teacher employee ID: 100 followed by three digits (100675).
    emp_id = Column(String(16), unique=True, nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class Course(Base):
    __tablename__ = "courses"

    id = Column(Integer, primary_key=True)
    code = Column(String(32), unique=True, nullable=False)
    title = Column(String(255), nullable=False)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)


class Enrollment(Base):
    """Course roster: the source of truth for who may be marked."""

    __tablename__ = "enrollments"

    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True)
    reg_no = Column(String(32), primary_key=True)


class SessionRoster(Base):
    """Students the teacher listed for one class slot.

    When a lesson's slot has rows here, only these registration numbers may be
    marked for that lesson; without rows the whole course roster applies.
    """

    __tablename__ = "session_roster"

    session_id = Column(
        String(36),
        ForeignKey("class_sessions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    reg_no = Column(String(32), primary_key=True)


class ClassSession(Base):
    __tablename__ = "class_sessions"

    id = Column(String(36), primary_key=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False, index=True)
    teacher_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    secret = Column(LargeBinary, nullable=False)
    status = Column(String(16), nullable=False, default="live", index=True)  # live | ended
    started_at = Column(DateTime, nullable=False, default=utcnow)
    ended_at = Column(DateTime, nullable=True)
    late_after_minutes = Column(Integer, nullable=False, default=10)


class Attendance(Base):
    __tablename__ = "attendance"

    id = Column(Integer, primary_key=True)
    session_id = Column(
        String(36),
        ForeignKey("class_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reg_no = Column(String(32), nullable=False, index=True)
    marked_at = Column(DateTime, nullable=False, default=utcnow)
    status = Column(String(16), nullable=False, default="present")  # present | late
    method = Column(String(16), nullable=False, default="qr")  # qr | manual
    device_id = Column(String(64), nullable=True)
    ip = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)
    flagged = Column(Boolean, nullable=False, default=False)

    __table_args__ = (
        # The database, not the application, guarantees one row per student.
        UniqueConstraint("session_id", "reg_no", name="uq_attendance_session_reg"),
    )


class ScanLog(Base):
    """Audit trail of every scan attempt, successful or not."""

    __tablename__ = "scan_log"

    id = Column(Integer, primary_key=True)
    session_id = Column(String(36), nullable=True, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    reg_no = Column(String(32), nullable=True)
    result = Column(String(32), nullable=False)  # present | late | already_marked | rejected
    reason = Column(String(160), nullable=True)
    ip = Column(String(64), nullable=True)
    ts = Column(DateTime, nullable=False, default=utcnow, index=True)
