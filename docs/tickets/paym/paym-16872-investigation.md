# PAYM-16872: WCAG Compliance Investigation — Payment SDK Code Mapping

Investigation of the AudioEye findings (#103–#110) against the current code in
`repos/payment-sdk-workspaces` and `repos/bookingengine-front`. All paths below are
relative to `repos/` unless absolute.

**Key discovery:** finding group 2 (the "Learn More" link, #106–#109) is NOT in
`payment-sdk-workspaces`. The `SecurePaymentMessage` component lives in
**`bookingengine-front`** and is injected into the SDK's card form via the SDK's `slots`
prop. The parent ticket says "all code changes are in payment-sdk-workspaces" — that is
incorrect for #106–#109 and the tickets/plan should be updated accordingly.

## Component architecture (context for all findings)

- `payment-sdk-workspaces/packages/payment-sdk` — `PaymentElement` (top-level component),
  payment method accordion, per-method form components (`CreditCardForm`,
  `TokenexCardForm` via `GenericCardForm`).
- `payment-sdk-workspaces/packages/payment-tokenization` — `PaymentCardForm`, the
  PCI-scoped card form with the actual input controls (Tokenex/Stripe iframes plus plain
  Chakra inputs). Used by `TokenexCardForm`.
- `bookingengine-front` — the audited host page (`/reservation/.../payment`). Renders
  `<PaymentElement>` from `@cloudbeds/payment-sdk`
  (`src/view-layer/components/Payment/PaymentComponent.tsx` and
  `InternalPaymentComponent.tsx`) and injects `<SecurePaymentMessage />` (the "Secure
  Online Payment / Learn More" row) as a bottom slot of the card method.
- All UI is Chakra UI v2 (`@chakra-ui/react` ^2.10.4 in payment-sdk, ^2.8.2 in
  payment-tokenization).

---

## Finding #105 — Form controls not grouped in a `<form>` (WCAG 1.3.1)

### Current state

There is **no `<form>` element anywhere** in `payment-sdk` or `payment-tokenization`
(`grep '<form' / as="form"` returns nothing in either package). Both form components use
react-hook-form for state but render plain `<div>` containers.

**Top-level component:** `PaymentElement`
`payment-sdk-workspaces/packages/payment-sdk/src/components/payment-element/PaymentElement.tsx:470-626`

```tsx
return (
  <PayElConfigProvider>
    {scopedCss && <CSSReset scope={`.${psdkScopeClass}`} />}
    <div className={psdkScopeClass}>            // ← line 473: plain div, no <form>
      ...
      <AccordionComponent onChange={onPaymentMethodChange} ...>
        {/* accordion rows + per-method forms */}
      </AccordionComponent>
    </div>
  </PayElConfigProvider>
);
```

**Card form (PCI layer):** `PaymentCardForm`
`payment-sdk-workspaces/packages/payment-tokenization/src/components/PaymentCardForm.tsx:414-553`

```tsx
<Box className={paytokScopeClass}>              // ← line 425: Chakra Box → div
  <GatewayContainer provider={gatewayProvider} options={gatewayOptions}>
    <FormProvider {...formMethods}>
      {hasContactFields && (
        <Box className="ContactFieldsSection FieldsSection" mb={4}>...</Box>   // line 433
      )}
      {hasCardFields && (
        <Box className="CardFieldsSection FieldsSection" mb={4}>...</Box>      // line 466
      )}
      {hasBillingFields && (
        <Box className="BillingFieldsSection FieldsSection" mb={4}>...</Box>   // line 499
      )}
    </FormProvider>
  </GatewayContainer>
</Box>
```

Submission is fully imperative — `submit()`/`validate()` are exposed via
`useImperativeHandle` (`PaymentCardForm.tsx:401-405`) and via `onRender` from
`PaymentElement.tsx:409-415`, so a `<form>` was never structurally needed and was never
added.

The Stripe-path form has the same problem:
`payment-sdk/src/components/payment-methods/CreditCard/CreditCardForm.tsx` renders
section `Box`es with `Heading`s (`t('contactInformation')` line 507, `t('paymentDetails')`
line 550, `t('billingAddressDetails')` line 707) — visual headings only, no
`<fieldset>`/`<legend>`.

### Recommended fix

1. In `PaymentCardForm.tsx:425`, change the container to `<Box as="form" ...>` with
   `onSubmit={e => e.preventDefault()}` (submission stays imperative; the element is for
   semantics). Same for `CreditCardForm.tsx`'s outermost container, and consider
   `as="form"` on the `payment_element` Stripe wrapper
   (`payment-sdk/src/components/ui-elements/StripePaymentElement/`).
2. Convert each `FieldsSection` `Box` to `<Box as="fieldset">` and each
   `FieldsSectionHeading` `Heading` to (or wrap in) a `<legend>` (`Box as="legend"`),
   so screen readers announce section context on the first control:
   - `PaymentCardForm.tsx:433/436` (contact), `466/469` (card), `499/502` (billing)
   - `CreditCardForm.tsx:507`, `550`, `707`
3. Check `CSSReset.tsx` (payment-sdk) and `CSSResetPT.tsx` (payment-tokenization) for
   default fieldset/legend styling bleed after the change (borders/margins/padding —
   the reset zeroes borders globally, so likely minimal, but verify visually).
4. Nested-form hazard: the SDK can be embedded in host pages. Verify the booking engine
   payment page does not already wrap `<PaymentElement>` in its own `<form>` (nested
   forms are invalid HTML). Grep in `bookingengine-front` before choosing the element.

---

## Finding #104 — Missing mandatory-field visual indicators / `aria-required` (WCAG 3.3.2)

### Current state

The plumbing for required fields mostly exists — every input control wraps in Chakra
`FormControl` with `isRequired`, which (Chakra v2 default) renders an asterisk
`RequiredIndicator` in the `FormLabel` and sets `required`/`aria-required` on the input.
The problem is that `isRequired` is **config-driven and not consistently true**, and the
Tokenex/Stripe iframe fields host the actual input inside a third-party iframe that never
receives `aria-required`.

Where `isRequired` is wired:

| File | Line | Behavior |
|---|---|---|
| `payment-tokenization/src/components/RenderComponent.tsx` | 38, 43 | `const { required: isRequired = false } = config` — **defaults to false**; only true if host/form config sets it |
| `payment-tokenization/src/components/ui/controls/InputControl.tsx` | 61, 115 | `FormControl isRequired={isRequired}`; rhf rule `required: t('requiredField')` |
| `payment-tokenization/src/components/ui/controls/SelectControl.tsx` | 48, 95 | same pattern |
| `payment-tokenization/src/components/ui/controls/StripeElementControl.tsx` | 141, 176 | `FormControl isRequired`, but real input is in Stripe iframe |
| `payment-tokenization/src/components/ui/controls/TokenexIFrameControl.tsx` | 476 | `isRequired={fieldName !== 'cvv' ? true : useCVV}` — hardcoded true; real input is in Tokenex iframe (no `aria-required` reachable) |
| `payment-sdk/.../CreditCard/tokenexFormConfig.ts` | 5-27 | default config sets `required: true` for card + contact fields, `billingFields: {}` — **billing fields get no required config at all** |
| `payment-sdk/.../CreditCard/CreditCardForm.tsx` | 526, 538, 735-834 | contact/billing `isRequired={...Config?.field?.required}` — comes from property settings API; undefined → no indicator, no `aria-required` |

So on the audited page: card fields likely show asterisks (hardcoded/config true), but
contact and billing fields depend on `billingAddressFields` settings that frequently
leave `required` undefined even when the field is validated as mandatory at submit time.
There is also no "* indicates a required field" legend anywhere, and no theme styling
for `requiredIndicator` (checked both packages' `FormLabel.ts` — absent).

### Recommended fix

1. Make `isRequired` flow from the same source as validation: any field with a
   `required` validation rule must also render with `FormControl isRequired`. Audit the
   settings-to-config mapping (`usePaymentElementSettingsV2` → `billingConfig` /
   `contactInformationConfig`) so required-per-validation and required-per-display can't
   diverge.
2. Add `required: true` for billing fields in `tokenexFormConfig.ts` where they are
   validated as mandatory (or derive from `billingAddressFields` settings).
3. For iframe controls (`TokenexIFrameControl`, `StripeElementControl`,
   `StripeCreditCardInputControl`), the label + asterisk is the visible indicator; add
   visually-hidden "(required)" text in the `FormLabel` since `aria-required` cannot be
   set on the cross-origin iframe input. (Tokenex config may support an `aria-required`
   attribute on the iframe input — check `iframeConfig` options before rolling our own.)
4. Add a form-level legend line ("* indicates a required field") near the top of
   `PaymentCardForm` / `CreditCardForm`, translated (`requiredFieldsNote` key via the
   translation sync workflow).
5. Style `requiredIndicator` in both `FormLabel.ts` theme files (e.g. `error.500`) so
   the asterisk meets contrast on all themes.

---

## Finding #103 — Generic error messages (WCAG 3.3.3)

### Current state

Validation messages are shared generic strings, not field-specific suggestions.

**Message catalog** — `payment-tokenization/src/translations/en.json:24-27`:

```json
"invalidEmail": "Invalid email",
"requiredField": "Required field",
"invalidField": "Invalid input",
"invalidDate": "Invalid date",
```

(Note: `es.json:26-27` has untranslated English values for `invalidField` /
`invalidDate` — a pre-existing localization bug worth fixing in passing.)

Same generic keys in `payment-sdk/src/translations/langs/en.ts:30-31`
(`invalidEmail`, `requiredField`).

**Where the generic messages are produced:**

| File | Line | Current markup / code |
|---|---|---|
| `payment-tokenization/.../controls/InputControl.tsx` | 61 | `...(isRequired && { required: t('requiredField') })` — every required text field errors with "Required field" |
| `payment-tokenization/.../controls/SelectControl.tsx` | 48 | same |
| `payment-tokenization/.../controls/StripeElementControl.tsx` | 141 | `required: (val) => !isRequired || !!val || t('requiredField')` |
| `payment-tokenization/.../controls/TokenexIFrameControl.tsx` | 287-298 | `message: isRequiredError ? t('requiredField') : t('invalidField')` — card number/CVV errors are "Required field" / "Invalid input" |
| `payment-sdk/src/components/ui-elements/CardInputControl.tsx` | 74 | `...(isRequired && { required: 'This is required' })` — **hardcoded English, not even translated** |
| `payment-sdk/src/components/ui-elements/StripeCreditCardInputControl.tsx` | 75, 102, 131 | `t('requiredField')` fallback for all Stripe element errors |

Error rendering itself is per-field and correctly associated (Chakra
`FormErrorMessage` inside `FormControl` sets `aria-describedby` +
`aria-invalid`) — e.g. `InputControl.tsx:130-134`. The problem is purely message
content.

### Recommended fix

1. Add field-specific message keys, e.g. `cardNumberRequired` / `cardNumberInvalid`
   ("Enter a valid card number"), `cardExpireInvalid` ("Enter expiry as MM/YY"),
   `cvvInvalid`, `cardholderNameRequired`, `billingZipRequired`, etc. Route new keys
   through the translation sync workflow (payment-tokenization and payment-sdk each
   bundle their own translations — both need the keys; also fix the untranslated
   `es.json` values).
2. In `TokenexIFrameControl.tsx:298`, pick the message by `fieldName`
   (`cardNumber` / `cvv`) instead of the shared `invalidField`.
3. In `InputControl` / `SelectControl` / `StripeElementControl`, derive the required
   message from the field name (a `fieldName → messageKey` map with `requiredField` as
   fallback keeps this non-breaking for host-supplied custom fields).
4. Replace the hardcoded `'This is required'` in `CardInputControl.tsx:74` with a
   translated, field-specific message.

---

## Findings #106–#109 — "Secure Online Payment" / "Learn More" link (WCAG 2.1.1, 2.4.4, 4.1.2)

### Current state — NOT in payment-sdk-workspaces

The component is in **bookingengine-front**:
`bookingengine-front/src/view-layer/components/Payment/SecurePaymentMessage.tsx:10-23`

```tsx
export const SecurePaymentMessage = () => {
  const modalPaymentSecutity = useModal(ModalPaymentSecurity, {});
  return (
    <Flex alignItems="center" gap={1}>
      <BEIcon name="shield-check" size="lg" />
      <Text>{t('secure-online-payment')}</Text>
      <Link onClick={() => modalPaymentSecutity.open()}>     // ← line 16
        <Text color="neutral.900" fontWeight={500} textDecoration="underline">
          {t('learn-more')}                                   // ← line 18
        </Text>
      </Link>
    </Flex>
  );
};
```

It is injected into the SDK's card form via the SDK slot mechanism:
`bookingengine-front/src/view-layer/components/Payment/PaymentComponent.tsx:321-326`

```tsx
slots={{
  card: {
    position: 'bottom',
    slot: <SecurePaymentMessage />,
  },
}}
```

(slot rendering: `payment-sdk/src/components/ui-elements/Slot.tsx`, used in
`PaymentElement.tsx:534,552`). Also rendered directly at
`bookingengine-front/src/view-layer/components/CreditCards/CreditCardForm/index.tsx:418`.

Mapping to the findings:

- **#106 (keyboard):** Chakra `Link` with `onClick` and **no `href`** renders
  `<a>` without `href` → not in the tab order, Enter/Space do nothing. Mouse-only.
- **#107/#109 (link purpose):** visible text is just `t('learn-more')` ("Learn More"),
  no accessible name describing the destination. If the same generic "Learn More" text
  appears elsewhere on the page pointing at different content (#109), each instance
  needs distinct accessible names.
- **#108 (name/role/value, focus):** it acts as a button (opens
  `ModalPaymentSecurity`) but has role `link` (an `<a>` with no href isn't even a
  link semantically). Focus management on modal open/close is delegated to
  `useModal`/`BEOffScreen` — needs verification that focus moves into the modal and
  returns to the trigger on close.

### Recommended fix

In `SecurePaymentMessage.tsx` (bookingengine-front):

1. Replace `Link onClick` with a real button — Chakra `Button variant="link"` (or
   `Link as="button" type="button"`) so it's focusable, keyboard-operable, and exposes
   role `button` (fixes #106 and the role half of #108).
2. Change the text to a descriptive string, e.g. "Learn more about secure payment
   processing" (new i18n key, or keep "Learn More" visually and add an `aria-label`
   with the full purpose — full visible text is preferable). Fixes #107/#109.
3. Verify `useModal` (BEOffScreen) traps focus in `ModalPaymentSecurity` and restores
   focus to the trigger on close; if not, wire `finalFocusRef` to the button (#108).
4. Update PAYM-16876…16879 to point at `bookingengine-front`, not
   `payment-sdk-workspaces`.

---

## Finding #110 — Payment method radio receives keyboard focus twice (WCAG 2.4.3)

### Current state

`payment-sdk-workspaces/packages/payment-sdk/src/components/ui-elements/AccordionHeader.tsx:11-37`
— the payment-method selector row is a Chakra `AccordionButton` (a real `<button>`,
focusable) that **contains** a Chakra `Radio` (which renders a native
`<input type="radio">`, also focusable):

```tsx
export const AccordionHeader = ({ name, title, isExpanded, children }: HeaderProps) => (
  <AccordionButton className={cx('TabButton')}>      // ← <button>, tab stop #1
    <>
      <Box as="div" flex="1" textAlign="left">
        <Radio                                        // ← <input type="radio">, tab stop #2
          value={name}
          isChecked={isExpanded}
          minW="200px"
          ml="2px"
          as="div"
        >
          <HStack as="div" gap={0}>
            <Box w="36px" mr="12px">{children}</Box>
            <Heading variant="h2">{title}</Heading>
          </HStack>
        </Radio>
      </Box>
    </>
  </AccordionButton>
);
```

Used from `PaymentElement.tsx:579-585` for every payment method row. Each row therefore
produces two consecutive tab stops (button, then the radio's hidden native input) —
exactly the double-focus AudioEye reported. The `Radio` is purely decorative state
display (`isChecked={isExpanded}`); selection is actually driven by the Accordion's
`onChange` (`PaymentElement.tsx:490`). There are also nested-interactive and
button-contains-input HTML validity problems here beyond the focus-order issue.

Note: `bookingengine-front/src/view-layer/components/Payment/InternalPaymentComponent.tsx`
builds its own parallel accordion (PayPal/bank rows, `AccordionButton` at ~line 201)
— check whether those rows have the same pattern once the SDK fix lands.

### Recommended fix

In `AccordionHeader.tsx`:

1. Remove the `Radio`'s native input from the tab order. Simplest robust option:
   replace `Radio` with a purely visual radio indicator (styled `Box` with
   `aria-hidden="true"` reproducing the Radio theme styles), since the row's real
   interactive element is the `AccordionButton`. The button already carries
   `aria-expanded`; add `aria-pressed`/selected state text if needed.
2. Alternative (less invasive): keep `Radio` but render its input unfocusable —
   `<Radio tabIndex={-1} isFocusable={false} isReadOnly aria-hidden="true" ...>` and
   verify the rendered `<input>` actually gets `tabindex="-1"` in Chakra v2
   (`isFocusable={false}` alone doesn't remove an enabled radio from tab order —
   confirm in the built output, per repo verification rules).
3. Either way, confirm with a keyboard pass: one Tab stop per payment method row,
   Enter/Space toggles, and screen reader announces "<method>, radio/button,
   selected/expanded" once.

---

## Summary table

| Finding | Repo | Primary file(s) | Line(s) |
|---|---|---|---|
| #105 no `<form>` | payment-sdk-workspaces | `payment-sdk/.../PaymentElement.tsx`; `payment-tokenization/.../PaymentCardForm.tsx`; `payment-sdk/.../CreditCardForm.tsx` | 473; 425-551; 507/550/707 |
| #104 required indicators | payment-sdk-workspaces | `payment-tokenization/.../RenderComponent.tsx`, `ui/controls/*.tsx`; `payment-sdk/.../tokenexFormConfig.ts`, `CreditCardForm.tsx` | 38-43; 61/48/141/476; 5-27; 526-834 |
| #103 generic errors | payment-sdk-workspaces | `payment-tokenization/src/translations/en.json`, `ui/controls/*.tsx`; `payment-sdk/.../CardInputControl.tsx`, `StripeCreditCardInputControl.tsx` | 24-27; 61/48/141/298; 74; 75/102/131 |
| #106-#109 Learn More | **bookingengine-front** | `src/view-layer/components/Payment/SecurePaymentMessage.tsx` (slot-injected via `PaymentComponent.tsx:321-326`) | 16-20 |
| #110 double focus | payment-sdk-workspaces | `payment-sdk/src/components/ui-elements/AccordionHeader.tsx` (used by `PaymentElement.tsx:579`) | 17-33 |

## Open questions for implementation

1. **#106-#109 repo scope** — tickets currently claim payment-sdk-workspaces; the code
   is in bookingengine-front. Confirm ownership before assigning.
2. **Nested `<form>` risk (#105)** — check whether any host (booking engine, PBL,
   MFD embeds) wraps `PaymentElement` in its own `<form>` before adding one to the SDK.
3. **Which processor path is live on hotels.cloudbeds.com** — Tokenex/dLocal/PayU
   properties use `TokenexCardForm` → `PaymentCardForm` (payment-tokenization); Stripe
   properties use `CreditCardForm` (payment-sdk). Both paths need #103/#104/#105
   fixes; prioritize by what the audited property uses.
4. **Translations** — new error-message and required-legend keys must go through the
   packages' own translation files (`payment-tokenization/src/translations/*.json`,
   `payment-sdk/src/translations/langs/*.ts`), which are bundled — this SDK does not use
   the mfd-translations/Crowdin pipeline.
