# Claude Agents — Phase 4 Implementation Handoff

**Date:** 2026-07-28
**Phase:** 4 (Automation)
**Status:** Ready for manual install

---

## Deliverables

### 1. Launchd retention job

**Source:** `scripts/automation/com.aiw.agents-archive.plist`
**Daily runner:** `scripts/cb-agents-archive-daily.sh`

Runs daily at 08:00 (launchd catches missed runs on wake):
- `cb agents archive --older-than 30d --yes` — archives terminal jobs older than 30 days
- `cb agents tag --auto` — auto-categorizes untagged jobs via regex rules

Logs to `~/.claude/aiw-agents-archive.log`. Never touches pinned or `keep`-tagged jobs. Never runs `zombies` or `claude rm` (those are interactive-only per decision #4).

### 2. SessionEnd bookkeeping hook

**Source:** `scripts/automation/agents-sessionend-hook.sh`

Appends `{id, name, cwd, endedAt}` JSON lines to `~/.claude/aiw-agents-events.jsonl` on each session end. Reads the hook's stdin JSON, extracts session metadata. Insurance against `state.json` format drift and provides cheap completion timestamps.

---

## Manual Installs

Two one-command installs. Both must be run from a normal shell (not from within Claude Code).

### Install 1: Launchd retention plist

```bash
./cb agents install-automation
```

This copies the plist to `~/Library/LaunchAgents/com.aiw.agents-archive.plist` and loads it via `launchctl`. To verify it's loaded:

```bash
launchctl print gui/$(id -u)/com.aiw.agents-archive
```

To unload:

```bash
launchctl bootout gui/$(id -u)/com.aiw.agents-archive
```

### Install 2: SessionEnd bookkeeping hook

Add the following to `~/.claude/settings.json` under `"hooks"`:

```json
{
  "hooks": {
    "SessionEnd": [
      {
        "type": "command",
        "command": "/Users/andrew.faulkner/projects/cloudbeds/scripts/automation/agents-sessionend-hook.sh"
      }
    ]
  }
}
```

If you already have a `SessionEnd` array in your hooks, append the object to the existing array:

```json
{
  "hooks": {
    "SessionEnd": [
      // ... existing hooks ...
      {
        "type": "command",
        "command": "/Users/andrew.faulkner/projects/cloudbeds/scripts/automation/agents-sessionend-hook.sh"
      }
    ]
  }
}
```

To verify the hook is working, end a Claude Code session and check for output:

```bash
tail -1 ~/.claude/aiw-agents-events.jsonl
```

---

## Validation

Both artifacts were validated at build time:

- **Plist:** `plutil -lint` passes (valid XML plist)
- **Hook script:** `bash -n` passes (no syntax errors) + sample-stdin pipe test produces valid JSON output

---

## Backlog Sweep Results

**Date:** 2026-07-28
**Executed by:** CB Agents Organizer chain step 6

### Counts

| Metric | Value |
|--------|-------|
| Jobs before sweep | 167 (166 live + 1 unnamed) |
| Auto-tagged | 105 |
| Archived | 140 |
| Jobs after sweep | 27 |
| — done (pinned) | 12 |
| — blocked (zombies/active) | 12 |
| — working (active) | 3 |
| Orphaned pins pruned | 8 (20 → 12) |

### Backup

```
~/.claude/aiw-agents-backup-2026-07-28/
  pins.json        (282 bytes, pre-sweep snapshot)
```

No sidecar existed pre-sweep (created during auto-tag).

### Doctor check

Passed. Two non-blocking issues detected:
- `b1e9a4c1`: missing `name` field (archived as `(unnamed)`)
- `pins.json`: 8 orphaned entries (pruned in step 5)

### Zombies awaiting Andrew's confirmation

16 zombie jobs found (stale blocked/working). Per decision #4,
removal requires Andrew's interactive `claude rm <id>`.

| ID (short) | State | Age | Name |
|------------|-------|-----|------|
| 4fb03d09 | blocked | 1w | PAYM-16916 Fix booking_id… [3/3] |
| 227339c9 | blocked | 1w | 2026-07-17 /insights |
| a113d700 | blocked | 1w | Moradainn Chain [5/9] |
| 3a19105b | blocked | 1w | Moradainn Chain [6/9] |
| e4a57633 | blocked | 1w | Moradainn Chain [8/9] |
| 95bcbcb8 | working | 6d | Moradainn Chain [6/9] |
| 7e3f94e5 | blocked | 6d | Moradainn Chain [7/9] |
| f1b60d96 | blocked | 6d | Moradainn Chain [7/9] |
| 953a1425 | working | 4d | [WCAG] FINALIZATION |
| cf6427b1 | blocked | <1d | onboarding guide (pinned) |
| b2ba386a | blocked | <1d | Moradainn Chain [7/9] |
| 70520749 | blocked | <1d | Clean up claude agents (pinned) |
| dfba4bf9 | blocked | <1d | glossary-llm definitions |
| 30f44760 | blocked | <1d | wcag finalization handoff |
| 94466663 | working | <1d | CB Agents Organizer [5/7] |
| 07299576 | working | <1d | CB Agents Organizer [6/7] (this) |

Note: `07299576` (this session), `70520749` (parent chain),
and `94466663` (sibling chain step) are legitimately active.
`cf6427b1` is pinned — do not remove.

### Restore round-trip test

1. Restored `0297b21d` (`pr #12 errors`) from archive
2. Verified it reappeared in `claude agents --json --all`
   with original name `pr #12 errors` (state: done)
3. Total jobs temporarily increased from 27 to 28
4. Re-archived successfully; total returned to 27

### Archive name format verification (3 samples)

| ID (short) | state.json name | Sidecar originalName |
|------------|----------------|---------------------|
| 009cea29 | `[2026-07-03] quon bruce…` | (uncategorized) |
| 0297b21d | `[2026-07-24] [PR] pr #12…` | `pr #12 errors` |
| 02c681c2 | `[2026-07-07] [CHAIN] PAYM…` | `PAYM-16872 WCAG…` |

All archived jobs carry the `[YYYY-MM-DD] [CAT] Title` prefix.
Sidecar preserves original names for restore.
