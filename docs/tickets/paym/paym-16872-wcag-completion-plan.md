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
- **No PR opened.** Branch is 4 commits behind origin/main (PBL 1.17.x version bumps) — merge main in before PR (no rebasing).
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

1. In `payment-sdk-workspaces`: merge origin/main into `feat/PAYM-16872-wcag-payment-form` (4 commits behind, all PBL version bumps — expect no conflicts). No rebasing or force-pushing anywhere in this plan.
2. Run package test suites (`payment-sdk`, `payment-tokenization`) locally to confirm the merge is clean.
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

## Chain run status (2026-07-07)

Compiled at the end of the prompt-chain run. All statuses below were verified live via `gh` and the Jira API at run time, not assumed from earlier sections of this doc.

### Per-ticket state

| Ticket | Fix vehicle | PR + review state | Verification result | Jira status |
|---|---|---|---|---|
| PAYM-16873 (#103) | payment-sdk-workspaces `feat/PAYM-16872-wcag-payment-form` | [PR #464](https://github.com/cloudbeds/payment-sdk-workspaces/pull/464) OPEN, created 2026-07-07, all 10 checks pass, **no review yet** (reviewer requested: rbilash) | TC-3.1/3.2 PASS on Surface A (PT demo, Stripe); TC-3.3 DOM-proxy PASS (VoiceOver pending); TC-3.4 PARTIAL — Tokenex path blocked (see blockers) | In Progress |
| PAYM-16874 (#104) | same branch / PR #464 | same | TC-4.1 PASS, TC-4.2/4.3 DOM-proxy PASS (VO announcement pending) | In Progress |
| PAYM-16875 (#105) | same branch / PR #464 | same | TC-5.1/5.3 PASS; TC-5.2 (group announced by SR) not run — VoiceOver item | In Progress |
| PAYM-16880 (#110) | same branch / PR #464 | same | TC-6.1–6.4 N/A on Surface A (demo property has no method selector); needs Surface B/C run | In Progress |
| PAYM-16876 (#106) | bookingengine-front BENG-4058 (merged, on staging) | n/a (already merged) | **PASS** on staging ([verification doc](./paym-16872-learn-more-verification.md)) — real `<button>`, in tab order; optional 30-sec manual Enter/Space witness (automation couldn't send trusted keys) | **Closed** |
| PAYM-16877 (#107) | bookingengine-front BENG-4058 (merged) | n/a | **PASS** — `aria-label="Learn more about secure payment"` live on staging | **Closed** |
| PAYM-16879 (#109) | bookingengine-front BENG-4058 (merged) | n/a | **PASS** — full-page sweep found only the one "Learn more" instance; no follow-up ticket needed | **Closed** |
| PAYM-16878 (#108) | bookingengine-front [PR #1594](https://github.com/cloudbeds/bookingengine-front/pull/1594) | OPEN, `REVIEW_REQUIRED`, not merged; CI green | PARTIAL as expected — focus in/Esc/focus-return all PASS on staging today (Chakra Modal); `aria-haspopup` absent until #1594 merges + deploys, then one-attribute re-check | In Progress |
| PAYM-16872 (epic) | — | — | — | To Do |

Note: the plan's Step 4.5 said "transition 16876/77/79 to Done" — they were transitioned to **Closed** (this project's done-category status).

> **Update 2026-07-08:** PAYM-16876, 16877, and 16879 were **reopened to In Review**. The closures rested on automated DOM/browser verification only — no human-witnessed keyboard or screen-reader pass (and for 16876, Enter/Space activation was inferred, never observed, because automation cannot send trusted key events). Closure now gates on the human test cases in the [full-series test plan](./paym-16872-wcag-full-series-test-plan.md), which covers all 8 tickets with per-ticket closure criteria.

### Remaining manual/human items (plan Steps 5–6 — cannot be automated)

1. **Review approvals on both PRs** — payment-sdk-workspaces [#464](https://github.com/cloudbeds/payment-sdk-workspaces/pull/464) (rbilash requested) and bookingengine-front [#1594](https://github.com/cloudbeds/bookingengine-front/pull/1594). Both currently have zero approvals; review latency is the long pole for July 22.
2. **~10-min guided VoiceOver pass + axe DevTools panel scan** — the GUIDED rows in test-plan §12: TC-3.3 (SR announces errors), TC-4.3 ("(required)" announced in iframe labels), TC-5.2 (fieldset group announced), row 7 (Spanish), row 8 (axe scan), TC-9.2 (keyboard sweep). Also the optional 30-sec Tab/Enter witness for PAYM-16876 evidence.
3. **Merge → release → bump consumers** — after #464 approval: release `@cloudbeds/payment-tokenization` + `@cloudbeds/payment-sdk`; PBL picks the new version up inside the monorepo; bump `@cloudbeds/payment-sdk` in **bookingengine-front** and in **gx-whistle-guest** (the GX consumer — verified: its `package.json` depends on `@cloudbeds/payment-sdk ^5.8.1`).
4. **Post-deploy artifact verification** — confirm the built stage bundles (Booking Engine, PBL, GX) actually contain the fixes, not just source. Plus the one-attribute `aria-haspopup="dialog"` re-check on staging after #1594 deploys.
5. **Final Jira transitions and epic closure** — 16873/74/75/80 to Closed after release + verification; 16878 after #1594 merges + re-check; then epic PAYM-16872, with the correction comment that #106–#109 were bookingengine-front fixes (BENG-4058 + #1594), not SDK.
6. **Notify Marcos/Farrah** in the [#payments_devs thread](https://cloudbeds.slack.com/archives/C04S9Q9JPA4/p1782324407333369) with per-finding disposition so AudioEye re-verification can be scheduled.

### Blocked/failed items from earlier chain steps

| Item | State | Recommended unblock |
|---|---|---|
| TC-3.4 Tokenex/Dlocal gateway path (Surface A, prop 923344) | **Blocked** — `tokenex/authentication_key` returns 401; the PT demo's hardcoded staging `apiToken` (demo/App.tsx) expired Oct 2024; fallback settings endpoint 404s on the demo | Obtain a fresh staging API token for the demo, or cover the Tokenex path on Surface B/C (PBL / Booking Engine on a Tokenex property) instead |
| Test plan Surfaces B (PBL) and C (Booking Engine) columns | **Not run** — only Surface A was executed in the automated pass | Run per the Claude-in-Chrome test-run doc; Surface C also unblocks TC-6.x (radio double-focus, N/A on the demo) |
| Trusted keyboard events (Enter/Space) via automation | **Failed (tooling)** — synthesized keys not delivered as trusted; two CDP sessions hung. Escape delivery worked | 30-second manual Tab/Enter witness during the guided VoiceOver pass; not an app defect |
| Payment-page T&C modal auto-open (staging prop 177070) | Caveat, not a defect — dismissing it navigates back a step, so interactive dialog checks ran on the identical component on the guest-details step | None needed; noted for anyone re-running verification |
