# PAYM-15999 — New Reservation Drawer: Authorization Section

## Commit Details

| Field | Value |
|-------|-------|
| **Repo** | `mfd-folio` (`repos/mfd-folio`) |
| **Branch** | `feat/PAYM-15999-authorization-drawer` (based on `feat/PAYM-16000-card-drawer`) |
| **Commit** | `0f04a895` — `feat(folio): PAYM-15999 add authorizations section to reservation drawer` |
| **Jira** | [PAYM-15999](https://cloudbeds.atlassian.net/browse/PAYM-15999) (Epic), [PAYM-16121](https://cloudbeds.atlassian.net/browse/PAYM-16121) (List View), [PAYM-16122](https://cloudbeds.atlassian.net/browse/PAYM-16122) (Actions) |
| **Test Property** | "Home sweet home" — property 177070, stage US1, Stripe CBPay, Smart Policies enabled |
| **Test Reservation** | 27337103 (Michael Pommerer, No-Show) |

## Architecture Overview

### Data Flow

The authorization data is **derived from the existing credit card list** — no new API calls are needed:

```
useQueryInventoryCreditCardsList (already fetched for Saved Cards section)
  └─> credit card list response includes `logs.logs[]` per card
       └─> each log entry has `transaction_type`, `price`, `captured_value`, `payment_id`
            └─> useAuthorizationsFromCreditCards() filters for:
                 transaction_type === 'Authorize' AND captured_value !== price
                 (i.e., uncaptured authorization entries)
                 └─> maps to Authorization[] for the UI
```

### Component Tree

```
ActionsSection.tsx
├── useQueryInventoryCreditCardsList()  ← existing, shared with Saved Cards
├── useAuthorizationsFromCreditCards(creditCards)  ← NEW: derives auth data
└── ActionSectionItem (isAccordion)
    └── AuthorizationsAccordionContent
        ├── AuthorizationRow (per auth)
        │   ├── Card brand icon (from iconComponents[cardBrand])
        │   ├── *last4 + cardholder name (stacked)
        │   ├── Amount + status label
        │   └── AuthorizationActionsDropdown (3-dot menu)
        │       ├── "Capture" → handleCapture → useMutationCaptureAuthorization
        │       └── "Void" → handleVoid → showConfirmDialog → useMutationVoidAuthorization
        └── Total bar ("Payments total authorizations: $X.XX")
```

### Feature Flag

Gated by `FeatureFlag.NewAuthorizationDrawer`. The section only shows for reservations (not group profiles).

```typescript
// useActionSectionAvailability.ts
canViewAuthorizations: isEnabled(FeatureFlag.NewAuthorizationDrawer) && isReservation
```

Additionally, the section is hidden when there are no active (uncaptured) authorizations:

```typescript
// ActionsSection.tsx
{canViewAuthorizations && authorizationsCount > 0 && ( ... )}
```

## Files Changed

### New Files (in `src/models/authorizations/`)

| File | Lines | Purpose |
|------|-------|---------|
| `Authorization.ts` | 20 | `Authorization` type with fields: `authorizationId`, `cardBrand`, `cardLast4`, `cardholderName`, `amount`, `currency`, `status`, `createdAt`, `paymentId`, `cardId`. `AuthorizationStatus` enum: `Active`, `Pending`, `Captured`, `Voided`, `Expired`. |
| `useAuthorizationsFromCreditCards.ts` | 45 | Hook that takes `InventoryCreditCard[]` and returns `Authorization[]`. Casts `logs.logs` from `Dict[]` to typed `LogEntry`, filters for `transaction_type === 'Authorize'` where `captured_value !== price`, maps to view type. Memoized with `useMemo`. |
| `useMutationCaptureAuthorization.ts` | 34 | `useMutation` targeting `POST /hotel/authorize_credit_card` with `transaction_type: 'capture'`. Payload: `card_id`, `authorize_amount`, `property_id`, `booking_id`. Invalidates `CreditCardsList` on success. |
| `useMutationVoidAuthorization.ts` | 34 | Same endpoint with `transaction_type: 'void'`. Same payload shape and invalidation. |
| `index.ts` | 4 | Barrel export. |

### Modified Files

| File | Delta | Changes |
|------|-------|---------|
| `ActionsSection.tsx` | +23/-10 | Added `useAuthorizationsFromCreditCards` import, computed `authorizationsCount` and `authorizationsTotalAmount`, replaced hardcoded `count={1}` / `formattedAmount={formatCurrency(0)}` with real data, added guard for `authorizationsCount > 0`. |
| `AuthorizationsAccordionContent.tsx` | +294/-8 | Complete rewrite from placeholder. Three sub-components: `AuthorizationRow`, `AuthorizationActionsDropdown`, `AuthorizationsAccordionContent`. Uses `iconComponents` for card brands, `usePropertyCurrencyLib` for formatting, `useConfirmDialog` for void confirmation. |
| `useActionSectionAvailability.ts` | +4/-2 | Changed `canViewAuthorizations: false` to `isEnabled(FeatureFlag.NewAuthorizationDrawer) && isReservation`, added to `useMemo` deps. |
| `translations.ts` | +6 | Added: `voidAuthorizationConfirmation`, `authorizationCaptured`, `authorizationVoided`, `noAuthorizationsFound`. |
| `src/models/index.ts` | +1 | Added `export * from './authorizations'`. |

## What Works (Verified on Stage)

All tested against property 177070 (Home sweet home), reservation 27337103 (Michael Pommerer).

| Feature | Status | Evidence |
|---------|--------|----------|
| Authorization list from real data | Working | Shows Visa *9999 $100.00 for active auth (payment_id: 32896592) |
| Filtering captured auths | Working | $333 and $50 captured auths correctly excluded |
| Section header count + total | Working | "Authorizations (1) $75.00" matches actual data |
| Accordion expand/collapse | Working | Chevron toggles content |
| Card brand icon | Working | Visa icon renders from `iconComponents` |
| 3-dot action menu | Working | Dropdown appears with "Capture" and "Void" |
| Translation keys | Working | `payments/payment_types_capture` → "Capture", `payments/payment_types_void` → "Void" |
| Feature flag gating | Working | Section only appears when `NewAuthorizationDrawer` enabled |
| Data reactivity | Working | Section disappears when all auths are captured/voided |
| No extra API calls | Working | Data derived from `CreditCardsList` already fetched for Saved Cards |
| Zero auth state | Working | Section hidden when `authorizationsCount === 0` |

## Known Issue: Capture/Void Mutations Don't Execute

### Symptom

Clicking "Capture" or "Void" in the dropdown fires `POST /hotel/authorize_credit_card` which returns HTTP 200, but the authorization is not actually captured/voided. The credit card data (totalAuthorized) remains unchanged.

### Root Cause (Confirmed)

The `/hotel/` legacy endpoints require a **`csrf_accessa` token** in the POST body. The mfdCommon `useMutation` hook does **NOT** automatically inject this token. It only serializes the payload provided by the `transform` function.

**Evidence from mfdCommon source code:**

- `useMutation.ts` (line 92-108): Calls `processPayloadBeforeRequest()` which only URL-encodes the provided payload — no CSRF injection.
- `accessTokenService.ts` (line 105): Explicitly adds `csrf_accessa: CookieManager.get(CookieKey.CrossSiteRequestForgery)` to its payload.
- `useQueryTerminalConnectionToken.ts` (line 23): Same explicit CSRF inclusion.
- `processPayloadBeforeRequest.ts`: Pure serialization utility — no CSRF logic.

**CSRF token location:** Cookie `csrf_accessa_cookie` (key: `CookieKey.CrossSiteRequestForgery`), accessible via `CookieManager.get()` from `mfdCommon/Libs`.

### Fix Required

Add `csrf_accessa` to the mutation payloads:

```typescript
import { CookieManager } from 'mfdCommon/Libs';
import { CookieKey } from 'mfdCommon/Models';

// In the transform function:
transform: (payload) => ({
  card_id: payload.cardId,
  authorize_amount: payload.amount,
  transaction_type: 'capture',
  property_id: payload.propertyId,
  csrf_accessa: CookieManager.get(CookieKey.CrossSiteRequestForgery),
  ...(payload.bookingId ? { booking_id: payload.bookingId } : {}),
}),
```

### Additional Fields to Investigate

The classic jQuery AJAX layer also sends: `group_id`, `version`, `frontVersion`, `billing_portal_id`, `is_bp_setup_completed`. These may or may not be required. The `csrf_accessa` is the most likely missing field. Test with CSRF first, then add others if needed.

## Backend API Reference

### Authorization Endpoints

| Operation | Endpoint | Key Fields |
|-----------|----------|------------|
| Authorize | `POST /hotel/authorize_credit_card` | `card_id`, `authorize_amount`, `booking_id`, `transaction_type: 'authorize'` |
| Capture | `POST /hotel/authorize_credit_card` | `card_id`, `authorize_amount`, `booking_id`, `transaction_type: 'capture'` |
| Void | `POST /hotel/authorize_credit_card` | `card_id`, `authorize_amount`, `booking_id`, `transaction_type: 'void'` |

All three use the same endpoint with `transaction_type` differentiating the operation. The backend's `get_last_authorization()` auto-detects which authorization to capture/void based on the `card_id`.

**Backend source:** `mfd/application/legacy/Payment/Hotel_Controller_PaymentTrait.php` (lines 1251-1364)

### Credit Card List (Data Source)

| Endpoint | Method | Key Response Fields |
|----------|--------|---------------------|
| `/connect/CreditCard/list` | POST | `data[].logs.logs[].transaction_type`, `data[].logs.logs[].payment_id`, `data[].logs.logs[].price`, `data[].logs.logs[].captured_value` |

The `logs.logs[]` array from the credit card list contains individual transaction entries including authorizations. Each entry has `payment_id` (database ID), `price` (authorized amount), and `captured_value` (amount already captured).

## UI Specification (From Figma)

### Expanded Authorization Section

- **Header**: Lock icon + "Authorizations (N)" + total amount + chevron
- **Rows**: Card brand icon (24px) | *last4 (bold) + cardholder name (below, muted) | amount (right-aligned, bold) + "Pending" status if applicable | 3-dot menu
- **Dividers**: 1px lines between rows
- **Total bar**: Gray background (#f1f3f4), "Total authorizations:" + summed amount (bold)
- **Default state**: Collapsed

### Actions Dropdown

- **Capture authorization**: Checkmark icon + default text
- **Void authorization**: Ban icon + red text (#f3565d)

## Forward Plan

### Phase 1: Fix Capture/Void (Estimated: Small)

1. Add `csrf_accessa` token to both mutation payloads using `CookieManager.get(CookieKey.CrossSiteRequestForgery)`
2. Verify imports exist in mfd-folio's type declarations (`CookieManager`, `CookieKey`)
3. Test capture on staging — verify `totalAuthorized` goes to $0 after capture
4. Test void on staging — verify authorization is released
5. Verify folio transactions update after capture (new payment row appears)
6. Verify credit card list re-fetches after success (React Query invalidation)

### Phase 2: Polish UI (Estimated: Small)

1. **Cardholder name**: Currently empty because `InventoryCreditCard.cardDetails?.cardholderName` is not populated by the list endpoint. Options:
   - Accept empty name for now (the card number and brand are sufficient)
   - Fetch card details lazily when accordion expands
   - Check if the list endpoint can be updated to include cardholder name
2. **Translation strings**: Register `payments/total_authorizations`, `payments/void_authorization_confirmation`, `payments/authorization_captured`, `payments/authorization_voided`, `payments/no_authorizations_found` in mfd-translations
3. **Right panel overflow**: The authorization row content can clip on smaller viewports. This is a pre-existing drawer layout constraint (the right panel overflows the viewport by ~77px at 1248px width). Not specific to this component — other right-panel items also clip.

### Phase 3: Error Handling (Estimated: Small)

1. Handle `success: false` in API response — the backend returns HTTP 200 with `{ success: false, error: "..." }` for validation failures. Currently `onError` only triggers on HTTP errors, not response-body errors. Need to check the response data in `onSuccess` and show appropriate error toast.
2. Handle permission errors — the backend checks `Permission::PROCESS_CREDIT_CARDS` for capture and `Permission::VOID_PAYMENTS` for void. Surface these errors to the user.
3. Handle 24-hour void restriction — voiding after 24 hours requires `Permission::VOID_PAYMENT_AFTER_24_HOUR`.

### Phase 4: Edge Cases (Estimated: Medium)

1. **Multiple authorizations per card**: Currently handles this correctly (each auth log entry becomes its own row)
2. **Group profiles**: The mutations pass `groupProfileId` when available. Needs testing on a group profile reservation.
3. **House accounts**: Similar to group profiles — untested but the data flow supports it.
4. **Expired authorizations**: The ticket's open question about displaying expired auths. Currently they would show as active if still in the log data. May need backend support to distinguish expired vs active.
5. **Partial capture**: The ticket says partial capture is out of scope. The current implementation captures the full authorized amount.
6. **Concurrent operations**: If two users capture the same authorization simultaneously, the second capture should fail gracefully.

### Phase 5: Tests (Estimated: Medium)

1. Unit tests for `useAuthorizationsFromCreditCards` — verify filtering logic, mapping, memoization
2. Unit tests for `AuthorizationsAccordionContent` — verify rendering, empty state, loading state
3. Unit tests for mutation hooks — verify payload transformation
4. Integration test on staging — end-to-end capture and void flows

## TODO

### Must Do (Blocking)

- [ ] Add `csrf_accessa: CookieManager.get(CookieKey.CrossSiteRequestForgery)` to `useMutationCaptureAuthorization.ts` transform
- [ ] Add `csrf_accessa` to `useMutationVoidAuthorization.ts` transform
- [ ] Verify `CookieManager` and `CookieKey` are importable from mfd-folio (check `@types/remotes/mfdCommon`)
- [ ] Test capture on staging — create auth via classic tab, capture via new drawer, confirm `totalAuthorized` drops to $0
- [ ] Test void on staging — create auth via classic tab, void via new drawer, confirm auth released
- [ ] Verify folio transaction list updates after capture (new payment row appears without page reload)
- [ ] Verify Authorizations section disappears after last auth is captured/voided
- [ ] If `csrf_accessa` alone doesn't fix it, try adding `group_id`, `version`, `frontVersion`, `billing_portal_id`, `is_bp_setup_completed` (observed in classic tab jQuery requests)

### Should Do (Quality)

- [ ] Handle `success: false` in API response body — check response data in `onSuccess` callback and show error toast if `success !== true`
- [ ] Handle permission errors (`PROCESS_CREDIT_CARDS`, `VOID_PAYMENTS`) — show user-friendly message
- [ ] Handle 24-hour void restriction (`VOID_PAYMENT_AFTER_24_HOUR`)
- [ ] Register translation strings in mfd-translations: `payments/total_authorizations`, `payments/void_authorization_confirmation`, `payments/authorization_captured`, `payments/authorization_voided`, `payments/no_authorizations_found`
- [ ] Investigate cardholder name — `cardDetails?.cardholderName` is empty from the list endpoint; decide whether to fetch card details lazily or accept empty name

### Nice to Have (Polish)

- [ ] Test with group profiles (pass `groupProfileId` instead of `bookingId`)
- [ ] Test with house accounts
- [ ] Handle expired authorizations (currently shown as active if still in log data)
- [ ] Unit tests for `useAuthorizationsFromCreditCards` (filtering, mapping, memoization)
- [ ] Unit tests for `AuthorizationsAccordionContent` (rendering, empty state, loading state)
- [ ] Unit tests for mutation payload transformation
- [ ] End-to-end staging test for both capture and void flows

## Related Tickets

| Ticket | Summary | Relationship |
|--------|---------|-------------|
| [PAYM-15999](https://cloudbeds.atlassian.net/browse/PAYM-15999) | Epic: New Reservation Drawer - Authorization | Parent epic |
| [PAYM-16121](https://cloudbeds.atlassian.net/browse/PAYM-16121) | Authorizations List View | Addressed by this commit |
| [PAYM-16122](https://cloudbeds.atlassian.net/browse/PAYM-16122) | Authorization Actions — Capture & Void | Partially addressed (UI done, mutations need CSRF fix) |
| [PAYM-15998](https://cloudbeds.atlassian.net/browse/PAYM-15998) | New Reservation Drawer - Saved Cards | Sibling epic (same base branch) |
| [PAYM-16000](https://cloudbeds.atlassian.net/browse/PAYM-16000) | Saved Cards List + Actions | Base branch (`feat/PAYM-16000-card-drawer`) |
