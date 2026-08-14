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

## Hard rules

1. **Prompts are the only naming input** — never assistant replies, tool
   output, or job `result` fields. Current job: the user messages already in
   context. Other jobs: `./cb agents-cli prompts <id>`.
2. **Name where the thread *ended up***, weighting later corrections and
   redirects over the opening message.
3. **Don't force a tag** — no category is better than a wrong one.

## Mode 1 — current job (default)

One command. Compose the name from the prompts already in context and run:

```bash
./cb agents-cli rename "$(basename "$CLAUDE_JOB_DIR")" --force "[AIW] New name"
```

- A `[CAT]` prefix on the name auto-syncs the sidecar category — no separate
  `tag` call.
- `--force` is safe here: the daemon reads `name` from `state.json` (verified
  2026-08-13). Never `--force` *other* running jobs.
- `$CLAUDE_JOB_DIR` unset → not a background job; tell the user to use
  `/rename` and stop.
- Only if the conversation was compacted (early prompts no longer verbatim):
  recover them first with
  `./cb agents-cli prompts "$(basename "$CLAUDE_JOB_DIR")"`.

Confirm with the old → new names the command prints.

## Mode 2 — other jobs (on request only)

1. `./cb agents-cli list --json` **once**; candidates = `nameSource` ≠
   `"user"` or uninformative names. `--archived` only when asked.
2. Fetch prompts for all candidates in **one** Bash call (several `prompts`
   commands chained). Keep the default 1000-char truncation; raise it only
   when a job stays ambiguous. No subagents.
3. Skip running jobs (`rename` refuses them) and say so.
4. Apply all renames in as few chained Bash calls as possible; report a table
   of id, old → new, tag, plus skips with reasons.

## Composing the name

- ≤ 60 chars after the tag, sentence case, no trailing period, no filler
  ("task", "session", "work on").
- Include a Jira key verbatim when the prompts mention one.

## Tag

Valid tags = categories in `.claude/agent-categories.txt` (read it, don't
recall it) + Jira project codes from the prompts (`PAYM`, `BENG`, …). Rough
map: workspace/`cb` tooling → `[AIW]`, Claude Code config → `[CLAUDE]`,
payment-sdk-workspaces → `[PSW]`, booking engine → `[BENG]`, PR reviews →
`[REVIEW]`. Jira project beats generic bucket; mixed/ambiguous → no tag.

## Notes

- Renames are auditable: sidecar `originalName` + `RENAME` line in
  `~/.claude/aiw-agents-archive.log`.
- `[AIW]` renders blue in the dash/CLI (`CATEGORY_COLORS` in
  `scripts/cb-agents-helper.py` and `scripts/cb-agents-dash.py`).
