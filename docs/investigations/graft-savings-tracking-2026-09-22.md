# Graft in ai-workspace: everything learned, 2026-09-15 to 2026-09-22

Thread dump from one background job. It started as "fix the review comments on PR #23"
and ended as "is graft actually doing anything here". Written so a later session can pick it
up cold. Facts are dated; the state section at the bottom is as of 2026-09-22.

## 1. What graft is and how this workspace runs it

`@nanonets/graft` builds a code graph (one markdown node per symbol with a `file:line` span,
plus a who-calls-what wiring graph). A query answers from the graph instead of reading whole
files, and every retrieval prints a header `[graft] tokens saved ≈ N (P%) ...` estimating how
many tokens the caller would have spent reading the covered files in full.

ai-workspace runs it in graft's **workspace mode rooted at `repos/`**: each selected repo is
its own child graph. Child graphs are redirected out of the repos into `graft/children/<name>/`
by a patch-package hunk on `dist/context/node-file.js` that teaches `contextDirFor` a
`GRAFT_CONTEXT_MAP="<ws>/repos=<ws>/graft/children"` env var. `repos/` itself maps to
`graft/children/_workspace/`. `repos/` stays gitignored and no child working tree is touched.

Only `scripts/graft/only-dirs.conf` subdirectories are indexed per repo (`./cb graft dirs`).
Everything real goes through `./cb graft <cmd>` (wraps `scripts/graft-index.sh`). A Bash
guardrail (`scripts/hooks/bash-guardrails.sh`) blocks bare `graft` / `npx graft` inside
Claude's shell because an unguarded run at `repos/` would index every clone, not the selection.

Package version: pinned to exactly `0.18.0` (was `^0.18.0`). The patch file is
`patches/@nanonets+graft+0.18.0.patch`, applied on `postinstall`.

## 2. PR #23 review fixes (2026-09-15)

PR: https://github.com/cloudbeds/ai-workspace/pull/23, branch `feat/graft-federation-mode`,
merged as `39be836`. Five bot comments, all resolved:

| Comment | File | Fix | Commit |
|---|---|---|---|
| CodeQL: shell command built from env values | `tests/graft-index/generate-graft-index.test.ts` | Pass `fixtureDir`/`SETUP` via `_FIXTURE_DIR`/`_SETUP_SH` env vars instead of interpolating into the bash string | c8569b1 |
| Unblocked: stale sentinel path | `scripts/setup/setup.sh:1008` | `graft/.graph/wiring.json` -> `graft/children/_workspace/workspace.json` (old path is deleted by `cleanup_legacy_artifacts`) | c8569b1 |
| Unblocked: same | `scripts/regenerate-context.sh:99` | same | c8569b1 |
| Unblocked: hardcoded `BAKED` nvm path | `.claude/helpers/graft-hooks.cjs` | removed (later: file deleted entirely, see section 5) | f8c3bd0 |
| Unblocked: same | `.claude/helpers/graft-statusline.cjs` | same | f8c3bd0 |

Also deleted `tests/hooks/graft-grep-nudge.test.ts`: it tested a grep-nudge feature that the
revert commit `e1bb4b3` had removed from the shim, leaving the test orphaned.

## 3. Savings tracking: what was added (2026-09-16)

The package already tracks per-session metrics in `<GRAFT_DIR>/.cache/session/<session_id>.json`:
`graftReads`, `sourceReads` (Read/Grep/Glob), `savedTokens` (sum of `[graft] tokens saved`
headers seen by the `tool-savings` PostToolUse hook), `inputTokensBilled` and `inputCostMicros`
(sampled from the transcript at Stop), `graftTurns`, `nudges`, `lastQuery`. Files are never
deleted; after 2h idle a `summarized: true` flag is set for graft's telemetry rollup.

Added on top:

- `./cb graft savings` (`cmd_savings` in `scripts/graft-index.sh`): reads every session file
  from `graft/children/_workspace/.cache/session/` and the legacy `graft/.cache/session/`,
  dedupes by id, prints per-session `Billed / Saved / % / gReads / sReads` and a total.
  `%` is `saved / (billed + saved)`. Numbers formatted with `printf "%'d"` (macOS-safe).
- `./cb graft stats`: passes through to graft's own latest-session readout.
- `run_graft_query` in `graft-index.sh`: like `run_graft` but also exports
  `GRAFT_DIR=graft/children/_workspace` so query commands (`ask`, `grep`, `callers`, `stats`)
  read and write session state in the workspace dir, not a non-existent `repos/graft/.cache`.
  `build` deliberately does not set it (per-child cache writes must not be redirected).
- `cleanup_legacy_artifacts` now copies any `graft/.cache/session/*.json` into the workspace
  session dir before deleting the root cache, so history from stray root processes is kept.
- patch-package hunk on `dist/graph/workspace.js` (`federateAsk`): upstream drops the savings
  baseline when fusing results across children, so workspace-mode `ask` never printed the
  header. The hunk computes `result.saved` from the **displayed** hits (file sizes looked up
  in the owning child's graph), so `ask` now prints `[graft] tokens saved ≈ ...` first.
  Verified: scoped ask reports the same 7 files a standalone child ask reports.
- `docs/reference/graft.md`: single human-readable reference (commands, cross-repo queries,
  upkeep, savings, wiring drift, MCP). Linked from CLAUDE.md's reference table.

Which tools feed the number: `grep`, `callers` (CLI and MCP `graft_find_all` /
`graft_trace_calls`) always; CLI `ask` only via the local patch; MCP `graft_find_code` never
(upstream `formatAsk` in the MCP path has no header); `skeleton` and `map` rarely (tiny
output). The header text is also what tells Claude to end a reply with the
`🌱 graft saved ~N tokens` tally. No header, no tally.

## 4. Root cause of "Is graft actually working?" (2026-09-16)

Symptoms: no end-of-reply tally, `./cb graft stats` said `no session recorded yet`,
`savedTokens` was 0 in every session file, and the two shims kept reverting to a version with
`const BAKED = "/Users/andrew.faulkner/.nvm/.../dist/claude"` (commits `5044ad2`, `d5ce286`
have plausible "fix" messages but are that rewrite captured by an auto-commit).

Cause, in layers:

1. graft's `reconcileWiring` (runs at every session start and MCP boot, `dist/upkeep.js`)
   re-runs `init` whenever its version stamp (`<cacheDir>/wiring-stamp.json`) is missing or
   stale. Init rewrites `.claude/helpers/graft-hooks.cjs` and `graft-statusline.cjs` from a
   template with a machine-specific `BAKED` path, re-merges its hook blocks into
   `.claude/settings.json`, and resets `.mcp.json`'s graft entry to `{"command":"graft"}`.
   It recognises a repo as "wired" by the literal string `graft-hooks.cjs` in a settings entry
   or the presence of that file (`isGraftEntry` in `dist/hosts/config-write.js`).
2. `./cb graft build` deletes `graft/.cache` at the root as a legacy artifact, which deletes
   the stamp, so the next stock process rewrites everything again. Loop.
3. What supplied the stock process: `graft init` had once been run with its default
   `global: true`. That wrote **user-level** wiring: `~/.claude/helpers/graft-hooks.cjs`, five
   hook blocks in `~/.claude/settings.json`, and `mcpServers.graft = {"command":"graft"}` in
   `~/.claude.json`. Those run in every Claude session on the machine at the project root with
   no federation env: they build a ~100-node graph of ai-workspace itself under `graft/`, write
   session files to `graft/.cache/session/`, start one stock `graft mcp` per session (10 were
   alive at once), and trigger the rewrite in (1). The repo-level `.mcp.json` had also been
   reset to the stock shape by the same mechanism.

Why savings were 0: stock shims send `tool-savings` records to the root `graft/.cache/session/`
while the statusline/stats read `graft/children/_workspace/`. Split state, nothing lined up.

## 5. Making it less brittle (2026-09-16, committed as 8f9f9d9, 1bb4b58, 80db1d9)

Andrew's verdict on the first fix: "I don't trust this. It feels brittle." Agreed. Options
offered: (1) move the env out of the shims so graft has nothing to rewrite, (2) pin + test,
(3) upstream the two seams, (4) shrink surface. He picked 1 and 2.

Done:

- **Wiring moved where graft does not look.** `scripts/graft/claude-hook.sh` exports the
  federation env (`CLAUDE_PROJECT_DIR=<ws>/repos`, `GRAFT_DIR=<ws>/graft/children/_workspace`,
  `GRAFT_CONTEXT_MAP`, `GRAFT_NO_GITIGNORE=1`, `GRAFT_NO_IGNORE=1`,
  `GRAFT_TEST_SYNC_RUN=<ws>/.claude/helpers/graft-sync-run.mjs`) and execs
  `scripts/graft/graft-entry.cjs`, which loads `hooks.js` or `statusline.js` from the installed
  package via `.claude/helpers/graft-resolve.cjs` (no machine paths). All five graft hooks in
  `.claude/settings.json`, the `subagentStatusLine`, and `.claude/statusline.sh` go through it.
  Both template shims were deleted. With no `graft-hooks.cjs` anywhere in the repo, graft
  treats it as unwired for Claude and leaves `settings.json`, `.mcp.json`, and our files alone.
  Confirmed: the session-start banner now says it refreshed wiring for
  `agents, antigravity, hermes` only, not `claude`.
- **Pinned and tested.** `@nanonets/graft` pinned to `0.18.0` in `package.json` and the lock.
  `tests/graft-wiring/unit.test.ts` (8 tests, vitest project `graft-wiring`): no shim where
  graft looks, every hook event routed through the wrapper, wrapper exports the full env, entry
  has no `BAKED`/`/Users/`, version matches the patch filename and the lock, patch applied
  (`GRAFT_CONTEXT_MAP` in node-file.js, `savedForHits` in workspace.js), `.mcp.json.example`
  in workspace shape (`npx graft mcp repos` + env).
- **Drift warnings.** `scripts/hooks/graft-selection-check.sh` (SessionStart) prints one line
  if it finds stray repo-level wiring (shim files, or `graft-(hooks|statusline).cjs` in
  settings.json) and one line each for the user-level pieces (`graft-hooks.cjs` in
  `~/.claude/settings.json`, `mcpServers.graft.command == "graft"` in `~/.claude.json`).
  `tests/graft-index/hook.test.ts` now sets `HOME` to the fixture so the real home does not
  leak into the test.
- Local `.mcp.json` repaired from `.mcp.json.example` (same jq as setup's
  `ensure_mcp_graft_entry`). `.mcp.json` is gitignored and per-machine.
- Memory note: `project_graft-wiring-drift.md`.

Still brittle by design (known, accepted for now): the patch-package hunks break on any graft
upgrade; the `GRAFT_TEST_SYNC_RUN` seam is a test hook in graft; four places
(wrapper, `graft-index.sh`, `graft-mark-dirty.cjs`, `.mcp.json`) each spell the same env.
Upstream asks that would remove most of it: read federation settings from a config file, and
carry the savings baseline through `federateAsk`. A context-map issue was already filed
upstream (`docs/reference/graft-upstream-context-map-proposal.md`).

## 6. State as of 2026-09-22

Repo side, all committed and green (`tests/graft-wiring` 8/8, graft suites 60/60):
`.claude/helpers/` holds only `graft-mark-dirty.cjs`, `graft-resolve.cjs`, `graft-sync-run.mjs`.
`scripts/graft/` holds `claude-hook.sh`, `graft-entry.cjs`, `generate-bridge-nodes.mjs`,
`mcp-smoke.mjs`, `only-dirs.conf`. `.mcp.json` graft entry is the workspace shape.

**User level, NOT yet cleaned up** (I did not edit files under `~`; the commands were handed to
Andrew and are in `docs/reference/graft.md`): `~/.claude/settings.json` still has 5 hook blocks
naming `~/.claude/helpers/graft-hooks.cjs`, and that shim still exists. `mcpServers.graft` in
`~/.claude.json` WAS removed. Evidence the stock hooks still run at the root: `graft/INDEX.md`
and `graft/.graph/wiring.json` (113 nodes) regenerated at 2026-09-22 01:43, and
`graft/.cache/wiring-stamp.json` rewritten at 05:36 with `hosts: [agents, antigravity, hermes]`.
The session-start warning for this does fire (verified with `bash -x`). Removal:

```
jq '.hooks |= with_entries(.value |= map(select(((.hooks // []) | any(.command // "" | tostring | contains("graft-hooks.cjs"))) | not)))' \
  ~/.claude/settings.json > /tmp/settings.json && mv /tmp/settings.json ~/.claude/settings.json
rm ~/.claude/helpers/graft-hooks.cjs
```
Then restart Claude Code. Any future `graft init` must use `--no-global`.

**Usage numbers, `./cb graft savings`, 2026-09-22:**

| Sessions | Billed input tokens | Saved | % | graft reads | source reads |
|---|---|---|---|---|---|
| 124 | 787,737,718 | 11,121 | 0.0% | 8 | 390 |

Only 2 of 124 sessions have any graft reads (b600816c: 1 read, 0 saved; df06db15, the session
that did this work: 7 reads, 11,121 saved). `graftTurns` total 3. Recording only became
correct on 2026-09-16, so the pre-fix sessions are undercounts for savings but their
`sourceReads` are real. In the six days since the fix, no session used graft.

Caveats on those numbers: `savedTokens` is graft's own estimate (whole-file baseline minus
pack size, ~4 chars/token). `inputTokensBilled` counts every input token including cache
reads, so `%` against it is a floor. `sourceReads` counts Read/Grep/Glob calls, not tokens.
MCP `graft_find_code` calls print no header, so they count as `graftReads` but add 0 saved.
Sessions from before 2026-09-16 that ran through stock shims recorded to the root dir; those
were migrated but their `savedTokens` are 0 because the header was never parsed then.

## 7. Open questions this dump exists to answer

- How to track graft's savings over time (per day/week, per session, per tool) rather than a
  single cumulative table.
- Whether graft's presence is worth its cost here: the hook overhead on every tool call,
  the SessionStart context it injects, the patch and version pin, the drift risk, and the
  attention it has consumed, against savings that are so far near zero because it is
  barely used.
- Whether low use is a wiring problem (MCP server was serving the wrong graph until
  2026-09-16; user-level hooks still active), a discoverability problem (Claude reaches for
  Grep/Read first despite the `graft-first` rule), or a fit problem (the tasks in this
  workspace do not need code retrieval).

Files to read for detail: `docs/reference/graft.md`, `scripts/graft-index.sh`
(`cmd_savings`, `run_graft_query`), `scripts/graft/claude-hook.sh`,
`tests/graft-wiring/unit.test.ts`, `.claude/rules/graft-first.md`, `.claude/skills/graft/SKILL.md`,
`docs/investigations/graft-workspace-integration-plan-2026-09-10.md`,
`graft/children/_workspace/.cache/session/*.json` (raw data).
