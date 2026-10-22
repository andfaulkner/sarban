---
name: create-pbl
description: >
  Create a Pay By Link on a Cloudbeds staging property. Gathers property,
  reservation, amount, and email — then executes the PBL creation script.
  TRIGGER when: user wants to create a pay by link, PBL, payment link, or
  test a PBL flow on staging.
when_to_use: >
  create pay by link, create pbl, pay by link, payment link, test pbl,
  staging pbl, pbl wizard
argument-hint: "[--property-id ID] [--reservation-room-id ID] [--amount N] [--email E]  (or no args for wizard)"
allowed-tools: Bash, Read, Glob
---

# Create Pay By Link

Create a Pay By Link on a Cloudbeds staging property by running the CLI script.

## Parsing arguments

`$ARGUMENTS` may contain any combination of:

| Argument | Example | Required for CLI mode |
|----------|---------|----------------------|
| `--property-id ID` | `--property-id 177070` | Yes |
| `--reservation-room-id ID` | `--reservation-room-id 39191110` | Yes |
| `--amount NUMBER` | `--amount 50` | Yes |
| `--email EMAIL` | `--email guest@test.com` | Yes |
| `--auth-payment` | `--auth-payment` | No (default: charge) |
| `--expires-after DAYS` | `--expires-after 10` | No (default: 5) |
| `--description TEXT` | `--description "Test PBL"` | No |
| `--folio-id ID` | `--folio-id 123` | No |
| `--quick` | `--quick` | No — skip all prompts, auto-pick property/reservation/amount/email |
| `--env stage\|prod` / `--prod` | `--env prod` | No (default: stage) |
| `--options a,b,c` or `--options all` | `--options paypal,wallets` | No — implies `--quick`; cover these payment options |
| `--one-per-option` | `--one-per-option` | No — with `--options`: one PBL per option instead of a minimal cover |
| `--dry-run` | `--dry-run` | No — resolve everything, print the payload(s), don't create |
| `--json` | `--json` | No — print JSON instead of bare URL(s) |
| `--open` | `--open` | No — open the created PBL URL(s) in Chrome |

If `--quick` or `--options` is present, run in **quick mode** — no prompts, the
script picks everything itself. Otherwise, if ALL four required args
(`--property-id`, `--reservation-room-id`, `--amount`, `--email`) are present,
run in **CLI mode** (step 2). If none of the above, run in **wizard mode**
(step 1) — the wizard itself now offers a quick-stage / quick-prod / choose-options
shortcut as its first question.

### Payment option keys

`wallets`, `paypal`, `affirm`, `bank-transfer`, `oxxo`, `co-badged` (card is
always available on a PBL page, so it isn't a key). `all` expands to every key.

## Prerequisites

The user must have a Chrome window open and logged into staging (`hotels.cloudbeds-stage.com` or `us2.cloudbeds-stage.com`). The script executes API calls through the authenticated browser session.

macOS: Chrome > View > Developer > Allow JavaScript from Apple Events must be enabled.

## Step 1: Wizard mode (missing required args)

Tell the user to run the wizard directly in their terminal, passing through any args they did provide:

```
! ./cb create-pbl $ARGUMENTS
```

The `!` prefix runs the command in this session with full TTY support. The wizard walks through: property selection → reservation selection → amount → email → confirm → create.

## Step 2: CLI mode (all required args present)

Run the command directly:

```bash
node scripts/staging/create-pay-by-link.js $ARGUMENTS
```

## Quick mode (`--quick` / `--options`)

No prompts: the script picks a PBL-ready property, a reservation, an amount
(default 10), and an email (default a random guest) by itself.

```
! ./cb create-pbl --quick              # quick create on stage, prints the URL
! ./cb create-pbl --quick --prod       # quick create on prod
! ./cb create-pbl --options paypal,wallets   # cover two payment options
! ./cb create-pbl --options all --one-per-option   # one PBL per option
```

`./cb create-pbl-quick-stage` and `./cb create-pbl-quick-prod` are menu
shortcuts for `--quick --env stage` / `--quick --env prod`; any extra args
pass through.

Quick mode prints the created PBL URL on stdout (one line per PBL in
`--options` mode, tab-separated with the covered options); the human-readable
summary stays on stderr. Use `--json` for a machine-readable payload and
`--dry-run` to preview without creating anything.

## Helping the user find parameters

If the user knows the property but not the reservation room ID, look up PBL-enabled properties:

```bash
node -e "
import { loadProperties } from './scripts/staging/shared/property-selector.js';
const props = loadProperties({ pblOnly: true });
props.forEach(p => console.log(p.propertyId + '\t' + p.name + '\t' + p.region + '\t' + p.gateway));
" --input-type=module
```

For the reservation room ID, suggest the user either:
- Run wizard mode which handles lookup automatically
- Look it up in the MFD UI under the reservation detail page

## Error handling

- **"No tab found"**: User needs to open staging in Chrome first. The wizard offers to open it automatically.
- **"Session expired"**: User needs to log in to staging in Chrome. The wizard handles re-auth automatically; CLI mode prints the login URL.
- **"No processing-ready payment gateway"**: The pre-flight check found no enabled DLocal/Stripe processor that is VERIFIED (or Stripe with charges enabled). Pick another property, or pass `--skip-gateway-check` to send anyway.
- **`"The access denied!"`** (`permission: denied`): MFD's generic rejection. Causes: the PBL feature is off for the property, the user lacks the "Process credit cards" permission, or the property has no processing-ready gateway.
- **Non-zero exit**: Report the error message to the user.

## After creation

The script outputs the PBL details including:
- The staging PBL URL
- A localhost URL for local development (`https://localhost:3000/#/payment/...`)
- Instructions for running `__dev__.setDevUrlsTo.<region>()` if the PBL doesn't appear on localhost
