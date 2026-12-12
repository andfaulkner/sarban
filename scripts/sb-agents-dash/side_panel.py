# Part of scripts/sb-agents-dash.py: panel helpers, global / docker / PR / Jira action entries.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Side panel (docs/todos/todo-agents-job-panel.md) ─────────────────────

PANEL_POLL_SECS = 2.0          # safety-net re-query while a panel is open
PANEL_WIDTH_SAVE_DELAY = 0.4   # debounce before a moved divider is saved
PANEL_RESIZE_STEP = 4          # columns per "Panel wider / narrower"
OPEN_MODE_PANEL = "panel"
OPEN_MODE_FULL = "full"
OPEN_MODES = (OPEN_MODE_PANEL, OPEN_MODE_FULL)
PANEL_SPLIT_COLS = _panel.MIN_DASH_COLS + 1 + _panel.MIN_PANEL_COLS
# Outcome first: a 60-column window cuts the rest.
PANEL_NARROW_MSG = (
    f"Opened full screen: the side panel needs {PANEL_SPLIT_COLS} columns"
)
_FOCUS_REPORTS = ((27, 91, 73), (27, 91, 79))  # ESC[I gained, ESC[O lost
_PASTE_START = (27, 91, 50, 48, 48, 126)       # ESC[200~


def split_focus_reports(codes):
    """Take terminal focus reports (ESC[I / ESC[O) out of the codes read
    after an ESC, so they never act as a lone Esc or get typed into a field.

    `codes` are the getch codes that followed the ESC. Returns
    (esc, rest, n): n reports were removed; when `esc` is True an ESC is
    still there and `rest` are its trailing codes (the caller carries on as
    if only those had arrived); when False, `rest` are plain keys that
    followed the reports (empty when the burst held nothing else). A
    bracketed paste is data and is returned untouched."""
    full = [27, *codes]
    if tuple(full[:len(_PASTE_START)]) == _PASTE_START:
        return True, list(codes), 0
    out, n, i = [], 0, 0
    while i < len(full):
        if tuple(full[i:i + 3]) in _FOCUS_REPORTS:
            n += 1
            i += 3
            continue
        out.append(full[i])
        i += 1
    if not n:
        return True, list(codes), 0
    if out and out[0] == 27:
        return True, out[1:], n
    return False, out, n


def reveal_ancestors(rows, jid):
    """From rows built with every chain, group and section expanded: the
    chain names and group / section ids that fold job `jid` away, as
    (chains, group_ids). (None, None) when `jid` is not in `rows`."""
    idx = next(
        (i for i, r in enumerate(rows)
         if r.get("id") == jid and r.get("kind") in JOB_ROW_KINDS),
        None,
    )
    if idx is None:
        return None, None
    chains, gids = set(), set()
    level = rows[idx].get("indent") or 0
    if rows[idx].get("queue_chain"):
        # A step of a chain queued as a queue step: that chain folds by
        # its row id (queue_chain_key).
        chains.add(queue_chain_key(rows[idx]["queue_chain"]))
    for r in reversed(rows[:idx]):
        kind = r.get("kind")
        if kind == ROW_GROUP_HEADER:
            # Sections are top level: the first one above holds the job.
            if r.get("collapsible") and r.get("group_id"):
                gids.add(r["group_id"])
            break
        # Any shallower row is the next level up, header or not: from a
        # chain nested under a job, the job row ends the chain's level.
        indent = r.get("indent") or 0
        if indent < level:
            if kind == ROW_CHAIN_HEADER:
                chains.add(r["name"])
            elif kind == ROW_JOBGROUP_HEADER and r.get("group_id"):
                gids.add(r["group_id"])
            level = indent
    return chains, gids


# Which pane is active, and which row is open (step 3 of the plan). Both
# glyphs are one cell (east-asian width A, like ● and ─ already in use).
OPEN_ROW_GLYPH = "▶"       # right edge of the open job's row, and the sticky line
HOLLOW_CURSOR_GLYPH = "▏"  # the cursor row while the job pane is active
OPEN_ROW_CELLS = 2         # " ▶" reserved at the right edge of the open row
STICKY_OPEN_HINT = "o = go to it"


def sticky_open_needed(open_idx, scroll, shown):
    """Whether the sticky `▶ open: …` line is drawn: the open job's row index
    `open_idx` (None = not in the list) is not among the `shown` rows that
    start at `scroll`."""
    return open_idx is None or not scroll <= open_idx < scroll + shown


def sticky_open_text(state, name, width):
    """The sticky line for the open job at `width` cells: the name is cut
    first, then the hint goes."""
    lead = f" {OPEN_ROW_GLYPH} open: "
    state = f"{state} " if state else ""
    name = " ".join(str(name or "").split())
    hint = f"   {STICKY_OPEN_HINT}"
    room = width - display_width(lead) - display_width(state) - display_width(hint)
    if room < 8:
        hint = ""
        room = width - display_width(lead) - display_width(state)
    if display_width(name) > room:
        name = fit_cells(name, max(0, room - 1)) + "…" if room > 1 else ""
    return fit_cells(lead + state + name + hint, width)


def panel_footer_hints(tab_jobs, shift_tab=False, zoomed=False, jobs_tab=None):
    """Footer lead while a panel is open: the panel keys, before the tab's own
    hints, since a narrow pane clips the footer from the right. Kept short:
    a 60-column dashboard pane has room for little else. The resize keys
    are left to the help, the ≡ menu and the divider itself. `tab_jobs` is
    the Jobs table (not its zombie view), which has o and O; `jobs_tab` is
    the Jobs tab in either view (default: same as `tab_jobs`), where Tab is
    the switch key."""
    jobs_tab = tab_jobs if jobs_tab is None else jobs_tab
    switch = "Tab" if jobs_tab else "⇧Tab" if shift_tab else "^⇧→"
    parts = [f"{switch}=panel"]
    if tab_jobs:
        parts += ["o=find open job", "O=full"]
    elif not zoomed:
        # The dashboard only shows zoomed in a window too narrow to split,
        # where full screen / back does nothing.
        parts.append("^⇧↑=full")
    return " " + "  ".join(parts) + "  │"


def hollow_cursor_x(row, hidden):
    """Column of the hollow cursor marker for `row`: a cell that is always
    blank on that kind of row, so the marker never covers a glyph."""
    kind = row.get("kind")
    indent = ROW_INDENT_CELLS * row_pad(row)
    lead = column_x("sel", hidden)         # the done and icon columns
    if kind == ROW_PR_JOB:
        return 3                   # "     ├ " (never indented)
    if kind == ROW_QUEUED:         # laid out as a job row at the parent's level
        return lead + ROW_INDENT_CELLS * queued_layout(row)["pad"] + 1
    if kind == ROW_JOB_PR:
        return indent + 3          # inside the blank run before ├
    if kind == ROW_QUEUE_HEADER:
        return 0                   # leftmost cell
    if kind == ROW_GROUP_HEADER:
        return lead + 1            # between the lead and the section name
    if kind == ROW_PR:
        return 2                   # the selection mark cell (● when selected)
    return lead + indent + 1       # job, chain and group rows: between the
                                   # Sel mark and the row glyph


def load_open_mode(prefs=None):
    prefs = _load_dash_prefs() if prefs is None else prefs
    mode = prefs.get("open_mode")
    return mode if mode in OPEN_MODES else OPEN_MODE_PANEL


def load_panel_shift_tab(prefs=None):
    prefs = _load_dash_prefs() if prefs is None else prefs
    val = prefs.get("panel_shift_tab", False)
    return val if isinstance(val, bool) else False


def panel_switch_keys(shift_tab=False, jobs_tab=False):
    """Keys that switch panes, for the menu: Tab only on the Jobs tab."""
    keys = "Ctrl-Shift-← → / Ctrl-Cmd-← → / Cmd-Option-← →"
    if shift_tab:
        keys = f"Shift-Tab / {keys}"
    return f"Tab / {keys}" if jobs_tab else keys


def panel_menu_entries(shift_tab=False, jobs_tab=False):
    """Global-menu entries (label, key, method, args) while a panel is open."""
    return [
        ("Switch panel", panel_switch_keys(shift_tab, jobs_tab),
         "_action_panel_switch", ()),
        ("Full screen / back to side panel", "Ctrl-Shift-↑ / ↓",
         "_action_panel_zoom", ()),
        ("Find the open job", "o", "_action_find_open_job", ()),
        ("Close panel", "← on its row", "_action_close_panel", ()),
        ("Panel wider", "Alt-Shift-←", "_action_panel_resize", (PANEL_RESIZE_STEP,)),
        ("Panel narrower", "Alt-Shift-→", "_action_panel_resize",
         (-PANEL_RESIZE_STEP,)),
        ("Reset panel width", "double-click divider", "_action_panel_reset_width", ()),
    ]


def panel_job_entries(open_mode=OPEN_MODE_PANEL, is_open=False):
    """Job Actions-menu entries for opening a job in the host: the key that
    does each one by default, or what they do on the job already open."""
    if is_open:
        return [
            ("Go to the side panel", "Enter", "_action_open_panel", ()),
            ("Full screen / back to side panel", "O", "_action_open_full", ()),
            ("Close the side panel", "←", "_action_close_panel", ()),
        ]
    full = open_mode == OPEN_MODE_FULL
    return [
        ("Open in side panel", "" if full else "Enter", "_action_open_panel", ()),
        ("Open full screen", "Enter / O" if full else "O", "_action_open_full", ()),
    ]


def with_panel_job_entries(entries, open_mode=OPEN_MODE_PANEL, is_open=False):
    """A job row's Actions-menu entries inside the host: the plain "Open in
    Claude" / "Resume Devin session" entry (method _enter_job) is replaced by
    the side panel / full screen pair from panel_job_entries."""
    at = next((i for i, e in enumerate(entries) if e[2] == "_enter_job"), 0)
    rest = [e for e in entries if e[2] != "_enter_job"]
    return [*rest[:at], *panel_job_entries(open_mode, is_open), *rest[at:]]


def global_action_entries(tab, all_projects, panel=None):
    """Entries (label, key, method, args) for the right-click menu on empty
    space: only actions that belong to no job, PR, ticket or container.
    `panel` is None, or {"shift_tab": bool} while a side panel is open: its
    entries then come just before Settings, on every tab."""
    entries = _global_tab_entries(tab, all_projects)
    if panel is None:
        return entries
    at = next(
        (i for i, e in enumerate(entries) if e[2] == "_action_settings"),
        len(entries),
    )
    return [*entries[:at],
            *panel_menu_entries(panel.get("shift_tab", False), tab == TAB_JOBS),
            *entries[at:]]


def _global_tab_entries(tab, all_projects):
    tail = [
        ("Restart dashboard (load new code)", "", "_action_restart_dashboard", ()),
        ("Help", "?", "_show_help", ()),
    ]
    settings = ("Settings", "S", "_action_settings", ())
    if tab == TAB_JIRA:
        return [
            ("Watch a ticket by key…", "W", "_action_jira_watch_key", ()),
            ("Filter presets…", "F", "_action_jira_presets", ()),
            ("Sync now", "r", "_action_jira_sync", ()),
            ("Full sync", "R", "_action_jira_full_sync", ()),
            ("Sort by…", "b", "_action_pick_jira_sort_mode", ()),
            ("Cycle sort", "g", "_jira_cycle_sort", ()),
            settings, *tail,
        ]
    if tab == TAB_DOCKER:
        return [
            ("Refresh now", "r", "_action_docker_refresh", ()),
            settings, *tail,
        ]
    if tab == TAB_PRS:
        return [settings, *tail]
    return [
        *job_action_entries(None, 0),
        JOB_MODE_MENU_ENTRY,
        *UNDO_MENU_ENTRIES,
        job_scope_entry(all_projects),
        settings, *tail,
    ]


def docker_action_entries(container, n_selected):
    """Actions-menu entries (label, key, method, args) for the Docker tab."""
    running = container is not None and _docker.is_running(container)
    entries = [
        ("View logs…", "Enter / l", "_action_docker_logs", ()),
        ("Inspect…", "i", "_action_docker_info", ()),
        ("Restart…", "R", "_action_docker_restart", ()),
        ("Stop…" if running else "Start…", "x", "_action_docker_toggle", ()),
        ("Pin / unpin", "t", "_action_docker_pin", ()),
        ("Copy name", "y", "_action_docker_copy", ()),
        ("Refresh now", "r", "_action_docker_refresh", ()),
    ]
    if n_selected > 1:
        return [e for e in entries if e[2] not in ("_action_docker_logs", "_action_docker_info")]
    return entries


def pr_action_entries(row, targets):
    """Actions-menu entries (label, key, method, args) for the PRs tab."""
    if row is not None and row.get("kind") == ROW_PR_JOB and not targets:
        return [
            ("Open job in Claude", "Enter", "_action_pr_open", ()),
            ("Peek at transcript", "v", "_peek_pr_job", ()),
            ("Review diff & comments…", "d", "_action_pr_diff", ()),
            ("Approve the PR…", "A", "_action_pr_approve", ()),
            ("Unlink job from this PR", "L", "_action_pr_link_job", ()),
            ("New fix job for the PR…", "n", "_action_pr_fix", ()),
            ("Fix the PR until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            ("Fix the PR until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,)),
            ("Open the PR's Slack thread", "s", "_action_pr_open_slack", ()),
            ("View the PR's Slack thread & reply…", "", "_action_pr_thread", ()),
            ("Collapse back to the PR", "←", "_collapse_pr_at_cursor", ()),
        ]
    if not targets:
        return []
    entries = [("Open in browser", "Enter / o", "_action_pr_open", ())]
    if len(targets) == 1 and not targets[0].get("is_issue"):
        entries.append(("Review diff & comments…", "d", "_action_pr_diff", ()))
        entries.append(("Approve PR…", "A", "_action_pr_approve", ()))
    if any(t.get("slack_permalink") for t in targets):
        entries.append(("Open Slack review thread", "s", "_action_pr_open_slack", ()))
        entries.append(("View Slack thread & reply…", "v", "_action_pr_thread", ()))
    if any(not t.get("is_issue") for t in targets):
        entries.append(("Dispatch AI review…", "R", "_action_pr_review", ()))
        entries.append(("New fix job…", "n", "_action_pr_fix", ()))
        entries.append(("Fix until clean (loop)…", "U", "_action_pr_fix_loop", ()))
        entries.append(("Fix until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,)))
        entries.append(("Link a job…", "L", "_action_pr_link_job", ()))
    if len(targets) == 1 and targets[0].get("job_count"):
        entries.append(("Expand / collapse linked jobs", "e", "_toggle_pr_expand", ()))
    entries.extend([
        ("Toggle active ⭐", "!", "_action_pr_active", ()),
        ("Toggle current 🔥", "c", "_action_pr_current", ()),
        ("Toggle pin 📌", "t", "_action_pr_pin", ()),
        ("Promote tier", "+", "_action_pr_tier", (1,)),
        ("Demote tier", "-", "_action_pr_tier", (-1,)),
        ("Copy URL(s)", "y", "_action_pr_copy", ()),
    ])
    return entries


def jira_action_entries(card, n_selected):
    """Actions-menu entries (label, key, method, args) for the Jira tab."""
    entries = []
    if card is not None or n_selected:
        entries += [
            ("Ticket details", "Enter", "_action_jira_modal", ()),
            ("Open in browser", "o", "_action_jira_open", ()),
            ("Copy key", "y", "_action_jira_copy", ("key", "key")),
            ("Copy URL", "Y", "_action_jira_copy", ("url", "URL")),
            ("Change status…", "s", "_action_jira_status", ()),
            ("Assign…", "a", "_action_jira_assign", ()),
            ("Assign to me", "A", "_action_jira_assign_me", ()),
            ("Hide ghost / Done ticket", "H", "_action_jira_hide", ()),
            ("Implement with Claude…", "n / Ctrl-N", "_action_jira_implement", ()),
            ("Implement with Devin…", "N / Ctrl-Alt-N", "_action_jira_implement_devin", ()),
            ("Fix a linked PR until clean (loop)…", "U", "_action_jira_fix_loop", ()),
            ("Fix a linked PR until clean (loop) as Devin…", "", "_action_jira_fix_loop", (True,)),
            ("Link / unlink a job…", "L", "_action_jira_link_job", ()),
            ("Open linked PRs", "P", "_action_jira_open_prs", ()),
            ("Jump to jobs tab", "J", "_action_jira_jump_jobs", ()),
            ("Toggle active ⭐", "!", "_action_jira_active", ()),
            ("Toggle current 🔥", "c", "_action_jira_current", ()),
            ("Toggle pin 📌", "t", "_action_jira_pin", ()),
            ("New ticket group from selection…", "G", "_action_jira_new_group", ()),
            ("Add to a ticket group… / remove", "Ctrl-G", "_action_jira_add_to_group", ()),
            ("Rename ticket group…", "Ctrl-R", "_action_jira_rename_group", ()),
            ("Promote tier", "+", "_action_jira_tier", (1,)),
            ("Demote tier", "-", "_action_jira_tier", (-1,)),
            ("Watch / unwatch", "w", "_action_jira_watch", ()),
            ("Expand / collapse description", "e", "_action_jira_expand", ()),
            ("Expand / collapse all descriptions", "E", "_action_jira_expand_all", ()),
            ("Edit description…", "D", "_action_jira_edit_description", ()),
            ("Comments…", "v", "_action_jira_comments", ()),
            ("Fold / unfold group", "x", "_jira_fold", ()),
            ("Open current 🔥 ticket(s)", "O", "_action_jira_open_current", ()),
        ]
    entries += [
        ("Watch a ticket by key…", "W", "_action_jira_watch_key", ()),
        ("Filter presets…", "F", "_action_jira_presets", ()),
        ("Sync now", "r", "_action_jira_sync", ()),
        ("Full sync", "R", "_action_jira_full_sync", ()),
        ("Sort by…", "b", "_action_pick_jira_sort_mode", ()),
        ("Cycle sort", "g", "_jira_cycle_sort", ()),
        ("Settings", "S", "_action_settings", ()),
    ]
    return entries


def jira_card_links_from(jira_links, jobs, pr_by_url, pr_abbrevs, activity):
    """{key: {"prs": [(label, url)], "jobs": n, "blocked": n, "working": n}} for the cards."""
    states = {
        job["_id"]: _helper.effective_state(job, activity.get(job["_id"]))
        for job in jobs
    }
    card_links = {}
    for key, entry in jira_links.items():
        labels = []
        for url, _ in entry["prs"]:
            m = PR_URL_RE.search(url)
            repo, number = (m.group(2), m.group(3)) if m else ("", "")
            abbrev = pr_abbrevs.get(repo) or repo_abbrev(repo)
            labels.append((f"{abbrev}#{number}{pr_card_glyph(pr_by_url.get(url))}", url))
        job_states = [states.get(jid, "") for jid, _ in entry["jobs"]]
        card_links[key] = {
            "prs": labels,
            "jobs": len(job_states),
            "blocked": sum(1 for st in job_states if st == "blocked"),
            "working": sum(1 for st in job_states if st not in _helper.TERMINAL_STATES),
        }
    return card_links
