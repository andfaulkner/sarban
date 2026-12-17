# Part of scripts/sb-agents-dash.py: run, _getch, SGR mouse, key decoding, tooltip, focus stops.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashInputMixin:
    def run(self):
        try:
            while True:
                try:
                    self.draw()
                    if getattr(self, "_panel_open_pending", ""):
                        self._open_pending_in_panel()
                        if self.handoff_exit:
                            return
                        continue
                    ch = self._getch()
                    if ch == -1:
                        Dashboard._poll_panel(self)
                        self._poll_prs_fetch()
                        self._poll_jira_sync()
                        self._poll_docker_sync()
                        self._poll_mem_map()
                        self._poll_devin_launch()
                        self._poll_pr_link_scan()
                        self._poll_awake()
                        self._maybe_auto_refresh()
                        continue
                    self._keylog(f"key: {ch}")
                    # In the host every split, zoom and divider move is a
                    # KEY_RESIZE; it must not wipe a message just shown.
                    if self.flash_msg and not (
                        ch == curses.KEY_RESIZE
                        and getattr(self, "panel_hosted", False)
                    ):
                        self.flash_msg = ""
                    if self.searching:
                        if not self._handle_search_key(ch):
                            return
                    else:
                        if not self._handle_key(ch):
                            return
                    if self.handoff_exit:
                        return
                except KeyboardInterrupt:
                    if not self._confirm_quit():
                        return
        finally:
            if self.handoff_exit:
                Dashboard._undo_save(self)
            self._disable_bracketed_paste()
            Dashboard._disable_focus_reports(self)
            self._disable_mouse()

    def _getch(self):
        """
        Read one key. A raw Ctrl-C byte (ETX) — delivered when the tty is
        not generating SIGINT — is turned into KeyboardInterrupt so Ctrl-C
        always reaches the quit prompt instead of being swallowed.
        """
        if self._sgr_pending:
            return self._deliver_sgr_mouse()
        ch = self.scr.getch()
        if ch == 3:
            raise KeyboardInterrupt
        if ch == curses.KEY_RESIZE:
            self._panel_dirty = True  # the divider may have moved
            self._overlays_sent = None  # the repaint wipes overlay glyphs
            if getattr(self, "panel_hosted", False):
                # tmux keeps old cells when a pane grows (zoom, split in a
                # narrow window), and ncurses' idea of them goes stale:
                # repaint the whole pane once. tmux only sends the real
                # terminal what changed, so this does not flicker.
                try:
                    self.scr.clearok(True)
                except curses.error:
                    pass
        if ch == 27:
            # macOS ncurses doesn't decode SGR-1006 mouse reports; 1006 is
            # requested so clicks past column 223 work, so decode it here.
            codes = self._burst_codes()
            # Focus reports (ESC[I / ESC[O, asked for inside the panel host)
            # are taken out here, the one place every key reader goes
            # through, so no menu, editor or search ever sees them as Esc.
            esc, codes, n = split_focus_reports(codes)
            if n:
                self._panel_dirty = True
                self._keylog(f"focus: {n} report(s)")
                if not esc:
                    for c in reversed(codes):
                        try:
                            curses.ungetch(c)
                        except (curses.error, OverflowError, ValueError):
                            pass
                    return -1
            reports = None
            if codes and all(0 <= c <= 255 for c in codes):
                reports = self.parse_sgr_mouse("".join(map(chr, codes)))
            if reports is None:
                self._esc_pending = codes
                return 27
            events = [
                (x, y, b)
                for btn, x, y, pr in reports
                if (b := self._sgr_bstate(btn, x, y, pr))
            ]
            if not events:
                return -1
            self._sgr_pending = tuple(events)
            return self._deliver_sgr_mouse()
        return ch

    def _deliver_sgr_mouse(self):
        (x, y, bstate), self._sgr_pending = (
            self._sgr_pending[0], self._sgr_pending[1:]
        )
        curses.ungetmouse(0, x, y, 0, bstate)
        return self.scr.getch()

    @staticmethod
    def parse_sgr_mouse(seq):
        """Decode SGR-1006 mouse reports (text after the ESC) to
        [(button, x, y, pressed)] with 0-based cells, or None."""
        if not _SGR_MOUSE_FULL_RE.fullmatch(seq):
            return None
        return [
            (int(b), int(x) - 1, int(y) - 1, f == "M")
            for b, x, y, f in _SGR_MOUSE_RE.findall(seq)
        ]

    def _sgr_bstate(self, button, x, y, pressed):
        """Map an SGR report to a curses bstate; 0 means ignore."""
        button &= ~(4 | 8 | 16)
        if button & 32 or not pressed:
            return 0
        if button == 0:
            last_t, last_x, last_y = self._sgr_last_click
            now = time.monotonic()
            if now - last_t <= 0.4 and (x, y) == (last_x, last_y):
                self._sgr_last_click = (0.0, -1, -1)
                return curses.BUTTON1_DOUBLE_CLICKED
            self._sgr_last_click = (now, x, y)
            return curses.BUTTON1_CLICKED
        if button == 1:
            return curses.BUTTON2_CLICKED
        if button == 2:
            return curses.BUTTON3_CLICKED
        if button == 64:
            return curses.BUTTON4_PRESSED
        if button == 65:
            return (
                getattr(curses, "BUTTON5_PRESSED", 0)
                or curses.REPORT_MOUSE_POSITION
            )
        return 0

    def _burst_codes(self):
        codes = []
        self.scr.nodelay(True)
        try:
            while True:
                nxt = self.scr.getch()
                if nxt == -1:
                    break
                codes.append(nxt)
        finally:
            self.scr.nodelay(False)
            self.scr.timeout(100)
        return codes

    def _keylog(self, msg):
        """Append a line to $SB_AGENTS_KEYLOG when set (key-encoding debugging)."""
        path = os.environ.get("SB_AGENTS_KEYLOG")
        if not path:
            return
        try:
            with open(path, "a") as f:
                f.write(msg + "\n")
        except OSError:
            pass

    @staticmethod
    def _flush_keys():
        try:
            curses.flushinp()
        except curses.error:
            pass

    def _read_escape_seq(self):
        """
        Collect the bytes trailing a just-read ESC. Returns "" for a lone
        Escape keypress; otherwise the sequence chars (e.g. "[1;3D" for
        alt-left on terminals whose sequences ncurses doesn't translate,
        or "b" for meta-b style alt keys). Keys ncurses already translated
        (e.g. the backspace of alt-backspace) are recorded by name, as
        "<KEY_BACKSPACE>", so they are not mistaken for a lone Esc.

        Returns _PASTE_SEQ when a bracketed-paste start marker (ESC[200~)
        is detected; the paste content is stored in self._paste_buf.
        """
        seq = ""
        codes = self._esc_pending
        self._esc_pending = None
        if codes is None:
            codes = self._burst_codes()
        self._esc_codes = codes
        for nxt in codes:
            if 0 <= nxt <= 255:
                seq += chr(nxt)
            else:
                if nxt == curses.KEY_BACKSPACE:
                    name = "KEY_BACKSPACE"
                else:
                    try:
                        name = curses.keyname(nxt).decode()
                    except (ValueError, OverflowError,
                            AttributeError, curses.error):
                        name = str(nxt)
                seq += f"<{name}>"
        self._keylog(f"esc: {seq[:60]!r}")
        if seq == "[27u":
            return ""  # kitty keyboard protocol's lone Esc
        if seq.startswith("[200~"):
            content = seq[5:]
            end = "\x1b[201~"
            idx = content.find(end)
            if idx >= 0:
                self._paste_buf = _latin1_to_utf8(content[:idx])
            else:
                self._paste_buf = content
                self._drain_paste()
            return _PASTE_SEQ
        return seq

    def _real_escape(self):
        """
        True if a just-read ESC was a lone keypress. When ncurses fails to
        translate a terminal sequence (e.g. unknown modifier combos), the
        ESC prefix leaks through — swallow the trailing bytes and treat it
        as no-op instead of quitting.
        """
        return self._read_escape_seq() == ""

    @staticmethod
    def decode_csi_key(seq):
        """
        Decode a CSI-u or xterm modifyOtherKeys escape sequence for a
        Ctrl/letter combo into the C0 control byte the key handler expects
        — e.g. Ctrl-R arrives as "[114;5u" (CSI-u) or "[27;5;114~"
        (modifyOtherKeys) when the terminal has that mode on (as Claude
        Code's /terminal-setup enables for iTerm2), not as raw byte 18.
        Returns the control byte (1-26) or None. Shift-Space ("[27;2;32~"
        / "[32;2u") decodes to a plain space (32) so it acts like the
        spacebar. Only Ctrl+letter and Shift-Space are decoded; other
        modifiers/keys return None.
        """
        m = re.match(r"\[(\d+);(\d+)u$", seq)
        if m:
            codepoint, mods = int(m.group(1)), int(m.group(2))
        else:
            m = re.match(r"\[27;(\d+);(\d+)~$", seq)
            if not m:
                return None
            mods, codepoint = int(m.group(1)), int(m.group(2))
        if codepoint == 32:
            return 32 if mods - 1 == 1 else None  # Shift only
        if not (mods - 1) & 4:  # modifier bitmask: Ctrl is bit 2 (value 4)
            return None
        if 97 <= codepoint <= 122:  # lower-case → upper
            codepoint -= 32
        if 65 <= codepoint <= 90:
            return codepoint - 64  # Ctrl-A=1 … Ctrl-R=18 … Ctrl-Z=26
        return None

    @staticmethod
    def decode_shifted_key(seq):
        """
        The printable ASCII character (33..126) a Shift-only or unmodified
        key arrives as under CSI-u / kitty / modifyOtherKeys — tmux
        `extended-keys always` re-encodes every Shift chord this way, so
        `N` stops being a bare byte — else None.
        """
        m = re.match(r"\[(\d+)(?::(\d*))?(?::\d+)?;(\d+)(?::\d+)?u$", seq)
        if m:
            codepoint, alternate, mods = int(m.group(1)), m.group(2), int(m.group(3))
        else:
            m = re.match(r"\[27;(\d+);(\d+)~$", seq)
            if not m:
                return None
            mods, codepoint, alternate = int(m.group(1)), int(m.group(2)), None
        shift = mods - 1
        if shift not in (0, 1) or not 33 <= codepoint <= 126:
            return None
        if shift and alternate:
            shifted = int(alternate)
            return shifted if 33 <= shifted <= 126 else None
        if shift and 97 <= codepoint <= 122:
            return codepoint - 32
        return codepoint

    @staticmethod
    def decode_alt_key(seq):
        """Codepoint of an Alt-only chord sent as CSI-u "[98;3u" or
        modifyOtherKeys "[27;3;98~" (mods 3 = 1 + Alt), else None."""
        m = re.match(r"\[(\d+);3u$", seq)
        if m:
            return int(m.group(1))
        m = re.match(r"\[27;3;(\d+)~$", seq)
        return int(m.group(1)) if m else None

    @staticmethod
    def decode_ctrl_alt_key(seq):
        """
        Decode a Ctrl+Alt+letter chord to its C0 control byte, or None.
        Terminals send it as ESC + the control byte (iTerm2 "Esc+" option),
        as CSI-u "[110;7u" or as modifyOtherKeys "[27;7;110~" (mods 7 =
        1 + Alt 2 + Ctrl 4); only sequences with BOTH bits set qualify.
        """
        if len(seq) == 1:
            return ord(seq) if 1 <= ord(seq) <= 26 else None
        m = re.match(r"\[(\d+);(\d+)u$", seq)
        if m:
            codepoint, mods = int(m.group(1)), int(m.group(2))
        else:
            m = re.match(r"\[27;(\d+);(\d+)~$", seq)
            if not m:
                return None
            mods, codepoint = int(m.group(1)), int(m.group(2))
        if (mods - 1) & 6 != 6:
            return None
        if 97 <= codepoint <= 122:
            codepoint -= 32
        if 65 <= codepoint <= 90:
            return codepoint - 64
        return None

    @staticmethod
    def decode_csi_arrow(seq):
        """
        Decode a modified up/down arrow ("[1;5A" etc). Ctrl-arrows leak
        through as "[1;5A" when terminfo lacks kUP5/kDN5 and become
        KEY_MOVE_*. Shift-arrows become KEY_SR / KEY_SF. Cmd (Super)
        with Ctrl or Alt on left/right become KEY_PANEL_SWITCH. Returns
        None for anything else.
        """
        m = re.match(r"\[1;2([CD])$", seq)
        if m:  # Shift-←/→ (plain Shift only)
            return curses.KEY_SLEFT if m.group(1) == "D" else curses.KEY_SRIGHT
        m = re.match(r"\[1;(\d+)([CD])$", seq)
        if m:
            mods = int(m.group(1)) - 1  # bitmask: Shift 1, Alt 2, Ctrl 4, Super 8
            if mods & 8 and (mods & 4 or mods & 2):  # Super (Cmd) + Ctrl or Alt
                return KEY_PANEL_SWITCH
            return None
        m = re.match(r"\[1;(\d+)([AB])$", seq)
        if not m:
            return None
        mods = int(m.group(1)) - 1  # bitmask: Shift 1, Alt 2, Ctrl 4
        up = m.group(2) == "A"
        if mods & 1:  # Ctrl+Shift stays a jump
            return curses.KEY_SR if up else curses.KEY_SF
        if mods & 4:
            return KEY_MOVE_UP if up else KEY_MOVE_DOWN
        return None

    @staticmethod
    def decode_bare_key(seq):
        """
        ncurses keycode for an unmodified cursor key the terminal sent in a
        form terminfo lacks — normal-mode "[D" (kitty protocol flag 1 and
        DECCKM-off terminals) or SS3 "OD" — else None.
        """
        return _BARE_KEY_SEQS.get(seq)

    @staticmethod
    def decode_tooltip_key(seq):
        """KEY_TOOLTIP for Ctrl-Shift-? (also Ctrl-/ and Ctrl-?) sent as
        CSI-u "[63;6u" / "[47;5u" or modifyOtherKeys "[27;6;63~", else None."""
        m = re.match(r"\[(\d+)(?::\d*)*;(\d+)(?::\d+)?u$", seq)
        if m:
            codepoint, mods = int(m.group(1)), int(m.group(2))
        else:
            m = re.match(r"\[27;(\d+);(\d+)~$", seq)
            if not m:
                return None
            mods, codepoint = int(m.group(1)), int(m.group(2))
        if codepoint in (47, 63) and (mods - 1) & 4:
            return KEY_TOOLTIP
        return None

    def _tooltip_text(self):
        """Full text of whatever is focused: a tab, topbar / view button,
        the keep-awake button, else the selected row."""
        def button(items, idx, y):
            x0, x1, action = items[idx]
            try:
                label = self.scr.instr(y, x0, x1 - x0).decode("utf-8", "replace").strip()
            except curses.error:
                label = ""
            return f"{label or action.strip('_')} ({action.strip('_').replace('_', ' ')}) — Enter to use"
        if self._tab_focus is not None:
            return f"Tab: {TABS[self._tab_focus]} — Enter to open"
        if getattr(self, "_scope_focus", False):
            return "Project folder — Enter to show the full path"
        if getattr(self, "_branch_focus", False):
            return "Git branch — Enter to switch branch, merge or see tags"
        if getattr(self, "_stuck_focus", False):
            return ("Stuck jobs: each waits on a background command in which "
                    "nothing runs — Enter to list them")
        if getattr(self, "_ram_focus", False):
            return "RAM: top processes by memory — Enter to open"
        if getattr(self, "_awake_focus", False):
            return "Stay Awake: keep this machine awake for a set time — Enter to choose"
        if getattr(self, "_cog_focus", False):
            return "Settings — Enter to open"
        if self._topbar_focus is not None and self._topbar_items:
            if (0 <= self._topbar_focus < len(self._topbar_items)
                    and self._topbar_items[self._topbar_focus][2] == "_action_setup"):
                return self._setup_tooltip()
            return button(self._topbar_items, self._topbar_focus,
                          Dashboard._topbar_y(self, self._topbar_focus))
        if self._view_focus is not None and self._view_items:
            return button(self._view_items, self._view_focus,
                          Dashboard._row_y(self, VIEW_Y))
        rows = getattr(self, "rows", None) or []
        if 0 <= self.cursor < len(rows):
            row = rows[self.cursor]
            name = row.get("full_name") or row.get("name") or ""
            state = row.get("state") or ""
            return f"{name} [{state}]" if state else str(name)
        return ""

    def _topbar_y(self, idx):
        """Screen row of topbar item `idx`: the Models row, or the Devin
        row under it when Devin wrapped (_topbar_rows)."""
        rows = getattr(self, "_topbar_rows", ()) or ()
        return rows[idx] if idx is not None and 0 <= idx < len(rows) else MODELS_Y

    def _tooltip_anchor(self):
        """(y, x0, x1) of the focused item on screen, or None when unknown."""
        w = self.scr.getmaxyx()[1]
        def span(items, idx, y):
            return (y, items[idx][0], items[idx][1])
        if self._tab_focus is not None:
            spans = self._tab_spans or []
            if self._tab_focus < len(spans):
                return (TABS_Y, spans[self._tab_focus][0], spans[self._tab_focus][1])
            return None
        if getattr(self, "_scope_focus", False):
            sp = getattr(self, "_scope_span", None)
            return (TABS_BASE_Y, sp[0], sp[1]) if sp else None
        if getattr(self, "_branch_focus", False):
            sp = getattr(self, "_branch_span", None)
            return (TABS_BASE_Y, sp[0], sp[1]) if sp else None
        if getattr(self, "_stuck_focus", False):
            sp = getattr(self, "_stuck_span", None)
            return (TABS_Y, sp[0], sp[1]) if sp else None
        if getattr(self, "_ram_focus", False):
            sp = self._ram_span
            return (getattr(self, "_ram_y", TABS_Y), sp[0], sp[1]) if sp else None
        if getattr(self, "_awake_focus", False):
            sp = self._awake_span
            return (TABS_TOP_Y, sp[0], sp[1]) if sp else None
        if getattr(self, "_cog_focus", False):
            sp = self._cog_span
            return (TABS_TOP_Y, sp[0], sp[1]) if sp else None
        if self._topbar_focus is not None and self._topbar_items:
            return span(self._topbar_items, self._topbar_focus,
                        Dashboard._topbar_y(self, self._topbar_focus))
        if self._view_focus is not None and self._view_items:
            return span(self._view_items, self._view_focus,
                        Dashboard._row_y(self, VIEW_Y))
        if self._cursor_y is not None:
            return (self._cursor_y, 0, w)
        return None

    def _show_tooltip(self):
        if self._tooltip_sticky:
            self._tooltip_sticky = False
            self._tooltip = None
            return True
        text = " ".join(self._tooltip_text().split())
        anchor = self._tooltip_anchor()
        if text and anchor:
            self._tooltip = (text, *anchor)
            self._tooltip_sticky = True
            self.flash_msg = ""
        else:
            self._tooltip = None
            self.flash_msg = text or "Nothing focused"
        return True

    @staticmethod
    def tooltip_box(text, anchor, h, w):
        """(y, x, lines, box_w) for a tiny bordered box beside anchor
        (ay, x0, x1): right of it, else left, else below, else above."""
        import textwrap
        ay, x0, x1 = anchor
        inner = max(8, min(36, w - 6))
        lines = textwrap.wrap(text, inner) or [""]
        lines = lines[: max(1, h - 4)]
        bw = max(display_width(ln) for ln in lines) + 4
        bh = len(lines) + 2
        y = max(0, min(ay - 1, h - 1 - bh))
        if x1 + 1 + bw <= w and x1 - x0 < w - 2 * bw:
            return y, x1 + 1, lines, bw
        if x0 - 1 - bw >= 0 and x1 - x0 < w - 2 * bw:
            return y, x0 - 1 - bw, lines, bw
        x = max(0, min(x0, w - bw))
        below = ay + 1
        if below + bh <= h - 1:
            return below, x, lines, bw
        return max(0, ay - bh), x, lines, bw

    def _draw_tooltip(self, h, w):
        if self._tooltip_sticky:
            text = " ".join(self._tooltip_text().split())
            anchor = self._tooltip_anchor()
            if text and anchor:
                self._tooltip = (text, *anchor)
            else:
                self._tooltip = None
        if not self._tooltip:
            return
        text, ay, x0, x1 = self._tooltip
        y, x, lines, bw = self.tooltip_box(text, (ay, x0, x1), h, w)
        attr = curses.A_REVERSE
        self._safe_addstr(y, x, "┌" + "─" * (bw - 2) + "┐", attr)
        for i, ln in enumerate(lines):
            pad = " " * (bw - 4 - display_width(ln))
            self._safe_addstr(y + 1 + i, x, "│ " + ln + pad + " │", attr)
        self._safe_addstr(y + 1 + len(lines), x, "└" + "─" * (bw - 2) + "┘", attr)

    @staticmethod
    def decode_escape_key(seq):
        """Keycode for an Esc-prefixed sequence a menu can act on — a Ctrl /
        Shift-Space chord, a modified ↑/↓ or a bare cursor key terminfo
        lacks — else None."""
        for decode in (Dashboard.decode_csi_key, Dashboard.decode_shifted_key,
                       Dashboard.decode_csi_arrow, Dashboard.decode_bare_key):
            ch = decode(seq)
            if ch is not None:
                return ch
        return None

    def _escape_key(self):
        """After a 27 was read: 27 for a lone Esc, the keycode an Esc-prefixed
        sequence decodes to, or -1 for a sequence (or paste) to ignore."""
        seq = self._read_escape_seq()
        if seq == "":
            return 27
        if seq == _PASTE_SEQ:
            self._paste_buf = None
            return -1
        decoded = self.decode_escape_key(seq)
        return -1 if decoded is None else decoded

    @staticmethod
    def translate_move_key(ch):
        """Map ncurses' extended Ctrl-↑/↓ keycodes (kUP5/kDN5) to KEY_MOVE_*."""
        if ch <= 255:
            return ch
        try:
            name = curses.keyname(ch)
        except (ValueError, OverflowError, AttributeError, curses.error):
            return ch
        if name == b"kUP5":
            return KEY_MOVE_UP
        if name == b"kDN5":
            return KEY_MOVE_DOWN
        return ch

    # Models-row buttons drawn against the right edge (Setup, ⛓ Chains, ≡).
    TOPBAR_RIGHT_ACTIONS = ("_action_setup", "_action_chain_launcher", "_global_menu")

    @staticmethod
    def _match_stop(src, idx, dst):
        """Index of the stop in `dst` directly above / below stop `idx` of
        `src`. Stops are (x0, x1, right) where `right` marks a button drawn
        against the right edge. Right-edge buttons pair up by their order
        from the right edge (the last with the last, and so on), since the
        two rows' boxes differ in width. Other buttons pick the left-side
        stop they overlap most, then the one with the nearest centre."""
        if not dst:
            return None
        if not src or idx is None or not 0 <= idx < len(src):
            return 0
        rights = [i for i, stop in enumerate(dst) if stop[2]]
        if src[idx][2] and rights:
            rank = sum(1 for stop in src[idx + 1:] if stop[2])
            return rights[max(len(rights) - 1 - rank, 0)]
        lefts = [i for i, stop in enumerate(dst) if not stop[2]] or list(range(len(dst)))
        x0, x1 = src[idx][0], src[idx][1]
        mid = (x0 + x1) / 2
        def score(i):
            a, b = dst[i][0], dst[i][1]
            return (-max(0, min(b, x1) - max(a, x0)), abs((a + b) / 2 - mid))
        return min(lefts, key=score)

    def _row_stops(self, row):
        """Focus stops of a Jobs-tab button row as (x0, x1, right), or None
        when that row has not been drawn. Rows: "tabs" (the tabs, then the
        TABS_ROW_BUTTONS on screen), "topbar" (Models row), "view" (sort /
        group)."""
        if row == "tabs":
            spans = list(self._tab_spans or [])
            if len(spans) != len(TABS):
                return None
            stops = [(a, b, False) for a, b, *_ in spans]
            for _flag, span, _action, right in self._tabs_row_buttons():
                at = getattr(self, span, None)
                if at:
                    stops.append((at[0], at[1], right))
            return stops
        if row == "topbar":
            return [(a, b, act in self.TOPBAR_RIGHT_ACTIONS)
                    for a, b, act in self._topbar_items or ()]
        return [(a, b, act in self.VIEW_RIGHT_ACTIONS)
                for a, b, act in self._view_items or ()]

    def _vertical_target(self, dst_row):
        """Index in `dst_row` of the stop above / below the focused one."""
        tabs_at = self._tabs_row_at(self._tabs_row_buttons())
        if tabs_at is not None:
            src_row, idx = "tabs", tabs_at
        elif self._topbar_focus is not None:
            src_row, idx = "topbar", self._topbar_focus
        elif self._view_focus is not None:
            src_row, idx = "view", self._view_focus
        else:
            src_row, idx = None, None
        src = self._row_stops(src_row) if src_row else None
        return self._match_stop(src, idx, self._row_stops(dst_row))

    # Buttons of the tabs row after the tab labels, in ←/→ order: the
    # attribute that says one has the focus, the span it was last drawn at,
    # what Enter / Space does, and whether ↑ / ↓ pair it with the buttons
    # drawn against the right edge of the rows below (_match_stop).
    TABS_ROW_BUTTONS = (
        ("_scope_focus", "_scope_span", "_show_project_path", False),
        ("_branch_focus", "_branch_span", "_action_branch_modal", False),
        ("_stuck_focus", "_stuck_span", "_action_stuck_list", False),
        ("_ram_focus", "_ram_span", "_show_top_memory", True),
        ("_awake_focus", "_awake_span", "_awake_menu", True),
        ("_cog_focus", "_cog_span", "_action_settings", True),
    )

    def _tabs_row_buttons(self):
        """The TABS_ROW_BUTTONS that are on screen, or have the focus."""
        return [b for b in Dashboard.TABS_ROW_BUTTONS
                if getattr(self, b[0], False) or getattr(self, b[1], None)]

    def _tabs_row_at(self, buttons):
        """Index of the focused tabs-row stop (the tabs, then `buttons`),
        None when the focus is not on that row."""
        for i, button in enumerate(buttons):
            if getattr(self, button[0], False):
                return len(TABS) + i
        return self._tab_focus

    def _tabs_row_set(self, at, buttons):
        """Put the focus on tabs-row stop `at` and on nothing else there."""
        for flag, *_ in Dashboard.TABS_ROW_BUTTONS:
            setattr(self, flag, False)
        at = max(0, min(at, len(TABS) + len(buttons) - 1))
        if at >= len(TABS):
            setattr(self, buttons[at - len(TABS)][0], True)
            self._tab_focus = None
        else:
            self._tab_focus = at

    def _focus_tabs_row(self, at):
        """Focus tabs-row stop `at` (the current tab when None). The stops
        after the tab labels are the TABS_ROW_BUTTONS on screen, in order."""
        if at is None:
            at = TABS.index(self.tab)
        self._tabs_row_set(at, self._tabs_row_buttons())

    def _tabs_row_step(self, step):
        """Move the tabs-row focus one stop left (-1) or right (1), wrapping
        at both ends."""
        buttons = self._tabs_row_buttons()
        at = self._tabs_row_at(buttons) or 0
        self._tabs_row_set((at + step) % (len(TABS) + len(buttons)), buttons)

    def _tabs_row_shift(self, step):
        """Shift-←/→ on the tabs row: move `step` stops, clamped (no wrap)."""
        buttons = self._tabs_row_buttons()
        at = self._tabs_row_at(buttons) or 0
        self._tabs_row_set(at + step, buttons)

    # The folder name and the branch name sit on the title line under the
    # tabs row (TITLE_LINE_STOPS), so the tabs-row stops drawn on the line
    # above them (the stuck chip, RAM) are reached from them with ↑, not →.
    ABOVE_SCOPE = ("_stuck_focus", "_ram_focus")
    TITLE_LINE_STOPS = ("_scope_focus", "_branch_focus")

    def _title_span(self, flag):
        """The span a title-line stop was last drawn at, or None."""
        for button in Dashboard.TABS_ROW_BUTTONS:
            if button[0] == flag:
                return getattr(self, button[1], None)
        return None

    def _above_scope_stops(self):
        """(button, span) of each ABOVE_SCOPE stop drawn on TABS_Y now."""
        out = []
        for button in self._tabs_row_buttons():
            flag, span_attr = button[0], button[1]
            at = getattr(self, span_attr, None)
            if flag not in Dashboard.ABOVE_SCOPE or not at:
                continue
            if flag == "_ram_focus" and getattr(self, "_ram_y", TABS_Y) != TABS_Y:
                continue  # RAM wrapped onto the folder's own line
            out.append((button, at))
        return out

    @staticmethod
    def _most_overlap(items, sp):
        """The item of (key, span) pairs whose span overlaps `sp` most, then
        the nearest by centre."""
        mid = (sp[0] + sp[1]) / 2
        def score(item):
            a, b = item[1][0], item[1][1]
            return (-max(0, min(b, sp[1]) - max(a, sp[0])), abs((a + b) / 2 - mid))
        return min(items, key=score)[0]

    def _title_up_target(self, flag="_scope_focus"):
        """The ABOVE_SCOPE button over title-line stop `flag`: the one it
        overlaps most, then the nearest; None when none is drawn."""
        stops = self._above_scope_stops()
        sp = self._title_span(flag)
        if not stops or not sp:
            return None
        return self._most_overlap(stops, sp)

    def _scope_up_target(self):
        return self._title_up_target("_scope_focus")

    def _title_up(self, flag="_scope_focus"):
        """↑ from a title-line stop: the stop above it, else the current tab."""
        target = self._title_up_target(flag)
        setattr(self, flag, False)
        if target is None:
            self._focus_tabs_row(None)
        else:
            setattr(self, target[0], True)

    def _scope_up(self):
        self._title_up("_scope_focus")

    def _title_right(self):
        """→ from a title-line stop: the next tabs-row stop that is not on the
        line above it (the branch name after the folder; then Stay Awake,
        …), wrapping to the first tab."""
        buttons = self._tabs_row_buttons()
        above = {b[0] for b, _ in self._above_scope_stops()}
        total = len(TABS) + len(buttons)
        at = self._tabs_row_at(buttons) or 0
        for step in range(1, total):
            nxt = (at + step) % total
            if nxt >= len(TABS) and buttons[nxt - len(TABS)][0] in above:
                continue
            self._tabs_row_set(nxt, buttons)
            return

    _scope_right = _title_right

    def _down_to_title(self, flag):
        """The title-line stop ↓ from tabs-row stop `flag` lands on: the one
        drawn under it that it overlaps most; None when it overlaps none."""
        here = None
        for button, at in self._above_scope_stops():
            if button[0] == flag:
                here = at
        if not here:
            return None
        below = []
        for stop in Dashboard.TITLE_LINE_STOPS:
            sp = self._title_span(stop)
            if sp and min(here[1], sp[1]) > max(here[0], sp[0]):
                below.append((stop, sp))
        return self._most_overlap(below, here) if below else None

    def _down_to_scope(self, flag):
        """True when ↓ from tabs-row stop `flag` lands on the folder name."""
        return self._down_to_title(flag) == "_scope_focus"
