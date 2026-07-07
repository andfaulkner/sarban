#!/usr/bin/env node
/**
 * Build the merged Cloudbeds test-property catalog (static sources only).
 *
 * Merges: browser bookmarks export, the FISDOC/PAYM/REP/AC/QA Confluence pages,
 * the ai-workspace example-hotels.csv (payments), and the existing skill stage
 * inventory. Dedups by (env,id). Emits ./out/index.json + ./out/catalog/<env>-<id>.json.
 *
 * This is the Phase-1 STATIC build; Phase 2 (the live probe) enriches each entry
 * with roomTypesCount / reservations / BET features / tagsEnabled in place.
 *
 * Usage: node build-catalog.mjs \
 *   --bookmarks <browser-bookmarks-export.html>   (optional; also via $BOOKMARKS) \
 *   --confluence <dir with {pageId}.json files> \
 *   --csv ../../../tests/mock-data/example-hotels.csv \
 *   --inventory ~/.claude/skills/cloudbeds-browser-testing/stage-property-inventory.md
 */
import { readFileSync, mkdirSync, writeFileSync, existsSync, readdirSync, rmSync } from 'node:fs';
import { resolve, join } from 'node:path';

function arg(name, fallback) {
  const index = process.argv.indexOf(`--${name}`);
  return index !== -1 && process.argv[index + 1] ? process.argv[index + 1] : fallback;
}

const HERE = resolve(process.argv[1], '..');
const BOOKMARKS = arg('bookmarks', process.env.BOOKMARKS || ''); // browser bookmarks export; skipped if unset/missing
const CONFLUENCE_DIR = arg('confluence', join(HERE, 'confluence'));
const CSV = arg('csv', resolve(HERE, '../../../tests/mock-data/example-hotels.csv'));
const INVENTORY = arg('inventory', `${process.env.HOME}/.claude/skills/cloudbeds-browser-testing/stage-property-inventory.md`);
const OUT = join(HERE, 'out');

/** key = `${env}:${id}` */
const catalog = new Map();

function entryFor(env, id) {
  const key = `${env}:${id}`;
  if (!catalog.has(key)) {
    catalog.set(key, {
      id: String(id),
      env,
      cluster: null,
      region: null,
      isMultiProp: null,
      multiPropTitle: null,
      multiPropOrgId: null,
      url: null,
      name: null,
      description: null,
      purpose: null,
      labels: [],
      country: null,
      currency: null,
      lang: null,
      roomTypesCount: null,
      reservations: { total: null, checkedIn: null, confirmed: null, checkedOut: null },
      dashboard: {},
      features: {},
      tagsEnabled: null,
      ldFlags: {},
      payments: {},
      sources: [],
      probe_status: 'not_probed',
      probed_at: null,
    });
  }
  return catalog.get(key);
}

function addSource(entry, source) {
  if (!entry.sources.includes(source)) entry.sources.push(source);
}

function decodeEntities(s) {
  return s.replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'").replace(/&#x27;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').trim();
}
function envFromHost(host) {
  return host.includes('cloudbeds-stage.com') ? 'stage' : 'prod';
}
function clusterFromHost(host) {
  // host like hotels.cloudbeds.com, us2.cloudbeds-stage.com, vacatia.cloudbeds.com
  const sub = host.split('.')[0];
  return ['hotels', 'us1', 'us2'].includes(sub) ? sub : sub; // keep vanity subdomain as-is
}

// ---- 1. Bookmarks --------------------------------------------------------
function parseBookmarks() {
  if (!existsSync(BOOKMARKS)) { console.warn(`bookmarks not found: ${BOOKMARKS}`); return 0; }
  const html = readFileSync(BOOKMARKS, 'utf8');
  const re = /<A[^>]*HREF="(https:\/\/([^/"]+)\/connect\/(\d+)([^"]*))"[^>]*>([^<]*)<\/A>/gi;
  let m, count = 0;
  while ((m = re.exec(html)) !== null) {
    const [, , host, id, rest, rawTitle] = m;
    if (!/cloudbeds(-stage)?\.com/.test(host)) continue;
    const env = envFromHost(host);
    const entry = entryFor(env, id);
    entry.cluster ??= clusterFromHost(host);
    entry.url ??= `https://${host}/connect/${id}`;
    const route = (rest.match(/#\/(.+)/) || [])[1];
    const cleanTitle = decodeEntities(rawTitle);
    if (cleanTitle && !entry.purpose) entry.purpose = cleanTitle;
    if (cleanTitle && !entry.labels.includes(cleanTitle)) entry.labels.push(cleanTitle);
    if (route) entry.labels.push(`route:${route}`);
    addSource(entry, 'bookmarks');
    count++;
  }
  return count;
}

// ---- 2. CSV (payments) ---------------------------------------------------
function splitCsvLine(line) {
  const out = []; let cur = ''; let q = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (c === '"') { q = !q; continue; }
    if (c === ',' && !q) { out.push(cur); cur = ''; continue; }
    cur += c;
  }
  out.push(cur);
  return out;
}
const bool = (v) => /^true$/i.test((v || '').trim());
function parseCsv() {
  if (!existsSync(CSV)) { console.warn(`csv not found: ${CSV}`); return 0; }
  const lines = readFileSync(CSV, 'utf8').split(/\r?\n/).filter(Boolean);
  const header = splitCsvLine(lines[0]);
  const col = (row, name) => row[header.indexOf(name)]?.trim() || '';
  let count = 0;
  for (const line of lines.slice(1)) {
    const row = splitCsvLine(line);
    const id = col(row, 'PropertyId');
    if (!/^\d+$/.test(id)) continue;
    const env = /prod/i.test(col(row, 'Env')) ? 'prod' : 'stage';
    const entry = entryFor(env, id);
    const host = (col(row, 'URL').match(/https:\/\/([^/]+)\//) || [])[1];
    if (host) { entry.cluster ??= clusterFromHost(host); entry.url ??= `https://${host}/connect/${id}`; }
    entry.region ??= col(row, 'Region') || null;
    entry.name ??= col(row, 'Name') || null;
    entry.country ??= col(row, 'Country') || null;
    if (col(row, 'Notes') && !entry.description) entry.description = col(row, 'Notes');
    entry.payments = {
      gateway: col(row, 'Gateway') || null,
      hasBuid: col(row, 'HAS BUID') || null,
      bengUrl: col(row, 'BENG URL') || null,
      guestPortalUrl: col(row, 'Guest Portal URL') || null,
      oxxo: bool(col(row, 'OXXO')),
      pbl: bool(col(row, 'PBL')),
      affirm: bool(col(row, 'Affirm')),
      googleApplePay: bool(col(row, 'Google / Apple Pay')),
      bankTransfer: bool(col(row, 'Bank Transfer')),
      terminal: bool(col(row, 'Terminal')),
      tapToPay: bool(col(row, 'Tap to Pay')),
      paypal: bool(col(row, 'Paypal')),
      billingPortal: col(row, 'Billing Portal') || null,
      cashDrawer: bool(col(row, 'Cash Drawer')),
      convFee: col(row, 'Conv Fee') || null,
      arLedger: col(row, 'AR Ledger') || null,
      coBadgedCards: bool(col(row, 'Co-badged cards')),
      smartPolicy: bool(col(row, 'Smart Policy')),
      whistle: bool(col(row, 'Whistle')),
      hts: bool(col(row, 'HTS')),
      expirationDate: col(row, 'Expiration date') || null,
      canShutOffCards: col(row, 'Can shut off cards?') || null,
    };
    addSource(entry, 'csv:example-hotels');
    count++;
  }
  return count;
}

// ---- 3. Confluence (storage HTML) ---------------------------------------
function detag(s) {
  return s.replace(/<[^>]*>/g, ' ').replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, ' ').trim();
}
function parseConfluence() {
  if (!existsSync(CONFLUENCE_DIR)) { console.warn(`confluence dir not found: ${CONFLUENCE_DIR}`); return 0; }
  let count = 0;
  for (const file of readdirSync(CONFLUENCE_DIR).filter((f) => f.endsWith('.json'))) {
    let doc;
    try { doc = JSON.parse(readFileSync(join(CONFLUENCE_DIR, file), 'utf8')); } catch { continue; }
    const title = doc.title || file;
    const pageId = (doc.id || file.replace('.json', ''));
    const html = doc?.body?.storage?.value || '';
    const src = `confluence:${pageId}`;
    // QA "Link for testing" (89817089) is a links/tools table, NOT a property table —
    // its row numbers would mis-parse as property IDs. Take full connect URLs only.
    const LINKS_ONLY_PAGES = new Set(['89817089']);

    // (a) full connect URLs (reliable env/cluster). seen: id -> env.
    const urlRe = /https:\/\/([a-z0-9-]+\.cloudbeds(?:-stage)?\.com)\/connect\/(\d+)/gi;
    let u;
    const seen = new Map();
    while ((u = urlRe.exec(html)) !== null) {
      const [, host, id] = u;
      const env = envFromHost(host);
      const entry = entryFor(env, id);
      entry.cluster ??= clusterFromHost(host);
      entry.url ??= `https://${host}/connect/${id}`;
      if (!entry.labels.includes(`confluence:${title}`)) entry.labels.push(`confluence:${title}`);
      addSource(entry, src);
      seen.set(id, env);
      count++;
    }
    if (LINKS_ONLY_PAGES.has(String(pageId))) continue;

    // (b) PER-TABLE parse with header/column detection. A confluence page has many tables
    // (property tables + LD-segment/guest-data/links tables). Only parse a table that is a
    // real property table — identified by a "property id" header OR a column with >=2 numeric
    // ids — and map id/name to the right COLUMNS (so env/country cells aren't grabbed as names).
    for (const tableHtml of html.split(/<\/table>/i)) {
      const rows = [...tableHtml.matchAll(/<tr[^>]*>([\s\S]*?)<\/tr>/gi)]
        .map((r) => [...r[1].matchAll(/<t[dh][^>]*>([\s\S]*?)<\/t[dh]>/gi)].map((c) => detag(c[1])));
      if (rows.length < 2) continue;
      const header = rows[0].map((h) => h.toLowerCase());
      const data = rows.slice(1);
      const maxCols = Math.max(...rows.map((r) => r.length));
      // id column: header "property id", else the column with the most (>=2) 3–16 digit cells
      let idCol = header.findIndex((h) => /propert/.test(h) && /id/.test(h));
      if (idCol === -1) {
        let bestN = 1;
        for (let c = 0; c < maxCols; c++) {
          const n = data.filter((r) => /^\d{3,16}$/.test((r[c] || '').trim())).length;
          if (n > bestN) { bestN = n; idCol = c; }
        }
      }
      if (idCol === -1) continue; // not a property table (no id column with >=2 ids)
      const nameCol = header.findIndex((h, i) => i !== idCol && /name/.test(h));
      for (const r of data) {
        const id = (r[idCol] || '').trim();
        if (!/^\d{3,16}$/.test(id)) continue;
        const ctx = r.join(' | ');
        const env = seen.get(id) || (/stage/i.test(ctx) ? 'stage' : 'prod');
        const entry = entryFor(env, id);
        if (nameCol >= 0 && r[nameCol] && /[a-z]/i.test(r[nameCol]) && !entry.name) entry.name = r[nameCol];
        const desc = r.filter((_, i) => i !== idCol && i !== nameCol).join(' — ').slice(0, 240);
        if (desc && !entry.description) entry.description = desc;
        if (!entry.labels.includes(`confluence:${title}`)) entry.labels.push(`confluence:${title}`);
        if (!seen.has(id)) entry.envAssumed = !/stage|prod/i.test(ctx);
        addSource(entry, src);
        if (!seen.has(id)) count++;
      }
    }
  }
  return count;
}

// ---- 4. Existing stage inventory (IDs only; probe repopulates features) --
function parseInventory() {
  if (!existsSync(INVENTORY)) { console.warn(`inventory not found: ${INVENTORY}`); return 0; }
  const md = readFileSync(INVENTORY, 'utf8');
  const block = (md.match(/```yaml([\s\S]*?)```/) || [])[1] || '';
  let count = 0;
  // crude: capture id + cluster lines
  const re = /- id:\s*"?(\d+)"?[\s\S]*?cluster:\s*(\w+)/g;
  let m;
  while ((m = re.exec(block)) !== null) {
    const [, id, cluster] = m;
    const entry = entryFor('stage', id); // this inventory is stage-only
    entry.cluster ??= cluster;
    entry.url ??= `https://${cluster}.cloudbeds-stage.com/connect/${id}`;
    addSource(entry, 'skill:stage-inventory');
    count++;
  }
  return count;
}

// ---- run -----------------------------------------------------------------
const counts = {
  bookmarks: parseBookmarks(),
  csv: parseCsv(),
  confluence: parseConfluence(),
  inventory: parseInventory(),
};

// derive url where still missing
for (const e of catalog.values()) {
  if (!e.url) {
    const cl = e.cluster && ['hotels', 'us1', 'us2'].includes(e.cluster) ? e.cluster : 'hotels';
    const dom = e.env === 'stage' ? 'cloudbeds-stage.com' : 'cloudbeds.com';
    e.url = `https://${cl}.${dom}/connect/${e.id}`;
    e.cluster ??= cl;
  }
}

const all = [...catalog.values()].sort((a, b) => (a.env + a.id).localeCompare(b.env + b.id));
mkdirSync(join(OUT, 'catalog'), { recursive: true });
// UPSERT: re-merging static sources must NOT clobber probe/enrich fields. If a catalog file
// already exists (from a prior enrich), carry its probe-owned fields onto the fresh static entry.
const PROBE_FIELDS = ['name', 'country', 'currency', 'lang', 'roomTypesCount', 'reservations',
  'dashboard', 'features', 'ldFlags', 'tagsEnabled', 'probe_status', 'probed_at',
  'isMultiProp', 'multiPropTitle', 'multiPropOrgId'];
let preserved = 0;
for (const e of all) {
  const file = join(OUT, 'catalog', `${e.env}-${e.id}.json`);
  if (existsSync(file)) {
    try {
      const prev = JSON.parse(readFileSync(file, 'utf8'));
      if (prev.probe_status && prev.probe_status !== 'not_probed') {
        for (const f of PROBE_FIELDS) if (prev[f] != null && !(typeof prev[f] === 'object' && !Object.keys(prev[f]).length)) e[f] = prev[f];
        preserved++;
      }
    } catch { /* corrupt prior — overwrite */ }
  }
  writeFileSync(file, `${JSON.stringify(e, null, 2)}\n`);
}
if (preserved) console.log(`preserved probe fields on ${preserved} existing entries`);

// remove ORPHAN files (a prior merge produced them, the current one doesn't — e.g. parser-fix
// dropped junk ids) so re-running is self-cleaning and the catalog matches the live sources.
const keep = new Set(all.map((e) => `${e.env}-${e.id}.json`));
let removed = 0;
for (const f of readdirSync(join(OUT, 'catalog'))) {
  if (f.endsWith('.json') && !keep.has(f)) { rmSync(join(OUT, 'catalog', f)); removed++; }
}
if (removed) console.log(`removed ${removed} orphan catalog files`);

const index = {
  generated: new Date().toISOString().slice(0, 10),
  source: 'browser bookmarks + FISDOC/PAYM/REP/AC/QA Confluence + example-hotels.csv + stage-inventory (static merge; probe pending)',
  counts: { ...counts, uniqueProperties: all.length, stage: all.filter((e) => e.env === 'stage').length, prod: all.filter((e) => e.env === 'prod').length },
  properties: all.map((e) => ({ id: e.id, env: e.env, cluster: e.cluster, name: e.name, description: e.description, sources: e.sources })),
};
writeFileSync(join(OUT, 'index.json'), `${JSON.stringify(index, null, 2)}\n`);

console.log('Source rows merged:', counts);
console.log('Unique properties:', all.length, '| stage:', index.counts.stage, '| prod:', index.counts.prod);
console.log('Output:', OUT);
