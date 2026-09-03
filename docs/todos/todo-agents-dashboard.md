# cb agents dashboard TODO

Tracking remaining work and polish for the `./cb agents` interactive TUI dashboard (`scripts/cb-agents-dash.py` and `scripts/cb-agents`).

## Done this session

- [x] Return from a job with that job selected in the dashboard (--select passback via resume file)
- [x] `x` hotkey to delete jobs (stops first if running, then `claude rm`; confirmation required)
- [x] `K` (shift-k) hotkey to stop running jobs (`claude stop`; confirmation required)
- [x] `r` hotkey to rename jobs inline, prepopulated with current name
- [x] Remove standalone unpin hotkey (`u`) - pin toggle (`p`) already handles unpinning
- [x] `c` hotkey for "current task" superpin - sorts above pinned jobs, 🔥 icon
- [x] Solid line separators between current/pinned/regular tiers

## TODO
UI
- [x] List memory usage for each job, the way `./cb agents-cli zombies` does

Hotkeys
- [x] Rename hotkey should be ctrl-r, not `r` - frees up `r` for other uses
- [x] Shift-+ should upgrade job from standard to pinned, and from pinned to current (i.e. the 3 levels of importance of jobs). Shift-- (shift-minus button) should do the opposite.
- [x] ctrl-c should kill the `./cb agents` process cleanly instead of being swallowed
- [x] Remove the tag hotkey (`t`) from the dashboard
- [x] Make the t key pin a job (p should also do this)
- [x] The `z` "zombie" hotkey opens a navigable zombie sub-view (select, K=stop, x=delete; Esc/z/q back) instead of bulk-removing
- [x] Get rid of "ctrl-A" hotkey for select all (it doesn't work and has no use)
- [x] Remove navigation with j and k keys

New jobs
- [x] `n` (new job) command shouldn't require a tag - category should be fully optional, not a required first step
- [x] On creating a new job, highlight it immediately when you've submitted it
- [x] When creating a new job, alt-delete should delete entire words.
- [x] When creating a new job, command-left should go to the start, command-right should go to the end
- [x] When creating a new job, Shift-Enter inserts a newline (CSI u, xterm and ESC CR encodings); Ctrl-N and Alt-Enter remain as fallbacks
- [x] When creating a new job, wrap the text when it passes the right side of the screen.
- [x] When creating a new job, add skill autocompletion if what you type starts with `/`

Notifications
- [ ] "Claude Code is waiting for your input" notification currently opens a new iTerm2 window, then opens a second tab, then opens the job in that second tab. THIS IS INCORRECT! What it should do is oepn a new tab in the current iTerm2 window, and run it in there.

Performance
- [ ] Speed up return to the `./cb agents` dashboard