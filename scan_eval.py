"""Measure receipt scanning against hand-labeled receipts (X3).

    python scan_eval.py                          the accuracy report
    python scan_eval.py --details                also name each receipt's wrong fields
    python scan_eval.py --record vision          save what OCR reads from every photo
    python scan_eval.py --record vision yamas    just that one

Each receipt is a folder in scan_private/ (real, git-ignored) or
tests/fixtures/scans/receipts/ (fake, committed), holding:

    photo.jpg      (or .jpeg, .png, .heic)
    label.json     what the paper says, worked out by hand
    vision.json    written by --record, so scoring needs no Mac and is repeatable

The report prints counts, never what a receipt says.
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import scan
import scan_parser
import scanners
import split

ROOT = Path(__file__).resolve().parent
REAL = ROOT / "scan_private"
FAKE = ROOT / "tests" / "fixtures" / "scans" / "receipts"
RECEIPT_DIRS = [REAL, FAKE]
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".heic"}
LABEL_KEYS = {"split", "merchant", "items", "tax_cents", "tip_cents", "total_cents"}
NAME_MATCH = 0.8   # how alike two item names must be to count as the same


class BadLabel(Exception):
    """A label.json that isn't in the agreed format."""


# --- recording -------------------------------------------------------------------

def find_photos(dirs, names=()):
    """Every receipt's photo, or only the named receipts'."""
    photos = [p for d in dirs for p in sorted(d.glob("*/photo.*"))
              if p.suffix.lower() in PHOTO_TYPES]
    return [p for p in photos if not names or p.parent.name in names]


def to_json(recording):
    """JSON with one OCR line per row, so lines are easy to copy into a fixture."""
    rows = ",\n".join("    " + json.dumps(line, ensure_ascii=False) for line in recording["lines"])
    return (f'{{\n  "backend": {json.dumps(recording["backend"])},\n'
            f'  "recorded_on": {json.dumps(recording["recorded_on"])},\n'
            f'  "lines": [\n{rows}\n  ]\n}}\n')


def record_vision(photo, read_lines=scanners.vision_lines):
    image = scanners.load_image(photo.read_bytes())
    out = photo.parent / "vision.json"
    lines = read_lines(image)
    out.write_text(to_json({"backend": "vision", "recorded_on": date.today().isoformat(),
                            "lines": lines}), encoding="utf-8")
    return out, len(lines)


def record(names):
    photos = find_photos(RECEIPT_DIRS, names)
    missing = sorted(set(names) - {p.parent.name for p in photos})
    if missing or not photos:
        sys.exit(f"no photo found for: {', '.join(missing) or 'any receipt'}")
    failed = False
    for photo in photos:
        try:
            out, count = record_vision(photo)
            print(f"{out.relative_to(ROOT)}: {count} lines")
        except scanners.ScanError as error:
            failed = True
            print(f"{photo.relative_to(ROOT)}: {error}", file=sys.stderr)
    sys.exit(1 if failed else 0)


# --- scoring one receipt -----------------------------------------------------------

def load_label(path):
    """A checked label.json. A typo here would quietly skew the score."""
    try:
        label = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise BadLabel(f"not valid JSON ({error})")
    if not isinstance(label, dict) or set(label) != LABEL_KEYS:
        raise BadLabel(f"must have exactly: {', '.join(sorted(LABEL_KEYS))}")
    if label["split"] not in ("dev", "test"):
        raise BadLabel('split must be "dev" or "test"')
    if not isinstance(label["merchant"], str):
        raise BadLabel("merchant must be text")
    for key in ("tax_cents", "tip_cents", "total_cents"):
        if not split.is_cents(label[key]):
            raise BadLabel(f"{key} must be whole cents")
    if not isinstance(label["items"], list) or not label["items"]:
        raise BadLabel("items must be a non-empty list")
    for item in label["items"]:
        if (not isinstance(item, dict) or set(item) != {"name", "price_cents"}
                or not isinstance(item["name"], str) or not split.is_cents(item["price_cents"])):
            raise BadLabel("each item needs a name and price_cents in whole cents")
    return label


def plain(text):
    return re.sub(r"[\W_]", "", text.casefold())


def names_right(label_items, scanned_items):
    """Of the items whose prices match, how many names do too. Items with the
    same price are matched up by whichever names are most alike."""
    candidates = sorted(
        ((SequenceMatcher(None, plain(a["name"]), plain(b["name"])).ratio(), i, j)
         for i, a in enumerate(label_items) for j, b in enumerate(scanned_items)
         if a["price_cents"] == b["price_cents"]),
        key=lambda c: (-c[0], c[1], c[2]))
    used_label, used_scan, right = set(), set(), 0
    for likeness, i, j in candidates:
        if i in used_label or j in used_scan or likeness < NAME_MATCH:
            continue
        used_label.add(i)
        used_scan.add(j)
        right += 1
    return right


def score(label, reply):
    """How one scan compares with its label. A scan that failed outright gets
    everything wrong, but not "silently": the person sees an error."""
    try:
        result = scan.check_reply(reply)
    except scan.Rejected:
        result = None
    draft = result["draft"] if result else {
        "label": None, "items": [], "tax_cents": None, "tip_cents": None,
        "printed_total_cents": None}
    want = Counter(i["price_cents"] for i in label["items"])
    got = Counter(i["price_cents"] for i in draft["items"])
    found = sum((want & got).values())
    tax = draft["tax_cents"] == label["tax_cents"]
    tip = draft["tip_cents"] == label["tip_cents"]
    total = draft["printed_total_cents"] == label["total_cents"]
    money = want == got and tax and tip and total
    merchant = label["merchant"].strip() or scan.DEFAULT_LABEL
    return {
        "merchant": draft["label"] is not None and plain(draft["label"]) == plain(merchant),
        "tax": tax, "tip": tip, "total": total,
        "items": len(label["items"]), "found": found,
        "missed": len(label["items"]) - found, "extra": len(draft["items"]) - found,
        "names": names_right(label["items"], draft["items"]),
        "money": money,
        "silent": not money and result is not None and not result["flags"],
    }


# --- the report ----------------------------------------------------------------------

def collect(dirs):
    """(scores by group, notes) for every receipt folder with a photo, a label
    or a recording. dirs: [(group name, folder)]."""
    groups, notes = {}, []
    for kind, root in dirs:
        for folder in sorted(p for p in root.glob("*") if p.is_dir()):
            where = f"{kind}/{folder.name}"
            if not (folder / "label.json").is_file():
                notes.append(f"{where}: no label.json yet, not scored")
                continue
            try:
                label = load_label(folder / "label.json")
            except BadLabel as error:
                notes.append(f"{where}: label.json {error}, not scored")
                continue
            if not (folder / "vision.json").is_file():
                notes.append(f"{where}: not recorded yet (--record vision), not scored")
                continue
            adds_up = sum(i["price_cents"] for i in label["items"]) \
                + label["tax_cents"] + label["tip_cents"] == label["total_cents"]
            if not adds_up:
                notes.append(f"{where}: the LABEL doesn't add up; check it for a typo")
            lines = json.loads((folder / "vision.json").read_text(encoding="utf-8"))["lines"]
            groups.setdefault(f"{kind} {label['split']}", []).append(
                (folder.name, score(label, scan_parser.parse(lines))))
    return groups, notes


def report(groups):
    """The accuracy table. Counts, not percentages: with a handful of receipts
    "50%" would sound like more than it is."""
    names = sorted(groups)

    def row(title, cell):
        return f"| {title} | " + " | ".join(cell([s for _, s in groups[n]]) for n in names) + " |"

    def receipts(key):
        return lambda scores: f"{sum(s[key] for s in scores)}/{len(scores)}"

    def total(scores, key):
        return sum(s[key] for s in scores)

    return "\n".join([
        "| vision | " + " | ".join(f"{n} ({len(groups[n])})" for n in names) + " |",
        "|---" * (len(names) + 1) + "|",
        row("Merchant", receipts("merchant")),
        row("Tax", receipts("tax")),
        row("Tip", receipts("tip")),
        row("Total", receipts("total")),
        row("Item prices found", lambda s: f"{total(s, 'found')}/{total(s, 'items')}"),
        row("Item prices missed", lambda s: str(total(s, "missed"))),
        row("Item prices extra", lambda s: str(total(s, "extra"))),
        row("Item names", lambda s: f"{total(s, 'names')}/{total(s, 'found')}"),
        row("All money right", receipts("money")),
        row("SILENTLY WRONG", receipts("silent")),
    ])


def details(groups):
    """Which fields were wrong on which receipt. Field names only, no contents."""
    out = []
    for group in sorted(groups):
        for name, s in groups[group]:
            wrong = [f for f in ("merchant", "tax", "tip", "total") if not s[f]]
            wrong += [f"{s[k]} {k}" for k in ("missed", "extra") if s[k]]
            if s["names"] < s["found"]:
                wrong.append(f"{s['found'] - s['names']} item name(s)")
            if s["silent"]:
                wrong.append("SILENTLY WRONG")
            out.append(f"{group} / {name}: {', '.join(wrong) or 'all right'}")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description="Measure receipt scanning")
    parser.add_argument("--record", choices=["vision"])
    parser.add_argument("--details", action="store_true",
                        help="name each receipt's wrong fields")
    parser.add_argument("names", nargs="*", help="with --record: receipt folder names")
    args = parser.parse_args()
    if args.record:
        record(args.names)
    if args.names:
        parser.error("receipt names only go with --record")

    groups, notes = collect([("real", REAL), ("fake", FAKE)])
    if groups:
        print(report(groups))
        held_out = sum(len(v) for k, v in groups.items() if k.endswith("test"))
        print(f"\ndev receipts shaped the rules, so only test receipts measure accuracy"
              f" ({held_out} so far{'; too few to conclude much' if held_out < 10 else ''}).")
        if args.details:
            print("\n" + details(groups))
    else:
        print("nothing to score yet")
    if notes:
        print("\n" + "\n".join(notes))
    sys.exit(0 if groups else 1)


if __name__ == "__main__":
    main()
