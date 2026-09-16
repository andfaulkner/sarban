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

## Step 5 - Flake run (tier 1, `--repeat-each=5`)

Ran 2026-09-10 from a scratch worktree of `f4ecc2df` with a fresh `npm ci` and a fresh build (the main checkout's `node_modules` predates the branch and lacks `@axe-core/playwright`, so tier 1 cannot run there until `npm ci` is repeated; not done because a dev server was running from it).

| Project | Runs | Result | Failures |
| --- | --- | --- | --- |
| payment-sdk + tokenization | 130 tests x5 = 650 | 640 passed, 10 skipped (the 2 documented skips x5), 0 failed | none. The one-off `card-stripe.spec.ts` "valid card ... cbpm1_ hash" failure seen in a teeth-check baseline did not recur. |
| pay-by-link | 54 tests x5 = 270 | 265 passed, 5 failed | `a11y.spec.ts` "main payment page passes axe audit" 4/5; `flags.spec.ts` "error logging posts to frontError when flag enabled" 1/5 |

Caveat for the pay-by-link rows: `playwright.config.ts` has `reuseExistingServer: !isCI` for the PBL preview on port 3000, and port 3000 was held by an `npm run start` dev server launched from the main checkout on 2026-09-04 (same head, `f4ecc2df`). The run therefore exercised a dev-mode build with HMR instead of `rsbuild preview`. Same source, different bundle mode. Both failures below are in test code, not in the app, so the caveat does not change the reading; a clean rerun after stopping that server is one command.

What failed and why:

- `a11y.spec.ts`: every failure is the axe rule `frame-title` ("Frames must have an accessible name") on Stripe's hidden helper iframes: `iframe[name="cardNumberButton…"]`, `cardExpiryButton…`, `cardCvcButton…`. These are Stripe.js internals with no `title`; the app cannot fix them and the audit should exclude third-party frames (or scope to the app's own DOM). Whether they are present when axe runs is timing-dependent, which is why CI's single run passed and this run failed 4 of 5.
- `flags.spec.ts`: `route.abort: Route is already handled!` at `src/pages/PayByLinkApp.ts:52`, followed by `browserContext.close: Test ended`. The mock route handler forwards to the mock server; when a request is still in flight at test end, `route.fulfill` rejects and the `catch` calls `route.abort()` on a route Playwright has already closed. Teardown race in the page object; guard the abort or check `page.isClosed()`.

Also observed twice in this work: stale local servers on the ports tier 1 reuses (a `mock-api.js` from the deleted worktree on 3105 on 2026-09-09; the dev server on 3000 today). With `reuseExistingServer: !isCI`, a local tier 1 run silently tests whatever is listening. Worth a startup check in the config or a `psw` guard.

### Step 5 conclusion

The SDK and tokenization suites are stable over 5 repeats. The PBL suite has two test-code flakes (third-party iframes in the axe audit; a teardown race in the mock router), both fixable in the e2e package without touching shipped code.

## Overall reading (2026-09-10)

- What ships from PR 492 is exactly 19 source files, 7 of them with behaviour changes, and nothing publishes on merge. Steps 1 and 3 hold for the shipped code: the bundle contains only those changes and every behaviour fix has an e2e test that catches its removal.
- What the 8k lines of tests prove is weaker than the pass counts suggest: four fixture families do not match staging (step 4), the tokenization 401 path and the `useLayoutEffect` fix have no unit coverage (step 3), and the PBL suite has two flakes (step 5).
- Follow-ups for the e2e package, none blocking merge: regenerate `gateway.tokenex*`, `pay.*`, `load.*` from the captured staging bodies and add `fixture-drift.py` as a gate; exclude Stripe frames from the axe audit; guard `route.abort()` in `PayByLinkApp`; serialize the PBL stage tests or use one link per test; fix the `paylink.` host default; make `sdk-stage.spec.ts` SPE-aware; consider failing fast when a reused local server is not the expected build.
- Follow-ups for shipped code (belong in the fix PR): unit tests for the 401 -> `onAuthExpired` path and the ref timing; PBL's v3 decline handling (`postSubmitCardV3` ignores `status: "failed"` / `error_message`), which is a pre-existing bug the fixtures hid.

## Step 6 - Behaviour fixes split into PR 493 (2026-09-10)

The 7 behaviour files were split out of PR 492 into `fix/PAYM-17589-sdk-tokenization-behaviour-fixes` -> https://github.com/cloudbeds/payment-sdk-workspaces/pull/493 (base `main` at `f77bf899`), one commit per fix plus `test(pt)` with three `useGateway` cases for the 401 -> `onAuthExpired` path (they do not compile against `main`'s hook, so they have teeth). Test-id hooks stay in 492. 493 was then merged into `feat/PAYM-17589-e2e-tests` (`d7025127`, reconciled with upstream as `476910e5`), so 492's tier 1 keeps passing and merging 493 first leaves 492 with only test code and DOM hooks.

How the split was done and verified: `scripts/psw-validation/split-behaviour-hunks.py` classifies each `-U0` hunk as behaviour or test-id (test-id lines, punctuation-only lines, and JSX attribute re-wrapping whose only new content is `data-testid`). The behaviour patch is applied to `main`'s files. Verification is byte-level: applying the behaviour patch and then the test-id patch must reproduce PR 492's files, and the merge of 493 into 492 must leave the 7 files with an empty diff against `f4ecc2df`. Both held on the final run.

Lesson recorded because the first attempt got it wrong: dropping hunks from a `-U0` diff leaves later hunks with stale new-side start lines, and `git apply --unidiff-zero` then lands them too low. The first fix branch had `CreditCardForm`'s resolve blocks after `return;` (dead code) and `PaymentCardForm`'s `onAuthExpired,` inside comment blocks. Build, `lint:check` and Jest all passed on that broken branch; only the byte-level merge check caught it. The script now renumbers new-side starts after dropping hunks, and the branch was rebuilt and force-pushed (own branch, no PR yet, nobody had pulled) before PR 493 was opened. Two side findings: eslint does not flag unreachable code in this repo, and the `--test-ids` side of the split still places pure-insertion attribute hunks two lines early, which is harmless (that side is never applied) but means the tool is only trusted for the behaviour side.

Still owed after 493 merges: run `psdk.publish_to_npm` / `ptok.publish_to_npm` when a release is wanted (nothing publishes on merge), staging verification per the BEng commitments, then bump consumers.

How to rerun: the four scripts live in `scripts/psw-validation/` (`bundle-diff.sh`, `teeth-check.sh`, `extract-trace-bodies.py`, `fixture-drift.py`) and print their usage when run without arguments. The scratch worktrees used here were removed after the runs; recreate one with `git worktree add --detach <path> <ref>` followed by `npm ci` in it.

## Status - 2026-09-11 - third pass on both PRs

A third review pass read every file on both PRs and fixed what it found. Full record:
`docs/tickets/paym/paym-17589-third-pass.md`. Summary of what changed since this doc was written:

- Heads moved. 493 is now `0259a368` (was `818497c6` here), 492 is now `24bb2e18` (was
  `f4ecc2df`). `main` moved from `f77bf899` to `f89dd050`; both branches sit on it.
- 493's head is **not** an ancestor of 492's - 492 carried the superseded-request fix as its own
  commit rather than through a merge. Content parity across the 7 behaviour files was verified
  instead and holds: they differ only by test-id material.
- Two shipped-code defects found and fixed on 493: `CreditCardForm.submit()` could still hang on
  three paths the earlier fix did not cover (reachable through a consumer `onError` that throws),
  and `useGateway` never retried after a 401 because the skip guard included `error`, so a
  consumer that re-authenticated and passed a fresh `apiToken` stayed stuck - which defeats the
  `onAuthExpired` feature the PR ships. Both have failing-first tests.
- Nine test-package fixes on 492: the `route.abort()` teardown race, third-party frames excluded
  from the PBL axe audit (both step 5 flakes), the `paylink.` host default, serialized PBL stage
  specs, a fail-fast guard against a mock API from another checkout, the `[PT]` blanket console
  allowlist, a misnamed mapping test, dead `TEST_IDS` entries, and the `gateway.tokenex*`
  fixtures regenerated from the staging body captured on 2026-09-09.
- Step 4's fixture drift is therefore partly closed. The `pbl/load.*`, `pbl/pay.*` and
  `pbl/status.*` families are deliberately left: making the decline fixture truthful turns the
  tier 1 decline test red by exposing the PBL v3 decline bug, and that family only drives the
  pay-by-link project, which could not be run on this machine. It belongs with the PBL fix.
- Three claims in the earlier docs are corrected in the third-pass doc: the BEng "hang" is
  covered by `onError`; MFD never passed `validateOnBlur`; and Greptile's P1 was not benign.
- `/tmp/claude-502/real-bodies` still exists (23 captured responses) and was used for the gateway
  fixtures. Move it somewhere durable before finishing the PBL families.

Gates: 493 green locally and 9/9 in CI. 492 green locally for lint, all four Jest suites and the
payment-sdk + tokenization Playwright projects (128 passed / 2 skipped); the pay-by-link project
could not run locally because port 3000 is held by a dev server from 2026-09-04, and is covered by
CI's E2E job, which passed at `0b92d152`.

Next: both PRs need an approving review (`mergeStateStatus: BLOCKED`), the five review threads
need resolving by a writer, and the open product bugs listed in the third-pass doc need tickets.

## Status - 2026-09-11 - step 2: behaviour test list and manual verification plan

Written: `docs/tickets/paym/paym-17589-manual-test-plan.md` (committed) and a parts-1-and-2-only
copy at `tmp/handoffs/paym-17589-behaviour-test-list-shareable.md` (local, not committed). The
second file is the artifact Andrew promised the squad after Marcos asked for "a human readable
format of tests, in a list, so we can review what's covered and get help in ensuring all cases are
covered". It has no repo paths, no test ids and no appendix, so it can be pasted straight into Jira
or Confluence.

What was done:

- Fetched `origin` in `repos/payment-sdk-workspaces` and read every spec from a detached worktree
  at PR 492's head, plus the Jest specs added on 492 and 493. Heads are unchanged from the
  third-pass doc: 492 `24bb2e18`, 493 `0259a368`.
- Read every `test(` and `test.skip(` title **and its body**. Several tests assert less than their
  name; those are recorded as gaps rather than counted as coverage.
- Built a behaviour coverage list of **206 automated checks** across three surfaces, grouped by
  user-visible feature rather than by file: Booking Engine 81, Pay by Link 57, MFD card entry 68.
  Every automated test appears exactly once; parametrised families (per environment, per capture
  mode) are one row that says how many runs it covers.
- Recorded the two skipped tests with their real reasons: locking guest contact fields (the
  behaviour the test describes does not exist in the component) and submitting a Stripe card
  through the tokenization component (per-iframe fill logic not stable).
- Wrote the five PR 493 behaviour changes as before/after in plain English, each with the test that
  proves it and the manual check that confirms it.
- Wrote the manual plan: preconditions (merge order, nothing publishes on merge, the two manual
  publish workflows, the BEng lockfile bump, the PBL release workflow, the three LaunchDarkly flags
  to read and never change), staging properties, then six checklist sections A to F including the
  DOM-hook and no-visual-regression checks and the QA selector check in classic mode.
- Carried the eleven known open product bugs forward with current behaviour written down, so Andrew
  records what he sees rather than expecting a pass. The PBL v3 decline bug is first.
- Added the post-release BEng check owed to Marcos and the PAYM-17412-format Jira evidence
  template.

Verified at run time, not taken from earlier steps:

- PR 492: open, head `24bb2e18`, `mergeStateStatus: BLOCKED`, no approving review, 9 checks green
  and the "E2E tests" job genuinely in progress (started 2026-09-11 19:55 UTC, checked five minutes
  later).
- PR 493: open, head `0259a368`, `mergeStateStatus: BLOCKED`, no approving review, 9/9 green.
- BEng's committed dependency on `@cloudbeds/payment-sdk` is `^5.10.1`; the workspace package is at
  5.10.1 and the card component at 3.8.14. The working tree has a local yalc override, which is not
  what ships.
- Both CI workflows re-read: the `E2E tests` job runs all three tier 1 projects on every push or
  pull request; `E2E staging tests` is `workflow_dispatch` only and still does not pass the
  tokenization property or the PBL host (finding 17 of the third pass).

For the next step: nothing in this step changed code. What is still owed is unchanged - an
approving review on both PRs, merge 493 then 492, resolve the five review threads, and tickets for
the open product bugs. The scratch worktree used to read PR 492 was removed.

## Status - 2026-09-11 - step 3: BEng coordination prep

Chain step 3. Read the plan docs in order, re-verified PR state at run time (no code changed, no
posting done):

- PR 493 and PR 492 both still OPEN in `cloudbeds/payment-sdk-workspaces` as of 2026-09-11
  (`gh pr view` re-check, not taken from earlier steps).
- `repos/bookingengine-front` on `main`, 12 commits behind origin, not pulled. Its uncommitted
  `package.json`/`package-lock.json` yalc override was left untouched as instructed; confirmed the
  committed dependency is `@cloudbeds/payment-sdk: ^5.10.1`.
- Used `graft grep "@cloudbeds/payment-sdk" --in repos/bookingengine-front/` to enumerate every SDK
  call site (29 hits, 26 symbols, 25 files) before writing Part A, rather than assuming the three
  named files were the only consumers.
- Read `PaymentProcessor.tsx`, `payment.ts`, `Payment.tsx:270-300`, `styles.module.scss`, and
  `PaymentComponent.tsx`'s `scheduleHeightCheck`/`onRender` wiring directly to verify each BEng-visible
  claim in the third-pass doc (mapping-env fallback wiring, the `isPaymentSubmitData` guard that
  makes `paymentMethod` unobservable for ebanking, the CSS selector scoping, and the loading
  placeholder being inert during `onRender`) rather than repeating them from the doc unchecked.
- Wrote `tmp/handoffs/paym-17589-beng-coordination.md`: Part A (per-change BEng behaviour table with
  file:line evidence), Part B (a 7-item staging checklist scoped to what BEng's environment exercises
  differently - env-specific mapping fallback, DOM/visual check on both flag states, QA selectors,
  a real payment, bank transfer if offered, the stage-ga LaunchDarkly client id, and BEng's own error
  path), Part C (the two Slack drafts), and a "what Andrew does next" list (publish order, bump PR
  owner, who to tag, ticket evidence).
- Drafted both Slack messages via `/ghost-write-slack-af`: one for `#squad_booking_engine` (under 12
  lines, links both PRs, states nothing publishes on merge, asks for a named volunteer, points at the
  shareable test list) and a two-line follow-up for `#squad_payment_proc` to Marcos. Neither posted.
  No DMs drafted, per standing instruction that decisions go in public channels.

What the next step needs: the BEng Slack message has an open slot for a volunteer's name once
someone responds. The staging checklist in Part B assumes the SDK has been published and BEng has
bumped - do not run it before that. Everything else still owed from this doc (approving reviews,
merge order, the five review threads, tickets for the open product bugs) is unchanged.
