# PAYM-16872 — Moradainn.com WCAG Audit, Payment Page (Items #59–#64)

Implementation plan for the five child tickets filed from the Moradainn.com accessibility
audit. All findings are on the Booking Engine standalone payment page
(`https://us2.cloudbeds.com/en/reservation/{code}/payment-processor`) for a
**Stripe-gateway** property.

| Ticket | Item | Finding | Owning repo |
|--------|------|---------|-------------|
| PAYM-17094 | #59 | Input border contrast 2.1:1, needs ≥3:1 (1.4.11 AA) | `bookingengine-front` (+ SDK default) |
| PAYM-17095 | #60 | Missing `autocomplete` on personal-data fields (1.3.5 AA) | `payment-sdk-workspaces` |
| PAYM-17096 | #61 | Blank Country placeholder option (3.3.2 A) | `payment-sdk-workspaces` |
| PAYM-17097 | #63 | No focus move to first invalid field on failed submit (3.3.1/3.3.3/2.4.3) | `payment-sdk-workspaces` |
| PAYM-17098 | #64 | `aria-hidden` Stripe-internal input keyboard-focusable (2.4.3/2.1.1) | **Upstream (Stripe)** — doc deliverable only |

Both repos base off `main` (per `.claude/base-branches.txt`).

---

## Architecture: who owns the audited form

The audited page is bookingengine-front's `ExternalPaymentPage`
(`src/view-layer/pages/ExternalPayment/ExternalPaymentPage.tsx:46`, route registered in
`src/view-layer/pages/Root.tsx:234-239`), which renders `PaymentProcessor` →
`PaymentComponent` → the **`PaymentElement` component from `@cloudbeds/payment-sdk` v5.9.2**
(`PaymentComponent.tsx:333-361`, active when the `use-payment-sdk` flag is on).

For a Stripe-gateway property, the SDK's `GenericCardForm` routes to the SDK's own
**`CreditCardForm.tsx`** (react-hook-form + Chakra) — NOT the CTC (`@cloudbeds/payment-tokenization`)
path. Confirmed against PAYM-17073, which tracks migrating Stripe to CTC; today only
TokenEx-family gateways use CTC. The audit's markup (`chakra-input Input d-uioe53`,
`name="firstName"`, `name="billingZip"`) matches the SDK form exactly.

**Every field named in the audit (First Name, Last Name, Cardholder Name, Street Address,
Apt/Suite, City, State, Postal Code, Country) is rendered by the SDK**, in
`packages/payment-sdk/src/components/payment-methods/CreditCard/CreditCardForm.tsx:535-843`.
bookingengine-front owns only two inputs into the SDK:

- **Labels** — `src/view-layer/components/Payment/payment-element/payment-labels.ts`
  (`getPaymentLabels(lang)`, built from i18next keys, passed as `labels=` at
  `PaymentComponent.tsx:342`; merged over the SDK's own English base).
- **Theme** — `src/view-layer/components/Payment/payment-element/theme/` (passed as `theme=`
  at `PaymentProcessor.tsx:304`; SDK merges it via `generateMainTheme`,
  `packages/payment-sdk/src/utils/theme.ts:187-210`).

So attribute/behavior fixes (17095/17096/17097) land in the SDK; the color fix (17094) lands
primarily in bookingengine-front's theme; 17098 is Stripe-internal.

### Interaction with PAYM-17073 (Stripe → CTC migration)

CTC's `PaymentCardForm` (`packages/payment-tokenization/src/components/PaymentCardForm.tsx`)
has **the same three gaps**: no `autocomplete` anywhere, the same hardcoded whitespace
`<option value=""> </option>` (its `SelectControl.tsx:103` / `CountryControl.tsx`), and no
focus-on-error. To avoid these fixes being silently lost if/when PAYM-17073 lands, apply the
same three fixes to `payment-tokenization` in the same PR (the changes are small and the
packages live in the same monorepo). Note: CTC also mounts Stripe Card Elements for Stripe
gateways (`useStripe.ts`, `StripeElementControl.tsx`), so the CTC migration does **not**
eliminate the PAYM-17098 hidden-input issue — see that ticket's verdict section.

### Existing WIP to coordinate with

`payment-sdk-workspaces` currently has branch **`feat/PAYM-16872-wcag-payment-form`**
checked out locally, with sibling WCAG work already on it: ARIA `role="form"` landmark +
translated validation messages (PAYM-16872), field-specific required-error messages
(PAYM-16873), and the required-fields note (PAYM-16874) — all touching
`CreditCardForm.tsx` and the SDK lang files. Before starting PR 1, check that branch's PR
state (`gh pr list --repo cloudbeds/payment-sdk-workspaces`) and either stack on top of it
or wait for its merge; implementing these tickets from `main` without it will conflict.

---

## PAYM-17094 — Input border contrast (1.4.11 AA)

### Where the color comes from

- The SDK's `<input>` itself has no border (`default-theme/components/Input.ts:5`,
  `border: '0px solid'`); the visible border is drawn on the Chakra `FormControl` container
  by the SDK's `Form` component theme
  (`packages/payment-sdk/src/components/payment-element/default-theme/components/Form.ts:6-18`):
  `borderColor: neutral.300` = `#DDE0E4` (`default-theme/foundations/colors.ts:53`) — only
  **1.3:1**, worse than the audited value.
- bookingengine-front overrides this via its payment theme:
  `src/view-layer/components/Payment/payment-element/theme/components/Input.ts:22` →
  `borderColor: 'neutral.500'`, where `neutral.500 = #99A1AF`
  (`payment-element/theme/foundations/colors.ts`); plus a raw SCSS rule at
  `payment-element/theme/payment-theme.scss:3`
  (`border-color: var(--chakra-colors-neutral-500)`).
- `#ACB3BE` (the audited value) appears in **neither repo**. It is exactly
  `neutral.500 #99A1AF` composited at ~80% opacity over white — i.e. an opacity effect
  (or sampling artifact) on the neutral.500 border. Either way both fail:

| Color | Contrast vs #FFFFFF | Verdict |
|-------|---------------------|---------|
| `#ACB3BE` (audited render) | 2.11:1 | fail |
| `neutral.300` `#DDE0E4` (SDK default) | 1.31:1 | fail |
| `neutral.400` `#BBC1CA` | 1.81:1 | fail |
| `neutral.500` `#99A1AF` (BE token) | 2.60:1 | fail |
| **`neutral.600` `#778295`** | **3.88:1** | **pass** |

### Nebula check

Neither repo references Nebula by name (both are bespoke Chakra themes with primary teal
`#32C0A0`), but the BE/SDK `neutral` scale is byte-identical to Nebula's **Fog** grey
scale (300 `#DDE0E4`, 400 `#BBC1CA`, 500 `#99A1AF`, 600 `#778295`) — the palette is
Nebula-derived. Moving the border token from `neutral.500` → `neutral.600` therefore
lands exactly on **Nebula Fog 600 `#778295`** (Nebula's default grey), keeping the fix
consistent with the design system.

**Design-system gap to escalate:** Nebula's own input component spec
(`cb-design` plugin, `nebula/components/semantic-input.md`) prescribes a resting border of
`--border` = Fog/200 `#E4E6EA` (~1.3:1) — the design system's *default* input border
itself fails WCAG 1.4.11. This audit is forcing guest-facing surfaces to deviate darker
(Fog/600). File a follow-up with the Nebula/design team so the token spec gets a
compliant default instead of accumulating per-surface overrides.

### Fix (token-level, per the audit's own recommendation)

1. **bookingengine-front** (primary):
   - `payment-element/theme/components/Input.ts:22` — `neutral.500` → `neutral.600`.
   - `payment-element/theme/payment-theme.scss:3` — `--chakra-colors-neutral-500` →
     `--chakra-colors-neutral-600`.
   - The audit notes the issue "is reproducible throughout the site": the app-level theme
     (`src/view-layer/theme/components/Input.ts:9`) uses the same `neutral.500` border.
     Recommend changing it in the same PR (site-wide token fix), with design sign-off since
     it touches every BE input, not just payment.
2. **payment-sdk-workspaces** (secondary, same PR as the other SDK fixes):
   - `default-theme/components/Form.ts` — SDK default container border `neutral.300`
     (`#DDE0E4`, 1.3:1) → `neutral.600` (`#778295`), so non-BE consumers (Pay By Link, MFD
     hosts) that don't override the theme also become compliant.
   - Verify which element actually paints the visible border in the composed theme
     (SDK `Form` container vs BE `Input` override) during implementation — both should end
     up on a ≥3:1 token.
3. Do not touch the invalid-state border (`error.500 #F3565D`) — out of scope; check its
   contrast (≈3.6:1 vs white) passes anyway.

### Test strategy

- Unit: theme snapshot/assertion that input `borderColor` resolves to `#778295`.
- Manual: render the staging payment page for a Stripe property, sample the computed
  `border-color` in devtools, confirm ≥3:1 with a contrast checker (this also resolves the
  `#ACB3BE`-vs-`#99A1AF` opacity question against the real render).
- Regression: visual pass over BE guest-details and search forms if the app-level token is
  changed.

---

## PAYM-17095 — Missing `autocomplete` attributes (1.3.5 AA)

### Current state

Zero `autoComplete` props anywhere in `packages/payment-sdk/src` (the only grep hit is an
unrelated CSS selector in `CSSReset.tsx:339`). `InputControl`
(`packages/payment-sdk/src/components/ui-elements/InputControl.tsx`) spreads `{...props}`
onto the Chakra `Input` (line 80), so per-field pass-through needs no plumbing changes;
`SelectControl` needs the same spread verified/added.

bookingengine-front cannot fix this from its side — it does not own the inputs. (Its own
guest-details form already does this correctly: `GuestForm/index.tsx:381,395,411,426`.)

### Fix

Add `autoComplete` at each call site in `CreditCardForm.tsx`:

| Field | File:line | Token |
|-------|-----------|-------|
| First Name (`firstName`) | `CreditCardForm.tsx:535-544` | `given-name` |
| Last Name (`lastName`) | `CreditCardForm.tsx:549-558` | `family-name` |
| Cardholder (`cardholder`) | `CreditCardForm.tsx:582-589` | `cc-name` |
| Street (`billingAddress1`) | `CreditCardForm.tsx:751-764` | `address-line1` |
| Apt/Suite (`billingAddress2`) | `CreditCardForm.tsx:769-782` | `address-line2` |
| Country (`billingCountry`) | `CreditCardForm.tsx:787-798` | `country` |
| State (`billingState`) | `CreditCardForm.tsx:803-813` | `address-level1` |
| City (`billingCity`) | `CreditCardForm.tsx:818-828` | `address-level2` |
| Postal Code (`billingZip`) | `CreditCardForm.tsx:833-843` | `postal-code` |
| Billing Email (`billingEmail`) | `CreditCardForm.tsx:848-866` | `email` (not in audit but same class of fix) |

Note on `billingCountry`: the `<select>` exposes ISO alpha-2 codes as option values, so
`autocomplete="country"` (region code) is the correct token, matching the audit's
recommendation.

Mirror in `payment-tokenization`'s `PaymentCardForm` field map
(`packages/payment-tokenization/src/components/maps/BillingFieldMap.ts` + its
`InputControl`/`SelectControl` under `src/components/ui/controls/`).

No translations needed (attributes only).

### Test strategy

- RTL unit tests: render `CreditCardForm` (Stripe config), assert each named input has the
  expected `autocomplete` value.
- Manual: Chrome autofill smoke test on the staging payment page (address + name autofill
  populates the right fields).

---

## PAYM-17096 — Country dropdown blank placeholder option (3.3.2 A)

### Current state

`packages/payment-sdk/src/components/ui-elements/SelectControl.tsx:66-79` hardcodes
`<option value=""> </option>` (single space) as the first option — no placeholder-text
support at all. Options come from `countryList`
(`packages/payment-sdk/src/utils/countries.ts`, built from the `country-list` package).
CTC's `SelectControl` (`packages/payment-tokenization/src/components/ui/controls/SelectControl.tsx:103`)
has the identical hardcoded blank option.

### Fix

1. Add a `placeholder?: string` prop to `SelectControl`; render
   `<option value="">{placeholder ?? ' '}</option>` (empty `value` preserved so the
   existing `billingCountryRequired` validation still treats it as unselected).
2. Pass `placeholder={t('selectCountry')}` at the `billingCountry` call site
   (`CreditCardForm.tsx:787-798`).
3. The audit suggests preventing re-selection once a country is chosen; keep the option
   selectable (plain placeholder text) — required-field validation already blocks
   submission, and a non-reselectable option is not required by 3.3.2. If product wants it,
   `disabled` on the option is a one-line follow-up.
4. Mirror in CTC: `CountryControl.tsx` / `SelectControl.tsx` in `payment-tokenization`
   (its `useCountries()` default `[{name:'', value:''}]` should render the placeholder
   label too).

### Translations

- **SDK** (own lightweight i18n, not Crowdin): add `selectCountry: 'Select a country'` to
  `packages/payment-sdk/src/translations/langs/en.ts` and the Spanish equivalent to
  `es.ts` (`useTranslations` falls back to English for other locales). Same key in
  `payment-tokenization`'s translations if it has its own base.
- **bookingengine-front** (i18next + Crowdin): the SDK label can be overridden per-locale
  via the existing `labels=` channel. Add `selectCountry: t('select-a-country')` to
  `getPaymentLabels()` in `payment-element/payment-labels.ts`, and add the English source
  string to `public/locales/en-US.json` **only** (other locale files are Crowdin-synced —
  never hand-edit; `i18n.ts:34-38` throws on missing keys, so the en-US entry is mandatory
  before referencing the key). bookingengine-front is not an mfd-* repo — the
  `/cb-mfe:add-mfe-translations` workflow does NOT apply here.

### Test strategy

- RTL: assert first option of the country select has accessible text "Select a country"
  and `value=""`; assert selecting nothing still fails validation with
  `billingCountryRequired`.
- Manual: NVDA/VoiceOver announce check on the staging payment page (announces
  "Select a country" instead of "blank").

---

## PAYM-17097 — Focus not moved to first invalid field (3.3.1/3.3.3/2.4.3)

### Current state

- `CreditCardForm.tsx` uses react-hook-form (`useForm` at line 218, `mode: 'onChange'` at
  219). Submission is imperative: bookingengine-front calls the SDK's `validate()` handle
  first, then `submit()` (`ExternalPaymentPage.tsx:216-222` → `PaymentComponent.tsx:195-217`).
- **Root cause (verified):** the SDK's `validate()` is `return trigger();`
  (`CreditCardForm.tsx:488-490`), and RHF's `trigger()` defaults `shouldFocus` to
  **false**. When validation fails, BE aborts before `submit()` — so
  `handleSubmit(submitPayment, submitErrorHandler)` (`CreditCardForm.tsx:485`) and its
  `shouldFocusError` default never get a chance to run on the audited flow. There are no
  `setFocus`/`shouldFocus`/`.focus(` references anywhere in the SDK.
- Note: `InputControl` **does** register the RHF ref correctly (`InputControl.tsx:59-66`
  — `register()`'s `ref` is invoked inside `mergedRef`), so RHF *can* focus every regular
  field once `shouldFocus: true` is passed. The only fields RHF cannot focus are the
  Stripe iframe fields, which are registered as virtual values with no DOM ref
  (`StripeCreditCardInputControl.tsx:82`).
- The per-field ARIA wiring is **already correct**: Chakra `FormControl isInvalid` injects
  `aria-invalid` and links the `FormErrorMessage` via `aria-describedby`
  (`InputControl.tsx:70-75, 91-95`; matches the audit's own `billingZip` sample). The gap
  is focus movement only — no new ARIA work needed for text fields.
- Stripe iframe fields validate separately via `setError`/`clearErrors`
  (`StripeCreditCardInputControl.tsx:84-141`).

### Fix (in the SDK)

1. **Primary fix — the `validate()` path** (this is the path the audited page exercises):
   change `CreditCardForm.tsx:488-490` to pass focus intent and add a Stripe-aware
   fallback:

   ```tsx
   async validate() {
     const valid = await trigger(undefined, { shouldFocus: true });
     if (!valid) focusFirstInvalidField();
     return valid;
   },
   ```

   `shouldFocus: true` natively covers every `InputControl`/`SelectControl` field (RHF
   holds their DOM refs). `focusFirstInvalidField()` covers the case where the *first*
   invalid field (in DOM order) is a Stripe iframe field RHF cannot focus.
2. `focusFirstInvalidField()`: determine the first invalid field in DOM order. Either a
   field-order list checked against `formState.errors`, or mirror bookingengine-front's
   proven `BEForm` pattern (`src/view-layer/molecules/BEForm/helpers.ts:6-7`): query the
   form element for `[aria-invalid="true"]` and `.focus()` the first match after a
   microtask/`setTimeout(0)` so error state has rendered. Caveat for the query approach:
   Stripe fields render no Chakra `Input`, so `[aria-invalid="true"]` will not match them
   — the Stripe branch below is required either way.
3. Stripe-field case: if the first error is a card field, the focusable element is inside
   Stripe's iframe — call the corresponding Stripe element's `.focus()` method
   (`elements.getElement(CardNumberElement)?.focus()`, or capture instances from each
   element's `onReady` in `StripeCreditCardInputControl.tsx`), keyed off which Stripe
   field has an error in `formState.errors`.
4. Also call `focusFirstInvalidField()` from `submitErrorHandler`
   (`CreditCardForm.tsx:456-471`) so a direct `submit()` without prior `validate()` (other
   SDK hosts) behaves identically — `handleSubmit`'s default `shouldFocusError` covers
   regular fields there, but not the Stripe ones.
4. Mirror in CTC's `PaymentCardForm` (`submitErrorHandler` equivalent; it has the same gap
   and no Stripe iframes, so the `[aria-invalid]` query alone suffices there).
5. Optional (matches BEForm, exceeds ticket): a visually-hidden `aria-live` summary
   announcing "N errors found" on failed submit. Keep as stretch, not required for the AC.

### Test strategy

- RTL: render form with Stripe config, submit with empty required fields, assert
  `document.activeElement` is the first invalid input (e.g. `firstName`); second test with
  only a later field invalid (e.g. `billingZip`) asserting focus lands there; Stripe-first
  case with a mocked element asserting the element's `focus()` was called.
- Manual (staging): keyboard-only run-through — Tab to Book/Pay, submit empty, confirm
  focus lands on First Name and NVDA announces label + error text (validating the
  `aria-describedby` chain end-to-end).

---

## PAYM-17098 — `aria-hidden` Stripe-internal input focusable (2.4.3/2.1.1)

### Verdict: **upstream-only (Stripe). No code hack in our repos.**

Evidence:

- The offending `<input class="__PrivateStripeElement..." aria-hidden="true" maxlength="1">`
  is created and managed by Stripe.js itself inside the element container it mounts — it is
  Stripe's private focus/autofill bridge, not our markup. The SDK mounts stock
  `CardNumberElement`/`CardExpiryElement`/`CardCvcElement` from `@stripe/react-stripe-js`
  (`StripeCreditCardInputControl.tsx:166-176`) with no options that influence this input;
  nothing in `loadStripe` (`StripeProviderFactory.ts:61`) or the `Elements` provider
  (`ProcessorProvider.tsx:132`) touches it. Grep for `PrivateStripe` in the SDK: no hits.
- Versions are current: `@stripe/react-stripe-js` **5.2.0** and `@stripe/stripe-js`
  **8.0.0** (`packages/payment-sdk/package.json:46-47`, lockfile-confirmed) — the bug is
  not stale-dependency-induced; it reproduces on the latest major.
- This is a long-known upstream defect:
  [stripe/react-stripe-js#236](https://github.com/stripe/react-stripe-js/issues/236)
  ("CardElement aria-hidden component contains focusable elements", opened Nov 2021,
  closed as stale with no fix or official workaround from Stripe).
- A DOM-mutation workaround (MutationObserver forcing `tabindex="-1"` on Stripe's private
  input) is rejected: it mutates Stripe-owned internals that can be re-rendered at any
  time, risks breaking Stripe's autofill/focus bridging, and could jeopardize PCI-scoped
  behavior. Not a supportable fix.

### Deliverable for the ticket (documentation, not code)

1. **File a Stripe support case** (via the Cloudbeds Stripe partner/account channel)
   referencing WCAG 2.4.3/2.1.1, the audit finding, and issue #236; request a fix or an
   official supported workaround. Record the case ID on PAYM-17098.
2. **Track library updates**: note current pins (react-stripe-js 5.2.0 / stripe-js 8.0.0)
   and re-test the finding on future upgrades.
3. **PAYM-17073 (CTC migration) is NOT a mitigation** — correction to an earlier draft of
   this plan: CTC also mounts Stripe Card Elements for Stripe-gateway properties
   (`packages/payment-tokenization/src/hooks/useStripe.ts` imports `loadStripe` from
   `@stripe/stripe-js` and `CardNumberElement` from `@stripe/react-stripe-js`; rendered by
   `src/components/ui/controls/StripeElementControl.tsx`). Migrating to CTC would produce
   the same Stripe-injected hidden input. Only TokenEx-family gateways (tokenization
   iframe, no stripe.js) avoid it. Also note: stripe.js v3 is loaded **remotely and
   evergreen** — the injected DOM is controlled by Stripe's servers, so our npm version
   pins cannot change it; re-test the live page periodically rather than on package bumps.
   The feature-flagged Stripe **Payment Element** path
   (`feature.payment-processing.enable-stripe-payment-element`) is a different Stripe
   integration worth re-testing — it may not exhibit the bug, but that is Stripe's call,
   not ours.
3a. **Context for the audit response**: the hidden input is Stripe's focus-delegation
   helper — tabbing to it forwards focus into the card iframe, so the practical
   keyboard experience is a transient hop, not a focus trap. Worth stating when
   responding to the auditor/property.
4. Add a comment on PAYM-17098 with this verdict and move it to a documentation/tracking
   resolution rather than a code fix.

---

## Implementation order (repo-grouped)

### PR 1 — `payment-sdk-workspaces` (branch `fix/PAYM-17095-payment-form-a11y` off `main`)

One PR covering the three SDK-owned tickets (they touch the same files; separate commits
per ticket for traceability):

1. PAYM-17095 — `autoComplete` on all nine fields in `CreditCardForm.tsx` (+ email);
   mirror in `payment-tokenization` `PaymentCardForm`/`BillingFieldMap`.
2. PAYM-17096 — `placeholder` support in both `SelectControl`s + `selectCountry` key in
   SDK `en.ts`/`es.ts` (+ CTC equivalent) + call-site wiring.
3. PAYM-17097 — focus-first-invalid in `submitErrorHandler` (both forms) + Stripe element
   focus case.
4. PAYM-17094 (SDK share) — SDK default `Form.ts` border `neutral.300` → `neutral.600`.
5. Tests: RTL suites per fix as above. Then release the SDK (version bump from 5.9.2) so
   consumers can pick it up.

### PR 2 — `bookingengine-front` (branch `fix/PAYM-17094-input-border-contrast` off `main`)

1. PAYM-17094 — payment theme `Input.ts:22` + `payment-theme.scss:3` `neutral.500` →
   `neutral.600`; app-level `theme/components/Input.ts:9` likewise (site-wide, with design
   sign-off — audit explicitly says the issue recurs site-wide).
2. PAYM-17096 (label share) — `select-a-country` key in `public/locales/en-US.json` +
   `selectCountry` entry in `payment-labels.ts`.
3. SDK bump — update the vendored `.yalc/@cloudbeds/payment-sdk` to the release from PR 1
   (repo consumes the SDK via yalc, `package.json:25`; `yalc.lock` currently pins 5.9.2).
   PR 2's translation/label half depends on PR 1 being released first.

### PAYM-17098 — no PR

Jira comment + Stripe support case + links to PAYM-17073 and the Payment Element flag path,
per the verdict above.

### Cross-ticket notes

- Fixes 17095–17097 also benefit **Pay By Link** and MFD hosts automatically (same SDK
  form), and the CTC mirrors keep them alive through the PAYM-17073 migration.
- Verification on staging requires a Stripe-gateway property with `use-payment-sdk`
  enabled; the audited flow is reachable via a test reservation's `payment-processor` URL.
- All five tickets are currently **In Refinement**; per team convention, automated
  verification alone does not close them — manual NVDA/VoiceOver + keyboard passes are part
  of each ticket's test plan, then move to In Review.

---

## Moradainn items 59–64 verification

**Date:** 2026-07-21 · **Environment:** `payment-element-webcomponent` demo + mock server
(`https://localhost:3001`, built from `payment-sdk-workspaces@feat/PAYM-16872-moradainn-a11y-fixes`,
Stripe test-mode platform config) driven headless via PinchTab. This exercises the SDK's real
`PaymentElement` → `CreditCardForm` — the exact component the audited page renders.
Billing-address fields were enabled for the run by temporarily setting the mock's
`billing_address_fields` to mandatory (reverted after; the shipped mock hides them).

| Ticket | Check | Result | Evidence | Date |
|--------|-------|--------|----------|------|
| PAYM-17094 | Computed field border ≥3:1 vs background | **PASS** — every `chakra-form-control` computes `rgb(119, 130, 149)` = `#778295` (neutral.600) on `#FFFFFF`; computed ratio **3.88:1** (fields sampled: firstName, lastName, cardholder, billingAddress1, billingCountry, billingZip) | `evidence/paym-16872/17094-17095-card-form-borders.png` | 2026-07-21 |
| PAYM-17095 | Correct `autocomplete` token on every audited field | **PASS** — DOM attributes: firstName=`given-name`, lastName=`family-name`, cardholder=`cc-name`, billingAddress1=`address-line1`, billingAddress2=`address-line2`, billingCountry=`country`, billingState=`address-level1`, billingCity=`address-level2`, billingZip=`postal-code`, billingEmail=`email` | `evidence/paym-16872/17094-17095-card-form-borders.png` | 2026-07-21 |
| PAYM-17096 | Country dropdown first option shows placeholder text, key resolves | **PASS** (SDK side) — first `<option>` has text "Select a country", `value=""`, `selectedIndex=0`; no raw `selectCountry` key anywhere on screen. bookingengine-front's i18next label override (`select-a-country` via `payment-labels.ts`) could **not** be witnessed in-browser (see blocked note below) — covered by BE unit tests instead | `evidence/paym-16872/17096-country-placeholder.png` | 2026-07-21 |
| PAYM-17097 | Empty submit → focus on first invalid field with `aria-invalid` + `aria-describedby` → rendered error | **PASS** — after `validate()` on the empty form, `document.activeElement` is the `firstName` input, `aria-invalid="true"`, `aria-describedby="field-:rc:-feedback"` resolving to the rendered, visible error node "Enter your first name". Stripe fallback also verified: with only card fields empty, focus lands inside the Stripe `elements-inner-card` iframe (`__privateStripeFrame…` becomes the active element) | `evidence/paym-16872/17097-focus-first-invalid.png` | 2026-07-21 |
| PAYM-17098 | Tab order skips `aria-hidden` element | **N/A — skipped by design** — step-1 verdict is upstream-only (Stripe-internal input; no code change in our repos), so per the test instructions this check does not apply | — | 2026-07-21 |

### Environment notes / blocked checks

- **bookingengine-front local render blocked.** The BE dev server (branch
  `fix/PAYM-16872-moradainn-a11y-fixes`, yalc-linked SDK 5.9.3) reaches the payment step, but the
  SDK settings call (`/payment/PaymentElement/v2/settings`) returns `statusCode: 401 Unauthorized`
  through the local proxy (stage rejects the unauthenticated local origin), so the payment form
  never leaves its skeleton state locally. Three approaches tried: (1) direct
  `local-guest.cloudbeds-stage.com:3000` origin → app-level GENERIC error; (2) `127.0.0.1:3000`
  origin with `/booking`+`/apiproxy`+`/payment` proxies and `__paym_sdk_*_url` localStorage
  overrides → settings 401; (3) SDK webcomponent demo + mock server → **worked**, used for all
  checks above. Consequence: the two BE-owned slices — the `payment-labels.ts` `selectCountry`
  i18next override and the `styles.module.scss` iframe-card-field border — were not witnessed in a
  browser; they are covered by the branch's unit tests and will be visible on stage after PR 2 +
  SDK release deploy.
- The BE dev server also surfaces a TS error overlay on the branch:
  `payment-labels.ts:37` `TS2322` — the labels object is not assignable to
  `Record<string, PaymentSDKLanguageLabels>` against the yalc-linked SDK 5.9.3 types. Webpack still
  compiles; worth resolving before PR 2 merges (likely a missing/extra key in the SDK's
  `LanguageLabels` type vs the BE label map).
- PAYM-17098 baseline observation (incidental): with card fields first-invalid, programmatic focus
  into the Stripe iframe works — consistent with the plan's note that Stripe's hidden input is a
  focus-delegation bridge, not a trap.

---

## Chain run status (2026-07-21)

All PR/Jira states below were re-verified live via `gh` and the Jira REST API at the time of
writing (not copied from earlier step reports).

> **Re-verified 2026-07-21 (final chain step, second pass):** all states below re-checked live and still
> accurate — SDK [#467](https://github.com/cloudbeds/payment-sdk-workspaces/pull/467) OPEN /
> review required / 10/10 checks pass; BE
> [#1608](https://github.com/cloudbeds/bookingengine-front/pull/1608) and
> [#1606](https://github.com/cloudbeds/bookingengine-front/pull/1606) OPEN / review required /
> both failing `E2E Tests` + `build-test / Build`; Jira PAYM-17094–17097 **In Review**,
> PAYM-17098 **In Refinement**. Branch state confirmed: `payment-sdk-workspaces` on
> `feat/PAYM-16872-moradainn-a11y-fixes` @ `ee79027c`, clean; `bookingengine-front` on
> `fix/PAYM-16872-moradainn-a11y-fixes` @ `31e33d75`, dirty with exactly the four
> pre-existing/incidental files listed below.

### Per-ticket status

| Ticket | Owning repo(s) | Branch | PR + review state | CI | Automated verification | Jira status |
|--------|----------------|--------|-------------------|----|------------------------|-------------|
| PAYM-17094 | `payment-sdk-workspaces` (SDK default) + `bookingengine-front` (theme) | `feat/PAYM-16872-moradainn-a11y-fixes` / `fix/PAYM-16872-moradainn-a11y-fixes` | [SDK #467](https://github.com/cloudbeds/payment-sdk-workspaces/pull/467) OPEN, review required · [BE #1608](https://github.com/cloudbeds/bookingengine-front/pull/1608) OPEN, review required | #467: 10/10 pass · #1608: **2 fail** (E2E Tests, build-test/Build) | **PASS** — 3.88:1 (`#778295` on white) | In Review |
| PAYM-17095 | `payment-sdk-workspaces` | `feat/PAYM-16872-moradainn-a11y-fixes` | [SDK #467](https://github.com/cloudbeds/payment-sdk-workspaces/pull/467) OPEN, review required | 10/10 pass | **PASS** — all 10 `autocomplete` tokens verified in DOM | In Review |
| PAYM-17096 | `payment-sdk-workspaces` + `bookingengine-front` (label share) | same two branches | SDK #467 + BE #1608 (both OPEN, review required) | as above | **PASS** (SDK side); BE i18next label override covered by unit tests only (local render blocked, see env notes above) | In Review |
| PAYM-17097 | `payment-sdk-workspaces` | `feat/PAYM-16872-moradainn-a11y-fixes` | [SDK #467](https://github.com/cloudbeds/payment-sdk-workspaces/pull/467) OPEN, review required | 10/10 pass | **PASS** — incl. Stripe-iframe focus fallback | In Review |
| PAYM-17098 | Upstream (Stripe) — no PR by design | — | — | — | N/A (skipped by design; verdict comment posted to Jira 2026-07-21) | **In Refinement** |

Related: [BE #1606](https://github.com/cloudbeds/bookingengine-front/pull/1606) (bump
`@cloudbeds/payment-sdk` → ^5.9.3, branch `feat/PAYM-16872-bump-payment-sdk-5-9-3`) is OPEN,
review required, **2 fail** (E2E Tests, build-test/Build). SDK PR
[#464](https://github.com/cloudbeds/payment-sdk-workspaces/pull/464) (earlier WCAG work) is
MERGED/approved; the published SDK **5.9.3** (npm-confirmed) came from that work — **PR #467's
fixes are not yet in any published SDK version.**

### Remaining human items

1. **PR review approvals** — SDK #467, BE #1608, BE #1606 all show `REVIEW_REQUIRED`. Step 7's
   Slack review-request posts to #payments_devs **did not go out** (see blocked items) — post
   them or request reviews directly.
2. **Fix BE CI** — both BE PRs fail `build-test / Build` and `E2E Tests`. Known candidate for the
   Build failure: the `payment-labels.ts:37` TS2322 against SDK 5.9.3 types noted in the
   environment notes above (`^5.9.2` also resolves to 5.9.3 in CI). Recommended: `/fix-pr-checks`
   on each PR.
3. **Manual verification pass** (NVDA + VoiceOver, keyboard-only) — guide:
   [`paym-16872-moradainn-items-59-64-manual-verification.md`](paym-16872-moradainn-items-59-64-manual-verification.md).
4. **Merge + release path**:
   - `payment-sdk-workspaces`: merge #467 → **publish a new SDK version** (>5.9.3; release vehicle
     is the npm package publish) → bump the consumer(s).
   - `bookingengine-front`: merge #1606 and #1608, then re-bump to the post-#467 SDK release
     (the 5.9.3 bump alone does NOT carry the Moradainn fixes) → **bookingengine-front deploy** is
     the release vehicle for the guest-facing page.
5. **Post-deploy re-verification on stage** — re-run the border-contrast sample, country
   placeholder announce, and focus-on-error checks on the real
   `payment-processor` page for a Stripe property; this also witnesses the two BE-owned slices
   that couldn't be verified locally (i18next `selectCountry` label, iframe card-field border).
6. **Final Jira transitions** — PAYM-17094–17097 are In Review; per team convention they close
   only after human-witnessed testing. PAYM-17098 needs a human decision: file the Stripe support
   case (record the case ID on the ticket) and move it to a documentation/tracking resolution —
   the verdict comment is posted but the ticket is still In Refinement.
7. **Nebula follow-up** (from the 17094 section): file the design-system ticket for the
   non-compliant default input border token.

### Branch state per repo

| Repo | Branch (now) | Pushed? | Worktree clean? | Branch before chain (restore to) |
|------|--------------|---------|-----------------|----------------------------------|
| `payment-sdk-workspaces` | `feat/PAYM-16872-moradainn-a11y-fixes` | Yes — local HEAD `ee79027c` == origin tip | **Clean** | `feat/PAYM-16872-wcag-payment-form` (was clean; per step-2 report) |
| `bookingengine-front` | `fix/PAYM-16872-moradainn-a11y-fixes` | Yes — local HEAD `31e33d75` == origin tip | **Dirty** — see below | `main` (was already dirty with the same yalc WIP; per step-3 report) |

`bookingengine-front` uncommitted files (all pre-date or are incidental to the chain — deliberately
left uncommitted, do not discard blindly):

- `package.json` + `package-lock.json` — pre-existing yalc SDK-link WIP
  (`@cloudbeds/payment-sdk` → `file:.yalc/...`); was already dirty on `main` before the chain
  started and was carried onto the feature branch untouched.
- `src/setupProxy.js` (untracked) — local proxy from the step-5 verification attempts.
- `.claude/worktrees/` (untracked) — includes the pre-existing `paym-16872-sdk-bump` worktree.

Neither local branch has upstream tracking configured (the chain sandbox blocked the `.git/config`
write); the branches themselves are pushed and current — use `git push -u origin <branch>` on the
next push to restore tracking.

### Blocked / failed items from earlier steps

| Item | What happened | Recommended unblock |
|------|---------------|---------------------|
| Step 3 initial halt | `bookingengine-front` had uncommitted yalc WIP on `main`; step stopped per working-tree rule, then re-ran carrying the WIP files uncommitted | Resolved for the chain; the yalc WIP still needs its owner to finish or revert it |
| Step 5 BE local render | SDK settings call 401 through every local-origin approach; BE-owned slices unverified in-browser | Covered by unit tests; witness on stage post-deploy (item 5 above) |
| BE TS error overlay | `payment-labels.ts:37` TS2322 vs SDK 5.9.3 types (webpack still compiles) | Fix before merging #1608 — likely the same root cause as the CI Build failures |
| Step 7 Slack posts | **No review-request posts landed in #payments_devs** (Slack-verified: no matching messages). The chain session had no Slack posting capability (`/post-pr-to-channel` needs an attended browser/clipboard) | Run `/post-pr-to-channel` from an interactive session for SDK #467, BE #1608, BE #1606 |
| BE PR CI | `build-test / Build` + `E2E Tests` failing on both #1606 and #1608 | `/fix-pr-checks` per PR; check TS2322 first |
