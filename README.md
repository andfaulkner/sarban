# Cloudbeds Development Workspace

A meta-repository that provides a shared development environment for the Cloudbeds ecosystem. It doesn't contain application code directly — instead, it manages a dynamic set of child repositories and provides tooling, documentation, and AI-assisted workflows on top of them.

Note: work in progress.

## How It Works

The core of this repo is the **setup script**. You clone whichever Cloudbeds repositories you need into `repos/`, then run the setup script. It detects what you've pulled, cross-references with the Cloudbeds GitHub org, lets you choose which repos you actively work with, and generates all the configuration, Claude Code context, and skills for your specific selection.

Different developers work on different parts of the ecosystem. A frontend developer might clone 5 `mfd-*` repos. A payments developer might clone `payment-sdk-workspaces` and `mfd-folio`. The setup script adapts to whatever you have — there is no fixed set of repos. It also adapts to whatever combination you're currently working with - e.g. if you switch from payments to booking work, just change your selection and regenerate.

## Quick Start

**Prerequisites:** Docker, Node.js v18+, npm configured for `@cloudbeds` scoped packages, `gh` CLI

```bash
git clone git@github.com:cloudbeds/cb-project-folder-ai.git cloudbeds
cd cloudbeds

# Clone the repos you work with into repos/
cd repos
git clone git@github.com:cloudbeds/mfd.git
git clone git@github.com:cloudbeds/mfd-common.git
# ... whatever repos you need
cd ..

# Run setup — detects your repos, lets you select, generates everything
.claude/setup-local-context.sh

# Set up MCP server configuration
.claude/setup-mcp-config.sh

# Fill in your environment config
cp .env.example .env   # then edit with your name, email, GitHub username
```

Re-run `setup-local-context.sh` any time you clone new repos, want to change your selection, or need to regenerate context.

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

  docs/                  Documentation, investigations, reference materials
  scratch/               Developer workspace for experiments (direct use)
  tmp/                   Programmatic temp files (automated use)

  .claude/               Claude Code configuration and tooling
    setup-local-context.sh   THE setup script — configures everything
    setup-mcp-config.sh      MCP server configuration
    statusline.sh            Terminal status display
    cb-git                   Multi-repo git utility
    selected-repos.txt       Generated: your current repo selection
    local-repos.md           Generated: repo availability summary
    repo-details.md          Generated: per-repo architecture reference
    skills/                  Claude Code skills (generated repo-experts + shared)
```

**Key distinction:** `repos/`, `scratch/`, `tmp/`, `.env`, `.mcp.json` are all gitignored and developer-specific. Everything in `docs/`, `.claude/`, and the root config files is committed and shared.

## What the Setup Script Does

`setup-local-context.sh` is the single entry point for configuring your workspace. It:

1. **Scans `repos/`** for whatever git repositories you've cloned there
2. **Cross-references with GitHub** to identify which are Cloudbeds org repos
3. **Presents an interactive selection** — choose which of your cloned repos you actively work with
4. **Generates `.claude/selected-repos.txt`** — your active repo list
5. **Generates `.claude/local-repos.md`** — summary of what's available
6. **Generates `.claude/repo-details.md`** — architecture, commands, and conventions for each selected repo (pulled from their CLAUDE.md, package.json, README, and a quick scan of the codebase)
7. **Generates `/repo-expert-<name>` skills** — one Claude Code skill per selected repo, so you can invoke `/repo-expert-mfd-common` for repo-specific expertise

Everything downstream (cb-git, skills, repo-details) reads from `selected-repos.txt`. Change your selection, re-run setup, and the entire workspace adapts.

## Multi-Repo Git Utility

Operates across all your selected repos:

```bash
.claude/cb-git status          # Git status across all selected repos
.claude/cb-git branches        # Current branch in each repo
.claude/cb-git changes         # Compact view — which repos have uncommitted changes
.claude/cb-git diff [repo]     # Diff for one repo or all dirty repos
.claude/cb-git pull            # Pull latest in all repos (ff-only)
.claude/cb-git checkout <br>   # Checkout a branch in all repos that have it
.claude/cb-git log [repo]      # Recent commits
.claude/cb-git pr [repo]       # Your open PRs (requires gh CLI)
```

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
- **Wrong repos or stale context** — Re-run `.claude/setup-local-context.sh`
