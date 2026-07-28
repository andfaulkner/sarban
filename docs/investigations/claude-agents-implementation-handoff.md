# Claude Agents — Implementation Handoff

**Date:** 2026-07-28
**Branch:** `cb-agents` (11 commits, 3636 lines added across 17 files)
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
| `cb` | Updated: wires `agents`, `bg` subcommands |
| `CLAUDE.md` | Updated: documents `cb agents` and `cb bg` commands |

### Command Reference

| Command | Description |
|---------|-------------|
| `cb agents list` | Non-interactive table. Flags: `--state`, `--tag`, `--since`, `--before`, `--sort`, `--chain`, `--archived`, `--json` |
| `cb agents tag <id> [tags...]` | Add tags or set category. `--auto` runs regex categorizer on all untagged jobs |
| `cb agents archive <id>` | Move a terminal job to `~/.claude/jobs-archive/`, prepend date to name |
| `cb agents archive --older-than 30d` | Bulk archive. `--dry-run` default, `--yes` to execute |
| `cb agents restore <id>` | Move archived job back, restore original name |
| `cb agents zombies` | List stale blocked/working jobs. Never auto-removes |
| `cb agents pins` | Show pins, prune orphans, unpin finished jobs (with confirm) |
| `cb agents doctor` | Validate schema assumptions against current Claude Code version |
| `cb agents dash` | Interactive TUI: fuzzy filter, sort, chain collapse, bulk archive/tag/rm |
| `cb agents install-automation` | Copy launchd plist and load it |
| `cb bg CAT "name" prompt` | Launch a categorized background agent |

---

## Verification Results (2026-07-28)

### 1. Tests

```
60 passed (60) — cb-agents/unit.test.ts
```

Full workspace: 2 pre-existing failures (`clone-repos`, `fix-environment/drift`) unrelated to this branch. Both exist on `main` with identical failures.

### 2. CLI Commands Against Live Data

**`cb agents list`** — 27 live jobs displayed with date, state, category, pin, name columns.

**`cb agents list --archived`** — 140 archived jobs displayed with `[YYYY-MM-DD] [CAT] Title` naming.

**`cb agents list --tag WCAG --sort date`** — 4 WCAG jobs filtered correctly (matches both sidecar categories and auto-detected name categories).

**`cb agents list --chain`** — Chain steps collapsed into group headers:
```
▸ CB Agents Organizer (3/7 steps: 2 done, 1 working)
▸ PAYM-16872 Moradainn Audit Items 59–64 (8/9 steps: ...)
▸ PAYM-16916 Fix booking_id precision loss (1/3 steps: 1 blocked)
```

### 3. Doctor and Zombies

**`cb agents doctor`** — Passed: `✓ All checks passed.`

**`cb agents zombies`** — Lists 15 zombie jobs without prompting for removal. Includes note about legitimately active sessions (this chain, parent chain).

### 4. claude-chain Regression

**With `category:` frontmatter** (`cb-agents-2026-07-28-prompt.md`):
```
agent name: [CLAUDE] CB Agents Organizer [1/7] 1 — Phase 0 verification
```
Category correctly prefixed.

**Without `category:` frontmatter** (`paym-16872-2026-07-17-prompt.md`):
```
agent name: PAYM-16872 Moradainn Audit Items 59–64 Chain [1/9] 1 — ...
```
No prefix, existing behavior preserved.

### 5. Artifact Validation

- **Plist:** `plutil -lint` → OK
- **Hook script:** `bash -n` → OK (no syntax errors)

### 6. Git Status

```
On branch cb-agents
nothing to commit, working tree clean
```

No `.env`, `.secrets`, or sensitive files staged. All 11 commits have `Co-Authored-By` trailers.

---

## Backlog Sweep Results

**Executed by:** CB Agents Organizer chain step 6

| Metric | Value |
|--------|-------|
| Jobs before sweep | 167 |
| Auto-tagged | 105 |
| Archived | 140 |
| Jobs remaining (live) | 27 |
| Orphaned pins pruned | 8 (20 → 12) |

**Backup:** `~/.claude/aiw-agents-backup-2026-07-28/pins.json`

**Restore round-trip verified:** Restored `0297b21d`, confirmed reappearance with original name, re-archived successfully.

**Archive naming verified (3 samples):**

| ID | state.json | Sidecar originalName |
|----|-----------|---------------------|
| 009cea29 | `[2026-07-03] quon bruce…` | (uncategorized) |
| 0297b21d | `[2026-07-24] [PR] pr #12…` | `pr #12 errors` |
| 02c681c2 | `[2026-07-07] [CHAIN] PAYM…` | `PAYM-16872 WCAG…` |

---

## Zombies Awaiting Andrew's Confirmation

15 zombie jobs (stale blocked/working). Per decision #4, removal requires interactive `claude rm <id>`.

| ID | State | Age | Name |
|----|-------|-----|------|
| 4fb03d09 | blocked | 1w | PAYM-16916 Fix booking_id… [3/3] |
| 227339c9 | blocked | 1w | 2026-07-17 /insights |
| a113d700 | blocked | 1w | Moradainn Chain [5/9] |
| 3a19105b | blocked | 1w | Moradainn Chain [6/9] |
| e4a57633 | blocked | 1w | Moradainn Chain [8/9] |
| 95bcbcb8 | working | 6d | Moradainn Chain [6/9] |
| 7e3f94e5 | blocked | 6d | Moradainn Chain [7/9] |
| f1b60d96 | blocked | 6d | Moradainn Chain [7/9] |
| 953a1425 | working | 4d | [WCAG] FINALIZATION |
| cf6427b1 | blocked | <1d | onboarding guide (pinned — do not remove) |
| b2ba386a | blocked | <1d | Moradainn Chain [7/9] |
| 70520749 | blocked | <1d | Clean up claude agents (pinned) |
| dfba4bf9 | blocked | <1d | glossary-llm definitions |
| 30f44760 | blocked | <1d | wcag finalization handoff |
| 9c4a0e4b | working | <1d | CB Agents Organizer [7/7] (this session) |

`9c4a0e4b` (this session), `70520749` (parent chain), and `cf6427b1` (pinned) should be left alone.

To remove the rest: `claude rm <id>` for each, from a normal terminal.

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
