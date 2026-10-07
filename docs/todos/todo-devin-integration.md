# Devin integration TODO (`feat/add-devin`)

Tracking the work to make Devin CLI sessions first-class citizens in the ai-workspace
agent tooling (`./cb agents` dashboard, `./cb agents-cli`, `./cb bg`, and the attach
supervisor). Every item below landed on the `feat/add-devin` branch between 2026-10-05 and
2026-10-07.

## Done

Workspace config
- [x] Allow `.devin/` config to be tracked in git (`.gitignore` whitelist) [3fefc62]
- [x] Add Devin agent permission config at `.devin/config.json` [3047f8a]
- [x] Update `./cb help` text and CLAUDE.md so `bg` / `agents` / `agents-cli` are no longer described as Claude-only [e356c73]

Dashboard (`scripts/cb-agents-dash.py`)
- [x] Track Devin sessions alongside Claude jobs in the dashboard [fe05dd6]
- [x] List and display Devin sessions as rows - `devin list` / transcript lookups, lock-file liveness checks, and `devin:latest` resolution for direct selection [f4a72f4]
- [x] `Ctrl-N` hotkey launches an interactive Devin session from the dashboard [9302e9c]
- [x] Fix Devin tool-hint formatting and shell command grouping [93f7dea]
- [x] Route Devin launch/resume through `cb-agents-attach --devin --cwd ...` instead of a bare subshell, so left-arrow returns to the dashboard for Devin too [32eac31]
- [x] Support tier (`+`/`-`/`c`), rename (`Ctrl-R`), stop (`K`) and archive on Devin rows - Devin CLI only exposes `list`/`rm`, so renames and archives live in the cb-agents sidecar (keyed by session id, `backend=devin`) and stop sends SIGTERM to the session's lock pid; Devin primitives moved into `cb-agents-helper.py` [0607297]
- [x] `x` delete on Devin rows: force `devin rm`, SIGTERM running sessions first, and surface `rm` failures as a flash message [633f5bf]
- [x] Mark Devin rows with a cloud glyph in the left margin instead of relying on column position alone [2c2fca5]
- [x] Show `blocked` on a Devin row when the session is waiting on an `ask_user_question` answer - read once per reload from `sessions.db` (`message_nodes`: newest node is an assistant message with that tool call); live sessions otherwise stay `open`. `is_zombie` covers both [uncommitted]

Attach supervisor (`scripts/cb-agents-attach.py`)
- [x] Support Devin sessions under the attach supervisor - `DevinGate` probes with `Ctrl-L` and reads the idle-prompt placeholder to decide between quitting Devin (`Ctrl-D`) or forwarding the arrow, since Devin's TUI gives no output signal for a left-arrow bounce [dc8b783]
- [x] Host Devin sessions in tmux so a mid-turn left-arrow detaches (session keeps running) instead of aborting the turn [962aee6]
- [x] Add `scripts/cb-agents-tmux.conf` to keep the hosting tmux session invisible (no status bar, no prefix) and detachable [fead895]

CLI (`./cb agents-cli`, `scripts/cb-agents-helper.py`)
- [x] Handle Devin sessions in every subcommand - `list`, `tag`, `archive`, `restore`, `prompts`, `rename`, `zombies`, `pins`, `doctor`. Devin rows merge in from a single cwd-scoped `devin list` per command, partial session ids resolve like job ids, and rename/archive share the sidecar writer with the dashboard [6ea70df]
- [x] Devin sidecar records carry their `cwd` so `doctor` doesn't flag sessions started in another directory as stale [6ea70df]
- [x] Treat a live Devin lock as the analogue of Claude's "working" state so one definition of "zombie" covers the CLI and the dashboard's `z` view [6ea70df]

Background jobs (`./cb bg`, `scripts/cb-bg`)
- [x] `./cb bg --devin CAT "name" prompt` launches a detached `devin -p` session; it registers a real session and holds a lock, so the dashboard and agents-cli pick it up with no new tracking [e356c73]
- [x] Record `[CAT] name` through the helper's rename at launch, since Devin titles sessions with the raw prompt text [e356c73]
- [x] Reject flag tokens that appear after the positionals (previously folded silently into the prompt - with `--devin` that would have launched and billed a Claude job instead) [e356c73]

Tests (`tests/cb-agents/`)
- [x] Unit tests for Devin session support in the dashboard (`test_dash_devin.py`, wired into `unit.test.ts`) [45e93df]
- [x] Update Devin launch/resume command tests for subshell wrapping [48d3af0]
- [x] Scripted fake Devin CLI (`fake-devin.py`) for supervisor tests [298a958]
- [x] `DevinGate` and attach-supervisor coverage (`test_attach_gate.py`, `integration_attach.py`) [dc8b783, 32eac31]
- [x] CLI Devin coverage across all subcommands (`test_cli_devin.py`) [6ea70df]
- [x] `cb bg --devin` and trailing-flag rejection tests [e356c73]
- [x] Devin `rm` force / SIGTERM / failure-reporting tests [633f5bf]
- [x] tmux-hosted Devin detach/adopt and gate behaviour tests [b76c251]

## Also on this branch (not Devin-specific)

- [x] `Ctrl-Y` copies the whole prompt to the clipboard and mouse reporting is disabled while the job prompt editor is open so terminal drag-select works [c249155]
- [x] Unicode paste/typing in the prompt editor - reassemble UTF-8 bytes from curses and lay out text by display width so wide chars wrap and move the cursor correctly [2c2fca5]
- [x] Require bash >= 4 in `scripts/standup.sh` and dedupe the Slack day-window / blocker-query logic [7fd96fe]
- [x] Record the psw test sandbox `TMPDIR` investigation and fix (`docs/investigations/psw-test-sandbox-tmpdir-2026-09-28.md`) [72d2745]

## TODO

Job groups (`./cb agents` dashboard) - user-defined groups of related jobs, Claude or Devin,
shown as accordions like chains. Stored in `groups.json` next to `pins.json` / `current.json`.

- [ ] Group storage and rendering - `groups.json` (`{id, name, created, jobs}`) read/written through `cb-agents-helper.py`; members fold under a selectable group header row in every grouping mode and the `--render`/`--render-json` surfaces; expansion state persisted in `aiw-dash-prefs.json` like chains
- [ ] `G` creates a new group from the selected jobs (or the job under the cursor), prompting for a name; the group opens expanded with the cursor on its header
- [ ] `Ctrl-G` adds the selected jobs to an existing group via a picker: fuzzy search narrows the list, groups sort by creation date (newest first) and `Tab` switches to sorting by name
- [ ] Group management - `Ctrl-R` on a header renames the group, `x` on a header dissolves it (jobs are kept), `Ctrl-G` on a member offers "remove from group"; `?` help and footer updated
