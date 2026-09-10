# PAYM-17589 - PR 492 validation (mechanical checks)

PR: https://github.com/cloudbeds/payment-sdk-workspaces/pull/492 (`feat/PAYM-17589-e2e-tests`, head `f4ecc2df`, merge-base with `main` `ceb535a2`).
Ticket: https://cloudbeds.atlassian.net/browse/PAYM-17589

Why this doc exists: the PR is 128 files / +9265 lines and cannot be reviewed by reading. These checks are scripted (`scripts/psw-validation/` in ai-workspace) so they can be re-run on any later head. Each step is appended as it finishes.

## What is in the diff (measured, not estimated)

| Area | Files | + | - |
| --- | --- | --- | --- |
| `packages/e2e-tests/` (private, never published) | 93 | 8368 | 0 |
| Shipped source (`packages/*/src`, excl. tests) | 19 | 270 | 45 |
| of which two new `testIds.ts` files | 2 | 85 | 0 |
| Unit tests in shipped packages | 1 | 339 | 0 |
| `.github/workflows` | 2 | 93 | 0 |
| Root/config (`.gitignore`, `turbo.json`, `psw`, root `package.json`, commitlint, pt demo files) | 8 | 168 | 88 |

Behaviour changes, after dropping `data-testid`/`TEST_IDS` lines, are about 150 lines in 7 files: `CreditCardForm.tsx`, `GenericCardForm.tsx`, `BankForm.tsx`, `PaymentElement.tsx`, `useMappingService.ts` (payment-sdk); `useGateway.ts`, `CardTokenForm.tsx` + `PaymentCardForm.tsx` (payment-tokenization). `pay-by-link/src` has no changes.

Release exposure: every publish/deploy workflow in the repo (`psdk.publish_to_npm`, `ptok.publish_to_npm`, `pay-by-link--release-stage-prod`, the cascades) is `workflow_dispatch` only. Merging to `main` runs checks and ships nothing.

## Step 1 - Bundle diff (what a consumer would actually receive)

Script: `scripts/psw-validation/bundle-diff.sh <base_checkout> <head_checkout> <out>` (+ `sourcemap-diff.mjs`). Ran 2026-09-10 with the merge-base in a scratch worktree and the branch head in the main checkout, both freshly built with `turbo run build`.

Two comparisons per webpack package:

1. Source-map `sourcesContent` diff (exact): webpack is re-run with `--devtool source-map` on both sides, then every source file embedded in the bundle is compared. This lists precisely which source files changed inside the shipped artifact, including dependencies.
2. Normalised dist diff: prettier-formatted dist JS, hashes and test-id lines removed, `diff -r`. This turned out to be noisy because terser re-mangles identifiers whenever code shifts (thousands of residual lines for ~150 real ones), so it is reported for completeness only; comparison 1 is the evidence.

### payment-sdk (`dist/index.js`, base 5660 kB -> head 5680 kB)

516 sources in the head bundle: 497 unchanged, 19 differing. The 19 are exactly the PR's shipped-source files (payment-sdk's own 9 plus payment-tokenization's 9, which the SDK bundles) and one webpack context module for `payment-icons` whose only change is a module id renumber (`4226` -> `1845`). No other dependency source differs.

| Source | Status | + | - |
| --- | --- | --- | --- |
| `payment-sdk/src/components/payment-element/PaymentElement.tsx` | CHANGED | 7 | 3 |
| `payment-sdk/src/components/payment-methods/Bank/BankForm.tsx` | CHANGED | 4 | 4 |
| `payment-sdk/src/components/payment-methods/CreditCard/CreditCardForm.tsx` | CHANGED | 30 | 0 |
| `payment-sdk/src/components/payment-methods/CreditCard/GenericCardForm.tsx` | CHANGED | 13 | 9 |
| `payment-sdk/src/components/ui-elements/FailedToLoad.tsx` | CHANGED | 2 | 1 |
| `payment-sdk/src/components/ui-elements/Slot.tsx` | CHANGED | 4 | 0 |
| `payment-sdk/src/index.ts` | test-id only | 1 | 0 |
| `payment-sdk/src/queries/useMappingService.ts` | CHANGED | 29 | 7 |
| `payment-sdk/src/testIds.ts` | ADDED | 40 | 0 |
| `payment-tokenization/src/components/CardReaderWrapper.tsx` | CHANGED | 6 | 1 |
| `payment-tokenization/src/components/CardTokenForm.tsx` | CHANGED | 4 | 1 |
| `payment-tokenization/src/components/PaymentCardForm.tsx` | CHANGED | 13 | 0 |
| `payment-tokenization/src/components/RenderComponent.tsx` | CHANGED | 3 | 0 |
| `payment-tokenization/src/components/ui/CardBrandIcon.tsx` | test-id only | 2 | 1 |
| `payment-tokenization/src/components/ui/FailedToLoad.tsx` | CHANGED | 4 | 1 |
| `payment-tokenization/src/hooks/useGateway.ts` | CHANGED | 34 | 9 |
| `payment-tokenization/src/index.ts` | test-id only | 1 | 0 |
| `payment-tokenization/src/testIds.ts` | ADDED | 47 | 0 |
| `node_modules/payment-icons/min/ lazy ... (webpack context module)` | module id only | 1 | 1 |

"CHANGED" is the script's conservative label for any hunk that is not purely a test-id line; several of these (`FailedToLoad`, `Slot`, `RenderComponent`, `CardReaderWrapper`) are a wrapper element or attribute added for a test id. The 7 behaviour files above are the ones that matter.

### payment-tokenization (`dist/index.js`, base 2332 kB -> head 2340 kB)

124 sources: 115 unchanged, 9 differing, all in `payment-tokenization/src` (same 9 rows as above). Dependency sources differing: 0.

### pay-by-link (`build/`, 2992 kB both sides)

No `pay-by-link/src` changes, but the normalised main bundle still differs: `@cloudbeds/payment-sdk` is a workspace symlink, so the PBL build bundles the head SDK and the residual is the SDK's changes (the per-env mapping fallback strings appear verbatim). Consequence: a PBL release cut from this branch carries the SDK behaviour changes even though PBL's own code did not change. rsbuild emits no source map here, so no per-file table.

### Step 1 conclusion

The 8.4k lines of test code do not reach any shipped artifact. What ships is exactly the 19 source files in the PR (of which 7 carry behaviour), plus their effect on the PBL bundle through the workspace link. No dependency changed. Reports: `report/summary.md`, `report/*.sourcemap.md`, `report/*.diff` in the run's out dir (not committed; regenerate with the script).

## Step 3 - Teeth check (does a test go red when each fix is removed?)

Script: `scripts/psw-validation/teeth-check.sh <head_worktree> <base_ref> <out> [group ...]`. It runs in a scratch worktree of the branch head. For each group it builds a reverse patch of the branch's changes to the listed files, drops hunks that only add test ids, applies it, rebuilds the package with turbo, rebuilds the e2e harness, then runs that package's tier 1 Playwright project and its Jest suite. The worktree is restored after every group. Ran 2026-09-10 against `f4ecc2df` with base `ceb535a2`.

Baseline (nothing reverted): payment-sdk e2e 72 passed, Jest 195 passed / 1 skipped; payment-tokenization e2e 56 passed / 2 skipped, Jest 982 passed. (One baseline repeat had a single payment-sdk e2e failure, `card-stripe.spec.ts` "valid card: validate() true ... onSubmit receives a cbpm1_ hash", `expect(true)` got `false`; carried into step 5 as a flake candidate.)

| Behaviour change reverted | Files | Result | What went red |
| --- | --- | --- | --- |
| `CreditCardForm.submit()` resolves `{success:false}` on token / payment-method / hash errors | `CreditCardForm.tsx` | e2e 3 failed / 69 passed; Jest unchanged | `card-stripe.spec.ts` "a failed hash request is reported to /error ..."; `guest-billing-l10n-theme.spec.ts` x2 (BEng guest without address1; billing_address_fields from settings) |
| Per-env mapping fallback (PAYM-17463) | `useMappingService.ts` | e2e 1 failed / 71 passed; Jest unchanged | `boot-settings.spec.ts` "mapping call sequencing ... mapping failure falls back per env" |
| `BankForm.submit()` returns its promise; `pm` -> `payMethod` so `paymentMethod` is set | `BankForm.tsx` | e2e 1 failed / 71 passed; Jest 1 failed | `methods.spec.ts` "ebanking: validate() true, submit() calls onSubmit with ..."; one BankForm unit test |
| 401 -> `onAuthExpired` (hook, types, two components) and `validateOnBlur` passthrough | `useGateway.ts`, `@types/gateway.ts`, `CardTokenForm.tsx`, `PaymentCardForm.tsx` | e2e 2 failed / 54 passed; **Jest unchanged (982 passed)** | `load-config.spec.ts` "onAuthExpired fires on 401 from gateway config call"; `fields-validation.spec.ts` "validateOnBlur false - does not validate on blur" |
| `PaymentElement` / `GenericCardForm` DOM test hooks (hidden loading div instead of `null`, wrapper `<div>` around the card form, test-id attributes) | `PaymentElement.tsx`, `GenericCardForm.tsx` | e2e 27 failed / 45 passed | Selector-based tests. Not a logic fix; listed because the wrapper div and the loading placeholder are DOM shape changes a consumer's CSS could see. |

Notes:

- The first attempt at the tokenization group reverted the hook and the components separately and did not compile (the feature spans four files). Groups were merged; the table shows the compiling run.
- Every behaviour fix is guarded by at least one tier 1 e2e test that fails when the fix is removed.
- **The 401 -> `onAuthExpired` path has no unit test.** `useGateway.spec.ts` (582 lines, pre-existing, unchanged by the PR) passes 18/18 with the feature reverted and contains no `401`/`onAuthExpired` case; it was re-run with `--no-cache` to be sure. The `useLayoutEffect` ref fix that Greptile asked for (`f4ecc2df`) has no test at any level that distinguishes it from the earlier `useEffect` version. The only unit-test file the PR adds is `payment-sdk/src/__tests__/payload-contract.spec.tsx`.
- Reverting the `CreditCardForm` fix also fails two guest/billing tests, so those tests depend on `submit()` resolving on error rather than testing it directly; fine as a guard, but the failure names would mislead during triage.

### Step 3 conclusion

The four real fixes in the PR are each held in place by tier 1 e2e tests. Unit coverage of the tokenization 401 path is missing, and the `useLayoutEffect` timing fix is untested. Neither blocks merge; both belong on the follow-up list for the fix PR.

## Step 4 - Fixture drift (do the mocks match staging?)

Scripts: `scripts/psw-validation/extract-trace-bodies.py` (pulls every JSON response from a Cloudbeds host out of Playwright `trace.zip` files) and `scripts/psw-validation/fixture-drift.py` (compares each mock fixture with the real bodies for the same route: key paths, scalar types, and value domains for status-like fields). Real bodies came from the tier 2 traces of 2026-09-09 plus two unauthenticated `payments-configuration` GETs: 21 distinct responses over 9 endpoints (settings x6, loadGuestPage x3, v3/pay x3 - successful, failed, 500 -, hash x4, checkPaymentStatus, labels, terms, mapping, payments-configuration x3). Not captured: `tokenex/authentication_key` (staging refuses a localhost origin and the MFD token had expired), so `tokenex-auth-key.json` is unchecked.

Totals: 35 fixtures, 34 compared. 844 paths staging returns that fixtures omit (mostly benign: fixtures are scenario subsets and staging bodies carry more payment methods), 104 paths fixtures invent that staging never returned, 47 scalar type mismatches, 24 status-value mismatches. Full report in the run's `report.md`. What matters:

### Shape-level drift (the mock models an API that does not exist)

- `gateway.tokenex.json` and `gateway.unknown.json` are `{success, data: {gateway, processor, gatewayConfig: {...}}}`. The real `payments-configuration/v1.0/property` body is `{processor: [...], payment_method: [...], credit_card_settings, billing_details, ...}` - the shape `gateway.stripe.json` and `gateway.tokenex-no-cvv.json` use. `transformPropertyGatewayApiResponse` finds no card processor in the wrapped shape and falls back to `{tokenex: true}`, so every tier 1 TokenEx scenario passes through the fallback branch, never through a realistic dLocal/TokenEx response. A real dLocal body (923344) is now captured and should replace the fixture.
- `pbl/pay.*.json` vs real `v3/pay`: fixtures put `nextAction` (camelCase) and `message` under `data`; staging returns `next_action`, `error_message`, `paymentHash`, `status` plus the `statusCode`/`statusMessage`/`errorCode` envelope. Decline is `success: false, status: "declined"` in the fixture and `success: true, status: "failed"` on staging. This is the drift that let the PBL decline bug (tier 2 finding) through tier 1. `Form.tsx` reads both `nextAction` and `next_action`, so the pending fixtures happen to work.
- `pbl/load.*.json` vs real `loadGuestPage`: fixtures invent `guestEmail`, `cardholder`, `cardNum`, `cardType`, `paidAt`, `remains` and use `next_action`; staging has `email`, `cardholderName`, `cardNumber`, `paidDate`, `nextAction`, `customerId`, `expiresAt`, `paymentFee`, `assignToSmartPolicy`. PBL reads `email` and `nextAction`/`next_action`, so tier 1 renders an empty email from every load fixture. Types: fixture `amount` is a string, staging a number; fixture `reservationId`/`reservationIdentifier`/`propertyId` are numbers, staging strings.

### Type and value drift worth fixing

- `settings.*.json`: `payment_method_configurations.*.constraints.min_amount` is an integer in every fixture and a float (`0.5`) on staging. `settings.multi.json` gives `pay_pal.processor: "stripe"`; staging says `"paypal"`.
- `settings.*`: `billing_address_fields` is an object for 177070 but an empty array `[]` for 883351. No fixture models the array. `billingConfigApiToObject` uses `Object.keys`, so `[]` is handled today, but the variance is untested.
- `pbl/status.*.json`: staging adds `cardNumber`, `cardholderName`, `paidDate` and the envelope; fixture `declined` status is never seen from staging (`successful` only, in our captures).
- `pbl/labels.json` lacks 35 label keys staging returns (PBL falls back to defaults, so tier 1 never renders real copy). `mapping.json` lacks `island_id`/`island_crm_base_url` (unused by the SDK).

### Benign

`hash.json` matches exactly. Most "missing in fixture" paths are extra payment methods (apple_pay, google_pay, ebanking) present on the staging properties, and the `settings.*` scenario fixtures deliberately model subsets.

### Step 4 conclusion

Tier 1 is hermetic but four fixture families (`gateway.tokenex*`, `pay.*`, `load.*`, the `min_amount` type) do not match what staging returns. The captured real bodies are the fix: regenerate those fixtures from them and keep `fixture-drift.py` as a CI or pre-release gate so the mocks cannot silently diverge again. None of this changes the PR's shipped code; it lowers confidence in what tier 1 proves until the fixtures are corrected.
