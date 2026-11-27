"""Pydantic request models."""

from __future__ import annotations

from pydantic import BaseModel, Field


class GoogleLoginIn(BaseModel):
    credential: str = Field(min_length=10)


class DevLoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)


class SessionCreateIn(BaseModel):
    course_id: int
    late_after_minutes: int | None = Field(default=None, ge=0, le=240)


class ScanIn(BaseModel):
    token: str = Field(min_length=6, max_length=200)
    reg_no: str = Field(min_length=6, max_length=32)
    device_id: str | None = Field(default=None, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)


class ManualAttendanceIn(BaseModel):
    reg_no: str = Field(min_length=6, max_length=32)
    action: str = Field(default="add", pattern="^(add|remove)$")
