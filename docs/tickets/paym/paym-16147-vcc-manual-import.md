# PAYM-16147 — VCC Manual Import (Bulk Card Ingestion)

**Jira:** https://cloudbeds.atlassian.net/browse/PAYM-16147
**Status:** Feature built, end-to-end flow partially working locally. Card entry step broken — **refactor in progress**.
**Branch (all repos):** `feat/PAYM-16147-vcc-manual-import`
**Registration PR:** https://github.com/cloudbeds/mfd-common-permissions/pull/708 (open, targets `dev`)

---

## Handoff context (for a new Claude session)

This document is a self-contained handoff. If you are a fresh Claude process picking up this ticket:

1. Read this entire file top to bottom before touching any code.
2. Check out the 4 branches listed under "Current branches" below.
3. Run the local dev environment (MFD Docker frontend) — all relevant MFEs are served from `*.cloudbeds-local.com`.
4. Flag `feature.payment-processing.vcc-manual-import` is created in LD and enabled for property **177070** (stage). Enum key: `PaymentVccManualImport`. Registered in mfd-common-permissions via PR #708 (not yet merged).
5. Jump to "Refactor task list" at the bottom and start Phase A.

---

## What this feature does

A dedicated page where an onboarding property can manually enter Virtual Credit Cards (VCCs) against existing reservations. Entry point: an icon on the Reservations page → opens `/vcc-import` → search reservation → Tokenex-backed card entry → submit to backend → backend validates & stores with `is_vcc: true` when validation passes. Temporary flag, turned off per property post-onboarding.

Acceptance criteria and full spec: see the Jira ticket description.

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

### mfd-common-permissions (PR #708, targets `dev`)
- `5797d0e` feat: add FF feature.payment-processing.vcc-manual-import

**Nothing has been merged yet. No PRs have been opened for mfd / mfd-common / mfd-heads-and-beds / mfd-payments.**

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

## What's broken

### 🔴 CardEntryStep — `PaymentCardForm` crashes on mount

**Symptom:** On advancing to card entry, the error boundary catches:

```
TypeError: Cannot read properties of undefined (reading 'Input')
  at Ke (vendors-node_modules_cloudbeds_payment-tokenization_index_js.*.js)
  at Jt (...) — Jt is PaymentCardForm from @cloudbeds/payment-tokenization
```

UI shows: *"Something went wrong. Please try later."*

**Root cause:** `repos/mfd-payments/src/features/vcc-import/hooks/useVccCardFormConfig.ts` returns a placeholder for the `gateway` prop:

```ts
gateway: { tokenex: true, useCVV: true }  // WRONG — not a valid PropertyGatewayConfig
```

The library expects a full `PropertyGatewayConfig` object (TokenEx scheme, tokenize options, scripts, etc.). When it tries to read nested fields like `.Input` off the tokenex config, it finds undefined.

**Proper pattern (already used by folio):** See `repos/mfd-folio/src/features/PaymentMethodForm/components/PayWithCreditCard/forms/CardTokenForm.tsx`. It:
1. Fetches property payment config via `useQueryPropertyPaymentConfiguration()` (already exposed from `mfdCommon/Contracts`).
2. Transforms it with `transformPropertyGatewayApiResponseForCardForm()` (already exposed from `mfdCommon/Models`).
3. Lazy-loads the tokenization module via `CardTokenizationComponentLoader.load()` (from `mfdCommon/Components`) — important for shared Chakra context across the federation boundary.
4. Uses `CardTokenForm` (not `PaymentCardForm` directly) with `onSubmit` / `onError` / `theme` / `labels` / `defaultValues` / `cardBrands` / `apiToken` props.

### Other known minor issues

- 🟡 **Translations:** 20 `payments/vcc_import_*` keys are missing from mfd-translations. UI currently shows raw keys ("Payments vcc import page title"). English values drafted — the Crowdin sync workflow is blocked by a permission guard rail requiring explicit confirmation of the exact key/value pairs. See "Phase C — Translations" below.
- 🟡 **mfd-common-permissions PR #708 not merged.** Locally, user's mfd-common-permissions is checked out on `feat/PAYM-16147-add-ff-vcc-manual-import` so the enum key resolves. Anyone else needs to pull that branch or wait for merge.
- 🟡 **4 feature PRs not yet opened** (mfd, mfd-common, mfd-heads-and-beds, mfd-payments). Hold off until card entry works end-to-end.

---

## Refactor task list (what remains to do)

### Phase A — Fix `CardEntryStep` to use real gateway config

1. **Rewrite `repos/mfd-payments/src/features/vcc-import/hooks/useVccCardFormConfig.ts`** to:
   - Call `useQueryPropertyPaymentConfiguration()` from `mfdCommon/Contracts`.
   - Transform with `transformPropertyGatewayApiResponseForCardForm()` from `mfdCommon/Models`.
   - Return `null` until BOTH `apiToken` and a valid `gatewayConfig` (with `tokenex` or `stripe`) resolve.
   - Keep `env`, `mode`, `apiToken`, `lang`, `propertyId` as-is.
   - Add `cardBrands` derived from `useHotelDataQuery().payment` (same as folio pattern).
2. **Rewrite `repos/mfd-payments/src/features/vcc-import/components/CardEntryStep/CardEntryStep.tsx`** to:
   - Swap `PaymentCardForm` (direct npm import) for lazy-loaded `CardTokenForm` via `CardTokenizationComponentLoader.load()` from `mfdCommon/Components`.
   - Render inside `<Suspense fallback={<Spinner />}>`.
   - Pass props: `env`, `apiToken`, `lang`, `mode`, `gateway` (from hook), `propertyId`, `cardBrands`, `fields` (keep cardFields-only), `defaultValues`, `labels`, `theme`, `validateOnBlur`.
   - Map `onSubmit` (not `onSubmitHandler`) to `handleTokenize`.
   - Map `onError` to surface load failures via toast.
   - Keep submit button triggering `formRef.current.submit()` via forwardRef — confirm `CardTokenForm` exposes that via ref (may need `formMethods` context instead; check folio's submit trigger mechanism).
3. **Validate** with `npm run lint` and `npm run lint:ts` in mfd-payments.
4. **Restart** mfd-payments Docker container; hard-reload Chrome.
5. **Manually test** advancing to card entry — expect TokenEx iframe to render inside the form.

### Phase B — End-to-end manual test (after Phase A works)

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

Only after Phase A works and Phase B has been exercised successfully. Base branch: `dev` for all 4 (confirm via `.claude/base-branches.txt`).

1. `cloudbeds/mfd` → summarize: `VccValidationService`, `CreditCardRepository` updates, `CreditCard.php` endpoint, feature flag class, tests.
2. `cloudbeds/mfd-common` → summarize: route registration, PCS configuration model + hook, `useReservationSearch` re-export, enum key fix.
3. `cloudbeds/mfd-heads-and-beds` → summarize: VCC import icon on reservations page.
4. `cloudbeds/mfd-payments` → summarize: full `vcc-import` feature, `/VCCImport` page, federation expose, `useVccImport` mutation hook.

Each PR links PAYM-16147; note gating by `feature.payment-processing.vcc-manual-import`; link mfd-common-permissions#708.

### Phase E — Merge dependencies (after reviews)

1. Merge mfd-common-permissions#708 first → flag registry available in dev.
2. Merge mfd (backend endpoint must exist before frontend goes live).
3. Merge mfd-common, mfd-heads-and-beds, mfd-payments.
4. Verify on stage deployment (`cb-front.cloudbeds-stage.com`).

### Phase F — Post-merge verification on stage

Repeat Phase B against stage deployment. Confirm LD flag targeting works for property 177070 in stage-ga env.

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

---

## Contact / owner

Owner: Andrew Faulkner (per Jira). Epic is In Progress. User is actively testing locally — coordinate before restarting their dev servers.

---

**Last updated:** 2026-04-23 by Claude (session context: end-to-end manual test on property 177070 running locally, reached card entry step, diagnosed `PaymentCardForm` gateway config mismatch, paused before starting Phase A refactor).
