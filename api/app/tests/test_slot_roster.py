"""Teacher-owned subjects, student lists and per-slot rosters."""

from __future__ import annotations

import uuid

from app.db import SessionLocal
from app.models import Enrollment, SessionRoster, User

from .conftest import STUDENT_REG, auth_headers, current_qr, login

OTHER_EMAIL = "rahul.kumar.23BAI10123@vitbhopal.ac.in"
OTHER_REG = "23BAI10123"


def _new_course(client, teacher_headers) -> dict:
    code = f"T{uuid.uuid4().hex[:5].upper()}"
    response = client.post(
        "/api/courses",
        headers=teacher_headers,
        json={"code": code, "title": "Slot test subject"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_teacher_creates_subject_and_accounts_in_any_case(client, teacher_headers):
    course = _new_course(client, teacher_headers)
    assert course["enrolled"] == 0

    result = client.post(
        f"/api/courses/{course['id']}/students",
        headers=teacher_headers,
        json={
            "students": [
                "New.Student.24BCE90001@VITBHOPAL.AC.IN",
                "another.student.24bce90002@vitbhopal.ac.in",
                "not-a-student",
            ]
        },
    )
    assert result.status_code == 200, result.text
    summary = result.json()
    assert summary["added"] == 2
    assert summary["enrolled"] == 2
    assert summary["total_on_roster"] == 2
    assert summary["invalid"] == ["not-a-student"]

    db = SessionLocal()
    try:
        account = (
            db.query(User)
            .filter(User.email == "new.student.24bce90001@vitbhopal.ac.in")
            .first()
        )
        assert account is not None
        assert account.reg_no == "24BCE90001"  # stored upper-case, whatever was pasted
        assert account.role == "student"
        enrolled = {
            row.reg_no
            for row in db.query(Enrollment).filter(Enrollment.course_id == course["id"])
        }
        assert {"24BCE90001", "24BCE90002"} <= enrolled
    finally:
        db.close()

    # Re-pasting the same people (in a different case) adds nobody twice.
    again = client.post(
        f"/api/courses/{course['id']}/students",
        headers=teacher_headers,
        json={"students": ["new.student.24bce90001@vitbhopal.ac.in", "24BCE90002"]},
    ).json()
    assert again["added"] == 0
    assert again["already_known"] == 2
    assert again["total_on_roster"] == 2


def test_slot_roster_decides_who_can_mark(client, teacher_headers, course_id, student_headers):
    """Only the uploaded list may mark, and case never splits a student in two."""
    session = client.post(
        "/api/sessions",
        headers=teacher_headers,
        json={
            "course_id": course_id,
            # Mixed case exactly as it might be copied from a spreadsheet.
            "roster": ["Puneet.24bce10851@VITBHOPAL.AC.IN"],
        },
    )
    assert session.status_code == 201, session.text
    created = session.json()
    assert created["slot_roster"] is True
    assert created["enrolled"] == 1

    token = current_qr(client, teacher_headers, created["id"])["token"]

    # An enrolled classmate who is not on today's list is refused.
    outsider = auth_headers(login(client, OTHER_EMAIL))
    blocked = client.post(
        "/api/scan",
        headers=outsider,
        json={"token": token, "reg_no": OTHER_REG, "device_id": "slot-device-x"},
    )
    assert blocked.status_code == 403
    assert "list" in blocked.json()["detail"].lower()

    # The listed student marks normally, even typing the registration lower-case.
    allowed = client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": token, "reg_no": STUDENT_REG.lower(), "device_id": "slot-device-a"},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["status"] == "present"
    assert allowed.json()["reg_no"] == STUDENT_REG

    detail = client.get(f"/api/sessions/{created['id']}", headers=teacher_headers).json()
    assert detail["marked"] == 1
    assert detail["enrolled"] == 1


def test_slot_roster_can_be_replaced_while_live(client, teacher_headers, course_id):
    session = client.post(
        "/api/sessions",
        headers=teacher_headers,
        json={"course_id": course_id, "roster": ["24BCE10851"]},
    ).json()
    assert session["enrolled"] == 1

    updated = client.post(
        f"/api/sessions/{session['id']}/roster",
        headers=teacher_headers,
        json={"students": [STUDENT_REG.lower(), OTHER_EMAIL.upper()]},
    )
    assert updated.status_code == 200, updated.text
    payload = updated.json()
    assert payload["enrolled"] == 2
    assert payload["slot_roster"] is True

    # Clearing the list hands the session back to the whole course roster.
    cleared = client.post(
        f"/api/sessions/{session['id']}/roster",
        headers=teacher_headers,
        json={"students": []},
    ).json()
    assert cleared["slot_roster"] is False
    assert cleared["enrolled"] == 150

    db = SessionLocal()
    try:
        assert (
            db.query(SessionRoster).filter(SessionRoster.session_id == session["id"]).count()
            == 0
        )
    finally:
        db.close()


def test_manual_add_off_slot_list_is_flagged(client, teacher_headers, course_id):
    session = client.post(
        "/api/sessions",
        headers=teacher_headers,
        json={"course_id": course_id, "roster": [STUDENT_REG]},
    ).json()

    response = client.post(
        f"/api/sessions/{session['id']}/manual",
        headers=teacher_headers,
        json={"reg_no": "24BCE90009", "action": "add"},
    )
    assert response.status_code == 200
    row = next(r for r in response.json()["attendance"] if r["reg_no"] == "24BCE90009")
    assert row["flagged"] is True


def test_students_without_email_need_an_account(client, teacher_headers):
    course = _new_course(client, teacher_headers)
    summary = client.post(
        f"/api/courses/{course['id']}/students",
        headers=teacher_headers,
        json={"students": ["24BCE95555"]},
    ).json()
    assert summary["added"] == 0
    assert summary["conflicts"]
    assert summary["total_on_roster"] == 0
