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
