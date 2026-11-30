# Demo: a crash after the payment request was recorded

```
./demo.sh          # pauses before each step; press Enter to continue
./demo.sh --keep   # same, but keeps the databases and logs and prints where
```

The demo uses `tests/fixtures/sushi_dinner.json`: one sushi bill for 7 people, paid by
Alex. The split engine turns it into 6 payment requests, everyone paying Alex back.
Payment 3 is **Drew -> Alex, $9.22**. That is where the runner crashes.

The fixture also holds the expected answers, so the script copies only its `input`
part into a temporary `event.json` (the runner rejects unknown keys). Everything is
created fresh in a temporary folder and deleted at the end. The script stops both
services on exit, including after Ctrl-C.

The script runs the same five steps twice: first against the normal service, then
against one with deduplication switched off. It checks every exit code and count
along the way and stops with `DEMO FAILED` if one is wrong.

## Round 1: deduplication on

**1. Start the service.** It gets a free port and a new, empty SQLite file. This
service stands in for something like Venmo: it records "Drew owes Alex $9.22".

**2. Run the runner with `CRASH_AT=after_effect CRASH_ON_STEP=3`.** Payments 1 and 2
go through normally. For payment 3, the runner saves its idempotency token, sends the
request, and the service records it and answers. Then the runner kills itself
(`os._exit(7)`) before writing down that the answer arrived. This is **window C**, the
hardest crash to handle: the effect happened, but the runner has no record of it.

The runner's steps table shows exactly that: payments 1 and 2 `COMPLETED`, payment 3
`IN_PROGRESS` with its token saved, and payments 4 to 6 `PENDING` with no token yet.

**3. Count the service's payment requests: 3.** The service really did record Drew's
request, even though the runner never heard back.

**4. Resume the runner with no crash variables.** It prints `resuming: payment 3 is
IN_PROGRESS, retrying with stored token`. From its own records the runner can't tell
whether the request reached the service (window B) or was recorded (window C), so it
does the one thing that is safe in both cases: it sends the same request again with
the **same token**. Then it finishes payments 4 to 6.

**5. Count again: 6, one per payment.** The service had already seen Drew's token, so
it returned the saved response instead of recording a second request. Its log shows
one `REPLAY key=...` line, and the key matches the token from step 2. Drew is asked for
$9.22 once.

## Round 2: deduplication off (`--no-dedup`)

The same five steps, run against a service started with `--no-dedup`. That flag
makes the service skip its idempotency-key check. Its database layout doesn't change.

The runner behaves exactly as before: the same crash, and the same retry with the
same token. This time the count after the resume is **7**. Drew has two requests,
`#3` and `#4`, with the same key, and the service log has no `REPLAY` line.

This is the negative control. It shows that round 1's result comes from the
service's deduplication. The runner's retry alone would have asked Drew twice.

## The point

Neither side gets "exactly once" on its own:

- The **runner** gives *at-least-once*: it saves the token before sending and always
  retries an unfinished step with that same token, so no request is lost.
- The **service** gives *deduplication*: it records the request and the token in one
  transaction, so a repeated token gets the saved answer instead of a new request.

Together they give exactly one payment request per payment, even when the runner
crashes at the worst possible moment.
