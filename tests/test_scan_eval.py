"""Scoring scans against labels (X3). If the scorer is wrong, so is every number
it reports, so each way a scan can be wrong is checked here."""

import json

import pytest

import scan_eval

LABEL = {"split": "dev", "merchant": "Burger Barn",
         "items": [{"name": "Burger", "price_cents": 1800}, {"name": "Fries", "price_cents": 500},
                   {"name": "Shake", "price_cents": 500}],
         "tax_cents": 200, "tip_cents": 400, "total_cents": 3400}


def reply(burger=("Burger", "18.00"), fries=("Fries", "5.00"), shake=("Shake", "5.00"),
          tax="2.00", tip="4.00", total="34.00", merchant="BURGER BARN!"):
    lines = [("item", *i) for i in (burger, fries, shake) if i]
    lines += [("tax", "Tax", tax), ("tip", "Tip", tip), ("total", "Total", total)]
    return {"merchant": merchant,
            "lines": [dict(zip(("kind", "name", "amount"), line)) for line in lines]}


def test_a_perfect_scan():
    assert scan_eval.score(LABEL, reply()) == {
        "merchant": True, "tax": True, "tip": True, "total": True, "items": 3, "found": 3,
        "missed": 0, "extra": 0, "names": 3, "money": True, "silent": False}


@pytest.mark.parametrize("change, wrong", [
    ({"merchant": "Bob's"}, {"merchant": False}),
    ({"total": "35.00"}, {"total": False, "money": False}),              # flagged
    ({"shake": None}, {"found": 2, "missed": 1, "names": 2, "money": False}),
    ({"burger": ("Burger", "19.00")}, {"found": 2, "missed": 1, "extra": 1, "names": 2, "money": False}),
    ({"burger": ("No Bread", "18.00")}, {"names": 2}),                   # right price, wrong name
    ({"burger": ("Burqer", "18.00")}, {}),                               # close enough
    ({"burger": ("Fries", "18.00"), "fries": ("Burger", "5.00")}, {"names": 1}),  # names swapped
    # Wrong in two ways that cancel out: the case no check can flag.
    ({"tax": "4.00", "tip": "2.00"}, {"tax": False, "tip": False, "money": False, "silent": True}),
])
def test_each_mistake_costs_only_what_it_should(change, wrong):
    assert scan_eval.score(LABEL, reply(**change)) == {**scan_eval.score(LABEL, reply()), **wrong}


def test_an_unreadable_price_is_wrong_but_not_silent():
    s = scan_eval.score(LABEL, reply(burger=("Burger", "18.O0")))
    assert (s["found"], s["missed"], s["extra"], s["money"], s["silent"]) == (2, 1, 1, False, False)


def test_a_failed_scan_gets_everything_wrong_but_not_silently():
    assert scan_eval.score({**LABEL, "tax_cents": 0}, {"merchant": "", "lines": []}) == {
        "merchant": False, "tax": False, "tip": False, "total": False, "items": 3, "found": 0,
        "missed": 3, "extra": 0, "names": 0, "money": False, "silent": False}


def test_no_name_on_the_receipt_means_the_default():
    assert scan_eval.score({**LABEL, "merchant": ""}, reply(merchant=""))["merchant"]


@pytest.mark.parametrize("change", [
    {"split": "train"}, {"tax_cents": 2.0}, {"tax_cents": True}, {"total_cents": None},
    {"items": []}, {"items": [{"name": "Burger"}]}, {"extra": 1}, {"merchant": None},
])
def test_bad_labels_are_refused(tmp_path, change):
    path = tmp_path / "label.json"
    path.write_text(json.dumps({**LABEL, **change}))
    with pytest.raises(scan_eval.BadLabel):
        scan_eval.load_label(path)


def test_the_report(tmp_path, monkeypatch):
    def add(kind, name, label, recorded=True):
        folder = tmp_path / kind / name
        folder.mkdir(parents=True)
        if label:
            (folder / "label.json").write_text(json.dumps(label))
        if recorded:
            (folder / "vision.json").write_text(json.dumps({"lines": [name]}))
    add("real", "good", LABEL)
    add("real", "sneaky", LABEL)
    add("real", "unlabeled", None)
    add("fake", "held_out", {**LABEL, "split": "test", "total_cents": 9999})
    add("fake", "unrecorded", LABEL, recorded=False)
    monkeypatch.setattr(scan_eval.scan_parser, "parse",
                        lambda lines: reply(tax="4.00", tip="2.00") if lines == ["sneaky"] else reply())

    groups, notes = scan_eval.collect([("real", tmp_path / "real"), ("fake", tmp_path / "fake")])
    table = scan_eval.report(groups)

    assert "| vision | fake test (1) | real dev (2) |" in table
    assert "| Tax | 1/1 | 1/2 |" in table
    assert "| Item prices found | 3/3 | 6/6 |" in table
    assert "| All money right | 0/1 | 1/2 |" in table
    assert "| SILENTLY WRONG | 1/1 | 1/2 |" in table
    assert [n.split(":")[0] for n in notes] == ["real/unlabeled", "fake/held_out", "fake/unrecorded"]
    assert "real dev / sneaky: tax, tip, SILENTLY WRONG" in scan_eval.details(groups)
    assert "Burger" not in table + scan_eval.details(groups) + "".join(notes)
