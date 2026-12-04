# Demos

Two demos of the same guarantee: a payment request is sent exactly once, even when the
sender crashes at the worst moment.

1. **[Browser demo](#browser-demo-5-minutes)** (5 minutes): the web app, from adding
   two outings to a crash mid-send and Resume. This is the main demo.
2. **[Terminal demo](#terminal-demo-a-crash-after-the-payment-request-was-recorded-and-the-negative-control)**:
   `./demo.sh`, the phase 1 core on its own, including the negative control with
   deduplication switched off.

## Browser demo (5 minutes)

The Sushi crew (Alex, Blair, Casey, Drew, Emery, Finley, Gray) had two outings: sushi,
paid by Alex, and late-night tacos, paid by Casey. Settling up nets both into 6
payment requests. The sender crashes on payment 3 right after the payment service
recorded it, and Resume finishes without asking Drew twice.

Every number below comes from the owner's hand-checked fixture
`tests/fixtures/groups/group_two_outings.json`, and `tests/test_settle_up.py` runs
this same scenario (crash on payment 3, Resume, exactly 6 requests).

### Before you start (2 minutes, before the audience)

Terminal 1, a clean start with the crash control on:

```
.venv/bin/python app.py --reset --demo
```

It prints `app: http://127.0.0.1:8000`, the inbox address and `DEMO MODE`. If 8001
was taken, the inbox line shows the port it used instead.

Terminal 2, the payment service's log, to show the `REPLAY` line later:

```
tail -f data/service.log
```

Browser: one tab on `http://127.0.0.1:8000`, pick **Alex** at "Who are you?". A
second tab on the inbox, `http://127.0.0.1:8001/inbox`: it says "No payment requests
yet" and reloads itself every 2 seconds.

### 1. Add the sushi outing (about 1 minute)

Home → **Sushi crew** → **Add an outing**.

- **Step 1.** Title "Sushi night". The group is already picked. Next.
- **Step 2.** **Import a sample receipt** → **Sushi dinner** (1 receipt, paid by
  Alex). Type the printed total, **131.66**. Next.
- **Step 3.** "✓ Matches the receipt total": items, tax and tip add up to what's
  printed. Next.
- **Step 4.** Who had what is already filled in from the sample. Point at "Each
  person's share so far". Optional: refresh the page; the draft comes back where you
  left it. Next.
- **Step 5.** Review, then **Save outing**. Nothing is sent: saving an outing never
  sends anything.

*Say:* every amount on screen comes from the Python split engine, in integer cents.
The browser only formats it.

### 2. Add the tacos outing (about 1 minute)

**← Back to the group** → **Add an outing**.

- **Step 1.** Title "Late-night tacos". Next.
- **Step 2.** **Split evenly**. Who paid? **Casey**. Total **36.00**. Next.
- **Step 3.** Next.
- **Step 4.** Who's splitting it? **Alex, Casey, Drew**. Next.
- **Step 5.** **Save outing**.

### 3. The group hub (30 seconds)

Back on the Sushi crew hub:

- "You're owed **$110.88**" (Alex paid for sushi; Alex owes Casey $12.00 for tacos;
  both are netted).
- "If you settled up now": **6 payments settle everything (instead of 8 if each
  outing were settled on its own)**. Casey owes Alex $7.16 net, rather than two
  payments in opposite directions.

### 4. Settle up with a crash on payment 3 (1 minute)

**Settle up**. The Approve screen lists the 6 requests and the two outings it will
lock.

- Under **Demo: crash on a payment**, pick **3**. Payment 3 is **Drew → Alex,
  $21.22**.
- **Approve and send**.

The status page shows payments 1 and 2 **✓ Delivered**, payment 3 **Not confirmed**,
payments 4 to 6 pending, and "Stopped on purpose (demo crash)". The runner's log at
the bottom ends with the crash.

Switch to the inbox tab: **Alex received 3 requests**, including Drew's $21.22.

*Say:* this is window C, the hardest crash. The payment service recorded Drew's
request and answered, but the sender died before writing that down. Its own records
say payment 3 is "in progress": it can't tell whether the request arrived. The only
safe move is to retry with the same idempotency key it saved before sending.

### 5. Resume (1 minute)

Back on the status page, **Resume**.

- Payments 3 to 6 turn **✓ Delivered**. The runner's log says `resuming: payment 3 is
  IN_PROGRESS, retrying with stored token`.
- Terminal 2 shows one line: `REPLAY key=...: returning saved response, no new payment
  request`. That's the service recognizing Drew's key and returning its saved answer.
- The inbox: **Alex received 6 requests**, one per person, and none is marked
  `DUPLICATE`. Drew was asked for $21.22 once.

Back on the hub: **Everyone's been asked**, "Waiting on payments". Not "All square":
the app sent requests; the money itself moves outside the app. Open Sushi night:
"Blair's share: $28.53 · requested", and Alex, who is owed, has no badge.

*Say:* exactly-once is at-least-once delivery (the sender retries) plus deduplication
(the service remembers keys). Neither side manages it alone; the terminal demo's
negative control shows the 7th request you'd get without dedup.

Optional, if asked about double-clicks: Approve sends a key made when the screen
opened, and the server stores it as unique, so a double-click or a retried request
returns the same settle-up instead of creating a second one.

### 6. Proof of the math (30 seconds)

In terminal 2 (Ctrl-C the `tail` first):

```
.venv/bin/python -m pytest tests/test_split.py -v
```

Every split-engine test passes against the hand-worked fixtures: exact shares to the
cent, everyone settled to zero, and the fewest possible payments (including
`greedy_loses.json`, where the obvious greedy method needs 4 payments and the engine
finds 3).

### Optional: an unplanned crash (`--demo-slow`)

The crash in step 4 is injected: the runner kills itself at a chosen point. To show
the same recovery after a kill from outside, start the app with:

```
.venv/bin/python app.py --reset --demo-slow
```

`--demo-slow` includes `--demo` and makes the payment service wait 2 seconds after
recording each request before it answers. Nothing else about the service changes. A
settle-up of 6 payments now takes about 12 seconds, and during almost all of it the
runner is waiting for an answer to a request the service has already saved. That is
window C.

Add the two outings as above, Settle up with **Off** under the demo crash, Approve,
and while it sends run this in terminal 2:

```
pkill -9 -f runner.py
```

- The status page: the last delivered payment, then one **Not confirmed**, and
  "Sending was stopped from outside (signal 9)".
- `data/service.log` shows `client gone before the response (request was
  recorded)`: the service saved the request, but nobody was left to hear the answer.
- **Resume**: one `REPLAY` line for that request's key, and the inbox ends at 6 with
  no DUPLICATE.

`tests/test_unplanned_crash.py` runs this same kill-and-resume as a test.

### If something goes wrong

| What you see | What to do |
|---|---|
| `port 8001 is taken; the payment service uses N instead` | Fine. Open the inbox on port N, as printed |
| The app won't start: port 8000 in use | Add `--port 8080` and use that address |
| "The payment service isn't running" on Approve | Ctrl-C and start `app.py` again (without `--reset`), then Approve again. Nothing was created or locked |
| A typo in an outing before settle-up | Ctrl-C, start again with `--reset --demo`, redo steps 1-2 (about a minute) |
| "This group already has a settle-up on the way" | Open it from the hub and Resume it, or restart with `--reset --demo` |
| You restarted the app while it was sending | Wait a few seconds before Resume: the old runner may still be finishing |

## Terminal demo: a crash after the payment request was recorded, and the negative control

```
./demo.sh          # pauses before each step; press Enter to continue
./demo.sh --keep   # same, but keeps the databases and logs and prints where
./demo.sh --port 9000   # use another port (or DEMO_PORT=9000 ./demo.sh)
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

### Watching the inbox

At the start of each round the script prints the inbox address, by default
`http://127.0.0.1:8765/inbox`. Open it in a browser beside the terminal. The page
reloads itself every 2 seconds, so you see each payment request appear as the
runner sends it. It is read-only and has one section per person (payee): who asked
them for money, how much, the `request_id`, and the first 8 characters of the
idempotency key. The top line says whether this service has deduplication on or off.

Both rounds use the same port, so one tab works for the whole demo. Between rounds
the service is down for a moment and the tab may show an error. Reload it once round
2's service is up. If 8765 is busy, the script picks a free port and prints the new
address.

In this fixture everyone pays Alex, so the page has one section, **Alex**. At the end
of round 1 it lists 6 requests and no duplicates. At the end of round 2 it lists 7,
and the two Drew rows are marked **DUPLICATE**, the same as the terminal listing.

### Round 1: deduplication on

**1. Start the service.** It gets a new, empty SQLite file. This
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

### Round 2: deduplication off (`--no-dedup`)

The same five steps, run against a service started with `--no-dedup`. That flag
makes the service skip its idempotency-key check. Its database layout doesn't change.

The runner behaves exactly as before: the same crash, and the same retry with the
same token. This time the count after the resume is **7**. Drew has two requests,
`#3` and `#4`, with the same key, and the service log has no `REPLAY` line.

This is the negative control. It shows that round 1's result comes from the
service's deduplication. The runner's retry alone would have asked Drew twice.

### The point

Neither side gets "exactly once" on its own:

- The **runner** gives *at-least-once*: it saves the token before sending and always
  retries an unfinished step with that same token, so no request is lost.
- The **service** gives *deduplication*: it records the request and the token in one
  transaction, so a repeated token gets the saved answer instead of a new request.

Together they give exactly one payment request per payment, even when the runner
crashes at the worst possible moment.
