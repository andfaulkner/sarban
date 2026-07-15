# PAYM-16872 — WCAG Series: Consolidated Total Test Plan — Click-by-Click Execution Edition (All 8 Tickets)

**Date:** 2026-07-09 (v4 — post gap-hunt: 33 findings from a 7-agent code/diff/WCAG/locale/release audit folded in; every claim spot-verified against source)
**Epic:** [PAYM-16872](https://cloudbeds.atlassian.net/browse/PAYM-16872) — WCAG Legal Compliance Issues
**Deadline:** July 22, 2026
**Supersedes for execution:** [SDK-fixes test plan](./paym-16872-wcag-fixes-test-plan.md) (retained for its §12 historical results log, referenced by PR #464).
**Companion docs:** [completion plan](./paym-16872-wcag-completion-plan.md) · [Learn More automated verification](./paym-16872-learn-more-verification.md) · [browser test run](./paym-16872-claude-in-chrome-test-run.md) · [investigation](./paym-16872-investigation.md)
**Source audit:** AudioEye Expert Accessibility Audit, hotels.cloudbeds.com, completed June 15, 2026 — Payment page (`https://hotels.cloudbeds.com/en/reservation/5yRMlr/payment`).

Organized as **five executable sessions** — ordered scripts of exactly what to type, click, and observe. Facts marked ⚠ are environment-dependent, verified as of the date shown; re-check if running later.

> **v4 headline findings (read before testing):**
> 1. **PAYM-16879's actual code fix was untested until now.** BENG-4058's #109 remediation is distinct aria-labels on the two PropertyInfo "Read More" buttons — the previous plan only swept for "Learn more" text. New 16879-TC2.
> 2. **A second identical "Learn more" button is EXPECTED on the payment page** (SDK card slot) — the old "exactly one" expectation would have produced a false FAIL. S1.7 rewritten.
> 3. **The asterisk-contrast fix in PR #464 never reaches the Booking Engine or GX** — both pass their own theme to `PaymentElement`, which *replaces* (not merges) the SDK default theme containing `requiredIndicator: error.600`. Pre-release code action required (§17a). New 16874-TC4 with per-surface expectations.
> 4. **Session 3's Spanish step previously pointed at the staging host** — which serves the released (fix-less) SDK. Guaranteed false FAIL. Now uses the local dev host.
> 5. **S3.3's old order destroyed its own test fixture** — the happy-path payment confirmed the reservation before the keyboard sweep/visual diff ran. Reordered.

---

## Purpose and evidence rules

An automated run on 2026-07-07 verified part of this series by headless-browser DOM inspection; three tickets were closed on that basis and have been **reopened to In Review** — automation cannot deliver trusted keyboard events or hear screen-reader output.

**Guiding rule:** a finding from a manual expert audit closes only on evidence of equivalent strength — a human witnessing real keyboard input and real screen-reader output. DOM inspection is supporting evidence, never the sole basis for closing keyboard/SR findings.

| Label | Meaning |
|---|---|
| **HUMAN** | Requires a human at a physical keyboard / real VoiceOver. Never fill these cells from automation. |
| **AUTO-DONE** | Automation produced a passing result on 2026-07-07 (prefilled in §16). |
| **DOM** | DevTools inspection; anyone may do it. |
| **OBSERVE** | Record what happens; the disposition rule in the TC decides PASS/FAIL/flag. |

## Ticket index and current state (verified 2026-07-09)

| Ticket | Finding | WCAG | Impact | Fix vehicle | Jira status | Outstanding |
|---|---|---|---|---|---|---|
| [PAYM-16873](https://cloudbeds.atlassian.net/browse/PAYM-16873) | #103 Generic error message | 3.3.3 (AA) | High | [SDK PR #464](https://github.com/cloudbeds/payment-sdk-workspaces/pull/464) — open, 10/10 CI green, reviewer `rbilash`, no approval | In Progress | VO announcement; Tokenex + Adyen paths; Surfaces B/C; release gate |
| [PAYM-16874](https://cloudbeds.atlassian.net/browse/PAYM-16874) | #104 No mandatory-fields instruction | 3.3.2 (A) | Medium | SDK PR #464 | In Progress | VO reading order + "(required)"; asterisk contrast (16874-TC4, incl. BE/GX theme gap §17a); release gate |
| [PAYM-16875](https://cloudbeds.atlassian.net/browse/PAYM-16875) | #105 Missing form grouping | 1.3.1 (A) | Very High | SDK PR #464 | In Progress | VO group announcement (all three fieldsets incl. Contact); headings-rotor observation; release gate |
| [PAYM-16876](https://cloudbeds.atlassian.net/browse/PAYM-16876) | #106 Learn More not keyboard operable | 2.1.1 (A) | Very High | BENG-4058 (merged, live on stage) | **In Review** | Human Tab/Enter/Space + VO role |
| [PAYM-16877](https://cloudbeds.atlassian.net/browse/PAYM-16877) | #107 Non-descriptive link text | 2.4.4 (A) | Very High | BENG-4058 | **In Review** | VO announcement; locale check (S1.4b) |
| [PAYM-16878](https://cloudbeds.atlassian.net/browse/PAYM-16878) | #108 Dialog announcement/focus | 4.1.2 (A) | High | [BEng PR #1594](https://github.com/cloudbeds/bookingengine-front/pull/1594) — open, CI green, `REVIEW_REQUIRED` | In Progress | VO dialog + reverse focus-wrap; post-merge tag-deploy + `aria-haspopup` artifact check |
| [PAYM-16879](https://cloudbeds.atlassian.net/browse/PAYM-16879) | #109 Identical link text | 2.4.4 (A) | High | BENG-4058 | **In Review** | Learn More sweep (two-instance rule) **+ Read More distinct-label check (the actual fix — new)** |
| [PAYM-16880](https://cloudbeds.atlassian.net/browse/PAYM-16880) | #110 Radio focused twice | 2.4.3 (A) | High | SDK PR #464 | In Progress | Entire ticket untested — multi-method property on B/C; aria-expanded state conveyance |

Check PR state any time:

```bash
gh pr view 464  --repo cloudbeds/payment-sdk-workspaces --json state,reviewDecision,mergedAt
gh pr view 1594 --repo cloudbeds/bookingengine-front    --json state,reviewDecision,mergedAt
```

---

# Reference data (used by every session)

## R1. Exact expected strings — copy/paste, do not retype or eyeball accents

| Key | English | Spanish |
|---|---|---|
| `requiredFieldsNote` | `Fields marked with * are required` | `Los campos marcados con * son obligatorios` |
| `requiredLabel` | `(required)` | `(obligatorio)` |
| `cardNumberInvalid` | `Enter a valid card number` | `Introduzca un número de tarjeta válido` |
| `cardExpireInvalid` | `Enter a valid expiration date (MM/YY)` | `Introduzca una fecha de vencimiento válida (MM/AA)` |
| `cvvInvalid` | `Enter the 3 or 4 digit security code from your card` | `Introduzca el código de seguridad de 3 o 4 dígitos de su tarjeta` |
| `cardholderNameRequired` | `Enter the cardholder name as it appears on the card` | `Introduzca el nombre del titular tal como aparece en la tarjeta` |
| `requiredField` (fallback, pre-existing) | `Required field` | `Campo obligatorio` |
| `invalidField` (pre-existing; es fixed on branch) | `Invalid input` | `Entrada no válida` — **code-inspection only**: reachable solely as the unmapped-Tokenex-field fallback, and both Tokenex iframe fields are mapped. Do not hunt for it. |
| `invalidDate` (pre-existing; es fixed on branch) | `Invalid date` | `Fecha no válida` — **dead key**: `ExpiryControl` now uses `cardExpireInvalid`; zero runtime callers (verified). Cannot and need not be observed in UI. |

**Section legends — source differs by surface (false-FAIL trap):**

| Surface | Legend source | English | Spanish |
|---|---|---|---|
| A (PT demo — no `labels` override) | SDK built-ins | Contact information · Payment details · Billing Address Details | Información de contacto · **Detalles del pago** · **Dirección de facturación** |
| C (BE — `getPaymentLabels(lang)` overrides SDK via `labels` prop, highest precedence) | BE translations | identical to SDK English | Información de contacto · **Datos de pago** · **Detalles de la dirección de facturación** |

English is identical in both sources; only Spanish diverges. Assert the correct column per surface.

**Learn More / Read More (bookingengine-front):**

| Control | Visible text | Accessible name (`aria-label`) |
|---|---|---|
| Secure-payment Learn More (`data-testid="secure-payment-learn-more"`) | `Learn more` | `Learn more about secure payment` |
| PropertyInfo description Read More | `Read More` | `Read More about the property` |
| PropertyInfo T&C Read More | `Read More` | `Read More about the terms and conditions` |
| Learn More dialog | — | `Secure Online Payment` |

⚠ **Locale caveat (verified 2026-07-09):** `learn-more-about-secure-payment` exists only in the BE's en-US, pt-BR, and tr-TR locale files (of 34); the read-more keys are similarly sparse. On other locales the aria-label falls back to English while the visible text is localized (e.g. es "Más información") — see S1.4b.

**Asterisk color (16874-TC4):** the PR #464 fix sets `requiredIndicator: { color: 'error.600' }` = `#B64149` = `rgb(182, 65, 73)` (≥4.5:1 on white). Failing pre-fix colors: Chakra default red.500 `rgb(229, 62, 62)` (#E53E3E, ≈4.1:1) and theme error.500 `rgb(243, 86, 93)` (#F3565D, ≈3.3:1). Per-surface expectations in the TC — the fix does NOT reach every surface.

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
| Cardholder name | `Test Tester` |
| Contact/billing filler | `John Doe`, `john.doe@example.com`, `123 Main St`, `Los Angeles`, `90001`, `US`, `California` |
| Guest-details phone (BE requires it; added 2026-07-10) | `2135550100` |
| 177070 custom field "TEST CFN - no invoice" (required) | any text, e.g. `test` |

## R4. Properties

| Property | Gateway | Used for | Notes |
|---|---|---|---|
| **177070** — "Home sweet home" (stage) | Stripe Platform / CBPay | Staging BE Learn More session; **multi-method (card + PayPal)** | Payment step auto-opens the T&C modal — **agree to proceed** (S1.1 step 6); fully testable |
| **335459** — "Alona TEST onboarding US" (stage) | Stripe Platform / CBPay | Surface A demo (Stripe radio); **multi-method (card + PayPal)** | Demo apiToken is scoped to this property |
| **196358** — "Canada Stripe Onboarding" (stage) | Stripe Platform / CBPay | Multi-method backup (card + PayPal) | |
| **923344** — "Vanilla Villas dLocal" (stage) | DLocal (region `th`) | Tokenex path (16873-TC4); CVV-optional check; **multi-method (card + prompt_pay)** | `requireCvvForPayment: false` (verified live) |
| **176970** — "Godzilla Drunk" (stage) | **Adyen (CBPay)** | Adyen path check (S4.6) — `CardInputControl` changes | Backup Adyen: 3358057265893428 "Kennedy Rodriguez" (US2) |
| **Prod vehicle** — the property behind the audited URL `hotels.cloudbeds.com/en/reservation/5yRMlr` | — | Session 5 prod smoke | ⚠ Confirm with Marcos/Farrah which Cloudbeds-owned prod property to use; read-only, never submit |

## R5. Multi-method properties for 16880 — CONFIRMED (verified live 2026-07-08)

The SDK's payment-method accordion (`PaymentElement` → `AccordionHeader` radio rows — where 16880's fix lives) renders when the property's settings return 2+ `paymentMethodConfigurations`. Verified against `https://api.us1.cloudbeds-stage.com/payments-configuration/v1.0/property?propertyId=<id>` (unauthenticated GET, `X-Property-Id` + `Origin` headers):

| Property | `payment_method` | PayPal status | Verdict |
|---|---|---|---|
| **177070** | card + pay_pal | VERIFIED, TEST | **Primary** — same property as Session 1; PBL-enabled |
| **335459** | card + pay_pal | VERIFIED, TEST | Backup; demo's Stripe property |
| **196358** | card + pay_pal | VERIFIED, TEST | Backup |
| 199538 | card + pay_pal | **INCOMPLETE** | Avoid |
| **923344** | card + prompt_pay | n/a | Non-PayPal alternative |

(Source trail: [#payments_devs thread](https://cloudbeds.enterprise.slack.com/archives/G01ED169CQY/p1778674339726629) lists the stage PayPal properties and the paired sandbox buyer `sb-sp03k29776465@personal.example.com`; 177070/923344 confirmed directly.)

**Which surface shows the SDK accordion:** PBL always (passes no method restriction). BE: verified 2026-07-09 — the `use-payment-sdk` flag is ON with fallthrough → `true` on both stage-ga and production (LaunchDarkly project `booking-engine`), so every property gets the SDK accordion. Snippet F returning radio entries confirms it (troubleshooting §19 if `[]`). **Amount caveat:** the SDK filters methods by min/max-amount constraints; PayPal has a min — use amounts $50+ and check the amount before suspecting property config (on 177070: "Only boys" is \$35.27 — too low; "Deluxe Queen" \$59.96 works).

**Row-count reality (witnessed 2026-07-10 on 177070, \$59.96):** the BE payment page renders **five** rows — Credit Card, PayPal, Bank Transfer, Apple Pay, Google Pay (`card`, `pay_pal`, `ebanking`, `apple_pay`, `google_pay`) — the API's 2 configured methods **plus client-side wallet/bank rows**. Anywhere this plan says "two method rows" for 16880, expect 5 on 177070. Snippet L initial state: ALL rows `aria-expanded="false"` until a method is selected; exactly one `"true"` after selection. Snippet F on **released-SDK staging** shows the pre-fix state (`tabIndex: 0`, `ariaHidden: null` — the audit's bug, still live); the fixed values (`-1`/`"true"`) appear only on branch builds/post-release.

## R6. VoiceOver quick reference

| Action | Keys |
|---|---|
| Toggle VoiceOver | `Cmd+F5` (or triple-press Touch ID) |
| VO modifier | `Ctrl+Option` (written "VO") |
| Read next / previous | `VO+Right` / `VO+Left` |
| Enter / leave a group | `VO+Shift+Down` / `VO+Shift+Up` |
| Rotor | `VO+U`; `←`/`→` switches list (Form Controls / Buttons / Links / **Headings**); `↑`/`↓` moves; `Esc` closes |
| Activate item | `VO+Space` |
| **Caption panel (evidence!)** | `VO+Shift+C` — screenshot it (`Cmd+Shift+4`) for every asserted utterance |

Before starting: VoiceOver Utility → Verbosity → defaults. Use Chrome; if an announcement seems missing, cross-check in Safari before logging FAIL (§18a).

## R7. Evidence and logging conventions

- Directory: `docs/tickets/paym/evidence/paym-16872/`. Filenames `<ticket>-<tc>-<short>.png`; recordings via `Cmd+Shift+5`.
- Every VoiceOver assertion → caption-panel screenshot. Every keyboard assertion → focus-ring screenshot or recording.
- axe scans → export JSON, attach to the **child ticket**.
- Each result: tester, date, surface, gateway + property ID, browser + macOS version.
- Failures: follow **§18b (failure protocol)** — evidence per this section, ticket back to In Progress, scoped retest.
- Learn More-ish failures during SDK testing → log against 16876–16879 (pre-existing) and vice versa.
- **PR #464 references the old plan's §12 log.** Mirror §16's SDK rows there, or update the PR body once to point here — don't let them diverge silently.

## R8. DevTools console assertion snippets

Paste into DevTools Console (`Cmd+Option+J`). Cross-checks for humans, not substitutes for HUMAN steps.

**Snippet A — form/fieldset/legend structure (16875-TC1):**

> Updated for the `role="form"` landmark implementation (commit `d7d6f6e7`): the SDK renders `div[role="form"][aria-label]`, **not** a native `<form>`. `sdkRendersNativeForm` must be `false` — a bare `document.querySelector('form')` may still match the *host page's* form on BE/PBL, which is fine and ignored here.

```js
(() => {
  const form = document.querySelector('[role="form"]');
  const fieldsets = [...(form?.querySelectorAll('fieldset') ?? [])];
  return {
    hasFormLandmark: !!form,
    ariaLabel: form?.getAttribute('aria-label'),
    sdkRendersNativeForm: !!form?.querySelector('form')
      || form?.closest('form')?.className?.includes('PaymentCardForm') === true,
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
  const note = [...document.querySelectorAll('[role="form"] p, [role="form"] div')]
    .find(el => /Fields marked with \* are required/.test(el.textContent));
  const firstControl = document.querySelector(
    '[role="form"] input, [role="form"] select, [role="form"] iframe, [role="form"] [tabindex="0"]');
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

**Snippet G — current focus (paste after each Tab for a written focus log):**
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

**Snippet I — "Learn more" instances sweep (16879-TC1):**
```js
(() => {
  const rx = /learn\s*more/i;
  const els = [...document.querySelectorAll('a, button, [role=button], [role=link]')]
    .filter(el => rx.test(el.textContent));
  return {
    bodyMatches: (document.body.innerText.match(new RegExp(rx, 'gi')) || []).length,
    interactive: els.map(el => ({
      tag: el.tagName, text: el.textContent.trim(),
      label: el.getAttribute('aria-label'), testid: el.getAttribute('data-testid'),
    })),
  };
})()
```

**Snippet J — asterisk color (16874-TC4):**
```js
[...new Set([...document.querySelectorAll('.chakra-form__required-indicator')]
  .map(el => getComputedStyle(el).color))]
```

**Snippet K — Read More distinct labels (16879-TC2):**
```js
[...document.querySelectorAll('button, [role=button], a')]
  .filter(el => /read\s*more/i.test(el.textContent))
  .map(el => ({ text: el.textContent.trim(), label: el.getAttribute('aria-label') }))
```

**Snippet L — method-row name/state (16880-TC4 addendum):**
```js
[...document.querySelectorAll('.TabButton, [class*="TabButton"]')].map(b => ({
  name: b.textContent.trim().slice(0, 40),
  expanded: b.getAttribute('aria-expanded'),
}))
```

---

# SESSION 1 — Staging Booking Engine: Learn More group (16876, 16877, 16878 phase 1, 16879)

**No build required — BENG-4058 is live on staging. ~35–40 min. Closes three In Review tickets + 16878 phase 1. Do this session first.**

### S1.0 Preconditions

1. Chrome open, VoiceOver OFF for now.
2. Logged in to staging: open `https://hotels.cloudbeds-stage.com` — if redirected to login, sign in (or `./cb open-property`).
3. Check PR #1594 state (sets S1.6 expectations): `gh pr view 1594 --repo cloudbeds/bookingengine-front --json state,mergedAt`. OPEN as of 2026-07-09 → staging lacks `aria-haspopup`.

### S1.1 Reach the Booking Engine checkout — **flow re-walked live 2026-07-10; follow exactly**

1. Navigate to `https://hotels.cloudbeds-stage.com/reservation/QuHmMz` (property **177070**; redirects to `/en/reservation/QuHmMz?currency=usd`). ⚠ This is the **"Search availability" landing page — it has NO Reservation Summary sidebar and NO "Learn more"**; you must progress through the flow before the control exists. (⚠ `./cb create-reservation` is broken as of 2026-07-10 — see §18; you don't need it for this session: the checkout flow itself is the test fixture and no reservation is created until a payment is submitted.)
2. Date picker: any future check-in/check-out one night apart → **Search**.
3. Room list ("Choose your room"): click **Add** on a room — a Quantity/Adults/Children popover opens → **Confirm**. ⚠ **Rate trap:** "Only boys / Flexible 4 Day" is **$35.27 — below PayPal's $50 minimum** and will hide the PayPal row later (16880). Use **"Deluxe Queen / Flexible 4 Day" ($59.96 total)**. Room cards use "View details …" links — not "Learn more" (relevant to 16879).
4. **The Reservation Summary sidebar (with shield icon, "Secure Online Payment", underlined "Learn more") appears as soon as a room is added — on this same room-list page**, and persists on guest details and payment. Snippet H works from here onward (verified 2026-07-10: `BUTTON`/`button`/label `Learn more about secure payment`/`haspopup: null`/`tabIndex: 0`). Click **Book Now** to continue to guest details.
5. **Guest details ("Add Guests") — two required items the form does not advertise upfront (both verified live on 177070):**
   - Standard fields: use R3 filler. **Phone is required** — use `2135550100` (added to R3).
   - **"TEST CFN - no invoice"** — a required property-specific custom field under "Additional Information"; enter any text (e.g. `test`).
   - **"Add extra flexibility" (Cancel for Any Reason)** — a required choice rendered by a **Hopper HTS widget inside a cross-origin iframe** (177070 is an HTS test property). Pick **"No thanks, I don't want to add this option"** (keeps the total \$59.96; "Yes" adds \$5). ⚠ Automation note: synthetic clicks inside this iframe do not register; keyboard works (focus the widget, `Tab` + `Space`/arrows). For the keyboard sweep (S3.3) note this iframe is an extra Tab stop.
   - Click **Continue**.
6. **T&C modal on the payment step — how to get past it (WITNESSED 2026-07-10):** the payment step auto-opens a "Terms and Conditions" modal (`ModalCancelationPolicy`; the `show-terms-and-conditions-before-payment` flag is ON stage-wide and 177070 requires T&C acceptance). **Do NOT close it with X or Esc** — that's the Deny path and navigates back (what stranded the automated run). Instead: tick **"I have read and agreed to Terms and Conditions"** (exact label; `data-testid="modal-cancelation-policy-checkbox"`), then click **"Confirm & Complete Booking"** (`data-testid="modal-cancelation-policy-confirm-button"`). ⚠ Despite the label, **this does not create a booking — now witnessed live**: the modal closes, the payment page stays open and fully testable, the sidebar CTA "Book Now" stays disabled, and no reservation appears on the property.
7. **Payment page reality check (2026-07-10):** 177070 renders **FIVE method rows** — Credit Card, PayPal, Bank Transfer, Apple Pay, Google Pay (Snippet F values: `card`, `pay_pal`, `ebanking`, `apple_pay`, `google_pay`) — not just the two in the payments-configuration API (wallets + bank transfer are added client-side). All 16880 texts assuming "two rows" should read "5 rows on 177070". Initial state: **every** row `aria-expanded="false"` until one is selected; after selecting, exactly one `"true"`.

### S1.2 — 16876-TC1 — HUMAN — Tab reachability (~2 min)

1. Click Chrome's **address bar** (normalizes focus), then `Tab` slowly (~1/sec) into the page.
2. **Expected:** the focus ring lands on the underlined "Learn more" in the sidebar — visibly outlined.
3. `Shift+Tab` once, `Tab` again — symmetric.
4. **FAIL if** it's never reached, or focused with no visible indicator.
5. 📸 `16876-TC1-focus-ring.png`.

### S1.3 — 16876-TC2 — HUMAN — Enter and Space activate (the core reopened gap) (~2 min)

1. Focus "Learn more", press `Enter`. **Expected:** modal opens — heading **"Secure Online Payment"**, PCI/SSL content, X close button.
2. `Esc` to close. Re-focus. Press `Space`. **Expected:** opens again.
3. **FAIL if** either key does nothing, or `Space` scrolls the page.
4. 📸 recording `16876-TC2-enter-space.mov` or per-key screenshots.

### S1.4 — 16876-TC3 + 16877-TC1/TC2 — HUMAN — VoiceOver role, name, out-of-context (~5 min)

1. Close dialogs. `Cmd+F5` (VO on), `VO+Shift+C` (caption panel).
2. Address bar → `Tab` to "Learn more".
3. **Expected utterance:** *"Learn more about secure payment, button"* — descriptive **name** (16877-TC1) AND **button role** (16876-TC3). 📸 `16877-TC1-vo-name-role.png`.
4. `VO+Space` → dialog opens (third activation path). `Esc`.
5. Rotor (16877-TC2): `VO+U` → **Buttons** list → entry reads "Learn more about secure payment" (under Buttons, not Links). On the **payment page** this list may legitimately contain the entry **twice** (see S1.7 — sidebar + card-slot instances). 📸 `16877-TC2-rotor-buttons.png`.

### S1.4b — 16877 locale check — DOM + optional VO (~3 min) — OBSERVE

1. Open the same checkout with the Spanish prefix: `https://hotels.cloudbeds-stage.com/es/reservation/<code>` (guest-details step — no T&C modal needed).
2. Console → **Snippet H**. Record `visibleText` and `ariaLabel`.
3. **Expected current state (verified in repo):** `visibleText: "Más información"` but `ariaLabel: "Learn more about secure payment"` — the `learn-more-about-secure-payment` key exists only in en-US/pt-BR/tr-TR of the BE's 34 locales, so the accessible name falls back to English and **no longer contains the visible label** (WCAG 2.5.3 Label in Name; voice-control users saying "Más información" may fail to activate).
4. **Disposition:** does NOT block closing 16877 for the English-audited finding. Record the observation on the ticket and **file a follow-up** to sync `learn-more-about-secure-payment`, `read-more-about-property`, `read-more-terms-and-conditions` to all BE locales (translation workflow) before AudioEye re-verification; if declined, add to §18a instead.

### S1.5 — 16878 phase 1 (TC1–TC3) — HUMAN — Dialog focus behavior (~6 min)

VoiceOver on, caption panel visible. (Run on the payment page after agreeing past T&C, or guest-details — same component.)

1. **TC1 — focus into dialog:** focus "Learn more", press `Enter`. **Expected:** VO announces name AND role — utterance includes **"Secure Online Payment"** and **"dialog"** (📸 `16878-TC2-vo-dialog.png` — TC2 evidence, same moment); visible focus ring is **inside** the dialog (on Close); focus did NOT jump to page top.
2. **Focus lock, both directions:** `Tab` 3–5× — focus cycles inside the dialog only; from the last element it wraps to the first. Then put focus on the dialog's FIRST focusable element (Close) and press `Shift+Tab` repeatedly — **Expected:** focus wraps backward to the dialog's last element and keeps cycling inside; it must never land on page content behind the dialog. **FAIL if** reverse tabbing escapes or focus vanishes.
3. `VO+Right` a few times — reads dialog content (PCI/SSL text), not the page behind.
4. **TC3 — Escape + focus return:** `Esc` → dialog closes AND focus ring returns to the "Learn more" trigger; VO re-announces it. 📸 `16878-TC3-focus-return.png`. Re-open (`Enter`), close via Enter on the Close button — same focus-return.
5. DOM cross-check (optional): dialog node has `role="dialog"`, `aria-modal="true"`, `aria-labelledby` → "Secure Online Payment" heading.

### S1.6 — 16878 pre-merge state — DOM (~1 min)

1. Console → **Snippet H**.
2. **Expected while #1594 is OPEN:** `haspopup: null`, `ariaLabel: "Learn more about secure payment"`, `tag: "BUTTON"`, `type: "button"`, `tabIndex: 0`.
3. If `haspopup: "dialog"` → #1594 already deployed; run S5.5 (16878-TC4) now.

### S1.7 — 16879-TC1 — HUMAN — "Learn more" instances sweep (~8 min)

**The expected count is TWO on the payment page, not one.** The component renders in the Reservation Summary sidebar (`ShoppingCartCard`) AND — once the Card payment-method section is expanded — a second time below the card fields (the BE passes `SecurePaymentMessage` into the SDK's card bottom slot). Identical text + identical destination is **compliant** under WCAG 2.4.4; the audit's #109 complaint was identical text to **different** destinations. (The 2026-07-07 auto-sweep saw only one because it never got past the T&C modal.)

1. On the payment step (T&C agreed per S1.1 step 6), click the **Card** payment-method row so the card form expands.
2. Console → **Snippet I**. **Expected:** `interactive` contains exactly **two** entries, both `tag: "BUTTON"`, `testid: "secure-payment-learn-more"`, identical `label: "Learn more about secure payment"`.
3. Tab to each instance and press `Enter`: **both must open the same "Secure Online Payment" dialog.** Same text + same destination = PASS.
4. Visual sweep of the whole page top to bottom — header, method sections (expand each), rate/total details, sidebar, property-info section, footer, tooltips (hover the shield icon), and the T&C modal content itself (re-openable via the T&C link if present). Note every control whose visible text contains "Learn more".
5. Sweep the room-list and guest-details steps too (browser Back/forward): room cards use "View details …", guest page "More information" — both distinct, OK.
6. **Disposition:** two instances, same dialog → PASS. A third instance, or ANY "Learn more" control opening a **different** destination → FAIL, fix under 16879. Instances on non-checkout pages (Guests page per the audit's cross-reference) → out of epic scope; flag to Farrah's team on the ticket.
7. 📸 full-page screenshot (`Cmd+Shift+P` → "Capture full size screenshot") → `16879-TC1-payment-sweep.png`.

### S1.7b — 16879-TC2 — DOM + HUMAN — "Read More" distinct accessible names — **the ticket's actual code fix** (~3 min)

BENG-4058's #109 remediation gave the two PropertyInfo "Read More" buttons distinct aria-labels (they open different modals — About vs Terms). PropertyInfo renders on every BE page, including payment.

> ⚠ **BLOCKED on 177070 (verified 2026-07-10): Snippet K returns `[]` — NO "Read More" button renders anywhere on 177070's BE pages.** Render conditions (source-verified in `PropertyInfo.tsx` + children): the Description block needs a property description **in the active language** and its Read More button appears only when the description exceeds **840 characters**; the T&C block (and its Read More) renders only when `property.hasTermsAndConditions` is set (property-level T&C in Property Details — distinct from the cancellation-policy modal, which 177070 does have). 177070 currently has **neither**. **Precondition before the witnessed pass:** populate 177070's Property Details in MFD with a >840-char description and T&C text (coordinate with Marcos — it's the HTS test property), or run this TC on any staging property whose BE landing page already shows both buttons (works on any BE page, not just payment). The snippet and expected labels are correct (`public/locales/en-US.json:573-575`; visible text "Read More" exists in all 34 locales; the two aria-label keys in only 3 — the S1.4b caveat applies to these buttons too).

1. On the payment page, scroll to the property-info section (bottom). Locate the "Read More" buttons: one after the property description (renders only if the description is long enough to crop — if absent, note it and test the T&C one), one in the Terms & Conditions block.
2. Console → **Snippet K**. **Expected:** every entry with visible text `Read More` has a distinct `label`; exact values: `Read More about the property` and `Read More about the terms and conditions`.
3. VoiceOver rotor `VO+U` → Buttons: the two entries appear under those distinct names — no two identical "Read More" entries. 📸 `16879-TC2-read-more-labels.png`.
4. **FAIL if** any "Read More" control lacks an aria-label, or two controls share an accessible name while opening different modals.

### S1.8 — axe scan with the dialog open (16878 supporting evidence) (~3 min)

1. VoiceOver off. Open the Learn More dialog (click OK here). DevTools → axe DevTools tab → **Scan ALL of my page**.
2. **Expected:** no violations on the dialog for `aria-dialog-name`, `focus-order-semantics`, `aria-hidden-focus`. Export → `axe-dialog-open.json`.

### S1.9 Wrap-up

1. `Cmd+F5` off. File evidence; fill §16 rows 16876/77/78/79 (+ locale observation); attach evidence to each Jira ticket with tester/date/surface.
2. If all passed: 16876, 16877, 16879 meet closure criteria (16879 requires BOTH TC1 and TC2). 16878 stays open for phase 2 (S5.5). File the S1.4b translation follow-up.

---

# SESSION 2 — Surface A: payment-tokenization demo (16873/74/75 fast loop + VoiceOver) (~75 min)

### S2.0 Build and launch

1. ```bash
   cd ~/projects/cloudbeds/repos/payment-sdk-workspaces
   git fetch origin && git checkout feat/PAYM-16872-wcag-payment-form && git pull
   npm install
   ```
2. Optional pre-checks (~10 min; all green at `3b48711a` and on PR #464 CI): `npm test` (expect "Tasks: 7 successful"); `cd packages/payment-tokenization && npx jest --testNamePattern="\[CRITICAL\]"` (expect 180 passed, 763 skipped); `npx tsc --noEmit` per package (only `src/` errors count). First run may need `npx playwright install chromium`; sandboxed shells fail with `EPERM mkdir /private/tmp/jest_*` — use a normal terminal.
3. `npm run demo --workspace=@cloudbeds/payment-tokenization`
4. ⚠ **Port/host:** `demo/webpack.demo.js` (devServer block, lines 36–37) sets `port: 80, host: 'cloudbeds-local.com'`. Apply this exact local diff (don't commit; **re-verified working 2026-07-10**):
   ```diff
   -    port: 80,
   -    host: 'cloudbeds-local.com',
   +    port: 8090,
   +    host: 'localhost',
        hot: true,
        proxy: [
          {
            ...
            secure: false,
   +        onProxyReq: (p) => p.removeHeader('Authorization'),
   ```
   → `http://localhost:8090/`.
5. ⚠ **Expected on the branch (2026-07-10): the demo compiles with 7 TypeScript errors** (`TS2307 @cloudbeds/card-reader` / `@cloudbeds/frontend-logger` type declarations from unbuilt sibling packages + one pre-existing `TS2322` in `demo/App.tsx:186`) and webpack shows a full-screen red **"Compiled with problems" overlay. The demo works underneath** — dismiss with the ✕ (top-right); it reappears on every reload. (Building the packages first — `npm run build` — should clear the TS2307s; not required.)
6. ⚠ **Expired demo token** (`demo/App.tsx` ~line 55, expired Oct 2024, scoped to 335459):
   - **Stripe 335459 works — re-verified end-to-end 2026-07-10** with the step-4 proxy edit (property-config endpoint works unauthenticated) + console `localStorage.__paym_sdk_api_url = 'http://localhost:8090'` (then reload, dismiss the overlay, click the 335459 radio → full form renders with the branch fixes: note + PAYMENT DETAILS / BILLING ADDRESS DETAILS legends). Revert edits after.
   - **Dlocal 923344 needs a real fresh token** (`tokenex/authentication_key` requires auth). If blocked: cover the Tokenex path in Session 3/4 (16873-TC4) — a ready PBL for 923344 exists: see §18 (created 2026-07-10, expires 2026-07-15).

### S2.1 Demo page orientation

Top to bottom: property radios **`Property 923344 (Dlocal)`** / **`Property 335459 (Stripe)`**; theme radios **`ModernMFDTheme`** / **`LegacyMFDTheme`**; after property selection — heading "Payment Tokenization Demo", the 400px form, buttons **`Pre-fill fields`** (gray) / **`Submit`** (blue) / **`Validate`** (red). Handlers log to console as `[submitHandler]`, `[errorHandler]`, `[changeHandler]`, `[validateHandler]`, `[tokenizeHandler]` — keep the console open. Demo config: billing State/City/Zip/Country/Email required; **no Contact section (expected)**.

Click **`Property 335459 (Stripe)`**. For 16874-TC4 first (step below), **do not select a theme yet**.

### S2.2 — 16875-TC1 + 16874-TC1 + 16874-TC4 — DOM + visual (~8 min)

1. **16874-TC4 asterisk color (theme-less first):** Console → **Snippet J**. **Expected on Surface A:** `["rgb(182, 65, 73)"]` (#B64149 = error.600 — the fix; payment-tokenization *merges* the host theme over its default, so the fix survives). **FAIL if** `rgb(229, 62, 62)` or `rgb(243, 86, 93)`. Now click **`ModernMFDTheme`** and re-run Snippet J — expected unchanged (demo themes don't touch `requiredIndicator`); record if different. 📸 console output → `16874-TC4-asterisk-surfaceA.png`.
2. Console → **Snippet A**: `hasFormLandmark: true`, `ariaLabel: "Payment form"`, `sdkRendersNativeForm: false`, `noteText: "Fields marked with * are required"`, fieldsets `CardFieldsSection`/`BillingFieldsSection` with legends `Payment details`/`Billing Address Details`, all `borderless: true`.
3. Visual: note first inside the form; `*` on required labels; no new boxes/indentation; legends look like ordinary section headings.
4. Zoom `Cmd`+`+` ×4 (200%): note visible/wrapping. 📸 `16874-TC1-zoom200.png`. `Cmd+0`.
5. Console → **Snippet B**: all three `true`.

### S2.3 — 16873-TC1/TC2 — error messages (~10 min) — AUTO-DONE on Stripe; re-run freely

1. All fields empty → click **`Submit`**.
2. Compare against **R1** exactly: Card Number `Enter a valid card number`; Expiration `Enter a valid expiration date (MM/YY)`; CVV `Enter the 3 or 4 digit security code from your card`; Cardholder `Enter the cardholder name as it appears on the card`; billing fields `Required field` (intentional).
3. **Snippet D** harvests all errors; **Snippet E** confirms `aria-invalid: "true"` + describedBy per erroring field.
4. Invalid values: `4111`→Tab; `4111 1111 1111 1112`→Tab; expiry `01/20`→Tab; CVV `1`→Tab — R1 strings. ⚠ Stripe-path nuance: non-empty invalid values may show Stripe-native text ("Your card number is invalid.") — `event.error.message` takes precedence; both are descriptive → PASS. Mapped invalid strings must appear on the Tokenex path (16873-TC4).
5. Fix values (`4242…`, `12/28`, `123`) → errors clear.
6. **FAIL if** any card field shows `Required field`, a raw key, or `This is required`.

### S2.4 — 16873-TC3 + 16874-TC2/TC3 + 16875-TC2 — HUMAN — VoiceOver block (~15 min)

Set an error state (empty Submit). `Cmd+F5`, `VO+Shift+C`.

1. **16874-TC2 (reading order):** click the page heading, `VO+Right` stepwise. **Expected:** *"Fields marked with * are required"* read **before** the first form control. 📸 `16874-TC2-vo-order.png`.
2. **16875-TC2 (groups):** `Tab` into the first card field → *"Payment details, group"* announced once (not per field). `Tab` into the first billing field → *"Billing Address Details, group"* once. (Contact group is asserted on Surface C — S3.1.) 📸 per section.
3. **16874-TC3 ("(required)"):** `Tab` to Card Number → utterance includes *"Card Number (required)"*; same for Expiration and CVV. Visual: "(required)" NOT visible on screen (Snippet C: `hasHiddenRequired: true` for exactly card/expiry/CVV). Non-iframe fields: no hidden suffix; Accessibility pane shows `Required: true`. 📸 `16874-TC3-vo-required.png`.
4. **16873-TC3 (specific error spoken):** with errors present, `Tab` away/back to Card Number → label + "(required)" + invalid state + **the full suggestion text**. "Invalid data" alone = FAIL. Repeat expiry + CVV. ⚠ Utterance shape differs between native fields (full aria wiring) and iframe fields (error node adjacent) — record both. 📸 per field.
5. `Cmd+F5` off.

### S2.5 — 16875-TC3 — native validation suppressed (~3 min)

1. Fields empty → click into billing **City** → press `Enter`. **Expected:** no native bubble, no reload, URL unchanged.
2. Console: `!!document.querySelector('[role="form"]')` → `true` and `!!document.querySelector('[role="form"] form')` → `false` (the SDK renders an ARIA landmark, not a native `<form>`, so browser-native validation/submission cannot fire from SDK markup — see updated Snippet A).
3. Full submit: **`Pre-fill fields`** + card `4242 4242 4242 4242` / `12/28` / `123` → **`Submit`** → console `[validateHandler] {valid: true}` then `[tokenizeHandler]` with `tok_…`.

### S2.6 — Spanish pass (~10 min) — HUMAN

1. Edit `demo/App.tsx` (~line 190): `lang="en"` → `lang="es"`. Hot-reloads. **Don't commit.**
2. Verify (R1 Spanish + **R1's Surface-A legend column**): note `Los campos marcados con * son obligatorios`; empty-submit → the four card-field strings (note **MM/AA**); billing → `Campo obligatorio`; legends `Detalles del pago` / `Dirección de facturación`.
3. ~~Hunting `Entrada no válida` / `Fecha no válida`~~ — **removed in v4**: both are unreachable in UI (R1 annotations; verified `invalidDate` has zero runtime callers and `invalidField`'s only fallback path can't fire for mapped Tokenex fields).
4. Optional VO: "(obligatorio)" suffix on card labels.
5. **FAIL if** anything renders as a raw key or falls back to English.
6. Revert: `git checkout -- packages/payment-tokenization/demo/App.tsx`.

### S2.7 — 16873-TC4 — Tokenex/Dlocal path (if unblocked on Surface A; else Session 3/4)

Click **`Property 923344 (Dlocal)`** (fresh token required):

1. Repeat S2.3. **Expected: the mapped R1 strings** for both required AND invalid values (no gateway-native text on Tokenex). Snippet E: `aria-invalid` + describedBy wiring per erroring field.
2. Repeat S2.4 items 3–4 (VO "(required)" + error announcement) once.
3. **CVV conditional:** 923344 is `requireCvvForPayment: false` (verified) → CVV renders optional; Snippet C → `hasHiddenRequired: false` for CVV; VO does NOT say "(required)" on CVV.
4. **CVV=true branch (the positive case) — RESOLVED (R5 curls run 2026-07-10): use `8950738579357740` "Lemon Lodge"** — DLocalGateway **VERIFIED**, `requireCvvForPayment: true`, methods card + prompt_pay. Run a PBL (Session 4) on it: Snippet C → CVV `hasHiddenRequired: true`; VO → "(required)" on CVV. (The other candidates fail: 923343 has `true` but its processor is Stripe-Platform **INCOMPLETE**, not DLocal; Carrot Farm 8950676568145972 has `true` but an **empty processor list**; Wok this Way 79249266790591 is DLocal VERIFIED but `false`.)
5. Blocked at 401 → log `N/A(expired demo token)` in §16 and run 16873-TC4 on Session 3/4 instead. **Record the result in §16 row 16873-TC4 — it is a §17 closure gate for 16873/74/75.**

### S2.8 — axe scan (~10 min)

1. Form rendered, English, no error state: axe DevTools → **Scan ALL of my page**.
2. **Expected zero on the form** for: `label`, `label-title-only`, `fieldset-legend`, `group-labeledby`, `tabindex`, `aria-hidden-focus`, `duplicate-id-aria`, **and `color-contrast`** (covers the asterisks and the note text — do not scope it out). Demo-page violations outside the form: note, don't fail.
3. **Re-scan once in the error state** (empty submit first) — covers the error text contrast + wiring.
4. Export both JSONs → `axe-surfaceA-branch{,-errors}.json`. Strongest evidence: same scans on a `main` build (`git stash && git checkout main` → rebuild → scan → return) — form violations should exist on main, vanish on branch.

---

# SESSION 3 — Surface C: Booking Engine with the branch SDK (audited surface) (~90–105 min)

### S3.0 Build and link (~20 min) — **corrected 2026-07-10 (run live)**

1. On the branch: `./psw beng` (wraps `script/install-sdk-in-booking-engine.sh`) — clones the BE as a sibling if missing, builds the SDK packages, yalc-links, then **watches**. ⚠ **It does NOT start a dev server and prints NO dev URL/port** — it ends at "Watching for changes…". ⚠ Run it in a **normal terminal** (sandboxed shells stall `npm install` on `~/.npm` cache writes). Verify the link: `grep payment-sdk repos/bookingengine-front/package.json` → `"file:.yalc/@cloudbeds/payment-sdk"` (verified 2026-07-10).
2. **Start the BE dev server yourself, in a second terminal:** `cd repos/bookingengine-front && BROWSER=none npm start` → **http://localhost:3000** (CRA default; no PORT in `.env`). ⚠ **Port 3000 collides with PBL** (`./psw start` also uses 3000; on 2026-07-10 a stale `rsbuild-node` from June 26 was still holding it) — if "Something is already running on port 3000", either kill the stale process (`lsof -nP -iTCP:3000 -sTCP:LISTEN`) or use `PORT=3001 BROWSER=none npm start` (verified compiling + serving `http://localhost:3001/reservation/QuHmMz` and the `/es/` `/fr/` prefixes, 2026-07-10).
3. ⚠ The local `bookingengine-front` checkout is on `fix/PAYM-16878-learn-more-aria-haspopup` — a locally-served BE **will** show `aria-haspopup` that staging lacks. Only staging observations count for 16878's pre/post-merge state.
4. ⚠ **`./cb create-reservation` is broken (2026-07-10, backend 8.337.0-rc0 — see §18) and you don't need it here:** open `http://localhost:<port>/reservation/QuHmMz` and walk the S1.1 flow (dates → Add room → guest details incl. custom field + CFAR widget → payment). The payment page needs no pre-created reservation. 923344 for Tokenex: use the Session-4 PBL instead if not BE-bookable.
   - **T&C modal:** agree past it (S1.1 step 6). No booking is created by agreeing (witnessed 2026-07-10).
4. **Branch-SDK check (mandatory):** on the payment step, `!!document.querySelector('.RequiredFieldsNote')`:
   - `true` → branch SDK live.
   - `false`, two causes: (a) **flag** — verified 2026-07-09 `use-payment-sdk` is ON/fallthrough-true on stage-ga and production, so this shouldn't occur; safety net: console-filter `PaymentSDK module visible` → `isUsingPaymentSDK` must be `true`; (b) **stale bundle** — re-run `./psw beng`, `Cmd+Shift+R`; check yalc: `grep payment-sdk ../bookingengine_front/package.json` → `file:.yalc/...`.

### S3.1 SDK ticket pass on the audited surface

On the BE payment form (payment-sdk's `CreditCardForm`; legends class `section-heading`):

1. **S2.2** (structure + note + zoom) → 16875-TC1, 16874-TC1. **Plus 16874-TC4:** Console → Snippet J. **Expected on Surface C: FAIL — `rgb(229, 62, 62)` (Chakra red.500).** Verified by code analysis: `PaymentElement` *replaces* its default theme when the host passes one, and the BE's payment-element theme `Form.ts` defines only `container`/`helperText` — no `requiredIndicator` — so the contrast fix is inert here. Record the actual value; this feeds the §17a pre-release action (one-line BE theme PR). If it unexpectedly reads `rgb(182, 65, 73)`, the BE PR already landed — record and move on.
2. **S2.3** (errors; submit = **"Confirm & Complete Booking"**) → 16873-TC1/TC2. Contact fields (First/Last name): generic `Required field` (intentional per R2).
3. **S2.4** (full VoiceOver block) → 16873-TC3, 16874-TC2/TC3, 16875-TC2 — **these Surface-C results close the tickets.** Additions:
   - **16875-TC2 Contact group (first group a user enters — previously untested):** Tab from the note into **First name** → *"Contact information, group"* announced once with the field; Tab to Last name → group NOT repeated; Tab onward → *"Payment details, group"*. 📸 `16875-TC2-vo-group-contact.png`. Surface-C evidence must include **all three** groups.
   - **16875-TC4 — OBSERVE — headings rotor:** `VO+U` → **Headings** list. **Record:** "Contact information" / "Payment details" / "Billing Address Details" no longer appear as headings (they're legends now — pre-branch they were `h2`s; the correct 1.3.1 grouping pattern, but heading-jump users lose them). Confirm the page still has a usable heading outline above the form. 📸 `16875-TC4-rotor-headings.png`. Log on PAYM-16875 as an accepted trade-off — decide with Marcos/Farrah before AudioEye re-verification whether dual semantics are wanted.
4. **S2.5** (native validation, real `Enter`) → 16875-TC3.
5. **Spanish — on the LOCAL dev host, not staging:** open `http://localhost:<psw-beng-port>/es/reservation/<code>/payment` (staging serves the released SDK without the fixes — guaranteed false FAIL). Re-run the branch check (`.RequiredFieldsNote` → `true`) **before asserting any string**. Then: note `Los campos marcados con * son obligatorios`; empty-submit → **all four** card-field Spanish strings from R1 (Surface C exercises payment-sdk's `es.ts`, a different file from the demo's `es.json` — passing one does not cover the other); legends per **R1's Surface-C column**: `Información de contacto` · `Datos de pago` · `Detalles de la dirección de facturación` (BE-supplied — do NOT expect the demo's values).
6. **5b — Third-language fallback spot check (French, ~5 min, DOM):** open `http://localhost:<port>/fr/reservation/<code>/payment` (agree past T&C). (a) Pre-existing labels/legends and the generic billing error render in French — empty submit → a billing field shows `Champ obligatoire` (BE bridges old keys via `getPaymentLabels`). (b) The six NEW strings render as exact **English** (R1 English column) — the SDK ships en/es only and the BE bridge doesn't cover the new keys. Snippets D/B/C confirm. **PASS** = graceful English fallback (record on 16873/16874: card errors intentionally changed from localized-generic to English-specific in non-en/es locales; consider a follow-up adding the 6 keys to `getPaymentLabels`/Crowdin). **FAIL** = any raw key visible (`cardNumberInvalid`, `requiredFieldsNote`, …).
7. axe scan (S2.8 procedure, incl. `color-contrast` and the error-state re-scan) → `axe-surfaceC-branch{,-errors}.json`. Note: color-contrast WILL flag the asterisks here until the §17a BE theme PR lands — that's the expected 16874-TC4 failure, not noise.

### S3.2 — 16880 — HUMAN — radio double-focus (~25 min)

Preconditions: property **177070** (or R5 backup) on the **branch build** (S3.0 step 4 re-run). T&C: agree past it. Amount $50+ (PayPal min constraint). Snippet F must return radio entries — if `[]`, see troubleshooting (legacy path) and run on PBL.

1. **TC4 (DOM):** **Snippet F** → every method radio `tabIndex: -1`, `ariaHidden: "true"`. **Snippet L** → every row has `aria-expanded` present, exactly one `"true"`, non-empty name containing the method title.
2. **Pre-step — OBSERVE — no-method-selected submit:** with NO method selected, activate "Confirm & Complete Booking" with VO on. **Record what is announced.** Known SDK behavior: "Select your preferred payment method" turns red — color-only, no alert/live region/focus move. PASS if the BE adds an announced error; otherwise record a color-only-cue observation (WCAG 1.4.1/4.1.3) on the **epic** as pre-existing/out-of-epic — don't block the children; flag to Marcos/Farrah before AudioEye re-verification (it sits on the audited page). 📸 caption + red text.
3. **TC1 — single tab stop:** address bar → `Tab` to the method list. Each row = exactly **one** stop (the accordion row); the inner radio circle never gets its own ring. Count aloud; two presses to leave a row = **FAIL** (the audit's finding). `Shift+Tab` back — symmetric. Optional: Snippet G per press; assembled list contains each row once, no `input[type=radio]`.
4. **TC2 — SR parity + state:** VO on. Each row announced **once** — utterance includes the method name, "button", and the expanded/collapsed state (e.g. *"PayPal, collapsed, button"*); no trailing *"…, radio button"*. Press `Enter` on the PayPal row, Tab back across — PayPal now *"expanded"*, Card *"collapsed"* — **the selected method is still conveyed to SR users after the radio left the a11y tree** (the 4.1.2 probe a re-audit will run). Rotor → Form Controls: method radios absent. 📸 `16880-TC2-vo-expanded.png`.
5. **TC3 — selection works:** keyboard `Enter`/`Space` on rows (expand + radio dot fills + previous collapses); mouse click a row **directly on the radio circle** (handled by the surrounding AccordionButton); selected method's fields render below, Tab-reachable in order.
6. 📸 `16880-TC1-tab-walk.mov`.

### S3.3 Cross-cutting on Surface C — **run in THIS order** (the happy-path payment consumes the reservation)

1. **Keyboard-only sweep:** page top → `Tab` to submit. Focus order = visual order; visible ring everywhere; **no trap in the card iframes** (Tokenex iframes historically trap — Tab must exit each field).
2. **Visual diff:** branch form vs production BE checkout (read-only) at 100%/200%. Fieldset/legend/note additions must not shift spacing/borders/typography. (Prod vehicle per R4; look only.)
3. **Both gateways render:** card-brand icon updates typing `4111…` (Visa) then `5555…` (MC).
4. **Happy-path payment — LAST (release blocker):** valid data (R3), all required fields, submit "Confirm & Complete Booking". Network tab filter `token`: tokenize fires **once**, 2xx; reservation confirms; console filter `error` clean. Repeat on a Tokenex property if available — **record the Tokenex repeat in §16 row 16873-TC4.** The confirmation page replaces the form: if anything is still pending after paying, `./cb create-reservation` (same property) → reopen via local dev host → re-run the S3.0 step 4 branch check → finish.

---

# SESSION 4 — Surface B: Pay By Link spot-check (~50 min)

1. On the branch: `./psw start` (= `npm run start:pbl`) → **https://localhost:3000**, self-signed cert → Advanced → Proceed. Port: `DEV_PORT` in `packages/pay-by-link/.env`. ⚠ Same port as the BE dev server (S3.0 step 2) — don't run both at once unmodified.
2. Live PBL: `./cb create-pbl` works (verified 2026-07-10) but **CLI mode needs an existing reservation**: `--property-id <ID> --reservation-room-id <ID> --amount <N> --email <addr>` (wizard mode lists reservations interactively; `add_reservation` is dead so new reservations must come from the MFD UI). **The generated link is `https://pay-by-link.cloudbeds-stage.com/#/payment/<code>.<uuid>`** (NOT `hotels.cloudbeds-stage.com/…` as previously written); for the local build open `https://localhost:3000/#/payment/<same code>.<uuid>`. **Ready-made (2026-07-10, expires 2026-07-15):** PBL on 923344 (Tokenex/DLocal, 55 THB): `https://pay-by-link.cloudbeds-stage.com/#/payment/tuCF11.9e3572a7-9a2b-4198-ae6f-b743579e0015`.
3. Branch sanity: console `window.__dev__` exists; SDK source edits trigger rebuild.
4. Run: S2.2 (structure **+ Snippet J asterisk check — expected `rgb(182, 65, 73)` PASS here**: PBL passes no theme, so the SDK default applies); S2.3 (errors); one VO spot-check from S2.4 (card-number "(required)" + one error announcement); S2.5. If PBL is your 16880 or Tokenex vehicle: S3.2 / 16873-TC4 here (record in §16).
5. Spanish (PBL reads browser locale): `open -na "Google Chrome" --args --lang=es --user-data-dir=/tmp/chrome-es` → same URL → R1 Spanish strings. Skippable if A+C both passed → `N/A(covered A/C)`.
6. **S4.6 — Adyen path check (~10 min) — the third processor branch PR #464 touched:** `CardInputControl` (Adyen-only) had hardcoded `This is required` / `Invalid card number` replaced with the mapped/translated messages. ⚠ **Precondition (found 2026-07-10): 176970 is PBL-enabled but has ZERO confirmed/checked-in reservations (181 on file, all no-show/canceled) and `add_reservation` is dead — create a reservation manually in the MFD UI on 176970 first** (backup Adyen property: 3358057265893428 "Kennedy Rodriguez", US2). Then `./cb create-pbl --property-id 176970 --reservation-room-id <id> --amount 55 --email john.doe@example.com` → open via localhost:
   - Confirm the Adyen branch rendered: Card Number is a **native masked input** (placeholder `1234 1234 1234 1234`), not an iframe.
   - Empty submit → R1 strings on card number / expiration / CVC. **FAIL if** `This is required` or `Required field` on card fields.
   - `4111 1111 1111 1112` → Tab → `Enter a valid card number`; on the es profile → `Introduzca un número de tarjeta válido`.
   - Known pre-existing (log, don't fail): Adyen expiry invalid-value `Invalid date` and CVC `3 digits` remain hardcoded English — untouched by PR #464, out of epic scope.
   - Snippet C note: native inputs → no hidden "(required)" span expected; `aria-required` comes from FormControl.
   - If neither Adyen property can produce a PBL/reservation → §18a row (code-inspection only) and record `N/A` in §16.
7. Happy-path payment once (S3.3 item 4 procedure) if not already done per-gateway.

---

# SESSION 5 — Post-merge / post-release verification (SDK tickets + 16878 phase 2)

### S5.0 Release runbook (what "released and bumped" concretely means)

1. Merge PR #464 to `main` (payment-sdk-workspaces).
2. Actions → run **"Cascade: Publish PT → SDK → Deploy PBL"** (`cascade.ptok-to-pbl.yml`, workflow_dispatch; pick patch/minor bumps). One dispatch publishes `@cloudbeds/payment-tokenization` + `@cloudbeds/payment-sdk` to GitHub Packages and deploys pay-by-link to stage/prod. (Individual alternatives: `ptok.publish_to_npm.yml`, `psdk.publish_to_npm.yml`, then `pay-by-link--release-stage-prod.yml`.) **Verify the Actions run is green — the stage-PBL check below depends on its deploy job.**
3. Consumer bump PRs: **bookingengine-front** bumps `@cloudbeds/payment-sdk`; **mfd-common** bumps `@cloudbeds/payment-tokenization` (this is the shipping gate for ALL MFD render sites — mfd-payments' own dep is not the shipping copy); **gx-whistle-guest** bumps `@cloudbeds/payment-sdk` (Vercel redeploys).
4. bookingengine-front deploys are **tag-triggered**: merge → auto-deploys **dev-ga only**; for stage/prod, draft a GitHub Release with the next `vX.Y.Z` tag → `stage-prod.yml` runs stage-ga, then prod-ga behind the environment approval.

**Consumer map (verified against package.json/lockfiles 2026-07-09):**

| Package | Consumers | Ships via |
|---|---|---|
| `@cloudbeds/payment-sdk` | bookingengine-front; pay-by-link (in-monorepo); gx-whistle-guest; **payment-element-webcomponent** (in-monorepo standalone CDN bundle for external embedders — releases independently via `pew.release-stage-prod.yml` to `https://payment-element.cloudbeds.com/<version>/`; inherits the fixes at its **next** release, not automatically) | each consumer's own deploy |
| `@cloudbeds/payment-tokenization` | payment-sdk (in-monorepo); **mfd-common** (bundles it via `CardTokenizationComponentLoader` dynamic import — the copy MFD actually ships); mfd-payments (dep only) | mfd-common bump + MFE deploy |

### S5.1 Deployed-artifact checks per consumer (source-level presence is NOT sufficient)

1. **Stage BE payment page** (no local server): `!!document.querySelector('.RequiredFieldsNote')` → `true`; Snippet A → fieldsets. Also Snippet J → asterisk color (see §17a — expected `rgb(182, 65, 73)` only after the BE theme PR lands).
2. **Stage PBL link** → same two checks (gate: the cascade's PBL deploy job green).
3. **GX / Whistle guest portal** (gx-whistle-guest, Vercel `cloudbeds-gx/gx-whistle-guest`): PaymentElement renders on the guest **check-out** page — route `/{locale}/{company}/{guestBookSlug}/reservations/{reservationId}/check-out` — and on the check-in flow payment step (`…/check-in/{stepType}`). On the stage guest portal, open a reservation with a balance due, reach check-out: `.RequiredFieldsNote` → `true`; Snippet A. Gate: meaningful only after the GX bump + Vercel redeploy — until then `N/A(GX not yet bumped)`, bump PR = GX team's action. Note: GX passes its own theme → asterisk fix inert until GX adds `requiredIndicator` (§17a).

### S5.2 Smoke pass on stage BE

Empty-submit errors (S2.3 steps 1–2), visible note, one Tab-walk over the method list (16880-TC1 short form).

### S5.3 MFD regression smoke — three render sites (payment-tokenization ships inside mfd-common)

After mfd-common's bump deploys to stage:

1. **mfd-folio Add Payment drawer:** `https://hotels.cloudbeds-stage.com/connect/177070#/reservations` → open a reservation → Folio → Add payment → Pay with credit card. Form renders; note present; Snippet A → fieldsets/legends; empty-submit → R1 card errors; MFD styling unshifted.
2. **mfd-folio Add Credit Cards drawer:** reservation → credit cards → add card — form renders, note present (2 min).
3. **mfd-payments Import Cards row:** Payments → import cards — card form renders in the row without layout break (2 min).
4. **Nested-form / Enter check:** with the Add Payment drawer open, click into cardholder name, press `Enter` → NO native bubble, no reload, drawer stays open. The SDK wrapper is a `role="form"` landmark (not a native `<form>`), so `!!document.querySelector('form form')` must be **`false`** by construction; if `true`, some other component is nesting forms — copy the outer form's outerHTML and log on the epic as an MFD integration finding. Also confirm `!!document.querySelector('[role="form"]')` → `true` inside the drawer.

### S5.4 Prod smoke — before requesting AudioEye re-verification

1. **Confirm the release landed:** `gh run list --repo cloudbeds/bookingengine-front --workflow=stage-prod.yml --limit 5` → a successful run for a tag containing the BENG-4058 and #1594 merges (`git tag --contains <merge-sha>`), **including the prod-ga job** (deploys are tag-triggered; merge alone ships nothing).
2. On the R4 prod vehicle (read-only; pick dates → room → guest details with test data → payment step; **never submit**):
   - Snippet A (fieldsets — after the SDK bump reaches prod BE), Snippet J (asterisk — §17a state), single Tab-walk over method rows.
   - **Snippet H prod expected values:** `tag: "BUTTON"`, `type: "button"`, `ariaLabel: "Learn more about secure payment"`, `haspopup: "dialog"`, `tabIndex: 0`. Element missing or `haspopup: null` → the prod deploy has NOT landed: **STOP — do not post the AudioEye request.**

### S5.5 — 16878-TC4 — after #1594 merges AND the tag deploy lands on staging

1. Deploy: merge #1594 → draft Release → tag `vX.Y.Z` → `stage-prod.yml` stage-ga job green.
2. **Landed check:** `curl -s https://static1.cloudbeds-stage.com/booking-engine/latest/remote-entries.json | jq '.version, .generatedAt'` — version = a tag whose release notes include #1594; `generatedAt` postdates the release.
3. Stage BE → Snippet H → `haspopup: "dialog"`.
4. HUMAN: VoiceOver, Tab to the control → utterance now includes a popup hint (e.g. *"…, button, dialog popup"* — wording varies by macOS; any dialog/popup hint = PASS). 📸 `16878-TC4-haspopup.png`.

### S5.6 Webcomponent smoke (not an epic gate — external embedders' channel)

After PR #464 merges, before the next `pew` release: from the monorepo on `main`, `npm install && npm run dev:payment-element-webcomponent`, open the printed demo URL (component renders in light DOM): Snippet A → form/fieldsets; empty submit → R1 errors (Snippet D); Snippet F if the demo property has 2+ methods. Log under §16 "webcomponent demo". External embedders get the fixes only at the next `pew.release-stage-prod.yml` dispatch — note on the epic.

### S5.7 Close out

Transition 16873/74/75/80 per §17 with PR + evidence links; 16878 after S5.5; then the epic (§17 last row).

---

# Results, blockers, sign-off

## §16. Consolidated results log

`PASS` / `FAIL` / `N/A(reason)` / `OBSERVED(...)` + tester + date + gateway/property. Prefilled = automated run 2026-07-07. **HUMAN rows require a named human tester.**

| TC | Kind | Surface A (PT demo) | Surface B (PBL) | Surface C / staging BE | Notes |
|---|---|---|---|---|---|
| 16873-TC1 required errors | auto+human | PASS 2026-07-07 (auto, Stripe) | | | |
| 16873-TC2 invalid errors | auto+human | PASS 2026-07-07 (auto, Stripe) | | | Stripe-native invalid messages = by design |
| 16873-TC3 VO error announcement | HUMAN | | | | |
| 16873-TC4 Tokenex/Dlocal gateway matrix | auto+human | PARTIAL — Stripe only; Tokenex 401 | | | **§17 closure gate** — record wherever run (S2.7/S3.3/S4) |
| 16873 Adyen path (S4.6) | HUMAN/DOM | — | | — | property 176970; N/A → §18a row |
| 16874-TC1 visible note | auto | PASS 2026-07-07 (auto, incl. 200%) | | | |
| 16874-TC2 VO reading order | HUMAN | | | | DOM-proxy passed 2026-07-07 |
| 16874-TC3 VO "(required)" | HUMAN | | | | DOM-proxy passed 2026-07-07; CVV=false case on 923344; CVV=true case per S2.7 item 4 |
| 16874-TC4 asterisk contrast (Snippet J) | DOM | | | | Expected: A `rgb(182,65,73)` PASS · B PASS · **C FAIL `rgb(229,62,62)` until §17a BE PR** · GX inert until §17a |
| 16875-TC1 DOM structure | auto | PASS 2026-07-07 (Contact absent on demo — allowed) | | | |
| 16875-TC2 VO groups (ALL three on C) | HUMAN | | | | **never run anywhere**; C must include Contact |
| 16875-TC3 native validation suppressed | auto+human | PASS 2026-07-07 (submit → `tok_…`) | | | |
| 16875-TC4 headings-rotor observation | OBSERVE | — | — | | legends replaced h2s — record + decide |
| 16876-TC1 Tab reachability | HUMAN | — | — | | |
| 16876-TC2 Enter/Space activation | HUMAN | — | — | | **core reopened gap** |
| 16876-TC3 VO role+name | HUMAN | — | — | | |
| 16876-TC4 DOM | AUTO-DONE | — | — | PASS 2026-07-07 | |
| 16877-TC1 VO descriptive name | HUMAN | — | — | | |
| 16877-TC2 rotor out-of-context | HUMAN | — | — | | may show 2 identical entries on payment page — OK |
| 16877 locale check (S1.4b) | OBSERVE | — | — | | known: es aria-label falls back to English; file follow-up |
| 16878-TC1 focus into dialog | HUMAN | — | — | | auto-observed 2026-07-07; incl. **Shift+Tab reverse wrap** (new) |
| 16878-TC2 VO dialog announced | HUMAN | — | — | | |
| 16878-TC3 Esc + focus return | HUMAN | — | — | | auto-observed PASS 2026-07-07 |
| 16878-TC4 aria-haspopup post-deploy | DOM+HUMAN | — | — | | gate: tag release + remote-entries.json landed check (S5.5) |
| 16879-TC1 Learn more sweep | HUMAN | — | — | | **expect TWO instances** (sidebar + card slot), same dialog = PASS |
| 16879-TC2 Read More distinct labels | DOM+HUMAN | — | — | | **the actual #109 fix — new in v4** |
| 16880 pre-step no-method-selected | OBSERVE | — | | | color-only cue → epic observation, not a child blocker |
| 16880-TC1 single tab stop | HUMAN | N/A (no selector) | | | 177070; PBL surest surface |
| 16880-TC2 SR parity + aria-expanded state | HUMAN | N/A | | | selected method still conveyed post-fix |
| 16880-TC3 selection works | HUMAN | N/A | | | incl. click on radio circle |
| 16880-TC4 DOM attrs + Snippet L | DOM | N/A | | | |
| Happy-path payment | HUMAN | | | | LAST in S3.3; per gateway; release blocker |
| Keyboard sweep | HUMAN | | | | iframe trap check |
| Spanish pass | HUMAN | | | | C: local host + all 4 strings + BE legend values |
| French fallback (S3.1.5b) | DOM | — | — | | English fallback = PASS; raw key = FAIL |
| axe scans (clean + error state) | auto | | | | incl. `color-contrast`; before/after vs main |
| Visual diff | HUMAN | | | | 100% + 200% |
| Both gateways render | HUMAN | | | | card-brand icon |
| S5.1 artifacts: BE / PBL / GX | DOM | | | | post-release |
| S5.3 MFD sites: folio pay / folio cards / import cards + nested-form | DOM+HUMAN | | | | gate: mfd-common bump |
| S5.4 prod smoke | DOM | | | | gate for AudioEye request |
| S5.6 webcomponent demo | DOM | | | | not an epic gate |

## §17. Sign-off — Jira transition mapping

| Ticket | May move to Closed when |
|---|---|
| 16873 | HUMAN TCs on Surface C + **16873-TC4 Tokenex coverage recorded** (+ Adyen S4.6 run or §18a'd) + PR #464 merged/released + S5.1/S5.2 artifact checks |
| 16874 | TC2/TC3 witnessed on C + TC4 asterisk recorded per surface (**C passes only after the §17a BE theme PR**) + release gates as above |
| 16875 | TC2 all-three-groups on C + TC3 + TC4 observation recorded + release gates |
| 16880 | TC1–TC4 (incl. aria-expanded addendum) on a multi-method property + release gates |
| 16876, 16877, 16879 | Session 1 HUMAN TCs witnessed (16879 = TC1 **and** TC2); evidence on tickets (no release gate) |
| 16878 | Session 1 phase 1 (incl. reverse wrap) + #1594 merged + tag deploy + S5.5 landed check + TC4 |
| Epic 16872 | All 8 Closed → epic transition + correction comment (#106–#109 were bookingengine-front fixes, not SDK) + **S5.4 prod smoke green** + notify Marcos/Farrah in [#payments_devs](https://cloudbeds.slack.com/archives/C04S9Q9JPA4/p1782324407333369) for AudioEye re-verification |

### §17a. Pre-release code actions discovered by this plan (not test steps — PRs)

| Action | Why | Size |
|---|---|---|
| **bookingengine-front:** add `requiredIndicator: { color: 'error.600' }` (or equivalent AA-passing color) to `src/view-layer/components/Payment/payment-element/theme/components/Form.ts` | `PaymentElement` replaces (not merges) its default theme when the host passes one — PR #464's asterisk-contrast fix never reaches the audited surface. Verified 2026-07-09. | 1-line PR |
| **gx-whistle-guest:** same addition to `components/payment-element/theme` | Same override mechanism; GX theme lacks `requiredIndicator` (verified). | 1-line PR |
| **BE translations follow-up:** sync `learn-more-about-secure-payment`, `read-more-about-property`, `read-more-terms-and-conditions` to all locales | aria-labels fall back to English in 31/34 locales → Label-in-Name mismatch on localized pages (S1.4b). | translation dispatch |
| **Optional SDK follow-up:** add the 6 new keys to `getPaymentLabels` / Crowdin | Non-en/es guests get English card errors where they previously got localized generic ones (S3.1.5b). | small |

## §18. Known blockers

| Item | Impact | Unblock |
|---|---|---|
| Demo `apiToken` expired (Oct 2024) | Tokenex 401 on Surface A | Fresh staging token (don't commit) or run 16873-TC4 on B/C |
| ~~T&C modal blocks 177070~~ **RESOLVED 2026-07-09** | Fully testable | Agree path (checkbox + confirm) — S1.1 step 6; agreeing creates no booking (verified in source; witnessed live 2026-07-10) |
| Synthetic key events untrusted | Enter/Space can never be automated | Physical keyboard for HUMAN steps |
| PR #464 unmerged | SDK results are branch-build | S5.0 runbook, then S5.1 artifact checks |
| PR #1594 unmerged; **BE deploys only on `v*` tags** | 16878 phase 2 blocked; merge alone ships nothing | Review → merge → tag release → S5.5 landed check |
| **BE + GX themes override the SDK default theme** | Asterisk-contrast fix inert on the audited surface and GX | §17a one-line PRs |
| Local bookingengine-front on `fix/PAYM-16878-…` | Local BE shows `aria-haspopup` staging lacks | Only staging observations count for 16878 |
| ~~CVV=true DLocal property unidentified~~ **RESOLVED 2026-07-10** | S2.7 item 4 positive case | **Lemon Lodge 8950738579357740** (DLocal VERIFIED, CVV required, card+prompt_pay) |
| **`./cb create-reservation` broken (found 2026-07-10)** — wizard 404s on `/connect/room_types/get_room_types` (route removed, staging backend 8.337.0-rc0); CLI's `/connect/reservations/add_reservation` returns HTTP 200 with an **empty body and creates nothing** | Any step that says "create a reservation via script" | BE checkout flow needs no pre-created reservation (S1.1); for PBL vehicles create reservations manually in the MFD UI; `get_reservations`/`get_reservation`/`PayByLink/create` routes still work (create-pbl OK). Fix the script separately (workspace tooling, not this epic) |
| **16879-TC2 has no test data on 177070** — no property description (needs >840 chars for the Read More) and no property-level T&C | 16879 closure requires TC2 | Populate 177070 Property Details in MFD (coordinate with Marcos — HTS test property) or use a property whose BE page already shows both buttons |
| 176970 (Adyen) has no confirmed reservation for a PBL | S4.6 | Create one in MFD UI first (or use Adyen backup 3358057265893428) |
| **Ready-made Tokenex PBL** (not a blocker — an unblock) | 16873-TC4 / S2.7 / S4 | `https://pay-by-link.cloudbeds-stage.com/#/payment/tuCF11.9e3572a7-9a2b-4198-ae6f-b743579e0015` — 923344, 55 THB, created 2026-07-10, **expires 2026-07-15**; recreate with `./cb create-pbl --property-id 923344 --reservation-room-id 40947861 --amount 55 --email john.doe@example.com` |

## §18a. Conscious scope limitations (stated, not hidden)

| Limitation | Rationale / mitigation |
|---|---|
| **VoiceOver only** — no NVDA/JAWS | Strong evidence on corrected native semantics; if AudioEye re-verification fails on Windows SR behavior, look here first. Optional hardening, not a gate. |
| **Chrome only** | Snippets assume Chrome. VO announcements occasionally flaky in Chrome — cross-check Safari before recording a VO FAIL. |
| **Desktop viewport only** | Matches the audit. |
| **No real payment in Session 1** | Only S3.3/S4 happy paths submit, staging + test cards. |
| ~~BE SDK path assumed~~ **VERIFIED 2026-07-09** | `use-payment-sdk` ON, fallthrough `true`, stage-ga + production. S5.4 re-confirms at release. |
| **ModalPaymentInProgress "Click to continue"** (Link→Button in BENG-4058) | Outside #103–#110; reachable only in external/3DS popup flows; guarded by a unit test asserting the button role. Spot-check if an external-payment flow is ever exercised. |
| **Adyen expiry/CVC messages** (`Invalid date`, `3 digits`) | Pre-existing hardcoded English, untouched by PR #464, out of epic scope (S4.6 logs, doesn't fail). If S4.6 is impossible: the whole Adyen path is code-inspection only (`CardInputControl` changes). |
| **`invalidField`/`invalidDate` es fixes** | Defensive/dead code — unobservable in UI (R1 annotations). |
| **External embedders (webcomponent)** | Receive fixes only at the next `pew` release — S5.6 note. |

## §18b. On FAIL — retest protocol

1. Log evidence per R7 on the child ticket; move the ticket to **In Progress**.
2. **SDK tickets (16873/74/75/80):** fix lands on `feat/PAYM-16872-wcag-payment-form`. After each fix commit, on the surface where it failed re-run: the failed TC, Snippets A/B/C, empty-submit errors (S2.3 steps 1–2), and re-export that surface's axe JSON. Re-witness a VoiceOver TC only if markup in the failed area changed.
3. **BE tickets (16876–16879 — fix vehicle already merged):** new fix PR in bookingengine-front → merge → **cut a `vX.Y.Z` tag** (deploys are tag-triggered) → wait for the stage-ga job → re-run the **entire Session 1 block** (`SecurePaymentLearnMore` is one shared component; any change invalidates all four tickets' evidence).
4. **Any FAIL threatening July 22:** post with full context to Marcos/Farrah in #payments_devs (the §17 epic-row thread); they make the ship/no-ship call.

## §19. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Demo won't start: `EACCES 0.0.0.0:80` | Set `port: 8090, host: 'localhost'` in `demo/webpack.demo.js` (local only) |
| Demo renders nothing after picking a property | Property-config 401 (expired token) — S2.0 step 5 workarounds; watch Network |
| PBL cert warning | Self-signed — Advanced → Proceed |
| BE doesn't reflect branch changes | Stale bundle — `.RequiredFieldsNote` false → re-run `./psw beng`, `Cmd+Shift+R`; yalc `file:.yalc/...` |
| `.RequiredFieldsNote` still absent after rebuild | `use-payment-sdk` flag (verified ON 2026-07-09, but re-check) — console-filter `PaymentSDK module visible`; also `disablePaymentSDKOnIFrames` if embedded |
| Method accordion shows no SDK radios (Snippet F `[]`) | Legacy `InternalPaymentComponent` path — same flag check; or run 16880 on PBL |
| Asterisks red on Surface C | **Expected until §17a BE PR** — record under 16874-TC4, not a plan error |
| Spanish strings wrong on Surface C | Two traps: you're on staging instead of the local dev host (S3.1.5), or you expected the demo's legend strings instead of the BE's (R1 legend table) |
| `npm test` Playwright error | `npx playwright install chromium` |
| `npm test` `EPERM mkdir /private/tmp/jest_*` | Normal terminal, not sandboxed |
| VO reads too much/too little | Reset verbosity; caption panel is the evidence |
| VO silent/odd in Chrome | Cross-check Safari before FAIL (§18a) |
| Reservation link expired or consumed by happy-path | `./cb create-reservation` → re-run S3.0 step 4 branch check |
| Staging redirects to login | Re-auth (`./cb open-property`) before trusting any result |
| `./cb` staging scripts report "Session expired" with a Portuguese marketing-page title | Two causes (2026-07-10): the scripts execute in the **first** Chrome tab on the staging domain — a BE guest tab shadows the MFD tab (close/park BE tabs, keep an MFD `/connect/<id>` tab first); or the route is genuinely gone (`get_room_types` → 404, `add_reservation` → empty 200 — see §18) |
| Demo shows a red "Compiled with problems" overlay | Expected on the branch (7 non-fatal TS errors) — dismiss with ✕; the demo works underneath (S2.0 step 5) |
| BE dev server: "Something is already running on port 3000" | PBL/stale dev server holds 3000 — `lsof -nP -iTCP:3000 -sTCP:LISTEN`, kill it or `PORT=3001 BROWSER=none npm start` |
| Guest details won't submit ("Required field" under the Cancel-for-Any-Reason box) | The Hopper HTS CFAR widget (iframe) requires a choice — pick "No thanks…" (S1.1 step 5); synthetic clicks don't register inside the iframe, keyboard does |

## §20. Effort and order

| Session | Time | Yields |
|---|---|---|
| 1 — Staging BE Learn More (now incl. locale check, reverse wrap, two-instance sweep, Read More TC) | ~35–40 min | Closes 16876/16877/16879 + 16878 phase 1 — **do first, no build** |
| 2 — Surface A demo (incl. asterisk TC, corrected Spanish, Tokenex if unblocked) | ~75 min | 16873/74/75 VO evidence, Spanish, axe ×2 |
| 3 — Surface C BE branch (incl. Contact group, headings rotor, French fallback, no-method observation, reordered cross-cutting) | ~90–105 min | Authoritative SDK results + 16880 + happy path |
| 4 — Surface B PBL (incl. Adyen S4.6) | ~50 min | Spot-check + Adyen + gaps from 3 |
| 5 — Post-merge (runbook, 3 MFD sites, GX, prod, webcomponent, 16878-TC4) | ~60 min | Release gates + AudioEye-request gate |
| **Total hands-on** | **≈ 5.5 hrs** | |

Recommended sequencing unchanged: Session 1 first (no build, three In Review tickets + 16878 phase 1 in ~40 min), then A (fastest SDK loop), C (authoritative), B, and 5 after merge/release.

---

## Debug run log (2026-07-10)

Every executable (non-HUMAN) step was dry-run against the live environments; the plan text above was fixed in place where reality disagreed. Verdicts: **OK** (worked as written), **FIXED** (plan text corrected — see the section), **BLOCKED** (needs a human/data action first). PRs re-checked at start: #464 OPEN no approvals, #1594 OPEN — all pre-merge expectations apply.

| Step | Verdict | What happened |
|---|---|---|
| S1.1 step 1 — QuHmMz resolves | OK | Redirects to `/en/reservation/QuHmMz?currency=usd` "Search availability". **No sidebar/Learn more on this page** — flow context added to S1.1. |
| S1.1 steps 2–4 — dates/room flow | FIXED | Room "Add" now opens a Quantity/Adults popover needing Confirm. "Only boys" rate \$35.27 < PayPal's \$50 min — plan now points at "Deluxe Queen" \$59.96. Sidebar (with Learn more) appears on the room-list page as soon as a room is added. |
| S1.1 guest details | FIXED | Two unadvertised required items on 177070: custom field "TEST CFN - no invoice", and a **required Hopper HTS Cancel-for-Any-Reason widget in a cross-origin iframe** (mouse clicks from automation don't register in it; keyboard does). Phone is required — added to R3. |
| S1.1 step 6 — T&C Agree path | OK (**first live witness**) | Checkbox exact label "I have read and agreed to Terms and Conditions" → "Confirm & Complete Booking" → modal closes, payment page stays open, Book Now disabled, **no booking created**. |
| Snippet H pre-merge values | OK | `BUTTON / button / "Learn more about secure payment" / haspopup null / tabIndex 0` on the live page. |
| S1.7 two-instance expectation (Snippet I) | OK | Exactly **2** interactive instances with Card expanded (sidebar + card slot), identical testid/label. v4's rewrite is correct. |
| S1.7b Read More (Snippet K) | **BLOCKED** | `[]` on 177070 — property has no description (button needs >840 chars) and no property-level T&C (`hasTermsAndConditions` false; source-verified conditions). Data precondition added; labels/keys re-verified in BE locales (en-US.json:573-575). |
| Snippet J selector (`.chakra-form__required-indicator`) | OK | Matches live BE DOM; staging (released SDK + BE theme) returns `rgb(229, 62, 62)` — exactly the predicted pre-§17a Surface-C value. Demo-side color check pending (browser access was withdrawn mid-run; expected `rgb(182,65,73)` per source). |
| Snippet L selector (`.TabButton`) | FIXED | Matches; **5 rows on 177070** (card, pay_pal, ebanking, apple_pay, google_pay), not 2 — R5 updated. Initial state all `aria-expanded="false"`; exactly one `true` after selection. |
| Snippet F on staging | OK | Radios `tabIndex: 0, ariaHidden: null` = the audit's pre-fix state, still live (PR #464 unmerged) — confirms staging can't witness 16880's fix. |
| S2.0 demo boot | FIXED | Port/host edit + proxy `onProxyReq` strip + `localStorage.__paym_sdk_api_url` **works end-to-end**: 335459 form renders with branch fixes (note + legends). New: 7 non-fatal TS errors put a red webpack overlay over the page — dismiss with ✕ (documented, exact diff added). |
| S2.7 item 4 CVV=true property (R5 curls) | OK → resolved | **Lemon Lodge 8950738579357740**: DLocal VERIFIED, `requireCvvForPayment: true`, card+prompt_pay. 923343 = Stripe INCOMPLETE (wrong gateway), Carrot Farm = no processors, Wok this Way = CVV false. |
| S3.0 `./psw beng` | FIXED | Builds + yalc-links (verified `file:.yalc/...` in BE package.json) then watches — **prints no dev URL and starts no server**. BE dev server must be started separately: `BROWSER=none npm start` → localhost:3000 (collides with PBL/stale processes; `PORT=3001` verified). Sandboxed shells stall its `npm install` — normal terminal. |
| S3.0 locale URL shapes | OK | `http://localhost:3001/{es,fr}/reservation/QuHmMz[/payment]` all serve (HTTP 200). Content assertions remain for the witnessed pass. |
| `./cb create-reservation` | **BLOCKED (broken)** | Wizard: `/connect/room_types/get_room_types` → **404** (route removed; staging backend 8.337.0-rc0). CLI: `add_reservation` → HTTP 200 **empty body, creates nothing**. Workarounds written into S1.1/S3.0/S4; script fix is separate workspace tooling. Also: the chrome-api runs in the **first** staging Chrome tab — a BE guest tab shadows the MFD tab. |
| `./cb create-pbl` | OK | Created live PBL on 923344 (55 THB, expires 2026-07-15) — link in §18. Real domain is `pay-by-link.cloudbeds-stage.com/#/payment/<code>.<uuid>` — S4 step 2 corrected. **176970 has zero confirmed reservations** → S4.6 precondition added. |
| PayPal row on 177070 ≥\$50 | OK | Renders at \$59.96 (plus Bank Transfer / Apple Pay / Google Pay). 16880 testable. |
| S5 read-only commands | OK | `gh run list --workflow=stage-prod.yml` works (latest tag v1.13.0, 2026-07-06; note two old runs show `waiting` on prod-ga approval — normal). Remote-entries curl → `"v1.13.0" / "2026-07-06T15:37:55Z"` (matches — good landed-check example). `dev:payment-element-webcomponent` exists in root package.json (not dispatched). |

**Left running after this session (for the witnessed pass):** `./psw beng` watcher; BE dev server on `http://localhost:3001`; PT demo on `http://localhost:8090` with the local (uncommitted) `webpack.demo.js` edits still applied — **revert `packages/payment-tokenization/demo/webpack.demo.js` when done**.

**Still unverified (needs browser/human):** demo Snippet J color on the branch (expected `rgb(182,65,73)`); `.RequiredFieldsNote === true` on the local yalc-linked BE (S3.0 branch check); all HUMAN TCs.
