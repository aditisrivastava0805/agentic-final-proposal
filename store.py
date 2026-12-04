"""The app's SQLite database (app.db): schema, seed data, reads and writes.

No money math here. Shares, balances and payments come from split.py; this
module only stores what people typed and turns it into split.py's event format.

Every table is STRICT: SQLite then refuses a float or a string in an INTEGER
column, so "money is integer cents" is enforced by the database too.
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
) STRICT;

CREATE TABLE IF NOT EXISTS groups (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL,
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS memberships (
    group_id  INTEGER NOT NULL REFERENCES groups(id),
    person_id INTEGER NOT NULL REFERENCES people(id),
    PRIMARY KEY (group_id, person_id)
) STRICT;

CREATE TABLE IF NOT EXISTS outings (
    id         INTEGER PRIMARY KEY,
    group_id   INTEGER NOT NULL REFERENCES groups(id),
    title      TEXT NOT NULL,
    date       TEXT,
    created_at TEXT NOT NULL,
    client_key TEXT UNIQUE,
    client_body TEXT,   -- canonical JSON of the request that used client_key
    CHECK ((client_key IS NULL) = (client_body IS NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS receipts (
    id                  INTEGER PRIMARY KEY,
    outing_id           INTEGER NOT NULL REFERENCES outings(id),
    position            INTEGER NOT NULL,
    label               TEXT NOT NULL,
    payer_id            INTEGER NOT NULL REFERENCES people(id),
    kind                TEXT NOT NULL CHECK (kind IN ('itemized', 'even')),
    tax_cents           INTEGER,
    tip_cents           INTEGER,
    total_cents         INTEGER,
    printed_total_cents INTEGER,
    CHECK ((kind = 'itemized' AND tax_cents IS NOT NULL AND tip_cents IS NOT NULL
                              AND total_cents IS NULL)
        OR (kind = 'even'     AND total_cents IS NOT NULL
                              AND tax_cents IS NULL AND tip_cents IS NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY,
    receipt_id  INTEGER NOT NULL REFERENCES receipts(id),
    position    INTEGER NOT NULL,
    name        TEXT NOT NULL,
    price_cents INTEGER NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS item_sharers (
    item_id   INTEGER NOT NULL REFERENCES items(id),
    person_id INTEGER NOT NULL REFERENCES people(id),
    PRIMARY KEY (item_id, person_id)
) STRICT;

CREATE TABLE IF NOT EXISTS even_sharers (
    receipt_id INTEGER NOT NULL REFERENCES receipts(id),
    person_id  INTEGER NOT NULL REFERENCES people(id),
    PRIMARY KEY (receipt_id, person_id)
) STRICT;

-- W3: one row per Approve. The event the runner gets is stored here, so a
-- Resume rewrites exactly the same file (the runner refuses a changed one).
CREATE TABLE IF NOT EXISTS settle_ups (
    id             INTEGER PRIMARY KEY,
    group_id       INTEGER NOT NULL REFERENCES groups(id),
    client_key     TEXT NOT NULL UNIQUE,   -- decision 51: one Approve, one settle-up
    client_body    TEXT NOT NULL,          -- canonical JSON of the request
    event_json     TEXT NOT NULL,
    run_db         TEXT NOT NULL,          -- relative to the data folder (decision 47)
    payment_count  INTEGER NOT NULL,
    crash_on_step  INTEGER,                -- --demo only (decision 55)
    created_at     TEXT NOT NULL,
    completed_at   TEXT,                   -- set once every payment is delivered
    last_exit_code INTEGER,
    seeded         INTEGER NOT NULL DEFAULT 0 CHECK (seeded IN (0, 1))
                   -- X1: --demo sample history, inserted directly, never sent
) STRICT;

-- At most one unfinished settle-up per group, enforced by the database, so
-- two simultaneous Approves can't both get through.
CREATE UNIQUE INDEX IF NOT EXISTS one_unfinished_settle_up_per_group
    ON settle_ups (group_id) WHERE completed_at IS NULL;

-- An outing is in at most one settle-up (outing_id is the key), and being
-- here is what locks it (decision 52).
CREATE TABLE IF NOT EXISTS settle_up_outings (
    outing_id    INTEGER PRIMARY KEY REFERENCES outings(id),
    settle_up_id INTEGER NOT NULL REFERENCES settle_ups(id)
) STRICT;

-- S-A (decision 106): a delivered payment request someone recorded as paid.
-- A payment is one runner step, so (settle-up, step position) names it. The
-- primary key allows one row per payment, so a repeated "mark paid" can never
-- add a second one. Unmarking deletes the row. IF NOT EXISTS: an older app.db
-- gains this table on the next start, without --reset.
CREATE TABLE IF NOT EXISTS payment_marks (
    settle_up_id INTEGER NOT NULL REFERENCES settle_ups(id),
    position     INTEGER NOT NULL CHECK (position >= 1),
    marked_by    INTEGER NOT NULL REFERENCES people(id),
    marked_at    TEXT NOT NULL,
    PRIMARY KEY (settle_up_id, position)
) STRICT;
"""

# Decision 52: a locked outing's rows can't change, whatever code path tries.
# For each table, the SQL that finds the outing a row belongs to ({r} is OLD
# or NEW). There is no edit endpoint yet (S4); one added later inherits this.
OUTING_OF_ROW = {
    "outings": "{r}.id",
    "receipts": "{r}.outing_id",
    "items": "(SELECT outing_id FROM receipts WHERE id = {r}.receipt_id)",
    "item_sharers": "(SELECT r.outing_id FROM items i JOIN receipts r ON r.id = i.receipt_id"
                    " WHERE i.id = {r}.item_id)",
    "even_sharers": "(SELECT outing_id FROM receipts WHERE id = {r}.receipt_id)",
}


def lock_triggers():
    sql = []
    for table, outing_of in OUTING_OF_ROW.items():
        rows = {"INSERT": ["NEW"], "UPDATE": ["OLD", "NEW"], "DELETE": ["OLD"]}
        for op, aliases in rows.items():
            if table == "outings" and op == "INSERT":
                continue  # a new outing can't be in a settle-up yet
            locked = " OR ".join(
                f"EXISTS (SELECT 1 FROM settle_up_outings WHERE outing_id = {outing_of.format(r=a)})"
                for a in aliases)
            sql.append(
                f"CREATE TRIGGER IF NOT EXISTS lock_{table}_{op.lower()}"
                f" BEFORE {op} ON {table} WHEN {locked}"
                f" BEGIN SELECT RAISE(ABORT, 'outing is locked'); END;")
    return "\n".join(sql)

# Decision 58: every name used in the hand-checked fixtures, and one group per
# fixture cast, each at most 10 people. No outings, so empty states show.
SEED_PEOPLE = [
    "Alex", "Blair", "Bob", "Cam", "Casey", "Drew",
    "Emery", "Finley", "Gray", "Harper", "Indy", "Jordan",
]
SEED_GROUPS = [
    ("Sushi crew", ["Alex", "Blair", "Casey", "Drew", "Emery", "Finley", "Gray"]),
    ("Weekend trip", ["Alex", "Harper", "Indy", "Jordan"]),
    ("Pizza night", ["Alex", "Bob", "Cam"]),
]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path):
    """One connection per request. Autocommit mode: transactions are explicit."""
    conn = sqlite3.connect(path, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def transaction(conn):
    """BEGIN IMMEDIATE takes the write lock up front, so a check-then-insert
    (such as "does this client_key exist yet?") can't interleave with another
    request doing the same. Everything inside commits together or not at all."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def init_db(path, reset=False):
    """Create the database (and seed it) if it doesn't exist yet."""
    path = Path(path)
    if reset and path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists()
    conn = connect(path)
    try:
        conn.executescript(SCHEMA)
        conn.executescript(lock_triggers())
        add_missing_columns(conn)
        if fresh:
            seed(conn)
    finally:
        conn.close()


def add_missing_columns(conn):
    """An app.db made before X1 has no settle_ups.seeded; add it, so an
    existing data folder keeps working without --reset."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(settle_ups)")}
    if "seeded" not in columns:
        conn.execute("ALTER TABLE settle_ups ADD COLUMN seeded INTEGER NOT NULL DEFAULT 0"
                     " CHECK (seeded IN (0, 1))")


def seed(conn):
    with transaction(conn):
        for name in SEED_PEOPLE:
            conn.execute("INSERT INTO people (name) VALUES (?)", (name,))
        for group_name, members in SEED_GROUPS:
            ids = [person_id(conn, name) for name in members]
            insert_group(conn, group_name, ids)


# --- people and groups -------------------------------------------------------

def person_id(conn, name):
    row = conn.execute("SELECT id FROM people WHERE name = ?", (name,)).fetchone()
    return row["id"] if row else None


def list_people(conn):
    rows = conn.execute("SELECT id, name FROM people ORDER BY name").fetchall()
    return [dict(row) for row in rows]


def existing_person_ids(conn, ids):
    marks = ",".join("?" * len(ids))
    rows = conn.execute(f"SELECT id FROM people WHERE id IN ({marks})", ids).fetchall()
    return {row["id"] for row in rows}


def insert_group(conn, name, member_ids):
    """Call inside a transaction."""
    group_id = conn.execute(
        "INSERT INTO groups (name, created_at) VALUES (?, ?)", (name, now())
    ).lastrowid
    add_members(conn, group_id, member_ids)
    return group_id


def add_members(conn, group_id, person_ids):
    conn.executemany(
        "INSERT OR IGNORE INTO memberships (group_id, person_id) VALUES (?, ?)",
        [(group_id, pid) for pid in person_ids],
    )


def get_group(conn, group_id):
    row = conn.execute("SELECT id, name FROM groups WHERE id = ?", (group_id,)).fetchone()
    return dict(row) if row else None


def group_members(conn, group_id):
    rows = conn.execute(
        "SELECT p.id, p.name FROM memberships m JOIN people p ON p.id = m.person_id"
        " WHERE m.group_id = ? ORDER BY p.name",
        (group_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def list_groups(conn):
    rows = conn.execute(
        "SELECT g.id, g.name,"
        " (SELECT COUNT(*) FROM memberships m WHERE m.group_id = g.id) AS member_count,"
        " (SELECT COUNT(*) FROM outings o WHERE o.group_id = g.id) AS outing_count"
        " FROM groups g ORDER BY g.name, g.id"
    ).fetchall()
    return [dict(row) for row in rows]


def groups_for_person(conn, person_id):
    """The groups person_id belongs to, in the same order as list_groups."""
    return [g for g in list_groups(conn)
            if conn.execute("SELECT 1 FROM memberships WHERE group_id = ? AND person_id = ?",
                            (g["id"], person_id)).fetchone()]


def unsettled_outing_ids(conn, group_id):
    """The open outings: in no settle-up yet. Balances and the next settle-up
    cover exactly these (decisions 49, 50). An outing leaves this list when it
    is approved into a settle-up, not when sending finishes, so the hub's
    preview is always what the next Settle up would send."""
    rows = conn.execute(
        "SELECT id FROM outings WHERE group_id = ?"
        " AND id NOT IN (SELECT outing_id FROM settle_up_outings)"
        " ORDER BY date IS NULL, date, id",
        (group_id,),
    ).fetchall()
    return [row["id"] for row in rows]


def group_outing_ids(conn, group_id):
    rows = conn.execute(
        "SELECT id FROM outings WHERE group_id = ? ORDER BY date IS NULL, date, id",
        (group_id,),
    ).fetchall()
    return [row["id"] for row in rows]


# --- outings ------------------------------------------------------------------

def outing_for_key(conn, client_key):
    """(outing id, canonical body) saved under client_key, or None."""
    row = conn.execute(
        "SELECT id, client_body FROM outings WHERE client_key = ?", (client_key,)
    ).fetchone()
    return (row["id"], row["client_body"]) if row else None


def insert_outing(conn, group_id, outing, client_key, client_body, created_at=None):
    """Write an outing and all its receipts, items and sharers.

    `outing` is the app's validated shape (person ids, not names). Call inside
    a transaction, so a half-written outing can never exist. created_at:
    fixed by the --demo sample history, otherwise now.
    """
    outing_id = conn.execute(
        "INSERT INTO outings (group_id, title, date, created_at, client_key, client_body)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (group_id, outing["title"], outing["date"], created_at or now(), client_key,
         client_body),
    ).lastrowid
    for position, receipt in enumerate(outing["receipts"]):
        itemized = receipt["kind"] == "itemized"
        receipt_id = conn.execute(
            "INSERT INTO receipts (outing_id, position, label, payer_id, kind,"
            " tax_cents, tip_cents, total_cents, printed_total_cents)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                outing_id, position, receipt["label"], receipt["payer_id"], receipt["kind"],
                receipt["tax_cents"] if itemized else None,
                receipt["tip_cents"] if itemized else None,
                None if itemized else receipt["total_cents"],
                receipt["printed_total_cents"],
            ),
        ).lastrowid
        if not itemized:
            conn.executemany(
                "INSERT INTO even_sharers (receipt_id, person_id) VALUES (?, ?)",
                [(receipt_id, pid) for pid in receipt["split_evenly_among"]],
            )
            continue
        for item_position, item in enumerate(receipt["items"]):
            item_id = conn.execute(
                "INSERT INTO items (receipt_id, position, name, price_cents) VALUES (?, ?, ?, ?)",
                (receipt_id, item_position, item["name"], item["price_cents"]),
            ).lastrowid
            conn.executemany(
                "INSERT INTO item_sharers (item_id, person_id) VALUES (?, ?)",
                [(item_id, pid) for pid in item["shared_by"]],
            )
    return outing_id


def load_outing(conn, outing_id):
    """An outing as stored, in the app's shape (person ids), or None."""
    row = conn.execute(
        "SELECT id, group_id, title, date, created_at FROM outings WHERE id = ?", (outing_id,)
    ).fetchone()
    if row is None:
        return None
    outing = dict(row)
    outing["receipts"] = []
    for r in conn.execute(
        "SELECT * FROM receipts WHERE outing_id = ? ORDER BY position", (outing_id,)
    ).fetchall():
        receipt = {"id": r["id"], "label": r["label"], "payer_id": r["payer_id"],
                   "kind": r["kind"], "printed_total_cents": r["printed_total_cents"]}
        if r["kind"] == "even":
            receipt["total_cents"] = r["total_cents"]
            receipt["split_evenly_among"] = sharer_ids(
                conn, "SELECT person_id FROM even_sharers WHERE receipt_id = ?", r["id"])
        else:
            receipt["tax_cents"] = r["tax_cents"]
            receipt["tip_cents"] = r["tip_cents"]
            receipt["items"] = [
                {"name": i["name"], "price_cents": i["price_cents"],
                 "shared_by": sharer_ids(
                     conn, "SELECT person_id FROM item_sharers WHERE item_id = ?", i["id"])}
                for i in conn.execute(
                    "SELECT id, name, price_cents FROM items WHERE receipt_id = ? ORDER BY position",
                    (r["id"],),
                ).fetchall()
            ]
        outing["receipts"].append(receipt)
    return outing


def sharer_ids(conn, sql, key):
    return sorted(row["person_id"] for row in conn.execute(sql, (key,)).fetchall())


# --- outing -> split.py event ---------------------------------------------------

def outing_event(outing, names, receipt_ids):
    """Build split.py's event format from an outing in the app's shape.

    names: person id -> name. receipt_ids: one event receipt id per receipt.
    Saved outings use "o<outing_id>/r<receipt_id>", so W3's combined settle-up
    event (decision 50) can concatenate outings without id collisions.
    The label, date and printed total stay in the app; split.py rejects
    unknown keys.
    """
    def people(ids):
        return sorted(names[pid] for pid in ids)

    receipts = []
    for receipt, rid in zip(outing["receipts"], receipt_ids):
        entry = {"id": rid, "payer": names[receipt["payer_id"]]}
        if receipt["kind"] == "even":
            entry["total_cents"] = receipt["total_cents"]
            entry["split_evenly_among"] = people(receipt["split_evenly_among"])
        else:
            entry["items"] = [
                {"name": item["name"], "price_cents": item["price_cents"],
                 "shared_by": people(item["shared_by"])}
                for item in receipt["items"]
            ]
            entry["tax_cents"] = receipt["tax_cents"]
            entry["tip_cents"] = receipt["tip_cents"]
        receipts.append(entry)
    return {"description": outing["title"], "receipts": receipts}


# --- settle-ups (W3) ------------------------------------------------------------

def get_settle_up(conn, settle_up_id):
    row = conn.execute("SELECT * FROM settle_ups WHERE id = ?", (settle_up_id,)).fetchone()
    return dict(row) if row else None


def settle_up_for_key(conn, client_key):
    row = conn.execute("SELECT * FROM settle_ups WHERE client_key = ?", (client_key,)).fetchone()
    return dict(row) if row else None


def unfinished_settle_up(conn, group_id):
    row = conn.execute(
        "SELECT * FROM settle_ups WHERE group_id = ? AND completed_at IS NULL", (group_id,)
    ).fetchone()
    return dict(row) if row else None


def group_settle_ups(conn, group_id):
    """Newest first."""
    rows = conn.execute(
        "SELECT * FROM settle_ups WHERE group_id = ? ORDER BY id DESC", (group_id,)
    ).fetchall()
    return [dict(row) for row in rows]


def settle_up_outing_ids(conn, settle_up_id):
    rows = conn.execute(
        "SELECT so.outing_id FROM settle_up_outings so JOIN outings o ON o.id = so.outing_id"
        " WHERE so.settle_up_id = ? ORDER BY o.date IS NULL, o.date, o.id",
        (settle_up_id,),
    ).fetchall()
    return [row["outing_id"] for row in rows]


def settle_up_of_outing(conn, outing_id):
    row = conn.execute(
        "SELECT s.* FROM settle_up_outings so JOIN settle_ups s ON s.id = so.settle_up_id"
        " WHERE so.outing_id = ?",
        (outing_id,),
    ).fetchone()
    return dict(row) if row else None


def insert_settle_up(conn, group_id, outing_ids, client_key, client_body, event_json,
                     payment_count, crash_on_step, created_at=None, seeded=False):
    """Create a settle-up and lock its outings. Call inside a transaction.

    The id is chosen here (under the write lock) because the run database's
    file name, stored in the same row, contains it. seeded (X1): --demo sample
    history; its run database is never created.
    """
    settle_up_id = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM settle_ups").fetchone()[0]
    conn.execute(
        "INSERT INTO settle_ups (id, group_id, client_key, client_body, event_json, run_db,"
        " payment_count, crash_on_step, created_at, seeded)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (settle_up_id, group_id, client_key, client_body, event_json,
         f"runs/settle-up-{settle_up_id}.db", payment_count, crash_on_step,
         created_at or now(), int(seeded)),
    )
    conn.executemany(
        "INSERT INTO settle_up_outings (outing_id, settle_up_id) VALUES (?, ?)",
        [(oid, settle_up_id) for oid in outing_ids],
    )
    return settle_up_id


def record_exit(conn, settle_up_id, exit_code):
    """The runner finished with exit_code. Exit 0 means every payment was delivered."""
    with transaction(conn):
        conn.execute("UPDATE settle_ups SET last_exit_code = ? WHERE id = ?",
                     (exit_code, settle_up_id))
        if exit_code == 0:
            mark_completed(conn, settle_up_id)


def payment_marks(conn, settle_up_id):
    """{position: {"by": person id, "at": time}} for a settle-up's paid payments."""
    rows = conn.execute(
        "SELECT position, marked_by, marked_at FROM payment_marks WHERE settle_up_id = ?",
        (settle_up_id,),
    ).fetchall()
    return {row["position"]: {"by": row["marked_by"], "at": row["marked_at"]} for row in rows}


def mark_paid(conn, settle_up_id, position, person_id):
    """Call inside a transaction. Idempotent: if it's already marked, the first
    marker and time stay (decision 107)."""
    conn.execute(
        "INSERT INTO payment_marks (settle_up_id, position, marked_by, marked_at)"
        " VALUES (?, ?, ?, ?) ON CONFLICT (settle_up_id, position) DO NOTHING",
        (settle_up_id, position, person_id, now()),
    )


def unmark_paid(conn, settle_up_id, position):
    """Call inside a transaction. Idempotent: unmarking an unmarked payment does nothing."""
    conn.execute("DELETE FROM payment_marks WHERE settle_up_id = ? AND position = ?",
                 (settle_up_id, position))


def mark_completed(conn, settle_up_id):
    """Call inside a transaction. Idempotent: the first completion time stays."""
    conn.execute("UPDATE settle_ups SET completed_at = ? WHERE id = ? AND completed_at IS NULL",
                 (now(), settle_up_id))
