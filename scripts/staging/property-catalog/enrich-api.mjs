#!/usr/bin/env node
/**
 * Phase-2 API enrichment — PRIMARY for room types + property details (and reservations).
 * Uses the FORMAL Cloudbeds public API authenticated by the session bearer from
 * window.getAccessToken(): one token per env (you're super-admin → covers all props),
 * then bulk Node fetches (api.cloudbeds.com / api.cloudbeds-stage.com are public — no VPN,
 * no per-property DB grant, no browser loop after minting the token).
 *
 *   getHotelDetails -> propertyName, country, currency, primaryLanguage
 *   getRoomTypes    -> data.length (room types count)   [validated == DB a_htl_rm_types]
 *   getReservations -> total (reservation count)
 *
 * Usage: node enrich-api.mjs [--env stage|prod] [--cdp 9242]
 * Mints the token via the snap browser :9242 (auth-keeper); then pure Node HTTP.
 */
import { pinTab } from './cdp-tab.mjs';
import { readFileSync, writeFileSync, readdirSync } from 'node:fs';
import { join, resolve } from 'node:path';

const HERE = resolve(process.argv[1], '..');
const CATALOG = join(HERE, 'out', 'catalog');
const arg = (n, d) => { const i = process.argv.indexOf(`--${n}`); return i !== -1 && process.argv[i + 1] ? process.argv[i + 1] : d; };
const envFilter = arg('env', null);
const CDP = Number(arg('cdp', '9242'));

const HOST = { stage: 'https://api.cloudbeds-stage.com/api/v1.3', prod: 'https://api.cloudbeds.com/api/v1.3' };
// candidate properties to mint a per-env token from (first that yields a token wins)
const TOKEN_PROPS = {
  stage: ['us2.cloudbeds-stage.com/connect/37856677659072', 'hotels.cloudbeds-stage.com/connect/182008'],
  prod: ['hotels.cloudbeds.com/connect/192715', 'hotels.cloudbeds.com/connect/529', 'us2.cloudbeds.com/connect/3496910472351803'],
};

const load = (f) => JSON.parse(readFileSync(join(CATALOG, f), 'utf8'));
const save = (f, e) => writeFileSync(join(CATALOG, f), `${JSON.stringify(e, null, 2)}\n`);

async function mintToken(tab, env) {
  for (const p of TOKEN_PROPS[env]) {
    try {
      await tab.navigate(`https://${p}#/dashboard`);
      await tab.waitReady();
      const t = await tab.eval(`(function(){try{return typeof window.getAccessToken==='function'?window.getAccessToken():(window.mfd&&window.mfd.getAccessToken?window.mfd.getAccessToken():'');}catch(e){return '';}})()`, true);
      if (t && String(t).length > 40) return String(t);
    } catch { /* try next */ }
  }
  return null;
}

async function apiGet(host, ep, id, token) {
  // 12s timeout per attempt; on 429 back off + retry ONCE, then a rate-limited sentinel
  // (never parse the 429 body). 401 -> throw 'token-expired' for the caller to re-mint.
  for (let attempt = 0; attempt < 2; attempt++) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 12000);
    try {
      const r = await fetch(`${host}/${ep}?propertyID=${id}`, { headers: { Authorization: `Bearer ${token}` }, signal: ctrl.signal });
      if (r.status === 401) throw new Error('token-expired');
      if (r.status === 429 && attempt === 0) { clearTimeout(timer); await new Promise((s) => setTimeout(s, 2500)); continue; }
      if (r.status === 429) return { status: 429, j: null, err: 'rate-limited' };
      let j = null; try { j = await r.json(); } catch {}
      return { status: r.status, j };
    } catch (e) {
      if (e.message === 'token-expired') throw e;
      return { status: 0, j: null, err: e.name === 'AbortError' ? 'timeout' : e.message };
    } finally { clearTimeout(timer); }
  }
  return { status: 429, j: null, err: 'rate-limited' };
}

// re-mint the env token on a 401 and retry, for ANY endpoint. tokenRef.token is threaded so a
// re-mint carries to all later calls (else every subsequent property fails on the stale token).
async function apiGetRetry(host, ep, id, tokenRef, tab, env) {
  try { return await apiGet(host, ep, id, tokenRef.token); }
  catch (ex) {
    if (ex.message !== 'token-expired') throw ex;
    tokenRef.token = await mintToken(tab, env);
    return await apiGet(host, ep, id, tokenRef.token);
  }
}

const envs = envFilter ? [envFilter] : ['stage', 'prod'];
const tab = await pinTab({ port: CDP });
let ok = 0, fail = 0;
try {
  for (const env of envs) {
    const files = readdirSync(CATALOG).filter((f) => f.startsWith(`${env}-`) && f.endsWith('.json'));
    const props = files.map((f) => ({ f, e: load(f) })).filter((x) => /^\d+$/.test(x.e.id));
    if (!props.length) continue;
    process.stderr.write(`[${env}] minting token …\n`);
    const tokenRef = { token: await mintToken(tab, env) };
    if (!tokenRef.token) { process.stderr.write(`[${env}] could not mint token (no reachable property) — skipping ${props.length}\n`); continue; }
    process.stderr.write(`[${env}] token len=${tokenRef.token.length}; enriching ${props.length} via ${HOST[env]}\n`);
    for (const { f, e } of props) {
      try {
        const hd = await apiGetRetry(HOST[env], 'getHotelDetails', e.id, tokenRef, tab, env);
        const rt = await apiGetRetry(HOST[env], 'getRoomTypes', e.id, tokenRef, tab, env);
        const rv = await apiGetRetry(HOST[env], 'getReservations', e.id, tokenRef, tab, env);
        const d = hd?.j?.success ? hd.j.data : null;
        if (d) {
          if (d.propertyName) e.name = d.propertyName;
          if (d.propertyAddress?.propertyCountry) e.country = d.propertyAddress.propertyCountry;
          if (d.propertyCurrency?.currencyCode) e.currency = d.propertyCurrency.currencyCode;
          if (d.propertyPrimaryLanguage) e.lang = d.propertyPrimaryLanguage;
        }
        if (rt?.j?.success && Array.isArray(rt.j.data)) e.roomTypesCount = rt.j.data.length;
        const total = rv?.j?.total ?? rv?.j?.count ?? (Array.isArray(rv?.j?.data) ? null : null);
        if (Number.isFinite(+total)) e.reservations = { ...e.reservations, total: +total };
        const got = d || rt?.j?.success || Number.isFinite(+total);
        e.probe_status = got ? 'ok (api)' : `api:${hd?.status || rt?.status}`;
        e.probed_at = new Date().toISOString();
        save(f, e);
        if (got) { ok++; if (ok % 20 === 0) process.stderr.write(`  …${ok} enriched\n`); } else fail++;
      } catch (ex) { e.probe_status = `api:err ${String(ex.message).slice(0, 40)}`; save(f, e); fail++; }
    }
    process.stderr.write(`[${env}] done\n`);
  }
} finally { tab.close(); }
console.log(`API-enriched ok=${ok} fail=${fail}`);
