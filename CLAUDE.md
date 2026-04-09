# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Repository Is

This is **cb-ai-workspace** — a meta-repository for the Cloudbeds MyFrontDesk (MFD) ecosystem that solves the problem of using Claude Code with polyrepo setups. It makes Claude aware of the multiple separate codebases that make up MFD and lets it work across them effectively.

The MFD ecosystem is a PHP backend monolith plus a React micro-frontend architecture using Webpack Module Federation. The core repos (always included by default) are: `mfd`, `mfd-common`, `mfd-core`, `mfd-translations`, `mfd-common-permissions`, `mfd-docker-frontend`, `mfd-remotes`, `mfd-modules`, and `mfd-root`. Additional Cloudbeds repos can be added based on what the developer works with.

This repo does NOT contain application code. It wraps a dynamic set of child repositories (cloned into `repos/`) and provides:

- **Dynamic repo selection** — choose which codebases Claude examines, change selections on the fly
- **Integrated cross-repo context** — auto-generated docs on how repos interact, what each does, and their conventions
- **Workspace structure** — a single directory Claude Code can wrap that spans multiple repos
- **Workspace utilities** — multi-repo git operations, setup automation, migration tools
- **Ticket-driven context** — enough baseline information for Claude to determine which repos need changes for any given ticket

## Key Entry Points

### `./cb` — Workspace CLI

The primary entry point. Run without arguments for an interactive menu, or pass a subcommand:

| Command | Description |
|---------|-------------|
| `./cb setup` | Configure workspace — migrate/symlink repos, select repos, generate all context |
| `./cb migrate` | Migrate or symlink repos from another location |
| `./cb list-repos` | List selected repos with descriptions |
| `./cb status` | Git status across all selected repos |
| `./cb branches` | Current branch in each selected repo |
| `./cb changes` | Compact view of repos with uncommitted changes |
| `./cb pull` | Pull latest in all selected repos |
| `./cb git <cmd>` | Any multi-repo git subcommand |
| `./cb test` | Run workspace tests |

### `./cb setup` — The Setup Script

This is the most important script. It configures the entire workspace. The order of operations:

1. **maybe_migrate_repos** — Offer to migrate repos into `repos/` or symlink to an external folder
2. **setup_env** — Configure `.env` (developer name, email, GitHub username)
3. **check_dependencies** — Verify git, gh CLI availability
4. **clone_default_repos** — Clone the default repos if missing (see below)
5. **discover_repos** — Scan `repos/` for all git repositories
6. **verify_github_repos** — Cross-reference against the Cloudbeds GitHub org (cached for 10 min)
7. **detect_backups** — Identify duplicate/backup repo directories
8. **load_previous_selections** — Restore selections from last run
9. **interactive_select** — Let user choose which repos to include
10. **prompt_custom_repos** — Allow adding repos by directory name
11. **clone_additional_repos** — Browse and clone more repos from the org
12. **integrate_cloned_repos** — Add newly cloned repos to selections
13. **generate_missing_claude_md** — Use Claude to generate CLAUDE.md for repos that lack one
14. **generate_context_file** — Write `.claude/local-repos.md`
15. **generate_repo_list** — Write `.claude/selected-repos.txt`
16. **generate_skills** — Create `/repo-expert-*` skills for each selected repo
17. **generate_repo_details** — Use Claude to write `.claude/repo-details.md`
18. **generate_repo_oneliners** — Use Claude to write `.claude/repo-oneliners.txt`
19. **generate_integration_map** — Use Claude agent to write `.claude/integration-map/`
20. **setup_statusline** — Configure Claude Code status line

The setup script lives at `scripts/setup/setup.sh`.

## Dynamic Repository Context

This workspace is dynamic. The repos present vary per developer and per session.

### Default Repos (Always Cloned)

These are cloned automatically if missing during setup:

`mfd`, `mfd-common`, `mfd-core`, `mfd-translations`, `mfd-common-permissions`, `mfd-docker-frontend`, `mfd-remotes`, `mfd-modules`, `mfd-root`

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
| `.claude/integration-map/` | Cross-repo dependency map (NPM, Module Federation, Docker, APIs) |

When you need details about a specific repo's architecture, commands, or conventions, read `.claude/repo-details.md`. For the full picture, read the repo's own `CLAUDE.md` at `repos/<name>/CLAUDE.md`.

### Repository-Specific CLAUDE.md Files

Each sub-repository under `repos/` should have its own CLAUDE.md with repo-specific guidance. When working in a specific repo, read its CLAUDE.md first. If a repo is missing one, the setup script generates a basic version automatically.

Only repos listed in `.claude/selected-repos.txt` are in scope. Ignore everything else in `repos/`.

## Directory Structure

```
cb-ai-workspace/
├── cb                          # Workspace CLI (main entry point)
├── CLAUDE.md                   # This file
├── README.md
├── .env.example                # Template for developer environment
├── .mcp.json.example           # Template for MCP server config
├── repos/                      # Child git repositories (dynamic, per developer)
├── scripts/
│   ├── setup/                  # Setup scripts (setup.sh, setup-clone-repos.sh)
│   ├── migrate-repos.sh        # Repo migration/symlink tool
│   ├── generate-missing-claude-md.sh
│   ├── generate-repo-oneliners.sh
│   ├── generate-integration-map.sh
│   └── cb-git                  # Multi-repo git operations
├── .claude/
│   ├── agents/                 # Claude Code agent definitions
│   ├── skills/                 # Claude Code skills (committed + generated)
│   ├── selected-repos.txt      # Generated: current repo selection
│   ├── repo-details.md         # Generated: per-repo reference
│   ├── repo-oneliners.txt      # Generated: one-line descriptions
│   ├── local-repos.md          # Generated: repo availability context
│   └── integration-map/        # Generated: cross-repo dependency map
├── docs/                       # Project documentation and investigations
├── tests/                      # Workspace tests (Vitest)
└── tmp/                        # Temp files (cached repo lists, etc.)
```

Everything not explicitly allowed in `.gitignore` is ignored (deny-all pattern). The committed scope is: root config files, `scripts/`, `tests/`, `docs/`, `.claude/` (excluding generated files), `cb`.

`repos/`, `tmp/`, `.env`, `.mcp.json`, and scratch files are all local-only.

## Git Workflow (for Child Repos)

- `dev` branch — Development (deploys to dev environment)
- `main` branch — Release (deploys to stage/prod)
- Feature branches: `feature/JIRA-123-description` or `feat/JIRA-123-description`
- Defect branches: `defect/JIRA-456-description` or `fix/JIRA-456-description`

### Commit Messages
```
type(scope): JIRA-ID description

feat(folio): FOLIO-123 add payment method selector
fix(common): COMMON-456 resolve race condition in query cache
```
