---
name: create-chain
description: >
  Create a ./cb chain prompt file - a multi-step sequential pipeline of
  background agents. Produces a properly formatted markdown file under
  docs/prompts/ that ./cb chain can parse and execute.
  TRIGGER when: user wants to create a chain, build a prompt chain, write a
  multi-step agent pipeline, or plan sequential background work.
when_to_use: >
  create a chain, new chain, write a chain, prompt chain, chain file,
  cb chain, multi-step pipeline, sequential agents, background agent chain
argument-hint: "[ticket-id] [short description]"
---

# Create Chain Prompt File

Generate a `./cb chain` prompt file: a markdown document that defines a
sequential pipeline of background agents, each running as its own Claude
session.

## 1. Understand the task

From the user's request (and `$ARGUMENTS` if provided), determine:

- **What the chain should accomplish** - the end-to-end goal
- **Ticket ID** (if any) - a Jira key like `PAYM-12345`
- **How many steps** - break the work into the fewest steps that make sense
  given that each step is a fresh agent with no shared context (they
  communicate only through files on disk)
- **Which repos are involved** - read `.claude/selected-repos.txt` and
  `.claude/base-branches.txt` if the work touches child repos
- **Whether a plan/ticket doc exists** - check `docs/tickets/` and
  `docs/investigations/` for relevant context the chain should reference

If the task is unclear, ask the user before generating. Once you have enough
to proceed, build the chain file.

## 2. Chain file format

The file is parsed by `scripts/claude-chain` (a bash script). The format is
strict:

```
# Chain Title

category: C
permissions: auto
effort: medium

## Step 1 Name

model: sonnet
effort: low

<preamble>

Step 1 prompt text...

-----[NEXT_PROMPT]-----

## Step 2 Name

model: sonnet
effort: high

<preamble>

Step 2 prompt text...
```

### Format rules

- **H1** (`# Title`) = chain name. Appears in the agent dashboard.
- **Chain-level metadata** goes between the H1 and the first H2, one per line:
  `category`, `model`, `effort`, `permissions`, `cwd`, `preflight`.
- **`category: C`** is REQUIRED on every chain. This labels all jobs with
  `[C]` in the agent dashboard.
- **Steps** are separated by `-----[NEXT_PROMPT]-----` (exactly this string,
  on its own line, five dashes each side).
- **Step headings** use `##` (H2). Name them descriptively - they show in the
  agent dashboard as `[C] Chain Title [1/N] Step 1 Name`.
- **Per-step metadata** goes right after the H2, before any blank line or
  prompt text: `model:`, `effort:`, `permissions:`, `preflight:`.
- **Prompt text** is everything after the metadata until the next delimiter
  or end of file. It is sent verbatim as the agent's prompt.

### Chain-step preamble

Every step's prompt body MUST start with the standard preamble, copied
**verbatim** from the marked block (`BEGIN CHAIN-STEP-PREAMBLE` ...
`END CHAIN-STEP-PREAMBLE`) in `docs/prompts/chain-step-preamble.md`. Read
that file and copy the block exactly. Place it after the step's metadata
lines and before the step's task text.

## 3. Model selection

Pick the most efficient model for each step. Never use Haiku.

| Step type | Model | Effort |
|-----------|-------|--------|
| Mechanical edits, file moves, simple scripting | `sonnet` | `low` |
| Investigation, code reading, writing tests | `sonnet` | `medium` or `high` |
| Design docs, architecture, complex judgment calls | `opus` | `medium` or `high` |
| Curation, synthesis, cross-cutting review | `opus` | `medium` or `high` |
| Final verification, commit, PR creation | `sonnet` | `medium` |

Set a chain-level default (usually `model: sonnet`, `effort: medium`) and
override only on steps that need something different.

## 4. Writing good step prompts

Each step runs as a **fresh agent with no conversation context**. It knows
only what is in the CLAUDE.md files, the chain-step preamble, and the prompt
you write. So:

- **Be explicit.** Name file paths, repo names, branch conventions, and
  commands. Do not say "the file we discussed" - there was no discussion.
- **Point to docs.** If a plan doc, ticket doc, or investigation doc exists,
  tell the step to read it first. This is how steps share context.
- **State the deliverable.** Each step should have a clear, verifiable
  output: a file written, a branch pushed, a PR opened, a doc updated.
- **Include constraints.** Repo-specific rules (base branch, commit
  conventions, worktree policy), things to avoid, permissions boundaries.
- **Reference earlier steps by output, not by content.** Say "Read the
  investigation doc created by Step 1 at `docs/investigations/foo.md`"
  rather than summarizing what Step 1 was supposed to do.

### Common step patterns

**Investigation / research step:**
- Read relevant docs and code
- Write findings to a file (typically `docs/investigations/` or
  `docs/tickets/` or `tmp/handoffs/`)
- Do not implement anything

**Implementation step:**
- Read the plan/investigation doc first
- Make code changes in the specified repo
- Run the repo's gates (lint, typecheck, tests) before finishing
- Commit on the specified branch

**PR step:**
- Open the PR using the `/create-pr` skill
- Watch CI checks, fix failures
- Do NOT merge (human gate)
- Update the plan doc with the PR URL

**Verification / handoff step:**
- Cross-check all prior outputs
- Run tests, validate consistency
- Write a handoff summary

## 5. File naming and location

Chain files go in `docs/prompts/` with the suffix `-prompt.md`:

- With a ticket: `{ticket-id}-{yyyy-mm-dd}-prompt.md`
  (e.g. `paym-16872-2026-07-02-prompt.md`)
- Without a ticket: `{descriptive-name}-{yyyy-mm-dd}-prompt.md`
  (e.g. `psw-ci-matrix-cleanup-prompt.md`)
- Ticket ID is lowercase, date is today's date.
- Do NOT name it `chain-step-preamble.md` (that name is reserved).

## 6. Permissions and preflight

- Default to `permissions: auto` at chain level (steps run unattended).
- Use `permissions: bypassPermissions` only for steps that are purely
  read-only or where the user has explicitly approved destructive operations.
- Use `preflight:` when a step needs external services:
  - `gh` - GitHub CLI authenticated
  - `vpn` or `vpn=host:port` - VPN connected
  - `staging=PROPERTY_ID` - staging session alive

## 7. Working directory

- If the chain works in a single child repo, set `cwd: repos/<name>` at chain
  level so every step starts there.
- If steps span multiple repos or work at the workspace root, omit `cwd`
  (defaults to the ai-workspace root).

## 8. Generate the file

Write the chain file to `docs/prompts/` following the naming convention above.
Read `docs/prompts/chain-step-preamble.md` to get the exact preamble text, and
paste it verbatim into every step.

After writing the file, validate it:
- Confirm the H1, category, and chain-level metadata are present
- Confirm every step has the preamble
- Confirm delimiters are exactly `-----[NEXT_PROMPT]-----`
- Run `scripts/claude-chain <file> --dry-run` to verify parsing

Report the file path and step count. The user launches the chain themselves
with `./cb chain <file>` - do not run it.
