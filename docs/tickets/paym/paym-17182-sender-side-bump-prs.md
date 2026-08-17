# PAYM-17182 — Sender-side consumer bump PRs (context + task spec)

> Handoff document for a fresh Claude Code session. Captures everything learned in the
> 2026-08-05/06 "[BUMP WORKFLOW] Fix bump workflow" session and specifies the next change:
> make the payment-sdk-workspaces notify jobs open the consumer bump PRs **directly**,
> instead of relying on `repository_dispatch` + consumer-side workflows.
>
> Companion prompt: `docs/prompts/paym-17182-2026-08-06-prompt.md`
> Prior design doc: `docs/tickets/paym/paym-17182-automation-design.md` (the original
> dispatch-based architecture — this task deliberately deviates from its §2/§11)
> Runbook: `docs/reference/payment-sdk-tokenization-release-runbook.md`
> Ticket: [PAYM-17182](https://cloudbeds.atlassian.net/browse/PAYM-17182)

## 1. The task (verbatim user request)

> Get these steps ("Notify PT Consumers" and "Notify SDK Consumers") to create PRs in all
> repos that receive the message, which bump the version in those repos.

Both jobs use the same composite action (`.github/actions/notify-consumers/action.yml` in
`cloudbeds/payment-sdk-workspaces`), so one action rewrite covers both. §6 below is the
worked-out implementation spec.

## 2. How the automation works today (post-2026-08-05 fixes, all merged)

Publishing `@cloudbeds/payment-tokenization` (PT) or `@cloudbeds/payment-sdk` (SDK) from
payment-sdk-workspaces triggers a leaf "notify" job that sends `repository_dispatch`
(event `payment-package-published`, payload `{package, version, source_repo,
source_run_url}`) to each consumer repo. Consumer repos have a bump workflow that listens
for the event, bumps the dependency pin, regenerates the lockfile, and opens a PR.

Routing (lives ONLY in the notify-consumers action):

| Package | Consumers | Consumer workflow | PR base |
|---|---|---|---|
| `@cloudbeds/payment-tokenization` | mfd-common, mfd-payments | `.github/workflows/bump-payment-tokenization.yml` | `dev` |
| `@cloudbeds/payment-sdk` | bookingengine-front | `.github/workflows/bump-payment-sdk.yml` | `main` |

gx-whistle-guest has the same workflow (PR gx#869, unmerged as of writing) but was
deliberately removed from auto-dispatch; manual-only.

The 8 notify jobs live in 6 payment-sdk-workspaces workflows:
`cascade.ptok-to-pbl.yml` (PT+SDK), `cascade.ptok-to-sdk.yml` (PT+SDK),
`cascade.psdk-to-pbl.yml` (SDK), `cascade.psdk-to-pew.yml` (SDK),
`ptok.publish_to_npm.yml` (PT), `psdk.publish_to_npm.yml` (SDK).
Job names: "Notify PT consumers" / "Notify SDK consumers". All are leaf jobs — a notify
failure never blocks the publish/deploy chain.

## 3. Incident history (why the 2026-08-05 fixes exist)

First real run of the fan-out
([run 31026085757](https://github.com/cloudbeds/payment-sdk-workspaces/actions/runs/31026085757),
Cascade PT 3.8.6 → SDK 5.9.7 → PBL) failed. Two independent root causes:

1. **`gh api --field` treats `@`-prefixed values as read-from-file directives.** Both
   package names are `@cloudbeds/...`, so every dispatch died client-side with
   `error parsing "client_payload[package]" value: open cloudbeds/payment-tokenization:
   no such file or directory`. Fix: `--raw-field`.
2. **The app behind the org secret `CB_CI_WORKFLOW_TOKEN` lacks write access on
   bookingengine-front.** BENG's bump workflow failed at `git push` with 403
   ([run 31027236510](https://github.com/cloudbeds/bookingengine-front/actions/runs/31027236510)).
   `repository_dispatch` also needs `contents:write` on the *target* repo, so the same
   token couldn't dispatch to BENG either. Fix: mint a repo-scoped token from the
   org-installed **CBOrgReadWrite** GitHub App via `cloudbeds/composite-actions/gh-app-token`.

## 4. PRs from the 2026-08-05 session (all outcomes)

| PR | Status | Content |
|---|---|---|
| [payment-sdk-workspaces#475](https://github.com/cloudbeds/payment-sdk-workspaces/pull/475) | **MERGED** 2026-08-05 | notify-consumers action: `--raw-field`; 3-step structure (resolve consumers → mint CBOrgReadWrite token scoped to consumer repos → dispatch); all 8 notify jobs get `id-token: write` + `runs-on: x1-core`, `GITHUB_TOKEN` input removed. Branch `feat/PAYM-17182-consumer-fanout` (deleted on merge). |
| [bookingengine-front#1630](https://github.com/cloudbeds/bookingengine-front/pull/1630) | **MERGED** | bump-payment-sdk.yml: CBOrgReadWrite app token for checkout/guards/push/PR-create; `id-token: write`; `runs-on: x1-core`. |
| [mfd-common#3291](https://github.com/cloudbeds/mfd-common/pull/3291) | **MERGED** (to `dev`) | Same app-token hardening in bump-payment-tokenization.yml. |
| [mfd-payments#640](https://github.com/cloudbeds/mfd-payments/pull/640) | **MERGED** (to `dev`) | Identical to mfd-common. |
| payment-sdk-workspaces#474, bookingengine-front#1629 | CLOSED | Superseded (same fixes moved to canonical `feat/PAYM-17182-*` branch names at user request). |
| [mfd-common#3290](https://github.com/cloudbeds/mfd-common/pull/3290), [mfd-payments#639](https://github.com/cloudbeds/mfd-payments/pull/639) | CLOSED unmerged | Manual PT 3.8.6 bump PRs (interim recovery; user rejected manual bumps). mfd pins remain `^3.8.3` as of writing. |

All four merged PRs also pin `gh-app-token` to the commit SHA of `v2`
(`0c6d83217fd76ce6f06827ca98a1c5254f513bfd # v2`) — the single Greptile P2 finding, same
on all four PRs (mutable tag on a credential-minting action; GitHub hardening guidance:
<https://docs.github.com/en/actions/security-guides/security-hardening-for-github-actions#using-third-party-actions>).

## 5. Verified facts (hard-won; trust these)

- **End-to-end proof on BENG (2026-08-05 18:12 UTC):** after the merges, SDK 5.9.8
  published → notify job dispatched successfully → BENG bump workflow ran via
  `repository_dispatch` and auto-created
  [bookingengine-front#1632](https://github.com/cloudbeds/bookingengine-front/pull/1632)
  (`chore: bump @cloudbeds/payment-sdk to 5.9.8`). This empirically proves:
  CBOrgReadWrite mints on BENG, has `contents:write` **and** `pull-requests:write` there,
  the `x1-core` runner group covers BENG, and the AWS OIDC trust accepts these repos.
- **CBOrgReadWrite** (app id 1137428) is org-installed ("no additional access grants
  needed" — cloudbeds/ai-infra onboarding docs). It is hardcoded in
  `composite-actions/gh-app-token`'s `resolve-app.sh` with role
  `arn:aws:iam::048781935247:role/GH-ORG-OIDC-READ-WRITE`; only `app_name: CBOrgReadWrite`
  + `repositories: '["repo1","repo2"]'` inputs are needed. Callers need
  `permissions: id-token: write` and should run on org self-hosted runners
  (`x1-core` — every existing gh-app-token usage does; hosted-runner OIDC is unproven).
- **`repository_dispatch` only triggers workflow files on the consumer's DEFAULT branch.**
  mfd-common/mfd-payments default is `main`, but their bump workflow (and its token fix)
  merged to `dev` → the dispatch path there is dead until the next dev→main promotion.
  **`workflow_dispatch` has the same constraint** (the API 404s for workflows not
  registered on the default branch) — so there is currently NO way to trigger the mfd bump
  workflows at all. This is the main motivation for sender-side PR creation.
- `gh api --field` vs `--raw-field`: any value starting with `@` must use `--raw-field`.
- payment-sdk-workspaces repo rule: **never reference Claude/Anthropic in commit messages
  or PRs** (Co-Authored-By trailer is established precedent in git history, keep it).
  Conventional commits; lines ≤100 chars; monorepo-wide changes use no scope (`fix: ...`).
- Commit/branch conventions per consumer (from the design doc §8, verified against repo
  history):
  - BENG: branch `chore/bump-payment-sdk-<X.Y.Z>`, commit/PR title
    `chore: bump @cloudbeds/payment-sdk to <X.Y.Z>`.
  - mfd-common/mfd-payments: branch `chore/PAYM-17182-bump-payment-tokenization-<X.Y.Z>`,
    commit/PR title `feat(payments): PAYM-17182 bump @cloudbeds/payment-tokenization to <X.Y.Z>`.
- Consumer bump mechanics (proven in consumer workflows):
  `npm pkg set "dependencies.<pkg>=^<ver>"` then
  `npm install --package-lock-only --ignore-scripts`; commit ONLY package.json +
  package-lock.json; all four consumers are single-package repos, lockfileVersion 3.
- Guards (ported from consumer workflows; every skip is a green run):
  0 package filter; 1 `file:.yalc` in package.json → hard fail; 2 current pin ≥ target
  (`sort -V`) → skip; 3 open PR for the same head branch → skip; 4 version regex
  `^[0-9]+\.[0-9]+\.[0-9]+$` → hard fail; 5 empty diff → skip.
- npm auth: `@cloudbeds` scope needs `CB_GH_CI_TOKEN_PACKAGES_RO` (available in PSW —
  already used by its workflows, e.g. via
  `cloudbeds/workflows/.github/actions/configure-npmrc-github-packages-auth@main`).
  BENG's lockfile also resolves `@fortawesome/*` from `npm.fontawesome.com`;
  `FONTAWESOME_NPM_TOKEN` is a **BENG repo-level secret — its availability in
  payment-sdk-workspaces is UNVERIFIED** (PSW repo secrets: only `NPM_PSW_TOKEN`; the org
  secret list visible to BENG did not include FontAwesome). It is unclear whether
  `--package-lock-only` for a payment-sdk-only bump actually needs the FA registry;
  handle it as optional and fail-soft per-repo.
- Slack release note: `publish-package` action input `consumers_dispatched` (set by all
  wired workflows) appends
  `* Consumer bump PRs: automated dispatch to <repos> will follow if this publish succeeds (PAYM-17182)`
  to the release announcement (`.github/actions/publish-package/action.yml` ~lines 33-36,
  102-105). Wording must change when dispatch is replaced by direct PR creation.
- Local checkouts (this machine): the repo lives at
  `~/projects/cloudbeds/repos/payment-sdk-workspaces` (main checkout — often on a feature
  branch with uncommitted changes; do NOT disturb; stash-dance or use a worktree).
  A leftover worktree exists at `~/projects/cloudbeds/repos/payment-sdk-workspaces-wt-paym17182`
  (was on `feat/PAYM-17182-consumer-fanout`, now merged/deleted remotely — safe to reuse
  after `git fetch` + reset to a new branch off `origin/main`).
  Base branches: payment-sdk-workspaces=main, bookingengine-front=main, mfd-*=dev
  (`.claude/base-branches.txt`).
- User preferences established this session: reuse canonical `PAYM-17182`-prefixed branch
  names for this work; use the `/create-pr` skill for PRs; AI review findings get fixed,
  replied to, and their threads resolved; flaky CI jobs (job dies mid-run, no test
  output, workflow-only diff) get re-run once before deeper investigation.

## 6. Implementation spec — sender-side bump PRs

Rewrite `.github/actions/notify-consumers/action.yml` so that, instead of sending
`repository_dispatch`, it **directly opens the bump PR in each consumer repo**. The
`repository_dispatch` send is REMOVED (consumer workflows stay in place as the manual
`workflow_dispatch` recovery path — do not touch the consumer repos). Keep the action
path (`notify-consumers`) to limit churn, but update its `name:`/`description:` and the
job/step display names (e.g. "Notify PT consumers" → "Open PT consumer bump PRs").

New inputs: keep `package_npm_name`, `new_version`, `github_app_name`
(default `CBOrgReadWrite`); add `GITHUB_PACKAGES_TOKEN` (required) and
`FONTAWESOME_NPM_TOKEN` (optional, fail-soft).

Composite steps:

1. **Resolve consumers** (id: consumers) — same routing case statement; validate version
   regex; output `consumers` (space-separated) and `repos_json` (JSON array via
   `printf '%s\n' $CONSUMERS | jq -R . | jq -cs .`); empty-consumer case outputs `[]` and
   skips everything downstream (green run).
2. **Mint app token** — `cloudbeds/composite-actions/gh-app-token@0c6d83217fd76ce6f06827ca98a1c5254f513bfd # v2`
   with `app_name: ${{ inputs.github_app_name }}`, `repositories: <repos_json>`.
   (Keep the SHA pin — it was a security-review finding.)
3. **Set up Node** — `actions/setup-node@v4`, `node-version: 22` (consumers have no
   common `.nvmrc`; 22 matches all four).
4. **Configure GitHub Packages npm auth** —
   `cloudbeds/workflows/.github/actions/configure-npmrc-github-packages-auth@main` with
   `GITHUB_PACKAGES_TOKEN` input.
5. **Open bump PRs** (single bash step, `GH_TOKEN` = app token). `gh auth setup-git`
   once so git clone/push authenticate via the app token. Then per consumer, inside an
   isolated subshell so one repo's failure doesn't stop the loop (track `FAILED=1`,
   `exit $FAILED` at the end; error message should point at the consumer repo's
   `workflow_dispatch` recovery path):
   - Per-repo config (case statement): BASE (dev|main), BRANCH, TITLE (conventions in §5),
     NEED_FA (bookingengine-front only).
   - `git clone --depth 1 --branch $BASE https://github.com/cloudbeds/$repo.git <tmpdir>`
     (mktemp -d; rm -rf on exit — x1-core runners are persistent machines).
   - Guards 1-3 from §5 (yalc → hard fail; pin already ≥ version → green skip; open PR on
     `$BRANCH` → green skip; use `gh pr list --repo cloudbeds/$repo --head $BRANCH
     --base $BASE --state open`).
   - If NEED_FA and FONTAWESOME_NPM_TOKEN non-empty: `npm config set` the
     `@fortawesome:registry` + authToken (user-level config is fine).
   - `npm pkg set` + `npm install --package-lock-only --ignore-scripts`.
   - `git config user.name 'cloudbeds-ci'` / `user.email 'cloudbeds-ci@cloudbeds.com'`;
     `git checkout -B $BRANCH`; `git add package.json package-lock.json`; empty-diff →
     green skip; commit with TITLE; `git push --force origin HEAD:refs/heads/$BRANCH`
     (automation-owned branch namespace; guard 3 already ensured no open PR rides it).
   - `gh pr create --repo cloudbeds/$repo --base $BASE --head $BRANCH --title "$TITLE"
     --body ...` — body per the design doc §8 template (Summary with `^old` → `^new`,
     Triggered-by run URL, release-notes link, PAYM-17182 link, "package.json and
     package-lock.json only", review checklist). Escape backticks when building the body
     in bash (see the merged consumer workflows for the proven quoting pattern).

Workflow-side changes (all 8 notify jobs in the 6 files listed in §2):

- Rename job `name:` and step name to reflect PR creation.
- Pass `GITHUB_PACKAGES_TOKEN: ${{ secrets.CB_GH_CI_TOKEN_PACKAGES_RO }}` and
  `FONTAWESOME_NPM_TOKEN: ${{ secrets.FONTAWESOME_NPM_TOKEN }}`.
- Keep `runs-on: x1-core`, `permissions: contents: read` + `id-token: write`.

`publish-package` action: update the `consumers_dispatched` input description and the
Slack `CONSUMER_FANOUT_NOTE` wording (e.g. "automated bump PRs in <repos> will follow if
this publish succeeds (PAYM-17182)").

Also update `docs/tickets/paym/paym-17182-automation-design.md` implementation-log and
the runbook if instructed — at minimum note the architectural change in the PR body.

## 7. Validation before opening the PR

- `ruby -ryaml -e "YAML.load_file(...)"` (or actionlint if installed) on every edited file.
- `bash -n` each `run:` block (extract to temp files).
- Locally test the pure-bash pieces: guard 2 semver comparison, `repos_json`
  construction, PR-body heredoc rendering (backtick escaping).
- The end-to-end path can't run pre-merge (composite action resolves from the triggering
  ref of the same repo, but the publish workflows only run from main). Post-merge test:
  next publish, or `ptok.publish_to_npm.yml` / `psdk.publish_to_npm.yml` via
  `workflow_dispatch` if a real publish is acceptable.
- Expect Greptile/claude-review on the PR: fix findings, reply, resolve threads. Expect
  the `Run tests (lts/*)` job to occasionally die mid-run (infra flake) — re-run once.

## 8. Why sender-side (rationale to include in the PR body)

- mfd-common/mfd-payments cannot receive dispatches (workflow not on `main`, the default
  branch) and cannot be `workflow_dispatch`ed either (API only sees default-branch
  workflows) — the sender-side approach removes the default-branch constraint entirely
  and the promotion-lag problem with it.
- One place to maintain (routing + bump logic together); consumer workflows demoted to
  documented manual-recovery tools.
- Token model unchanged: same CBOrgReadWrite app, same repo scoping — proven end-to-end
  by BENG#1632 (§5).
