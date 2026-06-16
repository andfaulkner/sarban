# UI Testing Framework

A framework that lets Claude Code test Jira tickets end-to-end by automating Chrome — logging in, navigating to the right page, capturing visual state, walking through acceptance criteria, and generating an HTML report.

## Quick start

```
/test-ticket PAYM-16709
```

That single command:

1. Fetches the Jira ticket (summary, AC, components, labels, linked PRs)
2. Resolves which MFD page to test based on ticket signals
3. Recommends staging or production based on ticket status
4. Checks prerequisites (Docker containers, Chrome extensions, local dev servers)
5. Logs in and navigates to the correct page
6. Captures a measurable baseline (background color, overlays, CSS classes)
7. Prompts for manual inspection or interactive AC walkthrough
8. Diffs post-action state against baseline to detect visual regressions
9. Generates a styled HTML report that auto-opens in the browser

## Architecture

```
┌─────────────────────────────────────────────────────┐
│  /test-ticket skill (SKILL.md)                      │
│  Orchestrates the 10-step flow, calls scripts below │
└────────────┬────────────────────────────────────────┘
             │
     ┌───────┴────────┐
     │  Core Scripts   │ scripts/testing/
     ├────────────────┤
     │ navigate.js     │ Unified page navigator — dispatches to action scripts
     │ page-detection  │ Page state detection (LOADED/LOADING/ERROR/AUTH/BLANK)
     │ ticket-page-    │ Jira signals → test target resolver
     │   lookup.js     │
     │ staging-health  │ Pre-test HTTP health checks
     │ extension-check │ Chrome extension verification
     │ generate-report │ JSON → HTML report generator
     └───────┬────────┘
             │
     ┌───────┴────────┐
     │ Action Scripts  │ scripts/testing/actions/
     ├────────────────┤
     │ mfd/            │ 30+ scripts — login, open-*, navigate-to-page, workflows
     │ be/             │ Booking engine — open, select dates, select room, fill guest
     │ pbl/            │ Pay By Link — open, verify form, fill test payment
     └────────────────┘
             │
     ┌───────┴────────┐
     │ Data Files      │ .claude/testing/
     ├────────────────┤
     │ ticket-page-    │ YAML map: Jira component/label/repo → page route
     │   map.yaml      │
     │ selectors/      │ YAML registry: page → route, loaded indicator, key elements,
     │   mfd-pages     │   federation remote, feature flags
     └────────────────┘
```

## How ticket-to-page resolution works

The framework resolves which page to test using three signal types from the Jira ticket, checked in priority order:

1. **Explicit page reference** — URL path or page name mentioned in the ticket description/AC
2. **Signal mapping** (`ticket-page-map.yaml`) — components, labels, and repo names map to hash routes:
   - Component `"Payments"` → `/#/cloudbeds_payments`
   - Label `"booking-engine"` → `app:booking-engine`
   - Repo `"mfd-folio"` → `/#/reservations`
   - Monorepo packages resolve individually: `payment-sdk-workspaces/packages/pbl` → `app:pbl`
3. **PR file analysis** — if the ticket has linked PRs, which files changed narrows the target
4. **Fallback** — asks the user

## Page detection

`page-detection.js` exports compact JS snippets (designed to fit within AppleScript character limits) that classify the current page into one of five states:

| State | Meaning |
|-------|---------|
| `LOADED` | Page content rendered — nav visible, title set, root has children |
| `LOADING` | Progress bar visible, page still rendering |
| `ERROR` | Service-down overlay, error modal, or webpack compile error |
| `AUTH_REQUIRED` | Redirected to signin.cloudbeds or auth.cloudbeds |
| `BLANK` | Nothing meaningful rendered yet |

Three detection variants exist: MFD, Booking Engine, and PBL. Each checks different DOM signals appropriate to that app. The `waitFor*State()` functions poll until a target state is reached or timeout.

## Selector registry

`.claude/testing/selectors/mfd-pages.yaml` is a structured registry of every MFD page with:

- **route** — the hash route (e.g., `/cloudbeds_payments`)
- **remote** — which Module Federation remote serves the page
- **feature_flags** — flags that must be enabled for the route to exist
- **loaded_indicator** — CSS selectors that confirm the page rendered
- **key_elements** — named selectors for interactive elements (sidebar, search, filters)

This means action scripts and the page detection system reference pages by name, not by hardcoded selectors that break when the UI changes.

Coverage: dashboard, reservations, payments (overview, import-cards, CBP setup), calendar, availability, manage (+ 5 sub-pages), housekeeping, groups & events (+ 3 sub-pages), accounting, insights (+ downloads), reports (+ 2 sub-pages), user profile, inbox, tickets, spaces, government, utilities, amplify, packages, communication, agent.

## Baseline capture and diffing

The framework captures a measurable JS snapshot of page state immediately after navigation — before any screenshots, clicks, or user interaction. The baseline records:

- `bodyBg` / `htmlBg` — computed background colors
- `bodyClasses` — CSS classes on `<body>`
- `overlayCount` — overlay/backdrop/modal elements present
- `visibleDialogs` — open dialogs
- `scrollY` — scroll position

After each interaction during AC walkthrough, the same snapshot runs again and diffs against baseline. This catches visual regressions like the PAYM-16709 bug (page background changing from `#F1F3F4` to white when selecting a reservation) through measurable state changes rather than subjective screenshot inspection.

## Action scripts

Each action script is a standalone `.js` file that does one thing. They accept options via a shared interface (`propertyId`, `env`, `cdpPort`, `timeoutMs`) and return JSON to stdout.

### MFD actions (30+ scripts)

| Category | Scripts |
|----------|---------|
| Auth | `login.js` — handles staging/prod auth with fire-and-poll protocol |
| Navigation | `navigate-to-page.js` + 22 `open-*.js` scripts for every MFD page |
| Interactions | `click-add-payment.js`, `fill-payment-form.js` |
| Workflows | `reservation-to-folio.js`, `reservation-add-payment.js`, `settings-finance.js`, `settings-accommodations.js`, `settings-policies.js` |
| Common | `wait-for-load.js`, `take-screenshot.js`, `check-extension.js` |

### Booking Engine actions

`open-booking-engine.js`, `check-extension.js`, `start-dev-server.js`, `select-dates.js`, `select-room.js`, `fill-guest-details.js`

### PBL actions

`open-pbl-page.js`, `verify-payment-form.js`, `start-local-pbl.js`, `fill-test-payment.js`

## Navigator

`navigate.js` is the unified entry point. It parses the target string and delegates:

```bash
# Named pages
node scripts/testing/navigate.js --target dashboard --property-id 177070
node scripts/testing/navigate.js --target payments --property-id 177070

# Hash routes
node scripts/testing/navigate.js --target /cloudbeds_payments --property-id 177070

# Entities
node scripts/testing/navigate.js --target reservation:12345 --property-id 177070
node scripts/testing/navigate.js --target folio:12345 --property-id 177070

# Other apps
node scripts/testing/navigate.js --target booking-engine --property-id 177070
node scripts/testing/navigate.js --target pbl --url "https://..."
```

## Report generator

`generate-report.js` takes a JSON blob (steps with pass/fail/skip status, messages, screenshots, durations, console errors) and populates an HTML template. Reports go to `.test-reports/[date]-[time]-[ticket]-[description]/` and auto-open in the browser.

The template is a self-contained HTML file with embedded CSS — no external dependencies. Screenshots are base64-inlined so the report is portable. Pass/fail summary cards at the top, expandable step details below, console error section at the bottom.

## Environment-aware testing

The skill picks the right test environment based on ticket status:

| Ticket Status | Environment | Notes |
|---------------|-------------|-------|
| In Progress / In Review | Staging | Pre-merge — needs Chrome extensions for local code overlay |
| Staged | Staging | Post-merge — no extensions needed |
| Deployed | Production | |

For pre-merge testing, it checks that the required infrastructure is running: Docker containers for MFD, Chrome extensions for code overlay, `./psw mfe start` for payment-tokenization changes, local dev servers for Booking Engine.

## Test coverage

The framework itself has 1,168 lines of unit tests across 5 test files:

- `page-detection.test.ts` (347 lines) — all detection states for all three apps
- `generate-report.test.ts` (248 lines) — report generation, escaping, edge cases
- `ticket-page-lookup.test.ts` (229 lines) — signal resolution, monorepo paths, multi-signal dedup
- `action-scripts.test.ts` (215 lines) — action script exports and interface validation
- `staging-health.test.ts` (129 lines) — health check logic

## File inventory

```
scripts/testing/
├── __tests__/                    # Unit tests (5 files, 1168 LOC)
├── actions/
│   ├── mfd/                      # 30+ MFD action scripts
│   │   ├── common/               # Shared utilities (wait, screenshot, extension check)
│   │   ├── workflows/            # Multi-step workflows (5 scripts)
│   │   ├── login.js
│   │   ├── navigate-to-page.js
│   │   └── open-*.js             # One per MFD page (22 scripts)
│   ├── be/                       # 6 Booking Engine action scripts
│   └── pbl/                      # 4 PBL action scripts
├── navigate.js                   # Unified navigator
├── page-detection.js             # Page state detection (3 app variants)
├── ticket-page-lookup.js         # Jira signal → test target resolver
├── staging-health.js             # Pre-test health checks
├── extension-check.js            # Chrome extension verification
├── generate-report.js            # HTML report generator
├── report-template.html          # Report HTML/CSS template
└── package.json

.claude/testing/
├── ticket-page-map.yaml          # Jira component/label/repo → page route mapping
└── selectors/
    └── mfd-pages.yaml            # Page selector registry (routes, indicators, elements)

.claude/skills/test-ticket/
└── SKILL.md                      # Skill definition — orchestrates the 10-step flow
```
