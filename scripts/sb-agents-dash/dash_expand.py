# Part of scripts/sb-agents-dash.py: cursor moves, selection, expand / collapse.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashExpandMixin:
    def _layout(self):
        """The table's rows, moved down by the Devin row when the last
        draw() put Devin under the Models row (Jobs tab only). Unmoved, it
        is JOBS_LAYOUT / PLAIN_LAYOUT itself."""
        jobs = getattr(self, "tab", TAB_JOBS) == TAB_JOBS
        base = (JOBS_LAYOUT if jobs and not getattr(self, "zombie_mode", False)
                else PLAIN_LAYOUT)
        extra = getattr(self, "_models_extra", 0) if jobs else 0
        if not extra:
            return base
        return TableLayout(base.header_y + extra, base.sep_y + extra,
                           base.rows_y + extra)

    def _has_view_block(self):
        """True when the view block (sort, group, chips) is drawn."""
        return (getattr(self, "tab", TAB_JOBS) == TAB_JOBS
                and not getattr(self, "zombie_mode", False))

    def _row_y(self, y):
        """Screen row of `y`, a row constant under the Models row
        (MSG_Y, VIEW_TOP_Y, VIEW_Y, TABLE_TOP_Y), after the Devin row's
        shift. Rows at or above the Models row never move."""
        if y <= MODELS_Y or getattr(self, "tab", TAB_JOBS) != TAB_JOBS:
            return y
        return y + getattr(self, "_models_extra", 0)

    def _page_step(self):
        return max(1, self.scr.getmaxyx()[0] - self._layout().rows_y - 2)

    def _cursor_at_top(self):
        return not any(
            r.get("selectable", True) for r in self.rows[:self.cursor]
        )

    def _move_cursor(self, delta):
        nrows = len(self.rows)
        if nrows == 0:
            return
        start = self.cursor
        self.cursor = max(0, min(nrows - 1, self.cursor + delta))
        # Skip non-selectable rows (dividers, the line that closes a block)
        while (
            0 <= self.cursor < nrows
            and not self.rows[self.cursor].get("selectable", True)
        ):
            self.cursor += (1 if delta > 0 else -1)
        if not 0 <= self.cursor < nrows:
            # Nothing selectable that way (the list ends on a closing
            # line): stay on the last selectable row before it.
            self.cursor = max(0, min(nrows - 1, self.cursor))
            back = -1 if delta > 0 else 1
            while (self.cursor != start
                   and not self.rows[self.cursor].get("selectable", True)):
                self.cursor += back
        self._clamp_scroll()

    def _jump_cursor(self, count):
        """
        Move the cursor past `count` jobs (negative counts move up).
        Unlike _move_cursor, which steps a raw row delta, section headers and
        other non-job rows do not eat into the count. Stops on the last job
        when there are fewer than `count` left.
        """
        nrows = len(self.rows)
        if nrows == 0:
            return
        step = 1 if count > 0 else -1
        pos, i, moved = self.cursor, self.cursor, 0
        while moved < abs(count):
            i += step
            if not 0 <= i < nrows:
                break
            r = self.rows[i]
            if r.get("selectable", True) and r.get("kind") != ROW_GROUP_HEADER:
                pos = i
                moved += 1
        self.cursor = pos
        self._clamp_scroll()

    def _toggle_select(self):
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if not row.get("selectable") or row["kind"] in (
            ROW_PR_JOB, ROW_JOB_PR, ROW_GROUP_HEADER
        ):
            return
        rid = row["id"]
        if is_pending_id(rid):
            self.flash_msg = PENDING_ROW_MSG
            return
        if rid in self.selected:
            self.selected.discard(rid)
        else:
            self.selected.add(rid)
        self._move_cursor(1)

    def _chains_by_name(self):
        """chain name -> step ids in step order, over every loaded job (ignores
        the grouping and the filter)."""
        chains = {}
        for j in self.jobs:
            m = _helper.match_chain(j.get("name", ""))
            if m:
                chains.setdefault(m.group(1).strip(), []).append((int(m.group(2)), j["_id"]))
        return {c: [i for _, i in sorted(steps)] for c, steps in chains.items()}

    def _known_chain_names(self):
        """Every key the expanded-chains set may hold: the chain names in
        the current job list (ignores the filter) and the row ids of the
        chains queued as queue steps (queue_chain_key)."""
        return set(self._chains_by_name()) | queue_chain_keys(
            getattr(self, "queue", None)
        )

    def _persist_view_mode(self):
        """Write sort/group mode to the prefs file so they survive the
        exit-and-relaunch that opening a job does."""
        try:
            _save_view_mode(SORT_MODES[self.sort_idx], GROUP_MODES[self.group_idx])
        except OSError:
            pass

    def _persist_expanded(self):
        """Write the expanded-chain set to the prefs file so the accordion
        state survives quitting and reopening `./sb agents`.

        Names for chains that no longer exist are dropped so the file
        doesn't grow forever; anything the current job list doesn't know
        about yet is kept, in case the chain is just not loaded.
        """
        known = self._known_chain_names()
        self.expanded_chains &= known
        try:
            _save_expanded_chains(self.expanded_chains)
        except OSError:
            pass

    def _persist_expanded_groups(self):
        """Write the expanded job-group set to the prefs file, dropping ids
        of groups that no longer exist."""
        self.expanded_groups &= {g["id"] for g in self.groups}
        try:
            _save_expanded_groups(self.expanded_groups)
        except OSError:
            pass

    def _persist_collapsed_pr_groups(self):
        """Write the collapsed PR-group urls to the prefs file, dropping
        urls no job links to any more (skipped while no links are known yet,
        so a not-yet-finished scan cannot wipe the pref)."""
        live = {u for urls in self.pr_links_by_job.values() for u in urls}
        if live:
            self.collapsed_pr_groups = self.collapsed_pr_groups & live
        try:
            _save_collapsed_pr_groups(self.collapsed_pr_groups)
        except OSError:
            pass

    def _persist_collapsed_sections(self):
        """Write the collapsed section ids to the prefs file, dropping days
        and categories no job has any more. `state:` ids are kept: the state
        vocabulary is fixed and a folded state should stay folded while it is
        momentarily empty."""
        live_days = {
            _helper.format_day(j.get("createdAt", "")) or NO_DATE_SECTION
            for j in self.jobs
        }
        live_cats = {
            _helper.job_category(j, self.sidecar.get(j["_id"], {}))
            or "(uncategorized)"
            for j in self.jobs
        }
        keep = set(self.collapsed_sections)
        for sid in self.collapsed_sections:
            mode, _, name = sid.partition(":")
            if mode == "date" and live_days and name not in live_days:
                keep.discard(sid)
            elif mode == "category" and live_cats and name not in live_cats:
                keep.discard(sid)
        self.collapsed_sections = frozenset(keep)
        try:
            _save_collapsed_sections(self.collapsed_sections)
        except OSError:
            pass

    @staticmethod
    def _pr_group_url(gid):
        """The PR url behind a `pr:` pseudo-group id, else None."""
        if gid.startswith(PR_GROUP_PREFIX):
            return gid[len(PR_GROUP_PREFIX):]
        return None

    @staticmethod
    def _section_group_id(gid):
        """gid itself when it is a category/date/state section pseudo-group
        id, else None."""
        mode, sep, _ = gid.partition(":")
        return gid if sep and mode in SECTION_GROUP_MODES else None

    def _group_expanded(self, gid):
        url = self._pr_group_url(gid)
        if url is not None:
            return url not in self.collapsed_pr_groups
        if self._section_group_id(gid) is not None:
            return gid not in self.collapsed_sections
        return gid in self.expanded_groups

    def _set_groups_expanded(self, gids, on):
        """Expand (on) or collapse every group id in gids and persist;
        `pr:` / section pseudo-groups and real job groups each go to their
        own pref."""
        urls = {u for u in map(self._pr_group_url, gids) if u is not None}
        sections = {
            s for s in map(self._section_group_id, gids) if s is not None
        }
        plain = {
            g for g in gids
            if self._pr_group_url(g) is None and self._section_group_id(g) is None
        }
        if sections:
            self.collapsed_sections = (
                self.collapsed_sections - sections if on
                else self.collapsed_sections | sections
            )
            self._persist_collapsed_sections()
        if urls:
            self.collapsed_pr_groups = (
                self.collapsed_pr_groups - urls if on
                else self.collapsed_pr_groups | urls
            )
            self._persist_collapsed_pr_groups()
        if plain:
            self.expanded_groups = (
                self.expanded_groups | plain if on
                else self.expanded_groups - plain
            )
            self._persist_expanded_groups()

    def _toggle_group(self, gid):
        self._set_groups_expanded({gid}, not self._group_expanded(gid))
        self._rebuild_rows()

    def _toggle_expand(self):
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_GROUP_HEADER:
            if row.get("collapsible"):
                self._toggle_group(row["group_id"])
            return
        if row["kind"] == ROW_JOBGROUP_HEADER:
            self._toggle_group(row["group_id"])
            return
        if row["kind"] == ROW_QUEUE_HEADER:
            self._toggle_queue(row["parent_id"])
            return
        if row["kind"] in JOB_ROW_KINDS:
            self._toggle_job_prs(row)
            return
        if row["kind"] == ROW_JOB_PR:
            self._set_job_prs_expanded(row["job_id"], False)
            return
        if row["kind"] == ROW_QUEUED and row.get("chain_header"):
            cname = row["id"]       # a queued chain folds by its row id
        elif row["kind"] == ROW_CHAIN_HEADER:
            cname = row["name"]
        else:
            return
        if cname in self.expanded_chains:
            self.expanded_chains.discard(cname)
        else:
            self.expanded_chains.add(cname)
        self._persist_expanded()
        self._rebuild_rows()

    def _collapse_chain(self, cname):
        """Collapse chain `cname` if expanded (no-op if already collapsed),
        then move the cursor to its header row. `cname` is a chain's name
        or, for a chain queued as a queue step, its row id."""
        if cname not in self.expanded_chains:
            return
        self.expanded_chains.discard(cname)
        self._persist_expanded()
        self._rebuild_rows()
        for i, r in enumerate(self.rows):
            if ((r["kind"] == ROW_CHAIN_HEADER and r["name"] == cname)
                    or (r.get("chain_header") and r["id"] == cname)):
                self.cursor = i
                break
        self._clamp_scroll()

    def _toggle_queue(self, parent_id):
        if parent_id in self.collapsed_queues:
            self.collapsed_queues.discard(parent_id)
        else:
            self.collapsed_queues.add(parent_id)
        self._persist_collapsed_queues()
        self._rebuild_rows()

    def _collapse_queue(self, parent_id):
        if parent_id not in self.collapsed_queues:
            self.collapsed_queues.add(parent_id)
            self._persist_collapsed_queues()
            self._rebuild_rows()
            for i, r in enumerate(self.rows):
                if r["kind"] == ROW_QUEUE_HEADER and r.get("parent_id") == parent_id:
                    self.cursor = i
                    break
            self._clamp_scroll()

    def _persist_collapsed_queues(self):
        try:
            _save_collapsed_queues(self.collapsed_queues)
        except OSError:
            pass

    def _collapse_chain_at_cursor(self):
        """←: collapse an expanded chain (never expands one). On a chain
        step, collapses its parent chain and jumps the cursor to the
        header row."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row.get("queue_chain"):
            # A step of a queued chain: ← folds that chain, onto its header.
            self._collapse_chain(queue_chain_key(row["queue_chain"]))
        elif (row["kind"] == ROW_QUEUED and row.get("chain_header")
                and row.get("expanded")):
            self._collapse_chain(row["id"])
        elif row["kind"] == ROW_QUEUED:
            parent_id = row["after_primary"]
            # Jump to queue header if it exists
            for i, r in enumerate(self.rows):
                if r["kind"] == ROW_QUEUE_HEADER and r.get("parent_id") == parent_id:
                    self._collapse_queue(parent_id)
                    return
            self._select_by_id(parent_id)
        elif row["kind"] == ROW_QUEUE_HEADER:
            if row.get("expanded"):
                self._collapse_queue(row["parent_id"])
            else:
                self._select_by_id(row["parent_id"])
        elif row["kind"] == ROW_JOB_PR:
            self._set_job_prs_expanded(row["job_id"], False)
        elif row["kind"] in JOB_ROW_KINDS and row.get("prs_expanded"):
            self._set_job_prs_expanded(row["id"], False)
        elif row["kind"] in JOB_ROW_KINDS and self.cursor > 0 and self.rows[self.cursor - 1]["kind"] == ROW_QUEUE_HEADER:
            self._collapse_queue(self.rows[self.cursor - 1]["parent_id"])
        elif row["kind"] == ROW_GROUP_HEADER:
            if row.get("collapsible"):
                self._collapse_section(row["group_id"])
        elif row["kind"] == ROW_CHAIN_HEADER:
            if row["name"] in self.expanded_chains:
                self._collapse_chain(row["name"])
            elif row.get("nested_under"):
                # A chain nested under the job that launched it: ← climbs
                # to that job, like a member climbing to its group header.
                self._select_by_id(row["nested_under"])
            elif row.get("indent"):
                gid = self._group_id_at_cursor()
                if gid:
                    self._collapse_group(gid)
            else:
                self._collapse_enclosing_section()
        elif row["kind"] == ROW_CHAIN_STEP:
            for i in range(self.cursor - 1, -1, -1):
                if self.rows[i]["kind"] == ROW_CHAIN_HEADER:
                    self._collapse_chain(self.rows[i]["name"])
                    break
        elif row["kind"] == ROW_JOBGROUP_HEADER:
            if self._group_expanded(row["group_id"]):
                self._collapse_group(row["group_id"])
            elif row.get("indent"):
                self._collapse_group(self._enclosing_group_id(self.cursor))
            else:
                self._collapse_enclosing_section()
        elif row["kind"] == ROW_JOBGROUP_MEMBER:
            gid = self._group_id_at_cursor()
            if gid:
                self._collapse_group(gid)
        elif row["kind"] == ROW_JOB and not row.get("indent"):
            self._collapse_enclosing_section()

    def _collapse_enclosing_section(self):
        gid = self._section_id_at_cursor()
        if gid:
            self._collapse_section(gid)

    def _collapse_section(self, gid):
        """Collapse category/date/state section `gid` if expanded, then land
        on its header."""
        if not self._group_expanded(gid):
            return
        self._set_groups_expanded({gid}, False)
        self._rebuild_rows()
        for i, r in enumerate(self.rows):
            if r["kind"] == ROW_GROUP_HEADER and r.get("group_id") == gid:
                self.cursor = i
                break
        self._clamp_scroll()

    def _collapse_group(self, gid):
        """Collapse job group `gid` if expanded, then land on its header."""
        if not gid or not self._group_expanded(gid):
            return
        self._set_groups_expanded({gid}, False)
        self._rebuild_rows()
        for i, r in enumerate(self.rows):
            if r["kind"] == ROW_JOBGROUP_HEADER and r["group_id"] == gid:
                self.cursor = i
                break
        self._clamp_scroll()

    def _action_expand_all(self):
        """E: expand every visible chain and job group, or collapse them
        all if every one is already expanded (one key toggles both ways)."""
        chain_names = {
            row["name"] for row in self.rows
            if row["kind"] == ROW_CHAIN_HEADER
        } | {
            row["id"] for row in self.rows if row.get("chain_header")
        }
        group_ids = {
            row["group_id"] for row in self.rows
            if row["kind"] == ROW_JOBGROUP_HEADER
            or (row["kind"] == ROW_GROUP_HEADER and row.get("collapsible"))
        }
        if not chain_names and not group_ids:
            self.flash_msg = "No chains or groups to expand"
            return
        total = len(chain_names) + len(group_ids)
        if (chain_names <= self.expanded_chains
                and all(self._group_expanded(g) for g in group_ids)):
            self.expanded_chains -= chain_names
            self._set_groups_expanded(group_ids, False)
            self.flash_msg = f"Collapsed {total} chain(s)/group(s)"
        else:
            self.expanded_chains |= chain_names
            self._set_groups_expanded(group_ids, True)
            self.flash_msg = f"Expanded {total} chain(s)/group(s)"
        self._persist_expanded()
        self._rebuild_rows()
