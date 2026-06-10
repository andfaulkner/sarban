#!/usr/bin/env node
/**
 * Staging health check — quick pre-test verification that staging is reachable.
 *
 * Checks:
 *   - hotels.cloudbeds-stage.com (MFD)
 *   - signin.cloudbeds-stage.com (auth)
 *   - Booking engine (if --check-be)
 *   - localhost:3000 (if --check-local)
 *
 * Usage:
 *   node scripts/testing/staging-health.js
 *   node scripts/testing/staging-health.js --check-be --check-local
 *
 * JSON output (stdout):
 *   { healthy: boolean, checks: { name, url, status, ok, error?, elapsed }[] }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { get as httpGet } from "node:http";
import { get as httpsGet } from "node:https";

const { values: args } = parseArgs({
  options: {
    "check-be": { type: "boolean", default: false },
    "check-local": { type: "boolean", default: false },
    "timeout-ms": { type: "string", default: "10000" },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.help) {
  process.stderr.write(`
staging-health — Pre-test health check for staging environments

Usage:
  node scripts/testing/staging-health.js [options]

Options:
  --check-be       Also check booking engine staging
  --check-local    Also check localhost:3000 (PBL/BE local dev)
  --timeout-ms MS  HTTP timeout (default: 10000)
`);
  process.exit(0);
}

function httpCheck(url, timeoutMs) {
  return new Promise((resolve) => {
    const start = Date.now();
    const getter = url.startsWith("https") ? httpsGet : httpGet;
    const req = getter(url, { timeout: timeoutMs, rejectUnauthorized: false }, (res) => {
      res.resume();
      const status = res.statusCode;
      resolve({
        url,
        status,
        ok: status < 500,
        elapsed: Date.now() - start,
      });
    });
    req.on("error", (e) => {
      resolve({
        url,
        status: null,
        ok: false,
        error: e.code || e.message,
        elapsed: Date.now() - start,
      });
    });
    req.on("timeout", () => {
      req.destroy();
      resolve({
        url,
        status: null,
        ok: false,
        error: "TIMEOUT",
        elapsed: Date.now() - start,
      });
    });
  });
}

export async function checkStagingHealth(opts = {}) {
  const timeoutMs = parseInt(opts.timeoutMs || args["timeout-ms"], 10);
  const checkBe = opts.checkBe ?? args["check-be"];
  const checkLocal = opts.checkLocal ?? args["check-local"];

  const checks = [
    { name: "mfd-staging", url: "https://hotels.cloudbeds-stage.com" },
    { name: "auth-staging", url: "https://signin.cloudbeds-stage.com" },
  ];

  if (checkBe) {
    checks.push({ name: "booking-engine-staging", url: "https://booking.cloudbeds-stage.com" });
  }
  if (checkLocal) {
    checks.push({ name: "localhost-3000", url: "http://localhost:3000" });
  }

  const results = await Promise.all(
    checks.map(async (c) => {
      const result = await httpCheck(c.url, timeoutMs);
      return { name: c.name, ...result };
    })
  );

  const healthy = results.every((r) => r.ok);
  return { healthy, checks: results };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/staging-health.js")
);

if (isDirectRun) {
  const isTTY = process.stderr.isTTY;
  const BOLD = isTTY ? "\x1b[1m" : "";
  const GREEN = isTTY ? "\x1b[32m" : "";
  const RED = isTTY ? "\x1b[31m" : "";
  const DIM = isTTY ? "\x1b[2m" : "";
  const RESET = isTTY ? "\x1b[0m" : "";

  process.stderr.write(`${BOLD}Staging Health Check${RESET}\n\n`);

  checkStagingHealth().then((result) => {
    for (const c of result.checks) {
      const color = c.ok ? GREEN : RED;
      const statusText = c.status ? `${c.status}` : c.error || "unknown";
      process.stderr.write(`  ${color}${c.ok ? "OK" : "FAIL"}${RESET}  ${c.name} ${DIM}(${statusText}, ${c.elapsed}ms)${RESET}\n`);
    }
    process.stderr.write(`\n  ${result.healthy ? GREEN : RED}${result.healthy ? "All checks passed" : "Some checks failed"}${RESET}\n`);
    process.stdout.write(JSON.stringify(result, null, 2) + "\n");
    if (!result.healthy) process.exit(1);
  }).catch((e) => {
    process.stderr.write(`${RED}Error:${RESET} ${e.message}\n`);
    process.exit(1);
  });
}
