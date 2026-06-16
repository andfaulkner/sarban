#!/usr/bin/env node
/**
 * Page navigator — unified entry point for navigating to any page.
 *
 * Accepts a target (page name, route, or app identifier) and delegates
 * to the appropriate action script.
 *
 * Usage:
 *   node scripts/testing/navigate.js --target dashboard --property-id 177070
 *   node scripts/testing/navigate.js --target /cloudbeds_payments --property-id 177070
 *   node scripts/testing/navigate.js --target reservation:12345 --property-id 177070
 *   node scripts/testing/navigate.js --target folio:12345 --property-id 177070
 *   node scripts/testing/navigate.js --target booking-engine --property-id 177070
 *   node scripts/testing/navigate.js --target pbl --url "https://hotels.cloudbeds-stage.com/pbl/abc123"
 *
 * JSON output (stdout):
 *   Delegates to the target script's output format.
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";

const { values: args } = parseArgs({
  options: {
    target: { type: "string" },
    "property-id": { type: "string" },
    env: { type: "string", default: "stage" },
    "reservation-id": { type: "string" },
    url: { type: "string" },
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
navigate — Unified page navigator

Usage:
  node scripts/testing/navigate.js --target <target> [options]

Targets (MFD pages):
  dashboard, reservations, payments, calendar, availability
  manage, manage-finance, manage-property, manage-policies
  manage-accommodations, manage-segments
  user-profile, insights, reports, housekeeping
  groups-events, accounting, inbox, tickets, spaces
  government, utilities-documents, import-cards

Targets (MFD routes — passed through to navigate-to-page):
  /dashboard, /cloudbeds_payments, /reservations, etc.

Targets (MFD entities):
  reservation:<id>   — open a specific reservation
  folio:<id>         — open a reservation's folio

Targets (other apps):
  booking-engine     — requires --property-id
  pbl                — requires --url

Options:
  --property-id ID    Property ID for MFD and booking-engine targets
  --env ENV           stage (default) or prod
  --reservation-id ID Reservation ID (alternative to reservation:<id> syntax)
  --url URL           PBL URL (for pbl target)
  --timeout-ms MS     Page load timeout (default: 30000)
  --report-dir DIR    Screenshot output directory
  --no-screenshot     Skip screenshot
`);
  process.exit(0);
}

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

// Maps page name → action script module path (relative to this file's dir)
const MFD_PAGE_MAP = {
  "dashboard": "./actions/mfd/open-dashboard.js",
  "reservations": "./actions/mfd/open-reservations.js",
  "payments": "./actions/mfd/open-payments-overview.js",
  "calendar": "./actions/mfd/open-calendar.js",
  "availability": "./actions/mfd/open-availability.js",
  "manage": "./actions/mfd/open-manage.js",
  "manage-finance": "./actions/mfd/open-manage-finance.js",
  "manage-property": "./actions/mfd/open-manage-property.js",
  "manage-policies": "./actions/mfd/open-manage-policies.js",
  "manage-accommodations": "./actions/mfd/open-manage-accommodations.js",
  "manage-segments": "./actions/mfd/open-manage-segments.js",
  "user-profile": "./actions/mfd/open-user-profile.js",
  "insights": "./actions/mfd/open-insights.js",
  "reports": "./actions/mfd/open-reports.js",
  "housekeeping": "./actions/mfd/open-housekeeping.js",
  "groups-events": "./actions/mfd/open-groups-events.js",
  "accounting": "./actions/mfd/open-accounting.js",
  "inbox": "./actions/mfd/open-inbox.js",
  "tickets": "./actions/mfd/open-tickets.js",
  "spaces": "./actions/mfd/open-spaces.js",
  "government": "./actions/mfd/open-government.js",
  "utilities-documents": "./actions/mfd/open-utilities-documents.js",
  "import-cards": "./actions/mfd/open-import-cards.js",
};

function buildSharedOpts() {
  return {
    propertyId: args["property-id"],
    env: args.env,
    cdpPort: args["cdp-port"],
    timeoutMs: args["timeout-ms"],
    reportDir: args["report-dir"],
    noScreenshot: args["no-screenshot"],
  };
}

export async function navigate(opts = {}) {
  const target = opts.target || args.target;
  if (!target) {
    return { status: "error", error: "Missing --target" };
  }

  const shared = {
    propertyId: opts.propertyId || args["property-id"],
    env: opts.env || args.env || "stage",
    cdpPort: opts.cdpPort || args["cdp-port"],
    timeoutMs: opts.timeoutMs || args["timeout-ms"],
    reportDir: opts.reportDir || args["report-dir"],
    noScreenshot: opts.noScreenshot ?? args["no-screenshot"],
  };

  // --- MFD entity targets ---
  if (target.startsWith("reservation:")) {
    const reservationId = target.slice("reservation:".length);
    const { openReservation } = await import("./actions/mfd/open-reservation.js");
    return openReservation({ ...shared, reservationId });
  }

  if (target.startsWith("folio:")) {
    const reservationId = target.slice("folio:".length);
    const { openReservationFolio } = await import("./actions/mfd/open-reservation-folio.js");
    return openReservationFolio({ ...shared, reservationId });
  }

  // --- Booking Engine ---
  if (target === "booking-engine") {
    if (!shared.propertyId) {
      return { status: "error", error: "booking-engine target requires --property-id" };
    }
    const { openBookingEngine } = await import("./actions/be/open-booking-engine.js");
    return openBookingEngine(shared);
  }

  // --- PBL ---
  if (target === "pbl") {
    const url = opts.url || args.url;
    if (!url) {
      return { status: "error", error: "pbl target requires --url" };
    }
    const { openPblPage } = await import("./actions/pbl/open-pbl-page.js");
    return openPblPage({ ...shared, url });
  }

  // --- MFD route (starts with /) ---
  if (target.startsWith("/")) {
    const { navigateToPage } = await import("./actions/mfd/navigate-to-page.js");
    return navigateToPage({ ...shared, route: target });
  }

  // --- Named MFD pages ---
  const scriptPath = MFD_PAGE_MAP[target];
  if (scriptPath) {
    const mod = await import(scriptPath);
    const exportName = Object.keys(mod).find((k) => typeof mod[k] === "function");
    if (!exportName) {
      return { status: "error", error: `No exported function found in ${scriptPath}` };
    }
    return mod[exportName](shared);
  }

  return {
    status: "error",
    error: `Unknown target: "${target}". Run with --help to see valid targets.`,
  };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/navigate.js")
);

if (isDirectRun) {
  navigate().then((result) => {
    output(result);
    if (result.status !== "loaded" && result.status !== "ok") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
