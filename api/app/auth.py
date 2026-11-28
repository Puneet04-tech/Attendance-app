"""Authentication: Google ID tokens (production) and dev sign-in (local)."""

from __future__ import annotations

import hashlib
import json
import time

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func
from sqlalchemy.orm import Session

from .cache import get_cache
from .config import settings
from .db import get_db
from .models import User
from .regex_utils import extract_emp_id, extract_reg_no, normalise_emp_id
from .resilience import run_with_retry

ALGORITHM = "HS256"
_bearer = HTTPBearer(auto_error=False)

# A verified bearer token is remembered for half a minute. Scanning 150 phones
# then costs 150 writes instead of 150 extra profile reads on the free database.
USER_CACHE_TTL = 30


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


def _cache_key(token: str) -> str:
    return "auth:" + hashlib.sha256(token.encode()).hexdigest()[:32]


def _payload(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "reg_no": user.reg_no,
        "emp_id": user.emp_id,
    }


def _from_payload(data: dict) -> User:
    """Rebuild a read-only copy; every column it needs is already loaded."""
    return User(
        id=data["id"],
        email=data["email"],
        name=data["name"],
        role=data["role"],
        reg_no=data["reg_no"],
        emp_id=data["emp_id"],
    )


# ------------------------------------------------------------------------ dependencies
def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")

    token = credentials.credentials
    cache = get_cache()
    key = _cache_key(token)
    cached = cache.get(key)
    if cached:
        try:
            return _from_payload(json.loads(cached))
        except (json.JSONDecodeError, KeyError):  # pragma: no cover - corrupt entry
            cache.delete(key)

    # A burst that exhausts the pool must not turn into a 500 before the
    # endpoint's own retry even starts.
    user = run_with_retry(lambda: user_from_token(token, db), reset=db.rollback)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired, sign in again")
    cache.set(key, json.dumps(_payload(user)), USER_CACHE_TTL)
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


def ensure_user(db: Session, email: str, name: str = "", emp_id: str = "") -> User:
    """Create or refresh the account for a verified institute email address.

    A teacher is identified by an employee ID (100xxx), the way a student is
    identified by a registration number: either the address carries it
    (``prof.patel.100675@vitbhopal.ac.in``) or it is typed in at sign-in.
    """
    email = email.strip().lower()
    if not email.endswith("@" + settings.allowed_domain):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Only @{settings.allowed_domain} accounts can sign in",
        )

    supplied_emp: str | None = None
    if emp_id and emp_id.strip():
        supplied_emp = normalise_emp_id(emp_id)
        if supplied_emp is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Employee ID must be 100 followed by three digits, e.g. 100675",
            )

    reg_no = extract_reg_no(email)
    account_emp = extract_emp_id(email) or supplied_emp
    if reg_no and account_emp:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "That is a student registration number, not an employee ID",
        )

    # Emails are stored lower-case, but a legacy row may not be: match either way.
    existing = db.query(User).filter(func.lower(User.email) == email).first()
    if existing is not None:
        changed = False
        if name and existing.name != name:
            existing.name = name
            changed = True
        if account_emp and existing.emp_id != account_emp:
            if existing.emp_id:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"This account is linked to employee ID {existing.emp_id}",
                )
            taken = db.query(User).filter(User.emp_id == account_emp).first()
            if taken is not None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"Employee ID {account_emp} is already linked to {taken.email}",
                )
            existing.emp_id = account_emp
            changed = True
        if changed:
            db.commit()
            db.refresh(existing)
        return existing

    if account_emp or email in settings.teacher_emails:
        if account_emp:
            taken = db.query(User).filter(User.emp_id == account_emp).first()
            if taken is not None:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"Employee ID {account_emp} is already linked to {taken.email}",
                )
        user = User(
            email=email,
            name=name or pretty_name(email),
            role="teacher",
            reg_no=None,
            emp_id=account_emp,
        )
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
            "This email has no registration number or employee ID. Students sign in with "
            "their registration number in the address; teachers need their employee ID "
            "(100xxx), either in the address or entered on the teacher console.",
        )

    db.add(user)
    db.commit()
    db.refresh(user)
    return user
