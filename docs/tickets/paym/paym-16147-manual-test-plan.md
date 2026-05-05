# PAYM-16147 — VCC Manual Import: Manual Test Plan

**Date:** 2026-04-30
**Feature branch PRs:** mfd-common-permissions#708, mfd-common#2889, mfd-heads-and-beds#768, mfd-payments#563, payment-sdk-workspaces#433
**Backend:** PAYM-16384 (mfd#7697, merged to main Apr 28)

---

## Prerequisites

### 1. Backend

! The `force_vcc` endpoint is on `main` via PAYM-16384. Make sure your local MFD backend is on a recent `main`.

### 2. Feature Flag

! Enable `feature.payment-processing.vcc-manual-import` in LaunchDarkly for your test property.

- **Stage property 177070**: https://app.launchdarkly.com/default/stage-ga/features/feature.payment-processing.vcc-manual-import/targeting
- **Local/dev**: https://app.launchdarkly.com/default/dev-ga/features/feature.payment-processing.vcc-manual-import/targeting

### 3. Frontend Containers

! All 4 MFE containers must be running on their feature branches. After pulling or rebasing:

```bash
docker restart mfd-common-permissions mfd-common mfd-heads-and-beds mfd-payments
```

! Wait for all `remoteEntry.js` endpoints to return 200 before testing:

```bash
for mfe in mfd-common-permissions mfd-common mfd-heads-and-beds mfd-payments; do
  until curl -sf -o /dev/null "https://$mfe.cloudbeds-local.com/remoteEntry.js"; do sleep 2; done
  echo "$mfe ready"
done
```

### 4. Test Card Numbers

| Card | BIN | Expected VCC? | Notes |
|------|-----|---------------|-------|
| `4242 4242 4242 4242` | 424242 | No | Standard Visa test card |
| `4045 0512 3456 7890` | 404505 | Yes | Booking.com VCC BIN |
| `4288 3700 0000 0000` | 428837 | Yes | Booking.com VCC BIN |
| `4745 0300 0000 0000` | 474503 | Yes | Expedia VCC BIN |
| `4111 1100 0000 0000` | 411111 | Yes | Expedia test VCC BIN |

Use any future expiry (e.g. `12/27`), any CVV (e.g. `123`), any cardholder name.

---

## Test Cases

### T1 — Entry Point (mfd-heads-and-beds)

| Step | Action | Expected |
|------|--------|----------|
| 1 | Navigate to `#/reservations` | Reservations page loads |
| 2 | Look for credit card icon in the action bar (rightmost, after Import/Export/Print) | Icon is visible |
| 3 | Hover the icon | Tooltip reads "Import VCC" |
| 4 | Click the icon | Navigates to `#/vcc-import` |

### T2 — Page Load (mfd-payments, mfd-common)

| Step | Action | Expected |
|------|--------|----------|
| 1 | Page loads at `#/vcc-import` | Heading: "Import VCCs" |
| 2 | Verify hint text | "Enter one reservation and card per row. Press + to save and open the next row." |
| 3 | Verify column headers | Reservation, Card details, Force VCC, Actions |
| 4 | Verify initial state | One empty row with reservation search field focused |

### T3 — Reservation Search

| Step | Action | Expected |
|------|--------|----------|
| 1 | Type a reservation ID or guest name | Debounced dropdown appears (~300ms) with matching results |
| 2 | Inspect dropdown items | Each shows: identifier, guest name, date range, status |
| 3 | Select a reservation | Row transitions to "editing" state |
| 4 | Verify reservation display | Shows reservation info + "Change reservation" link |
| 5 | Click "Change reservation" | Search field reappears to re-pick |

### T4 — Card Entry (Tokenex Iframes)

| Step | Action | Expected |
|------|--------|----------|
| 1 | Select a reservation (if not already) | Card fields area appears below the row |
| 2 | Wait for Tokenex credentials | Brief spinner, then iframe fields render (PAN, expiry, CVV, cardholder name) |
| 3 | Enter: PAN `4242 4242 4242 4242`, Expiry `12/27`, CVV `123`, Name `Test VCC Import` | Fields accept input |
| 4 | Verify `+` button state | Enabled (was disabled before reservation + card entry) |
| 5 | Verify Force VCC toggle | ON by default, toggleable |

### T5 — Save Card (Force VCC = ON, non-VCC BIN)

| Step | Action | Expected |
|------|--------|----------|
| 1 | Leave Force VCC toggle ON | Toggle shows ON state |
| 2 | Click `+` button | Row shows saving spinner |
| 3 | Wait for response | Row transitions to read-only |
| 4 | Verify masked PAN | `424242*4242` |
| 5 | Verify CVV | `***` |
| 6 | Verify cardholder name + expiration | Displayed correctly |
| 7 | Verify VCC badge | Gray "Not VCC" (4242 is not a known VCC BIN) |
| 8 | Verify warning icon | Warning tooltip: "Card was not detected as a VCC. Stored as a regular card." (force_vcc was ON but BE overrode) |
| 9 | Verify new row | New empty row appears below with search field focused |

### T6 — Save Card with Known VCC BIN

| Step | Action | Expected |
|------|--------|----------|
| 1 | In the new empty row, select a different reservation | Row transitions to editing |
| 2 | Enter: PAN `4045 0512 3456 7890`, Expiry `12/27`, CVV `123`, Name `Booking.com VCC` | Fields accept input |
| 3 | Leave Force VCC ON, click `+` | Row saves |
| 4 | Verify VCC badge | Purple "VCC" badge |
| 5 | Verify no warning icon | Force VCC and BE agree — no override warning |

### T7 — Save Card (Force VCC = OFF)

| Step | Action | Expected |
|------|--------|----------|
| 1 | In the next empty row, select a reservation | Row transitions to editing |
| 2 | Toggle Force VCC OFF | Toggle shows OFF state |
| 3 | Enter any card data, click `+` | Row saves |
| 4 | Verify VCC badge | Gray "Not VCC" (no VCC validation performed when force_vcc=false) |
| 5 | Verify no warning icon | No override — user declared non-VCC, BE stored as non-VCC |

### T8 — Inactivate Card

| Step | Action | Expected |
|------|--------|----------|
| 1 | On a saved row (from T5/T6/T7), toggle the active switch | Confirmation modal appears |
| 2 | Verify modal content | Title: "Inactivate card", Body: "This card will no longer be chargeable. Are you sure?" |
| 3 | Click "Cancel" | Modal closes, row unchanged |
| 4 | Toggle the active switch again | Modal appears again |
| 5 | Click "Inactivate" | Modal closes, row shows inactive state |
| 6 | Verify inactive row | Reduced opacity, gray border, "Inactive" badge |
| 7 | Verify toggle state | Switch is now OFF, not toggleable back |

### T9 — Delete Row

| Step | Action | Expected |
|------|--------|----------|
| 1 | Click X button on an inactive or saved row | Row is removed from the grid |
| 2 | Verify remaining rows | Other rows unaffected |
| 3 | Delete all rows until only one remains | Last row deleted |
| 4 | Verify reset | Page shows a single empty row (initial state) |

### T10 — Flag OFF

| Step | Action | Expected |
|------|--------|----------|
| 1 | Disable `feature.payment-processing.vcc-manual-import` in LaunchDarkly | Flag OFF |
| 2 | Hard refresh the page | Page reloads |
| 3 | Navigate to `#/reservations` | No credit card icon in the action bar |
| 4 | Navigate directly to `#/vcc-import` | Redirects to dashboard (route not registered) |

---

## Edge Cases

### E1 — Network Error During Save

| Step | Action | Expected |
|------|--------|----------|
| 1 | Select reservation, enter card data | Ready to save |
| 2 | Disconnect network (DevTools > Network > Offline) | Network off |
| 3 | Click `+` | Error toast: "Failed to import card" |
| 4 | Reconnect network | Row returns to "editing" state, data preserved |
| 5 | Click `+` again | Card saves successfully |

### E2 — Duplicate Reservation

| Step | Action | Expected |
|------|--------|----------|
| 1 | Select the same reservation in two separate rows | Both rows show the same reservation |
| 2 | Enter different card data in each, save both | Both save independently — two cards on same reservation |

### E3 — Rapid Double-Click

| Step | Action | Expected |
|------|--------|----------|
| 1 | Select reservation, enter card data | Ready to save |
| 2 | Double-click `+` rapidly | Only one save request fires (button disabled during save) |

### E4 — Direct URL Navigation

| Step | Action | Expected |
|------|--------|----------|
| 1 | Fresh browser tab, navigate directly to `#/vcc-import` with flag ON | Page loads (may require visiting `#/reservations` first if flag hasn't resolved on initial load — see known gotcha #2) |

### E5 — Empty Cardholder Name

| Step | Action | Expected |
|------|--------|----------|
| 1 | Select reservation, enter PAN + expiry + CVV but leave cardholder blank | Depends on CardTokenForm validation — cardholder is not marked required in field config |
| 2 | Click `+` | Should save (cardholder is optional per field config) |

---

## Known Gotchas

1. **Bundle cache**: After restarting containers, hard-refresh the browser (Cmd+Shift+R) to clear stale federated chunks.
2. **Flag timing on initial load**: Direct nav to `#/vcc-import` on a fresh page load may redirect to dashboard if the flag hasn't resolved yet. Visit `#/reservations` first, then click the icon.
3. **`isEnabled(...)` takes the enum key**: FE uses `'PaymentVccManualImport'`, not the LD key string.
4. **Tokenex iframes may take 1–2s to render**: The PCS endpoint is called fresh per row, plus Tokenex auth setup adds latency. A spinner is shown during this time.
