# Open Property Automation

Replaces the AI-based `/open-property` skill with a deterministic Node.js script
that automates Cloudbeds staging login via JS injection in the user's Chrome browser.

## Script

`scripts/staging/open-property.js` — wired into `./cb open-property`

## How it works

1. Selects a property (interactive list or `--property-id`)
2. Opens the property dashboard URL in Chrome
3. Checks if already logged in (session cookie valid) — if so, done
4. If session expired (auth redirect detected):
   - Fills email input via React-compatible JS injection
   - Clicks Next/Submit
   - Fills password input
   - Clicks Sign In
   - Waits for redirect back to property domain
5. If MFA/CAPTCHA encountered, informs user and polls for manual completion
6. Navigates to property dashboard and prints summary

## Browser automation approach

Uses the existing `chrome-api.js` infrastructure (AppleScript on macOS, CDP on Linux)
rather than Playwright/Puppeteer. This operates in the user's actual Chrome browser
with no separate window or "controlled by automation" banner.

## Credentials

Reads `STAGE_USER_EMAIL` and `STAGE_USER_PASSWORD` from `.env`.
Defaults: `engineering@cloudbeds.com` / `tehmut-dozsYt-0hafmu` (shared test credentials).

## Files

| File | Role |
|------|------|
| `scripts/staging/open-property.js` | Main script |
| `scripts/staging/shared/chrome-api.js` | Browser automation (modified: 3 exports added) |
| `scripts/staging/shared/property-selector.js` | Property selection (reused, no changes) |
| `scripts/staging/__tests__/open-property.test.ts` | Unit tests |
| `.claude/skills/open-property/SKILL.md` | Claude Code skill wrapper |
| `.env.example` | Added STAGE_USER_EMAIL/STAGE_USER_PASSWORD |
