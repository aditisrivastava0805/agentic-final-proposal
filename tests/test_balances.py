"""Running group balances and Home (phase 2, W2), using Flask's test client.

The owner's hand-worked group fixture (tests/fixtures/groups/) is the source of
truth: both outings entered through the API must give exactly its shares,
balances and payments.
"""

import json

import pytest

from test_app import (FIXTURES, api_receipt, client, db_path, group_id,  # noqa: F401
                      load_fixture, people_ids, post_fixture)

GROUP_FIXTURE = json.loads((FIXTURES / "groups" / "group_two_outings.json").read_text())


def post_group_fixture(client, outings=GROUP_FIXTURE["outings"]):
    ids = people_ids(client)
    gid = group_id(client, "Sushi crew")
    for outing in outings:
        body = {"title": outing["title"],
                "receipts": [api_receipt(r, ids) for r in outing["receipts"]]}
        assert client.post(f"/api/groups/{gid}/outings", json=body).status_code == 201
    return gid


def get_balances(client, gid):
    response = client.get(f"/api/groups/{gid}/balances")
    assert response.status_code == 200
    return response.get_json()


def by_name(view, field):
    """{name: field} for the people who appear in an outing (non-zero share)."""
    return {p["name"]: p[field] for p in view["people"] if p["share_cents"] or p["paid_cents"]}


def payment_names(view):
    return [{"payer": p["payer"]["name"], "payee": p["payee"]["name"],
             "amount_cents": p["amount_cents"]} for p in view["payments"]]


def home(client, name):
    response = client.get(f"/api/people/{people_ids(client)[name]}/groups")
    assert response.status_code == 200
    return {g["name"]: g for g in response.get_json()}


# --- the owner's group fixture --------------------------------------------------

def test_group_fixture_through_api_gives_exact_balances_and_payments(client):
    gid = post_group_fixture(client)
    view = get_balances(client, gid)
    expected = GROUP_FIXTURE["expected"]
    assert view["unsettled_outing_count"] == 2
    assert by_name(view, "share_cents") == expected["shares_cents"]
    assert by_name(view, "balance_cents") == expected["balances_cents"]
    assert payment_names(view) == expected["payments"]
    assert view["payments_if_settled_separately_count"] == \
        expected["payments_if_settled_separately_count"]


def test_group_fixture_invariants(client):
    view = get_balances(client, post_group_fixture(client))
    balances = {p["name"]: p["balance_cents"] for p in view["people"]}
    assert sum(balances.values()) == 0
    for p in view["people"]:
        assert p["balance_cents"] == p["paid_cents"] - p["share_cents"]
    for pay in view["payments"]:
        balances[pay["payer"]["name"]] += pay["amount_cents"]
        balances[pay["payee"]["name"]] -= pay["amount_cents"]
    assert set(balances.values()) == {0}


def test_balances_recompute_when_an_outing_is_added(client):
    sushi, tacos = GROUP_FIXTURE["outings"]
    gid = post_group_fixture(client, [sushi])
    alone = load_fixture("sushi_dinner")["expected"]
    view = get_balances(client, gid)
    assert view["unsettled_outing_count"] == 1
    assert by_name(view, "share_cents") == alone["shares_cents"]
    assert payment_names(view) == alone["payments"]

    post_group_fixture(client, [tacos])
    view = get_balances(client, gid)
    assert by_name(view, "balance_cents") == GROUP_FIXTURE["expected"]["balances_cents"]
    assert payment_names(view) == GROUP_FIXTURE["expected"]["payments"]


def test_balances_cover_only_this_group(client):
    gid = post_group_fixture(client)
    post_fixture(client, "simple_dinner")  # Pizza night, Alex among them
    view = get_balances(client, gid)
    assert by_name(view, "balance_cents") == GROUP_FIXTURE["expected"]["balances_cents"]


def test_reading_balances_is_deterministic(client):
    gid = post_group_fixture(client)
    first = client.get(f"/api/groups/{gid}/balances").data
    assert client.get(f"/api/groups/{gid}/balances").data == first


# --- empty groups and members in no outing --------------------------------------

def test_group_with_no_outings_is_all_zero(client):
    gid = group_id(client, "Weekend trip")
    view = get_balances(client, gid)
    assert view["unsettled_outing_count"] == 0
    assert view["payments"] == []
    assert view["payments_if_settled_separately_count"] == 0
    assert [p["name"] for p in view["people"]] == ["Alex", "Harper", "Indy", "Jordan"]
    assert {(p["share_cents"], p["paid_cents"], p["balance_cents"]) for p in view["people"]} \
        == {(0, 0, 0)}


def test_member_in_no_outing_is_listed_with_zeros(client):
    gid = post_group_fixture(client, [GROUP_FIXTURE["outings"][1]])  # tacos: Alex, Casey, Drew
    view = {p["name"]: p for p in get_balances(client, gid)["people"]}
    assert set(view) == {"Alex", "Blair", "Casey", "Drew", "Emery", "Finley", "Gray"}
    assert (view["Blair"]["share_cents"], view["Blair"]["paid_cents"],
            view["Blair"]["balance_cents"]) == (0, 0, 0)
    assert view["Casey"]["balance_cents"] == 2400


def test_unknown_group_balances_is_404(client):
    response = client.get("/api/groups/999/balances")
    assert response.status_code == 404
    assert response.get_json() == {"error": "No such group"}


# --- Home: the viewer's groups --------------------------------------------------

def test_home_shows_each_viewers_net_balance(client):
    post_group_fixture(client)
    expected = GROUP_FIXTURE["expected"]["balances_cents"]
    for name in ("Alex", "Casey", "Blair"):
        assert home(client, name)["Sushi crew"]["balance_cents"] == expected[name]
    assert home(client, "Alex")["Sushi crew"]["outing_count"] == 2


def test_home_lists_only_the_viewers_groups(client):
    assert set(home(client, "Alex")) == {"Sushi crew", "Weekend trip", "Pizza night"}
    assert set(home(client, "Harper")) == {"Weekend trip"}
    assert set(home(client, "Blair")) == {"Sushi crew"}


def test_home_for_a_group_with_no_outings(client):
    [group] = home(client, "Harper").values()
    assert (group["balance_cents"], group["outing_count"]) == (0, 0)
    assert [m["name"] for m in group["members"]] == ["Alex", "Harper", "Indy", "Jordan"]


def test_home_for_unknown_person_is_404(client):
    response = client.get("/api/people/999/groups")
    assert response.status_code == 404
    assert response.get_json() == {"error": "No such person"}
