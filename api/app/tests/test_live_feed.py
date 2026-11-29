"""The teacher's live screen must not be able to starve the students' scans.

The API is one Uvicorn process with a connection pool the scan endpoint shares
with everything else. The live WebSocket polls once a second for a whole
lesson, so it is the one connection that stays open for the entire class: if it
held a pooled connection while it slept, or ran its queries on the event loop,
one screen could make every student's scan wait or fail. These tests pin both
properties down.
"""

from __future__ import annotations

import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.db import engine

from .conftest import start_session


def _bearer(headers: dict) -> str:
    return headers["Authorization"].split(" ", 1)[1]


def test_live_socket_holds_no_pooled_connection_between_polls(client, teacher_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    url = f"/api/sessions/{session['id']}/live?token={_bearer(teacher_headers)}"

    assert engine.pool.checkedout() == 0, "nothing should be checked out before the socket"

    with client.websocket_connect(url) as socket:
        first = socket.receive_json()
        assert first["type"] == "live"
        assert first["status"] == "live"

        # Sample the pool for ~2 s while the socket sits idle between polls.
        samples = []
        for _ in range(20):
            samples.append(engine.pool.checkedout())
            time.sleep(0.1)

    # Before the fix this was 1 forever: the socket's Session kept its
    # connection checked out from accept() to close(). A poll legitimately
    # holds one for a few milliseconds, so assert on the idle majority.
    assert max(samples) <= 1, f"live feed held several connections: {samples}"
    assert samples.count(0) >= 15, f"live feed pinned a connection between polls: {samples}"

    deadline = time.time() + 5
    while engine.pool.checkedout() and time.time() < deadline:
        time.sleep(0.05)
    assert engine.pool.checkedout() == 0, "connection leaked after the socket closed"


def test_live_socket_rejects_a_student(client, teacher_headers, student_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    url = f"/api/sessions/{session['id']}/live?token={_bearer(student_headers)}"

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(url) as socket:
            socket.receive_json()


def test_live_socket_stops_polling_a_finished_class(client, teacher_headers, course_id):
    session = start_session(client, teacher_headers, course_id)
    ended = client.post(f"/api/sessions/{session['id']}/end", headers=teacher_headers)
    assert ended.status_code == 200, ended.text

    url = f"/api/sessions/{session['id']}/live?token={_bearer(teacher_headers)}"
    with client.websocket_connect(url) as socket:
        # The final state is delivered once, then the socket closes instead of
        # polling a finished class for as long as the tab stays open.
        message = socket.receive_json()
        assert message["type"] == "live"
        assert message["status"] == "ended"

        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
