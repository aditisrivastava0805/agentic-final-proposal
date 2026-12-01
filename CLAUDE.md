# Group Bill Splitter on a Crash-Resilient Payment Requester

Final project for an Agentic Software Engineering class. A small Python CLI that takes
an event (one or more shared receipts), works out who owes whom, and sends each payment
request to a mock HTTP service, recovering correctly if it crashes mid-request.

The owner is comfortable with Python but new to the systems concepts here. Explain the
"why" behind each design choice in plain language.

## What this project must demonstrate

Recovery when an external operation **succeeds** but the runner **crashes before
recording completion**. On restart, the runner retries the operation with its
**original idempotency token**, and the service produces **no duplicate effect**.

Concretely: the runner asks Bob for $12.50, the service records the request, and the
runner dies before writing that down. On restart, Bob must not get a second request.

A demo that crashes *after* the completion record is written proves nothing beyond
basic checkpointing. Do not build or present that as the main demo.

"Exactly-once" here means: at-least-once delivery by the runner + deduplication by the
service. Neither side achieves it alone.

The split engine must also be correct: every cent accounted for, everyone settled to
zero, with the fewest possible payments.

## Terms

- **Event:** the input file. One or more receipts shared by a group of people.
- **Receipt:** exactly one payer (the person who paid the bill), a list of items (each
  with a price and the people who shared it), tax, and tip.
- **Payer** (in a payment request): the person who **owes** money.
- **Payee** (in a payment request): the person **being paid back**.
- **Payment request:** one instruction "payer owes payee N cents". Each one is one
  runner step and one service effect.

Note: a receipt's payer is a payee in settlement. The person who paid the bill is owed.

## How to work in this repo

1. **One milestone at a time.** Implement only the current milestone. When it is done,
   stop, explain what was built and why, and wait for approval before starting the next.
2. **Plan before code.** Use plan mode for each milestone: propose the files, schema,
   and tests first, and wait for approval before writing anything.
3. **Ask before deciding.** Any design decision not already recorded in this file needs
   the owner's approval. Present the options and a recommendation; do not pick silently.
4. **Commit at every checkpoint.** "Milestone" here means any finished, working chunk
   of work, not only the numbered milestones below: a completed milestone, an
   approved round of changes, a fix, a docs update. Make one commit per checkpoint,
   with tests passing, so any step can be rolled back. Do not commit unapproved work.
5. **Keep it small.** Prefer the simplest code that is correct. No abstractions,
   config systems, or features beyond the current milestone.
6. **Update this file** when a decision is approved or changed (see "Design decisions").
7. **Keep NOTES.md.** After each milestone commit, append a dated entry to `NOTES.md`:
   what was built, any decision the owner made or overrode, any bug and its cause, and
   the milestone's commit hash. A commit can't contain its own hash, so commit the
   entry right after the milestone as a follow-up commit, `Notes: Milestone N`.

## Out of scope: do not implement

- Custom binary WAL or any hand-rolled log format
- Concurrency, parallel steps, multithreaded scheduling, DAG scheduling. This rule is
  about the runner, which stays strictly sequential: one step at a time, in order. The
  mock service is multi-threaded (decision 44) only so an idle browser connection to
  the inbox cannot block a POST; that does not make the runner concurrent
- CRC or checksum-based corruption recovery
- Rust or any non-Python implementation
- Multiple runners sharing one database
- Real payments or any real payment provider
- Accounts, login, or authentication
- Multiple currencies
- Editing an event after its run has been created
- Actions on the inbox page (accept, pay, decline). The inbox is read-only

If a task seems to need one of these, stop and say so instead of building it.

## Architecture

Two processes, each with its own SQLite file:

| Component | Job |
|---|---|
| Split engine | Pure function: event in, payment list out. No database, no HTTP |
| Event loader | Parse and validate the event JSON file (`split.load_event`). Replaced the Milestone 3 payments loader |
| Runner state store (SQLite) | Per-step status, idempotency token, stored payment, saved result |
| Runner loop (CLI) | Call the engine, then send each payment request in order and record results |
| Mock HTTP service (own SQLite file) | Record payment requests; dedupe by idempotency token. Threaded (decision 44) |
| Inbox page (served by the service) | Read-only page listing each person's received requests |
| Crash injector | Kill the runner at a named point |
| Tests | Run the runner as a subprocess, crash it, resume it, count effects |

The demo is one command: the runner takes the event file, calls the engine, and sends
the requests.

There is no separate recovery component. Recovery is the normal loop encountering a
step that is already `IN_PROGRESS`.

## Step lifecycle

`PENDING -> IN_PROGRESS -> COMPLETED`

For each step, in this exact order:

1. In one transaction: set status `IN_PROGRESS` and save the idempotency token.
2. Send the request with that token.
3. Service applies the effect and stores the token + response, atomically.
4. Runner saves the response and sets status `COMPLETED`.

## Crash windows

| Window | Runner DB says | Effect happened? | On restart |
|---|---|---|---|
| A. Before intent is written | `PENDING`, no token | No | Start the step normally |
| B. After intent, before request arrives | `IN_PROGRESS`, token T | No | Retry with T; service does it for the first time |
| **C. After service applied it, before completion saved** | `IN_PROGRESS`, token T | **Yes** | Retry with T; service returns the saved response |
| D. After completion saved | `COMPLETED` | Yes | Skip |

B and C are indistinguishable to the runner, so the recovery action must be safe in
both: always retry with the original token. **Window C is the project's main demo.**

## Correctness invariants

Never violate these. If a change would, stop and flag it.

Runner and service:

- The token is durably saved **before** the request is sent.
- A retry reuses the stored token. Never generate a new token for an `IN_PROGRESS` step.
- A retry sends the same payload: the copy stored in the runner DB, never recomputed
  from the event file. Steps are independent; no step uses another step's output.
- The service keeps two tables. `payment_requests` holds the effects; its token column
  is **not** unique. `idempotency_keys` maps token -> saved request and response; the
  token is its primary key, which is the `UNIQUE` constraint.
- The service inserts the payment request and the key row in **one transaction**, and
  commits before it sends the response.
- The dedup-disable flag skips `idempotency_keys` entirely; it does not change the
  schema.
- A step does not start until the previous step is `COMPLETED`.

Split engine:

- All money is integer cents. No floats anywhere in the calculation.
- Each receipt's shares add up to that receipt's total exactly, to the cent.
- After the computed payments, every person's balance is exactly zero.
- The same event always gives the same output, byte for byte. Decision 11 depends on
  this: if the output varied, a resume would see a "different" input and refuse.

## Crash injection

- Controlled by an environment variable, e.g. `CRASH_AT=after_effect`.
- Implemented with `os._exit(...)`, not a raised exception, so no `finally` blocks or
  cleanup handlers run. It must behave like a real kill. Its exit code must differ
  from 3 and 4 (decision 10); it is 7 (decision 26).
- Crash points are named and few. The required one sits between the HTTP response
  returning and the completion write.

## Testing requirements

- Tests run the runner as a **subprocess** so the crash is a real process death.
- The main test: crash at window C, assert the step is `IN_PROGRESS` and the service
  shows exactly 1 payment request; resume; assert `COMPLETED` and still exactly 1.
- **Negative control:** the service has a flag that disables deduplication. A test
  shows the same scenario then produces 2 requests, proving the main test can fail.
- **Split engine fixtures:** the owner writes hand-worked event files and expected
  answers. Engine tests check against them, plus the engine invariants above.
- **Greedy baseline:** at least one fixture where the greedy settlement uses more
  payments than the exact minimum.
- Every milestone ships with its tests. Run the full suite before proposing a commit.

## Design decisions

Status is `PROVISIONAL` until the owner confirms. Do not treat provisional items as
settled; confirm them in the plan for the first milestone that depends on them.

| # | Decision | Current choice | Status |
|---|---|---|---|
| 1 | Token generation | Random UUID, saved in the same transaction as `IN_PROGRESS` | APPROVED |
| 2 | Stack | Standard library only (`http.server`, `urllib.request`, `sqlite3`, `argparse`) + `pytest` | APPROVED |
| 3 | Same token, different payload | Service rejects with 422. Bodies are compared as canonical JSON, stored as text | APPROVED |
| 4 | Milestone order | Service, then runner, then crash recovery with the negative control, then split engine, then inbox (see "Milestones"). Negative control moved from M6 to M4 (decision 31) | APPROVED |
| 5 | Service schema | Two tables: `payment_requests` (effects) and `idempotency_keys` (unique token, saved request and response) | APPROVED |
| 6 | Counting effects in tests | Tests read the service's SQLite file directly. The only `GET` route is the inbox page | APPROVED |
| 7 | Killing processes in tests | `proc.kill()`, so the tests also run on Windows | APPROVED |
| 8 | Replay visibility | Service prints one `REPLAY key=...` line to stdout when it returns a saved response | APPROVED |
| 9 | Run identity | One runner database file is one run. Startup prints "new run" or "resuming"; on resume it also prints which step it continues from and that it reuses the stored token | APPROVED |
| 10 | Service errors | On any failed call the step stays `IN_PROGRESS` and the runner exits; the next start retries with the same token. HTTP timeout of 5 seconds. Exit codes: 0 finished, 3 retryable (no answer, timeout, 5xx), 4 rejected (4xx). The crash injector's exit code must differ from 3 and 4 | APPROVED |
| 11 | Payload source | When a run is created, the computed payment list is stored in the runner DB; the DB is the source of truth for that run. On resume, the runner recomputes from the event file and refuses to start, sending no requests, if the result differs from the stored list | APPROVED |
| 12 | Step-to-step data | Steps are independent. No step uses another step's output | APPROVED |
| 13 | Service endpoint | `POST /payment-requests` with body `{"payer", "payee", "amount_cents"}`; response carries `request_id` and echoes payer, payee, amount_cents. Names are non-empty strings; `payer == payee` is rejected with 400 and does not consume the key | APPROVED |
| 14 | Event format | `{"receipts": [...]}`, one or more receipts, plus an optional top-level `"description"` string (ignored by the engine). Unknown keys are rejected everywhere. Each receipt has a unique non-empty `id` and exactly one `payer`, and is one of two forms. Itemized: `items` (each `name`, `price_cents`, non-empty `shared_by` with no duplicates), `tax_cents`, `tip_cents`. Even: `total_cents` and a non-empty `split_evenly_among` with no duplicates. Tax and tip are integer cents as printed on the receipt, not percentages. A discount is an item with a negative `price_cents`. The payer need not be a sharer. Zero-cent items are allowed | APPROVED |
| 15 | Tax and tip allocation | Proportional to each person's post-discount item subtotal on that receipt. A receipt's item subtotal must be positive, and an event where any person's subtotal on a receipt is negative is rejected (their tax and tip share would be negative) | APPROVED |
| 16 | Rounding | Each person's share is computed exactly (fractions) and summed across the whole event, then rounded once: floor every share, then give the leftover cents one each to the largest remainders, equal remainders broken alphabetically by name. Shares add up to the event total exactly | APPROVED |
| 17 | Settlement | Exact minimum number of payments. Group size capped at 10 people per event; larger events are rejected. Greedy (largest debtor with largest creditor) kept only as a baseline for tests; `greedy_loses.json` must show it using more payments | APPROVED |
| 18 | Run creation | The runner takes the event file and calls the engine itself, so the demo is one command | APPROVED |
| 19 | Payments file format (superseded by 14 and 37 in M5) | A top-level JSON list of `{"payer", "payee", "amount_cents"}`, the same shape as the service body. Until Milestone 5, decision 11's "event file" means this file | APPROVED |
| 20 | More exit codes | 2 invalid event file or arguments (argparse's code); 5 the event's computed payments differ from the stored run, nothing sent; 6 service returned a different result | APPROVED |
| 21 | Empty payments list | Superseded by 36: an event that needs zero payments is not an error, but still creates no run | APPROVED |
| 22 | HTTP timeout | `--timeout` CLI argument, default 5 seconds (decision 10) | APPROVED |
| 23 | Run DB schema | One `steps` table: position, payer, payee, amount_cents, status, token, response_status, response_body. A CHECK makes the database refuse a non-PENDING step without a token | APPROVED |
| 24 | Verifying a 200 | Before marking `COMPLETED`, the response must contain `request_id` and echo payer, payee, and amount_cents exactly as stored (compared as JSON, so types count). On a mismatch, print both, leave the step `IN_PROGRESS`, and exit 6 | APPROVED |
| 25 | Crash point names | `CRASH_AT` is one of `before_intent` (A), `after_intent` (B), `after_effect` (C), `after_complete` (D) | APPROVED |
| 26 | Crash exit code | `os._exit(7)`; 7 means only "killed by the crash injector" | APPROVED |
| 27 | Crash step | `CRASH_ON_STEP=K`, 1-based, default 1. The crash fires whenever step K reaches the point, including on a resume if the variable is still set | APPROVED |
| 28 | Bad crash settings | Unknown `CRASH_AT`, or `CRASH_ON_STEP` that is not a positive integer: exit 2 before anything runs, so a typo cannot silently disable the crash | APPROVED |
| 29 | Window C crash location | Immediately after `send()` returns, before the response is checked or `COMPLETED` is written | APPROVED |
| 30 | Flush before crash | stdout is flushed just before `os._exit`, so earlier output is not lost. It writes text only and touches no database state | APPROVED |
| 31 | Negative control timing | The dedup-disable flag and its duplicate test ship in M4, not M6 | APPROVED |
| 32 | `--no-dedup` behaviour | Service flag that skips the `idempotency_keys` lookup and insert entirely; schema unchanged. Side effect: same key with a different body is no longer rejected with 422. Startup prints a `dedup DISABLED` warning | APPROVED |
| 33 | Armed-crash notice | When `CRASH_AT` is set, the runner prints `crash injection armed: CRASH_AT=<point> on payment <K>` at startup, so a leftover variable is obvious in a manual demo | APPROVED |
| 34 | `CRASH_ON_STEP` without `CRASH_AT` | Rejected with exit 2 before anything runs, so a half-set crash cannot silently do nothing | APPROVED |
| 35 | Choosing among minimum settlements | Names are sorted; the subset search runs in that fixed order, and the first maximum partition into zero-sum groups wins. Payments are output sorted by (payer, payee). Same event, same output (decision 11) | APPROVED |
| 36 | Event needing zero payments | Runner prints `nothing to send: everyone is already settled`, exits 0, and creates no run | APPROVED |
| 37 | Runner input | `--event FILE` replaces `--payments`; the payments loader is removed | APPROVED |
| 38 | Negative person subtotal | Rejected as an invalid event (exit 2); see decision 15 | APPROVED |
| 39 | Receipt `id` | Required, non-empty string, unique within the event; used in error messages | APPROVED |
| 40 | Inbox sections | `GET /inbox` shows one section per payee with at least one request. The service never sees the event, so people who received nothing are not listed. Each row: request_id, payer, amount in dollars, first 8 characters of the idempotency key. Top line: `Dedup: ON` or `Dedup: OFF` and the request count. Plain HTML, `meta refresh` every 2 seconds, no JavaScript, no forms or buttons; names are HTML-escaped | APPROVED |
| 41 | Inbox order | Sections sorted by payee name; rows by request_id | APPROVED |
| 42 | Inbox duplicate mark | A payer->payee pair that appears more than once is marked `DUPLICATE` on every such row, the same rule as `demo.sh`. Sound for one run, because the minimum settlement never repeats a pair | APPROVED |
| 43 | Inbox path | Exact match on `/inbox`. Any other GET path, including `/inbox/` and `/inbox?x=1`, is 404 | APPROVED |
| 44 | Threaded service | `ThreadingHTTPServer` with daemon threads, so a browser's idle connection cannot make the runner's POST wait (single-threaded, it waited until the 5 s timeout). Every request opens and closes its own SQLite connection; none is shared across threads. Connections use a 5 s busy timeout. Dedup stays correct because the write path uses `BEGIN IMMEDIATE` (one writer at a time); a test sends 8 same-key POSTs at once and gets 1 row | APPROVED |
| 45 | Demo port | `demo.sh` uses port 8765 for both rounds (override with `--port N` or `DEMO_PORT`), falling back to a free port if busy, so one browser tab works for the whole demo. It prints the inbox URL at the start of each round and a reload reminder before round 2 | APPROVED |

## Milestones

Priority if time runs short: the inbox page slips first. The split engine is a
must-have.

1. **Mock service with durable idempotency.** Done (`/charge` version).
2. **Service pivot.** Done. Rename to payment requests (decision 13, `payment_requests`
   table, `request_id`); update tests; restore a key-order test now that the body has
   several fields. Owner writes the engine fixtures the same day.
3. **Runner happy path.** Payments loader (decision 19), state store, runner loop, CLI, startup
   messages, exit codes, refusal on a changed input. Built against a hand-written
   payment list until the engine exists. A run finishes; re-running does nothing.
4. **Crash injection, recovery, and negative control.** `CRASH_AT` crash points;
   window A-D tests; `--no-dedup` service flag and the duplicate test.
5. **Split engine.** Shares with largest remainder, exact-minimum settlement, greedy
   baseline. Tests against the owner's fixtures and the engine invariants. The runner
   switches to calling the engine.
6. **Inbox.** Read-only inbox page. (The negative control moved to M4.)
7. **End-to-end demo.** Event file -> split -> run -> crash -> resume -> inbox shows
   one request per payment. Short scripted demo and README.
   The scripted demo (`demo.sh`, `DEMO.md`) was built early, before M6, at the
   owner's request. Since M6 it prints the inbox URL each round and still lists
   requests from the service DB in the terminal. The README remains.

Current milestone: **7 (not started)**. Milestones 1 through 6 are complete. The
pre-pivot state is tagged `pivot-bill-split`.

## Known limitations (document, do not fix)

- Process crashes only. Relies on SQLite commit durability; no handling of power
  loss, disk corruption, or a deleted database file.
- One runner per database. Two runners resuming the same run is undefined.
- Tokens are kept forever. Real services expire them, which reopens the duplicate window.
- Only works against services that honor idempotency tokens.
- Names are identities. Two different people with the same name are one person.
- At most 10 people per event, because exact-minimum settlement is exponential.
- The inbox's duplicate mark compares payer->payee pairs. If one service database
  were reused for two runs of an event, legitimate repeats would be marked too.
