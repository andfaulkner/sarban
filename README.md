# Sarban — a Claude Code Workspace for Many Repos and Many Agents

Sarban is a workspace repo for working with Claude Code across several git repos at once. It holds no application code. It does two things:

- **It shows Claude your polyrepo.** You pick the repos you work on, and setup writes the context Claude needs: what each repo does, how the repos depend on each other, and which base branch each one uses.
- **It runs and tracks background agents.** `./sb agents` is a terminal dashboard of your Claude Code background jobs and Devin sessions, with your PRs, Jira board and Docker containers beside them. `./sb bg` starts a job. `./sb chain` runs a file of prompts as a sequence of jobs.

Around these sit a multi-repo git CLI, ticket branches and worktrees, daily-work helpers (standup, what-next, Slack catch-up), and the skills, subagents, rules and hooks that Claude Code loads in this workspace.

**The name:** Sarban is a conductor who keeps all the parts in sync — like this tool does for your repos.

Note: work in progress.

## Contents

- [How It Works](#how-it-works) · [Quick Start](#quick-start) · [Commands](#commands)
- Repos: [What the Setup Script Does](#what-the-setup-script-does) · [Available Repositories](#available-repositories) · [Repos That Live Elsewhere on Disk](#repos-that-live-elsewhere-on-disk-repo_sources) · [Multi-Repo Git, Tickets and Worktrees](#multi-repo-git-tickets-and-worktrees)
- Agents: [Agent Dashboard](#agent-dashboard) · [Background Jobs and Chains](#background-jobs-and-chains) · [Chains From Any Repo](#chains-from-any-repo) · [The Dashboard From Any Folder](#the-dashboard-from-any-folder)
- Any folder: [Install From a Release](#install-from-a-release) · [Set Up Any Folder](#set-up-any-folder) · [The `sarban` Commands](#the-sarban-commands) · [Limits Outside a Checkout](#limits-outside-a-checkout)
- [Daily-Work Helpers](#daily-work-helpers) · [What Claude Code Loads Here](#what-claude-code-loads-here) · [Configuration](#configuration)
- [Directory Layout](#directory-layout) · [Tests](#tests) · [Documentation](#documentation) · [Troubleshooting](#troubleshooting)

## How It Works

You clone the repositories you need into `repos/` (or point Sarban at repos elsewhere on disk), then run `./sb setup`. It detects what you have, lets you choose which repos you actively work with, and generates the configuration and Claude Code context for that selection. You then start Claude Code in this folder, and it can read and change every selected repo.

Different developers work on different parts of a polyrepo ecosystem. A frontend developer might clone a handful of UI repos. A backend developer might clone an API and a shared library. Setup adapts to whatever you have — there is no fixed set of repos. If you switch to different work, change your selection and regenerate.

The agent tools do not need any of that. The dashboard, `./sb bg` and `./sb chain` work on this repo alone, and `sbagents` and `claude-chain` can be installed to run from any folder.

You can also skip the checkout. Install `sarban` from a GitHub release, run it in any folder, and press **Setup** to give that folder Sarban's tools: as a single repo, or as a polyrepo workspace like this one. See [Set Up Any Folder](#set-up-any-folder).

## Quick Start

```bash
git clone git@github.com:your-org/sarban.git sarban
cd sarban
npm install               # for the tests

# Clone the repos you work with into repos/
cd repos
git clone git@github.com:your-org/your-repo.git
git clone git@github.com:your-org/another-repo.git
# ... whatever repos you need
cd ..

# Run setup — detects your repos, lets you select, generates everything
./sb setup

# Setup also creates .env from .env.example. Edit it any time to set your name,
# email, GitHub org and the Jira / Slack values you use.

# Optional: MCP server config
cp .mcp.json.example .mcp.json

# Start Claude Code here, or open the agent dashboard
claude
./sb agents
```

Re-run `./sb setup` any time you clone new repos, want to change your selection, or need to regenerate context.

### Quick Start without a checkout

```bash
curl -fsSL https://github.com/andfaulkner/sarban/releases/latest/download/install.sh | bash
cd ~/projects/my-repo     # a repo, or an empty folder for a workspace of several repos
sarban                    # the dashboard; press Setup, or run: sarban setup
```

See [Install From a Release](#install-from-a-release) and [Set Up Any Folder](#set-up-any-folder).

### Prerequisites

| Tool | Needed for |
|------|------------|
| `git`, Claude Code (`claude`) | Everything |
| `bash` 4 or newer | `./sb setup`, `./sb standup` and the multi-repo git commands. macOS ships 3.2, so run `brew install bash` |
| `python3` 3.10 or newer | `./sb agents`, `agents-cli`, `prs`, `jira`, `what-next`, `agents-install` |
| `jq` | The hooks, the status line, `./sb chain`, `./sb slack-catchup`, and the plugin step of setup (without it that step says no plugins are declared) |
| `gh` CLI | GitHub checks in setup, PR commands, standup. Setup runs without it but skips the GitHub check |
| Node.js 20 or newer | The tests (Vitest), `./sb docker-monitor`, `./sb post-pr`, the session-export hook |

Optional:

- `tmux` 3.2 or newer — the dashboard's side panel
- `devin` CLI — Devin sessions (`./sb bg --devin`, `./sb chain --devin`)
- Docker — `./sb docker-monitor` and the dashboard's Docker tab
- `terminal-notifier` — job notifications that open the job when clicked (macOS, iTerm2)
- `gum` — a nicer repo picker in setup
- PinchTab — browser automation; setup offers to install it

Sarban runs on macOS and Linux. The morning-briefing schedule (launchd) and the notification click action are macOS only.

## Commands

`./sb` is the entry point. Run it with no arguments for a menu, or `./sb help` for the list.

| Command | What it does |
|---------|--------------|
| **Workspace** | |
| `./sb setup` | Select repos and generate all context |
| `./sb migrate` | Move or symlink repos in from another location |
| `./sb list-repos` | List the selected repos with one-line descriptions |
| `./sb regenerate-context` | Regenerate a stale `repo-details.md` or integration map |
| `./sb fix-git` | Set repos up for HTTPS auth so git works in the Claude Code sandbox |
| `./sb test` | Run the workspace tests |
| **Git across repos** | |
| `./sb status`, `branches`, `changes`, `pull` | Status, current branches, dirty repos, pull — in every selected repo |
| `./sb git <cmd>` | Any multi-repo git subcommand (`diff`, `log`, `checkout`, `pr`, ...) |
| `./sb ticket` | Ticket-aware branches: `create`, `switch`, `status`, `list`, `archive` |
| `./sb worktree` | One worktree per repo for a ticket: `create`, `enter`, `list`, `remove` |
| **Agents** | |
| `./sb agents` | The dashboard of Claude jobs and Devin sessions |
| `./sb agents-cli` | The same job management from the shell (`list`, `tag`, `archive`, `rename`, `queue`, `doctor`, ...) |
| `./sb bg` | Start a background job |
| `./sb chain` | Run a file of prompts as a sequence of jobs |
| `./sb chain-watch` | Start a chain detached and watch it (`start`, `status`, `wait`) |
| `./sb prs`, `./sb jira` | Print the dashboard's PRs or Jira tab as text, from the cache |
| `./sb agents-install` | Install `sbagents` (also as `sarban`), the dashboard for any folder, with `claude-chain` and `chain-watch` beside it |
| `./sb chain-install` | Install `claude-chain`, `chain-watch` and the chain skills for any repo |
| `./sb package` | Build a release into `dist/`: the `sarban` file, `install.sh` and `SHA256SUMS` (`--tag`, `--out`) |
| **Daily work** | |
| `./sb standup` | Write the daily standup from your git, GitHub, Jira and Slack activity |
| `./sb what-next` | Gather in-flight work, PRs, tickets and finished jobs for `/what-next` |
| `./sb slack-catchup` | Find missed Slack messages and unanswered threads (read-only) |
| `./sb briefing` | Morning briefing; `--install` schedules it for weekday mornings |
| `./sb jira-tickets`, `./sb github-prs` | Your assigned tickets; your open PRs |
| `./sb post-pr` | Post a PR to Slack and tag reviewers |
| `./sb scrape-site <url>...` | Save all the text of a website as markdown (the `/scrape-site` script, no model) |
| **Docker** | |
| `./sb docker-monitor` | Live container monitor: stats, logs, start / stop / restart. Run `npm install` in `scripts/docker-monitor/` once first |

## What the Setup Script Does

`./sb setup` (or `scripts/setup/setup.sh`) is the single entry point for configuring your workspace. It:

1. **Creates `.env`** from `.env.example` if you don't have one, and asks for your name, email and GitHub org
2. **Scans `repos/`** (and any other sources you set in `REPO_SOURCES`) for git repositories
3. **Cross-references with GitHub** to identify which belong to your GitHub org or user
4. **Presents an interactive selection** — choose which repos you actively work with; it can also clone more
5. **Sets up git credentials** so git works inside the Claude Code sandbox, and has Claude write a CLAUDE.md for any selected repo that lacks one
6. **Generates `.claude/selected-repos.txt`** — your active repo list
7. **Generates `.claude/local-repos.md`** — summary of what's available
8. **Generates `.claude/base-branches.txt`** — the base branch per repo (`dev` if `origin/dev` exists, else `main`, else `master`)
9. **Generates `.claude/repo-details.md` and `.claude/repo-oneliners.txt`** — architecture, commands, conventions and a one-line summary for each selected repo (from their CLAUDE.md, package.json, README, and a quick scan of the codebase)
10. **Generates `.claude/integration-map/`** — how your repos depend on each other
11. **Keeps one `/repo-expert <name>` skill** — it loads repo-specific context on demand, for example `/repo-expert my-backend`

Setup also offers to set up your coworkers file, install PinchTab (browser automation) and the Claude Code plugins, and add the status line.

Everything downstream (sb-git, skills, repo-details) reads from `selected-repos.txt`. Change your selection, re-run setup, and the entire workspace adapts.

## Available Repositories

There is no fixed list. After you run `./sb setup`, the repos you cloned (or pointed Sarban at) appear in `.claude/selected-repos.txt`, with one-line descriptions in `.claude/repo-oneliners.txt` and details in `.claude/repo-details.md`. Run `./sb list-repos` to see them.

Select only what you work with. Setup handles the rest. For per-repo commands and conventions, use `/repo-expert <name>`.

## Repos That Live Elsewhere on Disk (`REPO_SOURCES`)

By default, `discover_repos` only sees repos that are immediate children of `./repos/`. If you keep your checkouts in a category hierarchy (e.g. `~/projects/my-org/frontends/my-frontend`) or otherwise want repos to be discovered from arbitrary paths, set `REPO_SOURCES` in your `.env`:

| Source | What it reads | Use when |
|--------|---------------|----------|
| `repos` *(default)* | `./repos/*/` (immediate children) | You're happy with a flat folder |
| `external` | The file at `$REPO_EXTERNAL_FILE` (no default — must be set) | You want repos to live anywhere on disk, listed in an index file you point at |

`REPO_EXTERNAL_FILE` has no default — you set it to wherever your index lives (your tool's output, a hand-curated file under your home dir, etc.). The index file accepts either format per line:

```
# Bare absolute paths (treated as a `repo`):
/home/me/projects/my-org/my-backend
~/projects/my-org/frontends/my-frontend

# Typed rows (TAB-separated). Type is `repo` or `wt`:
repo	/home/me/projects/my-org/my-backend
wt	/home/me/projects/my-org/frontends/my-frontend.worktrees/feat-x

# Comments, blank lines, and unparseable rows (e.g. stats headers from
# tool-generated files) are silently skipped.
```

Sources are additive and applied in order, with first-source-wins on basename collisions:

```env
# Default — original flat-repos behavior, no opt-in
REPO_SOURCES=repos

# External index only — repos stay in their nested category structure
REPO_SOURCES=external
REPO_EXTERNAL_FILE=~/path/to/your/repo-index.txt
REPO_EXTERNAL_INCLUDE='/projects/my-org(/|$)'

# Hybrid — repos clone into ./repos/, custom repos come from index
REPO_SOURCES=repos,external
REPO_EXTERNAL_FILE=~/path/to/your/repo-index.txt
```

Worktrees (`<repo>.worktrees/<branch>` siblings) are imported alongside repos by default; their identifier becomes `<parent>-wt-<branch>` (e.g. `my-frontend-wt-feat-x`) so branch-name collisions across repos can't clobber each other. Set `REPO_EXTERNAL_TYPES=repo` to skip them.

### Compatible producers

Any tool that emits one absolute path per line, or `<type><TAB><path>` rows where type is `repo` or `wt`, can feed this source. If a shell helper or script already writes your repo list in that format, point `REPO_EXTERNAL_FILE` at it:

```env
REPO_SOURCES=external
REPO_EXTERNAL_FILE=~/my-repos.txt
REPO_EXTERNAL_INCLUDE='/projects/my-org(/|$)'
```

No conversion or symlink is needed.

When discovered repos live outside `./repos/`, setup also writes their absolute paths into `.claude/settings.local.json` under `permissions.additionalDirectories` so Claude Code's permission system grants reads/writes to them.

## Multi-Repo Git, Tickets and Worktrees

These work across all your selected repos:

```bash
./sb status              # Git status across all selected repos
./sb branches            # Current branch in each repo
./sb changes             # Compact view — which repos have uncommitted changes
./sb pull                # Pull latest in all repos (fast-forward only)
./sb git diff [repo]     # Diff for one repo or all dirty repos
./sb git checkout <br>   # Checkout a branch in all repos that have it
./sb git log [repo]      # Recent commits
./sb git pr [repo]       # Your open PRs (requires gh CLI)
```

A ticket often spans several repos. `./sb ticket` remembers which repos and branches belong to each ticket:

```bash
./sb ticket create PROJ-123     # Work out the ticket's repos and create its branch in each
./sb ticket switch PROJ-123     # Check out that ticket's branch in every repo (dirty repos are stashed)
./sb ticket status              # Is every repo on the branch it should be on?
./sb ticket list                # Every ticket it tracks
./sb ticket archive PROJ-123    # Done with a ticket
```

`create` finds the repos from earlier branch scans, from branches that already carry the ticket ID, and from the Jira summary. It asks you to confirm. A Bug becomes a `fix/` branch, a Story or Task a `feat/` branch.

`./sb worktree create PROJ-123` makes a second checkout of each of the ticket's repos, so two tickets can be on disk at once. Most switching does not need it. The guide is [`scripts/TICKET-WORKFLOW.md`](./scripts/TICKET-WORKFLOW.md).

`scripts/work-tracker/sync-all.sh` (run by hand) scans your branches, PRs and Jira tickets into `.claude/work-tracker/state.json`; `./sb ticket create` uses it to find a ticket's repos.

## Agent Dashboard

`./sb agents` is a terminal dashboard for Claude Code background jobs and Devin sessions. It has four tabs:

| Tab | Shows |
|-----|-------|
| **Jobs** | Every job and session with its state. Start a job (`n`), open one, pin, group, queue, archive, save a view, launch a chain (`H`) |
| **PRs** | Your PRs and the reviews you were asked for, linked to the jobs working on them |
| **Jira** | Your Jira board |
| **Docker** | Your containers, with a build phase for dev servers when `SB_DOCKER_DEV_PREFIXES` is set |

`./sb prs` and `./sb jira` print those two tabs as plain text. `./sb agents-cli` does the job management from the shell: `list`, `tag`, `archive`, `restore`, `rename`, `prompts`, `queue`, `zombies`, `doctor` and more (`./sb agents-cli help`).

**A folder Claude Code does not trust yet.** Claude Code starts no background job in a folder until you have answered its trust question there. When you start or queue a job, or launch a chain, in such a folder, the dashboard opens Claude Code on its own screen so you can answer. It closes once you have: yes starts the job, no cancels it. `./sb bg` and setup do the same, and `./sb agents-cli trust` asks from the shell.

**Exact job states.** Run this once:

```bash
./sb agents-cli turn-hooks install
```

It adds a small hook to your own `~/.claude/settings.json`, so it covers every project. Claude Code then tells the dashboard when a turn starts and ends, and a job shows `working` for as long as its turn runs, however long it thinks. Without the hook the dashboard reads Claude Code's own job files instead, which works but can change between Claude Code versions. `./sb agents-cli turn-hooks status` says whether it is installed, `uninstall` removes it, and `./sb agents-cli why` shows where each job's state came from.

The dashboard has grown a lot of keys, so there is a guide:

- **[sb agents field guide](https://claude.ai/artifact/6kSR2BzELWuSvvMCBKvQcG)** (dated 2026-11-27) — keys, table columns and states, queues, the PRs / Jira / Docker tabs, `./sb bg`, `./sb agents-cli`, where state lives, troubleshooting

Press `?` inside the dashboard for the key list that matches the code you are running.

Opening a job (Enter, →, a click) shows its Claude thread view or Devin session in a panel on the right while the job list stays live on the left. This is the default when tmux 3.2 or newer is installed: the dashboard runs inside its own tmux host (socket `sb-agents-ui`). Ctrl-Shift-← / → switch panes, and Tab on the Jobs tab moves to the job (Shift-Tab stays with the job, where Claude uses it to cycle modes; Settings › Opening jobs can make it switch panes too), Ctrl-Alt-← / → (Ctrl-Option on a Mac) move to the pane on the left / right and wrap at the edge, Ctrl-Shift-↑ / ↓ go full screen and back, Alt-Shift-← / → or dragging the divider resize it (the width is remembered), and ← in the job closes the panel. `O` opens a job full screen, and Settings › Opening jobs "Open jobs in" makes full screen the default. Below 121 columns jobs open full screen. Without tmux, or with `SB_AGENTS_PANEL=0`, a job opens full screen and ← at an empty prompt brings you back with that job selected, as before. Plan: `docs/todos/todo-agents-job-panel.md`.

The guide's source is `docs/reference/sb-agents-guide.html`. To update it, edit that file, bump the date in the header stamp, and republish it to the same artifact URL (pass the URL as `url` to the Artifact tool).

The code is under `scripts/` (`sb-agents`, `sb-agents-*.py`). [`docs/reference/sb-agents-code-map.md`](./docs/reference/sb-agents-code-map.md) lists what each file does and where the dashboard keeps its state.

## Background Jobs and Chains

A background job is a Claude Code session that runs on its own, or a detached Devin session. Start one from the dashboard (`n`), with `./sb bg`, or as a step of a chain.

```bash
./sb bg PROJ-123 "Prod test plan" --file docs/prompts/my-prompt.md
./sb bg --devin WCAG "Audit checkout" "Review the checkout flow for WCAG issues"
```

The first argument is the job's category: a name from `.claude/agent-categories.txt` or a Jira key. `--dry-run` prints what would be launched.

A chain is a markdown file of prompts. Each `## ` heading is a step, `-----[NEXT_PROMPT]-----` separates the steps, and each step runs as its own job once the one before it finishes.

```bash
./sb chain docs/prompts/my-work-2026-11-27-prompt.md --stop-on-fail
./sb chain --pick                # Choose from docs/prompts/*-prompt.md
./sb chain <file> --resume       # Carry on a failed or stopped chain; finished steps are skipped
./sb chain <file> --devin        # Run every step as a Devin session
./sb chain <file> --dry-run      # Print what would run
```

A step can set its own `model:`, `effort:`, `permissions:`, `cwd:` and `preflight:` checks (`gh`, `vpn`). A failed step is retried once by default. Do not write chain files by hand: `/create-chain` knows the format and the preamble every step must start with. `/feature-chain` goes one step further: it plans a feature, turns the plan into a chain, runs it and watches it to the end. If the feature is too small for a chain, it builds it directly instead. A chain started from inside a job shows nested under that job in the dashboard.

Jobs commit their own work. A job started with `./sb bg`, `./sb chain` or the dashboard commits the files it changed without being asked, naming them on the commit (`git commit -m "…" -- <files>`, never `git add -A` or a bare `git commit`, because jobs share one working tree and index). It does not push. The rules are in `CLAUDE.md` under "Background Jobs Commit Their Own Work"; `scripts/hooks/auto-commit-check.sh` sends a Claude job back once if it stops with its own edits uncommitted, and Devin sessions get the same instruction in their prompt. Export `SB_AUTO_COMMIT=0` before launching to turn it off.

## Chains From Any Repo

`./sb chain` runs a markdown file of prompts as a sequence of background agents. To use it outside this workspace, run this once from a checkout:

```bash
./sb chain-install        # --status to check, --uninstall to remove
```

It links `claude-chain` and `chain-watch` into `~/.local/bin`, and the `/create-chain` and `/feature-chain` skills into `~/.claude/skills`. Then, in any repository:

```bash
claude-chain docs/prompts/my-work-2026-11-27-prompt.md --stop-on-fail
claude-chain --pick       # choose from the repo's docs/prompts/*-prompt.md
claude-chain --where      # show the project root and state dir it resolved
```

and `/create-chain` writes a chain file for that repository. `/feature-chain` plans a feature there and, when it is big enough, runs it as a chain and watches it to the end (it drives `chain-watch start | status | wait`). The project is the git repository you run the command from. Step state and logs go in its `tmp/chain-runs/`, which the runner keeps out of `git status`. Every step is told to commit its own work, naming its files, the way background jobs do here. All four links point into this checkout, so `git pull` here updates them.

**Without a checkout.** An install from a release (or `./sb agents-install`) puts two small files beside `sarban`: `claude-chain` and `chain-watch`. Each runs `sarban chain` or `sarban chain-watch`, which run the copies of the runner that ship inside `sarban`, so the commands above work the same. `sarban setup` copies `/create-chain` and `/feature-chain` into the folder (the Chains group, see [Set Up Any Folder](#set-up-any-folder)). Outside a git repository, such as a polyrepo workspace, `sarban chain` uses the set-up folder as the project, the same folder the dashboard's Chains button uses.

**Which wins.** The links from `./sb chain-install` and the files from the install share two names. A link, or any file the install did not write, is never replaced by the install, with or without `--force`. `./sb chain-install` replaces the install's files with its links without asking, and `./sb chain-install --uninstall` leaves them alone. Setup does not offer the Chains group when your own skills folder (`${CLAUDE_CONFIG_DIR:-~/.claude}/skills`) already has `create-chain`.

## The Dashboard From Any Folder

`sbagents` opens the same dashboard as `./sb agents` from any folder, with no Sarban checkout there. It is one executable file that carries its own copy of the dashboard code and of the setup scripts. The install also links `sarban` to it, so either name works. Install it from this checkout once:

```bash
./sb agents-install       # builds the file, copies it to ~/.local/bin/sbagents, links ~/.local/bin/sarban to it,
                          # and writes the claude-chain and chain-watch shims beside them
```

or, with no checkout at all, from a GitHub release (see [Install From a Release](#install-from-a-release)).

Then, in any folder:

```bash
sbagents                  # the dashboard (same options as ./sb agents, e.g. --open <id>)
sarban                    # the same command under another name; takes everything below too
sbagents cli <cmd> ...    # = ./sb agents-cli <cmd> ... (global options go first: cli --jobs-dir J list)
sbagents prs              # = ./sb prs
sbagents jira             # = ./sb jira
sbagents --version        # bundle version, release, build time, source checkout, commit
sbagents --where          # which code this run uses, and where its settings come from
sarban setup              # set up Sarban in this folder (see Set Up Any Folder)
sarban git status         # in a polyrepo workspace: see The sarban Commands
sarban chain <file>       # = claude-chain <file> (see Chains From Any Repo)
sarban chain-watch <cmd>  # = chain-watch <cmd>
```

The Jobs tab lists the jobs started in the folder you run it from (and below it). `*` shows every project. New jobs, Devin sessions, the queue and the chain launcher (`H`) all work in that folder. `H` lists its `docs/prompts/*-prompt.md` and runs a chain with the `claude-chain` that ships inside `sbagents`.

**Live code or the bundled copy.** While the checkout `sbagents` was built from still exists, it runs the live code from that checkout. So it is always current and reads the checkout's `.env` and `.claude/agent-categories.txt`, exactly as `./sb agents` does. If the checkout is moved or deleted, `sbagents` unpacks its own copy into `~/.cache/sarban/sbagents/v-<version>/` (once per version, the three newest are kept) and runs that. `SBAGENTS_SOURCE=bundle` forces the bundled copy, `checkout` forces the checkout, and a path picks another checkout. `sbagents --where` shows which one ran and why.

**Settings without a checkout.** The bundled copy reads `.env` from the source checkout if it is still there, else `~/.config/sarban/.env`. A folder that was set up can lay its own values over that file (see [Settings in a set-up folder](#settings-in-a-set-up-folder)). Categories come from `~/.config/sarban/agent-categories.txt` if you make one, else the copy shipped in the bundle. `SBAGENTS_CONFIG_DIR` and `SBAGENTS_CACHE_DIR` move those two folders. Jobs, the sidecar, prefs and caches stay in `~/.claude/` as always.

**`.sarban/`.** In a folder that is not a Sarban workspace, the dashboard keeps its own temp files (images pasted into the new-job prompt) in `./.sarban/`, and setup keeps its record and the folder's settings there. It is made only when something is first written there, never by just opening the dashboard, and it holds a `.gitignore` of `*` so it never shows in `git status`. Chain logs and state go in the project's `tmp/chain-runs/`, which also gets a `*` `.gitignore`. Inside this workspace nothing moves: temp files stay in `tmp/`.

**Updating.** The copy inside the file is as new as your last install. Run `./sb agents-install` again after pulling. `./sb agents-install --status` says whether the installed file matches what this checkout would build (exit 1 when missing or out of date, or when the `sarban` link or a chain shim is missing). For `claude-chain` and `chain-watch` it prints `shim`, `link to <target>`, `missing` or `other file`. If a `sarban` that is not this link is already in the folder, the install leaves it alone and says so; `--force` moves it aside as `sarban.bak-<timestamp>`. `--bin-dir DIR` installs somewhere else, `--build-only` only builds (to `tmp/sbagents/sbagents`).

**Uninstall.** `./sb agents-install --uninstall` removes `~/.local/bin/sbagents`, the `sarban` link and the two chain shims. It only removes a file that is an `sbagents` bundle, a `sarban` that is its link, and a `claude-chain` or `chain-watch` that is its shim. Delete `~/.cache/sarban/sbagents/` too if you want the unpacked copies gone.

**Limits.**

- The Sarban hooks and `CLAUDE.md` rules (auto-commit, guardrails) apply only to jobs whose folder is this workspace. Jobs in other repos follow that repo's own setup. Setup there adds a rule file with the commit rules, but not the hooks (see [Limits Outside a Checkout](#limits-outside-a-checkout)).
- The sidekick is the same until you install it for every project: `./sb agents-cli sidekick install` (or `sbagents cli sidekick install`). See [Subagents](#subagents).
- `U` (the `/fix-pr-loop` fix) needs the `fix-pr-loop` skill installed for that project or for your user. Without it the dashboard says so and launches nothing. To install it for your user:

  ```bash
  ln -s <checkout>/.devin/skills/fix-pr-loop ~/.claude/skills/fix-pr-loop
  ```

- Needs `python3` 3.10 or newer and `bash` on `PATH`. macOS and Linux only.

## Install From a Release

You do not need a Sarban checkout to use the dashboard or setup. Install the `sarban` command from a GitHub release:

```bash
curl -fsSL https://github.com/andfaulkner/sarban/releases/latest/download/install.sh | bash
```

It needs `python3` 3.10 or newer, `curl` or `wget`, and `shasum` or `sha256sum`. It downloads the release's `sarban` file and `SHA256SUMS` into a temp folder, checks the sum (and stops on a mismatch), then runs `sarban install`. That puts the file at `~/.local/bin/sbagents` with a `sarban` link beside it, and two shims, `claude-chain` and `chain-watch`, that run `sarban chain` and `sarban chain-watch`. A `claude-chain` or `chain-watch` already there (such as a link from `./sb chain-install`) is kept. The temp folder is removed. Make sure `~/.local/bin` is on your `PATH`.

Options (pass them after `bash -s --`, or run a downloaded `install.sh`):

| Option | What it does |
|--------|--------------|
| `--version vX.Y.Z` | Install that release instead of the latest |
| `--bin-dir DIR` | Install into `DIR` instead of `~/.local/bin` |
| `--from DIR_OR_URL` | Take `sarban` and `SHA256SUMS` from a local folder or another base URL |
| `--force` | Move aside a `sbagents` or `sarban` in the bin folder that is not Sarban's (never a `claude-chain` or `chain-watch`) |

`SARBAN_REPO` changes the GitHub repo it downloads from.

On its first run `sarban` unpacks its code into `~/.cache/sarban/sbagents/v-<version>/`. Its settings file is `~/.config/sarban/.env`. `sarban --version` names the release. To update, run the install line again. To remove it, delete `~/.local/bin/sbagents`, the `sarban` link, the `claude-chain` and `chain-watch` shims and `~/.cache/sarban/`.

Setup needs `bash` 4 or newer. The installer says so when it finds none (`brew install bash` on macOS). The dashboard itself does not need it.

To build a release yourself from a checkout: `./sb package` (or `scripts/package-release.sh [--tag vX.Y.Z] [--out DIR]`) writes `sarban`, `install.sh` and `SHA256SUMS` into `dist/`. It refuses when a file that goes into the bundle is untracked or differs from `HEAD`. Pushing a `v*` tag runs `.github/workflows/release.yml`, which tests, builds, smoke-tests and publishes the release.

## Set Up Any Folder

Setup is optional. The dashboard, new jobs, queues and chains work in a folder that was never set up. Setup adds Sarban's settings and Claude Code tools to a folder, in one of two shapes:

- **Single repo** (the default): the folder is one codebase. Sarban's rule file, skills and agents go on top of it.
- **Polyrepo workspace**: the folder holds several repos under `repos/`, plus generated files that say what each repo does and how they connect, like a Sarban checkout.

### Starting setup

From the dashboard (`sarban` in that folder), on the Jobs tab:

- **The empty job area.** In a folder that is not set up and has no jobs, the area shows `Sarban is not set up in this folder.` and a blue **Setup** button. Press Enter or click it.
- **The Models row.** A **Setup** button sits just left of `⛓ Chains`. Once the folder is set up it reads **Rerun setup**. On a narrow terminal it is the first item to go.
- **The menus.** `≡` and a right-click on empty space have `Set up Sarban in this folder…`, or `Rerun setup…` once it is set up.

The dashboard asks for the type: **Single repo** or **Polyrepo workspace**, with the cursor on Single repo. If you pick polyrepo in a folder that looks like one codebase (it is a git repo, has a build file such as `package.json`, a `src/`, `lib/` or `app/` folder with files, or five or more source files), it lists why and asks again, with the cursor on Back. Then it leaves the screen, runs setup in the terminal, and waits for Enter. Back in the dashboard it flashes `Setup finished: <type>` or `Setup did not finish (exit N)`.

From the command line, run `sarban setup` in the folder. It asks the same questions. Its options (`sarban setup -h`):

| Option | What it does |
|--------|--------------|
| `--type single\|polyrepo` | The type (asked when not given) |
| `--root DIR` | The folder to set up |
| `--rerun` | Run again without asking first |
| `--confirmed-codebase` | Skip the "looks like one codebase" question |
| `--defaults` | Ask nothing: every question takes its default and no selector opens |
| `--no-ai` | Skip every step that runs `claude -p` |
| `--select all\|a,b` | Polyrepo: the repos to select, with no selector |
| `--clone a,b` | Polyrepo: repos of your GitHub org to clone |
| `--clone-url URL` | Polyrepo: a git URL to clone into `repos/` (repeatable) |

**Which folder.** A single repo is the top of the git repo you are in (the current folder outside git). A polyrepo workspace is the current folder. Once set up, the folder's record decides. `$HOME` and `/` are refused.

**Inside a Sarban checkout**, also in a repo under its `repos/`, the button and `sarban setup` run that checkout's own `./sb setup`. No type is asked. The checkout counts as set up once `.claude/selected-repos.txt` exists.

### Single repo, step by step

1. **Settings.** Which of Sarban's settings to use here (see [Settings in a set-up folder](#settings-in-a-set-up-folder)).
2. **Checks** for `git` and `gh`.
3. **Trust.** Claude Code starts no background job in a folder it does not trust. When it does not trust this one yet, setup opens Claude Code so you can answer its own trust question; it closes once you have. With `--defaults`, or without a terminal, nothing opens: the dashboard asks when you start the first job.
4. **Base branch.** `dev` if the repo has `origin/dev`, else `main`, or `master` when only that exists. You confirm or type another.
5. **Claude Code tools.** It asks about each optional group, then copies the files (the kit).
6. **CLAUDE.md.** When the repo has none and `claude` is on `PATH`, it offers to have Claude write one.
7. **git status.** Offers to list Sarban's files in the repo's `.git/info/exclude`, so they stay out of `git status`. That file is local; nothing is committed.
8. **Machine tools.** The turn hook (exact working / idle states in the dashboard), PinchTab, and the Claude Code plugins (off by default for a single repo).
9. **The record** and a summary of what was written.

It writes into the folder:

| Path | What it is |
|------|------------|
| `.sarban/setup.json` | The record: type, root, dates, run count, settings choices, base branch, kit files and their sums |
| `.sarban/.env` | The folder's own settings (mode 0600) |
| `.sarban/.gitignore` | `*`, so `.sarban/` never shows in `git status` |
| `.claude/rules/sarban.md` | Tells Claude what Sarban added, the base branch, and how background jobs commit their work |
| `.claude/agents/sidekick.md`, `.claude/rules/sidekick.md` | Sidekick group: a cheaper model for mechanical work |
| `.claude/skills/create-chain`, `feature-chain` | Chains group: write a chain file and run it (`claude-chain <file>` or `sarban chain <file>`). Skipped when your own skills folder already has `create-chain` |
| `.claude/skills/commit`, `create-pr`, `review-pr`, `fix-pr-checks`, `fix-pr-loop`, and `.devin/skills/fix-pr-loop` | Commits and PRs group |
| `CLAUDE.md` | Only if you said yes and the repo had none |

An existing `CLAUDE.md` is never edited. Claude Code loads `.claude/rules/*.md` by itself.

### Polyrepo workspace, step by step

1. **Start.** Makes `repos/`, `.claude/` and `.sarban/`. Settings, checks, Claude Code's trust question for the folder (as in a single repo), the GitHub org (`GITHUB_ORG`, when set or typed), then the Claude Code tools, which here also include the polyrepo group and the specialist agents.
2. **Find repos.** Scans `repos/`. Git repos that sit directly in the folder can be used where they are (one question for all; a repo with no `origin` is skipped and listed). Then the repo selector, or `--select`. With no repos found yet, the selector is skipped.
3. **Clone.** Asks for git URLs to clone into `repos/`. In an interactive run with an org and a signed-in `gh`, the clone browser opens; it asks ssh or https once first.
4. **Context files.** Writes the repo lists and base branches. It asks before each Claude step: a `CLAUDE.md` for repos that lack one, `repo-details.md`, `repo-oneliners.txt` and the integration map (that one can take minutes). Without Claude the one-liners are written from each repo's files.
5. **Finish.** The git-status offer (only when the folder is inside a git repo), machine tools (plugins on by default here), the record and a summary.

With no repos selected it still finishes and says how to add some. It never deletes a repo. It never reads the repos or repo lists of the Sarban checkout, and never offers `REPO_SOURCES` or `REPO_EXTERNAL_*`.

It writes, besides the `.sarban/` files and `.claude/rules/sarban.md`:

| Path | What it is |
|------|------------|
| `repos/<name>/` | The repos you cloned |
| `.claude/selected-repos.txt`, `selected-repo-paths.txt` | The repos you selected, and where each one is |
| `.claude/local-repos.md`, `base-branches.txt`, `repo-oneliners.txt` | What is there, base branch per repo, one line per repo |
| `.claude/repo-details.md`, `.claude/integration-map/` | Written by Claude, if you said yes |
| `.claude/settings.local.json` | `permissions.additionalDirectories` for repos that live outside `repos/` |
| `CLAUDE.md` | A short workspace `CLAUDE.md`, only when the folder had none |
| `.claude/agents/integration-finder.md`, `.claude/skills/integration-finder`, `repo-expert` | Polyrepo group |
| `.claude/agents/<specialist>.md` | Specialists group: `code-reviewer`, `debugger`, `docker-expert`, `frontend-developer`, `performance-engineer`, `php-pro`, `react-specialist`, `refactoring-specialist`, `security-auditor`, `sql-pro`, `test-automator`, `typescript-pro` |
| the sidekick, Chains, and Commits and PRs files | As for a single repo |

The workspace has no `./sb`. Use [the `sarban` commands](#the-sarban-commands).

### If you stop a run

Ctrl-C (or any end before the record is written) on a **first** run takes back what that run made: the folders it created (`repos/`, `.claude/`, `.sarban/`) while they are still empty, and `.sarban/.env` and `.sarban/.gitignore` while they hold nothing of yours (only comment lines, or only `*`). It removes nothing else: a folder or file that was there before the run, or that you put there during it, stays, and so do the Claude Code tools the run had already copied (with the folders that hold them). A stopped **rerun** removes nothing.

### Settings in a set-up folder

Setup reuses Sarban's own settings file (the **base file**) and copies nothing out of it. The base file is the `.env` of the Sarban checkout `sarban` runs from (or was built from, while that still exists), else `~/.config/sarban/.env`.

Setup shows each base value that is not empty, one at a time, as `KEY = value`. Values whose name contains `TOKEN`, `SECRET`, `PASSWORD`, `WEBHOOK` or `KEY` show only their first 4 characters and their length. For each it asks `use it in this folder? [Y/n/e=type another value/a=yes to all the rest]`:

- **Yes** writes nothing. The folder reads the base value live.
- **n** writes `KEY=` (no value) to the folder file: the setting is not used here.
- **e** writes the value you type to the folder file.
- **a** says yes to the rest.

`REPO_SOURCES` and `REPO_EXTERNAL_*` are never offered. `GITHUB_ORG` is offered only for a polyrepo workspace. Your name, email, username and GitHub username are asked only when neither file has them; the answer goes to the base file when it lacks the key (as your default everywhere), else to the folder file.

So the folder's own file, `.sarban/.env`, holds only what differs from the base file. The dashboard reads it first and the base file for every other key. A setting you save in the dashboard goes to the folder file only when that file already has the key; else it goes to the base file. Tokens stay in the base file. A Sarban checkout ignores folder files.

### What a rerun does

Press **Rerun setup** or run `sarban setup` again. The dashboard shows what a rerun does, with the cursor on Cancel; the command line asks `Run setup again? [y/N]` (`--rerun` skips that). The type is kept: a different `--type` is an error. A rerun:

- asks about Sarban's settings that are new since, and offers to go through all of them again
- updates Sarban's skills, agents and rules that you have not edited, and leaves the ones you edited alone and lists them
- offers the tool groups you skipped last time
- checks the turn hook and the optional tools again
- for a polyrepo workspace: scans `repos/` again with your selection kept and can clone more, rewrites the repo lists and base branches, and rebuilds repo details and the integration map only when the repo list changed or they are missing

It does not touch your code, commits, jobs, chains or queues, and it never deletes a repo or a file.

## The `sarban` Commands

`sarban` (or `sbagents`) with no arguments opens the dashboard. These work in the current folder:

| Command | What it does |
|---------|--------------|
| `sarban setup [options]` | Set up Sarban here, or run setup again |
| `sarban git <cmd> [args]` | Git across the workspace's repos (`status`, `branches`, `changes`, `diff`, `pull`, `checkout`, `log`, `pr`) |
| `sarban status`, `branches`, `changes`, `pull` | Short for `sarban git <cmd>` |
| `sarban regenerate-context [--all \| --repo-details \| --integration-map]` | Rebuild `repo-details.md` and `integration-map/` |
| `sarban chain <file> [options]` | Run a chain file, as `claude-chain` does (`sarban chain --help`) |
| `sarban chain-watch start \| status \| wait ...` | Start a chain detached and watch it, as `chain-watch` does |
| `sarban install [--bin-dir DIR] [--force]` | Install this file as `sbagents` and `sarban`, with the `claude-chain` and `chain-watch` shims (only the built file does this) |

The git commands and `regenerate-context` work in a polyrepo workspace that `sarban setup` made, from its root or any folder in it. Elsewhere they exit with `not in a Sarban polyrepo workspace (run: sarban setup)`. In a Sarban checkout they tell you to use `./sb`.

## Limits Outside a Checkout

- Setup needs `bash` 4 or newer. macOS and Linux only.
- Sarban's hooks (auto-commit check, guardrails, typecheck, session export) stay tied to the Sarban checkout. A set-up folder gets the commit rules as text in `.claude/rules/sarban.md`, with no hook behind them.
- Setup outside a checkout does not set up the status line, coworkers, repo migration or git credentials.
- `./sb ticket`, `worktree`, `standup`, `post-pr`, `what-next` and `docker-monitor` work only in a Sarban checkout.
- The chain skills are copied into the folder, not into your own skills folder. To get `/create-chain` and `/feature-chain` in every repo, run `./sb chain-install` from a checkout. The specialist agents go only into a polyrepo workspace, because they read its generated files.
- An installed `sarban` does not update itself. Run the install line again.

## Daily-Work Helpers

| Command | What you get |
|---------|--------------|
| `./sb standup [day \| N \| YYYY-MM-DD]` | A standup write-up from your commits, PRs, Jira and Slack activity. `/write-standup-info` is the skill; `/write-standup-info-async` formats it for a Slack post |
| `./sb what-next` | The facts behind `/what-next`: in-flight git work, your PRs and review requests, tickets by the action they need, finished jobs. The skill turns them into a prioritized list |
| `./sb slack-catchup` | Missed messages, unanswered threads and promises you made, over the last 14 days. Read-only. `--save` keeps the report in `tmp/slack-catchup/` |
| `./sb briefing` | A morning briefing built on the standup data, saved in `~/briefings/`. `--install` schedules it for 8:15 on weekdays (macOS launchd); `--uninstall` removes that |
| `./sb jira-tickets` | Your assigned Jira tickets, sorted by status |
| `./sb github-prs` | Your open PRs, with links |
| `./sb post-pr` | A review request posted to one of `SLACK_PR_CHANNELS`, with reviewers tagged |

Standup, Slack catch-up and the briefing call `claude` to write the result, so they need Claude Code signed in.

## What Claude Code Loads Here

Everything in this section is committed, so everyone who uses the workspace gets the same behaviour.

A folder set up with `sarban setup` gets only part of this: the rule file `.claude/rules/sarban.md`, the sidekick, `/create-chain`, `/feature-chain`, `/commit`, `/create-pr`, `/review-pr`, `/fix-pr-checks`, `/fix-pr-loop` and, in a polyrepo workspace, `/repo-expert`, `/integration-finder` and the specialist agents. No hooks and no status line. See [Set Up Any Folder](#set-up-any-folder).

### Skills

Skills live in `.claude/skills/`. Four of them are kept in `.devin/skills/` and linked from there so Devin sessions get them too, and the two glossary skills are kept in `plugins/aiw/skills/`.

| Area | Skills |
|------|--------|
| Commits and PRs | `/commit`, `/create-pr`, `/git-wrap-changes`, `/git-worktrees`, `/my-github-prs`, `/post-pr-to-channel` |
| Reviewing and fixing PRs | `/review-pr` (review in your voice), `/fix-pr-checks` (one bounded pass on checks and comments), `/fix-pr-loop` (loop until the PR is clean), `/review-pr-and-fix-loop` (both), `/dispatch-comment-fix` (send one review comment to a background job) |
| Tickets | `/implement-ticket` (Jira ticket to open PRs across the repos it touches), `/my-jira-tickets`, `/jira-comment` |
| Chains and jobs | `/create-chain`, `/feature-chain`, `/rename-job` |
| Daily work | `/write-standup-info`, `/write-standup-info-async`, `/what-next`, `/slack-catchup` |
| Repos and terms | `/repo-expert <name>` (load one repo's context on demand), `/integration-finder` (rebuild the integration map), `/glossary-search`, `/glossary-add` |
| Tooling | `/claude-expertise` (Claude Code reference; used when writing skills and agents), `/curses-tui` (rules for the dashboard's curses code), `/verify-tui` (run the dashboard headless, diff its frames against golden frames cell by cell, and fail on a change outside the region you expected), `/pinchtab` (browser automation), `/scrape-site` (save all the text of a website as markdown, with a script and no model in the loop) |

### Subagents

`.claude/agents/` defines the subagents Claude can hand work to:

- **Specialists:** `code-reviewer`, `debugger`, `security-auditor`, `performance-engineer`, `refactoring-specialist`, `test-automator`, `typescript-pro`, `react-specialist`, `frontend-developer`, `php-pro`, `sql-pro`, `docker-expert`
- **Workspace helpers:** `integration-finder` (writes the integration map), `skill-author` (writes skills and agents in the background), `sidekick` (a cheaper model for mechanical work such as searches, test runs and bulk edits)

The sidekick can work in every project, not only this workspace:

```bash
./sb agents-cli sidekick install
```

It copies `.claude/agents/sidekick.md` and `.claude/rules/sidekick.md` to your own `~/.claude/agents/` and `~/.claude/rules/`, which Claude Code reads for every project. That covers every Claude session on this machine, started from the dashboard or by hand. A project with its own `.claude/agents/sidekick.md` keeps using that one. The dashboard updates the copies at start when the files here change. A file there that the command did not write is never overwritten. `./sb agents-cli sidekick` shows whether it is installed; `./sb agents-cli sidekick uninstall` removes it.

### Rules

`.claude/rules/` holds short rules that Claude loads on top of `CLAUDE.md`. Some apply everywhere: write in plain English, check for existing tooling first, no attribution trailers on commits, no worktree isolation for this repo, PinchTab for browser work, where docs and handoff files go, which folders are off limits. Others load only for matching files, such as the shell-script and setup-script rules.

### Hooks

`.claude/settings.json` wires these scripts from `scripts/hooks/`:

| Script | Runs | What it does |
|--------|------|--------------|
| `bash-guardrails.sh` | Before a Bash command | Blocks `git reset --hard`, a bulk `git checkout origin/<branch> -- .` and attribution trailers in commit messages. Stops `gh`, `npm install` and `git config` writes inside the sandbox, where they fail |
| `pre-commit-guard.sh` | Before `git commit` | Blocks the commit if a `.secrets` file is staged or the repo's `npm run lint` fails |
| `file-guardrails.sh` | Before an edit | Blocks edits to the files listed in `.claude/protected-paths.txt` |
| `post-edit-typecheck.sh` | After an edit | Formats the edited file with the repo's formatter (biome, eslint or prettier) |
| `auto-commit-check.sh` | When a job stops | Sends a background job back once if it left its own edits uncommitted |
| `auto-export-hook.sh` | When a session stops | Exports the session transcript to `docs/claude-sessions/` (local-only) |
| `session-auth-check.sh` | At session start | Checks your GitHub and Jira logins and tells Claude what is expired |
| `notification-redirect.sh` | On a notification | For background jobs, sends a notification that opens the job when clicked |

`scripts/seed-gh-token-cache.sh` also runs before tool calls. It caches your `gh` token in `tmp/.gh-token-cache` so git can sign in from inside the sandbox.

`scripts/automation/agents-sessionend-hook.sh` is optional and not wired. Register it as a SessionEnd hook yourself if you want session ends logged for the dashboard.

### Status line

`.claude/statusline.sh` is the Claude Code status line: model, context used, cost, duration, lines changed, effort, rate limits, and the sidekick's model. It also saves the rate limits where the dashboard can show them. Setup offers to turn it on.

## Configuration

`.env` holds your settings. `.env.example` lists every key with a comment. The ones most people set:

| Key | What it does |
|-----|--------------|
| `GITHUB_ORG` | GitHub org or user whose repos setup lists and offers to clone |
| `JIRA_DOMAIN`, `JIRA_EMAIL`, `JIRA_API_TOKEN` | Your Jira Cloud site and login, for Jira links and API calls |
| `SLACK_WORKSPACE_URL` | Your Slack workspace URL (used by `/slack-catchup` and PR posts) |
| `SLACK_PR_CHANNELS` | Channels that `./sb post-pr` posts review requests to (`name\|ID` pairs) |
| `SB_AGENTS_REVIEW_CHANNELS` | Channels the `./sb agents` PRs tab reads review requests from |
| `REPO_SOURCES`, `REPO_EXTERNAL_FILE` | Where repos are found (see above) |

Docker support is opt-in. Export these in your shell profile (not `.env`):

- `SB_DOCKER_DEV_PREFIXES` — name prefixes of dev-server containers, so the Docker views show a build phase (`SB_AGENTS_DOCKER_DEV_PREFIXES` still works as a fallback)
- `SB_DOCKER_DEP_GRAPH` — which containers depend on which (`./sb docker-monitor` only)
- `SB_WORKTREE_DOCKER_REPO`, `SB_WORKTREE_DOCKER_SERVICES`, `SB_WORKTREE_DOCKER_MOUNT` — let `./sb worktree` write a `docker-compose.override.yml` for a ticket's worktrees

To block edits to generated or managed files, list them in `.claude/protected-paths.txt` (local to you, gitignored). The format is in `scripts/hooks/file-guardrails.sh`.

## Directory Layout

```
sarban/
  sb                     CLI entry point — run ./sb for the menu
  CLAUDE.md              Instructions Claude Code reads in this workspace
  README.md              This file
  CHANGELOG.md
  .env.example           Environment variable template
  .mcp.json.example      MCP server config template
  package.json           Test scripts and changelog hooks
  vitest.config.ts       The test projects

  repos/                 Child git repositories (dynamic, per-developer, gitignored)
    my-backend/            Whatever repos you selected during setup
    my-frontend/           ...

  scripts/               Workspace scripts
    setup/                 ./sb setup and its libraries; setup-project.sh, setup-single.sh,
                           setup-polyrepo.sh (setup in any folder); kit.json and templates/
                           (the Claude Code files setup copies into a folder)
    hooks/                 Hook scripts wired in .claude/settings.json
    sb-git, sb-ticket, sb-worktree      Multi-repo git, tickets, worktrees
    sb-agents, sb-agents-*.py, sb-bg    The agent dashboard and ./sb bg
    claude-chain, chain-watch.py        Chains
    sbagents.py, sbagents-install.py    The dashboard for any folder
    sb-agents-setup.py                  Setup state, record and kit (used by the dashboard)
    sarban-project.sh                   sarban setup / git / regenerate-context
    install.sh, package-release.sh      Install from a release; build one (./sb package)
    standup.sh, what-next.py, slack-catchup.sh, briefing/, post-pr-to-channel.mjs
    work-tracker/          Scans branches, PRs and Jira for ./sb ticket
    implement-ticket/      Helpers for /implement-ticket
    docker-monitor/        ./sb docker-monitor (Node)

  .claude/               Claude Code configuration
    settings.json          Shared permissions, hooks, sandbox
    skills/  agents/  rules/
    statusline.sh          The status line
    agent-categories.txt   Categories for ./sb bg and job tags
    selected-repos.txt     Generated: your current repo selection
    base-branches.txt      Generated: base branch per repo
    repo-details.md        Generated: per-repo architecture reference
    repo-oneliners.txt     Generated: one line per repo
    local-repos.md         Generated: repo availability summary
    integration-map/       Generated: how the repos depend on each other
  .devin/                Devin configuration and skills
  plugins/aiw/           Workspace plugin (glossary skills and script)
  .github/workflows/     CI for the dashboard and setup tests; release.yml publishes a release

  docs/
    reference/             Code map and field guide for ./sb agents
    todos/                 Plans and design notes for workspace features
    tools/                 Notes on workspace tools
    prompts/               chain-step-preamble.md; your chain files (local-only)
    tickets/               Ticket plans, by Jira project (local-only)
    claude-sessions/       Exported session transcripts (local-only)
  tests/                 Workspace tests (Vitest)
  tmp/                   Temp files: chain runs, handoffs, caches (local-only)
  dist/                  Release files from ./sb package (local-only)
  scratch/               Yours, for experiments (local-only; make it if you want it)
```

**Key distinction:** `.gitignore` ignores everything and then allows the shared parts back in. `repos/`, `scratch/`, `tmp/`, `.env`, `.mcp.json`, `docs/tickets/`, `docs/claude-sessions/`, your own files in `docs/prompts/` and the generated files in `.claude/` are developer-specific. The scripts, tests, docs, skills, agents, rules and root config files are committed and shared.

## Tests

The workspace's own tooling is tested with Vitest. The dashboard's Python tests run through it too.

```bash
npm install
./sb test                           # Everything
./sb test --project sb-agents       # One project
npx vitest run --project claude-chain --project chain-watch
```

Each area has its own project in `vitest.config.ts`: `sb-agents`, `sbagents`, `claude-chain`, `chain-watch`, `what-next`, `hooks`, `statusline`, `standup`, `standup-async`, `sb-menu`, `setup-env`, `setup-project`, `discover-repos`, `clone-repos`, `install-pinchtab`, `fix-pr-loop`, `dispatch-comment-fix`, `scrape-site`, and `unit` / `integration` / `e2e` for the repo migration tool.

Run the chain tests outside the Claude Code sandbox, because they use `nohup`. CI (`.github/workflows/sb-agents-tests.yml`) runs the `sb-agents` project on pushes and PRs that touch the dashboard, and the `setup-project` project when the setup scripts change.

The setup tests run each setup in temp folders with a temp `HOME` and stub `claude`, `gh` and `npm` first on `PATH`:

```bash
npx vitest run --project setup-project                 # dispatcher, settings, single and polyrepo setups
npx vitest run --project sb-agents tests/sb-agents/setup-state.test.ts tests/sb-agents/dash-setup.test.ts
npx vitest run --project sbagents                      # the bundle, sarban setup / git, release builds, install.sh
```

`tests/sb-agents/setup-integration.test.ts` drives the real dashboard under `ht`, so run it outside the sandbox.

## Documentation

- **[CLAUDE.md](./CLAUDE.md)** — Instructions and conventions for Claude Code in this workspace
- **[CHANGELOG.md](./CHANGELOG.md)** — What changed, by release
- **[sb agents field guide](https://claude.ai/artifact/6kSR2BzELWuSvvMCBKvQcG)** — How to use the `./sb agents` dashboard (dated 2026-11-27)
- **[`docs/reference/sb-agents-code-map.md`](./docs/reference/sb-agents-code-map.md)** — The dashboard's files and where it keeps state
- **[`scripts/TICKET-WORKFLOW.md`](./scripts/TICKET-WORKFLOW.md)** — Working on tickets that span repos
- **[`scripts/docker-monitor/README.md`](./scripts/docker-monitor/README.md)** — The Docker monitor
- **[`docs/tools/web-scraping-options.md`](./docs/tools/web-scraping-options.md)** — Site-scraping tools compared, and why `/scrape-site` works the way it does
- **`docs/todos/`** — Plans and design notes for workspace features
- **`.claude/repo-details.md`** — Generated per-repo reference for your selected repos
- **`docs/investigations/`** — Research documents and architectural decisions (created when needed)
- **Individual repo CLAUDE.md files** — Detailed repo-specific guidance (in `repos/<name>/CLAUDE.md`)

## Troubleshooting

- **Wrong repos or stale context** — Re-run `./sb setup`
- **Type errors or build failures after a branch switch** — Check that every repo is on a compatible branch (`./sb branches`), then reinstall dependencies and rebuild in the affected project
- **Stale generated docs** — `./sb regenerate-context`
- **Git auth failures inside the Claude Code sandbox** — `./sb fix-git`
- **A setup or standup script complains about bash** — Install bash 4 or newer (`brew install bash` on macOS)
- **The dashboard's job data looks wrong** — `./sb agents-cli doctor` checks it; `./sb agents-cli zombies` lists jobs that have stopped producing output
- **Setup in another folder went wrong** — `sarban setup` again is safe: it keeps the type and your edits. `sarban cli setup state` shows what the dashboard sees, and `sarban --where` shows the settings files in use
- **`sbagents` runs old code** — `sbagents --where` shows which copy it uses; `./sb agents-install` rebuilds it
