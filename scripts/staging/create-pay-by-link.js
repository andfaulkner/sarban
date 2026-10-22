#!/usr/bin/env node
/**
 * Create a Pay By Link on a Cloudbeds staging property.
 *
 * CLI mode:
 *   node scripts/create-pay-by-link.js \
 *     --property-id 177070 --reservation-room-id 39191110 \
 *     --amount 5 --email guest@test.com
 *
 * Quick mode (no prompts, picks everything automatically):
 *   node scripts/create-pay-by-link.js --quick
 *   node scripts/create-pay-by-link.js --quick --prod
 *   node scripts/create-pay-by-link.js --options paypal,wallets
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
import { fetchJson, getChromeTabUrls, openChromeTab } from "./shared/chrome-api.js";
import { loadProperties, selectProperty, randomGuestName } from "./shared/property-selector.js";
import { getReservations, getReservationDetail, createReservation, getRoomTypes } from "./shared/reservation-api.js";
import { checkPblGateway } from "./shared/gateway-check.js";
import { PAYMENT_OPTIONS, parsePaymentOptions, rankQuickCandidates, planOptionCover } from "./shared/pbl-quick.js";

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
    quick: { type: "boolean", default: false },
    env: { type: "string", default: "stage" },
    prod: { type: "boolean", default: false },
    options: { type: "string", default: "" },
    "one-per-option": { type: "boolean", default: false },
    "dry-run": { type: "boolean", default: false },
    json: { type: "boolean", default: false },
    open: { type: "boolean", default: false },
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

${BOLD}Quick mode (no prompts — picks property, reservation, amount, email):${RESET}
  --quick                        Create a PBL on the best-fit PBL property automatically
  --env stage|prod                Catalog/environment to use (default: stage)
  --prod                          Shortcut for --env prod
  --options a,b,c                 Cover these payment options (implies --quick)
  --options all                   Cover every payment option
  --one-per-option                With --options: one PBL per option, not a minimal cover
  --dry-run                       Resolve everything but don't create the PBL(s)
  --json                          Print JSON instead of bare URL(s)
  --open                          Open the created PBL URL(s) in Chrome

${BOLD}Payment option keys:${RESET}
  ${PAYMENT_OPTIONS.map((o) => o.key).join(", ")}, all

${BOLD}Examples:${RESET}
  ./cb create-pbl --property-id 177070 --reservation-room-id 39191110 \\
    --amount 50 --email guest@example.com

  ./cb create-pbl --property-id 177070 --reservation-room-id 39191110 \\
    --amount 200 --email guest@example.com --auth-payment --expires-after 10

  ./cb create-pbl --quick                        ${DIM}# quick create on stage${RESET}
  ./cb create-pbl --quick --prod --json          ${DIM}# quick create on prod, JSON output${RESET}
  ./cb create-pbl --options paypal,wallets       ${DIM}# cover two options on stage${RESET}
  ./cb create-pbl --options all --one-per-option ${DIM}# one PBL per option${RESET}

  ./cb create-pbl  ${DIM}# wizard mode${RESET}
`);
  process.exit(0);
}

const quickEnv = (args.prod ? "prod" : args.env || "stage").toLowerCase();
if (quickEnv !== "stage" && quickEnv !== "prod") {
  process.stderr.write(`${RED}Invalid --env "${args.env}". Use "stage" or "prod".${RESET}\n`);
  process.exit(1);
}
const quickMode = args.quick || Boolean(args.options);

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function prompt(rl, question) {
  return new Promise((resolve) => rl.question(question, resolve));
}

function todayPlus(days) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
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

/**
 * Builds the `payment` JSON payload sent to `/connect/PayByLink/create`.
 */
function buildPblPayload({ reservationRoomId, amount, email, expiresAfter, description, authPayment, smartPolicy, inventoryType }) {
  return {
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
  };
}

/**
 * Builds the url-encoded form fields for `/connect/PayByLink/create`,
 * including the JSON-stringified `payment` and `inventory_object` fields.
 */
function buildPblFields(params) {
  const { propertyId, reservationRoomId, inventoryType, folioId } = params;
  const payment = buildPblPayload(params);
  const inventoryObject = { type: inventoryType || "reservation_room", id: String(reservationRoomId) };

  const fields = {
    property_id: String(propertyId),
    payment: JSON.stringify(payment),
    inventory_object: JSON.stringify(inventoryObject),
  };
  if (folioId && folioId !== "0") fields.folio_id = String(folioId);
  return fields;
}

async function createPBL(params) {
  const fields = buildPblFields(params);
  return fetchJson(params.domain, "/connect/PayByLink/create", fields);
}

function buildLocalhostUrl(pblUrl) {
  const hashIdx = pblUrl.indexOf("#/payment/");
  if (hashIdx === -1) return null;
  return `https://localhost:3000/${pblUrl.slice(hashIdx)}`;
}

/**
 * Validates the `/connect/PayByLink/create` response and prints the human
 * summary to stderr. Exits the process on failure.
 *
 * @returns {{d: object, localhostUrl: string|null}} The response's `data`
 *   object and the derived localhost URL (null when not a payment link URL).
 */
function validateAndSummarize(data, region = "") {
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

  return { d, localhostUrl };
}

function displayResult(data, { interactive = false, region = "" } = {}) {
  const { d, localhostUrl } = validateAndSummarize(data, region);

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

function openUrlInChrome(url) {
  try {
    execSync(`open -a "Google Chrome" ${JSON.stringify(url)}`, { stdio: "ignore", timeout: 5000 });
  } catch {
    execSync(`xdg-open ${JSON.stringify(url)}`, { stdio: "ignore", timeout: 5000 });
  }
}

function printQuickResult(data, { json = false, open = false } = {}) {
  const { d } = validateAndSummarize(data);
  if (open) openUrlInChrome(d.url);
  if (json) {
    process.stdout.write(JSON.stringify(d, null, 2) + "\n");
  } else {
    process.stdout.write(d.url + "\n");
  }
}

function printOptionsResult(results, { json = false, open = false } = {}) {
  if (open) {
    for (const r of results) openUrlInChrome(r.url);
  }
  if (json) {
    process.stdout.write(JSON.stringify(results, null, 2) + "\n");
  } else {
    for (const r of results) {
      process.stdout.write(`${r.options.join(",")}\t${r.url}\n`);
    }
  }
}

function printDryRunPayload(entries) {
  const payloads = entries.map(({ options, params }) => ({
    options,
    propertyId: params.propertyId,
    domain: params.domain,
    fields: {
      property_id: String(params.propertyId),
      payment: buildPblPayload(params),
      inventory_object: { type: params.inventoryType || "reservation_room", id: String(params.reservationRoomId) },
    },
  }));
  process.stdout.write(JSON.stringify(entries.length === 1 ? payloads[0] : payloads, null, 2) + "\n");
  process.stderr.write(`${DIM}Dry run — no request sent.${RESET}\n`);
}

// ---------------------------------------------------------------------------
// Quick mode
// ---------------------------------------------------------------------------

/**
 * Checks PBL-ranked candidates in order and returns the first one whose
 * gateway isn't confirmed un-ready, giving up after 5 checks.
 *
 * @throws {Error} When none of the first 5 candidates are usable.
 */
async function findReadyProperty(candidates) {
  const maxChecks = Math.min(candidates.length, 5);
  for (let i = 0; i < maxChecks; i++) {
    const property = candidates[i];
    const { ready, summary } = await checkPblGateway(property.domain, property.propertyId);
    const label = ready === false ? "not ready" : ready === true ? "ready" : "unknown";
    process.stderr.write(`${DIM}Checking ${property.name} (${property.propertyId}): ${label} (${summary})${RESET}\n`);
    if (ready !== false) return property;
  }
  throw new Error(`No ready PBL property found after checking ${maxChecks} candidates.`);
}

/**
 * Makes sure a Chrome tab is open on the property's domain, opening one and
 * waiting up to 20s if needed. Never throws — `fetchJson` handles a missing
 * tab itself (interactive re-auth prompt, or a clear error non-interactively).
 */
async function ensureChromeTabOpen(property) {
  if (getChromeTabUrls().some((u) => u.includes(property.domain))) return;
  process.stderr.write(`${DIM}Opening a tab on ${property.domain}...${RESET}\n`);
  openChromeTab(`${property.url}#/dashboard`);
  if (process.platform !== "darwin") return;
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline) {
    if (getChromeTabUrls().some((u) => u.includes(property.domain))) return;
    await new Promise((r) => setTimeout(r, 2000));
  }
}

/**
 * Finds a usable reservation room for quick-create: checks up to 5 of the
 * property's existing reservations for one with a room on this property,
 * and creates a new reservation (tomorrow -> +2 nights) if none qualify.
 */
async function resolveQuickReservationRoomId(domain, propertyId) {
  const reservations = await getReservations(domain, propertyId, { pageSize: 20 });
  const maxChecks = Math.min(reservations.length, 5);
  for (let i = 0; i < maxChecks; i++) {
    const detail = await getReservationDetail(domain, propertyId, reservations[i].id);
    if (detail.propertyId && String(detail.propertyId) !== String(propertyId)) continue;
    if (detail.rooms.length > 0) return detail.rooms[0].id;
  }

  process.stderr.write(`${DIM}No usable reservation found — creating one...${RESET}\n`);
  const roomTypes = await getRoomTypes(domain, propertyId);
  if (roomTypes.length === 0) {
    throw new Error(`No room types found for property ${propertyId}.`);
  }
  const guest = randomGuestName();
  const created = await createReservation(domain, {
    propertyId,
    roomTypeId: roomTypes[0].id,
    checkIn: todayPlus(1),
    checkOut: todayPlus(3),
    firstName: guest.first,
    lastName: guest.last,
    email: guest.email,
  });
  const reservationId = created.reservationID || created.id;
  const detail = await getReservationDetail(domain, propertyId, reservationId);
  if (detail.rooms.length === 0) {
    throw new Error(`Newly created reservation ${reservationId} has no rooms.`);
  }
  return detail.rooms[0].id;
}

function quickPblParams(property, reservationRoomId) {
  return {
    domain: property.domain,
    propertyId: property.propertyId,
    reservationRoomId,
    amount: args.amount ? parseFloat(args.amount) : 10,
    email: args.email || randomGuestName().email,
    expiresAfter: parseInt(args["expires-after"], 10),
    description: args.description,
    authPayment: args["auth-payment"],
    smartPolicy: args["smart-policy"],
    folioId: args["folio-id"],
    inventoryType: args["inventory-type"],
  };
}

async function runQuick(env) {
  const candidates = rankQuickCandidates(loadProperties({ pblOnly: true, env }));
  if (candidates.length === 0) {
    throw new Error(`No PBL-enabled ${env} properties found in example-hotels.csv`);
  }

  const property = await findReadyProperty(candidates);
  process.stderr.write(`${GREEN}Using property:${RESET} ${property.name} (${property.propertyId}, ${property.domain})\n`);

  if (args["dry-run"]) {
    const params = quickPblParams(property, "(dry-run)");
    printDryRunPayload([{ options: [], params }]);
    return;
  }

  await ensureChromeTabOpen(property);
  const reservationRoomId = await resolveQuickReservationRoomId(property.domain, property.propertyId);
  const params = quickPblParams(property, reservationRoomId);

  const result = await createPBL(params);
  printQuickResult(result, { json: args.json, open: args.open });
}

async function runOptions(env, requestedOptions, onePerOption) {
  const properties = loadProperties({ pblOnly: true, env });
  const { plan, uncovered } = planOptionCover(properties, requestedOptions, { onePerOption });

  if (uncovered.length > 0) {
    process.stderr.write(`${RED}No catalog property offers: ${uncovered.join(", ")}${RESET}\n`);
  }

  if (plan.length === 0) {
    process.stderr.write(`${RED}No PBL could be created.${RESET}\n`);
    process.exit(2);
  }

  if (args["dry-run"]) {
    const dryRunEntries = [];
    for (const entry of plan) {
      const property = entry.property;
      if (!args["skip-gateway-check"]) {
        const { ready } = await checkPblGateway(property.domain, property.propertyId);
        if (ready === false) continue;
      }
      dryRunEntries.push({ options: entry.options, params: quickPblParams(property, "(dry-run)") });
    }
    if (dryRunEntries.length === 0) {
      process.stderr.write(`${RED}No PBL could be created (all properties failed gateway check).${RESET}\n`);
      process.exit(2);
    }
    printDryRunPayload(dryRunEntries);
    return;
  }

  const results = [];
  const failures = [];
  const gatewayFailedIds = new Set();
  const gatewayUncovered = [];

  async function processEntry(entry) {
    const property = entry.property;

    if (!args["skip-gateway-check"]) {
      const { ready, summary } = await checkPblGateway(property.domain, property.propertyId);
      if (ready === false) {
        process.stderr.write(`${RED}Skipping ${property.name} (${property.propertyId}): no processing-ready gateway (${summary})${RESET}\n`);
        gatewayFailedIds.add(property.propertyId);
        gatewayUncovered.push(...entry.options);
        return;
      }
    }

    process.stderr.write(`\n${GREEN}Using property:${RESET} ${property.name} (${property.propertyId}) for ${entry.options.join(", ")}\n`);

    await ensureChromeTabOpen(property);
    const reservationRoomId = await resolveQuickReservationRoomId(property.domain, property.propertyId);
    const params = quickPblParams(property, reservationRoomId);

    try {
      const result = await createPBL(params);
      if (!result.success) {
        throw new Error(result.statusMessage || "API returned success=false");
      }
      const d = result.data;
      process.stderr.write(`${GREEN}PBL created for ${entry.options.join(", ")}:${RESET} ${d.url}\n`);
      results.push({
        propertyId: property.propertyId,
        propertyName: property.name,
        env,
        domain: property.domain,
        options: entry.options,
        id: d.id,
        url: d.url,
      });
    } catch (err) {
      process.stderr.write(`${RED}Failed for ${property.name} (${property.propertyId}): ${err.message}${RESET}\n`);
      failures.push({ propertyName: property.name, options: entry.options, error: err.message });
    }
  }

  for (const entry of plan) {
    await processEntry(entry);
  }

  if (gatewayUncovered.length > 0) {
    const remaining = properties.filter((p) => !gatewayFailedIds.has(p.propertyId));
    const { plan: replan } = planOptionCover(remaining, gatewayUncovered, { onePerOption });
    for (const entry of replan) {
      await processEntry(entry);
    }
  }

  if (results.length === 0 && failures.length === 0) {
    process.stderr.write(`${RED}No PBL could be created (all properties failed gateway check).${RESET}\n`);
    process.exit(2);
  }

  if (results.length > 0) {
    printOptionsResult(results, { json: args.json, open: args.open });
  }

  if (failures.length > 0) {
    process.stderr.write(`\n${RED}${failures.length} PBL(s) failed:${RESET}\n`);
    for (const f of failures) {
      process.stderr.write(`  ${f.propertyName} (${f.options.join(", ")}): ${f.error}\n`);
    }
    process.exit(1);
  }
}

// ---------------------------------------------------------------------------
// Wizard mode
// ---------------------------------------------------------------------------

async function wizard() {
  const rl = createInterface({ input: process.stdin, output: process.stderr });

  try {
    process.stderr.write(`\n${BOLD}Create a Pay By Link${RESET} ${DIM}(wizard mode)${RESET}\n\n`);
    process.stderr.write(`  1) Full wizard (choose property, reservation, amount)\n`);
    process.stderr.write(`  2) Quick create on stage\n`);
    process.stderr.write(`  3) Quick create on prod\n`);
    process.stderr.write(`  4) Choose payment options to test\n\n`);
    const modeAnswer = (await prompt(rl, `  Select [1-4] ${DIM}[1]${RESET}: `)).trim();

    if (modeAnswer === "2") {
      rl.close();
      await runQuick("stage");
      return;
    }
    if (modeAnswer === "3") {
      rl.close();
      await runQuick("prod");
      return;
    }
    if (modeAnswer === "4") {
      const envAnswer = (await prompt(rl, `  Environment (stage/prod) ${DIM}[stage]${RESET}: `)).trim().toLowerCase();
      const env = envAnswer === "prod" ? "prod" : "stage";
      process.stderr.write(`\n  Payment options: ${PAYMENT_OPTIONS.map((o) => o.key).join(", ")}, all\n\n`);
      const optAnswer = await prompt(rl, `  Options to test (comma/space separated, or "all"): `);
      rl.close();
      const requested = parsePaymentOptions(optAnswer);
      await runOptions(env, requested, false);
      return;
    }

    // 1) Full wizard (default on blank/unrecognized answer)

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
  const properties = loadProperties({ env: quickEnv });
  const match = properties.find((p) => p.propertyId === propertyId);
  if (!domain) {
    domain = match ? match.domain : quickEnv === "prod" ? "hotels.cloudbeds.com" : "hotels.cloudbeds-stage.com";
  }
  if (match) region = match.region;

  await ensureGatewayReady(domain, propertyId);

  if (args["dry-run"]) {
    printDryRunPayload([{
      options: [],
      params: {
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
      },
    }]);
    return;
  }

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
const isInteractive = process.stdin.isTTY && !hasRequiredArgs && !quickMode;

if (args.amount !== undefined && isNaN(parseFloat(args.amount))) {
  process.stderr.write(`${RED}Invalid --amount: "${args.amount}" is not a number.${RESET}\n`);
  process.exit(1);
}

try {
  if (quickMode) {
    if (args.options) {
      const requested = parsePaymentOptions(args.options);
      await runOptions(quickEnv, requested, args["one-per-option"]);
    } else {
      await runQuick(quickEnv);
    }
  } else if (isInteractive) {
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
