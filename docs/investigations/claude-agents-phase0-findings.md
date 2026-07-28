# Phase 0 Verification Findings

**Date:** 2026-07-28
**Local CC version:** 2.1.198 | **Latest CC version:** 2.1.220
**Verdict:** **PROCEED** (items 1-2 pass; items 3-4 informational with corrections)

---

## Item 1: Archive Round-Trip — PASS

**Test job:** `009cea29` — `quon bruce reservations network requests`
(state: done, updatedAt: 2026-07-03T13:08:34.185Z, 25 days old)

**Procedure:**
1. Recorded MD5 of `state.json`: `aa7e8d859d38b6109687281d879bb529`
2. Confirmed job present in `claude agents --json --all` (161 total jobs)
3. `mv ~/.claude/jobs/009cea29 ~/.claude/jobs-archive-test/009cea29`
4. Confirmed job **absent** from `claude agents --json --all` (160 total jobs)
5. `mv ~/.claude/jobs-archive-test/009cea29 ~/.claude/jobs/009cea29`; `rmdir` archive dir
6. Confirmed job **reappears** in `claude agents --json --all` (161 total jobs)
   with identical name (`quon bruce reservations network requests`) and state (`done`)
7. Verified `state.json` MD5 matches original: `aa7e8d859d38b6109687281d879bb529`

**Result:** Moving a job directory out of `~/.claude/jobs/` cleanly removes it from the
agents view. Moving it back restores it with identical data. The archive model is sound.

**Implementation note:** `state.json` has no trailing newline and is serialized by
Node.js `JSON.stringify(data, null, 2)`. Python's `json.dumps` produces slightly
different byte output (unicode escaping, key ordering edge cases). For byte-identical
round-trips, use Node.js for the final write, or accept that the file is semantically
identical even if bytes differ — Claude Code reads it with `JSON.parse` which is
format-agnostic.

---

## Item 2: Terminal-Job Rename — PASS

**Same test job:** `009cea29`

**Procedure:**
1. Edited `name` field in `state.json`: appended ` [RENAME-TEST]`
2. Confirmed `claude agents --json --all` shows the new name:
   `quon bruce reservations network requests [RENAME-TEST]`
3. Reverted `name` to original value: `quon bruce reservations network requests`
4. Confirmed revert shows in `claude agents --json --all`
5. Re-serialized via Node.js (`JSON.stringify` round-trip) to restore byte-identical
   original — MD5 `aa7e8d859d38b6109687281d879bb529` confirmed

**Result:** Editing `name` in a terminal job's `state.json` is immediately reflected in
the agents view. Archive-time date prepends will work as designed.

**Safety note:** After Python edits, the MD5 differed (`4124834ef4c854dcb915ac64017f8173`)
despite semantic equivalence. A final `node -e "JSON.stringify(JSON.parse(...))"` pass
restored byte-identical output. The archival tool should use Node.js for writes, or
document that Python-serialized files are functionally equivalent.

---

## Item 3: Hook Rename Capability — CORRECTED

**Expected answer per plan:** No hook can set or change a session name.

**Actual finding:** `SessionStart` CAN set a session title via `sessionTitle` in its
hook-specific output:

```json
{
  "hookSpecificOutput": {
    "hookEventName": "SessionStart",
    "sessionTitle": "string"
  }
}
```

The docs note: if `session_title` is already set (from `--name` or `/rename`), the hook
should check the input's `session_title` field first to avoid overwriting.

**No other hook event can modify session metadata.** This is a launch-time-only mechanism,
not useful for renaming existing/archived jobs. The plan's archive-time strategy (editing
`state.json` directly) remains correct.

**Impact on plan:** Section E can optionally use a `SessionStart` hook to enforce the
`[CAT] Title` naming convention at launch, complementing the `--name` wrapper. This is
a minor enhancement, not a design change.

### Complete Hook Event List (from code.claude.com/docs/en/hooks, fetched 2026-07-28)

| # | Event | Fires on | Can set session name? |
|---|-------|----------|-----------------------|
| 1 | `SessionStart` | Session begins or resumes | **Yes** (`sessionTitle`) |
| 2 | `Setup` | `--init-only` or `-p --init/--maintenance` | No |
| 3 | `SessionEnd` | Session terminates | No |
| 4 | `UserPromptSubmit` | User submits a prompt | No |
| 5 | `UserPromptExpansion` | Command expands into a prompt | No |
| 6 | `PreToolUse` | Before a tool call executes | No |
| 7 | `PostToolUse` | After a tool call succeeds | No |
| 8 | `PostToolUseFailure` | After a tool call fails | No |
| 9 | `PostToolBatch` | After parallel tool calls resolve | No |
| 10 | `PermissionRequest` | Permission dialog appears | No |
| 11 | `PermissionDenied` | Tool call denied by auto mode | No |
| 12 | `Stop` | Claude finishes responding | No |
| 13 | `StopFailure` | Turn ends due to API error | No |
| 14 | `SubagentStart` | Subagent is spawned | No |
| 15 | `SubagentStop` | Subagent finishes | No |
| 16 | `TeammateIdle` | Agent teammate about to go idle | No |
| 17 | `TaskCreated` | Task created via `TaskCreate` | No |
| 18 | `TaskCompleted` | Task marked completed | No |
| 19 | `Notification` | Claude Code sends a notification | No |
| 20 | `MessageDisplay` | Assistant message text displayed | No |
| 21 | `PreCompact` | Before context compaction | No |
| 22 | `PostCompact` | After context compaction | No |
| 23 | `InstructionsLoaded` | CLAUDE.md or rules file loaded | No |
| 24 | `ConfigChange` | Config file changes during session | No |
| 25 | `CwdChanged` | Working directory changes | No |
| 26 | `FileChanged` | Watched file changes on disk | No |
| 27 | `WorktreeCreate` | Worktree being created | No |
| 28 | `WorktreeRemove` | Worktree being removed | No |
| 29 | `Elicitation` | MCP server requests user input | No |
| 30 | `ElicitationResult` | User responds to MCP elicitation | No |
| 31 | `DirectoryAdded` | After `/add-dir` or SDK `register_repo_root` | No |

**31 events total.** Only `SessionStart` can influence naming, and only at launch time.

---

## Item 4: Changelog Review (2.1.199 → 2.1.220) — NO NATIVE ARCHIVING/TAGS

22 versions released since 2.1.198. **Claude Code has NOT shipped native archiving,
tags, retention policies, or bulk management.** The plan remains fully warranted.

### Relevant Changes

**Agent view UX (most impactful):**
- **2.1.212:** `/fork` creates a background session row; `/resume` opens a session picker
  (including deleted sessions); `claude agents --json` now shows "Needs input" state
- **2.1.206:** `Ctrl+X` permanently removes completed sessions; fixed `claude rm` leaving
  jobs in daemon roster (rows reappearing after delete)
- **2.1.205:** Agent rows show colored state + classifier-written headline; sessions that
  touch a PR link it in the agent view
- **2.1.204:** `/fork` names the copy after the prompt when the session has no title
- **2.1.203:** Empty agents view shows organized sections (Needs input / Working /
  Completed) with descriptions; fixed returning to agent view silently stopping subagents

**Background session reliability (high volume of fixes):**
- 2.1.214: Fixed completed sessions impossible to remove via `claude rm` when background
  service had gone idle
- 2.1.214: Fixed background sessions from non-git folders impossible to delete
- 2.1.211: Fixed permanently undeletable agents when git doesn't recognize their worktree;
  fixed titles showing model refusal text
- 2.1.208: Fixed replies typed to background agents being lost on delivery failure
- 2.1.207: Fixed background sessions auto-named by accepting a plan not showing name

**Subagent/concurrency improvements:**
- 2.1.219: Nested subagent forwarding at depth-2+; nesting depth now 3 by default
- 2.1.217: Concurrent subagent cap (default 20)
- 2.1.212: Per-session subagent spawn cap (default 200)

**No changes to:** `state.json` schema, `claude agents --json` output fields,
`pins.json` format, job directory structure, or `claude rm` behavior (still single-id,
no bulk mode).

### Risk Assessment Update

The `claude rm` daemon-roster reappearance bug (fixed 2.1.206) and the permanently-
undeletable sessions bug (fixed 2.1.214) validate our approach of using directory
moves rather than `claude rm` for archiving. Directory moves bypass the daemon entirely.

The 2.1.205 classifier-written headlines and 2.1.212 "Needs input" state are additive
to `claude agents --json` output. The plan's `cb agents doctor` command should validate
that these fields exist where expected but not break if they're absent (older jobs
won't have them).

---

## Summary

| Item | Result | Notes |
|------|--------|-------|
| 1. Archive round-trip | **PASS** | Dir move cleanly removes/restores jobs |
| 2. Terminal-job rename | **PASS** | `state.json` name edits reflected immediately |
| 3. Hook rename | **CORRECTED** | `SessionStart` can set `sessionTitle`; no other hook can |
| 4. Changelog | **NO BLOCKERS** | No native archiving/tags shipped; plan remains warranted |

**Verdict: PROCEED** — both critical assumptions (items 1-2) verified. Item 3 is a minor
correction that enhances the plan (SessionStart hook can enforce naming convention).
Item 4 confirms no native alternative has shipped.
