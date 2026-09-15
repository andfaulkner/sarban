#!/usr/bin/env node
const path = require('path');
const fs = require('fs');
const { pathToFileURL } = require('url');
const { spawn } = require('child_process');

const WS = path.resolve(__dirname, '..', '..');
const REPOS_DIR = path.join(WS, 'repos');
const STORE_DIR = path.join(WS, 'graft', 'children');
process.env.CLAUDE_PROJECT_DIR = REPOS_DIR;
process.env.GRAFT_DIR = path.join(STORE_DIR, '_workspace');
process.env.GRAFT_CONTEXT_MAP = `${REPOS_DIR}=${STORE_DIR}`;
process.env.GRAFT_NO_GITIGNORE = '1';
process.env.GRAFT_NO_IGNORE = '1';
process.env.GRAFT_TEST_SYNC_RUN = path.join(WS, '.claude', 'helpers', 'graft-sync-run.mjs');

const { entry } = require('./graft-resolve.cjs');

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

function maybeNudgeGrep(input) {
  const toolName = input?.tool_name;
  if (toolName !== 'Grep' && toolName !== 'Glob') return null;

  const onlyDirsFile = path.join(process.env.GRAFT_DIR, '.cache', 'aiw-only-dirs.txt');
  if (!fs.existsSync(onlyDirsFile)) return null;

  const rawPath = input?.tool_input?.path || WS;
  const absPath = path.isAbsolute(rawPath) ? rawPath : path.join(WS, rawPath);
  const relPath = path.relative(WS, absPath).split(path.sep).join('/');
  if (relPath.startsWith('..')) return null;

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
