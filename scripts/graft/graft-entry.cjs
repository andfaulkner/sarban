#!/usr/bin/env node
// Loads graft's Claude Code entry (hooks.js or statusline.js) from the installed
// @nanonets/graft package and calls it. The environment comes from
// scripts/graft/claude-hook.sh; the package location comes from
// .claude/helpers/graft-resolve.cjs. Nothing here is machine-specific, so this
// file never needs regenerating and graft never rewrites it.
const path = require('path');
const { pathToFileURL } = require('url');
const { entry } = require(path.join(__dirname, '..', '..', '.claude', 'helpers', 'graft-resolve.cjs'));

const event = process.argv[2];
const file = event === 'statusline' ? 'statusline.js' : 'hooks.js';

import(pathToFileURL(entry(file)).href)
  .then((m) => (event === 'statusline' ? m.main() : m.main(event)))
  .catch(() => { /* graft unavailable: no-op */ });
