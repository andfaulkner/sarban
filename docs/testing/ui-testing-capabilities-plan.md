# Plan: Improve UI/Browser/E2E Testing Capabilities

## Implementation Sessions

Implement in a fresh Claude Code session (not the planning session). Use effort level `high`.

Split across 2-3 sessions by phase:

1. [x] **Session 1**: Phase 1 (page detection, extension verification, selector registry) + a few Phase 4A scripts to establish the pattern
2. [ ] **Session 2**: Remaining Phase 4A scripts + workflow scripts + Phase 4B-C (BE/PBL scripts)
3. [ ] **Session 3**: Report template/generator + test-ticket skill (Phase 5) + unit tests

---

## Context

Claude Code in this workspace is currently poor at UI/browser/E2E testing across the MFD ecosystem. The end goal: point Claude at a Jira ticket → it properly tests the change, loads the correct page for manual inspection, prompts the user when ready, and optionally performs the ticket steps interactively.

Preference: deterministic scripts over Claude-in-Chrome wherever possible. Use Node.js + AppleScript/CDP (matching the existing `open-property.js` pattern) as the default tool for browser actions. Use Playwright only when complex DOM interaction (iframe handling, multi-step form fills) justifies the added dependency. Use Claude-in-Chrome only for ad-hoc steps where no script exists.

---

## Current State Analysis

### What Exists Today

**Browser automation layers (3):**
1. **JS injection via AppleScript/CDP** (`scripts/staging/open-property.js`) — login + session setup, no screen needed
2. **Claude-in-Chrome MCP** — AI-driven browser control, used by `create-test-reservation`
3. **Playwright E2E suites** — in `booking-engine-e2e-tests`, `gx-whistle-guest`, `mfd/cloudbeds-sdk`, `mfd/tests-api` — but none for MFD frontend flows

**Chrome extensions (3):**
1. **MFD Frontend Utility** — Sets `front_url` cookie → mfd-root loads app.js from local Docker dev server (localhost:9081 or mfd-root.cloudbeds-local.com) instead of CDN. Orange icon = active. Requires Docker containers running.
2. **Booking Engine Dev Tools** — Uses `declarativeNetRequest` to redirect `/static/js/*` and `/static/css/*` from booking-engine.cloudbeds.com to localhost:3000. Toggle: "Override Frontend" in Resources tab. Requires `npm start` in bookingengine-front.
3. **Allow CORS** — Local dev only, not needed for staging/prod testing.

**Pre-merge testing mechanisms:**
| App | How local code reaches staging/prod |
|-----|-------------------------------------|
| MFD | Docker containers + MFD Frontend Utility extension (front_url cookie) |
| Booking Engine | `npm start` in bookingengine-front + BE Dev Tools extension redirect |
| PBL (standalone) | `./psw start` on localhost:3000 + localStorage API domain overrides |
| Payment SDK in BE | `./psw beng` + yalc link + BE Dev Tools extension |
| Payment Tokenization | `./psw mfe start` + volume mounts over Docker node_modules |

**Staging skills:**
- `open-property` — login + open property dashboard
- `create-test-reservation` — reservation via Claude-in-Chrome
- `create-pbl` — PBL creation via API through Chrome session
- `implement-ticket` — Jira → PR pipeline (NO testing/verification phase)

**Test data:**
- 70 test properties in `tests/mock-data/example-hotels.csv` with feature columns
- Test credentials in `.env` (engineering@cloudbeds.com)
- Guest name list for random generation

**MFD app structure:**
- Hash router: `/#/dashboard`, `/#/reservations`, `/#/cloudbeds_payments/*`, etc.
- Loading: `<div role="progressbar">` (PageLoader), disappears when ready
- Errors: ErrorConfirmationModal, critical error auto-reload in mfd-root
- Bootstrap: mfd-root → manifest fetch → mfd-common mount → lazy MFE loading
- Auth: Backend PHP session (not React login), redirects if unauthenticated

### Critical Gaps (10)

1. **No "page loaded" detection** — Claude can't tell if MFD loaded vs. error vs. still loading
2. **No centralized selector registry** — data-testid scattered per component
3. **No navigation/action scripts** — Claude has no deterministic scripts for common MFD browser tasks (log in, navigate to reservations, open a specific reservation, navigate to Folio, open calendar, etc.). Every time it needs to do these things, it figures them out from scratch using Claude-in-Chrome, which is slow and unreliable.
4. **No Jira ticket → test page mapping** — can't determine which page to test for a ticket
5. **No extension state verification** — can't check if MFD Frontend Utility or BE Dev Tools are active
6. **No staging health check** — no pre-test verification that staging is available (low importance — staging is usually up)
7. **No PBL page load/verification** — skills create PBLs but can't load/verify PBL pages
8. **No visual inspection workflow** — no structured prompt-and-wait for manual verification
9. **No test data lifecycle** — no cleanup, no reusable reservation/property catalog per scenario
10. **No selector staleness detection** — UI changes break selectors with no detection

---

## Environment Selection Logic

When testing a Jira ticket:

```
1. Fetch ticket status from Jira
2. Show user the ticket status
3. Recommend environment:
   - "Staged" / "Staging" / "In Review" / "In Progress" → recommend STAGING
   - "Deployed" → recommend PRODUCTION
   - "Product Definition" → recommend STAGING (pre-merge with extensions)
   - No ticket → recommend STAGING
   - us2-production → ONLY if explicitly mentioned in ticket
4. User confirms or overrides
5. If staging + status is pre-merge ("In Review", "In Progress", "Product Definition"):
   - MFD → verify MFD Frontend Utility is activated
   - BE → verify BE Dev Tools is activated
   - Both → verify both
6. PBL standalone → always localhost (./psw start)
```

---

## Proposed Plan

### Phase 1: Foundation — Detection & Verification Infrastructure

**1A. Page Load Detection Library** (`scripts/testing/page-detection.js`)

A Node.js module that provides reliable "is the page loaded?" checks, usable by both Playwright and Claude-in-Chrome workflows.

Detection states per app:
| State | MFD Detection | BE Detection | PBL Detection |
|-------|--------------|--------------|---------------|
| LOADING | `role="progressbar"` present | Booking widget skeleton visible | Payment form not rendered |
| LOADED | progressbar gone + `window.mfdCommon` exists + hash route matches | Booking widget interactive (date picker, room selector visible) | Payment form rendered with Stripe iframe |
| ERROR | ErrorConfirmationModal visible OR "Service Down" text | JS console errors, blank widget area | Error message visible, Stripe not loaded |
| AUTH_REQUIRED | URL redirected to signin.cloudbeds*.com | N/A (public) | N/A (token-based) |
| BLANK | No progressbar, no mfdCommon, no error — DOM essentially empty | No booking widget element found | No payment form element found |

Implementation: Node.js functions that evaluate JS in the browser context (via AppleScript/CDP, matching the existing `open-property.js` pattern) and return a typed status enum. Also exportable as standalone JS snippets for Claude-in-Chrome `javascript_tool` usage when action scripts aren't applicable.

**1B. Extension State Verification**

Scripts/helpers to verify Chrome extension activation state:

- **MFD Frontend Utility**: Check for `front_url` cookie on the current domain via `document.cookie` or DevTools protocol. If cookie exists → extension is active. If not → warn user to activate.
- **BE Dev Tools**: Check if `chrome.declarativeNetRequest` rules are active (harder from page context). Fallback: attempt to fetch `https://localhost:3000/static/js/main.js` — if it responds, local server is running. Then check if the page's script tags reference localhost:3000 sources.
- Both: Can also inspect the extension icon state via Chrome DevTools protocol (icon badge text/color).

**1C. Staging Health Check** (`scripts/testing/staging-health.js`)

Quick pre-test check:
- HTTP GET to `https://hotels.cloudbeds-stage.com` — expect 200/302 (not 5xx)
- HTTP GET to `https://signin.cloudbeds-stage.com` — expect 200
- For BE: HTTP GET to a known booking engine page
- For PBL: verify localhost:3000 is responding (if testing local)

**1D. Selector Registry** (`.claude/testing/selectors/`)

Centralized YAML/JSON files mapping page names to their key selectors:

```yaml
# .claude/testing/selectors/mfd-pages.yaml
dashboard:
  route: "/#/dashboard"
  loaded_indicator: "[data-testid='dashboard-content'], .dashboard-container"
  key_elements:
    nav_sidebar: "[data-testid='sidebar'], nav[class*='Nav']"
    
reservations:
  route: "/#/reservations"
  loaded_indicator: "[data-testid='reservations-list'], .reservations-container"
  
cloudbeds_payments:
  route: "/#/cloudbeds_payments"
  loaded_indicator: "[data-testid='payments-overview']"
  
# ... etc for each major page
```

These files are manually maintained but auto-validated (Phase 6).

---

### Phase 2: Navigation & Page Management

**2A. Page Navigator** (`scripts/testing/navigate.js`)

A thin wrapper that combines the Phase 1A page detection library with the Phase 4 action scripts into a single entry point:

1. Accepts a target (page route, reservation ID, etc.) and environment (staging/prod)
2. Calls the appropriate action script (login → navigate-to-page → wait-for-load)
3. Returns the combined result: load status, screenshot path, console errors, URL

This is the script Claude calls most often — it handles the "get me to this page and confirm it loaded" workflow in one call, delegating to the underlying action scripts.

**2B. Jira Ticket → Page Mapping** (skill logic, not a standalone script)

When the `test-ticket` skill reads a Jira ticket, it determines the test page by:
1. **Explicit page reference**: Ticket mentions a specific page name or URL path
2. **Component/label mapping**: Jira components or labels map to pages (e.g., "Payments" → `/#/cloudbeds_payments`)
3. **Repo mapping**: If the ticket's PR touches files in `mfd-payments/`, map to `/#/cloudbeds_payments`
4. **Acceptance criteria parsing**: Extract URLs or page references from AC text
5. **Fallback**: Ask the user which page to test

This mapping should be a configurable lookup table (`.claude/testing/ticket-page-map.yaml`) that maps Jira components, labels, and repo names to MFD routes.

**2C. Visual Inspection Prompt Workflow**

A standardized flow for prompting the user:
1. Navigate to page (via action scripts + page navigator from 2A)
2. Take screenshot, present to user
3. Ask: "The page is loaded at [URL]. Please visually inspect it. Does it look correct?"
4. If user says yes → continue to next step
5. If user says no → ask what's wrong, capture feedback
6. If user says "perform the steps" → switch to interactive mode (Claude-in-Chrome performs ticket AC steps while user watches)

---

### Phase 3: Test Data Management

**3A. Test Property Catalog Enhancement**

Enhance `tests/mock-data/example-hotels.csv` with:
- **Recommended use cases**: Which properties are good for which test scenarios
- **Reserved for automation**: Flag properties that should be used only for automated tests (to avoid conflicts)
- **Feature availability**: Already has PBL, gateway, etc. columns — ensure they're current

Create a helper script that selects the right property for a given test scenario:
```bash
# scripts/testing/select-test-property.sh
# Input: test scenario (e.g., "pbl-stripe", "reservation-basic", "payments-overview")
# Output: property ID + URL
```

**3B. Test Reservation Lifecycle**

Improve `create-test-reservation` to:
- Return the reservation ID and room ID for downstream use
- Support creating reservations in specific states (checked-in, checked-out, cancelled)
- Support creating reservations with specific payment states (paid, partially paid, unpaid)
- Clean up: provide a way to cancel/delete test reservations after tests

**3C. PBL Test Flow**

Create a PBL test flow that:
1. Creates a PBL via `create-pbl` skill
2. Extracts the PBL URL from the response
3. Opens the PBL page (localhost:3000 if local, or the staging PBL URL)
4. Verifies the PBL page loads correctly (payment form visible, amount correct)
5. Optionally: completes the payment with a test card

---

### Phase 4: Navigation & Action Script Library

The goal is NOT to create a permanent automated E2E test suite for MFD — that belongs in the individual repos. Instead, this phase creates a **library of deterministic navigation and action scripts** that Claude can invoke to perform common browser tasks reliably, instead of figuring them out from scratch each time with Claude-in-Chrome.

These are "browser macros" — small, focused scripts that do one thing well: log in, navigate to a page, open a reservation, click a button, fill a form. Claude orchestrates them; the scripts handle the mechanics.

In addition to atomic action scripts, there should be a small set of **workflow scripts** that chain a few action scripts together for common multi-step flows. These workflows:
- Must NOT include login (login is a prerequisite, handled separately)
- Must be generic — applicable to multiple tickets, not ticket-specific
- Should have minimal glue code between steps
- Should be added only when a flow is genuinely common

Examples: "navigate to a reservation and open its folio", "navigate to settings and open a specific settings page", "open a reservation and click Add Payment".

**Tool choice**: The existing `scripts/staging/` infrastructure already uses Node.js + AppleScript/CDP for browser automation (proven in `open-property.js`). New scripts should follow the same pattern unless there's a clear reason to use something else. Playwright is an option for scripts that need more complex DOM interaction (waiting for elements, form filling, iframe handling), but the simpler AppleScript/CDP approach is preferred for straightforward navigation.

**4A. MFD Navigation Scripts** (`scripts/testing/actions/mfd/`)

Atomic action scripts for MFD browser tasks:

```
scripts/testing/actions/mfd/
├── login.js                    # Log in to staging/prod (reuses open-property.js auth)
├── navigate-to-page.js         # Navigate to any MFD hash route, wait for load
│
│── # Reservations / Heads & Beds
├── open-reservations.js        # Navigate to /#/reservations (list view)
├── open-reservation.js         # Open a specific reservation by ID
├── open-reservation-folio.js   # Navigate to a reservation's folio tab
├── open-reservation-details.js # Navigate to a reservation's details tab
│
│── # Payments
├── open-payments-overview.js   # Navigate to /#/cloudbeds_payments
├── click-add-payment.js        # Click "Add Payment" on a folio
├── fill-payment-form.js        # Fill payment form with test card details
├── open-import-cards.js        # Navigate to /#/import-cards
│
│── # Calendar & Availability
├── open-calendar.js            # Navigate to /#/calendar
├── open-availability.js        # Navigate to /#/availability (av matrix)
│
│── # Settings / Manage
├── open-manage.js              # Navigate to /#/manage (settings root)
├── open-manage-finance.js      # Navigate to manage → Finance/Invoicing settings
├── open-manage-property.js     # Navigate to manage → Property settings
├── open-manage-policies.js     # Navigate to /#/manage/property/policies
├── open-manage-accommodations.js # Navigate to /#/manage/accommodations/types
├── open-manage-segments.js     # Navigate to /#/manage/property/segments
├── open-user-profile.js        # Navigate to /#/myUserProfile
│
│── # Insights & Reports
├── open-insights.js            # Navigate to /#/insights
├── open-reports.js             # Navigate to /#/reports (performance analysis, etc.)
│
│── # Other sections
├── open-dashboard.js           # Navigate to /#/dashboard
├── open-housekeeping.js        # Navigate to /#/housekeeping
├── open-groups-events.js       # Navigate to /#/groups-and-events
├── open-accounting.js          # Navigate to /#/accounting
├── open-inbox.js               # Navigate to /#/inbox
├── open-tickets.js             # Navigate to /#/tickets
├── open-spaces.js              # Navigate to /#/spaces
├── open-government.js          # Navigate to /#/government
├── open-utilities-documents.js # Navigate to /#/utilities/documents
│
│── # Workflow scripts (chain multiple action scripts)
├── workflows/
│   ├── reservation-to-folio.js         # open-reservation → open-reservation-folio
│   ├── reservation-add-payment.js      # open-reservation → open-reservation-folio → click-add-payment
│   ├── settings-finance.js             # open-manage → open-manage-finance
│   ├── settings-accommodations.js      # open-manage → open-manage-accommodations
│   └── settings-policies.js            # open-manage → open-manage-policies
│
│── # Shared utilities
└── common/
    ├── wait-for-load.js        # Shared: wait for page load detection (from Phase 1A)
    ├── check-extension.js      # Shared: verify MFD Frontend Utility is active
    └── take-screenshot.js      # Shared: screenshot + save to report folder
```

Each atomic script:
- Accepts arguments (property ID, reservation ID, page route, etc.)
- Uses the page load detection library (Phase 1A) to confirm success
- Returns a JSON result: `{ status: "loaded"|"error"|"timeout", screenshot: "path", url: "..." }`
- Can be chained: `login.js → navigate-to-page.js → open-reservation.js`

Workflow scripts call atomic scripts and add minimal glue logic between steps. They never include login.

**4B. Booking Engine Navigation Scripts** (`scripts/testing/actions/be/`)

```
scripts/testing/actions/be/
├── start-dev-server.js         # Run npm start in bookingengine-front, wait for ready
├── open-booking-engine.js      # Navigate to a property's booking engine page
├── check-extension.js          # Verify BE Dev Tools extension is active/redirecting
├── select-dates.js             # Pick check-in/check-out dates on the widget
├── select-room.js              # Select a room type
└── fill-guest-details.js       # Fill guest info form
```

**4C. PBL Navigation Scripts** (`scripts/testing/actions/pbl/`)

```
scripts/testing/actions/pbl/
├── start-local-pbl.js          # Run ./psw start, set localStorage overrides
├── open-pbl-page.js            # Navigate to a PBL URL (local or staging)
├── verify-payment-form.js      # Check payment form renders, amount matches
└── fill-test-payment.js        # Fill Stripe test card (4242...) and submit
```

**Key principle**: These scripts do NOT test anything. They perform browser actions deterministically. Testing logic (deciding what to verify, interpreting results, comparing to acceptance criteria) stays with Claude.

---

### Phase 5: Orchestration — The `test-ticket` Skill

**5A. Skill: `test-ticket`** (`.claude/skills/test-ticket/SKILL.md`)

The master orchestrator skill. Flow:

```
1. PARSE: Read Jira ticket (via Atlassian MCP)
   - Extract: summary, description, acceptance criteria, components, labels, status
   - Extract: linked PRs (repos touched), affected MFE modules

2. CLASSIFY: Determine test target
   - App: MFD, BE, PBL, or combination
   - Pages: Which MFD pages to test (via ticket-page-map + PR file analysis)
   - Scope: What specifically needs testing (from AC)

3. ENVIRONMENT: Select test environment
   - Check ticket status → recommend staging/prod
   - Show status to user, ask for confirmation
   - If pre-merge: verify appropriate extension is activated

4. PREREQUISITES: Ensure test infrastructure is ready
   - Staging health check (simple script, low priority)
   - For pre-merge MFD: verify Docker containers running, MFD Frontend Utility active
   - For pre-merge MFD + payment-tokenization changes:
     - Run `./psw mfe start` in payment-sdk-workspaces (volume-mounts local
       @cloudbeds/payment-tokenization over Docker containers' node_modules)
     - Verify MFD Frontend Utility active
     - Verify `./psw mfe status` shows overlay is active
   - For pre-merge BE: verify npm start running in bookingengine-front (or start it),
     BE Dev Tools active
   - For pre-merge BE + payment-sdk changes:
     - Run `./psw beng` in payment-sdk-workspaces (yalc-links local @cloudbeds/payment-sdk
       into bookingengine-front and watches for SDK changes)
     - Then run `npm start` in bookingengine-front
     - Verify BE Dev Tools active
   - For PBL: verify `./psw start` running in payment-sdk-workspaces (or start it)

5. NAVIGATE: Use action scripts to reach the correct page
   - Run login script if not authenticated
   - Run navigation script for the target page
   - Verify page loaded via page detection library
   - Take screenshot, report status

6. OPEN IN BROWSER: Ask user if they want to view the page themselves
   - Prompt: "Page loaded successfully at [URL]. Would you like to open it
     in your browser for manual inspection?"
   - If yes → ensure the page is visible in the user's Chrome (via open-property
     or by navigating an existing tab)
   - If no → skip to step 8 (report)

7. INSPECT: Prompt user for manual verification
   - Prompt: "The page is open in your browser. Please inspect it visually.
     Does it look correct? Or would you like me to perform the ticket steps?"
   - If "looks correct" → continue to report
   - If "something's wrong" → ask what's wrong, capture feedback
   - If "perform the steps" → continue to step 8

8. INTERACT: Perform ticket steps (if user requested)
   - Walk through acceptance criteria steps
   - Use action scripts for steps where scripts exist (e.g., open reservation,
     fill payment form, click add payment)
   - Use Claude-in-Chrome for ad-hoc steps where no script exists
   - Take screenshots at each step
   - Report pass/fail per AC item

9. REPORT: Generate test report
   - Generate HTML report via report template (scripts/testing/generate-report.js)
   - Include: screenshots, pass/fail per step, console errors, network failures
   - Include: clickable links to tested URLs
   - Auto-open report in browser
```

**5B. Ticket-Page Mapping Table** (`.claude/testing/ticket-page-map.yaml`)

**What this does**: When Claude reads a Jira ticket, it needs to figure out WHERE in the browser to navigate for testing. This table provides hints based on three signals from the ticket: Jira components, Jira labels, and which repos are touched by linked PRs. Claude looks up these signals and gets back a list of test targets — either MFD hash routes (for MFD testing) or app identifiers (for non-MFD apps like Booking Engine or PBL).

Each entry maps a signal to one or more test targets. A target can be:
- An MFD hash route (e.g., `/#/cloudbeds_payments`) — Claude navigates there within MFD
- An app identifier (e.g., `app:booking-engine`) — Claude switches to a different testing flow
- Multiple targets — Claude tests all of them (or asks the user which to prioritize)

```yaml
# Maps Jira signals to test targets
components:
  "Payments": ["/#/cloudbeds_payments"]
  "Reservations": ["/#/reservations"]
  "Dashboard": ["/#/dashboard"]
  "Folio": ["/#/reservations"]  # folio is within reservation detail
  "Housekeeping": ["/#/housekeeping"]
  "Groups": ["/#/groups-and-events"]
  "Reports": ["/#/reports"]
  "Manage": ["/#/manage"]
  "Calendar": ["/#/calendar"]
  "Accounting": ["/#/accounting"]
  "Insights": ["/#/insights"]
  "Inbox": ["/#/inbox"]

labels:
  "booking-engine": ["app:booking-engine"]
  "pbl": ["app:pbl"]
  "pay-by-link": ["app:pbl"]

# Repo → test targets. When a ticket's linked PR touches a repo, these are the
# pages/apps to test. For monorepos, use package-level granularity.
repos:
  "mfd-payments": ["/#/cloudbeds_payments"]
  "mfd-folio": ["/#/reservations"]  # folio is within reservation detail
  "mfd-heads-and-beds": ["/#/reservations"]
  "mfd-manage": ["/#/manage"]
  "mfd-core": ["/#/dashboard", "/#/reservations"]
  "mfd-common": ["/#/dashboard"]  # common affects everything; dashboard as baseline
  "mfd-group-housing": ["/#/groups-and-events"]
  "mfd-integrations": ["/#/utilities/documents"]
  "mfd-nextgen-components": ["/#/dashboard"]  # UI library; dashboard as baseline
  "bookingengine-front": ["app:booking-engine"]

  # payment-sdk-workspaces is a monorepo — map by package, not by repo root.
  # The test-ticket skill should inspect which files changed in the PR to
  # determine the affected package.
  "payment-sdk-workspaces/packages/payment-sdk":
    ["app:booking-engine", "app:pbl"]
  "payment-sdk-workspaces/packages/payment-tokenization":
    ["/#/cloudbeds_payments", "/#/reservations"]  # MFD payment forms
  "payment-sdk-workspaces/packages/pbl":
    ["app:pbl"]
  "payment-sdk-workspaces/packages/payment-element-webcomponent":
    ["app:booking-engine"]  # PEW is loaded by BE
```

---

### Phase 6: Maintenance & Evolution

**6A. Selector Validation Script** (`scripts/testing/validate-selectors.sh`)

A script (not Claude-driven) that:
1. Uses the navigation scripts to visit each page in the selector registry
2. Checks if key selectors still resolve
3. Reports broken selectors
4. Can be run manually or on a schedule

**6B. Action Script Growth**

As Claude encounters new common browser tasks during ticket testing, new action scripts can be added to the library. The pattern for adding a new script:
1. Claude performs a task via Claude-in-Chrome
2. User recognizes it as a repeatable action
3. A new script is created in `scripts/testing/actions/` following the existing conventions
4. Script is registered in the selector registry if it introduces new selectors

**6C. Selector Auto-Discovery** (future)

When a selector breaks, Claude can:
1. Navigate to the page using an action script
2. Inspect the DOM for similar elements (data-testid, class patterns)
3. Propose updated selectors
4. Update the registry after user confirmation

---

### Phase 7: Whistle (Placeholder)

Guest Experience (Whistle) testing infrastructure — not implemented yet. When needed:
- `gx-whistle-guest` already has Playwright E2E tests (`e2e/check-in.spec.ts`, `e2e/guestbook.spec.ts`, `e2e/login.spec.ts`)
- Integration would follow the same pattern as BE: local dev server + extension/redirect mechanism
- The existing Playwright config runs against a mock server (`npm run test:mock-server`)
- Future work: add staging target support and integrate into `test-ticket` flow

---

## Additional Improvement Areas (Confirmed)

1. **Feature flag awareness** — YES. When a ticket requires specific feature flags, set them via browser extension overrides (MFD Frontend Utility or BE Dev Tools). Do NOT modify flags in LaunchDarkly itself — changes stay browser-local only.
2. **Console error monitoring** — YES. During all test flows, capture JS console errors/warnings and include them in the test report. Useful for catching regressions beyond what's visually obvious.
3. **Network request validation** — YES. During test flows, monitor network traffic (via browser console or CDP) to verify API calls hit correct endpoints and return no 4xx/5xx. Report failures.
4. **Multi-property testing** — ASK USER. Default to testing on a single property. Before running against multiple properties, ask the user if they want multi-property coverage for this ticket.

## Test Reporting

**Location:** `.test-reports/` (hidden folder in workspace root, gitignored)

**Subfolder naming:** `[yyyy-mm-dd]-[HHmmss]-[ticket-id]-[short-description]`
- Example: `2026-06-10-143022-paym-1234-payment-form-validation`
- If no ticket: `2026-06-10-143022-manual-dashboard-smoke-test`

**Contents per report:**
```
.test-reports/2026-06-10-143022-paym-1234-payment-form-validation/
├── test-report.html      # Generated from template, auto-opened in browser
├── screenshot-01-loaded.png
├── screenshot-02-after-click.png
└── ...
```

**HTML report template:** A standalone HTML template file (`scripts/testing/report-template.html`) that:
- Accepts JSON test results + screenshot paths as input
- Renders: test name, pass/fail per step, timestamps, screenshots inline
- Includes clickable links to the staging URLs tested (full page-specific URLs)
- Is generated programmatically by a script (NOT by Claude prompts each time)
- Auto-opens in the default browser after generation

**Report generator:** `scripts/testing/generate-report.js` — takes JSON input, populates template, writes `test-report.html`, opens it.

## CI Scope

Local execution only for now. No GitHub Actions workflows. If CI is desired later, the framework can be extended — parameterized URLs and env-based config will be used where naturally beneficial, but no CI-specific abstractions.

## implement-ticket Integration (Planned, Not Built)

When ready to connect:
- `implement-ticket` Phase 5 (Monitor) would gain an optional Phase 5.5 (Verify)
- After CI passes on all PRs, optionally invoke `test-ticket` with the Jira ticket ID
- `test-ticket` navigates to the correct page, verifies it loads, captures screenshots and console output
- If navigation succeeds with no errors → report success in the summary
- If navigation fails or console errors detected → flag for manual review, include test report link
- User can opt in via `--verify` flag on `implement-ticket`

## Potential Future Areas (Not In Scope Yet)

- Visual regression / screenshot diff
- Performance tracking (page load times)
- Cross-browser testing (Firefox/Safari)
- CI integration (GitHub Actions)
- These can be revisited later.

---

## Implementation Order

| Priority | Phase | Effort | Why First |
|----------|-------|--------|-----------|
| 1 | 1A: Page load detection | Medium | Everything else depends on knowing when a page is ready |
| 2 | 1B: Extension verification | Medium | Required for pre-merge testing flows |
| 3 | 1D: Selector registry | Medium | Foundation for all action scripts |
| 4 | 4A: MFD navigation/action scripts | Large | Core automation — the main deliverable for daily use |
| 5 | 2A: Page navigator (wraps action scripts) | Medium | Combines load detection + navigation into one tool |
| 6 | 2B: Ticket→page mapping | Medium | Required for test-ticket skill |
| 7 | 2C: Visual inspection prompt | Small | Standardizes the manual verification UX |
| 8 | Test report template + generator | Medium | Needed before test-ticket can produce useful output |
| 9 | Feature flag awareness (extensions) | Medium | Needed for testing flagged features |
| 10 | Console + network monitoring | Medium | Catches non-visual regressions |
| 11 | 3A-C: Test data management | Medium | Improves test reliability |
| 12 | 5A-B: test-ticket skill | Large | The orchestrator that ties it all together |
| 13 | 4B-C: BE + PBL action scripts | Medium | Extends coverage to other apps |
| 14 | 1C: Staging health check | Small | Low importance — staging is usually up |
| 15 | 6A-C: Maintenance/evolution | Ongoing | Keeps everything working over time |
| — | implement-ticket integration | Medium | Planned only, build when both skills are stable |

---

## Verification Plan

After implementation, verify by:

1. **Action scripts**: Run each MFD navigation script individually (login, navigate-to-page, open-reservation, etc.) → confirm they work against staging and report correct status
2. **Page detection**: Use action scripts to navigate to each major MFD page → confirm load detection correctly identifies LOADED/ERROR/LOADING/BLANK states
3. **Extension verification**: Test with MFD Frontend Utility on/off → confirm detection correctly identifies active/inactive state
4. **test-ticket flow (staged)**: Run `test-ticket` against a known "Staged" ticket → confirm it picks staging, identifies the correct page, navigates there, prompts user for inspection
5. **test-ticket flow (pre-merge)**: Run against an "In Progress" ticket with local changes → confirm it checks Docker containers, verifies extension, navigates with local code
6. **PBL flow**: Run against a PBL-related ticket → confirm it starts psw, creates PBL, navigates to PBL page, verifies payment form
7. **BE flow**: Run against a booking engine ticket → confirm it starts npm, verifies BE Dev Tools, navigates to booking engine
8. **Report generation**: After any test-ticket run → confirm HTML report generates correctly with screenshots, URLs, and auto-opens in browser

---

## Testing the Workspace Scripts Themselves

The action scripts, page detection library, and report generator are themselves code that should be tested. Since these are small, deterministic scripts (not AI-driven), they're well-suited to standard automated testing.

**What to test:**

- **Page detection library** (`scripts/testing/page-detection.js`): Unit tests with mocked DOM states. Feed it HTML fragments representing LOADED, ERROR, LOADING, BLANK, and AUTH_REQUIRED states → verify it returns the correct enum. No browser needed.
- **Report generator** (`scripts/testing/generate-report.js`): Unit tests that pass JSON test results in → verify the output HTML contains expected content (screenshots referenced, URLs linked, pass/fail rendered correctly). Snapshot tests for the template output.
- **Staging health check** (`scripts/testing/staging-health.js`): Unit tests with mocked HTTP responses (200, 302, 500, timeout). No actual HTTP needed.
- **Action script argument parsing and error handling**: Each action script should have tests for its argument validation (missing property ID, invalid route, etc.) and error paths (timeout, element not found). These can be unit tests with mocked `chrome-api.js` responses.
- **Workflow scripts**: Integration-style tests that verify the correct action scripts are called in the correct order, with correct arguments passed between them. Mock the underlying action scripts.
- **Ticket-page mapping**: Unit tests that verify the YAML lookup logic: given a Jira component → returns expected routes; given a repo path → returns expected targets; given a payment-sdk-workspaces subpackage path → returns correct granular targets.

**What NOT to test:**

- Don't test that Chrome actually opens, or that staging is actually reachable. Those are integration/E2E concerns that change too often and depend on environment state.
- Don't test Claude-in-Chrome behavior — that's non-deterministic by nature.
- Don't test the test-ticket skill's orchestration logic — that's in a SKILL.md and is Claude-driven.

**Test framework**: Use the existing Vitest setup in this workspace (`vitest.config.ts` already exists). Place tests alongside the scripts: `scripts/testing/__tests__/page-detection.test.ts`, `scripts/testing/__tests__/generate-report.test.ts`, etc.

**Test data**: Use the existing `tests/mock-data/` directory for any test fixtures (mock DOM HTML, mock Jira responses, mock JSON report data).
