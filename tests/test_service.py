import json
import sqlite3
import urllib.error
import urllib.request

import pytest


def post(service, key, body, path="/charge"):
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


def count_charges(service):
    conn = sqlite3.connect(service.db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM charges").fetchone()[0]
    finally:
        conn.close()


def test_different_keys_give_two_charges(service):
    status_1, body_1 = post(service, "key-1", {"amount": 100})
    status_2, body_2 = post(service, "key-2", {"amount": 100})

    assert status_1 == status_2 == 200
    assert json.loads(body_1)["charge_id"] != json.loads(body_2)["charge_id"]
    assert count_charges(service) == 2


def test_same_key_gives_one_charge_and_identical_responses(service):
    first = post(service, "key-1", {"amount": 100})
    second = post(service, "key-1", {"amount": 100})

    assert first[0] == 200
    assert second == first
    assert count_charges(service) == 1


def test_same_key_across_kill_and_restart_gives_one_charge(service):
    first = post(service, "key-1", {"amount": 100})
    assert count_charges(service) == 1

    service.kill()
    service.start()

    second = post(service, "key-1", {"amount": 100})
    assert second == first
    assert count_charges(service) == 1


def test_same_key_different_body_is_rejected(service):
    original = post(service, "key-1", {"amount": 100})

    status, _ = post(service, "key-1", {"amount": 500})
    assert status == 422
    assert count_charges(service) == 1

    # The rejection did not disturb the saved record.
    assert post(service, "key-1", {"amount": 100}) == original
    assert count_charges(service) == 1


def test_whitespace_difference_is_the_same_request(service):
    first = post(service, "key-1", b'{"amount":100}')
    second = post(service, "key-1", b'{ "amount" : 100 }\n')

    assert first[0] == 200
    assert second == first
    assert count_charges(service) == 1


def test_missing_key_is_rejected(service):
    status, _ = post(service, None, {"amount": 100})

    assert status == 400
    assert count_charges(service) == 0


@pytest.mark.parametrize(
    "bad_body",
    [b"not json", b'{"amount": -5}', b'{"amount": "100"}', b'{"amount": true}', b"{}"],
)
def test_invalid_body_is_rejected_and_does_not_consume_the_key(service, bad_body):
    status, _ = post(service, "key-1", bad_body)
    assert status == 400
    assert count_charges(service) == 0

    status, _ = post(service, "key-1", {"amount": 100})
    assert status == 200
    assert count_charges(service) == 1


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
    post(service, "key-1", {"amount": 100})
    assert "REPLAY" not in service.log()

    post(service, "key-1", {"amount": 100})
    assert "REPLAY key=key-1" in service.log()


def test_unknown_path_is_404(service):
    status, _ = post(service, "key-1", {"amount": 100}, path="/refund")

    assert status == 404
    assert count_charges(service) == 0
