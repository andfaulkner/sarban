#!/usr/bin/env node
// Claude Code status-line shim for graft. Resolution logic lives in graft-resolve.cjs.
const { pathToFileURL } = require('url');
const { entry } = require('./graft-resolve.cjs');

import(pathToFileURL(entry('statusline.js')).href).then((m) => m.main()).catch(() => { /* graft unavailable — no-op */ });
