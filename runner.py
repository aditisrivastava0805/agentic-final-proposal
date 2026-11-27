"""Runner: sends a list of payment requests to the service, one step at a time.

One run database file is one run. On the first start the whole payment list is
copied into it as PENDING steps; from then on the database, not the payments
file, is the source of truth for what gets sent.

Each step goes PENDING -> IN_PROGRESS -> COMPLETED:
  1. In one transaction: set IN_PROGRESS and save a fresh random token.
  2. Send the request with that token.
  3. Save the response and set COMPLETED.
A step found IN_PROGRESS on startup is retried with its stored token.

Run with:
  python runner.py --db RUN_DB --payments FILE --service-url URL [--timeout 5]

Exit codes:
  0 all payments completed
  2 invalid payments file or arguments
  3 retryable failure (no answer, timeout, 5xx); the step stays IN_PROGRESS
  4 rejected by the service (4xx); the step stays IN_PROGRESS
  5 payments file differs from the stored run; nothing was sent
  6 service answered 200 but with a different result; the step stays IN_PROGRESS
  7 killed on purpose by the crash injector (see below)

Crash injection (for tests and the demo):
  CRASH_AT=<point>    one of before_intent, after_intent, after_effect, after_complete
  CRASH_ON_STEP=<K>   which payment to crash on (1-based, default 1)
The runner then dies with os._exit(7) at that point of payment K. os._exit skips
finally blocks and cleanup handlers, so it behaves like a real kill.
"""

import argparse
import json
import os
import sqlite3
import sys
import urllib.error
import urllib.request
import uuid

EXIT_DONE = 0
EXIT_INVALID = 2
EXIT_RETRYABLE = 3
EXIT_REJECTED = 4
EXIT_CHANGED = 5
EXIT_MISMATCH = 6
EXIT_CRASH = 7

# Crash points, one per crash window (see CLAUDE.md):
#   before_intent   A: step still PENDING, no token saved
#   after_intent    B: IN_PROGRESS with a token, request not sent yet
#   after_effect    C: the service answered, COMPLETED not saved yet
#   after_complete  D: COMPLETED saved
CRASH_POINTS = ("before_intent", "after_intent", "after_effect", "after_complete")

SCHEMA = """
CREATE TABLE IF NOT EXISTS steps (
    position        INTEGER PRIMARY KEY,
    payer           TEXT NOT NULL,
    payee           TEXT NOT NULL,
    amount_cents    INTEGER NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED')),
    token           TEXT,
    response_status INTEGER,
    response_body   TEXT,
    -- A started step always has a token; a PENDING one never does.
    CHECK ((status = 'PENDING') = (token IS NULL))
);
"""


class InvalidPayments(Exception):
    pass


class InvalidArguments(Exception):
    pass


def parse_crash(env):
    """Read CRASH_AT / CRASH_ON_STEP. Returns None or (point, step).

    Bad values are an error rather than ignored: a typo must not silently
    turn the crash off.
    """
    point = env.get("CRASH_AT")
    step_text = env.get("CRASH_ON_STEP")
    if not point:
        if step_text is not None:
            raise InvalidArguments("CRASH_ON_STEP is set but CRASH_AT is not")
        return None
    if point not in CRASH_POINTS:
        raise InvalidArguments(
            f"unknown CRASH_AT={point!r}; expected one of {', '.join(CRASH_POINTS)}"
        )
    if step_text is None:
        return point, 1
    if not step_text.isdigit() or int(step_text) < 1:
        raise InvalidArguments(f"CRASH_ON_STEP must be a positive integer, got {step_text!r}")
    return point, int(step_text)


def maybe_crash(crash, point, position):
    """Die here, like a real kill, if this is the armed crash point."""
    if crash != (point, position):
        return
    print(f"CRASH_AT={point} on payment {position}: exiting with code {EXIT_CRASH}")
    # os._exit skips Python's output buffers. Flush so the lines printed so far
    # are not lost; this writes text only and touches no database state.
    sys.stdout.flush()
    os._exit(EXIT_CRASH)


def load_payments(path):
    """Read and validate the payments file. Returns a list of (payer, payee, amount_cents)."""
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError) as error:
        raise InvalidPayments(f"cannot read {path}: {error}")
    if not isinstance(data, list) or not data:
        raise InvalidPayments("payments file must be a non-empty JSON list")
    payments = []
    for i, item in enumerate(data, start=1):
        if not isinstance(item, dict) or set(item) != {"payer", "payee", "amount_cents"}:
            raise InvalidPayments(
                f"payment {i}: must have exactly payer, payee, amount_cents"
            )
        payer, payee, amount = item["payer"], item["payee"], item["amount_cents"]
        if not (isinstance(payer, str) and payer and isinstance(payee, str) and payee):
            raise InvalidPayments(f"payment {i}: payer and payee must be non-empty strings")
        if payer == payee:
            raise InvalidPayments(f"payment {i}: payer and payee must differ")
        # bool is a subclass of int in Python, so exclude it explicitly.
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise InvalidPayments(f"payment {i}: amount_cents must be a positive integer")
        payments.append((payer, payee, amount))
    return payments


def connect(db_path):
    # isolation_level=None: we write BEGIN/COMMIT ourselves, so the
    # transaction boundaries are visible in the code.
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.executescript(SCHEMA)
    return conn


def load_steps(conn):
    return conn.execute(
        "SELECT position, payer, payee, amount_cents, status, token"
        " FROM steps ORDER BY position"
    ).fetchall()


def create_run(conn, payments):
    """Copy the whole payment list in as PENDING steps, all or nothing."""
    conn.execute("BEGIN IMMEDIATE")
    conn.executemany(
        "INSERT INTO steps (position, payer, payee, amount_cents, status)"
        " VALUES (?, ?, ?, ?, 'PENDING')",
        [(i, *p) for i, p in enumerate(payments, start=1)],
    )
    conn.execute("COMMIT")


def start_step(conn, position):
    """Save the intent: IN_PROGRESS and a new token, in one transaction, before sending."""
    token = str(uuid.uuid4())
    conn.execute("BEGIN IMMEDIATE")
    conn.execute(
        "UPDATE steps SET status = 'IN_PROGRESS', token = ? WHERE position = ?",
        (token, position),
    )
    conn.execute("COMMIT")
    return token


def complete_step(conn, position, status, body):
    conn.execute("BEGIN IMMEDIATE")
    conn.execute(
        "UPDATE steps SET status = 'COMPLETED', response_status = ?, response_body = ?"
        " WHERE position = ?",
        (status, body, position),
    )
    conn.execute("COMMIT")


def send(service_url, token, payload, timeout):
    """POST one payment request. Returns (status, body); status None means no answer."""
    request = urllib.request.Request(
        service_url.rstrip("/") + "/payment-requests",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Idempotency-Key": token},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        # urllib raises on 4xx/5xx; those are answers, not lost requests.
        return error.code, error.read().decode()
    except (urllib.error.URLError, OSError) as error:
        # Connection refused, reset, or timed out: we don't know if it arrived.
        return None, str(getattr(error, "reason", error))


def response_matches(body, payload):
    """A 200 counts only if it names a request_id and echoes exactly what we asked for."""
    try:
        response = json.loads(body)
    except ValueError:
        return False
    if not isinstance(response, dict) or "request_id" not in response:
        return False
    echoed = {k: response.get(k) for k in ("payer", "payee", "amount_cents")}
    # Compare as JSON text, so 1250.0 or true can't pass for 1250 or 1.
    return json.dumps(echoed, sort_keys=True) == json.dumps(payload, sort_keys=True)


def announce(steps):
    """Print the startup message for an existing run."""
    for position, _, _, _, status, _ in steps:
        if status == "IN_PROGRESS":
            print(f"resuming: payment {position} is IN_PROGRESS, retrying with stored token")
            return
        if status == "PENDING":
            print(f"resuming: continuing from payment {position} (PENDING)")
            return
    print(f"resuming: all {len(steps)} payments already COMPLETED, nothing to send")


def run(db_path, payments, service_url, timeout, crash=None):
    conn = connect(db_path)
    try:
        steps = load_steps(conn)
        if not steps:
            create_run(conn, payments)
            steps = load_steps(conn)
            print(f"new run: {len(steps)} payments")
        else:
            stored = [(payer, payee, amount) for _, payer, payee, amount, _, _ in steps]
            if stored != payments:
                print("refusing to start: payments file differs from the stored run")
                return EXIT_CHANGED
            announce(steps)

        total = len(steps)
        for position, payer, payee, amount, status, token in steps:
            if status == "COMPLETED":
                continue
            if status == "PENDING":
                maybe_crash(crash, "before_intent", position)
                token = start_step(conn, position)
            # IN_PROGRESS: keep the stored token. Never make a new one for a started step.
            maybe_crash(crash, "after_intent", position)

            # The payload comes from the stored row, never from the payments file.
            payload = {"payer": payer, "payee": payee, "amount_cents": amount}
            http_status, body = send(service_url, token, payload, timeout)
            # Window C: the service may have recorded the effect, we haven't.
            maybe_crash(crash, "after_effect", position)

            if http_status == 200:
                if not response_matches(body, payload):
                    print(f"payment {position}/{total}: service returned a different result")
                    print(f"  sent:     {json.dumps(payload)}")
                    print(f"  received: {body}")
                    print("  step stays IN_PROGRESS")
                    return EXIT_MISMATCH
                complete_step(conn, position, http_status, body)
                request_id = json.loads(body)["request_id"]
                print(
                    f"payment {position}/{total}: {payer} owes {payee} {amount} cents"
                    f" -> request_id {request_id}"
                )
                maybe_crash(crash, "after_complete", position)
            elif http_status is not None and 400 <= http_status < 500:
                print(f"payment {position}/{total}: rejected with {http_status}: {body}")
                return EXIT_REJECTED
            else:
                reason = "no answer" if http_status is None else f"status {http_status}"
                print(
                    f"payment {position}/{total}: {reason} ({body}); step stays"
                    " IN_PROGRESS, re-run to retry with the same token"
                )
                return EXIT_RETRYABLE

        print(f"done: {total} payments completed")
        return EXIT_DONE
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Send payment requests, resumably")
    parser.add_argument("--db", required=True, help="run database file (one file = one run)")
    parser.add_argument("--payments", required=True, help="JSON list of payments")
    parser.add_argument("--service-url", required=True, help="e.g. http://127.0.0.1:8000")
    parser.add_argument("--timeout", type=float, default=5.0, help="HTTP timeout in seconds")
    args = parser.parse_args()

    try:
        crash = parse_crash(os.environ)
    except InvalidArguments as error:
        print(f"invalid crash settings: {error}")
        return EXIT_INVALID
    if crash is not None:
        # Loud on purpose: a leftover env var during a demo must be obvious.
        print(f"crash injection armed: CRASH_AT={crash[0]} on payment {crash[1]}")

    try:
        payments = load_payments(args.payments)
    except InvalidPayments as error:
        print(f"invalid payments file: {error}")
        return EXIT_INVALID
    return run(args.db, payments, args.service_url, args.timeout, crash)


if __name__ == "__main__":
    sys.exit(main())
