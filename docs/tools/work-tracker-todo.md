# Work Tracker — Implementation TODO

> **Partly built.** `lib.sh` and the four `sync-*.sh` scripts in `scripts/work-tracker/`
> exist and run by hand (`scripts/work-tracker/sync-all.sh`); `sb ticket create` reads
> the `state.json` they write. No `sb` command runs them yet. Everything else below
> (state helpers, dashboard, `sb wt`, `/tracker`) is a plan, not existing code.

## Phase 1: Foundation

- [ ] `scripts/work-tracker/lib.sh` — Shared infrastructure
  - [ ] .env loading (reuse standup.sh pattern)
  - [ ] `ensure_state()` — create state.json with empty structure if missing
  - [ ] `read_state()` / `write_state()` — atomic read/write with .bak backup
  - [ ] `with_lock()` — file-level locking via lockfile
  - [ ] Ticket ID regex extraction helper
  - [ ] `compute_tracker_status()` — derive status from repo/PR data
  - [ ] Color/formatting constants

- [ ] `scripts/work-tracker/sync-branches.sh` — Local git branch scanning
  - [ ] Read selected-repos.txt + base-branches.txt
  - [ ] Scan each repo with `git for-each-ref refs/heads/`
  - [ ] Extract ticket IDs from branch names
  - [ ] Check `git status --porcelain` per repo (uncommitted)
  - [ ] Check `git log @{u}..HEAD` per repo (unpushed), handle missing upstream
  - [ ] Auto-create ticket entries for newly discovered IDs
  - [ ] Update lastSync.branches timestamp

- [ ] `scripts/work-tracker/state-helpers.sh` — CLI mutation commands
  - [ ] `add_ticket <ID>` — manually add a ticket
  - [ ] `remove_ticket <ID>` — remove from tracking
  - [ ] `set_note <ID> "text"` — add/replace note
  - [ ] `mark_tested <ID> stage|prod` — toggle testing flags
  - [ ] `set_test_instructions <ID> "text"` — record how to test
  - [ ] `mark_posted <ID>` — mark PR as posted to the review channel
  - [ ] `add_slack_thread <ID> <url> [summary]` — associate a Slack thread
  - [ ] `add_commitment "desc" --person X --due Y` — track a promise
  - [ ] `complete_commitment <id>` — mark commitment done
  - [ ] `set_status <ID> blocked|in-progress|...` — manual status override
  - [ ] `set_active <ID>` — mark as currently working on

## Phase 2: API Sync

- [ ] `scripts/work-tracker/sync-github.sh` — GitHub PR sync
  - [ ] `gh search prs --author=@me --state=open` (reuse my-github-prs.sh pattern)
  - [ ] Extract ticket ID from each PR's branch name
  - [ ] Enrich with reviewDecision, statusCheckRollup, isDraft
  - [ ] Match PRs to tickets in state, update repos[X].pr
  - [ ] Cache to sync-cache/github-prs.json with 5-min TTL
  - [ ] Graceful skip if gh CLI not authenticated

- [ ] `scripts/work-tracker/sync-jira.sh` — Jira ticket sync
  - [ ] Load JIRA_EMAIL + JIRA_API_TOKEN from .env
  - [ ] JQL: `assignee = currentUser() AND resolution = Unresolved`
  - [ ] Update summary, jiraStatus, jiraUrl per ticket
  - [ ] Do NOT overwrite manual fields (notes, testing, slack, status overrides)
  - [ ] Cache to sync-cache/jira-tickets.json with 10-min TTL
  - [ ] Graceful skip if credentials missing

- [ ] `scripts/work-tracker/sync-all.sh` — Orchestrator
  - [ ] Run sync-branches (blocking, instant)
  - [ ] Run sync-github + sync-jira in parallel (background + wait)
  - [ ] Recompute all trackerStatus values
  - [ ] Update lastSync timestamps
  - [ ] Report sync summary to stderr

## Phase 3: CLI Dashboard

- [ ] `scripts/work-tracker/dashboard.sh` — Terminal dashboard (`sb wt`)
  - [ ] Auto-run sync-branches on open
  - [ ] Use cached github/jira if fresh enough, else background sync
  - [ ] Render color-coded table: priority #, ticket ID, summary, status, repos, PRs
  - [ ] Color coding: red=blocked, yellow=in-review/needs-test, green=approved/done, blue=in-progress
  - [ ] Show active ticket indicator
  - [ ] Show commitments section if any pending
  - [ ] Show lastSync timestamps in header

- [ ] `scripts/work-tracker/show-ticket.sh` — Ticket detail view (`sb wt show <ID>`)
  - [ ] Repos + branches + PR status + CI + review decision
  - [ ] Testing status (stage/prod) with notes
  - [ ] Slack threads with summaries
  - [ ] Notes
  - [ ] Commitments linked to this ticket
  - [ ] Parent ticket link
  - [ ] Jira link

## Phase 4: Branch Switching

- [ ] `scripts/work-tracker/switch-ticket.sh` — Cross-repo checkout (`sb wt switch <ID>`)
  - [ ] Read state.json for ticket's repos + branches
  - [ ] For each repo: detect uncommitted changes, warn user
  - [ ] Offer to stash uncommitted changes (interactive prompt)
  - [ ] `git checkout <branch>` per repo
  - [ ] Only touch repos belonging to the ticket (leave others alone)
  - [ ] Update activeTicket in state
  - [ ] Report what was switched
  - [ ] Handle branch not existing locally (fetch + track from origin)

## Phase 5: Priority Management

- [ ] `scripts/work-tracker/manage-priority.sh` — Priority reorder (`sb wt priority`)
  - [ ] Interactive mode: arrow keys to reorder (reuse sb interactive selector pattern)
  - [ ] Direct mode: `sb wt priority <ID> <position>` (move to position)
  - [ ] Persist priorityOrder array in state.json
  - [ ] New tickets without explicit priority go to the bottom

## Phase 6: Claude Skill

- [ ] `.claude/skills/tracker/SKILL.md` — Claude skill for conversational access
  - [ ] Read state.json via Read tool, format as text
  - [ ] Delegate writes to `sb wt` subcommands via Bash
  - [ ] Handle: status queries, mutations, sync triggers, context switching
  - [ ] Trigger patterns: "what am I working on", "ticket status", "switch to ticket", "mark tested"

## Phase 7: Integration

- [ ] Wire into `sb` CLI
  - [ ] Add `wt|tracker` case to run_command in `sb` script
  - [ ] Add subcommand routing (sync, show, switch, test, note, priority, etc.)
  - [ ] Add to COMMANDS array for interactive selector
  - [ ] Add to show_help output
- [ ] Gitignore
  - [x] Ensure .claude/work-tracker/ state files are gitignored
  - [x] Ensure scripts/work-tracker/ scripts are tracked

## Verification

- [ ] Bootstrap: `sb wt` on fresh state discovers branches, PRs, Jira tickets
- [ ] Sync accuracy: output matches `sb branches` + `sb github-prs` + `sb jira-tickets`
- [ ] Branch switching: `sb wt switch <ticket>` then `sb branches` confirms correct state
- [ ] Mutations: `sb wt test <ticket> stage` persists and shows in `sb wt show`
- [ ] Priority reorder: `sb wt priority <ticket> 1` reflected in dashboard
- [ ] Graceful degradation: missing JIRA_API_TOKEN still shows git + github data
- [ ] Claude skill: `/tracker` reads state and formats output correctly
