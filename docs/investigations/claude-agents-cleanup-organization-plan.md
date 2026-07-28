# Plan: Automated Cleanup & Organization of Claude Background Agents

**Date:** 2026-07-27 (v2: 2026-07-28, Andrew's decisions incorporated)
**Status:** IMPLEMENTED — Phases 0–4 complete on branch `cb-agents` (15 commits,
3683 lines across 18 files). Verified end-to-end 2026-07-28 (step 7 re-verification
confirmed all commands, tests, and artifacts). Two manual installs remain (launchd plist,
SessionEnd hook). See `claude-agents-implementation-handoff.md`.
**Session:** [AIW] [CLAUDE] Clean up claude agents

## Problem

The `claude agents` view has accumulated 162 background jobs (144 done, 13 zombie
"blocked"/"working" chain steps, 22 pinned including finished June work). Native tooling
offers only interactive cleanup (Ctrl+X delete, Ctrl+T pin, Ctrl+S group by state/dir) and
per-id `claude rm`. There is no automation for: date-stamped names, categories/tags,
chain-step clustering, custom filter/sort, or retention policies.

## Decisions (Andrew, 2026-07-28)

| # | Question | Decision |
|---|---|---|
| 1 | Dates in names? | **Display-only** for live jobs (date column/sort in our tool). Names get a date only at archive time (see #3). |
| 2 | Prefix format | *(delegated)* → **`YY-MM-DD [CAT] Title`** for archived jobs — date-first makes any alphabetical listing chronological, which is how archives are browsed; category browsing is served by dashboard filters. Live jobs: `[CAT] Title`, no date. |
| 3 | Retention | **Archive, don't delete**: after 30 days, move finished jobs to an archive folder; restorable; creation date prepended to job name at archive time. |
| 4 | Zombies | **Always confirm** before removing/stopping stale blocked/working jobs. |
| 5 | CLI vs TUI | **Interactive dashboard** is a core deliverable, not optional. |
| 6 | Categories | Seed list + **PSW, SLACK, JIRA**: AIW, CLAUDE, WCAG, PR, REVIEW, INSIGHTS, CHAIN, PSW, SLACK, JIRA, plus Jira-key auto-detection. |
| 7 | Scheduling | *(delegated)* → **standalone launchd** job (not the 8:15 briefing): keeps the deterministic archiver decoupled from a Claude-driven flow, and launchd runs missed jobs on wake (cron doesn't) — right for a laptop. |
| 8 | Auto-tagging | **100% deterministic** — regex rules only, no Claude fallback. |

## Facts Established (verified locally on Claude Code 2.1.198)

| Surface | Finding |
|---|---|
| `claude agents --json --all` | Scriptable list. Fields: `id`, `name`, `state`, `cwd`, `kind`, `sessionId`, `startedAt` (epoch ms). Only built-in filter: `--cwd`. No sort/group/tag flags. |
| `claude rm <id>` | Deletes a job + its worktree; transcript stays resumable. No bulk mode. Kept for zombie removal; retention uses archiving instead. |
| `claude --bg --name "<name>"` | Launch-time naming — fully scriptable. `claude-chain` already uses it (`"<Chain> [n/m] <step>"`). |
| Renaming existing jobs | **No `claude rename` subcommand exists** (full CLI help checked). Interactive only: `/rename`, Ctrl+R. Archive-time renames edit `state.json` after the job leaves Claude's view. |
| `~/.claude/jobs/<id>/state.json` | Rich metadata: `state`, `name`, `nameSource` (`user`/`auto`), `template` (`claude`=interactive-dispatched, `bg`=`--bg`-launched), `createdAt`, `updatedAt`, `tokens`, `cwd`, `sessionId`. Undocumented format — treat as read-mostly. |
| `~/.claude/jobs/pins.json` | Plain JSON array of pinned job ids. 27 entries, 5 orphaned. |
| Transcripts | Separate concern: `~/.claude/projects/<proj>/*.jsonl`, auto-pruned by `cleanupPeriodDays` (default 30). Jobs have **no** auto-retention. Archiving a job does not touch its transcript. |
| Hooks configured | User settings already wire Notification, PreToolUse, PostToolUse, Stop, SubagentStop, SessionStart, SessionEnd, UserPromptSubmit. |

**Phase 0 verification items (research agent never reported back):**
1. Whether any hook event can set/change a session name (no documented mechanism found;
   assume NO — naming levers are launch-time `--name` and state-file edits).
2. That moving a job dir out of `~/.claude/jobs/` cleanly removes it from the agents view,
   and moving it back restores it (high confidence — dirs are the store and `claude rm`
   deletes them outright — but must be tested from a user shell; this session's sandbox
   cannot write `~/.claude/jobs/`).
3. That editing `name` in an archived job's `state.json` round-trips safely on restore.
4. Recent changelog additions (>2.1.198) for the agent view.

## Existing Tooling Checked (per prefer-existing-tooling rule)

- **Native `claude agents`** — grouping only by state/directory; no tags, no retention, no archive. Doesn't fit alone.
- **Agent Deck** (~609★) — closest community fit: declarative groups, fuzzy/status filters, archive-with-undo. But SQLite-backed and only models sessions *it* launches; ignores existing `~/.claude/jobs/`. Borrow its grouping/archive UX, don't adopt.
- **CCSM** (claude-code-session-manager, ~6★) — sharpest cleanup (dry-run, reference-counted deletion) but no organizing UX. Borrow its safety patterns (dry-run default, explicit logs).
- **CCManager / Claude Squad / Crystal / Vibe Kanban / Conductor** — launchers, not organizers of pre-existing jobs.
- **craftzdog tmux-claude-session-manager** — proof that building on `claude agents --json` is viable.
- **Ecosystem consensus:** nothing organizes arbitrary existing background jobs; the norm is a thin custom tool over the state files. Matches our `./cb` pattern.

## Design Principles

1. **Sidecar metadata, not state mutation.** Tags/categories/original-names live in our own
   file (`~/.claude/aiw-agents-meta.json`), keyed by job id. `state.json` is only written
   at archive time (date prepend), after the job has left Claude's view.
2. **Deterministic everywhere.** Regex rules for categorization, launchd for retention,
   plain file moves for archive/restore. No Claude-driven steps (per decision #8).
3. **Nothing destructive without confirmation.** Retention archives (reversible);
   `claude rm` is used only for zombies and always behind an interactive confirm
   (decision #4).

## Proposed Architecture

### A. Naming convention (enforced at launch points)

```
Live:      [CAT] Title                        e.g.  [WCAG] Fix release on BENG
Chain:     <Chain> [n/m] Step                 (existing claude-chain format, kept)
Archived:  YY-MM-DD [CAT] Title                (date = createdAt, prepended at archive time)
```

Category registry (`.claude/agent-categories.txt`): AIW, CLAUDE, WCAG, PR, REVIEW,
INSIGHTS, CHAIN, PSW, SLACK, JIRA. Jira issue keys (`[A-Z]+-\d+`) auto-detected as
categories without registry entries.

### B. Archive model (replaces delete-based retention)

- Archive dir: `~/.claude/jobs-archive/<id>/` — same layout as live job dirs, outside
  the path Claude reads, so archived jobs vanish from `claude agents`.
- `cb agents archive <id>|--older-than 30d`: move dir; prepend `YY-MM-DD ` (from
  `createdAt`) to `name` in the archived `state.json`; record `{id, originalName,
  archivedAt, tags}` in the sidecar; append to `~/.claude/aiw-agents-archive.log`.
- `cb agents restore <id>`: move dir back, restore `originalName` from sidecar.
- Eligibility: `state` ∈ {done, failed, stopped} AND `updatedAt` > 30 days AND not pinned
  AND not tagged `keep`.
- Transcripts untouched — archived jobs' sessions stay resumable subject to
  `cleanupPeriodDays`.

### C. Command surface: `cb agents` (dashboard) + `cb agents-cli` (subcommands)

**`cb agents`** (bare, no subcommand) opens the interactive dashboard directly —
**core deliverable.** Interactive TUI: live table (date, state, category, chain cluster,
pin, name), fuzzy filter, group-collapse for chains, sort toggles
(date/name/category/state), bulk-select → archive / tag / unpin / rm-zombie (confirm
prompts). fzf-based like claude-chain's picker, or Python/Textual — pick during
implementation.

**`cb agents-cli <sub>`** carries the non-interactive/scriptable commands (bare
`cb agents-cli` prints usage). This split keeps the human entry point one word while
scripts and launchd call an interface that will never grow a TTY dependency.

| Command | Behavior |
|---|---|
| `cb agents-cli list` | Non-interactive table. Flags: `--tag`, `--state`, `--since/--before`, `--chain`, `--sort`, `--group`, `--archived`. |
| `cb agents-cli tag <id> <tags…>` / `tag --auto` | Sidecar tags; `--auto` = regex categorizer over untagged jobs (deterministic only). |
| `cb agents-cli archive / restore` | As in section B. `--dry-run` default for bulk archive. |
| `cb agents-cli zombies` | List stale "working"/"blocked" jobs (e.g. the July 17–21 PAYM-16872 chain steps); stop + `claude rm` **only after per-run confirmation** — never scheduled. |
| `cb agents-cli pins` | Show pins; prune orphaned pins.json entries; unpin finished jobs (confirm). |
| `cb agents-cli doctor` | Validate assumed schema of `claude agents --json` + `state.json`; fail loudly if a CC update shifts fields. |

Chain clustering: rows matching `^(.*) Chain \[(\d+)/(\d+)\]` (plus `template=bg`) collapse
into one group line `▸ PAYM-16872 Moradainn Audit Chain (9 steps: 7 done, 2 blocked)`.

### D. Launch-point integration

- `claude-chain`: optional category from chain-file frontmatter added to `--name`
  (no date — dates are display-only for live jobs per decision #1).
- New thin wrapper `cb bg "<name>" <prompt…>` → `claude --bg --name "[CAT] name"`,
  auto-tagging the sidecar at launch (id is known at dispatch).
- Interactive sessions named by hand: categorized retroactively by `tag --auto`.

### E. Hooks (bookkeeping only)

- **SessionEnd/Stop hook**: append `{id, name, cwd, endedAt}` to the sidecar — insurance
  against state.json format drift and cheap completion timestamps.
- **SessionStart hook** (optional): one-line reminder of the `[CAT] Title` convention so
  Claude-chosen names conform.
- Hooks cannot rename (Phase 0 re-confirms); naming lives at launch points + archive time.

### F. Scheduled retention — standalone launchd

`~/Library/LaunchAgents/com.aiw.agents-archive.plist` → runs
`cb agents-cli archive --older-than 30d --yes` + `agents-cli tag --auto` daily; missed runs execute on
wake. Writes a dated log; never touches pinned/`keep` jobs; never runs `zombies` or any
`claude rm` (those are interactive-only per decision #4).

## Phases

| Phase | Scope | Effort |
|---|---|---|
| **0. Verify** | From a normal shell: dir-move archive/restore round-trip on one done job; state.json name edit; hook-rename question; changelog >2.1.198. One-time supervised sweep: archive the ~149 finished jobs, confirm-rm zombies, prune pins. | ~30–45 min |
| **1. Core CLI + data layer** | Sidecar store, categorizer, `cb agents-cli` with `list/tag/archive/restore/zombies/pins/doctor`, chain clustering. | Small (~400–500 lines) |
| **2. Dashboard** | Bare `cb agents` opens the TUI with bulk ops (core deliverable per decision #5). | Medium |
| **3. Launch integration** | claude-chain category frontmatter, `cb bg` wrapper, category registry. | Small |
| **4. Automation** | launchd plist + SessionEnd bookkeeping hook. | Small |

## Risks / Notes

- `state.json` and `claude agents --json` are undocumented; `cb agents doctor` guards
  against silent breakage after CC updates.
- Archive moves only touch terminal jobs, so no daemon race; pins.json edits re-read
  after write.
- If a future CC update adds native archiving/tags (Phase 0 changelog check), fold in and
  shrink our layer accordingly.
- This session's sandbox can't write `~/.claude/jobs/` — the tool runs from Andrew's
  shell / launchd, which has no such restriction.
