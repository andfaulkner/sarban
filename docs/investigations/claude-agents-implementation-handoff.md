# Claude Agents — Implementation Handoff

**Date:** 2026-07-28
**Branch:** `cb-agents` (15 commits, 3683 lines added across 18 files)
**Status:** Complete — verified end-to-end. Two manual installs remain.

---

## What Was Built

A complete agent management layer on top of `claude agents`, implemented as bash/Python scripts wired into the `./cb` CLI. Phases 0–4 of the approved plan, plus a backlog sweep.

### Files and Commands

| File | Purpose |
|------|---------|
| `scripts/cb-agents` | Bash entry point — routes subcommands to the Python helper |
| `scripts/cb-agents-helper.py` | Core logic: list, tag, archive, restore, zombies, pins, doctor (911 lines) |
| `scripts/cb-agents-dash.py` | Interactive TUI dashboard with fuzzy filter, bulk ops, chain clustering (1075 lines) |
| `scripts/cb-bg` | Thin wrapper: `cb bg CAT "name" prompt` → `claude --bg --name "[CAT] name"` |
| `scripts/cb-agents-archive-daily.sh` | Daily runner for launchd: archive + auto-tag |
| `scripts/automation/com.aiw.agents-archive.plist` | launchd plist, runs daily at 08:00 |
| `scripts/automation/agents-sessionend-hook.sh` | SessionEnd hook — appends event JSON to sidecar log |
| `scripts/claude-chain` | Modified: reads `category:` from chain file frontmatter, prefixes step names |
| `.claude/agent-categories.txt` | Category registry: AIW, CLAUDE, WCAG, PR, REVIEW, INSIGHTS, CHAIN, PSW, SLACK, JIRA |
| `tests/cb-agents/unit.test.ts` | 60 Vitest tests covering all subcommands |
| `vitest.config.ts` | Updated: added cb-agents test project |
| `cb` | Updated: wires `agents` (dashboard), `agents-cli`, `bg` subcommands |
| `CLAUDE.md` | Updated: documents `cb agents`, `cb agents-cli`, and `cb bg` commands |

### Command Reference

Surface change (2026-07-28, Andrew): bare `cb agents` now opens the dashboard directly;
all scriptable subcommands moved under `cb agents-cli` (the former `agents-dash` shortcut
was removed).

| Command | Description |
|---------|-------------|
| `cb agents` | Interactive TUI: fuzzy filter, sort, chain collapse, bulk archive/tag/rm, Enter/→ opens thread |
| `cb agents-cli list` | Non-interactive table. Flags: `--state`, `--tag`, `--since`, `--before`, `--sort`, `--chain`, `--archived`, `--json` |
| `cb agents-cli tag <id> [tags...]` | Add tags or set category. `--auto` runs regex categorizer on all untagged jobs |
| `cb agents-cli archive <id>` | Move a terminal job to `~/.claude/jobs-archive/`, prepend date to name |
| `cb agents-cli archive --older-than 30d` | Bulk archive. `--dry-run` default, `--yes` to execute |
| `cb agents-cli restore <id>` | Move archived job back, restore original name |
| `cb agents-cli zombies` | List stale blocked/working jobs. Never auto-removes |
| `cb agents-cli pins` | Show pins, prune orphans, unpin finished jobs (with confirm) |
| `cb agents-cli doctor` | Validate schema assumptions against current Claude Code version |
| `cb agents-cli install-automation` | Copy launchd plist and load it |
| `cb bg CAT "name" prompt` | Launch a categorized background agent |

---

## Verification Results (2026-07-28, step 7 re-verification)

### 1. Tests

```
60 passed (60) — cb-agents/unit.test.ts
Full workspace: 508 passed, 7 failed in 2 test files, 20 skipped
```

The 7 failures are pre-existing in 2 unrelated test files:
- `clone-repos/unit.test.ts` (6 failures) — `DEFAULT_CLONE_REPOS` count mismatch after `mfd-nextgen-components` was added
- `fix-environment/drift.test.ts` (1 failure) — scope drift guard for issues 4+

Both predate this branch and are unrelated to the agents feature.

### 2. CLI Commands Against Live Data

**`cb agents list`** — 40 live jobs displayed with date, state, category, pin, name columns.

**`cb agents list --archived`** — 78 archived jobs in `~/.claude/jobs-archive/`, displayed with `YY-MM-DD [CAT] Title` naming.

**`cb agents list --tag WCAG --sort date`** — 10 WCAG-tagged jobs filtered and sorted correctly. Matches both sidecar categories and auto-detected name patterns across live and archived jobs:

```
  d6d9e9c3 done  26-07-27 [WCAG]  26-07-27 [WCAG] wcag tickets type conversion
  196e5e57 done  26-07-27 [WCAG]  [WCAG] Fix release on BENG
  ...
  9cc08949 done  26-07-10 [WCAG]  26-07-10 [WCAG] wcag manual test plan
```

**`cb agents list --chain`** — Chain steps collapsed into group headers:
```
▸ [CLAUDE] CB Agents Organizer (5/7 steps: 4 done, 1 working)
▸ PAYM-16872 Moradainn Audit Items 59–64 (2/9 steps: 2 done)
▸ CB Agents Organizer (3/7 steps: 3 done)
▸ 26-07-28 [CHAIN] CB Agents Organizer (5/7 steps: 5 done)
▸ 26-07-24 [CHAIN] PAYM-17182 — Automate payment-sdk/tokenization… (3/6 steps)
```

**`cb agents list --group chain`** — Not implemented. Returns argparse error. This is the documented `--chain` deviation (see Deviations section).

### 3. Doctor and Zombies

**`cb agents doctor`** — 1 informational finding:
```
⚠  Sidecar has 7 entries for unknown job IDs
```
These are stale sidecar entries for 7 chain jobs deleted via `claude rm` before the archive system existed. All 7 are `CHAIN` category. The doctor code correctly checks both live and archived directories (`lines 749-758 of cb-agents-helper.py`). This is a data quality issue, not a code bug — the orphaned entries are harmless.

**`cb agents zombies`** — Lists 9 zombie jobs without prompting for removal:
```
  4fb03d09 blocked  1w  PAYM-16916 Fix booking_id…
  227339c9 blocked  1w  2026-07-17 /insights
  953a1425 working  4d  [WCAG] FINALIZATION
  cf6427b1 blocked <1d  onboarding guide (pinned)
  dfba4bf9 blocked <1d  glossary-llm definitions
  70520749 blocked <1d  [AIW] [CLAUDE] Clean up claude agents
  30f44760 blocked <1d  wcag finalization handoff
  57838afb working <1d  [CLAUDE] CB Agents Organizer [7/7]…
  62b4118d working <1d  folio actions dropdown error
```
Includes legitimately active sessions (`57838afb` = this verification step, `62b4118d` = concurrent session). Never prompts for removal — output only.

### 4. claude-chain Regression

**With `category:` frontmatter** (`cb-agents-2026-07-28-prompt.md`):
```
agent name: [CLAUDE] CB Agents Organizer [1/7] 1 — Phase 0 verification
```
Category correctly prefixed.

**Without `category:` frontmatter** (`paym-16872-2026-07-17-prompt.md`):
```
agent name: PAYM-16872 Moradainn Audit Items 59–64 Chain [1/9] 1 — …
```
No prefix, existing behavior preserved. No regression.

### 5. Artifact Validation

- **Plist:** `plutil -lint scripts/automation/com.aiw.agents-archive.plist` → `OK`
- **Hook script:** `bash -n scripts/automation/agents-sessionend-hook.sh` → no syntax errors

### 6. Git Status

```
On branch cb-agents
Changes not staged for commit:
    modified:   docs/tickets/paym/evidence/paym-16872/17096-country-placeholder.png
    modified:   docs/tickets/paym/evidence/paym-16872/17097-focus-first-invalid.png
    modified:   docs/tickets/paym/paym-16872-moradainn-items-59-64-plan.md
Untracked files:
    docs/tickets/paym/evidence/paym-16872/17094-17095-border-and-autocomplete.png
```

Dirty files are unrelated PAYM-16872 working evidence (screenshots, plan doc) — not part of this branch's scope. No `.env`, `.secrets`, or sensitive files. All 15 commits on `cb-agents` have `Co-Authored-By` trailers (verified per-commit).

---

## Backlog Sweep Results

**Executed:** 2026-07-28, chain step 6 + follow-up sweep

| Metric | Value |
|--------|-------|
| Jobs before sweep | 165 |
| Auto-tagged | 62 |
| Archived | 147 |
| Jobs remaining (live) | 40 (as of step 7 re-verify; new sessions created since sweep) |
| Archived jobs on disk | 78 |
| Pinned jobs (protected) | 12 |
| Orphaned pins pruned | 8 (20 → 12, prior step) |
| Pins orphaned now | 0 |

**Backup:** `~/.claude/aiw-agents-backup-2026-07-28/`
(contains `pins.json` and `aiw-agents-meta.json`)

**Restore round-trip verified:** Restored `06dd0024`
(`payment-sdk-workspaces pr 469`), confirmed reappearance
in `claude agents --json --all` with original name, then
re-archived successfully.

**Archive naming verified (4 samples):**

| ID | state.json name | Sidecar originalName |
|----|----------------|---------------------|
| 0297b21d | `26-07-24 [PR] pr #12 errors` | `[2026-07-24] [PR] pr #12 errors` |
| 62ee6917 | `26-07-27 [PR] Fix AIW changes` | `[2026-07-27] [PR] Fix AIW changes` |
| a69a6997 | `26-07-16 [WCAG] Tabbing off…` | `[2026-07-16] [WCAG] Tabbing off…` |
| 06dd0024 | `26-07-27 [PR] payment-sdk…` | `payment-sdk-workspaces pr 469` |

---

## Zombies Awaiting Andrew's Confirmation

5 zombie jobs warranting removal (stale blocked/working). Per decision #4,
removal requires interactive `claude rm <id>`.

| ID | State | Age | Name |
|----|-------|-----|------|
| 4fb03d09 | blocked | 1w | PAYM-16916 Fix booking_id… [3/3] |
| 227339c9 | blocked | 1w | 2026-07-17 /insights |
| 953a1425 | working | 4d | [WCAG] FINALIZATION |
| dfba4bf9 | blocked | <1d | glossary-llm definitions |
| 30f44760 | blocked | <1d | wcag finalization handoff |

**Leave alone:**
- `70520749` — parent chain session (pinned)
- `cf6427b1` — onboarding guide (pinned, revisit)
- `57838afb` — this verification step (active)
- `62b4118d` — folio actions dropdown error (active concurrent session)

To remove stale zombies: `claude rm <id>` for each, from a normal terminal.

---

## Two Manual Installs

### Install 1: Launchd Retention

```bash
./cb agents install-automation
```

Copies the plist to `~/Library/LaunchAgents/` and loads via `launchctl`. Verify:
```bash
launchctl print gui/$(id -u)/com.aiw.agents-archive
```

### Install 2: SessionEnd Hook

Add to `~/.claude/settings.json` under `"hooks"`:
```json
"SessionEnd": [
  {
    "type": "command",
    "command": "/Users/andrew.faulkner/projects/cloudbeds/scripts/automation/agents-sessionend-hook.sh"
  }
]
```

If `SessionEnd` already exists, append the entry to the existing array. Verify by ending a session and checking:
```bash
tail -1 ~/.claude/aiw-agents-events.jsonl
```

---

## Phase 0 Findings Summary

Full details: `docs/investigations/claude-agents-phase0-findings.md`

| Finding | Result |
|---------|--------|
| Archive round-trip (dir move) | PASS — jobs cleanly vanish and reappear |
| Terminal-job rename (state.json edit) | PASS — name changes reflect immediately |
| Hook rename capability | CORRECTED — SessionStart CAN set `sessionTitle`; no other hook can. Doesn't affect archive-time strategy |
| Changelog 2.1.199→2.1.220 (22 versions) | No native archiving/tags shipped. Plan remains warranted |

---

## Deviations from Plan

| Plan | Implementation | Reason |
|------|---------------|--------|
| `--group` flag on `list` | `--chain` flag | Only chain grouping was needed; a generic `--group` added complexity without use cases. Chain clustering works via the same `--chain` flag |
| `--tag` filters sidecar tags only | `--tag` matches tags, categories, AND auto-detected name patterns | Original design left categories unreachable via `--tag` since `tag --auto` populates `category` not `tags`. Fixed in verification pass |
| Dashboard: "fzf-based or Python/Textual" | Python curses (no external deps) | Avoids requiring fzf or Textual install; works on stock macOS Python |
| Plan listed `--group chain` in command table | Not needed — `--chain` covers this | Simpler API surface |
| "11 commits, 3636 lines across 17 files" | 15 commits, 3683 lines across 18 files | Accumulated during verification fixes (archive date format, extra bracket-prefix stripping, handoff updates) |
