# Part of scripts/sb-agents-dash.py: Jira sync, drawing, cursor, pins.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashJiraBoardMixin:
    # ── Jira tab ──────────────────────────────────────────────────────

    def _jira_build_board(self):
        if self.jira is None:
            return None
        self._jira_render_memo = {}
        return _jira.build_board(
            self.jira.cache["issues"].values(), self.jira.columns,
            hidden=self.jira.hidden, filter_query=self.search,
            pins=self.jira.pins, ghosts=self.jira.cache.get("ghosts"),
            now=time.time(), hidden_keys=self.jira.cache.get("hidden"),
            ghost_session=self.jira_ghosts_session, ghost_ttl_mins=self.jira_ghost_ttl,
            links=self.jira_card_links, sort_mode=self.jira_sort,
            collapsed=self.jira.collapsed, hide_empty=self.jira_hide_empty,
            identity=self.jira.cache.get("identity"),
            groups=self.jira.groups,
        )

    def _jira_protected_keys(self):
        pins = self.jira.pins
        return set(pins["pinned"]) | set(pins["current"]) | set(pins.get("active") or [])

    def _jira_sync_in_flight(self):
        thread = self._jira_thread
        return thread is not None and thread.is_alive()

    def _start_jira_sync(self, kind=None, announce=False, force=False):
        """Background Jira sync; no-op without credentials or while one runs."""
        jira = self.jira
        if jira is None or jira.client is None:
            return
        if self._jira_sync_in_flight():
            self._jira_announce = self._jira_announce or announce
            return
        if force:
            jira.cache["error"] = None
            self.jira_error = ""
        if kind is None:
            kind = _jira.plan_sync(
                jira.cache, time.time(), visible=self.tab == TAB_JIRA
            )
            if kind is None:
                return
        self._jira_announce = self._jira_announce or announce
        self._jira_result = None
        snapshot = copy.deepcopy(jira.cache)
        client, columns = jira.client, jira.columns
        watched = list(jira.pins["watched"])
        done_days = self.jira_done_days

        def work():
            self._jira_result = _jira.perform_sync(
                client, snapshot, kind, columns, done_days=done_days, watched=watched
            )

        self._jira_sync_started_mono = time.monotonic()
        self._jira_thread = threading.Thread(target=work, daemon=True)
        self._jira_thread.start()

    def _poll_jira_sync(self):
        """Apply a finished background sync. Returns True when it applied."""
        result = self._jira_result
        if result is None or self.searching or self.jira is None:
            return False
        self._jira_result = None
        watched = list(self.jira.pins["watched"])
        now = time.time()
        keep = self._jira_cursor_key()
        before = self.jira.cache["issues"]
        cache, new_ghosts, summary = _jira.apply_sync_result(
            self.jira.cache, result, now, watched=watched,
            protected=self._jira_protected_keys(), session=self.jira_ghosts_session,
            ttl_mins=self.jira_ghost_ttl, done_days=self.jira_done_days,
        )
        self.jira.cache = cache
        pins, _dropped = _jira.prune_jira_pins(self.jira.pins, cache, now)
        if self._jira_pins_signature(pins) != self._jira_pins_signature(self.jira.pins):
            self.jira.pins = pins
            _jira.save_jira_pins(self.jobs_dir, pins)
        self.jira_ghosts_session = (
            set(self.jira_ghosts_session) | set(new_ghosts)
        ) & set(cache.get("ghosts") or {})
        if result.get("ok"):
            self.jira_synced_mono = time.monotonic()
        self.jira_error = _jira.error_status_text(cache.get("error"), now)
        self._recompute_jira_links()
        if result.get("ok") and self.jira_notify:
            keys = set(watched) | self._jira_protected_keys()
            items = _jira.notifications_for(before, cache["issues"], keys)
            deliver, self._jira_notified = _jira.throttle_notifications(
                items, self._jira_notified or {}, now
            )
            self._jira_notify(deliver)
        if self.tab == TAB_JIRA and not self.zombie_mode:
            self._rebuild_rows()
            self._jira_select_key(keep)
        if self._jira_announce:
            self._jira_announce = False
            self.flash_msg = summary
        return True

    def _jira_notify(self, items):
        notifier = self._jira_notifier or _deliver_jira_notification
        for key, text in items:
            issue = self.jira.cache["issues"].get(key) or {}
            notifier(
                _jira.notification_title(key, text), issue.get("summary", ""),
                issue.get("url", ""),
            )

    @staticmethod
    def _jira_pins_signature(pins):
        return (
            list(pins.get("pinned") or []), list(pins.get("current") or []),
            list(pins.get("active") or []),
            list(pins.get("watched") or []), dict(pins.get("seen") or {}),
        )

    def _jira_visible_columns(self):
        return self.jira_board["columns"] if self.jira_board else []

    def _jira_expanded_lines(self, card, width):
        memo = self._jira_render_memo
        key = (card["key"], width, card.get("updated"))
        if memo is not None and key in memo:
            return memo[key]
        lines = _jira.render_wiki_lines(card.get("description"), width)
        if memo is not None:
            memo[key] = lines
        return lines

    def _jira_two_line(self, layout):
        return self.jira_card_lines == 2 or not layout.meta_inline

    def _jira_row_height(self, row):
        if row.kind == "header":
            return 1
        layout = _jira.row_layout(self.scr.getmaxyx()[1], self.jira_key_w)
        height = 2 if self._jira_two_line(layout) else 1
        card = row.card
        if card["key"] in self.jira_expanded:
            w = self.scr.getmaxyx()[1]
            n = len(self._jira_expanded_lines(card, w - 1 - self._jira_summary_x()))
            height += min(n, _jira.JIRA_EXPAND_LINES)
            if n > _jira.JIRA_EXPAND_LINES:
                height += 1
        return height

    def _jira_summary_x(self):
        return _jira.row_layout(self.scr.getmaxyx()[1], self.jira_key_w).summary_x

    def _jira_scroll_into_view(self, avail):
        rows = self.jira_rows
        cursor = max(0, min(self.jira_cursor, len(rows) - 1)) if rows else 0
        scroll = min(max(0, self.jira_scroll), cursor)
        heights = [self._jira_row_height(r) for r in rows]
        while scroll < cursor and sum(heights[scroll:cursor + 1]) > avail:
            scroll += 1
        self.jira_scroll = scroll

    @staticmethod
    def _jira_tone_styles():
        pairs = {"red": C_RED, "yellow": C_YELLOW, "green": C_GREEN}
        styles = {}
        for name, tone in _jira.JIRA_TONES.items():
            attr = (curses.A_BOLD if tone.bold else 0) | (curses.A_DIM if tone.dim else 0)
            if tone.color:
                attr |= curses.color_pair(pairs[tone.color])
            styles[name] = attr
        styles["underline"] = curses.A_UNDERLINE
        return styles

    @staticmethod
    def _review_tone_styles():
        return {
            "add": curses.color_pair(C_GREEN),
            "del": curses.color_pair(C_RED),
            "hunk": curses.color_pair(C_CYAN),
            "thread": curses.color_pair(C_CYAN) | curses.A_BOLD,
            "emphasis": curses.A_BOLD,
            "muted": curses.A_DIM | curses.color_pair(C_DIM),
            "ci.pass": curses.color_pair(C_GREEN),
            "ci.pending": curses.color_pair(C_YELLOW),
            "": 0,
        }

    def _jira_draw_segments(self, y, x, segments, base_attr, width, styles=None):
        styles = styles if styles is not None else self._jira_tone_styles()
        used = 0
        for text, style in segments:
            room = width - used
            if room <= 0:
                break
            shown = text if _jira.text_width(text) <= room else _jira.fit(text, room)
            self._safe_addstr(y, x + used, shown, base_attr | styles.get(style, 0))
            used += _jira.text_width(shown)

    def _jira_draw_card_line(self, y, x, segments, base_attr, width):
        """Whole line in one call, then toned segments overdrawn in place."""
        self._safe_addstr(y, x, "".join(t for t, _ in segments), base_attr)
        styles = self._jira_tone_styles()
        used = 0
        for text, tone in segments:
            if used >= width:
                break
            if tone:
                self._safe_addstr(y, x + used, text, base_attr | styles.get(tone, 0))
            used += _jira.text_width(text)

    def _draw_jira(self, h, w):
        lay = self._layout()
        rows = self.jira_rows
        self.jira_hits = []
        if not rows:
            state = self._jira_state()
            if state == "nocreds":
                msg = "No Jira credentials — press Enter to set JIRA_EMAIL / JIRA_API_TOKEN"
                note = "(saved to .env)"
                if display_width(f" {msg} {note}") < w:
                    msg = f"{msg} {note}"
                else:
                    self._safe_addstr(lay.rows_y + 1, 0, f" {note}", curses.A_DIM)
            elif state == "syncing":
                started = self._jira_sync_started_mono
                elapsed = int(time.monotonic() - started) if started is not None else 0
                msg = "Syncing your tickets…" + (f" {elapsed}s" if elapsed >= 2 else "")
            elif state == "filtered":
                msg = "No tickets match — Esc clears the filter"
            else:
                msg = "No tickets assigned to you — W watches one by key, r syncs again"
            self._safe_addstr(lay.rows_y, 0, " " + msg, curses.A_DIM)
            return
        layout = _jira.row_layout(w, self.jira_key_w)
        avail = h - lay.rows_y - 1
        now = time.time()
        dim = curses.A_DIM
        heads = [("KEY", layout.key_x), ("SUMMARY", layout.summary_x)]
        if layout.type_x is not None:
            if layout.meta_inline:
                heads.append(("T", layout.type_x))
                heads.append(("PRIORITY", layout.prio_x))
                heads.append(("REPORTER", layout.reporter_x))
                heads.append(("FILED", layout.filed_x + _jira.FILED_W - 5))
            else:
                heads.append(("TP" if layout.tp_merged else "T P", layout.type_x))
        if layout.age_x is not None:
            heads.append(("UPD", layout.age_x + _jira.AGE_W - 3))
        heads.append(("LINKS", layout.links_x))
        for text, x in heads:
            self._safe_addstr(lay.header_y, x, text, dim)
        self._safe_addstr(lay.sep_y, 0, "─" * (w - 1), dim)
        position = f" {self.jira_cursor + 1}/{len(rows)} "
        self._safe_addstr(lay.sep_y, max(0, w - 1 - len(position)), position, dim)
        self._jira_scroll_into_view(avail)
        hits = []
        limit = lay.rows_y + avail
        y = lay.rows_y
        for ri in range(self.jira_scroll, len(rows)):
            if y >= limit:
                break
            row = rows[ri]
            is_cursor = ri == self.jira_cursor
            hollow = is_cursor and Dashboard._hollow_cursor(self)
            is_cursor = is_cursor and not hollow
            if row.kind == "header":
                segs = _jira.header_segments(row.group, w)
                self._jira_draw_card_line(
                    y, 0, segs, curses.A_REVERSE if is_cursor else 0, w - 1
                )
                if hollow:
                    self._safe_addstr(y, 1, HOLLOW_CURSOR_GLYPH, curses.A_BOLD)
                hits.append((y, y + 1, 0, w, "header", ri))
                y += 1
                continue
            card = row.card
            height = self._jira_row_height(row)
            attr = curses.A_REVERSE if is_cursor else (
                curses.A_DIM if card.get("ghost") else 0
            )
            wrap = self._jira_two_line(layout)
            segs = _jira.row_segments(
                row, layout, selected=card["key"] in self.selected, now=now,
                stale_days=self.jira_stale_days, wrap=wrap,
            )
            self._jira_draw_card_line(y, 0, segs, attr, w - 1)
            if hollow and card["key"] not in self.selected:
                self._safe_addstr(y, 2, HOLLOW_CURSOR_GLYPH, curses.A_BOLD)
            links = card.get("links") or {}
            cell = "".join(t for t, _ in _jira.links_cell(links, layout.links_w))
            if links.get("prs") and not layout.compact_links:
                label, url = links["prs"][0]
                pos = cell.find(label)
                if pos >= 0:
                    x = layout.links_x + _jira.text_width(cell[:pos])
                    hits.append((y, y + 1, x, x + _jira.text_width(label), "pr", url))
            if links.get("jobs", 0) > 0:
                token = "⚙%d%s" % (links["jobs"], "!" if links.get("blocked") else "")
                pos = cell.find(token)
                if pos >= 0:
                    x = layout.links_x + _jira.text_width(cell[:pos])
                    hits.append((y, y + 1, x, x + _jira.text_width(token), "jobs", ri))
            y_next = y + 1
            if wrap:
                split = _jira.summary_split(card, layout.summary_w, wrap)
                if y_next < limit:
                    self._jira_draw_card_line(
                        y_next, 0,
                        _jira.line2_segments(card, layout, split.remainder, now),
                        curses.A_DIM | (curses.A_REVERSE if is_cursor else 0), w - 1,
                    )
                y_next += 1
            if card["key"] in self.jira_expanded:
                desc_w = w - 1 - layout.summary_x
                desc_attr = curses.A_DIM | (curses.A_REVERSE if is_cursor else 0)
                rendered = self._jira_expanded_lines(card, desc_w)
                shown = rendered[:_jira.JIRA_EXPAND_LINES]
                for li, segments in enumerate(shown):
                    if y_next + li >= limit:
                        break
                    self._safe_addstr(y_next + li, 0, " " * (w - 1), desc_attr)
                    self._jira_draw_segments(
                        y_next + li, layout.summary_x, segments, desc_attr, desc_w
                    )
                if len(rendered) > len(shown) and y_next + len(shown) < limit:
                    self._safe_addstr(
                        y_next + len(shown), 0, " " * (w - 1), desc_attr
                    )
                    self._safe_addstr(
                        y_next + len(shown), layout.summary_x,
                        _jira.fit("… (Enter for the full ticket)", desc_w), desc_attr,
                    )
                hits.append((y_next, y + height, 0, w, "desc", ri))
            hits.append((y, y + height, 0, w, "ticket", ri))
            y += height
        self.jira_hits = hits

    def _jira_title_counts(self):
        board = self.jira_board
        if not board or not board["total"]:
            return " No tickets"
        parts = [f"{board['total']} tickets"]
        for col_id, label in (("progress", "in progress"), ("blocked", "blocked")):
            n = board["counts"].get(col_id, 0)
            if n and col_id not in self.jira.hidden:
                parts.append(f"{n} {label}")
        return " " + " · ".join(parts)

    def _jira_title_opts(self):
        return f"  sort:{self.jira_sort}" + self._jira_sync_opts()

    def _jira_sync_opts(self):
        cache = self.jira.cache if self.jira else {}
        synced = cache.get("synced_at")
        cached = (
            f" (cached {_jira.age_text(synced, time.time())} ago)"
            if synced else ""
        )
        wait = self._jira_backoff_secs()
        retry = f" · retry in {wait}s" if wait else (" · retry: r" if self._jira_auth_blocked() else "")
        if self._jira_sync_in_flight():
            return "  syncing…" + cached
        if self.jira_synced_mono is not None:
            ago = int(time.monotonic() - self.jira_synced_mono)
            return f"  synced {ago}s ago" + retry
        if synced:
            return f"  cached {_jira.age_text(synced, time.time())} ago" + retry
        return "  not synced" + retry

    def _jira_auth_blocked(self):
        cache = self.jira.cache if self.jira else {}
        return (cache.get("error") or {}).get("kind") == "auth"

    def _jira_backoff_secs(self):
        cache = self.jira.cache if self.jira else {}
        return _jira.backoff_seconds(cache.get("error"), time.time())

    def _jira_cache_is_stale(self):
        if self.jira is None or self.jira_synced_mono is not None or self._jira_sync_in_flight():
            return False
        synced = _jira.parse_jira_time(self.jira.cache.get("synced_at"))
        every = _jira.jira_refresh_secs()
        return bool(every and synced is not None and time.time() - synced > 2 * every)

    def _jira_state(self):
        if self.jira_rows:
            return "board"
        if self.jira is None or self.jira.client is None:
            return "nocreds"
        if self.search:
            return "filtered"
        if self._jira_sync_in_flight() and not self.jira.cache["issues"]:
            return "syncing"
        return "empty"

    def _jira_cursor_row(self):
        rows = self.jira_rows
        if not rows or not 0 <= self.jira_cursor < len(rows):
            return None
        return rows[self.jira_cursor]

    def _jira_cursor_card(self):
        row = self._jira_cursor_row()
        return row.card if row is not None else None

    def _jira_cursor_key(self):
        card = self._jira_cursor_card()
        return card["key"] if card else None

    def _jira_build_list(self):
        board = self.jira_board
        columns = board["columns"] if board else []
        self.jira_groups = _jira.build_groups(
            board, time.time(), self.jira_stale_days
        ) if board else []
        self.jira_rows = _jira.flatten_rows(self.jira_groups)
        longest = max(
            (len(card["key"]) for col in columns for card in col["cards"]), default=0
        )
        self.jira_key_w = max(8, min(14, longest))

    def _jira_select_key(self, key):
        if key:
            for ri, row in enumerate(self.jira_rows):
                if row.kind == "ticket" and row.card["key"] == key:
                    self.jira_cursor = ri
                    return
            for ri, row in enumerate(self.jira_rows):
                if row.kind == "header" and any(c["key"] == key for c in row.group.cards):
                    self.jira_cursor = ri
                    return
        self._jira_clamp()

    def _jira_select_group(self, group_id):
        for ri, row in enumerate(self.jira_rows):
            if row.kind == "header" and row.group.id == group_id:
                self.jira_cursor = ri
                return
        self._jira_clamp()

    def _jira_clamp(self):
        n = len(self.jira_rows)
        self.jira_cursor = max(0, min(self.jira_cursor, n - 1)) if n else 0
        self.jira_scroll = max(0, min(self.jira_scroll, self.jira_cursor))

    def _jira_at_top(self):
        return self.jira_cursor == 0

    def _jira_move(self, delta):
        if not self.jira_rows:
            return
        self.jira_cursor = max(0, min(len(self.jira_rows) - 1, self.jira_cursor + delta))

    def _jira_move_group(self, delta):
        rows = self.jira_rows
        order = range(self.jira_cursor + 1, len(rows)) if delta > 0 \
            else range(self.jira_cursor - 1, -1, -1)
        for ri in order:
            if rows[ri].kind == "header":
                self.jira_cursor = ri
                return

    def _jira_right(self):
        row = self._jira_cursor_row()
        if row is None:
            return
        if row.group.folded:
            self._jira_fold(False)
        elif row.kind == "header":
            self._jira_move(1)

    def _jira_left(self):
        key = self._jira_cursor_key()
        if key in self.jira_expanded:
            self.jira_expanded.discard(key)
        else:
            self._jira_fold(True)

    def _jira_targets(self):
        """Selected cards in list order, else the card under the cursor."""
        if self.selected:
            return [
                card for group in self.jira_groups
                for card in group.cards if card["key"] in self.selected
            ]
        card = self._jira_cursor_card()
        return [card] if card else []

    def _jira_toggle_select(self):
        key = self._jira_cursor_key()
        if key:
            self.selected.symmetric_difference_update({key})

    def _jira_pin_tier(self, key):
        return _jira.pin_tier(self.jira.pins, key)

    def _commit_jira_pins(self, pinned, current, active=None):
        keep = self._jira_cursor_key()
        pins = dict(self.jira.pins)
        if active is None:
            active = pins.get("active") or []
        pins["pinned"], pins["current"], pins["active"] = pinned, current, active
        self.jira.pins = pins
        _jira.save_jira_pins(self.jobs_dir, pins)
        self.selected.clear()
        self._rebuild_rows()
        self._jira_select_key(keep)

    def _jira_target_keys(self):
        return [c["key"] for c in self._jira_targets()]

    def _action_jira_current(self):
        targets = self._jira_target_keys()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        current, on, off = self._toggle_urls(self.jira.pins["current"], targets)
        self._commit_jira_pins(list(self.jira.pins["pinned"]), current)
        if on and off:
            self.flash_msg = f"Marked {on} current, unmarked {off}"
        elif on:
            self.flash_msg = f"Marked {on} as current"
        else:
            self.flash_msg = f"Unmarked {off} current"

    def _action_jira_active(self):
        targets = self._jira_target_keys()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        active, on, off = self._toggle_urls(
            self.jira.pins.get("active") or [], targets
        )
        pinned = list(self.jira.pins["pinned"])
        current = list(self.jira.pins["current"])
        for key in targets:
            if key in active:
                if key not in pinned:
                    pinned.append(key)
                if key not in current:
                    current.append(key)
        self._commit_jira_pins(pinned, current, active)
        if on and off:
            self.flash_msg = f"Marked {on} active, unmarked {off}"
        elif on:
            self.flash_msg = f"Marked {on} as active"
        else:
            self.flash_msg = f"Unmarked {off} active"

    def _action_jira_pin(self):
        targets = self._jira_target_keys()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        pinned, on, off = self._toggle_urls(self.jira.pins["pinned"], targets)
        self._commit_jira_pins(pinned, list(self.jira.pins["current"]))
        if on and off:
            self.flash_msg = f"Pinned {on}, unpinned {off} ticket(s)"
        elif on:
            self.flash_msg = f"Pinned {on} ticket(s) — moved to top"
        else:
            self.flash_msg = f"Unpinned {off} ticket(s)"

    def _action_jira_tier(self, delta):
        targets = self._jira_target_keys()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        pinned, current, active = (
            list(self.jira.pins["pinned"]), list(self.jira.pins["current"]),
            list(self.jira.pins.get("active") or []),
        )
        changed = Counter()
        for key in targets:
            old = self._jira_pin_tier(key)
            new = max(0, min(3, old + delta))
            if new == old:
                continue
            if new >= 1 and key not in pinned:
                pinned.append(key)
            if new == 0 and key in pinned:
                pinned.remove(key)
            if new >= 2 and key not in current:
                current.append(key)
            if new < 2 and key in current:
                current.remove(key)
            if new == 3 and key not in active:
                active.append(key)
            if new < 3 and key in active:
                active.remove(key)
            changed[self.TIER_NAMES[new]] += 1
        if not changed:
            edge = 3 if delta > 0 else 0
            self.flash_msg = f"Already {self.TIER_NAMES[edge]}"
            return
        self._commit_jira_pins(pinned, current, active)
        verb = "Promoted" if delta > 0 else "Demoted"
        summary = ", ".join(f"{n} to {tier}" for tier, n in changed.items())
        self.flash_msg = f"{verb} {summary}"
