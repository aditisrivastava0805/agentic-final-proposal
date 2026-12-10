"""Edit and delete an outing before settle-up (S-C, decisions 123-126).

An open outing can be edited (PUT, naming the revision the editor loaded) or
soft-deleted (DELETE) by a group member. Once approved into a settle-up it is
locked (decision 52): both are refused and nothing changes. A repeated edit or
delete lands in the same state; a stale edit or Approve is refused.

The owner's fixtures are the source of truth for money: an outing edited into
the group fixture's sushi bill must give exactly its balances and payments.
"""

import sqlite3

import pytest

import store
from test_app import (FIXTURES, api_receipt, client, db_path, fixture_body,  # noqa: F401
                      group_id, load_fixture, people_ids, post_fixture, shares_by_name)
from test_balances import (GROUP_FIXTURE, by_name, get_balances, home, payment_names,
                           post_group_fixture)
from test_settle_up import approve, finish, make_app, open_outing_ids

SUSHI, TACOS = GROUP_FIXTURE["outings"]


def outing_body(client, outing):
    ids = people_ids(client)
    return {"title": outing["title"], "receipts": [api_receipt(r, ids) for r in outing["receipts"]]}


def for_edit(client, outing_id):
    response = client.get(f"/api/outings/{outing_id}/edit")
    assert response.status_code == 200
    return response.get_json()


def edit(client, outing_id, body, base_revision, **kw):
    return client.put(f"/api/outings/{outing_id}",
                      json={**body, "base_revision": base_revision}, **kw)


def rows(db_path):
    """Every outing-related row, to show a refusal changed nothing."""
    conn = sqlite3.connect(db_path)
    try:
        return {t: conn.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()
                for t in ("outings", "receipts", "items", "item_sharers", "even_sharers")}
    finally:
        conn.close()


def as_(client, name):
    return {"X-Viewer-Id": str(people_ids(client)[name])}


# --- editing ----------------------------------------------------------------------

def test_edit_source_is_the_saved_body(client):
    body = fixture_body(client, "sushi_dinner")
    outing = post_fixture(client, "sushi_dinner").get_json()
    loaded = for_edit(client, outing["id"])
    assert loaded["revision"] == 1 and loaded["locked"] is False
    assert loaded["group_id"] == group_id(client, "Sushi crew")
    assert loaded["body"]["title"] == body["title"]
    sort = lambda r: {**r, "items": [{**i, "shared_by": sorted(i["shared_by"])}  # noqa: E731
                                     for i in r["items"]]}
    expected = [{"printed_total_cents": None, **r} for r in body["receipts"]]
    assert [sort(r) for r in loaded["body"]["receipts"]] == [sort(r) for r in expected]


def test_edit_into_group_fixture_sushi_gives_its_exact_balances(client):
    """Save the tacos and a wrong sushi bill, then edit the sushi into the
    owner's: the hub must match group_two_outings exactly."""
    gid = post_group_fixture(client, [TACOS])
    wrong = outing_body(client, SUSHI)
    wrong["receipts"][0]["tip_cents"] += 500
    wrong["title"] = "Sushi (typo)"
    outing = client.post(f"/api/groups/{gid}/outings", json=wrong).get_json()

    response = edit(client, outing["id"], outing_body(client, SUSHI), 1)
    assert response.status_code == 200
    assert response.get_json()["id"] == outing["id"]
    assert response.get_json()["title"] == "Sushi night"
    assert for_edit(client, outing["id"])["revision"] == 2

    view = get_balances(client, gid)
    expected = GROUP_FIXTURE["expected"]
    assert by_name(view, "share_cents") == expected["shares_cents"]
    assert by_name(view, "balance_cents") == expected["balances_cents"]
    assert payment_names(view) == expected["payments"]
    assert view["open_outing_revisions"] == {str(o): r for o, r in
                                             zip(open_outing_ids(client, gid), [1, 2])}


def test_edit_keeps_the_sushi_fixture_exact(client):
    """Editing only the title leaves the money exactly the fixture's."""
    outing = post_fixture(client, "sushi_dinner").get_json()
    body = {**fixture_body(client, "sushi_dinner"), "title": "Sushi, renamed", "date": "2026-11-20"}
    view = edit(client, outing["id"], body, 1).get_json()
    assert (view["title"], view["date"]) == ("Sushi, renamed", "2026-11-20")
    assert shares_by_name(view) == load_fixture("sushi_dinner")["expected"]["shares_cents"]


def test_repeated_edit_is_a_no_op(client, db_path):
    outing = post_fixture(client, "sushi_dinner").get_json()
    body = {**fixture_body(client, "sushi_dinner"), "title": "Sushi night"}
    assert edit(client, outing["id"], body, 1).status_code == 200
    before = rows(db_path)
    again = edit(client, outing["id"], body, 1)   # the same click, arriving twice
    assert again.status_code == 200
    assert rows(db_path) == before
    assert for_edit(client, outing["id"])["revision"] == 2


def test_stale_edit_is_refused_and_writes_nothing(client, db_path):
    outing = post_fixture(client, "sushi_dinner").get_json()
    body = fixture_body(client, "sushi_dinner")
    assert edit(client, outing["id"], {**body, "title": "Blair's edit"}, 1).status_code == 200
    before = rows(db_path)
    response = edit(client, outing["id"], {**body, "title": "Drew's edit"}, 1)
    assert response.status_code == 409
    assert response.get_json()["error"] == "Someone changed this outing. Review again."
    assert rows(db_path) == before


def test_edit_is_checked_like_save(client, db_path):
    outing = post_fixture(client, "sushi_dinner").get_json()
    before = rows(db_path)
    body = fixture_body(client, "sushi_dinner")
    body["receipts"][0]["items"][0]["shared_by"] = [people_ids(client)["Bob"]]  # not in the group
    assert edit(client, outing["id"], body, 1).status_code == 400
    assert edit(client, outing["id"], fixture_body(client, "sushi_dinner"), 0).status_code == 400
    no_revision = client.put(f"/api/outings/{outing['id']}",
                             json=fixture_body(client, "sushi_dinner"))
    assert no_revision.status_code == 400
    assert rows(db_path) == before


def test_edit_and_delete_need_a_member(client, db_path):
    outing = post_fixture(client, "sushi_dinner").get_json()
    before = rows(db_path)
    body = {**fixture_body(client, "sushi_dinner"), "title": "Bob was here"}
    response = edit(client, outing["id"], body, 1, headers=as_(client, "Bob"))
    assert response.status_code == 403
    assert response.get_json()["error"].startswith("You're not in this group.")
    assert client.delete(f"/api/outings/{outing['id']}",
                         headers=as_(client, "Bob")).status_code == 403
    assert rows(db_path) == before


def test_missing_outing_is_404(client):
    body = fixture_body(client, "sushi_dinner")
    assert edit(client, 999, body, 1).status_code == 404
    assert client.delete("/api/outings/999").status_code == 404
    assert client.get("/api/outings/999/edit").status_code == 404


# --- deleting ---------------------------------------------------------------------

def test_delete_takes_the_outing_out_of_everything(client):
    gid = post_group_fixture(client)
    sushi_id, tacos_id = open_outing_ids(client, gid)
    response = client.delete(f"/api/outings/{tacos_id}")
    assert response.status_code == 200
    assert response.get_json() == {"id": tacos_id, "group_id": gid, "deleted": True}

    assert client.get(f"/api/outings/{tacos_id}").status_code == 404
    assert client.get(f"/api/outings/{tacos_id}/edit").status_code == 404
    assert edit(client, tacos_id, outing_body(client, TACOS), 1).status_code == 404
    assert [o["id"] for o in client.get(f"/api/groups/{gid}").get_json()["outings"]] == [sushi_id]
    view = get_balances(client, gid)
    assert view["unsettled_outing_count"] == 1
    sushi_alone = load_fixture("sushi_dinner")["expected"]["shares_cents"]
    assert by_name(view, "share_cents") == sushi_alone
    assert home(client, "Alex")["Sushi crew"]["outing_count"] == 1
    assert client.get(f"/api/groups/{gid}/insights").get_json()["outing_count"] == 1


def test_repeated_delete_lands_in_the_same_state(client, db_path):
    outing = post_fixture(client, "sushi_dinner").get_json()
    assert client.delete(f"/api/outings/{outing['id']}").status_code == 200
    before = rows(db_path)
    again = client.delete(f"/api/outings/{outing['id']}")
    assert again.status_code == 200
    assert rows(db_path) == before


def test_save_retry_cannot_bring_a_deleted_outing_back(client, db_path):
    first = post_fixture(client, "sushi_dinner", client_key="save-1").get_json()
    assert client.delete(f"/api/outings/{first['id']}").status_code == 200
    retry = post_fixture(client, "sushi_dinner", client_key="save-1")
    assert retry.status_code == 409
    assert retry.get_json()["error"] == "This outing was deleted."
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM outings").fetchone()[0] == 1
    finally:
        conn.close()


# --- locking and Approve (needs the runner and the service) ----------------------

@pytest.fixture
def app_and_client(tmp_path, service):
    return make_app(tmp_path, service)


def test_locked_outing_cannot_be_edited_or_deleted(tmp_path, app_and_client):
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    sushi_id, tacos_id = open_outing_ids(client, gid)
    finish(flask_app, client, approve(client, gid).get_json()["id"])
    db_path = tmp_path / "data" / "app.db"
    before = rows(db_path)
    assert for_edit(client, sushi_id)["locked"] is True

    response = edit(client, sushi_id, {**outing_body(client, SUSHI), "title": "Too late"}, 1)
    assert response.status_code == 409
    assert response.get_json()["error"] == \
        "This outing is part of a settle-up and can't be changed."
    assert client.delete(f"/api/outings/{tacos_id}").status_code == 409
    assert rows(db_path) == before


def test_database_refuses_a_locked_edit_too(tmp_path, app_and_client):
    """Decision 52's triggers: even code that skipped the app's check can't
    replace or delete a locked outing."""
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    sushi_id, _tacos_id = open_outing_ids(client, gid)
    finish(flask_app, client, approve(client, gid).get_json()["id"])
    conn = store.connect(tmp_path / "data" / "app.db")
    try:
        outing = store.load_outing(conn, sushi_id)
        for change in (lambda: store.replace_outing(conn, sushi_id, outing),
                       lambda: store.delete_outing(conn, sushi_id)):
            with pytest.raises(sqlite3.IntegrityError, match="outing is locked"):
                with store.transaction(conn):
                    change()
    finally:
        conn.close()


def test_approve_after_an_edit_it_did_not_see_is_refused(tmp_path, app_and_client):
    flask_app, client = app_and_client
    gid = post_group_fixture(client)
    shown = get_balances(client, gid)["open_outing_revisions"]   # the Approve screen opens
    sushi_id = open_outing_ids(client, gid)[0]
    body = outing_body(client, SUSHI)
    body["receipts"][0]["tip_cents"] += 100
    assert edit(client, sushi_id, body, 1).status_code == 200     # a friend edits meanwhile

    response = approve(client, gid, outing_revisions=shown)
    assert response.status_code == 409
    assert response.get_json()["error"].startswith("The outings changed")
    assert get_balances(client, gid)["unsettled_outing_count"] == 2   # nothing locked
    assert get_balances(client, gid)["settle_ups"] == []

    fresh = get_balances(client, gid)["open_outing_revisions"]
    ok = approve(client, gid, key="key-2", outing_revisions=fresh)
    assert ok.status_code == 201
    finish(flask_app, client, ok.get_json()["id"])


def test_approve_rejects_malformed_revisions(app_and_client):
    _flask_app, client = app_and_client
    gid = post_group_fixture(client)
    for bad in ({}, {"1": 1}, {str(i): 0 for i in open_outing_ids(client, gid)}, [1, 1]):
        assert approve(client, gid, outing_revisions=bad).status_code == 400
