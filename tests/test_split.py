"""Split engine tests: the owner's hand-worked fixtures, the engine invariants,
the greedy baseline, and validation.

These call split.py directly; the engine is a pure function, no processes needed.
"""

import copy
import json
import random
from pathlib import Path

import pytest

import split

FIXTURES = sorted((Path(__file__).parent / "fixtures").glob("*.json"))


def load_fixture(name):
    return json.loads((Path(__file__).parent / "fixtures" / name).read_text())


def as_tuples(payments):
    return [(p["payer"], p["payee"], p["amount_cents"]) for p in payments]


def event_total(event):
    return sum(split.receipt_total(r) for r in event["receipts"])


def apply(balances, payments):
    """Balances after the payments are made."""
    after = dict(balances)
    for payer, payee, amount in payments:
        after[payer] += amount
        after[payee] -= amount
    return after


# --- The owner's fixtures -----------------------------------------------------

@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_fixture_shares_match(path):
    fixture = json.loads(path.read_text())
    split.validate(fixture["input"])
    assert split.compute_shares(fixture["input"]) == fixture["expected"]["shares_cents"]


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_fixture_payments_match(path):
    fixture = json.loads(path.read_text())
    assert split.split(fixture["input"]) == as_tuples(fixture["expected"]["payments"])


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_fixture_invariants(path):
    event = json.loads(path.read_text())["input"]
    shares = split.compute_shares(event)
    balances = split.balances(event, shares)
    payments = split.split(event)

    assert all(type(v) is int for v in shares.values())
    assert all(type(a) is int and a > 0 for _, _, a in payments)
    assert sum(shares.values()) == event_total(event)  # every cent accounted for
    assert sum(balances.values()) == 0
    assert set(apply(balances, payments).values()) == {0}  # everyone settled


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_same_event_gives_byte_identical_output(path):
    """Decision 11 depends on this: a resume re-splits and compares."""
    event = json.loads(path.read_text())["input"]
    first = json.dumps(split.split(copy.deepcopy(event)))
    second = json.dumps(split.split(copy.deepcopy(event)))
    assert first == second


def test_greedy_uses_more_payments_than_the_minimum():
    fixture = load_fixture("greedy_loses.json")
    event = fixture["input"]
    balances = split.balances(event, split.compute_shares(event))

    greedy = split.settle_greedy(balances)
    exact = split.settle(balances)

    assert len(greedy) == fixture["expected"]["greedy_baseline_payment_count"] == 4
    assert len(exact) == 3
    assert set(apply(balances, greedy).values()) == {0}  # greedy is valid, just longer


def test_leftover_cent_tie_goes_alphabetically():
    # Bob and Cam both have exactly half a cent left over; Bob comes first.
    shares = split.compute_shares(load_fixture("simple_dinner.json")["input"])
    assert (shares["Bob"], shares["Cam"]) == (2309, 1795)


def test_even_splits_are_rounded_once_across_the_event():
    # Rounding each receipt separately would give different cents; summing the
    # exact shares first leaves 2920.5 for Alex, Harper, Jordan and 804.5 for Indy.
    shares = split.compute_shares(load_fixture("outings_even_split.json")["input"])
    assert shares == {"Alex": 2921, "Harper": 2921, "Indy": 804, "Jordan": 2920}


def test_minimum_can_need_splitting_into_groups():
    # +5/-5 and +3/-3 settle as two separate pairs: 2 payments, not 3.
    balances = {"A": 500, "B": 300, "C": -500, "D": -300}
    assert split.settle(balances) == [("C", "A", 500), ("D", "B", 300)]


def test_everyone_settled_needs_no_payments():
    assert split.settle({"A": 0, "B": 0}) == []


# --- Exact minimum against an independent brute force -------------------------

def brute_force_minimum(amounts):
    """Fewest payments, by trying every way to cancel the first balance.

    A different algorithm from split.settle, so they can check each other.
    """
    amounts = [a for a in amounts if a != 0]
    if not amounts:
        return 0
    first, rest = amounts[0], amounts[1:]
    best = None
    for i, other in enumerate(rest):
        if (first > 0) != (other > 0):
            after = rest[:i] + [other + first] + rest[i + 1:]
            count = 1 + brute_force_minimum(after)
            best = count if best is None else min(best, count)
    return best


def random_event(rng):
    names = [f"P{i}" for i in range(rng.randint(2, 6))]
    receipts = []
    for r in range(rng.randint(1, 4)):
        if rng.random() < 0.5:
            receipts.append({
                "id": f"r{r}", "payer": rng.choice(names),
                "total_cents": rng.randint(1, 9999),
                "split_evenly_among": rng.sample(names, rng.randint(1, len(names))),
            })
        else:
            items = [
                {"name": f"i{i}", "price_cents": rng.randint(1, 5000),
                 "shared_by": rng.sample(names, rng.randint(1, len(names)))}
                for i in range(rng.randint(1, 4))
            ]
            receipts.append({
                "id": f"r{r}", "payer": rng.choice(names), "items": items,
                "tax_cents": rng.randint(0, 500), "tip_cents": rng.randint(0, 900),
            })
    return {"receipts": receipts}


def test_random_events_settle_with_the_exact_minimum():
    rng = random.Random(20261127)  # fixed seed: the same events every run
    for _ in range(300):
        event = random_event(rng)
        split.validate(event)
        shares = split.compute_shares(event)
        balances = split.balances(event, shares)
        payments = split.split(event)

        assert sum(shares.values()) == event_total(event)
        assert set(apply(balances, payments).values()) <= {0}
        assert len(payments) == brute_force_minimum(list(balances.values()))
        assert len(payments) <= len(split.settle_greedy(balances))


# --- Validation ---------------------------------------------------------------

def itemized(**changes):
    receipt = {
        "id": "dinner", "payer": "Alex",
        "items": [{"name": "pizza", "price_cents": 2400, "shared_by": ["Alex", "Bob"]}],
        "tax_cents": 0, "tip_cents": 0,
    }
    receipt.update(changes)
    return receipt


def even(**changes):
    receipt = {"id": "ride", "payer": "Alex", "total_cents": 1000,
               "split_evenly_among": ["Alex", "Bob"]}
    receipt.update(changes)
    return receipt


def item(price, shared_by):
    return {"name": "thing", "price_cents": price, "shared_by": shared_by}


@pytest.mark.parametrize(
    "event, message",
    [
        ({"receipts": [even(payer="P0", split_evenly_among=[f"P{i}" for i in range(11)])]},
         "11 people in the event; at most 10"),
        ({"receipts": [{**itemized(), "total_cents": 100}]}, "must have exactly"),
        ({"receipts": [{"id": "x", "payer": "Alex"}]}, "must have exactly"),
        ({"receipts": [itemized(items=[item(100, [])])]}, "non-empty list of names"),
        ({"receipts": [even(split_evenly_among=["Bob", "Bob"])]}, "listed twice"),
        ({"receipts": [itemized(items=[item(12.5, ["Bob"])])]}, "price_cents must be an integer"),
        ({"receipts": [itemized(tax_cents=True)]}, "tax_cents must be a non-negative integer"),
        ({"receipts": [itemized(tip_cents=-1)]}, "tip_cents must be a non-negative integer"),
        ({"receipts": [even(total_cents=0)]}, "total_cents must be a positive integer"),
        ({"receipts": [itemized(items=[item(500, ["Bob"]), item(-500, ["Bob"])])]},
         "item subtotal must be positive"),
        ({"receipts": [itemized(), itemized()]}, "duplicate receipt id"),
        ({"receipts": [itemized(id="")]}, "id must be a non-empty string"),
        ({"receipts": [itemized(payer="")]}, "payer must be a non-empty string"),
        ({"receipts": [itemized(items=[item(1000, ["Bob"]), item(-300, ["Alex"])])]},
         "Alex's item subtotal is negative after discounts"),
        ({"receipts": []}, "receipts must be a non-empty list"),
        ({"receipts": [itemized()], "note": "x"}, 'with "receipts" and optionally "description"'),
        ({"receipts": [itemized()], "description": 5}, "description must be a string"),
    ],
    ids=["eleven_people", "both_forms", "neither_form", "empty_sharers", "duplicate_sharer",
         "float_cents", "bool_cents", "negative_tip", "zero_total", "zero_subtotal",
         "duplicate_id", "empty_id", "empty_payer", "negative_person_subtotal",
         "no_receipts", "extra_top_level_key", "description_not_a_string"],
)
def test_invalid_events_are_rejected(event, message):
    with pytest.raises(split.InvalidEvent, match=message):
        split.validate(event)


def test_optional_description_is_allowed_and_ignored():
    plain = {"receipts": [itemized()]}
    described = {"description": "Friday dinner", "receipts": [itemized()]}
    split.validate(described)
    assert split.split(described) == split.split(plain)


def test_discount_within_a_persons_items_is_allowed():
    # Casey's BOGO in the sushi fixture: a negative item that keeps Casey above zero.
    event = {"receipts": [itemized(items=[item(1700, ["Bob"]), item(1700, ["Bob"]),
                                          item(-1700, ["Bob"])])]}
    split.validate(event)
    assert split.compute_shares(event) == {"Alex": 0, "Bob": 1700}


def test_load_event_rejects_unreadable_file(tmp_path):
    path = tmp_path / "event.json"
    path.write_text("not json")
    with pytest.raises(split.InvalidEvent, match="cannot read"):
        split.load_event(path)
