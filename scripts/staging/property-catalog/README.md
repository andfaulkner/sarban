# Cloudbeds test-property catalog

Keeps a single, queryable catalog of Cloudbeds **stage + prod** test properties (id, env, cluster,
name, multiprop info (isMultiProp / multiPropTitle / multiPropOrgId), country/currency, # room types,
# reservations, enabled settings/features, tags, payments, description) so we always pick the right
property to test on.

## Pipeline (run on demand or by cron)

```
./refresh.sh static     # re-fetch Confluence + re-merge bookmarks/CSV -> out/   (Jira token only)
./refresh.sh enrich     # metadata enrichment, DB-first (+ browser fallback)     (VPN + AWS SSO)
./refresh.sh render     # regenerate the skill md snapshot from out/             (no auth)
./refresh.sh publish    # push out/ -> automation-hub hub/properties branch      (gh auth)
./refresh.sh all        # static -> enrich -> render
```

## Data-source priority (hard rule)

1. **DB lookup** — primary. Bulk SQL against stage `acessa` (room types, reservation counts,
   name/country/currency, settings) via the `cloudbeds-db-ops` direct mysql flow
   (`AWS_PROFILE=cb-stage` → `generate-db-auth-token` → `mysql --ssl-ca`). Tags via the
   attribute-tagging DB / `feature.ngu.*`. (Do NOT use the `cb:db-connect` plugin script — it hangs
   on its VPN/SSO pre-flight in non-TTY.)
2. **Public / internal API** — `api.cloudbeds.com` where per-property creds exist; the session-auth
   `/connect/*` JSON endpoints (e.g. `get_reservations`) as an API fallback.
3. **Browser / BET globals** — LAST resort only, for fields nothing else exposes
   (`probe-property.mjs` + `cdp-tab.mjs`; pinned-tab CDP, deterministic).

## Files

| file | role |
|---|---|
| `build-catalog.mjs` | merge bookmarks + Confluence + CSV + inventory -> `out/index.json` + `out/catalog/<env>-<id>.json` |
| `enrich-db.mjs` | **(next)** DB-first metadata enrichment (bulk SQL per shard) |
| `probe-property.mjs` + `cdp-tab.mjs` | browser/BET fallback (last resort) |
| `render-skill-md.mjs` | generate the greppable skill md snapshot |
| `publish-hub.mjs` | **(next)** write `out/` to the `hub/properties` branch via GitHub API |
| `refresh.sh` | orchestrator |

Canonical store = automation-hub `hub/properties` branch (JSON), read by the automation-hub
Properties UI + the skill. `out/` is the local staging copy.

## Cron (later)

`static` + `render` are cron-safe today (only need `$JIRA_TOKEN` + `gh`). Example weekly:

```cron
0 6 * * 1  cd /path/to/ai-workspace/scripts/staging/property-catalog && ./refresh.sh static && ./refresh.sh render && ./refresh.sh publish >> ~/.cache/property-catalog-refresh.log 2>&1
```

**`enrich` is NOT pure-cron-safe yet:** the DB path needs VPN + an AWS SSO session, and SSO tokens
expire (interactive re-login). Until a long-lived service-account / API-key path is provisioned,
run `enrich` on demand with a fresh SSO session (or set `ALLOW_NONINTERACTIVE_ENRICH=1` only on a
host where VPN is up and the SSO token is valid). `static`/`render`/`publish` can still run on a
schedule to keep the source-derived fields (ids, names, descriptions, payments) fresh.

The `bookmarks` export is manual (browser → export bookmarks). Point `BOOKMARKS=` at the latest
export; the merge uses whatever is there and warns if absent.
