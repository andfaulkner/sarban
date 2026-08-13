---
name: rename-agent-jobs
description: >
  Rename the current background job (cb agents) — or, on request, other jobs —
  with a coherent, tagged name derived from what the user actually asked for
  across the whole session, not just the first prompt. Use when the user says
  to rename this job/session, or wants job names cleaned up in the agents
  dashboard.
when_to_use: >
  rename this job, rename this session, rename the current job, name this job,
  rename my jobs, rename agent jobs, clean up job names, fix agent names,
  retag jobs, better names for background agents, job names are confusing
---

# Rename Agent Jobs

Rename background agent jobs so the `cb agents` dashboard reads like a work
log instead of a pile of auto-generated stubs. Names are derived from the
session's **user prompts only**, and jobs get a standard `[CAT]` tag when one
clearly applies.

## Hard rules

1. **Prompts are the only naming input.** Base the name exclusively on what
   the user asked for — never on assistant replies, tool output, or job
   `result` fields. For the current job that means the user messages already
   in context; for other jobs, the output of `./cb agents-cli prompts <id>`.
2. **Use the whole thread, not the first prompt.** Later prompts frequently
   narrow, redirect, or completely replace the original ask. Name the job
   after where the thread *ended up*, weighting corrections and refinements
   over the opening message.
3. **Don't force a tag.** If no category clearly fits, leave the name untagged.

## Mode 1 — rename the current job (default)

When invoked with no target (or "this job/session"):

1. **Find the job id**: the basename of `$CLAUDE_JOB_DIR`
   (`basename "$CLAUDE_JOB_DIR"`). If unset, this session is not a background
   job — stop and tell the user to use `/rename` instead.
2. **Derive the name from context** — the user prompts of this conversation
   are already in front of you; no extra reads needed. **Exception:** if the
   conversation has been compacted/summarized (early prompts no longer
   verbatim), recover the full list first:
   `./cb agents-cli prompts "$(basename "$CLAUDE_JOB_DIR")"`.
3. **Apply** (the current job is live, so `--force` is required):

   ```bash
   ./cb agents-cli rename "$(basename "$CLAUDE_JOB_DIR")" --force "[AIW] New name"
   ```

   Live renames are safe for the *current* job: the daemon reads `name` from
   `state.json` rather than caching it, so the rename shows up immediately in
   `claude agents` and survives state flushes (verified empirically
   2026-08-13). Do not use `--force` on *other* running jobs.
4. **Confirm**: echo the old → new name. If the user also tagged the job,
   sync the sidecar: `./cb agents-cli tag <id> --category CAT`.

## Mode 2 — rename other jobs (on request)

Only when the user names specific jobs or asks for a bulk cleanup.

1. **One list call**: `./cb agents-cli list --json`. Candidates are jobs whose
   `nameSource` is not `"user"` or whose names are uninformative fragments,
   unless the user scopes differently. Archived jobs (`--archived`) only when
   asked. Never re-list between renames.
2. **Read prompts**: `./cb agents-cli prompts <id>` — prints only user-typed
   prompts, in order, harness noise stripped. Fetch independent jobs in
   parallel (one Bash call running several `prompts` commands). Keep the
   default 1000-char truncation — it preserves asks and corrections while
   dropping pasted logs; raise it only for a job whose goal is genuinely
   ambiguous after truncation. No subagents — extraction is already
   deterministic and pre-filtered.
3. **Never rename running jobs** in this mode. `rename` refuses non-terminal
   states by design; skip them and say so.
4. **Batch writes**: chain the decided `rename` + `tag` commands into as few
   Bash calls as possible.
5. **Report**: a table of job id, old name → new name, tag (or —), plus
   skipped jobs with reasons.

## Composing the name

- ≤ 60 characters after the tag, sentence case, no trailing period.
- Describe the *outcome the user was driving at* across the full prompt arc.
  A thread that starts "why is this empty?" and ends "remove all auto-pruning
  behaviour" is named after the pruning removal, not the empty screen.
- Include a Jira key verbatim when the prompts mention one (e.g.
  `PAYM-17182 sender-side bump PRs`).
- No filler ("task", "session", "work on", "various fixes").

## Picking the tag (optional)

Valid tags are the categories in `.claude/agent-categories.txt` plus any Jira
project code appearing in the prompts (`PAYM`, `BENG`, `FOLIO`, …). Read the
registry file — do not rely on a remembered list.

- Tag only when the job's dominant subject matches one bucket. Examples:
  workspace/`cb` tooling → `[AIW]`, Claude Code config/skills → `[CLAUDE]`,
  payment-sdk-workspaces → `[PSW]`, booking engine → `[BENG]`, PR reviews →
  `[REVIEW]`.
- A Jira key in the prompts beats a generic bucket: prefer `[PAYM]` over
  `[PR]` when both apply.
- Ambiguous or mixed-topic thread → **no tag**. An untagged accurate name
  beats a mistagged one.

## Auditability

`rename` records the old name in the sidecar (`originalName`) and appends a
`RENAME` line to `~/.claude/aiw-agents-archive.log`, so every rename is
reversible.

## Display note

`[AIW]`-tagged jobs render in blue (all other categories yellow) in
`cb agents-cli list` and the dashboard, so workspace-tooling jobs are
visually separable from ticket work at a glance. The mapping lives in
`CATEGORY_COLORS` in `scripts/cb-agents-helper.py` and
`scripts/cb-agents-dash.py`.
