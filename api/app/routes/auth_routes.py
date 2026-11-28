"""Auth routes: config, dev sign-in, Google sign-in, current user."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .. import schemas
from ..auth import (
    create_access_token,
    current_user,
    ensure_user,
    user_from_token,
    verify_google_credential,
)
from ..config import settings
from ..db import get_db
from ..models import User
from ..ratelimit import client_ip, enforce
from ..serializers import user_out
from ..seed import DEMO_STUDENTS, DEMO_TEACHER

router = APIRouter(prefix="/api", tags=["auth"])


@router.get("/config")
def public_config() -> dict:
    """Everything the login screen needs; no secrets are exposed."""
    return {
        "google_client_id": settings.google_client_id,
        "dev_auth": settings.dev_auth,
        "allowed_domain": settings.allowed_domain,
        "step_seconds": settings.step_seconds,
        "valid_steps": settings.valid_steps,
        "late_after_minutes": settings.late_after_minutes,
        "demo_accounts": (
            [{"email": DEMO_TEACHER, "role": "teacher", "label": "Teacher demo"}]
            + [
                {"email": email, "role": "student", "label": f"Student demo ({name})"}
                for email, name in DEMO_STUDENTS
            ]
            if settings.dev_auth
            else []
        ),
    }


@router.post("/auth/dev")
def dev_login(body: schemas.DevLoginIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """Local-only sign-in. Enabled while Google OAuth is not configured."""
    if not settings.dev_auth:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Dev sign-in is disabled")
    enforce(
        f"devlogin:ip:{client_ip(request)}",
        settings.login_rate_per_minute,
        message="Too many sign-ins from this network — wait a minute and try again.",
    )
    user = ensure_user(db, body.email, emp_id=body.emp_id)
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": user_out(user),
    }


@router.post("/auth/google")
def google_login(body: schemas.GoogleLoginIn, request: Request, db: Session = Depends(get_db)) -> dict:
    enforce(
        f"google:ip:{client_ip(request)}",
        settings.login_rate_per_minute,
        message="Too many sign-ins from this network — wait a minute and try again.",
    )
    claims = verify_google_credential(body.credential)
    email = (claims.get("email") or "").lower()
    if not email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Google account has no email")
    user = ensure_user(db, email, claims.get("name") or "")
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": user_out(user),
    }


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return user_out(user)


@router.get("/me/token-check")
def token_check(token: str, db: Session = Depends(get_db)) -> dict:
    """Used only by tests/tools to confirm a raw token still resolves."""
    user = user_from_token(token, db)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")
    return user_out(user)
