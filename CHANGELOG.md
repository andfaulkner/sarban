# Changelog

## v0.2.1 — 2026-12-13

### Features
- **sbagents**: chains work from a release install: `sarban chain …` and `sarban chain-watch …` run the bundled runner, and the install writes `claude-chain` and `chain-watch` shims beside `sbagents`. A link from `./sb chain-install` always wins over a shim; a shim never replaces a link or a foreign file.
- **setup**: a Chains kit group (`/create-chain`, `/feature-chain`), skipped when a user-level `create-chain` exists, and `/review-pr` in the PR group.
- **setup**: a first run that stops before it writes its record takes back the empty folders and the unused settings file it made; a rerun removes nothing.
- **dash**: the Save and Load view boxes mark the live view as current.

### Fixes
- **sbagents**: restore the panel zoom after a setup run that started on the job pane.
- **setup**: the interrupted-run clean-up uses only shell builtins, so it works inside the EXIT trap.

### Other
- **ci**: CI runs the `sbagents` tests, and the release runs them before the build and smoke-checks `sarban chain --where`.

## v0.2.0 — 2026-12-13

### Features
- **setup**: set up Sarban in any folder, as a single repo or a polyrepo workspace: a Setup button in the dashboard (empty job area, Models row, `≡` and right-click menus) or `sarban setup`. Settings are reused live from the Sarban dir, one prompt per value; a rerun keeps the type and never deletes a repo or an edited file.
- **setup**: `sarban git …`, `status`, `branches`, `changes`, `pull` and `regenerate-context` work in a polyrepo workspace set up this way.
- **package**: install `sarban` from a GitHub release with no checkout: `curl -fsSL https://github.com/andfaulkner/sarban/releases/latest/download/install.sh | bash`. `./sb package` builds the release files, and a pushed `v*` tag publishes them.
- **sb-agents**: `sarban` is a second name for `sbagents`: `./sb agents-install` links it beside `sbagents` in `~/.local/bin`, `--status` reports it and `--uninstall` removes it.
- **sb-agents**: `./sb agents-cli sidekick install` makes the sidekick (the cheaper helper agent and its rule) work in every project, by copying both files to `~/.claude/agents` and `~/.claude/rules`. The dashboard keeps the copies current; `sidekick` shows the state and `sidekick uninstall` removes them.
- **sb**: `./sb scrape-site <url>` runs the whole scrape with no choices to make: fixed scope rule and recoveries, a `result.json` with status and next commands, matching exit codes; `/scrape-site` now uses it.
- **skills**: `/scrape-site` saves all the text of a website (or one section) as markdown with a standard-library Python script: pages come from sitemaps, the WordPress API, `llms.txt` and links; menus and footers are stored once; JavaScript pages can be rendered with headless Chrome or Jina Reader. `docs/tools/web-scraping-options.md` compares the alternatives.
- **sb-agents**: open jobs in a side panel beside the dashboard (tmux host on socket `sb-agents-ui`): switch panes, go full screen and back, resize by key or by dragging the divider (remembered), ← closes it; a marker and a sticky line show the open job, and narrow panes hide columns. On by default when tmux 3.2 or newer is installed; `SB_AGENTS_PANEL=0` turns it off and jobs open full screen as before.
- **sb-agents**: `sbagents`, one executable file that opens the agent dashboard from any folder (`./sb agents-install` puts it in `~/.local/bin`). It runs the live checkout while it exists, else its own bundled copy; `sbagents --where` shows which. Outside a Sarban workspace the dashboard's temp files go in a self-ignored `./.sarban/`.

## v0.1.0 — 2026-06-16

### Features
- add PR review skill
- **sb-ticket**: smart repo discovery — Jira lookup, branch scan, keyword matching
- add /slack-catchup skill and ./sb slack-catchup command
- add sb-worktree for coordinated multi-repo worktree management
- add sb-ticket command for ticket-aware branch management
- **post-pr**: interactive Slack PR review workflow with reviewer selection
- add post-pr-to-channel skill for Slack PR sharing

### Fixes
- **sb-worktree**: clarify help — worktrees are in repos/, not the meta-repo
- **sb-git**: report failed repos during pull for better error visibility
- support flexible coworker name formats and route diagnostics to stderr

### Improvements
- optimize context window — consolidate repo skills, add staleness warnings
- **post-pr-to-channel**: use Slack API instead of Chrome automation
- **setup**: extract coworkers setup with enrichment capabilities

### Other
- add ticket workflow guide
- add rule preventing worktree isolation on top-level repo
- disable worktree background isolation on top-level repo
- implement session auto-export for persistence
- enable auto-export and memory persistence

## Pre-release

Initial development of the workspace — dynamic repo selection, `./sb` CLI,
setup automation, cross-repo integration mapping, and Claude Code skills/agents
for a polyrepo ecosystem.
