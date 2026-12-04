"""The --demo sample history (X1, step 0) and the insights API.

The Roommates history is inserted directly into app.db from
tests/fixtures/groups/roommates_history.json, with completed, seeded
settle-ups that never went through runner.py or the service.
"""

import json
import sqlite3

import pytest

import app as app_module
import split
import store
from test_app import (api_receipt, client, db_path, group_id, people_ids,  # noqa: F401
                      viewing_as)
from test_insights import ROOMMATES, TWO


@pytest.fixture
def seeded(db_path):
    flask_app = app_module.create_app(db_path)
    assert app_module.seed_demo_history(db_path) is True
    return viewing_as(flask_app.test_client())


def rows(db_path, sql, *args):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def roommates_id(client):
    return group_id(client, "Roommates")


def test_seed_adds_the_roommates_group(seeded):
    names = {p["name"] for p in seeded.get("/api/people").get_json()}
    assert names == set(store.SEED_PEOPLE) | set(ROOMMATES["members"])
    detail = seeded.get(f"/api/groups/{roommates_id(seeded)}").get_json()
    assert [m["name"] for m in detail["members"]] == ROOMMATES["members"]
    assert [o["title"] for o in detail["outings"]] == [o["title"] for o in ROOMMATES["outings"]]
    assert [o["total_cents"] for o in detail["outings"]] == \
        ROOMMATES["expected"]["outing_totals_cents"]
    assert [o["status"] for o in detail["outings"]] == ["settled"] * 8 + ["open"]


def test_seeded_settle_ups_are_completed_and_match_the_engine(seeded, db_path):
    found = rows(db_path, "SELECT id, payment_count, completed_at, seeded, event_json,"
                          " created_at FROM settle_ups ORDER BY id")
    assert [r[1] for r in found] == [4, 4, 3]
    assert all(r[2] and r[3] == 1 for r in found)
    assert [r[5] for r in found] == [s["created_at"] for s in ROOMMATES["settle_ups"]]
    for (_id, count, _done, _seeded, event_json, _at), expected in zip(
            found, ROOMMATES["expected"]["settle_up_payments"]):
        payments = [{"payer": a, "payee": b, "amount_cents": c}
                    for a, b, c in split.split(json.loads(event_json))]
        assert payments == expected
        assert count == len(expected)


def test_seeded_outings_are_locked(seeded, db_path):
    conn = store.connect(db_path)
    try:
        first = conn.execute("SELECT MIN(outing_id) FROM settle_up_outings").fetchone()[0]
        with pytest.raises(sqlite3.IntegrityError, match="locked"):
            conn.execute("UPDATE outings SET title = 'x' WHERE id = ?", (first,))
    finally:
        conn.close()


def test_seed_sends_nothing(seeded, db_path):
    data = db_path.parent
    assert not (data / "runs").exists()
    assert not (data / "service.db").exists()
    assert not (data / "service.log").exists()


def test_seed_is_idempotent(seeded, db_path):
    before = [rows(db_path, f"SELECT COUNT(*) FROM {t}")[0][0]
              for t in ("people", "groups", "outings", "settle_ups")]
    assert app_module.seed_demo_history(db_path) is False
    after = [rows(db_path, f"SELECT COUNT(*) FROM {t}")[0][0]
             for t in ("people", "groups", "outings", "settle_ups")]
    assert before == after == [17, 4, 9, 3]


def test_base_seed_is_unchanged(seeded):
    ids = people_ids(seeded)
    assert [ids[name] for name in sorted(store.SEED_PEOPLE)] == list(range(1, 13))
    groups = {g["name"]: g for g in seeded.get("/api/groups").get_json()}
    assert groups["Sushi crew"]["member_count"] == 7
    assert groups["Sushi crew"]["outing_count"] == 0


def test_without_demo_there_is_no_roommates_group(client):
    assert "Roommates" not in {g["name"] for g in client.get("/api/groups").get_json()}


def test_hub_balances_cover_only_the_open_outing(seeded):
    view = seeded.get(f"/api/groups/{roommates_id(seeded)}/balances").get_json()
    assert view["unsettled_outing_count"] == 1
    assert {p["name"]: p["balance_cents"] for p in view["people"]} == \
        ROOMMATES["expected"]["open_balances_cents"]
    assert view["unfinished_settle_up"] is None
    assert [s["seeded"] for s in view["settle_ups"]] == [True, True, True]
    assert {s["state"] for s in view["settle_ups"]} == {"completed"}


def test_seeded_settle_up_view_is_labeled_sample(seeded, db_path):
    first = rows(db_path, "SELECT MIN(id) FROM settle_ups")[0][0]
    view = seeded.get(f"/api/settle-ups/{first}").get_json()
    assert view["seeded"] is True
    assert view["state"] == "completed"
    assert view["inbox_url"] is None
    assert view["can_resume"] is False
    assert [(p["payer"]["name"], p["payee"]["name"], p["amount_cents"], p["status"])
            for p in view["payments"]] == [
        (p["payer"], p["payee"], p["amount_cents"], "sample")
        for p in ROOMMATES["expected"]["settle_up_payments"][0]]
    kai = {"X-Viewer-Id": str(people_ids(seeded)["Kai"])}   # a member (decision 104)
    assert seeded.post(f"/api/settle-ups/{first}/resume", headers=kai).status_code == 409


def test_insights_api_for_roommates(seeded):
    result = seeded.get(f"/api/groups/{roommates_id(seeded)}/insights").get_json()
    expected = ROOMMATES["expected"]
    assert result["total_spent_cents"] == expected["total_spent_cents"]
    assert {p["name"]: p["spend_cents"] for p in result["people"]} == expected["spend_cents"]
    assert result["average_tip"]["tenths_of_percent"] == expected["average_tip_tenths_of_percent"]
    assert {k: result["netting"][k] for k in ("separate", "netted", "saved")} == \
        expected["netting_total"]
    assert all(s["seeded"] for s in result["netting"]["settle_ups"])
    ids = people_ids(seeded)
    assert [{"key": a["key"], "winners": [w["name"] for w in a["winners"]], "why": a["why"]}
            for a in result["awards"]] == expected["awards"]
    assert all(w["id"] == ids[w["name"]] for a in result["awards"] for w in a["winners"])
    assert all(p["id"] == ids[p["name"]] for p in result["people"])


def test_insights_api_for_outings_entered_live(client):
    """group_two_outings through the API, both still open: insights read
    every outing, and nothing is saved by netting until a settle-up."""
    ids = people_ids(client)
    gid = group_id(client, "Sushi crew")
    for outing in TWO["outings"]:
        body = {"title": outing["title"],
                "receipts": [api_receipt(r, ids) for r in outing["receipts"]]}
        assert client.post(f"/api/groups/{gid}/outings", json=body).status_code == 201
    result = client.get(f"/api/groups/{gid}/insights").get_json()
    assert {p["name"]: p["spend_cents"] for p in result["people"]
            if p["spend_cents"]} == TWO["expected"]["shares_cents"]
    assert result["average_tip"] == {"tenths_of_percent": 200, "receipt_count": 1}
    assert result["netting"]["saved"] == 0
    awards = {a["key"]: [w["name"] for w in a["winners"]] for a in result["awards"]}
    assert awards["card_down"] == ["Alex", "Casey"]
    assert awards["always_there"] == ["Alex", "Casey", "Drew"]
    assert "netting_hero" not in awards


def test_insights_for_a_missing_group_is_404(client):
    assert client.get("/api/groups/999/insights").status_code == 404


def test_existing_app_db_gets_the_seeded_column(tmp_path):
    """An app.db made before X1 (no settle_ups.seeded) keeps working."""
    path = tmp_path / "old.db"
    store.init_db(path)
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE settle_ups DROP COLUMN seeded")
    conn.close()
    store.init_db(path)
    columns = [r[1] for r in rows(path, "PRAGMA table_info(settle_ups)")]
    assert "seeded" in columns
