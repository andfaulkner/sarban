#!/usr/bin/env node
/**
 * Start the PBL local dev server via ./psw start in payment-sdk-workspaces.
 *
 * Checks if localhost:3000 is already responding before spawning.
 * The spawned server outlives this script (detached + unref).
 *
 * Usage:
 *   node scripts/testing/actions/pbl/start-local-pbl.js
 *   node scripts/testing/actions/pbl/start-local-pbl.js --port 3001 --timeout-ms 120000
 *
 * JSON output (stdout):
 *   { status: "running"|"error"|"timeout", port, pid? }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { existsSync } from "node:fs";
import { spawn } from "node:child_process";
import { get } from "node:http";

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

const { values: args } = parseArgs({
  options: {
    "repo-dir": { type: "string" },
    port: { type: "string", default: "3000" },
    "timeout-ms": { type: "string", default: "120000" },
  },
  strict: false,
});

function output(result) {
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

function checkPort(port) {
  return new Promise((resolve) => {
    const req = get(`http://localhost:${port}/`, { timeout: 3000 }, (res) => {
      resolve({ responding: true, statusCode: res.statusCode });
    });
    req.on("error", () => resolve({ responding: false }));
    req.on("timeout", () => { req.destroy(); resolve({ responding: false }); });
  });
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

export async function startLocalPbl(opts = {}) {
  const port = parseInt(opts.port || args.port, 10);
  const timeoutMs = parseInt(opts.timeoutMs || args["timeout-ms"], 10);

  const repoDir = opts.repoDir || args["repo-dir"] ||
    resolve(__dirname, "..", "..", "..", "..", "repos", "payment-sdk-workspaces");

  if (!existsSync(repoDir)) {
    return { status: "error", port, error: `payment-sdk-workspaces not found at: ${repoDir}` };
  }

  const pswPath = resolve(repoDir, "psw");
  if (!existsSync(pswPath)) {
    return { status: "error", port, error: `psw script not found at: ${pswPath}` };
  }

  const already = await checkPort(port);
  if (already.responding) {
    return { status: "running", port, alreadyRunning: true };
  }

  const child = spawn("./psw", ["start"], {
    cwd: repoDir,
    detached: true,
    stdio: "ignore",
  });
  child.unref();

  const pid = child.pid;
  const deadline = Date.now() + timeoutMs;
  const interval = 3000;

  while (Date.now() < deadline) {
    await sleep(interval);
    const check = await checkPort(port);
    if (check.responding) {
      return { status: "running", port, pid };
    }
  }

  return { status: "timeout", port, pid };
}

const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/start-local-pbl.js")
);

if (isDirectRun) {
  startLocalPbl().then((result) => {
    output(result);
    if (result.status !== "running") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
