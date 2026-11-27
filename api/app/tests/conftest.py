"""Test fixtures.

Environment variables are set *before* the application package is imported so
that configuration points at a throwaway SQLite database.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP_DIR = Path(tempfile.mkdtemp(prefix="attendance-tests-"))

os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'test.db').as_posix()}"
os.environ["SECRET_KEY"] = "test-secret-key"
os.environ["DEV_AUTH"] = "1"
os.environ["GOOGLE_CLIENT_ID"] = ""
os.environ["DEMO_SEED"] = "1"
os.environ["TEACHER_EMAILS"] = "prof.sharma@vitbhopal.ac.in"
os.environ["ALLOWED_DOMAIN"] = "vitbhopal.ac.in"
# Generous limits so tests exercise behaviour, not throttling.
os.environ["SCAN_RATE_PER_MINUTE"] = "100000"
os.environ["SCAN_IP_RATE_PER_MINUTE"] = "1000000"
os.environ["LIVE_TOKEN_RATE_PER_MINUTE"] = "1000000"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

TEACHER_EMAIL = "prof.sharma@vitbhopal.ac.in"
STUDENT_EMAIL = "puneet.24BCE10851@vitbhopal.ac.in"
STUDENT_REG = "24BCE10851"


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, email: str) -> dict:
    response = client.post("/api/auth/dev", json={"email": email})
    assert response.status_code == 200, response.text
    return response.json()


def auth_headers(login_payload: dict) -> dict:
    return {"Authorization": f"Bearer {login_payload['access_token']}"}


@pytest.fixture(scope="session")
def teacher(client):
    return login(client, TEACHER_EMAIL)


@pytest.fixture(scope="session")
def student(client):
    return login(client, STUDENT_EMAIL)


@pytest.fixture(scope="session")
def teacher_headers(teacher):
    return auth_headers(teacher)


@pytest.fixture(scope="session")
def student_headers(student):
    return auth_headers(student)


@pytest.fixture(scope="session")
def course_id(client, teacher_headers) -> int:
    courses = client.get("/api/courses", headers=teacher_headers).json()
    assert courses, "demo course missing"
    return next(c["id"] for c in courses if c["code"] == "CSE2001")


@pytest.fixture()
def db_session():
    from app.db import SessionLocal

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def start_session(client, headers, course_id, late_after_minutes=None) -> dict:
    body = {"course_id": course_id}
    if late_after_minutes is not None:
        body["late_after_minutes"] = late_after_minutes
    response = client.post("/api/sessions", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def current_qr(client, headers, session_id) -> dict:
    response = client.get(f"/api/sessions/{session_id}/qr", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()
