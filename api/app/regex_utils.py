"""Institute email handling.

Registration numbers are derived from the authenticated email address and
validated again when a student types one in by hand.
"""

from __future__ import annotations

import re

# name part (may contain dots) . registration-number @ institute domain
EMAIL_RE = re.compile(r"^[a-z][a-z._-]*?\.(\d{2}[a-z]{3}\d{4,5})@vitbhopal\.ac\.in$", re.I)

# 2 digits (admission year) + 3 letters (branch) + 4-5 digits (serial)
REG_RE = re.compile(r"^\d{2}[A-Z]{3}\d{4,5}$")


def extract_reg_no(email: str) -> str | None:
    """Return the canonical (upper-case) registration number, or ``None``."""
    if not email:
        return None
    match = EMAIL_RE.match(email.strip())
    return match.group(1).upper() if match else None


def normalise_reg_no(reg_no: str) -> str | None:
    """Validate manual entry and normalise it, or return ``None``."""
    if not reg_no:
        return None
    candidate = reg_no.strip().upper()
    return candidate if REG_RE.match(candidate) else None


def is_institute_email(email: str, domain: str = "vitbhopal.ac.in") -> bool:
    return email.strip().lower().endswith("@" + domain.lower())
