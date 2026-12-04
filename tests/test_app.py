"""App API tests (phase 2, W1a), using Flask's test client.

The owner's hand-checked fixtures are the source of truth: entering a fixture
through the API must give exactly its expected shares and payments.
"""

import json
from pathlib import Path

import pytest

import app as app_module
import split
import store

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Which seeded group each fixture's cast belongs to (decision 58).
FIXTURE_GROUPS = {
    "sushi_dinner": "Sushi crew",
    "greedy_loses": "Sushi crew",
    "outings_even_split": "Weekend trip",
    "simple_dinner": "Pizza night",
}
SUSHI_PRINTED_TOTAL = 13166  # $131.66, as printed on the receipt


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "data" / "app.db"


@pytest.fixture
def client(db_path):
    return viewing_as(app_module.create_app(db_path).test_client())


def viewing_as(client, name="Alex"):
    """Decision 104: writes need a group member in X-Viewer-Id. Every request
    from this client sends `name` (Alex is in all three seed groups)."""
    client.environ_base["HTTP_X_VIEWER_ID"] = str(people_ids(client)[name])
    return client


def people_ids(client):
    return {p["name"]: p["id"] for p in client.get("/api/people").get_json()}


def group_id(client, name):
    return next(g["id"] for g in client.get("/api/groups").get_json() if g["name"] == name)


def load_fixture(key):
    return json.loads((FIXTURES / f"{key}.json").read_text())


def api_receipt(r, ids, printed=None):
    """A fixture receipt in the API's shape (names -> seeded ids)."""
    out = {"label": r["id"], "payer_id": ids[r["payer"]]}
    if "items" in r:
        out.update(kind="itemized", tax_cents=r["tax_cents"], tip_cents=r["tip_cents"],
                   items=[{"name": i["name"], "price_cents": i["price_cents"],
                           "shared_by": [ids[n] for n in i["shared_by"]]} for i in r["items"]])
    else:
        out.update(kind="even", total_cents=r["total_cents"],
                   split_evenly_among=[ids[n] for n in r["split_evenly_among"]])
    if printed is not None:
        out["printed_total_cents"] = printed
    return out


def fixture_body(client, key, printed=None):
    ids = people_ids(client)
    event = load_fixture(key)["input"]
    return {"title": key.replace("_", " "),
            "receipts": [api_receipt(r, ids, printed) for r in event["receipts"]]}


def post_fixture(client, key, printed=None, **extra):
    gid = group_id(client, FIXTURE_GROUPS[key])
    body = {**fixture_body(client, key, printed), **extra}
    return client.post(f"/api/groups/{gid}/outings", json=body)


def shares_by_name(view):
    return {p["name"]: p["share_cents"] for p in view["people"]}


def payments_by_name(view):
    return [{"payer": p["payer"]["name"], "payee": p["payee"]["name"],
             "amount_cents": p["amount_cents"]} for p in view["payments_if_settled_alone"]]


def count_rows(db_path, table):
    conn = store.connect(db_path)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


# --- the fixtures, entered through the API --------------------------------------

def test_sushi_fixture_through_api_gives_exact_shares(client):
    fixture = load_fixture("sushi_dinner")
    response = post_fixture(client, "sushi_dinner", printed=SUSHI_PRINTED_TOTAL)
    assert response.status_code == 201
    view = response.get_json()
    assert shares_by_name(view) == fixture["expected"]["shares_cents"]
    assert payments_by_name(view) == fixture["expected"]["payments"]
    assert view["total_cents"] == SUSHI_PRINTED_TOTAL
    [receipt] = view["receipts"]
    assert receipt["computed_total_cents"] == SUSHI_PRINTED_TOTAL
    assert receipt["matches_printed"] is True
    # Reading it back gives exactly the same thing.
    assert client.get(f"/api/outings/{view['id']}").get_json() == view


@pytest.mark.parametrize("key", sorted(FIXTURE_GROUPS))
def test_every_fixture_through_api(client, key):
    fixture = load_fixture(key)
    view = post_fixture(client, key).get_json()
    assert shares_by_name(view) == fixture["expected"]["shares_cents"]
    assert payments_by_name(view) == fixture["expected"]["payments"]


def test_shares_balance_and_paid_per_person(client):
    view = post_fixture(client, "sushi_dinner").get_json()
    people = {p["name"]: p for p in view["people"]}
    assert people["Alex"]["paid_cents"] == SUSHI_PRINTED_TOTAL
    assert people["Alex"]["balance_cents"] == SUSHI_PRINTED_TOTAL - 878
    assert people["Drew"]["paid_cents"] == 0
    assert people["Drew"]["balance_cents"] == -922
    assert sum(p["balance_cents"] for p in view["people"]) == 0
    # The breakdown lists what Drew had, without per-item cent amounts (decision 61).
    assert people["Drew"]["items"] == [
        {"receipt": "sushi", "name": "tofu tempura roll", "price_cents": 700, "split_ways": 1}]
    assert len(people["Alex"]["items"]) == 1  # the sake set, split 6 ways
    assert people["Alex"]["items"][0]["split_ways"] == 6


def test_mixed_receipt_kinds_match_the_engine(client):
    ids = people_ids(client)
    gid = group_id(client, "Pizza night")
    body = {"title": "Pizza and a ride", "receipts": [
        api_receipt(load_fixture("simple_dinner")["input"]["receipts"][0], ids),
        {"label": "ride", "payer_id": ids["Cam"], "kind": "even", "total_cents": 1001,
         "split_evenly_among": [ids["Alex"], ids["Bob"], ids["Cam"]]},
    ]}
    view = client.post(f"/api/groups/{gid}/outings", json=body).get_json()
    event = {"receipts": load_fixture("simple_dinner")["input"]["receipts"] + [
        {"id": "ride", "payer": "Cam", "total_cents": 1001,
         "split_evenly_among": ["Alex", "Bob", "Cam"]}]}
    assert shares_by_name(view) == split.compute_shares(event)
    assert [(p["payer"], p["payee"], p["amount_cents"]) for p in payments_by_name(view)] \
        == split.split(event)


# --- preview -------------------------------------------------------------------

def test_preview_matches_save_and_writes_nothing(client, db_path):
    gid = group_id(client, "Sushi crew")
    body = fixture_body(client, "sushi_dinner", printed=SUSHI_PRINTED_TOTAL)
    preview = client.post(f"/api/groups/{gid}/outings/preview", json=body)
    assert preview.status_code == 200
    assert count_rows(db_path, "outings") == 0
    assert count_rows(db_path, "receipts") == 0
    saved = client.post(f"/api/groups/{gid}/outings", json=body).get_json()
    for key in ("id", "group", "created_at", "status", "settle_up"):
        saved.pop(key)
    assert preview.get_json() == saved


def test_preview_rejects_what_save_rejects(client):
    gid = group_id(client, "Sushi crew")
    body = fixture_body(client, "sushi_dinner")
    body["receipts"][0]["items"][0]["price_cents"] = 7.5
    response = client.post(f"/api/groups/{gid}/outings/preview", json=body)
    assert response.status_code == 400
    assert "price_cents must be an integer" in response.get_json()["error"]


# --- receipt-total check (decision 53) -------------------------------------------

def test_printed_total_mismatch_warns_but_saves(client):
    response = post_fixture(client, "sushi_dinner", printed=SUSHI_PRINTED_TOTAL + 100)
    assert response.status_code == 201
    [receipt] = response.get_json()["receipts"]
    assert receipt["matches_printed"] is False
    assert receipt["printed_total_cents"] == SUSHI_PRINTED_TOTAL + 100
    assert receipt["computed_total_cents"] == SUSHI_PRINTED_TOTAL


def test_no_printed_total_means_no_check(client):
    [receipt] = post_fixture(client, "sushi_dinner").get_json()["receipts"]
    assert receipt["printed_total_cents"] is None
    assert receipt["matches_printed"] is None


# --- saving twice (decision 59) ------------------------------------------------

def test_same_client_key_saves_one_outing(client, db_path):
    first = post_fixture(client, "sushi_dinner", client_key="k-123")
    second = post_fixture(client, "sushi_dinner", client_key="k-123")
    assert first.status_code == 201
    assert second.status_code == 200
    assert first.get_json() == second.get_json()
    assert count_rows(db_path, "outings") == 1
    assert count_rows(db_path, "receipts") == 1


def test_same_client_key_with_different_body_is_422(client, db_path):
    first = post_fixture(client, "sushi_dinner", client_key="k-123").get_json()
    changed = post_fixture(client, "sushi_dinner", printed=SUSHI_PRINTED_TOTAL,
                           client_key="k-123")
    assert changed.status_code == 422
    assert "already used for a different outing" in changed.get_json()["error"]
    other_group = post_fixture(client, "simple_dinner", client_key="k-123")
    assert other_group.status_code == 422
    assert count_rows(db_path, "outings") == 1
    assert client.get(f"/api/outings/{first['id']}").get_json() == first


def test_same_client_key_with_reordered_keys_is_a_repeat(client, db_path):
    gid = group_id(client, "Sushi crew")
    body = {**fixture_body(client, "sushi_dinner"), "client_key": "k-9"}
    reordered = dict(reversed(list(body.items())))
    reordered["receipts"] = [dict(reversed(list(r.items()))) for r in body["receipts"]]
    assert client.post(f"/api/groups/{gid}/outings", json=body).status_code == 201
    assert client.post(f"/api/groups/{gid}/outings", json=reordered).status_code == 200
    assert count_rows(db_path, "outings") == 1


def test_different_client_keys_save_two_outings(client, db_path):
    post_fixture(client, "sushi_dinner", client_key="k-1")
    post_fixture(client, "sushi_dinner", client_key="k-2")
    assert count_rows(db_path, "outings") == 2


def test_reading_an_outing_is_deterministic(client):
    outing_id = post_fixture(client, "greedy_loses").get_json()["id"]
    first = client.get(f"/api/outings/{outing_id}").data
    second = client.get(f"/api/outings/{outing_id}").data
    assert first == second


# --- validation: 400, and nothing is written --------------------------------------

def edit(path, value):
    """A change to the sushi body: set (or with value=DELETE, remove) one field."""
    def apply(body):
        target = body
        for step in path[:-1]:
            target = target[step]
        if value is DELETE:
            del target[path[-1]]
        else:
            target[path[-1]] = value(body) if callable(value) else value
    return apply


DELETE = object()

INVALID = [
    ("no receipts", edit(["receipts"], []), "at least one receipt"),
    ("missing title", edit(["title"], DELETE), "missing title"),
    ("blank title", edit(["title"], "  "), "title must be a non-empty string"),
    ("unknown outing key", edit(["notes"], "hi"), "unknown notes"),
    ("bad date", edit(["date"], "20/11/2026"), "date must look like"),
    ("unknown receipt key", edit(["receipts", 0, "extra"], 1), "unknown extra"),
    ("bad kind", edit(["receipts", 0, "kind"], "fancy"), "kind must be"),
    ("even keys on itemized", edit(["receipts", 0, "total_cents"], 100), "unknown total_cents"),
    ("float price", edit(["receipts", 0, "items", 0, "price_cents"], 700.0),
     "price_cents must be an integer"),
    ("bool price", edit(["receipts", 0, "items", 0, "price_cents"], True),
     "price_cents must be an integer"),
    ("string tax", edit(["receipts", 0, "tax_cents"], "826"),
     "tax_cents must be a non-negative integer"),
    ("negative tip", edit(["receipts", 0, "tip_cents"], -1),
     "tip_cents must be a non-negative integer"),
    ("no items", edit(["receipts", 0, "items"], []), "items must be a non-empty list"),
    ("item missing sharers", edit(["receipts", 0, "items", 0, "shared_by"], []),
     "must be a non-empty list of names"),
    ("sharer listed twice", edit(["receipts", 0, "items", 1, "shared_by"],
                                 lambda b: b["receipts"][0]["items"][1]["shared_by"] * 2),
     "listed twice"),
    ("payer not in group", lambda b: b["receipts"][0].update(payer_id=b["_ids"]["Harper"]),
     "payer"),
    ("sharer not in group", lambda b: b["receipts"][0]["items"][0].update(
        shared_by=[b["_ids"]["Harper"]]), "not a member of this group"),
    ("bool person id", edit(["receipts", 0, "payer_id"], True), "not a member"),
    ("bad printed total", edit(["receipts", 0, "printed_total_cents"], 131.66),
     "printed_total_cents must be a positive integer"),
    ("negative person subtotal", edit(["receipts", 0, "items", 8, "price_cents"], -5000),
     "subtotal is negative after discounts"),
]


@pytest.mark.parametrize("change, message", [c[1:] for c in INVALID], ids=[c[0] for c in INVALID])
def test_invalid_outing_is_rejected_and_nothing_written(client, db_path, change, message):
    gid = group_id(client, "Sushi crew")
    body = fixture_body(client, "sushi_dinner")
    body["_ids"] = people_ids(client)
    change(body)
    del body["_ids"]
    for path in (f"/api/groups/{gid}/outings/preview", f"/api/groups/{gid}/outings"):
        response = client.post(path, json=body)
        assert response.status_code == 400, response.get_json()
        assert message in response.get_json()["error"]
    assert count_rows(db_path, "outings") == 0


def test_body_must_be_json_object(client):
    gid = group_id(client, "Sushi crew")
    response = client.post(f"/api/groups/{gid}/outings", data="nope",
                           content_type="application/json")
    assert response.status_code == 400
    assert "JSON object" in response.get_json()["error"]


def test_outing_in_unknown_group_is_404(client):
    body = fixture_body(client, "sushi_dinner")
    assert client.post("/api/groups/999/outings", json=body).status_code == 404


def test_unknown_outing_is_404(client):
    response = client.get("/api/outings/999")
    assert response.status_code == 404
    assert response.get_json() == {"error": "No such outing"}


def test_unknown_api_path_is_json_404(client):
    response = client.get("/api/nope")
    assert response.status_code == 404
    assert response.get_json() == {"error": "Not found"}


# --- people, groups and seed data --------------------------------------------------

def test_seeded_people(client):
    names = [p["name"] for p in client.get("/api/people").get_json()]
    assert names == sorted(store.SEED_PEOPLE)
    assert len(names) == 12


def test_seeded_groups_have_no_outings(client):
    groups = {g["name"]: g for g in client.get("/api/groups").get_json()}
    assert set(groups) == {"Sushi crew", "Weekend trip", "Pizza night"}
    assert groups["Sushi crew"]["member_count"] == 7
    assert all(g["outing_count"] == 0 for g in groups.values())


def test_seed_runs_once_and_reset_reseeds(db_path):
    client = viewing_as(app_module.create_app(db_path).test_client())
    ids = people_ids(client)
    client.post("/api/groups", json={"name": "Extra", "member_ids": [ids["Alex"]]})
    again = viewing_as(app_module.create_app(db_path).test_client())
    assert len(again.get("/api/groups").get_json()) == 4
    assert len(again.get("/api/people").get_json()) == 12
    store.init_db(db_path, reset=True)
    assert len(again.get("/api/groups").get_json()) == 3


def test_create_and_get_group(client):
    ids = people_ids(client)
    response = client.post("/api/groups", json={
        "name": "Book club", "member_ids": [ids["Indy"], ids["Bob"]]},
        headers={"X-Viewer-Id": str(ids["Indy"])})   # decision 104: include yourself
    assert response.status_code == 201
    group = response.get_json()
    assert group["name"] == "Book club"
    assert [m["name"] for m in group["members"]] == ["Bob", "Indy"]
    assert group["outings"] == []
    assert client.get(f"/api/groups/{group['id']}").get_json() == group


def test_group_lists_its_outings(client):
    outing = post_fixture(client, "sushi_dinner").get_json()
    group = client.get(f"/api/groups/{outing['group']['id']}").get_json()
    assert group["outings"] == [{"id": outing["id"], "title": "sushi dinner",
                                 "date": None, "total_cents": SUSHI_PRINTED_TOTAL,
                                 "status": "open"}]


@pytest.mark.parametrize("body, message", [
    ({"name": "X"}, "missing member_ids"),
    ({"name": "", "member_ids": [1]}, "name must be a non-empty string"),
    ({"name": "X", "member_ids": []}, "at least one member"),
    ({"name": "X", "member_ids": [1, 1]}, "lists someone twice"),
    ({"name": "X", "member_ids": [999]}, "no person with id 999"),
    ({"name": "X", "member_ids": [True]}, "list of person ids"),
    ({"name": "X", "member_ids": list(range(1, 12))}, "at most 10 people"),
])
def test_invalid_group_is_rejected(client, body, message):
    response = client.post("/api/groups", json=body)
    assert response.status_code == 400
    assert message in response.get_json()["error"]
    assert len(client.get("/api/groups").get_json()) == 3


def test_invite_adds_members_and_reinvite_is_a_no_op(client):
    ids = people_ids(client)
    gid = group_id(client, "Pizza night")
    group = client.post(f"/api/groups/{gid}/members",
                        json={"person_ids": [ids["Harper"]]}).get_json()
    assert [m["name"] for m in group["members"]] == ["Alex", "Bob", "Cam", "Harper"]
    again = client.post(f"/api/groups/{gid}/members",
                        json={"person_ids": [ids["Harper"], ids["Alex"]]})
    assert again.status_code == 200
    assert again.get_json()["members"] == group["members"]


def test_invite_past_ten_is_rejected(client):
    ids = people_ids(client)
    gid = group_id(client, "Sushi crew")  # 7 members
    extra = [ids[n] for n in ("Bob", "Cam", "Harper", "Indy")]
    response = client.post(f"/api/groups/{gid}/members", json={"person_ids": extra})
    assert response.status_code == 400
    assert "at most 10 people" in response.get_json()["error"]
    assert len(client.get(f"/api/groups/{gid}").get_json()["members"]) == 7


def test_invite_to_unknown_group_is_404(client):
    response = client.post("/api/groups/999/members", json={"person_ids": [1]})
    assert response.status_code == 404


# --- sample receipts (decision 64) ---------------------------------------------------

def test_samples_list_the_fixtures(client):
    samples = {s["key"]: s for s in client.get("/api/samples").get_json()}
    assert set(samples) == set(FIXTURE_GROUPS)
    assert samples["sushi_dinner"]["receipt_count"] == 1
    assert samples["sushi_dinner"]["people"] == [
        "Alex", "Blair", "Casey", "Drew", "Emery", "Finley", "Gray"]


def test_imported_sample_gives_the_fixture_shares(client):
    gid = group_id(client, "Sushi crew")
    sample = client.get(f"/api/samples/sushi_dinner?group_id={gid}").get_json()
    assert sample["receipts"][0]["printed_total_cents"] is None
    sample["receipts"][0]["printed_total_cents"] = SUSHI_PRINTED_TOTAL
    view = client.post(f"/api/groups/{gid}/outings", json=sample).get_json()
    assert shares_by_name(view) == load_fixture("sushi_dinner")["expected"]["shares_cents"]
    assert view["receipts"][0]["matches_printed"] is True


def test_sample_for_the_wrong_group_names_who_is_missing(client):
    gid = group_id(client, "Pizza night")
    response = client.get(f"/api/samples/outings_even_split?group_id={gid}")
    assert response.status_code == 400
    assert response.get_json()["error"] == (
        "This sample includes Harper, Indy, Jordan, who are not in this group")


def test_sample_errors(client):
    gid = group_id(client, "Sushi crew")
    assert client.get("/api/samples/sushi_dinner").status_code == 400
    assert client.get(f"/api/samples/nope?group_id={gid}").status_code == 404
    assert client.get(f"/api/samples/sushi_dinner?group_id=999").status_code == 404


# --- receipt total before anyone is tapped (decision 66) ------------------------------

def amounts_only(r, printed=None):
    """A fixture receipt as step 3 sends it: amounts, no payer or sharers."""
    if "items" in r:
        body = {"kind": "itemized", "tax_cents": r["tax_cents"], "tip_cents": r["tip_cents"],
                "items": [{"name": i["name"], "price_cents": i["price_cents"]} for i in r["items"]]}
    else:
        body = {"kind": "even", "total_cents": r["total_cents"]}
    if printed is not None:
        body["printed_total_cents"] = printed
    return body


def test_receipt_total_of_sushi_matches_printed(client):
    receipt = load_fixture("sushi_dinner")["input"]["receipts"][0]
    response = client.post("/api/receipt-total", json=amounts_only(receipt, SUSHI_PRINTED_TOTAL))
    assert response.status_code == 200
    assert response.get_json() == {"computed_total_cents": SUSHI_PRINTED_TOTAL,
                                   "printed_total_cents": SUSHI_PRINTED_TOTAL,
                                   "matches_printed": True}


def test_receipt_total_mismatch_and_no_printed_total(client):
    receipt = load_fixture("sushi_dinner")["input"]["receipts"][0]
    off = client.post("/api/receipt-total", json=amounts_only(receipt, SUSHI_PRINTED_TOTAL + 1))
    assert off.get_json()["matches_printed"] is False
    none = client.post("/api/receipt-total", json=amounts_only(receipt))
    assert none.get_json()["matches_printed"] is None
    assert none.get_json()["computed_total_cents"] == SUSHI_PRINTED_TOTAL


@pytest.mark.parametrize("key", sorted(FIXTURE_GROUPS))
def test_receipt_total_agrees_with_saved_outing(client, key):
    view = post_fixture(client, key).get_json()
    for r, saved in zip(load_fixture(key)["input"]["receipts"], view["receipts"]):
        response = client.post("/api/receipt-total", json=amounts_only(r))
        assert response.get_json()["computed_total_cents"] == saved["computed_total_cents"]


@pytest.mark.parametrize("body, message", [
    ({"kind": "itemized", "items": [{"name": "Tea", "price_cents": 1.5}],
      "tax_cents": 0, "tip_cents": 0}, "receipt item 1: price_cents must be an integer"),
    ({"kind": "itemized", "items": [{"name": "Tea", "price_cents": True}],
      "tax_cents": 0, "tip_cents": 0}, "receipt item 1: price_cents must be an integer"),
    ({"kind": "itemized", "items": [], "tax_cents": 0, "tip_cents": 0},
     "receipt: items must be a non-empty list"),
    ({"kind": "itemized", "items": [{"name": "Coupon", "price_cents": -500}],
      "tax_cents": 0, "tip_cents": 0}, "receipt: item subtotal must be positive"),
    ({"kind": "itemized", "items": [{"name": "Tea", "price_cents": 500, "shared_by": [1]}],
      "tax_cents": 0, "tip_cents": 0}, "receipt item 1: unknown shared_by"),
    ({"kind": "even", "total_cents": 0}, "receipt: total_cents must be a positive integer"),
    ({"kind": "even", "total_cents": 500, "printed_total_cents": "5.00"},
     "receipt: printed_total_cents must be a positive integer or null"),
    ({"kind": "even"}, "receipt: missing total_cents"),
    ({"kind": "split"}, 'kind must be "itemized" or "even"'),
])
def test_receipt_total_rejects_bad_amounts(client, body, message):
    response = client.post("/api/receipt-total", json=body)
    assert response.status_code == 400
    assert response.get_json() == {"error": message}


# --- serving the built frontend (decision 46) ---------------------------------------

@pytest.fixture
def dist(tmp_path):
    folder = tmp_path / "dist"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text("<!doctype html><div id=root></div>")
    (folder / "assets" / "app.js").write_text("console.log('hi')")
    return folder


def test_frontend_index_and_deep_link_refresh(db_path, dist):
    client = app_module.create_app(db_path, dist_dir=dist).test_client()
    for path in ("/", "/outings/new", "/outings/3"):
        response = client.get(path)
        assert response.status_code == 200
        assert b"<div id=root>" in response.data


def test_frontend_static_asset(db_path, dist):
    client = app_module.create_app(db_path, dist_dir=dist).test_client()
    response = client.get("/assets/app.js")
    assert response.status_code == 200
    assert response.data == b"console.log('hi')"


def test_unknown_api_path_stays_json_404_with_frontend(db_path, dist):
    client = app_module.create_app(db_path, dist_dir=dist).test_client()
    for path in ("/api", "/api/nope", "/api/outings/abc"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.get_json() == {"error": "Not found"}


def test_frontend_not_built_says_how_to_build(db_path, tmp_path):
    client = app_module.create_app(db_path, dist_dir=tmp_path / "missing").test_client()
    response = client.get("/")
    assert response.status_code == 503
    assert b"npm run build" in response.data
