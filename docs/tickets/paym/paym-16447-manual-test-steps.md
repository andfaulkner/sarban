# PAYM-16447 — Manual Test Steps

## PR

- **mfd-folio #752**: https://github.com/cloudbeds/mfd-folio/pull/752

## Prerequisites

All three conditions must be met for Terminal to appear in the Add Product drawer:

1. **Stripe gateway active** (Cloudbeds Pay Stripe)
2. **`hardwareTerminal` multiprop feature enabled** (Billing-managed)
3. **`NewPaymentDrawerEnableTerminalPayments` FF enabled** (LD key: `operational.payment-processing.use-terminal-new-payment-drawer`)

### Staging properties

| Property | ID | URL | Notes |
|---|---|---|---|
| Wylan Test | 304740 | https://hotels.cloudbeds-stage.com/connect/304740#/dashboard | Primary - Stripe + Hardware Terminals enabled by Billing (2023-11-29). LD flag enabled via fallthrough |
| Alona TEST onboarding US | 335459 | https://hotels.cloudbeds-stage.com/connect/335459#/dashboard | Backup - explicitly targeted in LD flag, has Stripe. Multiprop not verified |

If Terminal doesn't appear in the payment method dropdown, check:
1. The `hardwareTerminal` multiprop feature is enabled for the property (request via #billing_support)
2. The LD flag `operational.payment-processing.use-terminal-new-payment-drawer` is ON (it's fallthrough=Enabled on stage-ga, so this should be automatic)

### Hardware terminal setup

1. Power on the Stripe reader (WisePOS E) and connect it to Wi-Fi — it must be on the same network as your workstation
2. In MFD, go to **Settings → Payment Options → Hardware Terminal** tab
3. Click **Activate** if not already active
4. Click **Add** and enter the registration code displayed on the reader's screen, then **Save**
5. The reader should show "Cloudbeds Payments" on its screen once registered
6. Verify the Payment Gateway mode is set to **Test** (Settings → Payment Options → Payment Gateway)

The reader stays registered across sessions. On subsequent tests just power it on and make sure it's on Wi-Fi — the modal will discover it automatically.

For a real-hardware charge on a test-mode property, use any physical card — Stripe test mode accepts any card and won't actually charge it. To validate the full tap/insert experience, use a Stripe-issued test card if you have one.

### Simulated reader fallback

If hardware isn't available, enable the simulated reader in browser console:

```js
sessionStorage.setItem('stripeSimulatedReader', '1');
```

Reload. To use a specific test card:

```js
sessionStorage.setItem('simulatedCardNumber', '4242424242424242');
```

---

## Core fix

### TC1 — Happy path: terminal charges before product is saved

1. Go to https://hotels.cloudbeds-stage.com/connect/304740#/dashboard
2. Navigate to a reservation with an open folio
3. Ensure the Stripe reader is powered on and connected to the network
4. On the folio, click **Add Product**
5. Select a product with a non-zero price (e.g. room service, minibar)
6. Set quantity to 2 or more
7. In the payment method dropdown, select **Terminal**
8. Click **Process Payment** (button label should read "Process Payment", not "Next")

**Expected:**

- Stripe terminal modal opens and discovers the reader (or shows reader selection if multiple)
- Reader prompts to tap/insert the test card
- Reader processes the charge successfully
- Product appears on the folio with the payment recorded
- Drawer closes
- Charge amount equals the server-computed total (price × quantity + taxes/fees), not just the per-unit price

### TC2 — Cancel at the reader

1. Follow TC1 steps 1–8
2. When the terminal modal appears, click **Cancel**

**Expected:**

- No product is created on the folio
- No payment is recorded
- Add Product drawer remains open (user can retry or pick a different method)

### TC3 — Retry after failed save (no double charge)

Tests the scenario where the terminal charge succeeds but the product save fails.

1. Follow TC1 steps 1–7
2. Open DevTools Network tab — set up a request blocking rule for the add-product API endpoint
3. Click **Process Payment** — terminal modal opens and charge succeeds
4. Product save fails due to blocked request
5. Drawer remains open with an error
6. Remove the network block
7. Click **Process Payment** again

**Expected:**

- On step 7, the terminal modal does **NOT** open again (card not charged a second time)
- Product save is retried with the already-charged payload
- On success, product + payment appear on the folio and drawer closes

### TC4 — Skip Allocation button with Terminal

1. Open a folio where legacy payment allocation is enabled
2. Add Product → select a product → select **Terminal** → click **Skip Allocation**

**Expected:**

- Terminal modal opens and processes the charge (same as TC1)
- Product is saved with `isAllocatePayment: false`

### TC5 — Product with taxes (amount verification)

1. Add Product → select a product that has associated taxes/fees
2. Note the **Total** displayed in the drawer (should include tax)
3. Select **Terminal** → click **Process Payment**

**Expected:**

- Terminal charges the **Total** amount (including taxes/fees), not just the per-unit price
- Verifies `productTotalPrice` query is used correctly

---

## Regression checks

### TC6 — Cash payment still works

1. Add Product → select **Cash** as payment method → click **Next**

**Expected:**

- Product created with cash payment immediately (no terminal modal)
- Drawer closes normally

### TC7 — Card (tokenization) payment still works

1. Add Product → select **Card** (credit/debit) → enter card details → click **Next**

**Expected:**

- Card tokenization flow runs
- Product created with card payment
- Drawer closes normally

### TC8 — Pay By Link still works

1. Add Product → select **Pay By Link** → fill email → click **Next**

**Expected:**

- Product created, then PayByLink generated
- PayByLink confirmation dialog appears
- Drawer closes after confirmation

### TC9 — AddPaymentDrawer terminal flow unchanged

1. On the folio, click **Add Payment** (not Add Product)
2. Select **Terminal** → click **Process Payment**

**Expected:**

- Terminal modal opens and processes charge (existing behavior, unaffected by this PR)
- Payment appears on the folio

---

## Feature flag reference

| Flag | LD Key | Required |
|---|---|---|
| Terminal in new payment drawer | `operational.payment-processing.use-terminal-new-payment-drawer` | ON for property |
| Hardware Terminal multiprop | `hardwareTerminal` | Enabled (Billing-managed) |
