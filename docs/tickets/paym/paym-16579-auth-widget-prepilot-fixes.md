# PAYM-16579: Authorization Widget — Pre-Pilot Fixes

## Overview

The authorization widget (PAYM-15999) is code-complete and feature-flagged behind `NewAuthorizationDrawer`. This ticket consolidates fixes surfaced during the Engineering/Product/UX review that must land before pilot rollout.

## Repos & Branches

| Repo | Branch | Base | Changes |
|------|--------|------|---------|
| mfd-folio | `feat/PAYM-16579-auth-widget-prepilot-fixes` | dev | All code changes |
| mfd-translations | via `/cb-mfe:add-mfe-translations` workflow | dev | New translation keys |

## Change Summary

### 1. Toast Notifications (mfd-folio)

**Files:**
- `src/features/AddPaymentDrawer/hooks/useSavePayment.tsx`
- `src/features/FolioTab/context/EventStreamingProvider.tsx`
- `src/features/FolioTab/models/authorizationToastOverride.ts` (new)
- `src/features/FolioTab/components/RightPanel/models/translations.ts`

**1.1 — Remove toast for 3DS authorizations:**
The `EventStreamingProvider` shows a generic "Transaction submitted" toast on `FolioAddPayment` drawer close. For 3DS auth, the alert dialog is sufficient. Use a module-level toast override flag set by `useSavePayment` before closing the drawer — the EventStreamingProvider checks it and suppresses the toast.

**1.2 — Rephrase non-3DS authorization success toast:**
Same mechanism: `useSavePayment` sets a custom toast override with new copy:
- Title: "Successful Authorization"
- Description: "it will appear on the Authorizations widget shortly"

Both keys go through the translation pipeline.

### 2. Authorization Widget Display (mfd-folio)

**Files:**
- `src/features/FolioTab/components/RightPanel/ActionsSection/ActionsSection.tsx`
- `src/features/FolioTab/components/RightPanel/ActionsSection/ActionSectionItem.tsx`
- `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx`
- `src/features/FolioTab/components/RightPanel/models/translations.ts`

**2.1 — Total label "Total Capturable":**
Change `translations.totalAuthorizations` to new key `totalCapturable`. Filter total sum to include only `Active` status authorizations.

**2.2 — Exclude pending 3DS from total:**
In `AuthorizationsAccordionContent`, filter `authorizations` by status when computing `totalAmount`. Pending authorizations still appear in the list but don't contribute to the total.

**2.3 — Collapsed header shows total amount only:**
`ActionSectionItem` accordion variant currently always shows `formattedAmount`. Modify to accept an `isExpandedFormattedAmountHidden` prop (or similar). When the accordion is expanded, hide the amount from the header. The `ActionsSection` passes the capturable total to the authorization item.

**2.4 — Pending 3DS rows rendered grayed out:**
In `AuthorizationRow`, when `authorization.status === Pending`, apply reduced opacity, subdued text color (`fog.400`), and muted background.

### 3. Capture Flow (mfd-folio)

**Files:**
- `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx`
- `src/features/FolioTab/components/RightPanel/ActionsSection/components/CaptureAuthorizationModal.tsx` (new)
- `src/features/FolioTab/components/RightPanel/models/translations.ts`

**3.1 — Capture opens a modal supporting partial amounts:**
Currently `handleCapture` fires the capture mutation directly with the full amount. Change it to open a `CaptureAuthorizationModal` (modeled after `CaptureCreditCardModal`) pre-filled with the authorization amount. Add max validation: amount cannot exceed the authorized amount.

**3.2 — Partial capture releases remainder:**
Add a warning message in the capture modal: "Any un-captured portion will be released and cannot be recovered." Translation key: `payments/capture_partial_release_warning`.

### 4. Visual Design Standards (mfd-folio)

**Files:**
- `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx`
- `src/features/FolioTab/components/RightPanel/ActionsSection/ActionsSection.tsx`

**4.1 — Match Figma spec:**
Review spacing in the total row. Ensure separator dividers match Figma token values. Verify padding/margin against design tokens.

**4.2 — Remove horizontal line glitch at top of summary section:**
Conditional on `NewAuthorizationDrawer` FF. Investigate and fix the stray `<Divider>` or border that appears. Likely caused by the ActionsSection's container border or VStack divider behavior when the authorization section is the last item before the SummarySection.

### 5. 3DS Pending State Handling (mfd-folio)

**Files:**
- `src/features/FolioTab/components/RightPanel/ActionsSection/components/AuthorizationsAccordionContent.tsx`

**5.1 — No actions on pending 3DS authorizations:**
When `authorization.status === Pending`, hide the `AuthorizationActionsDropdown` entirely (or render an empty placeholder to preserve layout).

### 6. Backend-driven Action Availability

**Status: DEFERRED — dependency on backend confirmation.**
The ticket notes that the available-actions endpoint needs to confirm it returns correct actions for authorization-typed transactions. The frontend is already structured to consume `availableActions` from transaction records. Once the backend confirms, we'll wire the authorization widget to read from it.

### 7. Auto-refresh After State Changes (mfd-folio)

**Status: Already handled.**
All three mutations (`useMutationCaptureAuthorization`, `useMutationVoidAuthorization`, `useMutationCreditCardAction`) invalidate `RqQueryKey.CreditCardsList`. The authorization widget derives its data from `useQueryInventoryCreditCardsList` → `useAuthorizationsFromCreditCards`. Query invalidation automatically triggers re-fetch.

Verified:
- §7.1 Authorize: `useMutationCreditCardAction` → invalidates `CreditCardsList` ✓
- §7.2 Void: `useMutationVoidAuthorization` → invalidates `CreditCardsList` ✓
- §7.3 Capture: `useMutationCaptureAuthorization` → invalidates `CreditCardsList` ✓

## Implementation Order

1. §5.1 + §2.4 — Pending row handling (foundation for other changes)
2. §2.1 + §2.2 — Total capturable calculation
3. §2.3 — Collapsed/expanded header amount
4. §3.1 + §3.2 — Capture modal
5. §1.1 + §1.2 — Toast changes
6. §4.1 + §4.2 — Visual polish
7. Translation keys via workflow
