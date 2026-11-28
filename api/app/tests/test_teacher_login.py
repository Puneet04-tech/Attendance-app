"""Teacher sign-in uses an employee ID (100xxx), never a student registration."""

from __future__ import annotations

import random

from .conftest import auth_headers


def _eid() -> str:
    return f"100{random.randint(100, 999)}"


def _unique_name(prefix: str) -> str:
    return f"{prefix}.{random.randint(100000, 999999)}@vitbhopal.ac.in"


def test_email_carrying_an_employee_id_signs_in_as_a_teacher(client):
    eid = _eid()
    response = client.post(
        "/api/auth/dev", json={"email": f"prof.patel.{eid}@vitbhopal.ac.in"}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["user"]["role"] == "teacher"
    assert payload["user"]["emp_id"] == eid
    assert payload["user"]["reg_no"] is None

    headers = auth_headers(payload)
    assert client.get("/api/courses", headers=headers).status_code == 200
    assert client.get("/api/me/attendance", headers=headers).status_code == 403


def test_employee_id_can_be_typed_on_the_teacher_console(client):
    eid = _eid()
    email = _unique_name("prof.rao")
    response = client.post("/api/auth/dev", json={"email": email, "emp_id": eid})
    assert response.status_code == 200, response.text
    account = response.json()["user"]
    assert account["role"] == "teacher"
    assert account["emp_id"] == eid

    # The ID is the teacher's identity: no second account may claim it.
    clash = client.post("/api/auth/dev", json={"email": _unique_name("prof.iyer"), "emp_id": eid})
    assert clash.status_code == 409
    assert eid in clash.json()["detail"]

    # Signing in again with the same pair finds the same account.
    again = client.post("/api/auth/dev", json={"email": email, "emp_id": eid})
    assert again.status_code == 200
    assert again.json()["user"]["id"] == account["id"]


def test_malformed_employee_ids_are_rejected(client):
    email = _unique_name("prof.bad")
    for bad in ("10067", "200675", "1006750", "1006a5", "999999"):
        response = client.post("/api/auth/dev", json={"email": email, "emp_id": bad})
        assert response.status_code == 422, bad
        assert "employee id" in response.json()["detail"].lower()


def test_email_without_registration_or_employee_id_explains_both(client):
    response = client.post("/api/auth/dev", json={"email": _unique_name("prof.nobody")})
    assert response.status_code == 403
    detail = response.json()["detail"]
    assert "registration number" in detail
    assert "employee ID" in detail


def test_a_student_address_cannot_claim_an_employee_id(client):
    reg_no = f"24BCE{random.randint(20000, 99999)}"
    response = client.post(
        "/api/auth/dev",
        json={"email": f"some.student.{reg_no.lower()}@vitbhopal.ac.in", "emp_id": _eid()},
    )
    assert response.status_code == 422
    assert "student registration number" in response.json()["detail"]
