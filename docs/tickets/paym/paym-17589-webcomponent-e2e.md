# PAYM-17589: web component E2E coverage in the shared suite

Design only. No code in this doc is written yet. Step 2 implements it on
`test/PAYM-17589-e2e-webcomponent`.

The shared `packages/e2e-tests` suite covers `payment-sdk`, `payment-tokenization`
and `pay-by-link`. It does not cover `payment-element-webcomponent` at all. This
plan adds a fourth Playwright project that drives the built
`<cloudbeds-payment-element>` custom element the way a CDN consumer does.

## 0. Gap confirmed and PR state

Grepped `packages/e2e-tests/` on `origin/feat/PAYM-17589-e2e-tests`
(`60de51ab`) for `webcomponent`, `web-component` and `cloudbeds-payment-element`.
One hit: `server/mock-api.js:296`, the `.woff`/`.woff2` route that reads fonts
out of `packages/payment-element-webcomponent/dist`. No project, harness, page
object or spec. The README ports table has two rows about the package
(`README.md:147` "3001 (reserved) Web component test page",
`README.md:148` "3005 Web component server"). Nothing else.

`harness/payment-sdk/index.html`, called out as dead in
`docs/tickets/paym/paym-17589-e2e-review-and-improvements.md` section 3.5, is
already gone: `git ls-tree origin/feat/PAYM-17589-e2e-tests packages/e2e-tests/harness/`
lists only the six live files. Nothing to delete and nothing to reuse from it.

PR 498 (`fix/PAYM-17589-e2e-pbl-port-and-spe-flake`, the PBL port 3106 fix) is
**MERGED**, `mergedAt 2026-09-16T09:50:17Z`, base `feat/PAYM-17589-e2e-tests`.
Its three commits are on the feat branch head. Section H below takes the merged
branch.

## 1. The two facts that change the design

### The built bundle is SDK 5.x source, not published 4.14.0

The step brief assumed the standalone bundle carries the published
`@cloudbeds/payment-sdk@4.14.0` from the package's own `node_modules`. It does
not. `script/build-all/webpack/webpack.base.js:46` sets
`paymentSdkSrc = <monorepo>/packages/payment-sdk/src` and `:63` aliases
`'@cloudbeds/payment-sdk'` to it, for every one of the three builds
(standalone, cjs, esm) since they all `merge(baseConfig, ...)`. The built
`dist/cloudbeds-payment-element.min.js` contains the string `"5.11.0"` from the
build-info define, and `packages/payment-sdk/package.json` is 5.11.0 while
`packages/payment-element-webcomponent/node_modules/@cloudbeds/payment-sdk` is
4.14.0.

So `"@cloudbeds/payment-sdk": "^4.11.2"`
(`packages/payment-element-webcomponent/package.json:81`) only reaches Jest and
TypeScript. The bundle is 5.x. That is good news:

- No version-skew risk between the web component project and the existing
  `payment-sdk` project.
- `src/selectors.ts:11` re-exports `SDK_TEST_IDS` from
  `@cloudbeds/payment-sdk/testIds`, which tsconfig `paths` resolves to the same
  5.x source, so `psdk-root` and friends are valid selectors against the
  web component's rendered output.
- The mock server's existing `settings.*` fixtures already match what this SDK
  version asks for.

Still do not bump `^4.11.2` as part of this work. Nothing here needs it.

### r2wc's attribute transforms do not match what the wrapper expects

`createWebComponent.ts:16-20` hands `PAYMENT_ELEMENT_PROPS_CONFIG` to
`@r2wc/react-to-web-component@2.1.0`. r2wc parses each attribute by its
declared type before React sees it (`@r2wc/core/src/core.ts:103-132` at
construction, `:158-173` on later changes). Three consequences, all of which
turn into assertions below.

1. **`json` attributes are parsed twice and always lose.** r2wc's json
   transform is a bare `JSON.parse` (`@r2wc/core/src/transforms/json.ts`), so
   `guest` and `theme` reach the wrapper as objects. The wrapper then runs its
   own `parseJSON` on them (`PaymentElementWrapper.tsx:17-27`, used at `:36`
   and `:49`), which does `JSON.parse(object)` - that stringifies to
   `"[object Object]"` and throws, the `catch` swallows it, and the default
   wins. Net effect: `guest` from an attribute is always `emptyGuest`
   (`:10`) and `theme` is always `{}`.
2. **Malformed `json` throws out of the element constructor.** r2wc's
   `JSON.parse` is unguarded in both `core.ts:130` and `core.ts:169`, so
   `guest='{broken'` raises during custom element upgrade, which the browser
   reports as a `pageerror`. It is not a clean fallback.
3. **`boolean` attributes come through as real booleans, and
   `scoped-css="false"` therefore does nothing.** r2wc's boolean parse is
   `/^[ty1-9]/i.test(value)` (`transforms/boolean.ts`), so `scoped-css="false"`
   is `false` and `is-cfar=""` is also `false`. The wrapper then compares
   against a *string*: `scopedCss: props.scopedCss !== 'false'`
   (`PaymentElementWrapper.tsx:48`). `false !== 'false'` is true, so
   `scopedCss` is always `true` and style scoping can never be turned off from
   an attribute. `parseBooleanAttribute` (`src/utils/parseAttribute.ts:7-9`)
   handles `isCfar` correctly for real booleans, but its `value === ''` branch
   is unreachable from an attribute for the same reason.

Also note `function`-typed attributes are resolved as **global names**:
`transforms/function.ts` does `window[value]` and binds it. So `on-render="fn"`
only works if `window.fn` exists. Setting the *property* takes a different path
(`core.ts:194-216`): the setter stores the real function, then `stringify` writes
`fn.name` to the attribute, and `attributeChangedCallback` re-parses that name
globally. For a non-global named function the property assignment still wins
because the wrapper reads `props.onRender` first (`PaymentElementWrapper.tsx:52`),
which the setter populated; the attribute round-trip only clobbers the separate
`'on-render'` prop slot. This is exactly why `tests/integration/test-page.html:73`
works with a closure-scoped `onRender`.

These are product findings, not test bugs. The specs below assert the behaviour
as it is and name the row, so the doc and the tests agree. Fixing any of them is
separate product work.

## 2. Sources read, with line numbers

### ai-workspace

| Doc | What it settled |
| --- | --- |
| `paym-17589-psw-e2e-and-unit-test-plan.md:31` | The web component was the only package with E2E before this work: Playwright, `tests/integration/`, `test-server.js` on 3005 |
| same, `:38-49` (section 3) | Its `test-server.js` mock payloads were the seed for the shared mock server |
| same, `:134` | `@cloudbeds/psw-e2e-tests#test:e2e` turbo deps |
| same, `:136` | Ports 3001, 3003, 3005 belong to the web component package; 8090 to the tokenization demo |
| same, `:489` | Confirms `payment-element-webcomponent#build` was added to the turbo deps |
| same, `:493` | The package's own `playwright.config.ts` baseURL was fixed 3001 to 3005 |
| same, `:516-522` | Ports in use: 3105 mock API, 3000 PBL preview (now 3106), 3005 web component "not used by e2e" |
| `paym-17589-e2e-review-and-improvements.md` section 3.5 | `harness/payment-sdk/index.html` dead; already deleted on the branch |
| `tmp/handoffs/paym-17589-workflow-coverage-summary-2026-09-15.md` | 17 web component paths, 8 uncovered: W-PEW-03, 05, 06, 10, 11, 13, 15, 16 |
| `paym-17589-pr492-test-doc.html` | The W-PEW rows and manual section G, tabulated below |

Verified live against `turbo.json:90-98`: `@cloudbeds/psw-e2e-tests#test:e2e`
depends on `@cloudbeds/payment-element-webcomponent#build`, `cache: false`. So
the standalone bundle is always freshly built before the suite runs and **no new
build step is needed**.

### W-PEW rows, current status, manual G reference

| Row | Title | Status today | G |
| --- | --- | --- | --- |
| W-PEW-01 | Render callback hands back validate and submit | automated (PEW-01) | - |
| W-PEW-02 | Callbacks by attribute in either naming form, or as a property | partial, only the property form of render | G2 |
| W-PEW-03 | The component always tells the SDK the payment is done | uncovered | G8 |
| W-PEW-04 | `guest` missing or invalid | partial, fallbacks not driven | G3 |
| W-PEW-05 | The cancel-for-any-reason attribute | uncovered | G5 |
| W-PEW-06 | The CSP nonce attribute | uncovered | G6 |
| W-PEW-07 | Style scoping turned off | partial, the off value is never set | G7 |
| W-PEW-08 | Choosing how a redirect opens | not applicable, commented-out TODO | - |
| W-PEW-09 | `theme` or `labels` missing or malformed | partial | G3 |
| W-PEW-10 | Narrowing the method list by attribute | uncovered | G4 |
| W-PEW-11 | Changing an attribute after mount | uncovered | G9 |
| W-PEW-12 | The single-file bundle registers itself from a plain script tag | automated (PEW-12) | - |
| W-PEW-13 | The module import deliberately does not register itself | uncovered | G11 |
| W-PEW-14 | The package's own test page boots against mocked endpoints | automated (PEW-14) | - |
| W-PEW-15 | The bundled demo points itself at its own mock backend | uncovered | G10 |
| W-PEW-16 | Someone follows the demo link in the package metadata | uncovered (404 today) | G10 |
| W-PEW-17 | An external site reads the published attribute docs | not applicable, docs defect | - |

Totals match the brief: 3 automated, 4 partial, 8 uncovered, 2 not applicable.

### Shared suite

- `playwright.config.ts:11` `MOCK_API_PORT = 3105`; `:16` `PBL_PORT` defaults to
  3106; `:36-82` the three projects plus the conditional `stage` one; `:61` the
  `consoleErrorAllowlist` precedent on the `pay-by-link` project; `:84-102` the
  `webServer` array (mock API always, PBL preview unless `E2E_TARGET=stage`).
- `server/mock-api.js:24-27` `resolveScenario` reads `x-e2e-scenario` then
  `?scenario=`; `:40-114` the endpoint table; `:116-117` `HARNESS_DIST` and
  `PACKAGES_DIR`; `:123-130` `resolveWithin` path confinement; `:136-167`
  `serveStatic` with its mime map (`.html`, `.js`, `.woff2`, ...); `:198-208`
  `/__e2e/info`; `:251-268` the three harness page routes; `:271-274` `/static/`;
  `:277-291` the two `/bundles/` routes; `:294-303` the font route that already
  points at the web component's `dist`.
- `src/fixtures.ts:10` `MOCK_API_URL`; `:82-123` `CONSOLE_ERROR_ALLOWLIST`;
  `:125-155` `mockApi.setScenario`, which rewrites requests to the mock origin
  with the scenario header; `:158` the per-spec `consoleErrorAllowlist` option;
  `:161-187` `consoleGuard`, `auto: true`, fails on any `pageerror` or
  non-allowlisted `console.error`; `:195` `primeStorageEnabled`; `:198-211`
  `primeStorage`, an `addInitScript` that sets `__paym_sdk_api_url`,
  `__paym_sdk_base_url` and `__api_domain` to `http://localhost:3105`;
  `:218-224` `thirdPartyHits`; `:227-334` `routeThirdParties` (LaunchDarkly
  stream/evalx/goals/events, Google Fonts, TokenEx shim, PayPal shim, the PBL
  `frontError` guard).
- `src/urlHosts.ts:21-22` `isCloudbedsHost`, `:29-30` `cloudbedsEscapes`;
  `src/localAnswers.ts:12-26` `recordLocalAnswer` / `localAnswers` /
  `allAnsweredLocally`.
- `src/pages/PaymentSdkHarness.ts:40-42` `goto`, `:48-52` `configure` via
  `addInitScript` merging into `window.__E2E__`, `:55-63` `waitForRender`,
  `:66-74` `waitForLoadEnd`, `:77-90` `validate`/`submit`, `:93-100` `bookNow`,
  `:103-108` `remount`, `:111-122` `getEvents`/`getEventsByName`, `:145-186`
  the Stripe iframe fills, `:189-195` `overrideFeatureFlag`, `:237-244`
  `waitForEvent`.
- `harness/payment-sdk/beng-harness.tsx:30` the `{ name, data, ts }` event
  shape, `:44-98` `E2EHarnessConfig`, `:100-116` the `window.__E2E__` /
  `window.harness` declarations, `:118-119` `STRIPE_PK`, `:227-229`
  `recordEvent`, `:232-249` the `window.harness` install.
- `harness/rsbuild.config.ts:11-21` the three entries, `:26-29` dist root and
  `assetPrefix: '/'`, `:36-57` the source aliases (note `@cloudbeds/payment-sdk`
  points at `packages/payment-sdk/src`, i.e. 5.x), `:61-63` `server.port: 3106`.
  `harness/template.html:9` the single `<div id="root">`.
- `tests/payment-sdk/smoke.spec.ts:1-28` the minimal spec shape;
  `tests/payment-sdk/boot-settings.spec.ts:1-88` the style to copy - a file
  docblock naming the plan section, `recordRequests` for request bodies,
  page-object `configure`/`goto`/`waitForRender`, `getEvents` assertions;
  `tests/tokenization/imperative-api.spec.ts:1-70` the window-event and
  `getEventsByName` pattern.
- `README.md:67-105` "What is covered", `:106-139` "Architecture", `:141-160`
  "Ports", `:162-171` "Add a harness preset or knob".
- `package.json:6` `test:e2e` = `rsbuild build -c harness/rsbuild.config.ts &&
  playwright test`, `:10` `build:harness`, `:11-13` the lint scripts, which
  already cover `src/ tests/ harness/ playwright.config.ts`.
- `.env.example:1-23` - nothing web-component shaped.

### Web component package

- `src/web-component/webComponentConfig.ts:6-41` the whole attribute contract:
  `allowedPaymentMethods` `amount` `apiKey` `capture` `currency` `env` as
  strings, `guest` and `theme` as `json`, `isCfar` and `scopedCss` as `boolean`,
  `labels` `lang` `paymentMethodFilters` `propertyId` as strings, `csp-nonce` as
  a string with the reason at `:17-21` (the real `nonce` content attribute is
  hidden by the browser after connect), the camelCase and hyphenated callback
  pairs at `:22-34`, and the commented-out `redirectAction` TODO at `:37-38`.
- `createWebComponent.ts:16-20`; `PaymentElementWebComponent.tsx:8` (creates the
  class, does not register); `web-component/index.ts:1` and `src/index.ts:1`
  (module entry, re-export only); `standalone.ts:8` the
  `'cloudbeds-payment-element'` tag constant and `:11-18` the auto-registration
  guarded by `customElements.get`.
- `components/PaymentElementWrapper.tsx:17-27` `parseJSON`, `:29-54`
  `parsedProps` (guest `:36`, isCfar `:37`, labels `:38`, nonce from
  `csp-nonce` `:43`, filters `:44`, scopedCss `:48`, theme `:49`, the
  `props.X || container?.X || container?.['x-y']` callback fallbacks `:50-53`),
  `:79-91` `handleSubmit`.
- `src/utils/parseAttribute.ts:7-9`; `src/utils/log-local.ts` -
  `createPackageLogger('PEW', ...)`, and `log.error` logs **even without**
  `__debug_mode`, so `handleError` (`PaymentElementWrapper.tsx:57-62`) always
  emits a `console.error` starting `[PEW]`.
- `tests/integration/test-page.html:23-30` the "CRITICAL TIMING" localStorage
  block, `:33` the `<script src>` after it, `:39-52` the element with
  `api-key`/`property-id`/`amount`/`currency`/`env`/`guest`, `:65-91` the
  callbacks (`onRender` as a property, `on-change` / `on-error` / `on-submit` as
  bracket properties).
- `tests/integration/test-server.js:5` port 3005, `:22-23` the same Stripe
  publishable test key the shared suite uses, `:103` serves
  `dist/cloudbeds-payment-element.min.js`, `:122-128` the font paths.
- `tests/integration/webcomponent-load.spec.ts:42-47` proves registration,
  `:54-79` proves `onRender` handles, `:86-97` filters console errors by
  excluding `404` and `Failed to load resource`, `:127-130` asserts the
  `api-key` and `property-id` attributes. That is W-PEW-01, 12 and 14.
- `playwright.config.ts:7,20,31-36` - own runner, own `webServer` on 3005.
- `package.json:8` `unpkg` points at the standalone bundle, `:10-19` `exports`
  (`import` to `dist/index.esm.js`, `require` to `dist/index.js`, `./standalone`
  to the min bundle), `:51` `build` runs `script/build-all/build-all.sh`,
  `:70-75` the `test`/`test:integration` scripts, `:81` `^4.11.2`.
- `script/build-all/webpack/webpack.standalone.js:40` entry is
  `src/web-component/standalone.ts`, `:43-46` output
  `cloudbeds-payment-element.min.js` as a UMD `CloudbedsPaymentElement`;
  `webpack.module.js:30` `index.esm.js`; `webpack.cjs.js:30` `index.js`;
  `webpack.base.js:111` fonts emit to `fonts/[hash][ext]`.
- `demo/src/demo-setup.js:1-31` `initDemoMode` picks a mock API URL by hostname
  and sets the same three localStorage keys; `demo/src/demo.html.hbs:43` loads
  the bundle, `:63-75` the element, `:289-303` `paymentElement.onRender = fn` and
  `paymentElement.onSubmit = fn`.

Measured, not read: `dist/` is code-split. The top-level bundle is 1.0 MB and
there are ~70 numbered sibling chunks (`1060.cloudbeds-payment-element.min.js`
and so on), plus `dist/fonts/`. The bundle sets webpack's public path
automatically from `document.currentScript.src`, so chunks and fonts are
requested **relative to the bundle's own URL**, not the page's. A single
`/bundles/payment-element-webcomponent/` static route therefore serves the
entry, every chunk and the fonts with no rewriting.

## A. What to test

Test the built standalone bundle
`packages/payment-element-webcomponent/dist/cloudbeds-payment-element.min.js`,
served by `server/mock-api.js`, loaded from a plain `<script src>` on a static
harness page. That is exactly what a CDN consumer gets
(`package.json:8`, `:17`).

`turbo.json:90-98` already builds `@cloudbeds/payment-element-webcomponent`
before `test:e2e`, so there is no new build step.

No reason to test against 5.x source instead, because the bundle already *is*
5.x source (section 1). Testing the bundle is therefore strictly better: same
code, plus the r2wc layer, the UMD wrapper, the chunk loading and the real
attribute plumbing. A second rsbuild harness entry importing the wrapper from
source would test less and cost a build entry. Do not bump `^4.11.2`.

`dist/index.esm.js` is also served by the same route and used by exactly one
spec (W-PEW-13), loaded as `<script type="module">`.

## B. Harness

A **static** `harness/webcomponent/index.html`, no rsbuild entry. The bundle is
a plain `<script src>`, so there is nothing to compile; adding it to
`harness/rsbuild.config.ts` would only mean rsbuild rewriting a script tag it
does not need to own.

Served by `mock-api.js` at `/webcomponent`, read from the **source** path
`harness/webcomponent/index.html` rather than `HARNESS_DIST` (nothing puts it in
`harness/dist`, since rsbuild only emits its declared entries -
`harness/rsbuild.config.ts:11-21`).

### localStorage

Rely on the `primeStorage` fixture (`src/fixtures.ts:198-211`). It is
`auto: true`, uses `page.addInitScript`, and therefore runs before any script on
the page - the same guarantee the inline block in
`tests/integration/test-page.html:23-30` was reaching for, and it points at
`http://localhost:3105`, which is the project's `baseURL`. Do **not** add an
inline localStorage block to the harness page: it would hard-code the port and
would defeat `primeStorageEnabled: false` (`:195`) if a later spec wants the real
mapping path.

### Page contract

The page reads `window.__E2E__` (set by the page object's `configure()` through
`addInitScript`, matching `PaymentSdkHarness.ts:48-52`) with these knobs:

| Knob | Meaning |
| --- | --- |
| `attributes` | `Record<string, string>` written verbatim onto the element before insertion |
| `callbackForm` | `'property'` (default, matches the test page and demo), `'attribute-camel'` (`onRender="..."`), `'attribute-dashed'` (`on-render="..."`), or `'bracket-property'` (`el['on-render'] = fn`) |
| `entry` | `'standalone'` (default) or `'module'` - which of the two dist files to load |
| `register` | for `entry: 'module'`, whether the page calls `customElements.define` itself, and under which tag |
| `autoInsert` | default true; false leaves the element out of the DOM so a spec can insert it after wiring |

For the attribute callback forms the page installs real global functions
(`window.e2eOnRender` and so on) and writes their **names** into the attributes,
because r2wc's function transform resolves attribute values as globals
(`@r2wc/core/src/transforms/function.ts`). Each global pushes into the same
recorder.

Every callback records `{ name, data, ts }` into `window.harness.events`,
identical to `beng-harness.tsx:30` and `:227-229`, with names `onRender`,
`onChange`, `onError`, `onSubmit` (plus `onLoadStart` / `onLoadEnd` wired so a
spec can record that the wrapper never forwards them - see the note in section E).
`onRender` also stashes the handles so `validate()` and `submit()` can be
called, the way `test-page.html:65-70` does.

`window.harness` exposes:

- `events` - the array above
- `getHandles()`
- `validate(payMethod?)`, `submit(payMethod?)`
- `setAttribute(name, value)` - `element.setAttribute`, for the post-mount tests
- `setProperty(name, value)` - direct property assignment, for the property path
- `remount(overrides)` - removes the element, merges `overrides` into the config,
  creates and inserts a fresh one, and clears `events`
- `insert()` - for `autoInsert: false`
- `registeredTags()` - `['cloudbeds-payment-element'].filter(t => !!customElements.get(t))`, for W-PEW-12 and 13

### Keys and credentials

Reuse what is already committed. `apiKey` defaults to
`pbl.MLJRSscYMBpdoAHOwXiSpUvDWOqnMImTOJJdzF6NGo8=`, the value in both
`tests/integration/test-page.html:41` and `demo/src/demo.html.hbs:65` - it is a
payment-element key, not a secret, and the mock server ignores it except where a
spec asserts the `Authorization` header. The Stripe publishable test key arrives
from the mock server's settings fixtures as `client_key`
(`server/fixtures/settings.stripe.json`), the same key as
`beng-harness.tsx:118-119` and `test-server.js:22-23`. The harness page holds no
Stripe key of its own and no new `.env` value is needed.

## C. Page object

`src/pages/WebComponentHarness.ts`, mirroring `PaymentSdkHarness.ts`. Reuse the
exported `SdkHarnessEvent` type rather than redeclaring the shape.

| Method | Notes |
| --- | --- |
| `goto()` | `page.goto('/webcomponent')` |
| `configure(config)` | `addInitScript` merge into `window.__E2E__`, same as `PaymentSdkHarness.ts:48-52` |
| `waitForDefined(tag?)` | `customElements.get(tag)` is not undefined; default tag `cloudbeds-payment-element` |
| `waitForRender(timeout?)` | first `onRender` event |
| `waitForEvent(name, timeout?)` | as `PaymentSdkHarness.ts:237-244` |
| `getEvents()` / `getEventsByName(name)` | as `:111-122` |
| `validate(payMethod?)` / `submit(payMethod?)` | through the recorded handles |
| `setAttribute(name, value)` / `setProperty(name, value)` | drive the element directly |
| `remount(overrides?)` | as `:103-108` |
| `insert()` | for `autoInsert: false` |
| `registeredTags()` | the W-PEW-12 / 13 assertion |
| `element` | `page.locator('cloudbeds-payment-element')` |
| `root` / `loading` / `error` / `methodList` / `cardForm` | `page.getByTestId(SDK_TEST_IDS.*)`, valid because the bundle is the same 5.x source |
| `method(name)` | `getByTestId(SDK_TEST_IDS.method(name))` |
| `fillCardNumber` / `fillCardExpiry` / `fillCardCvc` / `fillCardholderName` / `fillValidCard` | copy the private `fillStripeField` from `PaymentSdkHarness.ts:145-186` verbatim; the SDK mounts the same `#card-number` / `#card-expiry` / `#card-cvc` containers |
| `scopedResetStyle` | locator for the scoped `CSSReset` style, for W-PEW-07 |

`fillStripeField` is currently `private` on `PaymentSdkHarness`. Step 2 should
lift the four fill helpers into a small shared module under `src/` and have both
page objects use it, rather than copy-pasting - that is the same duplication
`paym-17589-e2e-review-and-improvements.md` section 3.5 flagged for the
`x-e2e-scenario` block.

## D. Playwright project

Add to `playwright.config.ts:36-82`, after the `payment-sdk` project:

```
{
  name: 'webcomponent',
  testDir: './tests/webcomponent',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: `http://localhost:${MOCK_API_PORT}`,
  },
},
```

No new port and no new `webServer` entry: the mock API on 3105 already serves
the harness page and the bundles, and it is the unconditional first element of
the `webServer` array (`:84-90`).

### consoleErrorAllowlist

The base allowlist in `src/fixtures.ts:82-123` needs **no change**. Two
additions belong per-spec via `test.use({ consoleErrorAllowlist: [...] })`,
matching the `pay-by-link` project's precedent at `playwright.config.ts:61`:

- `'[PEW]'` on the specs that deliberately force an error. The wrapper's
  `handleError` calls `log.error` (`PaymentElementWrapper.tsx:57-62`), and
  `createPackageLogger('PEW', ...)` logs errors regardless of `__debug_mode`
  (`src/utils/log-local.ts`), so every SDK error produces a `console.error`
  starting `[PEW]`. Do not put this on the project - allowing it suite-wide
  would hide exactly what these specs are for, the same argument
  `src/fixtures.ts:75-80` makes about `[PT]`.
- `'Unexpected token'` (or whatever the browser's actual `JSON.parse` message
  turns out to be) on the malformed-`guest` spec only, where r2wc throws out of
  the element constructor (section 1, point 2). Step 2 should read the real
  message off a first run rather than guess it.

Nothing is needed for SDK version skew, since there is none. The `404` and
`Failed to load resource` strings the package's own spec filters
(`webcomponent-load.spec.ts:86-92`) are already covered by
`src/fixtures.ts:84-85`; the package filtered them because its `test-server.js`
serves nothing for favicons and similar.

## E. Specs

All under `tests/webcomponent/`. 22 tests across 7 files.

| # | Spec file | Test title | Rows | G | Assertion | Mocks |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `registration.spec.ts` | standalone bundle registers `cloudbeds-payment-element` from a plain script tag | W-PEW-12 | - | `registeredTags()` contains the tag; `window.CloudbedsPaymentElement` is a function (the UMD name, `webpack.standalone.js:44`); element is visible | default |
| 2 | `registration.spec.ts` | the module build registers nothing until the host calls `customElements.define` | W-PEW-13 | G11 | with `entry: 'module'`, `register: false`: `customElements.get('cloudbeds-payment-element')` stays undefined and no element upgrades; then the page calls `define` under `e2e-payment-element` and the element renders | default |
| 3 | `registration.spec.ts` | a second script tag does not re-register | W-PEW-12 | - | injecting the bundle twice raises no `pageerror` (guarded by `standalone.ts:12`) | default |
| 4 | `callbacks.spec.ts` | `onRender` as a property delivers validate and submit | W-PEW-01, 02 | G2 | `onRender` event recorded; `getHandles()` reports both functions; `validate()` resolves without throwing | default |
| 5 | `callbacks.spec.ts` | `el['on-render']` as a bracket property delivers handles | W-PEW-02 | G2 | same, via the `container?.['on-render']` fallback at `PaymentElementWrapper.tsx:52` | default |
| 6 | `callbacks.spec.ts` | `on-render` attribute naming a global delivers handles | W-PEW-02 | G2 | attribute form, global function; `onRender` recorded | default |
| 7 | `callbacks.spec.ts` | `onRender` attribute naming a global delivers handles | W-PEW-02 | G2 | the camelCase attribute maps to the same `on-render` attribute via `toDashedCase` (`@r2wc/core/src/utils.ts`) and still resolves | default |
| 8 | `callbacks.spec.ts` | `on-error` fires on a settings failure | W-PEW-02 | G2 | `onError` recorded; `test.use({ consoleErrorAllowlist: ['[PEW]'] })` | `mockApi.setScenario('/payment/PaymentElement/v2/settings', 'error')` |
| 9 | `callbacks.spec.ts` | `onLoadStart` and `onLoadEnd` never reach the host | W-PEW-02 | G2 | no `onLoadStart` / `onLoadEnd` events, even though `webComponentConfig.ts:24-28` declares them: `parsedProps` (`PaymentElementWrapper.tsx:29-54`) never forwards them. Documents the gap | default |
| 10 | `attributes-json.spec.ts` | a valid `guest` attribute never reaches the SDK | W-PEW-04 | G3 | component renders; the billing fields show no guest values; records the double-parse (section 1, point 1) | `settings.billing` |
| 11 | `attributes-json.spec.ts` | a missing `guest` renders with the empty guest | W-PEW-04 | G3 | renders, no `pageerror` | `settings.billing` |
| 12 | `attributes-json.spec.ts` | a malformed `guest` throws out of the element constructor | W-PEW-04 | G3 | `customElements.get` is defined but the element does not upgrade and a `pageerror` is raised; spec-level `consoleErrorAllowlist` | default |
| 13 | `attributes-json.spec.ts` | a missing or malformed `theme` still renders | W-PEW-09 | G3 | renders with the SDK default theme; the malformed case behaves like #12 | default |
| 14 | `attributes-json.spec.ts` | `labels` is a string attribute and its override applies | W-PEW-09 | G3 | `labels` is declared `'string'` (`webComponentConfig.ts:13`), so `parseJSON` runs exactly once and the override reaches the SDK; assert the overridden copy renders | default |
| 15 | `attributes-flags.spec.ts` | `is-cfar="true"` sends `is_cfar: true` on the settings request | W-PEW-05 | G5 | `recordRequests(page, '/payment/PaymentElement/v2/settings')`, body `is_cfar` true (`payment-sdk/src/queries/usePaymentElementSettingsV2.ts:60`) | default |
| 16 | `attributes-flags.spec.ts` | `is-cfar` empty or absent sends `is_cfar: false` | W-PEW-05 | G5 | same recorder; documents that `is-cfar=""` is false because r2wc's boolean parse rejects the empty string, contradicting G5's expectation | default |
| 17 | `attributes-flags.spec.ts` | `scoped-css="false"` does not turn scoping off | W-PEW-07 | G7 | the scoped `CSSReset` style is present in both the default and the `"false"` case (`PaymentElement.tsx:485`), because of the boolean/string mismatch at `PaymentElementWrapper.tsx:48`. Title the test after the actual behaviour and comment the cause | default |
| 18 | `attributes-flags.spec.ts` | `csp-nonce` lands on the PayPal script the SDK injects | W-PEW-06 | G6 | `script[src*="paypal.com/sdk/js"]` carries `data-csp-nonce="<value>"`; also readable from `window.__paypalShim` (`README.md:120`). `ProcessorProvider.tsx:164` maps `nonce` to `dataCspNonce` | `settings.paypal`, PayPal shim from `routeThirdParties` |
| 19 | `methods.spec.ts` | `allowed-payment-methods` narrows the rendered list | W-PEW-10 | G4 | with 6 methods offered, `allowed-payment-methods='["card"]'` renders card only; the attribute is `'string'` so `parseJSON` works | `mockApi.setScenario('/payment/PaymentElement/v2/settings', 'multi')` |
| 20 | `methods.spec.ts` | `payment-method-filters` reaches the settings request | W-PEW-10 | G4 | request body `payment_method_filters` contains `offline_only`, and the mock server's filter (`mock-api.js:46-56`) removes `card` and `pay_pal` from the rendered list | `settings.multi` |
| 21 | `post-mount.spec.ts` | changing `amount` after mount re-renders | W-PEW-11 | G9 | `setAttribute('amount', ...)` then assert a new `onRender` (r2wc's `attributeChangedCallback` re-renders, `@r2wc/core/src/core.ts:167-172`); record whether settings refetches by counting recorded settings requests | `settings.multi` |
| 22 | `post-mount.spec.ts` | changing `currency` after mount re-renders | W-PEW-11 | G9 | same shape, with `currency` lower-cased by `PaymentElementWrapper.tsx:34` | `settings.multi` |
| 23 | `submit.spec.ts` | `on-submit` always reports done, whatever the host returns | W-PEW-03 | G8 | a Stripe card submit; the recorded `onSubmit` payload is `{ paymentData, nextAction: { type: 'done' }, status: 'success' }` and the host's own return value is ignored, because `handleSubmit` (`PaymentElementWrapper.tsx:79-91`) builds that object and returns `{ type: 'done' }` to the SDK unconditionally. So no 3DS or redirect next action can pass through | default (Stripe test mode) |
| 24 | `submit.spec.ts` | a Stripe test card submits end to end with nothing escaping | W-PEW-01, 03 | G8 | `fillValidCard(CARDS.VISA_SUCCESS)`, `submit()`; `onSubmit` payload carries a payment method hash; `cloudbedsEscapes(recordAllRequests(page)())` is empty (`src/urlHosts.ts:29-30`) | default, real Stripe test mode |

That is 24 tests in 7 files. Expect **24 new tests** in the `webcomponent`
project. Step 2 should treat a different number as something to explain, not
something to quietly accept.

Rows 21 and 22 are labelled "record" deliberately: G9 asks what actually happens
(full re-render, partial update, or nothing) and whether settings refetches.
Step 2 writes the assertion to the observed behaviour and states it in its
status block.

### Out of scope

- **W-PEW-08** - not applicable. `redirectAction` is a commented-out TODO
  (`webComponentConfig.ts:37-38`), so there is no attribute to drive.
- **W-PEW-15** - the bundled demo's own mock backend. That is a demo build
  concern (`demo/src/demo-setup.js:1-31`), not shared-suite E2E.
- **W-PEW-16** - the `homepage` demo link 404s
  (`packages/payment-element-webcomponent/package.json:34`). Docs or publish
  work, not a test.
- **W-PEW-17** - not applicable. A documentation defect with no runtime path.

`packages/payment-element-webcomponent/tests/integration/` is left untouched.
Its three tests keep proving W-PEW-01, 12 and 14 inside the package's own
`npm test`, and the new project does not depend on them. Nothing in
`tests/integration/`, `test-server.js`, `test-page.html` or the package's
`playwright.config.ts` changes.

## F. Wiring and docs

| File | Change |
| --- | --- |
| `server/mock-api.js` | a `/webcomponent` page route reading `harness/webcomponent/index.html` from source (next to the three routes at `:251-268`), and a `/bundles/payment-element-webcomponent/` static route mirroring `:277-291`. Both go through the existing `serveStatic` / `resolveWithin`, whose mime map already covers `.html` and `.js` (`:144-155`) |
| `playwright.config.ts` | the `webcomponent` project from section D |
| `src/pages/WebComponentHarness.ts` | new |
| `harness/webcomponent/index.html` | new, static |
| `tests/webcomponent/*.spec.ts` | 7 new files |
| `harness/rsbuild.config.ts` | no change. The harness page is static, so no new entry |
| `.env.example` | no change. No new variable: the api key and the Stripe key are committed constants (section B) |
| `README.md:141-160` | drop the stale "3001 (reserved) Web component test page" row - the package's config was moved off 3001 to 3005 (`paym-17589-psw-e2e-and-unit-test-plan.md:493`), so nothing reserves 3001 any more. Leave 3005 as "Web component server, `test-server.js`, not E2E" |
| `README.md:67-105` | a new "### payment-element-webcomponent (CDN shape)" subsection after payment-sdk: what the harness is, that the tested artifact is the built standalone bundle, that the bundle carries payment-sdk source (not the `^4.11.2` dependency), and a spec-to-coverage table like the payment-sdk one |
| `README.md:106-139` | one line under Architecture noting the two new mock-server routes |

Linting is already covered: `packages/e2e-tests/package.json:11-13` runs eslint
over `src/ tests/ harness/ playwright.config.ts` with `--ext js,ts,tsx`, so the
new page object and specs are linted. The static HTML is not, which is correct -
`harness/template.html` is not linted either.

One unrelated wart worth a line in step 2's status block, not a fix here:
`harness/rsbuild.config.ts:63` still sets `server.port: 3106`, which is now the
PBL preview port (`playwright.config.ts:16`). Harmless because nothing runs
`rsbuild dev`, but it will bite whoever does.

## G. Gates for step 2

From `packages/e2e-tests` unless noted, sandbox disabled:

```
npm run build:harness       # only if anything under harness/ ends up bundled; skip for static HTML
npx playwright test --project=webcomponent --reporter=list
npx playwright test --project=webcomponent --repeat-each=3 --reporter=list
npm run lint
npm run lint:check
```

The `--repeat-each=3` run is the flake gate and must be 100 percent - 72 passes
for 24 tests. Then from the repo root, twice, both fully green:

```
npm run test:e2e
npm run test:e2e
```

Expected new test count: **24** in the `webcomponent` project. Existing project
counts must not move.

## H. Branching for step 2

PR 498 is merged (section 0), so:

- Base branch: `feat/PAYM-17589-e2e-tests`
- New branch: `test/PAYM-17589-e2e-webcomponent`, cut from
  `origin/feat/PAYM-17589-e2e-tests`
- PR base: `feat/PAYM-17589-e2e-tests`

No stacking on 498 and no note about GitHub dropping its commits: the merge has
already happened, so the diff is clean. Re-verify with
`gh pr view 498 --repo cloudbeds/payment-sdk-workspaces --json state,mergedAt`
before branching anyway - step 2 runs later and should not trust this line.

## Status - 2026-09-16 - step 1: investigate and design

**What was done**

- Fetched `origin` in `repos/payment-sdk-workspaces` and read everything from
  `origin/feat/PAYM-17589-e2e-tests` (`60de51ab`) through a throwaway detached
  worktree at `.worktrees/pew-e2e`, removed at the end. No branch was checked
  out in the main checkout. Nothing under `repos/` was edited.
- Confirmed the gap: one incidental mention of the web component in
  `packages/e2e-tests` (`server/mock-api.js:296`), plus two README ports rows.
  No `webcomponent` project, harness, page object or spec exists.
- Confirmed `harness/payment-sdk/index.html` is already deleted on the branch.
- Confirmed PR 498 is MERGED (`2026-09-16T09:50:17Z`) into
  `feat/PAYM-17589-e2e-tests`, and its commits are on the branch head.
- Read all the listed sources and recorded line numbers in section 2.
- Wrote `docs/tickets/paym/paym-17589-webcomponent-e2e.md`. Not committed.

**What was verified beyond the brief**

- The built standalone bundle carries `packages/payment-sdk/src` (5.11.0), not
  the published 4.14.0 from the package's own `node_modules`:
  `script/build-all/webpack/webpack.base.js:46` and `:63` alias
  `@cloudbeds/payment-sdk` to the monorepo source for all three builds, and
  `dist/cloudbeds-payment-element.min.js` carries the string `"5.11.0"`. The
  brief's premise was wrong in the way that makes the plan simpler: no version
  skew, and `SDK_TEST_IDS` selectors are valid against the web component.
- Three r2wc behaviours that the wrapper's code does not match, each now a named
  assertion in section E: `json` attributes are double-parsed so `guest` and
  `theme` never reach the SDK; malformed `json` throws out of the element
  constructor rather than falling back; and `boolean` attributes arrive as real
  booleans while `PaymentElementWrapper.tsx:48` compares against the string
  `'false'`, so `scoped-css="false"` has no effect. Evidence is cited inline.
- `is-cfar` becomes `is_cfar` in the settings POST body
  (`payment-sdk/src/queries/usePaymentElementSettingsV2.ts:60`), so W-PEW-05 is
  a request-body assertion, not a DOM one.
- `csp-nonce` becomes PayPal's `data-csp-nonce`
  (`payment-sdk/src/components/providers/ProcessorProvider.tsx:164`), so
  W-PEW-06 needs the `settings.paypal` scenario and the existing PayPal shim.
- The dist bundle is code-split into ~70 chunks and resolves them from
  `document.currentScript.src`, so one `/bundles/payment-element-webcomponent/`
  route covers the entry, the chunks and the fonts.
- `turbo.json:90-98` already depends on
  `@cloudbeds/payment-element-webcomponent#build`, so step 2 adds no build step.

**What step 2 needs**

- Branch `test/PAYM-17589-e2e-webcomponent` from
  `origin/feat/PAYM-17589-e2e-tests`; PR base the same. Re-check PR 498 first.
- Target 24 new tests in a `webcomponent` project. Gates in section G.
- Read the real browser `JSON.parse` message off the first run before writing
  the malformed-`guest` spec's `consoleErrorAllowlist` entry.
- Lift the four Stripe fill helpers out of `PaymentSdkHarness.ts:145-186` into a
  shared module instead of copying them.
- Rows 21 and 22 (post-mount attribute changes) are "observe then assert": G9
  asks what actually happens, so write the assertion to the measured behaviour
  and say what it was.

**Note for step 3 (commit)**

`docs/tickets/` is gitignored in ai-workspace (`.gitignore:70`), so this file
does not appear in `git status` and a plain `git add` will not stage it. Every
other `docs/tickets/paym/paym-17589-*.md` file is in the same position. Step 3
has to decide deliberately: either `git add -f` this one file, or leave the doc
local-only like its siblings. Do not un-ignore `docs/tickets/`.

## Status - 2026-09-16 - step 2: implement sections B-F

**Branch and base**

- Re-checked PR 498 before branching: still `MERGED` at `2026-09-16T09:50:17Z`
  (`gh pr view 498 --repo cloudbeds/payment-sdk-workspaces --json state,mergedAt`).
- Worktree `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-webcomponent`
  on new branch `test/PAYM-17589-e2e-webcomponent`, based on
  `origin/feat/PAYM-17589-e2e-tests` (`60de51ab`) per section H, since 498's
  three commits are already on that branch's head.
- `npm ci` then `npm run build` once in the worktree; confirmed
  `packages/payment-element-webcomponent/dist/` (including the ~70 code-split
  chunks and `fonts/`) exists before writing any test.

**Commits** (pushed, no attribution trailers, `git status` clean, local head =
remote head at `0358514b`):

- `2a5a7a63` test(e2e): PAYM-17589 add webcomponent harness, mock routes, and page object
- `95e44e02` test(e2e): PAYM-17589 add webcomponent Playwright project and 24 specs
- `0358514b` docs(e2e): PAYM-17589 document the web component project in the e2e README

**Files changed** (14 files, +1162/-31 vs `origin/feat/PAYM-17589-e2e-tests`):
`harness/webcomponent/index.html` (new), `server/mock-api.js` (+`/webcomponent`
and `/bundles/payment-element-webcomponent/` routes), `playwright.config.ts`
(+`webcomponent` project), `src/pages/WebComponentHarness.ts` (new),
`src/stripeFields.ts` (new - the four Stripe fill helpers lifted out of
`PaymentSdkHarness.ts`, which now delegates to them), `tests/webcomponent/*`
(7 spec files, 24 tests), `README.md`.

**Design decisions where the plan doc left a choice open, and why**

- The harness builds every non-malformed test's element with plain JS
  *after* the bundle registers (createElement -> setAttribute -> insert),
  not by pre-existing static markup. Reasoning worked out in this step: the
  Custom Elements spec only runs a construct-time attribute read (the one
  `core.ts`'s constructor performs) during an actual browser *upgrade* of a
  pre-existing element, never during ordinary parsing (attributes are always
  appended one-by-one via `attributeChangedCallback`, post-construction,
  regardless of parse-time vs JS `createElement`). So the two malformed-`json`
  specs (guest, theme) use a dedicated `preUpgrade` config that builds and
  inserts the element *before* calling `ensureRegistered()`, reproducing a
  genuine failed upgrade (constructor throws, custom element state goes
  "failed", the browser reports a `pageerror`, the element never renders).
  Every other spec creates its element after the tag is defined, which was
  the smaller, simpler choice and additionally makes each `callbackForm`
  ("property" vs "bracket-property" vs the two attribute forms) exercise a
  visibly distinct code path in `PaymentElementWrapper`'s fallback chain
  instead of all collapsing into JS-property-shadowing behavior.
- `attribute-camel` and `attribute-dashed` (W-PEW-02 rows 6-7) both resolve to
  the identical `setAttribute('on-render', globalName)` call, since
  `toDashedCase('onRender') === toDashedCase('on-render') === 'on-render'`
  and HTML attribute names get lower-cased on `setAttribute` regardless, so
  there is no way to literally set a "camelCase HTML attribute". Implemented
  both forms as the same call; row 7's test documents the equivalence rather
  than exercising a different mechanism, matching the plan's own wording
  ("still resolves").
- `scoped-css`/W-PEW-07: the design doc's page object listed a
  `scopedResetStyle` **Locator**, but Emotion's `<Global>` inserts the CSSReset
  rule via the CSSOM, not `<style>` `textContent` (all matching `<style>`
  tags read back empty in this build), so a text-content locator can never
  match. Implemented as `hasScopedResetStyle(): Promise<boolean>` instead,
  reading `document.styleSheets`/`cssRules` directly. Smaller change than
  reworking the assertion to depend on Emotion internals further.
- `labels` (W-PEW-09/row 14): `useTranslations` keys overrides by locale
  first (`(labels || {})[shortLocale]`), which the plan doc's "labels
  override applies" line didn't call out. The spec's override is
  `{ en: { cardNumber: '...' } }`, not a flat object.
- Row 2 (module entry, deferred registration): implemented the second phase
  through the existing `harness.remount({ register: 'e2e-payment-element' })`
  rather than adding a separate one-off "define" method - `remount` already
  merges config and rebuilds, so it was the smaller addition.
- Rows 15/16 (`is-cfar` true vs. empty-or-absent) and row 13 (theme missing
  vs. malformed) are each one test per the plan's 24-row budget. The
  is-cfar test drives both states in one page via `harness.remount(...)`
  (a fresh element genuinely refetches settings, so the request count check
  still holds per-mount). The theme test uses a **second** browser page
  (`page.context().newPage()`) for the malformed half, since `preUpgrade`
  and a plain load can't share one page's accumulated `addInitScript` state
  cleanly - `configure()` merges into `window.__E2E__` and Playwright runs
  every registered init script on each navigation, so a second `configure()`
  call on the same page wouldn't cleanly replace the first.
- `submit.spec.ts` fills the "Contact information" `firstName`/`lastName`
  inputs directly before submitting. Observed while running the gates:
  `contactInformationConfig` in `payment-sdk/src/utils/paymentMethods.ts` is
  hardcoded `{ required: true }` for both fields regardless of settings, and
  since the web component's `guest` attribute never reaches the SDK (row 10),
  those fields never arrive prefilled the way they do for the `payment-sdk`
  suite's own `guest` prop (which bypasses r2wc entirely).

**G9 observed behavior (rows 21-22, written to measured results)**

Changing `amount` or `currency` on the mounted element is a **partial
update**, not a remount: r2wc's `attributeChangedCallback` re-renders through
the same React root (`@r2wc/react-to-web-component`'s `update()` calls
`root.render()`, never `unmount()`/new `mount()`). Settings never refetch -
`usePaymentElementSettingsV2`'s effect dependency array
(`[apiKey, propertyId, baseURL, paymentMethodFilters, isCfar]`) excludes both
`amount` and `currency`. A second `onRender` event **is** recorded after the
attribute change: `PaymentElementWrapper`'s `handleRender` closure is rebuilt
on every wrapper render (not memoized), and `PaymentElement`'s own `onRender`
effect keys off that closure's identity, so it re-fires whenever the wrapper
re-renders for any reason - not only when `onRender` itself changes. The same
mechanism means a plain mount can itself record more than one `onRender`
event before any test-driven attribute change (observed during the gates,
independent of rows 21/22); every `onRender`-count assertion in
`callbacks.spec.ts` was written as "at least one" rather than "exactly one"
for this reason - documented inline in that file.

**Gates (section G), all green**

From `packages/e2e-tests` (worktree), sandbox disabled:

1. `npx playwright test --project=webcomponent --reporter=list` - **24
   passed**, 0 failed.
2. `npx playwright test --project=webcomponent --repeat-each=3 --reporter=list`
   - **72 passed** (24 x 3), 0 failed - 100% on the flake gate.
3. `npm run lint` - clean (no changes beyond what the formatter hook already
   applied while editing).
4. `npm run lint:check` (`--max-warnings 0`) - clean.

From the worktree root, twice:

5. `npm run test:e2e` (run 1) - **206 passed / 2 skipped / 0 failed**, 41.1s.
6. `npm run test:e2e` (run 2) - **206 passed / 2 skipped / 0 failed**, 39.4s.

Both full-suite runs match exactly (same pass/skip counts), and existing
project counts (`tokenization`, `payment-sdk`, `pay-by-link`) did not move -
the 24 new tests are the entire delta from the pre-webcomponent suite.

Logs saved under ai-workspace `tmp/handoffs/`, all prefixed
`paym-17589-webcomponent-e2e-step2-`:
`webcomponent-project.log`, `webcomponent-repeat3.log`, `lint.log`,
`lint-check.log`, `test-e2e-run1.log`, `test-e2e-run2.log`.

**Unrelated wart, not fixed here**

`harness/rsbuild.config.ts:63` (`server.port: 3106`) still collides with the
PBL preview port - noted by step 1, left alone as instructed.

**What step 3 needs**

- Worktree is left in place at
  `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-webcomponent`,
  branch `test/PAYM-17589-e2e-webcomponent`, pushed and tracking
  `origin/test/PAYM-17589-e2e-webcomponent` (local head = remote head,
  `0358514b`).
- No PR opened yet (out of scope for this step per its rules: never merge,
  never open/transition anything). PR base should be
  `feat/PAYM-17589-e2e-tests` per section H.

## Status - 2026-09-16 - step 3: open PR

**What was done**

- Re-fetched `origin` in `repos/payment-sdk-workspaces`; confirmed
  `origin/test/PAYM-17589-e2e-webcomponent` exists at `0358514b` with step 2's
  three commits on top of `feat/PAYM-17589-e2e-tests` (`60de51ab`, which already
  carries PR 498's merged commits).
- Re-verified PR 498 at run time (not trusting step 2's line): `MERGED`,
  `mergedAt 2026-09-16T09:50:17Z`, base `feat/PAYM-17589-e2e-tests`. Confirms no
  stacking is needed - this PR branches directly off that branch's current head.
- Opened PR #499, `cloudbeds/payment-sdk-workspaces`, head
  `test/PAYM-17589-e2e-webcomponent`, base `feat/PAYM-17589-e2e-tests`, from the
  worktree at `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-webcomponent`
  (main checkout untouched).
- Read `.github/workflows/on-push-or-pull-request-to-main.yml:4-8` before
  watching checks: both `push` and `pull_request` triggers are scoped to
  `branches: [main]`, so `E2E tests` does not run against a PR based on
  `feat/PAYM-17589-e2e-tests`. Watched `gh pr checks 499 --watch`: only
  `AI PR Review / Generate description` and
  `flag-existence / Verify flags exist in LaunchDarkly` ran, both passed on the
  first round. No fix/push/re-watch cycle was needed.
- Wrote
  `tmp/handoffs/paym-17589-webcomponent-e2e-summary-2026-09-16.md` in
  ai-workspace with the PR link, base branch, stacking note, commits, W-PEW
  coverage, before/after test counts, gate log filenames, and the untouched
  package-integration-suite note.
- Did not merge, transition Jira, write LaunchDarkly, or post to Slack/Jira, per
  this step's rules.

**PR state at handoff**

https://github.com/cloudbeds/payment-sdk-workspaces/pull/499 - open, base
`feat/PAYM-17589-e2e-tests`, checks green (2/2 that apply). Not stacked on #498.

**What's next**

Andrew reviews and merges #499 when ready, then #492 can absorb it. Consider
adding a line to #492's own description mentioning the new `webcomponent`
project (noted in the handoff doc, not actioned here per this step's no-Jira/
no-Slack/no-merge rules).
