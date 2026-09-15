#!/usr/bin/env node
// Smoke test for the graft MCP server: reads .mcp.json's own "graft" entry and
// spawns EXACTLY what it says (command, args, env — with ${VAR} references in
// the env values expanded from process.env, the way Claude Code expands them),
// rather than hard-coding the invocation. That way this script actually proves
// the config Claude Code will run, not a hand-typed approximation of it — see
// Step 14 of docs/investigations/graft-workspace-integration-plan-2026-09-10.md.
//
// Speaks JSON-RPC over stdio, times two back-to-back graft_find_code calls (the
// first parses wiring.json cold; the second should answer from the MCP
// process's in-memory cache — see dist/mcp/tools.js).
//
// Usage: node scripts/graft/mcp-smoke.mjs
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const WORKSPACE = join(SCRIPT_DIR, '..', '..');
const MCP_CONFIG_PATH = join(WORKSPACE, '.mcp.json');

const QUESTION = 'payment authorization drawer';

/** Expands `${VAR}` references in `value` from `process.env`, leaving an unset var's
 * reference untouched (matching the shell-style "no such var" fallback behavior). */
function expandEnvRefs(value) {
  return value.replace(/\$\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (m, name) => process.env[name] ?? m);
}

/** Reads .mcp.json and returns the graft server's {command, args, env} with every
 * `${VAR}` in an env value expanded from process.env. */
function loadGraftServerConfig() {
  const config = JSON.parse(readFileSync(MCP_CONFIG_PATH, 'utf8'));
  const server = config?.mcpServers?.graft;
  if (!server) throw new Error(`.mcp.json has no "graft" entry under mcpServers (${MCP_CONFIG_PATH})`);

  const args = (server.args ?? []).map((a) => expandEnvRefs(String(a)));
  const env = {};
  for (const [key, value] of Object.entries(server.env ?? {})) {
    env[key] = expandEnvRefs(String(value));
  }
  return { command: server.command, args, env };
}

function rpc(id, method, params) {
  return { jsonrpc: '2.0', id, method, ...(params !== undefined ? { params } : {}) };
}

async function main() {
  const { command, args, env } = loadGraftServerConfig();
  console.log(`spawning: ${command} ${args.join(' ')}`);
  console.log(`env: ${JSON.stringify(env)}`);

  const child = spawn(command, args, {
    cwd: WORKSPACE,
    env: { ...process.env, ...env },
    stdio: ['pipe', 'pipe', 'inherit'],
  });

  const rl = createInterface({ input: child.stdout });
  const pending = new Map();
  rl.on('line', (line) => {
    let msg;
    try { msg = JSON.parse(line); } catch { return; }
    if (msg.id !== undefined && pending.has(msg.id)) {
      pending.get(msg.id)(msg);
      pending.delete(msg.id);
    }
  });

  function send(msg) {
    child.stdin.write(`${JSON.stringify(msg)}\n`);
  }

  function call(id, method, params) {
    return new Promise((resolve) => {
      pending.set(id, resolve);
      send(rpc(id, method, params));
    });
  }

  await call(1, 'initialize', {
    protocolVersion: '2024-11-05',
    capabilities: {},
    clientInfo: { name: 'graft-mcp-smoke', version: '0.0.0' },
  });
  send({ jsonrpc: '2.0', method: 'notifications/initialized' });

  const params = { name: 'graft_find_code', arguments: { query: QUESTION } };

  const t1 = process.hrtime.bigint();
  await call(2, 'tools/call', params);
  const t2 = process.hrtime.bigint();
  const second = await call(3, 'tools/call', params);
  const t3 = process.hrtime.bigint();

  const firstMs = Number(t2 - t1) / 1e6;
  const secondMs = Number(t3 - t2) / 1e6;

  console.log(`first call:  ${firstMs.toFixed(1)}ms`);
  console.log(`second call: ${secondMs.toFixed(1)}ms`);

  const text = second?.result?.content?.[0]?.text ?? JSON.stringify(second?.result ?? second);
  console.log('--- second call result (first 300 chars) ---');
  console.log(String(text).slice(0, 300));

  child.stdin.end();
  child.kill();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
