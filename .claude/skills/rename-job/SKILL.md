---
name: rename-job
description: >
  Rename the current background job (cb agents) — or, on request, other jobs —
  with a coherent, tagged name derived from the session's user prompts across
  the whole thread. Use when the user says to rename this job/session or wants
  job names cleaned up in the agents dashboard.
when_to_use: >
  rename this job, rename this session, rename the current job, name this job,
  rename my jobs, rename agent jobs, clean up job names, fix agent names,
  retag jobs, better names for background agents, job names are confusing
---

# Rename Job

Current job (default): compose the name from the user prompts already in
context, then run ONE command — no other reads or steps.

**Naming:** prompts only (never assistant/tool output); name where the thread
*ended up* — later corrections outweigh the opening ask; ≤ 60 chars after the
tag, sentence case, no trailing period, no filler; include a Jira key
verbatim when the prompts mention one.

**Tag:** `[CAT]` prefix, only when the dominant subject clearly fits one
bucket: `AIW` (workspace/cb tooling), `CLAUDE` (CC config/skills), `PSW`,
`BENG`, `WCAG`, `PR`, `REVIEW`, `INSIGHTS`, `SLACK`, `JIRA`, `C` (chains), or
a Jira project code from the prompts (`PAYM`, …). Jira project beats generic
bucket; mixed/ambiguous → no tag. (Authoritative list:
`.claude/agent-categories.txt` — check it only if unsure.)

**Run** (unsandboxed — the write target `~/.claude/jobs` is sandbox-denied,
a sandboxed attempt just fails and wastes a retry):

```bash
python3 scripts/cb-agents-helper.py rename "$(basename "$CLAUDE_JOB_DIR")" --force "[AIW] New name"
```

- The `[CAT]` prefix auto-syncs the sidecar category — no `tag` call.
- `--force` is safe for the *current* job only (the daemon reads `name` from
  `state.json`; verified 2026-08-13). Never `--force` other running jobs.
- Confirm with the old → new names the command prints. Renames are auditable
  (sidecar `originalName` + archive-log `RENAME` line).

**Edge cases:** `$CLAUDE_JOB_DIR` unset → not a background job; tell the user
to use `/rename` and stop. Conversation compacted (early prompts no longer
verbatim) → recover them first:
`python3 scripts/cb-agents-helper.py prompts "$(basename "$CLAUDE_JOB_DIR")"`.

**Bulk / other jobs:** only on explicit request — read
[bulk-rename.md](bulk-rename.md) first.
