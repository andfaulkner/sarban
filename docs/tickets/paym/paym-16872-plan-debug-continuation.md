# PAYM-16872 — Continuation: Debug the Test-Plan Steps

**Date:** 2026-07-10
**Recommended effort level:** `/effort high` (see "Why this effort level" below — do NOT use ultracode for this phase)
**Mission:** dry-run every executable step of the v4 test plan against the real environments, find where the plan's instructions break or mismatch reality, fix the plan (and the checklist page) in place, and leave only crisp, verified HUMAN items for Andrew's witnessed pass.

## What this phase is — and is not

The test plan is written and exhaustive; nothing has been *executed* since the 2026-07-07 automated run. Before Andrew spends ~5.5 hours on the witnessed pass, every **DOM / navigation / setup / snippet** step should be debugged end-to-end so none of his time burns on broken instructions. Browser automation (PinchTab or Claude-in-Chrome) can do all of that — the only things it can NOT do are the HUMAN items themselves (trusted Enter/Space keys, VoiceOver listening). Do not attempt those; do not close any Jira ticket (memory rule: automated verification alone never closes a ticket — In Review at most).

## Authoritative artifacts

| Artifact | Location |
|---|---|
| **Test plan v4** (the document being debugged) | `docs/tickets/paym/paym-16872-wcag-full-series-test-plan.md` |
| **Interactive checklist page** (redeploy after every plan fix) | Artifact URL: `https://claude.ai/code/artifact/1f6a1a7f-5903-42cf-bb1d-75f1af455cb4` · source: `~/.claude/jobs/86c6b111/tmp/paym-16872-test-checklist.html` ⚠ job tmp dirs are cleaned when the job is deleted — if missing, regenerate from the plan and pass `url:` to the Artifact tool to keep the same address |
| Completion plan (chain status + history) | `docs/tickets/paym/paym-16872-wcag-completion-plan.md` |
| Old SDK plan (historical §12 log — PR #464 links it) | `docs/tickets/paym/paym-16872-wcag-fixes-test-plan.md` |
| Learn More automated verification (2026-07-07) | `docs/tickets/paym/paym-16872-learn-more-verification.md` |
| Evidence dir | `docs/tickets/paym/evidence/paym-16872/` |

## Current state (verified 2026-07-09/10)

- **Jira:** 16876/16877/16879 **In Review** (reopened after automated-only closure); 16873/74/75/78/80 In Progress; epic To Do. Assignee Andrew.
- **PRs:** [payment-sdk-workspaces #464](https://github.com/cloudbeds/payment-sdk-workspaces/pull/464) open, 10/10 CI green, reviewer `rbilash`, **zero approvals**. [bookingengine-front #1594](https://github.com/cloudbeds/bookingengine-front/pull/1594) open, CI green, `REVIEW_REQUIRED`. Re-check both before relying on pre/post-merge expectations:
  `gh pr view 464 --repo cloudbeds/payment-sdk-workspaces --json state,reviewDecision,mergedAt` (same for 1594).
- **Local checkouts:** `repos/payment-sdk-workspaces` — branch `feat/PAYM-16872-wcag-payment-form`; `repos/bookingengine-front` — branch `fix/PAYM-16878-learn-more-aria-haspopup` (⚠ local BE shows `aria-haspopup` that staging lacks).
- **Pending side-work (parallel track, not this phase's mission but fair game if asked):** review nudges for both PRs; §17a one-line theme PRs (bookingengine-front + gx-whistle-guest `requiredIndicator`); BE translations follow-up (3 aria-label keys).

## Facts already verified — do NOT re-derive (re-check only if stale-dated)

| Fact | Verified | How |
|---|---|---|
| `use-payment-sdk` LD flag ON, fallthrough→true, stage-ga AND production (project `booking-engine`) | 2026-07-09 | LaunchDarkly MCP `get-flag` |
| `show-terms-and-conditions-before-payment` ON stage-ga | 2026-07-09 | same |
| T&C modal = `ModalCancelationPolicy`; Agree path (checkbox `modal-cancelation-policy-checkbox` + button `modal-cancelation-policy-confirm-button`, label "Confirm & Complete Booking") only sets acceptance and reveals the payment page — **does not book** | 2026-07-09, code-verified (`Payment.tsx` onAgree) | source read |
| Multi-method staging properties: 177070, 335459, 196358 (card+PayPal, VERIFIED); 923344 (card+prompt_pay, `requireCvvForPayment:false`); 199538 PayPal INCOMPLETE — avoid | 2026-07-08 | live payments-configuration API |
| Adyen staging properties: 176970 "Godzilla Drunk", 3358057265893428 (US2) | 2026-07-09 | property-selector list |
| `SecurePaymentLearnMore` renders TWICE on the payment page (sidebar + SDK card slot once Card expands) | 2026-07-09 | source (`ShoppingCartCard.tsx`, `PaymentComponent.tsx` slots) |
| 16879's real fix = distinct Read More aria-labels: "Read More about the property" / "Read More about the terms and conditions" (en-US.json:573-575) | 2026-07-09 | source |
| Asterisk fix (`requiredIndicator: error.600` = #B64149 = `rgb(182,65,73)`) inert on BE and GX (host theme **replaces** SDK default in payment-sdk; payment-tokenization **merges** via `extendTheme`) — PBL and demo get it | 2026-07-09 | source (PaymentElement.tsx theme logic; BE/GX theme files lack requiredIndicator) |
| `invalidDate` dead key (zero callers); `invalidField` unreachable fallback | 2026-07-09 | grep |
| Release workflows: `cascade.ptok-to-pbl.yml` (one-dispatch publish PT+SDK → deploy PBL), `pew.release-stage-prod.yml` (webcomponent CDN), BE deploys **only on `v*` tags** via `stage-prod.yml`; landed check `https://static1.cloudbeds-stage.com/booking-engine/latest/remote-entries.json` `.version` | 2026-07-09 | workflow files |
| PT consumers that ship: **mfd-common** (bundles via `CardTokenizationComponentLoader`); render sites mfd-folio Add-Payment / Add-Credit-Cards drawers + mfd-payments Import Cards | 2026-07-09 | grep across repos |
| GX payment surfaces: check-out route `/{locale}/{company}/{guestBookSlug}/reservations/{id}/check-out` + check-in flow step; GX passes its own theme | 2026-07-09 | source |
| Demo page UI: property radios "Property 923344 (Dlocal)" / "Property 335459 (Stripe)"; theme radios; buttons Pre-fill fields / Submit / Validate; `webpack.demo.js` port 80 / host cloudbeds-local.com (lines 36-37); apiToken ~line 55 expired Oct 2024 | 2026-07-09 | source |

## The debug worklist — steps most likely to break, in order

Work through the plan session by session; for each step: execute it literally, and on any mismatch fix the plan text (and checklist) rather than working around silently. Priority targets:

1. **S1.1 staging flow (browser):** does `https://hotels.cloudbeds-stage.com/reservation/QuHmMz` still resolve? Does the room/date flow still match the described clicks? Does the **T&C Agree path** behave as code predicts (payment page stays open, no booking)? This is code-verified but never witnessed — the single highest-value debug item. Confirm Snippet H returns the expected pre-merge values on the live page.
2. **S1.7 two-instance expectation (browser):** on the live payment page with Card expanded, run Snippet I — confirm exactly 2 instances. If staging shows 1, check whether the card slot renders only under conditions we missed (method count, amount) and correct the plan.
3. **Snippet selector drift (browser console):** `.chakra-form__required-indicator` (Snippet J) and `.TabButton` (Snippet L) are assumed class names — verify both match the live BE DOM and the demo DOM; fix selectors in plan + checklist if not.
4. **S2.0 demo boot (shell):** the port/host edit, and the **token workaround** (proxy `onProxyReq` header strip + `localStorage.__paym_sdk_api_url`) — reproduce it from the plan text alone; if any step is ambiguous or fails, rewrite it with the exact diff. Confirm the Stripe 335459 form actually renders in 2026-07 (config API may have moved).
5. **16879-TC2 Read More (browser):** on the live staging payment page, run Snippet K — do the two buttons exist with the expected labels? (Description button is conditional on text length — verify which render on 177070 and note it.)
6. **S3.0 `./psw beng` (shell, long):** run it; record the actual dev URL/port into the plan (currently "follow the script output"); verify the yalc link and the `.RequiredFieldsNote` branch check on the local BE; verify `/es/` and `/fr/` locale prefixes work on the local dev host URL shape.
7. **`./cb create-reservation` and `./cb create-pbl` (shell):** confirm both scripts still run and accept `--property-id 176970` (Adyen) and 923344 (PBL) — the Adyen and Tokenex sections depend on them. If a property isn't PBL-enabled, find out now and update R4/S4.6.
8. **PayPal row visibility (browser):** on a 177070 PBL/BE payment page with amount ≥ $50, confirm two method rows render (the whole 16880 section depends on it) and Snippets F/L return sane data.
9. **CVV=true DLocal property (API):** run the R5 curl over 923343 / 8950676568145972 / 8950738579357740 / 79249266790591; record which (if any) has `requireCvvForPayment: true` into S2.7 item 4, or add the §18a fallback row.
10. **S5 commands (shell, read-only):** `gh run list --workflow=stage-prod.yml`, the remote-entries curl, `npm run dev:payment-element-webcomponent` — confirm each command exists/works as written (don't dispatch any release workflow).

**Out of scope for automation — leave for Andrew:** every HUMAN-labeled TC (trusted Enter/Space, VoiceOver utterances, focus-ring judgment), any payment submission, any Jira closure, anything on prod beyond read-only DOM checks (and even those only if explicitly asked).

## How to record outcomes

- Fix the plan doc in place; keep the v4 header, append a dated `## Debug run log (2026-MM-DD)` section listing each step checked → `OK` / `FIXED (what changed)` / `BLOCKED (why + unblock)`.
- Mirror any step change into the checklist HTML and redeploy with the Artifact tool, passing `url: https://claude.ai/code/artifact/1f6a1a7f-5903-42cf-bb1d-75f1af455cb4` so the address stays stable.
- Commits: `docs(paym): PAYM-16872 <what>` + `Co-Authored-By: Claude <noreply@anthropic.com>` trailer; commit only when asked.
- Browser sessions: check staging login first (redirect to login = re-auth before trusting anything). Prefer the guest-details sidebar instance when a step doesn't strictly need the payment page.
- If an investigation stalls 2–3 steps, pivot per workspace investigation discipline; classify theories disproven vs inconclusive.

## Why this effort level

**Recommend `/effort high`.** The work is serial, interactive debugging against live staging + local dev servers where state (login sessions, running dev servers, a single browser) cannot be shared across parallel agents — ultracode's fan-out buys nothing and risks stepping on the environment; the earlier gap-hunt already did the parallelizable analysis. But `medium` would under-serve it: failures here have subtle multi-cause explanations (stale bundle vs LD flag vs wrong host vs selector drift — the plan documents four distinct causes for one symptom), and each fix must be verified and written back into two artifacts. High effort, one careful agent, hypotheses checked cheapest-first.

## Quick command reference

```bash
# State checks
gh pr view 464 --repo cloudbeds/payment-sdk-workspaces --json state,reviewDecision,mergedAt
gh pr view 1594 --repo cloudbeds/bookingengine-front --json state,reviewDecision,mergedAt
# gh may need dangerouslyDisableSandbox (config read blocked in sandbox)

# Property config (unauthenticated)
curl -s 'https://api.us1.cloudbeds-stage.com/payments-configuration/v1.0/property?propertyId=<ID>' \
  -H 'Accept: application/json' -H 'X-Property-Id: <ID>' -H 'Origin: https://hotels.cloudbeds-stage.com'

# Staging property list
node --input-type=module -e "import('./scripts/staging/shared/property-selector.js').then(async m => (await m.loadProperties()).forEach(p => console.log(p.propertyId, p.name, p.gateway)))"

# Environments
npm run demo --workspace=@cloudbeds/payment-tokenization   # demo (port/host edit first)
./psw start    # PBL https://localhost:3000
./psw beng     # BE + yalc link (longest startup — kick off first)
./cb create-reservation | ./cb create-pbl --property-id <ID>
```
