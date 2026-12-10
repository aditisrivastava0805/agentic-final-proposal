"""Copy-to-group-chat summaries (S-C, decisions 129, 130).

The owner checked the expected texts (tests/fixtures/groups/
group_two_outings_summary.json); they use the group fixture's own amounts.
"""

import json

import summary
from test_app import FIXTURES, client, db_path, people_ids  # noqa: F401
from test_balances import GROUP_FIXTURE, post_group_fixture
from test_mark_paid import PAID_FIXTURE, mark, settled  # noqa: F401
from test_settle_up import approve, finish, make_app

SUMMARY = json.loads((FIXTURES / "groups" / "group_two_outings_summary.json").read_text())
EXPECTED = SUMMARY["expected"]
PAYMENTS = [(p["payer"], p["payee"], p["amount_cents"])
            for p in GROUP_FIXTURE["expected"]["payments"]]
PAID = [(payer, payee) in {(m["payer"], m["payee"]) for m in PAID_FIXTURE["marks"]}
        for payer, payee, _ in PAYMENTS]


# --- summary.py on its own ------------------------------------------------------

def test_hub_text_matches_the_owners_text():
    outings = [{"title": "Sushi night", "total_cents": 13166, "payers": ["Alex"]},
               {"title": "Late-night tacos", "total_cents": 3600, "payers": ["Casey"]}]
    assert summary.hub_text("Sushi crew", outings, PAYMENTS) == EXPECTED["hub"]


def test_settle_up_text_matches_the_owners_text():
    assert summary.settle_up_text("Sushi crew", PAYMENTS, PAID) == EXPECTED["settle_up"]
    assert summary.settle_up_text("Sushi crew", PAYMENTS, [True] * 6) == \
        EXPECTED["settle_up_all_paid"]


def test_edge_wording():
    assert summary.names_list(["Alex", "Casey"]) == "Alex and Casey"
    assert summary.names_list(["Alex", "Blair", "Casey"]) == "Alex, Blair and Casey"
    one = [{"title": "Brunch", "total_cents": 123456, "payers": ["Alex", "Casey"]}]
    assert summary.hub_text("G", one, [("Bob", "Alex", 100)]) == (
        "G: 1 open outing, $1,234.56 in all\n- Brunch: $1,234.56, paid by Alex and Casey\n\n"
        "To settle up (1 payment):\n- Bob pays Alex $1.00")
    assert summary.hub_text("G", one, []).endswith("Everyone's even: no payments needed.")
    assert summary.hub_text("G", [], []) == "G: no open outings. All square for now."
    assert summary.settle_up_text("G", [], []) == \
        "G settle-up: nothing to pay, everyone was already even."
    assert summary.settle_up_text("G", PAYMENTS[:1], [False], sending=True) == \
        "G settle-up: still sending requests\n- Blair pays Alex $28.53"


# --- through the API -------------------------------------------------------------

def test_group_summary_through_the_api(client):
    gid = post_group_fixture(client)
    response = client.get(f"/api/groups/{gid}/summary")
    assert response.status_code == 200
    assert response.get_json() == {"text": EXPECTED["hub"]}


def test_settle_up_summary_through_the_api(settled):
    client, _gid, sid = settled
    for m in PAID_FIXTURE["marks"]:
        assert mark(client, sid, m["payer"], m["payee"], m["marked_by"]).status_code == 200
    response = client.get(f"/api/settle-ups/{sid}/summary")
    assert response.status_code == 200
    assert response.get_json() == {"text": EXPECTED["settle_up"]}
    for payer, payee in (("Drew", "Alex"), ("Finley", "Alex")):
        assert mark(client, sid, payer, payee, "Alex").status_code == 200
    assert client.get(f"/api/settle-ups/{sid}/summary").get_json() == \
        {"text": EXPECTED["settle_up_all_paid"]}


def test_summaries_are_read_only_and_404_when_missing(client):
    assert client.get("/api/groups/999/summary").status_code == 404
    assert client.get("/api/settle-ups/999/summary").status_code == 404
