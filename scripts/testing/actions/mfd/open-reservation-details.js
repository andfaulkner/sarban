#!/usr/bin/env node
/**
 * Navigate to a reservation's details tab.
 *
 * Navigates to /#/reservations/{reservationId}/details and waits for
 * the details tab to load.
 *
 * Usage:
 *   node scripts/testing/actions/mfd/open-reservation-details.js --reservation-id 12345 --property-id 177070
 *
 * JSON output (stdout):
 *   { status: "loaded"|"error"|"timeout"|"auth_required", url, screenshot?, state, elapsed }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { navigateToPage } from "./navigate-to-page.js";

const { values: args } = parseArgs({
  options: {
    "reservation-id": { type: "string" },
    "property-id": { type: "string" },
    env: { type: "string", default: "stage" },
    "cdp-port": { type: "string", default: "9222" },
    "timeout-ms": { type: "string", default: "30000" },
    "report-dir": { type: "string" },
    "no-screenshot": { type: "boolean", default: false },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.help) {
  process.stderr.write(`
open-reservation-details — Navigate to a reservation's details tab

Usage:
  node scripts/testing/actions/mfd/open-reservation-details.js --reservation-id 12345 --property-id 177070

Options:
  --reservation-id ID   Reservation ID (required)
  --property-id ID      Property ID
  --env ENV             stage (default) or prod
  --timeout-ms MS       Page load timeout (default: 30000)
  --report-dir DIR      Screenshot output directory
  --no-screenshot       Skip screenshot
`);
  process.exit(0);
}

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

async function openReservationDetails(opts = {}) {
  const reservationId = opts.reservationId || args["reservation-id"];
  if (!reservationId) {
    return { status: "error", error: "Missing --reservation-id" };
  }

  return navigateToPage({
    route: `/reservations/${reservationId}/details`,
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
  process.argv[1].endsWith("/open-reservation-details.js")
);

if (isDirectRun) {
  openReservationDetails().then((result) => {
    output(result);
    if (result.status !== "loaded") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}

export { openReservationDetails };
