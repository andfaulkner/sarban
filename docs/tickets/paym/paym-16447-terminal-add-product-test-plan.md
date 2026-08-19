# PAYM-16447 — Terminal Add Product Test Plan

## Summary

AddProductDrawer now opens the Stripe terminal modal and charges the reader before creating the product, matching the existing AddPaymentDrawer terminal flow. Previously, selecting Terminal and clicking Next created the product without any payment and never opened the terminal modal.

## PR

- **mfd-folio #752**: https://github.com/cloudbeds/mfd-folio/pull/752
  - Branch: `fix/PAYM-16447-add-product-drawer-terminal-payment`
  - Base: `dev`

## Prerequisites

### Property requirements

All three conditions must be met for the Terminal payment method to appear in the Add Product drawer:

1. **Stripe gateway active** (Cloudbeds Pay Stripe)
2. **`hardwareTerminal` multiprop feature enabled** (managed by Billing)
3. **`NewPaymentDrawerEnableTerminalPayments` FF enabled** (LD key: `operational.payment-processing.use-terminal-new-payment-drawer`)

### Confirmed staging property

| Property | ID | Stage URL |
|---|---|---|
| **Wylan Test Property** | **304740** | https://hotels.cloudbeds-stage.com/connect/304740#/dashboard |

> Property 304740 was explicitly set up with Stripe + Hardware Terminals by Billing (verified via Slack #billing_support thread, 2023-11-29). If Terminal does not appear in the payment method dropdown, check the LD flag targeting for this property in the `myfrontdesk` project.

### Simulated reader (no physical hardware needed)

Open browser dev tools console on the folio page and run:

```js
sessionStorage.setItem('stripeSimulatedReader', '1');
```

Then reload the page. The Stripe Terminal SDK will use a simulated reader instead of requiring physical hardware. To test with a specific card number:

```js
sessionStorage.setItem('simulatedCardNumber', '4242424242424242');
```

## Test Cases

### TC1 — Happy path: Terminal charges before product is saved

1. Go to https://hotels.cloudbeds-stage.com/connect/304740#/dashboard
2. Navigate to a reservation with an open folio
3. Enable simulated reader: `sessionStorage.setItem('stripeSimulatedReader', '1')` and reload
4. On the folio, click **Add Product**
5. Select a product with a non-zero price (e.g. room service, minibar)
6. Set quantity > 1 (e.g. 2) to verify the total is computed correctly
7. In the payment method dropdown, select **Terminal**
8. Click **Process Payment** (button label should read "Process Payment", not "Next")

**Expected:**
- The Stripe terminal modal opens, showing the simulated reader connecting
- The simulated reader processes the charge
- On success, the product appears on the folio with the payment recorded
- The drawer closes
- The charge amount equals the server-computed total (price × quantity + taxes/fees), not just the per-unit price

### TC2 — Cancel at the reader

1. Follow TC1 steps 1-8
2. When the terminal modal appears, click **Cancel**

**Expected:**
- No product is created on the folio
- No payment is recorded
- The Add Product drawer remains open (user can retry or pick a different payment method)

### TC3 — Retry after failed save (no double charge)

This tests the scenario where the terminal charge succeeds but the product save fails.

1. Follow TC1 steps 1-7
2. Open browser dev tools Network tab, set up a block rule for the add-product API endpoint (or throttle to force a timeout)
3. Click **Process Payment** — terminal modal opens and charge succeeds
4. The product save fails (due to the blocked request)
5. The drawer should remain open with an error
6. Remove the network block
7. Click **Process Payment** again

**Expected:**
- On step 7, the terminal modal does NOT open again (the card is not charged a second time)
- Instead, the product save is retried with the already-charged payload
- On success, the product + payment appear on the folio and the drawer closes

### TC4 — Skip Allocation button with Terminal

1. Open a folio where payment allocation is enabled (legacy allocation toggle ON)
2. Add Product → select Terminal → click **Skip Allocation**

**Expected:**
- Terminal modal opens and processes the charge (same as TC1)
- Product is saved with `isAllocatePayment: false`

### TC5 — Regression: Cash payment still works

1. Add Product → select **Cash** as payment method → click **Next**

**Expected:**
- Product is created with cash payment immediately (no terminal modal)
- Drawer closes normally

### TC6 — Regression: Card (tokenization) payment still works

1. Add Product → select **Card** (credit/debit) → enter card details → click **Next**

**Expected:**
- Card tokenization flow runs
- Product is created with card payment
- Drawer closes normally

### TC7 — Regression: Pay By Link still works

1. Add Product → select **Pay By Link** → fill email → click **Next**

**Expected:**
- Product is created, then PayByLink is generated
- PayByLink confirmation dialog appears
- Drawer closes after confirmation

### TC8 — Regression: AddPaymentDrawer terminal flow

1. On the same folio, click **Add Payment** (not Add Product)
2. Select **Terminal** → click **Process Payment**

**Expected:**
- Terminal modal opens and processes charge (existing behavior, unaffected by this PR)
- Payment appears on the folio

### TC9 — Product with taxes (amount verification)

1. Add Product → select a product that has associated taxes/fees
2. Note the "Total" displayed in the drawer (should include tax)
3. Select **Terminal** → click **Process Payment**

**Expected:**
- The terminal charges the **Total** amount (including taxes/fees), not just the per-unit price
- This verifies the `productTotalPrice` query is used correctly

## Feature Flag Verification

| Flag | LD Key | Expected |
|---|---|---|
| Terminal in new payment drawer | `operational.payment-processing.use-terminal-new-payment-drawer` | Must be ON for property |
| Hardware Terminal multiprop | `hardwareTerminal` | Must be enabled for property (Billing-managed) |

If Terminal does not appear in the payment method dropdown, verify both flags are enabled for the test property.
