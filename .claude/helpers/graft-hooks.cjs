#!/usr/bin/env node
// Claude Code lifecycle hook shim for graft. Resolution logic lives in graft-resolve.cjs.
const { pathToFileURL } = require('url');
const { entry } = require('./graft-resolve.cjs');

import(pathToFileURL(entry('hooks.js')).href).then((m) => m.main(process.argv[2])).catch(() => { /* graft unavailable — no-op */ });
