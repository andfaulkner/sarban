---
name: debug-environment
description: Diagnose and fix local MFD development environment issues — page load errors, webpack/rspack build failures, module federation problems, and Docker container issues. Invoke when the user reports a broken page, overlay error, or dev environment problem.
tools:
  - Bash
  - Grep
  - Glob
  - Read
  - mcp__claude-in-chrome__tabs_context_mcp
  - mcp__claude-in-chrome__tabs_create_mcp
  - mcp__claude-in-chrome__navigate
  - mcp__claude-in-chrome__read_page
  - mcp__claude-in-chrome__read_console_messages
  - mcp__claude-in-chrome__read_network_requests
  - mcp__claude-in-chrome__javascript_tool
  - mcp__claude-in-chrome__get_page_text
---

# Fix MFD Development Environment

Diagnose and fix issues with the local MFD development environment (mfd-docker-frontend, MFE dev servers, module federation).

## Diagnosis Approach

1. **Open the page in Chrome** — navigate to the URL the user reports, read console errors and network requests.
2. **Identify the source** — determine if the error is from a local dev server (`*.cloudbeds-local.com`), the stage CDN (`cb-front-devbox.cloudbeds-dev.com`), or the backend.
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

## Browser Inspection (Chrome plugin)

```javascript
// Check which MFEs are loaded from local vs CDN
Array.from(document.querySelectorAll('script[src]'))
  .map(s => s.src)
  .filter(s => s.includes('remoteEntry') || s.includes('cloudbeds-local'))

// Check for local dev overrides
document.cookie.split(';').filter(c => c.includes('front_url') || c.includes('override'))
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

## Handling "Failed to load response data" for *.cloudbeds-local.com URLs

When a request to a `*.cloudbeds-local.com` URL fails with "Failed to load response data" or a network error (ERR_CONNECTION_REFUSED, ERR_NAME_NOT_RESOLVED, etc.):

1. **Extract the container name** from the URL using the table above (e.g., `mfd-root.cloudbeds-local.com` → container `mfd-root`)
2. **Check if any MFE containers are running**:
   ```bash
   docker ps --format '{{.Names}} {{.Status}}' | grep mfd
   ```
3. **If no MFE containers are running at all**, the frontend Docker environment is not started. Launch it:
   ```bash
   cd /Users/andrew.faulkner/projects/cloudbeds && ./cb launch-frontend
   ```
   After launch completes, inform the user that the frontend containers have been started and they should reload the page.
4. **If some containers are running but the specific one is not**, start just that container:
   ```bash
   cd /Users/andrew.faulkner/projects/cloudbeds/repos/mfd-docker-frontend && docker compose up -d <container-name>
   ```
   If the container is not in `docker-compose.yml`, the user needs to reconfigure: `cd repos/mfd-docker-frontend && ./setup.sh`
5. **If the container IS running but still failing**, check its logs for errors:
   ```bash
   docker logs <container-name> --tail 50 2>&1 | grep -E "error|Error|compiled"
   ```
   Then follow the standard diagnosis steps below.

## Known Issues and Fixes

### 1. Stale rspack/webpack cache after branch switch

**Symptoms:**
- Webpack error overlay showing `Module not found: Can't resolve './src/features/<FeatureName>'`
- The referenced file does NOT exist in the current webpack.config.ts exposes
- Container logs show `[webpack-dev-server] ERROR in container entry`
- The error persists after `docker restart`

**Root cause:** The MFE Docker container uses a bind-mount to the local repo directory. When a developer switches git branches (e.g., from a feature branch back to `main`), rspack's persistent cache in `node_modules/.cache` retains references to modules that existed on the previous branch. A simple container restart doesn't clear this cache — rspack reloads from it and tries to resolve the stale module paths.

**Example:** mfd-folio was on `feat/PAYM-16000-card-drawer` which added `CreditCardsDrawer` to webpack exposes. After switching to `main`, rspack cache still referenced `./src/features/CreditCardsDrawer`, causing:
```
ERROR in container entry
  × Module not found: Can't resolve './src/features/CreditCardsDrawer' in '/app'
```

**Fix:**
```bash
docker exec <container-name> sh -c 'rm -rf /app/node_modules/.cache'
docker restart <container-name>
```

**Verification:** Check container logs for `Rspack compiled successfully` and reload the page.

### 2. MFE loading from wrong source

**Symptoms:**
- Page loads but certain features are broken or missing
- Console shows errors from unexpected URLs

**Diagnosis:** Check `<script src>` tags in the browser:
- `*.cloudbeds-local.com` = local Docker dev server
- `cb-front-devbox.cloudbeds-dev.com/*/branches/dev/*` = dev CDN
- `cb-front-devbox.cloudbeds-dev.com/*/branches/main/*` = stage CDN

The `front_url` cookie controls which mfd-root is loaded. If set to a `cloudbeds-local.com` URL, the local Docker environment serves the shell and its configured remotes.

### 3. Container not running

**Symptoms:**
- Page hangs on loading
- Network tab shows failed requests to `*.cloudbeds-local.com`

**Fix:**
```bash
docker ps -a | grep <mfe-name>  # Check if container exists but stopped
docker start <container-name>    # Start it
# OR if it doesn't exist, use mfd-docker-frontend to bring it up
```

## Architecture Context

- MFE Docker containers run via `mfd-docker-frontend` using `docker compose`
- Each MFE container bind-mounts the local repo to `/app` and runs rspack/webpack-dev-server
- Traefik routes `*.cloudbeds-local.com` domains to the correct container ports
- The `front_url` cookie on `hotels.cloudbeds-stage.com` determines whether the local or CDN shell is used
- Container port mappings are defined in `repos/mfd-docker-frontend/.env.defaults`
