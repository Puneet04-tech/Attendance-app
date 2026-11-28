"""Application configuration.

Every value comes from the environment (a ``.env`` file at the repository root
is loaded automatically). Nothing secret lives in the code.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:  # python-dotenv is optional at runtime
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - fallback keeps the API bootable
    def load_dotenv(*_args, **_kwargs) -> bool:  # type: ignore[misc]
        return False


BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")


def _str(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    value = _str(name)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _list(name: str, default: str = "") -> tuple[str, ...]:
    raw = _str(name, default)
    return tuple(part.strip().lower() for part in raw.split(",") if part.strip())


def _database_url() -> str:
    """Database URL, with hosted-provider formats normalised.

    Render (like Heroku) hands out ``postgres://`` URLs and SQLAlchemy 2 wants an
    explicit driver; psycopg 3 is what requirements.txt installs.
    """
    raw = _str("DATABASE_URL", f"sqlite:///{(BASE_DIR / 'attendance.db').as_posix()}")
    for prefix in ("postgres://", "postgresql://"):
        if raw.startswith(prefix):
            return "postgresql+psycopg://" + raw.split("://", 1)[1]
    return raw


@dataclass(frozen=True)
class Settings:
    """Immutable, process-wide settings snapshot."""

    database_url: str
    public_base_url: str
    redis_url: str
    secret_key: str
    access_token_ttl_minutes: int
    google_client_id: str
    allowed_domain: str
    teacher_emails: tuple[str, ...]
    step_seconds: int
    valid_steps: int
    late_after_minutes: int
    dev_auth: bool
    demo_seed: bool
    scan_rate_per_minute: int
    scan_ip_rate_per_minute: int
    login_rate_per_minute: int
    live_token_rate_per_minute: int
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    email_from: str
    cors_origins: tuple[str, ...]
    static_dir: str

    @classmethod
    def from_env(cls) -> "Settings":
        google_client_id = _str("GOOGLE_CLIENT_ID")
        return cls(
            database_url=_database_url(),
            # Origin baked into the scanned QR link. Without it the request's own
            # origin is used, which is wrong when the teacher opens localhost.
            # Render publishes its own origin, so a deployed app needs no setup.
            public_base_url=_str("PUBLIC_BASE_URL", _str("RENDER_EXTERNAL_URL")).rstrip("/"),
            redis_url=_str("REDIS_URL"),
            secret_key=_str("SECRET_KEY", "dev-insecure-secret-change-me"),
            access_token_ttl_minutes=_int("ACCESS_TOKEN_TTL_MINUTES", 60 * 24 * 7),
            google_client_id=google_client_id,
            allowed_domain=_str("ALLOWED_DOMAIN", "vitbhopal.ac.in").lower(),
            teacher_emails=_list("TEACHER_EMAILS", "prof.sharma@vitbhopal.ac.in"),
            step_seconds=_int("QR_STEP_SECONDS", 5),
            # The screen rotates every 5 s (anti-proxy); a code stays accepted
            # for 4 steps so a scan queued behind a 150-phone burst still
            # lands. 20 s is far too short to photograph and relay a code.
            valid_steps=_int("QR_VALID_STEPS", 4),
            late_after_minutes=_int("LATE_AFTER_MINUTES", 10),
            # Local/demo sign-in is available whenever Google is not configured.
            dev_auth=_bool("DEV_AUTH", not google_client_id),
            demo_seed=_bool("DEMO_SEED", True),
            scan_rate_per_minute=_int("SCAN_RATE_PER_MINUTE", 60),
            # A whole classroom often shares one campus/carrier NAT address,
            # so the per-IP limit must clear a 150-student burst with retries.
            scan_ip_rate_per_minute=_int("SCAN_IP_RATE_PER_MINUTE", 3000),
            # A lab full of students behind one campus/CGNAT address all signs
            # in within the same minute; the old 60/min locked the room out.
            login_rate_per_minute=_int("LOGIN_RATE_PER_MINUTE", 300),
            live_token_rate_per_minute=_int("LIVE_TOKEN_RATE_PER_MINUTE", 600),
            smtp_host=_str("SMTP_HOST"),
            smtp_port=_int("SMTP_PORT", 587),
            smtp_user=_str("SMTP_USER"),
            smtp_password=_str("SMTP_PASSWORD"),
            email_from=_str("EMAIL_FROM", "attendance@vitbhopal.ac.in"),
            cors_origins=_list(
                "CORS_ORIGINS",
                "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:4173",
            ),
            static_dir=_str("STATIC_DIR", str(BASE_DIR / "api" / "app" / "static")),
        )


settings = Settings.from_env()
