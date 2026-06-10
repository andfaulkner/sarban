#!/usr/bin/env node
/**
 * Click the "Add Payment" button on a reservation folio page.
 *
 * Assumes the browser is already on a folio page. Injects JS to locate
 * and click the Add Payment button, then waits for the payment form or
 * drawer to become visible.
 *
 * Usage:
 *   node scripts/testing/actions/mfd/click-add-payment.js --property-id 177070
 *
 * JSON output (stdout):
 *   { status: "clicked"|"not_found"|"error", url, screenshot?, buttonText, formVisible }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import {
  runJsInChrome,
  getActiveTabUrl,
  sleep,
} from "../../../staging/shared/chrome-api.js";
import { getBroadDomain, isAuthUrl } from "../../../staging/open-property.js";
import { takeScreenshot } from "./common/take-screenshot.js";

const { values: args } = parseArgs({
  options: {
    env: { type: "string", default: "stage" },
    "cdp-port": { type: "string", default: "9222" },
    "timeout-ms": { type: "string", default: "10000" },
    "report-dir": { type: "string" },
    "no-screenshot": { type: "boolean", default: false },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.help) {
  process.stderr.write(`
click-add-payment — Click the Add Payment button on a folio page

Usage:
  node scripts/testing/actions/mfd/click-add-payment.js

Options:
  --env ENV             stage (default) or prod
  --cdp-port PORT       Chrome DevTools Protocol port (default: 9222)
  --timeout-ms MS       Timeout waiting for form to appear (default: 10000)
  --report-dir DIR      Screenshot output directory
  --no-screenshot       Skip screenshot

Prerequisites:
  Browser must already be on a reservation folio page.
  Run open-reservation-folio.js first.
`);
  process.exit(0);
}

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

async function clickAddPayment(opts = {}) {
  const env = opts.env || args.env || "stage";
  const cdpPort = parseInt(opts.cdpPort || args["cdp-port"], 10);
  const timeoutMs = parseInt(opts.timeoutMs || args["timeout-ms"], 10);
  const reportDir = opts.reportDir || args["report-dir"];
  const noScreenshot = opts.noScreenshot ?? args["no-screenshot"];

  const broadDomain = getBroadDomain(env);

  const currentUrl = getActiveTabUrl();
  if (!currentUrl) {
    return { status: "error", error: "No active Chrome tab found" };
  }
  if (isAuthUrl(currentUrl)) {
    return { status: "error", error: "Not authenticated — run login.js first", url: currentUrl };
  }

  const clickJs = `
window.__cbResult = (function() {
  var btn = null;
  var candidates = document.querySelectorAll("[data-testid*=\\"add-payment\\"], [data-testid*=\\"AddPayment\\"], [data-testid*=\\"add_payment\\"]");
  if (candidates.length > 0) { btn = candidates[0]; }
  if (!btn) {
    var buttons = document.querySelectorAll("button, [role=\\"button\\"]");
    for (var i = 0; i < buttons.length; i++) {
      var txt = buttons[i].textContent.trim();
      if (txt === "Add Payment" || txt === "Add payment" || txt === "Add a payment") {
        btn = buttons[i];
        break;
      }
    }
  }
  if (!btn) { return JSON.stringify({ clicked: false, error: "Add Payment button not found" }); }
  var text = btn.textContent.trim();
  var disabled = btn.disabled || btn.getAttribute("aria-disabled") === "true";
  if (disabled) { return JSON.stringify({ clicked: false, error: "Add Payment button is disabled", buttonText: text }); }
  btn.click();
  return JSON.stringify({ clicked: true, buttonText: text });
})();
window.__cbDone = true;
`.trim();

  let clickResult;
  try {
    const raw = await runJsInChrome(clickJs, broadDomain, { cdpPort });
    clickResult = JSON.parse(raw);
  } catch (e) {
    return { status: "error", error: `JS injection failed: ${e.message}`, url: currentUrl };
  }

  if (!clickResult.clicked) {
    let screenshot;
    if (!noScreenshot) {
      screenshot = await takeScreenshot({ name: "add-payment-not-found", reportDir, cdpPort });
    }
    return {
      status: "not_found",
      url: currentUrl,
      screenshot,
      error: clickResult.error,
    };
  }

  // Wait for the payment form or drawer to appear
  const deadline = Date.now() + timeoutMs;
  let formVisible = false;

  while (Date.now() < deadline) {
    await sleep(500);

    const checkJs = `
window.__cbResult = (function() {
  var form = document.querySelector("[data-testid*=\\"payment-form\\"], [data-testid*=\\"PaymentForm\\"], [data-testid*=\\"payment-drawer\\"], [data-testid*=\\"PaymentDrawer\\"], [class*=\\"payment-form\\"], [class*=\\"PaymentForm\\"]");
  if (form) { return JSON.stringify({ visible: true, selector: form.getAttribute("data-testid") || form.className.split(" ")[0] }); }
  var modal = document.querySelector("[role=\\"dialog\\"]");
  if (modal && modal.offsetParent !== null) { return JSON.stringify({ visible: true, selector: "dialog" }); }
  var drawer = document.querySelector("[class*=\\"Drawer\\"], [class*=\\"drawer\\"], [class*=\\"Sidebar\\"], [class*=\\"sidebar\\"]");
  if (drawer && drawer.offsetParent !== null) { return JSON.stringify({ visible: true, selector: drawer.className.split(" ")[0] }); }
  return JSON.stringify({ visible: false });
})();
window.__cbDone = true;
`.trim();

    try {
      const raw = await runJsInChrome(checkJs, broadDomain, { cdpPort });
      const check = JSON.parse(raw);
      if (check.visible) {
        formVisible = true;
        break;
      }
    } catch {
      // Keep polling
    }
  }

  let screenshot;
  if (!noScreenshot) {
    const label = formVisible ? "add-payment-form-open" : "add-payment-no-form";
    screenshot = await takeScreenshot({ name: label, reportDir, cdpPort });
  }

  return {
    status: "clicked",
    url: getActiveTabUrl() || currentUrl,
    screenshot,
    buttonText: clickResult.buttonText,
    formVisible,
  };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/click-add-payment.js")
);

if (isDirectRun) {
  clickAddPayment().then((result) => {
    output(result);
    if (result.status === "error" || result.status === "not_found") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}

export { clickAddPayment };
