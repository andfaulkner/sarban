#!/usr/bin/env node
// Replacement for the graft package's post-edit hook (Phase 2, decision 8 of
// docs/investigations/graft-workspace-integration-plan-2026-09-10.md).
//
// The package's own post-edit path (handlePostEdit in dist/claude/hooks.js) shells
// out to `graft check` and does a full JSON.parse of wiring.json on every single
// Edit/Write/MultiEdit — measured at ~8.7s on this workspace's graph. All that call
// actually needs to do is flip `dirty: true` so the Stop hook's background sync
// picks the change up later. This does only that: a stat-free patch of
// graft/.cache/stats.json via the package's own patchStats, nothing else.
const path = require('path');
const fs = require('fs');
const { pathToFileURL } = require('url');

// Federation mode (Phase 3, decision 16) — see graft-hooks.cjs for the full
// rationale. Set before requiring graft-resolve.cjs, which reads
// process.env.CLAUDE_PROJECT_DIR at module load time.
const WS = path.resolve(__dirname, '..', '..');
const REPOS_DIR = path.join(WS, 'repos');
const STORE_DIR = path.join(WS, 'graft', 'children');
process.env.CLAUDE_PROJECT_DIR = REPOS_DIR;
process.env.GRAFT_DIR = path.join(STORE_DIR, '_workspace');
process.env.GRAFT_CONTEXT_MAP = `${REPOS_DIR}=${STORE_DIR}`;
process.env.GRAFT_NO_GITIGNORE = '1';
process.env.GRAFT_NO_IGNORE = '1';

const { entry } = require('./graft-resolve.cjs');

const NODES_DIRTY_RE = /(webpack|rspack|rsbuild|module-federation)\.config\.[cm]?[jt]s$|(^|\/)package\.json$/;

function readStdin() {
  try {
    return JSON.parse(fs.readFileSync(0, 'utf8'));
  } catch {
    return null;
  }
}

async function main() {
  const dir = process.env.CLAUDE_PROJECT_DIR;
  const input = readStdin();
  const filePath = input?.tool_input?.file_path;
  if (!filePath) return;

  // The edited path arrives absolute (Claude Code's tool_input.file_path) or
  // already workspace-relative — resolve both against WS (the actual session
  // root), not `dir` (repos/, graft's internal remapping target).
  const absPath = path.isAbsolute(filePath) ? filePath : path.join(WS, filePath);
  const relPath = path.relative(WS, absPath).split(path.sep).join('/');
  if (relPath.startsWith('..') || relPath === 'graft' || relPath.startsWith('graft/')) return;

  const hooksJs = entry('hooks.js');
  const stateJs = path.join(path.dirname(hooksJs), '..', 'util', 'state.js');
  if (!fs.existsSync(stateJs)) return;

  const { patchStats } = await import(pathToFileURL(stateJs).href);
  patchStats(dir, { dirty: true, lastFile: path.basename(relPath) });

  if (NODES_DIRTY_RE.test(relPath)) {
    const flagPath = path.join(process.env.GRAFT_DIR, '.cache', 'aiw-nodes-dirty');
    fs.mkdirSync(path.dirname(flagPath), { recursive: true });
    fs.writeFileSync(flagPath, '');
  }
}

main().catch(() => { /* never fail an edit over a graft marker */ }).finally(() => process.exit(0));
