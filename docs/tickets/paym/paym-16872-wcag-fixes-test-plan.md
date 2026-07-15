# PAYM-16872 — WCAG Payment Form Fixes: Test Plan

> **Superseded for execution (2026-07-08):** use the [consolidated total test plan](./paym-16872-wcag-full-series-test-plan.md), which covers all 8 tickets in the series (including the Learn More group this plan excludes) and labels which test cases require a human witness. This document is retained for the §12 results log recorded during the 2026-07-07 automated run, which PR #464 references.

**Branch:** `feat/PAYM-16872-wcag-payment-form` (payment-sdk-workspaces, commit `3b48711a`)
**Date:** 2026-07-06
**Source audit:** AudioEye Expert Accessibility Audit, hotels.cloudbeds.com, completed June 15, 2026 — Payment page (`https://hotels.cloudbeds.com/en/reservation/5yRMlr/payment`)
**Estimated total effort:** ~3–4 hours for one tester covering all three surfaces (Section 11 has the breakdown).

## Scope

This plan verifies the four audit findings addressed by the branch:

| Ticket | Audit finding | WCAG criterion | Fix summary |
|---|---|---|---|
| [PAYM-16873](https://cloudbeds.atlassian.net/browse/PAYM-16873) | #103 Generic error message | 3.3.3 Error Suggestion (AA) | Field-specific error messages via new `fieldErrorMessages.ts` in both packages |
| [PAYM-16874](https://cloudbeds.atlassian.net/browse/PAYM-16874) | #104 No instruction for mandatory fields | 3.3.2 Labels or Instructions (A) | "Fields marked with * are required" note; visually-hidden "(required)" on iframe field labels |
| [PAYM-16875](https://cloudbeds.atlassian.net/browse/PAYM-16875) | #105 Missing grouping of form controls | 1.3.1 Info and Relationships (A) | `role="form"` landmark wrapper (`aria-label="Payment form"`); `fieldset`/`legend` per section |
| [PAYM-16880](https://cloudbeds.atlassian.net/browse/PAYM-16880) | #110 Radio receives focus twice | 2.4.3 Focus Order (A) | Payment-method radio removed from tab order and a11y tree (`tabIndex: -1`, `aria-hidden`) |

**Explicitly OUT of scope** — not touched by this branch (all four are the Secure Online Payment "Learn More" link findings, which live outside this change set):

- PAYM-16876 (#106, 2.1.1 Keyboard — link not keyboard operable)
- PAYM-16877 (#107, 2.4.4 Link Purpose — non-descriptive "Learn More")
- PAYM-16878 (#108, 4.1.2 Name/Role/Value — dialog focus handling)
- PAYM-16879 (#109, 2.4.4 — identical link text, different destinations)

QA should NOT expect the "Learn More" link behavior to have changed. If you observe those failures during this pass, they are pre-existing and tracked on their own tickets.

---

## What changed, per package

### `@cloudbeds/payment-sdk` (consumed by Booking Engine and Pay By Link)

| File | Change |
|---|---|
| `CreditCardForm.tsx` | Wrapped in `<Box role="form" aria-label={t('paymentFormLabel')}>` (ARIA landmark, not a native `<form>` — avoids nesting inside the host page's form); `requiredFieldsNote` text at top; three `<Box as="fieldset">` sections, each with `<Heading as="legend" className="section-heading">` |
| `CardInputControl.tsx` | `required: 'This is required'` → `getRequiredErrorMessage(t, fieldName)`; `'Invalid card number'` → `t('cardNumberInvalid')` (now translated) |
| `InputControl.tsx`, `SelectControl.tsx` | Required errors routed through `getRequiredErrorMessage` |
| `StripeCreditCardInputControl.tsx` | Same, plus `VisuallyHidden` "(required)" label suffix |
| `AccordionHeader.tsx` | Payment-method `Radio` gets `inputProps={{ tabIndex: -1, 'aria-hidden': true }}` — one focus stop per method row |
| `utils/fieldErrorMessages.ts` (new) | Field→message-key mapping (see table below) |
| `translations/langs/en.ts`, `es.ts` | 6 new keys each |

### `@cloudbeds/payment-tokenization` (consumed by MFD directly and by payment-sdk)

| File | Change |
|---|---|
| `PaymentCardForm.tsx` | `<Box role="form" aria-label={t('paymentFormLabel')} className={paytokScopeClass}>` (ARIA landmark, not a native `<form>`); `<Text className="RequiredFieldsNote">`; fieldsets `ContactFieldsSection` / `CardFieldsSection` / `BillingFieldsSection` (all also class `FieldsSection`), each with `<Heading as="legend" className="FieldsSectionHeading">` |
| `TokenexIFrameControl.tsx` | Label gains `<VisuallyHidden> {t('requiredLabel')}</VisuallyHidden>` when required; errors via `getRequiredErrorMessage`/`getInvalidErrorMessage`; `isRequired` = always true except CVV follows `useCVV` |
| `StripeElementControl.tsx` | Same VisuallyHidden treatment + specific required message |
| `InputControl.tsx`, `SelectControl.tsx`, `ExpiryControl.tsx` | Specific messages (`ExpiryControl` → `cardExpireInvalid`) |
| `utils/fieldErrorMessages.ts` (new) | Field→message-key mapping (see table below) |
| `translations/en.json`, `es.json` | 6 new keys; also fixes `invalidField`/`invalidDate` that were untranslated English in es.json |
| Test files (3) | Chakra mocks extended with `VisuallyHidden` / `Text` |

### Field-name → error-message mapping (memorize this for Section 3)

| Package | Field `name` | Required error key | Invalid error key |
|---|---|---|---|
| payment-sdk | `cardNumber` | `cardNumberInvalid` | `cardNumberInvalid` |
| payment-sdk | `expiry` | `cardExpireInvalid` | — |
| payment-sdk | `cvc` | `cvvInvalid` | — |
| payment-sdk | `cardholder` | `cardholderNameRequired` | — |
| payment-sdk | anything else (`firstName`, `billingAddress1`, …) | `requiredField` (generic — **intentional**) | `invalidField` |
| payment-tokenization | `cardNumber` | `cardNumberInvalid` | `cardNumberInvalid` |
| payment-tokenization | `cardExpire` | `cardExpireInvalid` | `cardExpireInvalid` |
| payment-tokenization | `cvv` | `cvvInvalid` | `cvvInvalid` |
| payment-tokenization | `cardholderName` | `cardholderNameRequired` | — |
| payment-tokenization | anything else | `requiredField` (generic) | `invalidField` |

### Expected strings (exact — copy/paste for comparison)

| Key | English | Spanish |
|---|---|---|
| `requiredFieldsNote` | Fields marked with * are required | Los campos marcados con * son obligatorios |
| `requiredLabel` | (required) | (obligatorio) |
| `cardNumberInvalid` | Enter a valid card number | Introduzca un número de tarjeta válido |
| `cardExpireInvalid` | Enter a valid expiration date (MM/YY) | Introduzca una fecha de vencimiento válida (MM/AA) |
| `cvvInvalid` | Enter the 3 or 4 digit security code from your card | Introduzca el código de seguridad de 3 o 4 dígitos de su tarjeta |
| `cardholderNameRequired` | Enter the cardholder name as it appears on the card | Introduzca el nombre del titular tal como aparece en la tarjeta |
| `firstNameRequired` | Enter your first name | Introduzca su nombre |
| `lastNameRequired` | Enter your last name | Introduzca su apellido |
| `fullNameRequired` (PT only) | Enter your full name | Introduzca su nombre completo |
| `emailRequired` (PT only) | Enter a valid email address | Introduzca una dirección de correo electrónico válida |
| `phoneRequired` (PT only) | Enter your phone number | Introduzca su número de teléfono |
| `billingAddressRequired` | Enter your street address | Introduzca su dirección |
| `billingCountryRequired` | Select your country | Seleccione su país |
| `billingStateRequired` | Enter your state or region | Introduzca su estado o región |
| `billingCityRequired` | Enter your city | Introduzca su ciudad |
| `billingZipRequired` | Enter your ZIP or postal code | Introduzca su código postal |
| `billingEmailRequired` | Enter a valid billing email address | Introduzca una dirección de correo electrónico de facturación válida |
| `requiredField` (fallback for unmapped fields) | Required field | Campo obligatorio |
| `invalidField` (pre-existing, es fixed) | Invalid input | Entrada no válida |
| `invalidDate` (pre-existing, es fixed) | Invalid date | Fecha no válida |

Section legend labels (pre-existing keys, now rendered as `<legend>`): **Contact information**, **Payment details**, **Billing Address Details**.

### Test data

| Purpose | Value |
|---|---|
| Valid card (Stripe test + Tokenex staging) | `4111 1111 1111 1111` |
| Valid Stripe-specific test card | `4242 4242 4242 4242` |
| Invalid card number (Luhn fail) | `4111 1111 1111 1112` |
| Too-short card number | `4111` |
| Valid expiry | any future `MM/YY`, e.g. `12/28` |
| Past expiry | `01/20` |
| Valid CVV | `123` |
| Invalid CVV | `1` |

---

## 0. Prerequisites (~15 min)

### 0.1 Checkout and install

```bash
cd ~/projects/cloudbeds/repos/payment-sdk-workspaces
git fetch origin
git checkout feat/PAYM-16872-wcag-payment-form
npm install
```

### 0.2 Tools

1. **VoiceOver** — built into macOS, nothing to install.
2. **axe DevTools** Chrome extension ([chrome web store](https://chrome.google.com/webstore) → "axe DevTools"). Fallback: Chrome DevTools → Lighthouse tab → Accessibility category only.
3. Chrome DevTools **Accessibility pane**: DevTools → Elements → select a node → "Accessibility" tab in the right-hand sidebar (enable via ⋮ if hidden).

### 0.3 VoiceOver crash course (enough for this plan)

| Action | Keys |
|---|---|
| Toggle VoiceOver | `Cmd+F5` (or triple-press Touch ID button) |
| The "VO" modifier | `Ctrl+Option` |
| Read next / previous item | `VO+Right` / `VO+Left` |
| Interact with (enter) a group | `VO+Shift+Down` |
| Stop interacting (leave group) | `VO+Shift+Up` |
| Open rotor (element lists) | `VO+U`, then ←/→ to switch to "Form Controls" |
| Show visual caption of speech | `VO+Shift+C` toggles the caption panel — screenshot this for evidence |

Tab (without VO keys) moves keyboard focus; VoiceOver announces whatever gets focus. That's the primary mechanism this plan uses.

> **Tip:** Open VoiceOver Utility → Verbosity and confirm "Speak text under cursor" defaults are untouched. Test with a clean/default VoiceOver config — customized verbosity can hide the exact strings we assert on.

---

## 1. Automated verification (~10 min; repeat after any rebase)

All green at commit `3b48711a`. Re-run to confirm your environment before manual testing:

```bash
# 1. Full monorepo suite — expect: "Tasks: 7 successful, 7 total"
npm test

# 2. Critical-path suite for payment-tokenization — expect: 180 passed, 763 skipped
cd packages/payment-tokenization && npx jest --testNamePattern="\[CRITICAL\]"

# 3. Per-package type check — expect: NO errors in src/ (see known-noise note below)
npx tsc --noEmit                     # from packages/payment-tokenization
cd ../payment-sdk && npx tsc --noEmit
```

**Known environmental noise (NOT failures):**

- `tsc` reports parse errors in `node_modules/react-hook-form/dist/watch.d.ts` — pre-existing TS 4.9.5-vs-library mismatch; output is byte-identical on `main`. Only errors pointing at `src/` files count.
- The `payment-element-webcomponent` suite runs Playwright; first run per machine needs `npx playwright install chromium`.
- Jest writes to `/tmp` — fails inside restricted sandboxes with `EPERM: mkdir /private/tmp/jest_*`.

---

## 2. Test-surface setup

Run the per-ticket sections (3–6) on each surface. The Booking Engine (C) is the audited surface and is what closes the tickets; A and B catch package-level regressions earlier in the chain.

### Surface A — payment-tokenization demo (~5 min setup)

Exercises `PaymentCardForm` + Tokenex/Stripe controls in isolation. Fastest inner loop.

1. ```bash
   npm run demo --workspace=@cloudbeds/payment-tokenization
   ```
2. Serves on **port 80** → open `http://localhost/`. If port 80 is taken or needs privileges, edit `packages/payment-tokenization/demo/webpack.demo.js` (`port: 80` → e.g. `8090`) — **do not commit that edit**.
3. The demo page has controls for property ID / gateway / theme; a staging `apiToken` is hardcoded in `demo/App.tsx` (~line 55). Enter a staging property ID for the gateway you want (Tokenex-backed vs Stripe-backed — see `demo/curl_sample.md` for the payments-configuration lookup, e.g. property `923344` on stage).
4. The form renders after a property is set. Hot-reloads on source changes.

### Surface B — Pay By Link (~10 min setup)

Exercises `PaymentElement` → `CreditCardForm` (payment-sdk) end to end.

1. ```bash
   ./psw start
   ```
   (equivalent: `npm run start:pbl`). Serves **https://localhost:3000** — self-signed cert, click through "Advanced → Proceed". Port override: `DEV_PORT` in `packages/pay-by-link/.env`.
2. You need a live PBL hash to render a payment form. Generate one on staging: from the ai-workspace root run `./cb create-pbl` (interactive: property, reservation, amount, email). Take the `...#/<hash>` from the generated link and open `https://localhost:3000/<same path/hash>` so the local build serves it.
3. Sanity-check you're on the branch build: DevTools console → the PBL version banner / `window.__dev__` should exist, and editing any SDK source triggers a rebuild.

### Surface C — Booking Engine (audited surface) (~20 min setup)

1. ```bash
   ./psw beng
   ```
   This clones/updates `bookingengine_front` as a sibling of the monorepo, builds payment-sdk + payment-tokenization, yalc-links the SDK into the BE, and watches for changes. Follow its output for the BE dev URL.
2. Create a staging reservation to reach the payment step: `./cb create-reservation` (or reuse an existing staging reservation URL: `https://hotels.cloudbeds-stage.com/en/reservation/<code>/payment`).
3. **Verify the branch SDK is actually loaded** before testing (stale-bundle check): DevTools → Sources → search for `RequiredFieldsNote` (a class name that only exists on this branch). If absent, the BE is serving a cached SDK — re-run `./psw beng` and hard-reload (`Cmd+Shift+R`).

> **Multi-gateway note:** Tokenex-backed and Stripe-backed properties exercise different error/label code paths. Identify one staging property of each type and record which you used in the results log. If only one is available, note the gap.

---

## 3. PAYM-16873 — Field-specific error messages (3.3.3 AA) (~30 min)

**Audit text:** *"When users submit the Payment form empty, a generic, non-descriptive error message 'Required field' is displayed under the input fields."* Expected: *"error messages should be descriptive and, if possible, include a suggested fix."*

### TC-3.1 Required-field errors on empty submit

Preconditions: form rendered, all fields empty, English.

1. Without typing anything, click the submit/pay button (PBL/BE). On surface A use the demo's submit button.
2. **Expected — each card field shows its specific message** (exact strings):
   - Card number → `Enter a valid card number`
   - Expiration → `Enter a valid expiration date (MM/YY)`
   - CVV/CVC → `Enter the 3 or 4 digit security code from your card`
   - Cardholder name → `Enter the cardholder name as it appears on the card`
3. **Expected — non-card fields show field-specific messages:** First Name `Enter your first name`, Last Name `Enter your last name`, billing fields name the missed field (e.g., `Enter your street address`, `Select your country`, `Enter your city`). Email may show `Invalid email` instead if a value was entered — pre-existing.
4. FAIL if any field shows the generic `Required field`, shows a raw key (e.g., `cardNumberInvalid`, `firstNameRequired`), or shows the old hardcoded `This is required`.

### TC-3.2 Invalid-value errors

1. Card number: type `4111` → blur (click elsewhere). Expected: `Enter a valid card number`.
2. Card number: type `4111 1111 1111 1112` (Luhn fail) → blur. Expected: `Enter a valid card number`.
3. Expiration: type `01/20` → blur. Expected: `Enter a valid expiration date (MM/YY)`.
4. CVV: type `1` → blur. Expected: the CVV-specific message.
5. Fix the values (valid card / future date / `123`) → errors clear.

### TC-3.3 Errors are announced by VoiceOver

1. `Cmd+F5`. Trigger the card-number error per TC-3.1 or TC-3.2.
2. Tab away from and back into the card number field.
3. **Expected utterance** (order may vary slightly by browser): label + "(required)" + invalid-state + the error text, e.g.
   > "Card Number (required), invalid data, edit text — Enter a valid card number"
4. The key assertion: the **specific suggestion text is spoken**, not just "invalid data". Chakra wires this via `aria-describedby` from `FormErrorMessage`; verify in DevTools → Accessibility pane → "Described by" points at the error node if speech is ambiguous.
5. Capture evidence: `VO+Shift+C` caption panel + screenshot.

### TC-3.4 Gateway matrix

Repeat TC-3.1 and TC-3.2 once per gateway type:

| Gateway | Controls exercised | Where errors originate |
|---|---|---|
| Tokenex property | `TokenexIFrameControl` (PT) | iframe `error`/`validate` events → `getRequiredErrorMessage`/`getInvalidErrorMessage` |
| Stripe property | `StripeElementControl` (PT) / `StripeCreditCardInputControl` (sdk) | element validator → `getRequiredErrorMessage` |

Record the gateway per surface in the results log. Both must show the same user-facing strings.

---

## 4. PAYM-16874 — Required-fields instruction (3.3.2 A) (~25 min)

**Audit text:** *"Although an asterisk * is provided for the mandatory fields, the instruction stating the meaning of the asterisk is not provided."*

### TC-4.1 Visible instruction text

1. Render the form (English, no errors).
2. **Expected:** the exact text `Fields marked with * are required` appears at the **top of the form, before the first section/input**, as normal visible text.
3. DOM check (DevTools → Elements, `Cmd+F` in the panel): search `RequiredFieldsNote` (surface A) — a `<p class="RequiredFieldsNote">` (Chakra `Text`); on sdk surfaces search for the string itself.
4. Required fields still show `*` appended to their visible labels (Chakra `isRequired` marker).
5. Zoom to 200% (`Cmd` + `+` four times): note remains visible, wraps normally, is not clipped or overlapped. Reset with `Cmd+0`.

### TC-4.2 Note is in the reading order

1. VoiceOver on. Place the VO cursor above the form, then `VO+Right` repeatedly.
2. **Expected:** the note is announced **after** the form/section heading but **before** the first form control. This proves it precedes the fields in DOM order, not just visually.

### TC-4.3 Iframe card fields announce "(required)"

Background: the real card inputs live in **cross-origin iframes** (Tokenex/TokenEx PCI iframe; Stripe Elements). `aria-required` on our wrapper can't reach the input inside the iframe, so the fix appends visually-hidden `(required)` to the **label** — the only channel guaranteed to reach AT.

1. VoiceOver on. Tab to the card number field.
2. **Expected utterance includes:** "Card Number (required)". Repeat for expiration and CVV.
3. Repeat on both gateway types (the code paths differ — TC-3.4 table).
4. **CVV conditional (Tokenex only):** on a property configured with `useCVV: false`, the CVV label must NOT include "(required)". If no such property is available, mark N/A with a note.
5. **Visual check:** "(required)" must NOT be visible on screen. If you can see it next to the label, the `VisuallyHidden` wrapper regressed. (Chakra visually-hidden = 1px clipped span, still in the a11y tree.)
6. No-screen-reader confirmation: DevTools → Elements → select the field's `<label>` → Accessibility pane → **Computed name** must include "(required)"; the span itself renders with the clip/1px styles.
7. Non-iframe required fields (name, email…) should NOT have the hidden suffix — they use native `aria-required` via Chakra; check one in the Accessibility pane (`Required: true`).

---

## 5. PAYM-16875 — Form grouping (1.3.1 A) (~30 min)

**Audit text:** *"The input fields in the Payment section are not grouped into a single form."* Expected: *"Form contents should be grouped in a form, and their labels should be announced on the first interactive element within the form."*

### TC-5.1 DOM structure (fastest, do first)

> **Implementation note (updated):** the wrapper is a `role="form"` ARIA landmark on a `<div>`, **not** a native `<form>` element. A native form was the original approach but was replaced because host pages (Booking Engine) embed the SDK inside their own `<form>`, and nested forms are invalid HTML. `role="form"` + `aria-label` exposes the identical form landmark to assistive tech. If you see a real `<form novalidate>` you are running a stale build.

DevTools → Elements on the rendered form. Verify this shape (payment-tokenization; sdk analogous):

```html
<div role="form" aria-label="Payment form" class="<paytok scope class>">
  <p class="RequiredFieldsNote">Fields marked with * are required</p>
  <fieldset class="ContactFieldsSection FieldsSection">
    <legend class="FieldsSectionHeading">Contact information</legend>
    …contact inputs…
  </fieldset>
  <fieldset class="CardFieldsSection FieldsSection">
    <legend class="FieldsSectionHeading">Payment details</legend>
    …card number / expiry / cvv / cardholder…
  </fieldset>
  <fieldset class="BillingFieldsSection FieldsSection">   <!-- if billing configured -->
    <legend class="FieldsSectionHeading">Billing Address Details</legend>
    …billing inputs…
  </fieldset>
</div>
```

Checks:

1. Wrapper element has `role="form"` and `aria-label="Payment form"` (translated per locale — `t('paymentFormLabel')`). There must be **no** SDK-rendered `<form>` element; on surfaces B/C the only `<form>` in the ancestor chain (if any) belongs to the host page, and the SDK landmark must not sit inside another `role="form"`/`<form>` **that the SDK itself rendered**.
2. Each configured section is a real `<fieldset>`; the heading is a real `<legend>` (rendered from `<Heading as="legend">`). Sections not enabled by the property config are simply absent — that's fine.
3. On the sdk form (`CreditCardForm`, surfaces B/C) the legends carry class `section-heading` and the same three titles: **Contact information**, **Payment details**, **Billing Address Details**.
4. **Visual regression:** fieldsets are styled border-less/flush (`border:0; padding:0; margin:0`). Layout must look pixel-identical to production — any new boxes, indentation, or gaps = FAIL. Legends must still *look* like the previous section headings (legend elements have quirky default styling; the `Heading as="legend"` combo should neutralize it — confirm visually at 100% and 200% zoom).

### TC-5.2 Group announced by screen reader

1. VoiceOver on. Tab into the **first field of each section**.
2. **Expected:** entering a fieldset announces the legend as group context, e.g.
   > "Contact information, group — First name, required, edit text"
   and for the card section:
   > "Payment details, group — Card Number (required)…"
3. The group name is announced **once on entry**, not on every field — that's correct native fieldset behavior.
4. Rotor check: `VO+U` → Form Controls → all payment fields are listed; nothing floats outside the form.
5. Landmark check: `VO+U` → Landmarks → a **"Payment form"** form landmark is listed (this is the `role="form"` + `aria-label` wrapper). On surfaces B/C it appears alongside the host page's own landmarks.

### TC-5.3 Submission behavior unchanged (regression-critical)

The wrapper is a `role="form"` landmark on a `<div>` — there is no SDK-rendered `<form>` element, so native browser form submission and validation cannot fire from the SDK's own markup. Submission remains imperative (`submit()`/`validate()` via ref). What still needs checking is that keyboard interaction doesn't trigger the **host page's** form (surfaces B/C embed the SDK inside their own `<form>`).

1. With fields empty, click into any SDK text input and press `Enter`.
2. **Expected:** NO native browser validation bubble ("Please fill out this field"), NO page reload/navigation, no URL change, no premature host-page submit. The SDK's inline errors are the only validation UI.
3. On surface A, click the demo's submit → tokenization proceeds normally (watch DevTools → Network for the tokenize/payment call; the demo also logs via its `onTokenize`/`onError` handlers to the console).
4. On surfaces B/C, complete TC-9.1 (happy path) — that is the authoritative check that the wrapper didn't break submission.

---

## 6. PAYM-16880 — Radio focus order (2.4.3 A) (~20 min)

**Audit text:** *"The radio button such as 'Credit Card' receives keyboard focus twice."* Expected: *"Interactive content should only receive keyboard focus once."*

Applies where the **payment-method accordion** renders — a property with 2+ payment methods (e.g., credit card + PayPal/bank/OXXO). Surfaces B/C only (the PT demo has no method selector → mark A as N/A). If your staging property shows only one method, switch to a multi-method property before running this.

### TC-6.1 One tab stop per method row

1. Click the browser address bar (known focus start), then Tab into the page until focus reaches the payment-method list.
2. Tab slowly through the list, watching the focus ring.
3. **Expected:** each payment-method row = exactly **one** tab stop (the accordion button/row). The inner radio circle never shows its own focus ring as a second stop.
4. Shift+Tab back through — same single stop in reverse.
5. FAIL if any row takes two presses of Tab to leave, or the radio visibly receives separate focus.

### TC-6.2 Screen reader parity

1. VoiceOver on. Tab through the method list.
2. **Expected:** each row announced **once** (as the accordion button). No second announcement like "Credit Card, radio button" following the row.
3. `VO+U` rotor → Form Controls: the method radios should NOT be listed (they're `aria-hidden`); the accordion buttons are the interactive entries.

### TC-6.3 Selection still works (both input modes)

1. Keyboard: focus a collapsed method row, press `Enter` (and again with `Space`). **Expected:** accordion expands, the row's radio dot fills in (it remains the visual state indicator), previously selected method collapses.
2. Mouse: click a different method row — including clicking **directly on the radio circle itself**. **Expected:** selection/expansion works identically (the click is handled by the surrounding `AccordionButton`).
3. The selected method's form fields render below and are reachable with Tab in logical order.

### TC-6.4 DOM confirmation

DevTools → Elements → find the radio `<input type="radio">` inside a method row (`.TabButton`):

- `tabindex="-1"` ✔
- `aria-hidden="true"` ✔

---

## 7. Spanish localization pass (~25 min)

How to get Spanish on each surface:

| Surface | Method |
|---|---|
| A (PT demo) | Edit `packages/payment-tokenization/demo/App.tsx` (~line 190): `lang="en"` → `lang="es"`. Hot-reloads. **Revert afterwards — do not commit.** |
| B (PBL) | PBL detects language from the **browser locale** (`navigator.languages[0]`), not a URL param. Easiest: launch an isolated Chrome with `open -na "Google Chrome" --args --lang=es --user-data-dir=/tmp/chrome-es`. Alternative: chrome://settings/languages → move "Español" to top → relaunch. |
| C (Booking Engine) | Use the `/es/` URL variant: `https://…/es/reservation/<code>/payment`. |

Checks (compare against the strings table at the top — copy/paste, don't eyeball accents):

1. Required note: `Los campos marcados con * son obligatorios`.
2. VoiceOver label suffix on card fields: "(obligatorio)". (VoiceOver will read it with English TTS voice unless the page sets `lang` — pronunciation doesn't matter; the string does.)
3. Trigger TC-3.1/3.2 errors → Spanish messages:
   - `Introduzca un número de tarjeta válido`
   - `Introduzca una fecha de vencimiento válida (MM/AA)` — note **MM/AA**, not MM/YY
   - `Introduzca el código de seguridad de 3 o 4 dígitos de su tarjeta`
   - `Introduzca el nombre del titular tal como aparece en la tarjeta`
4. Regression fix included in this branch (payment-tokenization only): generic errors previously showed English in Spanish mode — now `invalidField` → `Entrada no válida`, `invalidDate` → `Fecha no válida`. Verify on a non-card field.
5. Section legends render in Spanish (pre-existing translations for `contactInformation` / `paymentDetails` / `billingAddressDetails`).
6. FAIL if anything renders as a raw key (`requiredFieldsNote`) or falls back to English.

---

## 8. Automated a11y scan (~15 min)

1. On each surface (English, form fully rendered, no error state), run **axe DevTools → Full page scan**. Fallback: Lighthouse → Accessibility only.
2. **Expected clean** on the payment form for these axe rules:
   - `label` / `label-title-only` (every field has an accessible name)
   - `fieldset-legend` / `group-labeledby` (groups named)
   - `tabindex` (no positive tabindex; hidden radio's `-1` is fine)
   - `aria-hidden-focus` (the radio is `aria-hidden` **and** `tabindex="-1"` — if this rule fires on the radio, the tabindex was lost)
   - `duplicate-id-aria` on the new error/description wiring
3. **Before/after comparison (recommended evidence for the tickets):** run the identical scan on production or a `main` build of the same surface; export both reports. The form-related violations should disappear from the branch build. Page-level findings outside the SDK (audit #101/#102/#111 were excluded from the epic) may legitimately remain.
4. Attach exported axe reports (JSON or screenshots) to the epic.

---

## 9. Regression sweep (~30 min — must pass before PR)

### TC-9.1 Happy-path payment (release blocker)

The `role="form"` landmark wrapper around `PaymentCardForm` is the riskiest refactor in the diff. A broken submit = stop everything.

1. Surface B or C, staging, English, valid data: `4111 1111 1111 1111` / `12/28` / `123` / any cardholder name; fill required contact/billing fields.
2. Submit. **Expected:** tokenization succeeds and the payment/reservation completes exactly as on production. Watch DevTools → Network: the tokenize call fires once (no double-submit from the new form element), no 4xx from the payments API caused by the frontend.
3. Repeat once per gateway type if both are available.

### TC-9.2 Keyboard-only sweep

1. Unplug the mouse (mentally). From the top of the payment page, Tab to the submit button.
2. Focus order is visual order; every stop has a visible focus indicator; no keyboard trap entering/leaving the card iframes (Tokenex iframes historically can trap — Tab must exit the field).

### TC-9.3 Visual diff

1. Compare the branch form against production side-by-side at 100% and 200% zoom, default theme and (surface A) `LegacyMFDTheme`.
2. Fieldset/legend/note additions must not shift spacing, borders, or heading typography.

### TC-9.4 Both gateways render

Tokenex and Stripe forms mount, fields accept input, card-brand icon updates as you type a Visa/MC number (the `CardBrandIcon` logic was adjacent to changed code in `TokenexIFrameControl`).

---

## 10. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| PT demo won't start: `EACCES 0.0.0.0:80` | Port 80 is privileged/taken — change `port` in `demo/webpack.demo.js` locally |
| PBL shows cert warning | Expected (`pluginBasicSsl` self-signed) — proceed via Advanced |
| BE doesn't reflect branch changes | Stale bundle — search Sources for `RequiredFieldsNote`; re-run `./psw beng`, hard reload (`Cmd+Shift+R`). Check the yalc link: `cat ../bookingengine_front/package.json \| grep payment-sdk` should show a `file:.yalc/...` path |
| `npm test` fails on `payment-element-webcomponent` with "Executable doesn't exist … chromium" | `npx playwright install chromium` once |
| `npm test` fails instantly with `EPERM mkdir /private/tmp/jest_*` | Sandboxed shell — run from a normal terminal |
| VoiceOver reads too much/too little | Reset verbosity to defaults in VoiceOver Utility; use the caption panel (`VO+Shift+C`) to capture exact output |
| Spanish shows English | Surface B reads browser locale, not URL — use the `--lang=es` Chrome profile method |

## 11. Effort estimate & suggested order

| Phase | Time |
|---|---|
| 0–1 Setup + automated | 25 min |
| Surface A: sections 3, 4, 5 (+7 lang edit) | 60 min |
| Surface B: sections 3–6 spot-check + 7 + 9 | 45 min |
| Surface C (audited): full 3–6 + 8 + 9.1 | 60 min |
| Evidence collation + results log | 20 min |

Suggested order: A first (fastest loop, catches package bugs), then C (authoritative), then B (spot-check + happy path).

## 12. Results log

Record pass/fail + tester + date per cell. `N/A` needs a one-line reason.

| Case | A: PT demo | B: PBL | C: Booking Engine | Notes |
|---|---|---|---|---|
| TC-3.1 Required errors | PASS 2026-07-07 (auto — card fields only) | | | A: all 4 card-specific strings exact. Non-card fields now also have specific messages — needs retest |
| TC-3.2 Invalid errors | PASS 2026-07-07 (auto) | | | A (Stripe path): invalid values show Stripe-native descriptive messages ("Your card number is invalid." / "…is incomplete." / "…expiration year is in the past.") by design — `event.error.message` takes precedence; mapped strings cover required/empty. Fixing values clears all errors. Mapped invalid strings apply on Tokenex path (blocked on A, see TC-3.4) |
| TC-3.3 SR announces errors | DOM-PROXY PASS 2026-07-07 | | | A: native fields (cardholderName, billing) have `aria-invalid="true"` + `aria-describedby` → specific error text. Stripe iframe fields cannot receive aria wiring (cross-origin); error node rendered adjacent + label channel per design. VoiceOver pass still required |
| TC-3.4 Gateway matrix | PARTIAL 2026-07-07 | | | gateways used: A = Stripe (prop 335459) only. Tokenex/Dlocal (prop 923344) BLOCKED: `tokenex/authentication_key` returns 401 — demo's hardcoded staging apiToken expired (Oct 2024); fallback `/payment/PaymentElement/v2/settings` 404 on demo. Needs fresh staging token |
| TC-4.1 Visible note | PASS 2026-07-07 (auto) | | | A: `<p class="RequiredFieldsNote">Fields marked with * are required` visible at top; still visible/unclipped at 200% zoom (CSS-zoom emulated) |
| TC-4.2 Reading order | DOM-PROXY PASS 2026-07-07 | | | A: note precedes first form control in DOM order (`compareDocumentPosition`) |
| TC-4.3 Iframe "(required)" | DOM-PROXY PASS 2026-07-07 | | | A: hidden `(required)` span (clip rect(0,0,0,0)/1px) present on exactly Card Number / Expire / CVV labels; absent on non-iframe fields; not visible on screen (screenshot). VO announcement check pending |
| TC-5.1 form/fieldset/legend DOM | STALE — retest | | | 2026-07-07 auto run passed against the earlier native-`<form novalidate>` implementation; commit `d7d6f6e7` replaced it with the `role="form"` landmark, so this result no longer reflects the branch. Re-run against updated TC-5.1 (expect `div[role="form"][aria-label="Payment form"]`) |
| TC-5.2 Group announced | | | | |
| TC-5.3 Submission behavior unchanged | STALE — retest | | | 2026-07-07 auto run verified `noValidate === true` on the old native form; that element no longer exists. Enter-key/no-reload and happy-path submit behavior (Stripe `tok_…` returned) likely still hold but must be re-verified against updated TC-5.3 |
| TC-6.1 Single tab stop | N/A (no selector) | | | multi-method property: |
| TC-6.2 SR parity | N/A | | | |
| TC-6.3 Selection works | N/A | | | |
| TC-6.4 DOM attrs | N/A | | | |
| 7 Spanish | | | | |
| 8 axe scan | | | | reports attached: |
| TC-9.1 Happy-path payment | | | | |
| TC-9.2 Keyboard sweep | | | | |
| TC-9.3 Visual diff | | | | |
| TC-9.4 Both gateways | | | | |

**Surface A run notes (2026-07-07, automated via PinchTab):** demo needed three local-only tweaks to run — (1) `webpack.demo.js` `port: 80, host: 'cloudbeds-local.com'` → `8090`/`localhost` (no hosts entry on machine); (2) proxy `onProxyReq` stripping the `Authorization` header, because the hardcoded demo `apiToken` (demo/App.tsx) expired in Oct 2024 and causes 401 on the property config call (the endpoint works unauthenticated); (3) `localStorage.__paym_sdk_api_url = 'http://localhost:8090'` so `env: 'local'` routes through the dev-server proxy instead of unresolvable `api.cloudbeds-local.com`. File edits reverted after the run; the localStorage key persists only in the PinchTab headless profile (scoped to `localhost:8090`, harmless). `tokenex/authentication_key` genuinely requires auth, so the Tokenex/Dlocal path (prop 923344) is untestable on Surface A until the demo token is refreshed. Evidence: `docs/tickets/paym/evidence/paym-16872/`.

**Failure handling:** screenshot (or VoiceOver caption transcript) + DOM snippet, attached to the corresponding **child ticket** (16873/16874/16875/16880), not the epic. Anything that looks like the "Learn More" findings goes to 16876–16879 as pre-existing.
