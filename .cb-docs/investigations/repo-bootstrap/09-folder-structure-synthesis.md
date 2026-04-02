# Folder Structure Investigation: Synthesis and Final Recommendation

**Date:** 2026-04-02
**Based on:** Proposals 08a (Discoverability), 08b (Modularity), 08c (Portability)

---

## Consensus Points (All 3 Architects Agree)

These decisions are unanimous and should be treated as settled:

| Decision | Rationale |
|----------|-----------|
| **Move child repos into `repos/`** | Reduces top-level noise from ~40 to ~8 items; simplifies scripts and gitignore; scales invisibly |
| **Rename `.cb-docs/` to `docs/`** | Documentation should be discoverable, not hidden; dot-prefix is for tool config only |
| **Keep `.claude/` dot-prefixed** | Required by Claude Code; appropriate convention for tool configuration |
| **Top-level has ~8 visible items** | Self-documenting structure; no docs needed to understand layout |
| **Deny-all gitignore stays** | Proven pattern; `repos/` and ephemeral dirs are caught by default |
| **Zero absolute paths** | Full portability; scripts use relative resolution |
| **Single setup entry point** | Clone → run one command → working environment |

---

## Divergence Points and Resolutions

### 1. Where do setup scripts live?

| Proposal | Location | Reasoning |
|----------|----------|-----------|
| A (Discoverability) | `scripts/` at top level | Visible and discoverable |
| B (Modularity) | `tools/` at top level with `bin/`, `lib/`, `hooks/` | Separable concern layer |
| C (Portability) | `.claude/setup/` with thin `./setup` wrapper at root | Keeps Claude-related scripts together |

**Resolution: Use Proposal C's approach.**

The setup scripts configure Claude Code context, generate Claude skills, and populate Claude settings. They are fundamentally Claude tooling. Keeping them in `.claude/setup/` maintains clean ownership boundaries. The thin `./setup` wrapper at the root provides the discoverability that Proposals A and B want.

Non-Claude utility scripts (like `fix-login.sh`) go in `local/scripts/` since they're developer-specific.

### 2. Ephemeral workspace: separate dirs or unified?

| Proposal | Approach |
|----------|----------|
| A & B | `scratch/` + `tmp/` as separate top-level dirs |
| C | Unified `local/` dir with `scratch/`, `tmp/`, `scripts/`, `bin/` subdirs |

**Resolution: Use `local/` (Proposal C).**

One gitignored directory for all developer-specific content is cleaner. It reduces top-level items further and creates a clear "committed vs local" mental model. The `local/` directory absorbs `scratch/`, `tmp/`, `.context-files/`, developer scripts, and symlinks.

### 3. Where do staged skills live?

All proposals agree on `docs/skills-to-install/` (or `docs/skills-staging/`). 

**Resolution: `docs/skills-to-install/`** (current name, already in use).

---

## Final Recommended Structure

```
cloudbeds/                              # Meta-repo root (cloneable anywhere)
|
|-- README.md                           # Committed. Human entry point.
|-- CLAUDE.md                           # Committed. AI assistant instructions.
|-- setup                               # Committed. Single executable bootstrap script.
|-- .gitignore                          # Committed. Deny-all with allowlist.
|-- .env.example                        # Committed. Environment variable template.
|-- .mcp.json.example                   # Committed. MCP server config template.
|
|-- repos/                              # Gitignored. ALL child git repositories.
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
|   |-- shared-tools/
|   |-- webpack-module-federation-types-plugin/
|   +-- (other repos as needed)
|
|-- docs/                               # Committed. Documentation, investigations, reference.
|   |-- investigations/                 # Research documents
|   |   +-- repo-bootstrap/             # This investigation series
|   |-- skills-to-install/              # Staged skills awaiting installation
|   |-- todos/                          # Shared task tracking
|   +-- reference/                      # PDFs, specs, design docs
|
|-- .claude/                            # Partially committed. Claude Code configuration.
|   |-- settings.json                   # Committed. Shared settings.
|   |-- settings.local.json             # Gitignored. Developer overrides.
|   |-- commands/                       # Committed. Custom slash commands.
|   |-- skills/                         # Committed (shared) + Gitignored (generated repo-experts).
|   |-- setup/                          # Committed. All setup scripts.
|   |   |-- bootstrap.sh                # Main orchestrator (called by top-level ./setup).
|   |   |-- configure-repos.sh          # Interactive repo selection.
|   |   |-- configure-mcp.sh            # MCP config from template.
|   |   |-- configure-env.sh            # Populate .env from template.
|   |   +-- clone-repos.sh              # Clone selected repos into repos/.
|   |-- local-repos.md                  # Gitignored. Generated.
|   |-- selected-repos.txt              # Gitignored. Generated.
|   |-- repo-details.md                 # Gitignored. Generated.
|   |-- auto-memory/                    # Gitignored. Session memory.
|   +-- todos/                          # Gitignored. Session task tracking.
|
|-- local/                              # Gitignored. Developer-specific workspace.
|   |-- scratch/                        # Experiments and throwaway work.
|   |-- tmp/                            # Transient files, backups.
|   |-- context-files/                  # PDFs, references, etc.
|   +-- scripts/                        # Developer-specific utility scripts.
|
|-- .env                                # Gitignored. Developer environment variables.
+-- .mcp.json                           # Gitignored. Developer MCP config.
```

### Top-Level Visible Items (8 total)

| Item | Purpose | "What a developer thinks" |
|------|---------|--------------------------|
| `README.md` | Onboarding guide | "Start here." |
| `CLAUDE.md` | AI configuration | "For Claude." |
| `setup` | Bootstrap script | "Run this first." |
| `repos/` | All child git repos | "This is where I code." |
| `docs/` | Documentation & research | "This is where I learn." |
| `local/` | My personal workspace | "This is my stuff." |
| `.env.example` | Environment template | "I copy this to .env." |
| `.mcp.json.example` | MCP template | "I copy this to .mcp.json." |

---

## Gitignore (Simplified)

```gitignore
# Deny everything by default
*

# Committed root files
!README.md
!CLAUDE.md
!setup
!.gitignore
!.env.example
!.mcp.json.example

# Documentation (committed)
!docs/
!docs/**

# Claude Code configuration (committed portions)
!.claude/
!.claude/**

# Gitignored within .claude/
.claude/settings.local.json
.claude/local-repos.md
.claude/selected-repos.txt
.claude/repo-details.md
.claude/skills/repo-expert-*/
.claude/auto-memory/
.claude/todos/

# Everything else caught by deny-all:
# repos/, local/, .env, .mcp.json
```

---

## Committed vs. Gitignored vs. Generated

| Category | Items |
|----------|-------|
| **Committed** | `README.md`, `CLAUDE.md`, `setup`, `.gitignore`, `.env.example`, `.mcp.json.example`, `docs/**`, `.claude/settings.json`, `.claude/commands/**`, `.claude/skills/{shared skills}/**`, `.claude/setup/**` |
| **Gitignored (developer-specific)** | `.env`, `.mcp.json`, `.claude/settings.local.json`, `repos/**`, `local/**` |
| **Generated (by setup, gitignored)** | `.claude/local-repos.md`, `.claude/selected-repos.txt`, `.claude/repo-details.md`, `.claude/skills/repo-expert-*/**` |

---

## Migration Plan

### Phase 1: Create structure (low risk)
1. Create `repos/`, `docs/`, `local/` directories
2. Move `.cb-docs/*` → `docs/`
3. Move `.context-files/*` → `local/context-files/`
4. Move `scratch/*` → `local/scratch/`
5. Move `tmp/*` → `local/tmp/`
6. Move `fix-login.sh` → `local/scripts/`
7. Remove `rg` symlink
8. Move `claude-generated-research/*` → `docs/research/`
9. Move `test-replays/*` → `local/scratch/test-replays/`

### Phase 2: Move repos (coordinated, do when dev environment is stopped)
1. Move all child repos into `repos/`
2. Update `.claude/setup-local-context.sh` to scan `repos/`
3. Verify inter-repo relative paths still work (they should — siblings remain siblings)
4. Update `mfd-docker-frontend` volume mount paths if needed

### Phase 3: Restructure setup scripts (medium risk)
1. Create `.claude/setup/` and move scripts there
2. Create thin `./setup` wrapper at root
3. Add `configure-env.sh` wizard
4. Add `clone-repos.sh` for automated repo cloning
5. Test full bootstrap flow

### Phase 4: Update documentation (low risk)
1. Update `CLAUDE.md` path references
2. Update `README.md` with new structure
3. Update `.gitignore` to simplified version
4. Update any skills that reference old paths

---

## Risks and Mitigations

| Risk | Severity | Mitigation |
|------|----------|------------|
| Docker volume mounts break | Medium | `mfd-docker-frontend` auto-generates compose; update `start.sh` path resolution |
| Developer muscle memory | Low | Shell aliases generated by setup; tab completion handles extra `repos/` trivially |
| Claude Code memory stale | Low | Memory refreshes naturally per-session; setup regenerates context files |
| Skills reference old paths | Low | Skills are regenerated by setup; manually update committed skills |
| Existing customizations disrupted | Low | `local/` provides a home; migration guide for one-time move |

---

## Open Questions for User Decision

1. **Should `repos/` have internal grouping** (e.g., `repos/frontend/`, `repos/backend/`)? All 3 architects lean NO — the `mfd-` prefix already groups frontends, and sub-grouping adds navigational overhead. But worth confirming.

2. **Should we keep `scratch/` and `tmp/` as separate top-level dirs** for visibility, or consolidate under `local/`? Recommendation is `local/`, but some developers may prefer the convenience of top-level `scratch/`.

3. **Timeline for migration?** This can be done incrementally (Phase 1-2 in one session, Phase 3-4 in another) or all at once.
