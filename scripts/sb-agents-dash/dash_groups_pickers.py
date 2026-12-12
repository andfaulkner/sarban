# Part of scripts/sb-agents-dash.py: group helpers, _pick_group, _fuzzy_pick, new / nest group.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashGroupsPickersMixin:
    def _group_id_at_cursor(self):
        """Group id when the cursor is on a group header or anywhere in its
        indented block (members, a chain nested in it, that chain's steps);
        the innermost group for rows inside a subgroup."""
        if not self.rows or not 0 <= self.cursor < len(self.rows):
            return None
        at = self.rows[self.cursor]
        if at.get("kind") == ROW_JOBGROUP_HEADER:
            return at["group_id"]
        want = at.get("indent") or 0
        for i in range(self.cursor - 1, -1, -1):
            if want == 0:
                return None
            row = self.rows[i]
            indent = row.get("indent") or 0
            if indent >= want:
                continue
            if row.get("kind") == ROW_JOBGROUP_HEADER:
                return row["group_id"]
            want = indent
        return None

    def _enclosing_group_id(self, index):
        """Group id of the nearest header above row `index` with a smaller indent."""
        indent = self.rows[index].get("indent") or 0
        for i in range(index - 1, -1, -1):
            row = self.rows[i]
            if (
                row.get("kind") == ROW_JOBGROUP_HEADER
                and (row.get("indent") or 0) < indent
            ):
                return row["group_id"]
        return None

    def _section_id_at_cursor(self):
        """Group id of the collapsible section header at or above the cursor."""
        if not self.rows or not 0 <= self.cursor < len(self.rows):
            return None
        for i in range(self.cursor, -1, -1):
            row = self.rows[i]
            if row.get("kind") == ROW_GROUP_HEADER:
                return row["group_id"] if row.get("collapsible") else None
        return None

    def _add_job_to_group(self, gid, job_id):
        """Append job_id to group gid and expand it. Returns the group, or
        None when the group is gone or groups.json could not be written."""
        group = next((g for g in self.groups if g["id"] == gid), None)
        if group is None:
            return None
        updated = group
        if job_id not in group["jobs"]:
            updated = {**group, "jobs": group["jobs"] + [job_id]}
        new_groups = [updated if g["id"] == gid else g for g in self.groups]
        try:
            new_groups = self._save_groups(new_groups)
        except OSError as exc:
            self.flash_msg = f"Could not write groups.json: {exc}"
            return None
        self.groups = new_groups
        self._expand_group(gid)
        return updated

    def _scoped_group_ids(self):
        """Group ids that contain at least one job visible in the current
        scope, plus any jobless parent group of an in-scope group. When
        showing all projects every group qualifies."""
        if self._all_projects():
            return None
        scoped = {j["_id"] for j in self._scoped_jobs()}
        ids = {g["id"] for g in self.groups if scoped & set(g["jobs"])}
        for g in self.groups:
            if g["id"] in ids and g.get("parent"):
                ids.add(g["parent"])
        return ids

    def _expand_group(self, gid):
        group = next((g for g in self.groups if g["id"] == gid), None)
        parent = group.get("parent") if group else None
        self.expanded_groups = self.expanded_groups | {gid} | ({parent} if parent else set())
        self._persist_expanded_groups()

    def _selected_job_ids(self, queued_roots=False):
        """Action ids (whole chains) minus chain/group header pseudo-ids. With
        queued_roots a queued row stands for the job its chain waits behind, so
        G / Ctrl-G on a queued step moves the whole chain."""
        ids = []
        for i in self._resolve_ids(self._get_action_ids()):
            if queued_roots:
                i = self._queued_root_id(i)
            if i is None or i.startswith(_helper.QUEUE_PREFIX):
                continue
            ids.extend(self._chain_ids_for_step(i))
        return [
            i for i in dict.fromkeys(ids)
            if not i.startswith(("chain:", "group:", "jobgroup:", PENDING_PREFIX))
        ]

    def _ordered_ids(self, ids):
        """ids in on-screen row order; ids without a visible row trail in
        their given order."""
        pos = {}
        for i, r in enumerate(self.rows):
            pos.setdefault(r["id"], i)
        ids = list(dict.fromkeys(ids))
        visible = sorted((i for i in ids if i in pos), key=pos.__getitem__)
        return visible + [i for i in ids if i not in pos]

    @_undoable
    def _action_add_to_group(self):
        """Ctrl-G: add the selected jobs (or the one under the cursor) to
        an existing group chosen from a fuzzy picker, put them in a new
        group (the picker's last row, name prefilled with the filter
        text), or remove them from their current group(s). With no
        groups to offer at all it goes straight to the new-group name
        prompt."""
        row = self._group_under_cursor()
        if row:
            return self._action_nest_group(row)
        ids = self._selected_job_ids(queued_roots=True)
        if not ids:
            self.flash_msg = "No jobs selected"
            return
        ids = self._ordered_ids(ids)
        idset = set(ids)
        source_gids = {
            g["id"] for g in self.groups if idset & set(g["jobs"])
        }
        in_scope = self._scoped_group_ids()
        candidates = [
            g for g in self.groups
            if not (g["jobs"] and set(g["jobs"]) <= idset)
            and (in_scope is None or g["id"] in in_scope or g["id"] in source_gids)
        ]
        if not candidates and not source_gids:
            self._new_group_from_prompt(ids)
            return
        n = len(ids)
        plural = "s" if n != 1 else ""
        by_id = {j["_id"]: j.get("name") or j["_id"] for j in self.jobs}
        chain_at = {}
        for cname, step_ids in self._chains_by_name().items():
            if set(step_ids) <= idset:
                for i in step_ids:
                    chain_at[i] = (cname, step_ids)
        names = []
        listed = set()
        for i in ids:
            if i not in chain_at:
                names.append(by_id.get(i, i))
            elif chain_at[i][0] not in listed:
                cname, step_ids = chain_at[i]
                listed.add(cname)
                names.append(f"⛓ {cname} ({len(step_ids)} steps)")
        chain_n = self._chain_label_for_ids(ids)
        what = f"chain ({chain_n} steps)" if chain_n else f"{n} job{plural}"
        choice = self._pick_group(
            f"Add {n} job{plural} to group", candidates,
            allow_remove=bool(source_gids),
            names=names,
            allow_new=True,
        )
        if choice is None:
            return
        if isinstance(choice, tuple) and choice[0] == "new":
            self._new_group_from_prompt(ids, initial=choice[1])
            return

        new_groups = []
        for g in self.groups:
            remaining = [j for j in g["jobs"] if j not in idset]
            if isinstance(choice, dict) and g["id"] == choice["id"]:
                remaining = remaining + ids
            new_groups.append({**g, "jobs": remaining})
        new_groups, dropped = _helper.prune_empty_groups(new_groups)
        dropped = set(dropped)
        try:
            new_groups = self._save_groups(new_groups)
        except OSError as exc:
            self.flash_msg = f"Could not write groups.json: {exc}"
            return

        self.groups = new_groups
        self.expanded_groups = self.expanded_groups - dropped
        if isinstance(choice, dict):
            self.expanded_groups = self.expanded_groups | {choice["id"]}
        self._persist_expanded_groups()
        self.selected.clear()
        self._apply_state()
        if isinstance(choice, dict):
            self._select_by_id(f"jobgroup:{choice['id']}")
            self.flash_msg = f"Added {what} to {choice['name']!r}"
        else:
            self._select_by_id(ids[0])
            self.flash_msg = (
                f"Removed {what} from {len(source_gids)} group(s)"
            )

    @staticmethod
    def _picker_name_block(names, w, max_lines=8):
        """Screen lines listing `names` (wrapped), capped at `max_lines`
        with a trailing "… and N more" when some names are dropped."""
        blocks = []
        for name in names:
            chunks = wrap_cells(name, max(1, w - 4))
            blocks.append(
                ["  • " + chunks[0]] + ["    " + c for c in chunks[1:]]
            )
        if sum(len(b) for b in blocks) <= max_lines:
            return [line for b in blocks for line in b]
        lines = []
        shown = 0
        for b in blocks:
            if len(lines) + len(b) > max_lines - 1:
                break
            lines.extend(b)
            shown += 1
        lines.append(f"  … and {len(blocks) - shown} more")
        return lines

    def _pick_group(self, title, groups, allow_remove=False, names=(),
                    allow_new=False, remove_label=" ✕ Remove from current group ",
                    members_key="jobs", unit="job"):
        """Full-screen fuzzy picker over `groups`. Returns a group dict,
        "remove" (when allow_remove and the ✕ row is chosen),
        ("new", query) (when allow_new and the + row is chosen; `query`
        is the filter text at that moment) or None. The ✕ row is always
        first and the + row always last; neither is filtered out.
        `names` are listed under the title (the jobs being added)."""
        query = ""
        cursor = 0

        def build(matches):
            return (
                (["remove"] if allow_remove else [])
                + matches
                + (["new"] if allow_new else [])
            )

        while True:
            matches = filter_sort_groups(
                groups, query, self.group_picker_sort, self._group_label
            )
            entries = build(matches)
            cursor = max(0, min(cursor, len(entries) - 1))
            sort_mode = self.group_picker_sort
            other = GROUP_PICKER_SORTS[
                (GROUP_PICKER_SORTS.index(sort_mode) + 1)
                % len(GROUP_PICKER_SORTS)
            ]

            h, w, put = self._menu_frame()
            put(0, 0, f" {title}", curses.A_BOLD)
            name_lines = self._picker_name_block(names, w) if names else []
            k = len(name_lines)
            for i, line in enumerate(name_lines):
                put(
                    1 + i, 0, line, curses.color_pair(C_DIM) | curses.A_DIM
                )
            put(1 + k, 0, "─" * min(w, 60), curses.A_DIM)
            bar = f" > {query}"
            put(2 + k, 0, bar, curses.color_pair(C_GREEN))
            put(
                2 + k, display_width(bar),
                f"  {len(matches)} match(es)",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            put(
                3 + k, 0, f" sort: {sort_mode}  (Tab switches to {other})",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            name_w = min(40, max(
                (len(self._group_label(g)) for g in matches), default=0
            ))
            avail = max(1, h - 6 - k)
            scroll = max(0, cursor - avail + 1)
            for row_i, entry in enumerate(entries[scroll:scroll + avail]):
                if entry == "remove":
                    label = remove_label
                elif entry == "new":
                    label = " + New group… "
                else:
                    gname = self._group_label(entry)
                    if len(gname) > name_w:
                        gname = gname[:max(0, name_w - 1)] + "…"
                    count = len(entry[members_key])
                    label = (
                        f" {gname:<{name_w}} {count} {unit}"
                        f"{'s' if count != 1 else ''}  "
                        f"{_helper.format_date(entry.get('created', ''))}"
                    )
                attr = curses.A_REVERSE if scroll + row_i == cursor else 0
                put(5 + k + row_i, 0, label, attr)
            put(
                h - 1, 0,
                " Type to filter  ↑/↓=move  Tab=sort  Enter=pick  Esc=cancel",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()

            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return None
                if seq == _PASTE_SEQ:
                    self._paste_buf = None
                    continue
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    continue
                ch = decoded
            if (nav := menu_nav(ch, cursor, len(entries), avail)) is not None:
                cursor = nav
            elif ch == 9:
                current = (
                    entries[cursor] if entries and cursor < len(entries)
                    else None
                )
                self.group_picker_sort = other
                matches = filter_sort_groups(
                    groups, query, other, self._group_label
                )
                entries = build(matches)
                cursor = 0
                if current is not None:
                    for i, e in enumerate(entries):
                        if e is current or (
                            isinstance(e, dict) and isinstance(current, dict)
                            and e["id"] == current["id"]
                        ):
                            cursor = i
                            break
            elif ch in (10, curses.KEY_ENTER):
                if not entries:
                    return None
                entry = entries[cursor]
                if entry == "new":
                    return ("new", query)
                return entry
            elif ch in (127, 8, curses.KEY_BACKSPACE):
                query = query[:-1]
                cursor = 0
            elif ch == 21:
                query = ""
                cursor = 0
            elif 32 <= ch <= 126:
                query += chr(ch)
                cursor = 0

    PICK_FETCH_DEBOUNCE_SECS = 0.3
    _pick_fetch_thread = None

    def _fuzzy_pick(self, title, items, label, haystack, empty_hint="",
                    synthetic=None, fetch=None, ident=None, footer=None,
                    rank=False, sort_modes=(), sort_mode=None, sorter=None,
                    on_sort=None, modal=None, count=None, on_pin=None,
                    start=None):
        """Fuzzy picker: a centred box over the live dashboard (full
        screen when `modal` is False). `synthetic(query)` may return an extra
        entry shown first (one of `items` is moved there, not shown twice).
        `count(entries, query)` gives the text beside the filter line in
        place of "N match(es)", for a list whose rows are not all matches.
        `fetch(query)` (debounced, one in flight) appends
        remote rows after the fuzzy matches; `ident` dedupes them. `label`
        returns text or a list of (text, attr) segments. With `sort_modes`,
        Tab cycles them: `sorter(items, mode)` sets the base order and
        `on_sort(mode)` is told the new mode. With `on_pin`, Ctrl-P or a
        right click calls `on_pin(entry)`, which returns the reordered
        `items`; the cursor stays on that entry. `start` is the entry the
        cursor opens on (the first when None). Returns the chosen entry, or
        None on Esc."""
        if modal is None:
            modal = self.MODAL_MENUS
        query = ""
        cursor = 0
        relocate = start
        fetch_query_at = time.monotonic()
        fetched, fetched_for = [], None
        slot = {}
        self._pick_fetch_thread = None
        while True:
            if fetch is not None:
                thread = self._pick_fetch_thread
                if thread is not None and thread.is_alive():
                    pass
                else:
                    if "result" in slot:
                        fetched, fetched_for = slot.pop("result")
                    if not query:
                        fetched, fetched_for = [], None
                    elif (
                        query != fetched_for
                        and time.monotonic() - fetch_query_at >= self.PICK_FETCH_DEBOUNCE_SECS
                    ):
                        def run(q=query):
                            try:
                                rows = list(fetch(q) or [])
                            except Exception:
                                rows = []
                            slot["result"] = (rows, q)

                        self._pick_fetch_thread = threading.Thread(target=run, daemon=True)
                        self._pick_fetch_thread.start()
            extra = synthetic(query) if synthetic else None
            ordered = sorter(items, sort_mode) if sorter else items
            matches = [i for i in ordered if fuzzy_match(query, haystack(i))]
            if rank and query:
                matches = sorted(
                    matches, key=lambda i: fuzzy_rank(query, haystack(i))
                )
            seen = {ident(m) for m in matches} if ident else set()
            remote = [f for f in fetched if ident is None or ident(f) not in seen]
            if extra is not None:
                matches = [m for m in matches if m is not extra]
            entries = ([extra] if extra else []) + matches + remote
            cursor = max(0, min(cursor, len(entries) - 1))
            if relocate is not None:
                for i, e in enumerate(entries):
                    if e is relocate:
                        cursor = i
                        break
                relocate = None
            if sort_modes:
                next_sort = sort_modes[
                    (sort_modes.index(sort_mode) + 1) % len(sort_modes)
                ]

            if modal:
                self._paint_backdrop()
                h, w = self.scr.getmaxyx()
                cw = max(20, min(w - 4, 76))
                # Chrome is 7 rows (borders, title, rule, query, blank, footer
                # gap); `avail` below is ch_rows - 7, so every entry fits.
                ch_rows = min(h - 2, len(entries) + 7 + (1 if sort_modes else 0))
                ch_rows = max(8, ch_rows)
                ox, oy = max(0, (w - cw) // 2), max(0, (h - ch_rows) // 2)
                blank = " " * cw
                for yy in range(ch_rows):
                    self._safe_addstr(oy + yy, ox, blank)
                edge = curses.A_DIM
                self._safe_addstr(oy, ox, "┌" + "─" * (cw - 2) + "┐", edge)
                self._safe_addstr(oy + ch_rows - 1, ox, "└" + "─" * (cw - 2) + "┘", edge)
                for yy in range(1, ch_rows - 1):
                    self._safe_addstr(oy + yy, ox, "│", edge)
                    self._safe_addstr(oy + yy, ox + cw - 1, "│", edge)
                inner = cw - 2
                top, foot = oy + 1, oy + ch_rows - 2
                self._modal_box = (oy, ox, ch_rows, cw)

                def put(yy, xx, text, attr=0):
                    self._safe_addstr(
                        top + yy, ox + 1 + xx, fit_cells(text, max(0, inner - xx)), attr
                    )
            else:
                self.scr.erase()
                h, w = self.scr.getmaxyx()
                cw, inner, top, ox = w, w, 0, 0
                foot = h - 1
                self._modal_box = None

                def put(yy, xx, text, attr=0):
                    self._safe_addstr(yy, xx, text, attr)

            put(0, 0, f" {title}", curses.A_BOLD)
            put(1, 0, "─" * min(inner, 60), curses.A_DIM)
            bar = f" > {query}"
            put(2, 0, bar, curses.color_pair(C_GREEN))
            counted = count(entries, query) if count else f"{len(entries)} match(es)"
            put(
                2, display_width(bar), f"  {counted}",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            if sort_modes:
                put(
                    3, 0, f" sort: {sort_mode}  (Tab switches to {next_sort})",
                    curses.color_pair(C_DIM) | curses.A_DIM,
                )
            avail = max(1, foot - top - 4)
            scroll = max(0, cursor - avail + 1)
            for row_i, entry in enumerate(entries[scroll:scroll + avail]):
                is_cur = scroll + row_i == cursor
                rendered = label(entry)
                if isinstance(rendered, str):
                    put(4 + row_i, 0, f" {rendered}", curses.A_REVERSE if is_cur else 0)
                    continue
                x = 1
                if is_cur:
                    put(4 + row_i, 0, " " * max(0, inner - 1), curses.A_REVERSE)
                for text, attr in rendered:
                    put(4 + row_i, x, text, attr | (curses.A_REVERSE if is_cur else 0))
                    x += display_width(text)
            self._pick_list_y = top + 4
            self._pick_avail = avail
            self._pick_scroll = scroll
            if not entries and empty_hint and not items:
                put(4, 0, f" {empty_hint}", curses.A_DIM)
            self._safe_addstr(
                foot, ox + (1 if modal else 0),
                fit_cells(
                    footer or " Type to filter  ↑/↓=move  Enter=toggle link  Esc=cancel",
                    inner,
                ),
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()

            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return None
                if seq == _PASTE_SEQ:
                    pasted = (self._paste_buf or "").strip().splitlines()
                    query += pasted[0].strip() if pasted else ""
                    self._paste_buf = None
                    cursor = 0
                    fetch_query_at = time.monotonic()
                    continue
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    continue
                ch = decoded
            if ch == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, bst = curses.getmouse()
                except curses.error:
                    continue
                if bst & curses.BUTTON4_PRESSED:
                    cursor = max(cursor - 3, 0)
                elif self._is_wheel_down(bst):
                    cursor = min(cursor + 3, max(0, len(entries) - 1))
                elif modal and bst & (
                    curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
                    | curses.BUTTON1_DOUBLE_CLICKED | curses.BUTTON3_CLICKED
                    | curses.BUTTON3_PRESSED
                ):
                    by, bx, bh, bw_ = self._modal_box
                    if not (by <= my < by + bh and bx <= mx < bx + bw_):
                        return None
                    idx = self._pick_scroll + my - self._pick_list_y
                    on_row = (
                        my >= self._pick_list_y
                        and idx < min(len(entries), self._pick_scroll + self._pick_avail)
                    )
                    if on_row and bst & (
                        curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
                        | curses.BUTTON1_DOUBLE_CLICKED
                    ):
                        return entries[idx]
                    if on_row and on_pin and bst & (
                        curses.BUTTON3_CLICKED | curses.BUTTON3_PRESSED
                    ):
                        relocate = entries[idx]
                        items = on_pin(relocate)
                continue
            if ch == curses.KEY_DOWN:
                cursor = min(cursor + 1, len(entries) - 1)
            elif ch == curses.KEY_UP:
                cursor = max(cursor - 1, 0)
            elif ch in (curses.KEY_SF, 4):  # Shift+↓ / Ctrl-D
                cursor = min(cursor + 10, len(entries) - 1)
            elif ch in (curses.KEY_SR, 21):  # Shift+↑ / Ctrl-U
                cursor = max(cursor - 10, 0)
            elif ch == curses.KEY_NPAGE:
                cursor = min(cursor + avail, len(entries) - 1)
            elif ch == curses.KEY_PPAGE:
                cursor = max(cursor - avail, 0)
            elif ch == curses.KEY_HOME:
                cursor = 0
            elif ch == curses.KEY_END:
                cursor = max(0, len(entries) - 1)
            elif ch == 16 and on_pin and entries:  # Ctrl-P
                relocate = entries[cursor]
                items = on_pin(relocate)
            elif ch == 9 and sort_modes:
                relocate = entries[cursor] if entries else None
                sort_mode = next_sort
                if on_sort:
                    on_sort(sort_mode)
            elif ch in (10, curses.KEY_ENTER):
                return entries[cursor] if entries else None
            elif ch in (127, 8, curses.KEY_BACKSPACE):
                query = query[:-1]
                cursor = 0
                fetch_query_at = time.monotonic()
            elif ch == 21:
                query = ""
                cursor = 0
                fetch_query_at = time.monotonic()
            elif 32 <= ch <= 126:
                query += chr(ch)
                cursor = 0
                fetch_query_at = time.monotonic()

    def _pick_pr(self, title, candidates, linked_urls, suggested_urls=()):
        """Pick a PR (or paste a PR URL). Returns its canonical URL or None.
        ✓ = linked, ? = suggested via a shared Jira key."""
        def synthetic(query):
            m = PR_URL_RE.search(query)
            if not m:
                return None
            return {"url": canonical_pr_url(*m.groups()), "synthetic": True}

        def label(p):
            if p.get("synthetic"):
                return f"+ Link {p['url']}"
            mark = (
                "✓" if p["url"] in linked_urls
                else "?" if p["url"] in suggested_urls else " "
            )
            return f"{mark} {p['repo_short']}#{p['number']:<6} {p['title'][:60]}"

        def haystack(p):
            return f"{p['repo_short']}#{p['number']} {p['title']} {p.get('author', '')}"

        choice = self._fuzzy_pick(
            title, candidates, label, haystack,
            empty_hint="No PRs loaded — press 2 to open the PRs tab, "
                       "or paste a PR URL",
            synthetic=synthetic,
        )
        return choice["url"] if choice else None

    def _pick_job(self, title, candidates, linked_ids):
        """Pick a job from enriched `candidates`. Returns its id or None."""
        def label(e):
            mark = "✓" if e["id"] in linked_ids else " "
            glyph = "⛅" if e.get("backend") == "devin" else "  "
            return f"{mark} {e['state']:8s} {glyph} {e['id'][:8]}  {e['name']}"

        choice = self._fuzzy_pick(
            title, candidates, label,
            lambda e: f"{e['name']} {e['category']} {e['state']} {e['id']}",
        )
        return choice["id"] if choice else None

    @_undoable
    def _action_new_group(self):
        """G: put the selected jobs (or the job under the cursor) into a
        new named job group. Membership is exclusive: the jobs leave any
        group they were in, and groups left empty are dropped. On a group
        header it wraps that group in a new parent group instead."""
        row = self._group_under_cursor()
        if row:
            if row.get("child_ids"):
                self.flash_msg = (
                    f"{row['name']!r} has subgroups — groups nest one level deep"
                )
                return
            g = next((x for x in self.groups if x["id"] == row["group_id"]), None)
            if g is not None:
                self._new_parent_group_from_prompt(g)
            return
        ids = self._selected_job_ids(queued_roots=True)
        if not ids:
            self.flash_msg = "No jobs selected"
            return
        self._new_group_from_prompt(ids)

    def _new_parent_group_from_prompt(self, g, initial=""):
        """Ask for a name and make a jobless group that becomes `g`'s parent."""
        name = self._input_prompt("New parent group name", initial=initial)
        name = name.strip() if name else ""
        if not name:
            return
        if any(x["name"].lower() == name.lower() for x in self.groups):
            self.flash_msg = f"A group named {name!r} already exists"
            return
        new = _helper.new_group(name, [])
        new_groups, dropped = _helper.prune_empty_groups([
            {**x, "parent": new["id"]} if x["id"] == g["id"] else x
            for x in self.groups
        ] + [new])
        merged = self._write_groups_or_flash(new_groups)
        if merged is None:
            return
        self.groups = merged
        self.expanded_groups = (self.expanded_groups - set(dropped)) | {new["id"], g["id"]}
        self._persist_expanded_groups()
        self._apply_state()
        self._select_by_id(f"jobgroup:{new['id']}")
        self.flash_msg = f"Created group {name!r} around {g['name']!r}"

    @_undoable
    def _action_nest_group(self, row):
        """Ctrl-G on a group header: nest it under another top-level group,
        or un-nest it. Groups nest one level deep."""
        g = next((x for x in self.groups if x["id"] == row["group_id"]), None)
        if g is None:
            return
        if any(x.get("parent") == g["id"] for x in self.groups):
            self.flash_msg = (
                f"{g['name']!r} has subgroups — groups nest one level deep"
            )
            return
        in_scope = self._scoped_group_ids()
        candidates = [
            x for x in self.groups
            if not x.get("parent") and x["id"] != g["id"]
            and (in_scope is None or x["id"] in in_scope)
        ]
        if not candidates and not g.get("parent"):
            self._new_parent_group_from_prompt(g)
            return
        choice = self._pick_group(
            f"Nest group {g['name']!r} under", candidates,
            allow_remove=bool(g.get("parent")),
            names=[self._group_label(g)],
            allow_new=True,
            remove_label=" ✕ Un-nest (make top-level) ",
        )
        if choice is None:
            return
        if isinstance(choice, tuple) and choice[0] == "new":
            self._new_parent_group_from_prompt(g, initial=choice[1])
            return
        dropped = []
        if choice == "remove":
            new_groups, dropped = _helper.prune_empty_groups([
                {k: v for k, v in x.items() if k != "parent"}
                if x["id"] == g["id"] else x
                for x in self.groups
            ])
            flash = f"Un-nested {g['name']!r}"
        else:
            new_groups, dropped = _helper.prune_empty_groups([
                {**x, "parent": choice["id"]} if x["id"] == g["id"] else x
                for x in self.groups
            ])
            flash = f"Nested {g['name']!r} under {choice['name']!r}"
        merged = self._write_groups_or_flash(new_groups)
        if merged is None:
            return
        self.groups = merged
        self.expanded_groups = self.expanded_groups - set(dropped)
        if choice != "remove":
            self._expand_group(choice["id"])
        self._persist_expanded_groups()
        self._apply_state()
        self._select_by_id(f"jobgroup:{g['id']}")
        self.flash_msg = flash

    def _group_label(self, g):
        parent = next(
            (x for x in self.groups if x["id"] == g.get("parent")), None
        )
        return f"{parent['name']} › {g['name']}" if parent else g["name"]

    def _new_group_from_prompt(self, ids, initial=""):
        """Ask for a group name (prefilled with `initial`) and move `ids`
        into a new group of that name. Blank or Esc does nothing; a
        case-insensitive duplicate name is refused with a flash."""
        name = self._input_prompt("New group name", initial=initial)
        name = name.strip() if name else ""
        if not name:
            return
        if any(g["name"].lower() == name.lower() for g in self.groups):
            self.flash_msg = f"A group named {name!r} already exists"
            return

        moved = set(ids)
        new_groups = [
            {**g, "jobs": [j for j in g["jobs"] if j not in moved]}
            for g in self.groups
        ]
        g = _helper.new_group(name, self._ordered_ids(ids))
        new_groups, dropped = _helper.prune_empty_groups(new_groups)
        dropped = set(dropped)
        new_groups.append(g)
        try:
            new_groups = self._save_groups(new_groups)
        except OSError as exc:
            self.flash_msg = f"Could not write groups.json: {exc}"
            return

        self.groups = new_groups
        self.expanded_groups = (self.expanded_groups - dropped) | {g["id"]}
        self._persist_expanded_groups()
        self.selected.clear()
        self._apply_state()
        self._select_by_id(f"jobgroup:{g['id']}")
        n = len(g["jobs"])
        self.flash_msg = f"Created group {name!r} ({n} job{'s' if n != 1 else ''})"
