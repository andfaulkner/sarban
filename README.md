# Cloudbeds Development Workspace

A meta-repository that provides a shared development environment for the Cloudbeds ecosystem. It doesn't contain application code directly — instead, it manages a dynamic set of child repositories and provides tooling, documentation, and AI-assisted workflows on top of them.

Note: work in progress.

## How It Works

The core of this repo is the **setup script**. You clone whichever Cloudbeds repositories you need into `repos/`, then run the setup script. It detects what you've pulled, cross-references with the Cloudbeds GitHub org, lets you choose which repos you actively work with, and generates all the configuration, Claude Code context, and skills for your specific selection.

Different developers work on different parts of the ecosystem. A frontend developer might clone 5 `mfd-*` repos. A payments developer might clone `payment-sdk-workspaces` and `mfd-folio`. The setup script adapts to whatever you have — there is no fixed set of repos. It also adapts to whatever combination you're currently working with - e.g. if you switch from payments to booking work, just change your selection and regenerate.

## Quick Start

**Prerequisites:** Docker, Node.js v18+, npm configured for `@cloudbeds` scoped packages, `gh` CLI

```bash
git clone git@github.com:cloudbeds/ai-workspace.git cloudbeds
cd cloudbeds

# Clone the repos you work with into repos/
cd repos
git clone git@github.com:cloudbeds/mfd.git
git clone git@github.com:cloudbeds/mfd-common.git
# ... whatever repos you need
cd ..

# Run setup — detects your repos, lets you select, generates everything
./cb setup

# Set up MCP server configuration
./cb setup-mcp

# Fill in your environment config
cp .env.example .env   # then edit with your name, email, GitHub username
```

Re-run `./cb setup` any time you clone new repos, want to change your selection, or need to regenerate context.

## Directory Layout

```
cloudbeds/
  CLAUDE.md              AI assistant instructions (detailed architecture docs)
  README.md              This file
  .env.example           Environment variable template
  .mcp.json.example      MCP server config template

  repos/                 Child git repositories (dynamic, per-developer, gitignored)
    mfd/                   Whatever repos you selected during setup
    mfd-common/            ...
    ...                    ...

  graft/                 Code graph over the selected repos (regenerable, gitignored)
    children/               One graph per selected repo, plus a _workspace/ roster (never inside repos/)
  .graft/                Graft's local build settings (regenerable, gitignored)
  patches/                patch-package diffs applied on install (committed)

  docs/                  Documentation, investigations, reference materials
  scratch/               Developer workspace for experiments (direct use)
  tmp/                   Programmatic temp files (automated use)

  cb                     CLI entry point — run ./cb for interactive menu
  scripts/               Workspace scripts (setup, migrate, git, statusline)
  .claude/               Claude Code configuration (settings, skills, generated context)
    selected-repos.txt     Generated: your current repo selection
    local-repos.md         Generated: repo availability summary
    repo-details.md        Generated: per-repo architecture reference
    skills/                Claude Code skills (generated repo-experts + shared)
```

**Key distinction:** `repos/`, `scratch/`, `tmp/`, `.env`, `.mcp.json` are all gitignored and developer-specific. Everything in `docs/`, `.claude/`, and the root config files is committed and shared.

## What the Setup Script Does

`./cb setup` (or `scripts/setup/setup.sh`) is the single entry point for configuring your workspace. It:

1. **Scans `repos/`** for whatever git repositories you've cloned there
2. **Cross-references with GitHub** to identify which are Cloudbeds org repos
3. **Presents an interactive selection** — choose which of your cloned repos you actively work with
4. **Generates `.claude/selected-repos.txt`** — your active repo list
5. **Generates `.claude/local-repos.md`** — summary of what's available
6. **Generates `.claude/repo-details.md`** — architecture, commands, and conventions for each selected repo (pulled from their CLAUDE.md, package.json, README, and a quick scan of the codebase)
7. **Generates `/repo-expert-<name>` skills** — one Claude Code skill per selected repo, so you can invoke `/repo-expert-mfd-common` for repo-specific expertise
8. **Builds the graft code graph** over the selected repos (`./cb graft build`), unless the selection is unchanged and an index already exists — skip this step with `--no-graft` or `GRAFT_SKIP_BUILD=1`

Everything downstream (cb-git, skills, repo-details) reads from `selected-repos.txt`. Change your selection, re-run setup, and the entire workspace adapts.

## Repos That Live Elsewhere on Disk (`REPO_SOURCES`)

By default, `discover_repos` only sees repos that are immediate children of `./repos/`. If you keep your Cloudbeds checkouts in a category hierarchy (e.g. `~/projects/cloudbeds/microfrontends/mfd-common`) or otherwise want repos to be discovered from arbitrary paths, set `REPO_SOURCES` in your `.env`:

| Source | What it reads | Use when |
|--------|---------------|----------|
| `repos` *(default)* | `./repos/*/` (immediate children) | You're happy with a flat folder |
| `external` | The file at `$REPO_EXTERNAL_FILE` (no default — must be set) | You want repos to live anywhere on disk, listed in an index file you point at |

`REPO_EXTERNAL_FILE` has no default — you set it to wherever your index lives (your tool's output, a hand-curated file under your home dir, etc.). The index file accepts either format per line:

```
# Bare absolute paths (treated as a `repo`):
/home/stevenp/projects/cloudbeds/mfd
~/projects/cloudbeds/microfrontends/mfd-common

# Typed rows (TAB-separated). Type is `repo` or `wt`:
repo	/home/stevenp/projects/cloudbeds/mfd
wt	/home/stevenp/projects/cloudbeds/microfrontends/mfd-common.worktrees/feat-x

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
REPO_EXTERNAL_INCLUDE='/cloudbeds(/|$)'

# Hybrid — defaults clone into ./repos/, custom repos come from index
REPO_SOURCES=repos,external
REPO_EXTERNAL_FILE=~/path/to/your/repo-index.txt
```

Worktrees (`<repo>.worktrees/<branch>` siblings) are imported alongside repos by default; their identifier becomes `<parent>-wt-<branch>` (e.g. `mfd-common-wt-feat-x`) so branch-name collisions across repos can't clobber each other. Set `REPO_EXTERNAL_TYPES=repo` to skip them.

### Compatible producers

Any tool that emits one absolute path per line, or `<type><TAB><path>` rows where type is `repo` or `wt`, can feed this source. One example: the [`goto-repo`](https://github.com/) shell helper (used via `g()`) writes `~/.cache/goto-repo/repos.tsv` in this exact format, so:

```env
REPO_SOURCES=external
REPO_EXTERNAL_FILE=~/.cache/goto-repo/repos.tsv
REPO_EXTERNAL_INCLUDE='/cloudbeds(/|$)'
```

works directly — no conversion or symlink needed.

When discovered repos live outside `./repos/`, setup also writes their absolute paths into `.claude/settings.local.json` under `permissions.additionalDirectories` so Claude Code's permission system grants reads/writes to them.

## Multi-Repo Git Utility

Operates across all your selected repos:

```bash
./cb status          # Git status across all selected repos
./cb branches        # Current branch in each repo
./cb changes         # Compact view — which repos have uncommitted changes
./cb diff [repo]     # Diff for one repo or all dirty repos
./cb pull            # Pull latest in all repos (ff-only)
./cb checkout <br>   # Checkout a branch in all repos that have it
./cb log [repo]      # Recent commits
./cb pr [repo]       # Your open PRs (requires gh CLI)
```

## Graft Code Graph

`./cb graft` builds and queries a code graph in graft's workspace mode, rooted at `repos/`: each
selected repo gets its own child graph and its own scope, `<name>/` (not `repos/<name>/`). Prefer
the `graft_*` MCP tools day to day — the CLI below is the fallback and the way to force a rebuild.
Always go through `./cb graft`; a bare `graft`/`npx graft` invocation is blocked by a guardrail,
because unguarded discovery would index every clone under `repos/`, not just your selection:

```bash
./cb graft build     # Rebuild the index for the current selection (also runs after ./cb setup)
./cb graft status    # Check whether the index matches the current selection
./cb graft dirs      # Print the computed --only-dir list per repo
./cb graft nodes     # Regenerate the cross-repo xrepo-*.md nodes alone
./cb graft check     # Pass-through to `graft check`
./cb graft ask "..." --in <name>/   # Any other graft CLI args, run through the workspace env
```

Each child graph lands in `graft/children/<name>/` — never inside the repo itself — via a
`patch-package` patch (`patches/@nanonets+graft+<version>.patch`, applied by `postinstall`) that
redirects graft's context directory through a `GRAFT_CONTEXT_MAP` env var `./cb graft` sets for
every invocation. This keeps `repos/` fully ignored by git and every child repo's working tree
untouched. If a graft upgrade breaks the patch, re-apply the `contextDirFor` edit described in
`docs/investigations/graft-workspace-integration-plan-2026-09-10.md` (Phase 3, decision 14) and
run `npx patch-package @nanonets/graft` to regenerate it.

The build also generates `graft/children/<name>/xrepo-*.md` nodes describing federation
providers, `@cloudbeds/*` packages, and the repo roster, so `graft ask`/`grep` can answer
cross-repo questions graft's own resolver can't (bare specifiers like federation aliases get no
edges) — scope with `--in <name>/` to reliably surface them. See CLAUDE.md's "Graft in this
workspace" section for the query recipes.

**Upkeep is automatic and self-healing.** A SessionStart hook and `./cb checkout`/`pull`/
`ticket`/`worktree` trigger a detached background rebuild when the selection drifts, the index is
missing, or a federation config/`package.json` changed since the last bridge-node run. Progress
logs to `graft/children/_workspace/.cache/aiw-build.log`. Set `GRAFT_SKIP_BUILD=1` to suppress
these background builds (useful in CI or a constrained shell); `./cb graft build`/`nodes` still
work in the foreground.

## Claude Code Skills

| Skill | Purpose |
|-------|---------|
| `/commit` | Stage and commit with auto-generated message |
| `/create-pr` | Create a PR with auto-generated description |
| `/repo-expert-<name>` | Repo-specific expertise (generated per your selection) |
| `/write-standup-info` | Generate daily standup from recent commits and PRs |
| `/claude-expertise` | Claude Code configuration and usage reference |

## Available Repositories

The Cloudbeds ecosystem includes 50+ repositories. Here are the most commonly selected:

| Category | Repos |
|----------|-------|
| **Backend** | `mfd` (PHP monolith, CodeIgniter/Symfony, Kafka) |
| **Shared Frontend** | `mfd-common`, `mfd-common-libs`, `mfd-common-externals`, `mfd-common-permissions`, `mfd-translations` |
| **Shell & Orchestration** | `mfd-root`, `mfd-remotes`, `mfd-docker-frontend` |
| **Micro-frontends** | `mfd-core`, `mfd-folio`, `mfd-heads-and-beds`, `mfd-payments`, `mfd-modules` |
| **UI Library** | `mfd-nextgen-components` (`@cloudbeds/ui-library`) |
| **Payments** | `payment-sdk-workspaces` |
| **Booking** | `bookingengine-front`, `gx-whistle-guest` |
| **Infrastructure** | `myfrontdesk-docker-local`, `webpack-module-federation-types-plugin` |

You don't need all of these. Select only what you work with — the setup script handles the rest.

## Common Development Commands

**Frontend** (all `mfd-*` repos):

| Command | Purpose |
|---------|---------|
| `npm start` | Dev server (Rspack) |
| `npm run lint:fix` | Auto-fix lint issues |
| `npm run lint:ts` | TypeScript type check |
| `npm test` | Jest (Vitest for mfd-nextgen-components) |
| `npm run download-types` | Refresh federated type definitions |

**Backend** (`repos/mfd/`):

| Command | Purpose |
|---------|---------|
| `bin/mfd start` / `stop` | Start/stop Docker containers |
| `bin/mfd test path/to/Test.php` | PHPUnit tests |
| `bin/mfd phpcs` / `phpstan` | Code style and static analysis |
| `bin/mfd logs` | View container logs |

## Documentation

- **[CLAUDE.md](./CLAUDE.md)** — Full architecture, Module Federation, coding standards, cross-cutting concerns
- **`.claude/repo-details.md`** — Generated per-repo reference for your selected repos
- **`docs/investigations/`** — Research documents and architectural decisions
- **Individual repo CLAUDE.md files** — Detailed repo-specific guidance (in `repos/<name>/CLAUDE.md`)

## Troubleshooting

- **Type errors after branch switch** — `npm run download-types` in the affected project
- **Module Federation mismatches** — Ensure remotes are running, then `npm run download-types`
- **Container startup failures** — Bundlers fetch types before remotes are ready; restart once all services are up
- **Wrong repos or stale context** — Re-run `./cb setup`
- **`graft: index built for a different repo selection`** — Your `selected-repos.txt` changed since the last build. A background rebuild starts automatically; check progress with `tail graft/children/_workspace/.cache/aiw-build.log`
- **A graft background build is running** — Check `graft/children/_workspace/.cache/aiw-build.log` for progress; it releases its lock (`graft/children/_workspace/.cache/aiw-build.lock`) when done
- **Force a graft rebuild** — `./cb graft build` (foreground) or `./cb graft build --background`
- **`Blocked by guardrail: run graft through ./cb graft <args>`** — You ran `graft`/`npx graft` directly. Use `./cb graft <args>` instead — it sets `GRAFT_CONTEXT_MAP` so child graphs never land inside `repos/`
- **After `npm i @nanonets/graft@<newer>` the graft patch stops applying** — Re-apply the `contextDirFor` edit from `docs/investigations/graft-workspace-integration-plan-2026-09-10.md` (Phase 3, decision 14) to `node_modules/@nanonets/graft/dist/context/node-file.js`, then run `npx patch-package @nanonets/graft` to regenerate `patches/@nanonets+graft+<version>.patch`
