---
name: implement-ticket
description: Autonomous ticket-to-PR pipeline. Takes a Jira ticket, identifies affected repos, implements changes, runs tests, opens PRs, and monitors CI. Checkpoint after planning by default; pass --auto to skip.
argument-hint: "<JIRA-KEY> [--auto]"
---

# Implement Ticket

Autonomous pipeline that takes a Jira ticket from description to merged-ready PRs across multiple repos.

## How It Works

This skill is a prompt-only orchestration playbook — there's no script or runtime behind it. Claude reads this file and follows it as a sequenced plan, using tools it already has access to:

1. **Atlassian MCP** fetches the Jira ticket (title, description, acceptance criteria)
2. **Unblocked MCP** researches prior art, related PRs, team patterns
3. **Read tool** consults `.claude/repo-details.md`, integration map, and base-branches.txt to identify repos and dependency order
4. **User checkpoint** — Claude presents the plan and waits (unless `--auto`)
5. **Bash + Edit** — for each repo: `cd`, create branch, edit files, run `npm run typecheck` / `npm test`, commit
6. **Bash (gh CLI)** — `gh pr create` for each repo, with cross-links
7. **Bash (gh CLI)** — polls `gh pr checks` in a loop, reads failure logs
8. **Fix-pr-checks logic** — if checks fail, reads logs, fixes code, pushes, re-polls
9. **Agent tool** — dispatches parallel sub-agents during the planning phase for independent research

This runs in your active Claude Code session — you can watch and intervene at any point. For unattended/overnight execution, see "Future: Headless Mode" at the bottom of this file.

## Arguments

- `<JIRA-KEY>` — required. The Jira ticket ID (e.g., PROJ-123).
- `--auto` — optional. Skip the plan review checkpoint and proceed directly to implementation. **Use with caution** — recommended only after you've seen this skill produce good plans for similar tickets.

## Helper Scripts

Deterministic operations are handled by bash scripts in `scripts/implement-ticket/`. Claude orchestrates them and handles the parts that require judgment (understanding the ticket, deciding what to change, writing code, diagnosing failures).

| Script | What it does |
|--------|-------------|
| `find-repos.sh <keywords>` | Keyword-search repo-oneliners.txt for candidate repos |
| `setup-branches.sh <branch> <repos...>` | Create feature branches from correct base branch per repo |
| `validate-repos.sh <repos...>` | Run typecheck/lint/test per repo, report pass/fail |
| `open-prs.sh <jira-key> <title> <repos...>` | Push + open PRs with cross-links and Jira references |
| `monitor-ci.sh <timeout> <repo#pr...>` | Poll CI checks until all pass or timeout |
| `report.sh <jira-key> <entries...>` | Generate summary table + JSON audit trail |

## Phase 1: Gather Context

**Claude does this** — requires understanding the ticket and researching context.

1. **Fetch the Jira ticket** via Atlassian MCP: title, description, acceptance criteria, labels, linked tickets.
2. **Research via Unblocked MCP**: related PRs, prior art, team patterns, relevant Slack threads. Use `effort: high` — this is a planning task.
3. **Determine affected repos**:
   - Start with the script: `scripts/implement-ticket/find-repos.sh <keywords from ticket>`
   - Refine using judgment: consult `.claude/repo-details.md` for repo responsibilities
   - If still ambiguous, consult `.claude/integration-map/README.md` and `repo-interactions.md`
   - If still unclear, ask the user which repos are involved

## Phase 2: Plan

**Claude does this** — requires judgment about what to change and in what order.

Use parallel sub-agents (via Agent tool) for independent research tasks within this phase — e.g., reading each repo's CLAUDE.md and recent git history can happen simultaneously.

Produce a structured plan covering:

1. **Repos to touch** — listed in dependency order (implement dependencies first)
   - Read `.claude/integration-map/npm-dependencies.md` (and `module-federation.md`, if it exists) to determine order
   - If repo A exposes modules consumed by repo B, implement A first
2. **Per-repo changes** — specific files to create/modify and what each change does
3. **Branch names** — following `feature/JIRA-KEY-description` or `fix/JIRA-KEY-description` convention
4. **Base branches** — read from `.claude/base-branches.txt` (dev or main per repo)
5. **Build/test commands** — per repo, from each repo's CLAUDE.md or package.json
6. **Translation keys** — flag any new user-facing strings that need entries in the repo's translation system (check its `CLAUDE.md` for the workflow)
7. **Complexity assessment** — flag if any of these apply:
   - Total estimated changes exceed 500 LOC
   - Changes touch auth, migration, or other critical files (payments, security, data integrity)
   - More than 4 repos affected
   - Changes require database migrations

### Checkpoint

**Unless `--auto` was passed**, present the plan to the user and wait for approval before proceeding. The user may adjust repos, reorder, or modify the approach. Clearly note that `--auto` exists for skipping this step on future runs.

If `--auto` was passed, log the plan inline (brief summary, not the full detail) and proceed immediately.

## Phase 3: Implement

**Script sets up branches, Claude writes code, script validates.**

<!-- TODO: Graduate to parallel implementation for independent repos once sequential is proven reliable. -->
<!-- The dependency ordering from Phase 2 already identifies which repos are independent — -->
<!-- those could be dispatched as parallel sub-agents. Keep the sequential-within-dependency-chain -->
<!-- constraint; only parallelize across independent chains. -->

1. **Create all branches at once** (script):
   ```bash
   scripts/implement-ticket/setup-branches.sh "feature/JIRA-KEY-description" repo1 repo2 repo3
   ```

2. **For each repo sequentially** (Claude — requires judgment):
   - Implement the changes specified in the plan
   - Commit following repo-specific conventions from its CLAUDE.md. Include the Jira key.

3. **Validate all repos** (script):
   ```bash
   scripts/implement-ticket/validate-repos.sh repo1 repo2 repo3
   ```

4. **Self-correct failures** (Claude — requires judgment): If validation fails for a repo, read the error output, fix the code, re-commit. Max 3 iterations per repo. If still failing after 3, log what's broken and continue (don't block the pipeline).

### Translation check

If a repo uses a translation system (see its `CLAUDE.md`), scan the diff for new translation calls after implementing. For example, with a `t('...')` helper:
```bash
git diff <base-branch>...HEAD -- '*.ts' '*.tsx' | grep -E "\bt\('" | grep '^+'
```
If new keys are found, add them using that repo's translation workflow before proceeding to Phase 4 for that repo.

## Phase 4: Ship

**Script handles push + PR creation** — deterministic.

```bash
scripts/implement-ticket/open-prs.sh "JIRA-KEY" "PR title from plan" repo1 repo2 repo3
```

The script pushes branches, creates PRs with Jira links and cross-repo dependency references, and outputs PR URLs.

## Phase 5: Monitor

**Script polls CI, Claude fixes failures.**

1. **Poll CI** (script):
   ```bash
   scripts/implement-ticket/monitor-ci.sh 30 my-org/shared-lib#1234 my-org/web-app#567
   ```
2. **On failure** (Claude — requires judgment): Invoke `/fix-pr-checks` logic — diagnose why checks failed, fix the code, commit, push. Re-run the monitor script after fixing. Max 3 CI fix cycles per PR.
3. **Escalate**: If a PR is still failing after 3 fix cycles, stop and report the failure with actionable context.

## Phase 6: Report

**Script generates the summary** — deterministic.

```bash
scripts/implement-ticket/report.sh "JIRA-KEY" \
  "shared-lib:feature/JIRA-KEY-desc:https://github.com/my-org/shared-lib/pull/1234:pass" \
  "web-app:feature/JIRA-KEY-desc:https://github.com/my-org/web-app/pull/567:pass"
```

Produces a formatted table and writes a JSON audit trail to `tmp/implement-ticket/`.

If any PRs failed, Claude adds diagnosis and suggested next steps after the script output.

Optionally post the summary to Slack if the user has configured a notification channel.

## Guardrails

- **Complexity abort**: If the plan reveals >500 LOC total, >4 repos, or auth/migration/other critical changes, warn the user even in `--auto` mode and require explicit confirmation.
- **No force pushes**: Never force-push. If a rebase is needed, ask the user.
- **No direct commits to base branches**: Always work on feature branches.
- **Audit trail**: `report.sh` writes structured JSON to `tmp/implement-ticket/<JIRA-KEY>-<timestamp>.json` for post-run debugging.

## Error Recovery

- If a repo fails local validation after 3 attempts, skip it and note in the report. Don't block other repos.
- If PR creation fails (e.g., branch already exists), check if a PR already exists for this branch and update it instead.
- If CI monitoring times out (>30 min per PR), stop polling and report current state.
- If the Jira ticket can't be fetched, ask the user to paste the description directly.

## Future: Headless Mode

This skill currently runs interactively in a Claude Code session. To run it unattended (overnight, fire-and-forget), it would need a wrapper using the Claude Agent SDK:

```
auto-ship.sh <JIRA-KEY>
├── Creates a fresh git worktree (isolated workspace)
├── Launches Claude headlessly: claude -p "<prompt>" --dangerously-skip-permissions
│   └── The prompt loads this skill with --auto and the Jira key
├── Claude executes the full pipeline in the worktree
├── On completion, posts a Slack summary (PR links, CI status, any failures)
└── Cleans up the worktree if all PRs are green
```

**What's needed to get there:**
1. A shell wrapper script (`scripts/auto-ship.sh`) that sets up the worktree, constructs the prompt, and launches `claude -p`
2. The `--dangerously-skip-permissions` flag (only safe in a sandboxed environment — never on the developer's main machine without a VM or container)
3. A launchd plist or cron job to trigger it (e.g., poll Jira for tickets in "Ready for Dev" status)
4. Slack notification on completion (reuse the existing Slack MCP)
5. A kill switch — a file or flag that stops the daemon from picking up new tickets

**Prerequisites before attempting:**
- This skill needs to work reliably in interactive mode first (5-10 successful runs)
- A sandboxed execution environment (Multipass VM, Docker container, or similar) — headless Claude with skip-permissions on an unsandboxed machine is a security risk
- Confidence that the complexity guardrails catch edge cases (auth changes, migrations, >500 LOC)
