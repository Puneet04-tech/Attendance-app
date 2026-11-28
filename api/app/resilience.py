"""Keeping a scan burst from turning into a 500.

On a free tier the database is the slow part: a 150-phone burst can exhaust the
SQLAlchemy pool, or the connection can be dropped while a serverless database
wakes up. Both are transient, so the scan endpoint retries the whole request
(it is idempotent) a couple of times, and anything still failing answers 503
with ``Retry-After`` instead of an unhandled 500.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar

from sqlalchemy.exc import (
    DisconnectionError,
    InterfaceError,
    OperationalError,
    TimeoutError as PoolTimeoutError,
)

logger = logging.getLogger("attendance")

T = TypeVar("T")

# Connection-level trouble only: IntegrityError and friends are real bugs and
# must keep failing immediately.
BUSY_ERRORS = (OperationalError, InterfaceError, DisconnectionError, PoolTimeoutError)


class DatabaseBusy(RuntimeError):
    """The database stayed unreachable for the whole retry budget."""


def run_with_retry(
    work: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay: float = 0.1,
    reset: Callable[[], None] | None = None,
) -> T:
    """Run ``work`` again on a transient connection error (0.1 s, then 0.2 s).

    ``reset`` is called between attempts so the session drops its dead
    connection and checks out a fresh one before the next try.
    """
    last: BaseException | None = None
    for attempt in range(max(1, attempts)):
        try:
            return work()
        except BUSY_ERRORS as exc:
            last = exc
            if reset is not None:
                try:
                    reset()
                except Exception:  # pragma: no cover - session already unusable
                    pass
            if attempt + 1 < attempts:
                logger.info(
                    "Transient database error (attempt %s/%s): %s",
                    attempt + 1,
                    attempts,
                    exc,
                )
                time.sleep(base_delay * (2**attempt))
    logger.error("Database still unavailable after %s attempts: %s", attempts, last)
    raise DatabaseBusy(str(last))
