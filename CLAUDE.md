# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Repository Is

This is **ai-workspace** — a meta-repository for the Cloudbeds MyFrontDesk (MFD) ecosystem that solves the problem of using Claude Code with polyrepo setups. It makes Claude aware of the multiple separate codebases that make up MFD and lets it work across them effectively.

The MFD ecosystem is a PHP backend monolith plus a React micro-frontend architecture using Webpack Module Federation. The core repos (always included by default) are: `mfd`, `mfd-common`, `mfd-core`, `mfd-translations`, `mfd-common-permissions`, `mfd-docker-frontend`, `mfd-remotes`, `mfd-modules`, `mfd-root`, and `mfd-nextgen-components`. Additional Cloudbeds repos can be added based on what the developer works with.

This repo does NOT contain application code. It wraps a dynamic set of child repositories (cloned into `repos/`) and provides:

- **Dynamic repo selection** — choose which codebases Claude examines, change selections on the fly
- **Integrated cross-repo context** — auto-generated docs on how repos interact, what each does, and their conventions
- **Workspace structure** — a single directory Claude Code can wrap that spans multiple repos
- **Workspace utilities** — multi-repo git operations, setup automation, migration tools
- **Ticket-driven context** — enough baseline information for Claude to determine which repos need changes for any given ticket

## Key Entry Points

### `./cb` — Workspace CLI

The primary entry point. Run without arguments for an interactive menu, or pass a subcommand. Key commands:

| Command | Description |
|---------|-------------|
| `./cb setup` | Configure workspace — migrate/symlink repos, select repos, generate all context |
| `./cb status` | Git status across all selected repos |
| `./cb branches` | Current branch in each selected repo |
| `./cb changes` | Compact view of repos with uncommitted changes |
| `./cb diff [repo]` | Show diff for a repo (or all repos with uncommitted changes) |
| `./cb checkout <branch>` | Checkout a branch in every repo that has it |
| `./cb git <cmd>` | Any multi-repo git subcommand — use this instead of looping `git -C` over repos |
| `./cb ticket` | Ticket-aware branch management (create, switch, status, list, archive) |
| `./cb worktree` | Multi-repo worktree orchestration (create, enter, list, remove) |
| `./cb launch-frontend` | Start the MFE Docker development environment |
| `./cb fix-environment` | Diagnose and fix local dev environment issues |
| `./cb rebuild-frontend` | Rebuild frontend Docker containers (stale-cache hypothesis) |
| `./cb bg` | Launch a categorized background agent (`./cb bg [--devin] CAT "name" prompt`; `--devin` runs a detached `devin -p` session in bypass mode (`--permission-mode dangerous`, override via `CB_AGENTS_DEVIN_ARGS`) logged under `tmp/`) |
| `./cb chain` | Run a sequence of prompts as chained background agents (Claude, or Devin with --devin) |
| `./cb agents` | Interactive TUI dashboard of Claude jobs and Devin sessions |
| `./cb jira` | Print your Jira board by column from the cache (`--filter Q`, `--hyperlinks always` / `never`) |
| `./cb what-next` | Deterministic gather for the `/what-next` skill — git in-flight work, PR/Jira caches, `cb agents` jobs, per-ticket cross-ref, snapshot delta (`--json`, `--sources`, `--offline`; tests: `npx vitest run --project what-next`) |
| `./cb agents-cli` | Manage Claude jobs and Devin sessions (list, tag, archive, restore, prompts, rename, zombies, pins, doctor) |
| `./cb regenerate-context` | Regenerate stale repo-details.md and integration-map/ |
| `./cb regenerate-api-routes` | Regenerate the API route map reference doc |
| `./cb test` | Run workspace tests |

Run `./cb help` for the full command list (Jira/GitHub views, Slack tools, standup, staging helpers, and more).

### Where the `./cb agents` code lives

The agent dashboard (`./cb agents`, `./cb agents-cli`, `./cb bg`) is workspace code under `scripts/`, not in any repo under `repos/`. Go straight to these files — do not search for them:

| Path | Role |
|------|------|
| `scripts/cb-agents` | Bash entry point; `dash` → TUI, every other subcommand → the helper |
| `scripts/cb-agents-helper.py` | `list`/`tag`/`archive`/`restore`/`prompts`/`rename`/`zombies`/`pins`/`doctor`/`pause`/`resume`, Devin session primitives, jobs/sidecar/pins/groups I/O |
| `scripts/cb-agents-dash.py` | Curses TUI (`./cb agents`, `--open <id>`) |
| `scripts/cb-agents-jira.py` | Curses-free Jira data layer for the Jira tab: REST v2 client, status → column map, board, cache + sync; `./cb jira` renders it |
| `scripts/cb-agents-docker.py` | Curses-free Docker data layer for the Docker tab (`4`): `docker ps`/`stats`/`logs`/`exec` via the CLI, mfd-* lifecycle phase detection ported from `scripts/docker-monitor/src/status.js`, sorting/filtering/row layout, start/stop/restart, `inspect` sections; `cb-agents-dash.py --render --tab docker` prints it plain |
| `scripts/cb-agents-attach.py` | PTY/tmux supervisor that opens a job and routes ← back to the dashboard; for Devin also emulates Claude Code's Ctrl-S stash, paste-again-to-expand (re-typed as paced, chunked pastes), `\`+Enter newline and `?` shortcuts help; a queued-messages prompt counts as busy for ← |
| `scripts/cb-agents-stash-editor.sh` | Devin's `VISUAL`/`EDITOR` inside cb-agents; serves the Ctrl-S prompt stash emulated by `cb-agents-attach.py` |
| `scripts/cb-agents-devin-statusline.py` | tmux status line for Devin sessions (reads Devin's local `sessions.db`) |
| `scripts/cb-agents-tmux.conf` | tmux config for the hosting session |
| `scripts/cb-bg` | `./cb bg [--devin]` launcher |
| `scripts/hooks/notification-open-job.sh` | Notification click → `cb agents --open <id>` in a new iTerm2 tab |
| `scripts/automation/agents-sessionend-hook.sh` | SessionEnd hook appending to the events log |
| `tests/cb-agents/` | Vitest project `cb-agents` (`npx vitest run --project cb-agents`); the `*.test.ts` files drive the `test_*.py` suites |

Runtime state (each overridable via `CB_AGENTS_*` env vars read in `cb-agents-helper.py`): jobs in `~/.claude/jobs/<id>/state.json` plus `pins.json`, `groups.json`, `order.json` (manual job order, < / >) and `queue.json` (jobs queued to run after other jobs finish — `after` is a list of job / Devin-session / `queued:<id>` ids, plus `paused` / `error`; a detached, pid-locked `cb agents-cli queue-watch` launches them, logging to `queue-watch.log`; `A` / Ctrl-Alt-A queue, `C` opens the chain editor, `cb agents-cli queue` lists / pauses / removes) alongside; sidecar `~/.claude/aiw-agents-meta.json`; archive `~/.claude/jobs-archive/` and `~/.claude/aiw-agents-archive.log`; events `~/.claude/aiw-agents-events.jsonl`; PR-tab cache `~/.claude/aiw-agents-prs.json` (`CB_AGENTS_PRS_CACHE`); new-job prompt history `~/.claude/aiw-agents-prompt-history.json` (`CB_AGENTS_PROMPT_HISTORY`); transcript parse cache (Run column / last-output) `~/.claude/aiw-agents-live-cache.json` (`CB_AGENTS_LIVE_CACHE`); a job waiting on you shows `blocked` from a per-poll signal (`job_blocked_now`: Devin sessions.db pending ask / ignored prompt, Claude `state.json`), ahead of any activity evidence; otherwise a Devin job's working/idle state comes first from its `devin acp` log (`CB_AGENTS_DEVIN_DATA_DIR`/`logs/devin_*_<lock pid>.log`, read incrementally in `devin_turn_in_flight`: a `session/prompt` dispatch span open = working, its outer `close` = idle; falls back to the 90 s last-output window / tool shells / CPU when the log says nothing); PR↔job link cache `~/.claude/aiw-agents-pr-links.json` (`CB_AGENTS_PR_LINKS_CACHE`; v2: `scan` per job, resolved `links` with a `source` each, `abbrevs`/`abbrevs_prev`; manual links/unlinks are `prLinks`/`prUnlinks` per job in the sidecar; repo-label overrides `~/.claude/aiw-repo-abbrevs.json` (`CB_AGENTS_REPO_ABBREVS`); `./cb prs` prints the PRs tab from cache and `agents-cli doctor --fix` prunes dead links / stale entries — see `docs/todos/todo-agents-pr-job-links.md`); the PRs tab also reads `CB_AGENTS_REVIEW_CHANNELS` (overridden by the `review_channels` dash pref once picked in Settings › PRs › Slack review channels, which lists the channels you are in via `users.conversations`, cached in `~/.claude/aiw-agents-slack-channels.json` (`CB_AGENTS_SLACK_CHANNELS_CACHE`) and refetched only on Ctrl-R or after a sign-in; fuzzy filter, Tab cycles the `activity` / `name` sort (dash pref `review_channel_sort`), where `activity` ranks by your last post (`search.messages`, when the token has `search:read`), else your read marker (`conversations.info` `last_read`, filled by a background thread after each fetch), else the channel's `updated` / `created`; `+` adds a name/ID by hand), `SLACK_USER_TOKEN` (optional: falls back to Claude Code's Slack login in the macOS keychain, read-only; Settings › PRs › Slack sign-in runs `claude mcp login <slack server>` on the tty or verifies and saves a pasted token to `.env`, and Ctrl-L / Enter in the empty channel picker opens the same flow) and `slack_user_id` from the workspace `.env` (override the file with `CB_AGENTS_ENV_FILE`), and keeps its incremental Slack sync state in `~/.claude/aiw-agents-slack-reviews.json` (`CB_AGENTS_SLACK_REVIEWS_CACHE`), which also records PR→Slack-thread links (`threads`) that are stamped onto PR rows as `slack_permalink` in the PRs cache, opened in the browser with `s`, or read and answered in the thread modal (`v` on a PR row, a click on the 💬 button, or the `.` menu; `conversations.replies` to read, `chat.postMessage` with the same user token to reply, the reply editor painting the modal as its backdrop via `_editor_backdrop`); a PR's diff and review threads open in the PR diff modal (`d` on a PR row, a click on its `±` button, `d` / `v` on a linked-PR row under a job in the Jobs tab, or the `.` menu; `gh pr diff` plus one `reviewThreads` GraphQL query to read, `pulls/N/comments/ID/replies` to reply, `resolveReviewThread` / `unresolveReviewThread` for `x`; `F` / `D` on a thread open the new-job editor pre-filled to address that thread as a Claude job / Devin session (`thread_job_prompt`, job linked to the PR, category FIX when registered); `U` on a PR row (PRs tab, a linked-PR row under a job, its `[U loop]` button, inside the diff modal, or on a Jira card for its linked PR) launches `/fix-pr-loop`, the loop-until-clean fix, as a Claude job (`.claude/skills/fix-pr-loop` is a symlink to the `.devin/skills` copy) — the `.` menu's 'as Devin' entry runs it as a Devin session; no cache, `r` refetches). Jira tab: cache `~/.claude/aiw-agents-jira.json` (`CB_AGENTS_JIRA_CACHE`), status→column overrides `~/.claude/aiw-jira-columns.json` (`CB_AGENTS_JIRA_COLUMNS`), hidden Jira columns in the dash prefs as `jira_hidden_columns`, credentials `JIRA_EMAIL` / `JIRA_API_TOKEN` from the workspace `.env` (Enter on the empty Jira tab, or Settings › Jira › Credentials, prompts for them — token masked — and writes them to `.env` via `save_jira_credentials`), and `./cb jira` prints the board from cache; `jira-pins.json` beside `pins.json` holds pinned / current / watched keys; `jira-groups.json` beside it holds local ticket groups (`G` / Ctrl-G / Ctrl-R on the Jira tab; one group per ticket; `sort:group` clusters them within each column, `g` cycles the sort and `b` opens the Sort-by picker whose ★ pins live in the `pinned_jira_sort_modes` dash pref; `group:any|none|<name>` filters); `agents-cli link <job> <KEY>` / `unlink` / `jira-for <job>` manage a job's `jiraLinks` / `jiraUnlinks` in the sidecar and `agents-cli doctor --fix` prunes dead Jira links, stale ghosts / hidden entries and missing watched keys; desktop notifications for watched / pinned tickets are silenced with `CB_AGENTS_JIRA_NOTIFY=0`; work history `docs/todos/todo-agents-jira-tab.md`. The `.` Actions menu's sort (Tab cycles `menu` / `name` / `key`) lives in the dash prefs as `action_menu_sort`. Prompt-editor mode (vim/normal) lives in the dash prefs as `editor_mode` (Settings toggle), falling back to Claude Code's `editorMode` / `vimInsertModeRemaps` in `~/.claude/settings.json`. Whether a newly launched job (n / Ctrl-N / d) is opened at once or left selected in the table is the dash pref `open_new_jobs` (Settings › General, default off). Name column shows each job's stored name by default or the first line of its original prompt (`intent` in state.json; the first user message in Devin's `sessions.db`) when the dash pref `name_display` is `prompt` (Settings → General); `i` opens the job's original prompt (or, in prompt mode, its given name) in a scrollable modal. The Jobs tab's active sort and grouping live in the dash prefs (`~/.claude/aiw-dash-prefs.json`) as `sort_mode` / `group_mode` (and the modes `g` cycles through as `pinned_group_modes`: Settings → General, or ★ pins in the Group-by picker, and the modes `s`/Tab cycle through as `pinned_sort_modes` (Settings → General, or ★ pins in the Sort-by picker); `group_clustering: false` — Settings → General "Cluster jobs by their group" — lists job-group members flat with a Group column in every grouping mode instead of folding them under a group header), written on change so they survive the exit-and-relaunch that opening a job does. Settings → Username writes `username=` (and `github_username=` when that is unset) to the same `.env` via `write_env_values`/`save_username` in `cb-agents-helper.py`. Docker tab: snapshots come from the `docker` CLI (`CB_AGENTS_DOCKER_BIN`) every `CB_AGENTS_DOCKER_REFRESH_SECS` (default 3, 0 = off) while the tab is open, the dev-server HTTP probe behind PHASE runs every 10 s; container pins live in `~/.config/cb-docker-monitor/pins.json` (`CB_AGENTS_DOCKER_PINS`), the same file `./cb docker-monitor` uses, so both tools show the same pins. Work history: `docs/todos/todo-agents-dashboard.md` (Devin integration has its own section there).

## Dynamic Repository Context

This workspace is dynamic. The repos present vary per developer and per session.

### Default Repos (Always Cloned)

These are cloned automatically if missing during setup:

`mfd`, `mfd-common`, `mfd-core`, `mfd-translations`, `mfd-common-permissions`, `mfd-docker-frontend`, `mfd-remotes`, `mfd-modules`, `mfd-root`, `mfd-nextgen-components`

### Everything Else Is Selected by the User

Additional repos are cloned or discovered based on what the user needs. Do NOT assume any specific set of repos beyond the defaults.

### Where to Find Repo Information

Do NOT hardcode knowledge about specific repos in this file. Instead, read the generated context files:

| File | Contents |
|------|----------|
| `.claude/selected-repos.txt` | List of repo directory names the user selected |
| `.claude/repo-oneliners.txt` | One-line description per repo (tab-separated) |
| `.claude/repo-details.md` | Architecture, commands, and conventions per repo |
| `.claude/local-repos.md` | Which repos are available, with org/remote info |
| `.claude/base-branches.txt` | Base branch per repo (`dev` or `main`) — use when creating feature branches |
| `.claude/integration-map/` | **Cross-repo integration map** (see below) |

When you need details about a specific repo's architecture, commands, or conventions, read `.claude/repo-details.md`. For the full picture, read the repo's own `CLAUDE.md` at `repos/<name>/CLAUDE.md`.

### Cross-Repo Integration Map (`.claude/integration-map/`)

**This is the most important generated artifact for cross-repo work.** When you need to figure out which repos a change touches — which is almost any time a task isn't obviously scoped to a single repo — consult the integration map first.

The integration map is generated by the `integration-finder` agent during setup. It scans all selected repos and documents how they interact across five dimensions:

| File | What It Tells You |
|------|-------------------|
| `README.md` | Architecture overview with topology diagram, quick-reference table of every repo's role, port, and dependency relationships |
| `npm-dependencies.md` | Which repos consume which `@cloudbeds/*` packages, package-to-source-repo mapping, monorepo workspace structure |
| `module-federation.md` | Federation topology diagram, which modules each repo exposes, which remotes each repo consumes, how mfd-root loads everything dynamically |
| `docker-services.md` | Frontend and backend Docker services, port mappings, Traefik routing, network architecture |
| `api-services.md` | API URL constants, domain resolution per environment, per-repo API overrides, standalone frontend backends |
| `repo-interactions.md` | Federation import heatmap (which repo imports what from where and how often), cross-MFE patterns, build tool differences, mfd-common's public API surface |
| `integration-data.json` | Machine-readable version of all the above |

**When figuring out which repos a task touches, always start with `.claude/repo-details.md`** — it gives you a quick summary of what each repo is and does. In many cases that's enough to identify the right repos. If it's still not clear, then consult the integration map:

- The quick-reference table in `README.md` and the dependency heatmap in `repo-interactions.md` show which repos depend on which
- `module-federation.md` and `api-services.md` show how data flows between repos
- `npm-dependencies.md` maps the package dependency graph
- `docker-services.md` covers infrastructure and service routing
- `repo-interactions.md` has bidirectional dependency analysis — will changing repo A affect repo B?

To regenerate: run `/integration-finder` or `./scripts/generate-integration-map.sh --force`.

### Repository-Specific CLAUDE.md Files

Each sub-repository under `repos/` should have its own CLAUDE.md with repo-specific guidance. When working in a specific repo, read its CLAUDE.md first. If a repo is missing one, the setup script generates a basic version automatically.

Only repos listed in `.claude/selected-repos.txt` are in scope. Ignore everything else in `repos/`.

## Directory Structure

```
ai-workspace/
├── cb                          # Workspace CLI (main entry point)
├── CLAUDE.md                   # This file
├── README.md
├── .env.example                # Template for developer environment
├── .mcp.json.example           # Template for MCP server config
├── repos/                      # Child git repositories (dynamic, per developer)
├── scripts/
│   ├── setup/                  # Setup scripts (setup.sh, setup-clone-repos.sh, _repo-utils.sh)
│   ├── migrate-repos.sh        # Repo migration/symlink tool
│   ├── generate-missing-claude-md.sh
│   ├── generate-repo-oneliners.sh
│   ├── generate-integration-map.sh
│   └── cb-git                  # Multi-repo git operations
├── .claude/
│   ├── agents/                 # Claude Code agent definitions
│   ├── skills/                 # Claude Code skills (committed + generated)
│   ├── selected-repos.txt      # Generated: current repo selection (basenames)
│   ├── selected-repo-paths.txt # Generated: basename<TAB>abs_path resolution map
│   ├── base-branches.txt       # Generated: base branch (dev or main) per repo
│   ├── repo-details.md         # Generated: per-repo reference
│   ├── repo-oneliners.txt      # Generated: one-line descriptions
│   ├── local-repos.md          # Generated: repo availability context
│   └── integration-map/        # Generated: cross-repo dependency map
├── docs/
│   ├── GLOSSARY.md             # Cloudbeds/MFD terms + acronyms (seeded from the Confluence ONBOARD Glossary)
│   └── todos/todo.md           # Repo-level TODO / next-steps list
├── plugins/
│   └── aiw/                    # Workspace plugin: /aiw:glossary-search, /aiw:glossary-add (+ scripts/glossary.py)
├── tests/                      # Workspace tests (Vitest)
└── tmp/                        # Temp files, all local-only and gitignored
    ├── handoffs/               # Ephemeral agent-to-agent handoff docs
    ├── implement-ticket/       # Audit trails from implement-ticket runs
    └── chain-runs/             # Chain execution state
```

Everything not explicitly allowed in `.gitignore` is ignored (deny-all pattern). The committed scope is: root config files, `scripts/`, `tests/`, `docs/`, `.claude/` (excluding generated files), `cb`.

`repos/`, `tmp/`, `.env`, `.mcp.json`, and scratch files are all local-only.

### Repos outside `repos/` (`REPO_SOURCES`)

The repo list is **discovered**, not hardcoded. By default `discover_repos` globs `./repos/*/`, but `.env`'s `REPO_SOURCES` opens an opt-in `external` source that reads `$REPO_EXTERNAL_FILE` (no default — must be set explicitly). The index file accepts bare absolute paths or `<type><TAB><path>` rows (type=`repo`/`wt`); any tool emitting that format works (the `goto-repo`/`g()` cache at `~/.cache/goto-repo/repos.tsv` is one drop-in example). When a repo is discovered outside `./repos/`, it's still keyed by basename in `.claude/selected-repos.txt`; the absolute path is written to `.claude/selected-repo-paths.txt` and into `settings.local.json` `permissions.additionalDirectories`. Worktrees are imported as `<parent>-wt-<branch>`. See README "Repos That Live Elsewhere on Disk" for the full setup.

## Diagrams

This workspace uses **PlantUML** for architecture and sequence diagrams. When creating or editing diagrams, use PlantUML syntax (`.puml` files or fenced `plantuml` blocks in markdown).

## Reference Documents

The `docs/reference/` directory contains generated reference documents that map the MFD ecosystem. **Consult these before making cross-repo changes:**

| Document | Contents |
|----------|----------|
| `docs/reference/api-route-map.md` | Comprehensive map of every API route to its source repo/file, plus frontend callers, backend-to-backend calls, and gRPC routes |

These documents are regenerable. To update the API route map, run `./cb regenerate-api-routes` (or the script directly at `scripts/recreate-api-routes/regenerate-api-route-map.sh`).

### Glossary

[`docs/GLOSSARY.md`](docs/GLOSSARY.md) defines Cloudbeds / MFD terms, product names and acronyms (seeded from the Confluence ONBOARD Glossary). It is large (~150 definitions plus an acronyms table) — **do not read the whole file**; look terms up one at a time:

```bash
python3 plugins/aiw/scripts/glossary.py search <term>   # or /aiw:glossary-search <term>
```

Use it whenever a ticket, Slack thread, PR or code identifier uses a Cloudbeds term or acronym you are not certain of (CFAR, ARI, MMPA, PBL, BET, GX, …) — the glossary's meaning wins over the generic industry one. Add missing terms with `/aiw:glossary-add`, never by editing the file by hand.

## Git Workflow (for Child Repos)

- `dev` branch — Development (deploys to dev environment)
- `main` branch — Release (deploys to stage/prod)
- Feature branches: `feature/JIRA-123-description` or `feat/JIRA-123-description`
- Defect branches: `defect/JIRA-456-description` or `fix/JIRA-456-description`

### Base Branch Per Repo

**When creating a new feature or fix branch, always branch from the correct base branch for that repo.** Read `.claude/base-branches.txt` to determine whether a repo uses `dev` or `main` as its base. Some repos use `dev`, others use `main` — do NOT assume one or the other.

```bash
# Example: .claude/base-branches.txt
mfd-modules	dev        # → branch from dev
mfd-root	main       # → branch from main
```

This applies to worktrees, manual branch creation, and PR base branches.

### Commit Messages
```
type(scope): JIRA-ID description

feat(core): CORE-123 add payment method selector
fix(common): COMMON-456 resolve race condition in query cache
```

Essential rules for commit messages:
- (**MUST**) Lines must stay under 100 characters

### Pull Request Creation

**Always use the `/create-pr` skill** when creating or updating pull requests.
The `/create-pr` skill:
- Follows the correct title and body format
- Handles the `gh pr edit` GraphQL bug via REST API
- Uses the correct base branch per repo

### Git Safety

- After any conflict resolution commit, run `git status` and `git diff --stat` to confirm files are tracked and committed — do not report success based on the command appearing to succeed
- Verify files are actually committed (not just staged, stashed, or untracked) before reporting them as saved

## Translation Workflow

**Never manually edit `mfd-translations/lang/*.json` files** — Crowdin syncs overwrite manual changes. Route all new keys through the `/cb-mfe:add-mfe-translations` skill; do not construct the `sync-translations.yaml` dispatch payload by hand.

You **MUST** invoke `/cb-mfe:add-mfe-translations` whenever:
1. You write code in an `mfd-*` MFE repo that introduces new `lang('...')` calls with keys that don't already exist
2. A CI translation check fails on an MFE PR with "missing translation keys" errors
3. A PR review on an MFE PR shows translation key errors in the annotations

## MFD URL Format

MFD uses a **hash router**. URLs follow this pattern:

```
https://hotels.cloudbeds-stage.com/connect/{propertyId}#/{page}
```

Examples:
- Reservations: `https://hotels.cloudbeds-stage.com/connect/177070#/reservations`
- Dashboard: `https://hotels.cloudbeds-stage.com/connect/177070#/dashboard`

The `#/` is critical — do NOT use path-based routes like `/connect/177070/reservations`.

## Verification Before Claiming Done

- After fixes that require a build (rspack, Docker, SDK bundles), verify the change is in the actually-built/deployed artifact (bundle, container, remoteEntry) before claiming completion — not just in source
- For browser-based verification, check session validity first — re-auth if redirected to login
- Do not declare a fix complete based solely on source-file edits
- Before claiming any task is complete, invoke `/superpowers:verification-before-completion` to run verification commands and confirm output

## Investigation Discipline

- When a page crashes or a module federation remote fails to load, check branch alignment across repos first (`./cb branches`) — a repo on `main` while others are on `dev` (or vice versa) causes incompatible remote entries that cascade into misleading errors in unrelated local code
- Before debugging frontend/container issues, check for stale build caches (rspack, Docker layers, deployed bundles) as a first-class hypothesis — not as a last resort
- When debugging, enumerate 2-3 hypotheses upfront and check the cheapest one first — do not commit to a single theory and go deep
- If an investigation path produces no progress within 2-3 steps, pivot autonomously — do not block waiting for user input. Classify stalled theories as **disproven** (evidence contradicts) or **inconclusive** (couldn't verify). Inconclusive theories stay in the pool for revisit with a different approach; disproven ones are eliminated
- **After each pivot, synthesize what you learned and generate new hypotheses.** The hypothesis list should grow and evolve based on evidence, not just shrink. If you're cycling over the same 2-3 theories without progress, stop and reassess: what do you actually know, and what class of problem haven't you examined yet?
- Prefer source-map analysis and direct code inspection over browser reproduction when reproducing UI errors is friction-heavy
- When the user provides a direct link (Slack thread, PR, ticket), use it immediately rather than searching broadly

## Slack Workflows

- When reading a Slack thread, always read it to the very end (including newest replies) before answering — do not stop partway through
- Prefer parallel reads over serial when fetching multiple threads or channels

## Writing Style

- When drafting Slack messages or any content in the user's voice, avoid filler phrases like "circling back", "just following up", or self-deprecating language — match the user's actual concise, direct tone
