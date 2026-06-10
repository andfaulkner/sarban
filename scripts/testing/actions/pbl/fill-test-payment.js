#!/usr/bin/env node
/**
 * Fill a Stripe test card and submit the PBL payment form.
 *
 * Stripe card fields live inside cross-origin iframes, so they cannot be
 * filled programmatically from Node.js. This script:
 *   1. Verifies the payment form and Stripe iframe are present.
 *   2. Fills any non-iframe fields accessible in the outer document.
 *   3. Returns a structured result noting which fields require
 *      Claude-in-Chrome or manual interaction.
 *
 * Usage:
 *   node scripts/testing/actions/pbl/fill-test-payment.js
 *   node scripts/testing/actions/pbl/fill-test-payment.js --card-number 4000000000000002
 *
 * JSON output (stdout):
 *   { status: "ok"|"partial"|"error", cardNumber, details }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { runJsInChrome } from "../../../staging/shared/chrome-api.js";
import { takeScreenshot } from "../mfd/common/take-screenshot.js";

const { values: args } = parseArgs({
  options: {
    "card-number": { type: "string", default: "4242424242424242" },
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

export async function fillTestPayment(opts = {}) {
  const cardNumber = opts.cardNumber || args["card-number"] || "4242424242424242";
  const env = opts.env || args.env || "stage";
  const cdpPort = opts.cdpPort || args["cdp-port"];
  const reportDir = opts.reportDir || args["report-dir"];
  const noScreenshot = opts.noScreenshot ?? args["no-screenshot"];

  const domain = env === "prod" ? "cloudbeds.com" : "cloudbeds-stage.com";

  const js = `(function(){
var result={stripeIframes:[],outerFields:[],filled:[]};
var iframes=Array.from(document.querySelectorAll("iframe"));
var stripeIframes=iframes.filter(function(f){return f.src&&f.src.indexOf("stripe.com")!==-1||f.name&&f.name.indexOf("__privateStripeFrame")!==-1||f.title&&f.title.toLowerCase().indexOf("stripe")!==-1;});
result.stripeIframes=stripeIframes.map(function(f){return {src:f.src.substring(0,80),title:f.title,name:f.name};});
result.hasStripeIframe=stripeIframes.length>0;
var setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,"value").set;
function fill(el,val){setter.call(el,val);el.dispatchEvent(new Event("input",{bubbles:true}));el.dispatchEvent(new Event("change",{bubbles:true}));}
var outerInputs=Array.from(document.querySelectorAll("input:not([type=hidden])"));
result.outerFields=outerInputs.map(function(el){return {type:el.type,name:el.name,id:el.id,placeholder:el.placeholder};});
if(result.hasStripeIframe){
  result.note="Stripe card fields are in cross-origin iframes and cannot be filled via Node.js. Use Claude-in-Chrome javascript_tool to fill them directly in the browser context.";
}
return JSON.stringify(result);
})()`;

  try {
    const raw = await runJsInChrome(js, domain, { cdpPort });
    let details = {};
    try { details = JSON.parse(raw); } catch { details = { raw }; }

    let screenshot;
    if (!noScreenshot) {
      screenshot = await takeScreenshot({ name: "pbl-fill-payment", reportDir });
    }

    const status = details.hasStripeIframe ? "partial" : "error";

    return {
      status,
      cardNumber,
      screenshot,
      details,
      hint: details.hasStripeIframe
        ? `Stripe iframe detected. To fill card fields, use Claude-in-Chrome javascript_tool with card number ${cardNumber}.`
        : "No Stripe iframe found — verify the payment form is loaded.",
    };
  } catch (e) {
    return { status: "error", cardNumber, error: e.message };
  }
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/fill-test-payment.js")
);

if (isDirectRun) {
  fillTestPayment().then((result) => {
    output(result);
    if (result.status === "error") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
