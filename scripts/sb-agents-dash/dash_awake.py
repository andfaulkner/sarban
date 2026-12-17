# Part of scripts/sb-agents-dash.py: keep-awake.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# Row 0, between the tabs and the clock: the Stay Awake button, then the
# Settings cog. Each has a long and a short label; the row drops words first.
COG_LABEL = " ⚙ "
COG_SETTINGS_LABEL = " ⚙ Settings "
AWAKE_IDLE_LABEL = " ☕ Stay Awake "
AWAKE_ICON_LABEL = " ☕ "


def top_right_labels(room, awake_on, countdown=""):
    """(cog label, awake label) for row 0; None for a button that is dropped.

    room is clock_x - tabs_end. Two blank cells sit between the tabs and the
    first button, between the buttons and between the cog and the clock. The
    first level that fits is drawn: Settings + Stay Awake, cog + Stay Awake,
    cog + ☕ with the countdown, cog + bare ☕, cog alone, neither."""
    on = bool(awake_on and countdown)
    long_awake = f" ☕ Stay Awake {countdown} " if on else AWAKE_IDLE_LABEL
    short_awake = f" ☕ {countdown} " if on else AWAKE_ICON_LABEL
    for cog, awake in ((COG_SETTINGS_LABEL, long_awake), (COG_LABEL, long_awake),
                       (COG_LABEL, short_awake), (COG_LABEL, AWAKE_ICON_LABEL),
                       (COG_LABEL, None)):
        need = 2 + display_width(cog)
        if awake:
            need += 2 + display_width(awake)
        if room - need > 2:
            return cog, awake
    return None, None


class DashAwakeMixin:
    # ── Settings cog and Stay Awake button, row 0 left of the clock ───

    COG_LABEL = COG_LABEL
    COG_SETTINGS_LABEL = COG_SETTINGS_LABEL
    COG_FOCUS_MARKS = BUTTON_FOCUS_MARKS

    def _draw_top_right(self, clock_x, tabs_end):
        """Cog and awake button between the tabs (ending at tabs_end) and
        the clock (at clock_x), with the labels top_right_labels picks."""
        state = self._awake_state()
        on = bool(state.get("active"))
        countdown = _awake.format_remaining(self._awake_left(state)) if on else ""
        cog, awake = top_right_labels(clock_x - tabs_end, on, countdown)
        if cog is None:
            return
        cog_x = self._draw_cog_button(clock_x, cog)
        if awake:
            self._draw_awake_button(cog_x, awake, on)

    def _draw_cog_button(self, clock_x, label):
        """Cog button two cells left of the clock. Returns its left edge."""
        bx = clock_x - 2 - display_width(label)
        end = bx + display_width(label)
        if self._cog_focus:
            # Full-brightness bold (the neighbouring buttons stay dim).
            focus = curses.color_pair(C_CYAN) | curses.A_BOLD
            attr = focus | curses.A_REVERSE
            self._safe_addstr(TABS_TOP_Y, bx - 1, self.COG_FOCUS_MARKS[0], focus)
            self._safe_addstr(TABS_TOP_Y, end, self.COG_FOCUS_MARKS[1], focus)
        else:
            attr = curses.A_REVERSE | curses.A_BOLD
        self._safe_addstr(TABS_TOP_Y, bx, label, attr)
        self._cog_span = (bx, end)
        return bx

    # ── Keep-awake button, menu and first-run check ────────────────────
    # Logic lives in sb-agents-awake.py; this is only the UI around it.

    AWAKE_IDLE_LABEL = AWAKE_IDLE_LABEL
    AWAKE_FOCUS_MARKS = BUTTON_FOCUS_MARKS
    AWAKE_POLL_SECS = 1.0
    AWAKE_CUSTOM_PROMPT = "Keep awake for (90m, 3h, 2h30m)"

    def _awake_state(self):
        """status() at most once per AWAKE_POLL_SECS, so drawing does no
        file or process work per frame. _awake_cache = None forces a read."""
        cached = self._awake_cache
        now = time.monotonic()
        if cached is None or now - cached[1] >= self.AWAKE_POLL_SECS:
            try:
                state = _awake.status()
            except Exception:
                state = {"active": False}
            self._awake_cache = cached = (state, now)
        return cached[0]

    @staticmethod
    def _awake_left(state):
        return max(0, state.get("ends_at", 0) - time.time())

    def _draw_awake_button(self, right_x, label, on):
        """Awake button two cells left of right_x (the cog's left edge)."""
        bx = right_x - 2 - display_width(label)
        end = bx + display_width(label)
        if self._awake_focus:
            # Focus: the cyan fill the Models-row buttons use, plus a pointer
            # in the free cell on each side, so it still shows without colour.
            # The pointers sit outside the chip: the span, and so the click
            # target, is the same focused or not.
            focus = curses.color_pair(C_CYAN) | curses.A_BOLD
            attr = focus | curses.A_REVERSE
            self._safe_addstr(TABS_TOP_Y, bx - 1, self.AWAKE_FOCUS_MARKS[0], focus)
            self._safe_addstr(TABS_TOP_Y, end, self.AWAKE_FOCUS_MARKS[1], focus)
        elif on:
            attr = curses.color_pair(C_GREEN) | curses.A_REVERSE | curses.A_BOLD
        else:
            attr = curses.A_REVERSE | curses.A_DIM  # filled chip = clickable
        self._safe_addstr(TABS_TOP_Y, bx, label, attr)
        self._awake_span = (bx, end)

    def _awake_start(self, seconds):
        """Start (or replace) keep-awake. Errors go to the flash line."""
        try:
            state = _awake.start(seconds)
        except _awake.AwakeError as exc:
            self.flash_msg = f"awake: {exc}"
            self._awake_cache = None
            return
        self._awake_cache = (state, time.monotonic())
        self.flash_msg = f"Keeping awake for {_awake.format_remaining(seconds)}"

    def _awake_stop(self):
        _awake.stop()
        self._awake_cache = None
        self.flash_msg = "Keep-awake off"

    def _awake_custom(self):
        """Ask for a duration until it parses. True once started, False on Esc."""
        text, err = "", ""
        while True:
            text = self._edit_text(
                self.AWAKE_CUSTOM_PROMPT, hint=err, initial=text or "",
                editor_mode="normal",
            )
            if text is None:
                return False
            try:
                seconds = _awake.parse_duration(text)
            except ValueError as exc:
                err = str(exc)
                continue
            self._awake_start(seconds)
            return True

    def _show_project_path(self):
        """Small modal with the full path of the project folder."""
        path = self._project_dir()
        click_mask = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        cols = max(30, min(self.MENU_MAX_COLS, len(path) + 6))
        note = ""
        while True:
            h, w, put = self._menu_frame(rows=7, cols=cols)
            put(0, 0, " Project folder", curses.A_BOLD)
            put(1, 0, "─" * w, curses.A_DIM)
            for i, line in enumerate(
                    textwrap.wrap(path, max(10, w - 2), break_long_words=True,
                                  break_on_hyphens=False)[:2]):
                put(2 + i, 1, line)
            put(h - 1, 0, note or " y=copy path  Enter/Esc/q=close", dim)
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                if self._read_escape_seq() == "":
                    return
                continue
            if ch == ord("y"):
                note = (" Copied" if _copy_to_clipboard(path)
                        else " Copy failed (pbcopy unavailable)")
                continue
            if ch in (10, 13, curses.KEY_ENTER, ord("q"), ord(" ")):
                return
            if ch == curses.KEY_MOUSE:
                try:
                    _id, _mx, _my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask:
                    return

    def _awake_menu(self):
        """Modal: pick how long to keep the computer awake."""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        click_mask = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        no_tool = None if _awake.find_tool() else _awake.install_hint()
        top = 4 if no_tool else 3
        self._awake_cache = None
        sel = 0
        while True:
            state = self._awake_state()
            active = bool(state.get("active"))
            items = [(label, secs) for label, secs in _awake.MENU_DURATIONS]
            items.append(("Custom…", "custom"))
            if active:
                items.append(("Turn off", "off"))
            sel = min(sel, len(items) - 1)
            h, w, put = self._menu_frame(rows=17, cols=58)
            if active:
                left = _awake.format_remaining(self._awake_left(state))
                put(0, 0, f" Keep awake — {left} left ({state.get('tool')})", curses.A_BOLD)
            else:
                put(0, 0, " Keep awake (off)", curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            if no_tool:
                lines = textwrap.wrap(f"No keep-awake tool found. {no_tool}", max(10, w - 2))
                for i, line in enumerate(lines[:2]):
                    put(2 + i, 1, line, curses.color_pair(C_YELLOW))
            avail = max(1, h - top - 2)
            scroll = max(0, sel - avail + 1)
            row_of = {}
            for vi, (i, (label, _val)) in enumerate(
                list(enumerate(items))[scroll:scroll + avail]
            ):
                y = top + vi
                row_of[y] = i
                hot = f"{i + 1}" if i < len(_awake.MENU_DURATIONS) else " "
                put(y, 2, f" {hot}  {label:<12} ", curses.A_REVERSE if i == sel else 0)
            put(h - 1, 0, " ↑/↓=move  Enter=select  1-7=pick  Esc/q=close", dim)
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
            pick = None
            if ch == curses.KEY_MOUSE:
                try:
                    _id, _mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    pick = row_of[my]
            elif (nav := menu_nav(ch, sel, len(items), avail, vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                pick = sel
            elif ord("1") <= ch <= ord("0") + len(_awake.MENU_DURATIONS):
                pick = ch - ord("1")
            elif ch == ord("q"):
                return
            if pick is None:
                continue
            sel = pick
            value = items[pick][1]
            if value == "custom":
                if not self._awake_custom():
                    continue
            elif value == "off":
                self._awake_stop()
            else:
                self._awake_start(value)
            return

    def _start_awake_first_run(self):
        """Check for the keep-awake tool once per machine, off the UI thread."""
        def work():
            try:
                self._awake_first = _awake.first_run_check()
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _poll_awake(self):
        """Idle tick: act on the first-run check and the install result."""
        done, self._awake_install = self._awake_install, None
        if done is not None:
            self._awake_cache = None
            self.flash_msg = done.get("message", "")
        result, self._awake_first = self._awake_first, None
        if not result or not result.get("needed"):
            return
        plan = result["plan"]
        if not plan.installable:
            self.flash_msg = f"No keep-awake tool. {plan.hint}"
            _awake.mark_install_checked()
            return
        if not self._confirm(
            "Install keep-awake support?",
            ["The awake button needs a tool that is not installed.",
             f"This will run: {plan.hint}"],
        ):
            _awake.mark_install_checked()
            return
        self.flash_msg = "Installing keep-awake support…"

        def work():
            try:
                self._awake_install = _awake.install_tool()
            except Exception as exc:
                self._awake_install = {"message": f"Install failed: {exc}"}
        threading.Thread(target=work, daemon=True).start()
