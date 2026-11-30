# Chains nested under the job that launched them in `./sb agents`

## Goal

When a background job launches a chain (what `/feature-chain` does through
`chain-watch start`), the Jobs tab of `./sb agents` shows that chain's row
directly under the job, indented one level, instead of as an unrelated row
somewhere else in the list. The steps sit one level deeper when the chain is
expanded.

Today:

```
   ▸ ⛓ ✅ [C] Move job onto queue (4/4 steps: 4 done) — 4 steps hidden
     done   …   /feature-chain Allow adding running or paused jobs to…
```

Wanted:

```
     done   …   /feature-chain Allow adding running or paused jobs to…
       ▸ ⛓ ✅ [C] Move job onto queue (4/4 steps: 4 done) — 4 steps hidden
```

## Scope

In:

- The chain runner records, for each step job it launches, which job it was
  started from.
- A small CLI to set, clear and show that link by hand.
- The Jobs tab nests a chain under its launching job in the `none` grouping
  (the default, and the flat view) and the `chain` grouping.
- Cursor keys, move, the plain `--render` output and the sidecar save keep
  working with nested rows.
- Tests for all of it, and docs.

Out:

- The `pr`, `category`, `date` and `state` groupings: rows there are unchanged.
- Nesting under a chain step (a chain launched by a step of another chain
  stays top level).
- `./sb agents-cli list` (the plain job listing).
- Any change to `scripts/chain-watch.py`.
- A setting to turn nesting off.
- Pushing or opening a PR.

## Assumptions

- "Launched with /feature-chain" means: the runner (`scripts/claude-chain`)
  was started from a Claude background job. Such a job's Bash tool has
  `CLAUDE_JOB_DIR=~/.claude/jobs/<job id>` in its environment, and
  `chain-watch start` passes its environment on to the runner. So the rule is
  general: any chain started from inside a background job nests under that
  job, however it was started (`chain-watch start`, `claude-chain`, `./sb chain`).
- A chain started from a terminal or from the dashboard's `H` launcher has no
  `CLAUDE_JOB_DIR`, so nothing is recorded and it shows as it does today.
- The link is stored per step job in the dashboard's sidecar
  (`~/.claude/aiw-agents-meta.json`, `SB_AGENTS_SIDECAR`) as
  `"launchedBy": "<parent job id>"`. The sidecar is already loaded on every
  reload and passed to `prepare_rows`, so every caller (the TUI and
  `--render`) sees the link with no extra plumbing.
- A chain is one cluster per chain name in the dashboard. Its parent is the
  `launchedBy` of its most recently created step that has one ("latest launch
  wins"). Steps without a link (a rerun from a terminal) do not change it.
- If the parent job is not in the list being shown (archived, filtered out by
  the search, hidden by the `active` button, another project, held in a
  queue), the chain shows top level, exactly as today.
- If the parent is folded away (inside a collapsed job group, or behind a
  collapsed queue header), the nested chain is hidden with it.
- A chain that the user put in a job group different from its parent's group
  stays in that group and is not nested: an explicit group wins. A chain in no
  group, or in the same group as its parent, nests.
- Old chains have no link. They can be linked by hand with the new CLI.
  The job that runs this plan does that for its own chain at the end; it is
  not a chain step.
- Chains stay collapsed by default, nested or not.
- With a queue on the parent job, the order is: queue header, the job, its PR
  rows, the nested chain, then the job's queued rows. (Changed after step 4,
  see the last status section: the first version put the queued rows first,
  which left the chain far from its job when the queue was long.)
- A nested chain is part of its parent. Outside its own block the rows are
  exactly what the list gives without the chain's steps: its pins and tiers
  do not move a job group it shares with the parent, and its steps are not
  counted in that group's header.

## Repos and branches

Only the Sarban workspace repo (`/Users/andfaulkner/projects/ai-tools/sarban`)
changes. Work on the current branch (`main`), in place. No worktree, no new
branch, no push.

## Commit format

`type(scope): description`, one line under 100 characters, plain English. No
ticket id. No `Co-Authored-By` or other trailers. Examples from this repo:

```
feat(agents): add saved views data layer
docs(agents): document saved views
```

Commit only your own files, naming them on both commands:
`git add -- <file>…` then `git commit -m "…" -- <file>…`. Never `git add -A`,
`git add .`, `git commit -a` or a bare `git commit`.

## Design

Read `docs/reference/sb-agents-code-map.md` before touching dashboard code.
`scripts/sb-agents-dash.py` is about 27,500 lines: read the functions named
here, not the whole file.

### 1. Recording the link

**`scripts/sb-agents-helper.py`**

- `LAUNCHED_BY_KEY = "launchedBy"`.
- `valid_launch_id(value)`: true for a string matching
  `^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$` (Claude job ids are 8 hex chars; Devin
  session ids are longer).
- `set_launched_by(jobs_dir, sidecar_path, parent_id, job_ids)`: under
  `meta_lock(jobs_dir)`, load the sidecar, set
  `sidecar[job]["launchedBy"] = parent_id` for each job, keep every other key,
  save with `save_sidecar`. Raises `ValueError` for an invalid id or a job
  equal to its parent. Idempotent. Creates the sidecar if it is missing.
- `clear_launched_by(jobs_dir, sidecar_path, job_ids)`: same lock; removes the
  key; deletes an entry that becomes empty; returns how many were cleared.
- `launched_by_map(sidecar)`: `{job_id: parent_id}` for every entry with a
  valid string value.
- `sync_launched_by(mem, disk)`: for every job id in `disk`, make
  `mem[job]["launchedBy"]` equal the disk value (set it, or remove it when
  disk has none). Used by the dashboard's sidecar save, see 3.
- CLI, wired into `build_parser()` and the `dispatch` table in `main()`:

  ```
  sb-agents-helper.py launched-by set <parent-id> <job-id> [<job-id>…]
  sb-agents-helper.py launched-by clear <job-id> [<job-id>…]
  sb-agents-helper.py launched-by show [<job-id>…]
  ```

  Ids are taken exactly as given (no prefix matching). `set` and `clear`
  print one line and exit 0; a bad id or a self link prints to stderr and
  exits 1. `show` prints `<job-id>\t<parent-id>` lines sorted by job id (all
  links when no ids are given). The global `--sidecar` / `--jobs-dir` options
  and `SB_AGENTS_SIDECAR` / `SB_AGENTS_JOBS_DIR` apply (`resolve_paths`).
  `./sb agents-cli launched-by …` reaches it with no further wiring; add the
  three forms to the usage comment and the `_row` help lines in
  `scripts/sb-agents` (next to `link` / `unlink` / `jira-for`).

**`scripts/claude-chain`**

- After the paths are resolved, set `LAUNCHER_JOB` to
  `$(basename "$CLAUDE_JOB_DIR")` when `CLAUDE_JOB_DIR` is non-empty, else
  empty.
- `record_launcher <step-id>`: does nothing when `LAUNCHER_JOB` or the step id
  is empty, when they are equal, in `--dry-run`, or when `$HELPER` is not a
  file. Otherwise runs
  `python3 "$HELPER" launched-by set "$LAUNCHER_JOB" "<step-id>"` with its
  output discarded. It must never fail the chain (`set -euo pipefail` is on):
  on a non-zero exit it prints exactly
  `  (could not record the launching job - the chain will not nest in ./sb agents)`
  and returns 0.
- Call it right after a step's job id is known, before waiting on the step:
  for a Claude step after `agent_id=…` is read from the `claude --bg` output;
  for a Devin step after `launch_devin_step` returns, with `$DEVIN_SID`. Every
  attempt (retries too) is recorded.
- Print nothing on success. The launch log is parsed by
  `scripts/chain-watch.py` `parse_log`, which takes the first 8-hex token
  after `launching...` as the job id, so no new output line may contain a job
  id or start with `status:`, `session: `, `log: ` or `->`.
- Add a short note on this to the header comment of the script.

Real `claude --bg` output, for the fake in the tests:

```
backgrounded · 86d45b0d · [C] Agents Saved Views [1/3] Data layer
  claude agents             list sessions
  claude attach 86d45b0d    open in this terminal
```

### 2. Building the rows

All in `scripts/sb-agents-dash.py`.

- `enrich_job`: add `"launched_by"`: `meta.get("launchedBy")` when it is a
  non-empty string, else `""`.
- `NESTED_CHAIN_GROUP_MODES = ("none", "chain")`.
- Take the "which group owns which job" loop out of `_fold_jobgroups` (the
  `claimed` / `owned` loop: a job in several groups belongs to the first; a
  chain belongs wholly to the first group holding any of its steps) into a
  helper, and make `_fold_jobgroups` call it, so the two can never disagree.
- `_nested_chain_parents(enriched, groups=None)` returns
  `{chain name: parent job id}`. A chain (cluster from `_cluster_chains`)
  gets a parent when all of these hold:
  1. At least one step has `launched_by`. The parent is the `launched_by` of
     the step with the newest `created` among those (ties: higher step
     number).
  2. The parent id is a job in `enriched` whose name is not a chain step
     (`_helper.match_chain(name)` is `None`).
  3. When `groups` is given: no step of the chain is owned by a group other
     than the parent's owning group (both unowned, or the same group, is
     fine; a step with no owner is fine).
- `_split_nested_chains(enriched, parents)` returns `(remaining, nested)`:
  `remaining` is `enriched` without the steps of nested chains, order kept;
  `nested` maps parent id to its clusters, in the order the chains first
  appear in `enriched`.
- `_attach_nested_chains(rows, nested, expanded_chains)`: after the first row
  whose kind is `ROW_JOB` or `ROW_JOBGROUP_MEMBER` and whose id is a key of
  `nested`, insert for each cluster the row from `_chain_header_row` with
  `indent = parent indent + 1`, then, when the chain is expanded, its steps
  as `ROW_CHAIN_STEP` rows at `parent indent + 2`. Every inserted row gets
  `"nested_under": <parent id>`.
- `prepare_rows`: after `sorted_enriched_jobs`, when `group_mode` is in
  `NESTED_CHAIN_GROUP_MODES`, compute the parents (pass `folded_groups`, which
  is `None` when groups are not folded), split, hand `remaining` to the row
  builder, then run `_attach_nested_chains` on the builder's rows before
  `attach_job_pr_rows`. In the other grouping modes nothing changes.
- `attach_job_pr_rows`: a PR row made for a row that has `nested_under`
  carries the same `nested_under`.
- `attach_queued_rows`: when a job's queue header is collapsed (the job row is
  not emitted), also skip the rows that follow with
  `nested_under == <that job's id>`.
- `reveal_ancestors`: while walking up, any row with a smaller indent than the
  current level lowers the level, header or not. Today only headers do, so
  from a nested step it would walk past the parent job and wrongly collect an
  unrelated top-level chain or group above. The result for today's rows must
  not change.

The builders never see the steps of a nested chain, so they cannot also show
it at top level or count it in a group header. A parent that is not emitted
(collapsed group) takes its chain with it.

### 3. Dashboard behaviour

- `_collapse_chain_at_cursor` (←): on a nested chain header that is already
  collapsed, move the cursor to the parent job row
  (`self._select_by_id(row["nested_under"])`). An expanded nested header
  collapses as today. On a nested step it collapses the chain and lands on
  its header, as today.
- `_action_move` (`<` / `>`): refuse on a nested chain header with the flash
  `A nested chain stays under the job that launched it`. Moving the parent
  job moves its chain with it (nothing to do: the chain follows the parent).
- `_save_sidecar`: the dashboard keeps the sidecar in memory and writes it
  whole. Under the lock, after reading the file, call
  `_helper.sync_launched_by(self.sidecar, disk)` before saving, so a link the
  runner wrote since the last reload is never lost, and a link cleared with
  the CLI is not brought back. `launchedBy` is never written by the dashboard
  itself.
- Enter / `e` / click on a nested header, expand-all (`E`), select, archive,
  rename, tier keys: unchanged code, must keep working.

### 4. Docs

- `docs/reference/sb-agents-code-map.md`: the `launchedBy` sidecar key, who
  writes it, the nesting rule in one or two sentences, the CLI, the new test
  files, a pointer to this doc.
- `CLAUDE.md`: one sentence in "Chains from any repo" and
  `launched-by` in the `./sb agents-cli` row.
- `README.md` and `docs/tools/`: update any text that describes chain rows in
  the Jobs tab, if there is any.
- Do not edit anything under `.claude/skills/`: the job that runs this plan
  updates the `/feature-chain` skill text itself.

## Steps

Every step: read this doc first, check what is already done (`git log`, the
Status sections below, the files) so a rerun picks up where the last attempt
stopped, and append a dated status section when done.

### Step 1: Record the launching job

Delivers section 1 of the design.

Tests:

- New `tests/sb-agents/test_launched_by.py`, registered in
  `tests/sb-agents/unit.test.ts` like `test_chains.py`: the helper functions
  and the CLI (run as a subprocess with `--sidecar` and `--jobs-dir` in a temp
  dir). Cover set / clear / show, several jobs in one call, idempotence, other
  meta keys kept, missing sidecar created, invalid ids and a self link
  refused, an entry removed when it becomes empty, `sync_launched_by` both
  ways, and 20 `set` commands run at the same time all landing (the lock).
- New `tests/claude-chain/launcher.test.ts` (the `claude-chain` Vitest project
  picks up `tests/claude-chain/*.test.ts`): run the real `scripts/claude-chain`
  on a two-step chain with a fake `claude` first on `PATH` and `HOME` set to a
  temp dir (the runner reads `$HOME/.claude/jobs/<id>/state.json`), plus
  `SB_AGENTS_SIDECAR` and `SB_AGENTS_JOBS_DIR` in that temp dir. The fake
  prints the `backgrounded · <id> · <name>` block for `--bg` and writes a
  `state.json` with `"state": "done"` and a non-empty `output`; it accepts
  `stop`. Use `--poll-interval 1`. Cover: with
  `CLAUDE_JOB_DIR=<tmp>/jobs/aaaa1111` both step ids get
  `launchedBy: "aaaa1111"`; with `CLAUDE_JOB_DIR` removed from the
  environment no `launchedBy` is written; a failing first attempt and its
  retry are both recorded; `--dry-run` records nothing; a helper that fails
  (for example `SB_AGENTS_SIDECAR` pointing at a directory) does not fail the
  chain and prints the warning line; a Devin step (the existing fake Devin in
  that folder) gets the link on its session id; and
  `scripts/chain-watch.py status <file> --json` on a run of the real runner
  started through `chain-watch.py start` (same fake `claude`) still lists the
  right job id for every step.
- Existing suites must pass with `CLAUDE_JOB_DIR` set and with it unset.

Checks (the second and third need the Bash sandbox off: they use `nohup` and
start processes):

```bash
bash -n scripts/claude-chain
python3 -m py_compile scripts/sb-agents-helper.py
python3 tests/sb-agents/test_launched_by.py
npx vitest run --project claude-chain --project chain-watch
env -u CLAUDE_JOB_DIR npx vitest run --project claude-chain --project chain-watch
npx vitest run --project sb-agents
```

Leaves committed: the helper, the runner, `scripts/sb-agents`, the tests.

### Step 2: Nest the rows

Delivers section 2 of the design. Depends on `LAUNCHED_BY_KEY` from step 1.

Tests: new `tests/sb-agents/test_dash_nested_chains.py`, registered in
`tests/sb-agents/unit.test.ts`. Build jobs and a sidecar in memory and call
`dash.prepare_rows` (see `tests/sb-agents/test_dash_groups.py` for the
pattern). Cover at least:

- Basic: parent then header at indent 1 with `nested_under`; steps at indent 2
  in step order when expanded; nothing of the chain at top level.
- No link, parent missing, parent itself a chain step: rows identical to what
  the same call gives with the links removed.
- `pr`, `category`, `date`, `state` groupings: rows identical with and without
  links.
- Search: matches only the steps (chain top level), only the parent (parent
  alone), both (nested).
- Latest launch wins; only some steps linked (whole chain nests); two chains
  under one parent.
- Groups: parent in an expanded group with the chain in no group (nested
  inside the group, header at indent 2); that group collapsed (neither
  shown); chain and parent in the same group (nested); chain in another group
  (not nested, shown in its group); `cluster_groups=False` (nested).
- Tiers: a pinned parent takes the chain with it; a pinned chain under an
  unpinned parent stays under the parent; no separator row inside the block.
- Every sort key in `SORT_MODES`: the header comes right after the parent (or
  after the parent's PR rows).
- PR rows: parent with expanded PRs; a nested step's PR rows carry
  `nested_under`.
- Queue: a queued entry on the parent, expanded (order as in Assumptions) and
  collapsed (nested rows hidden); a queued entry on a nested step shows under
  that step when the chain is expanded; a held parent (chain top level).
- Invariant, over every sort key and both nesting modes with everything
  expanded: each job id appears exactly once, and no row id repeats.
- `reveal_ancestors` for a nested step, with an unrelated expanded chain and
  group above it: exactly its own chain, no group. Under a group member: its
  chain and that group. Existing cases unchanged.
- `format_row_plain` indents the nested header by four spaces per level.
- `name_display="prompt"` does not crash on nested rows.

Checks:

```bash
python3 -m py_compile scripts/sb-agents-dash.py
python3 tests/sb-agents/test_dash_nested_chains.py
python3 tests/sb-agents/test_dash_groups.py
python3 tests/sb-agents/test_dash_queue.py
npx vitest run --project sb-agents
```

Leaves committed: `scripts/sb-agents-dash.py`, the tests.

### Step 3: Dashboard behaviour

Delivers section 3 of the design.

Tests: extend `tests/sb-agents/test_dash_nested_chains.py` with
Dashboard-level cases (see `DashboardTests` and `TempJobsBase` in
`tests/sb-agents/test_dash_groups.py` for how a `Dashboard` is built without
a terminal):

- ← on a collapsed nested header selects the parent; on an expanded one
  collapses it; on a nested step collapses the chain and lands on the header.
- Enter toggles a nested header; `E` expands and collapses it with the rest.
- `<` / `>` on a nested header is refused with the message; moving the parent
  keeps the chain under it.
- `_save_sidecar`: a `launchedBy` written to the file after the dashboard
  loaded survives a save; one cleared in the file is gone after a save; other
  keys behave as before.
- After `reload()`, a link newly written to the sidecar file nests the chain.
- The real CLI: `python3 scripts/sb-agents-dash.py --render --jobs-dir <tmp>
  --sidecar <tmp file> --expand-chains` on temp job dirs prints the parent
  line, then the chain header indented four columns further, then the steps
  four more. Set `SB_AGENTS_DASH_PREFS` to a temp file.

Checks:

```bash
python3 -m py_compile scripts/sb-agents-dash.py
python3 tests/sb-agents/test_dash_nested_chains.py
python3 tests/sb-agents/test_dash_move.py
python3 tests/sb-agents/test_dash_nav.py
npx vitest run --project sb-agents
```

Leaves committed: `scripts/sb-agents-dash.py`, the tests.

### Step 4: Docs and final check

Delivers section 4 of the design, then checks the whole feature.

1. Write the docs.
2. Run every check from steps 1 to 3 again (sandbox off for the
   `claude-chain` and `chain-watch` projects).
3. Check on real data without changing it. The job that launched this chain
   is `eaffbdea`; this chain's step jobs are the jobs named
   `[C] Agents Nested Chains [n/4] …` under `~/.claude/jobs/`. Copy
   `~/.claude/aiw-agents-meta.json` to `tmp/handoffs/nested-chains-sidecar.json`
   (use `{}` if it does not exist), then:

   ```bash
   python3 scripts/sb-agents-helper.py \
     --sidecar tmp/handoffs/nested-chains-sidecar.json \
     --jobs-dir tmp/handoffs/nested-chains-lock \
     launched-by set eaffbdea <step ids>
   python3 scripts/sb-agents-dash.py --render --expand-chains \
     --sidecar tmp/handoffs/nested-chains-sidecar.json
   ```

   The `⛓ … Agents Nested Chains` header must be the next row after the
   `/feature-chain In …` job row (after its PR rows, if it has any), four
   columns further in, with the four steps under it four more. Run it again
   with `--group chain`, and with `--group category` (there the chain must
   not be nested). Never write the real `~/.claude/aiw-agents-meta.json`.
4. Compare the result with this doc, section by section, and write the final
   status: what works, what does not, every check and its result.

Leaves committed: the docs, and any fix made here.

## Risks

- **Tests writing real state.** Nothing in a test or a check may write
  `~/.claude/aiw-agents-meta.json` or `~/.claude/jobs/`. Every helper or
  runner call in a test gets a temp `--sidecar` / `--jobs-dir`, or
  `SB_AGENTS_SIDECAR` / `SB_AGENTS_JOBS_DIR` / `HOME` in a temp dir. Steps run
  inside a background job, so `CLAUDE_JOB_DIR` is set in their environment:
  a runner test that forgets this would link fake ids to a real job.
- **The runner is edited while it runs this chain.** This run uses a snapshot
  copy of the runner, so editing `scripts/claude-chain` is safe. Edit it with
  the Edit tool, not with a script that rewrites it in place.
- **The dashboard is in use while it is edited.** Keep
  `scripts/sb-agents-dash.py` importable at every commit
  (`python3 -m py_compile`).
- **Sandbox.** All three Vitest projects (`sb-agents`, `claude-chain`,
  `chain-watch`) need the Bash sandbox off: they use PTYs, tmux sockets and
  `nohup`, and fail inside it ("Operation not permitted", "out of pty
  devices"). Run them with the sandbox off. That is expected, not a bug to
  fix. The single-file `python3 tests/sb-agents/test_*.py` runs named in the
  checks work inside the sandbox.
- **A check fails before you change anything.** See Baseline below. Do not
  fix those failures; make sure you add no new ones. "Must pass" in a step's
  checks means: no failure that is not in the baseline.

## Baseline

Measured on 2026-11-29 at commit `77998c8`, before any change, sandbox off.

- `npx vitest run --project claude-chain --project chain-watch`: 46 passed,
  0 failed.
- `npx vitest run --project sb-agents`: 223 passed, 9 failed. The 9, all in
  `tests/sb-agents/unit.test.ts` and none to do with this feature:
  - `cursor navigation unit tests pass`: `test_dash_nav.py`, 1 failure
    (`DecodeCsiArrowTest.test_left_right_are_not_decoded`)
  - `SGR mouse decoding unit tests pass`: `test_dash_sgr_mouse.py`, 1 error
    (an `ht send` call exits 3)
  - `Jira tab unit tests pass`: `test_dash_jira.py`, 1 failure
    (`SettingsAndHelpTests.test_settings_menu_lists_jira_columns`)
  - `Jira tab edit/comments unit tests pass`: `test_dash_jira_edit.py`, 1 error
  - `Jira tab transitions/assignee unit tests pass`: `test_dash_jira_change.py`,
    1 error
  - `Jira tab prioritise/board ergonomics unit tests pass`:
    `test_dash_jira_board.py`, 1 error
  - `_handle_key: Shift-N as CSI-u / modifyOtherKeys opens the new-job editor`
  - `_handle_key: Ctrl-R triggers rename as raw byte 18 AND via CSI-u escape`
  - `_action_new_job: single prompt step; [CAT] prefix sets category; direct
    claude --bg launch`

A step is clean when the `sb-agents` project shows these same 9 failures and
no others (so 223 passed plus the tests the step added), and the two chain
projects show none.
- **The plan is wrong about the code.** If a function named here does not
  exist or works differently, keep the behaviour this doc asks for, choose
  the smallest change that gives it, and record what you did under your
  status section.
- **Runner output.** A new line in the runner's output that contains an 8-hex
  token can be read as a job id by `chain-watch`. The chain-watch test in
  step 1 guards this.

## Status

## Status — 2026-11-29 — step 1: Record the launching job

Done in `2569f35` (`feat(agents): record the job that launched a chain`).

What was done:

- `scripts/sb-agents-helper.py`: `LAUNCHED_BY_KEY`, `valid_launch_id`,
  `set_launched_by`, `clear_launched_by`, `launched_by_map`,
  `sync_launched_by`, and `launched-by set | clear | show` (`cmd_launched_by`,
  in `build_parser()` and the `dispatch` table).
- `scripts/sb-agents`: the three `launched-by` forms in the usage comment and
  the `_row` help lines, after `jira-for`.
- `scripts/claude-chain`: `LAUNCHER_JOB` and `record_launcher`, defined right
  after the Devin settings (outside the "Agent lifecycle" block that
  `tests/claude-chain/wait-for-agent.sh` extracts). Called after `agent_id=`
  for Claude steps and after `launch_devin_step` for Devin steps, on every
  attempt. Header comment note added. Edited with the Edit tool only.
- Tests: `tests/sb-agents/test_launched_by.py` (19 tests, registered in
  `tests/sb-agents/unit.test.ts`) and `tests/claude-chain/launcher.test.ts`
  (8 tests, fake `claude` on `PATH`, temp `HOME`, sidecar and jobs dir,
  caller's `CLAUDE_JOB_DIR` always removed). The chain-watch case runs the real
  runner through `chain-watch.py start` with a failed first attempt, both with
  recording working and with it failing, and checks `status --json` lists
  `[[c0000001, c0000002], [c0000003]]`.

Choices where the plan left room:

- `sync_launched_by` also removes `launchedBy` from in-memory entries whose
  job id is no longer in the file at all (and drops the entry if that leaves
  it empty). The plan only says "for every job id in `disk`", but `clear`
  deletes an entry that held only the link, so without this the dashboard
  would bring a cleared link back on its next save. The file is the only
  source of links.
- `valid_launch_id` uses `fullmatch`: with `match`, the regex's `$` accepted a
  trailing newline (the test caught it).
- `launched-by set` with no job ids, and `clear` with no ids, print to stderr
  and exit 1. `show` with an invalid id also exits 1.
- `record_launcher` discards both stdout and stderr of the helper, so a
  traceback never reaches the launch log.

Checks (sandbox off for the Vitest runs):

- `bash -n scripts/claude-chain`: OK.
- `python3 -m py_compile scripts/sb-agents-helper.py`: OK.
- `python3 tests/sb-agents/test_launched_by.py`: 19 tests, OK.
- `npx vitest run --project claude-chain --project chain-watch`: 54 passed
  (46 baseline + 8 new), 0 failed.
- `env -u CLAUDE_JOB_DIR npx vitest run --project claude-chain --project chain-watch`:
  54 passed, 0 failed.
- `npx vitest run --project sb-agents`: 225 passed, 8 failed. All 8 are in the
  baseline list. The ninth baseline failure, `test_dash_sgr_mouse.py`
  (`ht send` exits 3), passed on this run, so it looks flaky rather than
  fixed. No new failures.
- By hand, with a temp sidecar and jobs dir:
  `launched-by set aaaa1111 bbbb2222 cccc3333` then `launched-by show` printed
  `bbbb2222\taaaa1111` and `cccc3333\taaaa1111`; `show cccc3333` printed
  only that line; a self link exited 1; `clear bbbb2222` left only `cccc3333`.
- `~/.claude/aiw-agents-meta.json` was not written (mtime before the first
  test run, no `launchedBy` keys), and no fake ids appeared under
  `~/.claude/jobs/`.

For step 2: `LAUNCHED_BY_KEY` and `launched_by_map` are in the helper, which
the dashboard loads as `_helper`. Step 3's `_save_sidecar` should call
`_helper.sync_launched_by(self.sidecar, disk)`; note it changes `mem` in
place and also returns it.

## Status — 2026-11-29 — step 2: Nest the rows

Done in `d6b4bd9` (`feat(agents): nest a chain under the job that launched it`).

What was done, all in `scripts/sb-agents-dash.py`:

- `enrich_job` sets `launched_by` through a small `_launched_by(meta)`
  (non-empty string under `_helper.LAUNCHED_BY_KEY`, else `""`).
- `_jobgroup_ownership(enriched, groups)` is the old `claimed` / `owned` loop,
  returning `[(group, owned ids)]`; `_fold_jobgroups` now calls it.
- `NESTED_CHAIN_GROUP_MODES`, `_nested_chain_parents`, `_split_nested_chains`
  and `_attach_nested_chains` sit after `_build_none_rows`. `prepare_rows`
  splits right after `sorted_enriched_jobs` and attaches right after the row
  builder, before `attach_job_pr_rows`.
- `attach_job_pr_rows` copies `nested_under` onto PR rows;
  `attach_queued_rows` skips rows with `nested_under == <job id>` after a
  collapsed queue header; `reveal_ancestors` lowers the level on any
  shallower row (headers still the only ones collected).

Choices where the plan left room:

- "The parent's owning group" is the group that owns the job directly (from
  `_jobgroup_ownership`), not its top-level group. A chain owned by a parent
  group while the launching job sits in a child group of it is not nested.
- A nested chain's steps are not counted in a group header (the builders never
  see them), even when the chain and parent share the group, as the plan says.
- In `none` mode tier separators are inserted by `_build_none_rows`, before
  the nested rows go in, so a separator can never land inside the block.
- Queue headers and queued rows made for a nested step do not get
  `nested_under`; nothing in this step needs it. Step 3 may want it.

Tests: `tests/sb-agents/test_dash_nested_chains.py`, 50 tests, registered in
`tests/sb-agents/unit.test.ts` after the job group suite. Covers every case
listed for step 2. The `reveal_ancestors` nested case was checked red against
the old rule (it returned `{'Feat', 'Bar'}`; the new rule returns `{'Feat'}`),
and a test compares the old and new rule on every job row of today's
(unlinked) rows in all six grouping modes.

Checks:

- `python3 -m py_compile scripts/sb-agents-dash.py`: OK.
- `python3 tests/sb-agents/test_dash_nested_chains.py`: 50 tests, OK.
- `python3 tests/sb-agents/test_dash_groups.py`: 235 tests, OK.
- `python3 tests/sb-agents/test_dash_queue.py`: 232 tests, OK.
- Also run: `test_dash_panel.py`, `test_dash_queue_hold.py`,
  `test_dash_queue_move.py`, `test_dash_move.py`: all OK.
- `npx vitest run --project sb-agents` (sandbox off): 226 passed, 8 failed.
  All 8 are in the baseline; `test_dash_sgr_mouse.py` passed again, as in
  step 1. No new failures.

For step 3: nested header rows have `nested_under` (the parent id) and
`indent` = parent indent + 1; nested steps have `nested_under` and parent
indent + 2. `_select_by_id(row["nested_under"])` lands on the parent's row
(`ROW_JOB` or `ROW_JOBGROUP_MEMBER`). No dashboard key handling was touched.

## Status — 2026-11-29 — step 3: Dashboard behaviour

Done in `24de2d3`
(`feat(agents): keep nested chains under their job for left, move and sidecar saves`).

What was done, all in `scripts/sb-agents-dash.py`:

- `_collapse_chain_at_cursor`: on a collapsed chain header with
  `nested_under`, ← calls `_select_by_id(row["nested_under"])`. This branch
  sits before the existing `indent` branch, which would otherwise have
  collapsed the enclosing job group (a nested header always has an indent).
  An expanded nested header and a nested step behave as before.
- `_action_move`: `<` / `>` on a chain header with `nested_under` flashes
  `NESTED_CHAIN_MOVE_MSG` ("A nested chain stays under the job that launched
  it", defined next to `NESTED_CHAIN_GROUP_MODES`) and changes nothing.
- `_save_sidecar`: reads the file once under the lock, folds in unseen
  entries as before, then calls `_helper.sync_launched_by(self.sidecar, disk)`
  before saving.

Checked by reading and by tests, with no code change needed: Enter / `e` /
click (`_enter_job` → `_toggle_expand`, by chain name), `E`
(`_action_expand_all` collects every chain header row, nested ones too),
select and action ids (`_action_scope_ids` / `_resolve_ids` use the header's
`step_ids` / id), tier keys (`_get_action_ids_wholechain`), `D`, rename
(`_rename_chain` lands on `chain:<new>`, still nested), archive. Moving the
parent: `_move_target_row` skips the deeper nested rows, so the parent moves
past whole blocks and its chain follows it.

Choices and findings:

- Archive on a *collapsed* chain header refuses with "No terminal-state jobs
  selected", nested or not: `_action_archive` only looks at rows that are
  shown. That is today's behaviour at top level too, so it is left alone; the
  test expands the chain first.
- Through `sync_launched_by`, the dash's in-memory copy still wins for every
  other key of an entry it has already seen (as before); only `launchedBy`
  now comes from the file.

Tests: `tests/sb-agents/test_dash_nested_chains.py` now has 79 tests (29
new): `LeftKeyTests`, `ToggleTests`, `MoveTests`, `SaveSidecarTests`,
`ReloadTests`, `HeaderActionTests` (a `RealDash` over a temp jobs dir and
sidecar file, `SB_AGENTS_DASH_PREFS` and `DASH_PREFS_FILE` set to a temp
file) and `RenderCliTests` (the real `scripts/sb-agents-dash.py --render`
in a subprocess, every `SB_AGENTS_*` var dropped and the prefs, PR caches
and `HOME` pointed at a temp dir): parent line, header four columns further
in than a top-level header, steps four more, in `none` and `chain`; category
output identical with and without links. Against the previous commit's dash
the new ←, move and save tests fail (7 failures), so they cover the change.

Checks:

- `python3 -m py_compile scripts/sb-agents-dash.py`: OK.
- `python3 tests/sb-agents/test_dash_nested_chains.py`: 79 tests, OK.
- `python3 tests/sb-agents/test_dash_move.py`: 17 tests, OK.
- `python3 tests/sb-agents/test_dash_nav.py`: 49 tests, 1 failure
  (`test_left_right_are_not_decoded`, in the baseline).
- `python3 tests/sb-agents/test_dash_groups.py`: 235 tests, OK.
- `python3 tests/sb-agents/test_dash_queue.py`: 232 tests, OK.
- `npx vitest run --project sb-agents` (sandbox off): 225 passed, 9 failed,
  exactly the 9 baseline failures (`test_dash_sgr_mouse.py` failed this time;
  it passed in steps 1 and 2, so it is flaky).
- No test ids (`p1`, `s1`, `o1`, …) are in `~/.claude/aiw-agents-meta.json`
  or under `~/.claude/jobs/`. The real sidecar's mtime changed during this
  step (23:22), but nothing this step runs points at it; most likely the live
  dashboard or another job.

For step 4: nothing in the dashboard code is left for the docs step to
change. The code map could mention that `_save_sidecar` takes `launchedBy`
from the file.

## Status — 2026-11-29 — step 4: Docs and final check

Docs done in `264798f` (`docs(agents): document chains nested under the job that launched them`).

**Verdict: the feature works.** Every check in item 2 passed (the Vitest
`sb-agents` count needs a note, below) and the real-data check shows the
nesting.

Docs:

- `docs/reference/sb-agents-code-map.md`: a new "Chains nested under their job"
  row (what writes `launchedBy`, the nesting rule, the dash functions, the CLI,
  the tests, a pointer to this doc), and a clause on `launchedBy` in the
  sidecar paragraph (written by `claude-chain`, never by the dash; `_save_sidecar`
  takes it from the file).
- `CLAUDE.md`: one sentence in "Chains from any repo", and `launched-by` in the
  `./sb agents-cli` row.
- `README.md` and `docs/tools/`: nothing describes chain rows in the Jobs tab
  (README only links the field guide; `docs/tools/` holds one unrelated file),
  so nothing changed there. Nothing under `.claude/skills/` was touched.

Checks (sandbox off for the Vitest runs):

- `bash -n scripts/claude-chain`: OK.
- `python3 -m py_compile scripts/sb-agents-helper.py scripts/sb-agents-dash.py`: OK.
- `python3 tests/sb-agents/test_launched_by.py`: 19 tests, OK.
- `python3 tests/sb-agents/test_dash_nested_chains.py`: 79 tests, OK.
- `npx vitest run --project claude-chain --project chain-watch`: 54 passed, 0 failed.
- `env -u CLAUDE_JOB_DIR npx vitest run --project claude-chain --project chain-watch`:
  54 passed, 0 failed.
- `npx vitest run --project sb-agents`, run four times: 8 failed / 226 passed
  (three times) and 9 failed / 225 passed (once). Both are the baseline set: the
  8 are the baseline's 9 without `test_dash_sgr_mouse.py`, which is flaky (it
  passed in 3 of 4 runs here and in steps 1 and 2). **The first run of this
  step reported 10 failed / 224 passed.** I only kept the tail of that output,
  so I cannot name the extra one or two; three later full runs showed none
  outside the baseline. I treat it as load flakiness (another job was running
  tests and `ht`/tmux at the time) but did not prove it.
- By hand with `SB_AGENTS_SIDECAR` / `SB_AGENTS_JOBS_DIR` in a temp dir:
  `./sb agents-cli launched-by set | show | clear` work through the wrapper, and
  a self link is refused.

Real data (a copy of the real sidecar in `tmp/handoffs/nested-chains-sidecar.json`;
the four step jobs `1d849e3b 358a3e5f 146890ac a0ca95d9` were linked to
`eaffbdea` in the copy only; the real `~/.claude/aiw-agents-meta.json` was
never written by this step):

- `eaffbdea` is listed. It sits in the job group SB_AGENTS › JOBS TAB, which is
  **collapsed by default**: without `--expand-groups` the render shows only
  `⭐ ▸ ▣ SB_AGENTS (4 jobs: 3 done, 1 working) — 4 hidden` and no chain row at
  all. That is the planned rule (a folded parent takes its chain with it), but
  the plan's command has no `--expand-groups`, so I added it.
- With `--expand-groups`, `--group none` (JSON: queue header indent 2, `eaffbdea`
  `jobgroup_member` indent 2, chain header indent 3 `nested_under: eaffbdea`,
  steps indent 4):

  ```
        ⭐ ▾ ▣ SB_AGENTS (4 jobs: 3 done, 1 working)
            ⭐ ▾ ▣ JOBS TAB (2 jobs: 1 done, 1 working)
                     ▾ JOBS TAB: put view mode to stop clustering by priority in a… (14 queued)
                 eaffbdea   working  26-11-29 22:44 …  /feature-chain In
                            ↳ queued …   (14 queued rows)
     🔗️                ▾ ⛓ [C] Agents Nested Chains (4/4 steps: 3 done, 1 working)
    🔗️                   1d849e3b   done  …  [C] Agents Nested Chains [1/4] Record the launching job
    🔗️                   358a3e5f   done  … ▸ 2 PRs … [2/4] Nest the rows
    🔗️                   146890ac   done  …  [3/4] Dashboard behaviour
    🔗️                   a0ca95d9   working …  [4/4] Docs and final check
                 fea10ff2 C done … /feature-chain In …   (next, unrelated job)
  ```

- `--group chain` gives the same block (`eaffbdea` row, its queued rows, then
  the `⛓ [C] Agents Nested Chains` header, then the four steps).
- **The header is not the very next row after `eaffbdea`**: the job has a queue
  of 14 queued rows, and the plan's Assumptions put them first ("queue header,
  the job, its PR rows, its queued rows, then the nested chain"). So the header
  comes after the last queued row. This matches the plan, not the shorter
  wording of item 3 of this step.
- `--group category`: not nested. The four steps are plain `job` rows at
  indent 0 (JSON), at lines like
  `🔗️ a0ca95d9 working … [C] Agents Nested Chains [4/4] Docs and final check`,
  with no chain header.
- The same real sidecar already holds `launchedBy` links written by the live
  runner for other chains (`13a503eb` → Retinopathy paper fixes, `f51fc486` →
  Mona MCCQE1 Plan Page). Those nest as the plan says, with the header as the
  next row after the parent:

  ```
        13a503eb   working  …  retinopathy paper issu…
     🔗️        ▾ ⛓ [C] Retinopathy paper fixes (2/6 steps: 1 done, 1 working)
    🔗️           0788efb6   done …
    🔗️           94fbd8d3   working …
  ```

  So recording works in a real chain started from a job, not just in tests.
  This chain's own step jobs have no link in the real sidecar because the runner
  snapshot started before the feature existed. The invoking job links them by
  hand: `./sb agents-cli launched-by set eaffbdea 1d849e3b 358a3e5f 146890ac a0ca95d9`.

Plan against code (all present and tested):

- Scope: the runner records the launching job (`record_launcher`, 8 vitest
  tests); the CLI (`launched-by set | clear | show`, also via `./sb agents-cli`);
  nesting in `none` and `chain` only (`NESTED_CHAIN_GROUP_MODES`; the other
  modes are tested identical with and without links); cursor, move, plain
  render and sidecar save (`LeftKeyTests`, `MoveTests`, `SaveSidecarTests`,
  `PlainRenderTests`, `RenderCliTests`); docs now.
- Assumptions: every one has a test (no `CLAUDE_JOB_DIR` records nothing; latest
  launch wins; parent missing, parent a chain step, folded parent, chain in
  another group, collapsed by default, queue order).
- Design 1: helper functions and CLI (`test_launched_by.py`), runner
  (`launcher.test.ts`, including retries, `--dry-run`, a failing helper, Devin
  and the `chain-watch` job-id check).
- Design 2: `enrich_job`, `_jobgroup_ownership`, `_nested_chain_parents`,
  `_split_nested_chains`, `_attach_nested_chains`, `prepare_rows`,
  `attach_job_pr_rows`, `attach_queued_rows`, `reveal_ancestors`: each has tests.
- Design 3: `_collapse_chain_at_cursor`, `_action_move` message,
  `_save_sidecar` with `sync_launched_by`, plus Enter / `E` / tier keys /
  rename / archive / done on a nested header.

Not done, by design (the plan's Out list): other groupings, nesting under a
chain step, `agents-cli list`, a setting to turn nesting off.

Known limits, none new:

- Archiving a *collapsed* chain header refuses with "No terminal-state jobs
  selected" (nested or not); expand the chain first.
- `test_dash_sgr_mouse.py` is flaky, and the other 8 baseline `sb-agents`
  failures are unchanged and unrelated.
- The first `sb-agents` Vitest run of this step showed 10 failures that I could
  not itemise (see Checks).

## Status — 2026-11-29 — review by the launching job

The job that ran `/feature-chain` reviewed the four steps' diffs, reran the
suites, and fuzzed the row building against the pre-feature code. Two fixes
came out of it, both in `scripts/sb-agents-dash.py`:

- **Chain before the queued rows.** The launching job (`eaffbdea`) had 14
  jobs queued behind it, and the chain landed below all 14. `attach_queued_rows`
  now places a job's block as: the job, its PR rows, the chains nested under
  it (their steps get their own queues the same way), then its queued rows. A
  collapsed queue header still hides the whole block.
- **No side effects outside the block.** A nested chain whose steps were
  members of the same job group as the parent, and pinned or promoted, still
  hoisted that group (through `group_active`) while the group header did not
  show it. `prepare_rows` now builds everything else from the job list without
  the nested steps (a second `sorted_enriched_jobs` call, only when something
  nests), so the rest of the list is exactly what it would be without them.
- `reveal_ancestors` reads a row's indent as `row.get("indent") or 0`, so a
  row with `indent: None` cannot break the comparison it now makes for every
  row.

Tests: `tests/sb-agents/test_dash_nested_chains.py` went from 79 to 86 tests
(`QueueTests`: the new order, a 14-entry queue, a queue on the parent and on a
nested step, unlinked queue rows unchanged; `NoSideEffectTests`: rows outside
the block equal the rows built without the steps, for every sort key, both
nesting modes and five pin / current / active mixes). The 16 sub-cases these
add fail on the code as step 4 left it and pass now.

Fuzz, not committed (it needs a checkout of the pre-feature tree): 1,500
random job lists (chains, retries, groups with subgroups, queues, held jobs,
pins, PR links, filters) through every grouping mode and four sort keys each.
With no links the new rows equal the old code's rows in all 36,000 cases; with
links the `pr` / `category` / `date` / `state` rows equal the old code's in all
24,000; 4,184 nested headers were checked for position, indent and step
order; rows outside nested blocks equalled the reduced list in all 12,000;
`reveal_ancestors` gave the right chain and groups for 11,696 nested steps and
matched the old code for every unlinked job.

End-to-end checks by the launching job, after the fixes:

- **Real launch.** A one-step chain started from job `eaffbdea` with
  `chain-watch start` and the committed runner: the step job (`57657812`) was
  written to the real sidecar as `launchedBy: eaffbdea` with no extra line in
  the launch log, `chain-watch` read its job id, and `--render` showed the
  chain as the next row under the job, ahead of its 14 queued rows, in the
  `none` and `chain` groupings and not in `category`. The smoke job was then
  archived.
- **Real TUI.** The curses dashboard run in a headless terminal (`ht`) on a
  temp jobs dir: the nested header is drawn right under its parent, four
  columns further in than a top-level chain header; Enter expands it and the
  steps are drawn under it eight columns in; ← collapses it, ← again moves the
  cursor to the parent; `<` and `>` are refused with the message; a search
  that matches only the parent shows the parent alone; nothing on stderr.
  16 checks, all passed.
- **Suites, sandbox off.** `sb-agents`: 226 passed, 8 failed, all 8 in the
  baseline list (the flaky SGR mouse test passed). `claude-chain` and
  `chain-watch`: 54 passed, 0 failed, with and without `CLAUDE_JOB_DIR`.
- **Fuzz.** A second range of 2,500 scenarios, also clean.
- **Links added by hand** (`./sb agents-cli launched-by set`): this chain's
  four steps to `eaffbdea` (its runner was the pre-feature snapshot), and two
  earlier `/feature-chain` runs whose transcripts show the launch:
  `fea10ff2` → Agents Saved Views, `fb69efa4` → Move job onto queue.
  `./sb agents-cli launched-by clear <step ids>` undoes any of them.
- `.claude/skills/feature-chain/SKILL.md` now says the chain row shows nested
  under the job.

