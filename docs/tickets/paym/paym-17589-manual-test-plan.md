# PAYM-17589 - behaviour test list and manual verification plan

Date: 2026-09-11. Ticket: https://cloudbeds.atlassian.net/browse/PAYM-17589

Marcos asked for a human readable list of what the new tests cover, so the squad can review it and
help close the gaps. This document is that list, plus the manual run-through Andrew will do by hand
once the code is merged and released.

Parts 1 and 2 are written for someone who has never opened the repo. Part 3 onwards is the
operational plan. The appendix at the end maps every row back to its spec file for engineers.

The shareable copy of parts 1 and 2 (no repo detail, no appendix) is at
`tmp/handoffs/paym-17589-behaviour-test-list-shareable.md`.

## What the two pull requests are

- **PR 493** carries five behaviour changes to the payment SDK and the MFD card component. This is
  the one that changes what a user or a consuming app sees.
- **PR 492** carries the test suites themselves plus the hooks the tests need to find things on the
  page. It contains 493's changes already, so 493 merges first.

Live state checked on 2026-09-11: both open, neither approved yet, both blocked on that approval.
PR 493 is at `0259a368` with 9 of 9 checks green. PR 492 is at `24bb2e18` with 9 checks green and
the end-to-end job still running at the time of writing.

## How to read the coverage columns

| Value | Meaning |
| --- | --- |
| automated on every PR | Runs on every push to either package. A break blocks the merge. |
| automated against staging | Runs only when someone starts it by hand, against real staging. Needs a real payment link and a real token. |
| manual only | Nobody checks this automatically. Part 3 covers the ones that matter now. |
| not covered (skipped) | A test exists but is switched off. The reason is in the row. |

---

## 1. Behaviour coverage list

### 1a. Booking Engine (payment SDK, booking-engine-shaped test harness)

81 automated checks. Where one row covers several near-identical runs (one per environment, one per
capture mode), the row says so.

#### Load and boot

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-01 | A guest opens the payment step of a booking. | The form loads once, tells the page it has started and finished loading, and hands the booking engine working Pay and Validate controls. The settings request carries the property's own key. | automated on every PR | |
| BE-02 | Before loading settings, the SDK asks which data centre the property lives in. | The lookup happens first and every later call goes to the address it returned. | automated on every PR | |
| BE-03 | The data centre lookup is down while the guest is on a staging booking engine. | The SDK falls back to staging addresses, never to production, and the guest sees an explicit error instead of a silent wrong-environment call. | automated on every PR | |
| BE-04 | The data centre lookup is down on production. | The SDK falls back to production addresses and the form still loads. | automated on every PR | |
| BE-05 | A developer has pinned the data centre address locally. | The lookup is skipped entirely. | automated on every PR | |
| BE-06 | The settings call fails with a server error. | The guest sees an error box, no payment methods are offered, and the booking engine is told. | automated on every PR | |
| BE-07 | The booking engine's own styling and our QA suite point at specific containers on the card form. | The card number, expiry and security code containers each still wrap exactly one Stripe field, and the method accordion still carries the class names the booking engine styles. | automated on every PR | |
| BE-08 | The booking engine has already loaded Stripe's script before the SDK mounts. | The SDK reuses it instead of loading a second copy. | automated on every PR | |
| BE-09 | The booking engine changes the amount and remounts the form. | Exactly one settings call per mount, and the new form can take a payment. | automated on every PR | |
| BE-10 | Three different consuming apps mount the component with their own prop shapes. | Each one's settings request carries the right key, property and filters. Runs three times, once per consumer shape. | automated on every PR | |
| BE-11 | The form boots against real staging settings for a real property. | The form loads and shows the card fields. | automated against staging | |

#### Card entry and validation

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-12 | A guest types a valid card and books. | The card validates, is tokenised, and the booking engine is handed a payment reference. | automated on every PR | |
| BE-13 | A guest books with the card fields empty. | Validation fails, inline errors appear, nothing is submitted. | automated on every PR | |
| BE-14 | The booking is authorise-only rather than charge-now. | The card data sent is identical either way. Runs twice, once per capture mode. | automated on every PR | |
| BE-15 | The host asks for the card token only, with no payment. | Submit returns the token and no follow-up action. | automated on every PR | |
| BE-16 | A pay-later booking collects a card at a zero amount. | The card still validates and is still tokenised for later use. | automated on every PR | |
| BE-17 | A guest presses Book now before choosing a payment method. | Both validate and submit report failure and the method heading is highlighted. Nothing is submitted. | automated on every PR | |

#### Guest details and billing

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-18 | A guest whose booking already has an address reaches the card form. | A "same as address" checkbox appears and ticking it fills the billing fields. | automated on every PR | |
| BE-19 | A guest with no street address on the booking. | No "same as address" checkbox, and the billing fields render empty. | automated on every PR | |
| BE-20 | The booking carries an unknown country code. | It is dropped rather than shown as a country choice. | automated on every PR | |
| BE-21 | The property requires extra billing fields. | Those fields appear, are required, and their error messages use the field labels. | automated on every PR | |

#### Submit success and handoff

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-22 | The backend says the payment is complete with nothing more to do. | The booking engine's success callback runs. | automated on every PR | |
| BE-23 | The booking engine's own prepare step fails and returns nothing. | The form does not crash and does not report success. | automated on every PR | |
| BE-24 | A full mount, validate and submit round trip runs against the built, shippable bundle. | The host receives the completed payment in the documented shape. | automated on every PR | |
| BE-25 | A real card is submitted against live staging. | Staging answers the tokenisation request and hands back a payment reference. | automated against staging | |

#### Declines and errors

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-26 | Tokenising the card fails. | The failure is reported to our error endpoint with no card data in it, and the booking engine is told. | automated on every PR | |
| BE-27 | (PR 493) The booking engine's own error handler throws while handling a failed payment. | The Pay promise still settles, so the page is never left spinning. Two checks: it settles when the host handler throws, and it settles only once. | automated on every PR | |
| BE-28 | A card known to be declined is submitted on staging. | It still tokenises, because the decline happens later on the consuming app's backend. | automated against staging | |

#### 3DS and redirects

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-29 | The bank wants a 3DS step and the booking engine has said it will handle redirects itself. | The SDK hands the redirect back and does not navigate. | automated on every PR | |
| BE-30 | The bank wants a redirect and the SDK owns it. | The guest is sent to the bank's page. | automated on every PR | |
| BE-31 | The host asked for redirects in a new tab. | The tab opens and the host is told which one. | automated on every PR | |
| BE-32 | The host asked for redirects in a popup. | The popup opens and the host is told which one. | automated on every PR | |
| BE-33 | The bank redirect needs form data posted to it. | A form is posted rather than a plain link followed, with the bank's fields intact. | automated on every PR | |
| BE-34 | The same posted redirect arrives while the host has said it will handle redirects. | Nothing is posted and nothing navigates. | automated on every PR | |
| BE-35 | An OXXO cash voucher is issued. | The guest is taken to the voucher in the current tab even when the host asked for no redirect. This is the SDK's existing behaviour, pinned so it cannot change by accident. | automated on every PR | |

#### Alternative payment methods

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-36 | A property offers several payment methods. | Exactly the configured methods are listed, in a fixed order. | automated on every PR | |
| BE-37 | A property offers cards only. | The card form shows with no method picker. | automated on every PR | |
| BE-38 | A booking is flagged as offline payment only. | Every method that needs card tokenising is hidden. | automated on every PR | |
| BE-39 | The amount is zero. | Methods that need an amount are hidden; card and bank transfer stay. | automated on every PR | |
| BE-40 | The booking is authorise-only. | Methods that can only charge immediately are hidden. | automated on every PR | |
| BE-41 | The amount is below, then inside, a method's configured range. | The method is hidden below the minimum and offered inside the range. Two checks. | automated on every PR | |
| BE-42 | A guest picks a different payment method. | The booking engine is told which one was chosen. | automated on every PR | |
| BE-43 | A guest pays by bank transfer. | Instructions show, the booking engine is told the method is bank transfer, no card is tokenised, and success is reported. | automated on every PR | |
| BE-44 | A guest pays by PromptPay. | Name and email are prefilled from the booking and submitted with Thailand as the country. | automated on every PR | |
| BE-45 | A guest clears their name on the PromptPay form. | Validation fails and nothing is submitted. | automated on every PR | |
| BE-46 | A guest pays by OXXO. | Name and email prefilled, an OXXO payment method is created and submitted. | automated on every PR | |
| BE-47 | A guest pays by Affirm. | Affirm's instructions show and an Affirm payment method is created and submitted. | automated on every PR | |
| BE-48 | A guest on a browser with no wallet sees Apple Pay and Google Pay. | Both are listed while there is an amount, both show an "unavailable" message when tapped, and both disappear at a zero amount. | automated on every PR | |
| BE-49 | A guest pays by PayPal. | The buttons are built from the property's own PayPal account, and the script carries the security token so it works under a strict content security policy. | automated on every PR | |
| BE-50 | The amount is below PayPal's minimum. | PayPal is not offered; the card form still is. | automated on every PR | |
| BE-51 | A guest approves a PayPal payment. | The order is created, submitted, captured, and success is reported. | automated on every PR | |
| BE-52 | A guest cancels in PayPal. | The booking engine's cancel callback runs and nothing is submitted. | automated on every PR | |
| BE-53 | The backend answers a PayPal order with something that is not PayPal details. | The order fails and the guest sees an error. | automated on every PR | |
| BE-54 | Tokenising a PayPal order fails. | The failure is reported to the error endpoint, the host is told, and nothing is submitted. | automated on every PR | |
| BE-55 | A property routes cards through TokenEx rather than Stripe. | The MFD card component renders inside the booking engine form, tokenises, and submits as a TokenEx card. | automated on every PR | |

#### Host content, theme and localisation

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-56 | The host wants its own notice above or below the card form. | The content renders in the requested position and not in the other. Two checks. | automated on every PR | |
| BE-57 | A guest browses in Spanish, or in a language we do not ship. | Spanish labels show; an unknown language falls back to English. Two checks. | automated on every PR | |
| BE-58 | The booking engine sends its own label overrides per language. | The overrides are used, including the booking engine's Brazilian Portuguese mapping. Untouched labels fall back to English. Two checks. | automated on every PR | |
| BE-59 | The host sends its own theme. | The form's styling follows it. | automated on every PR | |

#### Feature flags

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-60 | The Stripe Payment Element is gated on four things at once: the host prop, the LaunchDarkly flag, a non-zero amount, and a Stripe configuration on the property. | It appears only when all four hold, and turning the flag off on a live page puts the classic card form back. Five checks across the combinations. | automated on every PR | |
| BE-61 | The flag is on but the amount is zero (the April 2026 incident). | The Payment Element never mounts, the classic card form still renders, and nothing throws. | automated on every PR | |
| BE-62 | The booking engine sends its own theme shape with the Payment Element on (the PAYM-16506 incident). | The Payment Element renders with no styling error from Stripe. | automated on every PR | |
| BE-63 | Flags are read for a production, staging, dev or local booking engine (the August 2026 incident). | Each environment reads from its own LaunchDarkly project, keyed on the property. Four checks, one per environment. | automated on every PR | |
| BE-64 | A production booking engine page runs on a hostname we do not recognise. | Flags are still read from production, never from dev. | automated on every PR | |
| BE-65 | The hermetic test run must not touch the real flag service. | No flag request leaves the browser. | automated on every PR | |

#### Smoke

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| BE-66 | The test harness itself boots. | The form mounts and hands back working controls. | automated on every PR | |

#### Gaps we know about - Booking Engine

Questions for the squad. Each is something the suite does not cover today.

1. **3DS on a plain card.** The classic card flow cannot handle a 3DS confirmation from the
   backend; it resolves silently. Only the wallets and the Stripe Payment Element handle 3DS today.
   Should we cover this, and should the classic flow handle it at all?
2. **Wallet payments.** Apple Pay and Google Pay are only covered as far as "listed, and
   unavailable in a plain browser". No actual wallet payment is tested anywhere. Should we cover
   this on a real device, manually and on a schedule?
3. **Co-badged cards.** The setting that is meant to let a guest choose the card network is
   declared but never read, so the preferred network always applies. Should we cover it, or remove
   the setting?
4. **Chinese, Ukrainian and Vietnamese label overrides.** The booking engine maps those three
   languages to different codes than the SDK looks up, so those overrides are silently dropped.
   Should this be a ticket?
5. **The hermetic card tests still load Stripe's real script.** Deliberate, because the card fields
   have to be real, but it means an outage at Stripe fails our pull requests. Do we accept that?
6. **"Empty card" does not assert the error callback.** The test proves nothing is submitted but
   cannot reliably prove the host's error callback fired. Do we need that separately?

---

### 1b. Pay by Link

57 automated checks.

#### Load and boot

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-01 | A guest opens a payment link. | The property name, address, phone and email show. | automated on every PR | |
| PBL-02 | The same page. | The amount owed and the guest's own details show. | automated on every PR | |
| PBL-03 | The same page. | The card form area renders. | automated on every PR | |
| PBL-04 | The same page. | The terms checkbox and the Pay button render. | automated on every PR | |
| PBL-05 | The page loads its content. | Wording and terms are fetched before the payment details, so nothing renders untranslated. | automated on every PR | |
| PBL-06 | The page has no stored data centre address. | It looks the property up by its code, not by an internal id, and uses the address it gets back. | automated on every PR | |
| PBL-07 | That lookup fails. | The page still loads, falls back, and does not spin forever. | automated on every PR | |
| PBL-08 | A stored data centre address is present. | The lookup is skipped entirely. | automated on every PR | |
| PBL-09 | A guest opens the link on a phone. | The page renders at phone width, there is no sideways scrolling, and the amount is fully on screen. Three checks. | automated on every PR | |
| PBL-10 | The page renders the property title from a link at all. | It does. | automated on every PR | |
| PBL-11 | A real staging link is opened. | The payment page loads with its Pay button and card fields. | automated against staging | |

#### Link status gates

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-12 | The link has already been paid. | The guest goes straight to the paid page. | automated on every PR | |
| PBL-13 | The link has expired. | The guest goes to the expired page. | automated on every PR | |
| PBL-14 | The link was cancelled. | The guest goes to the expired page. | automated on every PR | |
| PBL-15 | A payment on the link is still processing. | The guest goes to the waiting page. | automated on every PR | |
| PBL-16 | The link is live and unpaid. | The payment form shows. | automated on every PR | |
| PBL-17 | A guest lands directly on the expired page for a link. | It says "Link expired". | automated on every PR | |

#### Terms and conditions

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-18 | A guest presses Pay without accepting the terms. | The page stays on the form. | automated on every PR | |
| PBL-19 | A guest opens the terms. | A dialog opens with the property's terms in it. | automated on every PR | |
| PBL-20 | A guest presses Escape. | The dialog closes. | automated on every PR | |
| PBL-21 | The property has no auto-agree wording configured. | The terms show as a checkbox the guest has to tick. | automated on every PR | |

#### Card entry and submit success

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-22 | A guest pays with a good card. | The payment goes through and the guest reaches the paid page. | automated on every PR | |
| PBL-23 | The same payment. | The request to our backend carries the link id and the chosen payment method. | automated on every PR | |
| PBL-24 | The new payment API is turned off by its flag. | The payment goes to the old endpoint instead, and not to the new one. | automated on every PR | |
| PBL-25 | Any of the above. | Nothing in the flow reaches a real production Cloudbeds address. | automated on every PR | |
| PBL-26 | A real card payment on a real staging link. | The guest reaches the paid page, or the 3DS page if the bank asks for it. | automated against staging | |

#### Declines and errors

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-27 | The guest's card was declined. | The declined page says "Payment not accepted" and the form is still usable below it so they can try another card. Two checks. | automated on every PR | |
| PBL-28 | Something goes wrong loading or paying. | A "Something went wrong" panel with an error icon. Two checks, one per error route. | automated on every PR | |
| PBL-29 | The guest lands on an address that does not exist, or on the bare site root. | A 404 panel explaining the page cannot be found. Two checks. | automated on every PR | |
| PBL-30 | The property's wording fails to load. | The guest is told the payment could not be found. | automated on every PR | |
| PBL-31 | The link's details come back empty. | The guest is told, rather than seeing a blank page. | automated on every PR | |
| PBL-32 | A real declined card on a real staging link. | The guest should see the declined page. **This currently fails.** See part 4, open bug 1. | automated against staging | |

#### Waiting, 3DS and redirects

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-33 | The payment is still settling when the guest arrives at the waiting page. | The page checks back and moves to the paid page once it clears. | automated on every PR | |
| PBL-34 | The payment is declined while the guest waits. | The page moves to the declined page. | automated on every PR | |
| PBL-35 | The payment is still unsettled after three checks. | The guest is told the payment is being processed, with an information icon rather than an error. | automated on every PR | |
| PBL-36 | The bank asks for a 3DS step. | The 3DS waiting message shows. Also the default when the backend gives no action type. Two checks. | automated on every PR | |
| PBL-37 | A cash voucher is issued instead. | The pending message shows. | automated on every PR | |
| PBL-38 | The bank wants the guest sent to its own page. | The guest is redirected there. | automated on every PR | |

#### Convenience fee and vouchers

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-39 | The property charges a card convenience fee. | A "show payment details" toggle appears. | automated on every PR | |
| PBL-40 | The guest opens it. | Subtotal, fee and total are all shown. | automated on every PR | |
| PBL-41 | The same breakdown. | The arithmetic is right: 386.99 plus a 11.59 fee gives 398.58. | automated on every PR | |
| PBL-42 | The headline amount on the page. | It already includes the fee. | automated on every PR | |
| PBL-43 | The property charges no fee. | None of the fee elements appear. | automated on every PR | |
| PBL-44 | An OXXO voucher payment is pending. | The pending page shows a button to open the voucher. | automated on every PR | |
| PBL-45 | The guest presses it. | They are taken to the voucher. | automated on every PR | |

#### Accessibility

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-46 | A guest using a screen reader opens the payment page, the paid page or the expired page. | No serious or critical accessibility violations on the parts of the page we control. Three checks. Colour contrast, hidden-element focus and image alt text are excluded from this audit. | automated on every PR | |

#### Feature flags

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| PBL-47 | Front-end error logging is on for the property. | Browser errors are reported back to our backend. | automated on every PR | |
| PBL-48 | It is off. | Nothing is reported. | automated on every PR | |
| PBL-49 | Either way, during the hermetic run. | No error report leaves the browser, even though the reporter targets a production address. | automated on every PR | |

#### Gaps we know about - Pay by Link

1. **The declined path is broken on real staging** (open bug 1 in part 4) and the hermetic test
   passes because the mock decline does not match what staging actually returns. The mock should be
   corrected in the same change that fixes the bug. Do we agree that is one ticket, not two?
2. **"The card form area renders" does not prove the card form works.** That check only looks for
   the terms checkbox. The real proof is the card payment test, which does fill Stripe's fields.
   Should the weaker check be rewritten or dropped?
3. **"Pay without accepting terms" does not prove no payment was attempted.** It only proves the
   page did not navigate. Should it also assert that no payment request went out?
4. **Colour contrast is excluded from the accessibility audit.** Should it be turned on, and do we
   have a design decision behind the current colours?
5. **Field-level errors from the card form are swallowed** (open bug 2 in part 4): the spinner
   stops but the guest is shown nothing. Not covered by any test. Should it be?
6. **No test covers two people paying the same link at once.** This actually happened during the
   staging run and the backend answered with a server error. Should we cover it, and what should
   the guest see?

---

### 1c. MFD card entry (payment tokenization component)

68 automated checks. This is the card form MFD embeds, for example in folio.

#### Load and boot

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| MFD-01 | A user opens a card form on a TokenEx property. | The form loads and tells the host it is ready. | automated on every PR | |
| MFD-02 | The same load. | A plain browser event also fires, for hosts that listen that way rather than through a callback. | automated on every PR | |
| MFD-03 | The property is in test mode. | The secure card field is fetched from TokenEx's test address, not the live one. | automated on every PR | |
| MFD-04 | The property routes cards through Stripe instead. | Stripe's own card fields load. | automated on every PR | |
| MFD-05 | The host mounts the form for each of our six environments. | Each one asks its own API address for the gateway configuration. Six checks, one per environment. | automated on every PR | |
| MFD-06 | A developer has pinned the API address locally. | That wins over the environment. | automated on every PR | |
| MFD-07 | The gateway configuration call fails with a server error. | The user sees a "could not load" panel rather than a broken form. Two checks. | automated on every PR | |
| MFD-08 | The TokenEx key request fails. | The form falls back to the payment settings endpoint and still loads. | automated on every PR | |
| MFD-09 | Both the key request and the fallback fail. | The user sees the "could not load" panel. | automated on every PR | |
| MFD-10 | Debug mode is switched on locally. | A version banner is printed, so support can tell which build is on the page. | automated on every PR | |
| MFD-11 | The form mounts at all. | It does, and reports load. | automated on every PR | |
| MFD-12 | The form is loaded against real staging. | The real TokenEx test frame renders, not our stand-in. | automated against staging | |

#### Session expiry (PR 493)

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| MFD-13 | The user's MFD session has expired by the time the card form asks for the gateway configuration. | The form tells MFD the session expired and shows its own load error, instead of failing silently. | automated on every PR | |
| MFD-14 | The same, seen end to end in a browser. | The host's session-expired callback fires. | automated on every PR | |
| MFD-15 | The configuration call fails for some other reason. | The session-expired callback does **not** fire. | automated on every PR | |
| MFD-16 | The host swaps its session-expired handler while a request is in flight. | The newest handler is used, not the one captured when the request started. | automated on every PR | |
| MFD-17 | An old request that has since been superseded comes back with a session error. | It is ignored, so a stale response cannot log the user out of the current form. | automated on every PR | |
| MFD-18 | MFD re-authenticates and passes a fresh token. | The form retries and loads. This is the point of the feature; before PR 493 it stayed stuck on the old error. | automated on every PR | |
| MFD-19 | The same credentials fail again. | The form does not retry them in a loop. | automated on every PR | |
| MFD-20 | The host's session-expired handler throws. | The form still shows its error state rather than dying. | automated on every PR | |

#### Card entry and validation

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| MFD-21 | A user submits with required fields empty, then fills them. | Each empty required field shows its error, and the error clears once filled. Two checks. | automated on every PR | |
| MFD-22 | A user types a card brand the property does not accept. | "Unsupported card type". | automated on every PR | |
| MFD-23 | A user types an accepted brand. | The brand logo appears. | automated on every PR | |
| MFD-24 | A user types a past expiry date, or an impossible month. | Both are rejected. Two checks. | automated on every PR | |
| MFD-25 | A user types four digits into the expiry field. | It formats itself as MM / YY. | automated on every PR | |
| MFD-26 | The property's gateway does or does not require a security code. | The field is required or optional to match. Two checks. | automated on every PR | |
| MFD-27 | Billing fields are configured as required or optional. | Required ones are enforced, optional ones are not. | automated on every PR | |
| MFD-28 | The host supplies the guest's details. | The contact fields are prefilled. | automated on every PR | |
| MFD-29 | (PR 493) The host asks for validation on leaving a field, or asks for it off. | With it on, leaving a field empty shows its error straight away. With it off, it does not. Two checks. | automated on every PR | |
| MFD-30 | A filled form is validated against the real TokenEx frame on staging. | It validates. | automated against staging | |

#### Submit and the host controls

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| MFD-31 | The host calls validate on a complete, then an empty, form. | Success on the first, failure with details on the second. Two checks. | automated on every PR | |
| MFD-32 | The host also listens for the validation callback. | It reports the same answer as the call. | automated on every PR | |
| MFD-33 | The host submits a complete form. | The card is tokenised and a TokenEx token comes back. | automated on every PR | |
| MFD-34 | The same token payload. | It has the shape MFD's folio card form reads: token, first six digits, last four digits and brand. | automated on every PR | |
| MFD-35 | The host submits an incomplete form. | Nothing is tokenised. | automated on every PR | |
| MFD-36 | The host mounts the form twice on the same element. | It is not drawn twice. | automated on every PR | |
| MFD-37 | The host asks whether the form is mounted. | It answers correctly. | automated on every PR | |
| MFD-38 | A user edits a field. | The host is told. | automated on every PR | |
| MFD-39 | A user types an invalid card number. | The host's error callback fires. | automated on every PR | |
| MFD-40 | A card is submitted through the real TokenEx frame on staging. | A real token comes back with the right last four digits. | automated against staging | |

#### Card readers

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| MFD-41 | A front desk agent swipes a Visa through a card reader. | Cardholder name and expiry are filled from the stripe. | automated on every PR | |
| MFD-42 | They swipe a Mastercard. | The name is filled. | automated on every PR | |
| MFD-43 | The name on the card has several words. | Each word is capitalised properly. | automated on every PR | |
| MFD-44 | Any successful swipe. | The secure card number field is filled too. | automated on every PR | |
| MFD-45 | The same. | Focus moves into the card number field shortly after, so the agent can carry on typing. | automated on every PR | |
| MFD-46 | The same. | The page does not jump or scroll. | automated on every PR | |
| MFD-47 | A partial or garbled swipe. | The fields are left alone. | automated on every PR | |
| MFD-48 | An agent pastes a swipe string, or pastes ordinary text. | The swipe string fills the fields; ordinary text does not. Two checks. | automated on every PR | |

#### Accessibility

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| MFD-49 | A user with a screen reader opens the card form, in the current and the legacy theme. | No serious or critical accessibility violations. Two checks. | automated on every PR | |
| MFD-50 | A user tabs through the form. | Every visible field is reachable by keyboard, in order. | automated on every PR | |

#### Localisation and theme

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| MFD-51 | A user works in Spanish. | Spanish labels show, and a host override in Spanish wins over the shipped translation. | automated on every PR | |
| MFD-52 | The host overrides an English label. | The override is used. | automated on every PR | |
| MFD-53 | The host sends its own theme. | The form's styling follows it. | automated on every PR | |

#### Not covered

| Ref | Scenario | Expected outcome | Tested today | Reviewer notes |
| --- | --- | --- | --- | --- |
| MFD-54 | The host locks the guest's contact fields so they cannot be edited. | The fields would be read-only. | not covered (skipped) - the setting only locks billing fields today, and only when the address-matching option is on with a matching prefilled value. The behaviour the test describes does not exist. | |
| MFD-55 | A user fills and submits a card on a Stripe-routed property through this component. | The card would tokenise through Stripe. | not covered (skipped) - each Stripe field sits in its own separate secure frame, and the filling logic for that is not stable yet. The Stripe **load** path is covered by MFD-04. | |

#### Gaps we know about - MFD card entry

1. **Only a fifth of this package's unit tests run in CI.** The build only runs the tests marked
   critical: 205 of 989. The new session-expiry tests are inside that set, so they do gate, but most
   of the package does not. Should we turn the rest on, and who owns the fallout?
2. **Submitting a Stripe card through this component is untested** (MFD-55). Is that acceptable
   given MFD's Stripe properties, or does it need a ticket?
3. **Locking guest contact fields does not work the way the setting reads** (MFD-54). Is the
   setting wrong, or the documentation?
4. **An ordinary invalid card field logs an error internally.** The secure field reports "validation
   timeout or error" for a plain invalid entry, so a genuine timeout looks the same as a typo to
   whatever collects those errors. Should that be a ticket?
5. **A token refresh mid-session does not reload the gateway.** PR 493 fixes recovery from an
   expired session, but once a gateway has loaded successfully the form never asks again. No
   consumer needs that today. Do we want it, or do we document "remount to refresh"?
6. **The staging run for this surface cannot pass from a developer machine.** Staging refuses to
   issue a TokenEx key to a local address, so MFD-12, MFD-30 and MFD-40 only work from a
   Cloudbeds-hosted origin. Should we host the harness somewhere, or drop those three?

---

## 2. Behaviour changes shipping in PR 493

Five changes. For each: what changes for a person or a consuming app, what proves it automatically,
and the manual check in part 3 that confirms it on staging.

### 2.1 The data centre fallback now matches the environment

**Before.** When the service that tells us which data centre a property lives in was unavailable,
the SDK fell back to one fixed set of addresses: production. A booking engine on staging would then
send its next request, carrying a staging credential, to production. It would fail, and the guest
would see a broken payment form for a reason nobody could see from the page.

**After.** The fallback is per environment. A staging failure falls back to staging, a dev failure
to dev, a production failure to production. A developer's local override still wins over both.

**Proved by:** BE-03 (staging falls back to staging and never to production, and shows an error)
and BE-04 (production falls back to production and still loads). Both fail if the change is
reverted.

**Manual check:** part 3, section A.

### 2.2 The card form always answers, even when payment fails

**Before.** Three failure paths inside the card form left the host's Pay promise pending forever:
a failed token, a failed payment method, and a failed payment reference. A fourth was found on the
last review pass: the host's own error handler throwing.

**After.** The Pay promise always settles, once, with a clear failure. The error callback still
fires first, exactly as before.

**What a user sees.** For the booking engine, nothing changes: its error callback is what releases
the page, and it discards the promise's value anyway. This closes a leak rather than an outage.
Pay by Link benefits slightly more, because it waits for that promise before it finishes.

**Proved by:** BE-27 (two unit checks: it settles when the host's handler throws, and it settles
only once), BE-26 (a failed payment reference is reported and the host is told), and two of the
guest and billing checks. Reverting the change turns them red.

**Manual check:** part 3, section B.

### 2.3 Bank transfer now reports which method was used

**Before.** The bank transfer form dropped the promise from its own submit, and read the payment
method from a property name that never existed, so the method came through as undefined.

**After.** The submit promise is returned and the method comes through as bank transfer.

**What a consuming app sees.** The booking engine will not notice: it ignores that field for bank
transfers and uses its own record instead. Other consumers now get a populated field where they
previously got nothing.

**Proved by:** BE-43 (bank transfer submits with the method named, with no card tokenising, and
reports success) plus a component test in the package.

**Manual check:** part 3, section C.

### 2.4 An expired MFD session is now reported to MFD

**Before.** If the user's MFD session had expired when the card form asked for the property's
gateway configuration, the request came back rejected and the form simply showed a load failure.
MFD was never told, so it could not offer to sign the user back in. A callback for this existed in
one code path and was silently thrown away.

**After.** An expired session is reported to MFD through a dedicated callback, the form shows its
load error, and once MFD re-authenticates and passes a fresh token the form retries and loads. A
superseded request cannot expire the current session, and a host callback that throws does not stop
the form showing its error.

**What a user sees.** Today, nothing: MFD does not pass that callback yet, so this is groundwork.
Once MFD adopts it, a user whose session times out mid-folio gets a sign-in prompt instead of a
dead card form.

**Proved by:** MFD-13 through MFD-20, eight checks in total. Seven are unit checks that do not even
compile against the old code; one is an end-to-end check in a browser.

**Manual check:** part 3, section D.

### 2.5 The host can now choose validate-on-blur

**Before.** The MFD-facing wrapper forced validation-on-leaving-a-field on, whatever the host asked
for.

**After.** The host's choice is honoured, and the previous behaviour is still the default when the
host says nothing.

**What a consuming app sees.** Nothing today. MFD's folio card form does not pass this option at
all, so the default applies exactly as before. It is forward-looking.

**Proved by:** MFD-29, two checks - on, the error shows on leaving an empty field; off, it does not.

**Manual check:** part 3, section E. This one is a no-regression check, not a new-behaviour check.

---

## 3. Manual verification plan

Everything below is done by hand, on staging, against real LaunchDarkly state. No flag overrides,
no local stubs. Tick each box as it passes and capture the evidence named.

### 3.0 Preconditions

- [ ] **Merge order.** PR 493 first, then PR 492. 492 already contains 493's commits, so merging it
      first would make 493 look empty.
- [ ] **Nothing publishes on merge.** Every publish and deploy workflow in the repo is manual only.
      Merging to the main branch runs checks and ships nothing.
- [ ] **Publish the SDK.** Run `psdk.publish_to_npm` by hand when a release is wanted.
- [ ] **Publish the card component.** Run `ptok.publish_to_npm` by hand.
- [ ] **Bump the booking engine.** It depends on `@cloudbeds/payment-sdk` at `^5.10.1` with a
      lockfile, so nothing reaches a booking engine until that lockfile is refreshed against the
      new version. Confirm which version was published and record it.
- [ ] **Release Pay by Link.** Run `pay-by-link--release-stage-prod`. Note that Pay by Link bundles
      the SDK from inside the repo, so a release cut from the main branch carries the SDK changes
      even with no version bump of its own.
- [ ] **Read and record the LaunchDarkly flags in stage-ga. Do not change any of them.** Record the
      state, the targeting and the link for each:
      - `feature.payment-processing.enable-stripe-payment-element`
      - `feature.payment-processing.use-v3-pay-api-in-pbl`
      - `feature.payment-processing.pay-by-link-front-error-logging`
      Observe them one at a time, so each screenshot shows a single flag's real state.

#### Staging properties

| Property | Id | Gateway | Payment Element flag | Booking engine code |
| --- | --- | --- | --- | --- |
| Home sweet home | 177070 | Stripe | on (targeted) | `QuHmMz` |
| Phoenix Test | 883351 | Stripe | off | `uChhHN` |
| Vanilla Villas | 923344 | TokenEx (dLocal) | off | n/a |
| Godzilla Drunk | 176970 | Adyen | n/a | n/a |

Pay by Link links are minted with `./cb create-pbl`. A link is consumed by the first successful
payment, so mint a fresh one for every scenario that pays.

Stripe test cards: `4242 4242 4242 4242` succeeds, `4000 0000 0000 0002` is declined.

---

### Section A - the data centre fallback matches the environment

Covers change 2.1.

- [ ] **A1. Normal load, staging booking engine.**
      Where: the booking engine for property 177070 (code `QuHmMz`), on staging, at the payment step.
      Steps: open the network tab before the payment step renders. Reach the payment step.
      Expected: the data centre lookup happens, then the settings call goes to the address it
      returned. Every request stays on staging hosts.
      Evidence: network tab screenshot showing both requests and their hosts.

- [ ] **A2. Forced failure of the lookup.**
      Where: the same page.
      How to force it: in the browser's network conditions, block the data centre lookup request
      (block the request URL, not the whole domain), then reload the payment step.
      Expected: the settings request that follows goes to a **staging** host. It must not go to
      `api.cloudbeds.com` or `hotels.cloudbeds.com`. The guest sees an explicit error rather than a
      silently broken form.
      Evidence: network tab screenshot showing the blocked lookup and the host of the next request.
      This is the whole point of the change; capture it carefully.

---

### Section B - the card form always answers

Covers change 2.2.

- [ ] **B1. Happy path, unchanged.**
      Where: booking engine, property 177070, payment step.
      Steps: pay with `4242 4242 4242 4242`, expiry `12/30`, any security code. Book.
      Expected: the booking completes as it always has. Nothing about this changes; this is the
      no-regression check.
      Evidence: screenshot of the confirmation.

- [ ] **B2. Forced tokenisation failure.**
      Where: the same page.
      How to force it: block the payment reference request (the `hash` call) in the network tab,
      then fill a valid card and book.
      Expected: the Book button releases rather than spinning forever, the guest sees an error, and
      the page is usable again. Before this change the promise behind that button never settled.
      Evidence: screenshot of the page after the failure, plus the network tab showing the blocked
      request.

- [ ] **B3. Pay by Link, same failure.**
      Where: a fresh Pay by Link on property 177070.
      How to force it: block the payment request and press Pay with a valid card.
      Expected: the Pay button stops spinning. Note what the guest is actually shown: today the
      field-level error is swallowed (open bug 2), so expect the spinner to stop with no message.
      Record what you see rather than expecting a pass.
      Evidence: screenshot.

---

### Section C - bank transfer reports its method

Covers change 2.3.

- [ ] **C1. Bank transfer on a property that offers it.**
      Where: a staging booking engine on a property configured with bank transfer. If none of the
      four properties above offers it, record that and skip - the automated check (BE-43) covers
      the behaviour.
      Steps: choose bank transfer, read the instructions, book.
      Expected: the booking completes, the transfer instructions show, and no card tokenisation
      request is made.
      Evidence: screenshot of the instructions plus the network tab showing no tokenisation call.

---

### Section D - expired MFD session

Covers change 2.4.

- [ ] **D1. Card form loads normally.**
      Where: MFD on staging, property 923344 (TokenEx), a folio card entry form.
      Steps: open the card entry form.
      Expected: the form loads with the secure card field.
      Evidence: screenshot.

- [ ] **D2. Forced expired session.**
      Where: the same form.
      How to force it: with the form open, let the MFD token expire, or replace it with a known
      expired token before the form asks for the gateway configuration. The simplest reliable route
      is to keep an expired token from a previous session and mount the form with it.
      Expected: the form shows its load error rather than a blank or half-drawn form, and the
      request that failed is visible in the network tab as rejected for authentication.
      Note: MFD does not yet pass the session-expired callback, so **no sign-in prompt is expected**.
      What is being confirmed is that the form fails visibly and does not hang. Record that.
      Evidence: screenshot of the error state plus the network tab showing the rejected request.

- [ ] **D3. Recovery after re-authentication.**
      Where: the same form.
      Steps: sign back in so a fresh token is issued, then reopen the card form.
      Expected: the form loads. Before PR 493 the component stayed stuck on the old error even with
      a fresh token.
      Evidence: screenshot of the loaded form.

---

### Section E - validate-on-blur is not forced

Covers change 2.5. This is a no-regression check: MFD does not pass the option, so the behaviour
should be identical to today.

- [ ] **E1. Default behaviour unchanged.**
      Where: MFD on staging, property 923344, a folio card entry form.
      Steps: click into the cardholder name field, then click away without typing.
      Expected: the required-field error appears immediately, exactly as it does today.
      Evidence: screenshot.

---

### Section F - page hooks and no visual regression

PR 492 adds identifying attributes to elements so the tests can find them, plus one wrapper element
around the card form and a hidden placeholder while settings load. These are the only changes a
consumer's styling could notice.

- [ ] **F1. Booking engine, Payment Element on.**
      Where: property 177070 (code `QuHmMz`) booking engine, payment step, on staging.
      Expected: the payment step looks exactly as it did before the release. No shifted spacing, no
      changed borders, no new gap above or below the card fields.
      Evidence: before and after screenshots of the payment step at desktop width.

- [ ] **F2. Booking engine, classic card form.**
      Where: property 883351 (code `uChhHN`) booking engine, payment step.
      Expected: same. The classic card form is where the new wrapper element sits.
      Evidence: before and after screenshots.

- [ ] **F3. QA selectors still present in classic mode.**
      Where: the same page as F2, browser developer tools.
      Steps: run a document query for `#card-number`, `#card-expiry` and `#card-cvc`.
      Expected: all three exist, each containing exactly one Stripe frame. Our booking engine QA
      suite fills cards through these.
      Evidence: console screenshot showing all three found.

- [ ] **F4. Pay by Link page.**
      Where: a fresh Pay by Link on property 177070.
      Expected: the page looks exactly as it did before the release, at desktop and at phone width.
      Evidence: before and after screenshots at both widths.

- [ ] **F5. Loading state.**
      Where: any of the above, with the network throttled so the settings call is slow.
      Expected: no visible element appears where nothing appeared before, and no layout jump when
      the form finally renders. The new placeholder is hidden and takes no space.
      Evidence: screenshot mid-load.

---

## 4. Known open product bugs

These were found by writing the suites and are **not** fixed by either pull request. Record the
current behaviour when you see it rather than expecting a pass.

1. **A declined card on Pay by Link shows a generic error instead of the declined page.**
   The backend declines correctly and says so. The Pay by Link page reads the wrong field from the
   answer, so the guest gets "Something went wrong" and never reaches the declined page with its
   "try another card" form. This is pre-existing in the shipped Pay by Link, not caused by these
   pull requests, and it is why the staging declined test (PBL-32) fails. Needs its own ticket. The
   hermetic mock for a decline also does not match what staging returns, which is why the hermetic
   test passes; both should be fixed together.

2. **Pay by Link swallows field-level errors from the card form.**
   Pay by Link only shows an error when the card form reports a page-level one. The card form's
   three failure paths all report field-level errors instead, so Pay by Link stops the spinner and
   shows the guest nothing. Found on the last review pass. Needs a ticket.

3. **An ordinary invalid card field is logged as a validation timeout.**
   In the MFD card component, a plain invalid entry and a secure frame that never answered look
   identical to whatever collects errors. Not a delay for the user; a reporting problem.

4. **The classic card flow cannot complete a 3DS challenge.**
   If the backend ever asks for one on a plain card, the payment resolves silently and is left
   unconfirmed. Only the wallets and the Stripe Payment Element handle 3DS today.

5. **The co-badged card setting is declared but never read.** The preferred network always applies.

6. **Chinese, Ukrainian and Vietnamese label overrides from the booking engine are dropped.** The
   booking engine maps those languages to one set of codes and the SDK looks up another.

7. **An OXXO voucher always opens in the current tab**, even when the host has said it will handle
   redirects itself.

8. **Several host options are dead or only half wired**: the host-form-validity option, the content
   slot outside the card form, the token-only option outside the card form, and the cancel callback
   outside PayPal.

9. **A PayPal payment that is told it is already done runs the success callback and then throws.**

10. **The MFD card component cannot reload a gateway it has already loaded.** PR 493 fixes recovery
    from a failure; a successful load is never refreshed. No consumer needs it today.

11. **Our linting does not flag unreachable code in this repo.** This let a broken branch pass every
    gate during the earlier split work. Worth fixing at the repo level.

---

## 5. Post-release booking engine check owed to Marcos

This is the commitment: the automated flag test only proves the SDK *asks* LaunchDarkly for the
right environment. It does not prove the flag actually evaluates true for a real property and the
Payment Element actually renders. That needs a real page.

Do this **after** the SDK is published and the booking engine is bumped, not before.

- [ ] Open the staging booking engine for property 177070 (code `QuHmMz`) and reach the payment step.
- [ ] In the network tab, find the LaunchDarkly `stream` or `evalx` request. Confirm the client id
      in its path is the **stage-ga** one: `63619e1610a3d90b9775aecb`.
- [ ] Confirm the Stripe Payment Element renders (the accordion, not the classic three-field card
      form).
- [ ] Screenshot both into PAYM-17589.
- [ ] Report **released** and **verified** as two separate lines in the squad channel. Do not
      collapse them into one.

---

## 6. Jira evidence template

Use the format Marcos used on PAYM-17412. First line is the staging link, then one label plus one
inline screenshot per scenario, then the flag states.

```
Tested in stage: <link to the page or the payment link>

A2 - mapping failure falls back to staging, never production
!a2-mapping-fallback.png|width=700!

B2 - card form releases the Book button on a tokenisation failure
!b2-submit-settles.png|width=700!

D2 - expired MFD session shows the load error, no hang
!d2-session-expired.png|width=700!

F1 - booking engine payment step, Payment Element on, no visual change
!f1-beng-spe-before.png|width=700!
!f1-beng-spe-after.png|width=700!

F3 - QA selectors present in classic mode
!f3-qa-selectors.png|width=700!

Post-release BEng check - stage-ga client id and Payment Element rendering
!beng-ld-clientid.png|width=700!
!beng-payment-element.png|width=700!

LaunchDarkly (stage-ga, read only, observed one at a time, no overrides):
- feature.payment-processing.enable-stripe-payment-element: <state> - <link>
- feature.payment-processing.use-v3-pay-api-in-pbl: <state> - <link>
- feature.payment-processing.pay-by-link-front-error-logging: <state> - <link>
```

Attach screenshots through the Jira attachments API with `X-Atlassian-Token: no-check`, then post
the comment in wiki markup so `!file.png|width=700!` renders inline.

---

## 7. Appendix - technical anchors

Everything below is for engineers finding the test behind a row. Spec files are under
`packages/e2e-tests/tests/` in `cloudbeds/payment-sdk-workspaces` unless stated otherwise. Unit
tests are in the package they test.

### 7a. Booking Engine

**`tests/payment-sdk/boot-settings.spec.ts`**

| Ref | Test title |
| --- | --- |
| BE-01 | settings request carries the Bearer apiKey; onLoadStart/onLoadEnd fire once; onRender delivers handles |
| BE-02 | mapping GET precedes the settings POST, routed through the returned base URL |
| BE-03 | mapping fails on env=stage: falls back to stage hosts, never production; explicit error surfaces |
| BE-04 | mapping fails on env=prod: falls back to the production default URLs and still boots |
| BE-05 | localStorage mapping override short-circuits the mapping call entirely |
| BE-06 | settings 500 error: onError receives it, psdk-error renders, no method list |
| BE-07 | QA and BEng DOM contract: #card-number/#card-expiry/#card-cvc each wrap one Stripe iframe, .TabsContainer/.TabContainer wrap the accordion |
| BE-08 | host pre-injected Stripe.js (BEng does this): the SDK reuses the existing script tag and still renders card iframes |
| BE-60 | prop false: classic card form, no Stripe Payment Element / flag off (LD default) / flag on + prop on + amount > 0 + configuration / flipping the flag changes the DOM both ways / no payment_method_configuration in settings |
| BE-61 | amount 0 never mounts the Stripe Payment Element, the card form still renders, and nothing throws (PAYM-16388) |
| BE-62 | BEng's object-style Chakra Form theme renders the Stripe Payment Element without a Stripe rules error (PAYM-16506) |

**`tests/payment-sdk/card-stripe.spec.ts`**

| Ref | Test title |
| --- | --- |
| BE-12 | valid card: validate() true, submit() posts the hash request, onSubmit receives a cbpm1_ hash and paymentMethod card |
| BE-13 | empty card: validate() resolves false, inline errors show, onSubmit never called |
| BE-14 | capture=auto / capture=manual does not add a "capture" field to the card hash request payload |
| BE-15 | returnTokenOnly: true resolves submit() with token/paymentMethodId/paymentMethodHash |
| BE-26 | a failed hash request is reported to /payment/PaymentElement/v2/error, without card data |

**`tests/payment-sdk/guest-billing-l10n-theme.spec.ts`**

| Ref | Test title |
| --- | --- |
| BE-09 | remounting with a new key tears down and re-boots with exactly one settings call per mount |
| BE-16 | amount 0 with card collection (BEng pay-later + card on file): validate() and submit() still tokenize the card |
| BE-18 | guest.billingDetails renders a "same as address" checkbox; checking it fills billing fields |
| BE-19 | BEng guest without address1 (billingDetails removed) renders no "same as address" checkbox |
| BE-20 | guest country "00" (unknown) is stripped before it reaches the billing country select (PAYM-15393) |
| BE-21 | billing_address_fields from settings adds required billing fields; validation messages use labels |
| BE-57 | lang: es switches strings; an unknown lang falls back to en / an unrecognized lang falls back to English strings |
| BE-58 | labels are locale-keyed at runtime (BEng shape): labels.en overrides an English string / lang "pt-br" resolves labels.pt |
| BE-59 | theme.components overrides a Chakra component style (Heading color on the section legend) |

**`tests/payment-sdk/launchdarkly-env.spec.ts`**

| Ref | Test title |
| --- | --- |
| BE-63 | env=prod / stage / dev / local initialises LaunchDarkly with client-side id ... and a property context |
| BE-64 | a booking-engine-shaped mount on a non-PBL hostname never talks to dev-ga when env is prod |
| BE-65 | no LaunchDarkly request leaves the browser: every one is answered by the local stub |

**`tests/payment-sdk/methods.spec.ts`**

| Ref | Test title |
| --- | --- |
| BE-17 | submit() and validate() with no method selected resolve false and mark the method legend |
| BE-36 | multi-method settings: method list shows exactly the configured methods, in registry order |
| BE-37 | single method (card only): no accordion, the card form renders directly |
| BE-38 | paymentMethodFilters: offline_only hides tokenizable methods |
| BE-39 | amount 0 hides methods that need an amount (pay_pal, wallets) and capture-gated ones |
| BE-40 | capture: manual hides oxxo, affirm, prompt_pay, pay_pal |
| BE-41 | min/max constraints hide a method outside its amount range / within range, oxxo is offered |
| BE-42 | switching methods fires onChange({ name: "payment_method", value }) |
| BE-43 | ebanking: validate() true, submit() calls onSubmit with { paymentMethod: "ebanking" } and no hash request, then onSuccess |
| BE-44 | prompt_pay: name/email prefilled from guest, submit() posts a prompt_pay hash with country TH |
| BE-45 | prompt_pay: an empty name fails validate() and never calls onSubmit |
| BE-46 | oxxo: name/email prefilled, submit() creates a Stripe oxxo payment method and posts an oxxo hash |
| BE-47 | affirm: renders its instructions, submit() creates a Stripe affirm payment method and posts an affirm hash |
| BE-48 | apple_pay and google_pay: listed with an amount, hidden at amount 0, and show the "not available" copy |
| BE-55 | card via the tokenex processor: renders payment-tokenization, tokenizes through the shim, posts a card_tokenex hash |
| BE-56 | slots.card renders the slot content below / above the card form |

**`tests/payment-sdk/next-action.spec.ts`**

| Ref | Test title |
| --- | --- |
| BE-22 | done next action calls onSuccess |
| BE-23 | onSubmit resolving undefined (BEng /prepare failure path) does not crash and never calls onSuccess |
| BE-29 | redirectAction: do_nothing + a redirect next action is returned to the caller; the SDK does not navigate |
| BE-30 | default redirectAction (navigate) replaces window.location with the routed target |
| BE-31 | redirectAction: tab calls onTabRendered with the opened window |
| BE-32 | redirectAction: popup calls onPopupRendered with the opened window |
| BE-33 | redirect with method POST and postData under navigate submits a hidden form to the target |
| BE-34 | redirect with method POST under do_nothing does not submit any form |
| BE-35 | oxxo_voucher next action navigates the current tab to the voucher URL even under do_nothing |

**`tests/payment-sdk/paypal.spec.ts`**

| Ref | Test title |
| --- | --- |
| BE-49 | pay_pal renders the PayPal buttons container from the property clientId; the script tag carries the nonce |
| BE-50 | pay_pal is hidden below its min_amount constraint |
| BE-51 | approve: createOrder posts a paypal hash, onSubmit returns paypal_details, the order id is captured and onSuccess fires |
| BE-52 | cancel: the PayPal cancel callback calls the onCancel prop |
| BE-53 | a non-paypal_details next action from onSubmit fails the order and shows the error alert |
| BE-54 | a failed hash request reports to /error, calls onError, and never calls onSubmit |

**`tests/payment-sdk/smoke.spec.ts`** - BE-66 `harness boots with settings.stripe and onRender delivers handles`.

**`tests/stage/sdk-stage.spec.ts`** - BE-11 `boots with live staging settings and delivers submit/validate handles`; BE-25 `card success with a Stripe test card ...`; BE-28 `declined test card still tokenizes ...`.

**`packages/payment-sdk/src/__tests__/payload-contract.spec.tsx`** - BE-10 `<preset> preset: settings request carries the right apiKey/propertyId/filters shape` (beng, pbl, gx); BE-24 `beng preset: a full mount -> validate -> submit round trip resolves onSubmit with the ebanking PaymentElementResponse shape`.

**`packages/payment-sdk/src/components/payment-methods/CreditCard/__tests__/CreditCardForm.spec.tsx`** - BE-27 `PAYM-17589 submit() always settles` > `resolves when the consumer onError callback throws`, `resolves once: the first result wins over the fallback`.

### 7b. Pay by Link

**`tests/pay-by-link/load.spec.ts`** - PBL-01 `payment page renders property info`; PBL-02 `payment page renders amount and customer data`; PBL-03 `payment page mounts PaymentElement`; PBL-04 `payment page renders ToS checkbox and submit button`; PBL-05 `labels and terms are fetched before loadGuestPage`; PBL-06 `without __api_domain, the mapping call uses ?hash=<property hash> ...`; PBL-07 `mapping failure does not block the page ...`.

**`tests/pay-by-link/errors.spec.ts`** - PBL-08 `primed __api_domain short-circuits the mapping call entirely`; PBL-28 `#/error route shows generic error message`, `#/payment/:hash/error route shows error message`; PBL-29 `unknown route shows NotFound with 404`, `index route shows NotFound`; PBL-30 `labels fetch error shows Payment not found`; PBL-31 `loadGuestPage null data shows cannot find payment details`.

**`tests/pay-by-link/mobile.spec.ts`** - PBL-09 `renders correctly at 375x812`, `no horizontal scroll`, `amount text is visible at mobile width`.

**`tests/pay-by-link/smoke.spec.ts`** - PBL-10 `payment page renders property title from mock`.

**`tests/pay-by-link/status-gates.spec.ts`** - PBL-12 `paid status redirects to completed page`; PBL-13 `expired status redirects to expired page`; PBL-14 `cancelled status redirects to expired page`; PBL-15 `processing status redirects to pending page`; PBL-16 `pending status shows the payment form`.

**`tests/pay-by-link/terms.spec.ts`** - PBL-18 `submit is blocked when ToS checkbox is unchecked`; PBL-19 `terms modal opens and shows content`; PBL-20 `terms modal can be closed`; PBL-21 `checkbox variant renders when tAndCAutoagreeIntro is absent`.

**`tests/pay-by-link/card-success.spec.ts`** - PBL-22 `card payment succeeds via v3 flow and reaches /completed`; PBL-23 `v3/pay request includes payByLinkId and paymentMethod`; PBL-24 `PayByLinkV3Migration off: the card submit posts to the legacy pay endpoint, not v3/pay`; PBL-25 `no request escapes to real cloudbeds.com`.

**`tests/pay-by-link/declined-pending-expired.spec.ts`** - PBL-27 `shows declined message with form below`, `declined message shows correct text`; PBL-33 `polls and navigates to /completed on successful status`; PBL-34 `polls and navigates to /declined on declined status`; PBL-35 `shows pending message after poll timeout`; PBL-36 `shows 3DS pending for stripe_confirmation_details`, `default pending shows 3DS card pending message`; PBL-37 `shows oxxo pending for oxxo_voucher`; PBL-38 `redirects for redirect next action`; PBL-17 `shows expired message`.

**`tests/pay-by-link/conv-fee-voucher.spec.ts`** - PBL-39 `shows payment details toggle when convenience fee present`; PBL-40 `shows fee breakdown when details toggled`; PBL-41 `fee math is correct`; PBL-42 `amount display shows total with fee included`; PBL-43 `no convenience fee elements when fee absent`; PBL-44 `pending page shows oxxo voucher with submit button`; PBL-45 `oxxo voucher button navigates to voucher URL`.

**`tests/pay-by-link/a11y.spec.ts`** - PBL-46 `main payment page passes axe audit`, `completed page passes axe audit`, `expired page passes axe audit`.

**`tests/pay-by-link/flags.spec.ts`** - PBL-47 `error logging posts to frontError when flag enabled`; PBL-48 `error logging does not post when flag disabled`; PBL-49 `frontError requests never escape to real cloudbeds.com: every one is answered locally`.

**`tests/stage/pbl-stage.spec.ts`** - PBL-11 `loads the payment page for the link`; PBL-26 `card success reaches /completed or the 3DS pending page`; PBL-32 `declined card shows the declined message`.

### 7c. MFD card entry

**`tests/tokenization/load-config.spec.ts`** - MFD-01 `mounts with tokenex gateway - form renders and onLoadEnd fires`; MFD-02 `tokenex: on-load-end window event is dispatched`; MFD-03 `tokenex: TokenEx script requested from test URL when mode is test`; MFD-04 `mounts with stripe gateway - Stripe Elements iframes appear`; MFD-05 `env=<local|dev|stage|prod|prod-us1|prod-us2> requests the gateway config from ...`; MFD-06 `localStorage overrides win over env`; MFD-07 `gateway config server error - renders FailedToLoad`; MFD-08 `tokenex auth key fails - fallback settings call is made`; MFD-09 `tokenex auth key fails and fallback fails - FailedToLoad`; MFD-10 `__debug_mode prints version banner`; MFD-14 `onAuthExpired fires on 401 from gateway config call`; MFD-51 `lang: es renders the Spanish card field labels; a missing key falls back to English`; MFD-52 `custom labels override defaults`; MFD-53 `theme changes computed styles on card number wrapper`.

**`tests/tokenization/fields-validation.spec.ts`** - MFD-21 `required fields show requiredField error on validate when empty`, `required fields clear error on input`; MFD-22 `cardBrands restricts brands - out-of-list brand shows unsupportedCardType`; MFD-23 `cardBrands - in-list brand shows brand icon`; MFD-24 `expiry past date validation`, `expiry invalid month validation`; MFD-25 `expiry MM / YY formatting`; MFD-26 `CVV optional when requireCvv is false from gateway config`, `CVV required when requireCvv from gateway config`; MFD-27 `billing fields - country select drives state/zip requirements`; MFD-28 `defaultValues prefill fields`; MFD-29 `validateOnBlur true - validates on blur`, `validateOnBlur false - does not validate on blur`; MFD-54 (skipped) `canEditGuest false makes contact fields read-only`.

**`tests/tokenization/imperative-api.spec.ts`** - MFD-07 (second test) `onError fires on gateway config fetch failure`; MFD-31 `validate resolves { valid: true } when all fields good`, `validate resolves { valid: false, errors } when fields invalid`; MFD-32 `onValidate receives same result as validate`; MFD-33 `submit triggers tokenize and onTokenize receives correct shape`; MFD-34 `onTokenize payload shape matches CardForm.vue expectations`; MFD-35 `submit before validate on invalid form does not tokenize`; MFD-36 `mount twice on same element does not double-render`; MFD-37 `isMounted reflects state`; MFD-38 `onChange fires per field edit`; MFD-39 `onError fires on TokenEx error event`; MFD-55 (skipped) `stripe path: submit calls createPaymentMethod and receives pm_/tok_ id`.

**`tests/tokenization/card-reader.spec.ts`** - MFD-41 `ISO 7813 track 1 Visa swipe fills cardholder name and expiry`; MFD-42 `Mastercard swipe fills name correctly`; MFD-43 `multi-word name swipe`; MFD-44 `card reader sets card number through setPAN on shim`; MFD-45 `card reader focuses secure input after 700ms delay`; MFD-46 `card reader page did not scroll`; MFD-47 `garbage partial swipe leaves fields untouched`; MFD-48 `paste of track string fills fields`, `paste of plain text does not fill fields`.

**`tests/tokenization/a11y.spec.ts`** - MFD-49 `axe scan on mounted form with default theme - no serious/critical`, `axe scan with legacy theme`; MFD-50 `keyboard tab order across all visible fields`.

**`tests/tokenization/smoke.spec.ts`** - MFD-11 `React harness mounts and onLoadEnd fires`.

**`tests/stage/tokenization-stage.spec.ts`** - MFD-12 `loads with the real TokenEx test iframe (not the shim)`; MFD-30 `validate() resolves valid for a filled form`; MFD-40 `submit() tokenizes through TokenEx and onTokenize receives a token`.

**`packages/payment-tokenization/src/hooks/__tests__/useGateway.spec.ts`**, describe `[CRITICAL] useGateway` > `auth expiry (401)` - MFD-13 `calls onAuthExpired once and sets the load error on a 401`; MFD-15 `does not call onAuthExpired for a non-401 failure`; MFD-16 `invokes the latest onAuthExpired, not the one captured when the request started`; MFD-17 `ignores a 401 from a request superseded by new gateway inputs`; MFD-18 `a fresh apiToken retries after a 401 has already set the error`; MFD-19 `does not retry the same credentials after a failure`; MFD-20 `still sets the load error when onAuthExpired throws`.

### 7d. Where each suite runs

| Suite | Trigger |
| --- | --- |
| Tier 1 Playwright (booking engine, Pay by Link, MFD card entry) | The `E2E tests` job on every push or pull request to the main branch |
| Jest in each package | The `Run tests` jobs on every push or pull request. Note: the card component's job runs only its tests marked critical, 205 of 989. The session-expiry tests are inside that set. |
| Tier 2 staging Playwright | The `E2E staging tests` workflow, started by hand, with a real payment link and a staging token |
