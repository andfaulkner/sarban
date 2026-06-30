# ai-workspace: Improvement Analysis

*Generated 2026-06-29*

## Repository Snapshot

| Metric | Value |
|--------|-------|
| CLI entry point (`cb`) | 713 lines |
| Setup script | 1,168 lines |
| Shell scripts total | 44 files |
| Skills | 49 (22 are stale repo-expert-* variants) |
| Agent definitions | 14 |
| CLAUDE.md | 381 lines |
| settings.json | 445 lines, 301 permission rules |
| Test suites | 8 (covering 6 scripts) |
| Child repos available | 56 |
| Version | v0.1.0 (June 2026) |
| Integration map age | 80 days (last: April 10) |
| API route map age | 41 days (last: May 19) |

---

## 1. Quick Wins (< 1 hour each)

### 1.1 Delete 22 stale `repo-expert-*` skill directories

The unified `/repo-expert` skill already loads any repo's context on demand. The setup script (`scripts/setup/setup.sh:822`) already removes these variants when run, but they persist from a pre-consolidation state. Every skill name appears in the system prompt's skill listing — 22 redundant entries cost ~700 context tokens per turn.

**Fix:** Delete `.claude/skills/repo-expert-*` (22 directories). No script changes needed — setup.sh already handles this.

**Impact:** ~700 tokens/turn freed from context window. **Claude effort:** low.

### 1.2 Move orphaned ticket doc

`docs/PAYM-15999-authorization-drawer.md` sits at the docs root instead of `docs/tickets/paym/` per the docs-convention rule (`.claude/rules/docs-convention.md`).

**Fix:** `git mv docs/PAYM-15999-authorization-drawer.md docs/tickets/paym/paym-15999-authorization-drawer.md`

**Claude effort:** low.

### 1.3 Consolidate non-conforming docs/ subdirectories

The docs-convention rule allows `docs/tickets/{project}/`, `docs/reference/`, `docs/investigations/`, `docs/todos/`. Six directories exist outside this:

| Directory | Files | Move to |
|-----------|-------|---------|
| `docs/prompts/` | 1 dir | `docs/investigations/` |
| `docs/tools/` | 1 file | `docs/todos/` |
| `docs/skill-plans/` | 2 files | `docs/tickets/` or delete |
| `docs/skills-to-install/` | 3 files | `docs/tickets/` or delete if installed |
| `docs/shareouts/` | 1 file | `docs/reference/` |
| `docs/research/` | 2 files | `docs/investigations/` |
| `docs/testing/` | 4 files | `docs/investigations/` |

**Claude effort:** low.

### 1.4 Regenerate stale context maps

The integration map (80 days) and API route map (41 days) are both well past the 14-day staleness threshold. These are key reference artifacts for cross-repo work.

**Fix:** `./cb regenerate-context --all` and `./cb regenerate-api-routes`

**Claude effort:** low.

### 1.5 Clean up accumulated local artifacts

| Area | Size | Count | Gitignored? |
|------|------|-------|-------------|
| `docs/claude-sessions/` | 3.1 MB | 155 files | Yes |
| `.test-reports/` | 19 MB | 15 reports | Yes |
| `tmp/` | — | stale caches | Yes |

All are gitignored (local-only), but they grow unbounded. Manual cleanup now; retention automation in 2.4.

**Claude effort:** low.

---

## 2. Infrastructure Improvements (1-4 hours each)

### 2.1 Create shared shell library

Color definitions are duplicated in 21 scripts. `selected-repos.txt` loading is repeated in 8. Logging helpers (`info()`, `warn()`, `error()`, `ok()`) are re-implemented across ~10 scripts. Only `scripts/work-tracker/lib.sh` demonstrates the shared-library pattern.

**Proposal:** Create `scripts/lib/common.sh` with:
- Color definitions (terminal-aware)
- Logging helpers (`info`, `warn`, `error`, `ok`)
- Workspace path resolution (`WORKSPACE`, `CLAUDE_DIR`, `REPOS_DIR`)
- Selected-repos loading and iteration
- Common validation (repo exists, is selected, etc.)

Refactor the 11+ scripts with duplicated boilerplate to `source` it.

**Effort:** 2-3 hours. **Impact:** Every future script starts from a solid foundation; boilerplate bugs are fixed once. **Claude effort:** medium.

### 2.2 Add `trap` cleanup to scripts that create temp files

Only 4 of 44 scripts use `trap` for cleanup (`generate-integration-map.sh`, `generate-repo-oneliners.sh`, `generate-missing-claude-md.sh`, `standup.sh`). Scripts that create temp files or partial outputs don't clean up on error/interrupt.

**Fix:** Audit scripts for temp file usage; add `trap cleanup EXIT` where needed.

**Effort:** 1-2 hours. **Claude effort:** low.

### 2.3 Unify CLI command definitions

The `cb` script defines commands in three independent places:
1. `COMMANDS` array (lines 84-113) — routing
2. `show_help()` (lines 235-281) — hardcoded echo statements
3. `interactive_select()` `_items` array (lines 288-319) — fzf/gum selector

Adding a command requires edits in all three. They match today but will drift.

**Proposal:** Generate `show_help()` from the `COMMANDS` array. The interactive selector has richer metadata (categories) so it stays separate, but help text should derive from the single source of truth.

**Effort:** 1-2 hours. **Claude effort:** medium.

### 2.4 Add retention policies and `./cb clean` command

Prevent the accumulation problems in 1.5 from recurring:
- Session exports: prune > 30 days on `./cb setup` or via `./cb clean`
- Test reports: keep last 5, prune on `./cb test`
- tmp/: clear stale files (> 7 days) via `./cb clean`

**Effort:** 2-3 hours (includes the `clean` subcommand). **Claude effort:** medium.

### 2.5 Expand test coverage to critical scripts

8 major scripts have zero tests:

| Script | Lines | Risk Level |
|--------|-------|------------|
| `cb-git` | 365 | High — multi-repo git ops |
| `cb-ticket` | 686 | High — branch management |
| `cb-worktree` | 340 | High — worktree lifecycle |
| `standup.sh` | 580 | Medium — data aggregation |
| `launch-frontend.sh` | ~200 | Medium — Docker orchestration |
| `changelog.sh` | 161 | Low — release note generation |
| `slack-catchup.sh` | ~200 | Low — Slack integration |
| `rebuild-frontend.sh` | ~100 | Low — Docker rebuild |

Priority: `cb-git` and `cb-ticket` first — they modify git state across multiple repos.

**Effort:** 3-4 hours per script. **Claude effort:** high.

### 2.6 Extract CLAUDE.md sections into conditional rules

Several CLAUDE.md sections (~80 lines) load every turn but are relevant <5% of the time:

| Section | Lines | Trigger Context |
|---------|-------|-----------------|
| Translation Workflow | ~40 | Adding lang() keys |
| MFD URL Format | ~10 | Constructing URLs |
| Investigation Discipline | ~15 | Debugging |
| Standup Generation | ~5 | Running standup |
| Slack Workflows | ~5 | Slack operations |
| Shell Scripts | ~5 | Writing bash |

Moving these to `.claude/rules/` files lets Claude load them only when relevant, saving context tokens on every other turn.

**Effort:** 1 hour. **Claude effort:** low.

---

## 3. Feature Additions (4+ hours each)

### 3.1 `./cb health` — Workspace health check

A single diagnostic command:
- Stale context files (integration map, repo-details, API route map)
- Missing repos from selected list
- Broken symlinks in `repos/`
- Files outside docs convention
- Disk usage of accumulation areas
- Git credential health
- Untested scripts

The staleness check in `cb` (lines 55-80) is a starting point — `health` would be comprehensive.

**Effort:** 4-6 hours. **Claude effort:** high.

### 3.2 Basic CI with GitHub Actions

No CI exists. All quality gates are manual. Proposed workflow:
- Run `npm test` (vitest suite) on push/PR
- ShellCheck on all `.sh` files
- Docs convention validation

**Effort:** 4-6 hours. **Claude effort:** medium.

---

## 4. Long-Term Architecture

### 4.1 Modularize the `cb` CLI

At 713 lines with three command-definition systems, `cb` is approaching the limit of comfortable single-file maintenance. Consider a plugin-style architecture:
- Each command as a file in `scripts/commands/`
- `cb` becomes a thin dispatcher that auto-discovers commands
- Metadata (help text, category, description) lives alongside the command

This eliminates the triple-definition drift entirely.

**Effort:** 8-12 hours. **Claude effort:** high.

### 4.2 Script dependency mapping

Scripts call other scripts (`cb` -> `cb-git`, `cb-ticket` -> `cb-git`, etc.) but there's no map. A generated dependency graph in `docs/reference/script-dependencies.md` would make refactoring safer.

**Effort:** 2-3 hours. **Claude effort:** low.

### 4.3 Settings.json permission audit

445 lines with 301 rules after recent dedup (from 310). Ongoing effort to:
- Consolidate with wildcards where safe
- Document required vs. convenience permissions
- Consider separating MCP permissions

**Effort:** Ongoing, 1-2 hours per review cycle. **Claude effort:** medium.

---

## Priority Summary

| Priority | Items | Total Effort | Claude Effort |
|----------|-------|-------------|---------------|
| **P0** | 1.1 (repo-expert cleanup), 1.4 (regenerate maps) | ~45 min | low |
| **P1** | 1.2, 1.3, 1.5 (docs + cleanup), 2.6 (CLAUDE.md extraction) | ~2 hr | low |
| **P2** | 2.1 (shared lib), 2.3 (CLI unification), 2.4 (retention) | ~6 hr | medium |
| **P3** | 2.2 (trap), 2.5 (tests), 3.1 (health), 3.2 (CI) | ~15-20 hr | low–high |
| **P4** | 4.1 (CLI modularize), 4.2 (deps), 4.3 (settings) | ~12-17 hr | low–high |
