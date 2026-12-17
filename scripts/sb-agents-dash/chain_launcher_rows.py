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


def job_action_entries(row, n_selected):
    """Actions-menu entries (label, key, method, args) for the Jobs tab."""
    if row is None:
        entries = [
            ("New Claude job…", "n / Ctrl-N", "_action_new_job", ()),
            ("Chain launcher…", "H", "_action_chain_launcher", ()),
        ]
        if devin_available():
            entries.append(("New Devin session…", "N / Ctrl-Alt-N", "_action_new_devin", ()))
        entries.append(("Prompt history…", "I", "_action_prompt_history", ()))
        return entries
    kind = row.get("kind")
    if kind in JOB_ROW_KINDS and row.get("_pending"):
        return [
            ("This step hasn't started yet", "", "", ()),
        ]
    if n_selected > 0:
        return [
            ("Link to a PR…", "L", "_action_link_pr", ()),
            ("Toggle active ⭐", "!", "_action_active", ()),
            ("Toggle current 🔥", "c", "_action_current", ()),
            ("Toggle pin 📌", "t", "_action_pin", ()),
            ("Toggle done ✅", "D", "_action_done", ()),
            ("Promote tier", "+", "_action_tier", (1,)),
            ("Demote tier", "-", "_action_tier", (-1,)),
            ("New group from selection…", "G", "_action_new_group", ()),
            ("Add to a group…", "Ctrl-G", "_action_add_to_group", ()),
            ("Stop", "K", "_action_stop", ()),
            ("Pause / resume", "Ctrl-P", "_action_pause", ()),
            ("Park in a queue…", "Q", "_action_move_to_queue", ()),
            ("Archive", "a", "_action_archive", ()),
            ("Delete", "x", "_action_kill", ()),
            ("Copy names", "y", "_action_copy", ()),
        ]
    if kind == ROW_SEPARATOR:
        return []
    if kind == ROW_GROUP_HEADER:
        if not row.get("collapsible"):
            return []
        return [("Expand / collapse", "Enter / e", "_toggle_group", (row["group_id"],))]
    if kind == ROW_JOB_PR:
        return [
            ("Open PR in browser", "Enter", "_open_job_pr", (row,)),
            ("Review diff & comments…", "d / v", "_action_pr_diff", ()),
            ("Dispatch AI review…", "R", "_action_pr_review", ()),
            ("New fix job (checks & review comments)…", "F", "_action_pr_fix", ()),
            ("Fix until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            *([("Fix until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,))]
              if devin_available() else []),
            ("Jump to PR in PRs tab", "J", "_action_jump_pr_tab", ()),
            ("Approve the PR…", "", "_action_pr_approve", ()),
            ("Unlink PR from job", "L", "_action_link_pr", ()),
            ("Collapse back to the job", "←", "_collapse_chain_at_cursor", ()),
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
            ("Open transcript (read-only)", "Enter", "_enter_job", ()),
            ("Resume now (ahead of the queue)…", "Ctrl-P", "_action_pause", ()),
            # p flags the entry, as on any queue row: the job stays parked.
            ("Unpause (the queue resumes it at its turn)" if row.get("paused")
             else "Pause (the queue will skip it)", "p", "_action_pin", ()),
            ("Toggle active ⭐", "!", "_action_active", ()),
            ("Toggle current 🔥", "c", "_action_current", ()),
            ("Toggle pin 📌", "", "_action_pin_jobs", ()),
            ("Toggle done ✅", "D", "_action_done", ()),
            ("Promote tier", "+", "_action_tier", (1,)),
            ("Demote tier", "-", "_action_tier", (-1,)),
            ("View original prompt", "i", "_action_view_prompt", ()),
            *model,
            ("Move up in the queue", "<", "_action_move", (-1,)),
            ("Move down in the queue", ">", "_action_move", (1,)),
            ("Queue a Claude job after this one…", "A",
             "_action_queue_after", ()),
            *([("Queue a Devin session after this one…", "Ctrl-Alt-A",
                "_action_queue_after_devin", ())] if devin_available() else []),
            ("Queue editor…", "C", "_action_queue_editor", ()),
            ("Take out of the queue (stays paused)", "X",
             "_action_unqueue_paused", ()),
            ("Delete", "x", "_action_kill", ()),
        ]
    if kind == ROW_QUEUED and row.get("chain_header"):
        # A chain queued as a queue step: a chain header that takes the
        # queue's own actions. What it offers follows how far it has got.
        entries = [("Expand / collapse chain", "Enter / e", "_toggle_expand", ())]
        if row.get("chain_running"):
            entries += [
                ("Stop the running step", "K", "_action_stop", ()),
                ("Pause / resume the running step", "Ctrl-P", "_action_pause", ()),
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
            ("View chain file", "v / i", "_peek_job", ()),
            ("Move up in the queue", "<", "_action_move", (-1,)),
            ("Move down in the queue", ">", "_action_move", (1,)),
            ("Queue a Claude job after this chain…", "A",
             "_action_queue_after", ()),
            *([("Queue a Devin session after this chain…", "Ctrl-Alt-A",
                "_action_queue_after_devin", ())] if devin_available() else []),
            ("Queue editor…", "C", "_action_queue_editor", ()),
            ("Take out of the queue (the chain keeps running)"
             if row.get("chain_running") else "Remove from queue",
             "x", "_action_kill", ()),
        ]
        return entries
    if kind == ROW_QUEUED:
        return [
            ("Launch now (skip the wait)", "Enter", "_enter_job", ()),
            ("View queued prompt", "v", "_peek_job", ()),
            ("Edit queued prompt…", "i", "_action_view_prompt", ()),
            ("Model, effort & mode…", "Ctrl-O", "_action_queued_model_effort", ()),
            ("Rename queued job…", "Ctrl-R", "_action_rename", ()),
            ("Pause / resume", "p / Ctrl-P", "_action_pin", ()),
            *([("Switch backend (Claude ↔ Devin)", "B", "_action_queued_backend", ())]
              if devin_available() else []),
            ("Move up in the queue", "<", "_action_move", (-1,)),
            ("Move down in the queue", ">", "_action_move", (1,)),
            ("Queue a Claude job after this one…", "A",
             "_action_queue_after", ()),
            *([("Queue a Devin session after this one…", "Ctrl-Alt-A",
                "_action_queue_after_devin", ())] if devin_available() else []),
            ("Queue editor…", "C", "_action_queue_editor", ()),
            ("Take out of the queue (launches it paused)…", "X",
             "_action_unqueue_paused", ()),
            ("Delete", "x", "_action_kill", ()),
        ]
    flags = [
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
    if kind == ROW_JOBGROUP_HEADER and row.get("pr_url"):
        return [
            ("Expand / collapse group", "Enter / e", "_toggle_expand", ()),
            ("Open PR in browser", "P", "_action_open_job_prs", ()),
            ("Review PR diff & comments…", "d", "_action_pr_diff", ()),
            ("Dispatch AI review…", "R", "_action_pr_review", ()),
            ("New fix job (checks & review comments)…", "F", "_action_pr_fix", ()),
            ("Fix until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            *([("Fix until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,))]
              if devin_available() else []),
            ("Jump to PR in PRs tab", "J", "_action_jump_pr_tab", ()),
            *flags,
            ("New Claude job in this group…", "n / Ctrl-N", "_action_new_job", ()),
            ("Chain launcher…", "H", "_action_chain_launcher", ()),
            *([("New Devin session in this group…", "N / Ctrl-Alt-N", "_action_new_devin", ())]
              if devin_available() else []),
        ]
    if kind == ROW_JOBGROUP_HEADER:
        return [
            ("Expand / collapse group", "Enter / e", "_toggle_expand", ()),
            ("Rename group…", "Ctrl-R", "_action_rename", ()),
            ("New parent group around this group…", "G", "_action_new_group", ()),
            ("Nest under a group… / un-nest", "Ctrl-G", "_action_add_to_group", ()),
            *flags, *moves,
            ("New Claude job in this group…", "n / Ctrl-N", "_action_new_job", ()),
            ("Chain launcher…", "H", "_action_chain_launcher", ()),
            *([("New Devin session in this group…", "N / Ctrl-Alt-N", "_action_new_devin", ())]
              if devin_available() else []),
            ("Pause / resume members", "Ctrl-P", "_action_pause", ()),
            ("Dissolve group (jobs are kept)", "x", "_action_kill", ()),
        ]
    if kind != ROW_CHAIN_HEADER and kind not in JOB_ROW_KINDS:
        return []
    is_chain = kind == ROW_CHAIN_HEADER
    entries = []
    if is_chain:
        entries.append(("Expand / collapse chain", "Enter / e", "_toggle_expand", ()))
    else:
        open_label = (
            "Resume Devin session" if row.get("backend") == "devin"
            else "Open in Claude"
        )
        entries.append((open_label, "Enter", "_enter_job", ()))
        entries.append(("Peek at transcript", "v", "_peek_job", ()))
        entries.append(("Show full name", "w", "_action_toggle_full_name", ()))
        entries.append((
            "View given name" if row.get("given_name")
            else "View original prompt",
            "i", "_action_view_prompt", (),
        ))
        if row.get("prs"):
            entries.append(
                ("Expand / collapse linked PRs", "e", "_toggle_expand", ())
            )
            entries.append(
                ("Open linked PRs in browser", "P", "_action_open_job_prs", ())
            )
            entries.append((
                "Dispatch AI review of a linked PR…", "R", "_action_pr_review", (),
            ))
            entries.append((
                "New fix job for a linked PR…", "F", "_action_pr_fix", (),
            ))
            entries.append((
                "Fix a linked PR until clean (loop)…", "U", "_action_pr_fix_loop", (),
            ))
            if devin_available():
                entries.append((
                    "Fix a linked PR until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,),
                ))
            entries.append((
                "Jump to a linked PR in PRs tab", "J", "_action_jump_pr_tab", (),
            ))
    entries.append(("Link to a PR…", "L", "_action_link_pr", ()))
    if not is_chain:
        entries.append(("Duplicate (same prompt)", "d", "_action_duplicate", ()))
        entries.append((
            "Run a Claude job after this one…", "A",
            "_action_queue_after", (),
        ))
        if devin_available():
            entries.append((
                "Run a Devin session after this one…", "Ctrl-Alt-A",
                "_action_queue_after_devin", (),
            ))
        entries.append(("Queue editor…", "C", "_action_queue_editor", ()))
    if is_chain or kind == ROW_CHAIN_STEP:
        entries.append(("Park chain in a queue…", "Q", "_action_move_to_queue", ()))
    else:
        entries.append(("Park in a queue…", "Q", "_action_move_to_queue", ()))
    entries.append(("New Claude job…", "n / Ctrl-N", "_action_new_job", ()))
    entries.append(("Chain launcher…", "H", "_action_chain_launcher", ()))
    if devin_available():
        entries.append(("New Devin session…", "N / Ctrl-Alt-N", "_action_new_devin", ()))
    entries.append(("Prompt history…", "I", "_action_prompt_history", ()))
    entries.extend(flags + moves)
    entries.append((
        "New group from this chain…" if is_chain else "New group from this job…",
        "G", "_action_new_group", (),
    ))
    entries.append(("Add to a group…", "Ctrl-G", "_action_add_to_group", ()))
    entries.append((
        "Rename chain…" if is_chain else "Rename…", "Ctrl-R", "_action_rename", (),
    ))
    finished = _job_row_finished(row)
    live = not finished or (not is_chain and (
        bool(row.get("mem_kb"))
        or (row.get("backend") == "devin" and bool(row.get("pid")))
    ))
    if live:
        entries.append(("Stop", "K", "_action_stop", ()))
    if not is_chain and (row.get("state") == "stuck" or row.get("bg_ack")):
        # stop it, keep waiting, or leave it running: the W dialog
        entries.append(("Background command: what it waits on…", "W",
                        "_action_bg_command", ()))
    if not is_chain and row.get("state") == "stuck":
        # the job is told the command ended, and carries on
        entries.append(("Stop its background command…", "", "_action_stop_bg", ()))
    if is_chain:
        if not finished:
            entries.append(("Pause / resume steps", "Ctrl-P", "_action_pause", ()))
    elif row.get("paused"):
        entries.append(("Resume", "Ctrl-P", "_action_pause", ()))
    elif live:
        entries.append(("Pause", "Ctrl-P", "_action_pause", ()))
    if finished:
        entries.append(("Archive", "a", "_action_archive", ()))
    entries.append(("Delete", "x", "_action_kill", ()))
    entries.append(("Copy chain name" if is_chain else "Copy name", "y", "_action_copy", ()))
    return entries
