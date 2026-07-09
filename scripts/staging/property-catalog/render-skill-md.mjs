#!/usr/bin/env node
/**
 * Render the human-readable, greppable catalog snapshot (progressive-disclosure
 * md) from ./out/catalog/*.json. This is the cloudbeds-browser-testing skill's
 * documented entry point — schema + glossary + a compact one-line-per-property
 * table. Re-run any time the catalog data changes (part of refresh.sh).
 *
 * Usage: node render-skill-md.mjs [--out <path>]
 *   default --out ~/.claude/skills/cloudbeds-browser-testing/property-inventory.md
 */
import { readFileSync, writeFileSync, readdirSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';

const HERE = resolve(process.argv[1], '..');
const CATALOG = join(HERE, 'out', 'catalog');
const idx = (() => { try { return JSON.parse(readFileSync(join(HERE, 'out', 'index.json'), 'utf8')); } catch { return {}; } })();
const argi = process.argv.indexOf('--out');
const OUT = argi !== -1 && process.argv[argi + 1]
  ? process.argv[argi + 1]
  : `${process.env.HOME}/.claude/skills/cloudbeds-browser-testing/property-inventory.md`;

if (!existsSync(CATALOG)) { console.error(`no catalog at ${CATALOG} — run build-catalog.mjs first`); process.exit(1); }
const entries = readdirSync(CATALOG).filter((f) => f.endsWith('.json'))
  .map((f) => JSON.parse(readFileSync(join(CATALOG, f), 'utf8')))
  .sort((a, b) => (a.env + a.cluster + a.id).localeCompare(b.env + b.cluster + b.id));

const esc = (s) => String(s ?? '').replace(/\|/g, '\\|').replace(/\n/g, ' ').slice(0, 80);
const featList = (e) => Object.keys(e.features || {}).filter((k) => e.features[k] && e.features[k] !== '0' && e.features[k] !== 'N').map((k) => k.replace(/_enabled$/, '')).join(',');
const mpCell = (e) => (e.isMultiProp === true ? esc(e.multiPropTitle || 'Y') : '');
function row(e) {
  return `| ${e.id} | ${e.env} | ${e.cluster || ''} | ${esc(e.name)} | ${mpCell(e)} | ${e.country || ''} | ${e.currency || ''} | ${e.roomTypesCount ?? ''} | ${e.reservations?.total ?? ''} | ${e.tagsEnabled === true ? 'Y' : e.tagsEnabled === false ? 'N' : ''} | ${esc(featList(e))} | ${esc(e.description || e.purpose)} | ${(e.probe_status || 'not_probed').split(' ')[0]} |`;
}

const header = `# Cloudbeds test-property catalog

Curated Cloudbeds **stage + prod** test properties with the metadata needed to pick the right
one for a repro/test scenario. Canonical data store: the automation-hub \`hub/properties\` branch
(JSON); this file is the generated, greppable snapshot. Regenerate with
\`scripts/staging/property-catalog/render-skill-md.mjs\` (or \`refresh.sh\`).

- Generated: ${idx.generated || new Date().toISOString().slice(0, 10)}
- Sources: ${idx.source || 'bookmarks + Confluence + example-hotels.csv + probe'}
- Count: ${entries.length} (stage ${entries.filter((e) => e.env === 'stage').length} / prod ${entries.filter((e) => e.env === 'prod').length})

> Auth: Okta-driven — drive via snap Chromium :9242 + auth-keeper (cloudbeds-browser-testing SKILL.md).
> Data sourced API/DB-first (DB bulk queries), browser/BET only as a last resort.

## How to pick
- Need tags enabled? filter \`tags = Y\`. Need many reservations / heavy data? sort by \`#res\`.
- Need multi-folio / group housing / fiscal? grep the \`features\` column (multi_folio, group_housing, invoicing_v2, …).
- Payments capabilities (gateway, PBL, terminal, …) live per-entry under \`payments\` in the JSON store.
- \`mp\` = parent org name when the property belongs to a **multiprop** org (\`isMultiProp\`). That org name replaces the property name in the navbar header on reservations/rates/availability routes (see SKILL.md); \`multiPropOrgId\` in the JSON links siblings in the same org.

## Feature glossary (BET feature permissions)
| key | meaning |
|---|---|
| multi_folio | reservation can hold multiple folios |
| group_housing | group reservations + group folios |
| invoicing_v2 | invoicing v2 / fiscal invoice path |
| deposit_ledger | deposits as a separate ledger |
| guest_status | guest status tags on reservations |
| create_reservation | create-reservation UI enabled |
| reg_cards | registration cards |
| status_change | reservation status changes |

## Inventory
| id | env | cl | name | mp | ctry | cur | #rt | #res | tags | features | description | probe |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
${entries.map(row).join('\n')}
`;

writeFileSync(OUT, header);
console.log(`wrote ${entries.length} properties → ${OUT}`);
