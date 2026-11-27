"""End-to-end scan flow through the HTTP API."""

from __future__ import annotations

from datetime import timedelta

from app.models import Attendance, ScanLog, User, utcnow
from app.session_cache import invalidate

from .conftest import STUDENT_REG, auth_headers, current_qr, login, start_session


def _token_from(client, headers, session_id: str) -> str:
    return current_qr(client, headers, session_id)["token"]


def test_health(client):
    payload = client.get("/api/health").json()
    assert payload["status"] == "ok"
    assert payload["step_seconds"] == 5


def test_config_exposes_demo_accounts(client):
    payload = client.get("/api/config").json()
    assert payload["dev_auth"] is True
    assert any(account["role"] == "teacher" for account in payload["demo_accounts"])


def test_teacher_dashboard_course_payload(client, teacher_headers):
    courses = client.get("/api/courses", headers=teacher_headers).json()
    assert courses[0]["enrolled"] >= 1
    assert {"id", "code", "title", "enrolled"} <= set(courses[0])


def test_scan_marks_present_then_is_idempotent(client, teacher_headers, student_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    token = _token_from(client, teacher_headers, session["id"])

    first = client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": token, "reg_no": STUDENT_REG, "device_id": "device-a"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "present"

    again = client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": token, "reg_no": STUDENT_REG, "device_id": "device-a"},
    )
    assert again.status_code == 200
    assert again.json()["status"] == "already_marked"

    detail = client.get(f"/api/sessions/{session['id']}", headers=teacher_headers).json()
    assert detail["marked"] == 1
    assert detail["enrolled"] == 150
    assert len(detail["attendance"]) == 1


def test_expired_token_is_rejected(client, teacher_headers, student_headers, course_id):
    import time

    from app.models import ClassSession
    from app.db import SessionLocal

    session = start_session(client, teacher_headers, course_id)
    token = _token_from(client, teacher_headers, session["id"])

    # Rewrite the token to a step that is one minute old, re-signed correctly,
    # so only the freshness window can reject it.
    from app.qr_token import make_token

    db = SessionLocal()
    try:
        secret = db.get(ClassSession, session["id"]).secret
    finally:
        db.close()
    stale = make_token(session["id"], secret, now=time.time() - 60)

    response = client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": stale, "reg_no": STUDENT_REG, "device_id": "device-a"},
    )
    assert response.status_code == 410
    assert "expired" in response.json()["detail"].lower()


def test_forged_token_is_rejected(client, teacher_headers, student_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    token = current_qr(client, teacher_headers, session["id"])["token"]
    prefix, sid, step, sig = token.split(".")
    forged = f"{prefix}.{sid}.{step}.{'a' * len(sig)}"

    response = client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": forged, "reg_no": STUDENT_REG, "device_id": "device-a"},
    )
    assert response.status_code == 400


def test_garbage_token_is_rejected(client, student_headers):
    response = client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": "https://example.com/not-a-qr", "reg_no": STUDENT_REG},
    )
    assert response.status_code == 400


def test_registration_number_must_match_account(client, teacher_headers, student_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    token = _token_from(client, teacher_headers, session["id"])

    response = client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": token, "reg_no": "24BCE99999", "device_id": "device-a"},
    )
    assert response.status_code == 403
    assert "does not match" in response.json()["detail"]


def test_student_not_on_roster_is_rejected(client, teacher_headers, course_id, teacher):
    # CSE2005 only has the first 60 students enrolled.
    courses = client.get("/api/courses", headers=teacher_headers).json()
    db_course = next(c for c in courses if c["code"] == "CSE2005")
    session = start_session(client, teacher_headers, db_course["id"])
    token = _token_from(client, teacher_headers, session["id"])

    from app.db import SessionLocal
    from app.models import Enrollment, User

    db = SessionLocal()
    try:
        enrolled = {row.reg_no for row in db.query(Enrollment).filter(Enrollment.course_id == db_course["id"])}
        outsider = (
            db.query(User)
            .filter(User.role == "student", ~User.reg_no.in_(enrolled))
            .first()
        )
        assert outsider is not None
        headers = auth_headers({"access_token": login(client, outsider.email)["access_token"]})
        outsider_reg = outsider.reg_no
    finally:
        db.close()

    response = client.post(
        "/api/scan",
        headers=headers,
        json={"token": token, "reg_no": outsider_reg, "device_id": "device-z"},
    )
    assert response.status_code == 403
    assert "enrolled" in response.json()["detail"]


def test_late_after_cutoff(client, teacher_headers, course_id, student, db_session):
    session = start_session(client, teacher_headers, course_id, late_after_minutes=1)

    from app.models import ClassSession

    record = db_session.get(ClassSession, session["id"])
    record.started_at = utcnow() - timedelta(minutes=5)
    db_session.commit()
    invalidate(session["id"])

    token = _token_from(client, teacher_headers, session["id"])
    headers = auth_headers(student)
    response = client.post(
        "/api/scan",
        headers=headers,
        json={"token": token, "reg_no": STUDENT_REG, "device_id": "device-late"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "late"


def test_ended_session_rejects_scans(client, teacher_headers, student_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    token = _token_from(client, teacher_headers, session["id"])

    ended = client.post(f"/api/sessions/{session['id']}/end", headers=teacher_headers)
    assert ended.status_code == 200
    assert ended.json()["status"] == "ended"

    response = client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": token, "reg_no": STUDENT_REG, "device_id": "device-a"},
    )
    assert response.status_code == 409


def test_qr_endpoint_refuses_ended_session(client, teacher_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    client.post(f"/api/sessions/{session['id']}/end", headers=teacher_headers)
    assert client.get(f"/api/sessions/{session['id']}/qr", headers=teacher_headers).status_code == 409


def test_qr_payload_is_a_scannable_link(client, teacher_headers, course_id):
    """The QR must encode a URL: a phone camera app can only act on a link."""
    session = start_session(client, teacher_headers, course_id)
    payload = current_qr(client, teacher_headers, session["id"])

    assert payload["scan_url"].startswith("http")
    assert payload["scan_url"].endswith(f"/s/{payload['token']}")
    # The link and the raw token agree, so either scanning path marks the same row.
    assert payload["scan_url"].split("/")[-1] == payload["token"]


def test_manual_add_and_remove(client, teacher_headers, course_id):
    session = start_session(client, teacher_headers, course_id)

    added = client.post(
        f"/api/sessions/{session['id']}/manual",
        headers=teacher_headers,
        json={"reg_no": "24bce10851", "action": "add"},
    )
    assert added.status_code == 200
    row = next(r for r in added.json()["attendance"] if r["reg_no"] == STUDENT_REG)
    assert row["method"] == "manual"
    assert row["flagged"] is False

    removed = client.post(
        f"/api/sessions/{session['id']}/manual",
        headers=teacher_headers,
        json={"reg_no": STUDENT_REG, "action": "remove"},
    )
    assert removed.status_code == 200
    assert all(r["reg_no"] != STUDENT_REG for r in removed.json()["attendance"])


def test_manual_add_off_roster_is_flagged(client, teacher_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    response = client.post(
        f"/api/sessions/{session['id']}/manual",
        headers=teacher_headers,
        json={"reg_no": "24BCE99999", "action": "add"},
    )
    assert response.status_code == 200
    row = next(r for r in response.json()["attendance"] if r["reg_no"] == "24BCE99999")
    assert row["flagged"] is True


def test_manual_rejects_bad_registration(client, teacher_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    response = client.post(
        f"/api/sessions/{session['id']}/manual",
        headers=teacher_headers,
        json={"reg_no": "nope", "action": "add"},
    )
    assert response.status_code == 422


def test_excel_export_is_a_valid_workbook(client, teacher_headers, student_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    token = _token_from(client, teacher_headers, session["id"])
    client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": token, "reg_no": STUDENT_REG, "device_id": "device-export"},
    )

    response = client.get(f"/api/sessions/{session['id']}/export.xlsx", headers=teacher_headers)
    assert response.status_code == 200
    assert response.content[:2] == b"PK"  # zip magic
    assert "spreadsheetml" in response.headers["content-type"]
    assert "attachment" in response.headers["content-disposition"]

    from io import BytesIO

    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(response.content))
    sheet = workbook["Attendance"]
    assert [cell.value for cell in sheet[1]] == ["Reg No", "Name", "Email", "Time", "Status", "Method", "Flagged"]
    assert sheet.max_row >= 2
    assert "Summary" in workbook.sheetnames


def test_student_cannot_use_teacher_routes(client, student_headers):
    assert client.get("/api/courses", headers=student_headers).status_code == 403
    assert (
        client.post("/api/sessions", headers=student_headers, json={"course_id": 1}).status_code
        == 403
    )


def test_teacher_cannot_scan(client, teacher_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    token = _token_from(client, teacher_headers, session["id"])
    response = client.post(
        "/api/scan",
        headers=teacher_headers,
        json={"token": token, "reg_no": STUDENT_REG},
    )
    assert response.status_code == 403


def test_unauthenticated_requests_are_rejected(client):
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/scan", json={"token": "x", "reg_no": "y"}).status_code == 401


def test_other_institute_account_without_registration_is_rejected(client):
    response = client.post("/api/auth/dev", json={"email": "someone@vitbhopal.ac.in"})
    assert response.status_code == 403


def test_non_institute_email_is_rejected(client):
    assert client.post("/api/auth/dev", json={"email": "x.24BCE10851@gmail.com"}).status_code == 403


def test_student_history_and_percentage(client, teacher_headers, student_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    token = _token_from(client, teacher_headers, session["id"])
    client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": token, "reg_no": STUDENT_REG, "device_id": "device-history"},
    )

    payload = client.get("/api/me/attendance", headers=student_headers).json()
    assert payload["reg_no"] == STUDENT_REG
    course = next(c for c in payload["courses"] if c["course_id"] == course_id)
    assert course["attended"] >= 1
    assert course["total_sessions"] >= 1
    assert 0 <= course["percentage"] <= 100
    assert payload["recent"][0]["course_code"] == "CSE2001"


def test_scan_attempts_are_audited(client, teacher_headers, student_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    client.post(
        "/api/scan",
        headers=student_headers,
        json={"token": f"ATT1.{session['id']}.1.{'0' * 16}", "reg_no": STUDENT_REG},
    )
    logs = client.get(f"/api/sessions/{session['id']}/scan-log", headers=teacher_headers).json()
    assert any(entry["result"] == "rejected" for entry in logs)


def test_shared_device_flags_the_second_student(client, teacher_headers, course_id):
    from app.db import SessionLocal
    from app.models import Enrollment, User

    session = start_session(client, teacher_headers, course_id)
    token = _token_from(client, teacher_headers, session["id"])

    db = SessionLocal()
    try:
        regs = [
            row.reg_no
            for row in db.query(Enrollment)
            .filter(Enrollment.course_id == course_id)
            .limit(2)
            .all()
        ]
        students = [
            db.query(User).filter(User.reg_no == reg).first()
            for reg in regs
        ]
        emails = [s.email for s in students if s is not None]
    finally:
        db.close()

    for index, email in enumerate(emails):
        headers = auth_headers(login(client, email))
        reg_no = email.split("@")[0].rsplit(".", 1)[-1].upper()
        response = client.post(
            "/api/scan",
            headers=headers,
            json={"token": token, "reg_no": reg_no, "device_id": "shared-phone"},
        )
        assert response.status_code == 200, response.text
        if index == 1:
            assert response.json()["flagged"] is True
