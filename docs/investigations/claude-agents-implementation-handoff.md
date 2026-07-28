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
