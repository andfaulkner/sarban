#!/usr/bin/env node
/**
 * Workflow: Navigate to Settings → Accommodations.
 *
 * Chains: open-manage → open-manage-accommodations
 * Does NOT include login — run login.js first if needed.
 *
 * Usage:
 *   node scripts/testing/actions/mfd/workflows/settings-accommodations.js --property-id 177070
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { openManage } from "../open-manage.js";
import { openManageAccommodations } from "../open-manage-accommodations.js";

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

async function settingsAccommodations(opts = {}) {
  const shared = {
    propertyId: opts.propertyId || args["property-id"],
    env: opts.env || args.env,
    cdpPort: opts.cdpPort || args["cdp-port"],
    timeoutMs: opts.timeoutMs || args["timeout-ms"],
    reportDir: opts.reportDir || args["report-dir"],
    noScreenshot: opts.noScreenshot ?? args["no-screenshot"],
  };

  const start = Date.now();
  const steps = [];

  const step1 = await openManage(shared);
  steps.push({ name: "open-manage", ...step1 });
  if (step1.status !== "loaded") {
    return { status: step1.status, steps, totalElapsed: Date.now() - start };
  }

  const step2 = await openManageAccommodations(shared);
  steps.push({ name: "open-manage-accommodations", ...step2 });

  return {
    status: step2.status,
    steps,
    url: step2.url,
    screenshot: step2.screenshot,
    totalElapsed: Date.now() - start,
  };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/settings-accommodations.js")
);

if (isDirectRun) {
  settingsAccommodations().then((result) => {
    output(result);
    if (result.status !== "loaded") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}

export { settingsAccommodations };
