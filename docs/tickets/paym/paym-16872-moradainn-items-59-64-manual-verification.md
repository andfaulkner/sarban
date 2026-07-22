# PAYM-16872 — Moradainn Items #59–#64: Manual Verification Guide

> **Closure rule:** PAYM-17094…17097 close only after the checks in this guide are
> **witnessed by a human tester** on both audit platforms (Win/Chrome/NVDA and
> iOS/Safari/VoiceOver). The automated chain verification recorded in
> [the implementation plan](paym-16872-moradainn-items-59-64-plan.md#moradainn-items-5964-verification)
> is supporting evidence, not sufficient for closure. After a witnessed pass, move the
> ticket to **In Review** — never straight to Done.

This guide is self-contained: no chain or session context is required. It covers the five
child tickets of the Moradainn.com WCAG audit (Payment page, items #59–#64):

| Ticket | Item | Finding | WCAG | Fix location |
|--------|------|---------|------|--------------|
| PAYM-17094 | #59 | Form-field border contrast 2.1:1 (needs ≥3:1) | 1.4.11 (AA) | SDK default theme + BE iframe-field SCSS |
| PAYM-17095 | #60 | Missing `autocomplete` on personal-data fields | 1.3.5 (AA) | SDK `CreditCardForm` + CTC field maps |
| PAYM-17096 | #61 | Country dropdown blank placeholder option | 3.3.2 (A) | SDK/CTC `SelectControl` + BE label override |
| PAYM-17097 | #63 | Focus not moved to first invalid field on failed submit | 3.3.1 (A) / 3.3.3 (AA) / 2.4.3 (A) | SDK `CreditCardForm` + `StripeProvider` + CTC `PaymentCardForm` |
| PAYM-17098 | #64 | `aria-hidden` Stripe-internal input keyboard-focusable | 2.4.3 / 2.1.1 (A) | **Upstream (Stripe) — no code change; N/A below** |

The audited page is the Booking Engine standalone payment page
(`https://us2.cloudbeds.com/en/reservation/{code}/payment-processor`) for a
**Stripe-gateway** property. Every audited field is rendered by
`@cloudbeds/payment-sdk`'s `CreditCardForm`, so the SDK demo exercises the exact
component under audit.

---

## 1. Environment setup

### Which environment proves what

| Environment | What it shows | Use it for |
|-------------|---------------|-----------|
| **SDK webcomponent demo (feature branch)** — `payment-sdk-workspaces@feat/PAYM-16872-moradainn-a11y-fixes` | **The fix.** Runs the real `PaymentElement` → `CreditCardForm` with all four SDK-side fixes | Primary desktop verification of 17094–17097 |
| **bookingengine-front local (feature branch)** — `fix/PAYM-16872-moradainn-a11y-fixes` | Blocked — see note below | Nothing (documented for completeness) |
| **Staging BEFORE deploy** — `hotels.cloudbeds-stage.com` | **Pre-fix behavior only** (exception: regular text-field borders may already pass via the unrelated BENG-4171 token fix on `main` — see 17094 step 7). Useful to reproduce the original audit findings for comparison; a failing check here is expected and proves nothing about the fix | Baseline / repro only |
| **Staging AFTER deploy** (SDK PR merged + released, BE PR merged + yalc bump deployed) | The fix on the real audited surface, including the two BE-owned slices that cannot be seen locally | Final end-to-end pass + the entire iOS/Safari/VoiceOver pass |

**iOS/VoiceOver checks require staging after deploy** — the local demo serves
`https://localhost:3001` with a self-signed cert, which an iPhone on another host can't
reach without extra setup. Run the desktop (NVDA) pass on the local demo now; repeat the
full script on staging post-deploy and run the VoiceOver pass there.

### Surface A — SDK webcomponent demo (verifies the fix, desktop)

```bash
cd ~/projects/cloudbeds/repos/payment-sdk-workspaces
git fetch origin
git checkout feat/PAYM-16872-moradainn-a11y-fixes
npm install
npm run dev:payment-element-webcomponent
```

Open **https://localhost:3001** in Chrome (accept the self-signed certificate warning).
The demo mounts the SDK against a local mock server with a Stripe test-mode config.

**Enable the billing-address fields** (the shipped mock hides them, and tickets
17094–17097 all touch them). Edit
`packages/payment-element-webcomponent/demo/src/mock-settings.json` and replace the
empty `"billing_address_fields": []` under `data` with:

```json
"billing_address_fields": {
  "address1": "mandatory",
  "address2": "optional",
  "city": "mandatory",
  "state": "mandatory",
  "zip": "mandatory",
  "country": "mandatory"
}
```

Restart the dev server after editing. **Revert this edit when done** — do not commit it.

### Surface B — bookingengine-front local (currently blocked)

```bash
cd ~/projects/cloudbeds/repos/bookingengine-front
git fetch origin
git checkout fix/PAYM-16872-moradainn-a11y-fixes
npm install
npm start        # react-app-rewired dev server on port 3000
```

**Known blocker:** the SDK settings call (`/payment/PaymentElement/v2/settings`) returns
**401 Unauthorized** through the local proxy (stage rejects the unauthenticated local
origin), so the payment form never leaves its skeleton state locally. Three proxy/origin
workarounds were tried and failed (details in the
[plan's environment notes](paym-16872-moradainn-items-59-64-plan.md#environment-notes--blocked-checks)).
Consequence: the two BE-owned slices — the `payment-labels.ts` `selectCountry` i18next
override (17096) and the `styles.module.scss` iframe card-field border (17094) — **can
only be witnessed on staging after deploy**. They are covered by unit tests on the branch
in the meantime.

### Staging (baseline now; fix verification after deploy)

1. Create a test reservation on a staging property that uses a **Stripe** gateway and has
   the `use-payment-sdk` flag enabled: run `./cb create-reservation` from the workspace
   root (or use an existing test reservation's confirmation code).
2. Open the payment page:
   `https://hotels.cloudbeds-stage.com/en/reservation/{code}/payment-processor`
3. Before deploy, this page shows **pre-fix** behavior — use it only to reproduce the
   original findings. After PR 1 (SDK, released as ≥5.9.3) and PR 2 (BE yalc bump) are
   merged and deployed to stage, rerun every script here for the final pass, including
   the full iOS/Safari/VoiceOver pass.

---

## 2. Tooling

| Tool | Platform | Where to get it |
|------|----------|-----------------|
| **NVDA** (screen reader) | Windows + Chrome | https://www.nvaccess.org/download/ — free. Use with speech viewer (NVDA menu → Tools → Speech Viewer) to capture exact announcements for evidence |
| **VoiceOver** (screen reader) | iOS + Safari | Built in: Settings → Accessibility → VoiceOver (or triple-click side button after enabling the shortcut). Swipe right = next item; double-tap = activate |
| **Contrast checker** | any | https://webaim.org/resources/contrastchecker/ |
| **axe DevTools** (browser extension) | Chrome | https://chrome.google.com/webstore/detail/axe-devtools-web-accessib/lhdoppojpmngadmnindnejefpokejbdd — run a scan on the payment page before and after as a regression sweep |
| Chrome DevTools | Chrome | Built in — used to sample computed styles and DOM attributes |

Screenshots and speech-viewer captures go in
`docs/tickets/paym/evidence/paym-16872/` — name files `<ticket>-manual-<short-desc>.png`.

---

## 3. Per-ticket test scripts

Unless a step says otherwise, run each script on **Surface A** (local demo) now, and
repeat on **staging after deploy** for the final pass (that rerun also covers the
VoiceOver steps).

### PAYM-17094 — Field border contrast (WCAG 1.4.11 Non-text Contrast, AA)

**Preconditions:** payment form rendered with billing fields visible; Chrome DevTools open.

**Visual/DevTools pass:**

1. Right-click the **First Name** field → Inspect. Select its container element
   (`div.chakra-form-control`, the element that paints the visible border).
2. In the Computed tab, read `border-color`.
   **Expected:** `rgb(119, 130, 149)` = `#778295` (neutral.600) — NOT `#99A1AF`,
   `#ACB3BE`, or `#DDE0E4`.
3. Enter `#778295` (foreground) vs `#FFFFFF` (background) in the WebAIM contrast checker.
   **Expected:** ratio **3.88:1** — passes the 3:1 minimum for UI components.
4. Repeat steps 1–2 for at least: Last Name, Cardholder Name, Street Address, Country,
   Postal Code. **Expected:** all compute `rgb(119, 130, 149)`.
5. Inspect the **Card Number / Expiration / CVV** field containers (these wrap Stripe
   iframes; their border comes from BE's `styles.module.scss` — **staging-after-deploy
   only**, not visible in the local demo). **Expected:** `border-color`
   resolves to `var(--chakra-colors-neutral-600)` = `#778295`.
6. Submit the form with an empty required field and inspect an invalid field's border.
   **Expected:** red `error.500` (`#F3565D`) — unchanged; this state is out of scope but
   must not have regressed.
7. **Staging note:** BE's app-level and payment-theme border tokens were already moved
   to `neutral.600` on `main` by the separate BENG-4171 remediation (BE PR #1607), so
   the regular text-field borders on staging may pass **even before** this ticket's
   deploy — that's expected and does not verify this ticket's changes. What this
   ticket's deploy adds on staging: the iframe card-field border (step 5) and the SDK's
   own default (relevant to non-BE SDK hosts). If any field computes `#99A1AF`
   (neutral.500) after deploy, record as **FAIL** and flag on the ticket.
8. Run an axe DevTools scan on the page. **Expected:** no new color-contrast findings on
   the payment form fields.

**Evidence:** screenshot of the Computed panel showing `border-color`, plus the WebAIM
result.

### PAYM-17095 — `autocomplete` attributes (WCAG 1.3.5 Identify Input Purpose, AA)

**Preconditions:** payment form rendered with billing fields visible; DevTools open.

**Attribute pass:**

1. In the DevTools console run:
   ```js
   [...document.querySelectorAll('input[name], select[name]')].map(el => `${el.name} → ${el.getAttribute('autocomplete')}`)
   ```
2. **Expected:** every audited field carries exactly this token:

   | Field | `name` | Expected `autocomplete` |
   |-------|--------|------------------------|
   | First Name | `firstName` | `given-name` |
   | Last Name | `lastName` | `family-name` |
   | Cardholder Name | `cardholder` | `cc-name` |
   | Street Address | `billingAddress1` | `address-line1` |
   | Apt/Suite | `billingAddress2` | `address-line2` |
   | Country | `billingCountry` | `country` |
   | State | `billingState` | `address-level1` |
   | City | `billingCity` | `address-level2` |
   | Postal Code | `billingZip` | `postal-code` |
   | Billing Email | `billingEmail` | `email` |

**Autofill smoke test (Chrome):**

3. Ensure Chrome has a saved address (chrome://settings/addresses). Click into
   **First Name** and pick the autofill suggestion.
   **Expected:** name and address fields populate into the *correct* fields (city into
   City, ZIP into Postal Code, etc.), and Country resolves to the saved country.

**iOS pass (staging after deploy):**

4. On iPhone Safari with a "My Card"/contact configured, tap into First Name.
   **Expected:** the QuickType bar offers the contact AutoFill; accepting it fills the
   corresponding fields correctly.

**Evidence:** screenshot of the console output from step 1; screenshot of the autofilled
form.

### PAYM-17096 — Country placeholder option (WCAG 3.3.2 Labels or Instructions, A)

**Preconditions:** payment form rendered with billing fields visible (Country present).

**Visual pass:**

1. Look at the Country dropdown in its initial state.
   **Expected:** it visibly shows **"Select a country"** — not blank. No raw key
   (`selectCountry` / `select-a-country`) appears anywhere on the page.
2. Open the dropdown. **Expected:** the first option reads "Select a country" and the
   real countries follow.
3. Choose a country, then attempt to submit with Country re-set/untouched elsewhere:
   leave Country on the placeholder in a fresh form and submit.
   **Expected:** required-field validation still fires ("Select your country" / the
   billingCountryRequired error) — the placeholder's empty `value` still counts as
   unselected.

**Screen-reader pass — NVDA (Win/Chrome):**

4. With NVDA running, Tab to the Country dropdown.
   **Expected announcement:** "Country, combo box, **Select a country**, required" (word
   order varies by NVDA version) — critically, the value is read as "Select a country",
   **not "blank"**.

**Screen-reader pass — VoiceOver (iOS/Safari, staging after deploy):**

5. Swipe to the Country picker.
   **Expected announcement:** "**Select a country**, Country, pop-up button, required" —
   again, not silence/"blank".
6. **BE label slice (staging after deploy only):** switch the booking engine to Spanish
   (`/es/` locale) and confirm the placeholder reads **"Seleccione un país"** — this
   witnesses both the SDK `es.ts` string and the BE `payment-labels.ts` override channel
   end-to-end.

**Evidence:** screenshot of the dropdown; NVDA speech-viewer capture of step 4.

### PAYM-17097 — Focus moves to first invalid field (WCAG 3.3.1 A / 3.3.3 AA / 2.4.3 A)

**Preconditions:** payment form rendered with billing fields visible; all fields empty.

**Keyboard-only pass (no mouse from here on):**

1. Tab through the entire form once.
   **Expected:** every field is reachable in a logical top-to-bottom order; focus is
   always visible.
2. Tab to the submit button (**Book Now / Pay**) and press Enter with **all fields
   empty**.
   **Expected:** error messages render under each required field AND keyboard focus
   moves automatically to the **First Name** input (the first invalid field in DOM
   order). Confirm in the console: `document.activeElement.name` → `"firstName"`.
3. Fill in every field correctly **except Postal Code**, then submit again.
   **Expected:** focus moves to the **Postal Code** input — i.e. to the first *invalid*
   field, not always the first field.
4. Fill in all contact and billing fields, leave the **card fields** (number / expiry /
   CVV) empty, and submit.
   **Expected:** focus lands **inside the Stripe Card Number iframe** (the caret appears
   in the card number field and typing enters digits). This is the Stripe-iframe
   fallback — RHF cannot focus these fields, so the SDK calls Stripe's `focus()`.
5. Regression: submit a fully valid form (Stripe test card `4242 4242 4242 4242`, any
   future expiry, any CVC). **Expected:** no focus jump; payment proceeds (mock/test
   mode).

**Screen-reader pass — NVDA (Win/Chrome):**

6. Restart with an empty form. Tab to the submit button and press Enter.
   **Expected announcement (via the focus move + `aria-describedby` chain):**
   "**First Name, edit, required, invalid entry, Enter your first name**" — i.e. label +
   role + invalid state + the field-specific error text, announced without any further
   keypress. This verifies `aria-invalid="true"` and the `aria-describedby` link to the
   rendered error in one shot.
7. Repeat step 3 under NVDA. **Expected:** "ZIP / Postal Code, edit, required, invalid
   entry, Enter your ZIP / postal code" (exact error wording per the field-specific
   messages from PAYM-16873).

**Screen-reader pass — VoiceOver (iOS/Safari, staging after deploy):**

8. With an empty form, activate the submit button (swipe to it, double-tap).
   **Expected:** VoiceOver focus moves to First Name and announces the label, "required",
   "invalid data", and the error text.

**Evidence:** screen recording or sequential screenshots of steps 2–4 showing the focus
ring; NVDA speech-viewer capture of step 6.

### PAYM-17098 — `aria-hidden` Stripe input focusable (WCAG 2.4.3 / 2.1.1, A)

**N/A — no manual pass required.** The chain investigation concluded this is
**upstream-only (Stripe)**: the offending `__PrivateStripeElement` input is created by
Stripe.js inside its own mount (evergreen, served remotely — our package pins can't
change it), it reproduces on the latest `@stripe/react-stripe-js` 5.2.0 /
`@stripe/stripe-js` 8.0.0, it matches long-open upstream issue
[stripe/react-stripe-js#236](https://github.com/stripe/react-stripe-js/issues/236), and a
DOM-mutation workaround was rejected as unsupportable/PCI-risky. Full analysis:
[plan §PAYM-17098](paym-16872-moradainn-items-59-64-plan.md#paym-17098--aria-hidden-stripe-internal-input-focusable-243211).

Deliverables tracked on the ticket instead: Stripe support case, library-version
tracking, and the note that the hidden input is Stripe's focus-delegation bridge (a
transient hop, not a focus trap). If you happen to Tab through the card fields during the
17097 pass, you may observe the hop — record it as an observation only, not a pass/fail.

---

## 4. Results log

Fill in as you go. Evidence files: `docs/tickets/paym/evidence/paym-16872/`.
Each check needs a row per platform where the script demands both.

### PAYM-17094 — border contrast

| # | Check | Platform | Pass/Fail | Tester | Date | Evidence |
|---|-------|----------|-----------|--------|------|----------|
| 1 | Text-field containers compute `#778295`, ratio 3.88:1 | Win/Chrome (demo) | | | | |
| 2 | Iframe card-field containers compute `#778295` (BE SCSS) | Win/Chrome (staging post-deploy) | | | | |
| 3 | Invalid-state border still `error.500` | Win/Chrome | | | | |
| 4 | No `#99A1AF` leakage from BE app theme | Win/Chrome (staging post-deploy) | | | | |
| 5 | axe scan: no contrast findings on form fields | Win/Chrome | | | | |
| 6 | Visual render check | iOS/Safari (staging post-deploy) | | | | |

### PAYM-17095 — autocomplete

| # | Check | Platform | Pass/Fail | Tester | Date | Evidence |
|---|-------|----------|-----------|--------|------|----------|
| 1 | All 10 fields carry the exact expected tokens | Win/Chrome (demo) | | | | |
| 2 | Chrome address autofill populates correct fields | Win/Chrome | | | | |
| 3 | Safari contact AutoFill populates correct fields | iOS/Safari (staging post-deploy) | | | | |

### PAYM-17096 — country placeholder

| # | Check | Platform | Pass/Fail | Tester | Date | Evidence |
|---|-------|----------|-----------|--------|------|----------|
| 1 | Dropdown visibly shows "Select a country"; no raw key | Win/Chrome (demo) | | | | |
| 2 | Empty selection still fails required validation | Win/Chrome (demo) | | | | |
| 3 | NVDA announces "Select a country", not "blank" | Win/Chrome/NVDA | | | | |
| 4 | VoiceOver announces "Select a country", not "blank" | iOS/Safari/VO (staging post-deploy) | | | | |
| 5 | Spanish locale shows "Seleccione un país" (BE label slice) | staging post-deploy | | | | |

### PAYM-17097 — focus on first invalid field

| # | Check | Platform | Pass/Fail | Tester | Date | Evidence |
|---|-------|----------|-----------|--------|------|----------|
| 1 | Keyboard: empty submit → focus on First Name | Win/Chrome (demo) | | | | |
| 2 | Keyboard: only Postal Code invalid → focus on Postal Code | Win/Chrome (demo) | | | | |
| 3 | Keyboard: only card fields invalid → focus enters Stripe iframe | Win/Chrome (demo) | | | | |
| 4 | Valid submit: no focus jump, payment proceeds | Win/Chrome (demo) | | | | |
| 5 | NVDA announces label + required + invalid + error text on focus move | Win/Chrome/NVDA | | | | |
| 6 | VoiceOver announces field + invalid + error on focus move | iOS/Safari/VO (staging post-deploy) | | | | |

### PAYM-17098 — hidden Stripe input

| # | Check | Platform | Pass/Fail | Tester | Date | Evidence |
|---|-------|----------|-----------|--------|------|----------|
| 1 | Upstream-only verdict — no code change in our repos | — | **N/A** | — | 2026-07-21 | [plan §PAYM-17098](paym-16872-moradainn-items-59-64-plan.md#paym-17098--aria-hidden-stripe-internal-input-focusable-243211) |
