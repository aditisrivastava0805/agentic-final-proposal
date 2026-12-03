# Group Bill Splitter on a Crash-Resilient Payment Requester

A group bill splitter: it reads an event (one or more shared receipts), computes each
person's exact share in integer cents, and works out the fewest payments that settle
everyone to zero. A runner then sends each payment request to a mock payment service,
exactly once, even if the runner crashes mid-send. It does this with idempotency keys:
the runner saves a key before sending and reuses it on retry, and the service
deduplicates by that key.

## Requirements

- Python 3.14.5 (standard library only: `http.server`, `urllib.request`, `sqlite3`, `argparse`)
- pytest 9.2.0 (the only dependency, in `requirements-dev.txt`)

## Setup

```
git clone https://github.com/aditisrivastava0805/agentic-final-proposal.git && cd agentic-final-proposal
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

## Demo

```
./demo.sh                # pauses before each step; press Enter to continue
./demo.sh --keep         # keep the databases and logs, and print where they are
./demo.sh --port 9000    # use another port (or DEMO_PORT=9000 ./demo.sh)
```

The demo splits `tests/fixtures/sushi_dinner.json` (one bill, 7 people, paid by Alex)
into 6 payment requests, then runs two rounds:

1. **Dedup on.** The runner crashes in **window C** on payment 3 (Drew -> Alex,
   $9.22): the service has recorded the request, but the runner dies before writing
   that down. The service shows 3 requests. On resume, the runner retries with the
   same idempotency key, the service logs one `REPLAY` line, and the final count is
   **6**, one per payment.
2. **Dedup off** (`--no-dedup`, the negative control). Same crash, same retry. The
   final count is **7**: Drew is asked twice under the same key.

Open the inbox at `http://127.0.0.1:8765/inbox` (the script prints the address each
round; it picks a free port if 8765 is busy). It refreshes every 2 seconds and marks
a request whose idempotency key was applied more than once `DUPLICATE`. See [DEMO.md](DEMO.md) for a step-by-step
walkthrough.

## Web app (phase 2, in progress)

```
.venv/bin/python app.py            # http://127.0.0.1:8000, data in data/
.venv/bin/python app.py --reset    # delete the app data, the inbox and all runs; reseed
.venv/bin/python app.py --demo     # also offer "crash on payment K" when settling up
```

One command runs everything: the app starts the mock payment service (`service.py`)
as a subprocess on port 8001 (`--service-port` to change it; a free port if it's
taken) and stops it on exit. The startup lines print the inbox address; the service's
`REPLAY` lines go to `data/service.log`. Settle up sends each payment request through
`runner.py`, one run database per settle-up in `data/runs/`.

Flask serves the built frontend from `frontend/dist`, which is committed, so running
the app needs no Node. To open it from a phone on the same network, add
`--host 0.0.0.0` and visit `http://<your computer's LAN IP>:8000`. The inbox link
points at `127.0.0.1`, so it opens only on the computer running the app.

Working on the frontend needs Node 24 and npm:

```
cd frontend
npm install
npm run dev     # http://localhost:5173, reloads on save; /api goes to Flask on 8000
npm test        # vitest: dollar parsing, formatting, request bodies, client keys, status labels
npm run build   # rewrite frontend/dist; commit it with the source change
```

## Components

- `split.py`: split engine. Pure function from event file to payments: exact shares
  with fractions, rounded once (largest remainder), exact-minimum settlement (at most
  10 people), and a greedy baseline for tests.
- `runner.py`: CLI runner. Stores the payment list and per-step state in its own SQLite
  file, sends one request at a time, and resumes an `IN_PROGRESS` step with its stored
  key. Crash injection via `CRASH_AT` / `CRASH_ON_STEP`.
- `service.py`: mock payment service with its own SQLite file. `POST /payment-requests`
  deduplicates by `Idempotency-Key`; `GET /inbox` is a read-only HTML page listing
  each person's received requests; `--no-dedup` disables deduplication.
- `tests/`: pytest suite. The runner and service run as real subprocesses, so crashes
  are real process deaths.
- `tests/fixtures/`: hand-checked events with expected shares and payments, including
  `greedy_loses.json`, where greedy needs 4 payments and the minimum is 3.

## Scope changes

- **Original proposal:** a Rust project with a custom binary write-ahead log and a DAG
  scheduler. After professor feedback it was cut to a Python/SQLite crash-resilient task
  runner. Rust, hand-rolled log formats, and DAG or concurrent scheduling are now
  listed as out of scope in `CLAUDE.md`.
- **Pivot to the bill splitter:** after professor feedback asking for a more creative,
  real-world use case, the generic task runner became the payment requester for a
  group bill splitter. The tag `pivot-bill-split` marks the last pre-pivot commit; the
  service became a payment-request service and a split engine was added.
- **Inbox page added:** a read-only `GET /inbox` (Milestone 6). To keep the browser
  from blocking the runner's POST, the service became multi-threaded; the runner
  stays strictly sequential.
- **Not built:** actions on the inbox (accept, pay, decline), accounts, real payments,
  multiple currencies, multiple runners per database, token expiry, and events over
  10 people. Recovery covers process crashes only, not power loss or disk corruption.

## Evidence

- [NOTES.md](NOTES.md): dated log of each milestone, its commit, the owner's
  decisions and overrides, and bugs found.
- [docs/evidence/](docs/evidence/): before/after screenshots of the debugging session
  in which a browser's idle connection stalled the single-threaded service, and the
  threaded fix.
