---
name: prep-shareout
description: >
  Prepare the payments monthly shareout: deterministically gather the current
  developer's commits and PRs since the last shareout, read the WIP Google
  Slides deck, and produce a curated, management-friendly list of proposed
  deck changes — all via a chained background-agent pipeline (./cb chain).
  TRIGGER when: user wants to prep the monthly shareout/showcase, gather
  their changes for the shareout, or update the monthly payments deck.
when_to_use: >
  prep the shareout, monthly shareout, payments showcase, shareout prep,
  monthly showcase deck, what did we ship this month, prepare shareout slides
argument-hint: "[since-date YYYY-MM-DD] [deck-url]"
---

# Prep Monthly Shareout

Runs a 4-step background-agent chain that builds a shareout prep doc: raw
commits + PRs (deterministic script), current deck contents, a shortlist
curated for non-technical upper management, and concrete proposed deck edits.
The deck itself is NEVER edited — the output is a proposal doc for the human
to apply.

Everything is scoped to the **current developer**: commits match
`git config user.email`, PRs match the authenticated gh user (`--author=@me`).
Never substitute a hardcoded name or email.

## 1. Resolve inputs

From `$ARGUMENTS` (in any order):

- **since-date** (`YYYY-MM-DD`) — the date of the last shareout. If missing,
  ask the user; do not guess a "30 days ago" default, the cadence is anchored
  to the last shareout.
- **deck-url** — the Google Slides URL for this month's WIP deck. If missing,
  ask the user (it is a new file each month and cannot be defaulted).
  Extract `DECK_ID` from the URL (the segment after `/presentation/d/`).

Then resolve and **echo the identity that will be captured** before doing
anything else, so the user can catch misconfiguration:

```bash
git config user.name && git config user.email
```

Set `DEVELOPER` to `Name <email>` from that output. (`gh api user` may fail
in the sandbox — that is fine; the PR search uses `@me` and needs no
username.) If the user mentions they commit under additional emails, pass
each as an extra `--email` flag in the step-1 command when rendering the
template.

Set `DOC_PATH` to `docs/investigations/payments-shareout-<YYYY-MM>-prep.md`
using the current month.

## 2. Render the chain file

Read `chain-template.md` (in this skill's directory) and write it to
`docs/prompts/payments-shareout-<today's YYYY-MM-DD>-prompt.md`, replacing
every placeholder:

| Placeholder | Value |
|---|---|
| `{{SINCE}}` | since-date |
| `{{DECK_URL}}` | deck URL |
| `{{DECK_ID}}` | Drive file ID |
| `{{DOC_PATH}}` | doc path from step 1 |
| `{{DEVELOPER}}` | `Name <email>` |

Use the Write tool for the rendered file (not sed — the URL contains
slashes). Keep the `-prompt.md` suffix so `./cb chain-pick` discovers it.

Each template step begins with the standard chain-step preamble block
(source: `docs/prompts/chain-step-preamble.md`). Render it verbatim — do not
trim, paraphrase, or renumber it.

## 3. Validate, then launch

```bash
./cb chain docs/prompts/payments-shareout-<date>-prompt.md --dry-run
```

Confirm 4 steps parse with models sonnet/sonnet/opus/opus. Then launch the
real run **as a background task with the sandbox disabled** — `claude --bg`
must create `~/.claude/jobs/<id>/`, which the Bash sandbox blocks (EPERM):

```bash
./cb chain docs/prompts/payments-shareout-<date>-prompt.md
```

Known behaviors while it runs (all by design — do not "fix" them):

- Step 1 re-runs `scripts/gather-shareout-data.sh` inside the step agent's
  own sandbox, where `gh` may fail to read its config; the script degrades
  gracefully and records the gap in the doc. If PR data is missing
  afterwards, run the script once yourself (unsandboxed) and relaunch with
  `--start-from 2`.
- Step 2 tries the Google Drive MCP first and falls back to the `/pinchtab`
  skill (never claude-in-chrome — background agents have no attended Chrome
  session); if both fail it notes that in the doc and continues.
- A step blocked on a permission prompt auto-fails after the chain's
  `--blocked-timeout` (default 900s) instead of hanging.
- If a step fails, fix the cause and resume with `--start-from N` — earlier
  steps' output lives in the doc, not in agent memory.

## 4. Verify and report

When the chain completes, verify `DOC_PATH` contains all five H2 sections:
`Commits by repo`, `Pull requests`, `Current deck contents`,
`Shortlist for shareout`, `Proposed deck changes`. Then report to the user:

- the doc path
- commit/PR counts and any degradation notes recorded in the doc
- the executive summary from the `Proposed deck changes` section

Do not edit the Google Slides deck, and do not close out any related Jira
tickets — the human applies the proposals.
