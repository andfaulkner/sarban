# Docker Monitor TODO

## Backlog

- [ ] Identify which service group each container belongs to (e.g. frontend MFEs from mfd-docker-frontend vs backend services from mfd, vs standalone infra). Not just which compose file launched it — some containers are logically part of the same "stack" even if started separately. Needs a clear label/column and a way to discover the grouping automatically.

## Done

- [x] Fix terminal cleanup on exit — manually send escape sequences to disable mouse reporting, exit alt screen, reset terminal. Previous approach muted stdout which prevented blessed from restoring terminal state.
- [x] Add 2 more spaces between MEM% and NET I/O columns
- [x] Remove blank row between headers and first container row
- [x] Uptime: "About a minute" → "~1 min", all "minute(s)" → "min"
- [x] Fix row click not persisting
- [x] Pinned stopped containers render fully dim
- [x] Page Up / Page Down in log viewer
- [x] Scroll wheel moves cursor / scrolls logs
- [x] Suppress exit errors
- [x] Log viewer: line numbers & timestamps, `t` toggles
- [x] Transitional states: stopping/starting/restarting
- [x] STATE column (Docker state: running/exited)
- [x] `?` help works from any view
- [x] Totals row (CPU%, MEM, MEM%)
- [x] Smarter status detection (log patterns + resource heuristics)
- [x] Divider lines extend to full terminal width
- [x] `?` correctly opens help over info overlay
- [x] SERVING column — HTTP probe checks if dev server responds
- [x] Confirm prompt only dismisses on y/n/Esc
- [x] Fix mfd-root/mfd-remotes serving detection — probe `/` not `/remoteEntry.js`
- [x] Rename columns: STATUS→PHASE (lifecycle phase), BUILT→SERVING
- [x] PHASE integrates serving signal: SERVING=yes → ready, SERVING=no + logs say ready → starting
- [x] New status values: starting, compiling (was building)
- [x] Fix MEM% totals — use single host memLimit, not sum of all container limits
