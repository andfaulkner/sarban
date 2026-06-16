#!/usr/bin/env node
/**
 * Navigate to any MFD hash route and wait for the page to load.
 *
 * This is the core navigation primitive — most other action scripts
 * delegate to this for the actual navigation + load-wait logic.
 *
 * Usage:
 *   node scripts/testing/actions/mfd/navigate-to-page.js --route /dashboard --property-id 177070
 *   node scripts/testing/actions/mfd/navigate-to-page.js --route /reservations --env prod
 *
 * JSON output (stdout):
 *   { status: "loaded"|"error"|"timeout"|"auth_required", url, screenshot?, state, elapsed }
 */

import { parseArgs } from "node:util";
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
  getBroadDomain,
  isAuthUrl,
  buildNavigateJs,
} from "../../../staging/open-property.js";
import { waitForPageLoad, PageState } from "./common/wait-for-load.js";
import { takeScreenshot } from "./common/take-screenshot.js";

const { values: args } = parseArgs({
  options: {
    route: { type: "string" },
    "property-id": { type: "string" },
    env: { type: "string", default: "stage" },
    "cdp-port": { type: "string", default: "9222" },
    "timeout-ms": { type: "string", default: "30000" },
    "report-dir": { type: "string" },
    "no-screenshot": { type: "boolean", default: false },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.help) {
  process.stderr.write(`
navigate-to-page — Navigate to any MFD hash route

Usage:
  node scripts/testing/actions/mfd/navigate-to-page.js --route /dashboard --property-id 177070

Options:
  --route ROUTE         Hash route (e.g., /dashboard, /reservations, /cloudbeds_payments)
  --property-id ID      Property ID (required unless already on the right property)
  --env ENV             stage (default) or prod
  --timeout-ms MS       Page load timeout (default: 30000)
  --report-dir DIR      Screenshot output directory
  --no-screenshot       Skip screenshot
`);
  process.exit(0);
}

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

async function navigateToPage(opts = {}) {
  const route = opts.route || args.route;
  const propertyId = opts.propertyId || args["property-id"];
  const env = opts.env || args.env || "stage";
  const cdpPort = parseInt(opts.cdpPort || args["cdp-port"], 10);
  const timeoutMs = parseInt(opts.timeoutMs || args["timeout-ms"], 10);
  const reportDir = opts.reportDir || args["report-dir"];
  const noScreenshot = opts.noScreenshot ?? args["no-screenshot"];

  if (!route) {
    return { status: "error", error: "Missing --route argument" };
  }

  const broadDomain = getBroadDomain(env);
  const baseDomain = env === "prod" ? "hotels.cloudbeds.com" : "hotels.cloudbeds-stage.com";

  // Normalize route to start with /
  const normalizedRoute = route.startsWith("/") ? route : `/${route}`;

  // Build target URL
  let targetUrl;
  if (propertyId) {
    targetUrl = `https://${baseDomain}/connect/${propertyId}#${normalizedRoute}`;
  } else {
    // Try to use the current tab's property context
    const currentUrl = getActiveTabUrl();
    if (currentUrl && currentUrl.includes("/connect/")) {
      const pidMatch = currentUrl.match(/\/connect\/(\d+)/);
      if (pidMatch) {
        targetUrl = `https://${baseDomain}/connect/${pidMatch[1]}#${normalizedRoute}`;
      }
    }
    if (!targetUrl) {
      return { status: "error", error: "No --property-id and no active property tab found" };
    }
  }

  // Check current URL — maybe we're already there
  const currentUrl = getActiveTabUrl();
  if (currentUrl && currentUrl.includes(`#${normalizedRoute}`)) {
    const loadResult = await waitForPageLoad(broadDomain, {
      expectedHash: normalizedRoute,
      timeoutMs: 5_000,
      cdpPort,
    });

    if (loadResult.success) {
      let screenshot;
      if (!noScreenshot) {
        screenshot = await takeScreenshot({
          name: `nav-${normalizedRoute.replace(/\//g, "-").slice(1) || "root"}`,
          reportDir,
        });
      }
      return {
        status: "loaded",
        url: currentUrl,
        screenshot,
        state: loadResult.state,
        elapsed: loadResult.elapsed,
        alreadyOnPage: true,
      };
    }
  }

  // Bring Chrome to front so user can watch navigation
  activateChrome();

  // Navigate via hash change (faster than full page load if already on the property)
  if (currentUrl && currentUrl.includes("/connect/") && !isAuthUrl(currentUrl)) {
    try {
      await runJsInChrome(
        `window.location.hash = '${normalizedRoute}'; window.__cbResult = 'navigated'; window.__cbDone = true;`,
        broadDomain,
        { cdpPort, timeoutMs: 5000 }
      );
      await sleep(500);
    } catch {
      // Fall back to full navigation
      openInChrome(targetUrl);
      await sleep(2000);
    }
  } else {
    openInChrome(targetUrl);
    await sleep(2000);
  }

  // Check for auth redirect
  const postNavUrl = getActiveTabUrl();
  if (postNavUrl && isAuthUrl(postNavUrl)) {
    return {
      status: "auth_required",
      url: postNavUrl,
      state: PageState.AUTH_REQUIRED,
      error: "Not authenticated — run login.js first",
    };
  }

  // Wait for page load
  const loadResult = await waitForPageLoad(broadDomain, {
    expectedHash: normalizedRoute,
    timeoutMs,
    cdpPort,
  });

  let screenshot;
  if (!noScreenshot) {
    const routeSlug = normalizedRoute.replace(/\//g, "-").slice(1) || "root";
    screenshot = await takeScreenshot({
      name: `nav-${routeSlug}-${loadResult.success ? "ok" : "fail"}`,
      reportDir,
    });
  }

  const finalUrl = getActiveTabUrl() || targetUrl;
  const statusMap = {
    [PageState.LOADED]: "loaded",
    [PageState.LOADING]: "timeout",
    [PageState.ERROR]: "error",
    [PageState.AUTH_REQUIRED]: "auth_required",
    [PageState.BLANK]: "error",
  };

  return {
    status: statusMap[loadResult.state] || "error",
    url: finalUrl,
    screenshot,
    state: loadResult.state,
    elapsed: loadResult.elapsed,
    details: loadResult.details,
  };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/navigate-to-page.js")
);

if (isDirectRun) {
  navigateToPage().then((result) => {
    output(result);
    if (result.status !== "loaded") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}

export { navigateToPage };
