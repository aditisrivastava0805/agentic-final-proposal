"""POST /api/scan (X3), with a fake scanner: a photo in, a draft out, nothing saved."""

import io
import json
import sqlite3
from pathlib import Path

import pytest
from PIL import Image

import app as app_module
import scanners
from test_app import viewing_as

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "scans" / "checks"
                      / "sushi_total_off.json").read_text(encoding="utf-8"))


class FakeScanner:
    name = "fake"

    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.sizes = reply, error, []

    def scan(self, image):
        self.sizes.append(image.size)
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture
def make_client(tmp_path):
    def make(scanner):
        path = tmp_path / "data" / "app.db"
        return viewing_as(app_module.create_app(path, scanner=scanner).test_client())
    return make


def photo():
    out = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(out, "JPEG")
    return out.getvalue()


def post(client, data=None, **kwargs):
    return client.post("/api/scan", data=photo() if data is None else data,
                       content_type="image/jpeg", **kwargs)


def dump(tmp_path):
    conn = sqlite3.connect(tmp_path / "data" / "app.db")
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


def test_a_scan_returns_the_draft_and_flags_and_saves_nothing(make_client, tmp_path):
    scanner = FakeScanner(FIXTURE["reply"])
    client = make_client(scanner)
    before, files = dump(tmp_path), sorted(tmp_path.rglob("*"))

    response = post(client)

    assert response.status_code == 200
    assert response.get_json() == FIXTURE["expected"]
    assert scanner.sizes == [(40, 20)]
    assert dump(tmp_path) == before
    assert sorted(tmp_path.rglob("*")) == files


@pytest.mark.parametrize("scanner, name", [(None, None), (FakeScanner(), "fake")])
def test_the_page_can_ask_whether_scanning_is_available(make_client, scanner, name):
    assert make_client(scanner).get("/api/scan").get_json() == {"scanner": name}


def test_no_scanner(make_client):
    assert post(make_client(None)).status_code == 503


def test_needs_a_viewer(make_client):
    scanner = FakeScanner(FIXTURE["reply"])
    client = make_client(scanner)
    del client.environ_base["HTTP_X_VIEWER_ID"]
    assert post(client).status_code == 403 and scanner.sizes == []


@pytest.mark.parametrize("data", [b"", b"not a photo", photo()[:200]])
def test_not_a_photo(make_client, data):
    scanner = FakeScanner(FIXTURE["reply"])
    assert post(make_client(scanner), data).status_code == 415 and scanner.sizes == []


def test_too_big(make_client):
    scanner = FakeScanner(FIXTURE["reply"])
    response = post(make_client(scanner), b"x" * (app_module.MAX_PHOTO_BYTES + 1))
    assert response.status_code == 413 and "10 MB" in response.get_json()["error"]
    assert scanner.sizes == []


def test_unreadable_receipt(make_client):
    response = post(make_client(FakeScanner({"merchant": "", "lines": []})))
    assert response.status_code == 422 and "couldn't read" in response.get_json()["error"]


def test_a_failing_scanner_does_not_leak_what_it_read(make_client, capsys):
    response = post(make_client(FakeScanner(error=RuntimeError("card 4242"))))
    assert response.status_code == 502
    assert "4242" not in response.get_data(as_text=True) + capsys.readouterr().out


# --- choosing a backend ------------------------------------------------------------

@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(scanners.sys, "platform", "darwin")
    monkeypatch.setattr(scanners.importlib.util, "find_spec", lambda name: object())


@pytest.mark.parametrize("env", [{}, {"RECEIPT_SCANNER": ""}, {"RECEIPT_SCANNER": "vision"},
                                 {"ANTHROPIC_API_KEY": "key"}])
def test_vision_is_the_default_even_with_an_api_key(mac, env):
    assert scanners.choose_scanner(env).name == "vision"


def test_an_unknown_scanner_is_an_error_not_a_fallback(mac):
    with pytest.raises(ValueError):
        scanners.choose_scanner({"RECEIPT_SCANNER": "visoin"})


def test_no_scanner_off_a_mac_or_without_the_packages(mac, monkeypatch):
    monkeypatch.setattr(scanners.importlib.util, "find_spec", lambda name: None)
    assert scanners.choose_scanner({}) is None
    monkeypatch.setattr(scanners.sys, "platform", "linux")
    assert scanners.choose_scanner({}) is None
