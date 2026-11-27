"""Cached session snapshot: the hot scan path never reads PostgreSQL blindly."""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from .cache import get_cache
from .models import ClassSession, SessionRoster, to_epoch, to_iso

TTL_SECONDS = 10


def _key(session_id: str) -> str:
    return f"session:{session_id}"


def session_snapshot(db: Session, session_id: str) -> dict | None:
    cache = get_cache()
    cached = cache.get(_key(session_id))
    if cached:
        try:
            return json.loads(cached)
        except json.JSONDecodeError:  # pragma: no cover - corrupt entry
            cache.delete(_key(session_id))

    sess = db.get(ClassSession, session_id)
    if sess is None:
        return None

    snapshot = {
        "id": sess.id,
        "status": sess.status,
        "secret": sess.secret.hex(),
        "course_id": sess.course_id,
        "teacher_id": sess.teacher_id,
        "started_ts": to_epoch(sess.started_at),
        "started_at": to_iso(sess.started_at),
        "late_after_minutes": sess.late_after_minutes,
        # Empty means "the whole course roster"; a list restricts the slot.
        "roster": [
            reg_no
            for (reg_no,) in db.query(SessionRoster.reg_no)
            .filter(SessionRoster.session_id == sess.id)
            .all()
        ],
    }
    cache.set(_key(session_id), json.dumps(snapshot), TTL_SECONDS)
    return snapshot


def invalidate(session_id: str) -> None:
    get_cache().delete(_key(session_id))
