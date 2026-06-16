# Implementation Session Prompts: UI/Browser/E2E Testing

Prompts to kick off each implementation session for the UI testing capabilities plan.
Plan document: `docs/testing/ui-testing-capabilities-plan.md`
Branch: `feat/ui-testing-capabilities-plan`

---

## Session 1: Foundation + Pattern Establishment

```
/effort high

I'm implementing the UI/browser testing capabilities plan. This is Session 1 of 3.

Read the full plan at docs/testing/ui-testing-capabilities-plan.md — it has all the context, current state analysis, and detailed specs. Stay on the feat/ui-testing-capabilities-plan branch.

This session covers:

**Phase 1: Foundation**
- 1A: Page load detection library (scripts/testing/page-detection.js) — detects LOADING/LOADED/ERROR/AUTH_REQUIRED/BLANK states for MFD, Booking Engine, and PBL. Must work via AppleScript/CDP (matching the existing scripts/staging/open-property.js pattern) and also be exportable as standalone JS for Claude-in-Chrome.
- 1B: Extension state verification — scripts to check if MFD Frontend Utility (front_url cookie) and BE Dev Tools (localhost:3000 responding + redirect active) are activated.
- 1D: Selector registry (.claude/testing/selectors/mfd-pages.yaml) — YAML files mapping MFD pages to routes, loaded indicators, and key element selectors. Populate for all major pages listed in the plan.

**Phase 4A: First few MFD action scripts (establish the pattern)**
- Create scripts/testing/actions/mfd/common/ utilities first (wait-for-load.js, check-extension.js, take-screenshot.js)
- Then create 3-4 representative action scripts to establish the pattern: login.js, navigate-to-page.js, open-dashboard.js, open-reservations.js
- Each script: accepts args, uses page detection, returns JSON result { status, screenshot, url }

**Important context:**
- Read scripts/staging/open-property.js and scripts/staging/shared/chrome-api.js first — these are the existing patterns to follow for browser automation (Node.js + AppleScript on macOS, CDP on Linux).
- Read repos/mfd-common/src/routes/AppRoutes.tsx for route definitions.
- Read repos/mfd-common/src/components/PageLoader/index.tsx and repos/mfd-root/src/features/ErrorReporting/reportCriticalError.ts for load/error detection specifics.
- Do NOT file Jira tickets. Everything is local.
- Commit changes as you go. Stay on feat/ui-testing-capabilities-plan.

After completing each piece, check the Session 1 checkbox in the plan doc header.
```

---

## Session 2: Remaining Action Scripts + BE/PBL Scripts

```
/effort high

I'm implementing the UI/browser testing capabilities plan. This is Session 2 of 3.

Read the full plan at docs/testing/ui-testing-capabilities-plan.md. Stay on the feat/ui-testing-capabilities-plan branch.

Session 1 already built:
- Page load detection library (scripts/testing/page-detection.js)
- Extension state verification scripts
- Selector registry (.claude/testing/selectors/mfd-pages.yaml)
- Common utilities (wait-for-load.js, check-extension.js, take-screenshot.js)
- Pattern-establishing scripts (login.js, navigate-to-page.js, open-dashboard.js, open-reservations.js)

Read what Session 1 actually created before starting — the file structure and conventions are already established. Follow the same patterns exactly.

This session covers:

**Remaining Phase 4A: All other MFD action scripts**
Build every script listed in the plan under 4A that wasn't created in Session 1. This includes:
- Reservations: open-reservation.js, open-reservation-folio.js, open-reservation-details.js
- Payments: open-payments-overview.js, click-add-payment.js, fill-payment-form.js, open-import-cards.js
- Calendar/Availability: open-calendar.js, open-availability.js
- Settings/Manage: open-manage.js, open-manage-finance.js, open-manage-property.js, open-manage-policies.js, open-manage-accommodations.js, open-manage-segments.js, open-user-profile.js
- Insights/Reports: open-insights.js, open-reports.js
- Other sections: open-housekeeping.js, open-groups-events.js, open-accounting.js, open-inbox.js, open-tickets.js, open-spaces.js, open-government.js, open-utilities-documents.js

**Workflow scripts** (scripts/testing/actions/mfd/workflows/)
- reservation-to-folio.js, reservation-add-payment.js, settings-finance.js, settings-accommodations.js, settings-policies.js
- Remember: workflows never include login, must be generic (not ticket-specific), minimal glue code

**Phase 4B: Booking Engine action scripts** (scripts/testing/actions/be/)
- start-dev-server.js, open-booking-engine.js, check-extension.js, select-dates.js, select-room.js, fill-guest-details.js

**Phase 4C: PBL action scripts** (scripts/testing/actions/pbl/)
- start-local-pbl.js, open-pbl-page.js, verify-payment-form.js, fill-test-payment.js

**Phase 2A: Page navigator** (scripts/testing/navigate.js)
- Thin wrapper: accepts target + environment, calls appropriate action scripts, returns combined result

**Important:**
- Follow the exact conventions from Session 1 (JSON result format, argument handling, chrome-api.js usage).
- Most scripts will be simple — they're navigation macros, not complex logic. Don't over-engineer.
- Read scripts/staging/shared/chrome-api.js if you need a refresher on the AppleScript/CDP API.
- For BE scripts, also read repos/bookingengine-front/package.json to understand the dev server setup.
- For PBL scripts, the ./psw CLI lives at repos/payment-sdk-workspaces/psw.
- Do NOT file Jira tickets. Commit as you go. Stay on the branch.

After completing, check the Session 2 checkbox in the plan doc header.
```

---

## Session 3: Reports, test-ticket Skill, and Unit Tests

```
/effort high

I'm implementing the UI/browser testing capabilities plan. This is Session 3 of 3.

Read the full plan at docs/testing/ui-testing-capabilities-plan.md. Stay on the feat/ui-testing-capabilities-plan branch.

Sessions 1-2 already built:
- Page load detection library, extension verification, selector registry
- Full library of MFD/BE/PBL action scripts and workflow scripts
- Page navigator wrapper (scripts/testing/navigate.js)

Read what Sessions 1-2 actually created before starting — understand the file structure, conventions, and APIs.

This session covers:

**Test Reporting**
- HTML report template (scripts/testing/report-template.html) — standalone HTML that renders test results with inline screenshots, pass/fail per step, timestamps, clickable staging URLs. Must look clean and professional.
- Report generator (scripts/testing/generate-report.js) — accepts JSON input, populates template, writes test-report.html to .test-reports/[date]-[ticket]-[desc]/ subfolder, auto-opens in browser via `open` command.
- Add .test-reports/ to .gitignore if not already there.

**Phase 2B: Ticket-page mapping**
- Create .claude/testing/ticket-page-map.yaml with the full mapping table from the plan (Jira components, labels, and repo paths → test targets).
- Create a small lookup utility (scripts/testing/ticket-page-lookup.js) that reads the YAML and resolves signals to targets.

**Phase 5A: test-ticket skill** (.claude/skills/test-ticket/SKILL.md)
- The master orchestrator. Follow the 9-step flow in the plan exactly: PARSE → CLASSIFY → ENVIRONMENT → PREREQUISITES → NAVIGATE → OPEN IN BROWSER → INSPECT → INTERACT → REPORT.
- This is a skill file (SKILL.md), not a script. It instructs Claude on the workflow, referencing the action scripts and tools built in Sessions 1-2.
- Include the environment selection logic from the plan (ticket status → staging/prod recommendation).
- Include all prerequisite scenarios (MFD, MFD+payment-tokenization, BE, BE+payment-sdk, PBL).

**Unit Tests** (using existing Vitest setup)
- scripts/testing/__tests__/page-detection.test.ts — mocked DOM states → correct status enum
- scripts/testing/__tests__/generate-report.test.ts — JSON input → correct HTML output
- scripts/testing/__tests__/ticket-page-lookup.test.ts — signal lookups → correct targets
- scripts/testing/__tests__/staging-health.test.ts — mocked HTTP → correct results (if 1C was built)
- Action script argument validation tests (at least for the core scripts: login, navigate-to-page, open-reservation)

**Also create Phase 1C if not done yet:**
- Staging health check (scripts/testing/staging-health.js) — simple HTTP checks, low priority

**Important:**
- The test-ticket skill is the capstone — it ties everything together. Make sure it correctly references all the scripts and tools from Sessions 1-2 by their actual file paths.
- The report template should be self-contained HTML (inline CSS, no external dependencies). It will be opened directly in the browser.
- Do NOT file Jira tickets. Commit as you go. Stay on the branch.

After completing, check the Session 3 checkbox in the plan doc header. Then update the plan doc to mark the overall implementation as complete.
```
