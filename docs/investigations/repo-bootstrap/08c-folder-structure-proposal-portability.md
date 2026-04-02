# Folder Structure Proposal: Portability and Reusability

**Architect 3 — Focus: Portability, Reusability, and Developer Onboarding**

---

## Executive Summary

This proposal optimizes for one goal above all others: **any Cloudbeds developer should be able to clone this repo anywhere on their machine and have a working environment within minutes, with zero manual path editing or machine-specific adjustments.**

The current structure already does many things well — scripts use `$(dirname "$0")` for path resolution, `.env.example` templates exist, and generated files are gitignored. But several structural choices make portability harder than it needs to be: child repos live at the same level as meta-repo tooling, dot-prefixed directories hide important infrastructure, and the setup flow has implicit ordering dependencies.

This proposal addresses each of these with concrete, incremental changes.

---

## Current State Analysis

### What works well for portability today

- `setup-local-context.sh` and `setup-mcp-config.sh` both resolve paths via `SCRIPT_DIR` and `WORKSPACE` — no hardcoded absolute paths
- `.env.example` and `.mcp.json.example` template pattern is solid
- `.gitignore` uses deny-all-then-allowlist, keeping committed surface small
- Generated files (`.claude/local-repos.md`, `.claude/selected-repos.txt`, `.claude/repo-details.md`, repo-expert skills) are gitignored

### What hurts portability

1. **Child repos mixed with meta-repo files at the top level.** A developer listing the directory sees 30+ items and cannot tell which are "part of the meta-repo" versus "cloned child repos." This forces every script, every `.gitignore` rule, and every new feature to carefully navigate around an unpredictable set of child directories.

2. **No single entry-point setup script.** The README says "run `setup-local-context.sh`" then "run `setup-mcp-config.sh`" — but a portable repo needs a single `setup` command that handles everything, detects missing prerequisites, and is idempotent.

3. **`.context-files/` contains machine-specific PDFs** that are neither gitignored nor portable.

4. **`scratch/` and `claude-generated-research/`** are developer-specific working directories sitting at the top level alongside committed content.

5. **`shared-tools/` is a separate git repo** cloned at the top level — it looks like part of the meta-repo but is actually an independent dependency.

6. **`fix-login.sh` and `rg` symlink** are ad-hoc top-level items with no clear home.

---

## Proposed Structure

```
cloudbeds/                              # The meta-repo root (cloneable anywhere)
|
|-- README.md                           # Committed. Onboarding guide.
|-- CLAUDE.md                           # Committed. AI assistant instructions.
|-- setup                               # Committed. Single entry-point bootstrap script (executable).
|-- .gitignore                          # Committed. Deny-all with explicit allowlist.
|-- .env.example                        # Committed. Template for developer-specific env vars.
|-- .mcp.json.example                   # Committed. Template for MCP server config.
|
|-- .claude/                            # Committed (partially). Claude Code configuration.
|   |-- settings.json                   # Committed. Shared Claude settings.
|   |-- settings.local.json             # Gitignored. Developer-specific overrides.
|   |-- commands/                       # Committed. Custom slash commands.
|   |-- skills/                         # Committed (templates) + Gitignored (generated repo-experts).
|   |   |-- claude-expertise/           # Committed.
|   |   |-- commit/                     # Committed.
|   |   |-- create-pr/                  # Committed.
|   |   |-- write-standup-info/         # Committed.
|   |   |-- write-standup-info-async/   # Committed.
|   |   |-- repo-expert-*/              # Gitignored. Generated per-developer by setup.
|   |-- setup/                          # Committed. All setup scripts live here.
|   |   |-- bootstrap.sh                # The main orchestrator (called by top-level `setup`).
|   |   |-- configure-repos.sh          # Interactive repo selection (current setup-local-context.sh).
|   |   |-- configure-mcp.sh            # MCP config from template (current setup-mcp-config.sh).
|   |   |-- configure-env.sh            # Populate .env from .env.example (new).
|   |   |-- clone-repos.sh              # Clone selected repos into repos/ (new).
|   |   |-- lib/                        # Shared functions for setup scripts.
|   |       |-- colors.sh               # Terminal color definitions.
|   |       |-- detect.sh               # Repo detection and classification.
|   |-- local-repos.md                  # Gitignored. Generated.
|   |-- selected-repos.txt              # Gitignored. Generated.
|   |-- repo-details.md                 # Gitignored. Generated.
|   |-- auto-memory/                    # Gitignored. Claude session memory.
|   |-- todos/                          # Gitignored. Session-specific task tracking.
|
|-- docs/                               # Committed. All documentation (visible, not hidden).
|   |-- investigations/                 # Investigation documents.
|   |   |-- repo-bootstrap/             # This investigation and related files.
|   |-- skills-to-install/              # Pending skill definitions.
|   |-- todos/                          # Shared todo lists (committed, not session-specific).
|   |-- onboarding.md                   # Step-by-step new developer guide (new).
|   |-- architecture.md                 # System architecture overview (new).
|
|-- repos/                              # Gitignored entirely. All child git repositories.
|   |-- mfd/
|   |-- mfd-common/
|   |-- mfd-core/
|   |-- mfd-docker-frontend/
|   |-- mfd-folio/
|   |-- mfd-heads-and-beds/
|   |-- mfd-modules/
|   |-- mfd-nextgen-components/
|   |-- mfd-payments/
|   |-- mfd-remotes/
|   |-- mfd-root/
|   |-- mfd-translations/
|   |-- mfd-common-externals/
|   |-- mfd-common-libs/
|   |-- mfd-common-permissions/
|   |-- myfrontdesk-docker-local/
|   |-- bookingengine-front/
|   |-- gx-whistle-guest/
|   |-- payment-sdk-workspaces/
|   |-- webpack-module-federation-types-plugin/
|   |-- shared-tools/                   # Also a cloned repo, lives with its peers.
|   |-- (any other repos the developer clones)
|
|-- local/                              # Gitignored entirely. Developer-specific workspace.
|   |-- scratch/                        # Replaces top-level scratch/.
|   |-- tmp/                            # Replaces top-level tmp/.
|   |-- context-files/                  # Replaces .context-files/ — PDFs, references, etc.
|   |-- scripts/                        # Developer-specific utility scripts (e.g., fix-login.sh).
|   |-- bin/                            # Developer-specific binaries/symlinks (e.g., rg symlink).
|
|-- .env                                # Gitignored. Developer-specific environment variables.
|-- .mcp.json                           # Gitignored. Developer-specific MCP config.
```

---

## Detailed Reasoning

### 1. Child repos go in `repos/` subdirectory

**Decision: Yes, move all child repos into `repos/`.**

This is the single most impactful change for portability and clarity.

**Why it matters for portability:**

- The `.gitignore` becomes trivially simple: `repos/` is one line. Today, every new repo cloned at the top level must either be manually added to `.gitignore` or rely on the deny-all pattern — which then requires careful allowlisting of every committed file.
- Scripts that need to iterate over child repos can simply scan `repos/*/` instead of scanning the top level and filtering out meta-repo directories by name.
- A new developer cloning the repo sees a clean top level with 5-6 entries, not 30+. They immediately understand the structure.
- There is zero risk of name collisions between a future child repo and a meta-repo directory (e.g., if Cloudbeds ever creates a repo named `docs` or `tools`).

**Why it matters for reusability:**

- The `repos/` convention is a well-understood pattern (used by meta/monorepo tools like `repo`, `mr`, `gita`, and Android's repo tool).
- Any developer tooling built for this structure (scripts, Claude skills, CI) can assume `repos/<name>` without special-casing.

**Addressing the concern about relative path breakage:**

The child repos themselves do not reference each other by relative path at the filesystem level. They connect through:
- Docker networks (hostnames, not paths)
- Module Federation (URLs, not paths)
- `mfd-docker-frontend/docker-compose.yml` (which is auto-generated and uses Docker volumes)

The one place where paths matter is `mfd-docker-frontend/start.sh`, which mounts sibling directories as Docker volumes. This script already resolves paths dynamically — it would need a one-line change to look in `../` instead of `./` (or, better, accept a configurable `REPOS_DIR`).

**Migration approach:** Move repos one at a time. Update `setup-local-context.sh` to scan `repos/` instead of the workspace root. Update `mfd-docker-frontend` volume mounts. This can be done incrementally.

### 2. Meta-directories should be visible (not dot-prefixed)

**Decision: Use `docs/` instead of `.cb-docs/`. Keep `.claude/` as-is (required by Claude Code).**

**Reasoning:**

- `.cb-docs/` is hidden by default in file explorers and `ls` output. Documentation should be discoverable, not hidden.
- The dot-prefix convention exists for tool configuration (`.git/`, `.claude/`, `.vscode/`). Documentation is not configuration — it is a primary artifact of the meta-repo.
- When a new developer clones the repo, `docs/` is immediately visible and inviting. `.cb-docs/` requires knowing it exists.
- `.claude/` must remain dot-prefixed because Claude Code expects it at that path.

**Exception — `local/` instead of `.local/`:** The developer-specific workspace directory is also visible. While it could be hidden, making it visible reminds developers that it exists and is the right place for their scratch work. It is fully gitignored, so it does not clutter the repo.

### 3. Top-level structure (every item)

| Item | Committed? | Purpose |
|------|-----------|---------|
| `README.md` | Yes | Onboarding entry point |
| `CLAUDE.md` | Yes | AI assistant configuration |
| `setup` | Yes | Single executable bootstrap script |
| `.gitignore` | Yes | Deny-all with allowlist |
| `.env.example` | Yes | Environment variable template |
| `.mcp.json.example` | Yes | MCP server config template |
| `.claude/` | Partially | Claude Code settings, skills, setup scripts |
| `docs/` | Yes | Documentation, investigations, todos |
| `repos/` | No (gitignored) | All child git repositories |
| `local/` | No (gitignored) | Developer-specific workspace |
| `.env` | No (gitignored) | Developer environment variables |
| `.mcp.json` | No (gitignored) | Developer MCP config |

**That is 8 visible items at the top level** (down from 40+ today). A developer can understand the entire structure at a glance.

### 4. Gitignore strategy

The current deny-all-then-allowlist approach is correct for a meta-repo. The proposed structure simplifies it significantly:

```gitignore
# Deny everything by default
*

# ─── Committed files ─────────────────────────────
!README.md
!CLAUDE.md
!setup
!.gitignore
!.env.example
!.mcp.json.example

# ─── Committed directories ───────────────────────
!docs/
!docs/**

!.claude/
!.claude/**

# ─── Gitignored within .claude/ ──────────────────
.claude/settings.local.json
.claude/local-repos.md
.claude/selected-repos.txt
.claude/repo-details.md
.claude/skills/repo-expert-*/
.claude/auto-memory/
.claude/todos/

# ─── Fully gitignored (no allowlist needed) ──────
# repos/    — matched by top-level * deny
# local/    — matched by top-level * deny
# .env      — matched by top-level * deny
# .mcp.json — matched by top-level * deny
```

This is cleaner than the current `.gitignore` because `repos/` and `local/` do not need explicit rules — the deny-all catches them. Only committed paths need allowlisting.

### 5. Portability analysis

**Absolute paths:** Zero. Every script resolves its location via `$(dirname "${BASH_SOURCE[0]}")` or equivalent. The proposed structure preserves this pattern.

**Machine-specific config:**

| Item | How it is handled |
|------|-------------------|
| Developer name/email | `.env` (from `.env.example` template, populated by setup wizard) |
| MCP servers | `.mcp.json` (from `.mcp.json.example`, populated by setup) |
| Which repos to work with | `.claude/selected-repos.txt` (generated by setup) |
| Claude local settings | `.claude/settings.local.json` (developer-specific overrides) |
| Scratch work | `local/scratch/` (gitignored, never shared) |

**OS compatibility:** The setup scripts use bash and standard Unix tools (`git`, `jq`, `sed`). These work on macOS and Linux. Windows developers would use WSL, which is the standard Cloudbeds expectation.

**Clone location independence:** Nothing in the committed codebase assumes the repo lives at any particular path. The `setup` script, all `.claude/setup/` scripts, CLAUDE.md, and README.md use only relative references. A developer can clone to `~/projects/cloudbeds`, `~/work/cb`, `/opt/cloudbeds`, or anywhere else.

**GitHub Package Registry:** The `.env.example` file should document that `@cloudbeds` scoped npm packages require a GitHub Personal Access Token configured in the developer's global `~/.npmrc`. This is an external dependency, not something the meta-repo controls, but the setup wizard should check for it and warn if missing.

### 6. Setup script bootstrap flow

The top-level `setup` script is the single entry point:

```bash
#!/usr/bin/env bash
# Thin wrapper that delegates to the real bootstrap script.
# This exists so developers can run ./setup from the repo root.
exec "$(dirname "$0")/.claude/setup/bootstrap.sh" "$@"
```

The bootstrap script (`bootstrap.sh`) runs these steps in order:

```
1. Check prerequisites
   - git installed?
   - gh CLI installed and authenticated?
   - Node.js v18+?
   - npm configured for @cloudbeds scoped packages?
   - jq installed? (used by statusline.sh and other tools)
   => Warn on missing items, fail on hard requirements (git)

2. Configure environment (.env)
   - If .env does not exist, run configure-env.sh
   - Interactive wizard: full name, email, GitHub username, Slack webhook
   - Populates .env from .env.example template
   - Idempotent: skips if .env already exists (with --force to re-run)

3. Configure MCP servers (.mcp.json)
   - If .mcp.json does not exist, copy from .mcp.json.example
   - Prompt to overwrite if it exists
   - Idempotent

4. Select and clone repositories
   - Run configure-repos.sh (interactive repo selection)
   - For each selected repo not already present in repos/:
     Run clone-repos.sh to clone it from GitHub
   - Detect repos already in repos/ that are not selected (warn, do not delete)
   - Idempotent: only clones missing repos

5. Generate Claude context
   - Generate .claude/local-repos.md
   - Generate .claude/selected-repos.txt
   - Generate .claude/repo-details.md
   - Generate .claude/skills/repo-expert-*/ for each selected repo
   - Idempotent: regenerates on each run

6. Create local/ directory structure
   - mkdir -p local/{scratch,tmp,context-files,scripts,bin}
   - Idempotent

7. Print summary
   - List what was configured
   - List which repos were cloned
   - Print "Ready to develop" with next-step instructions
```

**Key portability features of the setup flow:**

- Every path is resolved relative to the script's own location
- The script detects and reports missing prerequisites rather than failing silently
- The script is idempotent — running it again updates without destroying
- The `--defaults` flag enables non-interactive mode for CI or scripted environments
- The clone step means a developer does not need to manually clone 20 repos

### 7. Committed vs. gitignored vs. generated

| Category | Items | Lifecycle |
|----------|-------|-----------|
| **Committed (shared across all developers)** | `README.md`, `CLAUDE.md`, `setup`, `.env.example`, `.mcp.json.example`, `.gitignore`, `docs/**`, `.claude/settings.json`, `.claude/commands/**`, `.claude/skills/{claude-expertise,commit,create-pr,write-standup-info,write-standup-info-async}/**`, `.claude/setup/**`, `.claude/statusline.sh` | Edited by hand, reviewed in PRs |
| **Gitignored (developer-specific, never shared)** | `.env`, `.mcp.json`, `.claude/settings.local.json`, `repos/**`, `local/**` | Created manually or by setup, persists across sessions |
| **Generated (created by setup, gitignored)** | `.claude/local-repos.md`, `.claude/selected-repos.txt`, `.claude/repo-details.md`, `.claude/skills/repo-expert-*/**` | Recreated by running `./setup`, disposable |

---

## Migration Path

Moving from the current structure to the proposed one can be done incrementally:

### Phase 1: Create `repos/` and `local/` (low risk)
1. Create `repos/` directory
2. Move all child git repos into `repos/`
3. Update `setup-local-context.sh` to scan `repos/` instead of workspace root
4. Move `scratch/`, `tmp/`, `.context-files/` into `local/`
5. Move `fix-login.sh` into `local/scripts/`
6. Remove `rg` symlink (developers should use their own PATH)
7. Update `.gitignore`

### Phase 2: Rename `.cb-docs/` to `docs/` (low risk)
1. `git mv .cb-docs docs`
2. Update any references in CLAUDE.md and README.md

### Phase 3: Restructure setup scripts (medium risk)
1. Create `.claude/setup/` directory
2. Move and refactor setup scripts
3. Create top-level `setup` entry point
4. Add `configure-env.sh` wizard
5. Add `clone-repos.sh` for automated cloning
6. Test the full bootstrap flow on a fresh clone

### Phase 4: Update CLAUDE.md and README.md (low risk)
1. Update all path references
2. Update the "Quick Start" section
3. Update the "Repository Structure" section

---

## Benefits

1. **Clone-and-go onboarding.** One command (`./setup`) handles everything. No tribal knowledge required.
2. **Zero absolute paths.** The entire repo is location-independent.
3. **Clean mental model.** 8 top-level items instead of 40+. Committed vs. local is obvious from the structure.
4. **Simpler `.gitignore`.** The deny-all pattern works naturally when child repos are in `repos/`.
5. **Safe for multiple developers.** Nothing in the committed codebase is developer-specific. Two developers can have completely different repo selections, MCP configs, and scratch work without conflicts.
6. **Automated repo cloning.** New developers do not need to manually clone 20 repositories.
7. **Discoverable documentation.** `docs/` is visible and obvious. No need to know about hidden directories.

## Potential Drawbacks and Mitigations

### Drawback: `repos/` adds one level of nesting

**Concern:** Developers currently `cd mfd-common` from the workspace root. With `repos/`, it becomes `cd repos/mfd-common`.

**Mitigation:** 
- The setup script can optionally add shell aliases (e.g., `alias cdmfd='cd $CLOUDBEDS_ROOT/repos/mfd'`) to the developer's shell config.
- Tab completion handles the extra level trivially.
- The clarity gain far outweighs 6 extra characters of typing.
- IDE project roots would point directly into `repos/<name>`, so most work happens inside the child repo anyway.

### Drawback: `mfd-docker-frontend` volume mounts may need updating

**Concern:** Docker Compose files that mount sibling repos as volumes may reference `../mfd-common` etc.

**Mitigation:**
- `mfd-docker-frontend` already auto-generates its `docker-compose.yml` via `start.sh`.
- The generation logic needs to be updated to resolve paths from the `repos/` parent.
- This is a one-time change in `start.sh` / `setup.sh` within `mfd-docker-frontend`.
- An environment variable `REPOS_DIR` (defaulting to the `repos/` parent) makes this configurable.

### Drawback: Claude Code memory references old paths

**Concern:** Claude's `~/.claude` session history may reference old paths like `~/projects/cloudbeds/mfd-common`.

**Mitigation:**
- This is a one-time cost. New sessions will use new paths.
- The `auto-memory` feature in `.claude/` already adapts per-session.
- Old memory naturally ages out as new sessions accumulate.

### Drawback: Renaming `.cb-docs/` to `docs/` breaks existing links

**Concern:** Investigation documents may be referenced from other documents or tools.

**Mitigation:**
- `git mv` preserves history.
- A global find-and-replace of `.cb-docs` to `docs` across committed files handles internal references.
- This is a small, one-time effort with clear scope.

### Drawback: Some developers may already have customizations

**Concern:** A developer who has added custom scripts at the top level or symlinked paths will be disrupted.

**Mitigation:**
- `local/` is the designated home for per-developer customizations.
- The migration can be documented with a one-time migration guide.
- The setup script can detect the old structure and offer to migrate automatically.

---

## Summary

The core principles of this proposal are:

1. **Separate concerns by directory.** Committed meta-repo content (`docs/`, `.claude/`) is distinct from cloned child repos (`repos/`) and developer-specific workspace (`local/`).
2. **One command to bootstrap.** `./setup` handles everything from prerequisite checks to repo cloning.
3. **Zero hardcoded paths.** Every script resolves paths relative to itself.
4. **Templates for everything developer-specific.** `.env.example`, `.mcp.json.example`, and the setup wizard ensure no developer needs to create config files from scratch.
5. **Visibility by default.** Documentation and tooling directories are visible, not hidden behind dot-prefixes.

The result is a meta-repo that works identically whether cloned to `~/projects/cloudbeds`, `~/work/cb`, or `/home/dev/cloudbeds` — on any developer's machine, with any subset of the 20+ child repositories.
