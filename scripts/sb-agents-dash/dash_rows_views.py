# Part of scripts/sb-agents-dash.py: PR fetch, _rebuild_rows, scope and filters, restart, saved views.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashRowsViewsMixin:
    def _prs_fetch_in_flight(self):
        return self._prs_thread is not None and self._prs_thread.is_alive()

    def _fetch_prs(self, announce=False):
        """Start a background gh fetch; no-op while one is already running."""
        if self._prs_fetch_in_flight():
            return
        self._prs_announce = self._prs_announce or announce
        self._prs_result = None

        def work():
            self._prs_result = fetch_all_prs()

        self._prs_thread = threading.Thread(target=work, daemon=True)
        self._prs_thread.start()

    def _poll_prs_fetch(self):
        """Apply a finished background fetch. Returns True when it applied."""
        result = self._prs_result
        if result is None or self.searching:
            return False
        self._prs_result = None
        prs, err, slack_err = result
        self.prs_error = err
        self.prs_slack_error = slack_err
        self.prs_fetched_at = time.monotonic()
        if not err:
            self.prs = prs
            self.prs_data_at = save_prs_cache(prs)
            self._prune_pr_pins()
        links_before = (self.pr_links_by_job, self.pr_abbrevs, self.pr_by_url)
        self._recompute_pr_links()
        links_changed = links_before != (
            self.pr_links_by_job, self.pr_abbrevs, self.pr_by_url
        )
        if (self.tab == TAB_PRS or links_changed) and not self.zombie_mode:
            self._rebuild_keeping_cursor()
        if self._prs_announce:
            self._prs_announce = False
            n_slack = sum(p.get("via") == "slack" for p in self.prs["assigned"])
            self.flash_msg = (
                f"Refreshed — {len(self.prs['mine'])} mine, "
                f"{len(self.prs['assigned'])} assigned ({n_slack} via Slack), "
                f"{len(self.prs['review'])} to review, "
                f"{len(self.prs['involves'])} wider"
                if not err else f"gh error: {err}"
            )
        return True

    def _prune_pr_pins(self):
        live = {p["url"] for kind in PR_KINDS for p in self.prs.get(kind, [])}
        pinned = [u for u in self.pr_pinned if u in live]
        current = [u for u in self.pr_current if u in live]
        active = [u for u in self.pr_active if u in live]
        if (
            pinned == self.pr_pinned
            and current == self.pr_current
            and active == self.pr_active
        ):
            return
        self.pr_pinned, self.pr_current, self.pr_active = pinned, current, active
        try:
            write_pr_pins(self.jobs_dir, pinned, current, active)
        except OSError:
            pass

    def _rebuild_rows(self):
        if self.zombie_mode:
            self.rows = self._zombie_rows()
        elif self.tab == TAB_JIRA:
            self.rows = []
            self.jira_board = self._jira_build_board()
            self._jira_build_list()
            self._jira_clamp()
        elif self.tab == TAB_DOCKER:
            self.rows = self._docker_rows()
        elif self.tab == TAB_PRS:
            self.rows = build_pr_rows(
                self.prs, self.search,
                loading=self._prs_fetch_in_flight(),
                pinned=self.pr_pinned, current=self.pr_current,
                active=self.pr_active,
                job_links=self.pr_links_by_pr,
                jobs_by_id=self._pr_jobs_by_id(),
                expanded_prs=self.expanded_prs,
                job_sources=self.pr_link_sources,
                jira_keys=self.jira_keys_by_pr,
            )
            if self.cursor < len(self.rows) and not self.rows[self.cursor].get(
                "selectable", True
            ):
                self.cursor = next(
                    (i for i, r in enumerate(self.rows) if r.get("selectable")),
                    self.cursor,
                )
        else:
            flat = getattr(self, "flat_view", False)
            scoped = self._scoped_jobs()
            self.stuck_ids = stuck_job_ids(scoped, self.activity_map)
            filtered = self._only_queue_jobs(self._only_group_jobs(
                self._only_chain_jobs(self._without_done(scoped))
            ))
            self.rows = prepare_rows(
                filtered, self.sidecar, self.pin_set,
                sort_key=SORT_MODES[self.sort_idx],
                group_mode=effective_group_mode(
                    GROUP_MODES[self.group_idx], flat
                ),
                filter_query=self.search,
                expanded_chains=self.expanded_chains,
                current_set=self.current_set,
                active_set=self.active_set,
                mem_map=self.mem_map,
                groups=self._groups_for_rows(),
                expanded_groups=self.expanded_groups,
                pr_links=self.pr_links_by_job,
                pr_abbrevs=self.pr_abbrevs,
                pr_sources=self.pr_link_sources,
                pr_min=self.pr_link_min,
                expanded_job_prs=self.expanded_job_prs,
                pr_titles=pr_titles_from_prs(self.prs),
                activity_map=self.activity_map,
                collapsed_pr_groups=self.collapsed_pr_groups,
                collapsed_sections=self.collapsed_sections,
                pr_by_url=self.pr_by_url,
                jira_keys=self.jira_keys_by_job,
                cluster_groups=False if flat else self.group_clustering,
                manual_order=self.order,
                name_display=self.name_display,
                queue=self._scoped_queue(),
                collapsed_queues=getattr(self, "collapsed_queues", set()),
                queue_names=getattr(self, "queue_names", {}),
                held_pool=self.jobs,
                prioritize=getattr(self, "prioritize", True),
                pending_chain_names=getattr(self, "_chain_pending_names", {}),
            )
        self._settle_cursor()
        self._clamp_scroll()

    def _sorted_job_ids(self, sort_key):
        """Every job id in on-screen sort order; unfiltered so jobs a search
        hides keep their place."""
        flat = getattr(self, "flat_view", False)
        return [
            e["id"] for e in sorted_enriched_jobs(
                self.jobs, self.sidecar, self.pin_set, sort_key, "",
                self.current_set, self.active_set, self.mem_map,
                self._groups_for_rows(),
                effective_group_mode(GROUP_MODES[self.group_idx], flat),
                self.pr_links_by_job,
                self.pr_abbrevs, self.pr_link_sources, self.pr_link_min,
                self.activity_map, self.pr_by_url, self.jira_keys_by_job,
                self.order, False if flat else self.group_clustering,
                getattr(self, "prioritize", True),
            )
        ]

    def _pr_jobs_by_id(self):
        if not self.pr_links_by_pr:
            return {}
        return {e["id"]: e for e in self._enriched_jobs()}

    def _enriched_jobs(self):
        return [
            enrich_job(j, self.sidecar, self.pin_set, self.current_set,
                       self.active_set, self.mem_map, self.pr_links_by_job,
                       self.pr_abbrevs, self.pr_link_sources, self.pr_link_min,
                       self.activity_map, self.pr_by_url, self.jira_keys_by_job)
            for j in self.jobs
        ]

    # ── Job scope: this project's jobs / every project's ───────────────

    def _project_dir(self):
        """The directory the dash was started in: what "this project" means."""
        return getattr(self, "project_dir", None) or os.getcwd()

    def _all_projects(self):
        return getattr(self, "job_scope", JOB_SCOPE_PROJECT) == JOB_SCOPE_ALL

    def _scope_label(self):
        if self._all_projects():
            return "all projects"
        root = self._project_dir().rstrip("/")
        parts = [p for p in root.split("/") if p]
        return "/".join(parts[-2:]) or root or "/"

    _GIT_BRANCH_TTL = 10.0

    def _git_branch(self):
        """Current git branch of the project dir, cached for _GIT_BRANCH_TTL seconds."""
        now = time.monotonic()
        ts, cached = self._branch_cache
        if cached and now - ts < self._GIT_BRANCH_TTL:
            return cached
        try:
            out = subprocess.run(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"],
                cwd=self._project_dir(),
                capture_output=True, text=True, timeout=2,
            )
            branch = out.stdout.strip() if out.returncode == 0 else ""
        except Exception:
            branch = ""
        self._branch_cache = (now, branch)
        return branch

    def _scoped_jobs(self):
        """self.jobs narrowed to this project (cwd = the current directory or
        one below it) unless every project is shown. self.jobs itself stays
        complete: the chain / group / queue syncs that write files must see
        every job, and PR links keep pointing at jobs from other projects.
        Reads the scope and directory straight from the attributes so it also
        serves reload() on objects that only borrow that method."""
        if getattr(self, "job_scope", JOB_SCOPE_PROJECT) == JOB_SCOPE_ALL:
            return self.jobs
        root = getattr(self, "project_dir", None) or os.getcwd()
        return [j for j in self.jobs if _helper.job_in_dir(j, root)]

    def _without_done(self, jobs):
        """Drop jobs explicitly marked done (D / .) while the "active"
        button is on. A job that merely finished (state done) stays listed.
        Display only: self.jobs stays complete."""
        if not getattr(self, "hide_done", False):
            return jobs
        sidecar = getattr(self, "sidecar", None) or {}
        # A chain marked Done has all its steps marked; its parent job (the
        # one that launched it) is not itself marked, so hide it with them.
        kids = {}
        for j in jobs:
            if _helper.match_chain(j.get("name", "")):
                lb = (sidecar.get(j["_id"]) or {}).get(_helper.LAUNCHED_BY_KEY, "")
                if lb:
                    kids.setdefault(lb, []).append(j["_id"])
        done_parents = {
            p for p, ids in kids.items()
            if all(sidecar.get(i, {}).get("done") for i in ids)
        }
        return [
            j for j in jobs
            if not sidecar.get(j["_id"], {}).get("done")
            and j["_id"] not in done_parents
        ]

    def _only_chain_jobs(self, jobs):
        """Keep only jobs that are chain steps (name matches the chain
        pattern) or chain parents (another job's launched_by). When the
        'chains' button is off, return jobs unchanged."""
        if not getattr(self, "only_chains", False):
            return jobs
        match_chain = _helper.match_chain
        chain_ids = set()
        parent_ids = set()
        sidecar = getattr(self, "sidecar", None) or {}
        for j in jobs:
            jid = j["_id"]
            if match_chain(j.get("name", "")):
                chain_ids.add(jid)
                lb = (sidecar.get(jid) or {}).get(_helper.LAUNCHED_BY_KEY, "")
                if lb:
                    parent_ids.add(lb)
        # A chain queued as a queue step shows in that queue: keep the job
        # the queue hangs off.
        queue = getattr(self, "queue", None) or []
        by_id = {e["id"]: e for e in queue}
        queue_roots = {
            _helper.queue_root_job(e, by_id) for e in queue
            if _helper.entry_is_chain(e)
        }
        keep = chain_ids | parent_ids | queue_roots
        return [j for j in jobs if j["_id"] in keep]

    def _only_queue_jobs(self, jobs):
        """Keep only the jobs a queue hangs off (the queued rows and their
        headers follow them). When the 'queues' button is off, return jobs
        unchanged."""
        if not getattr(self, "only_queues", False):
            return jobs
        bases = queue_base_ids(self._scoped_queue())
        return [j for j in jobs if j["_id"] in bases]

    def _only_group_jobs(self, jobs):
        """Keep only jobs that belong to a job group. When the 'groups'
        button is off, return jobs unchanged."""
        if not getattr(self, "only_groups", False):
            return jobs
        groups = self._groups_for_rows()
        grouped_ids = set()
        for g in groups or []:
            grouped_ids.update(g.get("jobs", []))
        return [j for j in jobs if j["_id"] in grouped_ids]

    def _action_toggle_hide_done(self):
        """The "active" button beside group: hide finished jobs / show
        them again."""
        keep = self._cursor_row_id()
        self.hide_done = not self.hide_done
        _save_hide_done(self.hide_done)
        self._rebuild_rows()
        if keep:
            self._select_by_id(keep)
        self.flash_msg = (
            "Active jobs only (done hidden)" if self.hide_done
            else "All jobs (done shown)"
        )

    def _action_toggle_only_chains(self):
        keep = self._cursor_row_id()
        self.only_chains = not self.only_chains
        if self.only_chains:
            self.only_groups = False
            self.only_queues = False
        prefs = _load_dash_prefs()
        prefs["only_chains"] = self.only_chains
        prefs["only_groups"] = self.only_groups
        prefs["only_queues"] = self.only_queues
        _save_dash_prefs(prefs)
        self.selected.clear()
        self._rebuild_rows()
        if keep:
            self._select_by_id(keep)
        self.flash_msg = (
            "Chains only" if self.only_chains
            else "All jobs (chains filter off)"
        )

    def _action_toggle_only_groups(self):
        keep = self._cursor_row_id()
        self.only_groups = not self.only_groups
        if self.only_groups:
            self.only_chains = False
            self.only_queues = False
        prefs = _load_dash_prefs()
        prefs["only_groups"] = self.only_groups
        prefs["only_chains"] = self.only_chains
        prefs["only_queues"] = self.only_queues
        _save_dash_prefs(prefs)
        self.selected.clear()
        self._rebuild_rows()
        if keep:
            self._select_by_id(keep)
        self.flash_msg = (
            "Grouped jobs only" if self.only_groups
            else "All jobs (groups filter off)"
        )

    def _action_toggle_only_queues(self):
        keep = self._cursor_row_id()
        self.only_queues = not self.only_queues
        if self.only_queues:
            self.only_chains = False
            self.only_groups = False
        prefs = _load_dash_prefs()
        prefs["only_queues"] = self.only_queues
        prefs["only_chains"] = self.only_chains
        prefs["only_groups"] = self.only_groups
        _save_dash_prefs(prefs)
        self.selected.clear()
        self._rebuild_rows()
        if keep:
            self._select_by_id(keep)
        self.flash_msg = (
            "Queues only" if self.only_queues
            else "All jobs (queues filter off)"
        )

    # ── Restart into the code on disk ──────────────────────────────────

    def _stale_code(self):
        """The dashboard's code files that changed on disk since it started
        and are committed (a file a job is still editing does not count
        yet). Read at most once per CODE_CHECK_SECS, so drawing does no
        file work per frame."""
        at, names = self._stale_code_cache
        now = time.monotonic()
        if not at or now - at >= CODE_CHECK_SECS:
            try:
                names = tuple(stale_code_files())
                if names and code_edit_in_progress(names):
                    names = ()
            except Exception:
                names = ()
            self._stale_code_cache = (now, names)
        return names

    def _action_restart_dashboard(self):
        """Start the dashboard again so it runs the code now on disk. The
        wrapper (scripts/sb-agents) relaunches it after a hand-off, on the
        same row, with the undo steps and any side panel kept."""
        if not getattr(self, "resume_file", None):
            self.flash_msg = "Cannot restart from here: quit (q) and run ./sb agents again"
            return
        bad = broken_code_files()
        if bad:
            self.flash_msg = (
                f"Not restarting: {bad[0]} does not compile right now "
                "(a job may be editing it). Try again shortly."
            )
            return
        with open(self.resume_file, "w") as f:
            f.write(":\n")  # nothing to run in between
            f.write((self._cursor_row_id() or "") + "\n")
        self.handoff_exit = True

    # ── Saved views: the save / load boxes in the view block ───────────
    # Data layer: sb-agents-views.py. Plan: docs/todos/todo-agents-saved-views.md.

    def _current_view_settings(self):
        """The live Jobs-tab view (not the prefs file) as a view's settings."""
        return {
            "hidden_columns": sorted(getattr(self, "hidden_columns", None) or ()),
            "sort_mode": SORT_MODES[getattr(self, "sort_idx", 0)],
            "group_mode": GROUP_MODES[getattr(self, "group_idx", 0)],
            "hide_done": bool(getattr(self, "hide_done", False)),
            "prioritize": bool(getattr(self, "prioritize", True)),
            "flat_view": bool(getattr(self, "flat_view", False)),
            "group_clustering": bool(getattr(self, "group_clustering", True)),
            "only_chains": bool(getattr(self, "only_chains", False)),
            "only_groups": bool(getattr(self, "only_groups", False)),
            "only_queues": bool(getattr(self, "only_queues", False)),
        }

    def _apply_view_settings(self, settings):
        """Make `settings` the live view and write it to the dash prefs in one
        save. Stale values are repaired first (sanitize_settings); a group
        sort with no Group column drawn falls back to the first sort mode,
        as the Settings column toggle does. Returns the applied settings."""
        s = _views.sanitize_settings(
            settings, [c for c, _ in HIDEABLE_COLUMNS], SORT_MODES, GROUP_MODES,
            GROUP_COLUMN_MODES,
        )
        keep = self._cursor_row_id()
        self.hidden_columns = set(s["hidden_columns"])
        self.sort_idx = SORT_MODES.index(s["sort_mode"])
        self.group_idx = GROUP_MODES.index(s["group_mode"])
        self.hide_done = s["hide_done"]
        self.prioritize = s.get("prioritize", True)
        self.flat_view = s["flat_view"]
        self.group_clustering = s["group_clustering"]
        self.only_chains = s.get("only_chains", False)
        self.only_groups = s.get("only_groups", False)
        self.only_queues = s.get("only_queues", False)
        if SORT_MODES[self.sort_idx] == "group" and not self._show_group_column():
            self.sort_idx = 0
            s["sort_mode"] = SORT_MODES[0]
        prefs = _load_dash_prefs()
        prefs.update(s)
        try:
            _save_dash_prefs(prefs)
        except OSError:
            pass
        self.selected.clear()
        self._rebuild_rows()
        if keep:
            self._select_by_id(keep)
        return s

    def _view_is_current(self):
        """A test for the rows of the Save and Load boxes: True for a view
        whose settings are the live Jobs-tab view. Both sides are repaired
        the same way first (sanitize_settings), so a view with a stale value
        matches the view it loads as. The live view is read once: it does
        not change while a box is open."""
        def clean(settings):
            return _views.sanitize_settings(
                settings, [c for c, _ in HIDEABLE_COLUMNS], SORT_MODES,
                GROUP_MODES, GROUP_COLUMN_MODES,
            )

        live = clean(self._current_view_settings())
        return lambda v: is_view_row(v) and clean(v["settings"]) == live

    def _pick_saved_view(self, title, entries, footer, typed=None,
                         pinned=None, on_pin=None):
        """`typed(query)` may give the first row for the text typed into the
        filter line (the Save picker: the name to save under), so Enter on
        a typed name saves that name and never a view it merely filters to.
        With `pinned` (a list of names, kept current by `on_pin`), each view
        gets a ★ column. A default view says `default` where a saved one
        says when it was saved. A view that sets exactly the live view is
        the current one: its name is green and bold and VIEW_CURRENT_TAG
        follows it."""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        default_attr = curses.color_pair(C_RED)
        current_attr = curses.color_pair(C_GREEN) | curses.A_BOLD
        is_current = self._view_is_current()

        def label(v):
            if v.get("locked"):
                return [(
                    f'"{v["name"]}" is a default view: save under another name',
                    curses.color_pair(C_RED) | curses.A_DIM,
                )]
            if v.get("bad"):
                return [(
                    f"Name too long: {len(v['name'])} characters, "
                    f"{_views.MAX_NAME_LEN} at most", dim,
                )]
            if v.get("typed"):
                return [(f'＋ Save as new view "{v["name"]}"', curses.A_BOLD)]
            if v.get("new"):
                return [(v["name"], curses.A_BOLD)]
            star = ""
            if pinned is not None:
                star = "★ " if v["name"].casefold() in {
                    n.casefold() for n in pinned
                } else "  "
            is_default = _views.is_default_view(v)
            when = "default" if is_default else view_saved_when(v["saved_at"])
            tail = (f"  {when}  {view_settings_summary(v['settings'])}", dim)
            if is_current(v):
                return [
                    (star + v["name"], current_attr),
                    (f"  {VIEW_CURRENT_TAG}", curses.color_pair(C_GREEN)),
                    tail,
                ]
            return [(star + v["name"], default_attr if is_default else 0), tail]

        total = sum(1 for v in entries if is_saved_view(v))
        defaults = sum(1 for v in entries if _views.is_default_view(v))

        def count(shown, query):
            return saved_views_count_text(
                sum(1 for v in shown if is_view_row(v)), total,
                filtering=bool(query.strip()), defaults=defaults,
            )

        return self._fuzzy_pick(
            title, entries, label, lambda v: v["name"], footer=footer, modal=True,
            synthetic=typed, count=count, on_pin=on_pin,
        )

    @staticmethod
    def _views_newest_first(views):
        return sorted(views, key=lambda v: v.get("saved_at") or "", reverse=True)

    def _action_save_view(self):
        """The save box: `＋ New view…`, a new name typed into the filter
        line, or an existing view to overwrite. Overwriting (picked, or a
        typed name that exists) asks first. Default views are not listed
        and their names are refused: they are never saved over."""
        views = _views.load_views()
        too_long = f"Not saved: view names are 1 to {_views.MAX_NAME_LEN} characters"
        choice = self._pick_saved_view(
            "Save view", [VIEW_NEW_ENTRY] + self._views_newest_first(views),
            " Type a new name or filter  ↑/↓=move  Enter=save here  Esc=cancel",
            typed=lambda query: view_typed_entry(query, views),
        )
        if choice is None:
            self.flash_msg = "Save cancelled: no view saved"
            return
        if choice.get("locked"):
            self.flash_msg = view_locked_message(choice["name"])
            return
        if choice.get("bad"):
            self.flash_msg = too_long
            return
        if choice.get("typed"):
            existing = None
            name = choice["name"]
        elif choice.get("new"):
            # Ctrl-S opened this box, so here it saves too (elsewhere it
            # stashes the text, which would empty the name without a word).
            raw = self._input_prompt(
                f"New view name (1-{_views.MAX_NAME_LEN} characters, Enter saves)",
                also_submit=(19,),
            )
            if raw is None:
                self.flash_msg = "No name given: view not saved"
                return
            name = _views.clean_name(raw)
            if name is None:
                self.flash_msg = too_long
                return
            taken = _views.default_view_name(name)
            if taken is not None:
                self.flash_msg = view_locked_message(taken)
                return
            existing = _views.find_view(views, name)
        else:
            existing = choice
            name = choice["name"]
        settings = self._current_view_settings()
        if existing is not None:
            ok = self._confirm(f'Overwrite view "{existing["name"]}"?', [
                f"Saved:    {view_saved_when(existing['saved_at'])}",
                f"Replaces: {view_settings_summary(existing['settings'])}",
                f"With:     {view_settings_summary(settings)}",
            ])
            if not ok:
                self.flash_msg = f'View "{existing["name"]}" left as it was'
                return
        try:
            entry = _views.save_view(name, settings)
        except (OSError, ValueError) as e:
            self.flash_msg = f"Could not save view: {e}"
            return
        # Read the file back: the message counts what is on disk now, and a
        # view that did not land there is reported, never assumed saved.
        on_disk = _views.load_views()
        if _views.find_view(on_disk, entry["name"]) is None:
            self.flash_msg = (
                f'Could not save view "{entry["name"]}": '
                f"it is not in {_views.views_path()}"
            )
            return
        self.flash_msg = view_saved_message(
            entry["name"], len(on_disk), replaced=existing is not None
        )

    def _action_load_view(self):
        """The load box: pick a view and apply it at once. The default
        views come first, in their own order, then the saved ones, newest
        first. Pinned views (★, Ctrl-P or right click) are listed ahead of
        both, in pin order."""
        newest = _views.default_views() + self._views_newest_first(
            _views.load_views()
        )
        if not newest:
            self.flash_msg = "No saved views yet (use Save)"
            return
        pinned = _load_pinned_views()

        def ordered():
            rank = {n.casefold(): i for i, n in enumerate(pinned)}
            return sorted(
                newest, key=lambda v: rank.get(v["name"].casefold(), len(rank))
            )

        def toggle_pin(view):
            key = view["name"].casefold()
            kept = [n for n in pinned if n.casefold() != key]
            if len(kept) == len(pinned):
                kept.append(view["name"])
            pinned[:] = kept
            try:
                _save_pinned_views(pinned)
            except OSError:
                pass
            return ordered()

        choice = self._pick_saved_view(
            "Load view", ordered(),
            " Type to filter  ↑/↓=move  Enter=load  ^P=★ pin  Esc=cancel",
            pinned=pinned, on_pin=toggle_pin,
        )
        if choice is None:
            return
        self._apply_view_settings(choice["settings"])
        self.flash_msg = f'Loaded view "{choice["name"]}"'
