#!/usr/bin/env node
/**
 * Create a reservation on a Cloudbeds staging property.
 *
 * CLI mode:
 *   node scripts/create-reservation.js \
 *     --property-id 177070 --room-type-id 198938 \
 *     --checkin 2026-05-10 --checkout 2026-05-12
 *
 * Wizard mode (no required args):
 *   node scripts/create-reservation.js
 *
 * Executes API calls through your authenticated Chrome browser session.
 * macOS: Enable Chrome > View > Developer > Allow JavaScript from Apple Events
 * Linux: Start Chrome with --remote-debugging-port=9222
 */

import { parseArgs } from "node:util";
import { createInterface } from "node:readline";
import { fetchJson } from "./shared/chrome-api.js";
import { loadProperties, selectProperty, randomGuestName } from "./shared/property-selector.js";
import { createReservation } from "./shared/reservation-api.js";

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
    "room-type-id": { type: "string" },
    checkin: { type: "string" },
    checkout: { type: "string" },
    "guest-first": { type: "string" },
    "guest-last": { type: "string" },
    "guest-email": { type: "string" },
    domain: { type: "string", default: "" },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.help) {
  process.stderr.write(`
${BOLD}create-reservation${RESET} — Create a reservation on a staging property

${BOLD}Usage:${RESET}
  node scripts/create-reservation.js [options]
  ./cb create-reservation [options]

  With no required options, enters interactive wizard mode.

${BOLD}Required (CLI mode):${RESET}
  --property-id ID        Property ID
  --room-type-id ID       Room type ID
  --checkin YYYY-MM-DD    Check-in date
  --checkout YYYY-MM-DD   Check-out date

${BOLD}Optional:${RESET}
  --guest-first NAME      Guest first name (default: random)
  --guest-last NAME       Guest last name (default: random)
  --guest-email EMAIL     Guest email (default: generated)
  --domain DOMAIN         Override base domain

${BOLD}Examples:${RESET}
  ./cb create-reservation --property-id 177070 --room-type-id 198938 \\
    --checkin 2026-05-10 --checkout 2026-05-12

  ./cb create-reservation  ${DIM}# wizard mode${RESET}
`);
  process.exit(0);
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function promptLine(rl, question) {
  return new Promise((resolve) => rl.question(question, resolve));
}

function todayPlus(days) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

// ---------------------------------------------------------------------------
// Fetch room types from property
// ---------------------------------------------------------------------------

async function getRoomTypes(domain, propertyId) {
  const data = await fetchJson(domain, "/connect/room_types/get_room_types", {
    property_id: propertyId,
  });

  if (!data.success) {
    throw new Error(`get_room_types failed: ${JSON.stringify(data)}`);
  }

  return (data.data || []).map((rt) => ({
    id: rt.roomTypeID || rt.room_type_id || rt.id,
    name: rt.roomTypeName || rt.room_type_name || rt.name || "Unknown",
    maxGuests: rt.maxGuests || rt.max_guests || "",
  }));
}

// ---------------------------------------------------------------------------
// Wizard mode
// ---------------------------------------------------------------------------

async function wizard() {
  const rl = createInterface({ input: process.stdin, output: process.stderr });

  try {
    process.stderr.write(`\n${BOLD}Create a Reservation${RESET} ${DIM}(wizard mode)${RESET}\n`);

    // 1. Select property
    const properties = loadProperties();
    const property = await selectProperty(properties, { rl });
    const domain = args.domain || property.domain;
    const propertyId = property.propertyId;

    // 2. Select room type
    process.stderr.write(`\n${DIM}Fetching room types...${RESET}\n`);
    const roomTypes = await getRoomTypes(domain, propertyId);

    if (roomTypes.length === 0) {
      throw new Error("No room types found for this property.");
    }

    process.stderr.write(`\n${BOLD}Select a room type${RESET}\n\n`);
    for (let i = 0; i < roomTypes.length; i++) {
      const rt = roomTypes[i];
      const num = String(i + 1).padStart(2);
      const maxG = rt.maxGuests ? `${DIM}(max ${rt.maxGuests} guests)${RESET}` : "";
      process.stderr.write(`  ${CYAN}${num})${RESET} ${rt.name} ${maxG}\n`);
    }
    process.stderr.write("\n");

    const rtAnswer = await promptLine(rl, `  Select [1-${roomTypes.length}]: `);
    const rtIdx = parseInt(rtAnswer, 10) - 1;
    if (isNaN(rtIdx) || rtIdx < 0 || rtIdx >= roomTypes.length) {
      throw new Error("Invalid room type selection");
    }
    const roomType = roomTypes[rtIdx];
    process.stderr.write(`${GREEN}Selected:${RESET} ${roomType.name}\n`);

    // 3. Dates
    const defaultCheckin = todayPlus(7);
    const defaultCheckout = todayPlus(9);

    const checkinAnswer = await promptLine(rl, `  Check-in ${DIM}[${defaultCheckin}]${RESET}: `);
    const checkin = checkinAnswer.trim() || defaultCheckin;

    const checkoutAnswer = await promptLine(rl, `  Check-out ${DIM}[${defaultCheckout}]${RESET}: `);
    const checkout = checkoutAnswer.trim() || defaultCheckout;

    // 4. Guest info
    const guest = randomGuestName();
    const firstAnswer = await promptLine(rl, `  Guest first name ${DIM}[${guest.first}]${RESET}: `);
    const firstName = firstAnswer.trim() || guest.first;

    const lastAnswer = await promptLine(rl, `  Guest last name ${DIM}[${guest.last}]${RESET}: `);
    const lastName = lastAnswer.trim() || guest.last;

    const emailAnswer = await promptLine(rl, `  Guest email ${DIM}[${guest.email}]${RESET}: `);
    const email = emailAnswer.trim() || guest.email;

    // 5. Confirm
    process.stderr.write(`\n${BOLD}Summary${RESET}\n`);
    process.stderr.write(`  Property:   ${property.name} (${propertyId})\n`);
    process.stderr.write(`  Room type:  ${roomType.name} (${roomType.id})\n`);
    process.stderr.write(`  Dates:      ${checkin} → ${checkout}\n`);
    process.stderr.write(`  Guest:      ${firstName} ${lastName} <${email}>\n`);
    process.stderr.write("\n");

    const confirm = await promptLine(rl, `  ${BOLD}Create this reservation?${RESET} ${DIM}[Y/n]${RESET} `);
    if (confirm && !confirm.match(/^[Yy]/)) {
      process.stderr.write("\nCancelled.\n");
      process.exit(0);
    }

    rl.close();

    // 6. Create
    process.stderr.write(`\n${DIM}Sending request via Chrome...${RESET}\n`);
    const result = await createReservation(domain, {
      propertyId,
      roomTypeId: roomType.id,
      checkIn: checkin,
      checkOut: checkout,
      firstName,
      lastName,
      email,
    });

    process.stderr.write(`\n${GREEN}${BOLD}Reservation created!${RESET}\n\n`);
    process.stderr.write(`  ID: ${result.reservationID || result.id || JSON.stringify(result)}\n`);
    if (result.status) process.stderr.write(`  Status: ${result.status}\n`);
    process.stderr.write("\n");

    process.stdout.write(JSON.stringify(result, null, 2) + "\n");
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
  const roomTypeId = args["room-type-id"];
  const checkin = args.checkin;
  const checkout = args.checkout;

  if (!propertyId || !roomTypeId || !checkin || !checkout) {
    process.stderr.write(`${RED}Missing required arguments.${RESET} Use --help for usage.\n`);
    process.exit(1);
  }

  const guest = randomGuestName();
  const firstName = args["guest-first"] || guest.first;
  const lastName = args["guest-last"] || guest.last;
  const email = args["guest-email"] || guest.email;

  let domain = args.domain;
  if (!domain) {
    const properties = loadProperties();
    const match = properties.find((p) => p.propertyId === propertyId);
    domain = match ? match.domain : "hotels.cloudbeds-stage.com";
  }

  process.stderr.write(`${DIM}Sending request via Chrome...${RESET}\n`);

  const result = await createReservation(domain, {
    propertyId,
    roomTypeId,
    checkIn: checkin,
    checkOut: checkout,
    firstName,
    lastName,
    email,
  });

  process.stderr.write(`\n${GREEN}${BOLD}Reservation created!${RESET}\n\n`);
  process.stderr.write(`  ID: ${result.reservationID || result.id || JSON.stringify(result)}\n`);
  if (result.status) process.stderr.write(`  Status: ${result.status}\n`);
  process.stderr.write("\n");

  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------

const hasRequiredArgs = args["property-id"] && args["room-type-id"] && args.checkin && args.checkout;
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
