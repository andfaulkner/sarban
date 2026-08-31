# PAYM-16506 - Production Test Plan (Stripe Payment Element in Booking Engine)

**Investigated:** 2026-08-25 | **Read-only** - no LaunchDarkly flags were modified.
**Companion doc:** [paym-16506-spe-beng-test-results.md](paym-16506-spe-beng-test-results.md) (staging results)

---

## TL;DR

Three things changed the shape of this task:

1. **The BENG-side flag no longer gates anything.** Commit `b19fa77b` (2026-07-15, BENG-4169)
   replaced `enableStripePaymentElement={enableStripePaymentElementBENG}` with a hardcoded
   `={true}`. It shipped in `v1.17.0` and prod-ga has been on `v1.17.4` since 2026-08-18.
   **Confirmed in the deployed production bundle** - the prop ships as `enableStripePaymentElement:!0`
   and the flag key appears in none of the 38 prod chunks (§5a).
2. **The SDK flag already has prod targeting** - 3 individual properties plus a 118-property
   segment - and it is actively evaluated in prod (last request 2026-08-25T07:47Z).
3. Therefore **SPE has been rendering in the production booking engine since 2026-08-13**
   for roughly 121 properties. There is no pilot to enable; there is a live state to verify.

**No LaunchDarkly change is required to start prod testing.** Properties `170727`, `828` and
`192799` already resolve `true` on both payment flags today.

---

## 1. Flag state in production

### `feature.booking-engine.enable-stripe-payment-element-beng` (project `booking-engine`)

| Environment | `on` | Targets / rules | Fallthrough | Notes |
|---|---|---|---|---|
| `production` | true | none | `true` (variation 0) | Client-side SDK availability **ON** (ticket AC-1 satisfied) |
| `stage-ga` | true | none | `true` | |
| `dev-ga` | false | none | - | |
| `test` | false | none | - | |

**This flag is dead code.** No source file in `bookingengine-front` reads it on `origin/main`:

```
$ git grep -n -i "enableStripePaymentElement" origin/main
origin/main:src/view-layer/components/Payment/PaymentComponent.tsx:249:  enableStripePaymentElement={true}
```

The same is true of the artifact currently served in production - see §5a for the bundle-level
proof. Its prod value is irrelevant to rendering. Ticket AC-1 ("Available on client-side SDKs" ON)
is technically met, but it no longer matters.

### `feature.payment-processing.enable-stripe-payment-element` (project `default`)

`prod-ga` - **ON**, status `active`, last requested `2026-08-25T07:47:47Z`:

| Kind | Value | Serves |
|---|---|---|
| Individual target | `property:170727`, `property:192799`, `property:828` | **Enabled** |
| Individual target | `property:320365` | **Disabled** (explicit opt-out) |
| Rule "Pilot V1" | segment `pilot-pmt-methods-expansion-v1` (**118 properties**) | **Enabled** |
| Fallthrough | - | **Disabled** |

`stage-ga` - ON, 11 individual targets, fallthrough Disabled.

### `feature.payment-operations.use-new-payment-method-for-property-str` (project `default`)

Third flag, not mentioned in the ticket, but it controls whether the new APMs are offered on the
property at all. `prod-ga` - ON:

| Kind | Value | Serves |
|---|---|---|
| Individual target | `property:170727`, `property:828` | `All New PMs` (`cb_klarna&cb_ideal&cb_mb_way&cb_cash_app_pay`) |
| Rule "Pilot v1" | segment `pilot-pmt-methods-expansion-v1` | `All New PMs` |
| Fallthrough | - | `Disabled` |

`192799` is inside the segment, so it also gets `All New PMs`.

### There is no `prod-us1` or `prod-us2` LaunchDarkly environment

Only two LD projects exist (`booking-engine`, `default`), and neither has per-island prod envs:

- `default`: `dev-ga`, `stage-ga`, `prod-ga`, `qa`, `offline` (plus ephemeral `env-*` sandboxes)
- `booking-engine`: `dev-ga`, `stage-ga`, `test`, `production`

BENG picks its client ID purely by environment, not island (`src/config/index.ts:70-76`):
prod maps to `6622cd9d6be9690f3ebae4e4` (`booking-engine/production`), everything else to
`6622ce48f758a10f98ea6c92` (`booking-engine/stage-ga`).

**Consequence:** the rollout cannot be staged per island. `hotels`, `us1` and `us2` all read the
same LD environment. Scoping has to be per property.

---

## 2. The stage cohort does not transfer to prod

The task assumed the stage-targeted properties are prod pilot candidates. They are not - every
stage-targeted ID is a stage-only test property and does not exist in prod:

| Stage ID | Name | Cluster |
|---|---|---|
| 177070 | Home sweet home | hotels |
| 20714336047283 | Taco House Mexico CBPay-Stripe us2-stage | us2 |
| 196977 | Spanish Onboarding Plaza | hotels |
| 335459 | Alona TEST Onboarding US | hotels |
| 3325886182199318 | Quon Bruce | us2 |
| 3265199139192902 | one-to-one Account | us2 |
| 323858, 1668653, 337106, 26835464560839, 26862266028221 | not in the property registry | - |

Prod candidates had to be identified from the prod flag targeting itself, which is what section 3
does.

---

## 3. Prod candidate properties

Gateway, Stripe mode and country verified live against the unauthenticated prod
payments-configuration endpoint (see §6 for the command).

| ID | Name | Gateway | Stripe mode | Country | `payment_method` | SPE flag | New-PMs flag | Agent allowlist |
|---|---|---|---|---|---|---|---|---|
| **170727** | Lviv Hotel [Test] CB Payments | StripePlatform (CBPay) + PayPal | **TEST** | US | `card`, `pay_pal` | Enabled (individual) | `All New PMs` | ✅ yes |
| **192799** | Cloudbeds Payments [DEMO] (Live Payments CBPay stripe) | StripePlatform (CBPay) + PayPal | **LIVE** | US | `card`, `pay_pal` | Enabled (individual + segment) | `All New PMs` (segment) | ✅ yes |
| **828** | Cloudbeds internal payments test property | StripePlatform (CBPay) + PayPal | **TEST** | US | `pay_pal`, `card` | Enabled (individual) | `All New PMs` | ❌ no |
| 310674 | Margarida da praça | StripePlatform (CBPay) | LIVE | PT | `card` | Enabled (segment) | `All New PMs` | ❌ no |
| 320365 | live customer property | - | - | - | - | **Explicitly Disabled** | - | ❌ no |

Notes:

- `170727` and `192799` are on the vendored production allowlist that `cb:ui-verify` enforces
  (`cloudbeds/ai-agents` → `plugins/cb/hooks/prod-allowed-properties.txt`), classified `test` and
  `demo` respectively. `828` is not in the automation-hub property registry at all, despite being
  used routinely by the payments team for prod testing.
- `170727` and `828` run Stripe in **TEST mode on production** - real prod environment, no real
  money. That is exactly what you want for a first pass.
- `192799` runs Stripe in **LIVE mode** on a Cloudbeds-owned Stripe connected account
  (`acct_1HhbMCIlnblMOIKc`, statement descriptor `CB TEST ACCOUNT1`, charges and payouts enabled).
  Real money moves. Refundable, but treat it accordingly.
- `320365` is deliberately opted out on the SPE flag. Leave it alone.

---

## 4. Cash App Pay - where it actually comes from

**Cash App Pay is not driven by the MFD `payment_method` list.** Stage property `177070`, where
Cash App Pay rendered in the accordion during the 2026-08-24 staging test, returns only
`card` + `pay_pal` from payments-configuration - the same as all three prod candidates. So the
absence of `cash_app_pay` in that list says nothing.

Cash App Pay is supplied by **Stripe's Payment Method Configuration (PMC)**, which the SDK passes
into `<Elements>`:

```
PaymentElement.tsx:218  paymentMethodConfiguration = getStripePaymentMethodConfiguration(settings.processors)
ProcessorProvider.tsx:40  → findStripeProcessor(processors)?.stripe?.paymentMethodConfiguration
```

Production live PMC, set by [CAB-5235](https://cloudbeds.atlassian.net/browse/CAB-5235) on
2026-03-19: `pmc_1TCRtZCkb5UaC5yLsP8s2YvO` (rollback: `pmc_1NAylZCkb5UaC5yLWGjL3KXg`), stored in
SSM at:

```
/mfd/prod/payments/StripePlatform/live/us/payment_method_configurations
/mfd/prod-us1/payments/StripePlatform/live/us/payment_method_configurations
/mfd/prod-us2/payments/StripePlatform/live/us/payment_method_configurations
```

Eligibility for the method to actually appear (from the pilot enablement doc):

| Requirement | Value |
|---|---|
| MFD currency | **USD** |
| Property country | **United States** |
| Guest country | **United States** (US territories excluded) |
| Gateway | Cloudbeds Payments (Stripe) |

**⚠ Open risk:** CAB-5235 changed only the `**/live/us/**` SSM keys. `170727` and `828` run Stripe
in **TEST** mode, so they resolve the `/test/us/` PMC, which was not part of that change and has
not been verified to include `cash_app_pay`. This is the single most likely reason Cash App Pay
would fail to appear on the low-risk candidates. `192799` (LIVE mode) is the only candidate that
provably resolves the CAB-5235 PMC.

This matches the April 2026 payments-devs thread where Klarna failed to appear on `828` and
`170727` despite everything looking correct in MFD/PCS/Stripe.

---

## 5. Recommended prod test plan

No LaunchDarkly changes are needed for steps 0-2. All three properties already resolve `true`.

### Step 0 - Confirm what is already live (do this first)

**Property `170727` - Lviv Hotel [Test] CB Payments** (Stripe TEST mode, US, on the agent
allowlist). Zero financial risk.

Goal: confirm SPE renders in the prod booking engine and capture whether Cash App Pay appears.

1. Open the property's booking engine on `hotels.cloudbeds.com`, select dates with a deposit
   amount **> 0** (`amount > 0` is part of the render gate), reach the payment step.
2. Check the same six visual markers used in the staging test: accordion vs flat form, Stripe
   badge, Stripe-hosted iframes, `CVC` vs `CVV`, `1234 1234 1234 1234` vs `0000 0000 0000 0000`
   placeholder, Cash App Pay row present or absent.
3. Confirm no `IntegrationError` in the console (AC-3 / AC-6).
4. Read back the effective PMC from the page:
   ```js
   // on the BENG payment step
   performance.getEntriesByType('resource')
     .filter(r => r.name.includes('PaymentElement/v2/settings'))
   // or inspect the Stripe Elements options in the React tree
   ```

**Expected:** SPE renders (AC-4). Cash App Pay is **uncertain** because of the TEST-mode PMC gap
in §4. If it is missing, that is the PMC, not the BENG integration.

### Step 1 - Cash App Pay verification

**Property `192799` - Cloudbeds Payments [DEMO]** (Stripe **LIVE** mode, US, on the agent
allowlist). This is the only candidate that resolves the CAB-5235 production PMC.

1. Set property currency to **USD** if it is not already (required for Cash App Pay).
2. Book from a US IP / US guest address.
3. Verify Cash App Pay appears in the PE accordion (AC-5).
4. If you complete a payment, use the smallest possible amount and **refund immediately** - this
   is a live Stripe account.

### Step 2 - Backup

**Property `828`** - same profile as `170727` (US, Stripe TEST mode, individually targeted on both
flags). Use only if `170727` is unusable. Note it is not on the `cb:ui-verify` prod allowlist, so
agent-driven navigation will be blocked; drive it manually. Consider adding it to the allowlist via
PR to `cloudbeds/ai-agents` if it is going to be used regularly.

### Step 3 - Decide on the existing 118-property exposure

This is the real decision, and it is a product call rather than a testing one.

Since `v1.17.0` reached prod-ga on 2026-08-13, every property matched by the SPE flag has been
getting the Stripe Payment Element in the booking engine - roughly 121 properties, including live
Portuguese and Dutch customer properties from the Payment Methods Expansion v1 cohort. The pilot
enablement doc still describes the cohort as **"Supported on Pay by Link only (at pilot launch)"**,
so the booking engine surface expanded without the pilot documentation or comms catching up.

Options, in order of preference:

1. **Accept and document.** Verify steps 0-2, confirm no error-rate regression in the booking
   engine for the pilot cohort, then update the pilot enablement doc to say BENG is in scope.
   Cheapest, and it reflects what is already true.
2. **Narrow the blast radius.** Move the "Pilot V1" segment rule off the SPE flag and replace it
   with a smaller explicit target list until step 0-2 pass. This also turns SPE off for those
   properties on **Pay by Link**, which is the pilot's primary surface - probably unacceptable.
3. **Restore a BENG-side gate.** See blocker B1.

**Recommendation: option 1**, contingent on step 0 passing. Option 2 breaks PBL, and option 3 costs
a BENG release for a flag the team deliberately removed six weeks ago.

### Rollout order summary

| Order | Property | Env | Island | Risk | Purpose |
|---|---|---|---|---|---|
| 1 | 170727 | prod-ga | hotels | none (Stripe TEST) | SPE renders in prod BENG (AC-4, AC-6) |
| 2 | 192799 | prod-ga | hotels | low (live, refundable) | Cash App Pay in accordion (AC-5) |
| 3 | 828 | prod-ga | us1 | none (Stripe TEST) | Backup for 1 |
| 4 | existing 118-property segment | prod-ga | all | already live | Monitor, then document |

---

## 5a. Verified against the deployed production bundle

Everything in §1 was confirmed against the artifact actually being served to guests, not just
source and deployment metadata.

Prod BENG entry point, read from a live page (`hotels.cloudbeds.com/en/reservation/W4KTPI/`):

```
https://static2.cloudbeds.com/booking-engine/latest/static/js/main.js
```

All **38** JS chunks listed in
`https://static2.cloudbeds.com/booking-engine/latest/asset-manifest.json` were downloaded and
scanned.

**Finding 1 - the prop is hardcoded `true` in the shipped bundle.** Both call sites that hand the
prop to the SDK carry the literal:

```
chunks/cb-payment-processor.chunk.js:  enableStripePaymentElement:!0
chunks/property.chunk.js:              enableStripePaymentElement:!0
chunks/vendors-cloudbeds-payment-sdk.chunk.js:  enableStripePaymentElement:s   (the SDK's own destructured prop)
```

`!0` is the minifier's `true`. There is no flag read at either site.

**Finding 2 - the BENG flag key is absent from every prod chunk.**

```
$ grep -l "enable-stripe-payment-element-beng" chunks/*
NONE
```

Control test, so that absence means something: the prod build does ship BENG flag-key literals -
**52** of them, in
`default-src_data-layer_models_AssociationInfo_ts-src_data-layer_models_CartTotals_ts-src_data-998164.chunk.js`,
including six payment-related keys:

```
feature.booking-engine.inline-non-tokenizable-payments
feature.booking-engine.show-payment-in-progress-modal
feature.booking-engine.show-terms-and-conditions-before-payment
feature.booking-engine.use-external-payment-immersive-experience
feature.booking-engine.use-external-payment-modal
feature.booking-engine.use-external-payment-popup
```

`enable-stripe-payment-element-beng` is not among them, and not anywhere else in the build.

**Finding 3 - the SDK-side gate is live in prod.** The deployed SDK vendor chunk does contain the
flag key it evaluates:

```
$ grep -o "feature\.payment-processing\.[a-z0-9.-]*" chunks/vendors-cloudbeds-payment-sdk.chunk.js | sort -u
feature.payment-processing.allow-cobadged-cards
feature.payment-processing.enable-stripe-payment-element     <-- the only remaining gate
feature.payment-processing.pay-by-link-front-error-logging
feature.payment-processing.use-v3-pay-api-in-pbl
```

**Conclusion:** in production today, SPE rendering is gated solely by
`feature.payment-processing.enable-stripe-payment-element` (plus `paymentMethodConfiguration`
being present and `amount > 0`). This is now confirmed at the artifact level, and it corroborates
the deployment record:

```
$ gh api repos/cloudbeds/bookingengine-front/deployments \
    -q '.[] | select(.environment=="prod-ga") | "\(.created_at)\t\(.ref)"'
2026-08-18T15:30:19Z  v1.17.4     <- current
2026-08-13T19:00:03Z  v1.17.0     <- first release containing b19fa77b
```

Reproduce:

```bash
curl -s https://static2.cloudbeds.com/booking-engine/latest/asset-manifest.json \
  | python3 -c "import json,sys; print('\n'.join(sorted({v.lstrip('./') for k,v in json.load(sys.stdin)['files'].items() if k.endswith('.js')})))" \
  > chunks.txt
while read -r p; do curl -s "https://static2.cloudbeds.com/booking-engine/latest/$p" -o "chunks/$(basename "$p")"; done < chunks.txt
grep -l "enable-stripe-payment-element-beng" chunks/*   # expect: no match
grep -o "enableStripePaymentElement:[^,}]*" chunks/*    # expect: :!0 at BENG call sites
```

---

## 6. Blockers and open items

### B1 - There is no booking-engine kill switch any more

`feature.booking-engine.enable-stripe-payment-element-beng` was the documented kill switch; the
code comment removed by `b19fa77b` said so explicitly:

```
// Kill switch (enabled at 100%): lets us disable the Stripe Payment Element
// via LaunchDarkly without a deploy if needed.
```

The only remaining runtime gate in prod is:

```
PaymentElement.tsx:641  paymentMethodConfiguration && amount > 0
                        && isStripePaymentElementFlagEnabled && enableStripePaymentElement
```

with `enableStripePaymentElement` hardcoded `true`. Turning off
`feature.payment-processing.enable-stripe-payment-element` in `prod-ga` is the only lever, and it
**also disables SPE on Pay by Link**, which is the pilot's main surface. A BENG-only kill switch
requires a new `bookingengine-front` release that restores the flag read.

Worth raising with the BENG team before step 3 is decided.

### B2 - Could not enumerate the full 118-property segment

`pilot-pmt-methods-expansion-v1` in `prod-ga` reports 118 included properties. The LD MCP
`get-segment` tool truncates the list at 10 (`"...108 more"`), there is no LD API token in
`.env`, and the Chrome profile PinchTab drives is not signed in to LaunchDarkly.

The 10 visible members: `168074186604736`, `168074236264627`, `168074238808307`,
`168140841181312`, `168140842336384`, `310674`, `192799`, `201640192647360`, `87267421294741`,
`77327954133120`.

The original 13-property cohort is documented in
`cloudbeds-product/product-planning` →
`projects/PAYM-payment-methods-expansion/snowflake-queries/top-500-pbl-expansion-candidates.sql`
(Portugal + Netherlands). The cohort was expanded by ~100 properties on 2026-06-25 under an
**opt-out** model.

To get the full list, open the segment in the LD UI:
<https://app.launchdarkly.com/default/prod-ga/segments/pilot-pmt-methods-expansion-v1/targeting>

### B3 - AWS SSO token expired, so DB and SSM checks could not run

`aws sts get-caller-identity --profile cb-prod` returns
`Token has expired and refresh failed`. That blocked:

- confirming the current `/test/us/` and `/live/us/` PMC values in SSM (§4 risk)
- reading `a_htl_additional_payment_methods` rows for the candidate properties

To unblock, with VPN connected:

```bash
aws sso login --profile cb-prod

# Current PMC values (this is what decides whether Cash App Pay can appear)
aws ssm get-parameter --profile cb-prod --with-decryption \
  --name /mfd/prod/payments/StripePlatform/live/us/payment_method_configurations
aws ssm get-parameter --profile cb-prod --with-decryption \
  --name /mfd/prod/payments/StripePlatform/test/us/payment_method_configurations

# Property-side Cash App Pay rows
~/.claude/plugins/marketplaces/cloudbeds-ai-agents/plugins/cb/skills/db-connect/scripts/cb-db-connect.sh \
  mfd prod main -e "
    SELECT p.property_id, apm.key_value, hapm.is_active
    FROM a_htl_additional_payment_methods hapm
    JOIN additional_payment_methods apm ON apm.id = hapm.additional_payment_id
    JOIN (SELECT 170727 AS property_id UNION SELECT 828 UNION SELECT 192799) p
      ON p.property_id = hapm.property_id
    WHERE apm.key_value = 'cash_app_pay' LIMIT 10;"
```

### ~~B4 - No browser confirmation of the deployed prod bundle~~ - RESOLVED 2026-08-25

Confirmed directly against the deployed production artifact. See §5a.

---

## 7. Commands used

```bash
# Prod payments configuration for a property (unauthenticated, read-only)
curl -s "https://api.cloudbeds.com/payments-configuration/v1.0/property?propertyId=170727" \
  -H "X-Property-Id: 170727" -H "Origin: https://hotels.cloudbeds.com" | jq '
    {processors: [.processor[] | {name, mode, status, businessCountry}],
     methods: [.payment_method[].name]}'

# Stage equivalent
curl -s "https://api.us1.cloudbeds-stage.com/payments-configuration/v1.0/property?propertyId=177070" \
  -H "X-Property-Id: 177070" -H "Origin: https://hotels.cloudbeds-stage.com"

# Property name / status registry
gh api repos/cloudbeds/automation-hub/contents/properties/index.json?ref=hub/properties \
  -q .content | base64 -d | jq '.properties[] | select(.id=="170727")'

# Agent-navigable prod properties
gh api repos/cloudbeds/ai-agents/contents/plugins/cb/hooks/prod-allowed-properties.txt \
  -q .content | base64 -d
```

---

## 8. References

- Jira: [PAYM-16506](https://cloudbeds.atlassian.net/browse/PAYM-16506) (Staging)
- Jira: [CAB-5235](https://cloudbeds.atlassian.net/browse/CAB-5235) - Change Default PMC for PROD
- Confluence: [Guide: how to introduce a new Payment Method based on Stripe Payment Element](https://cloudbeds.atlassian.net/wiki/spaces/PAYM/pages/4397006851/Guide+how+to+introduce+a+new+Payment+Method+based+on+Stripe+Payment+Element)
- Confluence: [RCA 2026-03-13 Stripe PMC/SDK Conflict](https://cloudbeds.atlassian.net/wiki/spaces/PAYM/pages/4523589708/RCA+2026-03-13+Stripe+PMC+SDK+Conflict+Card+Processing+Failure)
- Pilot doc: `cloudbeds-product/product-planning` → `projects/PAYM-payment-methods-expansion/research/pilot-enablement-doc-2026-05.md`
- LD segment: [pilot-pmt-methods-expansion-v1 (prod-ga)](https://app.launchdarkly.com/default/prod-ga/segments/pilot-pmt-methods-expansion-v1/targeting)
- LD flag: [enable-stripe-payment-element (prod-ga)](https://app.launchdarkly.com/default/prod-ga/features/feature.payment-processing.enable-stripe-payment-element)
- LD flag: [enable-stripe-payment-element-beng (production)](https://app.launchdarkly.com/booking-engine/production/features/feature.booking-engine.enable-stripe-payment-element-beng)
- Code: `bookingengine-front` `src/view-layer/components/Payment/PaymentComponent.tsx:249`
- Code: `payment-sdk-workspaces` `packages/payment-sdk/src/components/payment-element/PaymentElement.tsx:641-644`
- Commit: `b19fa77b` refactor(BENG-4169): remove 5 payment feature flags and bake behavior
