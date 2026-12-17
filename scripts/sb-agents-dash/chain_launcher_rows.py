# Part of scripts/sb-agents-dash.py: chain launcher rows, job_action_entries.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Chain launcher rows (H) ─────────────────────────────────────────────────
# Pure helpers for the launcher modal (Dashboard._action_chain_launcher), fed
# by _chains.collect_chains. Every glyph is 1 cell, text presentation.

CHAIN_STATUS_GLYPHS = {
    "never": "◦", "running": "⟳", "done": "✓", "failed": "✗", "partial": "~",
    "queued": "↳",
}
CHAIN_STATUS_TEXT = {
    "never": "not run", "running": "running", "done": "done",
    "failed": "failed", "partial": "partial", "queued": "queued",
}
# Chain status → a STATE_COLORS key, so colours stay in one table.
CHAIN_STATUS_COLOR_KEY = {
    "never": "stale", "running": "running", "done": "done",
    "failed": "failed", "partial": "blocked", "queued": "paused",
}
CHAIN_JOB_GLYPHS = {
    "done": "✓", "failed": "✗", "stopped": "-", "blocked": "!", "stuck": "!",
    "working": "⟳", "running": "⟳", "starting": "⟳", "open": "⟳",
}

ROW_CL_CHAIN = "chain"
ROW_CL_JOB = "job"
ROW_CL_NOTE = "note"


def _fit_pad(s, cells):
    """`s` cut to `cells` columns (with … when cut), padded with spaces."""
    if cells <= 0:
        return ""
    if display_width(s) > cells:
        s = fit_cells(s, cells - 1) + "…"
    return s + " " * (cells - display_width(s))


def chain_launcher_rows(chains, expanded, query=""):
    """Flatten chains into launcher rows: one per chain whose title or path
    fuzzy-matches `query`; under each chain whose path is in `expanded`, one
    row per job of its latest run (a note row when no job is left)."""
    rows = []
    for c in chains:
        if query and not fuzzy_match(query, f"{c['title']} {c['rel']}"):
            continue
        rows.append({"kind": ROW_CL_CHAIN, "chain": c})
        if c["path"] not in expanded:
            continue
        if c.get("jobs"):
            rows.extend({"kind": ROW_CL_JOB, "chain": c, "job": j} for j in c["jobs"])
        elif c.get("status") != "never":
            rows.append({"kind": ROW_CL_NOTE, "chain": c,
                         "text": "no jobs listed for this run (archived?)"})
    return rows


def chain_can_expand(chain):
    """A chain row has something under it once it has run. One that is only
    queued (waiting as a queue step) has not."""
    return bool(chain.get("jobs")) or chain.get("status", "never") not in (
        "never", "queued",
    )


def chain_launcher_line(row, expanded, width):
    """One launcher row as [(text, color_key)] segments filling `width`
    cells; color_key is a STATE_COLORS key, "dim" or None. The title (or
    step name) is cut first, then the date and the step count drop."""
    if row["kind"] == ROW_CL_NOTE:
        return [(_fit_pad(f"      {row['text']}", width), "dim")]
    if row["kind"] == ROW_CL_JOB:
        j = row["job"]
        state = j.get("state") or "unknown"
        head = f"    {CHAIN_JOB_GLYPHS.get(state, '◦')} {j['step']}/{j['total']}  "
        tail = f"  {state} "
        room = max(0, width - display_width(head) - display_width(tail))
        return [(head, state), (_fit_pad(j.get("name") or "", room), None),
                (tail, state)]
    c = row["chain"]
    status = c.get("status", "never")
    arrow = ("▾" if c["path"] in expanded else "▸") if chain_can_expand(c) else " "
    head = f" {arrow} {CHAIN_STATUS_GLYPHS.get(status, '◦')} "
    status_text = f"{CHAIN_STATUS_TEXT.get(status, status):<7}"
    steps = f"{c['steps']} step" + ("" if c["steps"] == 1 else "s")
    date = c.get("last_run") or "—"
    room = 0
    for meta in (f"  {steps:>8}  {status_text}  {date:<16} ",
                 f"  {steps:>8}  {status_text} ", f"  {status_text} "):
        room = width - display_width(head) - display_width(meta)
        if room >= 12:
            break
    key = CHAIN_STATUS_COLOR_KEY.get(status)
    return [(head, key), (_fit_pad(c["title"], max(0, room)), None),
            (meta, key if status in ("running", "failed") else "dim")]


def job_scope_entry(all_projects):
    """Actions-menu entry for *: this project's jobs ↔ every project's."""
    return (
        "Show only this project's jobs" if all_projects
        else "Show jobs from all projects",
        "*", "_action_toggle_scope", (),
    )


# ≡ / right-click menu on the Jobs tab: the mode is the dashboard's, not a row's.
JOB_MODE_MENU_ENTRY = (
    "Mode for new Claude jobs…", "M", "_action_pick_job_mode", (),
)

# Shown in every Jobs-tab actions menu: undo is not tied to a row.
UNDO_MENU_ENTRIES = [
    ("Undo last change", "u", "_action_undo", ()),
    ("Redo", "Ctrl-Y", "_action_redo", ()),
]


def _new_work_entries(where=""):
    """The entries that start new work, in menu order. `where` is
    " in this group" on a group header, where the new job joins the group."""
    entries = [(f"New Claude job{where}…", "n / Ctrl-N", "_action_new_job", ())]
    if devin_available():
        entries.append((
            f"New Devin session{where}…", "N / Ctrl-Alt-N", "_action_new_devin", (),
        ))
    entries.append(("Chain launcher…", "H", "_action_chain_launcher", ()))
    return entries


def _queue_after_entries(verb, what):
    """Queue more work behind a row: `verb` is "Run" on a job and "Queue" on
    a queue row, `what` is "one" or "chain"."""
    entries = [(
        f"{verb} a Claude job after this {what}…", "A", "_action_queue_after", (),
    )]
    if devin_available():
        entries.append((
            f"{verb} a Devin session after this {what}…", "Ctrl-Alt-A",
            "_action_queue_after_devin", (),
        ))
    entries.append(("Queue editor…", "C", "_action_queue_editor", ()))
    return entries


def job_action_entries(row, n_selected):
    """Actions-menu entries (label, key, method, args) for the Jobs tab.

    Every row kind lists its entries in the same order of groups, so an
    action sits in the same part of the menu whatever the row is. A new
    entry goes in its group, not at the end:

    1. view      what Enter does, then the other ways to look at the row
    2. run       background command, pause / resume, stop, launch now
    3. PRs       the linked PRs, then the link itself
    4. next      what the row will run (a queue row), duplicate, work
                 queued after it, parking it
    5. marks     active, current, pin, done, tier
    6. organize  rename, groups, move up / down
    7. copy      the name
    8. remove    archive, then delete: always the row's last entries
    9. dashboard new work and prompt history, which belong to no row
                 (_action_menu adds undo, redo and the project scope after)
    """
    if row is None:
        return [
            *_new_work_entries(),
            ("Prompt history…", "I", "_action_prompt_history", ()),
        ]
    kind = row.get("kind")
    if kind in JOB_ROW_KINDS and row.get("_pending"):
        return [
            ("This step hasn't started yet", "", "", ()),
        ]
    marks = [
        ("Toggle active ⭐", "!", "_action_active", ()),
        ("Toggle current 🔥", "c", "_action_current", ()),
        ("Toggle pin 📌", "t", "_action_pin", ()),
        ("Toggle done ✅", "D", "_action_done", ()),
        ("Promote tier", "+", "_action_tier", (1,)),
        ("Demote tier", "-", "_action_tier", (-1,)),
    ]
    moves = [
        ("Move up", "<", "_action_move", (-1,)),
        ("Move down", ">", "_action_move", (1,)),
    ]
    queue_moves = [
        ("Move up in the queue", "<", "_action_move", (-1,)),
        ("Move down in the queue", ">", "_action_move", (1,)),
    ]
    if n_selected > 0:
        return [
            # run
            ("Pause / resume", "Ctrl-P", "_action_pause", ()),
            ("Stop", "K", "_action_stop", ()),
            # PRs
            ("Link to a PR…", "L", "_action_link_pr", ()),
            # next
            ("Park in a queue…", "Q", "_action_move_to_queue", ()),
            *marks,
            # organize
            ("New group from selection…", "G", "_action_new_group", ()),
            ("Add to a group…", "Ctrl-G", "_action_add_to_group", ()),
            # copy
            ("Copy names", "y", "_action_copy", ()),
            # remove
            ("Archive", "a", "_action_archive", ()),
            ("Delete", "x", "_action_kill", ()),
        ]
    if kind == ROW_SEPARATOR:
        return []
    if kind == ROW_GROUP_HEADER:
        if not row.get("collapsible"):
            return []
        return [("Expand / collapse", "Enter / e", "_toggle_group", (row["group_id"],))]
    if kind == ROW_JOB_PR:
        # The row is a PR: view it, work on it, then where else it shows.
        # Unlinking takes the row away, so it is last.
        return [
            ("Open PR in browser", "Enter", "_open_job_pr", (row,)),
            ("Review diff & comments…", "d / v", "_action_pr_diff", ()),
            ("Dispatch AI review…", "R", "_action_pr_review", ()),
            ("New fix job (checks & review comments)…", "F", "_action_pr_fix", ()),
            ("Fix until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            *([("Fix until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,))]
              if devin_available() else []),
            ("Approve the PR…", "", "_action_pr_approve", ()),
            ("Jump to PR in PRs tab", "J", "_action_jump_pr_tab", ()),
            ("Collapse back to the job", "←", "_collapse_chain_at_cursor", ()),
            ("Unlink PR from job", "L", "_action_link_pr", ()),
        ]
    if kind == ROW_QUEUE_HEADER:
        return [
            ("Expand / collapse", "Enter / e", "_toggle_expand", ()),
            ("Rename queue…", "Ctrl-R", "_action_rename_queue", ()),
            ("Delete this queue", "x", "_action_kill", ()),
            ("Delete every fully failed queue", "",
             "_action_clear_failed_queues", ()),
        ]
    if kind == ROW_QUEUED and row.get("held"):
        # Only what works on a parked job; the edits are refused. Its model
        # can change, but only a Claude job's. Priority tags (active, current,
        # pin, done, tier) act on the underlying job via _resolve_ids.
        model = [] if row.get("backend") == "devin" else [
            ("Model & effort (from its turn on)…", "Ctrl-O",
             "_action_queued_model_effort", ()),
        ]
        return [
            # view
            ("Open transcript (read-only)", "Enter", "_enter_job", ()),
            ("View original prompt", "i", "_action_view_prompt", ()),
            # run
            ("Resume now (ahead of the queue)…", "Ctrl-P", "_action_pause", ()),
            # p flags the entry, as on any queue row: the job stays parked.
            ("Unpause (the queue resumes it at its turn)" if row.get("paused")
             else "Pause (the queue will skip it)", "p", "_action_pin", ()),
            # next
            *model,
            *_queue_after_entries("Queue", "one"),
            # marks: on a queue row the pin key pauses the queue step, so the
            # job's own pin has no key here
            ("Toggle active ⭐", "!", "_action_active", ()),
            ("Toggle current 🔥", "c", "_action_current", ()),
            ("Toggle pin 📌", "", "_action_pin_jobs", ()),
            ("Toggle done ✅", "D", "_action_done", ()),
            ("Promote tier", "+", "_action_tier", (1,)),
            ("Demote tier", "-", "_action_tier", (-1,)),
            # organize
            *queue_moves,
            # remove
            ("Take out of the queue (stays paused)", "X",
             "_action_unqueue_paused", ()),
            ("Delete", "x", "_action_kill", ()),
        ]
    if kind == ROW_QUEUED and row.get("chain_header"):
        # A chain queued as a queue step: a chain header that takes the
        # queue's own actions. What it offers follows how far it has got.
        entries = [
            # view
            ("Expand / collapse chain", "Enter / e", "_toggle_expand", ()),
            ("View chain file", "v / i", "_peek_job", ()),
        ]
        # run
        if row.get("chain_running"):
            entries += [
                ("Pause / resume the running step", "Ctrl-P", "_action_pause", ()),
                ("Stop the running step", "K", "_action_stop", ()),
            ]
        elif row.get("chain_started"):
            entries.append((
                "Start again (resumes after the completed steps)…", "",
                "_action_launch_queued_now", (row,),
            ))
        else:
            entries += [
                ("Start now (skip the wait)…", "",
                 "_action_launch_queued_now", (row,)),
                ("Unpause (the queue starts it at its turn)" if row.get("paused")
                 else "Pause (the queue will skip it)", "p", "_action_pin", ()),
            ]
        entries += [
            # next
            *_queue_after_entries("Queue", "chain"),
            # organize
            *queue_moves,
            # remove
            ("Take out of the queue (the chain keeps running)"
             if row.get("chain_running") else "Remove from queue",
             "x", "_action_kill", ()),
        ]
        return entries
    if kind == ROW_QUEUED:
        return [
            # view
            ("Launch now (skip the wait)", "Enter", "_enter_job", ()),
            ("View queued prompt", "v", "_peek_job", ()),
            # run
            ("Pause / resume", "p / Ctrl-P", "_action_pin", ()),
            # next: what it will run, then what runs after it
            ("Edit queued prompt…", "i", "_action_view_prompt", ()),
            ("Model, effort & mode…", "Ctrl-O", "_action_queued_model_effort", ()),
            *([("Switch backend (Claude ↔ Devin)", "B", "_action_queued_backend", ())]
              if devin_available() else []),
            *_queue_after_entries("Queue", "one"),
            # organize
            ("Rename queued job…", "Ctrl-R", "_action_rename", ()),
            *queue_moves,
            # remove
            ("Take out of the queue (launches it paused)…", "X",
             "_action_unqueue_paused", ()),
            ("Delete", "x", "_action_kill", ()),
        ]
    if kind == ROW_JOBGROUP_HEADER and row.get("pr_url"):
        return [
            # view
            ("Expand / collapse group", "Enter / e", "_toggle_expand", ()),
            ("Open PR in browser", "P", "_action_open_job_prs", ()),
            ("Review PR diff & comments…", "d", "_action_pr_diff", ()),
            # PRs
            ("Dispatch AI review…", "R", "_action_pr_review", ()),
            ("New fix job (checks & review comments)…", "F", "_action_pr_fix", ()),
            ("Fix until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            *([("Fix until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,))]
              if devin_available() else []),
            ("Jump to PR in PRs tab", "J", "_action_jump_pr_tab", ()),
            # next
            *_new_work_entries(" in this group"),
            *marks,
        ]
    if kind == ROW_JOBGROUP_HEADER:
        return [
            # view
            ("Expand / collapse group", "Enter / e", "_toggle_expand", ()),
            # run
            ("Pause / resume members", "Ctrl-P", "_action_pause", ()),
            # next
            *_new_work_entries(" in this group"),
            *marks,
            # organize
            ("Rename group…", "Ctrl-R", "_action_rename", ()),
            ("New parent group around this group…", "G", "_action_new_group", ()),
            ("Nest under a group… / un-nest", "Ctrl-G", "_action_add_to_group", ()),
            *moves,
            # remove
            ("Dissolve group (jobs are kept)", "x", "_action_kill", ()),
        ]
    if kind != ROW_CHAIN_HEADER and kind not in JOB_ROW_KINDS:
        return []
    is_chain = kind == ROW_CHAIN_HEADER
    finished = _job_row_finished(row)
    live = not finished or (not is_chain and (
        bool(row.get("mem_kb"))
        or (row.get("backend") == "devin" and bool(row.get("pid")))
    ))

    if is_chain:
        view = [("Expand / collapse chain", "Enter / e", "_toggle_expand", ())]
    else:
        view = [
            ("Resume Devin session" if row.get("backend") == "devin"
             else "Open in Claude", "Enter", "_enter_job", ()),
            ("Peek at transcript", "v", "_peek_job", ()),
            ("View given name" if row.get("given_name")
             else "View original prompt", "i", "_action_view_prompt", ()),
            ("Show full name", "w", "_action_toggle_full_name", ()),
        ]

    # The least drastic first: look at what a stuck job waits on, end only
    # that command, freeze the job, stop it.
    run = []
    if not is_chain and (row.get("state") == "stuck" or row.get("bg_ack")):
        # stop it, keep waiting, or leave it running: the W dialog
        run.append(("Background command: what it waits on…", "W",
                    "_action_bg_command", ()))
    if not is_chain and row.get("state") == "stuck":
        # the job is told the command ended, and carries on
        run.append(("Stop its background command…", "", "_action_stop_bg", ()))
    if is_chain:
        if not finished:
            run.append(("Pause / resume steps", "Ctrl-P", "_action_pause", ()))
    elif row.get("paused"):
        run.append(("Resume", "Ctrl-P", "_action_pause", ()))
    elif live:
        run.append(("Pause", "Ctrl-P", "_action_pause", ()))
    if live:
        run.append(("Stop", "K", "_action_stop", ()))

    prs = []
    if not is_chain and row.get("prs"):
        prs += [
            ("Expand / collapse linked PRs", "e", "_toggle_expand", ()),
            ("Open linked PRs in browser", "P", "_action_open_job_prs", ()),
            ("Dispatch AI review of a linked PR…", "R", "_action_pr_review", ()),
            ("New fix job for a linked PR…", "F", "_action_pr_fix", ()),
            ("Fix a linked PR until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            *([("Fix a linked PR until clean (loop) as Devin…", "",
                "_action_pr_fix_loop", (True,))] if devin_available() else []),
            ("Jump to a linked PR in PRs tab", "J", "_action_jump_pr_tab", ()),
        ]
    prs.append(("Link to a PR…", "L", "_action_link_pr", ()))

    following = []
    if not is_chain:
        following.append(("Duplicate (same prompt)", "d", "_action_duplicate", ()))
        following += _queue_after_entries("Run", "one")
    following.append((
        "Park chain in a queue…" if is_chain or kind == ROW_CHAIN_STEP
        else "Park in a queue…", "Q", "_action_move_to_queue", (),
    ))

    organize = [
        ("Rename chain…" if is_chain else "Rename…", "Ctrl-R", "_action_rename", ()),
        ("New group from this chain…" if is_chain else "New group from this job…",
         "G", "_action_new_group", ()),
        ("Add to a group…", "Ctrl-G", "_action_add_to_group", ()),
        *moves,
    ]
    copy = [("Copy chain name" if is_chain else "Copy name", "y", "_action_copy", ())]
    remove = []
    if finished:
        remove.append(("Archive", "a", "_action_archive", ()))
    remove.append(("Delete", "x", "_action_kill", ()))
    dashboard = [
        *_new_work_entries(),
        ("Prompt history…", "I", "_action_prompt_history", ()),
    ]
    return [
        *view, *run, *prs, *following, *marks, *organize, *copy, *remove,
        *dashboard,
    ]
