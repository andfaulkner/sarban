#!/usr/bin/env node
/**
 * Navigate to /#/manage/accommodations/types and wait for it to load.
 *
 * Delegates to navigate-to-page.js with route=/manage/accommodations/types.
 *
 * Usage:
 *   node scripts/testing/actions/mfd/open-manage-accommodations.js --property-id 177070
 *
 * JSON output (stdout):
 *   { status: "loaded"|"error"|"timeout"|"auth_required", url, screenshot?, state, elapsed }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { navigateToPage } from "./navigate-to-page.js";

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

async function openManageAccommodations(opts = {}) {
  return navigateToPage({
    route: "/manage/accommodations/types",
    propertyId: opts.propertyId || args["property-id"],
    env: opts.env || args.env,
    cdpPort: opts.cdpPort || args["cdp-port"],
    timeoutMs: opts.timeoutMs || args["timeout-ms"],
    reportDir: opts.reportDir || args["report-dir"],
    noScreenshot: opts.noScreenshot ?? args["no-screenshot"],
  });
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/open-manage-accommodations.js")
);

if (isDirectRun) {
  openManageAccommodations().then((result) => {
    output(result);
    if (result.status !== "loaded") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}

export { openManageAccommodations };
