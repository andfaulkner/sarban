# Part of scripts/sb-agents-dash.py: Jira ticket modal, _confirm_quit, Jira keys and mouse.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashJiraModalMixin:
    def _action_jira_modal(self):
        card = self._jira_cursor_card()
        if card is None and (self.jira is None or self.jira.client is None):
            self._settings_jira_credentials()
            return
        if card is None:
            self.flash_msg = "Select a ticket first"
            return
        self._jira_multi_note(card["key"])
        self._jira_modal(card["key"])

    def _jira_editmeta(self, issue, force=False):
        jira = self.jira
        if jira is None or jira.client is None:
            return None
        store = jira.cache.setdefault("editmeta", {})
        mk = _jira.editmeta_key(issue)
        entry = store.get(mk)
        stale = entry["fields"] if isinstance(entry, dict) else None
        if not force and _jira.editmeta_fresh(entry, time.time()):
            return stale
        try:
            status, data = jira.client.editmeta(issue["key"])
        except _jira.JiraError as exc:
            self.flash_msg = "jira: " + exc.msg
            return stale
        if status == 200 and data is not None:
            store[mk] = {"fetched_at": _jira.iso_utc(time.time()), "fields": data}
            _jira.save_jira_cache(jira.cache)
            return data
        self.flash_msg = "jira: " + _jira.write_error_message(status, data)
        return stale

    @staticmethod
    def _jira_stage(pending, desc, value, originals):
        if value == originals.get(desc["id"]):
            pending.pop(desc["id"], None)
        else:
            pending[desc["id"]] = value

    def _jira_modal_reload(self, st, refetch_meta=False):
        issue = self.jira.cache["issues"].get(st.key)
        if issue is None:
            self.flash_msg = f"{st.key} is no longer on the board"
            return False
        if refetch_meta:
            meta = self._jira_editmeta(issue, force=True)
            st.descs = _jira.editable_fields(meta, self.jira.columns.get("field_ids"))
            st.extras = _jira.extra_fields_for(st.descs)
        st.issue = issue
        st.originals = {d["id"]: _jira.current_value(issue, d) for d in st.descs}
        return True

    def _jira_modal_open(self, key):
        issue = self.jira.cache["issues"].get(key)
        if issue is None:
            self.flash_msg = f"{key} is no longer on the board"
            return None
        field_ids = self.jira.columns.get("field_ids")
        meta = self._jira_editmeta(issue)
        descs = _jira.editable_fields(meta, field_ids)
        extras = _jira.extra_fields_for(descs)
        fresh = None
        if self.jira.client is not None:
            fresh = self._jira_merge_issue(key, extras)
        st = SimpleNamespace(
            key=key, issue=fresh or issue, descs=descs, extras=extras, originals={},
            pending={}, cursor=0, sub={}, scroll=0, expanded=False,
        )
        if fresh:
            self._jira_reselect(key)
        self._jira_modal_reload(st)
        return st

    def _jira_modal_effective(self, st, desc):
        fid = desc["id"]
        return st.pending[fid] if fid in st.pending else st.originals.get(fid)

    def _jira_modal_sub(self, st, idx):
        desc = st.descs[idx]
        if desc["id"] in st.sub:
            return st.sub[desc["id"]]
        if desc["widget"] == "radio":
            value = self._jira_modal_effective(st, desc)
            ids = [o["id"] for o in desc["options"]]
            return ids.index(value) if value in ids else 0
        return 0

    def _jira_modal_rows(self, key, issue, descs, pending, sub, cursor, expanded, w):
        dim, bold = "muted", "emphasis"
        rows = []
        originals = {d["id"]: _jira.current_value(issue, d) for d in descs}
        room = max(10, w - 15)

        def add(segments, field=None, hits=()):
            rows.append({"segments": segments, "field": field, "hits": list(hits)})

        def emit(idx, desc):
            fid = desc["id"]
            value = pending[fid] if fid in pending else originals[fid]
            widget = desc["widget"]
            if widget == "readonly" and not desc["fixed"] and not value:
                return
            is_cur = cursor == idx
            mark = "*" if fid in pending else " "
            head = [(mark, bold), (_jira.fit(desc["name"], 12), bold if is_cur else ""),
                    (" ", "")]
            whole = (0, w, "field", idx)
            if widget in ("radio", "checkboxes"):
                chosen = value if isinstance(value, list) else [value]
                active = sub.get(fid)
                if active is None and widget == "radio":
                    ids = [o["id"] for o in desc["options"]]
                    active = ids.index(value) if value in ids else 0
                active = active or 0
                line, hits, x = head, [], 14
                for oi, opt in enumerate(desc["options"]):
                    on = opt["id"] in chosen
                    glyph = ("[x] " if on else "[ ] ") if widget == "checkboxes" else (
                        "(•) " if on else "( ) ")
                    token = glyph + opt["value"]
                    tw = _jira.text_width(token)
                    if x > 14 and x + tw > w - 1:
                        add(line, idx, hits + [whole])
                        line, hits, x = [(" " * 14, "")], [], 14
                    style = "underline" if is_cur and oi == active else ""
                    line.append((token, style))
                    hits.append((x, x + tw, "box", (idx, oi)))
                    line.append(("  ", ""))
                    x += tw + 2
                add(line, idx, hits + [whole])
                return
            if widget == "picker":
                shown = _jira.display_value(desc, value)
                tail = [(shown, "")] if shown else [("(none)", dim)]
                add(head + tail + [("  ▸ Enter: choose", dim)], idx, [whole])
                return
            if widget == "readonly":
                text = _jira.display_value(desc, value)
                add(head + [(_jira.fit(text, room).rstrip(), ""),
                            ("  " + desc["readonly_reason"], dim)], idx, [whole])
                return
            text = _jira.display_value(desc, value)
            if widget == "description":
                text = text.split("\n", 1)[0]
            add(head + [(_jira.fit(text, room).rstrip(), "")], idx, [whole])

        for idx, desc in enumerate(descs):
            if desc["fixed"] and desc["id"] != "description":
                emit(idx, desc)
        links = self.jira_card_links.get(key)
        if links and (links.get("prs") or links.get("jobs")):
            segs = [(" ", bold), (_jira.fit("Links", 12), bold if cursor == "links" else ""),
                    (" ", "")]
            hits, x = [], 14
            for label, url in links.get("prs") or []:
                tw = _jira.text_width(label)
                if x > 14:
                    segs.append(("  ", ""))
                    x += 2
                segs.append((label, ""))
                hits.append((x, x + tw, "pr", url))
                x += tw
            if links.get("jobs"):
                text = f"jobs: {links['jobs']}"
                if links.get("working"):
                    text += f" · {links['working']} working"
                if links.get("blocked"):
                    text += f" · {links['blocked']} blocked"
                segs.append(("  " if x > 14 else "", ""))
                segs.append((text, ""))
            segs.append(("  ▸ Enter/P=open PRs · L=link job · J=jobs tab", dim))
            add(segs, "links", hits + [(0, w, "field", "links")])
        add([("─" * max(1, w - 1), dim)])
        add([("Description  (D=edit · e=expand/collapse)", bold)])
        lines = [
            [("  ", "")] + [(t, s or dim) for t, s in line]
            for line in _jira.render_wiki_lines(issue.get("description"), w - 4)
        ]
        if not expanded and len(lines) > _jira.JIRA_MODAL_DESC_LINES:
            lines = lines[:_jira.JIRA_MODAL_DESC_LINES] + [[("  … (e to expand)", dim)]]
        for line in lines:
            add(line)
        add([("─" * max(1, w - 1), dim)])
        entry = (self.jira.cache.get("comments") or {}).get(key)
        if isinstance(entry, dict):
            items = entry.get("items") or []
            add([(f"Comments ({len(items)})  (v=all)", bold)])
            if not items:
                add([("  (no comments)", dim)])
            now = time.time()
            for item in items[-3:]:
                author = (item.get("author") or {}).get("displayName") or "unknown"
                add([("  " + f"{author} · {_jira.age_text(item.get('created'), now)}", bold)])
                for line in _jira.render_wiki_lines(item.get("body"), w - 4)[:2]:
                    add([("    ", "")] + line)
        else:
            add([("Comments  (v=all)", bold)])
            add([("  (v to load)", dim)])
        add([("─" * max(1, w - 1), dim)])
        for idx, desc in enumerate(descs):
            if not desc["fixed"]:
                emit(idx, desc)
        add([(" " * 14, ""), ("[ Save ]", bold if pending else dim)], "save",
            [(14, 22, "save", None), (0, w, "field", "save")])
        return rows

    def _jira_modal_header(self, st, w):
        issue = st.issue
        sprint = (issue.get("sprint") or {}).get("name", "")
        now = time.time()
        updated = _jira.rel_text("updated", issue.get("updated"), now)
        filed = _jira.rel_text("filed", issue.get("created"), now)
        reporter = (issue.get("reporter") or {}).get("displayName")
        if filed and reporter:
            filed += f" by {reporter}"
        pr_labels = self._jira_pr_labels(st.key)
        parts = [issue.get("type"), issue.get("priority"), issue.get("status"), sprint, updated, filed,
                 pr_labels[0] if pr_labels else ""]
        title = f" {st.key}  " + " · ".join(p for p in parts if p)
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        right = w - 1
        browser = "[o=browser]"
        right -= len(browser)
        if right > len(title):
            self._safe_addstr(0, right, browser, curses.A_DIM)
        if st.pending:
            unsaved = f"{len(st.pending)} unsaved  "
            right -= len(unsaved)
            if right > len(title):
                self._safe_addstr(0, right, unsaved, curses.A_BOLD)

    def _jira_modal_draw(self, st, rows, cursor_field, h, w):
        styles = self._jira_tone_styles()
        self.scr.erase()
        self._jira_modal_header(st, w)
        self._safe_addstr(1, 0, "─" * max(1, w - 1), curses.A_DIM)
        avail = max(1, h - 3)
        self.jira_modal_hits = []
        for i in range(avail):
            ri = st.scroll + i
            if ri >= len(rows):
                break
            row, y = rows[ri], 2 + i
            base = curses.A_REVERSE if row["field"] == cursor_field else 0
            x = 0
            for text, style in row["segments"]:
                self._safe_addstr(y, x, text, base | styles.get(style, 0))
                x += _jira.text_width(text)
            if base and x < w - 1:
                self._safe_addstr(y, x, " " * (w - 1 - x), base)
            for x0, x1, kind, payload in row["hits"]:
                self.jira_modal_hits.append((y, x0, x1, kind, payload))
        self._safe_addstr(
            h - 1, 0,
            _jira.footer_hints_text(JIRA_MODAL_FOOTER_HINTS, w, tail=JIRA_MODAL_FOOTER_TAIL),
            curses.color_pair(C_DIM) | curses.A_DIM)
        self.scr.refresh()

    def _jira_modal_phase3(self, st, action):
        saved = self.selected
        self.selected = set()
        self._jira_select_key(st.key)
        try:
            action()
        finally:
            self.selected = saved
        return self._jira_modal_reload(st)

    def _jira_modal_ready(self, st):
        err = self._jira_write_ready(self._jira_card_for(st.key))
        if err:
            self.flash_msg = err
        return err is None

    def _jira_modal_toggle(self, st, idx, option):
        desc = st.descs[idx]
        if not self._jira_modal_ready(st):
            return
        opts = desc["options"]
        if not opts:
            return
        option = max(0, min(option, len(opts) - 1))
        value = self._jira_modal_effective(st, desc)
        if desc["widget"] == "checkboxes":
            ids = set(value or [])
            ids.symmetric_difference_update({opts[option]["id"]})
            self._jira_stage(st.pending, desc, sorted(ids), st.originals)
        elif desc["widget"] == "radio":
            self._jira_stage(st.pending, desc, opts[option]["id"], st.originals)

    def _jira_modal_edit(self, st, idx):
        desc = st.descs[idx]
        widget, name, key = desc["widget"], desc["name"], st.key
        if widget == "readonly":
            self.flash_msg = (
                f"{name} is read-only" if desc["readonly_reason"] == "(read-only)"
                else f"{name}: edit in browser"
            )
            return True
        if widget in ("status", "assignee", "description"):
            action = {
                "status": self._action_jira_status,
                "assignee": self._action_jira_assign,
                "description": self._action_jira_edit_description,
            }[widget]
            return self._jira_modal_phase3(st, action)
        if not self._jira_modal_ready(st):
            return True
        value = self._jira_modal_effective(st, desc)
        title = f"{name} — {key}"
        if widget in ("text", "number", "labels"):
            answer = self._input_prompt(
                title, allow_empty=True, initial=_jira.display_value(desc, value)
            )
            if answer is None:
                return True
            if widget == "text":
                answer = answer.strip()
                if desc["id"] == "summary" and not answer:
                    self.flash_msg = "Summary is required"
                    return True
            elif widget == "number":
                try:
                    answer = _jira.parse_number(answer)
                except ValueError:
                    self.flash_msg = f"{name}: not a number"
                    return True
            else:
                answer = _jira.parse_labels(answer)
            self._jira_stage(st.pending, desc, answer, st.originals)
        elif widget == "radio":
            opts = desc["options"]
            picked = opts[self._jira_modal_sub(st, idx)]["id"]
            if picked == value and not desc["required"]:
                picked = None
            self._jira_stage(st.pending, desc, picked, st.originals)
        elif widget == "checkboxes":
            self._jira_modal_toggle(st, idx, self._jira_modal_sub(st, idx))
        elif widget == "picker":
            items = ([] if desc["required"] else [{"id": None, "value": "(none)"}])
            items += desc["options"]
            choice = self._fuzzy_pick(
                title, items,
                lambda o: ("✓ " if o["id"] == value else "  ") + o["value"],
                lambda o: o["value"],
            )
            if choice is not None:
                self._jira_stage(st.pending, desc, choice["id"], st.originals)
        return True

    def _jira_modal_save(self, st):
        if not st.pending:
            self.flash_msg = "Nothing to save"
            return
        if not self._jira_modal_ready(st):
            return
        body = _jira.build_update_body(st.pending, st.descs, st.originals)
        if not body:
            st.pending = {}
            self.flash_msg = "Nothing to save"
            return
        try:
            status, data = self.jira.client.update_fields(st.key, body)
        except _jira.JiraError as exc:
            status, data = 0, {"errorMessages": [exc.msg]}
        if status in (200, 204):
            names = [d["name"] for d in st.descs if d["id"] in st.pending]
            st.pending = {}
            if self._jira_merge_issue(st.key, st.extras):
                self._jira_reselect(st.key)
            self._jira_modal_reload(st)
            self.flash_msg = "Saved " + ", ".join(names)
            return
        if status == 400 and _jira.error_field_ids(data):
            self._jira_modal_reload(st, refetch_meta=True)
            self.flash_msg = "jira: " + _jira.field_error_text(status, data, st.descs)
            return
        self.flash_msg = "jira: " + _jira.write_error_message(status, data)

    def _jira_modal_confirm_discard(self, st):
        if not st.pending:
            return True
        n = len(st.pending)
        names = [d["name"] for d in st.descs if d["id"] in st.pending]
        return self._confirm(
            f"Discard {n} unsaved change{'s' if n != 1 else ''}?", names
        )

    def _jira_modal_sibling(self, st, delta):
        self._jira_select_key(st.key)
        row = self._jira_cursor_row()
        if row is None or row.kind != "ticket":
            return None
        keys = [c["key"] for c in row.group.cards]
        if st.key not in keys:
            return None
        new = keys[max(0, min(keys.index(st.key) + delta, len(keys) - 1))]
        return new if new != st.key else None

    def _jira_modal(self, key):
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        while key:
            st = self._jira_modal_open(key)
            if st is None:
                return
            self.jira_modal_hits = []
            switch = None
            while switch is None:
                h, w = self.scr.getmaxyx()
                if st.key not in self.jira.cache["issues"]:
                    self.flash_msg = f"{st.key} is no longer on the board"
                    return
                rows = self._jira_modal_rows(
                    st.key, st.issue, st.descs, st.pending, st.sub, None,
                    st.expanded, w,
                )
                order = []
                for r in rows:
                    if r["field"] is not None and r["field"] not in order:
                        order.append(r["field"])
                st.cursor = max(0, min(st.cursor, len(order) - 1))
                cur = order[st.cursor]
                rows = self._jira_modal_rows(
                    st.key, st.issue, st.descs, st.pending, st.sub, cur,
                    st.expanded, w,
                )
                first = next(i for i, r in enumerate(rows) if r["field"] == cur)
                avail = max(1, h - 3)
                st.scroll = max(0, min(st.scroll, len(rows) - avail))
                if first < st.scroll:
                    st.scroll = first
                elif first >= st.scroll + avail:
                    st.scroll = first - avail + 1
                self._jira_modal_draw(st, rows, cur, h, w)
                ch = self._getch()
                if ch == -1:
                    continue
                if ch == 27:
                    seq = self._read_escape_seq()
                    if seq == "":
                        if self._jira_modal_confirm_discard(st):
                            return
                        continue
                    decoded = self.decode_escape_key(seq)
                    if decoded is None:
                        continue
                    ch = decoded
                if ch == curses.KEY_MOUSE:
                    try:
                        _id, mx, my, _z, bstate = curses.getmouse()
                    except curses.error:
                        continue
                    if not bstate & click_mask:
                        continue
                    hit = next((
                        (kind, payload) for y, x0, x1, kind, payload in self.jira_modal_hits
                        if y == my and x0 <= mx < x1
                    ), None)
                    if hit is None:
                        continue
                    kind, payload = hit
                    if kind == "pr":
                        open_urls([payload])
                        self.flash_msg = "Opened PR in browser"
                    elif kind == "save":
                        st.cursor = order.index("save")
                        self._jira_modal_save(st)
                    elif kind == "box":
                        idx, option = payload
                        st.cursor = order.index(idx)
                        st.sub[st.descs[idx]["id"]] = option
                        self._jira_modal_toggle(st, idx, option)
                    elif kind == "field":
                        st.cursor = order.index(payload)
                        if isinstance(payload, int) and st.descs[payload]["widget"] in (
                                "status", "assignee"):
                            if not self._jira_modal_edit(st, payload):
                                return
                    continue
                desc = st.descs[cur] if isinstance(cur, int) else None
                if ch in (curses.KEY_DOWN, ord("j")):
                    st.cursor = min(st.cursor + 1, len(order) - 1)
                elif ch in (curses.KEY_UP, ord("k")):
                    st.cursor = max(st.cursor - 1, 0)
                elif ch == curses.KEY_SF:
                    st.cursor = min(st.cursor + 5, len(order) - 1)
                elif ch == curses.KEY_SR:
                    st.cursor = max(st.cursor - 5, 0)
                elif ch == curses.KEY_NPAGE:
                    st.cursor = min(st.cursor + 5, len(order) - 1)
                elif ch == curses.KEY_PPAGE:
                    st.cursor = max(st.cursor - 5, 0)
                elif ch == curses.KEY_HOME:
                    st.cursor = 0
                elif ch == curses.KEY_END:
                    st.cursor = len(order) - 1
                elif ch in (curses.KEY_LEFT, curses.KEY_RIGHT):
                    if desc and desc["widget"] in ("checkboxes", "radio") and desc["options"]:
                        step = 1 if ch == curses.KEY_RIGHT else -1
                        option = max(0, min(
                            self._jira_modal_sub(st, cur) + step, len(desc["options"]) - 1
                        ))
                        st.sub[desc["id"]] = option
                        if desc["widget"] == "radio":
                            self._jira_modal_toggle(st, cur, option)
                elif ch == ord(" "):
                    if desc and desc["widget"] in ("checkboxes", "radio"):
                        self._jira_modal_toggle(st, cur, self._jira_modal_sub(st, cur))
                elif ch in (10, 13, curses.KEY_ENTER):
                    if cur == "links":
                        if not self._jira_modal_phase3(st, self._action_jira_open_prs):
                            return
                    elif desc is None:
                        self._jira_modal_save(st)
                    elif not self._jira_modal_edit(st, cur):
                        return
                elif ch == 19:
                    self._jira_modal_save(st)
                elif ch in (ord("s"), ord("a"), ord("A"), ord("D")):
                    action = {
                        ord("s"): self._action_jira_status,
                        ord("a"): self._action_jira_assign,
                        ord("A"): lambda: self._action_jira_assign(to_me=True),
                        ord("D"): self._action_jira_edit_description,
                    }[ch]
                    if not self._jira_modal_phase3(st, action):
                        return
                elif ch in (ord("n"), ord("L"), ord("P")):
                    action = {
                        ord("n"): self._action_jira_implement,
                        ord("L"): self._action_jira_link_job,
                        ord("P"): self._action_jira_open_prs,
                    }[ch]
                    if not self._jira_modal_phase3(st, action):
                        return
                elif ch == ord("J"):
                    self._jira_select_key(st.key)
                    self._action_jira_jump_jobs()
                    return
                elif ch == ord("e"):
                    st.expanded = not st.expanded
                elif ch == ord("v"):
                    self._jira_comments(st.key)
                elif ch == ord("o"):
                    open_urls([st.issue["url"]])
                    self.flash_msg = f"Opened {st.key} in browser"
                elif ch == ord("y"):
                    if _copy_to_clipboard(st.key):
                        self.flash_msg = f"Copied {st.key}"
                    else:
                        self.flash_msg = "Copy failed (pbcopy unavailable)"
                elif ch in (ord("["), ord("]")):
                    new = self._jira_modal_sibling(st, 1 if ch == ord("]") else -1)
                    if new is not None and self._jira_modal_confirm_discard(st):
                        self._jira_select_key(new)
                        switch = new
                elif ch == ord("q"):
                    if self._jira_modal_confirm_discard(st):
                        return
            key = switch

    def _confirm_quit(self):
        """False to leave the main loop, True to keep the dashboard open."""
        panel_open = getattr(self, "panel_job", None)
        title = (
            "Quit the dashboard? The side panel closes too." if panel_open
            else "Quit the dashboard?"
        )
        try:
            quit_ = self._confirm(title, [])
        except KeyboardInterrupt:
            return True  # Ctrl-C inside the prompt cancels it, like Esc
        if quit_ and panel_open:
            _panel.close_panel()
            Dashboard._panel_reset(self)
        return not quit_

    def _handle_jira_key(self, ch):
        h, w = self.scr.getmaxyx()
        two_line = self._jira_two_line(_jira.row_layout(w, self.jira_key_w))
        page = max(1, (h - self._layout().rows_y - 1) // (2 if two_line else 1))
        if ch == ord("q"):
            return self._confirm_quit()
        elif ch == ord("c"):
            self._action_jira_current()
        elif ch == ord("!"):
            self._action_jira_active()
        elif ch in (ord("t"), ord("p")):
            self._action_jira_pin()
        elif ch == ord("+"):
            self._action_jira_tier(1)
        elif ch == ord("-"):
            self._action_jira_tier(-1)
        elif ch == ord("F"):
            self._action_jira_presets()
        elif ch == ord("G"):
            self._action_jira_new_group()
        elif ch == 7:
            self._action_jira_add_to_group()
        elif ch == 18:
            self._action_jira_rename_group()
        elif ch == ord("g"):
            self._jira_cycle_sort()
        elif ch == ord("b"):
            self._action_pick_jira_sort_mode()
        elif ch == ord("x"):
            self._jira_fold()
        elif ch == ord("O"):
            self._action_jira_open_current()
        elif ch == curses.KEY_DOWN:
            self._jira_move(1)
        elif ch == curses.KEY_UP:
            if self._jira_at_top():
                self._tab_focus = TABS.index(TAB_JIRA)
            else:
                self._jira_move(-1)
        elif ch == curses.KEY_RIGHT:
            self._jira_right()
        elif ch == 9:
            self._jira_move_group(1)
        elif ch == curses.KEY_BTAB:
            self._jira_move_group(-1)
        elif ch == curses.KEY_LEFT:
            self._jira_left()
        elif ch == ord("e"):
            self._action_jira_expand()
        elif ch == ord("E"):
            self._action_jira_expand_all()
        elif ch == ord("D"):
            self._action_jira_edit_description()
        elif ch == ord("v"):
            self._action_jira_comments()
        elif ch == ord("s"):
            self._action_jira_status()
        elif ch == ord("a"):
            self._action_jira_assign()
        elif ch == ord("A"):
            self._action_jira_assign(to_me=True)
        elif ch == ord("H"):
            self._action_jira_hide()
        elif ch == ord("w"):
            self._action_jira_watch()
        elif ch == ord("W"):
            self._action_jira_watch_key()
        elif ch in (4, curses.KEY_SF):
            self._jira_move(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):
            self._jira_move(-JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._jira_move(page)
        elif ch == curses.KEY_PPAGE:
            self._jira_move(-page)
        elif ch == curses.KEY_HOME:
            self._jira_move(-10 ** 6)
        elif ch == curses.KEY_END:
            self._jira_move(10 ** 6)
        elif ch == ord(" "):
            self._jira_toggle_select()
        elif ch in (ord("/"), ord("f")):
            self.searching = True
            self.search = ""
            self._rebuild_rows()
        elif ch in (10, curses.KEY_ENTER):
            self._action_jira_modal()
        elif ch == ord("o"):
            self._action_jira_open()
        elif ch in (ord("n"), 14):
            self._action_jira_implement()
        elif ch in (ord("N"), KEY_NEW_DEVIN):
            if devin_available():
                self._action_jira_implement(devin=True)
        elif ch == ord("L"):
            self._action_jira_link_job()
        elif ch == ord("P"):
            self._action_jira_open_prs()
        elif ch == ord("U"):
            self._action_jira_fix_loop()
        elif ch == ord("J"):
            self._action_jira_jump_jobs()
        elif ch == ord("y"):
            self._action_jira_copy("key", "key")
        elif ch == ord("Y"):
            self._action_jira_copy("url", "URL")
        elif ch == ord("r"):
            self._action_jira_sync()
        elif ch == ord("R"):
            self._action_jira_full_sync()
        elif ch == ord("."):
            self._action_menu()
        elif ch == ord("S"):
            self._action_settings()
        elif ch == ord("?"):
            self._show_help()
        elif ch == ord("m"):
            self._show_top_memory()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._rebuild_rows()
        return True

    def _action_jira_assign_me(self):
        self._action_jira_assign(to_me=True)

    def _action_jira_implement_devin(self):
        self._action_jira_implement(devin=True)

    def _action_jira_sync(self):
        if self.jira is None or self.jira.client is None:
            self.flash_msg = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
            return
        self._start_jira_sync("incremental", announce=True, force=True)
        self.flash_msg = "Syncing Jira…"

    def _action_jira_full_sync(self):
        if self.jira is None or self.jira.client is None:
            self.flash_msg = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
            return
        self.jira.columns = _jira.load_columns_config()
        self._start_jira_sync("full", announce=True, force=True)
        self.flash_msg = "Full Jira sync…"

    def _jira_mouse(self, mx, my, bstate):
        hits = self.jira_hits or ()
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        if my < MSG_Y:
            return
        if bstate & curses.BUTTON4_PRESSED or self._is_wheel_down(bstate):
            self._jira_move(-3 if bstate & curses.BUTTON4_PRESSED else 3)
            return
        if not bstate & click_mask:
            return
        for y0, y1, x0, x1, kind, payload in hits:
            if not (y0 <= my < y1 and x0 <= mx < x1):
                continue
            if kind == "pr":
                open_urls([payload])
                self.flash_msg = "Opened PR in browser"
            elif kind == "header":
                self.jira_cursor = payload
                self._jira_fold()
            elif kind == "jobs":
                self.jira_cursor = payload
                self._action_jira_jump_jobs()
            elif kind in ("ticket", "desc"):
                self.jira_cursor = payload
                if kind == "desc":
                    self._action_jira_expand()
                elif bstate & curses.BUTTON1_DOUBLE_CLICKED:
                    self._action_jira_modal()
            return
