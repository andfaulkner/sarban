# Part of scripts/sb-agents-dash.py: dealing with stuck jobs.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Stuck jobs ──────────────────────────────────────────────────────────────
# A stuck job waits on a background command in which nothing has run for a
# while (the helper's bg_quiet_secs). Nothing on the machine says which of
# three things that is, so a person answers, from one dialog (W, or Enter on
# a job in the list the chip on the tabs row opens):
#   the command is hung       -> stop it: the job is told and carries on;
#   it is only quiet          -> keep waiting: the job is working again;
#   it is meant to keep going -> leave it running: the job is idle.
# The last two are marks the helper keeps in the job's folder (set_bg_ack),
# so the queue watcher and the CLI read the same answer. A setting can give
# the first answer by itself, some time after a job got stuck.

BG_STOP, BG_WAIT, BG_LEAVE, BG_CLEAR, BG_STOP_JOB, BG_OPEN = (
    "stop", "wait", "leave", "clear", "stop_job", "open")
BG_DIALOG_MAX_LINES = 6     # commands (or jobs) listed above the choices
STUCK_CHIP_KEY = "W"
STUCK_HIDDEN_MSG = ("{n} stuck job(s) not on screen (folded, filtered or "
                    "searched away): z lists them")
BG_SELECTION_MSG = "No stuck job in the selection"
BG_HIDDEN_LINE = "  not in the table now: a filter or a search hides it"
STUCK_LIST_NAME_CELLS = 26  # the name column of the stuck jobs list
STUCK_LIST_FOOTER = (" Type to filter  ↑/↓=move  Enter=what it waits on, "
                     "and what to do  Esc=close")

# Settings › Stuck jobs: when a hung background command is stopped with
# nobody asking. The value is how long after the job got stuck, in seconds;
# None is never (the default: a quiet command looks the same as a hung one).
STUCK_AUTO_PREF = "stuck_auto_stop"
STUCK_AUTO_CHOICES = (
    (None, "never", "ask me: the job stays stuck until I answer (W)"),
    (0, "at once", "as soon as a job is stuck"),
    (900, "after 15 more min", "once it has been stuck for 15 min"),
    (3600, "after 1 more hour", "once it has been stuck for an hour"),
)


def stuck_auto_label(value):
    """The Settings text for a STUCK_AUTO_PREF value."""
    for secs, label, _text in STUCK_AUTO_CHOICES:
        if secs == value:
            return label
    return f"after {_helper.format_duration_short(value)} more"


def _load_stuck_auto(prefs=None):
    """STUCK_AUTO_PREF from the dash prefs: seconds, or None for never."""
    if prefs is None:
        prefs = _load_dash_prefs()
    value = prefs.get(STUCK_AUTO_PREF)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return value


def _save_stuck_auto(value):
    prefs = _load_dash_prefs()
    if value is None:
        prefs.pop(STUCK_AUTO_PREF, None)
    else:
        prefs[STUCK_AUTO_PREF] = value
    _save_dash_prefs(prefs)


def stuck_job_ids(jobs, activity_map):
    """Ids of the jobs in `jobs` whose live activity says stuck, in order."""
    amap = activity_map or {}
    return tuple(
        j["_id"] for j in jobs
        if (amap.get(j.get("_id")) or {}).get("level") == _helper.ACTIVITY_STUCK
    )


def stuck_chip_text(count):
    """The red chip on the tabs row while jobs are stuck ('' for none)."""
    return f" {count} stuck: {STUCK_CHIP_KEY} " if count else ""


def bg_dialog_choices(targets):
    """The rows of the W dialog as (action, label, text), for the jobs in
    `targets` ([{"row", "info"}], info = the helper's bg_commands())."""
    many = len(targets) > 1
    choices = []
    if any(t["info"]["pids"] for t in targets):
        choices.append((
            BG_STOP, "Stop the commands" if many else "Stop the command",
            "hung: each job is told, and carries on" if many
            else "hung: the job is told, and carries on",
        ))
    choices.append((BG_WAIT, "Keep waiting",
                    "only quiet: working until it ends"))
    choices.append((
        BG_LEAVE, "Leave them running" if many else "Leave it running",
        "meant to stay up (a server): idle",
    ))
    if any(t["info"]["ack"] for t in targets):
        choices.append((BG_CLEAR, "Clear the marks" if many else "Clear the mark",
                        "check it again"))
    # Both act on the row under the cursor, which a hidden job has not got.
    if not many and not targets[0].get("hidden"):
        choices.append((BG_STOP_JOB, "Stop the job", "K"))
        choices.append((BG_OPEN, "Open the job", "Enter"))
    return choices


def bg_dialog_lines(targets, now=None):
    """The text above the choices of the W dialog: for one job, what it is
    doing and each command it waits on; for several, one line per job."""
    now = time.time() if now is None else now
    lines = []
    if len(targets) == 1:
        row, info = targets[0]["row"], targets[0]["info"]
        lines.append(f"{row.get('state', '?')}: {_helper.bg_quiet_text(info)}")
        for cmd in info["commands"]:
            age = ("" if cmd["started"] is None else
                   f"  (started {_helper.format_duration_short(now - cmd['started'])} ago)")
            lines.append(f"  {cmd['label'] or '(a command with no label)'}{age}")
        if not info["pids"]:
            lines.append("  no process is left under it: Claude Code still "
                         "counts a command that is gone")
        if targets[0].get("hidden"):
            lines.append(BG_HIDDEN_LINE)
        return lines
    for t in targets:
        row, info = t["row"], t["info"]
        first = info["commands"][0]["label"] if info["commands"] else ""
        quiet = ("-" if info["quiet"] is None
                 else _helper.format_duration_short(info["quiet"]))
        mark = (f" [{_helper.BG_ACK_TEXT[info['ack']]}]" if info["ack"] else "")
        lines.append(f"{row['id'][:8]}  {row.get('state', '?')} {quiet}{mark}  {first}")
    return lines


def stuck_list_label(target, attrs=(0, 0, 0)):
    """A row of the stuck jobs list as (text, attr) segments: the job's id
    and name, how long nothing under its command has run, and the command
    (the first of several). `attrs` are the attributes of the id, of the
    time and of the command."""
    row, info = target["row"], target["info"]
    id_attr, quiet_attr, cmd_attr = attrs
    name = row.get("name") or ""
    if display_width(name) > STUCK_LIST_NAME_CELLS:
        name = fit_cells(name, STUCK_LIST_NAME_CELLS - 1) + "…"
    name += " " * (STUCK_LIST_NAME_CELLS - display_width(name))
    quiet = ("-" if info["quiet"] is None
             else _helper.format_duration_short(info["quiet"]))
    cmds = info["commands"]
    cmd = (cmds[0]["label"] or "(a command with no label)") if cmds else ""
    if len(cmds) > 1:
        cmd += f"  (+{len(cmds) - 1} more)"
    return [(f"{row['id'][:8]}  ", id_attr), (f"{name}  ", 0),
            (f"{quiet:>6}  ", quiet_attr), (cmd, cmd_attr)]


def stuck_list_haystack(target):
    """What a filter typed in the stuck jobs list matches on."""
    return "".join(text for text, _attr in stuck_list_label(target))


class DashStuckMixin:
    stuck_ids = ()           # stuck jobs in scope, set by _rebuild_rows
    stuck_auto_stop = None   # STUCK_AUTO_PREF: seconds after stuck, None = never
    _stuck_seen = None       # stuck ids at the last activity pass
    _stuck_span = None       # the chip on the tabs row
    _stuck_focus = False     # the chip has the keyboard focus

    # ── Seeing them ────────────────────────────────────────────────────

    def _draw_stuck_chip(self, x, w):
        """Draw the 'N stuck: W' chip at x on the tabs row when it fits.
        Returns the x after it (x itself when nothing was drawn). A click on
        it, or Enter while it has the focus, lists the stuck jobs."""
        self._stuck_span = None
        text = stuck_chip_text(len(getattr(self, "stuck_ids", ())))
        if (not text or getattr(self, "zombie_mode", False)
                or getattr(self, "tab", TAB_JOBS) != TAB_JOBS
                or x + display_width(text) >= w - 1):
            self._stuck_focus = False  # no chip: nothing to keep the focus on
            return x
        end = x + display_width(text)
        attr = curses.color_pair(C_RED) | curses.A_REVERSE | curses.A_BOLD
        if getattr(self, "_stuck_focus", False):
            # As the Stay Awake button: the cyan fill of a focused button,
            # and a pointer in the free cell on each side of the chip.
            focus = curses.color_pair(C_CYAN) | curses.A_BOLD
            attr = focus | curses.A_REVERSE
            self._safe_addstr(TABS_Y, x - 1, BUTTON_FOCUS_MARKS[0], focus)
            self._safe_addstr(TABS_Y, end, BUTTON_FOCUS_MARKS[1], focus)
        self._safe_addstr(TABS_Y, x, text, attr)
        self._stuck_span = (x, end)
        return end + 2

    def _stuck_targets(self):
        """Every stuck job in scope as a target of the W dialog (see
        _bg_target), the one stuck longest first, with the process table
        they were read from: (targets, procs, children). A job the table
        does not show now (folded, filtered or searched away) gets a row
        built from the job itself."""
        ids = list(getattr(self, "stuck_ids", ()))
        if not ids:
            return [], {}, {}
        shown = {r["id"]: r for r in self.rows
                 if r.get("kind") in JOB_ROW_KINDS}
        jobs = {j["_id"]: j for j in getattr(self, "jobs", ())}
        procs, children = _helper.read_process_table()
        targets = []
        for jid in ids:
            row = shown.get(jid)
            if row is None and jid in jobs:
                row = _make_job_row(enrich_job(
                    jobs[jid], getattr(self, "sidecar", None) or {},
                    getattr(self, "pin_set", None) or set(),
                    activity_map=getattr(self, "activity_map", None)))
            if row is not None:
                targets.append(Dashboard._bg_target(self, row, procs, children))
        targets.sort(key=lambda t: -(t["info"]["quiet"] or 0))
        return targets, procs, children

    def _action_stuck_list(self):
        """Enter or a click on the chip: a modal that lists every stuck job
        in scope, also those the table does not show now. Enter on one moves
        the cursor to it (unfolding what hides it) and opens the W dialog
        for it; Esc there comes back to the list."""
        last = None
        while True:
            targets, procs, children = Dashboard._stuck_targets(self)
            if not targets:
                self.flash_msg = "No stuck jobs"
                return
            dim = curses.color_pair(C_DIM) | curses.A_DIM
            attrs = (dim, curses.color_pair(C_RED), dim)
            picked = self._fuzzy_pick(
                f"Stuck jobs ({len(targets)}): each waits on a background "
                "command in which nothing runs",
                targets, lambda t: stuck_list_label(t, attrs),
                stuck_list_haystack, footer=STUCK_LIST_FOOTER,
                start=next((t for t in targets if t["row"]["id"] == last), None),
            )
            if picked is None:
                return
            last = picked["row"]["id"]
            picked["hidden"] = not self._reveal_job(last)
            action = self._bg_dialog([picked])
            if action is not None:
                # The answer is given: keys go to the table again.
                Dashboard._clear_button_focus(self)
                Dashboard._bg_apply(self, action, [picked], procs, children)
                return

    def _action_next_stuck(self):
        """W on a row with no background command: move to the next stuck
        job below the cursor, wrapping to the first. True when the cursor is
        on one now."""
        hits = [
            i for i, r in enumerate(self.rows)
            if r.get("kind") in JOB_ROW_KINDS and r.get("state") == "stuck"
        ]
        if not hits:
            count = len(getattr(self, "stuck_ids", ()))
            self.flash_msg = (STUCK_HIDDEN_MSG.format(n=count) if count
                              else "No stuck jobs")
            return False
        self.cursor = next((i for i in hits if i > self.cursor), hits[0])
        self._clamp_scroll()
        self.flash_msg = (f"Stuck job {hits.index(self.cursor) + 1} of {len(hits)}: "
                          f"{STUCK_CHIP_KEY} shows what it waits on")
        return True

    def _stuck_watch(self, activity=None):
        """After an activity pass (`activity`, default the map in use): stop
        the background command of every job the setting says to stop, and
        say when a job has just become stuck. True when it said something."""
        amap = activity or getattr(self, "activity_map", None) or {}
        stuck = {jid for jid, a in amap.items()
                 if a.get("level") == _helper.ACTIVITY_STUCK}
        seen, self._stuck_seen = getattr(self, "_stuck_seen", None), stuck
        extra = getattr(self, "stuck_auto_stop", None)
        due = [jid for jid in sorted(stuck)
               if _helper.bg_auto_stop_due(amap[jid].get("bg_quiet"), extra)]
        stopped = []
        if due:
            procs, children = _helper.read_process_table()
            for jid in due:
                if _helper.stop_bg_shells(amap[jid].get("pid"), procs, children):
                    stopped.append(jid)
                    quiet = _helper.format_duration_short(amap[jid]["bg_quiet"])
                    _helper._quiet_queue_log(self.jobs_dir, (
                        f"- {jid}: nothing under its background command had "
                        f"run for {quiet}; the dashboard stopped the command "
                        "(Settings › Stuck jobs)"))
        if stopped:
            self.flash_msg = (
                f"Stopped the hung background command of "
                f"{', '.join(j[:8] for j in stopped)} (Settings › Stuck jobs)")
            return True
        in_scope = set(getattr(self, "stuck_ids", ()))
        fresh = sorted((stuck - seen) & in_scope) if seen is not None else []
        if fresh:
            more = f" and {len(fresh) - 1} more" if len(fresh) > 1 else ""
            self.flash_msg = (f"{fresh[0][:8]}{more} stuck: "
                              f"{STUCK_CHIP_KEY} shows what it waits on")
        return bool(fresh)

    # ── Answering them ─────────────────────────────────────────────────

    def _bg_target_rows(self):
        """The rows W acts on: the stuck or marked Claude jobs of the
        selection, else the running Claude job under the cursor."""
        def usable(row):
            return (row.get("kind") in JOB_ROW_KINDS
                    and row.get("backend") != "devin" and row.get("pid"))

        if self.selected:
            return [
                r for r in self.rows
                if r["id"] in self.selected and usable(r)
                and (r.get("state") == "stuck" or r.get("bg_ack"))
            ]
        row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
        return [row] if row is not None and usable(row) else []

    def _bg_target(self, row, procs, children):
        """What the W dialog needs to know of the job in `row`: its folder,
        its state file and the helper's bg_commands() of it."""
        job_dir = self.jobs_dir / row["id"]
        state = _helper._read_state_file(job_dir / "state.json") or {}
        info = _helper.bg_commands(job_dir, state, row["pid"], procs, children)
        return {"row": row, "dir": job_dir, "state": state, "info": info}

    def _action_bg_command(self):
        """W: what the job under the cursor (or each stuck job selected) has
        running in the background, and what to do about it. On a row with
        no background command it moves to the next stuck job instead."""
        rows = Dashboard._bg_target_rows(self)
        targets = []
        if rows:
            procs, children = _helper.read_process_table()
            for row in rows:
                target = Dashboard._bg_target(self, row, procs, children)
                info = target["info"]
                if info["pids"] or info["commands"] or info["quiet"] is not None:
                    targets.append(target)
        if not targets:
            if self.selected:
                self.flash_msg = BG_SELECTION_MSG
            elif not (getattr(self, "stuck_ids", ())
                      and Dashboard._action_next_stuck(self)):
                self.flash_msg = STOP_BG_NONE_MSG if rows else STOP_BG_ROW_MSG
            return
        action = self._bg_dialog(targets)
        if action is not None:
            Dashboard._bg_apply(self, action, targets, procs, children)

    def _bg_dialog(self, targets):
        """Modal: the background commands of `targets` and the choices of
        bg_dialog_choices. Returns the action picked, None on Esc."""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        click_mask = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        choices = bg_dialog_choices(targets)
        lines = bg_dialog_lines(targets)
        shown = lines[:BG_DIALOG_MAX_LINES]
        if len(lines) > len(shown):
            shown[-1] = f"  … and {len(lines) - len(shown) + 1} more"
        if len(targets) == 1:
            row = targets[0]["row"]
            title = f" Background command — {row['id'][:8]} {row.get('name', '')}"
        else:
            title = f" Background commands — {len(targets)} jobs"
        lw = max(display_width(c[1]) for c in choices)
        top = len(shown) + 3
        sel = 0
        while True:
            h, w, put = self._menu_frame(rows=top + len(choices) + 4, cols=78)
            put(0, 0, title, curses.A_BOLD)
            put(1, 0, "─" * w, curses.A_DIM)
            for i, line in enumerate(shown):
                stuck_line = i == 0 and len(targets) == 1 and targets[0]["info"]["stuck"]
                put(2 + i, 1, line,
                    curses.color_pair(C_RED) if stuck_line and not targets[0]["info"]["ack"]
                    else (0 if i == 0 or len(targets) > 1 else dim))
            row_of = {}
            for i, (_action, label, text) in enumerate(choices):
                y = top + i
                row_of[y] = i
                pad = " " * (lw - display_width(label))
                put(y, 1, f" {i + 1}  {label}{pad} ",
                    curses.A_REVERSE if i == sel else 0)
                put(y, lw + 8, text, dim)
            put(h - 1, 0, f" ↑/↓=move  Enter=select  1-{len(choices)}=pick  "
                          "Esc/q=close", dim)
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return None
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    continue
                ch = decoded
            if ch == curses.KEY_MOUSE:
                try:
                    _id, _mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    return choices[row_of[my]][0]
            elif (nav := menu_nav(ch, sel, len(choices), len(choices), vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                return choices[sel][0]
            elif ord("1") <= ch <= ord("0") + len(choices):
                return choices[ch - ord("1")][0]
            elif ch == ord("q"):
                return None

    def _bg_apply(self, action, targets, procs, children):
        """Carry out a choice of the W dialog on every job in `targets`."""
        if action == BG_OPEN:
            self._enter_job()
            return
        if action == BG_STOP_JOB:
            self._action_stop()
            return
        ids = ", ".join(t["row"]["id"][:8] for t in targets[:3]) + (
            f" and {len(targets) - 3} more" if len(targets) > 3 else "")
        if action == BG_STOP:
            paused = [t["row"] for t in targets if t["row"].get("state") == "paused"]
            if paused:
                self._resume_rows(paused)
            count = 0
            for t in targets:
                count += _helper.stop_bg_shells(t["row"]["pid"], procs, children)
                _helper.set_bg_ack(t["dir"], None, None)
            msg = (f"Stopped the background command of {ids} ({count} "
                   "process(es)) — the job is told and carries on")
        elif action == BG_CLEAR:
            for t in targets:
                _helper.set_bg_ack(t["dir"], None, None)
            msg = f"Mark cleared on {ids}: its background command is checked again"
        else:
            kind = _helper.BG_ACK_WAIT if action == BG_WAIT else _helper.BG_ACK_LEAVE
            done = [
                t for t in targets
                if _helper.set_bg_ack(t["dir"], kind, t["state"], t["row"]["pid"],
                                      procs, children)
            ]
            if not done:
                msg = "Could not mark it: no background command, or the job's folder cannot be written"
            elif kind == _helper.BG_ACK_WAIT:
                msg = (f"Keep waiting: {ids} shows working until its "
                       "background command ends")
            else:
                msg = (f"Left running: {ids} shows idle, and a queue behind "
                       "it goes on")
        self.selected.clear()
        self.reload()
        self.flash_msg = msg

    # ── The setting ────────────────────────────────────────────────────

    def _action_pick_stuck_auto(self):
        """Settings › Stuck jobs: pick when a hung background command is
        stopped by itself (dash pref stuck_auto_stop)."""
        current = getattr(self, "stuck_auto_stop", None)
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def label(entry):
            value, name, text = entry
            marker = " ◂" if value == current else ""
            return [(f"{name:<18}", 0), (f" {text}{marker}", dim)]

        choice = self._fuzzy_pick(
            "Stop a hung background command by itself", list(STUCK_AUTO_CHOICES),
            label, lambda e: f"{e[1]} {e[2]}",
            footer=" Type to filter  ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if choice is None:
            return
        self.stuck_auto_stop = choice[0]
        _save_stuck_auto(choice[0])
        self.flash_msg = (
            "Stuck jobs wait for you (W)" if choice[0] is None else
            f"A hung background command is stopped by itself: {choice[1]} "
            "(while a dashboard is open)")

    def _settings_stuck_auto(self):
        self._action_pick_stuck_auto()

    def _settings_stuck_auto_value(self):
        return stuck_auto_label(getattr(self, "stuck_auto_stop", None))
