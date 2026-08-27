# PAYM-16447 Test Results

**PR:** mfd-folio #752 (`fix/PAYM-16447-add-product-drawer-terminal-payment`)
**Date:** 2026-08-26
**Tested by:** Code analysis (staging login blocked by Okta widget timeout)

## Summary

TC3 has a real bug. The terminal payment flow and the product save use separate API endpoints, so when the product save fails, an orphaned payment sits on the ledger with no corresponding product charge. The retry mechanism is functional but has an error handling gap that can leave the user without feedback.

## TC3 Analysis: Failed save after successful terminal charge

### What the test expects

1. Block the add-product API endpoint
2. Terminal charge succeeds at the reader
3. Product save fails (blocked)
4. Drawer stays open with error
5. Remove block, click Process Payment again
6. Product save retries (no second charge), both entries appear on ledger

### What actually happens

The terminal payment flow and product save are completely independent API calls on different endpoints:

| Operation | API endpoint | When it runs |
|---|---|---|
| Create PaymentIntent | `/connect/payment/add` | When reader connects and is ready |
| Confirm terminal charge | `/payment/stripe/terminal` | After card is tapped/inserted |
| Save product to folio | `/hotel/add_new_product` | After terminal reports success |

Blocking `/hotel/add_new_product` (the product save) has no effect on the terminal payment flow. The payment is created and confirmed on the server via completely separate endpoints before the product save is ever attempted.

**Result:** The ledger shows a payment entry (e.g. `*9969 | -$454.50`) with no corresponding product charge (e.g. `3x Keto Breakfast | $450.00`). The guest has been charged but no product appears on the folio.

### Root cause

This is an architectural mismatch between AddPaymentDrawer and AddProductDrawer:

- **AddPaymentDrawer** (working): Terminal flow = single operation. The terminal creates the payment. Done. Nothing else to save.
- **AddProductDrawer** (this PR): Terminal flow = two independent operations. First the terminal creates the payment, then `finalizeTerminalProduct` saves the product. These aren't atomic.

The PR correctly mirrors AddPaymentDrawer's terminal trigger pattern, but AddPaymentDrawer doesn't have a second operation that can fail. AddProductDrawer does.

### Error handling gap

In `AddProductDrawerFooter.tsx` line 42-44:

```tsx
useSubscribeToTerminalPaymentSuccess(() => {
  finalizeTerminalProduct();
});
```

`finalizeTerminalProduct` is async but called without `await` or `.catch()`. If the product save throws (network error, blocked request), the rejected promise is unhandled. No error dialog appears. The drawer stays open silently.

This only affects network-level failures. Server errors (HTTP 200 with `{ success: false }`) are handled by `showSubmitError`, which shows an alert dialog and keeps the drawer open.

### Retry mechanism status

The retry logic itself is correct:

1. After a successful charge, `hasTerminalChargeSucceededRef` is set to `true`
2. The stashed `pendingTerminalPayloadRef` is preserved on failure
3. Clicking "Process Payment" again detects both refs and calls `finalizeTerminalProduct()` directly, skipping the terminal modal
4. On success, the product is saved and the drawer closes

The unit test at `useSaveProduct.test.tsx:490` ("saveProduct retries the save without a second charge after a failed save following a successful charge") validates this path, but only for server errors (`{ success: false }`), not network errors (thrown exceptions).

## Issues found

### Bug 1: Orphaned payment on product save failure (TC3)

**Severity:** Medium-high
**Impact:** Guest is charged but no product appears on the folio. The folio balance is wrong. If the user closes the drawer (or navigates away) after a failed product save, the stashed payload is lost and the payment cannot be reconciled from the UI.

**Why it happens:** The terminal payment creation (`/connect/payment/add` + `/payment/stripe/terminal`) runs independently of the product save (`/hotel/add_new_product`). There is no mechanism to roll back the payment if the product save fails, and no mechanism to prevent the user from leaving the drawer while the payment is orphaned.

**Possible fixes:**
1. **Backend change (best):** Add a combined endpoint that creates the product and processes the terminal payment atomically. The product payload would include terminal payment info, and the backend would handle both in a single transaction.
2. **Prevent drawer close while payment is pending:** Disable the Cancel button and drawer close behavior after `hasTerminalChargeSucceededRef` is set. Force the user to retry until the product save succeeds.
3. **Accept and document:** The retry mechanism handles most cases. Document the risk and add monitoring for orphaned terminal payments.

### Bug 2: Silent failure on network error during product save

**Severity:** Medium
**Impact:** If `mutateAsync` throws (network error), no error message appears. The drawer stays open but the user doesn't know why.

**Fix:** Add `.catch()` or `await` with error handling in the `useSubscribeToTerminalPaymentSuccess` callback:

```tsx
useSubscribeToTerminalPaymentSuccess(() => {
  void finalizeTerminalProduct().catch(() => {
    // Error is already surfaced by React Query's onError
    // but we need to prevent the unhandled rejection
  });
});
```

Or add a `catch` block in `finalizeTerminalProduct` itself to show the error dialog for network failures.

### Bug 3: Unit test gap for network errors

**Severity:** Low
**Impact:** The test at line 490 only covers `{ success: false }` server responses. No test covers the case where `mutateAsync` throws an exception, which is what happens with actual network failures.

## Other test cases (code review assessment)

Since staging auth was blocked, these are assessed from code only:

| TC | Description | Code assessment |
|---|---|---|
| TC1 | Happy path: terminal charges then product saved | Implementation looks correct. `saveProduct` stashes payload, broadcasts `TerminalModalOpen`, `finalizeTerminalProduct` saves after charge. |
| TC2 | Cancel at reader | Correct. Closing the terminal modal triggers `TerminalModalClose` event. The stashed payload is cleared on next `saveProduct` call (new payload replaces old). No product or payment is created. |
| TC3 | Retry after failed save | **FAIL** - see above. Orphaned payment + error handling gap. |
| TC4 | Skip Allocation with Terminal | Correct in code. `isAllocatePayment: false` is included in the stashed payload. |
| TC5 | Product with taxes (amount verification) | Correct. `productTotalPrice` query provides server-computed total. Passed as `amount` in `TerminalModalOpen` payload. Falls back to `price * quantity` if query returns no data. |
| TC6 | Cash payment | No regression. Terminal code path is gated on `paymentMethod === PaymentMethod.Terminal`. Cash flows through the normal `mutateAsync` path. |
| TC7 | Card (tokenization) | No regression. Card tokenization is handled separately via `useSubscribeToTokenizationSuccess`. |
| TC8 | Pay By Link | No regression. PayByLink is excluded from the payment payload (line 198-203) and handled after product save. |
| TC9 | AddPaymentDrawer terminal | No regression. AddPaymentDrawer uses its own `saveSubmitCallback` which directly broadcasts `TerminalModalOpen` (line 110-115 of `AddPaymentDrawerFooter.tsx`). The AddProductDrawer changes don't touch this path. |

## Recommendation

Fix Bug 2 (silent failure) before merge - it's a one-line `.catch()`. For Bug 1 (orphaned payment), decide whether option 2 (prevent drawer close) is acceptable as a short-term mitigation, or whether this needs a backend change. The retry mechanism works, but losing the stashed payload on drawer close is a real risk.
