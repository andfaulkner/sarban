# Part of scripts/sb-agents-dash.py: settings value handlers, Jira columns, auto refresh, PR targets.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashSettingsValuesMixin:
    # ── Model settings handlers ──────────────────────────────────────

    def _settings_claude_model(self):
        self._action_pick_claude_model()

    @staticmethod
    def _settings_claude_model_value():
        m = _get_model()
        return model_display_name(m) if m else "not set"

    def _settings_claude_effort(self):
        self._action_pick_effort()

    @staticmethod
    def _settings_claude_effort_value():
        return _get_effort_level() or "not set"

    def _settings_job_mode(self):
        self._action_pick_job_mode()

    def _settings_job_mode_value(self):
        return job_mode_label(getattr(self, "job_mode", JOB_MODE_DEFAULT))

    def _settings_devin_off(self):
        """Settings › Model › Devin: shut Devin off or turn it back on. Off
        takes the Devin model off the Models row and Devin out of the keys,
        menus and help, and refuses every new Devin session. Sessions that
        already exist stay listed and can still be opened."""
        off = not devin_off()
        set_devin_off(off)
        _save_devin_off(off)
        self.flash_msg = "Devin: " + (
            "off (hidden, no new Devin sessions)" if off else "on"
        )

    @staticmethod
    def _settings_devin_off_value():
        if devin_off():
            return "off"
        return "on" if devin_available() else "on (devin CLI not found)"

    def _settings_devin_model(self):
        self._action_pick_devin_model()

    @staticmethod
    def _settings_devin_model_value():
        m = _get_devin_model()
        return model_display_name(m) if m else "not set"

    def _settings_jira_hide_empty(self):
        self.jira_hide_empty = not self.jira_hide_empty
        prefs = _load_dash_prefs()
        prefs["jira_hide_empty_columns"] = self.jira_hide_empty
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self.flash_msg = "Hide empty groups " + ("on" if self.jira_hide_empty else "off")

    def _settings_jira_sprint_join(self):
        self.jira_sprint_join = not self.jira_sprint_join
        self._jira_sprint_join_session = None
        prefs = _load_dash_prefs()
        prefs["jira_sprint_join"] = self.jira_sprint_join
        _save_dash_prefs(prefs)
        self.flash_msg = "Sprint join " + ("on" if self.jira_sprint_join else "off")

    def _settings_jira_notify(self):
        prefs = _load_dash_prefs()
        prefs["jira_notify_watched"] = not prefs.get("jira_notify_watched", True)
        _save_dash_prefs(prefs)
        self.jira_notify = _jira.jira_notify_enabled(prefs)
        if os.environ.get("SB_AGENTS_JIRA_NOTIFY", "").strip() == "0":
            self.flash_msg = "Jira notifications off (SB_AGENTS_JIRA_NOTIFY=0)"
        else:
            self.flash_msg = "Jira notifications " + ("on" if self.jira_notify else "off")

    @staticmethod
    def _on_off(flag):
        return "on" if flag else "off"

    def _settings_jira_card_lines_value(self):
        return "2 rows" if self.jira_card_lines == 2 else "1 row"

    def _settings_jira_done_days_value(self):
        return f"{self.jira_done_days} days"

    def _settings_jira_ghost_ttl_value(self):
        return f"{self.jira_ghost_ttl} min"

    def _settings_jira_stale_days_value(self):
        return f"{self.jira_stale_days} days" if self.jira_stale_days else "off"

    def _settings_jira_sort_value(self):
        return self.jira_sort

    def _settings_jira_hide_empty_value(self):
        return self._on_off(self.jira_hide_empty)

    def _settings_jira_sprint_join_value(self):
        return self._on_off(self.jira_sprint_join)

    def _settings_jira_notify_value(self):
        env_off = os.environ.get("SB_AGENTS_JIRA_NOTIFY", "").strip() == "0"
        return self._on_off(self.jira_notify and not env_off)

    @staticmethod
    def _settings_jira_rich_warning_value():
        return Dashboard._on_off(_load_dash_prefs().get("jira_warn_rich_desc", True))

    def _settings_jira_columns_value(self):
        jira = getattr(self, "jira", None)
        if jira is None:
            return "unavailable"
        total = len(jira.columns["columns"])
        hidden = len(jira.hidden)
        column_ids = {c["id"] for c in jira.columns["columns"]}
        folded = len(column_ids & jira.collapsed - jira.hidden)
        return f"{total - hidden} shown · {folded} folded · {hidden} hidden"

    def _settings_jira_columns(self):
        if getattr(self, "jira", None) is None:
            self.flash_msg = "Jira is not available"
            return
        columns = self.jira.columns["columns"]
        sel = 0
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Jira columns", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            for i, col in enumerate(columns):
                if col["id"] in self.jira.hidden:
                    mark = " "
                elif col["id"] in self.jira.collapsed:
                    mark = "-"
                else:
                    mark = "✓"
                attr = curses.A_REVERSE if i == sel else 0
                label = f" [{mark}] {col['title']} "
                put(3 + i, 2, label, attr)
                x = 2 + len(label) + 1
                preview = _jira.fit(", ".join(col.get("statuses") or []), max(0, w - x - 1))
                put(3 + i, x, preview.rstrip(), dim)
            put(
                h - 1, 0,
                " ↑/↓=navigate  Space=cycle ✓/-/hidden  e=edit statuses  Esc/q=back",
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(columns), len(columns))) is not None:
                sel = nav
            elif ch in (ord(" "), 10, curses.KEY_ENTER):
                col_id = columns[sel]["id"]
                if col_id in self.jira.hidden:
                    self.jira.hidden.discard(col_id)
                elif col_id in self.jira.collapsed:
                    self.jira.collapsed.discard(col_id)
                    self.jira.hidden.add(col_id)
                else:
                    self.jira.collapsed.add(col_id)
                prefs = _load_dash_prefs()
                prefs["jira_hidden_columns"] = sorted(self.jira.hidden)
                prefs["jira_collapsed_columns"] = sorted(self.jira.collapsed)
                _save_dash_prefs(prefs)
            elif ch == ord("e"):
                col = columns[sel]
                text = self._input_prompt(
                    f"Statuses for {col['title']} (comma-separated)",
                    initial=", ".join(col.get("statuses") or []), allow_empty=True,
                )
                if text is None:
                    continue
                col["statuses"] = _jira.parse_status_list(text)
                if not _jira.save_columns_config(self.jira.columns):
                    self.flash_msg = "jira: could not write columns file"
                else:
                    self.flash_msg = f"Statuses for {col['title']}: {len(col['statuses'])}"
                self._rebuild_rows()
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _maybe_auto_refresh(self):
        """
        Idle-tick poll. Once AUTO_REFRESH_SECS has passed, re-read jobs,
        pins and the sidecar from disk so the table keeps up with jobs
        that start, change state or finish while the dashboard sits open.

        Silent by design: it holds the cursor on the same job and leaves
        flash_msg alone, so a poll never stomps the message from the last
        action. Skipped while a search is being typed, so rows do not move
        under a half-finished query.

        Returns True when a reload actually happened.
        """
        if self.searching:
            return False
        reloaded = False
        every = auto_refresh_secs()
        if every and time.monotonic() - self.last_reload >= every:
            keep_id = self.rows[self.cursor]["id"] if self.rows else None
            self.reload()
            if keep_id:
                self._select_by_id(keep_id)
            reloaded = True
        live_every = activity_refresh_secs()
        last_poll = getattr(self, "_last_activity_poll", None)
        if (
            live_every and not reloaded and last_poll is not None
            and time.monotonic() - last_poll >= live_every
        ):
            self._start_mem_map()
        pr_every = pr_refresh_secs()
        if (
            getattr(self, "tab", TAB_JOBS) == TAB_PRS and pr_every
            and not getattr(self, "zombie_mode", False)
            and getattr(self, "prs_fetched_at", None) is not None
            and time.monotonic() - self.prs_fetched_at >= pr_every
        ):
            self._fetch_prs()
        jira = getattr(self, "jira", None)
        if (
            jira is not None and jira.client is not None
            and not getattr(self, "zombie_mode", False)
            and (self._jira_shown or jira.cache.get("synced_at"))
        ):
            self._start_jira_sync()
        docker_every = _docker.docker_refresh_secs()
        if (
            getattr(self, "tab", TAB_JOBS) == TAB_DOCKER and docker_every
            and not getattr(self, "zombie_mode", False)
            and not self._docker_sync_in_flight()
            and (
                self.docker_fetched_mono is None
                or time.monotonic() - self.docker_fetched_mono >= docker_every
            )
        ):
            self._start_docker_sync()
        return reloaded

    def _action_refresh(self):
        """r: re-read jobs, pins and sidecar from disk, keeping the cursor
        on whatever row it was on."""
        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.reload()
        if keep_id:
            self._select_by_id(keep_id)
        self.flash_msg = f"Refreshed — {self.total_jobs} job(s)"

    def _pr_targets(self):
        """Selected PR rows (row order), else the PR under the cursor."""
        if self.selected:
            return [
                r for r in self.rows
                if r["kind"] == ROW_PR and r["id"] in self.selected
            ]
        if self.rows and self.cursor < len(self.rows):
            row = self.rows[self.cursor]
            if row["kind"] == ROW_PR:
                return [row]
        return []

    def _pr_dict_for_url(self, url):
        """PRs-tab shaped dict for a linked URL: the fetched PR when the cache has it, else parsed from the URL."""
        pr = self.pr_by_url.get(url)
        if pr:
            return pr
        m = PR_URL_RE.search(url)
        if not m:
            return None
        return {"id": url, "url": url, "repo": f"{m.group(1)}/{m.group(2)}",
                "repo_short": m.group(2), "number": int(m.group(3)), "title": "",
                "is_issue": False}

    def _job_tab_pr_targets(self, verb):
        """PR(s) behind the Jobs-tab cursor row: [] when the row has none, None when the picker was cancelled."""
        if self.selected or not self.rows or self.cursor >= len(self.rows):
            return []
        row = self.rows[self.cursor]
        kind = row.get("kind")
        if kind == ROW_JOB_PR:
            urls = [row["url"]]
        elif kind == ROW_JOBGROUP_HEADER and row.get("pr_url"):
            urls = [row["pr_url"]]
        elif kind in JOB_ROW_KINDS and row.get("prs"):
            urls = list(row["prs"])
        else:
            return []
        prs = [p for p in map(self._pr_dict_for_url, urls) if p]
        if len(prs) <= 1:
            return prs
        choice = self._fuzzy_pick(
            f"{verb} which PR?", prs, label=self._pr_label,
            haystack=lambda p: f"{p['repo_short']}#{p['number']} {p['title']}",
        )
        return None if choice is None else [choice]
