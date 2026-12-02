# Part of scripts/sb-agents-dash.py: Jira status, assign, watch, hide, comments.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashJiraEditMixin:
    def _action_jira_status(self):
        targets = self._jira_write_targets()
        if targets is None:
            return
        keys = [c["key"] for c in targets]
        client = self.jira.client
        per_key = {}
        for key in keys:
            try:
                status, raw = client.transitions(key)
            except _jira.JiraError as exc:
                self.flash_msg = "jira: " + exc.msg
                return
            if raw is None:
                self.flash_msg = "jira: " + _jira.write_error_message(status, None)
                return
            per_key[key] = _jira.dedupe_transitions(raw, self.jira.columns)
        dests = _jira.common_destinations(per_key)
        if not dests:
            self.flash_msg = (
                f"No transitions available for {keys[0]}" if len(keys) == 1
                else f"No common transition for {len(keys)} tickets"
            )
            return
        dest = self._jira_status_menu(keys, per_key, dests)
        if dest is None:
            return
        if len(keys) > 1 and not self._confirm(f"Move {len(keys)} tickets → {dest}?", keys):
            return
        cursor_key = self._jira_cursor_key()
        moved, failed = 0, []
        self._jira_sprint_notes = []
        for key in keys:
            entry = next(e for e in per_key[key] if e["to"] == dest)
            err = self._jira_apply_transition(key, entry, cursor_key)
            if err is None:
                moved += 1
            else:
                failed.append((key, err))
        notes = f" · {'; '.join(self._jira_sprint_notes)}" if self._jira_sprint_notes else ""
        if len(keys) == 1:
            self.flash_msg = (f"{keys[0]} → {dest}" if not failed else failed[0][1]) + notes
            return
        summary = f"Moved {moved} → {dest}"
        if failed:
            summary += "; failed " + ", ".join(f"{k} ({m})" for k, m in failed)
        self.flash_msg = summary + notes

    def _jira_apply_transition(self, key, entry, focus):
        """Optimistic move + POST; returns None on success, else the error text."""
        cache = self.jira.cache
        issue = cache["issues"][key]
        before = copy.deepcopy(issue)
        issue["status"] = entry["to"]
        if entry["category"]:
            issue["status_category"] = entry["category"]
        issue["updated"] = _jira.iso_utc(time.time())
        self._jira_reselect(focus)
        try:
            status, data = self.jira.client.transition(key, entry["id"])
        except _jira.JiraError as exc:
            status, data = 0, {"errorMessages": [exc.msg]}
        if status in (200, 204):
            _jira.save_jira_cache(cache)
            note = self._jira_sprint_join_after(key, entry["to"])
            if note and self._jira_sprint_notes is not None:
                self._jira_sprint_notes.append(note)
            self._jira_merge_issue(key)
            self._jira_reselect(focus)
            return None
        cache["issues"][key] = before
        _jira.save_jira_cache(cache)
        self._jira_reselect(focus)
        return (
            _jira.needs_fields_message(data)
            or "jira: " + _jira.write_error_message(status, data)
        )

    def _jira_sprint_join_after(self, key, status):
        """Add the ticket to its project's active sprint; returns a flash note or ''."""
        jira = self.jira
        if not self.jira_sprint_join or _jira.column_id_for_status(
            status, jira.columns
        ) not in ("progress", "review"):
            return ""
        if self._jira_sprint_join_session is None:
            ok = self._confirm(
                f"Add {key} to the active sprint? (common convention for In Progress / In Review)",
                ['Yes for this session; S → Jira → "Add to active sprint" changes the default'],
            )
            self._jira_sprint_join_session = bool(ok)
            if not ok:
                return "sprint join off for this session"
        if self._jira_sprint_join_session is False:
            return ""
        cache = jira.cache
        issue = cache["issues"][key]
        project = issue.get("project")
        if _jira.issue_active_sprint(issue):
            return ""
        now = time.time()
        sprint = _jira.sibling_active_sprint(cache["issues"], project, exclude_key=key)
        if sprint is None:
            found, sprint = _jira.cached_sprint(cache, project, now)
            if not found:
                try:
                    _status, sprint = jira.client.active_sprint(project)
                except _jira.JiraError as exc:
                    return f"sprint: {exc.msg}"
                _jira.remember_sprint(cache, project, sprint, now)
                _jira.save_jira_cache(cache)
        if sprint is None:
            return f"sprint: no active sprint for {project}"
        try:
            status, data = jira.client.add_to_sprint(sprint["id"], [key])
        except _jira.JiraError as exc:
            return f"sprint: {exc.msg}"
        if status in (200, 204):
            return f"added to {sprint['name']}"
        return "sprint: " + _jira.write_error_message(status, data)

    def _jira_status_menu(self, keys, per_key, dests):
        first = {e["to"]: e for e in per_key[keys[0]]}
        if len(keys) == 1:
            current = (self.jira.cache["issues"].get(keys[0]) or {}).get("status", "")
            dests = [d for d in dests if d != current] or dests
            title = f" Move {keys[0]} ({current}) →"
        else:
            title = f" Move {len(keys)} tickets →"
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, title, curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            row_of = {}
            for i, dest in enumerate(dests):
                y = 3 + i
                row_of[y] = i
                text = f" {i + 1 if i < 9 else ' '}  → {dest}"
                put(y, 2, text, curses.A_REVERSE if i == sel else 0)
                via = first[dest]["via"]
                if via:
                    put(
                        y, 2 + display_width(text), f' (via "{via}")', dim
                    )
            put(
                h - 1, 0,
                " ↑/↓=move  Enter=apply  1-9=pick  click=apply  Esc=cancel", dim,
            )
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
                    return dests[row_of[my]]
            elif (nav := menu_nav(ch, sel, len(dests), max(1, h - 4), vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                return dests[sel]
            elif ord("1") <= ch <= ord("9") and ch - ord("1") < len(dests):
                sel = ch - ord("1")
            elif ch == ord("q"):
                return None

    @staticmethod
    def _jira_assignee_id(issue):
        return (issue.get("assignee") or {}).get("accountId") or None

    def _action_jira_assign(self, to_me=False):
        targets = self._jira_write_targets()
        if targets is None:
            return
        cache = self.jira.cache
        me = cache.get("identity") or {}
        me_id = me.get("accountId") or ""
        keys = [c["key"] for c in targets]
        if to_me:
            keys = [k for k in keys if self._jira_assignee_id(cache["issues"][k]) != me_id]
            if not keys:
                self.flash_msg = (
                    f"{targets[0]['key']} is already yours" if len(targets) == 1
                    else f"All {len(targets)} already yours"
                )
                return
            if len(keys) > 1 and not self._confirm(
                f"Assign {len(keys)} tickets to me?", keys
            ):
                return
            user = {"accountId": me_id, "displayName": me.get("displayName", ""),
                    "kind": "me"}
        else:
            user = self._jira_pick_assignee(keys)
            if user is None:
                return
            if len(keys) > 1 and not self._confirm(
                f"Assign {len(keys)} tickets → {user['displayName']}?", keys
            ):
                return
        cursor_key = self._jira_cursor_key()
        done, failed = 0, []
        for key in keys:
            err = self._jira_apply_assign(key, user, cursor_key)
            if err is None:
                done += 1
            else:
                failed.append((key, err))
        name = user["displayName"]
        if len(keys) == 1:
            if failed:
                self.flash_msg = failed[0][1]
            else:
                shown = "me" if user.get("kind") == "me" else name
                self.flash_msg = f"{keys[0]} → {shown}"
            return
        summary = f"Assigned {done} → {name}"
        if failed:
            summary += "; failed " + ", ".join(f"{k} ({m})" for k, m in failed)
        self.flash_msg = summary

    def _jira_pick_assignee(self, keys):
        cache = self.jira.cache
        client = self.jira.client
        me = cache.get("identity") or {}
        me_id = me.get("accountId") or ""
        items = [
            {"accountId": me_id, "displayName": me.get("displayName", ""),
             "emailAddress": me.get("emailAddress", ""), "kind": "me"},
            {"accountId": None, "displayName": "Unassigned", "kind": "unassigned"},
        ]
        recent = [
            u for u in cache.get("assignees_recent") or []
            if u.get("accountId") and u.get("accountId") != me_id
        ]
        items += [dict(u, kind="recent") for u in recent[:10]]
        current = [self._jira_assignee_id(cache["issues"][k]) for k in keys]

        def label(u):
            mark = "✓ " if all(c == u.get("accountId") for c in current) else "  "
            if u.get("kind") == "me":
                name = f"● Me ({u['displayName']})"
            elif u.get("kind") == "unassigned":
                name = "○ Unassigned"
            else:
                name = u.get("displayName", "")
            segments = [(mark, 0), (name, 0)]
            if u.get("emailAddress"):
                segments.append(("  " + u["emailAddress"], curses.A_DIM))
            return segments

        def fetch(query):
            try:
                status, users = client.assignable_users(keys[0], query)
            except _jira.JiraError:
                return []
            return users or []

        title = f"Assign {keys[0]}" if len(keys) == 1 else f"Assign {len(keys)} tickets"
        return self._fuzzy_pick(
            title, items, label,
            lambda u: f"{u.get('displayName', '')} {u.get('emailAddress', '')}",
            fetch=fetch, ident=lambda u: u.get("accountId"),
            footer=" Type to search Jira users  ↑/↓=move  Enter=assign  Esc=cancel",
        )

    def _jira_apply_assign(self, key, user, focus):
        """Optimistic assign + PUT; returns None on success, else the error text."""
        jira = self.jira
        cache = jira.cache
        me_id = (cache.get("identity") or {}).get("accountId") or ""
        issue = cache["issues"][key]
        ghosts = cache.setdefault("ghosts", {})
        before = copy.deepcopy(issue)
        ghost_before = copy.deepcopy(ghosts.get(key))
        was_session = key in self.jira_ghosts_session
        new_id = user.get("accountId") or None
        name = user.get("displayName", "")
        issue["assignee"] = (
            {"accountId": new_id, "displayName": name} if new_id else None
        )
        issue["updated"] = _jira.iso_utc(time.time())
        keep = set(jira.pins["watched"]) | self._jira_protected_keys()
        if new_id == (me_id or None):
            ghosts.pop(key, None)
            self.jira_ghosts_session = set(self.jira_ghosts_session) - {key}
        elif key not in keep:
            ghosts[key] = {
                "reason": "reassigned", "to": (name if new_id else "") or "unassigned",
                "at": _jira.iso_utc(time.time()),
            }
            self.jira_ghosts_session = set(self.jira_ghosts_session) | {key}
        self._jira_reselect(focus)
        try:
            status, data = jira.client.assign(key, new_id)
        except _jira.JiraError as exc:
            status, data = 0, {"errorMessages": [exc.msg]}
        if status in (200, 204):
            if new_id and new_id != me_id:
                _jira.push_recent_assignee(cache, user)
            _jira.save_jira_cache(cache)
            self._jira_merge_issue(key)
            self._jira_reselect(focus)
            return None
        cache["issues"][key] = before
        if ghost_before is None:
            ghosts.pop(key, None)
        else:
            ghosts[key] = ghost_before
        sessions = set(self.jira_ghosts_session)
        sessions.add(key) if was_session else sessions.discard(key)
        self.jira_ghosts_session = sessions
        _jira.save_jira_cache(cache)
        self._jira_reselect(focus)
        return "jira: " + _jira.write_error_message(status, data)

    def _action_jira_watch(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        jira = self.jira
        cache = jira.cache
        pins = dict(jira.pins)
        watched = list(pins["watched"])
        identity = cache.get("identity") or {}
        keep = self._jira_protected_keys()
        ghosts = cache.setdefault("ghosts", {})
        keep_key = self._jira_cursor_key()
        now = time.time()
        on = off = 0
        for card in targets:
            key = card["key"]
            if key in watched:
                watched.remove(key)
                issue = cache["issues"].get(key) or {}
                if (identity.get("accountId") and not _jira._is_mine(issue, identity)
                        and key not in keep):
                    ghosts[key] = {
                        "reason": "unwatched",
                        "to": (issue.get("assignee") or {}).get("displayName") or "unassigned",
                        "at": _jira.iso_utc(now),
                    }
                    self.jira_ghosts_session = set(self.jira_ghosts_session) | {key}
                off += 1
            else:
                watched.append(key)
                ghosts.pop(key, None)
                self.jira_ghosts_session = set(self.jira_ghosts_session) - {key}
                on += 1
        pins["watched"] = watched
        jira.pins = pins
        _jira.save_jira_pins(self.jobs_dir, pins)
        _jira.save_jira_cache(cache)
        self.selected.clear()
        self._rebuild_rows()
        self._jira_select_key(keep_key)
        if jira.client:
            self._start_jira_sync("incremental", force=True)
        if len(targets) == 1:
            self.flash_msg = f"{'Watching' if on else 'Unwatched'} {targets[0]['key']}"
        else:
            parts = ([f"Watching {on}"] if on else []) + ([f"unwatched {off}"] if off else [])
            self.flash_msg = ", ".join(parts) + " ticket(s)"
            if not on:
                self.flash_msg = self.flash_msg.capitalize()

    def _action_jira_watch_key(self):
        jira = self.jira
        if jira is None or jira.client is None:
            self.flash_msg = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
            return
        text = self._input_prompt("Watch a ticket (key or Jira URL)")
        if text is None:
            return
        key = _jira.extract_jira_key(text)
        if key is None:
            self.flash_msg = f"Not a Jira key: {text[:40]}"
            return
        if key in jira.pins["watched"]:
            self.flash_msg = f"Already watching {key}"
            return
        field_ids = jira.columns.get("field_ids")
        try:
            status, data = jira.client.issue(key, _jira.jira_fields(field_ids))
        except _jira.JiraError as exc:
            self.flash_msg = "jira: " + exc.msg
            return
        if status == 404:
            self.flash_msg = f"{key} not found on Jira"
            return
        if status != 200 or not isinstance(data, dict):
            self.flash_msg = "jira: " + _jira.write_error_message(status, data)
            return
        cache = jira.cache
        issue = _jira.normalize_issue(data, field_ids, jira.client.base_url)
        old = cache["issues"].get(key) or {}
        issue["custom"] = {**(old.get("custom") or {}), **issue["custom"]}
        cache["issues"][key] = issue
        cache.setdefault("ghosts", {}).pop(key, None)
        self.jira_ghosts_session = set(self.jira_ghosts_session) - {key}
        pins = dict(jira.pins)
        pins["watched"] = list(pins["watched"]) + [key]
        jira.pins = pins
        _jira.save_jira_pins(self.jobs_dir, pins)
        _jira.save_jira_cache(cache)
        self._rebuild_rows()
        self._jira_select_key(key)
        self._start_jira_sync("incremental", force=True)
        self.flash_msg = f"Watching {key}"

    def _action_jira_hide(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        cache = self.jira.cache
        hidden = []
        for card in targets:
            if not (card.get("ghost") or card["col"] == "done"):
                continue
            key = card["key"]
            cache.setdefault("hidden", {})[key] = cache["issues"][key].get("updated")
            cache.get("ghosts", {}).pop(key, None)
            self.jira_ghosts_session = set(self.jira_ghosts_session) - {key}
            hidden.append(key)
        if not hidden:
            self.flash_msg = "H hides ghosts and Done tickets only"
            return
        _jira.save_jira_cache(cache)
        self.selected.difference_update(hidden)
        self._rebuild_rows()
        self._jira_clamp()
        self.flash_msg = (
            f"Hidden {hidden[0]} until it changes" if len(hidden) == 1
            else f"Hidden {len(hidden)} tickets until they change"
        )

    def _action_jira_comments(self):
        card = self._jira_cursor_card()
        if card is None:
            self.flash_msg = "Select a ticket first"
            return
        if self.jira is None or self.jira.client is None:
            self.flash_msg = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
            return
        self._jira_multi_note(card["key"])
        self._jira_comments(card["key"])

    def _jira_comments_load(self, key, force=False):
        comments = self.jira.cache.setdefault("comments", {})
        entry = comments.get(key)
        stale = entry["items"] if isinstance(entry, dict) else []
        if not force and _jira.comments_fresh(entry, time.time()):
            return entry["items"]
        try:
            status, items = self.jira.client.comments(key)
        except _jira.JiraError as exc:
            self.flash_msg = "jira: " + exc.msg
            return stale
        if status != 200 or items is None:
            self.flash_msg = "jira: " + _jira.write_error_message(status, None)
            return stale
        comments[key] = {"fetched_at": _jira.iso_utc(time.time()), "items": items}
        _jira.save_jira_cache(self.jira.cache)
        return items

    def _jira_comment_lines(self, items, w):
        if not items:
            return [([("(no comments)", "muted")], 0)]
        now = time.time()
        lines = []
        for item in items:
            author = (item.get("author") or {}).get("displayName") or "unknown"
            age = _jira.age_text(item.get("created"), now)
            lines.append(([(f"{author} · {age}", "emphasis")], 0))
            for rendered in _jira.render_wiki_lines(item.get("body"), w - 2):
                lines.append(([("  ", "")] + rendered, 0))
            lines.append(([("", "")], 0))
        return lines

    def _draw_jira_comments(self, key, count, summary, lines, scroll, h, w):
        self.scr.erase()
        title = f" {key} — comments ({count})"
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        self._safe_addstr(
            0, len(title), _jira.fit(f"  {summary}", max(0, w - len(title) - 1)).rstrip(),
            curses.A_DIM,
        )
        self._safe_addstr(1, 0, "─" * (w - 1), curses.A_DIM)
        for i in range(max(1, h - 3)):
            if scroll + i >= len(lines):
                break
            segments, attr = lines[scroll + i]
            self._jira_draw_segments(2 + i, 0, segments, attr, w - 1)
        self._safe_addstr(
            h - 1, 0,
            " ←/q=back  j/k=scroll  PgUp/PgDn  g/G=top/end  a=add comment  "
            "r=refresh  o=browser",
            curses.color_pair(C_DIM) | curses.A_DIM,
        )
        self.scr.refresh()

    def _jira_add_comment(self, key):
        """Returns the posted comment, or None when the user discards it."""
        initial = ""
        while True:
            text = self._edit_text(
                f"Add comment — {key}", multiline=True, required=True,
                confirm_cancel=True, allow_images=False, complete_slash=False,
                hint=JIRA_COMMENT_EDITOR_HINT, cancel_title="Discard this comment?",
                initial=initial,
            )
            if text is None:
                return None
            try:
                status, result = self.jira.client.add_comment(key, text)
            except _jira.JiraError as exc:
                status, result = 0, {"errorMessages": [exc.msg]}
            if status in (200, 201) and isinstance(result, dict):
                return result
            self.flash_msg = "jira: " + _jira.write_error_message(status, result)
            initial = text

    def _jira_comments(self, key):
        card = self._jira_card_for(key) or {}
        items = self._jira_comments_load(key)
        lines, wrapped_w = [], -1
        scroll, follow_end = 0, True
        while True:
            h, w = self.scr.getmaxyx()
            if w != wrapped_w:
                lines = self._jira_comment_lines(items, w)
                wrapped_w = w
            avail = max(1, h - 3)
            max_scroll = max(0, len(lines) - avail)
            if follow_end:
                scroll = max_scroll
            scroll = min(max(0, scroll), max_scroll)
            self._draw_jira_comments(
                key, len(items), card.get("summary", ""), lines, scroll, h, w
            )
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == -1:
                    continue
            if ch in (curses.KEY_LEFT, ord("h"), ord("q"), 27):
                return
            elif ch in (curses.KEY_DOWN, ord("j")):
                scroll += 1
                follow_end = scroll >= max_scroll
            elif ch in (curses.KEY_UP, ord("k")):
                scroll -= 1
                follow_end = False
            elif ch == curses.KEY_SF:
                scroll += JUMP_ROWS
                follow_end = scroll >= max_scroll
            elif ch == curses.KEY_SR:
                scroll -= JUMP_ROWS
                follow_end = False
            elif ch == curses.KEY_NPAGE:
                scroll += avail
                follow_end = scroll >= max_scroll
            elif ch == curses.KEY_PPAGE:
                scroll -= avail
                follow_end = False
            elif ch in (curses.KEY_HOME, ord("g")):
                scroll, follow_end = 0, False
            elif ch in (curses.KEY_END, ord("G")):
                follow_end = True
            elif ch == ord("r"):
                items = self._jira_comments_load(key, force=True)
                wrapped_w = -1
            elif ch == ord("o"):
                if card.get("url"):
                    open_urls([card["url"]])
            elif ch == ord("a"):
                err = self._jira_write_ready(card or None)
                if err:
                    self.flash_msg = err
                    continue
                posted = self._jira_add_comment(key)
                if posted is not None:
                    comments = self.jira.cache.setdefault("comments", {})
                    entry = comments.setdefault(
                        key, {"fetched_at": _jira.iso_utc(time.time()), "items": []}
                    )
                    entry["items"].append(posted)
                    items = entry["items"]
                    _jira.save_jira_cache(self.jira.cache)
                    self.flash_msg = f"Comment added to {key}"
                    follow_end = True
                wrapped_w = -1
