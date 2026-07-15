# Fix: shareout chain dies when gather steps run on haiku

## Context

The payments-shareout chain (`docs/prompts/payments-shareout-2026-07-15-prompt.md`) failed on its first real run. Evidence from the failed background agent (`~/.claude/jobs/427a7686/`):

- Haiku repeatedly ended its turn mid-task — the job timeline shows the daemon nudging it with "continue" over ~20 minutes (the "randomly stopping" symptom).
- It then emitted a compound Bash command (`cd …` + scratch writes to `/tmp/be.txt` etc.) that `permissions: auto` could not auto-approve. The agent sat in `needs: approve Bash…`, ended in state `failed`, and steps 2–5 never launched.
- `claude-chain`'s `wait_for_agent` has no timeout for the `blocked` state — it spins forever on an unattended blocked agent.

The doc (`docs/investigations/payments-shareout-2026-07-prep.md`, 18KB) was mostly written before the death, confirming the gathering work itself is mechanical and doesn't need an LLM.

User decisions (via AskUserQuestion): move gathering into a **deterministic shell script**, and keep `permissions: auto` but add a **blocked-state timeout** to `claude-chain`.

## Changes

### 1. New script: `scripts/gather-shareout-data.sh`

Deterministic gatherer replacing chain steps 1–2. Follow `/cb:bash-fu` conventions and the workspace shell-script rules (POSIX tools, no `grep -P`, test `set -euo pipefail` + pipe interactions, **no writes outside the repo/$TMPDIR**, no `cd` — use `git -C`).

- Usage: `gather-shareout-data.sh [--since YYYY-MM-DD] [--out FILE]`
  - Defaults: `--since 2026-06-17`, `--out docs/investigations/payments-shareout-2026-07-prep.md`
- Overwrites the out-file with the H1 `Payments Monthly Shareout Prep — activity since <since>` plus an intro paragraph (window, author = `git config user.email`, note that chain steps append below).
- **Commits section** (`## Commits by repo`): for the top-level repo and each repo in `.claude/selected-repos.txt` (checkout at `repos/<name>`):
  - `git -C <path> fetch --all --quiet` — tolerate failure, record it in the doc
  - `git -C <path> log --all --no-merges --author="<email>" --since=<since> --date=short --pretty='%h %ad %s'`
  - Dedupe by hash (awk `!seen[$1]++`); H3 per repo with commits; one summary line listing zero-commit repos
- **PRs section** (`## Pull requests`): union of two searches, deduped by URL with `jq`:
  - `gh search prs --author=@me --owner=cloudbeds --created=">=<since>" --limit 200 --json url,repository,number,title,state,createdAt,closedAt`
  - Same with `--merged-at=">=<since>"` (catches PRs created before the window, merged inside it; results from this query are tagged merged)
  - Grouped by repo: title, number, state, created/merged dates, URL
- Prints summary counts (repos with commits, total commits, total PRs) to stdout so the wrapper agent can report them.
- `chmod +x`.

### 2. `scripts/claude-chain` — blocked timeout

- New option `--blocked-timeout S` (default `900`), documented in the header comment block and parsed with the other flags.
- In `wait_for_agent` (scripts/claude-chain:569): track when the agent first enters `blocked` (`blocked_since` epoch); reset the timer whenever the state is anything else. When blocked longer than the timeout:
  - print a loud message naming the agent and the pending approval,
  - stop the agent via the `claude agents` CLI (verify exact subcommand with `claude agents --help` at implementation time; if no stop subcommand exists, just abandon it and let the step be marked failed),
  - `return 1` so the step records `failed` and the chain moves on (or aborts under `--stop-on-fail`).
- Also print a one-time visible warning line the first time a step enters `blocked`, since `auto` mode can still prompt.

### 3. Restructure `docs/prompts/payments-shareout-2026-07-15-prompt.md` → 4 steps

Chain-level metadata unchanged (`permissions: auto`).

1. **Gather commits and PRs** — `model: sonnet`, `effort: low`. Prompt: run exactly `scripts/gather-shareout-data.sh --since 2026-06-17`, then read the doc, verify both sections exist, and report the counts. No free-form gathering; if the script fails, report stderr verbatim and stop. (Sonnet, not haiku, for the wrapper — the run showed haiku ends turns unpredictably even on short tasks; the cost difference at one command is negligible.)
2. **Extract current deck contents** — unchanged (sonnet / low), renumbered "step 2 of 4".
3. **Curate for upper management** — unchanged (opus / medium), renumbered.
4. **Propose deck changes** — unchanged (opus / high), renumbered.

Step 1's overwrite semantics intentionally discard the partial doc from the failed run.

## Files touched

- `scripts/gather-shareout-data.sh` (new)
- `scripts/claude-chain` (blocked timeout in `wait_for_agent`, arg parsing, header docs)
- `docs/prompts/payments-shareout-2026-07-15-prompt.md` (5 steps → 4; step 1 becomes a script wrapper on sonnet)

## Verification

1. `bash -n scripts/claude-chain scripts/gather-shareout-data.sh`
2. Run `scripts/gather-shareout-data.sh` directly; inspect `docs/investigations/payments-shareout-2026-07-prep.md` — both sections present, commit hashes/PR URLs real, zero-commit repos listed, stdout counts match doc contents.
3. `./cb chain docs/prompts/payments-shareout-2026-07-15-prompt.md --dry-run` — 4 steps parse with correct model/effort; regression-check an old chain file (`docs/prompts/paym-16872-2026-07-07-prompt.md --dry-run`).
4. Blocked timeout: verify by code review + a synthetic one-step chain with `--blocked-timeout 30` whose prompt forces an unapprovable action (only if we want a live proof; otherwise skip).
5. Real run: `./cb chain docs/prompts/payments-shareout-2026-07-15-prompt.md` and confirm all 4 steps reach `done` and the doc gains the deck-contents, shortlist, and proposed-changes sections.
