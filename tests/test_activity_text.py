"""activity.entry_text (S-D, decision 133): one feed entry in, one line out."""

import pytest

from activity import entry_text

NAMES = {1: "Alex", 2: "Blair", 3: "Casey", 4: "Drew", 5: "Harper"}


def entry(kind, actor=1, **facts):
    base = {"kind": kind, "actor_id": actor, "title": None, "old_title": None,
            "amount_cents": None, "count": None, "payer_id": None, "payee_id": None,
            "person_id": None}
    return {**base, **facts}


def test_added_and_deleted_use_the_title_at_the_time():
    assert entry_text(entry("outing_added", 3, title="Sushi night"), NAMES) \
        == "Casey added Sushi night"
    assert entry_text(entry("outing_deleted", 2, title="Coffee"), NAMES) == "Blair deleted Coffee"


def test_edit_names_a_rename():
    assert entry_text(entry("outing_edited", title="Tacos"), NAMES) == "Alex edited Tacos"
    assert entry_text(entry("outing_edited", title="Late-night tacos", old_title="Tacos"),
                      NAMES) == "Alex edited Tacos (now Late-night tacos)"


@pytest.mark.parametrize("count, words", [
    (6, "6 requests"), (1, "1 request"), (0, "no requests needed")])
def test_settled_up_counts_requests(count, words):
    assert entry_text(entry("settled_up", count=count), NAMES) == f"Alex settled up ({words})"


def test_a_seeded_settle_up_has_no_actor():
    assert entry_text(entry("settled_up", None, count=4), NAMES) == "Settled up (4 requests)"


def test_marks_say_which_side_marked():
    paid = dict(amount_cents=2122, payer_id=4, payee_id=1)
    assert entry_text(entry("marked_paid", 4, **paid), NAMES) == "Drew marked $21.22 to Alex as paid"
    assert entry_text(entry("marked_paid", 1, **paid), NAMES) == "Alex marked $21.22 from Drew as paid"
    assert entry_text(entry("unmarked_paid", 4, **paid), NAMES) == "Drew unmarked $21.22 to Alex"
    assert entry_text(entry("unmarked_paid", 1, **paid), NAMES) == "Alex unmarked $21.22 from Drew"


def test_large_amounts_use_thousands_separators():
    e = entry("marked_paid", 4, amount_cents=123456, payer_id=4, payee_id=1)
    assert entry_text(e, NAMES) == "Drew marked $1,234.56 to Alex as paid"


def test_member_added():
    assert entry_text(entry("member_added", person_id=5), NAMES) \
        == "Alex added Harper to the group"


def test_unknown_kind_is_an_error():
    with pytest.raises(ValueError):
        entry_text(entry("outing_liked"), NAMES)
