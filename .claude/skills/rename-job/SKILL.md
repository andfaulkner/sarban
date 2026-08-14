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

**Reflex action — no planning, no analysis, no file reads, no extended
thinking. Compose the name in one short thought, run one command, reply with
one line.**

Run immediately (unsandboxed — `~/.claude/jobs` is sandbox-denied):

```bash
python3 scripts/cb-agents-helper.py rename "$(basename "$CLAUDE_JOB_DIR")" --force "[TAG] Name"
```

**Composing `[TAG] Name`** — from the user prompts already in context (never
assistant/tool output); name where the thread *ended up*, later corrections
outweigh the opening ask:

- ≤ 60 chars, sentence case, no trailing period, no filler; Jira key verbatim
  when mentioned.
- Tags: `AIW` (workspace/cb tooling), `CLAUDE` (CC config/skills), `PSW`,
  `BENG`, `WCAG`, `PR`, `REVIEW`, `INSIGHTS`, `SLACK`, `JIRA`, `C`, or a Jira
  project code from the prompts (`PAYM`, …). Mixed/unclear → no tag. The
  prefix auto-syncs the sidecar category.

**After the command returns**, reply with exactly one line:
`result: renamed "<old>" → "<new>"` — nothing else.

**Only if it applies:**

- `--force` is safe for the *current* job only; never for other running jobs.
- `$CLAUDE_JOB_DIR` unset → not a background job; point the user at
  `/rename` and stop.
- Conversation compacted (early prompts not verbatim) → recover them first:
  `python3 scripts/cb-agents-helper.py prompts "$(basename "$CLAUDE_JOB_DIR")"`.
- Bulk / other jobs → read [bulk-rename.md](bulk-rename.md) first.
