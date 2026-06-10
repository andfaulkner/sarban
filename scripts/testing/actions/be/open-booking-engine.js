#!/usr/bin/env node
/**
 * Navigate to a property's booking engine page and wait for it to load.
 *
 * Usage:
 *   node scripts/testing/actions/be/open-booking-engine.js --property-id 177070
 *   node scripts/testing/actions/be/open-booking-engine.js --property-id 177070 --env stage
 *
 * JSON output (stdout):
 *   { status: "loaded"|"error"|"timeout", url, screenshot?, state, elapsed }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { openInChrome, sleep } from "../../../staging/shared/chrome-api.js";
import { PageState, waitForBeState } from "../../page-detection.js";
import { takeScreenshot } from "../mfd/common/take-screenshot.js";

const { values: args } = parseArgs({
  options: {
    "property-id": { type: "string" },
    env: { type: "string", default: "stage" },
    "cdp-port": { type: "string", default: "9222" },
    "timeout-ms": { type: "string", default: "30000" },
    "report-dir": { type: "string" },
    "no-screenshot": { type: "boolean", default: false },
  },
  strict: false,
});

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

function buildBeUrl(propertyId, env) {
  const host = env === "prod" ? "hotels.cloudbeds.com" : "hotels.cloudbeds-stage.com";
  return `https://${host}/reservation/${propertyId}`;
}

export async function openBookingEngine(opts = {}) {
  const propertyId = opts.propertyId || args["property-id"];
  const env = opts.env || args.env || "stage";
  const cdpPort = opts.cdpPort || args["cdp-port"];
  const timeoutMs = parseInt(opts.timeoutMs || args["timeout-ms"], 10);
  const reportDir = opts.reportDir || args["report-dir"];
  const noScreenshot = opts.noScreenshot ?? args["no-screenshot"];

  if (!propertyId) {
    return { status: "error", error: "Missing --property-id" };
  }

  const url = buildBeUrl(propertyId, env);
  const domain = env === "prod" ? "cloudbeds.com" : "cloudbeds-stage.com";

  openInChrome(url);
  await sleep(2000);

  const loadResult = await waitForBeState(domain, {
    targetState: PageState.LOADED,
    timeoutMs,
    cdpPort,
  });

  let screenshot;
  if (!noScreenshot) {
    screenshot = await takeScreenshot({
      name: `be-open-${propertyId}-${loadResult.state === PageState.LOADED ? "ok" : "fail"}`,
      reportDir,
    });
  }

  const statusMap = {
    [PageState.LOADED]: "loaded",
    [PageState.LOADING]: "timeout",
    [PageState.ERROR]: "error",
    [PageState.BLANK]: "error",
  };

  return {
    status: statusMap[loadResult.state] || "error",
    url,
    screenshot,
    state: loadResult.state,
    elapsed: loadResult.elapsed,
    details: loadResult.details,
  };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/open-booking-engine.js")
);

if (isDirectRun) {
  openBookingEngine().then((result) => {
    output(result);
    if (result.status !== "loaded") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
