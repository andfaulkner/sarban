#!/usr/bin/env node
/**
 * Start the booking engine dev server (react-app-rewired start).
 *
 * Checks if localhost:3000 is already responding before spawning.
 * The spawned server outlives this script (detached + unref).
 *
 * Usage:
 *   node scripts/testing/actions/be/start-dev-server.js
 *   node scripts/testing/actions/be/start-dev-server.js --port 3001 --timeout-ms 90000
 *
 * JSON output (stdout):
 *   { status: "running"|"error"|"timeout", port, pid? }
 */

import { parseArgs } from "node:util";
import { fileURLToPath } from "node:url";
import { dirname, join, resolve } from "node:path";
import { existsSync } from "node:fs";
import { spawn } from "node:child_process";
import { get } from "node:http";

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

const { values: args } = parseArgs({
  options: {
    "repo-dir": { type: "string" },
    port: { type: "string", default: "3000" },
    "timeout-ms": { type: "string", default: "60000" },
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

export async function startDevServer(opts = {}) {
  const port = parseInt(opts.port || args.port, 10);
  const timeoutMs = parseInt(opts.timeoutMs || args["timeout-ms"], 10);

  const repoDir = opts.repoDir || args["repo-dir"] ||
    resolve(__dirname, "..", "..", "..", "..", "repos", "bookingengine-front");

  if (!existsSync(repoDir)) {
    return { status: "error", port, error: `bookingengine-front not found at: ${repoDir}` };
  }

  const already = await checkPort(port);
  if (already.responding) {
    return { status: "running", port, alreadyRunning: true };
  }

  const child = spawn("npm", ["start"], {
    cwd: repoDir,
    detached: true,
    stdio: "ignore",
    env: { ...process.env, PORT: String(port), BROWSER: "none" },
  });
  child.unref();

  const pid = child.pid;
  const deadline = Date.now() + timeoutMs;
  const interval = 2000;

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
  process.argv[1].endsWith("/start-dev-server.js")
);

if (isDirectRun) {
  startDevServer().then((result) => {
    output(result);
    if (result.status !== "running") process.exit(1);
  }).catch((e) => {
    output({ status: "error", error: e.message });
    process.exit(1);
  });
}
