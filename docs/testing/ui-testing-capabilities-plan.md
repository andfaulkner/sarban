# Plan: Improve UI/Browser/E2E Testing Capabilities

## Context

Claude Code in this workspace is currently poor at UI/browser/E2E testing across the MFD ecosystem. The end goal: point Claude at a Jira ticket → it properly tests the change, loads the correct page for manual inspection, prompts the user when ready, and optionally performs the ticket steps interactively.

Preference: "hard" automation (Playwright, Cypress, existing mock/test tools) over Claude-in-Chrome wherever possible.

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
3. **No MFD E2E test suite** — Playwright exists in other repos but not for core MFD frontend
4. **No Jira ticket → test page mapping** — can't determine which page to test for a ticket
5. **No extension state verification** — can't check if MFD Frontend Utility or BE Dev Tools are active
6. **No staging health check** — no pre-test verification that staging is available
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

Implementation: Playwright helper functions that evaluate JS in the browser context and return a typed status enum. Also exportable as standalone JS for Claude-in-Chrome `javascript_tool` usage.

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

**2A. Playwright-Based Page Navigator** (`scripts/testing/navigate.ts`)

A Playwright utility that:
1. Launches browser (or connects to existing Chrome via CDP)
2. Navigates to the correct URL (hash-router aware)
3. Waits for page load detection to report LOADED state
4. Takes a screenshot and returns it
5. Reports any errors/warnings from console

Can operate in two modes:
- **Headless**: For automated tests (Playwright launches its own browser)
- **CDP-attached**: Connects to user's Chrome via `--remote-debugging-port` for manual inspection workflows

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
1. Navigate to page (via 2A)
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

### Phase 4: Automated Testing Framework

**4A. MFD Playwright Test Framework** (`tests/e2e/`)

A new Playwright test project in this workspace for MFD E2E tests:

```
tests/e2e/
├── playwright.config.ts       # Config: staging URLs, timeouts, reporters
├── fixtures/                  # Playwright fixtures (auth state, test properties)
│   ├── auth.setup.ts          # Login + save session state
│   └── test-data.ts           # Property/reservation fixtures
├── helpers/
│   ├── page-detection.ts      # Import from Phase 1A
│   ├── mfd-navigation.ts      # Hash-router navigation helpers
│   └── selectors.ts           # Import from Phase 1D selector registry
├── pages/                     # Page Object Models
│   ├── DashboardPage.ts
│   ├── ReservationsPage.ts
│   ├── PaymentsPage.ts
│   └── ...
└── tests/
    ├── smoke/                 # Quick smoke tests per page (loads, no errors)
    │   ├── dashboard.spec.ts
    │   ├── reservations.spec.ts
    │   └── payments.spec.ts
    ├── flows/                 # Multi-step flow tests
    │   ├── create-reservation.spec.ts
    │   ├── process-payment.spec.ts
    │   └── create-pbl.spec.ts
    └── ticket/                # Claude-generated per-ticket tests (ephemeral)
        └── .gitkeep
```

Key design decisions:
- **Auth setup**: Use Playwright's `storageState` to save session cookies after login, reuse across tests
- **Staging-first**: Tests target staging by default, with URL parameterization for prod
- **Smoke tests**: Every major MFD page gets a smoke test that verifies: loads, no JS errors, key elements visible
- **Flow tests**: Multi-step tests for critical paths (reservation, payment, PBL)
- **Ticket tests**: Ephemeral directory where Claude generates per-ticket Playwright tests (not committed)

**4B. Booking Engine Test Integration**

The `booking-engine-e2e-tests` repo already has Playwright tests. Integrate:
- Import/reference existing `BookingEnginePage` page object
- Add a helper to start `npm start` in `bookingengine-front` before running tests
- Add extension verification (BE Dev Tools active) as a pre-test check

**4C. PBL Playwright Tests**

Add PBL-specific tests:
- Navigate to PBL URL
- Verify payment form renders
- Verify amount and description match
- Test card payment flow (Stripe test card 4242...)
- Verify success/failure states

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
   - Staging health check
   - For pre-merge MFD: verify Docker containers running, MFD Frontend Utility active
   - For pre-merge BE: verify npm start running, BE Dev Tools active
   - For PBL: verify ./psw start running

5. AUTOMATE: Run automated tests (Playwright)
   - Generate a ticket-specific Playwright test from the acceptance criteria
   - Run existing smoke tests for affected pages
   - Run any existing flow tests that cover the ticket's area
   - Report results with screenshots/traces

6. INSPECT: Open page for manual verification
   - Navigate to the correct page in Chrome (via CDP-attached Playwright or open-property)
   - Wait for page load detection to confirm LOADED state
   - Take screenshot, present to user
   - Prompt: "Page is loaded. Please inspect. Ready to proceed?"

7. INTERACT: Perform ticket steps (if user confirms)
   - Walk through acceptance criteria steps
   - Use Claude-in-Chrome for interactive steps
   - Use Playwright for precise form fills / clicks where selectors are known
   - Take screenshots at each step
   - Report pass/fail per AC item

8. REPORT: Summarize results
   - Automated test results
   - Manual inspection notes
   - Screenshots gallery
   - Any issues found
```

**5B. Ticket-Page Mapping Table** (`.claude/testing/ticket-page-map.yaml`)

```yaml
# Maps Jira signals to MFD pages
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

labels:
  "booking-engine": ["BOOKING_ENGINE"]
  "pbl": ["PBL"]
  "pay-by-link": ["PBL"]

repos:
  "mfd-payments": ["/#/cloudbeds_payments"]
  "mfd-folio": ["/#/reservations"]  # folio detail page
  "mfd-heads-and-beds": ["/#/reservations"]
  "mfd-manage": ["/#/manage"]
  "mfd-core": ["/#/dashboard", "/#/reservations"]  # core touches many pages
  "mfd-common": ["/#/dashboard"]  # common = test dashboard as baseline
  "bookingengine-front": ["BOOKING_ENGINE"]
  "payment-sdk-workspaces": ["PBL", "/#/cloudbeds_payments"]
```

---

### Phase 6: Maintenance & Evolution

**6A. Selector Validation Script** (`scripts/testing/validate-selectors.sh`)

Periodic script that:
1. Launches Playwright against staging
2. For each page in the selector registry, navigates and checks if key selectors resolve
3. Reports broken selectors
4. Can be run manually or on a schedule

**6B. Test Suite Growth**

As Claude generates per-ticket tests (Phase 5, step 5), optionally promote useful ones:
- User reviews ephemeral test → says "keep this" → move to `tests/e2e/tests/flows/`
- Over time, the test suite grows from real ticket work

**6C. Selector Auto-Discovery** (future)

When a selector breaks, Claude can:
1. Navigate to the page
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
3. **Network request validation** — YES. During test flows, intercept network traffic (via Playwright) to verify API calls hit correct endpoints and return no 4xx/5xx. Report failures.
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
- `test-ticket` would run in "automated only" mode (no manual inspection prompt) by default
- If automated tests pass → report success in the summary
- If automated tests fail → flag for manual review, include test report link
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
| 2 | 1C: Staging health check | Small | Quick win, prevents wasted time on down staging |
| 3 | 1B: Extension verification | Medium | Required for pre-merge testing flows |
| 4 | 1D: Selector registry | Medium | Foundation for all automated tests |
| 5 | 2A: Playwright navigator | Large | Core automation layer |
| 6 | 2B: Ticket→page mapping | Medium | Required for test-ticket skill |
| 7 | 2C: Visual inspection prompt | Small | Standardizes the manual verification UX |
| 8 | 5.5: Test report template + generator | Medium | Needed before test-ticket can produce useful output |
| 9 | 4A: MFD Playwright framework | Large | The "hard automation" investment |
| 10 | 6A: Feature flag awareness (extensions) | Medium | Needed for testing flagged features |
| 11 | 6B-C: Console + network monitoring | Medium | Catches non-visual regressions |
| 12 | 3A-C: Test data management | Medium | Improves test reliability |
| 13 | 5A-B: test-ticket skill | Large | The orchestrator that ties it all together |
| 14 | 4B-C: BE + PBL tests | Medium | Extends coverage to other apps |
| 15 | 7A-C: Maintenance/evolution | Ongoing | Keeps everything working over time |
| — | 9: implement-ticket integration | Medium | Planned only, build when both skills are stable |

---

## Verification Plan

After implementation, verify by:

1. **Smoke test**: Run `test-ticket` against a known "Staged" ticket → confirm it picks staging, identifies the page, runs smoke test, opens Chrome, prompts user
2. **Pre-merge test**: Run against an "In Progress" ticket with local changes → confirm it checks Docker containers, verifies extension, runs tests with local code
3. **PBL test**: Run against a PBL-related ticket → confirm it starts psw, creates PBL, loads PBL page, verifies payment form
4. **BE test**: Run against a booking engine ticket → confirm it starts npm, verifies BE Dev Tools, runs booking engine tests
5. **Error handling**: Run against a ticket with staging down → confirm health check catches it and reports clearly
6. **Page detection**: Navigate to each major MFD page → confirm load detection correctly identifies LOADED/ERROR/LOADING states
