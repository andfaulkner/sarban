# PAYM-16872 — WCAG Remediation: Completion Plan

**Date:** 2026-07-07
**Epic:** [PAYM-16872](https://cloudbeds.atlassian.net/browse/PAYM-16872) — WCAG Legal Compliance Issues
**Deadline:** July 22, 2026 (15 days out)
**Companion docs:** [assessment](./paym-16872-wcag-accessibility-assessment.md) · [investigation](./paym-16872-investigation.md) · [test plan](./paym-16872-wcag-fixes-test-plan.md) · [browser test run](./paym-16872-claude-in-chrome-test-run.md)

**Runnable chain:** the automatable slice of this plan (Steps 1–4 + Jira hygiene + handoff report) is split into a 7-step prompt chain at [`docs/prompts/paym-16872-2026-07-07-prompt.md`](../../prompts/paym-16872-2026-07-07-prompt.md) — run with `./cb chain docs/prompts/paym-16872-2026-07-07-prompt.md`. Steps 5–6 of this plan (merge, release, consumer bumps, epic closure) stay manual because they gate on human review approval.

## Current status (verified 2026-07-07 against Jira, GitHub, and local repos)

**No ticket is Done.** All 8 children are "In Progress" (assignee: Andrew Faulkner); the epic itself is still "To Do". The underlying work, however, is in three distinct states:

### Group A — SDK form fixes: code complete, everything after that missing

PAYM-16873 (#103 field-specific errors), PAYM-16874 (#104 required-fields note), PAYM-16875 (#105 form/fieldset grouping), PAYM-16880 (#110 radio double focus).

- Branch `feat/PAYM-16872-wcag-payment-form` in `payment-sdk-workspaces`, commit `3b48711a`, pushed to origin. Touches `payment-sdk` + `payment-tokenization` packages.
- **No PR opened.** Branch is 4 commits behind origin/main (PBL 1.17.x version bumps) — rebase before PR.
- **Test plan results log (test-plan §12) is completely empty** — the 3–4 hr verification pass across PT demo / PBL / Booking Engine has not been executed.
- Not merged, no package versions released, no consumer bumps (BEng, PBL, GX).

### Group B — Learn More link fixes: substantively fixed in bookingengine-front, tickets never closed

PAYM-16876 (#106 keyboard operability), PAYM-16877 (#107 descriptive link text), PAYM-16879 (#109 identical link text).

- The investigation's key discovery stands: these live in **bookingengine-front** (`SecurePaymentLearnMore.tsx`), not the SDK, despite the epic's original framing.
- The merged **BENG-4058 "links — WCAG 2.2 AA remediation"** commit on beng main already converted the control to `Box as="button"` with `type="button"` (→ #106), added descriptive `aria-label` "Learn more about secure payment" containing the visible text (→ #107), and left `learn-more` as the only usage of that string on the payment page (→ #109, pending on-page verification that no other identical "Learn More" links remain).
- An `.a11y.test.tsx` exists for the component (role, accessible name, keyboard activation, axe).
- **Nobody verified these against staging or transitioned the Jira tickets.**

### Group C — Dialog announcement: PR open, awaiting review

PAYM-16878 (#108 dialog focus/role).

- [PR #1594](https://github.com/cloudbeds/bookingengine-front/pull/1594) (branch `fix/PAYM-16878-learn-more-aria-haspopup`) adds `aria-haspopup="dialog"`. CI: 21 success / 3 skipped. **Review required — no reviewer approval yet.**
- Focus management on open/close is provided by Chakra `Modal` (built-in focus lock) used by `BEOffScreen/Modal`; the modal exposes `aria-label` for its accessible name. The audit's "focus jumps to top of page" claim needs a one-time manual/VoiceOver confirmation on staging, since `blockScrollOnMount={false}` is set and the original finding predates BENG-4058.

## Plan to complete

Ordered by dependency and review latency (get PRs into reviewers' queues first, verify in parallel).

### Step 1 — Open the SDK PR (today, ~30 min)

1. In `payment-sdk-workspaces`: rebase `feat/PAYM-16872-wcag-payment-form` onto origin/main (4 commits behind, all PBL version bumps — expect no conflicts).
2. Run package test suites (`payment-sdk`, `payment-tokenization`) locally to confirm the rebase is clean.
3. Open the PR with the `/create-pr` skill. Reference all four Group A tickets in the body; link the test plan doc.
4. Request review (Marcos/payments reviewers) immediately — review latency is the long pole for the July 22 deadline.

### Step 2 — Nudge PR #1594 review (today, ~5 min)

Already green; just needs a reviewer. Ping in #payments_devs alongside the new SDK PR so both land in one review pass.

### Step 3 — Execute the test plan (this week, ~3–4 hrs)

Run the Claude-in-Chrome guided pass per [`paym-16872-claude-in-chrome-test-run.md`](./paym-16872-claude-in-chrome-test-run.md) on the SDK branch:

- Surface A: payment-tokenization demo (fastest loop) → Surface C: Booking Engine → Surface B: PBL spot-check.
- Fill test-plan §12 results log as it runs; GIF/screenshot evidence attached per child ticket.
- Residual manual items: VoiceOver pass (~10 min guided) + axe DevTools panel scan.
- Any failures → fix on the branch before merge (loop back to Step 1's PR).

### Step 4 — Verify Group B + C on staging and close (this week, ~1 hr)

One browser session on the Booking Engine payment page (staging):

1. **#106:** Tab to "Learn more" — focusable, Enter/Space activates, announced as button.
2. **#107:** Accessible name is "Learn more about secure payment" (DevTools accessibility pane).
3. **#109:** Sweep the payment page for any other "Learn More" text — confirm none, or scope remaining instances (Guests-page recurrence is explicitly outside this epic; flag to Farrah's team).
4. **#108** (after #1594 merges): `aria-haspopup="dialog"` present; opening moves focus into the dialog, Esc closes and returns focus to the trigger.
5. Attach evidence to each ticket; transition PAYM-16876, 16877, 16879 to Done (16878 after merge).

### Step 5 — Merge, release, bump consumers (next week)

Once the SDK PR is approved and the test pass is green:

1. Merge → release new versions of `@cloudbeds/payment-tokenization` and `@cloudbeds/payment-sdk` (follow the repo's version-increment flow; PBL picks it up inside the monorepo).
2. Bump `@cloudbeds/payment-sdk` in **bookingengine-front** (same PR pattern as #1523/#1518) and in the **GX/guest-experience consumer** — confirm which repo consumes it there before assuming.
3. Verify on stage that the deployed bundle actually contains the fixes (per workspace verification rules — check the built artifact, not just source).
4. Transition PAYM-16873/74/75/80 to Done with PR + evidence links.

### Step 6 — Close out the epic (by ~July 17, buffer before July 22)

1. All 8 children Done → transition epic PAYM-16872.
2. Comment on the epic: correction that #106–#109 were bookingengine-front fixes (BENG-4058 + #1594), not SDK — the epic description says otherwise.
3. Notify Marcos/Farrah in the [#payments_devs thread](https://cloudbeds.slack.com/archives/C04S9Q9JPA4/p1782324407333369) with the per-finding disposition so AudioEye re-verification can be scheduled.

## Risk register

| Risk | Mitigation |
|---|---|
| Review latency on 2 PRs eats the 15-day buffer | Open both review requests today (Steps 1–2) |
| Test pass finds regressions in form behavior across 3 surfaces | Test plan already written; run it early (Step 3) so fixes land before review completes |
| GX consumer unknown/unconfirmed | Identify the GX consuming repo during Step 5; if bump can't land by July 22, flag partial-surface completion to Marcos explicitly |
| #109 audit may have counted non-SDK "Learn More" links elsewhere on the page | Step 4.3 sweep decides: close, or split a follow-up ticket scoped to the owning team |
| PCI audit competing for the same capacity window | Groups B/C are near-zero effort (verify + close); front-load them |

## Quick reference

| Ticket | Fix location | Vehicle | Next action |
|---|---|---|---|
| PAYM-16873 | payment-sdk-workspaces | `feat/PAYM-16872-wcag-payment-form` | Open PR, test, merge, release |
| PAYM-16874 | payment-sdk-workspaces | same branch | same |
| PAYM-16875 | payment-sdk-workspaces | same branch | same |
| PAYM-16880 | payment-sdk-workspaces | same branch | same |
| PAYM-16876 | bookingengine-front | BENG-4058 (merged) | Verify on staging → Done |
| PAYM-16877 | bookingengine-front | BENG-4058 (merged) | Verify on staging → Done |
| PAYM-16878 | bookingengine-front | [PR #1594](https://github.com/cloudbeds/bookingengine-front/pull/1594) (open) | Get review → merge → verify → Done |
| PAYM-16879 | bookingengine-front | BENG-4058 (merged) | Page sweep on staging → Done or split follow-up |
