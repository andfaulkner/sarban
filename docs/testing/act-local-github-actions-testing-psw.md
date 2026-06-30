# Setting Up `act` for Local GitHub Actions Testing in payment-sdk-workspaces

## Background

payment-sdk-workspaces has 13 GitHub Actions workflows and 8 composite actions covering CI checks, package publishing, deployment, and cascade releases. Testing workflow changes currently requires pushing to GitHub and waiting for CI, creating a slow feedback loop. [`act`](https://github.com/nektos/act) runs GitHub Actions locally in Docker containers, enabling faster iteration.

This plan covers installation, configuration, and a tiered approach to which workflows are worth running locally vs. which ones depend on infrastructure that can't be replicated.

## Prerequisites

- Docker Desktop running (already confirmed)
- Homebrew installed
- A GitHub Personal Access Token (classic) with `read:packages` scope for GitHub Packages npm registry access

## Step 1: Install `act`

```bash
brew install act
```

On first run, `act` prompts for a default Docker image size. Choose **Medium** (`catthehacker/ubuntu:act-22.04`) as a balance between size and compatibility. The large image is ~12GB and rarely needed.

## Step 2: Configure `act` in payment-sdk-workspaces

### 2a. Create `.actrc`

This file sets default flags so you don't repeat them on every invocation.

```bash
# repos/payment-sdk-workspaces/.actrc
--platform ubuntu-latest=catthehacker/ubuntu:act-22.04
--platform x1-core=catthehacker/ubuntu:act-22.04
--platform x8-core=catthehacker/ubuntu:act-22.04
```

The Cloudbeds custom runners (`x1-core`, `x8-core`) are just ubuntu runners with different core counts. Mapping them to the standard act image works for local testing since we don't need the parallelism.

### 2b. Create `.secrets` file

This file provides secrets that workflows reference. **Never commit this file.**

```bash
# repos/payment-sdk-workspaces/.secrets
CB_GH_CI_TOKEN_PACKAGES_RO=ghp_YOUR_TOKEN_HERE
CB_CI_WORKFLOW_TOKEN=ghp_YOUR_TOKEN_HERE
GITHUB_TOKEN=ghp_YOUR_TOKEN_HERE
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/PLACEHOLDER
```

Verify `.secrets` is already in `.gitignore`. If not, add it.

For `CB_GH_CI_TOKEN_PACKAGES_RO`, use a PAT (classic) with `read:packages` scope. This is needed for `npm ci` to install private `@cloudbeds/*` packages from GitHub Packages.

For `SLACK_WEBHOOK_URL`, use a placeholder value — the Slack notification steps will fail gracefully and that's fine for local testing.

### 2c. Create `.vars` file (optional)

If any workflows reference `vars.*`, supply them here. Currently none of the PSW workflows use repository variables, so this can be skipped.

### 2d. Update `.gitignore`

Ensure these entries exist:

```
.secrets
.vars
```

## Step 3: Workflow Feasibility Assessment

### Tier 1 — Run locally, high value

| Workflow | File | What it does | Local feasibility |
|----------|------|--------------|-------------------|
| Pre-merge checks | `on-push-or-pull-request-to-main.yml` | commit-lint, lint, tests, build | Fully feasible. This is the primary target. |

**This is the workflow you'll use most.** It runs the same checks as the CI pipeline on PRs: commit linting, ESLint, Jest tests (with Playwright for some), and full Turborepo build. Running it locally before pushing saves a full CI round-trip.

**Known issues to address:**
- The `tests` job installs Playwright (`npx playwright install --with-deps chromium`). This works in the act container but adds ~1min to each run. Consider skipping for fast iteration (see usage examples below).
- The `build` job installs `@rspack/binding-linux-x64-gnu` explicitly — this is correct behavior inside the Linux Docker container act uses, so no changes needed.
- The external composite action `cloudbeds/workflows/.github/actions/configure-npmrc-github-packages-auth@main` configures `.npmrc` for GitHub Packages. `act` can fetch this action from GitHub if `GITHUB_TOKEN` is provided, but if it fails, create a local workaround (see Troubleshooting below).

### Tier 2 — Partially runnable (publish workflows, dry-run only)

| Workflow | File | What it does | Local feasibility |
|----------|------|--------------|-------------------|
| Publish payment-sdk | `psdk.publish_to_npm.yml` | lint, test, version bump, build, publish | Can run lint+test+build. Actual publish would fail (and you don't want it to succeed locally). |
| Publish payment-tokenization | `ptok.publish_to_npm.yml` | Same as above | Same as above |
| Publish card-reader | `cr.publish_to_github_packages.yml` | lint, test, build, version bump, publish | Same, but has its own inline steps instead of using the shared publish-package action |

For Tier 2 workflows, use `act` with `--job` to run only the jobs you want (e.g., skip the publish step), or use `--dry-run` to validate the workflow syntax without executing.

### Tier 3 — Not feasible locally

| Workflow | File | Why it can't run locally |
|----------|------|--------------------------|
| Release PBL | `pay-by-link--release-stage-prod.yml` | AWS OIDC authentication, S3 deploy, CloudFront invalidation, environment protection rules |
| Rollback PBL | `pay-by-link--rollback.yml` | Same as above |
| Release PEW | `pew.release-stage-prod.yml` | Same as above |
| Cascade SDK->PBL | `cascade.psdk-to-pbl.yml` | Chains publish + deploy; deploy portion needs AWS |
| Cascade PT->PBL | `cascade.ptok-to-pbl.yml` | Same |
| Cascade PT->SDK | `cascade.ptok-to-sdk.yml` | Pushes version bumps to main — side effects you don't want locally |
| AI PR Review | `on-pull-request-created.yaml` | Delegates to external reusable workflow (`cloudbeds/ai-pr-reviewer`) — `act` has limited support for reusable workflows from other repos |
| Generate Actions doc | `on-push-github-actions-create-doc.yaml` | Delegates to external reusable workflow (`cloudbeds/mfd-remotes`) |
| Unpublish | `unpublish.yml` | Destructive action against npm registry — should never run locally |

## Step 4: Usage Examples

### Run the full pre-merge checks (the main use case)

```bash
cd repos/payment-sdk-workspaces

# Simulate a push to main (runs all jobs in the workflow)
act push -W .github/workflows/on-push-or-pull-request-to-main.yml --secret-file .secrets

# Simulate a pull request to main
act pull_request -W .github/workflows/on-push-or-pull-request-to-main.yml --secret-file .secrets
```

### Run a single job from pre-merge checks

```bash
# Just lint
act push -W .github/workflows/on-push-or-pull-request-to-main.yml --secret-file .secrets -j lint-code

# Just tests
act push -W .github/workflows/on-push-or-pull-request-to-main.yml --secret-file .secrets -j tests

# Just build
act push -W .github/workflows/on-push-or-pull-request-to-main.yml --secret-file .secrets -j build
```

### Dry-run a publish workflow (validate syntax, don't execute)

```bash
act workflow_dispatch -W .github/workflows/psdk.publish_to_npm.yml --secret-file .secrets --dry-run
```

### Run publish workflow up to the build step (skip actual publish)

```bash
# Run only the lint+test+build part of the publish workflow
act workflow_dispatch -W .github/workflows/cr.publish_to_github_packages.yml \
  --secret-file .secrets \
  --input version_type=patch \
  -j publish
```

Note: with the `publish-package` composite action, the publish step is at the end. You may want to use `act` with `--no-cache-server` and stop it manually after the build step, or use `--dry-run` to validate structure.

### List all available workflows and their events

```bash
act -l
```

## Step 5: Troubleshooting

### External composite actions fail to resolve

If `act` can't fetch `cloudbeds/workflows/.github/actions/configure-npmrc-github-packages-auth@main`, the `.npmrc` setup will fail and `npm ci` won't authenticate to GitHub Packages.

**Workaround:** Create a local `.npmrc` in the repo root before running `act`:

```bash
# Create .npmrc manually (equivalent to what the composite action does)
echo "//npm.pkg.github.com/:_authToken=YOUR_TOKEN" > .npmrc
echo "@cloudbeds:registry=https://npm.pkg.github.com" >> .npmrc
```

Then run `act` with `--use-new-action-cache` to improve action resolution:

```bash
act push -W .github/workflows/on-push-or-pull-request-to-main.yml \
  --secret-file .secrets \
  --use-new-action-cache
```

### Playwright installation is slow

The test job installs Playwright browsers on every run (~1 min). For fast iteration when you're only changing non-test code:

```bash
# Skip the tests job, run only lint and build
act push -W .github/workflows/on-push-or-pull-request-to-main.yml \
  --secret-file .secrets \
  -j lint-code -j build
```

### `actions/upload-artifact` / `download-artifact` don't work

`act` has limited support for artifact actions. Workflows that pass build artifacts between jobs (PBL release, PEW release, cascade workflows) won't work correctly. This only affects Tier 3 workflows — the Tier 1 pre-merge checks workflow doesn't use artifacts.

If needed, `act` supports `--artifact-server-path` to enable a local artifact server:

```bash
act push -W .github/workflows/on-push-or-pull-request-to-main.yml \
  --secret-file .secrets \
  --artifact-server-path /tmp/act-artifacts
```

### Node.js version mismatch

The workflows use `.nvmrc` (currently Node 24.11.1). The `actions/setup-node` action should handle this inside the act container. If it doesn't, pass the node version as an env var:

```bash
act push -W .github/workflows/on-push-or-pull-request-to-main.yml \
  --secret-file .secrets \
  --env NODE_VERSION=24.11.1
```

### Container disk space

Docker images for `act` can be large. Monitor disk usage:

```bash
docker system df
docker image ls | grep act
```

## Step 6: Integration with Development Workflow

### When to use `act` vs. pushing to CI

| Scenario | Recommendation |
|----------|----------------|
| Editing workflow YAML files | Use `act` with `--dry-run` and then a full run |
| Editing composite action files | Use `act` to test the full workflow that uses the action |
| Changing application code (pre-PR) | Use `act -j lint-code -j tests` for fast local validation |
| Modifying deployment workflows | Don't use `act` — test on GitHub with a draft PR |
| Debugging CI failures | Use `act` to reproduce locally, then fix and verify |

### Suggested `psw` alias

Consider adding to the `./psw` CLI:

```bash
# Quick CI check using act
./psw ci     # runs pre-merge checks locally via act
./psw ci:lint   # runs just the lint job
./psw ci:test   # runs just the test job
./psw ci:build  # runs just the build job
```

## Appendix: Workflow Inventory

| # | Workflow | Event | Jobs | External Dependencies |
|---|----------|-------|------|-----------------------|
| 1 | Pre-merge checks | push, pull_request (main) | commit-lint, lint-code, tests, build | configure-npmrc (cloudbeds/workflows), Playwright |
| 2 | AI PR Review | pull_request, issue_comment | ai-review | Reusable workflow (cloudbeds/ai-pr-reviewer) |
| 3 | Publish SDK | workflow_dispatch | publish | publish-package action, configure-npmrc, Slack |
| 4 | Publish PT | workflow_dispatch | publish | publish-package action, configure-npmrc, Slack |
| 5 | Publish Card Reader | workflow_dispatch | publish | configure-npmrc, increment-version action, Slack |
| 6 | Release PBL | workflow_dispatch | build, stage-ga, prod-ga | AWS OIDC, S3, CloudFront, pbl.build/release actions |
| 7 | Rollback PBL | workflow_dispatch | validate, build, stage-ga, prod-ga, notify | AWS OIDC, S3, CloudFront, Slack |
| 8 | Release PEW | workflow_dispatch | build, stage-ga, prod-ga, publish | AWS OIDC, S3, CloudFront, pew.build/release actions |
| 9 | Unpublish | workflow_dispatch | unpublish | npm registry (destructive) |
| 10 | Generate Actions doc | push (main, .github paths) | generate-actions-doc | Reusable workflow (cloudbeds/mfd-remotes) |
| 11 | Cascade SDK->PBL | workflow_dispatch | publish-sdk, bump, build-pbl, stage, prod | Combines #3 + #6 |
| 12 | Cascade PT->PBL | workflow_dispatch | publish-pt, bump-sdk, publish-sdk, bump-pbl, build, stage, prod | Combines #4 + #3 + #6 |
| 13 | Cascade PT->SDK | workflow_dispatch | publish-pt, bump-sdk, publish-sdk | Combines #4 + #3 |

## Appendix: Composite Actions Inventory

| Action | Purpose | Used by workflows |
|--------|---------|-------------------|
| `publish-package` | Full lint/test/build/publish pipeline | #3, #4, #11, #12, #13 |
| `pbl.build` | Build PBL artifact | #6, #7, #11, #12 |
| `pbl.release` | Deploy PBL to S3/CloudFront | #6, #7, #11, #12 |
| `pew.build` | Build PEW artifact | #8 |
| `pew.release` | Deploy PEW to S3/CloudFront | #8 |
| `bump-dependency` | Bump a dependency version in a consumer package | #11, #12, #13 |
| `increment-version` | Version bump, commit, tag, push | #5, #6, #8, publish-package |
| `npm-install-build` | Install deps, lint, test, build a single package | (available but not currently referenced by any workflow) |
