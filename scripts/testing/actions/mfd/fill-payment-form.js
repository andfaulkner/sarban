#!/usr/bin/env node
/**
 * Inspect the payment form and fill any accessible (non-iframe) fields.
 *
 * Assumes a payment form or drawer is already open. Detects which fields
 * are present, fills amount and description inputs directly, and reports
 * Stripe iframe fields that require manual or Claude-in-Chrome interaction.
 *
 * Stripe card fields (card number, expiry, CVC) live inside cross-origin
 * iframes and cannot be filled by script injection. This script reports
 * their presence so the caller knows what still needs manual entry.
 *
 * Usage:
 *   node scripts/testing/actions/mfd/fill-payment-form.js --amount 100.00
 *
 * JSON output (stdout):
 *   {
 *     status: "filled"|"partial"|"not_found"|"error",
 *     url,
 *     screenshot?,
 *     fieldsFound: string[],
 *     fieldsFilled: string[],
 *     stripeIframesDetected: boolean,
 *     manualFieldsRequired: string[]
 *   }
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
    amount: { type: "string" },
    description: { type: "string" },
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
fill-payment-form — Fill accessible fields in an open payment form

Usage:
  node scripts/testing/actions/mfd/fill-payment-form.js --amount 100.00

Options:
  --amount AMOUNT       Payment amount to enter (e.g. 100.00)
  --description TEXT    Optional payment description/note
  --env ENV             stage (default) or prod
  --cdp-port PORT       Chrome DevTools Protocol port (default: 9222)
  --timeout-ms MS       Timeout to wait for form (default: 10000)
  --report-dir DIR      Screenshot output directory
  --no-screenshot       Skip screenshot

Notes:
  Stripe card fields (card number, expiry, CVC) are cross-origin iframes
  and cannot be filled by script injection. This script reports them in
  manualFieldsRequired so you know what still needs manual entry.

Prerequisites:
  Payment form must already be open. Run click-add-payment.js first.
`);
  process.exit(0);
}

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

async function fillPaymentForm(opts = {}) {
  const amount = opts.amount || args.amount;
  const description = opts.description || args.description;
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

  // Wait for the payment form to be present before inspecting
  const deadline = Date.now() + timeoutMs;
  let formFound = false;

  while (Date.now() < deadline) {
    const checkJs = `
window.__cbResult = (function() {
  var form = document.querySelector("[data-testid*=\\"payment-form\\"], [data-testid*=\\"PaymentForm\\"], [data-testid*=\\"payment-drawer\\"], [data-testid*=\\"PaymentDrawer\\"]");
  if (form) return "found";
  var modal = document.querySelector("[role=\\"dialog\\"]");
  if (modal && modal.offsetParent !== null) return "found";
  return "not_found";
})();
window.__cbDone = true;
`.trim();

    try {
      const raw = await runJsInChrome(checkJs, broadDomain, { cdpPort });
      if (raw === "found") { formFound = true; break; }
    } catch { /* not ready */ }
    await sleep(500);
  }

  if (!formFound) {
    let screenshot;
    if (!noScreenshot) {
      screenshot = await takeScreenshot({ name: "fill-payment-form-not-found", reportDir, cdpPort });
    }
    return {
      status: "not_found",
      url: currentUrl,
      screenshot,
      error: "Payment form not found — run click-add-payment.js first",
      fieldsFound: [],
      fieldsFilled: [],
      stripeIframesDetected: false,
      manualFieldsRequired: [],
    };
  }

  // Inspect form state: which fields exist and which are Stripe iframes
  const inspectJs = `
window.__cbResult = (function() {
  var fields = [];
  var amountInput = document.querySelector("input[name=\\"amount\\"], input[data-testid*=\\"amount\\"], input[placeholder*=\\"Amount\\"], input[placeholder*=\\"amount\\"]");
  if (amountInput) fields.push("amount");
  var descInput = document.querySelector("input[name=\\"description\\"], input[data-testid*=\\"description\\"], textarea[name=\\"description\\"], textarea[data-testid*=\\"note\\"], input[placeholder*=\\"note\\"], input[placeholder*=\\"Note\\"], input[placeholder*=\\"Description\\"]");
  if (descInput) fields.push("description");
  var stripeIframes = document.querySelectorAll("iframe[src*=\\"stripe\\"], iframe[name*=\\"stripe\\"], iframe[title*=\\"card\\"], iframe[title*=\\"Card\\"], iframe[title*=\\"expiry\\"], iframe[title*=\\"security\\"]");
  return JSON.stringify({ fields: fields, stripeIframes: stripeIframes.length });
})();
window.__cbDone = true;
`.trim();

  let inspectResult;
  try {
    const raw = await runJsInChrome(inspectJs, broadDomain, { cdpPort });
    inspectResult = JSON.parse(raw);
  } catch (e) {
    return { status: "error", error: `Form inspection failed: ${e.message}`, url: currentUrl };
  }

  const fieldsFilled = [];
  const fillErrors = [];

  // Fill amount if provided and field exists
  if (amount && inspectResult.fields.includes("amount")) {
    const safeAmount = String(amount).replace(/"/g, "");
    const fillAmountJs = `
window.__cbResult = (function() {
  var input = document.querySelector("input[name=\\"amount\\"], input[data-testid*=\\"amount\\"], input[placeholder*=\\"Amount\\"], input[placeholder*=\\"amount\\"]");
  if (!input) return "not_found";
  input.focus();
  input.select();
  var nativeInput = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value");
  nativeInput.set.call(input, "${safeAmount}");
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new Event("change", { bubbles: true }));
  return "filled";
})();
window.__cbDone = true;
`.trim();

    try {
      const raw = await runJsInChrome(fillAmountJs, broadDomain, { cdpPort });
      if (raw === "filled") {
        fieldsFilled.push("amount");
      } else {
        fillErrors.push("amount: field disappeared after inspection");
      }
    } catch (e) {
      fillErrors.push(`amount: ${e.message}`);
    }
    await sleep(200);
  }

  // Fill description if provided and field exists
  if (description && inspectResult.fields.includes("description")) {
    const safeDesc = String(description).replace(/"/g, "").replace(/\\/g, "");
    const fillDescJs = `
window.__cbResult = (function() {
  var input = document.querySelector("input[name=\\"description\\"], input[data-testid*=\\"description\\"], textarea[name=\\"description\\"], textarea[data-testid*=\\"note\\"], input[placeholder*=\\"note\\"], input[placeholder*=\\"Note\\"], input[placeholder*=\\"Description\\"]");
  if (!input) return "not_found";
  input.focus();
  var proto = input.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
  var nativeInput = Object.getOwnPropertyDescriptor(proto, "value");
  nativeInput.set.call(input, "${safeDesc}");
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new Event("change", { bubbles: true }));
  return "filled";
})();
window.__cbDone = true;
`.trim();

    try {
      const raw = await runJsInChrome(fillDescJs, broadDomain, { cdpPort });
      if (raw === "filled") {
        fieldsFilled.push("description");
      } else {
        fillErrors.push("description: field disappeared after inspection");
      }
    } catch (e) {
      fillErrors.push(`description: ${e.message}`);
    }
    await sleep(200);
  }

  const stripeIframesDetected = inspectResult.stripeIframes > 0;
  const manualFieldsRequired = stripeIframesDetected
    ? ["card_number", "expiry", "cvc"]
    : [];

  let screenshot;
  if (!noScreenshot) {
    const label = fieldsFilled.length > 0 ? "fill-payment-form-filled" : "fill-payment-form-no-fill";
    screenshot = await takeScreenshot({ name: label, reportDir, cdpPort });
  }

  const hasFillable = (amount && inspectResult.fields.includes("amount")) ||
    (description && inspectResult.fields.includes("description"));
  const allFilled = fieldsFilled.length > 0 || (!amount && !description);

  return {
    status: allFilled && fillErrors.length === 0 ? (stripeIframesDetected ? "partial" : "filled") : "partial",
    url: getActiveTabUrl() || currentUrl,
    screenshot,
    fieldsFound: inspectResult.fields,
    fieldsFilled,
    fillErrors: fillErrors.length > 0 ? fillErrors : undefined,
    stripeIframesDetected,
    manualFieldsRequired,
    ...(stripeIframesDetected && {
      note: "Stripe card fields are cross-origin iframes and cannot be filled by script injection. Enter card details manually.",
    }),
  };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/fill-payment-form.js")
);

if (isDirectRun) {
  fillPaymentForm().then((result) => {
    output(result);
    if (result.status === "error" || result.status === "not_found") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}

export { fillPaymentForm };
