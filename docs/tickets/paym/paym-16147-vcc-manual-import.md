# PAYM-16147: VCC Manual Import

## Summary

New feature-flagged VCC (Virtual Credit Card) Import page allowing properties to manually enter OTA virtual credit cards during onboarding. Accessible from the Reservations list page via a credit card icon, the page provides a bulk-like workflow: search for a reservation, enter card details via a PCI-compliant TokenEx iframe, submit, repeat.

The backend validates whether each card is actually a VCC using BIN list matching, OTA cross-referencing, and cardholder name pattern matching before storing the `is_vcc` flag.

## Feature Flag

`VccManualImport` — property-scoped, intended to be temporary (enabled during onboarding, disabled after).

## Changed Repos

| Repo | Branch | Base | Changes |
|------|--------|------|---------|
| mfd-payments | `feat/PAYM-16147-vcc-manual-import` | `dev` | New VCC Import page, feature directory, hooks, TokenEx integration |
| mfd-heads-and-beds | `feat/PAYM-16147-vcc-manual-import` | `dev` | Feature-flagged CreditCardIcon on Reservations toolbar |
| mfd-common | `feat/PAYM-16147-vcc-manual-import` | `dev` | `/vcc-import` route via FederatedWrapper |
| mfd | `feat/PAYM-16147-vcc-manual-import` | `main` | `importVcc` endpoint, VccValidationService, feature flag class |

## Changes by Repo

### mfd-payments

**New files:**
- `src/pages/VCCImport/` — Federated page entry point
- `src/features/vcc-import/types/vcc-import.types.ts` — TypeScript types
- `src/features/vcc-import/hooks/useVccImport.ts` — Mutation hook for import API
- `src/features/vcc-import/hooks/useImportSession.ts` — Session state for bulk workflow
- `src/features/vcc-import/hooks/useVccCardFormConfig.ts` — TokenEx config (env, apiToken, propertyId)
- `src/features/vcc-import/components/ReservationSearchStep/` — Search and select reservation
- `src/features/vcc-import/components/CardEntryStep/` — TokenEx PaymentCardForm for card entry
- `src/features/vcc-import/components/ImportedCardsList/` — Session log with VCC status badges
- `src/features/vcc-import/components/VccImportForm/` — Two-step orchestrator (search → card → repeat)

**Modified files:**
- `webpack.config.ts` — Added `./VCCImport` federation expose
- `src/pages/index.ts` — Added VCCImport export
- `package.json` — Added `@cloudbeds/payment-tokenization` dependency

### mfd-heads-and-beds

**Modified files:**
- `src/pages/ReservationsPage/ReservationsPage.tsx` — Added feature-flagged `CreditCardIcon` button before existing import icons, navigating to `/vcc-import`

### mfd-common

**Modified files:**
- `src/routes/AppRoutes.tsx` — Added feature-flagged `/vcc-import` route loading `./VCCImport` from `RemoteId.Payments`

### mfd (PHP backend)

**New files:**
- `classes/Core/CreditCards/Services/VccValidationService.php` — VCC validation: BIN list check, OTA cross-reference, cardholder name pattern matching
- `classes/FeatureManagement/Features/Payments/VccManualImport.php` — Property-scoped feature flag

**Modified files:**
- `application/controllers/connect/CreditCard.php` — New `importVcc()` endpoint with feature flag guard, permission check, VCC validation, card storage
- `classes/Core/CreditCards/Repositories/CreditCardRepository.php` — `existsOtaVccWithBin()` method for OTA cross-reference
- `classes/FeatureManagement/Squads/PaymentProcessingFlags.php` — `VCC_MANUAL_IMPORT` constant

## User Flow

1. User navigates to Reservations page → sees CreditCard icon (when flag enabled)
2. Clicks icon → navigates to `/vcc-import`
3. Searches for a reservation by guest name or ID
4. Selects a reservation from results
5. TokenEx iframe loads — user enters PAN, CVV, expiration, cardholder name
6. Clicks "Add" → card is tokenized client-side, tokens sent to backend
7. Backend validates VCC status and stores card with `is_vcc` flag
8. Form resets to search step for next card (bulk workflow)
9. Session log at bottom shows all imported cards with VCC/Not VCC status

## VCC Validation Strategy

Backend validates via three checks (any true → `is_vcc: true`):

1. **Known VCC BIN list** — First 6 digits matched against curated BIN list (Booking.com, Expedia, Agoda, Hotels.com)
2. **OTA cross-reference** — Checks if property has existing OTA cards (`source=ota`, `is_vcc=true`) with matching BIN
3. **Cardholder name patterns** — Regex matching against known OTA VCC name patterns

## Remaining Work

- Translation keys (`payments/vcc_import_*`) need adding to `mfd-translations`
- LaunchDarkly flag `VccManualImport` needs creation
- Hardcoded `lang: 'en'` in card form config should read user locale
- Unit tests for VccValidationService and frontend components
- BIN list may need expansion from production data analysis
