#!/usr/bin/env node
/**
 * Create a Pay By Link on a Cloudbeds staging property.
 *
 * CLI mode:
 *   node scripts/create-pay-by-link.js \
 *     --property-id 177070 --reservation-room-id 39191110 \
 *     --amount 5 --email guest@test.com
 *
 * Wizard mode (no required args):
 *   node scripts/create-pay-by-link.js
 *
 * Executes API calls through your authenticated Chrome browser session.
 * macOS: Enable Chrome > View > Developer > Allow JavaScript from Apple Events
 * Linux: Start Chrome with --remote-debugging-port=9222
 */

import { parseArgs } from "node:util";
import { execSync } from "node:child_process";
import { createInterface } from "node:readline";
import { fetchJson } from "./shared/chrome-api.js";
import { loadProperties, selectProperty, randomGuestName } from "./shared/property-selector.js";
import { getReservations, getReservationDetail } from "./shared/reservation-api.js";
import { checkPblGateway } from "./shared/gateway-check.js";

// Colors (stderr only)
const isTTY = process.stderr.isTTY;
const BOLD = isTTY ? "\x1b[1m" : "";
const DIM = isTTY ? "\x1b[2m" : "";
const CYAN = isTTY ? "\x1b[36m" : "";
const GREEN = isTTY ? "\x1b[32m" : "";
const RED = isTTY ? "\x1b[31m" : "";
const RESET = isTTY ? "\x1b[0m" : "";

// ---------------------------------------------------------------------------
// Arg parsing
// ---------------------------------------------------------------------------

const { values: args } = parseArgs({
  options: {
    "property-id": { type: "string" },
    "reservation-room-id": { type: "string" },
    amount: { type: "string" },
    email: { type: "string" },
    domain: { type: "string", default: "" },
    "expires-after": { type: "string", default: "5" },
    description: { type: "string", default: "" },
    "auth-payment": { type: "boolean", default: false },
    "smart-policy": { type: "boolean", default: false },
    "folio-id": { type: "string", default: "0" },
    "inventory-type": { type: "string", default: "reservation_room" },
    "skip-gateway-check": { type: "boolean", default: false },
    "cdp-port": { type: "string", default: "9222" },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.help) {
  process.stderr.write(`
${BOLD}create-pay-by-link${RESET} — Create a Pay By Link on a staging property

${BOLD}Usage:${RESET}
  node scripts/create-pay-by-link.js [options]
  ./cb create-pbl [options]

  With no required options, enters interactive wizard mode.

${BOLD}Required (CLI mode):${RESET}
  --property-id ID              Property ID
  --reservation-room-id ID      Reservation room ID
  --amount NUMBER               Amount in property currency
  --email EMAIL                 Guest email address

${BOLD}Optional:${RESET}
  --domain DOMAIN               Override base domain
  --expires-after DAYS          Days until expiry (default: 5)
  --description TEXT            Private note
  --auth-payment                Auth (hold) instead of charge
  --smart-policy                Assign to Smart Policy (card-only guest page)
  --folio-id ID                 Folio ID (default: 0)
  --skip-gateway-check          Send even if the property has no processing-ready gateway
  --inventory-type TYPE         reservation_room (default), reservation,
                                group_profile, house_account, accounts_receivable_ledger

${BOLD}Examples:${RESET}
  ./cb create-pbl --property-id 177070 --reservation-room-id 39191110 \\
    --amount 50 --email guest@example.com

  ./cb create-pbl --property-id 177070 --reservation-room-id 39191110 \\
    --amount 200 --email guest@example.com --auth-payment --expires-after 10

  ./cb create-pbl  ${DIM}# wizard mode${RESET}
`);
  process.exit(0);
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function prompt(rl, question) {
  return new Promise((resolve) => rl.question(question, resolve));
}

async function ensureGatewayReady(domain, propertyId) {
  if (args["skip-gateway-check"]) return;
  const { ready, summary } = await checkPblGateway(domain, propertyId);
  if (ready === false) {
    process.stderr.write(`${RED}No processing-ready payment gateway on property ${propertyId} (${summary}).${RESET}\n`);
    process.stderr.write(`${RED}MFD rejects /connect/PayByLink/create with "The access denied!" for such properties. Pick another PBL property (./cb create-pbl lists them) or pass --skip-gateway-check to send anyway.${RESET}\n`);
    process.exit(1);
  }
  if (ready === null) {
    process.stderr.write(`${DIM}Could not verify gateway status (${summary}) — continuing.${RESET}\n`);
  }
}

// ---------------------------------------------------------------------------
// PBL creation
// ---------------------------------------------------------------------------

async function createPBL({ domain, propertyId, reservationRoomId, amount, email, expiresAfter, description, authPayment, smartPolicy, folioId, inventoryType }) {
  const payment = JSON.stringify({
    paid: amount,
    expiresAfter,
    email,
    description: description || "",
    authPayment: authPayment || false,
    inventoryObjectType: {
      type: inventoryType || "reservation_room",
      id: String(reservationRoomId),
    },
    ...(smartPolicy && {
      metadata: { assign_to_smart_policy: true },
    }),
  });
  const inventoryObject = JSON.stringify({
    type: inventoryType || "reservation_room",
    id: String(reservationRoomId),
  });

  const fields = {
    property_id: String(propertyId),
    payment,
    inventory_object: inventoryObject,
  };
  if (folioId && folioId !== "0") fields.folio_id = String(folioId);

  return fetchJson(domain, "/connect/PayByLink/create", fields);
}

function buildLocalhostUrl(pblUrl) {
  const hashIdx = pblUrl.indexOf("#/payment/");
  if (hashIdx === -1) return null;
  return `https://localhost:3000/${pblUrl.slice(hashIdx)}`;
}

function displayResult(data, { interactive = false, region = "" } = {}) {
  if (!data.success) {
    process.stderr.write(`${RED}API returned success=false:${RESET}\n`);
    process.stderr.write(JSON.stringify(data, null, 2) + "\n");
    if (data.statusMessage === "Entity not related to this property") {
      process.stderr.write(`${DIM}Hint: the reservation room belongs to a different property than --property-id. On multi-property organisations, make sure the room ID comes from a reservation on this property.${RESET}\n`);
    }
    if (data.permission === "denied") {
      process.stderr.write(`${DIM}Hint: MFD returns this when the PBL feature is off for the property, the user lacks the "Process credit cards" permission, or no processing-ready gateway exists (DLocal / Stripe VERIFIED, or Stripe with charges enabled).${RESET}\n`);
    }
    process.exit(1);
  }

  const d = data.data;
  const localhostUrl = buildLocalhostUrl(d.url || "");
  const devRegion = region.toLowerCase().replace(/[^a-z0-9]/g, "") || "us1";

  process.stderr.write(`\n${GREEN}${BOLD}Pay By Link created successfully!${RESET}\n\n`);
  process.stderr.write(`  ID:        ${d.id}\n`);
  process.stderr.write(`  URL:       ${CYAN}${d.url}${RESET}\n`);
  if (localhostUrl) {
    process.stderr.write(`  Localhost: ${CYAN}${localhostUrl}${RESET}\n`);
  }
  process.stderr.write(`  Amount:    ${d.amount} ${d.currency}\n`);
  process.stderr.write(`  Capture:   ${d.captureMethod}\n`);
  process.stderr.write(`  Expires:   ${d.expiresAt || "never"}\n`);
  process.stderr.write(`  Created:   ${d.createdAt}\n`);
  if (d.notes) process.stderr.write(`  Notes:     ${d.notes}\n`);
  process.stderr.write("\n");

  if (localhostUrl) {
    process.stderr.write(`  ${DIM}If the PBL doesn't appear on localhost, run this in the browser console, then refresh the page:${RESET}\n`);
    process.stderr.write(`  ${DIM}  __dev__.setDevUrlsTo.${devRegion}()${RESET}\n\n`);
    process.stderr.write(`  ${DIM}To load the PBL locally (if not already running):${RESET}\n`);
    process.stderr.write(`  ${DIM}  cd ./repos/payment-sdk-workspaces && ./psw start${RESET}\n\n`);
  }

  if (interactive && localhostUrl && process.stdin.isTTY) {
    const rl = createInterface({ input: process.stdin, output: process.stderr });
    rl.question(`  Open in Chrome? ${DIM}[Y/n]${RESET} `, (answer) => {
      rl.close();
      if (!answer || answer.match(/^[Yy]/)) {
        try {
          execSync(`open -a "Google Chrome" ${JSON.stringify(localhostUrl)}`, { stdio: "ignore", timeout: 5000 });
        } catch {
          execSync(`xdg-open ${JSON.stringify(localhostUrl)}`, { stdio: "ignore", timeout: 5000 });
        }
      }
      process.stdout.write(JSON.stringify(data.data, null, 2) + "\n", () => {
        process.stderr.write(`\nPBL URL\n-------\n${d.url}\n\n`);
      });
    });
  } else {
    process.stdout.write(JSON.stringify(data.data, null, 2) + "\n", () => {
      process.stderr.write(`\nPBL URL\n-------\n${d.url}\n\n`);
    });
  }
}

// ---------------------------------------------------------------------------
// Wizard mode
// ---------------------------------------------------------------------------

async function wizard() {
  const rl = createInterface({ input: process.stdin, output: process.stderr });

  try {
    process.stderr.write(`\n${BOLD}Create a Pay By Link${RESET} ${DIM}(wizard mode)${RESET}\n`);

    // 1. Select property (pass rl to avoid double-echo)
    const properties = loadProperties({ pblOnly: true });
    if (properties.length === 0) {
      throw new Error("No PBL-enabled staging properties found in example-hotels.csv");
    }
    const property = await selectProperty(properties, { rl });
    const domain = args.domain || property.domain;
    const propertyId = property.propertyId;

    // 2. Fetch and select reservation
    process.stderr.write(`${DIM}Fetching reservations...${RESET}\n`);

    let reservations = await getReservations(domain, propertyId, { pageSize: 20 });

    if (reservations.length === 0) {
      throw new Error("No reservations found on this property. Create one first.");
    }

    process.stderr.write(`\n${BOLD}Select a reservation${RESET} (${reservations.length} found)\n\n`);

    for (let i = 0; i < reservations.length; i++) {
      const r = reservations[i];
      const num = String(i + 1).padStart(2);
      const name = (r.guestName || "Unknown").padEnd(30);
      const dates = `${r.checkIn || "?"} → ${r.checkOut || "?"}`;
      const bal = r.balance > 0 ? `$${r.balance}` : "";
      process.stderr.write(
        `  ${CYAN}${num})${RESET} ${name} ${DIM}${dates}  ${r.status}  ${bal}${RESET}\n`
      );
    }

    process.stderr.write("\n");
    const resAnswer = await prompt(rl, `  Select [1-${reservations.length}]: `);
    const resIdx = parseInt(resAnswer, 10) - 1;

    if (isNaN(resIdx) || resIdx < 0 || resIdx >= reservations.length) {
      throw new Error("Invalid selection");
    }

    const selected = reservations[resIdx];
    process.stderr.write(
      `\n${GREEN}Selected:${RESET} ${selected.guestName} (${selected.checkIn} → ${selected.checkOut})\n`
    );

    // 3. Fetch reservation detail to get room IDs
    process.stderr.write(`${DIM}Fetching room details...${RESET}\n`);
    const detail = await getReservationDetail(domain, propertyId, selected.id);

    if (detail.propertyId && String(detail.propertyId) !== String(propertyId)) {
      throw new Error(
        `Reservation ${selected.id} belongs to property ${detail.propertyId}, not ${propertyId} ` +
        `(multi-property organisation). Pick a reservation on the selected property.`
      );
    }

    let reservationRoomId;
    if (detail.rooms.length === 0) {
      throw new Error("This reservation has no rooms assigned. Pick a different one.");
    } else if (detail.rooms.length === 1) {
      reservationRoomId = detail.rooms[0].id;
      process.stderr.write(`${DIM}Room: ${detail.rooms[0].roomName || detail.rooms[0].id}${RESET}\n`);
    } else {
      process.stderr.write(`\n${BOLD}Select a room${RESET}\n\n`);
      for (let i = 0; i < detail.rooms.length; i++) {
        const rm = detail.rooms[i];
        process.stderr.write(
          `  ${CYAN}${i + 1})${RESET} ${rm.roomName || rm.id} ${DIM}${rm.roomType}${RESET}\n`
        );
      }
      process.stderr.write("\n");
      const rmAnswer = await prompt(rl, `  Select [1-${detail.rooms.length}]: `);
      const rmIdx = parseInt(rmAnswer, 10) - 1;
      if (isNaN(rmIdx) || rmIdx < 0 || rmIdx >= detail.rooms.length) {
        throw new Error("Invalid room selection");
      }
      reservationRoomId = detail.rooms[rmIdx].id;
    }

    // 4. Amount
    const defaultAmount = selected.balance > 0 ? selected.balance : "";
    const amountPrompt = defaultAmount
      ? `  Amount${DIM} [${defaultAmount}]${RESET}: `
      : "  Amount: ";
    const amountAnswer = await prompt(rl, amountPrompt);
    const amount = parseFloat(amountAnswer || defaultAmount);
    if (isNaN(amount) || amount <= 0) {
      throw new Error("Invalid amount");
    }

    // 5. Email
    const defaultEmail = detail.guestEmail || randomGuestName().email;
    const emailAnswer = await prompt(rl, `  Email${DIM} [${defaultEmail}]${RESET}: `);
    const email = emailAnswer.trim() || defaultEmail;

    // 6. Confirm
    process.stderr.write(`\n${BOLD}Summary${RESET}\n`);
    process.stderr.write(`  Property:    ${property.name} (${propertyId})\n`);
    process.stderr.write(`  Reservation: ${selected.guestName} (room ${reservationRoomId})\n`);
    process.stderr.write(`  Amount:      ${amount}\n`);
    process.stderr.write(`  Email:       ${email}\n`);
    process.stderr.write(`  Expires:     ${args["expires-after"]} days\n`);
    if (args["auth-payment"]) process.stderr.write(`  Mode:        Auth (hold)\n`);
    process.stderr.write("\n");

    const confirm = await prompt(rl, `  ${BOLD}Create this Pay By Link?${RESET} ${DIM}[Y/n]${RESET} `);
    if (confirm && !confirm.match(/^[Yy]/)) {
      process.stderr.write("\nCancelled.\n");
      process.exit(0);
    }

    rl.close();

    // 7. Create
    await ensureGatewayReady(domain, propertyId);
    process.stderr.write(`\n${DIM}Sending request via Chrome...${RESET}\n`);
    const result = await createPBL({
      domain,
      propertyId,
      reservationRoomId,
      amount,
      email,
      expiresAfter: parseInt(args["expires-after"], 10),
      description: args.description,
      authPayment: args["auth-payment"],
      smartPolicy: args["smart-policy"],
      folioId: args["folio-id"],
      inventoryType: args["inventory-type"],
    });

    displayResult(result, { interactive: true, region: property.region });
  } catch (e) {
    rl.close();
    throw e;
  }
}

// ---------------------------------------------------------------------------
// CLI mode
// ---------------------------------------------------------------------------

async function cli() {
  const propertyId = args["property-id"];
  const reservationRoomId = args["reservation-room-id"];
  const amount = parseFloat(args.amount);
  const email = args.email;

  if (!propertyId || !reservationRoomId || isNaN(amount) || !email) {
    process.stderr.write(`${RED}Missing required arguments.${RESET} Use --help for usage.\n`);
    process.exit(1);
  }

  let domain = args.domain;
  let region = "";
  const properties = loadProperties();
  const match = properties.find((p) => p.propertyId === propertyId);
  if (!domain) {
    domain = match ? match.domain : "hotels.cloudbeds-stage.com";
  }
  if (match) region = match.region;

  await ensureGatewayReady(domain, propertyId);
  process.stderr.write(`${DIM}Sending request via Chrome...${RESET}\n`);

  const result = await createPBL({
    domain,
    propertyId,
    reservationRoomId,
    amount,
    email,
    expiresAfter: parseInt(args["expires-after"], 10),
    description: args.description,
    authPayment: args["auth-payment"],
    smartPolicy: args["smart-policy"],
    folioId: args["folio-id"],
    inventoryType: args["inventory-type"],
  });

  displayResult(result, { region });
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

const hasRequiredArgs = args["property-id"] && args["reservation-room-id"] && args.amount && args.email;
const isInteractive = process.stdin.isTTY && !hasRequiredArgs;

try {
  if (isInteractive) {
    await wizard();
  } else if (hasRequiredArgs) {
    await cli();
  } else {
    process.stderr.write(`${RED}Missing required arguments and not running interactively.${RESET}\n`);
    process.stderr.write(`Use --help for usage, or run in a terminal for wizard mode.\n`);
    process.exit(1);
  }
} catch (e) {
  process.stderr.write(`\n${RED}Error:${RESET} ${e.message}\n`);
  process.exit(1);
}
