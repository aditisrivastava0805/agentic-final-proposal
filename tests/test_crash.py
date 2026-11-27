"""Crash injection and recovery: kill the runner at each crash window, then resume.

Every test runs the real service and the real runner as subprocesses. The crash
is os._exit(7) inside the runner, so the process really dies mid-step.
"""

import json

import pytest

from conftest import run_runner
from test_runner import PAYMENTS, steps

EXIT_CRASH = 7


@pytest.fixture
def payments_file(tmp_path):
    path = tmp_path / "payments.json"
    path.write_text(json.dumps(PAYMENTS))
    return path


@pytest.fixture
def run_db(tmp_path):
    return tmp_path / "run.db"


def crash_at(point, step=None):
    env = {"CRASH_AT": point}
    if step is not None:
        env["CRASH_ON_STEP"] = str(step)
    return env


def statuses(run_db):
    return [row[4] for row in steps(run_db)]


def token_of(run_db, position):
    return steps(run_db)[position - 1][5]


def replay_lines(service):
    return [line for line in service.log().splitlines() if line.startswith("REPLAY")]


def test_window_c_resume_does_not_duplicate(service, payments_file, run_db):
    """The main demo: the service recorded step 2, the runner died before saving it."""
    crashed = run_runner(run_db, payments_file, service.url, env=crash_at("after_effect", 2))

    assert crashed.returncode == EXIT_CRASH, crashed.stdout
    assert "crash injection armed: CRASH_AT=after_effect on payment 2" in crashed.stdout
    assert "payment 1/3: Bob owes Alice 1250 cents -> request_id 1" in crashed.stdout
    assert "CRASH_AT=after_effect on payment 2: exiting with code 7" in crashed.stdout
    assert statuses(run_db) == ["COMPLETED", "IN_PROGRESS", "PENDING"]
    token_2 = token_of(run_db, 2)
    rows = service.rows()
    assert len(rows) == 2  # the effect for step 2 happened
    assert rows[1][0] == token_2

    resumed = run_runner(run_db, payments_file, service.url)

    assert resumed.returncode == 0, resumed.stdout
    assert "crash injection armed" not in resumed.stdout
    assert "resuming: payment 2 is IN_PROGRESS, retrying with stored token" in resumed.stdout
    assert statuses(run_db) == ["COMPLETED"] * 3
    assert token_of(run_db, 2) == token_2
    assert service.count_payment_requests() == 3  # not 4: no duplicate for step 2
    assert replay_lines(service) == [
        f"REPLAY key={token_2}: returning saved response, no new payment request"
    ]
    # The runner saved the original response, not a new request.
    assert json.loads(steps(run_db)[1][7])["request_id"] == 2


def test_window_c_without_dedup_duplicates(no_dedup_service, payments_file, run_db):
    """Negative control: the same scenario with dedup off gives a duplicate.

    This proves the main test can fail: its "3, not 4" depends on the service.
    """
    service = no_dedup_service
    crashed = run_runner(run_db, payments_file, service.url, env=crash_at("after_effect", 2))

    assert crashed.returncode == EXIT_CRASH, crashed.stdout
    assert statuses(run_db) == ["COMPLETED", "IN_PROGRESS", "PENDING"]
    token_2 = token_of(run_db, 2)
    assert service.count_payment_requests() == 2

    resumed = run_runner(run_db, payments_file, service.url)

    assert resumed.returncode == 0, resumed.stdout
    assert statuses(run_db) == ["COMPLETED"] * 3
    assert token_of(run_db, 2) == token_2  # the runner did its part correctly
    rows = service.rows()
    assert len(rows) == 4
    assert [row[0] for row in rows].count(token_2) == 2  # Carol asked twice
    assert replay_lines(service) == []


def test_window_b_resume_sends_for_the_first_time(service, payments_file, run_db):
    """Intent saved, request never sent. The runner does exactly what it does in C."""
    crashed = run_runner(run_db, payments_file, service.url, env=crash_at("after_intent", 2))

    assert crashed.returncode == EXIT_CRASH, crashed.stdout
    assert statuses(run_db) == ["COMPLETED", "IN_PROGRESS", "PENDING"]
    token_2 = token_of(run_db, 2)
    assert token_2 is not None
    assert service.count_payment_requests() == 1  # step 2 never reached the service

    resumed = run_runner(run_db, payments_file, service.url)

    assert resumed.returncode == 0, resumed.stdout
    assert "resuming: payment 2 is IN_PROGRESS, retrying with stored token" in resumed.stdout
    assert statuses(run_db) == ["COMPLETED"] * 3
    assert token_of(run_db, 2) == token_2
    rows = service.rows()
    assert len(rows) == 3
    assert rows[1][0] == token_2
    assert replay_lines(service) == []  # first time the service sees this key


def test_window_a_resume_starts_step_normally(service, payments_file, run_db):
    crashed = run_runner(run_db, payments_file, service.url, env=crash_at("before_intent", 2))

    assert crashed.returncode == EXIT_CRASH, crashed.stdout
    assert statuses(run_db) == ["COMPLETED", "PENDING", "PENDING"]
    assert token_of(run_db, 2) is None
    assert service.count_payment_requests() == 1

    resumed = run_runner(run_db, payments_file, service.url)

    assert resumed.returncode == 0, resumed.stdout
    assert "resuming: continuing from payment 2 (PENDING)" in resumed.stdout
    assert statuses(run_db) == ["COMPLETED"] * 3
    assert service.count_payment_requests() == 3
    assert replay_lines(service) == []


def test_window_d_resume_skips_completed_step(service, payments_file, run_db):
    crashed = run_runner(run_db, payments_file, service.url, env=crash_at("after_complete", 2))

    assert crashed.returncode == EXIT_CRASH, crashed.stdout
    assert statuses(run_db) == ["COMPLETED", "COMPLETED", "PENDING"]
    step_2 = steps(run_db)[1]
    assert service.count_payment_requests() == 2

    resumed = run_runner(run_db, payments_file, service.url)

    assert resumed.returncode == 0, resumed.stdout
    assert "resuming: continuing from payment 3 (PENDING)" in resumed.stdout
    assert statuses(run_db) == ["COMPLETED"] * 3
    assert steps(run_db)[1] == step_2  # untouched
    assert service.count_payment_requests() == 3
    assert replay_lines(service) == []


def test_crash_on_step_defaults_to_first(service, payments_file, run_db):
    crashed = run_runner(run_db, payments_file, service.url, env=crash_at("after_effect"))

    assert crashed.returncode == EXIT_CRASH, crashed.stdout
    assert "crash injection armed: CRASH_AT=after_effect on payment 1" in crashed.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]
    assert service.count_payment_requests() == 1


def test_armed_crash_is_announced_at_startup(service, payments_file, run_db):
    """A leftover CRASH_AT must be obvious, even before the crash point is reached."""
    result = run_runner(run_db, payments_file, service.url, env=crash_at("after_complete", 3))

    assert result.returncode == EXIT_CRASH, result.stdout
    lines = result.stdout.splitlines()
    assert lines[0] == "crash injection armed: CRASH_AT=after_complete on payment 3"
    assert lines[1] == "new run: 3 payments"


def test_crash_twice_in_window_c_then_resume(service, payments_file, run_db):
    env = crash_at("after_effect", 2)
    assert run_runner(run_db, payments_file, service.url, env=env).returncode == EXIT_CRASH
    token_2 = token_of(run_db, 2)

    # The retry reaches the service (a replay), then the runner dies again.
    again = run_runner(run_db, payments_file, service.url, env=env)
    assert again.returncode == EXIT_CRASH, again.stdout
    assert statuses(run_db) == ["COMPLETED", "IN_PROGRESS", "PENDING"]
    assert service.count_payment_requests() == 2

    resumed = run_runner(run_db, payments_file, service.url)

    assert resumed.returncode == 0, resumed.stdout
    assert statuses(run_db) == ["COMPLETED"] * 3
    assert token_of(run_db, 2) == token_2
    assert service.count_payment_requests() == 3
    assert len(replay_lines(service)) == 2
    assert all(f"key={token_2}:" in line for line in replay_lines(service))


def test_unknown_crash_point_is_rejected(service, payments_file, run_db):
    result = run_runner(run_db, payments_file, service.url, env=crash_at("bogus"))

    assert result.returncode == 2, result.stdout
    assert "unknown CRASH_AT='bogus'" in result.stdout
    assert not run_db.exists() or steps(run_db) == []
    assert service.count_payment_requests() == 0


@pytest.mark.parametrize(
    "env, message",
    [
        ({"CRASH_AT": "after_effect", "CRASH_ON_STEP": "0"}, "CRASH_ON_STEP must be a positive integer"),
        ({"CRASH_AT": "after_effect", "CRASH_ON_STEP": "-1"}, "CRASH_ON_STEP must be a positive integer"),
        ({"CRASH_AT": "after_effect", "CRASH_ON_STEP": "two"}, "CRASH_ON_STEP must be a positive integer"),
        ({"CRASH_ON_STEP": "2"}, "CRASH_ON_STEP is set but CRASH_AT is not"),
    ],
    ids=["zero", "negative", "not_a_number", "step_without_point"],
)
def test_invalid_crash_step_is_rejected(service, payments_file, run_db, env, message):
    result = run_runner(run_db, payments_file, service.url, env=env)

    assert result.returncode == 2, result.stdout
    assert message in result.stdout
    assert not run_db.exists() or steps(run_db) == []
    assert service.count_payment_requests() == 0
