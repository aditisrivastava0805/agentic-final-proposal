"""The read-only inbox page served at GET /inbox."""

import json
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from itertools import groupby

import pytest

BOB_OWES_ALICE = {"payer": "Bob", "payee": "Alice", "amount_cents": 1250}


def post(service, key, body):
    request = urllib.request.Request(
        service.url + "/payment-requests",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Idempotency-Key": key},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status, response.read().decode()


def get(service, path="/inbox"):
    """GET a path. Returns (status, Content-Type, body text)."""
    try:
        with urllib.request.urlopen(service.url + path, timeout=5) as response:
            return response.status, response.headers["Content-Type"], response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.headers["Content-Type"], error.read().decode()


class InboxParser(HTMLParser):
    """Reads the page back into data: sections by payee, rows as tuples, status line."""

    def __init__(self):
        super().__init__()
        self.sections = {}  # payee -> [(request_id, payer, amount, key8, is_dup)]
        self.status = ""
        self.payee = None
        self.cells = None
        self.in_status = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section":
            self.payee = attrs["data-payee"]
            self.sections[self.payee] = []
        elif tag == "tr" and "request" in attrs.get("class", "").split():
            self.cells = []
        elif tag == "td" and self.cells is not None:
            self.cells.append("")
        elif tag == "p" and attrs.get("class") == "status":
            self.in_status = True

    def handle_endtag(self, tag):
        if tag == "tr" and self.cells is not None:
            request_id, payer, amount, key8, mark = self.cells
            self.sections[self.payee].append(
                (int(request_id), payer, amount, key8, mark == "DUPLICATE")
            )
            self.cells = None
        elif tag == "p":
            self.in_status = False

    def handle_data(self, data):
        if self.cells:
            self.cells[-1] += data
        if self.in_status:
            self.status += data


def parse_inbox(page):
    parser = InboxParser()
    parser.feed(page)
    return parser


def db_rows_by_payee(service):
    """What the page should show, built straight from payment_requests."""
    conn = sqlite3.connect(service.db_path)
    try:
        rows = conn.execute(
            "SELECT payee, id, payer, amount_cents, idempotency_key"
            " FROM payment_requests ORDER BY payee, id"
        ).fetchall()
    finally:
        conn.close()
    return {
        payee: [
            (rid, payer, f"${cents // 100}.{cents % 100:02d}", key[:8])
            for _, rid, payer, cents, key in group
        ]
        for payee, group in groupby(rows, key=lambda row: row[0])
    }


def test_page_lists_exactly_the_payment_requests_grouped_by_payee(service):
    post(service, "key-aaaaaaaa-1", {"payer": "Bob", "payee": "Alice", "amount_cents": 1250})
    post(service, "key-bbbbbbbb-2", {"payer": "Cara", "payee": "Dan", "amount_cents": 5})
    post(service, "key-cccccccc-3", {"payer": "Dan", "payee": "Alice", "amount_cents": 100000})
    post(service, "key-dddddddd-4", {"payer": "Alice", "payee": "Bob", "amount_cents": 99})

    status, content_type, page = get(service)

    assert status == 200
    assert content_type.startswith("text/html")
    inbox = parse_inbox(page)
    assert list(inbox.sections) == ["Alice", "Bob", "Dan"]  # sorted by name
    shown = {
        payee: [row[:4] for row in rows] for payee, rows in inbox.sections.items()
    }
    assert shown == db_rows_by_payee(service)
    assert shown["Alice"] == [
        (1, "Bob", "$12.50", "key-aaaa"),
        (3, "Dan", "$1000.00", "key-cccc"),
    ]
    assert shown["Dan"] == [(2, "Cara", "$0.05", "key-bbbb")]
    assert not any(row[4] for rows in inbox.sections.values() for row in rows)


def test_duplicates_are_marked_under_no_dedup(no_dedup_service):
    post(no_dedup_service, "key-1", BOB_OWES_ALICE)
    post(no_dedup_service, "key-1", BOB_OWES_ALICE)  # the retry: a second effect
    post(no_dedup_service, "key-2", {"payer": "Cara", "payee": "Alice", "amount_cents": 700})

    inbox = parse_inbox(get(no_dedup_service)[2])

    assert inbox.sections["Alice"] == [
        (1, "Bob", "$12.50", "key-1", True),
        (2, "Bob", "$12.50", "key-1", True),
        (3, "Cara", "$7.00", "key-2", False),
    ]


def test_same_pair_with_a_new_key_is_not_a_duplicate(service):
    """Decision 42: a duplicate is one key applied twice. Asking Bob again
    later (a new settle-up, a new key) is a new request, not a duplicate."""
    post(service, "key-1", BOB_OWES_ALICE)
    post(service, "key-2", BOB_OWES_ALICE)

    inbox = parse_inbox(get(service)[2])

    assert inbox.sections == {"Alice": [(1, "Bob", "$12.50", "key-1", False),
                                        (2, "Bob", "$12.50", "key-2", False)]}


def test_replay_with_dedup_shows_one_row_and_no_duplicate(service):
    post(service, "key-1", BOB_OWES_ALICE)
    post(service, "key-1", BOB_OWES_ALICE)

    inbox = parse_inbox(get(service)[2])

    assert inbox.sections == {"Alice": [(1, "Bob", "$12.50", "key-1", False)]}


# One service per test: both fixtures would share tmp_path and so one DB file.
def test_dedup_on_is_shown(service):
    post(service, "key-1", BOB_OWES_ALICE)
    status = parse_inbox(get(service)[2]).status

    assert "Dedup: ON" in status and "1 payment request" in status


def test_dedup_off_is_shown(no_dedup_service):
    status = parse_inbox(get(no_dedup_service)[2]).status

    assert "Dedup: OFF" in status and "0 payment requests" in status


def test_page_refreshes_itself_and_has_no_controls(service):
    post(service, "key-1", BOB_OWES_ALICE)
    page = get(service)[2].lower()

    assert '<meta http-equiv="refresh" content="2">' in page
    for forbidden in ("<script", "<form", "<button", "<input", "<a "):
        assert forbidden not in page


def test_empty_inbox(service):
    status, _, page = get(service)

    assert status == 200
    assert "No payment requests yet." in page
    assert parse_inbox(page).sections == {}


def test_names_are_escaped(service):
    post(service, "key-<i>", {"payer": "<b>Eve</b>", "payee": "Al & Co", "amount_cents": 1})
    page = get(service)[2]

    assert "<b>" not in page and "<i>" not in page
    assert "&lt;b&gt;Eve&lt;/b&gt;" in page
    inbox = parse_inbox(page)
    assert inbox.sections == {"Al & Co": [(1, "<b>Eve</b>", "$0.01", "key-<i>", False)]}


@pytest.mark.parametrize(
    "path", ["/", "/inbox/", "/inbox?x=1", "/Inbox", "/payment-requests", "/nope"]
)
def test_other_get_paths_are_404(service, path):
    assert get(service, path)[0] == 404


def test_post_to_inbox_is_404(service):
    request = urllib.request.Request(
        service.url + "/inbox",
        data=json.dumps(BOB_OWES_ALICE).encode(),
        headers={"Idempotency-Key": "key-1"},
    )
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=5)
    assert error.value.code == 404
    assert service.count_payment_requests() == 0


# The service is threaded (decision 44). These two tests show why that is
# needed and that it does not weaken deduplication.


def test_idle_connection_does_not_block_a_post(service):
    """A browser may open a connection and send nothing. A POST must not wait for it."""
    port = int(service.url.rsplit(":", 1)[1])
    idle = socket.create_connection(("127.0.0.1", port))
    try:
        started = time.monotonic()
        status, _ = post(service, "key-1", BOB_OWES_ALICE)
        elapsed = time.monotonic() - started
    finally:
        idle.close()

    assert status == 200
    assert elapsed < 2


def test_concurrent_posts_with_the_same_key_give_one_payment_request(service):
    results = []
    barrier = threading.Barrier(8)

    def send():
        barrier.wait()
        results.append(post(service, "same-key", BOB_OWES_ALICE))

    threads = [threading.Thread(target=send) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 8
    assert len(set(results)) == 1  # every caller got the same saved response
    assert service.count_payment_requests() == 1
