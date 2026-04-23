# PAYM-16147 — VCC Manual Import (Bulk Card Ingestion)

**Jira epic:** https://cloudbeds.atlassian.net/browse/PAYM-16147 (In Progress)
**FE story:** https://cloudbeds.atlassian.net/browse/PAYM-16330 (In Progress) — row-based UI spec
**Status:** ✅ **REBUILT** per PAYM-16330 (row-based grid, `/hotel/save_credit_card` + `force_vcc`, Tokenex-only, fresh creds per row). All 4 feature branches pushed. Next: user-confirm translation keys → Crowdin dispatch, update mfd#7628 body, open 3 new PRs, E2E on property 177070, rollout. See the [todo doc](./paym-16147-todo.md) for phase-level detail.
**Branch (all repos):** `feat/PAYM-16147-vcc-manual-import` (will be retained; new work goes on top)

**Open PRs:**
- Backend (new, supersedes the closed #7628): https://github.com/cloudbeds/mfd/pull/7649 — base: `main`
- Flag registration: https://github.com/cloudbeds/mfd-common-permissions/pull/708 — base: `dev`
- mfd-common (queryHash + PCS cleanup): https://github.com/cloudbeds/mfd-common/pull/2889 — base: `dev`
- mfd-heads-and-beds (icon): https://github.com/cloudbeds/mfd-heads-and-beds/pull/768 — base: `dev`
- mfd-payments (row grid): https://github.com/cloudbeds/mfd-payments/pull/563 — base: `dev`
- payment-sdk-workspaces (horizontal prop): https://github.com/cloudbeds/payment-sdk-workspaces/pull/433 — base: `main`

---

## ⚠️ Scope change (2026-04-23, from PAYM-16330)

| Area | Old (built) | New (required) |
|---|---|---|
| FE layout | Step wizard: Search → Card Entry → ImportedCardsList | **Row-based grid**: one reservation + card per row; read-only after save; new empty row appears after each successful add |
| BE endpoint | `POST /connect/CreditCard/importVcc` (new) | `POST /save_credit_card` (existing endpoint, add `force_vcc` field + VCC validation) |
| Tokenization | `CardTokenForm` (can dispatch to Tokenex OR Stripe via gateway config) | **Tokenex only**, always — MUST NOT use Stripe JS even for Stripe properties |
| Tokenex creds | Fetched once via `useQueryPropertyPaymentConfiguration` | **Fetched fresh per row** via `payments-configuration/v1.0/property?propertyId=<id>`; no reuse across rows |
| User VCC flag | Implicit (backend validates & sets `is_vcc`) | Explicit **`force_vcc` toggle** per row, default ON; BE returns authoritative `is_vcc` which is displayed with a ⚠ icon if it differs from user-declared value |
| Row controls | N/A | Active/inactive toggle → confirmation modal → `/save_credit_card` with `is_active=0` (see AC-4 payload shape in PAYM-16330) |
| Read-only row display | N/A | BIN+last4 masked as `424242*4242` (mask non-digits with 1 `*`); CVV as `***`; cardholder name, expiration, BE-confirmed `force_vcc`, cardId |
| Empty-state reset | N/A | Deleting the only remaining row resets to initial empty state (only reservation search active) |
| Reservation search | `useReservationSearch` via `/connect/CustomerReservation` | Same endpoint is acceptable (`hotels.cloudbeds.com/hotel/get_customer_reservation`) per ticket answer; keep `useReservationSearch` |
| Icon placement | Top-right action bar, first in HStack | Alongside existing 4 icons at bottom right of the reservations page; prefer a card-with-arrow icon |
| CSV / file upload | N/A | Explicitly disallowed (PCI). No need to block ctrl+c/v. |
| `is_default` toggle | N/A | Struck through in ticket — do NOT add |

---

## Handoff context (for a new Claude session)

This document is a self-contained handoff. If you are a fresh Claude process picking up this ticket:

1. Read this entire file top to bottom before touching any code. Pay special attention to the **"Scope change" section above** — the implementation must be rebuilt as a row-based grid.
2. Read PAYM-16330 fully for FR/AC details (row payload shape, `force_vcc`, per-row cred fetch).
3. Check out the 4 branches listed under "Repos touched & branches" below.
4. Run the local dev environment (MFD Docker frontend) — all relevant MFEs are served from `*.cloudbeds-local.com`.
5. Flag `feature.payment-processing.vcc-manual-import` is created in LD and enabled for property **177070** (stage). Enum key: `PaymentVccManualImport`. Registered in mfd-common-permissions via PR #708 (not yet merged).
6. Jump to "Revised task list" below and start Phase R1.

---

## What this feature does

A dedicated page where an onboarding property can manually enter Virtual Credit Cards (VCCs) against existing reservations. Entry point: an icon on the Reservations page → opens `/vcc-import` → a **row-based grid** where each row is a reservation+card pair:

1. Per-row: search reservation → select → fresh Tokenex creds are fetched → Tokenex iframes for PAN + CVV render alongside cardholder name / expiration / `force_vcc` toggle.
2. Press `+` → card is tokenized via Tokenex → tokens POSTed to `/save_credit_card` (with `force_vcc` user-declared) → BE runs VCC validation (BIN list, OTA cross-ref, cardholder-name regex) and returns authoritative `is_vcc`.
3. On success, the row becomes read-only (BIN+last4 masked, CVV `***`, cardholder name, expiration, BE-confirmed `force_vcc`, cardId). An empty row appears below with the reservation search focused.
4. An active toggle on a saved row → confirm modal → `/save_credit_card` with `is_active=0` to inactivate the card.
5. Deleting the only remaining row resets to the empty initial state.

Temporary per-property flag; turned off post-onboarding. Tokenex-only (never Stripe), even for Stripe properties. Full spec: PAYM-16330.

---

## Feature flag

| Field | Value |
|---|---|
| LaunchDarkly key | `feature.payment-processing.vcc-manual-import` |
| Enum key (frontend) | `PaymentVccManualImport` (in `PaymentFlags.Property`) |
| PHP const | `PaymentProcessingFlags::VCC_MANUAL_IMPORT` |
| Default | OFF in all envs; ON serves `true` |
| LD URL | https://app.launchdarkly.com/default/stage-ga/features/feature.payment-processing.vcc-manual-import/targeting |
| Linked to Jira | Yes (flag link to PAYM-16147) |
| Registered in mfd-common-permissions | PR #708 (not yet merged) — **mfd-common-permissions must be on that branch locally for `isEnabled('PaymentVccManualImport')` to resolve** |

---

## Repos touched & branches

| Repo | Branch | What this repo contributes |
|---|---|---|
| `mfd` | `feat/PAYM-16147-vcc-manual-import` | PHP backend: `VccValidationService`, `CreditCardRepository`, `CreditCard.php` controller with `importVcc` endpoint, `VccManualImport` PropertyFeature class, flag const |
| `mfd-common` | `feat/PAYM-16147-vcc-manual-import` | React route `/vcc-import` → FederatedWrapper(RemoteId.Payments, `./VCCImport`); `PcsConfiguration` model + `useQueryPcsConfiguration` hook; `useReservationSearch` added to `mfdCommon/Contracts` wmf-share |
| `mfd-heads-and-beds` | `feat/PAYM-16147-vcc-manual-import` | VCC import icon on ReservationsPage (top-right action bar, first in HStack before Import Reservations icon) |
| `mfd-payments` | `feat/PAYM-16147-vcc-manual-import` | `src/features/vcc-import/` — `VccImportForm`, `ReservationSearchStep`, `CardEntryStep`, `ImportedCardsList`, `useImportSession`, `useVccImport`, `useVccCardFormConfig`. Page: `src/pages/VCCImport`. Federation expose `./VCCImport` in `webpack.config.ts` |
| `mfd-common-permissions` | `feat/PAYM-16147-add-ff-vcc-manual-import` (PR #708) | Registers enum key `PaymentVccManualImport` → `feature.payment-processing.vcc-manual-import` in `PaymentFlags.Property` |

---

## Commits on each branch (since dev/main)

### mfd
- `c238b1f4712` feat(payments): PAYM-16147 add VCC import endpoint with validation
- `bdf546e1216` refactor(PAYM-16147): rename flag key to feature.payment-processing.vcc-manual-import

### mfd-common
- `32cb4cb58` feat(PAYM-16147): add VCC import route
- `d6a8e272a` feat(PAYM-16147): add PCS configuration models and hook
- `3686b1dc0` refactor(PAYM-16147): rename flag key to feature.payment-processing.vcc-manual-import
- `f7c3254c7` fix(PAYM-16147): use enum key PaymentVccManualImport for isEnabled
- `74052cf86` feat(PAYM-16147): re-export useReservationSearch from mfdCommon/Contracts

### mfd-heads-and-beds
- `af85e77a` feat(PAYM-16147): add VCC import icon to reservations page
- `00963958` refactor(PAYM-16147): rename flag key to feature.payment-processing.vcc-manual-import
- `64d5be7f` fix(PAYM-16147): use enum key PaymentVccManualImport for isEnabled

### mfd-payments
- `2c9b0806` feat(PAYM-16147): add VCC manual import page
- `d2d7f4aa` fix(PAYM-16147): add required mutationKey to useVccImport
- `8839f4c9` fix(PAYM-16147): use real gateway config and lazy-loaded CardTokenForm

### mfd-common-permissions (PR #708, targets `dev`)
- `5797d0e` feat: add FF feature.payment-processing.vcc-manual-import

**Nothing has been merged yet. PRs opened so far: mfd#7628 (backend) and mfd-common-permissions#708 (flag registry). The 3 remaining frontend PRs (mfd-common, mfd-heads-and-beds, mfd-payments) are not yet opened — see Phase D.**

---

## What's working (confirmed in browser on property 177070, local dev)

1. ✅ LD flag evaluates `true` for property 177070; `isEnabled('PaymentVccManualImport')` returns `true` in both mfd-heads-and-beds and mfd-common.
2. ✅ VCC import icon renders on the reservations page (top-right action bar).
3. ✅ Click → navigates to `#/vcc-import`.
4. ✅ mfd-common registers the `/vcc-import` route conditionally on the flag.
5. ✅ mfd-payments remote exposes `./VCCImport` and loads without Module Federation errors.
6. ✅ `VccImportForm` mounts (after fixing missing `mutationKey` in `useVccImport`).
7. ✅ `ReservationSearchStep` renders (after re-exporting `useReservationSearch` from `mfdCommon/Contracts`).
8. ✅ Typing in the search box fires `/connect/CustomerReservation` via `useQueryPost` and returns results; reservation rows render and are clickable.
9. ✅ Selecting a reservation advances the form to `step='card-entry'`. The reservation summary (ID, guest name, dates, status) renders correctly.
10. ✅ **(Fixed in Phase A)** Card entry step renders: 3 TokenEx iframes (card number, CVV, expiry) + regular inputs for Cardholder Name and Expire. No error boundary.
11. ✅ **(Option C confidence check)** Clicking "Add card" triggers the `useVccImport` mutation — POST fires to `/connect/CreditCard/importVcc` with the correct payload shape (reservation_id, property_id, token_data, cvv_token, token_vault, cardholder_name, exp_month, exp_year, first_six, last_four). Frontend wiring is confirmed correct.

## What's broken / out-of-date vs. new spec

### 🔴 Implementation does not match PAYM-16330 (row-based grid, /save_credit_card, force_vcc)

This is the primary blocker. See the "Scope change" table at the top. Concretely:

- Step wizard UI (`ReservationSearchStep` → `CardEntryStep` → `ImportedCardsList`) must be replaced with a single row-based grid component. Much of the existing work in `src/features/vcc-import/` can be salvaged as sub-components (hooks for search, hooks for Tokenex cred fetch, display helpers for masked PAN), but the top-level page/layout is rewritten.
- Backend controller action `CreditCard::importVcc` and the new route are no longer needed. Extend `/save_credit_card` instead to accept `force_vcc` and run the VCC validation (BIN list, OTA cross-ref, cardholder-name regex) that was drafted in `VccValidationService`. **Keep `VccValidationService` — just call it from the existing save path.**
- `useVccCardFormConfig` currently returns either Tokenex or Stripe config and uses the shared `CardTokenForm`. Rework to hit `payments-configuration/v1.0/property?propertyId=<id>` directly per row, only ever use Tokenex tokens, and bypass any Stripe branch.
- `useImportSession` session-scoped list becomes the row state model (rows with `pending | saving | saved | inactive` status and read-only transitions after save).

### 🟡 Other known issues (carry-over)

- 🟡 **Translations:** English keys drafted below are still valid for the wizard UI, but will need to be revised for the grid layout (column headers, row action labels, confirmation modal copy, inactivate confirm copy). Hold the Crowdin workflow run until the new UI stabilizes to avoid churning Crowdin.
- 🟡 **mfd-common-permissions PR #708 not merged.** Locally, mfd-common-permissions is on `feat/PAYM-16147-add-ff-vcc-manual-import` so the enum key resolves. Still valid — merge when ready.
- 🟡 **mfd PR #7628 (backend `importVcc`) is likely to be superseded.** Decision: either (a) close it and open a new PR that extends `/save_credit_card`, or (b) repurpose the branch — keep `VccValidationService` and `VccManualImport` PropertyFeature + flag const, drop the controller action and route. Prefer (b) if it cleanly unravels; otherwise (a).
- 🟡 **Historical symptom:** POST to `/connect/CreditCard/importVcc` returned 404 on stage (because the endpoint was never deployed). Irrelevant post-rewrite since we won't call that endpoint.

---

## Revised task list (post PAYM-16330 scope change)

### Phase R1 — Decide on backend PR strategy

Review mfd#7628 against the new spec. Decide:

- **Keep branch, rewrite PR:** Delete the new `importVcc` controller action and route. Keep `VccValidationService`, `CreditCardRepository` additions that fit the existing save flow, `VccManualImport` PropertyFeature class, flag const. Extend `CreditCard::save_credit_card` (or the corresponding service) to accept `force_vcc` in the payload and invoke `VccValidationService` to set the stored `is_vcc`. Return BE-authoritative `is_vcc` in the response so the FE can display the warning icon when user-declared `force_vcc` is overridden.
- **OR close #7628 and open a fresh BE PR** if unwinding is messy.

Write PHPUnit coverage for `VccValidationService` (BIN match, OTA cross-ref match, cardholder regex match, all-false fallback). Ensure the save endpoint returns the final `is_vcc` plus `card_id`, masked PAN (or token), CVV placeholder, cardholder name, expiration, `force_vcc` as stored.

### Phase R2 — Rebuild FE as row-based grid (mfd-payments)

Replace `src/features/vcc-import/` wizard with a grid. Rough component shape:

- `VccImportPage` (in `src/pages/VCCImport`) — owns the rows state `Row[]` with statuses `empty | editing | saving | saved | inactive`, plus a "deleting the only remaining row resets to empty" rule.
- `VccImportRow` — single row component, one of: empty (just search active) / editing / saved-readonly / inactive.
- `ReservationSearchField` — per-row reservation picker using `useReservationSearch` (keep from current impl). On select, fire Tokenex cred fetch + move cursor to PAN.
- `useRowTokenexConfig(propertyId, rowId)` — per-row fetch of `payments-configuration/v1.0/property?propertyId=<id>`; returns fresh keys (no caching across rows; `rowId` in queryKey).
- `TokenexPanInput` / `TokenexCvvInput` — render Tokenex iframes directly using the fetched creds. **Do NOT reuse `CardTokenForm`** since it can dispatch to Stripe. Call Tokenex's SDK directly (or a thin Tokenex-only wrapper). Match the CVV-optional logic from the Payment Drawer.
- `ForceVccToggle` — default ON; user-settable pre-save; read-only post-save (displays BE-confirmed value + ⚠ if mismatched).
- `ActiveToggle` — only on saved rows; opens confirm modal; on confirm, POST to `/save_credit_card` with `is_active=0` (payload shape in PAYM-16330 AC-4).
- `useSaveCreditCard` — mutation hook (replaces `useVccImport`). POST to `/save_credit_card` with the fields the BE needs + `force_vcc`. On success, mark row as saved with BE response values.
- `maskPanToken(token)` — helper, replaces non-digit chars with a single `*` (e.g. `424242ABACAS4242` → `424242*4242`).
- `+` button on each editing row — disabled until reservation + cardholder + PAN + expiration are filled; CVV only required if the property's config marks CVV as required (match Payment Drawer rule).

**Salvage from current impl:** `useReservationSearch` wiring, `useImportSession` can become the row-state hook (renamed), translations draft (see Phase R5), webpack expose `./VCCImport`, page route registration in mfd-common.

**Delete / heavily revise:** `VccImportForm`, `ReservationSearchStep`, `CardEntryStep`, `ImportedCardsList`, `useVccCardFormConfig` (replaced by row-scoped version), `useVccImport` (replaced by `useSaveCreditCard`).

### Phase R3 — Reservation icon adjustment (mfd-heads-and-beds)

Current icon placement is "top-right action bar, first in HStack". New spec: **along the bottom right of the Reservations page, alongside the existing 4 icons**. Use a card icon (with arrow if possible). Small change — relocate/replace the icon, keep the flag gate.

### Phase R4 — mfd-common route registration

Route `/vcc-import` and its conditional flag registration stay. Verify the FederatedWrapper still targets the new grid page exposed as `./VCCImport`.

### Phase R5 — Translations (revisited)

The 20 drafted keys below were for the wizard UI. After Phase R2 lands, re-draft the key list to match the grid (column headers like "Reservation", "Cardholder", "PAN", "Expiration", "CVV", "Force VCC", "Status", "Active"; row actions; confirm-inactivate modal copy; the ⚠ override message copy). Run the Crowdin sync workflow once the grid UI is stable to avoid churn. Ask the user to confirm the final key/value pairs before dispatching.

### Phase R6 — End-to-end manual test on property 177070

After BE is live (locally via `bin/mfd start`, or on dev-ga after merge). Cover, at minimum:
- Flag off → icon hidden, `/vcc-import` falls through.
- Flag on → icon visible → navigate to page → single empty row with reservation search focused.
- Search → select → PAN/CVV iframes mount; fresh cred fetch visible in network tab for **this row only**.
- `+` with missing required fields → disabled.
- `+` with valid data → POST `/save_credit_card`, row freezes read-only (BIN+last4 masked, CVV `***`, cardId, BE-confirmed `force_vcc`), new empty row appears below with search focused.
- `force_vcc` ON + card that fails BE validation → row saved with `is_vcc=false` returned; ⚠ icon + message shown.
- Active toggle on saved row → confirm modal → POST `/save_credit_card` with `is_active=0` → row marks inactive.
- Delete the only row → resets to empty state.
- Multiple rows in sequence → each fetches its own Tokenex creds; no cross-row reuse.

### Phase R7 — Open PRs & merge sequence

Targets (confirm against `.claude/base-branches.txt`):

1. mfd BE PR (either revised #7628 or fresh) → `main` (mfd has no `dev`).
2. mfd-common-permissions #708 → `dev`.
3. mfd-common FE PR → `dev`.
4. mfd-heads-and-beds FE PR → `dev`.
5. mfd-payments FE PR → `dev`. **Run `npm run lint` before opening — previous session only ran `lint:ts` due to npm registry unreachable.**

Each PR cross-links PAYM-16147 and PAYM-16330.

### Phase R8 — Post-merge verification + rollout

- Verify on dev-ga, then stage-ga.
- Enable flag on target onboarding property; run Phase R6 there.
- Once manual imports are done for the property, flip flag off (temporary tool by design).

---

## Archived: original phased plan (wizard flow) — superseded by PAYM-16330

Below is the original plan. Retained for historical context and to identify code that can be salvaged.

### Phase A — Fix `CardEntryStep` to use real gateway config — ✅ DONE (salvage partially; Stripe branch must go)

Committed as `8839f4c9` on mfd-payments `feat/PAYM-16147-vcc-manual-import`. What landed:

1. ✅ `useVccCardFormConfig.ts` rewritten to call `useQueryPropertyPaymentConfiguration()` + `transformPropertyGatewayApiResponseForCardForm()`; returns `null` until apiToken AND a valid `gateway` (`'tokenex' in gateway || 'stripe' in gateway`) resolve; adds `cardBrands` from `useHotelDataQuery().payment`.
2. ✅ `CardEntryStep.tsx` rewritten to use lazy-loaded `CardTokenForm` via `CardTokenizationComponentLoader.load()`; rendered inside `<Suspense>`; submit triggers `tokenization.validate()` + `tokenization.submit()` (module-level, not ref-based); uses `onSubmit` / `onError` (not the `-Handler` suffixed props). Props on `CardTokenForm` are typed via a local `CardTokenFormProps` type (federated types for this module return `any`, so an explicit cast is needed).
3. ✅ `useVccImport.ts` — fixed `useMutation` generics ordering so `mutateAsync` accepts `ApiImportVccPayload` and resolves to `ImportVccResponse`.
4. ✅ `npm run lint:ts` passes. `npm run lint` (ESLint) not run — local npm registry unavailable during this session. **A fresh Claude should run `npm run lint` before opening the mfd-payments PR** in Phase D.
5. ✅ Card entry step confirmed rendering end-to-end in the browser on property 177070.

### Phase A.1 (new) — Backend enablement so card submit can succeed

Frontend sends POST to `/connect/CreditCard/importVcc`. Stage currently 404s on that path. Pick one:

- **A.1.a — Merge backend first (recommended).** Get mfd#7628 reviewed and merged to `main`. Wait for dev-ga deploy. All browser testing thereafter can go against dev-ga (`hotels.cloudbeds-dev.com`) or stage once the merge propagates. This is the fastest path to unblocking full-flow testing.
- **A.1.b — Run mfd backend locally.** `cd repos/mfd && git checkout feat/PAYM-16147-vcc-manual-import && bin/mfd start`. Add the flag key to `.local-feature-flags.json` (see `mfd/CLAUDE.md` → "Feature Flags" section). Point the frontend at `https://hotels.cloudbeds-local.com/connect/<propertyId>#/vcc-import` instead of stage. Requires local Traefik routing.
- **A.1.c — Mock the response (confidence-only, already attempted).** Patch `XMLHttpRequest.prototype.open` + `prototype.send` to return a fake 200 for the importVcc URL. Mixed results this session — Axios's adapter may hold a reference that bypasses the patch depending on timing. Not a substitute for A.1.a/A.1.b.

### Phase B — End-to-end manual test (after Phase A.1 is resolved)

Test on property 177070. Prerequisites: flag on in LD stage-ga; mfd-common-permissions on PR #708 branch locally; Chrome DevTools console + network tabs open.

| # | Step | Expected |
|---|---|---|
| 1 | Navigate to `#/reservations` | Page loads; VCC import icon visible in top-right action bar |
| 2 | Hover VCC icon | Tooltip reads "Import VCC" (or raw key if translations not yet live) |
| 3 | Click icon | URL → `#/vcc-import`; page mounts without error boundary |
| 4 | Clear search → submit | Validation / empty-state shown, no advance |
| 5 | Search with a bogus reservation ID | "No reservations found" state |
| 6 | Search with a real reservation on 177070 | Result row appears with ID, name, status, dates |
| 7 | Click a result row | Advances to card entry; reservation summary header shows identifier, name, dates, status badge, "Change reservation" link |
| 8 | TokenEx iframe renders | Card number, expiry, CVV, cardholder name inputs visible inside iframe |
| 9 | Submit with empty form | Validation errors inline; no network call to `/connect/CreditCard/importVcc` |
| 10 | Submit with invalid Luhn (e.g. `4111 1111 1111 1112`) | Validation error, no submit |
| 11 | Submit with valid TokenEx test card (`4111 1111 1111 1111`, future expiry, any CVV, any name) | POST to `/connect/CreditCard/importVcc` returns 200; new row in `ImportedCardsList`; form resets to search step |
| 12 | Import same card on same reservation again | Note behavior (dedupe vs. error vs. accepted — spec-dependent) |
| 13 | Import different card for same reservation | Success; list shows 2 entries |
| 14 | Refresh page at `#/vcc-import` | `ImportedCardsList` resets (session-scoped per `useImportSession`). Expected for this temporary tool. |
| 15 | Toggle flag off in LD, reload | VCC icon disappears; direct `#/vcc-import` falls through to LegacyMfdCoreRoutes → redirects to dashboard |
| 16 | Toggle flag back on, log in as user without CC write permissions | Icon hidden, direct POST to endpoint returns 403 (confirms backend permission gate) |
| 17 | Backend unit test: `VccValidationService` | Run `bin/mfd test tests/.../VccValidationServiceTest.php` (path TBD — create test if missing) |

### Phase C — Translations

20 missing `payments/vcc_import_*` keys. Drafted English values below. Ask user to confirm before triggering, since workflow writes to shared Crowdin / mfd-translations.

```json
{
  "payments/vcc_import": "Import VCC",
  "payments/vcc_import_page_title": "Import VCCs",
  "payments/vcc_import_search_step_heading": "Search for a reservation",
  "payments/vcc_import_search_placeholder": "Search by reservation ID or guest name",
  "payments/vcc_import_no_reservations_found": "No reservations found",
  "payments/vcc_import_col_reservation_id": "Reservation ID",
  "payments/vcc_import_col_guest_name": "Guest name",
  "payments/vcc_import_col_status": "Status",
  "payments/vcc_import_col_dates": "Dates",
  "payments/vcc_import_card_entry_step_heading": "Enter card details",
  "payments/vcc_import_reservation_label": "Reservation",
  "payments/vcc_import_change_reservation": "Change reservation",
  "payments/vcc_import_add_card_button": "Add card",
  "payments/vcc_import_session_cards_heading": "Imported cards",
  "payments/vcc_import_col_card": "Card",
  "payments/vcc_import_col_vcc_status": "VCC status",
  "payments/vcc_import_col_time": "Time",
  "payments/vcc_import_badge_vcc": "VCC",
  "payments/vcc_import_badge_not_vcc": "Not VCC",
  "payments/vcc_import_error_import_failed": "Failed to import card"
}
```

Command after confirmation:
```bash
gh workflow run sync-translations.yaml --repo cloudbeds/mfd-lang --ref main \
  -f target=frontend \
  -f commit_message="feat(translations): PAYM-16147 add VCC manual import keys" \
  -f create_pr=false \
  -f english_strings_json='<json above as single line>'
```

### Phase D — Open 4 feature PRs

Status:

- ✅ `cloudbeds/mfd` → **PR #7628 opened** against `main` (mfd has no `dev` branch — dev-ga deploys from `main`). https://github.com/cloudbeds/mfd/pull/7628
- ⏳ `cloudbeds/mfd-common` → **not opened.** Base: `dev`. Summarize: route registration, PCS configuration model + hook, `useReservationSearch` re-export (wmf-share), enum-key fix for `isEnabled`.
- ⏳ `cloudbeds/mfd-heads-and-beds` → **not opened.** Base: `dev`. Summarize: VCC import icon + tooltip on ReservationsPage action bar; enum-key fix for `isEnabled`.
- ⏳ `cloudbeds/mfd-payments` → **not opened.** Base: `dev`. Summarize: full `src/features/vcc-import/` (ReservationSearchStep, CardEntryStep with lazy-loaded CardTokenForm, ImportedCardsList, useImportSession, useVccImport with proper `mutationKey`, useVccCardFormConfig using real gateway config); `src/pages/VCCImport`; webpack expose `./VCCImport`. **Run `npm run lint` before opening — not done this session.**

Each PR links PAYM-16147; notes gating by `feature.payment-processing.vcc-manual-import`; cross-links mfd#7628 and mfd-common-permissions#708.

**Always confirm base branch via `.claude/base-branches.txt` before opening** — mfd is `main`, others are `dev`.

### Phase E — Merge dependencies (after reviews)

Order matters because the backend endpoint must exist before the frontend can complete a submit:

1. **mfd#7628** (backend, targets `main`) — gets `importVcc` endpoint live on dev-ga first.
2. **mfd-common-permissions#708** (targets `dev`) — registers the enum key.
3. **mfd-common feature PR** (targets `dev`) — registers the `/vcc-import` route + adds `useReservationSearch` re-export.
4. **mfd-heads-and-beds feature PR** (targets `dev`) — adds the icon on ReservationsPage.
5. **mfd-payments feature PR** (targets `dev`) — exposes `./VCCImport` federated page with full VCC feature.

**Between step 1 and step 2–5**, a fresh Claude (or the user) should do Phase B manually on dev-ga to confirm the backend endpoint works end-to-end before shipping the frontend.

### Phase F — Post-merge verification on dev-ga and stage

1. After all 5 merges, confirm deployments (dev-ga first, then stage-ga on the normal release cycle).
2. Enable the flag for a target onboarding property in each env (dev-ga, stage-ga).
3. Repeat Phase B against that environment.
4. Flip the flag off on the property once the manual imports are done; this feature is intentionally temporary.

### Phase G — Translations cleanup

Once Phase C translations are live on the `dev` CDN branch and merged:
1. The `payments/vcc_import_*` keys should render as English text rather than raw keys.
2. Update Phase B test #2 ("tooltip reads 'Import VCC'") to an assertion rather than a note.
3. Keep temporary flag comment in the PHP code (`// TODO: remove once feature rolls out to all onboarding properties`) per mfd repo convention.

---

## Environment setup reference

### Local dev
```bash
cd /Users/andrew.faulkner/projects/cloudbeds
./cb status          # confirm all 4 repos on feat/PAYM-16147-vcc-manual-import
# mfd-common-permissions should be on feat/PAYM-16147-add-ff-vcc-manual-import
docker ps | grep mfd # all MFE containers running
# Launch: /launch-frontend (skill) if anything's down
```

### Open property
```
https://hotels.cloudbeds-stage.com/connect/177070#/reservations
```
Or: `bash .claude/skills/open-property/open-property.sh 177070 stage`

### Restart a single MFE after code changes
```bash
docker restart mfd-common          # or mfd-payments, mfd-heads-and-beds, mfd-common-permissions
# wait until remoteEntry.js is served again before reloading browser
until curl -sf -ok https://mfd-common.cloudbeds-local.com/remoteEntry.js; do sleep 2; done
```

### Inspect bundle content (sanity check that change is live)
```bash
curl -s -k https://mfd-common.cloudbeds-local.com/remoteEntry.js | tr ',' '\n' | grep src_shell_mount
# Then fetch that chunk and grep for the identifier you care about
```

### LD flag management
https://app.launchdarkly.com/default/stage-ga/features/feature.payment-processing.vcc-manual-import/targeting

---

## Known gotchas / lessons from this session

1. **Bundle cache can stick.** Webpack dev servers sometimes don't pick up `tsx` changes via HMR in federated setups. When in doubt, `docker restart <mfe>` and wait for `remoteEntry.js` to 200 before reloading.
2. **Flag timing on initial load.** If you navigate directly to `#/vcc-import` on a fresh reload, the flag may not have resolved yet and `AppRoutes` falls through to `LegacyMfdCoreRoutes` → redirects unknown routes to `/dashboard`. Visit `/reservations` first to warm the flag, THEN click the icon.
3. **`isEnabled(...)` takes the ENUM key, not the LD key string.** Pass `'PaymentVccManualImport'`, not `'feature.payment-processing.vcc-manual-import'`. Backend (PHP) uses the raw LD key; frontend uses the enum.
4. **`useMutation` from `mfdCommon/Libs` requires `mutationKey`.** Omitting it throws `Missing mutation key` at render.
5. **Not every `use*` hook is exposed in `mfdCommon/Contracts`.** `useReservationSearch` wasn't — had to add it to `src/contracts/wmf-share/serverState.ts`. Check before importing new hooks from `mfdCommon/Contracts`.
6. **The `PaymentCardForm` npm component expects a full `PropertyGatewayConfig`.** Mock configs crash at initialization with `.Input` errors. Use the folio pattern (see Phase A).
7. **`CardTokenForm` submit is module-level, not via ref.** `import { submit, validate } from '@cloudbeds/payment-tokenization'` exports mutable `let` functions the library reassigns internally. Trigger them via `CardTokenizationComponentLoader.load().then(m => m.submit())`. Ref-based submit (`ref.current.submit()`) does not work for `CardTokenForm`, even though the sibling `PaymentCardForm` uses a ref.
8. **Federated `mfdCommon/Components` types return `any` for the loader.** The generated `.d.ts` declares `load(): Promise<any>`, so TypeScript can't infer `CardTokenForm`'s props through the lazy import. Solution: declare a local `CardTokenFormProps` type and cast `module.CardTokenForm as ComponentType<CardTokenFormProps>`.
9. **mfd has no `dev` branch.** Feature PRs against mfd target `main`. `dev-ga` deploys from `main` for this repo. `.claude/base-branches.txt` is correct; the general "feature → dev → main" workflow does not apply universally across the workspace.
10. **`useMutation<...>` generic order is non-obvious.** Signature is `<TPayload, TApiPayload = TPayload, TData, ...>`. If you want `mutateAsync(payload: Foo): Promise<Bar>`, pass `useMutation<Foo, Foo, Bar>`. Passing `<Bar, Foo>` silently misparameterizes the type so `mutateAsync` becomes `(payload: Bar)`.
11. **Axios adapter caching breaks naïve XHR mocks.** If you try to intercept a specific endpoint after the app has already created Axios instances, patching `window.XMLHttpRequest` alone is unreliable. Patching `XMLHttpRequest.prototype.open/send` is more likely to hit, but react-query's mutation state can also dedupe rapid retries. For true response mocking, use DevTools local overrides or a service worker.

---

## Contact / owner

Owner: Andrew Faulkner (per Jira). Epic is In Progress. User is actively testing locally — coordinate before restarting their dev servers.

---

---

## Immediate next steps (for whoever picks this up)

Superseded — see the TODO list the assistant maintains in this session, or derive from "Revised task list" → Phase R1 onward.

Short summary in priority order:

1. **Phase R1** — Decide BE PR strategy (revise #7628 vs open fresh). Extend `/save_credit_card` to accept `force_vcc` + run VCC validation. Add PHPUnit for `VccValidationService`.
2. **Phase R2** — Rebuild `src/features/vcc-import/` as a row-based grid in mfd-payments; Tokenex-only; fresh creds per row; `useSaveCreditCard` hook; `maskPanToken` helper.
3. **Phase R3** — Relocate the reservations-page icon to the bottom-right cluster of 4 icons; prefer a card-with-arrow icon.
4. **Phase R4** — Verify mfd-common route registration still points to the new `./VCCImport` federated page.
5. **Phase R5** — Re-draft translation keys for the grid UI, confirm with user, then dispatch Crowdin sync.
6. **Phase R6** — Manual E2E test on property 177070 (local BE first, then dev-ga).
7. **Phase R7** — Open/revise PRs in the documented order.
8. **Phase R8** — Post-merge verification on dev-ga → stage-ga → enable flag on target onboarding property → disable after cards loaded.

## Session changelog

- **2026-04-23 (morning)** — Initial build of the feature as a step wizard (backend + 4 MFEs, temporary flag design). Discovered flag wasn't registered; created it in LD (`feature.payment-processing.vcc-manual-import`) and registered the enum key `PaymentVccManualImport` via mfd-common-permissions#708. Fixed frontend to use the enum key, not the LD key. Fixed missing `mutationKey` in `useVccImport`. Fixed missing `useReservationSearch` re-export. Completed Phase A refactor swapping `PaymentCardForm` direct import → lazy-loaded `CardTokenForm` with real gateway config. Confirmed card entry renders with 3 TokenEx iframes. Confirmed submit fires POST with correct payload (404 on stage because mfd PR not yet deployed). Opened mfd#7628 backend PR against `main`.
- **2026-04-23 (afternoon)** — Re-read PAYM-16147 and PAYM-16330. **Major scope change detected**: PAYM-16330 redefines the FE as a row-based editable grid (not a wizard), routes submit through existing `/save_credit_card` with a new `force_vcc` field (not a new `importVcc` endpoint), requires per-row fresh Tokenex credentials, and mandates Tokenex-only tokenization (never Stripe). Much of the current mfd-payments implementation and mfd#7628 BE PR must be reworked. Updated this doc: added "Scope change" table, revised "What this feature does", archived the old phased plan, added new Phase R1–R8 plan, and refreshed immediate next steps.
- **2026-04-23 (evening)** — Rebuilt R1–R4 + R7a per the revised plan. Backend (mfd `208d5365fed`): `CreditCard::importVcc` action deleted, `save_credit_card` extended with `force_vcc` + `VccValidationService` wiring, PHPUnit coverage added. mfd-common (`ddde74123` + `d3384adc9`): `useQueryPropertyPaymentConfiguration` now accepts `queryHash` for per-row cache-busting; unused `PcsConfiguration` model/hook dropped. mfd-heads-and-beds (`777401a6`): icon moved to the tail of the existing 4-icon HStack. mfd-payments (`72d4a787`): entire `src/features/vcc-import/` rebuilt as a row grid (`VccImportGrid`, `VccImportRow`, `ReservationSearchField`, `InactivateConfirmModal`, `useRows`, `useRowTokenexConfig`, `useSaveCreditCard`, `maskPanToken`). Lint + tsc clean on mfd-payments; all 4 feature branches pushed to origin. R5 keys drafted (18 keys in todo.md) awaiting user confirmation before Crowdin dispatch. R7b PR edits/creations deferred — sandbox blocks `gh` access to `~/.config/gh/config.yml`.

---

**Last updated:** 2026-04-23 (evening) by Claude. Rebuild complete through R4 + R7a. Remaining: user confirm translations → dispatch Crowdin (R5); update mfd#7628 body + open 3 new PRs (R7b); E2E on property 177070 (R6); post-merge rollout (R8).
