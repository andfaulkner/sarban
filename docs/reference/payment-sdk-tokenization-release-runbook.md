# Release Runbook: payment-tokenization + payment-sdk → BENG and MFD

> Status: reference runbook, written 2026-07-24. Designed to be automatable — every step
> is labeled with an automation status and, where possible, an exact non-interactive command.
> Version numbers in the "Current state" section are a snapshot; everything else is
> version-agnostic procedure.

## 1. Scope and TL;DR

This document covers releasing the latest `@cloudbeds/payment-tokenization` and
`@cloudbeds/payment-sdk` changes from the `payment-sdk-workspaces` monorepo to every place
BENG and MFD require them.

The release has two halves:

1. **Publish** (already automated inside `payment-sdk-workspaces`): cascade GitHub Actions
   workflows publish tokenization → rebuild/republish payment-sdk → rebuild/redeploy
   pay-by-link, all via one `workflow_dispatch`.
2. **Propagate** (currently manual — the automation gap): dependency-bump PRs in each
   external consumer repo, followed by that repo's own deploy train:

   | Consumer | Package consumed | Bump target branch | Deploy train after merge |
   |---|---|---|---|
   | `bookingengine-front` (BENG) | `@cloudbeds/payment-sdk` | `main` | merge → dev-ga auto; tag `vX.Y.Z` → stage-ga → prod-ga |
   | `mfd-common` (MFD) | `@cloudbeds/payment-tokenization` | `dev` | merge → dev build (stage canary us2); promote to `main` → stage/prod manifests via mfd-remotes |
   | `mfd-payments` (MFD) | `@cloudbeds/payment-tokenization` (pin-only, lockstep with mfd-common) | `dev` | same as mfd-common |
   | `gx-whistle-guest` (adjacent, optional scope) | `@cloudbeds/payment-sdk` | `staging` | merge → semantic-release; promote to `master` → CAB ticket; Vercel auto-deploys |

   The **`mfd` PHP monolith requires no action** — it does not consume either JS package
   (its `Payment/SDK` PHP namespace and the `payment-sdk-api` gRPC service are unrelated
   backend components).

## 2. Current state snapshot (2026-07-24, verified against origin)

Latest published (GitHub Packages, from release tags on `cloudbeds/payment-sdk-workspaces`):

| Package | Latest version |
|---|---|
| `@cloudbeds/payment-tokenization` | 3.8.3 |
| `@cloudbeds/payment-sdk` | 5.9.4 |
| `@cloudbeds/card-reader` | 1.0.2 |
| `pay-by-link` (private, S3/CDN app) | 1.17.4 |

Consumer pins on their base branches (all behind latest):

| Repo @ branch | Pin | Gap |
|---|---|---|
| `bookingengine-front` @ `main` | `@cloudbeds/payment-sdk: ^5.9.2` | needs 5.9.4 |
| `mfd-common` @ `dev` | `@cloudbeds/payment-tokenization: ^3.8.2` | needs 3.8.3 (bump exists on unmerged branch `feat/PAYM-16872-bump-payment-tokenization-3-8-3`) |
| `mfd-payments` @ `dev` | `@cloudbeds/payment-tokenization: ^3.8.2` | needs 3.8.3 (same unmerged branch pattern) |
| `gx-whistle-guest` @ `staging` | `@cloudbeds/payment-sdk: ^5.8.1` | needs 5.9.4 |

Note: BENG also has an unmerged 5.9.3 bump commit (`6e8eae7f`) on a PAYM-16872 feature
branch, and a **local-only yalc override** (`file:.yalc/@cloudbeds/payment-sdk`) in the
working tree. The yalc link is git-ignored dev tooling — it never ships. Any bump PR must
carry a clean `^X.Y.Z` diff, not the yalc path.

## 3. Topology and critical constraints

```
payment-sdk-workspaces (monorepo, main, GitHub Packages: npm.pkg.github.com)
│
├── @cloudbeds/card-reader ──bundled into──▶ @cloudbeds/payment-tokenization
│                                              │
│                              ┌───────────────┼──────────────────┐
│                              ▼               ▼                  ▼ (bundled into)
│                        mfd-common      mfd-payments      @cloudbeds/payment-sdk
│                        (MFE remote)    (pin-only)              │
│                                              ┌─────────────────┼─────────────┐
│                                              ▼                 ▼             ▼
│                                      bookingengine-front  gx-whistle-guest  pay-by-link
│                                      (BENG, webpack        (Vercel)         (in-monorepo,
│                                       bundle → S3/CDN)                       S3/CDN app)
└── mfd (PHP monolith): NO ACTION — does not consume these packages
```

Constraints that dictate ordering — these are the invariants an automation must encode:

1. **Internal deps are bundled, not resolved at install time.** The monorepo packages
   build to UMD bundles whose webpack `externals` exclude only react/emotion/etc. —
   `payment-tokenization` is compiled *into* `payment-sdk`'s `dist/index.js` (and
   `card-reader` into tokenization's). Therefore **publishing tokenization alone never
   reaches payment-sdk consumers** — payment-sdk must be rebuilt and republished after
   every tokenization release. Use the cascade workflows; never dispatch
   `ptok.publish_to_npm.yml` alone when SDK consumers need the change.
2. **Two independent propagation trains.** Tokenization changes reach MFD via
   `mfd-common`/`mfd-payments` (direct dep) and reach BENG via the republished
   `payment-sdk` (bundled). SDK-only changes need no MFD bump.
3. **Caret ranges vs. lockfiles.** Every consumer pins a caret range, but lockfiles freeze
   the exact resolved version. A bump is therefore always `package.json` edit (or
   `npm update`) **plus lockfile regeneration**, committed together.
4. **mfd-common and mfd-payments bump in lockstep** under one PAYM ticket (historical
   convention; mfd-payments' dep is declared-but-not-imported — knip-ignored — kept
   aligned with mfd-common, which does the actual dynamic import in
   `src/components/CardTokenizationComponent/index.ts`).
5. **Publishing is human-gated by design.** Version bump type (patch/minor/major) is a
   manual `workflow_dispatch` choice; nothing publishes on push or tag. The publish jobs
   commit version/dep bumps directly to `main` as `cloudbeds-ci` and push tags
   `<package>-<version>` — automation must expect `main` to move during a run.

### Auth prerequisites (for a human or an automation runner)

- **GitHub Packages read**: PAT with `read:packages` in `~/.npmrc`
  (`//npm.pkg.github.com/:_authToken=...`) — required for `npm install` in every consumer.
  All repos carry `@cloudbeds:registry=https://npm.pkg.github.com` in their committed `.npmrc`.
- **`gh` CLI** authenticated with rights to dispatch workflows on
  `cloudbeds/payment-sdk-workspaces` and open PRs on the consumer repos.
- **GitHub Environment approvals**: pay-by-link's stage-ga/prod-ga deploy jobs sit behind
  environment approval gates — someone with approver rights must confirm them.

## 4. Phase 1 — Publish from payment-sdk-workspaces

**Automation status: ✅ already automated (one dispatch), human picks bump types.**
🟡 Pending merge: [payment-sdk-workspaces #469](https://github.com/cloudbeds/payment-sdk-workspaces/pull/469)
extends the publish/cascade workflows with `repository_dispatch` fan-out to the external
consumer repos after each publish (see §11), so Phases 2–4's bump PRs open automatically.

All work must be merged to `main` first (pre-merge checks: commitlint, lint, tests, build).
Then choose ONE dispatch based on what changed:

| What changed | Workflow | Command |
|---|---|---|
| tokenization (± sdk) and SDK consumers need it | `cascade.ptok-to-sdk.yml` | `gh workflow run cascade.ptok-to-sdk.yml --repo cloudbeds/payment-sdk-workspaces --ref main -f ptok_version_type=patch -f sdk_version_type=patch` |
| tokenization + want PBL redeployed too | `cascade.ptok-to-pbl.yml` | `gh workflow run cascade.ptok-to-pbl.yml --repo cloudbeds/payment-sdk-workspaces --ref main -f ptok_version_type=patch -f sdk_version_type=patch -f pbl_version_type=patch` |
| sdk only | `psdk.publish_to_npm.yml` | `gh workflow run psdk.publish_to_npm.yml --repo cloudbeds/payment-sdk-workspaces --ref main -f version_type=patch -f is_hotfix=false` |
| sdk only + PBL redeploy | `cascade.psdk-to-pbl.yml` | `gh workflow run cascade.psdk-to-pbl.yml --repo cloudbeds/payment-sdk-workspaces --ref main -f sdk_version_type=patch -f sdk_is_hotfix=false -f pbl_version_type=patch` |
| tokenization only, MFD-only impact (rare) | `ptok.publish_to_npm.yml` | `gh workflow run ptok.publish_to_npm.yml --repo cloudbeds/payment-sdk-workspaces --ref main -f version_type=patch` |
| card-reader changed | publish card-reader first, then a tokenization cascade | `gh workflow run cr.publish_to_github_packages.yml --repo cloudbeds/payment-sdk-workspaces --ref main -f version_type=patch` |

What each publish does (composite action `.github/actions/publish-package`): lint → test →
version bump committed to `main` + tag `<package>-<version>` → Slack announce to
`payment_releases` → build → `npm publish ./dist` to GitHub Packages. Cascades then run
`.github/actions/bump-dependency` (hard-resets to `origin/main`, sets `^<new>`, regenerates
lockfile, commits straight to `main`) before publishing the next package in the chain.

**Capture the published versions** — inputs to every later phase. Machine-readable source:

```bash
git ls-remote --tags https://github.com/cloudbeds/payment-sdk-workspaces \
  'refs/tags/payment-tokenization-[0-9]*' 'refs/tags/payment-sdk-[0-9]*' \
  | sed 's|.*refs/tags/||' | sort -V | tail -4
```

**Gate before Phase 2+:** the dispatched workflow run concluded `success`
(`gh run list --repo cloudbeds/payment-sdk-workspaces --workflow=<file> -L 1 --json conclusion`).

## 5. Phase 2 — BENG (`bookingengine-front`)

**Automation status: 🟡 automated, pending merge.**
[PR #1616](https://github.com/cloudbeds/bookingengine-front/pull/1616) adds
`.github/workflows/bump-payment-sdk.yml`, which performs steps 1–4 below automatically
(branch, yalc guard, bump + lockfile, PR to `main`) on `repository_dispatch` from
`payment-sdk-workspaces` or manual `workflow_dispatch`. See §11. Steps 5–6 (merge, tag,
deploy trains) stay human-owned. Until the PR merges, the procedure below is the manual
path — and it remains the reference for what the workflow does.

Consumes `@cloudbeds/payment-sdk` as a normal npm dep bundled into BENG's own webpack
build (28 imports across ~24 files; no runtime CDN script tag for the SDK). Tokenization
and the rest arrive transitively inside the SDK bundle, so **the SDK bump is the only
change needed** here.

1. **Branch** off `main`: `chore/bump-payment-sdk-<X.Y.Z>` (or
   `feat/PAYM-XXXXX-bump-payment-sdk-<x-y-z>` when tied to a ticket).
2. **Clean local overrides** (automation must enforce this): if a yalc link is present,
   `npx yalc remove @cloudbeds/payment-sdk` / restore `package.json` so the diff is
   `"^<old>" → "^<new>"`, never `file:.yalc/...`.
3. **Bump + lockfile**:
   ```bash
   npm pkg set dependencies.@cloudbeds/payment-sdk="^<X.Y.Z>" && npm install
   ```
   Commit `package.json` + `package-lock.json` only. Message convention:
   `feat(deps): PAYM-XXXXX update @cloudbeds/payment-sdk to <X.Y.Z>` (or `chore: bump ...`).
4. **PR to `main`** (use `/create-pr`). CI: `pull-request.yml` → shared
   `npm-build-test.yml` (4-shard integration tests) + coverage.
5. **Merge → dev auto-deploy**: `dev-ga.yaml` builds and ships `dist` to
   `s3://mfd-stage-us2-static/booking-engine/latest` + CloudFront invalidation. Verify on
   the dev booking engine.
6. **Stage + prod**: cut a semver tag on `main` — `git tag vA.B.C && git push origin vA.B.C`.
   `stage-prod.yml` deploys stage-ga (`mfd-stage-ga-static`) then prod-ga
   (`cloudbeds-live-cf-origin`), sequentially, with CloudFront invalidations.

**Rollback:** revert the bump PR and re-tag, or re-tag the previous good commit. History
shows precedent (`f1e379a5 fix: revert @cloudbeds/payment-sdk to 5.7.2`).

## 6. Phase 3 — MFD (`mfd-common` + `mfd-payments`, lockstep)

**Automation status: 🟡 automated, pending merge.**
[mfd-common #3244](https://github.com/cloudbeds/mfd-common/pull/3244) and
[mfd-payments #632](https://github.com/cloudbeds/mfd-payments/pull/632) each add
`.github/workflows/bump-payment-tokenization.yml` (identical files — lockstep by
construction: both fire on the same dispatch event), automating steps 1–3 below. See
§11 — note the dispatch path only goes live after the workflow file rides the dev→main
promotion to each repo's default branch; `workflow_dispatch` works from `main` only.
Merge and promotion (steps 4–5) stay human-owned.

Only these two MFD repos consume tokenization (verified across all `repos/*/package.json`).
Both are module-federation remotes — they don't publish npm packages; builds upload to the
CDN and the `mfd-remotes` manifest controls what MFD loads.

For **each** repo (same steps, one shared PAYM ticket):

1. **Branch** off `dev`: `feat/PAYM-XXXXX-bump-payment-tokenization-<x-y-z>`.
2. **Bump + lockfile**:
   ```bash
   npm pkg set dependencies.@cloudbeds/payment-tokenization="^<X.Y.Z>" && npm install
   ```
   Commit message convention (from history):
   `feat(payments): PAYM-XXXXX bump @cloudbeds/payment-tokenization to <X.Y.Z>`.
3. **PR to `dev`** (use `/create-pr`), merge after CI.
4. **Merge → dev build**: `on-push-to-dev.yaml` calls the reusable
   `mfd-remotes/on-call-build-deploy-dev.yaml` — builds and uploads the dev bundle (stage
   canary us2) and runs the MFE type-compatibility check.
5. **Promote to stage/prod**: merge `dev` → `main`; `on-push-to-main.yaml` calls
   `on-call-build-deploy-manifest-stage-prod.yaml` (builds Stage + Production bundles,
   updates the stage manifest in `mfd-remotes`). Out-of-band promotion of a specific
   version/cluster/channel is available via each repo's `release-independently.yaml`
   dispatch. Versioning is semantic-release (`trigger-release.yaml` for manual bumps).
   *Note: the exact prod-manifest promotion step (who flips prod in mfd-remotes, and
   whether it rides a scheduled release train) is owned by the MFD release process —
   confirm with the release captain before automating this leg.*

Notes:
- `mfd-common` is the real consumer (lazy `import('@cloudbeds/payment-tokenization')` in
  `CardTokenizationComponent`); `mfd-payments`' dep is a version-alignment pin
  (knip-ignored, no direct import). Keep them identical anyway — that's the convention.
- The `mfd` PHP monolith and all other `mfd-*` repos: **no action**.

## 7. Phase 4 — `gx-whistle-guest` (adjacent surface, include when SDK behavior changes guest payments)

**Automation status: 🟡 automated, pending merge.**
[PR #869](https://github.com/cloudbeds/gx-whistle-guest/pull/869) adds
`.github/workflows/bump-payment-sdk.yml`, automating step 1 below. See §11 — the file
targets `staging` but must reach `master` (default branch, via the next staging→master
promotion) before `repository_dispatch`/`workflow_dispatch` work. Merges and CAB (steps
2–3) stay human-owned.

1. Branch off `staging`, bump `@cloudbeds/payment-sdk` to `^<X.Y.Z>` + lockfile, commit
   (`chore: upgrade @cloudbeds/payment-sdk to <X.Y.Z>`), PR to `staging`.
2. Merge → `release.yml` runs semantic-release (tag + changelog); Vercel auto-deploys staging.
3. Promote `staging` → `master`: `cab-create.yml` files the CAB Jira ticket and posts to
   `product_eng_releases`; Vercel deploys production.

History shows occasional emergency downgrades of the SDK here — treat this surface as the
most rollback-prone and verify guest checkout after deploy.

## 8. In-monorepo consumers (no separate repo work)

- **pay-by-link**: covered by the `cascade.*-to-pbl` workflows — bump, build, deploy to
  stage-ga then prod-ga (S3 + CloudFront) behind GitHub Environment approval gates.
- **payment-element-webcomponent**: pins `payment-sdk ^4.x` (a major behind) and has its
  own `pew.release-stage-prod.yml`; only touch it if a change is explicitly needed there.

## 9. Verification checklist (per surface, after each deploy)

| Surface | Check |
|---|---|
| GitHub Packages | new versions visible: `npm view @cloudbeds/payment-sdk versions --registry=https://npm.pkg.github.com` (authed) or the release tags query in §4 |
| BENG dev/stage/prod | booking engine checkout renders the payment component; confirm the deployed bundle contains the new SDK (the version constant / changed behavior), not just that source merged |
| MFD stage canary → prod | card tokenization flow in MFD (add card on reservation) via `https://hotels.cloudbeds-stage.com/connect/{propertyId}#/...`; confirm mfd-remotes manifest points at the new mfd-common version |
| pay-by-link stage/prod | open a PBL link on staging (`./cb create-pbl`) and complete tokenization |
| gx-whistle-guest | guest checkout payment step on staging before promoting to master |
| Slack | release announcements landed in `payment_releases` |

Per workspace policy: verify in the built/deployed artifact before claiming completion, and
ticket closure requires human-witnessed testing (move to In Review, don't auto-close).

## 10. Rollback quick reference

| Surface | Mechanism |
|---|---|
| Published packages | `unpublish.yml` dispatch (`-f repo="@cloudbeds/payment-tokenization" -f version_number=<v>`), or publish a fixed patch; hotfix SDK builds can ship under the `hotfix` dist-tag |
| BENG | revert bump PR on `main`, tag a new `v*` release |
| mfd-common / mfd-payments | revert bump PR on `dev`; `release-independently.yaml` can point manifests back at a previous version |
| pay-by-link | `pay-by-link--rollback.yml` dispatch |
| gx-whistle-guest | revert on `staging`, re-release; precedent exists for direct downgrade hotfixes |

## 11. Consumer fan-out automation (implemented, pending merge — PAYM-17182)

The external-consumer fan-out gap is now implemented as deterministic GitHub Actions.
Design and full contract: `docs/tickets/paym/paym-17182-automation-design.md`. Status:
all five PRs are open, none merged, nothing fires until they are.

| Repo | PR | Adds |
|---|---|---|
| `payment-sdk-workspaces` | [#469](https://github.com/cloudbeds/payment-sdk-workspaces/pull/469) | `.github/actions/notify-consumers` + notify leaf jobs in all publish/cascade workflows |
| `bookingengine-front` | [#1616](https://github.com/cloudbeds/bookingengine-front/pull/1616) | `.github/workflows/bump-payment-sdk.yml` (PR to `main`) |
| `mfd-common` | [#3244](https://github.com/cloudbeds/mfd-common/pull/3244) | `.github/workflows/bump-payment-tokenization.yml` (PR to `dev`) |
| `mfd-payments` | [#632](https://github.com/cloudbeds/mfd-payments/pull/632) | identical file (lockstep — same event, same version) |
| `gx-whistle-guest` | [#869](https://github.com/cloudbeds/gx-whistle-guest/pull/869) | `.github/workflows/bump-payment-sdk.yml` (PR to `staging`) |

### How it works

1. **Trigger (push, not poll)**: after each publish, the sender fires
   `repository_dispatch` event `payment-package-published` with
   `client_payload: {package, version, source_repo, source_run_url}` to each consumer of
   that package — tokenization events → `mfd-common` + `mfd-payments`; SDK events →
   `bookingengine-front` + `gx-whistle-guest` (tokenization reaches them bundled inside
   the republished SDK, §3 constraint 1). The routing table lives only in
   `notify-consumers/action.yml`.
2. **Consumer bump workflow**: checks out its base branch (BENG=`main`, mfd-*=`dev`,
   gx=`staging`), guards (yalc hard-fail; skip-green when the pin already satisfies the
   version, when an open bump PR exists, or when the event names another package),
   `npm pkg set` + `npm install --package-lock-only --ignore-scripts`, commits
   `package.json`+lockfile only with the repo's conventional message, opens a PR with
   `CB_CI_WORKFLOW_TOKEN` (default `GITHUB_TOKEN` PRs would not trigger consumer CI).
3. **Humans keep every existing gate**: version-type choice at publish, PR merge in each
   consumer, BENG `v*` tag, MFD dev→main promotion, PBL environment approvals, gx
   staging→master promotion. The automation covers only the toil between gates.
4. **Idempotency**: any trigger with any historical version is safe to re-run — guards
   turn duplicates/stale events into green no-op runs; `concurrency` serializes racing
   publishes; `--force-with-lease` converges half-completed prior runs.

### Rollout state and default-branch constraint

`repository_dispatch` only triggers workflow files on the consumer's **default** branch:
BENG `main` (immediate on merge), mfd-common/mfd-payments `main` (needs the dev→main
promotion train after the PR merges to `dev`), gx `master` (needs the staging→master
promotion). Until then each consumer workflow is manually runnable via
`workflow_dispatch` from wherever the file exists — already an improvement over fully
manual bumps. The sender PR merging last is deliberate (§10 of the design): consumers
are inert until dispatched.

### Post-merge manual test procedure (per consumer, no publish required)

Every consumer workflow takes a `workflow_dispatch` input `version` (bare `X.Y.Z`), so
the whole matrix is testable without publishing:

```bash
# 1. Skip-guard check — dispatch the version the base branch already pins
#    (strip the caret from package.json). Expect a GREEN run that does nothing.
gh workflow run bump-payment-sdk.yml --repo cloudbeds/bookingengine-front \
  --ref main -f version=<current-pin>

# 2. Real-bump check — dispatch the latest published version the pin is behind on
#    (§4 tags query). Expect a two-file bump PR with consumer CI running on it.
#    This doubles as the catch-up PR the §2 gap table calls for.
gh workflow run bump-payment-sdk.yml --repo cloudbeds/bookingengine-front \
  --ref main -f version=<latest-published>

# 3. Re-dispatch the same version. Expect a green skip (open-PR guard).
```

Same shape for the others: `bump-payment-tokenization.yml` on
`cloudbeds/mfd-common` / `cloudbeds/mfd-payments` (`--ref main` once promoted; before
that, `--ref` a branch containing the file), and `bump-payment-sdk.yml` on
`cloudbeds/gx-whistle-guest` (`--ref master` once promoted). Watch runs with
`gh run list --repo cloudbeds/<repo> --workflow=<file> -L 3`. Step 1 also serves as the
secrets verification the design's §7.3 requires: if `CB_CI_WORKFLOW_TOKEN` is not
visible in the repo, the checkout step fails immediately — request the secret/App
installation from DevOps rather than creating any secret.

Negative tests (optional): `-f version=5.9` → red (format guard); a
`repository_dispatch` naming another package → green skip.

### Sender-side test

After #469 merges, the next routine publish should show notify leaf jobs in the run and
four consumer workflow runs (two per package train). A notify failure fails only the
leaf job; recovery is the manual `workflow_dispatch` above.
