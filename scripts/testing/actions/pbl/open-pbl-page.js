#!/usr/bin/env node
/**
 * Navigate to a PBL URL (local or staging) and wait for the payment form to load.
 *
 * Usage:
 *   node scripts/testing/actions/pbl/open-pbl-page.js --url "https://hotels.cloudbeds-stage.com/pbl/abc123"
 *   node scripts/testing/actions/pbl/open-pbl-page.js --url "http://localhost:3000/pbl/abc123"
 *
 * JSON output (stdout):
 *   { status: "loaded"|"error"|"timeout", url, screenshot?, state, elapsed }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { openInChrome, sleep } from "../../../staging/shared/chrome-api.js";
import { PageState, waitForPblState } from "../../page-detection.js";
import { takeScreenshot } from "../mfd/common/take-screenshot.js";

const { values: args } = parseArgs({
  options: {
    url: { type: "string" },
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

function domainFromUrl(url) {
  try {
    return new URL(url).hostname;
  } catch {
    return "localhost";
  }
}

export async function openPblPage(opts = {}) {
  const url = opts.url || args.url;
  const cdpPort = opts.cdpPort || args["cdp-port"];
  const timeoutMs = parseInt(opts.timeoutMs || args["timeout-ms"], 10);
  const reportDir = opts.reportDir || args["report-dir"];
  const noScreenshot = opts.noScreenshot ?? args["no-screenshot"];

  if (!url) {
    return { status: "error", error: "Missing --url" };
  }

  const domain = domainFromUrl(url);

  openInChrome(url);
  await sleep(2000);

  const loadResult = await waitForPblState(domain, {
    targetState: PageState.LOADED,
    timeoutMs,
    cdpPort,
  });

  let screenshot;
  if (!noScreenshot) {
    screenshot = await takeScreenshot({
      name: `pbl-open-${loadResult.state === PageState.LOADED ? "ok" : "fail"}`,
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
  process.argv[1].endsWith("/open-pbl-page.js")
);

if (isDirectRun) {
  openPblPage().then((result) => {
    output(result);
    if (result.status !== "loaded") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
