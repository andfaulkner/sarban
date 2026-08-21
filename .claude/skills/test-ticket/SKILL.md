---
name: test-ticket
description: Test a Jira ticket end-to-end — navigate to the correct page, verify it loads, prompt for manual inspection, optionally perform ticket steps, and generate an HTML report.
argument-hint: "<JIRA-KEY> [--property-id ID] [--env stage|prod]"
---

# test-ticket

Test a Jira ticket by navigating to the correct page, verifying the UI loads, prompting for manual inspection, and generating a test report.

## Arguments

`$ARGUMENTS` should be a Jira ticket ID (e.g., `PAYM-1234`) or a Jira ticket URL.

If no arguments, ask the user for a ticket ID.

## Flow

Execute these 10 steps in order. Track progress with TaskCreate/TaskUpdate.

### Step 1: PARSE — Read the Jira ticket

Use the Atlassian MCP tools to fetch the ticket:

```
mcp__claude_ai_Atlassian__getJiraIssue
```

Extract:
- **Summary** and **description**
- **Acceptance criteria** (from description or a custom field)
- **Components** (array of component names)
- **Labels** (array of label strings)
- **Status** (e.g., "In Progress", "Staged", "Deployed")
- **Linked PRs** — check the ticket's remote issue links or dev panel for GitHub PR URLs
- **Affected repos** — derive from PR URLs (e.g., `cloudbeds/mfd-payments` → `mfd-payments`)

Display a brief summary to the user: ticket title, status, components, labels.

### Step 2: CLASSIFY — Determine test target

**You MUST run the lookup script below. Do NOT skip it or infer the test target from the ticket title, repo name, or description alone. LLM inference about which app a change affects is unreliable — use the lookup.**

#### 2a: Run the ticket-page map lookup (MANDATORY)

```bash
node scripts/testing/ticket-page-lookup.js \
  --component "ComponentName" \
  --label "label-name" \
  --repo "repo-name"
```

Pass all extracted components, labels, and repo names from Step 1. **If the lookup returns targets, use them.** Only proceed to step 2b/2c if the lookup returns zero results.

#### 2b: PR file analysis (for monorepos)

If linked PRs exist in a monorepo (especially `payment-sdk-workspaces`), check which files changed and pass the **package subdirectory** for a more granular lookup:

```bash
# Example: PR changed files under packages/payment-sdk/
node scripts/testing/ticket-page-lookup.js \
  --repo "payment-sdk-workspaces/packages/payment-sdk"
```

The `payment-sdk-workspaces` monorepo contains multiple packages that run in **different applications**:

| Package path | Runs in | Test target |
|---|---|---|
| `packages/payment-sdk` | Pay By Link, Booking Engine | `app:pbl`, `app:booking-engine` |
| `packages/pbl` | Pay By Link | `app:pbl` |
| `packages/payment-element-webcomponent` | Booking Engine | `app:booking-engine` |
| `packages/payment-tokenization` | MFD (mfd-payments, mfd-common) | MFD folio/payments pages |

**CRITICAL: `payment-sdk` ≠ `payment-tokenization`.** Only `payment-tokenization` runs inside MFD. The `payment-sdk` package runs in PBL and Booking Engine — NEVER in MFD. The Booking Engine is a separate repo (`bookingengine-front`) that consumes SDK packages; it is not part of `payment-sdk-workspaces`. If you see a PR in `payment-sdk-workspaces` and cannot determine the specific package, default to `app:pbl` — NOT to MFD pages or Booking Engine.

#### 2c: Explicit page reference

If the ticket description or AC mentions a URL path or page name, use it directly.

#### 2d: Fallback

If all of the above return no results, ask the user which page to test.

#### Classification output

Classify the test target as one of:
- **MFD page** — an MFD hash route (e.g., `/#/cloudbeds_payments`)
- **Booking Engine** — `app:booking-engine`
- **PBL** — `app:pbl`
- **Multiple** — if multiple targets, list them and ask user which to prioritize (or test all)

### Step 3: ENVIRONMENT — Select test environment

Apply this logic based on ticket status:

| Ticket Status | Recommended Environment |
|---------------|------------------------|
| In Progress | Staging (pre-merge — verify extensions) |
| In Review | Staging (pre-merge — verify extensions) |
| Product Definition | Staging (pre-merge — verify extensions) |
| Staged / Staging | Staging (merged — no extensions needed) |
| Deployed | Production |
| No ticket | Staging |

Display the recommendation to the user:
> "Ticket status is **[status]**. I recommend testing on **[environment]**. Confirm or override?"

If the user confirms, proceed. If they override, use their choice.

For **pre-merge** statuses (In Progress, In Review, Product Definition), note that Chrome extensions will be needed — flag this for Step 4.

### Step 4: PREREQUISITES — Ensure test infrastructure is ready

Based on the test target and whether this is pre-merge, check prerequisites:

#### MFD (post-merge / merged to staging)
- Run staging health check (non-blocking):
  ```bash
  node scripts/testing/staging-health.js
  ```

#### MFD (pre-merge — local code)
- Verify Docker containers are running:
  ```bash
  docker ps --filter "name=mfd" --format "{{.Names}}: {{.Status}}"
  ```
- Verify MFD Frontend Utility extension is active:
  ```bash
  node scripts/testing/extension-check.js mfd
  ```
  If inactive, tell the user: "Please activate the MFD Frontend Utility Chrome extension (orange icon in toolbar)."

#### MFD + payment-tokenization changes (pre-merge)
All of the MFD pre-merge checks above, plus:
- Check if `./psw mfe start` is running in payment-sdk-workspaces:
  ```bash
  docker ps --filter "name=psw" --format "{{.Names}}: {{.Status}}"
  ```
- If not running, tell the user: "Run `./psw mfe start` in payment-sdk-workspaces to overlay local payment-tokenization."
- Verify the overlay is active: `./psw mfe status`

#### Booking Engine (pre-merge)
- Check if local dev server is running:
  ```bash
  node scripts/testing/extension-check.js be
  ```
- If not running, tell the user: "Run `npm start` in bookingengine-front."
- Verify BE Dev Tools extension redirect is active.

#### Booking Engine + payment-sdk changes (pre-merge)
All of the BE pre-merge checks above, plus:
- Check if `./psw beng` is running (yalc-links local payment-sdk into bookingengine-front)
- If not, tell the user: "Run `./psw beng` in payment-sdk-workspaces, then `npm start` in bookingengine-front."

#### PBL (always localhost)
- Check if `./psw start` is running:
  ```bash
  node scripts/testing/staging-health.js --check-local
  ```
- If localhost:3000 not responding, tell the user: "Run `./psw start` in payment-sdk-workspaces."

**Do NOT block on prerequisite failures.** Report the status and let the user decide whether to continue.

### Step 5: NAVIGATE — Get to the correct page

Use the page navigator to reach the target:

```bash
node scripts/testing/navigate.js --target <target> --property-id <id> --env <env>
```

Where `<target>` is:
- For MFD pages: the page name (e.g., `payments`, `reservations`) or hash route (e.g., `/cloudbeds_payments`)
- For reservations with a specific ID: `reservation:<id>` or `folio:<id>`
- For Booking Engine: `booking-engine`
- For PBL: `pbl --url <pbl-url>`

If authentication is required (status returns `auth_required`), run login first:
```bash
node scripts/testing/actions/mfd/login.js --env <env> --property-id <id>
```
Then retry navigation.

Check the output JSON — if `status` is `loaded`, proceed. If `error` or `timeout`, report the issue and ask if the user wants to retry.

### Step 6: BASELINE — Capture page state immediately after load

**This step runs immediately after navigation succeeds. Nothing else touches the page first — no screenshots, no clicks, no user prompts, no element searches. The very first action after the page reports `loaded` is this JavaScript measurement.**

Capture a measurable baseline snapshot:

```javascript
JSON.stringify({
  bodyBg: getComputedStyle(document.body).backgroundColor,
  bodyClasses: document.body.className,
  htmlBg: getComputedStyle(document.documentElement).backgroundColor,
  overlayCount: document.querySelectorAll('[class*="overlay"], [class*="backdrop"], .modal-backdrop').length,
  visibleDialogs: Array.from(document.querySelectorAll('dialog[open], [role="dialog"]')).filter(el => getComputedStyle(el).display !== 'none').length,
  scrollY: window.scrollY,
  timestamp: new Date().toISOString()
})
```

Store this as `baselineState`. Then take a **baseline screenshot**.

**Ordering is non-negotiable:** JS measurement first, screenshot second. Both happen before any other tool call on the page. If a previous session left the page in a dirty state (e.g., a form already filled, a component already mounted), the baseline captures that dirty state — which is itself a finding worth reporting.

For MFD pages, the expected body background is `rgb(241, 243, 244)` (`#F1F3F4`). If the baseline already shows `rgb(255, 255, 255)` or another unexpected value, flag it immediately — the page may already be in a bugged state from a prior interaction or a nested provider override.

### Step 7: OPEN IN BROWSER — Show the page to the user

The page should already be visible in Chrome from Step 5. The baseline has already been captured in Step 6.

Prompt:
> "The page is loaded at **[URL]**. It's open in your Chrome browser. Baseline captured: body bg `[value]`. Would you like to:
> 1. **Inspect it visually** (I'll wait for your feedback)
> 2. **Skip inspection** and go straight to the report
> 3. **Perform the ticket steps** (I'll walk through the acceptance criteria interactively)"

### Step 8: INSPECT — Manual verification (if user chose option 1)

Wait for the user's response:
- **"Looks good"** / **"Pass"** → mark as passed, continue to report
- **"Something's wrong"** → ask what specifically is wrong, capture as a test failure
- **"Perform the steps"** → continue to Step 9

### Step 9: INTERACT — Perform ticket steps (if user chose option 3 or from Step 8)

The baseline was already captured in Step 6. All diffs in this step compare against that baseline.

#### 9a: EXECUTE — Walk through acceptance criteria

Walk through the acceptance criteria from the ticket, step by step.

For each AC item:
1. Announce what you're about to do
2. Use action scripts where they exist:
   - Navigation: `node scripts/testing/navigate.js --target <page>`
   - Open reservation: `node scripts/testing/navigate.js --target reservation:<id>`
   - Open folio: `node scripts/testing/navigate.js --target folio:<id>`
3. Use PinchTab CLI for ad-hoc interactions where no script exists:
   - `pinchtab snap --interactive` — read interactive elements
   - `pinchtab click "label"` — click elements by text
   - `pinchtab fill "label" "value"` — fill form fields
   - `pinchtab text` — extract page text
   - `pinchtab eval 'js expression'` — run JavaScript
4. After each step, report pass/fail and capture a screenshot if relevant

#### 9b: DIFF — Compare post-action state against baseline

**After each significant interaction**, re-run the same baseline JS snippet from Step 6 and diff against `baselineState`. Report any changes found — even if they don't match your interpretation of the ticket description. Specifically:

- **Background color changes** (body, html, or any ancestor of the main content)
- **New or removed CSS classes** on body/html
- **Overlay or dialog state changes**
- **Unexpected scroll position changes**

**Do NOT filter diffs by what you expect the bug to be.** Report all visual state changes and let the evidence determine whether the bug is present. If the ticket says "background darkens" but you observe a background *lightening*, that is still a finding — the ticket description may be imprecise.

Collect results for each AC item: `{ name, status, message, screenshot, url, duration, baselineState, postActionState, diffs }`.

### Step 10: REPORT — Generate HTML test report

Build the JSON input for the report generator:

```json
{
  "title": "PAYM-1234: Add authorization drawer",
  "ticket": "PAYM-1234",
  "description": "Brief description from ticket",
  "environment": "staging",
  "propertyId": "177070",
  "baseUrl": "https://hotels.cloudbeds-stage.com/connect/177070",
  "steps": [
    {
      "name": "Page loads correctly",
      "status": "pass",
      "message": "Payments overview loaded in 2.3s",
      "url": "https://hotels.cloudbeds-stage.com/connect/177070#/cloudbeds_payments",
      "duration": 2300,
      "timestamp": "2026-06-10T14:30:22Z"
    }
  ],
  "consoleErrors": [],
  "consoleWarnings": []
}
```

Write this JSON to a temp file, then generate the report:

```bash
node scripts/testing/generate-report.js --input /tmp/test-results.json
```

The report auto-opens in the browser. Tell the user where the report was saved.

## Script Reference

All scripts live under `scripts/testing/` in the workspace root.

### Core utilities
| Script | Purpose |
|--------|---------|
| `navigate.js` | Unified page navigator — delegates to action scripts |
| `page-detection.js` | Page load state detection (LOADING/LOADED/ERROR/AUTH_REQUIRED/BLANK) |
| `extension-check.js` | Chrome extension verification (MFD Frontend Utility, BE Dev Tools) |
| `staging-health.js` | Pre-test HTTP health checks |
| `generate-report.js` | HTML report generator from JSON |
| `ticket-page-lookup.js` | Jira signal → test target resolver |

### MFD action scripts (`scripts/testing/actions/mfd/`)
| Script | Purpose |
|--------|---------|
| `login.js` | Authenticate to staging/prod |
| `navigate-to-page.js` | Navigate to any MFD hash route |
| `open-reservation.js` | Open reservation by ID |
| `open-reservation-folio.js` | Open reservation folio tab |
| `open-reservation-details.js` | Open reservation details tab |
| `open-payments-overview.js` | Navigate to payments overview |
| `click-add-payment.js` | Click "Add Payment" on folio |
| `fill-payment-form.js` | Fill payment form with test card |
| `open-dashboard.js` | Navigate to dashboard |
| `open-calendar.js` | Navigate to calendar |
| `open-manage.js` | Navigate to settings root |
| All `open-*.js` scripts | Navigate to the named MFD page |

### MFD workflow scripts (`scripts/testing/actions/mfd/workflows/`)
| Script | Purpose |
|--------|---------|
| `reservation-to-folio.js` | Open reservation then folio |
| `reservation-add-payment.js` | Open reservation → folio → add payment |
| `settings-finance.js` | Navigate to finance settings |
| `settings-accommodations.js` | Navigate to accommodations settings |
| `settings-policies.js` | Navigate to policies settings |

### BE action scripts (`scripts/testing/actions/be/`)
| Script | Purpose |
|--------|---------|
| `open-booking-engine.js` | Open a property's booking engine |
| `check-extension.js` | Verify BE Dev Tools redirect |
| `start-dev-server.js` | Start npm in bookingengine-front |
| `select-dates.js` | Pick dates on booking widget |
| `select-room.js` | Select a room type |
| `fill-guest-details.js` | Fill guest info form |

### PBL action scripts (`scripts/testing/actions/pbl/`)
| Script | Purpose |
|--------|---------|
| `open-pbl-page.js` | Navigate to a PBL URL |
| `verify-payment-form.js` | Check PBL payment form renders |
| `start-local-pbl.js` | Start ./psw for local PBL |
| `fill-test-payment.js` | Fill Stripe test card and submit |

## Important Notes

- **Property ID**: Most MFD scripts need a property ID. If not provided, ask the user or use a default test property from `.env`.
- **MFD URL format**: MFD uses a hash router. URLs follow `https://hotels.cloudbeds-stage.com/connect/{propertyId}#/{page}`. The `#/` is critical.
- **Screenshots**: Action scripts save screenshots to `.test-reports/`. Pass `--report-dir` to customize.
- **JSON output**: All scripts output JSON to stdout and status messages to stderr. Parse stdout for programmatic use.
- **Login persistence**: Once logged in, the session persists across script calls (cookie-based). Login only needed once per session.
