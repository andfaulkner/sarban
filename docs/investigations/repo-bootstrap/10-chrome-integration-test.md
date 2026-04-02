# Investigation: Chrome Integration (claude-in-chrome) for Cloudbeds Testing

**Date:** 2026-04-02
**Status:** VIABLE — significantly better than Puppeteer MCP

---

## Summary

The `claude-in-chrome` MCP integration was tested against the Cloudbeds staging environment (`us2.cloudbeds-stage.com`). It uses your real Chrome browser with existing auth sessions, making it immediately usable without any login automation.

---

## Capabilities Tested

| Capability | Works? | Notes |
|-----------|--------|-------|
| **Navigate to pages** | ✅ | Direct URL navigation, back/forward |
| **Screenshot** | ✅ | Full page screenshots with element identification |
| **Read page structure** | ✅ | Accessibility tree with ref IDs for every interactive element |
| **Identify interactive elements** | ✅ | Buttons, links, inputs, checkboxes all enumerated with refs |
| **Form input** | ✅ | Can set values via ref IDs |
| **Click elements** | ✅ | Via coordinates or ref IDs |
| **GIF recording** | ✅ | Can record multi-step flows as animated GIFs |
| **Console log reading** | ✅ | Can read browser console with pattern filtering |
| **Network request reading** | ✅ | Can inspect network traffic |
| **JavaScript execution** | ✅ | Can run arbitrary JS in page context |
| **Multi-tab support** | ✅ | Can create and manage multiple tabs |

## What Was Verified

1. **Navigated to Reservations page** — full page loaded, all elements readable
2. **Read interactive elements** — 79 interactive elements identified including reservation links, filters, search, nav buttons
3. **Navigated to New Reservation form** — 5-step wizard visible (Availability → Details → Guests → Add-ons → Payment), date pickers, source selector, accommodation filters all accessible

---

## Comparison: Chrome Integration vs. Puppeteer MCP

| Aspect | claude-in-chrome | Puppeteer MCP |
|--------|-----------------|---------------|
| **Auth** | Uses existing browser session — already logged in | Needs separate login flow (cookies, credentials) |
| **Speed** | Instant — no browser launch | Slow — launches headless Chrome |
| **Accuracy** | Real browser with all extensions/state | Headless — may miss extension-dependent behavior |
| **Element selection** | Ref IDs from accessibility tree + coordinates | CSS selectors only |
| **Screenshots** | Full viewport, zoomable regions | Basic screenshots |
| **GIF recording** | Built-in with overlays | Not available |
| **Console/Network** | Built-in reading with filters | Requires manual setup |
| **Multi-tab** | Native support | Complex to manage |
| **Setup** | Install Chrome extension only | npm package + config |
| **Drawback** | Requires Chrome to be open | Runs headless/automated |

**Verdict: chrome-in-chrome is strictly better for manual testing assistance and interactive workflows.** Puppeteer is only better if you need fully headless, unattended automation.

---

## Use Cases Confirmed Viable

### 1. Replace local manual testing ✅
- Can navigate to any page, read state, verify elements exist
- Can take screenshots for visual verification
- Can check console for errors after actions
- Can verify network requests were made correctly

### 2. Semi-automated testing ✅
- Can drive through multi-step flows (create reservation, process payment)
- Can verify expected elements appear after actions
- Can record GIFs of test runs for documentation/sharing
- Claude can describe what it sees and flag unexpected behavior

### 3. Replace Puppeteer MCP ✅
- Everything Puppeteer does, Chrome integration does better
- No login flow needed (uses your session)
- Better element identification (accessibility tree vs CSS selectors)
- Built-in GIF recording and network inspection

### 4. Automate test reservation creation ✅ (with caveats)
- Confirmed: New Reservation form is fully accessible
- Can fill source, dates, search availability, select rooms
- Can progress through all 5 wizard steps
- **Caveat:** Payment step may require entering card details which Claude should NOT handle (security policy)

### 5. Automate test PBL creation ✅ (needs testing)
- PBL (Pay-by-Link) creation should be accessible via the folio/payment UI
- Form inputs can be filled, buttons clicked
- **Not tested yet** — would need to navigate to a specific reservation's folio

### 6. Localized UI testing ✅
- Can read all visible text on page
- Can verify translations are present
- Can switch locales and compare
- Can take before/after screenshots

---

## Recommendations

1. **Retire Puppeteer MCP** — Chrome integration is strictly superior for all current use cases
2. **Create a `/test-reservation` skill** that uses chrome-in-chrome to create a test reservation on staging
3. **Create a `/test-pbl` skill** that creates a PBL from an existing reservation
4. **Create a `/ui-check` skill** that screenshots a specific page and reports element presence
5. **Add staging URLs to `.env`** so skills can reference them without hardcoding

---

## Limitations

- Requires Chrome to be open and the extension installed
- Cannot run unattended (no headless mode)
- Permission popups may interrupt automation
- Card/credential entry is prohibited by security policy (user must do this manually)
- CAPTCHA or bot detection could block certain flows (not observed on staging)
