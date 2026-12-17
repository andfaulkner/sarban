# TODO - next steps

- [x] agents dashboard: Fix pasting multi-line text into "new job" prompt submitting the job instead of inserting the text
- [x] agents dashboard: Strip `[TAG]` prefixes from the prompt sent to Claude when launching a new job via `n` hotkey, but keep the tag in the job name (e.g. `[E2E] Review this PR: link` becomes prompt `Review this PR: link` with job name `[E2E] Review this PR: link`) — done in `Dashboard._edit_and_launch` (scripts/sb-agents-dash.py), covered by `test_edit_and_launch_forwards_key_and_strips_prefix`
- [x] slack-catchup: Convert markdown links to clickable terminal hyperlinks (OSC 8)
- [x] slack-catchup: Store raw NDJSON data and add --prev flag for replay
- [x] Add todo list location (docs/todos/todo.md) to CLAUDE.md directory structure
- [x] slack-catchup: Format Priority Summary as header on own line with numbered items
- [x] slack-catchup: Archive final output to ./tmp/slack-catchup/ (skip for --prev)
- [x] slack-catchup: Limit archive to 10 items, prune oldest after storing new one

## Done since 2026-11-27

### Branch modal
- [x] Git branch modal with Branches and Tags tabs, opened from the focusable branch name on the Jobs title line
- [x] Merge branches from inside the branch modal with a dedicated picker
- [x] Delete local and remote branches with the `d` key in the branch modal
- [x] Pull main with `p` and offer a pull before merge
- [x] Show a merged column in the branch modal, marking each branch against main/master
- [x] Page jump with Ctrl-D/Ctrl-U and Shift-Down/Up in the branch picker
- [x] Decode escape key sequences in the branch picker instead of dropping them

### Claude Code trust prompt
- [x] Ask Claude Code's own trust prompt before chain, queue, job and sb-bg launches
- [x] Add `write_trust` to set a folder's trust flag in Claude Code config directly
- [x] Refactor to ask trust in a dialog and write the flag directly
- [x] Trust prompt in setup for the folder being set up
- [x] Add `trust` command to sb-agents help

### Compact top rows and narrow terminal
- [x] Fold view block chips to emoji and overlay VS16 glyphs on narrow terminals
- [x] Fold save and load boxes to emoji with the view chips
- [x] Shift the table layout down when Devin sits under the Models row
- [x] Compute the Models row parts once per draw and shift rows when Devin wraps
- [x] Shorten top-right buttons step by step on a narrow Jobs tab (six label levels)
- [x] Draw focus marks beside the focused view button
- [x] Stop rewriting the top-row glyph overlays on every draw
- [x] Use the folder emoji for the load view box and the link emoji for the chains chip

### Saved views
- [x] Save and load buttons for Jobs tab views, with Ctrl-S and Ctrl-L
- [x] Saved views data layer
- [x] Default saved views that are always there and cannot be overwritten
- [x] Pin favourite saved views in the load box
- [x] Mark the live view as current in the Save and Load boxes
- [x] Colour default views red in the view pickers
- [x] Move save and load into the view block's right end, then beside the tabs

### View block and filtering
- [x] Chains, groups, flat, prioritize and queues-only filter buttons in the Jobs tab view block
- [x] Move Chains, Grouped and Prioritize buttons from Models row to view block
- [x] Icon legend in the Jobs tab view block
- [x] Flat view toggle that lists all jobs without grouping
- [x] Show foldable state titles in flat view when grouping by state

### Queue parking
- [x] Park a job in a queue with `Q`, always continuing its session when reached
- [x] Park several jobs behind any live job, park paused jobs too
- [x] Show parked jobs inside their queue with underlined last row
- [x] Queue headers with pin, current, active marks and their own colour
- [x] `X` takes a queued or parked job out of the queue paused; `x` deletes it
- [x] Move a running or paused job onto a queue
- [x] Show a queued chain as a chain in its queue and run it there
- [x] Chain queue entries in Jobs tab, marked queued in the chain launcher

### Settings, modes and Devin toggle
- [x] Settings cog button drawn left of the clock, focusable, opens settings on click
- [x] Settings switch that turns Devin off and refuses new Devin sessions
- [x] Mode picker: `M` sets the mode new Claude jobs start in, Ctrl-O picks model/effort on a row
- [x] Mode list in the job model and effort picker with Tab/arrow section switching
- [x] Sort the Settings menu and Jobs tab hotkeys into saner categories
- [x] Show only the current tab's PRs or Jira section in settings
- [x] Hide all Devin entries (menus, keys, pickers, legend, footer) when the devin CLI is missing

### Memory modal and RAM button
- [x] RAM button on the Models row, focusable and opens the memory modal
- [x] Multi-select batch helpers for the memory modal (stop, force-kill selected rows)
- [x] Apps list in the memory modal with a Processes/Apps switch
- [x] List and close Chrome tabs in the memory modal's Apps list
- [x] Colour selected rows with cyan, save/restore selection set when switching mode
- [x] Rename `dash_memory_batch.py` to `mem_batch.py` and load it as a dashboard part

### Chain launcher
- [x] Chain launcher modal, opened from `H`, the menus and a Models-row button
- [x] Chain launcher data layer, parse chain step names, expose pending steps
- [x] `Q` on a chain header or step parks the running step in a queue
- [x] Track chain process in queue so dependents wait for it

### Nested chains
- [x] Nest a chain under the job that launched it, record the launching job
- [x] Keep nested chains under their job for left, move and sidecar saves
- [x] Mark a queue job's nested chain with a ↳ in the Jobs tab

### Help screen
- [x] Hotkeys and Buttons tab views in the help screen, switchable with Tab and click
- [x] `K` key lookup and `key:x` search in the `?` help screen
- [x] Let a help key lookup of a click run to the end of the label
- [x] Let the wheel scroll the `?` help while the mouse is off
- [x] Page jump with Ctrl-D/Ctrl-U in help prompts, docker, legend and prompt picker views

### Focus and navigation
- [x] Move focus to a clicked button or job row in the Jobs tab
- [x] Up/Down focus moves to the button directly above or below
- [x] Shift-←/→ move 5 buttons in Jobs tab button rows without wrapping
- [x] Wrap left and right focus at both ends of the tabs, top bar and view rows
- [x] ↑ and ↓ move between the dash folder name and the stuck chip or RAM
- [x] Ctrl-Cmd-←/→ and Cmd-Option-←/→ switch between dashboard and job panel
- [x] Tab moves to the side panel on the Jobs tab; Shift-Tab passes through
- [x] Ctrl-Alt-←/→ move between side panel panes by direction
- [x] Use cyan focus colour for highlighted buttons

### Stuck jobs
- [x] Show a job that waits on a hung background command as stuck
- [x] Stuck chip, `W` dialog key and auto-stop setting in the dashboard
- [x] `sb agents-cli stuck` to list stuck jobs and stop or mark their background command
- [x] Let a person mark a job's background shells as "keep waiting" or "left running"

### Job state and sorting
- [x] Launch intent preserved across reload, queue landing and pending-to-real transitions
- [x] Show the original prompt when opening a pending queue row
- [x] Undo and redo on the Jobs tab (`u`, Ctrl-Y, Ctrl-Shift-Y)
- [x] Sort jobs by Last Opened within each state section; Opened column
- [x] Model and effort columns in the Jobs tab, colourised by family/level
- [x] Ctrl-P pauses and resumes on the Jobs tab
- [x] Marking a job done also unpins it
- [x] Reduce auto-refresh interval from 30s to 15s
- [x] Tooltip with Ctrl-Shift-? that stays visible across navigation
- [x] `y` key to copy the path in the dashboard path popup

### Setup in other folders
- [x] `setup-project.sh` as the one entry point for single-repo and polyrepo folder setup
- [x] `setup-single.sh` and `setup-polyrepo.sh` with shared `_project-common.sh` library
- [x] Kit manifest (`kit.json`) listing the files setup copies into a folder, with templates
- [x] Kit install, status and git exclude actions in the setup script and helper
- [x] Dashboard Setup button, menu entry and choice dialog for setting up the current folder
- [x] Setup data layer for state, records, rerun text and undo of unrecorded runs
- [x] Settings reuse for folders that are not a Sarban checkout
- [x] Devin kit group that installs `.devin/` skills
- [x] Chains kit entry and `/review-pr` in the PR kit
- [x] `SB_SETUP_SELECT` and `SB_SETUP_CLONE`/`SB_CLONE_URL_TEMPLATE` for headless setup
- [x] Route `sarban setup`, `sarban git`, `sarban status/branches/changes/pull` and `sarban regenerate-context` through `sarban-project.sh`

### sbagents global launcher
- [x] `sbagents.py` launcher that runs the dashboard from any folder
- [x] `sarban` as a second name for `sbagents` in the installer
- [x] Bundle builder (`sbagents-install.py`) with `--release` and `--from-bundle`
- [x] `install.sh` to install sarban from a GitHub release
- [x] `package-release.sh` to build release files (`./sb package`)
- [x] `sarban chain` and `sarban chain-watch` commands routed through sbagents
- [x] `chain-install` replaces a sarban-install shim with its link

### Scrape-site skill
- [x] `/scrape-site` skill to save a whole website's text as markdown
- [x] Auto mode with a fixed scope rule and recoveries
- [x] Result.json, exit codes and stable output for crawls
- [x] Available globally via `chain-install`; `./sb scrape-site` command

### Prompt templates
- [x] Ctrl-T picker for prompt templates with a New template button
- [x] Settings manager for prompt templates

### Other
- [x] Draw unfolded queues and chains as blocks with a line and closing dashes
- [x] Scope Ctrl-G group picker to the current project
- [x] Scroll the legend with the mouse wheel; mention the mouse wheel in the footer
- [x] Show scope and git branch in the dash Jobs title row; click folder name to show full path
- [x] Prompt editor: added sonnet, opus and fable to the model picker
- [x] No-git-squash rule to prevent collapsing commit history
- [x] Mouse support partly done: clickable rows, tabs, top bar, right-click menu, scroll
- [x] Drop the untiered queue row flag and clean up related helpers
- [x] Order Jobs tab action menu entries in the same groups for every row kind
- [x] Default the Claude Code plugins prompt to yes for every project type in setup
- [x] `sb-git` no longer fails `status` and `changes` when the workspace root is not a git repo
- [x] CLAUDE.md shortened and tightened across multiple sections

## sb agents - Herdr-inspired improvements

Inspired by https://herdr.dev/ comparison (2026-10-22).

### High value, feasible
- [ ] Semantic state detection - parse transcripts for structured signals (tool calls in flight, permission prompts, `result:` lines) instead of pattern-matching prose. Detect "blocked on input" as a first-class state.
- [ ] Lightweight daemon - a small supervisor (`sb agents daemon`) that owns the queue, runs PR polling, and fires notifications without tying up a Claude session. Survives terminal close.
- [ ] Blocked-job surfacing - when a job is waiting for user input (permission prompt, clarifying question), bubble it to the top with distinct visual treatment
- [ ] Mouse support - clickable rows, tabs, and scroll in the TUI. Not pane splitting, just basic navigation.
- [ ] Token burn rate - show tokens/min per job in the Jobs tab to spot runaway agents before they eat the quota
- [ ] Generic agent launch - `./sb bg --cmd "aider ..."` to track any agent CLI in the dashboard, not just Claude and Devin

### Medium value, more work
- [ ] Multi-machine visibility - SSH into a remote machine's jobs dir to show remote agents alongside local ones (`ssh host 'sb agents-cli list --render-json'` on a timer)
- [ ] Agent-to-agent messaging - a simple channel (file-based or socket) for running jobs to hand context to each other, enabling fan-out beyond sequential chains
- [ ] Process ownership for attach/detach - dashboard or daemon holds the PTY so attach/detach is instant reconnection, not a fresh PTY setup

### Nice to have
- [ ] Lifecycle hooks - on-job-start, on-job-done, on-state-change events that external scripts can subscribe to (composable replacement for `SB_AGENTS_*` env vars)
- [ ] Layout persistence - restore pinned-job positions, tab state, and scroll position after dashboard restart
- [ ] Devin session recovery - auto-detect and reconnect to orphaned Devin sessions after machine restart
