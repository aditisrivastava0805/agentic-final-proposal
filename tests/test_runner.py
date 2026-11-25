import json
import sqlite3

import pytest

from conftest import free_port, run_runner

PAYMENTS = [
    {"payer": "Bob", "payee": "Alice", "amount_cents": 1250},
    {"payer": "Carol", "payee": "Alice", "amount_cents": 3400},
    {"payer": "Dave", "payee": "Carol", "amount_cents": 875},
]


@pytest.fixture
def payments_file(tmp_path):
    path = tmp_path / "payments.json"
    path.write_text(json.dumps(PAYMENTS))
    return path


@pytest.fixture
def run_db(tmp_path):
    return tmp_path / "run.db"


def steps(run_db):
    conn = sqlite3.connect(run_db)
    try:
        return conn.execute(
            "SELECT position, payer, payee, amount_cents, status, token,"
            " response_status, response_body FROM steps ORDER BY position"
        ).fetchall()
    finally:
        conn.close()


def statuses(run_db):
    return [row[4] for row in steps(run_db)]


def down_url():
    """A URL where nothing is listening: the request is refused immediately."""
    return f"http://127.0.0.1:{free_port()}"


def test_full_run_sends_exactly_one_request_per_payment(service, payments_file, run_db):
    result = run_runner(run_db, payments_file, service.url)

    assert result.returncode == 0, result.stdout
    assert "new run: 3 payments" in result.stdout
    assert "done: 3 payments completed" in result.stdout

    sent = [(p["payer"], p["payee"], p["amount_cents"]) for p in PAYMENTS]
    service_rows = service.rows()
    assert [row[1:] for row in service_rows] == sent

    rows = steps(run_db)
    assert [row[4] for row in rows] == ["COMPLETED"] * 3
    tokens = [row[5] for row in rows]
    assert len(set(tokens)) == 3
    assert tokens == [row[0] for row in service_rows]
    assert all(row[6] == 200 and json.loads(row[7])["request_id"] for row in rows)


def test_rerunning_a_finished_run_sends_nothing(service, payments_file, run_db):
    assert run_runner(run_db, payments_file, service.url).returncode == 0
    before = steps(run_db)

    result = run_runner(run_db, payments_file, service.url)

    assert result.returncode == 0, result.stdout
    assert "resuming: all 3 payments already COMPLETED, nothing to send" in result.stdout
    assert service.count_payment_requests() == 3
    assert "REPLAY" not in service.log()  # no request reached the service at all
    assert steps(run_db) == before


@pytest.mark.parametrize(
    "changed",
    [
        [{**PAYMENTS[0], "amount_cents": 1251}, PAYMENTS[1], PAYMENTS[2]],
        PAYMENTS + [{"payer": "Eve", "payee": "Bob", "amount_cents": 100}],
        PAYMENTS[:2],
        [PAYMENTS[1], PAYMENTS[0], PAYMENTS[2]],
        [{"payer": "Alice", "payee": "Bob", "amount_cents": 1250}, PAYMENTS[1], PAYMENTS[2]],
    ],
    ids=["amount_changed", "payment_added", "payment_removed", "order_swapped",
         "payer_payee_swapped"],
)
def test_changed_payments_file_is_refused_before_any_request(
    service, payments_file, run_db, changed
):
    assert run_runner(run_db, payments_file, service.url).returncode == 0
    before = steps(run_db)

    payments_file.write_text(json.dumps(changed))
    result = run_runner(run_db, payments_file, service.url)

    assert result.returncode == 5, result.stdout
    assert "refusing to start" in result.stdout
    assert service.count_payment_requests() == 3
    assert "REPLAY" not in service.log()
    assert steps(run_db) == before


def test_changed_payments_file_on_unfinished_run_is_refused(service, payments_file, run_db):
    assert run_runner(run_db, payments_file, down_url()).returncode == 3
    before = steps(run_db)
    assert before[0][4] == "IN_PROGRESS"

    payments_file.write_text(json.dumps(PAYMENTS[:2]))
    result = run_runner(run_db, payments_file, service.url)

    assert result.returncode == 5, result.stdout
    assert service.count_payment_requests() == 0
    assert steps(run_db) == before  # stored token untouched


def test_service_down_is_retryable_and_resume_reuses_the_token(service, payments_file, run_db):
    result = run_runner(run_db, payments_file, down_url())

    assert result.returncode == 3, result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]
    # The token was saved before the send was attempted.
    token = steps(run_db)[0][5]
    assert token
    assert service.count_payment_requests() == 0

    result = run_runner(run_db, payments_file, service.url)

    assert result.returncode == 0, result.stdout
    assert "resuming: payment 1 is IN_PROGRESS, retrying with stored token" in result.stdout
    assert steps(run_db)[0][5] == token
    assert service.rows()[0][0] == token
    assert service.count_payment_requests() == 3


def test_server_error_is_retryable(stub_service, payments_file, run_db):
    stub_service.status = 500
    stub_service.body = '{"error": "boom"}'

    result = run_runner(run_db, payments_file, stub_service.url)

    assert result.returncode == 3, result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]
    assert steps(run_db)[0][5]
    assert stub_service.requests == 1


def test_timeout_is_retryable(stub_service, payments_file, run_db):
    stub_service.delay = 2

    result = run_runner(run_db, payments_file, stub_service.url, timeout=0.5)

    assert result.returncode == 3, result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]


def test_client_error_is_rejected(stub_service, payments_file, run_db):
    stub_service.status = 422
    stub_service.body = '{"error": "different body"}'

    result = run_runner(run_db, payments_file, stub_service.url)

    assert result.returncode == 4, result.stdout
    assert "422" in result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]


@pytest.mark.parametrize(
    "response",
    [
        {"request_id": 1, "payer": "Bob", "payee": "Alice", "amount_cents": 9999},
        {"request_id": 1, "payer": "Alice", "payee": "Bob", "amount_cents": 1250},
        {"request_id": 1, "payer": "Bob", "payee": "Alice", "amount_cents": 1250.0},
        {"payer": "Bob", "payee": "Alice", "amount_cents": 1250},
        "not json",
    ],
    ids=["amount_differs", "payer_payee_swapped", "float_amount", "no_request_id",
         "not_json"],
)
def test_different_result_from_service_is_not_completed(
    stub_service, payments_file, run_db, response
):
    stub_service.status = 200
    stub_service.body = response if isinstance(response, str) else json.dumps(response)

    result = run_runner(run_db, payments_file, stub_service.url)

    assert result.returncode == 6, result.stdout
    assert "service returned a different result" in result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]
    assert steps(run_db)[0][6] is None  # no response saved as a completion


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"payer": "Bob", "payee": "Alice", "amount_cents": 1250}',
        "[]",
        '[{"payer": "Bob", "amount_cents": 1250}]',
        '[{"payer": "Bob", "payee": "Alice", "amount_cents": 1250, "note": "x"}]',
        '[{"payer": "", "payee": "Alice", "amount_cents": 1250}]',
        '[{"payer": "Bob", "payee": "Bob", "amount_cents": 1250}]',
        '[{"payer": "Bob", "payee": "Alice", "amount_cents": 0}]',
        '[{"payer": "Bob", "payee": "Alice", "amount_cents": 12.5}]',
        '[{"payer": "Bob", "payee": "Alice", "amount_cents": true}]',
    ],
    ids=["not_json", "not_a_list", "empty_list", "missing_field", "extra_field",
         "empty_name", "payer_is_payee", "zero_amount", "float_amount", "bool_amount"],
)
def test_invalid_payments_file_is_rejected_and_creates_no_run(
    service, payments_file, run_db, content
):
    payments_file.write_text(content)

    result = run_runner(run_db, payments_file, service.url)

    assert result.returncode == 2, result.stdout
    assert "invalid payments file" in result.stdout
    assert not run_db.exists()
    assert service.count_payment_requests() == 0


def test_run_db_refuses_a_started_step_without_a_token(payments_file, run_db):
    assert run_runner(run_db, payments_file, down_url()).returncode == 3

    conn = sqlite3.connect(run_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE steps SET status = 'IN_PROGRESS' WHERE position = 2")
    finally:
        conn.close()
