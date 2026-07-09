# PAYM-16872 — WCAG Series: Consolidated Total Test Plan — Click-by-Click Execution Edition (All 8 Tickets)

**Date:** 2026-07-08 (v3 — exhaustive execution detail)
**Epic:** [PAYM-16872](https://cloudbeds.atlassian.net/browse/PAYM-16872) — WCAG Legal Compliance Issues
**Deadline:** July 22, 2026
**Supersedes for execution:** [SDK-fixes test plan](./paym-16872-wcag-fixes-test-plan.md) (retained for its §12 historical results log, referenced by PR #464).
**Companion docs:** [completion plan](./paym-16872-wcag-completion-plan.md) · [Learn More automated verification](./paym-16872-learn-more-verification.md) · [browser test run](./paym-16872-claude-in-chrome-test-run.md) · [investigation](./paym-16872-investigation.md)
**Source audit:** AudioEye Expert Accessibility Audit, hotels.cloudbeds.com, completed June 15, 2026 — Payment page (`https://hotels.cloudbeds.com/en/reservation/5yRMlr/payment`). Each Jira ticket carries the audit's full text and screenshot.

This edition is organized as **five executable sessions** — each one an ordered script of exactly what to type, click, and observe, with every URL, property ID, button label, keystroke, expected string, and DevTools snippet inlined. Facts marked ⚠ are environment-dependent and verified as of 2026-07-08; re-check them if you run this later.

---

## Purpose and evidence rules

An automated run on 2026-07-07 verified part of this series by headless-browser DOM inspection; three tickets were closed on that basis and have been **reopened to In Review** — automation cannot deliver trusted keyboard events or hear screen-reader output.

**Guiding rule:** a finding from a manual expert audit closes only on evidence of equivalent strength — a human witnessing real keyboard input and real screen-reader output. DOM inspection is supporting evidence, never the sole basis for closing keyboard/SR findings.

| Label | Meaning |
|---|---|
| **HUMAN** | Requires a human at a physical keyboard / real VoiceOver. Never fill these cells from automation. |
| **AUTO-DONE** | Automation produced a passing result on 2026-07-07 (prefilled in §16). |
| **DOM** | DevTools inspection; anyone may do it. |

## Ticket index and current state (verified 2026-07-08)

| Ticket | Finding | WCAG | Impact | Fix vehicle | Jira status | Outstanding |
|---|---|---|---|---|---|---|
| [PAYM-16873](https://cloudbeds.atlassian.net/browse/PAYM-16873) | #103 Generic error message | 3.3.3 (AA) | High | [SDK PR #464](https://github.com/cloudbeds/payment-sdk-workspaces/pull/464) — open, 10/10 CI checks green, reviewer `rbilash` requested, no approval | In Progress | VO announcement; Tokenex path; Surfaces B/C; release gate |
| [PAYM-16874](https://cloudbeds.atlassian.net/browse/PAYM-16874) | #104 No mandatory-fields instruction | 3.3.2 (A) | Medium | SDK PR #464 | In Progress | VO reading order + "(required)"; release gate |
| [PAYM-16875](https://cloudbeds.atlassian.net/browse/PAYM-16875) | #105 Missing form grouping | 1.3.1 (A) | Very High | SDK PR #464 | In Progress | VO group announcement; release gate |
| [PAYM-16876](https://cloudbeds.atlassian.net/browse/PAYM-16876) | #106 Learn More not keyboard operable | 2.1.1 (A) | Very High | BENG-4058 (merged, live on stage) | **In Review** | Human Tab/Enter/Space + VO role |
| [PAYM-16877](https://cloudbeds.atlassian.net/browse/PAYM-16877) | #107 Non-descriptive link text | 2.4.4 (A) | Very High | BENG-4058 | **In Review** | VO announcement |
| [PAYM-16878](https://cloudbeds.atlassian.net/browse/PAYM-16878) | #108 Dialog announcement/focus | 4.1.2 (A) | High | [BEng PR #1594](https://github.com/cloudbeds/bookingengine-front/pull/1594) — open, CI green (21 pass/3 skipped), `REVIEW_REQUIRED` | In Progress | VO dialog; post-merge `aria-haspopup` artifact check |
| [PAYM-16879](https://cloudbeds.atlassian.net/browse/PAYM-16879) | #109 Identical link text | 2.4.4 (A) | High | BENG-4058 | **In Review** | Human page sweep |
| [PAYM-16880](https://cloudbeds.atlassian.net/browse/PAYM-16880) | #110 Radio focused twice | 2.4.3 (A) | High | SDK PR #464 | In Progress | **Entire ticket untested** — multi-method property on B/C |

Check current PR state any time:

```bash
gh pr view 464  --repo cloudbeds/payment-sdk-workspaces --json state,reviewDecision,mergedAt
gh pr view 1594 --repo cloudbeds/bookingengine-front    --json state,reviewDecision,mergedAt
```

---

# Reference data (used by every session)

## R1. Exact expected strings — copy/paste for comparison, do not retype or eyeball accents

| Key | English | Spanish |
|---|---|---|
| `requiredFieldsNote` | `Fields marked with * are required` | `Los campos marcados con * son obligatorios` |
| `requiredLabel` | `(required)` | `(obligatorio)` |
| `cardNumberInvalid` | `Enter a valid card number` | `Introduzca un número de tarjeta válido` |
| `cardExpireInvalid` | `Enter a valid expiration date (MM/YY)` | `Introduzca una fecha de vencimiento válida (MM/AA)` |
| `cvvInvalid` | `Enter the 3 or 4 digit security code from your card` | `Introduzca el código de seguridad de 3 o 4 dígitos de su tarjeta` |
| `cardholderNameRequired` | `Enter the cardholder name as it appears on the card` | `Introduzca el nombre del titular tal como aparece en la tarjeta` |
| `requiredField` (fallback, pre-existing) | `Required field` | `Campo obligatorio` |
| `invalidField` (pre-existing, es fixed on branch) | `Invalid input` | `Entrada no válida` |
| `invalidDate` (pre-existing, es fixed on branch) | `Invalid date` | `Fecha no válida` |

Section legends (pre-existing keys, now `<legend>` elements): `Contact information` · `Payment details` · `Billing Address Details`.
Learn More control accessible name: `Learn more about secure payment` (visible text: `Learn more`).
Learn More dialog accessible name: `Secure Online Payment`.

## R2. Field-name → error-message mapping

| Package | Field `name` | Required error | Invalid error |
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

## R3. Test data

| Purpose | Value |
|---|---|
| Valid card (Stripe test + Tokenex staging) | `4111 1111 1111 1111` |
| Valid Stripe-specific test card | `4242 4242 4242 4242` |
| Invalid card (Luhn fail) | `4111 1111 1111 1112` |
| Too-short card | `4111` |
| Valid expiry / past expiry | `12/28` / `01/20` |
| Valid CVV / invalid CVV | `123` / `1` |
| Cardholder name | `Test Tester` (anything non-empty) |
| Contact/billing filler | name `John Doe`, email `john.doe@example.com`, address `123 Main St`, city `Los Angeles`, zip `90001`, country `US`, state `California` |

## R4. Staging properties

| Property | Gateway | Used for | Notes |
|---|---|---|---|
| **335459** | Stripe | Surface A (demo radio button), SDK Stripe path | The demo's hardcoded apiToken is scoped to this property |
| **923344** | Dlocal/Tokenex | Surface A (demo radio button), Tokenex path | ⚠ Blocked on Surface A: demo apiToken expired Oct 2024 → `tokenex/authentication_key` 401 |
| **177070** — "Home sweet home" | Stripe Platform / CBPay | Staging BE Learn More session; **also multi-method (card + PayPal)** | Payment step auto-opens the T&C modal — **agree to proceed** (procedure: S1.1 step 5); fully testable |
| **335459** — "Alona TEST onboarding US" | Stripe Platform / CBPay | Surface A demo (Stripe radio); **also multi-method (card + PayPal)** | Same property the demo apiToken is scoped to |
| **196358** — "Canada Stripe Onboarding" | Stripe Platform / CBPay | Multi-method backup (card + PayPal) | |
| **923344** — "Vanilla Villas dLocal" | DLocal (region `th`) | Tokenex/Dlocal path; **also multi-method (card + prompt_pay)** | Non-PayPal multi-method alternative |

## R5. Multi-method properties for 16880 — CONFIRMED (verified live 2026-07-08)

The SDK's payment-method accordion (`PaymentElement` → `AccordionHeader` radio rows — where 16880's fix lives) renders when the property's Payment Element settings return 2+ entries in `paymentMethodConfigurations`. Queried directly against the staging payments-configuration API (`https://api.us1.cloudbeds-stage.com/payments-configuration/v1.0/property?propertyId=<id>`, unauthenticated GET with `X-Property-Id` + `Origin` headers):

| Property | `payment_method` returned | PayPal status | Verdict |
|---|---|---|---|
| **177070** "Home sweet home" | `card` (StripePlatformGateway) + `pay_pal` (PayPalGateway) | VERIFIED, TEST mode | **Primary choice** — same property as the Learn More session and PBL-enabled |
| **335459** "Alona TEST onboarding US" | `card` (StripePlatform + others) + `pay_pal` | VERIFIED, TEST | Backup; also the demo's Stripe property |
| **196358** "Canada Stripe Onboarding" | `card` + `pay_pal` | VERIFIED, TEST | Backup |
| **199538** "Stripe India test" | `card` + `pay_pal` | **INCOMPLETE** | Avoid — PayPal onboarding incomplete |
| **923344** "Vanilla Villas dLocal" | `card` (DLocal) + `prompt_pay` (DLocal) | n/a | Non-PayPal alternative; doubles as the Dlocal/Tokenex-path property |

(Source trail: the stage-PayPal property list `196358 / 199538 / 335459` was documented in [this #payments_devs thread](https://cloudbeds.enterprise.slack.com/archives/G01ED169CQY/p1778674339726629) — Unblocked's answer to Vova, 2026-05-13, which also has the paired PayPal sandbox buyer account `sb-sp03k29776465@personal.example.com` if you need to complete a PayPal flow; 177070 and 923344 confirmed directly against the API.)

**Which surface actually shows the SDK accordion (important):**

- **PBL (Surface B) — easiest vehicle.** `pay-by-link` renders `PaymentElement` with **no** `allowedPaymentMethods` restriction (`Form.tsx` ~line 462), so all configured methods render in the SDK's own accordion. `./cb create-pbl --property-id 177070` and open the link — two method rows expected.
- **Booking Engine (Surface C)** has two code paths (`PaymentComponent.tsx` ~line 325): when `isUsingPaymentSDK` is true it renders a single `PaymentElement` → SDK accordion (the audited configuration); otherwise the legacy `InternalPaymentComponent` renders **its own** BENG accordion. **Verified 2026-07-09: the `use-payment-sdk` flag is ON with fallthrough → `true` on both stage-ga and production** (LaunchDarkly project `booking-engine`), so every property gets the SDK accordion on the BE today. 16880's fix only affects the SDK accordion — Snippet F returning radio entries confirms you're on it (safety net; see troubleshooting if it returns `[]`).
- **Amount caveat (known CS escalation):** the SDK filters methods by `constraints.minAmount/maxAmount` against the `amount` prop — PayPal carries a min-amount constraint, and no-gateway/smart-policies properties can pass `deposit: 0`, hiding PayPal. Use a reservation/PBL amount comfortably above trivial (e.g., **$50+**). If only the card row renders, check the amount before suspecting the property config.
- Re-verify a property any time with the curl above, or list all staging properties: `node --input-type=module -e "import('./scripts/staging/shared/property-selector.js').then(async m => (await m.loadProperties()).forEach(p => console.log(p.propertyId, p.name, p.gateway)))"` from the ai-workspace root.

## R6. VoiceOver quick reference (memorize before Session 1)

| Action | Keys |
|---|---|
| Toggle VoiceOver on/off | `Cmd+F5` (or triple-press Touch ID) |
| VO modifier | `Ctrl+Option` (written "VO" below) |
| Read next / previous | `VO+Right` / `VO+Left` |
| Enter / leave a group | `VO+Shift+Down` / `VO+Shift+Up` |
| Rotor (element lists) | `VO+U`; then `←`/`→` switches list (Form Controls / Buttons / Links); `↑`/`↓` moves within; `Esc` closes |
| Activate current item | `VO+Space` |
| **Caption panel (evidence!)** | `VO+Shift+C` — shows spoken text on screen; screenshot it (`Cmd+Shift+4`, drag over panel) for every utterance you assert on |

Before starting: VoiceOver Utility (`Cmd+Space` → "VoiceOver Utility") → Verbosity → confirm defaults (customized verbosity can suppress the exact strings asserted below). Use Chrome; in `chrome://settings/accessibility` no special flags are needed.

## R7. Evidence conventions

- Directory: `docs/tickets/paym/evidence/paym-16872/`.
- Filenames: `<ticket>-<tc>-<short>.png` (e.g. `16876-TC2-enter-activation.png`), recordings `.mov`/`.gif` (screen record: `Cmd+Shift+5` → "Record Selected Portion").
- Every VoiceOver assertion → caption-panel screenshot. Every keyboard assertion → focus-ring screenshot or recording.
- axe scans → export JSON, attach to the **child ticket**, not the epic.
- Each logged result: tester name, date, surface, gateway + property ID, browser + macOS version.
- Failures: screenshot + DOM snippet (right-click element → Inspect → right-click node → Copy → Copy outerHTML) on the child ticket. Learn More-ish failures seen during SDK testing → log against 16876–16879 (pre-existing), and vice versa.
- **PR #464 references the old plan's §12 log.** For the SDK tickets (16873/74/75/80), mirror your §16 entries into [SDK plan §12](./paym-16872-wcag-fixes-test-plan.md#12-results-log) — or update the PR body once to point here instead (one or the other; don't let them diverge silently).

## R8. DevTools console assertion snippets

Paste into DevTools Console (`Cmd+Option+J`) on the page under test. These are the exact snippets the automated run used — for a human they are cross-checks, not substitutes for the HUMAN steps.

**Snippet A — form/fieldset/legend structure (16875-TC1):**
```js
(() => {
  const form = document.querySelector('form');
  const fieldsets = [...(form?.querySelectorAll('fieldset') ?? [])];
  return {
    hasForm: !!form,
    noValidate: form?.noValidate === true,
    noteText: form?.querySelector('.RequiredFieldsNote, p')?.textContent?.trim(),
    fieldsets: fieldsets.map(fs => ({
      classes: fs.className,
      legend: fs.querySelector('legend')?.textContent?.trim(),
      borderless: getComputedStyle(fs).borderStyle === 'none'
        || getComputedStyle(fs).borderWidth === '0px',
    })),
  };
})()
```

**Snippet B — note visibility + DOM position (16874-TC1/TC2 proxy):**
```js
(() => {
  const note = [...document.querySelectorAll('form p, form div')]
    .find(el => /Fields marked with \* are required/.test(el.textContent));
  const firstControl = document.querySelector(
    'form input, form select, form iframe, form [tabindex="0"]');
  return {
    found: !!note,
    visible: !!note && note.offsetParent !== null,
    precedesFirstControl: !!note && !!firstControl &&
      (note.compareDocumentPosition(firstControl) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0,
  };
})()
```

**Snippet C — hidden "(required)" on labels (16874-TC3 proxy):**
```js
[...document.querySelectorAll('label')].map(l => {
  const hidden = [...l.querySelectorAll('span')].find(s => {
    const cs = getComputedStyle(s);
    return cs.position === 'absolute' && (cs.clip !== 'auto' || cs.width === '1px');
  });
  return {
    label: l.textContent.trim(),
    hasHiddenRequired: !!hidden && /\(required\)|\(obligatorio\)/.test(hidden.textContent),
  };
})
```

**Snippet D — visible error texts (16873):**
```js
[...document.querySelectorAll('[id*="feedback"], [class*="error" i], [role="alert"]')]
  .map(e => e.textContent.trim()).filter(Boolean)
```

**Snippet E — error wiring (16873-TC3 proxy):**
```js
[...document.querySelectorAll('[aria-describedby]')].map(el => ({
  name: el.closest('div')?.querySelector('label')?.textContent?.trim(),
  describedBy: el.getAttribute('aria-describedby')?.split(' ')
    .map(id => document.getElementById(id)?.textContent?.trim()),
  invalid: el.getAttribute('aria-invalid'),
}))
```

**Snippet F — radio attributes (16880-TC4):**
```js
[...document.querySelectorAll('input[type="radio"]')].map(r => ({
  value: r.value, tabIndex: r.tabIndex, ariaHidden: r.getAttribute('aria-hidden'),
}))
```

**Snippet G — current focus (paste after each Tab press if you want a written focus log):**
```js
(() => { const a = document.activeElement;
  return { tag: a.tagName, type: a.type ?? null, cls: a.className,
           text: a.textContent?.trim().slice(0, 60) }; })()
```

**Snippet H — Learn More control state (16876/77/78):**
```js
(() => {
  const b = document.querySelector('[data-testid="secure-payment-learn-more"]');
  return b && {
    tag: b.tagName, type: b.type, ariaLabel: b.getAttribute('aria-label'),
    haspopup: b.getAttribute('aria-haspopup'), tabIndex: b.tabIndex,
    visibleText: b.textContent.trim(),
  };
})()
```

**Snippet I — "Learn more" duplicates sweep (16879 cross-check):**
```js
(() => {
  const rx = /learn\s*more/i;
  const els = [...document.querySelectorAll('a, button, [role=button], [role=link]')]
    .filter(el => rx.test(el.textContent));
  return {
    bodyMatches: (document.body.innerText.match(new RegExp(rx, 'gi')) || []).length,
    interactive: els.map(el => ({
      tag: el.tagName, text: el.textContent.trim(),
      label: el.getAttribute('aria-label'), href: el.getAttribute('href'),
    })),
  };
})()
```

---

# SESSION 1 — Staging Booking Engine: Learn More group (16876, 16877, 16878 phase 1, 16879)

**No build required — BENG-4058 is already deployed to staging. ~25–30 min. Closes three In Review tickets + 16878 phase 1. Do this session first.**

### S1.0 Preconditions

1. Chrome open, VoiceOver OFF for now.
2. You are logged in to staging: open `https://hotels.cloudbeds-stage.com` — if you see a login page, sign in with your `@cloudbeds.com` staging credentials (or run `./cb open-property` from the ai-workspace root, which handles stage login and property selection).
3. Confirm PR #1594's state (determines expectations in S1.6): `gh pr view 1594 --repo cloudbeds/bookingengine-front --json state,mergedAt`. As of 2026-07-08 it is OPEN → staging does **not** have `aria-haspopup` yet.

### S1.1 Reach the Booking Engine checkout

1. Navigate to `https://hotels.cloudbeds-stage.com/reservation/QuHmMz` (property **177070**, "Home sweet home"). ⚠ If this shows an error/expired page, create a fresh reservation link: from the ai-workspace root run `./cb create-reservation`, choose property 177070, and use the reservation URL it prints.
2. You land on the room-search page. In the date picker choose **any future check-in/check-out pair one night apart** (the 2026-07-07 run used Jul 10 → Jul 11). Click the check-in date, then the check-out date, then the search/availability button.
3. On the room list, find the room card (the prior run used **"Only boys"** with rate plan **"Flexible 4 Day"** — any available room works). Click its select/book button. Note: room cards use "View details …" links — these are NOT "Learn more" links (relevant to 16879).
4. Continue to the **guest details** page (fill nothing yet). **STOP HERE** — the Reservation Summary card in the right sidebar is visible and contains the section: shield icon, text "Secure Online Payment", and the underlined **"Learn more"** control. This sidebar instance is the identical `SecurePaymentLearnMore` component rendered on every checkout step, so all interactive tests run here.
5. **T&C modal on the payment step — how to get past it (R6a):** the payment step auto-opens a "Terms and Conditions" modal (this is `ModalCancelationPolicy`; the `show-terms-and-conditions-before-payment` flag is ON stage-wide and 177070 has `requireAcceptTerms`). **Do NOT close it with X or Esc** — that is the Deny path and navigates back to guest details (what stranded the automated run). Instead: tick the checkbox **"I have read and agreed to the terms and conditions"** (`data-testid="modal-cancelation-policy-checkbox"`), then click the button labeled **"Confirm & Complete Booking"** (`data-testid="modal-cancelation-policy-confirm-button"`). ⚠ Despite the label, **this does not create a booking** — verified in source (`Payment.tsx` `onAgree` only records acceptance and closes the modal, revealing the payment form; no payment data exists yet). The payment page then stays open and fully testable. You may run S1.2–S1.7 on either the guest-details sidebar or the payment page proper — same component instance; record which.

### S1.2 — 16876-TC1 — HUMAN — Tab reachability (~2 min)

1. Click once in Chrome's **address bar** (normalizes focus to a known start).
2. Press `Tab` repeatedly, slowly (~1/sec), watching the focus ring move through the page. Count the presses.
3. **Expected:** the ring eventually lands on the underlined "Learn more" text in the sidebar. It must be visibly outlined (Chakra default focus ring — a visible outline/box-shadow).
4. Press `Shift+Tab` once — ring moves to the previous element; `Tab` again — it returns to "Learn more".
5. **FAIL if:** Tab skips over it entirely (it never receives the ring), or it receives focus with **no visible indicator**.
6. 📸 Screenshot the focused state → `16876-TC1-focus-ring.png`.

### S1.3 — 16876-TC2 — HUMAN — Enter and Space activate (the core reopened gap) (~2 min)

1. With focus on "Learn more" (from S1.2), press `Enter`.
2. **Expected:** a modal dialog opens: heading **"Secure Online Payment"**, PCI-DSS/SSL content and badges, an X close button.
3. Press `Esc` to close it. Press `Tab`/`Shift+Tab` until focus is back on "Learn more".
4. Press `Space` (spacebar).
5. **Expected:** the same dialog opens again.
6. **FAIL if:** either key does nothing, or `Space` scrolls the page instead (that means the control is not a real button receiving the keypress).
7. 📸 Record S1.3 as one clip if convenient → `16876-TC2-enter-space.mov`; otherwise screenshot dialog-open after each key.

### S1.4 — 16876-TC3 + 16877-TC1/TC2 — HUMAN — VoiceOver role, name, and out-of-context check (~5 min)

1. Close any open dialog (`Esc`). Turn VoiceOver on: `Cmd+F5`. Turn the caption panel on: `VO+Shift+C`.
2. Click the address bar, then `Tab` until focus reaches "Learn more".
3. **Expected utterance (16876-TC3 + 16877-TC1, one shot):** *"Learn more about secure payment, button"*.
   - The **name** must be the long descriptive one, not bare "Learn more" → 16877-TC1.
   - The **role** must be "button" → 16876-TC3.
4. 📸 Caption panel → `16877-TC1-vo-name-role.png`.
5. Press `VO+Space` to activate via VoiceOver. **Expected:** dialog opens (third distinct activation path after Enter/Space). Close with `Esc`.
6. Rotor check (16877-TC2): press `VO+U`, then `←`/`→` until the **Buttons** list shows. Arrow down to find the entry.
   **Expected:** listed as **"Learn more about secure payment"** under *Buttons* (not under Links) — self-describing in a context-free list, which is exactly the audit's complaint scenario. 📸 → `16877-TC2-rotor-buttons.png`. `Esc` closes the rotor.

### S1.5 — 16878 phase 1 (TC1–TC3) — HUMAN — Dialog focus behavior (~5 min)

VoiceOver still on, caption panel visible.

1. **TC1 — focus into dialog:** focus "Learn more" (Tab), press `Enter`. **Expected:**
   - VoiceOver announces the dialog: utterance includes **"Secure Online Payment"** and **"dialog"** (or "web dialog") → 📸 `16878-TC2-vo-dialog.png` (this is TC2 evidence, captured simultaneously);
   - the visible focus ring is **inside** the dialog, on its Close (X) button;
   - focus did NOT jump to the top of the page (the audit's original claim).
2. Press `Tab` 3–5 times inside the dialog. **Expected:** focus cycles among the dialog's focusable elements only (Chakra focus lock) — it never escapes to the page behind. From the last element, `Tab` wraps to the first.
3. Press `VO+Right` a few times. **Expected:** VoiceOver reads the dialog's PCI/SSL content, not the page behind.
4. **TC3 — Escape + focus return:** press `Esc`. **Expected:** dialog closes AND the focus ring is back on the "Learn more" trigger; VoiceOver re-announces *"Learn more about secure payment, button"*. 📸 caption → `16878-TC3-focus-return.png`.
5. Re-open (`Enter`), and this time close by pressing `Enter` on the **Close (X) button**. **Expected:** same close + focus-return behavior.
6. DOM cross-check (optional, DevTools Console): the dialog node has `role="dialog"`, `aria-modal="true"`, and `aria-labelledby` pointing at the "Secure Online Payment" heading (id like `chakra-modal--header-:r8:`).

### S1.6 — 16878 pre-merge state check — DOM (~1 min)

1. DevTools Console → paste **Snippet H**.
2. **Expected while #1594 is OPEN:** `haspopup: null` (attribute absent on staging), `ariaLabel: "Learn more about secure payment"`, `tag: "BUTTON"`, `type: "button"`, `tabIndex: 0`.
3. If `haspopup: "dialog"` already → #1594 has merged and deployed; skip ahead and run S5.3 (16878-TC4) now.

### S1.7 — 16879-TC1 — HUMAN — "Learn more" duplicates sweep (~5–10 min)

VoiceOver can be off for the visual part.

1. On the **guest-details** page: read the entire page top to bottom — header, room summary, guest form, sidebar, footer. Note every link/button whose visible text contains "Learn more"/"Learn More".
2. Go back to the **room list** page (browser Back): same full read. Expect room cards to use "View details …" (distinct — OK).
3. Proceed forward to the **payment** page (fill the guest form minimally if required: any name + `john.doe@example.com`). The T&C modal will open — **read the modal content too** (it counts as page content), then agree past it per S1.1 step 5 (checkbox + confirm button; do not X/Esc it) and sweep the revealed payment page itself.
4. On whichever step you can hold the payment page open, interact with anything expandable: payment-method sections (expand each), rate-details toggles, tooltips (hover the shield icon).
5. **Expected:** the secure-payment "Learn more" is the **only** control with that text on the checkout flow. The prior automated sweep found exactly one; your job is to catch what a DOM-text sweep could miss (images of text, content revealed only by interaction).
6. DevTools cross-check on each step: paste **Snippet I** → `interactive` array should contain exactly one entry (the `data-testid="secure-payment-learn-more"` button) on the payment page; `bodyMatches` may exceed 1 only if the T&C modal text happens to contain the phrase — record it if so.
7. Rotor check: `VO+U` → Links list, then Buttons list — no two entries with identical text going to different destinations.
8. **Disposition:** zero other instances → PASS, close. Others on the payment/checkout flow → FAIL, fix under 16879. Others on non-checkout pages (e.g., Guests page per the audit's cross-reference) → out of epic scope; note on the ticket + flag to Farrah's team.
9. 📸 `16879-TC1-payment-sweep.png` (full-page screenshot: DevTools → `Cmd+Shift+P` → "Capture full size screenshot").

### S1.8 axe scan with the dialog open (16878 supporting evidence) (~3 min)

1. VoiceOver off. Open the Learn More dialog (click is fine here). With it open: DevTools → axe DevTools tab → **Scan ALL of my page**.
2. **Expected:** no violations on the dialog for `aria-dialog-name`, `focus-order-semantics`, `aria-hidden-focus`. Export → `evidence/paym-16872/axe-dialog-open.json`.

### S1.9 Wrap-up

1. `Cmd+F5` VoiceOver off (if still on).
2. File evidence into `docs/tickets/paym/evidence/paym-16872/`, fill §16 rows 16876/77/78/79, attach evidence to each Jira ticket with a one-line comment naming tester/date/surface.
3. If all passed: 16876, 16877, 16879 meet closure criteria (no release gate). 16878 stays open for phase 2 (Session 5).

---

# SESSION 2 — Surface A: payment-tokenization demo (16873/74/75 fast loop + VoiceOver) (~60–75 min)

Exercises `PaymentCardForm` + Stripe/Tokenex controls in isolation against the PR #464 branch. The 2026-07-07 automated run already passed the AUTO checks here (Stripe path); this session's new value is the **VoiceOver items** and (if the token is refreshed) the **Tokenex path**.

### S2.0 Build and launch

1. ```bash
   cd ~/projects/cloudbeds/repos/payment-sdk-workspaces
   git fetch origin
   git checkout feat/PAYM-16872-wcag-payment-form
   git pull
   npm install
   ```
2. Optional pre-checks (~10 min, all green at commit `3b48711a` and on PR #464 CI):
   ```bash
   npm test                                   # expect "Tasks: 7 successful, 7 total"
   cd packages/payment-tokenization && npx jest --testNamePattern="\[CRITICAL\]"   # expect 180 passed, 763 skipped
   npx tsc --noEmit                           # only src/ errors count (react-hook-form d.ts noise is pre-existing)
   ```
   First run per machine may need `npx playwright install chromium`. Jest fails with `EPERM mkdir /private/tmp/jest_*` in sandboxed shells — use a normal terminal.
3. Start the demo: `npm run demo --workspace=@cloudbeds/payment-tokenization`.
4. ⚠ **Port/host:** `demo/webpack.demo.js` lines 36–37 set `port: 80, host: 'cloudbeds-local.com'`. Unless you have a `cloudbeds-local.com` hosts entry and free port 80, edit those two lines locally to `port: 8090` and `host: 'localhost'` — **do not commit**. Then open `http://localhost:8090/`.
5. ⚠ **Expired demo token:** the staging `apiToken` hardcoded at `demo/App.tsx` (~line 55, marked `// TODO:`) expired Oct 2024. Consequences and workarounds (from the 2026-07-07 run):
   - **Stripe property 335459 works** if you either (a) replace the token with a fresh staging token for a user on property 335459, or (b) apply the run's local proxy tweak — in `webpack.demo.js` add to the dev-server proxy: `onProxyReq: p => p.removeHeader('Authorization')` (the property-config endpoint works unauthenticated), plus in the browser console set `localStorage.__paym_sdk_api_url = 'http://localhost:8090'` so `env:'local'` routes through the proxy. Revert all edits after the session; the localStorage key is scoped to localhost:8090 and harmless.
   - **Dlocal/Tokenex property 923344 needs a real fresh token** — `tokenex/authentication_key` genuinely requires auth. Without it, mark Tokenex cells `N/A(expired demo token)` and cover Tokenex in Session 3/4 instead.

### S2.1 Demo page orientation

The page (`http://localhost:8090/`) shows, top to bottom:

1. Two **property radio buttons**: `Property 923344 (Dlocal)` and `Property 335459 (Stripe)`.
2. Two **theme radio buttons**: `ModernMFDTheme` and `LegacyMFDTheme`.
3. After you select a property: heading **"Payment Tokenization Demo"**, the 400px-wide payment form, and three buttons: **`Pre-fill fields`** (gray), **`Submit`** (blue), **`Validate`** (red).
4. All handlers log to the DevTools console with prefixes `[submitHandler]`, `[errorHandler]`, `[changeHandler]`, `[validateHandler]`, `[tokenizeHandler]` — keep the console open the whole session.
5. The demo form is configured with billing fields State/Region, City, Postal Code, Country, Email (all required) and no Contact section — **the Contact fieldset being absent on this surface is expected**.

Click **`Property 335459 (Stripe)`**, then **`ModernMFDTheme`**. The form renders (hot-reloads on any source change).

### S2.2 — 16875-TC1 + 16874-TC1 — DOM + visual (~5 min) — AUTO-DONE, quick re-confirm

1. Console → **Snippet A**. Expected: `hasForm: true`, `noValidate: true`, `noteText: "Fields marked with * are required"`, fieldsets `CardFieldsSection`/`BillingFieldsSection` with legends `Payment details`/`Billing Address Details`, all `borderless: true`. (No Contact section on the demo — allowed.)
2. Visually: the note is the first text inside the form; each required field label ends with `*`; the fieldsets add **no** visible boxes/indentation; legends look like the ordinary section headings.
3. Zoom: `Cmd`+`+` four times (→200%). Note remains visible/unclipped/wrapping. 📸 `16874-TC1-zoom200.png`. Reset `Cmd+0`.
4. Console → **Snippet B**. Expected all three `true`.

### S2.3 — 16873-TC1/TC2 — error messages (~10 min) — AUTO-DONE on Stripe; re-run if you like

1. All fields empty → click the blue **`Submit`** button.
2. Compare each error against **R1** (copy/paste into a scratch file and diff by eye character-for-character):
   - Card Number → `Enter a valid card number`
   - Expiration → `Enter a valid expiration date (MM/YY)`
   - CVV → `Enter the 3 or 4 digit security code from your card`
   - Cardholder name → `Enter the cardholder name as it appears on the card`
   - Billing City/Zip/etc. → `Required field` (generic fallback — intentional)
3. Console → **Snippet D** to harvest all error strings at once; **Snippet E** to confirm each erroring field has `aria-invalid: "true"` and `describedBy` containing its message.
4. Invalid values: click into Card Number, type `4111`, press `Tab` → `Enter a valid card number`. Replace with `4111 1111 1111 1112`, `Tab` → same. Expiry `01/20`, `Tab` → `Enter a valid expiration date (MM/YY)`. CVV `1`, `Tab` → CVV message.
   ⚠ **Stripe-path nuance (by design):** non-empty invalid values may surface Stripe-native text ("Your card number is invalid." / "…is incomplete."); `event.error.message` takes precedence, the mapped strings own required/empty. Both are descriptive → PASS. The mapped invalid strings must show on the **Tokenex** path.
5. Fix values (`4242 4242 4242 4242`, `12/28`, `123`) → all errors clear.
6. **FAIL if** any card field shows `Required field`, a raw key like `cardNumberInvalid`, or `This is required`.

### S2.4 — 16873-TC3 + 16874-TC2/TC3 + 16875-TC2 — HUMAN — the VoiceOver block (~15 min)

Set up an error state first: click **Submit** with the form empty (errors visible).

1. `Cmd+F5` (VO on), `VO+Shift+C` (caption panel).
2. **16874-TC2 (note in reading order):** click just above the form (the "Payment Tokenization Demo" heading), then `VO+Right` step by step. **Expected order:** heading → *"Fields marked with * are required"* → then the first fieldset/field. The note must be read **before** any input. 📸 `16874-TC2-vo-order.png`.
3. **16875-TC2 (group announced):** `Tab` into the first card field. **Expected:** *"Payment details, group"* context is announced along with the field (wording varies: "Payment details, group" may precede or wrap the field announcement). `Tab` onward through remaining card fields — the group name is **not** repeated per field. Then `Tab` into the first billing field → *"Billing Address Details, group"* announced once. 📸 both → `16875-TC2-vo-group-payment.png`, `16875-TC2-vo-group-billing.png`.
   - **FAIL if** no group context is ever announced, or it repeats on every field (nested/broken fieldset).
4. **16874-TC3 ("(required)" on iframe fields):** `Tab` to Card Number. **Expected utterance includes** *"Card Number (required)"*. Same for Expiration and CVV. 📸 `16874-TC3-vo-required.png`.
   - Visual: "(required)" must NOT be visible on screen next to the label (if visible, `VisuallyHidden` regressed). Console **Snippet C** cross-checks: `hasHiddenRequired: true` for exactly the card/expiry/CVV labels.
   - Non-iframe fields (billing City etc.): no hidden suffix — select the field in Elements → Accessibility pane shows `Required: true` from `aria-required`.
5. **16873-TC3 (specific error spoken):** with the error state still present, `Tab` away from and back to Card Number. **Expected utterance:** label + "(required)" + invalid state + **the full suggestion text** — e.g. *"Card Number (required), invalid data, edit text — Enter a valid card number"*. Hearing only "invalid data" without the suggestion = **FAIL** (that is the pre-fix behavior). Repeat for Expiry and CVV. 📸 caption per field → `16873-TC3-vo-cardnumber.png` etc.
   - ⚠ Utterance shape differs between native fields (cardholder/billing — full aria wiring) and iframe fields (error node adjacent + label channel). Record what you hear for both kinds.
6. `Cmd+F5` off.

### S2.5 — 16875-TC3 — native validation suppressed (~3 min) — AUTO-DONE; quick re-confirm

1. Form empty. Click into the billing **City** input. Press `Enter` (physical key).
2. **Expected:** NO native browser bubble ("Please fill out this field"), no reload, URL unchanged; only the SDK inline errors appear/remain.
3. Console: `document.querySelector('form').noValidate` → `true`.
4. Full-submit sanity: fill everything (use **`Pre-fill fields`**, then card `4242 4242 4242 4242` / `12/28` / `123`), click **Submit** → console shows `[validateHandler] {valid: true}` then `[tokenizeHandler]`/`[submitHandler]` with a `tok_…` — proves the form wrapper didn't break tokenization.

### S2.6 — Spanish pass (~10 min) — HUMAN

1. Open `packages/payment-tokenization/demo/App.tsx`, find the `<TokenForm …>` props (~line 190), change `lang="en"` → `lang="es"`. Save; the page hot-reloads. **Do not commit** (`git status` must be clean at session end).
2. Verify against **R1 Spanish column** (copy/paste):
   - Note: `Los campos marcados con * son obligatorios`.
   - Empty submit → `Introduzca un número de tarjeta válido`, `Introduzca una fecha de vencimiento válida (MM/AA)` (**MM/AA**, not MM/YY), CVV and cardholder messages per R1; billing fields → `Campo obligatorio`.
   - Branch regression fix: a non-card invalid input shows `Entrada no válida` (was untranslated English pre-branch).
   - Legends in Spanish.
3. Optional VO spot-check: card label suffix announced as "(obligatorio)" (English TTS pronunciation is fine; the string matters).
4. **FAIL if** anything renders as a raw key or falls back to English.
5. Revert the edit (`git checkout -- packages/payment-tokenization/demo/App.tsx`), confirm hot reload back to English.

### S2.7 — Tokenex path (if unblocked)

Click **`Property 923344 (Dlocal)`**. If the config loads (fresh token in place): repeat S2.3 (expect the **mapped** invalid strings, not gateway-native), S2.4 items 4–5, and the CVV conditional — **923344 is confirmed `requireCvvForPayment: false`** (live payments-configuration, 2026-07-08), so the CVV field renders optional and its label must NOT carry "(required)" (Snippet C: `hasHiddenRequired: false` for CVV). If blocked at 401: log `N/A(expired demo token)` and cover Tokenex in Session 3/4.

### S2.8 — axe scan (~10 min)

1. Form rendered, English, no error state. Chrome toolbar → Extensions → **axe DevTools** → open DevTools (`Cmd+Option+I`) → "axe DevTools" tab → **Scan ALL of my page**.
2. **Expected zero violations on the form** for: `label`, `label-title-only`, `fieldset-legend`, `group-labeledby`, `tabindex`, `aria-hidden-focus`, `duplicate-id-aria`. (Demo-page violations outside the form — e.g., the demo's own bare radio labels — are out of scope; note them but don't fail.)
3. Export: "Save Results" → JSON → `evidence/paym-16872/axe-surfaceA-branch.json`.
4. Strongest evidence: `git stash && git checkout main`, rebuild, scan again → `axe-surfaceA-main.json`, then return (`git checkout feat/PAYM-16872-wcag-payment-form && git stash pop`). The form-related violations should exist on main and vanish on the branch.

---

# SESSION 3 — Surface C: Booking Engine with the branch SDK (audited surface — closes the SDK tickets) (~75–90 min)

### S3.0 Build and link (~20 min)

1. In `payment-sdk-workspaces` on the branch (S2.0 step 1): run `./psw beng` (alias for `script/install-sdk-in-booking-engine.sh`, which wraps `install-sdk-in-external-package.sh --package bookingengine-front`). It clones/updates the BE as a sibling directory, builds `payment-sdk` + `payment-tokenization`, yalc-links the SDK into the BE, and watches for changes. **Follow the script's terminal output for the BE dev URL** (⚠ port printed at startup).
2. ⚠ Note: the local `bookingengine-front` checkout is currently on `fix/PAYM-16878-learn-more-aria-haspopup` — so a locally-served BE **will** show `aria-haspopup="dialog"` even though staging doesn't. Don't confuse local-BE observations with staging evidence for 16878.
3. Create a staging reservation: `./cb create-reservation` → property of the right gateway type (Stripe: 177070, 335459, or 196358; Tokenex/Dlocal: 923344 if BE-bookable — otherwise cover the Tokenex path on **PBL with 923344** in Session 4, it's in the PBL property list). Open the printed reservation URL **through the local dev host** per the script output.
   - **T&C modal, if it opens on the payment step:** agree past it — checkbox + confirm button per S1.1 step 5 (do NOT X/Esc, that navigates back). No booking is created by agreeing. Any R4 property, including 177070, is usable for this session.
4. **Branch-SDK check (mandatory):** once the payment step renders, DevTools Console:
   ```js
   !!document.querySelector('.RequiredFieldsNote')
   ```
   `true` = branch SDK live. `false` has **two** possible causes — distinguish before re-building:
   - **Wrong code path:** the BE renders the SDK form only when the `usePaymentSDK` LaunchDarkly flag is on (`isUsingPaymentSDK()` in `business-layer/utils/payment.ts` — the FF is the single source of truth since BENG-4066; also forced off inside iframes when `disablePaymentSDKOnIFrames` is on). **Verified 2026-07-09 in LaunchDarkly (project `booking-engine`): `use-payment-sdk` is ON with fallthrough → `true` on both `stage-ga` and `production`** — every property gets the SDK path, so on current flag state this cause should never occur. Kept as a safety net: console-filter for `PaymentSDK module visible` — the BE logs `isUsingPaymentSDK: true/false` on every render; if `false`, re-check the flag before rebuilding anything.
   - **Stale bundle:** `isUsingPaymentSDK: true` but no `.RequiredFieldsNote` → re-run `./psw beng`, hard-reload `Cmd+Shift+R`, re-check. Verify the yalc link: `grep payment-sdk ../bookingengine_front/package.json` → `file:.yalc/...`.

### S3.1 SDK ticket pass on the audited surface

Repeat, on the BE payment form (the sdk package's `CreditCardForm` — legends carry class `section-heading`, same three titles):

1. **S2.2** (structure + note; Contact section present here if configured) → 16875-TC1, 16874-TC1.
2. **S2.3** (error messages; submit button is the BE's pay/confirm button — on 177070 it is **"Confirm & Complete Booking"**) → 16873-TC1/TC2.
3. **S2.4** (the full VoiceOver block) → 16873-TC3, 16874-TC2/TC3, 16875-TC2. **These Surface-C VoiceOver results are what close the tickets.**
4. **S2.5** (native validation) → 16875-TC3.
5. Spanish: navigate to the same reservation URL with `/es/`: `https://hotels.cloudbeds-stage.com/es/reservation/<code>/payment` — re-check note, two error strings, legends (R1 Spanish column).
6. axe scan (S2.8 procedure) on the payment page → `axe-surfaceC-branch.json`.

### S3.2 — 16880 — HUMAN — radio double-focus (~20 min) — multi-method property required

Preconditions: property **177070** (card + PayPal — confirmed, R5) or a backup from the R5 table, reached on the **branch build** (S3.0 step 4 re-run on this property). If the T&C modal opens, agree past it (S1.1 step 5). Amount comfortably above trivial (PayPal min-amount constraint — R5). **Verify you're seeing the SDK accordion, not BENG's legacy one** (R5 "which surface" note): the method rows must contain SDK radio inputs — Snippet F must return entries. If it returns `[]`, you're on the legacy BENG path — run this section on **PBL** (Session 4, `./cb create-pbl --property-id 177070`) instead, which always renders the SDK accordion.

1. **TC4 first (cheap):** Console → **Snippet F**. **Expected:** every payment-method radio reports `tabIndex: -1`, `ariaHidden: "true"`. (The source: `AccordionHeader.tsx` renders Chakra `<Radio … as="div" inputProps={{ tabIndex: -1, 'aria-hidden': true }}>` inside an `AccordionButton` — the radio is a visual state indicator only.)
2. **TC1 — single tab stop:** click the address bar → `Tab` slowly into the page until the focus ring reaches the payment-method list. For each method row:
   - one `Tab` = ring on the **row** (accordion button);
   - next `Tab` = ring moves to the **next row or past the list** — never onto the inner radio circle as a separate stop.
   - Count presses aloud; any row needing **two** presses to leave = **FAIL** (that is the audit's exact finding).
   - `Shift+Tab` back through: one stop per row in reverse.
   - Optional written log: **Snippet G** after each press; the assembled list must contain each row once and **no** `input[type=radio]` entry.
3. **TC2 — SR parity:** VoiceOver on, caption panel on. `Tab` through the rows. **Expected:** each announced **once** as a button/row — no trailing *"…, radio button"* second announcement. Rotor `VO+U` → Form Controls: the method radios are **absent**; the accordion buttons are the entries. 📸 `16880-TC2-vo-rows.png`.
4. **TC3 — selection still works (regression):**
   - Keyboard: focus a collapsed row, `Enter` → expands, its radio dot fills, previous method collapses. Repeat with `Space` on another row.
   - Mouse: click a third row **directly on the radio circle itself** → selection/expansion must work (the click is handled by the surrounding `AccordionButton`; the input is inert).
   - The selected method's form fields render below and are Tab-reachable in visual order.
5. 📸 Record the whole walk → `16880-TC1-tab-walk.mov`.

### S3.3 Cross-cutting on Surface C

1. **Happy-path payment (release blocker):** English, valid data (R3), fill contact/billing, submit via **"Confirm & Complete Booking"**. DevTools → Network tab, filter `token`: the tokenize call fires **exactly once**, status 2xx; the reservation confirms. Console filter `error`: clean. Repeat once on a Tokenex property if available. 📸 `tc-9-happy-path` evidence. **A broken submit = stop everything; the `<form>` wrapper is the riskiest refactor in the diff.**
2. **Keyboard-only sweep:** from page top, `Tab` to the submit button. Focus order = visual order; visible ring at every stop; **no trap in the card iframes** — `Tab` must exit Card Number/Expiry/CVV (Tokenex iframes historically trap; this is the check that catches it).
3. **Visual diff:** open production BE checkout (any prod property, look only — no interaction) side-by-side; compare form layout at 100% and 200% zoom. Fieldset/legend/note additions must not shift spacing, borders, or heading typography.
4. **Both gateways render:** card-brand icon updates while typing `4111…` (Visa) then `5555…` (MC) into Card Number (the `CardBrandIcon` logic is adjacent to changed code in `TokenexIFrameControl`).

---

# SESSION 4 — Surface B: Pay By Link spot-check (~45 min)

1. In the monorepo on the branch: `./psw start` (alias `npm run start:pbl`) → serves **https://localhost:3000** with a self-signed cert — click **Advanced → Proceed to localhost (unsafe)**. Port override: `DEV_PORT` in `packages/pay-by-link/.env`.
2. Generate a live PBL: from the ai-workspace root, `./cb create-pbl` (wizard: property → reservation → amount → email; property `177070` is PBL-enabled). From the emailed/printed link `https://hotels.cloudbeds-stage.com/…#/<hash>`, take the path+hash and open `https://localhost:3000/<same path>#/<hash>` so the **local branch build** serves it.
3. Branch-build sanity: DevTools console — `window.__dev__` exists; editing any SDK source triggers a rebuild.
4. Run: S2.2 (structure), S2.3 (errors — PBL's pay button), one VoiceOver spot-check from S2.4 (card-number "(required)" + one error announcement), S2.5, and — if this property is your Tokenex or multi-method vehicle — S2.7 / S3.2 here.
5. Spanish on PBL reads the **browser locale**, not the URL: `open -na "Google Chrome" --args --lang=es --user-data-dir=/tmp/chrome-es`, open the same localhost URL in that instance, verify the R1 Spanish strings. (Skippable if Surfaces A+C both passed Spanish — mark `N/A(covered A/C)`.)
6. Happy-path payment once (S3.3 item 1 procedure) if not already done per-gateway on Surface C.

---

# SESSION 5 — Post-merge / post-release verification (SDK tickets + 16878 phase 2)

Run after PR #464 is approved+merged, `@cloudbeds/payment-tokenization` + `@cloudbeds/payment-sdk` are released, and consumers are bumped. **Full consumer list** (verified against local repo package.json files 2026-07-08):

| Package | Direct consumers |
|---|---|
| `@cloudbeds/payment-sdk` | bookingengine-front, pay-by-link (in-monorepo), **gx-whistle-guest** (`./psw whis` links locally) |
| `@cloudbeds/payment-tokenization` | payment-sdk (in-monorepo), **mfd-common**, **mfd-payments** — i.e., **MFD gets the form/fieldset/error changes directly**, on those repos' own bump cadence |

1. **Deployed-artifact check per consumer on stage** (source-level presence is NOT sufficient):
   - Open the stage BE payment page (no local server) → Console: `!!document.querySelector('.RequiredFieldsNote')` → `true`; Snippet A returns the fieldset structure.
   - Open a stage PBL link → same two checks.
   - Open the GX guest flow payment step (gx-whistle-guest consumer) → same checks.
2. **Smoke pass** on stage BE: S2.3 step 2 (empty-submit errors), S2.2 visual note, one Tab-walk over the method list (16880-TC1 short form).
3. **MFD regression smoke (payment-tokenization direct consumers):** after mfd-common / mfd-payments bump the package, open an MFD payment form on stage (e.g., a reservation's add-card/payment drawer at `https://hotels.cloudbeds-stage.com/connect/177070#/reservations`) and confirm: form renders, `Fields marked with * are required` note present, fieldset layout doesn't shift MFD styling, empty-submit shows the specific card-field errors. This is a **regression** check (the epic's scope is the BE payment page), but the PT changes land in MFD markup regardless.
4. **Prod smoke before AudioEye re-verification:** the audit ran against **prod** (`hotels.cloudbeds.com`). After the release reaches prod, do a 10-minute read-only pass on a prod BE payment page (no payment submission): note visible, fieldset structure (Snippet A), Learn More button attributes (Snippet H), single Tab-walk over the method rows. Only after this passes should the epic comment ask Marcos/Farrah to schedule AudioEye re-verification.
5. **16878-TC4** (after #1594 merges AND deploys):
   - Stage BE checkout → Console → **Snippet H** → `haspopup: "dialog"`.
   - VoiceOver on → Tab to "Learn more" → **utterance now includes a popup hint**, e.g. *"Learn more about secure payment, button, dialog popup"* (exact wording varies by macOS version; any dialog/popup hint = PASS). 📸 caption → `16878-TC4-haspopup.png`.
   - Then 16878 meets closure criteria.
4. Transition 16873/74/75/80 per §17 with PR + evidence links; then the epic (§17 last row).

---

# Results, blockers, sign-off

## §16. Consolidated results log

`PASS` / `FAIL` / `N/A(reason)` + tester + date + gateway/property. Prefilled = automated run 2026-07-07 (PinchTab headless; Surface A = Stripe 335459; staging BE = 177070). **HUMAN rows require a named human tester.**

| TC | Kind | Surface A (PT demo) | Surface B (PBL) | Surface C / staging BE | Notes |
|---|---|---|---|---|---|
| 16873-TC1 required errors | auto+human | PASS 2026-07-07 (auto, Stripe) | | | |
| 16873-TC2 invalid errors | auto+human | PASS 2026-07-07 (auto, Stripe) | | | Stripe-native messages on invalid values = by design |
| 16873-TC3 VO error announcement | HUMAN | | | | |
| 16873-TC4 gateway matrix | auto+human | PARTIAL — Stripe only; Tokenex 401 | | | |
| 16874-TC1 visible note | auto | PASS 2026-07-07 (incl. 200% zoom) | | | |
| 16874-TC2 VO reading order | HUMAN | | | | DOM-proxy passed 2026-07-07 |
| 16874-TC3 VO "(required)" | HUMAN | | | | DOM-proxy passed 2026-07-07 |
| 16875-TC1 DOM structure | auto | PASS 2026-07-07 (Contact absent on demo — allowed) | | | |
| 16875-TC2 VO group announced | HUMAN | | | | **never run anywhere** |
| 16875-TC3 native validation suppressed | auto+human | PASS 2026-07-07 (submit → `tok_…`) | | | |
| 16876-TC1 Tab reachability | HUMAN | — | — | | |
| 16876-TC2 Enter/Space activation | HUMAN | — | — | | **core reopened gap** |
| 16876-TC3 VO role+name | HUMAN | — | — | | |
| 16876-TC4 DOM | AUTO-DONE | — | — | PASS 2026-07-07 | |
| 16877-TC1 VO descriptive name | HUMAN | — | — | | |
| 16877-TC2 rotor out-of-context | HUMAN | — | — | | |
| 16877-TC3 DOM | AUTO-DONE | — | — | PASS 2026-07-07 | |
| 16878-TC1 focus into dialog | HUMAN | — | — | | auto-observed PASS 2026-07-07; human re-witness required |
| 16878-TC2 VO dialog announced | HUMAN | — | — | | |
| 16878-TC3 Esc + focus return | HUMAN | — | — | | auto-observed PASS 2026-07-07 (Esc delivery worked) |
| 16878-TC4 aria-haspopup post-merge | DOM+HUMAN | — | — | | blocked on #1594 merge+deploy |
| 16879-TC1 page sweep | HUMAN | — | — | | auto sweep PASS 2026-07-07 (single instance) |
| 16880-TC1 single tab stop | HUMAN | N/A (no method selector) | | | use 177070 (card+PayPal, confirmed — R5); PBL is the surest SDK-accordion surface |
| 16880-TC2 SR parity | HUMAN | N/A | | | |
| 16880-TC3 selection works | HUMAN | N/A | | | |
| 16880-TC4 DOM attrs | DOM | N/A | | | |
| Happy-path payment | HUMAN | | | | per gateway; release blocker |
| Keyboard sweep | HUMAN | | | | iframe trap check |
| Spanish pass | HUMAN | | | | B skippable if A+C pass |
| axe scan | auto | | | | export JSON; before/after vs main |
| Visual diff | HUMAN | | | | 100% + 200% |
| Both gateways render | HUMAN | | | | card-brand icon check |

## §17. Sign-off — Jira transition mapping

| Ticket | May move to Closed when |
|---|---|
| 16873, 16874, 16875 | HUMAN TCs witnessed on Surface C + Tokenex coverage recorded + PR #464 merged, released, fix confirmed in deployed stage bundles (Session 5) |
| 16880 | TC1–TC3 witnessed on a multi-method property + same release gate |
| 16876, 16877, 16879 | Session 1 HUMAN TCs witnessed; evidence on ticket (no release gate) |
| 16878 | Session 1 phase 1 + #1594 merged/deployed + TC4 on the built artifact |
| Epic 16872 | All 8 children Closed → epic transition + correction comment (#106–#109 were bookingengine-front fixes, not SDK) + notify Marcos/Farrah in [#payments_devs](https://cloudbeds.slack.com/archives/C04S9Q9JPA4/p1782324407333369) for AudioEye re-verification |

## §18. Known blockers

| Item | Impact | Unblock |
|---|---|---|
| Demo `apiToken` expired Oct 2024 (`demo/App.tsx` ~line 55) | Tokenex 401 on Surface A | Fresh staging token (don't commit) or cover Tokenex on B/C |
| ~~T&C modal blocks 177070's payment page~~ **RESOLVED 2026-07-09** | Payment page fully testable | The modal's Agree path (checkbox + confirm button) keeps you on the page; only X/Esc navigates back. Verified in source that agreeing does not create a booking. Procedure: S1.1 step 5 |
| Synthetic key events untrusted | Enter/Space can never be automated | Physical keyboard for all HUMAN steps |
| ~~Multi-method staging property unidentified~~ **RESOLVED 2026-07-08** | 16880 can run | §R5: 177070 (card+PayPal) primary; 335459, 196358 backups; 923344 (card+prompt_pay) non-PayPal option. Watch the amount ≥ PayPal min constraint and the SDK-vs-legacy-accordion path note |
| PR #464 unmerged | SDK results are branch-build; re-confirm post-release | Session 5 |
| PR #1594 unmerged | 16878 phase 2 blocked | Review → merge → deploy → S5.3 |
| Local bookingengine-front is on `fix/PAYM-16878-…` | Local BE shows `aria-haspopup` that staging lacks | Only staging observations count for 16878 pre/post-merge state |

## §18a. Conscious scope limitations (stated, not hidden)

| Limitation | Rationale / mitigation |
|---|---|
| **VoiceOver only** — no NVDA/JAWS pass | AudioEye's audit methodology may include Windows screen readers. VoiceOver on the corrected native-semantics markup (`button`, `fieldset`/`legend`, `aria-describedby`) is strong evidence, but if AudioEye re-verification fails on NVDA-specific behavior, that's the first place to look. A Windows/NVDA pass is optional hardening, not a closure gate here. |
| **Chrome only** | All DevTools snippets assume Chrome. Known quirk: VoiceOver announcements are occasionally flaky in Chrome — **before recording a VO FAIL, cross-check the same step in Safari**; if Safari announces correctly, log as PASS with a "Chrome+VO flake" note. |
| **Desktop viewport only** | Matches the audit. Mobile/responsive is out of scope for this epic. |
| **No real payment on Learn More session** | Session 1 never submits a booking; only Session 3/4 happy-path submits, on staging with test cards. |
| ~~BE SDK path assumed on prod~~ **VERIFIED 2026-07-09** | `use-payment-sdk` is ON with fallthrough → `true` in both `stage-ga` and `production` (LaunchDarkly project `booking-engine`). The prod smoke (Session 5) re-confirms at release time. |

## §19. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Demo won't start: `EACCES 0.0.0.0:80` | Port 80 privileged — set `port: 8090, host: 'localhost'` in `demo/webpack.demo.js` (local only) |
| Demo renders nothing after picking a property | Property-config call failed (expired token) — see S2.0 step 5 workarounds; watch the Network tab for the 401 |
| PBL cert warning | Self-signed — Advanced → Proceed |
| BE doesn't reflect branch changes | Stale bundle — `!!document.querySelector('.RequiredFieldsNote')` false → re-run `./psw beng`, `Cmd+Shift+R`; check yalc `file:.yalc/...` in the BE package.json |
| `.RequiredFieldsNote` still absent after rebuild | Not a bundle problem — the `usePaymentSDK` LaunchDarkly flag is off for your property/context. Console-filter `PaymentSDK module visible` → `isUsingPaymentSDK: false` confirms it. Fix the flag; also check you're not inside an iframe with `disablePaymentSDKOnIFrames` on |
| Method accordion shows no SDK radios (Snippet F → `[]`) | You're on BENG's legacy `InternalPaymentComponent` accordion, not the SDK's — 16880's fix doesn't apply there. Same `usePaymentSDK` flag check as above, or run 16880 on PBL |
| `npm test` Playwright error | `npx playwright install chromium` once |
| `npm test` `EPERM mkdir /private/tmp/jest_*` | Sandboxed shell — normal terminal |
| VoiceOver reads too much/too little | Reset verbosity defaults; rely on the caption panel for exact strings |
| Spanish shows English on PBL | Locale-based — use the `--lang=es` isolated Chrome profile |
| Reservation link expired | `./cb create-reservation` for a fresh one |
| Staging redirects to login | Re-auth (or `./cb open-property`) before trusting any result |

## §20. Effort and order

| Session | Time | Yields |
|---|---|---|
| 1 — Staging BE Learn More | ~25–30 min | Closes 16876/16877/16879 + 16878 phase 1 — **do first, no build needed** |
| 2 — Surface A demo | ~60–75 min | 16873/74/75 VoiceOver evidence, Spanish, axe |
| 3 — Surface C BE branch | ~75–90 min | Authoritative SDK results + 16880 + happy path |
| 4 — Surface B PBL | ~45 min | Spot-check + gaps (Tokenex/multi-method if not covered in 3) |
| 5 — Post-merge | ~30 min | Release gate for 16873/74/75/80 + 16878-TC4 |
| **Total hands-on** | **≈ 4–4.5 hrs** | |
