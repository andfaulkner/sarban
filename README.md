# Cloudbeds Development Workspace

A meta-repository that orchestrates the Cloudbeds MyFrontDesk (MFD) ecosystem: a **PHP backend monolith** and a **React micro-frontend architecture** composed via Webpack Module Federation.

## Directory Layout

```
cloudbeds/
  CLAUDE.md            AI assistant instructions (detailed architecture docs)
  README.md            This file
  .env.example         Environment variable template
  .mcp.json.example    MCP server config template

  repos/               All child git repositories (27 repos, gitignored)
  docs/                Documentation, investigations, reference materials
  scratch/             Developer workspace for experiments
  tmp/                 Programmatic temp files

  .claude/             Claude Code configuration, setup scripts, skills
    cb-git             Multi-repo git utility
    setup-local-context.sh
    setup-mcp-config.sh
    statusline.sh
    skills/            Claude Code skills (repo-experts, commit, create-pr, etc.)
    selected-repos.txt Generated list of repos you work with
```

## Quick Start

**Prerequisites:** Docker, Node.js v18+, npm configured for `@cloudbeds` scoped packages, `gh` CLI

```bash
git clone git@github.com:cloudbeds/cb-project-folder-ai.git cloudbeds
cd cloudbeds

# Select which repos to work with and generate Claude Code context
.claude/setup-local-context.sh

# Set up MCP server configuration
.claude/setup-mcp-config.sh

# Copy and fill in your environment config
cp .env.example .env
```

**Start developing:**
```bash
cd repos/mfd && bin/mfd start                    # Backend
cd repos/mfd-docker-frontend && ./start.sh        # Frontend (interactive)
```

## Repositories (under `repos/`)

| Category | Repos |
|----------|-------|
| **Backend** | `mfd` (PHP monolith, CodeIgniter/Symfony, Kafka) |
| **Shared** | `mfd-common`, `mfd-common-libs`, `mfd-common-externals`, `mfd-common-permissions`, `mfd-translations` |
| **Shell** | `mfd-root` (Webpack host), `mfd-remotes` (manifest server), `mfd-docker-frontend` (orchestration) |
| **Micro-frontends** | `mfd-core` (Vue+React hybrid), `mfd-folio`, `mfd-heads-and-beds`, `mfd-payments`, `mfd-modules` |
| **UI Library** | `mfd-nextgen-components` (`@cloudbeds/ui-library`, Chakra + Nebula) |
| **Other** | `bookingengine-front`, `gx-whistle-guest`, `payment-sdk-workspaces`, `myfrontdesk-docker-local`, `webpack-module-federation-types-plugin` |

Each repo has its own CLAUDE.md with detailed guidance. See `.claude/repo-details.md` for a summary of all repos.

## Multi-Repo Git Utility

```bash
.claude/cb-git status          # Git status across all selected repos
.claude/cb-git branches        # Current branch in each repo
.claude/cb-git changes         # Compact view of repos with uncommitted changes
.claude/cb-git diff [repo]     # Diff for one repo or all dirty repos
.claude/cb-git pull            # Pull latest in all repos
.claude/cb-git checkout <br>   # Checkout branch in repos that have it
.claude/cb-git log [repo]      # Recent commits
.claude/cb-git pr [repo]       # Your open PRs (requires gh CLI)
```

## Common Commands

**Frontend** (all `mfd-*` repos):

| Command | Purpose |
|---------|---------|
| `npm start` | Dev server (Rspack) |
| `npm run build` | Production build |
| `npm run lint:fix` | Auto-fix lint issues |
| `npm run lint:ts` | TypeScript type check (`tsc --noEmit`) |
| `npm test` | Jest (or Vitest for mfd-nextgen-components) |
| `npm run download-types` | Refresh federated type definitions |

**Backend** (`repos/mfd/`):

| Command | Purpose |
|---------|---------|
| `bin/mfd start` / `stop` | Start/stop Docker containers |
| `bin/mfd test path/to/Test.php` | PHPUnit tests |
| `bin/mfd phpcs path/to/file.php` | Code style check |
| `bin/mfd phpstan path/to/file.php` | Static analysis |
| `bin/mfd logs` | View container logs |

All three quality checks (phpcs, phpstan, tests) must pass before committing PHP code.

## Claude Code Skills

| Skill | Purpose |
|-------|---------|
| `/commit` | Stage and commit with auto-generated message |
| `/create-pr` | Create a PR with auto-generated description |
| `/repo-expert-<name>` | Repo-specific expertise (e.g., `/repo-expert-mfd-common`) |
| `/write-standup-info` | Generate daily standup summary from recent commits/PRs |
| `/claude-expertise` | Claude Code configuration and usage reference |

## Git Workflow

- **`dev`** — development (deploys to dev)
- **`main`** — release (deploys to stage/prod)
- Feature branches: `feature/JIRA-123-description` or `feat/JIRA-123-description`
- Defect branches: `defect/JIRA-456-description` or `fix/JIRA-456-description`
- Commit format: `type(scope): JIRA-ID description`

## Documentation

- **[CLAUDE.md](./CLAUDE.md)** — Full architecture, Module Federation structure, coding standards, and cross-cutting concerns
- **`docs/investigations/`** — Research documents and architectural decisions
- **`docs/todos/`** — Shared task tracking
- **`.claude/repo-details.md`** — Generated per-repo reference (architecture, commands, conventions)
- **Individual repo CLAUDE.md files** — Detailed repo-specific guidance

## Troubleshooting

- **Type errors after branch switch** — Run `npm run download-types` in the affected project
- **Module Federation type mismatches** — Ensure remotes are running, then `npm run download-types`
- **Container startup failures** — Bundlers try to fetch types before remotes are ready; restart once all services are up
