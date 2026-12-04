"""Split engine: an event (shared receipts) in, the fewest settling payments out.

Pure functions: no database, no HTTP. All money is integer cents. Fractions are
used only for the exact intermediate math; every number that leaves this module
is an int.

Pipeline:
  load_event      read and validate the event file
  compute_shares  what each person owes in total, exact, rounded once to cents
  balances        what each person paid minus their share (sums to zero)
  settle          the exact minimum number of payments that zero every balance
  split           all of the above: event -> [(payer, payee, amount_cents), ...]

netting_counts (separate vs netted payment counts) is for the app's hub and
insights. settle_greedy is kept only as a baseline for tests.
"""

import json
import math
from fractions import Fraction

MAX_PEOPLE = 10

ITEMIZED_KEYS = {"id", "payer", "items", "tax_cents", "tip_cents"}
EVEN_KEYS = {"id", "payer", "total_cents", "split_evenly_among"}
ITEM_KEYS = {"name", "price_cents", "shared_by"}


class InvalidEvent(Exception):
    pass


def is_cents(value):
    # bool is a subclass of int in Python, so exclude it explicitly.
    return isinstance(value, int) and not isinstance(value, bool)


def is_name(value):
    return isinstance(value, str) and value != ""


def check_names(names, where):
    if not isinstance(names, list) or not names:
        raise InvalidEvent(f"{where}: must be a non-empty list of names")
    if not all(is_name(n) for n in names):
        raise InvalidEvent(f"{where}: names must be non-empty strings")
    if len(set(names)) != len(names):
        raise InvalidEvent(f"{where}: a name is listed twice")


def check_receipt(receipt, number):
    """Check one receipt's shape. Returns a label for error messages."""
    if not isinstance(receipt, dict):
        raise InvalidEvent(f"receipt {number}: must be an object")
    label = f"receipt {receipt['id']!r}" if is_name(receipt.get("id")) else f"receipt {number}"
    keys = set(receipt)
    if keys != ITEMIZED_KEYS and keys != EVEN_KEYS:
        raise InvalidEvent(
            f"{label}: must have exactly {sorted(ITEMIZED_KEYS)} (itemized)"
            f" or {sorted(EVEN_KEYS)} (split evenly)"
        )
    if not is_name(receipt["id"]):
        raise InvalidEvent(f"receipt {number}: id must be a non-empty string")
    if not is_name(receipt["payer"]):
        raise InvalidEvent(f"{label}: payer must be a non-empty string")

    if keys == EVEN_KEYS:
        if not is_cents(receipt["total_cents"]) or receipt["total_cents"] <= 0:
            raise InvalidEvent(f"{label}: total_cents must be a positive integer")
        check_names(receipt["split_evenly_among"], f"{label} split_evenly_among")
        return label

    for field in ("tax_cents", "tip_cents"):
        if not is_cents(receipt[field]) or receipt[field] < 0:
            raise InvalidEvent(f"{label}: {field} must be a non-negative integer")
    items = receipt["items"]
    if not isinstance(items, list) or not items:
        raise InvalidEvent(f"{label}: items must be a non-empty list")
    for i, item in enumerate(items, start=1):
        if not isinstance(item, dict) or set(item) != ITEM_KEYS:
            raise InvalidEvent(f"{label} item {i}: must have exactly name, price_cents, shared_by")
        if not is_name(item["name"]):
            raise InvalidEvent(f"{label} item {i}: name must be a non-empty string")
        # Negative prices are allowed: that is how a discount is written.
        if not is_cents(item["price_cents"]):
            raise InvalidEvent(f"{label} item {i}: price_cents must be an integer")
        check_names(item["shared_by"], f"{label} item {i} shared_by")
    return label


def load_event(path):
    """Read and validate an event file. Raises InvalidEvent; returns the event dict."""
    try:
        with open(path) as f:
            event = json.load(f)
    except (OSError, ValueError) as error:
        raise InvalidEvent(f"cannot read {path}: {error}")
    validate(event)
    return event


def validate(event):
    if not isinstance(event, dict) or set(event) not in ({"receipts"}, {"receipts", "description"}):
        raise InvalidEvent('event must be an object with "receipts" and optionally "description"')
    if not isinstance(event.get("description", ""), str):
        raise InvalidEvent("description must be a string")
    receipts = event["receipts"]
    if not isinstance(receipts, list) or not receipts:
        raise InvalidEvent("receipts must be a non-empty list")
    ids = set()
    for number, receipt in enumerate(receipts, start=1):
        label = check_receipt(receipt, number)
        if receipt["id"] in ids:
            raise InvalidEvent(f"{label}: duplicate receipt id")
        ids.add(receipt["id"])
    # The amounts are checked by doing the math: a zero or negative subtotal
    # only shows up once the items are added up.
    people = exact_shares(event)
    if len(people) > MAX_PEOPLE:
        raise InvalidEvent(
            f"{len(people)} people in the event; at most {MAX_PEOPLE} are supported"
            " (exact-minimum settlement is exponential in group size)"
        )


def receipt_total(receipt):
    if "total_cents" in receipt:
        return receipt["total_cents"]
    items = sum(item["price_cents"] for item in receipt["items"])
    return items + receipt["tax_cents"] + receipt["tip_cents"]


def exact_shares(event):
    """Each person's exact share of the whole event, as Fractions (not rounded).

    Everyone who appears, payers included, gets an entry, possibly 0.
    """
    shares = {}
    for receipt in event["receipts"]:
        shares.setdefault(receipt["payer"], Fraction(0))
        if "total_cents" in receipt:
            people = receipt["split_evenly_among"]
            for person in people:
                shares[person] = shares.get(person, 0) + Fraction(receipt["total_cents"], len(people))
            continue

        # Post-discount item subtotal per person: each item split evenly among its sharers.
        subtotal = {}
        for item in receipt["items"]:
            people = item["shared_by"]
            for person in people:
                subtotal[person] = subtotal.get(person, 0) + Fraction(item["price_cents"], len(people))
        receipt_subtotal = sum(subtotal.values())
        label = f"receipt {receipt['id']!r}"
        if receipt_subtotal <= 0:
            raise InvalidEvent(f"{label}: item subtotal must be positive")
        for person, amount in subtotal.items():
            if amount < 0:
                raise InvalidEvent(
                    f"{label}: {person}'s item subtotal is negative after discounts"
                )
        # Tax and tip follow each person's share of the subtotal.
        extra = receipt["tax_cents"] + receipt["tip_cents"]
        for person, amount in subtotal.items():
            shares[person] = shares.get(person, 0) + amount + extra * amount / receipt_subtotal
    return shares


def compute_shares(event):
    """Each person's share in whole cents, adding up exactly to the event total.

    Round once, over the whole event (largest remainder): floor every exact
    share, then hand the leftover cents out one each to the largest fractional
    parts, ties going to the alphabetically first name.
    """
    exact = exact_shares(event)
    total = sum(receipt_total(r) for r in event["receipts"])
    shares = {person: math.floor(amount) for person, amount in exact.items()}
    leftover = total - sum(shares.values())
    by_remainder = sorted(exact, key=lambda p: (-(exact[p] - shares[p]), p))
    for person in by_remainder[:leftover]:
        shares[person] += 1
    return dict(sorted(shares.items()))


def balances(event, shares):
    """Paid minus owed, per person. Positive: is owed money. Negative: owes money."""
    paid = {person: 0 for person in shares}
    for receipt in event["receipts"]:
        paid[receipt["payer"]] += receipt_total(receipt)
    return {person: paid[person] - shares[person] for person in sorted(shares)}


def settle_greedy(balances):
    """Baseline: the largest debtor pays the largest creditor, until all are zero.

    Ties go to the alphabetically first name. Often optimal, not always.
    """
    left = {person: amount for person, amount in balances.items() if amount != 0}
    payments = []
    while left:
        debtor = min(left, key=lambda p: (left[p], p))
        creditor = min(left, key=lambda p: (-left[p], p))
        amount = min(-left[debtor], left[creditor])
        payments.append((debtor, creditor, amount))
        for person, change in ((debtor, amount), (creditor, -amount)):
            left[person] += change
            if left[person] == 0:
                del left[person]
    return sorted(payments)


def settle(balances):
    """The exact minimum number of payments that brings every balance to zero.

    Why this works: if the people with a nonzero balance can be split into k
    groups that each add up to zero, each group of m people settles among
    itself with m - 1 payments, so n people need n - k payments in total.
    Fewer payments means more groups, so we look for the largest number of
    zero-sum groups. That search tries subsets of people, which is why group
    size is capped (2**10 = 1024 subsets at most).

    Determinism (decision 35): names are sorted, subsets are tried in a fixed
    order, the first best split wins, and payments come out sorted.
    """
    names = sorted(p for p, amount in balances.items() if amount != 0)
    n = len(names)
    full = (1 << n) - 1
    total = [0] * (full + 1)
    for mask in range(1, full + 1):
        low = mask & -mask
        total[mask] = total[mask ^ low] + balances[names[low.bit_length() - 1]]

    # groups[mask]: most zero-sum groups that `mask` splits into (masks that sum
    # to zero only). first[mask]: the group holding mask's lowest person in that split.
    groups = {0: 0}
    first = {}
    for mask in range(1, full + 1):
        if total[mask] != 0:
            continue
        low = mask & -mask
        rest = mask ^ low
        sub = rest
        while True:
            group = sub | low
            if total[group] == 0 and groups[mask ^ group] + 1 > groups.get(mask, 0):
                groups[mask] = groups[mask ^ group] + 1
                first[mask] = group
            if sub == 0:
                break
            sub = (sub - 1) & rest

    payments = []
    mask = full
    while mask:
        group = first[mask]
        members = {names[i]: balances[names[i]] for i in range(n) if group >> i & 1}
        # A group that cannot be split further: greedy settles it with m - 1 payments.
        payments += settle_greedy(members)
        mask ^= group
    return sorted(payments)


def split(event):
    """Event in, payment list out: [(payer, payee, amount_cents), ...]."""
    shares = compute_shares(event)
    return settle(balances(event, shares))


def netting_counts(events):
    """(separate, netted): how many payments settling each event on its own
    would take in total, and how many settling them all as one event takes.

    Counting only, with split() as is: the netted count is split() on one event
    holding every receipt (receipt ids must be unique across the events).
    """
    separate = sum(len(split(event)) for event in events)
    receipts = [r for event in events for r in event["receipts"]]
    netted = len(split({"receipts": receipts})) if receipts else 0
    return separate, netted
