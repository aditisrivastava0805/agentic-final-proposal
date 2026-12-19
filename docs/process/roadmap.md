# Roadmap

Read this together with [CLAUDE.md](../../CLAUDE.md). Its rules, invariants and decisions apply to every milestone here.

## How every milestone works

1. **One milestone at a time.** Branch off `main`, named `portfolio/<short-name>`, `stretch/<short-name>` or `docs/<short-name>`. Never commit to `main`.
2. **Plan mode first.** Show the plan, any schema change, and the decisions that need the owner's call. Wait for approval before writing code.
3. **Money or count logic needs an owner-written fixture.** The owner hand-works the expected numbers; put them in the plan so they can be checked before tests are written.
4. **Bugs get a failing test first.** Show it failing on the old code, then fix.
5. **Protect the core.** Don't change `split.py` results, `runner.py`, `service.py` or the idempotency/crash logic unless the milestone says so. All existing tests must pass unchanged.
6. **Finish:** decisions in CLAUDE.md, rebuild and commit `frontend/dist` (and run `npm run check:phone`) for UI changes, update DEMO.md (the walkthrough) wherever behavior changed, commit, then a `Notes:` commit in `docs/engineering-log.md`. Report the new pytest and vitest counts.
7. **Don't merge or push;** the owner pushes and merges PRs with merge commits.

## Next, in order

1. **P1: rebrand and clean up.** The name Tabby, an MIT license, course material removed, process docs under `docs/`.
2. **P2: README for a stranger.** What it is, why it's interesting, how to run it and its tests, in a few minutes of reading.
3. **P3: CI.** GitHub Actions running pytest and vitest on every push and PR. The Apple Vision scanner tests skip on Linux.
4. **S-E: crash harness.** Every crash point × every payment, resume each, run against planted bugs, and report which crash catches which bug.
5. **P4: live demo.** One container with seeded data, reset nightly, with a demo banner and scanning hidden. The inbox is served through the Flask app as a read-only proxy to the local service, so it works from a phone and when deployed; the service keeps listening on 127.0.0.1 only. (Today the inbox links don't open from a phone: a known limitation in CLAUDE.md.)
6. **X2: Firebase login, last.** Replaces Viewing as and `X-Viewer-Id`; the Firebase Auth emulator locally, ID tokens checked on the server, no credentials in the repo; Viewing as stays as demo mode when Firebase isn't configured.

## Optional later

- **Insights round 2.** Kind payment stats now that Mark as paid exists (never shaming ones).
- **Scan backends: Ollama and Claude.** The scanner is already pluggable (decision 113): add `ollama` (local model, `RECEIPT_SCANNER=ollama` + `OLLAMA_MODEL`) and `claude` (`RECEIPT_SCANNER=claude` + `ANTHROPIC_API_KEY`, from the environment only), each recorded and scored with `scan_eval.py` against the same labels. An API key alone never sends a photo out.
- **Activity: highlight the viewer's lines.** The feed stays group-wide (decision 133; the owner chose no "Just me" filter). Optionally highlight lines that involve the viewer: they acted, they're the payer or payee of a mark, they were added, or they're on that outing's receipts. Display only; needs owner fixture lines for which entries count as involving whom.
- **Dark mode.** New token values only; DESIGN.md is light mode today.
- **Scanner name cleanup.** Merchant-name noise from OCR, and quantities left in item names ("2 Horchata"), checked against the owner's labeled scans.

## Dropped

- **Weighted shares.** A shared item is split equally; that stays a stated limitation.
- **S3: gratuity on pre-discount prices as an option.** It would change how `split.py` allocates tip (decision 15), and the core is protected.

## Done

Merges on `main`'s history (`git log --merges --oneline main`):

- 1b9e4c0 (PR #1): README covering what the app does, the frontend tests and the phase 2 scope.
- 23469f7 (PR #2, `web-app`): the core web app, W1-W4: add-outing flow, Home and group hub with running balances, Approve and settle-up through `runner.py` with live status and Resume, polish and the DEMO.md walkthrough.
- 3d455b3 (PR #3): confetti polish; X1 insights and awards with the seeded Roommates history; the membership check on writes (`X-Viewer-Id`); the tabbed group hub; the DEMO.md walkthrough rewrite.
- 7ef01fc (PR #4, tag `final-submission`): S-A Mark as paid (decisions 106-112), checked against the owner's `group_two_outings_paid` fixture; fix for hub tabs showing every panel at once.
- 3102a69 (PR #5, into `dev`): S-C everyday editing (decisions 123-131): edit and soft-delete an open outing with revisions, saved splits, copy-to-group-chat text checked against `group_two_outings_summary`.
- cb684b4 (PR #6, `dev` into `main`): S-C above, and X3 receipt scanning with the free Apple Vision scanner (decisions 113-122). Python turns printed text into cents and flags anything that doesn't add up, never correcting it. Accuracy against the owner's labels: all money right 8/8, silently wrong 0/8.
- 664d65e (PR #7): S-D group life. The activity feed (decisions 132-137), checked against `group_activity.json`, and phone polish (decisions 138-141, which did S8) with `npm run check:phone`.
- 7ef6682 (PR #8): phone polish 2, fixes from the owner's real-phone test (decisions 142-143).
