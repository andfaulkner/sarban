---
name: create-chain
description: >
  Create a chain prompt file - a multi-step sequential pipeline of background
  agents - in any repository. Produces a properly formatted markdown file
  under the project's docs/prompts/ that `claude-chain` (or `./sb chain` in a
  Sarban workspace) can parse and execute.
  TRIGGER when: user wants to create a chain, build a prompt chain, write a
  multi-step agent pipeline, or plan sequential background work.
when_to_use: >
  create a chain, new chain, write a chain, prompt chain, chain file,
  claude-chain, sb chain, multi-step pipeline, sequential agents,
  background agent chain
argument-hint: "[ticket-id] [short description]"
---

# Create Chain Prompt File

Generate a chain prompt file: a markdown document that defines a sequential
pipeline of background agents, each running as its own Claude (or Devin)
session.

This skill works in any repository. The runner is `claude-chain`, a command on
`PATH`. Inside a Sarban workspace `./sb chain` runs the same script, and
`scripts/claude-chain` is the file itself.

**Find the runner first.** Run `command -v claude-chain`. If it is missing:

- In a Sarban workspace (the directory has `./sb` and `scripts/claude-chain`),
  use `scripts/claude-chain` wherever this skill says `claude-chain`.
- Anywhere else, when `command -v sarban` finds it, use `sarban chain`
  wherever this skill says `claude-chain` (same options, same project).
- Only when neither is found, stop and tell the user to install Sarban: the
  release's `install.sh` (it puts `sarban` and `claude-chain` on `PATH`), or
  `./sb chain-install` once from a Sarban checkout.

**The project** is the git repository you are in. `claude-chain --where` prints
the project root, the prompts dir and the state dir it resolved. Every path in
this skill is relative to that root.

## 0. Chain vs standalone prompt

`docs/prompts/` contains two kinds of files:

- **Chain files** - multi-step pipelines with `-----[NEXT_PROMPT]-----`
  delimiters, run via `claude-chain <file>`.
- **Standalone prompts** - single-prompt files for `claude --bg`, no
  delimiters.

If the user's task is a single prompt with no sequential dependency, write a
standalone prompt instead of a 1-step chain. A chain adds overhead (the
runner, resume state, polling) that a standalone prompt doesn't need.

## 1. Understand the task

From the user's request (and `$ARGUMENTS` if provided), determine:

- **What the chain should accomplish** - the end-to-end goal
- **Ticket ID** (if any) - a Jira key like `PROJ-123`
- **How many steps** - break the work into the fewest steps that make sense
  given that each step is a fresh agent with no shared context (they
  communicate only through files on disk)
- **What the project's rules are** - read its `CLAUDE.md` (and `AGENTS.md`,
  `CONTRIBUTING.md` if present) for the base branch, branch naming, commit
  format and the commands that check the work (lint, typecheck, tests)
- **Which repos are involved** - usually just this one. In a Sarban workspace
  (it has `.claude/selected-repos.txt`), read that file and
  `.claude/base-branches.txt` if the work touches child repos
- **Whether a plan/ticket doc exists** - check `docs/tickets/` and
  `docs/investigations/` (when the project has them) for context the chain
  should reference

If the task is unclear, ask the user before generating. Once you have enough
to proceed, build the chain file.

## 2. Chain file format

The file is parsed by `claude-chain` (a bash script). The format is strict:

```
# Chain Title

category: C
permissions: auto
effort: medium

Ticket: PROJ-123. Plan doc: `docs/tickets/proj/proj-123-description.md`.
Run with `claude-chain docs/prompts/proj-123-2026-09-08-prompt.md --stop-on-fail`.

Rules that apply to every step:
- ...

## Step 1 Name

model: sonnet
effort: low

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
...preamble...
<!-- END CHAIN-STEP-PREAMBLE -->

Step 1 prompt text...

-----[NEXT_PROMPT]-----

## Step 2 Name

model: sonnet
effort: high

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
...preamble...
<!-- END CHAIN-STEP-PREAMBLE -->

Step 2 prompt text...
```

### Format rules

- **H1** (`# Title`) = chain name. Appears in the agent dashboard.
- **Chain-level metadata** goes between the H1 and the first H2, one per line:
  `category`, `model`, `effort`, `permissions`, `cwd`, `preflight`,
  `backend`, `devin_model`.
- **`category: C`** is REQUIRED on every chain. This labels all jobs with
  `[C]` in the agent dashboard.
- **Steps** are separated by `-----[NEXT_PROMPT]-----` (exactly this string,
  on its own line, five dashes each side).
- **Step headings** use `##` (H2). Name them descriptively - they show in the
  agent dashboard as `[C] Chain Title [1/N] Step 1 Name`.
- **Per-step metadata** goes right after the H2, before any blank line or
  prompt text: `model:`, `effort:`, `permissions:`, `preflight:`, `backend:`,
  `devin_model:`.
- **Prompt text** is everything after the metadata until the next delimiter
  or end of file. It is sent verbatim as the agent's prompt.

### Chain-level prose (human-only documentation)

Any non-metadata text between the H1 metadata block and the first H2 is
**silently dropped by the parser**. Agents never see it. Use this zone for
human-readable context only:

- Ticket reference and plan doc path
- Recommended invocation (e.g. `claude-chain <file> --stop-on-fail`)
- A "Rules that apply to every step" summary for human readers

Anything an agent needs to follow must go in each step's prompt body or in a
referenced doc on disk - never only in this zone.

### Chain-step preamble

Every step's prompt body MUST start with the standard preamble, copied
**verbatim** from the output of:

```bash
claude-chain --preamble
```

That prints the block from `<!-- BEGIN CHAIN-STEP-PREAMBLE -->` to
`<!-- END CHAIN-STEP-PREAMBLE -->`, **markers included**. It reads the
project's own `docs/prompts/chain-step-preamble.md` when there is one, else
the copy that ships with the runner. Place the block after the step's metadata
lines (and any blank lines) and before the step's task text. Do not
paraphrase, trim or renumber it.

The preamble already tells every step to commit its own work (see
"Committing" below) and to end with a `result:` line. Do not repeat those in
the step text; add only what is specific to the step.

## 3. Model selection

Pick the most efficient model for each step. Never use Haiku. Only use Opus
when the step genuinely needs judgment, synthesis, or architectural reasoning.

| Step type | Model | Effort |
|-----------|-------|--------|
| Mechanical edits, file moves, simple scripting | `sonnet` | `low` |
| Investigation, code reading, writing tests | `sonnet` | `medium` or `high` |
| Design docs, architecture, complex judgment | `opus` | `medium` or `high` |
| Curation, synthesis, cross-cutting review | `opus` | `medium` or `high` |
| Final verification, commit, PR creation | `sonnet` | `medium` |

Set a chain-level default (usually `model: sonnet`, `effort: medium`) and
override only on steps that need something different.

## 4. Writing good step prompts

Each step runs as a **fresh agent with no conversation context**. It knows
only what is in the project's CLAUDE.md files, the chain-step preamble, and
the prompt you write. So:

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

### Committing

Every step commits its own work. The preamble's "Commit your own work"
constraint is the same rule a Sarban workspace gives its background jobs:
commit each finished and checked piece, name the files on both `git add --`
and `git commit -m … --`, never `git add -A` or a bare `git commit`, never on
the base branch of a repo that works on feature branches, no push or PR unless
the task says so.

The preamble cannot know the project's specifics, so each step that changes
files must state them:

- **Branch**: the exact branch to commit on, and the base branch to create it
  from if it does not exist yet (`.claude/base-branches.txt` in a Sarban
  workspace; the project's default branch otherwise). The first step that
  changes code creates the branch; later steps check it out.
- **Commit message format**: the project's own (from its CLAUDE.md or recent
  `git log`). If it has none, use `type(scope): description`, lines under 100
  characters.
- **No attribution trailers** if the project forbids them. Never `--no-verify`.
- **What must not be committed**: the chain file itself and anything under
  `tmp/` stay uncommitted unless the user asked otherwise.
- **Push / PR**: only in the step whose job that is.

If the user wants a chain that leaves everything uncommitted, say so in every
step: the preamble lets a step skip the commit when the task says to.

### Restate other project rules that agents need

Chain steps follow CLAUDE.md rules but cannot read the chain-level prose. If a
rule is critical to the task, restate it in each step's prompt. Common ones:

- **Worktree policy**: if the main checkout may be dirty, tell the step to
  use a git worktree. In a Sarban workspace, worktrees are for child repos
  only: never worktree the top-level workspace.
- **Sandbox**: `npm install`, `gh`, `git push`, and anything reading
  `~/.npmrc` or `~/.config/gh` must run with the Bash sandbox disabled.
  State this explicitly in steps that use those commands.
- **PR/Jira rules**: use the project's PR skill if it has one (`/create-pr`
  in a Sarban workspace). Never merge. Never transition Jira tickets
  automatically.

### Common step patterns

**Investigation / research step:**
- Read relevant docs and code
- Write findings to a file (typically `docs/investigations/` or
  `docs/tickets/` or `tmp/handoffs/`)
- Do not implement anything

**Implementation step:**
- Read the plan/investigation doc first
- If the repo checkout may be dirty, create a git worktree off the correct
  base branch (`git worktree add`)
- Make code changes
- Run the repo's gates (lint, typecheck, tests) before finishing
- Commit on the specified branch

**PR step:**
- Open the PR (with the project's PR skill if it has one)
- Watch CI checks, fix failures
- Do NOT merge (human gate)
- Update the plan doc with the PR URL

**Verification / handoff step:**
- Cross-check all prior outputs
- Run tests, validate consistency
- Write a handoff summary

## 5. File naming and location

Chain files go in `docs/prompts/` under the project root, with the suffix
`-prompt.md`. Create the directory if the project does not have it. That is
where `claude-chain --pick` looks.

- With a ticket: `{ticket-id}-{yyyy-mm-dd}-prompt.md`
  (e.g. `proj-123-2026-07-02-prompt.md`)
- Without a ticket: `{descriptive-name}-{yyyy-mm-dd}-prompt.md`
  (e.g. `ci-matrix-cleanup-2026-07-02-prompt.md`)
- Ticket ID is lowercase, date is today's date.
- Do NOT name it `chain-step-preamble.md` (that name is reserved).

The chain file is a working file. Do not commit it unless the user asks. In a
Sarban workspace `docs/prompts/` is gitignored already; elsewhere the file
shows as untracked, so tell the user it is there.

## 6. Permissions and preflight

- Default to `permissions: auto` at chain level (steps run unattended).
- Use `permissions: bypassPermissions` only for steps that are purely
  read-only or where the user has explicitly approved destructive operations.
- Use `preflight:` when a step needs external services:
  - `gh` - GitHub CLI authenticated
  - `vpn` or `vpn=host:port` - VPN connected

## 7. Working directory

Steps start in the directory `claude-chain` is run from, normally the project
root.

- `cwd:` at chain level adds another directory to every step. A relative value
  is taken from the project root. In a Sarban workspace, a chain that works in
  one child repo sets `cwd: repos/<name>`.
- If the steps work in the project root, omit `cwd`.

## Devin backend

- `backend: devin` (chain level or per step) or `claude-chain <file> --devin`
  runs steps as detached `devin -p` sessions in bypass mode.
- `model`, `effort` and `permissions` are ignored for Devin steps. Use
  `devin_model:` with an id from `devin models list`.
- `cwd` is passed to the agent as a "Working directory for this task" line.
- Devin steps appear in `./sb agents` under the same chain name.
- `devin -p` cannot answer questions: prompts must be self-contained and must
  not ask the user anything.

## 8. Generate the file

Write the chain file to `docs/prompts/` following the naming convention above.
Run `claude-chain --preamble` to get the exact preamble text, and paste it
verbatim (including the `<!-- BEGIN/END -->` comment markers) into every step.

After writing the file, validate it:
- Confirm the H1, category, and chain-level metadata are present
- Confirm every step has the preamble (grep for `CHAIN-STEP-PREAMBLE`: the
  count of BEGIN markers must equal the step count)
- Confirm delimiters are exactly `-----[NEXT_PROMPT]-----`
- Confirm every step that changes files names its branch
- Run `claude-chain <file> --dry-run` to verify parsing

Report the file path and step count. The user launches the chain themselves
with `claude-chain <file>` (or `./sb chain <file>` in a Sarban workspace), run
from the project root - do not run it.
