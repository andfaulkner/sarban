# PAYM-16872 — WCAG Series: Manual Test Plan (All 8 Tickets, No Automation)

**Date:** 2026-07-10
**Epic:** [PAYM-16872](https://cloudbeds.atlassian.net/browse/PAYM-16872) — WCAG Legal Compliance Issues
**Deadline:** July 22, 2026
**Companion to:** [full-series click-by-click plan](./paym-16872-wcag-full-series-test-plan.md) (v4) — that document carries DevTools console snippets, axe scans, build/dev-server setup detail, and troubleshooting. This document is the **manual-only execution track**: every step here is performed and witnessed by a human tester with a physical keyboard, a mouse, macOS VoiceOver, and their eyes.

## Ground rules

1. **No automation, no prefills.** Prior automated results (the 2026-07-07 headless run) count for nothing here — every test case below starts blank and must be executed by a named human. Do not copy results forward.
2. **No console snippets, no axe scans.** Where the full plan uses a console snippet as a proxy, this plan substitutes a human-observable check (keyboard behavior, VoiceOver utterance, visual inspection). A small number of checks have no behavioral equivalent (e.g., an attribute value); those use **manual DevTools Elements-panel inspection** — right-click → Inspect, read the attribute with your eyes. They are marked **[DevTools]** and are the only tool-assisted steps in this plan.
3. **Evidence for every assertion.** VoiceOver assertions → caption-panel screenshot (`VO+Shift+C` panel, capture with `Cmd+Shift+4`). Keyboard assertions → focus-ring screenshot or a short recording (`Cmd+Shift+5`). Save to `docs/tickets/paym/evidence/paym-16872/`, filenames `<ticket>-<tc>-<short>.png/.mov`. Record tester, date, surface, property ID, browser + macOS version with every result.
4. **A finding from a manual expert audit closes only on evidence of equivalent strength** — a human witnessing real keyboard input and real screen-reader output.
5. Chrome is the primary browser (matches the audit). If a VoiceOver announcement seems missing in Chrome, cross-check in Safari before logging a FAIL — Chrome/VO is occasionally flaky.
6. On any FAIL: capture evidence, move the child ticket to In Progress, and follow the retest protocol in the full plan §18b. Failures threatening July 22 go to Marcos/Farrah in #payments_devs.

## Tickets under test

| Ticket | Finding | WCAG | Fix vehicle | Tested in session |
|---|---|---|---|---|
| [PAYM-16873](https://cloudbeds.atlassian.net/browse/PAYM-16873) | #103 Generic error messages | 3.3.3 (AA) | SDK PR #464 | M2, M3, M4 |
| [PAYM-16874](https://cloudbeds.atlassian.net/browse/PAYM-16874) | #104 No mandatory-fields instruction | 3.3.2 (A) | SDK PR #464 | M2, M3, M4 |
| [PAYM-16875](https://cloudbeds.atlassian.net/browse/PAYM-16875) | #105 Missing form grouping | 1.3.1 (A) | SDK PR #464 | M2, M3 |
| [PAYM-16876](https://cloudbeds.atlassian.net/browse/PAYM-16876) | #106 Learn More not keyboard operable | 2.1.1 (A) | BENG-4058 (live on stage) | M1 |
| [PAYM-16877](https://cloudbeds.atlassian.net/browse/PAYM-16877) | #107 Non-descriptive link text | 2.4.4 (A) | BENG-4058 | M1 |
| [PAYM-16878](https://cloudbeds.atlassian.net/browse/PAYM-16878) | #108 Dialog announcement/focus | 4.1.2 (A) | BEng PR #1594 | M1 (phase 1), M5 (phase 2) |
| [PAYM-16879](https://cloudbeds.atlassian.net/browse/PAYM-16879) | #109 Identical link text | 2.4.4 (A) | BENG-4058 | M1 |
| [PAYM-16880](https://cloudbeds.atlassian.net/browse/PAYM-16880) | #110 Radio focused twice | 2.4.3 (A) | SDK PR #464 | M3 (or M4) |

## Environment preconditions (set up before testing — not test steps)

Sessions M2–M4 exercise **unmerged SDK fixes (PR #464)** and therefore need branch builds. Have a developer prepare them per the full plan (section references below); the tester then works purely in the browser.

| Session | Environment | Setup reference | Tester's readiness check (visual, no console) |
|---|---|---|---|
| M1 | Staging Booking Engine — nothing to build (BENG-4058 is live) | — | Page loads at `https://hotels.cloudbeds-stage.com/reservation/QuHmMz` |
| M2 | payment-tokenization demo on the branch, `http://localhost:8090/` | Full plan S2.0 | Demo page shows property radios; after picking `Property 335459 (Stripe)` the form renders **with the note "Fields marked with * are required"** (the note itself proves the branch build — it does not exist on released builds). A red "Compiled with problems" overlay is expected — dismiss with ✕. |
| M3 | Booking Engine dev server with the branch SDK yalc-linked, `http://localhost:3001` | Full plan S3.0 | On the payment step, the note "Fields marked with * are required" is visible above the form |
| M4 | Pay By Link local build, `https://localhost:3000` (self-signed cert → Advanced → Proceed) + a live PBL link | Full plan S4 steps 1–2 | Same visible-note check |
| M5 | Staging/production **after** PR #464 and #1594 are merged, released, and consumer bumps deployed | Full plan S5.0 | Note visible on the **staging** BE payment page (no local server) |

**Staging login:** open `https://hotels.cloudbeds-stage.com` first; if redirected to login, sign in before trusting any result.

## Reference data

### Exact expected strings — copy/paste when comparing, don't eyeball accents

| Field / element | English | Spanish |
|---|---|---|
| Required-fields note | `Fields marked with * are required` | `Los campos marcados con * son obligatorios` |
| Hidden label suffix | `(required)` | `(obligatorio)` |
| Card number error | `Enter a valid card number` | `Introduzca un número de tarjeta válido` |
| Expiration error | `Enter a valid expiration date (MM/YY)` | `Introduzca una fecha de vencimiento válida (MM/AA)` |
| CVV error | `Enter the 3 or 4 digit security code from your card` | `Introduzca el código de seguridad de 3 o 4 dígitos de su tarjeta` |
| Cardholder error | `Enter the cardholder name as it appears on the card` | `Introduzca el nombre del titular tal como aparece en la tarjeta` |
| First Name error | `Enter your first name` | `Introduzca su nombre` |
| Last Name error | `Enter your last name` | `Introduzca su apellido` |
| Street Address error | `Enter your street address` | `Introduzca su dirección` |
| Country error | `Select your country` | `Seleccione su país` |
| State / Region error | `Enter your state or region` | `Introduzca su estado o región` |
| City error | `Enter your city` | `Introduzca su ciudad` |
| ZIP / Postal Code error | `Enter your ZIP or postal code` | `Introduzca su código postal` |
| Billing Email error | `Enter a valid billing email address` | `Introduzca una dirección de correo electrónico de facturación válida` |

**Section legends differ by surface (false-FAIL trap):** English is identical everywhere (`Contact information` · `Payment details` · `Billing Address Details`; the demo has no Contact section — expected). Spanish diverges:

| Surface | Spanish legends |
|---|---|
| A (demo) | Información de contacto · **Detalles del pago** · **Dirección de facturación** |
| C (Booking Engine) | Información de contacto · **Datos de pago** · **Detalles de la dirección de facturación** |

**Learn More / Read More accessible names (Booking Engine):**

| Control | Visible text | Expected accessible name |
|---|---|---|
| Secure-payment Learn More | `Learn more` | `Learn more about secure payment` |
| PropertyInfo description Read More | `Read More` | `Read More about the property` |
| PropertyInfo T&C Read More | `Read More` | `Read More about the terms and conditions` |
| Learn More dialog | — | `Secure Online Payment` |

**Asterisk color (16874-TC4):** fixed color is `rgb(182, 65, 73)` (#B64149). Failing pre-fix colors: `rgb(229, 62, 62)` (#E53E3E) and `rgb(243, 86, 93)` (#F3565D). ⚠ The fix does **not** reach the Booking Engine or GX (their themes replace the SDK default) — expected results differ per surface; see the TC.

### Test data

| Purpose | Value |
|---|---|
| Valid card | `4111 1111 1111 1111` (Stripe + Tokenex) or `4242 4242 4242 4242` (Stripe) |
| Invalid card (Luhn fail) | `4111 1111 1111 1112` |
| Too-short card | `4111` |
| Valid / past expiry | `12/28` / `01/20` |
| Valid / invalid CVV | `123` / `1` |
| Cardholder name | `Test Tester` |
| Contact/billing filler | `John Doe`, `john.doe@example.com`, `123 Main St`, `Los Angeles`, `90001`, `US`, `California` |
| Guest-details phone (required on BE) | `2135550100` |
| 177070 custom field "TEST CFN - no invoice" (required) | any text, e.g. `test` |

### Properties

| Property | Gateway | Used for |
|---|---|---|
| **177070** "Home sweet home" | Stripe/CBPay | M1 + M3; multi-method (renders **5** method rows at $50+) |
| **335459** "Alona TEST onboarding US" | Stripe/CBPay | M2 demo |
| **923344** "Vanilla Villas dLocal" | DLocal/Tokenex | Tokenex error-message path; CVV-optional case |
| **8950738579357740** "Lemon Lodge" | DLocal/Tokenex, CVV required | CVV-required case (via PBL) |
| **176970** "Godzilla Drunk" | Adyen/CBPay | Adyen path (M4) — needs a reservation created manually in MFD first |
| Prod vehicle behind `hotels.cloudbeds.com/en/reservation/5yRMlr` | — | M5 prod smoke — confirm choice with Marcos/Farrah; **read-only, never submit** |

### VoiceOver quick reference

| Action | Keys |
|---|---|
| Toggle VoiceOver | `Cmd+F5` (or triple-press Touch ID) |
| VO modifier | `Ctrl+Option` (written "VO") |
| Read next / previous | `VO+Right` / `VO+Left` |
| Rotor | `VO+U`; `←`/`→` switches list (Form Controls / Buttons / Links / Headings); `↑`/`↓` moves; `Esc` closes |
| Activate item | `VO+Space` |
| **Caption panel (evidence!)** | `VO+Shift+C`, then screenshot every asserted utterance |

Before starting: VoiceOver Utility → Verbosity → defaults.

---

# SESSION M1 — Staging Booking Engine: Learn More group (16876, 16877, 16878 phase 1, 16879) — ~45 min, no build

### M1.1 Reach the Booking Engine checkout (flow verified live 2026-07-10 — follow exactly)

1. Navigate to `https://hotels.cloudbeds-stage.com/reservation/QuHmMz` (property 177070). This landing page has **no sidebar and no "Learn more"** — you must progress through the flow first.
2. Pick any future check-in/check-out one night apart → **Search**.
3. On "Choose your room", click **Add** on **"Deluxe Queen / Flexible 4 Day" ($59.96)** — the popover opens → **Confirm**. ⚠ Do NOT use "Only boys" ($35.27 — below PayPal's $50 minimum; it would hide the PayPal row needed for 16880). The **Reservation Summary sidebar with the underlined "Learn more" appears now**, on this page, and persists through checkout. Click **Book Now**.
4. Guest details ("Add Guests") — three easy-to-miss required items:
   - Standard fields with the test-data filler; **phone is required** (`2135550100`).
   - **"TEST CFN - no invoice"** under Additional Information — enter any text.
   - **"Add extra flexibility"** (Cancel-for-Any-Reason widget in an embedded frame) — choose **"No thanks, I don't want to add this option"**. Note: this widget is an extra Tab stop for the keyboard sweep later.
   - Click **Continue**.
5. **T&C modal on the payment step:** it auto-opens. **Do NOT close it with X or Esc** (that navigates back). Tick **"I have read and agreed to Terms and Conditions"**, then click **"Confirm & Complete Booking"** in the modal. Despite the label, **this creates no booking** (witnessed live 2026-07-10) — the modal closes, the payment page stays open and fully testable.
6. Payment page reality check: 177070 renders **five** payment-method rows (Credit Card, PayPal, Bank Transfer, Apple Pay, Google Pay) — expect 5, not 2, wherever this plan mentions method rows.

### M1.2 — 16876-TC1 — Tab reachability (~2 min) -- learn more

1. Click Chrome's address bar (normalizes focus), then press `Tab` slowly (~1/sec) into the page.
2. **Expected:** the focus ring lands on the underlined "Learn more" in the sidebar — visibly outlined.
3. `Shift+Tab` once, then `Tab` again — focus returns symmetrically.
4. **FAIL if** "Learn more" is never reached, or is focused with no visible indicator.
5. 📸 `16876-TC1-focus-ring.png`.

### M1.3 — 16876-TC2 — Enter and Space activate (the core reopened gap) (~2 min)

1. Focus "Learn more", press `Enter`. **Expected:** a modal opens — heading **"Secure Online Payment"**, PCI/SSL content, an X close button.
2. `Esc` to close. Re-focus. Press `Space`. **Expected:** opens again.
3. **FAIL if** either key does nothing, or `Space` scrolls the page instead.
4. 📸 recording `16876-TC2-enter-space.mov` (or per-key screenshots).

### M1.4 — 16876-TC3 + 16877-TC1/TC2 — VoiceOver role, name, out-of-context (~5 min)

1. Close any dialogs. `Cmd+F5` (VO on), `VO+Shift+C` (caption panel).
2. Address bar → `Tab` to "Learn more".
3. **Expected utterance:** *"Learn more about secure payment, button"* — descriptive name (16877-TC1) AND button role (16876-TC3). 📸 `16877-TC1-vo-name-role.png`.
4. `VO+Space` → the dialog opens (third activation path). `Esc`.
5. Rotor check (16877-TC2): `VO+U` → arrow to the **Buttons** list → an entry reads "Learn more about secure payment" (under Buttons, not Links). On the **payment page** this entry may legitimately appear **twice** (see M1.6). 📸 `16877-TC2-rotor-buttons.png`.

### M1.4b — 16877 locale observation (~3 min) — OBSERVE, does not block

1. Open the same checkout with the Spanish URL prefix: `https://hotels.cloudbeds-stage.com/es/reservation/QuHmMz` and progress to any step showing the sidebar (guest details is enough — no T&C modal there).
2. Look at the sidebar control: visible text is Spanish (`Más información`). Turn VO on and Tab to it: **the accessible name is expected to be English** — *"Learn more about secure payment"* — because the aria-label key exists in only 3 of 34 BE locales.
3. **Disposition:** this does NOT block closing 16877 (the audit was English). Record the observation on the ticket and file a follow-up to sync the three aria-label keys to all locales before AudioEye re-verification.

### M1.5 — 16878 phase 1 (TC1–TC3) — Dialog focus behavior (~6 min)

VoiceOver on, caption panel visible. Run on the payment page (T&C agreed) or guest details — same component.

1. **TC1/TC2 — focus and announcement:** focus "Learn more", press `Enter`. **Expected:** VO announces both name and role — the utterance includes **"Secure Online Payment"** and **"dialog"**; the visible focus ring is **inside** the dialog (on the Close button); focus did NOT jump to the top of the page. 📸 `16878-TC2-vo-dialog.png`.
2. **Focus lock, both directions:** press `Tab` 3–5× — focus cycles inside the dialog only, wrapping from last element to first. Then put focus on the dialog's FIRST focusable element (Close) and press `Shift+Tab` repeatedly — **Expected:** focus wraps backward to the dialog's last element and keeps cycling inside. **FAIL if** reverse tabbing escapes to the page behind, or focus vanishes.
3. `VO+Right` a few times — VoiceOver reads the dialog content (PCI/SSL text), not the page behind it.
4. **TC3 — Escape + focus return:** press `Esc` → the dialog closes AND the focus ring returns to the "Learn more" trigger; VO re-announces it. 📸 `16878-TC3-focus-return.png`. Re-open with `Enter`, close by pressing `Enter` on the Close button — same focus return expected.

> Note: 16878's code fix (PR #1594, `aria-haspopup`) is **not yet on staging**. Do not expect any "popup/dialog hint" in the utterance when focusing "Learn more" — that is phase 2 (M5.4). Phase 1 only witnesses the dialog behavior above.

### M1.6 — 16879-TC1 — "Learn more" instances sweep (~8 min)

**The expected count on the payment page is TWO, not one** — one in the Reservation Summary sidebar, and a second below the card fields once the Card method section is expanded. Identical text opening the **same** dialog is compliant under WCAG 2.4.4; the audit's complaint was identical text to **different** destinations.

1. On the payment step, click the **Credit Card** method row so the card form expands.
2. Visually sweep the entire page top to bottom — header, every method section (expand each), rate/total details, sidebar, property-info section, footer, tooltips (hover the shield icon), and the T&C modal content (re-open via the T&C link if present). Note every control whose visible text contains "Learn more". **Expected: exactly two**, both styled as the underlined secure-payment control.
3. Tab to each of the two instances and press `Enter`: **both must open the same "Secure Online Payment" dialog.**
4. Also sweep the room-list and guest-details steps (browser Back): room cards use "View details …" and guest page "More information" — both distinct, OK.
5. **Disposition:** two instances, same dialog → PASS. A third instance, or ANY "Learn more" opening a different destination → FAIL under 16879. "Learn more" on non-checkout pages → out of epic scope; flag on the ticket.
6. 📸 full-page screenshot (DevTools `Cmd+Shift+P` → "Capture full size screenshot") → `16879-TC1-payment-sweep.png`.

### M1.7 — 16879-TC2 — "Read More" distinct accessible names — the ticket's actual code fix (~5 min)

> ⚠ **Data precondition (verified 2026-07-10): 177070 currently renders NO "Read More" buttons** — it has no property description over 840 characters and no property-level T&C. Before this TC can run: populate 177070's Property Details in MFD (coordinate with Marcos — it's the HTS test property), **or** run this TC on any staging property whose BE page already shows both buttons (any BE page works, not just payment).

1. On a BE page with the property-info section populated, locate the two "Read More" buttons — one after the property description, one in the Terms & Conditions block.
2. VoiceOver on → Tab to each: **Expected utterances** — *"Read More about the property, button"* and *"Read More about the terms and conditions, button"* — two distinct names.
3. Rotor `VO+U` → Buttons list: both entries appear under those distinct names; **no two identical "Read More" entries**. 📸 `16879-TC2-read-more-labels.png`.
4. Activate each with `Enter` — they open **different** modals (About vs Terms), which is exactly why distinct names are required.
5. **FAIL if** any "Read More" control is announced as bare "Read More", or two controls share an accessible name while opening different modals.

### M1.8 Wrap-up

1. `Cmd+F5` off. File evidence; fill the results log rows for 16876/77/78/79 (+ the locale observation); attach evidence to each Jira ticket.
2. If all passed: 16876, 16877, 16879 meet closure criteria (16879 requires BOTH TC1 and TC2). 16878 stays open for phase 2 (M5.4). File the M1.4b translation follow-up.

---

# SESSION M2 — Surface A: payment-tokenization demo (16873/74/75) — ~60 min

Environment per preconditions table (developer sets up; full plan S2.0). Demo page top to bottom: property radios, theme radios, then after picking a property — the heading, the form, and **Pre-fill fields / Submit / Validate** buttons. The demo has billing fields but **no Contact section (expected)**. Click **`Property 335459 (Stripe)`**; leave the theme radios untouched for step M2.1.

### M2.1 — 16874-TC1 + 16874-TC4 + 16875-TC1 — visual structure (~8 min)

1. **Note (16874-TC1):** the text `Fields marked with * are required` is visible **inside the form, above the first field**. Every required field's label shows a `*`.
2. **Asterisk color (16874-TC4) [DevTools]:** right-click a label's asterisk → Inspect → in the Styles/Computed pane read the computed `color`. **Expected on this surface: `rgb(182, 65, 73)`** (the fix). **FAIL if** `rgb(229, 62, 62)` or `rgb(243, 86, 93)`. Now click **`ModernMFDTheme`** and re-check one asterisk — expected unchanged. 📸 `16874-TC4-asterisk-surfaceA.png`.
3. **Grouping looks right (16875-TC1):** the form shows two section headings — **Payment details** and **Billing Address Details** — styled as ordinary headings, with **no new boxes, borders, or indentation** around the sections. (Their group semantics are proven by VoiceOver in M2.3 — that's the closing evidence.)
4. **Zoom:** `Cmd`+`+` ×4 (200%) — the note stays visible and wraps without truncation. 📸 `16874-TC1-zoom200.png`. `Cmd+0` to reset.

### M2.2 — 16873-TC1/TC2 — error messages (~10 min)

1. With all fields empty, click **Submit**.
2. Compare each field error against the reference strings **exactly**: Card Number `Enter a valid card number`; Expiration `Enter a valid expiration date (MM/YY)`; CVV `Enter the 3 or 4 digit security code from your card`; Cardholder `Enter the cardholder name as it appears on the card`. Non-card fields also show field-specific messages: First Name `Enter your first name`; Last Name `Enter your last name`; billing fields name the missed field (e.g., `Enter your street address`, `Select your country`).
3. Invalid values: type `4111` → Tab; `4111 1111 1111 1112` → Tab; expiry `01/20` → Tab; CVV `1` → Tab — each shows its reference string. ⚠ Stripe nuance: non-empty invalid values may show Stripe-native text ("Your card number is invalid.") — both are descriptive → PASS. The mapped strings must appear verbatim on the Tokenex path (M2.6).
4. Fix the values (`4242 4242 4242 4242`, `12/28`, `123`) → the errors clear.
5. **FAIL if** any field shows the generic `Required field`, a raw key name, or `This is required`.
6. 📸 error state screenshot per field group.

### M2.3 — 16873-TC3 + 16874-TC2/TC3 + 16875-TC2 — VoiceOver block (~15 min)

Set an error state first (empty Submit). `Cmd+F5`, `VO+Shift+C`.

1. **16874-TC2 (reading order):** click the page heading, then `VO+Right` stepwise down the page. **Expected:** *"Fields marked with * are required"* is read **before** the first form control. 📸 `16874-TC2-vo-order.png`.
2. **16875-TC2 (groups):** `Tab` into the first card field → VoiceOver announces *"Payment details, group"* **once** (not repeated on every field). `Tab` on through to the first billing field → *"Billing Address Details, group"* once. 📸 per section. (The Contact group is witnessed on Surface C — M3.2.)
3. **16874-TC3 ("(required)"):** `Tab` to Card Number → the utterance includes *"Card Number (required)"*; same for Expiration and CVV. Visually confirm "(required)" is **not** rendered on screen — it's announced only. 📸 `16874-TC3-vo-required.png`.
4. **16873-TC3 (specific error spoken):** with errors present, `Tab` away and back to Card Number → the utterance includes the label, "(required)", the invalid state, and **the full suggestion text** (`Enter a valid card number`). An utterance of just "invalid data" = FAIL. Repeat for Expiration and CVV. ⚠ Utterance shape differs between native fields and iframe fields — record both shapes. 📸 per field.
5. `Cmd+F5` off.

### M2.4 — 16875-TC3 — native validation suppressed (~3 min)

1. With fields empty, click into billing **City** and press `Enter`. **Expected:** no native browser validation bubble, no page reload, URL unchanged.
2. Full happy submit: click **Pre-fill fields**, enter card `4242 4242 4242 4242` / `12/28` / `123` → **Submit**. **Expected:** no native bubble; the demo reports success (no error banners; the form accepts the submission).

### M2.5 — Spanish pass (~10 min)

Developer flips the demo to Spanish (`lang="es"` in `demo/App.tsx`, hot-reloads; not committed).

1. Verify against the Spanish reference column: note `Los campos marcados con * son obligatorios`; empty-submit → the four Spanish card-field strings (note **MM/AA** in the expiry one); billing → `Campo obligatorio`; legends `Detalles del pago` / `Dirección de facturación` (demo values — NOT the BE's).
2. Optional VO spot-check: "(obligatorio)" suffix on card labels.
3. **FAIL if** anything renders as a raw key or falls back to English.
4. Developer reverts the edit.

### M2.6 — 16873-TC4 — Tokenex/DLocal path (if the demo token allows; otherwise run in M3/M4)

Click **`Property 923344 (Dlocal)`** (needs a fresh staging token — developer's setup):

1. Repeat M2.2. **Expected: the mapped reference strings for both required AND invalid values** — no gateway-native text on the Tokenex path.
2. Repeat M2.3 items 3–4 once (VO "(required)" + one error announcement).
3. **CVV conditional:** 923344 does not require CVV → the CVV field renders **optional**; VO does **not** say "(required)" on it.
4. **CVV-required positive case:** run a PBL on **Lemon Lodge 8950738579357740** (M4 vehicle) → VO says "(required)" on CVV there.
5. If blocked by a 401: log `N/A (expired demo token)` and run this TC on M3 or M4 instead. **This TC is a closure gate for 16873/74/75 — it must be recorded somewhere.**

---

# SESSION M3 — Surface C: Booking Engine with the branch SDK (audited surface) — ~90 min

Environment per preconditions table (developer runs full plan S3.0; BE dev server on `http://localhost:3001`). Walk the M1.1 flow on the local host (dates → Deluxe Queen → guest details incl. custom field + CFAR widget → payment; agree past the T&C modal). **Readiness check before asserting anything: the note "Fields marked with * are required" is visible on the payment form.** If absent, the branch SDK isn't linked — stop and get the environment fixed (full plan §19).

### M3.1 — Structure, note, asterisk (16875-TC1, 16874-TC1, 16874-TC4) (~8 min)

1. Repeat M2.1 items 1, 3, 4 on the BE payment form. Legends here: **Contact information · Payment details · Billing Address Details**.
2. **16874-TC4 [DevTools]:** inspect an asterisk's computed color. **Expected on this surface: FAIL — `rgb(229, 62, 62)`.** The BE passes its own theme, which *replaces* the SDK default containing the fix. Record the actual value — this feeds the pre-release one-line BE theme PR (full plan §17a). If it unexpectedly reads `rgb(182, 65, 73)`, that PR already landed — record and move on. This row is expected-FAIL; it does not block the session.

### M3.2 — Errors + VoiceOver (16873-TC1/TC2/TC3, 16874-TC2/TC3, 16875-TC2) — **these Surface-C results close the tickets** (~30 min)

1. Repeat M2.2 (the submit button here is **"Confirm & Complete Booking"**). Contact fields show field-specific messages: First Name `Enter your first name`, Last Name `Enter your last name`.
2. Repeat M2.3 in full, with one addition:
   - **16875-TC2 Contact group (first group a user enters — previously untested anywhere):** `Tab` from the note into **First name** → *"Contact information, group"* announced once with the field; `Tab` to Last name → the group is NOT repeated; `Tab` onward until *"Payment details, group"*. 📸 `16875-TC2-vo-group-contact.png`. **Surface-C evidence must include all three groups.**
3. **16875-TC4 — OBSERVE — headings rotor:** `VO+U` → **Headings** list. **Record:** "Contact information" / "Payment details" / "Billing Address Details" no longer appear as headings (they are legends now — correct grouping, but heading-jump users lose them). Confirm the page still has a usable heading outline above the form. 📸 `16875-TC4-rotor-headings.png`. Log on PAYM-16875 as a trade-off to decide with Marcos/Farrah before AudioEye re-verification.
4. Repeat M2.4 (native validation, real `Enter` in a billing field). Do **not** run the full happy submit yet — that is deliberately last (M3.5).

### M3.3 — 16880 — radio double-focus (~25 min)

Property 177070 on the branch build, amount $50+ (Deluxe Queen $59.96), T&C agreed. Expect the **five** method rows.

1. **Pre-step — OBSERVE — no-method-selected submit:** with NO method selected and VO on, activate "Confirm & Complete Booking". **Record what is announced.** Known SDK behavior: "Select your preferred payment method" turns red — a color-only cue with no announcement or focus move. An announced error = PASS; otherwise record the color-only observation (WCAG 1.4.1/4.1.3) on the **epic** as pre-existing — it does not block the children. 📸 caption + red text.
2. **TC1 — single tab stop:** address bar → `Tab` to the method list. Each of the 5 rows = exactly **one** Tab stop; the inner radio circle never gets its own focus ring. Count aloud. Two presses to leave a row = **FAIL** (the audit's finding). `Shift+Tab` back through — symmetric. 📸 recording `16880-TC1-tab-walk.mov`.
3. **TC2 — screen-reader parity + state:** VO on. Each row is announced **once** — the utterance includes the method name, "button", and the expanded/collapsed state (e.g. *"PayPal, collapsed, button"*); there is **no** trailing *"…, radio button"* second announcement. Press `Enter` on the PayPal row, then Tab back across the rows — PayPal is now *"expanded"*, Credit Card *"collapsed"*: **the selected method is still conveyed to SR users**. Rotor → Form Controls: no method radios listed. 📸 `16880-TC2-vo-expanded.png`.
4. **TC3 — selection works:** keyboard `Enter`/`Space` on rows (row expands, radio dot fills, previous row collapses); mouse-click a row **directly on the radio circle** (must still select); the selected method's fields render below and are Tab-reachable in order.
5. **TC4 [DevTools] (optional supporting evidence):** inspect one method radio input — `tabindex="-1"` and `aria-hidden="true"`; inspect a row button — `aria-expanded` present, `"true"` on exactly the selected row. The behavioral checks above are the primary evidence.

### M3.4 — Spanish + French passes (~15 min)

1. **Spanish — on the LOCAL dev host, never staging** (staging serves the released SDK — guaranteed false FAIL): open `http://localhost:3001/es/reservation/QuHmMz`, walk to payment, confirm the Spanish note `Los campos marcados con * son obligatorios` is visible (branch check), then empty-submit → **all four** Spanish card-field strings; legends per the **Surface-C column**: `Información de contacto` · `Datos de pago` · `Detalles de la dirección de facturación`.
2. **French fallback spot check:** open `http://localhost:3001/fr/reservation/QuHmMz`, walk to payment (agree past T&C). Pre-existing labels/legends and the generic billing error render in French (empty submit → a billing field shows `Champ obligatoire`); the six NEW strings (note + card errors) render as exact **English** — the SDK ships en/es only. **PASS** = graceful English fallback (record on 16873/16874 with a note to consider a follow-up). **FAIL** = any raw key visible (e.g. `cardNumberInvalid`).

### M3.5 — Cross-cutting — run in THIS order (the happy-path payment consumes the checkout) (~15 min)

1. **Keyboard-only sweep:** from page top, `Tab` all the way to the submit button. Focus order matches visual order; a visible focus ring everywhere; **no trap inside the card-field iframes** — Tab must exit each field. (The CFAR widget on guest details is an extra Tab stop — expected.)
2. **Visual diff:** compare the branch form against the production BE checkout (read-only, prod vehicle) at 100% and 200% zoom. The fieldset/legend/note additions must not shift spacing, borders, or typography.
3. **Both gateways render:** the card-brand icon updates typing `4111…` (Visa) then `5555…` (Mastercard).
4. **Happy-path payment — LAST (release blocker):** fill everything with valid test data and submit "Confirm & Complete Booking". **Expected:** the reservation confirms with no visible errors. Repeat once on a Tokenex property if available (or via the M4 PBL) — record under 16873-TC4.

---

# SESSION M4 — Surface B: Pay By Link spot-check (~40 min)

Environment per preconditions table. A ready-made Tokenex PBL exists (expires 2026-07-15): `https://pay-by-link.cloudbeds-stage.com/#/payment/tuCF11.9e3572a7-9a2b-4198-ae6f-b743579e0015` (923344, 55 THB) — for the local branch build open the same `<code>.<uuid>` at `https://localhost:3000/#/payment/…`.

1. **Structure + asterisk:** repeat M2.1. **Asterisk expected here: `rgb(182, 65, 73)` PASS** — PBL passes no theme, so the SDK default (with the fix) applies.
2. **Errors:** repeat M2.2. On this Tokenex property, the mapped reference strings must appear for **both** required and invalid values — this can serve as the 16873-TC4 record.
3. **VO spot-check:** one pass of M2.3 items 3–4 (card-number "(required)" + one error announcement). CVV on 923344 is optional (no "(required)"); run the Lemon Lodge PBL for the CVV-required positive case.
4. **Native validation:** repeat M2.4 item 1.
5. **Spanish (PBL reads the browser locale):** launch a Spanish Chrome profile — `open -na "Google Chrome" --args --lang=es --user-data-dir=/tmp/chrome-es` — open the same URL → Spanish reference strings. Skippable if the Spanish passes on A and C both passed (`N/A (covered A/C)`).
6. **16880 on PBL (fallback vehicle):** if M3.3 couldn't run on the BE, run it here — PBL always shows the SDK method accordion when the property has 2+ methods.
7. **Adyen path (~10 min):** ⚠ precondition — 176970 has no confirmed reservations; create one manually in the MFD UI first, then have a PBL created for it (`./cb create-pbl --property-id 176970 …`). On the PBL:
   - Confirm the Adyen branch rendered: Card Number is a **native masked input** (placeholder `1234 1234 1234 1234`), not an iframe.
   - Empty submit → the reference strings on card number / expiration / CVC and field-specific messages on all other required fields. **FAIL if** `This is required` or the generic `Required field` appears on any field.
   - Type `4111 1111 1111 1112` → Tab → `Enter a valid card number`; on the Spanish profile → `Introduzca un número de tarjeta válido`.
   - Known pre-existing (log, don't fail): Adyen expiry invalid-value `Invalid date` and CVC `3 digits` remain hardcoded English — out of epic scope.
   - If neither Adyen property can produce a PBL, record `N/A` and note it as a conscious scope limitation.
8. **Happy-path payment** once (M3.5 item 4 procedure) if not already done for this gateway.

---

# SESSION M5 — Post-merge / post-release verification (SDK tickets + 16878 phase 2)

Run only after PR #464 is merged and released, consumer bumps are deployed, and (for M5.4) PR #1594 is merged and tag-deployed — the release runbook is the full plan S5.0. All checks below run against **deployed** environments, no local builds.

### M5.1 Deployed-artifact spot checks (visual)

1. **Staging BE payment page** (real staging, no local server): the note "Fields marked with * are required" is visible; the three legends render. Asterisk color [DevTools]: `rgb(182, 65, 73)` only after the BE theme PR (§17a) lands — record the actual value.
2. **Staging PBL link:** same visible-note check.
3. **GX / Whistle guest portal** (after the GX bump + redeploy): open a stage reservation with a balance due, reach check-out — note visible. Until the bump: `N/A (GX not yet bumped)`.

### M5.2 Staging BE smoke

Empty-submit errors (M2.2 items 1–2), visible note, one Tab-walk over the method rows (16880-TC1 short form).

### M5.3 MFD regression smoke — three render sites (after mfd-common's bump deploys to stage)

1. **Folio Add Payment drawer:** `https://hotels.cloudbeds-stage.com/connect/177070#/reservations` → open a reservation → Folio → Add payment → Pay with credit card. The form renders; the note is present; empty-submit → the reference card errors; MFD styling unshifted.
2. **Folio Add Credit Cards drawer:** reservation → credit cards → add card — form renders, note present.
3. **Payments Import Cards row:** Payments → import cards — the card form renders in the row without layout break.
4. **Enter-key check (the form wrapper is new inside MFD markup):** with the Add Payment drawer open, click into cardholder name and press `Enter` → NO native validation bubble, no page reload, the drawer stays open.

### M5.4 — 16878-TC4 — after #1594's tag deploy lands on staging

1. On the staging BE, VoiceOver on, Tab to "Learn more". **Expected:** the utterance now includes a popup hint (e.g. *"…, button, dialog popup"* — exact wording varies by macOS; any dialog/popup hint = PASS). 📸 `16878-TC4-haspopup.png`.
2. Supporting [DevTools]: inspect the button — `aria-haspopup="dialog"` present. If absent, the deploy hasn't landed — stop and check the release (full plan S5.5 landed check).

### M5.5 Prod smoke — gate for requesting AudioEye re-verification

On the prod vehicle (confirm the property with Marcos/Farrah; **read-only — never submit**): pick dates → room → guest details with test data → payment step.

1. Note visible; legends render; single Tab-walk over the method rows.
2. Tab to "Learn more": visible focus ring; `Enter` opens the dialog; `Esc` closes and returns focus. VO utterance includes the descriptive name, button role, and (post-#1594) the popup hint.
3. If the "Learn more" control is missing or behaves pre-fix → the prod deploy has NOT landed: **STOP — do not post the AudioEye request.**

---

# Results log

`PASS` / `FAIL` / `N/A(reason)` / `OBSERVED(...)` — plus tester, date, property, browser + macOS version. **Every row starts blank; every row needs a named human.**

| TC | Session | Surface A (demo) | Surface B (PBL) | Surface C / staging BE | Notes |
|---|---|---|---|---|---|
| 16873-TC1 required errors | M2/M3/M4 | | | | |
| 16873-TC2 invalid errors | M2/M3/M4 | | | | Stripe-native invalid text = by design |
| 16873-TC3 VO error announcement | M2/M3 | | | | |
| 16873-TC4 Tokenex/DLocal path | M2.6/M4 | | | | **Closure gate** — record wherever run |
| 16873 Adyen path | M4.7 | — | | — | 176970; N/A → scope-limitation note |
| 16874-TC1 visible note + 200% zoom | M2.1/M3.1 | | | | |
| 16874-TC2 VO reading order | M2.3/M3.2 | | | | |
| 16874-TC3 VO "(required)" | M2.3/M3.2 | | | | CVV-false case 923344; CVV-true case Lemon Lodge |
| 16874-TC4 asterisk contrast [DevTools] | M2.1/M3.1/M4.1 | | | | Expected: A PASS · B PASS · **C FAIL until §17a BE PR** |
| 16875-TC1 visible structure | M2.1/M3.1 | | | | Demo has no Contact section — allowed |
| 16875-TC2 VO groups (all three on C) | M2.3/M3.2 | | | | C must include Contact |
| 16875-TC3 native validation suppressed | M2.4/M3.2 | | | | |
| 16875-TC4 headings-rotor observation | M3.2 | — | — | | record + decide with Marcos/Farrah |
| 16876-TC1 Tab reachability | M1.2 | — | — | | |
| 16876-TC2 Enter/Space activation | M1.3 | — | — | | **core reopened gap** |
| 16876-TC3 VO role+name | M1.4 | — | — | | |
| 16877-TC1 VO descriptive name | M1.4 | — | — | | |
| 16877-TC2 rotor out-of-context | M1.4 | — | — | | 2 identical entries on payment page = OK |
| 16877 locale observation | M1.4b | — | — | | es aria-label falls back to English; file follow-up |
| 16878-TC1 focus into dialog + reverse wrap | M1.5 | — | — | | |
| 16878-TC2 VO dialog announced | M1.5 | — | — | | |
| 16878-TC3 Esc + focus return | M1.5 | — | — | | |
| 16878-TC4 popup hint post-deploy | M5.4 | — | — | | gate: #1594 tag deploy landed |
| 16879-TC1 Learn more sweep | M1.6 | — | — | | **expect TWO instances**, same dialog = PASS |
| 16879-TC2 Read More distinct labels | M1.7 | — | — | | data precondition on 177070 |
| 16880 pre-step no-method-selected | M3.3 | — | | | color-only cue → epic observation |
| 16880-TC1 single tab stop | M3.3/M4.6 | N/A | | | 5 rows on 177070 |
| 16880-TC2 SR parity + expanded state | M3.3/M4.6 | N/A | | | |
| 16880-TC3 selection works | M3.3/M4.6 | N/A | | | incl. click on the radio circle |
| Happy-path payment | M3.5/M4.8 | | | | LAST in M3.5; per gateway; release blocker |
| Keyboard-only sweep | M3.5 | | | | iframe trap check |
| Spanish pass | M2.5/M3.4/M4.5 | | | | C: local host + all 4 strings + BE legends |
| French fallback | M3.4 | — | — | | English fallback = PASS; raw key = FAIL |
| Visual diff 100%/200% | M3.5 | | | | |
| Both gateways render | M3.5 | | | | card-brand icon |
| M5.1 artifacts: BE / PBL / GX | M5.1 | | | | post-release |
| M5.3 MFD sites ×3 + Enter check | M5.3 | | | | gate: mfd-common bump |
| M5.5 prod smoke | M5.5 | | | | gate for AudioEye request |

# Sign-off — Jira transition mapping

| Ticket | May move to Closed when |
|---|---|
| 16873 | Human TCs on Surface C + 16873-TC4 Tokenex coverage recorded (+ Adyen run or scope-noted) + PR #464 merged/released + M5.1/M5.2 checks |
| 16874 | TC2/TC3 witnessed on C + TC4 recorded per surface (C passes only after the §17a BE theme PR) + release gates |
| 16875 | TC2 all three groups on C + TC3 + TC4 observation recorded + release gates |
| 16880 | TC1–TC3 witnessed on a multi-method property + release gates |
| 16876, 16877, 16879 | Session M1 TCs witnessed (16879 = TC1 **and** TC2); evidence on tickets (no release gate) |
| 16878 | M1.5 phase 1 (incl. reverse wrap) + #1594 merged + tag deploy + M5.4 |
| Epic 16872 | All 8 Closed → epic transition + correction comment (#106–#109 were bookingengine-front fixes, not SDK) + **M5.5 prod smoke green** + notify Marcos/Farrah in #payments_devs for AudioEye re-verification |

# Known blockers and scope limitations (inherited from the full plan — see §18/§18a there for detail)

- **16879-TC2 has no test data on 177070** — populate Property Details (description >840 chars + property-level T&C) or use another property.
- **176970 (Adyen) has no confirmed reservation** — create one in the MFD UI before the Adyen PBL.
- **Demo Tokenex path needs a fresh staging token** — otherwise run 16873-TC4 on M3/M4; a ready Tokenex PBL exists until 2026-07-15.
- **BE + GX themes override the SDK default theme** — asterisk fix inert there until the §17a one-line PRs.
- **`./cb create-reservation` is broken (2026-07-10)** — not needed for M1/M3 (the checkout flow is the fixture); create PBL reservations manually in MFD.
- VoiceOver-only (no NVDA/JAWS), Chrome-primary (Safari cross-check on missing announcements), desktop viewport only — all match the audit; axe scans and console-snippet cross-checks live in the full plan if a mixed-mode run is ever wanted.

# Effort and order

| Session | Time | Yields |
|---|---|---|
| M1 — Staging BE Learn More | ~45 min | Closes 16876/16877/16879 + 16878 phase 1 — **do first, no build** |
| M2 — Surface A demo | ~60 min | 16873/74/75 VO evidence + Spanish |
| M3 — Surface C BE branch | ~90 min | Authoritative SDK results + 16880 + happy path |
| M4 — Surface B PBL | ~40 min | Spot-check + Tokenex + Adyen |
| M5 — Post-release | ~45 min | Release gates + AudioEye-request gate |
| **Total hands-on** | **≈ 4.5–5 hrs** | |
