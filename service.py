"""Mock HTTP service with durable idempotency.

One endpoint: POST /payment-requests with an Idempotency-Key header and a JSON
body {"payer": <name>, "payee": <name>, "amount_cents": <positive integer>}.
The payer is the person who owes; the payee is the person being paid back.

Run with: python service.py --db PATH --port N [--no-dedup]

--no-dedup is the negative control: it skips the idempotency_keys table
entirely (no lookup, no insert), so every request becomes a new payment
request. Tests use it to prove the crash-recovery test can fail.
"""

import argparse
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer

SCHEMA = """
CREATE TABLE IF NOT EXISTS payment_requests (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key TEXT NOT NULL,
    payer           TEXT NOT NULL,
    payee           TEXT NOT NULL,
    amount_cents    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key             TEXT PRIMARY KEY,
    request_body    TEXT NOT NULL,
    response_status INTEGER NOT NULL,
    response_body   TEXT NOT NULL
);
"""


def connect(db_path):
    # isolation_level=None: we write BEGIN/COMMIT ourselves, so the
    # transaction boundaries are visible in the code.
    return sqlite3.connect(db_path, isolation_level=None)


def init_db(db_path):
    conn = connect(db_path)
    conn.executescript(SCHEMA)
    conn.close()


def canonical(body):
    """One fixed text form per JSON value, so formatting differences don't matter."""
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


def create_payment_request(db_path, key, body, dedup=True):
    """Record a payment request at most once per key (any number of times if not dedup).

    Returns (status, response_body, replayed).
    """
    request_body = canonical(body)
    conn = connect(db_path)
    try:
        # The lookup and both inserts share one transaction: the payment
        # request and its key are saved together or not at all.
        conn.execute("BEGIN IMMEDIATE")
        saved = None if not dedup else conn.execute(
            "SELECT request_body, response_status, response_body"
            " FROM idempotency_keys WHERE key = ?",
            (key,),
        ).fetchone()

        if saved is not None:
            conn.execute("ROLLBACK")
            saved_request, saved_status, saved_response = saved
            if saved_request != request_body:
                error = {"error": "Idempotency-Key was already used with a different body"}
                return 422, json.dumps(error), False
            return saved_status, saved_response, True

        cursor = conn.execute(
            "INSERT INTO payment_requests (idempotency_key, payer, payee, amount_cents)"
            " VALUES (?, ?, ?, ?)",
            (key, body["payer"], body["payee"], body["amount_cents"]),
        )
        status = 200
        response_body = json.dumps(
            {
                "request_id": cursor.lastrowid,
                "payer": body["payer"],
                "payee": body["payee"],
                "amount_cents": body["amount_cents"],
            }
        )
        if dedup:
            conn.execute(
                "INSERT INTO idempotency_keys"
                " (key, request_body, response_status, response_body)"
                " VALUES (?, ?, ?, ?)",
                (key, request_body, status, response_body),
            )
        conn.execute("COMMIT")
        return status, response_body, False
    finally:
        # Closing with a transaction still open rolls it back.
        conn.close()


def valid_body(body):
    if not isinstance(body, dict) or set(body) != {"payer", "payee", "amount_cents"}:
        return False
    payer, payee, amount = body["payer"], body["payee"], body["amount_cents"]
    if not (isinstance(payer, str) and payer and isinstance(payee, str) and payee):
        return False
    if payer == payee:
        return False
    # bool is a subclass of int in Python, so exclude it explicitly.
    return isinstance(amount, int) and not isinstance(amount, bool) and amount > 0


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/payment-requests":
            return self.reply(404, json.dumps({"error": "not found"}))

        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)

        key = self.headers.get("Idempotency-Key")
        if not key:
            return self.reply(400, json.dumps({"error": "missing Idempotency-Key header"}))

        try:
            body = json.loads(raw)
        except ValueError:
            return self.reply(400, json.dumps({"error": "body is not valid JSON"}))
        if not valid_body(body):
            error = {
                "error": 'body must be {"payer": <name>, "payee": <other name>,'
                ' "amount_cents": <positive integer>}'
            }
            return self.reply(400, json.dumps(error))

        status, response_body, replayed = create_payment_request(
            self.server.db_path, key, body, self.server.dedup
        )
        if replayed:
            print(
                f"REPLAY key={key}: returning saved response, no new payment request",
                flush=True,
            )
        # create_payment_request() has already committed, so we never report an effect
        # that could still be lost.
        self.reply(status, response_body)

    def not_found(self):
        self.reply(404, json.dumps({"error": "not found"}))

    do_GET = do_PUT = do_PATCH = do_DELETE = not_found

    def reply(self, status, body):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    parser = argparse.ArgumentParser(description="Mock payment request service")
    parser.add_argument("--db", required=True, help="path to the service's SQLite file")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument(
        "--no-dedup",
        action="store_true",
        help="negative control: ignore Idempotency-Key, record every request",
    )
    args = parser.parse_args()

    init_db(args.db)
    server = HTTPServer(("127.0.0.1", args.port), Handler)
    server.db_path = args.db
    server.dedup = not args.no_dedup
    print(f"service listening on 127.0.0.1:{args.port} db={args.db}", flush=True)
    if args.no_dedup:
        print("WARNING: dedup DISABLED (--no-dedup): repeated keys create new requests", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
