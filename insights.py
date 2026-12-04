"""Group insights and awards (X1): a pure function over a group's history.

No database, no Flask: `compute(group)` takes plain data and returns a dict, so
it is tested directly against hand-worked fixtures.

Money stays with split.py. Every amount here is either a receipt total
(split.receipt_total) or a share split.py computed, added up as whole cents.
Two things divide, and neither rounds money:
- average tip is a ratio (tip / pre-discount item subtotal), rounded to 0.1%;
- Big Appetite ranks by an exact average (a Fraction) and shows a total and a
  count, never a rounded average amount.

Input:
    {"members": [name, ...],
     "outings": [{"id", "title", "date", "event"}, ...],   # event: split.py format
     "settle_ups": [{"id", "created_at", "outing_ids", "seeded"}, ...]}
"""

from fractions import Fraction

import split

MIN_OUTINGS_FOR_AWARDS = 2


def compute(group):
    outings = group["outings"]
    events = {o["id"]: o["event"] for o in outings}
    people = sorted(set(group["members"]) | {n for e in events.values() for n in event_people(e)})

    spend = {name: 0 for name in people}
    attended = {name: 0 for name in people}
    fronted = {name: 0 for name in people}
    for event in events.values():
        for name, cents in split.compute_shares(event).items():
            spend[name] += cents
        for name in eaters(event):
            attended[name] += 1
        for name in {r["payer"] for r in event["receipts"]}:
            fronted[name] += 1

    netting = netting_summary(group["settle_ups"], events)
    return {
        "outing_count": len(outings),
        "total_spent_cents": sum(split.receipt_total(r)
                                 for e in events.values() for r in e["receipts"]),
        "people": [{"name": name, "spend_cents": spend[name],
                    "outings_attended": attended[name], "outings_fronted": fronted[name]}
                   for name in people],
        "average_tip": average_tip(events.values()),
        "netting": netting,
        "awards": awards(outings, people, attended, fronted, netting),
    }


# --- who was there --------------------------------------------------------------

def event_people(event):
    """Everyone in an event: payers and everyone sharing anything."""
    return eaters(event) | {r["payer"] for r in event["receipts"]}


def eaters(event):
    """The people who had something: on an item or an even split. Paying the
    bill alone doesn't count as being at the outing."""
    names = set()
    for r in event["receipts"]:
        if "items" in r:
            for item in r["items"]:
                names.update(item["shared_by"])
        else:
            names.update(r["split_evenly_among"])
    return names


def itemized(events):
    return [r for e in events for r in e["receipts"] if "items" in r]


# --- tip and netting ----------------------------------------------------------------

def average_tip(events):
    """Mean tip % over the itemized receipts that have a tip, each as tip /
    item subtotal before discounts (how restaurants tip; decision 99). Even
    splits have no tip. Returns tenths of a percent, rounded half up, or None."""
    rates = []
    for r in itemized(events):
        base = sum(item["price_cents"] for item in r["items"] if item["price_cents"] > 0)
        if r["tip_cents"] > 0 and base > 0:
            rates.append(Fraction(r["tip_cents"], base))
    if not rates:
        return None
    mean = sum(rates) / len(rates)
    return {"tenths_of_percent": half_up(mean * 1000), "receipt_count": len(rates)}


def half_up(value):
    """Round a non-negative Fraction to the nearest integer, halves up."""
    return int(value + Fraction(1, 2))


def netting_summary(settle_ups, events):
    """Payments each settle-up saved by netting its outings together, using
    split.netting_counts (the same count the hub shows)."""
    rows = []
    for s in settle_ups:
        separate, netted = split.netting_counts([events[i] for i in s["outing_ids"]])
        rows.append({"id": s["id"], "created_at": s["created_at"],
                     "seeded": bool(s.get("seeded")), "outing_count": len(s["outing_ids"]),
                     "separate": separate, "netted": netted, "saved": separate - netted})
    separate = sum(r["separate"] for r in rows)
    netted = sum(r["netted"] for r in rows)
    return {"settle_ups": rows, "separate": separate, "netted": netted,
            "saved": separate - netted}


# --- awards -----------------------------------------------------------------------

def awards(outings, people, attended, fronted, netting):
    """Playful and kind; none about owing money. Only with 2 or more outings.
    An award nobody earned (best value 0) is left out. Ties are co-winners,
    listed alphabetically."""
    n = len(outings)
    if n < MIN_OUTINGS_FOR_AWARDS:
        return []
    events = [o["event"] for o in outings]
    result = []

    def add(key, title, emoji, scores, why):
        best = max(scores.values(), default=0)
        if best > 0:
            winners = sorted(name for name, score in scores.items() if score == best)
            result.append({"key": key, "title": title, "emoji": emoji,
                           "winners": winners, "why": why(winners)})

    add("card_down", "Card Down", "💳", fronted,
        lambda w: f"fronted {fronted[w[0]]} of {n} outings")
    add("always_there", "Always There", "🙌", attended,
        lambda w: f"came to {attended[w[0]]} of {n} outings")

    appetite = itemized_shares(events)
    average = {name: Fraction(sum(s), len(s)) for name, s in appetite.items()}
    add("big_appetite", "Big Appetite", "🍜", average,
        lambda w: f"{dollars(sum(appetite[w[0]]))} across "
                  f"{plural(len(appetite[w[0]]), 'itemized receipt')}")

    shared = shared_item_counts(events, people)
    add("sharing_is_caring", "Sharing Is Caring", "🤝", shared,
        lambda w: f"shared {plural(shared[w[0]], 'item')} with others")

    if netting["saved"] > 0:
        count = len(netting["settle_ups"])
        result.append({
            "key": "netting_hero", "title": "Netting Hero", "emoji": "🦸", "winners": [],
            "why": f"netting saved {plural(netting['saved'], 'payment')} "
                   f"({netting['separate']} → {netting['netted']}) across "
                   f"{plural(count, 'settle-up')}"})
    return result


def itemized_shares(events):
    """{name: [cents, ...]}: each person's split.py share of every itemized
    receipt they had something on, each receipt split on its own."""
    shares = {}
    for r in itemized(events):
        on = {n for item in r["items"] for n in item["shared_by"]}
        for name, cents in split.compute_shares({"receipts": [r]}).items():
            if name in on:
                shares.setdefault(name, []).append(cents)
    return shares


def shared_item_counts(events, people):
    """Item lines with a positive price and 2 or more sharers, per person.
    Discounts and even splits aren't shared items."""
    counts = {name: 0 for name in people}
    for r in itemized(events):
        for item in r["items"]:
            if item["price_cents"] > 0 and len(item["shared_by"]) >= 2:
                for name in item["shared_by"]:
                    counts[name] += 1
    return counts


def dollars(cents):
    """Display only: whole cents as $D.CC, integer arithmetic, no rounding."""
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def plural(count, word):
    return f"{count} {word}" if count == 1 else f"{count} {word}s"
