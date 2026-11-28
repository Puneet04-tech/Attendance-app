"""Pydantic request models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class GoogleLoginIn(BaseModel):
    credential: str = Field(min_length=10)


class DevLoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    # Teachers may type their employee ID (100xxx) instead of embedding it.
    emp_id: str = Field(default="", max_length=16)


class AccountCreateIn(BaseModel):
    """A login a teacher creates for a colleague or a student."""

    email: str = Field(min_length=6, max_length=255)
    name: str = Field(default="", max_length=255)
    role: str = Field(default="student", pattern="^(student|teacher)$")
    # Required for a teacher whose address does not carry the employee ID.
    emp_id: str = Field(default="", max_length=16)


class CourseCreateIn(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    title: str = Field(min_length=2, max_length=255)


class StudentsIn(BaseModel):
    """Emails and/or registration numbers pasted by the teacher."""

    students: list[str] = Field(default_factory=list, max_length=2000)


class SessionCreateIn(BaseModel):
    course_id: int
    late_after_minutes: int | None = Field(default=None, ge=0, le=240)
    # Students listed for this one slot. Omit (or leave empty) for the whole class.
    roster: list[str] | None = Field(default=None, max_length=2000)


class ScanIn(BaseModel):
    token: str = Field(min_length=6, max_length=200)
    reg_no: str = Field(min_length=6, max_length=32)
    device_id: str | None = Field(default=None, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)


class ManualAttendanceIn(BaseModel):
    reg_no: str = Field(min_length=6, max_length=32)
    action: str = Field(default="add", pattern="^(add|remove)$")
