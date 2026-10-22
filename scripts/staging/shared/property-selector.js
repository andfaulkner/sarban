/**
 * Interactive property selector — reads example-hotels.csv and lets the user
 * pick a staging property. Supports filtering (e.g. PBL-only).
 */

import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { PAYMENT_OPTIONS } from "./pbl-quick.js";

const __dirname = dirname(fileURLToPath(import.meta.url));
const WORKSPACE = join(__dirname, "..", "..", "..");
const HOTELS_CSV = join(WORKSPACE, "tests", "mock-data", "example-hotels.csv");
const NAMES_FILE = join(WORKSPACE, "tests", "mock-data", "example-names.txt");

// Colors (only when TTY)
const isTTY = process.stderr.isTTY;
const BOLD = isTTY ? "\x1b[1m" : "";
const DIM = isTTY ? "\x1b[2m" : "";
const CYAN = isTTY ? "\x1b[36m" : "";
const GREEN = isTTY ? "\x1b[32m" : "";
const RESET = isTTY ? "\x1b[0m" : "";

/**
 * Parse the CSV and return properties.
 * @param {object} [opts]
 * @param {boolean} [opts.pblOnly=false] - Only return properties with PBL=TRUE
 * @param {"stage"|"prod"} [opts.env="stage"] - Environment to filter by
 * @returns {Array<{name: string, env: string, region: string, mode: string, propertyId: string, url: string, gateway: string, country: string, pbl: boolean, domain: string, paymentOptions: Record<string, boolean>, optionCount: number}>}
 */
export function loadProperties(opts = {}) {
  const { pblOnly = false, env = "stage" } = opts;
  const envFilter = env.toLowerCase() === "prod" || env.toLowerCase() === "production" ? "Prod" : "Stage";
  const csv = readFileSync(HOTELS_CSV, "utf-8");
  const lines = csv.split("\n");
  const header = lines[0].split(",");

  const col = (name) => header.indexOf(name);
  const iName = col("Name");
  const iEnv = col("Env");
  const iRegion = col("Region");
  const iMode = col("Mode");
  const iPid = col("PropertyId");
  const iUrl = col("URL");
  const iGateway = col("Gateway");
  const iCountry = col("Country");
  const iPbl = col("PBL");
  const iCashDrawer = col("Cash Drawer");
  const iArLedger = col("AR Ledger");
  const iWhistle = col("Whistle");
  const iHts = col("HTS");
  const iTerminal = col("Terminal");
  const optionCols = PAYMENT_OPTIONS.map((opt) => col(opt.column));

  const properties = [];

  for (let i = 1; i < lines.length; i++) {
    const fields = lines[i].split(",");
    if (fields[iEnv] !== envFilter) continue;
    const name = fields[iName] || "";
    if (!name || !fields[iUrl]) continue;
    if (name.includes("BROKEN") || name.includes("DO NOT TOUCH")) continue;

    const pbl = fields[iPbl] === "TRUE";
    if (pblOnly && !pbl) continue;

    const url = (fields[iUrl] || "").replace(/#.*$/, "");
    const domain = url.replace(/^https?:\/\//, "").replace(/\/.*$/, "");

    const paymentOptions = {};
    for (let j = 0; j < PAYMENT_OPTIONS.length; j++) {
      const idx = optionCols[j];
      paymentOptions[PAYMENT_OPTIONS[j].key] = idx >= 0 && fields[idx] === "TRUE";
    }
    const optionCount = Object.values(paymentOptions).filter(Boolean).length;

    properties.push({
      name: name.trim(),
      env: fields[iEnv],
      region: fields[iRegion],
      mode: fields[iMode],
      propertyId: fields[iPid],
      url,
      gateway: fields[iGateway],
      country: fields[iCountry],
      pbl,
      cashDrawer: iCashDrawer >= 0 && fields[iCashDrawer] === "TRUE",
      arLedger: iArLedger >= 0 && fields[iArLedger] === "TRUE",
      whistle: iWhistle >= 0 && fields[iWhistle] === "TRUE",
      hts: iHts >= 0 && fields[iHts] === "TRUE",
      terminal: iTerminal >= 0 && fields[iTerminal] === "TRUE",
      domain,
      paymentOptions,
      optionCount,
    });
  }

  // Deduplicate by propertyId (some entries are duplicated in the CSV)
  const seen = new Set();
  return properties.filter((p) => {
    if (seen.has(p.propertyId)) return false;
    seen.add(p.propertyId);
    return true;
  });
}

/**
 * Generate a random guest name from the names file.
 * @returns {{first: string, last: string, email: string}}
 */
export function randomGuestName() {
  const names = readFileSync(NAMES_FILE, "utf-8").trim().split("\n");
  const line = names[Math.floor(Math.random() * names.length)];
  const [first, last] = line.trim().split(/\s+/);
  const email = `${first}.${last}`.toLowerCase().replace(/'/g, "") + "@test-cloudbeds.com";
  return { first, last, email };
}

function prompt(rl, question) {
  return new Promise((resolve) => rl.question(question, resolve));
}

/**
 * Interactive property selector — shows a numbered list and lets the user pick.
 * @param {Array} properties - From loadProperties()
 * @param {object} [opts]
 * @param {import("node:readline").Interface} [opts.rl] - Existing readline to reuse (avoids double echo)
 * @returns {Promise<object>} Selected property
 */
export async function selectProperty(properties, opts = {}) {
  if (properties.length === 0) {
    throw new Error("No properties available");
  }

  const ownsRl = !opts.rl;
  const rl = opts.rl || createInterface({ input: process.stdin, output: process.stderr });

  try {
    process.stderr.write(`\n${BOLD}Select a property${RESET} (${properties.length} available)\n\n`);

    const pidWidth = Math.max(...properties.map((p) => String(p.propertyId || "").length));

    for (let i = 0; i < properties.length; i++) {
      const p = properties[i];
      const num = String(i + 1).padStart(2);
      const name = p.name.padEnd(45);
      const pid = String(p.propertyId || "").padEnd(pidWidth);
      process.stderr.write(
        `  ${CYAN}${num})${RESET} ${name} ${DIM}${pid} ${p.region.padEnd(5)} ${p.gateway.padEnd(25)} ${p.country}${RESET}\n`
      );
    }

    process.stderr.write("\n");
    const answer = await prompt(rl, `  Select [1-${properties.length}] or search: `);

    const num = parseInt(answer, 10);
    if (!isNaN(num) && num >= 1 && num <= properties.length) {
      const selected = properties[num - 1];
      process.stderr.write(
        `\n${GREEN}Selected:${RESET} ${selected.name} (${selected.gateway}, ${selected.country})\n\n`
      );
      return selected;
    }

    // Treat as search
    const query = answer.toLowerCase();
    const filtered = properties.filter((p) =>
      `${p.name} ${p.gateway} ${p.country} ${p.propertyId}`.toLowerCase().includes(query)
    );
    if (filtered.length === 0) {
      throw new Error(`No properties match "${answer}"`);
    }
    if (filtered.length === 1) {
      process.stderr.write(
        `\n${GREEN}Auto-selected:${RESET} ${filtered[0].name}\n\n`
      );
      return filtered[0];
    }
    return selectProperty(filtered, { rl });
  } finally {
    if (ownsRl) rl.close();
  }
}
