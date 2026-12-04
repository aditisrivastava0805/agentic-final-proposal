"""Mock HTTP service with durable idempotency.

One endpoint: POST /payment-requests with an Idempotency-Key header and a JSON
body {"payer": <name>, "payee": <name>, "amount_cents": <positive integer>}.
The payer is the person who owes; the payee is the person being paid back.

GET /inbox is a read-only HTML page: one section per payee listing the
payment requests they received. It refreshes itself every 2 seconds.

Run with: python service.py --db PATH --port N [--no-dedup] [--delay-ms N]

--no-dedup is the negative control: it skips the idempotency_keys table
entirely (no lookup, no insert), so every request becomes a new payment
request. Tests use it to prove the crash-recovery test can fail.

--delay-ms N is for live demos only (decision 90), off by default: after a
payment request is committed, wait N ms before answering. A runner killed by
hand during that wait dies in window C (effect saved, completion not), the
same window CRASH_AT=after_effect hits on purpose. It changes nothing else:
not the dedup check, the schema, or a byte of any response.
"""

import argparse
import html
import json
import select
import socket
import sqlite3
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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


# How long a connection waits for another thread's write lock before giving
# up with "database is locked". Writes here take milliseconds.
BUSY_TIMEOUT_SECONDS = 5


def connect(db_path):
    """Open a new connection. Every request opens its own and closes it.

    The server is threaded (one thread per connection), and a sqlite3
    connection must not be shared across threads, so nothing is reused.
    isolation_level=None: we write BEGIN/COMMIT ourselves, so the
    transaction boundaries are visible in the code.
    """
    return sqlite3.connect(db_path, isolation_level=None, timeout=BUSY_TIMEOUT_SECONDS)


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


INBOX_STYLE = """
body { font-family: system-ui, sans-serif; margin: 1.5rem; color: #222; }
.status { font-size: 1.1rem; margin-bottom: 1rem; }
.on { color: #176b2c; font-weight: bold; }
.off { color: #b00020; font-weight: bold; }
section { margin-bottom: 1.5rem; }
table { border-collapse: collapse; }
th, td { border: 1px solid #ccc; padding: 0.3rem 0.7rem; text-align: left; }
td.amount { text-align: right; font-variant-numeric: tabular-nums; }
code { font-size: 0.95em; }
tr.duplicate { background: #fde2e2; }
td.dup { color: #b00020; font-weight: bold; }
"""


def render_inbox(db_path, dedup):
    """The inbox page as HTML text. Reads payment_requests only; changes nothing."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT id, idempotency_key, payer, payee, amount_cents"
            " FROM payment_requests ORDER BY id"
        ).fetchall()
    finally:
        conn.close()

    # Same rule as demo.sh: a request whose idempotency key appears more than
    # once is a duplicate, the same request applied twice. That only happens
    # with --no-dedup; with dedup on a key is stored once. Comparing keys, not
    # payer->payee pairs, means a later settle-up that asks the same person
    # again (a new key) isn't marked.
    key_counts = Counter(key for _, key, _, _, _ in rows)
    by_payee = {}
    for row in rows:
        by_payee.setdefault(row[3], []).append(row)

    esc = html.escape
    if dedup:
        status = '<span class="on">Dedup: ON</span>'
    else:
        status = '<span class="off">Dedup: OFF (--no-dedup)</span>'
    noun = "request" if len(rows) == 1 else "requests"
    parts = [
        "<!doctype html>",
        '<html lang="en"><head>',
        '<meta charset="utf-8">',
        '<meta http-equiv="refresh" content="2">',
        "<title>Inbox</title>",
        f"<style>{INBOX_STYLE}</style>",
        "</head><body>",
        "<h1>Inbox</h1>",
        f'<p class="status">{status} &middot; {len(rows)} payment {noun}</p>',
    ]
    if not rows:
        parts.append("<p>No payment requests yet.</p>")
    for payee in sorted(by_payee):
        received = by_payee[payee]
        noun = "request" if len(received) == 1 else "requests"
        parts.append(f'<section class="payee" data-payee="{esc(payee)}">')
        parts.append(f"<h2>{esc(payee)} received {len(received)} {noun}</h2>")
        parts.append(
            "<table><tr><th>request_id</th><th>from</th><th>amount</th>"
            "<th>key</th><th></th></tr>"
        )
        for request_id, key, payer, _, amount_cents in received:
            dup = key_counts[key] > 1
            row_class = "request duplicate" if dup else "request"
            mark = "DUPLICATE" if dup else ""
            amount = f"${amount_cents // 100}.{amount_cents % 100:02d}"
            parts.append(
                f'<tr class="{row_class}"><td>{request_id}</td><td>{esc(payer)}</td>'
                f'<td class="amount">{amount}</td><td><code>{esc(key[:8])}</code></td>'
                f'<td class="dup">{mark}</td></tr>'
            )
        parts.append("</table></section>")
    parts.append("</body></html>")
    return "\n".join(parts)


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
        if self.server.delay_ms and status == 200:
            return self.reply_late(status, response_body)
        self.reply(status, response_body)

    def reply_late(self, status, response_body):
        """--delay-ms (decision 90): the request is committed; wait, then answer.
        If the runner was killed meanwhile, say so in one line rather than a
        traceback (decision 91): this is window C, seen from the service."""
        time.sleep(self.server.delay_ms / 1000)
        if not self.client_gone():
            try:
                return self.reply(status, response_body)
            except (BrokenPipeError, ConnectionResetError):
                pass
        self.close_connection = True
        print("client gone before the response (request was recorded)", flush=True)

    def client_gone(self):
        """True if the client closed its end. The request has been read in full,
        so the socket turns readable now only at end-of-stream; writing to a
        closed peer often doesn't fail, so this is checked first."""
        readable, _, _ = select.select([self.connection], [], [], 0)
        if not readable:
            return False
        try:
            return self.connection.recv(1, socket.MSG_PEEK) == b""
        except OSError:
            return True

    def do_GET(self):
        # Exact match: "/inbox/" or "/inbox?x=1" are 404 like any other path.
        if self.path != "/inbox":
            return self.not_found()
        page = render_inbox(self.server.db_path, self.server.dedup)
        self.reply(200, page, content_type="text/html; charset=utf-8")

    def not_found(self):
        self.reply(404, json.dumps({"error": "not found"}))

    do_PUT = do_PATCH = do_DELETE = not_found

    def reply(self, status, body, content_type="application/json"):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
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
    parser.add_argument(
        "--delay-ms",
        type=int,
        default=0,
        help="demo only: wait this long after committing a request before answering",
    )
    args = parser.parse_args()
    if args.delay_ms < 0:
        parser.error("--delay-ms must be 0 or more")

    init_db(args.db)
    # Threaded: one thread per connection, so a browser holding an idle
    # connection to the inbox cannot make the runner's POST wait. Safe for
    # idempotency because create_payment_request() uses BEGIN IMMEDIATE, so
    # SQLite lets one writer at a time check and insert a key.
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.daemon_threads = True
    server.db_path = args.db
    server.dedup = not args.no_dedup
    server.delay_ms = args.delay_ms
    print(f"service listening on 127.0.0.1:{args.port} db={args.db}", flush=True)
    if args.no_dedup:
        print("WARNING: dedup DISABLED (--no-dedup): repeated keys create new requests", flush=True)
    if args.delay_ms:
        print(f"DEMO: responses delayed by {args.delay_ms} ms after commit", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
