# Final project slides: draft text

Dec 1, 2026 · @A S

Draft text for the six template slides; paste each section into its slide and fill every \[bracket\] before exporting the PDF.

## Slide 1: What you built

**Title:** Exactly-once bill splitting: a crash-safe group payment requester

**Team:** Aditi Srivastava, \[UT EID\]

**Repo:** https://github.com/aditisrivastava0805/agentic-final-proposal · **Slides describe commit:** ddad60d

**Who it's for:** friend groups splitting a shared bill, where one person paid and needs to request money from everyone else.

**Why I built it:** my own hand split of a real 7-person sushi bill ($131.66) was off by up to $6.49 a person. And a program that sends payment requests can double-charge someone if it crashes mid-send.

**What the demo shows:**

- The sushi receipt becomes 6 exact payment requests, computed to the cent.
- I kill the runner after the payment service records request 3 but before the runner saves it.
- On restart it retries with the same stored token: still 6 requests, and the service logs a `REPLAY`.
- The same crash against a service with deduplication off gives 7 requests: one friend asked twice.

## Slide 2: What you contributed

**Starting point:** no starting code. The repository began empty; its first commit, tagged `start` (bd7a500), is already my own Milestone 1 work. No code was reused. Libraries: the Python 3.14.5 standard library (`sqlite3`, `http.server`, `fractions`, `json`) and pytest 9.2.0. The project pivoted from a generic task runner to the bill splitter at tag `pivot-bill-split` after professor feedback.

**Components I own:**

| Component | Job | Key logic |
| --- | --- | --- |
| Split engine (`split.py`) | Receipts to exact shares and the fewest payments | Exact fractions, rounding once with largest remainder, minimum settlement by subset search |
| Runner (`runner.py`) | Sends each payment request exactly once, even across crashes | Saves the intent and a random token before sending; resumes with the stored token; checks the reply |
| Mock payment service (`service.py`) | Stands in for Venmo or Zelle | Idempotency keys in their own table; commits before replying; read-only inbox page |

**Agent role:** Claude Code wrote the code from plans I approved one milestone at a time. I made the design decisions and wrote the hand-checked fixtures. Agent catches I accepted: a `UNIQUE` constraint that would have blocked the negative control; a single-threaded server that an open browser tab would stall; comparing replies as JSON text because `1250.0 == 1250` in Python.

**Why it matters, before and after:**

- **No deduplication (the naive baseline):** a crash at window C, then a resume, gives 4 requests for 3 payments; my version gives 3. Check: `pytest tests/test_crash.py -k window_c`.
- **Greedy settle-up (the common shortcut):** 4 payments on `greedy_loses.json`; my engine uses 3. Check: `pytest tests/test_split.py -k greedy`.

## Slide 3: Decision 1 (evaluation): crash at window C, with a negative control

**Choice:** test the crash after the service has recorded a request but before the runner saves it (window C), and pair it with a service whose deduplication is switched off.

**Alternative:** crash after completion is recorded. That was my original demo, and the professor pointed out it can't tell a correct recovery from basic checkpointing. Without a negative control, a passing test might pass for the wrong reason.

**What I asked the agent:** add named crash points using `os._exit` (a real kill, with no cleanup code running) and a `--no-dedup` flag on the service. I moved the negative control into the crash milestone so the main test is shown able to fail.

**Check and result (sushi event, crash on payment 3):**

| Service | After crash | After resume | Service log |
| --- | --- | --- | --- |
| Deduplication on | 3 requests, payment 3 `IN_PROGRESS` | 6 | `REPLAY` with payment 3's token |
| `--no-dedup` | 3 | 7, Drew asked twice with the same key | no `REPLAY` |

**What I did next:** made this the live demo (`demo.sh`, commit 2df2e5e). The script checks its own exit codes and counts and stops with `DEMO FAILED` if any is wrong.

**Evidence:** `tests/test_crash.py`, `demo.sh`, commit ec78c00.

## Slide 4: Decision 2 (design): exact minimum settle-up, not greedy

**Choice:** find the true minimum number of payments. If n people can be split into k groups whose balances each sum to zero, n − k payments are enough, so the engine searches for the most such groups.

**Alternative:** greedy, where the largest debtor repeatedly pays the largest creditor. It's fast and common, but not always minimal.

**What the agent proposed and I checked:** a subset search over at most 2^10 = 1,024 groups. That cost is why groups are capped at 10 people, a limit I documented. Before any engine code existed, I hand-worked a fixture where greedy loses.

**Check and result:**

- `greedy_loses.json`, worked out by hand: greedy uses 4 payments, the engine uses 3, and both settle every balance to zero.
- 300 seeded random events: every one settles to zero and matches a brute-force minimum computed a different way.
- All four hand-checked fixtures, including my real sushi bill, match to the cent.

**What I did next:** kept greedy only as a test baseline, never for sending money.

**Evidence:** `split.py`, `tests/test_split.py`, `tests/fixtures/greedy_loses.json`, commit ad33662.

*Backup decision, if you'd rather use it:* tax and tip as the receipt's dollar amounts, not percentages. On the real sushi receipt, the 20% gratuity was charged on the pre-discount $117 ($23.40, where a formula gives $20.00), and the tax was $8.26 where 8.25% of $100 gives $8.25.

## Slide 5: Debugging story

**Main story: an open browser tab would have broken the live demo.**

| Part | What happened |
| --- | --- |
| Symptom | With the inbox page open in a browser, the runner's payment request hangs and times out after 5 seconds (exit 3). In the demo, `demo.sh` stops with `DEMO FAILED`. I reproduced it myself: with the single-threaded server and one idle connection held open (nc 127.0.0.1 8765), payment 1 timed out, the runner exited 3, and the script stopped with "DEMO FAILED: expected exit code 7, got 3". A real Chrome tab alone didn't trigger it in my run, so the real-world trigger is intermittent. |
| Narrowing it down | The dedup logic and the runner were unchanged and their tests passed, so the timeout had to come from the service accepting connections. Browsers often open a spare connection and send nothing on it. The service was single-threaded, so it sat waiting on that idle connection while the runner's request queued behind it. |
| Fix | Switched the service to a threaded server (one thread per connection), with each request opening its own SQLite connection and a 5-second busy timeout. The runner stays strictly sequential. |
| Check | Before and after, same idle connection: the old server fails with exit 3; the fixed server runs the demo normally (screenshots in the repo: docs/evidence/debug-before-single-threaded.png and \[after screenshot, not yet committed\]). With the fix: a test holds an idle connection open while a request succeeds; 8 simultaneous requests with the same key give exactly 1 row, so dedup is still correct; the full demo runs with the inbox being polled. 121 tests pass. commit e79e7e6 |

**Agent's role:** the agent predicted the problem while planning the inbox page, then reproduced it by temporarily restoring the old server. I approved the threaded fix and added the per-request connection and busy-timeout requirements.

**Backup story, if you don't use the one above:**

| Part | What happened |
| --- | --- |
| Symptom | During the split engine build, the new validation test that should reject an 11-person event failed on the first run. |
| Narrowing it down | All four hand-checked fixtures still matched to the cent, so the share and settlement logic wasn't the suspect. The engine counts payers and sharers together, so the next place to look was the test's own input. It actually had 12 distinct people. |
| Cause | The test's input was wrong, not the engine. The agent that wrote the test had miscounted its own fixture. |
| Fix | Corrected the test input to 11 people. The engine code and my fixtures were unchanged. |
| Check | The full suite passed (102 tests), and the diff touched only the test. Commit ad33662. |

**Agent's role:** the agent wrote both the engine and the test. My hand-worked fixtures were the independent check that told us which one to trust.

## Slide 6: What remains

**A specific case it gets wrong:** shares are equal only. On the real sushi bill, one friend "had a little at the end" of the shared sake, but the engine charges her a full one-sixth of the $40, the same as everyone who drank. There's no way to say "half a share."

**Other unsupported cases:**

- Two people with the same name are treated as one person.
- A request that has already been sent can't be cancelled. If the receipt changes mid-run, the runner refuses to resume (exit 5) instead of correcting it.

**What my checks don't establish:**

- Only process crashes (`os._exit`) are tested, not power loss or disk failure.
- Only services that honor idempotency keys are covered. A service without them, like a group chat, would need recovery by reading back what was sent.
- One runner per run database; two runners sharing one database are undefined.

**What I'd try next:** weighted shares, using the sushi bill as a hand-checked fixture; a harness that crashes at every point on every payment, with planted bugs; recovery by reading back for services without keys.

## Tuesday morning: barebones submission checklist (due 3:00 PM)

Goal: a complete, honest submission today. Visual polish isn't scored (per Canvas), and the repo and PDF can be improved and resubmitted until **Sat Dec 6, 6:00 PM**.

**1. Finish the repo (about 1 hour)**

- [ ] README via Claude Code: what it is, setup from a fresh clone, one command for tests, how to run `demo.sh`, components, and a "Scope changes" section (Rust proposal, cut to Python, pivot to the bill splitter at tag `pivot-bill-split`). Commit and push
- [ ] Fresh-clone test: clone into a new folder, follow only the README, and run the tests and the demo. Fix anything that breaks
- [ ] Tag the first commit: `git tag start <hash> && git push origin --tags`
- [ ] `git status` is clean and GitHub shows the latest commit

**2. Collect the facts for the slides (10 minutes)**

- [ ] Your UT EID
- [ ] Repo URL
- [ ] Final commit hash, taken after the README commit (`git log --oneline -1`): this is "the commit the slides describe"
- [ ] `start` hash, and the Milestone 4, 5 and 6 commit hashes
- [ ] Python and pytest versions (`python --version`, `pytest --version`)
- [ ] Evidence file names (`git ls-files docs/evidence`)

**3. Barebones slides (1 to 2 hours)**

- [ ] Make a copy of the Google Slides template from the Canvas link
- [ ] Paste each section of this doc into its slide; plain text is fine for today
- [ ] Fill every \[bracket\], including name, EID, repo URL and the commit on slide 1
- [ ] Slide 2 agent credit: Claude Code (code), Codex (slide check), Claude chat (planning and drafting)
- [ ] Read every slide and remove any claim you can't back with a file or output
- [ ] Run `git ls-files --error-unmatch` on every cited path; every one must pass
- [ ] Export as PDF

**4. Submit (15 minutes, before 3:00 PM)**

- [ ] Repo access: public, or add the instructor and TA if private
- [ ] Submit the repo URL to "Final project — demo & code"
- [ ] Submit the PDF to the writeup assignment
- [ ] Book a Friday slot on the demo sign-up sheet with your full name
- [ ] Confirm you're registered as solo (no partner request needed)

**After submitting (by Sat Dec 6, 6:00 PM)**

- [ ] Work out how to direct an agent to make well-formatted slides (likely a slides skill or the template as a base), then rebuild the deck and resubmit
- [ ] Optional code work: crash harness with planted bugs
- [ ] Rehearse the demo from a clean start before Friday
- [ ] After the demo: add any result or clarification staff ask for, then push and resubmit the PDF

**Before the final submission: remove all pending information**

- [ ] Slides: no \[bracket\] placeholders left, no "Backup story" or "Backup decision" notes, no "confirm" or "replace" instructions
- [ ] Repo: `CLAUDE.md` and `NOTES.md` show no "in progress", "awaiting approval", "PROVISIONAL" or "not started" status for finished work
- [ ] Search the repo for leftover markers: `grep -rn -i "pending\|TODO\|TBD\|awaiting\|\[path\]" --include=*.md .`
- [ ] &#91;Add anything else you meant by "pending info"\]
