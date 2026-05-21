# PAYM-16147 / PAYM-16330 — TODO

Companion to [`paym-16147-vcc-manual-import.md`](./paym-16147-vcc-manual-import.md). Reflects the post-PAYM-16330 scope change (row-based grid, `/save_credit_card` + `force_vcc`, Tokenex-only, fresh creds per row).

Legend: `[ ]` pending · `[~]` in progress · `[x]` done

---

## Phase R1 — Backend

- [x] **R1 — Pivoted BE to `/hotel/save_credit_card` + `force_vcc`** (mfd `208d5365fed`)
  Kept the feature branch. Deleted the new `CreditCard::importVcc` action and its dedicated imports/properties. Extended `Hotel_Controller_PaymentTrait::save_credit_card` with a private `resolveForceVccFlag` helper: when `force_vcc` is in the post data and the `VccManualImport` flag is on for the property, BIN is extracted from `first_six` / `token_data`, `VccValidationService::isVcc` runs, and the stored `is_vcc` is the authoritative result. `Credit_cards_model::add_credit_card` now returns `is_vcc` in the response. OpenAPI schemas updated. `VccValidationService`, `VccManualImport`, flag const, and `CreditCardRepository::existsOtaVccWithBin` retained.

- [x] **R1b — PHPUnit coverage for `VccValidationService`** (`tests-phpunit11/classes/Core/CreditCards/Services/VccValidationServiceTest.php`)
  Covers: known BIN match, OTA cross-ref match, cardholder regex matches (parameterized for Booking.com / Expedia VCC / Hotels.com / Agoda / Virtual Card / OTA), all-false fallback, BIN truncation to 6 digits. Not run locally (docker backend not running this session) — must be run via `bin/mfd phpunit --variant=11 --run tests-phpunit11/classes/Core/CreditCards/Services/VccValidationServiceTest.php` before the PR is merged.

## Phase R2 — Frontend rebuild (mfd-payments)

- [x] **R2 — Rebuilt VCC import as row-based grid** (mfd-payments `72d4a787`)
  Replaced the wizard. New structure:
  - `src/pages/VCCImport/VCCImport.tsx` → renders `VccImportGrid`.
  - `VccImportGrid` owns rows via `useRows` and renders `VccImportRow` per row.
  - `useRows` hook: row state machine (`empty | editing | saving | saved | inactivating | inactive`; deleting only row → reset to single empty row).
  - `VccImportRow` dispatches between editable form and read-only/inactive display; auto-focuses reservation search on the active empty row.
  - `ReservationSearchField` wraps `useReservationSearch` (from `mfdCommon/Contracts`).
  - `useRowTokenexConfig(rowId)` fetches fresh PCS config per row — `rowId` goes into the queryHash so each new row hits the API. Forces a Tokenex-only gateway config regardless of the property's configured processor (NFR-2).
  - `useSaveCreditCard` exposes `addCard({ ..., forceVcc })` and `inactivateCard({ cardId, bookingId })` — both POST `/hotel/save_credit_card`.
  - `maskPanToken` masks non-digit runs in the Tokenex token with `*`.
  - CardTokenForm is still used for Tokenex iframes, but the gateway config passed to it is always `{ tokenex: true, ... }` so the Stripe branch inside CardTokenForm is never taken.

  Deleted: `VccImportForm`, `ReservationSearchStep`, `CardEntryStep`, `ImportedCardsList`, `useImportSession`, `useVccCardFormConfig`, `useVccImport`.

- [x] **R2b — Saved-row read-only render** (in `VccImportRow`)
  Masked PAN, CVV as `***`, cardholder / expiration / BE-confirmed `is_vcc`, `cardId` preserved on the row state for inactivation. ⚠ icon + tooltip when user-declared `force_vcc` differs from authoritative `is_vcc`. Next empty row appended on save success.

- [x] **R2c — Active toggle + confirm modal → `/hotel/save_credit_card`**
  `InactivateConfirmModal` gates the flow; on confirm, `useSaveCreditCard.inactivateCard` posts `id + card_id + is_active=0 + booking_id + property_id + suppress_client_errors=true`. Row transitions to `inactive` on success, back to `saved` on error.

## Phase R3 — Reservations-page icon (mfd-heads-and-beds)

- [x] **R3 — Moved icon alongside the existing 4 icons** (mfd-heads-and-beds `777401a6`)
  VCC icon is now last in the HStack (after Import, Import Bulk, Export, Print) rather than first. Uses `CreditCardIcon` from `mfdCommon/ui-library` (no card-with-arrow icon available). Flag gate + tooltip preserved. Added `data-testid="vcc-import-icon"` for E2E.

## Phase R4 — Route wiring (mfd-common)

- [x] **R4 — Route unchanged; dropped unused PCS config model** (mfd-common `ddde74123` + `d3384adc9`)
  `/vcc-import` → `FederatedWrapper(RemoteId.Payments, './VCCImport')` still gated by `PaymentVccManualImport` in `AppRoutes.tsx`. `useQueryPropertyPaymentConfiguration` now accepts an optional `queryHash` so the grid can force-refresh per row; `staleTime` is 0 when queryHash is set. Deleted the unused `PcsConfiguration` model + `useQueryPcsConfiguration` hook from `src/models/payments/`. `useReservationSearch` re-export in `mfdCommon/Contracts` retained.

## Phase R5 — Translations

- [~] **R5 — Re-draft translation keys for grid UI + dispatch Crowdin sync**
  18 keys dispatched (sync-translations.yaml ran successfully 2026-04-23). **5 additional keys found in code that were NOT dispatched** — see R5b below.

  ```json
  {
    "payments/vcc_import": "Import VCC",
    "payments/vcc_import_page_title": "Import VCCs",
    "payments/vcc_import_grid_hint": "Enter one reservation and card per row. Press + to save and open the next row.",
    "payments/vcc_import_search_placeholder": "Search by reservation ID or guest name",
    "payments/vcc_import_no_reservations_found": "No reservations found",
    "payments/vcc_import_change_reservation": "Change reservation",
    "payments/vcc_import_cardholder_placeholder": "Cardholder name",
    "payments/vcc_import_force_vcc": "Force VCC",
    "payments/vcc_import_force_vcc_overridden": "Card was not detected as a VCC. Stored as a regular card.",
    "payments/vcc_import_badge_vcc": "VCC",
    "payments/vcc_import_badge_not_vcc": "Not VCC",
    "payments/vcc_import_badge_inactive": "Inactive",
    "payments/vcc_import_delete_row": "Delete row",
    "payments/vcc_import_error_import_failed": "Failed to import card",
    "payments/vcc_import_inactivate_title": "Inactivate card",
    "payments/vcc_import_inactivate_body": "This card will no longer be chargeable. Are you sure?",
    "payments/vcc_import_inactivate_cancel": "Cancel",
    "payments/vcc_import_inactivate_confirm": "Inactivate"
  }
  ```

  Dispatch command after user confirmation:

  ```bash
  gh workflow run sync-translations.yaml --repo cloudbeds/mfd-lang --ref main \
    -f target=frontend \
    -f commit_message="feat(translations): PAYM-16147 add VCC bulk import grid keys" \
    -f create_pr=false \
    -f english_strings_json='<json above as single line>'
  ```

- [x] **R5b — Dispatch 5 missing translation keys** (dispatched 2026-04-23, run ID 24858112446)
  These keys are used in the code but were NOT included in the original dispatch:
  ```json
  {
    "payments/vcc_import_col_reservation": "Reservation",
    "payments/vcc_import_col_card_details": "Card details",
    "payments/vcc_import_col_actions": "Actions",
    "payments/vcc_import_card_details_below": "Card fields below",
    "payments/vcc_import_add_card": "Add card"
  }
  ```

## Phase R6 — E2E test

- [ ] **R6 — Full E2E manual test on property 177070**
  Prereq: BE live locally (`bin/mfd start` on feature branch) or merged to dev-ga. Verify:
  - Flag off → icon hidden, `/vcc-import` falls through.
  - Flag on → icon visible at bottom-right; page loads with single empty row; reservation search focused.
  - Search → select → fresh `payments-configuration` call visible per row in network tab.
  - `+` disabled until required fields filled.
  - `+` success → POST `/save_credit_card` → row freezes correctly (masked PAN, CVV `***`, `cardId`, `force_vcc`) → new empty row below.
  - Override scenario (`force_vcc=ON` + BE returns `is_vcc=false`) → ⚠ icon + message.
  - Active toggle → confirm modal → inactivate POST → row marked inactive.
  - Delete only row → empty state.
  - Multiple sequential rows → each fetches its own Tokenex creds.

## Phase R7 — PRs

- [x] **R7 — Ran `npm run biome check` (lint) on mfd-payments**
  Biome binary was missing (npm registry unavailable); copied it from mfd-folio's node_modules. Fixed all findings on the new VCC files: formatting via `--write`, removed an unused var, tightened the `useRowTokenexConfig` effect body so `rowId` is a real dependency. Final state: **0 errors, 0 warnings** on `src/features/vcc-import` + `src/pages/VCCImport`. TypeScript (`tsc --noEmit`) also clean.

- [x] **R7b — 5 PRs opened (1 BE + 3 FE + 1 shared library)**
  mfd#7628 was already closed before this session, so opened a fresh BE PR instead of editing it.
  - BE: https://github.com/cloudbeds/mfd/pull/7649 (base: `main`)
  - mfd-common: https://github.com/cloudbeds/mfd-common/pull/2889 (base: `dev`)
  - mfd-heads-and-beds: https://github.com/cloudbeds/mfd-heads-and-beds/pull/768 (base: `dev`)
  - mfd-payments: https://github.com/cloudbeds/mfd-payments/pull/563 (base: `dev`)
  - **payment-sdk-workspaces: https://github.com/cloudbeds/payment-sdk-workspaces/pull/433 (base: `main`)** — adds opt-in `horizontal` prop to `CardTokenForm` / `PaymentCardForm`. Once merged and `@cloudbeds/payment-tokenization` publishes, mfd-common bumps the dep and mfd-payments swaps its CSS `sx` hack for `horizontal={true}`.

  Merge order:
  1. mfd#7649 (BE, target `main`) — must land first so the endpoint accepts `force_vcc`.
  2. mfd-common-permissions#708 (target `dev`).
  3. payment-sdk-workspaces#433 (target `main`) — can land in parallel; release of `@cloudbeds/payment-tokenization` unblocks the follow-up mfd-common dep bump.
  4. mfd-common#2889 (target `dev`).
  5. mfd-heads-and-beds#768 (target `dev`).
  6. mfd-payments#563 (target `dev`).

  Follow-up after `@cloudbeds/payment-tokenization` publishes: bump the dep in `repos/mfd-common/package.json`, pass `horizontal={true}` on `CardTokenForm` in `VccImportRow`, delete the `sx` override block.

  Each PR cross-links PAYM-16147 and PAYM-16330. No AI attribution in commit messages or PR bodies.

## Phase R9 — UX Feedback (from Marcos review, 2026-05-13/14/15)

Branch: `feat/PAYM-16147-vcc-manual-import-improvements` in mfd-payments, mfd-common, mfd-heads-and-beds.

### Design (use cb-design Nebula audit)

- [x] **R9a — Nebula design system audit + fix** (mfd-payments, `9d3cfa41`)
  Audited all VCC import components against Nebula tokens. Fixed 19 violations: font sizes bumped from 12px→14px (body text), 11px→12px (secondary); removed legacy blue top-border accent; replaced 4 hardcoded hex colors with theme tokens; removed uppercase on headers (sentence case); aligned heights/spacing to 8px grid; switched badge colorSchemes to Nebula names (brand/muted); used dusk for destructive button; increased dropdown border-radius to 8px.

- [x] **R9b — Reservation search dropdown styling** (mfd-payments, `9d3cfa41`)
  Updated in the same commit: explicit 14px font sizes on result identifiers and customer names, 12px on date/status line, proper lightning.900 text colors, 8px padding on list items, 8px border radius on dropdown container.

- [x] **R9h — Search results should match main MFD search bar** (mfd-payments, `c97ceae2`)
  Restyled dropdown to match MFD search: lightning.50 hover, fog.200 item separators, matching box shadow, customer name as primary with identifier right-aligned, dates + status on second line.

- [x] **R9i — Selected reservation in-row display should match Reservations page** (mfd-payments, `c97ceae2`)
  Added date range and formatted status to reservation display in both saved and editable rows. Uses property date format and sentence-case status labels.

- [x] **R9j — Format status values and dates per property settings** (mfd-payments, `c97ceae2`)
  Replaced hardcoded `.toLocaleDateString()` with `usePropertyDateFormat` + `date-fns format()`. Raw API status values (e.g., `checked_out`) now formatted to sentence case via `formatStatusLabel` utility.

### Functional

- [x] **R9c — Fix + button activation** (mfd-payments, `5fa923da`)
  Removed field tracking entirely. The + button is always clickable once a reservation is selected. Clicking it calls `validate()` which shows inline errors on empty required fields, then submits if valid.

- [x] **Stop VCC page from redirecting on direct URL visit** (mfd-core `90e8c4c59c2`, mfd-common `01677a217`, mfd-payments `3dcffefd`)

  **Problem:** Visiting `#/vcc-import` directly (cold load or hard refresh) always redirected to `#/dashboard`, even though the React route existed.

  **Root cause:** MFD has a dual routing system. During app bootstrap, the legacy mfd-core JavaScript loads before React Router mounts. Specifically, `bet.navigation.ts` in mfd-core processes the current URL hash against a registry of known routes (the legacy menu system from `getMainMenu.ts`). If the hash doesn't match any registered menu item, line 296-297 hard-redirects to the dashboard:

  ```js
  // bet.navigation.ts:294-298
  if (!BET[moduleName] || !BET[moduleName].init) {
    if (!menuItem || (menuItem as MenuItem).hide) {
      window.location.hash = `#/${getDefaultRouteName()}`; // → dashboard
    }
    return;
  }
  ```

  Since `vcc-import` was never registered in the legacy menu, the redirect fired before React Router had a chance to match the route. This is why in-app navigation worked (React was already mounted and handled hash changes directly) but cold loads didn't.

  Other React-only routes like `/reservations` avoid this because they ARE registered in the legacy menu (`getMainMenu.ts` has `{ id: 'reservations', ... }`). The legacy system finds the menu item, skips the redirect, returns early, and React Router takes over.

  **Fix:** Register `vcc-import` as a menu item in mfd-core's `getMainMenu.ts`:

  ```js
  {
    id: 'vcc-import',
    label: 'VCC Import',
    hiddenAllowed: true,
  },
  ```

  This is sufficient because the legacy navigation only needs to *find* the menu item to skip the redirect — it doesn't need a `BET` module or `init` function. The `hiddenAllowed: true` flag is for sidebar configuration (which is dead code — the Vue sidebar was replaced by the React navbar). The item won't appear in any visible menu.

  Additionally, the feature flag gate was removed from the route definition in mfd-common `AppRoutes.tsx` (the route always renders) and from the `VCCImport` component in mfd-payments (the flag only controls the icon's visibility on the Reservations page in mfd-heads-and-beds, not page access).

  **Why other approaches failed:**
  - Moving the flag check into the component with `isReady` guard: LD reported `isReady: true` but `isEnabled` returned `false` for the cast enum key, so the component redirected anyway.
  - Nesting under `/cloudbeds_payments/vcc-import`: Would work but changes the URL, which the user didn't want.

  **Tested on stage** via named manifest `paym-16545` — hard refresh on `#/vcc-import` stays on the page.

- [x] **R9d — Force VCC: change toggle to checkbox** (mfd-payments, `a279a553`)
  Replaced Switch with Checkbox in both editable rows (interactive) and saved rows (locked/disabled). Now clearly "yes/no" without resembling an activate/deactivate control.

- [x] **R9e — X button behavior: delete vs dismiss** (mfd-payments, `a279a553`)
  Removed X button from saved rows (card deletion not supported via API). Before submission, X still clears/dismisses the row as before.

- [x] **R9f — Activate/Deactivate moved to Actions column** (mfd-payments, `a279a553`)
  Moved the activate/deactivate Switch from the Force VCC column to the Actions column on saved rows. Inactive rows show a "muted" badge instead.

- [x] **R9g — Bug: dismissing 2nd row doesn't re-show search box** (mfd-payments, `9f58ff56`)
  `deleteRow` only created a new empty row when all rows were removed. When the deleted row was the only editable one (with saved rows remaining), no empty row was appended. Now checks for any empty/editing row after deletion and appends one if missing.

- [x] **R9h — Reservation link to actual reservation** (mfd-payments, `5e7782e9`)
  Reservation identifier in saved rows is now a `Link` (lightning.500, underline on hover) that opens `#/reservations?reservationId=<id>` in a new tab.

- [x] **R9l — Ensure all text is translatable** (mfd-payments, `ac27cadc`)
  Scanned all VCC import files. Found one hardcoded string: "VCCs" section heading in VCCImport.tsx — replaced with `lang('payments/vcc_import_section_title')`. All other user-visible text already goes through `lang()`. Dispatched 2 new keys to Crowdin: `payments/vcc_import_section_title` ("VCCs") and `payments/vcc_import_col_active` ("Active").

- [x] **R9m — Label deactivate column header** (mfd-payments, `ac27cadc`)
  The Actions column (which now contains the activate/deactivate toggle for saved rows) had no header label. Added "Active" header text via `lang('payments/vcc_import_col_active')` matching the other column headers in style.

## Phase R8 — Rollout

- [ ] **R8 — Post-merge verification on dev-ga then stage-ga**
  After all 5 merges: confirm deploys (dev-ga first, stage-ga on release cycle). Enable flag for target onboarding property in each env. Re-run R6 test plan there. After manual imports complete, disable the flag — this feature is intentionally temporary.

---

**Last updated:** 2026-05-15 — R9a/R9b/R9h/R9i/R9j done (design). R9c in progress (verify on stage). Remaining: R9d–R9g, R9k, R9l (functional), R8 (rollout).
