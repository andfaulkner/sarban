# Payment Page WCAG Fixes — Manual Testing (PAYM-17351…17355)

Fixes from the AudioEye audit (BENG-4259, findings #15–#19), all in `payment-sdk-workspaces`
(branch `fix/PAYM-17351-payment-page-wcag`).

## Setup

1. In `payment-sdk-workspaces`, run `./psw beng` (builds the SDK and yalc-links it into
   `bookingengine_front` with live reload), then start the booking engine.
2. Open the payment step for a property with **2+ payment methods** (e.g. Credit Card +
   Bank Transfer): `https://hotels.cloudbeds-stage.com/en/reservation/<code>/payment-processor`.
   Use [Krackin' Kallie's · 997780](https://hotels.cloudbeds-stage.com/reservation/qmBz4i)
   (Stripe/CBPay, Card + Bank Transfer + Affirm — smart policies disabled, real deposit).
   Details in "Properties" below.
3. Turn on a screen reader — NVDA on Windows/Chrome (what the audit used) or VoiceOver on macOS.
4. PAYM-17351/17352/17354 target the **TokenEx** card form; use a property whose gateway is
   TokenEx (Stripe/Adyen paths were fixed earlier under PAYM-17097/17286):
   [Vanilla Villas · 923344](https://hotels.cloudbeds-stage.com/reservation/tuCF11) (DLocal) or
   [Tokenex Test 2 · 173831](https://hotels.cloudbeds-stage.com/reservation/cduJiz)
   (Authorize.net).

## Tests

| Ticket | Steps | Expected |
|---|---|---|
| PAYM-17355 [1] | Tab into the payment-method options | SR announces "Select your preferred payment method" as the group's legend when entering the radio/option group |
| PAYM-17353 [2] | Move SR cursor over the Credit Card option | Only "Credit Card" is announced — no unlabelled graphic for the card image |
| PAYM-17354 [3] | Tab into the Card number, then CVV field | Announced as "Card Number" / "CVV" — not a long URL/token string |
| PAYM-17352 [4] | Enter an invalid card number (e.g. 1234), tab out, press **Continue** | Focus moves into the Card number field, not stuck on Continue |
| PAYM-17351 [5] | Same action as above | SR announces "Card Number: Enter a valid card number" when the error appears/field is focused |

## Regression sweep (keyboard only, 2 min)

- Tab through the whole payment form — every field reachable, visible focus ring, no traps.
- Fix the card number, submit again — payment completes as before.
- Single-payment-method property — e.g.
  [Tokenex Test 2 · 173831](https://hotels.cloudbeds-stage.com/reservation/cduJiz)
  (card only per the property catalog) — still renders the card form (no legend, no
  visual change).

## Tickets
[1] https://cloudbeds.atlassian.net/browse/PAYM-17355
[2] https://cloudbeds.atlassian.net/browse/PAYM-17353
[3] https://cloudbeds.atlassian.net/browse/PAYM-17354
[4] https://cloudbeds.atlassian.net/browse/PAYM-17352
[5] https://cloudbeds.atlassian.net/browse/PAYM-17351

---

## Detailed testing steps

### Properties (step 2 & step 4 of Setup)

| Purpose | Property | Booking engine (direct link) | MFD dashboard |
|---|---|---|---|
| **Step 2 — multi-method** (Stripe/CBPay, Card + Bank Transfer + Affirm, verified 2026-08-18) | Krackin' Kallie's · `997780` | https://hotels.cloudbeds-stage.com/reservation/qmBz4i | https://hotels.cloudbeds-stage.com/connect/997780#/dashboard |
| Step 4 only — TokenEx card form (DLocal), smart policies force single-method | Vanilla Villas · `923344` | https://hotels.cloudbeds-stage.com/reservation/tuCF11 | https://hotels.cloudbeds-stage.com/connect/923344#/dashboard |
| Step 2 — multi-method (Stripe + PayPal + Bank Transfer, reverified 2026-08-17) | Home sweet home · `177070` (Stripe/CBPay) | https://hotels.cloudbeds-stage.com/reservation/QuHmMz | https://hotels.cloudbeds-stage.com/connect/177070#/dashboard |
| Step 4 — TokenEx (Authorize.net), single-method (also useful for the PAYM-17355 negative check) | Tokenex Test 2 · `173831` | https://hotels.cloudbeds-stage.com/reservation/cduJiz | https://hotels.cloudbeds-stage.com/connect/173831#/dashboard |

Notes:
- **Krackin' Kallie's (997780)** is the preferred pick for PAYM-17355/17353 (the
  fieldset/legend and decorative-image checks). It has smart policies *disabled*
  and collects a real deposit at booking (MXN 550), so the SDK renders Card +
  Bank Transfer + Affirm with the "Select your preferred payment method" legend.
  It uses Stripe/CBPay, not TokenEx, so **it cannot exercise PAYM-17351/17352/17354**
  (those require a TokenEx card form). Use a TokenEx property for those tickets.
- **Vanilla Villas (923344)** and **Home sweet home (177070)** have smart policies
  enabled. The booking engine sends `paymentMethodFilters: ["offline_only"]` to the
  SDK settings API, which returns only the card method regardless of how many methods
  are enabled in the property. The result is `amount: 0` and a single "Pay Later"
  card-guarantee form — the fieldset/legend never renders. These properties still
  work for PAYM-17351/17352/17354 (TokenEx card-form fixes) but **not** for
  PAYM-17355/17353 (multi-method legend/image checks).
- **Do not use "Wok this Way" (79249266790591)** — reverified 2026-08-17 via the
  payment-settings API and its Bank Transfer method is now disabled
  (`payment_methods: ["card"]` only), so the legend never renders there regardless
  of build.
- Method availability changes over time (it's shared test data); if a chosen
  property unexpectedly shows only one method, re-verify live rather than trusting
  this table — hit `POST /booking/property_info` for the property code to check
  `bank_transfers_enabled`/`paypal_enabled`/`credit_cards_enabled`, or just check
  the rendered payment step.
- "TokenEx property" = any non-Stripe/non-Adyen gateway (Authorize.net, DLocal,
  PayU, Maxipago) — those all route card entry through
  `TokenexCardForm`/`TokenexIFrameControl`.
- On **177070** keep the cart at **$50+** (PayPal has a min-amount constraint that
  hides the row below it) — "Deluxe Queen" at ~$60 works.
- The `<code>` in the BE URLs above is the property's booking-engine code, not a
  reservation id. You cannot deep-link straight to `/payment-processor` — walk the flow:
  open the BE link → pick dates → add a room → **Book now** → fill guest details →
  Continue to the payment step (`…/reservation/<code>/payment-processor`).

### Build sanity check (before testing anything)

The fixes only exist in the yalc-linked branch build (`./psw beng`, SDK 5.10.0 branch
`fix/PAYM-17351-payment-page-wcag`). On the payment step, run in the console:

```js
document.querySelector('fieldset > legend')?.textContent
```

`"Select your preferred payment method"` proves the branch build — the legend does not
exist on released SDK builds. Use
[Krackin' Kallie's](https://hotels.cloudbeds-stage.com/reservation/qmBz4i) for this
check — it has smart policies disabled and a real deposit, so the SDK renders multiple
methods. `undefined` on Krackin' Kallie's means you're on a stale bundle (rebuild /
hard-reload). Do **not** use Vanilla Villas or Home sweet home for this check — they have
smart policies enabled which forces the SDK to single-method card-guarantee mode
regardless of build (see Properties notes).

### Testing without a screen reader

Every fix lands as an inspectable DOM attribute, so Chrome DevTools is sufficient. Two
general-purpose tools, then per-ticket checks below:

- **Chrome DevTools Accessibility pane** — Elements → select node → Accessibility tab
  shows the computed accessible name/role. Enable the full-page accessibility tree via
  the "person" toggle. Docs: https://developer.chrome.com/docs/devtools/accessibility/reference
- **axe DevTools extension** (free) — automated scan; catches the "image without alt" /
  "frame without title" classes of these fixes:
  https://chromewebstore.google.com/detail/axe-devtools-web-accessib/lhdoppojpmngadmnindnejefpokejbdd
  (Accessibility Insights for Web is an equivalent alternative: https://accessibilityinsights.io/)

To "hear" the announcements without a screen reader, log every live-region update —
paste once on the payment step, then act:

```js
(() => {
  const seen = new WeakMap();
  new MutationObserver(() => {
    document.querySelectorAll('[role="status"], [aria-live]').forEach(el => {
      const text = el.textContent;
      if (text !== seen.get(el)) {
        console.log('[SR would announce]', JSON.stringify(text));
        seen.set(el, text);
      }
    });
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
})();
```

#### [!] PAYM-17355 — method group legend (fieldset/legend)

What this verifies: the "Select your preferred payment method" text is now a real
`<legend>` inside a `<fieldset>` that wraps the payment-method options, so assistive
tech announces it as the group's name.

**Prerequisite:** On released SDK builds the text renders as a plain `<div>` — the
`<fieldset>`/`<legend>` semantics are new on this branch. You must run `./psw beng`
(see Setup step 1) and hard-reload the payment step before proceeding. Run the build
sanity check above first; if `document.querySelector('fieldset > legend')?.textContent`
returns `undefined`, the branch build is not active.

1. Open
   [Krackin' Kallie's · 997780](https://hotels.cloudbeds-stage.com/reservation/qmBz4i)
   and walk the booking flow to the payment step (dates → room → Book now → guest
   details → Continue). Do **not** use Vanilla Villas or Home sweet home for this
   test — they have smart policies enabled, which forces an `offline_only` filter
   that reduces the SDK to a single card method (see Properties notes above).
2. You should see the text "Select your preferred payment method" above the method
   rows (Credit Card, Bank Transfer, Affirm). Right-click that text → **Inspect**.
3. In the Elements panel, confirm the highlighted node is a **`<legend>`** element.
4. Confirm its parent is a **`<fieldset>`**, and that the method rows are inside that
   same fieldset (expand the fieldset node — the Credit Card / Bank Transfer rows must
   be within it, not siblings of it).
5. Still in Elements, click the `<fieldset>` node, then open the **Accessibility** tab
   in the right-hand sidebar (next to Styles/Computed — click the `»` overflow arrow if
   you don't see it). Under "Computed Properties" expect:
   - **Role:** `group`
   - **Name:** `Select your preferred payment method`
6. Quick alternative to steps 2–5 — paste into the Console:

   ```js
   document.querySelector('fieldset > legend')?.textContent
   ```

   Pass: prints `"Select your preferred payment method"`. Fail: `undefined`
   (but first rule out a stale bundle — see "Build sanity check" above).
7. Negative check: repeat step 6 on the single-method property
   [Tokenex Test 2 · 173831](https://hotels.cloudbeds-stage.com/reservation/cduJiz)
   (card only per the property catalog). Expect `undefined` — no legend renders when
   there is no choice to make — and the card form still displays and works as before.

#### [!] PAYM-17353 — decorative card/method images hidden

What this verifies: the decorative brand images (the Mastercard icon beside the
"Credit Card" method row, the card-type icon inside the card form) now carry `alt=""`
plus `aria-hidden="true"`, so screen readers no longer announce an unlabelled graphic.

1. Open
   [Krackin' Kallie's · 997780](https://hotels.cloudbeds-stage.com/reservation/qmBz4i)
   and walk the booking flow to the payment step (dates → room → Book now → guest
   details → Continue). This property renders multiple method rows so the decorative
   icons beside each row are visible.
2. Find the small card-brand icon beside the "Credit Card" method row. Right-click it →
   **Inspect**.
3. In the Elements panel, confirm the highlighted `<img>` has **both** `alt=""` and
   `aria-hidden="true"` attributes.
4. Repeat steps 2–3 for the icon beside each other method row, and for the card-type
   icon inside the card form (near the Card number field), if one is visible.
5. Quick alternative to steps 2–4 — paste into the Console:

   ```js
   [...document.querySelectorAll('fieldset img, [data-testid="card-icon"]')]
     .filter(i => i.getAttribute('aria-hidden') !== 'true' && !i.alt)
   ```

   Pass: prints `[]` (an empty array). Fail: it lists the offending `<img>` elements —
   hover each entry in the console to highlight the image on the page.
6. Known-correct exception (TokenEx only), not a bug: switch to a TokenEx property —
   [Tokenex Test 2 · 173831](https://hotels.cloudbeds-stage.com/reservation/cduJiz)
   or [Vanilla Villas · 923344](https://hotels.cloudbeds-stage.com/reservation/tuCF11)
   — walk to the payment step, and type a real card number (e.g. `4111 1111 1111
   1111`) so the brand is detected. The brand icon (`data-testid="cardbrand-icon"`)
   gains `alt="Visa"`. A *detected* brand is informative and should be named; only the
   static decorative icons must be hidden. (This icon only renders inside the TokenEx
   card form — it does not exist on Stripe/CBPay properties like Krackin' Kallie's.)

#### [!] PAYM-17354 — TokenEx iframes titled with their field label

What this verifies: the secure TokenEx iframes (the Card number and CVV inputs) now
carry a `title` attribute matching their field label, so screen readers announce
"Card Number" / "CVV" instead of the iframe's long tokenized URL.

1. Open a TokenEx property —
   [Vanilla Villas · 923344](https://hotels.cloudbeds-stage.com/reservation/tuCF11) or
   [Tokenex Test 2 · 173831](https://hotels.cloudbeds-stage.com/reservation/cduJiz) —
   and walk the booking flow to the payment step. Select **Credit Card** if it isn't
   already open.
2. Wait until the Card number and CVV boxes are fully rendered and clickable — the
   titles are set when each iframe finishes loading, so an early check gives a false
   fail.
3. Right-click inside the Card number box → **Inspect**. In the Elements panel, find
   the `<iframe>` element inside the highlighted field container.
4. Confirm that iframe has `title="Card Number"`. Repeat steps 3–4 for the CVV box —
   expect `title="CVV"`.
5. Quick alternative to steps 3–4 — paste into the Console:

   ```js
   [...document.querySelectorAll('iframe')].map(f => f.title)
   ```

   Pass: the array includes `"Card Number"` and `"CVV"`. Fail: those entries are empty
   or the accessible name falls back to a `htp.tokenex.com/...?token=...` URL string.
   (The page may contain other, unrelated iframes — only the two secure fields matter.)
6. Optional double-check: select the iframe in Elements, open the **Accessibility** tab
   (right-hand sidebar, behind `»` if hidden) — **Name** must read `Card Number` /
   `CVV`, not a URL.

#### [!] PAYM-17352 — focus moves to the invalid TokenEx field on failed submit

What this verifies: submitting the form with an invalid card number moves keyboard
focus into the Card number field, instead of leaving it stuck on the submit button.

1. On the TokenEx property's payment step (same setup as PAYM-17354 step 1), fill in
   **every field except Card number with valid values** — the fix focuses the *first*
   invalid field in DOM order, so any other empty required field would legitimately
   steal the focus and mask this test.
2. Click into the Card number box and type `1234`.
3. Press Tab to leave the field — the "Enter a valid card number" error renders under
   the field.
4. Press the **Continue / submit** button.
5. Expected, visually: the focus/caret lands inside the Card number box (focused-field
   styling on the box), not on the button you just clicked.
6. To confirm from the console, run *after* the submit (click into the console without
   clicking the page, or evaluate via a DevTools snippet — clicking the page moves
   focus and invalidates the check):

   ```js
   ({ tag: document.activeElement.tagName, title: document.activeElement.title })
   ```

   Pass: `{tag: "IFRAME", title: "Card Number"}`. The secure input is cross-origin, so
   from the host page's view the focused element is the titled iframe itself.
7. Supporting attribute check — paste into the Console:

   ```js
   document.querySelector('[data-secure-field="cardNumber"]')
     .getAttribute('aria-invalid')
   ```

   Pass: `"true"` while the error is showing.

#### [!] PAYM-17351 — error announced via live region

What this verifies: when the Card number field has an error and receives focus, a
visually-hidden live region announces "Card Number: Enter a valid card number" — the
part a screen reader speaks — instead of the error appearing silently.

1. On the TokenEx property's payment step, paste the **MutationObserver snippet** from
   "Testing without a screen reader" (top of this section) into the Console. It stays
   armed for the rest of the session and prints a `[SR would announce]` line every time
   a live region changes.
2. Repeat the failed submit from PAYM-17352: everything valid except Card number =
   `1234` → Tab out → press **Continue**.
3. Expected in the Console, at the moment focus lands in the Card number field:

   ```
   [SR would announce] "Card Number: Enter a valid card number"
   ```

   That string is exactly what a screen reader would speak. (The live region itself is
   a visually-hidden `<span role="status" aria-live="polite">` just below the field —
   inspectable in Elements if you want to see it.)
4. Press Tab to leave the field. Expected: the Console logs a clear —
   `[SR would announce] ""`. This is by design: emptying the region lets a *refocus* of
   the same field re-announce an unchanged message.
5. Shift+Tab back into the Card number field. Expected: the same
   `"Card Number: Enter a valid card number"` line logs again.
6. Fix the card number (e.g. `4111 1111 1111 1111`), Tab out, then focus the field
   again. Expected: only the clear (`""`) — no stale error is announced once the value
   is valid.

### Optional: quick real-SR spot check (macOS)

DOM checks prove the wiring; a 2-minute VoiceOver pass (⌘+F5, then Tab through the form)
confirms the actual utterances if you want belt-and-braces before closing the tickets.
The audit's reference combo is NVDA + Chrome on Windows — only escalate to that if a
finding is disputed.