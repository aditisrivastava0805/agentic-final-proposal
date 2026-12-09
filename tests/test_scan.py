"""Checking a scanner's reply, and the OCR parser (X3).

The owner's hand-worked fixtures in tests/fixtures/scans/checks/ are the source
of truth. One with "reply" tests check_reply; one with "ocr_lines" goes through
the parser first.
"""

import json
from pathlib import Path

import pytest

import scan
import scan_parser

CHECKS = sorted((Path(__file__).parent / "fixtures" / "scans" / "checks").glob("*.json"))


@pytest.mark.parametrize("path", CHECKS, ids=lambda p: p.stem)
def test_owner_fixture(path):
    fixture = json.loads(path.read_text(encoding="utf-8"))
    reply = fixture["reply"] if "reply" in fixture else scan_parser.parse(fixture["ocr_lines"])
    if fixture["expected"].get("rejected"):
        with pytest.raises(scan.Rejected):
            scan.check_reply(reply)
    else:
        assert scan.check_reply(reply) == fixture["expected"]


def test_the_fixtures_were_found():
    assert len(CHECKS) >= 7


# --- amounts ---------------------------------------------------------------------

@pytest.mark.parametrize("text, cents", [
    ("12.50", 1250), ("$1,234.50", 123450), (" $0.05 ", 5), ("-5.00", -500),
    ("- $17.00", -1700), ("$-5.00", -500), ("5.00-", -500), ("(5.00)", -500),
    ("($5.00)", -500), ("−5.00", -500),
    ("17.O0", None), ("12.5", None), ("12", None), ("", None), ("1,23.00", None),
    ("--5.00", None), ("(-5.00)", None), ("12.50 USD", None), ("1.234", None),
])
def test_parse_amount(text, cents):
    assert scan.parse_amount(text) == cents


# --- check_reply -----------------------------------------------------------------

def reply(*lines):
    return {"merchant": "X", "lines": [dict(zip(("kind", "name", "amount"), l)) for l in lines]}


@pytest.mark.parametrize("bad", [
    None, [], {}, {"merchant": "X"}, {"merchant": None, "lines": []},
    {"merchant": "X", "lines": []}, {**reply(("item", "a", "1.00")), "extra": 1},
    reply(("tax", "Tax", "1.00")), reply(("item", "a", 1.0)), reply(("snack", "a", "1.00")),
])
def test_unusable_replies_are_rejected(bad):
    with pytest.raises(scan.Rejected):
        scan.check_reply(bad)


def test_a_kind_in_capitals_is_accepted():
    assert scan.check_reply(reply(("Item", "a", "1.00"), ("TOTAL", "t", "1.00")))["flags"] == []


def test_a_discount_printed_without_a_minus_still_takes_money_off():
    result = scan.check_reply(reply(("item", "a", "9.00"), ("discount", "d", "2.00"),
                                    ("total", "t", "7.00")))
    assert result["draft"]["items"][1]["price_cents"] == -200 and result["flags"] == []


def test_discount_total_is_not_compared_with_the_items():
    result = scan.check_reply(reply(
        ("item", "a", "9.00"), ("discount", "d", "-2.00"), ("subtotal", "Subtotal", "7.00"),
        ("subtotal", "Discount Total", "-2.00"), ("total", "t", "7.00")))
    assert result["flags"] == []


def test_a_negative_tip_is_flagged_and_left_blank():
    result = scan.check_reply(reply(("item", "a", "9.00"), ("tip", "Tip", "-2.00"),
                                    ("total", "t", "1.00")))
    assert result["draft"]["tip_cents"] is None
    assert result["flags"] == [{"code": "negative_amount", "line": 2}]


# --- the parser ------------------------------------------------------------------

def ocr(*pieces):
    """(text, x, row) pieces; rows count down the page and may be fractions."""
    return [{"text": t, "confidence": 1.0, "box": [x, 0.9 - 0.04 * row, 0.2, 0.025]}
            for t, x, row in pieces]


def parsed(*pieces):
    return [(l["kind"], l["name"], l["amount"]) for l in scan_parser.parse(ocr(*pieces))["lines"]]


L, R = 0.1, 0.7


def test_a_tilted_receipt_pairs_items_and_summary_in_order():
    # Every amount is a whole row low: $9.00 is level with the modifier, and
    # the subtotal's amount with "Tax". The order given is scrambled too.
    got = parsed(("$9.00", R, 2), ("12 Main Street", L, -6), ("1 Soup", L, 0), ("1 Salad", L, 1),
                 ("No Onion", L, 2), ("$5.00", R, 1), ("Subtotal", L, 4), ("Tax", L, 5),
                 ("Total", L, 6), ("$14.00", R, 5), ("$1.00", R, 6), ("$15.00", R, 7))
    assert got == [("item", "1 Soup", "$5.00"), ("item", "1 Salad", "$9.00"),
                   ("subtotal", "Subtotal", "$14.00"), ("tax", "Tax", "$1.00"),
                   ("total", "Total", "$15.00")]


def test_unequal_counts_fall_back_to_rows():
    got = parsed(("Soup", L, 0), ("$5.00", R, 0), ("Subtotal", L, 2), ("$5.00", R, 2),
                 ("Kitchen charge", L, 3), ("$1.00", R, 3), ("Total", L, 4), ("$6.00", R, 4),
                 ("Rewards", L, 5), ("$6.00", R, 5))
    assert got == [("item", "Soup", "$5.00"), ("subtotal", "Subtotal", "$5.00"),
                   ("item", "Kitchen charge", "$1.00"), ("total", "Total", "$6.00")]


def test_rows_price_on_the_next_line_and_lone_numbers():
    got = parsed(("Sake Set", L, 0), ("$20.00", R, 1), ("Lychee", L, 2), ("3", L, 3),
                 ("Roll", L, 4), ("$9.00", R, 4))
    assert got == [("item", "Sake Set", "$20.00"), ("item", "Roll", "$9.00")]


@pytest.mark.parametrize("label, kind", [
    ("Large Party (20.00%)", "tip"), ("Service Charge (20.00%)", "tip"), ("Gratuity", "tip"),
    ("Tip", "tip"), ("Discount Total", "subtotal"), ("Pre-discount Subtotal", "subtotal"),
    ("Sub Total", "subtotal"), ("100% off", "discount"), ("Sales Tax", "tax"),
    ("Total", "total"), ("Delivery Fee", "fee"), ("Suggested Tip 20%", "ignore"),
    ("Visa 1234", "ignore"), ("Coffee", None),
])
def test_label_kinds(label, kind):
    assert scan_parser.classify(label) == kind


def test_label_and_amount_read_as_one_piece():
    assert parsed(("1 Soup 5.00", L, 0), ("Subtotal 5.00", L, 2), ("Total 5.00", L, 3)) == [
        ("item", "1 Soup", "5.00"), ("subtotal", "Subtotal", "5.00"), ("total", "Total", "5.00")]


def test_an_amount_with_a_letter_in_it_is_kept_so_it_can_be_flagged():
    assert parsed(("1 Soup", L, 0), ("$17.O0", R, 0)) == [("item", "1 Soup", "$17.O0")]


def test_a_minus_amount_among_items_is_a_discount():
    assert parsed(("Happy hour", L, 0), ("- $2.00", R, 0)) == [
        ("discount", "Happy hour", "- $2.00")]


def test_merchant():
    assert scan_parser.parse(ocr(("YAMAS", L, 0), ("Yamas", L, 1), ("5308 Balcones Drive", L, 2),
                                 ("1 Soup", L, 5), ("$5.00", R, 5)))["merchant"] == "Yamas"
    assert scan_parser.parse(ocr(("Ordered:", L, 0), ("1 Soup", L, 5),
                                 ("$5.00", R, 5)))["merchant"] == ""


def test_merchant_skips_text_ocr_was_unsure_of():
    lines = ocr(("Raku Sushi", L, 0), ("Bany men", L, 0.5), ("2222 Rio Grande St", L, 1),
                ("1 Soup", L, 5), ("$5.00", R, 5))
    lines[1]["confidence"] = 0.5
    assert scan_parser.parse(lines)["merchant"] == "Raku Sushi"


def test_merchant_uses_an_unsure_line_when_it_is_all_there_is():
    lines = ocr(("Cedar Park Taqueria", L, 0), ("45 Sample Ave", L, 1),
                ("1 Elote", L, 5), ("$5.50", R, 5))
    lines[0]["confidence"] = 0.5
    assert scan_parser.parse(lines)["merchant"] == "Cedar Park Taqueria"


def tilted(lines, slope):
    """The same OCR boxes as if the photo were turned: text climbs to the right
    by `slope`, boxes grow taller, and columns lean."""
    result = []
    for line in lines:
        x, y, w, h = line["box"]
        w = len(line["text"]) * 0.012  # as wide as its text
        middle = y + h / 2
        result.append({**line, "box": [x - slope * middle, middle + slope * (x + w / 2)
                                       - (h + abs(slope) * w) / 2, w, h + abs(slope) * w]})
    return result


@pytest.mark.parametrize("slope", [-0.25, 0.25])
def test_a_tilted_photo_reads_like_a_straight_one(slope):
    lines = ocr(("Cafe", L, 0), ("Dan Dan Noodles", L, 5), ("$14.50", R, 5),
                ("Salad", L, 6), ("$6.75", R, 6), ("Subtotal", L, 8), ("$21.25", R, 8),
                ("Tax", L, 9), ("$1.75", R, 9), ("Total", L, 10), ("$23.00", R, 10))
    assert scan_parser.parse(tilted(lines, slope)) == scan_parser.parse(lines)


def test_nothing_read():
    assert scan_parser.parse([]) == {"merchant": "", "lines": []}


# --- misread summary labels (decision 122) ------------------------------------------

@pytest.mark.parametrize("label, kind", [
    ("IiP", "tip"), ("Tlp", "tip"), ("Tax:", "tax"), ("Tux", "tax"), ("Totl", "total"),
    ("Tota1", "total"), ("Tea", None), ("Toast", None), ("Pie", None),
])
def test_a_short_label_one_letter_from_tip_tax_or_total(label, kind):
    assert scan_parser.classify(label, summary=True) == kind
    # Among the items only an exact keyword counts ("Tax:" is the word itself).
    assert scan_parser.classify(label) == ("tax" if label == "Tax:" else None)


def test_an_item_below_the_summary_is_flagged():
    result = scan.check_reply(reply(("item", "Soup", "5.00"), ("subtotal", "Subtotal", "5.00"),
                                    ("item", "IiP", "1.00"), ("item", "Bread", "2.00"),
                                    ("total", "Total", "8.00")))
    assert result["flags"] == [
        {"code": "subtotal_mismatch", "computed_cents": 800, "printed_cents": 500},
        {"code": "item_after_summary", "line": 3}]


def test_discounts_and_fees_below_the_subtotal_are_normal():
    result = scan.check_reply(reply(("item", "Soup", "5.00"), ("subtotal", "Subtotal", "5.00"),
                                    ("discount", "Coupon", "-1.00"), ("fee", "Delivery", "2.00"),
                                    ("total", "Total", "6.00")))
    assert result["flags"] == []


def test_a_one_word_item_like_tap_stays_an_item():
    lines = parsed(("1 Soup", L, 1), ("$5.00", R, 1), ("Tap", L, 2), ("$4.00", R, 2),
                   ("1 Bread", L, 3), ("$2.00", R, 3), ("Subtotal", L, 4), ("$11.00", R, 4),
                   ("IiP", L, 5), ("$2.00", R, 5), ("Total", L, 6), ("$13.00", R, 6))
    assert ("item", "Tap", "$4.00") in lines and ("tip", "IiP", "$2.00") in lines


def test_without_a_subtotal_the_summary_starts_after_the_last_quantity_line():
    lines = parsed(("1 Soup", L, 1), ("$5.00", R, 1), ("Tap", L, 2), ("$4.00", R, 2),
                   ("1 Bread", L, 3), ("$2.00", R, 3), ("IiP", L, 4), ("$2.00", R, 4),
                   ("Total", L, 5), ("$13.00", R, 5))
    assert ("item", "Tap", "$4.00") in lines and ("tip", "IiP", "$2.00") in lines
