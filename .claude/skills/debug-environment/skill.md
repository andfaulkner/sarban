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
