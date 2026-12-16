# Group Bill Splitter on a Crash-Resilient Payment Requester

A group bill splitter: it reads an event (one or more shared receipts), computes each
person's exact share in integer cents, and works out the fewest payments that settle
everyone to zero. A runner then sends each payment request to a mock payment service,
exactly once, even if the runner crashes mid-send. It does this with idempotency keys:
the runner saves a key before sending and reuses it on retry, and the service
deduplicates by that key.

On top of that core sits a web app: friends create groups, add outings and receipts,
see who owes what across outings, approve the split, and send the payment requests.
The same guarantee holds one layer up: a double-click, a refresh or a retried request
on Approve never creates a second settle-up or asks anyone twice.

## Quick start

Walkthrough: [DEMO.md](DEMO.md), a click-by-click tour with numbers you can check.

You need Python 3.14 (tested with 3.14.5). Node is **not** needed to run the app.

```
git clone https://github.com/aditisrivastava0805/agentic-final-proposal.git
cd agentic-final-proposal
git checkout web-app                 # only until web-app is merged into main
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python app.py              # then open http://127.0.0.1:8000
```

That one command runs everything: the Flask app on port 8000, and the mock payment
service (`service.py`) as a subprocess on port 8001. Stop both with Ctrl-C. The
startup lines print the app address, the inbox address, and where the service log is.

Pick who you are ("Viewing as"), open a group, add an outing, and settle up:

- **Add an outing** is a 5-step flow: group, receipt (typed, scanned, or one of the
  hand-checked sample receipts), a check against the printed total, who had what,
  then review and Save. The draft survives a page refresh.
- **Scan a receipt** (macOS only): on the receipt step, **Scan receipt** reads a
  photo with Apple Vision on your Mac, free and with no key, and fills in the items,
  tax, tip and total. It warns when the numbers don't add up and never corrects them,
  so check it over. The photo is never saved. On other systems the button is hidden.
- **The group hub** shows everyone's balance across the group's open outings and the
  fewest payments that would settle them (for example "6 payments instead of 8").
- **Settle up** locks those outings and sends each payment request through
  `runner.py` to the mock service. The status page shows each request live, with
  Resume if sending was interrupted. Each friend's requests show up on the service's
  read-only inbox page (`http://127.0.0.1:8001/inbox`).
- **After a settle-up** the app says "Everyone's been asked", not "All square":
  it sends requests, and paying happens outside the app.

## Options

| Command | What it does |
|---|---|
| `.venv/bin/python app.py` | Start the app (8000) and the payment service (8001) |
| `.venv/bin/python app.py --reset` | First delete all app data, the inbox and every run, then reseed the demo people and groups |
| `.venv/bin/python app.py --demo` | Also show "crash on payment K" on the settle-up screen and the runner's log on the status page |
| `.venv/bin/python app.py --reset --demo` | A clean start for the walkthrough ([DEMO.md](DEMO.md)) |
| `.venv/bin/python app.py --demo-slow` | `--demo`, plus the payment service answers 2 s after recording each request, so `pkill -9 -f runner.py` mid-send is a real crash in window C (walkthrough: [DEMO.md](DEMO.md), section 7) |
| `--port N` | App port (default 8000) |
| `--service-port N` | Payment service port (default 8001; a free port is picked if it's taken, and printed) |
| `--host 0.0.0.0` | Listen on your network, to open the app from a phone at `http://<your LAN IP>:8000` |

`--demo` (and `--demo-slow`) also adds a **Roommates** group: seeded sample data (fake names, nine outings with three past settle-ups that were never sent), so the group hub's insights and awards have history to show.

Crash injection is off unless you pass `--demo`; without it the app removes any
`CRASH_AT` / `CRASH_ON_STEP` variables from the runner's environment.

Everything the app stores lives in `data/` (git-ignored):

| File | What it is |
|---|---|
| `data/app.db` | Groups, people, outings, receipts, settle-ups |
| `data/service.db` | The mock payment service's requests and idempotency keys |
| `data/service.log` | The service's output, including its `REPLAY key=...` lines |
| `data/runs/` | One runner database, event file and log per settle-up |

The demo people are Alex, Blair, Bob, Cam, Casey, Drew, Emery, Finley, Gray, Harper,
Indy and Jordan, in three groups: Sushi crew, Weekend trip and Pizza night. "Viewing as"
is a demo picker, not a login.

## Tests

```
.venv/bin/python -m pytest                  # all Python tests: phase 1 core and the web app API
.venv/bin/python -m pytest tests/test_split.py -v   # just the split engine, against the hand-checked fixtures
```

Scanning accuracy against hand-labeled receipts (`tests/fixtures/scans/receipts/`):

```
.venv/bin/python scan_eval.py            # counts per field, including "silently wrong"
.venv/bin/python scan_eval.py --details  # which fields were wrong on each receipt
```

The crash tests start the runner and the service as real subprocesses and kill them
for real; the full run takes about 25 seconds.

The frontend has its own tests (vitest), which need Node 24 and npm:

```
cd frontend
npm install
npm test        # money parsing and formatting, request bodies, client keys, draft storage,
                # status words, avatar colors, confetti physics and the celebration component
```

Most frontend tests are plain functions. The celebration tests render the real React
component in `jsdom`, a test-only dependency that isn't part of the built app.

## Changing the frontend

The built frontend in `frontend/dist` is committed, so Flask serves it without Node.
Only to change it:

```
cd frontend
npm install
npm run dev     # http://localhost:5173, reloads on save; /api goes to Flask on 8000
npm run build   # rewrite frontend/dist; commit it with the source change
```

## Terminal demo (phase 1)

The core also has a scripted terminal demo, which includes the negative control
(deduplication switched off):

```
./demo.sh                # pauses before each step; press Enter to continue
./demo.sh --keep         # keep the databases and logs, and print where they are
./demo.sh --port 9000    # use another port (or DEMO_PORT=9000 ./demo.sh)
```

It splits `tests/fixtures/sushi_dinner.json` (one bill, 7 people, paid by Alex)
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
a request whose idempotency key was applied more than once `DUPLICATE`. The
walkthrough, [DEMO.md](DEMO.md), covers both demos step by step.

## Components

- `split.py`: split engine. Pure function from event file to payments: exact shares
  with fractions, rounded once (largest remainder), exact-minimum settlement (at most
  10 people), and a greedy baseline for tests.
- `runner.py`: CLI runner. Stores the payment list and per-step state in its own SQLite
  file, sends one request at a time, and resumes an `IN_PROGRESS` step with its stored
  key. Crash injection via `CRASH_AT` / `CRASH_ON_STEP`.
- `service.py`: mock payment service with its own SQLite file. `POST /payment-requests`
  deduplicates by `Idempotency-Key`; `GET /inbox` is a read-only HTML page listing
  each person's received requests; `--no-dedup` disables deduplication; `--delay-ms N`
  (demo only, off by default) waits after recording a request before answering.
- `app.py`: Flask JSON API and the server for the built frontend. Uses `split.py` for
  every share, balance and payment, and starts `runner.py` for each settle-up.
- `store.py`: the app database (`data/app.db`): schema, seed data, locking triggers.
- `settleup.py`: starts and watches runner subprocesses; reads each run's status.
- `frontend/`: React + Vite app; `frontend/dist` is the committed build.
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
- **Phase 2, the web app:** a Flask API and a React frontend on top of the unchanged
  core (branch `web-app`). The app never splits or rounds money itself (every amount
  comes from `split.py`) and never sends a request itself (only `runner.py` does). An
  Approve carries a client key, so a double-click or a retried request creates one
  settle-up. `service.py` gained one demo-only option, `--delay-ms`, off by default.
- **Not built:** tracking whether people actually paid (stretch goal S1), actions on the inbox (accept, pay, decline), accounts, real payments,
  multiple currencies, multiple runners per database, token expiry, and events over
  10 people. Recovery covers process crashes only, not power loss or disk corruption.

## Evidence

- [NOTES.md](NOTES.md): dated log of each milestone, its commit, the owner's
  decisions and overrides, and bugs found.
- [docs/evidence/](docs/evidence/): before/after screenshots of the debugging session
  in which a browser's idle connection stalled the single-threaded service, and the
  threaded fix.
