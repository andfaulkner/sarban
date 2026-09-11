#!/usr/bin/env node
// Smoke test for the graft MCP server: spawns `npx graft mcp` with
// GRAFT_NO_REFRESH=1 (matching .mcp.json), speaks JSON-RPC over stdio, and
// times graft_find_code calls back to back. The first call parses
// wiring.json cold. A repeat of the same, unscoped question still re-ranks
// across the whole graph (parsing is cached, ranking isn't), so it also runs
// a `--in`-scoped repeat, which is the shape most real queries take once the
// repo is known — see .claude/rules/graft-first.md.
//
// Usage: node scripts/graft/mcp-smoke.mjs
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';

const QUESTION = 'payment authorization drawer';
const SCOPE = 'repos/mfd-payments';

function rpc(id, method, params) {
  return { jsonrpc: '2.0', id, method, ...(params !== undefined ? { params } : {}) };
}

async function main() {
  const child = spawn('npx', ['graft', 'mcp'], {
    cwd: process.cwd(),
    env: { ...process.env, GRAFT_NO_REFRESH: '1' },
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

  const unscopedParams = { name: 'graft_find_code', arguments: { query: QUESTION } };
  const scopedParams = { name: 'graft_find_code', arguments: { query: QUESTION, in: SCOPE } };

  const t1 = process.hrtime.bigint();
  await call(2, 'tools/call', unscopedParams);
  const t2 = process.hrtime.bigint();
  await call(3, 'tools/call', unscopedParams);
  const t3 = process.hrtime.bigint();
  await call(4, 'tools/call', scopedParams);
  const t4 = process.hrtime.bigint();
  const scopedSecond = await call(5, 'tools/call', scopedParams);
  const t5 = process.hrtime.bigint();

  const firstMs = Number(t2 - t1) / 1e6;
  const secondMs = Number(t3 - t2) / 1e6;
  const scopedFirstMs = Number(t4 - t3) / 1e6;
  const scopedSecondMs = Number(t5 - t4) / 1e6;

  console.log(`unscoped, first call:         ${firstMs.toFixed(1)}ms`);
  console.log(`unscoped, second (repeat) call: ${secondMs.toFixed(1)}ms`);
  console.log(`--in ${SCOPE}, first call:      ${scopedFirstMs.toFixed(1)}ms`);
  console.log(`--in ${SCOPE}, second (repeat) call: ${scopedSecondMs.toFixed(1)}ms`);

  const text = scopedSecond?.result?.content?.[0]?.text ?? JSON.stringify(scopedSecond?.result ?? scopedSecond);
  console.log('--- scoped second result (first 300 chars) ---');
  console.log(String(text).slice(0, 300));

  child.stdin.end();
  child.kill();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
