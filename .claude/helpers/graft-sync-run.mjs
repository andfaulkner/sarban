#!/usr/bin/env node
// Federation-mode replacement for @nanonets/graft's own dist/claude/sync-run.js
// (Phase 3, decision 16 of docs/investigations/graft-workspace-integration-plan-2026-09-10.md).
//
// The package's sync-run.js runs plain `graft build .` at whatever dir the Stop hook
// gives it — in this workspace that dir is <ws>/repos, and a bare `graft build` there
// is graft's own unguarded workspace discovery over every clone under repos/ (selected
// or not; see the plan's Phase 3 experiments). graft-hooks.cjs redirects the package's
// GRAFT_TEST_SYNC_RUN seam here instead, so the background sync after a dirty edit runs
// our own selection-aware build script.
//
// Usage: node graft-sync-run.mjs <projectDir>
// <projectDir> is the dir graft's Stop hook passes — always <ws>/repos in this workspace.
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

async function main() {
  const dir = process.argv[2];
  if (!dir) return;

  // dir is always <ws>/repos here — one level up is the workspace root.
  const ws = path.dirname(dir);
  process.env.GRAFT_DIR ??= path.join(ws, 'graft', 'children', '_workspace');

  const stateJsPath = path.join(ws, 'node_modules', '@nanonets', 'graft', 'dist', 'util', 'state.js');
  let patchStats;
  let releaseLock;
  try {
    ({ patchStats, releaseLock } = await import(pathToFileURL(stateJsPath).href));
  } catch {
    return; // graft package not found — nothing to sync or release
  }

  try {
    execFileSync('bash', [path.join(ws, 'scripts', 'graft-index.sh'), 'build'], {
      cwd: ws,
      stdio: 'ignore',
      timeout: 600000,
    });
    // The build itself already wrote fresh node/edge counts via refresh_stats() —
    // this only needs to clear the dirty/syncing flags and stamp when it finished.
    patchStats(dir, { dirty: false, syncing: false, staleCount: 0, syncedAt: new Date().toISOString() });
  } catch {
    // Leave dirty=true so the next Stop hook retries; just clear syncing so a future
    // patchStats isn't blocked believing a sync is still in flight.
    try { patchStats(dir, { syncing: false }); } catch { /* best-effort */ }
  } finally {
    try { releaseLock(dir); } catch { /* best-effort */ }
  }
}

main().catch(() => { /* never throw — this runs detached with no one to report to */ });
