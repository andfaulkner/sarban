# PAYM-17589 - knowledge dump (everything learned, 2026-09-04 to 2026-09-10)

Ticket: https://cloudbeds.atlassian.net/browse/PAYM-17589 (status "In Progress"; comments and attachments only; never closed by automation). Parent epic: PAYM-17456.

This is the single place to read before touching this ticket again. It is a dump, not a plan: facts, values, locations, failures, and the reasons behind each. Sibling docs hold the detail:

| Doc | What it holds |
| --- | --- |
| `docs/tickets/paym/paym-17589-psw-e2e-and-unit-test-plan.md` | Original plan and dated status blocks per step (steps 1-12, tier 2 run) |
| `docs/tickets/paym/paym-17589-e2e-review-and-improvements.md` | Review pass on PR 492 and the product findings list (section 3.6) |
| `docs/tickets/paym/paym-17589-pr492-validation.md` | The mechanical validation of PR 492: bundle diff, teeth check, fixture drift, flake run, and the split into PR 493 |
| `tmp/handoffs/paym-17589-tier2-attempts-log.md` | 44 numbered attempts from the tier 2 run (local-only) |

## 1. The work, in one paragraph

PR 492 adds Playwright E2E suites (tier 1 hermetic, tier 2 against staging) for payment-sdk, payment-tokenization and pay-by-link in `packages/e2e-tests/`, plus test-id hooks in the shipped packages. Writing the suites surfaced five product bugs, which were first fixed inside PR 492 and on 2026-09-10 split out into PR 493 (merge 493 first; 492 already contains its commits). Tier 2 was run once against staging on 2026-09-09 with real LaunchDarkly state and no overrides; the evidence is on the ticket. A four-step mechanical validation of PR 492 followed on 2026-09-10.

## 2. Repos, branches, PRs

| Item | Value |
| --- | --- |
| Repo | `cloudbeds/payment-sdk-workspaces` (npm workspaces + turbo; `./psw` helper) |
| Base branch | `main` (`.claude/base-branches.txt`); PR 492's merge-base was `ceb535a2`, `main` moved to `f77bf899` (PAYM-17418, PBL smart policy) |
| PR 492 | https://github.com/cloudbeds/payment-sdk-workspaces/pull/492 `feat/PAYM-17589-e2e-tests`. Head after the split: `476910e5`. Label `ai-reviewed`. 10 checks green at `f4ecc2df`; Greptile 5/5; cb:review approved (`pullrequestreview-5149857801`). |
| PR 493 | https://github.com/cloudbeds/payment-sdk-workspaces/pull/493 `fix/PAYM-17589-sdk-tokenization-behaviour-fixes` (from `f77bf899`). 5 commits `a4442fd0..818497c6`. Merge before 492. |
| PR 491 | Side-package unit tests (`test/PAYM-17589-side-package-unit-tests`). Out of scope for everything above. |
| ai-workspace | Docs and scripts committed on whatever branch was checked out (`feat/agents-dashboard-improvements` for the tier 2 status, `feat/graft-init` for the validation work); `docs/tickets/` is gitignored, use `git add -f`. |
| Local layout | The `.worktrees/PAYM-17589-e2e-tests` worktree was collapsed into the main checkout `repos/payment-sdk-workspaces` on 2026-09-09; the main checkout is on `feat/PAYM-17589-e2e-tests`. Its `node_modules` predates the branch (no `@axe-core/playwright`), so tier 1 needs a fresh `npm ci` there. |

Nothing publishes on merge: every publish/deploy workflow (`psdk.publish_to_npm`, `ptok.publish_to_npm`, `pay-by-link--release-stage-prod`, `pew.release-stage-prod`, the `cascade.*` workflows) is `workflow_dispatch` only. `on-push-or-pull-request-to-main.yml` runs checks only.

## 3. Tier 2 (staging) inputs and where each one comes from

All three live in `packages/e2e-tests/.env` (gitignored; `.env.example` lists them).

| Variable | What it really is | How to get it |
| --- | --- | --- |
| `E2E_STAGE_SDK_API_KEY` | The property's payment element key: the `payment_hash` (`be.` prefix, 47 chars) BEng passes as `apiKey`. Not a Stripe key, though 177070's Stripe `publishable_key` equals the harness constant `pk_test_51GxYvf...`. Public: served to every BEng visitor. | From the public BEng page: `POST https://hotels.cloudbeds-stage.com/booking/property_info` (form-urlencoded `property_code=<code>`), read `data.payment_hash`. 177070 = `QuHmMz`, 883351 = `uChhHN`. Verify with `POST api.cloudbeds-stage.com/payment/PaymentElement/v2/settings` with `Authorization: Bearer <key>` -> `success: true`. |
| `E2E_STAGE_API_TOKEN` | MFD OAuth access token (Okta JWT, aud `https://hotels.cloudbeds-stage.com/api`, about 8 h life). A credential. | `window.getAccessToken()` in a logged-in MFD staging tab (mfd-core `bootstrap.ts` exposes it). Re-pull before every run. |
| `E2E_PBL_HASH` | `<propertyCode>.<payByLinkId>` | `./cb create-pbl --property-id 177070 --reservation-room-id 39191110 --amount 25 --email e2e@example.com` (needs a logged-in `hotels.cloudbeds-stage.com` tab in the Chrome profile the script drives), then `packages/e2e-tests/scripts/e2e-create-pbl.sh <link>`. A link is consumed once paid. |
| `E2E_STAGE_PT_PROPERTY_ID` | TokenEx-routed property for the tokenization spec | `923344` (dLocal). 177070 routes to Stripe (`transformPropertyGatewayApiResponse`: StripePlatformGateway + useCVV -> Stripe, anything else -> `tokenex: true`). |
| `E2E_STAGE_PBL_BASE` | Live PBL host | `https://pay-by-link.cloudbeds-stage.com`. The default `paylink.cloudbeds-stage.com` in `.env.example` and `pbl-stage.spec.ts` does not resolve. |

Run: `cd packages/e2e-tests && npm run build:harness && E2E_TARGET=stage npx playwright test --project=stage --reporter=list,html --trace on`. Check `lsof -nP -iTCP:3105 -sTCP:LISTEN` first (see gotchas).

## 4. Staging facts

Properties (stage-ga): 177070 Home sweet home (Stripe platform TEST/VERIFIED, methods card + pay_pal + ebanking via settings, PBL-enabled, SPE flag targeted, BEng code `QuHmMz`); 883351 Phoenix Test (Stripe platform TEST but `status: INCOMPLETE`, settings return tokenex + stripe processors, methods card/apple_pay/google_pay, not SPE-targeted, BEng `uChhHN`; `property_info.id` is 274964 and `primary_name` is a contact name - do not read those fields as the property); 923344 Vanilla Villas (dLocal TEST/VERIFIED, methods card + prompt_pay, `requireCvvForPayment: false`); 323858 Big Falls (Stripe, $0 deposit); 176970 Godzilla Drunk (Adyen).

Endpoints: `payments-configuration/v1.0/property?propertyId=<id>` on `api.us1.cloudbeds-stage.com` is an unauthenticated GET with `X-Property-Id` + `Origin` headers (returns processors, credentials incl. the Stripe publishable key, credit_card_settings, billing_details). `payments-configuration/v1.0/tokenex/authentication_key` (POST, Bearer, `x-property-id`, body `{origins, mode, propertyId}`) returns `403 Invalid CORS request` for a `localhost` origin and 200 for `https://hotels.cloudbeds-stage.com`: a local harness can never get a TokenEx key from staging. `payment/PaymentElement/v2/settings` preflight returns `access-control-allow-origin: null` for localhost but the stage Playwright project runs Chromium with `--disable-web-security`, so that one works.

LaunchDarkly stage-ga (project `default`, read on 2026-09-09; never write): `feature.payment-processing.enable-stripe-payment-element` ON with individual targets incl. `property:177070`, fallthrough Disabled (883351, 923344 -> off); `feature.payment-processing.use-v3-pay-api-in-pbl` ON, fallthrough true; `feature.payment-processing.pay-by-link-front-error-logging` ON, target only `property:923344`.

Real response shapes captured (in the tier 2 traces and `/tmp/claude-502/real-bodies` while it exists): `loadGuestPage` `data.payment` has `email`, `cardholderName`, `cardNumber`, `paidDate`, `nextAction` (camelCase), `customerId`, `expiresAt`, `paymentFee`, `assignToSmartPolicy`; `amount` is a number; `reservationId`/`reservationIdentifier`/`propertyId` are strings. `v3/pay` returns `{success, data: {paymentHash, error_message, next_action, status}, statusCode, statusMessage, errorCode}`; a decline is `success: true, data.status: "failed", error_message: "Your card was declined."`; a same-link race produced `statusCode 500 "An unknown error occurred."`. `settings` `billing_address_fields` is an object for 177070 and `[]` for 883351; `min_amount` is a float (0.5). `checkPaymentStatus` adds `cardNumber`, `cardholderName`, `paidDate`.

## 5. Tier 2 results (2026-09-09, Jira comment 529667, attachments 204670-204677)

| Spec | Result | Reason |
| --- | --- | --- |
| pbl loads | PASS | |
| pbl card success | FAIL then PASS serial | Two workers paid the same link at once (`fullyParallel`, no local worker cap); `--workers=1` passed with `status: successful`. |
| pbl declined | FAIL (product bug) | Backend declined correctly; PBL `processPaymentV3` passes `data` through on `success: true`, `postSubmitCardV3` reads only `statusMessage`, so the guest sees the generic error and `/declined` never renders. Pre-existing in shipped PBL. Needs its own ticket. |
| sdk x3 | FAIL | SPE flag ON for 177070 renders the Payment Element accordion; the spec expects the classic `#card-number` iframe. On 883351 (SPE off) the accordion has three methods and nothing selected; the spec assumes card-only. |
| tokenization x3 | FAIL | TokenEx auth key refused for a localhost origin (above). |

Comment format used (Marcos's on PAYM-17412): first line `Tested in stage: <link>`, then one label + inline screenshot per scenario, LD state with links, report zip attached. Attachments via `POST /rest/api/3/issue/PAYM-17589/attachments` with `X-Atlassian-Token: no-check`; comment via REST v2 with wiki markup (`!file.png|width=700!` renders inline). Jira creds: `JIRA_EMAIL` / `JIRA_API_TOKEN` in ai-workspace `.env`.

## 6. Validation of PR 492 (2026-09-10)

Diff partition: 128 files / +9265; 93 files (+8368) are `packages/e2e-tests/`; 19 shipped source files (+270/-45), of which two `testIds.ts` and most of the rest `data-testid` lines; about 150 behaviour lines in 7 files.

- Bundle diff (source-map `sourcesContent`): payment-sdk bundle sources differ in exactly the 19 files plus a `payment-icons` module-id renumber; payment-tokenization in exactly its 9; zero dependency drift. pay-by-link bundles the workspace SDK via symlink, so its bundle carries the SDK changes.
- Teeth check: each behaviour fix has a tier 1 e2e test that goes red when the fix is reverted (`card-stripe`, `boot-settings` mapping, `methods` ebanking, `load-config` onAuthExpired, `fields-validation` validateOnBlur). No unit test covered the 401 path until PR 493 added three; the `useLayoutEffect` timing is not distinguishable in RTL.
- Fixture drift: `gateway.tokenex.json`/`gateway.unknown.json` model a wrapped `{success, data: {gateway, gatewayConfig}}` shape the API never returns, so the tier 1 TokenEx path runs through the transform's fallback; `pay.*` and `load.*` use invented names (`guestEmail`, `cardholder`, `cardNum`, `paidAt`, `remains`, `message`), wrong casing (`next_action`/`nextAction` swapped), wrong types, and decline as `success:false, status:"declined"`; `min_amount` int vs float; `settings.multi` says `pay_pal.processor: "stripe"`.
- Flake x5: SDK + tokenization 640/640 passed; PBL 265/270 with two test-code flakes: axe `frame-title` on Stripe's untitled helper iframes (`cardNumberButton*` etc.) and a teardown race in `PayByLinkApp.ts:52` (`route.abort()` after the test ended).

## 7. Product findings (not fixed, need tickets or the fix PR)

- PBL v3 decline handling (`postSubmitCardV3`) drops `status: "failed"` / `error_message`.
- Classic card flow cannot handle `stripe_confirmation_details`; a `requires_action`-style response for a plain card resolves silently.
- `AllowCobadgedCards` flag declared but never evaluated.
- `labels` for BEng languages `cn`/`ua`/`vn` dropped by `labels[shortLocale]`.
- `OxxoForm` navigates the current tab on `oxxo_voucher` regardless of `redirectAction`.
- `isHostFormValid`, `slot`, `returnTokenOnly` (outside card), `onCancel` (outside PayPal) dead or partial.
- PayPal: `done` next action + `onSuccess` runs `onSuccess` before throwing.
- eslint in this repo does not flag unreachable code (a misplaced block after `return;` passed `lint:check`).

## 8. Suite follow-ups (e2e package, none blocking merge)

Regenerate `gateway.tokenex*`, `pay.*`, `load.*` fixtures from captured staging bodies and add `fixture-drift.py` as a gate; exclude third-party frames from the axe audit; guard `route.abort()` in `PayByLinkApp`; serialize the PBL stage tests or use one link per test; fix the PBL host default; make `sdk-stage.spec.ts` SPE-aware or card-only; fail fast when `reuseExistingServer` picks up a server that is not the expected build; tokenization stage spec needs a Cloudbeds-origin host.

## 9. Tools built (ai-workspace `scripts/psw-validation/`)

`bundle-diff.sh` (+ `sourcemap-diff.mjs`), `teeth-check.sh`, `extract-trace-bodies.py`, `fixture-drift.py`, `split-behaviour-hunks.py`. Each prints usage with no arguments. They expect scratch worktrees with `npm ci` done (`git worktree add --detach <path> <ref>`).

## 10. Gotchas that cost time

- Stale local servers: `reuseExistingServer: !isCI` means tier 1 silently uses whatever listens on 3105 (mock API) or 3000 (PBL preview). A `mock-api.js` from the deleted worktree 404'd the harness on 2026-09-09; an `npm run start` dev server from 2026-09-04 held 3000 on 2026-09-10. Check `lsof` before any run.
- Sandboxed `$TMPDIR` (`/tmp/claude-502`) differs from the unsandboxed one (`/var/folders/.../T`); `gh`, `curl`, pinchtab and turbo builds need the sandbox off.
- pinchtab: `nav --new-tab --print-tab-id` then `--tab <id>` on every call; `eval` does not await promises (stash results on `window`, read on a second call).
- Andrew's MFD login may be in a different Chrome profile than the one pinchtab drives; `./cb create-pbl` needs the tab in the driven profile.
- bash: `GROUPS` is a reserved array; Playwright/Jest summaries are ANSI-wrapped (strip before grepping); commitlint caps body lines at 100 chars; `gh pr create --body "$(cat <<'EOF' ...)"` breaks on backticks, use `--body-file`.
- Never `git stash` in shared worktrees (57-entry shared stack); WIP commit instead.
- Dropping hunks from a `-U0` diff and applying with `--unidiff-zero` misplaces later hunks unless new-side starts are renumbered; verify splits byte-for-byte (behaviour + test-id patches must reproduce the original file).
- Someone else works in this tree concurrently (commits appeared between mine; a script edit was reverted on disk). Re-read before editing.

## 11. Still owed

1. Merge PR 493, then PR 492 (that order).
2. Post-release BEng check on a staging BEng property: LD stream/evalx uses the stage-ga client id and SPE renders; screenshot into PAYM-17589. Report "released" and "verified" separately.
3. Ticket for the PBL v3 decline bug; tickets or a follow-up PR for section 8.
4. Decisions in the public payments channel, not DMs. Never close the ticket from automation.
