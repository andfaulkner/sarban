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

- [ ] Rename hotkey should be ctrl-r, not `r` - frees up `r` for other uses
- [ ] `n` (new job) command shouldn't require a tag - category should be fully optional, not a required first step
- [ ] ctrl-c should kill the `./cb agents` process cleanly instead of being swallowed
- [ ] Remove the tag hotkey (`t`) from the dashboard
