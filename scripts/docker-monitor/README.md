# Docker Monitor TUI

Real-time Docker container monitor with keyboard navigation, live stats streaming, and dev-server build status detection.

## Usage

```bash
# Interactive TUI
node bin/docker-monitor.js

# One-shot snapshot (no TTY needed)
node bin/docker-monitor.js --snapshot
```

## Features

- **Real-time stats** — CPU, memory, and network I/O stream continuously via Docker's streaming API (~1/sec)
- **Instant lifecycle events** — container start/stop/restart appear immediately via Docker event stream
- **Dev-server build status** — detects `ready`, `building`, `installing`, `error` from container logs for dev-server containers (names starting with a prefix in `SB_DOCKER_DEV_PREFIXES`, comma-separated; optional dependency graph in `SB_DOCKER_DEP_GRAPH` as JSON)
- **Sorted display** — running containers cluster at top, stopped at bottom. Click column headers or press number keys to sort.
- **Pinning** — pin important containers to the top; persisted to `~/.config/sb-docker-monitor/pins.json`
- **Log viewer** — split-pane streaming log viewer with follow mode and search
- **Container actions** — restart, start, stop with inline confirmation

## Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `↑` / `k` | Move cursor up |
| `↓` / `j` | Move cursor down |
| `g` / `G` | Jump to top / bottom |
| `1`-`6` | Sort by column (toggle ascending/descending) |
| `/` | Filter by name |
| `p` | Pin / unpin container |
| `r` | Restart selected container |
| `s` | Start / stop (context-aware) |
| `l` | Open log viewer |
| `i` | Show container info |
| `?` | Help overlay |
| `q` | Quit |

### Log Viewer

| Key | Action |
|-----|--------|
| `↑` / `↓` | Scroll |
| `f` | Toggle follow mode |
| `g` / `G` | Jump to top / bottom |
| `Esc` | Close |

## Architecture

```
src/
├── index.js      # Main entry — wires Docker events + stats streams to UI
├── docker.js     # Dockerode client with streaming stats and event watching
├── status.js     # Dev-server log-based build status detection
├── ui.js         # Blessed TUI — rendering, keyboard handling, overlays
├── pins.js       # Pin persistence
└── snapshot.js   # Non-TTY snapshot mode
```

### Real-time update flow

1. **Docker events stream** → instant container lifecycle changes (start/stop/die/create)
2. **Docker stats stream** → continuous CPU/mem/net per running container (~1 update/sec)
3. **Log polling** → dev-server build status detection every 5 seconds (80-line tail)
4. **Safety net refresh** → full container list re-sync every 15 seconds

## Requirements

- Node.js 18+
- Docker (Colima, Docker Desktop, or standard daemon)
- Auto-detects Docker socket via `docker context` or well-known paths

## Changelog

### v2.2
- Check the Docker daemon is reachable before starting the TUI; print what endpoint failed and how to start a runtime instead of crashing mid-teardown (`--snapshot` too)
- Silence the `xterm-256color.Setulc` terminfo dump at startup — blessed can't compile that extended cap from ncurses 6.4+, so skip extended caps (`extended: false`) rather than letting it fail and fall back

### v2.1
- Rethink column semantics: STATUS → **PHASE** (lifecycle: starting → installing → compiling → ready)
- PHASE now uses SERVING as ground truth: `serving=yes` → ready (regardless of logs), `serving=no` + logs say ready → starting (compiled but server not yet responding)
- New phase values: `starting` (just booted or compiled but not yet serving), `compiling` (was "building")
- Time-based heuristic when logs are inconclusive: <15s → starting, <90s → installing, <300s → compiling
- Fix MEM% totals using single host memory limit instead of sum across all containers (was showing ~5% when real usage was ~65%)

### v2.0
- Rename columns: STATUS → BUILD, BUILT → SERVING
- Fix dev servers showing perpetual "no" — health check now probes `/` instead of a bundle file
- Confirm prompt (y/n) no longer dismisses on random keypresses — only y/Y, n/N, or Esc
- SERVING column widened to fit header + sort arrow

### v1.9
- Divider lines now extend to full terminal width (was capped at 78 chars)
- Exit errors suppressed more aggressively — mute both stderr and stdout during screen.destroy()
- Fix `?` not opening help when info overlay is open — separate `_isHelpOpen` flag so help/info state tracked independently
- New **BUILT** column — answers "can the browser fetch this container's built bundle?"
  - Uses `docker exec node` to HTTP probe the dev server's bundle on each dev-server container's port
  - Auto-discovers `DEV_SERVER_PORT` env var from container config, caches per container
  - Polled every 10 seconds; shows `yes` (green) / `no` (red) / `···` (pending)
  - Non-dev-server and stopped containers show `-`
  - Sortable (key 4, or click header)

### v1.8
- Totals row at bottom of table showing aggregate CPU%, MEM, and MEM% across all running containers
- Fix exit errors — mute stderr during blessed screen teardown to suppress terminfo Setulc spam
- Fix `?` not opening help when info overlay is open — separate `_isHelpOpen` flag from `infoView` state so help and info overlays are tracked independently
- Smarter status detection using multi-signal approach:
  - Primary: log pattern matching with 150-line tail (up from 80), plus `ModuleFederationTypesPlugin "types compiled"` as a ready signal
  - Fallback heuristic: if running >3 min with >150MB memory → ready (handles cases where "compiled successfully" scrolled out of tail)
  - Graduated fallback: >60s + >50MB → building, >10s → installing
  - Better error filtering: excludes `console.error` and `deprecated` npm warnings

### v1.7
- Transitional action states: stopping/starting/restarting shown in STATUS column with cyan color while action is in progress
- New STATE column showing Docker container state (running/exited/created) — separate from the internal STATUS (ready/building/error)
- `?` help now works from any view — pressing `?` while in log viewer or info overlay opens help; pressing again closes it
- Sort keys updated to 1-7 to cover the new STATE column

### v1.6
- Fix row click actually persisting — disabled blessed's built-in list mouse handling (which fought with our cursor); handle all mouse events on screen directly with proper listIndex→cursorIndex mapping
- Scroll wheel in container list moves cursor persistently
- Scroll wheel in log pane scrolls logs (3 lines per tick)
- Suppress exit errors (blessed xterm-256color.Setulc terminfo spam) — call `screen.destroy()` before `process.exit()`
- Log viewer shows line numbers and timestamps by default; `t` key toggles meta on/off
- Logs fetched with Docker `timestamps: true`; parsed into `{ timestamp, text }` objects

### v1.5
- Fix row click not persisting selection — use blessed `select` event to sync cursor back
- Pinned stopped containers now render fully dim (no yellow ★ or color tag leaks from nested tags)
- Page Up / Page Down in log viewer scrolls by one page (~log pane height)

### v1.4
- Wider gap between MEM% and NET I/O columns (4 spaces instead of 2)
- Remove blank row between column headers and first data row
- Uptime abbreviation: "About a minute" → "~1 min", "minutes" → "min" everywhere

### v1.3
- Fix `i` key not closing info overlay (was checking wrong variable from keypress event)
- Click a row in the list to select it (maps list index through separator offsets)
- Sort by uptime now sorts by actual duration (parses "2 weeks", "6 days" into seconds) instead of by container creation time
- Document all changes in README

### v1.2
- Column alignment fix — header and data rows use identical 2-char prefix + 2-space column gaps; status text padded before color tags applied
- Fix selected row rendering literal `{bg-#3a3a5c}` tag text — use blessed's native `style.selected` instead of injecting tags
- `i` and `?` now toggle their overlays (press again to close)
- Pin separator line (───) between pinned/unpinned sections restored, with cursor↔list index mapping to prevent highlight misalignment

### v1.1
- Rewritten from Go to Node.js for maintainability
- Streaming Docker stats API (~1/sec) replaces 2-second polling
- Docker event stream for instant container lifecycle updates
- Running containers cluster at top, stopped at bottom
- Column header click to sort, ▲/▼ arrow indicators on active sort column
- Keys 1-6 sort by column, repeat toggles ascending/descending
- Pin immediately updates row position and follows cursor
- Uptime column added (extracted from Docker status string)
- Dev-server status detection uses 80-line log tail (handles noisy containers like chatty dev servers)
- ANSI escape stripping in log parser for accurate status detection
- Vite dev server patterns recognized ("built in", "Listening at")

### v1.0
- Initial Go implementation with Bubbletea TUI
- Docker client, navigable table, stats, internal status detection
- Container actions, log viewer, info overlay, pinning, sort, filter
