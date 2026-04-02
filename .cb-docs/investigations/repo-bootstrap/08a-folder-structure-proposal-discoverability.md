# Proposal 08a: Folder Structure Optimized for Discoverability and Developer Navigation

**Author:** Architect 1 (Discoverability Focus)
**Date:** 2026-04-02

---

## Executive Summary

This proposal optimizes the polyrepo container directory for **a developer who just sat down and needs to find something**. The core principle: the top-level directory listing should be self-documenting. A developer running `ls` should immediately understand what everything is, what they can work in, and where to find help -- without reading any documentation first.

---

## Current State Analysis

### What exists today (top-level `ls`)

The current directory mixes 20+ child repositories with meta-tooling, scratch directories, generated research, context files, config templates, a symlink to `rg`, and a one-off shell script -- all at the same level. Key problems:

1. **Repos drown in noise.** A developer looking for `mfd-folio` has to scan past `claude-generated-research`, `docker-compose-tools`, `fix-login.sh`, `scratch`, `shared-tools`, `test-replays`, `tmp`, and `rg` to find it. The signal-to-noise ratio is poor.

2. **Meta-content is hidden.** Documentation lives in `.cb-docs/`, skills in `.claude/skills/`, setup scripts in `.claude/` -- all dot-prefixed and invisible by default. A new developer won't know these exist unless told.

3. **No category boundaries.** `mfd-docker-frontend` (a repo you clone and work in) sits next to `docker-compose-tools` (a utility). `scratch` (throwaway experiments) sits next to `payment-sdk-workspaces` (active development). There's no visual or structural grouping.

4. **Orphaned artifacts.** `claude-generated-research/` (2 files from July 2025), `test-replays/` (one subdirectory), `.context-files/` (2 PDFs), `fix-login.sh` (a one-off script) -- these are artifacts without a clear home.

---

## Proposed Structure

```
cloudbeds/                              # The polyrepo container (tracked by git)
|
|-- CLAUDE.md                           # AI assistant instructions (required by Claude Code)
|-- README.md                           # Human-readable overview and quick start
|-- .env.example                        # Environment variable template
|-- .env                                # Local env config (gitignored)
|-- .gitignore                          # Deny-all + whitelist strategy
|-- .mcp.json                           # MCP server config (gitignored)
|-- .mcp.json.example                   # MCP template (tracked)
|
|-- repos/                              # ALL child git repositories live here
|   |-- mfd/                            #   PHP backend monolith
|   |-- mfd-common/                     #   Shared modules, utilities, components
|   |-- mfd-common-externals/           #   Shared external libraries
|   |-- mfd-common-libs/                #   Cookie, drawer, monitoring managers
|   |-- mfd-common-permissions/         #   LaunchDarkly feature flags, permissions
|   |-- mfd-core/                       #   Legacy Vue 2.6 + React migration
|   |-- mfd-docker-frontend/            #   Docker orchestration for frontends
|   |-- mfd-folio/                      #   Folio/payment drawers and modals
|   |-- mfd-heads-and-beds/             #   Reservation and guest management
|   |-- mfd-modules/                    #   React modules and modals
|   |-- mfd-nextgen-components/         #   UI library (@cloudbeds/ui-library)
|   |-- mfd-payments/                   #   Payment portal and configuration
|   |-- mfd-remotes/                    #   Express remote entry manifest server
|   |-- mfd-root/                       #   Shell host (Webpack)
|   |-- mfd-translations/               #   i18n strings
|   |-- myfrontdesk-docker-local/       #   Backend Docker orchestration
|   |-- bookingengine-front/            #   Booking engine frontend
|   |-- gx-whistle-guest/               #   Guest experience whistle
|   |-- payment-sdk-workspaces/         #   Payment SDK monorepo
|   |-- payments-configuration-service/ #   Payments config service
|   |-- credit-card-validator/          #   CC validation library
|   |-- booking-engine-dev-tools/       #   BE development tools
|   |-- ens-php-events/                 #   PHP event system
|   |-- webpack-module-federation-types-plugin/  # WMF types plugin
|   |-- shared-tools/                   #   Shared tooling (scripts, AWS, DB, etc.)
|   `-- payment-sdk-workspaces-expand-perms/  # (if still needed)
|
|-- docs/                               # Documentation, research, and reference material
|   |-- investigations/                 #   Deep-dive research documents
|   |   `-- repo-bootstrap/             #     This investigation series
|   |-- reference/                      #   Reference PDFs, API specs, etc.
|   |   |-- AD-Smart-Policy-Authorizations-260326.pdf
|   |   `-- CBAPI-Create-Payment-Authorization-v2.pdf
|   |-- research/                       #   AI-generated research and analysis
|   |   |-- jira-claude-implementation.md
|   |   `-- jira-integration-research.md
|   |-- skills-staging/                 #   Skills being prepared for installation
|   |   |-- enrich-ticket/
|   |   |-- git-worktrees-monorepos/
|   |   `-- git-worktrees-payment-sdk/
|   `-- todos/                          #   Task tracking documents
|       `-- todo-cloudbeds-repo-setup.md
|
|-- scripts/                            # Executable tooling for the container itself
|   |-- setup-local-context.sh          #   Configure which repos you work with
|   |-- setup-mcp-config.sh             #   Set up MCP server configuration
|   |-- statusline.sh                   #   Display context and branch info
|   `-- fix-login.sh                    #   Login fix utility
|
|-- scratch/                            # Temporary experiments and throwaway work
|   |-- 2026-03/                        #   Date-organized scratch files
|   `-- ...
|
|-- .claude/                            # Claude Code configuration (mostly auto-generated)
|   |-- settings.json                   #   Claude Code settings
|   |-- settings.local.json             #   Local overrides (gitignored)
|   |-- commands/                       #   Custom slash commands
|   |-- skills/                         #   Installed skills (repo-experts, etc.)
|   |-- local-repos.md                  #   Generated: which repos are available
|   |-- repo-details.md                 #   Generated: repo architecture details
|   |-- selected-repos.txt              #   Generated: selected repo list
|   |-- auto-memory/                    #   Generated: auto-memory files
|   `-- todos/                          #   Claude Code todo tracking
|
`-- tmp/                                # Transient files (backups, caches, etc.)
    `-- mcp/                            #   MCP server temp files
```

---

## Key Decisions and Reasoning

### 1. Child repos go in a `repos/` subdirectory

**Decision:** Yes, use `repos/`.

**Reasoning:**

The single strongest improvement for discoverability is separating "things I work in" from "things that help me work." Today, a developer sees 35+ items at the top level. With `repos/`, they see roughly 10 items at the top level, each with a clear purpose. When they need a specific repo, they `cd repos/mfd-folio` -- the extra directory level is one keystroke with tab completion and costs almost nothing.

Benefits:
- **Instant comprehension.** `ls` at the top level shows categories, not a wall of repo names.
- **Clean mental model.** "Repos are in `repos/`, everything else is tooling." No ambiguity.
- **Scalable.** Adding 10 more repos doesn't clutter the top level. It stays clean.
- **Tool-friendly.** Scripts that need to iterate over all repos just glob `repos/*/`. No need for a hardcoded exclusion list of non-repo directories.

Costs:
- **One extra directory level.** Mitigated by shell aliases (e.g., `alias cdm='cd ~/projects/cloudbeds/repos/mfd'`) and the fact that tab completion makes `repos/` nearly invisible.
- **Path changes in existing scripts.** Mitigated by a one-time migration; all scripts already use relative or configurable paths.
- **IDE project roots shift.** Most developers open individual repos in their IDE, not the container, so this is a non-issue.

### 2. Meta-directories should be visible (no dot-prefix)

**Decision:** Use visible names (`docs/`, `scripts/`) instead of dot-prefixed names (`.cb-docs/`).

**Reasoning:**

Dot-prefixed directories are invisible in standard `ls` output. This is appropriate for configuration that developers rarely interact with directly (`.claude/`, `.git/`), but wrong for documentation and scripts that developers should discover and use.

The current `.cb-docs/` requires a developer to either (a) know it exists, (b) read the README, or (c) run `ls -a`. None of these support discoverability. Renaming to `docs/` makes it appear in every `ls` output, every file browser sidebar, and every `tree` rendering.

The distinction I draw:

| Category | Prefix | Rationale |
|----------|--------|-----------|
| Tool configuration (`.claude/`, `.git/`) | Dot | Config you set up once and forget. Noise in daily listing. |
| Documentation (`docs/`) | Visible | Content you need to find and read. Must be discoverable. |
| Scripts (`scripts/`) | Visible | Executables you need to run. Must be discoverable. |
| Scratch work (`scratch/`) | Visible | Working area you navigate into regularly. |
| Temp files (`tmp/`) | Visible | Transient but still navigated occasionally. |

### 3. Top-level structure explained

The top level has exactly 8 visible items (excluding dot-files/dirs):

| Item | Purpose | What a developer thinks |
|------|---------|------------------------|
| `repos/` | All 20+ child git repositories | "This is where I code." |
| `docs/` | Documentation, research, investigations, todos | "This is where I learn." |
| `scripts/` | Setup and utility scripts for the container | "This is where I run things." |
| `scratch/` | Throwaway experiments and temporary work | "This is my scratchpad." |
| `tmp/` | Transient machine-generated files | "Ignore this unless cleaning up." |
| `CLAUDE.md` | AI assistant instructions | "For Claude." |
| `README.md` | Human-readable overview | "For me." |
| `.env.example` | Environment template | "I copy this to .env." |

A developer seeing this list for the first time understands the entire structure without opening a single file. That is the goal.

### 4. Gitignore strategy

The current deny-all-then-whitelist approach is correct and should be preserved. The changes are minimal:

```gitignore
# Ignore everything by default
*

# Top-level tracked files
!CLAUDE.md
!README.md
!.mcp.json.example
!.env.example

# Documentation (visible, tracked)
!docs/
!docs/**

# Scripts (visible, tracked)
!scripts/
!scripts/**

# Claude Code configuration (dot-prefixed, tracked)
!.claude/
!.claude/**

# Gitignored within .claude (generated/local content)
# (handled by .claude/.gitignore)

# User-specific (never tracked)
.env
.mcp.json
.claude/settings.local.json
```

Key insight: `repos/`, `scratch/`, and `tmp/` are **not whitelisted** because they contain child git repos and transient content that the container repo should never track. This is identical to the current behavior -- child repos are ignored by the container's `.gitignore`.

### 5. Portability across machines

This structure has strong portability:

**No absolute paths in tracked files.** All scripts, CLAUDE.md, and docs use relative paths or environment variables. The `setup-local-context.sh` script generates machine-specific content (`.claude/local-repos.md`, `.claude/selected-repos.txt`) which is already gitignored.

**`.env` for machine-specific values.** Developer name, email, Slack webhook, and other per-machine values go in `.env` (gitignored), templated by `.env.example` (tracked). This is already the pattern in use.

**`.mcp.json` for local tool config.** Same pattern: `.mcp.json.example` tracked, `.mcp.json` gitignored.

**Generated content is gitignored and re-creatable.** Running `scripts/setup-local-context.sh` regenerates all machine-specific files. A developer can clone this repo on a new machine and run one script to get a working setup.

**Relative paths in scripts.** The `repos/` change means scripts need to know repos are one level deeper. Since `setup-local-context.sh` already discovers repos dynamically, this is a configuration change, not a fundamental portability concern.

---

## Migration Path

Moving from the current structure to this one:

1. **Create `repos/`, `docs/`, `scripts/` directories.**
2. **Move child repos into `repos/`.** This is a `mv` for each repo -- git submodule-free, so it's just moving directories. No git history is affected.
3. **Move `.cb-docs/` contents to `docs/`.** Rename, not restructure.
4. **Move setup scripts from `.claude/` to `scripts/`.** Update any internal path references.
5. **Move orphaned files to their new homes:**
   - `.context-files/*.pdf` to `docs/reference/`
   - `claude-generated-research/` to `docs/research/`
   - `fix-login.sh` to `scripts/`
   - `rg` symlink -- remove (developers should use their system `rg`)
6. **Update `.gitignore`** to reflect new paths.
7. **Update `CLAUDE.md` and `README.md`** to reference new paths.
8. **Update `setup-local-context.sh`** to look for repos in `repos/`.

This can be done incrementally. The riskiest step is #2 (moving repos) because any running Docker containers or IDE projects pointing to old paths will break. Best done when the development environment is stopped.

---

## Benefits

1. **Self-documenting top level.** 8 visible items, each with an obvious purpose. No documentation required.
2. **Clean separation of concerns.** Code (`repos/`), knowledge (`docs/`), tools (`scripts/`), experiments (`scratch/`).
3. **Scalable.** Adding repos, docs, or scripts doesn't pollute other categories.
4. **Discoverable.** `docs/` and `scripts/` are visible by default. No hidden knowledge.
5. **Portable.** No absolute paths in tracked content. One setup script configures everything.
6. **Tool-friendly.** `repos/*/` is a clean glob target for multi-repo scripts.
7. **Gitignore simplicity.** Repos and scratch are naturally excluded; docs and scripts are naturally included.

---

## Potential Drawbacks and Mitigations

### Drawback 1: Extra directory level for repos

**Impact:** `cd mfd-common` becomes `cd repos/mfd-common`. Every path reference to a repo gains a `repos/` prefix.

**Mitigation:**
- Shell aliases: `alias cdm='cd ~/projects/cloudbeds/repos/mfd'`
- The `setup-local-context.sh` script can generate aliases for all selected repos.
- Tab completion makes the extra segment nearly free: `cd r<tab>/mf<tab>`.
- Most daily work happens *inside* a repo, not navigating between them. The extra `repos/` is traversed once per session.

### Drawback 2: Breaking existing muscle memory and scripts

**Impact:** Any hardcoded paths to `~/projects/cloudbeds/mfd` break.

**Mitigation:**
- Symlinks at the old locations during a transition period.
- `setup-local-context.sh` can create convenience symlinks.
- Most scripts already use relative paths or dynamic discovery.
- IDE projects are typically configured per-repo, not per-container.

### Drawback 3: `.claude/` stays dot-prefixed but contains important setup scripts

**Impact:** The main setup scripts (`setup-local-context.sh`, `setup-mcp-config.sh`) currently live in `.claude/`. Moving them to `scripts/` means `.claude/` becomes purely configuration, but some scripts may reference `.claude/` internals.

**Mitigation:**
- Scripts in `scripts/` can reference `.claude/` for configuration data -- this is a clean dependency direction (scripts read config, not the other way around).
- The `.claude/` directory still serves its intended purpose: Claude Code configuration and generated context.

### Drawback 4: `docs/` could be confused with a repo's docs

**Impact:** A developer might think `docs/` contains application documentation rather than container-level documentation.

**Mitigation:**
- The README makes the distinction clear.
- The name `docs/` is standard for project-level documentation in virtually every open-source project.
- The content inside (`investigations/`, `todos/`, `reference/`) makes the scope immediately obvious.
- Alternative names like `meta-docs/` or `workspace-docs/` are less intuitive, not more.

### Drawback 5: `scratch/` at top level might accumulate indefinitely

**Impact:** Date-organized scratch directories could grow without bounds.

**Mitigation:**
- The date-based organization (`2026-03/`, `2026-04/`) already provides natural cleanup boundaries.
- A periodic cleanup script or reminder could be added to `scripts/`.
- `scratch/` is gitignored, so growth doesn't affect the tracked repo.

---

## Comparison to Status Quo

| Dimension | Current | Proposed |
|-----------|---------|----------|
| Top-level items visible in `ls` | ~30 (repos + tooling + artifacts mixed) | 8 (clear categories) |
| Time to find a repo | Scan past noise | `cd repos/` then tab-complete |
| Time to find docs | Must know `.cb-docs/` exists | `cd docs/` -- visible by default |
| Time to find setup scripts | Must know `.claude/` has scripts | `cd scripts/` -- visible by default |
| Adding a new repo | Adds to top-level clutter | Contained in `repos/` |
| Adding documentation | Must remember `.cb-docs/` | `docs/` is obvious |
| New developer orientation | Read README to learn structure | `ls` is self-explanatory |
| Gitignore complexity | Works but fragile | Same strategy, cleaner paths |

---

## Open Questions for Synthesis

1. **Should `repos/` have any internal grouping?** (e.g., `repos/frontend/mfd-*`, `repos/backend/mfd`, `repos/tools/shared-tools`). I lean no -- the `mfd-` prefix already groups frontends, and sub-grouping adds navigational overhead. But other architects may disagree.

2. **Should `scratch/` exist at all, or should experiments go in `tmp/`?** I distinguish them: `scratch/` is for work you might reference later (hence date-organized), while `tmp/` is truly disposable. But collapsing them into one directory is also reasonable.

3. **Where do the `.cb-docs/skills-to-install/` staged skills go?** I placed them in `docs/skills-staging/` since they're documentation-like artifacts awaiting installation. An alternative is `scripts/skills-staging/` since they become executable skills. The synthesis should decide.

4. **Should `scripts/` contain the setup scripts, or should those stay in `.claude/`?** Moving them improves discoverability but creates a split between "scripts that set up Claude" and "Claude's own configuration." I favor the move, but acknowledge the coupling.
