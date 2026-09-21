# CFAR billing fields not showing on Smart Policies 3

## The feature

PR #490 (`feat(sdk): forward isCfar so the settings endpoint can promote fields`) added:

1. `isCfar` prop on `PaymentElement` and the `is-cfar` attribute on the web component
2. `usePaymentElementSettingsV2` sends `is_cfar: !!isCfar` in the POST body to `/v2/settings`
3. The MFD backend's `SettingsV2Mapper.mapBillingDetails()` (line 341) promotes `first_name` and `last_name` to `BILLING_ADDRESS_FIELD_MANDATORY` when `is_cfar` is true, and `requireCvv` is forced true (line 208)
4. `CreditCardForm` renders `billingFirstName` and `billingLastName` fields (lines 862-898) when `billingConfig?.billingFirstName` is truthy, with `given-name` / `family-name` autocomplete

## What we verified

- **CFAR offer works on staging.** Smart Policies 3 (96516109742208, US2, CBPay Stripe) shows the Hopper "Cancel for Any Reason" offer on the guest info page. The external-offers API (`POST /external-offers/v1/offers`) returns 200.
- **CFAR offer works locally.** Running `./psw beng` + `npm start` on bookingengine-front with the browser plugin, the CFAR offer appears and can be selected.
- **BEng passes `isCfar`.** `PaymentComponent.tsx:259` passes `isCfar={isCfar}` to `<PaymentElement>`. `isCfar` comes from `isCfarInCart()` which checks `Store.property.cart.travelInsurance.offerId !== 'none'`.
- **SDK bundle has the changes.** The yalc-linked SDK 5.11.0 at `.yalc/@cloudbeds/payment-sdk/index.js` contains `is_cfar:!!j` (settings request) and `isCfar:C}=M` (prop destructure), plus `billingFirstName`, `given-name`, `family-name` rendering code.
- **Backend has `is_cfar` handling.** The commit (`89664b0c045`) is on `main` and deployed. `SettingsRequest.php:71` accepts `is_cfar`, `SettingsV2Mapper.php:341` promotes billing fields.
- **Stripe Payment Element flag is OFF** for Smart Policies 3 in all LD environments (dev-ga, stage-ga, prod-ga). So the SDK should render `CreditCardForm`, not `StripePaymentElement`.
- **All CFAR/external-offers LD flags are on** in stage for this property:
  - `feature.booking-engine.enable-toggle-for-cfar` - ON
  - `feature.booking-engine.external-offers-enabled` - ON

## What we haven't verified

- **Whether `is_cfar: true` is actually in the settings request body.** We confirmed the code sends it, but haven't intercepted the actual network request to see the payload.
- **Whether the settings response includes `billingFirstName` / `billingLastName` in `billingAddressFields`.** The backend code promotes them, but we haven't seen the actual response.
- **Whether `CreditCardForm` receives `billingConfig` with those fields.** The data flows through `ProcessorProvider` (line 556: `billingConfig={settings?.billingAddressFields}`), but we haven't confirmed the prop reaches the component.
- **Whether `billingConfig?.billingFirstName` is truthy.** The field might be in the response but structured differently than the component expects (e.g., nested differently, or the field name doesn't match).

## Reproduction

1. Run `./psw beng` in `repos/payment-sdk-workspaces`
2. Run `npm start` in `repos/bookingengine-front`
3. Enable the browser plugin for the staging page
4. Navigate to Smart Policies 3 BEng: `https://us2.cloudbeds-stage.com/reservation/B9hBFj`
5. Search dates Sep 20-22, add King room (Rate Plan - 10 days - Without Addons, $1,000)
6. On guest info page, select "Yes, make my booking refundable" (+$325)
7. Fill guest details, proceed to payment
8. **Expected:** billing first name and last name fields appear in the card form
9. **Actual:** only cardholder-name, card-number, expiration, CVC appear - no billing name fields

## Key files

| File | What it does |
|---|---|
| `payment-sdk/src/components/payment-element/PaymentElement.tsx:148,180` | Destructures `isCfar`, passes to `usePaymentElementSettingsV2` |
| `payment-sdk/src/queries/usePaymentElementSettingsV2.ts:60` | Sends `is_cfar: !!isCfar` in settings POST body |
| `payment-sdk/src/components/payment-methods/CreditCard/CreditCardForm.tsx:862-898` | Renders billingFirstName/billingLastName when `billingConfig?.billingFirstName` truthy |
| `mfd/classes/.../SettingsV2Mapper.php:318-347` | `mapBillingDetails()` promotes first_name/last_name to mandatory when isCfar |
| `mfd/classes/.../SettingsRequest.php:71` | `public bool $is_cfar = false` |
| `bookingengine-front/src/business-layer/utils/payment.ts:68-70,115` | `isCfarInCart()` and `getBasePaymentProps()` |
| `bookingengine-front/src/view-layer/components/Payment/PaymentComponent.tsx:259` | Passes `isCfar={isCfar}` to PaymentElement |

## LD flags

| Flag | LD env | Status for Smart Policies 3 |
|---|---|---|
| `feature.booking-engine.enable-toggle-for-cfar` | stage | ON |
| `feature.booking-engine.external-offers-enabled` | stage | ON |
| `feature.payment-processing.enable-stripe-payment-element` | stage-ga | OFF (not in target list) |

## Next step

Intercept the actual `/v2/settings` request and response on the payment page to see:
1. Is `is_cfar: true` in the request body?
2. Does the response's `billingAddressFields` include `billingFirstName` and `billingLastName`?
3. If yes to both, why isn't `CreditCardForm` rendering them?

If `is_cfar` is `false` in the request despite CFAR being in the cart, the issue is in how `isCfarInCart()` evaluates at the time `usePaymentElementSettingsV2` fires (possible timing issue - settings might fetch before the cart state is updated).

## Findings (2026-09-16)

Root cause: the browser was running the deployed stage BEng bundle, not the local build. The deployed bundle pins `@cloudbeds/payment-sdk` 5.10.1, which does not send `is_cfar`. The backend and the local SDK code are fine.

### Live capture (Smart Policies 3, us2 stage, CFAR in cart, Andrew's Chrome)

Settings request body sent by the page:

```json
{"property_id":96516109742208,"origin":"https://us2.cloudbeds-stage.com","payment_method_filters":["offline_only"]}
```

No `is_cfar` key at all. Response: `billing_address_fields: []`, `card.require_cvv: true`, `processor: stripe`.

Same request replayed from the page with `is_cfar: true`:

```json
{"billing_address_fields":{"first_name":"mandatory","last_name":"mandatory"},"require_cvv":true}
```

So the us2 stage backend promotes the fields correctly. `billingConfigApiToObject` in `payment-sdk/src/utils/billing.ts` turns `first_name: mandatory` into `billingFirstName: {required: true}`, which is exactly what `CreditCardForm` checks.

### Why the local build never loaded

- The deployed `vendors-cloudbeds-payment-sdk.chunk.js` on us2 stage contains no `is_cfar` string. `bookingengine-front` main's lockfile pins SDK 5.10.1.
- In Andrew's Chrome the Booking Engine Dev Tools extension is installed (`window.initBookingEngineExtension` exists) but "Override Frontend" is not in effect: `main.js` and all chunks load from `static*.us2.cloudbeds-stage.com`, a probe `<script>` to a `/static/js/` CDN URL loads without redirect, and locale fetches are not redirected either.
- Even with the override on, it would not have worked today. The extension redirects to `https://localhost:3000`. Port 3000 is shared: `127.0.0.1:3000` is the Pay-By-Link https preview (`packages/pay-by-link`, from the PAYM-17589 e2e work) and `[::1]:3000` is the BEng Vite server over plain http. Chrome would either get the PBL index.html or a TLS failure.
- The "CFAR offer works locally" check in the earlier notes does not distinguish local from CDN: the offer also appears on the deployed build.

### Timing hypothesis (ruled out for the normal flow)

`Payment.tsx:407` spreads `getBasePaymentProps()` on every render of the payment page, and CFAR is chosen on the guest page before the payment page mounts, so `isCfar` is already true when `usePaymentElementSettingsV2` first fires.

### To actually test PR #490 locally

1. Stop the Pay-By-Link preview on port 3000 (or move it), so only the BEng Vite server owns the port.
2. Run the BEng Vite server with `HTTPS=true` so `https://localhost:3000` answers, since the extension hardcodes https.
3. Turn on "Override Frontend" in the extension popup and confirm `main.js` comes from `localhost:3000` (raw translation keys alone are not proof).
4. Re-run the flow and confirm the settings body contains `"is_cfar":true`.
