# Part of scripts/sb-agents-dash.py: _show_help, _show_top_memory.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Multi-select for the memory modal ─────────────────────────────────────

MEM_SEL_MARK = "✓"


def _mem_sel_key(row):
    """Selection key for a memory modal row, or None if not selectable."""
    rtype = row[0]
    if rtype == "group":
        return ("group", row[1]["name"])
    if rtype == "child_head":
        return ("child", row[1]["pid"])
    if rtype == ROW_TAB:
        return ("tab", row[3]["bundle"], row[2]["id"], row[1]["id"])
    if rtype == ROW_TAB_WINDOW:
        return ("win", row[2]["bundle"], row[1]["id"])
    return None


def _mem_sel_line(line):
    """A line with the first space replaced by the selection mark."""
    return MEM_SEL_MARK + line[1:]


def _mem_batch_plan(vis, selected):
    """Categorize selected items for batch kill.

    Returns (tab_list, apps, groups, procs):
    - tab_list: [(bundle, win_id, [tab_ids], [titles])]
    - apps:     [(group_dict, [target_children])]
    - groups:   [(group_dict, [children])]
    - procs:    [child_dict]

    Children of a selected group and tabs of a selected window are
    deduplicated.
    """
    sel_group_names = set()
    sel_win_keys = set()
    for row in vis:
        sk = _mem_sel_key(row)
        if sk is None or sk not in selected:
            continue
        if sk[0] == "group":
            sel_group_names.add(sk[1])
        elif sk[0] == "win":
            sel_win_keys.add((sk[1], sk[2]))

    child_to_group = {}
    cur_group_name = None
    for row in vis:
        if row[0] == "group":
            cur_group_name = row[1]["name"]
        elif row[0] == "child_head" and cur_group_name:
            child_to_group[row[1]["pid"]] = cur_group_name

    tabs = {}
    app_list = []
    group_list = []
    proc_list = []

    for row in vis:
        sk = _mem_sel_key(row)
        if sk is None or sk not in selected:
            continue
        if row[0] == ROW_TAB:
            tab_obj, win_obj, ctx = row[1], row[2], row[3]
            wkey = (ctx["bundle"], win_obj["id"])
            if wkey in sel_win_keys:
                continue
            entry = tabs.setdefault(wkey, (set(), []))
            if tab_obj["id"] not in entry[0]:
                entry[0].add(tab_obj["id"])
                entry[1].append(chrome_tab_title(tab_obj))
        elif row[0] == ROW_TAB_WINDOW:
            win_obj, ctx = row[1], row[2]
            wkey = (ctx["bundle"], win_obj["id"])
            entry = tabs.setdefault(wkey, (set(), []))
            for t in win_obj["tabs"]:
                if t["id"] not in entry[0]:
                    entry[0].add(t["id"])
                    entry[1].append(chrome_tab_title(t))
        elif row[0] == "group":
            g = row[1]
            if g.get("app"):
                targets = (
                    [c for c in g["children"] if c["pid"] in g["pids"]]
                    or g["children"]
                )
                app_list.append((g, targets))
            else:
                group_list.append((g, g["children"]))
        elif row[0] == "child_head":
            child = row[1]
            parent = child_to_group.get(child["pid"])
            if parent and parent in sel_group_names:
                continue
            proc_list.append(child)

    tab_result = [
        (bw[0], bw[1], list(ids), titles)
        for bw, (ids, titles) in tabs.items()
    ]
    return tab_result, app_list, group_list, proc_list


def _mem_batch_confirm(tab_list, app_list, group_list, proc_list,
                       is_force, apps_mode, own_tree, sel_count):
    """Build the confirmation title and items for a batch kill."""
    total_tabs = sum(len(ids) for _, _, ids, _ in tab_list)
    action = ("Force quit" if is_force else "Quit") if apps_mode else (
        "Force kill" if is_force else "Kill"
    )
    title = f"{action} {sel_count} selected item{'s' if sel_count != 1 else ''}?"

    items = []
    if total_tabs:
        items.append(
            f"── {total_tabs} Chrome tab{'s' if total_tabs != 1 else ''} ──"
        )
        for _, _, _, titles in tab_list:
            items.extend(f"  {t}" for t in titles)
    if app_list:
        n = len(app_list)
        items.append(f"── {n} application{'s' if n != 1 else ''} ──")
        for g, targets in app_list:
            others = g["count"] - len(targets)
            line = f"  {g['name']}"
            if others:
                s = "s" if others != 1 else ""
                v = "end" if others != 1 else "ends"
                line += f" ({others} helper{s} {v} with it)"
            items.append(line)
            if any(c["pid"] in own_tree for c in g["children"]):
                items.append("  ⚠ This dashboard runs inside it")
    if group_list:
        n = len(group_list)
        items.append(f"── {n} process group{'s' if n != 1 else ''} ──")
        for g, children in group_list:
            s = "es" if len(children) != 1 else ""
            items.append(f"  {g['name']} ({len(children)} process{s})")
    if proc_list:
        n = len(proc_list)
        items.append(f"── {n} process{'es' if n != 1 else ''} ──")
        for c in proc_list:
            items.append(
                f"  PID {c['pid']}  {_fmt_bytes(c['rss']):>7}  {c['name']}"
            )
    if not is_force and app_list:
        items.append("Applications: sent as SIGTERM")
    return title, items


class DashHelpMemoryMixin:
    def _show_help(self):
        """? : scrollable full-screen hotkey reference with two views.

        Tab switches between Hotkeys (keyboard shortcuts) and Buttons
        (click-only actions plus the State column reference).

        Arrows/j/k/PgUp/PgDn/Home/End scroll; / filters the shortcuts
        (Enter keeps the filter, Esc clears it); Esc, q, ? or Enter
        close it.

        K looks a key up: the next keypress (or click) is not acted on
        but turned into the filter `key:<name>`, which keeps only the
        rows whose key label names that key (help_lines). Esc cancels
        the wait and leaves the filter as it was. The same filter can be
        typed in the / search, for keys that cannot be pressed here.

        Mouse is on so the wheel scrolls; a click only counts while K
        waits for a key. Shift+drag still copies in most terminals.
        """
        hotkey_secs, button_secs = self._help_views()
        view = 0  # 0 = hotkeys, 1 = buttons
        tab_spans = []  # (x0, x1, view_index) for click on tab indicator
        query = ""
        typing = False
        capture = False  # K was pressed: the next key is looked up
        unnamed = False  # the last key pressed for K has no name
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        top = 3
        scroll = 0
        while True:
            h, w = self.scr.getmaxyx()
            sections = hotkey_secs if view == 0 else button_secs
            lines = help_lines(sections, query, width=w)
            visible = max(1, h - top - 1)
            scroll = max(0, min(scroll, len(lines) - visible))
            scrollable = len(lines) > visible
            self.scr.erase()
            title = " Keyboard shortcuts" if view == 0 else " Buttons & clicks"
            self._safe_addstr(0, 0, title, curses.A_BOLD)
            tab_spans = []
            tx = display_width(title) + 2
            for vi, label in enumerate(["Hotkeys", "Buttons"]):
                if vi > 0:
                    tx += 1
                piece = f" {label} "
                if tx + len(piece) < w - 15:
                    attr = (curses.A_REVERSE if vi == view
                            else curses.A_DIM)
                    self._safe_addstr(0, tx, piece, attr)
                    tab_spans.append((tx, tx + len(piece), vi))
                    tx += len(piece)
            if scrollable:
                indicator = (
                    f"{scroll + 1}-{min(scroll + visible, len(lines))}"
                    f"/{len(lines)}"
                )
                col = max(0, w - len(indicator) - 1)
                if col > tx + 1:
                    self._safe_addstr(0, col, indicator, curses.A_DIM)
            self._safe_addstr(1, 0, "─" * min(w, 50), curses.A_DIM)
            key_names, text = split_help_query(query)
            if capture:
                prompt = " Press the key to look up"
                self._safe_addstr(2, 0, prompt, curses.color_pair(C_GREEN))
                if unnamed:
                    self._safe_addstr(
                        2, len(prompt), "  that key has no name here", dim,
                    )
            elif typing:
                prompt = f" > {query}"
                self._safe_addstr(2, 0, prompt, curses.color_pair(C_GREEN))
                count = sum(1 for ln in lines if ln[0] == "key")
                self._safe_addstr(2, len(prompt), f"  {count} match", dim)
            elif query:
                shown = f" filter: {query}"
                self._safe_addstr(2, 0, shown, dim)
                if key_names and not text and lines:
                    # Every row of a key lookup has a key, so this count
                    # is of shortcuts, not of wrapped lines.
                    count = sum(1 for ln in lines if ln[0] == "key" and ln[1])
                    self._safe_addstr(
                        2, display_width(shown),
                        f"  {count} shortcut{'' if count == 1 else 's'}", dim,
                    )
            if query and not lines:
                if key_names and not text:
                    self._safe_addstr(
                        top, 0,
                        f"  No shortcut on this tab has the key "
                        f"{' + '.join(key_names)}", dim,
                    )
                    self._safe_addstr(
                        top + 1, 0,
                        "  / searches the descriptions, where some keys "
                        "are only named in passing", dim,
                    )
                else:
                    self._safe_addstr(top, 0, "  No shortcuts match", dim)
            for i, line in enumerate(lines[scroll:scroll + visible]):
                y = top + i
                if line[0] == "section":
                    self._safe_addstr(
                        y, 2, line[1],
                        curses.color_pair(C_CYAN) | curses.A_BOLD,
                    )
                elif line[0] == "key":
                    self._safe_addstr(y, 4, f"{line[1]:22s}", curses.A_BOLD)
                    # A key lookup marks the looked-up key in a label
                    # that lists several ("Enter / → / e").
                    for start, end in (line[3] if len(line) > 3 else ()):
                        self._safe_addstr(
                            y, 4 + display_width(line[1][:start]),
                            line[1][start:end],
                            curses.A_BOLD | curses.A_REVERSE,
                        )
                    self._safe_addstr(y, 26, line[2])
            # (text, rank): the highest rank is left out first when the
            # line is wider than the screen.
            if capture:
                hints = [
                    ("press the key to look up", 0), ("or click", 2),
                    ("Esc cancels", 1),
                ]
            elif typing:
                hints = [
                    ("type to filter", 0), ("key:x finds a key", 3),
                    ("Enter keeps it", 1), ("Esc clears", 2),
                    ("↑/↓/wheel scroll", 4),
                ]
            else:
                hints = [("/ search", 0), ("K find a key", 1)]
                tab_label = "Buttons" if view == 0 else "Hotkeys"
                hints.append((f"Tab={tab_label}", 2))
                if scrollable:
                    hints += [("↑/↓/wheel scroll", 4), ("←/→ page", 5)]
                if query:
                    hints += [("Esc clear filter", 3), ("q close", 3)]
                else:
                    hints.append(("Esc/q close", 3))
                hints.append(("Shift+drag to copy", 6))
            self._safe_addstr(h - 1, 0, fit_hint(hints, w - 1, " · "), dim)
            self.scr.refresh()
            ch = self._getch()
            if ch == -1 or ch == curses.KEY_RESIZE:
                continue
            if ch == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, bstate = curses.getmouse()
                except curses.error:
                    continue
                if bstate & curses.BUTTON4_PRESSED:
                    scroll -= 3
                elif self._is_wheel_down(bstate):
                    scroll += 3
                elif bstate & click_mask:
                    if capture:
                        query, capture, scroll = "key:click", False, 0
                    elif my == 0:
                        for x0, x1, vi in tab_spans:
                            if x0 <= mx < x1 and vi != view:
                                view = vi
                                scroll = 0
                                break
                continue
            if capture:
                name = self._help_captured_key(ch)
                unnamed = name is None
                if unnamed:
                    continue
                capture = False
                if name:
                    query, scroll = f"key:{name}", 0
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == -1:
                    continue
            if ch == curses.KEY_DOWN or (not typing and ch == ord("j")):
                scroll += 1
            elif ch == curses.KEY_UP or (not typing and ch == ord("k")):
                scroll -= 1
            elif ch == curses.KEY_SF:
                scroll += JUMP_ROWS
            elif ch == curses.KEY_SR:
                scroll -= JUMP_ROWS
            elif ch in (curses.KEY_NPAGE, curses.KEY_RIGHT) or (
                not typing and ch in (ord(" "), 4, ord("l"))
            ):
                scroll += visible
            elif ch in (curses.KEY_PPAGE, curses.KEY_LEFT) or (
                not typing and ch in (ord("b"), 21, ord("h"))
            ):
                scroll -= visible
            elif ch == curses.KEY_HOME or (not typing and ch == ord("g")):
                scroll = 0
            elif ch == curses.KEY_END or (not typing and ch == ord("G")):
                scroll = len(lines)
            elif typing:
                if ch == 27:
                    query = ""
                    typing = False
                    scroll = 0
                elif ch in (10, curses.KEY_ENTER):
                    typing = False
                elif ch in (127, curses.KEY_BACKSPACE, 8):
                    query = query[:-1]
                    scroll = 0
                elif ch == 21:
                    query = ""
                    scroll = 0
                elif 32 <= ch <= 126:
                    query += chr(ch)
                    scroll = 0
            elif ch == ord("/"):
                typing = True
                query = ""
                scroll = 0
            elif ch == ord("K"):
                capture, unnamed = True, False
            elif ch in (9, curses.KEY_BTAB):
                view = 1 - view
                scroll = 0
            elif ch == 27 and query:
                query = ""
                scroll = 0
            elif ch in (27, ord("q"), ord("?"), 10, curses.KEY_ENTER):
                return

    def _help_captured_key(self, ch):
        """The help's name for the key just read while K waits for one:
        "" for a lone Esc (cancel), None for input it has no name for.
        Reads the rest of an Esc sequence itself, so a Ctrl-Alt chord is
        named and not taken for Esc."""
        if ch == 27:
            seq = self._read_escape_seq()
            if seq == "":
                return ""
            if seq == _PASTE_SEQ:
                self._paste_buf = None
                return None
            ctrl_alt = self.decode_ctrl_alt_key(seq)
            if ctrl_alt:
                return "Ctrl-Alt-" + chr(ctrl_alt + 64)
            ch = self.decode_escape_key(seq)
            if ch is None:
                return None
        return help_key_name(self.translate_move_key(ch))

    def _show_top_memory(self):
        """m : interactive modal listing what holds resident memory.

        Two lists, flipped with Tab or a click on the Processes / Apps
        switch in the title row. Processes groups every process by
        executable name. Apps lists the applications of macOS's Force
        Quit Applications by their plain names (running_apps), each with
        the memory of every process in its bundle. The modal opens on
        the list it was last left on (dash pref mem_modal_mode); each
        list keeps its own cursor and open rows.

        ↑/↓, the mouse wheel or a click move between items, Enter/→
        expand a group or app to show individual PIDs, names, and
        wrapped full commands (Enter/→ on a "(N more)" row shows the
        rest). K/x stop/force-kill the process or group under the
        cursor; on an app they signal the app's own process only, as
        Force Quit does (confirmation required). ←/Esc/q close.
        Refreshes every 2 s.

        Google Chrome, open in the Apps list, also lists its tabs above
        its processes, by window when it has several (mem_chrome.py).
        K/x on a tab closes it, on a window row every tab of the window;
        c copies a tab's URL.
        """
        mode = _load_mem_mode()
        switch_to = None
        saved = {}
        procs = []
        all_procs = []
        own_tree = set()
        mode_spans = []
        sy = pin_y = None
        fetched = 0.0
        cursor = 0
        scroll = 0
        expanded = set()
        fully_expanded = set()
        selected = set()
        cmd_cache = {}
        vis = []
        tab_watches = {}
        chrome_on = chrome_tabs_supported()
        MAX_EXPAND = 20
        CMD_INDENT = 14

        while True:
            if switch_to and switch_to != mode:
                saved[mode] = (
                    cursor, scroll, expanded, fully_expanded, selected,
                )
                # Keep the box's top where it is, so the switch does not
                # move away from under the mouse.
                pin_y = sy
                mode = switch_to
                cursor, scroll, expanded, fully_expanded, selected = (
                    saved.get(mode, (0, 0, set(), set(), set()))
                )
                vis = []
                fetched = 0.0
                _save_mem_mode(mode)
            switch_to = None
            apps_mode = mode == MEM_MODE_APPS
            if time.monotonic() - fetched > 2:
                try:
                    all_procs = _read_mem_processes()
                except Exception:
                    self.flash_msg = "Could not read process list (ps failed)"
                    return
                if apps_mode:
                    procs = top_mem_apps(all_procs, running_apps())
                else:
                    procs = _group_mem_processes(all_procs, 30)
                own_tree = mem_ancestors(all_procs, os.getpid())
                fetched = time.monotonic()
                # Every running process, not only the listed ones: the
                # other list's open rows keep their commands over a flip.
                live_pids = {p["pid"] for p in all_procs}
                cmd_cache = {
                    k: v for k, v in cmd_cache.items() if k in live_pids
                }

            h, w = self.scr.getmaxyx()
            has_expanded = bool(expanded)
            box_w = min(w - 2, 120) if has_expanded else min(w - 4, 72)
            inner = box_w - 2
            cmd_wrap_w = max(20, inner - CMD_INDENT)

            def has_tabs(g):
                return apps_mode and chrome_on and is_chrome_app(g)

            def can_open(g):
                return g["count"] > 1 or has_tabs(g)

            # Each visual row: (type, ..., is_anchor).
            # Anchors are cursor stops; non-anchors are continuation lines
            # highlighted with their parent child_head.
            # The tab the cursor is on, to follow it when tabs open or close.
            follow = mem_row_key(vis[cursor]) if cursor < len(vis) else None
            vis = []
            for g in procs:
                vis.append(("group", g, True))
                if g["name"] in expanded:
                    if has_tabs(g):
                        watch = tab_watches.get(g["bundle"])
                        if watch is None:
                            watch = tab_watches[g["bundle"]] = (
                                ChromeTabsWatch(g["bundle"])
                            )
                        watch.poll()
                        vis.extend(chrome_tab_rows(
                            watch.result, g, inner - CHROME_TAB_INDENT - 1,
                        ))
                        vis.append((
                            ROW_TAB_NOTE, f"Processes ({g['count']})", False,
                        ))
                    limit = (
                        None if g["name"] in fully_expanded else MAX_EXPAND
                    )
                    shown_children = (
                        g["children"] if limit is None
                        else g["children"][:limit]
                    )
                    for child in shown_children:
                        cmd = cmd_cache.get(child["pid"], "")
                        vis.append(("child_head", child, True))
                        if cmd:
                            for cl in textwrap.wrap(cmd, cmd_wrap_w):
                                vis.append((
                                    "child_cmd", cl, child["pid"], False,
                                ))
                    if limit is not None:
                        remaining = len(g["children"]) - limit
                        if remaining > 0:
                            vis.append(("more", remaining, g["name"], True))

            if apps_mode and not vis:
                vis.append(("note", "No applications found", False))

            cursor = follow_mem_row(vis, cursor, follow)
            if not vis:
                cursor, scroll = 0, 0
            else:
                cursor = max(0, min(cursor, len(vis) - 1))
                if not vis[cursor][-1]:
                    for i in range(cursor, -1, -1):
                        if vis[i][-1]:
                            cursor = i
                            break

            max_visible = max(1, h - 8)
            shown = min(len(vis), max_visible)

            if cursor < scroll:
                scroll = cursor
            if cursor >= scroll + max_visible:
                scroll = cursor - max_visible + 1
            scroll = max(
                0, min(scroll, max(0, len(vis) - max_visible))
            )

            box_h = shown + 6
            sy = max(0, (h - box_h) // 2)
            if pin_y is not None and pin_y + box_h <= h:
                sy = pin_y
            sx = max(0, (w - box_w) // 2)
            border_line = "─" * inner
            yellow = curses.color_pair(C_YELLOW)

            sel_pid = None
            if vis and vis[cursor][0] == "child_head":
                sel_pid = vis[cursor][1]["pid"]

            self.scr.erase()
            self._safe_addstr(sy, sx, f"┌{border_line}┐", yellow)
            # Title row: " Memory ", the Processes / Apps switch (the
            # open list in brackets and reverse video), the Tab hint, then
            # the RAM figure at the right. One write per piece, each with its own attribute.
            title_attr = yellow | curses.A_BOLD
            pieces = [(" Memory  ", title_attr, None)]
            for text, seg_mode, active in mem_mode_segments(mode):
                if len(pieces) > 1:
                    pieces.append((" ", title_attr, None))
                pieces.append((
                    text,
                    curses.A_REVERSE | curses.A_BOLD if active else 0,
                    seg_mode,
                ))
            used = sum(len(text) for text, _, _ in pieces)
            tab_hint = "  Tab=switch"
            if used + len(tab_hint) <= inner:
                pieces.append((tab_hint, curses.color_pair(C_DIM), None))
                used += len(tab_hint)
            ram = _get_system_ram()
            if ram and used + len(ram) + 3 <= inner:
                tail = f"{' ' * (inner - used - len(ram) - 1)}{ram} "
            else:
                tail = " " * max(0, inner - used)
            pieces.append((tail, title_attr, None))
            self._safe_addstr(sy + 1, sx, "│", title_attr)
            mode_spans = []
            x_pos = sx + 1
            for text, attr, seg_mode in pieces:
                self._safe_addstr(sy + 1, x_pos, text, attr)
                if seg_mode:
                    mode_spans.append((x_pos, x_pos + len(text), seg_mode))
                x_pos += len(text)
            self._safe_addstr(sy + 1, x_pos, "│", title_attr)
            if self.flash_msg:
                flash = _fit_pad(f" {self.flash_msg}", inner)
                self._safe_addstr(
                    sy + 2, sx, f"│{flash}│",
                    curses.color_pair(C_GREEN) | curses.A_BOLD,
                )
            else:
                cols = (
                    f"  {'RSS':>7}  "
                    f"{'  Application' if apps_mode else 'Process'}"
                )
                self._safe_addstr(
                    sy + 2, sx, f"│{cols:{inner}s}│", curses.A_DIM
                )

            for vi in range(shown):
                ri = scroll + vi
                if ri >= len(vis):
                    break
                row = vis[ri]
                rtype = row[0]
                is_cur = ri == cursor
                y_pos = sy + 3 + vi

                if rtype == "group":
                    g = row[1]
                    # An app row is its plain name: no process count,
                    # and the arrow's cells are kept so names line up.
                    suffix = (
                        f" ({g['count']})"
                        if g["count"] > 1 and not apps_mode else ""
                    )
                    if can_open(g):
                        arrow = "▾ " if g["name"] in expanded else "▸ "
                    else:
                        arrow = "  " if apps_mode else ""
                    max_name = max(
                        0, inner - 13 - len(suffix) - len(arrow)
                    )
                    gname = g["name"][:max_name]
                    line = (
                        f"  {_fmt_bytes(g['total_rss']):>7}"
                        f"  {arrow}{gname}{suffix}"
                    )
                    sel = _mem_sel_key(row) in selected
                    if sel:
                        line = _mem_sel_line(line)
                    attr = curses.A_REVERSE if is_cur else 0
                    if sel:
                        attr |= curses.color_pair(C_CYAN)
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == "child_head":
                    child = row[1]
                    pid_s = str(child["pid"])
                    cpu = _fmt_cpu(child.get("pcpu", ""))
                    age = _fmt_etime(child.get("etime", ""))
                    # Every cell of the line but the name: cpu and age
                    # are padded to 4, so count them as at least that.
                    fixed = (
                        19 + len(pid_s) + max(4, len(cpu)) + max(4, len(age))
                    )
                    max_cname = max(0, inner - fixed)
                    cname = child["name"][:max_cname]
                    line = (
                        f"    {_fmt_bytes(child['rss']):>7}"
                        f"  {pid_s}  {cpu:>4}  {age:>4}  {cname}"
                    )
                    sel = _mem_sel_key(row) in selected
                    if sel:
                        line = _mem_sel_line(line)
                    attr = curses.A_REVERSE if is_cur else 0
                    if sel:
                        attr |= curses.color_pair(C_CYAN)
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == "child_cmd":
                    text = row[1]
                    cpid = row[2]
                    line = " " * CMD_INDENT + text
                    sel_child = ("child", cpid) in selected
                    highlight = cpid == sel_pid
                    attr = (
                        curses.A_REVERSE if highlight
                        else curses.color_pair(C_CYAN) if sel_child
                        else curses.color_pair(C_DIM)
                    )
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == "more":
                    remaining = row[1]
                    line = f"    ({remaining} more)"
                    attr = curses.A_REVERSE if is_cur else curses.A_DIM
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == ROW_TAB:
                    lead, host, tail = chrome_tab_cells(
                        row[1], row[3]["depth"], inner
                    )
                    sel = _mem_sel_key(row) in selected
                    if sel:
                        lead = _mem_sel_line(lead)
                    if is_cur or sel:
                        attr = curses.A_REVERSE if is_cur else 0
                        if sel:
                            attr |= curses.color_pair(C_CYAN)
                        self._safe_addstr(
                            y_pos, sx, f"│{lead}{host}{tail}│", attr,
                        )
                    else:
                        # One write per run: the site is dim.
                        x_host = sx + 1 + display_width(lead)
                        self._safe_addstr(y_pos, sx, f"│{lead}")
                        if host:
                            self._safe_addstr(
                                y_pos, x_host, host, curses.color_pair(C_DIM)
                            )
                        self._safe_addstr(
                            y_pos, x_host + display_width(host), f"{tail}│"
                        )

                elif rtype == ROW_TAB_WINDOW:
                    line = _fit_pad(
                        " " * CHROME_TAB_INDENT + chrome_window_label(row[1]),
                        inner,
                    )
                    sel = _mem_sel_key(row) in selected
                    if sel:
                        line = _mem_sel_line(line)
                    attr = curses.A_REVERSE if is_cur else curses.A_BOLD
                    if sel:
                        attr |= curses.color_pair(C_CYAN)
                    self._safe_addstr(
                        y_pos, sx, f"│{line}│", attr,
                    )

                elif rtype == ROW_TAB_NOTE:
                    line = _fit_pad(" " * CHROME_TAB_INDENT + row[1], inner)
                    self._safe_addstr(y_pos, sx, f"│{line}│", curses.A_DIM)

                elif rtype == "note":
                    line = f"  {row[1]}"
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", curses.A_DIM
                    )

            y_foot = sy + 3 + shown
            self._safe_addstr(y_foot, sx, f"│{' ' * inner}│", yellow)
            cur_row = vis[cursor] if vis else ("",)
            sel_count = sum(
                1 for row in vis if _mem_sel_key(row) in selected
            )
            if sel_count:
                hint_parts = [
                    (f"{sel_count} selected", 0),
                    ("Space=±sel", 2),
                    ("K/x=kill selected", 1),
                    ("↑/↓=nav", 5),
                    ("←/Esc/q=close", 3),
                ]
            elif cur_row[0] in CHROME_TAB_ROWS:
                # A tab or a Chrome window: K and x both close it.
                on_tab = cur_row[0] == ROW_TAB
                hint_parts = [
                    ("↑/↓=nav", 1),
                    ("K/x=close tab" if on_tab else "K/x=close window", 2),
                    ("c=copy URL", 5) if on_tab else None,
                    ("Space=sel", 8),
                    ("←=fold", 4),
                    ("Esc/q=close", 3),
                ]
            else:
                on_chrome = cur_row[0] == "group" and has_tabs(cur_row[1])
                hint_parts = [
                    ("↑/↓=nav", 1),
                    ("Enter/→=tabs" if on_chrome else "Enter/→=expand", 3),
                    ("c=copy", 6),
                    ("K=quit" if apps_mode else "K=stop", 4),
                    ("x=force quit" if apps_mode else "x=kill", 5),
                    ("Space=sel", 8),
                    ("←/Esc/q=close", 2),
                ]
            hint = fit_hint([part for part in hint_parts if part], inner)
            self._safe_addstr(
                y_foot + 1, sx, f"│{hint:{inner}s}│",
                curses.color_pair(C_DIM),
            )
            self._safe_addstr(y_foot + 2, sx, f"└{border_line}┘", yellow)
            self.scr.refresh()

            ch = self._getch()
            if ch == curses.KEY_RESIZE:
                pin_y = None
            if ch == -1 or ch == curses.KEY_RESIZE:
                continue
            if ch == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, bstate = curses.getmouse()
                except curses.error:
                    continue
                if bstate & curses.BUTTON4_PRESSED:
                    for _ in range(3):
                        i = cursor - 1
                        while i >= 0 and not vis[i][-1]:
                            i -= 1
                        if i >= 0:
                            cursor = i
                elif self._is_wheel_down(bstate):
                    for _ in range(3):
                        i = cursor + 1
                        while i < len(vis) and not vis[i][-1]:
                            i += 1
                        if i < len(vis):
                            cursor = i
                elif bstate & (
                    curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
                    | curses.BUTTON1_DOUBLE_CLICKED
                ):
                    if my == sy + 1:
                        # The Processes / Apps switch.
                        for x0, x1, seg_mode in mode_spans:
                            if x0 <= mx < x1:
                                switch_to = seg_mode
                    elif sy + 3 <= my < sy + 3 + shown:
                        # A row: select it (a command line selects its
                        # process).
                        i = scroll + my - (sy + 3)
                        while 0 < i < len(vis) and not vis[i][-1]:
                            i -= 1
                        if i < len(vis) and vis[i][-1]:
                            cursor = i
                continue
            if self.flash_msg:
                self.flash_msg = ""
            if ch == ord("q"):
                return
            if ch in (9, curses.KEY_BTAB):  # Tab: the other list
                switch_to = MEM_MODES[
                    (MEM_MODES.index(mode) + 1) % len(MEM_MODES)
                ]
                continue
            if ch == ord("c"):
                if vis:
                    row = vis[cursor]
                    if row[0] == "child_head":
                        child = row[1]
                        cmd = cmd_cache.get(child["pid"], "")
                        text = cmd or f"PID {child['pid']} {child['name']}"
                        if _copy_to_clipboard(text):
                            snip = text[:50] + ("..." if len(text) > 50 else "")
                            self.flash_msg = f"Copied: {snip}"
                    elif row[0] == "group":
                        g = row[1]
                        text = f"{g['name']} ({g['count']} processes, {_fmt_bytes(g['total_rss'])})"
                        if _copy_to_clipboard(text):
                            self.flash_msg = f"Copied: {text}"
                    elif row[0] == ROW_TAB and row[1].get("url"):
                        if _copy_to_clipboard(row[1]["url"]):
                            self.flash_msg = f"Copied: {row[1]['url']}"
                continue
            if ch in (ord("K"), ord("x")) and selected:
                plan = _mem_batch_plan(vis, selected)
                tab_list, app_list, group_list, proc_list = plan
                if tab_list or app_list or group_list or proc_list:
                    is_force = ch == ord("x")
                    sel_now = sum(
                        1 for row in vis
                        if _mem_sel_key(row) in selected
                    )
                    title, items = _mem_batch_confirm(
                        tab_list, app_list, group_list, proc_list,
                        is_force, apps_mode, own_tree, sel_now,
                    )
                    if not self._confirm(title, items, max_show=20):
                        continue
                    sig = signal.SIGKILL if is_force else signal.SIGTERM
                    for bundle, win_id, tab_ids, _ in tab_list:
                        close_chrome_tabs(bundle, win_id, tab_ids)
                    for bundle in {t[0] for t in tab_list}:
                        if bundle in tab_watches:
                            tab_watches[bundle].refresh()
                    all_pids = set()
                    for _, targets in app_list:
                        all_pids.update(c["pid"] for c in targets)
                    for _, children in group_list:
                        all_pids.update(c["pid"] for c in children)
                    all_pids.update(c["pid"] for c in proc_list)
                    kill_ok = 0
                    for pid in all_pids:
                        try:
                            os.kill(pid, sig)
                            kill_ok += 1
                        except (ProcessLookupError, PermissionError):
                            pass
                    total_tabs = sum(
                        len(ids) for _, _, ids, _ in tab_list
                    )
                    parts = []
                    if total_tabs:
                        s = "s" if total_tabs != 1 else ""
                        parts.append(f"Closed {total_tabs} tab{s}")
                    if all_pids:
                        verb = "Force killed" if is_force else "Stopped"
                        s = "es" if len(all_pids) != 1 else ""
                        parts.append(
                            f"{verb} {kill_ok}/{len(all_pids)} process{s}"
                        )
                    self.flash_msg = (
                        "; ".join(parts) if parts else "Nothing to do"
                    )
                    selected.clear()
                    fetched = 0.0
                    continue
                else:
                    selected.clear()
            if ch in (ord("K"), ord("x")) and vis and (
                vis[cursor][0] in CHROME_TAB_ROWS
            ):
                # A tab, or every tab of a window: Chrome closes them, no
                # process is signalled.
                bundle, window_id, tab_ids, title, items = (
                    close_tabs_request(vis[cursor])
                )
                if not self._confirm(title, items):
                    continue
                result = close_chrome_tabs(bundle, window_id, tab_ids)
                self.flash_msg = close_tabs_message(result, len(tab_ids))
                if bundle in tab_watches:
                    tab_watches[bundle].refresh()
                fetched = 0.0
                continue
            if ch in (ord("K"), ord("x")):
                targets = []
                label = ""
                app = None
                if vis:
                    row = vis[cursor]
                    if row[0] == "child_head":
                        child = row[1]
                        targets = [child]
                        label = f"PID {child['pid']} ({child['name']})"
                    elif row[0] == "group" and row[1].get("app"):
                        # An app: its own process only, as Force Quit
                        # does. Its helpers end when it does.
                        app = row[1]
                        targets = [
                            c for c in app["children"]
                            if c["pid"] in app["pids"]
                        ] or app["children"]
                        label = app["name"]
                    elif row[0] == "group":
                        g = row[1]
                        targets = g["children"]
                        plural = "es" if len(targets) != 1 else ""
                        label = f"{g['name']} ({len(targets)} process{plural})"
                if not targets:
                    self.flash_msg = "Select a process or group first"
                    continue
                is_force = ch == ord("x")
                sig = signal.SIGKILL if is_force else signal.SIGTERM
                if app:
                    action = verb = "Force quit" if is_force else "Quit"
                else:
                    action = "Force kill" if is_force else "Stop"
                    verb = "Force killed" if is_force else "Stopped"
                items = [
                    f"{c['pid']:<8} {_fmt_bytes(c['rss']):>7}  {c['name']}"
                    for c in targets
                ]
                if app:
                    others = app["count"] - len(targets)
                    if others > 0:
                        plural = "es end" if others != 1 else " ends"
                        items.append(f"Its {others} other process{plural} with it")
                    if not is_force:
                        items.append(
                            "Sent as SIGTERM: the app may not ask to save"
                        )
                    if any(c["pid"] in own_tree for c in app["children"]):
                        items.append(
                            "This dashboard runs inside it and closes too"
                        )
                if not self._confirm(f"{action} {label}?", items):
                    continue
                ok = 0
                for c in targets:
                    try:
                        os.kill(c["pid"], sig)
                        ok += 1
                    except (ProcessLookupError, PermissionError):
                        pass
                fetched = 0.0
                if app:
                    self.flash_msg = (
                        f"{verb} {label}" if ok else
                        f"Could not signal {label} (gone, or not allowed)"
                    )
                else:
                    self.flash_msg = f"{verb} {ok}/{len(targets)} process(es)"
                continue
            if ch == ord(" ") and vis and vis[cursor][-1]:
                key = _mem_sel_key(vis[cursor])
                if key is not None:
                    if key in selected:
                        selected.discard(key)
                    else:
                        selected.add(key)
                    i = cursor + 1
                    while i < len(vis) and not vis[i][-1]:
                        i += 1
                    if i < len(vis):
                        cursor = i
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == 27:
                    return
                if ch == -1:
                    continue
            if ch == curses.KEY_DOWN:
                i = cursor + 1
                while i < len(vis) and not vis[i][-1]:
                    i += 1
                if i < len(vis):
                    cursor = i
            elif ch == curses.KEY_UP:
                i = cursor - 1
                while i >= 0 and not vis[i][-1]:
                    i -= 1
                if i >= 0:
                    cursor = i
            elif ch == curses.KEY_SF:
                target = min(cursor + JUMP_ROWS, len(vis) - 1)
                while target > cursor and not vis[target][-1]:
                    target -= 1
                if target > cursor:
                    cursor = target
            elif ch == curses.KEY_SR:
                target = max(cursor - JUMP_ROWS, 0)
                while target < cursor and not vis[target][-1]:
                    target += 1
                if target < cursor:
                    cursor = target
            elif ch == curses.KEY_NPAGE:
                target = min(
                    cursor + max_visible, len(vis) - 1
                )
                while target > cursor and not vis[target][-1]:
                    target -= 1
                if target > cursor:
                    cursor = target
            elif ch == curses.KEY_PPAGE:
                target = max(cursor - max_visible, 0)
                while target < cursor and not vis[target][-1]:
                    target += 1
                if target < cursor:
                    cursor = target
            elif ch == curses.KEY_HOME:
                cursor = 0
            elif ch == curses.KEY_END:
                i = len(vis) - 1
                while i > 0 and not vis[i][-1]:
                    i -= 1
                cursor = i
            elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT):
                if vis and vis[cursor][0] == "group":
                    g = vis[cursor][1]
                    if can_open(g):
                        if g["name"] in expanded:
                            expanded.discard(g["name"])
                        else:
                            expanded.add(g["name"])
                            pids = [
                                c["pid"] for c in g["children"]
                                if c["pid"] not in cmd_cache
                            ]
                            if pids:
                                cmd_cache.update(
                                    _fetch_process_commands(pids)
                                )
                elif vis and vis[cursor][0] == "more":
                    gname = vis[cursor][2]
                    fully_expanded.add(gname)
                    group = next(
                        (g for g in procs if g["name"] == gname), None
                    )
                    if group:
                        pids = [
                            c["pid"] for c in group["children"]
                            if c["pid"] not in cmd_cache
                        ]
                        if pids:
                            cmd_cache.update(
                                _fetch_process_commands(pids)
                            )
            elif ch == curses.KEY_LEFT:
                collapsed = False
                if vis and vis[cursor][0] in (
                    "child_head", "child_cmd", "more", *CHROME_TAB_ROWS,
                ):
                    for i in range(cursor, -1, -1):
                        if vis[i][0] == "group":
                            expanded.discard(vis[i][1]["name"])
                            cursor = i
                            collapsed = True
                            break
                elif vis and vis[cursor][0] == "group":
                    g = vis[cursor][1]
                    if g["name"] in expanded:
                        expanded.discard(g["name"])
                        collapsed = True
                if not collapsed:
                    return
