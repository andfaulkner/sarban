# PAYM-16506: Get Stripe Payment Elements to Display in Booking Engine

## Context

Stripe Payment Element was integrated into the Payment SDK (PAYM-15207) and piloted on Pay-by-Link. The Booking Engine should also render it to unlock additional payment methods like CashApp, but three issues block rendering:

1. **Stripe appearance crash** — the SDK's `generateStripeTheme` passes the entire multi-part Chakra `Form.baseStyle` object to Stripe instead of extracting `.container`, causing `IntegrationError: rules[".Input"].container should be a string`
2. **SDK LD environment mismatch** — PaymentSDK's LD key resolves to `dev-ga` on staging, but targeting for `feature.payment-processing.enable-stripe-payment-element` was only configured in `stage-ga`
3. **BENG flag not wired** — `enableStripePaymentElement` is hardcoded to `true` in BENG, with no feature flag gating for gradual rollout

The backend already supports CashApp and the confirmation token flow. No backend changes needed.

## Repos and Branches

| Repo | Base branch | Feature branch |
|------|------------|----------------|
| `payment-sdk-workspaces` | `main` | `feat/PAYM-16506-stripe-pe-beng-theme-fix` |
| `bookingengine-front` | `main` | `feat/PAYM-16506-stripe-pe-beng-flag` |

## Implementation

### Part 1: SDK theme sanitization (`payment-sdk-workspaces`)

#### 1A. Fix `.container` extraction

**File:** `packages/payment-sdk/src/utils/theme.ts`, line 76

The `else` branch currently returns the raw multi-part object. It needs to extract `.container` to match the function branch:

```
// Before (line 76):
: components?.Form?.baseStyle || {};

// After:
: components?.Form?.baseStyle?.container || {};
```

**Why this crashes:** BENG's `Form.ts` defines `baseStyle` as a plain object `{ container: {...}, helperText: {...}, requiredIndicator: {...} }`. The function branch (line 72-75) calls the function and extracts `.container`. The else branch passes the entire object to `prepareStripeCss()`, which populates `.Input` rules with nested objects. Stripe requires `{ [cssProperty]: string }` — all values must be strings.

PBL works because its `Form.ts` uses a `SystemStyleFunction`, so the function branch fires.

#### 1B. Add `sanitizeStripeRules` defense-in-depth (AC-3)

**File:** `packages/payment-sdk/src/utils/theme.ts`

Add a sanitization function that strips nested objects and coerces numbers to strings. Apply it where `peInput` is spread into `.Input` (line 151-153), and to the other rule objects for consistency:

- Strip any value where `typeof value === 'object'` (nested objects / arrays)
- Coerce `typeof value === 'number'` to `String(value)` (e.g. `fontWeight: 400` → `"400"`, `padding: 0` → `"0"`)
- Pass through strings unchanged

This handles cases the `.container` fix doesn't cover — e.g. Chakra pseudo-selectors (`_hover`, `_focus`) that survive `prepareStripeCss` as objects, or numeric values from theme definitions.

#### 1C. Tests

**File:** `packages/payment-sdk/src/utils/__tests__/theme.spec.ts` (new)

- `generateStripeTheme` with function-style `Form.baseStyle` — returns valid `.Input` with string values
- `generateStripeTheme` with plain-object `Form.baseStyle` containing `container`/`helperText`/`requiredIndicator` — returns only `container` styles, no nested objects
- `generateStripeTheme` with missing `Form.baseStyle` — returns empty `.Input`
- `sanitizeStripeRules` strips nested objects, coerces numbers, passes strings

### Part 2: BENG feature flag wiring (`bookingengine-front`)

#### 2A. Register the flag

**File:** `src/business-layer/feature-flags/FeatureFlag.ts`

Add to the `FeatureFlag` enum (alphabetically near other `enable*` entries around line 14):

```
enableStripePaymentElement = 'feature.booking-engine.enable-stripe-payment-element-beng',
```

#### 2B. Wire into PaymentComponent

**File:** `src/view-layer/components/Payment/PaymentComponent.tsx`

1. Import `FeatureFlag` and `useFeatureFlag`
2. Call `useFeatureFlag(FeatureFlag.enableStripePaymentElement)` inside the component
3. Replace the hardcoded `true` on line 249 with the flag value

### Part 3: LaunchDarkly configuration (manual, no code)

- **AC-1:** Toggle "Available on client-side SDKs" ON for `feature.booking-engine.enable-stripe-payment-element-beng` in the Booking Engine LD project (all environments)
- **AC-2:** Add property targeting for `feature.payment-processing.enable-stripe-payment-element` in the `dev-ga` environment to match `stage-ga` targeting

## Ordering

```
Part 1 (SDK fix) → publish SDK → Part 2 (BENG, consume new SDK version)
Part 3 (LD config) — can happen in parallel with Parts 1-2
```

1. **Part 1 first** — without the theme fix, Stripe crashes even with both flags enabled
2. **Part 3 in parallel** — LD config changes have no code dependency
3. **Part 2 after SDK publish** — BENG needs to consume the fixed SDK version; update `@cloudbeds/payment-sdk` in `package.json`

## Verification

1. **SDK unit tests** — run `npm run test:payment-sdk` after Part 1
2. **Local BENG integration** — run `./psw beng` to test SDK changes in Booking Engine with live reload
3. **Feature flag test** — add `"feature.booking-engine.enable-stripe-payment-element-beng": true` to BENG's `.local-feature-flags.json` to simulate flag ON locally
4. **End-to-end on staging:**
   - Navigate to a BENG payment page (e.g. `hotels.cloudbeds-stage.com/en/reservation/BKq6tT/payment`)
   - Enable both flags for the property in LD
   - Verify: Stripe Payment Element renders, CashApp appears in accordion, no `IntegrationError` in console
   - Verify: with flags OFF, existing payment methods (card, PayPal, bank transfer) still work
5. **Regression** — confirm PBL still works (the SDK changes are additive; PBL's function-style baseStyle path is unchanged)

## Risks

- **SDK version bump in BENG**: After merging Part 1, the SDK must be published and BENG's `package.json` updated. Use `./psw beng` for local testing first.
- **Sanitization over-stripping**: `sanitizeStripeRules` drops all nested objects. This is correct — Stripe doesn't support pseudo-selectors inside rules. But if a future theme relies on nested values surviving `prepareStripeCss`, they'd be silently dropped. The defense is that `prepareStripeCss` should resolve all valid Chakra tokens to strings.
- **Number coercion**: `fontWeight: 400` → `"400"` and `padding: 0` → `"0"` are valid CSS. For non-zero numeric values needing units, Chakra's token resolver should already produce strings like `"16px"`.
- **Other SDK consumers** (MFD via mfd-payments): The changes are additive/defensive. Existing consumers with function-style `Form.baseStyle` are unaffected. Worth confirming MFD's theme shape, but even plain-object themes would be fixed by the `.container` extraction.

## Critical Files

| File | Change |
|------|--------|
| `repos/payment-sdk-workspaces/packages/payment-sdk/src/utils/theme.ts` | Fix `.container` extraction + add sanitization |
| `repos/payment-sdk-workspaces/packages/payment-sdk/src/utils/__tests__/theme.spec.ts` | New test file |
| `repos/bookingengine-front/src/business-layer/feature-flags/FeatureFlag.ts` | Add flag enum entry |
| `repos/bookingengine-front/src/view-layer/components/Payment/PaymentComponent.tsx` | Wire flag to prop |

## Out of Scope

- Backend payment processing changes (already supports confirmation tokens)
- BENG `FeatureFlagManager.onReceiveFlagData()` missing `dispatchEvent('change')` (latent bug, separate ticket)
- Pay-by-Link changes (already working)
- New payment method onboarding in Stripe Dashboard
