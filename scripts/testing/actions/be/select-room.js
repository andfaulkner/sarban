#!/usr/bin/env node
/**
 * Select a room type from the booking engine widget.
 *
 * Injects JS to find room type selection elements and click the target one.
 *
 * Usage:
 *   node scripts/testing/actions/be/select-room.js
 *   node scripts/testing/actions/be/select-room.js --room-index 1
 *
 * JSON output (stdout):
 *   { status: "ok"|"error", roomIndex, details }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { runJsInChrome } from "../../../staging/shared/chrome-api.js";

const { values: args } = parseArgs({
  options: {
    "room-index": { type: "string", default: "0" },
    env: { type: "string", default: "stage" },
    "cdp-port": { type: "string", default: "9222" },
    "timeout-ms": { type: "string", default: "15000" },
  },
  strict: false,
});

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

export async function selectRoom(opts = {}) {
  const roomIndex = parseInt(opts.roomIndex || args["room-index"], 10);
  const env = opts.env || args.env || "stage";
  const cdpPort = opts.cdpPort || args["cdp-port"];

  const domain = env === "prod" ? "cloudbeds.com" : "cloudbeds-stage.com";

  const js = `(function(){
var idx=${roomIndex};
var selectors=[
  "[class*=room-type] button,[class*=RoomType] button",
  "[class*=room-select] button,[class*=RoomSelect] button",
  "[data-testid*=room] button,[data-testid*=select-room]",
  "button[class*=select],[class*=booking] [class*=room] button",
  "[class*=accommodation] button"
];
var candidates=[];
for(var i=0;i<selectors.length;i++){
  var found=Array.from(document.querySelectorAll(selectors[i]));
  if(found.length>0){candidates=found;break;}
}
var result={total:candidates.length,index:idx};
if(candidates.length===0){result.error="no room buttons found";return JSON.stringify(result);}
var target=candidates[idx];
if(!target){result.error="index out of range";return JSON.stringify(result);}
result.text=target.textContent.trim().substring(0,100);
target.click();
result.clicked=true;
return JSON.stringify(result);
})()`;

  try {
    const raw = await runJsInChrome(js, domain, { cdpPort });
    let details = {};
    try { details = JSON.parse(raw); } catch { details = { raw }; }
    const status = details.clicked ? "ok" : "error";
    return { status, roomIndex, details };
  } catch (e) {
    return { status: "error", roomIndex, error: e.message };
  }
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/select-room.js")
);

if (isDirectRun) {
  selectRoom().then((result) => {
    output(result);
    if (result.status === "error") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
