"""Only a group's members can change it (decision 104).

The viewer ("Viewing as") travels in the X-Viewer-Id header. This is a
membership check, not authentication: anyone can still pick anyone. Every
write on a group answers 403 to a viewer who isn't a member (or no viewer at
all) and changes nothing. Reads stay open to everyone (decision 77).
"""

import sqlite3

import pytest

import app as app_module

NOT_MEMBER = "You're not in this group. Switch Viewing as to a member to make changes."
NO_VIEWER = "Pick who you are (Viewing as) first."

# (group, a member, a non-member, two members for a receipt, someone to invite)
CASES = {
    "Roommates + Alex": ("Roommates", "Kai", "Alex", ("Kai", "Lane"), "Bob"),
    "Sushi crew + Kai": ("Sushi crew", "Alex", "Kai", ("Alex", "Blair"), "Bob"),
}


@pytest.fixture
def env(tmp_path, service):
    db = tmp_path / "data" / "app.db"
    flask_app = app_module.create_app(db, service_url=service.url, demo=True)
    app_module.seed_demo_history(db)
    client = flask_app.test_client()
    ids = {p["name"]: p["id"] for p in client.get("/api/people").get_json()}
    groups = {g["name"]: g["id"] for g in client.get("/api/groups").get_json()}
    return flask_app, client, ids, groups, db


def as_(ids, name):
    return {"X-Viewer-Id": str(ids[name])}


def count(db, sql):
    conn = sqlite3.connect(db)
    try:
        return conn.execute(sql).fetchone()[0]
    finally:
        conn.close()


def snapshot(db):
    return [count(db, f"SELECT COUNT(*) FROM {t}") for t in
            ("groups", "memberships", "outings", "receipts", "settle_ups", "settle_up_outings")]


def outing_body(ids, payer, other, key=None):
    body = {"title": "Coffee", "receipts": [{
        "label": "Cafe", "payer_id": ids[payer], "kind": "even", "total_cents": 1000,
        "split_evenly_among": [ids[payer], ids[other]]}]}
    if key:
        body["client_key"] = key
    return body


def open_ids(client, gid):
    return [o["id"] for o in client.get(f"/api/groups/{gid}").get_json()["outings"]
            if o["status"] == "open"]


def ensure_open_outing(client, ids, gid, member, pair):
    if not open_ids(client, gid):
        r = client.post(f"/api/groups/{gid}/outings", json=outing_body(ids, *pair),
                        headers=as_(ids, member))
        assert r.status_code == 201, r.get_json()


def interrupted_settle_up(flask_app, client, ids, gid, member, pair):
    """A settle-up stopped by the demo crash on payment 1 (window C)."""
    ensure_open_outing(client, ids, gid, member, pair)
    r = client.post(f"/api/groups/{gid}/settle-ups", headers=as_(ids, member), json={
        "client_key": "crash", "outing_ids": open_ids(client, gid), "crash_on_step": 1})
    assert r.status_code == 201, r.get_json()
    flask_app.runners.wait_all()
    assert client.get(f"/api/settle-ups/{r.get_json()['id']}").get_json()["state"] == "interrupted"
    return r.get_json()["id"]


def assert_refused(response, message=NOT_MEMBER):
    assert response.status_code == 403, response.get_json()
    assert response.get_json()["error"] == message


# --- non-members are refused, and nothing changes ---------------------------------

@pytest.mark.parametrize("case", CASES)
def test_non_member_cannot_save_an_outing(env, case):
    _app, client, ids, groups, db = env
    group, _member, outsider, pair, _invitee = CASES[case]
    before = snapshot(db)
    assert_refused(client.post(f"/api/groups/{groups[group]}/outings",
                               json=outing_body(ids, *pair, key="k1"), headers=as_(ids, outsider)))
    assert snapshot(db) == before


@pytest.mark.parametrize("case", CASES)
def test_non_member_cannot_invite(env, case):
    _app, client, ids, groups, db = env
    group, _member, outsider, _pair, invitee = CASES[case]
    before = snapshot(db)
    assert_refused(client.post(f"/api/groups/{groups[group]}/members",
                               json={"person_ids": [ids[invitee]]}, headers=as_(ids, outsider)))
    assert snapshot(db) == before


@pytest.mark.parametrize("case", CASES)
def test_non_member_cannot_approve_a_settle_up(env, case):
    _app, client, ids, groups, db = env
    group, member, outsider, pair, _invitee = CASES[case]
    gid = groups[group]
    ensure_open_outing(client, ids, gid, member, pair)
    before = snapshot(db)
    assert_refused(client.post(f"/api/groups/{gid}/settle-ups", headers=as_(ids, outsider),
                               json={"client_key": "k2", "outing_ids": open_ids(client, gid)}))
    assert snapshot(db) == before


@pytest.mark.parametrize("case", CASES)
def test_non_member_cannot_resume(env, case):
    flask_app, client, ids, groups, db = env
    group, member, outsider, pair, _invitee = CASES[case]
    settle_up_id = interrupted_settle_up(flask_app, client, ids, groups[group], member, pair)
    assert_refused(client.post(f"/api/settle-ups/{settle_up_id}/resume",
                               headers=as_(ids, outsider)))
    assert client.get(f"/api/settle-ups/{settle_up_id}").get_json()["state"] == "interrupted"
    # A member can.
    r = client.post(f"/api/settle-ups/{settle_up_id}/resume", headers=as_(ids, member))
    assert r.status_code == 202
    flask_app.runners.wait_all()
    assert client.get(f"/api/settle-ups/{settle_up_id}").get_json()["state"] == "completed"


def test_non_member_resume_of_a_finished_settle_up_is_403_not_409(env):
    _app, client, ids, groups, _db = env
    seeded = count(env[4], "SELECT MIN(id) FROM settle_ups")
    assert_refused(client.post(f"/api/settle-ups/{seeded}/resume", headers=as_(ids, "Alex")))
    assert client.post(f"/api/settle-ups/{seeded}/resume",
                       headers=as_(ids, "Kai")).status_code == 409


# --- members succeed ------------------------------------------------------------

@pytest.mark.parametrize("case", CASES)
def test_member_can_save_invite_and_approve(env, case):
    flask_app, client, ids, groups, _db = env
    group, member, _outsider, pair, invitee = CASES[case]
    gid = groups[group]
    r = client.post(f"/api/groups/{gid}/outings", json=outing_body(ids, *pair, key="m1"),
                    headers=as_(ids, member))
    assert r.status_code == 201
    r = client.post(f"/api/groups/{gid}/members", json={"person_ids": [ids[invitee]]},
                    headers=as_(ids, member))
    assert r.status_code == 200
    r = client.post(f"/api/groups/{gid}/settle-ups", headers=as_(ids, member),
                    json={"client_key": "m2", "outing_ids": open_ids(client, gid)})
    assert r.status_code == 201
    flask_app.runners.wait_all()


# --- no viewer at all ---------------------------------------------------------------

def test_every_write_without_a_viewer_is_refused(env):
    flask_app, client, ids, groups, db = env
    gid = groups["Roommates"]
    seeded = count(db, "SELECT MIN(id) FROM settle_ups")
    before = snapshot(db)
    for path, body in [
        (f"/api/groups/{gid}/outings", outing_body(ids, "Kai", "Lane")),
        (f"/api/groups/{gid}/members", {"person_ids": [ids["Bob"]]}),
        (f"/api/groups/{gid}/settle-ups", {"client_key": "n", "outing_ids": open_ids(client, gid)}),
        (f"/api/settle-ups/{seeded}/resume", None),
        ("/api/groups", {"name": "Book club", "member_ids": [ids["Indy"]]}),
    ]:
        assert_refused(client.post(path, json=body), NO_VIEWER)
    for bad in ("", "abc", "0", "999"):
        assert_refused(client.post(f"/api/groups/{gid}/outings",
                                   json=outing_body(ids, "Kai", "Lane"),
                                   headers={"X-Viewer-Id": bad}), NO_VIEWER)
    assert snapshot(db) == before


# --- creating a group ---------------------------------------------------------------

def test_creating_a_group_must_include_yourself(env):
    _app, client, ids, _groups, db = env
    before = snapshot(db)
    r = client.post("/api/groups", json={"name": "Book club", "member_ids": [ids["Indy"], ids["Bob"]]},
                    headers=as_(ids, "Alex"))
    assert_refused(r, "Include yourself in the group.")
    assert snapshot(db) == before
    r = client.post("/api/groups", json={"name": "Book club", "member_ids": [ids["Indy"], ids["Alex"]]},
                    headers=as_(ids, "Alex"))
    assert r.status_code == 201


# --- reads stay open -------------------------------------------------------------------

def test_reading_a_group_stays_open_to_anyone(env):
    _app, client, ids, groups, _db = env
    gid = groups["Roommates"]
    for headers in (as_(ids, "Alex"), {}):
        for path in (f"/api/groups/{gid}", f"/api/groups/{gid}/balances",
                     f"/api/groups/{gid}/insights"):
            assert client.get(path, headers=headers).status_code == 200
        r = client.post(f"/api/groups/{gid}/outings/preview",
                        json=outing_body(ids, "Kai", "Lane"), headers=headers)
        assert r.status_code == 200   # writes nothing
