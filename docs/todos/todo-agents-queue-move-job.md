# Move a running or paused job onto an existing queue

Reworked on 2026-11-30 by `docs/todos/todo-agents-queue-park.md`: the held job is now a parked job that keeps its row and history, is paused with no question, and is always continued as the same session.

Plan for a `./sb agents` feature. Built by the chain
`docs/prompts/agents-queue-move-job-2026-11-28-prompt.md`. Each chain step is a
fresh agent that knows only this doc and its own prompt.

## Goal

In the Jobs tab of `./sb agents`, let the user take a job that is already
running (or paused) and put it at the end of an existing queue. The job is
frozen and waits there; when the queue reaches it, the queue resumes it. The
job is the same session the whole time, so its transcript and history are
kept. Anything already queued to run after that job comes along, in the same
order, so the two queues become one.

## Background: how queues work today

Read `docs/reference/sb-agents-code-map.md` first. Do not search for files.

- A queue is a real job (the "root") plus entries in `~/.claude/jobs/queue.json`
  that wait behind it. Each entry has `id`, `after` (a list: a job id, a Devin
  session id, or `queued:<entry id>`), `backend`, `category`, `name`, `prompt`,
  `cwd`, `group_id`, `created`, and optionally `paused`, `error`, `model`,
  `effort`. Code: `scripts/sb-agents-helper.py`, section
  `# ── Run-after queue` (`read_queue`, `enqueue`, `remove_queue_entry`,
  `claim_queue_entry`, `settle_queue_dependents`, `queue_tick`,
  `launch_queued`, `parent_status`, `entry_verdict`, `queue_root_job`).
- A detached watcher (`sb agents-cli queue-watch`, `cmd_queue_watch` →
  `queue_tick`) launches an entry once all its parents are finished: it claims
  the entry (`claim_queue_entry`), calls `launch_queued`, then
  `settle_queue_dependents(qid, jid)` re-points entries waiting on
  `queued:<qid>` at the new job id. The new job becomes the queue's root.
- Pause is SIGSTOP / SIGCONT on the job's process tree (`pause_targets`,
  `pause_tree`, `resume_tree`, `job_paused`, `pause_resume_ids` in the
  helper). "paused" is derived from `ps`, never stored. `parent_status`
  already returns `running` for a paused parent, so steps behind a paused job
  keep waiting.
- Dashboard (`scripts/sb-agents-dash.py`): `build_rows` → `attach_queued_rows`
  puts a `ROW_QUEUE_HEADER` row, the root job row and one `ROW_QUEUED` row per
  entry (`queued_row`) under each root, in the order `_collect_queue_entries`
  gives (breadth-first over each entry's first parent, file order among
  siblings). Queue actions: `_action_queue_after` (`A`),
  `_action_queue_editor` (`C`, uses `chain_tree_nodes` / `chain_node_line` /
  `_queue_editor_key`), `_action_launch_queued_now` (Enter on a queued row),
  `_remove_queued` / `_remove_queues` (`x`), `_pause_queued_rows` (`p`),
  `_action_pause` (`Z`), `_open_in_claude` (resumes a paused job before
  attaching), `_confirm` (yes/no modal), `_fuzzy_pick` / `_menu_frame`
  (pickers), the `.` Actions menu builders around the `"Queue editor…"`
  entries, and the Jobs-tab key dispatch (`elif ch == ord("A")` … block).
- Tests: `tests/sb-agents/test_dash_queue.py` and `test_dash_pause.py`
  (Python `unittest`, run by `tests/sb-agents/unit.test.ts`). They load the
  scripts with `importlib` and use small fake dashboard classes that borrow
  `Dashboard` methods.

## Scope

In:

- A new kind of queue entry: a **held job** (an entry with a `job_id`).
- A new shown state, `held`, separate from `paused`.
- A dashboard action "Move to a queue…" on a live job row, with a queue
  picker and a "pause it first?" modal for a running job.
- The moved job's own queued steps move with it, order kept. Its old queue
  goes away.
- The watcher resumes a held job when the queue reaches it, and keeps it
  frozen until then.
- Guards so a held job is not resumed by the normal resume paths.
- Claude jobs and Devin sessions (both already support pause).
- Tests, `?` help, the code map and the dashboard work history.

Out:

- Moving a job to a position other than the end of the queue (the existing
  `<` / `>` reorder keys work on the held row afterwards).
- Moving several jobs in one action.
- Moving a `claude-chain` step job (`ROW_CHAIN_STEP`) or a finished job.
- Moving a job that is already held (take it out of its queue first).
- Creating a new queue behind a job that has none (`A` already does that for
  new prompts).
- A CLI command that moves a job. The CLI only lists, removes and refuses to
  resume held jobs.
- Pushing or opening a PR.

## Assumptions

These were chosen without asking the user.

1. "Running" means the job's process is alive and not paused: working, idle
   or blocked all count.
2. The job is never relaunched or copied. Holding is SIGSTOP on the same
   session and resuming is SIGCONT, so the transcript and history are
   untouched. This is how "the stream/history doesn't get erased" is met.
3. The special state is called `held`.
4. While held, the job's normal row is hidden from the Jobs table. It shows
   only as a row inside the queue. This is how "no copy outside the queue" is
   met.
5. The job goes to the **end** of the chosen queue: behind the last entry in
   display order (`_collect_queue_entries` order). In a queue with parallel
   branches that means it waits for that last entry's branch only.
6. Taking a held job out of the queue (`x`) leaves it as a normal paused job
   (still frozen, `Z` resumes it). Steps behind it stay in the queue and wait
   on what it waited on (what `remove_queue_entry` already does).
7. Resuming a held job early is possible but takes a confirm: Enter on the
   held row ("launch now"). `Z`, the step-level `p`, opening the job and
   `agents-cli resume` all refuse.
8. If a held job's process is gone when the queue reaches it (reboot, daemon
   restart), the step fails with a clear error and the steps behind it wait.
   Nothing is relaunched.
9. An already-paused job is moved without the "pause first?" modal (the
   picker is the confirmation).

## Repos and branches

Only the Sarban workspace repo (`/Users/andfaulkner/projects/ai-tools/sarban`).
Work in place on the current branch (`main`). No worktree. No push, no PR.

## Commit format

```
type(scope): description
```

For example `feat(agents): hold a running job in a queue`. Lines under 100
characters. No `Co-Authored-By` or other trailers. Name the files on both
commands: `git add -- <file>…` then `git commit -m "…" -- <file>…`. Never
`git add -A`, `git add .`, `git commit -a` or a bare `git commit`.

## Design

### Data model (`scripts/sb-agents-helper.py`)

A held-job entry is a normal queue entry plus `"job_id": "<job or Devin
session id>"`. `prompt` must stay non-empty (`read_queue` drops entries
without one): store the job's original prompt (`intent`) or, when unknown,
its name. `name` / `category` / `backend` / `cwd` / `group_id` are copied
from the job. No other new file.

Add near the other queue helpers:

- `entry_is_held(entry)` → `bool(entry.get("job_id"))`.
- `held_job_ids(entries)` → `{job_id: entry}` for held entries.
- `queue_tail_ref(entries, root_id)` → what a step added at the end of
  `root_id`'s queue waits behind: `queued:<id>` of the last entry in
  breadth-first order over first parents (the same order as the dashboard's
  `_collect_queue_entries`), or `root_id` when nothing waits behind it.
- `hold_job_in_queue(jobs_dir, job_id, target_root, *, backend, name,
  category, prompt, cwd, group_id="")` → `(entry, error)`. Under
  `queue_lock`, in one write:
  1. Refuse (return `(None, "<reason>")`) when `target_root == job_id`, when
     `job_id` is already held, when `target_root` is itself a held job, or
     when `queue_root_job` of the tail would be `job_id` (a cycle).
  2. `tail = queue_tail_ref(entries, target_root)`, computed **before** the
     job's own steps are touched.
  3. Build the held entry with `new_queue_entry(tail, …)` plus `job_id`.
  4. In every other entry, replace `job_id` in `after` with
     `queued:<held entry id>` (multi-parent lists too, duplicates dropped).
     This is what moves the job's own queue across with its order kept.
  5. Append the held entry, `resolve_gone_parents`, `write_queue`.
- `resume_held_job(entry, jobs_dir)` → `(job_id, error)`. Find the live
  process the way `pause_resume_ids` does (`read_roster()` for Claude,
  `devin_lock_pid` for Devin). No live process → `("", "held job is no longer
  running")`. `resume_tree` signalled nothing → `("", "could not resume the
  held job")`. Otherwise `(entry["job_id"], "")`.
- `launch_queued`: when `entry_is_held(entry)`, return
  `resume_held_job(entry, jobs_dir)` and do nothing else (no category or
  group write). `queue_tick` and `_action_launch_queued_now` then work
  unchanged: claim → launch → `settle_queue_dependents(qid, job_id)` points
  the steps behind it back at the real job, which becomes the queue's root.
- `enforce_holds(jobs_dir, roster, procs, children)` → list of job ids
  re-frozen. For each held entry whose job has a live process that is not
  paused (`job_paused` false): take `queue_lock`, re-read the queue, and only
  if the entry is still there call `pause_tree`. Call it at the top of
  `queue_tick` (after `queue_snapshot`, before the launch loop; it needs the
  roster and process table, so read those first even when nothing is
  pending) and add a `(qid, "re-held", job_id)` event for the log. The lock
  re-check keeps it from re-freezing a job that the dashboard has just
  claimed for "launch now".
- `set_queue_paused` skips held entries (a held step is never given the
  `paused` flag). `QUEUE_EDITABLE_FIELDS` stays as is; the dashboard blocks
  the edits (below).
- `pause_resume_ids(ids, action)`: for `resume`, an id that is a held job is
  not resumed. Print `<id>: held in a queue (step <qid>) — sb agents-cli
  queue --rm <qid> takes it out first` and count it as a failure. It needs
  the jobs dir to read the queue: `cmd_pause_resume` already has `args`, so
  pass `resolve_paths(args)[0]` through (keep the default so existing callers
  and tests still work).
- `cmd_queue` listing: state column shows `held` for a held entry (width 6
  already fits) and the line ends with `job <job_id[:8]>`.
- `cmd_list` (`agents-cli list`): a job that is held shows state `held`
  instead of `paused`.
- `_doctor_queue`: a held entry whose job is not in `known_ids`, not archived
  and not a Devin session is an issue (`queue <qid>: held job <id> not
  found`) and is removed by the existing fix.
- Add `STATE_HELD = "held"` beside `STATE_PAUSED`, and a colour for it in the
  helper's ANSI state colours (same blue as `paused` is fine).

### Dashboard rows (`scripts/sb-agents-dash.py`)

- `build_rows`: split `jobs` into shown and held (`_helper.held_job_ids(queue)`).
  Only shown jobs go to `sorted_enriched_jobs`, so a held job has no normal
  row in any grouping mode, group or chain. Keep passing **all** job ids as
  `known_ids` to `attach_queued_rows`. `self.jobs` stays unfiltered (the
  chain / group / queue syncs need it), as it does for the scope filter.
- `queued_row(entry, parent=None, indent=0, orphan=False, job=None)`: for a
  held entry set `"held": True`, `"job_id"`, state `held` (or `failed` when
  the entry has an error), and copy from the job, when it is known, what the
  read-only views need: `session_id`, `cwd`, `pid`, `backend`, `alive`.
  `attach_queued_rows` takes a `held_jobs` map (job id → enriched job row or
  raw job) and passes it down. A held entry whose job is unknown still
  renders (state `held`, name from the entry).
- `chain_tree_nodes` / `chain_node_line` (queue editor): same `held` state
  and flag on the node.
- State colour map (the dict with `"queued": C_DIM, "paused": C_BLUE`): add
  `"held"`. Add `held` to `STATE_ORDER` next to `paused` if rows of that
  state can reach a sort.
- Plain modes (`_plain_queued_row`, `--render`, `--render-json`): show
  `held`.
- The title-row job count: count only shown jobs, so a held job is not
  counted twice.

### Dashboard guards for a held row

A held row is `ROW_QUEUED` with `row["held"]`.

| Key / action | On a held row |
|--------------|---------------|
| Enter (`_action_launch_queued_now`) | Confirm text becomes `Resume this held job now, ahead of the queue?`. Yes → the existing claim / `launch_queued` / settle path. Flash `Resumed: <name>` |
| `x` (`_remove_queued`) | Confirm text becomes `Take this job out of the queue? It stays paused — Z resumes it`. Then `remove_queue_entry`. After reload, select the job's normal row |
| `x` on a queue header (`_remove_queues`) | When the queue has held steps, add a line to the confirm: `N held job(s) stay paused` |
| `Z` (`_action_pause`) | No change to the job. Flash `Held in a queue — Enter resumes it now, x takes it out` |
| `p` (`_pause_queued_rows`), queue editor `p` | Refuse: `A held job is already paused` (skip held rows in a mixed selection) |
| `K` (`_action_stop`) | Refuse: `Held job — x takes it out of the queue first` |
| `i` / `e` edit prompt, `B` backend, model / effort, Ctrl-R rename, queue editor `e` / `b` / `r` | Refuse: `A held job can't be edited — it is a running session` |
| `v` peek, `i` view prompt | Show the job's transcript peek / original prompt (read-only), using the job fields on the row |
| `<` / `>`, `{` / `}`, Space, `A` (queue after it) | Unchanged: they work on the entry |
| `_open_in_claude` (also reached by `--open <id>`) | If the id is a held job: do not resume or attach. Flash the same `Held in a queue…` message |

`_resume_rows` is also called by stop / delete paths for paused rows. A held
job has no normal row, so those paths cannot reach it; do not add a resume
there.

### Dashboard action: "Move to a queue…"

New method `_action_move_to_queue` on `Dashboard`.

1. Row: the cursor row (if rows are selected with Space and it is not exactly
   one job, flash `Move one job at a time`). It must be `ROW_JOB` or
   `ROW_JOBGROUP_MEMBER` and pass the same liveness test as
   `_pause_eligible_rows`. Otherwise flash why: a held row → `Already in a
   queue — x takes it out first`; another queued row → `Queued job is not
   running yet`; a chain step or header → `A chain step can't be moved to a
   queue`; a finished job → `Only a running or paused job can be moved to a
   queue`.
2. Targets: every queue in `self._scoped_queue()` (group entries by
   `_helper.queue_root_job`), minus the queue whose root is this job, minus
   queues whose root is not a known job. None left → flash `No other queue
   to move it to`.
3. Picker (`_fuzzy_pick`, or a `_menu_frame` list like the other pickers):
   one line per queue: the queue's name (same rule as `_queue_header_row`:
   `self.queue_names[root]`, else the first entry's name), the root job's
   name and the step count. Esc cancels with no change.
4. If the job is not paused: `_confirm("Pause this job and move it to the
   queue?", [<job name>, "→ <queue name>", "It stays paused until the queue
   reaches it."])`. No → stop, nothing changes. Yes → `pause_tree`, then read
   the process table again and check `job_paused`. Not paused → flash `Could
   not pause the job — not moved` and stop.
5. `_helper.hold_job_in_queue(…)` with the job's backend, bare name,
   category, original prompt (`_original_prompt_for_row(row)`, else the
   job's `intent`, else its name), cwd and the group the root is in. On an
   error or `OSError`: if step 4 paused the job, `resume_tree` it again;
   flash the error.
6. Clean up the merged queue's view state: drop `self.queue_names[job_id]`
   (save with `_save_queue_names`) and discard `job_id` from
   `self.collapsed_queues` (`_persist_collapsed_queues`). Un-collapse the
   target queue so the moved row is visible.
7. Start the watcher the way `_enqueue_after`'s path does (find where the
   dashboard calls `_helper.ensure_queue_watcher` and reuse it),
   `self.selected.clear()`, `self.reload(force_devin=True)`, select
   `queued:<held entry id>`, flash `Moved to queue <name>: <job name>` plus
   ` (+N queued step(s))` when the job brought steps with it.

Wiring:

- Key: `Q` on the Jobs tab, if it is unbound there (check the Jobs-tab key
  dispatch and the `?` help; `q` is quit, `Q` looked free on 2026-11-28). If
  `Q` is taken, leave the action menu-only and say so in the status section.
- `.` Actions menu: `("Move to a queue…", "Q", "_action_move_to_queue", ())`
  next to `"Queue editor…"` in the job-row menu and the multi-select menu
  that lists `"Pause / resume"`. For a held row's menu, show the entries that
  work (`Resume now…`, `Take out of the queue`, view prompt) and leave out the
  ones the guards refuse.
- `?` help, footer hints and any key-list fixtures the tests compare against.

### The worked example (must hold)

Queue A: job 1 (root, running), job 2 (entry `q2`, after job 1).
Queue B: job 3 (root, running), job 4 (entry `q4`, after job 3).
Move job 3 onto queue A →

- job 3 is frozen; a held entry `h3` exists with `after: ["queued:q2"]`,
  `job_id: job 3`.
- `q4.after == ["queued:h3"]`.
- The Jobs table shows one queue: job 1, job 2, job 3 (`held`), job 4. No
  separate row for job 3, no queue header for queue B.
- When job 1 finishes, job 2 launches as a new job. When that finishes, the
  watcher resumes job 3 (SIGCONT, same session) and `q4.after == [job 3]`.

## Steps

### Step 1 — Helper: held-job entries, watcher, CLI

Deliver everything under "Data model". Tests in
`tests/sb-agents/test_dash_queue.py` (helper side) and
`tests/sb-agents/test_dash_pause.py` (the `resume` refusal), with the process
table, roster and signals mocked as the existing tests do. Cover at least:
`queue_tail_ref` (empty queue, chain, siblings), `hold_job_in_queue` (the
worked example, a job with no steps, each refusal, multi-parent `after`),
`launch_queued` on a held entry (resumes, no new job; dead process → error),
`queue_tick` end to end (parents finished → held job resumed → dependents
re-pointed at the job id; parents running → nothing), `enforce_holds`
(re-freezes a running held job, leaves a paused one, skips an entry that was
just claimed), `set_queue_paused` skipping held entries, `cmd_queue` output,
`_doctor_queue`, `pause_resume_ids` refusing a held job.

Checks:

```bash
python3 -m py_compile scripts/sb-agents-helper.py
python3 tests/sb-agents/test_dash_queue.py
python3 tests/sb-agents/test_dash_pause.py
```

Leaves committed: `scripts/sb-agents-helper.py`, the two test files, this
doc's status section.

### Step 2 — Dashboard: held rows and guards

Deliver "Dashboard rows" and "Dashboard guards for a held row". Tests in
`tests/sb-agents/test_dash_queue.py` (or a new
`tests/sb-agents/test_dash_queue_hold.py` registered in
`tests/sb-agents/unit.test.ts` the same way `DASH_QUEUE_TESTS` is). Cover:
`build_rows` hides a held job in `none`, `chain`, `category` grouping and
inside a job group; the held row's state, flag and job fields; a held entry
with an unknown job still renders; every row of the guards table; the queue
editor node.

Checks:

```bash
python3 -m py_compile scripts/sb-agents-dash.py
python3 tests/sb-agents/test_dash_queue.py
python3 tests/sb-agents/test_dash_pause.py
npx vitest run --project sb-agents
```

Leaves committed: `scripts/sb-agents-dash.py`, tests, any fixture the change
legitimately alters, this doc's status section.

### Step 3 — Dashboard: the "Move to a queue…" action

Deliver "Dashboard action" and its wiring. Tests: every refusal in step 1 of
the action; no targets; picker cancelled; running job + confirm No (no
signal sent, queue unchanged); running job + Yes (paused, then held entry
written); pause fails (not moved); already-paused job (no pause modal);
`hold_job_in_queue` error after a pause (job resumed again); the worked
example through the action and then `build_rows` (one queue, order job 1,
job 2, job 3 held, job 4; no row for job 3 elsewhere; no header for queue
B); `queue_names` / `collapsed_queues` cleanup; menu entries and help text.

Checks: the same four commands as step 2.

Leaves committed: `scripts/sb-agents-dash.py`, tests, fixtures, this doc's
status section.

### Step 4 — Check the whole feature and document it

1. Run every check from steps 1–3 plus `npx vitest run` for the whole
   workspace (outside the sandbox if the fake-Devin tests need `nohup`).
   Fix what fails if the fix is small; otherwise record it.
2. Walk the worked example with real files, no real jobs: a temp jobs dir
   (`--jobs-dir`, and `SB_AGENTS_DASH_PREFS` pointed at a temp file), state
   files for jobs 1–4, a `queue.json` with `q2` and `q4`, then
   `hold_job_in_queue` from a short Python snippet, then
   `python3 scripts/sb-agents-dash.py --render` (check how the tests pass a
   jobs dir to `--render`) and `scripts/sb-agents agents-cli queue` against
   that dir. Confirm the order and that job 3 appears once.
3. Compare the code with every line of the Design section and the guards
   table. List anything missing.
4. Update `docs/reference/sb-agents-code-map.md` (the `queue.json` sentence:
   held-job entries, `job_id`, the `held` state, the `Q` key) and add a
   `- [x]` line for the feature to `docs/todos/todo-agents-dashboard.md` in
   the style of the queue lines there.
5. Write the final status below: what works, what does not, what was not
   tested against a real terminal or real jobs.

Leaves committed: the docs, any small fixes, this doc's status section.

## Risks

- **A long freeze kills an in-flight API request.** Already true of `Z`
  (see the pause line in `docs/todos/todo-agents-dashboard.md`): on resume
  the backend retries. Nothing to fix; say so in the docs line.
- **The held job's process dies while it waits** (reboot, daemon restart).
  The step fails with `held job is no longer running`. Do not relaunch.
- **`enforce_holds` racing "launch now" or `x`.** Both remove the entry
  under `queue_lock` before they touch the process; `enforce_holds` re-reads
  under the same lock before it signals. Keep that order.
- **The 26,000-line dashboard file.** Read only the functions named here.
  Use `grep -n` to find them; line numbers move.
- **Existing tests and frame fixtures** may pin menu contents, help text or
  key lists. Update a fixture only when the new entry is the cause, and say
  which in the status section.
- **Other jobs share this working tree.** Commit only your own files by
  name. If a file holds someone else's uncommitted changes too, leave it
  uncommitted and say so.
- **Never signal real jobs from a test or a check.** Mock
  `read_process_table`, `read_roster`, `pause_tree`, `resume_tree` and
  `_signal`, or use a temp jobs dir.
- If a step finds the design cannot work as written, choose the nearest
  thing that keeps the Goal and the Assumptions, record it in the status
  section, and carry on.

## Status


### Step 1 — Helper: held-job entries, watcher, CLI (2026-11-28)

Done in `a37cd53` (`scripts/sb-agents-helper.py`, `tests/sb-agents/test_dash_queue.py`,
`tests/sb-agents/test_dash_pause.py`). `sb-agents-dash.py` not touched.

Added (new section `# ── Held jobs` after `queue_root_job`):

- `entry_is_held`, `held_job_ids`, `queue_tail_ref`, `hold_job_in_queue`,
  `resume_held_job`, `enforce_holds`, and a private `_held_job_pid(job_id, roster)`
  → `(backend, pid)` (roster first, else `devin_lock_pid`), shared by the last two.
- `STATE_HELD = "held"`, a blue `held` in `state_color`, and `listed_state(job,
  activity, held)` (effective state, `paused` → `held` for a held job).

Changed:

- `launch_queued`: a held entry returns `resume_held_job(...)` and nothing else.
- `queue_tick`: reads roster and process table when anything is pending **or held**,
  calls `enforce_holds`, adds `(qid, "re-held", job_id)` events.
- `set_queue_paused` skips held entries.
- `pause_resume_ids(ids, action, jobs_dir=None)`: on `resume` with a jobs dir, a held
  id prints the refusal and counts as a failure. `cmd_pause_resume` passes
  `resolve_paths(args)[0]`.
- `cmd_queue`: `held` state and a trailing `job <id8>`. `cmd_list` / `_print_job_row`
  use `listed_state`. `_doctor_queue` flags `queue <qid>: held job <id> not found`
  and removes the entry with the existing fix.

Assumptions:

- `hold_job_in_queue` resolves gone parents before computing the tail, so a tail
  that just launched is followed to its job.
- `resume_held_job` also treats a pid missing from the process table as "no longer
  running".
- `enforce_holds` reports a job only when `pause_tree` signalled something, so a
  job with no pause targets is not logged as re-held every tick.
- `pause_resume_ids` checks holds only when given a jobs dir (the old two-arg calls
  behave as before). `pause` is never refused.
- A held step whose resume fails gets an `error`; the steps behind it then show
  "parent queued job failed to launch" (the existing rule for a failed launch).
  Nothing is relaunched.

Test-file fixes outside the plan:

- `test_dash_queue.py` had `if __name__ == "__main__"` above `QueueHeaderDeleteTests`,
  so that class never ran when the file was run directly. Moved the block to the end;
  those tests pass.
- `ActionEntriesAndHelpTests.test_queued_row_entries` was already failing at HEAD
  (fixture missing the Ctrl-O "Model & effort…" entry from `04a1f6a`). Updated it.

Checks: `py_compile`, `test_dash_queue.py` (237 OK), `test_dash_pause.py` (27 OK).
`npx vitest run --project sb-agents` outside the sandbox: 8 failures in cursor
navigation, the four Jira-tab suites and three `_handle_key` / `_action_new_job` cases.
None touch the queue or pause code. `test_dash_nav.py` and `test_dash_jira.py` fail the
same way with the HEAD helper; the other six were not checked against HEAD. Step 2
should expect them.

For step 2: `helper.held_job_ids(queue)` gives `{job_id: entry}`; `STATE_HELD` is the
state string.

### Step 2 — Dashboard: held rows and guards (2026-11-28)

Changed `scripts/sb-agents-dash.py`. New test file `tests/sb-agents/test_dash_queue_hold.py`
(42 tests, reuses `test_dash_queue.py`'s `RealDash` / `DashBase`), registered in
`tests/sb-agents/unit.test.ts` as `DASH_QUEUE_HOLD_TESTS`. No "Move to a queue…" action yet.

Rows:

- `prepare_rows` (what the plan calls `build_rows`; both the Dashboard and `--render` /
  `--render-json` go through it) drops held jobs before `sorted_enriched_jobs`, so they get
  no row in any grouping mode, chain or job group. `known_ids` still has every job. New
  `held_pool` param: where held jobs' fields are looked up. The Dashboard passes
  `self.jobs`, so a held job that the project scope hides still shows its fields.
- `queued_row(..., job=None)`: held entry → `held: True`, `job_id`, state `held` (`failed`
  with an error), `paused` false, plus `session_id`, `cwd`, `pid`, `backend`, `alive`,
  `intent` from the job (`_copy_held_job_fields`, enriched or raw job). Unknown job →
  still renders from the entry. `attach_queued_rows(..., held_jobs=)` passes the job down.
- `chain_tree_nodes`: `held` state, `held` flag and `job_id` on the node.
- `STATE_COLORS["held"] = C_BLUE`. The plain modes show `held` with no further change.
- `reload`: `total_jobs` leaves out held jobs.

Guards (constants `HELD_ROW_MSG`, `HELD_EDIT_MSG`, `HELD_PAUSE_MSG`, `HELD_STOP_MSG`;
methods `_held_qids`, `_held_entry_for_job`, `_refuse_held_edit`):

- Enter: `_action_launch_queued_now` asks the resume question and flashes `Resumed: …`.
  Same claim / `launch_queued` / settle path.
- `x`: `_remove_queued` asks the take-out question, then selects the job's normal row.
  The queue editor's `_queued_stub` now carries `held` / `job_id`, so `x` there works too.
  `_remove_queues` adds `N held job(s) stay paused` to the confirm items.
- `Z`: `_action_pause` flashes `HELD_ROW_MSG`. `K`: `_action_stop` flashes `HELD_STOP_MSG`.
- `p`: `_pause_queued_rows` skips held rows and refuses when only held rows are left.
  Queue editor `p` refuses.
- Edits refused: `_action_rename` (Ctrl-R), `_action_queued_backend` (B),
  `_action_queued_model_effort` (Ctrl-O), queue editor `r` / `e` / `i` / `b`.
  `_queued_edit_prompt` and `_queued_toggle_backend` also refuse a held entry.
- `v`: `_peek_job` opens `_view_thread` on the held row (its job's transcript).
  `i`: `_action_view_prompt` shows the original prompt read-only.
- `_open_in_claude`: refuses a held row or a held job id before any resume. This covers
  `--open` in the panel host. In `main`, `--open <held id>` outside the host no longer
  hands off: the dashboard starts with the held row selected.
- `job_action_entries`: a held row gets its own `.` menu (Resume now, Peek, View prompt,
  `<` / `>`, `A`, Ctrl-Alt-A, Queue editor, Take out of the queue).
- No change needed: `<` / `>`, `{` / `}`, Space, `A`, `d` (duplicates the prompt as a new
  job), `n` on a queued row, ←. The job-row paths (`_resolve_ids`, stop, delete,
  `_resume_rows`) only act on rows they find, and a held job has none.

Assumptions:

- `STATE_ORDER` does not list `held`: held rows never reach a sort, and adding it broke
  `test_dash_activity.py::test_state_rank_order`. Reverted, no fixture changed.
- Multi-select `x` (`_action_kill` over selected queued rows) also takes held rows out
  (they stay paused). It uses the existing "Remove N queued job(s)" confirm text.
- In the transcript peek, `i` / Enter on a held job is refused by `_open_in_claude`. The
  flash only shows after you leave the peek.

Checks: `py_compile` OK. `test_dash_queue.py` (232) OK. `test_dash_pause.py` (27) OK.
`test_dash_queue_hold.py` (42) OK. `npx vitest run --project sb-agents` (outside the
sandbox): 217 pass, 8 fail. These are the same 8 Step 1 listed (cursor navigation, four
Jira-tab suites, three `_handle_key` / `_action_new_job` cases). Each fails the same way on
a `git archive HEAD` copy, with identical failing test names in `test_dash_nav.py` and the
Jira suites.

For step 3: use `HELD_*` messages and `_held_entry_for_job`. The held row's `.` menu is
in `job_action_entries` (`kind == ROW_QUEUED and row.get("held")`). Add
"Move to a queue…" to the job-row and multi-select menus, not to that one.

### Step 3 — Dashboard: the "Move to a queue…" action (2026-11-28)

Changed `scripts/sb-agents-dash.py`. New test file `tests/sb-agents/test_dash_queue_move.py`
(36 tests, reuses `test_dash_queue.py`'s `DashBase`), registered in
`tests/sb-agents/unit.test.ts` as `DASH_QUEUE_MOVE_TESTS`.

Built:

- `Dashboard._action_move_to_queue`, with `_move_to_queue_row` (the refusals),
  `_move_targets` (one target per queue in `_scoped_queue()`, grouped by
  `queue_root_job`; leaves out the job's own queue, unknown roots and held roots),
  `_job_label`, `_move_prompt_for_row` and `_bare_job_name`. New constant
  `MOVE_NOT_LIVE_MSG`.
- Order: pick the queue (`_fuzzy_pick`, Esc changes nothing) → for a running job,
  `_confirm("Pause this job and move it to the queue?", …)` (No changes nothing) →
  `pause_tree`, read the process table again, `job_paused` (either one failing flashes
  `Could not pause the job — not moved`) → `hold_job_in_queue`. On an error or `OSError`
  after this action paused the job, `resume_tree` it and flash `Not moved: <error>`. An
  already-paused job skips the modal and is never resumed on failure.
- After the write: `queue_names[job_id]` dropped and saved, `job_id` and the target root
  removed from `collapsed_queues` and saved, selection cleared, `reload(force_devin=True)`
  (which calls `ensure_queue_watcher`), cursor on `queued:<held id>`, flash
  `Moved to queue <name>: <job> (+N queued step(s))`.

Wiring:

- Key `Q` on the Jobs tab (`_handle_key`, next to `C`). It was unbound there.
- `.` menu: `("Move to a queue…", "Q", "_action_move_to_queue", ())` right after
  `Queue editor…` on job and job-group-member rows (not chain steps or chain headers),
  and after `Pause / resume` in the multi-select menu (where more than one selected job
  flashes `Move one job at a time`). Not in the held-row or queued-row menus.
- `?` help: a `Q` line under Manage jobs, plus `Enter (on a held row)` and
  `x (on a held row)` lines.
- Footer: `Q=to queue` before `x=delete` in the Jobs-tab hint line.

Tests cover every refusal, no targets, the target list, the picker lines, Esc, confirm No,
Yes (paused before the entry is written), pause not confirmed by `ps`, pause signalled
nothing, already paused, write error / `OSError` after a pause (resumed), write error on
an already-paused job (not resumed), group id, prompt fallback, `[CAT]` not doubled, the
worked example through the action, `build_rows` and two `queue_tick` calls (q2 launches,
then j3 is resumed and `q4.after == ["j3"]`), `queue_names` / `collapsed_queues` cleanup,
the `Q` key, the menus, help and footer.

No existing fixture changed: `test_job_row_has_run_after_entries` checks the three entries
before the new one, so it still passes.

Assumptions:

- A row with no `pid` counts as not live, because there is nothing to pause.
- Selecting exactly one job with Space moves that job, not the cursor row.
- A partly applied pause (signalled, but `ps` does not show it stopped) is not undone,
  as the plan says ("flash and stop").
- The held entry's `group_id` is the group the target root is in (`self.groups`);
  `_sync_queue_groups` keeps it right afterwards.

Checks: `py_compile` OK. `test_dash_queue.py` (232) OK. `test_dash_pause.py` (27) OK.
`test_dash_queue_hold.py` (42) OK. `test_dash_queue_move.py` (36) OK.
`test_dash_actions_menu.py` and `test_dash_help_search.py` OK.
`npx vitest run --project sb-agents` (outside the sandbox): 218 pass, 8 fail. These are
the same 8 that Steps 1 and 2 listed. All 8 also fail on a `git archive HEAD` copy,
including the three `_handle_key` / `_action_new_job` cases.

For step 4: the code map and the work-history line still need the `Q` key.

### Step 4 — final status (2026-11-28)

**Result: the feature works as designed. No code changed in this step.** One unrelated
problem remains: 8 `npx vitest run` failures that were already there before the feature.

Changed in this step: `docs/reference/sb-agents-code-map.md` (the `queue.json` sentence now
covers held entries, `job_id`, the `held` state, `Q`, resume, re-freeze and the guards) and
`docs/todos/todo-agents-dashboard.md` (a `- [x]` line under "Queue and pause", with the
long-freeze note). `README.md` and `CLAUDE.md` do not describe queue behaviour (the only
hits are a README link and an unrelated CLAUDE.md sentence), so they are unchanged.

Checks (all run in `/Users/andfaulkner/projects/ai-tools/sarban`):

| Command | Result |
|---------|--------|
| `python3 -m py_compile scripts/sb-agents-helper.py scripts/sb-agents-dash.py` | OK |
| `python3 tests/sb-agents/test_dash_queue.py` | 232 OK |
| `python3 tests/sb-agents/test_dash_pause.py` | 27 OK |
| `python3 tests/sb-agents/test_dash_queue_hold.py` | 42 OK |
| `python3 tests/sb-agents/test_dash_queue_move.py` | 36 OK |
| `npx vitest run` (whole workspace, sandbox off) | 582 pass, 8 fail, 1 skipped (23 files) |

The 8 failures are the ones Steps 1–3 listed: cursor navigation, the four Jira-tab suites,
`_action_new_job` (single prompt step; `[CAT]`), `_handle_key` Ctrl-R and `_handle_key`
Shift-N. I ran `npx vitest run --project sb-agents` on a `git archive 685b926` copy (the
commit before the feature). All 8 fail there too. That copy failed 13 tests: the 8 plus 5
others (Jira jobs/PRs bridge, job group, PR state, queued-after-job,
`_launch_job` category). I did not look into those 5. The queued-after-job one is probably
Step 1's `__main__` / fixture fix, but I did not check the others.

Worked example (temp jobs dir under `$TMPDIR`, `SB_AGENTS_DASH_PREFS` at a temp file, no
signals sent). Jobs 1 and 3 had `state.json` (working); `queue.json` had `q2` after job 1 and
`q4` after job 3. Before: two queues (job 1 → job 2, job 3 → job 4). Then
`hold_job_in_queue(jobs, job3, job1, …)` returned no error and wrote:

```
q2        after [job1]
q4        after [queued:5d9d40aa]
5d9d40aa  after [queued:q2]  job_id job3
```

`sb-agents-dash.py --render --color never --group none --jobs-dir …` showed one queue:
job 1 (working), job 2 (queued), job 3 (`held`), job 4 (queued). `--render-json` has exactly
one row for job 3 (`queued:5d9d40aa`, `held: true`, `job_id` set), no `ROW_JOB` row for it
and no header for queue B. `sb-agents-helper.py … queue` printed `held` and `job aaaa0003`
on the held line. `resume aaaa0003` printed `held in a queue (step 5d9d40aa) — … takes it
out first`. The resume-at-the-end half (job 2 launches, then job 3 is resumed and
`q4.after == [job 3]`) is covered by `test_dash_queue_move.py`'s two `queue_tick` calls with
mocked process table and signals; I did not run a real watcher.

Design comparison (helper, dashboard, guards table, action, wiring): everything in the plan
is in the code (checked by reading the code and `grep` for each item and message text). The
differences from the plan text, all recorded in Steps 1–3:

- `build_rows` is `prepare_rows` in the code; it takes a `held_pool` argument.
- `held` is not in `STATE_ORDER` (adding it broke `test_dash_activity.py::test_state_rank_order`,
  and held rows never reach a sort).
- `_doctor_queue` also keeps a held entry whose job is in the archive or is a Devin session,
  as the plan says; it is not tested against a real archive.
- The queue's header name for the merged queue is the first entry's name ("Job 2" above),
  the existing rule when `queue_names` has no entry. Not a bug; it is not renamed.
- `agents-cli list` shows `held` only while the job is paused. A held job whose process is
  gone shows its usual state (`stale` in the example), and the queue step then fails with
  `held job is no longer running` when reached.
- `--open <held id>` outside the panel host starts the dashboard with the held row selected
  instead of attaching (Step 2).

Not tested against a real terminal or real jobs: the curses drawing and keys (`Q`, the
picker, the pause modal), SIGSTOP / SIGCONT on a real Claude or Devin session, the real
queue watcher launching a held job, `enforce_holds` against a job that something resumes,
and a held job surviving a reboot or daemon restart. A long freeze can still kill an
in-flight API request; the backend retries on resume (same as `Z`).
