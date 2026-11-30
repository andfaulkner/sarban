# Sarban — AI-Powered Polyrepo Development Workspace

A meta-repository for working across many git repos at once with Claude Code. It doesn't contain application code. It manages a dynamic set of child repositories and adds tooling, documentation, and AI-assisted workflows on top of them.

**The name:** Sarban is a conductor who keeps all the parts in sync — like this tool does for your repos.

Note: work in progress.

## How It Works

The core of this repo is the **setup script**. You clone the repositories you need into `repos/` (or point Sarban at repos elsewhere on disk), then run setup. It detects what you have, lets you choose which repos you actively work with, and generates the configuration, Claude Code context, and skills for that selection.

Different developers work on different parts of a polyrepo ecosystem. A frontend developer might clone a handful of UI repos. A backend developer might clone an API and a shared library. Setup adapts to whatever you have — there is no fixed set of repos. If you switch to different work, change your selection and regenerate.

## Quick Start

**Prerequisites:** Node.js v18+, `git`, and the `gh` CLI. Add Docker or other tools only if your own repos need them.

```bash
git clone git@github.com:your-org/sarban.git sarban
cd sarban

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
```

Re-run `./sb setup` any time you clone new repos, want to change your selection, or need to regenerate context.

## Directory Layout

```
sarban/
  CLAUDE.md              AI assistant instructions
  README.md              This file
  .env.example           Environment variable template
  .mcp.json.example      MCP server config template

  repos/                 Child git repositories (dynamic, per-developer, gitignored)
    my-backend/            Whatever repos you selected during setup
    my-frontend/           ...
    ...                    ...

  docs/                  Documentation: reference/, todos/, tools/, prompts/
  scratch/               Developer workspace for experiments (direct use)
  tmp/                   Programmatic temp files (automated use)

  sb                     CLI entry point — run ./sb for interactive menu
  scripts/               Workspace scripts (setup, git, tickets, worktrees, agents,
                         work-tracker, briefing, an optional session-end hook)
  plugins/aiw/           Workspace plugin (glossary skills)
  tests/                 Workspace tests (Vitest)
  .claude/               Claude Code configuration (settings, rules, agents, skills)
    selected-repos.txt     Generated: your current repo selection
    local-repos.md         Generated: repo availability summary
    repo-details.md        Generated: per-repo architecture reference
    skills/                Claude Code skills
  .devin/                Devin configuration and skills
```

**Key distinction:** `repos/`, `scratch/`, `tmp/`, `.env`, `.mcp.json` and the generated files in `.claude/` are gitignored and developer-specific. The scripts, tests, docs, skills, rules and root config files are committed and shared.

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

## Multi-Repo Git Utility

Operates across all your selected repos:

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

For branches that span repos, see `./sb ticket` (ticket-aware branches) and `./sb worktree` (one worktree per repo). Run `./sb help` for every command.

`scripts/work-tracker/sync-all.sh` (run by hand) scans your branches, PRs and Jira tickets into `.claude/work-tracker/state.json`; `./sb ticket create` uses it to find a ticket's repos.

## Claude Code Skills

These are the main ones. Every skill lives in `.claude/skills/` (or `plugins/aiw/skills/`).

| Skill | Purpose |
|-------|---------|
| `/commit` | Commit staged changes with an auto-generated message |
| `/create-pr` | Create a PR with auto-generated description |
| `/repo-expert <name>` | Load a repo's CLAUDE.md and key details on demand |
| `/implement-ticket` | Take a Jira ticket to open PRs across the repos it touches |
| `/feature-chain` | Plan a feature, run the plan as a `./sb chain`, watch it to the end and report |
| `/fix-pr-checks`, `/fix-pr-loop` | Fix failing checks and review comments on a PR |
| `/review-pr` | Review a PR and post the findings |
| `/write-standup-info` | Generate daily standup from recent commits and PRs |
| `/what-next` | Gather your in-flight work and suggest what to do next |
| `/glossary-search`, `/glossary-add` | Look up or add your own domain terms (`/aiw:` plugin) |
| `/claude-expertise` | Claude Code configuration and usage reference |

## Available Repositories

There is no fixed list. After you run `./sb setup`, the repos you cloned (or pointed Sarban at) appear in `.claude/selected-repos.txt`, with one-line descriptions in `.claude/repo-oneliners.txt` and details in `.claude/repo-details.md`. Run `./sb list-repos` to see them.

Select only what you work with. Setup handles the rest. For per-repo commands and conventions, use `/repo-expert <name>`.

## Agent Dashboard

`./sb agents` is a terminal dashboard for Claude Code background jobs and Devin sessions. It has grown a lot of keys, so there is a guide:

- **[sb agents field guide](https://claude.ai/artifact/6kSR2BzELWuSvvMCBKvQcG)** (dated 2026-11-27) — keys, table columns and states, queues, the PRs / Jira / Docker tabs, `./sb bg`, `./sb agents-cli`, where state lives, troubleshooting

Press `?` inside the dashboard for the key list that matches the code you are running.

Opening a job (Enter, →, a click) shows its Claude thread view or Devin session in a panel on the right while the job list stays live on the left. This is the default when tmux 3.2 or newer is installed: the dashboard runs inside its own tmux host (socket `sb-agents-ui`). Shift-Tab or Ctrl-Shift-← / → switch panes, Ctrl-Shift-↑ / ↓ go full screen and back, Alt-Shift-← / → or dragging the divider resize it (the width is remembered), and ← in the job closes the panel. `O` opens a job full screen, and Settings › General "Open jobs in" makes full screen the default. Below 121 columns jobs open full screen. Without tmux, or with `SB_AGENTS_PANEL=0`, a job opens full screen and ← at an empty prompt brings you back with that job selected, as before. Plan: `docs/todos/todo-agents-job-panel.md`.

Jobs commit their own work. A job started with `./sb bg`, `./sb chain` or the dashboard commits the files it changed without being asked, naming them on the commit (`git commit -m "…" -- <files>`, never `git add -A` or a bare `git commit`, because jobs share one working tree and index). It does not push. The rules are in `CLAUDE.md` under "Background Jobs Commit Their Own Work"; `scripts/hooks/auto-commit-check.sh` sends a Claude job back once if it stops with its own edits uncommitted, and Devin sessions get the same instruction in their prompt. Export `SB_AUTO_COMMIT=0` before launching to turn it off.

The guide's source is `docs/reference/sb-agents-guide.html`. To update it, edit that file, bump the date in the header stamp, and republish it to the same artifact URL (pass the URL as `url` to the Artifact tool).

## Chains From Any Repo

`./sb chain` runs a markdown file of prompts as a sequence of background agents. To use it outside this workspace, run this once:

```bash
./sb chain-install        # --status to check, --uninstall to remove
```

It links `claude-chain` and `chain-watch` into `~/.local/bin`, and the `/create-chain` and `/feature-chain` skills into `~/.claude/skills`. Then, in any repository:

```bash
claude-chain docs/prompts/my-work-2026-11-27-prompt.md --stop-on-fail
claude-chain --pick       # choose from the repo's docs/prompts/*-prompt.md
claude-chain --where      # show the project root and state dir it resolved
```

and `/create-chain` writes a chain file for that repository. `/feature-chain` plans a feature there, runs it as a chain and watches it to the end (it drives `chain-watch start | status | wait`). The project is the git repository you run the command from. Step state and logs go in its `tmp/chain-runs/`, which the runner keeps out of `git status`. Every step is told to commit its own work, naming its files, the way background jobs do here. All four links point into this checkout, so `git pull` here updates them.

## The Dashboard From Any Folder

`sbagents` opens the same dashboard as `./sb agents` from any folder, with no Sarban checkout there. It is one executable file that carries its own copy of the dashboard code. Install it once:

```bash
./sb agents-install       # builds the file and copies it to ~/.local/bin/sbagents
```

Then, in any folder:

```bash
sbagents                  # the dashboard (same options as ./sb agents, e.g. --open <id>)
sbagents cli <cmd> ...    # = ./sb agents-cli <cmd> ... (global options go first: cli --jobs-dir J list)
sbagents prs              # = ./sb prs
sbagents jira             # = ./sb jira
sbagents --version        # bundle version, build time, source checkout, commit
sbagents --where          # which code this run uses, and where its settings come from
```

The Jobs tab lists the jobs started in the folder you run it from (and below it). `*` shows every project. New jobs, Devin sessions, the queue and the chain launcher (`H`) all work in that folder. `H` lists its `docs/prompts/*-prompt.md` and runs a chain with the `claude-chain` that ships inside `sbagents`.

**Live code or the bundled copy.** While the checkout `sbagents` was built from still exists, it runs the live code from that checkout. So it is always current and reads the checkout's `.env` and `.claude/agent-categories.txt`, exactly as `./sb agents` does. If the checkout is moved or deleted, `sbagents` unpacks its own copy into `~/.cache/sarban/sbagents/v-<version>/` (once per version, the three newest are kept) and runs that. `SBAGENTS_SOURCE=bundle` forces the bundled copy, `checkout` forces the checkout, and a path picks another checkout. `sbagents --where` shows which one ran and why.

**Settings without a checkout.** The bundled copy reads `.env` from the source checkout if it is still there, else `~/.config/sarban/.env`. Categories come from `~/.config/sarban/agent-categories.txt` if you make one, else the copy shipped in the bundle. `SBAGENTS_CONFIG_DIR` and `SBAGENTS_CACHE_DIR` move those two folders. Jobs, the sidecar, prefs and caches stay in `~/.claude/` as always.

**`.sarban/`.** In a folder that is not a Sarban workspace, the dashboard keeps its own temp files (today: images pasted into the new-job prompt) in `./.sarban/`. It is made only when something is first written there, never by just opening the dashboard, and it holds a `.gitignore` of `*` so it never shows in `git status`. Chain logs and state go in the project's `tmp/chain-runs/`, which also gets a `*` `.gitignore`. Inside this workspace nothing moves: temp files stay in `tmp/`.

**Updating.** The copy inside the file is as new as your last install. Run `./sb agents-install` again after pulling. `./sb agents-install --status` says whether the installed file matches what this checkout would build (exit 1 when missing or out of date). `--bin-dir DIR` installs somewhere else, `--build-only` only builds (to `tmp/sbagents/sbagents`).

**Uninstall.** `./sb agents-install --uninstall` removes `~/.local/bin/sbagents`. It only removes a file that is an `sbagents` bundle. Delete `~/.cache/sarban/sbagents/` too if you want the unpacked copies gone.

**Limits.**

- The Sarban hooks and `CLAUDE.md` rules (auto-commit, guardrails, the sidekick) apply only to jobs whose folder is this workspace. Jobs in other repos follow that repo's own setup.
- `U` (the `/fix-pr-loop` fix) needs the `fix-pr-loop` skill installed for that project or for your user. Without it the dashboard says so and launches nothing. To install it for your user:

  ```bash
  ln -s <checkout>/.devin/skills/fix-pr-loop ~/.claude/skills/fix-pr-loop
  ```

- Needs `python3` 3.10 or newer and `bash` on `PATH`. macOS and Linux only.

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

## Documentation

- **[CLAUDE.md](./CLAUDE.md)** — Instructions and conventions for Claude Code in this workspace
- **[sb agents field guide](https://claude.ai/artifact/6kSR2BzELWuSvvMCBKvQcG)** — How to use the `./sb agents` dashboard (dated 2026-11-27)
- **`.claude/repo-details.md`** — Generated per-repo reference for your selected repos
- **`docs/reference/`** — Reference docs for this workspace's own tooling
- **`docs/investigations/`** — Research documents and architectural decisions (created when needed)
- **Individual repo CLAUDE.md files** — Detailed repo-specific guidance (in `repos/<name>/CLAUDE.md`)

## Troubleshooting

- **Wrong repos or stale context** — Re-run `./sb setup`
- **Type errors or build failures after a branch switch** — Check that every repo is on a compatible branch (`./sb branches`), then reinstall dependencies and rebuild in the affected project
- **Stale generated docs** — `./sb regenerate-context`
- **Git auth failures inside the Claude Code sandbox** — `./sb fix-git`
