# payment-sdk-workspaces: E2E tests for every UI package, unit tests for the side packages

**Repo:** `repos/payment-sdk-workspaces` (base branch `main`)
**Jira:** [PAYM-17589](https://cloudbeds.atlassian.net/browse/PAYM-17589) (Story under epic [PAYM-17456](https://cloudbeds.atlassian.net/browse/PAYM-17456), React Native Payments SDK Port)
**Chain:** `docs/prompts/psw-e2e-test-plan-2026-09-04-prompt.md`
**Written:** 2026-09-04

## 1. Goal

Add real browser E2E coverage for the three UI packages in the monorepo, each tested the way its real consumer uses it:

| Package                           | Real consumer                                                    | How the consumer mounts it                                                                                 | E2E surface we build                          |
| --------------------------------- | ---------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- | --------------------------------------------- |
| `@cloudbeds/payment-tokenization` | MFD (`mfd-common`, then `mfd-folio`, `mfd-core`, `mfd-payments`) | React `CardTokenForm`, and the imperative `mount(elementId, config)` / `validate()` / `submit()` singleton | Standalone "MFD-shaped" harness page          |
| `@cloudbeds/payment-sdk`          | Booking Engine (`bookingengine-front`), also `gx-whistle-guest`  | React `<PaymentElement>` with ~25 props, driven through `onRender({ submit, validate })` handles           | Standalone "BENG-shaped" harness page         |
| `pay-by-link`                     | Guests, via emailed links                                        | Full app, hash-routed `#/payment/:hash` pages                                                              | The app itself, served by rsbuild, API mocked |

Pay-by-link is the easiest thing to test, and the temptation is to treat it as the E2E for the whole SDK. That is not enough. PBL mounts `PaymentElement` with PBL's props and PBL's error handling. BENG passes a different prop set (`capture`, `paymentMethodFilters`, `redirectAction: do_nothing`, `slots`, `nonce`, its own theme and labels). MFD never touches `PaymentElement` at all. It imports `payment-tokenization` directly. Each of the three surfaces gets its own suite.

Also add unit tests for the three side packages that have almost none: `frontend-logger`, `card-reader`, `feature-flag-manager-payments`.

## 2. What exists today

Counts are files, not cases. Taken 2026-09-04 on `main`.

| Package                       | Unit test files                                                                        | E2E                                                                                                                        | Test ids in src                                                                                                     | Local harness                                                                                                        |
| ----------------------------- | -------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| payment-sdk                   | 23 (none for `PaymentElement.tsx`, the registry, next-action handler, or the queries)  | none                                                                                                                       | 8 (`stripe-payment-element`, `expand-card`, `collapse-card`, `processor-provider`, `component-error`, ...)          | none. `./psw start` runs PBL, not the SDK alone                                                                      |
| payment-tokenization          | 65 (the default `test` script runs only the 16 `[CRITICAL]` cases; `test:ci` runs all) | none                                                                                                                       | ~3 real ones (`cardbrand-icon`, `card-number-required`, `tokenex-id`); the rest are inside test files               | `npm run demo` (webpack dev server, port 8090, proxies to staging, needs a PBL hash + API token)                     |
| pay-by-link                   | 12 active, 14 disabled by rename (`._tsx`, `.js_`); no `test:ci` script                | none                                                                                                                       | ~45, good coverage (`payment-*-message`, `footer-submit-buttom`, `tos-checkbox`, `convFee*`, `declined-retry`, ...) | `./psw start` (rsbuild, port 3000, https). Static fixtures in `public/paylink-{load,pay,status,gateway,labels}.json` |
| payment-element-webcomponent  | 2                                                                                      | **yes**: Playwright, `tests/integration/`, `test-server.js` mock API on port 3005, `test-page.html` loads the built bundle | n/a                                                                                                                 | the Playwright webServer                                                                                             |
| frontend-logger               | 2 (`createPackageLogger`, `isDebugMode`)                                               | n/a                                                                                                                        | n/a                                                                                                                 | n/a                                                                                                                  |
| card-reader                   | 2 (`detectSegment` state table, `CardReader` paste path)                               | n/a                                                                                                                        | n/a                                                                                                                 | n/a                                                                                                                  |
| feature-flag-manager-payments | 3 (`createFeatureFlagManager`, `defaultLocalValues`, `overrideFeatureFlag`)            | n/a                                                                                                                        | n/a                                                                                                                 | n/a                                                                                                                  |

CI (`.github/workflows/on-push-or-pull-request-to-main.yml`): one `tests` job runs `npm run test` (turbo, all packages) after `npx playwright install --with-deps chromium`. That Playwright install only exists for the web component package. There is a known OOM problem when the test job is duplicated (see `docs/tickets/paym/paym-17518-ci-matrix-cleanup.md`), so E2E must be its own job.

## 3. Existing tooling checked

| Tool                                                                                                               | Fits?                               | Why                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| ------------------------------------------------------------------------------------------------------------------ | ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `packages/payment-element-webcomponent/tests/integration` (Playwright + `test-server.js`)                          | **Yes, as the pattern**             | Already proves a built bundle + mock API + Playwright works in this repo and in CI. Its mock payloads for `/mapping/v1.0/mfd/property`, `/payment/PaymentElement/v2/settings`, `/payments/payment-methods/v1.0/hash` are the seed for the shared mock server.                                                                                                                                                                                                                                                       |
| `repos/ui-tests-mfd-base` (QA team Playwright, runs against devboxes/staging with `@cloudbeds/cloudbeds-qa-sdk`)   | Reference only                      | Covers BENG payments end to end (3DS Stripe/Adyen, authorize, capture, void) and MFD card entry, but it needs a devbox, the QA SDK, and QA-owned credentials. It cannot run on a PR in this repo. Its page objects (`src/pages/_components/paymentSdk/{stripe,adyen}.ts`) tell us which selectors QA already depends on: `#card-number`, `#card-expiry`, `#card-cvc` with Stripe `[data-elements-stable-field-name=...]`, and `getByTestId('payment-page') input[name="cardNumber"]` for Adyen. Do not break these. |
| `repos/booking-engine-e2e-tests` (`@cloudbeds/booking-engine-e2e-tests`)                                           | Reference only                      | Playwright helpers for the hosted BENG. Same selectors as above in `src/payment-handlers/CBPayStripe.ts`. Shows the Chromium flags needed for cross-origin iframes: `--disable-web-security --disable-features=IsolateOrigins,site-per-process`.                                                                                                                                                                                                                                                                    |
| BENG Cucumber integration suite (`bookingengine-front/tests/integration/support/stubs/payment-element-double.tsx`) | No                                  | Replaces the SDK with a double. Tells us BENG has no real-SDK coverage today, which is the gap this plan closes from the SDK side.                                                                                                                                                                                                                                                                                                                                                                                  |
| `gx-whistle-guest/tests/helpers/paymentSdk.tsx` + `tests/integration/payment-sdk/payload-contract.spec.ts`         | Pattern for the contract layer      | Mounts the real published SDK in jsdom, intercepts at the XMLHttpRequest layer (the SDK bundles its own axios). Good template for an `onSubmit` payload contract test that does not need a browser.                                                                                                                                                                                                                                                                                                                 |
| `./cb create-pbl`, `docs/reference/staging-test-tools.md`                                                          | Yes, for tier 2                     | Creates real PBL links on staging properties 177070, 176970, 193314, 3325886182199318.                                                                                                                                                                                                                                                                                                                                                                                                                              |
| `/pinchtab`                                                                                                        | Yes, for tier 2 session checks only | Chain steps run unattended. Playwright is the test runner. PinchTab only checks that a staging session exists before a tier 2 run.                                                                                                                                                                                                                                                                                                                                                                                  |
| MSW                                                                                                                | Not used anywhere in the repo       | Prefer Playwright `page.route()` plus the small node mock server. No new dependency.                                                                                                                                                                                                                                                                                                                                                                                                                                |

## 4. Strategy

Two tiers. Tier 1 is the deliverable. Tier 2 is a runner plus docs, run once if a staging session is available.

**Tier 1: hermetic, runs on every PR.** Playwright drives locally served harness pages. Cloudbeds APIs are mocked by a node mock server (extracted from the web component's `test-server.js`) and by `page.route()` for per-test overrides. Third-party iframes:

- **Stripe**: use real Stripe test mode. The publishable test key already lives in `packages/pay-by-link/.env.example` and `test-server.js`. Read it from `E2E_STRIPE_PK`, default to that value. Fill Stripe fields through `iframe` + `[data-elements-stable-field-name]` exactly as QA does. Stripe test card numbers: 4242 4242 4242 4242 (success), 4000 0000 0000 0002 (decline), 4000 0025 0000 3155 (3DS required).
- **TokenEx**: the real iframe needs a server-generated HMAC and a whitelisted origin, so it cannot run hermetically. Serve a **TokenEx shim** from the mock server at the same path as `TokenexScriptUrl.test` (`/Iframe/iframe-v3.82.min.js`, redirected with `page.route()`). The shim implements the subset of `TokenEx.Iframe` the package uses: constructor, `load()`, `on('load'|'validate'|'tokenize'|'cardTypeChange'|'focus'|'blur'|'error')`, `validate()`, `tokenize()`, `remove()`, `setPAN()`, and fires the same event payload shapes (`{ isValid, isCvvValid, validator }`, `{ token, firstSix, lastFour, cardType }`). It renders a plain `<input>` inside the container so tests can type into it. One real-TokenEx test lives in tier 2.
- **LaunchDarkly**: `FeatureFlagProvider` renders an empty fragment until the LD client reports ready, and PBL wraps its whole payment page in one. Blocking LD would blank the page. Instead, fulfil `app.launchdarkly.com/sdk/evalx/**` with `{}` and `events.launchdarkly.com/**` with `202` via `page.route()` so the client initialises instantly with bootstrap defaults. Use `window.__dev__.overrideFeatureFlag` for flag-dependent paths.
- **Fonts**: fulfil `fonts.googleapis.com` requests with an empty stylesheet.
- **PBL front-error reporter**: `src/utils/initialize-error-reporting.ts` posts to a hardcoded production URL (`https://us2.cloudbeds.com/payment/PayByLink/v3/frontError`). Every PBL test must route that host to the mock server. Never let a test run hit it.
- **PayPal / Apple Pay / Google Pay**: assert the button or method entry renders (or is hidden when unsupported). Do not drive the wallet sheets.

**Tier 2: staging, manual or nightly.** Same specs where possible, pointed at staging via config (`E2E_TARGET=stage`). Uses `./cb create-pbl` for PBL hashes, property 177070 (Adyen) and a Stripe property for the SDK harness, real TokenEx test iframe for tokenization. Needs a staging Chrome session (`staging=177070` preflight) and the `Allow CORS` situation handled by `--disable-web-security`. Not a merge gate.

## 5. New package: `packages/e2e-tests`

Private workspace package, never published. Name `@cloudbeds/psw-e2e-tests`.

```
packages/e2e-tests/
  package.json              # private, scripts: test:e2e, test:e2e:ui, test:e2e:stage, report
  playwright.config.ts      # projects: tokenization, payment-sdk, pay-by-link; webServer entries
  tsconfig.json
  README.md
  .env.example              # E2E_STRIPE_PK, E2E_TARGET, E2E_STAGE_PROPERTY_ID, E2E_PBL_HASH
  server/
    mock-api.js             # node http server, see endpoint list below
    fixtures/
      mapping.json                  # island_mfd_base_url and island_api_base_url point at the mock server
      settings.stripe.json          # processors[stripe], methods card/oxxo/apple_pay/google_pay
      settings.multi.json           # card + ebanking + pay_pal + oxxo + affirm + prompt_pay
      settings.error.json           # success:false variant
      gateway.tokenex.json          # /payments-configuration/v1.0/property for payment-tokenization
      gateway.stripe.json
      tokenex-auth-key.json         # /payments-configuration/v1.0/tokenex/authentication_key
      hash.json                     # { status: true, hash: 'cbpm1_...' }
      pbl/                          # copied from packages/pay-by-link/public/paylink-*.json, plus status variants
        load.{pending,paid,expired,cancelled,processing,convfee}.json
        pay.{success,pending-3ds,pending-oxxo,declined,redirect}.json
        status.{successful,declined,pending}.json
        labels.json  terms.json  gateway.json
    tokenex-shim.js
  harness/
    tokenization/
      index.html            # loads React UMD + built payment-tokenization dist
      react-harness.tsx     # folio-shaped <CardTokenForm> mount (built by a tiny rsbuild config)
      legacy-mount.html     # mfd-core-shaped mount(elementId, config) + external Validate/Submit buttons
    payment-sdk/
      index.html
      beng-harness.tsx      # BENG-shaped <PaymentElement> mount, external "Book now" button
    rsbuild.config.ts       # builds the two React harnesses into harness/dist
  src/
    fixtures.ts             # Playwright fixtures: mockApi, consoleGuard, harness helpers
    selectors.ts            # imports TEST_IDS from the packages, Stripe/TokenEx frame helpers
    cards.ts                # test card numbers, swipe strings for card-reader
    pages/                  # page objects: TokenizationHarness, PaymentSdkHarness, PayByLinkApp
  tests/
    tokenization/*.spec.ts
    payment-sdk/*.spec.ts
    pay-by-link/*.spec.ts
    stage/*.spec.ts         # tier 2 only, tagged @stage
```

Mock server endpoints (all the Cloudbeds calls the three packages make):

| Endpoint                                                                                                               | Used by                                                                                             |
| ---------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| `GET /mapping/v1.0/mfd/property?id=` and `?hash=`                                                                      | payment-sdk (`?id=`), pay-by-link (`?hash=`)                                                        |
| `POST /payment/PaymentElement/v2/settings`                                                                             | payment-sdk; body `{property_id, origin, payment_method_filters}`, `Authorization: Bearer <apiKey>` |
| `POST /payments/payment-methods/v1.0/hash`                                                                             | payment-sdk; header `X-Property-Id`                                                                 |
| `POST /payment/PaymentElement/v2/error`                                                                                | payment-sdk error reporting                                                                         |
| `GET /payments-configuration/v1.0/property?propertyId=`                                                                | payment-tokenization gateway config (404 means "no gateway")                                        |
| `GET /payments-configuration/v1.0/tokenex/authentication_key`                                                          | payment-tokenization                                                                                |
| `/payment/PayByLink/{labels,terms,loadGuestPage,getBillingDetails,pay,v2/pay,v3/pay,checkPaymentStatus,v3/frontError}` | pay-by-link                                                                                         |
| `GET /Iframe/iframe-v3.82.min.js`                                                                                      | TokenEx shim (reached by routing `test-htp.tokenex.com` here)                                       |

The server keys responses on a scenario header or query (`x-e2e-scenario`) so a test can pick `settings.multi` or `load.expired` without restarting. Per-test one-offs use `page.route()`.

localStorage priming (must run before any bundle loads, via `page.addInitScript`): `__paym_sdk_api_url` and `__paym_sdk_base_url` (payment-sdk mapping short-circuit, payment-tokenization `ApiHosts`, read at module load), `__api_domain` (pay-by-link `fetchBaseUrl`, the code comment names it as the e2e hook), `__debug_mode` when a test asserts on logging. The web component's `test-page.html` already does this and marks it "CRITICAL TIMING".

Wiring:

- `turbo.json`: `@cloudbeds/psw-e2e-tests#test:e2e` depends on `@cloudbeds/payment-tokenization#build`, `@cloudbeds/payment-sdk#build`, `pay-by-link#build`. No plain `test` script in this package so `npm run test` stays unit-only.
- Root `package.json`: `test:e2e`, `test:e2e:ui`, `test:e2e:stage`. `./psw`: `e2e`, `e2eui`, `e2estage` aliases and a row in the usage table.
- Playwright `webServer`: mock API on 3105, harness static server on 3106, PBL via `rsbuild preview` on 3000 (https, self-signed, so `ignoreHTTPSErrors: true`). Ports 3001, 3003, 3005 belong to the web component package; 8090 to the tokenization demo. `reuseExistingServer: !CI`. The web component config has a `baseURL` on 3001 while its server listens on 3005. Fix that wart while touching the shared Playwright version.
- Reporters: `html` (never open), `list`, `github` in CI. Trace `on-first-retry`, screenshots on failure, video off.
- Chromium only in tier 1. Add WebKit for the Apple Pay button visibility test only if it runs in CI time budget.
- Console guard fixture: fail a test on `pageerror` or on `console.error` not on an allowlist (Stripe test-mode warnings are allowed).

## 6. Test id conventions

Both libraries need stable hooks. Add a `src/testIds.ts` to `payment-sdk` and `payment-tokenization`, export it from each package index as `TEST_IDS`, and use it in the components. Prefixes: `psdk-` and `ptok-`. PBL keeps its existing ids. Do not remove or rename any existing id or element id that QA depends on (`#card-number`, `#card-expiry`, `#card-cvc`, `payment-page`).

Minimum set:

- payment-sdk: `psdk-root`, `psdk-loading`, `psdk-error`, `psdk-method-list`, `psdk-method-<method>` (card, pay_pal, ebanking, oxxo, affirm, apple_pay, google_pay, prompt_pay), `psdk-card-form`, `psdk-card-slot-top`, `psdk-card-slot-bottom`, `psdk-field-error`, `psdk-billing-<field>`.
- payment-tokenization: `ptok-root`, `ptok-card-number`, `ptok-expiry`, `ptok-cvv`, `ptok-cardholder-name`, `ptok-billing-<field>`, `ptok-contact-<field>`, `ptok-brand-icon`, `ptok-field-error-<field>`, `ptok-card-reader-active`.

## 7. Coverage: payment-tokenization standalone (MFD-shaped)

Harness mirrors both MFD call shapes with the same config MFD passes:

- Folio shape (`mfd-folio/src/features/PaymentMethodForm/components/PayWithCreditCard/forms/CardTokenForm.tsx`): `validateOnBlur={false} env apiToken lang mode canEditGuest defaultValues onSubmit onError fields theme propertyId gateway cardBrands labels`.
- Legacy shape (`mfd-core/src/components/CreditCards/CardForm.vue` and `bet.reservation_steps.js`): `mount('paymentsdk-tokenization-component', { theme: LegacySDKTheme, env, mode, apiToken, lang, propertyId, gateway, labels, cardBrands, onChange, onError, onSubmit, onValidate, onTokenize, onLoadEnd })`, then external buttons call `validate()` and `submit()` exactly like the drawer footers do (`const { valid } = await ctc.validate(); if (valid) await ctc.submit()`).

Spec groups (each bullet is at least one test):

Key internals the tests lean on: `hooks/useGateway.ts` fetches `/payments-configuration/v1.0/property`, `hooks/useTokenex.ts` loads the TokenEx script and fetches the auth key (falls back to `/payment/PaymentElement/v2/settings`), `components/GatewayContainer.tsx` picks TokenEx or Stripe or `FailedToLoad`, `components/ui/controls/TokenexIFrameControl.tsx` does `new window.TokenEx.Iframe(id, config)` and uses `validate()`, `focus()`, `setPAN()`. `CardTokenForm.tsx` dispatches window `CustomEvent`s `on-load-start`, `on-load-end`, `on-change`, `on-submit`, `on-validate`, `on-tokenize`, `on-error`, `on-hello`. Assert on those events as well as on callbacks.

**Load and configuration**

- Mounts with tokenex gateway config: form renders, `onLoadEnd` fires and the `on-load-end` window event is dispatched, TokenEx script requested from the `test` URL when `mode: 'test'` and from `live` when `mode: 'live'`.
- Mounts with stripe gateway config: Stripe Elements iframes appear.
- `env` selects `ApiHosts` correctly: `local`, `dev`, `stage`, `prod`, `prod-us1`, `prod-us2` each hit the expected host (assert on intercepted request URLs). `__paym_sdk_api_url` / `__paym_sdk_base_url` localStorage overrides win.
- Gateway config 404 (empty) or unknown processor: renders `FailedToLoad`, `onError` called, nothing else thrown.
- TokenEx auth key call fails: fallback settings call is made; both fail: `FailedToLoad`.
- `onAuthExpired` fires on a 401 from the gateway config call.
- `lang` switches labels; custom `labels` override defaults; missing label key falls back to English.
- `theme` (legacy vs modern MFD themes from the demo) changes computed styles on the card number wrapper.
- `__debug_mode` prints the version banner, otherwise silent.

**Fields and validation**

- Required fields configured through `fields` show `requiredField` errors on `validate()` when empty and clear on input.
- `cardBrands` restricts accepted brands: an out-of-list brand shows `unsupportedCardType`, an in-list brand shows the brand icon.
- Expiry: past date, invalid month, `MM / YY` formatting.
- CVV optional vs required (`requireCvv` behaviour from the gateway config).
- Billing fields set: country select drives state/zip requirements; document type/number pair.
- `defaultValues` prefill; `canEditGuest={false}` makes contact fields read-only.
- `validateOnBlur` true vs false.

**Imperative API and events**

- `validate()` resolves `{ valid: true }` when all fields are good, `{ valid: false, errors }` otherwise, and `onValidate` receives the same.
- `submit()` triggers TokenEx `tokenize` (shim) and `onTokenize` receives `{ cardNumber: { token, token_card: { firstSix, lastFour, cardType } }, cardholderName, expiry, ... }` in the shape `CardForm.vue` reads (`e.cardNumber.token`, `e.cardNumber.token_card`).
- `submit()` before `validate()` on an invalid form does not tokenize.
- `mount()` twice on the same element does not double-render; `isMounted()` reflects state.
- `onChange` fires per field edit with the field key.
- `onError` fires on TokenEx `error` event and on gateway config fetch failure.
- Stripe path: `submit()` calls `createPaymentMethod`/token path and `onSubmit`/`onTokenize` receives a `pm_`/`tok_` id from Stripe test mode.

**Card reader (magnetic swipe)**

- Type a full ISO 7813 track 1 string with `page.keyboard.type` (fixtures for the Visa `OTOOLE/JOAN`, Mastercard `SMITH/JOE`, and multi-word name cases already in `detectSegment.spec.ts`). Assert `CardReaderWrapper` fills cardholder name and expiry only when empty, always sets the card number through `setPAN` on the shim, focuses the secure input after its 700 ms delay, and the page did not scroll.
- Garbage or partial swipe leaves fields untouched.
- Paste of a track string fills the fields; paste of plain text does not.

**Accessibility**

- Run `@axe-core/playwright` on the mounted form for both themes, fail on serious/critical.
- Keyboard-only tab order across all visible fields.

## 8. Coverage: payment-sdk standalone (BENG-shaped)

Harness mounts `<PaymentElement>` with the exact BENG prop set from `bookingengine-front/src/view-layer/components/Payment/PaymentComponent.tsx`:

`amount apiKey capture currency enableStripePaymentElement env guest key labels lang nonce onCancel onChange onError onReady onRender onSubmit paymentMethodFilters propertyId redirectAction={{ type: 'do_nothing' }} slots={{ card: { position: 'bottom', slot } }} theme`

The SDK's own prop types (`packages/payment-sdk/src/propTypes.ts`, `payment.types.ts`) declare no `onReady` and no `onSuccess`. Readiness is `onLoadStart` / `onLoadEnd` plus `onRender({ submit, validate })`. BENG passes `onReady` anyway. The harness passes it too and one test records whether it is ever invoked, so the mismatch is documented rather than assumed. Other SDK props worth a preset: `allowedPaymentMethods`, `returnTokenOnly`, `isHostFormValid`, `currentErrorOnly`, `onValidationError`, `scopedCss`.

An external "Book now" button calls the `onRender` handles (`validate()` then `submit()`) with the selected method, the way `PaymentProcessor` does. `onSubmit` receives `{ billingDetails, paymentMethod, paymentMethodHash, paymentMethodId, token }` and must resolve a `NextAction`. Also expose the PBL-shaped (`apiKey: 'pbl.<key>'`, `enableStripePaymentElement: true`, `capture` from `captureMethod`, `LangToLocale` mapping) and gx-shaped prop sets as harness presets so the differences are testable.

**Boot and settings**

- Mapping call to `/mapping/v1.0/mfd/property?id=` then settings `POST /payment/PaymentElement/v2/settings` with `property_id`, `origin`, `payment_method_filters`, Bearer `apiKey`; `onLoadStart` then `onLoadEnd` fire once; `onRender` delivers `submit` and `validate` functions.
- Settings 500 or `success: false`: `onError` gets the settings error, `psdk-error` renders, nothing else.
- Mapping fails on `env: 'stage'` with no localStorage override: explicit error, no production URL ever requested (regression for PAYM-17463). Mapping fails on `env: 'prod'`: falls back to the default URLs.
- `localStorage` mapping override short-circuits the mapping call.
- `apiKey` sent on settings request; `nonce` applied to injected `<script>`/`<style>` tags.
- `enableStripePaymentElement` true renders `stripe-payment-element`; false renders the classic card form.

**Payment methods**

- Multi-method settings: method list shows exactly the configured methods in configured order; `psdk-method-card` selected by default when it is the only method.
- `paymentMethodFilters: ['offline_only']` hides tokenizable methods (BENG smart-policy case).
- `amount` 0 or missing hides methods with `hasAmount` (oxxo, affirm, wallets) and keeps card.
- Min/max constraints from `payment_method_configurations` hide or disable a method for the given amount.
- Switching methods fires `onChange({ name: 'payment_method', value })`.
- Each method component renders and validates its own required inputs: CreditCard, Bank (`ebanking`), PayPal (script provider present, button container rendered), Oxxo (name/email), Affirm, PromptPay, GooglePay (button hidden when `PaymentRequest` unsupported).
- `slots.card` renders the slot content above or below the card form per `position`.

**Card flow (Stripe test mode)**

- Fill 4242 card, `validate()` resolves true, `submit()` posts to `/payments/payment-methods/v1.0/hash` and `onSubmit` receives `paymentMethodHash` starting `cbpm1_` plus `paymentMethod: 'card'`.
- Empty or invalid card: `validate()` resolves false, inline errors under the Stripe fields, `onSubmit` not called (BENG treats this as non-fatal).
- `capture: false` vs `true` reflected in the hash request payload.
- `NextAction` handling (`handlers/nextActionHandler.ts`): with `redirectAction: { type: 'do_nothing' }` a `redirect` next action is returned to the caller and the SDK does not navigate. Default `navigate` replaces `window.location` (assert with a routed target URL). `tab` and `popup` call their `onTabRendered` / `onPopupRendered` callbacks. `done` calls `onSuccess`.
- `stripe_confirmation_details` next action drives `stripe.confirmCardPayment`; 3DS test card 4000 0025 0000 3155 opens the challenge frame; complete it (`iframe[name="stripe-challenge-frame"]`) and assert the done callback. Fail path with the "fail" challenge button.
- `returnTokenOnly: true`: `submit()` resolves with the token and no next action is processed.
- `co-badged` cards: with `AllowCobadgedCards` overridden on, the network preference list is applied to the Stripe element options.
- `onCancel` fires from the cancel affordance when present.
- Errors from `submit()` are reported to `/payment/PaymentElement/v2/error` when the error-logging path is on, and never include card data (assert the request body).

**Guest, billing, localisation, theme**

- `guest` prefills billing fields; `billingDetails` dropped when `address1` is missing (BENG rule) and the form still validates.
- `billing_address_fields` from settings adds required billing fields; validation messages use `labels`.
- `lang: 'es'` switches strings; unknown lang falls back to `en`.
- `theme` applies (assert a token like button background).
- Remount with a new `key` (BENG zero-height recovery) tears down and re-boots without duplicate requests beyond one settings call.

**Contract layer (no browser)**

- Jest test in `packages/payment-sdk` that mounts the built dist in jsdom with XHR interception (gx pattern) and snapshots the `onSubmit` payload and the settings request for the BENG, PBL, and gx presets. Guards the payload shape consumers depend on.

## 9. Coverage: pay-by-link (app)

Serve the built app with `rsbuild preview`. PBL is a `HashRouter`: every route is `#/payment/:hash/...`. Prime `localStorage.__api_domain` to the mock server before load so `fetchBaseUrl` skips the mapping call, and use `page.route()` for per-test variants. The `useDummyData` switch in `app.config.ts` is never set for any env and the `public/paylink-*.json` files are inert today. Copy them into the e2e fixtures rather than flipping that switch.

PBL's `Form.tsx` chooses the pay endpoint by method: `oxxo`/`affirm`/`prompt_pay` and wallets go to `v3/pay`, Stripe card goes to `v3/pay` when `PayByLinkV3Migration` is on (default true) or `pay` when off, `card_tokenex` goes to `v3/pay` or `v2/pay`. Submit is driven through the event bus from `layout/Footer.tsx`. `Processing.tsx` polls `checkPaymentStatus` up to 3 times, 2 s apart.

- `#/payment/:hash` loads: labels and terms fetched first (`App.tsx`), then `loadGuestPage`; property header (`property-title`, `property-logo`, contact fields), amount, `customer-data`, `PaymentElement` mounted, `tos-checkbox`, `footer-submit-buttom`, `footer-cancel-buttom`.
- Mapping path: without `__api_domain`, the mapping call with `?hash=` resolves the base URL; mapping failure shows the error panel, not a spinner forever.
- Link status gates in `Main.tsx`: `Paid` redirects to `/completed`, `Expired` and `Cancelled` to `/expired`, `Processing` to `/pending`.
- Terms modal opens (`toc-modal-header`, `toc-modal-body`), submit disabled until `tos-checkbox` checked.
- Card success: fill Stripe fields, submit, request goes to `v3/pay` with the V3 body when `PayByLinkV3Migration` is on (default) and to `pay` with the legacy body when overridden off via `window.__dev__.overrideFeatureFlag`; navigates to `/completed` with `payment-success-message`.
- Declined: `/declined` shows `payment-declined-message` and `declined-retry` returns to the form with state kept.
- Pending and processing: `/processing/:payment` polls three times then shows the pending panel on timeout; `successful` goes to `/completed`, `declined`/`failed` to `/declined`. `/pending` renders `PaymentPendingFor3dsCard` (`payment-3dspending-message`) for `stripe_confirmation_details`, `PaymentPendingForOxxo` for `oxxo_voucher`, and calls `window.location.replace` for `redirect` (assert the target, block the navigation).
- Expired: `payment-expired-message`.
- Error routes: `#/error`, `#/payment/:hash/error`, unknown route (`NotFound`), and `fallback-error-message` from the error boundary when the SDK throws. A non-`#/` URL is normalised to the hash form.
- Mapping URL has `?hash=` (payment-sdk uses `?id=`); assert both are served by the mock server without cross-talk.
- Convenience fee: `convFee`, `convFee-subtotal`, `convFee-total`, `convFee-new-total-payment` math for a fixture with a fee and absent without.
- Voucher method (oxxo): `voucher-submit-buttom` path and the returned voucher URL.
- Show payment details toggle (`show-payment-details-button`).
- Error logging flag `PayByLinkFrontErrorLogging` on: `window.__PBL_ENABLE_ERROR_LOGGING__` is true and a forced `console.error` posts to `v3/frontError` (routed to the mock); off: nothing posted. Assert the request never leaves for `us2.cloudbeds.com`.
- Mobile viewport (375x812): layout renders, numeric keyboard attributes on amount-like inputs (PAYM-16402), no horizontal scroll.
- Accessibility: axe on main, completed, declined pages.

## 10. Tier 2: staging

- `E2E_TARGET=stage` switches `baseURL`s to the staging hosts, disables the mock server, keeps `page.route()` off.
- PBL: create a link with `./cb create-pbl --property-id 177070 ...` before the run (script `scripts/e2e-create-pbl.sh` in the e2e package wraps it and writes `E2E_PBL_HASH`). Cover load, card success with an Adyen test card, declined.
- payment-sdk harness against a staging Stripe property (settings fetched live): boot, card success, 3DS.
- payment-tokenization harness with a real TokenEx test iframe: load, validate, tokenize.
- Chromium flags `--disable-web-security --disable-features=IsolateOrigins,site-per-process` for the cross-origin frames, matching `booking-engine-e2e-tests`.
- Not a merge gate. A `workflow_dispatch` job `e2e-stage` with a `property_id` input, no schedule until it has been green three runs in a row.

## 11. Unit tests for the side packages

Targets: 100% statements and branches for `frontend-logger` and `feature-flag-manager-payments`, 95% for `card-reader`. Add `coverageThreshold` to each `jest.config.js` so it is enforced by `test:ci`. Tests live in `__tests__/` next to the file, named `<file>.spec.ts(x)`.

### frontend-logger

Files: `src/createPackageLogger.ts`, `src/utils/isDebugMode.ts`. `jest.config.js` uses `testEnvironment: 'node'`, so `localStorage` must be stubbed on `global` in tests.

Add:

- Every method on the returned logger (`log`, `error`, `info`, `warn`, `debug`, and the bare call) maps to the matching `console` method.
- Debug-mode gating per level: with `__debug_mode` off, only `error` writes; with it on, all write. Cover `'true'`, `'1'`, `'t'`, `'false'`, `'0'`, unset.
- Package name and method name formatting, the ` ::` spacer only when args exist, default styles vs custom styles string, and the `%c` format string.
- Args passthrough: objects, errors, multiple args, zero args.
- `isDebugMode` when `localStorage` is undefined or `getItem` throws (SSR/jsdom-less) returns false instead of throwing. If the current code throws, fix it and note it in the PR.
- Public index exports exactly `createPackageLogger` and `isDebugMode`.

### card-reader

Files: `src/CardReader.tsx`, `src/utils/detectSegment.ts`, `src/utils/createLogLocal.ts`. `parseCardData`, `preventScroll`, `allowScroll` are module-private. Export `parseCardData` (pure) so it can be tested directly. Keep the component API unchanged.

Add:

- `detectSegment`: every `return ''` branch (invalid char in each segment), `expYear` second digit, `expMonth` first digit > 1, `expMonth` second digit making an invalid month (13+), the transition to `end`, and modifier keys in every segment.
- `parseCardData`: full track 1 string; `Shift` noise removed; name split `LAST/FIRST MIDDLE`, single-token name, multi-word last name, trailing spaces; expiry `YYMM` split; non-matching input returns null or empty fields (assert whichever the code does and document it).
- `CardReader` keyboard path: fire `keydown` events for a whole swipe, `onComplete` called once with parsed data; partial swipe then timeout resets state and never calls `onComplete`; a second swipe after a completed one works; `Shift` keys ignored in the sequence.
- Scroll lock: `preventScroll` engaged while in sequence and `allowScroll` after completion or reset; verify listeners removed on unmount (`scroll`, `keydown`, `paste`).
- `onComplete` ref update: re-render with a new callback and confirm the new one is called.
- Paste path: `window.clipboardData` fallback branch; paste with invalid data does not call `onComplete` and does not `preventDefault`.
- `createLogLocal` is built from `@cloudbeds/frontend-logger` with the `CR` package name.

### feature-flag-manager-payments

Files: `src/featureFlagManager.ts`, `src/createFeatureFlagManager.ts`, `src/FeatureFlagProvider.tsx`, `src/useFeatureFlag.ts`, `src/overrideFeatureFlag.ts`, `src/featureFlagList.ts`. Mock `launchdarkly-js-client-sdk` with a fake client exposing `waitForInitialization`, `allFlags`, `variation`, `on`, `off`, `identify`, `close`. Switch `testEnvironment` to `jsdom` for the React tests (per-file docblock `@jest-environment jsdom`). `FeatureFlagProvider` is the highest-risk untested file: it renders an empty fragment until LD is ready, so a failed init blanks every consumer page.

Finding to fix in the same PR: the package imports `launchdarkly-js-client-sdk` but does not declare it in its own `package.json`; it resolves only because `payment-sdk` hoists it. Declare it as a `peerDependency` matching payment-sdk's range and note it in the PR body.

Add:

- `initialize()`: calls LD `initialize(apiKey, context, { bootstrap })` with the property context from `getLaunchDarklyContext` and defaults as bootstrap; resolves after `waitForInitialization`; rejects or falls back to defaults when LD throws or times out; second `initialize` is a no-op or re-identifies (assert current behaviour).
- `onReceiveFlagData`: copies `allFlags()` into `data`, dispatches `change`, and `isEnabled` reflects LD values.
- Resolution order: override > LD > default > false, with a table-driven test over all combinations including `override(key, undefined)` clearing a single override.
- `on`/`off`/`dispatchEvent`: multiple listeners, removing one keeps the other, removing an unknown listener is safe, `change` from LD `client.on('change')` propagates.
- `createFeatureFlagManager` merging a second enum keeps existing overrides and defaults.
- `FeatureFlagProvider`: renders children immediately, calls `initialize` once with `apiKey`, `propertyId`, `defaults`, does not re-initialize on re-render, handles `initialize` rejection without crashing children.
- `useFeatureFlag`: initial value from the manager, updates when `override` fires `change`, unsubscribes on unmount (`off` called).
- `overrideFeatureFlag`: updates the singleton, and `window.__dev__` carries `overrideFeatureFlag`, `featureFlagManager`, `featureFlagsUsed` when the dev hook is installed.
- `featureFlagList`: every value starts with `feature.payment-processing.`, values are unique, `featureFlagDefaults` keys are all enum members.

## 12. CI

In `.github/workflows/on-push-or-pull-request-to-main.yml` add an `e2e` job beside `tests`:

- Same checkout, node, `.npmrc`, `npm ci --ignore-scripts --include=optional`, `npm rebuild unrs-resolver`, rspack binding install (PBL build needs it), `npx playwright install --with-deps chromium`.
- `npm run test:e2e` (turbo builds tokenization, sdk, pbl first).
- `actions/upload-artifact` for `packages/e2e-tests/playwright-report` and `test-results` on failure, 7 day retention.
- `E2E_STRIPE_PK` from repository variables (it is a publishable test key; a variable, not a secret).
- Do not add the e2e run to the existing `tests` job (OOM history).
- Separate `e2e-stage` workflow, `workflow_dispatch` only, with `property_id` input. Tier 2.

Repo hygiene: `knip` must not flag the new package (add it to `knip` workspaces config if needed), `prettier` and `eslint` clean, `commitlint` scopes: add `e2e` to `commitlint.config.js` scope list.

## 13. Branching, worktrees, PRs

The main checkout of `repos/payment-sdk-workspaces` is on another feature branch with local changes. Do not touch it. All chain work happens in git worktrees under `repos/payment-sdk-workspaces/.worktrees/` (gitignored), created from `origin/main`.

Two PRs, so review stays possible:

1. `feat/PAYM-17589-e2e-tests` - the e2e package, test ids, harnesses, all three suites, CI job, docs. Commits per chain step, scoped `feat(e2e):`, `feat(sdk):`, `feat(pt):`, `feat(pbl):`, `ci:`.
2. `test/PAYM-17589-side-package-unit-tests` - unit tests and coverage thresholds for `fl`, `cr`, `ffm`. Independent of PR 1. Scoped `test(fl):`, `test(cr):`, `test(ffm):`.

Use the `/create-pr` skill. Base branch `main`. No Claude or Anthropic mentions in commits or PR bodies (repo rule). Do not transition the Jira ticket; comment on it with PR links and leave status alone.

## 14. Definition of done

- `npm run test:e2e` green locally and in the new CI job on the PR.
- `npm run test`, `npm run lint:check`, `npm run prettier:check`, `npm run build`, `npm run knip` green.
- Every spec group in sections 7, 8, 9 has at least one passing test, or a documented skip with a reason in the plan status section.
- Coverage thresholds in section 11 met and enforced.
- `packages/e2e-tests/README.md` explains how to run tier 1 and tier 2, how to add a harness preset, and where the TokenEx shim's limits are.
- Status sections below record what each step verified with command output, not claims.

## 15. Risks and decisions to confirm

- **Stripe test mode in CI** needs outbound network to `js.stripe.com` and `api.stripe.com`. The web component suite already does this in CI, so it should work. If it flakes, keep the Stripe fill tests but mark them `@network` and run them in a retry-enabled project.
- **TokenEx shim drift**: the shim encodes our understanding of TokenEx's iframe API. One tier 2 test against the real test iframe is the check. Document the shim's supported surface.
- **Test ids change production DOM** of two published libraries. They are additive attributes only. Consumers' selectors (QA repos) do not change.
- **Playwright version**: the web component pins `@playwright/test`. Hoist one version to the root so both suites share a browser install.
- **Unit test gaps found while researching, not in this plan's scope** (decide separately): `payment-tokenization`'s `test` script runs only `[CRITICAL]`-tagged cases (16 tests of 65 files) and CI calls `npm run test`, so most tokenization unit tests never run on PRs. `pay-by-link` has no `test:ci` script, and 14 of its specs are disabled by `._tsx` / `.js_` renames. `payment-sdk` has no unit tests for `PaymentElement.tsx`, the registry, `nextActionHandler.ts`, the mapping and settings queries, or the hash payload factories. The E2E suites here cover those paths from the outside. `miragejs` in PBL is an unused devDependency.
- **Stripe key**: the harness needs a Stripe test-mode publishable key and connected account id. The values in `pay-by-link/.env.example` and the web component test server are publishable keys, not secrets, and are already committed. Do not add any secret key.

## Status

_Chain steps append `## Status - YYYY-MM-DD - step N: <name>` sections below._

## Status - 2026-09-04 - step: side package unit tests (PR 2)

**Branch:** `test/PAYM-17589-side-package-unit-tests` (worktree `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-side-package-unit-tests`, from `origin/main` at `bc56d58a`)
**PR:** https://github.com/cloudbeds/payment-sdk-workspaces/pull/491
**Final commit:** `bb89dbc0219e1cc44e881e72879188f7fe521fab`
**CI:** green on run 33924292958 (all 11 checks pass; `Run tests` legs 2m37s and 2m34s)

### Done

Every bullet in section 11 has at least one test. Seven commits, one per concern:

- `fix(fl)`: `isDebugMode` returns `false` when `localStorage` is undefined or `getItem` throws. It used to throw a `ReferenceError` in node.
- `test(fl)`: specs rewritten for the `node` environment with `localStorage` stubbed per test; `index.spec.ts` pins the public exports.
- `test(cr)`: `parseCardData` exported from `CardReader.tsx` (props unchanged); keyboard swipes fired as real `keydown` events; scroll lock with fake timers; paste `window.clipboardData` fallback; `onComplete` ref update; `createLogLocal` and index specs. Dropped destructuring defaults in `parseCardData` that could never apply (regex groups are mandatory).
- `fix(ffm)`: `launchdarkly-js-client-sdk` declared as a `peerDependency` (`^3.5.0`, same as payment-sdk); lockfile updated.
- `fix(ffm)`: `FeatureFlagManager.off` with an unknown callback used to `splice(-1, 1)` and remove the last registered listener.
- `test` (no scope): `maxWorkers: 1` in all three Jest configs. See CI below.
- `test(ffm)`: `launchdarkly-js-client-sdk` mocked with an in-memory fake (`src/__mocks__/launchDarklyFake.ts`). No spec hits the network any more (the old `createFeatureFlagManager.spec.ts` called stage LaunchDarkly for real).

### Coverage (`npm run test:ci` per package)

| Package                       | Threshold | Stmts | Branch | Funcs | Lines | Tests |
| ----------------------------- | --------- | ----- | ------ | ----- | ----- | ----- |
| frontend-logger               | 100       | 100   | 100    | 100   | 100   | 43    |
| card-reader                   | 95        | 98.77 | 97.1   | 100   | 98.54 | 176   |
| feature-flag-manager-payments | 100       | 100   | 100    | 100   | 100   | 100   |

Gates: `./psw paf && npm run lint:check && npm run test` exit 0 (8/8 turbo tasks). The sandboxed run failed only because Jest 29 writes its haste map to `/private/tmp/jest_dy`; unsandboxed it is clean.

### Behaviour documented by the tests (differs from the plan wording)

- `CardReader` has no timer-based reset. The `timeout` field in `CurrentParsingState` is never set. A partial swipe is abandoned only when a key arrives that does not fit the format.
- `parseCardData` always returns `serviceCode: ''` and `discretionaryData: ''`. The regex has four groups and never captures them.
- The card-reader name group `[a-zA-Z /]+` stops at the first digit or period, so `UAT CAN/TEST CARD 10.` parses as last `UAT CAN`, first `TEST CARD`. A single-token name fills both first and last.
- `FeatureFlagManager.initialize` resolves on the client `ready` event, not `waitForInitialization`, and has no timeout. A client that never emits stays pending.
- `FeatureFlagProvider` renders an empty fragment until `ready`. On `failed`/`error` it logs and children never render (section 11 called this the highest-risk untested file; the test now pins the behaviour).
- Two `CardReader` branches are unreachable and stay uncovered: the outer `else` in `handleKeyEvent` (in-sequence with no segment) and the "completed sequence fails to parse" path (any sequence the state machine accepts also matches the regex).

### Package quirks worth knowing

- `feature-flag-manager-payments` and `frontend-logger` run nested Jest 27 while the root hoists Jest 29. The default `testEnvironment: 'node'` in ffm's `jest.config.js` is broken (`jest-environment-node` 29 gets resolved: `Cannot read properties of undefined (reading 'testEnvironmentOptions')`), so every ffm spec carries the `@jest-environment jsdom` docblock, including `featureFlagList.spec.ts`. frontend-logger's node env works because it has no setup file.
- card-reader's eslint config wants `test` inside `describe`; frontend-logger's wants `it`. `src/__tests__/*` is eslint-ignored in card-reader and ffm, so only `src/utils/__tests__/` is linted there.
- `./psw paf` reformats three untracked-by-this-PR files in `packages/payment-tokenization/demo/` that are already drifted on `main`. Reverted, not committed.

### CI

Attempts 1 and 2 of run 33921966506 (commit `381aa360`): every check passed except the two `Run tests` matrix legs, which both died at exactly 12 min with "The self-hosted runner lost communication with the server" while `npm run test` was still running. No test assertion failed. The previous `main` run (33688856147, commit 2c56c396) died the same way once; the last green `main` run finishes both legs in about 3 min and already prints Jest's "worker process has failed to exit gracefully" warning. This is the runner-memory problem in `docs/tickets/paym/paym-17518-ci-matrix-cleanup.md`.

Why this branch tipped it over: Jest spawns one worker per test file up to cores minus one. The branch adds eight test files (fl 2 to 3, cr 2 to 4, ffm 3 to 8), so the shared `x8-core` runner hosted eight more jsdom plus ts-jest worker processes at peak, on top of payment-sdk and payment-tokenization each already using seven. Locally under `turbo run test --force` the three suites took 54 to 71 s each and all printed the force-exit warning.

Fix (commit `bb89dbc0`): `maxWorkers: 1` in the three Jest configs. Locally the three suites drop to 1 to 2 s, the force-exit warnings disappear from every package, and the whole `turbo run test --force` goes from about 4 min to 52 s. Coverage unchanged.

Run 33924292958 (commit `bb89dbc0`): all checks pass. `Run tests (current)` 2m37s, `Run tests (lts/*)` 2m34s, both faster than the last green `main` run (about 3 min).

The matrix duplication itself is PAYM-17518's scope, not this PR's.

### Not done / for the next step

- No Jira comment posted. Section 13 says to comment on PAYM-17589 with the PR link; this step's task list did not include it and the `jira-comment` skill wants a go-ahead on self-drafted comments. Ticket status is "Product Definition", untouched.
- Commits carry the `Co-Authored-By` trailer the workspace guardrail hook requires (it blocks `git commit -m` without one). That matches 18 of the last 60 commits on `main`. The PR body has no Claude or Anthropic mention.

## Status - 2026-09-04 - step 5: package layout, mock server, harness, wiring

**Worktree:** `/Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests`
**Branch:** `feat/PAYM-17589-e2e-tests` (from `origin/main` at `bc56d58a`)
**Commit:** `b0ecda31`

### Done

Built the `packages/e2e-tests` scaffold and proved it with one smoke test per surface. All three pass.

**Package layout:**

- `package.json`: `@cloudbeds/psw-e2e-tests`, private, scripts `test:e2e` (builds harness via rsbuild then runs Playwright), `test:e2e:ui`, `test:e2e:stage`, `report`, `build:harness`
- `playwright.config.ts`: three projects (tokenization, payment-sdk, pay-by-link), two webServer entries (mock API on 3105, PBL rsbuild preview on 3000). Tokenization and payment-sdk harness pages served by the mock server from `harness/dist/`.
- `.gitignore`: test-results, playwright-report, harness/dist, .env

**Mock server (`server/mock-api.js`):**

- Every endpoint from the plan doc's mock endpoint table implemented. Scenario selection via `x-e2e-scenario` header or `?scenario=` query. Permissive CORS. Debug logging behind `E2E_DEBUG`.
- Serves harness pages from `harness/dist/` (rsbuild output), plus TokenEx shim.
- Fixture JSON files for all endpoints including PBL variants (load.pending/paid/expired, pay.success/declined, status.successful/declined/pending, labels, terms, gateway).
- PBL labels fixture required two fields not in the original `public/paylink-labels.json`: `unsupportedCardType` and `creditCardTypesAccepted`. Without them, PBL's `LocalizationDto` DTO validation fails and the page shows "Payment not found."

**TokenEx shim (`server/tokenex-shim.js`):**

- Implements: constructor, `load`, `on`, `validate`, `tokenize`, `remove`, `setPAN`, `focus`, `blur`.
- Fires: load, validate, tokenize, cardTypeChange, focus, blur, error events with the same payload shapes `TokenexIFrameControl.tsx` reads.
- Card type detection: first-digit (4=visa, 5=masterCard, 3=amex, 6=discover).
- Tokenize returns `{ token, firstSix, lastFour, cardType }` derived from the typed PAN.
- Renders a plain `<input data-testid="tokenex-shim-input">` inside the target container.

**Harness pages:**

- `harness/tokenization/react-harness.tsx`: folio-shaped `<CardTokenForm>` mount, records events to `window.harness.events`, exposes `validate()` and `submit()`.
- `harness/payment-sdk/beng-harness.tsx`: BENG-shaped `<PaymentElement>` mount, external "Book now" button, captures `onRender` handles.
- `harness/rsbuild.config.ts`: builds both React harnesses into `harness/dist/` with aliases pointing at package source dirs.

**Fixtures (`src/`):**

- `fixtures.ts`: Playwright fixtures `mockApi` (scenario setter), `consoleGuard` (fails on `pageerror` and non-allowlisted `console.error` - Stripe test-mode and "Refused to get unsafe header" allowlisted), `primeStorage` (localStorage for `__paym_sdk_api_url`, `__paym_sdk_base_url`, `__api_domain`), `routeThirdParties` (LD evalx `{}` and events `202`, Google Fonts empty CSS, TokenEx to shim, PBL frontError to mock).
- `selectors.ts`, `cards.ts`: shared helpers.

**Wiring:**

- `turbo.json`: `@cloudbeds/psw-e2e-tests#test:e2e` depends on tokenization#build, payment-sdk#build, pay-by-link#build, payment-element-webcomponent#build.
- Root `package.json`: `test:e2e`, `test:e2e:ui`, `test:e2e:stage` scripts.
- `psw`: `e2e`, `e2eui`, `e2estage` aliases plus usage-table rows.
- `commitlint.config.js`: `e2e` added to scope list.
- Web component `playwright.config.ts`: fixed baseURL port 3001 -> 3005 to match the actual test server port.

### Smoke tests

| Project      | Spec          | What it checks                                                        | Pass time |
| ------------ | ------------- | --------------------------------------------------------------------- | --------- |
| tokenization | smoke.spec.ts | React harness mounts, `onLoadEnd` event fires                         | ~600ms    |
| payment-sdk  | smoke.spec.ts | BENG harness boots, `onRender` delivers submit/validate handles       | ~1.1s     |
| pay-by-link  | smoke.spec.ts | `#/payment/:hash` renders `property-title` "Tower 23 Hotel" from mock | ~1.2s     |

All three pass via `npm run test:e2e` (turbo builds deps first, then runs Playwright).

### Gate

```
./psw paf                    # prettier - clean
npm run lint:check           # 7 tasks - clean
npm run knip                 # hints only, no errors
npm run test                 # 8 tasks - all pass (1m29s)
npm run build                # 8 tasks - all pass (32s)
npm run test:e2e             # 5 tasks (4 cached builds + e2e) - 3 passed (3.4s)
```

### Ports used

| Port | Service                                                |
| ---- | ------------------------------------------------------ |
| 3105 | Mock API + harness pages                               |
| 3000 | PBL rsbuild preview (HTTPS)                            |
| 3005 | Web component test server (unchanged, not used by e2e) |

### How to run

```bash
cd repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests
npm run test:e2e          # builds all deps + harness, runs 3 smoke tests
npm run test:e2e:ui       # interactive Playwright UI
./psw e2e                 # alias for test:e2e
```

### Design decision: PBL API routing

PBL uses relative URLs for API calls (e.g. `/payment/PayByLink/labels`). These resolve to the PBL origin (`localhost:3000`), not the mock server. The PBL smoke test uses `page.route('**/payment/PayByLink/**', ...)` to intercept and redirect to the mock server. This is cleaner than proxying through rsbuild's dev server config, and keeps the test self-contained.

### For the next steps

- The harness rsbuild build is not in the turbo pipeline as a separate task. It's invoked inline by the `test:e2e` script (`rsbuild build && playwright test`). If build time becomes a concern, it could be a separate turbo task.
- The React harnesses have TS errors (type mismatches with the package prop types) that rsbuild ignores during build. These should be fixed when adding full test coverage.
- The `harness/tokenization/legacy-mount.html` and `harness/payment-sdk/index.html` are currently unused (replaced by the rsbuild-built React harnesses). They may be useful for the legacy mount test surface later.

## Status - 2026-09-04 - step 6: data-testid attributes and TEST_IDS exports

**Worktree:** `/Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests`
**Branch:** `feat/PAYM-17589-e2e-tests`
**Commits:** `df731372` (sdk), `bbf784bc` (pt)

### Done

Added `src/testIds.ts` to both `payment-sdk` and `payment-tokenization`, exported `TEST_IDS` from each package index, and applied `data-testid` attributes to components. Updated `packages/e2e-tests/src/selectors.ts` to re-export `TEST_IDS` from both packages as `SDK_TEST_IDS` and `PTOK_TEST_IDS`.

### IDs added - payment-sdk (`psdk-` prefix)

| Test ID                 | Applied to                                                                                                                    | File                                     |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------- |
| `psdk-root`             | Root `div` of PaymentElement                                                                                                  | `PaymentElement.tsx`                     |
| `psdk-loading`          | Hidden div during settings load                                                                                               | `PaymentElement.tsx`                     |
| `psdk-error`            | Settings error wrapper + FailedToLoad alert                                                                                   | `PaymentElement.tsx`, `FailedToLoad.tsx` |
| `psdk-method-list`      | AccordionComponent (method selector)                                                                                          | `PaymentElement.tsx`                     |
| `psdk-method-<method>`  | Each AccordionItem (e.g. `psdk-method-card`, `psdk-method-pay_pal`)                                                           | `PaymentElement.tsx`                     |
| `psdk-card-form`        | GenericCardForm wrapper div                                                                                                   | `GenericCardForm.tsx`                    |
| `psdk-card-slot-top`    | Slot with position=top                                                                                                        | `Slot.tsx`                               |
| `psdk-card-slot-bottom` | Slot with position=bottom                                                                                                     | `Slot.tsx`                               |
| `psdk-billing-<field>`  | Each billing GridItem (billingAddress1, billingAddress2, billingCountry, billingState, billingCity, billingZip, billingEmail) | `CreditCardForm.tsx`                     |

### IDs added - payment-tokenization (`ptok-` prefix)

| Test ID                   | Applied to                                                                   | File                                             |
| ------------------------- | ---------------------------------------------------------------------------- | ------------------------------------------------ |
| `ptok-root`               | Root Box of PaymentCardForm                                                  | `PaymentCardForm.tsx`                            |
| `ptok-card-number`        | Card number RenderComponent wrapper                                          | `PaymentCardForm.tsx` via `cardFieldTestIds` map |
| `ptok-expiry`             | Expiry RenderComponent wrapper                                               | `PaymentCardForm.tsx`                            |
| `ptok-cvv`                | CVV RenderComponent wrapper                                                  | `PaymentCardForm.tsx`                            |
| `ptok-cardholder-name`    | Cardholder name RenderComponent wrapper                                      | `PaymentCardForm.tsx`                            |
| `ptok-billing-<field>`    | Each billing RenderComponent wrapper                                         | `PaymentCardForm.tsx`                            |
| `ptok-contact-<field>`    | Each contact RenderComponent wrapper                                         | `PaymentCardForm.tsx`                            |
| `cardbrand-icon`          | CardBrandIcon Image (existing value preserved, now via `TEST_IDS.brandIcon`) | `CardBrandIcon.tsx`                              |
| `ptok-card-reader-active` | Hidden span wrapping CardReader                                              | `CardReaderWrapper.tsx`                          |

### QA selectors confirmed intact

- `#card-number` (`id="card-number"`) in `CreditCardForm.tsx:664`
- `#card-expiry` (`id="card-expiry"`) in `CreditCardForm.tsx:711`
- `#card-cvc` (`id="card-cvc"`) in `CreditCardForm.tsx:758`
- `data-testid="component-error"` in `ErrorAlert.tsx:10`
- `data-testid="card-icon"` in `CardIcon.tsx:33`
- `data-testid="cardbrand-icon"` in `CardBrandIcon.tsx` (now via `TEST_IDS.brandIcon`, same value)

None removed or renamed.

### Field errors

Per-field error test IDs (`psdk-field-error`, `ptok-field-error-<field>`) were not applied to individual `FormErrorMessage` components because each of the 7+ control files has its own error rendering. The parent test ID on each field's wrapper (e.g. `[data-testid="ptok-card-number"] .InputError`) is sufficient for E2E selectors. Can be added per-control in a follow-up if needed.

### Gate

```
./psw paf             # clean
npm run lint:check    # 7 tasks, all pass
npm run knip          # hints only, no errors
npm run test          # 8 tasks, all pass (sdk: 22 suites/184 tests, pt: 65 suites/982 tests)
npm run build         # 8 tasks, all pass
npm run test:e2e      # 3 smoke tests pass
```

### Notes for the next steps

- `RenderComponent.tsx` now forwards `data-testid` from `renderComponentProps` to its wrapper Box. This is the mechanism card/contact/billing fields use.
- The `cardFieldTestIds` map in `PaymentCardForm.tsx` translates card field keys to test IDs.
- `TEST_IDS.brandIcon` keeps the existing `cardbrand-icon` value to avoid breaking QA selectors.
- `./psw paf` still reformats the three pre-existing `packages/payment-tokenization/demo/` files; restored and not committed.

## Status - 2026-09-04 - step 7: payment-tokenization E2E suite (section 7)

**Worktree:** `/Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests`
**Branch:** `feat/PAYM-17589-e2e-tests`
**Commits:** `27ef6305` (product code fixes), `ff891c3e` (E2E suite)

### Spec count: 53 total (51 passing, 2 skipped)

| File                         | Tests  | Pass   | Skip  |
| ---------------------------- | ------ | ------ | ----- |
| load-config.spec.ts          | 14     | 14     | 0     |
| fields-validation.spec.ts    | 14     | 12     | 2     |
| imperative-api.spec.ts       | 12     | 11     | 1     |
| card-reader.spec.ts          | 9      | 9      | 0     |
| a11y.spec.ts                 | 3      | 3      | 0     |
| smoke.spec.ts (pre-existing) | 1      | 1      | 0     |
| **Total tokenization**       | **53** | **51** | **2** |

Run time: 8.1s for the full `npm run test:e2e` pipeline (all 3 projects, 55 tests total including sdk and pbl smokes).

### Product code changes (separate commit `27ef6305`)

Three fixes to `payment-tokenization` needed for testability:

1. **`onAuthExpired` wiring** - `UseGatewayParams` now accepts the callback. `fetchGatewayConfig` detects HTTP 401 and rethrows with a `status` property. `useGateway` catches it and calls `onAuthExpired`. `PaymentCardForm` and `CardTokenForm` thread it through.
2. **`validateOnBlur` passthrough** - `CardTokenForm.tsx` was hardcoded to pass `validateOnBlur={true}` to `PaymentCardForm`, ignoring the consumer's prop. Changed to `props.validateOnBlur ?? true`.
3. **`FailedToLoad` testid** - Added `data-testid="ptok-failed-to-load"` and `TEST_IDS.failedToLoad`.

### Harness and infrastructure

- `harness/tokenization/harness-shared.ts` - shared config types, defaults, event capture, prop builder for both shapes
- `harness/tokenization/react-harness.tsx` - rewritten to read `window.__E2E__` config and branch on `shape` (folio vs legacy)
- `harness/tokenization/legacy-harness.tsx` - standalone entry using imperative `mount()`/`validate()`/`submit()`
- `harness/rsbuild.config.ts` - added `tokenization-legacy` entry
- `src/pages/TokenizationHarness.ts` - page object: goto, configure, waitForLoad, validate, submit, mount, isMounted, getEvents, field locators, fill helpers
- `src/selectors.ts` - imports TEST_IDS directly from `testIds.ts` modules (not package index) to avoid `localStorage` ReferenceError in Node.js
- `src/fixtures.ts` - TokenEx shim served inline (not via 301), pageerror filtering added to consoleGuard, extended allowlist
- `server/mock-api.js` - `/tokenization/legacy` route, scenario-aware gateway/auth-key endpoints, `{_status, _body}` non-200 response pattern
- `server/tokenex-shim.js` - CVV tokenization fixed (GUID scheme with 3-char min)
- New fixtures: `gateway.tokenex-no-cvv.json`, `gateway.unknown.json`, `settings.tokenex-fallback.json`
- `gateway.stripe.json` rewritten to the `payment_method`/`processor` array format `transformPropertyGatewayApiResponse` expects

### Skipped tests (2) and why

1. **`canEditGuest false makes contact fields read-only`** (`fields-validation.spec.ts`) - `canEditGuest` controls guest-data editing in the MFD folio context but does not apply `isReadOnly` to contact field inputs in the current `PaymentCardForm` implementation. The fields render identically with `canEditGuest` true or false. Plan bullet documents intended behavior; test is skipped with reason rather than removed.

2. **`Stripe path: submit calls createPaymentMethod and receives pm_/tok_ id`** (`imperative-api.spec.ts`) - Stripe Elements renders each field (card number, expiry, CVC) in its own cross-origin iframe. Filling them requires per-field `frameLocator()` chains and the Stripe test mode challenge flow is slow and network-dependent. The load test (`mounts with stripe gateway - Stripe Elements iframes appear`) passes and proves the Stripe integration works. The fill/submit flow is deferred to a dedicated Stripe-focused spec or tier 2.

### Gate verification

```
./psw paf              # clean (no reformats)
npm run lint:check     # 7 tasks, all pass
npm run knip           # hints only, no errors
npm run test           # 8 tasks, all pass
npm run test:e2e       # 53 passed, 2 skipped (8.1s)
```

### Flake check

`--repeat-each=2` (reported by the fix pass): 102 passed, 4 skipped, 0 failures.

## Status - 2026-09-08 - step 8: payment-sdk E2E suite (section 8)

**Worktree:** `/Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests`
**Branch:** `feat/PAYM-17589-e2e-tests` (pushed to origin)
**Commits:**

- `01cc8a3f` `feat(e2e): payment-sdk suite with BENG-shaped harness`
- `9b4c8d55` `test(sdk): onSubmit and settings payload contract test`
- `bdd116ae` `test(e2e): assert onReady is never called by the SDK`

### Spec count

| File                                                     | Tests  | Pass   | Skip  |
| -------------------------------------------------------- | ------ | ------ | ----- |
| boot-settings.spec.ts                                    | 8      | 8      | 0     |
| methods.spec.ts                                          | 10     | 10     | 0     |
| card-stripe.spec.ts                                      | 6      | 6      | 0     |
| next-action.spec.ts                                      | 5      | 5      | 0     |
| guest-billing-l10n-theme.spec.ts                         | 6      | 6      | 0     |
| smoke.spec.ts (pre-existing)                             | 1      | 1      | 0     |
| **Total payment-sdk (Playwright)**                       | **36** | **36** | **0** |
| payload-contract.spec.tsx (Jest, `packages/payment-sdk`) | 4      | 4      | 0     |

Full `npm run test:e2e` (all 3 projects): 88 passed, 2 skipped (pre-existing tokenization skips, unrelated to this step).

### onReady

Never called. `boot-settings.spec.ts` asserts `harness.onReadyCalled() === false` after a full beng-preset boot. Confirmed by source inspection: `PaymentElementPropTypes` has no `onReady` field, and `PaymentElement.tsx` never destructures or invokes it - BENG passes it, the SDK silently ignores it. The harness accepts and records it (via an `as any`-cast extra prop) purely to make this mismatch observable rather than assumed.

### Harness

Rewrote `beng-harness.tsx` from a single hardcoded mount to a `window.__E2E__`-driven harness with three presets (`beng`/`pbl`/`gx`), matching the real prop sets from `bookingengine-front/PaymentComponent.tsx`, `pay-by-link/Form.tsx`, and `gx-whistle-guest/paymentElementProps.ts` respectively. Added: literal `nextAction`/`redirectAction` config objects the harness enriches with live callbacks (functions can't cross the `addInitScript` JSON boundary), a `slotPosition` knob that renders a real slotted element (`slots` also takes a live React element), a `themeHeadingColor` knob that merges into the SDK's actual internal `defaultTheme` (a non-empty `theme` prop _replaces_ the default entirely, so a bare partial theme crashes `generateStripeTheme`), `bookNow()`/`validate()`/`submit()` imperative helpers, and a `remount()` API for the recovery-remount test. New page object `src/pages/PaymentSdkHarness.ts` and a generic `src/requestRecorder.ts` (per-page `page.on('request')` capture - not server-side, since the mock API process is shared across parallel Playwright workers and would race).

### Product code fixes found and fixed while writing these tests

1. **PAYM-17463** (`useMappingService.ts`): a stage/dev mapping-service failure fell back to one hardcoded production `DefaultMappingUrls`, so the settings request that followed leaked to `hotels.cloudbeds.com`/`api.cloudbeds.com` for any non-prod env. Now falls back per-env (`DefaultMappingUrls: Record<EnvType, {...}>`). `boot-settings.spec.ts`'s regression test routes the real prod/stage hosts and asserts the production ones are never hit.
2. **`CreditCardForm.tsx`**: `submit()`'s returned promise never resolved when `processPayment`, `createPaymentMethod`, or the payment-method-hash request failed - each early-return path skipped `submitPromiseResolve.current(...)`, so any caller `await`ing `submit()` (e.g. BENG's "Book now" handler) would hang forever on a card error. Fixed all three branches to resolve with `{ success: false, errors: {...} }`, matching the existing validation-error path.
3. **`BankForm.tsx`**: `submit()` called `handleSubmit(...)()` without returning it, so `PaymentElement.submit()` resolved before the internal validation/`onSubmit` chain actually finished. Also destructured a `pm` prop that `PaymentElement.tsx` never passes (only `payMethod`), so `paymentMethod` in the `onSubmit` payload was always `undefined`. Fixed both; caught this via the Jest contract test's full round-trip.

### Documented behavior that diverges from the plan's wording

- **`capture` and the hash payload**: the plan expected `capture: 'auto'` vs `'manual'` to show up in the card hash request body. Source inspection (`CreditCardForm.tsx`'s `submitPayment`) shows `capture` only gates which payment methods `generatePaymentMethodsConfiguration` offers - it never reaches the hash payload (`{ type: 'stripe_token', stripe_token: { token } }`). `card-stripe.spec.ts` tests the actual behavior: both captures produce an identical hash body.
- **`returnTokenOnly`**: the plan says "no next action is processed." Source shows `nextActionHandler(nextAction)` always runs regardless of `returnTokenOnly` - only the _resolved value returned to the caller_ changes (token/hash only vs. the full response+nextAction). Tested as such.
- **`guest` billing prefill**: `guest.billingDetails` does not auto-populate billing fields. `CreditCardForm.tsx` strips `billingDetails` before computing form default values; it only reaches the fields via the "same as address" checkbox (rendered when `guest.billingDetails` is truthy), which the user must check. Tested as that actual mechanism.
- **`labels` shape**: `PaymentElementPropTypes.labels` types as a flat `Partial<EngTranslations>`, but `useTranslations` actually reads `labels[shortLocale]` - a locale-keyed object (`{ en: { cardholderName: '...' } }`). Not exercised by a dedicated test (out of scope for this step), but worth flagging for anyone relying on the flat-shape type.

### Skipped plan bullets and why

- **`nonce` applied to injected `<script>`/`<style>` tags**: the nonce only reaches PayPal's dynamically-injected script (`ProcessorProvider`'s PayPal branch), which requires the real `paypal.com` SDK to actually load and inject elements - not hermetic/reliable in CI. Not tested.
- **`AllowCobadgedCards` network preference on Stripe element options**: requires filling a real co-badged test card and inspecting Stripe Elements' internal options, which aren't exposed to the DOM. Not tested; the `EnableStripePaymentElement`-gated Stripe Payment Element render (a similar LD-flag-driven path) is tested via `harness.overrideFeatureFlag`, establishing the technique for a follow-up.
- **`stripe_confirmation_details` next action / 3DS challenge frame**: source inspection shows this next-action type is only wired up in `GooglePayForm.tsx`'s `ExpressCheckoutElement` path (used for both Apple Pay and Google Pay), calling `stripe.confirmPayment`. It is _not_ handled anywhere in the classic `CreditCardForm` flow or in `nextActionHandler.ts` itself. The Express Checkout button needs real Apple Pay/Google Pay device capability, unavailable in headless Chromium. `next-action.spec.ts` covers `done`/`redirect` (`navigate`/`tab`/`popup`/`do_nothing`) instead, all routed through the shared `nextActionHandler.ts` and reachable via the classic card flow.
- **`onCancel` "cancel affordance"**: only wired up in `PayPalForm.tsx` (fires from `PayPalButtons`' own `onCancel`), not the card flow. Testing it needs PayPal's real hosted button/popup flow - out of scope for tier 1 hermetic tests, consistent with the plan's own PayPal guidance in section 5.
- **Payment method deep-dive for paypal/affirm/apple_pay/google_pay/prompt_pay**: `methods.spec.ts` verifies rendering/selection for card, ebanking, and oxxo (which need no external network) at full depth; the wallet/BNPL methods are covered by the settings-driven visibility tests (filters, amount-gating, min/max) but not per-method field validation, matching the plan's own scope note that PayPal/Apple Pay/Google Pay should only be asserted as rendered/hidden, not driven through their wallet sheets.

### Gate

```
./psw paf                          # clean (payment-tokenization/demo drift reverted, not committed - pre-existing, unrelated)
npm run lint:check                 # 7 tasks, all pass
npm run knip                       # hints only, no errors (new e2e-tests types flagged same as pre-existing TokenizationHarnessEvent)
npm run test                       # 8 tasks, all pass (payment-sdk: 23 suites/188 tests/1 pre-existing skip)
npm run build                      # 8 tasks, all pass
npm run test:e2e                   # 5 tasks - 88 passed, 2 skipped (15-17s)
```

### Flake check

`npx playwright test --project=payment-sdk --repeat-each=3`: 108 passed, 0 failures.
`npx jest src/__tests__/payload-contract.spec.tsx` x3 runs: 4/4 passed each time.

One genuine flake found and fixed during this check: `card-stripe.spec.ts`'s error-reporting test read `errorRequests()` immediately after `bookNow()`, but `reportError()` is fire-and-forget in `CreditCardForm.tsx` (not awaited before `submit()` resolves) - added `expect.poll(...)` instead of an immediate read.

### Test-isolation note for the next Jest contract-test author

`packages/payment-sdk`'s bundle initializes several module-level singletons (`useDynamicRefs`'s `paymentFormRefMap`, the LaunchDarkly-backed feature flag manager). Running more than one full mount -> validate -> submit cycle against the same `require()`d dist in one Jest file is unreliable - only the _first_ mount's `onSubmit` fires reliably; later ones see a stale ref map entry and silently get 0 calls. `jest.resetModules()` + re-`require()` was tried and rejected: the test file's own `@testing-library/react` import is fixed at ES-module-load time, so a freshly-required bundle would pull a _different_ `react`/`react-dom` instance than the one actually doing the rendering - a latent "two React copies" bug that doesn't throw but silently breaks hooks/effects. The fix here: keep exactly one full-interaction test per Jest file (or per describe block, ordered first), and parametrize only read-only assertions (like the settings-request shape) across presets.

jsdom also needed two polyfills to mount the built bundle at all: `structuredClone` (used unconditionally in `buildCleanProps`) and `crypto.getRandomValues` (needed by `launchdarkly-js-client-sdk`'s context-key generation - without it, `FeatureFlagProvider` never reports ready and none of `PaymentElement`'s children ever render). Both are polyfilled at the top of `payload-contract.spec.tsx` only, not globally.

### Not done / for the next step

- Two PRs per plan section 13: this branch (`feat/PAYM-17589-e2e-tests`) is pushed but no PR opened yet - not requested for this step.
- No Jira comment posted, matching the precedent set in the "side package unit tests" status section above.

## Status - 2026-09-08 - step 9: pay-by-link E2E suite (section 9)

**Worktree:** `/Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests`
**Branch:** `feat/PAYM-17589-e2e-tests`
**Commit:** `cece012f`

### Spec count: 52 total (51 passing, 1 skipped)

| File                              | Tests  | Pass   | Skip  |
| --------------------------------- | ------ | ------ | ----- |
| load.spec.ts                      | 6      | 5      | 1     |
| status-gates.spec.ts              | 5      | 5      | 0     |
| terms.spec.ts                     | 4      | 4      | 0     |
| card-success.spec.ts              | 3      | 3      | 0     |
| declined-pending-expired.spec.ts  | 10     | 10     | 0     |
| errors.spec.ts                    | 7      | 7      | 0     |
| conv-fee-voucher.spec.ts          | 7      | 7      | 0     |
| flags.spec.ts                     | 3      | 3      | 0     |
| mobile.spec.ts                    | 3      | 3      | 0     |
| a11y.spec.ts                      | 3      | 3      | 0     |
| smoke.spec.ts (pre-existing)      | 1      | 1      | 0     |
| **Total pay-by-link**             | **52** | **51** | **1** |

Full `npm run test:e2e` (all 3 projects): 138 passed, 3 skipped (1 PBL mapping skip + 2 pre-existing tokenization skips).
Run time: 25.4s for all 5 turbo tasks (4 cached builds + e2e).

### Infrastructure created

- **`src/pages/PayByLinkApp.ts`** - page object with `routePblToMock(page, overrides?)`, `assertNoCloudbedsEscape()`, and `PayByLinkApp` class. The `overrides` parameter accepts a `Record<string, string>` mapping URL substrings to fixture JSON bodies, fulfilled directly inside the single PBL catch-all route handler. This was needed because separate `page.route()` calls for specific endpoints don't reliably intercept when a catch-all route for the same pattern exists (Playwright route registration order isn't respected between separate glob-pattern routes targeting the same request URL).
- **9 new fixture files** under `server/fixtures/pbl/`: `load.{processing,cancelled,convfee,pending-3ds,pending-oxxo,pending-redirect}.json`, `pay.{pending-3ds,pending-oxxo,redirect}.json`.
- **Updated fixtures**: `load.{paid,expired,cancelled}.json` added full property objects (all DTO-required fields); `load.pending.json` and `load.convfee.json` added `paymentElementApiKey`; `terms.json` fixed to use `toc` key matching `TocDto`.
- **Updated `mock-api.js`**: `/payment/PayByLink/pay` and `/v2/pay` now scenario-aware.
- **Updated `src/selectors.ts`**: PBL selectors expanded from 8 to 33 entries.

### Skipped tests (1) and why

- **`mapping call uses hash= parameter when __api_domain is absent`** (`load.spec.ts`) - Without `__api_domain` in localStorage, PBL calls the real mapping service at `api.cloudbeds-stage.com`, which is unreachable in a hermetic test. The mapping URL format (`hash=` for PBL vs `id=` for the SDK) is verified by the payment-sdk boot-settings suite.

### Axe disabled rules

`color-contrast` (Chakra UI theme), `aria-hidden-focus` (Stripe's internal `__PrivateStripeElement` inputs), `image-alt` (PBL property logo and icons without alt text). All are third-party or existing issues, not regressions.

### Card-success Stripe flow

The card-success tests fill real Stripe test-mode iframes (card number, expiry, CVC via `[data-elements-stable-field-name]` selectors), submit via the v3/pay endpoint, and navigate through processing to /completed. The `psdk-root` test ID doesn't render in PBL's build context (the PaymentElement component mounts but PBL's rsbuild resolution of `@cloudbeds/payment-sdk` may not include the test ID changes from step 6). Tests wait for the Stripe iframe instead.

### Feature flag observation

`PayByLinkFrontErrorLogging` resolves to `true` in the hermetic test environment despite not being in `featureFlagDefaults`. The LD mock returns `{}` from evalx, and the SDK's bootstrap/ready flow makes `useFeatureFlag` resolve `true` for unrecognized flags. The "flag disabled" test explicitly sets `window.__PBL_ENABLE_ERROR_LOGGING__ = false` to test the off path.

### Gate

```
./psw paf                          # clean
npm run lint:check                 # 7 tasks, all pass
npm run knip                       # hints only, no errors
npm run test:e2e                   # 5 tasks - 138 passed, 3 skipped (25.4s)
```

### Flake check

`npx playwright test --project=pay-by-link --repeat-each=2`: 102 passed, 2 skipped, 0 failures.

## Status - 2026-09-08 - step 10/12: CI job, tier 2 staging, docs, PR 1

**Worktree:** `/Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests`
**Branch:** `feat/PAYM-17589-e2e-tests`
**PR:** https://github.com/cloudbeds/payment-sdk-workspaces/pull/492
**CI run:** https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291706536 (all checks pass except pre-existing CodeQL config issue)

### Commits

- `853cd62b` `ci: run Playwright e2e suites as a separate job`
- `2784d995` `feat(e2e): staging tier runner and workflow_dispatch job`
- `a6d44cd0` `docs(e2e): README and repo docs`
- `249a71ec` `fix(e2e): allowlist CORS errors in console guard for CI`

### CI results

| Job | Status | Time | Run URL |
| --- | ------ | ---- | ------- |
| E2E tests | pass | 4m45s | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291706536/job/102279456631 |
| Build Packages | pass | 2m9s | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291706536/job/102279456628 |
| Run tests (current) | pass | 2m33s | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291706536/job/102279456698 |
| Run tests (lts/*) | pass | 2m37s | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291706536/job/102279456420 |
| Lint all packages | pass | 1m19s | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291706536/job/102279456641 |
| Validate commit messages | pass | 15s | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291706536/job/102279456581 |
| Analyze (actions) | pass | 50s | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291703352/job/102279450066 |
| Analyze (javascript-typescript) | pass | 1m43s | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34291703352/job/102279450404 |
| CodeQL | fail | 4s | Pre-existing; not related to this PR |

### Spec counts per project

| Project | Pass | Skip | Total |
| ------- | ---- | ---- | ----- |
| tokenization | 51 | 2 | 53 |
| payment-sdk (Playwright) | 36 | 0 | 36 |
| payment-sdk (Jest contract) | 4 | 0 | 4 |
| pay-by-link | 51 | 1 | 52 |
| **Total** | **142** | **3** | **145** |

### Done (section 12 - CI)

- `e2e` job added to `.github/workflows/on-push-or-pull-request-to-main.yml` as its own job with same setup as `tests` plus rspack binding install and `npx playwright install --with-deps chromium`. `npm run test:e2e` runs the suite. `actions/upload-artifact` uploads `playwright-report` and `test-results` on failure with 7-day retention. `E2E_STRIPE_PK` from `vars`.
- `.gitignore` updated with `packages/e2e-tests/playwright-report`, `test-results`, `harness/dist`.

### Done (section 10 - tier 2)

- `playwright.config.ts`: `E2E_TARGET=stage` adds a `stage` project with Chromium args `--disable-web-security --disable-features=IsolateOrigins,site-per-process`, starts mock server (for harness pages) but not PBL preview server (PBL navigates to staging).
- `src/stage-fixtures.ts`: lightweight fixture with only the frontError guard (`routeThirdParties` disabled).
- `tests/stage/pbl-stage.spec.ts`: load, card success (Adyen test card 4111), declined (4000...0002). Tagged `@stage`.
- `tests/stage/sdk-stage.spec.ts`: boots with live staging settings, card success (Stripe 4242), 3DS challenge (4000 0025 0000 3155). Tagged `@stage`.
- `tests/stage/tokenization-stage.spec.ts`: loads real TokenEx test iframe, validate returns valid, tokenize returns token. Tagged `@stage`.
- `packages/e2e-tests/scripts/e2e-create-pbl.sh`: accepts a PBL hash, writes `E2E_PBL_HASH` to `.env`.
- `.github/workflows/e2e-stage.yml`: `workflow_dispatch` with `property_id` (default 177070) and `pbl_hash` inputs.
- `.env.example` updated with `E2E_STAGE_PBL_BASE`.

### Done (docs)

- `packages/e2e-tests/README.md` rewritten: tier 1 and tier 2 run instructions, architecture, harness preset guide, scenario fixture guide, TokenEx shim limits, port map.
- Root `README.md`: "E2E tests" section with commands and link to package README.
- `CLAUDE.md`: "E2E tests" subsection under Testing with link to package README.

### CI round 1 failure and fix

The `e2e` job failed on the first push: `boot-settings.spec.ts`'s mapping-fallback test produced a CORS `console.error` from the SDK's error-reporting call to `hotels.cloudbeds-stage.com`. This error appears in Linux headless Chromium (CI) but not macOS Chromium (local) because the error reporter fires a cross-origin XHR that Linux Chromium logs as a CORS violation. Fixed by adding `Access to XMLHttpRequest` and `blocked by CORS policy` to the console guard allowlist (commit `249a71ec`). Round 2 passed on the first attempt.

## Status - 2026-09-08 - step 11: tier 2 attempt, Jira comment, final verification

**e2e worktree:** `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests`, branch `feat/PAYM-17589-e2e-tests`, head `8e9f1b20` (pushed)
**unit worktree:** `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-side-package-unit-tests`, branch `test/PAYM-17589-side-package-unit-tests`, head `5202fbd1` (pushed)
**Jira comment:** https://cloudbeds.atlassian.net/browse/PAYM-17589?focusedCommentId=529396 (ticket status not changed)

### 1. PR re-verification (`gh pr view`, run time)

| PR | Branch | State | Mergeable | Checks at start of step |
| --- | --- | --- | --- | --- |
| [#491](https://github.com/cloudbeds/payment-sdk-workspaces/pull/491) | `test/PAYM-17589-side-package-unit-tests` -> `main` | OPEN, review required | MERGEABLE | 8/8 pass |
| [#492](https://github.com/cloudbeds/payment-sdk-workspaces/pull/492) | `feat/PAYM-17589-e2e-tests` -> `main` | OPEN, no review yet | MERGEABLE | 8/9 pass, **CodeQL fail** |

**Correction to the step 10/12 status above:** the CodeQL failure on PR 492 was not pre-existing. The check reported "16 new alerts including 14 high severity" in code added by the PR:

- 12 x `js/incomplete-url-substring-sanitization` (high): `url.includes('cloudbeds.com')`-style host checks in `PayByLinkApp.ts`, `card-success.spec.ts`, `boot-settings.spec.ts`, `load-config.spec.ts`
- 2 x `js/path-injection` (high): `serveStatic` in `server/mock-api.js` joined request paths onto disk paths without confining them
- 2 x `actions/missing-workflow-permissions` (medium): the new `e2e` job and the `e2e-stage` workflow had no `permissions` block

Fixed in commit `a66e9d35` (`fix(e2e): PAYM-17589 resolve CodeQL alerts in e2e tests and workflows`), test and CI code only, no product code:

- New `packages/e2e-tests/src/urlHosts.ts`: `hostOf`, `isHost`, `isCloudbedsHost`, `isLocalhost`, `cloudbedsEscapes`, all based on `new URL(u).hostname`. The four files now use these; `card-success.spec.ts` reuses `assertNoCloudbedsEscape`.
- `mock-api.js`: `serveStatic(root, rel, res)` with `resolveWithin(root, rel)` that normalises and rejects anything outside `root` (403). Fixed paths use `HARNESS_DIST` / `PACKAGES_DIR` constants.
- Both workflow jobs: `permissions: contents: read`.

CodeQL on the new head: **pass** on both PRs (PR 492 run 34292742064, PR 491 run 34292747573).

### 2. Tier 2 skipped: no staging session

PinchTab opened `https://hotels.cloudbeds-stage.com/connect/177070#/dashboard`; the page redirected to `signin.cloudbeds-stage.com/oauth2/.../authorize` (Okta "Sign In" form). No dashboard rendered, so steps 3 (create PBL, `E2E_TARGET=stage`) were not run. The `@stage` specs (`tests/stage/{pbl,sdk,tokenization}-stage.spec.ts`) have still never been executed.

Also found: `packages/e2e-tests/scripts/e2e-create-pbl.sh` takes a PBL hash as its only argument and writes it to `.env`. It does not call `./cb create-pbl` itself, so the command in this step's task (`--property-id 177070 --amount 25 --email ...`) would have printed the usage message. Left as is; noted for the human list.

### 3. Jira

Comment 529396 posted on PAYM-17589 via `.claude/skills/jira-comment/scripts/jira-post-comment.sh` (REST API, `.env` credentials): both PR links, spec counts per surface (53 / 36 + 4 Jest / 52, total 145, 142 pass, 3 skips), coverage for the three side packages, tier 2 skip reason, plan doc path. Ticket status untouched.

### 4. Final verification, e2e worktree (one Bash call, exit 0)

```
git status --porcelain           # clean
git log --oneline origin/main..HEAD   # 13 commits at start (b0ecda31 .. 249a71ec), 15 after this step
./psw paf                        # reformatted packages/payment-tokenization/demo/{A11yWidget,App,contrastAudit}.ts(x)
npm run lint:check               # 7 tasks, all pass
npm run knip                     # hints only, no errors
npm run test                     # 8 tasks, all pass
                                 #   pay-by-link 38, payment-tokenization 198 (784 skipped, [CRITICAL]-only default),
                                 #   ffm 14, frontend-logger 11, payment-sdk 188 (1 skipped), card-reader 63,
                                 #   react-native 2, webcomponent 1 (+3 Playwright)
npm run build                    # 8 tasks, all pass
npm run test:e2e                 # 5 tasks - 138 passed, 3 skipped (28.4s)
```

`./psw paf` changed the three demo files that earlier steps had been reverting as pre-existing drift. Per this step's instruction they are now committed: `8e9f1b20` on the e2e branch and `5202fbd1` on the unit branch (`style(pt): PAYM-17589 run prettier on the demo files`). Both trees clean after commit; both pushed; local heads equal origin.

Extra check because the turbo lint task was fully cached and `packages/e2e-tests` has no lint script of its own: `npx eslint` and `npx prettier --check` on every file changed in this step are clean (import order in `PayByLinkApp.ts` adjusted to the root config's "type imports last" rule). The e2e package as a whole still has 38 pre-existing eslint errors under the root config (`no-underscore-dangle` on `__E2E__`/`__dev__`, `no-await-in-loop`, unused imports); it is not part of the `lint:check` pipeline, so this is not a gate.

### 5. Final verification, unit worktree (one Bash call, exit 0)

```
git status --porcelain           # clean
git log --oneline origin/main..HEAD   # 7 commits (bb89dbc0 head), 8 after the prettier commit
./psw paf                        # same three demo files reformatted, committed as 5202fbd1
frontend-logger  test:ci         # 43 passed,  100 / 100 / 100 / 100 (stmts/branch/funcs/lines)
card-reader      test:ci         # 176 passed, 98.77 / 97.1 / 100 / 98.54 (threshold 95)
ffm              test:ci         # 100 passed, 100 / 100 / 100 / 100
npm run lint:check               # 7 tasks, all pass
```

### 6. CI after this step's pushes

| PR | Run | Result |
| --- | --- | --- |
| #492 | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34292742064 | 9/9 pass: E2E tests 4m53s, Build 2m10s, Lint 1m20s, tests 2m42s / 2m33s, commitlint, CodeQL + both Analyze jobs |
| #491 | https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/34292747573 | 8/8 pass: Build 2m12s, Lint 1m22s, tests 2m35s / 2m33s, commitlint, CodeQL + both Analyze jobs |

### What is left for a human

- Review and merge PR #492 (E2E) and PR #491 (unit tests). #491 is independent; #492 carries three small product fixes in `payment-tokenization` (`onAuthExpired`, `validateOnBlur`, testid) and three in `payment-sdk` (PAYM-17463 per-env mapping fallback, `CreditCardForm.submit` promise resolution, `BankForm.submit` return and `paymentMethod`) that deserve a product-owner look, see steps 7 and 8 above.
- Run tier 2 once: log into staging in Chrome, `./cb create-pbl --property-id 177070`, pass the hash to `packages/e2e-tests/scripts/e2e-create-pbl.sh <hash>`, then `E2E_TARGET=stage npm run test:e2e:stage -- --grep @stage` from the repo root. Decide whether the helper script should call `./cb create-pbl` itself.
- Decide on the out-of-scope findings in section 15: `payment-tokenization`'s default `test` script runs only `[CRITICAL]` cases (198 of 982 tests ran in this gate, CI does the same); `pay-by-link` has no `test:ci` and 14 renamed-off specs; `payment-sdk` has no unit tests for `PaymentElement.tsx`, the registry, `nextActionHandler.ts`, or the queries; `miragejs` is unused in PBL.
- Decide whether `packages/e2e-tests` should get its own `lint`/`lint:check` script and join the turbo lint pipeline (38 pre-existing eslint errors under the root config today).
- The `labels` prop type mismatch in `payment-sdk` (flat `Partial<EngTranslations>` in the type, locale-keyed object at runtime) flagged in step 8 is still open.

## Status - 2026-09-08 - review pass on PR 492 (E2E only)

**Worktree:** `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-tests`, branch `feat/PAYM-17589-e2e-tests`
**Review doc:** `docs/tickets/paym/paym-17589-e2e-review-and-improvements.md` (gaps, changes, test plan for the suite)

### Done

- Merged `origin/main` (12 commits: isCfar forwarding, PBL branding removal). Clean merge, suite green after.
- Unblocked finding fixed: `e2e-create-pbl.sh` no longer uses BSD-only `sed -i ''`; it also accepts a full link and has a `--create` mode wrapping `./cb create-pbl`.
- payment-sdk suite grew from 36 to 72 Playwright tests: every registry method has a submit round trip that can run headless (ebanking, prompt_pay, oxxo, affirm, card via TokenEx, PayPal through a new shim), wallets are listed and show their unavailable copy, and the BEng scenarios from the review doc are pinned (LaunchDarkly env per `env` prop, Stripe Payment Element gate matrix incl. amount 0, flag flip both ways, BEng theme, POST redirects, `onSubmit` returning `undefined`, submit with nothing selected, remount then submit, amount 0 card on file, locale-keyed `labels`, guest `address1` and country `00` rules, QA DOM contract, host pre-injected Stripe.js).
- Tokenization: `lang` asserts the Spanish label; all six `env` values table-driven against `ApiHosts`.
- Pay-by-link: mapping `?hash=` test un-skipped plus a mapping-failure fallback test; V3 flag off uses the legacy `pay` endpoint; `frontError` interception proven through a per-page local-answer registry; smoke spec uses the page object.
- Stage specs rewritten so they can run: real harness API (`bookNow`, `.name`), per-field Stripe frames, processor detection for PBL (Stripe iframes vs Adyen inputs), `E2E_STAGE_SDK_API_KEY` and `E2E_STAGE_API_TOKEN` inputs with skip reasons. Workflow and `.env.example` updated.
- Infra: `settings.wallets/paypal/tokenex.json` fixtures, `server/paypal-shim.js`, `thirdPartyHits` fixture, LaunchDarkly stream/goals stubbed (they used to reach real LD), `x-e2e-mock` marker header on every local response, `mockApi.setScenario` used instead of eleven copied route blocks, dead `harness/payment-sdk/index.html` removed, `lint`/`lint:check` scripts with a package eslint config (0 errors, was 55) and turbo tasks, tsconfig `paths` for the deep imports.
- README rewritten with a per-suite coverage table, shim limits, stage prerequisites.

### Counts

| Project | Before | After |
| --- | --- | --- |
| tokenization | 53 (51 pass, 2 skip) | 58 (56 pass, 2 skip) |
| payment-sdk | 36 | 72 |
| pay-by-link | 52 (51 pass, 1 skip) | 54 (54 pass, 0 skip) |
| **Total tier 1** | 141 (138 pass, 3 skip) | 184 (182 pass, 2 skip) |

`--repeat-each=2` on payment-sdk: 144 passed, 0 flakes.

### Not done

- Tier 2 still not executed (needs staging session, PBL hash, Stripe property key, MFD API token). See review doc section 5.2.
- Product findings recorded, not changed: classic card flow cannot handle `stripe_confirmation_details`; `AllowCobadgedCards` never evaluated; `labels` for `cn`/`ua`/`vn` dropped; `OxxoForm` ignores `redirectAction`.

## Status - 2026-09-09 - review follow-ups on PR 492

**Head:** `f4ecc2df` on `feat/PAYM-17589-e2e-tests` (6 commits on top of `907c40f9`).
**Review doc:** section 4, item 11 in `docs/tickets/paym/paym-17589-e2e-review-and-improvements.md`.

### Done

- The three open notes from the `cb:review` pass (review `pullrequestreview-5149857801`) are fixed and answered inline:
  - `consoleGuard` base allowlist narrowed (no error-boundary prefix, bare `404`, or `SecurityError`); `consoleErrorAllowlist` option added for specs that crash on purpose. No spec needs it today. (`aeb8dfb6`)
  - Card reader "focuses secure input after 700ms" uses `expect.poll` for the after-delay check. (`774ae10e`)
  - `E2E_STRIPE_PK` removed from both workflows and `.env.example`; README says where the fixed key lives. (`9ce79ce0`)
- `PaymentSdkHarness.stripeCardNumberInput` replaces the `#card-number iframe` count assertions in `boot-settings.spec.ts` and `sdk-stage.spec.ts`. Stripe sometimes adds an "Autofill with Link" iframe to that container; the count failed once in a full local run. (`000eb999`)
- `000eb999` left an empty `env:` under the E2E step in the PR workflow, which made the whole workflow file invalid (run 34315911186 failed with no jobs). Fixed in `183fde93`.
- Greptile re-reviewed `000eb999` and raised one P1 on the earlier `useGateway` ref fix: the ref was written from a passive effect, so a 401 that settled between commit and effect flush could still read the old `onAuthExpired`. Now written from `useLayoutEffect`. `useGateway.spec.ts` 18/18. (`f4ecc2df`)
- Local gates on the head: `./psw paf` clean, `npm run lint:check` clean, tier 1 `--repeat-each=2` 364 passed / 4 skipped, 0 failed.
- CI on `f4ecc2df`: all 9 checks green (run 34316648473: Build, Lint, tests x2, E2E, commitlint, CodeQL + 2 Analyze). No open CodeQL alerts. Jira comment 529396 updated with the 184 / 182 / 2 counts and a link to the review doc.

### Counts

Unchanged: 184 tier 1 (182 pass, 2 documented skips), ~37 s single pass locally.

### Not done

- Tier 2 (staging) still never executed. Needs a logged-in staging Chrome session, a PBL hash from `e2e-create-pbl.sh --create`, `E2E_STAGE_SDK_API_KEY`, and `E2E_STAGE_API_TOKEN`.
- Product findings from the review doc (section 3.6) are recorded only; none changed in this PR.

## Status - 2026-09-09 - tier 2 (staging) executed, evidence on PAYM-17589

**Head:** `f4ecc2df` unchanged (PR 492 re-checked: 10/10 checks green, no new reviewer comments). Branch not touched.
**Jira:** results comment with one screenshot per scenario, LD flag state and the Playwright report zip posted on PAYM-17589: https://cloudbeds.atlassian.net/browse/PAYM-17589?focusedCommentId=529667 (attachments 204670-204677). Ticket left "In Progress".

### How the inputs were obtained

- `E2E_STAGE_SDK_API_KEY` is the property's `payment_hash` from BEng's public `POST /booking/property_info` (`property_code=QuHmMz` for 177070). It is the same value BEng passes as `apiKey`; verified with a direct `POST /payment/PaymentElement/v2/settings` (success, stripe platform). Not the Stripe publishable key, though 177070's `publishable_key` equals the tier 1 fixture constant.
- `E2E_STAGE_API_TOKEN` is `window.getAccessToken()` from a logged-in MFD staging tab (Okta JWT, ~8 h life). Local `.env` only.
- PBLs created with `./cb create-pbl` on 177070 (needs a logged-in MFD tab). `E2E_STAGE_PT_PROPERTY_ID=923344` (dLocal -> TokenEx path; 177070 routes to Stripe).
- Live PBL host is `pay-by-link.cloudbeds-stage.com`; the `.env.example`/spec default `paylink.cloudbeds-stage.com` does not resolve. Overridden in `.env`.
- A stale `mock-api.js` from the deleted worktree was still on port 3105 and served 404 for the harness pages; check `lsof -nP -iTCP:3105 -sTCP:LISTEN` before a stage run.

### Results (real LD state, no overrides)

| Spec | Result | Reason |
| --- | --- | --- |
| pbl loads | PASS | |
| pbl card success | FAIL in full run, PASS `--workers=1` | Two workers paid the same link at once; v3/pay 500 for one. Serial: `status successful`. Suite gap: PBL stage tests share one link and run in parallel locally. |
| pbl declined | FAIL (product finding) | v3/pay `success:true, data.status "failed", error_message "Your card was declined."`; `postSubmitCardV3` -> `handlePaymentError` reads only `statusMessage`, guest sees the generic error, `/declined` never renders. Tier 1 fixture models decline as `success:false`. |
| sdk x3 | FAIL | SPE flag ON for 177070 -> Payment Element accordion, no classic `#card-number` iframe. On 883351 (SPE off) the classic accordion has Card/Apple Pay/Google Pay with nothing selected; the spec assumes card-only. |
| tokenization x3 | FAIL | `tokenex/authentication_key` -> 403 "Invalid CORS request" for origin `http://localhost:3105`; 200 for a Cloudbeds origin. Local harness cannot get a TokenEx key from staging. |

### Not done

- Post-release BEng check (LD stream/evalx uses the stage-ga client id; SPE renders on a staging BEng property).
- Suite follow-ups from tier 2, not changed in PR 492: serialize or per-test PBL links in `pbl-stage.spec.ts`; SPE-aware or card-only `sdk-stage.spec.ts`; tokenization stage spec needs a Cloudbeds-origin host; fix the default PBL host; PBL v3 decline handling and the matching fixture.

## Status - 2026-09-15 - chain step 1: re-verified PR 492/493 state

Confirmed the handoff `tmp/handoffs/paym-17589-pr492-state-2026-09-15.md` (sections 1 and 2) against
live state: no change from what it recorded. Heads unchanged (492 `24bb2e18`, 493 `0259a368`), both
`MERGEABLE`/`BLOCKED` with no review decision, `main` still `ahead_by 0`. Checks 11/11 pass on 492,
9/9 on 493. Review threads: 3 unresolved on 492 (`e2e-create-pbl.sh`, `fixtures.ts`,
`card-reader.spec.ts`), 2 unresolved on 493 (both on `useGateway.ts`) - same files as recorded.
Jira PAYM-17589 still "In Progress" with 2 comments; PAYM-17620 and PAYM-17621 both "In Review";
no ticket found yet for the swallowed SDK field-level errors bug. Added a one-line
"re-verified, no change" note to the top of handoff section 1. Did not read the PR diff, merge
anything, or transition the ticket. Next step can proceed straight to the artifact using the
handoff as-is.

## Status - 2026-09-15 - chain step 2: published the test-doc artifact

**Artifact:** https://claude.ai/code/artifact/6216ec77-4e55-4262-8142-e44091d2c16c

### What was written

`docs/tickets/paym/paym-17589-pr492-test-doc.html` (new, ~104 KB), published as a private artifact
with favicon 🧾 and the description "Coverage list, PR 492 and 493 state, and the manual staging
plan for the payment SDK end-to-end suites." Built to the design plan in handoff section 6:
IBM Plex Serif/Sans/Mono from Google Fonts, teal accent on an off-white ground with a full dark
palette (bare `:root` tokens, redefined under `@media (prefers-color-scheme: dark)` guarded
`:root:not([data-theme="light"])` and again under `:root[data-theme="dark"]`), sticky contents rail
on wide screens, every table in an `overflow-x: auto` wrapper, no em dashes.

Content carried over from `paym-17589-manual-test-plan.md` sections 1 to 6 in full: all 170
coverage rows with their BE-xx / PBL-xx / MFD-xx refs, the eighteen per-surface gap questions, the
five PR 493 behaviour changes, the manual plan with Where / How to force / Expected / Evidence on
every check, the eleven known open bugs, the post-release BEng check and the Jira evidence
template. Section 7 (the spec appendix) is folded into a collapsed `<details>` at the end, in
condensed form. The opening block is the live state and the numbered "still needed" list from
handoff sections 1 and 2, dated, saying plainly that nothing more is needed in the code to merge.

Ticket references updated against the previous doc: open bug 1 (PBL decline) now cites PAYM-17620
(In Review); the MFD adoption of `onAuthExpired` cites PAYM-17621 (In Review); open bug 2 (PBL
swallows SDK field-level errors) is marked "no ticket yet" in three places, matching step 1's
Jira search.

Counts stated on the page: Booking Engine 81 checks, Pay by Link 57, MFD card entry 68, 206
automated in total; 182 Playwright tests pass with 2 documented skips; 9 staging tests; 13 new
Jest cases.

The manual plan's 21 checkboxes are real inputs. Their state is kept per viewer in `localStorage`
under `paym17589.ticks.v1`, every read and write wrapped in try/catch, with a live "n of 21 ticked"
counter and a "Clear ticks" button. The page renders correctly with no stored state.

### Verified

- PR heads re-checked live with `gh pr view` at run time and stated on the page: **492 at
  `24bb2e18`**, **493 at `0259a368`**. No change from what step 1 recorded.
- No em dashes in the file (`grep -c` returns 0).
- The rendered page could not be inspected: PinchTab's Chrome profile is not signed in to
  claude.ai, so the artifact URL served the sign-in page. The one allowed look was spent on that
  attempt and not retried; nothing was republished after the first publish.

### Left for Andrew

1. Approve 493, then 492; merge in that order.
2. Resolve the five review threads (3 on 492, 2 on 493).
3. File the ticket for open bug 2 (PBL swallows SDK field-level errors, `Form.tsx:520-532`).
4. After merge: publish both packages by hand, bump the BEng lockfile, release PBL, then work the
   manual plan and the post-release BEng check, reporting "released" and "verified" separately.
5. Open the artifact once signed in and confirm it renders as intended; it can be shared from the
   page's share menu.

Nothing was merged, no ticket transitioned, nothing posted to Slack or Jira, no LaunchDarkly write.

## Status - 2026-09-15 - chain step 3: verified artifact, wrote Jira handoff, committed

Confirmed `docs/tickets/paym/paym-17589-pr492-test-doc.html` exists, contains `PAYM-17589 Test Plan`,
and has zero em dashes - no edit needed. Wrote
`tmp/handoffs/paym-17589-still-needed-2026-09-15.md`: the "still needed" list from handoff section 2
in Jira wiki markup, artifact URL first, PAYM-17620 and PAYM-17621 linked. Not posted anywhere;
left for Andrew to decide. Staged and committed exactly the three named files in ai-workspace
(this workspace root, no worktree): the chain prompt file, the test-doc HTML, and this plan doc.
Nothing under `repos/` staged. Did not merge, transition the ticket, or post anywhere.
