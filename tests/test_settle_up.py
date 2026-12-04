"""Settle-ups through the app (phase 2, W3).

Each test runs the real thing: Flask's test client for the app, the real mock
service as a subprocess (conftest's `service`), and the real runner.py as a
subprocess started by the app. A crash is a real process death (os._exit).

The owner's group fixture is the source of truth: settling it up must put
exactly its 6 payments in the service's database, once each, even across a
crash in window C and a Resume.
"""

import json
import sqlite3
import threading
from collections import Counter

import pytest

import app as app_module
import store
from test_app import group_id, people_ids, viewing_as
from test_balances import GROUP_FIXTURE, get_balances, home, post_group_fixture

EXPECTED = GROUP_FIXTURE["expected"]["payments"]
EXPECTED_ROWS = [(p["payer"], p["payee"], p["amount_cents"]) for p in EXPECTED]
DREW_TO_ALEX = 3   # payment 3: Drew -> Alex, $21.22


def make_app(tmp_path, service=None, demo=False):
    """The app with its data in tmp_path/data, sending to `service`."""
    flask_app = app_module.create_app(
        tmp_path / "data" / "app.db", service_url=service.url if service else None, demo=demo)
    return flask_app, viewing_as(flask_app.test_client())


@pytest.fixture
def app_and_client(tmp_path, service):
    return make_app(tmp_path, service)


@pytest.fixture
def demo_app(tmp_path, service):
    return make_app(tmp_path, service, demo=True)


def open_outing_ids(client, gid):
    return [o["id"] for o in client.get(f"/api/groups/{gid}").get_json()["outings"]
            if o["status"] == "open"]


def approve(client, gid, key="key-1", outing_ids=None, **extra):
    """Press Approve. outing_ids defaults to the open outings right now, like
    the Approve screen when it opens; a repeat must pass the same list, as the
    browser resends the same body."""
    if outing_ids is None:
        outing_ids = open_outing_ids(client, gid)
    body = {"client_key": key, "outing_ids": outing_ids, **extra}
    return client.post(f"/api/groups/{gid}/settle-ups", json=body)


def finish(flask_app, client, settle_up_id):
    """Wait for this app's runners to exit, then read the status."""
    flask_app.runners.wait_all()
    return client.get(f"/api/settle-ups/{settle_up_id}").get_json()


def service_rows(service):
    return [(payer, payee, amount) for _key, payer, payee, amount in service.rows()]


def run_db_path(tmp_path, settle_up_id):
    return tmp_path / "data" / "runs" / f"settle-up-{settle_up_id}.db"


def run_steps(tmp_path, settle_up_id):
    conn = sqlite3.connect(run_db_path(tmp_path, settle_up_id))
    try:
        return conn.execute("SELECT position, status, token FROM steps ORDER BY position").fetchall()
    finally:
        conn.close()


def settle_up_count(tmp_path):
    conn = sqlite3.connect(tmp_path / "data" / "app.db")
    try:
        return conn.execute("SELECT COUNT(*) FROM settle_ups").fetchone()[0]
    finally:
        conn.close()


# --- the fixture, end to end ------------------------------------------------------

def test_settle_up_sends_exactly_the_fixtures_payments(tmp_path, app_and_client, service):
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    response = approve(client, gid)
    assert response.status_code == 201
    view = finish(flask_app, client, response.get_json()["id"])

    assert view["state"] == "completed" and view["completed_at"]
    assert service_rows(service) == EXPECTED_ROWS
    assert [s[1] for s in run_steps(tmp_path, view["id"])] == ["COMPLETED"] * 6
    assert [(p["payer"]["name"], p["payee"]["name"], p["amount_cents"]) for p in view["payments"]] \
        == EXPECTED_ROWS
    assert {p["status"] for p in view["payments"]} == {"delivered"}
    assert all(p["request_id"] for p in view["payments"])
    assert view["inbox_url"] == service.url + "/inbox"
    assert "log" not in view   # demo only


def test_after_settling_home_counts_requests_and_outings_name_who_was_asked(app_and_client):
    """Decisions 87 and 88: after a settle-up, Home knows requests went out (so it
    can say "Everyone's been asked", not "All square"), and an outing names the
    people who were sent a request. The settle-up nets both outings, so Alex,
    who had tacos but is owed overall, was not asked."""
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    assert home(client, "Alex")["Sushi crew"]["requests_sent_count"] == 0
    outing_ids = open_outing_ids(client, gid)
    sid = approve(client, gid).get_json()["id"]

    finish(flask_app, client, sid)
    assert home(client, "Alex")["Sushi crew"]["requests_sent_count"] == len(EXPECTED)
    ids = people_ids(client)
    asked = sorted(ids[p["payer"]] for p in EXPECTED)
    for outing_id in outing_ids:
        settle_up = client.get(f"/api/outings/{outing_id}").get_json()["settle_up"]
        assert settle_up["id"] == sid
        assert settle_up["requested_person_ids"] == asked
    assert ids["Alex"] not in asked


def test_after_settling_the_group_is_all_square(app_and_client):
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    finish(flask_app, client, approve(client, gid).get_json()["id"])

    view = get_balances(client, gid)
    assert view["unsettled_outing_count"] == 0
    assert view["payments"] == []
    assert {p["balance_cents"] for p in view["people"]} == {0}
    assert view["unfinished_settle_up"] is None
    assert [s["state"] for s in view["settle_ups"]] == ["completed"]
    assert home(client, "Alex")["Sushi crew"]["balance_cents"] == 0
    assert home(client, "Alex")["Sushi crew"]["unfinished_settle_up_id"] is None
    assert {o["status"] for o in client.get(f"/api/groups/{gid}").get_json()["outings"]} \
        == {"settled"}

    # A new outing is open on its own and goes into the next settle-up.
    tacos = GROUP_FIXTURE["outings"][1]
    post_group_fixture(client, [tacos])
    view = get_balances(client, gid)
    assert view["unsettled_outing_count"] == 1
    assert [(p["payer"]["name"], p["payee"]["name"], p["amount_cents"])
            for p in view["payments"]] == [("Alex", "Casey", 1200), ("Drew", "Casey", 1200)]


def test_balances_drop_an_outing_at_approve_and_show_the_settle_up(app_and_client):
    """Decision 81: approved outings leave the balances at once; the hub shows the
    unfinished settle-up instead, so "All square" never appears early."""
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    settle_up_id = approve(client, gid).get_json()["id"]
    view = get_balances(client, gid)
    assert view["unsettled_outing_count"] == 0
    assert view["unfinished_settle_up"]["id"] == settle_up_id
    assert view["unfinished_settle_up"]["state"] in ("sending", "completed")
    finish(flask_app, client, settle_up_id)


# --- submission safety (decision 51) ---------------------------------------------

def test_double_submitted_approve_creates_one_settle_up(tmp_path, app_and_client, service):
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    seen = open_outing_ids(client, gid)
    first = approve(client, gid, outing_ids=seen)
    second = approve(client, gid, outing_ids=seen)
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.get_json()["id"] == first.get_json()["id"]
    finish(flask_app, client, first.get_json()["id"])
    # And a third copy, after it finished.
    third = approve(client, gid, outing_ids=seen)
    assert (third.status_code, third.get_json()["id"]) == (200, first.get_json()["id"])
    assert settle_up_count(tmp_path) == 1
    assert service_rows(service) == EXPECTED_ROWS


def test_concurrent_approves_create_one_settle_up(tmp_path, app_and_client, service):
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    body = {"client_key": "same-key", "outing_ids": open_outing_ids(client, gid)}
    results = []

    def submit():
        r = viewing_as(flask_app.test_client()).post(f"/api/groups/{gid}/settle-ups", json=body)
        results.append((r.status_code, r.get_json()["id"]))

    threads = [threading.Thread(target=submit) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(code for code, _ in results) == [200, 200, 200, 200, 201]
    assert len({sid for _, sid in results}) == 1
    finish(flask_app, client, results[0][1])
    assert settle_up_count(tmp_path) == 1
    assert service_rows(service) == EXPECTED_ROWS


def test_same_key_different_body_is_refused(tmp_path, demo_app):
    flask_app, client = demo_app
    gid = post_group_fixture(client)
    seen = open_outing_ids(client, gid)
    sid = approve(client, gid, outing_ids=seen).get_json()["id"]
    response = approve(client, gid, outing_ids=seen, crash_on_step=2)
    assert response.status_code == 422
    finish(flask_app, client, sid)
    assert settle_up_count(tmp_path) == 1


# --- window C through the app, then Resume -----------------------------------------

def crash_then_resume(tmp_path, flask_app, client, service):
    gid = post_group_fixture(client)
    sid = approve(client, gid, crash_on_step=DREW_TO_ALEX).get_json()["id"]
    view = finish(flask_app, client, sid)

    # The runner died after the service recorded payment 3, before it saved that.
    assert view["state"] == "interrupted" and view["can_resume"]
    assert "demo crash" in view["message"]
    steps = run_steps(tmp_path, sid)
    assert [s[1] for s in steps] == ["COMPLETED", "COMPLETED", "IN_PROGRESS",
                                     "PENDING", "PENDING", "PENDING"]
    token = steps[2][2]
    assert [p["status"] for p in view["payments"]][2] == "unconfirmed"
    assert service_rows(service) == EXPECTED_ROWS[:3]
    assert any("CRASH_AT=after_effect on payment 3" in line for line in view["log"])

    assert client.post(f"/api/settle-ups/{sid}/resume").status_code == 202
    view = finish(flask_app, client, sid)
    assert view["state"] == "completed"
    assert run_steps(tmp_path, sid)[2][2] == token   # retried with the stored token
    assert any("retrying with stored token" in line for line in view["log"])
    return service_rows(service)


def test_crash_in_window_c_then_resume_sends_each_payment_once(tmp_path, demo_app, service):
    flask_app, client = demo_app
    rows = crash_then_resume(tmp_path, flask_app, client, service)
    assert rows == EXPECTED_ROWS
    assert max(Counter(rows).values()) == 1
    assert "REPLAY key=" in service.log()


def test_crash_in_window_c_without_dedup_duplicates(tmp_path, no_dedup_service):
    """Negative control: the same steps against a service that ignores the
    token produce a second Drew -> Alex request."""
    flask_app, client = make_app(tmp_path, no_dedup_service, demo=True)
    rows = crash_then_resume(tmp_path, flask_app, client, no_dedup_service)
    assert len(rows) == 7
    assert Counter(rows)[EXPECTED_ROWS[2]] == 2


# --- one settle-up at a time, locking ----------------------------------------------

def test_new_settle_up_refused_while_one_is_unfinished(demo_app):
    flask_app, client = demo_app
    gid = post_group_fixture(client)
    sid = approve(client, gid, crash_on_step=1).get_json()["id"]
    finish(flask_app, client, sid)   # interrupted
    assert home(client, "Alex")["Sushi crew"]["unfinished_settle_up_id"] == sid

    post_group_fixture(client, [GROUP_FIXTURE["outings"][1]])  # a new open outing
    response = approve(client, gid, key="key-2")
    assert response.status_code == 409
    assert "already in progress" in response.get_json()["error"]

    client.post(f"/api/settle-ups/{sid}/resume")
    assert finish(flask_app, client, sid)["state"] == "completed"
    response = approve(client, gid, key="key-2")
    assert response.status_code == 201
    finish(flask_app, client, response.get_json()["id"])


def test_a_locked_outing_cannot_be_edited(tmp_path, app_and_client):
    flask_app, client = app_and_client
    gid = post_group_fixture(client, [GROUP_FIXTURE["outings"][0]])
    [locked] = open_outing_ids(client, gid)
    finish(flask_app, client, approve(client, gid).get_json()["id"])
    post_group_fixture(client, [GROUP_FIXTURE["outings"][1]])
    [unlocked] = open_outing_ids(client, gid)

    conn = store.connect(tmp_path / "data" / "app.db")
    try:
        receipt = conn.execute("SELECT id FROM receipts WHERE outing_id = ?", (locked,)).fetchone()[0]
        item = conn.execute("SELECT id FROM items WHERE receipt_id = ?", (receipt,)).fetchone()[0]
        refused = [
            ("UPDATE outings SET title = 'changed' WHERE id = ?", (locked,)),
            ("DELETE FROM outings WHERE id = ?", (locked,)),
            ("UPDATE receipts SET tip_cents = 0 WHERE id = ?", (receipt,)),
            ("INSERT INTO receipts (outing_id, position, label, payer_id, kind, total_cents)"
             " VALUES (?, 9, 'extra', 1, 'even', 100)", (locked,)),
            ("UPDATE items SET price_cents = 1 WHERE id = ?", (item,)),
            ("INSERT INTO items (receipt_id, position, name, price_cents) VALUES (?, 99, 'x', 1)",
             (receipt,)),
            ("DELETE FROM item_sharers WHERE item_id = ?", (item,)),
        ]
        for sql, args in refused:
            with pytest.raises(sqlite3.IntegrityError, match="outing is locked"):
                conn.execute(sql, args)
        conn.execute("UPDATE outings SET title = 'renamed' WHERE id = ?", (unlocked,))
    finally:
        conn.close()
    assert client.get(f"/api/outings/{locked}").get_json()["title"] == "Sushi night"
    assert client.get(f"/api/outings/{unlocked}").get_json()["title"] == "renamed"


def test_outing_detail_says_which_settle_up_it_is_in(app_and_client):
    flask_app, client = app_and_client
    gid = post_group_fixture(client, [GROUP_FIXTURE["outings"][0]])
    [outing_id] = open_outing_ids(client, gid)
    assert client.get(f"/api/outings/{outing_id}").get_json()["settle_up"] is None
    sid = approve(client, gid).get_json()["id"]
    finish(flask_app, client, sid)
    view = client.get(f"/api/outings/{outing_id}").get_json()
    assert view["status"] == "settled" and view["settle_up"]["id"] == sid


# --- refusals that change nothing ---------------------------------------------------

def test_stale_outing_list_is_refused(tmp_path, app_and_client):
    _app, client = app_and_client
    gid = post_group_fixture(client, [GROUP_FIXTURE["outings"][0]])
    seen = open_outing_ids(client, gid)
    post_group_fixture(client, [GROUP_FIXTURE["outings"][1]])  # added after review opened
    response = client.post(f"/api/groups/{gid}/settle-ups",
                           json={"client_key": "k", "outing_ids": seen})
    assert response.status_code == 409
    assert settle_up_count(tmp_path) == 0
    assert len(open_outing_ids(client, gid)) == 2


def test_service_down_creates_and_locks_nothing(tmp_path, service):
    flask_app, client = make_app(tmp_path, service)
    gid = post_group_fixture(client)
    service.kill()
    response = approve(client, gid)
    assert response.status_code == 503
    assert "isn't running" in response.get_json()["error"]
    assert settle_up_count(tmp_path) == 0
    assert get_balances(client, gid)["unsettled_outing_count"] == 2


def test_nothing_to_settle(app_and_client):
    _app, client = app_and_client
    gid = group_id(client, "Weekend trip")
    response = client.post(f"/api/groups/{gid}/settle-ups",
                           json={"client_key": "k", "outing_ids": []})
    assert response.status_code == 400
    assert "Nothing to settle" in response.get_json()["error"]


def test_crash_control_needs_demo_mode(tmp_path, app_and_client):
    _app, client = app_and_client
    gid = post_group_fixture(client)
    response = approve(client, gid, crash_on_step=1)
    assert response.status_code == 400
    assert "--demo" in response.get_json()["error"]
    assert settle_up_count(tmp_path) == 0
    assert client.get("/api/config").get_json()["demo"] is False


def test_crash_step_beyond_the_payments_is_refused(demo_app):
    _app, client = demo_app
    gid = post_group_fixture(client)
    response = approve(client, gid, crash_on_step=7)
    assert response.status_code == 400
    assert "at most 6" in response.get_json()["error"]


def test_crash_variables_in_the_environment_never_reach_the_runner(
        monkeypatch, tmp_path, app_and_client, service):
    """Decision 55: without --demo, a leftover CRASH_AT in the shell can't fire."""
    monkeypatch.setenv("CRASH_AT", "after_effect")
    monkeypatch.setenv("CRASH_ON_STEP", "1")
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    view = finish(flask_app, client, approve(client, gid).get_json()["id"])
    assert view["state"] == "completed"
    assert service_rows(service) == EXPECTED_ROWS


# --- Resume and status --------------------------------------------------------------

def test_resume_a_finished_settle_up_is_refused(app_and_client):
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    sid = approve(client, gid).get_json()["id"]
    finish(flask_app, client, sid)
    response = client.post(f"/api/settle-ups/{sid}/resume")
    assert response.status_code == 409
    assert "already finished" in response.get_json()["error"]


def test_status_repairs_a_completion_the_app_missed(tmp_path, app_and_client, service):
    """If the app stopped before recording the runner's exit, the run database
    still shows every payment delivered; reading the status marks it completed."""
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    sid = approve(client, gid).get_json()["id"]
    finish(flask_app, client, sid)

    conn = sqlite3.connect(tmp_path / "data" / "app.db")
    conn.execute("UPDATE settle_ups SET completed_at = NULL, last_exit_code = NULL")
    conn.commit()
    conn.close()

    # A fresh app on the same data: no runner running, nothing recorded.
    restarted, client = make_app(tmp_path, service)
    view = client.get(f"/api/settle-ups/{sid}").get_json()
    assert view["state"] == "completed" and view["completed_at"]
    assert get_balances(client, gid)["unfinished_settle_up"] is None


def test_status_of_an_unfinished_run_after_restart_is_interrupted(tmp_path, demo_app, service):
    flask_app, client = demo_app
    gid = post_group_fixture(client)
    sid = approve(client, gid, crash_on_step=2).get_json()["id"]
    finish(flask_app, client, sid)
    _restarted, client = make_app(tmp_path, service)
    view = client.get(f"/api/settle-ups/{sid}").get_json()
    assert view["state"] == "interrupted"
    assert view["completed_at"] is None


def test_unknown_settle_up_is_404(app_and_client):
    _app, client = app_and_client
    assert client.get("/api/settle-ups/99").status_code == 404
    assert client.post("/api/settle-ups/99/resume").status_code == 404


def test_config_reports_demo_and_inbox(demo_app, service):
    _app, client = demo_app
    assert client.get("/api/config").get_json() == {"demo": True,
                                                    "inbox_url": service.url + "/inbox"}
