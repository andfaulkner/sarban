# PAYM-16916: Import Cards booking_id precision loss

## Context

The Import Cards screen (Payments > Import Cards) sends the wrong `booking_id` when saving/inactivating/reactivating a card. The backend returns reservation IDs as strings (protected by `InternalApiConvertIntToString`), but the frontend casts them to `Number` before sending them back. IDs exceeding `Number.MAX_SAFE_INTEGER` (2^53 - 1 = `9007199254740991`) lose precision — odd values round to the nearest even number, producing a different reservation's ID.

**Example from the ticket:** `Number("9080486847665449")` yields `9080486847665448`, which belongs to an unrelated reservation on a different property.

This is a growing problem: multi-island IDs are allocated globally and are increasingly above the safe threshold.

## Root cause

`useSaveCreditCard.ts` types `booking_id` as `number` in its API payload and argument types. This forces all 3 call sites to cast via `Number(row.reservation.id)`, destroying precision on large IDs.

## Fix

Change `bookingId` / `booking_id` from `number` to `string` in the type definitions, and remove the `Number()` casts and `Number.isNaN()` guards at all 3 call sites. The backend accepts string values for `booking_id` without issue (MySQL coerces automatically, and the endpoint uses `empty()` which is type-agnostic).

### Files to modify (all in `repos/mfd-payments/src/features/import-cards/`)

**1. `hooks/useSaveCreditCard.ts` — change types**

- `SaveCardApiPayload.booking_id`: `number` → `string` (line 7)
- `SaveCardAddArgs.bookingId`: `number` → `string` (line 26)
- `SaveCardInactivateArgs.bookingId`: `number` → `string` (line 39)

**2. `components/ImportCardsGrid/ImportCardsGrid.tsx` — remove casts**

- Line 68 (`handleInactivate`): replace `const bookingId = Number(row.reservation.id)` + `Number.isNaN` guard (lines 68-71) with `const bookingId = row.reservation.id`
- Line 95 (`handleReactivate`): replace `const bookingId = Number(row.reservation.id)` + `Number.isNaN` guard (lines 95-98) with `const bookingId = row.reservation.id`

**3. `components/ImportCardsRow/ImportCardsRow.tsx` — remove cast**

- Line 154 (`handleTokenize`): replace `const bookingId = Number(row.reservation.id)` + `Number.isNaN` guard + error toast (lines 154-161) with `const bookingId = row.reservation.id`

### Existing code that already does it right

- `ReservationSearchResult.id` is `string` (`import-cards.types.ts:6`)
- `SearchResult.id` is `string` (`useReservationSearch.ts:42`)
- `ApiCustomerReservation.id` is `string` (`useReservationSearch.ts:11`)
- The entire data pipeline from API → component state is already string-typed; the cast only happens at the final step before the save request

### Not in scope (follow-up consideration)

- `SaveCardInactivateArgs.cardId` is also typed as `number`. If card IDs use the same multi-island allocation and can exceed MAX_SAFE_INTEGER, this has the same risk. Worth auditing separately but not part of this ticket's fix.

## Verification

1. **TypeScript compilation:** `npx tsc --noEmit` in mfd-payments — confirms no type errors from the string change
2. **Unit tests:** `npm test` in mfd-payments — confirms no test regressions
3. **Manual test:** Navigate to Import Cards on a staging property with large IDs, add/inactivate a card, confirm the network request sends the correct `booking_id` string matching the selected reservation
4. **Console sanity check:** `Number.isSafeInteger(Number(bookingId))` is no longer relevant since we never convert
