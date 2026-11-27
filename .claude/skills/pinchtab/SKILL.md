---
name: pinchtab
description: >
  Browser automation via PinchTab CLI. Use for reading web pages, scraping docs,
  filling forms, verifying UI in test environments, and running JS in page context. Uses
  accessibility-tree snapshots (~800 tok/page) instead of screenshots (~10K+).
when_to_use: >
  browse web page, read documentation, scrape page, fill form, check a test environment,
  verify UI, open URL, read page content, browser automation, web scraping,
  check website
allowed-tools: Bash
---

# PinchTab Browser Automation

PinchTab controls Chrome via CLI using accessibility-tree snapshots instead of
screenshots. It reuses your real Chrome profiles, so logins to your test
environments and Slack are already available.

## Quick start

```bash
# Navigate and read a page
pinchtab nav "https://example.com"
pinchtab snap --interactive --max-tokens 2000

# Extract just the text content
pinchtab text

# Click, fill, type
pinchtab click "Submit"
pinchtab fill "Email" "user@example.com"
pinchtab keyboard --type "some text"
```

## Token-efficient patterns

**Use `--snap-diff` after actions** to see only what changed:
```bash
pinchtab nav "https://example.com"
pinchtab snap --interactive --max-tokens 2000   # full snapshot
pinchtab click "Load More"
pinchtab snap --diff                             # only changed elements
```

**Use `--interactive` to filter** to only actionable elements + headings:
```bash
pinchtab snap --interactive --max-tokens 1500
```

**Cap token usage** with `--max-tokens`:
```bash
pinchtab snap --max-tokens 1000
```

## Command reference

| Command | Purpose |
|---------|---------|
| `pinchtab nav <url>` | Navigate to URL |
| `pinchtab snap` | Accessibility tree snapshot |
| `pinchtab snap --interactive` | Interactive elements only |
| `pinchtab snap --diff` | Only changed elements |
| `pinchtab text` | Extract full page text |
| `pinchtab click "label"` | Click by visible text |
| `pinchtab fill "label" "value"` | Fill form field |
| `pinchtab keyboard --type "text"` | Type text into focused element |
| `pinchtab press Enter` | Press a key |
| `pinchtab select "label" "option"` | Select dropdown option |
| `pinchtab check "label"` | Check checkbox |
| `pinchtab eval 'expression'` | Run JavaScript |
| `pinchtab console` | Read console output |
| `pinchtab console \| grep ERROR` | Filter to errors |
| `pinchtab network` | List network requests |
| `pinchtab network \| grep "4[0-9]\\|5[0-9]"` | Filter to failures |
| `pinchtab wait --text "expected"` | Wait for text to appear |
| `pinchtab wait --timeout 5000` | Wait with custom timeout |
| `pinchtab tab` | List open tabs |
| `pinchtab tab <id>` | Switch to tab |
| `pinchtab screenshot` | Take screenshot (use sparingly) |
| `pinchtab scroll --direction down` | Scroll page |
| `pinchtab frame --name "iframe"` | Scope into iframe |
| `pinchtab frame --top` | Return to main frame |
| `pinchtab find "query"` | Find elements by description |
| `pinchtab storage` | Manage browser storage |
| `pinchtab upload "selector" "file"` | Upload a file |

## Test-environment patterns

```bash
# Check a staging or local page loads correctly
pinchtab nav "https://staging.example.com/dashboard"
pinchtab wait --text "Dashboard" --timeout 10000
pinchtab snap --interactive --max-tokens 2000

# Read console errors after page load
pinchtab console --level error

# Check which scripts load (for example micro-frontend remote entries, local vs CDN)
pinchtab eval 'JSON.stringify(Array.from(document.querySelectorAll("script[src]")).map(s=>s.src).filter(s=>s.includes("remoteEntry")))'

# Inspect cookies (for example an override cookie that points the page at a local build)
pinchtab eval 'document.cookie.split(";").join("\\n")'
```

## Reading documentation

```bash
# Read a docs page and extract content
pinchtab nav "https://docs.example.com/api/reference"
pinchtab text

# For long pages, snap interactive elements to find navigation
pinchtab snap --interactive --max-tokens 1000
pinchtab click "Next page"
pinchtab text
```

## Notes

- PinchTab runs against your real Chrome instance with persistent profiles
- No need to log in separately - existing sessions are reused
- If Chrome isn't running, PinchTab launches a managed Chromium instance
- Use `pinchtab quick <url>` for a one-shot navigate + analyze
