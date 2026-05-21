---
name: ship-ticket
description: Autonomous ticket-to-PR pipeline. Takes a Jira ticket, identifies affected repos, implements changes, runs tests, opens PRs, and monitors CI. Checkpoint after planning by default; pass --auto to skip.
argument-hint: "<JIRA-KEY> [--auto]"
---

# Ship Ticket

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

- `<JIRA-KEY>` — required. The Jira ticket ID (e.g., PAYM-12345, FOLIO-6789).
- `--auto` — optional. Skip the plan review checkpoint and proceed directly to implementation. **Use with caution** — recommended only after you've seen this skill produce good plans for similar tickets.

## Phase 1: Gather Context

1. **Fetch the Jira ticket** via Atlassian MCP: title, description, acceptance criteria, labels, linked tickets.
2. **Research via Unblocked MCP**: related PRs, prior art, team patterns, relevant Slack threads. Use `effort: high` — this is a planning task.
3. **Determine affected repos**:
   - Search ticket text and acceptance criteria against `.claude/repo-oneliners.txt` for keyword matches
   - Consult `.claude/repo-details.md` for repo responsibilities
   - If still ambiguous, consult `.claude/integration-map/README.md` and `repo-interactions.md`
   - If still unclear, ask the user which repos are involved

## Phase 2: Plan

Use parallel sub-agents (via Agent tool) for independent research tasks within this phase — e.g., reading each repo's CLAUDE.md and recent git history can happen simultaneously.

Produce a structured plan covering:

1. **Repos to touch** — listed in dependency order (implement dependencies first)
   - Read `.claude/integration-map/module-federation.md` and `npm-dependencies.md` to determine order
   - If repo A exposes modules consumed by repo B, implement A first
2. **Per-repo changes** — specific files to create/modify and what each change does
3. **Branch names** — following `feature/JIRA-KEY-description` or `fix/JIRA-KEY-description` convention
4. **Base branches** — read from `.claude/base-branches.txt` (dev or main per repo)
5. **Build/test commands** — per repo, from each repo's CLAUDE.md or package.json
6. **Translation keys** — flag any new `lang()` calls that will need `/cb-mfe:add-mfe-translations`
7. **Complexity assessment** — flag if any of these apply:
   - Total estimated changes exceed 500 LOC
   - Changes touch auth, migration, or payment-critical files
   - More than 4 repos affected
   - Changes require database migrations

### Checkpoint

**Unless `--auto` was passed**, present the plan to the user and wait for approval before proceeding. The user may adjust repos, reorder, or modify the approach. Clearly note that `--auto` exists for skipping this step on future runs.

If `--auto` was passed, log the plan inline (brief summary, not the full detail) and proceed immediately.

## Phase 3: Implement

Execute sequentially, in dependency order. Each repo follows this loop:

<!-- TODO: Graduate to parallel implementation for independent repos once sequential is proven reliable. -->
<!-- The dependency ordering from Phase 2 already identifies which repos are independent — -->
<!-- those could be dispatched as parallel sub-agents. Keep the sequential-within-dependency-chain -->
<!-- constraint; only parallelize across independent chains. -->

For each repo:

1. **Branch**: `cd repos/<repo>` → `git checkout <base-branch> && git pull && git checkout -b <branch-name>`
2. **Implement**: Make the changes specified in the plan
3. **Local validation**: Run the repo's test/lint/typecheck commands
4. **Self-correct**: If local validation fails, fix and retry — max 3 iterations per repo. If still failing after 3, log what's broken and continue to the next repo (don't block the whole pipeline).
5. **Commit**: Follow repo-specific commit conventions from its CLAUDE.md. Include the Jira key in the commit message.

### Translation check

After implementing changes in any `mfd-*` MFE repo, scan for new `lang()` calls:
```bash
git diff <base-branch>...HEAD -- '*.ts' '*.tsx' | grep -E "lang\('" | grep '+'
```
If new keys are found, invoke `/cb-mfe:add-mfe-translations` with `git-diff` mode before proceeding to Phase 4 for that repo.

## Phase 4: Ship

For each repo with successful local validation:

1. **Push**: `git push -u origin <branch-name>`
2. **Open PR**: Use the `/create-pr` skill logic:
   - Title: `[REPO] JIRA-KEY: description`
   - Body: summary of changes, link to Jira ticket
   - If this repo depends on another repo's PR from this same ticket, add "Depends on cloudbeds/<repo>#<PR-number>" to the body
3. **Record**: Store the PR URL and number for cross-linking and monitoring

## Phase 5: Monitor

For each open PR:

1. **Poll CI**: Check GitHub Actions status every 60 seconds (use `/cb:babysit-pr` logic)
2. **On failure**: Invoke `/fix-pr-checks` logic — diagnose, fix, commit, push, re-poll. Max 3 CI fix cycles per PR.
3. **On success**: Mark PR as ready and continue monitoring remaining PRs.
4. **Escalate**: If a PR is still failing after 3 fix cycles, stop monitoring it and report the failure with actionable context.

## Phase 6: Report

Produce a summary:

```
Ticket: PAYM-12345 — Add authorization widget to reservation drawer
Status: 3/3 PRs green

| Repo            | Branch                              | PR     | CI     |
|-----------------|-------------------------------------|--------|--------|
| mfd-common      | feature/PAYM-12345-auth-widget      | #1234  | ✅     |
| mfd-folio       | feature/PAYM-12345-auth-widget      | #567   | ✅     |
| mfd-translations| (auto via cb-mfe:add-mfe-translations) | —   | ✅     |
```

If any PRs failed:
- List the failing checks with brief diagnosis
- Suggest next steps (manual fix needed, flaky test, infrastructure issue)

Optionally post the summary to Slack if the user has configured a notification channel.

## Guardrails

- **Complexity abort**: If the plan reveals >500 LOC total, >4 repos, or auth/migration/payment-critical changes, warn the user even in `--auto` mode and require explicit confirmation.
- **No force pushes**: Never force-push. If a rebase is needed, ask the user.
- **No direct commits to base branches**: Always work on feature branches.
- **Audit trail**: Write a structured JSON report to `tmp/ship-ticket/<JIRA-KEY>-<timestamp>.json` with: ticket, plan, per-repo branch/PR/CI status, and any errors encountered. This enables post-run debugging.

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
