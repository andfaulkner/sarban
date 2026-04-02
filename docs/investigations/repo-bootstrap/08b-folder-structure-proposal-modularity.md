# Proposal: Folder Structure Optimized for Modularity and Scalability

**Architect 2 -- Focus: Modularity and Scalability**
**Date:** 2026-04-02

---

## Executive Summary

This proposal reorganizes the container repo around a strict separation-of-concerns model. Every top-level entry has exactly one purpose, and each concern layer can evolve independently. The core insight: child repos are *tenants* of this container, not *owners* of it. Infrastructure (tooling, docs, config, AI plumbing) should be cleanly isolated from tenant repos so the container scales to 40+ repos without becoming unmanageable.

---

## Analysis of the Current State

The current top-level directory has ~45 entries mixing four fundamentally different concerns:

| Concern | Current examples | Count |
|---------|-----------------|-------|
| Child git repos | `mfd/`, `mfd-common/`, `payment-sdk-workspaces/`, etc. | ~20 |
| Container infrastructure | `.claude/`, `.cb-docs/`, `shared-tools/`, `.context-files/` | ~5 |
| Scratch/ephemeral work | `scratch/`, `tmp/`, `claude-generated-research/`, `test-replays/` | ~4 |
| Root config files | `CLAUDE.md`, `README.md`, `.gitignore`, `.env`, `.mcp.json`, etc. | ~8 |
| Miscellaneous/orphans | `fix-login.sh`, `rg` symlink | 2 |

The problem is not the number of items -- it is that you cannot tell at a glance which directories are child repos and which are container infrastructure. Adding 10 more repos would make this significantly worse.

---

## Proposed Structure

```
cloudbeds/                              # Container repo root
|
|-- CLAUDE.md                           # AI assistant instructions (committed)
|-- README.md                           # Human-readable overview (committed)
|-- .gitignore                          # Deny-all with targeted whitelisting
|-- .env.example                        # Environment variable template (committed)
|-- .env                                # Local env values (git-ignored)
|-- .mcp.json.example                   # MCP config template (committed)
|-- .mcp.json                           # Local MCP config (git-ignored)
|
|-- repos/                              # ALL child git repositories live here
|   |-- mfd/
|   |-- mfd-common/
|   |-- mfd-core/
|   |-- mfd-folio/
|   |-- mfd-heads-and-beds/
|   |-- mfd-modules/
|   |-- mfd-payments/
|   |-- mfd-root/
|   |-- mfd-remotes/
|   |-- mfd-translations/
|   |-- mfd-common-externals/
|   |-- mfd-common-libs/
|   |-- mfd-common-permissions/
|   |-- mfd-docker-frontend/
|   |-- mfd-nextgen-components/
|   |-- myfrontdesk-docker-local/
|   |-- payment-sdk-workspaces/
|   |-- bookingengine-front/
|   |-- gx-whistle-guest/
|   |-- shared-tools/                   # This is itself a cloned repo
|   |-- credit-card-validator/
|   |-- ens-php-events/
|   |-- docker-compose-tools/
|   |-- booking-engine-dev-tools/
|   |-- webpack-module-federation-types-plugin/
|   |-- payments-configuration-service/
|   +-- payment-sdk-workspaces-expand-perms/
|
|-- .claude/                            # Claude Code configuration layer
|   |-- settings.json                   # Shared settings (committed)
|   |-- settings.local.json             # Per-developer overrides (git-ignored)
|   |-- selected-repos.txt              # Which repos this developer uses (generated)
|   |-- local-repos.md                  # Repo availability summary (generated)
|   |-- repo-details.md                 # Detailed per-repo reference (generated)
|   |-- setup-local-context.sh          # Repo selection wizard
|   |-- setup-mcp-config.sh             # MCP configuration wizard
|   |-- statusline.sh                   # Status bar script
|   |-- auto-memory/                    # Auto-memory hooks
|   |-- commands/                       # Custom Claude commands
|   |-- skills/                         # All Claude skills
|   |   |-- claude-expertise/
|   |   |-- commit/
|   |   |-- create-pr/
|   |   |-- write-standup-info/
|   |   |-- write-standup-info-async/
|   |   +-- repo-expert-*/              # One per selected repo
|   +-- todos/                          # Claude task tracking
|
|-- docs/                               # All human and AI documentation
|   |-- investigations/                 # Research and analysis documents
|   |   +-- repo-bootstrap/             # Current investigation series
|   |-- skills-to-install/              # Staged skills awaiting migration
|   |   |-- enrich-ticket/
|   |   |-- git-worktrees-monorepos/
|   |   +-- git-worktrees-payment-sdk/
|   |-- todos/                          # Project-level task tracking
|   +-- context/                        # Reference PDFs, specs, design docs
|       |-- AD-Smart-Policy-*.pdf
|       +-- CBAPI--WIP--*.pdf
|
|-- tools/                              # Container-level scripts and utilities
|   |-- bin/                            # Executable scripts
|   |   +-- fix-login.sh               # (moved from root)
|   |-- lib/                            # Shared shell functions/libraries
|   +-- hooks/                          # Git hooks, pre-commit scripts
|
|-- scratch/                            # Ephemeral working space (git-ignored)
|   |-- 2026-03/                        # Date-organized scratch work
|   |-- data/                           # Scratch data files
|   +-- scripts/                        # One-off utility scripts
|
+-- tmp/                                # Temporary files (git-ignored)
    +-- mcp/                            # MCP server temp data
```

---

## Key Decisions and Reasoning

### 1. Child repos go in `repos/` -- YES

**Decision:** All child git repositories move into a `repos/` subdirectory.

**Reasoning:**

- **Signal-to-noise ratio.** With 20+ repos at the top level, infrastructure directories are lost in the crowd. A developer running `ls` today sees 45 items and cannot quickly distinguish "repos I work in" from "tooling that runs this container." Moving repos into `repos/` reduces the top level to ~10 items, each with a clear and distinct purpose.

- **Scaling.** The team may add 5-10 more repos over the next year. At 30+ top-level items the current structure becomes untenable. With `repos/`, adding new repos is invisible to the top-level structure -- it just grows inside `repos/`.

- **Glob/script simplicity.** Scripts that need to iterate over all repos can simply glob `repos/*/` instead of maintaining a hardcoded exclude list of non-repo directories.

- **Independent lifecycle.** The `repos/` directory is entirely git-ignored. Container infrastructure can be committed, versioned, and shared. Repos are cloned per-developer. This separation is cleanest when they live in different directories.

**Migration cost (addressed in Drawbacks):** This is the most disruptive change. Paths in scripts, CLAUDE.md, Docker configs, and muscle memory all reference top-level repo names. This is a real cost, but it is a one-time migration with clear mechanical steps.

### 2. Meta-directories use VISIBLE names, not dot-prefix -- YES

**Decision:** Use `docs/`, `tools/`, `scratch/` instead of `.cb-docs/`, `.cb-tools/`, etc.

**Reasoning:**

- **Discoverability.** Dot-prefixed directories are hidden by default in `ls`, Finder, and most file browsers. The whole point of documentation and tooling is that people *find* and *use* it. Hiding it behind a dot defeats the purpose.

- **Convention alignment.** The industry standard for polyrepo containers (monorepos like Nx, Turborepo, etc.) uses visible directories: `packages/`, `tools/`, `docs/`. Dot-prefix is conventionally reserved for tool configuration (`.github/`, `.vscode/`, `.claude/`), not for human-authored content.

- **`.claude/` stays dotted** because it IS tool configuration -- it is Claude Code's own plumbing. Similarly, `.env`, `.gitignore`, `.mcp.json` stay dotted because they are tool config files following established conventions.

- **No namespace collision with repos.** Since repos live in `repos/`, there is zero risk of a `docs/` directory colliding with a repo named `docs`.

### 3. Top-Level Structure -- Clean Separation by Concern

The top level has exactly these concerns:

| Entry | Type | Committed? | Purpose |
|-------|------|-----------|---------|
| `CLAUDE.md` | File | Yes | AI assistant configuration |
| `README.md` | File | Yes | Human entry point |
| `.gitignore` | File | Yes | Version control rules |
| `.env.example` | File | Yes | Environment template |
| `.env` | File | No | Local environment values |
| `.mcp.json.example` | File | Yes | MCP template |
| `.mcp.json` | File | No | Local MCP config |
| `repos/` | Dir | No | All child git repositories |
| `.claude/` | Dir | Yes | Claude Code configuration |
| `docs/` | Dir | Yes | Documentation and investigations |
| `tools/` | Dir | Yes | Container-level scripts and utilities |
| `scratch/` | Dir | No | Ephemeral working space |
| `tmp/` | Dir | No | Temporary files |

That is 7 files and 5 directories. A developer can understand the entire structure in seconds.

### 4. .gitignore Strategy

The current deny-all-then-whitelist approach is correct and should be preserved. The new structure actually simplifies it:

```gitignore
# Deny everything by default
*

# Root config files
!CLAUDE.md
!README.md
!.env.example
!.mcp.json.example

# Claude Code configuration (committed)
!.claude/
!.claude/**
.claude/settings.local.json
.claude/selected-repos.txt
.claude/local-repos.md
.claude/repo-details.md

# Documentation (committed)
!docs/
!docs/**

# Container tooling (committed)
!tools/
!tools/**

# Git meta
!.gitignore

# Everything else is git-ignored by the deny-all rule:
# repos/       -- cloned per developer
# scratch/     -- ephemeral work
# tmp/         -- temporary files
# .env         -- local secrets
# .mcp.json    -- local MCP config
```

The key improvement: `repos/` does not need any gitignore rules at all because the deny-all `*` already ignores it. Only the committed infrastructure layers need explicit whitelisting. This is simpler and more robust than the current approach.

### 5. Portability Across Machines

**Fully portable.** The structure uses zero absolute paths in committed files.

- **`selected-repos.txt`** lists repo names, not paths. The setup script resolves them relative to `repos/`.
- **`CLAUDE.md`** references paths relative to the repo root (e.g., `repos/mfd/`, `tools/bin/`).
- **`.env.example`** provides a template; `.env` is generated locally.
- **`.mcp.json.example`** is a template; `.mcp.json` is generated locally.
- **Scripts** use `$(dirname "$0")` or `$(git rev-parse --show-toplevel)` to find the repo root, never hardcoded paths.
- **Generated files** (`local-repos.md`, `repo-details.md`, skill files) are rebuilt by `setup-local-context.sh` per machine.

A new developer clones this repo, runs `setup-local-context.sh`, and has a working environment regardless of where the repo lives on disk.

---

## Migration Path

### Phase 1: Create new directories (non-breaking)
1. Create `repos/`, `docs/`, `tools/`
2. Move documentation: `.cb-docs/*` to `docs/`
3. Move context files: `.context-files/*` to `docs/context/`
4. Move loose scripts: `fix-login.sh` to `tools/bin/`
5. Remove orphans: `rg` symlink, `claude-generated-research/`

### Phase 2: Move repos (coordinated, one-time)
1. Move all child repos into `repos/` (simple `mv` operations)
2. Update `setup-local-context.sh` to look in `repos/` for child repos
3. Update `CLAUDE.md` path references
4. Update any Docker Compose path references in `mfd-docker-frontend/`
5. Update Claude skills that reference repo paths
6. Test the full workflow end-to-end

### Phase 3: Clean up
1. Update `.gitignore` to the simplified version
2. Remove old `test-replays/`, `claude-generated-research/` if migrated
3. Update `README.md` with new structure

---

## Benefits

### Modularity
- **Each concern is independently manageable.** Update `tools/` without touching `repos/`. Add documentation to `docs/` without any gitignore changes. Add new repos by cloning into `repos/` with zero container-level changes.
- **Clear ownership boundaries.** Everything in `repos/` is owned by the upstream GitHub repos. Everything outside `repos/` is owned by this container. No ambiguity.
- **Skill and config isolation.** Claude's configuration layer (`.claude/`) is self-contained. You can copy it to another project container and it works.

### Scalability
- **Repos scale invisibly.** Going from 20 to 50 repos changes nothing about the top-level structure.
- **Documentation scales with subdirectories.** `docs/investigations/` can grow indefinitely without cluttering the top level.
- **Tools scale with subdirectories.** `tools/bin/`, `tools/lib/`, `tools/hooks/` can each grow independently.
- **New concern layers can be added.** If you later need a `configs/` or `templates/` directory, it slots in cleanly at the top level.

### Developer Experience
- **10-second orientation.** A new developer sees 5 directories and 7 files. The structure is self-documenting.
- **Predictable locations.** "Where is X?" has a single obvious answer for every type of content.
- **Tab-completion friendly.** `repos/mfd<tab>` completes repo names. `tools/<tab>` shows available scripts. No ambiguity.

### Reusability
- **Zero absolute paths** in committed files means the repo works anywhere.
- **Per-developer config** (`.env`, `.mcp.json`, `selected-repos.txt`) is generated, not committed.
- **Another developer** clones, runs setup, and has their own working environment.

---

## Potential Drawbacks and Mitigations

### 1. The `repos/` subdirectory adds a path segment

**Impact:** Every `cd mfd` becomes `cd repos/mfd`. Docker Compose volume mounts, relative imports, and scripts all need updating.

**Mitigation:**
- Shell aliases: `alias cdm='cd repos/mfd'` or a navigation function that auto-prefixes `repos/`.
- The setup script can generate shell aliases for all selected repos.
- Docker Compose paths are configured once during setup and rarely change.
- This is a one-time migration cost, not an ongoing tax.

### 2. `mfd-docker-frontend` references sibling repo paths

**Impact:** The Docker frontend orchestrator uses relative paths like `../mfd-common` to find sibling repos. Moving into `repos/` does not break this -- siblings are still siblings within `repos/`.

**Mitigation:** Since all repos move together into `repos/`, inter-repo relative paths (`../mfd-common`) remain valid. No changes needed for sibling references.

### 3. Claude Code memory tied to old paths

**Impact:** Claude Code stores conversation memory indexed by file paths. Moving repos changes those paths, potentially losing context.

**Mitigation:**
- Claude Code's memory is session-based and refreshes naturally. Old memories become stale regardless of moves.
- The `setup-local-context.sh` script regenerates all Claude context files, so the next session starts fresh.
- Skills reference repo names, not absolute paths, and are regenerated by the setup script.

### 4. Moving from `.cb-docs/` to `docs/` makes it visible

**Impact:** `docs/` shows up in `ls` alongside `repos/`, `tools/`, etc.

**Mitigation:** This is actually a benefit, not a drawback. Documentation should be discoverable. If visibility in `ls` is a concern, note that there are only 5 directories total -- this is not clutter.

### 5. Renaming breaks existing bookmarks, terminal history

**Impact:** Developers who have `cd ~/projects/cloudbeds/mfd` in their muscle memory need to adjust.

**Mitigation:**
- The setup script can add shell aliases to `~/.bashrc` or `~/.zshrc` (with user consent).
- Terminal history naturally rotates. This is a temporary friction.
- Clearly communicate the change with a one-time migration guide.

---

## Comparison to Alternatives

| Approach | Pros | Cons |
|----------|------|------|
| **Status quo (flat)** | No migration needed, familiar | Scales poorly, concerns intermingled, hard to scan |
| **Dot-prefix everything (`.repos/`, `.docs/`)** | Hidden from casual `ls` | Too hidden -- defeats discoverability, non-standard |
| **`repos/` only, keep rest flat** | Partial improvement | Still mixes infrastructure at top level |
| **This proposal (`repos/` + `docs/` + `tools/`)** | Full separation, scales well, discoverable | One-time migration cost |

---

## Summary

The proposed structure treats the container repo as a platform with clear layers:

1. **Root files** -- entry points and templates
2. **`repos/`** -- the actual codebases (git-ignored, per-developer)
3. **`.claude/`** -- AI tooling configuration (committed)
4. **`docs/`** -- documentation and investigations (committed)
5. **`tools/`** -- scripts and utilities (committed)
6. **`scratch/` + `tmp/`** -- ephemeral space (git-ignored)

Each layer has a single responsibility, can evolve independently, and scales without affecting the others. The one-time migration cost is real but mechanical, and the long-term benefits to navigation, onboarding, and maintainability are substantial.
