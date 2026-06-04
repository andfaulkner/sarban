# PAYM-16694: Local Dev Environment: Production Dashboard Loading Fixes

Jira: https://cloudbeds.atlassian.net/browse/PAYM-16694
Branch name: `fix/PAYM-16694-local-dev-dashboard-loading`

## Problem

When running the local MFE Docker development environment against a production us2 property
(e.g. `https://us2.cloudbeds.com/connect/8160744379781156#/dashboard`), the dashboard page
gets stuck on the loading screen. Reservation pages load fine.

Three independent issues combine to cause this:

1. **Race condition in `appLoaded()`** — `FederatedLegacyMfdCore` calls `appLoaded()` before
   `hotelData` arrives from React Query. The stale closure captures `undefined` data, which
   crashes `initApp()`. The `isLoadedOnce` guard prevents retrying after data arrives.

2. **Module Federation expose key prefix** — `mfd-common-permissions` exposes modules without
   the `./` prefix (e.g. `FeatureFlags` instead of `./FeatureFlags`). Rspack's Module Federation
   doesn't auto-normalize like webpack did, so `container.get('./FeatureFlags')` fails, causing
   `bet.core.js` to hang forever during `initApp()`.

3. **Stale mfd-common build** — After switching branches, the dev server's hot reload doesn't
   always pick up changes to exported symbols (e.g. `setupStepUpMfaInterceptor`). A container
   restart is needed to get a clean build.

## Repos Changed

### mfd-common

**Files:**
- `src/hooks/useAppLoaded/useAppLoaded.ts`
- `src/routes/legacy-mfd-core/FederatedLegacyMfdCore.tsx`

**Changes:**
- Added guard in `appLoaded()` to return early if `hotelData` or `hotelRootData` are not yet loaded,
  preventing `initApp()` from being called with undefined data.
- Changed `FederatedLegacyMfdCore` to destructure `appLoaded` and `isMfdCoreLoaded` from a single
  `useAppLoaded()` call (was calling it twice).
- Added `appLoaded` to the `useEffect` dependency array (was `[]`) so the effect re-fires when
  `hotelData` arrives and `appLoaded` gets a new reference.

### mfd-common-permissions

**Files:**
- `webpack.config.ts`

**Changes:**
- Added `./` prefix to all expose keys in the Module Federation config:
  - `FeatureFlags` → `./FeatureFlags`
  - `PermissionHandlers` → `./PermissionHandlers`
  - `UserPermissions` → `./UserPermissions`
  - `Shell` → `./Shell`

### mfd-folio

**Files:**
- `webpack.config.ts`

**Changes:**
- Added `./` prefix to all expose keys in the Module Federation config (same issue as
  mfd-common-permissions). All 23 expose entries updated.

### mfd-core

**Files:**
- `src/bootstrap.ts`

**Changes:**
- Added `console.error('[mfd-core] initApp FAILED:', error)` in the catch block so `initApp()`
  failures are visible in the browser console instead of being silently swallowed.
  This is a diagnostic improvement — the error was previously only sent to Datadog via
  `MonitoringManager.sendError()`.
