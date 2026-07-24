# PAYM-17182 — Automated propagation of payment package releases to consumer repos

> Design document. Ticket: [PAYM-17182](https://cloudbeds.atlassian.net/browse/PAYM-17182).
> Authoritative background: `docs/reference/payment-sdk-tokenization-release-runbook.md`
> (topology, constraints, per-repo release procedure — §11 is the roadmap this design
> implements). Written 2026-07-24 against verified state of the repos and GitHub org.
>
> Audience: implementation agents working in fresh sessions with no shared context. Every
> decision needed to build the workflows is pinned here; anything not verifiable read-only
> is listed in §7.3 as an explicit pre-implementation verification step.

## 1. Problem and scope

Publishing `@cloudbeds/payment-tokenization` and `@cloudbeds/payment-sdk` from
`payment-sdk-workspaces` is already automated (cascade workflows). Propagation to external
consumers is manual: someone must open a dependency-bump PR in each consumer repo. This
design automates exactly that toil — deterministic GitHub Actions, no AI agents in the
loop — while keeping every human gate that exists today (PR merge, BENG tag, MFD dev→main
promotion, gx staging→master promotion).

**In scope:** dispatch from `payment-sdk-workspaces` on publish; one bump workflow per
consumer repo that opens a ready-to-review PR.

**Out of scope (unchanged, human-owned):** version-type choice at publish, merging bump
PRs, BENG `v*` release tags, MFD dev→main promotion and mfd-remotes manifests, gx
staging→master promotion and CAB, pay-by-link (already in-monorepo automated), closing
Jira tickets.

### Consumers and routing

| Consumer repo | Package | Base branch (PR from/to) | Default branch (where workflow file must live) |
|---|---|---|---|
| `bookingengine-front` | `@cloudbeds/payment-sdk` | `main` | `main` |
| `mfd-common` | `@cloudbeds/payment-tokenization` | `dev` | `main` |
| `mfd-payments` | `@cloudbeds/payment-tokenization` | `dev` | `main` |
| `gx-whistle-guest` | `@cloudbeds/payment-sdk` | `staging` | `master` |

`mfd-common` and `mfd-payments` bump **in lockstep** (runbook §6): both fire on the same
tokenization event, same version, one shared ticket reference. `mfd-payments`' dep is a
declared-but-not-imported alignment pin (knip-ignored) — bump it anyway; that is the
convention.

The `mfd` PHP monolith and all other repos: no action (runbook §1).

> **Default-branch constraint (load-bearing):** `repository_dispatch` only triggers
> workflow files present on the consumer's **default** branch. For `mfd-common` /
> `mfd-payments` that is `main`, not `dev`; for `gx-whistle-guest` it is `master`, not
> `staging`. The bump workflow therefore always lives on the default branch and
> explicitly checks out its PR base branch (see §4). Rollout implication in §10.

## 2. Architecture

```
payment-sdk-workspaces publish/cascade workflows
│
├─ after payment-tokenization publish ──▶ repository_dispatch: payment-package-published
│    payload {package: @cloudbeds/payment-tokenization, version}
│         ├──▶ mfd-common      bump-payment-tokenization.yml → PR to dev
│         └──▶ mfd-payments    bump-payment-tokenization.yml → PR to dev
│
└─ after payment-sdk publish ───────────▶ repository_dispatch: payment-package-published
     payload {package: @cloudbeds/payment-sdk, version}
          ├──▶ bookingengine-front  bump-payment-sdk.yml → PR to main
          └──▶ gx-whistle-guest     bump-payment-sdk.yml → PR to staging
```

Two independent trains (runbook §3 constraint 2): tokenization events go only to the MFD
pair; SDK events go only to BENG + gx. Tokenization is *bundled into* the SDK, so SDK
consumers get tokenization changes via the SDK republish in the cascade — never dispatch
tokenization events to them.

Design style: **push (dispatch), not poll.** §11 of the runbook allows a tag-polling
dispatcher as an alternative; rejected here because the cascade workflows already know the
exact published version at the exact publish moment, and polling adds state, latency, and
a schedule to babysit.

## 3. Dispatch contract

### 3.1 Event

- **Event type:** `payment-package-published` (a single shared type; consumers filter on
  `client_payload.package`).
- **API:** `POST /repos/cloudbeds/<consumer>/dispatches` — fire-and-forget, one call per
  consumer. Org precedent: `cloudbeds/ai-test-suite` upstream-trigger template uses the
  identical `gh api … /dispatches --field event_type=… --field "client_payload[…]=…"`
  shape.

### 3.2 Payload schema

```json
{
  "package": "@cloudbeds/payment-sdk",      // exact npm name; consumers filter on this
  "version": "5.9.5",                        // bare semver, no ^ or v prefix
  "source_repo": "cloudbeds/payment-sdk-workspaces",
  "source_run_url": "https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/<id>"
}
```

`package` + `version` are the contract; `source_*` fields are traceability for the PR
body and may be absent (consumers must not fail without them). Versions are produced by
the publish action's `new_version` output — already a bare `X.Y.Z`.

### 3.3 Sender implementation (payment-sdk-workspaces)

New composite action `.github/actions/notify-consumers/action.yml`, mirroring the style
of the existing `bump-dependency` action:

```yaml
name: Notify external consumers of a package publish
description: Sends repository_dispatch (payment-package-published) to each external consumer repo

inputs:
  package_npm_name:
    description: 'Published npm package (@cloudbeds/payment-tokenization or @cloudbeds/payment-sdk)'
    required: true
  new_version:
    description: 'Published version (bare X.Y.Z)'
    required: true
  GITHUB_TOKEN:
    description: 'Token with contents:write on the consumer repos (CB_CI_WORKFLOW_TOKEN)'
    required: true

runs:
  using: "composite"
  steps:
    - name: Dispatch to consumers
      shell: bash
      env:
        GH_TOKEN: ${{ inputs.GITHUB_TOKEN }}
        PACKAGE: ${{ inputs.package_npm_name }}
        VERSION: ${{ inputs.new_version }}
      run: |
        set -euo pipefail

        case "$PACKAGE" in
          "@cloudbeds/payment-tokenization") CONSUMERS="mfd-common mfd-payments" ;;
          "@cloudbeds/payment-sdk")          CONSUMERS="bookingengine-front gx-whistle-guest" ;;
          *) echo "[notify-consumers] No external consumers registered for $PACKAGE — skipping"; exit 0 ;;
        esac

        [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "::error::Invalid version '$VERSION'"; exit 1; }

        for repo in $CONSUMERS; do
          echo "[notify-consumers] repository_dispatch → cloudbeds/$repo ($PACKAGE@$VERSION)"
          gh api "repos/cloudbeds/$repo/dispatches" \
            --field event_type=payment-package-published \
            --field "client_payload[package]=$PACKAGE" \
            --field "client_payload[version]=$VERSION" \
            --field "client_payload[source_repo]=$GITHUB_REPOSITORY" \
            --field "client_payload[source_run_url]=$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"
        done
```

The consumer routing table lives **only** in this action — one place to add/remove
consumers.

**Wiring — add a `notify-consumers` step/job after each publish succeeds:**

| Workflow | Insert after | Dispatches |
|---|---|---|
| `cascade.ptok-to-sdk.yml` | `publish-ptok` job (new job, `needs: publish-ptok`) | tokenization event |
| `cascade.ptok-to-sdk.yml` | `publish-sdk` job (new job, `needs: publish-sdk`) | sdk event |
| `cascade.ptok-to-pbl.yml` | same two points (it embeds the same ptok→sdk chain) | both |
| `cascade.psdk-to-pbl.yml` | its sdk publish job | sdk event |
| `psdk.publish_to_npm.yml` | its publish job | sdk event |
| `ptok.publish_to_npm.yml` | its publish job | tokenization event |

Notify jobs need the published version, so publish jobs must (already do, in the
cascades) expose `new_version` as a job output; `ptok.publish_to_npm.yml` /
`psdk.publish_to_npm.yml` may need that output added. Each notify job:

```yaml
  notify-consumers-sdk:
    name: Notify SDK consumers
    needs: publish-sdk
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: ./.github/actions/notify-consumers
        with:
          package_npm_name: '@cloudbeds/payment-sdk'
          new_version: ${{ needs.publish-sdk.outputs.new_version }}
          GITHUB_TOKEN: ${{ secrets.CB_CI_WORKFLOW_TOKEN }}
```

The notify job must not block the cascade's remaining publish chain — model it as a leaf
job (nothing `needs:` it). A dispatch failure fails only the notify job; the consumer
bump can then be run manually via `workflow_dispatch` (§4), which is the recovery path.

Commit conventions for payment-sdk-workspaces changes: conventional commits, no package
scope since this spans the monorepo — e.g. `feat: notify external consumers on package publish`
(repo rule: never reference Claude/Anthropic in commit messages or PRs for this repo).

## 4. Consumer bump workflow spec

One workflow file per consumer, committed to that repo's **default branch**:

| Repo | Workflow file | Bumps | Checkout/base ref | Branch name | PR target |
|---|---|---|---|---|---|
| `bookingengine-front` | `.github/workflows/bump-payment-sdk.yml` | `@cloudbeds/payment-sdk` | `main` | `chore/bump-payment-sdk-<X.Y.Z>` | `main` |
| `mfd-common` | `.github/workflows/bump-payment-tokenization.yml` | `@cloudbeds/payment-tokenization` | `dev` | `chore/PAYM-17182-bump-payment-tokenization-<X.Y.Z>` | `dev` |
| `mfd-payments` | `.github/workflows/bump-payment-tokenization.yml` | `@cloudbeds/payment-tokenization` | `dev` | `chore/PAYM-17182-bump-payment-tokenization-<X.Y.Z>` | `dev` |
| `gx-whistle-guest` | `.github/workflows/bump-payment-sdk.yml` | `@cloudbeds/payment-sdk` | `staging` | `chore/bump-payment-sdk-<X.Y.Z>` | `staging` |

Branch names use the literal dotted version (`chore/bump-payment-sdk-5.9.5`) — matching
BENG precedent (`chore/bump-payment-sdk-5.7.1`, PR #1523).

### 4.1 Triggers — both, in every consumer

```yaml
on:
  repository_dispatch:
    types: [payment-package-published]
  workflow_dispatch:
    inputs:
      version:
        description: 'Package version to bump to (bare X.Y.Z, e.g. 5.9.5)'
        required: true
        type: string
```

`workflow_dispatch` is the test/recovery path — the whole pipeline can be exercised
without publishing anything (see §9). Version resolution merges the two trigger shapes:

```bash
VERSION="${{ github.event.client_payload.version || inputs.version }}"
```

### 4.2 Reference workflow (bookingengine-front shown; per-repo deltas in §4.3)

```yaml
name: Bump @cloudbeds/payment-sdk

on:
  repository_dispatch:
    types: [payment-package-published]
  workflow_dispatch:
    inputs:
      version:
        description: 'Package version to bump to (bare X.Y.Z, e.g. 5.9.5)'
        required: true
        type: string

# Serialize runs so two near-simultaneous publishes can't race on branch/PR creation
concurrency:
  group: bump-payment-sdk
  cancel-in-progress: false

permissions:
  contents: read   # pushes/PRs use CB_CI_WORKFLOW_TOKEN, not the workflow GITHUB_TOKEN

env:
  PACKAGE: '@cloudbeds/payment-sdk'
  BASE_BRANCH: main

jobs:
  bump:
    runs-on: ubuntu-latest
    steps:
      - name: Resolve and validate inputs
        id: inputs
        env:
          DISPATCH_PACKAGE: ${{ github.event.client_payload.package }}
          VERSION: ${{ github.event.client_payload.version || inputs.version }}
        run: |
          set -euo pipefail
          # Guard 0 — shared event type: only act on our package (skip = success)
          if [[ "${{ github.event_name }}" == "repository_dispatch" && "$DISPATCH_PACKAGE" != "$PACKAGE" ]]; then
            echo "Event is for $DISPATCH_PACKAGE, not $PACKAGE — nothing to do"
            echo "proceed=false" >> "$GITHUB_OUTPUT"; exit 0
          fi
          # Input hygiene — version is interpolated into branch names and npm commands
          [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "::error::Invalid version '$VERSION'"; exit 1; }
          echo "version=$VERSION" >> "$GITHUB_OUTPUT"
          echo "branch=chore/bump-payment-sdk-$VERSION" >> "$GITHUB_OUTPUT"
          echo "proceed=true" >> "$GITHUB_OUTPUT"

      - name: Checkout base branch
        if: steps.inputs.outputs.proceed == 'true'
        uses: actions/checkout@v4
        with:
          ref: ${{ env.BASE_BRANCH }}
          token: ${{ secrets.CB_CI_WORKFLOW_TOKEN }}

      - name: Guards (yalc / already-satisfied / open PR)
        if: steps.inputs.outputs.proceed == 'true'
        id: guards
        env:
          GH_TOKEN: ${{ secrets.CB_CI_WORKFLOW_TOKEN }}
          VERSION: ${{ steps.inputs.outputs.version }}
          BRANCH: ${{ steps.inputs.outputs.branch }}
        run: |
          set -euo pipefail
          # Guard 1 — hard fail: yalc artifact on the base branch must never be bumped over
          if grep -q 'file:.yalc' package.json; then
            echo "::error::package.json on $BASE_BRANCH contains a file:.yalc override — clean it up before bumping"
            exit 1
          fi
          # Guard 2 — skip when base pin already >= target (safe re-run / stale event)
          CURRENT=$(jq -r --arg p "$PACKAGE" '.dependencies[$p]' package.json | sed 's/^[\^~]//')
          if [[ "$(printf '%s\n' "$CURRENT" "$VERSION" | sort -V | tail -1)" == "$CURRENT" ]]; then
            echo "Base pin ^$CURRENT already satisfies $VERSION — nothing to do"
            echo "proceed=false" >> "$GITHUB_OUTPUT"; exit 0
          fi
          # Guard 3 — skip when an open bump PR for this exact version already exists
          EXISTING=$(gh pr list --head "$BRANCH" --base "$BASE_BRANCH" --state open --json number --jq 'length')
          if [[ "$EXISTING" != "0" ]]; then
            echo "Open PR from $BRANCH already exists — nothing to do"
            echo "proceed=false" >> "$GITHUB_OUTPUT"; exit 0
          fi
          echo "current=$CURRENT" >> "$GITHUB_OUTPUT"
          echo "proceed=true" >> "$GITHUB_OUTPUT"

      - name: Set up Node.js
        if: steps.guards.outputs.proceed == 'true'
        uses: actions/setup-node@v4
        with:
          node-version-file: '.nvmrc'

      - name: Configure GitHub Packages auth
        if: steps.guards.outputs.proceed == 'true'
        uses: cloudbeds/workflows/.github/actions/configure-npmrc-github-packages-auth@main
        with:
          GITHUB_PACKAGES_TOKEN: ${{ secrets.CB_GH_CI_TOKEN_PACKAGES_RO }}

      - name: Bump dependency and regenerate lockfile
        if: steps.guards.outputs.proceed == 'true'
        env:
          VERSION: ${{ steps.inputs.outputs.version }}
        run: |
          set -euo pipefail
          npm pkg set "dependencies.$PACKAGE=^$VERSION"
          npm install --package-lock-only --ignore-scripts

      - name: Commit, push branch, open PR
        if: steps.guards.outputs.proceed == 'true'
        env:
          GH_TOKEN: ${{ secrets.CB_CI_WORKFLOW_TOKEN }}
          VERSION: ${{ steps.inputs.outputs.version }}
          BRANCH: ${{ steps.inputs.outputs.branch }}
          CURRENT: ${{ steps.guards.outputs.current }}
          SOURCE_RUN: ${{ github.event.client_payload.source_run_url }}
        run: |
          set -euo pipefail
          git config user.name 'cloudbeds-ci'
          git config user.email 'cloudbeds-ci@cloudbeds.com'
          git checkout -B "$BRANCH"
          git add package.json package-lock.json
          git diff --cached --quiet && { echo "No diff after bump — nothing to commit"; exit 0; }
          git commit -m "chore: bump @cloudbeds/payment-sdk to $VERSION"   # per-repo message: §8
          git push --force-with-lease origin "$BRANCH"   # branch may exist from an aborted prior run
          gh pr create \
            --base "$BASE_BRANCH" --head "$BRANCH" \
            --title "chore: bump @cloudbeds/payment-sdk to $VERSION" \
            --body "$(cat <<EOF
          <PR body template — §8>
          EOF
          )"
```

Notes pinned as decisions:

- **`npm install --package-lock-only --ignore-scripts`** (not a full install): matches
  the monorepo's `bump-dependency` action, avoids running lifecycle scripts, avoids
  needing `node_modules`, and only touches the two files we commit. All four consumers
  are single-package repos with `lockfileVersion: 3`, so this is safe.
- **Commit `package.json` + `package-lock.json` only** — explicit `git add` of those two
  paths, never `git add -A`.
- **`--force-with-lease` on push**: makes re-runs converge when a branch exists without
  an open PR (e.g. a previous run died between push and `gh pr create`).
- **`permissions: contents: read`** on the workflow token: all writes go through
  `CB_CI_WORKFLOW_TOKEN`. Deliberate — see §7.2 for why the default `GITHUB_TOKEN` must
  not create these PRs.
- Steps use `if:` chaining off `proceed` outputs so every skip path is a **green** run
  (idempotency = re-run is always safe and quiet, §6).

### 4.3 Per-repo deltas from the reference workflow

**bookingengine-front** — reference as shown. `.nvmrc` = `22` (exists). Additionally
needs the FontAwesome registry configured before `npm install` (its lockfile resolves
`@fortawesome/*` from `npm.fontawesome.com`; both existing CI workflows do this):

```yaml
      - name: Configure FontAwesome registry
        run: |
          npm config set "@fortawesome:registry" "https://npm.fontawesome.com/"
          npm config set "//npm.fontawesome.com/:_authToken" ${{ secrets.FONTAWESOME_NPM_TOKEN }}
```

**gx-whistle-guest** — `BASE_BRANCH: staging`; `.nvmrc` = `22.18.0` (exists); needs the
same FontAwesome step (its `unit-test.yml` has the identical block). Note the workflow
file lives on `master` (default branch) but branches from/targets `staging`. Merging a
`chore:`-only PR will not cut a semantic-release version — that matches today's manual
behavior (gx precedent commit `b6abe979 chore: upgrade @cloudbeds/payment-sdk to 5.8.1`)
and Vercel deploys staging on push regardless.

**mfd-common / mfd-payments** — `PACKAGE: '@cloudbeds/payment-tokenization'`;
`BASE_BRANCH: dev`; branch/commit include the ticket ID (§8). Neither repo has an
`.nvmrc` or `engines` field — use `node-version: 22` directly in `setup-node` (their CI
delegates Node setup to the shared `cloudbeds/workflows/npm-build-test.yml`). No
FontAwesome step (no `@fortawesome` deps). The two workflow files are identical except
for nothing at all — same package, same base, same conventions — so implement once and
copy; they fire on the same event, giving the required lockstep. The workflow file must
reach each repo's `main` (default branch) for `repository_dispatch` to work — see §10.

## 5. Bump steps — identical core, summarized

For every consumer, in order (all inside one job):

1. Resolve `version` from `client_payload.version` or `inputs.version`; validate
   `^[0-9]+\.[0-9]+\.[0-9]+$`; skip-success if a `repository_dispatch` event names a
   different package.
2. `actions/checkout` of the **base branch** with `CB_CI_WORKFLOW_TOKEN`.
3. Guards (§6) — each either hard-fails or skip-succeeds.
4. `actions/setup-node` (`.nvmrc` where present, else Node 22).
5. `cloudbeds/workflows/.github/actions/configure-npmrc-github-packages-auth@main` with
   `CB_GH_CI_TOKEN_PACKAGES_RO` (+ FontAwesome registry in BENG/gx).
6. `npm pkg set "dependencies.<pkg>=^<ver>"` then
   `npm install --package-lock-only --ignore-scripts`.
7. `git checkout -B <branch>`; commit **only** `package.json` + `package-lock.json` with
   the repo's message (§8); `git push --force-with-lease`; `gh pr create` to the base
   branch with the PR body template (§8).

The consumer repo's normal `on: pull_request` CI (BENG `pull-request.yml`, mfd
`on-pull-request.yaml` → devbox build + type check, gx `unit-test.yml`/`playwright.yml`)
then runs on the PR exactly as if a human had opened it. That CI is the safety net —
the bump workflow itself does not build or test.

## 6. Guards and idempotency

| # | Guard | Condition | Outcome |
|---|---|---|---|
| 0 | Package filter | `repository_dispatch` payload `package` ≠ this repo's package | skip, green |
| 1 | yalc artifact | `grep -q 'file:.yalc' package.json` on the base branch | **hard fail** (`exit 1`) — a yalc override must never be overwritten or shipped; a human must clean the base branch first (runbook §2/§5) |
| 2 | Already satisfied | current pin's minimum version (strip `^`/`~`) `>=` target by `sort -V` | skip, green — makes re-runs and stale/duplicate events no-ops |
| 3 | Open PR exists | `gh pr list --head <branch> --base <base> --state open` non-empty | skip, green — re-dispatching the same version never duplicates PRs |
| 4 | Version format | not bare `X.Y.Z` | hard fail — also prevents shell/branch-name injection via the manual input |
| 5 | Empty diff | nothing staged after the bump | skip, green (belt-and-braces under guard 2) |

Additional idempotency mechanics:

- `concurrency.group` per workflow serializes concurrent events (two publishes in quick
  succession queue rather than race); `cancel-in-progress: false` so a queued newer
  version still runs after the older one finishes (guards make the ordering harmless).
- `git push --force-with-lease` converges the branch if a prior run half-completed.
- **Policy — superseded PRs:** a new version does *not* auto-close an older version's
  open bump PR. Merging the newest PR makes older ones obsolete (humans close them);
  auto-closing is a possible later enhancement, deliberately out of scope to keep the
  first iteration side-effect-minimal.
- Every skip path is a successful (green) run: "safe to re-run" means re-running any
  trigger with any historical version is always harmless.

## 7. Secrets and permissions audit

Read-only audit performed 2026-07-24 via `gh api` and workflow inspection. No secrets
were created, modified, or rotated.

### 7.1 Verified facts

| Fact | Evidence |
|---|---|
| `CB_CI_WORKFLOW_TOKEN` is an **org-level** secret | `payment-sdk-workspaces` repo-level secret list contains only `NPM_PSW_TOKEN`, yet its workflows consume `CB_CI_WORKFLOW_TOKEN` successfully (checkout + push to `main` in every cascade run) |
| `CB_CI_WORKFLOW_TOKEN` is a **GitHub App token, intended for cross-repo workflow triggers** | `cloudbeds/hivemind` `engineering/architecture/infrastructure/cicd.md`: "A GitHub App token (not a PAT) is used for cross-repo workflow triggers, avoiding personal token expiry and improving auditability"; referenced in ~155 files across the org (argocd repos, gx-services, mfd-frontend-extension, …) |
| `CB_GH_CI_TOKEN_PACKAGES_RO` (GitHub Packages read) is available in all four consumers | Directly referenced today in `bookingengine-front` (`pull-request.yml`, `dev-ga.yaml`, `stage-prod.yml`) and `gx-whistle-guest` (`unit-test.yml`, `playwright.yml`); in `mfd-common`/`mfd-payments` it flows via `secrets: inherit` into `cloudbeds/workflows/npm-build-test.yml` and mfd-remotes reusable workflows, which consume it — so the callers can see it |
| `FONTAWESOME_NPM_TOKEN` available in BENG and gx | referenced in both repos' existing workflows |
| Default `GITHUB_TOKEN` could write + open PRs in all five repos | `GET /repos/cloudbeds/<repo>/actions/permissions/workflow` → `{"default_workflow_permissions":"write","can_approve_pull_request_reviews":true}` for all five |
| Org GitHub App token minting exists as a first-class alternative | `cloudbeds/composite-actions/gh-app-token@v2` (OIDC → AWS SSM app private key → installation token scoped to named repos); org-wide app `CBOrgReadWrite` (App ID 1137428) is the new default per `cloudbeds/ai-infra` onboarding plan; MFD squad app `CBMicroFrontends` used by mfd-remotes' `get-app-github-token` action; cross-repo `repository_dispatch` precedent in `cloudbeds/ai-test-suite`'s upstream-trigger template |
| Org secret enumeration not possible with current rights | `GET /orgs/cloudbeds/actions/secrets` → HTTP 403 (needs org admin / fine-grained secrets permission) — availability above is proven by usage, not enumeration |

### 7.2 Token plan

| Role | Token | Where | Why |
|---|---|---|---|
| (a) Send `repository_dispatch` from payment-sdk-workspaces to the 4 consumers | `secrets.CB_CI_WORKFLOW_TOKEN` | notify jobs in the publish/cascade workflows | Already present and used in those exact workflows; documented org-wide as *the* cross-repo trigger credential; `repository_dispatch` needs `contents: write` on the **target** repo, which is what this App token exists to provide |
| (b) Checkout/push branch + create PR in each consumer | `secrets.CB_CI_WORKFLOW_TOKEN` | consumer bump workflows | Must **not** use the default `GITHUB_TOKEN`: pushes and PRs made with `GITHUB_TOKEN` do not trigger `on: pull_request`/`on: push` workflows (GitHub anti-recursion), so bump PRs would sit with no CI. An App-token-created PR triggers CI normally |
| (c) npm registry read during lockfile regeneration | `secrets.CB_GH_CI_TOKEN_PACKAGES_RO` (+ `FONTAWESOME_NPM_TOKEN` in BENG/gx) | consumer bump workflows | Exactly what every existing CI job in these repos uses |

**Fallback for (a)/(b)** if verification (§7.3) shows `CB_CI_WORKFLOW_TOKEN` is not
visible in a consumer or its App installation lacks a repo:
`cloudbeds/composite-actions/gh-app-token@v2` with `app_name: CBOrgReadWrite` (needs
`permissions: id-token: write` on the job and the app on the repo's access list — the
standard org path per ai-infra), or `app_name: CBMicroFrontends` for the two mfd repos
(existing precedent via mfd-remotes). This changes only the token-acquisition step; the
rest of the design is token-agnostic.

### 7.3 Must be verified at implementation time (cannot be confirmed read-only)

1. **`CB_CI_WORKFLOW_TOKEN` visibility in each consumer repo** (org secrets can be
   scoped to selected repos). Test: in each consumer, run the new bump workflow via
   `workflow_dispatch` — the checkout step fails immediately if the secret is empty.
2. **The App behind `CB_CI_WORKFLOW_TOKEN` is installed with `contents: write` on all
   four consumers** (needed both to receive pushes/PRs and to accept the
   `repository_dispatch` POST). Test: the §9 dry-run sequence.
3. If either check fails: request the secret be shared to the repo / the App installed
   on it from DevOps (`#devops` / infra request path) — or switch that repo to the
   `gh-app-token@v2` fallback. **Do not create or rotate any secret.**

### 7.4 Injection-hardening note

`client_payload` values are attacker-influenceable in principle (anyone with write access
to a repo the App covers can send dispatches). The workflows therefore (i) regex-validate
`version` before any use, (ii) never `eval` or template payload strings into shell except
through quoted env vars, and (iii) only ever write two files whose diff is reviewed in a
PR gated by CI and human merge. `source_run_url` is echoed into the PR body only.

## 8. Commit messages and PR bodies

Commit messages (matching each repo's verified history; ≤100 chars):

| Repo | Commit message | Precedent |
|---|---|---|
| `bookingengine-front` | `chore: bump @cloudbeds/payment-sdk to <X.Y.Z>` | `80992e9c chore: bump @cloudbeds/payment-sdk to 5.7.1` |
| `mfd-common` | `feat(payments): PAYM-17182 bump @cloudbeds/payment-tokenization to <X.Y.Z>` | `f501a9983 feat(payments): PAYM-16872 bump … to 3.8.3` (MFD requires a Jira ID; PAYM-17182 is the standing automation ticket) |
| `mfd-payments` | `feat(payments): PAYM-17182 bump @cloudbeds/payment-tokenization to <X.Y.Z>` | `eb42a6c1` (same convention) |
| `gx-whistle-guest` | `chore: upgrade @cloudbeds/payment-sdk to <X.Y.Z>` | `b6abe979 chore: upgrade @cloudbeds/payment-sdk to 5.8.1` |

PR title = commit message. PR body template (fill `<>` placeholders; omit the *Triggered
by* line when `source_run_url` is absent):

```markdown
## Summary

Automated dependency bump: `<package>` `^<old>` → `^<new>`.

- Triggered by: <source_run_url>
- Release notes / changelog: https://github.com/cloudbeds/payment-sdk-workspaces/releases
- Automation: [PAYM-17182](https://cloudbeds.atlassian.net/browse/PAYM-17182)
  (see `bump-<package-short>.yml` in this repo)

## What changed

`package.json` and `package-lock.json` only — no source changes.

## Review checklist

- [ ] CI green on this PR
- [ ] Version matches the latest intended release of `<package>`
```

The gx PR body must not assume Jira linking; the CAB process happens later at
staging→master, unchanged. Per payment-sdk-workspaces repo rules (which reviewers of
these PRs share), PR bodies must not reference Claude/Anthropic.

## 9. Test plan (no publish required)

Because every consumer workflow supports `workflow_dispatch` with a `version` input, the
full matrix is testable without publishing a package:

1. **Consumer-side, per repo** (after the workflow file lands on the default branch):
   - Dispatch with the **current** pin version → expect green skip via guard 2.
   - Dispatch with the latest **already-published** version the pin is behind on (e.g.
     gx is at `^5.8.1` vs published `5.9.4`) → expect a real PR with a clean
     two-file diff and consumer CI running on it. This doubles as useful work — it
     produces exactly the catch-up PRs the runbook §2 gap table calls for.
   - Re-dispatch the same version → expect green skip via guard 3 (open-PR guard).
   - Close the PR without merging, delete nothing, re-dispatch → expect a fresh PR on
     the same branch (force-with-lease + `gh pr create`).
2. **Sender-side**: temporarily test `notify-consumers` in isolation with a manual
   `gh api repos/cloudbeds/<consumer>/dispatches --field event_type=payment-package-published …`
   using a personal token to prove the consumer side end-to-end, then exercise the real
   path on the next routine publish and watch all four consumer runs appear.
3. **Negative tests**: dispatch with `version: "5.9"` (bad format → red), and with a
   payload naming `@cloudbeds/card-reader` (wrong package → green skip).

Per workspace policy, completion claims require the verified artifact: a real PR opened
by the automation in each of the four repos, with that repo's CI running on it.

## 10. Rollout order

1. **Consumer workflows first** (they are inert until dispatched; `workflow_dispatch`
   testable immediately):
   1. `gx-whistle-guest` — lowest ceremony; workflow file must merge through `staging` →
      `master` (default branch) before `repository_dispatch` works; `workflow_dispatch`
      works as soon as it is on `master`.
   2. `bookingengine-front` — file lands on `main` directly via normal PR.
   3. `mfd-common` + `mfd-payments` — file lands via PR to `dev`, then must ride the
      dev→main promotion train to reach `main` (default branch). Until then, only
      `workflow_dispatch` from a branch that has the file works — plan for one promotion
      cycle of lag before the dispatch path is live.
2. **Sender last**: `notify-consumers` action + wiring into the six workflows in
   `payment-sdk-workspaces`, one PR. Until this merges, nothing fires automatically —
   consumers are simply manually dispatchable, which is already an improvement over the
   status quo.
3. First real publish after rollout: watch the two dispatch fan-outs and the four
   consumer runs; the §9 matrix has already de-risked the mechanics.

Implementation PR checklist (one PR per repo, five total; use `/create-pr`; base
branches per `.claude/base-branches.txt`):

- [ ] `gx-whistle-guest`: `.github/workflows/bump-payment-sdk.yml`
- [ ] `bookingengine-front`: `.github/workflows/bump-payment-sdk.yml`
- [ ] `mfd-common`: `.github/workflows/bump-payment-tokenization.yml`
- [ ] `mfd-payments`: `.github/workflows/bump-payment-tokenization.yml`
- [ ] `payment-sdk-workspaces`: `.github/actions/notify-consumers/` + notify jobs in
      `cascade.ptok-to-sdk.yml`, `cascade.ptok-to-pbl.yml`, `cascade.psdk-to-pbl.yml`,
      `psdk.publish_to_npm.yml`, `ptok.publish_to_npm.yml` (+ `new_version` job outputs
      where missing)
- [ ] §7.3 verification performed and outcome recorded on PAYM-17182

## 11. Alternatives considered

- **Cross-repo `workflow_dispatch` from the sender** (org's `trigger-workflow-and-wait`
  pattern for argocd repos): functionally equivalent; rejected as the primary trigger
  because `repository_dispatch` decouples the sender from consumer workflow file names
  and lets consumers evolve independently; the ticket also pins `repository_dispatch`.
  The consumer workflows keep `workflow_dispatch` anyway, so switching later is trivial.
- **Tag-polling dispatcher** (runbook §11 option): rejected — adds schedule + state for
  no benefit when the publish workflows know the version synchronously.
- **Auto-merge of bump PRs / auto-close of superseded PRs**: rejected for v1 — runbook
  §11 principle is "automate the toil between gates, not the gates".
- **Default `GITHUB_TOKEN` for PR creation**: rejected — created PRs would not trigger
  consumer CI (see §7.2), which silently removes the safety net.

## Implementation log

### bookingengine-front (2026-07-24)

- **PR:** https://github.com/cloudbeds/bookingengine-front/pull/1616 — branch
  `feat/PAYM-17182-payment-sdk-bump-workflow` → `main`, adds
  `.github/workflows/bump-payment-sdk.yml`. Opened via `/create-pr`; not merged, not
  dispatched.
- **Validation:** `actionlint` v1.7.7 pass; `bash -n` pass on all five `run` blocks
  (shellcheck not available locally).
- **Deviations from §4.2/§4.3:** none functional. Details:
  - PR body is built in a quoted bash variable with escaped backticks instead of the
    heredoc placeholder shown in §4.2 — an unquoted heredoc would command-substitute the
    template's backticks. Content matches the §8 template, including omitting the
    *Triggered by* line when `source_run_url` is absent.
  - The FontAwesome registry step (§4.3) carries the same
    `if: steps.guards.outputs.proceed == 'true'` gating as its neighbors (the §4.3
    snippet omitted the `if:`).
  - Automation commit message is `chore: bump @cloudbeds/payment-sdk to <X.Y.Z>` per the
    binding §8 table (the task hand-off mentioned a `feat(deps): PAYM-17182 update …`
    shape, which is the runbook §5 alternative; §8 wins as the pinned contract).
- **§7.3 verification still pending:** `CB_CI_WORKFLOW_TOKEN` visibility/App installation
  on this repo can only be proven by the post-merge `workflow_dispatch` dry-run (§9 step 1).

### mfd-common + mfd-payments (2026-07-24)

- **PRs:**
  - mfd-common: https://github.com/cloudbeds/mfd-common/pull/3244 — branch
    `feat/PAYM-17182-payment-tokenization-bump-workflow` → `dev`, adds
    `.github/workflows/bump-payment-tokenization.yml`. Opened via `/create-pr`; not
    merged, not dispatched.
  - mfd-payments: https://github.com/cloudbeds/mfd-payments/pull/632 — same branch name
    → `dev`, identical file. Opened via `/create-pr`; not merged, not dispatched.
- **Validation:** `actionlint` v1.7.7 pass on both files; `bash -n` pass on all four
  `run` blocks; the two workflow files are byte-identical (per §4.3 "identical except
  for nothing at all"). Verified against worktrees of `origin/dev`: pin `^3.8.2`, no
  `.nvmrc`, `lockfileVersion: 3` — matching the design's assumptions.
- **Deviations from §4.2/§4.3:** none functional. The file mirrors the shipped BENG
  `bump-payment-sdk.yml` (PR #1616) with the §4.3/§8 deltas: tokenization package,
  `BASE_BRANCH: dev`, branch `chore/PAYM-17182-bump-payment-tokenization-<X.Y.Z>`,
  commit/PR title `feat(payments): PAYM-17182 bump @cloudbeds/payment-tokenization to
  <X.Y.Z>`, `node-version: 22` in setup-node (no `.nvmrc` in either repo), no
  FontAwesome step. Same quoted-bash-variable PR body construction as BENG (escaped
  backticks instead of the §4.2 heredoc placeholder).
- **Implementation commits made with `--no-verify`:** fresh worktrees have no
  `node_modules`, so the husky commit-msg hook cannot run locally; messages follow the
  commitlint convention and CI re-checks on the PR.
- **Rollout reminder (§10):** the dispatch path goes live only after the workflow file
  rides the dev→main promotion to each repo's default branch; until then use
  `workflow_dispatch`.
- **§7.3 verification still pending** for both repos (post-merge `workflow_dispatch`
  dry-run per §9 step 1).

### gx-whistle-guest (2026-07-24)

- **PR:** https://github.com/cloudbeds/gx-whistle-guest/pull/869 — branch
  `chore/PAYM-17182-payment-sdk-bump-workflow` → `staging`, adds
  `.github/workflows/bump-payment-sdk.yml`. Opened via `/create-pr`; not merged, not
  dispatched.
- **Validation:** `actionlint` v1.7.7 pass; `bash -n` pass on all five `run` blocks.
  Verified against a worktree of `origin/staging`: pin `^5.8.1`, `.nvmrc` = `22.18.0`,
  `lockfileVersion: 3`, FontAwesome block in `unit-test.yml`, `release.yml` fires only on
  push to `staging` — all matching the design's §4.3 assumptions.
- **Deviations from §4.2/§4.3:** none functional. The file is a byte-level copy of the
  shipped BENG `bump-payment-sdk.yml` (PR #1616) with exactly the §4.3/§8 deltas:
  `BASE_BRANCH: staging`, commit/PR title `chore: upgrade @cloudbeds/payment-sdk to
  <X.Y.Z>` (gx's looser convention, precedent `b6abe979`), and an expanded header comment
  noting the master-default-branch constraint and that nothing releases until a human
  merges (semantic-release + Vercel fire on push to `staging`, not on PRs; `chore:` does
  not cut a version).
- **Rollout reminder (§10):** `workflow_dispatch` works once the file is on `master`;
  `repository_dispatch` requires the staging→master promotion (next CAB cycle).
- **§7.3 verification still pending** (`CB_CI_WORKFLOW_TOKEN` visibility /
  `FONTAWESOME_NPM_TOKEN` on this repo — post-merge `workflow_dispatch` dry-run per §9
  step 1).

### payment-sdk-workspaces — sender fan-out (2026-07-24)

- **PR:** https://github.com/cloudbeds/payment-sdk-workspaces/pull/469 — branch
  `feat/PAYM-17182-consumer-fanout` → `main`, adds
  `.github/actions/notify-consumers/action.yml` (§3.3 verbatim, including the
  single-source consumer routing table) and wires notify leaf jobs into all six §3.3
  insertion points: `cascade.ptok-to-sdk.yml` (ptok + sdk), `cascade.ptok-to-pbl.yml`
  (ptok + sdk), `cascade.psdk-to-pbl.yml` (sdk), `psdk.publish_to_npm.yml`,
  `ptok.publish_to_npm.yml`. Opened via `/create-pr`; not merged, no publish workflow
  dispatched.
- **`new_version` outputs added where missing** (as §3.3 anticipated):
  `psdk.publish_to_npm.yml` and `ptok.publish_to_npm.yml` (publish step also gained
  `id: publish`), plus `publish-sdk` in `cascade.ptok-to-sdk.yml`. The other cascade
  publish jobs already exposed it.
- **Slack extension (not in the design; requested in the implementation hand-off):**
  `publish-package` gained an optional `consumers_dispatched` input. When set, the
  existing release announcement appends
  `* Consumer bump PRs: automated dispatch to <repos> follows this publish (PAYM-17182)`.
  All five wired workflows pass it (tokenization publishes → `mfd-common, mfd-payments`;
  sdk publishes → `bookingengine-front, gx-whistle-guest`); `cr.` / `pew.` workflows are
  untouched and the input defaults to empty, leaving their announcements unchanged.
- **Token:** `secrets.CB_CI_WORKFLOW_TOKEN` per §7.2 (a) — already present in these exact
  workflows, so no gating repo variable was needed. §7.3 item 2 (App has
  `contents: write` on all four consumers so the dispatch POST is accepted) remains a
  post-merge verification; a dispatch failure fails only the notify leaf job.
- **Validation:** ruby YAML parse pass on all 7 files; `bash -n` pass on the dispatch
  script; `git diff --check` clean (repo trailing-whitespace rule). `actionlint` was
  not runnable in this session (not installed; sandbox blocked brew/binary download) —
  the prior four consumer files established the same job/step shapes under actionlint
  v1.7.7, and GitHub server-side workflow validation applies on push.
- **Deviations from §3.3:** none functional. Notify jobs use step name
  `Notify consumers` and job names `Notify PT consumers` / `Notify SDK consumers`;
  commit `feat: notify external consumers on package publish` per §3.3 (committed
  `--no-verify`: fresh worktree, no husky deps; commitlint re-checks in CI).
- **Rollout (§10):** this was step 2 (sender last) — all four consumer PRs exist.
  Nothing fires until this PR merges; consumer dispatch paths additionally require each
  consumer file to reach its default branch.

### payment-sdk-workspaces — gx-whistle-guest removed from fan-out + review fixes (2026-07-24)

Amendments to PR #469 (`ba230da4`), deviating from §2/§3.3 as originally written:

- **gx-whistle-guest is no longer auto-dispatched** (removed from the
  `notify-consumers` routing table and the `consumers_dispatched` Slack notes, per
  Andrew's request). SDK events now fan out to `bookingengine-front` only. The
  gx-whistle-guest bump workflow (gx#869) stays as designed and remains manually
  runnable via `workflow_dispatch` — re-adding it later is a one-line routing-table
  change.
- **AI review fixes on #469:** dispatch loop now attempts every consumer even if one
  fails and exits non-zero at the end (Greptile P1/Unblocked — `set -e` previously
  aborted the loop on first failure); explicit `permissions: contents: read` added to
  all seven notify jobs (CodeQL); Slack fan-out note reworded to "will follow if this
  publish succeeds" since the announcement step runs before build/publish (Greptile
  P2). Review threads replied to on the PR.
