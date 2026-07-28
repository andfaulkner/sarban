# Phase 0 Verification Findings

**Date:** 2026-07-28
**Local CC version:** 2.1.198 | **Latest CC version:** 2.1.220
**Verdict:** **PROCEED** (items 1-2 pass; items 3-4 informational with corrections)

---

## Item 1: Archive Round-Trip — PASS

**Test job:** `b193e887` — `[AUTH_REF] P4: <Authorizations> + ActionsSection`
(state: done, updatedAt: 2026-06-29T20:25:33.983Z, 29 days old)

**Procedure:**
1. Recorded MD5 of `state.json`: `84f5f7fffc6ebade6a7f5fadb8ff587e`
2. Confirmed job present in `claude agents --json --all`
3. `mv ~/.claude/jobs/b193e887 ~/.claude/jobs-archive-test/b193e887`
4. Confirmed job **absent** from `claude agents --json --all`
5. `mv ~/.claude/jobs-archive-test/b193e887 ~/.claude/jobs/b193e887`
6. Confirmed job **reappears** with identical name and state
7. Verified `state.json` MD5 matches original: `84f5f7fffc6ebade6a7f5fadb8ff587e`

**Result:** Moving a job directory out of `~/.claude/jobs/` cleanly removes it from the
agents view. Moving it back restores it with identical data. The archive model is sound.

**Implementation note:** `state.json` has no trailing newline — use
`json.dumps(data, indent=2)` without appending `\n` to preserve byte-identical
round-trips.

---

## Item 2: Terminal-Job Rename — PASS

**Same test job:** `b193e887`

**Procedure:**
1. Edited `name` field in `state.json`: appended ` [RENAME-TEST]`
2. Confirmed `claude agents --json --all` shows the new name
3. Reverted `name` to original value
4. Confirmed revert shows in `claude agents --json --all`
5. Verified `state.json` restored to byte-identical original (MD5 match)

**Result:** Editing `name` in a terminal job's `state.json` is immediately reflected in
the agents view. Archive-time date prepends will work as designed.

---

## Item 3: Hook Rename Capability — CORRECTED

**Expected answer per plan:** No hook can set or change a session name.

**Actual finding:** `SessionStart` CAN set a session name via its `hookSpecificOutput`:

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

### Complete Hook Event List (from official docs, 2026-07-28)

| # | Event | Fires on |
|---|-------|----------|
| 1 | `SessionStart` | Session begins or resumes |
| 2 | `Setup` | Starting with `--init-only` or `-p --init/--maintenance` |
| 3 | `UserPromptSubmit` | User submits a prompt |
| 4 | `UserPromptExpansion` | Command expands into a prompt |
| 5 | `PreToolUse` | Before a tool call executes |
| 6 | `PermissionRequest` | Permission dialog appears |
| 7 | `PermissionDenied` | Tool call denied by auto mode classifier |
| 8 | `PostToolUse` | After a tool call succeeds |
| 9 | `PostToolUseFailure` | After a tool call fails |
| 10 | `PostToolBatch` | After parallel tool calls resolve |
| 11 | `Notification` | Claude Code sends a notification |
| 12 | `MessageDisplay` | While assistant message text is displayed |
| 13 | `SubagentStart` | Subagent is spawned |
| 14 | `SubagentStop` | Subagent finishes |
| 15 | `TaskCreated` | Task created via `TaskCreate` |
| 16 | `TaskCompleted` | Task marked completed |
| 17 | `Stop` | Claude finishes responding |
| 18 | `StopFailure` | Turn ends due to API error |
| 19 | `TeammateIdle` | Agent team teammate about to go idle |
| 20 | `InstructionsLoaded` | CLAUDE.md or rules file loaded |
| 21 | `ConfigChange` | Configuration file changes during session |
| 22 | `CwdChanged` | Working directory changes |
| 23 | `FileChanged` | Watched file changes on disk |
| 24 | `WorktreeCreate` | Worktree being created |
| 25 | `WorktreeRemove` | Worktree being removed |
| 26 | `PreCompact` | Before context compaction |
| 27 | `PostCompact` | After context compaction |
| 28 | `Elicitation` | MCP server requests user input |
| 29 | `ElicitationResult` | User responds to MCP elicitation |
| 30 | `DirectoryAdded` | After `/add-dir` or SDK register_repo_root (added 2.1.219) |

**Note on `SessionEnd`:** The user has a `SessionEnd` hook configured in
`settings.json`, and Claude Code accepts it without error. However, `SessionEnd` does
not appear in the official hook docs (code.claude.com/docs/en/hooks as of 2026-07-28).
It may be undocumented or recently added. The plan's Section E proposes a `SessionEnd`
hook for bookkeeping — this should work based on the existing configuration, but verify
the event actually fires before relying on it.

---

## Item 4: Changelog Review (2.1.199 → 2.1.220) — NO NATIVE ARCHIVING/TAGS

18 versions released since 2.1.198. **Claude Code has NOT shipped native archiving,
tags, retention policies, or bulk management.** The plan remains fully warranted.

### Relevant Changes

**Agent view UX (most impactful):**
- **2.1.212:** `/fork` creates a background session row; `/resume` opens a session picker;
  `claude agents --json` now shows "Needs input" state for waiting sessions
- **2.1.206:** `Ctrl+X` permanently removes completed sessions; fixed `claude rm`
  leaving jobs in daemon roster causing rows to reappear
- **2.1.205:** Agent rows now show colored state word + classifier-written headline
  (not raw tool text); sessions that touch a PR link it in the agent view
- **2.1.203:** Empty agents view shows organized sections (Needs input / Working /
  Completed) with descriptions

**Background session reliability (high volume of fixes):**
- 2.1.214: Fixed completed sessions being impossible to remove via `claude rm`
- 2.1.211: Fixed agents becoming permanently undeletable when git doesn't recognize
  their worktree; fixed titles showing model refusal text
- 2.1.208: Fixed replies typed to background agents being lost on delivery failure
- 2.1.207: Fixed background sessions auto-named by accepting a plan not showing name
- 2.1.203: Fixed returning to agents view silently stopping running subagents

**Subagent/worker improvements:**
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
