"""Authentication: Google ID tokens (production) and dev sign-in (local)."""

from __future__ import annotations

import time

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User
from .regex_utils import extract_reg_no

ALGORITHM = "HS256"
_bearer = HTTPBearer(auto_error=False)


# --------------------------------------------------------------------------- tokens
def create_access_token(user: User) -> str:
    now = int(time.time())
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "iat": now,
        "exp": now + settings.access_token_ttl_minutes * 60,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])


def user_from_token(token: str, db: Session) -> User | None:
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        return None
    subject = payload.get("sub")
    if not subject:
        return None
    try:
        user_id = int(subject)
    except (TypeError, ValueError):
        return None
    return db.get(User, user_id)


# ------------------------------------------------------------------------ dependencies
def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    user = user_from_token(credentials.credentials, db)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired, sign in again")
    return user


def require_teacher(user: User = Depends(current_user)) -> User:
    if user.role != "teacher":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Teacher access required")
    return user


def require_student(user: User = Depends(current_user)) -> User:
    if user.role != "student":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Student access required")
    return user


# ----------------------------------------------------------------------------- identity
def verify_google_credential(credential: str) -> dict:
    """Verify a Google Identity Services ID token and return its claims."""
    if not settings.google_client_id:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google sign-in is not configured on this server",
        )
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token

        claims = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            settings.google_client_id,
        )
    except Exception as exc:  # invalid signature, expired, wrong audience...
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Google sign-in failed: {exc}") from exc

    if not claims.get("email_verified", True):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your Google email is not verified")
    return claims


def pretty_name(email: str) -> str:
    local = email.split("@", 1)[0]
    parts = [part for part in local.replace("_", ".").replace("-", ".").split(".") if part]
    cleaned: list[str] = []
    for part in parts:
        if any(char.isdigit() for char in part):
            continue
        cleaned.append(part.capitalize())
    return " ".join(cleaned) or local


def ensure_user(db: Session, email: str, name: str = "") -> User:
    """Create or refresh the account for a verified institute email address."""
    email = email.strip().lower()
    if not email.endswith("@" + settings.allowed_domain):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Only @{settings.allowed_domain} accounts can sign in",
        )

    # Emails are stored lower-case, but a legacy row may not be: match either way.
    existing = db.query(User).filter(func.lower(User.email) == email).first()
    if existing is not None:
        if name and existing.name != name:
            existing.name = name
            db.commit()
            db.refresh(existing)
        return existing

    reg_no = extract_reg_no(email)
    if email in settings.teacher_emails:
        user = User(email=email, name=name or pretty_name(email), role="teacher", reg_no=None)
    elif reg_no:
        clash = db.query(User).filter(User.reg_no == reg_no).first()
        if clash is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Registration number {reg_no} is already linked to another account",
            )
        user = User(email=email, name=name or pretty_name(email), role="student", reg_no=reg_no)
    else:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Your email does not contain a registration number. Ask an admin to add you.",
        )

    db.add(user)
    db.commit()
    db.refresh(user)
    return user
