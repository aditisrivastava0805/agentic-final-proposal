mon nov 23: The payer-and-payee swap test is a good addition. Without it, "Bob owes Alice $12.50" and "Alice owes Bob $12.50" could be mistaken for the same request if the comparison were careless. It's also a nice detail for your slides.

When the agent proposed something and you changed it. You already have several: you dropped the trivial key-order test, switched to proc.kill() so the tests run on Windows, and added the inbox log line.

---

## 2026-11-12: Milestone 1, mock service with durable idempotency (`bd7a500`)

**Built:** `POST /charge` service with an `Idempotency-Key` header. The charge and its
key row are saved in one transaction, committed before the response is sent. A repeated
key replays the saved response; a repeated key with a different body gets 422. Tests run
the service as a subprocess, including a kill and restart.

**Agent catch at planning time (not a bug):** CLAUDE.md's invariant originally said the
service commits the effect and the token in one transaction "with a UNIQUE constraint on
the token", which implied a single `charges` table with a unique token column. The agent
caught in the Milestone 1 plan, before any code, that this breaks the negative control:
with dedup off, the same token must produce 2 effects, and a UNIQUE token on the effects
table would make the second insert impossible. Fix: two tables. `charges` has a
non-unique token column; `idempotency_keys` holds the uniqueness (token is the primary
key) and the saved response.

**My decisions / overrides:**
- Dropped the key-order test as trivial (the body had a single field).
- Switched test kills to `proc.kill()` so the tests also run on Windows.
- Added the `REPLAY key=...` log line so replays are visible.

## 2026-11-23: Pivot to the group bill splitter (tag `pivot-bill-split`, plan `7a18b5d`)

**Why:** the professor said the original scope (a generic crash-resilient task runner)
was too simple.

**What changed:** docs only. The tag marks the last pre-pivot commit. CLAUDE.md now
describes a bill splitter on top of the payment requester: new terms (payer owes, payee
is paid back), split-engine invariants (integer cents, exact shares, zero balances,
deterministic output), decisions 13-18, new out-of-scope items, and the revised
milestone list.

## 2026-11-23: Milestone 2, service pivot to payment requests (`2097e05`)

**Built:** `/charge` renamed to `POST /payment-requests` with body
`{payer, payee, amount_cents}`. The `charges` table became `payment_requests`; the
response carries `request_id` and echoes the request. Idempotency behavior is unchanged.
Tests renamed; 24 pass.

**My decisions:**
- Reject `payer == payee` with 400, without consuming the key (added to the
  invalid-body cases).
- Echo payer, payee, and amount_cents in the response.
- Restored the key-order test: with three fields, an honest retry could send keys in a
  different order and must not get a 422.

**Approved deviations from the agent's plan:**
- Extra test `test_response_echoes_the_request`, so the echo decision is tested.
- `test_unknown_path_is_404` renamed to `test_old_charge_path_is_404`, since it now
  posts to `/charge`.

Also added: a payer/payee swap case for the 422 test, so sorting keys can't conflate
"Bob owes Alice" with "Alice owes Bob".

**Bugs:** none.

## 2026-11-25: Milestone 3, runner happy path (`8000ebe`)

**Built:** `runner.py`. On the first start it copies the whole payments list into its
own SQLite file as `PENDING` steps (one file = one run). For each step in order: set
`IN_PROGRESS` and save a random UUID token in one transaction, send the request with
that token, check the response, then save it and set `COMPLETED`. On restart, an
`IN_PROGRESS` step is retried with its stored token, and the payload always comes from
the run DB, never the file. If the payments file no longer matches the stored list,
the runner refuses before sending anything. 28 new runner tests (52 total), all run the
runner as a subprocess; a small in-test stub server covers 5xx, 4xx, timeout, and
wrong-echo answers that the real service never gives.

**My decisions (approved from the plan, recorded as decisions 19-23):**
- Payments file is a plain JSON list of `{payer, payee, amount_cents}`.
- Exit codes: 2 invalid file/args, 5 payments file changed (nothing sent).
- Empty payments list rejected for now; revisit in Milestone 5.
- `--timeout` argument, default 5 seconds, so the timeout test runs in under a second.
- M3's "event loader" became a "payments loader"; the event loader moves to M5.

**My addition (decision 24):** verify a 200 before marking `COMPLETED`. The response
must have `request_id` and echo payer, payee, and amount_cents exactly; otherwise print
both, leave the step `IN_PROGRESS`, and exit 6.

**Agent catch while implementing my addition:** in Python `1250.0 == 1250` and
`True == 1`, so a plain dict comparison would accept a float or bool echo. The check
compares canonical JSON text instead, and the test includes a float-amount echo.

**Bugs:** none in the code. The first manual smoke run failed with "no such file or
directory" because of a zsh quoting quirk in the shell script (a command stored in a
variable isn't split into words); rerun with a shell function, it worked.
