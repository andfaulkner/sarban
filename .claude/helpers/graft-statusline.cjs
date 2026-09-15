#!/usr/bin/env node
const path = require('path');

const WS = path.resolve(__dirname, '..', '..');
const REPOS_DIR = path.join(WS, 'repos');
const STORE_DIR = path.join(WS, 'graft', 'children');
process.env.CLAUDE_PROJECT_DIR = REPOS_DIR;
process.env.GRAFT_DIR = path.join(STORE_DIR, '_workspace');
process.env.GRAFT_CONTEXT_MAP = `${REPOS_DIR}=${STORE_DIR}`;
process.env.GRAFT_NO_GITIGNORE = '1';
process.env.GRAFT_NO_IGNORE = '1';

const { pathToFileURL } = require('url');
const { entry } = require('./graft-resolve.cjs');

import(pathToFileURL(entry("statusline.js")).href).then((m) => m.main()).catch(() => { /* graft unavailable — no-op */ });
