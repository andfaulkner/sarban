# Graft in ai-workspace: initialization and configuration plan

Date: 2026-09-10. Branch: `feat/graft-init`. Graft: `@nanonets/graft` 0.16.0 installed locally, 0.18.0 is latest.

## Goal

Make graft index the repos the developer selected (not just the workspace's own scripts), give it a
usable notion of how those repos connect, and keep the index in step with the selection without
anyone remembering to run it.

## What is true today

1. **Only the workspace's own code is indexed.** `graft/INDEX.md` lists 116 cards, all under
   `scripts/` and `tests/`. Nothing under `repos/` is in the graph.
2. **Why:** graft enumerates files with `git ls-files --cached --others --exclude-standard`
   (`node_modules/@nanonets/graft/dist/ingest/fs.js:148`). The workspace `.gitignore` is deny-all
   (`*`), so `repos/` is ignored and never listed. On top of that, nested git clones are excluded by
   default; `graft build --follow-nested-repos` is needed to fold them into one graph.
3. **The `graft` binary on PATH is broken.** `~/.nvm/.../bin/graft` points at a half-installed
   global package (no `package.json`, `dist/` holds only `ai/` and `graph/`). The working copy is
   the workspace devDependency at `node_modules/@nanonets/graft` (0.16.0). The hooks and statusline
   already resolve that copy via `.claude/helpers/graft-resolve.cjs`, so they work. The MCP server
   does not: `.mcp.json` runs `graft mcp` and fails with `ENOENT`.
4. **The Claude Code wiring is in place and customised.** `.claude/settings.json` carries the graft
   hook blocks (SessionStart, UserPromptSubmit, PostToolUse, Stop), `.claude/statusline.sh` folds in
   graft's statusline, and `.claude/helpers/graft-hooks.cjs` / `graft-statusline.cjs` are hand-fixed
   shims (commit `48e00df`). `graft init --dry-run` would overwrite all of them plus
   `.claude/skills/graft/SKILL.md` and `.mcp.json`.
5. **Cross-repo links are invisible to graft's resolver.** `resolveImport`
   (`dist/graph/resolve.js:479`) only resolves specifiers starting with `.`. Every cross-repo import
   in this ecosystem is a bare specifier: a federation alias (`mfdCommon/...`,
   `mfdCommonPermissions/...`) or an npm package (`@cloudbeds/ui-library`,
   `@cloudbeds/mfd-common-mocks`). Counts of `mfdCommon` imports alone: mfd-manage 2,155,
   mfd-heads-and-beds 1,871, mfd-folio 1,689, mfd-payments 1,531, mfd-core 641. None become edges.
   Upstream tracks this as trailhq/Graft#347 (path aliases and workspace packages), opened
   2026-09-10.

## What the experiments showed

Run in a throwaway root under `tmp/graft-exp/` (deleted after; the commands below recreate it).
Copies of `mfd-remotes`, `mfd-modules`, `mfd-common-permissions`, `mfd-common`, `mfd-core` were
placed under `repos/` of a fresh git repo with the same deny-all `.gitignore`.

| Test | Result |
|---|---|
| Deny-all `.gitignore` + `--follow-nested-repos` | Nested repos absent. Only the root file indexed. |
| Add `!repos/` and `!repos/*` to `.gitignore`, same flag | All nested repos indexed as one graph. Each repo becomes a scope: hits carry `[repos/mfd-common/]`, `--in repos/mfd-modules/` narrows, `graft map` groups per repo. `git status` shows one extra line: `?? repos/`. |
| `--only-dir repos/mfd-modules --only-dir scripts` | Only those paths indexed. The whitelist is saved in `graft/.cache/fingerprint.*.json` (`onlyDirs`) and honoured by the auto-refresh path (`dist/graph/refresh.js:195`). It is not in `.graft/config.json`, so deleting `graft/` loses it. |
| Scale, 7,228 files (5 repos) | Cold build 51 s. `wiring.json` 39 MB, `.cache/` 164 MB, `graft/` 232 MB. `graft ask` 0.8 to 1.0 s, 696 MB RSS. |
| `graft grep "mfdCommon/"` | 643 hits across 192 files in the consumer repos. Exhaustive cross-repo consumer discovery works as text search even though there are no edges. |
| Hand-written node `graft/xrepo-*.md` (frontmatter `name`, `slug`, `type: concept`, body prose) | Ranked first by `graft ask` for a matching question. Survived a full `graft build`. `ask` reads any top-level `graft/*.md` (`dist/ask/ask.js:47`); the card pruner only touches subdirectories (`dist/graph/cards.js:112`). |

Selected-repo source file counts (ts/tsx/js/jsx/php, excluding node_modules, vendor, dist): mfd
27,224; bookingengine-front 4,963; gx-whistle-guest 4,136; mfd-common 3,814;
payment-sdk-workspaces 3,618; mfd-manage 2,476; mfd-core 2,368; mfd-folio 1,729;
mfd-heads-and-beds 1,641; mfd-payments 1,041; mfd-nextgen-components 909; the other 11 repos
under 250 each. Total about 55k. Inside mfd: `classes/` 8,160, `tests/` 4,558, `application/`
3,522, `public_accessa/` 3,418, `symfony-flex/` 3,092, `cloudbeds-sdk/` 2,117,
`tests-phpunit11/` 1,196, `tests-api/` 936, `migrations/` 157.

Linear extrapolation to 55k files: cold build about 6 minutes, `wiring.json` about 300 MB, `graft/`
about 1.7 GB, `graft ask` 5 to 8 s and several GB RSS. The per-prompt hook budget is 15 s and the
post-edit hook loads `wiring.json` on every Edit. That is too heavy without trimming. Step 4 below
measures the real numbers and trims to a target.

## Decisions

1. **One graph at the workspace root, `--follow-nested-repos`.** Not graft's "workspace federation"
   mode. Federation mode writes a `graft/` into every child repo (dirtying company checkouts unless
   each gets a `.git/info/exclude` entry), indexes all 59 clones under `repos/` with no way to limit
   to the selection, and still gives no cross-child edges. The single graph stays in the root
   `graft/` (already gitignored), takes `--only-dir` for selection, and is what the installed hooks
   already query.
2. **Re-admit `repos/` in `.gitignore`.** Add `!repos/` and `!repos/*` under the deny-all rule, and
   add `/.graft/` so graft does not append it itself. Cost: `?? repos/` appears in `git status`, and
   `git add -A` / `git add .` would stage every nested clone as a gitlink. Mitigate with two
   deterministic guards: `scripts/hooks/pre-commit-guard.sh` refuses a commit whose index holds any
   mode `160000` entry, and `scripts/hooks/bash-guardrails.sh` blocks `git add` commands that
   target `repos/`, `-A`, `--all`, or `.` at the workspace root. `CLAUDE.md` already forbids
   Claude running `git add`. Nothing else can un-ignore `repos/`: `.git/info/exclude` and
   `core.excludesFile` have lower precedence than the root `.gitignore`, and symlinked children are
   listed by git as files, not nested clones.
3. **The selection drives `--only-dir`.** A deterministic script computes the whitelist from
   `.claude/selected-repos.txt` plus the workspace's own indexable paths (`scripts`, `tests`,
   `cb`), applies per-repo subtree overrides from a committed config for big repos, and always
   passes the full flag set to `graft build`. Repos outside `repos/` (the `REPO_SOURCES` external
   case, `.claude/selected-repo-paths.txt`) cannot be nested clones of the workspace, so they are
   reported as "not indexable" rather than silently skipped.
4. **Rebuild whenever the selection changes.** Yes, do this. A cold build is minutes but re-runs
   replay unchanged files from `graft/.cache/extract.*.json`, so a selection change costs roughly
   the new repos only. Three triggers: `./cb setup` (after `generate_repo_list`, when
   `REPOS_LIST_CHANGED` or no graph exists), `./cb regenerate-context --graft`, and a SessionStart
   nudge that compares the fingerprint's `onlyDirs` with the computed set and prints one line when
   they differ. The nudge is a stat and a string compare, no build in the hook.
5. **Cross-repo connections come from generated bridge nodes, not from graft's resolver.** Graft
   cannot make the edges (decision 5 of "what is true"). Instead, a deterministic generator writes
   `graft/xrepo-*.md` concept nodes after every build: one per federation provider (its `exposes`
   with `file:line` into its webpack/rsbuild config, its remote aliases, and consumer repos with
   import counts from ripgrep), one per `@cloudbeds/*` package owned by a selected repo (from
   `package.json` `name`, with consumer counts), one roster node (repo, one-liner, base branch,
   scope prefix), and one pointer node to the LLM-generated integration map and
   `docs/reference/api-route-map.md`. Each node ends with the recipe an agent should run next
   (`graft grep "mfdCommon/<Module>"`, `graft ask ... --in repos/<name>/`). When upstream #347
   lands, add alias configuration and re-evaluate; the bridge nodes stay useful either way.
6. **No `--deep` for now.** It summarises every indexed file with an LLM (`dist/context/build.js`),
   so 45k files is tens of thousands of calls, and it needs `GRAFT_PROVIDER` / `GRAFT_API_KEY`.
   Leave the env block documented in `.env.example` as opt-in for a scoped run later.
7. **Standardise on the local devDependency.** Upgrade `@nanonets/graft` to `^0.18.0` in
   `package.json`, remove or repair the broken global, and run graft everywhere as `npx graft`
   (MCP: `"command": "npx", "args": ["graft", "mcp"]`, the same shape puppeteer already uses in
   `.mcp.json`). Keep the customised shims; they import `hooks.js` / `statusline.js` from whichever
   installed package is newest, so the logic upgrades with the package. Review
   `graft init --dry-run` output after the upgrade and port only the deltas that matter.

## Implementation steps

Each step is one chain step. Acceptance criteria are what the step must show before appending its
status section to this document. Step 1 creates `feat/graft-workspace-init` off `feat/graft-init`;
every step commits its own files on that branch (explicit paths, never `git add -A`), nothing is
pushed, and Andrew opens the PR with `/create-pr` at the end.

### Step 1: tooling baseline

- `npm i -D @nanonets/graft@latest` at the workspace root (proxy env vars stripped, same as
  `install_pinchtab` does). `npx graft version` prints 0.18.x.
- Fix the global: `npm rm -g @nanonets/graft` then either leave it removed or
  `npm i -g @nanonets/graft@latest`. `command -v graft` must either resolve to a working binary or
  to nothing. Record which.
- `.mcp.json` and `.mcp.json.example`: graft server becomes `npx graft mcp` with `"type": "stdio"`.
  Verify with `claude mcp list` (or a fresh session) that `graft` connects and `graft_repo_map`
  answers.
- `npx graft init --dry-run --no-agents`: diff each listed file against the working tree. Port
  changes to `.claude/skills/graft/SKILL.md` if the template changed. Do not overwrite
  `.claude/helpers/*.cjs` or the hook blocks in `.claude/settings.json`; note any hook the new
  version adds and add it by hand if useful.
- Acceptance: `npx graft version` 0.18.x, MCP connects, `./cb test` passes, SessionStart no longer
  prints the upgrade nag.

### Step 2: make nested repos visible to git enumeration, safely

- `.gitignore`: after `*`, add a block:
  ```
  # Nested repo clones stay untracked, but must be visible to `git ls-files --others`
  # so graft can index them. Never `git add` them (pre-commit-guard refuses gitlinks).
  !repos/
  !repos/*
  # graft's local build settings and graph cache — regenerable, never committed.
  /.graft/
  /graft/
  ```
  (fold the existing `/graft/` line into this block).
- `scripts/hooks/pre-commit-guard.sh`: before allowing a `git commit`, run
  `git diff --cached --raw` and refuse when any entry has new mode `160000`. Message names the
  paths and says how to unstage (`git rm --cached <path>`).
- `scripts/hooks/bash-guardrails.sh`: block `git add` invocations at the workspace root whose
  arguments include `-A`, `--all`, `.`, `repos`, or `repos/...`. Keep `git add <specific file>`
  working. Repos under `repos/` run their own git, so match only when the command is not prefixed
  with `git -C repos/...` or `cd repos/...`.
- Tests: vitest cases under `tests/hooks/` (new dir, same fixture style as
  `tests/discover-repos/unit.test.ts`) for both guards: a staged gitlink is refused, a normal
  staged file passes; `git add -A` blocked, `git add scripts/x.sh` allowed, `git -C repos/mfd add -A`
  allowed.
- Acceptance: `git status --short` shows `?? repos/` and nothing else new;
  `git ls-files --others --exclude-standard | grep '^repos/'` lists one `repos/<name>/` line per
  clone; tests pass.

### Step 3: selection-driven index script and `./cb graft`

- New `scripts/graft-index.sh` (bash, `set -euo pipefail`, sources `_load-repo-paths.sh`):
  - `build`: compute the `--only-dir` list, run
    `npx graft build --follow-nested-repos <only-dirs>` from the workspace root with
    `DO_NOT_TRACK` left to the user's setting and `GRAFT_NO_GITIGNORE=1 GRAFT_NO_IGNORE=1` (the
    root already has both files), then run the bridge-node generator (step 6; a no-op until it
    exists), then print node/edge counts and elapsed time.
  - `dirs`: print the computed list, one per line (used by tests and the drift check).
  - `status`: compare `onlyDirs` in the newest `graft/.cache/fingerprint.*.json` with `dirs`;
    exit 0 and print `in sync`, or exit 1 and print the added/removed paths. Also report selected
    repos that are not under `repos/` as `not indexable (outside repos/)`.
  - `check`: `npx graft check` pass-through.
- Only-dir computation: `scripts`, `tests`, `cb`, then for each line of `selected-repos.txt` either
  `repos/<name>` or, when `scripts/graft/only-dirs.conf` has a row `<name><TAB><subdir> <subdir>...`,
  one `repos/<name>/<subdir>` per subdir. Skip names with no directory on disk with a warning.
- `scripts/graft/only-dirs.conf` initial contents (step 4 may change them):
  ```
  mfd	classes symfony-flex/src application migrations
  ```
  Rationale: `tests/`, `tests-phpunit11/`, `tests-api/` (6.7k files), `public_accessa/` (3.4k,
  legacy public assets) and `cloudbeds-sdk/` (2.1k, generated) are the bulk of mfd and rarely the
  answer; the agent can still `grep -rn` them.
- `cb`: add `graft` to the command table and dispatcher
  (`graft:Build or check the graft code graph over the selected repos (build, status, dirs, check):graft-index.sh`),
  and a `_row` in the menu next to `regenerate-context`.
- Tests: `tests/graft-index/unit.test.ts` runs `dirs` against a fixture workspace (temp dir with a
  fake `selected-repos.txt`, `only-dirs.conf`, and `repos/<name>/` stubs) and checks ordering,
  override expansion, missing-dir warning, and the `status` exit codes with a fixture fingerprint.
- Then run `./cb graft build` for real. Record in the status section: elapsed, node/edge/card
  counts, sizes of `graft/.graph/wiring.json`, `graft/.cache`, `graft/`, and the scope list from
  `npx graft map --no-refresh | head`.
- Acceptance: `./cb graft status` prints `in sync`; `npx graft ask "authorization drawer" --in
  repos/mfd-payments/ --no-refresh` returns hits inside that repo; `./cb test` passes.

### Step 4: scale gate

Measure with the full build from step 3, using `/usr/bin/time -l`:

- `npx graft ask "reservation payment authorization" --no-refresh -n 3`: wall time and max RSS.
- The same without `--no-refresh` (includes the fingerprint stat of every file).
- `echo '{"tool_name":"Edit","tool_input":{"file_path":"<a real file in repos/mfd-common/src>"}}' |
  CLAUDE_PROJECT_DIR=$PWD node .claude/helpers/graft-hooks.cjs post-edit`: wall time and RSS.

Targets: `ask --no-refresh` under 4 s and under 2 GB RSS; post-edit under 5 s. If over, trim in
this order and re-measure after each: (1) add `bookingengine-front` and `gx-whistle-guest` rows to
`only-dirs.conf` limited to `src`; (2) drop `application` from the mfd row; (3) as a last resort set
`GRAFT_NO_REFRESH=1` on the `prompt` and `post-edit` hook commands in `.claude/settings.json`
(the Stop hook's background `sync-run` still keeps the graph current). Record every measurement
and the final `only-dirs.conf` in the status section.

### Step 5: rebuild on selection change

- `scripts/setup/setup.sh`: new `generate_graft_index` after `generate_repo_list` in `main`. Runs
  `scripts/graft-index.sh build` when `REPOS_LIST_CHANGED` is true or `graft/.graph/wiring.json`
  is missing; prints the skip reason otherwise. Honour a `--no-graft` flag and a
  `GRAFT_SKIP_BUILD=1` env for CI and tests.
- `scripts/regenerate-context.sh`: add `--graft` (and include it in `--all`), calling
  `graft-index.sh build`. Update `cb` help text for `regenerate-context`.
- New `scripts/hooks/graft-selection-check.sh`, registered in `.claude/settings.json` SessionStart
  next to `session-auth-check.sh` (timeout 5): runs `graft-index.sh status`; on drift prints
  `graft: index built for a different repo selection - run ./cb graft build`; on a missing graph
  prints `graft: no index yet - run ./cb graft build`. Always exits 0.
- Tests: extend `tests/graft-index/` for the hook's three outputs; a setup.sh test that
  `GRAFT_SKIP_BUILD=1` skips.
- Acceptance: edit `selected-repos.txt` (add a small repo present on disk), start a session, see
  the nudge; run `./cb graft build`; nudge gone; revert.

### Step 6: cross-repo bridge nodes

- New `scripts/graft/generate-bridge-nodes.mjs` (Node, no deps; graft is a Node tool and
  `scripts/` already has `.mjs`). Inputs: `.claude/selected-repos.txt`, `.claude/base-branches.txt`,
  `.claude/repo-oneliners.txt`, each selected repo's `package.json` and federation config
  (`webpack.config.ts`, `rspack.config.*`, `rsbuild.config.*`, `module-federation.config.*`), and
  ripgrep over the selected repos' `src/` for `from '<alias>/` and `from '@cloudbeds/<pkg>`.
  Federation `exposes` / `remotes` are read with a tolerant regex over the `exposes: {` and
  `remotes: {` blocks (keys, values, and line numbers), falling back to
  `.claude/integration-map/integration-data.json` when a config cannot be parsed, and saying so in
  the node.
- Outputs, all top-level `graft/xrepo-*.md`, each with frontmatter `name`, `slug`, `type: concept`,
  `covers:` (repo-relative `path:Lx-Ly` pointers into config files), `generated_by`, and a body
  with: what the repo provides, who consumes it (counts), and the exact next command
  (`graft grep "mfdCommon/Hooks"`, `graft ask "<topic>" --in repos/mfd-common/`,
  `graft skeleton repos/mfd-common/src/hooks/wmfShare.ts`).
  - `xrepo-roster.md`: one line per selected repo with scope prefix, one-liner, base branch.
  - `xrepo-federation-<provider>.md`: one per repo with an `exposes` block.
  - `xrepo-package-<name>.md`: one per `@cloudbeds/*` package whose source repo is selected.
  - `xrepo-integration-map.md`: pointers to `.claude/integration-map/*.md` and
    `docs/reference/api-route-map.md`, with the date they were generated, for questions graft's
    code graph cannot answer (ports, Docker routing, API URL constants, PHP route ownership).
- Idempotent: rewrite all `xrepo-*.md` each run and delete ones no longer produced.
  `graft-index.sh build` calls it after `graft build`; `./cb graft nodes` runs it alone.
- Tests: fixture with two fake repos (one exposes, one consumes) checks node content, `covers`
  line numbers, and cleanup of stale nodes.
- Acceptance: `npx graft ask "who consumes mfd-common Hooks" --no-refresh` ranks the mfd-common
  federation node first; `npx graft ask "which repo owns @cloudbeds/ui-library"` returns the
  package node; nodes survive `npx graft build --follow-nested-repos <dirs>`.

### Step 7: guidance and docs

- `CLAUDE.md`: a short "Graft in this workspace" section: the graph covers the selected repos as
  scopes `repos/<name>/`; use `--in repos/<name>/` when the repo is known; cross-repo consumers via
  `graft grep "<alias>/<Module>"`; providers and packages via the `xrepo-*` nodes; when the
  selection changes run `./cb graft build`; repos outside `repos/` are not indexed.
- `AGENTS.md`: the same recipes outside the `graft:start`/`graft:end` markers so `graft init` can
  refresh its block without losing them.
- `README.md`: subsection under "What the Setup Script Does" for the graft step and under
  "Directory Layout" for `graft/` and `.graft/`; a Troubleshooting entry for `?? repos/` and the
  gitlink guard.
- `.env.example`: commented `GRAFT_PROVIDER`, `GRAFT_MODEL`, `GRAFT_API_KEY` block marked optional
  (`--deep` only), plus `DO_NOT_TRACK=1` note.
- `docs/todos/todo.md`: follow-ups (below).
- Acceptance: `npm run lint` clean where applicable, `./cb test` passes, `./cb help` lists `graft`.

## Follow-ups (not in this plan)

- Watch trailhq/Graft#347. When bare-specifier resolution ships, configure `@cloudbeds/*` to the
  nested repos and check whether federation aliases can be mapped; then decide whether the
  package bridge nodes are still needed.
- Scoped `--deep` run (for example `--only-dir repos/mfd-payments --only-dir repos/mfd-common`)
  once an API key is agreed; measure cost on one small repo first.
- Consider a `graft blast --format markdown` step in `/create-pr` for the PR body.
- Worktrees created by `./cb worktree` land under `repos/<parent>-wt-<branch>`; they are not
  selected, so not indexed. Decide whether a ticket worktree should temporarily replace its parent
  in the index.

## Risks

- Changing the committed `.gitignore` affects every ai-workspace developer: they gain `?? repos/`
  in `git status` and the gitlink risk, whether or not they use graft. The guards remove the risk;
  the noise is one line.
- Disk: about 1 to 2 GB under `graft/` at full selection. It is regenerable; `rm -rf graft` and
  `./cb graft build` recovers.
- Branch switches across many repos (`./cb checkout`) make the next query's auto-refresh re-extract
  every changed file. Expect one slow query after a big switch; the Stop hook syncs in the
  background after edits.
- The hooks' `ask` and post-edit paths load the whole `wiring.json`. Step 4's gate exists to catch
  a graph too large for them; the fallback (`GRAFT_NO_REFRESH=1` on hooks) keeps queries fast at
  the cost of slightly staler answers between Stop hooks.

## Open questions, answered 2026-09-10

1. Change the committed `.gitignore` for everyone, with the guards: **yes**.
2. Keep mfd's test trees out of the index by default: **yes** (`grep -rn` still reaches them).
3. API key for a `--deep` pass: **no**. Consequences accepted: no LLM concept nodes or per-symbol
   summaries, so `ask` ranks on identifiers, paths, and graph structure plus the bridge nodes;
   `--source` inlines the start of a definition rather than a curated crux; the statusline's
   enrichment stays at 0. `grep`, `callers`, `skeleton`, `map`, `blast`, hooks, and MCP are
   unaffected. A scoped `--deep` run stays a follow-up if the prose layer is ever missed.

## Recreating the experiment

```bash
W=$PWD; T=$W/tmp/graft-exp/root; mkdir -p $T/repos && cd $T && git init -q
printf '*\n!.gitignore\n!scripts/\n!scripts/**\n!repos/\n!repos/*\n' > .gitignore
mkdir scripts && echo 'export function hello(){return 1}' > scripts/a.ts && git add -A && git commit -qm init
for r in mfd-remotes mfd-modules mfd-common-permissions; do rsync -aq --exclude node_modules --exclude dist $W/repos/$r/ repos/$r/; done
DO_NOT_TRACK=1 GRAFT_NO_GITIGNORE=1 GRAFT_NO_IGNORE=1 npx graft build --follow-nested-repos --only-dir repos/mfd-modules --only-dir scripts
npx graft map --no-refresh; npx graft grep "mfdCommon/" --no-refresh
```

## Status — 2026-09-10 — step 1: tooling baseline

Branch `feat/graft-workspace-init` created off `feat/graft-init`. Plan doc committed first
(`11abaae`).

1. **Local devDependency upgraded.** `npm i -D @nanonets/graft@latest` (proxy env vars stripped,
   same pattern as `install_pinchtab`; network required `dangerouslyDisableSandbox` since the
   sandboxed shell has no route to `registry.npmjs.org`). `npx graft version` -> `graft 0.18.0`.
   `package.json` and `package-lock.json` now pin `^0.18.0`.
2. **Global install fixed.** The old global at
   `~/.nvm/versions/node/v24.11.1/lib/node_modules/@nanonets/graft` had no `package.json` and no
   `bin` symlink, so `command -v graft` resolved to nothing even though the directory existed.
   Ran `npm rm -g @nanonets/graft` then `npm i -g @nanonets/graft@latest` (44 packages, only
   peer-dependency ERESOLVE warnings for `tree-sitter-swift`, no failure). Result:
   `command -v graft` -> `/Users/andrew.faulkner/.nvm/versions/node/v24.11.1/bin/graft`;
   `graft version` -> `graft 0.18.0`.
3. **MCP fixed.** `.mcp.json` (local) and `.mcp.json.example` (committed) now carry
   `"graft": {"type": "stdio", "command": "npx", "args": ["graft", "mcp"]}`, replacing the bare
   `"command": "graft"` (no `type`) that produced the `ENOENT`. Verified two ways: a piped
   `npx graft mcp` run exited 0 and (once sandbox was disabled so the process could write its own
   sync log) printed the expected agent-wiring refresh line, no crash; `claude mcp list` shows
   `graft: npx graft mcp - ✔ Connected`.
   - Side note: any `graft` invocation (including `claude mcp list` connecting to the server)
     triggers graft's own version-upkeep pass, which rewrites `.mcp.json`'s `graft` block back to
     its own idea of the config (`"command": "graft"`, no `type`, no `npx`). It clobbered my edit
     once mid-task; I reapplied it. This will keep happening on every graft run until upstream's
     self-managed block matches the `npx`-wrapped shape — a real risk for `.mcp.json`, but harmless
     for `.mcp.json.example` since graft doesn't touch files outside the live config.
   - `claude mcp list` also reported a config diagnostic: `graft` is defined in both `user` and
     `project` MCP scopes with different endpoints (`user`: `graft mcp`; `project`: `npx graft mcp`
     after our fix). Not touched here — out of scope for this step, flagged for whoever owns user-
     level MCP config (`claude mcp remove graft -s user` if the project scope should win).
4. **`graft init --dry-run --no-agents` diffed against the working tree.** Would touch, in this
   repo: `.claude/settings.json`, `.claude/helpers/graft-statusline.cjs`,
   `.claude/helpers/graft-hooks.cjs`, `.claude/skills/graft/SKILL.md`, `.mcp.json` (plus
   out-of-repo, machine-wide files under `--no-global`, left untouched). Compared each:
   - `.claude/helpers/graft-hooks.cjs` and `graft-statusline.cjs`: byte-for-byte identical to
     `dist/claude/shim-template.js`'s `hooksShim()` / `statuslineShim()` output (same resolution
     order: baked dir, repo `node_modules`, `execDir/../lib`, `npm root -g`, picking the highest
     version). No change needed; left the hand-fixed files alone.
   - `.claude/settings.json` hook blocks: matchers and timeouts for `SessionStart`, `UserPromptSubmit`,
     `PostToolUse` (`post-edit` on `Write|Edit|MultiEdit`, `tool-savings` on
     `Bash|mcp__graft__|Read|Grep|Glob`), and `Stop` all match `dist/claude/settings-merge.js`
     exactly. `hooks.js`'s event dispatch also defines `cursor-post-tool`, `cursor-mcp`,
     `cursor-session-end`, and `post-edit-sync` — all either Cursor-specific or a fused
     post-edit+stop path only needed by hosts with fewer distinct hook points. Claude Code already
     wires `post-edit` and `stop` separately, so none of these apply here. No hook added.
   - `.claude/skills/graft/SKILL.md`: this file already differed from the committed HEAD version
     before I touched anything — graft's own SessionStart upkeep (`runUpkeep`, triggered by the
     0.16→0.18 version mismatch at session start) had already rewritten it in the working tree to
     match the 0.18.0 template (added the "dollars" paragraph under "Report what graft saved").
     Diffed the working copy against `skill-template.js`'s output: identical. Left it as graft
     produced it and staged it for commit — this satisfies "port the template delta" since graft
     did the port itself.
   - `.mcp.json`: covered above.
5. **`./cb test`**: 561/588 pass, 20 skipped, 7 failures — all seven are pre-existing Python-curses
   editor tests in `tests/cb-agents/unit.test.ts` (`_curses.error: must call initscr() first`), and
   none touch graft files. Confirmed unrelated to this work: re-ran the suite with the Bash sandbox
   disabled and got the same category of failure (6 of the same tests fail even with a full TTY-
   capable shell; the 7th only fails inside the sandbox because it needs one more `curses` call).
   No `graft`-touching test exists in this suite yet (step 3 adds `tests/graft-index/`, step 2 adds
   `tests/hooks/`).
6. **SessionStart nag check**: `echo '{}' | CLAUDE_PROJECT_DIR=$PWD node
   .claude/helpers/graft-hooks.cjs session-start` prints the normal graft orientation block with no
   "available: run npm i -g" line — the upgrade nag is gone now that global and local are both
   0.18.0.

**Final state**: `npx graft version` → `graft 0.18.0`. `command -v graft` →
`/Users/andrew.faulkner/.nvm/versions/node/v24.11.1/bin/graft` (working, not empty). Staged for this
step's commit (explicit paths): `package.json`, `package-lock.json`, `.mcp.json.example`,
`.claude/skills/graft/SKILL.md`, this plan doc. `.mcp.json` is local/gitignored and was not staged.

**For step 2**: the `.gitignore` re-admission plan (decision 2) is unaffected by anything found
here. One new fact to carry forward: expect `.mcp.json`'s `graft` block to drift back to
`"command": "graft"` on the next graft run in this repo (see point 3) — if step 2's or later steps'
tooling shells out to `graft`/`npx graft` for real work, re-check `.mcp.json` afterward rather than
assuming this step's fix is durable.

## Status — 2026-09-10 — step 2: make nested repos visible to git enumeration, safely

Branch confirmed as `feat/graft-workspace-init` before starting (as required by this step's working
rules). All work done in place at the workspace root, no worktree.

1. **`.gitignore`**: added the block right after the deny-all `*` line — `!repos/`, `!repos/*`,
   `/.graft/`, `/graft/`, with the two comment lines from the plan. Removed the old standalone
   `/graft/` line and its comment that used to sit at the bottom of the file, so the graft-cache
   rule now lives once.
   - Verified: `git status --short` shows only `M .gitignore` plus `?? repos/` (no other new
     entries).
   - `git ls-files --others --exclude-standard | grep -c '^repos/'` is 63, not 58 (the number of
     directories directly under `repos/`). Investigated: one entry,
     `repos/payment-sdk-workspaces-expand-perms`, is a worktree whose `.git` isn't recognized by git
     as a repository boundary, so git lists its tracked-looking files individually (6 lines) instead
     of collapsing it to one directory line — that accounts for the extra 5. Every other nested
     clone (including the other worktrees like `bookingengine-front-wt-paym17309`) collapses to a
     single `repos/<name>/` line as expected. Not caused by this step's changes and out of scope to
     fix here; noted for whoever next touches `./cb worktree` accounting.
   - `git check-ignore -q repos/mfd` exits 1 (not ignored), as required.
2. **`scripts/hooks/pre-commit-guard.sh`**: added a gitlink guard before the existing secrets/lint
   checks. Captures `workspace_root=$(pwd)` (the hook's cwd, before the script's own `cd "$dir"` for
   the secrets/lint checks, which may target a different directory), runs
   `git -C "$workspace_root" diff --cached --raw`, and blocks (exit 2) when any line's destination
   mode (`awk '$2 == "160000"'`) is `160000`. Message lists the offending path(s) and says
   `unstage with: git rm --cached <path>`. Verified the raw-diff column layout by hand
   (`:000000 160000 0000000 <sha> A\t<path>`) before wiring the awk filter.
3. **`scripts/hooks/bash-guardrails.sh`**: added a new guard (section 4) after the existing
   sandbox-compatibility check. Blocks a `git add` whose arguments include `-A`, `--all`, `.`
   (as a bare path token), or `repos`/`repos/...`, unless the command is already scoped into a
   `repos/` clone — either `git -C repos/<name> add ...` or a `cd repos/<name> && git add ...` /
   `cd "$WORKSPACE/repos/<name>" && git add ...` prefix earlier in the same command chain. Message
   follows the existing "Blocked by guardrail: ..." format and suggests the two scoped forms.
   Verified the regexes stand-alone against all required cases before wiring them in (see task 4
   below for the automated version of the same cases).
4. **Tests**: new `tests/hooks/unit.test.ts` (vitest, `execFileSync` in the style of
   `tests/discover-repos/unit.test.ts`, JSON payload on stdin matching the hooks' own
   `tool_input.command` shape). Two describe blocks:
   - `pre-commit-guard.sh: gitlink detection` — a temp git repo with a nested repo clone staged as
     a gitlink blocks `git commit` (exit 2, message mentions "gitlink", the path, and
     `git rm --cached`); a normal staged file passes (exit 0).
   - `bash-guardrails.sh: git add scoping around repos/` — `git add -A`, `git add .`,
     `git add repos/mfd` each blocked (exit 2); `git add scripts/x.sh`,
     `git -C repos/mfd add -A`, `cd repos/mfd && git add .` each allowed (exit 0).
   Added a `hooks` project to `vitest.config.ts` (`tests/hooks/*.test.ts`), matching the existing
   explicit-projects-list style.
5. **`./cb test`**: ran twice, sandboxed and unsandboxed (the sandbox blocks a `git init` inside a
   temp dir used by the new tests' fixtures for one sub-case, plus known sandbox-only flakiness in
   two unrelated suites). Unsandboxed run: 588 passed, 7 failed, 1 skipped — the 7 failures are the
   same pre-existing Python-curses `_curses.error: must call initscr() first` failures in
   `tests/cb-agents/unit.test.ts` that step 1 already identified as unrelated to graft work. The new
   `hooks` project (8 tests) passed in both the sandboxed (`npx vitest run --project hooks`, run in
   isolation) and full unsandboxed runs.
6. **Commit**: staged by explicit path — `.gitignore`, `scripts/hooks/pre-commit-guard.sh`,
   `scripts/hooks/bash-guardrails.sh`, `tests/hooks/`, `vitest.config.ts`, this plan doc. Never used
   `git add -A` / `git add .` (the new guard would have refused it anyway). `repos/` was never
   staged. Commit message:
   `feat: expose nested repos to git enumeration and guard against staging gitlinks`, with the
   `Co-Authored-By: Claude <noreply@anthropic.com>` trailer. No `--no-verify`; the updated
   pre-commit guard ran on this commit and passed (no gitlink staged). Confirmed via
   `git log -1 --stat` that no `repos/...` path appears in the commit.

**Final `git status --short` before commit** (matches task 1's acceptance criteria exactly):
```
 M .gitignore
 M scripts/hooks/bash-guardrails.sh
 M scripts/hooks/pre-commit-guard.sh
 M vitest.config.ts
?? repos/
?? tests/hooks/
```

**Files changed in the commit**: `.gitignore`, `scripts/hooks/pre-commit-guard.sh`,
`scripts/hooks/bash-guardrails.sh`, `tests/hooks/unit.test.ts` (new), `vitest.config.ts`, this plan
doc.

**For step 3**: `scripts/graft-index.sh` and `./cb graft` land next. Two things to carry forward:
(a) the `repos/payment-sdk-workspaces-expand-perms` worktree accounting anomaly noted above may be
worth a quick look if step 3's only-dir computation iterates `git ls-files --others` output expecting
one line per repo; (b) the gitlink guard added here runs `git -C "$workspace_root" diff --cached
--raw` unconditionally on every `git commit` — cheap at current repo count, but worth remembering if
a future step adds many more nested clones and pre-commit latency becomes noticeable.
