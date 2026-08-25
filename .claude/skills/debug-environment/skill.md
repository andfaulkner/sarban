---
name: debug-environment
description: Diagnose and fix local MFD development environment issues — page load errors, webpack/rspack build failures, module federation problems, and Docker container issues. Invoke when the user reports a broken page, overlay error, or dev environment problem.
tools:
  - Bash
  - Grep
  - Glob
  - Read
---

# Fix MFD Development Environment

Diagnose and fix issues with the local MFD development environment (mfd-docker-frontend, MFE dev servers, module federation).

> **Maintainer note:** When editing this skill (or any skill/agent/command under `.claude/`), first invoke `/claude-expertise` to load the authoritative reference for SKILL.md frontmatter, file structure, and conventions. Do not rely on memory for frontmatter fields. See `.claude/rules/skill-creation.md`.

## Pivot Budget

**If an investigation path produces no progress within 3 steps, pivot autonomously.** Do not continue drilling on the same theory, and do not block waiting for user input. Instead:
1. Log what you tried and **classify the outcome**: either **disproven** (evidence contradicts the theory) or **inconclusive** (couldn't verify — e.g., command syntax failed, auth expired, tool error). This distinction matters.
2. **Synthesize what you learned** — every failed check teaches you something. Ask: "What did I learn from testing this theory that changes my understanding of the problem?" Use that to generate new hypotheses, not just re-rank the original list.
3. Rank all hypotheses (original + newly generated) by likelihood — inconclusive theories stay in the pool at reduced priority, disproven ones are eliminated
4. Pick the cheapest check for the top-ranked hypothesis and proceed immediately

### Avoiding the narrowing spiral

Do NOT rigidly loop over a shrinking list of initial theories. The investigation must evolve:

- **After each pivot**, ask: "Given what I now know, are there new root causes I hadn't considered?" Add them. The hypothesis list should grow and change, not just shrink.
- **After two full passes** over inconclusive theories with no new evidence, change your approach entirely — the problem may be in a layer you haven't examined (e.g., you've been checking code but the issue is data; you've been checking the frontend but the backend is returning bad responses; you've been checking the container but the host network is broken).
- **Never re-run the exact same failing action.** But iterating on an approach is fine — fixing the regex/flags/scope/syntax/arguments/etc and retrying is explicitly encouraged as meaningful iteration. The goal is to avoid mindlessly repeating identical actions, not to abandon a sound approach because the first attempt had a typo.
- If you find yourself repeatedly cycling over 2-3 remaining theories without making progress, **stop and write a one-paragraph reassessment**: what do you actually know, what have you actually ruled out, and what class of problem haven't you looked at yet? Then generate fresh theories from that reassessment.

A theory is not wrong just because a check failed to execute — distinguish "the evidence says no" from "I couldn't gather the evidence."

**Only stop to ask the user** when you've genuinely exhausted your ability to generate new hypotheses or need information you can't obtain yourself (credentials, reproduction steps only they know, etc.). If the user is present and provides input, treat it as a force multiplier — reprioritize based on their hint — but never require it to continue.

This applies especially to browser automation (hitting login walls, CORS errors) and broad grep searches that return no matches. Prefer direct code inspection and container log analysis over browser reproduction when the latter is friction-heavy.

## Diagnosis Approach

1. **Open the page in Chrome** — navigate to the URL the user reports, read console errors and network requests.
2. **Identify the source** — determine if the error is from a local dev server (`*.cloudbeds-local.com`), the stage CDN (`cb-front-development.cloudbeds-stage.com`), or the backend.
3. **Check which MFEs are running locally** — inspect `<script src>` tags to see which remoteEntry.js files load from `*.cloudbeds-local.com` vs CDN.
4. **Inspect Docker containers** — `docker ps -a | grep mfd`, check container logs, inspect mounts and branches.
5. **Check local repo state** — verify branch, uncommitted changes, and webpack/rspack config.

## Key Commands

```bash
# List all running MFE containers
docker ps -a --format '{{.Names}} {{.Status}}' | grep mfd

# Check container logs for errors
docker logs <container-name> --tail 50 2>&1 | grep -E "error|Error|compiled"

# Check what branch a container is serving (bind-mount)
docker inspect <container-name> --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{"\n"}}{{end}}'
# Then check the branch of the mounted source directory

# Restart a container
docker restart <container-name>

# Clear rspack/webpack cache and restart
docker exec <container-name> sh -c 'rm -rf /app/node_modules/.cache'
docker restart <container-name>
```

## Browser Inspection (PinchTab)

Use PinchTab CLI for browser inspection. It uses accessibility-tree snapshots
instead of screenshots, keeping token usage ~12x lower than screenshot-based tools.

```bash
# Navigate to the failing page
pinchtab nav "https://hotels.cloudbeds-stage.com/connect/177070#/dashboard"

# Read the page accessibility tree (interactive elements only, capped)
pinchtab snap --interactive --max-tokens 2000

# Check which MFEs are loaded from local vs CDN
pinchtab eval 'JSON.stringify(Array.from(document.querySelectorAll("script[src]")).map(s=>s.src).filter(s=>s.includes("remoteEntry")||s.includes("cloudbeds-local")))'

# Check for local dev overrides
pinchtab eval 'document.cookie.split(";").filter(c=>c.includes("front_url")||c.includes("override")).join("\\n")'

# Read console errors (filter with grep)
pinchtab console 2>&1 | grep -i error

# Check network requests
pinchtab network 2>&1 | grep -E "4[0-9]{2}|5[0-9]{2}"
```

## Frontend Container URL Mapping

Each MFE container serves content at a `*.cloudbeds-local.com` URL via Traefik. Use this table to identify which container is responsible for a failing URL.

| URL | Container | Port |
|-----|-----------|------|
| `https://mfd-remotes.cloudbeds-local.com` | mfd-remotes | 4480 |
| `https://mfd-root.cloudbeds-local.com` | mfd-root | 9081 |
| `https://mfd-common.cloudbeds-local.com` | mfd-common | 9082 |
| `https://mfd-common-externals.cloudbeds-local.com` | mfd-common-externals | 9111 |
| `https://mfd-common-permissions.cloudbeds-local.com` | mfd-common-permissions | 9112 |
| `https://mfd-common-libs.cloudbeds-local.com` | mfd-common-libs | 9113 |
| `https://mfd-core.cloudbeds-local.com` | mfd-core | 9900 |
| `https://mfd-nextgen-components.cloudbeds-local.com` | mfd-nextgen-components | 6006 |
| `https://mfd-modules.cloudbeds-local.com` | mfd-modules | 9083 |
| `https://mfd-translations.cloudbeds-local.com` | mfd-translations | 9084 |
| `https://mfd-government.cloudbeds-local.com` | mfd-government | 9085 |
| `https://mfd-amplify.cloudbeds-local.com` | mfd-amplify | 9086 |
| `https://mfd-accounting.cloudbeds-local.com` | mfd-accounting | 9087 |
| `https://mfd-visualizations.cloudbeds-local.com` | mfd-visualizations | 9088 |
| `https://mfd-pulse.cloudbeds-local.com` | mfd-pulse | 9089 |
| `https://mfd-heads-and-beds.cloudbeds-local.com` | mfd-heads-and-beds | 9090 |
| `https://mfd-distribution.cloudbeds-local.com` | mfd-distribution | 9091 |
| `https://mfd-payments.cloudbeds-local.com` | mfd-payments | 9092 |
| `https://mfd-rate-plans.cloudbeds-local.com` | mfd-rate-plans | 9093 |
| `https://mfd-manage.cloudbeds-local.com` | mfd-manage | 9094 |
| `https://mfd-folio.cloudbeds-local.com` | mfd-folio | 9095 |
| `https://mfd-housekeeping.cloudbeds-local.com` | mfd-housekeeping | 9096 |
| `https://mfd-integrations.cloudbeds-local.com` | mfd-integrations | 9098 |
| `https://mfd-insights.cloudbeds-local.com` | mfd-insights | 9099 |
| `https://mfd-guest-experience.cloudbeds-local.com` | mfd-guest-experience | 9100 |
| `https://mfd-group-housing.cloudbeds-local.com` | mfd-group-housing | 9101 |
| `https://mfd-easy-onboarding.cloudbeds-local.com` | mfd-easy-onboarding | 9102 |
| `https://mfd-calendar.cloudbeds-local.com` | mfd-calendar | 9103 |
| `https://mfd-av-matrix.cloudbeds-local.com` | mfd-av-matrix | 9114 |
| `https://mfd-booking-engine.cloudbeds-local.com` | mfd-booking-engine | 9115 |

## Browser cannot connect to a `*.cloudbeds-local.com` URL

**This applies to ANY `*.cloudbeds-local.com` host** — `mfd-root`, `mfd-folio`, `mfd-common`, `hotels.cloudbeds-local.com`, etc. The symptom is the browser reporting `ERR_CONNECTION_REFUSED`, `ERR_NAME_NOT_RESOLVED`, `ERR_EMPTY_RESPONSE`, "Failed to load response data", or a hang on a request to a local dev host. Do NOT assume the specific container in the URL is at fault — most causes are shared infrastructure (Traefik, DNS, the `front_url` cookie, browser protocol handling).

### Why the URL is being requested at all

A page on `hotels.cloudbeds-stage.com` (or any stage/dev env) loads `*.cloudbeds-local.com` URLs only when one of these is set in the browser:

- **`front_url` cookie** pointing to `https://mfd-root.cloudbeds-local.com/app.js` (or similar). This is the primary override — it tells accessa/MFD to load the shell from local instead of the CDN.
- **`us2_front_url` cookie** for `us2.cloudbeds-stage.com`.
- `sessionStorage.devRemotes` values that reference local hosts.

If the user does NOT intend to run MFEs locally, the fix is to clear these (see Issue 6 below). If they DO intend to, work through the diagnosis.

### Diagnostic sequence (run in this order)

The key move is to isolate **container vs network vs browser**. `curl` from the same machine bypasses browser-specific behavior; if it works and the browser doesn't, the problem is in the browser layer (protocol, cookie, proxy).

1. **Identify the failing host** from the network tab (e.g. `mfd-root.cloudbeds-local.com`). Map it to a container using the URL table above.
2. **Check container state**:
   ```bash
   docker ps --format '{{.Names}} {{.Status}}' | grep mfd
   ```
   - No containers running at all → jump to **Issue 1** (env not started).
   - Target container missing/stopped → jump to **Issue 2**.
   - Target container running → continue.
3. **Test the URL with curl from the host machine**:
   ```bash
   curl -skI https://<host>.cloudbeds-local.com/ | head -5
   ```
   - `HTTP/2 200` (or any 2xx/3xx): container, Traefik, DNS, TLS are all fine. Problem is **browser-layer** → Issue 5, 6, or 7.
   - `Could not resolve host`: DNS problem → Issue 4.
   - Connection refused / timeout: Traefik or network problem → Issue 3.
4. **Check Traefik**:
   ```bash
   docker ps --format '{{.Names}} {{.Status}}' | grep traefik
   docker exec mfd-traefik-1 ping -c 1 <container-name>
   ```
   If Traefik isn't running or can't reach the container → Issue 3.
5. **Check container logs** (only after confirming container is up and Traefik routes to it):
   ```bash
   docker logs <container-name> --tail 50 2>&1 | grep -Ei "error|compiled|listening"
   ```
   → Issues 8/9 (build failures, stale cache).

## Quick Reference: Known Frontend Errors

**Before diving into the full diagnosis flow, read `known-frontend-errors.md` in this skill's directory.** It's a scannable symptom → cause → fix table covering the most common issues. If the symptom matches, apply the fix directly — no need to run the full diagnostic sequence.

## Known Issues and Fixes

### 1. Frontend Docker env not started

**Symptoms:** `docker ps | grep mfd` returns nothing. Every `*.cloudbeds-local.com` URL fails.

**Fix:**
```bash
cd /Users/andrew.faulkner/projects/cloudbeds && ./cb launch-frontend
```
Inform the user the containers have been started and to reload the page.

### 2. Specific container missing or stopped

**Symptoms:** Some containers running, but the one for the failing host is not in `docker ps`.

**Fix:**
```bash
cd /Users/andrew.faulkner/projects/cloudbeds/repos/mfd-docker-frontend
docker compose up -d <container-name>
```
If the container isn't in `docker-compose.yml`, the user needs to reselect it: `cd repos/mfd-docker-frontend && ./mfe setup`.

### 3. Traefik not routing (504 or ERR_CONNECTION_REFUSED despite running container)

**Symptoms:** Container is up, but `curl https://<host>.cloudbeds-local.com/` times out, returns 504, or is refused. `curl` directly against the container port (e.g. `localhost:9081`) works.

**Root cause:** Traefik is down, not connected to the `traefik` docker network, or the container is not labeled/joined to that network.

**Diagnosis:**
```bash
docker ps | grep traefik                                          # Traefik running?
docker network inspect traefik --format '{{range .Containers}}{{.Name}} {{end}}'
docker exec mfd-traefik-1 ping -c 1 <container-name>              # Can Traefik reach it?
docker logs mfd-traefik-1 --tail 50 | grep -i error
```

**Fix:**
```bash
docker network create traefik 2>/dev/null || true
docker network connect traefik <container-name>
docker restart mfd-traefik-1
```

Reference: `repos/mfd-docker-frontend/docs/traefik.md`.

### 4. DNS not resolving `*.cloudbeds-local.com`

**Symptoms:** `curl` reports "Could not resolve host". `nslookup <host>.cloudbeds-local.com` returns SERVFAIL/REFUSED or nothing.

**Expected:** `*.cloudbeds-local.com` should resolve to `127.0.0.1` (handled by a public wildcard DNS record — no `/etc/hosts` entry needed). This is what replaced the old `acessa.loc` setup in Feb 2024.

**Root cause:** Usually the user's router / ISP DNS is caching or blocking `.com` names that resolve to `127.0.0.1` (rebind protection), or they're on a VPN/DNS that intercepts.

**Fix:**
```bash
# Test against a public DNS resolver
dig @1.1.1.1 mfd-root.cloudbeds-local.com +short   # should return 127.0.0.1

# If that works but the system resolver doesn't, change macOS DNS to 1.1.1.1 / 8.8.8.8
# Or as a fallback, add to /etc/hosts:
#   127.0.0.1 mfd-root.cloudbeds-local.com mfd-common.cloudbeds-local.com ...
```

### 5. Browser uses HTTP, not HTTPS (Chrome-specific `ERR_CONNECTION_REFUSED`)

**Symptoms:** `curl` over HTTPS from the host works. Chrome/Edge show `ERR_CONNECTION_REFUSED`. Firefox works.

**Root cause:** Chromium hides the URL protocol and sometimes attempts `http://` first. Traefik only exposes HTTPS cleanly; HTTP may be refused in some setups. The `front_url` cookie may also have been set to an `http://` URL.

**Fix:**
- Verify the `front_url` cookie starts with `https://`:
  ```javascript
  document.cookie.split(';').find(c => c.includes('front_url'))
  ```
- If it's `http://`, reset it:
  ```javascript
  document.cookie = 'front_url=https://mfd-root.cloudbeds-local.com/app.js; domain=.cloudbeds-stage.com; path=/'
  ```
- Explicitly type `https://` when hitting `*.cloudbeds-local.com` in the address bar.

### 6. Stale `front_url` cookie pointing to local while local isn't running

**Symptoms:** User is not intentionally running locally, but the page keeps requesting `*.cloudbeds-local.com` and failing. Or: the user switched away from local work days ago and forgot the cookie.

**Diagnosis:** In the browser console on `hotels.cloudbeds-stage.com`:
```javascript
document.cookie.split(';').filter(c => /front_url|us2_front_url|devRemotes/.test(c))
```

**Fix (back to CDN):**
```javascript
// Clear the override cookie
document.cookie = 'front_url=; expires=Thu, 01 Jan 1970 00:00:00 GMT; domain=.cloudbeds-stage.com; path=/'
document.cookie = 'us2_front_url=; expires=Thu, 01 Jan 1970 00:00:00 GMT; domain=.cloudbeds-stage.com; path=/'
sessionStorage.removeItem('devRemotes')
location.reload()
```

**Fix (point to local):**
```javascript
document.cookie = 'front_url=https://mfd-root.cloudbeds-local.com/app.js; domain=.cloudbeds-stage.com; path=/'
```

For `us2.cloudbeds-stage.com`, use the `us2_front_url` cookie instead.

### 7. Proxy / corporate network interference

**Symptoms:** `curl` works, Chrome works on some networks but `ERR_CONNECTION_REFUSED` on others. Only chromium-family browsers affected.

**Root cause:** A system or browser proxy (corporate, Cloudflare WARP, VPN auto-proxy) is intercepting `.com` domains and refusing `127.0.0.1` targets.

**Fix:**
- Check System Settings → Network → Proxies; disable auto-detect while debugging.
- Disable VPN/WARP temporarily; if that fixes it, add `*.cloudbeds-local.com` to the proxy/VPN bypass list.

### 8. Stale rspack/webpack cache after branch switch or merge

**Symptoms:**
- Webpack error overlay showing `Module not found: Can't resolve './src/features/<FeatureName>'`
- The referenced file does NOT exist in the current webpack.config.ts exposes
- Container logs show `[webpack-dev-server] ERROR in container entry`
- The error persists after `docker restart`
- Variant: rspack hints "Found module './src/features/X/shared.ts'. However, it's not possible to request this module without the extension" — this means the cache references a file that was **renamed** (e.g. `shared.ts` → `exposes.ts`), not just removed

**Root cause:** The MFE Docker container uses a bind-mount to the local repo directory. When a developer switches git branches, merges `main`/`dev` into a feature branch, or pulls changes that rename or remove files referenced in webpack's `exposes`, rspack's persistent cache in `node_modules/.cache` retains references to the old module paths. A simple container restart doesn't clear this cache — rspack reloads from it and tries to resolve the stale paths.

**Common triggers:**
- Switching branches (e.g. feature branch → `main`)
- Merging `main`/`dev` into a feature branch when upstream renamed exposed entry points
- Pulling changes from a long-running container (up for days) while the repo evolves

**Example 1 (removed expose):** mfd-folio was on `feat/PAYM-16000-card-drawer` which added `CreditCardsDrawer` to webpack exposes. After switching to `main`, rspack cache still referenced `./src/features/CreditCardsDrawer`, causing:
```
ERROR in container entry
  × Module not found: Can't resolve './src/features/CreditCardsDrawer' in '/app'
```

**Example 2 (renamed file via merge):** mfd-folio merged `main` which included commit `59a1f47d` renaming `shared.ts` → `exposes.ts` in FolioTab and FolioActions. The webpack config was updated to reference `exposes`, but the 6-day-old rspack cache still tried to resolve the old `shared` paths:
```
ERROR in container entry
  × Module not found: Can't resolve './src/features/FolioTab/shared' in '/app'
  help: Found module './src/features/FolioTab/shared.ts'. However, it's not possible ...
```

**Fix:**
```bash
docker exec <container-name> sh -c 'rm -rf /app/node_modules/.cache'
docker restart <container-name>
```

**Automated:** `./cb fix-environment` checks all running containers for "Module not found" errors and offers to clear the cache.

**Verification:** Check container logs for `Rspack compiled successfully` and reload the page.

### 9. MFE loading from wrong source

**Symptoms:**
- Page loads but certain features are broken or missing
- Console shows errors from unexpected URLs

**Diagnosis:** Check `<script src>` tags in the browser:
- `*.cloudbeds-local.com` = local Docker dev server
- `cb-front-development.cloudbeds-stage.com/*/branches/dev/*` = dev CDN
- `cb-front-development.cloudbeds-stage.com/*/branches/main/*` = stage CDN

The `front_url` cookie controls which mfd-root is loaded. If set to a `cloudbeds-local.com` URL, the local Docker environment serves the shell and its configured remotes.

### 10. Module federation import fails because a dependency repo is on a stale feature branch

**Symptoms:**
- React error boundary shows "Uncaught runtime errors: Script error." when opening a specific drawer/component
- Console shows the error occurred in a specific component (e.g. `<AddPaymentForm>`) but the actual error message is hidden behind "Script error." due to cross-origin restrictions between `*.cloudbeds-local.com` hosts
- The crash is reproducible — the same component always fails
- No failing network requests (the issue is a missing JS export, not an API failure)

**Root cause:** Two or more MFE repos are running locally on different feature branches. One repo (the consumer, e.g. `mfd-folio`) imports a function/type from another repo (the dependency, e.g. `mfd-common`) via module federation. The dependency repo is on a feature branch that diverged from `dev` before the export was added, so the import resolves to `undefined` and the consuming component crashes at runtime.

**Example:** `mfd-folio` on `feat/PAYM-15999-authorization-widget` imports `getSourceKindForInventoryObjectType` from `mfdCommon/Models`. `mfd-common` is on `feat/PAYM-16147-vcc-manual-import` which branched before that function was added to dev. The `AddPaymentForm` component crashes because the import is `undefined`.

**Diagnosis:**
1. From the React error boundary stack trace, identify the crashing component and which MFE serves it (look at the `*.cloudbeds-local.com` hostname in the stack trace URLs).
2. **Unmask the real error** — cross-origin `*.cloudbeds-local.com` scripts only show "Script error." in the host page's error handler. To see the actual message, temporarily wrap the crashing component's function body in a try-catch that renders the error as a visible DOM element:
   ```tsx
   export function CrashingComponent(props) {
     try {
       // ... original component body ...
     } catch (err: unknown) {
       const msg = err instanceof Error ? `${err.message}\n${err.stack}` : String(err);
       return <div style={{ color: 'red', padding: 16, whiteSpace: 'pre-wrap', fontFamily: 'monospace', fontSize: 12 }}>
         {'DEBUG crash:\n' + msg}
       </div>;
     }
   }
   ```
   This bypasses CORS masking because the error is caught at the source origin before it propagates to `window.onerror`. The red text renders inside the drawer/panel where the component would have appeared.
3. Find the component source in the local repo and look for imports from other federated modules (`mfdCommon/*`, `mfdCore/*`, etc.).
4. Check whether the dependency repo has those exports:
   ```bash
   # Check what branch the dependency repo is on
   cd repos/<dependency-repo> && git branch --show-current

   # Search for the imported symbol
   grep -rn "<function-name>" repos/<dependency-repo>/src/ --include="*.ts" --include="*.tsx"

   # If not found, check if it exists on dev
   git log --oneline --remotes -S "<function-name>" | head -5
   ```
5. If the function exists on `dev` but not on the current branch, the branch is stale.

**Fix (option A — update the dependency repo):**
```bash
cd repos/<dependency-repo>
git stash --include-untracked          # Save uncommitted work
git checkout dev && git pull            # Update dev
git checkout <feature-branch>           # Switch back
git merge dev                           # Bring in missing exports
git stash pop                           # Restore uncommitted work
```

**Fix (option B — inline the function locally):**
When the missing import is a simple utility (e.g. a Record lookup or enum mapping), replicate it in the consuming repo instead of depending on the federated remote. This avoids coupling to the dependency repo's branch state and is often the better long-term fix. Example: replace `import { getSourceKindForInventoryObjectType } from 'mfdCommon/Models'` with a local constant that maps `InventoryObjectType` → `SourceKind` using enums that ARE available via federation.

**Verification:** Reload the page and re-trigger the action that caused the crash. The component should render without errors. Remove any temporary try-catch debug wrappers.

**Prevention:** When running multiple MFE repos locally on feature branches, keep shared dependency repos (especially `mfd-common`) up to date with `dev` by periodically merging.

## Candidate Issues (unverified, pending review)

When invoked via `./cb fix-environment`, this skill appends newly-discovered root causes to this section after verifying a fix worked. These are NOT yet canonical — they're awaiting human review and promotion into the numbered "Known Issues" list above.

Reviewers: when promoting a candidate, renumber it into the canonical list, update the drift-guard test if it deserves script automation, and delete the candidate entry. Prune stale or duplicate candidates at review time.

### C1. Published npm package version not propagating to browser (version baked at build time)

**Symptoms:**
- You published a new version of an `@cloudbeds/*` npm package (e.g. `@cloudbeds/payment-tokenization`)
- Ran `npm install` in the consuming repo (e.g. `mfd-common`) and confirmed the new version in `node_modules/`
- Restarted the Docker container
- But the browser console still shows the OLD version string (e.g. `Build version: 3.5.1` instead of `3.6.0-vcc.1`)

**Root cause (version baked at webpack build time):**

Some packages embed their version string into the compiled bundle at build time. The webpack/rspack build reads the version from the **source** `package.json` (e.g. `packages/payment-tokenization/package.json` in the monorepo), NOT from `dist/package.json`. If you bump the version in `dist/package.json` AFTER building, the bundle still contains the old version.

**Additionally:** npm publish is immutable. Once you publish `1.2.3`, you cannot overwrite it. If you published a version with the wrong build baked in, you get `E409 Conflict` trying to republish. The only fix is to bump to a new version (e.g. `1.2.4`) and republish.

**Fix (correct publish sequence for packages with baked versions):**
1. Bump the version in the **source** `package.json` (NOT `dist/package.json`)
2. Build the package (`npm run build:<package>`)
3. Verify the correct version is in the built output: `grep -o '<version-pattern>' dist/index.js`
4. Publish from `dist/`: `cd dist && npm publish --tag <tag>`
5. Install in the consuming repo: `npm install @cloudbeds/<package>@<version> --save-exact`
6. Restart the Docker container: `docker restart <container-name>`
7. Hard refresh the browser (`Cmd+Shift+R`) and verify the version in the console

**Diagnosis:**
```bash
# Check what version is baked into the built bundle
grep -o '<version-pattern>' packages/<package>/dist/index.js

# Check what version is installed in the consuming repo
grep '"version"' repos/<consuming-repo>/node_modules/@cloudbeds/<package>/package.json

# Check what version the consuming repo's package.json requests
grep '<package>' repos/<consuming-repo>/package.json
```

**Key insight:** `@cloudbeds/payment-tokenization` is NOT a Module Federation shared dependency — it's bundled directly into `mfd-common` as a lazy chunk via `CardTokenizationComponentLoader` (`import('@cloudbeds/payment-tokenization')`). Updating the version in `mfd-common/package.json` and restarting the container is what picks up the new version. This also applies to any other `@cloudbeds/*` package that is directly imported rather than shared via federation.

**Discovery:** PAYM-16147, April 2026. First publish of `@cloudbeds/payment-tokenization@3.6.0-vcc.0` had `3.5.1` baked into `dist/index.js` because the version was bumped in dist after building. E409 on republish forced a bump to `3.6.0-vcc.1`.

### C2. Property hangs on "LOADING ..." splash with no console errors — `/hotel/get_content` 404 (backend data, not local env)

**Symptoms:**
- One specific property hangs forever on the legacy "LOADING <HOTEL NAME>..." splash; other properties load fine in the same browser
- No JS console errors, no dev-server overlay — boot silently never completes
- Network tab shows `POST /hotel/get_content` → **404**; everything else 2xx
- Reproduces even with the stage CDN shell (no `front_url` override) — the local dev environment is not the cause

**Root cause:** The legacy controller `get_content` calls `show_404()` when its 4-table inner join returns no row. The join requires: `a_htl_property_content` row with `lang = CURRENT_LANGUAGE`, `a_htl_property_policy` row with `expired_on IS NULL`, plus `a_htl_property` and `a_htl_property_profile` rows. Dummy-pool properties converted to demo (name "Hotel Dummy", `status: demo`) can lose content/policy rows via `Dummy_model::dropHotel`. Known prior incident: PS-2487 / CAB-2497 (April 2025), also HOTELS-14836.

**Diagnosis:** `connect_data/<id>` 200 but `hotel/get_content` 404 → property/profile rows exist, content and/or policy row missing. Confirm on the stage DB (`/cb:db-connect`, needs VPN):
```sql
SELECT lang, COUNT(*) FROM a_htl_property_content WHERE property_id=<id> GROUP BY lang;
SELECT id, expired_on FROM a_htl_property_policy WHERE property_id=<id> ORDER BY id DESC LIMIT 5;
```

**Fix:** `INSERT ... SELECT` the missing row(s) per CAB-2497's pattern (copy another lang row of the same property, or a donor demo property's row with identifiers overridden). For a missing policy row, `POST /hotel/update_reserva_terms` via an authenticated session also inserts a fresh row through the app.

**Discovery:** 2026-08-21, property 304740 stage. Full details: `docs/investigations/debug-environment-20260821-162000.md`.

### C3. mfd-remotes container crash-looping: esbuild platform mismatch after host-side `npm install`

**Symptoms:**
- `docker logs mfd-remotes` shows nodemon crash loop with `TransformError`: "You installed esbuild for another platform" — `@esbuild/darwin-arm64` present but `@esbuild/linux-arm64` needed
- `https://mfd-remotes.cloudbeds-local.com/remotes/dev/remote-entries.json` returns 502/404

**Root cause:** `npm install` was run on the host macOS over the bind-mounted repo, replacing the Linux esbuild platform binary with the darwin one. The container startup's `npm install` is a no-op when the lockfile is satisfied, so it never restores the Linux binary (npm/cli#4828).

**Fix:**
```bash
docker exec mfd-remotes sh -c 'rm -rf node_modules/@esbuild/linux-arm64 && npm cache clean --force; npm install --no-save --force @esbuild/linux-arm64@<esbuild version>'
# VERIFY the binary is non-empty — a 0-byte binary causes an EPIPE "service was stopped" crash:
docker exec mfd-remotes ls -la node_modules/@esbuild/linux-arm64/bin/esbuild
docker restart mfd-remotes
```
Verify: logs show `Listening at http://0.0.0.0:4480` and the remote-entries.json URL returns 200. Note: any future host-side `npm install` in `repos/mfd-remotes` re-breaks this (npm prunes the other platform's package on every real install).

**Discovery:** 2026-08-21. Full details: `docs/investigations/debug-environment-20260821-162000.md`.

## Mining Prior Investigations

Before starting Phase 2 diagnosis, check `docs/investigations/debug-environment-*.md` for similar past failures — especially if the Phase 1 report signature matches. The investigation log format is consistent: each file records the invocation, failing URL, Phase 1 report, hypotheses tested, commands run, root cause, and applied fix. Quick scan:

```bash
ls -t docs/investigations/debug-environment-*.md | head -10
grep -l "$FAILING_URL\|<symptom keyword>" docs/investigations/debug-environment-*.md
```

If a past investigation identified the same root cause, apply that fix first and note the match in the new investigation log.

## Architecture Context

- MFE Docker containers run via `mfd-docker-frontend` using `docker compose`
- Each MFE container bind-mounts the local repo to `/app` and runs rspack/webpack-dev-server
- Traefik routes `*.cloudbeds-local.com` domains to the correct container ports
- The `front_url` cookie on `hotels.cloudbeds-stage.com` determines whether the local or CDN shell is used
- Container port mappings are defined in `repos/mfd-docker-frontend/.env.defaults`
