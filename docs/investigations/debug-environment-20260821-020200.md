# Debug-environment investigation — 20260821-020200

**Invoked:** direct request — "Fix this page: https://hotels.cloudbeds-stage.com/connect/177070#/dashboard"
**Failing URL:** https://hotels.cloudbeds-stage.com/connect/177070#/dashboard
**Timestamp:** 2026-08-21T06:02:00Z

## Symptom

- Full-page rspack dev-server overlay "Uncaught runtime errors: Script error." on every load of the
  nextgen dashboard, plus the MFD "An error has occurred" modal behind it.
- The overlay stack traces pointed at `mfd-folio.cloudbeds-local.com/remoteEntry.js` — a red herring:
  any local MFE's dev-server overlay handler displays whatever window error occurs, regardless of
  which remote actually threw.
- Local shell active via `front_url`: local remotes were mfd-root, mfd-common, mfd-common-externals,
  mfd-common-permissions, mfd-core, mfd-folio, mfd-heads-and-beds; everything else from the dev CDN.

## Hypotheses tested

1. **mfd-folio at fault (overlay stack)** — disproven. Folio compiled successfully (its earlier
   merge-conflict-marker build errors in `useSaveProduct.tsx` were historical; working tree clean).
   The React component stack (captured via a `console.error` patch armed 1s into page load) showed
   the crashing component was in **mfd-modules loaded from the dev CDN**, mounted by
   `MfeModulesLoader` (mfd-common local).
2. **mfd-common local missing exports the dev-CDN mfd-modules needs** — confirmed. See below.
3. Stale rspack persistent cache (Known Issue #8) — partially disproven: `mfd-common` has **no**
   `node_modules/.cache` at all; the staleness was the dev server's **in-memory build**, not a
   persistent cache.

## Root cause

The dev-CDN `mfd-modules` (latest dev) chunk `828.*.js` renders `DistributionErrorNotification`
(gated on `FeatureFlag.MyallocatorChannelNotifications`) whose hook imports from `mfdCommon/Contracts`:
`getErroredChannelsDigest`, `getChannelErrorState`, `is/set/clearChannelErrorSnooze`,
`ERROR_NOTIFICATION_SNOOZE_EXPIRE_HOURS` (added to mfd-common dev by DIST-8735, merged late July /
early Aug 2026).

The running local `mfd-common` container was started **2026-08-13** while the repo working tree was
from an **Aug 5** pull — before DIST-8735 existed locally. Pulls on Aug 14 and Aug 19 brought the
exports to disk, but the dev server's file watcher never rebuilt the affected module graph over the
bind mount, so the served `./Contracts` federated module kept the pre-July-28 export shape
(`useErroredChannels` present, everything from `channelErrorNotifications.ts` /
`getErroredChannelsDigest.ts` absent). Runtime check in the page confirmed:
`(await window.mfdCommon.get('./Contracts'))().getErroredChannelsDigest === undefined`.
Result: `undefined(...)` TypeError during dashboard mount, masked as "Script error." (cross-origin
CDN chunk without `crossorigin` attribute).

## Fix applied

```bash
git -C repos/mfd-common pull --ff-only origin dev   # was 29 commits behind; clean dev checkout
docker restart mfd-common                           # rebuild in-memory graph from current disk
```

`Rspack compiled successfully in 11.45 s`. Fresh page load verified: zero window errors, no overlay,
no error modal, all `mfdCommon/Contracts` myallocator exports now functions.

## Useful techniques discovered

- **Unmask "Script error."** by patching `console.error` ~1s after triggering `location.reload()`
  (before the MFE shell finishes booting): React dev logs "The above error occurred in the &lt;X&gt;
  component" with the full component stack, which is not subject to cross-origin masking.
- **Interrogate the live federation container**: `(await window.mfdCommon.get('./Contracts'))()`
  returns the actual served module — `typeof m.symbol` beats source greps, which can't see what the
  dev server built.
- Dev-server overlay origin ≠ erroring remote. Never trust the overlay's `remoteEntry.js` hostname.

## Candidate issue for the skill

**In-memory dev-server build stale after `git pull` over bind mount (no persistent cache involved).**
Symptoms: container logs show "compiled successfully", source on disk (and inside the container) has
the expected code, no `node_modules/.cache` exists, yet the served federated module lacks recent
exports. Trigger: container started before the code landed locally; later pulls not picked up by the
watcher. Fix: `docker restart <container>` (after making sure the repo is up to date). Diagnosis
shortcut: compare `typeof` of a recently-added export on the live container object vs the source.
