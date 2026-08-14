# Payment Page WCAG Fixes — Manual Testing (PAYM-17351…17355)

Fixes from the AudioEye audit (BENG-4259, findings #15–#19), all in `payment-sdk-workspaces`
(branch `fix/PAYM-17351-payment-page-wcag`).

## Setup

1. In `payment-sdk-workspaces`, run `./psw beng` (builds the SDK and yalc-links it into
   `bookingengine_front` with live reload), then start the booking engine.
2. Open the payment step for a property with **2+ payment methods** (e.g. Credit Card +
   Bank Transfer): `https://hotels.cloudbeds-stage.com/en/reservation/<code>/payment-processor`.
3. Turn on a screen reader — NVDA on Windows/Chrome (what the audit used) or VoiceOver on macOS.
4. PAYM-17351/17352/17354 target the **TokenEx** card form; use a property whose gateway is
   TokenEx (Stripe/Adyen paths were fixed earlier under PAYM-17097/17286).

## Tests

| Ticket | Steps | Expected |
|---|---|---|
| PAYM-17355 | Tab into the payment-method options | SR announces "Select your preferred payment method" as the group's legend when entering the radio/option group |
| PAYM-17353 | Move SR cursor over the Credit Card option | Only "Credit Card" is announced — no unlabelled graphic for the card image |
| PAYM-17354 | Tab into the Card number, then CVV field | Announced as "Card Number" / "CVV" — not a long URL/token string |
| PAYM-17352 | Enter an invalid card number (e.g. 1234), tab out, press **Continue** | Focus moves into the Card number field, not stuck on Continue |
| PAYM-17351 | Same action as above | SR announces "Card Number: Enter a valid card number" when the error appears/field is focused |

## Regression sweep (keyboard only, 2 min)

- Tab through the whole payment form — every field reachable, visible focus ring, no traps.
- Fix the card number, submit again — payment completes as before.
- Single-payment-method property still renders the card form (no legend, no visual change).
