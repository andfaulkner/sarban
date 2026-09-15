#!/usr/bin/env node
const path = require('path');
const fs = require('fs');
const { pathToFileURL } = require('url');
const { execFileSync, spawn } = require('child_process');

// Federation mode (Phase 3, decision 16): the ai-workspace root is derived from this
// shim's own file location, never from an inherited env var, so it is correct no
// matter which project dir Claude Code passes in. Every graft entry point in this
// workspace (this shim, graft-statusline.cjs, graft-mark-dirty.cjs, and
// scripts/graft-index.sh's run_graft()) must agree on the same four vars, or a real
// `graft` invocation writes a child graph inside a company repo clone instead of
// graft/children/<name>/ — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md.
const WS = path.resolve(__dirname, '..', '..');
const REPOS_DIR = path.join(WS, 'repos');
const STORE_DIR = path.join(WS, 'graft', 'children');
process.env.CLAUDE_PROJECT_DIR = REPOS_DIR;
process.env.GRAFT_DIR = path.join(STORE_DIR, '_workspace');
process.env.GRAFT_CONTEXT_MAP = `${REPOS_DIR}=${STORE_DIR}`;
process.env.GRAFT_NO_GITIGNORE = '1';
process.env.GRAFT_NO_IGNORE = '1';
// Redirects the package's Stop-hook sync (dist/claude/hooks.js's handleStop) through
// our own federation-aware build script instead of the package's sync-run.js, which
// would run plain `graft build .` at repos/ — that is graft's own unguarded workspace
// discovery over every clone under repos/, selected or not (decision 15). If a future
// graft release drops the GRAFT_TEST_SYNC_RUN seam, this shim must own the Stop event
// outright: call scripts/graft-index.sh build itself instead of relying on the import
// below to spawn it.
process.env.GRAFT_TEST_SYNC_RUN = path.join(WS, '.claude', 'helpers', 'graft-sync-run.mjs');

const dir = process.env.CLAUDE_PROJECT_DIR;
const BAKED = "/Users/andrew.faulkner/projects/cloudbeds/node_modules/@nanonets/graft/dist/claude";

// The dist/claude dir of @nanonets/graft resolved from a base whose node_modules is searched.
function fromPkg(base) {
  try {
    const pkg = require.resolve('@nanonets/graft/package.json', { paths: [base] });
    return path.join(path.dirname(pkg), 'dist', 'claude');
  } catch { return null; }
}

// The global node_modules dir per npm (handles Homebrew/Windows/volta). Queried on demand.
function globalRoot() {
  try {
    const root = execFileSync('npm', ['root', '-g'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], shell: process.platform === 'win32' }).trim();
    return root || null;
  } catch { return null; /* npm unavailable */ }
}

// The version of the package a dist/claude dir belongs to, or null if unreadable.
function versionOf(distClaude) {
  try {
    return JSON.parse(fs.readFileSync(path.join(distClaude, '..', '..', 'package.json'), 'utf8')).version || null;
  } catch { return null; }
}

// Numeric-dotted compare of the release part; an unreadable version loses to any known one.
function newer(a, b) {
  if (!a) return false;
  if (!b) return true;
  const p = (v) => String(v).split('-')[0].split('.').map((n) => Number(n) || 0);
  const pa = p(a), pb = p(b);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d !== 0) return d > 0;
  }
  return false;
}

// The highest-versioned dir in `dirs` that actually contains `name`, or null.
function best(dirs, name) {
  let bestDir = null, bestVer = null;
  for (const d of dirs) {
    if (!d || !fs.existsSync(path.join(d, name))) continue;
    const v = versionOf(d);
    if (bestDir === null || newer(v, bestVer)) { bestDir = d; bestVer = v; }
  }
  return bestDir;
}

function entry(name) {
  // Cheap candidates first, and only shell out to npm when every one of them misses.
  const cheap = [BAKED, fromPkg(dir), fromPkg(path.join(path.dirname(process.execPath), '..', 'lib'))];
  const hit = best(cheap, name);
  if (hit) return path.join(hit, name);
  const gr = globalRoot();
  const global = gr && path.join(gr, '@nanonets', 'graft', 'dist', 'claude');
  if (global && fs.existsSync(path.join(global, name))) return path.join(global, name);
  return path.join(dir, 'dist', 'claude', name); // last-ditch; import will no-op if absent
}

// After a `stop` event settles, regenerate the cross-repo bridge nodes in the background if the
// post-edit marker (graft-mark-dirty.cjs) flagged a federation config or package.json edit this
// turn. Kept out of the blocking hook path — the generator itself does its own file scan. The
// flag lives under GRAFT_DIR (graft/children/_workspace/.cache/), never at the old single-graph
// <projectDir>/graft/.cache/ path.
function maybeRegenerateBridgeNodes() {
  const flagPath = path.join(process.env.GRAFT_DIR, '.cache', 'aiw-nodes-dirty');
  if (!fs.existsSync(flagPath)) return;
  try { fs.unlinkSync(flagPath); } catch { /* best-effort */ }
  try {
    const script = path.join(WS, 'scripts', 'graft', 'generate-bridge-nodes.mjs');
    if (!fs.existsSync(script)) return;
    const child = spawn(process.execPath, [script], { cwd: WS, detached: true, stdio: 'ignore' });
    child.unref();
  } catch { /* never let this fail the stop hook */ }
}

// Once-per-session-per-tool nudge: when a Grep/Glob targets a path graft already
// indexes, tell Claude to reach for graft instead next time. Only wired into the
// tool-savings event, which already fires on Grep/Glob (see the PostToolUse
// matcher in .claude/settings.json). Never throws; the caller wraps this in its
// own try/catch too. Tool paths are resolved against WS (the workspace root Claude
// Code actually runs in), not `dir` (which is now repos/, graft's internal
// remapping target) — aiw-only-dirs.txt lines are workspace-relative "repos/<name>[/<sub>]".
function maybeNudgeGrep(input) {
  const toolName = input?.tool_name;
  if (toolName !== 'Grep' && toolName !== 'Glob') return null;

  const onlyDirsFile = path.join(process.env.GRAFT_DIR, '.cache', 'aiw-only-dirs.txt');
  if (!fs.existsSync(onlyDirsFile)) return null; // not built yet — nothing to compare against

  const rawPath = input?.tool_input?.path || WS;
  const absPath = path.isAbsolute(rawPath) ? rawPath : path.join(WS, rawPath);
  const relPath = path.relative(WS, absPath).split(path.sep).join('/');
  if (relPath.startsWith('..')) return null; // outside the workspace entirely

  const onlyDirs = fs.readFileSync(onlyDirsFile, 'utf8').split('\n').map((l) => l.trim()).filter(Boolean);
  const matched = onlyDirs.find((d) => relPath === d || relPath.startsWith(`${d}/`));
  if (!matched) return null;

  const sessionId = input?.session_id || 'default';
  const nudgeFile = path.join(process.env.GRAFT_DIR, '.cache', 'session', `${sessionId}.nudge`);
  let already = [];
  try { already = fs.readFileSync(nudgeFile, 'utf8').split('\n').map((l) => l.trim()).filter(Boolean); } catch { /* first nudge this session */ }
  if (already.includes(toolName)) return null;

  fs.mkdirSync(path.dirname(nudgeFile), { recursive: true });
  fs.appendFileSync(nudgeFile, `${toolName}\n`);

  return `graft indexes ${matched}: use graft_find_all (or graft grep) / graft_find_code for the next lookup here.`;
}

const event = process.argv[2];

// Only the tool-savings event needs to inspect the payload itself; every other
// event is left to read stdin exactly as before. Reading fd 0 here and
// re-exposing it via GRAFT_TEST_STDIN (the package's own stdin seam) lets both
// this nudge and the package's real tool-use scoring see the identical bytes,
// since a pipe can only be read once.
let toolSavingsInput = null;
if (event === 'tool-savings') {
  let raw = '';
  try { raw = fs.readFileSync(0, 'utf8'); } catch { /* no stdin */ }
  process.env.GRAFT_TEST_STDIN = raw;
  try { toolSavingsInput = JSON.parse(raw); } catch { toolSavingsInput = null; }
}

import(pathToFileURL(entry("hooks.js")).href)
  .then((m) => m.main(event))
  .catch(() => { /* graft unavailable — no-op */ })
  .finally(() => {
    if (event === 'stop') {
      try { maybeRegenerateBridgeNodes(); } catch { /* never throw */ }
    }
    if (event === 'tool-savings') {
      try {
        const additionalContext = maybeNudgeGrep(toolSavingsInput);
        if (additionalContext) {
          process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext } }));
        }
      } catch { /* never throw */ }
    }
  });
