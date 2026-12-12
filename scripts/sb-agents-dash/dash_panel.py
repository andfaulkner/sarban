# Part of scripts/sb-agents-dash.py: side panel.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashPanelMixin:
    # ── Side panel (docs/todos/todo-agents-job-panel.md) ───────────────
    #
    # Inside the tmux host a job opens in a pane beside the dashboard. The
    # dashboard never polls tmux on a quiet tick: a focus report, a resize
    # or a panel action sets _panel_dirty, and the next idle tick asks tmux
    # once (plus a 2 s safety net while a panel is open).

    def _init_panel(self, open_id=""):
        self.panel_hosted = _panel.in_host()
        self._panel_open_pending = open_id if self.panel_hosted else ""
        if not self.panel_hosted:
            return
        prefs = _load_dash_prefs()
        self.open_mode = load_open_mode(prefs)
        self.panel_shift_tab = load_panel_shift_tab(prefs)
        self._enable_focus_reports()
        _panel.set_shift_tab(self.panel_shift_tab)
        # Bindings this code relies on, in a server an older run started;
        # also ends wheel keys a run that died inside the ? help left on.
        _panel.refresh_conf()
        # Adopt a panel an earlier run in this pane left open.
        self._panel_dirty = True

    def _open_pending_in_panel(self):
        """`--open <id>` inside the host: open it after the first draw."""
        jid, self._panel_open_pending = self._panel_open_pending, ""
        row = next(
            (r for r in self.rows
             if r.get("id") == jid and r.get("kind") in JOB_ROW_KINDS),
            None,
        ) or {"id": jid, "kind": ROW_JOB, "backend": "claude",
              "cwd": job_cwd(self.jobs_dir, jid)}
        self._open_in_claude(row)

    def _panel_showing(self, jid):
        """True when job `jid` is the one open in the side panel."""
        return bool(getattr(self, "panel_hosted", False) and jid
                    and getattr(self, "panel_job", None) == jid)

    def _panel_row_is_open(self, row):
        return bool(
            row and row.get("kind") in JOB_ROW_KINDS
            and Dashboard._panel_showing(self, row.get("id"))
        )

    def _hollow_cursor(self):
        """True while a panel is open and its job pane is the active one: the
        dashboard's cursor row then loses its reverse video (one active
        selector on screen), keeping a hollow ▏ marker."""
        return bool(
            getattr(self, "panel_hosted", False)
            and getattr(self, "panel_job", None)
            and getattr(self, "panel_active", False)
        )

    def _cursor_attr(self, is_cursor):
        """Reverse video for a cursor row, unless the job pane is active."""
        if is_cursor and not Dashboard._hollow_cursor(self):
            return curses.A_REVERSE
        return 0

    def _open_marker_attr(self):
        return curses.color_pair(C_CYAN) | curses.A_BOLD

    def _open_row_index(self):
        """Index in self.rows of the open job's row; None when it is not
        listed (filtered, folded away, another project) or nothing is open."""
        jid = getattr(self, "panel_job", None)
        for i, r in enumerate(getattr(self, "rows", None) or ()):
            if r.get("id") == jid and r.get("kind") in JOB_ROW_KINDS:
                return i
        return None

    def _sticky_wanted(self):
        """Whether the Jobs tab can show the sticky line at all: a resolved
        job is open and the table lists jobs."""
        jid = getattr(self, "panel_job", None)
        return bool(
            getattr(self, "panel_hosted", False) and jid
            and not str(jid).startswith(DEVIN_LATEST)
            and getattr(self, "tab", TAB_JOBS) == TAB_JOBS
            and not getattr(self, "zombie_mode", False)
        )

    def _rows_shown(self, start, avail, height):
        """How many rows from `start` fit in `avail` lines."""
        n, used = 0, 0
        rows = getattr(self, "rows", None) or ()
        while start + n < len(rows):
            used += height(start + n)
            if used > avail:
                break
            n += 1
        return n

    def _sticky_needed(self, avail, height):
        if not Dashboard._sticky_wanted(self):
            return False
        return sticky_open_needed(
            Dashboard._open_row_index(self), self.scroll,
            Dashboard._rows_shown(self, self.scroll, avail, height),
        )

    def _panel_job_label(self):
        """(state, name) of the open job for the sticky line."""
        jid = self.panel_job
        idx = Dashboard._open_row_index(self)
        if idx is not None:
            row = self.rows[idx]
            return row.get("state", ""), row.get("name") or jid
        title = Dashboard._panel_title_for(self, jid) or getattr(self, "_panel_title", "")
        name, _, state = (title or str(jid)).rpartition(" · ")
        return (state, name) if name else ("", state)

    def _panel_open(self, cmd, job_id, cwd, title="", full=None):
        """Show shell command `cmd` (job `job_id`) in the side panel. True
        when the host handled it; False sends the caller down the legacy
        full-screen path (not hosted, or tmux refused)."""
        if not self.panel_hosted:
            return False
        if full is None:
            full = self.open_mode == OPEN_MODE_FULL
        if self.panel_job and job_id == self.panel_job:
            # Already open: Enter only moves there, O goes full screen.
            if full:
                _panel.zoom("on")
            else:
                _panel.focus("panel")
            self._panel_dirty = True
            return True
        st = _panel.state()
        if st is None:
            return False
        narrow = not _panel.can_split(st.window_cols)
        if narrow and not full:
            full = True
            self.flash_msg = PANEL_NARROW_MSG
        if st.panel_pane:
            width = st.panel_cols  # swapped in place: tmux keeps the width
        else:
            width = _panel.restore_width(
                _load_dash_prefs().get("panel_width"), st.window_cols
            )
        title = title or str(job_id)
        pid = _panel.open_panel(
            ["/bin/sh", "-c", "exec " + cmd], cwd, job_id, title, width, full=full
        )
        self._keylog(f"panel: open {job_id!r} width={width} full={full} -> {pid!r}")
        if not pid:
            self.flash_msg = "Could not open the side panel — opened full screen"
            return False
        self.panel_job = job_id
        self.panel_pane = pid
        self.panel_active = True
        self.panel_zoomed = bool(full)
        self._panel_auto_zoomed = narrow
        if not st.panel_pane:
            self._panel_cols = _panel.clamp_width(width, st.window_cols)
            self._panel_window_cols = st.window_cols
        self._panel_title = title
        self._panel_title_reload = getattr(self, "last_reload", None)
        self._panel_devin_before = frozenset(
            j.get("_id") for j in getattr(self, "jobs", ())
            if j.get("backend") == "devin"
        )
        self._panel_dirty = True
        return True

    def _poll_panel(self, now=None):
        """Idle-tick work: re-query tmux when something happened (or every
        PANEL_POLL_SECS while a panel is open), save a moved divider once it
        has settled, and keep the panel's title current."""
        if not getattr(self, "panel_hosted", False):
            return
        now = time.monotonic() if now is None else now
        due = self._panel_dirty or (
            self.panel_job and now - self._panel_last_poll >= PANEL_POLL_SECS
        )
        if due:
            self._panel_dirty = False
            self._panel_last_poll = now
            st = _panel.state()
            if st is not None:
                self._apply_panel_state(st, now)
        if self._panel_width_due is not None and now >= self._panel_width_due:
            self._save_panel_width()
        if self.panel_job:
            self._panel_sync_job()

    def _apply_panel_state(self, st, now):
        if st.panel_pane is None:
            if self.panel_job:
                self._on_panel_closed()
            return
        if not self.panel_job:
            self.panel_job = st.panel_job  # left open by an earlier run
        self.panel_pane = st.panel_pane
        self.panel_active = not st.dash_active
        self.panel_zoomed = st.zoomed
        can_split = _panel.can_split(st.window_cols)
        if st.zoomed:
            if self._panel_auto_zoomed and can_split:
                # The window is wide enough again: back to side by side.
                _panel.zoom("off")
                self._panel_auto_zoomed = False
                self.panel_zoomed = False
                self._panel_dirty = True
            return
        if not can_split:
            # Too narrow for two panes: show whichever one is active.
            if _panel.zoom_active():
                self.panel_zoomed = True
                self._panel_auto_zoomed = True
            return
        self._panel_auto_zoomed = False
        if (st.panel_cols, st.window_cols) != (self._panel_cols, self._panel_window_cols):
            self._panel_cols, self._panel_window_cols = st.panel_cols, st.window_cols
            self._panel_width_due = now + PANEL_WIDTH_SAVE_DELAY

    def _save_panel_width(self):
        """Store the divider position as the panel_width pref, unless the
        panel is gone or zoomed (a zoomed pane reports the window width)."""
        self._panel_width_due = None
        if not self.panel_job or self.panel_zoomed or self._panel_cols <= 0:
            return
        pref = _panel.width_pref(self._panel_cols, self._panel_window_cols)
        prefs = _load_dash_prefs()
        if prefs.get("panel_width") == pref:
            return
        prefs["panel_width"] = pref
        try:
            _save_dash_prefs(prefs)
        except OSError:
            pass

    def _on_panel_closed(self):
        """The panel went away (← in the job, its view exited, Close panel):
        reload, land on the job that was open, forget the panel."""
        jid = self.panel_job
        self._panel_reset()
        self.reload(force_devin=True)
        if jid and getattr(self, "tab", TAB_JOBS) == TAB_JOBS:
            self._select_by_id(jid)
            if not self._cursor_on(jid):
                # The row is folded away (a collapsed chain or group): unfold
                # it, as `o` does, so the cursor really lands on the job.
                self._reveal_job(jid)

    def _panel_reset(self):
        self.panel_job = None
        self.panel_pane = None
        self.panel_active = False
        self.panel_zoomed = False
        self._panel_auto_zoomed = False
        self._panel_width_due = None
        self._panel_cols = 0
        self._panel_window_cols = 0
        self._panel_title = ""
        self._panel_title_reload = None
        self._panel_devin_before = frozenset()

    def _panel_sync_job(self):
        """After a reload: give a brand-new Devin session its real id once it
        is listed, and keep the panel's title on the job's name and state."""
        stamp = getattr(self, "last_reload", None)
        if stamp == self._panel_title_reload:
            return
        self._panel_title_reload = stamp
        jid = self.panel_job
        if (jid.startswith(DEVIN_LATEST)
                and getattr(self, "tab", TAB_JOBS) == TAB_JOBS
                and not getattr(self, "zombie_mode", False)):
            fresh = [
                j for j in getattr(self, "jobs", ())
                if j.get("backend") == "devin"
                and j.get("_id") not in self._panel_devin_before
            ]
            if fresh:
                resolved = self._resolve_latest_devin(jid)
                if resolved:
                    self.panel_job = jid = resolved
        if jid.startswith(DEVIN_LATEST):
            return
        title = self._panel_title_for(jid)
        if title and title != self._panel_title:
            self._panel_title = title
            _panel.set_title(title)

    def _panel_title_for(self, jid, row=None):
        """`<job name> · <state>` for the panel's title chip."""
        if row is None or not row.get("name"):
            row = next(
                (r for r in getattr(self, "rows", ())
                 if r.get("id") == jid and r.get("kind") in JOB_ROW_KINDS),
                None,
            )
        if row is not None and row.get("name"):
            name, state = row.get("name"), row.get("state", "")
        else:
            job = next(
                (j for j in getattr(self, "jobs", ()) if j.get("_id") == jid), None
            )
            if job is None:
                return ""
            name = _helper.display_name(job, getattr(self, "sidecar", {}).get(jid, {}))
            state = _helper.effective_state(
                job, (getattr(self, "activity_map", None) or {}).get(jid)
            )
        name = " ".join(str(name or jid).split())
        return f"{name} · {state}" if state else name

    # Actions (keys, the Actions menus and Settings).

    def _cursor_job_row(self):
        rows = getattr(self, "rows", None) or []
        if not (0 <= self.cursor < len(rows)):
            return None
        row = rows[self.cursor]
        return row if row.get("kind") in JOB_ROW_KINDS else None

    def _action_open_panel(self):
        """Open the cursor's job in the side panel (or move to it if open)."""
        row = self._cursor_job_row()
        if row is None:
            self.flash_msg = "Move to a job row first"
            return
        self._open_in_claude(row, full=False)

    def _action_open_full(self):
        """O: open the cursor's job full screen; on the open job's row,
        toggle full screen."""
        row = self._cursor_job_row()
        if row is None:
            self.flash_msg = "Move to a job row first"
            return
        if self._panel_row_is_open(row):
            if getattr(self, "_panel_auto_zoomed", False):
                # Too narrow to split: one pane shows at a time, so "full
                # screen" is just showing the job. Toggling the zoom here
                # would split into a sliver until the auto-zoom undid it.
                _panel.focus("panel")
            else:
                _panel.zoom("toggle")
            self._panel_dirty = True
            return
        self._open_in_claude(row, full=True)

    def _action_close_panel(self):
        if not self.panel_job:
            self.flash_msg = "No job is open in the side panel"
            return
        if _panel.close_panel():
            self._on_panel_closed()
        else:
            self._panel_dirty = True

    def _action_panel_switch(self):
        if self.panel_job:
            _panel.focus("other")
            self._panel_dirty = True

    def _action_panel_tab(self):
        """Tab on the Jobs tab: move to the job in the side panel. With no
        panel open it only says so (s is the sort key)."""
        if getattr(self, "panel_job", None):
            self._action_panel_switch()
        else:
            self.flash_msg = TAB_NO_PANEL_MSG

    def _action_panel_zoom(self):
        if self.panel_job:
            _panel.zoom("toggle")
            self._panel_dirty = True

    def _action_panel_resize(self, delta):
        if self.panel_job and not _panel.resize(delta):
            self.flash_msg = "Can't resize the panel now (full screen, or at its limit)"
        self._panel_dirty = True

    def _action_panel_reset_width(self):
        if self.panel_job:
            _panel.reset_width()
            self._panel_dirty = True

    def _action_find_open_job(self):
        """o: put the cursor on the open job's row, unfolding whatever chain,
        group or section hides it."""
        jid = self.panel_job
        if not jid:
            self.flash_msg = "No job is open in the side panel"
            return
        if getattr(self, "tab", TAB_JOBS) != TAB_JOBS:
            self._switch_tab(TAB_JOBS)
        if jid.startswith(DEVIN_LATEST):
            self.flash_msg = "The new Devin session isn't listed yet"
            return
        if self._reveal_job(jid):
            return
        if self.search:
            self.flash_msg = f"The open job is hidden by the filter {self.search!r}"
        else:
            self.flash_msg = "The open job isn't in this list (* shows every project)"

    def _reveal_job(self, jid):
        """Select job `jid`, first expanding the chains, groups and sections
        that fold it away. False when no expansion would show it (a filter,
        the project scope, or it is gone)."""
        if self._cursor_on(jid):
            return True
        self._select_by_id(jid)
        if self._cursor_on(jid):
            return True
        saved = (self.expanded_chains, self.expanded_groups,
                 self.collapsed_sections, self.collapsed_pr_groups)
        try:
            self.expanded_chains = set(saved[0]) | set(self._known_chain_names())
            self.expanded_groups = set(saved[1]) | {
                g["id"] for g in getattr(self, "groups", ())
            }
            self.collapsed_sections = frozenset()
            self.collapsed_pr_groups = frozenset()
            self._rebuild_rows()
            chains, gids = reveal_ancestors(self.rows, jid)
        finally:
            (self.expanded_chains, self.expanded_groups,
             self.collapsed_sections, self.collapsed_pr_groups) = saved
        if chains is None:
            self._rebuild_rows()
            return False
        if chains - self.expanded_chains:
            self.expanded_chains = set(self.expanded_chains) | chains
            self._persist_expanded()
        if gids:
            self._set_groups_expanded(gids, True)
        self._rebuild_rows()
        self._select_by_id(jid)
        return self._cursor_on(jid)

    def _cursor_on(self, jid):
        rows = getattr(self, "rows", None) or []
        return 0 <= self.cursor < len(rows) and rows[self.cursor].get("id") == jid

    def _settings_open_mode(self):
        self.open_mode = (
            OPEN_MODE_FULL if self.open_mode == OPEN_MODE_PANEL else OPEN_MODE_PANEL
        )
        prefs = _load_dash_prefs()
        prefs["open_mode"] = self.open_mode
        _save_dash_prefs(prefs)
        self.flash_msg = "Open jobs in: " + self._settings_open_mode_value()

    def _settings_open_mode_value(self):
        return "full screen" if self.open_mode == OPEN_MODE_FULL else "side panel"

    def _settings_panel_shift_tab(self):
        self.panel_shift_tab = not self.panel_shift_tab
        prefs = _load_dash_prefs()
        prefs["panel_shift_tab"] = self.panel_shift_tab
        _save_dash_prefs(prefs)
        _panel.set_shift_tab(self.panel_shift_tab)
        self.flash_msg = (
            "Shift-Tab switches panels" if self.panel_shift_tab
            else "Shift-Tab passes through; Ctrl-Shift / Ctrl-Cmd / Cmd-Option ← / → switch panels"
        )

    def _settings_panel_shift_tab_value(self):
        return "on" if self.panel_shift_tab else "off"

    def _settings_panel_rows(self):
        """Settings › Opening jobs rows that only mean something in the host."""
        if not getattr(self, "panel_hosted", False):
            return []
        return [
            ("Open jobs in: side panel / full screen (O always opens full screen)",
             self._settings_open_mode, self._settings_open_mode_value),
            ("Shift-Tab switches panels (off: Claude uses it; Ctrl-Shift / Ctrl-Cmd / Cmd-Option ← / → always switch)",
             self._settings_panel_shift_tab, self._settings_panel_shift_tab_value),
        ]
