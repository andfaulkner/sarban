#!/usr/bin/env node
/**
 * check-session.js — Non-interactive staging session preflight.
 *
 * Verifies that an authenticated Cloudbeds session exists in a Chrome tab on
 * the target domain by running a cheap authenticated API call through the
 * browser (via chrome-api.js). Designed for scripted preflight gates
 * (e.g. `claude-chain`), so it never prompts: run it with stdin redirected
 * from /dev/null to force fetchJson's non-interactive path.
 *
 * Usage:
 *   node check-session.js --property <id> [--domain hotels.cloudbeds-stage.com]
 *
 * The property ID may also come from CB_STAGING_PROPERTY_ID.
 *
 * Exit codes:
 *   0 — session valid (API returned an authenticated JSON response)
 *   2 — session expired (login required; login URL printed to stderr)
 *   3 — no Chrome tab open on the domain (open one and log in)
 *   4 — other failure (Chrome not running, unexpected API error, bad args)
 */

import { fetchJson } from "./shared/chrome-api.js";

function parseArgs(argv) {
  const args = { domain: "hotels.cloudbeds-stage.com", property: process.env.CB_STAGING_PROPERTY_ID || "" };
  for (let i = 2; i < argv.length; i++) {
    switch (argv[i]) {
      case "--domain":
        args.domain = argv[++i];
        break;
      case "--property":
        args.property = argv[++i];
        break;
      case "-h":
      case "--help":
        console.log("Usage: check-session.js --property <id> [--domain <domain>]");
        process.exit(0);
      default:
        console.error(`Unknown argument: ${argv[i]}`);
        process.exit(4);
    }
  }
  return args;
}

const { domain, property } = parseArgs(process.argv);

if (!property) {
  console.error("Error: property ID required (--property <id> or CB_STAGING_PROPERTY_ID)");
  process.exit(4);
}

const loginUrl = `https://${domain}/connect/${property}#/dashboard`;

try {
  // Any authenticated connect endpoint works as a probe; get_reservations with
  // a page size of 1 is cheap and returns { success: true } on a live session.
  const data = await fetchJson(domain, "/connect/reservations/get_reservations", {
    property_id: property,
    iDisplayLength: "1",
    iDisplayStart: "0",
  });
  if (data && data.success === false) {
    console.error(`Session check got an unauthenticated response: ${JSON.stringify(data).slice(0, 200)}`);
    console.error(`Log in at: ${loginUrl}`);
    process.exit(2);
  }
  console.log(`Session valid on ${domain} (property ${property})`);
  process.exit(0);
} catch (e) {
  const msg = e.message || String(e);
  if (/session expired|session still expired/i.test(msg)) {
    console.error(`Session expired on ${domain}. Log in at: ${loginUrl}`);
    process.exit(2);
  }
  if (/no tab found/i.test(msg)) {
    console.error(`No Chrome tab open on ${domain}. Open and log in: ${loginUrl}`);
    process.exit(3);
  }
  console.error(`Session check failed: ${msg}`);
  process.exit(4);
}
