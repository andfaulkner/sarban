#!/usr/bin/env node
/**
 * Ticket-page lookup utility — resolves Jira signals to test targets.
 *
 * Reads .claude/testing/ticket-page-map.yaml and returns matching test
 * targets given components, labels, and/or repo paths.
 *
 * Usage:
 *   node scripts/testing/ticket-page-lookup.js --component Payments
 *   node scripts/testing/ticket-page-lookup.js --label booking-engine
 *   node scripts/testing/ticket-page-lookup.js --repo mfd-payments
 *   node scripts/testing/ticket-page-lookup.js --repo payment-sdk-workspaces/packages/pbl
 *   node scripts/testing/ticket-page-lookup.js --component Payments --label pbl --repo mfd-folio
 *
 * JSON output (stdout):
 *   { targets: string[], sources: { signal, type, targets }[] }
 */

import { parseArgs } from "node:util";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));

const { values: args } = parseArgs({
  options: {
    component: { type: "string", multiple: true },
    label: { type: "string", multiple: true },
    repo: { type: "string", multiple: true },
    "map-file": { type: "string" },
    help: { type: "boolean", default: false },
  },
  strict: false,
});

if (args.help) {
  process.stderr.write(`
ticket-page-lookup — Resolve Jira signals to test targets

Usage:
  node scripts/testing/ticket-page-lookup.js --component <name> [--label <name>] [--repo <path>]

Options:
  --component NAME   Jira component name (repeatable)
  --label NAME       Jira label (repeatable)
  --repo PATH        Repository name or monorepo package path (repeatable)
  --map-file FILE    Custom YAML map file (default: .claude/testing/ticket-page-map.yaml)
`);
  process.exit(0);
}

function parseYaml(text) {
  const result = { components: {}, labels: {}, repos: {} };
  let currentSection = null;
  let currentKey = null;

  for (const line of text.split("\n")) {
    const trimmed = line.trimEnd();
    if (!trimmed || trimmed.startsWith("#")) continue;

    if (/^components:\s*$/.test(trimmed)) { currentSection = "components"; currentKey = null; continue; }
    if (/^labels:\s*$/.test(trimmed)) { currentSection = "labels"; currentKey = null; continue; }
    if (/^repos:\s*$/.test(trimmed)) { currentSection = "repos"; currentKey = null; continue; }

    if (!currentSection) continue;

    const kvMatch = trimmed.match(/^\s+"([^"]+)":\s*\[(.+)\]\s*$/);
    if (kvMatch) {
      const key = kvMatch[1];
      const values = kvMatch[2].match(/"([^"]+)"/g)?.map((s) => s.slice(1, -1)) || [];
      result[currentSection][key] = values;
      currentKey = null;
      continue;
    }

    const keyOnlyMatch = trimmed.match(/^\s+"([^"]+)":\s*$/);
    if (keyOnlyMatch) {
      currentKey = keyOnlyMatch[1];
      result[currentSection][currentKey] = [];
      continue;
    }

    if (currentKey) {
      const arrayMatch = trimmed.match(/^\s+\[(.+)\]\s*$/);
      if (arrayMatch) {
        const values = arrayMatch[1].match(/"([^"]+)"/g)?.map((s) => s.slice(1, -1)) || [];
        result[currentSection][currentKey] = values;
        currentKey = null;
      }
    }
  }

  return result;
}

function loadMap(filePath) {
  const mapPath = filePath || join(__dirname, "..", "..", ".claude", "testing", "ticket-page-map.yaml");
  const text = readFileSync(mapPath, "utf-8");
  return parseYaml(text);
}

export function lookupTargets(signals, opts = {}) {
  const map = loadMap(opts.mapFile);
  const sources = [];
  const allTargets = new Set();

  const components = signals.components || [];
  const labels = signals.labels || [];
  const repos = signals.repos || [];

  for (const comp of components) {
    const targets = map.components[comp];
    if (targets && targets.length > 0) {
      sources.push({ signal: comp, type: "component", targets });
      targets.forEach((t) => allTargets.add(t));
    }
  }

  for (const label of labels) {
    const targets = map.labels[label];
    if (targets && targets.length > 0) {
      sources.push({ signal: label, type: "label", targets });
      targets.forEach((t) => allTargets.add(t));
    }
  }

  for (const repo of repos) {
    let targets = map.repos[repo];
    if (!targets) {
      for (const [key, val] of Object.entries(map.repos)) {
        if (repo.startsWith(key) || key.startsWith(repo)) {
          targets = val;
          break;
        }
      }
    }
    if (targets && targets.length > 0) {
      sources.push({ signal: repo, type: "repo", targets });
      targets.forEach((t) => allTargets.add(t));
    }
  }

  return {
    targets: [...allTargets],
    sources,
  };
}

const __filename = fileURLToPath(import.meta.url);
const isDirectRun = process.argv[1] && (
  process.argv[1] === __filename ||
  process.argv[1].endsWith("/ticket-page-lookup.js")
);

if (isDirectRun) {
  const result = lookupTargets({
    components: args.component || [],
    labels: args.label || [],
    repos: args.repo || [],
  }, {
    mapFile: args["map-file"],
  });

  const isTTY = process.stderr.isTTY;
  const BOLD = isTTY ? "\x1b[1m" : "";
  const DIM = isTTY ? "\x1b[2m" : "";
  const CYAN = isTTY ? "\x1b[36m" : "";
  const RESET = isTTY ? "\x1b[0m" : "";

  if (result.sources.length === 0) {
    process.stderr.write("No matching targets found for the given signals.\n");
  } else {
    process.stderr.write(`${BOLD}Resolved test targets:${RESET}\n`);
    for (const s of result.sources) {
      process.stderr.write(`  ${DIM}${s.type}:${RESET} ${s.signal} ${CYAN}->${RESET} ${s.targets.join(", ")}\n`);
    }
    process.stderr.write(`\n${BOLD}Unique targets:${RESET} ${result.targets.join(", ")}\n`);
  }

  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}
