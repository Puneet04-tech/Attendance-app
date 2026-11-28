"""Teacher-created logins and the separate consoles they open."""

from __future__ import annotations

import random

from app.db import SessionLocal
from app.models import User

from .conftest import auth_headers, login


def _teacher_email() -> str:
    """A teacher address that carries the employee ID, as the institute issues it."""
    return f"colleague.100{random.randint(100, 999)}@vitbhopal.ac.in"


def _student_email(reg_no: str) -> str:
    return f"tester.student.{reg_no.lower()}@VITBHOPAL.AC.IN"


def test_teacher_creates_a_teacher_login_that_signs_into_the_teacher_console(
    client, teacher_headers
):
    email = _teacher_email()
    response = client.post(
        "/api/accounts",
        headers=teacher_headers,
        json={"email": email, "name": "New Colleague", "role": "teacher"},
    )
    assert response.status_code == 201, response.text
    account = response.json()
    assert account["role"] == "teacher"
    assert account["reg_no"] is None
    assert account["name"] == "New Colleague"

    # The new login works immediately and lands in the teacher console.
    signed_in = login(client, email)
    assert signed_in["user"]["role"] == "teacher"
    headers = auth_headers(signed_in)
    assert client.get("/api/courses", headers=headers).status_code == 200
    assert client.get("/api/accounts", headers=headers).status_code == 200
    # ...and not in the student console.
    assert client.get("/api/me/attendance", headers=headers).status_code == 403

    # Same address, different case: still one account.
    duplicate = client.post(
        "/api/accounts",
        headers=teacher_headers,
        json={"email": email.upper(), "role": "teacher"},
    )
    assert duplicate.status_code == 409


def test_teacher_creates_a_student_login_with_canonical_registration(client, teacher_headers):
    reg_no = f"24BCE{random.randint(10000, 99999)}"
    email = _student_email(reg_no)

    response = client.post(
        "/api/accounts",
        headers=teacher_headers,
        json={"email": email, "role": "student"},
    )
    assert response.status_code == 201, response.text
    account = response.json()
    assert account["role"] == "student"
    assert account["reg_no"] == reg_no  # stored upper-case
    assert account["email"] == email.lower()

    signed_in = login(client, email)
    assert signed_in["user"]["role"] == "student"
    headers = auth_headers(signed_in)
    assert client.get("/api/me/attendance", headers=headers).status_code == 200
    # A student login cannot open the teacher console API.
    assert client.get("/api/courses", headers=headers).status_code == 403

    db = SessionLocal()
    try:
        stored = db.query(User).filter(User.reg_no == reg_no).all()
        assert len(stored) == 1
    finally:
        db.close()


def test_account_creation_rejects_bad_addresses_and_clashing_registrations(
    client, teacher_headers
):
    # Not an institute email.
    assert (
        client.post(
            "/api/accounts",
            headers=teacher_headers,
            json={"email": "someone@gmail.com", "role": "student"},
        ).status_code
        == 422
    )

    # A student address must carry the registration number.
    assert (
        client.post(
            "/api/accounts",
            headers=teacher_headers,
            json={"email": "notanumber@vitbhopal.ac.in", "role": "student"},
        ).status_code
        == 422
    )

    reg_no = f"24BCE{random.randint(10000, 99999)}"
    assert (
        client.post(
            "/api/accounts",
            headers=teacher_headers,
            json={"email": _student_email(reg_no), "role": "student"},
        ).status_code
        == 201
    )
    # A second address for the same registration number is refused.
    clash = client.post(
        "/api/accounts",
        headers=teacher_headers,
        json={"email": f"other.name.{reg_no.lower()}@vitbhopal.ac.in", "role": "student"},
    )
    assert clash.status_code == 409
    assert reg_no in clash.json()["detail"]


def test_only_teachers_can_create_accounts(client, student_headers):
    assert (
        client.post(
            "/api/accounts",
            headers=student_headers,
            json={"email": _teacher_email(), "role": "teacher"},
        ).status_code
        == 403
    )
    assert client.get("/api/accounts", headers=student_headers).status_code == 403
    assert (
        client.post(
            "/api/accounts",
            json={"email": _teacher_email(), "role": "teacher"},
        ).status_code
        == 401
    )


def test_teacher_account_can_be_created_with_an_employee_id(client, teacher_headers):
    email = f"prof.mehta{random.randint(1000, 9999)}@vitbhopal.ac.in"
    eid = f"100{random.randint(100, 999)}"

    created = client.post(
        "/api/accounts",
        headers=teacher_headers,
        json={"email": email, "role": "teacher", "emp_id": eid},
    )
    assert created.status_code == 201, created.text
    assert created.json()["emp_id"] == eid

    signed = client.post("/api/auth/dev", json={"email": email, "emp_id": eid})
    assert signed.status_code == 200, signed.text
    assert signed.json()["user"]["role"] == "teacher"

    # A teacher address with no employee ID anywhere cannot be created.
    missing = client.post(
        "/api/accounts",
        headers=teacher_headers,
        json={"email": f"prof.solo{random.randint(1000, 9999)}@vitbhopal.ac.in", "role": "teacher"},
    )
    assert missing.status_code == 422
    assert "employee ID" in missing.json()["detail"]

    listed = client.get("/api/accounts", headers=teacher_headers).json()
    assert any(account["emp_id"] == eid for account in listed["teachers"])


def test_account_list_shows_teachers_and_roster_students(client, teacher_headers):
    payload = client.get("/api/accounts", headers=teacher_headers).json()
    assert any(account["email"] == "prof.sharma@vitbhopal.ac.in" for account in payload["teachers"])
    assert payload["teachers"]
    assert any(account["reg_no"] == "24BCE10851" for account in payload["students"])
