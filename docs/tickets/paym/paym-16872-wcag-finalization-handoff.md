# PAYM-16872 WCAG Finalization — Session Handoff (2026-07-23)

State dump from the "[WCAG] FINALIZATION" session. Everything below was verified live during
that session; re-verify PR/CI/Jira states before acting on them.

## Where everything stands

**Three consolidated PRs (one per repo), all CI-green at last check, all awaiting review:**

| PR                                                                                         | Contains                                                                                                                                                                   | Notes                                                                                                                                            |
| ------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| [payment-sdk-workspaces#467](https://github.com/cloudbeds/payment-sdk-workspaces/pull/467) | PAYM-17094–17097, PAYM-17076, audit #57 + #58 fixes, demo tooling (branch `feat/PAYM-16872-moradainn-a11y-fixes`)                                                          | Supersedes #466 (closed). PR body has per-ticket bullets incl. `{#57}`                                                                           |
| [bookingengine-front#1608](https://github.com/cloudbeds/bookingengine-front/pull/1608)     | SDK 5.9.3 bump + Partial label map, iframe border contrast, `select-a-country` label, asterisk + invalid-label theme colors (branch `fix/PAYM-16872-moradainn-a11y-fixes`) | Supersedes #1606, #1613 (closed)                                                                                                                 |
| [gx-whistle-guest#868](https://github.com/cloudbeds/gx-whistle-guest/pull/868)             | `requiredIndicator: error.600` in payment theme (branch off `staging` — GX PRs base on staging, base-branches.txt is wrong)                                                | Vercel check fails: Andrew needs a Cloudbeds GX Vercel team invite (pending invite is in his email; or ask the GX team to re-send); non-blocking |

**Commits added to #467 during this session** (beyond the original Moradainn set):
`875da639` invalid-label error.600 (SDK+CTC) · `d86a2b76` merge of #466 (17076 focus ring) ·
`c70a5ad3` #57 announce-on-refocus live regions · `e7b94433` #57 group-level aria-describedby ·
`aa7c3812` CTC border neutral.600 · `62cb3cf0` FormError text error.600 (both default themes) ·
`9f6c61dd` placeholder neutral.700 (both themes; feeds Stripe iframe ::placeholder) + demo harness contrast ·
`a40d995e`/`b9bcb793`/`c7427ddc` demo Dev-tools widget (top-right) with onscreen contrast auditor ·
`aaa421b9` es.ts PromptPay parity.

**Jira** (cloudbeds.atlassian.net): epic PAYM-16872 + children 16873–16880, 17076, 17094–17097 all
**In Review**; 17098 **In Refinement** (upstream-Stripe verdict; audit item #57's residual documented
there too — include both in the Stripe support case). 17094–17098 assigned to Andrew. Coverage map for
audit items #56–65 posted on the epic (with a correction comment: #57 is now fixed to the iframe
boundary in #467, not upstream-only). #58 fully covered (BENG-4171 + #467 label/error/placeholder fixes).

**Translations — audited, all submitted:** SDK en/es 63/63 keys, CTC 47/47 (perfect parity);
BE `select-a-country` in Crowdin source `en-US.json` only (auto-propagates post-merge); GX theme-only.
Known pre-existing, out of scope: pay-by-link has one hardcoded English validation message
(`validation-rules.ts:7`) and no i18n layer at all.

**Contrast — swept and fixed.** All measured checks pass on the branch build: borders 3.88:1 (≥3
non-text — deliberately NOT raised to 4.5, decision confirmed with Andrew: stays on neutral.600 =
Nebula Fog 600, consistent with BENG-4171), labels/asterisks/error text 5.47:1, placeholders 6.14:1,
note text 6.14:1. The **demo Dev-tools widget** (payment-tokenization demo, top-right "☰ Dev tools" →
"Test contrast" → "Test Contrasts") runs the full onscreen audit incl. Stripe-iframe src-param checks.
NOTE: a `contrast-sweep` agent (static token audit of both default themes incl. hover/disabled/accordion/
radio/select states) was dispatched and never reported back — re-run that sweep if state-level coverage
matters (its prompt is reproducible: audit every color token in both default themes vs thresholds).

## Blockers / parked items

1. **Staging login (Okta)** — automated login impossible: the Okta widget on signin.cloudbeds-stage.com
   renders empty because Chrome blocks third-party cookies for login.okta.com. Unblock: Andrew logs in
   manually at https://hotels.cloudbeds-stage.com/connect/335459#/dashboard (engineering@cloudbeds.com,
   password in `.env.example`) OR adds a cookie exception for `[*.]okta.com`. Once in: create the two
   PBLs and fill the placeholders in the browser test guide (below). Chosen properties: **335459**
   (Alona TEST onboarding US, Stripe Platform, PBL✓) and **923344** (Vanilla Villas, DLocal/Tokenex,
   PBL✓, known reservation-room-id 40947861). Commands are in the guide.
2. **GX Vercel invite** (accept the pending email invite, or ask the GX team to re-send) — clears
   #868's only red check.
3. **BE Crowdin**: 3 Learn More aria-label keys pending translation in 31 locales (self-heals; optional:
   ask the BE Crowdin owner to prioritize).

## Key documents (all committed in ai-workspace)

- `docs/tickets/paym/paym-16872-wcag-consolidated-manual-test-plan.md` — master test plan, all 14
  tickets, environments, release path.
- `docs/tickets/paym/paym-16872-moradainn-browser-test-guide.md` — click-and-test guide for
  17094–17097 + #57 check; **two `<CODE>` placeholders await the PBL links** (blocker 1).
- `docs/tickets/paym/paym-16872-moradainn-items-59-64-manual-verification.md` — detailed scripts +
  results tables (fill during the witnessed pass).

## Local repo state (beware)

- `payment-sdk-workspaces`: on `feat/PAYM-16872-moradainn-a11y-fixes`, synced with origin; dirty
  `package-lock.json` (pre-existing, leave).
- `bookingengine-front`: on `fix/PAYM-16872-moradainn-a11y-fixes`; **local branch is BEHIND origin**
  (consolidation merges were pushed via a temp worktree) — `git pull` before working there. Dirty yalc
  WIP on package.json/package-lock.json + untracked `src/setupProxy.js` — pre-existing, do not discard.
  `.claude/worktrees/paym-16872-sdk-bump` worktree still exists (holds the old #1606 branch).
- `gx-whistle-guest`: was clean on `master`; PR branch pushed.

## Remaining work (in order)

1. Human: staging login → mint PBLs → complete the browser test guide links (an agent can do the
   minting via Claude-in-Chrome once a session exists — replicate scripts/staging/create-pay-by-link.js
   API calls via javascript_tool).
2. Human: run the manual test passes (guide + plan). Record results; tickets stay In Review until
   witnessed (never auto-close — team rule).
3. Reviews on #467, #1608, #868. ✅ DONE 2026-07-23: all three posted to #payments_devs — #467 was
   already posted at 17:18 EDT (the "never posted" note above was stale); #1608 and #868 posted at
   18:50 EDT tagging Ruslan/Viktor/Alona/Wylan (same set as the #467 post). Awaiting reviews.
4. Merge #467 → dispatch `cascade.ptok-to-pbl.yml` (workflow_dispatch, patch bumps) → publishes
   payment-tokenization 3.8.3 + payment-sdk 5.9.4 + deploys PBL staging.
   ✅ DONE 2026-07-24: #467 merged by Andrew 13:26 UTC (approved by rbilash + viktormmarkov,
   merge commit 75c6f354); cascade dispatched 13:36 UTC with patch bumps —
   https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/30097530688.
   PT 3.8.3 + SDK 5.9.4 published, PBL built, **Stage-GA released**. Prod-GA job left WAITING on
   the prod-ga environment gate — deliberately NOT approved (prod waits for witnessed testing).
   #868 approved by viktormmarkov (not merged); #1608 still awaiting review.
5. Consumer bump PRs: BE → sdk ^5.9.4 (after merging #1608); mfd-common + mfd-payments → ptok ^3.8.3;
   gx-whistle-guest → sdk ^5.9.4 (after #868; base `staging`). Review each.
   ⏳ PARTIAL 2026-07-24: mfd-common#3240 + mfd-payments#631 (ptok ^3.8.3, base dev) opened and
   posted to #payments_devs. BE and GX sdk ^5.9.4 bumps still pending their PRs merging.
6. Release frontends: BE = draft `v1.15.x` GitHub Release (tag-triggered deploy; carries #1594 + #1607 +
   #1608 — staging is still on v1.14.1 which predates ALL of these); mfd-common/mfd-payments/GX via
   their release trains. Landed check: `curl -s https://static1.cloudbeds-stage.com/booking-engine/latest/remote-entries.json | head -c 200`.
7. Post-deploy staging pass (plan §Tests E) incl. VoiceOver + the two BE-only slices (Spanish
   "Seleccione un país", iframe borders).
8. Jira: transitions only after witnessed testing. PAYM-17098: file Stripe support case (cover #64 AND
   #57 residual; stripe/react-stripe-js#236), record case ID, move to documentation resolution.
9. Follow-ups: Nebula design-system ticket (default input border token fails 1.4.11); optional
   pay-by-link i18n ticket (hardcoded validation message).
