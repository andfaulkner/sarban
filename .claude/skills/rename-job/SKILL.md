---
name: rename-job
description: >
  Rename the current background job (sb agents) — or, on request, other jobs —
  with a tagged, dated name derived from the session's user prompts across
  the whole thread. Use when the user says to rename this job/session or wants
  job names cleaned up in the agents dashboard.
when_to_use: >
  rename this job, rename this session, rename the current job, name this job,
  rename my jobs, rename agent jobs, clean up job names, fix agent names,
  retag jobs, better names for background agents, job names are confusing
---

# Rename Job

**Reflex action — no planning, no file reads, no extended thinking. Compose
the name in one short thought (plus at most one lookup, see below), run one
command, reply with one line.**

Name format — always all three parts: `[TAG] yy-mm-dd | Description`
e.g. `[INSIGHTS] 26-08-14 | Generate insights report`

Run immediately (unsandboxed — `~/.claude/jobs` is sandbox-denied):

```bash
d="$(jq -r '.createdAt // ""' "$CLAUDE_JOB_DIR/state.json" 2>/dev/null | cut -c3-10)"
python3 scripts/sb-agents-helper.py rename "$(basename "$CLAUDE_JOB_DIR")" --force "[TAG] ${d:-$(date +%y-%m-%d)} | Description"
```

**Tag — always present, never omitted.** Pick the closest fit: `AIW`
(workspace/sb tooling), `CLAUDE` (CC config/skills), `PR`, `REVIEW`,
`INSIGHTS`, `SLACK`, `JIRA`, `C` (chains), any other category registered in
`.claude/agent-categories.txt`, or a Jira project code from the prompts
(`PROJ`, …). Mixed subjects → tag the dominant one; nothing fits
at all → `MISC`. The prefix auto-syncs the sidecar category.

**Date** — the job's creation date (`createdAt`) as `yy-mm-dd`, right after
the tag; today's date only as fallback when `createdAt` is missing.

**Description** — from the user prompts already in context (never
assistant/tool output); name where the thread *ended up*, later corrections
outweigh the opening ask:

- Total name ≤ 60 chars (the dashboard truncates there), sentence case, no
  trailing period, no filler; Jira key / PR number verbatim when central.
- **Say what the thing IS, not just its ID.** When the thread centres on a
  Jira ticket or PR and the prompts alone don't state its substance, run ONE
  lookup before composing — `gh pr view <n> --repo <owner>/<repo> --json
  title,body` or the Jira REST API (token in `.env`) — then describe the
  actual subject plus what the job did with it, e.g.
  `[PROJ] 26-08-14 | Review accessibility fixes on settings page (PROJ-123)`.

**After the command returns**, reply with exactly one line:
`result: renamed "<old>" → "<new>"` — nothing else.

**Only if it applies:**

- `--force` is safe for the *current* job only; never for other running jobs.
- `$CLAUDE_JOB_DIR` unset → not a background job; point the user at
  `/rename` and stop.
- Conversation compacted (early prompts not verbatim) → recover them first:
  `python3 scripts/sb-agents-helper.py prompts "$(basename "$CLAUDE_JOB_DIR")"`.
- Bulk / other jobs → read [bulk-rename.md](bulk-rename.md) first.
