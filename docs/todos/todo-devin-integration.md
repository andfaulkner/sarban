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
- [x] Fix the Devin glyph's wcwidth drift with a `display_width` helper [789776d]
- [x] Show `blocked` on a Devin row when the session is waiting on an `ask_user_question` answer - read once per reload from `sessions.db` (`message_nodes`: newest node is an assistant message with that tool call); live sessions otherwise stay `open`. `is_zombie` covers both. Same commit switches the chain-link glyph to bare U+26D3 (no VS16) since terminals draw VS16 as 2 cells while libc wcwidth reports 1 [e0c58b2]
- [x] Dashboard `Ctrl-N` and `./cb bg --devin` launch Devin in bypass mode by default (`--permission-mode dangerous`); override via `CB_AGENTS_DEVIN_ARGS`. CLAUDE.md `bg` row documents it [de25f93, c4591d3]
- [x] Per-tag icon column with an emoji picker in settings [3880980]; icons restricted to wide-class glyphs so the cursor doesn't drift [b7beb74]
- [x] Esc/q from a settings sub-screen (tag colours, tag icons, columns) lands back on the settings menu instead of the dashboard [1295292]
- [x] Fix `Ctrl-N` Devin launches dying on creation: the hand-off command carries the wrapped (multi-line) prompt, but the `cb-agents` wrapper loop reads only line 1 of the resume file, so bash hit an unterminated quote and relaunched the dashboard. `_shell_quote` now emits bash `$'…'` for strings with newlines or control characters, keeping the command on one line; covered by `test_dash_devin.py` (single-line command, round trip through bash eval) and a `unit.test.ts` test that drives the real wrapper loop
- [x] Fix `K` stop and `x` delete on Devin rows doing nothing useful: the session lock names the `devin acp` *backend*, so SIGTERM to it left the `devin` frontend alive ("Agent connection lost") plus its attach supervisor and tmux session; `devin rm --force` then raced the dying backend ("already open in another process") and, when it did win, the surviving frontend re-saved the row on exit. `stop_devin_session` (helper) now SIGTERMs the frontend (parent of the lock pid when it is a `devin` binary - takes the backend down with it in ~250 ms), waits for the lock pid to go, and falls back to SIGTERM/SIGKILL on the lock holder for orphaned backends; delete runs `rm` only once the lock is free and removes the stale `.lock`; both flash the ids that would not stop. `TestStopDevinSession` / `TestPsParent` cover the helper, stop/delete tests use the new seam [bac089d, a9b4be2, 992f90f]
- [x] Fix `K` stop / `x` delete on Devin rows reporting "No running jobs selected" / running `devin rm --force` on a live session: `_make_job_row` dropped the `pid` that `enrich_job` set, so every built row (incl. zombie view and group members) reached the actions with `pid=None`; the row builder now carries it and `TestEnrich` / `TestDevinStop` build rows through the real path

Attach supervisor (`scripts/cb-agents-attach.py`)
- [x] Support Devin sessions under the attach supervisor - `DevinGate` probes with `Ctrl-L` and reads the idle-prompt placeholder to decide between quitting Devin (`Ctrl-D`) or forwarding the arrow, since Devin's TUI gives no output signal for a left-arrow bounce [dc8b783]
- [x] Host Devin sessions in tmux so a mid-turn left-arrow detaches (session keeps running) instead of aborting the turn [962aee6]
- [x] Fix left-arrow with text in the prompt wiping the Devin conversation: the `Ctrl-L` probe makes Devin clear the whole screen (`ESC[1;1H ESC[J`, devin 3000.11.3) and repaint only its input box, so the released redraw erased everything above the prompt. `DevinGate` now reads the pane with `tmux capture-pane` on a left arrow and decides from the last `❭` line (idle placeholder → quit, busy placeholder → detach, text → forward the arrow); the probe is only the fallback when the pane cannot be read [197fb6e, 03fff2f, ccd1019]
- [x] Add `scripts/cb-agents-tmux.conf` to keep the hosting tmux session invisible (no status bar, no prefix) and detachable [fead895]
- [x] Mouse wheel in a Devin session scrolls the pane history instead of recalling prompt history: the tmux conf turns `mouse on` (wheel-up enters copy-mode over the 50000-line history, wheel-down past the bottom leaves it) and unbinds tmux's right-click menus, middle-click paste and status-line clicks so tmux stays invisible
- [x] In a shared Devin session (two tabs on the same `devin-<id>`), left-arrow detaches only the pressing tmux client instead of the whole session [3681c62]; a root-table `←` binding records the presser in `@cb_last_client` before forwarding, with the focus / most-recent-activity guess as fallback [1953d4c]
- [x] Two-line Devin tmux status bar showing model, ACU and context usage - `scripts/cb-agents-devin-statusline.py` mirrors `~/.claude/statusline.sh` off `sessions.db`, never raises, degrades to a minimal line [9b9e3a3]; sidekick model entries are ignored when picking the label [e563415]

CLI (`./cb agents-cli`, `scripts/cb-agents-helper.py`)
- [x] Handle Devin sessions in every subcommand - `list`, `tag`, `archive`, `restore`, `prompts`, `rename`, `zombies`, `pins`, `doctor`. Devin rows merge in from a single cwd-scoped `devin list` per command, partial session ids resolve like job ids, and rename/archive share the sidecar writer with the dashboard [6ea70df]
- [x] Devin sidecar records carry their `cwd` so `doctor` doesn't flag sessions started in another directory as stale [6ea70df]
- [x] Treat a live Devin lock as the analogue of Claude's "working" state so one definition of "zombie" covers the CLI and the dashboard's `z` view [6ea70df]

Background jobs (`./cb bg`, `scripts/cb-bg`)
- [x] `./cb bg --devin CAT "name" prompt` launches a detached `devin -p` session; it registers a real session and holds a lock, so the dashboard and agents-cli pick it up with no new tracking [e356c73]
- [x] Record `[CAT] name` through the helper's rename at launch, since Devin titles sessions with the raw prompt text [e356c73]
- [x] Reject flag tokens that appear after the positionals (previously folded silently into the prompt - with `--devin` that would have launched and billed a Claude job instead) [e356c73]

Chains (`./cb chain`, `scripts/claude-chain`)
- [x] Devin backend: `backend:` / `devin_model:` metadata (chain or step) and `--devin` / `--backend` flags run steps as detached `devin -p` sessions, renamed to the chain step name so the dashboard clusters them
- [x] `devin-sessions` / `devin-state` helper subcommands drive launch capture, ask-question blocking, greeted-instead-of-started failure and ACU reporting
- [x] Dry-run output, summary notes (session id, ACU) and tests with a fake `devin -p` (`tests/claude-chain/fake-devin-p.py`)

Tests (`tests/cb-agents/`)
- [x] Unit tests for Devin session support in the dashboard (`test_dash_devin.py`, wired into `unit.test.ts`) [45e93df]
- [x] Update Devin launch/resume command tests for subshell wrapping [48d3af0]
- [x] Scripted fake Devin CLI (`fake-devin.py`) for supervisor tests [298a958]
- [x] `DevinGate` and attach-supervisor coverage (`test_attach_gate.py`, `integration_attach.py`) [dc8b783, 32eac31]
- [x] CLI Devin coverage across all subcommands (`test_cli_devin.py`) [6ea70df]
- [x] `cb bg --devin` and trailing-flag rejection tests [e356c73]
- [x] Devin `rm` force / SIGTERM / failure-reporting tests [633f5bf]
- [x] tmux-hosted Devin detach/adopt and gate behaviour tests [b76c251]
- [x] `blocked` (waiting on `ask_user_question`) detection tests (`test_dash_devin_input.py`) [e0c58b2]; `test_dash_devin` mock updated for the `_devin_sessions` tuple return [b88b0a6]
- [x] Bypass-mode default launch argv tests for the dashboard and `cb bg --devin` [de25f93]
- [x] Devin prompt delivered as a `## Task` block + sessions that greet instead of starting show `blocked` (prompt overlooked between rules and the 159K-char skills block)
- [x] Shared-session detach tests - presser selection and `@cb_last_client` fallback (`test_attach_gate.py`) [3681c62, 1953d4c]
- [x] Devin tmux statusline unit tests (`test_devin_statusline.py`) [16a0e35]

## Also on this branch (not Devin-specific)

- [x] `Ctrl-Y` copies the whole prompt to the clipboard and mouse reporting is disabled while the job prompt editor is open so terminal drag-select works [c249155]
- [x] Unicode paste/typing in the prompt editor - reassemble UTF-8 bytes from curses and lay out text by display width so wide chars wrap and move the cursor correctly [2c2fca5]
- [x] Require bash >= 4 in `scripts/standup.sh` and dedupe the Slack day-window / blocker-query logic [7fd96fe]
- [x] Record the psw test sandbox `TMPDIR` investigation and fix (`docs/investigations/psw-test-sandbox-tmpdir-2026-09-28.md`) [72d2745]
- [x] Settings sub-screen navigation tests (`test_dash_settings.py`) [1295292]; tag icon column / wide-glyph picker tests in `unit.test.ts` [3880980, b7beb74]

Job groups (`./cb agents` dashboard) - user-defined groups of related jobs, Claude or Devin,
shown as accordions like chains. Stored in `groups.json` next to `pins.json` / `current.json`.

- [x] Group storage and rendering - `groups.json` (`{id, name, created, jobs}`) read/written/created through `read_groups` / `write_groups` / `new_group` in `cb-agents-helper.py` (corrupt or malformed entries dropped); members fold under a selectable group header row in chain, none and every grouped mode plus the plain / curses render surfaces [e2bd0de, 6d5dc95, cfc08b9, 718ba1e]
- [x] Expand/collapse on group header rows like chain headers, with expansion state persisted in `aiw-dash-prefs.json` (`expanded_groups`, pruned to live group ids) and class-level defaults so rendering works without per-instance setup [eab1350, 718ba1e, f86e583]
- [x] Job-group tests - folding, storage, dashboard plumbing and `_toggle_group` (`test_dash_groups.py`, `unit.test.ts`) [db7935f, 95eb8f8, f86e583]
- [x] `G` creates a new group from the selected jobs (or the job under the cursor), prompting for a name; membership is exclusive (jobs leave their old group, emptied groups are dropped), duplicate names are refused, and the group opens expanded with the cursor on its header [88ebd06, 60e045f]
- [x] `Ctrl-G` adds the selected jobs to an existing group via a full-screen picker: fuzzy search (`filter_sort_groups`) narrows the list, groups sort by creation date (newest first) and `Tab` switches to sorting by name; a `✕` entry removes the jobs from their current group. Member ids are stored in on-screen order (`_ordered_ids`) [ff50e69, b208d19, 4adcde6]
- [x] Group management - `Ctrl-R` on a header renames the group, `x` on a header dissolves it (jobs are kept; `x` with a selection still deletes), `t`/`p`/`c`/`+`/`-` on a header act on the whole group all-or-nothing instead of per member, deleted jobs are pruned from `groups.json`; `?` help, footer and `./cb help` updated [7a51b12, 9828904, ecc041d]
- [x] Devin sessions no longer get a default `[DEVIN]` category; `job_category` only returns the sidecar category or an auto-detected one, same as Claude jobs
- [x] Settings › General › "Open new jobs" (`open_new_jobs` dash pref, default off): new jobs from `n` / `Ctrl-N` / `d` (and the Jira / PRs tab launches) stay in the table with the new job selected; when on, the new job is opened straight away. Devin sessions launched from the dashboard start detached in tmux via `cb-agents-attach.py --devin-tmux --detached` and the table polls `sessions.db` to select the new session; Claude jobs open after launch only when the setting is on
- [x] Jobs tab hotkeys swapped: `n` now starts a new Devin session and `Ctrl-N` a new Claude background job (group-header actions menu, footer and help overlay updated); Jira tab (`n` implement) and PRs tab unchanged
- [x] Jobs tab: `Ctrl-N` now also starts a Devin session (same as `n`); the new chord `Ctrl-Alt-N` starts the Claude background job (ESC+Ctrl-N, CSI-u `[110;7u` and modifyOtherKeys `[27;7;110~` all decode via `Dashboard.decode_ctrl_alt_key`); Jira tab gains `Ctrl-Alt-N` = Claude implement; menu, footer and help updated

## TODO

