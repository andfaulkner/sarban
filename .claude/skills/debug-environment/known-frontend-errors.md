# Known Frontend Errors — Quick Reference

Scannable lookup table for recurring MFD frontend symptoms. Each entry has: symptom pattern, likely cause, and fix command. For full diagnosis steps and context, see the main SKILL.md.

## Stale build / cache

| Symptom | Cause | Fix |
|---------|-------|-----|
| `Module not found: Can't resolve './src/features/<X>'` in container logs | rspack cache references files from a previous branch | `docker exec <container> sh -c 'rm -rf /app/node_modules/.cache' && docker restart <container>` |
| Error persists after `docker restart` | Restart doesn't clear rspack persistent cache | Same as above — must delete `.cache` explicitly |
| `Found module './src/features/X/shared.ts'. However, it's not possible to request this module without the extension` | File was renamed (e.g. `shared.ts` → `exposes.ts`) but cache still references old name | Same cache clear + restart |
| Browser shows old npm package version after `npm install` + restart | Version string baked at build time from source `package.json`, not `dist/` | Bump version in **source** package.json, rebuild, republish, reinstall, restart container |

**Common triggers:** branch switch, merging main/dev, long-running container (days) while repo evolves.

## Module federation

| Symptom | Cause | Fix |
|---------|-------|-----|
| React error boundary: "Script error." on a specific component | Cross-origin CORS masking hides the real error from a `*.cloudbeds-local.com` remote | Wrap component in try-catch to unmask (see SKILL.md Issue 10) |
| Component crashes with undefined import from `mfdCommon/*` | Dependency repo (e.g. mfd-common) is on a stale feature branch missing the export | `cd repos/<dep> && git checkout dev && git pull && git checkout <branch> && git merge dev` |
| Page loads but features are broken/missing, no network errors | MFE loading from wrong source (local vs CDN mismatch) | Check `<script src>` tags; verify `front_url` cookie matches intent |

## Container / network

| Symptom | Cause | Fix |
|---------|-------|-----|
| All `*.cloudbeds-local.com` URLs fail | Frontend Docker env not started | `./cb launch-frontend` |
| One specific `*.cloudbeds-local.com` URL fails, others work | That container is stopped or missing | `docker compose up -d <container>` in mfd-docker-frontend |
| Container is running but `curl` times out / returns 504 | Traefik not routing — container not on traefik network | `docker network connect traefik <container> && docker restart mfd-traefik-1` |
| `Could not resolve host` for `*.cloudbeds-local.com` | DNS rebind protection blocking 127.0.0.1 resolution | Test with `dig @1.1.1.1`; switch DNS to 1.1.1.1/8.8.8.8 |

## Browser-specific

| Symptom | Cause | Fix |
|---------|-------|-----|
| Chrome shows `ERR_CONNECTION_REFUSED`, curl works, Firefox works | Chromium using HTTP instead of HTTPS | Verify `front_url` cookie starts with `https://`; type `https://` explicitly |
| Page requests `*.cloudbeds-local.com` but user isn't running locally | Stale `front_url` cookie left from a previous session | Clear cookie: `document.cookie = 'front_url=; expires=Thu, 01 Jan 1970 00:00:00 GMT; domain=.cloudbeds-stage.com; path=/'` |
| Works on home network, fails on office/VPN | Proxy or VPN intercepting `.com` domains resolving to 127.0.0.1 | Disable auto-proxy; add `*.cloudbeds-local.com` to bypass list |

## Feature flags / LaunchDarkly

| Symptom | Cause | Fix |
|---------|-------|-----|
| Feature not visible despite code being deployed | LD flag not enabled for the user/environment/property | Check flag targeting in LaunchDarkly dashboard; verify user attributes match targeting rules |
| Feature works on one environment but not another | Flag targeting differs between environments (dev/stage/prod) | Compare flag rules across environments in LD |
| Feature flickers or behaves inconsistently | LD client caching stale flag values | Hard refresh; check `isEnabled()` call is using correct flag key (use `/cb-mfe:find-mfe-feature-flag-key`) |
