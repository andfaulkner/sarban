# Glossary

Cloudbeds / MFD terms and acronyms that come up in this workspace. Keep entries short and link to the source of truth rather than restating it.

## CFAR — Cancel For Any Reason

A Booking Engine add-on where the guest pays an extra fee at checkout for insurance-style coverage that lets them cancel a reservation (including a non-refundable rate) and get a full refund of the room cost, no reason required.

- **Provider:** Hopper / HTS (Hopper Technology Solutions). HTS is the Merchant of Record for the CFAR fee: it charges the guest's card directly and the fee never appears on the property folio. Cloudbeds earns a commission.
- **Guest flow:** the offer appears on the BEng guest-info page ("Yes, make my booking refundable"), priced per reservation by HTS via `POST /external-offers/v1/offers`. On cancellation HTS refunds the guest directly; the hotel keeps what it already collected. Guests must cancel before the CFAR deadline (e.g. 48h before check-in) for the coverage to apply; after that the property's normal policy applies.
- **Rollout:** piloted 2025, gradually enabled through Q1 2026; since 2026-03-16 new properties with a connected payment gateway are auto-enabled. Property-level toggle in Booking Engine settings › Payment (BENG-3566) with change-log tracking (BENG-3567). Slack: `#rollout_cancel_for_any_reason`.
- **LD flags:** `feature.booking-engine.enable-toggle-for-cfar`, `feature.booking-engine.external-offers-enabled`.
- **Code touchpoints:** `bookingengine-front` (`isCfarInCart()` → `isCfar` prop on `PaymentElement`), `payment-sdk` (sends `is_cfar` to `/v2/settings`), MFD `SettingsV2Mapper` (forces billing first/last name mandatory and CVV required when `is_cfar` is true).
- **References:** Confluence "Cancel for Any Reason (CFAR)" (space AD, page 4049535028; stage/prod test properties and test card); local notes in `docs/investigations/cfar-billing-fields-not-showing.md`.
