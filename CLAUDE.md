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
| `./cb diff [repo]` | Show diff for a repo (or all repos with uncommitted changes) |
| `./cb checkout <branch>` | Checkout a branch in every repo that has it |
| `./cb log [repo] [n]` | Show recent commits per repo (default: 5) |
| `./cb pr [repo]` | Show your open PRs per repo (requires gh CLI) |
| `./cb git <cmd>` | Any multi-repo git subcommand |
| `./cb ticket` | Ticket-aware branch management (create, switch, status, list, archive) |
| `./cb ticket-<sub>` | Direct shortcuts for ticket subcommands (`ticket-create`, `ticket-switch`, `ticket-status`, `ticket-list`, `ticket-archive`) |
| `./cb worktree` | Multi-repo worktree orchestration (create, enter, list, remove) |
| `./cb worktree-<sub>` | Direct shortcuts for worktree subcommands (`worktree-create`, `worktree-enter`, `worktree-list`, `worktree-remove`) |
| `./cb jira-tickets` | Display your assigned Jira tickets sorted by status |
| `./cb github-prs` | List your open GitHub pull requests with links |
| `./cb launch-frontend` | Start the MFE Docker development environment |
| `./cb fix-environment` | Diagnose and fix local dev environment issues |
| `./cb rebuild-frontend` | Rebuild frontend Docker containers |
| `./cb docker-monitor` | Real-time Docker container monitor TUI (stats, logs, actions) |
| `./cb fix-git` | Fix git credential/auth issues |
| `./cb standup` | Generate daily standup from recent work |
| `./cb briefing` | View or generate morning standup briefing (auto-runs at 8:15 AM) |
| `./cb slack-catchup` | Catch up on Slack — missed messages, unanswered threads, promises |
| `./cb post-pr` | Post a PR to Slack with tagged reviewers |
| `./cb chain` | Run a sequence of Claude prompts as chained background agents |
| `./cb chain-pick` | Interactive picker for a chain prompt file (equivalent to `chain --pick`) |
| `./cb agents` | Interactive agent dashboard TUI (Enter/→/click opens the job; ← returns; n=new job, p=pin, click headers to sort) |
| `./cb agents-cli` | Manage background agents (list, tag, archive, restore, prompts, rename, zombies, pins, doctor) |
| `./cb bg` | Launch a categorized background agent (`./cb bg CAT "name" prompt`) |
| `./cb create-pbl` | Create a Pay By Link on staging |
| `./cb create-reservation` | Create a test reservation on staging |
| `./cb open-property` | Open a property dashboard in Chrome |
| `./cb regenerate-context` | Regenerate stale repo-details.md and integration-map/ |
| `./cb regenerate-api-routes` | Regenerate the API route map reference doc |
| `./cb test` | Run workspace tests |
| `./cb help` | Show available commands |

### `./cb setup` — The Setup Script

This is the most important script. It configures the entire workspace. The order of operations:

1. **maybe_migrate_repos** — Offer to migrate repos into `repos/` or symlink to an external folder
2. **setup_env** — Configure `.env` (developer name, email, GitHub username)
3. **check_dependencies** — Verify git, gh CLI availability
4. **install_pinchtab** — Install PinchTab CLI for browser automation
5. **setup_plugins** — Install Claude Code plugins
6. **clone_default_repos** — Clone the default repos if missing (see below)
7. **discover_repos** — Scan `repos/` for all git repositories
8. **verify_github_repos** — Cross-reference against the Cloudbeds GitHub org (cached for 10 min)
9. **detect_backups** — Identify duplicate/backup repo directories
10. **load_previous_selections** — Restore selections from last run
11. **interactive_select** — Let user choose which repos to include
12. **prompt_custom_repos** — Allow adding repos by directory name
13. **clone_additional_repos** — Browse and clone more repos from the org
14. **integrate_cloned_repos** — Add newly cloned repos to selections
15. **setup_git_credentials** — Configure git credential helper for GitHub token caching
16. **generate_missing_claude_md** — Use Claude to generate CLAUDE.md for repos that lack one
17. **generate_context_file** — Write `.claude/local-repos.md`
18. **generate_repo_list** — Write `.claude/selected-repos.txt`
19. **generate_base_branches** — Write `.claude/base-branches.txt` (dev or main per repo)
20. **generate_skills** — Create `/repo-expert-*` skills for each selected repo
21. **generate_repo_details** — Use Claude to write `.claude/repo-details.md`
22. **generate_repo_oneliners** — Use Claude to write `.claude/repo-oneliners.txt`
23. **generate_integration_map** — Use Claude agent to write `.claude/integration-map/`
24. **setup_statusline** — Configure Claude Code status line

The setup script lives at `scripts/setup/setup.sh`.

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
│   └── todos/todo.md           # Repo-level TODO / next-steps list
├── tests/                      # Workspace tests (Vitest)
└── tmp/                        # Temp files (cached repo lists, etc.)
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

### Committing

- Before committing, always unstage sensitive files (e.g., `.secrets`, local env files)
- Expect pre-commit ESLint hooks to run — auto-fix lint errors and re-commit as needed

### Pull Request Creation

**Always use the `/create-pr` skill** when creating or updating pull requests.
The `/create-pr` skill:
- Follows the correct title and body format
- Handles the `gh pr edit` GraphQL bug via REST API
- Uses the correct base branch per repo

### Git Safety

- Never run bulk destructive git commands like `git checkout origin/<branch> -- .` or `git reset --hard` during merge conflict resolution — these silently revert files
- After any conflict resolution commit, run `git status` and `git diff --stat` to confirm files are tracked and committed — do not report success based on the command appearing to succeed
- Verify files are actually committed (not just staged, stashed, or untracked) before reporting them as saved

## Translation Workflow

**CRITICAL: Never manually edit `mfd-translations/lang/*.json` files.** Crowdin syncs overwrite manual changes. Always route new keys through the translation sync workflow via a skill.

### Preferred skill for MFE work: `/cb-mfe:add-mfe-translations`

For any change in an `mfd-*` MFE repo that adds new `lang('...')` keys, **use `/cb-mfe:add-mfe-translations`**. It is strictly better than hand-rolling the `sync-translations.yaml` dispatch because it:

- Auto-discovers new keys from the current branch's git diff (extracts `lang('...')` calls added vs. the base branch)
- Fetches the live `en_US.json` from `cloudbeds/mfd-translations@dev` and **dedupes** discovered keys against it, so you are only prompted for English values for keys that are truly new
- Validates namespace prefixes against the allowlist (`payments`, `reservation`, `common`, etc.)
- Generates a sensible commit message and dispatches the `sync-translations.yaml` workflow on `cloudbeds/mfd-lang` with file-based parameter passing (no shell-injection footguns)
- Accepts three input modes via `$ARGUMENTS`: `git-diff` (default on a feature branch), `file <path>`, or raw JSON

**Do not construct the `english_strings_json` payload by hand for MFE work.** Invoke the skill instead.

### When to trigger `/cb-mfe:add-mfe-translations` automatically

You **MUST** invoke `/cb-mfe:add-mfe-translations` whenever:
1. **You write code in an `mfd-*` MFE repo** that introduces new `lang('...')` calls with keys that don't already exist
2. **A CI translation check fails** on an MFE PR with "missing translation keys" errors
3. **A PR review** on an MFE PR shows translation key errors in the annotations

The older `/update-translations` skill is a thinner wrapper over the same workflow and still exists, but it does not do git-diff discovery, dedup, or namespace validation. Prefer `/cb-mfe:add-mfe-translations` for MFE translation changes.

### How translations work

- `mfd-translations` is the frontend translations repo — its `en_US.json` is managed by **Crowdin**
- The `cloudbeds/mfd-lang` repo has a `sync-translations.yaml` workflow that:
  1. Registers new keys in Crowdin's source file
  2. Uploads English strings to Crowdin via API
  3. Pulls all translations back (all languages)
  4. Commits to `mfd-translations` dev branch
- The Automation Hub UI at `super-adventure-yvko4qq.pages.github.io/#/translations/workflow` provides a visual interface for the same workflow
- After the sync workflow runs, the `on-push-to-dev` workflow in `mfd-translations` builds and uploads to the devbox CDN

### Fallback / raw dispatch reference

Use this only if the skill is unavailable or the user explicitly wants to bypass it — the skill should be the default path.

```bash
# Trigger translation sync (frontend) — raw dispatch, no dedup or validation
gh workflow run sync-translations.yaml \
  --repo cloudbeds/mfd-lang --ref main \
  -f target=frontend \
  -f commit_message="feat(translations): add <description>" \
  -f create_pr=false \
  -f english_strings_json='{"key/name": "English value"}'
```

## Design System and UX

All UI work in MFD **must** follow the **Cloudbeds Nebula design system**. The `cb-design` plugin provides the authoritative token specs and UX skills. When building, reviewing, or modifying any user-facing interface, you **must** invoke the appropriate `cb-design:*` skill:

| Skill | When to use |
|-------|-------------|
| `/cb-design:nebula-design-system` | Building new UI, implementing components, generating prototypes, auditing existing files against Nebula tokens (colors, typography, spacing, border-radius, shadows, capitalization) |
| `/cb-design:ux-audit` | Pre-launch quality sweep across accessibility, performance, theming, responsive design, and AI anti-patterns |
| `/cb-design:ux-accessibility` | Deep WCAG 2.1 AA conformance work — contrast ratios, keyboard nav, screen reader support, ARIA, focus management |
| `/cb-design:ux-clarify` | Improving unclear copy, error messages, labels, CTAs, tooltips |
| `/cb-design:ux-simplify` | Reducing visual noise, decluttering layouts, simplifying information architecture |
| `/cb-design:ux-harden` | Production-hardening against edge cases — text overflow, error states, concurrent operations |
| `/cb-design:ux-onboard` | Onboarding flows, empty states, first-run experiences, feature discovery |

**Mandatory usage:** When writing or modifying React components that render UI, always invoke `/cb-design:nebula-design-system` to validate against Nebula tokens. Do not use hardcoded colors, font sizes, spacing values, or border-radius values — use Nebula tokens. Source of truth for tokens is the `nebula/` folder bundled in the cb-design plugin. Source of truth for component APIs is `@cloudbeds/ui-library` (source repo: `mfd-nextgen-components`, imported as `mfdCommon/ui-library`).

## Documentation Conventions

When asked to create a document about a Jira ticket (or set of tickets), place it in `docs/tickets/` under a subdirectory matching the lowercase Jira project code. Use the following filename format:

```
docs/tickets/[project]/[project]-[ticket-number]-[short-description-in-dash-case].md
```

- **Project code**: lowercase (e.g., `paym`, `folio`, `common`)
- **Ticket number**: numeric only, no prefix repetition
- **Description**: short, dash-case summary of the work

Examples:
- `docs/tickets/paym/paym-15232-add-authorization-drawer-to-new-reservation.md`
- `docs/tickets/folio/folio-8901-fix-payment-method-selector.md`
- `docs/tickets/common/common-4567-migrate-query-cache-to-v2.md`

For documents covering multiple tickets from the same project, use the primary ticket ID or a descriptive name following the same format.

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

## Standup Generation

- When generating standups, scan ALL active work-in-progress (uncommitted changes, recently-touched branches, active PRs) before composing the output
- Filter out trivial/minor items unless explicitly requested
- Prefer concise summaries by default; expand only on request

## Slack Workflows

- When reading a Slack thread, always read it to the very end (including newest replies) before answering — do not stop partway through
- Prefer parallel reads over serial when fetching multiple threads or channels
- When editing Slack canvases or status updates, match the existing formatting conventions exactly (plain ticket links with hyphen separators, no #103 prefixes or em dashes) and preserve the user's deliberate wording/tense

## Slack Communication Reviews

- When asked to review/critique a Slack thread or DM, ask for the direct Slack link rather than searching broadly
- Do not waver or hedge under user pushback if the data supports your assessment; only update the assessment if presented with new evidence
- Cite specific evidence — avoid vague qualitative terms

## Sandbox Environment

- Never run gh CLI, git config writes, or npm install inside the sandbox — these repeatedly fail on the sandbox proxy/deny list; run them outside the sandbox

## Shell Scripts

- Use POSIX-compatible tools by default (no `grep -P` on macOS); prefer `grep -E` or `perl`
- Watch for `set -euo pipefail` interactions with pipes (e.g., `sed`) — test failure paths explicitly
- Always test regex patterns against the actual target file before committing

## Writing Style

- When drafting Slack messages or any content in the user's voice, avoid filler phrases like "circling back", "just following up", or self-deprecating language — match the user's actual concise, direct tone

## Conversation Style

Don't prompt to "get back to work/code" or do so in question form (e.g. "Back to work?"), and don't suggest or imply conversations are off-topic. All conversations in this workspace are work-related, even when they look otherwise:
1. Logistics, communication drafting, management, and administrative tasks are equally valid and often time-sensitive.
2. Conversations that start out looking tangential to Claude, are frequently actually building toward a specific automation task or workspace improvement.
3. Conversations that seem wildly off-topic are generally for testing Claude Code's capabilities in a new task domain using lower-stakes subject matter, then applying what's learned to professional work. This often produces reusable skills and transferable patterns.
