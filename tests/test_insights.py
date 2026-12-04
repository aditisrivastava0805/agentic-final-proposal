"""insights.py (X1): a pure function, tested without Flask against the owner's
hand-worked group fixture and the hand-worked Roommates history."""

import json
from pathlib import Path

import insights
import split

GROUPS = Path(__file__).resolve().parent / "fixtures" / "groups"
TWO = json.loads((GROUPS / "group_two_outings.json").read_text())
ROOMMATES = json.loads((GROUPS / "roommates_history.json").read_text())


def history(fixture, settle_ups):
    """insights.compute's input from a group fixture. settle_ups: lists of
    outing indexes."""
    outings = [{"id": n, "title": o["title"], "date": o.get("date"),
                "event": {"receipts": o["receipts"]}}
               for n, o in enumerate(fixture["outings"])]
    members = sorted({n for o in outings for n in insights.event_people(o["event"])})
    return {"members": members, "outings": outings,
            "settle_ups": [{"id": k, "created_at": f"2026-01-0{k}", "outing_ids": ids}
                           for k, ids in enumerate(settle_ups, start=1)]}


def award(result, key):
    return next(a for a in result["awards"] if a["key"] == key)


# --- the owner's two-outing fixture ------------------------------------------

def two_outings():
    return insights.compute(history(TWO, [[0, 1]]))


def test_two_outings_card_down_is_a_tie_between_alex_and_casey():
    a = award(two_outings(), "card_down")
    assert a["winners"] == ["Alex", "Casey"]
    assert a["why"] == "fronted 1 of 2 outings"


def test_two_outings_always_there_is_alex_casey_and_drew():
    a = award(two_outings(), "always_there")
    assert a["winners"] == ["Alex", "Casey", "Drew"]
    assert a["why"] == "came to 2 of 2 outings"


def test_two_outings_netting_saved_two_payments():
    netting = two_outings()["netting"]
    assert (netting["separate"], netting["netted"], netting["saved"]) == (8, 6, 2)
    assert netting["separate"] == TWO["expected"]["payments_if_settled_separately_count"]
    assert netting["netted"] == len(TWO["expected"]["payments"])
    assert [(s["separate"], s["netted"], s["saved"]) for s in netting["settle_ups"]] == [(8, 6, 2)]
    hero = award(two_outings(), "netting_hero")
    assert hero["winners"] == []
    assert hero["why"] == "netting saved 2 payments (8 → 6) across 1 settle-up"


def test_two_outings_spend_matches_the_known_shares():
    result = two_outings()
    assert {p["name"]: p["spend_cents"] for p in result["people"]} == \
        TWO["expected"]["shares_cents"]
    assert result["total_spent_cents"] == 13166 + 3600


def test_two_outings_average_tip_uses_the_pre_discount_subtotal():
    # Sushi: tip 2340 / 11700 before the BOGO discount = 20.0%. Tacos (even) has no tip.
    assert two_outings()["average_tip"] == {"tenths_of_percent": 200, "receipt_count": 1}


def test_two_outings_big_appetite_and_sharing():
    result = two_outings()
    big = award(result, "big_appetite")
    assert big["winners"] == ["Casey"]
    assert big["why"] == "$31.16 across 1 itemized receipt"
    sharing = award(result, "sharing_is_caring")
    assert sharing["winners"] == ["Emery", "Finley"]
    assert sharing["why"] == "shared 2 items with others"


def test_award_order_is_fixed():
    assert [a["key"] for a in two_outings()["awards"]] == [
        "card_down", "always_there", "big_appetite", "sharing_is_caring", "netting_hero"]


# --- the Roommates history ------------------------------------------------------

def roommates():
    return insights.compute(history(ROOMMATES, [s["outings"] for s in ROOMMATES["settle_ups"]]))


def test_roommates_totals_and_people():
    result, expected = roommates(), ROOMMATES["expected"]
    assert result["outing_count"] == 9
    assert result["total_spent_cents"] == expected["total_spent_cents"]
    by = {p["name"]: p for p in result["people"]}
    assert {n: p["spend_cents"] for n, p in by.items()} == expected["spend_cents"]
    assert {n: p["outings_attended"] for n, p in by.items()} == expected["outings_attended"]
    assert {n: p["outings_fronted"] for n, p in by.items()} == expected["outings_fronted"]


def test_roommates_outing_totals():
    totals = [sum(split.receipt_total(r) for r in o["receipts"]) for o in ROOMMATES["outings"]]
    assert totals == ROOMMATES["expected"]["outing_totals_cents"]


def test_roommates_average_tip():
    # (918/5400 + 1560/8600 + 1080/6000) / 3 = 17.71...% -> 17.7%
    assert roommates()["average_tip"] == {
        "tenths_of_percent": ROOMMATES["expected"]["average_tip_tenths_of_percent"],
        "receipt_count": ROOMMATES["expected"]["tipped_receipt_count"]}


def test_roommates_netting():
    netting, expected = roommates()["netting"], ROOMMATES["expected"]
    assert [{k: s[k] for k in ("separate", "netted", "saved")} for s in netting["settle_ups"]] \
        == expected["netting"]
    assert {k: netting[k] for k in ("separate", "netted", "saved")} == expected["netting_total"]


def test_roommates_awards():
    assert [{k: a[k] for k in ("key", "winners", "why")} for a in roommates()["awards"]] == \
        ROOMMATES["expected"]["awards"]


# --- rules ----------------------------------------------------------------------

def test_one_outing_group_has_no_awards():
    result = insights.compute(history({"outings": TWO["outings"][:1]}, []))
    assert result["outing_count"] == 1
    assert result["awards"] == []
    # The rest of the insights still show.
    assert result["total_spent_cents"] == 13166
    assert result["netting"] == {"settle_ups": [], "separate": 0, "netted": 0, "saved": 0}


def test_no_outings():
    result = insights.compute({"members": ["Alex"], "outings": [], "settle_ups": []})
    assert result["total_spent_cents"] == 0
    assert result["average_tip"] is None
    assert result["awards"] == []
    assert result["people"] == [{"name": "Alex", "spend_cents": 0,
                                 "outings_attended": 0, "outings_fronted": 0}]


def test_no_saving_means_no_netting_hero_and_no_tip_means_none():
    even = {"outings": [
        {"title": "a", "receipts": [{"id": "a", "payer": "Alex", "total_cents": 1000,
                                     "split_evenly_among": ["Alex", "Bob"]}]},
        {"title": "b", "receipts": [{"id": "b", "payer": "Alex", "total_cents": 2000,
                                     "split_evenly_among": ["Alex", "Bob"]}]}]}
    # No settle-up yet: nothing saved, so no Netting Hero. Settled together,
    # Bob's two requests to Alex would net into one.
    result = insights.compute(history(even, []))
    assert result["netting"]["saved"] == 0
    assert [a["key"] for a in result["awards"]] == ["card_down", "always_there"]
    assert insights.compute(history(even, [[0, 1]]))["netting"]["saved"] == 1
    assert result["average_tip"] is None


def test_paying_without_eating_is_fronting_not_attending():
    fixture = {"outings": [
        {"title": "a", "receipts": [{"id": "a", "payer": "Alex", "total_cents": 1000,
                                     "split_evenly_among": ["Bob"]}]},
        {"title": "b", "receipts": [{"id": "b", "payer": "Bob", "total_cents": 1000,
                                     "split_evenly_among": ["Bob", "Cam"]}]}]}
    result = insights.compute(history(fixture, []))
    by = {p["name"]: p for p in result["people"]}
    assert (by["Alex"]["outings_fronted"], by["Alex"]["outings_attended"]) == (1, 0)
    assert award(result, "always_there")["winners"] == ["Bob"]


# --- split.netting_counts ---------------------------------------------------------

def test_netting_counts():
    events = [{"receipts": o["receipts"]} for o in TWO["outings"]]
    assert split.netting_counts(events) == (8, 6)
    assert split.netting_counts(events[:1]) == (6, 6)
    assert split.netting_counts([]) == (0, 0)
