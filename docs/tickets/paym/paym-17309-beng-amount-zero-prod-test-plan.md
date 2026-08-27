# PAYM-17309 - Booking Engine Amount=0 + Smart Policy Prod Test Plan

**Created:** 2026-08-26 | **Ticket:** [PAYM-17309](https://cloudbeds.atlassian.net/browse/PAYM-17309)
**Context:** [Marcos DM thread](https://cloudbeds.slack.com/archives/D0748MCKYTA/p1785864156975559) | [May 2026 incident thread](https://cloudbeds.slack.com/archives/C04S9Q9JPA4/p1777309795412669)
**Companion:** [paym-16506-prod-test-plan.md](paym-16506-prod-test-plan.md) (existing SPE prod rollout plan)

---

## TL;DR

Marcos asked us to verify that the May 2026 `amount = 0` crash cannot recur, specifically when SPE is active in the booking engine alongside **smart policies**. The LD environment fix (PR #482, merged Aug 11) means BENG now correctly evaluates SPE flags against `prod-ga`, so the ~121 pilot properties get SPE in BENG.

**Key finding from investigation:** All pilot properties now have smart policies enabled. The old `deposit_type = no_deposit` path (Scenario 2 in the original plan) is no longer reachable in production for SPE pilot properties. Smart policies are the only mechanism that produces `amount = 0` in the current production state. This simplifies testing - we only need smart policy scenarios.

Three things to verify:

1. **amount = 0 does not crash** - SPE never mounts when a smart policy results in no initial deposit
2. **Smart policy + SPE works end-to-end** - deposit and no-deposit rate plans both work correctly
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

Smart policies replace the old property-wide deposit setting with per-rate-plan policies. The booking engine checks `doesPaymentScheduleHaveDeposit()` - whether the cart's `expectedPaymentSchedule` contains any item with `isInitialDeposit: true` and `amount > 0`. When no initial deposit exists in the schedule, the payment amount is $0.

Additionally, smart policies can:
- **Filter to offline-only methods** (`paymentMethodFilters: ['offline_only']`) when the cart has deferred scheduled payments
- **Skip payment entirely** when no deposit is needed and no CC capture is required
- **Require CC capture without payment** when `smartPolicyCaptureCreditCard = true` but no deposit

### Why the old no-deposit path no longer exists

The smart policies LD flag (`feature.smart-policies.activate-smart-policies`) now has `fallthrough: true` in `prod-ga` - it is **enabled by default for all properties**. Combined with `feature.inventory.new-deposit-service-enabled` (globally enabled since mid-2025), every property returns `smart_policies_enabled: true` from the MFD property_info endpoint. The BENG smart policies FF (`feature.booking-engine.enable-smart-policies`) was rolled out to 100% in production in June 2025.

The five properties that were originally no-deposit without smart policies (208510, 208511, 208512, 270692, 317612 - per PR #435) now all show smart policy labels in their booking engines. CAIS Urban Lodge (208511) shows "Non-Refundable" and "Refundable until 21 days before check-in" rate plans.

---

## Confirmed Test Properties

Investigated via payments-configuration API, LD flag/segment queries, BENG page inspection, and workspace CSV data.

| Property | ID | BENG Code | SPE Pilot | Smart Policy Labels | Stripe Mode | Country | Risk |
|---|---|---|---|---|---|---|---|
| **Le Baguette** | 317922 | `YnxFh4` | Yes (segment) | "Fully refundable until [date]" | **TEST** | FR | **None** |
| **CAIS Urban Lodge** | 208511 | `mdXNOT` | Yes (segment) | "Non-Refundable", "Refundable until 21 days" | LIVE | PT | Real customer property |
| **CB Payments DEMO** | 192799 | `Ye3FrO` | Yes (individual + segment) | "Fully refundable until [date]" | **LIVE** | US | Real money moves |
| Lviv Hotel [Test] | 170727 | **Unknown** | Yes (individual) | Flag enabled | TEST | US | Can't test - no BENG code found |

### BENG URLs

- Le Baguette: `https://hotels.cloudbeds.com/en/reservation/YnxFh4`
- CAIS Urban Lodge: `https://hotels.cloudbeds.com/en/reservation/mdXNOT`
- CB Payments DEMO: `https://hotels.cloudbeds.com/en/reservation/Ye3FrO`

### Rate plans observed on each property

**Le Baguette (317922)** - 1 room type ("Big room"), 2 rate plans:
- "Standard Rate" - "Fully refundable until 13/09/2026" - EUR 666.00 / 2 nights
- "PET PACKAGE" - "Non-Refundable" - EUR 699.30 / 2 nights

**CAIS Urban Lodge (208511)** - 10 room types, ~7 rate plans each:
- "Early Booker Deal (Non-Refundable)" - prices shown (e.g., EUR 403.76 - 570.00)
- "Standard Rate" - prices shown
- "Linger Longer - Non Refundable" - prices shown
- "Stay Longer with Us - Refundable until 21 days" - prices shown
- "Non-Refundable with Breakfast Included" - prices shown
- "Non-Refundable" - prices shown

**CB Payments DEMO (192799)** - 2+ room types:
- "Standard Rate" - "Fully refundable until [date]" - USD 66.00 / 2 nights
- "Breakfast Included" - "Fully refundable until [date]" - USD 72.60 / 2 nights

### Blocker: 170727 BENG code

Property 170727 (Lviv Hotel [Test]) has no BENG URL in the workspace CSV, the automation-hub registry, or any workspace docs. It's the only Stripe TEST + US property in the pilot. To unblock:
- Check the MFD admin at `https://hotels.cloudbeds.com/connect/170727` (requires MFD auth) for a booking engine link
- Or ask Cindy/Marcos for the BENG code

---

## Test Scenarios

### Scenario 1: SPE renders with smart policy deposit > 0 (baseline + LD fix verification)

**Purpose:** Confirm SPE is working in prod BENG with smart policies. Validates the LD environment fix.
**Property:** 317922 Le Baguette (`YnxFh4`) - Stripe TEST mode, zero financial risk
**Rate plan:** "Standard Rate" (Fully refundable, EUR 666.00)

#### Steps

1. Open `https://hotels.cloudbeds.com/en/reservation/YnxFh4?currency=eur&checkin=2026-09-15&checkout=2026-09-17`
2. Click **Add** on "Standard Rate, Big room"
3. In the quantity picker, click **Confirm**
4. Click **Book Now**
5. Fill the guest form (First Name, Last Name, Email, Phone - required fields TBD)
6. Proceed to payment
7. Wait for payment form to load

#### Expected

- Smart policy label "Fully refundable until [date]" visible during room selection
- Stripe Payment Element accordion renders (Credit Card as first item)
- Card fields are Stripe-hosted iframes (`<iframe src="https://js.stripe.com/...">`)
- Card placeholder: `1234 1234 1234 1234`
- Security code label: "CVC" (not "CVV")
- Stripe badge visible in bottom-right corner
- No `IntegrationError` in DevTools console
- Payment amount reflects the smart policy's initial deposit

#### LD environment fix verification

In DevTools Network tab, filter for `launchdarkly` or `clientstream`. Check the client-side ID:
- **Correct (prod-ga):** `63619e1f0672c00c060fe7bc`
- **Wrong (dev-ga) - fix not deployed:** `63619de61f265e0d5a4baacd`

#### Console verification

```js
// Confirm SPE iframe is present
document.querySelectorAll('iframe[title="Secure payment input frame"]').length
// Expected: >= 1
```

---

### Scenario 2: Smart policy with no initial deposit (amount=0) - THE CRITICAL TEST

**Purpose:** This is the exact scenario Marcos flagged. A smart policy that collects no deposit at booking results in `amount = 0` flowing to the payment component. SPE must NOT mount.
**Property:** 208511 CAIS Urban Lodge (`mdXNOT`) - check "Standard Rate" or "Refundable until 21 days" rate plans
**Alternative:** 317922 Le Baguette (`YnxFh4`) if a no-deposit rate plan can be identified

> **Pre-step:** Before testing, determine which rate plan on CAIS Urban Lodge (or Le Baguette) results in no initial deposit at the payment step. Go through the booking flow for the "Standard Rate" on CAIS - if it shows a payment amount of $0 or "Pay Later," that's the target. If all rate plans collect a deposit, this scenario requires configuring a smart policy with no initial deposit on a test property.

#### Steps

1. Open the property's booking engine
2. Select dates and choose a rate plan whose smart policy collects **no deposit at booking** (look for rate plans where the payment schedule's first charge is at a future date, not at booking)
3. Fill guest form, proceed to the payment step

#### Expected - Sub-case A: CC capture required (`smartPolicyCaptureCreditCard = true`)

- **No Stripe Payment Element** (amount=0 guard blocks it)
- Legacy card form appears for CC guarantee (capture-only, no charge)
- Card fields are native HTML inputs (not Stripe iframes)
- Smart policy payment schedule shown (e.g., "100% charged at check-in")
- No `IntegrationError`

#### Expected - Sub-case B: No CC capture required

- **Payment step is skipped entirely** - guest goes from guest info to confirmation
- No payment form rendered at all
- No `IntegrationError`

#### Console verification

```js
// Confirm NO SPE iframe
document.querySelectorAll('iframe[title="Secure payment input frame"]').length
// Expected: 0

// Confirm no crash
// Search console for: IntegrationError
// Expected: none
```

#### If no rate plan produces amount=0

If every rate plan on every test property collects an initial deposit, this scenario needs one of:
1. **Configure a smart policy** on Le Baguette (317922, Stripe TEST) with `no initial deposit at booking` - safest option, zero financial risk
2. **Add a rate plan** with a "charge at check-in" schedule to an existing test property
3. **Use the console toggle** to force `amount = 0` (see Console Toggle Reference below)

---

### Scenario 3: Non-refundable smart policy with deposit > 0

**Purpose:** Verify SPE works with non-refundable smart policies (different code path from fully-refundable).
**Property:** 208511 CAIS Urban Lodge (`mdXNOT`) - "Non-Refundable" rate plan
**Caution:** This is a LIVE Stripe property on a real customer account. Do NOT complete the payment.

#### Steps

1. Open `https://hotels.cloudbeds.com/en/reservation/mdXNOT?currency=eur&checkin=2026-12-01&checkout=2026-12-03`
2. Click **Add** on a "Non-Refundable" rate plan for any room type
3. Fill guest form, proceed to payment
4. Verify the payment page renders correctly - **do NOT submit the payment**

#### Expected

- "Non-Refundable" smart policy label visible during room selection
- Stripe Payment Element accordion renders (deposit amount > 0)
- No `IntegrationError` in console

---

### Scenario 4: Cash App Pay in SPE accordion

**Purpose:** Confirm Cash App Pay appears for eligible US properties.
**Property:** 192799 CB Payments DEMO (`Ye3FrO`) - Stripe LIVE mode, US

#### Prerequisites

- Property currency: USD
- Guest country: United States
- Guest IP: US-based

#### Steps

1. Open `https://hotels.cloudbeds.com/en/reservation/Ye3FrO?currency=usd&checkin=2026-09-15&checkout=2026-09-17`
2. Select a room (e.g., "Standard Rate" on Deluxe Queen at $66.00)
3. Fill guest form with a US address, proceed to payment

#### Expected

- SPE accordion with "Credit Card" as first item
- "Cash App Pay" visible as second accordion item
- No `IntegrationError`

#### Caution

**This is a LIVE Stripe account.** Do NOT complete the payment unless necessary. If you must, use the smallest amount and **refund immediately**.

---

## Visual Difference Cheat Sheet

| Feature | SPE Active (amount > 0) | SPE Blocked (amount = 0 or flag off) |
|---|---|---|
| Payment UI | Accordion (Credit Card selected) | Flat card form or "Pay Later" |
| Cash App Pay | 2nd accordion item (if eligible) | Absent |
| Stripe badge | Bottom-right corner | Absent |
| Card fields | Stripe iframes | Native HTML inputs |
| Card placeholder | `1234 1234 1234 1234` | `0000 0000 0000 0000` |
| Security code | CVC | CVV |

---

## Console Toggle Reference

If you need to test SPE on/off on a targeted property without changing LD flags:

**Turn SPE OFF on a targeted property:**
```js
// 1. Override flag managers
window.__dev__?.overrideFeatureFlag?.('EnableStripePaymentElement', false);

// 2. Nuke LD localStorage cache
for (let i = 0; i < localStorage.length; i++) {
  const k = localStorage.key(i);
  if (!k?.startsWith('ld:') || k.includes('$diagnostics')) continue;
  try {
    const p = JSON.parse(localStorage.getItem(k));
    ['feature.payment-processing.enable-stripe-payment-element'].forEach(f => {
      if (p[f]) { p[f].value = false; p[f].variation = 1; }
    });
    localStorage.setItem(k, JSON.stringify(p));
  } catch(e) {}
}

// 3. Block LD in DevTools: Network > Request Blocking > add *launchdarkly.com*
// 4. Navigate back to guest details, then re-enter payment page
```

**Turn SPE ON (restore):**
```js
window.__dev__?.overrideFeatureFlag?.('EnableStripePaymentElement', true);
// Remove the launchdarkly.com block in DevTools, then navigate back and re-enter payment
```

---

## Pre-Test Checklist

- [ ] Confirm BENG version in prod includes payment-sdk with PR #482 fix (merged Aug 11)
- [ ] Verify Le Baguette (`YnxFh4`) loads in BENG and shows rooms
- [ ] Confirm LD SDK flag `feature.payment-processing.enable-stripe-payment-element` is ON in `prod-ga`
- [ ] Determine which rate plan on CAIS Urban Lodge or Le Baguette produces amount=0

```js
// On the BENG payment page, check the loaded bundle:
performance.getEntriesByType('resource')
  .filter(r => r.name.includes('payment-sdk') || r.name.includes('PaymentElement'))
```

## Rollback Plan

If any scenario crashes (the `amount = 0` error recurs):

1. **Immediate:** Turn off `feature.payment-processing.enable-stripe-payment-element` in `prod-ga`. This disables SPE in **both BENG and PBL** for all properties.
2. **Targeted:** Remove the specific property from the pilot segment to disable SPE for just that property.
3. **Note:** There is no BENG-only kill switch. The old `feature.booking-engine.enable-stripe-payment-element-beng` flag is dead code since `v1.17.0` (commit `b19fa77b` hardcoded `enableStripePaymentElement={true}`). Restoring a BENG-only kill switch requires a new BENG release.

## Test Priority Order

| Priority | Scenario | Risk addressed | Testable today? |
|---|---|---|---|
| **P0** | 2. Smart policy + amount=0 | The exact May crash path | Needs a rate plan with no initial deposit - check CAIS Urban Lodge |
| **P1** | 1. SPE baseline + LD fix | LD env fix working, SPE renders | Yes - Le Baguette (`YnxFh4`), Stripe TEST |
| **P1** | 3. Non-refundable + deposit | Different SP code path | Yes - CAIS Urban Lodge (`mdXNOT`), but LIVE Stripe - view only |
| **P2** | 4. Cash App Pay | APM rendering | Yes - CB Payments DEMO (`Ye3FrO`), LIVE Stripe |

## Open Questions

1. **Which rate plan produces amount=0?** Need to go through the full booking flow on CAIS Urban Lodge or Le Baguette to find a rate plan where the smart policy results in no initial deposit. If none exists, configure one on Le Baguette (Stripe TEST, safe).
2. **170727 BENG code?** The only Stripe TEST + US property in the pilot has no known BENG code. Check MFD admin or ask Cindy/Marcos.
3. **Is CAIS Urban Lodge (208511) still safe to use?** It was a no-deposit property in April 2026 but now shows smart policy rate plans with prices. It's a real customer property with LIVE Stripe. Inspection-only recommended.

## LD Flag Reference

| Flag | Project | prod-ga State | Notes |
|---|---|---|---|
| `feature.payment-processing.enable-stripe-payment-element` | default | ON, 121 properties targeted | Controls SPE per property |
| `feature.booking-engine.enable-stripe-payment-element-beng` | booking-engine | ON, fallthrough=true | **Dead code** since v1.17.0 |
| `feature.smart-policies.activate-smart-policies` | default | ON, fallthrough=true | Enabled for all properties by default |
| `feature.booking-engine.enable-smart-policies` | booking-engine | ON, 100% rollout | Enabled for all BENG properties |

## LD Client-Side IDs

| Environment | Client-Side ID | Used by |
|---|---|---|
| prod-ga | `63619e1f0672c00c060fe7bc` | Correct for prod BENG |
| stage-ga | `63619e1610a3d90b9775aecb` | Stage |
| dev-ga / local | `63619de61f265e0d5a4baacd` | Dev (was incorrectly used by prod BENG before PR #482) |
