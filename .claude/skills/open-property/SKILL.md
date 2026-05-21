---
name: open-property
description: Log into Cloudbeds (stage or prod) and open a property dashboard in Chrome. Used as a precursor to test flows.
tools:
  - Bash
argument-hint: "<PropertyId> [stage|prod]  (e.g. 176970, 335459 prod)"
---

# Open Property

Opens a Cloudbeds property in Chrome with automated login. Uses hard automation (JS injection in the user's Chrome) — no AI-based browser interaction needed.

## Usage

Run the script directly. If no arguments, shows an interactive property selector.

```bash
# Interactive — select from a list
bash -c 'node scripts/staging/open-property.js'

# Direct — open a specific property
bash -c 'node scripts/staging/open-property.js --property-id 177070'

# Prod property
bash -c 'node scripts/staging/open-property.js --property-id 529 --env prod'
```

Or via the workspace CLI:

```bash
bash -c './cb open-property'
bash -c './cb open-property --property-id 177070'
```

## What it does

1. Selects a property (interactive list or `--property-id`)
2. Opens the property dashboard URL in Chrome
3. Checks if already logged in — if so, done immediately
4. If session expired, automates login using `STAGE_USER_EMAIL` / `STAGE_USER_PASSWORD` from `.env`
5. If MFA/CAPTCHA appears, pauses and waits for manual completion, then continues automatically

## Credentials

Reads `STAGE_USER_EMAIL` and `STAGE_USER_PASSWORD` from `.env`.
Defaults to `engineering@cloudbeds.com` (shared test credentials for staging).

## When the script cannot complete login

If the script reports MFA, CAPTCHA, or SSO is required, complete the login manually in Chrome. The script will detect when login finishes and proceed to open the property dashboard.

## Arguments (passed via $ARGUMENTS)

Parse the argument to extract a PropertyId and optional environment:
- `177070` → `--property-id 177070`
- `335459 prod` → `--property-id 335459 --env prod`
- No argument → interactive mode

```bash
# Parse $ARGUMENTS into flags
args=($ARGUMENTS)
flags=""
if [[ ${#args[@]} -ge 1 && "${args[0]}" != "" ]]; then
  flags="--property-id ${args[0]}"
  if [[ ${#args[@]} -ge 2 ]]; then
    flags="$flags --env ${args[1]}"
  fi
fi
bash -c "node scripts/staging/open-property.js $flags"
```

## Property list

Properties are sourced from `tests/mock-data/example-hotels.csv`. To see all available properties:

```bash
bash .claude/skills/open-property/open-property.sh --list all
```
