# Part of scripts/sb-agents-dash.py: legend, queue view state, cursor settle, name geometry, scrolling.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashLegendScrollMixin:
    # ── Icon legend ─────────────────────────────────────────────────

    _LEGEND_SECTIONS = [
        ("Pin / priority", [
            ("⭐", "Active — starred job (top tier)"),
            ("🔥", "Current — job you are working on now"),
            ("📌", "Pinned — kept visible"),
        ]),
        ("Row glyphs", [
            ("✅", "Done — job marked complete (D)"),
            ("⛓", "Chain header / chain step"),
            ("▸ / ▾", "Collapsed / expanded section"),
            ("▣", "Job group header"),
            ("⏳", "Queue header (I column)"),
            ("↳", "Queued step (waiting in a queue)"),
            ("│ └╌", "Open queue or chain: its rows, down to the dashed line"),
            ("⛅", "Devin session (left margin)"),
            ("±", "PR diff available"),
        ]),
        ("Default category icons", [
            ("🧰", "AIW — workspace task"),
            ("🔀", "PR — pull request work"),
            ("🔍", "REVIEW — code review"),
            ("🔗", "C — chain step"),
            ("🎫", "JIRA — ticket work"),
            ("💬", "SLACK — Slack-related"),
            ("🤖", "CLAUDE — Claude task"),
            ("📊", "INSIGHTS — analytics"),
        ]),
        ("Other", [
            ("☕", "Stay Awake is on (top bar)"),
            ("≡", "Actions menu (top bar)"),
        ]),
        ("State (colour-coded in the State column)", [
            ("working", "Agent is running a turn"),
            ("idle", "Agent is between turns, waiting"),
            ("blocked", "Agent is waiting on user input"),
            ("stuck", "Turn over, waiting on a background command that has not run at all for 15 min — W shows the command: stop it (the job carries on), keep waiting, or leave it running"),
            ("starting", "Job is launching"),
            ("open", "Session is open (Devin)"),
            ("running", "Session is running (Devin)"),
            ("paused", "Job paused by user; on a queue row, the queue skips it until p again"),
            ("parked", "Paused in a queue with its history kept — the queue resumes it"),
            ("stale", "No recent activity"),
            ("done", "Job finished successfully"),
            ("failed", "Job ended with an error"),
            ("stopped", "Job stopped by user"),
        ]),
    ]

    def _action_show_legend(self):
        """? button in the view block: scrollable icon legend overlay."""
        sections = self._LEGEND_SECTIONS
        if not devin_available():
            sections = [
                (title, [(i, d) for i, d in entries if "Devin" not in d])
                for title, entries in sections
            ]
        scroll = 0
        top = 2
        while True:
            h, w, put = self._menu_frame()
            visible = max(1, h - top - 1)
            lines = []
            for section, entries in sections:
                lines.append(("section", section))
                for icon, desc in entries:
                    lines.append(("entry", icon, desc))
                lines.append(("blank",))
            if lines and lines[-1][0] == "blank":
                lines.pop()
            scroll = max(0, min(scroll, len(lines) - visible))
            put(0, 0, " Icon legend", curses.A_BOLD)
            if len(lines) > visible:
                indicator = (
                    f"{scroll + 1}-{min(scroll + visible, len(lines))}"
                    f"/{len(lines)}"
                )
                put(0, w - len(indicator) - 1, indicator, curses.A_DIM)
            icon_col = 10
            for i, line in enumerate(lines[scroll:scroll + visible]):
                y = top + i
                if line[0] == "section":
                    put(y, 1, line[1],
                        curses.color_pair(C_CYAN) | curses.A_BOLD)
                elif line[0] == "entry":
                    icon = line[1]
                    pad = " " * max(0, icon_col - display_width(icon))
                    put(y, 3, icon, curses.A_BOLD)
                    put(y, 3 + display_width(icon), pad + line[2])
            footer = " ↑/↓/wheel scroll · Esc/q close"
            put(h - 1, 0, footer, curses.color_pair(C_DIM) | curses.A_DIM)
            self.scr.refresh()
            ch = self._getch()
            if ch == -1 or ch == curses.KEY_RESIZE:
                continue
            if ch == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, bstate = curses.getmouse()
                except curses.error:
                    continue
                if bstate & curses.BUTTON4_PRESSED:
                    scroll -= 3
                elif self._is_wheel_down(bstate):
                    scroll += 3
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == -1:
                    continue
                if ch == 27:
                    break
            if ch == curses.KEY_DOWN or ch == ord("j"):
                scroll += 1
            elif ch == curses.KEY_UP or ch == ord("k"):
                scroll -= 1
            elif ch in (4, curses.KEY_SF):
                scroll += JUMP_ROWS
            elif ch in (21, curses.KEY_SR):
                scroll -= JUMP_ROWS
            elif ch in (curses.KEY_NPAGE, ord(" ")):
                scroll += visible
            elif ch in (curses.KEY_PPAGE,):
                scroll -= visible
            elif ch == curses.KEY_HOME or ch == ord("g"):
                scroll = 0
            elif ch == curses.KEY_END or ch == ord("G"):
                scroll = len(lines)
            elif ch in (ord("q"), ord("Q")):
                break
            else:
                break

    def _carry_queue_view_state(self):
        """A queue's name and collapsed state are stored under the job it
        hangs off. When that job finishes and the queue's first step
        launches, the queue hangs off the new job: move both along, or the
        name is gone and the queue opens again each time it moves on.
        Follows the launches recorded in queue-gone.json, so it also catches
        up on the ones made while no dashboard was open."""
        names = getattr(self, "queue_names", None)
        collapsed = getattr(self, "collapsed_queues", None)
        keyed = set(names or ()) | set(collapsed or ())
        if not keyed:
            return
        queue = getattr(self, "queue", None) or []
        by_id = {e["id"]: e for e in queue}
        roots = {_helper.queue_root_job(e, by_id) for e in queue}
        left = keyed - roots
        if not left:
            return
        heirs = _helper.queue_heirs(_helper.read_queue_gone(self.jobs_dir))
        new_names = new_collapsed = False
        for old in sorted(left):
            if old not in heirs:
                continue
            new = _helper.queue_heir(old, heirs, roots)
            if names and old in names:
                names.setdefault(new, names.pop(old))
                new_names = True
            if collapsed and old in collapsed:
                collapsed.discard(old)
                collapsed.add(new)
                new_collapsed = True
        try:
            if new_names:
                _save_queue_names(names)
            if new_collapsed:
                _save_collapsed_queues(collapsed)
        except OSError:
            pass

    def _scoped_queue(self):
        """Queued rows follow their parent: an entry waiting behind a job the
        scope hides (or behind such an entry) is hidden too, so it never
        shows up as an orphan."""
        queue = getattr(self, "queue", None) or []
        if self._all_projects() or not queue:
            return queue
        hidden = {j["_id"] for j in self.jobs}
        hidden -= {j["_id"] for j in self._scoped_jobs()}
        if not hidden:
            return queue
        hidden_q = set()
        while True:
            newly = {
                e["id"] for e in queue
                if e["id"] not in hidden_q and any(
                    a in hidden or (a.startswith("queued:") and a[7:] in hidden_q)
                    for a in e.get("after", [])
                )
            }
            if not newly:
                break
            hidden_q |= newly
        return [e for e in queue if e["id"] not in hidden_q]

    def _set_job_scope(self, scope):
        if scope not in JOB_SCOPES:
            return
        keep = self._cursor_row_id()
        self.job_scope = scope
        _save_job_scope(scope)
        self._devin_cache = None
        self.reload(force_devin=True)
        if keep:
            self._select_by_id(keep)
        if self._all_projects():
            self.flash_msg = (
                f"Showing jobs from all projects ({self.total_jobs}) — "
                "* goes back to this project's"
            )
        else:
            self.flash_msg = (
                f"Showing this project's jobs only — {self._scope_label()} "
                f"({self.total_jobs}); * shows all projects"
            )

    def _action_toggle_scope(self):
        """*: swap between this project's jobs and every project's."""
        self._set_job_scope(
            JOB_SCOPE_PROJECT if self._all_projects() else JOB_SCOPE_ALL
        )

    def _settle_cursor(self):
        """
        Keep the cursor on a selectable row after the row list changes.
        A rebuild can slide a tier divider (or the "No PR" header) under the
        cursor - delete, stop or archive the last pinned job and the
        divider takes its index. Dividers draw no highlight and ignore
        Enter/Space, so the cursor would seem to vanish. Prefer the next
        job below (where the eye already is), else the nearest one above.
        """
        nrows = len(self.rows)
        if nrows == 0:
            self.cursor = 0
            return
        self.cursor = max(0, min(nrows - 1, self.cursor))
        if self.rows[self.cursor].get("selectable", True):
            return
        for i in (*range(self.cursor + 1, nrows), *range(self.cursor - 1, -1, -1)):
            if self.rows[i].get("selectable", True):
                self.cursor = i
                return

    def _zombie_rows(self):
        """
        Rows for the zombie sub-view: every idle/blocked/stuck/stale job, oldest
        output first, as plain job rows (no tiers, grouping, or filter).
        """
        enriched = [
            enrich_job(j, self.sidecar, self.pin_set, self.current_set,
                       self.active_set, self.mem_map, self.pr_links_by_job,
                       self.pr_abbrevs, self.pr_link_sources, self.pr_link_min,
                       self.activity_map)
            for j in self._scoped_jobs()
            if _helper.is_zombie(j, self.activity_map.get(j["_id"]))
        ]
        enriched.sort(key=_recency)
        return apply_name_display(
            [_make_job_row(e) for e in enriched], self.name_display
        )

    def _group_column_wanted(self):
        return (
            (getattr(self, "flat_view", False)
             or group_column_shown(
                 GROUP_MODES[getattr(self, "group_idx", 0)],
                 getattr(self, "group_clustering", True),
             ))
            and "group" not in getattr(self, "hidden_columns", set())
            and not getattr(self, "zombie_mode", False)
        )

    def _show_group_column(self):
        return Dashboard._group_column_wanted(self) and "group" not in Dashboard._hidden_cols(self)

    def _hidden_cols(self, w=None):
        """The hidden columns to draw and hit-test with. In the side panel
        host a narrow dashboard pane also drops columns (auto_hidden_columns)
        so names stay readable; outside it this is the user's own set."""
        hidden = getattr(self, "hidden_columns", None)
        hidden = set() if hidden is None else hidden
        if not getattr(self, "panel_hosted", False):
            return hidden
        if w is None:
            w = self.scr.getmaxyx()[1]
        return auto_hidden_columns(w, hidden, Dashboard._group_column_wanted(self))

    def _row_width(self, row, w):
        """Cells a row may use: the open job's row keeps OPEN_ROW_CELLS at the
        right edge for its ▶ marker."""
        if Dashboard._panel_row_is_open(self, row):
            return max(1, w - OPEN_ROW_CELLS)
        return w

    def _name_geometry(self, row, w):
        w = Dashboard._row_width(self, row, w)
        parts = job_row_parts(
            row, w, Dashboard._hidden_cols(self), show_group=self._show_group_column()
        )
        name_x = sum(display_width(p) for p in parts[:-1])
        return name_x, w - name_x

    def _name_overflows(self, row, w):
        if not row or row.get("kind") not in JOB_ROW_KINDS:
            return False
        _, width = self._name_geometry(row, w)
        name = row.get("name") or ""
        return (
            display_width(name) > width
            or (row.get("full_name") or name) != name
        )

    def _name_expanded(self, row, is_cursor):
        return (
            (self.show_full_name and is_cursor)
            or row["id"] in self.expanded_names
        )

    def _name_lines(self, row, w, is_cursor=False):
        """(name_x, lines): the wrapped full name when the row's name is
        expanded and overflows (or was truncated at creation); lines ==
        [] otherwise."""
        if not self._name_overflows(row, w) or not self._name_expanded(
            row, is_cursor
        ):
            return 0, []
        name = row.get("full_name") or row.get("name") or ""
        name_x, width = self._name_geometry(row, w)
        if width < 16:
            # no room beside the row's columns: the whole name goes below it
            return 4, [""] + wrap_cells(name, max(1, w - 4))
        return name_x, wrap_cells(name, width, first_cells=width - BTN_CELLS)

    def _cursor_name_lines(self, w):
        if not self.rows or not 0 <= self.cursor < len(self.rows):
            return []
        return self._name_lines(self.rows[self.cursor], w, True)[1]

    def _row_height(self, ri, w):
        lines = self._name_lines(self.rows[ri], w, ri == self.cursor)[1]
        return max(1, len(lines))

    def _toggle_name_expand(self, row):
        rid = row["id"]
        if rid in self.expanded_names:
            self.expanded_names.discard(rid)
        elif self.show_full_name:
            self.show_full_name = False
            self.flash_msg = "Full names: off"
        else:
            self.expanded_names.add(rid)
        self._clamp_scroll()

    def _clamp_scroll(self):
        h, w = self.scr.getmaxyx()
        avail = h - self._layout().rows_y - 1
        if getattr(self, "tab", TAB_JOBS) == TAB_DOCKER:
            avail -= 1  # totals line
        if avail < 1:
            avail = 1
        if not self.rows:
            self.scroll = 0
            return
        if getattr(self, "show_full_name", False) or getattr(
            self, "expanded_names", None
        ):
            height = lambda i: self._row_height(i, w)
        else:
            height = lambda i: 1
        Dashboard._clamp_scroll_to(self, avail, height)
        if avail > 1 and Dashboard._sticky_needed(self, avail, height):
            # The sticky open-job line takes the last table line.
            avail -= 1
            Dashboard._clamp_scroll_to(self, avail, height)
        cap = 0
        total = 0
        for i in range(len(self.rows) - 1, -1, -1):
            total += height(i)
            if total >= avail:
                cap = i if total == avail else min(i + 1, len(self.rows) - 1)
                break
        if self.scroll > cap:
            self.scroll = cap

    def _clamp_scroll_to(self, avail, height):
        if self.cursor < self.scroll:
            self.scroll = self.cursor
        while (
            self.scroll < self.cursor
            and sum(height(i) for i in range(self.scroll, self.cursor + 1))
            > avail
        ):
            self.scroll += 1

    def _action_toggle_full_name(self):
        self.show_full_name = not self.show_full_name
        self.flash_msg = (
            "Full names: on" + self._full_name_hint()
            if self.show_full_name
            else "Full names: off"
        )
        self._clamp_scroll()

    def _full_name_hint(self):
        """Why `w` changed nothing on the cursor row ("" when it expands)."""
        if not self.rows or not 0 <= self.cursor < len(self.rows):
            return " — move to a job row to see its full name"
        row = self.rows[self.cursor]
        if row.get("kind") not in JOB_ROW_KINDS:
            return " — move to a job row to see its full name"
        if self._name_overflows(row, self.scr.getmaxyx()[1]):
            return ""
        if (row.get("name") or "").endswith("…"):
            return " — this name was cut at creation and the full text wasn't recorded"
        return " — this name already fits; move to a [+] row to expand one"

    def _select_by_id(self, jid):
        """Position the cursor on the row matching job ID."""
        if jid.startswith(DEVIN_LATEST):
            jid = self._resolve_latest_devin(jid)
            if not jid:
                return
        for i, r in enumerate(self.rows):
            if r["id"] == jid:
                self.cursor = i
                self._clamp_scroll()
                return

    def _resolve_latest_devin(self, token):
        """
        Turn "devin:latest[:CAT][@GID]" into the id of the most recently
        active Devin row, recording CAT as its category and adding it to
        job group GID. Categories are [A-Za-z][A-Za-z0-9-]* and group ids
        are hex, so "@" is unambiguous. Returns "" if none.
        """
        devin_rows = [r for r in self.rows if r.get("backend") == "devin"]
        if not devin_rows:
            return ""
        latest = max(devin_rows, key=lambda r: r.get("updated", ""))
        rest, _, gid = token[len(DEVIN_LATEST):].partition("@")
        cat = rest.lstrip(":")
        if cat:
            self.sidecar.setdefault(latest["id"], {})["category"] = cat
            self._save_sidecar()
        if gid:
            self._add_job_to_group(gid, latest["id"])
        if cat or gid:
            self._rebuild_rows()
        return latest["id"]
