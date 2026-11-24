# Crash-Resilient Task Runner

Final project for an Agentic Software Engineering class. A small Python CLI that runs
sequential JSON workflows against a mock HTTP service and recovers correctly when it
crashes mid-step.

The owner is comfortable with Python but new to the systems concepts here. Explain the
"why" behind each design choice in plain language.

## What this project must demonstrate

Recovery when an external operation **succeeds** but the runner **crashes before
recording completion**. On restart, the runner retries the operation with its
**original idempotency token**, and the service produces **no duplicate effect**.

A demo that crashes *after* the completion record is written proves nothing beyond
basic checkpointing. Do not build or present that as the main demo.

"Exactly-once" here means: at-least-once delivery by the runner + deduplication by the
service. Neither side achieves it alone.

## How to work in this repo

1. **One milestone at a time.** Implement only the current milestone. When it is done,
   stop, explain what was built and why, and wait for approval before starting the next.
2. **Plan before code.** Use plan mode for each milestone: propose the files, schema,
   and tests first, and wait for approval before writing anything.
3. **Ask before deciding.** Any design decision not already recorded in this file needs
   the owner's approval. Present the options and a recommendation; do not pick silently.
4. **Commit at every checkpoint.** "Milestone" here means any finished, working chunk
   of work, not only the four numbered milestones below: a completed milestone, an
   approved round of changes, a fix, a docs update. Make one commit per checkpoint,
   with tests passing, so any step can be rolled back. Do not commit unapproved work.
5. **Keep it small.** Prefer the simplest code that is correct. No abstractions,
   config systems, or features beyond the current milestone.
6. **Update this file** when a decision is approved or changed (see "Design decisions").

## Out of scope: do not implement

- Custom binary WAL or any hand-rolled log format
- Concurrency, parallel steps, multithreaded scheduling, DAG scheduling
- CRC or checksum-based corruption recovery
- Rust or any non-Python implementation
- Multiple runners sharing one database

If a task seems to need one of these, stop and say so instead of building it.

## Architecture

Two processes, each with its own SQLite file:

| Component | Job |
|---|---|
| Workflow loader | Parse and validate a JSON list of sequential steps |
| Runner state store (SQLite) | Per-step status, idempotency token, saved result |
| Runner loop (CLI) | Walk steps in order, call the service, record results |
| Mock HTTP service (own SQLite file) | Apply effects; dedupe by idempotency token |
| Crash injector | Kill the runner at a named point |
| Tests | Run the runner as a subprocess, crash it, resume it, count effects |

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

- The token is durably saved **before** the request is sent.
- A retry reuses the stored token. Never generate a new token for an `IN_PROGRESS` step.
- A retry sends the same payload: the copy stored in the runner DB, never re-read
  from the input file. Steps are independent; no step uses another step's output.
- The service keeps two tables. `charges` holds the effects; its token column is
  **not** unique. `idempotency_keys` maps token -> saved request and response; the
  token is its primary key, which is the `UNIQUE` constraint.
- The service inserts the charge and the key row in **one transaction**, and commits
  before it sends the response.
- The dedup-disable flag (Milestone 4) skips `idempotency_keys` entirely; it does not
  change the schema.
- A step does not start until the previous step is `COMPLETED`.

## Crash injection

- Controlled by an environment variable, e.g. `CRASH_AT=after_effect`.
- Implemented with `os._exit(1)`, not a raised exception, so no `finally` blocks or
  cleanup handlers run. It must behave like a real kill.
- Crash points are named and few. The required one sits between the HTTP response
  returning and the completion write.

## Testing requirements

- Tests run the runner as a **subprocess** so the crash is a real process death.
- The main test: crash at window C, assert the step is `IN_PROGRESS` and the service
  shows exactly 1 effect; resume; assert `COMPLETED` and still exactly 1 effect.
- **Negative control:** the service has a flag that disables deduplication. A test
  shows the same scenario then produces 2 effects, proving the main test can fail.
- Every milestone ships with its tests. Run the full suite before proposing a commit.

## Design decisions

Status is `PROVISIONAL` until the owner confirms. Do not treat provisional items as
settled; confirm them in the plan for the first milestone that depends on them.

| # | Decision | Current choice | Status |
|---|---|---|---|
| 1 | Token generation | Random UUID, saved in the same transaction as `IN_PROGRESS` | APPROVED |
| 2 | Stack | Standard library only (`http.server`, `urllib.request`, `sqlite3`, `argparse`) + `pytest` | APPROVED |
| 3 | Same token, different payload | Service rejects with 422. Bodies are compared as canonical JSON, stored as text | APPROVED |
| 4 | Milestone order | Mock service first, then runner | APPROVED |
| 5 | Service schema | Two tables: `charges` (effects) and `idempotency_keys` (unique token, saved request and response) | APPROVED |
| 6 | Counting effects in tests | Tests read the service's SQLite file directly. No `GET` endpoint | APPROVED |
| 7 | Killing processes in tests | `proc.kill()`, so the tests also run on Windows | APPROVED |
| 8 | Replay visibility | Service prints one `REPLAY key=...` line to stdout when it returns a saved response | APPROVED |
| 9 | Run identity | One runner database file is one run. Startup prints "new run" or "resuming"; on resume it also prints which step it continues from and that it reuses the stored token | APPROVED |
| 10 | Service errors | On any failed call the step stays `IN_PROGRESS` and the runner exits; the next start retries with the same token. HTTP timeout of 5 seconds. Exit codes: 0 finished, 3 retryable (no answer, timeout, 5xx), 4 rejected (4xx). The crash injector's exit code must differ from 3 and 4 | APPROVED |
| 11 | Payload source | The whole input is copied into the runner DB when the run is created; the DB is the source of truth for that run. On resume, if the input differs from the stored copy, the runner refuses to start and sends no requests | APPROVED |
| 12 | Step-to-step data | Steps are independent. No step uses another step's output | APPROVED |

## Milestones

1. **Mock service with durable idempotency.** One endpoint (e.g. `POST /charge` with
   an `Idempotency-Key` header), its own SQLite file. Tests: different tokens give two
   effects; same token gives one effect and identical responses; same token across a
   service restart still gives one effect.
2. **Runner happy path.** Workflow loader, state store, runner loop, CLI. A workflow
   runs start to finish; re-running a finished workflow does nothing.
3. **Crash injection and recovery.** `CRASH_AT` crash points; resume picks up
   `IN_PROGRESS` steps with the original token. The window C test lives here.
4. **Negative control and demo.** Dedup-disable flag on the service, the test showing
   a duplicate effect without it, and a short scripted demo.

Current milestone: **2 (not started)**. Milestone 1 is complete and committed.

## Known limitations (document, do not fix)

- Process crashes only. Relies on SQLite commit durability; no handling of power
  loss, disk corruption, or a deleted database file.
- One runner per database. Two runners resuming the same run is undefined.
- Tokens are kept forever. Real services expire them, which reopens the duplicate window.
- Only works against services that honor idempotency tokens.
