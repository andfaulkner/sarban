#!/usr/bin/env node
/**
 * Fill the guest information form on the booking engine.
 *
 * Injects JS to locate and fill name/email fields, dispatching React-compatible
 * input events to trigger form state updates.
 *
 * Usage:
 *   node scripts/testing/actions/be/fill-guest-details.js
 *   node scripts/testing/actions/be/fill-guest-details.js --first-name Jane --last-name Doe --email jane@example.com
 *
 * JSON output (stdout):
 *   { status: "ok"|"partial"|"error", details }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { runJsInChrome } from "../../../staging/shared/chrome-api.js";

const { values: args } = parseArgs({
  options: {
    "first-name": { type: "string", default: "Test" },
    "last-name": { type: "string", default: "Guest" },
    email: { type: "string", default: "test@example.com" },
    env: { type: "string", default: "stage" },
    "cdp-port": { type: "string", default: "9222" },
    "timeout-ms": { type: "string", default: "15000" },
  },
  strict: false,
});

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

export async function fillGuestDetails(opts = {}) {
  const firstName = opts.firstName || args["first-name"] || "Test";
  const lastName = opts.lastName || args["last-name"] || "Guest";
  const email = opts.email || args.email || "test@example.com";
  const env = opts.env || args.env || "stage";
  const cdpPort = opts.cdpPort || args["cdp-port"];

  const domain = env === "prod" ? "cloudbeds.com" : "cloudbeds-stage.com";

  const js = `(function(){
var fn="${firstName}";
var ln="${lastName}";
var em="${email}";
var setter=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,"value").set;
function fill(el,val){setter.call(el,val);el.dispatchEvent(new Event("input",{bubbles:true}));el.dispatchEvent(new Event("change",{bubbles:true}));}
function findInput(attrs){
  var all=Array.from(document.querySelectorAll("input[type=text],input[type=email],input:not([type])"));
  for(var i=0;i<attrs.length;i++){
    var a=attrs[i];
    var found=all.find(function(el){
      return (el.name&&el.name.toLowerCase().indexOf(a)!==-1)||(el.id&&el.id.toLowerCase().indexOf(a)!==-1)||(el.placeholder&&el.placeholder.toLowerCase().indexOf(a)!==-1)||(el.getAttribute("autocomplete")&&el.getAttribute("autocomplete").indexOf(a)!==-1);
    });
    if(found)return found;
  }
  return null;
}
var result={filled:[]};
var fnEl=findInput(["first","fname","firstname","given"]);
if(fnEl){fill(fnEl,fn);result.filled.push("firstName");}
var lnEl=findInput(["last","lname","lastname","surname","family"]);
if(lnEl){fill(lnEl,ln);result.filled.push("lastName");}
var emEl=findInput(["email","mail"]);
if(emEl){fill(emEl,em);result.filled.push("email");}
result.firstName=fn;result.lastName=ln;result.email=em;
return JSON.stringify(result);
})()`;

  try {
    const raw = await runJsInChrome(js, domain, { cdpPort });
    let details = {};
    try { details = JSON.parse(raw); } catch { details = { raw }; }
    const filledCount = details.filled ? details.filled.length : 0;
    const status = filledCount === 3 ? "ok" : filledCount > 0 ? "partial" : "error";
    return { status, firstName, lastName, email, details };
  } catch (e) {
    return { status: "error", firstName, lastName, email, error: e.message };
  }
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/fill-guest-details.js")
);

if (isDirectRun) {
  fillGuestDetails().then((result) => {
    output(result);
    if (result.status === "error") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
