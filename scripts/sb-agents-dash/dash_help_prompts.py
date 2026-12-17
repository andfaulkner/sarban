# Part of scripts/sb-agents-dash.py: help tables, prompt view, prompt history, text modal.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashHelpPromptsMixin:
    # ── Help overlay ──────────────────────────────────────────────────

    HELP_TABS = [
        ("Tabs", [
            ("1 / 2 / 3 / 4", "Jobs tab / PRs tab / Jira tab / Docker tab"),
            ("[ / ]", "Previous / next tab"),
            ("↑ (at the top)", "Focus the tab strip; ← / → pick a tab, Space / Enter switch to it, ↓ / Esc leave"),
        ]),
    ]

    HELP_PRS_SECTIONS = [
        ("PRs", [
            ("↑ / ↓", "Move cursor"),
            ("Ctrl-D / Ctrl-U", f"Jump {JUMP_ROWS} PRs down / up (Shift+↓/↑)"),
            ("PgUp / PgDn", "Page up / down"),
            ("Home / End", "Jump to first / last PR"),
            ("Enter / o / click", "Open the PR in the browser"),
            (".", "Actions menu for the selected PR(s) — or the job row under the cursor — with hotkeys; type to filter, Tab sorts by menu order / name / hotkey, Enter runs it"),
            ("O", "Open every PR awaiting your review (confirms first)"),
            ("R", "Dispatch an AI review job (/review-pr if installed, else /code-review) — confirms first"),
            ("n", "New job to fix the PR (/fix-pr-checks if installed): one PR opens the prompt editor pre-filled, a selection confirms and launches one job each; the job is linked to the PR (category FIX when registered)"),
            ("U", "Fix the PR until clean (/fix-pr-loop): loops over failing checks, review threads and a self-review until everything is green and resolved, asking in-session when something is ambiguous. Launches a Claude job (the skill is symlinked into .claude/skills); the . menu's 'as Devin' entry launches a Devin session instead. One PR opens the prompt editor pre-filled, a selection confirms and launches one each; linked to the PR (category FIX when registered)"),
            ("y", "Copy PR URL(s)"),
            ("s", "Open the PR's Slack review thread (💬 = one is known)"),
            ("v / click 💬", "View the PR's Slack review thread in a modal and reply from its chat box: Enter / a opens the reply editor (Enter sends, Shift-Enter newline, Esc discards); r refreshes, o opens it in Slack, y copies the link. Posts with your Slack user token (chat:write)"),
            ("d / click ±", "Review the PR inline: unified diff with the review threads under the lines they're on; ↑/↓ move a row cursor through the diff, n/p jump it between threads, ]/[ between files, Enter/e expands or collapses the current thread ([+]/[-] button is clickable), E toggles all, a replies in a mini chat box (Enter posts via gh, Shift-Enter newline, Esc discards), x resolves/reopens the thread, F / D launch a Claude job / Devin session pre-filled to address the current thread (prompt editor opens; job linked to the PR, category FIX when registered), U launches /fix-pr-loop for the whole PR (fix until clean), r refreshes, o opens in the browser, A approves (when you haven't yet)"),
            ("A", "Approve the PR under the cursor (optional comment; refused when you authored it or already approved) — also A inside the diff modal"),
            ("Space", "Select PRs for O/R/n/U/y/s and the pin keys"),
            ("", "Checks column: ✓ / ✗ / ● CI passed / failed / running · A / C / R review approved / changes requested / required · ! merge conflict · N⚑ unresolved review threads · green = mergeable, red = needs work, yellow = CI running"),
            ("/ or f", "Filter by repo, title, author or #number (-word excludes)"),
            ("r", "Re-fetch from GitHub (runs in the background)"),
            ("", "Shows the last fetched list instantly (~/.claude/aiw-agents-prs.json); a fresh fetch replaces it when it lands"),
            ("", f"(auto re-fetch every {PR_REFRESH_SECS}s; SB_AGENTS_PR_REFRESH_SECS overrides, 0 = off)"),
            ("", "Sections: My PRs, Assigned to me (issues), Review requested, Wider scope (involves you, deduped)"),
            ("", "Slack threads: any PR URL posted in the channels picked in Settings › PRs › Slack review channels (default: SB_AGENTS_REVIEW_CHANNELS in .env) (review-request posts win over plain mentions); kept in aiw-agents-slack-reviews.json and on the PR row in aiw-agents-prs.json"),
        ]),
        ("Prioritise", [
            ("!", "Toggle active (⭐, highest priority, hoisted above current)"),
            ("c", "Toggle current (🔥, hoisted to the top section)"),
            ("t or p", "Toggle pin (📌, hoisted to the top section)"),
            ("+ / -", "Promote / demote: regular → pinned → current → active"),
            ("", "Stored by URL in pr-pins.json next to pins.json; pins for PRs that disappear from GitHub are dropped on the next fetch"),
        ]),
        ("Linked jobs", [
            ("e / E", "Expand / collapse the jobs linked to a PR / to all PRs (toggles)"),
            ("←", "Collapse the PR's jobs (never expands)"),
            ("Enter / o / click", "On a job row: open the job in Claude (← returns here)"),
            ("v", "On a job row: peek at its transcript"),
            ("L", "Link a job to the selected PR(s) (fuzzy picker; ✓ = linked, Enter toggles); on a job row: unlink it"),
            ("", "Links come from: L, a PR URL or repo#N in the job's name or prompt, and PR URLs the job itself typed or ran (never tool output)"),
            ("", "Manual links and removed auto links are the prLinks / prUnlinks lists in aiw-agents-meta.json"),
            ("", "Scanned URLs are cached in ~/.claude/aiw-agents-pr-links.json (SB_AGENTS_PR_LINKS_CACHE overrides)"),
        ]),
        ("Dashboard", [
            ("S", "Settings, by category: PRs (first on this tab), Filters, Sort & group, Columns & tags, Opening jobs, Prompt editor, Model, Account; type to filter"),
            ("m", "Memory by process, or by app (Tab)"),
            ("?", "This help"),
            ("/", "Search these shortcuts (-word excludes); Enter keeps the filter, Esc clears it"),
            ("K", "Find a key in this help: press K, then the key (or click), and only what that key does stays listed. key:x in the / search does the same by name (key:ctrl-r, key:enter, key:click; key:k is not key:K)"),
            ("q / Esc / Ctrl-C", "Quit (asks for confirmation)"),
        ]),
    ]

    # Panel keys; shown in the Jobs help and appended to the other tabs' help.
    HELP_PANEL_SECTION = ("Side panel", [
        ("", "Runs when ./sb agents starts in its tmux host (the default with tmux 3.2+; "
             "SB_AGENTS_PANEL=0 turns it off): a job opens in a pane on the right and "
             "the job list stays live on the left"),
        ("Enter / → / click", "Open the job in the side panel (full screen when Settings › "
                              "Open jobs in says so); on the open job's row, move to the panel"),
        ("O", "Open the job full screen; on the open job's row, toggle full screen"),
        ("o / click ▶ open:", "Go to the open job's row, unfolding the chain, group or section "
                              "that hides it"),
        ("← on the open row", "Close the panel; in the job, ← at an empty prompt closes "
                              "it too and lands on its row"),
        ("Tab", "On the Jobs tab: move to the job in the side panel. In the job Tab "
                "is the job's own key, so the keys below bring you back"),
        ("Shift-Tab", "Off by default, so it reaches the job (Claude uses it to cycle "
                      "modes); Settings › Shift-Tab switches panels turns it on"),
        ("Ctrl-Shift-← / →", "Switch between the dashboard and the job, on any tab"),
        ("Ctrl-Cmd-← / →", "Same: switch between dashboard and job (⌃⌘← / ⌃⌘→)"),
        ("Cmd-Option-← / →", "Same (⌘⌥← / ⌘⌥→)"),
        ("Ctrl-Alt-← / →", "Move to the pane on the left / right, on any tab; past the edge "
                           "it wraps to the other side (Alt is Option on a Mac)"),
        ("Ctrl-Shift-↑ / ↓", "Full screen / back to the side panel"),
        ("Alt-Shift-← / →", "Panel wider / narrower by 4 columns"),
        ("drag the divider", "Resize the panel; the width is remembered for the next job"),
        ("double-click divider", "Reset the panel to its default width"),
        ("click the other pane", "Only moves there; the next click acts"),
        ("", "● title = the active pane, ○ = the other one; the dashboard's cursor row is "
             "reversed only while the dashboard is active, a ▏ marks it otherwise"),
        ("", "▶ at a row's right edge (row underlined) = the job open in the panel; "
             "▶ open: above the footer when that row is off screen"),
        ("", "Below 121 columns jobs open full screen, and a split window that shrinks "
             "shows one pane at a time (Ctrl-Shift-← / → flips)"),
        ("", "A narrow dashboard drops ID, Mem, Date/Time, Run, Group, Category, PRs, Pin, "
             "then Age to keep names readable; your column settings are unchanged"),
        ("", "Every panel action is also in the ≡ / right-click menu"),
    ])

    # Jobs tab help. The order goes from the list, to one job, to the things
    # that hold jobs (queues, groups, PRs), to the dashboard itself. A key that
    # only works on one kind of row goes in that row's "On a … row" section,
    # so no key needs a "(on a … row)" suffix: the help draws a key in 22
    # cells with the text right after it, so a key of 22 cells touches the
    # text and a longer one is cut.
    HELP_JOBS_SECTIONS = [
        ("Move around", [
            ("↑ / ↓", "Move cursor"),
            ("Ctrl-D / Ctrl-U", f"Jump {JUMP_ROWS} jobs down / up (Shift+↓/↑)"),
            ("PgUp / PgDn", "Page up / down"),
            ("Home / End", "Jump to top / bottom"),
            ("", "Shift+↓/↑, PgUp/PgDn and Home/End also work in every menu, picker and viewer"),
            ("↑ (at top row)", "Enter the sort / group boxes above the table — ←/→ switch box, Enter opens its picker, ↑ again reaches the models row (Claude model, effort, mode of new jobs, Devin model); ↓/Esc exits"),
        ]),
        ("Search & filter", [
            ("/ or f", "Search / filter by name, category, state, PR label (-word excludes)"),
            ("", "pr:none / pr:any / pr:MF#234 / pr:my-core#12 / pr:#234 / pr:<text> narrows by linked PR; the rest of the query is fuzzy text"),
            ("", "jira:none / jira:any / jira:PROJ-17456 / jira:PROJ narrows by linked Jira ticket (name, prompt, branch or L on the Jira tab)"),
            ("*", "Show jobs from all projects / only this project's. By default the table lists the jobs and Devin sessions launched from the current directory or a directory below it (jobs with no recorded directory always show); the job count in the title row names the scope. Remembered in the dash prefs (job_scope); also in Settings › Filters and the . menu"),
            ("z", "Zombie view: idle / blocked / stuck / stale jobs (workers not producing output)"),
            ("click ⛓ chains", "Toggle the chains filter: when lit, only chain steps and the jobs that launched them are shown; turns the groups filter off (Settings has both)"),
            ("click 📥 queues", "Show only the jobs that have a queue behind them, with their queued rows (turns off chains and groups filters; click again to restore)"),
        ]),
        ("Sort & group", [
            ("s", "Cycle sort (or click a column header; PRs sorts by first linked PR; Group is offered only while the Group column is shown) — all modes, or just your ★ pinned ones when any are pinned (Settings, or p in the Sort-by picker)"),
            ("click the sort box", "Sort-by picker (also ↑ at the top row, then Enter): choose date, name, category, state, age, run, mem, prs, group, manual; p pins a favourite (remembered)"),
            ("g", "Cycle grouping (all modes, or just your ★ pinned ones plus none when any are pinned) — set in Settings or by pinning in the Group-by picker"),
            ("b / click group box", "Group-by picker: choose chain, pr, category, date, state; p pins a favourite (remembered)"),
            ("", "Group by pr: one collapsible header per linked PR (open jobs first), jobs without a PR under \"No PR\"; collapsed headers are remembered"),
            ("click ⭐ prioritized", "Toggle priority clustering: when lit, jobs are sorted into current / pinned / active tiers before the chosen sort applies; when off, only the chosen sort is used"),
            ("click 🫓 grouped/flat", "Toggle flat view (or Settings): no job groups, chain or PR grouping, just a plain list with a Group column (hide it in Settings → Hide/show columns); the category, date and state groupings keep their foldable section titles"),
            ("", "Settings › Sort & group › Cluster jobs by their group: off lists members flat with a Group column in every grouping mode"),
            ("Ctrl-S / Ctrl-L", "Saved views (also click save / load on the tabs row): save stores the sort, group, hidden columns, active, prioritized, chains, groups, flat view and clustering under a name (pick ＋ New view… or type the new name in the box; picking an existing view asks before overwriting); load applies one. The load box always starts with the default views (Last opened, Job state, Memory, …), then the views you saved; a default view cannot be saved over, so save a changed one under another name. In the load box Ctrl-P or a right click pins a favourite (★): pinned views are listed first, in pin order. Both boxes count the saved views beside the filter line, and every save says how many are on disk; a save that wrote nothing says so. In the name prompt Enter or Ctrl-S saves"),
        ]),
        ("Expand & collapse", [
            ("Enter / → / e", "On a chain, queue, job group or section header: expand / collapse it"),
            ("←", "Collapse the chain, queue, group or section (never expands); on a row inside one, collapses it and lands on its header"),
            ("E", "Expand / collapse every section, chain and group (toggles)"),
            ("click a header", "Fold / unfold a category, date or state section"),
            ("", "What is expanded or folded is remembered between sessions"),
        ]),
        ("Open a job", [
            ("Enter / → / click", "Open the job: in the side panel inside the host (see Side panel), "
                                  "else full screen in Claude (← returns here)"),
            ("O / o", "Inside the host: open full screen / go to the open job's row"),
            ("", "On a Devin row (⛅ in the left margin): resume it with `devin --resume`"),
            ("", "Inside a Devin job: wheel / PgUp scroll the output (also after it finished — reopening replays the transcript); wheel-down or PgDn back to the bottom, ← or q return to the live view; a second ← returns here"),
            ("v", "Peek at the transcript without leaving"),
            ("w", "Show the full name of the row under the cursor, wrapped onto extra lines — including the rest of the first prompt when the name was cut to 60 chars at creation (toggles; this session only)"),
            ("i", "View the job's original prompt in a scrollable modal (y copies it, Esc/q closes); when Settings shows prompts in the Name column, the given / generated name is shown first instead"),
            ("I", "Prompt history: scroll previously launched prompts (3 lines each), Enter/→ opens the job, v views the full prompt, / filters"),
            ("click [+] / [-]", "Expand / collapse a long name in place (also selects the row)"),
        ]),
        HELP_PANEL_SECTION,
        ("Start a job", [
            ("n / Ctrl-N", "New background job (Claude; Settings › Open new jobs "
                  "opens it straight away)"),
            ("N / Ctrl-Alt-N", "New Devin session (runs in tmux; Enter opens it)"),
            ("d", "Duplicate: relaunch with the same prompt"),
            ("M / click mode:", "Mode new Claude jobs start in: default (Claude Code's own setting), plan, "
                  "acceptEdits, auto, manual, dontAsk or bypassPermissions (asks first). Passed to every "
                  "Claude job launched from here as --permission-mode and shown on the Models row; "
                  "remembered in the dash prefs (job_mode). A job queued with A keeps the mode set when "
                  "it was queued (v shows it). Devin sessions and chains are not affected"),
            ("H", "Chain launcher (also the ⛓ Chains button beside ≡ on the Models row): lists every "
                  "docs/prompts/*-prompt.md with its status (never run, running, done, failed) "
                  "and last run date. Enter runs an unrun chain, expands a run one, or jumps to "
                  "a job; r runs again; o copies the path; / filters; e / ← / → expand. "
                  "Starts ./sb chain --stop-on-fail, detached; its steps fold into one chain row"),
        ]),
        ("Prompt editor", [
            ("Ctrl-T", "Insert a saved prompt template (pick from the list, or add a new one on the spot)"),
            ("Ctrl-O", "Pick model, effort level and mode for this job launch — a Devin session's model when launching Devin (one-time override, does not change defaults; the mode list starts on the one M set, and bypassPermissions asks first). Also when editing a queued prompt"),
            ("Ctrl-V", "Attach the clipboard image to the prompt"),
            ("Ctrl-Y", "Copy the whole prompt to the clipboard"),
            ("↑ (when empty)", "Recall prior prompts (↓ back toward newest)"),
            ("Esc (vim mode)", "NORMAL mode: counts, hjkl/w/b/e/ge/{ }, x/X, d/c/y/gu/gU/g~ + motions & text objects (iw aw ip ap …), v/V, u, . — Esc again cancels"),
            ("", "Vim mode is a Settings (S) toggle; falls back to Claude Code's editorMode"),
            ("", "(mouse drag-select also works while the editor is open)"),
        ]),
        ("Manage jobs", [
            (".", "Actions menu: every action for the job / chain / group under the cursor (or for the selection) with its hotkey; type to filter, Tab sorts by menu order / name / hotkey (remembered), Enter runs it"),
            ("Space", "Select for a bulk action"),
            ("Ctrl-R", "Rename (on a chain header: the whole chain)"),
            ("K", "Stop a running job (SIGTERM for a Devin session)"),
            ("W", "What the job waits on: its background commands and how long nothing under them has run, with what to do about a stuck one — "
                  "Stop the command (hung: the job is told and carries on), Keep waiting (only quiet: the job shows working until it ends), "
                  "Leave it running (meant to stay up, like a server: the job shows idle), or stop / open the job. "
                  "With stuck jobs selected it answers for all of them; on a row with no background command it moves to the next stuck job. Also in the zombie view"),
            ("Ctrl-P", "Pause the job under the cursor or the selection — SIGSTOP on its processes, so no tokens or API calls while paused; Ctrl-P again resumes where it left off (SIGCONT). Mixed selection: pauses the running ones; once all are paused, Ctrl-P resumes them. Enter / K / x on a paused job resume it first"),
            ("a", "Archive (done / failed / stopped only; stop Devin first)"),
            ("x", "Delete (stops first if running); on a row stuck in starting, removes the launch placeholder"),
            ("y", "Copy job name(s) to clipboard"),
            ("u", "Undo the last change: pin, tier (active / current), done mark, move, group edit, rename or archive — up to 100 steps, kept while the dashboard runs"),
            ("Ctrl-Y / Ctrl-Shift-Y", "Redo what u undid (a new change clears the redo list)"),
        ]),
        ("Prioritise", [
            ("!", "Toggle active (⭐, highest priority, sorts above current)"),
            ("c", "Toggle current task (🔥, sorts to top)"),
            ("t or p", "Toggle pin (📌, sorts above regular)"),
            ("D", "Toggle done (✅ in the far-left column; a chain / group header marks every step / member; "
                  "stored as done in aiw-agents-meta.json). Marking a job done also unpins it: it comes "
                  "off pinned, current and active (a chain once every step is done)"),
            ("+ / -", "Promote / demote: regular → pinned → current → active"),
            ("< / >", "Move the job (or chain / group) up / down within its tier — switches to sort:manual, remembered in order.json (also Ctrl-↑/↓ where the OS doesn't grab it)"),
        ]),
        ("Queues", [
            ("A", "Queue a Claude job behind the job under the cursor: it goes to the end of that job's queue, a ↳ row under it. "
                  "A on a queued row puts the new step right below that row. A queue is one straight line, run top to bottom "
                  "(with jobs selected: the step also waits for all of them)"),
            ("Ctrl-Alt-A", "Same, as a Devin session"),
            ("C", "Queue editor: a job and everything queued behind it, in run order, with every queue edit in place"),
            ("Q", "Park in a queue: put the job under the cursor, or every selected job (in screen "
                  "order), at the end of a queue, or behind any running job (that starts a queue). "
                  "On a chain header or chain step, parks the chain's running step (the whole chain "
                  "pauses until the queue reaches it). "
                  "A running job is paused, no question asked; a stopped or stale Claude job is woken "
                  "when its turn comes. The steps queued behind a moved job come along in order and "
                  "its own queue goes away. The queue resumes each one in the same session"),
            ("", "Queued rows are flat and sequential: each runs after the one above it finishes, all at one level under their parent job"),
            ("", "Finished = done, stopped, final answer written, idle and unchanged for 2 min, or stuck (blocked jobs are waited on). A parent that failed holds the row (red failed — Enter launches anyway). A multi-parent row waits for all its parents"),
            ("", "Queued jobs live in queue.json next to pins.json; a detached `sb agents-cli queue-watch` process polls every 5s and skips paused entries; `sb agents-cli queue` lists them (--pause/--resume/--rm ID)"),
        ]),
        ("On a queued row", [
            ("Enter", "Launch it now without waiting (also for failed or paused ones)"),
            ("x", "Delete it: it will not run (works on a selection of queued rows)"),
            ("X", "Take it out of the queue as a paused job: it is launched now and paused at once, Ctrl-P resumes it. The steps behind it go on without it"),
            ("p / Ctrl-P", "Pause / resume it — the watcher skips a paused row, and the rows below it wait"),
            ("< / >", "Move it one row up / down in its queue (that is the order the queue runs in)"),
            ("Ctrl-R", "Rename it ([CAT] prefix sets the category)"),
            ("i", "Edit its prompt (the name is unchanged — Ctrl-R renames)"),
            ("v", "Read-only view of the prompt and what it waits on"),
            ("B", "Switch it between Claude and Devin"),
            ("Space", "Select it for a bulk pause / delete"),
        ]),
        ("On a parked row", [
            ("", "A parked row is a job moved onto the queue with Q, its history kept (state parked)"),
            ("Enter / → / v", "Open its transcript, read-only"),
            ("Ctrl-P", "Resume it now, ahead of the queue (asks first) — the same session carries on; on a failed one, try again"),
            ("p", "Pause it in the queue (state paused): the queue will not resume it at its turn, and the steps behind it wait. p again and the queue resumes it at its turn; Ctrl-P resumes it now"),
            ("Ctrl-O", "Pick the model and effort a parked Claude job carries on with. Nothing changes until its turn (or Ctrl-P): its session is then stopped and woken on the new model, same job and history; a command that was running when it was parked is cut off, and the job is told to check it. The keep rows undo a pick; X drops the pick"),
            ("X", "Take it out of the queue — a live job stays paused, Ctrl-P resumes it"),
            ("x", "Delete the job (asks first, cannot undo), also as part of a selection. The steps behind it go on"),
        ]),
        ("Job groups", [
            ("G", "New group from the selected jobs (or the job under cursor)"),
            ("Ctrl-G", "Add selected jobs to a group (fuzzy picker; Tab sorts by date/name; last row makes a new group)"),
            ("", "In the picker, ✕ removes the jobs from their current group"),
            ("", "Chains move as a whole: G / Ctrl-G on any step (or a step queued behind the job) takes every step; the chain stays one accordion in the group and queued steps launch into it"),
            ("", "n / N / Ctrl-N / Ctrl-Alt-N / d with a group highlighted: the new job joins that group"),
            ("", "Groups live in groups.json next to pins.json"),
        ]),
        ("On a group header", [
            ("Ctrl-R", "Rename the group"),
            ("G", "Wrap the group in a new parent group (groups nest one level deep)"),
            ("Ctrl-G", "Nest the group under another group; ✕ in the picker un-nests it"),
            ("x", "Dissolve the group — jobs are kept; subgroups move to top level"),
            ("t or p", "Pin / unpin the group itself (members untouched); a pinned subgroup rises within its parent"),
            ("c, + / -", "Mark the group itself current (members untouched); a current subgroup rises within its parent, not the parent itself"),
        ]),
        ("PR links", [
            ("L", "Link the selected job(s) to a PR: fuzzy picker (✓ = linked, Enter toggles); paste a PR URL to link one outside the list"),
            ("P", "Open every PR linked to the job under the cursor"),
            ("e / click PRs cell", "Expand / collapse the job's linked PRs below it"),
            ("", "R / F / U / J work on a job with linked PRs, on a linked PR row and on a pr: group header"),
            ("R", "Dispatch an AI review job for that PR (/review-pr if installed, else /code-review) — confirms first; a job with several linked PRs asks which"),
            ("F", "New job to fix that PR's failing checks and review comments (/fix-pr-checks if installed): prompt editor pre-filled, job linked to the PR (category FIX when registered)"),
            ("U", "Fix that PR until clean via /fix-pr-loop (see the PRs tab help)"),
            ("J", "Jump to that PR in the PRs tab (a job with several linked PRs asks which); bounces back if the PRs tab doesn't list it"),
            ("", "PRs column: how many PRs are linked; MF#234-style labels show once expanded"),
            ("", "MF#234 = my-frontend #234, then CI ✓ / ✗ / ● (passed / failed / running, from the PRs tab fetch) and ~ / ? (link found in the transcript / suggested via Jira)"),
            ("", "Links come from: L, a PR URL or repo#N in the job's name or prompt, and PR URLs the job itself typed or ran (never tool output)"),
            ("", "Scanned URLs are cached in ~/.claude/aiw-agents-pr-links.json (SB_AGENTS_PR_LINKS_CACHE overrides)"),
        ]),
        ("On a linked PR row", [
            ("Enter / click", "Open that PR in the browser"),
            ("d / v", "Review that PR's diff and comment threads inline (same modal as d on the PRs tab)"),
            ("←", "Collapse back to the job"),
            ("L", "Unlink that PR from the job"),
            ("click a button", "[± diff] / [R review] / [F fix] / [U loop] at the right of the row: same as d / R / F / U"),
        ]),
        ("State column", [
            ("", "Live: working = output landing now (incl. background subagents), idle = worker "
                 "alive but quiet, blocked = waiting on you, stale = state file says active but "
                 "no process. Age = time since last output."),
            ("", "stuck = the turn is over and the job waits on a background command, but nothing under that command has run at all for 15 min (no cpu, no new process): a hung script. A queue behind the job stops waiting for it. A command that only waits in silence (a long sleep, a quiet ssh) or is meant to stay up (a dev server) looks the same, so nothing is stopped unasked: W on the row shows the command and takes your answer — stop it, keep waiting, or leave it running. SB_AGENTS_BG_QUIET_SECS changes the 15 min (0 = never stuck)."),
            ("", "While jobs are stuck the tabs row shows a red \"N stuck: W\" chip. A click on it, or Enter while it has the focus (→ past the last tab of the focused tab strip), lists every stuck job, also those folded or filtered out of the table; Enter on one moves to it and asks what to do, as W does. A job that has just become stuck is named on the message line. "
                 "Keep waiting and Leave it running are marks on the commands the job has now: once it starts another background command the check runs again; W → Clear the mark takes one away. "
                 "Settings › Stuck jobs can stop a hung command by itself, at once or some time after the job got stuck (off unless you set it; only while a dashboard is open). "
                 "`sb agents-cli stuck` lists stuck jobs and does the same from a shell (stop / wait / leave / clear <id>)."),
            ("", "paused = frozen with Ctrl-P (the Claude session under the daemon's pty host; the host keeps answering the daemon so the job isn't respawned)."),
            ("", "Run = time the agent has actually been working (sum of its turns; waiting on you doesn't count)."),
        ]),
        ("Dashboard", [
            ("r", "Refresh: re-read jobs from disk"),
            ("", f"(the table also polls every {AUTO_REFRESH_SECS}s on its own)"),
            ("click ⟳ new code", "The ⟳ new code: restart chip shows on the tabs row when this dashboard is older than its code on disk (a fix was committed since it started): it restarts the dashboard in place, on the same row, keeping undo and the side panel. Also in the ≡ Actions menu as Restart dashboard"),
            ("click Setup", "Set Sarban up in this folder, as one repo or as a workspace of several repos (optional: the dashboard works without it). The button is on the Models row left of ⛓ Chains when the folder is not yet set up. Rerun setup is in the ≡ menu and the right-click on empty space"),
            ("S", "Settings, by category: Filters, Sort & group, Columns & tags, Opening jobs, Prompt editor, Model, Account; type to filter"),
            ("m", "Memory by process, or by app (Tab)"),
            ("click branch name", "Git modal for this folder's repo: the 🌿 branch on the title line is a focus stop, → from the folder name, then Enter, Space or a click. Branches tab: every branch, ● on the current one; Enter switches (asks first when tracked files changed or jobs here are working)"),
            ("", "In the git modal: s sort (last opened / date created / alphabetical), r remote branches, m merge the current branch into another (default main) and check that one out, d delete the branch under the cursor (local or remote, never both; warns when unmerged), / filter, c copy the name, Tab / Shift-Tab flip Branches and Tags, Esc closes"),
            ("", "Tags tab: every tag, ◆ on the latest tag in the history of HEAD (named in the header), s newest / alphabetical. Read-only; nothing is fetched, pushed or stashed"),
            ("?", "This help"),
            ("/", "Search these shortcuts (-word excludes); Enter keeps the filter, Esc clears it"),
            ("K", "Find a key in this help: press K, then the key (or click), and only what that key does stays listed. key:x in the / search does the same by name (key:ctrl-r, key:enter, key:click; key:k is not key:K)"),
            ("q / Esc / Ctrl-C", "Quit (asks for confirmation)"),
        ]),
        ]

    HELP_JIRA_SECTIONS = [
        ("List", [
            ("↑ / ↓", "Move to the previous / next row (group headers are rows too)"),
            ("← / →", "← folds the group (collapses an expanded ticket first); → unfolds it, or steps into the group from its header"),
            ("Tab / Shift-Tab", "Jump to the next / previous group header"),
            ("Ctrl-D / Ctrl-U", f"Jump {JUMP_ROWS} tickets down / up (Shift+↓/↑)"),
            ("PgUp / PgDn", "Page up / down"),
            ("Home / End", "Jump to the first / last row"),
            ("Space", "Select for a bulk action (Esc clears the selection)"),
            ("/ or f", "Filter by text (key, summary, labels, status, assignee, sprint); "
                       "tokens: type: pri: label: sprint:active|future|none|<name> proj: "
                       "pr:any|none job:any|none flag:any|none group:any|none|<name> is:mine|watched|ghost; "
                       "-word or -token excludes"),
            ("r", "Sync: fetch what changed since the last sync (also lifts an error block)"),
            ("R", "Full sync: re-read the columns file and the whole board"),
            ("", f"(auto-sync every {_jira.JIRA_REFRESH_SECS}s on this tab; SB_AGENTS_JIRA_REFRESH_SECS, 0 = off)"),
            ("", "Cache: ~/.claude/aiw-agents-jira.json (SB_AGENTS_JIRA_CACHE)"),
            ("", "Columns: ~/.claude/aiw-jira-columns.json (SB_AGENTS_JIRA_COLUMNS)"),
            ("", "Blocked = flagged tickets (real status after the summary); statuses outside the column map get their own group"),
            ("", "Row: 🔥/📌 KEY  summary  ✹ Bug ◆ Epic ↳ Sub-task  !!!/!!/! Blocker/Critical/Major (⚑ flagged)  age (◷ = stale)  PR label · ⚙N jobs (⚙N! = one blocked)"),
            ("", "↷ marks a ticket that left your board (reassigned or resolved); H hides it, see Change"),
        ]),
        ("Ticket", [
            ("Enter / click", "Ticket details: edit summary, priority, labels and the custom fields Jira allows; one Save = one PUT"),
            ("o", "Open the ticket(s) in the browser"),
            ("y", "Copy ticket key(s)"),
            ("Y", "Copy ticket URL(s)"),
            ("e / E", "Expand / collapse the description under the row, full width (E = every ticket)"),
            ("← on an expanded card", "Collapse it"),
            ("D", "Edit the description in the prompt editor (Jira wiki markup, saved with PUT)"),
            ("v", "Comments: newest 25, a = add one, r = refresh, G = end"),
        ]),
        ("Details", [
            ("↑ / ↓", "Previous / next field (the [ Save ] row is last)"),
            ("Enter", "Edit the field: prompt, picker, or toggle; on [ Save ] saves"),
            ("Space", "Toggle the highlighted checkbox / pick the highlighted radio option"),
            ("← / →", "Move between options (radio options are picked as you move)"),
            ("Ctrl-S", "Save every staged change in one PUT"),
            ("s / a / A", "Status menu / assignee picker / assign to me"),
            ("D / e / v", "Edit description / expand or collapse it / comments"),
            ("[ / ]", "Previous / next ticket in the group (asks before discarding)"),
            ("o / y", "Open in the browser / copy the key"),
            ("Esc", "Close (asks before discarding unsaved changes)"),
        ]),
        ("Change", [
            ("s / click [Status]", "Status menu: one row per destination (real transitions), Enter applies; selection → bulk after a confirm"),
            ("a", "Assignee picker: Me, Unassigned, recent people, then live Jira user search as you type"),
            ("A", "Assign to me (confirms when several are selected)"),
            ("H", "Hide a ghost or Done ticket until it changes on Jira"),
            ("", "Moving a ticket to In Progress / In Review adds it to the project's active sprint "
                 "(asks once per session; S → Jira → \"Add to active sprint\" toggles; a failure only flashes)"),
            ("", "Keep-visible 1: a ticket that leaves your board stays for this session (↷ ghost)"),
            ("", f"Keep-visible 2: after a restart it stays for the ghost TTL ({_jira.JIRA_GHOST_TTL_MINS} min default; S → Jira → Ghost TTL)"),
            ("", "Keep-visible 3: H hides it now; it comes back only when the ticket changes"),
        ]),
        ("Jobs & PRs", [
            ("n / Ctrl-N", "New job \"Implement <KEY>\" with the ticket as the prompt (editor pre-filled; a selection confirms and launches one job each); the job is linked to the ticket"),
            ("N / Ctrl-Alt-N", "Same, as a Devin session (cursor ticket)"),
            ("L", "Link / unlink a job to the ticket(s): fuzzy job picker, ✓ = linked; stored in the jobs sidecar"),
            ("P", "Open the PR(s) linked to the ticket(s) in the browser"),
            ("U", "Fix the ticket's linked PR until clean via /fix-pr-loop (asks which PR when several): Claude job linked to the PR and the ticket, category FIX when registered; '… as Devin' in the . menu runs it as a Devin session"),
            ("J", "Jump to the Jobs tab filtered to jira:<KEY>"),
            ("", "LINKS column: MC#2674✓A = first linked PR (repo abbrev#n, CI ✓/✗/●/·, review A/C, ⇡ merged; narrow terminals show PR✓); ⚙N = N linked jobs, ⚙N! when one is blocked; dim \"no PR\" on In Review tickets without a PR"),
            ("", "Links come from the Jira key in a job's name / prompt / checked-out branch and in a PR's title / branch; L overrides them"),
        ]),
        ("Prioritise", [
            ("!", "Mark active ⭐ — highest priority, hoisted above current; stored in jira-pins.json next to pins.json"),
            ("c", "Mark current 🔥 — hoisted to the top of its group; stored in jira-pins.json next to pins.json"),
            ("t / p", "Pin 📌 — hoisted under current"),
            ("+/-", "Promote / demote standard → pinned → current → active"),
            ("F", "Filter presets: project, sprint, type, scope — sets proj:/sprint:/type:/is: tokens, "
                  "remembered across restarts; Esc in the picker clears them"),
            ("x", "Fold / unfold the cursor row's group (a folded header shows its count and 🔥 tickets); "
                  "click a header to toggle it; stored in jira_collapsed_columns"),
            ("O", "Open the current 🔥 ticket(s) in the browser"),
            ("w", "Watch / unwatch the ticket(s): keeps a ticket on the board when it is not assigned to you "
                  "(@assignee on the row); unwatching a ticket that is not yours fades it out as a ↷ ghost"),
            ("W", "Watch a ticket by key or Jira URL (validated with one GET)"),
            ("", "Notifications: a status or assignee change on a watched / pinned / current ticket between "
                 "two syncs raises one desktop notification per ticket per 10 min (terminal-notifier, else "
                 "osascript); SB_AGENTS_JIRA_NOTIFY=0 or S → Jira → \"Notify…\" silences them"),
            ("", "Sort within a group: g / b, S → Jira → \"Sort within group\" or click sort: in the title row "
                 "(rank / priority / updated / created / group; 🔥 then 📌 always first; "
                 "group = each ticket group its own section above the status sections)"),
            ("", "Cues: key red = Blocker/Critical (!!! / !!), yellow = Major (!); "
                 "age dim < 2d, yellow > 7d, ◷ + red = stale (S → Jira → Stale after N days); "
                 "⚑ = flagged/blocked; PR ✓/✗/●/⇡ = CI pass/fail/pending/merged"),
        ]),
        ("Groups", [
            ("G", "New ticket group from the selection (or the cursor ticket); prompts for a name"),
            ("Ctrl-G", "Add the ticket(s) to a ticket group: fuzzy picker, + New group… last, ✕ removes them from their group"),
            ("Ctrl-R", "Rename the cursor ticket's ticket group"),
            ("g", "Cycle the sort: rank → priority → updated → created → group (ticket groups become sections); "
                  "★ pinned modes only when any are pinned (S → Jira → \"Sort modes in g cycle\")"),
            ("b", "Sort by… picker — p pins a mode into the g cycle"),
            ("", "Row shows ▣ <group> after the summary (omitted inside a group's own section, where rows show "
                 "their status instead); stored in jira-groups.json next to jira-pins.json; "
                 "a ticket is in at most one group"),
        ]),
        ("Dashboard", [
            (".", "Actions menu: every Jira action for the cursor ticket or selection, with its key"),
            ("S", "Settings (type to filter) — Jira first on this tab (columns: ✓/-/hidden + e edits statuses; "
                  "rich-description warning; ghost TTL; done window; sort within group; sort modes in g cycle; "
                  "stale days; card lines; hide empty groups; sprint join; notifications), "
                  "then Filters, Sort & group, Columns & tags, Opening jobs, Prompt editor, Model and Account"),
            ("m", "Memory by process, or by app (Tab)"),
            ("?", "This help"),
            ("/", "Search these shortcuts (-word excludes); Enter keeps the filter, Esc clears it"),
            ("K", "Find a key in this help: press K, then the key (or click), and only what that key does stays listed. key:x in the / search does the same by name (key:ctrl-r, key:enter, key:click; key:k is not key:K)"),
            ("q / Esc / Ctrl-C", "Quit (asks for confirmation)"),
        ]),
    ]

    HELP_DOCKER_SECTIONS = [
        ("Containers", [
            ("↑ / ↓", "Move cursor"),
            ("Ctrl-D / Ctrl-U", f"Jump {JUMP_ROWS} containers down / up (Shift+↓/↑)"),
            ("PgUp / PgDn", "Page up / down"),
            ("Home / End", "Jump to first / last container"),
            ("Enter / l / → / double-click", "Follow the container's logs (docker logs -f) full screen: ↑/↓ PgUp/PgDn scroll and pause, G/End resume following, f toggles follow, t toggles timestamps, q/Esc/← close"),
            ("i", "Inspect: image, state, command, ports, networks, mounts, env (secret-looking values masked), created"),
            ("R", "Restart the running container(s) under the cursor or selected — confirms first"),
            ("x", "Stop running container(s), or start stopped ones — confirms first"),
            ("t / p", "Pin / unpin: pinned containers sort first; the pin list is shared with ./sb docker-monitor"),
            ("s", "Cycle the sort key (name / state / phase / uptime / cpu / mem / net); click a column header to sort by it, again to flip direction"),
            ("y", "Copy container name(s)"),
            ("Space", "Select containers for R / x / t / y"),
            ("/ or f", "Filter by name, image, state or phase (-word excludes; Esc clears)"),
            ("r", "Refresh now; the list also refreshes every few seconds (SB_AGENTS_DOCKER_REFRESH_SECS, 0 = off) while this tab is open"),
            (".", "Actions menu for the container under the cursor, with hotkeys"),
            ("", "PHASE for dev containers (name prefixes in SB_DOCKER_DEV_PREFIXES): starting → installing → compiling → ready, or error; read from the container logs, and ready only once the dev server answers an HTTP probe (SERVING). Other containers show running"),
        ]),
    ]

    HELP_SECTIONS = HELP_TABS + HELP_JOBS_SECTIONS

    _DEVIN_HELP_PREFIXES = (
        "New Devin session",
        "Same, as a Devin session",
        "Switch it between Claude and Devin",
    )

    @classmethod
    def _strip_devin_help(cls, sections):
        out = []
        for title, entries in sections:
            filtered = [
                (k, d) for k, d in entries
                if not d.startswith(cls._DEVIN_HELP_PREFIXES)
            ]
            out.append((title, filtered))
        return out

    def _help_sections(self):
        panel = [self.HELP_PANEL_SECTION]
        if getattr(self, "tab", TAB_JOBS) == TAB_PRS:
            sections = self.HELP_TABS + self.HELP_PRS_SECTIONS + panel
        elif getattr(self, "tab", TAB_JOBS) == TAB_JIRA:
            sections = self.HELP_TABS + self.HELP_JIRA_SECTIONS + panel
        elif getattr(self, "tab", TAB_JOBS) == TAB_DOCKER:
            sections = self.HELP_TABS + self.HELP_DOCKER_SECTIONS + panel
        else:
            sections = self.HELP_SECTIONS
        if not devin_available():
            sections = self._strip_devin_help(sections)
        return sections

    @staticmethod
    def _is_click_only_key(key):
        k = key.strip().lower()
        return (k.startswith("click ") or k.startswith("double-click ")
                or k.startswith("drag "))

    @classmethod
    def _split_help_click(cls, sections, move_sections=()):
        hotkeys = []
        buttons = []
        for title, entries in sections:
            if title in move_sections:
                buttons.append((title, entries))
                continue
            hk_entries = []
            btn_entries = []
            for key, desc in entries:
                if key and cls._is_click_only_key(key):
                    btn_entries.append((key, desc))
                else:
                    hk_entries.append((key, desc))
            if hk_entries:
                hotkeys.append((title, hk_entries))
            if btn_entries:
                buttons.append((title, btn_entries))
        return hotkeys, buttons

    def _help_views(self):
        sections = self._help_sections()
        move = (
            frozenset({"State column"})
            if getattr(self, "tab", TAB_JOBS) == TAB_JOBS
            else frozenset()
        )
        return self._split_help_click(sections, move)

    @staticmethod
    def _prompt_view_lines(sections, width):
        """Display lines for the prompt modal: (kind, text) with kind in
        "head" / "body" / "dim" / "blank"; bodies wrap to the width."""
        lines = []
        for i, (title, body) in enumerate(sections):
            if i:
                lines.append(("blank", ""))
            lines.append(("head", title))
            if not (body or "").strip():
                lines.append(("dim", "  (no prompt recorded)"))
                continue
            for raw in body.split("\n"):
                if not raw.strip():
                    lines.append(("body", ""))
                    continue
                for part in wrap_cells(raw.rstrip(), max(1, width - 4)):
                    lines.append(("body", "  " + part))
        return lines

    def _action_view_prompt(self):
        """i: read-only scrollable modal with the job's original prompt and
        its given name (the one the Name column is not showing first); on a
        queued row, edit its prompt (the name stays — Ctrl-R renames)."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row.get("kind") == ROW_QUEUED and row.get("held"):
            # A parked job's prompt is its session's: show it read-only.
            prompt = (row.get("intent") or self._original_prompt_for_row(row)
                      or row.get("prompt") or "")
            self._show_text_modal(
                f" Original prompt — {row['job_id'][:8]} (parked)",
                [("Original prompt", prompt), ("Name", row.get("bare_name") or "")],
                copy_text=prompt,
            )
            return
        if row.get("kind") == ROW_QUEUED and row.get("chain_header"):
            self._view_queued_chain(row)
            return
        if row.get("kind") == ROW_QUEUED:
            entry = self._queued_entry(row["qid"])
            if entry and self._queued_edit_prompt(entry):
                self._queued_reload_to(row["id"])
            return
        if row.get("kind") not in JOB_ROW_KINDS:
            return
        prompt = row.get("intent") or self._original_prompt_for_row(row)
        name = given_name(row)
        name_first = bool(row.get("given_name"))
        sections = [("Original prompt", prompt), ("Name", name)]
        if name_first:
            sections.reverse()
        if not (name or "").strip():
            sections = [s for s in sections if s[0] != "Name"]
        self._show_text_modal(
            f" {sections[0][0]} — {row['id'][:8]}", sections, copy_text=prompt
        )

    def _action_prompt_history(self):
        """I: pick a previously launched prompt and open the associated job."""
        history = load_prompt_history()
        if not history:
            self.flash_msg = "No prompt history"
            return

        # Build intent → row lookup from current jobs (first match wins).
        intent_to_row = {}
        for row in self.rows:
            if row.get("kind") not in JOB_ROW_KINDS:
                continue
            intent = (row.get("intent") or "").strip()
            if intent and intent not in intent_to_row:
                intent_to_row[intent] = row

        all_entries = []
        for prompt in reversed(history):
            stripped = strip_category_prefix(prompt).strip()
            all_entries.append({"prompt": prompt, "stripped": stripped})

        def _find_row(entry):
            s = entry["stripped"]
            r = intent_to_row.get(s)
            if r is None:
                for intent, candidate in intent_to_row.items():
                    if intent.startswith(s):
                        return candidate
            return r

        LINES_PER = 3
        SEP_LINE = 1
        BLOCK_H = LINES_PER + SEP_LINE  # 4 lines per entry (last has no sep)
        HEADER_H = 3  # title + rule + filter bar / hint
        FOOTER_H = 1

        query = ""
        typing = False
        cursor = 0
        scroll = 0
        self._disable_mouse()
        try:
            while True:
                h, w, put = self._menu_frame()
                content_w = max(10, w - 6)
                avail = max(1, h - HEADER_H - FOOTER_H)

                # Filter.
                if query:
                    entries = [e for e in all_entries
                               if fuzzy_match(query, e["prompt"])]
                else:
                    entries = list(all_entries)
                cursor = max(0, min(cursor, len(entries) - 1))

                # Pre-compute wrapped display lines per entry.
                blocks = []
                for entry in entries:
                    lines = []
                    for raw in entry["prompt"].split("\n"):
                        if not raw.strip():
                            lines.append("")
                        else:
                            lines.extend(wrap_cells(raw.rstrip(), content_w))
                        if len(lines) >= LINES_PER:
                            break
                    lines = lines[:LINES_PER]
                    while len(lines) < LINES_PER:
                        lines.append("")
                    blocks.append(lines)

                # Total content height.
                if entries:
                    total_h = len(entries) * BLOCK_H - SEP_LINE
                else:
                    total_h = 0

                # Scroll to keep cursor visible.
                cur_top = cursor * BLOCK_H
                cur_bot = cur_top + LINES_PER - 1
                if cur_top < scroll:
                    scroll = cur_top
                if cur_bot >= scroll + avail:
                    scroll = cur_bot - avail + 1
                scroll = max(0, min(scroll, max(0, total_h - avail)))

                # ── Draw ─────────────────────────────────────────────
                put(0, 0, " Prompt History", curses.A_BOLD)
                count_s = f"{len(entries)} prompt(s)"
                cx = max(0, w - len(count_s) - 1)
                if cx > 16:
                    put(0, cx, count_s, curses.A_DIM)
                put(1, 0, "─" * max(0, w - 1), curses.A_DIM)

                if typing:
                    bar = f" > {query}"
                    put(2, 0, bar, curses.color_pair(C_GREEN))
                elif query:
                    put(
                        2, 0, f" filter: {query}",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                else:
                    put(
                        2, 0, " / to filter",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )

                for idx, entry in enumerate(entries):
                    is_sel = idx == cursor
                    bl = blocks[idx]
                    for li in range(LINES_PER):
                        cy = idx * BLOCK_H + li - scroll
                        sy = HEADER_H + cy
                        if sy < HEADER_H or sy >= h - FOOTER_H:
                            continue
                        text = bl[li]
                        pad = "  "
                        if is_sel:
                            # Fill the row for the reverse highlight.
                            put(
                                sy, 0, " " * max(0, w - 1), curses.A_REVERSE,
                            )
                            if li == 0:
                                btn = " [v view] "
                                main = pad + fit_cells(
                                    text, max(10, content_w - len(btn)),
                                )
                                put(sy, 0, main, curses.A_REVERSE)
                                bx = max(0, w - len(btn))
                                put(
                                    sy, bx, btn,
                                    curses.color_pair(C_DIM) | curses.A_REVERSE,
                                )
                            else:
                                put(
                                    sy, 0, pad + text, curses.A_REVERSE,
                                )
                        else:
                            if text:
                                put(sy, 0, pad + text)

                    # Separator (between entries, not after the last).
                    if idx < len(entries) - 1:
                        sep_cy = idx * BLOCK_H + LINES_PER - scroll
                        sep_sy = HEADER_H + sep_cy
                        if HEADER_H <= sep_sy < h - FOOTER_H:
                            dots = pad + "· " * min(30, content_w // 2)
                            put(
                                sep_sy, 0, dots,
                                curses.color_pair(C_DIM) | curses.A_DIM,
                            )

                if not entries:
                    put(
                        HEADER_H, 0, "  No prompts match",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )

                if typing:
                    footer = (
                        " type to filter · Enter keeps it · Esc clears ·"
                        " ↑/↓ move"
                    )
                else:
                    footer = (
                        " ↑/↓=move  Enter/→=open job  v=view prompt"
                        "  /=filter  Esc=cancel"
                    )
                put(
                    h - 1, 0, footer,
                    curses.color_pair(C_DIM) | curses.A_DIM,
                )
                self.scr.refresh()

                # ── Input ────────────────────────────────────────────
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue

                # Navigation (always active).
                if ch == curses.KEY_DOWN or (not typing and ch == ord("j")):
                    cursor = min(cursor + 1, len(entries) - 1)
                elif ch == curses.KEY_UP or (not typing and ch == ord("k")):
                    cursor = max(cursor - 1, 0)
                elif ch in (4, curses.KEY_SF):
                    cursor = min(cursor + JUMP_ROWS, len(entries) - 1)
                elif ch in (curses.KEY_SR,):
                    cursor = max(cursor - JUMP_ROWS, 0)
                elif ch == curses.KEY_NPAGE:
                    page = max(1, avail // BLOCK_H)
                    cursor = min(cursor + page, len(entries) - 1)
                elif ch == curses.KEY_PPAGE:
                    page = max(1, avail // BLOCK_H)
                    cursor = max(cursor - page, 0)
                elif ch == curses.KEY_HOME:
                    cursor = 0
                elif ch == curses.KEY_END:
                    cursor = max(0, len(entries) - 1)
                elif typing:
                    if ch == 27:
                        query = ""
                        typing = False
                        cursor = 0
                    elif ch in (10, curses.KEY_ENTER):
                        typing = False
                    elif ch in (127, curses.KEY_BACKSPACE, 8):
                        query = query[:-1]
                        cursor = 0
                    elif ch == 21:  # Ctrl-U
                        query = ""
                        cursor = 0
                    elif 32 <= ch <= 126:
                        query += chr(ch)
                        cursor = 0
                elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT):
                    if not entries:
                        continue
                    row = _find_row(entries[cursor])
                    if row is None:
                        self.flash_msg = "No matching job found"
                        return
                    self._open_in_claude(row)
                    return
                elif ch == ord("v"):
                    if entries:
                        self._show_text_modal(
                            " Full prompt",
                            [("Prompt", entries[cursor]["prompt"])],
                        )
                elif ch == ord("y"):
                    if entries:
                        text = entries[cursor]["prompt"]
                        self.flash_msg = (
                            "Copied prompt" if _copy_to_clipboard(text)
                            else "Copy failed"
                        )
                        return
                elif ch == ord("/"):
                    typing = True
                    query = ""
                    cursor = 0
                elif ch == 27 and query:
                    query = ""
                    cursor = 0
                elif ch in (27, ord("q")):
                    return
        finally:
            self._enable_mouse()

    def _show_text_modal(self, title, sections, copy_text=None):
        """Scrollable read-only modal over (heading, text) sections; y copies
        `copy_text` (default: the first section)."""
        prompt = sections[0][1] if copy_text is None else copy_text
        top = 2
        scroll = 0
        lines_for = {}
        self._disable_mouse()
        try:
            while True:
                h, w = self.scr.getmaxyx()
                lines = lines_for.get(w)
                if lines is None:
                    lines = lines_for[w] = self._prompt_view_lines(sections, w)
                visible = max(1, h - top - 1)
                scroll = max(0, min(scroll, len(lines) - visible))
                scrollable = len(lines) > visible
                self.scr.erase()
                self._safe_addstr(0, 0, title, curses.A_BOLD)
                if scrollable:
                    indicator = (
                        f"{scroll + 1}-{min(scroll + visible, len(lines))}"
                        f"/{len(lines)}"
                    )
                    col = max(0, w - len(indicator) - 1)
                    if col > len(title):
                        self._safe_addstr(0, col, indicator, curses.A_DIM)
                self._safe_addstr(1, 0, "─" * max(0, w - 1), curses.A_DIM)
                for i, (kind, text) in enumerate(lines[scroll:scroll + visible]):
                    y = top + i
                    if kind == "head":
                        self._safe_addstr(
                            y, 1, text,
                            curses.color_pair(C_CYAN) | curses.A_BOLD,
                        )
                    elif kind == "dim":
                        self._safe_addstr(
                            y, 0, text,
                            curses.color_pair(C_DIM) | curses.A_DIM,
                        )
                    elif text:
                        self._safe_addstr(y, 0, text)
                self._safe_addstr(
                    h - 1, 0,
                    " ↑/↓ PgUp/PgDn scroll · y copy prompt · q/Esc/← close",
                    curses.color_pair(C_DIM) | curses.A_DIM,
                )
                self.scr.refresh()
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue
                if ch in (curses.KEY_DOWN, ord("j")):
                    scroll += 1
                elif ch in (curses.KEY_UP, ord("k")):
                    scroll -= 1
                elif ch in (4, curses.KEY_SF):
                    scroll += JUMP_ROWS
                elif ch in (21, curses.KEY_SR):
                    scroll -= JUMP_ROWS
                elif ch in (curses.KEY_NPAGE, ord(" ")):
                    scroll += visible
                elif ch in (curses.KEY_PPAGE, ord("b")):
                    scroll -= visible
                elif ch in (curses.KEY_HOME, ord("g")):
                    scroll = 0
                elif ch in (curses.KEY_END, ord("G")):
                    scroll = len(lines)
                elif ch == ord("y"):
                    if not prompt:
                        self.flash_msg = "No prompt to copy"
                    else:
                        self.flash_msg = (
                            "Copied prompt" if _copy_to_clipboard(prompt)
                            else "Copy failed"
                        )
                    return
                elif ch in (ord("q"), ord("h"), curses.KEY_LEFT):
                    return
                elif ch == 27:
                    return
        finally:
            self._enable_mouse()
