---
name: rename-agent-jobs
description: >
  Give background agent jobs (cb agents) coherent, tagged names derived from
  what the user actually asked for across the whole session — not just the
  first prompt. Use when the user wants job names cleaned up, renamed, or
  re-tagged in the agents dashboard.
when_to_use: >
  rename my jobs, rename agent jobs, clean up job names, fix agent names,
  retag jobs, better names for background agents, job names are confusing
---

# Rename Agent Jobs

Rename background agent jobs so the `cb agents` dashboard reads like a work
log instead of a pile of auto-generated stubs. Names are derived from the
session's **user prompts only**, and jobs get a standard `[CAT]` tag when one
clearly applies.

## Hard rules

1. **Only look at the prompts.** The single allowed input for naming a job is
   the output of `./cb agents-cli prompts <id>`. Never read the transcript
   JSONL directly, never read assistant replies, tool output, or job `result`
   fields to decide a name. If the prompts are empty or missing, skip the job
   and say so.
2. **Use the whole thread, not the first prompt.** Later prompts frequently
   narrow, redirect, or completely replace the original ask. Name the job
   after where the thread *ended up*, weighting corrections and refinements
   over the opening message.
3. **Never rename running jobs.** `rename` refuses non-terminal states by
   design. Do not pass `--force` unless the user explicitly asks for a live
   rename.
4. **Don't force a tag.** If no category clearly fits, leave the name untagged.

## Efficiency rules

Keep token use and wall-clock low — but never at the cost of a wrong name:

- **One list call.** Run `list --json` once, pick all candidates from it. Never
  re-list between renames.
- **Default truncation is the accuracy sweet spot.** `prompts` caps each prompt
  at 1000 chars, which keeps the ask and corrections while dropping pasted
  logs/diffs. Don't pass `--max-chars 0` wholesale; raise the cap only for a
  specific job whose truncated prompts leave the goal genuinely ambiguous.
- **Parallelize reads.** Fetch prompts for independent jobs in parallel tool
  calls (or one Bash call running several `prompts` commands), not one at a
  time.
- **Batch writes.** Chain the `rename` + `tag` commands for all decided jobs
  into as few Bash calls as possible.
- **No subagents.** The prompt extraction is already deterministic and
  pre-filtered; fanning out agents costs more tokens than reading the
  truncated prompts directly.

## Process

### 1. Collect candidates

```bash
./cb agents-cli list --json
```

Candidates for renaming, unless the user scopes differently:

- `nameSource` is not `"user"` (auto-generated names like `cloudbeds-3f`)
- Names that are truncated prompt fragments or otherwise uninformative

Jobs already hand-named (`nameSource: "user"`) are left alone unless the user
asked to redo everything. Archived jobs (`--archived`) are in scope only when
the user says so.

### 2. Read the prompts

For each candidate:

```bash
./cb agents-cli prompts <id>
```

This prints only the user-typed prompts, in order, harness noise stripped
(default 1000 chars per prompt; `--max-chars 0` for full text, `--json` for
structured output). Read the full sequence before naming anything. Fetch
multiple jobs' prompts in parallel (see Efficiency rules).

### 3. Compose the name

- ≤ 60 characters after the tag, sentence case, no trailing period.
- Describe the *outcome the user was driving at* across the full prompt arc.
  A thread that starts "why is this empty?" and ends "remove all auto-pruning
  behaviour" is named after the pruning removal, not the empty screen.
- Include a Jira key verbatim when the prompts mention one (e.g.
  `PAYM-17182 sender-side bump PRs`).
- No filler ("task", "session", "work on", "various fixes").

### 4. Pick the tag (optional)

Valid tags are the categories in `.claude/agent-categories.txt` plus any Jira
project code appearing in the prompts (`PAYM`, `BENG`, `FOLIO`, …). Read the
registry file — do not rely on a remembered list.

- Tag only when the job's dominant subject matches one bucket. Examples:
  workspace/`cb` tooling → `[AIW]`, Claude Code config/skills → `[CLAUDE]`,
  payment-sdk-workspaces → `[PSW]`, booking engine → `[BENG]`, PR reviews →
  `[REVIEW]`.
- A Jira key in the prompts beats a generic bucket: prefer `[PAYM-17182]`'s
  project form `[PAYM]` over `[PR]`.
- Ambiguous or mixed-topic thread → **no tag**. An untagged accurate name
  beats a mistagged one.

### 5. Apply

```bash
./cb agents-cli rename <id> "[AIW] Remove auto-pruning from agents tooling"
./cb agents-cli tag <id> --category AIW   # keep the sidecar in sync when tagged
```

`rename` records the old name in the sidecar (`originalName`) and appends a
`RENAME` line to the archive log, so it is always auditable and reversible.

### 6. Report

End with a table: job id, old name → new name, tag applied (or —). List any
jobs skipped (running, no transcript, already user-named) with the reason.

## Display note

`[AIW]`-tagged jobs render in blue (all other categories yellow) in
`cb agents-cli list` and the dashboard, so workspace-tooling jobs are
visually separable from ticket work at a glance. The mapping lives in
`CATEGORY_COLORS` in `scripts/cb-agents-helper.py` and
`scripts/cb-agents-dash.py`.
