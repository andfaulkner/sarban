# PAYM-16447 Handoff - Terminal Add Product

## Ticket

https://cloudbeds.atlassian.net/browse/PAYM-16447

**Summary:** AddProductDrawer ignores Terminal payment method - product is created without payment and terminal modal never opens.

**Status:** In Review

## Problem

When adding a product via the Add Product Drawer with `PaymentMethod.Terminal` selected, clicking Next (or Skip Allocation) creates the product with no payment and silently closes the drawer. The Stripe terminal modal is never opened, so no charge is taken at the reader.

## Root cause

`AddProductDrawer` is missing the Terminal trigger that `AddPaymentDrawer` has:

- `AddPaymentDrawerFooter.tsx` (working): on submit, when `paymentMethod === Terminal` it calls `triggerBroadcastEvent(CurrentTabEvent.TerminalModalOpen, ...)` and short-circuits the save. A `useSubscribeToTerminalPaymentSuccess` listener finalizes the payment after the reader returns.
- `AddProductDrawerFooter.tsx` (broken): the Next / Skip Allocation buttons go straight to `saveProduct()`. There is no `triggerBroadcastEvent(TerminalModalOpen, ...)` and no `useSubscribeToTerminalPaymentSuccess` anywhere in the AddProductDrawer feature.
- `useSaveProduct.tsx` intentionally strips `payload.payment` for `PaymentMethod.Terminal` ("handled in their respective flows"), then calls `mutateAsync(payload)` to create the product, then closes the drawer. The "respective flow" is never triggered.

## Fix (implemented)

Mirrors the AddPaymentDrawer pattern in AddProductDrawer:

1. When `paymentMethod === Terminal`, all validations run first (payment errors, date verification, overcharge), then the product payload is stashed and `TerminalModalOpen` is broadcast instead of saving.
2. `AddProductDrawerFooter` subscribes to `useSubscribeToTerminalPaymentSuccess` - on success, `finalizeTerminalProduct` persists the stashed payload and closes the drawer.
3. Terminal charge amount uses the server-computed product total (quantity x price incl. taxes/fees) via a new optional `amount` override on the `TerminalModalOpen` payload - the form's `amount` is the per-unit price only.
4. Cancelling or failing at the reader persists nothing; the drawer stays open for retry.
5. If the terminal charge succeeds but the product save fails, the payload is preserved so clicking Process Payment again retries the save instead of charging the card a second time.
6. Smart policy disable is called after a successful terminal product save (matching AddPaymentDrawer behavior after the dev merge introduced smart policies).

## PR

- **mfd-folio #752**: https://github.com/cloudbeds/mfd-folio/pull/752
  - Branch: `fix/PAYM-16447-add-product-drawer-terminal-payment`
  - Base: `dev`
  - CI: All checks passed (lint, test, build, translations)
  - Mergeable: Yes (conflicts resolved with dev merge including SmartPolicy integration)
  - Blocked on: Human review approval

## Files changed (7 files, +441/-45)

- `src/features/AddProductDrawer/components/AddProductDrawerFooter.tsx` - subscribes to terminal payment success, shows "Process Payment" label when Terminal selected
- `src/features/AddProductDrawer/components/__tests__/AddProductDrawerFooter.test.tsx` - terminal flow tests
- `src/features/AddProductDrawer/hooks/useSaveProduct.tsx` - core logic: stash payload, broadcast TerminalModalOpen, finalize on success, retry on failed save
- `src/features/AddProductDrawer/hooks/__tests__/useSaveProduct.test.tsx` - comprehensive terminal flow tests (8 test cases)
- `src/features/PaymentMethodForm/components/PayWithTerminal/PayWithTerminal.tsx` - passes amount override to processTerminalPayment
- `src/features/PaymentMethodForm/components/PayWithTerminal/hooks/useSubscribeToTerminalModalOpen.ts` - added `AddProduct` origin and `amount` field to payload
- `src/features/PaymentMethodForm/components/PayWithTerminal/hooks/useTerminal.ts` - typed `collectPayment` props, added `amountOverride` support

## Feature flags

| Flag | LD Key | stage-ga state |
|---|---|---|
| Terminal in new payment drawer | `operational.payment-processing.use-terminal-new-payment-drawer` | ON, fallthrough=Enabled (all properties) |
| Hardware Terminal multiprop | `hardwareTerminal` | Billing-managed, not in LD |

The LD flag is NOT configured on stage-us2 - only stage-ga properties work.

## Staging properties (terminal-enabled, Stripe, stage-ga)

Source: `tests/mock-data/example-hotels.csv` (Terminal=TRUE, Env=Stage, shard=ga).

| Property | ID | Country | Gateway | Dashboard | Payment Options |
|---|---|---|---|---|---|
| Home sweet home | 177070 | US | Stripe | https://hotels.cloudbeds-stage.com/connect/177070#/dashboard | https://hotels.cloudbeds-stage.com/connect/177070#/manage/payments/paymentOptions |
| Alona TEST onboarding US | 335459 | US | Stripe | https://hotels.cloudbeds-stage.com/connect/335459#/dashboard | https://hotels.cloudbeds-stage.com/connect/335459#/manage/payments/paymentOptions |
| Phoenix Test | 883351 | CA | Stripe | https://hotels.cloudbeds-stage.com/connect/883351#/dashboard | https://hotels.cloudbeds-stage.com/connect/883351#/manage/payments/paymentOptions |
| Canada Stripe Onboarding | 196358 | CA | Stripe | https://hotels.cloudbeds-stage.com/connect/196358#/dashboard | https://hotels.cloudbeds-stage.com/connect/196358#/manage/payments/paymentOptions |
| Spanish Onboarding Plaza | 196977 | ES | Stripe | https://hotels.cloudbeds-stage.com/connect/196977#/dashboard | https://hotels.cloudbeds-stage.com/connect/196977#/manage/payments/paymentOptions |
| Godzilla Drunk | 176970 | ES | Adyen | https://hotels.cloudbeds-stage.com/connect/176970#/dashboard | https://hotels.cloudbeds-stage.com/connect/176970#/manage/payments/paymentOptions |

If Terminal doesn't appear in the dropdown, check the `hardwareTerminal` multiprop feature is enabled (request via #billing_support).

## Hardware terminal setup (WisePOS E)

1. Power on the Stripe reader and connect it to Wi-Fi (swipe right on the screen, enter admin PIN **07139**, then Wi-Fi Settings) - must be on the same network as your workstation
2. On the reader's touchscreen, tap **Generate pairing code** - a registration code will appear
3. Go to the property's Payment Options page (links in table above) and open the **Hardware Terminal** tab
4. Click **Activate** if not already active
5. Click **Add**, enter the registration code from the reader, then **Save**
6. The reader should show "Cloudbeds Payments" on its screen once registered
7. Verify the Payment Gateway mode is set to **Test** - go to **Settings -> Payment Processing** (`#/manage/payments/paymentProcessing`) to check

The reader stays registered across sessions. On subsequent tests just power it on and connect to Wi-Fi - the terminal modal will discover it automatically.

On a test-mode property, any physical card works - Stripe test mode accepts any card without actually charging it.

### Simulated reader fallback

If hardware isn't available, enable the simulated reader in browser console:

```js
sessionStorage.setItem('stripeSimulatedReader', '1');
```

Reload. To use a specific test card:

```js
sessionStorage.setItem('simulatedCardNumber', '4242424242424242');
```

## Manual test cases

### Core fix

**TC1 - Happy path: terminal charges before product is saved**

1. Go to a staging property from the table above
2. Navigate to a reservation with an open folio
3. Ensure the Stripe reader is powered on and connected to Wi-Fi
4. On the folio, click **Add Product**
5. Select a product with a non-zero price (e.g. room service, minibar)
6. Set quantity to 2 or more
7. In the payment method dropdown, select **Terminal**
8. Click **Process Payment** (button label should read "Process Payment", not "Next")
9. The terminal modal discovers the reader. Tap or insert a card on the reader when prompted

Expected:
- Stripe terminal modal opens and discovers the reader
- Reader prompts to tap or insert a card
- Reader processes the charge successfully
- Product appears on the folio with the payment recorded
- Drawer closes automatically
- Charge amount equals the server-computed total (price x quantity + taxes/fees), not just the per-unit price

**TC2 - Cancel at the reader**

1. Follow TC1 steps 1-8
2. When the terminal modal appears, click **Cancel** in the browser (before tapping a card)

Expected:
- No product is created on the folio
- No payment is recorded
- Add Product drawer remains open (user can retry or pick a different method)

**TC3 - Retry after failed save (no double charge)**

Tests the scenario where the terminal charge succeeds but the product save fails.

1. Follow TC1 steps 1-7
2. Open DevTools Network tab - set up a request blocking rule for the add-product API endpoint
3. Click **Process Payment** - terminal modal opens. Tap/insert a card - the charge succeeds
4. Product save fails due to blocked request
5. Drawer remains open with an error
6. Remove the network block
7. Click **Process Payment** again

Expected:
- On step 7, the terminal modal does NOT open again (card not charged a second time)
- Product save is retried with the already-charged payload
- On success, product + payment appear on the folio and drawer closes

**TC4 - Skip Allocation button with Terminal**

1. Open a folio where legacy payment allocation is enabled
2. Add Product -> select a product -> select **Terminal** -> click **Skip Allocation**

Expected:
- Terminal modal opens and processes the charge (same as TC1)
- Product is saved with `isAllocatePayment: false`

**TC5 - Product with taxes (amount verification)**

1. Add Product -> select a product that has associated taxes/fees
2. Note the **Total** displayed in the drawer (should include tax)
3. Select **Terminal** -> click **Process Payment**

Expected:
- Terminal charges the **Total** amount (including taxes/fees), not just the per-unit price
- Verifies `productTotalPrice` query is used correctly

### Regression checks

**TC6 - Cash payment still works**

1. Add Product -> select **Cash** as payment method -> click **Next**

Expected:
- Product created with cash payment immediately (no terminal modal)
- Drawer closes normally

**TC7 - Card (tokenization) payment still works**

1. Add Product -> select **Card** (credit/debit) -> enter card details -> click **Next**

Expected:
- Card tokenization flow runs
- Product created with card payment
- Drawer closes normally

**TC8 - Pay By Link still works**

1. Add Product -> select **Pay By Link** -> fill email -> click **Next**

Expected:
- Product created, then PayByLink generated
- PayByLink confirmation dialog appears
- Drawer closes after confirmation

**TC9 - AddPaymentDrawer terminal flow unchanged**

1. On the folio, click **Add Payment** (not Add Product)
2. Select **Terminal** -> click **Process Payment**

Expected:
- Terminal modal opens and processes charge (existing behavior, unaffected by this PR)
- Payment appears on the folio

## Related files and context

- Reference implementation (working terminal flow): `src/features/AddPaymentDrawer/components/AddPaymentDrawerFooter.tsx` lines 79-95
- Terminal modal component: `src/features/PaymentMethodForm/components/PayWithTerminal/PayWithTerminal.tsx`
- Terminal hook: `src/features/PaymentMethodForm/components/PayWithTerminal/hooks/useTerminal.ts`
- Smart policy integration: `src/features/SmartPolicyDrawer/models/useSmartPolicyDisableOnManualAction.ts`
- Property config for terminal: `src/models/paymentMethods/useIsHardwareTerminalAvailable.ts`
- Payment method dropdown logic (legacy): `src/models/paymentMethods/useSelectFormPaymentMethodsInfoLegacy.ts`
- Payment method dropdown logic (PCS): `src/models/paymentMethods/useSelectFormPaymentMethodsInfoPCS.ts`

## Remaining work

- PR needs human review approval (currently REVIEW_REQUIRED)
- Once approved, merge to dev
- Test on staging with physical hardware terminal (test steps above)
- Move Jira ticket status appropriately after testing
