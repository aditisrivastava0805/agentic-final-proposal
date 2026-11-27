import json
import sqlite3
import urllib.error
import urllib.request

import pytest

BOB_OWES_ALICE = {"payer": "Bob", "payee": "Alice", "amount_cents": 1250}


def post(service, key, body, path="/payment-requests"):
    """POST to the service. Returns (status, raw response text).

    `body` may be a dict (sent as JSON) or bytes (sent as-is).
    """
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Idempotency-Key"] = key
    request = urllib.request.Request(service.url + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        # urllib raises on 4xx/5xx; we want those as normal results.
        return error.code, error.read().decode()


def count_payment_requests(service):
    conn = sqlite3.connect(service.db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM payment_requests").fetchone()[0]
    finally:
        conn.close()


def test_different_keys_give_two_payment_requests(service):
    status_1, body_1 = post(service, "key-1", BOB_OWES_ALICE)
    status_2, body_2 = post(service, "key-2", BOB_OWES_ALICE)

    assert status_1 == status_2 == 200
    assert json.loads(body_1)["request_id"] != json.loads(body_2)["request_id"]
    assert count_payment_requests(service) == 2


def test_response_echoes_the_request(service):
    status, body = post(service, "key-1", BOB_OWES_ALICE)

    assert status == 200
    response = json.loads(body)
    assert isinstance(response["request_id"], int)
    del response["request_id"]
    assert response == BOB_OWES_ALICE


def test_same_key_gives_one_payment_request_and_identical_responses(service):
    first = post(service, "key-1", BOB_OWES_ALICE)
    second = post(service, "key-1", BOB_OWES_ALICE)

    assert first[0] == 200
    assert second == first
    assert count_payment_requests(service) == 1


def test_same_key_across_kill_and_restart_gives_one_payment_request(service):
    first = post(service, "key-1", BOB_OWES_ALICE)
    assert count_payment_requests(service) == 1

    service.kill()
    service.start()

    second = post(service, "key-1", BOB_OWES_ALICE)
    assert second == first
    assert count_payment_requests(service) == 1


@pytest.mark.parametrize(
    "different_body",
    [
        {"payer": "Bob", "payee": "Alice", "amount_cents": 5000},
        # Same names and amount, opposite direction: a different request.
        {"payer": "Alice", "payee": "Bob", "amount_cents": 1250},
    ],
    ids=["different_amount", "payer_payee_swapped"],
)
def test_same_key_different_body_is_rejected(service, different_body):
    original = post(service, "key-1", BOB_OWES_ALICE)

    status, _ = post(service, "key-1", different_body)
    assert status == 422
    assert count_payment_requests(service) == 1

    # The rejection did not disturb the saved record.
    assert post(service, "key-1", BOB_OWES_ALICE) == original
    assert count_payment_requests(service) == 1


def test_whitespace_difference_is_the_same_request(service):
    first = post(service, "key-1", b'{"payer":"Bob","payee":"Alice","amount_cents":1250}')
    second = post(
        service, "key-1", b'{ "payer" : "Bob",\n  "payee" : "Alice",\n  "amount_cents" : 1250 }\n'
    )

    assert first[0] == 200
    assert second == first
    assert count_payment_requests(service) == 1


def test_key_order_difference_is_the_same_request(service):
    first = post(service, "key-1", b'{"payer":"Bob","payee":"Alice","amount_cents":1250}')
    second = post(service, "key-1", b'{"amount_cents":1250,"payee":"Alice","payer":"Bob"}')

    assert first[0] == 200
    assert second == first
    assert count_payment_requests(service) == 1


def test_missing_key_is_rejected(service):
    status, _ = post(service, None, BOB_OWES_ALICE)

    assert status == 400
    assert count_payment_requests(service) == 0


@pytest.mark.parametrize(
    "bad_body",
    [
        b"not json",
        b"{}",
        b'{"amount": 100}',
        b'{"payer": "Bob", "amount_cents": 1250}',
        b'{"payer": "Bob", "payee": "Alice", "amount_cents": 1250, "note": "x"}',
        b'{"payer": "", "payee": "Alice", "amount_cents": 1250}',
        b'{"payer": "Bob", "payee": "Bob", "amount_cents": 1250}',
        b'{"payer": "Bob", "payee": "Alice", "amount_cents": 0}',
        b'{"payer": "Bob", "payee": "Alice", "amount_cents": -5}',
        b'{"payer": "Bob", "payee": "Alice", "amount_cents": "1250"}',
        b'{"payer": "Bob", "payee": "Alice", "amount_cents": true}',
        b'{"payer": "Bob", "payee": "Alice", "amount_cents": 12.5}',
    ],
    ids=[
        "not_json",
        "empty_object",
        "old_charge_body",
        "missing_payee",
        "extra_field",
        "empty_payer",
        "payer_is_payee",
        "zero_amount",
        "negative_amount",
        "string_amount",
        "bool_amount",
        "float_amount",
    ],
)
def test_invalid_body_is_rejected_and_does_not_consume_the_key(service, bad_body):
    status, _ = post(service, "key-1", bad_body)
    assert status == 400
    assert count_payment_requests(service) == 0

    status, _ = post(service, "key-1", BOB_OWES_ALICE)
    assert status == 200
    assert count_payment_requests(service) == 1


def test_key_table_rejects_duplicate_keys(service):
    """The database itself refuses a second row for a key, whatever the code does."""
    conn = sqlite3.connect(service.db_path)
    insert = (
        "INSERT INTO idempotency_keys (key, request_body, response_status, response_body)"
        " VALUES ('key-1', '{}', 200, '{}')"
    )
    try:
        conn.execute(insert)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert)
    finally:
        conn.close()


def test_replay_is_logged(service):
    post(service, "key-1", BOB_OWES_ALICE)
    assert "REPLAY" not in service.log()

    post(service, "key-1", BOB_OWES_ALICE)
    assert "REPLAY key=key-1" in service.log()


def test_old_charge_path_is_404(service):
    status, _ = post(service, "key-1", BOB_OWES_ALICE, path="/charge")

    assert status == 404
    assert count_payment_requests(service) == 0


def test_no_dedup_records_every_request(no_dedup_service):
    """Negative control flag: the same key twice gives two payment requests."""
    first = post(no_dedup_service, "key-1", BOB_OWES_ALICE)
    second = post(no_dedup_service, "key-1", BOB_OWES_ALICE)

    assert first[0] == second[0] == 200
    assert json.loads(first[1])["request_id"] != json.loads(second[1])["request_id"]
    assert count_payment_requests(no_dedup_service) == 2
    assert "REPLAY" not in no_dedup_service.log()
    assert "dedup DISABLED" in no_dedup_service.log()

    conn = sqlite3.connect(no_dedup_service.db_path)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"payment_requests", "idempotency_keys"} <= tables  # schema unchanged
        assert conn.execute("SELECT COUNT(*) FROM idempotency_keys").fetchone()[0] == 0
    finally:
        conn.close()
