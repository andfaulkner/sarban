#!/usr/bin/env node
/**
 * Check that the PBL payment form renders correctly and the amount matches.
 *
 * Injects JS to verify: form container visible, Stripe iframe present,
 * and optionally that the displayed amount matches an expected value.
 *
 * Usage:
 *   node scripts/testing/actions/pbl/verify-payment-form.js
 *   node scripts/testing/actions/pbl/verify-payment-form.js --expected-amount "100.00"
 *
 * JSON output (stdout):
 *   { status: "ok"|"error", details }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { runJsInChrome } from "../../../staging/shared/chrome-api.js";
import { takeScreenshot } from "../mfd/common/take-screenshot.js";

const { values: args } = parseArgs({
  options: {
    "expected-amount": { type: "string" },
    env: { type: "string", default: "stage" },
    "cdp-port": { type: "string", default: "9222" },
    "timeout-ms": { type: "string", default: "15000" },
    "report-dir": { type: "string" },
    "no-screenshot": { type: "boolean", default: false },
  },
  strict: false,
});

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

export async function verifyPaymentForm(opts = {}) {
  const expectedAmount = opts.expectedAmount || args["expected-amount"];
  const env = opts.env || args.env || "stage";
  const cdpPort = opts.cdpPort || args["cdp-port"];
  const reportDir = opts.reportDir || args["report-dir"];
  const noScreenshot = opts.noScreenshot ?? args["no-screenshot"];

  const domain = env === "prod" ? "cloudbeds.com" : "cloudbeds-stage.com";

  const expectedJs = expectedAmount ? `"${expectedAmount}"` : "null";

  const js = `(function(){
var expected=${expectedJs};
var result={};
var form=document.querySelector("[class*=payment-form],[class*=PaymentForm],[data-testid*=payment],form");
result.hasForm=!!form;
result.formVisible=form?window.getComputedStyle(form).display!=="none"&&window.getComputedStyle(form).visibility!=="hidden":false;
var stripe=document.querySelector("iframe[src*=\\"stripe.com\\"],iframe[name*=\\"__privateStripeFrame\\"],iframe[title*=\\"Secure payment\\"],iframe[title*=\\"stripe\\"]");
result.hasStripeIframe=!!stripe;
result.stripeIframeLoaded=stripe?stripe.contentDocument!==null||stripe.src!=="":false;
var amountEls=Array.from(document.querySelectorAll("[class*=amount],[class*=Amount],[class*=total],[class*=Total],[data-testid*=amount]"));
var amountText=amountEls.map(function(el){return el.textContent.trim();}).filter(function(t){return t.length>0&&t.length<30;});
result.amountTexts=amountText;
if(expected){
  result.amountMatch=amountText.some(function(t){return t.indexOf(expected)!==-1;});
}
var errors=Array.from(document.querySelectorAll("[class*=error-message],[class*=ErrorMessage],[data-testid*=error]"));
result.errors=errors.map(function(el){return el.textContent.trim().substring(0,100);}).filter(function(t){return t.length>0;});
return JSON.stringify(result);
})()`;

  try {
    const raw = await runJsInChrome(js, domain, { cdpPort });
    let details = {};
    try { details = JSON.parse(raw); } catch { details = { raw }; }

    let screenshot;
    if (!noScreenshot) {
      screenshot = await takeScreenshot({ name: "pbl-verify-form", reportDir });
    }

    const ok = details.hasForm && details.formVisible && details.hasStripeIframe;
    const amountOk = expectedAmount ? details.amountMatch === true : true;
    const status = ok && amountOk ? "ok" : "error";

    return { status, screenshot, details };
  } catch (e) {
    return { status: "error", error: e.message };
  }
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/verify-payment-form.js")
);

if (isDirectRun) {
  verifyPaymentForm().then((result) => {
    output(result);
    if (result.status !== "ok") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
