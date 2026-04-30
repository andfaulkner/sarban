# PAYM-16147 — VCC Manual Import (Bulk Card Ingestion)

**Jira epic:** https://cloudbeds.atlassian.net/browse/PAYM-16147 (In Progress)
**FE story:** https://cloudbeds.atlassian.net/browse/PAYM-16330 (In Progress) — row-based UI spec
**BE stories:** PAYM-16331 (Closed), PAYM-16332 (Closed)
**Assignee:** Andrew Faulkner

**Status (2026-04-23):** 6 PRs open, all REVIEW_REQUIRED. All 23 translation keys dispatched (18 original + 5 missing column headers). Code complete. Remaining: E2E test (R6), post-merge rollout (R8). See [todo doc](./paym-16147-todo.md) for phase checklist.

---

## Open PRs

| # | Repo | PR | Base | Title | CI |
|---|------|----|------|-------|-----|
| 1 | mfd | [#7649](https://github.com/cloudbeds/mfd/pull/7649) | `main` | extend /hotel/save_credit_card with force_vcc | no checks reported |
| 2 | mfd-common-permissions | [#708](https://github.com/cloudbeds/mfd-common-permissions/pull/708) | `dev` | add FF feature.payment-processing.vcc-manual-import | pass |
| 3 | mfd-common | [#2889](https://github.com/cloudbeds/mfd-common/pull/2889) | `dev` | add queryHash to useQueryPropertyPaymentConfiguration | pass |
| 4 | mfd-heads-and-beds | [#768](https://github.com/cloudbeds/mfd-heads-and-beds/pull/768) | `dev` | VCC import icon on reservations page | **TS2345 build failure** (see below) |
| 5 | mfd-payments | [#563](https://github.com/cloudbeds/mfd-payments/pull/563) | `dev` | VCC manual import row-based grid | pass |
| 6 | payment-sdk-workspaces | [#433](https://github.com/cloudbeds/payment-sdk-workspaces/pull/433) | `main` | horizontal prop for CardTokenForm | pass |

### Known CI issue: mfd-heads-and-beds #768

`isEnabled('PaymentVccManualImport')` fails TS2345 because the `PaymentVccManualImport` enum value doesn't exist in the type until mfd-common-permissions#708 is merged and its package version bumped. This is a dependency ordering issue, not a code bug. Fix: merge #708 first, bump the dep in mfd-heads-and-beds, then the build passes.

### Merge order

1. **mfd#7649** (BE, `main`) — endpoint must accept `force_vcc` before FE can submit
2. **mfd-common-permissions#708** (`dev`) — registers enum key
3. **payment-sdk-workspaces#433** (`main`) — optional, adds `horizontal` prop; can merge in parallel with #2
4. **mfd-common#2889** (`dev`) — route + queryHash for per-row cred fetch
5. **mfd-heads-and-beds#768** (`dev`) — icon (must bump mfd-common-permissions dep first)
6. **mfd-payments#563** (`dev`) — the actual VCC page

After `@cloudbeds/payment-tokenization` publishes from #433: bump dep in `repos/mfd-common/package.json`, pass `horizontal={true}` on `CardTokenForm` in `VccImportRow`, delete the `sx` override block.

### Unblocked bot review comments

- **mfd#7649**: 2 inline comments (BIN extraction from token_data, empty BIN early-return in VccValidationService). Not yet addressed.
- **mfd-payments#563**: 2 inline comments on `CardEntryStep.tsx` and `VccImportForm.tsx` — these files were **deleted** in the grid rebuild; the comments are stale and not actionable.
- **mfd-heads-and-beds#768**: CI failure agent reported the TS2345 issue (dependency ordering, explained above).
- All other PRs: "No issues found."

---

## Jira comment alerts (potential future scope changes)

### Cindy Alonso (Apr 6) — Channel Collect vs Hotel Collect branching

> The screen now supports both VCC and non-VCC cards. Branching logic depends on `is_hotel_collect_booking`: Channel Collect (0) uses Tokenex/vault, Hotel Collect (1) uses Stripe.js with 3DS.

She flagged a **DIST dependency**: MA-imported reservations lack `businessModel`/`GuaranteeType`, causing all reservations to default to Hotel Collect. A companion tool from DIST is needed to bulk-correct these flags. Without it, the screen can only support Channel Collect reservations.

**Current implementation does NOT handle this branching.** It is Tokenex-only, per the original PAYM-16330 spec ("MUST NOT use Stripe JS in this"). If this scope expansion is confirmed, it would require significant rework of the FE (conditional Stripe.js path) and possibly the BE.

### Other Jira comments (older, less impactful)

- **Wylan Swets (Apr 1)**: Suggested `activation_date` / `card_balance` as optional fields.
- **Marcos Borges (Mar 30)**: Confirmed BIN list > issuer list for VCC validation.
- **Cindy Alonso (Mar 30)**: Issuer info requires pinging Stripe — avoid at ingestion time.
- **Manuel Mendez Medina (Mar 30)**: Asked about known VCC issuers vs BINs.

---

## What this feature does

A dedicated page where an onboarding property can manually enter Virtual Credit Cards (VCCs) against existing reservations. Entry point: icon on Reservations page → `/vcc-import` → row-based grid:

1. Per-row: search reservation → select → fresh Tokenex creds fetched → Tokenex iframes for PAN + CVV render alongside cardholder name / expiration / `force_vcc` toggle
2. Press `+` → card tokenized via Tokenex → tokens POSTed to `/hotel/save_credit_card` (with `force_vcc`) → BE runs VCC validation → returns authoritative `is_vcc`
3. On success: row becomes read-only (BIN+last4 masked, CVV `***`, cardholder, expiration, BE-confirmed VCC status). New empty row appears below.
4. Active toggle on saved row → confirm modal → `/hotel/save_credit_card` with `is_active=0`
5. Delete-only-row → reset to empty initial state

Temporary per-property flag; turned off post-onboarding. Tokenex-only (never Stripe), even for Stripe properties.

---

## Feature flag

| Field | Value |
|---|---|
| LaunchDarkly key | `feature.payment-processing.vcc-manual-import` |
| Enum key (frontend) | `PaymentVccManualImport` (in `PaymentFlags.Property`) |
| PHP const | `PaymentProcessingFlags::VCC_MANUAL_IMPORT` |
| PHP feature class | `CloudBeds\MyFrontDesk\FeatureManagement\Features\Payments\VccManualImport` |
| Default | OFF in all envs; ON serves `true` |
| LD URL | https://app.launchdarkly.com/default/stage-ga/features/feature.payment-processing.vcc-manual-import/targeting |
| Registered in mfd-common-permissions | PR #708 — adds to `PaymentFlags.Property` |

---

## Repos touched & branches

| Repo | Branch | Base |
|---|---|---|
| `mfd` | `feat/PAYM-16147-vcc-manual-import` | `main` |
| `mfd-common` | `feat/PAYM-16147-vcc-manual-import` | `dev` |
| `mfd-heads-and-beds` | `feat/PAYM-16147-vcc-manual-import` | `dev` |
| `mfd-payments` | `feat/PAYM-16147-vcc-manual-import` | `dev` |
| `mfd-common-permissions` | `feat/PAYM-16147-add-ff-vcc-manual-import` | `dev` |
| `payment-sdk-workspaces` | `feat/PAYM-16147-card-token-form-horizontal-layout` | `main` |

---

## Deep technical reference (per-repo)

### mfd (PHP backend)

**Changed files (7, +303 lines):**
- `application/legacy/Payment/Hotel_Controller_PaymentTrait.php` (+73)
- `application/models/Credit_cards_model.php` (+1)
- `classes/Core/CreditCards/Repositories/CreditCardRepository.php` (+15)
- `classes/Core/CreditCards/Services/VccValidationService.php` (+89, new)
- `classes/FeatureManagement/Features/Payments/VccManualImport.php` (+20, new)
- `classes/FeatureManagement/Squads/PaymentProcessingFlags.php` (+2)
- `tests-phpunit11/classes/Core/CreditCards/Services/VccValidationServiceTest.php` (+103, new)

#### `Hotel_Controller_PaymentTrait::save_credit_card()` (line ~1050)

The existing `save_credit_card()` method now calls `$this->resolveForceVccFlag($post)` before passing to `credit_cards_model->save_credit_card()`.

**`resolveForceVccFlag(array $post): array`** (line ~1071):
1. Early-returns if `force_vcc` key absent from POST data
2. Evaluates `VccManualImport` feature flag for the property; early-returns if off
3. If `force_vcc` is false → sets `$post['is_vcc'] = false`
4. If `force_vcc` is true → extracts BIN via `extractBinForVccValidation()`, runs `VccValidationService::isVcc()`, sets `$post['is_vcc']` to the authoritative result

**`extractBinForVccValidation(array $post): string`** (line ~1110):
- Priority: `first_six` → `bin` → `token_card.bin` → strip non-digits from `token_data` (first 6 chars)
- Returns 6-digit BIN string

#### `VccValidationService` (`classes/Core/CreditCards/Services/VccValidationService.php`)

```php
public function isVcc(int $propertyId, string $bin, string $cardholderName): bool
```

Returns true if ANY check passes:
1. **`isKnownVccBin($bin)`** — checks against hardcoded BIN list:
   - `404505`, `428837`, `432193`, `434256`, `441006` (Booking.com)
   - `474503` (Expedia), `411111` (Expedia test)
   - `400002` (Agoda), `426684` (Hotels.com)
2. **`matchesOtaVccBin($propertyId, $bin)`** — queries `CreditCardRepository::existsOtaVccWithBin()`:
   ```sql
   SELECT COUNT(*) FROM credit_cards
   WHERE property_id = ? AND source = 'ota' AND is_vcc = 1 AND bin = ?
   ```
3. **`matchesVccCardholderPattern($cardholderName)`** — regex patterns:
   `/booking\.com/i`, `/expedia/i`, `/hotels\.com/i`, `/agoda/i`, `/vrbo/i`, `/travelport/i`, `/amadeus/i`, `/sabre/i`, `/^vcc\s/i`, `/virtual\s*card/i`, `/\bota\b/i`

#### `VccManualImport` PropertyFeature (`classes/FeatureManagement/Features/Payments/VccManualImport.php`)

Extends `PropertyFeature`, wraps `PaymentProcessingFlags::VCC_MANUAL_IMPORT` constant with default `false`.

#### `VccValidationServiceTest.php`

PHPUnit 11 test covering: known BIN match, OTA cross-ref match, cardholder regex matches (parameterized for Booking.com / Expedia VCC / Hotels.com / Agoda / Virtual Card / OTA), all-false fallback, BIN truncation to 6 digits.
**Not run locally** — must run via `bin/mfd phpunit --variant=11 --run tests-phpunit11/classes/Core/CreditCards/Services/VccValidationServiceTest.php`.

#### `Credit_cards_model::add_credit_card`

Now returns `is_vcc` in the response JSON (via the `$post['is_vcc']` injection from `resolveForceVccFlag`).

#### OpenAPI schema updates

- Request: added `force_vcc` (boolean) and `first_six` (string) properties
- Response: added `is_vcc` (boolean) property

---

### mfd-common (React shared library)

**VCC-specific commits (5):**
```
d3384adc9 chore(PAYM-16147): drop unused PcsConfiguration model + hook
ddde74123 feat(PAYM-16147): add queryHash option to useQueryPropertyPaymentConfiguration
74052cf86 feat(PAYM-16147): re-export useReservationSearch from mfdCommon/Contracts
f7c3254c7 fix(PAYM-16147): use enum key PaymentVccManualImport for isEnabled
3686b1dc0 refactor(PAYM-16147): rename flag key to feature.payment-processing.vcc-manual-import
```

**NOTE:** The `dev` branch has diverged significantly (biome migration, many unrelated payment model changes). The diff is huge. Only the VCC-specific changes matter.

#### Route: `src/routes/AppRoutes.tsx`

```tsx
{isEnabled('PaymentVccManualImport') && (
  <Route
    path="/vcc-import"
    element={
      <FederatedWrapper
        remoteId={RemoteId.Payments}
        module="./VCCImport"
      />
    }
  />
)}
```

Gated by the enum key `PaymentVccManualImport` (resolves via mfd-common-permissions).

#### `useQueryPropertyPaymentConfiguration` (`src/contracts/server-state/payments/useQueryPropertyPaymentConfiguration.ts`, NEW FILE)

```typescript
function useQueryPropertyPaymentConfiguration(
  withDisabledProcessors?: boolean,
  enabled = true,
  options: { queryHash?: string } = {},
)
```

- Hits `${API_BASE_ISLAND_URL}/payments-configuration/v1.0/property?propertyId=<PROPERTY_ID>`
- When `queryHash` is provided: included in the React Query key + `staleTime` set to 0 (forces fresh fetch)
- VCC import grid passes `queryHash: \`vcc-import:${rowId}\`` so each new row gets fresh Tokenex credentials

#### wmf-share re-exports (`src/contracts/wmf-share/serverState.ts`)

Added `useReservationSearch` export from `../server-state/payments` so mfd-payments can import it via `mfdCommon/Contracts`.

#### Deleted files

- `src/models/payments/PcsConfiguration.ts` (unused model)
- `src/models/payments/useQueryPcsConfiguration.ts` (unused hook)

---

### mfd-heads-and-beds (React MFE — reservations page)

**VCC-specific commits (4):**
```
777401a6 refactor(PAYM-16147): move VCC import icon alongside existing reservations icons
64d5be7f fix(PAYM-16147): use enum key PaymentVccManualImport for isEnabled
00963958 refactor(PAYM-16147): rename flag key to feature.payment-processing.vcc-manual-import
af85e77a feat(PAYM-16147): add VCC import icon to reservations page
```

#### `ReservationsPage.tsx` (line ~181)

```tsx
{isEnabled('PaymentVccManualImport') && (
  <Tooltip label={lang('payments/vcc_import')} shouldTriggerOnHover hasArrow placement="top">
    <IconButton
      variant="solid"
      icon={<CreditCardIcon />}
      onClick={() => navigate('/vcc-import')}
      data-testid="vcc-import-icon"
    />
  </Tooltip>
)}
```

- Icon placed **last** in the HStack (after Import, Import Bulk, Export, Print)
- Uses `CreditCardIcon` from `mfdCommon/ui-library`
- `navigate('/vcc-import')` uses React Router — the hash router makes this `#/vcc-import`

**NOTE:** The diff also includes unrelated changes (RESERVATION_TABLE_POLICY_COLUMNS, biome reformatting). Only the VCC icon block is ours.

---

### mfd-payments (React MFE — VCC import page)

**VCC-specific commits (5):**
```
b1d1780a refactor(PAYM-16147): remove duplicate cardholder name field from VCC grid
92b3733a refactor(PAYM-16147): tighten VCC import grid to a single inline row
72d4a787 refactor(payments): PAYM-16147 rebuild VCC import as row-based grid
8839f4c9 fix(PAYM-16147): use real gateway config and lazy-loaded CardTokenForm
d2d7f4aa fix(PAYM-16147): add required mutationKey to useVccImport
```

#### File tree

```
src/features/vcc-import/
├── components/
│   ├── InactivateConfirmModal/
│   │   ├── InactivateConfirmModal.tsx    (53 lines)
│   │   └── index.ts
│   ├── ReservationSearchField/
│   │   ├── ReservationSearchField.tsx    (159 lines)
│   │   └── index.ts
│   ├── VccImportGrid/
│   │   ├── VccImportGrid.tsx            (165 lines)
│   │   └── index.ts
│   └── VccImportRow/
│       ├── VccImportRow.tsx             (458 lines — largest file)
│       └── index.ts
├── hooks/
│   ├── useRows.ts                       (127 lines)
│   ├── useRowTokenexConfig.ts           (140 lines)
│   └── useSaveCreditCard.ts             (89 lines)
├── types/
│   └── vcc-import.types.ts              (73 lines)
└── utils/
    └── maskPanToken.ts                  (12 lines)

src/pages/VCCImport/
├── VCCImport.tsx                        (44 lines)
└── index.ts
```

#### Webpack/Rspack expose

```js
// rspack.config.ts line 12
'./VCCImport': './src/pages/VCCImport',
```

#### Types (`vcc-import.types.ts`)

```typescript
type RowStatus = 'empty' | 'editing' | 'saving' | 'saved' | 'inactivating' | 'inactive';

type VccImportRowState = {
  rowId: string;           // `row_${Date.now()}_${random}`
  status: RowStatus;
  reservation: ReservationSearchResult | null;
  forceVcc: boolean;       // default: true
  savedCard: SavedCardData | null;
};

type SavedCardData = {
  cardId: number;
  maskedPan: string;       // e.g. "424242*4242"
  cardType: string;
  cardholderName: string;
  expiration: string;      // "MM/YY"
  forceVccDeclared: boolean;
  isVccAuthoritative: boolean;
};

type SaveCreditCardResponse = {
  success: boolean;
  card_id?: number;
  token_data?: string;
  is_vcc?: boolean;
  card_details?: { card_type?: string; first_six?: string; last_four?: string; short_number?: string; };
};

type TokenizedCardData = {
  token: string; cvvToken: string; firstSix: string; lastFour: string;
  cardType: string; expMonth: string; expYear: string; cardholderName: string;
};
```

#### `useRows` hook (`hooks/useRows.ts`)

Row state machine. Creates initial state with one empty row. Methods:
- `setReservation(rowId, reservation)` — empty→editing on first pick
- `setStatus(rowId, status)` — direct status transition
- `markSaved(rowId, savedCard)` — marks row saved + appends new empty row if none exists
- `markInactive(rowId)` — saved→inactive
- `deleteRow(rowId)` — removes row; if last row deleted, resets to single empty row (AC-6)
- `updateRow(rowId, patch)` — generic partial update

#### `useRowTokenexConfig` hook (`hooks/useRowTokenexConfig.ts`)

Returns `RowTokenexConfig | null`. Null until both PCS data and API token resolve.

Key behaviors:
- Calls `useQueryPropertyPaymentConfiguration(false, true, { queryHash: \`vcc-import:${rowId}\` })` — forces fresh PCS fetch per row (PAYM-16330 NFR-1)
- Calls `getAccessToken()` (from `mfdCommon/DevExclusives`) per row, keyed on `rowId`
- Returns a `TokenexOnlyGateway` — always `{ tokenex: true, mode, useCVV }` — never Stripe
- `cvvRequired` from `credit_card_settings.requireCvvForPayment` (default true)
- `cardBrands` from `useHotelDataQuery().payment[].payment_code`

**Important:** The federated `.d.ts` for `useQueryPropertyPaymentConfiguration` doesn't include the `queryHash` option (it lags behind local mfd-common changes). The hook is cast to a local type signature to work around this:
```typescript
const useQueryPropertyPaymentConfiguration = useQueryPropertyPaymentConfigurationUntyped as (
  withDisabledProcessors?: boolean,
  enabled?: boolean,
  options?: { queryHash?: string },
) => ReturnType<typeof useQueryPropertyPaymentConfigurationUntyped>;
```

#### `useSaveCreditCard` hook (`hooks/useSaveCreditCard.ts`)

Wraps `useMutation` from `mfdCommon/Libs`. Two methods:

**`addCard(args)`** — POST to `/hotel/save_credit_card`:
```typescript
{
  property_id, booking_id, is_active: 1, suppress_client_errors: true,
  cardholder_name, card_name, mon_expir, year_expir,
  token_data, token_vault: 'tokenex', first_six, last_four,
  cvv (optional), force_vcc: 1|0
}
```

**`inactivateCard(args)`** — POST to `/hotel/save_credit_card`:
```typescript
{
  property_id, booking_id, is_active: 0, suppress_client_errors: true,
  id: cardId, card_id: cardId
}
```

`mutationKey: 'VccImportSaveCreditCard'`

#### `VCCImport` page (`pages/VCCImport/VCCImport.tsx`)

Minimal page wrapper. Calls `appLoaded()` + `setPageTitle()`. Renders `<VccImportGrid />` inside a white rounded container with heading.

#### `VccImportGrid` (`components/VccImportGrid/VccImportGrid.tsx`)

Owns the `useRows()` and `useSaveCreditCard()` hooks. Renders:
1. Hint text (`payments/vcc_import_grid_hint`)
2. Column headers (Reservation, Card Details, Force VCC, Actions)
3. `<VccImportRow>` for each row

Column widths defined in `VccImportRow.tsx` and consumed in both files:
```typescript
const VCC_GRID_COLUMN_WIDTHS = {
  reservation: '28%', card: 'auto', forceVcc: '90px', actions: '96px'
};
```

`handleSaveSuccess` builds `SavedCardData` from the response + tokenize data:
- `maskedPan` via `maskPanFromTokenData(data)` or `maskPanToken(tokenData)`
- `cardType` from tokenize data or response `card_details`
- `expiration` from tokenize data `cardExpire` (split on `/`)

#### `VccImportRow` (`components/VccImportRow/VccImportRow.tsx`)

The largest file (458 lines). Two render paths:

**Read-only path** (status === 'saved' | 'inactive'):
- Shows reservation info, masked PAN (mono font), cardholder, expiration, `***` for CVV
- VCC badge (purple if VCC, gray if not) + ⚠ tooltip if `forceVccDeclared !== isVccAuthoritative`
- Active toggle (Switch) → opens `InactivateConfirmModal`
- Delete button (CircleXmarkIcon)
- Inactive rows have 60% opacity + gray border

**Editable path** (status === 'empty' | 'editing' | 'saving'):
- Reservation column: either `<ReservationSearchField>` (empty) or reservation info + "Change reservation" link
- Card column: Spinner while `tokenexConfig` loading; placeholder text when ready
- Force VCC toggle (Switch, default checked, disabled until reservation selected)
- `+` button (AddIcon, mint colorScheme): enabled when `status === 'editing' && reservation exists`
- Delete button hidden on unmodified empty rows

**CardTokenForm** (below the row, separated by a border):
- Lazy-loaded via `CardTokenizationComponentLoader.load()`
- Rendered inside `<Suspense fallback={<Spinner/>}>`
- Props: `env, apiToken, propertyId, lang, mode, gateway, cardBrands, fields, validateOnBlur, onSubmit, onError`
- The `fields` config: cardNumber required, expiry required, cvv conditional on `cvvRequired`, cardholderName not required
- **CSS `sx` override** flattens CardTokenForm's default stacked layout into a horizontal flex row:
  - `form, form > div, form > fieldset` → `display: flex, flexDirection: row, flexWrap: wrap, gap: 12px`
  - Labels shrunk to 11px
  - Submit button hidden (`display: none`) — submission triggered externally

**Submit flow** (`handleAddClick`):
```typescript
const tokenization = await CardTokenizationComponentLoader.load();
const { valid } = await tokenization.validate();
if (valid) await tokenization.submit();
```

`tokenization.submit()` triggers `CardTokenForm`'s `onSubmit` callback → `handleTokenize`:
1. Extracts expMonth/expYear from `data.cardExpire` (splits on `/`, pads 2-digit year)
2. Calls `addCard(...)` with all fields
3. On success: `onSaveSuccess(response, data)` → parent builds `SavedCardData`, calls `markSaved`
4. On error: `onSaveError()` → parent resets to `editing`, toast notification shown

#### `ReservationSearchField` (`components/ReservationSearchField/ReservationSearchField.tsx`)

Per-row reservation picker:
- Uses `useReservationSearch()` from `mfdCommon/Contracts` (which calls `/hotel/get_customer_reservation`)
- 300ms debounce on input
- Filters results to type === 'Reservation'
- Dropdown shows: identifier, customerName, date range, status
- On select: calls `onSelect(reservation)`, clears query, resets search
- Auto-focuses input when `autoFocus` prop is true

#### `InactivateConfirmModal` (`components/InactivateConfirmModal/InactivateConfirmModal.tsx`)

Standard Chakra Modal with:
- Title: `payments/vcc_import_inactivate_title`
- Body: `payments/vcc_import_inactivate_body`
- Cancel (ghost) + Inactivate (red, with loading state)

#### `maskPanToken` (`utils/maskPanToken.ts`)

```typescript
export function maskPanToken(token: string): string {
  return token.replace(/\D+/g, '*');
}
// "424242ABACAS4242" → "424242*4242"
```

---

### mfd-common-permissions

**Commit:** `5797d0e feat: add FF feature.payment-processing.vcc-manual-import`
**Branch:** `feat/PAYM-16147-add-ff-vcc-manual-import`

Registers `PaymentVccManualImport` in `PaymentFlags.Property` mapping to LD key `feature.payment-processing.vcc-manual-import`.

---

### payment-sdk-workspaces

**Commit:** `6a9d867e feat(pt): add horizontal layout opt-in to CardTokenForm / PaymentCardForm`
**Branch:** `feat/PAYM-16147-card-token-form-horizontal-layout`

Adds opt-in `horizontal` boolean prop to `CardTokenForm` and `PaymentCardForm`. When true, renders fields in a horizontal flex row instead of the default stacked layout. Once merged and `@cloudbeds/payment-tokenization` publishes, mfd-payments can replace the CSS `sx` hack with `horizontal={true}`.

---

## Translation keys

18 keys dispatched to Crowdin (sync-translations.yaml ran successfully 2026-04-23):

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

5 additional keys dispatched 2026-04-23 (sync-translations.yaml run ID 24858112446):
- `payments/vcc_import_col_reservation` — "Reservation" (column header)
- `payments/vcc_import_col_card_details` — "Card details" (column header)
- `payments/vcc_import_col_actions` — "Actions" (column header)
- `payments/vcc_import_card_details_below` — "Card fields below" (hint text in card column)
- `payments/vcc_import_add_card` — "Add card" (aria-label for `+` button)

All 23 translation keys are now dispatched. Note: `payments/vcc_import_cardholder_placeholder` was dispatched in the original batch but is not referenced in the current code (removed during the grid rebuild).

---

## Environment setup reference

### Local dev
```bash
cd /Users/andrew.faulkner/projects/cloudbeds
./cb status          # confirm all repos on feature branches
docker ps | grep mfd # all MFE containers running
# Launch: /launch-frontend if anything's down
```

### Open property
```
https://hotels.cloudbeds-stage.com/connect/177070#/reservations
```

### Restart a single MFE after code changes
```bash
docker restart mfd-payments   # or mfd-common, mfd-heads-and-beds, mfd-common-permissions
until curl -sf -ok https://mfd-payments.cloudbeds-local.com/remoteEntry.js; do sleep 2; done
```

---

## Known gotchas / lessons

1. **Bundle cache can stick.** Webpack dev servers sometimes don't pick up tsx changes via HMR in federated setups. `docker restart <mfe>` and wait for remoteEntry.js to 200.
2. **Flag timing on initial load.** Direct nav to `#/vcc-import` on fresh reload may fall through to dashboard if flag hasn't resolved. Visit `/reservations` first.
3. **`isEnabled(...)` takes the ENUM key, not the LD key.** Pass `'PaymentVccManualImport'`, not `'feature.payment-processing.vcc-manual-import'`.
4. **`useMutation` from `mfdCommon/Libs` requires `mutationKey`.** Omitting throws `Missing mutation key` at render.
5. **`useReservationSearch` had to be added to `mfdCommon/Contracts` wmf-share.** Not everything is exported by default.
6. **`CardTokenForm` submit is module-level.** `CardTokenizationComponentLoader.load()` returns `{ validate, submit, CardTokenForm }`. Ref-based submit doesn't work.
7. **Federated `mfdCommon/Components` types return `any`.** Must cast `CardTokenForm` to a local `CardTokenFormProps` type.
8. **mfd has no `dev` branch.** PRs target `main`. dev-ga deploys from `main`.
9. **`useMutation<TPayload, TApiPayload, TData>` generic order.** If `mutateAsync(payload: Foo): Promise<Bar>`, use `useMutation<Foo, Foo, Bar>`.
10. **`useQueryPropertyPaymentConfiguration` is a NEW file in mfd-common** (not a modification of an existing one). The old approach used a `PcsConfiguration` model/hook which was deleted.
11. **The `sx` override for CardTokenForm horizontal layout is a temporary hack.** Will be replaced by `horizontal={true}` prop after payment-sdk-workspaces#433 merges and the dep is bumped.

---

## Session changelog

- **2026-04-23 (morning)** — Initial wizard-based build (backend + 4 MFEs). Flag created in LD. Completed Phase A (real gateway config, lazy-loaded CardTokenForm). mfd#7628 backend PR opened.
- **2026-04-23 (afternoon)** — PAYM-16330 scope change detected: row-based grid, `/save_credit_card` + `force_vcc`, Tokenex-only, fresh creds per row. Archived wizard implementation, planned R1–R8.
- **2026-04-23 (evening)** — Rebuilt R1–R4. BE pivoted to `/save_credit_card`. FE rebuilt as row grid. 18 translation keys drafted. Lint + tsc clean. 4 feature branches pushed. 5 PRs opened + 1 for horizontal prop in payment-sdk-workspaces.
- **2026-04-23 (late)** — This session: verified all 6 PRs are OPEN/REVIEW_REQUIRED. Identified: mfd-heads-and-beds build failure (dependency ordering on #708), Unblocked stale comments on deleted files in mfd-payments, Cindy's Apr 6 scope expansion comment (Channel Collect vs Hotel Collect). Enriched doc with comprehensive technical details from all repos. Found 5 additional translation keys in code that weren't dispatched.
- **2026-04-23 (follow-up)** — Dispatched 5 missing R5b translation keys (run ID 24858112446). Cross-referenced all lang() calls in `src/features/vcc-import/` and `src/pages/VCCImport/` — 21 unique keys found in code, all now dispatched (23 total including `cardholder_placeholder` which is dispatched but unused in current code).

---

## Remaining work

1. ~~**Dispatch missing translation keys**~~ — Done. All 23 keys dispatched.
2. **Follow-up after payment-sdk-workspaces#433 merges** — bump `@cloudbeds/payment-tokenization` dep in mfd-common, swap CSS `sx` hack for `horizontal={true}` prop
3. Install the new @cloudbeds/payment-tokenization version, and make sure it updates in the correct repository (wherever it gets invoked in the /vcc-import page)
4. **R8 — Post-merge rollout** — verify on dev-ga, then stage-ga; enable flag for target property; run test plan; disable flag when done
5. **Evaluate Cindy's Apr 6 scope expansion** — Channel Collect vs Hotel Collect branching may require significant rework if confirmed as required for v1

---

**Last updated:** 2026-04-23 by Claude. All code complete. 6 PRs open. Awaiting reviews + merge.
