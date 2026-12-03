"""App API: groups, people and outings over JSON (phase 2).

    python app.py                 # http://127.0.0.1:8000, data in data/app.db
    python app.py --reset         # delete and reseed data/app.db first

The app never computes shares, balances or payments: it builds split.py's
event format from what people typed and asks split.py. Amounts are integer
cents in and out.
"""

import argparse
import json
from datetime import date as Date
from pathlib import Path

from flask import Flask, g, jsonify, request, send_from_directory

import split
import store

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "tests" / "fixtures"   # decision 64: samples are the hand-checked fixtures
DIST = ROOT / "frontend" / "dist"        # the built React app (decision 46)
MAX_MEMBERS = split.MAX_PEOPLE           # a group settles up as one event (decision 50)

OUTING_KEYS = {"title", "receipts"}
OUTING_OPTIONAL = {"date", "client_key"}
ITEMIZED_KEYS = {"label", "payer_id", "kind", "items", "tax_cents", "tip_cents"}
EVEN_KEYS = {"label", "payer_id", "kind", "total_cents", "split_evenly_among"}
RECEIPT_OPTIONAL = {"printed_total_cents"}
ITEM_KEYS = {"name", "price_cents", "shared_by"}
TOTAL_ITEMIZED_KEYS = {"kind", "items", "tax_cents", "tip_cents"}
TOTAL_EVEN_KEYS = {"kind", "total_cents"}
TOTAL_ITEM_KEYS = {"name", "price_cents"}


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def create_app(db_path, dist_dir=DIST):
    dist_dir = Path(dist_dir)
    app = Flask(__name__, static_folder=None)
    app.json.sort_keys = False
    store.init_db(db_path)

    def db():
        if "db" not in g:
            g.db = store.connect(db_path)
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.errorhandler(ApiError)
    def api_error(error):
        return jsonify(error=error.message), error.status

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify(error="Not found"), 404

    @app.errorhandler(405)
    def not_allowed(_error):
        return jsonify(error="Method not allowed"), 405

    # --- people and groups ---------------------------------------------------

    @app.get("/api/people")
    def people():
        return jsonify(store.list_people(db()))

    @app.get("/api/groups")
    def groups():
        return jsonify(store.list_groups(db()))

    @app.post("/api/groups")
    def create_group():
        body = json_body()
        check_keys(body, {"name", "member_ids"}, set(), "group")
        name = text(body["name"], "name")
        ids = person_ids(db(), body["member_ids"], "member_ids")
        if not ids:
            raise ApiError("A group needs at least one member")
        if len(ids) > MAX_MEMBERS:
            raise ApiError(f"A group can have at most {MAX_MEMBERS} people")
        conn = db()
        with store.transaction(conn):
            group_id = store.insert_group(conn, name, ids)
        return jsonify(group_detail(conn, group_id)), 201

    @app.get("/api/groups/<int:group_id>")
    def group(group_id):
        return jsonify(group_detail(db(), group_id))

    @app.get("/api/groups/<int:group_id>/balances")
    def balances(group_id):
        return jsonify(group_balances(db(), group_id))

    @app.get("/api/people/<int:person_id>/groups")
    def person_groups(person_id):
        """Home (decision 77): the viewer's groups, each with their net balance."""
        conn = db()
        if not store.existing_person_ids(conn, [person_id]):
            raise ApiError("No such person", 404)
        result = []
        for g in store.groups_for_person(conn, person_id):
            view = group_balances(conn, g["id"])
            mine = next(p for p in view["people"] if p["id"] == person_id)
            result.append({"id": g["id"], "name": g["name"],
                           "members": store.group_members(conn, g["id"]),
                           "outing_count": g["outing_count"],
                           "unsettled_outing_count": view["unsettled_outing_count"],
                           "balance_cents": mine["balance_cents"]})
        return jsonify(result)

    @app.post("/api/groups/<int:group_id>/members")
    def invite(group_id):
        body = json_body()
        check_keys(body, {"person_ids"}, set(), "invite")
        conn = db()
        ids = person_ids(conn, body["person_ids"], "person_ids")
        with store.transaction(conn):
            require_group(conn, group_id)
            current = {m["id"] for m in store.group_members(conn, group_id)}
            if len(current | set(ids)) > MAX_MEMBERS:
                raise ApiError(f"A group can have at most {MAX_MEMBERS} people")
            store.add_members(conn, group_id, ids)
        return jsonify(group_detail(conn, group_id))

    # --- sample receipts -----------------------------------------------------

    @app.get("/api/samples")
    def samples():
        result = []
        for path in sorted(FIXTURES.glob("*.json")):
            fixture = json.loads(path.read_text())
            event = fixture["input"]
            result.append({
                "key": path.stem,
                "description": fixture.get("description", ""),
                "receipt_count": len(event["receipts"]),
                "people": sorted(event_people(event)),
            })
        return jsonify(result)

    @app.get("/api/samples/<key>")
    def sample(key):
        path = FIXTURES / f"{key}.json"
        if path.parent != FIXTURES or not path.is_file():
            raise ApiError("No such sample", 404)
        group_id = request.args.get("group_id", type=int)
        if group_id is None:
            raise ApiError("group_id is required")
        conn = db()
        require_group(conn, group_id)
        ids = {m["name"]: m["id"] for m in store.group_members(conn, group_id)}
        event = json.loads(path.read_text())["input"]
        missing = sorted(event_people(event) - set(ids))
        if missing:
            raise ApiError(f"This sample includes {', '.join(missing)}, who "
                           f"{'is' if len(missing) == 1 else 'are'} not in this group")
        return jsonify({"title": event.get("description", key),
                        "receipts": [sample_receipt(r, ids) for r in event["receipts"]]})

    # --- outings -------------------------------------------------------------

    @app.post("/api/groups/<int:group_id>/outings/preview")
    def preview(group_id):
        """The full outing view for a draft. Writes nothing."""
        conn = db()
        outing, names = checked_outing(conn, group_id, json_body())
        return jsonify(outing_view(outing, names, draft_receipt_ids(outing)))

    @app.post("/api/groups/<int:group_id>/outings")
    def create_outing(group_id):
        conn = db()
        body = json_body()
        outing, _names = checked_outing(conn, group_id, body)
        client_key = body.get("client_key")
        client_body = None
        if client_key is not None:
            text(client_key, "client_key")
            client_body = canonical({"group_id": group_id,
                                     **{k: v for k, v in body.items() if k != "client_key"}})
        # Decision 59: one Save, at most one outing. The check and the insert
        # happen under one write lock, so two copies of the same request can't
        # both see "no outing yet". A key reused for a different request is
        # refused, like the service does for a reused token (decision 3).
        with store.transaction(conn):
            existing = client_key and store.outing_for_key(conn, client_key)
            if existing and existing[1] != client_body:
                raise ApiError("This client_key was already used for a different outing", 422)
            if existing:
                outing_id, status = existing[0], 200
            else:
                outing_id = store.insert_outing(conn, group_id, outing, client_key, client_body)
                status = 201
        return jsonify(saved_outing_view(conn, outing_id)), status

    @app.get("/api/outings/<int:outing_id>")
    def get_outing(outing_id):
        return jsonify(saved_outing_view(db(), outing_id))

    @app.post("/api/receipt-total")
    def receipt_total():
        """One receipt's total before anyone is tapped (decision 66). Step 3
        checks it against the printed total; preview needs sharers, this doesn't."""
        receipt, printed = checked_amounts(json_body())
        computed = split.receipt_total(receipt)
        return jsonify({"computed_total_cents": computed,
                        "printed_total_cents": printed,
                        "matches_printed": None if printed is None else printed == computed})

    # --- the built frontend --------------------------------------------------

    @app.get("/")
    @app.get("/<path:path>")
    def frontend(path=""):
        """Serve frontend/dist. Any page path gets index.html, so refreshing
        /outings/3 loads the app and React Router shows the right page."""
        if path == "api" or path.startswith("api/"):
            raise ApiError("Not found", 404)
        if not (dist_dir / "index.html").is_file():
            return ("Frontend not built: run `npm install && npm run build` in frontend/",
                    503, {"Content-Type": "text/plain; charset=utf-8"})
        if path and (dist_dir / path).is_file():
            return send_from_directory(dist_dir, path)
        return send_from_directory(dist_dir, "index.html")

    return app


# --- request checking ----------------------------------------------------------

def json_body():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ApiError("The request body must be a JSON object")
    return body


def canonical(obj):
    """One spelling per JSON value, so key order or spacing can't make an
    honest retry look like a different request."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def check_keys(obj, required, optional, where):
    if not isinstance(obj, dict):
        raise ApiError(f"{where} must be an object")
    missing = sorted(required - set(obj))
    unknown = sorted(set(obj) - required - optional)
    if missing:
        raise ApiError(f"{where}: missing {', '.join(missing)}")
    if unknown:
        raise ApiError(f"{where}: unknown {', '.join(unknown)}")


def text(value, where):
    if not isinstance(value, str) or not value.strip():
        raise ApiError(f"{where} must be a non-empty string")
    return value.strip()


def is_id(value):
    # split.is_cents is "an int that isn't a bool"; True would otherwise act as id 1.
    return split.is_cents(value) and value > 0


def person_ids(conn, ids, where):
    if not isinstance(ids, list) or not all(is_id(i) for i in ids):
        raise ApiError(f"{where} must be a list of person ids")
    if len(set(ids)) != len(ids):
        raise ApiError(f"{where} lists someone twice")
    unknown = sorted(set(ids) - store.existing_person_ids(conn, ids)) if ids else []
    if unknown:
        raise ApiError(f"{where}: no person with id {', '.join(map(str, unknown))}")
    return ids


def require_group(conn, group_id):
    group = store.get_group(conn, group_id)
    if group is None:
        raise ApiError("No such group", 404)
    return group


def checked_outing(conn, group_id, body):
    """Check an outing body and return (outing, names).

    The app checks the shape and that everyone is in the group; split.validate
    checks the amounts and the math (positive totals, no negative person
    subtotal after discounts, at most 10 people).
    """
    require_group(conn, group_id)
    members = {m["id"]: m["name"] for m in store.group_members(conn, group_id)}

    def member(pid, where):
        if not is_id(pid) or pid not in members:
            raise ApiError(f"{where}: {pid!r} is not a member of this group")
        return pid

    def members_list(ids, where):
        if not isinstance(ids, list):
            raise ApiError(f"{where} must be a list of person ids")
        return [member(pid, where) for pid in ids]

    check_keys(body, OUTING_KEYS, OUTING_OPTIONAL, "outing")
    date = body.get("date")
    if date is not None:
        date = text(date, "date")
        try:
            Date.fromisoformat(date)
        except ValueError:
            raise ApiError("date must look like 2026-11-20")
    outing = {"title": text(body["title"], "title"), "date": date, "receipts": []}
    receipts = body["receipts"]
    if not isinstance(receipts, list) or not receipts:
        raise ApiError("An outing needs at least one receipt")

    for n, raw in enumerate(receipts, start=1):
        where = f"receipt {n}"
        kind = raw.get("kind") if isinstance(raw, dict) else None
        if kind not in ("itemized", "even"):
            raise ApiError(f'{where}: kind must be "itemized" or "even"')
        check_keys(raw, ITEMIZED_KEYS if kind == "itemized" else EVEN_KEYS,
                   RECEIPT_OPTIONAL, where)
        printed = printed_total(raw, where)
        receipt = {"label": text(raw["label"], f"{where} label"),
                   "payer_id": member(raw["payer_id"], f"{where} payer"),
                   "kind": kind, "printed_total_cents": printed}
        if kind == "even":
            receipt["total_cents"] = raw["total_cents"]
            receipt["split_evenly_among"] = members_list(
                raw["split_evenly_among"], f"{where} split_evenly_among")
        else:
            receipt["tax_cents"] = raw["tax_cents"]
            receipt["tip_cents"] = raw["tip_cents"]
            if not isinstance(raw["items"], list):
                raise ApiError(f"{where}: items must be a list")
            receipt["items"] = []
            for i, item in enumerate(raw["items"], start=1):
                check_keys(item, ITEM_KEYS, set(), f"{where} item {i}")
                receipt["items"].append({
                    "name": item["name"], "price_cents": item["price_cents"],
                    "shared_by": members_list(item["shared_by"], f"{where} item {i} shared_by"),
                })
        outing["receipts"].append(receipt)

    try:
        split.validate(store.outing_event(outing, members, draft_receipt_ids(outing)))
    except split.InvalidEvent as error:
        raise ApiError(str(error))
    return outing, members


def printed_total(raw, where):
    printed = raw.get("printed_total_cents")
    if printed is not None and not (split.is_cents(printed) and printed > 0):
        raise ApiError(f"{where}: printed_total_cents must be a positive integer or null")
    return printed


def checked_amounts(body):
    """Check a receipt's amounts only (no payer, no sharers) and return it in
    split.py's format plus the printed total.

    split.validate needs a payer and sharers, so one placeholder person stands
    in for all of them. It only lets the engine check the amounts; with one
    person, no share is computed from it.
    """
    kind = body.get("kind")
    if kind not in ("itemized", "even"):
        raise ApiError('kind must be "itemized" or "even"')
    check_keys(body, TOTAL_ITEMIZED_KEYS if kind == "itemized" else TOTAL_EVEN_KEYS,
               RECEIPT_OPTIONAL, "receipt")
    printed = printed_total(body, "receipt")
    who = ["?"]
    receipt = {"id": "R", "payer": who[0]}
    if kind == "even":
        receipt.update(total_cents=body["total_cents"], split_evenly_among=who)
    else:
        if not isinstance(body["items"], list):
            raise ApiError("receipt: items must be a list")
        items = []
        for i, item in enumerate(body["items"], start=1):
            check_keys(item, TOTAL_ITEM_KEYS, set(), f"receipt item {i}")
            items.append({**item, "shared_by": who})
        receipt.update(items=items, tax_cents=body["tax_cents"], tip_cents=body["tip_cents"])
    try:
        split.validate({"receipts": [receipt]})
    except split.InvalidEvent as error:
        raise ApiError(str(error).replace("receipt 'R'", "receipt"))
    return receipt, printed


def draft_receipt_ids(outing):
    """Event receipt ids for an outing that isn't saved yet."""
    return [f"#{n} {r['label']}" for n, r in enumerate(outing["receipts"], start=1)]


# --- views ---------------------------------------------------------------------

def group_detail(conn, group_id):
    group = require_group(conn, group_id)
    outings = []
    for outing_id in store.group_outing_ids(conn, group_id):
        view = saved_outing_view(conn, outing_id)
        outings.append({key: view[key] for key in ("id", "title", "date", "total_cents")})
    return {**group, "members": store.group_members(conn, group_id), "outings": outings}


def group_balances(conn, group_id):
    """Running balances across a group's unsettled outings (decisions 49, 50).

    All unsettled outings become one split.py event, the same event a W3
    settle-up hands the runner, so the preview is exactly what would be sent.
    Rounding therefore happens once across the group: a group share can be 1
    cent off the sum of the outings' own shares (decision 16).
    """
    group = require_group(conn, group_id)
    members = store.group_members(conn, group_id)
    names = {p["id"]: p["name"] for p in store.list_people(conn)}
    ids = {name: pid for pid, name in names.items()}
    receipts, separately = [], 0
    outing_ids = store.unsettled_outing_ids(conn, group_id)
    for outing_id in outing_ids:
        outing = store.load_outing(conn, outing_id)
        receipt_ids = [f"o{outing_id}/r{r['id']}" for r in outing["receipts"]]
        event = store.outing_event(outing, names, receipt_ids)
        receipts.extend(event["receipts"])
        # Counting payments, not money math: how many requests settling each
        # outing on its own would take, to compare with the netted list.
        separately += len(split.settle(split.balances(event, split.compute_shares(event))))

    shares, balances, payments, paid = {}, {}, [], {}
    if receipts:  # split.py needs at least one receipt
        event = {"receipts": receipts}
        shares = split.compute_shares(event)
        balances = split.balances(event, shares)
        payments = split.settle(balances)
        for r in receipts:
            paid[r["payer"]] = paid.get(r["payer"], 0) + split.receipt_total(r)

    # Every member is listed; someone in no unsettled outing is all zeros.
    # Anyone in an outing is always a member (outings only accept members).
    people = sorted({m["name"] for m in members} | set(shares))
    return {
        "group": group,
        "unsettled_outing_count": len(outing_ids),
        "people": [{"id": ids[name], "name": name, "share_cents": shares.get(name, 0),
                    "paid_cents": paid.get(name, 0), "balance_cents": balances.get(name, 0)}
                   for name in people],
        "payments": [{"payer": {"id": ids[payer], "name": payer},
                      "payee": {"id": ids[payee], "name": payee}, "amount_cents": amount}
                     for payer, payee, amount in payments],
        "payments_if_settled_separately_count": separately,
    }


def saved_outing_view(conn, outing_id):
    outing = store.load_outing(conn, outing_id)
    if outing is None:
        raise ApiError("No such outing", 404)
    group = store.get_group(conn, outing["group_id"])
    # Look names up among all people, so a saved outing always renders.
    names = {p["id"]: p["name"] for p in store.list_people(conn)}
    receipt_ids = [f"o{outing_id}/r{r['id']}" for r in outing["receipts"]]
    view = outing_view(outing, names, receipt_ids)
    return {"id": outing_id, "group": group, "created_at": outing["created_at"], **view}


def outing_view(outing, names, receipt_ids):
    """What the review screen and outing detail show. All money from split.py.

    Payments are only what this outing would need on its own: a settle-up nets
    every unsettled outing in the group together (decisions 49, 65).
    """
    event = store.outing_event(outing, names, receipt_ids)
    shares = split.compute_shares(event)
    balances = split.balances(event, shares)
    ids = {name: pid for pid, name in names.items()}

    def person(pid):
        return {"id": pid, "name": names[pid]}

    receipts, paid, had = [], {}, {name: [] for name in shares}
    for receipt, entry in zip(outing["receipts"], event["receipts"]):
        computed = split.receipt_total(entry)
        printed = receipt["printed_total_cents"]
        out = {"label": receipt["label"], "payer": person(receipt["payer_id"]),
               "kind": receipt["kind"]}
        if receipt["kind"] == "even":
            out["total_cents"] = receipt["total_cents"]
            out["split_evenly_among"] = [person(p) for p in receipt["split_evenly_among"]]
            for name in entry["split_evenly_among"]:
                had[name].append({"receipt": receipt["label"], "name": receipt["label"],
                                  "price_cents": receipt["total_cents"],
                                  "split_ways": len(entry["split_evenly_among"])})
        else:
            out["items"] = [{"name": item["name"], "price_cents": item["price_cents"],
                             "shared_by": [person(p) for p in item["shared_by"]]}
                            for item in receipt["items"]]
            out["tax_cents"] = receipt["tax_cents"]
            out["tip_cents"] = receipt["tip_cents"]
            for item in entry["items"]:
                for name in item["shared_by"]:
                    had[name].append({"receipt": receipt["label"], "name": item["name"],
                                      "price_cents": item["price_cents"],
                                      "split_ways": len(item["shared_by"])})
        out["printed_total_cents"] = printed
        out["computed_total_cents"] = computed
        out["matches_printed"] = None if printed is None else printed == computed
        receipts.append(out)
        paid[entry["payer"]] = paid.get(entry["payer"], 0) + computed

    return {
        "title": outing["title"],
        "date": outing["date"],
        "receipts": receipts,
        "total_cents": sum(r["computed_total_cents"] for r in receipts),
        "people": [
            {"id": ids[name], "name": name, "share_cents": shares[name],
             "paid_cents": paid.get(name, 0), "balance_cents": balances[name],
             "items": had[name]}
            for name in sorted(shares)
        ],
        "payments_if_settled_alone": [
            {"payer": person(ids[payer]), "payee": person(ids[payee]), "amount_cents": amount}
            for payer, payee, amount in split.settle(balances)
        ],
    }


# --- samples -------------------------------------------------------------------

def event_people(event):
    people = set()
    for r in event["receipts"]:
        people.add(r["payer"])
        if "items" in r:
            for item in r["items"]:
                people.update(item["shared_by"])
        else:
            people.update(r["split_evenly_among"])
    return people


def sample_receipt(r, ids):
    """A fixture receipt in the API's shape. Fixtures carry no printed total."""
    out = {"label": r["id"], "payer_id": ids[r["payer"]]}
    if "items" in r:
        out["kind"] = "itemized"
        out["items"] = [{"name": i["name"], "price_cents": i["price_cents"],
                         "shared_by": [ids[n] for n in i["shared_by"]]} for i in r["items"]]
        out["tax_cents"] = r["tax_cents"]
        out["tip_cents"] = r["tip_cents"]
    else:
        out["kind"] = "even"
        out["total_cents"] = r["total_cents"]
        out["split_evenly_among"] = [ids[n] for n in r["split_evenly_among"]]
    out["printed_total_cents"] = None
    return out


def main():
    parser = argparse.ArgumentParser(description="Bill splitter app API")
    parser.add_argument("--db", default=str(ROOT / "data" / "app.db"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reset", action="store_true",
                        help="delete and reseed the app database first")
    args = parser.parse_args()
    store.init_db(args.db, reset=args.reset)
    create_app(args.db).run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
