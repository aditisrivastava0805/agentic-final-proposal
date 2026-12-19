# Stretch milestones

Read this together with CLAUDE.md. CLAUDE.md's rules, invariants and decisions still apply to every milestone here.

## How every stretch milestone works

1. **One milestone at a time.** Branch off `main` (since S-D merged; `dev` is no longer kept up to date). Name it `stretch/<short-name>`. Never commit to `main`.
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

Done on `stretch/receipt-scan` (not merged yet):

- X3: receipt scanning with the free Apple Vision scanner (decisions 113-122). Scan receipt on add-outing step 2, read on the Mac with no key; the photo is never saved. Python turns printed text into cents and flags anything that doesn't add up, never correcting it. Accuracy against the owner's labels: all money right 8/8, silently wrong 0/8 (only the 2 test receipts measure accuracy).

Done on `stretch/editing` (not merged yet):

- S-C: everyday editing (decisions 123-131). Edit and soft-delete an outing before settle-up, with revisions so a stale edit or Approve is refused; saved splits (named people sets) as quick picks in step 4; copy-to-group-chat text from Python on the hub and the settle-up page, checked against the owner's `group_two_outings_summary` fixture.

Merged in 664d65e (PR #7, `stretch/group-life`):

- S-D part 1: activity feed (decisions 132-137). An append-only `activity` table written in the same transaction as each change, only when something changed; the hub's Activity tab; sample lines for Roommates. Checked against the owner's `group_activity.json` (14 actions, 9 lines).
- S-D part 2: phone polish (decisions 138-141, which did S8). `npm run check:phone` walks every page at 375px and 1280px in the installed Chrome; 44px tap targets everywhere, the four hub tabs fit a phone, Approve and Resume pinned under the thumb, and Take a photo / Choose a photo on a phone. Known gap: the inbox links don't open from a phone (the service listens only on the Mac).

Done on `stretch/phone-polish-2` (not merged yet):

- Phone polish 2: fixes from the owner's real-phone test (decisions 142-143; 64, 67, 75, 103, 127, 133, 136, 138, 139, 141 changed). Hover only on devices that hover; chips keep their width when tapped; Everyone / Clear on each item's header row and one "Save these people" under the items; a share strip of each person's share above Back/Next on a phone; the sample import offered only while the draft is empty (it used to be able to wipe receipt 1); Insights reads well with one outing and is one column on a phone; Activity rows are whole-row taps with "Today" / "Yesterday"; mark lines say "as paid". Scanner noise (merchant name, quantities in item names) is a later milestone.

## Optional later

- **X3 backends: Ollama and Claude.** The scanner is already pluggable (decision 113): add `ollama` (local model, `RECEIPT_SCANNER=ollama` + `OLLAMA_MODEL`) and `claude` (`RECEIPT_SCANNER=claude` + `ANTHROPIC_API_KEY`, from the environment only), each recorded and scored with `scan_eval.py` against the same labels. An API key alone never sends a photo out.
- **Activity: highlight the viewer's lines.** The feed stays group-wide (decision 133; the owner chose no "Just me" filter). Optionally highlight lines that involve the viewer: they acted, they're the payer or payee of a mark, they were added, or they're on that outing's receipts. Display only; needs owner fixture lines for which entries count as involving whom.

## After the class (in this order)

1. ~~S-C: everyday editing~~ (done, above).
2. ~~S-D: group life~~ (done, above).
3. **Insights round 2** — kind payment stats once Mark as paid exists (never shaming ones).
4. **S-E: crash harness** — every crash point × every payment, resume each, run against planted bugs, report which crash catches which bug.
5. **X2: Firebase login, last** — replaces Viewing as and `X-Viewer-Id`; emulator locally, server-side token checks, no credentials in the repo.

### P4: live demo

- Serve the inbox through the Flask app as a read-only proxy to the local service, so it works from a phone and when deployed; the service keeps listening on 127.0.0.1 only. (Today the inbox links don't open from a phone: a known limitation in CLAUDE.md, left as is in S-D.)
