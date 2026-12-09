"""Record what a scanner reads from the labeled receipts (scoring comes later).

    python scan_eval.py --record vision          every receipt
    python scan_eval.py --record vision yamas    just that one

Each receipt is a folder holding photo.jpg (or .jpeg, .png, .heic), in
scan_private/ (real receipts, git-ignored) or tests/fixtures/scans/receipts/
(fake ones, committed). The recording is written beside the photo, so tests can
run the parser on real OCR output without a Mac.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import scanners

ROOT = Path(__file__).resolve().parent
RECEIPT_DIRS = [ROOT / "scan_private", ROOT / "tests" / "fixtures" / "scans" / "receipts"]
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".heic"}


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


def main():
    parser = argparse.ArgumentParser(description="Record receipt scans")
    parser.add_argument("--record", choices=["vision"], required=True)
    parser.add_argument("names", nargs="*", help="receipt folder names (default: all)")
    args = parser.parse_args()

    photos = find_photos(RECEIPT_DIRS, args.names)
    missing = sorted(set(args.names) - {p.parent.name for p in photos})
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


if __name__ == "__main__":
    main()
