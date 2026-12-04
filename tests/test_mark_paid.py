"""Mark as paid (S-A, decisions 106-112).

The app only sends payment requests; paying happens outside it. A delivered
request can be marked paid by its payer or its payee, and unmarked. Marking is
idempotent: the URL names the end state (PUT .../paid, DELETE .../paid), so a
repeat lands in the same state and adds no row.

The owner's fixture (tests/fixtures/groups/group_two_outings_paid.json) is the
source of truth: which 4 of the 6 payments are paid, who marked each, the hub's
counts and who is still open.

Each test settles up for real (runner.py and the mock service as subprocesses),
because "delivered" means the runner's step is COMPLETED.
"""

import json
import sqlite3

import pytest

import app as app_module
import store
from test_app import FIXTURES, people_ids
from test_balances import GROUP_FIXTURE, get_balances, home, post_group_fixture
from test_settle_up import approve, finish, make_app

PAID_FIXTURE = json.loads((FIXTURES / "groups" / "group_two_outings_paid.json").read_text())
EXPECTED_PAYMENTS = GROUP_FIXTURE["expected"]["payments"]
# Payment positions follow the fixture's payment order (decision 35).
POSITION = {(p["payer"], p["payee"]): n for n, p in enumerate(EXPECTED_PAYMENTS, start=1)}


def paid_url(settle_up_id, position):
    return f"/api/settle-ups/{settle_up_id}/payments/{position}/paid"


def as_(client, name):
    return {"X-Viewer-Id": str(people_ids(client)[name])}


def mark(client, sid, payer, payee, by):
    return client.put(paid_url(sid, POSITION[(payer, payee)]), headers=as_(client, by))


def marks(tmp_path):
    conn = sqlite3.connect(tmp_path / "data" / "app.db")
    try:
        return conn.execute("SELECT settle_up_id, position, marked_by, marked_at"
                            " FROM payment_marks ORDER BY settle_up_id, position").fetchall()
    finally:
        conn.close()


def hub_title(balances):
    """The hub's words, as frontend/src/settleup.js builds them, so the test
    checks the owner's hub_title against the API's counts."""
    if balances["paid_count"] == balances["requests_sent_count"]:
        return "All square"
    return (f"Waiting on payments · {balances['paid_count']} of"
            f" {balances['requests_sent_count']} paid")


@pytest.fixture
def settled(tmp_path, service):
    """group_two_outings, settled up and every request delivered."""
    flask_app, client = make_app(tmp_path, service)
    gid = post_group_fixture(client)
    view = finish(flask_app, client, approve(client, gid).get_json()["id"])
    assert view["state"] == "completed"
    return client, gid, view["id"]


# --- the owner's fixture ------------------------------------------------------------

def test_owners_fixture_four_of_six_paid_then_all_square(settled):
    client, gid, sid = settled
    expected = PAID_FIXTURE["expected"]
    for m in PAID_FIXTURE["marks"]:
        response = mark(client, sid, m["payer"], m["payee"], m["marked_by"])
        assert response.status_code == 200, response.get_json()

    for r in expected["refused"]:
        assert mark(client, sid, r["payer"], r["payee"], r["marked_by"]).status_code \
            == r["status"]

    b = get_balances(client, gid)
    assert b["requests_sent_count"] == expected["requests_sent_count"]
    assert b["paid_count"] == expected["paid_count"]
    assert hub_title(b) == expected["hub_title"]
    assert [{"payer": p["payer"]["name"], "payee": p["payee"]["name"],
             "amount_cents": p["amount_cents"]} for p in b["unpaid_payments"]] \
        == expected["still_open"]
    assert [s["paid_count"] for s in b["settle_ups"]] == [expected["paid_count"]]

    # Who marked each one is recorded.
    view = client.get(f"/api/settle-ups/{sid}").get_json()
    by = {(p["payer"]["name"], p["payee"]["name"]): p["paid"] and p["paid"]["by"]["name"]
          for p in view["payments"]}
    for m in PAID_FIXTURE["marks"]:
        assert by[(m["payer"], m["payee"])] == m["marked_by"]
    assert view["paid_count"] == expected["paid_count"]

    for p in expected["still_open"]:
        assert mark(client, sid, p["payer"], p["payee"], p["payer"]).status_code == 200
    b = get_balances(client, gid)
    after = expected["after_marking_the_rest"]
    assert b["paid_count"] == after["paid_count"]
    assert hub_title(b) == after["hub_title"]
    assert b["unpaid_payments"] == []


# --- mark, unmark, repeats ----------------------------------------------------------

def test_mark_then_unmark_records_who_and_when(tmp_path, settled):
    client, gid, sid = settled
    assert mark(client, sid, "Drew", "Alex", "Drew").status_code == 200
    [(row_sid, position, by, at)] = marks(tmp_path)
    assert (row_sid, position, by) == (sid, 3, people_ids(client)["Drew"])
    assert at
    view = client.get(f"/api/settle-ups/{sid}").get_json()
    assert view["payments"][2]["paid"] == {"by": {"id": by, "name": "Drew"}, "at": at}
    assert home(client, "Alex")["Sushi crew"]["paid_count"] == 1

    # Either side can undo (decision 108), not only whoever marked it.
    response = client.delete(paid_url(sid, 3), headers=as_(client, "Alex"))
    assert response.status_code == 200
    assert response.get_json()["payments"][2]["paid"] is None
    assert marks(tmp_path) == []
    assert home(client, "Alex")["Sushi crew"]["paid_count"] == 0


def test_repeated_mark_keeps_one_row_and_the_first_marker(tmp_path, settled):
    client, _gid, sid = settled
    assert mark(client, sid, "Drew", "Alex", "Drew").status_code == 200
    first = marks(tmp_path)
    # A double click, a retried request, or the other side marking it too.
    assert mark(client, sid, "Drew", "Alex", "Drew").status_code == 200
    assert mark(client, sid, "Drew", "Alex", "Alex").status_code == 200
    assert marks(tmp_path) == first


def test_repeated_unmark_is_harmless(tmp_path, settled):
    client, _gid, sid = settled
    for _ in range(2):
        assert client.delete(paid_url(sid, 3), headers=as_(client, "Drew")).status_code == 200
    assert marks(tmp_path) == []


# --- refusals: nothing written ------------------------------------------------------

def test_no_viewer_non_member_and_bystander_are_refused(tmp_path, settled):
    client, _gid, sid = settled
    url = paid_url(sid, 3)   # Drew -> Alex
    client.environ_base.pop("HTTP_X_VIEWER_ID")
    assert client.put(url).get_json()["error"] == "Pick who you are (Viewing as) first."
    assert client.put(url).status_code == 403
    bob = client.put(url, headers=as_(client, "Bob"))   # not in the Sushi crew
    assert bob.status_code == 403 and "not in this group" in bob.get_json()["error"]
    gray = client.put(url, headers=as_(client, "Gray"))  # a member, neither side
    assert gray.status_code == 403
    assert gray.get_json()["error"] == "Only Drew or Alex can mark this payment."
    assert client.delete(url, headers=as_(client, "Gray")).status_code == 403
    assert marks(tmp_path) == []


def test_unknown_settle_up_or_payment_is_404(settled):
    client, _gid, sid = settled
    assert client.put(paid_url(sid + 1, 1)).status_code == 404
    assert client.put(paid_url(sid, 7)).status_code == 404


def test_only_delivered_requests_can_be_marked(tmp_path, service):
    """Crash in window C on payment 2: payment 1 is delivered, 2 is
    unconfirmed (the runner stopped mid-request), 3-6 are pending."""
    flask_app, client = make_app(tmp_path, service, demo=True)
    gid = post_group_fixture(client)
    sid = approve(client, gid, crash_on_step=2).get_json()["id"]
    view = finish(flask_app, client, sid)
    assert [p["status"] for p in view["payments"][:3]] == ["delivered", "unconfirmed", "pending"]

    refused = mark(client, sid, "Casey", "Alex", "Casey")   # payment 2
    assert refused.status_code == 409
    assert refused.get_json()["error"] == "Only delivered requests can be marked paid."
    assert mark(client, sid, "Drew", "Alex", "Drew").status_code == 409   # payment 3
    assert marks(tmp_path) == []
    # Delivered inside an unfinished settle-up: it was delivered, so it can be marked.
    assert mark(client, sid, "Blair", "Alex", "Blair").status_code == 200
    # Not finished: the hub doesn't count it as sent yet.
    assert get_balances(client, gid)["requests_sent_count"] == 0


def test_sample_settle_ups_cannot_be_marked(tmp_path, service):
    db = tmp_path / "data" / "app.db"
    flask_app = app_module.create_app(db, service_url=service.url, demo=True)
    app_module.seed_demo_history(db)
    client = flask_app.test_client()
    view = client.get("/api/settle-ups/1").get_json()
    assert view["seeded"] and all(p["paid"] is None for p in view["payments"])
    payer = view["payments"][0]["payer"]["name"]
    response = client.put(paid_url(1, 1), headers=as_(client, payer))
    assert response.status_code == 409
    assert response.get_json()["error"] == "Sample settle-ups can't be marked paid."
    assert marks(tmp_path) == []
    # Samples are left out of the hub's counts (decision 109).
    gid = view["group"]["id"]
    b = client.get(f"/api/groups/{gid}/balances").get_json()
    assert (b["requests_sent_count"], b["paid_count"], b["unpaid_payments"]) == (0, 0, [])


# --- outing detail (decision 112) ---------------------------------------------------

def test_outing_detail_shows_who_has_paid(settled):
    client, gid, sid = settled
    ids = people_ids(client)
    outing_id = client.get(f"/api/groups/{gid}").get_json()["outings"][0]["id"]

    def settle_up():
        return client.get(f"/api/outings/{outing_id}").get_json()["settle_up"]

    assert settle_up()["paid_person_ids"] == [] and not settle_up()["all_paid"]
    mark(client, sid, "Blair", "Alex", "Blair")
    assert settle_up()["paid_person_ids"] == [ids["Blair"]]
    for p in EXPECTED_PAYMENTS:
        mark(client, sid, p["payer"], p["payee"], p["payer"])
    assert settle_up()["all_paid"] is True


# --- the schema ---------------------------------------------------------------------

def test_an_older_app_db_gains_the_table_on_start(tmp_path):
    path = tmp_path / "app.db"
    store.init_db(path)
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE payment_marks")   # as made before S-A
    conn.commit()
    conn.close()
    store.init_db(path)
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM payment_marks").fetchone()[0] == 0
        # STRICT: a text position is refused, not stored.
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO payment_marks VALUES (1, 'one', 1, 'now')")
    finally:
        conn.close()
