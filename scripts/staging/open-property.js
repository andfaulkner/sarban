#!/usr/bin/env node
/**
 * Open a Cloudbeds staging (or prod) property dashboard in Chrome.
 *
 * Automates login via JS injection in the user's actual Chrome browser.
 * Skips login if the session is still valid.
 *
 * CLI mode:
 *   node scripts/staging/open-property.js --property-id 177070
 *   node scripts/staging/open-property.js --property-id 529 --env prod
 *
 * Wizard mode (no required args):
 *   node scripts/staging/open-property.js
 *
 * macOS: Uses AppleScript to control Chrome (no special flags needed).
 *        Enable Chrome > View > Developer > Allow JavaScript from Apple Events
 * Linux: Start Chrome with --remote-debugging-port=9222
 */

import { parseArgs } from "node:util";
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { createInterface } from "node:readline";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { runJsInChrome, openInChrome, openChromeTab, getActiveTabUrl, runJsInActiveTab, focusChromeTab, sleep } from "./shared/chrome-api.js";
import { loadProperties } from "./shared/property-selector.js";

const __dirname = dirname(fileURLToPath(import.meta.url));
const WORKSPACE = join(__dirname, "..", "..");

// Colors (stderr only)
const isTTY = process.stderr.isTTY;
const BOLD = isTTY ? "\x1b[1m" : "";
const DIM = isTTY ? "\x1b[2m" : "";
const CYAN = isTTY ? "\x1b[36m" : "";
const GREEN = isTTY ? "\x1b[32m" : "";
const RED = isTTY ? "\x1b[31m" : "";
const YELLOW = isTTY ? "\x1b[33m" : "";
const RESET = isTTY ? "\x1b[0m" : "";

// ---------------------------------------------------------------------------
// Defaults (shared test credentials — not secrets, test environments only)
// ---------------------------------------------------------------------------

const DEFAULT_EMAIL = "engineering@cloudbeds.com";
const DEFAULT_PASSWORD = "tehmut-dozsYt-0hafmu";

// ---------------------------------------------------------------------------
// Arg parsing
// ---------------------------------------------------------------------------

const { values: args } = parseArgs({
  options: {
    "property-id": { type: "string" },
    env: { type: "string", default: "stage" },
    prod: { type: "boolean", default: false },
    email: { type: "string" },
    password: { type: "string" },
    "cdp-port": { type: "string", default: "9222" },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.prod) args.env = "prod";

if (args.help) {
  process.stderr.write(`
${BOLD}open-property${RESET} — Open a staging property dashboard in Chrome

${BOLD}Usage:${RESET}
  node scripts/staging/open-property.js [options]
  ./cb open-property [options]

  With no options, enters interactive mode (property selector).

${BOLD}Options:${RESET}
  --property-id ID    Property ID (skip interactive selection)
  --env ENV           stage (default) or prod
  --prod              Shorthand for --env prod
  --email EMAIL       Override login email (default: STAGE_USER_EMAIL from .env)
  --password PASS     Override login password (default: STAGE_USER_PASSWORD from .env)
  --cdp-port PORT     Chrome DevTools port for Linux (default: 9222)

${BOLD}Examples:${RESET}
  ./cb open-property                              ${DIM}# interactive (staging)${RESET}
  ./cb open-property --prod                       ${DIM}# interactive (prod test properties)${RESET}
  ./cb open-property --property-id 177070         ${DIM}# direct${RESET}
  ./cb open-property --property-id 529 --env prod ${DIM}# prod property${RESET}

${BOLD}Credentials:${RESET}
  Reads STAGE_USER_EMAIL and STAGE_USER_PASSWORD from .env.
  Defaults: engineering@cloudbeds.com (shared test credentials).

${BOLD}Prerequisites (macOS):${RESET}
  Chrome > View > Developer > Allow JavaScript from Apple Events
`);
  process.exit(0);
}

// ---------------------------------------------------------------------------
// Env helpers
// ---------------------------------------------------------------------------

export function readEnvVar(name, fallback) {
  const envPath = join(WORKSPACE, ".env");
  if (!existsSync(envPath)) return fallback;
  const content = readFileSync(envPath, "utf-8");
  const match = content.match(new RegExp(`^${name}=(.*)$`, "m"));
  return match ? match[1].trim() : fallback;
}

function getEmail() {
  return args.email || readEnvVar("STAGE_USER_EMAIL", DEFAULT_EMAIL);
}

function getPassword() {
  return args.password || readEnvVar("STAGE_USER_PASSWORD", DEFAULT_PASSWORD);
}

// ---------------------------------------------------------------------------
// URL / domain helpers
// ---------------------------------------------------------------------------

const AUTH_PATTERNS = [
  "auth.cloudbeds-stage.com",
  "auth.cloudbeds.com",
  "signin.cloudbeds-stage.com",
  "signin.cloudbeds.com",
  "/auth/login",
];

export function isAuthUrl(url) {
  if (!url) return false;
  return AUTH_PATTERNS.some((p) => url.includes(p));
}

export function isDashboardLoaded(url, propertyId) {
  if (!url || !propertyId) return false;
  return url.includes("/connect/") && url.includes(propertyId);
}

export function getBroadDomain(env) {
  const e = (env || "stage").toLowerCase();
  return e === "prod" || e === "production" ? "cloudbeds.com" : "cloudbeds-stage.com";
}

export function getSigninDomain(env) {
  const e = (env || "stage").toLowerCase();
  return e === "prod" || e === "production"
    ? "signin.cloudbeds.com"
    : "signin.cloudbeds-stage.com";
}

// ---------------------------------------------------------------------------
// Favourites
// ---------------------------------------------------------------------------

const FAVOURITES_FILE = join(WORKSPACE, "tmp", ".favourite-properties");

export function loadFavourites() {
  try {
    if (!existsSync(FAVOURITES_FILE)) return new Set();
    return new Set(
      readFileSync(FAVOURITES_FILE, "utf-8")
        .split("\n")
        .map((l) => l.trim())
        .filter(Boolean),
    );
  } catch {
    return new Set();
  }
}

export function saveFavourites(favourites) {
  const dir = dirname(FAVOURITES_FILE);
  if (!existsSync(dir)) mkdirSync(dir, { recursive: true });
  writeFileSync(FAVOURITES_FILE, [...favourites].join("\n") + "\n");
}

function sortWithFavourites(properties, favourites) {
  const favs = properties.filter((p) => favourites.has(p.propertyId));
  const rest = properties.filter((p) => !favourites.has(p.propertyId));
  return [...favs, ...rest];
}

// ---------------------------------------------------------------------------
// Fuzzy search
// ---------------------------------------------------------------------------

export function fuzzyMatch(text, pattern) {
  if (!pattern) return true;
  const lower = text.toLowerCase();
  const query = pattern.toLowerCase();
  return lower.includes(query);
}

function filterProperties(properties, query) {
  if (!query) return properties;
  return properties.filter((p) =>
    fuzzyMatch(
      `${p.name} ${p.gateway} ${p.country} ${p.propertyId} ${p.region}`,
      query,
    ),
  );
}

// ---------------------------------------------------------------------------
// Interactive TUI property selector (arrow keys, search, favourites)
// ---------------------------------------------------------------------------

function buildTags(property) {
  const tags = [];
  if (property.pbl) tags.push("PBL");
  if (property.cashDrawer) tags.push("CshD");
  if (property.arLedger) tags.push("AR");
  if (property.whistle) tags.push("Whi");
  if (property.hts) tags.push("HTS");
  if (property.terminal) tags.push("Trm");
  return tags.join(",");
}

function getTerminalSize() {
  return {
    rows: process.stderr.rows || 24,
    cols: process.stderr.columns || 80,
  };
}

export function interactivePropertySelector(allProperties) {
  return new Promise((resolve, reject) => {
    if (!process.stdin.isTTY) {
      reject(new Error("Interactive mode requires a terminal"));
      return;
    }

    const favourites = loadFavourites();
    let searchText = "";
    let sorted = sortWithFavourites(allProperties, favourites);
    let filtered = sorted;
    let selected = 0;
    let scrollOffset = 0;

    const STAR = isTTY ? "\x1b[33m★\x1b[0m" : "*";
    const STAR_EMPTY = " ";

    function refilter() {
      const base = sortWithFavourites(allProperties, favourites);
      filtered = filterProperties(base, searchText);
      if (selected >= filtered.length) selected = Math.max(0, filtered.length - 1);
      adjustScroll();
    }

    function adjustScroll() {
      const { rows } = getTerminalSize();
      const visibleRows = rows - 7; // header + search + legend + footer
      if (selected < scrollOffset) scrollOffset = selected;
      if (selected >= scrollOffset + visibleRows) scrollOffset = selected - visibleRows + 1;
      if (scrollOffset < 0) scrollOffset = 0;
    }

    function draw() {
      const { rows, cols } = getTerminalSize();
      const visibleRows = Math.max(1, rows - 7);

      // Move to top-left and clear
      process.stderr.write("\x1b[H\x1b[2J");

      process.stderr.write(`\n${BOLD}Select a property${RESET}`);
      if (filtered.length !== allProperties.length) {
        process.stderr.write(` (${filtered.length}/${allProperties.length})`);
      } else {
        process.stderr.write(` (${allProperties.length})`);
      }
      process.stderr.write("\n");

      // Search box
      if (searchText) {
        process.stderr.write(`  ${DIM}Search:${RESET} ${searchText}\n`);
      } else {
        process.stderr.write(`  ${DIM}Type to search...${RESET}\n`);
      }

      // Property list
      const end = Math.min(scrollOffset + visibleRows, filtered.length);
      for (let i = scrollOffset; i < end; i++) {
        const p = filtered[i];
        const isFav = favourites.has(p.propertyId);
        const star = isFav ? STAR : STAR_EMPTY;
        const name = p.name.length > 38 ? p.name.slice(0, 35) + "..." : p.name;
        const gw = p.gateway.length > 28 ? p.gateway.slice(0, 25) + "..." : p.gateway.padEnd(28);
        const tags = buildTags(p);
        const meta = `${p.region.padEnd(4)} ${gw} ${p.country.padEnd(3)} ${DIM}${tags}${RESET}`;

        if (i === selected) {
          process.stderr.write(`  ${CYAN}${BOLD}▸${RESET} ${star} ${CYAN}${BOLD}${name.padEnd(38)}${RESET} ${meta}\n`);
        } else {
          process.stderr.write(`    ${star} ${name.padEnd(38)} ${DIM}${p.region.padEnd(4)} ${gw} ${p.country.padEnd(3)}${RESET} ${DIM}${tags}${RESET}\n`);
        }
      }

      // Pad remaining rows
      for (let i = end - scrollOffset; i < visibleRows; i++) {
        process.stderr.write("\n");
      }

      // Legend + footer
      process.stderr.write(`  ${DIM}Tags: PBL=Pay By Link  CshD=Cash Drawer  AR=AR Ledger  Whi=Whistle  HTS  Trm=Terminal${RESET}\n`);
      process.stderr.write(`  ${DIM}↑/↓ Navigate  Enter Select  Tab ★Favourite  Esc Quit  Type to search${RESET}`);
    }

    // Enter alternate screen buffer, hide cursor, raw mode
    process.stderr.write("\x1b[?1049h");
    process.stderr.write("\x1b[?25l");
    process.stdin.setRawMode(true);
    process.stdin.resume();
    process.stdin.setEncoding("utf-8");

    function cleanup() {
      process.stderr.write("\x1b[?25h");   // show cursor
      process.stderr.write("\x1b[?1049l"); // exit alternate screen
      try { process.stdin.setRawMode(false); } catch { /* already closed */ }
      process.stdin.pause();
      process.stdin.removeListener("data", onKey);
    }

    function onKey(data) {
      if (data === "\x1b[A") {
        // Up arrow
        selected = Math.max(0, selected - 1);
        adjustScroll();
      } else if (data === "\x1b[B") {
        // Down arrow
        selected = Math.min(filtered.length - 1, selected + 1);
        adjustScroll();
      } else if (data === "\r") {
        // Enter — select
        if (filtered.length === 0) return;
        const chosen = filtered[selected];
        cleanup();
        process.stderr.write(
          `\n${GREEN}Selected:${RESET} ${chosen.name} (${chosen.gateway}, ${chosen.country})\n\n`,
        );
        resolve(chosen);
      } else if (data === "\x1b" || data === "\x03") {
        // Escape or Ctrl+C — quit
        cleanup();
        reject(new Error("Cancelled"));
      } else if (data === "\t") {
        // Tab — toggle favourite
        if (filtered.length === 0) return;
        const p = filtered[selected];
        if (favourites.has(p.propertyId)) {
          favourites.delete(p.propertyId);
        } else {
          favourites.add(p.propertyId);
        }
        saveFavourites(favourites);
        refilter();
      } else if (data === "\x7f" || data === "\b") {
        // Backspace
        if (searchText.length > 0) {
          searchText = searchText.slice(0, -1);
          refilter();
        }
      } else if (data.length === 1 && data >= " ") {
        // Printable character (search)
        searchText += data;
        refilter();
      }
      draw();
    }

    process.stdin.on("data", onKey);
    draw();
  });
}

// ---------------------------------------------------------------------------
// JS snippet builders
// ---------------------------------------------------------------------------

function escapeJsString(s) {
  return s
    .replace(/\\/g, "\\\\")
    .replace(/'/g, "\\'")
    .replace(/"/g, '\\"')
    .replace(/\n/g, "\\n")
    .replace(/\r/g, "\\r");
}

export function buildUrlCheckJs() {
  return `
    window.__cbResult = document.location.href;
    window.__cbDone = true;
  `.trim();
}

export function buildSessionCheckJs() {
  return `
    (function() {
      var loc = document.location.href;
      var hasAuth = !!(document.querySelector('input[type="password"]') ||
                       document.querySelector('input[name="username"]') ||
                       document.querySelector('#username'));
      if (loc.indexOf('signin.') !== -1 || loc.indexOf('/auth/login') !== -1 || loc.indexOf('/authorize') !== -1) {
        return 'auth-redirect';
      } else if (hasAuth) {
        return 'auth-form';
      } else {
        return 'ok:' + loc;
      }
    })();
  `.trim();
}

export function buildDashboardContentCheckJs() {
  return `
    (function() {
      var title = document.title || '';
      var isLoading = title === 'Loading ...' || title === 'Loading...';
      if (isLoading) return 'still-loading';
      var hasError = !!(document.querySelector('[class*="error"]') && document.querySelector('[class*="error"]').textContent.indexOf('Compiled with problems') !== -1);
      var hasMaintenance = !!(document.body && document.body.textContent.indexOf('System Maintenance') !== -1);
      if (hasError || hasMaintenance) return 'error-page';
      if (title.indexOf('Dashboard') !== -1 || title.indexOf('Reservation') !== -1) return 'dashboard-loaded';
      var hasSidebar = !!(document.querySelector('#sidebar, [class*="sidebar"], nav[class*="Nav"], [data-testid="sidebar"]'));
      if (hasSidebar) return 'dashboard-loaded';
      return 'unknown';
    })();
  `.trim();
}

export function buildWaitForElementJs(selectors) {
  const sel = escapeJsString(selectors);
  return `
    (function() {
      var el = document.querySelector('${sel}');
      window.__cbResult = el ? 'found' : 'not-found';
      window.__cbDone = true;
    })();
  `.trim();
}

export function buildEmailFillJs(email) {
  const escaped = escapeJsString(email);
  return `
    (function() {
      var input = document.querySelector('input[type="email"], input[name="email"], input[id*="email"], input[name="username"], #username');
      if (!input) { window.__cbResult = 'ERROR:no-email-input'; window.__cbDone = true; return; }
      var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      setter.call(input, '${escaped}');
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
      var btn = document.querySelector('button[type="submit"], input[type="submit"]');
      if (btn) btn.click();
      window.__cbResult = 'email-submitted';
      window.__cbDone = true;
    })();
  `.trim();
}

export function buildPasswordFillJs(password) {
  const escaped = escapeJsString(password);
  return `
    (function() {
      var input = document.querySelector('input[type="password"]');
      if (!input) { window.__cbResult = 'ERROR:no-password-input'; window.__cbDone = true; return; }
      var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
      setter.call(input, '${escaped}');
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
      var btn = document.querySelector('button[type="submit"], input[type="submit"]');
      if (btn) btn.click();
      window.__cbResult = 'password-submitted';
      window.__cbDone = true;
    })();
  `.trim();
}

export function buildNavigateJs(url) {
  const escaped = escapeJsString(url);
  return `
    window.location.href = '${escaped}';
    window.__cbResult = 'navigating';
    window.__cbDone = true;
  `.trim();
}

// ---------------------------------------------------------------------------
// Polling helpers
// ---------------------------------------------------------------------------

async function pollForElement(selectors, domain, opts = {}) {
  const { timeoutMs = 10_000, intervalMs = 500, cdpPort } = opts;
  const maxAttempts = Math.ceil(timeoutMs / intervalMs);

  for (let i = 0; i < maxAttempts; i++) {
    try {
      const result = await runJsInChrome(buildWaitForElementJs(selectors), domain, { cdpPort });
      if (result === "found") return true;
    } catch {
      // Tab might not be ready yet
    }
    await sleep(intervalMs);
  }
  return false;
}

async function getCurrentUrl(domain, opts = {}) {
  try {
    return await runJsInChrome(buildUrlCheckJs(), domain, { cdpPort: opts.cdpPort });
  } catch {
    return null;
  }
}

async function waitForUrlChange(domain, check, opts = {}) {
  const { timeoutMs = 15_000, intervalMs = 1_000, cdpPort } = opts;
  const maxAttempts = Math.ceil(timeoutMs / intervalMs);

  for (let i = 0; i < maxAttempts; i++) {
    const url = await getCurrentUrl(domain, { cdpPort });
    if (url && check(url)) return url;
    await sleep(intervalMs);
  }
  return null;
}

// ---------------------------------------------------------------------------
// Property resolution
// ---------------------------------------------------------------------------

function resolvePropertyFromCsv(propertyId, env) {
  const allProperties = loadProperties();
  const envFilter = (env || "stage").toLowerCase();

  const match = allProperties.find((p) => {
    if (p.propertyId !== propertyId) return false;
    if (envFilter === "prod" || envFilter === "production") {
      return p.env === "Prod";
    }
    return p.env === "Stage";
  });

  return match || null;
}

function buildDashboardUrl(property) {
  return `${property.url}#/dashboard`;
}

// ---------------------------------------------------------------------------
// Login flow
// ---------------------------------------------------------------------------

async function performLogin(domain, email, password, opts = {}) {
  const { cdpPort } = opts;

  process.stderr.write(`  ${DIM}Waiting for login page...${RESET}\n`);
  const emailReady = await pollForElement(
    'input[type="email"], input[name="email"], input[id*="email"], input[name="username"], #username',
    domain,
    { timeoutMs: 10_000, cdpPort },
  );

  if (!emailReady) {
    throw new Error(
      "Could not find email input on login page. The page structure may have changed.\n" +
      "Please log in manually in Chrome, then re-run this command.",
    );
  }

  // Fill email and click Next
  process.stderr.write(`  ${DIM}Entering email...${RESET}\n`);
  const emailResult = await runJsInChrome(buildEmailFillJs(email), domain, { cdpPort });
  if (emailResult && emailResult.startsWith("ERROR:")) {
    throw new Error(`Login failed: ${emailResult}`);
  }

  // Wait for password page
  await sleep(2000);

  process.stderr.write(`  ${DIM}Waiting for password field...${RESET}\n`);
  const pwReady = await pollForElement('input[type="password"]', domain, {
    timeoutMs: 10_000,
    cdpPort,
  });

  if (!pwReady) {
    throw new Error(
      "Could not find password input. The login page may require SSO or have changed.\n" +
      "Please log in manually in Chrome, then re-run this command.",
    );
  }

  // Fill password and click Sign In
  process.stderr.write(`  ${DIM}Entering password...${RESET}\n`);
  const pwResult = await runJsInChrome(buildPasswordFillJs(password), domain, { cdpPort });
  if (pwResult && pwResult.startsWith("ERROR:")) {
    throw new Error(`Login failed: ${pwResult}`);
  }

  // Wait for redirect away from auth
  process.stderr.write(`  ${DIM}Waiting for login to complete...${RESET}\n`);
  const postLoginUrl = await waitForUrlChange(
    domain,
    (url) => !isAuthUrl(url),
    { timeoutMs: 15_000, cdpPort },
  );

  if (!postLoginUrl) {
    // Still on auth page — could be MFA/CAPTCHA or login error
    const currentUrl = await getCurrentUrl(domain, { cdpPort });

    if (isAuthUrl(currentUrl)) {
      process.stderr.write(
        `\n${YELLOW}${BOLD}  Login requires additional verification.${RESET}\n` +
        `  Please complete it in Chrome.\n` +
        `  ${DIM}Waiting for login to finish (up to 2 minutes)...${RESET}\n\n`,
      );

      const manualUrl = await waitForUrlChange(
        domain,
        (url) => !isAuthUrl(url),
        { timeoutMs: 120_000, intervalMs: 2_000, cdpPort },
      );

      if (!manualUrl) {
        throw new Error(
          "Login did not complete within 2 minutes.\n" +
          "Please log in manually and re-run this command.",
        );
      }

      return manualUrl;
    }
  }

  return postLoginUrl;
}

// ---------------------------------------------------------------------------
// Main open-property logic
// ---------------------------------------------------------------------------

async function openProperty({ property, email, password, cdpPort }) {
  const dashboardUrl = buildDashboardUrl(property);
  const propertyDomain = property.domain; // e.g., "us2.cloudbeds-stage.com"
  const broadDomain = getBroadDomain(property.env === "Prod" ? "prod" : "stage");

  process.stderr.write(`\n${BOLD}Opening property${RESET}\n`);
  process.stderr.write(`  ${property.name} (${property.propertyId})\n`);
  process.stderr.write(`  ${CYAN}${dashboardUrl}${RESET}\n\n`);

  // Try to reuse an existing tab with this property
  const existingTab = focusChromeTab(`/connect/${property.propertyId}`, { cdpPort });
  if (existingTab && isDashboardLoaded(existingTab, property.propertyId)) {
    // Tab URL looks right, but verify the page actually has a live session.
    // AppleScript's URL of tab can be stale — the SPA may have redirected
    // to auth or the page may show an error. Use runJsInActiveTab to check
    // the exact tab we just focused (not a random domain-matched tab).
    process.stderr.write(`  ${DIM}Verifying session...${RESET}\n`);
    let sessionValid = false;
    try {
      await sleep(500);
      const actualUrl = getActiveTabUrl();
      if (actualUrl && isAuthUrl(actualUrl)) {
        sessionValid = false;
      } else {
        const check = runJsInActiveTab(buildSessionCheckJs());
        if (check && check.startsWith("ok:")) {
          // URL looks fine — now verify the page actually rendered dashboard content
          const hasContent = runJsInActiveTab(buildDashboardContentCheckJs());
          sessionValid = hasContent === "dashboard-loaded";
        }
      }
    } catch {
      sessionValid = false;
    }

    if (sessionValid) {
      process.stderr.write(`  ${GREEN}Focused existing tab!${RESET}\n`);
      printSummary(property, dashboardUrl);
      return;
    }
    process.stderr.write(`  ${YELLOW}Tab found but session not valid — reloading...${RESET}\n`);
  }

  // Open Chrome to the dashboard URL
  process.stderr.write(`  ${DIM}Opening in Chrome...${RESET}\n`);
  if (existingTab) {
    // Tab exists but might be on a different page — navigate it
    openInChrome(dashboardUrl);
  } else {
    openInChrome(dashboardUrl);
  }

  // Poll the ACTIVE tab's URL directly (not via JS injection).
  // openInChrome makes the new tab active, so getActiveTabUrl() reads
  // exactly the tab we just opened — not a stale tab on the same domain.
  // This avoids the bug where runJsInChrome's domain-substring match
  // finds an older auth tab instead of the newly opened dashboard tab.
  process.stderr.write(`  ${DIM}Waiting for page to load...${RESET}\n`);
  let pageState = "unknown"; // "dashboard", "auth", "other", "unknown"
  let currentUrl = null;
  let authSeenCount = 0;

  for (let i = 0; i < 8; i++) {
    await sleep(1000);

    const url = getActiveTabUrl();
    if (!url) {
      // getActiveTabUrl returns null on Linux — fall back to runJsInChrome
      try {
        const jsUrl = await runJsInChrome(buildUrlCheckJs(), broadDomain, {
          cdpPort,
          timeoutMs: 3000,
        });
        if (jsUrl) currentUrl = jsUrl;
      } catch { /* no tab found */ }

      if (currentUrl && isDashboardLoaded(currentUrl, property.propertyId)) {
        pageState = "dashboard";
        break;
      }
      if (currentUrl && isAuthUrl(currentUrl)) {
        authSeenCount++;
        if (authSeenCount >= 2) { pageState = "auth"; break; }
      }
      continue;
    }

    currentUrl = url;

    if (isDashboardLoaded(url, property.propertyId)) {
      pageState = "dashboard";
      break;
    }

    if (isAuthUrl(url)) {
      authSeenCount++;
      // Require 2 consecutive auth sightings — a single sighting could
      // be a transient SSO redirect that resolves on its own.
      if (authSeenCount >= 2) {
        pageState = "auth";
        break;
      }
    } else {
      authSeenCount = 0;
    }
  }

  // If we still haven't found anything, try opening a new tab explicitly
  if (pageState === "unknown" && !currentUrl) {
    process.stderr.write(`  ${DIM}Opening new Chrome tab...${RESET}\n`);
    try {
      openChromeTab(dashboardUrl);
      await sleep(3000);
      currentUrl = getActiveTabUrl();
      if (currentUrl && isDashboardLoaded(currentUrl, property.propertyId)) {
        pageState = "dashboard";
      } else if (currentUrl && isAuthUrl(currentUrl)) {
        pageState = "auth";
      }
    } catch {
      // Fall through to error handling
    }
  }

  if (!currentUrl) {
    throw new Error(
      `Could not connect to Chrome on *${propertyDomain}*.\n` +
      "macOS: Enable Chrome > View > Developer > Allow JavaScript from Apple Events\n" +
      `Linux: Start Chrome with --remote-debugging-port=${cdpPort}`,
    );
  }

  // Handle detected page state
  if (pageState === "dashboard") {
    process.stderr.write(`  ${GREEN}Already logged in!${RESET}\n`);
    printSummary(property, dashboardUrl);
    return;
  }

  if (pageState === "auth") {
    process.stderr.write(`  ${YELLOW}Session expired — logging in...${RESET}\n`);
    await performLogin(broadDomain, email, password, { cdpPort });

    // After login, navigate to the dashboard
    process.stderr.write(`  ${DIM}Navigating to dashboard...${RESET}\n`);
    try {
      await runJsInChrome(buildNavigateJs(dashboardUrl), broadDomain, { cdpPort });
    } catch {
      openChromeTab(dashboardUrl);
    }
    await sleep(2000);

    // Verify we landed on the dashboard
    const finalUrl = await getCurrentUrl(broadDomain, { cdpPort });
    if (finalUrl && isDashboardLoaded(finalUrl, property.propertyId)) {
      process.stderr.write(`  ${GREEN}Login successful!${RESET}\n`);
    } else {
      process.stderr.write(`  ${YELLOW}Navigated to: ${finalUrl || "unknown"}${RESET}\n`);
      process.stderr.write(`  ${DIM}You may need to navigate to the property manually.${RESET}\n`);
    }
  } else {
    // Landed somewhere unexpected (e.g., property selector, different property)
    process.stderr.write(`  ${DIM}Redirected to: ${currentUrl}${RESET}\n`);
    process.stderr.write(`  ${DIM}Navigating to dashboard...${RESET}\n`);
    try {
      await runJsInChrome(buildNavigateJs(dashboardUrl), broadDomain, { cdpPort });
      await sleep(2000);
    } catch {
      openChromeTab(dashboardUrl);
      await sleep(2000);
    }
  }

  printSummary(property, dashboardUrl);
}

function printSummary(property, dashboardUrl) {
  process.stderr.write(`\n${GREEN}${BOLD}Property ready!${RESET}\n\n`);
  process.stderr.write(`  Property:  ${property.name}\n`);
  process.stderr.write(`  ID:        ${property.propertyId}\n`);
  process.stderr.write(`  Env:       ${property.env}\n`);
  process.stderr.write(`  Gateway:   ${property.gateway} (${property.country})\n`);
  process.stderr.write(`  Region:    ${property.region}\n`);
  process.stderr.write(`  Mode:      ${property.mode}\n`);
  process.stderr.write(`  URL:       ${CYAN}${dashboardUrl}${RESET}\n`);
  process.stderr.write("\n");

  // Output JSON to stdout for scripting
  process.stdout.write(
    JSON.stringify({
      propertyId: property.propertyId,
      name: property.name,
      env: property.env,
      region: property.region,
      gateway: property.gateway,
      country: property.country,
      mode: property.mode,
      dashboardUrl,
    }, null, 2) + "\n",
  );
}

// ---------------------------------------------------------------------------
// Wizard mode
// ---------------------------------------------------------------------------

function prompt(rl, question) {
  return new Promise((resolve) => rl.question(question, resolve));
}

async function wizard() {
  const envArg = (args.env || "stage").toLowerCase();
  const isProd = envArg === "prod" || envArg === "production";

  const properties = loadProperties({ env: envArg });

  if (properties.length === 0) {
    throw new Error(`No ${isProd ? "prod" : "staging"} properties found in example-hotels.csv`);
  }

  // Interactive TUI selector (arrow keys, search, favourites)
  const property = await interactivePropertySelector(properties);

  // Prod safety check
  if (property.env === "Prod" && property.mode === "Live") {
    const rl = createInterface({ input: process.stdin, output: process.stderr });
    process.stderr.write(
      `\n${RED}${BOLD}WARNING: This is a LIVE PRODUCTION property with real payments.${RESET}\n`,
    );
    const confirm = await prompt(rl, `  Proceed? ${DIM}[yes/NO]${RESET} `);
    rl.close();
    if (confirm.toLowerCase() !== "yes") {
      process.stderr.write("\nCancelled.\n");
      process.exit(0);
    }
  }

  const email = getEmail();
  const password = getPassword();
  const cdpPort = parseInt(args["cdp-port"], 10);

  await openProperty({ property, email, password, cdpPort });
}

// ---------------------------------------------------------------------------
// CLI mode
// ---------------------------------------------------------------------------

async function cli() {
  const propertyId = args["property-id"];
  const env = args.env || "stage";

  if (!propertyId) {
    process.stderr.write(`${RED}--property-id is required in non-interactive mode.${RESET}\n`);
    process.stderr.write(`Use --help for usage, or run in a terminal for interactive mode.\n`);
    process.exit(1);
  }

  // Look up property in CSV
  const property = resolvePropertyFromCsv(propertyId, env);

  if (!property) {
    // Try the other environment
    const altEnv = env === "prod" ? "stage" : "prod";
    const altProperty = resolvePropertyFromCsv(propertyId, altEnv);

    if (altProperty) {
      process.stderr.write(
        `${YELLOW}Property ${propertyId} (${altProperty.name}) exists in ${altProperty.env}, not ${env}.${RESET}\n`,
      );
      process.stderr.write(`Run with: --property-id ${propertyId} --env ${altEnv}\n`);
      process.exit(1);
    }

    process.stderr.write(`${RED}No property found with ID '${propertyId}'.${RESET}\n`);
    process.stderr.write(`Run without --property-id for interactive selection.\n`);
    process.exit(1);
  }

  // Prod safety check (non-interactive requires explicit --env prod)
  if (property.env === "Prod" && property.mode === "Live") {
    if (!process.stdin.isTTY) {
      process.stderr.write(
        `${RED}Cannot open Live Prod property non-interactively. Use a terminal.${RESET}\n`,
      );
      process.exit(1);
    }

    process.stderr.write(
      `\n${RED}${BOLD}WARNING: This is a LIVE PRODUCTION property with real payments.${RESET}\n`,
    );
    const rl = createInterface({ input: process.stdin, output: process.stderr });
    const confirm = await new Promise((resolve) =>
      rl.question(`  Proceed? ${DIM}[yes/NO]${RESET} `, resolve),
    );
    rl.close();

    if (confirm.toLowerCase() !== "yes") {
      process.stderr.write("\nCancelled.\n");
      process.exit(0);
    }
  }

  const email = getEmail();
  const password = getPassword();
  const cdpPort = parseInt(args["cdp-port"], 10);

  await openProperty({ property, email, password, cdpPort });
}

// ---------------------------------------------------------------------------
// Main (only when run directly, not when imported by tests)
// ---------------------------------------------------------------------------

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/open-property.js")
);

if (isDirectRun) {
  const isInteractive = process.stdin.isTTY && !args["property-id"];

  try {
    if (isInteractive) {
      await wizard();
    } else {
      await cli();
    }
  } catch (e) {
    process.stderr.write(`\n${RED}Error:${RESET} ${e.message}\n`);
    process.exit(1);
  }
}
