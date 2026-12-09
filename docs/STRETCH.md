# Stretch milestones

Read this together with CLAUDE.md. CLAUDE.md's rules, invariants and decisions still apply to every milestone here.

## How every stretch milestone works

1. **One milestone at a time.** Branch off the latest `docs/stretch-done` (or whichever branch the owner names), never off `main`. Name it `stretch/<short-name>`.
2. **Plan mode first.** Show the plan, any schema change, and the decisions that need my call. Wait for my approval before writing code.
3. **Money or count logic needs an owner-written fixture.** I hand-work the expected numbers; put them in the plan so I can check them before tests are written.
4. **Bugs get a failing test first.** Show it failing on the old code, then fix.
5. **Protect the core.** Don't change `split.py` results, `runner.py`, `service.py` or the idempotency/crash logic unless the milestone says so. All existing tests must pass unchanged.
6. **Finish:** decisions in CLAUDE.md, rebuild and commit `frontend/dist`, update DEMO.md (the walkthrough) wherever behavior changed, commit, then a `Notes:` commit. Report the new pytest and vitest counts.
7. **Don't merge or push;** the owner pushes and opens PRs.

## Done

Merged in 3d455b3:

- Confetti polish
- X1: insights and awards, seeded Roommates sample history
- Membership check on writes (`X-Viewer-Id`)
- Tabbed group hub (Outings / History / Insights)
- DEMO.md walkthrough

Merged in 7ef01fc (PR #4):

- S-A: Mark as paid (decisions 106-112), checked against the owner's `group_two_outings_paid` fixture
- Fix: hub tabs showed every panel at once (`.stack`'s `display: flex` beat `[hidden]`)

## Next: X3 — Receipt scanning

- "Scan receipt" on the add-outing step; backend returns a draft from a vision model and never writes to `app.db`.
- A pure validation function checks items − discounts + tax + tip against the printed total and flags mismatches (never auto-corrects).
- The draft pre-fills the existing itemized editor; the user assigns people and saves through the normal path.
- `ANTHROPIC_API_KEY` from the environment only; `.env` in `.gitignore`; with no key the button is hidden. Images are never stored.
- Tests use a fake scanner and recorded JSON replies (fake receipts only), with hand-worked expected flags; one live test skipped without a key.

## After the class (in this order)

1. **S-C: everyday editing** — edit and delete before settle-up, saved default splits, copy-to-group-chat summary.
2. **S-D: group life** — activity feed, phone polish.
3. **Insights round 2** — kind payment stats once Mark as paid exists (never shaming ones).
4. **S-E: crash harness** — every crash point × every payment, resume each, run against planted bugs, report which crash catches which bug.
5. **X2: Firebase login, last** — replaces Viewing as and `X-Viewer-Id`; emulator locally, server-side token checks, no credentials in the repo.
