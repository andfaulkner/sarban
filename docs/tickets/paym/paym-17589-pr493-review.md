# PAYM-17589 - PR 493 review

PR: https://github.com/cloudbeds/payment-sdk-workspaces/pull/493
Branch: `fix/PAYM-17589-sdk-tokenisation-behaviour-fixes` (base `main` at `f77bf899`)
Five commits: `a4442fd0`, `b5ccb688`, `28faa35a`, `e2e68d8e`, `818497c6`

Build: SDK and tokenization compile clean. Jest: 191 passed / 1 skipped (SDK), 985 passed (tokenization). Lint clean. Prettier warns only on the three pre-existing `payment-tokenization/demo` files.

---

## Commit 1 - fix(sdk): PAYM-17463 fall back to per-env mapping URLs (`a4442fd0`)

File: `packages/payment-sdk/src/queries/useMappingService.ts`

### A. Is it needed?

Yes. When the mapping service call failed (network error, timeout, 5xx), the catch block fell back to a single hardcoded `DefaultMappingUrls` pointing at production (`api.cloudbeds.com`, `hotels.cloudbeds.com`). A stage or dev SDK instance that hit a mapping outage would send the next settings request - with a staging Bearer token - to production hosts. PAYM-17463 tracks this as a bug ("Payment SDK should fail loudly when mapping service is unavailable"), status In Review.

Evidence: `boot-settings.spec.ts` on the e2e branch has a test "mapping failure falls back per env" that asserts the fallback URL matches the env and fails when the change is reverted (teeth-check step 3 in the validation doc).

Consumers that hit this path: every consumer goes through `useMappingService`. BEng passes `env` via `getPaymentEnv()` (payment.ts:18-23), which returns `'dev'`, `'stage'`, `'prod'`, or `'local'` - matching `EnvType` exactly. PBL sets env based on window.location hostname. Both hit this path on any mapping outage.

Verdict: **needed**.

### B. Is it correct?

- `EnvType` is `'prod' | 'stage' | 'dev' | 'local'`. `DefaultMappingUrls` has a key for each, plus the `|| DefaultMappingUrls.prod` fallback for safety. All four env values BEng passes are covered.
- `dev` mapping to stage hosts (`api.cloudbeds-stage.com`) is intentional: there is no separate dev API domain, and `MappingServiceUrl` already maps `dev` to the stage endpoint. The fallback matches.
- The `|| DefaultMappingUrls.prod` guard cannot mask a typo: `EnvType` is a union type, so any key passed to the hook is one of the four literal strings. The guard only fires if someone passes a string that is not in the record, which the type system prevents in TypeScript callers. Non-TS callers (unlikely but possible via the web component) get production as a safe default.
- localStorage overrides still win: `localStorage.getItem('__paym_sdk_api_url') || fallback.apiUrl` checks localStorage first.
- No change when the mapping call succeeds: the catch block is only reached on failure.

Verdict: **correct**.

### C. Impact

| What changed | Who sees it | Consequence when shipped | Risk if wrong | Consumer version bump needed |
| --- | --- | --- | --- | --- |
| Mapping fallback now per-env instead of always-production | BEng, PBL, PEW, MFD (via SDK) | A mapping outage on stage no longer leaks to prod; settings and payments stay within the correct environment | If the fallback hosts are wrong, the SDK fails to load settings after a mapping outage. Low risk: the hosts are the same ones `MappingServiceUrl` uses. | Yes, on next SDK publish |

### D. Jira

PAYM-17463 already tracks this. Status is In Review. The fix in this PR closes it. No new ticket needed.

---

## Commit 2 - fix(sdk): PAYM-17589 resolve CreditCardForm.submit() when tokenization fails (`b5ccb688`)

File: `packages/payment-sdk/src/components/payment-methods/CreditCard/CreditCardForm.tsx`

### A. Is it needed?

Yes. `CreditCardForm.submit()` returns a `new Promise(resolve => ...)` where `submitPromiseResolve.current = resolve`. On the happy path, the resolve fires after `onSubmit` and `nextActionHandler`. But on three error paths (token error, createPaymentMethod error, hash error), the function returned early after calling `onError` without ever calling `resolve`. The promise never settled. Any consumer that `await`s `submit()` would hang forever.

BEng hits this path: `PaymentProcessor.tsx:237` calls `return paymentComponentRef.current.submit()` and `Payment.tsx:284` does `await paymentProcessorRef.current?.submit()`. If the Stripe tokenization fails (network error, card declined at token level, malformed response), BEng's payment flow hangs with no user feedback beyond the `onError` callback.

Evidence: `card-stripe.spec.ts` on the e2e branch has a test "a failed hash request is reported to /error" that fails when the resolve blocks are removed (teeth-check step 3). The `guest-billing-l10n-theme.spec.ts` tests also depend on `submit()` resolving on error.

Verdict: **needed**.

### B. Is it correct?

The three new `submitPromiseResolve.current({success: false, errors: {...}})` blocks:

1. Token error (line 387): fires before the `return` at line 394. Error key is `processPayment`, matching the key `onError` uses on the same branch.
2. createPaymentMethod error (line 418): fires before the `return` at line 424. Error key is `createPaymentMethod`.
3. Hash error (line 456): fires before the `return` at line 462. Error key is `hashError`.

All three check `if (submitPromiseResolve.current)` - resolve is only set when `submit()` is called via the imperative handle, so direct internal form submissions (which don't go through `useImperativeHandle`) skip it safely.

`onError` still fires first on every path - the resolve blocks are appended, not replacing the error callback.

Resolve happens at most once per submit: `submitPromiseResolve.current` is set to `resolve` at the start of each `submit()` call. The `submitPayment` function hits exactly one of the three error returns or the success path, never more than one.

Error keys (`processPayment`, `createPaymentMethod`, `hashError`) match what the existing `onError` calls use. BEng reads the `success` field; PBL uses the SDK via `pay-by-link/src/view-layer/components/forms/Form.tsx` which calls `submit()` and checks `success`.

The `t('paymentMethodError')` key exists in both `en.ts` (line 60) and `es.ts` (line 64).

The misplaced-hunk defect from the first split attempt (resolve blocks after `return;`) is not present. All three resolve blocks are correctly before their respective `return` statements.

Verdict: **correct**.

### C. Impact

| What changed | Who sees it | Consequence when shipped | Risk if wrong | Consumer version bump needed |
| --- | --- | --- | --- | --- |
| `submit()` resolves `{success: false, errors}` on three error paths that previously hung | BEng, PBL | `await submit()` no longer hangs on tokenization, payment method, or hash errors; consumers can react to `success: false` | If the resolve fires twice, the second call is ignored (Promise semantics). If the error shape is wrong, consumers see `undefined` in error fields. Low risk. | Yes, on next SDK publish |

### D. Jira

This is user-visible: BEng's payment page hangs when Stripe tokenization fails. But the scenario requires a Stripe-side failure that is not common in production. Track under PAYM-17589 - no separate ticket needed. QA should verify that a failed card (use `4000000000000002` in staging) returns control to BEng instead of hanging.

---

## Commit 3 - fix(sdk): PAYM-17589 return the BankForm submit promise and pass paymentMethod (`28faa35a`)

File: `packages/payment-sdk/src/components/payment-methods/Bank/BankForm.tsx`

### A. Is it needed?

Yes, two bugs.

1. `submit()` in the `useImperativeHandle` block called `handleSubmit(submitHandler, submitErrorHandler)()` without a `return`, so `submit()` returned `undefined` instead of the promise. Any consumer that `await`s `submit()` on an ebanking payment resolves immediately with `undefined`.

2. The prop was destructured as `pm` while the parent (`PaymentElement.tsx:563`) passes `payMethod={payMethod}`. The component's own type declared `pm?: string`. So `pm` was always `undefined`, and `paymentMethod` in the `onSubmit` response was always `undefined`.

BEng passes `payMethod` to the SDK's PaymentElement at the PaymentFormComponent level. Other form components (PayPalForm, GooglePayForm) already destructure `payMethod` correctly.

Evidence: `methods.spec.ts` on the e2e branch has an ebanking submit test that fails when the fix is reverted (teeth-check step 3). A BankForm unit test also goes red.

Verdict: **needed**.

### B. Is it correct?

- The type changed from `pm?: string` to `payMethod?: string`. Grep confirms `PaymentElement.tsx:563` passes `payMethod={payMethod}`. No caller passes `pm=` anywhere in the SDK. PayPalForm and GooglePayForm both use `payMethod` - this aligns BankForm with them.
- `return handleSubmit(submitHandler, submitErrorHandler)()` returns react-hook-form's `handleSubmit` return value, which is a `Promise<void>`. This matches the imperative `submit()` contract. BEng's `submit()` call chain (`Payment.tsx:284 -> PaymentProcessor.tsx:237 -> PaymentComponent.tsx:167`) uses the return value as a boolean-ish check.
- Nothing else destructured `pm` - the entire BankForm component and its callers only used `pm` in the type declaration and the destructuring.

Verdict: **correct**.

### C. Impact

| What changed | Who sees it | Consequence when shipped | Risk if wrong | Consumer version bump needed |
| --- | --- | --- | --- | --- |
| `submit()` returns its promise; `paymentMethod` is populated in `onSubmit` response | BEng (ebanking method) | BEng can `await submit()` on ebanking; `onSubmit` data includes `paymentMethod: "ebanking"` instead of `undefined` | If BEng's backend relied on `paymentMethod` being absent for ebanking payments, it would see a new field. Very low risk - the field was always intended. | Yes, on next SDK publish |

### D. Jira

Low user visibility on its own (ebanking is not heavily used). Track under PAYM-17589.

---

## Commit 4 - fix(pt): PAYM-17589 surface gateway config 401 through onAuthExpired, pass validateOnBlur (`e2e68d8e`)

Files: `packages/payment-tokenization/src/hooks/useGateway.ts`, `packages/payment-tokenization/src/@types/gateway.ts`, `packages/payment-tokenization/src/components/CardTokenForm.tsx`, `packages/payment-tokenization/src/components/PaymentCardForm.tsx`

### A. Is it needed?

Yes. When `payments-configuration/v1.0/property` returned HTTP 401 (expired session), the error was caught by `fetchGatewayConfig`'s catch block, logged as "Cannot load gateway config", and returned `null`. The caller in the effect's `.then` set `setLoadError('Bad response from configuration service')` and the form showed `FailedToLoad`. MFD's folio card form (`CardForm.vue`, `CardTokenizationComponent`) had no way to know the session had expired and could not prompt a re-login.

The `validateOnBlur` change: `CardTokenForm` hardcoded `validateOnBlur={true}`, ignoring whatever the consumer passed. MFD's folio card form sets `validateOnBlur` based on user preference. This was overridden silently.

Evidence: `load-config.spec.ts` has "onAuthExpired fires on 401 from gateway config call" and `fields-validation.spec.ts` has "validateOnBlur false - does not validate on blur", both failing when reverted (teeth-check step 3).

MFD consumers: `mfd-core/src/components/CreditCards/CardForm.vue` and `mfd-common/src/components/CardTokenizationComponent` do not yet pass `onAuthExpired` or `validateOnBlur` - they will after a tokenization package bump. The props are optional, so existing consumers compile without changes. The SDK's own `TokenexCardForm.tsx` already passes `onAuthExpired: () => {}` and `validateOnBlur: false`.

Verdict: **needed**.

### B. Is it correct?

**useGateway.ts - 401 detection and re-throw:**
- `fetchGatewayConfig` now checks `response.status === 401` before the `!response.ok` check and throws `Object.assign(new Error('Unauthorized'), { status: 401 })`. This is inside the try block.
- The catch block checks `if (_error?.status === 401) throw _error` to re-throw the 401, letting all other errors (network, 5xx, parse) continue to return `null` as before.
- In the effect's `.catch`, a 401 calls `onAuthExpiredRef.current?.()` then sets `setLoadError`. `setLoadError` runs unconditionally after the callback, so the form shows the error state even if the callback does something.
- 404 still yields `{}` (the `response.status !== 404` check is below the 401 check, so a 404 is not caught).
- Non-401 failures: `fetchGatewayConfig` returns `null`, the `.then` sets the load error. `.catch` only runs on a thrown error, which only happens for 401. Other status codes that are `!response.ok` throw "Network response was not ok", which the catch converts to `null`.

Wait - let me re-read this. The `catch` in `fetchGatewayConfig` checks `if (_error?.status === 401) throw _error` and otherwise returns `null`. The `throw` propagates to the caller's `.catch`. But for non-401, non-404 failures: `!response.ok` throws "Network response was not ok", the catch sees no `.status === 401`, returns `null`. The `.then` gets `null`, sets load error. Correct.

**useLayoutEffect vs useEffect for the ref:**
The `onAuthExpiredRef` is written from `useLayoutEffect`, which runs synchronously during the commit phase, before passive effects flush. If a 401 rejection settles in a microtask between the commit and the passive-effect flush, `useLayoutEffect` guarantees the ref is updated, while `useEffect` would not. In practice this matters when `onAuthExpired` changes (e.g., MFD re-renders with a new callback) and the fetch promise settles in the same render cycle. It is a defensive correctness fix. It does not matter in RTL testing (the event loop is synthetic) but it matters in real React rendering.

**onAuthExpired is optional:** The type `onAuthExpired?: () => void` makes it optional. Existing callers (SDK's `TokenexCardForm`, MFD) compile without it. The ref starts as `undefined` and `onAuthExpiredRef.current?.()` safely no-ops.

**CardTokenForm.tsx:**
`onAuthExpired` is destructured from `props` (line 200-202: `const onAuthExpiredHandler = () => { props.onAuthExpired?.(); }`), passed to `PaymentCardFormComponent` at line 246. Not inside a comment, not shadowed. `validateOnBlur={props.validateOnBlur ?? true}` keeps the old default of `true` when the consumer does not pass the prop, but respects an explicit `false`.

**PaymentCardForm.tsx:**
`onAuthExpired` is destructured from props at line 153 and passed to `useGateway` at line 241. Not inside a comment, not shadowed. `validateOnBlur` was already a prop on `PaymentCardForm` (line 141: `validateOnBlur = false`); the change is in `CardTokenForm` above.

**Greptile's findings:**
Greptile flagged two issues: (1) stale-request auth notification - if gateway inputs change while a request is pending, the old request's 401 fires the latest callback. This is technically true but benign: the callback is idempotent (it tells MFD the session is expired, which is still true), and the new request will also fail with 401. (2) If `onAuthExpired` throws, `setLoadError` is skipped. True - but a consumer callback throwing is a consumer bug, and wrapping it in try/catch would swallow real errors. Acceptable.

Verdict: **correct**.

### C. Impact

| What changed | Who sees it | Consequence when shipped | Risk if wrong | Consumer version bump needed |
| --- | --- | --- | --- | --- |
| 401 from gateway config calls `onAuthExpired` callback | MFD folio (after bump), SDK internal TokenexCardForm | MFD can detect expired sessions during card form load and prompt re-login instead of showing a generic error | If callback throws, `setLoadError` is skipped. Low risk: consumer responsibility. | Yes, on next tokenization publish |
| `validateOnBlur` forwarded from `CardTokenForm` instead of hardcoded `true` | MFD folio (after bump) | Consumers can control blur validation behavior. Default stays `true` so no change for existing users. | None - default preserved. | Yes, on next tokenization publish |

### D. Jira

The 401/onAuthExpired fix is the most important change for MFD. It should get its own ticket once MFD is ready to adopt it (it requires a tokenization package bump and changes in `CardForm.vue`/`CardTokenizationComponent` to pass the callback). Recommend a new ticket: "MFD folio: surface expired-session error from payment-tokenization via onAuthExpired". Track the code change itself under PAYM-17589.

---

## Commit 5 - test(pt): PAYM-17589 cover the 401 onAuthExpired path in useGateway (`818497c6`)

File: `packages/payment-tokenization/src/hooks/__tests__/useGateway.spec.ts`

### A. Is it needed?

Yes. The validation doc's teeth-check (step 3) found that the existing `useGateway.spec.ts` (582 lines, 18 tests) passed 18/18 with the 401 feature reverted - there was no unit test for the new behaviour. The three new tests fill that gap.

Evidence: the three tests pass `onAuthExpired` to `useGateway`, which requires the `UseGatewayParams` type to include it. On `main`, `UseGatewayParams` lacks `onAuthExpired`, so these tests do not compile against `main`. They have teeth by construction.

Verdict: **needed**.

### B. Is it correct?

Test 1 ("calls onAuthExpired once and sets the load error on a 401"): mocks fetch to return `{ok: false, status: 401}`, passes `onAuthExpired` spy, asserts it is called once and `result.current.error` is set. This exercises the full 401 path: `fetchGatewayConfig` throws, the effect's `.catch` calls the ref, and `setLoadError` fires.

Test 2 ("does not call onAuthExpired for a non-401 failure"): mocks fetch to return `{ok: false, status: 500}`, asserts `onAuthExpired` is never called but `error` is still set. This verifies the 401 check is specific.

Test 3 ("invokes the latest onAuthExpired, not the one captured when the request started"): creates a pending fetch promise, renders with callback `first`, rerenders with callback `second`, then settles the fetch with a 401. Asserts `second` is called and `first` is not. This exercises the `useLayoutEffect` ref update.

None depends on timers or ordering that could flake - they use `waitFor` with the callback pattern and settle promises explicitly.

The tests fail against `main`'s hook because the type lacks `onAuthExpired` (confirmed by reading `main`'s `gateway.ts`).

Verdict: **correct**.

### C. Impact

| What changed | Who sees it | Consequence when shipped | Risk if wrong | Consumer version bump needed |
| --- | --- | --- | --- | --- |
| Three unit tests for the 401 path | Developers (CI gate) | The 401 behaviour is pinned; regressions are caught by Jest, not just e2e | None - test-only | No |

### D. Jira

No ticket needed. Test-only change under PAYM-17589.

---

## Summary table

| # | Commit | What changed | Who sees it | Consequence | Risk | Version bump |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `a4442fd0` | Mapping fallback per-env | BEng, PBL, PEW | Stage mapping outage stays in stage | Low | SDK publish |
| 2 | `b5ccb688` | `submit()` resolves on error | BEng, PBL | `await submit()` no longer hangs on card errors | Low | SDK publish |
| 3 | `28faa35a` | BankForm returns promise, reads `payMethod` | BEng | Ebanking submit works; `paymentMethod` populated | Very low | SDK publish |
| 4 | `e2e68d8e` | 401 -> `onAuthExpired`; forward `validateOnBlur` | MFD (after bump), SDK | MFD can detect expired sessions; blur validation respects consumer | Low | Tokenization publish |
| 5 | `818497c6` | Unit tests for 401 path | CI | Regression gate for 401 behaviour | None | No |

## Ticket proposals

1. **PAYM-17463** (existing, In Review): "Payment SDK should fail loudly when mapping service is unavailable." Commit 1 fixes it. Close it when PR 493 merges and the SDK is published.

2. **No new ticket** for commits 2, 3, 5. Track under PAYM-17589. These are internal quality fixes found by the e2e suite, not independently user-visible at a level that warrants separate tracking.

3. **New ticket (recommended)**: "MFD folio: adopt `onAuthExpired` from payment-tokenization to surface expired-session errors." This is not work in PR 493 itself but the consumer-side follow-up for commit 4. The tokenization package ships the prop; MFD's `CardForm.vue` and `CardTokenizationComponent` need to pass it. Draft:
   - Title: `MFD folio: surface expired-session error from payment-tokenization via onAuthExpired`
   - Description: After bumping `@cloudbeds/payment-tokenization` to the version containing PR 493, pass `onAuthExpired` from `CardForm.vue` and `CardTokenizationComponent` to the tokenization form. When the callback fires, show the session-expired message or trigger re-authentication. Currently a 401 from the gateway config endpoint shows a generic "Failed to load" error.

4. **PBL v3 decline bug** (not in this PR): `postSubmitCardV3` in `pay-by-link/src/view-layer/components/forms/Form.tsx` reads only `statusMessage` from the backend response when `success` is `true`. A decline comes back as `success: true, data.status: "failed", data.error_message: "Your card was declined."`, so the guest sees the generic error page instead of the `/declined` route. Pre-existing, found during tier 2. **Needs its own ticket now.** Draft:
   - Title: `PBL: v3 declined card shows generic error instead of the decline page`
   - Description: When the v3 pay endpoint returns a declined card (`success: true, status: "failed", error_message: "Your card was declined."`), `postSubmitCardV3` in `Form.tsx` checks `statusMessage` instead of `data.status` and `data.error_message`. The guest never reaches `/declined` and sees the fallback error page. Fix: check `data.status === "failed"` and read `data.error_message` to navigate to `/declined` with the message.

## Verdict

**Merge as is.** All five changes are needed, correct, and guarded by tests (e2e on branch 492, unit tests in commit 5). Build, Jest, and lint are clean. The three prettier warnings are pre-existing demo files. No blocking issues found.

Greptile's P1 (stale-request 401 fires the latest callback) is technically true but benign - the callback is idempotent. Greptile's P2 (callback exception skips `setLoadError`) is a consumer-responsibility edge case, not a blocker.

Merge 493 first, then 492. Publish SDK and tokenization via `workflow_dispatch` when ready. Consumers need version bumps: BEng for the SDK, MFD for tokenization.
