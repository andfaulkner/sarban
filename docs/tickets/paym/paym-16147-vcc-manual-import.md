# PAYM-16147 — VCC Manual Import (Bulk Card Ingestion)

**Jira epic:** https://cloudbeds.atlassian.net/browse/PAYM-16147 (In Progress)
**FE story:** https://cloudbeds.atlassian.net/browse/PAYM-16330 (In Progress) — row-based UI spec
**BE stories:** PAYM-16331 (Closed), PAYM-16332 (Closed)
**Assignee:** Andrew Faulkner

**Status (2026-04-30):** 5 PRs open (mfd#7649 closed — superseded by PAYM-16384). All 23 translation keys dispatched. FE branches rebased. `@cloudbeds/payment-tokenization@3.6.0-vcc.1` published with `horizontal` prop and installed in mfd-common + mfd-payments. `first_six` removed from FE payload. Manual testing in progress.

---

## Open PRs

| # | Repo | PR | Base | Title | CI |
|---|------|----|------|-------|-----|
| ~~1~~ | ~~mfd~~ | ~~[#7649](https://github.com/cloudbeds/mfd/pull/7649)~~ | ~~`main`~~ | ~~extend /hotel/save_credit_card with force_vcc~~ | **CLOSED** — superseded by PAYM-16384 (mfd#7697, merged Apr 28) |
| 2 | mfd-common-permissions | [#708](https://github.com/cloudbeds/mfd-common-permissions/pull/708) | `dev` | add FF feature.payment-processing.vcc-manual-import | pass |
| 3 | mfd-common | [#2889](https://github.com/cloudbeds/mfd-common/pull/2889) | `dev` | add queryHash to useQueryPropertyPaymentConfiguration | pass |
| 4 | mfd-heads-and-beds | [#768](https://github.com/cloudbeds/mfd-heads-and-beds/pull/768) | `dev` | VCC import icon on reservations page | **TS2345 build failure** (see below) |
| 5 | mfd-payments | [#563](https://github.com/cloudbeds/mfd-payments/pull/563) | `dev` | VCC manual import row-based grid | pass |
| 6 | payment-sdk-workspaces | [#433](https://github.com/cloudbeds/payment-sdk-workspaces/pull/433) | `main` | horizontal prop for CardTokenForm | pass |

### Known CI issue: mfd-heads-and-beds #768

`isEnabled('PaymentVccManualImport')` fails TS2345 because the `PaymentVccManualImport` enum value doesn't exist in the type until mfd-common-permissions#708 is merged and its package version bumped. This is a dependency ordering issue, not a code bug. Fix: merge #708 first, bump the dep in mfd-heads-and-beds, then the build passes.

### Merge order

1. ~~**mfd#7649** (BE, `main`)~~ — **CLOSED.** Superseded by PAYM-16384 (mfd#7697, merged Apr 28). The `/hotel/save_credit_card` endpoint already accepts `force_vcc` and returns `is_vcc` on `main`.
2. **mfd-common-permissions#708** (`dev`) — registers enum key
3. **payment-sdk-workspaces#433** (`main`) — adds `horizontal` prop; `@cloudbeds/payment-tokenization@3.6.0-vcc.1` published from this branch
4. **mfd-common#2889** (`dev`) — route + queryHash for per-row cred fetch + bumped payment-tokenization to `3.6.0-vcc.1`
5. **mfd-heads-and-beds#768** (`dev`) — icon (must bump mfd-common-permissions dep first)
6. **mfd-payments#563** (`dev`) — the actual VCC page + bumped payment-tokenization to `3.6.0-vcc.1`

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
  token_data, token_vault: 'tokenex', last_four,
  cvv (optional), force_vcc: 1|0
}
```
**Note:** `first_six` was removed from the payload on 2026-04-30. PAYM-16384 extracts the BIN from the Tokenex `token_data` server-side via `BinLookupService`, making `first_six` dead weight.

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
11. **The `sx` override for CardTokenForm horizontal layout was a temporary hack.** Replaced by `horizontal={true}` prop in `@cloudbeds/payment-tokenization@3.6.0-vcc.1`.
12. **`@cloudbeds/payment-tokenization` version string is baked at build time.** The webpack build reads the version from `packages/payment-tokenization/package.json` (the SOURCE, not `dist/package.json`) and embeds it as a string literal in `dist/index.js`. If you bump the version in `dist/package.json` AFTER building, the bundle still contains the old version. **You MUST bump the source `package.json` BEFORE running `npm run build:payment-tokenization`.** Verify with: `grep -o '3\.6\.0-vcc\.[0-9]*' packages/payment-tokenization/dist/index.js`.
13. **npm publish is immutable — you cannot overwrite a published version.** If you publish `3.6.0-vcc.0` with the wrong build baked in, you get `E409 Conflict` trying to republish. The only fix is to bump to a new version (`3.6.0-vcc.1`) and republish. This bit us: the first `3.6.0-vcc.0` publish had `3.5.1` baked into `dist/index.js`, and the registry copy could not be replaced.
14. **`@cloudbeds/payment-tokenization` is NOT a Module Federation shared dep.** It's bundled directly into `mfd-common` as a lazy chunk via `CardTokenizationComponentLoader` (`import('@cloudbeds/payment-tokenization')`). Updating the version in `mfd-common/package.json` and restarting the container is what picks up the new version — not MF sharing.
15. **PAYM-16384 superseded our backend PR.** mfd#7697 (merged Apr 28) implemented `force_vcc` on `/hotel/save_credit_card` using `BinLookupService` to extract BIN from Tokenex token server-side. Our mfd#7649 was closed. The API contract is compatible — FE sends `force_vcc`, BE returns `is_vcc`. FE no longer needs to send `first_six`.

---

## Session changelog

- **2026-04-23 (morning)** — Initial wizard-based build (backend + 4 MFEs). Flag created in LD. Completed Phase A (real gateway config, lazy-loaded CardTokenForm). mfd#7628 backend PR opened.
- **2026-04-23 (afternoon)** — PAYM-16330 scope change detected: row-based grid, `/save_credit_card` + `force_vcc`, Tokenex-only, fresh creds per row. Archived wizard implementation, planned R1–R8.
- **2026-04-23 (evening)** — Rebuilt R1–R4. BE pivoted to `/save_credit_card`. FE rebuilt as row grid. 18 translation keys drafted. Lint + tsc clean. 4 feature branches pushed. 5 PRs opened + 1 for horizontal prop in payment-sdk-workspaces.
- **2026-04-23 (late)** — This session: verified all 6 PRs are OPEN/REVIEW_REQUIRED. Identified: mfd-heads-and-beds build failure (dependency ordering on #708), Unblocked stale comments on deleted files in mfd-payments, Cindy's Apr 6 scope expansion comment (Channel Collect vs Hotel Collect). Enriched doc with comprehensive technical details from all repos. Found 5 additional translation keys in code that weren't dispatched.
- **2026-04-23 (follow-up)** — Dispatched 5 missing R5b translation keys (run ID 24858112446). Cross-referenced all lang() calls in `src/features/vcc-import/` and `src/pages/VCCImport/` — 21 unique keys found in code, all now dispatched (23 total including `cardholder_placeholder` which is dispatched but unused in current code).
- **2026-04-30 (morning)** — Revisited ticket state. Discovered PAYM-16384 (mfd#7697) merged Apr 28, superseding our mfd#7649 BE PR. Rebased all 5 FE branches onto their base branches (resolved merge conflicts in mfd-common-permissions and mfd-heads-and-beds). Removed `first_six` from FE payload (dead weight now that BE extracts BIN from Tokenex token server-side).
- **2026-04-30 (afternoon)** — Manual testing revealed 3 issues: (1) card fields vertically stacked instead of horizontal, (2) can't add multiple rows, (3) can't submit. Traced horizontal layout issue to `@cloudbeds/payment-tokenization` — the CSS `sx` hack didn't work because selectors (`form > div`) didn't match Chakra's DOM structure (`.FieldsSectionBody` class). Fix: use native `horizontal` prop from PR #433. Replaced `sx` hack with `horizontal={true}` and minimal sx (only hiding submit button).
- **2026-04-30 (afternoon, cont.)** — Published `@cloudbeds/payment-tokenization@3.6.0-vcc.0` but with wrong version baked in (`3.5.1` in `dist/index.js`) because version was bumped in dist AFTER build. Webpack reads version from SOURCE `package.json`. Bumped source to `3.6.0-vcc.0` and rebuilt — correct version now in dist. But E409 Conflict on republish (immutable registry). Bumped to `3.6.0-vcc.1`, rebuilt, published successfully. Installed in mfd-common + mfd-payments. Browser confirms `Build version: 3.6.0-vcc.1`. Horizontal layout still not rendering — investigating.
- **2026-04-30 (evening)** — Horizontal layout root cause: `CSSResetPT.tsx` in payment-tokenization sets `.LongTextControl { width: 100% }`, overriding the flex-row container. Fix: added child selector overrides in `sectionBodySx` when `horizontal=true` — `.LongTextControl { width: auto; flex: 1 1 150px }` and `.ShortTextControl { max-width: none; flex: 0 1 120px }`. Published `@cloudbeds/payment-tokenization@3.6.0-vcc.2`, installed in mfd-common + mfd-payments. Browser screenshot confirmed all 4 fields on one horizontal row.
- **2026-04-30 (evening, cont.)** — Full manual testing revealed 6 additional issues (see "Issues found during manual testing" section below). These need fixing before the feature is shippable.
- **2026-04-30 (night)** — Fixed Issues 1–5, 7, 8 in one pass. Structural rework of `VccImportRow.tsx`: card fields now render inline in the card details column (not a separate row below); `+` button moved inline next to card fields; `FieldsSectionHeading` hidden via CSS; `handleError` made a no-op (toast spam fix); actions column narrowed to 48px. Published `@cloudbeds/payment-tokenization@3.6.0-vcc.3` with `alignItems: flex-start` fix. Browser-verified: all changes working, CVV wraps to second row on narrow viewport (acceptable responsive behavior). Issue 6 (`+` button enable logic) deferred — acceptable now that toast spam is fixed.

---

## Issues found during manual testing (2026-04-30)

These issues were found during hands-on browser testing on the VCC Import page (`#/vcc-import`). They need to be fixed before the feature can ship.

### Issue 1: "PAYMENT DETAILS" section heading should be hidden

**What:** The `CardTokenForm` renders a `<h2>` heading "PAYMENT DETAILS" above the card fields. In the VCC Import grid context, this heading is redundant and wrong — the fields are already under the "Card details" column header.

**Where:** `@cloudbeds/payment-tokenization` renders the heading via `PaymentCardForm.tsx` — it shows `R.cardFields.meta?.label` as a `<Heading>` above `FieldsSectionBody`. The label comes from the Tokenex field map.

**Fix approach:** Either (a) add a `hideLabels` or `hideSectionHeadings` prop to `CardTokenForm`/`PaymentCardForm` in payment-tokenization, or (b) hide it via CSS `sx` in `VccImportRow.tsx`: `'& .FieldsSectionHeading': { display: 'none' }`. Option (b) is simpler and doesn't require another payment-tokenization publish.

### Issue 2: `+` button is in the wrong location

**What:** The `+` (Add card) button is in the "Actions" column of the row header, separated from the card fields. Per the PAYM-16330 spec, the `+` button should be **inline with the card fields** — to the right of the last card field (CVV). This creates a natural left-to-right flow: fill fields → click `+` → row saves → new row appears.

**Where:** `VccImportRow.tsx` — the `+` `IconButton` is in the Actions `<Flex>` column alongside the delete button. It should be moved into (or immediately after) the card details area, at the end of the horizontal flex row.

**Fix approach:** Move the `+` button from the Actions column into the `vcc-import-card-details` Box, positioned after the `CardTokenForm` (or as the last flex item inside the `FieldsSectionBody` area). May need an additional wrapper to place it inline with the form fields.

### Issue 3: Toast spam — massive pile of "Failed to import card" toasts

**What:** When clicking `+` fails (e.g., network error or validation failure), a huge stack of "Failed to import card" toasts appears — 9+ toasts piling up. This suggests either (a) multiple submit attempts fire (double-click not prevented), or (b) the `onError` callback from `CardTokenForm` fires multiple times per submit (once per invalid field), and each invocation triggers a toast.

**Where:** `VccImportRow.tsx` — `handleError` calls `notify({ description: lang('payments/vcc_import_error_import_failed'), status: 'error' })`. The `onError` prop is passed to `CardTokenForm`. Also check `handleTokenize` which catches errors and calls `notify`.

**Fix approach:** (a) Add a guard so only one toast is shown per submit attempt (e.g., a `hasShownError` ref that resets on next submit). (b) Investigate whether `onError` fires per-field or per-submit — if per-field, the handler should debounce or only toast on the first call. (c) Ensure the `+` button is properly disabled during save (`isSaving` / `row.status === 'saving'`).

### Issue 4: Clicking Card Number and tabbing away triggers "Failure" toasts

**What:** Simply clicking into the Card Number iframe and tabbing out (without pressing `+`) triggers toast errors. This suggests `validateOnBlur` is causing field-level validation errors that propagate to `onError`, which fires the toast.

**Where:** `VccImportRow.tsx` passes `validateOnBlur` and `onError={handleError}` to `CardTokenForm`. The `handleError` callback unconditionally shows an error toast. But `onError` should only be for submit-time errors, not validation-on-blur.

**Fix approach:** Remove `onError={handleError}` from `CardTokenForm` entirely. The error handling should only happen in `handleTokenize` (the `onSubmit` callback) via the try/catch. Blur-time validation errors should show inline (red borders, "Required field" text) but NOT trigger toasts. Alternatively, if `onError` must stay for other reasons, gate the toast behind a `isSubmitting` flag.

### Issue 5: Validation error causes field box to expand and stick out above row

**What:** When a card field has a validation error (e.g., "Required field"), the field's container expands vertically to accommodate the error message. Because the fields are in a flex row with `alignItems: flex-end`, the errored field sticks out above the row while the other fields stay aligned at the bottom. This looks broken.

**Where:** `PaymentCardForm.tsx` / `CSSResetPT.tsx` — the `FormControlContainer` div grows when the error message `<FormErrorMessage>` appears. The flex container (`FieldsSectionBody`) has `alignItems: flex-end` which pushes non-errored fields down while the errored field extends upward.

**Fix approach:** Change `alignItems` from `flex-end` to `flex-start` in the horizontal `sectionBodySx` (in `PaymentCardForm.tsx`). This way all fields align at the top, and error messages extend downward. Alternatively, set a fixed min-height on field containers so error text doesn't change the box height. This requires a new payment-tokenization publish (`3.6.0-vcc.3`).

### Issue 6: `+` button should not be clickable until all required fields are filled

**What:** Per FR-6 of PAYM-16330: "`+` button submits the row to the BE add-card endpoint; enabled only when all required fields are filled." Currently the `+` button is enabled as soon as a reservation is selected (`canSubmit = row.status === 'editing' && Boolean(row.reservation)`), regardless of whether the card fields are filled.

**Where:** `VccImportRow.tsx` line ~173: `const canSubmit = row.status === 'editing' && Boolean(row.reservation);`

**Fix approach:** The card fields live inside `CardTokenForm` (a separate Chakra/Tokenex component), so the parent `VccImportRow` can't easily read their values. Options: (a) Call `tokenization.validate()` on each field change and track a `formIsValid` state — but this is expensive and fires Tokenex iframe validation constantly. (b) Keep the current behavior where `+` is enabled after reservation selection, but rely on `validate()` at submit time to prevent submission if fields are empty — this is the current approach and arguably acceptable UX (click `+` → inline validation errors appear). (c) Listen for `onChange` events from `CardTokenForm` to track whether required fields have values. Option (b) is acceptable if combined with fixing Issues 3/4 (no toast spam on validation failure).

### Issue 7: Layout should be much more compact — card fields inline with reservation

**What:** Currently the card fields render in a separate `Box` below the row (under a border separator), taking up a full second row of vertical space. The entire layout should be more compact: the card fields should be **inline to the right of the reservation info**, on the same row. The current two-row layout (reservation row + card details row) wastes vertical space and doesn't feel like a fast bulk-entry workflow.

**Where:** `VccImportRow.tsx` — the `CardTokenForm` is rendered in a separate `<Box>` with `borderTopWidth={1}` below the main `<Flex alignItems="stretch">` row. The main row has columns: Reservation (28%) | Card details (auto) | Force VCC (90px) | Actions (96px). The "Card details" column currently just shows "Enter card below" placeholder text while the actual card form is in a block below.

**Fix approach:** Eliminate the separate card details block. Instead, render the `CardTokenForm` directly inside the "Card details" column (the `flex="1"` Flex). This puts reservation info on the left, card fields in the middle, force VCC toggle and `+` button on the right — all on one row. The column width proportions may need adjustment (reservation column could be narrower, e.g. 20%). The `VCC_GRID_COLUMN_WIDTHS` constant and the header band in `VccImportGrid.tsx` must stay in sync.

### Issue 8: Responsive fallback — card fields should wrap to second row if they don't fit

**What:** If the viewport is too narrow for all fields on one row (reservation + 4 card fields + toggle + button), the card fields should gracefully wrap to a second row rather than overflowing or squishing. This is a natural follow-on from Issue 7.

**Fix approach:** Use `flexWrap: wrap` on the row container. The reservation column stays fixed-width, and the card fields group wraps below if there isn't enough horizontal space. The `horizontal` prop on `CardTokenForm` already sets `flexWrap: wrap` on the `FieldsSectionBody`, so the individual card fields will also wrap among themselves on very narrow viewports.

---

## Current package versions

| Package | Version | Notes |
|---------|---------|-------|
| `@cloudbeds/payment-tokenization` | `3.6.0-vcc.3` | Published with `horizontal` prop + child flex overrides + `alignItems: flex-start` fix |
| `@cloudbeds/payment-tokenization` in `mfd-common/package.json` | `3.6.0-vcc.3` | Installed |
| `@cloudbeds/payment-tokenization` in `mfd-payments/package.json` | `3.6.0-vcc.3` | Installed |
| `@cloudbeds/payment-tokenization` source (`payment-sdk-workspaces`) | `3.6.0-vcc.3` | On branch `feat/PAYM-16147-card-token-form-horizontal-layout` |

---

## LaunchDarkly flag environment notes

The local Docker dev environment uses the **stage-ga** LD client ID (`63619e1610a3d90b9775aecb`), NOT dev-ga. This is because `mfd-common-permissions/src/setup/assets/envConfig.ts` maps `DEPLOYMENT_ENV=dev` (from `.env.defaults`) to the `DeploymentEnv.DevGA` key, BUT the actual LD requests go to the stage-ga SDK key. The flag must be enabled in **stage-ga** for local testing, not dev-ga.

Known gotcha: direct navigation to `#/vcc-import` on fresh page load redirects to dashboard because the LD flag hasn't resolved yet when the React Router first renders. Workaround: navigate to `#/reservations` first (wait for full load), then hash-navigate to `#/vcc-import`.

---

## Remaining work

1. ~~**Dispatch missing translation keys**~~ — Done. All 23 keys dispatched.
2. ~~**Follow-up after payment-sdk-workspaces#433 merges**~~ — Done. `@cloudbeds/payment-tokenization@3.6.0-vcc.2` published with `horizontal` prop + child flex overrides.
3. ~~**Install the new @cloudbeds/payment-tokenization version**~~ — Done. `3.6.0-vcc.2` installed in mfd-common and mfd-payments.
4. ~~**Remove `first_six` from FE payload**~~ — Done. PAYM-16384 extracts BIN server-side.
5. ~~**Horizontal layout**~~ — Done. All 4 card fields on one row. Confirmed via browser screenshot.
6. ~~**Fix Issue 1**~~ — Done. Hidden "PAYMENT DETAILS" heading via `sx` override: `'& .FieldsSectionHeading': { display: 'none' }` and `'& .FieldsSection': { mb: 0 }`.
7. ~~**Fix Issue 2**~~ — Done. Moved `+` button inline into the card details flex area, immediately after `CardTokenForm`.
8. ~~**Fix Issue 3**~~ — Done (combined with Issue 4). Toast spam eliminated by making `handleError` a no-op.
9. ~~**Fix Issue 4**~~ — Done. `handleError` is now a no-op. `onError` fires on every blur-time validation failure (per-field), which caused toast spam. Submission errors are handled in `handleTokenize`'s catch block only.
10. ~~**Fix Issue 5**~~ — Done. Changed `alignItems` from `flex-end` to `flex-start` in `PaymentCardForm.tsx` horizontal `sectionBodySx`. Published `@cloudbeds/payment-tokenization@3.6.0-vcc.3`.
11. **Fix Issue 6** — Evaluate `+` button enable logic. Current approach (enabled after reservation select, validate on click) may be acceptable now that toast spam is fixed. (mfd-payments)
12. ~~**Fix Issue 7**~~ — Done. Card fields render inline with reservation on the same row via the card details flex column. Eliminated the separate `<Box>` block below the row. `VCC_GRID_COLUMN_WIDTHS.actions` reduced to `48px` (only delete button remains there). The outer container uses `flexWrap: wrap` for responsive behavior.
13. ~~**Fix Issue 8**~~ — Done. Row uses `flexWrap: wrap` and card fields use `horizontal` mode which also wraps. CVV wraps to second row on narrower viewports.
14. **Push rebased branches** — All 5 FE branches rebased but not yet pushed to remote.
15. **R8 — Post-merge rollout** — verify on dev-ga, then stage-ga; enable flag for target property; run test plan; disable flag when done
16. **Evaluate Cindy's Apr 6 scope expansion** — Channel Collect vs Hotel Collect branching may require significant rework if confirmed as required for v1

---

**Last updated:** 2026-04-30. 5 PRs open (mfd#7649 closed). `@cloudbeds/payment-tokenization@3.6.0-vcc.3` published. Issues 1–5, 7, 8 fixed. Issue 6 deferred. FE branches rebased but not pushed.
