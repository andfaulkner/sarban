# PAYM-16506 - Manual Test Steps

## PRs

- **payment-sdk-workspaces #470**: https://github.com/cloudbeds/payment-sdk-workspaces/pull/470
- **bookingengine-front #1531**: https://github.com/cloudbeds/bookingengine-front/pull/1531
- **bookingengine-front #1626**: https://github.com/cloudbeds/bookingengine-front/pull/1626

## Prerequisites

Two LaunchDarkly flags must both be ON for SPE to render:

1. **BENG flag** `feature.booking-engine.enable-stripe-payment-element-beng` (LD project: `booking-engine`) - controls the prop passed to the SDK
2. **SDK flag** `feature.payment-processing.enable-stripe-payment-element` (LD project: `default`) - SDK's internal kill-switch

The property must use **Stripe Platform (CBPay)** as its payment gateway.

### Test properties

#### SPE ON (both flags enabled)

| Property | ID | Shard | Country | BENG URL | Notes |
|---|---|---|---|---|---|
| **Home sweet home** | **177070** | stage-ga | US | [booking engine](https://hotels.cloudbeds-stage.com/en/reservation/QuHmMz/) | Primary test property. Requires address fields, custom field, insurance. |
| Alona TEST onboarding US | 335459 | stage-ga | US | BENG URL not catalogued | SDK flag targeted |
| Spanish Onboarding Plaza | 196977 | stage-ga | ES | BENG URL not catalogued | SDK flag targeted |
| Quon Bruce | 3325886182199318 | stage-us2 | PT | [booking engine](https://us2.cloudbeds-stage.com/en/reservation/MLySqg/) | us2 shard - **BENG flag not configured for stage-us2**, so SPE won't render unless BENG flag targeting is added |

#### SPE OFF (SDK flag not targeted)

| Property | ID | Shard | Country | BENG URL | Notes |
|---|---|---|---|---|---|
| **Phoenix Test** | **883351** | stage-ga | CA | [booking engine](https://hotels.cloudbeds-stage.com/en/reservation/uChhHN/) | Stripe CBPay, NOT SDK-flag-targeted. Simple guest form (no address/insurance). "Pay Later!" property. |
| Canada Stripe Onboarding | 196358 | stage-ga | CA | BENG URL not catalogued | Stripe CBPay, not targeted |
| Taco House Mexico | 20714336047283 | stage-us2 | MX | [booking engine](https://us2.cloudbeds-stage.com/en/reservation/ZDqZ60/) | us2 shard. Neither flag configured for stage-us2. Uses popup `/payment-processor` flow. |

### Guest form fields by property

**177070 "Home sweet home" (US):** First Name*, Last Name*, Street Address*, Apt, Country*, City*, State*, ZIP*, Email*, Phone, "TEST CFN - no invoice"* (custom), insurance* (required - select "No thanks")

**883351 "Phoenix Test" (CA):** First Name*, Last Name*, Country, Email*, Phone

---

## Test 1: SPE ON - Verify Stripe Payment Element renders

**Property**: Home sweet home (177070)
**URL**: `https://hotels.cloudbeds-stage.com/en/reservation/QuHmMz/?currency=usd&checkin=2026-09-01&checkout=2026-09-03&adults=1`

### Steps

1. Open the URL above
2. Click **Add** on any room (e.g. "Only boys" at $70.54)
3. In the quantity picker, click **Confirm**
4. Click **Book Now** in the Reservation Summary
5. Fill the guest form:
   - First Name: `Test`
   - Last Name: `Booking`
   - Street Address: `123 Test St`
   - Country: `United States` (default)
   - City: `New York`
   - State: `New York`
   - ZIP: `10001`
   - Email: `test@example.com`
   - Phone: `5551234567`
   - TEST CFN - no invoice: `N/A`
   - Insurance: select **"No thanks, I don't want to add this option"**
6. Click **Continue**
7. In the Terms and Conditions dialog, check **"I have read and agreed to Terms and Conditions"**
8. Click **Confirm & Complete Booking**
9. Wait for the payment form to load

### Expected result

- **"Credit Card"** appears as an accordion item at the top (with Mastercard icon and radio selector)
- Below it: Cardholder Name, Card Number, Expiration, CVC fields
  - Card Number placeholder: `1234 1234 1234 1234`
  - CVC field labeled "CVC" (not "CVV")
  - Card fields are Stripe-hosted iframes (right-click > Inspect shows `<iframe src="https://js.stripe.com/...">`)
- **"Cash App Pay"** appears as a second accordion item below the card form
- **Stripe badge** visible in the bottom-right corner
- **No `IntegrationError`** in DevTools console (Cmd+Option+J)

### DOM verification (optional)

Open DevTools console and run:
```js
document.querySelectorAll('iframe[title="Secure payment input frame"]').length
// Expected: 1
```

---

## Test 2: SPE OFF - Verify old payment form renders

**Property**: Phoenix Test (883351)
**URL**: `https://hotels.cloudbeds-stage.com/en/reservation/uChhHN/?currency=cad&checkin=2026-09-01&checkout=2026-09-03&adults=1`

### Steps

1. Open the URL above
2. Click **Add** on the Queen room ($110.00)
3. In the quantity picker, click **Confirm**
4. Click **Book Now**
5. Fill the guest form:
   - First Name: `Test`
   - Last Name: `Booking`
   - Email: `test@example.com`
   - Phone: `5551234567`
6. Click **Continue**
7. In the Terms and Conditions dialog, check the checkbox and click **Confirm & Complete Booking**
8. Wait for the payment form to load

### Expected result

- **"Pay Later!"** banner: "The property does not collect payment at this time but requires credit card details to guarantee the reservation."
- Plain card fields (native HTML inputs, NOT Stripe iframes):
  - Card Number placeholder: `0000 0000 0000 0000`
  - Field labeled **"CVV"** (not "CVC")
- **No "Credit Card" accordion** header
- **No "Cash App Pay"** option
- **No Stripe badge** in bottom-right
- **No Stripe Payment Element iframe** in DOM

### DOM verification (optional)

```js
document.querySelectorAll('iframe[title="Secure payment input frame"]').length
// Expected: 0
```

---

## Test 3: Existing payment methods unaffected (non-Stripe or us2)

**Property**: Taco House Mexico (20714336047283, us2-stage)
**URL**: `https://us2.cloudbeds-stage.com/en/reservation/ZDqZ60/`

This property uses the popup-based `/payment-processor` flow. Neither flag is configured for stage-us2.

### Steps

1. Open the URL, search for dates Sep 1-3 2026
2. Add a room (Deluxe Queen, MXN 400)
3. Fill guest form (First Name, Last Name, Email, Phone, Country, insurance "No thanks")
4. Click Continue
5. Accept terms - the payment page opens as a popup

### Expected result

- Standard radio button payment method selector: Credit Card, PayPal, Bank Transfer, Apple Pay, Google Pay
- **No CashApp**
- **No Stripe Payment Element**
- Cancel / Continue buttons at bottom

---

## Visual difference cheat sheet

| Feature | SPE ON (177070) | SPE OFF (883351) |
|---|---|---|
| Payment method UI | Accordion (Credit Card selected) | Flat card form, no selector |
| Cash App Pay | Visible as 2nd accordion item | Absent |
| Stripe badge | Bottom-right corner | Absent |
| Card fields | Stripe iframes | Native HTML inputs |
| Card placeholder | `1234 1234 1234 1234` | `0000 0000 0000 0000` |
| Security code label | CVC | CVV |
| IntegrationError | None | N/A |

---

## Console toggle reference

These overrides set in-memory values but the SDK reads flags at mount time, so you must navigate away and back for the change to take effect. For a reliable toggle, also block `*launchdarkly.com*` in DevTools > Network > Request Blocking after overriding localStorage.

**Turn SPE OFF on a targeted property:**
```js
// 1. Override both flag managers
window.overrideFeatureFlag('feature.booking-engine.enable-stripe-payment-element-beng', false);
window.__dev__.overrideFeatureFlag('EnableStripePaymentElement', false);

// 2. Nuke LD localStorage cache
for (let i = 0; i < localStorage.length; i++) {
  const k = localStorage.key(i);
  if (!k.startsWith('ld:') || k.includes('$diagnostics')) continue;
  try {
    const p = JSON.parse(localStorage.getItem(k));
    ['feature.booking-engine.enable-stripe-payment-element-beng',
     'feature.payment-processing.enable-stripe-payment-element'].forEach(f => {
      if (p[f]) { p[f].value = false; p[f].variation = 1; }
    });
    localStorage.setItem(k, JSON.stringify(p));
  } catch(e) {}
}

// 3. Block LD in DevTools: Network tab > Request Blocking > add *launchdarkly.com*
// 4. Navigate back to guest details, then re-enter payment page
```

**Turn SPE ON (restore):**
```js
window.overrideFeatureFlag('feature.booking-engine.enable-stripe-payment-element-beng', true);
window.__dev__.overrideFeatureFlag('EnableStripePaymentElement', true);
// Remove the launchdarkly.com block in DevTools, then navigate back and re-enter payment
```

## LaunchDarkly flag state (as of 2026-08-24)

### BENG flag (`feature.booking-engine.enable-stripe-payment-element-beng`)

| Environment | State | Targeting |
|---|---|---|
| stage-ga | ON | fallthrough=true (all properties) |
| stage-us2 | Not configured | - |

### SDK flag (`feature.payment-processing.enable-stripe-payment-element`)

| Environment | State | Targeted property IDs |
|---|---|---|
| stage-ga | ON | 323858, 1668653, **177070**, 337106, 26835464560839, 26862266028221, **196977**, **335459**, 3325886182199318, 3265199139192902 |
| dev-ga | ON | 323858, 26862266028221, 26835464560839 |
| stage-us2 | Not configured | - |
