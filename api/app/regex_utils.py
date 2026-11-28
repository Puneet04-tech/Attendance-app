"""Institute email handling.

Registration numbers are derived from the authenticated email address and
validated again when a student types one in by hand.

Emails arrive in every case spelling the institute uses — ``24bce10851``,
``24BCE10851``, ``Puneet.24BCE10851@VITBHOPAL.AC.IN`` — so the address is
always lower-cased and the registration number always upper-cased. A student
is one person, never two rows that differ only by case.
"""

from __future__ import annotations

import re

# name part (may contain dots) . registration-number @ institute domain.
# Matching is case-insensitive: 24bce10851, 24BCE10851 and Puneet.24BCE10851
# are one student.
EMAIL_RE = re.compile(r"^[a-z][a-z._-]*?\.(\d{2}[a-z]{3}\d{4,5})@vitbhopal\.ac\.in$", re.I)

# Teacher employee ID: 100 followed by three digits (100675, 100567...).
EMPLOYEE_ID_RE = re.compile(r"^100\d{3}$")

# name part . employee-id @ institute domain, e.g. prof.patel.100675@vitbhopal.ac.in
EMPLOYEE_EMAIL_RE = re.compile(r"^[a-z][a-z._-]*?\.(100\d{3})@vitbhopal\.ac\.in$", re.I)

# A registration number on its own, as typed or pasted.
REG_RE = re.compile(r"^\d{2}[A-Z]{3}\d{4,5}$")

# Separators used when a teacher pastes a list out of Excel or a mail client.
_SEPARATORS = re.compile(r"[\s,;]+")


def extract_reg_no(email: str) -> str | None:
    """Return the canonical (upper-case) registration number, or ``None``."""
    if not email:
        return None
    match = EMAIL_RE.match(email.strip())
    return match.group(1).upper() if match else None


def extract_emp_id(email: str) -> str | None:
    """Employee ID carried by a teacher address, or ``None``."""
    if not email:
        return None
    match = EMPLOYEE_EMAIL_RE.match(email.strip())
    return match.group(1) if match else None


def normalise_emp_id(emp_id: str) -> str | None:
    """Validate a typed employee ID (100xxx) and return it, or ``None``."""
    if not emp_id:
        return None
    candidate = emp_id.strip()
    return candidate if EMPLOYEE_ID_RE.match(candidate) else None


def normalise_reg_no(reg_no: str) -> str | None:
    """Validate manual entry and normalise it, or return ``None``."""
    if not reg_no:
        return None
    candidate = reg_no.strip().upper()
    return candidate if REG_RE.match(candidate) else None


def reg_sort_key(reg_no: str | None) -> tuple:
    """Sort key used by the Excel export: batch, then stream, then number.

    ``24BCE10851`` → batch ``24``, stream ``BCE``, number ``10851``. Comparisons
    therefore group students by admission year first (23-batch, then 24, 25,
    26), alphabetically by stream inside a batch (BAI before BCE), and
    numerically inside a stream (10056 before 10059). Anything that is not a
    registration number sorts last, alphabetically, so a stray row never lands
    in the middle of a batch.
    """
    text = (reg_no or "").strip().upper()
    if not REG_RE.match(text):
        return (1, 0, "", 0, text)
    return (0, int(text[:2]), text[2:5], int(text[5:]), text)


def is_institute_email(email: str, domain: str = "vitbhopal.ac.in") -> bool:
    return email.strip().lower().endswith("@" + domain.lower())


def parse_student_ref(value: str, domain: str = "vitbhopal.ac.in") -> dict | None:
    """Read one pasted entry: an institute email or a bare registration number.

    Returns ``{"email": <lower-case address or None>, "reg_no": <upper-case>}``,
    or ``None`` when the entry is neither.
    """
    if not value:
        return None
    candidate = value.strip().strip("<>()[]\"'").lower()
    if not candidate:
        return None
    if "@" in candidate:
        if not candidate.endswith("@" + domain.lower()):
            return None
        # The address keeps its meaning in any case; the registration number
        # is stored upper-case so a list can never hold the same student twice.
        reg_no = extract_reg_no(candidate)
        if reg_no is None:
            return None
        return {"email": candidate, "reg_no": reg_no}
    reg_no = normalise_reg_no(candidate)
    if reg_no is None:
        return None
    return {"email": None, "reg_no": reg_no}


def split_student_refs(chunks: list[str], domain: str = "vitbhopal.ac.in") -> tuple[list[dict], list[str]]:
    """Parse pasted text into student references, keeping the first per person.

    Returns ``(refs, rejected)`` where ``rejected`` holds the raw entries that
    were not an institute email or a registration number.
    """
    refs: dict[str, dict] = {}
    rejected: list[str] = []
    for chunk in chunks:
        for part in _SEPARATORS.split(chunk or ""):
            entry = part.strip()
            if not entry:
                continue
            parsed = parse_student_ref(entry, domain)
            if parsed is None:
                rejected.append(entry)
                continue
            reg_no = parsed["reg_no"]
            known = refs.get(reg_no)
            # Keep an email if any duplicate spelling of the same student has one.
            if known is None or (known["email"] is None and parsed["email"]):
                refs[reg_no] = parsed
    return list(refs.values()), rejected
