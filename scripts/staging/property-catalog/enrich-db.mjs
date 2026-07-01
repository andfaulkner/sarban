#!/usr/bin/env node
/**
 * Phase-2 DB enrichment (PRIMARY source — API/DB first, UI last resort).
 * Bulk SQL against the MFD `acessa` shard for each property cluster:
 *   - reservations  : a_htl_bookings   (property_id) COUNT + status buckets   [VALIDATED]
 *   - roomTypesCount: a_htl_rm_types    (property_id) COUNT                    [VALIDATED]
 *   - currency/lang : a_htl_property    (id = property id) default_currency/default_lang
 * (name/country live in a separate table not yet identified — left to the browser-probe
 *  fallback; do NOT fabricate.)
 *
 * Connects via the proven IAM flow (generate-db-auth-token + mysql --ssl-ca), MYSQL_PWD
 * for the token. Upserts probe fields into ./out/catalog/<env>-<id>.json.
 *
 * Usage: node enrich-db.mjs [--env stage] [--shard stage:us2]
 * Requires: VPN up + AWS SSO valid (cb-stage / cb-prod). Prod acessa is gated on the
 * read-only rds-db:connect grant (tf-aws-sso-policies PR pending) — those shards skip.
 */
import { execSync } from 'node:child_process';
import { readFileSync, writeFileSync, readdirSync } from 'node:fs';
import { join, resolve } from 'node:path';

const HERE = resolve(process.argv[1], '..');
const CATALOG = join(HERE, 'out', 'catalog');
const arg = (n, d) => { const i = process.argv.indexOf(`--${n}`); return i !== -1 && process.argv[i + 1] ? process.argv[i + 1] : d; };
const envFilter = arg('env', null);
const shardFilter = arg('shard', null);

const SHARDS = {
  'stage:us2': { profile: 'cb-stage', host: 'mfd-stage-us2-main-cluster.cluster-c3dpemeopz02.us-west-2.rds.amazonaws.com' },
  'stage:hotels': { profile: 'cb-stage', host: 'mfd-stage-ga-main-cluster.cluster-cnp5wney9xvg.us-west-2.rds.amazonaws.com' },
  'stage:us1': { profile: 'cb-stage', host: 'mfd-stage-ga-main-cluster.cluster-cnp5wney9xvg.us-west-2.rds.amazonaws.com' },
  'prod:us2': { profile: 'cb-prod', host: 'mfd-prod-us2-main-cluster.cluster-ro-cgubaqrifxyu.us-west-2.rds.amazonaws.com', gated: true },
  'prod:us1': { profile: 'cb-prod', host: 'cb-live-aurora-cluster.cluster-ro-cgubaqrifxyu.us-west-2.rds.amazonaws.com', gated: true },
};
// vanity prod clusters → default to the us1 (cb-live) shard
const shardKey = (e) => `${e.env}:${['hotels', 'us1', 'us2'].includes(e.cluster) ? e.cluster : (e.env === 'prod' ? 'us1' : 'hotels')}`;

function sql(shard, q) {
  const token = execSync(
    `aws rds generate-db-auth-token --hostname ${shard.host} --port 3306 --region us-west-2 --username iam_user_read`,
    { encoding: 'utf8', env: { ...process.env, AWS_PROFILE: shard.profile }, timeout: 20000 },
  ).trim();
  const out = execSync(
    `mysql --connect-timeout=20 --host=${shard.host} --port=3306 --ssl-ca=$HOME/rds-ca-bundle.pem --enable-cleartext-plugin --user=iam_user_read -N -B acessa`,
    { encoding: 'utf8', env: { ...process.env, MYSQL_PWD: token, AWS_PROFILE: shard.profile }, input: q, timeout: 90000, shell: '/bin/bash' },
  );
  return out.trim().split('\n').filter(Boolean).map((l) => l.split('\t'));
}

// load catalog grouped by shard
const files = readdirSync(CATALOG).filter((f) => f.endsWith('.json'));
const byShard = new Map();
for (const f of files) {
  const e = JSON.parse(readFileSync(join(CATALOG, f), 'utf8'));
  if (envFilter && e.env !== envFilter) continue;
  if (!/^\d+$/.test(e.id)) continue; // numeric property ids only
  const k = shardKey(e);
  if (shardFilter && k !== shardFilter) continue;
  if (!byShard.has(k)) byShard.set(k, []);
  byShard.get(k).push({ f, e });
}

let totalOk = 0;
for (const [k, list] of byShard) {
  const shard = SHARDS[k];
  if (!shard) { console.error(`no shard config for ${k} — skipping ${list.length}`); continue; }
  if (shard.gated) { console.error(`${k} is gated (prod acessa grant pending) — skipping ${list.length}`); continue; }
  const ids = list.map((x) => x.e.id);
  const inList = ids.join(',');
  console.error(`[${k}] enriching ${ids.length} properties …`);
  let res = new Map(), rt = new Map(), prop = new Map();
  try {
    for (const r of sql(shard, `SELECT property_id, COUNT(*), SUM(status='checked_in'), SUM(status='confirmed'), SUM(status='checked_out') FROM a_htl_bookings WHERE property_id IN (${inList}) GROUP BY property_id;`))
      res.set(r[0], { total: +r[1], checkedIn: +r[2], confirmed: +r[3], checkedOut: +r[4] });
    for (const r of sql(shard, `SELECT property_id, COUNT(*) FROM a_htl_rm_types WHERE property_id IN (${inList}) GROUP BY property_id;`))
      rt.set(r[0], +r[1]);
    for (const r of sql(shard, `SELECT id, default_currency, default_lang FROM a_htl_property WHERE id IN (${inList});`))
      prop.set(r[0], { currency: r[1] || null, lang: r[2] || null });
  } catch (ex) { console.error(`[${k}] query failed: ${String(ex.message).slice(0, 120)} — skipping`); continue; }

  for (const { f, e } of list) {
    const r = res.get(e.id);
    e.reservations = { total: r?.total ?? null, checkedIn: r?.checkedIn ?? null, confirmed: r?.confirmed ?? null, checkedOut: r?.checkedOut ?? null };
    e.roomTypesCount = rt.has(e.id) ? rt.get(e.id) : null;
    const p = prop.get(e.id);
    if (p?.currency) e.currency = p.currency;
    if (p?.lang) e.lang = p.lang;
    e.probe_status = (r || rt.has(e.id) || p) ? 'ok (db)' : 'db:not-found';
    e.probed_at = new Date().toISOString();
    writeFileSync(join(CATALOG, f), `${JSON.stringify(e, null, 2)}\n`);
    if (e.probe_status === 'ok (db)') totalOk++;
  }
  console.error(`[${k}] done`);
}
console.log(`DB-enriched ok=${totalOk}`);
