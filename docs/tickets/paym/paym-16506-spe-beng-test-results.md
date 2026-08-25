# PAYM-16506 - Stripe Payment Element in Booking Engine

## Ticket

- **Jira**: https://cloudbeds.atlassian.net/browse/PAYM-16506
- **Summary**: Get Stripe Payment Elements to display in the BENG payment form (e.g. for CashApp)
- **Status**: Staging
- **Assignee**: Andrew Faulkner

## PRs (all merged)

| PR | Repo | Merged | Change |
|---|---|---|---|
| #1528 / #1531 | bookingengine-front | 2026-05-07 | Wire `enableStripePaymentElement` flag into PaymentComponent |
| #470 | payment-sdk-workspaces | 2026-07-30 | Fix Stripe appearance crash for object-style Form.baseStyle + sanitizeStripeRules() |
| #1626 | bookingengine-front | 2026-08-04 | Bump @cloudbeds/payment-sdk to 5.9.5 |

## Feature Flags

Two flags gate SPE rendering - both must be ON:

| Flag | LD Project | Purpose |
|---|---|---|
| `feature.booking-engine.enable-stripe-payment-element-beng` | booking-engine | BENG reads this, passes as `enableStripePaymentElement` prop to SDK |
| `feature.payment-processing.enable-stripe-payment-element` | default | SDK's internal kill-switch |

### Stage flag state (as of 2026-08-24)

**BENG flag:**
- stage-ga: ON, fallthrough=true (all properties)
- stage-us2: Not configured

**SDK flag (stage-ga targeting):**
- ON for: 323858, 1668653, **177070**, 337106, 26835464560839, 26862266028221, **196977**, **335459**, 3325886182199318, 3265199139192902
- Fallthrough: Disabled (OFF for non-targeted properties)
- stage-us2: Not configured

## Staging Test Results (2026-08-24)

### SPE ON - Property 177070 "Home sweet home" (stage-ga)

- **Booking engine**: `https://hotels.cloudbeds-stage.com/en/reservation/QuHmMz/`
- **Test URL with dates**: `https://hotels.cloudbeds-stage.com/en/reservation/QuHmMz/?currency=usd&checkin=2026-09-01&checkout=2026-09-03&adults=1`
- **Gateway**: Stripe (Cloudbeds Pay)
- **Country**: US

**What we see:**
- "Credit Card" accordion item with Stripe-hosted card iframes
- **"Cash App Pay"** as second accordion option
- Stripe badge bottom right
- Card placeholder: `1234 1234 1234 1234`, field label: "CVC"
- 15 Stripe iframes in DOM including "Secure payment input frame" (the PE)
- 7 `__PrivateStripeElement` markers
- No `IntegrationError` in console

### SPE OFF - Property 883351 "Phoenix Test" (stage-ga, not targeted)

- **Booking engine**: `https://hotels.cloudbeds-stage.com/en/reservation/uChhHN/`
- **Test URL with dates**: `https://hotels.cloudbeds-stage.com/en/reservation/uChhHN/?currency=cad&checkin=2026-09-01&checkout=2026-09-03&adults=1`
- **Gateway**: Stripe (Cloudbeds Pay)
- **Country**: CA

**What we see:**
- "Pay Later!" banner
- Plain native HTML card fields (not Stripe iframes)
- No accordion, no payment method selector
- **No Cash App Pay**
- **No Stripe badge**
- Card placeholder: `0000 0000 0000 0000`, field label: "CVV"

### Key visual differences (SPE ON vs OFF)

1. Accordion UI vs flat card form
2. Cash App Pay present vs absent
3. Stripe badge present vs absent
4. Stripe-hosted iframes vs native HTML inputs
5. "CVC" vs "CVV"
6. `1234 1234 1234 1234` vs `0000 0000 0000 0000` placeholder

### AC verification

| AC | Status | Evidence |
|---|---|---|
| AC-1: BENG flag client-side available | PASS | ON for stage-ga (fallthrough=true) |
| AC-2: SDK flag targeting matches | PASS | stage-ga targets 10 properties including 177070 |
| AC-3: Appearance rules sanitized | PASS | No IntegrationError |
| AC-4: SPE renders with payment methods | PASS | Credit Card + Cash App Pay on 177070 |
| AC-5: CashApp in accordion | PASS | Visible on 177070 |
| AC-6: No IntegrationError | PASS | Only benign "Stripe.js loaded more than once" from extension |
| AC-7: Existing methods work with flags OFF | PASS | Native card form on 883351, old radio selector on us2-stage |

## Console Override Reference

**BENG flag override** (available on any BENG page):
```js
window.overrideFeatureFlag('feature.booking-engine.enable-stripe-payment-element-beng', false)
```

**SDK flag override** (available when Payment SDK is loaded):
```js
window.__dev__.overrideFeatureFlag('EnableStripePaymentElement', false)
```

**Note**: These overrides set in-memory values. The SDK reads flags at component mount time, so overriding after the payment form renders does NOT change the already-rendered form. To see the effect:
1. Override both flags
2. Navigate back to guest details
3. Re-enter payment page

For a reliable toggle, block `*launchdarkly.com*` in DevTools Network > Request Blocking before navigating, so the LD cache modification sticks.

## Guest form fields by property

**177070 "Home sweet home" (US):** First Name, Last Name, Street Address, Apt, Country, City, State, ZIP, Email, Phone, "TEST CFN - no invoice" (custom), insurance (required)

**883351 "Phoenix Test" (CA):** First Name, Last Name, Country, Email, Phone

## Prod testing - next steps

Both flags need prod environment targeting before SPE will render in production. Identify which prod properties:
1. Have Stripe (Cloudbeds Pay) as their gateway
2. Should be targeted for the initial pilot
3. Have CashApp enabled in their Stripe Dashboard

The SDK flag's prod-ga environment needs to be checked for existing targeting. The BENG flag needs prod-ga configuration.
