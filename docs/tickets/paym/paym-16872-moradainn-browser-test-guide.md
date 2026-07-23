# Moradainn WCAG Tickets — Click-and-Test Guide

Browser test steps for the new spreadsheet tickets: [PAYM-17094](https://cloudbeds.atlassian.net/browse/PAYM-17094),
[PAYM-17095](https://cloudbeds.atlassian.net/browse/PAYM-17095), [PAYM-17096](https://cloudbeds.atlassian.net/browse/PAYM-17096),
[PAYM-17097](https://cloudbeds.atlassian.net/browse/PAYM-17097). ([PAYM-17098](https://cloudbeds.atlassian.net/browse/PAYM-17098)
has nothing to test — upstream Stripe, no code shipped.)

The fixes live on payment-sdk-workspaces branch `feat/PAYM-16872-moradainn-a11y-fixes`
([PR #467](https://github.com/cloudbeds/payment-sdk-workspaces/pull/467), unreleased), so all testing runs the
**local Pay By Link app** built from that branch, pointed at a real staging payment link.

## Setup (once, ~10 min)

1. Start the local PBL app with the branch's SDK:
   ```bash
   cd ~/projects/cloudbeds/repos/payment-sdk-workspaces && git pull && ./psw start
   ```
   Serves **https://localhost:3000** (accept the self-signed-cert warning). Auto-rebuilds on SDK changes.
2. Log into staging in Chrome (needed once to mint payment links):
   👉 **https://hotels.cloudbeds-stage.com/connect/335459#/dashboard** — `engineering@cloudbeds.com` shared test creds.
3. Mint the two payment links (or ask Claude to — it just needs your logged-in Chrome):
   ```bash
   ./cb create-pbl --property-id 335459 --amount 20 --email john.doe@example.com    # Case 1 (Stripe)
   ./cb create-pbl --property-id 923344 --reservation-room-id 40947861 --amount 55 --email john.doe@example.com    # Case 2 (Tokenex/CTC)
   ```
   Each prints `https://pay-by-link.cloudbeds-stage.com/#/payment/<CODE>` — copy the `#/payment/<CODE>` part.
   Links expire after 5 days; re-run to mint fresh ones.

## Case 1 — Stripe path (all four tickets)

**Property:** [Alona TEST onboarding US · 335459](https://hotels.cloudbeds-stage.com/connect/335459#/dashboard) — Stripe Platform (CBPay), PBL enabled.

**Test link:** `https://localhost:3000/#/payment/<CODE-FROM-335459>` &nbsp;*(⚠️ links not yet minted — see Setup step 3)*

Open the link, expand **Card** if multiple payment methods show, then:

### PAYM-17094 — field border contrast
1. Right-click the **First Name** field → Inspect → select its `div.chakra-form-control` container.
2. Computed tab → `border-color` = ✅ `rgb(119, 130, 149)` (#778295, 3.88:1). ❌ `rgb(153, 161, 175)` or lighter.
3. Spot-check Country and Postal Code — same value.
4. **#58 residual (log under this ticket):** submit the form with an empty required field, inspect the errored field's **label** → `color` = ✅ `rgb(182, 65, 73)` (#B64149). ❌ `rgb(243, 86, 93)`.

### PAYM-17095 — autocomplete attributes
1. DevTools Console:
   ```js
   [...document.querySelectorAll('input[name], select[name]')].map(el => `${el.name} → ${el.getAttribute('autocomplete')}`)
   ```
2. ✅ every field returns its token, none `null`:
   | field | token |
   |---|---|
   | firstName | `given-name` |
   | lastName | `family-name` |
   | cardholder | `cc-name` |
   | billingAddress1 / 2 | `address-line1` / `address-line2` |
   | billingCountry | `country` |
   | billingState | `address-level1` |
   | billingCity | `address-level2` |
   | billingZip | `postal-code` |
   | billingEmail | `email` |
3. Optional: with a saved address (chrome://settings/addresses), click First Name and accept autofill — every value lands in the right field.

### PAYM-17096 — country placeholder
1. Untouched, the Country dropdown reads ✅ **"Select a country"** (❌ blank, ❌ raw `selectCountry`).
2. Open it — that text is the first option; real countries follow.
3. Leave it on the placeholder and click **Pay** → ✅ the required-country error still fires.

### PAYM-17097 — focus moves to first invalid field (keyboard only)
1. Everything empty → Tab to **Pay**, press Enter → ✅ errors render **and** focus jumps to First Name
   (Console: `document.activeElement.name` → `"firstName"`).
2. Fill all except **Postal Code** → submit → ✅ focus jumps to Postal Code.
3. Fill everything except **card number/expiry/CVC** → submit → ✅ focus lands *inside the card-number iframe* (typing enters digits). This step is why Case 1 must be a Stripe property.
4. Fully valid (`4242 4242 4242 4242`, any future expiry/CVC) → submit → ✅ no focus jump; test payment proceeds (staging test gateway — expected).

### Audit #57 — card-field errors announced on refocus (no own ticket; log under the epic)
1. Submit with the card fields empty so Card Number shows "Required field".
2. Inspect the Card Number block → its `div.chakra-form-control` (role="group") now carries `aria-describedby` pointing at the error message's id; the empty `<span aria-live="polite" role="status">` sits after the Stripe element.
3. Click into another field, then click/Tab back into **Card Number** → the live-region span populates with `Card Number: Required field` (watch it in Elements), then clears on blur.
4. With VoiceOver/NVDA: refocusing the errored card field announces the label + error with no extra keypress.

> If the billing-address block (street/city/state/zip/country) doesn't render on this property, the country/billing checks can't run here — use the fallback surface below.

## Case 2 — Tokenex/CTC mirror (17095–17097 mirrors)

The same fixes are mirrored in `payment-tokenization` (the form used by TokenEx-family gateways). One quick pass proves the mirror.

**Property:** [Vanilla Villas · 923344](https://hotels.cloudbeds-stage.com/connect/923344#/dashboard) — DLocal (TH), PBL enabled.

**Test link:** `https://localhost:3000/#/payment/<CODE-FROM-923344>` &nbsp;*(⚠️ not yet minted)*

Repeat, abbreviated:
1. Autocomplete console snippet — tokens present (17095).
2. Country dropdown shows "Select a country"; placeholder still fails validation (17096).
3. Empty submit → focus jumps to the first invalid field (17097; no Stripe-iframe step here — card fields are a Tokenex iframe).

## Case 3 — screen reader spot-check (VoiceOver, either link)

1. Cmd+F5, use Safari on the same URL.
2. Tab to Country → ✅ announces "Select a country", **not** "blank" (17096).
3. Empty-submit → ✅ announces "First Name … required, invalid, Enter your first name" with no extra keypress (17097).

## Fallback surface — webcomponent demo (no staging needed)

If PBL properties hide the billing-address block, or you want a zero-dependency run:

```bash
cd ~/projects/cloudbeds/repos/payment-sdk-workspaces
# edit packages/payment-element-webcomponent/demo/src/mock-settings.json:
#   "billing_address_fields": { "address1": "mandatory", "address2": "optional", "city": "mandatory",
#                               "state": "mandatory", "zip": "mandatory", "country": "mandatory" }
npm run dev:payment-element-webcomponent
```
Open **https://localhost:3001** (accept cert). Same checks as Case 1 (this mock is Stripe test-mode, so all four tickets run here). **Revert the mock-settings edit after.**

## Recording results

Log pass/fail per check in the tables in
[`paym-16872-moradainn-items-59-64-manual-verification.md`](paym-16872-moradainn-items-59-64-manual-verification.md)
(evidence → `docs/tickets/paym/evidence/paym-16872/`). Tickets stay **In Review** until the post-release staging pass
(see the [consolidated plan](paym-16872-wcag-consolidated-manual-test-plan.md) §Tests E for that final gate).
