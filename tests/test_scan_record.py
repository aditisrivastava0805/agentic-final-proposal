"""Recording what OCR saw (X3). No OCR runs here: a fake reader stands in."""

import io
import json

import pytest
from PIL import Image

import scan_eval
import scanners


def photo_bytes(size=(40, 20), orientation=None, kind="JPEG"):
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, kind, exif=exif)
    return out.getvalue()


def test_a_sideways_phone_photo_is_turned_upright():
    assert scanners.load_image(photo_bytes((40, 20), orientation=6)).size == (20, 40)


def test_heic_photos_open():
    import pillow_heif
    pillow_heif.register_heif_opener()
    assert scanners.load_image(photo_bytes((64, 32), kind="HEIF")).size == (64, 32)


def test_something_that_is_not_a_photo_is_refused():
    with pytest.raises(scanners.ScanError):
        scanners.load_image(b"not a photo")


def test_recording_is_written_beside_the_photo(tmp_path):
    folder = tmp_path / "yamas"
    folder.mkdir()
    (folder / "photo.jpg").write_bytes(photo_bytes())
    lines = [{"text": 'Crème "X"', "confidence": 1.0, "box": [0.1, 0.5, 0.2, 0.02]},
             {"text": "$4.00", "confidence": 0.5, "box": [0.7, 0.5, 0.1, 0.02]}]
    [photo] = scan_eval.find_photos([tmp_path], ["yamas"])

    out, count = scan_eval.record_vision(photo, read_lines=lambda image: lines)

    assert out == folder / "vision.json" and count == 2
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["backend"] == "vision" and saved["lines"] == lines


def test_only_the_named_receipts_are_found(tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "photo.HEIC").write_bytes(b"")
    assert [p.parent.name for p in scan_eval.find_photos([tmp_path], ["b"])] == ["b"]
    assert len(scan_eval.find_photos([tmp_path])) == 2
