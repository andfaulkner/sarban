# PAYM-17589 - third pass on PRs 492 and 493

Date: 2026-09-11. This is the file-by-file read Andrew promised the squad, done by someone who had
not seen the code before, fixing what was wrong along the way. The two earlier passes
(`paym-17589-e2e-review-and-improvements.md`, `paym-17589-pr493-review.md`) and the mechanical
validation (`paym-17589-pr492-validation.md`) are the input; this doc records what changed since
them, what the read found, and what was fixed or left open.

Short version: both PRs are in better shape than the docs describe in some places and worse in
others. Two real defects were found and fixed in shipped code (`submit()` could still hang;
`useGateway` never retried after a 401, which defeats the `onAuthExpired` feature it ships).
Nine test-package issues were fixed, including regenerating the TokenEx gateway fixtures from a
real staging body so those scenarios stop running through a fallback branch. Three claims in the
earlier review docs are corrected below. One new shipped-code issue is recorded as open rather
than fixed, per the scope rule.

---

## Part A - live state (2026-09-11)

### Before this pass

| | PR 493 | PR 492 |
| --- | --- | --- |
| Branch | `fix/PAYM-17589-sdk-tokenization-behaviour-fixes` | `feat/PAYM-17589-e2e-tests` |
| Head at start | `6fb9bb97` | `53963b1d` |
| Base | `main` at `f89dd050` | `main` at `f89dd050` |
| Merge-base with main | `f89dd050` (both up to date with main) | `f89dd050` |
| Checks | 9/9 pass | 10/10 pass |
| Review decision | none (no approving review recorded) | none |
| `mergeStateStatus` | `BLOCKED` (needs an approval) | `BLOCKED` |
| Labels | none | `ai-reviewed` |

Both heads had moved since the docs were written: 493 gained `79d6f6ec`
(`fix(pt): ignore superseded gateway requests, guard onAuthExpired`) plus a merge of `main`, and
492 gained the same change as `36fe01dc` plus a merge of `main`. The knowledge dump's
`476910e5` / `818497c6` are both stale.

**`main` also moved**: the docs say PR 492's merge-base was `ceb535a2` and 493 branched from
`f77bf899`. Both branches now sit on `f89dd050`.

### The ancestry check asked for does not hold, and does not need to

`git merge-base --is-ancestor origin/fix/... origin/feat/...` returned **false**. 493's head is a
merge commit of `main` that 492 never merged; 492 carried the same content as a separate commit
(`36fe01dc` vs `79d6f6ec`). What matters is content parity, and that held: at the starting heads
the only difference across the 7 behaviour files was `data-testid` material in
`CreditCardForm.tsx` and `PaymentCardForm.tsx`, which is exactly where the split put it.

### Unresolved review threads at the start

All five had already been replied to as "fixed"; none had been marked resolved. Only a writer can
resolve a thread on this repo, so they stay open until Andrew clicks resolve.

| PR | Thread | Author | Path | Substance |
| --- | --- | --- | --- | --- |
| 493 | `PRRT_kwDOMSWP8M6g8oi5` (`3975956849`) | greptile-apps, P1 | `useGateway.ts:301` | Stale request's 401 expires the current session |
| 493 | `PRRT_kwDOMSWP8M6g8oi7` (`3975956853`) | greptile-apps, P2 | `useGateway.ts` | A throwing `onAuthExpired` skips the error state |
| 492 | `PRRT_kwDOMSWP8M6gcqCl` (`3963209030`) | unblocked | `scripts/e2e-create-pbl.sh` | `sed -i ''` is BSD-only |
| 492 | `PRRT_kwDOMSWP8M6ggb3V` (`3964732795`) | andrew-s-faulkner | `src/fixtures.ts` | `consoleGuard` allowlist too broad |
| 492 | `PRRT_kwDOMSWP8M6ggb3Y` (`3964732800`) | andrew-s-faulkner | `tests/tokenization/card-reader.spec.ts` | Hard focus assertion after a fixed sleep |

Every other thread on 492 (17 CodeQL threads, three earlier Greptile threads) is already resolved.

All five were replied to again on this pass with what was re-checked and what changed; comment ids
`3992801881`, `3992802073`, `3992803876`, `3992804027`, `3992804220`.

### After this pass

| | PR 493 | PR 492 |
| --- | --- | --- |
| Head now | `0259a368` | `24bb2e18` |
| Commits added | 3 | 7 (6 own + 1 merge of 493) |
| Checks | 9/9 pass | 10/10 pass at `0b92d152`; `24bb2e18` running at time of writing |

Content parity re-verified after the merge: the 7 behaviour files differ between the two branches
only by test-id lines and the `cardFieldTestIds` map.

---

## Part B - the read

### Files per bucket

PR 493: 9 files, +435/-33.

| Bucket | Files |
| --- | --- |
| Shipped behaviour | 7 |
| Unit tests | 2 (`useGateway.spec.ts`, `CreditCardForm.spec.tsx`) |

PR 492 (after the merge of 493): 131 files, +9730/-144.

| Bucket | Files |
| --- | --- |
| e2e package (`packages/e2e-tests`) | 94 |
| Shipped source (behaviour + DOM/test-id hooks) | 19 |
| Unit tests in shipped packages | 3 |
| CI workflows | 2 |
| Config / root / docs | 13 |

### Shipped source, file by file

Seven behaviour files (both PRs carry them; 493 is where they are fixed):

**`payment-sdk/src/queries/useMappingService.ts`** - `DefaultMappingUrls` became a per-env record,
so a mapping-service failure on stage or dev falls back to stage hosts instead of production. It
only runs in the `catch`, and `localStorage` overrides still win. The risk if the hosts were wrong
is that settings never load after a mapping outage; they are the same hosts `MappingServiceUrl`
already uses, and `EnvType` has exactly the four keys the record defines. Covered by
`boot-settings.spec.ts` "mapping fails on env=stage" and "on env=prod", which fail when reverted.

**`payment-sdk/.../CreditCard/CreditCardForm.tsx`** - `submit()` now resolves `{success:false,
errors}` on the token, payment-method and hash error paths instead of leaving the promise pending,
and (added on this pass) always settles: a settle guard resolves at most once and a `finally`
covers the branches that returned without resolving. What could break is a consumer that relied on
`submit()` never settling on error, which nothing does. Covered by `card-stripe.spec.ts` "a failed
hash request is reported to /error", the two `guest-billing-l10n-theme.spec.ts` cases, and two new
unit tests in `CreditCardForm.spec.tsx`.

**`payment-sdk/.../Bank/BankForm.tsx`** - `submit()` returns react-hook-form's promise instead of
dropping it, and the prop is read as `payMethod` (what `PaymentElement.tsx:563` passes) rather
than `pm`, which was always `undefined`. So `paymentMethod` is populated in the ebanking
`onSubmit` payload. Nothing can break from a field going from `undefined` to `"ebanking"`; BEng
discards it anyway (see the BEng section). Covered by `methods.spec.ts`'s ebanking submit test and
one BankForm unit test.

**`payment-tokenization/src/hooks/useGateway.ts`** - the biggest change of the set. A 401 from the
gateway config call now throws with `status: 401`, reaches the effect's `.catch`, sets the load
error and calls the consumer's `onAuthExpired` through a ref written from `useLayoutEffect`; the
callback is wrapped in try/catch; a cleanup flag drops the response of a request whose inputs have
since changed; and (added on this pass) the skip guard is keyed on the credentials that failed, so
a fresh `apiToken` retries. What could break: a consumer whose `gateway` prop identity changes
every render would previously stop requesting after the first failure and now still does, because
the failed-attempt key covers that. Covered by seven unit tests in `useGateway.spec.ts` and by
`load-config.spec.ts` "onAuthExpired fires on 401".

**`payment-tokenization/src/@types/gateway.ts`** - adds the optional `onAuthExpired` to
`UseGatewayParams`. Optional, so no consumer has to change. This is what gives the new
`useGateway.spec.ts` cases teeth: they do not compile against `main`.

**`payment-tokenization/src/components/CardTokenForm.tsx`** - forwards `onAuthExpired` to
`PaymentCardForm` and stops hardcoding `validateOnBlur={true}`, using `props.validateOnBlur ?? true`
so the old default is preserved. Nothing can break: no current consumer passes `validateOnBlur`
(see the correction below). The handler is a new function each render, which is safe because
`useGateway` keeps it in a ref and does not depend on it.

**`payment-tokenization/src/components/PaymentCardForm.tsx`** - destructures `onAuthExpired` and
passes it to `useGateway`. On `main` the SDK's own `TokenexCardForm` already passed
`onAuthExpired: () => {}`, which was silently dropped here; this wires it up. Covered by the same
tests as `useGateway.ts`.

Twelve DOM / test-id files on 492 only:

**`payment-sdk/.../payment-element/PaymentElement.tsx`** - `psdk-root` on the scope div,
`psdk-method-list` on the accordion, `psdk-method-<name>` per accordion item, and the loading
branch returns a `hidden` div with `psdk-loading` instead of `null`. The `hidden` div is the one
consumers can see: it renders where nothing rendered before. It contributes no layout box and
BEng's zero-height retry only runs after `onRender`, which has not fired during loading, so it is
inert there (verified against `PaymentComponent.tsx`'s `scheduleHeightCheck`). Covered by every
spec that waits on `psdk-root`.

**`payment-sdk/.../CreditCard/GenericCardForm.tsx`** - the processor branch is now wrapped in
`<div data-testid="psdk-card-form">`. A new block element between the accordion panel and the card
form is the other consumer-visible DOM change. BEng's payment CSS
(`styles.module.scss`) uses descendant selectors for `.TabsContainer`/`.TabContainer` and
`.CardNumberContainer .Input`, and its only child combinators sit below `.Input`, so the wrapper
does not break any of them. Covered by 27 selector-based e2e tests that fail when it is removed.

**`payment-sdk/.../ui-elements/FailedToLoad.tsx`** and **`Slot.tsx`** - attributes only
(`psdk-error` on the alert, `psdk-card-slot-top`/`-bottom` on the slot box). Nothing else changes.
Covered by `boot-settings.spec.ts` "settings 500 error" and the slot tests.

**`payment-sdk/src/index.ts`** and **`payment-tokenization/src/index.ts`** - export `TEST_IDS`.
New public API on both packages; nothing else changes.

**`payment-sdk/src/testIds.ts`**, **`payment-tokenization/src/testIds.ts`** - the id tables. The
never-rendered `fieldError` entries were removed on this pass.

**`payment-tokenization/.../CardReaderWrapper.tsx`** - wraps `<CardReader/>` in a `hidden` span
carrying `ptok-card-reader-active`. Safe: `CardReader` returns `null` and listens on `document`
(`packages/card-reader/src/CardReader.tsx:234`), so there is nothing to hide and no focus to lose.
Covered by `card-reader.spec.ts`.

**`payment-tokenization/.../RenderComponent.tsx`** - forwards a `data-testid` from the field props
onto the container when one is present. Additive and conditional.

**`payment-tokenization/.../ui/CardBrandIcon.tsx`** - replaces the literal `cardbrand-icon` with
`TEST_IDS.brandIcon`, which has the same value. No behaviour change, QA's existing selector holds.

**`payment-tokenization/.../ui/FailedToLoad.tsx`** - adds the `ptok-failed-to-load` id. On this
pass it was changed to use the exported constant instead of repeating the literal.

Unit tests:

**`payment-sdk/src/__tests__/payload-contract.spec.tsx`** (new, 339 lines) - mounts the built
`dist/index.js` in jsdom and snapshots the settings request for the BEng, PBL and gx prop sets plus
an ebanking `onSubmit` round trip. It self-skips when `dist/` is missing and `pretest` in
`package.json` builds it, so `npx jest` alone skips it but `npm test` does not. Confirmed it runs
and passes in CI (run 34539533295, `payment-sdk` 195 passed / 1 skipped, `PASS
src/__tests__/payload-contract.spec.tsx`). The `pretest` guard is `test -d dist || npm run build`,
which only checks that `dist` exists - a stale `dist` satisfies it (see findings).

**`payment-tokenization/.../useGateway.spec.ts`** - five 401 cases before this pass, seven after.
All run in CI: the package's `test` script is `jest --testNamePattern="\[CRITICAL\]"` and the
describe is `[CRITICAL] useGateway`.

**`payment-sdk/.../CreditCardForm.spec.tsx`** - two cases added on this pass for the settle
guarantee.

CI, config and docs: the `e2e` job added to `on-push-or-pull-request-to-main.yml` and the new
`e2e-stage.yml` (`workflow_dispatch` only); `turbo.json` wiring for `@cloudbeds/psw-e2e-tests`;
the `e2e` commitlint scope; `.gitignore` entries for Playwright artifacts; the `psw` e2e commands;
`payment-sdk`'s `pretest`; and `payment-element-webcomponent`'s Playwright port moved 3001 -> 3005
(unexplained in the PR body, harmless, presumably a port clash).

### e2e package - what the read found

The suites are stronger than section 3.4 of the review doc describes: "env selects ApiHosts" now
loops all six envs, the SPE gate is covered in both directions across seven tests, and the
`frontError` escape test now proves the routing through the `localAnswers` registry instead of
guessing. The remaining problems are in the findings table.

Tier 1 is not fully hermetic: `routeThirdParties` stubs LaunchDarkly, Google Fonts, TokenEx and
PayPal, but not `js.stripe.com`. The card specs load real Stripe.js over the network, which is
why the axe `frame-title` flake exists at all. That is deliberate (the card tests need real Stripe
Elements) and is recorded, not changed.

---

## Corrections to the earlier docs

1. **PR 493 review, commit 2**: "BEng's payment flow hangs with no user feedback beyond the
   `onError` callback." The `onError` callback *is* BEng's recovery path. `CreditCardForm` calls
   `onError` before every one of the three error returns; that reaches
   `PaymentProcessor.tsx:162` -> `Payment.tsx`'s `handlePaymentError`, which releases
   `loadingCallbackRef` and clears the processing state. BEng also discards the resolved value
   (`Payment.tsx:284` is `await paymentProcessorRef.current?.submit()`). The unresolved promise was
   a real leak but not a user-visible hang for BEng. PBL benefits slightly more: it awaits
   `submit()` before emitting `PaymentComplete`, which only stops the Pay button spinner that
   `FormError` had already stopped.

2. **PR 493 review, commit 4**: "MFD's folio card form sets `validateOnBlur` based on user
   preference. This was overridden silently." MFD does not pass `validateOnBlur` at all -
   `CardForm.vue:299-330` mounts the component with theme, env, mode, apiToken, lang, propertyId,
   gateway and labels, and no validation options. The passthrough is correct and forward-looking
   but is a no-op for every consumer today. The SDK's `TokenexCardForm` does pass
   `validateOnBlur: false`, but through `PaymentCardForm` directly, not `CardTokenForm`, so it was
   never overridden either.

3. **PR 493 review, commit 4, on Greptile's P1**: "technically true but benign". It was neither
   benign nor the whole problem. The superseded-request fix that landed in `79d6f6ec` is right,
   and the `apiToken` swap Greptile describes cannot happen from MFD today (the token is fetched
   once at mount), but chasing it turned up the defect below: the hook could not recover from a
   401 at all.

---

## Findings

| # | File | Finding | Action | Commit |
| --- | --- | --- | --- | --- |
| 1 | `payment-tokenization/src/hooks/useGateway.ts` | The skip guard was `provider \|\| error`, so once a 401 set the error the hook never requested again. A consumer that reacts to `onAuthExpired` by re-authenticating and passing a fresh `apiToken` stays stuck on the old error - the feature the PR ships cannot be used as intended. Reproduced with a failing test first. | Fixed: the skip is keyed on the credentials that failed, so the same `env\|propertyId\|apiToken` is not retried and new ones are; the stale error clears when a new request starts. Two tests added. | `32db8e01` (493), merged to 492 |
| 2 | `payment-sdk/.../CreditCardForm.tsx` | `submit()` still had three paths that never settled: the internal re-`trigger()` returning false, no `onSubmit` prop, and anything that throws - including a consumer `onError` that throws, which is reachable because `submitErrorHandler` calls `onError` before it resolves. | Fixed: settle guard plus a `finally` fallback. Two unit tests; the first fails (times out) on the previous code. | `077a6b7f` (493), merged to 492 |
| 3 | `payment-sdk/.../Bank/BankForm.tsx` | The ref type still declares `submit: () => void` although it now returns a promise, so the improvement is invisible to TypeScript consumers. | Attempted and reverted: widening it breaks the webpack build, because `PaymentElement.tsx:572` and `:635` cast the form ref to `LegacyRef<{submit: () => void}>` and `LegacyRef` is invariant. Fixing it properly means editing `PaymentElement.tsx`, which is a 492 file, so it would cross the behaviour/test-id split. **Left open.** | `0259a368` (revert) |
| 4 | `e2e-tests/src/fixtures.ts` | `'[PT]'` was in the base console allowlist. That is the prefix `createLogLocal` puts on every payment-tokenization message, so `consoleGuard` was blind to everything that package logged - the opposite of what the tokenization suite is for. | Fixed: out of the base list; concrete messages listed by their own text; the pay-by-link project keeps `[PT]` through `use` in the config because those specs emit it deliberately. | `4a3fdbaf` (492) |
| 5 | `payment-tokenization/.../TokenexIFrameControl.tsx` | Surfaced immediately by #4: `validate()` logs `error` "Validation timeout/error" for an ordinary invalid field. The TokenEx iframe answers `isValid: false`, `asyncInterval` rejects on `false`, and the catch cannot tell that from an iframe that never answered. Behaviour is right (`validate` resolves false, no added latency - `asyncInterval` rejects on the first tick) but every invalid field reports an error to whatever collects them. | **Left open**: shipped code outside the 7 files. Allowlisted by name in `fixtures.ts` with the reason, so the guard stays strict for everything else. | recorded only |
| 6 | `e2e-tests/src/pages/PayByLinkApp.ts` | Four `catch { await route.abort(); }` blocks. A request still in flight at test end makes the proxy fetch reject and the abort land on a route Playwright has already closed - the `flags.spec.ts` teardown failure from the five-repeat run. | Fixed: `abortQuietly` swallows the second rejection. | `83f46148` (492) |
| 7 | `e2e-tests/tests/pay-by-link/a11y.spec.ts` | The axe audit scanned the whole page including Stripe's untitled helper iframes, so `frame-title` failed 4 of 5 repeats. | Fixed: shared `auditAppDom` helper excludes `js.stripe.com` frames and the three named button frames. | `83f46148` (492) |
| 8 | `e2e-tests/src/urlHosts.ts` | `cloudbedsEscapes` filtered `isCloudbedsHost(u) && !isLocalhost(u)`. A hostname cannot be both, so the second clause could never remove anything - dead code, which eslint does not flag here. | Fixed: clause removed, and the then-unused `isLocalhost` with it. | `83f46148` (492) |
| 9 | `e2e-tests/playwright.config.ts`, `server/mock-api.js` | `reuseExistingServer: !isCI` means a local run silently uses whatever listens on 3105. This cost two days across the earlier passes. | Fixed: the server answers `/__e2e/info` with its repo root and a `globalSetup` refuses to run when that is not this checkout. Verified by pointing a 492 run at a mock API started from the 493 worktree: it fails fast naming both paths. | `0b92d152` (492) |
| 10 | `e2e-tests/.env.example`, `tests/stage/pbl-stage.spec.ts`, `README.md` | The staging PBL host default `paylink.cloudbeds-stage.com` does not resolve. | Fixed: `pay-by-link.cloudbeds-stage.com` in all three. | `9f5eb882` (492) |
| 11 | `e2e-tests/tests/stage/pbl-stage.spec.ts` | Every test pays the same `E2E_PBL_HASH`, and a link is consumed by the first payment. With `fullyParallel: true` and no local worker cap, two workers paid it at once during the staging run and the backend answered 500. | Fixed: `test.describe.configure({ mode: 'serial' })`. | `9f5eb882` (492) |
| 12 | `e2e-tests/tests/pay-by-link/errors.spec.ts` | "mapping URL uses ?hash= parameter for PBL" asserted `mappingRequests().length === 0`, the opposite of what the name promises. The `?hash=` format is covered in the payment-sdk suite. | Fixed: renamed to "primed `__api_domain` short-circuits the mapping call entirely". | `fd3c97c4` (492) |
| 13 | `payment-sdk/src/testIds.ts`, `payment-tokenization/src/testIds.ts` | `psdk-field-error` and `ptok-field-error-*` were exported but never applied to any element; the e2e page object finds field errors through the field wrapper instead and says so. The earlier doc left them because "removing the export would be an API change on a published package" - but neither package has shipped `TEST_IDS` yet, so this was the last free moment to remove them. | Fixed: both removed. `ptok/ui/FailedToLoad.tsx` also now uses `TEST_IDS.failedToLoad` instead of repeating the literal. | `426b93b6` (492) |
| 14 | `e2e-tests/src/fixtures.ts` | Remaining broad allowlist entries: `'Failed to load resource'` and `'net::ERR'` match any failed request anywhere. | **Left open**: narrowing them needs per-spec opt-ins across the pay-by-link suite, which could not be run locally on this pass (port 3000 held). | recorded only |
| 15 | `packages/payment-sdk/package.json` | `"pretest": "test -d dist || npm run build"` only checks that `dist` exists. A stale `dist` satisfies it, so `payload-contract.spec.tsx` can run against an old bundle and pass while the source is broken. | **Left open**: making it freshness-aware means a turbo `dependsOn` change that would slow every `npm test`. Worth a follow-up. | recorded only |
| 16 | `packages/payment-tokenization/package.json` | Pre-existing, not from these PRs, but it changes how much the Jest gate proves: `"test": "jest --testNamePattern=\"\\[CRITICAL\\]\""`, so CI runs 205 of 989 tokenization tests. Verified from the CI log (run 34539533295: "784 skipped, 203 passed"). The PR's new `useGateway` tests are inside `[CRITICAL] useGateway`, so they do gate; most of the package does not. | **Left open**: repo-wide decision, outside this ticket. | recorded only |
| 17 | `.github/workflows/e2e-stage.yml` | Does not pass `E2E_STAGE_PT_PROPERTY_ID` or `E2E_STAGE_PBL_BASE`, so a dispatched staging run uses the defaults. The PBL host default is now correct (#10); the tokenization property still falls back to whatever `E2E_STAGE_PROPERTY_ID` is, which routes to Stripe for 177070 and cannot exercise the TokenEx path. | **Left open**: the tokenization staging spec cannot pass from a localhost origin anyway (staging refuses a TokenEx auth key for `localhost`), so plumbing the input alone would not make it runnable. | recorded only |
| 18 | `packages/e2e-tests` tier 1 | `js.stripe.com` is not stubbed, so the card specs depend on Stripe's CDN being reachable. | **Left open** and deliberate: the card tests need real Stripe Elements. | recorded only |
| 19 | `e2e-tests/server/fixtures/gateway.tokenex*.json` | Both modelled a wrapped `{success, data:{gateway, gatewayConfig}}` response the API never returns. `transformPropertyGatewayApiResponse` found no card processor in it and fell through to its `{tokenex:true}` fallback, so every tier 1 TokenEx scenario ran the fallback branch rather than a real dLocal response. | Fixed: both regenerated from the staging body captured for property 923344 on 2026-09-09 (processor array, `payment_method`, `credit_card_settings`), credentials replaced with placeholders. | `24bb2e18` (492) |
| 20 | `e2e-tests/server/fixtures/gateway.unknown.json` | Referenced by no spec - a dead fixture. | Fixed: removed. | `24bb2e18` (492) |
| 21 | `e2e-tests/server/fixtures/settings.multi.json` | `pay_pal.processor` was `"stripe"`; staging returns `"paypal"`, which `settings.paypal.json` already had. | Fixed. | `24bb2e18` (492) |
| 22 | `e2e-tests/server/fixtures/pbl/*.json` | The `load.*`, `pay.*` and `status.*` families still carry invented key names (`guestEmail`, `cardholder`, `cardNum`, `paidAt`, `remains`), wrong types (`amount` as a string, ids as numbers), and a decline modelled as `success:false, status:"declined"` where staging returns `success:true, status:"failed", error_message`. | **Left open**, deliberately. Making the decline fixture truthful turns the tier 1 decline test red, because it would expose known open bug #1 - and that whole family only drives the pay-by-link project, which could not be run on this machine (port 3000 held). Regenerating it blind and relying on CI would mean pushing a red PR to expose a bug this pass is not allowed to fix. It needs its own change, alongside the PBL decline fix. | recorded only |
| 23 | `e2e-tests/server/fixtures/settings.*.json` | `min_amount` is an integer in every fixture and a float (`0.5`) on staging. | **Left open**: JSON has one number type, so the only way to model float-ness is to use fractional values - and the `10` / `50` / `5000` values in these fixtures are deliberate scenario boundaries the min-amount specs assert around. Trading real coverage for a type nicety is not worth it. | recorded only |

---

## Gate results

Run on 2026-09-11 from fresh detached worktrees of each branch with `npm ci`. Both branches were
already checked out elsewhere (`repos/payment-sdk-workspaces` on 492,
`.worktrees/PAYM-17589-fixes` on 493), so `--detach` was used and pushes went to the branch refs
by name.

### PR 493 (`0259a368`)

| Gate | Result |
| --- | --- |
| `./psw paf` | Clean. Reformatted the three pre-existing `payment-tokenization/demo` files; reverted, since they are unrelated to this PR (492 already carries that reformat as `8e9f1b20`). |
| `npm run lint:check` | 7/7 tasks pass |
| `npm run build` (turbo, all packages) | 8/8 pass |
| `payment-sdk` `npx jest --ci` | 193 passed, 1 skipped, 194 total (was 191/1; +2 new) |
| `payment-tokenization` `npm test` (the CI command) | 205 passed, 784 skipped, 989 total (was 203; +2 new) |
| CI on the PR | 9/9 pass |

### PR 492 (`0b92d152`)

| Gate | Result |
| --- | --- |
| `./psw paf` | Clean |
| `npm run lint:check` | 8/8 tasks pass |
| `packages/e2e-tests` `npm run lint:check` | Clean (`--max-warnings 0`) |
| `npm run build` (turbo, all packages) | 8/8 pass |
| `npm run build:harness` | Pass |
| `payment-sdk` `npm test` | 197 passed, 1 skipped, 198 total (includes `payload-contract.spec.tsx`, which needs `dist`) |
| `payment-tokenization` `npm test` | 205 passed, 784 skipped, 989 total |
| `pay-by-link` `npm test` | 45 passed |
| Playwright `--project=payment-sdk --project=tokenization` | **128 passed, 2 skipped, 0 failed** (the 2 documented skips). Re-run after the fixture regeneration: same result. |
| Playwright `--project=pay-by-link` | **SKIPPED locally - not run.** Port 3000 is held by an `rsbuild-node` dev server started 2026-09-04 from the main checkout (pid 91362). Per the run instruction it was reported rather than killed. **Covered by CI**: the "E2E tests" job at head `0b92d152` passed in 5m37s and runs all three projects, so the `a11y.spec.ts`, `PayByLinkApp.ts` and `[PT]`-scoping changes are verified there. |

The tokenization suite failed 10 tests on the first run after the `[PT]` allowlist change. Every
failure was the same newly-visible message, `[TokenexIFrameControl.tsx] validate :: Validation
timeout/error: undefined` (finding #5). After allowlisting that one message by name with its
reason, the suite is green.

`globalSetup` was verified directly rather than by inference: a mock API started from the 493
worktree was left listening on 3105 and a 492 run against it failed with

```
A mock API is already listening on port 3105, but it was started
from a different checkout, so it serves that checkout's fixtures and bundles.
  running:  /private/tmp/psw-pass3-493/packages/e2e-tests/server/mock-api.js
  expected: /private/tmp/psw-pass3-492
```

The `pay-by-link` a11y and `PayByLinkApp` changes were **not executed locally** for the reason
above. They are typechecked and linted; CI's E2E job is the verification.

Worktrees `/tmp/psw-pass3-492` and `/tmp/psw-pass3-493` were removed after the run.

---

## BEng-specific changes

Everything a booking-engine consumer can observe, with the file and line that observes it.
`repos/bookingengine-front` paths.

| Change | What BEng does with it | Observer |
| --- | --- | --- |
| Mapping fallback is per env | BEng passes `env: getPaymentEnv()`, which returns `'local' \| 'dev' \| 'stage' \| 'prod'` - all four keys exist in the new record. Before, a stage mapping outage sent the next settings request with a staging Bearer token to `api.cloudbeds.com`. | `src/business-layer/utils/payment.ts:18-23` (`getPaymentEnv`), `:112` (`env:`) |
| `submit()` resolves on error instead of hanging | Nothing changes for BEng: it discards the value and `onError` is what releases the page. The leak is gone. | `src/view-layer/pages/Property/Payment/Payment.tsx:284` (`await ...submit()`, value discarded); `src/view-layer/components/Payment/PaymentProcessor.tsx:162-167` -> `Payment.tsx:159-168` (`handlePaymentError`) |
| `submit()` always settles (this pass) | Same: closes the remaining pending-promise paths. No behaviour change BEng can see, because `onError` already fires on all of them. | as above |
| `paymentMethod` populated for ebanking | **Not observable.** `convertPaymentSubmitData` only reads `data.paymentMethod` when `isPaymentSubmitData(data)` is true, which needs `paymentMethodHash` and `paymentMethodId`; the ebanking payload has neither, so it falls through and `paymentData.method` still comes from BEng's own store. | `src/view-layer/components/Payment/PaymentProcessor.tsx:39-53`; `src/data-layer/types/Payment.ts:47-52` (`isPaymentSubmitData`) |
| `<div data-testid="psdk-card-form">` around the card form | New block element inside the accordion panel. BEng's payment CSS uses descendant selectors (`.TabsContainer .TabContainer`, `.CardNumberContainer .Input`) and its only child combinators sit below `.Input`, so nothing breaks. | `src/view-layer/components/Payment/styles.module.scss:3-40` |
| `hidden` `psdk-loading` div while settings load | Replaces `return null`. No layout box, and BEng's zero-height retry only runs after `onRender`, which has not fired during loading. | `src/view-layer/components/Payment/PaymentComponent.tsx` (`scheduleHeightCheck`, `node.offsetHeight > 0`); `onRender` at `:143-156` |
| `data-testid` attributes throughout | Additive attributes only. `#card-number` / `#card-expiry` / `#card-cvc`, `.TabsContainer` / `.TabContainer` and `cardbrand-icon` are all unchanged, and `boot-settings.spec.ts` pins that contract explicitly. | `styles.module.scss` as above; QA's own selectors |
| `TEST_IDS` exported from both packages | New public API BEng could adopt. Two never-rendered entries were removed before publish. | n/a |
| LaunchDarkly env follows the `env` prop | Unchanged by these PRs - it is the PAYM-17309 fix already on `main`. `launchdarkly-env.spec.ts` on 492 pins the client id per env so it cannot regress. | `src/business-layer/utils/payment.ts:112` |

Not BEng-facing but on the same list for Step 3: `onAuthExpired` and `validateOnBlur` are
**MFD-facing only** (`CardTokenForm`, the web-component mount path). `CardForm.vue` passes neither
today, so both are no-ops until MFD adopts them. The SDK's TokenEx card path goes through
`PaymentCardForm` directly and is unaffected by the `CardTokenForm` change.

---

## Known open product bugs

For Step 2's "known open" section. None of these is fixed here.

1. **PBL v3 decline handling.** `postSubmitCardV3` in
   `pay-by-link/src/view-layer/components/forms/Form.tsx:283-321` reads `statusMessage` when
   `success` is `true`. A staging decline comes back `success: true, data.status: "failed",
   data.error_message: "Your card was declined."`, so the guest gets the generic error page and
   `/declined` never renders. Found in the tier 2 run. Pre-existing, needs its own ticket.
2. **PBL swallows SDK field errors.** `Form.tsx:520-532` only calls `handlePaymentError` when the
   error object has a `global` key. The SDK's card error paths send `{processPayment}`,
   `{createPaymentMethod}` or `{hashError}`, so PBL stops the spinner and shows no message. Found
   on this pass.
3. **`TokenexIFrameControl.validate()` reports an error for an ordinary invalid field** (finding
   #5). Not a latency bug - `asyncInterval` rejects on the first tick - but it makes a genuine
   iframe timeout indistinguishable from normal validation in whatever collects errors.
4. **Classic card flow cannot handle `stripe_confirmation_details`**; it resolves silently. Only
   the wallets and the Stripe Payment Element handle 3DS.
5. **`AllowCobadgedCards` is declared but never evaluated**; `preferredNetwork` applies always.
6. **`labels[shortLocale]` drops BEng's `cn` / `ua` / `vn` overrides** (BEng maps them to `zh` /
   `uk` / `vi`; the SDK looks up the raw prefix).
7. **`OxxoForm` navigates the current tab on `oxxo_voucher`** regardless of `redirectAction`.
8. **`isHostFormValid`, `slot`, `returnTokenOnly` outside card, `onCancel` outside PayPal** are
   dead or partial props.
9. **PayPal `done` next action with `onSuccess`** runs `onSuccess` before throwing.
10. **`useGateway` cannot recover a loaded provider.** Fixed for the error case on this pass, but
    once a provider is loaded the hook never re-requests, so a token refresh mid-session does not
    reload the gateway. No consumer does that today (MFD fetches the token once at mount), so it is
    recorded rather than changed - a consumer that needs it should remount.
11. **eslint in this repo does not flag unreachable code**, which is how the first split attempt's
    dead blocks passed `lint:check`. Finding #8 above is the same class.

---

## What is still owed

1. Merge 493, then 492. Both are green; both need an approving review
   (`mergeStateStatus: BLOCKED`).
2. Resolve the five review threads listed in Part A - each has a reply, but only a writer can mark
   them resolved.
3. Tickets for the open product bugs above, starting with #1 and #2.
4. The three follow-ups left open in the findings table: the `BankForm` ref type (#3, needs a
   `PaymentElement.tsx` change), the `pretest` freshness guard (#15), and the remaining broad
   console allowlist entries (#14).
5. The PBL fixture family (finding #22), which should be regenerated in the same change that fixes
   the PBL decline bug, since the truthful fixture is what makes that bug testable.
6. Everything in the knowledge dump's section 11 that this pass did not touch: publishing via
   `workflow_dispatch` and the post-release BEng staging check.

## Note on the captured staging bodies

`/tmp/claude-502/real-bodies` does still exist (23 files, captured 2026-09-09/10: settings x6,
`loadGuestPage` x3, `v3/pay` x3, hash x4, `checkPaymentStatus`, labels, terms, mapping,
`payments-configuration` x3). The gateway fixtures were regenerated from it (finding #19). It is
a scratch directory and will not survive a `/tmp` clean, so the PBL regeneration in finding #22
should either be done soon or the bodies moved somewhere durable first.
