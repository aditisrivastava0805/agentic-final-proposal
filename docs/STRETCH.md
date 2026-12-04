# Stretch milestones

Read this together with CLAUDE.md. CLAUDE.md's rules, invariants and decisions still apply to every milestone here.

## How every stretch milestone works

1. **One milestone at a time.** Branch off `main`, named `stretch/<short-name>`.
2. **Plan mode first.** Show the plan, any schema change, and the decisions that need my call. Wait for my approval before writing code.
3. **Money or count logic needs an owner-written fixture.** I hand-work the expected numbers; put them in the plan so I can check them before tests are written.
4. **Bugs get a failing test first.** Show it failing on the old code, then fix.
5. **Protect the core.** Don't change `split.py` results, `runner.py`, `service.py` or the idempotency/crash logic unless the milestone says so. All existing tests must pass unchanged.
6. **Finish:** decisions in CLAUDE.md, rebuild and commit `frontend/dist`, update DEMO.md (the walkthrough) wherever behavior changed, commit, then a `Notes:` commit. Report the new pytest and vitest counts.
7. **Don't merge or push.** I merge after checking it in the browser and running the walkthrough.

## Hard deadline

The graded repo freezes **Saturday Dec 5, 6:00 PM**. Anything not merged and green by about **2 PM Saturday** stays on its branch.

## Done (merged in 3d455b3)

- Confetti polish
- X1: insights and awards, seeded Roommates sample history
- Membership check on writes (`X-Viewer-Id`)
- Tabbed group hub (Outings / History / Insights)
- DEMO.md walkthrough

## Next: S-A — Mark as paid (before the edit close)

Goal: the app only *sends requests*; let people record that a payment actually happened, so a group can reach a true "All square".

- A delivered payment request can be marked paid by its payer or its recipient (via Viewing as), and unmarked to fix mistakes. Record who marked it and when.
- Only delivered requests can be marked; pending or not-confirmed ones can't.
- Marking is idempotent: a double click or repeated request gives the same result and no duplicate rows. Uses the membership check.
- Hub: "Waiting on payments · 4 of 6 paid" while some are open, then "All square" with the existing confetti, once.
- Seeded sample settle-ups stay "sample" and can't be marked.
- App layer only: paid state lives in `app.db` (STRICT, migration-safe with `--reset`).
- Fixture (I write it): `group_two_outings` settled; I pick which 4 of the 6 payments are paid and hand-work the expected hub text and who's still open.
- Tests: API tests (mark, unmark, idempotent repeat, non-member 403, not-delivered refused, all paid → All square), vitest for the UI states.

## Only if S-A is merged by about noon Saturday: X3 — Receipt scanning

- "Scan receipt" on the add-outing step; backend returns a draft from a vision model and never writes to `app.db`.
- A pure validation function checks items − discounts + tax + tip against the printed total and flags mismatches (never auto-corrects).
- The draft pre-fills the existing itemized editor; the user assigns people and saves through the normal path.
- `ANTHROPIC_API_KEY` from the environment only; `.env` in `.gitignore`; with no key the button is hidden. Images are never stored.
- Tests use a fake scanner and recorded JSON replies (fake receipts only), with hand-worked expected flags; one live test skipped without a key.

## After the class (in this order)

1. **S-B: weighted shares** — "had a little" = half share. Core change to `split.py`'s event format (optional weights); every phase 1 test must still pass; fixture: the sushi bill with a half share, hand-worked.
2. **S-C: everyday editing** — edit and delete before settle-up, saved default splits, copy-to-group-chat summary.
3. **X3: receipt scanning**, if not done Saturday.
4. **S-D: group life** — activity feed, phone polish.
5. **Insights round 2** — kind payment stats once Mark as paid exists (never shaming ones).
6. **S-E: crash harness** — every crash point × every payment, resume each, run against planted bugs, report which crash catches which bug.
7. **X2: Firebase login, last** — replaces Viewing as and `X-Viewer-Id`; emulator locally, server-side token checks, no credentials in the repo.
