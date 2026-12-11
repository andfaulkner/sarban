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
        """m : interactive modal listing top processes by resident memory.

        ↑/↓ or mouse wheel navigate between items, Enter/→ expand grouped
        processes to show individual PIDs, names, and wrapped full
        commands (Enter/→ on a "(N more)" row shows the rest of that
        group). K/x stop/force-kill the process or group under the
        cursor (confirmation required). ←/Esc/q close. Refreshes every
        2 s.
        """
        procs = []
        fetched = 0.0
        cursor = 0
        scroll = 0
        expanded = set()
        fully_expanded = set()
        cmd_cache = {}
        MAX_EXPAND = 20
        CMD_INDENT = 14

        while True:
            if time.monotonic() - fetched > 2:
                try:
                    procs = _top_mem_processes(30)
                except Exception:
                    self.flash_msg = "Could not read process list (ps failed)"
                    return
                fetched = time.monotonic()
                live_pids = set()
                for g in procs:
                    for c in g["children"]:
                        live_pids.add(c["pid"])
                cmd_cache = {
                    k: v for k, v in cmd_cache.items() if k in live_pids
                }

            h, w = self.scr.getmaxyx()
            has_expanded = bool(expanded)
            box_w = min(w - 2, 120) if has_expanded else min(w - 4, 68)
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
            sx = max(0, (w - box_w) // 2)
            border_line = "─" * inner
            yellow = curses.color_pair(C_YELLOW)

            sel_pid = None
            if vis and vis[cursor][0] == "child_head":
                sel_pid = vis[cursor][1]["pid"]

            self.scr.erase()
            self._safe_addstr(sy, sx, f"┌{border_line}┐", yellow)
            title = "Top processes by memory"
            ram = _get_system_ram()
            head = f" {title}"
            if ram and len(head) + len(ram) + 3 <= inner:
                head = (
                    f"{head}"
                    f"{' ' * (inner - len(head) - len(ram) - 1)}"
                    f"{ram} "
                )
            self._safe_addstr(
                sy + 1, sx, f"│{head:{inner}s}│",
                yellow | curses.A_BOLD,
            )
            if self.flash_msg:
                flash = f" {self.flash_msg}"
                self._safe_addstr(
                    sy + 2, sx, f"│{flash:{inner}s}│",
                    curses.color_pair(C_GREEN) | curses.A_BOLD,
                )
            else:
                cols = f"  {'RSS':>7}  Process"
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
                    suffix = f" ({g['count']})" if g["count"] > 1 else ""
                    if g["count"] > 1:
                        arrow = "▾ " if g["name"] in expanded else "▸ "
                    else:
                        arrow = ""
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

            y_foot = sy + 3 + shown
            self._safe_addstr(y_foot, sx, f"│{' ' * inner}│", yellow)
            hint = (
                " ↑/↓=nav  Enter/→=expand  c=copy  K=stop  x=kill"
                "  ←/Esc/q=close"
            )
            self._safe_addstr(
                y_foot + 1, sx, f"│{hint:{inner}s}│",
                curses.color_pair(C_DIM),
            )
            self._safe_addstr(y_foot + 2, sx, f"└{border_line}┘", yellow)
            self.scr.refresh()

            ch = self._getch()
            if ch == -1 or ch == curses.KEY_RESIZE:
                continue
            if ch == curses.KEY_MOUSE:
                try:
                    _, _, _, _, bstate = curses.getmouse()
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
                continue
            if self.flash_msg:
                self.flash_msg = ""
            if ch == ord("q"):
                return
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
                if vis:
                    row = vis[cursor]
                    if row[0] == "child_head":
                        child = row[1]
                        targets = [child]
                        label = f"PID {child['pid']} ({child['name']})"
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
                action = "Force kill" if is_force else "Stop"
                verb = "Force killed" if is_force else "Stopped"
                items = [
                    f"{c['pid']:<8} {_fmt_bytes(c['rss']):>7}  {c['name']}"
                    for c in targets
                ]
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
