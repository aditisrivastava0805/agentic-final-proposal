"""An unplanned crash: the runner killed from outside, mid-send (W4, decisions 90-93).

`service.py --delay-ms N` waits N ms after committing a payment request and
before answering. A runner killed during that wait dies in window C: the
service has the request, the runner's step is still IN_PROGRESS. No crash
injection is involved; the kill comes from outside, like `pkill -9 -f
runner.py` in the demo. Resume must still ask each person exactly once.

Phase 1 tests are unchanged; these only add the delay.
"""

import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.request

import pytest

from conftest import RUNNER, SERVICE, ServiceProcess, free_port, run_runner, wait_until_listening
from test_settle_up import (EXPECTED_ROWS, approve, finish, make_app, run_steps,
                            service_rows)
from test_balances import post_group_fixture

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
DELAY_MS = 500


class DelayedService(ServiceProcess):
    """The real service started with --delay-ms."""

    def __init__(self, tmp_path, delay_ms):
        super().__init__(tmp_path)
        self.delay_ms = delay_ms

    def start(self):
        port = free_port()
        self.url = f"http://127.0.0.1:{port}"
        with open(self.log_path, "a") as log:
            self.proc = subprocess.Popen(
                [sys.executable, str(SERVICE), "--db", str(self.db_path), "--port", str(port),
                 "--delay-ms", str(self.delay_ms)],
                stdout=log, stderr=subprocess.STDOUT)
        wait_until_listening(port, self.proc)


@pytest.fixture
def slow_service(tmp_path):
    svc = DelayedService(tmp_path, DELAY_MS)
    svc.start()
    yield svc
    svc.kill()


def post(url, key, body):
    request = urllib.request.Request(
        url + "/payment-requests", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "Idempotency-Key": key})
    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status, response.read().decode(), time.monotonic() - started


def wait_for_rows(service, count, timeout=10):
    deadline = time.monotonic() + timeout
    while service.count_payment_requests() < count:
        assert time.monotonic() < deadline, "the service never recorded enough requests"
        time.sleep(0.02)


def kill_code():
    """proc.kill() is SIGKILL on Unix (exit code -9); on Windows it's exit code 1."""
    return 1 if os.name == "nt" else -9


# --- the delay itself --------------------------------------------------------------

def test_delay_waits_after_commit_and_changes_no_response(slow_service):
    body = {"payer": "Drew", "payee": "Alex", "amount_cents": 2122}
    status, first, elapsed = post(slow_service.url, "key-1", body)
    assert status == 200 and elapsed >= DELAY_MS / 1000
    assert json.loads(first) == {"request_id": 1, **body}

    # A replay is the saved response, byte for byte, and records nothing.
    status, again, _ = post(slow_service.url, "key-1", body)
    assert (status, again) == (200, first)
    assert slow_service.count_payment_requests() == 1
    assert "DEMO: responses delayed by 500 ms after commit" in slow_service.log()


def test_inbox_and_refusals_are_not_delayed(slow_service):
    started = time.monotonic()
    urllib.request.urlopen(slow_service.url + "/inbox", timeout=5).read()
    assert time.monotonic() - started < DELAY_MS / 1000

    post(slow_service.url, "key-1", {"payer": "Drew", "payee": "Alex", "amount_cents": 2122})
    started = time.monotonic()
    with pytest.raises(urllib.error.HTTPError) as refused:   # same key, other body
        post(slow_service.url, "key-1", {"payer": "Drew", "payee": "Alex", "amount_cents": 1})
    assert refused.value.code == 422
    assert time.monotonic() - started < DELAY_MS / 1000


def test_no_delay_unless_asked(service):
    body = {"payer": "Drew", "payee": "Alex", "amount_cents": 2122}
    status, _, elapsed = post(service.url, "key-1", body)
    assert status == 200 and elapsed < DELAY_MS / 1000
    assert "delayed" not in service.log()


# --- runner killed from outside, mid-send -------------------------------------------

def steps(run_db):
    conn = sqlite3.connect(run_db)
    try:
        return conn.execute("SELECT position, status, token FROM steps ORDER BY position").fetchall()
    finally:
        conn.close()


def test_runner_killed_while_waiting_then_resumed_sends_each_request_once(slow_service, tmp_path):
    event = json.load(open(os.path.join(FIXTURES, "sushi_dinner.json")))["input"]
    event_file = tmp_path / "event.json"
    event_file.write_text(json.dumps(event))
    run_db = tmp_path / "run.db"

    env = {k: v for k, v in os.environ.items() if k not in ("CRASH_AT", "CRASH_ON_STEP")}
    runner = subprocess.Popen(
        [sys.executable, str(RUNNER), "--db", str(run_db), "--event", str(event_file),
         "--service-url", slow_service.url],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    # Payment 3 is recorded; the service is still waiting to answer. Kill now.
    wait_for_rows(slow_service, 3)
    runner.kill()
    assert runner.wait() == kill_code()

    # Window C: the effect exists, the runner never wrote it down.
    assert [s[1] for s in steps(run_db)] == ["COMPLETED", "COMPLETED", "IN_PROGRESS",
                                             "PENDING", "PENDING", "PENDING"]
    token = steps(run_db)[2][2]
    assert slow_service.count_payment_requests() == 3

    resumed = run_runner(run_db, event_file, slow_service.url)
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "retrying with stored token" in resumed.stdout
    assert [s[1] for s in steps(run_db)] == ["COMPLETED"] * 6
    assert steps(run_db)[2][2] == token

    rows = slow_service.rows()
    assert len(rows) == 6
    assert len({key for key, *_ in rows}) == 6           # no key applied twice
    assert rows[2][0] == token
    log = slow_service.log()
    assert log.count("REPLAY key=") == 1
    assert log.count("client gone before the response (request was recorded)") == 1


def test_app_shows_a_killed_runner_as_stopped_from_outside_and_resumes(slow_service, tmp_path):
    flask_app, client = make_app(tmp_path, slow_service, demo=True)
    gid = post_group_fixture(client)
    sid = approve(client, gid).get_json()["id"]

    wait_for_rows(slow_service, 3)
    with flask_app.runners.lock:
        proc = flask_app.runners.procs[sid]
    proc.kill()
    view = finish(flask_app, client, sid)

    assert view["state"] == "interrupted" and view["can_resume"]
    assert "stopped from outside" in view["message"]
    if os.name != "nt":
        assert "(signal 9)" in view["message"]
    assert [p["status"] for p in view["payments"]][2] == "unconfirmed"
    token = run_steps(tmp_path, sid)[2][2]

    assert client.post(f"/api/settle-ups/{sid}/resume").status_code == 202
    view = finish(flask_app, client, sid)
    assert view["state"] == "completed"
    assert run_steps(tmp_path, sid)[2][2] == token
    assert service_rows(slow_service) == EXPECTED_ROWS          # 6, each once
    assert len({key for key, *_ in slow_service.rows()}) == 6
