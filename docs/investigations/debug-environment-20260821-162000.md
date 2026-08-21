# Debug-environment investigation — 20260821-162000

**Invoked:** direct request — "Fix this property: https://hotels.cloudbeds-stage.com/connect/304740#/dashboard - it's not loading locally, it hangs on the loading screen"
**Failing URL:** https://hotels.cloudbeds-stage.com/connect/304740#/dashboard
**Timestamp:** 2026-08-21T16:20:00 (local)

## Symptom

- Property 304740 ("Hotel Dummy") hangs forever on the legacy "LOADING HOTEL DUMMY..." splash.
- No JS console errors, no dev-server overlay — the boot silently never completes.
- Reproduced in Chrome with the **stage CDN shell** (`cb-front.cloudbeds-stage.com/mfd-root/app.js`,
  stable manifest) — zero `*.cloudbeds-local.com` requests in the network log. The local dev
  environment is NOT in the loop for this failure.
- Control test: property 177070 loads fine in the same browser/session.

## Hypotheses tested

1. **Local MFE env broken (stale cache / stopped container)** — disproven for this symptom. All MFE
   containers up; the page didn't even use local remotes (no `front_url` override active).
2. **`POST /hotel/get_content` 404 blocks boot** — confirmed. The only non-2xx request during boot.
   `GlobalServiceSetup` (mfd-common) calls `useHotelDataQuery` → `/hotel/get_content`; the legacy
   controller (`Hotel_Controller_PropertySettingsTrait::get_content`) calls `show_404()` when
   `hotel_model->get_content()` returns no row.
3. **Which row is missing** — narrowed but not yet confirmed (needs DB). The query inner-joins:
   - `a_htl_property_content` with `lang = CURRENT_LANGUAGE`
   - `a_htl_property_policy` with `expired_on IS NULL`
   - `a_htl_property` (id) and `a_htl_property_profile` (account)
   `connect_data/304740` returns 200 (reads property + profile only), so those two exist. Missing
   row is in `a_htl_property_content` (per-language) and/or `a_htl_property_policy` (unexpired).

## Root cause (pending DB confirmation)

Property 304740 is `status: demo`, `hotel_demo_or_trial: true`, `demo_started_at: null`, named
"Hotel Dummy" — a dummy-pool property converted to demo. `Dummy_model::dropHotel` deletes ALL
`a_htl_property_content` and `a_htl_property_policy` rows for a property; a half-completed
drop/recreate leaves the property in exactly this state.

**Institutional precedent:** PS-2487 / CAB-2497 (April 2025) — nine dummy-pool→demo properties on
prod were missing `a_htl_property_content` rows for the user language; symptom was identical
(get_content 404, eternal loading screen; also HOTELS-14836 from 2016). Fix was an
`INSERT ... SELECT` copying an existing content row per property (executable SQL in CAB-2497).

## Fix plan (blocked on VPN — stage DB unreachable at time of investigation)

Diagnose on `mfd stage main` (`./cb`-workspace db-connect script):

```sql
SELECT lang, COUNT(*) FROM a_htl_property_content WHERE property_id=304740 GROUP BY lang;
SELECT id, expired_on FROM a_htl_property_policy WHERE property_id=304740 ORDER BY id DESC LIMIT 5;
```

Then repair (stage `iam_user` is read-write):
- **Content row missing:** `INSERT INTO a_htl_property_content (...) SELECT ...` copying the 'en'
  row from another lang of the same property if one exists; otherwise from a healthy donor demo
  property with `site_id`/`property_id`/`user_id` overridden to 304740's values (verify schema with
  `SHOW COLUMNS` first). CAB-2497 has the canonical column list.
- **Policy row missing:** insert a donor unexpired policy row with `property_id=304740`,
  `expired_on=NULL` — or use the app path `POST /hotel/update_reserva_terms` (authenticated,
  session-scoped to the property), which inserts a fresh policy row even when none exists.
- Also check for sibling broken properties (CAB-2497 pattern):
  `SELECT property_id FROM a_htl_property_content GROUP BY property_id HAVING SUM(lang='en')=0` scoped to recent dummy/demo properties.

**Verification:** reload https://hotels.cloudbeds-stage.com/connect/304740#/dashboard — get_content
must return 200 and the dashboard must render.

## Separate finding fixed along the way: mfd-remotes dev server crash-looping

`docker logs mfd-remotes` showed nodemon crash-looping with esbuild `TransformError`: "You installed
esbuild for another platform" — `@esbuild/darwin-arm64` present, container needs
`@esbuild/linux-arm64`. Cause: `npm install` had been run on the host macOS over the bind-mounted
repo, replacing the Linux platform binary. The container startup's `npm install` was a no-op
(lockfile satisfied) so it never restored the Linux binary (known npm behavior with
platform-specific optional deps, npm/cli#4828).

Gotchas hit during the fix:
- First in-container `npm install --force @esbuild/linux-arm64` produced a **0-byte binary**
  (verify with `ls -la .../bin/esbuild`!) → EPIPE "The service was stopped" crash. Clean reinstall
  after `npm cache clean --force` fixed it.
- npm prunes the "other" platform package on every real install: host installs remove linux-arm64,
  container installs remove darwin-arm64. Steady state now is linux-arm64 only, which is what the
  Docker dev server needs. If someone runs `npm install` in `repos/mfd-remotes` on the host again,
  the container will break again on next restart → re-run the fix.

**Verified:** `Listening at http://0.0.0.0:4480`;
`curl https://mfd-remotes.cloudbeds-local.com/remotes/dev/remote-entries.json` → HTTP/2 200.

## Useful techniques discovered

- A boot hang with NO console errors and NO overlay → look for a failed (4xx) boot-time XHR;
  `/hotel/get_content` 404 is the classic (HOTELS-14836, PS-2487).
- The extension blocks response bodies containing cookie-like data, but **status codes are always
  visible** — probing endpoints by status still discriminates.
- `connect_data` succeeding while `get_content` 404s cleanly splits the four joined tables into
  "exists" (property, profile) vs "suspect" (content, policy).
- Unblocked research surfaced the exact prior incident + CAB with executable repair SQL.
