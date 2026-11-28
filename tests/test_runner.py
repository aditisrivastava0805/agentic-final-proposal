import copy
import json
import sqlite3
from pathlib import Path

import pytest

from conftest import free_port, run_runner

# The runner tests use the greedy_loses event: the engine splits it into 3
# payments, Casey -> Alex 4000, Drew -> Alex 3000, Emery -> Blair 5000.
FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "greedy_loses.json").read_text())
EVENT = FIXTURE["input"]
PAYMENTS = FIXTURE["expected"]["payments"]


def changed_event(edit):
    """A copy of EVENT with `edit` applied to it."""
    event = copy.deepcopy(EVENT)
    edit(event)
    return event


@pytest.fixture
def event_file(tmp_path):
    path = tmp_path / "event.json"
    path.write_text(json.dumps(EVENT))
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


def test_full_run_sends_exactly_one_request_per_payment(service, event_file, run_db):
    result = run_runner(run_db, event_file, service.url)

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


def test_rerunning_a_finished_run_sends_nothing(service, event_file, run_db):
    assert run_runner(run_db, event_file, service.url).returncode == 0
    before = steps(run_db)

    result = run_runner(run_db, event_file, service.url)

    assert result.returncode == 0, result.stdout
    assert "resuming: all 3 payments already COMPLETED, nothing to send" in result.stdout
    assert service.count_payment_requests() == 3
    assert "REPLAY" not in service.log()  # no request reached the service at all
    assert steps(run_db) == before


def raise_steak_price(event):
    event["receipts"][0]["items"][0]["price_cents"] = 4001


def add_a_person(event):
    event["receipts"][0]["items"].append({"name": "dessert", "price_cents": 500, "shared_by": ["Finn"]})


def remove_pasta(event):
    del event["receipts"][0]["items"][1]


def alex_paid_for_gas(event):
    event["receipts"][1]["payer"] = "Alex"


@pytest.mark.parametrize(
    "changed",
    [
        changed_event(raise_steak_price),
        changed_event(add_a_person),
        changed_event(remove_pasta),
        changed_event(alex_paid_for_gas),
    ],
    ids=["amount_changed", "payment_added", "payment_removed", "payee_changed"],
)
def test_changed_event_file_is_refused_before_any_request(
    service, event_file, run_db, changed
):
    assert run_runner(run_db, event_file, service.url).returncode == 0
    before = steps(run_db)

    event_file.write_text(json.dumps(changed))
    result = run_runner(run_db, event_file, service.url)

    assert result.returncode == 5, result.stdout
    assert "refusing to start" in result.stdout
    assert service.count_payment_requests() == 3
    assert "REPLAY" not in service.log()
    assert steps(run_db) == before


def test_changed_event_file_on_unfinished_run_is_refused(service, event_file, run_db):
    assert run_runner(run_db, event_file, down_url()).returncode == 3
    before = steps(run_db)
    assert before[0][4] == "IN_PROGRESS"

    event_file.write_text(json.dumps(changed_event(remove_pasta)))
    result = run_runner(run_db, event_file, service.url)

    assert result.returncode == 5, result.stdout
    assert service.count_payment_requests() == 0
    assert steps(run_db) == before  # stored token untouched


def test_service_down_is_retryable_and_resume_reuses_the_token(service, event_file, run_db):
    result = run_runner(run_db, event_file, down_url())

    assert result.returncode == 3, result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]
    # The token was saved before the send was attempted.
    token = steps(run_db)[0][5]
    assert token
    assert service.count_payment_requests() == 0

    result = run_runner(run_db, event_file, service.url)

    assert result.returncode == 0, result.stdout
    assert "resuming: payment 1 is IN_PROGRESS, retrying with stored token" in result.stdout
    assert steps(run_db)[0][5] == token
    assert service.rows()[0][0] == token
    assert service.count_payment_requests() == 3


def test_server_error_is_retryable(stub_service, event_file, run_db):
    stub_service.status = 500
    stub_service.body = '{"error": "boom"}'

    result = run_runner(run_db, event_file, stub_service.url)

    assert result.returncode == 3, result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]
    assert steps(run_db)[0][5]
    assert stub_service.requests == 1


def test_timeout_is_retryable(stub_service, event_file, run_db):
    stub_service.delay = 2

    result = run_runner(run_db, event_file, stub_service.url, timeout=0.5)

    assert result.returncode == 3, result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]


def test_client_error_is_rejected(stub_service, event_file, run_db):
    stub_service.status = 422
    stub_service.body = '{"error": "different body"}'

    result = run_runner(run_db, event_file, stub_service.url)

    assert result.returncode == 4, result.stdout
    assert "422" in result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]


@pytest.mark.parametrize(
    "response",
    [
        {"request_id": 1, "payer": "Casey", "payee": "Alex", "amount_cents": 9999},
        {"request_id": 1, "payer": "Alex", "payee": "Casey", "amount_cents": 4000},
        {"request_id": 1, "payer": "Casey", "payee": "Alex", "amount_cents": 4000.0},
        {"payer": "Casey", "payee": "Alex", "amount_cents": 4000},
        "not json",
    ],
    ids=["amount_differs", "payer_payee_swapped", "float_amount", "no_request_id",
         "not_json"],
)
def test_different_result_from_service_is_not_completed(
    stub_service, event_file, run_db, response
):
    stub_service.status = 200
    stub_service.body = response if isinstance(response, str) else json.dumps(response)

    result = run_runner(run_db, event_file, stub_service.url)

    assert result.returncode == 6, result.stdout
    assert "service returned a different result" in result.stdout
    assert statuses(run_db) == ["IN_PROGRESS", "PENDING", "PENDING"]
    assert steps(run_db)[0][6] is None  # no response saved as a completion


def test_cosmetic_event_change_resumes_normally(service, event_file, run_db):
    """Decision 11 compares the computed payments, not the file's text."""
    assert run_runner(run_db, event_file, service.url).returncode == 0
    before = steps(run_db)

    def rename_and_reorder(event):
        event["receipts"][0]["id"] = "steakhouse"
        event["receipts"][0]["items"][0]["name"] = "ribeye"
        event["receipts"].reverse()

    event_file.write_text(json.dumps(changed_event(rename_and_reorder)))
    result = run_runner(run_db, event_file, service.url)

    assert result.returncode == 0, result.stdout
    assert "resuming: all 3 payments already COMPLETED, nothing to send" in result.stdout
    assert service.count_payment_requests() == 3
    assert steps(run_db) == before


ELEVEN_PEOPLE = {"receipts": [{
    "id": "party", "payer": "P0", "total_cents": 1100,
    "split_evenly_among": [f"P{i}" for i in range(11)],
}]}


@pytest.mark.parametrize(
    "content, message",
    [
        ("not json", "cannot read"),
        ("[]", 'with "receipts" and optionally "description"'),
        ('{"receipts": []}', "receipts must be a non-empty list"),
        (json.dumps(ELEVEN_PEOPLE), "11 people in the event; at most 10"),
        (json.dumps(changed_event(lambda e: e["receipts"][0].pop("tip_cents"))), "must have exactly"),
    ],
    ids=["not_json", "not_an_object", "no_receipts", "too_many_people", "missing_field"],
)
def test_invalid_event_file_is_rejected_and_creates_no_run(
    service, event_file, run_db, content, message
):
    event_file.write_text(content)

    result = run_runner(run_db, event_file, service.url)

    assert result.returncode == 2, result.stdout
    assert "invalid event file" in result.stdout
    assert message in result.stdout
    assert not run_db.exists()
    assert service.count_payment_requests() == 0


def test_event_needing_no_payments_sends_nothing_and_creates_no_run(service, event_file, run_db):
    # Alex paid for Alex's own lunch: nobody owes anybody.
    event_file.write_text(json.dumps({"receipts": [
        {"id": "lunch", "payer": "Alex", "total_cents": 1500, "split_evenly_among": ["Alex"]},
    ]}))

    result = run_runner(run_db, event_file, service.url)

    assert result.returncode == 0, result.stdout
    assert "nothing to send: everyone is already settled" in result.stdout
    assert steps(run_db) == []  # zero steps: no run was created
    assert service.count_payment_requests() == 0


def test_run_db_refuses_a_started_step_without_a_token(event_file, run_db):
    assert run_runner(run_db, event_file, down_url()).returncode == 3

    conn = sqlite3.connect(run_db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE steps SET status = 'IN_PROGRESS' WHERE position = 2")
    finally:
        conn.close()
