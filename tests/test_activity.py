"""The group activity feed (S-D, decisions 132-137).

An entry is written in the same transaction as the change it describes, and
only when something changed: a retried Save, a repeated edit or delete, a
double-submitted Approve and a repeated mark add nothing, and a refused or
rolled-back action leaves no entry.

The owner's fixture (tests/fixtures/groups/group_activity.json) is the source
of truth for a scripted sequence of actions and the feed it gives.
"""

import json
import sqlite3

import pytest

import app as app_module
import store
from test_app import (FIXTURES, api_receipt, client, count_rows, db_path,  # noqa: F401
                      group_id, people_ids)
from test_balances import GROUP_FIXTURE, post_group_fixture
from test_settle_up import approve, finish, make_app, open_outing_ids

ACTIVITY_FIXTURE = FIXTURES / "groups" / "group_activity.json"
ROOMMATES = json.loads((FIXTURES / "groups" / "roommates_history.json").read_text())


def as_(client, name):
    return {"X-Viewer-Id": str(people_ids(client)[name])}


def feed(client, gid):
    response = client.get(f"/api/groups/{gid}/activity")
    assert response.status_code == 200
    return response.get_json()


def texts(client, gid):
    return [e["text"] for e in feed(client, gid)]


def outing_body(client, index, title):
    """One of group_two_outings' outings, under a title of our choosing."""
    ids = people_ids(client)
    outing = GROUP_FIXTURE["outings"][index]
    return {"title": title, "receipts": [api_receipt(r, ids) for r in outing["receipts"]]}


def even_body(client, title, payer, total_cents, among):
    ids = people_ids(client)
    return {"title": title, "receipts": [{
        "label": title, "payer_id": ids[payer], "kind": "even",
        "total_cents": total_cents, "split_evenly_among": [ids[n] for n in among]}]}


def edit_with_title(client, outing_id, title, by):
    """Load the outing for editing (decision 123) and save it with a new title."""
    loaded = client.get(f"/api/outings/{outing_id}/edit").get_json()
    body = {**loaded["body"], "title": title, "base_revision": loaded["revision"]}
    return client.put(f"/api/outings/{outing_id}", json=body, headers=as_(client, by))


def paid_url(sid, position):
    return f"/api/settle-ups/{sid}/payments/{position}/paid"


def position_of(client, sid, payer, payee):
    payments = client.get(f"/api/settle-ups/{sid}").get_json()["payments"]
    return next(p["position"] for p in payments
                if (p["payer"]["name"], p["payee"]["name"]) == (payer, payee))


# --- the owner's fixture -------------------------------------------------------

def run_step(flask_app, client, gid, step, outings, state):
    """One action from the owner's script. Returns the HTTP response."""
    who = as_(client, step["as"])
    action = step["do"]
    if action == "add":
        if "even" in step:
            e = step["even"]
            body = even_body(client, step["title"], e["payer"], e["total_cents"], e["among"])
        else:
            body = outing_body(client, step["outing"], step["title"])
        response = client.post(f"/api/groups/{gid}/outings",
                               json={**body, "client_key": step["key"]}, headers=who)
        if response.status_code in (200, 201):
            outings[step["title"]] = response.get_json()["id"]
        return response
    if action == "edit":
        return edit_with_title(client, outings[step["target"]], step["title"], step["as"])
    if action == "delete":
        return client.delete(f"/api/outings/{outings[step['target']]}", headers=who)
    if action == "approve":
        open_ids = [o["id"] for o in client.get(f"/api/groups/{gid}").get_json()["outings"]
                    if o["status"] == "open"]
        body = {"client_key": "activity-approve", "outing_ids": open_ids}
        for _ in range(2 if step.get("twice") else 1):
            response = client.post(f"/api/groups/{gid}/settle-ups", json=body, headers=who)
        state["settle_up"] = response.get_json()["id"]
        assert finish(flask_app, client, state["settle_up"])["state"] == "completed"
        return response
    if action in ("mark", "unmark"):
        sid = state["settle_up"]
        url = paid_url(sid, position_of(client, sid, step["payer"], step["payee"]))
        return (client.put if action == "mark" else client.delete)(url, headers=who)
    raise ValueError(f"unknown step: {action}")


def test_owners_fixture_feed(tmp_path, service):
    if not ACTIVITY_FIXTURE.exists():
        pytest.skip("waiting for the owner's tests/fixtures/groups/group_activity.json")
    fixture = json.loads(ACTIVITY_FIXTURE.read_text())
    flask_app, client = make_app(tmp_path, service)
    gid = group_id(client, fixture["group"])
    outings, state = {}, {}
    for number, step in enumerate(fixture["steps"], start=1):
        response = run_step(flask_app, client, gid, step, outings, state)
        if "status" in step:
            assert response.status_code == step["status"], (number, step, response.get_json())
        else:
            assert response.status_code < 300, (number, step, response.get_json())
    assert texts(client, gid) == fixture["expected_feed_newest_first"]


# --- one entry per real change -------------------------------------------------

def test_a_retried_save_adds_one_entry(client):
    gid = group_id(client, "Sushi crew")
    body = {**outing_body(client, 0, "Sushi night"), "client_key": "save-1"}
    assert client.post(f"/api/groups/{gid}/outings", json=body,
                       headers=as_(client, "Casey")).status_code == 201
    assert client.post(f"/api/groups/{gid}/outings", json=body,
                       headers=as_(client, "Casey")).status_code == 200
    assert texts(client, gid) == ["Casey added Sushi night"]


def test_an_edit_without_a_rename_and_a_repeat(client):
    gid = group_id(client, "Sushi crew")
    oid = client.post(f"/api/groups/{gid}/outings",
                      json=outing_body(client, 1, "Tacos")).get_json()["id"]
    loaded = client.get(f"/api/outings/{oid}/edit").get_json()
    body = {**loaded["body"], "date": "2026-12-01", "base_revision": loaded["revision"]}
    assert client.put(f"/api/outings/{oid}", json=body).status_code == 200
    # The same edit again, still naming the old revision: already applied, so no change.
    assert client.put(f"/api/outings/{oid}", json=body).status_code == 200
    assert texts(client, gid) == ["Alex edited Tacos", "Alex added Tacos"]


def test_a_stale_edit_is_refused_and_adds_nothing(client):
    gid = group_id(client, "Sushi crew")
    oid = client.post(f"/api/groups/{gid}/outings",
                      json=outing_body(client, 1, "Tacos")).get_json()["id"]
    loaded = client.get(f"/api/outings/{oid}/edit").get_json()
    assert edit_with_title(client, oid, "Taco Tuesday", "Blair").status_code == 200
    stale = {**loaded["body"], "title": "Tacos!", "base_revision": loaded["revision"]}
    assert client.put(f"/api/outings/{oid}", json=stale).status_code == 409
    assert texts(client, gid) == ["Blair edited Tacos (now Taco Tuesday)", "Alex added Tacos"]


def test_a_repeated_delete_adds_one_entry_and_drops_the_link(client):
    gid = group_id(client, "Sushi crew")
    oid = client.post(f"/api/groups/{gid}/outings",
                      json=even_body(client, "Coffee", "Blair", 1200, ["Blair", "Drew"]),
                      headers=as_(client, "Blair")).get_json()["id"]
    for _ in range(2):
        assert client.delete(f"/api/outings/{oid}", headers=as_(client, "Blair")).status_code \
            == 200
    entries = feed(client, gid)
    assert [e["text"] for e in entries] == ["Blair deleted Coffee", "Blair added Coffee"]
    assert [e["outing_id"] for e in entries] == [None, None]   # deleted: nothing to open


def test_refusals_add_nothing(client):
    gid = group_id(client, "Sushi crew")
    body = outing_body(client, 0, "Nope")
    assert client.post(f"/api/groups/{gid}/outings", json=body,
                       headers=as_(client, "Harper")).status_code == 403
    assert client.post(f"/api/groups/{gid}/outings", json=body,
                       headers={"X-Viewer-Id": ""}).status_code == 403
    assert client.delete("/api/outings/999").status_code == 404
    assert feed(client, gid) == []


def test_invite_adds_one_entry_per_new_member(client):
    gid = group_id(client, "Pizza night")
    ids = people_ids(client)
    body = {"person_ids": [ids["Bob"], ids["Harper"], ids["Indy"]]}   # Bob is already in
    assert client.post(f"/api/groups/{gid}/members", json=body).status_code == 200
    assert client.post(f"/api/groups/{gid}/members", json=body).status_code == 200
    assert texts(client, gid) == ["Alex added Indy to the group",
                                  "Alex added Harper to the group"]


def test_saved_splits_are_not_entries(client):
    gid = group_id(client, "Sushi crew")
    ids = people_ids(client)
    assert client.post(f"/api/groups/{gid}/saved-splits", json={
        "name": "Sushi lovers", "person_ids": [ids["Alex"], ids["Blair"]]}).status_code == 201
    assert feed(client, gid) == []


def test_unknown_group_is_404(client):
    assert client.get("/api/groups/999/activity").status_code == 404


# --- written with the change, never rewritten ------------------------------------

def test_a_failed_entry_rolls_back_the_change(client, db_path, monkeypatch):
    """The entry and the outing commit together: if the entry can't be written,
    the outing isn't saved either."""
    gid = group_id(client, "Sushi crew")

    def broken(*_args, **_kwargs):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(store, "add_activity", broken)
    response = client.post(f"/api/groups/{gid}/outings",
                           json=outing_body(client, 0, "Sushi night"))
    assert response.status_code == 500
    assert count_rows(db_path, "outings") == 0
    assert count_rows(db_path, "activity") == 0


def test_entries_cannot_be_changed_or_removed(client, db_path):
    gid = group_id(client, "Sushi crew")
    client.post(f"/api/groups/{gid}/outings", json=outing_body(client, 0, "Sushi night"))
    conn = sqlite3.connect(db_path)
    try:
        for sql in ("UPDATE activity SET title = 'Something else'", "DELETE FROM activity"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute(sql)
    finally:
        conn.close()
    assert texts(client, gid) == ["Alex added Sushi night"]


def test_an_older_database_gains_the_table(db_path):
    store.init_db(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("DROP TRIGGER activity_no_update")
    conn.execute("DROP TRIGGER activity_no_delete")
    conn.execute("DROP TABLE activity")
    conn.commit()
    conn.close()
    store.init_db(db_path)
    assert count_rows(db_path, "activity") == 0


# --- settle-ups and marks (runner.py and the mock service, for real) -------------

@pytest.fixture
def settled(tmp_path, service):
    flask_app, client = make_app(tmp_path, service)
    gid = post_group_fixture(client)
    outing_ids = open_outing_ids(client, gid)
    first = approve(client, gid, outing_ids=outing_ids)
    repeat = approve(client, gid, outing_ids=outing_ids)   # a double-submit: the same body
    assert (first.status_code, repeat.status_code) == (201, 200)
    sid = first.get_json()["id"]
    assert finish(flask_app, client, sid)["state"] == "completed"
    return client, gid, sid


def test_a_double_approve_is_one_entry(settled):
    client, gid, sid = settled
    entries = feed(client, gid)
    assert [e["text"] for e in entries if e["kind"] == "settled_up"] \
        == ["Alex settled up (6 requests)"]
    assert entries[0]["settle_up_id"] == sid


def test_marks_and_unmarks_only_when_they_change_something(settled):
    client, gid, sid = settled
    url = paid_url(sid, position_of(client, sid, "Drew", "Alex"))
    drew, alex = as_(client, "Drew"), as_(client, "Alex")
    assert client.delete(url, headers=drew).status_code == 200   # not marked: nothing
    assert client.put(url, headers=drew).status_code == 200
    assert client.put(url, headers=drew).status_code == 200      # repeat: nothing
    assert client.delete(url, headers=alex).status_code == 200
    assert client.put(url, headers=alex).status_code == 200
    assert texts(client, gid)[:3] == ["Alex marked $21.22 from Drew as paid",
                                      "Alex unmarked $21.22 from Drew",
                                      "Drew marked $21.22 to Alex as paid"]


def test_a_refused_mark_adds_nothing(settled):
    client, gid, sid = settled
    before = texts(client, gid)
    url = paid_url(sid, position_of(client, sid, "Drew", "Alex"))
    assert client.put(url, headers=as_(client, "Blair")).status_code == 403
    assert texts(client, gid) == before


# --- the seeded Roommates history (decision 137) -----------------------------------

def test_roommates_sample_feed(db_path):
    flask_app = app_module.create_app(db_path)
    assert app_module.seed_demo_history(db_path) is True
    client = flask_app.test_client()
    entries = feed(client, group_id(client, "Roommates"))
    counts = [len(p) for p in ROOMMATES["expected"]["settle_up_payments"]]
    assert [e["text"] for e in entries] == [
        "Noor added Friendsgiving groceries",
        f"Settled up ({counts[2]} requests)",
        "Kai added Movie night",
        "Lane added Ramen night",
        f"Settled up ({counts[1]} requests)",
        "Quinn added Halloween supplies",
        "Noor added Groceries",
        "Kai added Brunch at Juniper",
        f"Settled up ({counts[0]} requests)",
        "Morgan added Thai takeout",
        "Lane added Costco run",
        "Kai added Move-in pizza",
    ]
    assert counts == [4, 4, 3]
    assert all(e["seeded"] for e in entries)
    assert [e["actor"] for e in entries if e["kind"] == "settled_up"] == [None] * 3
    # In date order, so the feed reads like the group's history.
    assert [e["created_at"] for e in entries] == sorted(
        (e["created_at"] for e in entries), reverse=True)


def test_seeding_twice_adds_no_second_feed(db_path):
    app_module.create_app(db_path)
    assert app_module.seed_demo_history(db_path) is True
    assert app_module.seed_demo_history(db_path) is False
    assert count_rows(db_path, "activity") == 12
