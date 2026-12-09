"""Turn a scanner's reply into a draft receipt plus warnings (X3).

Pure: a reply in, a result out. No files, no network, no database.

A scanner only copies what is printed, as text. Everything about money happens
here: text becomes integer cents (no floats), and the total is checked against
the printed one. A problem is flagged for the person to look at; it is never
corrected for them, and an amount that can't be read is left blank, not guessed.
"""

import re

import split

KINDS = ("item", "discount", "fee", "tax", "tip", "subtotal", "total")

REPLY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["merchant", "lines"],
    "properties": {
        "merchant": {"type": "string",
                     "description": "Name at the top; empty string if unreadable"},
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["kind", "name", "amount"],
                "properties": {
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "name": {"type": "string", "description": "As printed, including quantity"},
                    "amount": {"type": "string",
                               "description": "As printed, e.g. 12.50. Never calculate it."},
                },
            },
        },
    },
}

DEFAULT_LABEL = "Receipt"
SUMMARY = ("subtotal", "tax", "tip", "total")
DISCOUNT_TOTAL = re.compile(r"discount total|total discount", re.IGNORECASE)


class Rejected(Exception):
    """The reply isn't a usable receipt."""


# 12.50  $1,234.50  -5.00  - $5.00  $-5.00  5.00-  (5.00)
_AMOUNT = re.compile(
    r"(?P<minus>-\s*)?\$?\s*(?P<inner>-)?"
    r"(?P<whole>[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,9})\.(?P<cents>[0-9]{2})"
    r"(?P<after>\s*-)?")


def parse_amount(text):
    """Printed text -> integer cents, or None if it isn't clearly an amount."""
    s = text.strip().replace("−", "-")  # a typographic minus sign
    in_parens = s.startswith("(") and s.endswith(")")
    match = _AMOUNT.fullmatch(s[1:-1].strip() if in_parens else s)
    if not match:
        return None
    minuses = [in_parens, match["minus"], match["inner"], match["after"]]
    if sum(map(bool, minuses)) > 1:
        return None
    cents = int(match["whole"].replace(",", "") + match["cents"])
    return -cents if any(minuses) else cents


def checked_lines(reply):
    """The reply's lines, or Rejected. A model's reply is untrusted input, and
    it may change the capitalization of a kind."""
    if not isinstance(reply, dict) or set(reply) != {"merchant", "lines"}:
        raise Rejected("reply must have exactly merchant and lines")
    if not isinstance(reply["merchant"], str) or not isinstance(reply["lines"], list):
        raise Rejected("merchant must be text and lines a list")
    lines = []
    for line in reply["lines"]:
        if (not isinstance(line, dict) or set(line) != {"kind", "name", "amount"}
                or not all(isinstance(v, str) for v in line.values())
                or line["kind"].lower() not in KINDS):
            raise Rejected("a line has the wrong shape")
        lines.append({**line, "kind": line["kind"].lower()})
    if not any(line["kind"] == "item" for line in lines):
        raise Rejected("no items found")
    return lines


def check_reply(reply):
    """{"draft", "flags"} for a scanner's reply. Raises Rejected."""
    lines = checked_lines(reply)
    bad, negative = [], []
    amounts = {kind: [] for kind in KINDS}  # None where unreadable
    subtotals = []
    items = []
    for number, line in enumerate(lines, start=1):
        kind, cents = line["kind"], parse_amount(line["amount"])
        if cents is None:
            bad.append({"code": "bad_amount", "line": number})
        elif cents < 0 and kind in ("tax", "tip", "total"):
            negative.append({"code": "negative_amount", "line": number})
            cents = None
        if kind == "discount" and cents is not None:
            cents = -abs(cents)  # receipts print discounts with either sign
        amounts[kind].append(cents)
        if kind in ("item", "discount", "fee"):
            items.append({"name": line["name"].strip(), "price_cents": cents})
        # "Discount Total" adds up the discounts, so it says nothing about items.
        if kind == "subtotal" and not DISCOUNT_TOTAL.search(line["name"]):
            subtotals.append(cents)

    def added_up(kind):
        return None if None in amounts[kind] else sum(amounts[kind])

    draft = {
        "label": reply["merchant"].strip() or DEFAULT_LABEL,
        "items": items,
        "tax_cents": added_up("tax"),
        "tip_cents": added_up("tip"),
        "printed_total_cents": amounts["total"][-1] if amounts["total"] else None,
    }

    flags = []
    if not bad and not negative:  # otherwise a sum would be meaningless
        flags += mismatches(draft, amounts, subtotals)
    if not amounts["total"]:
        flags.append({"code": "missing_total"})
    if len({c for c in amounts["total"] if c is not None}) > 1:
        flags.append({"code": "multiple_totals"})
    # Food is listed above the subtotal, tax, tip and total. An item below them is
    # usually a summary line misread, which the sums can miss (decision 122).
    summary = [n for n, line in enumerate(lines, 1) if line["kind"] in SUMMARY]
    late = [n for n, line in enumerate(lines, 1)
            if line["kind"] == "item" and summary and n > summary[0]]
    if late:
        flags.append({"code": "item_after_summary", "line": late[0]})
    return {"draft": draft, "flags": flags + bad + negative}


def mismatches(draft, amounts, subtotals):
    """The two checks that the numbers add up. Every amount is readable here."""
    flags = []
    printed = draft["printed_total_cents"]
    computed = split.receipt_total(draft)
    if printed is not None and computed != printed:
        flags.append({"code": "total_mismatch",
                      "computed_cents": computed, "printed_cents": printed})
    if subtotals:
        before = sum(amounts["item"])
        after = before + sum(amounts["discount"])
        fees = sum(amounts["fee"])
        # Receipts disagree on whether a subtotal includes discounts and fees.
        if subtotals[-1] not in (before, after, before + fees, after + fees):
            flags.append({"code": "subtotal_mismatch",
                          "computed_cents": after, "printed_cents": subtotals[-1]})
    return flags
