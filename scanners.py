"""Receipt scanner backends (X3). So far: Apple Vision, on this Mac.

A backend has a `name` and `scan(image)`, which returns a reply in
scan.REPLY_SCHEMA's shape: what is printed, as text. scan.py does the rest.

Image libraries are imported inside the functions that need them, so the app
still starts on a computer that doesn't have them.
"""

import importlib.util
import io
import sys

import scan_parser


class ScanError(Exception):
    """The photo couldn't be read."""


def load_image(data):
    """Photo bytes (JPEG, PNG, HEIC, WebP) -> an upright RGB image.

    A phone usually saves the photo sideways plus a "rotate me" tag. OCR doesn't
    look at the tag, so the rotation is applied here.
    """
    import pillow_heif
    from PIL import Image, ImageOps

    pillow_heif.register_heif_opener()
    try:
        image = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "HEIF", "WEBP"])
        return ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise ScanError("That file isn't a photo we can read") from error


def vision_lines(image):
    """OCR with Apple Vision, on this Mac. Returns what it saw, untouched:
    [{"text", "confidence", "box": [x, y, width, height]}], where the box is
    0 to 1 and y is measured from the BOTTOM of the photo.
    """
    from ocrmac import ocrmac

    found = ocrmac.OCR(image, language_preference=["en-US"]).recognize()
    return [{"text": text, "confidence": round(confidence, 2),
             "box": [round(v, 4) for v in box]}
            for text, confidence, box in found]


class VisionScanner:
    """The free default: Apple Vision plus our own rules. Nothing leaves the Mac."""

    name = "vision"

    def scan(self, image):
        return scan_parser.parse(vision_lines(image))


def choose_scanner(env):
    """The backend named by RECEIPT_SCANNER, or Apple Vision. None if this
    computer can't run it (then the app has no Scan button). Never falls back
    to a different backend: that could send a photo somewhere unexpected."""
    name = env.get("RECEIPT_SCANNER", "") or "vision"
    if name != "vision":
        raise ValueError(f"RECEIPT_SCANNER={name!r} is not a scanner; use 'vision'")
    needed = ("ocrmac", "PIL", "pillow_heif")
    if sys.platform != "darwin" or not all(importlib.util.find_spec(m) for m in needed):
        return None
    return VisionScanner()
