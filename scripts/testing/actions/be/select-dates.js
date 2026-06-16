#!/usr/bin/env node
/**
 * Pick check-in/check-out dates on the booking engine widget.
 *
 * Injects JS to locate date picker inputs and set values programmatically,
 * dispatching the appropriate DOM events to trigger React state updates.
 *
 * Usage:
 *   node scripts/testing/actions/be/select-dates.js --checkin 2026-07-01 --checkout 2026-07-05
 *
 * JSON output (stdout):
 *   { status: "ok"|"error", checkin, checkout, details }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { runJsInChrome } from "../../../staging/shared/chrome-api.js";

const { values: args } = parseArgs({
  options: {
    checkin: { type: "string" },
    checkout: { type: "string" },
    env: { type: "string", default: "stage" },
    "cdp-port": { type: "string", default: "9222" },
    "timeout-ms": { type: "string", default: "15000" },
  },
  strict: false,
});

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

function defaultDate(offsetDays) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

export async function selectDates(opts = {}) {
  const checkin = opts.checkin || args.checkin || defaultDate(1);
  const checkout = opts.checkout || args.checkout || defaultDate(2);
  const env = opts.env || args.env || "stage";
  const cdpPort = opts.cdpPort || args["cdp-port"];

  const domain = env === "prod" ? "cloudbeds.com" : "cloudbeds-stage.com";

  const js = `(function(){
var ci="${checkin}";
var co="${checkout}";
function setVal(el,val){
  var nativeInputValueSetter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,"value").set;
  nativeInputValueSetter.call(el,val);
  el.dispatchEvent(new Event("input",{bubbles:true}));
  el.dispatchEvent(new Event("change",{bubbles:true}));
}
var inputs=Array.from(document.querySelectorAll("input[type=date],input[placeholder*=check],input[placeholder*=Check],input[name*=check],input[name*=date],input[class*=date],input[class*=Date]"));
var ciInput=inputs.find(function(el){return el.name&&(el.name.toLowerCase().indexOf("in")!==-1||el.name.toLowerCase().indexOf("arrival")!==-1||el.name.toLowerCase().indexOf("checkin")!==-1)||el.placeholder&&el.placeholder.toLowerCase().indexOf("check-in")!==-1})||inputs[0];
var coInput=inputs.find(function(el){return el.name&&(el.name.toLowerCase().indexOf("out")!==-1||el.name.toLowerCase().indexOf("departure")!==-1||el.name.toLowerCase().indexOf("checkout")!==-1)||el.placeholder&&el.placeholder.toLowerCase().indexOf("check-out")!==-1})||inputs[1];
var result={checkin:ci,checkout:co,inputs:inputs.length,set:[]};
if(ciInput){setVal(ciInput,ci);result.set.push("checkin");}
if(coInput){setVal(coInput,co);result.set.push("checkout");}
return JSON.stringify(result);
})()`;

  try {
    const raw = await runJsInChrome(js, domain, { cdpPort });
    let details = {};
    try { details = JSON.parse(raw); } catch { details = { raw }; }
    const status = details.set && details.set.length === 2 ? "ok" : "partial";
    return { status, checkin, checkout, details };
  } catch (e) {
    return { status: "error", checkin, checkout, error: e.message };
  }
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/select-dates.js")
);

if (isDirectRun) {
  selectDates().then((result) => {
    output(result);
    if (result.status === "error") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
