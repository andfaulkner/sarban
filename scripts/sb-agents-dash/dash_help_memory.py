# Part of scripts/sb-agents-dash.py: _show_help, _show_top_memory.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashHelpMemoryMixin:
    def _show_help(self):
        """? : scrollable full-screen hotkey reference.

        Arrows/j/k/PgUp/PgDn/Home/End scroll; / filters the shortcuts
        (Enter keeps the filter, Esc clears it); any other key closes it.
        Mouse reporting is off while it is open so the terminal's own
        drag-select can copy a shortcut; clicks never dismiss it. The
        wheel still scrolls: _wheel_keys has it type ↑/↓ meanwhile.
        """
        sections = self._help_sections()
        query = ""
        typing = False
        top = 3
        scroll = 0
        self._disable_mouse()
        self._wheel_keys(True)
        try:
            while True:
                h, w = self.scr.getmaxyx()
                lines = help_lines(sections, query, width=w)
                visible = max(1, h - top - 1)
                scroll = max(0, min(scroll, len(lines) - visible))
                scrollable = len(lines) > visible
                self.scr.erase()
                title = " Keyboard shortcuts"
                self._safe_addstr(0, 0, title, curses.A_BOLD)
                if scrollable:
                    indicator = (
                        f"{scroll + 1}-{min(scroll + visible, len(lines))}"
                        f"/{len(lines)}"
                    )
                    col = max(0, w - len(indicator) - 1)
                    if col > len(title):
                        self._safe_addstr(0, col, indicator, curses.A_DIM)
                self._safe_addstr(1, 0, "─" * min(w, 50), curses.A_DIM)
                if typing:
                    prompt = f" > {query}"
                    self._safe_addstr(2, 0, prompt, curses.color_pair(C_GREEN))
                    count = sum(1 for ln in lines if ln[0] == "key")
                    self._safe_addstr(
                        2, len(prompt), f"  {count} match",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                elif query:
                    self._safe_addstr(
                        2, 0, f" filter: {query}",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                if query and not lines:
                    self._safe_addstr(
                        top, 0, "  No shortcuts match",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                for i, line in enumerate(lines[scroll:scroll + visible]):
                    y = top + i
                    if line[0] == "section":
                        self._safe_addstr(
                            y, 2, line[1],
                            curses.color_pair(C_CYAN) | curses.A_BOLD,
                        )
                    elif line[0] == "key":
                        self._safe_addstr(y, 4, f"{line[1]:22s}", curses.A_BOLD)
                        self._safe_addstr(y, 26, line[2])
                if typing:
                    footer = (
                        " type to filter · Enter keeps it · Esc clears · "
                        "↑/↓/wheel scroll"
                    )
                elif scrollable:
                    footer = (
                        " / search · ↑/↓/wheel scroll · ←/→ page · "
                        "Esc/q close · drag to select & copy"
                    )
                else:
                    footer = " / search · Esc/q close · drag to select & copy"
                self._safe_addstr(
                    h - 1, 0, footer, curses.color_pair(C_DIM) | curses.A_DIM,
                )
                self.scr.refresh()
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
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
                elif ch == 27 and query:
                    query = ""
                    scroll = 0
                elif ch in (27, ord("q"), ord("?"), 10, curses.KEY_ENTER):
                    return
        finally:
            self._wheel_keys(False)
            self._enable_mouse()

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
        cmd_cache = {}
        MAX_EXPAND = 20
        CMD_INDENT = 14

        while True:
            if switch_to and switch_to != mode:
                saved[mode] = (cursor, scroll, expanded, fully_expanded)
                # Keep the box's top where it is, so the switch does not
                # move away from under the mouse.
                pin_y = sy
                mode = switch_to
                cursor, scroll, expanded, fully_expanded = saved.get(
                    mode, (0, 0, set(), set())
                )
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

            # Each visual row: (type, ..., is_anchor).
            # Anchors are cursor stops; non-anchors are continuation lines
            # highlighted with their parent child_head.
            vis = []
            for g in procs:
                vis.append(("group", g, True))
                if g["name"] in expanded:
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
                flash = f" {self.flash_msg}"
                self._safe_addstr(
                    sy + 2, sx, f"│{flash:{inner}s}│",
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
                    if g["count"] > 1:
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
                    attr = curses.A_REVERSE if is_cur else 0
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == "child_head":
                    child = row[1]
                    pid_s = str(child["pid"])
                    cpu = _fmt_cpu(child.get("pcpu", ""))
                    age = _fmt_etime(child.get("etime", ""))
                    fixed = 20 + len(pid_s) + len(cpu) + len(age)
                    max_cname = max(0, inner - fixed)
                    cname = child["name"][:max_cname]
                    line = (
                        f"    {_fmt_bytes(child['rss']):>7}"
                        f"  {pid_s}  {cpu:>4}  {age:>4}  {cname}"
                    )
                    attr = curses.A_REVERSE if is_cur else 0
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == "child_cmd":
                    text = row[1]
                    cpid = row[2]
                    line = " " * CMD_INDENT + text
                    highlight = cpid == sel_pid
                    attr = (
                        curses.A_REVERSE if highlight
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

                elif rtype == "note":
                    line = f"  {row[1]}"
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", curses.A_DIM
                    )

            y_foot = sy + 3 + shown
            self._safe_addstr(y_foot, sx, f"│{' ' * inner}│", yellow)
            hint = fit_hint([
                ("↑/↓=nav", 1),
                ("Enter/→=expand", 3),
                ("c=copy", 6),
                ("K=quit" if apps_mode else "K=stop", 4),
                ("x=force quit" if apps_mode else "x=kill", 5),
                ("←/Esc/q=close", 2),
            ], inner)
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
                    if g["count"] > 1:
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
                    "child_head", "child_cmd", "more",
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
