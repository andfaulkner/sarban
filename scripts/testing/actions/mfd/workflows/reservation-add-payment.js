#!/usr/bin/env node
/**
 * Workflow: Open a reservation, navigate to its folio, then click Add Payment.
 *
 * Chains: open-reservation → open-reservation-folio → click-add-payment
 * Does NOT include login — run login.js first if needed.
 *
 * Usage:
 *   node scripts/testing/actions/mfd/workflows/reservation-add-payment.js \
 *     --reservation-id 12345 --property-id 177070
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { openReservation } from "../open-reservation.js";
import { openReservationFolio } from "../open-reservation-folio.js";
import { clickAddPayment } from "../click-add-payment.js";

const { values: args } = parseArgs({
  options: {
    "reservation-id": { type: "string" },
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

async function reservationAddPayment(opts = {}) {
  const shared = {
    reservationId: opts.reservationId || args["reservation-id"],
    propertyId: opts.propertyId || args["property-id"],
    env: opts.env || args.env,
    cdpPort: opts.cdpPort || args["cdp-port"],
    timeoutMs: opts.timeoutMs || args["timeout-ms"],
    reportDir: opts.reportDir || args["report-dir"],
    noScreenshot: opts.noScreenshot ?? args["no-screenshot"],
  };

  const start = Date.now();
  const steps = [];

  const step1 = await openReservation(shared);
  steps.push({ name: "open-reservation", ...step1 });
  if (step1.status !== "loaded") {
    return { status: step1.status, steps, totalElapsed: Date.now() - start };
  }

  const step2 = await openReservationFolio(shared);
  steps.push({ name: "open-reservation-folio", ...step2 });
  if (step2.status !== "loaded") {
    return { status: step2.status, steps, totalElapsed: Date.now() - start };
  }

  const step3 = await clickAddPayment(shared);
  steps.push({ name: "click-add-payment", ...step3 });

  return {
    status: step3.status,
    steps,
    url: step3.url,
    screenshot: step3.screenshot,
    totalElapsed: Date.now() - start,
  };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/reservation-add-payment.js")
);

if (isDirectRun) {
  reservationAddPayment().then((result) => {
    output(result);
    if (result.status !== "loaded") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}

export { reservationAddPayment };
