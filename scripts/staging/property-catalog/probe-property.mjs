#!/usr/bin/env node
/**
 * Phase-2 live metadata probe. Drives the authenticated snap Chromium (CDP port
 * 9242 + auth-keeper) via ONE pinned tab (see cdp-tab.mjs) to enrich each catalog
 * entry with room-types/reservations counts, BET features, locale, the LD tags flag,
 * and multiprop org info (isMultiProp / multiPropTitle / multiPropOrgId — session-only,
 * not exposed by the public API). READ-ONLY (GET/list endpoints only — never add_reservation).
 *
 * Reads the static catalog from ./out/catalog/<env>-<id>.json and upserts probe
 * fields in place.
 *
 * Usage:
 *   node probe-property.mjs --one stage-37856677659072        # dry-run a single prop
 *   node probe-property.mjs --only stage-182008,stage-37856677659072
 *   node probe-property.mjs --env stage                        # bulk: all stage props
 *   node probe-property.mjs                                     # bulk: everything
 *   flags: --cdp 9242  --buckets (adds checkedIn/confirmed/checkedOut)
 */
import { readFileSync, writeFileSync, readdirSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pinTab } from './cdp-tab.mjs';

const HERE = resolve(process.argv[1], '..');
const CATALOG = join(HERE, 'out', 'catalog');
const argv = process.argv.slice(2);
const has = (n) => argv.includes(`--${n}`);
const opt = (n, d) => { const i = argv.indexOf(`--${n}`); return i !== -1 && argv[i + 1] ? argv[i + 1] : d; };
const CDP = Number(opt('cdp', '9242'));
const BUCKETS = has('buckets');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function hostFor(env, cluster) {
  const dom = env === 'stage' ? 'cloudbeds-stage.com' : 'cloudbeds.com';
  const sub = cluster && /^(hotels|us1|us2)$/.test(cluster) ? cluster : (cluster || 'hotels');
  return `${sub}.${dom}`;
}

const BET_KEYS = ['multi_folio_enabled', 'group_housing_enabled', 'invoicing_v2_enabled', 'deposit_ledger',
  'guest_status_enabled', 'create_reservation_enabled', 'reg_cards_enabled', 'status_change_enabled',
  'no_deposit_cc_collect', 'auto_assign'];

function syncExpr() {
  return `(function(){var out={features:{},ldFlags:{}};try{
    var BET=window.mfd&&window.mfd.BET;
    function one(v){return Array.isArray(v)?v[0]:v;}
    function sel(k){try{return BET&&BET.DB?BET.DB().select(k):(BET?BET[k]:undefined);}catch(e){return undefined;}}
    if(BET){
      out.name=one(sel('hotel_name'));
      out.country=one((BET.config&&BET.config.current_country)||sel('current_country'));
      out.currency=one((BET.config&&(BET.config.default_currency||BET.config.currency))||sel('default_currency'));
      out.lang=one((BET.config&&(BET.config.language||BET.config.lang)))||document.documentElement.lang||null;
      ${JSON.stringify(BET_KEYS)}.forEach(function(k){var v=one(sel(k));if(v)out.features[k]=String(v);});
    }
    Object.keys(localStorage).filter(function(k){return k.indexOf('ld:')===0;}).forEach(function(k){
      try{var m=JSON.parse(localStorage.getItem(k));Object.keys(m||{}).forEach(function(f){
        var val=m[f]&&typeof m[f]==='object'&&'value' in m[f]?m[f].value:m[f];out.ldFlags[f]=val;});}catch(e){}
    });
    out.tagsEnabled=('feature.ngu.tags' in out.ldFlags)?!!out.ldFlags['feature.ngu.tags']:null;
  }catch(e){out.err=String(e);}return out;})()`;
}

async function probe(tab, entry) {
  const host = hostFor(entry.env, entry.cluster);
  await tab.navigate(`https://${host}/connect/${entry.id}#/dashboard`);
  await sleep(1500);
  const ready = await tab.waitReady();

  // sync reads (BET + locale + LD) — works even if BET absent (LD still read)
  const sync = await tab.eval(syncExpr()).catch(() => ({}));
  if (sync.name) entry.name = sync.name;
  if (sync.country) entry.country = sync.country;
  if (sync.currency) entry.currency = sync.currency;
  if (sync.lang) entry.lang = sync.lang;
  entry.features = sync.features || {};
  entry.ldFlags = sync.ldFlags || {};
  entry.tagsEnabled = sync.tagsEnabled ?? null;
  // roomTypesCount: source UNRESOLVED. Legacy /connect/room_types/get_room_types returns the SPA
  // HTML on the current build, and BET.DB().select('room_types') returns a constant array[1]
  // (a default, not the real table). Left null rather than fabricate. TODO: real NextGen source.
  entry.roomTypesCount = null;

  let notes = [];
  async function resCount(extra) {
    const r = await tab.fetchJson('/connect/reservations/get_reservations',
      { property_id: entry.id, iDisplayLength: '1', iDisplayStart: '0', ...extra });
    return Number.isFinite(+r?.iTotalRecords) ? +r.iTotalRecords : null;
  }
  try {
    entry.reservations.total = await resCount({});
    if (BUCKETS) {
      entry.reservations.checkedIn = await resCount({ status: 'checked_in' });
      entry.reservations.confirmed = await resCount({ status: 'confirmed' });
      entry.reservations.checkedOut = await resCount({ status: 'checked_out' });
    }
  } catch (e) { notes.push(`res:${e.message.slice(0, 24)}`); }

  // multiprop org info from the session /hotel/get_content payload (the public API doesn't expose
  // is_multi_prop / the org name). isMultiProp=false when the property has no multiprop parent;
  // left null only when the fetch fails. multiPropTitle is the parent org name shown in the navbar
  // header on reservations/rates/availability routes.
  try {
    const content = await tab.fetchJson('/hotel/get_content', { property_id: entry.id });
    // Pick the association that actually contains this property, not blindly the first — a
    // multi-association payload could list the parent org at any index. Prefer a matching
    // multiprop association over a matching non-multiprop one, so the parent org wins even
    // when a standalone association for the same property is listed earlier.
    const associations = Array.isArray(content?.association) ? content.association : [];
    const containsEntry = (a) => (a.properties || []).some((p) => String(p.id) === entry.id);
    const isMultipropOrg = (a) => a?.is_multi_prop === '1' || a?.is_multi_prop === 1 || a?.is_multi_prop === true;
    const org = associations.find((a) => containsEntry(a) && isMultipropOrg(a))
      || associations.find(containsEntry)
      || associations[0]
      || null;
    entry.isMultiProp = org ? isMultipropOrg(org) : false;
    entry.multiPropTitle = org?.name || null;
    entry.multiPropOrgId = org?.id != null ? String(org.id) : null;
  } catch (e) { notes.push(`mp:${e.message.slice(0, 24)}`); }

  // status: ok if we got anything useful; flag if the tab never became ready AND nothing returned
  // (isMultiProp is null only when the mp fetch failed, so non-null counts as data)
  const gotData = entry.reservations.total != null || entry.roomTypesCount != null || Object.keys(entry.ldFlags).length > 0 || entry.isMultiProp != null;
  entry.probe_status = gotData ? (notes.length ? `ok (${notes.join(',')})` : 'ok') : `error:${ready.ok ? 'no-data' : 'not-ready'}`;
  entry.probed_at = new Date().toISOString();
  return entry;
}

// ---- run -----------------------------------------------------------------
const load = (f) => JSON.parse(readFileSync(join(CATALOG, f), 'utf8'));
const save = (f, e) => writeFileSync(join(CATALOG, f), `${JSON.stringify(e, null, 2)}\n`);

const one = opt('one', null);
const only = opt('only', null);
const envFilter = opt('env', null);
let files;
if (one) files = [`${one}.json`];
else if (only) files = only.split(',').map((s) => `${s.trim()}.json`);
else files = readdirSync(CATALOG).filter((f) => f.endsWith('.json') && (!envFilter || f.startsWith(`${envFilter}-`)));

const entries = files.filter((f) => existsSync(join(CATALOG, f))).map((f) => ({ f, e: load(f) }));
// group by host (stage before prod) to minimize Okta host re-auth
entries.sort((a, b) => (a.e.env + hostFor(a.e.env, a.e.cluster)).localeCompare(b.e.env + hostFor(b.e.env, b.e.cluster)));

const tab = await pinTab({ port: CDP });
process.stderr.write(`pinned CDP tab ${tab.targetId} on :${CDP}\n`);
let ok = 0, err = 0;
try {
  for (const { f, e } of entries) {
    process.stderr.write(`probing ${e.env}-${e.id} (${hostFor(e.env, e.cluster)}) … `);
    try {
      await probe(tab, e); save(f, e);
      process.stderr.write(`${e.probe_status} | rooms=${e.roomTypesCount} res=${e.reservations.total} tags=${e.tagsEnabled} feats=${Object.keys(e.features || {}).length} name=${e.name ? 'y' : '-'} mp=${e.isMultiProp === true ? 'y' : e.isMultiProp === false ? 'n' : '-'}\n`);
      e.probe_status.startsWith('ok') ? ok++ : err++;
    } catch (ex) {
      e.probe_status = `error:${String(ex.message).slice(0, 60)}`; e.probed_at = new Date().toISOString(); save(f, e);
      process.stderr.write(`FAILED: ${ex.message}\n`); err++;
    }
  }
} finally { tab.close(); }
console.log(`\nprobed ok=${ok} err=${err} of ${entries.length}`);
