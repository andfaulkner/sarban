# Memory modal (`m`): real numbers, tied to jobs, safer to stop things from

Plan for a `./sb agents` change. Nothing here is built yet. Written 2026-12-11.

Read `docs/reference/sb-agents-code-map.md` first. Do not search for files.

## Goal

You press `m` when the machine feels slow. You want three answers:

1. How tight is memory right now?
2. What is using it: my agent jobs, or something else?
3. What can I stop, and what happens if I do?

Today the modal answers the second question only in part, and with numbers
that are often wrong. It does not answer the other two.

## What exists

`m` works on every tab and calls `Dashboard._show_top_memory`
(`scripts/sb-agents-dash/dash_help_memory.py`). The data comes from
`_top_mem_processes`, `_fetch_process_commands` and `_get_system_ram` in
`scripts/sb-agents-dash/models_limits.py`.

- It runs `ps -eo rss=,pid=,etime=,pcpu=,comm=` every 2 s and adds up
  resident memory (RSS) per executable name. `_MEM_GROUP_ALIASES` folds a few
  names into one row. The 30 largest groups are listed.
- Enter / → opens a group: one row per process (memory, pid, cpu, age, name)
  with its full command wrapped below. `(N more)` shows the rest.
- `c` copies. `K` sends SIGTERM and `x` SIGKILL to the process or the whole
  group, after a confirm that lists the pids.
- The title line shows `RAM: 22.8GB / 36GB used`, from `vm_stat`.
- It erases the screen and draws its own box. It has no tests.
- Added 2026-12-11, after this plan was written: Tab (or the `Processes` /
  `Apps` switch in the title row) flips to an Apps list, the applications
  Force Quit Applications shows, by name, each with the RSS of every process
  in its bundle (`mem_apps.py`, `running_apps` from `lsappinfo`). The `ps`
  read is now `_read_mem_processes` (with `ppid` and the full path) and the
  grouping `_group_mem_processes`. The modal has tests,
  `test_dash_memory_modal.py`. Design 4's `.app` grouping can reuse
  `app_bundle`; the Apps list should take the footprint number in phase 1.
- Added 2026-12-14: in the Apps list an opened Google Chrome lists its tabs,
  by window when it has several, and `K` / `x` closes the tab or window under
  the cursor (`mem_chrome.py`, through Chrome's scripting interface). A tab
  row has no memory figure: Chrome does not say which process a tab runs in.
  The cursor follows its tab when the list is read again, which is problem 5
  solved for tab rows only.

The Jobs tab has its own Mem column: `build_activity_map` in
`scripts/sb-agents-helper.py` adds up RSS over each live job's process tree
(`get_tree_rss_kb`). The default saved view "Memory" sorts jobs by it.

## What is wrong

Measured on 2026-12-11 on this machine (macOS, 24 GB, 711 processes) with the
same `ps` call the modal makes.

| # | Problem | What was measured |
|---|---------|-------------------|
| 1 | RSS is the wrong number on macOS. It leaves out memory the system has compressed or swapped, and it counts shared pages again in every process | The VM process shows 2.6 GB; its real footprint is 9.8 GB, so the largest user of memory is listed second at a quarter of its size. `watchman` shows 9 MB and uses 257 MB. One job's process tree shows 697 MB and uses 188 MB |
| 2 | Nothing says which job a process belongs to | A job's processes are spread over `claude bg-pty-host`, `claude bg-spare`, `bash` and `Python (40)`. No row is a job |
| 3 | The title says nothing about swap or pressure | Swap was 6.5 of 8 GB used. The modal showed only RAM used. On Linux the line is blank, because it needs `vm_stat` |
| 4 | Stopping is blind | `x` on `Python (40)` signals this dashboard, the queue watcher and chain runners. `x` on `claude bg-spare` hits every job. The confirm lists pids, not jobs. A raw signal to a job's process also skips `claude stop` |
| 5 | The highlight jumps | The cursor is a row number. Each 2 s refresh sorts the list again, so the highlight lands on another process while you aim at one |
| 6 | Grouping is by exact name | Chrome is three rows (8.8 GB, 848 MB, 415 MB) and no row gives its total. The alias table has `Google Chrome Helper (Renderer)`; the real name here is `Google Chrome Helper (Aperitif Renderer)`, so the alias never matches |
| 7 | Only 30 of 506 groups, and no search | You cannot look up one process by name or pid |
| 8 | It blanks the screen | Other menus draw a box over the live dashboard (`_menu_frame`) and take clicks (`_menu_mouse`) |
| 9 | No tests | One 390-line method reads `ps`, lays out rows and handles keys |

Two facts the design rests on, both checked on 2026-12-11:

- `proc_pid_rusage(pid, RUSAGE_INFO_V2)` in `libproc` gives
  `ri_phys_footprint`, the number Activity Monitor shows. It answered for all
  461 processes of the current user and for none of the 251 owned by other
  users. Reading all of them took 1 ms. The helper already loads `libproc`
  through `ctypes` for `_darwin_pulse`.
- `sysctl -n vm.swapusage` and `sysctl -n kern.memorystatus_vm_pressure_level`
  (1 normal, 2 warn, 4 critical) answer without root.

## Ways to tie memory to jobs

**A. One list with an "Agent jobs" row (picked).** The processes of every live
job leave their app groups and go under one row, `Agent jobs (12 live)`, with
the total. Open it and each job is a row; open a job and its processes are
rows. You see at once how your jobs compare with Chrome or the VM, and
nothing is counted twice.

**B. Two views, switched with Tab** (apps, jobs). Each view is simple, but the
jobs view repeats the Jobs tab's own "Memory" view, and neither view shows
jobs next to everything else.

**C. Only label processes with their job's name.** Cheap, but you still cannot
see what one job uses in total without adding rows up by eye.

A is picked because the question is "my jobs, or something else?", and only A
puts both in one sorted list.

## Design

### 1. The number

- New `process_footprint_kb(pid)` in the helper, next to `process_pulse`. On
  macOS it reads `ri_phys_footprint`. It returns None on Linux, for another
  user's process, or when the call fails (it does inside a sandbox).
- Memory of a process = its footprint when that is readable, else its RSS.
  Memory of a tree = the sum of that over the tree. A value that fell back
  to RSS is not marked: other users' processes are mostly small system
  services.
- Shape: one new function builds `{pid: kb}` for a process table (footprint,
  else RSS). `get_tree_rss_kb` keeps its three arguments and only loses "rss"
  from its name, so its callers pass that map where they pass the RSS map
  today, and tests that hand it a `{pid: kb}` map keep working.
- The modal and the Jobs tab's Mem column use the same map, so a job shows
  one number in both places. The callers to change are `build_activity_map`
  and `cmd_zombies` in the helper and `build_mem_map` in `job_rows.py`. Mem
  values of Claude jobs will drop, because shared pages are no longer
  counted once per process.
- The column label in the modal changes from `RSS` to `Mem`.

### 2. The title: how tight memory is

```
│ Memory      19.2 / 24 GB used · swap 6.5 / 8 GB · pressure: warn │
```

- macOS: used and total as today, swap from `vm.swapusage`, pressure from
  `kern.memorystatus_vm_pressure_level`. The word is green, yellow or red.
- Linux: used, total and swap from `/proc/meminfo`. No pressure word.
- A part that cannot be read is left out. Cached for 5 s, as today.
- When the box is too narrow, drop pressure last: swap first, then the word
  "used".

### 3. The Agent jobs row

```
│     Mem  Process                                                 │
│  2.1 GB  ▾ Agent jobs (12 live)                                  │
│  412 MB    ▸ working  [FEAT] memory modal plan           9 procs │
│  188 MB    ▸ idle     fix queue header                   2 procs │
│  9.8 GB    com.apple.Virtualization.VirtualMachine               │
│  9.0 GB  ▸ Google Chrome (51)                                    │
```

- Always the first row, closed when the modal opens. The rest is sorted by
  memory as today.
- A live job is one whose process is alive: `alive` in its activity dict, or
  a Devin session with a `pid`. A paused or parked job counts (it holds
  memory). A queued row that has not started does not. The `(12 live)` count
  and the "this stops N jobs" rule in design 5 both use this.
- A job's processes are its root process and everything under it. The root
  pid is the one `build_activity_map` already finds (the `pid` in the
  activity dict).
- **Check first, not yet checked:** which process that pid is. On 2026-12-11
  each job was a `claude bg-pty-host` with one `claude bg-spare` under it,
  and the shells and scripts under that. If the roster pid is the
  `bg-spare`, the tree misses the `bg-pty-host` above it (about 50 MB a
  job): then add a parent that is a `claude bg-pty-host` to the job. The
  Mem column gets the same fix, since it uses the same tree.
- Job data must stay fresh while the modal is open. Today it does not: the
  activity map is only polled in the main loop's idle tick
  (`_poll_mem_map` in `dash_input.py`), and the modal has its own loop. Call
  `_poll_mem_map()` on the modal's idle tick, as the prompt editor's loop
  does (`dash_editor.py`), and start a new pass (`_start_mem_map`) when the
  last one is older than the dashboard's usual poll. No second poller.
- Job rows are built from the dashboard's job list and activity map, not
  from `self.rows`: the Jobs table may be filtered, or another tab may be
  open.
- Jobs are sorted by memory. A job row shows memory, state (coloured as in
  the Jobs tab), name and process count. Enter / → lists its processes the
  way a group's are listed today.
- `g` on a job row closes the modal, switches to the Jobs tab and puts the
  cursor on the job (`_reveal_job`).
- With no live job the row reads `Agent jobs (none live)` and does not open.

### 4. Grouping

- On macOS a process whose path has a `.app` folder is grouped under the
  first one in the path, so `Google Chrome` is one row holding the browser,
  its helpers and its renderers. Rows inside keep their own names. The path
  is `ps`'s `comm`, already the last column of the call: on macOS it is the
  full path, spaces included (checked 2026-12-11).
- Anything else is grouped by executable name, as today.
- `_MEM_GROUP_ALIASES` loses its Chrome, Slack and Dropbox entries. The two
  `claude` entries become one group, `claude`, for claude processes that are
  not in a job's tree (the daemon, interactive sessions).

### 5. Stopping things

- **Job row:** `K` stops the job the way `K` in the Jobs tab does: same
  confirm, a paused job resumed first, `claude stop` or the Devin stop, then
  a reload. Move the part of `_action_stop` after `live_rows` is built into
  a helper that takes those rows, and call it from both. `x` is refused with
  "x deletes a job: do that on the Jobs tab". To force-kill a job that will
  not stop, open it and press `x` on its process.
- A job whose tree holds this dashboard (a dashboard started from inside a
  job) is refused on `K` with "This dashboard runs inside that job".
- **Agent jobs row:** `K` and `x` are refused with "Pick a job".
- **A process or group:** before the confirm, work out which live jobs have a
  process in the set or under it. The confirm names them: "This stops 3
  running jobs: …". With none, the confirm is as today.
- This dashboard's own process and its parents are never signalled. They are
  left out of a group, and the confirm says so. On their own row `K` / `x`
  is refused with "That is this dashboard".
- Just before each signal, check that the pid still has the name it was
  listed with. Skip it if not.

### 6. Cursor, search, list length

- The cursor follows what it was on (a group's name, a job's id, a pid), not
  a row number. If that row is gone it moves to the nearest row.
- `/` opens a filter line. It matches group names, process names, pids, job
  names and commands already fetched. It searches every group, not only the
  listed ones. Esc clears the filter first; a second Esc closes the modal.
- With no filter the 30 largest groups are listed, then one row
  `(476 smaller, 1.3 GB)`. Enter on it lists them all.

### 7. Frame and mouse

- Draw with `_menu_frame`, so the box sits over the live dashboard and
  `SB_AGENTS_MODAL_MENUS=0` still gives the full screen.
- A click selects a row. A click on the selected row does what Enter does.
  The wheel works as today.

### 8. Opening it on one job

- `.` on a live job row in the Jobs tab gets a new entry, "Memory: what this
  job is using…" (add it in `chain_launcher_rows.py`, where the `.` entries
  are built). It opens the modal with Agent jobs open and the cursor on that
  job, with its processes listed.
- Plain `m` opens at the top, as today.

### 9. Code layout and tests

- New `scripts/sb-agents-mem.py`, with no curses in it, like
  `sb-agents-docker.py` and `sb-agents-chains.py`. It holds: the system line
  (`system_memory`), the snapshot (process table → groups, with job trees
  taken out), the app-name rule, the row list for a given set of open rows
  and a filter, and the "which jobs does this stop" rule. Each takes the
  process table and the live jobs as arguments, so tests pass fake ones.
  `python3 scripts/sb-agents-mem.py` prints the listing as plain text.
- The modal moves to its own part, `scripts/sb-agents-dash/dash_memory.py`
  (add it to `PARTS`). It only draws rows and handles keys. `_show_help`
  stays where it is.
- Tests, registered in `tests/sb-agents/unit.test.ts`:
  - `test_mem.py`: footprint with RSS fallback, tree sums, app grouping, job
    trees taken out of groups, the system line on macOS and Linux text, the
    filter, the jobs-stopped rule.
  - `test_dash_memory_modal.py`: the modal with scripted keys, the way
    `test_dash_chain_launcher.py` drives its modal: cursor stays on its row
    over a refresh, open and close, `/`, `g`, each refusal, the confirm text,
    and that the dashboard's own pid is never signalled (`os.kill` patched).
- No test may run the real `ps` or signal a real process.

## Build order

Each phase leaves the modal working and is one commit.

1. **Right numbers.** Footprint in the helper, used by the Mem column and the
   modal. Title line with swap and pressure. Cursor follows its row. Data
   moves to `sb-agents-mem.py`, the modal to `dash_memory.py`, with tests for
   both. No new keys.
2. **Jobs.** First the root-process check in design 3. Then the Agent jobs
   row, job rows, fresh job data while the modal is open, `g`, the `.` menu
   entry, the claude group.
3. **Safer stop.** Job-aware confirm, `K` on a job row, the refusals, the
   dashboard guard, the pid name check.
4. **Finding things.** App grouping, `/` filter, the `(N smaller)` row.
5. **Frame.** `_menu_frame`, clicks.

Phases 1 to 3 are the ones that change what you can learn and do. 4 and 5 are
polish and can wait.

After each phase: `npx vitest run --project sb-agents`, then open the real
dashboard and press `m` (see the memory notes on checking the dash under `ht`
and in the panel host).

## Not in this plan

- Memory over time (a growth column, a history kept by the dashboard). Worth
  a look later for finding a leaking job. It needs its own design.
- Which Chrome tab or which Docker container is behind a process.
- Linux footprint (`smaps_rollup`). Linux keeps RSS.
- Stopping other users' processes.
- Pausing from the modal. A paused process keeps its memory.

## Decisions that are yours

1. **The Jobs tab's Mem column changes too** (design 1). Its values drop for
   Claude jobs, for example 697 MB to 188 MB for one job measured today. The
   other choice is to change the modal only and live with two numbers for
   one job. Picked: change both.
2. **Agent jobs is always the first row**, even when it is not the largest
   (design 3). The other choice is to sort it with the rest.

## Docs to update when built

- `docs/reference/sb-agents-code-map.md`: a row for `sb-agents-mem.py`, the
  parts table (`dash_memory.py`), a row for the modal.
- `?` help: the `m` line on every tab says "(system-wide)" today
  (`dash_help_prompts.py`); the Jobs tab gets the `.` entry.
- `docs/reference/sb-agents-guide.html`: the memory screen and its keys.
- `docs/todos/todo-agents-dashboard.md`: the "Memory screen" list.
