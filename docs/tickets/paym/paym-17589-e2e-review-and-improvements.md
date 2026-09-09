# PAYM-17589 E2E PR review: gaps, improvements, and a test plan for the suite

**PR:** https://github.com/cloudbeds/payment-sdk-workspaces/pull/492 (`feat/PAYM-17589-e2e-tests`)
**Jira:** [PAYM-17589](https://cloudbeds.atlassian.net/browse/PAYM-17589)
**Plan doc:** `docs/tickets/paym/paym-17589-psw-e2e-and-unit-test-plan.md`
**Scope:** E2E work only. PR #491 (side-package unit tests) is not reviewed here.
**Written:** 2026-09-08

## 1. Verdict

The PR delivers the package layout, mock server, TokenEx shim, three harnesses, three tier-1
suites, test ids, the CI job, and a tier-2 runner. 138 tests pass hermetically in about 27s and
CI is green. It is a solid base.

It does not yet meet the ticket line "BENG-shaped payment-sdk harness and suite (exact BENG
prop set, **all payment methods**, Stripe card and 3DS, next actions, ...)". Five of eight
payment methods are only asserted as list entries. The tier-2 staging specs were never run and
have bugs that mean they cannot run. Several tests assert less than their names claim. And the
one real BEng production incident from this year (PAYM-17309, wrong LaunchDarkly environment
in the booking engine) has no regression test even though it is hermetic to write.

The rest of this doc lists what I found, what I changed, and how to test the suite itself.

## 2. Ticket deliverables vs the branch

| Ticket deliverable | Branch | Gap |
| --- | --- | --- |
| `packages/e2e-tests` with mock API, TokenEx shim, Stripe test mode, LD stub | Done | None |
| MFD-shaped tokenization harness and suite (folio + imperative, card reader, a11y) | Done, 53 specs | Stripe fill/submit skipped; `canEditGuest` skipped; `lang` test asserts nothing; only one of six `env` values tested |
| BENG-shaped payment-sdk harness and suite: exact BENG prop set | Done | `onSubmit` returning `undefined` (BEng's error path) not covered; submit with no method selected not covered |
| ...all payment methods | Partial | card, ebanking (render only), oxxo (render only) at depth. pay_pal, affirm, prompt_pay, apple_pay, google_pay: list entry only. No wallet fixture at all |
| ...Stripe card and 3DS | Card done | 3DS is unreachable from the classic card flow in the SDK itself (only wallets and the Stripe Payment Element handle `stripe_confirmation_details` / `stripe_sdk`). Documented, correctly not faked |
| ...next actions | Done for done/redirect | `redirect` with POST `postData` (hidden form submit) not covered; `oxxo_voucher` and `paypal_details` not covered |
| ...PAYM-17463 mapping regression | Done | None |
| jsdom onSubmit payload contract test | Done (4 cases) | None |
| pay-by-link suite (routes, gates, V3 flag, polling, conv fee, voucher, mobile, a11y) | Done, 52 specs | V3 flag **off** path (legacy `pay`) not tested; mapping `?hash=` test skipped although it is hermetic to write |
| `TEST_IDS` exports, QA selectors untouched | Done | `psdk-field-error` declared but never rendered; no DOM-contract test for the selectors QA and BEng CSS depend on |
| Separate `e2e` CI job | Done | None |
| Manual staging tier runner | Present | Never executed. Three specs have bugs that guarantee failure (see 3.1). Needs credentials the plan did not name |

## 3. Findings

### 3.1 Tier-2 staging specs cannot run as written

- `tests/stage/sdk-stage.spec.ts` clicks `#book-now`, which does not exist in `beng-harness.tsx`
  (the harness exposes `window.harness.bookNow()`). It filters events on `e.type` while the
  harness records `e.name`. It fills all three Stripe fields through one `frameLocator`, but
  each field is its own iframe. The "3DS challenge" test cannot pass: the classic card flow only
  tokenizes, and the harness `onSubmit` returns `{ type: 'done' }`, so no challenge is ever
  raised. It also mounts the harness with the shared test publishable key against property
  177070, which is an Adyen property.
- `tests/stage/tokenization-stage.spec.ts` uses `e.type` too, uses `iframe[id*="tokenex"]`
  without `.first()` (both the card and CVV frames match), and mounts with the default
  `apiToken: 'e2e-test-token'`, so the staging gateway call returns 401.
- `tests/stage/pbl-stage.spec.ts` fills Adyen fields through `iframe[title*="card"]`. The SDK's
  Adyen card path renders plain inputs (`input[name="cardNumber"]`, `input[name="expiry"]`),
  which is also the selector the QA repo uses. On a Stripe property the fields are Stripe
  iframes. The spec has to branch on which one rendered.
- The runner needs a staging MFD API token for tokenization and a Stripe property's payment
  element key for the SDK harness. Neither is in `.env.example` or the workflow.

### 3.2 Payment methods

The registry has eight methods: card, pay_pal, ebanking, oxxo, affirm, apple_pay, google_pay,
prompt_pay. What each needs, and what is hermetic:

| Method | Submit path | Hermetic? | Branch today | Change |
| --- | --- | --- | --- | --- |
| card (Stripe) | createToken + createPaymentMethod, hash `stripe_token` | Yes | Full | Add amount 0 submit (card on file) |
| card (TokenEx) | payment-tokenization, hash `card_tokenex` | Yes with shim | Not in SDK suite | Add one test with a tokenex settings fixture |
| ebanking | `onSubmit({ paymentMethod: 'ebanking' })` | Yes | Render only | Full submit, guards the BankForm fix |
| prompt_pay | hash `prompt_pay` with name/email/country TH, no Stripe | Yes | List only | Full: prefill from guest, validate, submit, payload |
| oxxo | Stripe createPaymentMethod(oxxo) + hash | Depends on Stripe test account | Render only | Try live; assert `oxxo_voucher` redirect ignores `redirectAction` |
| affirm | Stripe createPaymentMethod(affirm) + hash | Depends on Stripe test account | List only | Try live; else assert onError path |
| pay_pal | PayPal JS SDK `Buttons`, createOrder → hash `paypal` → `paypal_details` → capture | Yes with a PayPal shim | List only | Shim `window.paypal.Buttons`; cover create order, approve, cancel (`onCancel`), wrong next action, `nonce` on the script tag |
| apple_pay / google_pay | Stripe Express Checkout Element | Renders, no wallet in headless | Not in any fixture | Wallet fixture; assert list entry, amount gating, and the "not available" copy |
| Stripe Payment Element | createConfirmationToken → hash `stripe_confirmation_token` → `stripe_sdk` | Yes for card | Render only | Try a full submit through the SPE accordion |

### 3.3 BEng-specific behaviour the harness should pin

From `bookingengine-front/src/view-layer/components/Payment/{PaymentComponent,PaymentProcessor}.tsx`
and `pages/Property/Payment/Payment.tsx`:

1. **LaunchDarkly environment follows the `env` prop** (PAYM-17309, PR #482). BEng at
   `hotels.cloudbeds.com` used to get the dev-ga LD client id, so the Stripe Payment Element
   never showed in production. The evalx URL carries the client id, so this is a one-line
   hermetic assertion per env: prod → `63619e1f0672c00c060fe7bc`, stage →
   `63619e1610a3d90b9775aecb`, dev and local → `63619de61f265e0d5a4baacd`. The LD context key
   must be `property:<id>`. This is the exact bug that override-based testing missed.
2. BEng stores the `onRender` handles in a ref and calls `validate(method)` then
   `submit(method)` with the method the guest selected. If nothing is selected, `submit()`
   must resolve `false` and highlight the legend. Not tested.
3. BEng's `onSubmit` returns `undefined` when `/prepare` fails. The SDK must not crash and must
   not call `onSuccess`. Not tested.
4. `redirectAction: { type: 'do_nothing' }` and BEng handling `redirect` itself is covered.
   The SDK still owns `paypal_details`, `oxxo_voucher`, and `done`, and calls
   `nextAction.onSuccess()` itself (BENG-3774). Only `done` is covered.
5. `amount` can be `0` with card collection still required (pay-later smart policy). The
   branch checks card stays visible at 0; it does not submit at 0.
6. `labels` is locale-keyed at runtime (`labels[shortLocale]`) although the TS type is flat.
   BEng sends `{ [localizationKey]: {...} }`. Not tested. Known mismatch: BEng maps `cn`,
   `ua`, `vn` to `zh`, `uk`, `vi` but the SDK looks up the raw prefix, so those overrides are
   dropped. Worth a follow-up ticket, not an E2E assertion of the bug.
7. `guest` without `address1` has `billingDetails` removed, so no "same as address" checkbox.
   The positive case is covered; the negative is not.
8. BEng injects `https://js.stripe.com/v3` itself before the SDK mounts. The SDK's `loadStripe`
   must cope with a pre-existing script tag.
9. DOM contract BEng CSS and QA depend on: `#card-number`, `#card-expiry`, `#card-cvc` each
   wrapping one Stripe iframe; `.TabsContainer` / `.TabContainer` on the accordion; `psdk-*`
   ids. Not pinned by a test.
10. Zero-height recovery bumps the `key`. The remount test counts settings calls but does not
    prove the new handles work.
11. `redirect` with `method: 'POST'` and `postData` builds and submits a hidden form under
    `navigate`. Not tested.

### 3.4 Tests that assert less than their name

- `tokenization/load-config.spec.ts` "lang switches labels" only checks the root is visible.
- `tokenization/load-config.spec.ts` "env selects ApiHosts correctly" tests one of six envs.
- `payment-sdk/boot-settings.spec.ts` "enableStripePaymentElement + the LD flag renders ...;
  false renders the classic card form" only tests the false path.
- `pay-by-link/errors.spec.ts` "mapping URL uses ?hash= parameter for PBL" asserts that zero
  mapping requests were made.
- `pay-by-link/load.spec.ts` skips the real mapping test although the same hermetic technique
  (`page.route` the stage mapping host) is already used in `boot-settings.spec.ts`.
- `pay-by-link/flags.spec.ts` "frontError requests never escape" cannot tell routed from
  unrouted requests and says so in a comment.

### 3.5 Code quality

- The same 8-line `page.route(...)` block that injects `x-e2e-scenario` is copied into eleven
  payment-sdk tests. The `mockApi.setScenario` fixture already does this and is used by the
  tokenization suite.
- `packages/e2e-tests` has no `lint` script and 55 eslint errors under the root config
  (`no-underscore-dangle` on `__E2E__`/`__dev__`, undeclared devDependencies, import order,
  unused imports). It is the only package outside the turbo lint pipeline.
- `harness/payment-sdk/index.html` is a dead web-component harness with a `book-now-btn` that
  the broken stage spec seems to have been written against. It is never served.
- `pay-by-link/smoke.spec.ts` re-implements `routePblToMock` with `console.log` noise.
- `psdk-field-error` is exported from `TEST_IDS` but never rendered.

### 3.6 Product observations (no product change in this PR)

- The classic card flow cannot handle `stripe_confirmation_details`; it resolves silently.
  Only `GooglePayForm` (wallets) and the Stripe Payment Element handle 3DS. If the backend ever
  returns that action for a plain card, the payment is left unconfirmed. Worth a ticket.
- `AllowCobadgedCards` is declared but never evaluated; `preferredNetwork` applies always.
- `isHostFormValid`, `slot`, and `onLoadStart`/`onLoadEnd` on BEng's side are dead props.
- `OxxoForm` navigates the current tab on `oxxo_voucher` regardless of `redirectAction`.

## 4. Changes made on the branch

Grouped by commit. Each group has its own `feat(e2e)` / `fix(e2e)` / `chore(e2e)` commit.

1. **Merge main.** `origin/main` moved 12 commits (isCfar forwarding, PBL branding removal).
   Merged cleanly, full suite re-run green.
2. **`e2e-create-pbl.sh`** (Unblocked finding): replaced BSD-only `sed -i ''` with a temp-file
   rewrite, accept a full PBL link, and add `--create` which runs `./cb create-pbl` and stores
   the hash from its JSON, as the plan intended.
3. **Fixtures and mock server:** `settings.wallets.json` (card + apple_pay + google_pay),
   `settings.paypal.json` (card + pay_pal with a PayPal processor), `settings.tokenex.json`
   (card via tokenex processor). A PayPal JS shim (`server/paypal-shim.js`) served by
   `routeThirdParties` for `www.paypal.com/sdk/js`, implementing `paypal.Buttons` with
   `isEligible`, `render`, `close`, `updateProps`, and shim buttons that drive
   `createOrder` → `onApprove` and `onCancel`. A `thirdPartyHits` fixture that records every
   URL the third-party routes intercepted.
4. **payment-sdk harness:** `nextAction` may be `paypal_details`, `oxxo_voucher`, or the
   sentinel `{ type: 'undefined' }` (returns `undefined` like BEng's error path); `onSuccess`
   is attached to `done` and `paypal_details`; `preloadStripeJs` knob injects Stripe.js before
   mount like BEng does.
5. **payment-sdk specs:**
   - `methods.spec.ts`: every method at depth (see 3.2), wallets not available copy, submit
     with no method selected, `mockApi.setScenario` instead of the copied route block.
   - `paypal.spec.ts`: create order, approve, cancel, wrong next action, `nonce`.
   - `next-action.spec.ts`: POST redirect with `postData`, `oxxo_voucher`, `onSubmit`
     returning `undefined`.
   - `launchdarkly-env.spec.ts`: client id per env and context key (PAYM-17309 regression).
   - `boot-settings.spec.ts`: rename the misnamed test; DOM contract test for QA selectors;
     Stripe.js pre-injected by the host.
   - `guest-billing-l10n-theme.spec.ts`: locale-keyed `labels`; guest without `address1`;
     remount handles still submit; amount 0 card-on-file submit.
6. **tokenization specs:** `lang` asserts the Spanish label; all six `env` values table-driven
   against `ApiHosts`.
7. **pay-by-link specs:** un-skip the mapping `?hash=` test; V3 flag off uses legacy `pay`;
   `frontError` interception asserted through `thirdPartyHits`; smoke spec uses the page
   object.
8. **Stage specs:** fixed as in 3.1, branch Stripe vs Adyen in PBL, require
   `E2E_STAGE_API_TOKEN` and `E2E_STAGE_SDK_API_KEY` (skip with a reason when absent).
   Workflow and `.env.example` updated.
9. **Lint:** `lint` / `lint:check` scripts for the package, eslint overrides for the harness
   globals, undeclared devDependencies added, all errors fixed, package added to the turbo
   lint tasks. Dead `harness/payment-sdk/index.html` removed.
10. **Docs:** README per-method coverage table, LD env test, PayPal shim surface, stage
    prerequisites. Plan doc status section appended.
11. **Review follow-ups (2026-09-09, after the cb:review pass on 907c40f9):**
    - `consoleGuard` base allowlist no longer contains React's error-boundary prefix, bare
      `404`, or `SecurityError`. A `consoleErrorAllowlist` option (`test.use(...)`, same shape
      as `primeStorageEnabled`) lets a spec that crashes a component on purpose opt in. No
      current spec needs it; the suite passes with `--repeat-each=2` on the narrowed list.
    - `card-reader.spec.ts` "focuses secure input after 700ms": the after-delay check is an
      `expect.poll` (3 s) instead of a hard assertion after fixed sleeps.
    - `E2E_STRIPE_PK` removed from both workflows and `.env.example`; nothing read it. The
      README says where the fixed Stripe test key lives (harness constant + settings fixtures).
    - `PaymentSdkHarness.stripeCardNumberInput` replaces `expect('#card-number iframe')
      .toHaveCount(1)` in `boot-settings.spec.ts` and `sdk-stage.spec.ts`. Stripe sometimes
      mounts a second "Autofill with Link" iframe in that container; the count assertion
      failed once in a full local run.
    - `useGateway`: the `onAuthExpired` ref is written from `useLayoutEffect`, not a passive
      effect, so a 401 rejection that settles before passive effects flush still calls the
      latest callback (Greptile P1 on the earlier ref fix).

Anything from section 3 not in this list is recorded in section 6 with the reason.

## 5. Test plan for the test suite

How to know the suite itself is trustworthy, not only green.

### 5.1 Tier 1 (hermetic), every PR

1. `npm run test:e2e` from the repo root: all projects green, no skipped test without a
   documented reason in the spec.
2. `npx playwright test --repeat-each=3` inside `packages/e2e-tests`: zero flakes. Any test
   that needs `retries` to pass is a bug in the test.
3. `npx playwright test --project=payment-sdk --workers=1` and `--workers=4`: same result.
   Parallel workers share one mock server, so any server-side state would show here.
4. Mutation checks, one at a time, each must turn at least one test red:
   - `useMappingService.ts`: make the stage fallback point at production again.
   - `config/index.ts`: return the `local` LD key for `prod`.
   - `BankForm.tsx`: drop the `return` in `submit()`.
   - `CreditCardForm.tsx`: remove one of the three `submitPromiseResolve` calls.
   - `PaymentElement.tsx`: stop passing `paymentMethodFilters` to the settings query.
   - `nextActionHandler.ts`: ignore `do_nothing`.
   - `PayPalForm.tsx`: stop calling `onCancel`.
5. `npm run lint:check` and `npm run knip` clean with the e2e package included.
6. CI `e2e` job green on the PR, report artifact uploaded only on failure.

### 5.2 Tier 2 (staging), before calling the ticket done

Per the testing commitments recorded for BEng and payment-sdk work: evidence goes in the Jira
ticket with screenshots, real LaunchDarkly state, no local overrides, and "run" and "verified"
reported separately.

1. Log into staging in Chrome. `./cb create-pbl --property-id 177070 --reservation-room-id
   <id> --amount 25 --email e2e@example.com`, or
   `packages/e2e-tests/scripts/e2e-create-pbl.sh --create ...`.
2. Set `E2E_STAGE_API_TOKEN` (MFD API token for the tokenization gateway call) and
   `E2E_STAGE_SDK_API_KEY` (payment element key of a Stripe staging property, with
   `E2E_STAGE_PROPERTY_ID` set to that property).
3. `E2E_TARGET=stage npm run test:e2e:stage` from the repo root. Expected: PBL load, card
   success, declined; SDK boot, card success; tokenization load, validate, tokenize.
4. Attach the Playwright HTML report and one screenshot per passing stage test to the ticket.
5. Anything red that points at product code is a product bug: record it, do not patch the
   test around it.

### 5.3 BEng real-path check (manual, after the SDK is released to BEng)

Not part of this PR, but the E2E LD test only proves the SDK asks LaunchDarkly for the right
environment. On a staging BEng property with the Stripe Payment Element flag on in stage-ga:
open the payment step, confirm the evalx call in the network tab uses the stage-ga client id,
and confirm the Payment Element renders. Screenshot both into the ticket.

## 6. Left out, and why

- **Stripe fill and submit in the tokenization suite** stays skipped. The Stripe load path is
  covered there, and the same Stripe Elements fill and submit runs in the payment-sdk card and
  pay-by-link card-success suites. Duplicating it against the tokenization harness adds
  network time for no new assertion.
- **`canEditGuest` read-only contact fields** stays skipped. The tokenization source never
  applies `isReadOnly` from that prop today; the skip documents the plan bullet as intended
  behaviour rather than asserting a bug.
- **`psdk-field-error` test id** is still exported and not rendered. Each control renders its
  own `FormErrorMessage`; the wrapper ids already give specs a stable anchor. Removing the
  export would be an API change on a published package, so it is left for a follow-up.
- **3DS through the classic card flow** is not testable because the SDK does not implement it
  (section 3.6). The suite pins what does exist: POST redirect handling, `do_nothing`, and the
  Payment Element gate.
- **`labels` for `cn` / `ua` / `vn`** is not asserted. The SDK drops BEng's `zh` / `uk` / `vi`
  keyed overrides for those languages; a test would only pin a mismatch that should be fixed
  on one side. Ticket suggested in 3.3.
- **`amount = 0` with the Payment Element forced on** asserts no mount and no page error. The
  `mode: 'setup'` Stripe option itself is internal to the provider factory and not observable
  from the DOM.
- **Mapping failure on Pay By Link**: the fallback host depends on the build's hostname-based
  env detection (`localhost` resolves to `local`), so the test asserts the page still loads and
  API calls continue, not the exact fallback host.
- **Tier 2 execution**: still not run in this pass. The specs are now runnable, but need a
  staging session, a PBL hash, a Stripe property's payment element key, and an MFD API token.
  Section 5.2 lists the steps and the evidence to attach to the ticket.

## 7. Incident context these tests trace back to

Gathered from Slack, Jira, and the PR history (see the plan doc for links):

| Incident | Date | Test now |
| --- | --- | --- |
| PAYM-16388: `IntegrationError: amount must be greater than 0` when SPE mounted at amount 0 for pay-later properties on BEng | Apr 2026 | `boot-settings` "amount 0 never mounts the Stripe Payment Element" |
| PAYM-16506 / #470: BEng's object-style Chakra `Form.baseStyle` crashed `generateStripeTheme` | Jul 2026 | `boot-settings` "BEng's object-style Chakra Form theme" |
| PAYM-17309 / #482: SPE never rendered in production BEng because the LD client id came from the hostname (dev-ga) | Aug 2026 | `launchdarkly-env` (client id per env, context key, nothing leaves the browser) |
| PAYM-17463 / #484: stage mapping outage sent a staging Bearer token to production hosts | Aug 2026 | `boot-settings` mapping fallback tests (existing), `launchdarkly-env` and `methods` hermetic guards |
| BENG-4351: flag flips with no visible change went unnoticed | Aug 2026 | `boot-settings` "flipping the flag changes the DOM both ways" |
| PAYM-17557 (open): SPE methods ignore the "Do nothing" processing rule | Sep 2026 | Backend fix; `paymentMethodFilters` and gate tests cover the SDK side only |
