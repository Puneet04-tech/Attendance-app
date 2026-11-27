"""Section 7 acceptance test: 150 students scanning at once.

Runs a real Uvicorn server in a background thread and fires 150 concurrent
scans, then asserts: zero failures, exactly 150 rows (not 151, not 149), and
that a retry burst never duplicates a student.
"""

from __future__ import annotations

import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from app.auth import create_access_token
from app.db import SessionLocal
from app.models import Attendance, ClassSession, Course, Enrollment, User

from .conftest import STUDENT_REG, auth_headers, current_qr, start_session

STUDENT_COUNT = 150


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def live_server():
    import uvicorn

    from app.main import app

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            if httpx.get(f"{base_url}/api/health", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:  # pragma: no cover - environment problem
        pytest.fail("Uvicorn did not start")

    try:
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture(scope="module")
def http_client(live_server):
    """One pooled client, so the numbers measure the API, not TCP churn."""
    limits = httpx.Limits(max_connections=60, max_keepalive_connections=60)
    with httpx.Client(base_url=live_server, timeout=30.0, limits=limits) as client:
        yield client


@pytest.fixture(scope="module")
def roster_tokens():
    """One bearer token per roster student (auth itself is not under test)."""
    db = SessionLocal()
    try:
        students = (
            db.query(User)
            .filter(User.role == "student")
            .order_by(User.reg_no)
            .limit(STUDENT_COUNT)
            .all()
        )
        assert len(students) == STUDENT_COUNT, "demo roster should have 150 students"
        return [(student.reg_no, create_access_token(student)) for student in students]
    finally:
        db.close()


def _session_course_id() -> int:
    db = SessionLocal()
    try:
        return db.query(Course).filter(Course.code == "CSE2001").one().id
    finally:
        db.close()


def test_150_concurrent_scans_produce_exactly_150_rows(client, teacher_headers, live_server, http_client, roster_tokens):
    course_id = _session_course_id()

    # Every roster student must be enrolled for the scan to pass the roster check.
    db = SessionLocal()
    try:
        enrolled = {row.reg_no for row in db.query(Enrollment).filter(Enrollment.course_id == course_id)}
        missing = {reg for reg, _ in roster_tokens} - enrolled
        assert not missing, "roster/fixture mismatch"
    finally:
        db.close()

    session = start_session(client, teacher_headers, course_id)
    session_id = session["id"]
    token = current_qr(client, teacher_headers, session_id)["token"]

    latencies: list[float] = []
    statuses: list[str] = []
    lock = threading.Lock()

    def scan_one(reg_no: str, bearer: str) -> None:
        headers = {"Authorization": f"Bearer {bearer}"}
        payload = {"token": token, "reg_no": reg_no, "device_id": f"dev-{reg_no}"}
        started = time.perf_counter()
        response = http_client.post("/api/scan", headers=headers, json=payload)
        if response.status_code == 410:
            # Real clients refresh on expiry; mirror that behaviour once.
            payload["token"] = current_qr(client, teacher_headers, session_id)["token"]
            response = http_client.post("/api/scan", headers=headers, json=payload)
        elapsed = (time.perf_counter() - started) * 1000
        with lock:
            latencies.append(elapsed)
            statuses.append(f"{response.status_code}:{response.json().get('status') if response.status_code == 200 else response.text[:80]}")

    # 150 virtual users inside one step window, like the k6 script in the doc.
    with ThreadPoolExecutor(max_workers=50) as pool:
        futures = [pool.submit(scan_one, reg_no, bearer) for reg_no, bearer in roster_tokens]
        for future in futures:
            future.result()

    assert len(statuses) == STUDENT_COUNT
    failures = [status for status in statuses if not status.startswith("200:")]
    assert failures == [], f"failed requests: {failures[:5]}"

    db = SessionLocal()
    try:
        rows = db.query(Attendance).filter(Attendance.session_id == session_id).count()
        late = (
            db.query(Attendance)
            .filter(Attendance.session_id == session_id, Attendance.status == "late")
            .count()
        )
    finally:
        db.close()

    assert rows == STUDENT_COUNT, f"expected exactly {STUDENT_COUNT} rows, got {rows}"
    assert late == 0

    latencies.sort()
    p95 = latencies[int(0.95 * (len(latencies) - 1))]
    print(f"\n150 concurrent scans: rows={rows} p50={latencies[len(latencies)//2]:.0f}ms p95={p95:.0f}ms")
    assert p95 < 3000, f"p95 latency too high on this machine: {p95:.0f} ms"


def test_duplicate_burst_never_double_counts(client, teacher_headers, live_server, http_client, roster_tokens, db_session):
    course_id = _session_course_id()
    session = start_session(client, teacher_headers, course_id)
    token = current_qr(client, teacher_headers, session["id"])["token"]

    reg_no, bearer = roster_tokens[0]
    headers = {"Authorization": f"Bearer {bearer}"}

    def hit(_index: int) -> int:
        return http_client.post(
            "/api/scan",
            headers=headers,
            json={"token": token, "reg_no": reg_no, "device_id": "retry-device"},
        ).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(hit, range(12)))

    assert all(code == 200 for code in codes), codes
    rows = (
        db_session.query(Attendance)
        .filter(Attendance.session_id == session["id"], Attendance.reg_no == reg_no)
        .count()
    )
    assert rows == 1, "a retry burst must never create a second row"


def test_live_counter_endpoint_matches_database(client, teacher_headers, live_server, http_client, roster_tokens):
    """The REST snapshot the teacher page loads before the WebSocket connects."""
    course_id = _session_course_id()
    session = start_session(client, teacher_headers, course_id)
    token = current_qr(client, teacher_headers, session["id"])["token"]

    for reg_no, bearer in roster_tokens[:5]:
        http_client.post(
            "/api/scan",
            headers={"Authorization": f"Bearer {bearer}"},
            json={"token": token, "reg_no": reg_no, "device_id": f"live-{reg_no}"},
        )

    payload = client.get(f"/api/sessions/{session['id']}/attendance", headers=teacher_headers).json()
    assert payload["marked"] == 5
    assert len(payload["attendance"]) == 5
    assert {row["status"] for row in payload["attendance"]} <= {"present", "late"}
