# PAYM-16872 — Learn More (Groups B + C) Staging Verification

**Date:** 2026-07-07
**Verified by:** Claude (PinchTab headless Chrome against staging)
**Component under test:** `SecurePaymentLearnMore.tsx` (`repos/bookingengine-front/src/view-layer/components/Payment/SecurePaymentLearnMore.tsx`), rendered inside the Reservation Summary card (`ShoppingCartCard.tsx`) on the Booking Engine checkout flow.
**Related plan:** [completion plan, Step 4](./paym-16872-wcag-completion-plan.md)

## Environment

- **Property:** Home sweet home (staging property 177070, Stripe Platform / CBPay)
- **Booking Engine URL:** `https://hotels.cloudbeds-stage.com/reservation/QuHmMz`
- **Payment page URL verified:** `https://hotels.cloudbeds-stage.com/en/reservation/QuHmMz/payment?currency=usd&checkin=2026-07-10&checkout=2026-07-11`
- **Flow walked:** dates Jul 10–11 → room "Only boys / Flexible 4 Day" → guests → payment. No payment was submitted ("Confirm & Complete Booking" never clicked).
- **PR #1594 state at test time:** OPEN (not merged) — `gh pr view 1594` → `state: OPEN, mergedAt: null`. Staging therefore runs the BENG-4058 version of the component **without** `aria-haspopup`.

## DOM snippet (captured live on the payment page URL)

```html
<button aria-label="Learn more about secure payment"
        data-testid="secure-payment-learn-more"
        type="button" class="d-6wcvs5">Learn more</button>
```

Dialog it opens (captured live):
`role="dialog"`, `aria-modal="true"`, `aria-labelledby="chakra-modal--header-:r8:"` → accessible name **"Secure Online Payment"**.

## Per-ticket results

### PAYM-16876 (#106 — keyboard operability) — **PASS**

- The control is a real `<button type="button">` (not a link, not a clickable div) — confirmed in the live DOM on the payment page.
- `tabIndex` is `0` and the element appears in the page's computed tab order (verified by enumerating focusable elements; the button is present and visible).
- Activating the control opens the "Secure Online Payment" dialog (verified live; see #108 section for focus behavior).
- Repo-side, `SecurePaymentLearnMore.a11y.test.tsx` asserts role, accessible name, keyboard activation, and axe-clean rendering.
- **Tooling caveat:** synthesized Enter/Space key events from the automation tool were not delivered as trusted keys (the same dispatch path inserted a literal tab character into a text field, and twice hung the CDP session), so keyboard activation could not be demonstrated end-to-end in the headless browser. This is an automation limitation, not an app defect: Enter/Space activation of a native `<button>` is browser-native behavior and cannot be lost without an explicit `preventDefault` (none exists in the component). Escape key delivery did work (see #108). If a human-witnessed keyboard pass is wanted for the ticket, it is a 30-second check.

### PAYM-16877 (#107 — descriptive link text) — **PASS**

- Accessible name is computed from `aria-label="Learn more about secure payment"` (captured in the live DOM above).
- The visible text "Learn more" is a prefix of the accessible name, satisfying WCAG 2.5.3 Label in Name.
- Visible text remains "Learn more" next to the "Secure Online Payment" message, as designed.

### PAYM-16879 (#109 — identical link text) — **PASS on the payment page; recommend close**

Full-page sweep on the payment page URL (regex `/learn\s*more/i` over `document.body.innerText` plus all `a, button, [role=button], [role=link]` elements):

| # | Element | Visible text | Destination |
|---|---------|--------------|-------------|
| 1 | `button[data-testid=secure-payment-learn-more]` | "Learn more" | Opens "Secure Online Payment" dialog |

That is the **only** instance on the payment page — no other "Learn More"/"Learn more" text exists anywhere on it. The room-selection and guest-details pages were also swept during the walk-through; neither contains any other "Learn more" text (room page uses "View details …", guest page uses "More information" — both already distinct).

**Verdict: #109 can be closed.** No follow-up ticket is needed for non-SDK instances on the Booking Engine checkout flow — the audit-era duplicates no longer exist on the current staging build. (The Guests-page recurrence called out in the completion plan as belonging to Farrah's team was not reproduced either, but if the audit referenced a different surface than this flow, that remains outside this epic per the plan.)

### PAYM-16878 (#108 — dialog announcement / focus) — **PARTIAL, as expected (PR #1594 not merged)**

- `aria-haspopup`: **absent** on staging (`haspopup: null` in the captured DOM). This is the expected state — the attribute is added by [PR #1594](https://github.com/cloudbeds/bookingengine-front/pull/1594), which is still open. The local `fix/PAYM-16878-learn-more-aria-haspopup` branch contains it; staging main does not. **Re-verify this single attribute after #1594 merges and deploys.**
- Focus management (already provided by Chakra `Modal` on staging today) — all **PASS**, verified live:
  - Opening the dialog moves focus inside it (focus lands on the dialog's Close button; `dialog.contains(document.activeElement) === true`).
  - Dialog has `role="dialog"`, `aria-modal="true"`, and accessible name "Secure Online Payment" via `aria-labelledby`.
  - Pressing Escape closes the dialog.
  - After close, focus returns to the trigger (`document.activeElement` is `button[data-testid=secure-payment-learn-more]`).
- The audit's original "focus jumps to top of page" claim **does not reproduce** on the current staging build.

## Screenshots

Saved under `docs/tickets/paym/evidence/paym-16872/`:

| File | Shows |
|------|-------|
| `payment-page-control.png` | Payment page (`/payment` URL) with the Reservation Summary sidebar showing "Secure Online Payment **Learn more**" (T&C modal auto-open in foreground — see note below) |
| `security-dialog-open.png` | "Secure Online Payment" dialog open with PCI/SSL badges, triggered from the Learn More control |

(The `tc-*.png` files in the same directory are from the separate SDK test-plan run and are not part of this verification.)

## Flow notes / caveats

1. **Payment page auto-opens a Terms and Conditions modal** for this property, and dismissing that modal (Close or Escape) navigates back to the guest-details step by design. The payment page can only be held open with the T&C modal in front. The static checks (#106 DOM, #107 name, #108 haspopup, #109 sweep) were therefore captured live **on the payment page URL** via DOM queries, while the interactive dialog checks (open / focus-in / Escape / focus-return) were run on the same component instance in the Reservation Summary sidebar on the guest-details page — it is the identical `SecurePaymentLearnMore` rendered by the same `ShoppingCartCard` on every checkout step.
2. Trusted keyboard-event delivery from the automation stack was unreliable (see #106 caveat); Escape delivery succeeded, Enter/Space delivery did not, and two CDP sessions hung after key dispatch. Recommend a 1-minute manual Tab/Enter spot-check when attaching evidence to PAYM-16876 if strict end-to-end keyboard proof is required.
3. No booking was created and no payment method was entered at any point.

## Recommended ticket actions

| Ticket | Action |
|--------|--------|
| PAYM-16876 (#106) | Close (optionally after 30-sec manual Tab/Enter witness) |
| PAYM-16877 (#107) | Close |
| PAYM-16879 (#109) | Close — payment-page sweep found only the secure-payment instance; no follow-up ticket needed |
| PAYM-16878 (#108) | Keep open until PR #1594 merges + deploys; then re-check `aria-haspopup="dialog"` on staging (focus management already verified passing) |
