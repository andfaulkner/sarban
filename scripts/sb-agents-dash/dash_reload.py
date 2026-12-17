# Part of scripts/sb-agents-dash.py: reload, pending launches, PR link scan, mem map, chain / queue sync, _switch_tab.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashReloadMixin:
    def reload(self, force_devin=False):
        cursor_id = (
            self._cursor_row_id() if getattr(self, "_pending_launches", None)
            else None
        )
        self.last_reload = time.monotonic()
        self.sidecar = _helper.load_sidecar(self.sidecar_path)
        self._sidecar_seen = set(self.sidecar)
        devin_archived = _helper.devin_archived_ids(self.sidecar)
        devin_sessions, devin_pending, devin_ignored = \
            self._devin_sessions(force_devin)
        self.jobs = _helper.read_jobs(self.jobs_dir) + [
            j for j in (
                devin_session_to_job(
                    s, pending=devin_pending, ignored=devin_ignored
                )
                for s in devin_sessions
            )
            if j["_id"] not in devin_archived
        ]
        self.pins = _helper.read_pins(self.jobs_dir)
        self.pin_set = set(self.pins)
        self.groups = _helper.read_groups(self.jobs_dir)
        self._groups_seen = {g["id"]: set(g["jobs"]) for g in self.groups}
        self.queue = _helper.read_queue(self.jobs_dir)
        _helper.ensure_queue_watcher(
            self.jobs_dir, self.sidecar_path,
            getattr(self, "archive_dir", _helper.DEFAULT_ARCHIVE_DIR),
        )
        self.current = self._read_current()
        self.current_set = set(self.current)
        self.active = self._read_active()
        self.active_set = set(self.active)
        self.order = read_order(self.jobs_dir)
        landed_id = None
        if getattr(self, "_pending_launches", None):
            landed_id = self._merge_pending_launches(
                devin_sessions, devin_archived, cursor_id
            )
        self._sync_chain_tiers()
        self._sync_chain_groups()
        self._sync_queue_groups()
        # Unbound call: test fakes bind reload() without the other methods.
        Dashboard._carry_queue_view_state(self)
        held_ids = _helper.held_job_ids(self.queue)
        self.total_jobs = sum(
            1 for j in Dashboard._scoped_jobs(self) if j["_id"] not in held_ids
        )
        self._recompute_pr_links()
        self._chain_pending_names = self._build_chain_pending_names()
        self._rebuild_rows()
        if landed_id:
            self._select_by_id(landed_id)
        self._start_mem_map()
        self._start_pr_link_scan()

    def _cursor_row_id(self):
        rows = getattr(self, "rows", None)
        cursor = getattr(self, "cursor", 0)
        if rows and 0 <= cursor < len(rows):
            return rows[cursor].get("id")
        return None

    def _groups_for_rows(self):
        """self.groups with each pending launch's placeholder listed in the
        group it was launched into, so the row sits under that header from
        the start; never written back."""
        launches = [
            l for l in getattr(self, "_pending_launches", None) or [] if l.get("gid")
        ]
        if not launches:
            return self.groups
        extra = {}
        for l in launches:
            extra.setdefault(l["gid"], []).append(l["job"]["_id"])
        return [
            {**g, "jobs": g["jobs"] + extra[g["id"]]} if g["id"] in extra else g
            for g in self.groups
        ]

    def _pending_jobs(self):
        return [
            launch["job"]
            for launch in getattr(self, "_pending_launches", None) or []
        ]

    def _next_launch_session(self, launch, sessions, archived, taken):
        """Oldest session this launch could have started, so back-to-back
        launches resolve in submission order."""
        floor = int(launch.get("submitted", 0)) - 1
        candidates = [
            s for s in sessions
            if s["id"] not in launch["before"]
            and s["id"] not in archived and s["id"] not in taken
            and not _started_before(s, floor)
        ]
        if not candidates:
            return None
        return min(
            candidates, key=lambda s: str(s.get("last_activity_at") or "")
        )

    def _land_launch(self, launch, sid):
        """Record the launch's category and group for the session it
        became; returns the joined group, if any."""
        self._pending_launches.remove(launch)
        meta = self.sidecar.setdefault(sid, {})
        now = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        meta["opened_at"] = now
        if launch["cat"]:
            meta["category"] = launch["cat"]
        intent = (launch["job"].get("intent") or "").strip()
        if intent:
            meta["launch_intent"] = intent
        save = getattr(self, "_save_sidecar", None)
        if save:
            save()
        if launch["gid"]:
            return self._add_job_to_group(launch["gid"], sid)
        return None

    def _merge_pending_launches(self, sessions, archived, cursor_id):
        """Keep unresolved placeholders in the fresh job list; a launch whose
        session is already listed lands instead. Returns the id to select
        when the cursor was on a placeholder that landed."""
        launches = self._pending_launches
        taken, landed_id = set(), None
        for launch in list(launches):
            session = self._next_launch_session(
                launch, sessions, archived, taken
            )
            if session is None:
                self.jobs.append(launch["job"])
                continue
            taken.add(session["id"])
            self._land_launch(launch, session["id"])
            landed_job = next(
                (j for j in self.jobs if j["_id"] == session["id"]), None
            )
            if landed_job is not None:
                if not landed_job.get("intent") and launch["job"].get("intent"):
                    landed_job["intent"] = launch["job"]["intent"]
                self._seed_activity(landed_job)
            if launch["job"]["_id"] == cursor_id:
                landed_id = session["id"]
        return landed_id

    def _recompute_pr_links(self):
        self.pr_by_url = pr_lookup_by_url(self.prs)
        (self.pr_links_by_job, self.pr_links_by_pr, self.pr_abbrevs,
         self.pr_link_sources) = pr_links_and_abbrevs(
            self.jobs, self.sidecar, self.pr_link_scan, self.prs,
            self.abbrev_overrides,
        )
        self._persist_pr_links()
        self._recompute_jira_links()

    def _recompute_jira_links(self):
        jira = getattr(self, "jira", None)
        issues = jira.cache["issues"].values() if jira else ()
        self.jira_links = _jira.jira_links_map(
            self.jobs, self.sidecar, issues, self.prs,
            name_of=_helper.display_name, branch_of=branch_of_cwd,
        )
        by_job, by_pr = {}, {}
        for key, entry in self.jira_links.items():
            for jid, _ in entry["jobs"]:
                by_job.setdefault(jid, []).append(key)
            for url, _ in entry["prs"]:
                by_pr.setdefault(url, []).append(key)
        self.jira_keys_by_job = {jid: sorted(keys) for jid, keys in by_job.items()}
        self.jira_keys_by_pr = {url: sorted(keys) for url, keys in by_pr.items()}
        self.jira_card_links = jira_card_links_from(
            self.jira_links, self.jobs, self.pr_by_url, self.pr_abbrevs,
            getattr(self, "activity_map", None) or {},
        )

    def _persist_pr_links(self):
        links = resolved_links_for_disk(
            self.pr_links_by_job, self.pr_link_sources
        )
        state = (self.pr_link_scan, links, self.pr_abbrevs)
        if state != self._pr_links_persisted:
            self._pr_links_persisted = state
            disk = _helper.load_pr_links_data()
            save_pr_links_cache(
                self.pr_link_scan, links, self.pr_abbrevs,
                abbrevs_prev=_helper.merge_abbrev_drift(
                    disk["abbrevs_prev"], disk["abbrevs"], self.pr_abbrevs
                ),
            )

    def _start_pr_link_scan(self):
        """Scan job transcripts for PR URLs off-thread; one follow-up pass if jobs changed."""
        thread = self._pr_scan_thread
        if thread is not None and thread.is_alive():
            self._pr_scan_rerun = True
            return
        self._pr_scan_rerun = False
        jobs, cache = list(self.jobs), dict(self.pr_link_scan)

        def work():
            self._pr_scan_result = build_pr_link_scan(jobs, cache)

        self._pr_scan_thread = threading.Thread(target=work, daemon=True)
        self._pr_scan_thread.start()

    def _poll_pr_link_scan(self):
        """Adopt a finished transcript scan. Returns True when it applied."""
        thread = self._pr_scan_thread
        if (self._pr_scan_rerun
                and thread is not None and not thread.is_alive()):
            self._start_pr_link_scan()
        result = self._pr_scan_result
        if result is None:
            return False
        self._pr_scan_result = None
        if result == self.pr_link_scan:
            return False
        self.pr_link_scan = result
        before = self.pr_links_by_job
        self._recompute_pr_links()
        if self.pr_links_by_job != before:
            self._rebuild_keeping_cursor()
        return True

    def _rebuild_keeping_cursor(self):
        keep_id = (
            self.rows[self.cursor]["id"]
            if self.rows and self.cursor < len(self.rows) else None
        )
        self._rebuild_rows()
        if keep_id:
            self._select_by_id(keep_id)

    def _start_mem_map(self):
        """Compute RSS + live activity per job off-thread; one follow-up pass if jobs changed."""
        thread = self._mem_map_thread
        if thread is not None and thread.is_alive():
            self._mem_map_rerun = True
            return
        self._mem_map_rerun = False
        self._last_activity_poll = time.monotonic()
        jobs = list(self.jobs)
        prev_cpu = getattr(self, "_cpu_sample", None)
        if getattr(self, "_ts_cache", None) is None:
            self._ts_cache = {}
        cache = self._ts_cache

        def work():
            mem, activity, cpu_sample = build_live_map(
                jobs, prev_cpu, cache,
                on_states=lambda m, a: setattr(self, "_mem_map_result", (m, a)),
            )
            self._cpu_sample = cpu_sample
            self._mem_map_result = (mem, activity)
            path = getattr(self, "_live_cache_path", None)
            if getattr(cache, "dirty", False) and path:
                _helper.save_live_cache(cache, path)

        self._mem_map_thread = threading.Thread(target=work, daemon=True)
        self._mem_map_thread.start()

    def _await_live_map(self, timeout=None):
        """Block (bounded) for the first activity pass so the first frame already
        shows live states; the state grouping would otherwise re-section once it lands."""
        thread = self._mem_map_thread
        if thread is not None:
            thread.join(FIRST_LIVE_MAP_WAIT_SECS if timeout is None else timeout)
        return self._poll_mem_map()

    def _poll_mem_map(self):
        """Apply a finished mem-map pass. Returns True when it applied."""
        thread = self._mem_map_thread
        if (self._mem_map_rerun
                and thread is not None and not thread.is_alive()):
            self._start_mem_map()
        result = self._mem_map_result
        if result is None:
            return False
        self._mem_map_result = None
        if isinstance(result, tuple):
            mem, activity = result
            if mem == self.mem_map and _activity_view(
                activity
            ) == _activity_view(getattr(self, "activity_map", None)):
                # Nothing to redraw, but a job may have been stuck for long
                # enough now to have its command stopped by the setting.
                return Dashboard._stuck_watch(self, activity)
            self.activity_map = activity
            if hasattr(self, "_recompute_jira_links"):
                self._recompute_jira_links()
        else:
            mem = result
        self.mem_map = mem
        keep_id = (
            self.rows[self.cursor]["id"]
            if self.rows and self.cursor < len(self.rows) else None
        )
        self._rebuild_rows()
        if keep_id:
            self._select_by_id(keep_id)
        if isinstance(result, tuple):
            Dashboard._stuck_watch(self, activity)
        return True

    def _turn_hook_startup(self):
        """Once at start: keep an installed turn hook's script in step with
        this code and drop records of long-gone sessions. Says nothing when
        the hook is not installed: `sb agents-cli turn-hooks status` and
        `why` do."""
        try:
            turns = _helper._turns_module()
            turns.refresh_installed_hook(_helper.config_dir())
            turns.prune_records()
        except Exception:  # noqa: BLE001 - never stop the dashboard starting
            pass

    def _sidekick_startup(self):
        """Once at start: keep installed copies of the sidekick agent and
        rule in step with this code. Does nothing when the sidekick is not
        installed: `sb agents-cli sidekick status` says so."""
        try:
            _helper._sidekick_module().refresh_installed(_helper.config_dir())
        except Exception:  # noqa: BLE001 - never stop the dashboard starting
            pass

    def _apply_state(self, pins=None, current=None, active=None, groups=None):
        """
        Adopt pins/current/active/groups that were just written and rebuild
        the rows from the job list already in memory. Tier and group edits
        never change the job set, so a full reload() - jobs-dir rescan,
        `devin list`, sessions.db, `ps` - is 1-2s of work for nothing.
        """
        if pins is not None:
            self.pins, self.pin_set = list(pins), set(pins)
        if current is not None:
            self.current, self.current_set = list(current), set(current)
        if active is not None:
            self.active, self.active_set = list(active), set(active)
        if groups is not None:
            self.groups = groups
        self._sync_chain_tiers()
        self._sync_chain_groups()
        self._sync_queue_groups()
        self._rebuild_rows()

    def _build_chain_pending_names(self):
        """Build {chain name: {names: [...], metadata: [...]}} for chains
        with files, under both the file's title and the name its step jobs
        cluster under in the table (chain_cluster_name: the category in
        front, a trailing " Chain" dropped). metadata is a list parallel
        to names with {model, effort} per step."""
        try:
            repo_root = _chains.project_root()
            chains = _chains.collect_chains(repo_root, self.jobs)
            result = {}
            for c in chains:
                names = c.get("all_step_names")
                if names:
                    info = {
                        "names": names,
                        "metadata": c.get("step_metadata") or [],
                    }
                    result[c["title"]] = info
                    result[chain_cluster_name(c["title"], c.get("category"))] = info
            return result
        except Exception:
            return {}

    def _sync_chain_tiers(self):
        """
        Keep every step of a chain on one importance tier in the stored
        state: a job that starts into a chain that is already pinned (or
        hoisted with `c`) is pinned/hoisted too. Without this the new step
        would sit on the regular tier, and a later pin toggle on the chain
        would pin it while unpinning its siblings.

        Only the highest-priority pin type found in the chain is propagated
        (active > current > pinned), so chains never end up with members in
        multiple pin lists.

        Runs on every reload, so a step that appears between refreshes is
        picked up as soon as it shows. Write failures are swallowed - the
        in-memory sets are still corrected, so the display is right even
        if the jobs dir is read-only.
        """
        chains = self._chains_by_name()
        if not chains:
            return

        pins, pin_set = list(self.pins), set(self.pins)
        current, current_set = list(self.current), set(self.current)
        active, active_set = list(self.active), set(self.active)
        for ids in chains.values():
            has_active = any(i in active_set for i in ids)
            has_current = not has_active and any(i in current_set for i in ids)
            has_pinned = (not has_active and not has_current
                          and any(i in pin_set for i in ids))
            if has_active:
                for i in ids:
                    if i not in active_set:
                        active.append(i)
                        active_set.add(i)
            elif has_current:
                for i in ids:
                    if i not in current_set:
                        current.append(i)
                        current_set.add(i)
            elif has_pinned:
                for i in ids:
                    if i not in pin_set:
                        pins.append(i)
                        pin_set.add(i)

        if len(pins) != len(self.pins):
            self.pins, self.pin_set = pins, pin_set
            try:
                with open(self.jobs_dir / "pins.json", "w") as f:
                    json.dump(pins, f)
            except OSError:
                pass
        if len(current) != len(self.current):
            self.current, self.current_set = current, current_set
            try:
                self._write_current(current)
            except OSError:
                pass
        if len(active) != len(self.active):
            self.active, self.active_set = active, active_set
            try:
                self._write_active(active)
            except OSError:
                pass

    def _sync_queue_groups(self):
        """A queued step launches into the group its entry names, so keep that
        pointed at the group of the job it waits behind: a chain moved into,
        between or out of groups stays whole when queue-watch starts its later
        steps. Write failures are swallowed; memory is corrected either way."""
        queue = getattr(self, "queue", None)
        if not queue:
            return
        group_of = {}
        for g in self.groups:
            for j in g["jobs"]:
                group_of.setdefault(j, g["id"])
        known = {j["_id"] for j in self.jobs}
        regrouped, changed = _helper.regroup_queue(queue, group_of, known)
        if not changed:
            return
        self.queue = regrouped
        try:
            self.queue = _helper.sync_queue_groups(self.jobs_dir, group_of, known)
        except OSError:
            pass

    def _sync_chain_groups(self):
        """Only whole chains live in groups: a step whose sibling is in a group
        joins that group (the first group holding any step of the chain wins,
        other groups drop the chain). Runs on every reload so a step that starts
        into a grouped chain lands in the group at once. Write failures are
        swallowed; the in-memory list is corrected either way."""
        chains = self._chains_by_name()
        if not chains or not self.groups:
            return
        owner = {}
        for g in self.groups:
            members = set(g["jobs"])
            for cname, ids in chains.items():
                if cname not in owner and members & set(ids):
                    owner[cname] = g["id"]
        chain_of = {i: c for c, ids in chains.items() for i in ids}
        new_groups = []
        for g in self.groups:
            jobs = [
                j for j in g["jobs"]
                if owner.get(chain_of.get(j)) in (None, g["id"])
            ]
            for cname, ids in chains.items():
                if owner.get(cname) == g["id"]:
                    jobs.extend(i for i in ids if i not in jobs)
            new_groups.append({**g, "jobs": jobs})
        new_groups, _ = _helper.prune_empty_groups(new_groups)
        if new_groups == self.groups:
            return
        self.groups = new_groups
        try:
            self.groups = self._save_groups(new_groups)
        except OSError:
            pass

    def _switch_tab(self, name):
        if name == self.tab or name not in TABS:
            return
        self._tooltip_sticky = False
        self._tooltip = None
        self._tab_state[self.tab] = (
            self.cursor, self.scroll, set(self.selected), self.search,
            (self._jira_cursor_key(), self.jira_scroll),
        )
        self.tab = name
        state = self._tab_state.get(name, (0, 0, set(), "", (None, 0)))
        if len(state) == 4:
            state = state + ((None, 0),)
        self.cursor, self.scroll, selected, self.search, jira_state = state
        jira_key, jira_scroll = jira_state
        if not isinstance(jira_key, str):
            jira_key = None
        self.selected = set(selected)
        self.searching = False
        self.rows = []
        if name == TAB_PRS and not self._prs_cache_loaded:
            self._prs_cache_loaded = True
            cached = load_prs_cache()
            if cached:
                self.prs, self.prs_data_at = cached
        if name == TAB_PRS and self.prs_fetched_at is None:
            self._fetch_prs()
        self._rebuild_rows()
        if name == TAB_JIRA and self.jira is not None:
            self._jira_select_key(jira_key)
            self.jira_scroll = jira_scroll
            self._jira_clamp()
            self._jira_shown = True
            self._start_jira_sync()
        if name == TAB_DOCKER:
            self._start_docker_sync()
