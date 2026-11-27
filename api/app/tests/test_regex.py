"""The exact test matrix from section 5 of the design document."""

from __future__ import annotations

import pytest

from app.regex_utils import EMAIL_RE, REG_RE, extract_reg_no, normalise_reg_no

VALID_CASES = [
    ("puneet.24BCE10851@vitbhopal.ac.in", "24BCE10851"),
    ("Puneet.24bce10851@VITBHOPAL.AC.IN", "24BCE10851"),
    ("rahul.kumar.23BAI10123@vitbhopal.ac.in", "23BAI10123"),
    ("a.24BCE1234@vitbhopal.ac.in", "24BCE1234"),
    ("first.last.23bai10123@vitbhopal.ac.in", "23BAI10123"),
]

INVALID_CASES = [
    "puneet.24BCE10851vitbhopal.ac.in",  # missing @
    "puneet.24BCE10851@gmail.com",  # wrong domain
    "24BCE10851@vitbhopal.ac.in",  # no name part
    "x.24BCE10851@vitbhopal.ac.in.hacker.com",  # lookalike domain
    "a.24BCE1@vitbhopal.ac.in",  # too few digits
    "a.24BC10851@vitbhopal.ac.in",  # too few letters
    "",
]


@pytest.mark.parametrize("email,expected", VALID_CASES)
def test_extracts_registration_number(email, expected):
    assert extract_reg_no(email) == expected


@pytest.mark.parametrize("email", INVALID_CASES)
def test_rejects_invalid_email(email):
    assert extract_reg_no(email) is None


def test_normalises_case_and_whitespace():
    assert extract_reg_no("  Puneet.24bce10851@vitbhopal.ac.in  ") == "24BCE10851"


def test_manual_entry_validation():
    assert normalise_reg_no(" 24bce10851 ") == "24BCE10851"
    assert normalise_reg_no("24BCE1085") == "24BCE1085"
    assert normalise_reg_no("24BCE1") is None
    assert normalise_reg_no("24BCE108511") is None
    assert normalise_reg_no("24BC-10851") is None
    assert normalise_reg_no("") is None


def test_regex_patterns_are_anchored():
    assert EMAIL_RE.pattern.startswith("^")
    assert EMAIL_RE.pattern.endswith("$")
    assert REG_RE.match("24BCE10851")


def test_domain_is_escaped_not_wildcard():
    # A dot in the pattern must be escaped or "vitbhopalXacXin" would match.
    assert "\\.ac\\.in" in EMAIL_RE.pattern
