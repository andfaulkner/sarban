# WCAG (PAYM-16872) — Consolidated Manual Test Plan

One plan for the whole epic. Everything below is current as of **2026-07-22**.
Rule: tickets close only after a human-witnessed pass — record results, then move
tickets to **In Review** (never straight to Done).

## Where things stand

| Ticket | Finding | Fix vehicle | Status | Test now on |
|---|---|---|---|---|
| [PAYM-16873](https://cloudbeds.atlassian.net/browse/PAYM-16873) | Field-specific error messages | SDK [#464](https://github.com/cloudbeds/payment-sdk-workspaces/pull/464) MERGED → SDK 5.9.3 | In Review | **PBL staging** |
| [PAYM-16874](https://cloudbeds.atlassian.net/browse/PAYM-16874) | Required-fields note + asterisk | SDK #464 + theme PRs (BE/GX) | In Review | **PBL staging** (note); asterisk color after theme PRs deploy |
| [PAYM-16875](https://cloudbeds.atlassian.net/browse/PAYM-16875) | Form grouping (role=form, fieldset) | SDK #464 | In Review | **PBL staging** |
| [PAYM-16876](https://cloudbeds.atlassian.net/browse/PAYM-16876) | Learn More keyboard operable | BE [#1579](https://github.com/cloudbeds/bookingengine-front/pull/1579) (BENG-4058) MERGED, deployed | In Review | **BE staging** |
| [PAYM-16877](https://cloudbeds.atlassian.net/browse/PAYM-16877) | Descriptive Learn More text | BE #1579, deployed | In Review | **BE staging** |
| [PAYM-16878](https://cloudbeds.atlassian.net/browse/PAYM-16878) | Learn More aria-haspopup/dialog | BE [#1594](https://github.com/cloudbeds/bookingengine-front/pull/1594) MERGED — **not yet on staging** (needs BE tag > v1.14.1) | In Review | after next BE release |
| [PAYM-16879](https://cloudbeds.atlassian.net/browse/PAYM-16879) | Distinct Learn More labels | BE #1579, deployed | In Review | **BE staging** |
| [PAYM-16880](https://cloudbeds.atlassian.net/browse/PAYM-16880) | Radio focused twice | SDK #464 | In Review | **PBL staging** |
| [PAYM-17076](https://cloudbeds.atlassian.net/browse/PAYM-17076) | PBL: focus ring lost tabbing out of card iframe | SDK [#466](https://github.com/cloudbeds/payment-sdk-workspaces/pull/466) OPEN | In Review | local demo (branch) |
| [PAYM-17094](https://cloudbeds.atlassian.net/browse/PAYM-17094) | Field border contrast ≥3:1 | SDK [#467](https://github.com/cloudbeds/payment-sdk-workspaces/pull/467) OPEN + BE [#1608](https://github.com/cloudbeds/bookingengine-front/pull/1608) OPEN | In Review | **local demo** |
| [PAYM-17095](https://cloudbeds.atlassian.net/browse/PAYM-17095) | autocomplete attributes | SDK #467 | In Review | **local demo** |
| [PAYM-17096](https://cloudbeds.atlassian.net/browse/PAYM-17096) | Country "Select a country" placeholder | SDK #467 + BE #1608 (label) | In Review | **local demo** |
| [PAYM-17097](https://cloudbeds.atlassian.net/browse/PAYM-17097) | Focus first invalid field on submit | SDK #467 | In Review | **local demo** |
| [PAYM-17098](https://cloudbeds.atlassian.net/browse/PAYM-17098) | aria-hidden Stripe input focusable | Upstream (Stripe) — no code; verdict + audit item #57 documented on ticket | In Refinement | N/A |

Audit items with no own ticket: **#57** upstream-only (documented on PAYM-17098), **#58** fixed by BENG-4171 + invalid-label commits in #467/BE theme PR, **#62** = PAYM-16874. Coverage map posted on [PAYM-16872](https://cloudbeds.atlassian.net/browse/PAYM-16872).

## PRs

**To review (open):**
- SDK/CTC Moradainn fixes: https://github.com/cloudbeds/payment-sdk-workspaces/pull/467 (CI green)
- SDK focus-visible (17076): https://github.com/cloudbeds/payment-sdk-workspaces/pull/466 (CI green)
- BE SDK 5.9.3 bump: https://github.com/cloudbeds/bookingengine-front/pull/1606 (CI green)
- BE Moradainn fixes: https://github.com/cloudbeds/bookingengine-front/pull/1608 (CI green)
- BE payment theme (asterisk + invalid label): https://github.com/cloudbeds/bookingengine-front/pull/1613
- GX payment theme (asterisk): https://github.com/cloudbeds/gx-whistle-guest/pull/868

**Already merged (context):** SDK [#464](https://github.com/cloudbeds/payment-sdk-workspaces/pull/464) (→ payment-sdk 5.9.3 / payment-tokenization 3.8.2, published 07-16) · BE [#1594](https://github.com/cloudbeds/bookingengine-front/pull/1594) · BE [#1607](https://github.com/cloudbeds/bookingengine-front/pull/1607) (BENG-4171) · BE [#1579](https://github.com/cloudbeds/bookingengine-front/pull/1579) (BENG-4058) · [mfd-common#3201](https://github.com/cloudbeds/mfd-common/pull/3201) · [mfd-payments#625](https://github.com/cloudbeds/mfd-payments/pull/625)

## Environments

| Surface | URL / how | Has today |
|---|---|---|
| **BE staging** | https://hotels.cloudbeds-stage.com/en/reservation/QuHmMz (property 177070; pick dates → add "Deluxe Queen" → sidebar appears) | v1.14.1 (07-14): BENG-4058 Learn More fixes. **Not yet:** #1594, #1607, SDK 5.9.3 |
| **PBL staging** | Create link: `./cb create-pbl --property-id 923344 --reservation-room-id 40947861 --amount 55 --email john.doe@example.com` → opens `https://pay-by-link.cloudbeds-stage.com/#/payment/…` | SDK 5.9.3 (deployed 07-16): all #464 fixes |
| **Local SDK demo** | `cd repos/payment-sdk-workspaces && git checkout feat/PAYM-16872-moradainn-a11y-fixes && npm i && npm run dev:payment-element-webcomponent` → https://localhost:3001 (accept cert). Enable billing fields: in `packages/payment-element-webcomponent/demo/src/mock-settings.json` set `billing_address_fields` to the mandatory block (see [Moradainn guide §1](paym-16872-moradainn-items-59-64-manual-verification.md)); revert after | #467 fixes (17094–97, #58 label) |
| **Screen readers** | NVDA (Win/Chrome) now; VoiceOver (iOS Safari) on staging **after** deploy | — |

## Tests

### A. BE staging — Learn More group (16876 / 16877 / 16879) — ~15 min, do now
Open https://hotels.cloudbeds-stage.com/en/reservation/QuHmMz, add a room, find **"Learn more"** beside the lock icon in the sidebar.
1. Keyboard: Tab to it — visible focus ring; Enter AND Space open the dialog; Esc closes (16876).
2. Its accessible name is "Learn more about secure payment", not bare "Learn more" (inspect `aria-label`) (16877).
3. If the page shows property "Read more" links too, each has a distinct label (`read-more-about-property`, `read-more-terms-and-conditions`) (16879). Note: property 177070 has no description/T&C data — use a property that shows both, or verify labels in DOM only.
4. NVDA: announcement includes the descriptive label. Record announcements.
5. 16878 (`aria-haspopup="dialog"` on the trigger): **skip until next BE release** — merged but not deployed. Currently expect it absent.

### B. PBL staging — SDK form fixes (16873 / 16874 / 16875 / 16880) — ~20 min, do now
Create a PBL (command above), open it.
1. Empty-submit: each required field shows a **field-specific** message ("Enter your first name", not generic) (16873).
2. "\* Required fields" note visible above the form; required labels carry asterisks (16874).
3. DevTools: form container has `role="form"` + accessible name; billing block grouped (fieldset/legend or ARIA group) (16875).
4. With ≥2 payment methods: Tab through method radios — each radio receives focus exactly **once** (16880).
5. NVDA: empty-submit errors are announced; radios announced once.

### C. Local SDK demo — Moradainn fixes (17094–17097) — ~20 min
Setup per Environments table. All checks scripted in detail in the [Moradainn guide §3](paym-16872-moradainn-items-59-64-manual-verification.md); short form:
1. 17094: any field container computes `border-color: rgb(119,130,149)` (#778295 = 3.88:1).
2. 17095: console `[...document.querySelectorAll('input[name],select[name]')].map(el => el.name+' → '+el.getAttribute('autocomplete'))` — tokens per the guide's table (given-name … postal-code).
3. 17096: Country dropdown shows **"Select a country"**; empty selection still fails validation.
4. 17097: empty submit → focus lands on First Name; only Postal Code invalid → focus lands there; only card fields empty → focus enters Stripe iframe.
5. **#58 residual (new)**: make a field invalid → its **label** turns `rgb(182,65,73)` (#B64149, 5.47:1), not `rgb(243,86,93)`.
6. NVDA: focus move announces label + "invalid" + error text.

### D. Local demo/PBL branch — 17076
On the #466 branch (`fix/PAYM-17076-focus-visible-iframe-tab-out`) demo: Tab into the card number iframe, keep tabbing out — the next focused element (expiry/CVC/next field) shows a **visible focus ring** immediately.

### E. Post-merge/release pass — staging (final gate, incl. all VoiceOver checks)
After the release path below completes, on `https://hotels.cloudbeds-stage.com/en/reservation/{code}/payment-processor` for a **Stripe** property (create the reservation in the MFD UI — the create-reservation script is broken):
1. Re-run C.1–C.6 on the real page (also witnesses BE-owned slices: Spanish `/es/` shows "Seleccione un país"; card-iframe field borders #778295).
2. Re-run A with 16878: trigger now has `aria-haspopup="dialog"`.
3. Asterisk color = `rgb(182,65,73)` on BE (§17a theme PR) — and on GX Whistle guest checkout.
4. Full VoiceOver (iOS Safari) pass over A–C checks.
5. axe DevTools scan of the payment page — no contrast/label findings on the form.
6. MFD spot-check (payment-tokenization consumers): folio Add Payment + Add Credit Cards drawers, mfd-payments Import Cards — forms render, no regressions.
7. Verify deploy landed: `curl -s https://static1.cloudbeds-stage.com/booking-engine/latest/remote-entries.json | head -c 200` shows the new tag.

## Release path (after PR reviews)

1. Merge SDK PRs [#467](https://github.com/cloudbeds/payment-sdk-workspaces/pull/467) and [#466](https://github.com/cloudbeds/payment-sdk-workspaces/pull/466).
2. Publish releases (manual `workflow_dispatch` in payment-sdk-workspaces): `cascade.ptok-to-pbl.yml` with patch increments → publishes **payment-tokenization 3.8.3** + **payment-sdk 5.9.4** and deploys PBL staging.
3. Bump consumers to the new versions (each needs its own PR + review):
   - bookingengine-front → `@cloudbeds/payment-sdk` ^5.9.4 (also merge [#1606](https://github.com/cloudbeds/bookingengine-front/pull/1606), [#1608](https://github.com/cloudbeds/bookingengine-front/pull/1608), and the BE theme PR first)
   - mfd-common + mfd-payments → `@cloudbeds/payment-tokenization` ^3.8.3
   - gx-whistle-guest → `@cloudbeds/payment-sdk` ^5.9.4 (also merge [#868](https://github.com/cloudbeds/gx-whistle-guest/pull/868); its PRs base off `staging`, not main)
4. Release the frontends: BE — draft a `v1.15.x` GitHub Release/tag (tag-triggered deploy; carries #1594 + #1607 + everything above). mfd-common / mfd-payments / GX — their normal release trains.
5. Run Test E. Then human decisions: PAYM-17098 Stripe support case (include audit item #57; record case ID on ticket); ask the BE Crowdin owner to prioritize the 3 Learn More aria-label keys (31 locales pending — auto-heals otherwise); Nebula follow-up ticket for the non-compliant default input-border token.
