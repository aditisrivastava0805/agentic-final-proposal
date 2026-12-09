"""Rules that turn OCR text boxes into a scanner reply (X3).

Pure: the lines from scanners.vision_lines in, a reply for scan.check_reply out.

OCR gives loose pieces of text with positions, so the work is deciding which
amount belongs to which label. Same row is the obvious answer, but in a tilted
photo every amount sits lower than its label, sometimes beside the NEXT one. So
where the number of labels equals the number of amounts, they are paired in
order from the top, and mild tilt doesn't matter. Otherwise it falls back to
rows. A clearly tilted photo has its boxes straightened first.
Either way scan.check_reply adds everything up, so a wrong amount is flagged.
"""

import re
from dataclasses import dataclass
from itertools import combinations
from statistics import mean, median

# The last two digits and the dot make it money. Letters OCR confuses with
# digits are allowed, so "17.O0" reaches check_reply and is flagged unreadable.
_MONEY = r"\(?-?\s*\$?\s*-?(?=[^\s]*[0-9])[0-9OoIlSB,]+\.[0-9OoIlSB]{2}\s*-?\)?"
AMOUNT = re.compile(_MONEY)
LABEL_THEN_AMOUNT = re.compile(rf"(?P<label>.*\S)\s+(?P<amount>{_MONEY})")

QUANTITY_LINE = re.compile(r"^\d+\s+[A-Za-z]")

# First match wins, so subtotal types come before discount and total.
IGNORE = re.compile(r"suggest|^\(?\d+(\.\d+)?%\s*[:(=]|\b(visa|master\s?card|amex|discover|debit"
                    r"|credit|card|cash|change|tender(ed)?|payment|paid|points|saved)\b", re.I)
KEYWORDS = [
    ("subtotal", re.compile(r"\bsub[\s-]?total\b|\bdiscount total\b|\btotal discount", re.I)),
    ("discount", re.compile(r"\bdiscount|\bcoupon|\bpromo|\boff\b", re.I)),
    ("tip", re.compile(r"\btips?\b|\bgratuity\b|\bservice charge\b|\blarge party\b", re.I)),
    ("tax", re.compile(r"\btax(es)?\b", re.I)),
    ("total", re.compile(r"\btotal\b|\b(amount|balance) due\b", re.I)),
    ("fee", re.compile(r"\bfee\b|\bdelivery\b|\bsurcharge\b", re.I)),
]
SUMMARY_KINDS = {"subtotal", "tip", "tax", "total", "discount"}
MIN_TILT = 0.1  # below this, leave the boxes alone (decision 121)
HEADER = re.compile(r"^(ordered|server|check|table|guest|order|date)\b", re.I)


@dataclass
class Box:
    text: str
    x: float        # left edge
    y: float        # middle, measured from the bottom: bigger is higher up
    height: float
    sure: bool = True  # OCR was confident

    @property
    def is_amount(self):
        return AMOUNT.fullmatch(self.text) is not None

    @property
    def has_letters(self):
        return re.search(r"[A-Za-z]{2}", self.text) is not None


def classify(label, summary=False):
    """A label's kind, "ignore", or None for anything else. `summary` says the line
    is below the items, where a near-miss of tip, tax or total is allowed."""
    if IGNORE.search(label):
        return "ignore"
    for kind, pattern in KEYWORDS:
        if pattern.search(label):
            return kind
    return misread_summary(label) if summary else None


def misread_summary(label):
    """OCR reads "Tip" as "IiP": a one-word label one letter away from tip, tax or
    total is that word (decision 122). Short words only, where one letter is a lot,
    and only below the items, so an item called "Tap" stays an item."""
    word = label.strip(" .:*").lower()
    if len(word) > 6 or not word.isalnum():
        return None
    return next((w for w in ("tip", "tax", "total") if one_letter_apart(word, w)), None)


def one_letter_apart(a, b):
    """Edit distance exactly 1: one letter changed, added or dropped."""
    if len(a) < len(b):
        a, b = b, a
    if len(a) - len(b) > 1 or a == b:
        return False
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return a[i + 1:] == (b[i + 1:] if len(a) == len(b) else b[i:])
    return True


def to_boxes(lines):
    """OCR lines as boxes from the top down. "Tax 4.95" read as one piece
    becomes a label box and an amount box."""
    boxes = []
    for line in lines:
        x, bottom, width, height = line["box"]
        text, y = line["text"].strip(), bottom + height / 2
        both = LABEL_THEN_AMOUNT.fullmatch(text)
        if both and not AMOUNT.fullmatch(text):
            if classify(both["label"]) == "ignore":
                continue  # "Suggested tip 5.40": neither half is part of the bill
            boxes.append(Box(both["label"], x, y, height))
            boxes.append(Box(both["amount"], x + width, y, height))
        elif text:
            boxes.append(Box(text, x, y, height, line["confidence"] > 0.5))
    return sorted(boxes, key=lambda b: (-b.y, b.x))


def find_tilt(lines):
    """How far the text climbs (+) or falls (-) per unit to the right; 0 if unclear."""
    # How much: a box drawn around tilted text gets taller as the text gets longer.
    sizes = [line["box"][2:] for line in lines]
    slopes = [(h2 - h1) / (w2 - w1) for (w1, h1), (w2, h2) in combinations(sizes, 2)
              if abs(w2 - w1) > 0.02]
    tilt = median(slopes) if slopes else 0
    # Which way: the price column leans with the paper.
    prices = [line["box"] for line in lines if AMOUNT.fullmatch(line["text"].strip())]
    if tilt < MIN_TILT or len(prices) < 3:
        return 0
    middles = [y + h / 2 for x, y, w, h in prices]
    edges = [x + w for x, y, w, h in prices]
    mid_y, mid_x = mean(middles), mean(edges)
    lean = sum((y - mid_y) * (x - mid_x) for y, x in zip(middles, edges))
    if lean == 0:
        return 0
    return tilt if lean < 0 else -tilt


def straighten(lines):
    """The same lines with a clear tilt taken out, so each row is level again."""
    tilt = find_tilt(lines)
    if tilt == 0:
        return lines
    result = []
    for line in lines:
        x, y, w, h = line["box"]
        middle = y + h / 2 - tilt * (x + w / 2)
        # Without the height the tilt added, or neighboring rows would merge.
        height = max(h - abs(tilt) * w, 0.3 * h)
        result.append({**line, "box": [x, middle - height / 2, w, height]})
    return result


def parse(lines):
    """OCR lines -> a reply in scan.REPLY_SCHEMA's shape."""
    boxes = to_boxes(straighten(lines))
    if not boxes:
        return {"merchant": "", "lines": []}
    line_height = median(b.height for b in boxes)
    start = next((b for b in boxes if not b.is_amount and classify(b.text) == "subtotal"
                  and not QUANTITY_LINE.match(b.text)), None)
    if start is None:
        above, summary = boxes, []
    else:
        # An amount tilted slightly above its label still belongs to it.
        def in_summary(b):
            return b.y <= start.y + (line_height / 2 if b.is_amount else 0)
        above = [b for b in boxes if not in_summary(b)]
        summary = [b for b in boxes if in_summary(b)]
    return {"merchant": find_merchant(above),
            "lines": item_lines(above, line_height, has_subtotal=start is not None)
                     + summary_lines(summary, line_height)}


def reply_line(kind, name, amount):
    if kind == "item" and amount.lstrip("(").startswith("-"):
        kind = "discount"
    return {"kind": kind, "name": name, "amount": amount}


def item_lines(boxes, line_height, has_subtotal):
    """Everything above the summary block; with no subtotal line, everything."""
    prices = [b for b in boxes if b.is_amount]
    if not prices:
        return []
    # A street address ("5308 Balcones Drive") looks like a quantity line, so
    # only lines near or below the first price count. The margin is for tilt,
    # which puts a label higher than its own price.
    top = prices[0].y + 2.5 * line_height
    quantities = [b for b in boxes if QUANTITY_LINE.match(b.text) and b.y <= top]
    if len(quantities) == len(prices):
        return [reply_line("item", q.text, p.text) for q, p in zip(quantities, prices)]
    if has_subtotal or not quantities:
        return row_lines(boxes, line_height)
    # No subtotal: the summary starts below the last quantity line.
    return row_lines(boxes, line_height, summary_below=quantities[-1].y - line_height / 2)


def summary_lines(boxes, line_height):
    """From the first subtotal down."""
    labels = [b for b in boxes
              if not b.is_amount and classify(b.text, summary=True) in SUMMARY_KINDS]
    amounts = [b for b in boxes if b.is_amount]
    if len(labels) == len(amounts):
        return [reply_line(classify(lab.text, summary=True), lab.text, a.text)
                for lab, a in zip(labels, amounts)]
    return row_lines(boxes, line_height, summary_below=float("inf"))


def row_lines(boxes, line_height, summary_below=None):
    """Match by row: each row's label and its rightmost amount. Rows lower than
    `summary_below` are in the summary region."""
    rows = []
    for box in boxes:
        if rows and abs(rows[-1][0].y - box.y) <= 0.7 * line_height:
            rows[-1].append(box)
        else:
            rows.append([box])

    result, unpriced, seen_total = [], None, False
    for row in rows:
        row.sort(key=lambda b: b.x)
        label = " ".join(b.text for b in row if not b.is_amount)
        amounts = [b.text for b in row if b.is_amount]
        named = any(b.has_letters for b in row if not b.is_amount)
        if not amounts:
            unpriced = label if named else None  # a lone "7" is never an item
            continue
        if not named:
            label = unpriced  # only an amount: it belongs to the label just above
        unpriced = None
        if label is None:
            continue
        # "1 Tip Top Burger" is food whatever words it contains.
        in_summary = summary_below is not None and row[0].y < summary_below
        kind = "item" if QUANTITY_LINE.match(label) else classify(label, in_summary)
        if kind == "ignore" or (kind is None and seen_total):
            continue
        seen_total = seen_total or kind == "total"
        result.append(reply_line(kind or "item", label, amounts[-1]))
    return result


def find_merchant(boxes):
    """The line just above the street address, else the top line; "" if the
    photo starts below the name. A line OCR was unsure of is usually background
    clutter, so it is used only if nothing else is above the address."""
    first_price = next((b.y for b in boxes if b.is_amount), None)
    previous = top = unsure = None
    for box in boxes:
        if (first_price is not None and box.y <= first_price) or HEADER.match(box.text):
            break
        if QUANTITY_LINE.match(box.text):
            if previous or unsure:
                return previous or unsure
            break
        if box.has_letters:
            name = box.text.strip(" •*·-")
            if box.sure:
                previous = name
                top = top or name
            else:
                unsure = name
    return top or ""
