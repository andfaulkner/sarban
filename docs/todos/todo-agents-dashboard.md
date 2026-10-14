# cb agents dashboard TODO

Tracking remaining work and polish for the `./cb agents` interactive TUI dashboard (`scripts/cb-agents-dash.py` and `scripts/cb-agents`) and the agent tooling around it (`./cb agents-cli`, `./cb bg`, the attach supervisor). The Devin integration work has its own section below, ahead of the status logs.

## Done this session

- [x] Return from a job with that job selected in the dashboard (--select passback via resume file)
- [x] `x` hotkey to delete jobs (stops first if running, then `claude rm`; confirmation required)
- [x] `K` (shift-k) hotkey to stop running jobs (`claude stop`; confirmation required)
- [x] `r` hotkey to rename jobs inline, prepopulated with current name
- [x] Remove standalone unpin hotkey (`u`) - pin toggle (`p`) already handles unpinning
- [x] `c` hotkey for "current task" superpin - sorts above pinned jobs, 🔥 icon
- [x] Solid line separators between current/pinned/regular tiers
- [x] Category, date and state grouping headers fold like the date ones did (click or `E`); folded sections remembered in the `collapsed_sections` pref (legacy `collapsed_date_groups` migrates)

## TODO
UI
- [x] List memory usage for each job, the way `./cb agents-cli zombies` does
- [x] Sort by Mem column (click header or cycle with `s`/Tab) - highest RSS first, jobs with no worker sort to bottom

Settings
- [x] `S` hotkey opens a settings menu. First item: "Customize tag colours" - lists all tags from agent-categories.txt, arrow-key navigable; Enter on a tag shows a horizontal colour picker (arrow keys or number keys to pick, Enter to confirm). Persisted to `~/.claude/aiw-tag-colors.json`, synced to both curses and ANSI surfaces.
- [x] Per-tag icon column with an emoji picker in settings [3880980]; icons restricted to wide-class glyphs so the cursor doesn't drift [b7beb74]
- [x] Esc/q from a settings sub-screen (tag colours, tag icons, columns) lands back on the settings menu instead of the dashboard [1295292]
- [x] Settings sub-screen navigation tests (`test_dash_settings.py`) [1295292]; tag icon column / wide-glyph picker tests in `unit.test.ts` [3880980, b7beb74]
- [x] Settings › PRs › "Slack review channels": checklist of the Slack channels you are in (`users.conversations`), filter-as-you-type, `+` adds a name/ID by hand; saved as the `review_channels` dash pref, which overrides `CB_AGENTS_REVIEW_CHANNELS` once set
- [x] Settings (`S`) is fuzzy-searchable: typing filters rows across every section into a flat list with a `Section ›` breadcrumb, Enter runs the row and keeps the filter, Esc clears the filter first and leaves on the second press [58e5937, ab1965b, 756d0c3, 52198f5]
- [x] Settings › Jira › "Credentials": prompts for `JIRA_EMAIL` then `JIRA_API_TOKEN` (masked input, Ctrl-Y copy disabled for secrets, blank token keeps the current one), saves both into the workspace `.env` via `write_env_values` / `save_jira_credentials`, rebuilds the Jira client and starts a full sync; warns when the vars are also exported in the shell. Enter on the Jira tab's "Set JIRA_EMAIL / JIRA_API_TOKEN" placeholder runs the same flow instead of launching a job with that text as the prompt [f79499a, cb78ffd]
- [x] The credentials prompt opens the Atlassian API-tokens page for you between the email and token questions: `open_in_logged_in_chrome` runs an AppleScript that adds the tab to the first Chrome window already showing an `atlassian.net` / `atlassian.com` tab (that profile is the logged-in one) and raises it, falling back to `open -a "Google Chrome"`, then the system browser; the flash says which happened. Non-macOS goes straight to the system browser [37c5fcf, 216f5e1]
- [x] Settings picker paging: PgUp / PgDn move by the visible window (section headers counted via `item_rows`), Shift-↑/↓ by 5, Home / End to the ends; `decode_csi_arrow` is consulted so the modified-arrow CSI forms work there too [8372f07, c25257f]

Models and effort
- [x] Title row shows the current Claude Code model and effort level and the Devin model. Claude model / effort are read from Claude Code's settings files (project-local › project › user; `modelSettings[<model>].effortLevel` beats `effortLevel`), cached 5 s; the Devin model is the `devin_model` dash pref, falling back to `DEVIN_MODEL`, shown as `not set` (still clickable) when neither exists [af306f6, af4e5fb, 0b2d558, f323fd4]
- [x] Clicking a model / effort item opens a fuzzy-searchable picker (`_model_picker`, custom names can be typed); the Claude model and effort write to `~/.claude/settings.json`, the Devin model to the dash pref [8e1fb81, 86c24e0, 447ea75, aee7f5d]
- [x] Settings › Model section: "Claude Code model", "Claude Code effort level" and "Devin model" rows showing their current values and opening the same pickers [34dc953, 31496be, f455f5c, 2b4d0ff]
- [x] `Ctrl-O` in any multiline prompt editor (new job, duplicate, queue edit; raw byte and CSI-u form) opens a one-time model + effort override modal for that launch. The pick is shown in the editor label, passed as `--model` / `--effort` to Claude jobs and as `DEVIN_MODEL` to Devin sessions, stored on queue entries (`model`, `effort`) and honoured by the queue watcher; defaults are untouched [198b5f7, f5e7d66, 3ea1c86, ad395cf, b6822bb, 1b00cf9, bb5305c, 522e97f, 76c556f, 2118558]
- [x] Claude picker lists Opus 4.6, Opus 4.6 [1m], Opus 5.5, Sonnet 5.5, Haiku 5.5 and Fable 5.1 in one `Family X.Y` format [c34b910, b46822e]
- [x] Devin picker lists the `devin models list` families with per-family colours and Fusion first; choosing Fusion runs a three-step sub-picker (lead model → effort / speed → sidekick) that yields a `fusion-<primary>-<effort>-sidekick-<model>` slug, with short human-readable labels and Sonnet 5.5 Medium at the top [e1adee7, 24f3d97, 6092ac6, 9a0adaa, 519d89e, a2fb267, aec6822]
- [x] `model_display_name` shows readable names on the models row and in the Devin statusline: looks the id up in `CLAUDE_MODELS` / `DEVIN_MODELS` first (cached), renders Fusion slugs as `Fusion (<lead> <effort> + <sidekick>)` via `_fusion_part_name` (sidekick slugs matched before primary prefixes so `claude-sonnet-5-5` is not read as a primary), and only then falls back to stripping `claude-` [7d449fd, 195473e]

Top bar
- [x] Sort / group / auto options moved from the title row to the tabs row, freeing the title row for RAM and model info [f323fd4]; title-row and tabs-row click targets (top bar items, group label, Jira sort) re-routed after the move, and clicks on those rows no longer fall through to the Jira board body [a8b1af3, 419d4b8, 0e440cb, 8467266, 804d002]
- [x] Top bar items are keyboard-reachable: ↑ from the first job row focuses the first item, ←/→ move between items, Enter opens that item's picker, Esc / ↓ / `q` return to the table; click handling and the focus list share one `_topbar_items` tuple [69e1019, de7b8d6, 5a60ea7, 58b4f53, 2b06ffd, c41b78d]
- [x] Model info (Claude model / effort / rate limits, Devin model) moved from the title row to its own row directly under it (`MODELS_Y = 1`); tabs, message, header, separator and job rows each shift down one line; top-bar clicks are routed by `MODELS_Y` on every tab, title-row clicks are inert
- [x] Tabs drawn as boxed three-row tabs (`TABS_TOP_Y` / `TABS_Y` / `TABS_BASE_Y` = 0 / 1 / 2) so they are an easier click target: the active tab's base opens into the rule (`╯   ╰`), inactive tabs sit on it (`┴──┴`), the job counts and system RAM moved from the title row onto the base rule and the title itself sits in the tab row; `MODELS_Y` moves to 3 and everything below shifts. Clicks anywhere in the three tab rows switch tabs; rows above `MSG_Y` never reach the table [87a7e01, c72f0c3, 37529af, e2a815b, b655e08, 5102775, 992790b]
- [x] The models row (Claude model / effort / rate limits, Devin model) is drawn only on the Jobs tab; on PRs and Jira `_topbar_items` is empty so the pickers cannot be opened by click or ↑ where they do not apply [9aa0989, 5beb7f8]
- [x] Jobs tab: the `sort:` / `group:` labels left the tabs row for two small boxes (`VIEW_TOP_Y` / `VIEW_Y` = 5 / 6) whose bases merge into a new rule at `TABLE_TOP_Y` = 7 that marks the top of the table (`HEADER_Y` / `SEP_Y` / `ROWS_Y` = 8 / 9 / 10). ↑ from the first job row focuses the boxes (`_view_focus`; ←/→ switch, Enter opens the picker and keeps the focus, ↑ again reaches the models row, ↓ / Esc / `q` return to the table), a click on a box opens its picker too, and `b` still opens the group picker. Sort got its own picker modal (`_action_pick_sort_mode`, number hotkeys, `SORT_MODE_DESCRIPTIONS`, `group` listed only while the Group column is shown) mirroring the group one; `_set_sort_mode` is shared with header clicks. Only the Jobs tab pays for the three extra rows: `TableLayout` (`JOBS_LAYOUT` vs `PLAIN_LAYOUT = (5, 6, 7)`) is picked by `_layout()`, so PRs, Jira and the zombie view keep their old positions [9fe47fe, 2796435, ff23012, e05e82b, ebcba5c]

Hotkeys
- [x] `?` hotkey shows all keyboard shortcuts in a full-screen overlay (any key dismisses)
- [x] Rename hotkey should be ctrl-r, not `r` - frees up `r` for other uses
- [x] State column reflects live activity (working / idle / stale) and Age is time since last output; `z` lists idle / blocked / stale workers
- [x] Shift-+ should upgrade job from standard to pinned, and from pinned to current (i.e. the 3 levels of importance of jobs). Shift-- (shift-minus button) should do the opposite.
- [x] ctrl-c should kill the `./cb agents` process cleanly instead of being swallowed
- [x] Remove the tag hotkey (`t`) from the dashboard
- [x] Make the t key pin a job (p should also do this)
- [x] The `z` "zombie" hotkey opens a navigable zombie sub-view (select, K=stop, x=delete; Esc/z/q back) instead of bulk-removing
- [x] Get rid of "ctrl-A" hotkey for select all (it doesn't work and has no use)
- [x] Remove navigation with j and k keys
- [x] `r` hotkey refreshes the list - re-reads jobs, pins and the sidecar from disk, keeps the cursor on the same row, flashes the new job count. Works in the zombie view too.
- [x] The list auto-refreshes every 30s - the idle tick polls the jobs dir, so jobs that start, change state or finish show up without pressing `r`. Silent (keeps the cursor, never stomps a flash message), paused while a search is being typed, and shown as `auto:30s` on the title row. `CB_AGENTS_REFRESH_SECS` changes the interval, 0 turns it off. Works in the zombie view too.
- [x] Ctrl-D / Ctrl-U (and Shift+↓ / Shift+↑) jump the cursor `JUMP_ROWS` jobs down / up - vim/less/fzf convention, counts jobs rather than raw rows so group headers don't shorten the jump. Works in the zombie view too. Was 10, halved to 5 so the jump stays within one screenful on short terminals; help text reads the constant so it can't drift [c72f0c3, 53699b9]
- [x] Shift-↑ / Shift-↓ in the job list jump `JUMP_ROWS` rows like Ctrl-U / Ctrl-D (previously only the modified-arrow CSI forms did) [b186468]
- [x] Shared `menu_nav(ch, sel, count, page, vi=False)` handles ↑/↓, Shift-↑/↓ (`JUMP_ROWS`), PgUp/PgDn (a page), Home/End and optional j/k for every vertical menu, picker and viewer - destination / log / status / process views, the group, effort, model, tag and colour pickers, the Jira columns picker and the remaining list pickers - replacing hand-rolled branches; `[5~` / `[6~` decode to PgUp / PgDn and `decode_escape_key` tries `decode_csi_key` → `decode_csi_arrow` → `decode_bare_key` in one place (`_escape_key` returns 27 for a lone Esc, the keycode, or -1 to ignore). Help overlay: "Shift+↓/↑, PgUp/PgDn and Home/End also work in every menu, picker and viewer" [3c9d123, 9403777, 27331cc, 66b967b, b4d7b7a, f903ce2, 80a43db, a41b563, 3e02657, 54c738d]
- [x] Zombie view: an Esc-prefixed sequence that decodes to nothing is ignored instead of being treated as a bare Esc and closing the view [54c738d]
- [x] Bare cursor keys decode in the dashboard and both prompt editors: under the kitty keyboard protocol (flag 1, pushed by the editor) and on DECCKM-off terminals arrows arrive as normal-mode `CSI A-D` / SS3 `O A-D`, plus `[H`/`[F`/`[1~`/`[4~`/`[7~`/`[8~` (Home/End) and `[3~` (Delete), none of which terminfo maps, so ←/→/↑/↓ were dead in the editor. `_BARE_KEY_SEQS` / `Dashboard.decode_bare_key` is the last decoder tried [b1232eb, fbcc274, e1ba242, b40e386]
- [x] `q` and a bare Esc ask "Quit the dashboard?" before leaving instead of closing at once (Esc first drops top-bar focus or a Jira selection); Ctrl-C goes through the same `_confirm_quit` prompt. Same `_confirm_quit` on the Jobs and Jira tabs [6a1c24d, 064d7f0, 92bf964, cb178c4, ccea55a, 06ed7f3]
- [x] Every fuzzy picker (`_fuzzy_pick`: model pickers, Ctrl-G group picker, `.` actions menu) takes Shift-↓ / Ctrl-D and Shift-↑ / Ctrl-U (±`JUMP_ROWS`, 10 at the time, 5 since c72f0c3), PgDn / PgUp (a page) and Home / End [509c60b]

New jobs
- [x] Fix pasting multi-line text into the "new job" prompt submitting the job - bracketed paste mode (ESC[200~/201~) now drains the full paste as a block; in the editor it's inserted as text (CRs become newlines), on the main dashboard it's discarded with a flash message
- [x] Fix Shift-Enter in new job prompt submitting instead of inserting a newline - curses CR->LF translation made Enter and iTerm2's Shift-Enter (bare LF) the same byte; editor now runs with nonl() so LF = newline, CR = submit. `CB_AGENTS_KEYLOG=<file>` logs editor key bytes for future key-encoding debugging
- [x] `n` (new job) command shouldn't require a tag - category should be fully optional, not a required first step
- [x] On creating a new job, highlight it immediately when you've submitted it
- [x] Settings › General › "Open new jobs" (`open_new_jobs` dash pref, default off): new jobs from `n` / `Ctrl-N` / `d` (and the Jira / PRs tab launches) stay in the table with the new job selected; when on, the new job is opened straight away. Devin sessions launched from the dashboard start detached in tmux via `cb-agents-attach.py --devin-tmux --detached` and the table polls `sessions.db` to select the new session; Claude jobs open after launch only when the setting is on
- [x] Jobs tab hotkeys swapped: `n` now starts a new Devin session and `Ctrl-N` a new Claude background job (group-header actions menu, footer and help overlay updated); Jira tab (`n` implement) and PRs tab unchanged
- [x] Jobs tab: `Ctrl-N` now also starts a Devin session (same as `n`); the new chord `Ctrl-Alt-N` starts the Claude background job (ESC+Ctrl-N, CSI-u `[110;7u` and modifyOtherKeys `[27;7;110~` all decode via `Dashboard.decode_ctrl_alt_key`); Jira tab gains `Ctrl-Alt-N` = Claude implement; menu, footer and help updated
- [x] New jobs show a highlighted `starting` placeholder row the instant the prompt is submitted (Devin `n`/Ctrl-N and Claude Ctrl-Alt-N), swapped in place for the real row once it exists - Devin sessions are polled every 0.3s (was 1s + a full reload, ~3s before the row appeared), several launches can be in flight at once (one `_pending_launches` entry each, resolved oldest-first, ignoring sessions that predate the launch), and the landed session is seeded as `working` so it never lands in a collapsed `state:open` section where the cursor would miss it. Placeholder rows can't be opened, selected or acted on until they resolve.
- [x] `N` starts a Claude background job (Ctrl-Alt-N stays as an alias). Ctrl-Alt-N was the only way, and macOS terminals send it as plain Ctrl-N (Devin) unless Option is set to Esc+, so Claude jobs couldn't be started. The `.` Actions menu on job rows now lists New Devin session / New Claude job too.
- [x] When creating a new job, alt-delete should delete entire words.
- [x] When creating a new job, command-left should go to the start, command-right should go to the end
- [x] When creating a new job, Shift-Enter inserts a newline (CSI u, xterm and ESC CR encodings); Ctrl-N and Alt-Enter remain as fallbacks
- [x] When creating a new job, Shift-Backspace (arrives as ESC[27;2;127~ or ESC[127;2u) acts as plain backspace instead of showing "Unrecognised key"
- [x] When creating a new job, wrap the text when it passes the right side of the screen.
- [x] When creating a new job, add skill autocompletion if what you type starts with `/`
- [x] Strip `[TAG]` prefixes from the prompt sent to Claude but keep them in the job name - e.g. `[E2E] Review this PR: link` becomes prompt `Review this PR: link` with job name `[E2E] Review this PR: link`
- [x] `Ctrl-Y` copies the whole prompt to the clipboard and mouse reporting is disabled while the job prompt editor is open so terminal drag-select works [c249155]
- [x] Unicode paste/typing in the prompt editor - reassemble UTF-8 bytes from curses and lay out text by display width so wide chars wrap and move the cursor correctly [2c2fca5]
- [x] Shift-Enter stopped inserting a newline in iTerm2 ≥ 3.5 (it only tells Shift-Enter from Enter under the kitty keyboard protocol): the editor pushes kitty keys flag 1 (`CSI > 1 u`) while open, pops it around sub-pickers and on exit, and accepts `CSI 13;2u` next to the legacy encodings; Alt-only chords (`[98;3u`, modifyOtherKeys) decode via `decode_alt_key` so ⌥←/⌥→ and ⌥-Backspace keep working, and kitty lone-Esc / CSI-u keys are handled before vim / editor dispatch so Ctrl- and Shift-Space work too. Tests: `test_dash_editor_keys.py` [1e973b6, 28e44a0, 5a6e463, 4660164, 2dddece]

Notifications
- [x] Notification click opens a new TAB in the current iTerm2 window (via notification-open-job.sh + the ~/.local/bin/claude wrapper), and closes the throwaway window Claude Code opens

Performance
- [x] Speed up return to the `./cb agents` dashboard
- [x] Fix backspace/delete/character input lag (up to 2s) [AttachGate quiet_max_bytes too low and hold_cap_s too high]
- [x] Fix left arrow input lag (up to 2s)

Staging tooling (chrome-api / create-pbl)
- [x] Fix `./cb create-pbl` failing with "No tab found" when Chrome has multiple profiles - AppleScript only sees one profile's windows; added JXA fallback that sees the other
- [x] Diagnostic error messages when tab not found - detects SSO redirect, missing Automation permissions, or lists which domains are visible
- [x] Suppress noisy AppleScript stderr on fallback (`stdio: "pipe"`)
- [x] Print `PBL URL:` line at the bottom of `create-pbl` output

Chain
- [x] Fix `./cb chain` steps hanging at "working" after completion - detect output via state.json instead of relying on CLI state field
- [x] Change the `[C]` to `⛓️[C]⛓️` for chains. Put `⛓️` in the Category column for chain items
- [x] Collapse chains into foldable accordions in the dashboard. Each step in the chain should go under the accordion. The top of the accordion should contain the name before the step count e.g.
- [x] Have hotkey to expand and contract chains. Make it clear when chains are contracteds
- [x] Add ✅ emoji to the right of the ⛓️ icon in the chain header for chains that are complete
- [x] Ensure chains can only be pinned or sent to the topmost area together - no hoising chained jobs one at a time
- [x] When a chain is open, left arrow should collapse it (but left arrow shouldn't expand a chain)
- [x] Change Category column for chains to contain `⛓️⛓️⛓️⛓️⛓️`
- [x] For chain header rows, keep `⛓️` as the icon. Only use `⛓️⛓️⛓️⛓️⛓️` for chain jobs
- [x] Persist chain expansion state in the dashboard between each open and
      close of `./cb agents`
- [x] When a new job starts that matches an existing chain, it nests under that chain's header straight away - including when the chain is pinned or hoisted to the top with `c`, where the new step inherits the chain's tier. Chains can't split across sections.
- [x] Add ability to rename entire chains (ctrl-r works when chain header is highlighted)

Job groups
User-defined groups of related jobs, Claude or Devin, shown as accordions like chains. Stored in `groups.json` next to `pins.json` / `current.json`.
- [x] Group storage and rendering - `groups.json` (`{id, name, created, jobs}`) read/written/created through `read_groups` / `write_groups` / `new_group` in `cb-agents-helper.py` (corrupt or malformed entries dropped); members fold under a selectable group header row in chain, none and every grouped mode plus the plain / curses render surfaces [e2bd0de, 6d5dc95, cfc08b9, 718ba1e]
- [x] Expand/collapse on group header rows like chain headers, with expansion state persisted in `aiw-dash-prefs.json` (`expanded_groups`, pruned to live group ids) and class-level defaults so rendering works without per-instance setup [eab1350, 718ba1e, f86e583]
- [x] Job-group tests - folding, storage, dashboard plumbing and `_toggle_group` (`test_dash_groups.py`, `unit.test.ts`) [db7935f, 95eb8f8, f86e583]
- [x] `G` creates a new group from the selected jobs (or the job under the cursor), prompting for a name; membership is exclusive (jobs leave their old group, emptied groups are dropped), duplicate names are refused, and the group opens expanded with the cursor on its header [88ebd06, 60e045f]
- [x] `Ctrl-G` adds the selected jobs to an existing group via a full-screen picker: fuzzy search (`filter_sort_groups`) narrows the list, groups sort by creation date (newest first) and `Tab` switches to sorting by name; a `✕` entry removes the jobs from their current group. Member ids are stored in on-screen order (`_ordered_ids`) [ff50e69, b208d19, 4adcde6]
- [x] Group management - `Ctrl-R` on a header renames the group, `x` on a header dissolves it (jobs are kept; `x` with a selection still deletes), `t`/`p`/`c`/`+`/`-` on a header act on the whole group all-or-nothing instead of per member, deleted jobs are pruned from `groups.json`; `?` help, footer and `./cb help` updated [7a51b12, 9828904, ecc041d]

Memory screen
- [x] In the memory screen (accessed with `m`) allow expanding `(# more)` [e.g. `(7 more)`] when it's selected (press enter or right arrow)
- [x] Mouse wheel should allow navigation in memory screen
- [x] Allow displaying up to 30 items, but require scrolling downward below the 20th item
- [x] Allow process killing with a hotkey (same hotkeys as delete and kill in main dashboard screen) - but confirm first

More
- [x] Make it possible to copy dashboard items
- [x] Allow pressing escape from `new job` (opened by pressing `n`) to just exit without prompt, if no text is inputted
- [x] Allow pasting images in new job prompt [This one is hard - you may want to use Fable] - Ctrl-V in the editor saves the clipboard image to `tmp/agent-images/` and inserts an `[image: /path]` marker; a pasted image-file path (Finder drag) becomes a marker too; at launch markers become `[Image #N]` plus a footer of paths the job reads with its Read tool
- [x] Get notifications to open up jobs through `./cb agents` instead of `claude agents`, so when you press the left arrow key inside a job, it goes back to the `./cb agents` dashboard

Tabs / PRs
- [x] Add a `tabs` concept to the dashboard - tab 1 is Jobs (the existing table), tab 2 is PRs. `1`/`2` jump to a tab, `[`/`]` cycle; the active tab is underlined in the title row. Cursor, scroll, selection and filter are remembered per tab. `./cb agents --tab prs` starts on the PRs tab.
- [x] PRs tab, first section: every open PR I authored (`gh search prs --author=@me`), newest first
- [x] PRs tab, second section: every open PR where my review is requested (`--review-requested=@me`), newest first
- [x] `R` hotkey dispatches an AI review as a `[REVIEW]` background job - `/review-pr <url>` when that skill is installed locally, `/cb:review <url>` otherwise. Works on the PR under the cursor or every Space-selected PR; confirms first because the review posts to GitHub
- [x] `O` hotkey opens every PR awaiting my review in the browser (confirms first); Enter / `o` / click opens the PR under the cursor (or the selected PRs); `y` copies PR URL(s)
- [x] `/` filters PRs by repo, title, author or `#number`; `r` re-fetches; auto re-fetch every 120s (`CB_AGENTS_PR_REFRESH_SECS` overrides, 0 = off) - deliberately slower than the jobs poll because the GitHub search API quota is shared org-wide
- [x] Jobs-only hotkeys (`x`, `K`, `a`, `p`, `+`/`-`, `n`, …) are inert on the PRs tab
- [x] Unit tests for all of the above in `tests/cb-agents/test_dash_prs.py`, wired into `tests/cb-agents/unit.test.ts`
- [x] "Assigned to me" section: open GitHub issues assigned to me (`gh search issues --assignee=@me`, PR-shaped results dropped), shown with an `Issue` state in cyan
- [x] "Wider scope" section: open PRs that involve me (`--involves=@me`), deduped against My PRs / Assigned / Review requested
- [x] `c` / `t` / `p` / `+` / `-` on the PRs tab mark PRs current (🔥) or pinned (📌); they are hoisted into a leading "Current / pinned" section and stored by URL in `pr-pins.json` next to `pins.json` (pruned on a successful fetch)
- [x] `?` help is per tab: the PRs tab shows only PR keys, the Jobs tab only job keys
- [x] Show review decision / CI status per PR - one GraphQL query per fetch (`reviewDecision`, `mergeable`, last commit's `statusCheckRollup`, unresolved threads) renders a checks cell (`pr_checks_cell`: CI `✓/✗/●/·`, review `A/C`, `!` conflicting, `N⚑` unresolved threads) coloured by `pr_checks_tone`; `n` on a red PR launches a fix job [d4a34a0]
- [x] Show which PRs already have a `[REVIEW]` (or any) job - superseded by the PR↔job link cache: jobs whose transcripts mention the PR URL are linked to it, `e` / `E` expand them under the PR row, and `⚙N` badges carry over to Jira cards (see `docs/todos/todo-agents-pr-job-links.md`)
- [x] Fetch PRs in a background thread - `_fetch_prs` runs `fetch_all_prs` on a daemon thread (`_prs_thread`), `_poll_prs_fetch` applies the result on the idle tick, and the tab opens from the on-disk cache `~/.claude/aiw-agents-prs.json` while the fetch runs [8cc40c1]
- [x] `./cb prs` prints the PRs tab with linked jobs from the cache (`--filter`, `--expand`); `--render --tab prs` does the same from the dash [e63fba3]

Misc (not dashboard)
- [x] Require bash >= 4 in `scripts/standup.sh` and dedupe the Slack day-window / blocker-query logic [7fd96fe]
- [x] Record the psw test sandbox `TMPDIR` investigation and fix (`docs/investigations/psw-test-sandbox-tmpdir-2026-09-28.md`) [72d2745]
- [x] Fold `todo-devin-integration.md` into this file as the "Devin integration" section and repoint the references to it [0d1f077, 2b06ffd, 704ed13, 5adda7a]
- [x] Jira tab redesign plan written up in `docs/todos/todo-agents-jira-tab-redesign.md` (what is wrong with the board at 200×50 / 120×40 / 80×24, the proposed layout and navigation, golden-frame tests). Nothing in it is built yet; note that its §1.1 A (Jira drawn at the Jobs-tab rows, `PLAIN_LAYOUT` unreferenced) was captured just before ff23012 wired `_layout()`, so the Jira board now starts at row 5 again and that observation is stale [be46fa4]

## Devin integration (`feat/add-devin`)

Tracking the work to make Devin CLI sessions first-class citizens in the ai-workspace
agent tooling (`./cb agents` dashboard, `./cb agents-cli`, `./cb bg`, and the attach
supervisor). Every item below landed on the `feat/add-devin` branch between 2026-10-05 and
2026-10-07.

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
- [x] Fix `Ctrl-N` Devin launches dying on creation: the hand-off command carries the wrapped (multi-line) prompt, but the `cb-agents` wrapper loop reads only line 1 of the resume file, so bash hit an unterminated quote and relaunched the dashboard. `_shell_quote` now emits bash `$'…'` for strings with newlines or control characters, keeping the command on one line; covered by `test_dash_devin.py` (single-line command, round trip through bash eval) and a `unit.test.ts` test that drives the real wrapper loop
- [x] Fix `K` stop and `x` delete on Devin rows doing nothing useful: the session lock names the `devin acp` *backend*, so SIGTERM to it left the `devin` frontend alive ("Agent connection lost") plus its attach supervisor and tmux session; `devin rm --force` then raced the dying backend ("already open in another process") and, when it did win, the surviving frontend re-saved the row on exit. `stop_devin_session` (helper) now SIGTERMs the frontend (parent of the lock pid when it is a `devin` binary - takes the backend down with it in ~250 ms), waits for the lock pid to go, and falls back to SIGTERM/SIGKILL on the lock holder for orphaned backends; delete runs `rm` only once the lock is free and removes the stale `.lock`; both flash the ids that would not stop. `TestStopDevinSession` / `TestPsParent` cover the helper, stop/delete tests use the new seam [bac089d, a9b4be2, 992f90f]
- [x] Fix `K` stop / `x` delete on Devin rows reporting "No running jobs selected" / running `devin rm --force` on a live session: `_make_job_row` dropped the `pid` that `enrich_job` set, so every built row (incl. zombie view and group members) reached the actions with `pid=None`; the row builder now carries it and `TestEnrich` / `TestDevinStop` build rows through the real path
- [x] Devin sessions no longer get a default `[DEVIN]` category; `job_category` only returns the sidecar category or an auto-detected one, same as Claude jobs
- [x] Detached Devin launches showed "Starting Devin session…", then "Still starting - try again in a moment", then vanished without running: the session was stuck on Devin's workspace-trust prompt inside tmux. `DEVIN_DEFAULT_ARGS` (dashboard and `./cb bg --devin`) now adds `--respect-workspace-trust false`. tmux itself is a hard prerequisite for detached launches - the "tmux is required to start a Devin session detached" error is fixed by installing tmux, not in code [cf2cf3e]
- [x] A Devin session launched from inside a group (or `A`-queued under a grouped job) first appeared in the bottom section of the list and only hopped into its group once the row resolved: the `starting` placeholder now carries the target `group_id` so it renders inside the group from the first frame (`test_dash_groups.py`: placeholder shows in group at once / lands in group) [30f51d3, c34b910]

Attach supervisor (`scripts/cb-agents-attach.py`)
- [x] Support Devin sessions under the attach supervisor - `DevinGate` probes with `Ctrl-L` and reads the idle-prompt placeholder to decide between quitting Devin (`Ctrl-D`) or forwarding the arrow, since Devin's TUI gives no output signal for a left-arrow bounce [dc8b783]
- [x] Host Devin sessions in tmux so a mid-turn left-arrow detaches (session keeps running) instead of aborting the turn [962aee6]
- [x] Fix left-arrow with text in the prompt wiping the Devin conversation: the `Ctrl-L` probe makes Devin clear the whole screen (`ESC[1;1H ESC[J`, devin 3000.11.3) and repaint only its input box, so the released redraw erased everything above the prompt. `DevinGate` now reads the pane with `tmux capture-pane` on a left arrow and decides from the last `❭` line (idle placeholder → quit, busy placeholder → detach, text → forward the arrow); the probe is only the fallback when the pane cannot be read [197fb6e, 03fff2f, ccd1019]
- [x] Add `scripts/cb-agents-tmux.conf` to keep the hosting tmux session invisible (no status bar, no prefix) and detachable [fead895]
- [x] Mouse wheel in a Devin session scrolls the pane history instead of recalling prompt history: the tmux conf turns `mouse on` (wheel-up enters copy-mode over the 50000-line history, wheel-down past the bottom leaves it) and unbinds tmux's right-click menus, middle-click paste and status-line clicks so tmux stays invisible
- [x] In a shared Devin session (two tabs on the same `devin-<id>`), left-arrow detaches only the pressing tmux client instead of the whole session [3681c62]; a root-table `←` binding records the presser in `@cb_last_client` before forwarding, with the focus / most-recent-activity guess as fallback [1953d4c]
- [x] Two-line Devin tmux status bar showing model, ACU and context usage - `scripts/cb-agents-devin-statusline.py` mirrors `~/.claude/statusline.sh` off `sessions.db`, never raises, degrades to a minimal line [9b9e3a3]; sidekick model entries are ignored when picking the label [e563415]
- [x] Shift-Enter reaches Devin inside tmux as `CSI 13;2u`: tmux ignores Devin's kitty keyboard query, so `extended-keys on` never activated and Shift-Enter arrived as plain Enter. `cb-agents-tmux.conf` sets `extended-keys always` + `extended-keys-format csi-u`, and `open_in_tmux` applies the same `EXTENDED_KEYS_OPTS` to an already-running server (which never re-reads the conf) [de8cc0f]
- [x] Ctrl-S prompt stash for Devin sessions, emulating Claude Code's: with text in the prompt `DevinGate` sends Ctrl-G, Devin opens `scripts/cb-agents-stash-editor.sh` (injected as `VISUAL` / `EDITOR` via `devin_child_env`) which copies the draft to a temp dir and truncates the file, then the gate clears the prompt (`clear_keys`); Ctrl-S on an empty prompt pastes the stash back (`restore_keys`, one bracketed paste per line joined by Ctrl-J). Input during the hand-off is queued, a 3 s timeout releases it, `supervise` writes every byte of a send (`_write_all`), the stash dir is removed on exit. `CB_AGENTS_DEVIN_STASH=0` disables, `CB_AGENTS_STASH_ROOT` relocates the temp dir. Documented in the module docstring, the dash open-job docstring and the CLAUDE.md table [a589a64, 974b225, d6008db, f260395, 13aeefd]
- [x] Stash round-trip no longer flashes: Devin emits a bare `ESC[2J` before launching its editor, which painted an empty screen for a beat. Output is now held while `stashing`, kept held after the clear keys until the redraw goes quiet (`quiet_s`) or `DEVIN_STASH_SETTLE_S` (1 s) passes, then released as one write by `_finish_stash`; an oversized hold is flushed early and the timeout path releases it too [8f76f5f, cf0773e]
- [x] Paste-again-to-expand for Devin, emulating Claude Code's: Devin collapses a big paste into a `[Pasted text #N +M lines]` chip and a second paste of the same text just stacks another chip. `DevinGate` now assembles bracketed pastes as opaque blocks first (so a ← or Ctrl-S inside one is content, not a key; an unterminated paste is released after `DEVIN_PASTE_TIMEOUT_S` / `DEVIN_PASTE_MAX_BYTES`), remembers the last paste (also Devin's own Ctrl-V, read via `clipboard_text` / `CB_AGENTS_CLIPBOARD_CMD`, default `pbpaste`), and when the same text arrives with a chip ending at the cursor (`chip_before_cursor` on the pane text + `tmux display #{cursor_x} #{cursor_y}`; soft-wrapped chips spanning the previous row count) it backspaces the chip and re-types the text per line with `restore_keys`. tmux only, like the stash [e03b991]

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
- [x] tmux extended-keys coverage: `open_in_tmux` sets the options before `new-session`, the conf forces csi-u, plus a real-tmux check (`test_dash_devin.py`) [de8cc0f]
- [x] Ctrl-S stash coverage: `ClearRestoreKeysTest`, `DevinChildEnvTest`, `DevinGateStashTest` (incl. output held while stashing, settle / cap / timeout release), `StashEditorScriptTest` in `test_attach_gate.py`; `integration_attach.py` scenario 15 `devin-tmux-stash` against `fake-devin.py`, which learned the Ctrl-G editor, kill keys, Ctrl-J, bracketed paste and a live prompt line [f099f37, ffda75c, c9eb120, 31880c1, cf0773e]
- [x] Paste-again-to-expand coverage: `DevinGatePasteTest` (split paste assembled, bytes around a paste kept in order, repeat with / without a chip at the cursor, wrapped chip, Ctrl-V tracked then expanded, ←/Ctrl-S inside a paste are content, unterminated paste released on tick) and `ClipboardTextTest` in `test_attach_gate.py`; `integration_attach.py` scenario 16 `devin-tmux-paste-expand` against `fake-devin.py`, which now collapses big pastes into a chip and pastes the clipboard on Ctrl-V [40a37c6, deee658, 7742270, 8d1b2a6]
- [x] Dash navigation coverage: `test_dash_menu_nav.py` (`MenuNavTests`, `DecodeEscapeKeyTests`, `EscapeKeyTests`, `ZombieKeyTests`, group-mode / status / settings-columns picker nav), `test_dash_sort_picker.py` (`SortPickerTests`), `test_dash_view_focus.py` (`ViewFocusTests`); `test_dash_editor_keys.py` bare CSI / SS3 arrow, Home, End and Delete cases; `test_dash_jira.py` models row hidden on PRs / Jira and the tab-row ordering; all registered in `unit.test.ts` [fbcc274, e1ba242, cf0773e, c17315f, b40e386, ff23012, ebcba5c, 5beb7f8]

## Status - 2026-09-22 - step: chain group pin/tier/current

Made pin (`p`), tier (`+`/`-`), and current-task (`c`) actions operate on
whole chains, not individual steps, in `scripts/cb-agents-dash.py`:

- Added `_chain_ids_for_step`, `_get_action_ids_wholechain`, and
  `_chain_label_for_ids` helpers (near `_get_action_ids`/`_resolve_ids`,
  ~line 2740). `_get_action_ids_wholechain` expands any chain step ID
  (whether the cursor sits on a `ROW_CHAIN_STEP` or one is in the
  multi-select) up to every step ID in its parent chain.
- `_action_pin`, `_action_tier`, and `_action_current` now call
  `_get_action_ids_wholechain()` instead of `_resolve_ids(_get_action_ids())`
  directly, so pressing any of these hotkeys on a single chain step now
  acts on the entire chain. Pinning/tiering/marking-current via a chain
  header already worked (unaffected).
- Flash messages now say "Pinned chain (N steps)" /
  "Unpinned chain (N steps)" / "Marked chain (N steps) as current task" /
  "Promoted chain (N steps) to <tier>" when the resolved ID set exactly
  matches one chain's steps; otherwise the existing per-job wording is
  unchanged.

Verified with `python3 -m py_compile scripts/cb-agents-dash.py` (no
interactive TUI test harness exists for this script, so behavior wasn't
exercised in a live curses session).

Next: remaining unchecked Chain items - collapsed-header ✅ emoji, left-arrow
collapse-only behavior, and the two icon/glyph changes for chain header vs.
chain job rows.

## Status - 2026-09-22 - step: memory screen improvements

Implemented all four Memory screen TODO items in `_show_top_memory`
(`scripts/cb-agents-dash.py`):

- **Expand "(N more)"**: added a `fully_expanded` set alongside the
  existing `expanded` set. The `vis`-building loop now only slices a
  group's children to `MAX_EXPAND` when its name isn't in
  `fully_expanded`; the Enter/→ handler gained a branch for `"more"`
  rows that adds the group name to `fully_expanded` and prefetches
  full commands for the newly-shown PIDs.
- **Mouse wheel navigation**: `KEY_MOUSE` is no longer swallowed - it
  now calls `curses.getmouse()` and reuses the existing anchor-skipping
  up/down stepping logic (3 steps per wheel tick), driven by
  `curses.BUTTON4_PRESSED` (up) and the existing `_is_wheel_down`
  classmethod (down), matching the main dashboard's `_on_mouse` pattern.
- **30 visible items**: `_top_mem_processes(20)` → `_top_mem_processes(30)`.
  Existing scroll/`max_visible` logic already handles the rest; updated
  the stale "Top 20 processes" wording in the `?` help overlay to drop
  the count.
- **Kill hotkeys**: added `K` (SIGTERM) and `x` (SIGKILL) handlers.
  On a `child_head` row they target that one PID; on a `group` row
  they target every PID in `g["children"]`. Both go through
  `self._confirm(...)` (same dialog the main dashboard delete/stop
  actions use) before calling `os.kill`, catching
  `ProcessLookupError`/`PermissionError` per-PID, and set a flash
  message plus force an immediate process-list refresh
  (`fetched = 0.0`). Hint bar and docstring updated to mention
  `K=stop  x=kill`.

Verified with `python3 -m py_compile scripts/cb-agents-dash.py` (compiles
clean). No interactive TUI test harness exists for this script, so the
curses rendering/input paths weren't exercised in a live session -
worth a manual smoke test of scroll, "(N more)" expand, and K/x kill on
a throwaway process next time `./cb agents` is run interactively.

Next: nothing outstanding under Memory screen. Remaining chain items and
"More" section items are unrelated to this step.

## Status - 2026-09-22 - step: escape-to-cancel and duplicate hotkey

Implemented two "More" section items in `scripts/cb-agents-dash.py`:

- **Escape exits empty new-job prompt without confirmation**: in
  `_edit_text` (~line 2444), the `confirm_cancel` Esc branch now also
  checks `buf.strip() == ""` and returns `None` immediately when the
  buffer is empty, skipping the "press y to discard" dialog. Any typed
  text still asks for confirmation before discarding.
- **`d` duplicate hotkey**: added `_action_duplicate` (near
  `_action_new_job`/`_launch_job`, ~line 2830) and wired it to `d` in
  the main key dispatch. It recovers the job's original prompt via a
  new `_original_prompt_for_row` helper, which uses the existing
  `find_transcript`/`parse_transcript` helpers to read the first
  "user" message out of the job's session transcript
  (`~/.claude/projects/*/<session_id>.jsonl`). That text pre-populates
  the new-job editor (same multiline editor as `n`, with
  `confirm_cancel=True`), so it can be edited before relaunching via
  the existing `_launch_job`. Falls back to the job's name as the
  editor's initial text when no session/transcript/user-message is
  found. Documented in the `?` help overlay under "Manage jobs".

Verified with `python3 -m py_compile scripts/cb-agents-dash.py` (compiles
clean). No interactive TUI test harness exists for this script, so the
Esc-cancel and duplicate-and-relaunch paths weren't exercised in a live
curses session - worth a manual smoke test next time `./cb agents` is
run interactively (empty-buffer Esc, and `d` on a job with and without
a resolvable transcript).

Next: remaining "More" items - pasting images in the new-job prompt, and
routing notification-opened jobs back through `./cb agents` instead of
`claude agents`.

## Status - 2026-09-22 - step: image paste in new-job prompt

Added image attachments to the new-job / duplicate prompt editor in
`scripts/cb-agents-dash.py`. `claude --bg` has no image flag (checked
`claude --help`; `--file` only downloads cloud resources by id), and a
terminal pastes nothing for picture data, so the design is: save the
image to a file, mark it in the text, and have the job read the file.

- `Ctrl-V` in the editor (`_edit_text(..., allow_images=True)`, raw byte
  22 and the CSI-u/modifyOtherKeys form) calls `clipboard_image_to_file`,
  which uses `osascript` to write `the clipboard as «class PNGf»` straight
  to `tmp/agent-images/paste-YYYYMMDD-HHMMSS.png` (workspace `tmp/`, so
  the file sits inside the job's cwd). A file copied in Finder (`furl` on
  the clipboard) is referenced in place when it is an image. Text/empty
  clipboard flashes "No image on the clipboard". Ctrl-I was not usable
  (it is Tab, already the autocomplete accept key).
- The marker `[image: /abs/path.png]` is inserted at the cursor
  (`insert_image_marker`) and highlighted bold magenta in the box.
- A bracketed paste that is just an existing image-file path (Finder
  drag-and-drop, or Cmd-V after copying a file; plain, shell-escaped,
  quoted or `file://`) also becomes a marker (`pasted_image_path`).
- `_launch_job` runs `prompt_with_attachments`: markers become
  `[Image #N]` inline and a footer lists `[Image #N]: path` with an
  instruction to view each with the Read tool. `name_from_prompt` skips
  markers when picking the name line (an image-only prompt is named
  `Image: <file>`). A marker whose file is missing reopens the editor
  with the text intact and the path flashed (`_edit_and_launch`, now
  shared by `n` and `d`).
- Help overlay (`?`) and the editor hint line mention Ctrl-V.

Verified: `py_compile` clean; 5 new Vitest cases in
`tests/cb-agents/unit.test.ts` ("dash image attachments") pass; the
clipboard round-trip was run for real outside the sandbox (PNG on the
clipboard -> byte-identical file, second call gets a `-2` suffix, text
and empty clipboard -> "No image on the clipboard"). Not verified: the
Finder file-copy (`furl`) branch - scripting Finder to set one up
triggers a macOS automation permission prompt that an unattended run
can't answer - and the live curses key path, since there is no TUI
harness. Worth a manual smoke test: `n`, take a screenshot with
Cmd-Ctrl-Shift-4, press Ctrl-V, launch, and check the job reads the
image.

## Status - 2026-09-22 - step: persist chain expansion between sessions

Expanded/collapsed chain accordions now survive quitting and reopening
`./cb agents`, in `scripts/cb-agents-dash.py`:

- Added `_load_expanded_chains()` / `_save_expanded_chains()` next to the
  existing `_load_dash_prefs`/`_save_dash_prefs` helpers. State lives under
  an `expanded_chains` key in the same `~/.claude/aiw-dash-prefs.json` file
  that already holds `hidden_columns`, so saving merges rather than
  overwrites. A non-list or mixed-type value falls back to no expanded
  chains.
- `Dashboard.__init__` seeds `self.expanded_chains` from the prefs file
  instead of an empty set, so the first draw after launch already shows the
  chains that were open last time.
- New `_persist_expanded()` writes after every mutation: `_toggle_expand`
  (Enter/→/`e`), `_collapse_chain` (← on a chain or one of its steps), and
  `_action_expand_all` (`E`). It first intersects the set with
  `_known_chain_names()` - every chain name in the current job list - so
  names of chains that no longer exist get dropped and the file can't grow
  forever. Write errors are swallowed; a read-only home dir shouldn't take
  the dashboard down.
- Help overlay (`?`) gained the `←` collapse line and a note that expansion
  is remembered between sessions.

The `--render` / `--render-json` ANSI surface was deliberately left alone:
its `--expand-chains` flag stays an explicit opt-in, and reading the prefs
file there would make the one-shot listing depend on TUI session state.

Verified: `py_compile` clean; 3 new Vitest cases in
`tests/cb-agents/unit.test.ts` ("dash chain expansion persistence") pass -
they cover the write-on-expand/restore-on-reopen round trip, `E` expand-all,
←-collapse, pruning of a vanished chain, corrupt/missing prefs values, and
that `hidden_columns` survives a save. The 9 pre-existing failures in
`tests/cb-agents/` are unchanged from `main` (verified by stashing this
change and re-running) - they come from the real
`~/.claude/aiw-dash-prefs.json` hiding the ID column and from the editor/PTY
harness, not from this work. No interactive TUI harness exists, so a manual
smoke test is still worth doing: expand a chain, quit, reopen, confirm it is
still open.

Next: remaining Chain items - the two ⛓️ glyph changes for header vs. step
rows, auto-pinning new steps into an already-pinned chain, and renaming a
whole chain from its header.

## Status - 2026-09-22 - step: new chain steps inherit the chain's tier

A job that starts into an existing chain now joins that chain wherever the
chain sits - pinned, hoisted with `c`, or regular - instead of landing in
the regular tier. Two changes in `scripts/cb-agents-dash.py`:

- `_propagate_chain_tiers(enriched)` (new, just above `_sort_enriched`) is
  called from `prepare_rows` after filtering and **before** sorting: within
  each chain name, if any step is pinned or current, every step is. Sorting
  is tier-first, so this is what keeps the header and all its steps in one
  block; it also fixes the display, where a new step used to render without
  the pin glyph its siblings had. Applies to the `--render` surface too,
  since that goes through `prepare_rows`.
- `Dashboard._sync_chain_tiers()` (new, above `_rebuild_rows`) does the same
  to the stored state and is called from `reload()`, so the new step is
  written into `pins.json` / `current.json` as soon as it shows up. Without
  it the tiers stayed mixed on disk and the next `p` (or `c`) on the chain
  inverted them - pinning the one odd step while unpinning its siblings,
  which is exactly how a chain got split. Write errors are swallowed; the
  in-memory sets are corrected either way.

Verified: `py_compile` clean; 4 new Vitest cases in
`tests/cb-agents/unit.test.ts` ("dash chain tier inheritance") pass - row
order/tier for a new step under a pinned and a current chain, a clean
whole-chain unpin/unmark afterwards, an untouched chain staying regular
with nothing rewritten, and a standalone pinned job left alone. The
pre-fix behaviour was confirmed by running the same scenario against
`git show HEAD:scripts/cb-agents-dash.py`: the new step stayed unpinned and
`p` on the header left `pins.json` holding only that step. The 9 failures
in `tests/cb-agents/` are unchanged from `main` (checked by stashing) -
PTY/editor harness and prefs-file issues, unrelated. No TUI harness exists,
so a live smoke test is still worth doing: pin a running chain, let the next
step start, and check it appears under the header in the pinned section.

Next: remaining Chain items - the two ⛓️ glyph changes for header vs. step
rows, left-arrow collapse-only, and renaming a whole chain from its header.

## Status - 2026-09-25 - step: chain header glyph, chain rename, notifications via ./cb agents

Closed out the last five unchecked items. Two of them were already in the
code and only needed ticking: ← collapses a chain and never expands one
(`_collapse_chain_at_cursor`), and step rows already show `⛓️⛓️⛓️⛓️⛓️`
in the Category column. The other three are new work:

- **Header icon** (`scripts/cb-agents-dash.py`): chain header rows now use
  a single `⛓️` (`CHAIN_HEADER_GLYPH`) next to the ▸/▾ arrow, in both the
  curses draw path and `--render`. The five-link glyph is only used for
  step rows.
- **Rename whole chains**: Ctrl-R on a chain header opens "Rename chain"
  pre-filled with the chain title. `rename_chain_step(name, new_chain)`
  rewrites the title part of each step name and keeps the `[n/m] rest`
  marker, so the steps stay clustered under the new header. The per-step
  state.json + sidecar write was pulled out of `_action_rename` into
  `_write_job_name` and is shared by both paths. The expanded/collapsed
  state follows the new name, the cursor lands on the renamed header, and
  the flash says "Renamed chain (N steps) → …". Esc, a blank answer or the
  same name leaves everything untouched.
- **Notification clicks open via `./cb agents`**: the dash gained
  `--open <id>`, which writes the supervised `claude attach` hand-off to
  the resume file and exits 42 before drawing anything. The `cb-agents`
  loop strips `--open` after the first launch and re-launches with
  `--select <id>`, so ← inside the job lands on the table with the job
  selected. `notification-open-job.sh` now runs
  `cd <dir> && <workspace>/cb agents --open <id>` in the new tab (`CB_BIN`
  overrides the cb path; `CLAUDE_BIN` is no longer read). The
  `~/.local/bin/claude` wrapper was left alone (outside the workspace); its
  in-place fallbacks still run `claude attach` directly. Also added
  `CB_AGENTS_DASH_BIN` to `scripts/cb-agents` so tests can drive the real
  loop with a fake dash.

Verified: `py_compile` and `bash -n` clean; 8 new Vitest cases in
`tests/cb-agents/unit.test.ts` ("dash chain header glyph", "dash chain
rename", "dash --open launch") pass, and `test_notification_open.py` was
updated for the new command (plus a `CB_BIN` scenario). `tests/cb-agents/`
shows the same 9 pre-existing failures as `main` (checked by stashing) -
prefs-file and editor/PTY harness, unrelated. No TUI harness exists, so a
live smoke test is still worth doing: click a job notification, press ←
in the job, confirm the `./cb agents` table appears with the job selected;
and Ctrl-R on a chain header.

## 2026-10-07: blank thread view on open (prompt line only)

Reported: `./cb agents` sometimes opens a job on an empty screen with just
the prompt line near the top. Investigation (`tmp/attach-probe/`): the
supervised `claude attach` was replayed headlessly on a PTY for every live
job, every job state, a 0x0 window size, a late window-size change and
with the AttachGate in every state - the first frame always carried the
full transcript, so the supervisor and the dashboard hand-off are not
dropping it. The user's settings have `"tui": "fullscreen"`, and the
symptom matches Claude Code's fullscreen renderer first-paint bugs
(anthropics/claude-code #93611 "transcript region renders blank until a
key is pressed", #85744 "session transcript renders blank on first
open"). claude 2.1.260 has a `CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT` switch
(it enables it itself for bg sessions on Windows) that makes every frame
a full repaint of the alternate screen instead of a diff against what the
renderer thinks is on screen.

- [x] `scripts/cb-agents-attach.py`: run `claude attach` with
  `CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT=1` (`CB_AGENTS_ATTACH_FULL_REPAINT=0`
  opts out; an exported value wins).
- [x] `StartupCapture`: record the first 5 s of child output + user input
  and the PTY size to `tmp/attach-debug/attach-<job>-<stamp>.{out,in,json}`
  (newest 20 kept; `CB_AGENTS_ATTACH_CAPTURE=0` off,
  `CB_AGENTS_ATTACH_CAPTURE_DIR` relocates). If it happens again, replay
  the `.out` bytes through `pyte.Screen(cols, rows)` to see what claude
  painted: an empty transcript in the replay means claude never sent it
  (upstream bug); a full one means the terminal lost it.
- [x] Tests: `StartupCaptureTest` + `CaptureEnvTest` in
  `tests/cb-agents/test_attach_gate.py`.
- [ ] If a capture shows claude painting the transcript but the terminal
  blank, look at the dashboard→attach terminal hand-off (alt-screen
  leave/enter, mouse/paste modes) with that evidence.

Next: nothing unchecked in this file except the evidence follow-up above.

## 2026-10-09: startup flashed wrong state sections

Reported: `./cb agents` drew its first frame with raw state.json states and
then re-sectioned once live activity landed. `Dashboard.__init__` waits at
most `FIRST_LIVE_MAP_WAIT_SECS` (1.0 s) for the live map; with 285 jobs the
cold pass took ~1.9 s: `build_activity_map` 0.26 s, `build_run_map`
(reads ~394 MB of transcripts for the Run column) 1.76 s, `build_mem_map`
0.05 s. A warm pass (`_ts_cache` populated) is 0.13 s, but the cache was
in-memory only, so every launch and every relaunch after opening a job was
cold.

- [x] `build_live_map(..., on_states=)`: publishes `(mem, activity copy)`
  after the activity pass and before the run-map parse; `_start_mem_map`
  stores it in `_mem_map_result`, so the first frame has live states and
  the Run durations arrive in a second publish (same levels, no re-section).
- [x] Transcript cache persisted: `LiveCache` / `load_live_cache` /
  `save_live_cache` in `cb-agents-helper.py`, file
  `~/.claude/aiw-agents-live-cache.json` (`CB_AGENTS_LIVE_CACHE`). Loaded
  in `Dashboard.__init__`, saved off-thread after a pass that parsed
  something (dirty); entries for deleted transcripts are dropped on save.
- [x] Tests in `tests/cb-agents/test_dash_activity.py`: `BuildLiveMap`
  on_states ordering/no-mutation, `AwaitLiveMap` first frame while the run
  map is blocked, `LiveCachePersistence`, `StartMemMapSavesCache`;
  `unit.test.ts` isolates `CB_AGENTS_LIVE_CACHE`.

## Status - 2026-10-07 - step: tabs + PRs tab

Added a tab strip to `scripts/cb-agents-dash.py`: `1:Jobs` (everything
that existed before, untouched) and `2:PRs`. Module-level, curses-free
helpers do the work so they unit test cleanly: `gh_search_prs_argv` /
`fetch_prs` / `normalize_prs` (two `gh search prs` calls, `--author=@me`
and `--review-requested=@me`, newest `createdAt` first, never raise),
`build_pr_rows` (section header + rows for "My PRs" then "Review
requested", filter-aware counts), `pr_row_parts` / `format_pr_row_plain`
(State / Repo / # / Age / Author / Title columns, also used by
`--render --tab prs`), `open_urls` (`open` on macOS, `xdg-open` elsewhere,
injectable opener), and `review_skill_name` / `review_job_name` /
`review_job_prompt` for the `R` dispatch.

On the `Dashboard`: `tab` + a per-tab `_tab_state` so `_switch_tab`
saves and restores cursor/scroll/selection/filter; `_fetch_prs` draws
"Fetching PRs…" then blocks on the two gh calls (first switch, `r`, and
every `pr_refresh_secs()` from `_maybe_auto_refresh`); `_rebuild_rows` is
tab-aware; `_handle_key` decodes ESC, handles the global `1`/`2`/`[`/`]`
keys, then hands off to `_handle_prs_key` on the PRs tab so none of the
job-mutating hotkeys can fire there. `R` launches one `[REVIEW]` job per
target through the existing `_launch_job` with prompt `/review-pr <url>`
(or `/cb:review <url>` when `review-pr` is not in `discover_skills()`),
behind a `_confirm`. `O` confirms then opens every "Review requested" PR;
Enter/`o`/click open the cursor/selected PRs; `y` copies URLs. Help
overlay and footer gained the new keys. `--tab {jobs,prs}` added to the
CLI; `scripts/cb-agents` already passes it through.

Compromises: `_handle_key` keeps its body in place (existing vitest cases
bind it onto fakes and grep its source), so the tab reads use
`getattr(self, "tab", TAB_JOBS)`; the PRs footer says `r=re-fetch`
because a test asserts `r=refresh` appears exactly twice; Home/End on the
PRs tab land on the first/last selectable row rather than row 0.

Verified: `py_compile` clean; `tests/cb-agents/test_dash_prs.py` (30
cases: argv, fetch happy/error/timeout, row building + filter, skill
fallback, name truncation, tab switching + state restore, PRs-tab key
isolation, review dispatch with confirm yes/no/no-target, open-all uses
only review URLs, darwin vs linux opener, row formatting) passes and is
wired into `unit.test.ts`; nav (36), settings (4), auto-refresh (16) and
groups (81) still pass. `./cb agents --tab prs --render` lists the real
"My PRs (8)" / "Review requested (100)" sections. No curses harness, so
a live smoke test is still worth doing: press `2`, `R` on a PR, confirm,
press `1` and check the `[REVIEW]` job appears.

Next: the four unchecked Tabs / PRs items above (review decision / CI
status column, already-reviewed marker, threaded fetch, `./cb prs`).

## Status - 2026-10-07 - step: PRs tab sections + pins + per-tab help

Changed (`scripts/cb-agents-dash.py`): `PR_KINDS` (mine / assigned / review /
involves) with one `gh` call each per refresh; `self.prs` is a dict keyed by
kind and the cache stores all four (old two-kind caches still load);
`build_pr_rows` takes the dict plus `pinned`/`current` URLs and hoists them
into a "Current / pinned" section; `read_pr_pins`/`write_pr_pins` and
`_action_pr_current/_pin/_tier` mirror the Jobs-tab semantics; `HELP_TABS` /
`HELP_PRS_SECTIONS` / `HELP_JOBS_SECTIONS` with `_help_sections()`.

Verified: `py_compile`; `tests/cb-agents/test_dash_prs.py` (argv, normalize,
sections/dedupe/hoisting, cache + pr-pins files, keys, actions, prune, help,
row parts, draw smoke); nav/groups suites pass.
`npx vitest run --project cb-agents` has 7 pre-existing failures that also fail
on `feat/add-devin` (rate-limit and effort segment tests, `--render` text
output, hotkey-map footer, Ctrl-C pty, and the `_action_pin` / `_action_tier`
FakeDash tests); nothing new fails.

Compromise: the PRs footer moves `c=current  t=pin  +/-=tier` ahead of
`O`/`R` so it survives narrow terminals; a live curses smoke test is still
worth doing.

## Status - 2026-10-08 - step: Slack review requests in "Assigned to me"

Changed (`scripts/cb-agents-dash.py`): `fetch_all_prs()` runs the four `gh`
searches plus `fetch_slack_review_prs()` and returns `(prs, gh_err, slack_err)`;
it is used by `Dashboard._fetch_prs` and `--render --tab prs`. The Slack side
searches `CB_AGENTS_REVIEW_CHANNELS` (via `slack.com/api/search.messages`, user
token, last 10 days), parses "PR review request" posts (`parse_review_request`),
keeps those listing `slack_user_id` as a reviewer, enriches each PR with one
`gh pr view` and drops non-open ones. `merge_slack_assigned` folds them into
`assigned` (skipping my own PRs and URLs already listed). `read_env_file` /
`review_channel_config` read the keys from process env, else the workspace
`.env` (`CB_AGENTS_ENV_FILE` overrides). `build_pr_rows` now dedupes every kind
against earlier kinds. A Slack-only failure sets `prs_slack_error` (dim
`slack: ...` status line) without blocking the gh result or its cache write.
`.env` / `.env.example` gain `CB_AGENTS_REVIEW_CHANNELS`.

Verified: `py_compile`; `test_dash_prs.py` (97 tests: env reader, parser, Slack
fetch with fake API + gh runner, merge, `fetch_all_prs`, row dedupe, background
fetch), `test_dash_nav.py`, `test_dash_auto_refresh.py`; `--render --tab prs`
smoke with and without `.env` (outputs under `tmp/`).

Compromise: no live Slack call was made (no `SLACK_USER_TOKEN` configured), so
the real `search.messages` response shape is only covered by fakes. Channels are
searched sequentially and the first Slack error stops the remaining channels.

## Status - 2026-10-08 - step: incremental Slack review sync + Claude Code token

Changed (`scripts/cb-agents-dash.py`): dropped `search.messages` (the Claude Code
token lacks `search:read`) and the per-PR `gh pr view`. `slack_token()` takes
`SLACK_USER_TOKEN` (env/.env) else `claude_code_slack_token()` (macOS keychain
item `Claude Code-credentials`, or `~/.claude/.credentials.json`; read-only, no
refresh, expiry reported). New store `~/.claude/aiw-agents-slack-reviews.json`
(`CB_AGENTS_SLACK_REVIEWS_CACHE`): identity (`auth.test` + `auth.teams.list`,
once), channel name -> ID + `last_ts`, requests naming me, PR metadata/state.
`sync_slack_requests` reads `conversations.history` from `last_ts` (else
now-10d), cursor-paginated, `team_id` on every call, and only advances
`last_ts` after a channel was fully read. `refresh_slack_pr_state` copies
metadata from the gh searches, else one batched GraphQL call (50 per call) for
unknown/OPEN URLs; MERGED/CLOSED/MISSING are tombstoned until pruned.
`PR_REFRESH_SECS` is now 180.

Verified: `py_compile`; `test_dash_prs.py` (115), nav (36), auto-refresh (16).
Live smoke with the keychain token: first run 4 Slack calls, second run only
`conversations.history` with `oldest=last_ts`; 12 requests tracked, 4 open rows.

Compromise: history is read once per message, so a post edited later to add me
as a reviewer is missed until it ages out. An expired Claude Code token shows
`slack: ... reconnect slack` and the stored rows stay visible (stale).

## Status - 2026-10-08 - step: PR ↔ job links

Changed (`scripts/cb-agents-dash.py`): jobs are linked to PRs from the sidecar
(`prLinks` / `prUnlinks`), from a PR URL or `repo#N` in the job name/prompt, and
from PR URLs the job itself typed or ran in its transcript (scanned off-thread,
incrementally; cache `~/.claude/aiw-agents-pr-links.json`,
`CB_AGENTS_PR_LINKS_CACHE`). Jobs tab: `PRs` column (first two, `MF#234`),
`L` link/unlink via fuzzy picker (paste a URL for PRs outside the cache), `P`
opens linked PRs. PRs tab: `▸/▾ [N jobs]` accordion (`e`/`E`/`←`), Enter/`v` on
a job row open/peek it, `L` links a job (or unlinks the job row). `--render`
paths carry the links; `--expand-prs`, `--prs-from-cache` added.

Verified: `test_dash_pr_links.py` (38), prs (115), nav (36), devin (50);
vitest `cb-agents` 160 pass / 8 pre-existing env failures (same on baseline).
Real-data smoke: 279 transcripts scanned in ~1 s, 114 jobs linked to 121 PRs.

Compromise: standup / priorities-canvas jobs link to every PR they mention
(they typed the URLs), so they appear under many PRs; terminal jobs sort last
in the accordion. Ideas and follow-ups: `docs/todos/todo-agents-pr-job-links.md`.

## Status - 2026-10-08 - step: PR → Slack thread links + s hotkey

Changed (`scripts/cb-agents-dash.py`): the Slack review sync now records a
`threads` entry (`channel`, `ts`, `permalink`, `is_request`) for every PR URL
posted in the configured review channels, not just requests naming me; a
review-request post beats a plain mention, else the newest post wins.
`attach_slack_threads` stamps `slack_permalink` / `slack_channel` / `slack_ts`
onto every fetched PR dict (so they land in `aiw-agents-prs.json`), falling back
to `requests`. `save_review_store(live_urls=)` keeps threads older than the
10-day lookback while their PR is still open, and prunes nothing when the gh
fetch failed. PRs tab: `s` opens the thread of the selected PR(s) (from a job
row, its parent PR), rows with a known thread get a `💬` title prefix; help text
updated.

Verified: `py_compile`; `test_dash_prs.py` (126), pr-links (38), nav (36).

Compromise: threads come only from top-level posts in the configured channels
within the 10-day lookback (older threads are only retained, not discovered),
and a plain mention is recorded as the thread when no review-request post
exists. The sync is incremental from `last_ts`, so a store written before
`threads` existed has every channel's `last_ts` reset on first load, which
re-reads the 10-day window once to backfill threads.

## Status - 2026-10-08 - step: w = full job name on the cursor row; names in the Add-to-group picker

Changed (`scripts/cb-agents-dash.py`): `w` toggles full-name mode (jobs tab and
zombie view, session-only). While on, the row under the cursor is drawn as a
block when its name overflows the Name column: the first wrapped chunk sits in
the Name column and the rest continue on the lines below at the same x, all in
the cursor's reverse video; rows underneath shift down. When the Name column is
narrower than 16 cells the whole name goes below the row at x=4 instead. Only
the cursor row ever expands; chain/group headers and PR-tab rows are unchanged.
`draw()` is now y-driven, `_clamp_scroll` keeps the whole block on screen, and
`_on_mouse` maps clicks on continuation lines back to the cursor row. New pure
helper `wrap_cells` (cell-accurate word wrap). Footer and `?` help updated.
Ctrl-G "Add N job(s) to group" now lists the jobs being added under the title
(`_pick_group(..., names=)`, `_picker_name_block`): full names, wrapped to the
screen width, capped at 8 lines with "… and N more"; the picker's layout shifts
down by that many lines.

Verified: `test_dash_full_name.py` (13, new; wired into vitest `unit.test.ts`),
groups (101), nav (36), prs (127).

Compromise: the mode is not persisted between sessions. A single name that
wraps to more than 7 lines in the picker collapses to "… and 1 more" (the cap
only shows whole names).

## Status - 2026-10-08 - step: state grouping lists jobs flat by status

Changed: in `./cb agents`, the `state` grouping mode (`g` cycle) no longer folds
user-defined job groups (collections). `_build_grouped_rows` skips
`_fold_jobgroups` for `state`, so every job is a plain row under the section of
its own state and each section count is the number of jobs in that state (a
`working` job in a collection with `done` jobs used to appear under the `done`
section and inflate its count). `state` sections are now ordered by
`state_rank` (working, blocked, idle, open, running, stale, done, failed,
stopped, unknown last) instead of first-seen order; rows inside a section keep
the existing sort. `category` and `date` modes are unchanged.

Verified: `test_dash_groups.py` (new: state mode flat/no jobgroup rows, section
order follows `state_rank` with collapsed == expanded, date mode still folds).

Compromise: collection headers are not shown at all in state mode, so a job's
collection membership is only visible in the other grouping modes.

## Status - 2026-10-08 - step: ↑ recalls prior prompts in the new-job editor

Changed: in the new-job editor (n, Ctrl-N, d) ↑ on an empty box recalls the
most recent launched prompt, shell-history style. While the recalled text is
unedited, ↑/↓ on its first/last visual row step to older/newer prompts, and ↓
past the newest empties the box; any edit leaves history browsing (a multi-line
recall moves the cursor between rows first). Prompts are stored exactly as typed
(`[CAT] ` prefix and `[image: …]` markers kept) in
`~/.claude/aiw-agents-prompt-history.json` (`CB_AGENTS_PROMPT_HISTORY`), newest
200, de-duplicated, recorded at launch for both Claude and Devin. `_edit_text`
gained `history=`; hint line, `?` help and CLAUDE.md updated.

Verified: `test_dash_editor_history.py` (new; wired into vitest `unit.test.ts`),
plus the editor-adjacent suites (copy, unicode, flicker, groups, devin-input).

Compromise: history only starts accumulating from this change - prompts of jobs
launched earlier are not back-filled from transcripts. The history is shared
between Claude and Devin launches.

## Status - 2026-10-08 - step: live job activity: working / idle / stale

Changed: the State column no longer trusts `state.json`. It is derived from live
evidence: worker pid (daemon roster, or the Devin lock), the newest top-level
`timestamp` in the transcript tail (incl. `subagents/agent-*.jsonl`, so background
subagents count), shell descendants of the worker (a running tool), and tree CPU
>= 10% of a core between polls. Effective states: working (output landing within
90 s), blocked (idle but waiting on you), idle (worker alive, quiet), stale (state
says active, no process). Age = time since last output, fine-grained (12s, 5m, 3h).
Activity polls every 5 s (`CB_AGENTS_ACTIVITY_SECS`, 0 = off) without a full reload.
The zombie view (`z`, `agents-cli zombies`) is idle/blocked/stale; active jobs are
excluded. `agents-cli list --json` gained rawState / effectiveState / activity /
lastOutputAt / bgActive; `--state` matches raw or effective state.

Basis (measured): idle worker trees burn ~1.5% of a core; streaming is well above
that. `state` / `tempo` / `inFlight` / `fan` are stale (a job with 15 "in-flight"
fan tasks had been silent for 2 days) and are deliberately not used as evidence.

Verified: `test_dash_activity.py` (47 tests, wired into vitest `unit.test.ts`),
`test_cli_devin.py` (30); full `npx vitest run --project cb-agents` 174/174. Real
data: raw running/done-with-worker rows come out idle, process-less blocked rows stale.

Compromise: transcript mtime is unreliable (files are touched without new entries),
so only top-level entry timestamps count (nested tool-result timestamps and ones
>300 s in the future are ignored). A long silent think with no tool child drops to
idle after 90 s. The first poll has no CPU delta. Each poll makes two `ps` calls
because `build_mem_map` stays patchable.

## Status - 2026-10-08 - step: vim mode in the prompt editor

Changed: `_edit_text` (the one editor behind n / Ctrl-N / d / tag+rename / Jira
editors) has an optional vim mode mirroring Claude Code's: a pure `VimEditor` state
machine (modes, counts, motions, d/c/y operators, text objects, visual/V-LINE,
registers, `u`, `.`, `jj`-style insert remaps). Starts in INSERT; Esc -> NORMAL, Esc
again cancels (confirm still applies); Enter submits in every mode; j/k at the
buffer edge recall prompt history. Mode tag and visual selection are drawn in
`_draw_editor`; cursor shape switches. Toggle: Settings -> "Editor mode" (pref
`editor_mode`), falling back to Claude's `editorMode` / `vimInsertModeRemaps` in
`~/.claude/settings.json` (user file only).

Verified: `test_dash_editor_vim.py` (wired into vitest `unit.test.ts`); editor-adjacent
suites unchanged in normal mode.

Compromise: `/` history search is not implemented (flashes a hint); `I` goes to the
first non-blank like vim; `.` does not repeat visual-mode operators; cursor column is
not remembered across j/k (no curswant); Ctrl-V block mode unsupported.

## Status - 2026-10-08 - step: blocked > working > idle ordering within pin tiers

Changed: jobs that need attention now display first inside each pin tier
(current > pinned > rest): blocked, then working, then idle, then open, then
everything else. `STATE_ORDER` now ranks blocked ahead of working, which also
reorders the `state` sort, the `state` grouping sections, PR-tab job children, the
link-a-job picker and the zombie view. The date, age and mem sorts apply a new
`attention_rank` between tier and column key (stable two-pass, so the column order
is kept within a rank). Job-group and PR-group members use the same rule via
`_hoist_attention_members` (previously open/blocked/idle were hoisted but working
stayed below done). `OPEN_STATES` is gone.

Verified: `python3 -m py_compile`; `npx vitest run --project cb-agents` from the
worktree. Updated expectations in `test_dash_activity.py`, `test_dash_groups.py`,
`test_dash_pr_links.py` and `test_dash_pr_grouping.py`; new tests cover
`attention_rank`, the date/age/mem hoist and the name/category/prs exemptions.

Compromise: name, category and prs sorts deliberately keep their grouping order
(alphabetical / per-PR) so a blocked job does not break up an alphabetical or
per-PR list. `open` only appears when live activity is off, so in practice the
order is blocked > working > idle.

## Status - 2026-10-09 - step: current value next to Settings toggles

Changed (`scripts/cb-agents-dash.py`): Settings menu items may carry a third
element, a callable returning the current value, drawn dimmed after the label
and re-read on every repaint. The "Editor mode" row now shows `vim` / `normal`,
with `(default)` or `(from Claude Code settings)` when no dash pref is set, so
the state is visible and updates in place after Enter toggles it.

Verified: `test_dash_settings.py` (row value flips after the toggle) and
`test_dash_editor_vim.py` (value label for all three sources).

## Status - 2026-10-09 - step: "+ New group…" row in the Ctrl-G picker

Changed (`scripts/cb-agents-dash.py`): the Ctrl-G "Add N job(s) to group"
picker now ends with a `+ New group…` row (`_pick_group(..., allow_new=True)`).
Like the ✕ remove row it is never filtered out, so with a query that matches
nothing it is the only entry and Enter goes straight to it. Picking it returns
`("new", query)`; the caller opens the usual "New group name" prompt with the
filter text prefilled, then moves the jobs into the new group exactly as `G`
does. The name prompt + duplicate check + move/write now live in
`_new_group_from_prompt(ids, initial="")`, shared by `G` and Ctrl-G. When there
are no groups to offer at all, Ctrl-G no longer flashes "press G" and instead
opens the name prompt directly. `?` help and the guide updated.

Verified: `test_dash_groups.py` (133, +9 new), vitest project `cb-agents`.

## Status - 2026-10-09 - step: sort/group mode survives opening a job

Changed (`scripts/cb-agents-dash.py`): opening a job exits the dash with
`EXIT_HANDOFF` and the wrapper relaunches it, which reset sort and grouping to
date/none every time. The Jobs tab now writes `sort_mode` / `group_mode` to the
dash prefs (`_save_view_mode`, called from `_persist_view_mode` on `s`/Tab,
header click and `_set_group_mode`) and `__init__` reads them back through
`_load_view_mode`, which falls back to the defaults for unknown values. Same
on-change pattern as expanded chains / collapsed groups; `--sort` / `--group`
stay render-only.

Verified: new `test_dash_view_mode.py` (10), `test_dash_group_picker.py` and
`test_dash_pr_grouping.py` now patch `DASH_PREFS_FILE` where they drive the
sort/group paths so the real prefs file is never written by tests; vitest
project `cb-agents` 190/190.

## Status - 2026-10-09 - step: whole chains in groups

Changed (`scripts/cb-agents-dash.py`): a chain can only be in a group as a
whole, and it stays one accordion inside the group. `_chain_ids_for_step` /
`_chain_label_for_ids` / `_known_chain_names` now resolve chains from every
loaded job via the new `_chains_by_name()` instead of the visible
`ROW_CHAIN_HEADER` rows, so G / Ctrl-G on a step pulls in the whole chain in
the category / date / state / pr groupings and under a filter too (before,
only the one step moved there). `_fold_jobgroups` claims every step of a
chain for the first group holding any of them, and the new `_member_rows`
renders a chain inside an expanded group as a nested `ROW_CHAIN_HEADER`
(indent 1) with `ROW_CHAIN_STEP` rows at indent 2 — steps in step order, not
scattered by the open-first hoisting. New `_sync_chain_groups()` runs after
`_sync_chain_tiers()` on every reload and `_apply_state`, writing groups.json
so a step that starts into a grouped chain joins the group (first group
holding a sibling wins; other groups drop the chain; empty groups are
dropped). `row_indent` / `job_pr_row_parts` / the chain-header draw paths
handle indent 2; `_insert_tier_separators` skips every indented row;
`_group_id_at_cursor` walks back through the indented block to the group
header (so `n` inside a nested chain joins the group and ← on a shut nested
chain header collapses the group). The Ctrl-G picker lists a whole chain once
as `⛓ name (N steps)` and flashes "Added chain (N steps) to …". `?` help and
the guide updated.

Verified: `test_dash_groups.py` (155, +22 new: nested rendering in none /
category modes, whole-chain claim, step order, no separator inside a group,
category-mode G, Ctrl-G moving a chain, `_sync_chain_groups` reload cases,
`_group_id_at_cursor` / ← on nested chain rows), `test_dash_pr_grouping.py`,
`test_dash_nav.py`, `test_dash_group_picker.py`, `test_dash_devin.py`,
vitest project `cb-agents` (190). `--render` smoke on a scratch jobs dir: a
group listing only step 2 of a 3-step chain shows the whole chain nested
under the group header, in none and category grouping.

## Status - 2026-10-09 - step: group tier comes from the group only

Changed (`scripts/cb-agents-dash.py`): a job-group header is 🔥 / 📌 and
sits in the current / pinned tier only when the group record in groups.json
carries `current` / `pinned`. A member being current or pinned no longer
hoists or marks the header, so `c` / `p` / `+` / `-` on a header can now
visibly move a group out of the current or pinned tier (before, a current
member kept the header there whatever the group's own flag said).
`_jobgroup_header_row` reads only the group's flags; `prepare_rows` marks
members `grouped` and `_tier` sorts a grouped job in its group's tier,
ignoring its own flags, which is what places the header (the header sits at
its first member). `_propagate_chain_tiers` also spreads `grouped` /
`group_current` / `group_pinned` across a chain so an absorbed chain sorts
with its group. Members keep their own glyphs and the within-group order is
unchanged. Exceptions: the `state` grouping lists jobs flat, so `grouped` is
not set there and jobs sort by their own tier; PR pseudo-groups have no flags
of their own, so `_build_pr_group_rows` still derives header current / pinned
from members.

Verified: `test_dash_groups.py` (159; the two member-hoists-header tests
inverted, +4 new: current / pinned member leaves the header standard, `c` on
the header moves the group out of the current tier, chain step current does
not hoist the group, state grouping keeps own-tier order),
`test_dash_pr_grouping.py` (+1: PR headers still inherit member tier),
vitest project `cb-agents` 190/190.

## Status - 2026-10-09 - step: actions menu (.)

Changed (`scripts/cb-agents-dash.py`): `.` opens an Actions menu on the Jobs
and PRs tabs, a filterable command palette (the existing `_fuzzy_pick`) listing
every action that applies to the cursor row or the selection, each with its
hotkey; Enter runs it. The pure builders `job_action_entries(row, n_selected)`
and `pr_action_entries(row, targets)` return `(label, key, method, args)`
tuples, so the list follows the row kind (job, chain header, job group header,
expanded PR row, collapsible group header; PR, issue, PR-job row), job state
(Stop only while live, Archive only when finished) and the selection (bulk
list). `Dashboard._action_menu` builds the title, shows the picker and calls
the chosen method; Esc is silent. Footers gain `.=actions` and both help
tables document the key. The Jira tab and zombie mode are untouched.

`_fuzzy_pick(rank=True)` (used only by the menu) stable-sorts matches by `fuzzy_rank` (word prefix, then substring, then subsequence) so typing `pin` lands on "Toggle pin 📌"; other callers keep original order.

Verified: `test_dash_actions_menu.py` (26), `test_dash_nav.py` (36),
`test_dash_prs.py` (127), `py_compile`, vitest project `cb-agents`
`-t "actions menu"` 1/1.

## Status - 2026-10-09 - step: Ctrl-R redo in the vim prompt editor

Changed (`scripts/cb-agents-dash.py`): `VimEditor` gained a redo stack. `u` pushes
the current state onto it before popping undo, Ctrl-R (NORMAL mode) pops it back
(pushing onto undo without `_snap`), and any new change through `_snap` clears
it. An empty stack returns `"newest"`, which the host flashes as "Already at
newest change". `_edit_text` routes raw byte 18 and the CSI-u / modifyOtherKeys
form (`decode_csi_key == 18`) to the editor in NORMAL mode only; insert mode and
non-vim editors still ignore Ctrl-R.

Verified: `test_dash_editor_vim.py` (+4 engine tests, +4 host-loop tests incl.
the CSI-u form and the insert-mode no-op), `py_compile`, vitest project
`cb-agents` `-t "editor_vim"`.

Compromise: vim's `U` (line undo) and insert-mode Ctrl-R (register insert) are
not implemented.

## Status - 2026-10-09 - step: Settings control for the `g` grouping cycle

- [x] Settings → General has a "Grouping modes in g cycle" checklist (`_settings_group_cycle`, value shown via `group_cycle_summary`), backed by the same `pinned_group_modes` pref as the Group-by picker's ★ pins; `none` is always in the cycle. Help text updated; tests in `test_dash_group_picker.py`.
- [x] The Sort-by picker pins modes the same way: `p`/`t`/`*` toggles a ★ pin (pinned rows first under "Pinned" / "All" labels), saved as `pinned_sort_modes`; `s`/Tab then cycle only the pinned modes (`sort_mode_cycle`; `group` still needs the Group column, nothing pinned = every mode). Settings → General has a matching "Sort modes in s/Tab cycle" checklist (`_settings_sort_cycle`). Tests in `test_dash_sort_picker.py` and `test_dash_settings.py`.

## Status - 2026-10-09 - step: / search in the ? help overlay

Changed (`scripts/cb-agents-dash.py`): new pure `help_lines(sections, query)` flattens the help sections and, with a query, keeps only rows whose section/key/description contain every term (case-insensitive substring via `search_matches`, `-word` excludes) and drops emptied sections. `_show_help` uses it: `/` starts typing (prompt on row 2 with a match count), Enter keeps the filter (`filter: …`), Esc clears it (a second Esc closes), Backspace/Ctrl-U edit, arrows/PgUp/PgDn/Home/End still scroll while typing, other keys are ignored while typing. Footers mention `/ search`; all three tab help tables gained a `/` row under "Elsewhere".

Verified: `test_dash_help_search.py` (new), `test_dash_search.py`, `test_dash_jira_board.py`, `test_dash_jira_change.py`, `py_compile`, vitest project `cb-agents` `-t "help"`.

## Status - 2026-10-09 - step: vim mode only in multiline editors

Changed (`scripts/cb-agents-dash.py`): `_input_prompt` now passes `editor_mode="normal"` to `_edit_text`, so single-line edits (rename job/group/chain, new group, watch a ticket, Jira field edits, settings values) always use plain editing regardless of the vim pref. The pref still applies to the multiline editors (new-job prompt, Jira description, Jira comment). Settings label is now "Editor mode: vim keybindings in multiline prompts".

Verified: `test_dash_editor_vim.py` (+3 tests in `TestInputPromptIgnoresVim`), `test_dash_settings.py`, `py_compile`, vitest project `cb-agents` `-t "editor vim"`.

## Status - 2026-10-09 - step: tabs on their own row

Changed (`scripts/cb-agents-dash.py`): the `1:Jobs  2:PRs  3:Jira` tabs moved off the title row onto their own row (`TABS_Y`); counts/opts/RAM/Claude stay on `TITLE_Y`. Main-screen rows are now named constants (`TITLE_Y`, `TABS_Y`, `MSG_Y`, `HEADER_Y`, `SEP_Y`, `ROWS_Y`) used by `draw`, `_draw_jira`, mouse routing, PgUp/PgDn and `_clamp_scroll`, so everything below the tabs shifted down one row. `draw` records `_tab_spans` and `_on_mouse` switches tab on a click of a tab label (zombie mode has no tabs). Sub-screen pickers keep their own layouts.

Verified: existing y-offset tests moved to the constants (`test_dash_full_name.py` fixture height 12→13 to keep the same row capacity); new `TabRowTests` in `test_dash_jira.py` (tab row, zombie mode, click routing on Jobs and Jira); all dash `test_*.py` suites, `py_compile`, vitest project `cb-agents`.

## Status - 2026-10-09 - step: Settings toggle for job-group clustering

Changed (`scripts/cb-agents-dash.py`): Settings → General gained "Cluster jobs by their group" (`_settings_group_clustering`, value `on`/`off`), persisted in the dash prefs as `group_clustering` (default on; `_load_group_clustering`). Off makes every grouping mode treat job groups the way `state` already did: `prepare_rows(..., cluster_groups=False)` still stamps `group_name` / `group_current` / `group_pinned` but hands `None` to the row builders (no `_fold_jobgroups` headers) and leaves `grouped` False so tiers follow the job's own pin/current. New `group_column_shown(group_mode, cluster_groups)` drives both `_show_group_column` and `_load_view_mode`, so the Group column and the `group` sort key are available whenever clustering is off; turning clustering back on while sorted by group falls back to date (same as `_set_group_mode`). The `--render` CLI path reads the pref too. Help: the `S` rows mention group clustering and the "Job groups" section describes the toggle.

Verified: `test_dash_groups.py` (`ClusteringOffTests`), `test_dash_view_mode.py` (`GroupClusteringPrefTests` + group-sort-kept case), `test_dash_settings.py` (`GroupClusteringToggleTests`; row indices shifted for the new General item), `test_dash_group_picker.py`, `test_dash_pr_grouping.py`, `py_compile`, `--render` smoke, vitest project `cb-agents` `-t "settings"`.

- [x] Jobs tab: `<` / `>` (Ctrl-↑/↓ as alias) move the job, chain or group under the cursor within its importance tier (current > pinned > regular), switching to the new `manual` sort, which persists the order in `order.json` beside `pins.json` (`_action_move`, `_write_order`, `sorted_enriched_jobs`); tests in `test_dash_move.py`.

## 2026-10-09 state grouping: done + stopped share one section

Changed: in `./cb agents` with `group:state`, `stopped` jobs now sit under the
`done` section instead of their own. `state_section()` (driven by
`STATE_SECTION_MERGES`) is the key function for the state grouping; rows still
show each job's own state in the State column, and the section's collapse id
stays `state:done`. `failed` keeps its own section.

Verified: `test_dash_groups.py` (new: stopped jobs land under `done` with the
merged count, fold with `state:done`; section-order test updated).

## Status - 2026-10-09 - step: section headers selectable

Changed (scripts/cb-agents-dash.py): the category / date / state section
headers (`_section_header_row` with a group_id) are now selectable, so the
cursor lands on them and Enter/→/e/v toggle them like chain and job-group
headers; ← collapses the section from its header or from a top-level row inside
it and lands on the header (`_collapse_section`, `_section_id_at_cursor`).
Clicking a header moves the cursor to it; the cursor header draws reversed.
Space, copy and stop/archive/delete/pin ignore section headers
(`_get_action_ids` returns `[]`), and `_jump_cursor` does not count them. The
"No PR" header stays non-selectable. Actions-menu key label, menu title and a
"Section headers" help section updated.

Verified: test_dash_groups.py, test_dash_nav.py, test_dash_actions_menu.py,
test_dash_pr_grouping.py, test_dash_help_search.py, test_dash_move.py,
`npx vitest run --project cb-agents`.

## Status - 2026-10-09 - step: PRs section in Settings

Changed (scripts/cb-agents-dash.py): the Settings menu (`_action_settings`)
has a "PRs" section between General and Jira holding "Min PR link confidence"
and "Repo abbreviations", which used to sit under General. The Jira help's
`S` row lists the three sections. Jira item indices are unchanged; the
editor-mode and open-new-jobs rows moved up two.

Verified: test_dash_settings.py (row indices updated), test_dash_jira*.py,
test_dash_group_picker.py, test_dash_editor_vim.py,
`npx vitest run --project cb-agents` (settings tests green; the attach PTY,
editor-copy and Jira-client failures are sandbox-only).

## Status - 2026-10-09 - step: i = original prompt modal; Name column can show prompts

Changed (`scripts/cb-agents-dash.py`, `scripts/cb-agents-helper.py`): `i` on a job row opens a read-only scrollable modal (`_action_view_prompt`) with two sections, "Original prompt" and "Name"; `y` copies the prompt, q/Esc/←/h close, mouse off so drag-select works. Settings → General gained "Name column: given name / original prompt" (dash pref `name_display`, `"name"` default or `"prompt"`): in prompt mode `apply_name_display` relabels job rows (not chain/group headers) with `prompt_label` (first line of the prompt via `name_from_prompt`, re-prefixed with the row category) after `prepare_rows` / `_zombie_rows` / `--render` build them, stashing the stored name in `row["given_name"]`; the modal then leads with the name, and the actions-menu label flips to "View given name". Writers that persist a name (`_action_archive`, `_archive_devin_row`, `_action_rename` initial) read `given_name(row)` so the prompt line is never written to disk. Rows carry `intent` (enrich_job → `_make_job_row`); Devin sessions get it from `devin_first_prompt` in `list_devin_sessions` (now iterating the cursor so it stops at the first user-input node) via `devin_session_to_job`. `d` duplicate prefers `intent` over the transcript.

Verified: `test_dash_name_display.py` (new, 26 tests), `test_dash_devin_input.py` (+2, good-title test now asserts intent), `test_dash_full_name.py`, `test_dash_actions_menu.py`, `test_dash_help_search.py`, `test_dash_nav.py`, `test_dash_groups.py`, `test_cli_devin.py`, `py_compile`. `test_dash_settings.py` has 2 failures that are identical on the base commit (row positions after the group-clustering item).

## Status - 2026-10-09 - step: vim mode fixes

Changed (`scripts/cb-agents-dash.py`, `VimEditor` + `_edit_text`): word motions ported from vim's `fwd_word`/`end_word`/`bck_word`/`bckend_word` (empty lines are words, `dw`/`d2w` stop at end of line, new `ge`/`gE`); exclusive-linewise adjustment (`dw`/`db`/`d}`/`d{`) and the charwise-to-linewise rule for `d`; `G`/`gg` land on the first non-blank; counted `$` and `2dd`/`2yy`/`2cc`/`2>>` failing on the last line; `X`; visual `D X Y C S R`, counted `V2>`, cursor on the newline (`v$`, `vl`), `ip`/`ap` (switch to V-LINE), `J` line counting, linewise-register paste over a charwise selection; paste cursor/body fixes; `J` spacing rules, one undo per `NJ`, `gJ`; `f,` remembered even when it fails; bracket objects search forward on the line; `{ }` and `ip`/`ap`; `aw`/`iw` counts and indent handling; `gu`/`gU`/`g~` (motions, text objects, doubled); swallowed `"x`, `"_`, `m?`, `q?`, `@?`, `` `? ``, `'?`, `z?`, `Z?`, `[?`, `]?`; counted `i a I A o O`; `N.` replaces the count; `.` now repeats visual-mode operators; curswant for `j`/`k`; insert-mode Backspace/Ctrl-W go through the engine (one undo, `.`-aware); single-line mode never gets a newline. `_edit_text`: Ctrl-W / Alt-Backspace / Shift-Backspace are ignored outside INSERT (they edited without an undo snapshot), Shift-Space is `l` in NORMAL, arrow history recall snapshots like `j`/`k`. Also `>j`/`<j` shift by motion, `ygg`/`yk` move the cursor to the range start, `cb`/`dh` at the start of the buffer fail like vim, `S` honours its count, V-LINE `iw`/`aw`/quote/bracket objects switch to V. These supersede the earlier compromises about `.` and visual mode and about curswant.

Verified: `test_dash_editor_vim.py` (+103 tests: engine per section and `_edit_text` host loop), `tmp/vimprobe/fuzz.py` seeds 1-2 (0 failures), differential harness against real vim 9.1 (`tmp/vimprobe/diff_vim.py`: 5406 -> 1861 of 28458 cases differ; the rest are harness artifacts or the compromises below), vitest project `cb-agents` `-t "editor"`. One existing assertion changed: `jk` from column 2 now returns to column 2 (curswant) instead of column 1.

Compromise: sentence motions `(`/`)`, `dv`/`dV` motion forcing, `aw`/`iw` crossing lines and on empty lines, a visual `iw`/`aw` does not extend an existing selection, `ap` on trailing blank lines, `d2$` landing on an empty line, `de` on empty lines, `gu`/`gU`/`g~` doubled forms leave the cursor on the first line start (vim keeps its own column rule), `3J` on too few lines joins what exists, block visual, insert-mode Ctrl-R, counts on `ip`/`ap`, `gq`/`gw` swallowed.

## Status - 2026-10-09 - step: `w` explains why the cursor row didn't change

Changed (`scripts/cb-agents-dash.py`): `_action_toggle_full_name` now appends a hint from the new `_full_name_hint` when turning the mode on and the cursor row has nothing to expand: not a job row (or no rows) → "move to a job row to see its full name"; name cut at creation with no recovered `full_name` (e.g. Devin rows without an intent) → "this name was cut at creation and the full text wasn't recorded"; name already fits → "this name already fits; move to a [+] row to expand one". Overflowing rows keep the plain "Full names: on". Cursor-only semantics unchanged.

Verified: `test_dash_full_name.py` (+4 hint tests), `py_compile`, vitest project `cb-agents` `-t full_name`.
- [x] Ctrl/Cmd-arrow bindings for job moves were rejected as the primary keys: macOS grabs Ctrl-↑/↓ (Mission Control / App Exposé) and iTerm2 does not forward Cmd-arrows, so `<` / `>` are the keys and the Cmd (`[1;9A`) mapping was dropped.

## Status - 2026-10-09 - step: Run column (time actually working)

Changed: new `Run` column after Age (hideable, sortable via header click / `s`, listed
in the column picker) showing how long the agent has actually been working: the sum of
its turns, not time since creation. A turn starts at a user prompt and ends at the last
timestamped entry before the next prompt; the open (last) turn ends at `now` while the
job's live activity level is working, otherwise at its own last entry, so waiting on
you never counts. Claude: `transcript_turns` (incremental JSONL parse, cached per path
by offset + `(mtime, size)`); Devin: `devin_transcript_turns` (steps with
`source == "user"` start turns). Chain / job-group headers show the sum of their
members. No transcript renders `-`. Computed in `build_live_map` via
`build_run_map`, deliberately outside `job_activity` so `agents-cli list` / `zombies`
do not pay the parse cost. Help overlay explains the column.

Basis (measured): slash-command launches (`<command-message>…<command-name>`) are real
turn starts, so SKIP_PROMPT_PREFIXES filtering is not reused; tool_result user entries,
`isMeta` and `isSidechain` entries only extend the open turn. First full pass over 282
jobs takes ~2 s off-thread; later polls only read appended bytes (~0.1 s).

Verified: `test_dash_activity.py` (+turn parsing, job_run_secs, format, dash wiring),
`unit.test.ts` header / hit-test / row-alignment updates, `test_dash_pr_links.py`
hidden-column offset, `test_dash_devin.py`, `test_dash_nav.py`; real-data smoke over
all current jobs incl. Devin sessions.

Compromise: up to `ACTIVITY_WINDOW_SECS` (90 s) over-count per turn, because the open
turn is extended to now while the job still reads as working. Silent harness-side
waits with no transcript entry (e.g. a long bash tool call) count only while the tool
shell / cpu evidence keeps the level active.

## Status - 2026-10-09 - step: ⌥←/⌥→ in the vim prompt editor

Changed (`scripts/cb-agents-dash.py`, `_edit_text`): the vim-mode rule that replays a batched "Esc + NORMAL keys" sequence one key at a time now exempts `ESC b/f/B/F` (iTerm2's ⌥←/⌥→), like it already did for ⌥⌫ and ⌥⏎. Before, ⌥← dropped the editor into NORMAL (so →/⇧→ then stopped one short of the line end) and a second ⌥-arrow in NORMAL was read as Esc and cancelled the new-job prompt.

Verified: `test_dash_editor_vim.py` (+3 in `TestBatchedEscape`), `py_compile`, vitest project `cb-agents` `-t "editor vim"`.

## Status - 2026-10-09 - step: queued-after-job chains (queue.json + chain editor)

Added (`scripts/cb-agents-helper.py`, `scripts/cb-agents-dash.py`): jobs that run only after other jobs finish. Entries live in `~/.claude/jobs/queue.json` (`id`, `after` list, `backend`, `category`, `name`, `prompt`, `cwd`, `group_id`, `paused`, `error`); a detached pid-locked `cb agents-cli queue-watch` (spawned by the dash whenever something is pending) polls every 5 s and launches an entry once every parent is finished. Finished = Claude `done` / `stopped` / `output` written, Devin session stopped, or idle and unchanged for 2 min (`blocked` is waited on). A `failed` parent holds the entry with `parent <id> failed`; a missing parent with `parent job not found`. Devin works on both ends (parent lookup via `sessions.db`, child launched through the detached tmux path).

Dash: `A` queues a Devin session after the cursor job (or after every selected job / queued row), Ctrl-Alt-A a Claude job; `↳ queued` rows sit under their first parent (siblings = parallel, nested = sequential). On a queued row: Enter launch now, `x` remove (selection ok), `p` pause/resume (selection ok), `<`/`>` reorder siblings, `}`/`{` nest / un-nest, Ctrl-R rename, `i` edit prompt, `v` view, `B` switch Claude ↔ Devin, Space select. `C` opens the chain editor (full-screen tree with the same edits; `a`/`c` add steps, Tab/Shift-Tab nest). CLI: `agents-cli queue [--rm|--pause|--resume ID] [--json]`; `doctor` reports orphaned / failed entries.

Verified: `tests/cb-agents/test_dash_queue.py` (136), `test_dash_actions_menu`, `test_dash_help_search`, `test_dash_move`, `test_dash_nav`; `--render` and `agents-cli queue` against a temp jobs dir. Not yet run through a real terminal: the chain editor and the `}`/`{`/Ctrl-Alt-A chords.

## Status - 2026-10-09 - step: Z pauses / resumes jobs

Changed (`scripts/cb-agents-helper.py`, `scripts/cb-agents-dash.py`): `Z` freezes the job under the cursor or the selection with SIGSTOP and resumes it with SIGCONT. "paused" is derived from `ps` (stat starting with `T`, new `stopped` flag in `read_process_table`), never stored, so it survives dash restarts. Pause targets (`pause_targets`): Claude = the children of the daemon's `bg-pty-host` (the session subtree; the host keeps running), Devin = the `devin` frontend's whole tree (the `devin acp` lock holder when orphaned). A paused job gets activity level / state `paused` (blue, sorted after running, not a zombie), and a queued dependent keeps waiting on a paused parent. `Z` on a mixed selection pauses the running rows; once all are paused it resumes them. Enter / K / x on a paused job resume it first (a frozen process ignores `claude stop` / SIGTERM and shows a dead attach screen). CLI: `agents-cli pause <id>…` / `resume <id>…` (`pause_resume_ids`).

Basis (measured): freezing the whole tree including the pty host stopped the daemon's heartbeat; after ~2m10–2m30s the daemon killed the frozen processes and re-hosted the session on a new pid (roster pid changed, in-flight turn lost, session back at an idle prompt). Freezing only the pty host's children with the host running: no respawn in 3.5 min, `claude agents --json` kept working, SIGCONT brought the session back, and `claude stop` then returned in 0.45 s.

Verified: `test_dash_pause.py` (new), `test_dash_activity.py` (+stat column, pause targets / tree order / paused level), `test_dash_queue.py` (paused parents), `test_dash_devin.py`, `test_dash_actions_menu.py`, `test_dash_help_search.py`, vitest project `cb-agents`; real smoke on a throwaway `claude --bg` job (`tmp/pause-smoke.log`): host `S`, session subtree `T`, `list` shows `paused`, roster pid unchanged after 150 s, resume restores `S`.

Compromise: an API request that was mid-stream during a long pause is dead on resume and relies on the backend's own retry. Devin pause was checked structurally only (frontend / backend tree, unit tests), not over a long pause.

## Status - 2026-10-09 - step: sorting in the actions menu (.)

Changed (`scripts/cb-agents-dash.py`): the `.` Actions menu can be re-sorted with Tab, the same gesture as the group picker: `ACTION_MENU_SORTS = ("menu", "name", "key")` — `menu` is the hand-written builder order, `name` label A→Z, `key` by hotkey via `hotkey_sort_key` (base key first so `g`, `G` and `Ctrl-G` sit together, lower before upper, unmodified before modified, named keys such as Enter / ← after every single-character key). `sort_action_entries` is the pure ordering; `_fuzzy_pick` gained `sort_modes` / `sort_mode` / `sorter` / `on_sort`: the sorter sets the base order before filtering, so with a query the `fuzzy_rank` tiers still win and the sort only orders within a tier; a dim ` sort: … (Tab switches to …)` line sits under the query bar and Tab keeps the cursor on the same entry across the re-sort. Other `_fuzzy_pick` callers are untouched (Tab stays ignored there). The mode is `action_menu_sort` in the dash prefs (`_load_action_menu_sort` / `_save_action_menu_sort`, default `menu`, unknown values fall back) because opening a job relaunches the dash. Both help tables' `.` rows mention it.

Verified: `test_dash_actions_menu.py` (38: `SortEntriesTests`, `ActionMenuSortPrefTests`, `SortPickerTests` with `DASH_PREFS_FILE` patched to a tempfile), `test_dash_group_picker.py` (32), `test_dash_pr_links.py` (47), `test_dash_view_mode.py` (18), `py_compile`, vitest project `cb-agents` `-t "actions menu"`. Not yet opened in a real terminal.

## Status - 2026-10-09 - step: PR #27 review findings

Devin Review findings on [PR #27](https://github.com/cloudbeds/ai-workspace/pull/27), all in `scripts/cb-agents-dash.py` unless noted, with the commit that closed each:

- [x] Older Slack review requests disappear - `_sync_channel` advanced `last_ts` past unread pages - `d7809de`
- [x] Same-size Devin updates lose PR links - `scan_transcript_pr_urls` skipped rewrites that kept the byte size - `d7809de`
- [x] Jira settings hidden on short terminals - Settings rows drawn under the footer, selectable but invisible - `d7809de`, `6e1b194`
- [x] PR-group actions fail silently - group actions offered on PR pseudo-group headers - `3737c28`
- [x] Selected PR actions target the wrong row - PR actions acted on the cursor job instead of the selected PR - `3737c28`
- [x] Issue rows offer unusable job linking - "Link a job" offered for an issue-only selection - `3737c28`
- [x] Undated jobs refuse to stay collapsed - `_persist_collapsed_sections` dropped the `(no date)` fold - `acb723b`
- [x] Page keys stall on seven-row terminals - PgUp / PgDn passed 0 to `_move_cursor` - `acb723b`
- [x] Saved order ignored in rendered output - `--render --sort manual` omitted `manual_order` - `acb723b`
- [x] PR batches stop after one job - `open_new_jobs` handed off during the first `_launch_job` of a batch - `638a331`
- [x] Hidden Group column remains sortable - `_show_group_column` now honours `hidden_columns`
- [x] Repeated insert drops the wrong character - `_restart_insert_if_moved` resets the typed buffer when the cursor moves inside an insert

Review thread (`scripts/cb-agents-helper.py`, `launch_queued`): the queue watcher and the dash both wrote `aiw-agents-meta.json` and `groups.json` whole with plain `open(..., "w")`, so a timer reload mid-write could raise `JSONDecodeError` and a dash save could drop the watcher's category / group membership.

- [x] `save_sidecar` / `write_groups` write tmp + `os.replace`; `meta_lock(jobs_dir)` (flock on `meta.lock`, same shape as `queue_lock`) wraps the watcher's writes in `launch_queued` and `add_job_to_group` - `89e9f97`
- [x] Dash writes go through `_save_sidecar` / `_save_groups`, which re-read under the lock and fold in entries added since the last `reload()`; `_sidecar_seen` / `_groups_seen` snapshots keep the dash's own pops and ungroups from being resurrected - `9ebccc2`, `b66faa6`

Verified: `test_dash_queue.py` (tmp-file / round-trip, lock held across both watcher writes), `test_dash_groups.py` (`SharedMetaWriteTests`: merge, deletion respected, group merge, rename adopts merged jobs, removal respected), vitest project `cb-agents` (197) - `72ac16f`, `ff33d24`.

## Status - 2026-10-10 - step: Username setting

Changed (`scripts/cb-agents-dash.py`, `scripts/cb-agents-helper.py`): Settings
(`S`) gets a first "Username (GitHub / Slack handle)" row showing the saved
value (or "not set"). Enter prompts (Esc cancels, blank clears) and saves
`username=` into the workspace `.env` (honours `CB_AGENTS_ENV_FILE`), also
filling `github_username=` when that is unset. New helpers `write_env_values`
(in-place dotenv update, comments/other keys untouched, new files mode 0600),
`username`, `save_username`. `.env.example` and CLAUDE.md updated.

`scripts/setup/setup.sh` `setup_env` now updates `.env` in place via
`env_get`/`env_set` (`scripts/setup/_env-utils.sh`) instead of rewriting it
with four keys, so existing keys and comments survive; it also prompts for
`username` and `slack_user_id`. Tests: vitest project `setup-env`.

Verified: `test_dash_username.py` (new), `test_dash_settings.py` (indices
shifted for the new first item).

## Status - 2026-10-14 - step: Slack review channels setting

Changed (`scripts/cb-agents-dash.py`): Settings › PRs gets a first "Slack review channels" row (value: the active channels, `(from .env)` while no pick is saved). It opens a checklist of the channels you are in, fetched once per dash run with `list_slack_channels` (`users.conversations`, Ctrl-R refetches); Space / Enter toggles and saves at once, typing filters, `+` adds a name / ID by hand, and leaving after a change starts a PR fetch. The pick is the `review_channels` dash pref; `review_channel_config` prefers it when it is a list (an empty list means none) and falls back to `CB_AGENTS_REVIEW_CHANNELS`. `fetch_all_prs` calls `prune_unlisted_channels` so a deselected channel's requests and threads stop feeding "Assigned to me". Help overlay, `.env.example` and CLAUDE.md updated.

Verified: `test_dash_prs.py` (`ReviewChannelPrefTests`, `ListSlackChannelsTests`, `PruneUnlistedChannelsTests`, fetch_all_prs prune), `test_dash_settings.py` (`ReviewChannelsScreenTests`, section row indices), `py_compile`. Not yet opened in a real terminal.

Compromise: the directory only lists channels you are a member of (and not archived); other channels need `+`. A channel typed by hand that is not in that list is shown as `not in your Slack channel list`.

## Status - 2026-10-14 - step: Settings menu type-to-filter

Changed (`scripts/cb-agents-dash.py`): Settings (`S`) is fuzzy-searchable. Typing filters the rows (new pure `filter_settings_items(sections, query)` beside `fuzzy_rank`: subsequence match on "section label", so `jira` lists every Jira row, ranked with `fuzzy_rank` so `model` lands on "Claude Code model" rather than "Grouping modes in g cycle"). With a filter the menu is a flat list with a dim `Section ›` breadcrumb per row; empty filter keeps the sectioned layout. Enter runs the row and keeps the filter (values re-read as before); Backspace edits, Ctrl-U clears, paste appends; Esc clears the filter first and leaves on the second press; `q` leaves only while the filter is empty, otherwise it is typed. Row 2 shows ` > query  N match(es)`, footer switches per mode. Help rows for `S` mention "type to filter".

Verified: `test_dash_settings.py` (`FilterSettingsItemsTests`, `SettingsFilterUiTests`; 30 OK), `test_dash_help_search.py`, `py_compile`. Pre-existing failures elsewhere in the vitest `cb-agents` project (`test_dash_devin.py` `--respect-workspace-trust`, `test_dash_group_picker.py` title click) fail identically on the base commit and are unrelated.

## Status - 2026-10-14 - step: models / effort, top bar, quit confirm, Devin launch fixes, Jira credentials

Recorded from the day's dashboard jobs ("Model setup", "Claude Code jobs in cb agents", the Devin "Still starting" launch failure, "Fix new Devin group jobs appearing at bottom of list", "Change Escape behavior … exit prompt", "SHIFT-ENTER FIX", "Jira tab issue", "allow fuzzy-searching the Settings menu", "Add PRs tab setting to select Slack channels", "Merge todo-devin-integration.md"). Checklist entries with commit hashes live in the TODO sections above: Models and effort, Top bar, Hotkeys (quit confirm, picker paging), New jobs (Shift-Enter under kitty keys), Settings (type-to-filter, Jira credentials, Slack review channels), Devin integration › Dashboard (`--respect-workspace-trust false`, placeholder rows inside their group) and Misc (Devin todo merged in).

Changed (`scripts/cb-agents-dash.py`, `scripts/cb-agents-helper.py`, `scripts/cb-bg`): model / effort resolution helpers (`_get_model`, `_get_effort_level`, `_get_devin_model`, `_set_*`), `CLAUDE_MODELS` / `DEVIN_MODELS` / `FUSION_*` picker data, `_model_picker`, `_fusion_picker`, `_action_pick_job_model_effort` (Ctrl-O), `_topbar_items` / `_topbar_focus`, `_confirm_quit`, `_push_kitty_keys` / `_pop_kitty_keys` / `decode_alt_key`, `_input_prompt(mask=…)`, `save_jira_credentials`, paging keys in `_fuzzy_pick`, `DEVIN_DEFAULT_ARGS`.

Verified: `test_dash_settings.py` (Model section rows, Jira credentials row indices), `test_dash_jira_credentials.py` (new), `test_dash_editor_keys.py` (new), `test_dash_groups.py` (Devin placeholder in group; q and bare Esc confirm), `test_dash_jira_board.py` (q confirm on the Jira tab), `unit.test.ts` wiring. No dedicated suite yet for the model pickers, the Fusion sub-picker, top bar focus or the `--respect-workspace-trust false` launch argv - covered by `py_compile` and manual use only.

Still open from these jobs: nothing - every prompt landed. Follow-ups worth a ticket: unit coverage for `_model_picker` / `_fusion_picker` / top bar focus; `DEVIN_MODELS` is a hand-copied list from `devin models list` and will drift.

## Status - 2026-10-14 - step: Ctrl-S prompt stash in Devin jobs

Changed (`scripts/cb-agents-attach.py`, new `scripts/cb-agents-stash-editor.sh`, `tests/cb-agents/fake-devin.py`): Devin has no prompt stash, so `DevinGate` emulates Claude Code's Ctrl-S. With text in the prompt it sends Ctrl-G; Devin's editor is the wrapper script (injected as `VISUAL`/`EDITOR` through `devin_child_env`), which copies the draft to a temp dir and truncates the file so Devin keeps its draft; the gate then empties the prompt (`clear_keys`: Ctrl-U/Backspace, Ctrl-K/Delete). Ctrl-S on an empty prompt (idle or busy placeholder) pastes the stash back (`restore_keys`: one bracketed paste per line joined by Ctrl-J). Input during the hand-off is queued; a 3 s timeout releases it. `supervise` now writes all bytes of a send. `CB_AGENTS_DEVIN_STASH=0` disables it and `CB_AGENTS_STASH_ROOT` relocates its temp dir. Docs: module docstring, dash open-job docstring, CLAUDE.md table.

Verified: `test_attach_gate.py` (`ClearRestoreKeysTest`, `DevinChildEnvTest`, `DevinGateStashTest`, `StashEditorScriptTest`), `integration_attach.py` scenario 15 `devin-tmux-stash` (draft stashed, restored, never submitted, temp dir removed) against the extended fake. Not tried against the real Devin binary in this step.

Compromise: tmux only (needs the screen read; without it Ctrl-S is forwarded). Reading the draft goes through Devin's Ctrl-G, so the screen repaints once. Restoring a very long stash is many keystrokes. A future native Devin Ctrl-S binding would be shadowed only when the prompt has text or a stash exists.

## Status - 2026-10-14 - step: Devin Shift-Enter in tmux, model display names, Atlassian tokens link

Changed (`scripts/cb-agents-attach.py`, `scripts/cb-agents-tmux.conf`, `scripts/cb-agents-dash.py`): three fixes that landed between the "models / effort" and "Ctrl-S stash" entries and had no log line. (1) Shift-Enter in a tmux-hosted Devin session arrived as plain Enter because tmux never answers Devin's kitty keyboard query, so `extended-keys on` stayed off; the conf and `open_in_tmux` (for a server already running) force `extended-keys always` / `extended-keys-format csi-u`. (2) `model_display_name` renders Devin and Fusion ids readably (`Fusion (Opus 5.5 High + Sonnet 5.5)`) instead of the raw slug, with sidekick slugs matched before primary prefixes. (3) The Jira credentials prompt opens `id.atlassian.com/manage-profile/security/api-tokens` in the Chrome window that already has an Atlassian tab, so the token can be created without hunting for the logged-in profile. Checklist entries: Devin integration › Attach supervisor, Models and effort, Settings.

Verified: `test_dash_devin.py` (tmux option order + real-tmux conf check), `unit.test.ts` for the credentials flow (`216f5e1`); the model-name mapping and the Chrome AppleScript were exercised by hand only.

## Status - 2026-10-14 - step: boxed tabs, bare cursor keys, settings paging, 5-row jumps

Changed (`scripts/cb-agents-dash.py`): the tab strip became three boxed rows (`TABS_TOP_Y` / `TABS_Y` / `TABS_BASE_Y` = 0 / 1 / 2) with the counts and RAM on the base rule and the models row at `MODELS_Y = 3`, so every click target in the top area is at least three cells tall; `JUMP_ROWS` dropped from 10 to 5 and every help string reads the constant. Arrow keys were dead in the prompt editor under the kitty protocol the editor pushes (normal-mode `CSI A-D`, which terminfo lacks): `decode_bare_key` / `_BARE_KEY_SEQS` now cover them plus SS3 arrows, Home / End variants and Delete, in the dashboard loop and both editors. The Settings picker gained PgUp / PgDn (visible window), Shift-arrows (5) and Home / End. Checklist entries: Top bar, Hotkeys, Settings.

Verified: `test_dash_editor_keys.py` (bare CSI / SS3 arrows, Home, End, Delete in both editors), `test_dash_jira.py` (tab-row ordering, `TABS_Y` click spans), `test_dash_jira_board.py` / `test_dash_full_name.py` / `test_dash_name_display.py` row shifts, `test_dash_settings.py` jump keys, `py_compile`.

## Status - 2026-10-14 - step: shared menu_nav across every menu, picker and viewer

Changed (`scripts/cb-agents-dash.py`): a single `menu_nav(ch, sel, count, page, vi=False)` replaces the per-menu ↑/↓ branches and adds Shift-↑/↓ (`JUMP_ROWS`), PgUp / PgDn, Home / End (and j/k where a view already had them) to the destination, log, status and process views, the group / effort / model / tag / colour / Jira-columns pickers and the remaining list pickers. Escape handling is centralised too: `decode_escape_key` runs the three decoders in order and `_escape_key` returns 27 / keycode / -1, so a lone Esc, a decodable chord and an unknown sequence are told apart the same way everywhere; the zombie view used to treat an undecodable sequence as Esc and close. Help overlay carries the one-line summary. Checklist entries: Hotkeys.

Verified: `test_dash_menu_nav.py` (new: `MenuNavTests`, `DecodeEscapeKeyTests`, `EscapeKeyTests`, `ZombieKeyTests`, `GroupModePickerNavTests`, `StatusMenuNavTests`, `SettingsColumnsNavTests`), `test_dash_help_search.py`, `test_dash_group_picker.py` reworked for the shared path, `test_dash_nav.py` fixture wiring, `py_compile`. Not every converted view was opened in a real terminal.

## Status - 2026-10-14 - step: sort / group boxes on the Jobs tab, models row only where it applies

Changed (`scripts/cb-agents-dash.py`): the Jobs tab's `sort:` / `group:` labels moved off the tabs row into two boxes attached to a new rule above the table, so the controls read as part of the table they describe; both are clickable and keyboard-focusable (`_view_focus`: ↑ from the first row, ←/→, Enter opens the picker and keeps focus, ↑ again reaches the models row). Sort has a picker modal of its own now (`_action_pick_sort_mode`, hotkeys 1-9/0, `SORT_MODE_DESCRIPTIONS`, `group` only while the Group column is shown). The three extra rows are paid only on the Jobs tab: `TableLayout` + `_layout()` select `JOBS_LAYOUT` (8 / 9 / 10) or `PLAIN_LAYOUT` (5 / 6 / 7) for PRs, Jira and the zombie view, and every drawer / hit-test uses `lay.header_y` / `lay.sep_y` / `lay.rows_y` instead of the module constants. The models row is drawn, and `_topbar_items` populated, only on the Jobs tab. Checklist entries: Top bar.

Verified: `test_dash_sort_picker.py` (new, 9), `test_dash_view_focus.py` (new, 10 incl. Enter keeps focus on the box), `test_dash_jira.py` (models hidden on PRs / Jira, layout constants, mouse rows), `test_dash_group_picker.py`, `test_dash_jira_board.py`, `unit.test.ts`. The Jira tab was frame-dumped afterwards for the redesign plan below (`tmp/jira-frame-dump.py`, local).

Compromise: the Jobs table starts three rows lower than before (row 10), which costs three job rows on an 80×24 terminal; the Jira redesign plan proposes its own layout rather than inheriting this one.

## Status - 2026-10-14 - step: hold Devin output during the stash round-trip

Changed (`scripts/cb-agents-attach.py`, `tests/cb-agents/fake-devin.py`): Devin writes a bare `ESC[2J` before it spawns the editor for Ctrl-G, which the stash emulation let through, so each Ctrl-S blanked the pane for a frame. `DevinGate` now buffers output while `stashing`, keeps buffering after the clear keys until the redraw has been quiet for `quiet_s` or `DEVIN_STASH_SETTLE_S` (1 s) has elapsed, and releases everything in one write through `_finish_stash`; the empty-stash, oversized-hold and timeout paths all go through the same release. The fake Devin emits the clear so the test sees the real byte stream. Checklist entry: Devin integration › Attach supervisor.

Verified: `test_attach_gate.py` `DevinGateStashTest` (`test_tick_collects_stash_clears_then_releases_after_settle`, `test_settle_cap_releases_without_output`, `test_timeout_releases_held_output`, `test_oversized_hold_during_stash_is_flushed`, `test_output_held_while_stashing`), `integration_attach.py` scenario 15. Still not tried against the real Devin binary.

## Status - 2026-10-14 - step: paste-again-to-expand in Devin jobs

Changed (`scripts/cb-agents-attach.py`, `tests/cb-agents/fake-devin.py`): second half of the Claude Code prompt-editing parity work after Ctrl-S. Devin has no "paste again to expand", so pasting the same block twice stacked two `[Pasted text #N +M lines]` chips. `DevinGate.on_input` now splits input around bracketed pastes and Devin's Ctrl-V, assembling each paste whole before any key logic runs; `_on_paste` / `_on_clipboard_paste` remember the text, and `_expansion` swaps the chip for the typed text when the same text comes back with a chip right before the cursor (`PASTED_CHIP_RE`, both the `+M lines` and `(N chars)` forms; the screen read is the existing `capture-pane`, the cursor is `pane_cursor`). Anything it cannot verify (no tmux, unreadable cursor, cursor not after a chip, different text) is forwarded untouched. Checklist entry: Devin integration › Attach supervisor.

Verified: `test_attach_gate.py` (`DevinGatePasteTest` 13, `ClipboardTextTest` 2), `integration_attach.py` scenario 16 against the extended fake (bracketed and Ctrl-V variants each collapse then expand). Not tried against the real Devin binary.

Compromise: expansion re-types the text, so a very long paste is many keystrokes and a chip Devin renders differently from `PASTED_CHIP_RE` will not be recognised; `last_paste` is one entry deep, so A, B, A does not expand.

## Status - 2026-10-14 - step: PRs tab items closed, Jira tab redesign plan

Housekeeping: the four open PRs-tab items were already shipped and are now ticked - CI / review / conflict / unresolved-thread glyphs per PR (`d4a34a0`), background fetch with an on-disk cache (`8cc40c1`), `./cb prs` (`e63fba3`), and the `⟳`-marker idea superseded by the PR↔job link cache. The only unchecked line left in this file is the conditional attach hand-off follow-up under "2026-10-09: blank transcript on attach", which has not recurred.

`docs/todos/todo-agents-jira-tab-redesign.md` (`be46fa4`) is the plan for the Jira tab's screen and navigation: frames captured at 200×50 / 120×40 / 80×24 from the real cache, seven observations (blank rows, seven equal 24-cell columns, truncated summaries, per-column heights, equal weight for Done / Other, orphan `(no PRs or jobs)` lines, unusable 1-line mode), the proposed layout and golden-frame tests. Nothing in it is built. Its observation A was taken just before `ff23012` wired `_layout()`, so the Jira board now draws from row 5 again and that row is stale; the rest stands.

Follow-up (same step): `DevinGate` also emulates Claude Code's "paste again to expand". It remembers the last paste (bracketed, assembled across reads and opaque to the ← / Ctrl-S logic, or Devin's Ctrl-V read through `clipboard_text`, `CB_AGENTS_CLIPBOARD_CMD`, default `pbpaste`); when the same text arrives with a `[Pasted text #N …]` chip right before the cursor (`pane_cursor` + `chip_before_cursor`, wrap-aware) it backspaces the chip and re-types the text via `restore_keys`. Verified: `DevinGatePasteTest`, `ClipboardTextTest`, integration `devin-tmux-paste-expand`. Compromise: tmux only; the clipboard is read when Ctrl-V is pressed, so a clipboard that changes between press and Devin's own read could mismatch (then the chip is simply not expanded).
