# Park a job in a queue: keep its row and history, pause it automatically, always resume it

Plan for a `./sb agents` Jobs-tab fix. Built by the chain
`docs/prompts/agents-queue-park-2026-11-30-prompt.md`. Each chain step is a fresh
agent that knows only this doc and its own prompt.

This reworks the feature built on 2026-11-28 (`docs/todos/todo-agents-queue-move-job.md`,
"held jobs"). Read that doc's Design section if you need the detail of what
exists; this doc says what changes.

## Goal

Moving a job onto a queue (`Q` in the Jobs tab) must be something you can
trust:

1. The job keeps its row. Its id, dates, run time, memory, PR count, pin and
   done mark stay on screen, and Enter opens its conversation. Today the row
   turns into a blank stub that looks like a prompt that has not started.
2. A running job is paused automatically. No question first.
3. When the queue reaches the job it continues the same session. It is never
   started again from its prompt, even if its process died while it waited.
4. The waiting job has its own status, `parked`.
5. Several jobs can be moved in one go, and a job can be put behind any live
   job, not only behind a queue that already exists.

## What exists and what is wrong with it

Read `docs/reference/sb-agents-code-map.md` first. Do not search for files.

A queue is a real job (the root) plus entries in `~/.claude/jobs/queue.json`
that wait behind it. A detached watcher (`sb agents-cli queue-watch`,
`cmd_queue_watch` → `queue_tick` in `scripts/sb-agents-helper.py`) launches an
entry once its parents are finished.

Since 2026-11-28 an entry can carry `job_id`: a **held job**. `Q`
(`Dashboard._action_move_to_queue` in `scripts/sb-agents-dash.py`) freezes a
live job with SIGSTOP (`pause_tree`) and writes such an entry
(`hold_job_in_queue`). The watcher sends SIGCONT when the queue reaches it
(`launch_queued` → `resume_held_job`). The job's normal row is hidden
(`prepare_rows`) and a `ROW_QUEUED` row with `held: True` stands in for it
(`queued_row`, `_copy_held_job_fields`).

Problems, each confirmed by reading the code:

| # | Problem | Where |
|---|---------|-------|
| 1 | The stand-in row is drawn by `_queued_shell`, which blanks the id, Run, Mem, PRs and Opened cells and takes Date and Age from the queue entry. The job looks like it lost its history | `_queued_shell`, `queued_row`, `_copy_held_job_fields` |
| 2 | Enter on that row asks "Resume this held job now?" instead of showing the conversation. Opening it is refused | `_enter_job`, `_action_launch_queued_now`, `_open_in_claude` |
| 3 | A running job gets a "Pause this job and move it to the queue?" modal | `_action_move_to_queue` |
| 4 | If the job's process is gone when the queue reaches it (reboot, daemon restart, `claude stop`, Claude Code update), the step fails with `held job is no longer running`. The job never continues | `resume_held_job` |
| 5 | If the daemon restarted the session while it was frozen, the process is alive but the turn it was in is lost. SIGCONT then "resumes" a session that sits idle | `resume_held_job` |
| 6 | One job at a time (`Move one job at a time`) | `_move_to_queue_row` |
| 7 | Only a queue that already has steps can be the target. Two running jobs cannot be put in order unless one already has something queued behind it (`No other queue to move it to`) | `_move_targets` |
| 8 | A stopped or stale job (process gone, work not finished) cannot be moved at all | `_move_to_queue_row` |
| 9 | The watcher loads the helper once and runs for days. After the helper changes it keeps running the old code, so queue fixes do not take effect and old and new behaviour mix | `cmd_queue_watch` |
| 10 | The status is called `held`. In job schedulers "held" means "will not run until someone releases it", the opposite of what happens here, and this code base also says a failed parent "holds" a step | `STATE_HELD` |

## Measured on 2026-11-30 (Claude Code 2.1.332, real throwaway jobs)

These are facts the design rests on. They were measured with two real
`claude --bg` jobs running a heartbeat loop, not read from docs.

- **Freeze**: `sb-agents-helper.py pause <id>` (SIGSTOP on the children of the
  daemon's `bg-pty-host`) stopped the heartbeat at once. The job stayed frozen
  for 21 minutes, sampled every 30 s: same roster pid, the child still
  stopped, `state.json` untouched (`state: working`), no respawn by the
  daemon. `resume <id>` (SIGCONT) then let it carry on within seconds: the
  tool call in flight returned, the session made its next tool call 3 s
  later, and the transcript has no new user message. Longer freezes (hours, a
  laptop sleep) were not measured, which is one reason for the wake fallback.
- **Stop keeps the job**: `claude stop <id>` sets `state.json` to
  `state: stopped`, `tempo: idle`, removes the job from the daemon roster and
  kills the tool call that was running. The `fan` list keeps the killed tool
  call with no `doneAt`.
- **Wake keeps the job id**: `claude --bg --resume <sessionId> "<prompt>"`, run
  in the job's `cwd`, printed `note: woke session <id> with its saved options
  (--name, --model).` and `backgrounded · <id> · <name>`. Same job id, same
  directory under `~/.claude/jobs/`, same transcript file, `createdAt`
  unchanged, `state: working`. The session read the prompt and carried on with
  its task. The session id is `resumeSessionId` (or `sessionId`) in the job's
  `state.json`.
- **Wake with no prompt** gives a live but idle session: the same output ends
  with `(idle — send a prompt to start)`, `state: running`, `tempo: idle`. Its
  `state.json` still lists the killed tool calls in `fan` and `inFlight.tasks:
  1`, so `claude_state_settled` says "not settled" and a queue step behind it
  would wait for ever. So an idle job is never woken without a prompt.
- `claude --help` says `--bg --resume` "starts a copy and says so when the
  session is already running". So a session must be stopped before it is woken.
- `claude stop <id>` then `claude rm <id>` removes a throwaway job.

## Scope

In:

- The parked row shows the job's own cells and opens its conversation.
- `parked` replaces `held` as the shown status, with its own colour.
- `Q` pauses a running job with no modal, takes one job or a selection, and
  offers every live job as a target as well as every queue.
- A stopped or stale Claude job can be parked. It is woken when reached.
- Resume never restarts: SIGCONT when the frozen process is still there, a
  wake of the same session (`claude --bg --resume`) when it is not.
- The watcher restarts itself when the helper's committed code changes.
- `sb agents-cli queue --park <job> --after <job>`.
- Tests, `?` help, legend, footer, code map, the dashboard work history.
- A check with real throwaway jobs and a check of the real TUI under `ht`.

Out:

- Putting the job anywhere but the end of the queue (`<` / `>` reorder it
  afterwards).
- Parking a chain step, a job that is `done` or `failed`, or a job that is
  already parked.
- Rename, pin, done mark, tags and links on a parked row. They show, but to
  change them the job is taken out of the queue first.
- A "new queue from the selection" target.
- Changing how `Z` pauses jobs that are not in a queue.
- Pushing or opening a PR.

## Assumptions

Chosen without asking the user.

1. The status is `parked` (reasons in the next section).
2. Freezing stays the way a live job is held, because it is instant and the
   job continues in the middle of its turn. Stop-and-wake is the fallback for
   a process that is gone or was replaced, because it loses the turn in flight
   and adds a user message to the transcript.
3. A job that is woken was in the middle of a turn unless it was alive and
   idle when it was parked. A woken job gets one fixed prompt telling it to
   carry on (`QUEUE_WAKE_PROMPT`).
4. A job that was alive and idle when parked, whose process is gone when the
   queue reaches it, is not woken. The step counts as done and the queue moves
   on. `claude attach` still opens it.
5. Enter on a parked row opens the read-only transcript. `Z` resumes it now
   (after a confirm). This swaps the two from the 2026-11-28 build.
6. The queue picker is the confirmation. There is no second modal, for one job
   or for many.
7. Internal names keep `held` (`entry_is_held`, `held_job_ids`,
   `hold_job_in_queue`, `resume_held_job`, `enforce_holds`, the row flag
   `held`, the `HELD_*` constants). Only the shown status and the text people
   read change. Renaming everything would break the live dashboard between
   steps for no gain.
8. Devin sessions: parked only while live (as today). When a parked Devin
   session's process is gone it is resumed detached with `devin --resume`. No
   prompt is sent. This path is checked by tests with a fake, not a real Devin.
9. The watcher restarts only into code that is committed: the helper file must
   match `HEAD`. A file a job is still editing is never loaded.

## The status: `parked`

The status has to say three things in six characters (a queued row's state
cell is `↳ ` plus six): this is a real session with history, it is not
running, and the queue will bring it back by itself.

| Candidate | Why not |
|-----------|---------|
| `held` | In Slurm, PBS and HTCondor a held job does not run until a person releases it. That is what `paused` means in this dashboard. It also reads as "held up", and this code base uses "holds" for a step stuck behind a failed parent |
| `queued` | Already means a prompt that has not started and will be launched fresh. The whole point is to tell the two apart |
| `requeued` | In schedulers a requeued job starts again from the beginning: the exact fear |
| `waiting` | Reads as "waiting for you", which is `blocked` |
| `suspended`, `frozen` | Synonyms of `paused`. They say nothing about the queue |
| `standby`, `resumes` | Seven characters. `resumes` is a verb among adjectives and can be read as "resuming now" |

`parked` fits: you park something that was moving, it stays whole, and it
drives on from where it stopped. In concurrency code a parked thread is one
that is suspended until *something else* unparks it, which is exactly this. It
collides with no other status here and has no scheduler meaning.

How the statuses in a queue read after this change:

| Row | Status | At its turn |
|-----|--------|-------------|
| A prompt that has not started | `queued` | A new session is launched |
| The same, paused with `p` | `paused` | Nothing until `p` again |
| A job moved onto the queue | `parked` | The same session continues |
| Any step whose launch or resume failed | `failed` | Nothing; the error shows on the row |

`paused` on a normal job row keeps its meaning: frozen with `Z`, and only you
resume it.

Colour: `parked` is magenta (`C_MAGENTA`, not used by any other status).
`paused` stays blue and `queued` stays dim.

## Repos and branches

Only the Sarban workspace repo (`/Users/andfaulkner/projects/ai-tools/sarban`).
Work in place on the current branch (`main`). No worktree, no new branch, no
push, no PR.

## Commit format

```
type(scope): description
```

For example `feat(agents): show a parked job's own row inside its queue`. One
line under 100 characters, plain English, no ticket id, no `Co-Authored-By` or
other trailers. Name the files on both commands: `git add -- <file>…` then
`git commit -m "…" -- <file>…`. Never `git add -A`, `git add .`,
`git commit -a`, a bare `git commit` or `--no-verify`.

## Baseline (measured 2026-11-30 at `ccd95d8`, before any change)

| Command | Result |
|---------|--------|
| `python3 -m py_compile scripts/sb-agents-helper.py scripts/sb-agents-dash.py` | OK |
| `python3 tests/sb-agents/test_dash_queue.py` | 232 OK |
| `python3 tests/sb-agents/test_dash_pause.py` | 27 OK |
| `python3 tests/sb-agents/test_dash_queue_hold.py` | 42 OK |
| `python3 tests/sb-agents/test_dash_queue_move.py` | 36 OK |
| `npx vitest run --project sb-agents` (sandbox off) | 226 pass, 8 fail |

The 8 failures are not part of this work. Do not fix them. "Passes" for the
Vitest project means: these same 8 and no others.

- `dash > cursor navigation unit tests pass` (`test_dash_nav.py`)
- `dash > Jira tab unit tests pass` (`test_dash_jira.py`)
- `dash > Jira tab edit/comments unit tests pass` (`test_dash_jira_edit.py`)
- `dash > Jira tab transitions/assignee unit tests pass` (`test_dash_jira_change.py`)
- `dash > Jira tab prioritise/board ergonomics unit tests pass` (`test_dash_jira_board.py`)
- `dash mouse and new actions > _handle_key: Shift-N as CSI-u / modifyOtherKeys opens the new-job editor`
- `dash mouse and new actions > _handle_key: Ctrl-R triggers rename as raw byte 18 AND via CSI-u escape`
- `dash mouse and new actions > _action_new_job: single prompt step; [CAT] prefix sets category; direct claude --bg launch`

Inside the Bash sandbox the Vitest project fails 7 more (PTYs, tmux sockets).
Run it with the sandbox off. The single-file `python3 tests/sb-agents/test_*.py`
runs work inside the sandbox.

## Design

### 1. Helper (`scripts/sb-agents-helper.py`)

Everything here is in the sections `# ── Live activity`, `# ── Held jobs` and
`# ── Run-after queue`. Read those functions, not the whole file.

**Status.** Add `STATE_PARKED = "parked"` and make `STATE_HELD = STATE_PARKED`
(the dashboard still reads `STATE_HELD` until step 2). `state_color` gives
`parked` magenta. `listed_state(job, activity, held)` returns `parked` for
every job that has a held entry, whatever its process is doing (today only
when it is paused).

**What the entry records.** A held entry gains an optional `hold` object:

```json
"hold": {"pid": 69044, "mid_turn": true, "at": "2026-11-30T05:43:41.000Z"}
```

- `pid`: the job's process when it was parked. Claude: the pid the daemon
  roster gives for the job (the `bg-pty-host`). Devin: `devin_lock_pid`. `0`
  when the job had no live process.
- `mid_turn`: whether the job had work in flight. See `job_mid_turn` below.
- An entry with no `hold` (written before this change) is treated as
  `{"pid": 0, "mid_turn": true}`. `pid: 0` means "any live process counts as
  the one that was frozen".

`hold_job_in_queue` takes a new keyword `hold=None` and stores it on the entry
when given. Nothing else in it changes. `QUEUE_EDITABLE_FIELDS` does not gain
`hold`.

**`job_mid_turn(state)`** → bool, for a Claude `state.json` dict: true when
`state.get("state") == "working"` or `not claude_state_settled(state)`.

**`park_job(jobs_dir, job_id, target_root, *, sidecar_path=None, group_id="",
backend="", name="", category="", prompt="", cwd="")`** → `(entry, error)`.
The one function that parks a job. The dashboard and the CLI both call it.

1. Find the job. Claude: `<jobs_dir>/<job_id>/state.json`. Devin:
   `devin_session_by_id`. Neither → `(None, "job not found")`. `backend`, when
   given, picks which to look for.
2. Refuse a Claude job whose `state` is `done` or `failed`:
   `(None, "the job is finished")`.
3. Fill in what the caller left empty from the job: `name` (its display name
   without the `[CAT] ` prefix; `display_name` and `job_category` with the
   sidecar entry when `sidecar_path` is given), `category`, `prompt` (the
   job's `intent`, else its name, else its id), `cwd`.
4. Read the roster and the process table once. `pid` as for `hold.pid` above.
   `alive` = `pid` is in the process table.
5. `mid_turn`: Claude and alive → `job_mid_turn(state)`. Claude and not alive
   → `True` (it was cut off). Devin → `False`.
6. A Devin session that is not alive → `(None, "the session is not running")`.
7. If alive and not `job_paused(...)`: `pause_tree`, read the process table
   again, check `job_paused`. If nothing was signalled or it is not paused:
   `resume_tree` whatever was signalled and return
   `(None, "could not pause the job")`. Remember that this call froze it.
8. `hold_job_in_queue(..., hold={"pid": pid or 0, "mid_turn": mid_turn,
   "at": <now, same format as "created">})`. On an error or `OSError`: if
   step 7 froze the job, `resume_tree` it; return `(None, error)`.
9. Return `(entry, "")`.

**`QUEUE_WAKE_PROMPT`**, a module constant:

```
This session was paused while it waited for its turn in a queue, and it had to be
restarted. Carry on with the task from where you left off. If a command or a
background task was running when you were paused, check what it produced and run
it again if you need to.
```

**`resume_held_job(entry, jobs_dir)`** → `(job_id, error)`. New rules. It
still never launches the entry's prompt.

```
hold      = entry.get("hold") or {}
held_pid  = hold.get("pid") or 0
mid_turn  = hold.get("mid_turn", True)
backend, pid = the job's live process now (as _held_job_pid does today)
alive     = pid is in the process table
same      = alive and (held_pid == 0 or held_pid == pid)

same and paused        -> resume_tree; nothing signalled -> ("", "could not resume the parked job")
same and not paused    -> (job_id, "")            # something already resumed it
alive, not same, not mid_turn -> resume_tree if paused; (job_id, "")   # nothing was lost
alive, not same, mid_turn     -> resume_tree if paused, stop it, then wake it
not alive, mid_turn    -> wake it
not alive, not mid_turn -> (job_id, "")           # idle job: leave it be, the queue moves on
```

"Stop it" (Claude): `claude stop <job_id>` (30 s timeout), then wait up to
15 s for the job to leave the roster. Still there → `("", "could not stop the
parked job before waking it")`.

**`wake_parked_job(entry, jobs_dir, prompt)`** → `(job_id, error)`.

- Claude: read `<jobs_dir>/<job_id>/state.json`. Missing → `("", "parked job
  not found")`. Session id = `resumeSessionId` or `sessionId`; none → `("",
  "parked job has no session id")`. Run `["claude", "--bg", "--resume",
  <session id>, <prompt>]` with `cwd` = the state's `cwd` (else the entry's,
  else the current directory), captured, 90 s timeout. Non-zero exit → `("",
  <first line of stderr or stdout>)`. Read the id from the `backgrounded ·
  <id> ·` line of the output. No such line → use `job_id`. A different id
  means Claude started a copy: return that id (the steps behind follow the
  copy) and write a queue-log line saying so.
- Devin: run `devin_attach_cmd(devin_resume_argv(job_id), cwd, job_id,
  detached=True)` through the shell, the way `_launch_queued_devin` runs its
  command (30 s timeout, `COLUMNS` / `LINES` set). Non-zero exit → error.
  Otherwise `(job_id, "")`. No prompt is sent.
- Every wake writes one line to `queue-watch.log` with `_queue_log`:
  `<qid> woke <job id> (<why>)`, where why is `process gone` or `session was
  restarted`.

**`queue_tick`**: the event for a held entry that was resumed is
`(qid, "resumed", jid)`, not `"launched"`. Everything else in the tick is
unchanged: claim, `launch` (which is `launch_queued` → `resume_held_job`), on
an error `enqueue` the entry back with `error`, else
`settle_queue_dependents`.

**`enforce_holds`**: unchanged.

**The watcher restarts into new code.** In `cmd_queue_watch`:

- At start, note the helper file's `st_mtime_ns` (`HELPER_PATH`).
- At the top of each loop pass (never between a claim and its settle), call
  `watcher_should_restart(started_mtime_ns)`. It returns true only when all of
  these hold: `SB_AGENTS_QUEUE_WATCH_RELOAD` is not `0`; the file's mtime
  differs from the noted one; `compile(source, path, "exec")` succeeds;
  `git -C <WORKSPACE> diff --quiet HEAD -- <helper path>` exits 0 (10 s
  timeout; any other exit, a missing `git` or an error means false).
- When true: log `- restart new helper code`, then
  `os.execv(sys.executable, [sys.executable, *sys.argv])`.
- The pid stays the same across `execv`. The start of `cmd_queue_watch`
  returns when another watcher is alive; a pid file that holds this process's
  own pid must not count. Fix that check.
- The `finally` that removes the pid file does not run on `execv`. That is
  right: the same pid carries on.

**CLI.** `queue --park <job id> --after <job id>` calls `park_job` (with the
resolved sidecar path) and prints `Parked <job id> behind <after id> (step
<qid>)`, or the error on stderr with exit 1. Both flags are needed together.
Add them to the `queue` parser, to the usage text in `scripts/sb-agents` and to
`cmd_queue`.

**Wording.** Change the text people read from "held" to "parked":
`cmd_queue`'s state column, the `pause_resume_ids` refusal (`<id>: parked in a
queue (step <qid>) — sb agents-cli queue --rm <qid> takes it out first`), the
`_doctor_queue` issue (`queue <qid>: parked job <id8> not found`), the resume
errors above. A parked job whose process is gone is not a doctor issue.

### 2. Dashboard rows and keys (`scripts/sb-agents-dash.py`)

The file is about 27,800 lines. Read the functions named here, found with
`grep -n`. Line numbers move.

**The parked row carries the job.** `prepare_rows` already builds `held_jobs`
(job id → the enriched row from `enrich_job`) and `attach_queued_rows` passes
the job to `queued_row`. Extend `_copy_held_job_fields(row, job)` so the row
also gets, from an enriched job: `date_display`, `age`, `run`, `run_secs`,
`mem`, `mem_kb`, `prs`, `prs_text`, `pr_sources`, `opened_at`,
`opened_display`, `pinned`, `current`, `active`, `done`, `tags`, `jira_keys`,
`created`, `updated`, `last_output`, `raw_state`, and the job's own `name`,
`full_name` and `category` (with `bare_name` = the name without its `[CAT] `
prefix). Keep what it copies today. Two things must not be overwritten:

- `row["id"]` stays `queued:<qid>` and `row["kind"]` stays `ROW_QUEUED`.
- `row["paused"]` is the queue entry's own flag (what `p` toggles). Store the
  process's pause state as `row["job_paused"]`.

From a raw job (the `--render` path may pass one) copy what exists and leave
the rest as `queued_row` set it. An entry whose job is unknown renders as
today.

**The parked row is drawn with the job's cells.** `_queued_shell(row)` builds
the fake job row that `job_row_parts` and `_plain_job_parts` lay out. For a
row with `held` and a known job it must pass the job's values instead of
blanks: `id` = `row["job_id"]`, `date_display`, `age`, `run`, `mem`, `prs`,
`opened_display`, `pinned`, `current`, `active`, `done`, `category`, and
whatever else the done cell, the icon cell and the tier glyph read (check
`done_cell`, `icon_cell_for_row`, `tier_glyph`). The `↳` stays where it is,
under the parent's State column, and the state cell reads `parked`. A fresh
queued row is drawn exactly as today.

Result, for a queue of a running root, a parked job and a fresh prompt (cells
shortened):

```
  ab12cd34   working  26-11-30 00:12  12s  14m  512M  ▸ 1 PR  JOBS TAB: move the save and load buttons
  9f8e7d6c   ↳ parked 26-11-29 22:40  31m  48m  430M  ▸ 2 PRs JOBS TAB: add columns for model and effort
             ↳ queued 26-11-30 00:20   5m                      JOBS TAB: allow marking queues as done
```

**State.** `queued_row` and `chain_tree_nodes` give a held entry the state
`_helper.STATE_PARKED` (`failed` when the entry has an error).
`STATE_COLORS["parked"] = C_MAGENTA`; remove the `"held"` key. Check how
`_draw_row_body` colours a queued row's state cell and make sure `parked`
gets its colour there. The legend entry (the list with `("paused", "Job paused
by user")`) becomes `("parked", "Paused in a queue with its history kept — the
queue resumes it")`.

**Keys on a parked row.**

| Key | Does |
|-----|------|
| Enter, →, `v` | Opens the read-only transcript (`_view_thread(row)`), as `v` does today. No resume |
| `Z` | Resume now: `_action_launch_queued_now(row)`, which asks `Resume this parked job now, ahead of the queue?` and flashes `Resumed: <name>`. On a parked row whose resume failed (state `failed`) it tries again |
| `x` | Take out of the queue (`_remove_queued`). Confirm text: `Take this job out of the queue? It stays paused — Z resumes it` when the job is alive, `Take this job out of the queue?` when it is not |
| `i` | Original prompt, read-only (unchanged) |
| `<` / `>`, `{` / `}`, Space, `A`, Ctrl-Alt-A, `C` | Unchanged |
| `K` | Refused: `Parked job — x takes it out of the queue first` |
| `p`, queue editor `p` | Refused: `A parked job is already paused` |
| Ctrl-R, `B`, Ctrl-O, queue editor `r` / `e` / `i` / `b` | Refused: `A parked job can't be edited — take it out of the queue first` |

`_enter_job` routes a `ROW_QUEUED` row with `held` to `_view_thread`.
`_action_pause` (`Z`), with the cursor on a parked row and nothing selected,
calls `_action_launch_queued_now(row)` instead of flashing. A selection that
contains parked rows still skips them. `_open_in_claude` keeps refusing a held
row or a held job id (it is also reached by `--open <id>` and by `i` inside the
transcript view), with the new `HELD_ROW_MSG`:
`Parked in a queue — Z resumes it now, x takes it out`.

Update the four `HELD_*` constants' text, the held row's `.` menu in
`job_action_entries` (`Open transcript (read-only)` Enter, `Resume now (ahead
of the queue)…` Z, `View original prompt` i, the two move entries, the two
queue-after entries, `Queue editor…`, `Take out of the queue` x), the `?` help
lines (`Enter (on a held row)` and `x (on a held row)` become parked-row lines,
plus one for `Z`), and every other string a person reads that says "held".

`_action_launch_queued_now` on a held row can now take up to about two
minutes when the job has to be stopped and woken. Show the same "working"
feedback the launch of a fresh queued row shows, if it shows any.

**`--render` / `--render-json`** show `parked` and the job's cells
(`_plain_queued_row` goes through `_queued_shell`, so this should follow).

### 3. Dashboard action `Q` (`_action_move_to_queue` and its helpers)

**Which jobs.** The selected rows when there is a selection, else the cursor
row. A row can be parked when all of these hold:

- its kind is `ROW_JOB` or `ROW_JOBGROUP_MEMBER`, and it is not a pending row;
- it is not already parked;
- Claude: it is live (`alive`, with a `pid`), or its state is `stopped` or
  `stale`. Devin: it is live.

With nothing selected, a row that cannot be parked flashes why, as today
(`Already in a queue — x takes it out first`, `Queued job is not running yet`,
`A chain step can't be moved to a queue`, and for the rest
`Only an unfinished job can be moved to a queue`). With a selection, rows that
cannot be parked are skipped and counted; if none is left, flash the same
reasons for the first one.

The jobs are handled in the order their rows appear on screen.

**Targets.** `_move_targets` takes the set of job ids being moved and returns,
in this order:

1. Every queue in scope (as today: grouped by `queue_root_job`, the root is a
   known job and not held), leaving out a queue whose root is one of the jobs
   being moved. Line: `<queue name>  —  after <root name>  (N steps)`.
2. Every other live job in scope that has no queue behind it, is not being
   moved, is not parked and is not a chain step. Line: `after <job name>
   (starts a queue)`. Use every job in scope if the dashboard has the enriched
   list at hand; the rows on screen are an acceptable fallback (say which in
   your status section).

None → flash `No queue or running job to move it behind`.

**Flow.**

1. `_fuzzy_pick`, titled `Park <job name> at the end of a queue` or `Park N
   jobs at the end of a queue`. The footer says `Enter=park here (a running
   job is paused)  Esc=cancel`. Esc changes nothing.
2. No modal. For each job, in order: `_helper.park_job(self.jobs_dir, job_id,
   root, sidecar_path=self.sidecar_path, group_id=<group of the root>,
   backend=..., name=..., category=..., prompt=..., cwd=...)`, passing the
   values the action already works out (`_bare_job_name`,
   `_move_prompt_for_row`). `park_job` pauses the job when it has to. Each job
   goes to the tail, so the order on screen is the order in the queue.
3. Collect the failures. One job failing does not stop the others.
4. Clean up as today for each job moved: drop its `queue_names` entry and its
   `collapsed_queues` entry; un-collapse the target queue.
5. `self.selected.clear()`, clear the search, `self.reload(force_devin=True)`
   (which starts the watcher), put the cursor on the first parked row.
6. Flash: `Parked in queue <name>: <job>` for one, `Parked N jobs in queue
   <name>` for several; add ` (+M queued step(s))` when steps came along; add
   ` — K not moved: <first error>` when some failed; when none was moved,
   `Not moved: <first error>`.

Remove the `Pause this job and move it to the queue?` modal and the
`Move one job at a time` refusal. Keep `Q` as the key. Update the `.` menus
(job row and multi-select), the `?` help line for `Q`, and the footer hint.

### 4. Docs

- `docs/reference/sb-agents-code-map.md`: rewrite the held-job part of the
  `queue.json` sentence: `parked` state, the `hold` object, `park_job`,
  freeze / wake, Enter / `Z` / `x`, multi-select and the new targets, the
  watcher restart, `queue --park`. Say that the code still calls it `held`.
- `docs/todos/todo-agents-dashboard.md`: rewrite the `Q` line under "Queue
  and pause" to match.
- `docs/todos/todo-agents-queue-move-job.md`: one line under the title saying
  this doc reworked it.

## Steps

### Step 1 — Helper: park, resume, wake, watcher restart, CLI

Deliver everything under "1. Helper". Tests in
`tests/sb-agents/test_dash_queue.py` (helper side) and
`tests/sb-agents/test_dash_pause.py`, with the process table, the roster,
signals and `subprocess.run` mocked as the existing held-job tests do. No test
may run `claude`, send a real signal or `execv`. Cover at least:

- `job_mid_turn`: working, idle and settled, idle with an open `fan` entry.
- `park_job`: a running job (paused, then the entry is written, with `hold`);
  an already paused job (no signal sent); a stopped job and a stale job (no
  signal, `pid: 0`, `mid_turn: true`); `done` / `failed` refused; unknown job;
  pause not confirmed by `ps` (undone, no entry); a write error after a pause
  (resumed again); fields filled in from the job and the sidecar; explicit
  fields win; a Devin session that is not running is refused.
- `resume_held_job`: every line of the rules table, plus an entry with no
  `hold`; the stop-then-wake order; a stop that does not take.
- `wake_parked_job`: the command line and `cwd`; a non-zero exit; a different
  id in the output; no session id; the Devin command.
- `queue_tick`: a held entry resumed gives a `resumed` event and re-points the
  steps behind it at the job; a failed resume puts the entry back with its
  error.
- `watcher_should_restart`: each of the four conditions, with `git` and the
  file faked; the pid-file check with its own pid.
- `listed_state` for a parked job that is paused, stopped and stale.
- `queue --park`: success, an error, a missing `--after`.
- The wording changes.

Checks:

```bash
python3 -m py_compile scripts/sb-agents-helper.py scripts/sb-agents-dash.py
python3 tests/sb-agents/test_dash_queue.py
python3 tests/sb-agents/test_dash_pause.py
python3 tests/sb-agents/test_dash_queue_hold.py
python3 tests/sb-agents/test_dash_queue_move.py
npx vitest run --project sb-agents
```

The dashboard is not edited in this step and must keep working against the
changed helper: every helper name it uses today still exists. The two
dashboard test files may need their expected text changed from `held` to
`parked` where they read it from the helper; change only that.

Leaves committed: `scripts/sb-agents-helper.py`, `scripts/sb-agents`, the
tests, this doc's status section.

### Step 2 — Dashboard: the parked row and its keys

Deliver "2. Dashboard rows and keys". Tests in
`tests/sb-agents/test_dash_queue_hold.py` (update what changed, add the rest).
Cover: the parked row's fields from an enriched job and from a raw job;
`row["id"]`, `row["kind"]` and `row["paused"]` untouched; the cells
`queued_row_parts` and `_plain_queued_row` produce for a parked row (job id,
the job's date, run, mem, PR count, the `↳`, `parked`) next to a fresh queued
row (unchanged from today); the state and colour; Enter / → / `v` open the
transcript and resume nothing; `Z` asks and resumes; `Z` with a selection
skips parked rows; `x` with a live and with a dead job; every refusal and its
text; the `.` menu; the help and legend text; the queue editor node.

Checks: the six commands of step 1.

Then look at the real thing. Run the dashboard under the headless terminal
`ht` on a temp root (see "Looking at the real TUI" below) with a queue that
has a parked job, and put the frame in your status section.

Leaves committed: `scripts/sb-agents-dash.py`, the tests, any fixture the
change legitimately alters (say which), this doc's status section.

### Step 3 — Dashboard: `Q` for one job or many, any live job as the target

Deliver "3. Dashboard action `Q`". Tests in
`tests/sb-agents/test_dash_queue_move.py` (update what changed, add the rest).
Cover: every refusal; a stopped and a stale Claude job accepted; a selection
with some rows that cannot be parked; the target list (queues first, then
live jobs with no queue; the moved jobs and their own queues left out; parked
jobs and chain steps left out); no targets; Esc; a running job is parked with
no `_confirm` call; three selected jobs end up in screen order behind the
queue's old tail; one of three fails and the other two are parked; the flash
text for each outcome; moving a queue root brings its steps along (the worked
example of the 2026-11-28 plan still holds); a target that is a job with no
queue gets a queue; the cleanup of `queue_names` / `collapsed_queues`; the
menus, help and footer.

Checks: the six commands of step 1. Then the same look under `ht`: select two
jobs, press `Q`, pick a target, and put the before and after frames in your
status section.

Leaves committed: `scripts/sb-agents-dash.py`, the tests, fixtures, this doc's
status section.

### Step 4 — Check the whole feature with real jobs, and document it

1. Run the six commands of step 1 and `npx vitest run` for the whole
   workspace (sandbox off). Fix what this work broke if the fix is small;
   otherwise record it.
2. Compare the code with every line of the Design section and both key
   tables. List anything missing.
3. Run the real-jobs check below. Record what happened, with the evidence.
4. Deliver "4. Docs".
5. Write the final status: what works, what does not, what was checked
   against real jobs and a real terminal and what was not.

Leaves committed: the docs, any small fixes, this doc's status section.

#### Looking at the real TUI

`tests/sb-agents/ht_frames.py` has the pieces: `FrameEnv(root, jira_url).env()`
gives an isolated environment (temp `HOME`, jobs dir, sidecar, shims for
`claude` / `devin` / `gh` on `PATH`). Then:

```bash
ht run --size 170x40 --env K=V … bash -c "python3 scripts/sb-agents-dash.py --jobs-dir … --sidecar …"
ht view <sid>                       # the frame
ht send --wait-idle 700ms <sid> <keys>
```

`ht` is `/opt/homebrew/bin/ht`. It needs the Bash sandbox off (PTY). Also set
`SB_AGENTS_DASH_PREFS` to a temp file, `SB_AGENTS_PANEL=0` and
`SB_AGENTS_USAGE_POLL_SECS=0`. Special keys need angle brackets (`<Down>`,
`<Enter>`, `<Home>`); a bare `Down` is typed as letters, which are hotkeys.
With a temp `HOME` the daemon roster is empty, so every job there is "not
alive": use Claude jobs whose `state.json` says `stopped` or `working`
(shown as `stale`) to exercise parking without any real process. `--render`
is a different draw path and is not proof of what the TUI shows.

#### The real-jobs check

Nothing here may touch `~/.claude/jobs/queue.json`, the live watcher or any
job you did not launch yourself. Work in a private jobs dir.

```bash
E2E=tmp/queue-park-e2e
mkdir -p $E2E/jobs $E2E/r $E2E/p $E2E/w
```

- Launch three throwaway jobs, one per directory, each with (sandbox off):
  `claude --bg --model claude-haiku-5-5 --name "[TEST] queue park R (safe to delete)" '<prompt>'`
  (`P` and `W` likewise). The prompt: `This is an automated timing test. Do
  exactly this and nothing else. Run this Bash command N times in a row, one
  Bash tool call each time, with no commentary between calls: for i in 1 2 3 4
  5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do date +%s >> beat.log; sleep
  5; done   (each run takes about 100 seconds; run it in the foreground with
  the default timeout). Do not edit or commit any file. When all runs are
  finished, make the very last line of your reply exactly: result: done`.
  N = 2 for R, 4 for P and W. The command prints the job id.
- `ln -s ~/.claude/jobs/<id> $E2E/jobs/<id>` for the three.
- Park P, then W, behind R:
  `python3 scripts/sb-agents-helper.py --jobs-dir $E2E/jobs --sidecar $E2E/sidecar.json queue --park <P> --after <R>`.
  Check: both `beat.log` files stop growing, R's keeps growing, `queue` lists
  two `parked` steps, W's entry waits behind P's, and
  `python3 scripts/sb-agents-dash.py --render --jobs-dir $E2E/jobs --sidecar $E2E/sidecar.json`
  (with `SB_AGENTS_DASH_PREFS` at a temp file) shows the two parked rows with
  their job ids.
- Make W lose its process, the way a reboot would: send SIGCONT to its
  session processes (`sb-agents-helper.py resume` refuses a parked job, so use
  `kill -CONT` on the children of its roster pid), then `claude stop <W>` at
  once. Its `state.json` now says `stopped`.
- Start a private watcher in the background (sandbox off):
  `python3 scripts/sb-agents-helper.py --jobs-dir $E2E/jobs --sidecar $E2E/sidecar.json --archive-dir $E2E/archive queue-watch`.
  Its pid file and log are in `$E2E/jobs`, apart from the live one.
- Expect, and check each:
  1. While R runs, P stays frozen (no beats).
  2. When R ends with `result: done`, the log shows `<qid> resumed <P>`. P's
     beats carry on from where they stopped, P's job id is the same, and P's
     transcript has no new user message.
  3. When P ends, the log shows `woke <W>` and `<qid> resumed <W>`. W has the
     same job id and the same transcript file, the transcript now has the
     wake prompt as a user message, and W's beats carry on.
  4. `queue` is empty at the end.
- Clean up: `claude stop` and `claude rm` each of the three, stop the private
  watcher if it is still running, remove `$E2E`.

If a part cannot be run (no `claude` on `PATH`, launches refused), say exactly
which part and why. Do not report it as passed.

## Risks

- **The live dashboard and the live watcher run from this working tree.** The
  user is using `./sb agents` while the chain runs, and it relaunches from
  these files whenever a job is opened. Every commit must leave
  `py_compile` passing and the dashboard starting. Never remove or rename a
  helper name the dashboard still uses.
- **Real jobs.** Never signal, stop, wake or park a job you did not launch
  yourself in the real-jobs check. Tests mock `read_process_table`,
  `read_roster`, `_signal`, `pause_tree` / `resume_tree` and `subprocess.run`.
- **The real queue.** Nothing writes `~/.claude/jobs/queue.json`,
  `queue-gone.json`, the live `queue-watch.pid` or
  `~/.claude/aiw-agents-meta.json`. Your own environment has `CLAUDE_JOB_DIR`
  set: every manual run of the helper or the dashboard gets `--jobs-dir` and
  `--sidecar` at a temp dir and `SB_AGENTS_DASH_PREFS` at a temp file.
- **The watcher restart.** A watcher that restarts into broken code stops the
  queue. That is why it needs the three guards (compiles, committed, changed).
  If any guard cannot be built as written, leave the restart out and say so:
  no restart is safer than a wrong one.
- **`claude --bg --resume` on a session that is still running starts a copy.**
  The stop must have taken (the job has left the roster) before the wake.
- **The 27,800-line dashboard file.** Read only the functions named here.
- **Existing tests and frame fixtures** pin menu contents, help text and key
  lists. Update a fixture only when this change is the cause, and say which.
- **Other jobs share this working tree.** Commit only your own files by name.
  If a file holds someone else's uncommitted changes too, leave it
  uncommitted and say so.
- If a step finds the design cannot work as written, choose the nearest thing
  that keeps the Goal and the Assumptions, record it in the status section,
  and carry on.

## Status

## Status — 2026-11-30 — step 1: helper (park, resume, wake, watcher restart, CLI)

Done, committed in `eacbf21` (`scripts/sb-agents-helper.py`, `scripts/sb-agents`,
`tests/sb-agents/test_dash_queue.py`, `test_dash_pause.py`, `test_dash_queue_move.py`).

What is in the helper:

- `STATE_PARKED = "parked"`, `state_color("parked")` magenta (the `held` key is
  gone), `listed_state` gives `parked` for every job with a held entry.
- `hold_job_in_queue(..., hold=None)` stores `hold` when given. Its refusals now
  read `the job is already parked in a queue` / `that queue's root is a parked job`.
- `job_mid_turn`, `park_job`, `QUEUE_WAKE_PROMPT` (one line, the plan's text),
  `stop_parked_job` (`claude stop`, then up to `QUEUE_STOP_WAIT_SECS` = 15 s for
  the job to leave the roster), `wake_parked_job`, and `resume_held_job` with the
  rules table. `resume_held_job` never launches the entry's prompt. `_queue_stamp`
  is the shared timestamp format (`created`, `hold.at`).
- `queue_tick` gives `(qid, "resumed", jid)` for a held entry.
- `watcher_should_restart` (all four guards), the check at the top of each pass in
  `cmd_queue_watch`, `os.execv(sys.executable, [sys.executable, HELPER_PATH,
  *sys.argv[1:]])`, `_queue_watcher_alive(..., ignore_pid=os.getpid())`, and
  `SB_AGENTS_QUEUE_WATCH_RELOAD=0`. A failed `execv` logs `- restart-error` and
  keeps watching the old code. Built with all three guards, so it is in.
- `queue --park <id> --after <id>` (partial ids resolved like other commands),
  usage text in `scripts/sb-agents`.
- Wording: `cmd_queue` state column, `pause_resume_ids` refusal, `_doctor_queue`
  issue, resume errors.

Deviations and assumptions (step 2 needs the first one):

1. **`STATE_HELD` is still `"held"`, not an alias of `STATE_PARKED`.** The dashboard
   draws a queued row with `STATE_COLORS[row["state"]]` (in `_draw_row_body`,
   indexed directly, no `.get`), and its `STATE_COLORS` has no `parked` key. With
   the alias, the live dashboard would raise `KeyError` on every parked row
   between this step and step 2. So the dashboard keeps showing `held` until step
   2, which per the plan switches `queued_row` / `chain_tree_nodes` to
   `_helper.STATE_PARKED` and adds `STATE_COLORS["parked"]`. Step 2 can then set
   `STATE_HELD = STATE_PARKED` in the helper (or leave it; the dashboard no longer
   reads it). Because of this, `test_dash_queue_hold.py` needed no change.
2. **Devin.** A Devin session whose process is gone is always woken with `devin
   --resume` (assumption 8), even though `park_job` records Devin as `mid_turn:
   false`; read literally, the table would leave it be. A Devin session that is
   alive with a different pid is only resumed (if paused), never stopped and
   woken: the plan defines "stop it" for Claude only.
3. `wake_parked_job` takes an extra keyword `why` (`process gone` / `session was
   restarted`) for the log line. A copy writes a second line:
   `<qid> wake of <jid> started a copy <new id>`.
4. `hold.pid` is the roster pid only when that process is in the process table,
   else `0`.
5. `test_dash_queue_move.py`: the only change is the worked example's watcher
   event, `launched` → `resumed` (a plan change, not `held` text).

Checked:

- `py_compile` OK; `test_dash_queue.py` 281 OK, `test_dash_pause.py` 30 OK,
  `test_dash_queue_hold.py` 42 OK, `test_dash_queue_move.py` 36 OK.
- `npx vitest run --project sb-agents` (sandbox off): 224 pass, 10 fail. The
  baseline 8, plus `job group unit tests pass` (`test_dash_groups.py`,
  `test_render_group_column_follows_clustering_pref`) and `chain launcher entry
  points` (`test_dash_chain_entry.py`, `test_button_dropped_on_a_narrow_row`).
  Those two fail the same way on a clean `git archive HEAD` copy without this
  change, so they are not caused by it (they look like environment or date
  effects that came after the baseline was measured). Not fixed.
- Every `_helper.<name>` the dashboard uses (115 names) still exists.
- By hand, in a temp jobs dir with `aaaa1111` (`working`) and `bbbb2222`
  (`stopped`): `queue --park bbbb2222 --after aaaa1111` printed `Parked bbbb2222
  behind aaaa1111 (step 6e540d1e)` and wrote an entry with `job_id` and `hold:
  {"pid": 0, "mid_turn": true, "at": …}`; `queue` listed it as `parked`; `list`
  showed `bbbb2222 parked`; `queue --park` without `--after` exits 1;
  `sb-agents-dash.py --render` ran (exit 0) and shows the row as `↳ held` (see
  deviation 1). No signal was sent and nothing under `~/.claude/jobs/` was written.

For step 2: the parked row's state must become `_helper.STATE_PARKED` together with
`STATE_COLORS["parked"] = C_MAGENTA` in the same commit, or the draw raises `KeyError`.

## Status — 2026-11-30 — step 2: dashboard rows and keys

Done, committed in `fbda774` (`scripts/sb-agents-dash.py`,
`tests/sb-agents/test_dash_queue_hold.py`, `tests/sb-agents/test_dash_queue_move.py`).
No fixture changed. `_action_move_to_queue` and its helpers are untouched (step 3).

What is in the dashboard:

- `_copy_held_job_fields` copies the job's cells and marks (`HELD_JOB_FIELDS`: date,
  age, run, mem, PRs, opened, pin / current / active / done, tags, Jira keys, created,
  updated, last output, raw state) and its own `name`, `full_name`, `category`,
  `bare_name`. It sets `job_known` and `job_paused`. `id`, `kind` and `paused` stay
  the queue row's. From a raw job it copies only what is there (date, age, raw state,
  name, category).
- `_queued_shell` gives a `held` + `job_known` row the job's id, run, mem, PRs, opened
  date and marks; `icon_cell_for_row` shows the category icon on such a row. A fresh
  queued row's shell is the same dict as before (a test pins it). An entry whose job
  is unknown renders as before.
- State `parked` (`_helper.STATE_PARKED`) in `queued_row` and `chain_tree_nodes`;
  `STATE_COLORS["parked"] = C_MAGENTA`, the `held` key removed; `_draw_row_body` now
  uses `STATE_COLORS.get(...)` for a queued row and draws a parked row's middle
  cells plain (like a job row), not dim. Legend entry as in the plan.
- Keys: Enter / → go to `_peek_job` (so `v` and Enter share one path to
  `_view_thread`). `Z` with nothing selected calls `_action_launch_queued_now`
  (also on a `failed` parked row). A selection skips parked rows (they are not job
  rows). `x` asks the live or the dead text (`_held_row_alive`: Claude `alive`,
  Devin `pid`; a queue-editor stub is looked up in the table). Refusals use the new
  `HELD_*` text. `_open_in_claude` still refuses a held row and a held job id.
- Resuming shows `Resuming <name>…` at once (`_show_working`: flash + one draw)
  before the blocking call, since a fresh queued row's launch has no such feedback
  to copy. A failed resume flashes `Resume failed: …`.
- `.` menu, `?` help (three parked-row lines; the `Q` line says "parked step"),
  the `i` modal title `(parked)`, the queue-header delete item `N parked job(s) stay
  paused`, the transcript view footer and empty-state text for a parked row.

Assumptions:

1. `_enter_job` reaches the transcript through `_peek_job`, not `_view_thread`
   directly: `unit.test.ts` ("_enter_job opens jobs in Claude … not the peek
   viewer") greps `_enter_job`'s source for `_view_thread`. Same behaviour.
2. The icon cell shows the parked job's category icon (the plan lists "the icon
   cell" among what the job's cells feed).
3. `STATE_HELD` in the helper is left as `"held"`; the dashboard no longer reads it.

Checked:

- `py_compile` OK; `test_dash_queue.py` 281 OK, `test_dash_pause.py` 30 OK,
  `test_dash_queue_hold.py` 65 OK (was 42), `test_dash_queue_move.py` 36 OK.
- `npx vitest run --project sb-agents` (sandbox off): 226 pass, 8 fail — exactly
  the baseline 8. (The two extra failures step 1 saw did not show up in this run.)
- Real TUI under `ht` (170x40), temp `HOME` / jobs dir / sidecar / prefs, started
  from the workspace dir: root `ab12cd34` (`working`, shown `stale`), parked
  `9f8e7d6c` (`stopped`, `createdAt` 2026-11-20, two `prLinks` in its sidecar entry,
  a transcript), fresh `q2fresh0`. Table frame:

  ```
  ✓  I    Sel ID       Pin State    Date/Time       Age  Run   Mem PRs      Opened         Category     Name
  ────────────────────────────────────────────────────────────────────────────────────────────────────
             ▾ add columns for model and effort (2 queued)
              ab12cd34     stale    26-11-29 19:12   5h    -     -          26-11-29 19:12 [JOBS]       [JOBS] move the save and load buttons
              9f8e7d6c     ↳ parked 26-11-20 17:40   7h    -     - ▸ 2 PRs  26-11-20 17:40 [JOBS]       add columns for model and effort
                           ↳ queued 26-11-29 19:20  <1d                                    [JOBS]       allow marking queues as done
  ```

  `.` on the parked row listed the plan's menu. Enter opened the transcript view
  (title `[JOBS] add columns for model and effort  [parked]`, both messages, footer
  `… parked: Z on its row resumes it`). ← came back; `Z` showed `Resume this parked
  job now, ahead of the queue?`; Esc cancelled and `queue.json` was unchanged.
  Nothing under `~/.claude/jobs/` was written and no signal was sent.
- Seen, not changed: the title's `4/1 jobs` counts every row (`vis = len(self.rows)`,
  so queue headers and queued rows too); that was so before this step.

## Status — 2026-11-30 — step 3: dashboard `Q` for one job or many, any live job as the target

Done, committed in `f4a3fba` (`scripts/sb-agents-dash.py`,
`tests/sb-agents/test_dash_queue_move.py`). No fixture changed.

What is in the dashboard:

- `_park_refusal(row)` and `_move_to_queue_rows()` (replace `_move_to_queue_row`): the
  selection in screen order, else the cursor row. Parkable: `ROW_JOB` /
  `ROW_JOBGROUP_MEMBER`, not pending, not a chain step; Claude live (`alive` + `pid`) or
  `state` `stopped` / `stale` (or `raw_state` `stopped`); Devin with a `pid`. Refusals
  as the plan gives; `MOVE_NOT_LIVE_MSG` is now `Only an unfinished job can be moved to
  a queue`. With a selection, rows that can't be parked are skipped and counted; none
  left → the first row's reason.
- `_move_targets(job_ids)` (a set; a bare id still works): queues first (as before,
  leaving out a queue whose root is being moved), then every other live job in scope
  with no queue behind it, not being moved, not parked, not a chain step. Each target
  has `new: True/False`. Lines: `<queue>  —  after <root>  (N steps)` and
  `after <job>  (starts a queue)` (`_park_target_line`).
- `_action_move_to_queue`: picker titled `Park <name> at the end of a queue` / `Park N
  jobs at the end of a queue`; no modal; one `_helper.park_job` per job in screen order
  (`sidecar_path`, the root's group, backend, bare name, category,
  `_move_prompt_for_row`, cwd); failures collected; `queue_names` / `collapsed_queues`
  cleaned for every job moved (not for a failed one) and the target un-collapsed;
  selection and search cleared; `reload(force_devin=True)`; cursor on the first parked
  row. The dashboard no longer calls `pause_tree`, `resume_tree` or `hold_job_in_queue`
  for this action, and the `Pause this job…` modal and `Move one job at a time` are gone.
- `.` menus (job row and multi-select): `Park in a queue…` (Q). `?` help line for `Q`
  rewritten. Footer hint `Q=park in queue`.

Assumptions:

1. **Live-job targets use every job in scope**, not only the rows on screen:
   `self._scoped_jobs()`, live from the row when the job has one on screen, else from
   `activity_map` (Claude `alive`) or its pid (Devin). Screen order first, then jobs the
   screen doesn't show (collapsed groups and the like).
2. **Flash for a new queue**: `Parked in a new queue after <root>: <job>` / `Parked N
   jobs in a new queue after <root>`. The plan's `Parked in queue <name>` would name
   the queue after its first step, the job just parked (`Parked in queue X: X`).
3. **Skipped rows** add ` (K skipped: can't be parked)` at the end of the flash. The
   plan says they are counted but gives no text.
4. **A job row whose name matches a chain pattern** (`match_chain`) is refused like a
   chain step, so a chain step shown as a plain job row (flat view) can't be parked
   either.
5. **Picker footer**: ` Type to filter  Enter=park here (a running job is paused)
   Esc=cancel`. The plan's text after `↑/↓=move` is 80 cells and the picker box is 74
   inside, so it was cut off at `Esc=` in the real TUI. A test pins the width.
6. **The TUI check's targets**: the step prompt asked for four `stopped` jobs and the
   other two listed as targets, but a target must be live (plan, "Targets"), and a
   stopped job has no process. So the two targets were `working` jobs with a roster
   entry in the temp `HOME` pointing at a `sleep 3600` I started; the two parked jobs
   were `stopped` with no process. Nothing was signalled.

Checked:

- `py_compile` OK; `test_dash_queue.py` 281 OK, `test_dash_pause.py` 30 OK,
  `test_dash_queue_hold.py` 65 OK, `test_dash_queue_move.py` 52 OK (was 36),
  `test_dash_actions_menu.py` 54 OK, `test_dash_help_search.py` 23 OK.
- `npx vitest run --project sb-agents` (sandbox off): 226 pass, 8 fail, exactly the
  baseline 8. One earlier run also failed `SGR mouse decoding unit tests pass`
  (`test_dash_sgr_mouse.py`, an `ht send` timeout after 32 s under load). It passed
  on a clean `git archive HEAD` copy and twice in a row on this tree, and the next full
  run was back to the baseline 8. So it is flaky, not caused by this change.
- Tests cover every refusal; a stopped and a stale job parked with no signal; a
  selection with rows skipped and counted; nothing parkable in a selection; Devin; the
  targets (queues first, live jobs after in screen order then off-screen, moved jobs
  and their queues, parked jobs, chain steps and out-of-scope jobs left out); no
  target; Esc; a running job paused with no `_confirm`; what `park_job` gets; three
  jobs in screen order behind the old tail; one of three failing; all failing; one of
  two failing; running and stopped mixed; a job target getting a queue; the worked
  example (rows, then the watcher resuming the parked job); the cleanup; menus, help,
  footer; the old modal and refusal gone from the source. `park_job` runs for real
  except where a test is about the dashboard's own logic. Process table, roster,
  signals and Devin lookups are mocked.
- Real TUI under `ht` (170x40), temp `HOME` / jobs dir / sidecar / prefs, started from
  the workspace dir with `CLAUDE_JOB_DIR` unset. Space on `p1cc0003` and `p2dd0004`,
  then `Q`:

  ```
  ─╯        ╰─┴───────┴─┴────────┴─┴──────────┴─ 4/4 jobs · sarban  [2 selected] ─────────
  ✓  I    Sel ID       Pin State    Date/Time       Age  Run   Mem PRs      Opened         Category     Name
  ────────────────────────────────────────────────────────────────────────────────────────────────────
              t1aa0001     working  26-11-30 03:10   0s    -  512K          26-11-30 03:10 [JOBS]       [JOBS] target one: move the save buttons
              t2bb0002     working  26-11-30 03:05   0s    -  512K          26-11-30 03:05 [JOBS]       [JOBS] target two: add model column
           ●  p1cc0003     stopped  26-11-29 16:40   9h    -     -          26-11-29 16:40 [JOBS]       [JOBS] park me first: fix the legend
           ●  p2dd0004     stopped  26-11-28 12:15   1d    -     -          26-11-28 12:15 [JOBS]       [JOBS] park me second: tidy the footer
                                                 ┌──────────────────────────────────────────────────────────────────────────┐
                                                 │ Park 2 jobs at the end of a queue                                        │
                                                 │────────────────────────────────────────────────────────────              │
                                                 │ >   2 match(es)                                                          │
                                                 │                                                                          │
                                                 │ after [JOBS] target one: move the save buttons  (starts a queue)         │
                                                 │ after [JOBS] target two: add model column  (starts a queue)              │
                                                 │ Type to filter  Enter=park here (a running job is paused)  Esc=cancel    │
                                                 └──────────────────────────────────────────────────────────────────────────┘
  ```

  Enter (first target):

  ```
   Parked 2 jobs in a new queue after [JOBS] target one: move the save buttons
  ✓  I    Sel ID       Pin State    Date/Time       Age  Run   Mem PRs      Opened         Category     Name
  ────────────────────────────────────────────────────────────────────────────────────────────────────
             ▾ park me first: fix the legend (2 queued)
              t1aa0001     working  26-11-30 03:10   0s    -  496K          26-11-30 03:10 [JOBS]       [JOBS] target one: move the save buttons
              p1cc0003     ↳ parked 26-11-29 16:40   9h    -     -          26-11-29 16:40 [JOBS]       park me first: fix the legend
              p2dd0004     ↳ parked 26-11-28 12:15   1d    -     -          26-11-28 12:15 [JOBS]       park me second: tidy the footer
              t2bb0002     working  26-11-30 03:05   0s    -  496K          26-11-30 03:05 [JOBS]       [JOBS] target two: add model column
  ```

  The temp `queue.json` then held `p1cc0003` after `t1aa0001` and `p2dd0004` after
  that entry, each with `hold: {"pid": 0, "mid_turn": true, …}`. The `claude` shim was
  never called. Afterwards I stopped the private watcher the dashboard started for the
  temp jobs dir, the two `sleep`s and the `ht` session. Nothing under `~/.claude/jobs/`
  was written and no real job was signalled.

Seen, not changed:

- The new queue's header is named after its first step (`park me first: …`). That is
  how every queue without a custom name is named.
- The title's `5/2 jobs` counts queued rows too, as step 2 noted.
- The Jobs-tab footer is clipped at 170 columns well before `Q=park in queue`, as the
  old `Q=to queue` was.

For step 4: the code map and `todo-agents-dashboard.md` still describe the old `Q` and
the `.` → "Move to a queue…" label. Both are in step 4's "Docs".

## Status — 2026-11-30 — step 4: real jobs, real TUI, docs (final)

Steps 1 to 3 are all in (`eacbf21`, `fbda774`, `f4a3fba`). This step committed `6f763de`
(docs) and `076131d` (fix: `STATE_HELD = STATE_PARKED`, plus a test).

**The feature works.** It passed the real-jobs check below: a running job was frozen and
then continued as the same session with no new user message. A job whose process was
gone was woken under the same job id with the wake prompt. Nothing was launched fresh.

### Checks

| Command | Result |
|---------|--------|
| `py_compile` (helper, dash) | OK |
| `test_dash_queue.py` | 282 OK (281 before the new alias test) |
| `test_dash_pause.py` | 30 OK |
| `test_dash_queue_hold.py` | 65 OK |
| `test_dash_queue_move.py` | 52 OK |
| `npx vitest run --project sb-agents` (sandbox off) | 226 pass, 8 fail: the baseline 8 |
| `npx vitest run` (whole workspace, sandbox off) | 598 pass, 8 fail, 1 skipped: the same baseline 8, nothing else |

After the alias fix, the `sb-agents` project once failed a ninth test, `SGR mouse decoding
unit tests pass`: an `ht` timeout at 32 s while the test jobs were running. Run on its own
it passed, both in Vitest and as `test_dash_sgr_mouse.py`. Step 3 saw the same flake.

### Code against the Design section and the key tables

Everything is there except what the earlier steps recorded as deviations: `STATE_HELD`
(fixed here), the Devin wake rules (step 1, 2), the extra `why` keyword (step 1, 3),
`_enter_job` going through `_peek_job` (step 2, 1), and the flash and footer text (step 3,
2 and 5). Checked by reading: `park_job`, `resume_held_job` (every row of the rules table),
`stop_parked_job`, `wake_parked_job`, `queue_tick` (`resumed`), `watcher_should_restart`
and its pid-file check, `queue --park`, the helper wording, `_copy_held_job_fields`,
`_queued_shell`, `STATE_COLORS`, the legend, the `HELD_*` text, the parked row's `.` menu,
the `Z` / `x` / `K` / `p` / queue-editor refusals, `_open_in_claude`, the `?` lines, the
`Q` picker and footer. Nothing else is missing.

### The real-jobs check (Claude Code 2.1.332, `claude-haiku-5-5`)

Run as the plan says, in `tmp/queue-park-e2e` with symlinks to the three jobs, and a
private watcher. R = `ce6373f8` (2 runs), P = `642ad655` (4 runs), W = `51d97530` (4 runs).

1. **Park.** At 06:45:44Z: `Parked 642ad655 behind ce6373f8 (step 284c9457)` and `Parked
   51d97530 behind ce6373f8 (step 60d671fa)`. `hold` was `{"pid": 17151, "mid_turn": true}`
   for P and `{"pid": 17495, "mid_turn": true}` for W. `queue` listed both as `parked`, and
   W's entry waited on `queued:284c9457`. Their `bg-spare` children showed `TNs+` (stopped).
   Beats over 25 s: R 5 → 10, P 3 → 3, W 3 → 3. `--render` showed:

   ```
              ▾ queue park P (safe to delete) (2 queued)
          ce6373f8   working  26-11-30 01:45  <1d    -  312M          26-11-30 01:45 [TEST]       [TEST] queue park R (safe to delete)
          642ad655   ↳ parked 26-11-30 01:45  <1d    -  151M          26-11-30 01:45 [TEST]       queue park P (safe to delete)
          51d97530   ↳ parked 26-11-30 01:45  <1d    -  154M          26-11-30 01:45 [TEST]       queue park W (safe to delete)
   ```

2. **W loses its process.** `kill -CONT` on W's process tree (`17527 17814 18561 19225`),
   then `claude stop 51d97530`: `state: stopped`, out of the roster, pid 17495 gone. W got
   one more beat (3 → 4) in between.
3. **R ends → P resumed.** R stopped at 40 beats and its state went to `done`.
   `queue-watch.log`: `2026-11-30T06:49:00Z 284c9457 resumed 642ad655`. P's beats went on
   from the 3rd: one 197 s gap (the freeze), then 5 s apart again. P ended with 80 beats and
   `result: done`. Its job id and transcript file are unchanged. The transcript has **one**
   user message, the original prompt.
4. **P ends → W woken.** `06:55:38Z 60d671fa woke 51d97530 (process gone)` then `06:55:38Z
   60d671fa resumed 51d97530`. W is back in the roster as `51d97530`, same `createdAt`
   (06:45:30.035Z), same transcript file `51d97530-37cf-43af-97d8-d7c140aafd5c.jsonl`. Its
   transcript now has **two** user messages: the original prompt and, at 06:55:38.382Z,
   `This session was paused while it waited for its turn in a queue, and it had to be
   restarted. …`. W checked `beat.log`, saw the cut-off run had only 4 lines, ran its 4
   runs again, and ended with 84 beats, `state: done` and `result: done`.
5. **End.** `queue` printed `No queued jobs.` The private watcher left by itself.
   `queue-gone.json` mapped `284c9457 → 642ad655` and `60d671fa → 51d97530`. No other job
   with these names was created: only the three ids exist (plus this step's own job, whose
   prompt names them).

Cleanup: `claude stop` and `claude rm` for all three (each printed `stopped` / `removed`;
the job dirs are gone), the log monitor stopped, `tmp/queue-park-e2e` removed. Claude Code
leaves the three transcripts under `~/.claude/projects/*queue-park-e2e-*`. The sandbox does
not allow writes there, so they are still on disk.

Live files: `~/.claude/jobs/queue.json` (01:11 local), `queue-gone.json` and
`queue-watch.pid` were last written before this run. `~/.claude/aiw-agents-meta.json`
changed at 06:55:01Z, during the run but before the wake. Every helper call here had
`--sidecar` in the temp dir, and the private watcher was started with one there too, so
the most likely writer is the user's open `./sb agents`, which saw the three new jobs. I
cannot prove which process wrote it.

**Found by the real run, not fixed (not a bug in this work):** a freeze longer than the
time left on the job's running Bash call makes that call time out the moment the job
resumes. Claude Code's 120 s timer counts wall time while the job is frozen. P's call came
back as `Command did not complete within its 120s timeout and was moved to the
background`. The command itself kept running, and the session checked `beat.log`, waited
for it and carried on, so nothing was lost here. A job whose command must not go to the
background could act differently. This is the same limit `Z` has. The 2026-11-30
measurement in this plan said the in-flight call "returned", which holds only when the
freeze is shorter than its timeout.

### The real TUI under `ht` (170x40)

Temp `HOME` / jobs dir / sidecar / prefs (`FrameEnv`), `CLAUDE_JOB_DIR` unset. Root
`ab12cd34` (`working`, shown `stale`), parked `9f8e7d6c` (`stopped`, parked with
`park_job`, a two-message transcript), fresh step `f32d3e37` behind it. The dashboard's
own watcher for the temp dir was stopped at once and its pid file held by a `sleep`, so
nothing could wake the parked job. Its log stayed empty.

```
✓  I    Sel ID       Pin State    Date/Time       Age  Run   Mem PRs      Opened         Category     Name
────────────────────────────────────────────────────────────────────────────────────────────────────
           ▾ add columns for model and effort (2 queued)
            ab12cd34     stale    26-11-30 00:12   1h    -     -          26-11-30 00:12 [JOBS]       [JOBS] move the save and load buttons
            9f8e7d6c     ↳ parked 26-11-29 17:40   8h   8s     -          26-11-29 17:40 [JOBS]       add columns for model and effort
                         ↳ queued 26-11-30 01:49  <1d                                    [JOBS]       allow marking queues as done
                                                  ┌────────────────────────────────────────────────────────────────────┐
                                                  │ Resume this parked job now, ahead of the queue?                    │
                                                  │                                                                    │
                                                  │  [JOBS] add columns for model and effort                           │
                                                  │                                                                    │
                                                  │ y = confirm, n = cancel                                            │
                                                  └────────────────────────────────────────────────────────────────────┘
```

- The parked row has the job's own id, date, run time and category. The fresh row is
  blank as before.
- `.` listed the parked-row menu as the plan gives it.
- Enter opened the transcript (`[JOBS] add columns for model and effort  [parked]`, both
  messages, footer `parked: Z on its row resumes it`), and ← came back.
- `Z` asked the question above. `n` cancelled.
- `x` asked `Take this job out of the queue?` (the dead-job text: there is no process in
  the temp `HOME`). `n` cancelled.
- `queue.json` was unchanged afterwards.
- The live-job `x` text (`… It stays paused — Z resumes it`) was not seen in the TUI.
  Tests cover it.

### What was not checked

- Devin parking and waking against a real Devin (tests with a fake only, as planned).
- The "session was restarted" path (the process is alive but is a new one) against a real
  daemon restart. Tests cover it.
- The watcher restarting itself into new code with a real watcher. Tests cover it. My
  private watcher never saw a helper change: it had already exited when `076131d` landed.
- A freeze of hours or across a laptop sleep.

### What the user has to do

- **Stop the queue watcher that is running now.** It was started on 2026-11-29 22:18,
  before this change, and has no self-restart, so it still runs the old code: it would
  fail a parked job whose process is gone and never wake it. Stop it with
  `kill $(cat ~/.claude/jobs/queue-watch.pid)`; the next `./sb agents` reload starts a new
  one while anything is queued. That one restarts itself on later committed helper changes.
- **Restart any open `./sb agents`.** It keeps the old dashboard code until it is
  restarted. Opening a job and coming back relaunches it too.

I did not stop or restart either.

## 2026-12-02: `p` pauses a parked job

The plan above refused `p` on a parked row with `A parked job is already paused`.
That was wrong: parked and paused are different. A parked job resumes by itself
when the queue reaches it. A paused one does not.

Now `p` works on a parked row as on any queue row (also in the queue editor and
with `sb agents-cli queue --pause <id>` / `--resume <id>`):

| Row | Status | At its turn |
|-----|--------|-------------|
| A job moved onto the queue | `parked` | The same session continues |
| The same, paused with `p` | `paused` | Nothing until `p` again; the steps behind it wait |

- No new status. `paused` on a queue row already meant "nothing until `p` again".
  The row keeps the job's own columns, so it still reads as a parked job.
- `p` only sets the entry's `paused` flag (`set_queue_paused`). No signal is sent:
  the job stays frozen and parked. `Z` still resumes it now, `x` still takes it out.
- `queue_entry_state` in the helper is the one place that picks a queue entry's
  state (`failed`, `paused`, `parked`, `queued`). The table row, the queue editor,
  `sb agents-cli queue` and `sb agents-cli list` use it or follow it.
- The watcher used to exit when nothing was pending. A paused parked job is not
  pending, so the watcher now also stays up for one (`queue_needs_watcher`): it is
  what re-freezes a parked job that something resumed (`enforce_holds`).
- `HELD_PAUSE_MSG` is gone.

## 2026-12-08: Ctrl-O changes a parked job's model

Asked for: "allow changing the model of a parked job, if possible". It is possible
for a Claude job, but not on the running process: the session has to be stopped and
woken. So the pick is saved on the queue step and applied when the job is resumed.

### Measured (Claude Code 2.1.339, real throwaway `claude-haiku-5-5` jobs)

- `claude --bg --resume <session> --model <other> "<prompt>"` on a stopped job does
  **not** change its model. It prints `note: background session <id> keeps its own
  saved options, so the flags you passed started a copy as <new id>` and runs a new
  job. The copy has the history and the new model, but a new id.
- The saved options are `respawnFlags` in the job's `state.json`
  (`["--name", …, "--model", …]`). With the job stopped, rewriting `--model` /
  `--effort` there and running `claude --bg --resume <session> "<prompt>"` with no
  flags printed `note: woke session <id> with its saved options (--name, --model,
  --effort)`: same job id, same transcript, and the next reply came from the new
  model. Claude Code then wrote the flags back itself, in its own order.
- The same with no prompt gives a live idle session (`idle — send a prompt to start`)
  with the new flags saved.

### What was built

- Ctrl-O on a parked row (and `Model & effort (from its turn on)…` in its `.` menu)
  opens the model picker with a `keep …` row first in each list. Enter at once
  changes nothing. This matters because a job's own model (an alias, a `[1m]` id) or
  effort need not be in the lists; without the keep rows a bare Enter picked the first
  row.
- The pick goes on the queue entry as `model` / `effort`, only where it differs from
  the job's own flags. The row shows it. The job is not touched.
- At the job's turn, or on `Z`, `resume_held_job` sees the pick and, in place of
  SIGCONT: lets the frozen process go, `claude stop`s it, rewrites the two flags in
  `state.json`, and wakes the session. Mid-turn when parked: woken with the usual
  wake prompt (the command that was running is cut off, as in any wake). Idle when
  parked: woken with no prompt. Idle with no process: flags saved, left stopped.
- A pick equal to the job's own model changes nothing and the job resumes by SIGCONT
  as before.
- `x` drops the pick with the step (the confirm says so). A parked Devin session is
  refused.

### Checked

- `tests/sb-agents/test_dash_parked_model.py`.
- End to end with a real job in a private jobs dir: a Haiku job running a heartbeat
  loop was parked mid-turn (`queue --park`), Sonnet 5.5 + `low` picked with Ctrl-O in
  the real dashboard under `ht` (the row then read `sonnet 5.5  low`, the job's flags
  and its frozen process untouched), and the real `queue-watch` resumed it:
  `model of 9fe6559d set to claude-sonnet-5-5 low`, `woke 9fe6559d (model changed)`,
  `resumed 9fe6559d`. Same job id and session id, the transcript went on with
  `claude-sonnet-5-5` replies, and the heartbeat file kept growing.

### Limits

- It writes `respawnFlags` in Claude Code's own `state.json`. That is what makes the
  job keep its id. If a later Claude Code stops reading the flags from there, the job
  resumes on its old model and the watcher logs `model change of <job> did not take`.
- Not checked: a job that was idle when parked, end to end (the no-prompt wake was
  measured by hand, and the path has unit tests).
- No CLI for it (`sb agents-cli queue` has no `--model`).

## 2026-12-11: `x` deletes, `X` takes out as a paused job

`x` used to take a parked job out of its queue. It now deletes, on every queue row, and
the new key `X` takes a row out of the queue and leaves a paused job. The key tables
above describe the keys as first built.

| Row | `x` | `X` |
|-----|-----|-----|
| Parked | Deletes the job with its step. Asks `Delete this parked job? (cannot undo)` | Takes it out of the queue. A live job stays paused (`Z` resumes it); one with no process is left as it was. The old `x` |
| Queued, not started | Deletes the step (as before; the text now says Delete) | Launches it and pauses it at once, outside the queue |
| Queued chain | Unchanged | Refused |

In every case the steps behind the row wait on what it waited on. `x` on a selection
deletes the jobs of the parked rows in it. Both keys are in the `.` menu, the `?` help
and the queue editor. Code and tests: the "`x` and `X` on a queue row" row of
`docs/reference/sb-agents-code-map.md`.

A queued row has no session, so the only way to leave a paused job is to start one and
freeze it. Measured with one real throwaway `claude-haiku-5-5` job (Claude Code on this
machine, 2026-12-11): `launch_queued` returned in 0.4 s, `pause_launched_job` froze the
session's process on its first look, the job was still frozen and on the roster 25 s
later, and after SIGCONT it finished its prompt in 4 s. Stopped and removed after.

Not checked with real jobs: `X` on a queued Devin session (unit tests only).
