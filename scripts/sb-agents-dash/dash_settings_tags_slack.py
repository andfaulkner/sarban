# Part of scripts/sb-agents-dash.py: tag colours and icons, review channels, Slack sign-in.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashSettingsTagsSlackMixin:
    def _settings_tag_colours(self):
        registry = set(_helper.load_categories())
        detected = {r.get("category", "") for r in self.rows if r.get("category")}
        all_tags = registry | detected
        if not all_tags:
            self.flash_msg = "No tags found"
            return
        defaults = sorted(t for t in all_tags if t in _DEFAULT_CATEGORY_COLORS)
        others = sorted(t for t in all_tags if t not in _DEFAULT_CATEGORY_COLORS)
        # Build display list: defaults, separator, others. Each entry is
        # either ("tag", name) or ("sep", label).
        items = [("tag", t) for t in defaults]
        if defaults and others:
            items.append(("sep", "Other tags"))
        items += [("tag", t) for t in others]
        # Selectable indices (skip separators)
        selectable = [i for i, (kind, _) in enumerate(items) if kind == "tag"]
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Tag colours", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            avail = h - 5
            scroll = max(0, selectable[sel] - avail + 1)
            for vi in range(min(avail, len(items) - scroll)):
                i = scroll + vi
                if i >= len(items):
                    break
                kind, val = items[i]
                if kind == "sep":
                    put(
                        3 + vi, 2, f"── {val} ──",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                    continue
                tag = val
                cp = CATEGORY_COLORS.get(tag)
                is_customised = tag not in _DEFAULT_CATEGORY_COLORS or CATEGORY_COLORS.get(tag) != _DEFAULT_CATEGORY_COLORS.get(tag)
                color_name = COLOR_PAIR_TO_NAME.get(cp, "default")
                marker = " *" if is_customised and cp is not None else ""
                row_attr = curses.A_REVERSE if i == selectable[sel] else 0
                tag_display = f" [{tag}]"
                put(3 + vi, 2, tag_display, row_attr)
                swatch_x = 2 + len(tag_display) + 2
                if cp is not None:
                    swatch_attr = curses.color_pair(cp)
                    if cp not in BACKGROUND_PAIRS:
                        swatch_attr |= curses.A_BOLD
                    put(3 + vi, swatch_x, f"■ {color_name}{marker}", swatch_attr)
                else:
                    put(
                        3 + vi, swatch_x, f"  default",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
            put(
                h - 1, 0,
                " ↑/↓=navigate  Enter=change colour  Esc/q=back",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(selectable), avail)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                _, tag = items[selectable[sel]]
                self._pick_tag_colour(tag)
            elif ch == ord("q"):
                return

    def _pick_tag_colour(self, tag):
        names = list(COLOR_CHOICES.keys()) + ["default"]
        pairs = list(COLOR_CHOICES.values()) + [None]
        current = CATEGORY_COLORS.get(tag)
        sel = 0
        for i, cp in enumerate(pairs):
            if cp == current:
                sel = i
                break
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, f" Colour for [{tag}]", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            x = 3
            for i, (name, cp) in enumerate(zip(names, pairs)):
                label = f" {i + 1}:{name} "
                if i == sel:
                    attr = curses.A_REVERSE
                elif cp is not None:
                    attr = curses.color_pair(cp)
                    if cp not in BACKGROUND_PAIRS:
                        attr |= curses.A_BOLD
                else:
                    attr = curses.color_pair(C_DIM) | curses.A_DIM
                put(3, x, label, attr)
                x += len(label) + 1
            preview_cp = pairs[sel]
            preview_attr = 0
            if preview_cp is not None:
                preview_attr = curses.color_pair(preview_cp)
                if preview_cp not in BACKGROUND_PAIRS:
                    preview_attr |= curses.A_BOLD
            put(5, 3, f"[{tag}]", preview_attr)
            put(5, 3 + len(tag) + 3, f" preview", curses.color_pair(C_DIM) | curses.A_DIM)
            put(
                h - 1, 0,
                " ←/→=navigate  1-9=pick  Enter=confirm  Esc=cancel",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == curses.KEY_RIGHT:
                sel = min(sel + 1, len(names) - 1)
            elif ch == curses.KEY_LEFT:
                sel = max(sel - 1, 0)
            elif ch == curses.KEY_HOME:
                sel = 0
            elif ch == curses.KEY_END:
                sel = len(names) - 1
            elif ord("1") <= ch <= ord("9"):
                idx = ch - ord("1")
                if idx < len(names):
                    sel = idx
            elif ch in (10, curses.KEY_ENTER):
                chosen_cp = pairs[sel]
                if chosen_cp is None:
                    CATEGORY_COLORS.pop(tag, None)
                else:
                    CATEGORY_COLORS[tag] = chosen_cp
                overrides = {
                    k: v for k, v in CATEGORY_COLORS.items()
                    if _DEFAULT_CATEGORY_COLORS.get(k) != v
                }
                _save_tag_colors(overrides)
                self.flash_msg = f"[{tag}] colour set to {names[sel]}"
                return
            elif ch == ord("q"):
                return

    def _settings_tag_icons(self):
        registry = set(_helper.load_categories())
        detected = {r.get("category", "") for r in self.rows if r.get("category")}
        all_tags = registry | detected | set(TAG_ICONS)
        if not all_tags:
            self.flash_msg = "No tags found"
            return
        defaults = sorted(t for t in all_tags if t in _DEFAULT_TAG_ICONS)
        others = sorted(t for t in all_tags if t not in _DEFAULT_TAG_ICONS)
        items = [("tag", t) for t in defaults]
        if defaults and others:
            items.append(("sep", "Other tags"))
        items += [("tag", t) for t in others]
        selectable = [i for i, (kind, _) in enumerate(items) if kind == "tag"]
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Tag icons", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            avail = h - 5
            scroll = max(0, selectable[sel] - avail + 1)
            for vi in range(min(avail, len(items) - scroll)):
                i = scroll + vi
                kind, val = items[i]
                if kind == "sep":
                    put(3 + vi, 2, f"── {val} ──", dim)
                    continue
                tag = val
                icon = TAG_ICONS.get(tag, "")
                is_customised = icon != _DEFAULT_TAG_ICONS.get(tag, "")
                marker = " *" if is_customised else ""
                row_attr = curses.A_REVERSE if i == selectable[sel] else 0
                tag_display = f" [{tag}]"
                put(3 + vi, 2, tag_display, row_attr)
                icon_x = 2 + len(tag_display) + 2
                if icon:
                    put(3 + vi, icon_x, icon_cell(icon), 0)
                    put(
                        3 + vi, icon_x + 3,
                        f"{EMOJI_NAMES.get(icon_cell(icon), '')}{marker}", 0,
                    )
                else:
                    put(3 + vi, icon_x, f"  (none){marker}", dim)
            put(
                h - 1, 0,
                " ↑/↓=navigate  Enter=change icon  Esc/q=back",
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
            if (nav := menu_nav(ch, sel, len(selectable), avail)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                _, tag = items[selectable[sel]]
                self._pick_tag_icon(tag)
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _pick_tag_icon(self, tag):
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        header_attr = curses.color_pair(C_CYAN) | curses.A_BOLD
        current = icon_cell(TAG_ICONS.get(tag, ""))
        filter_text = ""
        flat = []
        cursor = 0

        def rebuild(keep_current):
            needle = filter_text.lower()
            sections = [("None", [("", "none")])]
            for section, entries in EMOJI_PALETTE:
                matched = [e for e in entries if needle in e[1].lower()]
                if matched:
                    sections.append((section, matched))
            items = [(sec, e) for sec, entries in sections for e in entries]
            idx = 0
            if keep_current:
                for i, (_, (emoji, _name)) in enumerate(items):
                    if emoji and emoji == current:
                        idx = i
                        break
            return sections, items, idx

        sections, flat, cursor = rebuild(True)
        while True:
            h, w, put = self._menu_frame()
            cols = max(1, (w - 4) // 4)
            put(0, 0, f" Icon for [{tag}]", curses.A_BOLD)
            if filter_text:
                put(1, 0, f" filter: {filter_text}")
            else:
                put(1, 0, " filter: (type to filter)", dim)
            put(2, 0, "─" * min(w, 50), curses.A_DIM)

            lines = []
            cursor_line = 0
            flat_i = 0
            for section, entries in sections:
                lines.append(("hdr", section))
                for start in range(0, len(entries), cols):
                    chunk = list(range(flat_i + start, flat_i + min(start + cols, len(entries))))
                    if cursor in chunk:
                        cursor_line = len(lines)
                    lines.append(("cells", chunk))
                flat_i += len(entries)

            top = 3
            avail = max(1, h - top - 2)
            scroll = 0
            if cursor_line >= avail:
                scroll = cursor_line - avail + 1
            for vi, (kind, val) in enumerate(lines[scroll:scroll + avail]):
                y = top + vi
                if kind == "hdr":
                    put(y, 1, f" {val} ", header_attr)
                    continue
                for col, fi in enumerate(val):
                    emoji = flat[fi][1][0]
                    cell = icon_cell(emoji) if emoji else "--"
                    attr = curses.A_REVERSE if fi == cursor else 0
                    put(y, 2 + col * 4, cell, attr)

            put(h - 2, 1, f" {flat[cursor][1][1]}", curses.A_BOLD)
            put(
                h - 1, 0,
                " ←/→/↑/↓=navigate  type=filter  Enter=confirm  Esc=back",
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    if filter_text:
                        filter_text = ""
                        sections, flat, cursor = rebuild(False)
                        continue
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == curses.KEY_RIGHT:
                cursor = (cursor + 1) % len(flat)
            elif ch == curses.KEY_LEFT:
                cursor = (cursor - 1) % len(flat)
            elif ch == curses.KEY_DOWN:
                cursor = min(cursor + cols, len(flat) - 1)
            elif ch == curses.KEY_UP:
                cursor = max(cursor - cols, 0)
            elif ch == curses.KEY_SF:
                cursor = min(cursor + cols * JUMP_ROWS, len(flat) - 1)
            elif ch == curses.KEY_SR:
                cursor = max(cursor - cols * JUMP_ROWS, 0)
            elif ch == curses.KEY_NPAGE:
                cursor = min(cursor + cols * avail, len(flat) - 1)
            elif ch == curses.KEY_PPAGE:
                cursor = max(cursor - cols * avail, 0)
            elif ch == curses.KEY_HOME:
                cursor = 0
            elif ch == curses.KEY_END:
                cursor = len(flat) - 1
            elif ch in (10, curses.KEY_ENTER):
                chosen, name = flat[cursor][1]
                TAG_ICONS[tag] = chosen
                _save_tag_icons({
                    k: v for k, v in TAG_ICONS.items()
                    if _DEFAULT_TAG_ICONS.get(k, "") != v
                })
                self.flash_msg = f"[{tag}] icon set to {name}"
                return
            elif ch in (curses.KEY_BACKSPACE, 127, 8):
                if filter_text:
                    filter_text = filter_text[:-1]
                    sections, flat, cursor = rebuild(False)
            elif 32 <= ch < 127:
                filter_text += chr(ch)
                sections, flat, cursor = rebuild(False)

    def _settings_review_channels_value(self):
        prefs = _load_dash_prefs()
        channels, _ = review_channel_config(prefs)
        text = ", ".join(channels) or "none"
        if not isinstance(prefs.get(REVIEW_CHANNELS_PREF), list):
            text += " (from .env)"
        return text[:60]

    def _fetch_slack_channel_dir(self):
        """(channels, err); stashes token/identity for the enrichment thread."""
        token, err = slack_token()
        if not token:
            return [], err
        store = load_review_store()
        try:
            err = _ensure_identity(store, token, "", slack_api_get)
            if err:
                return [], err
            channels, err = list_slack_channels(store, token)
        except Exception as exc:  # noqa: BLE001 - network/URL errors become a status line
            return [], _first_line(exc, "slack unreachable")
        ident = store.get("identity") or {}
        self._slack_fetch_ident = {
            "token": token, "user_id": ident.get("user_id", ""),
            "team_id": ident.get("team_id", ""),
        }
        return channels, err

    def _start_channel_enrichment(self, cache):
        """Background activity enrichment of a directory snapshot; one thread at a time."""
        thread = getattr(self, "_channel_enrich_thread", None)
        ident = getattr(self, "_slack_fetch_ident", None)
        if (thread is not None and thread.is_alive()) or not ident or not cache["channels"]:
            return
        snapshot = copy.deepcopy(cache)
        snapshot["team_id"] = ident["team_id"]
        slot = {"done": 0, "total": len(snapshot["channels"]), "result": None}
        self._channel_enrich = slot

        def progress(done, total):
            slot["done"], slot["total"] = done, total

        def run():
            try:
                enrich_channel_activity(
                    snapshot, ident["token"], ident["user_id"], progress=progress,
                )
                if load_channel_dir().get("user_id") == snapshot.get("user_id"):
                    save_channel_dir(snapshot)
            except Exception:  # noqa: BLE001 - enrichment is best-effort
                pass
            slot["result"] = snapshot

        self._channel_enrich_thread = threading.Thread(target=run, daemon=True)
        self._channel_enrich_thread.start()

    def _settings_review_channels(self):
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        selected = list(review_channel_config()[0])
        filter_text = ""
        cursor = 0
        changed = False
        relocate = None
        cache = load_channel_dir()
        if cache["fetched_at"] is None:
            self._slack_channel_dir = None
        elif getattr(self, "_slack_channel_dir", "") is not None:
            self._slack_channel_dir = (cache["channels"], "")
        sort_mode = _load_dash_prefs().get(REVIEW_CHANNEL_SORT_PREF)
        if sort_mode not in REVIEW_CHANNEL_SORTS:
            sort_mode = REVIEW_CHANNEL_SORTS[0]

        def save():
            prefs = _load_dash_prefs()
            prefs[REVIEW_CHANNELS_PREF] = selected
            _save_dash_prefs(prefs)

        while True:
            if getattr(self, "_slack_channel_dir", None) is None:
                _h, _w, put = self._menu_frame(rows=7)
                put(0, 0, " Slack review channels", curses.A_BOLD)
                put(2, 1, "Loading Slack channels…", dim)
                self.scr.refresh()
                fetched, fetch_err = self._fetch_slack_channel_dir()
                self._slack_channel_dir = (fetched, fetch_err)
                if not fetch_err:
                    ident = getattr(self, "_slack_fetch_ident", {})
                    old = {c["id"]: c for c in cache["channels"]}
                    for chan in fetched:
                        prev = old.get(chan["id"], {})
                        chan["last_read"] = prev.get("last_read")
                        chan["own_last_ts"] = prev.get("own_last_ts")
                    cache = {
                        **empty_channel_dir(), "fetched_at": time.time(),
                        "user_id": ident.get("user_id", ""), "team_id": ident.get("team_id", ""),
                        "channels": fetched, "enriched_at": cache["enriched_at"],
                        "activity_sources": cache["activity_sources"],
                    }
                    save_channel_dir(cache)
                    self._start_channel_enrichment(cache)
            dir_err = self._slack_channel_dir[1]
            slot = getattr(self, "_channel_enrich", None)
            thread = getattr(self, "_channel_enrich_thread", None)
            enriching = thread is not None and thread.is_alive()
            if slot and slot["result"] is not None and not enriching:
                done_cache, slot["result"] = slot["result"], None
                if done_cache.get("user_id") == cache.get("user_id"):
                    fresh = {c["id"]: c for c in done_cache["channels"]}
                    for chan in cache["channels"]:
                        src = fresh.get(chan["id"])
                        if src:
                            chan["last_read"] = src.get("last_read")
                            chan["own_last_ts"] = src.get("own_last_ts")
                    cache["enriched_at"] = done_cache["enriched_at"]
                    cache["activity_sources"] = done_cache["activity_sources"]
                    save_channel_dir(cache)
            directory = cache["channels"]
            by_name = {c["name"]: c for c in directory}
            by_id = {c["id"]: c for c in directory}

            def entry(name, info):
                return {**(info or {}), "name": name, "_info": info}

            def haystack(e):
                return f"{e['name']} {e.get('id', '')}"

            chosen_entries = [
                entry(name, by_name.get(name) or by_id.get(name)) for name in selected
            ]
            rest_entries = [
                entry(info["name"], info) for info in directory
                if info["name"] not in selected and info["id"] not in selected
            ]
            rows = [
                (e["name"], True, e["_info"]) for e in filter_review_channels(
                    sort_review_channels(chosen_entries, sort_mode), filter_text, haystack)
            ] + [
                (e["name"], False, e["_info"]) for e in filter_review_channels(
                    sort_review_channels(rest_entries, sort_mode), filter_text, haystack)
            ]
            cursor = max(0, min(cursor, len(rows) - 1))
            if relocate is not None:
                for i, row in enumerate(rows):
                    if row[0] == relocate:
                        cursor = i
                        break
                relocate = None

            h, w, put = self._menu_frame()
            put(0, 0, " Slack review channels", curses.A_BOLD)
            filter_line = f" filter: {filter_text}" if filter_text else " filter: (type to filter)"
            put(1, 0, filter_line, 0 if filter_text else dim)
            put(1, len(filter_line) + 2, f"sort: {sort_mode} (Tab)", dim)
            put(2, 0, "─" * min(w, 50), curses.A_DIM)
            avail = max(1, h - 5)
            scroll = max(0, cursor - avail + 1)
            for vi, (name, checked, info) in enumerate(rows[scroll:scroll + avail]):
                i = scroll + vi
                label = f" [{'✓' if checked else ' '}] {name} "
                put(
                    3 + vi, 0, label, curses.A_REVERSE if i == cursor else 0,
                )
                if info:
                    note = info["id"] + (" private" if info["is_private"] else "")
                    activity = channel_activity(info)
                    if activity:
                        note += f" · {activity[0]} {_helper.format_age_fine(activity[1])}"
                elif not dir_err:
                    note = "not in your Slack channel list"
                else:
                    note = ""
                if note:
                    put(3 + vi, len(label) + 1, note, dim)
            if dir_err:
                status = f" slack: {dir_err}"
            else:
                status = f" {len(selected)} selected · {len(directory)} channels you're in"
                if cache["fetched_at"]:
                    status += f" · fetched {_helper.format_age_fine(cache['fetched_at'])} ago"
                if enriching:
                    status += f" · activity: {slot['done']}/{slot['total']}…"
                elif cache["enriched_at"]:
                    labels = [SLACK_ACTIVITY_SOURCE_LABELS.get(s, s)
                              for s in cache["activity_sources"]]
                    status += f" · activity from: {', '.join(labels) or 'updated/created only'}"
            put(h - 2, 0, status, dim)
            needs_signin = dir_err in (SLACK_NO_TOKEN, SLACK_TOKEN_EXPIRED)
            enter_hint = "Enter=sign in" if needs_signin and not rows else "Space/Enter=toggle"
            put(
                h - 1, 0,
                f" ↑/↓=navigate  {enter_hint}  type=filter (fuzzy)  Tab=sort"
                "  +=add by name/ID  Ctrl-R=refetch  Esc=back"
                + ("  Ctrl-L=sign in" if needs_signin else ""),
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    if filter_text:
                        filter_text = ""
                        continue
                    break
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, cursor, len(rows), avail)) is not None:
                cursor = nav
            elif ch == 18:
                self._slack_channel_dir = None
            elif ch == 9:
                relocate = rows[cursor][0] if rows else None
                sort_mode = REVIEW_CHANNEL_SORTS[
                    (REVIEW_CHANNEL_SORTS.index(sort_mode) + 1) % len(REVIEW_CHANNEL_SORTS)
                ]
                prefs = _load_dash_prefs()
                prefs[REVIEW_CHANNEL_SORT_PREF] = sort_mode
                _save_dash_prefs(prefs)
            elif ch == 12 and needs_signin:
                if self._settings_slack_signin():
                    cache = empty_channel_dir()
            elif ch in (10, curses.KEY_ENTER, ord(" ")):
                if not rows and needs_signin:
                    if self._settings_slack_signin():
                        cache = empty_channel_dir()
                elif rows:
                    name, checked, _info = rows[cursor]
                    if checked:
                        selected.remove(name)
                    else:
                        selected.append(name)
                    save()
                    changed = True
            elif ch == ord("+"):
                entered = self._input_prompt("Slack channel name (no #) or ID")
                for name in normalize_review_channels([entered or ""]):
                    if name not in selected:
                        selected.append(name)
                        save()
                        changed = True
            elif ch in (curses.KEY_BACKSPACE, 127, 8):
                filter_text = filter_text[:-1]
            elif 32 < ch < 127:
                filter_text += chr(ch)
        if changed:
            self.flash_msg = f"Slack review channels: {', '.join(selected) or 'none'}"
            self._fetch_prs(announce=True)

    def _settings_slack_signin(self):
        """Settings › PRs › Slack sign-in. Returns True once a working token is in place."""
        choice = self._fuzzy_pick(
            "Slack sign-in", list(SLACK_SIGNIN_CHOICES), lambda c: c[1], lambda c: c[1],
        )
        if choice is None:
            return False
        ok = self._slack_signin_claude() if choice[0] == "claude" else self._slack_signin_token()
        self._slack_signin_status = None
        if ok:
            self._slack_channel_dir = None
            clear_channel_dir()
            store = load_review_store()
            store["identity"] = {}
            save_review_store(store)
            if review_channel_config()[0]:
                self._fetch_prs(announce=True)
        return ok

    def _settings_slack_signin_value(self):
        if getattr(self, "_slack_signin_status", None) is None:
            self._slack_signin_status = SLACK_SOURCE_LABELS[slack_token_source()]
        return self._slack_signin_status

    def _slack_signin_claude(self):
        server = claude_slack_server_name()
        if not shutil.which("claude"):
            self.flash_msg = "claude not found on PATH — install Claude Code or paste a SLACK_USER_TOKEN instead"
            return False
        cmd = ["claude", "mcp", "login", server]
        failure = ""
        with self._terminal_released():
            print(f"\nSigning in to Slack through Claude Code: {' '.join(cmd)}\n"
                  "Finish in the browser; Ctrl-C cancels.\n", flush=True)
            try:
                proc = subprocess.run(
                    cmd, cwd=str(_helper.settings_root() or os.getcwd()),
                )
            except KeyboardInterrupt:
                failure = "cancelled"
            except OSError as exc:
                failure = _first_line(exc, "could not run claude")
            else:
                if proc.returncode != 0:
                    failure = f"failed (claude mcp login exited {proc.returncode})"
                    print(f"\nclaude mcp login exited with status {proc.returncode}"
                          " — press Enter to return to the dashboard", flush=True)
                    with contextlib.suppress(EOFError, KeyboardInterrupt):
                        input()
        if failure:
            self.flash_msg = f"Slack sign-in {failure}"
            return False
        token, err = claude_code_slack_token()
        if not token:
            self.flash_msg = f"Slack sign-in did not complete: {err}"
            return False
        return self._announce_slack_login(token, "Claude Code login")

    def _slack_signin_token(self):
        where = open_in_logged_in_chrome(SLACK_APPS_URL, SLACK_WINDOW_HINTS)
        self.flash_msg = (
            "Opened api.slack.com/apps — your app → OAuth & Permissions → copy the User OAuth Token (xoxp-…) and paste it here"
            if where else f"Could not open a browser — visit {SLACK_APPS_URL}"
        )
        token = self._input_prompt(
            "Slack user token (xoxp-…; needs channels:read, groups:read, channels:history, groups:history)",
            mask=True,
        )
        if token is None or not token.strip():
            return False
        token = token.strip()
        label, err = slack_whoami(token)
        if err:
            self.flash_msg = f"Slack rejected the token ({err}) — not saved"
            return False
        try:
            _helper.save_slack_user_token(token)
        except OSError as exc:
            self.flash_msg = f"Could not save SLACK_USER_TOKEN: {exc}"
            return False
        if os.environ.get(_helper.SLACK_USER_TOKEN_KEY):
            self.flash_msg = f"Signed in to Slack as {label}; saved to .env, but SLACK_USER_TOKEN is exported in this shell and takes precedence"
        else:
            self.flash_msg = f"Signed in to Slack as {label} — SLACK_USER_TOKEN saved to {_helper.env_write_path(_helper.SLACK_USER_TOKEN_KEY)}"
        return True

    def _announce_slack_login(self, token, source):
        label, err = slack_whoami(token)
        if err:
            self.flash_msg = f"{source} stored a token Slack rejects ({err})"
            return False
        self.flash_msg = f"Signed in to Slack as {label} via {source}"
        return True
