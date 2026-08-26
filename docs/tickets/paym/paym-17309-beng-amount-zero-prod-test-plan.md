# PAYM-17309 - Booking Engine Amount=0 + Smart Policy Prod Test Plan

**Created:** 2026-08-26 | **Ticket:** [PAYM-17309](https://cloudbeds.atlassian.net/browse/PAYM-17309)
**Context:** [Marcos DM thread](https://cloudbeds.slack.com/archives/D0748MCKYTA/p1785864156975559) | [May 2026 incident thread](https://cloudbeds.slack.com/archives/C04S9Q9JPA4/p1777309795412669)
**Companion:** [paym-16506-prod-test-plan.md](paym-16506-prod-test-plan.md) (existing SPE prod rollout plan)

---

## TL;DR

Marcos asked us to verify that the May 2026 `amount = 0` crash cannot recur, specifically when SPE is active in the booking engine alongside **smart policies**. Smart policies are the primary mechanism that produces `amount = 0` in BENG (no-deposit rate plans). The LD environment fix (PR #482) means BENG now correctly evaluates SPE flags against `prod-ga`, so the ~121 pilot properties get SPE in the booking engine. We need to verify that:

1. **amount = 0 does not crash** - SPE never mounts when the deposit is $0
2. **Smart policy + SPE works end-to-end** - properties with smart policies and SPE enabled handle all payment schedule scenarios correctly
3. **The LD environment fix is working** - BENG evaluates flags against `prod-ga`, not `dev-ga`

---

## Background: Why Amount=0 Matters

### The May 2026 crash

Stripe's Payment Element requires `amount > 0` when initialized with `mode: 'payment'`. The booking engine sent `amount = 0` for no-deposit properties, crashing the page with `IntegrationError: Invalid value for elements(): amount must be greater than 0`.

### The guards now in place

Two layers prevent this (both in `payment-sdk-workspaces`):

**Layer 1 - Render guard** (`PaymentElement.tsx:641-644`):
```tsx
{paymentMethodConfiguration && amount > 0 && isStripePaymentElementFlagEnabled && enableStripePaymentElement ? (
  <StripePaymentElement ... />
) : null}
```
SPE never mounts when `amount <= 0`. This is the primary defense.

**Layer 2 - Mode fallback** (`StripeProviderFactory.ts:107-129`):
```tsx
mode: (options.amount > 0 ? 'payment' : 'setup') as StripeOptionsMode,
...(options.amount > 0 && { amount: calcAmountInSubunits(options) }),
```
If SPE somehow mounts with amount=0 (it can't, due to Layer 1), it would use `mode: 'setup'` and omit `amount` entirely. Belt-and-suspenders.

### How smart policies produce amount=0

Smart policies replace the old property-wide deposit setting with per-rate-plan policies. The booking engine checks `doesPaymentScheduleHaveDeposit()` - whether the cart's `expectedPaymentSchedule` contains any item with `isInitialDeposit: true` and `amount > 0`. When no initial deposit exists in the schedule, the payment amount is $0. This is the production-relevant path to `amount = 0`.

Additionally, smart policies can:
- **Filter to offline-only methods** (`paymentMethodFilters: ['offline_only']`) when the cart has deferred scheduled payments
- **Skip payment entirely** when no deposit is needed and no CC capture is required
- **Require CC capture without payment** when `smartPolicyCaptureCreditCard = true` but no deposit

---

## Test Property Identification

### Pre-flight: Determine which prod pilot properties have smart policies

Before testing, we need to know which of the ~121 SPE-targeted properties also have smart policies enabled. Run this:

```bash
# Check smart policy status for the three known test properties
for pid in 170727 192799 828; do
  echo "=== Property $pid ==="
  curl -s "https://api.cloudbeds.com/payments-configuration/v1.0/property?propertyId=$pid" \
    -H "X-Property-Id: $pid" -H "Origin: https://hotels.cloudbeds.com" | \
    jq '{id: .property_id, smart_policies: .smart_policies_enabled, deposit: .deposit}'
done
```

If none of the test properties have smart policies, we need to either:
1. **Find a pilot property that does** - check the 118-property segment in LD ([prod-ga segment](https://app.launchdarkly.com/default/prod-ga/segments/pilot-pmt-methods-expansion-v1/targeting))
2. **Enable smart policies on a test property** (170727 or 828) temporarily - requires MFD admin access

### Property requirements per scenario

| Scenario | SPE flag | Smart policies | Deposit | Property candidates |
|---|---|---|---|---|
| 1. Baseline SPE | Enabled | OFF | > 0 | 170727, 828, 192799 |
| 2. Amount=0 no smart policy | Enabled | OFF | = 0 (no deposit) | Need to find or configure |
| 3. Smart policy + deposit | Enabled | ON | > 0 | Need to identify from pilot |
| 4. Smart policy + no deposit (amount=0) | Enabled | ON, no initial deposit | = 0 | Need to identify from pilot |
| 5. Smart policy + deferred schedule | Enabled | ON, scheduled payments | > 0 initial + deferred | Need to identify from pilot |
| 6. Smart policy skip payment | Enabled | ON, no deposit, no CC capture | = 0 | Need to identify from pilot |

---

## Test Scenarios

### Scenario 1: Baseline - SPE renders with deposit > 0 (no smart policy)

**Purpose:** Confirm SPE is working in prod BENG. This validates the LD environment fix.
**Property:** 170727 (Lviv Hotel [Test]) - Stripe TEST mode, zero financial risk
**Prerequisite:** Property has a deposit > $0 configured

#### Steps

1. Open `https://hotels.cloudbeds.com/en/reservation/<170727-beng-code>/`
2. Search for dates, select a room with a non-zero deposit
3. Fill guest form, proceed to payment
4. Wait for payment form to load

#### Expected

- Stripe Payment Element accordion renders (Credit Card as first item)
- Card fields are Stripe-hosted iframes (inspect: `<iframe src="https://js.stripe.com/...">`)
- Card placeholder: `1234 1234 1234 1234`
- Security code label: "CVC" (not "CVV")
- Stripe badge visible in bottom-right corner
- No `IntegrationError` in DevTools console

#### Verification

```js
// Console: confirm SPE iframe is present
document.querySelectorAll('iframe[title="Secure payment input frame"]').length
// Expected: >= 1

// Console: confirm LD is using prod-ga key (not dev-ga)
// Look for LD network requests in DevTools Network tab filtered to "launchdarkly"
// The clientSideId should be '63619e1f0672c00c060fe7bc' (prod-ga)
// NOT '63619de61f265e0d5a4baacd' (dev-ga)
```

#### LD environment fix verification

In DevTools Network tab, filter for `launchdarkly` or `clientstream`. The requests should use client-side ID `63619e1f0672c00c060fe7bc` (prod-ga). If you see `63619de61f265e0d5a4baacd` (dev-ga), the fix is not deployed.

---

### Scenario 2: Amount=0 - No deposit, no smart policy (the May crash regression)

**Purpose:** Confirm the `amount = 0` guard prevents SPE from mounting.
**Property:** A property in the SPE pilot with deposit type = `no_deposit`

> **Note:** The stage equivalent is property 323858 (Big Falls Resort - Cutty) which shows "Pay Later" with `amount = 0`. We need a prod property with similar configuration. If none of the pilot properties have `no_deposit`, we can temporarily configure 170727 (since it's a Stripe TEST property) - but this requires MFD admin access.

#### Steps

1. Open the property's booking engine on `hotels.cloudbeds.com`
2. Select dates and a room
3. Fill guest form, proceed to payment
4. Wait for the payment page to load

#### Expected

- **No Stripe Payment Element** - no accordion, no Stripe iframes
- Either:
  - "Pay Later" message (property doesn't collect payment at booking)
  - Legacy flat card form for CC guarantee (native HTML inputs, `0000 0000 0000 0000` placeholder, "CVV" label)
- **No `IntegrationError` in console** - this is the critical check
- No Stripe badge

#### Verification

```js
// Console: confirm NO SPE iframe
document.querySelectorAll('iframe[title="Secure payment input frame"]').length
// Expected: 0

// Check for the old crash error
// Search console for: IntegrationError
// Expected: none
```

---

### Scenario 3: Smart policy with deposit > 0

**Purpose:** Confirm SPE works correctly when smart policies determine the deposit amount.
**Property:** An SPE-pilot property with smart policies enabled and a rate plan that requires an initial deposit > 0

#### Steps

1. Open the property's booking engine
2. Select dates and choose a rate plan that shows a smart policy label (e.g., "Flexible - 24 hours" or "Free cancellation")
3. Confirm the rate plan's smart policy label is visible on the room card
4. Fill guest form, proceed to payment
5. Wait for payment form to load

#### Expected

- Smart policy label visible during room selection
- Stripe Payment Element accordion renders normally (same as Scenario 1)
- Payment amount reflects the smart policy's initial deposit (may differ from total room cost)
- No `IntegrationError` in console
- If the smart policy includes a payment schedule, verify the schedule displays correctly (payment timeline showing deposit now, remaining later, etc.)

---

### Scenario 4: Smart policy with no initial deposit (amount=0) - THE CRITICAL TEST

**Purpose:** This is the exact scenario Marcos flagged. Smart policy says no deposit at booking, so `amount = 0` flows to the payment component. SPE must NOT mount.
**Property:** An SPE-pilot property with smart policies enabled and a rate plan whose policy has no initial deposit

#### Steps

1. Open the property's booking engine
2. Select dates and choose a rate plan with a smart policy that collects **no deposit at booking** (look for policies like "Free of charge until check-in" or ones where the payment schedule shows the first charge at a future date)
3. Proceed through guest form to the payment step

#### Expected - Sub-case A: CC capture required (`smartPolicyCaptureCreditCard = true`)

- **No Stripe Payment Element** (amount=0 guard blocks it)
- Legacy card form appears for CC guarantee (capture-only, no charge)
- Card fields are native HTML inputs (not Stripe iframes)
- Smart policy payment schedule shown (e.g., "50% charged 3 days before check-in")
- No `IntegrationError`

#### Expected - Sub-case B: No CC capture required

- **Payment step is skipped entirely** - guest goes directly from guest info to confirmation
- No payment form rendered at all
- No `IntegrationError`

#### Verification

```js
// Console: confirm NO SPE iframe
document.querySelectorAll('iframe[title="Secure payment input frame"]').length
// Expected: 0

// Confirm no crash
// Search console for: IntegrationError
// Expected: none

// Check the amount passed to PaymentElement (if React DevTools available)
// Search for PaymentElement component props - amount should be 0
```

---

### Scenario 5: Smart policy with deferred payment schedule (offline_only filter)

**Purpose:** When smart policies dictate scheduled payments (charge X% at booking, Y% before check-in), the booking engine passes `paymentMethodFilters: ['offline_only']` to SPE. Verify SPE respects this filter.
**Property:** An SPE-pilot property with a smart policy that has both an initial deposit AND future scheduled charges

#### Steps

1. Open the property's booking engine
2. Select a rate plan with a smart policy that has multiple payment schedule entries (e.g., "50% at booking, 50% 3 days before check-in")
3. Proceed to payment

#### Expected

- If `paymentMethodFilters: ['offline_only']` is applied:
  - SPE may render but only show offline/manual payment methods (no card-based methods)
  - OR SPE may not render at all (depends on whether offline methods are available)
- Payment schedule timeline visible
- No `IntegrationError`

> **Note:** This scenario depends on how the property's smart policies are configured. The `offline_only` filter is applied when the cart has accommodations with a `smartPolicyRootId` AND has non-initial-deposit payment schedule items. This may not be testable if no pilot property has this exact configuration.

---

### Scenario 6: Payment method display with SPE + Cash App Pay

**Purpose:** Confirm Cash App Pay appears in the SPE accordion for eligible properties.
**Property:** 192799 (CB Payments DEMO) - Stripe LIVE mode, US

#### Prerequisites

- Property currency: USD
- Guest country: United States
- Guest IP: US-based

#### Steps

1. Open `https://hotels.cloudbeds.com/en/reservation/<192799-beng-code>/`
2. Select dates, choose a room with deposit > 0
3. Fill guest form with a US address, proceed to payment

#### Expected

- SPE accordion with "Credit Card" as first item
- "Cash App Pay" visible as second accordion item
- No `IntegrationError`

#### Caution

**This is a LIVE Stripe account** - real money moves. If completing a test payment, use the smallest possible amount and **refund immediately** via the Cloudbeds dashboard.

---

## Pre-Test Checklist

Before running any scenario:

- [ ] Confirm BENG version in prod includes payment-sdk with PR #482 fix
  ```js
  // On the BENG payment page, check the loaded bundle:
  performance.getEntriesByType('resource')
    .filter(r => r.name.includes('payment-sdk') || r.name.includes('PaymentElement'))
  ```
- [ ] Confirm LD SDK flag state: `feature.payment-processing.enable-stripe-payment-element` is ON in `prod-ga` with the pilot segment targeted
- [ ] Identify which pilot properties have smart policies enabled (see Property Identification section above)
- [ ] Confirm no `IntegrationError` appears on any prod page load before starting

## Rollback Plan

If any scenario crashes (the `amount = 0` error recurs):

1. **Immediate:** The only runtime kill switch is `feature.payment-processing.enable-stripe-payment-element` in `prod-ga`. Turning it off disables SPE in **both BENG and PBL** for all properties.
2. **Targeted:** Remove the specific property from the pilot segment to disable SPE for just that property.
3. **Note:** There is no BENG-only kill switch. The old `feature.booking-engine.enable-stripe-payment-element-beng` flag is dead code since `v1.17.0` (commit `b19fa77b` hardcoded `enableStripePaymentElement={true}`). Restoring a BENG-only kill switch requires a new BENG release.

## Test Priority Order

| Priority | Scenario | Risk addressed | Can be tested today? |
|---|---|---|---|
| **P0** | Scenario 4 (smart policy + amount=0) | The exact May crash path via smart policies | Requires identifying a pilot property with smart policies + no-deposit rate plan |
| **P0** | Scenario 2 (amount=0, no smart policy) | Direct regression test of the May crash | Requires a pilot property with `no_deposit` config |
| **P1** | Scenario 1 (baseline SPE) | Confirms LD env fix is live | Yes - property 170727 |
| **P1** | Scenario 3 (smart policy + deposit) | SPE + smart policy interaction | Requires identifying a pilot property with smart policies |
| **P2** | Scenario 6 (Cash App Pay) | APM rendering in BENG | Yes - property 192799 (LIVE mode, use caution) |
| **P3** | Scenario 5 (deferred schedule) | offline_only filter | May not be testable without specific smart policy config |

## Open Questions

1. **Which pilot properties have smart policies enabled?** This is the single biggest blocker. If none of the 121 pilot properties use smart policies, scenarios 3-5 can't be tested without configuration changes.
2. **Can we enable smart policies on property 170727 or 828?** These are Stripe TEST mode properties with zero financial risk - ideal for testing the amount=0 scenario.
3. **Is the `offline_only` payment method filter scenario relevant?** Marcos said "smart policy" but may have meant just the no-deposit case. Clarify whether deferred schedule testing is in scope.
4. **Do we need to test with a real payment completion, or is render verification sufficient?** Completing payments on 192799 (LIVE mode) involves real money.
