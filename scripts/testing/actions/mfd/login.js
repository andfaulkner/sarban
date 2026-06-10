#!/usr/bin/env node
/**
 * Log in to Cloudbeds staging/prod in Chrome.
 *
 * Reuses the auth flow from open-property.js. If already authenticated,
 * returns immediately. Handles email/password entry and MFA wait.
 *
 * Usage:
 *   node scripts/testing/actions/mfd/login.js [--env stage|prod] [--property-id ID]
 *
 * JSON output (stdout):
 *   { status: "loaded"|"error"|"timeout", url, screenshot?, error? }
 */

import { parseArgs } from "node:util";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  runJsInChrome,
  openInChrome,
  activateChrome,
  getActiveTabUrl,
  sleep,
} from "../../../staging/shared/chrome-api.js";
import {
  readEnvVar,
  buildSessionCheckJs,
  buildEmailFillJs,
  buildPasswordFillJs,
  buildNavigateJs,
  isAuthUrl,
  getBroadDomain,
} from "../../../staging/open-property.js";
import { waitForPageLoad } from "./common/wait-for-load.js";
import { takeScreenshot } from "./common/take-screenshot.js";

const __dirname = dirname(fileURLToPath(import.meta.url));

const { values: args } = parseArgs({
  options: {
    env: { type: "string", default: "stage" },
    "property-id": { type: "string" },
    email: { type: "string" },
    password: { type: "string" },
    "cdp-port": { type: "string", default: "9222" },
    "report-dir": { type: "string" },
    "no-screenshot": { type: "boolean", default: false },
  },
  strict: false,
});

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

// The property selector page ("Welcome [user] | Island Navigation") appears
// after successful OAuth when no property context is set. Recognized by URL
// pattern or page content — this means login succeeded.
const PROPERTY_SELECTOR_JS = `
  window.__cbResult = JSON.stringify({
    isPropertySelector: !!(
      document.title.indexOf("Welcome") !== -1 ||
      document.querySelector("[class*='IslandNavigation'], [class*='island-navigation'], [class*='property-selector'], [class*='PropertySelector'], [class*='welcome']") ||
      (document.body && document.body.textContent.indexOf("Island Navigation") !== -1) ||
      (document.body && document.body.textContent.indexOf("View CRM per Island") !== -1)
    ),
    url: document.location.href
  });
  window.__cbDone = true;
`.trim();

async function isPropertySelectorPage(domain, cdpPort) {
  try {
    const raw = await runJsInChrome(PROPERTY_SELECTOR_JS, domain, { cdpPort, timeoutMs: 5000 });
    const data = JSON.parse(raw);
    return data.isPropertySelector;
  } catch {
    return false;
  }
}

async function main() {
  const env = args.env || "stage";
  const propertyId = args["property-id"];
  const email = args.email || readEnvVar("STAGE_USER_EMAIL", "engineering@cloudbeds.com");
  const password = args.password || readEnvVar("STAGE_USER_PASSWORD", "tehmut-dozsYt-0hafmu");
  const cdpPort = parseInt(args["cdp-port"], 10);
  const broadDomain = getBroadDomain(env);

  // Build a target URL
  const baseUrl = env === "prod"
    ? "https://hotels.cloudbeds.com"
    : "https://hotels.cloudbeds-stage.com";
  const targetUrl = propertyId
    ? `${baseUrl}/connect/${propertyId}#/dashboard`
    : baseUrl;

  // Check if already authenticated
  // Wrap buildSessionCheckJs to set __cbResult/__cbDone (runJsInChrome uses fire-and-poll)
  try {
    const sessionCheckJs = `
      window.__cbResult = ${buildSessionCheckJs()};
      window.__cbDone = true;
    `.trim();
    const sessionCheck = await runJsInChrome(sessionCheckJs, broadDomain, { cdpPort });
    if (sessionCheck && sessionCheck.startsWith("ok:")) {
      const url = sessionCheck.slice(3);
      let screenshot;
      if (!args["no-screenshot"]) {
        screenshot = await takeScreenshot({ name: "login-already-auth", reportDir: args["report-dir"] });
      }
      output({ status: "loaded", url, screenshot, alreadyAuthenticated: true });
      return;
    }
  } catch {
    // No tab open — open one
  }

  // Open the target URL — bring Chrome to front so user can watch
  openInChrome(targetUrl);
  activateChrome();
  await sleep(3000);

  // Check where we landed
  const currentUrl = getActiveTabUrl();
  if (currentUrl && !isAuthUrl(currentUrl)) {
    // On property selector? Navigate to property if we have one, otherwise report success.
    if (await isPropertySelectorPage(broadDomain, cdpPort)) {
      if (propertyId) {
        process.stderr.write(`On property selector — navigating to property ${propertyId}...\n`);
        try {
          await runJsInChrome(buildNavigateJs(targetUrl), broadDomain, { cdpPort });
          await sleep(3000);
        } catch { /* fall through to waitForPageLoad */ }
      } else {
        let screenshot;
        if (!args["no-screenshot"]) {
          screenshot = await takeScreenshot({ name: "login-property-selector", reportDir: args["report-dir"] });
        }
        output({ status: "loaded", url: currentUrl, screenshot, alreadyAuthenticated: true, propertySelector: true });
        return;
      }
    } else {
      let screenshot;
      if (!args["no-screenshot"]) {
        screenshot = await takeScreenshot({ name: "login-success", reportDir: args["report-dir"] });
      }
      output({ status: "loaded", url: currentUrl, screenshot, alreadyAuthenticated: true });
      return;
    }
  }

  // Need to log in — keep Chrome visible throughout
  activateChrome();
  process.stderr.write("Session expired — logging in...\n");

  // Wait for email field
  for (let i = 0; i < 10; i++) {
    try {
      const result = await runJsInChrome(
        `window.__cbResult = String(!!(document.querySelector('input[type="email"], input[name="email"], input[name="username"], #username'))); window.__cbDone = true;`,
        broadDomain,
        { cdpPort, timeoutMs: 3000 }
      );
      if (result === "true") break;
    } catch { /* not ready */ }
    await sleep(1000);
  }

  // Fill email
  await runJsInChrome(buildEmailFillJs(email), broadDomain, { cdpPort });
  await sleep(2000);

  // Fill password
  for (let i = 0; i < 10; i++) {
    try {
      const result = await runJsInChrome(
        `window.__cbResult = String(!!(document.querySelector('input[type="password"]'))); window.__cbDone = true;`,
        broadDomain,
        { cdpPort, timeoutMs: 3000 }
      );
      if (result === "true") break;
    } catch { /* not ready */ }
    await sleep(1000);
  }

  await runJsInChrome(buildPasswordFillJs(password), broadDomain, { cdpPort });
  await sleep(3000);

  // Wait for redirect away from auth (up to 2 minutes for MFA)
  let finalUrl = null;
  for (let i = 0; i < 120; i++) {
    const url = getActiveTabUrl();
    if (url && !isAuthUrl(url)) {
      finalUrl = url;
      break;
    }
    await sleep(1000);
  }

  if (!finalUrl) {
    output({ status: "error", error: "Login did not complete — may require MFA", url: getActiveTabUrl() });
    return;
  }

  // Check if we landed on the property selector page — login succeeded
  if (await isPropertySelectorPage(broadDomain, cdpPort)) {
    process.stderr.write("Login successful — on property selector page.\n");
    if (propertyId) {
      process.stderr.write(`Navigating to property ${propertyId}...\n`);
      try {
        await runJsInChrome(buildNavigateJs(targetUrl), broadDomain, { cdpPort });
        await sleep(3000);
      } catch { /* fallback below */ }
    } else {
      let screenshot;
      if (!args["no-screenshot"]) {
        screenshot = await takeScreenshot({ name: "login-property-selector", reportDir: args["report-dir"] });
      }
      output({ status: "loaded", url: getActiveTabUrl() || finalUrl, screenshot, propertySelector: true });
      return;
    }
  }

  // Navigate to target if needed
  if (propertyId && !finalUrl.includes(`/connect/${propertyId}`)) {
    try {
      await runJsInChrome(buildNavigateJs(targetUrl), broadDomain, { cdpPort });
      await sleep(2000);
    } catch { /* fallback below */ }
  }

  // Wait for page load
  const loadResult = await waitForPageLoad(broadDomain, {
    timeoutMs: 15_000,
    cdpPort,
  });

  let screenshot;
  if (!args["no-screenshot"]) {
    screenshot = await takeScreenshot({
      name: loadResult.success ? "login-success" : "login-incomplete",
      reportDir: args["report-dir"],
    });
  }

  output({
    status: loadResult.success ? "loaded" : loadResult.state.toLowerCase(),
    url: getActiveTabUrl() || finalUrl,
    screenshot,
    elapsed: loadResult.elapsed,
  });
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/login.js")
);

if (isDirectRun) {
  main().catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}

export { main as login };
