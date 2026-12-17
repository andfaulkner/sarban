# Part of scripts/sb-agents-dash.py: _handle_prs_key, _handle_key, mouse, right-click and global menus, search key.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashKeysMouseMixin:
    def _handle_prs_key(self, ch):
        nrows = len(self.rows)
        if ch == ord("q"):
            return self._confirm_quit()
        elif ch == curses.KEY_DOWN:
            self._move_cursor(1)
        elif ch == curses.KEY_UP:
            if self._cursor_at_top():
                self._tab_focus = TABS.index(TAB_PRS)
            else:
                self._move_cursor(-1)
        elif ch in (4, curses.KEY_SF):
            self._jump_cursor(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):
            self._jump_cursor(-JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._move_cursor(self._page_step())
        elif ch == curses.KEY_PPAGE:
            self._move_cursor(-self._page_step())
        elif ch == curses.KEY_HOME:
            self.cursor = next(
                (i for i, r in enumerate(self.rows) if r.get("selectable")), 0
            )
            self._clamp_scroll()
        elif ch == curses.KEY_END:
            self.cursor = next(
                (i for i in range(nrows - 1, -1, -1)
                 if self.rows[i].get("selectable")),
                0,
            )
            self._clamp_scroll()
        elif ch == ord(" "):
            self._toggle_select()
        elif ch == ord("/") or ch == ord("f"):
            self.searching = True
            self.search = ""
        elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l"), ord("o")):
            self._action_pr_open()
        elif ch == ord("e"):
            self._toggle_pr_expand()
        elif ch == ord("."):
            self._action_menu()
        elif ch == ord("E"):
            self._action_pr_expand_all()
        elif ch == curses.KEY_LEFT:
            self._collapse_pr_at_cursor()
        elif ch == ord("v"):
            if self._pr_job_at_cursor():
                self._peek_pr_job()
            else:
                self._action_pr_thread()
        elif ch == ord("d"):
            self._action_pr_diff()
        elif ch == ord("A"):
            self._action_pr_approve()
        elif ch == ord("L"):
            self._action_pr_link_job()
        elif ch == ord("O"):
            self._action_pr_open_all_review()
        elif ch == ord("R"):
            self._action_pr_review()
        elif ch == ord("n"):
            self._action_pr_fix()
        elif ch == ord("U"):
            self._action_pr_fix_loop()
        elif ch == ord("y"):
            self._action_pr_copy()
        elif ch == ord("s"):
            self._action_pr_open_slack()
        elif ch == ord("c"):
            self._action_pr_current()
        elif ch == ord("!"):
            self._action_pr_active()
        elif ch in (ord("t"), ord("p")):
            self._action_pr_pin()
        elif ch in (ord("+"), ord("=")):
            self._action_pr_tier(1)
        elif ch in (ord("_"), ord("-")):
            self._action_pr_tier(-1)
        elif ch == ord("r"):
            self._fetch_prs(announce=True)
            self.flash_msg = "Refreshing PRs…"
        elif ch == ord("S"):
            self._action_settings()
        elif ch == ord("?"):
            self._show_help()
        elif ch == ord("m"):
            self._show_top_memory()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._clamp_scroll()
        return True

    _PENDING_ROW_KEYS = frozenset({
        ord("q"), curses.KEY_UP, curses.KEY_DOWN, 4, 21, curses.KEY_SF,
        curses.KEY_SR, curses.KEY_NPAGE, curses.KEY_PPAGE, curses.KEY_HOME,
        curses.KEY_END, ord("G") - 32, ord("/"), ord("f"), ord("s"), 9,
        ord("g"), ord("b"), ord("n"), ord("N"), 14, KEY_NEW_DEVIN, ord("r"),
        ord("S"), ord("?"), ord("m"), ord("M"), ord("u"), 25, curses.KEY_MOUSE,
        curses.KEY_RESIZE, ord("v"), ord("i"),
    })

    def _handle_key(self, ch):
        if not getattr(self, "_tooltip_sticky", False):
            self._tooltip = None
        # A bare Esc asks before quitting (so does q); an Esc-prefixed sequence is a modified key the
        # terminal sent in CSI-u / modifyOtherKeys form. Decode Ctrl+letter
        # (so Ctrl-R reaches rename even when the terminal reports it as an
        # escape sequence) and fall through; report anything unrecognised.
        if ch == 27:
            seq = self._read_escape_seq()
            if seq == "":
                if self._tab_focus is not None:
                    self._tab_focus = None
                    return True
                for flag, *_ in Dashboard.TABS_ROW_BUTTONS:
                    if getattr(self, flag, False):
                        setattr(self, flag, False)
                        return True
                if self._topbar_focus is not None:
                    self._topbar_focus = None
                    return True
                if self._view_focus is not None:
                    self._view_focus = None
                    return True
                if getattr(self, "tab", TAB_JOBS) == TAB_JIRA and self._jira_escape():
                    return True
                if getattr(self, "tab", TAB_JOBS) == TAB_DOCKER and self.search:
                    self.search = ""
                    self._rebuild_rows()
                    return True
                return self._confirm_quit()
            if seq == _PASTE_SEQ:
                nlines = self._paste_buf.count("\n") + self._paste_buf.count("\r")
                self.flash_msg = f"Pasted text ignored ({nlines} lines) — press n first"
                self._paste_buf = None
                return True
            if self.decode_tooltip_key(seq) == KEY_TOOLTIP:
                return self._show_tooltip()
            ctrl_alt = self.decode_ctrl_alt_key(seq)
            if ctrl_alt == 14:
                ch = KEY_NEW_DEVIN
            elif ctrl_alt == 1:
                ch = KEY_QUEUE_DEVIN
            else:
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    if re.match(r"\[\d", seq):
                        shown = seq.replace("\x1b", "ESC")
                        self.flash_msg = f"Unrecognised key: ESC{shown!r}"
                    return True
                ch = decoded  # dispatch as the control byte below

        if ch == 31:  # Ctrl-/ , Ctrl-? and Ctrl-Shift-? on most terminals
            return self._show_tooltip()
        ch = Dashboard.translate_move_key(ch)
        if ch in (ord("1"), ord("2"), ord("3"), ord("4"), ord("["), ord("]")):
            Dashboard._clear_button_focus(self)
            if ch == ord("1"):
                self._switch_tab(TAB_JOBS)
            elif ch == ord("2"):
                self._switch_tab(TAB_PRS)
            elif ch == ord("3"):
                self._switch_tab(TAB_JIRA)
            elif ch == ord("4"):
                self._switch_tab(TAB_DOCKER)
            else:
                step = 1 if ch == ord("]") else -1
                idx = (TABS.index(self.tab) + step) % len(TABS)
                self._switch_tab(TABS[idx])
            return True

        # ── Tab strip focus mode ─────────────────────────────────────
        if self._tab_focus is not None and not getattr(self, "zombie_mode", False):
            if ch == curses.KEY_RIGHT:
                self._tabs_row_step(1)
                return True
            elif ch == curses.KEY_LEFT:
                self._tabs_row_step(-1)
                return True
            elif ch in (curses.KEY_SLEFT, curses.KEY_SRIGHT):
                self._tabs_row_shift(
                    -BUTTON_JUMP if ch == curses.KEY_SLEFT else BUTTON_JUMP)
                return True
            elif ch in (10, curses.KEY_ENTER, ord(" ")):
                name = TABS[self._tab_focus]
                if name != self.tab:
                    self._switch_tab(name)
                return True
            elif ch == curses.KEY_UP:
                return True
            elif ch in (curses.KEY_DOWN, ord("j")):
                below_top = self._vertical_target("topbar")
                below_view = self._vertical_target("view")
                self._tab_focus = None
                if self.tab == TAB_JOBS and self._topbar_items:
                    self._topbar_focus = below_top
                elif self.tab == TAB_JOBS and self._view_items:
                    self._view_focus = below_view
                return True
            elif ch == ord("q"):
                self._tab_focus = None
                return True
            self._tab_focus = None

        # ── A focused tabs-row button: folder, branch, stuck chip, RAM, … ──
        # (→ from the last tab, ← from the first, ↑ from the Models row).
        # The folder and branch names are on the line under the chip and
        # RAM: ↑ from them goes up, ↓ from those comes back, → skips them.
        focused = next((b for b in Dashboard.TABS_ROW_BUTTONS
                        if getattr(self, b[0], False)), None)
        if focused is not None and not getattr(self, "zombie_mode", False):
            flag, action = focused[0], focused[2]
            on_title = flag in Dashboard.TITLE_LINE_STOPS
            below = (self._down_to_title(flag)
                     if ch in (curses.KEY_DOWN, ord("j")) else None)
            if ch in (10, curses.KEY_ENTER, ord(" ")):
                getattr(self, action)()
                return True
            elif on_title and ch == curses.KEY_UP:
                self._title_up(flag)
                return True
            elif on_title and ch == curses.KEY_RIGHT:
                self._title_right()
                return True
            elif below:
                setattr(self, flag, False)
                setattr(self, below, True)
                return True
            elif ch in (curses.KEY_LEFT, curses.KEY_RIGHT):
                self._tabs_row_step(1 if ch == curses.KEY_RIGHT else -1)
                return True
            elif ch in (curses.KEY_SLEFT, curses.KEY_SRIGHT):
                self._tabs_row_shift(
                    -BUTTON_JUMP if ch == curses.KEY_SLEFT else BUTTON_JUMP)
                return True
            elif ch == curses.KEY_UP:
                return True
            elif ch in (curses.KEY_DOWN, ord("j")):
                below_top = self._vertical_target("topbar")
                below_view = self._vertical_target("view")
                setattr(self, flag, False)
                if self.tab == TAB_JOBS and self._topbar_items:
                    self._topbar_focus = below_top
                elif self.tab == TAB_JOBS and self._view_items:
                    self._view_focus = below_view
                return True
            elif ch == ord("q"):
                setattr(self, flag, False)
                return True
            setattr(self, flag, False)

        # ── Topbar focus mode ────────────────────────────────────────
        if self._topbar_focus is not None and self._topbar_items:
            if ch == curses.KEY_RIGHT:
                self._topbar_focus = (
                    (self._topbar_focus + 1) % len(self._topbar_items)
                )
                return True
            elif ch == curses.KEY_LEFT:
                self._topbar_focus = (
                    (self._topbar_focus - 1) % len(self._topbar_items)
                )
                return True
            elif ch == curses.KEY_SLEFT:
                self._topbar_focus = max(0, self._topbar_focus - BUTTON_JUMP)
                return True
            elif ch == curses.KEY_SRIGHT:
                self._topbar_focus = min(
                    len(self._topbar_items) - 1,
                    self._topbar_focus + BUTTON_JUMP)
                return True
            elif ch in (10, curses.KEY_ENTER):
                focus = self._topbar_focus
                _, _, action = self._topbar_items[focus]
                getattr(self, action)()
                self._topbar_focus = focus
                return True
            elif ch == curses.KEY_UP:
                above = self._vertical_target("tabs")
                self._topbar_focus = None
                self._focus_tabs_row(above)
                return True
            elif ch in (curses.KEY_DOWN, ord("j")):
                below = self._vertical_target("view")
                self._topbar_focus = None
                if self._view_items:
                    self._view_focus = below
                return True
            elif ch == ord("q"):
                self._topbar_focus = None
                return True
            # Any other key exits topbar and falls through
            self._topbar_focus = None

        # ── View block focus mode (sort / group boxes) ───────────────
        if self._view_focus is not None and self._view_items:
            if ch == curses.KEY_RIGHT:
                self._view_focus = (self._view_focus + 1) % len(self._view_items)
                return True
            elif ch == curses.KEY_LEFT:
                self._view_focus = (self._view_focus - 1) % len(self._view_items)
                return True
            elif ch == curses.KEY_SLEFT:
                self._view_focus = max(0, self._view_focus - BUTTON_JUMP)
                return True
            elif ch == curses.KEY_SRIGHT:
                self._view_focus = min(
                    len(self._view_items) - 1,
                    self._view_focus + BUTTON_JUMP)
                return True
            elif ch in (10, curses.KEY_ENTER):
                focus = self._view_focus
                _, _, action = self._view_items[focus]
                getattr(self, action)()
                self._view_focus = focus
                return True
            elif ch == curses.KEY_UP:
                above_top = self._vertical_target("topbar")
                above_tabs = self._vertical_target("tabs")
                self._view_focus = None
                if self._topbar_items:
                    self._topbar_focus = above_top
                else:
                    self._focus_tabs_row(above_tabs)
                return True
            elif ch in (curses.KEY_DOWN, ord("j"), ord("q")):
                self._view_focus = None
                return True
            # Any other key exits the view block and falls through
            self._view_focus = None

        if ch == KEY_PANEL_SWITCH:
            if getattr(self, "panel_job", None):
                self._action_panel_switch()
            return True

        if getattr(self, "tab", TAB_JOBS) == TAB_PRS:
            return self._handle_prs_key(ch)
        if getattr(self, "tab", TAB_JOBS) == TAB_JIRA:
            return self._handle_jira_key(ch)
        if getattr(self, "tab", TAB_JOBS) == TAB_DOCKER:
            return self._handle_docker_key(ch)

        nrows = len(self.rows)

        if ch == ord("x") and is_pending_id(self._cursor_row_id()):
            self._discard_pending_launch(self._cursor_row_id())
            return True

        if (is_pending_id(self._cursor_row_id())
                and ch not in self._PENDING_ROW_KEYS):
            self.flash_msg = PENDING_ROW_MSG
            return True

        if ch == ord("q"):
            return self._confirm_quit()
        elif ch == curses.KEY_DOWN:
            self._move_cursor(1)
        elif ch == curses.KEY_UP:
            if not self._cursor_at_top():
                self._move_cursor(-1)
            elif self._view_items:
                self._view_focus = 0
            elif self._topbar_items:
                self._topbar_focus = 0
            else:
                self._tab_focus = TABS.index(self.tab)
        elif ch in (4, curses.KEY_SF):  # Ctrl-D / Shift+↓
            self._jump_cursor(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):  # Ctrl-U / Shift+↑
            self._jump_cursor(-JUMP_ROWS)
        elif ch in (ord("<"), KEY_MOVE_UP):
            self._action_move(-1)
        elif ch in (ord(">"), KEY_MOVE_DOWN):
            self._action_move(1)
        elif ch == curses.KEY_NPAGE:
            self._move_cursor(self._page_step())
        elif ch == curses.KEY_PPAGE:
            self._move_cursor(-self._page_step())
        elif ch == curses.KEY_HOME or ch == ord("G") - 32:
            self.cursor = 0
            self._clamp_scroll()
        elif ch == curses.KEY_END:
            self.cursor = max(0, nrows - 1)
            self._clamp_scroll()
        elif ch == ord(" "):
            self._toggle_select()
        elif ch == ord("/") or ch == ord("f"):
            self.searching = True
            self.search = ""
        elif ch == 9:  # Tab: over to the job in the side panel
            self._action_panel_tab()
        elif ch == ord("s"):
            self.sort_idx = SORT_MODES.index(
                next_sort_mode(
                    SORT_MODES[self.sort_idx], self._show_group_column(),
                    self.pinned_sort_modes,
                )
            )
            self._persist_view_mode()
            self._rebuild_rows()
        elif ch == ord("g"):
            self._set_group_mode(
                next_group_mode(GROUP_MODES[self.group_idx], self.pinned_group_modes)
            )
        elif ch == ord("b"):
            self._action_pick_group_mode()
        elif ch == ord("."):
            self._action_menu()
        elif ch == ord("*"):
            self._action_toggle_scope()
        elif ch == ord("e"):
            self._toggle_expand()
        elif ch == ord("E"):
            self._action_expand_all()
        elif ch == curses.KEY_LEFT:
            if getattr(self, "panel_job", None) and Dashboard._panel_row_is_open(
                    self, Dashboard._cursor_job_row(self)):
                self._action_close_panel()  # a second ← collapses as before
            else:
                self._collapse_chain_at_cursor()
        elif Dashboard._setup_cta_key(self, ch):
            pass  # Enter on the Setup button of an empty, not set up Jobs tab
        elif ch == 10 or ch == curses.KEY_ENTER or ch == curses.KEY_RIGHT or ch == ord("l"):
            self._enter_job()
        elif ch == ord("o") and getattr(self, "panel_hosted", False):
            self._action_find_open_job()
        elif ch == ord("O") and getattr(self, "panel_hosted", False):
            self._action_open_full()
        elif ch == ord("v"):
            self._peek_job()
        elif ch == ord("w"):
            self._action_toggle_full_name()
        elif ch == ord("i"):
            self._action_view_prompt()
        elif ch == 15:  # Ctrl-O: model / effort of a queued job
            self._action_queued_model_effort()
        elif ch == ord("I"):
            self._action_prompt_history()
        elif ch == ord("L"):
            self._action_link_pr()
        elif ch == ord("P"):
            self._action_open_job_prs()
        elif ch == ord("R"):
            self._action_pr_review()
        elif ch == ord("F"):
            self._action_pr_fix()
        elif ch == ord("U"):
            self._action_pr_fix_loop()
        elif ch == ord("J"):
            self._action_jump_pr_tab()
        elif ch in (ord("n"), 14):
            self._action_new_job()
        elif ch in (ord("N"), KEY_NEW_DEVIN):
            if devin_available():
                self._action_new_devin()
        elif ch == ord("d"):
            row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
            if row is not None and (
                row["kind"] == ROW_JOB_PR
                or (row["kind"] == ROW_JOBGROUP_HEADER and row.get("pr_url"))
            ):
                self._action_pr_diff()
            else:
                self._action_duplicate()
        elif ch == ord("A"):
            self._action_queue_after()
        elif ch == KEY_QUEUE_DEVIN:
            if devin_available():
                self._action_queue_after_devin()
        elif ch == ord("C"):
            self._action_queue_editor()
        elif ch == ord("Q"):
            self._action_move_to_queue()
        elif ch == 19 and self.tab == TAB_JOBS:  # Ctrl-S: save the view
            self._action_save_view()
        elif ch == 12 and self.tab == TAB_JOBS:  # Ctrl-L: load a saved view
            self._action_load_view()
        elif ch == ord("u"):
            self._action_undo()
        elif ch == 25:  # Ctrl-Y; Ctrl-Shift-Y is the same byte, or a CSI-u chord decoded above
            self._action_redo()
        elif ch == ord("H"):
            self._action_chain_launcher()
        elif ch == ord("M"):
            self._action_pick_job_mode()
        elif ch == ord("B"):
            self._action_queued_backend()
        elif ch == ord("c"):
            self._action_current()
        elif ch == ord("!"):
            self._action_active()
        elif ch == ord("G"):
            self._action_new_group()
        elif ch == 7:
            self._action_add_to_group()
        elif ch == ord("y"):
            self._action_copy()
        elif ch in (ord("p"), ord("t")):
            self._action_pin()
        elif ch == ord("D"):
            self._action_done()
        elif ch in (ord("+"), ord("=")):
            self._action_tier(1)
        elif ch in (ord("_"), ord("-")):
            self._action_tier(-1)
        elif ch == ord("a"):
            self._action_archive()
        elif ch == 18:  # Ctrl-R
            self._action_rename()
        elif ch == ord("K"):
            self._action_stop()
        elif ch == ord("W"):  # what a job waits on: the stuck dialog
            self._action_bg_command()
        elif ch == 16:  # Ctrl-P: pause / resume
            self._action_pause()
        elif ch == ord("x"):
            self._action_kill()
        elif ch == ord("X"):
            self._action_unqueue_paused()
        elif ch == ord("z"):
            self._action_zombie()
        elif ch == ord("r"):
            self._action_refresh()
        elif ch == ord("S"):
            self._action_settings()
        elif ch == ord("?"):
            self._show_help()
        elif ch == ord("m"):
            self._show_top_memory()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._clamp_scroll()
        return True

    def _handle_mouse(self):
        try:
            _, mx, my, _, bstate = curses.getmouse()
        except curses.error as e:
            self._keylog(f"mouse: getmouse failed: {e}")
            return
        self._keylog(
            f"mouse: x={mx} y={my} bstate={bstate:#x} tab={getattr(self, 'tab', '?')} "
            f"scroll={self.scroll} cursor={self.cursor} rows={len(self.rows)} "
            f"searching={self.searching} zombie={getattr(self, 'zombie_mode', False)}"
        )
        if Dashboard._is_bare_release(bstate):
            return  # e.g. the release after a click that only focused this pane
        self._on_mouse(mx, my, bstate)

    @classmethod
    def _is_bare_release(cls, bstate):
        """A button-1 release with no press or click bit: the panel host
        swallows the press of a click that only activates the dashboard
        pane, and the release that follows must not act as a click."""
        release = getattr(curses, "BUTTON1_RELEASED", 0)
        return bool(bstate & release) and not bstate & (cls._BUTTON_BITS & ~release)

    # All press/click/release bits for buttons 1-4, used to tell a real
    # button event apart from a bare wheel-down position event.
    _BUTTON_BITS = 0
    for _b in range(1, 5):
        for _ev in (
            "PRESSED", "RELEASED", "CLICKED",
            "DOUBLE_CLICKED", "TRIPLE_CLICKED",
        ):
            _BUTTON_BITS |= getattr(curses, f"BUTTON{_b}_{_ev}", 0)
    del _b, _ev

    @classmethod
    def _is_wheel_down(cls, bstate):
        """
        Wheel-down is BUTTON5_PRESSED where the curses build defines it.
        Mouse-v1 builds (macOS python3) have no button-5 bit at all and
        deliver wheel-down as a REPORT_MOUSE_POSITION event with no
        button-1..4 bits set.
        """
        b5 = getattr(curses, "BUTTON5_PRESSED", 0)
        if b5:
            return bool(bstate & b5)
        return bool(
            bstate & curses.REPORT_MOUSE_POSITION
            and not bstate & cls._BUTTON_BITS
        )

    def _on_mouse(self, mx, my, bstate):
        """
        Route a mouse event:
        - wheel scrolls the cursor;
        - a click on the sort / group boxes opens their picker;
        - a click on the column-header row sorts by that column;
        - a click on a job row opens it (chain headers toggle expansion),
          except on the PRs cell, which opens the row's first PR instead;
        - a click on a category/date/state section header folds/unfolds it.
        """
        tab_click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        if (my in (TABS_TOP_Y, TABS_Y, TABS_BASE_Y) and bstate & tab_click_mask):
            if getattr(self, "zombie_mode", False):
                return
            span = getattr(self, "_cog_span", None)
            if my == TABS_TOP_Y and span and span[0] <= mx < span[1]:
                self._action_settings()
                return
            span = getattr(self, "_awake_span", None)
            if my == TABS_TOP_Y and span and span[0] <= mx < span[1]:
                self._awake_menu()
                return
            for span_attr, act in (("_scope_span", "_show_project_path"),
                                   ("_branch_span", "_action_branch_modal")):
                span = getattr(self, span_attr, None)
                if my == TABS_BASE_Y and span and span[0] <= mx < span[1]:
                    getattr(self, act)()
                    return
            span = getattr(self, "_ram_span", None)
            ram_y = getattr(self, "_ram_y", TABS_Y)
            if my == ram_y and span and span[0] <= mx < span[1]:
                self._show_top_memory()
                return
            span = getattr(self, "_restart_span", None)
            if my == TABS_Y and span and span[0] <= mx < span[1]:
                self._action_restart_dashboard()
                return
            span = getattr(self, "_stuck_span", None)
            if my == TABS_Y and span and span[0] <= mx < span[1]:
                self._action_stuck_list()
                return
            for x0, x1, name in getattr(self, "_tab_spans", None) or ():
                if x0 <= mx < x1 and name != getattr(self, "tab", TAB_JOBS):
                    self._switch_tab(name)
                    return
            if my != TABS_Y:
                return
            span = getattr(self, "_jira_sort_span", None)
            if (span and span[0] <= mx < span[1]
                    and getattr(self, "tab", TAB_JOBS) == TAB_JIRA):
                self._jira_cycle_sort()
            span = getattr(self, "_docker_sort_span", None)
            if (span and span[0] <= mx < span[1]
                    and getattr(self, "tab", TAB_JOBS) == TAB_DOCKER):
                self._docker_cycle_sort()
            return
        span = getattr(self, "_menu_span", None)
        if (my == MODELS_Y and span and span[0] <= mx < span[1]
                and bstate & (tab_click_mask | curses.BUTTON3_CLICKED
                              | curses.BUTTON3_PRESSED)):
            self._global_menu()
            return
        # Topbar items sit on the Models row, Devin maybe on the row under
        # it (_topbar_rows). A click on that row outside Devin does nothing.
        topbar_rows = getattr(self, "_topbar_rows", ()) or ()
        if (my == MODELS_Y or my in topbar_rows) and bstate & tab_click_mask:
            for i, (x0, x1, action) in enumerate(getattr(self, "_topbar_items", ())):
                row = topbar_rows[i] if i < len(topbar_rows) else MODELS_Y
                if row == my and x0 <= mx < x1:
                    Dashboard._clear_button_focus(self)
                    getattr(self, action)()
                    if i < len(getattr(self, "_topbar_items", ())):
                        self._topbar_focus = i
                    return
            return
        if bstate & (curses.BUTTON3_CLICKED | curses.BUTTON3_PRESSED):
            self._right_click(mx, my)
            return
        if (getattr(self, "tab", TAB_JOBS) == TAB_JIRA
                and not getattr(self, "zombie_mode", False)):
            self._jira_mouse(mx, my, bstate)
            return
        if (getattr(self, "tab", TAB_JOBS) == TAB_DOCKER
                and not getattr(self, "zombie_mode", False)):
            self._docker_mouse(mx, my, bstate)
            return
        if bstate & curses.BUTTON4_PRESSED:
            self._move_cursor(-3)
            return
        if self._is_wheel_down(bstate):
            self._move_cursor(3)
            return
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        if not bstate & click_mask:
            return
        lay = self._layout()
        view_rows = tuple(
            Dashboard._row_y(self, y) for y in (VIEW_TOP_Y, VIEW_Y, TABLE_TOP_Y))
        if my in view_rows and Dashboard._has_view_block(self):
            for i, (x0, x1, action) in enumerate(self._view_items):
                if x0 <= mx < x1:
                    Dashboard._clear_button_focus(self)
                    getattr(self, action)()
                    if i < len(self._view_items):
                        self._view_focus = i
                    return
            return
        if my >= lay.rows_y:
            Dashboard._clear_button_focus(self)
            if Dashboard._setup_cta_click(self, mx, my):
                return
        if my == lay.header_y:
            if self.zombie_mode or getattr(self, "tab", TAB_JOBS) == TAB_PRS:
                return
            key = sort_key_at_x(
                mx, Dashboard._hidden_cols(self), show_group=self._show_group_column()
            )
            if key:
                self._set_sort_mode(key)
            return
        w = self.scr.getmaxyx()[1]
        if my == getattr(self, "_sticky_y", None):
            self._action_find_open_job()
            return
        y = lay.rows_y
        ri = self.scroll
        while ri < len(self.rows):
            hgt = self._row_height(ri, w)
            if my < y + hgt:
                break
            y += hgt
            ri += 1
        self._keylog(
            f"mouse: row ri={ri} row_y={y} "
            f"kind={self.rows[ri]['kind'] if ri < len(self.rows) else None} "
            f"id={self.rows[ri].get('id') if ri < len(self.rows) else None}"
        )
        if my < lay.rows_y or ri >= len(self.rows):
            return
        if (
            my == y
            and (rw := Dashboard._row_width(self, self.rows[ri], w)) - BTN_CELLS
            <= mx < rw
            and getattr(self, "tab", TAB_JOBS) != TAB_PRS
            and self._name_overflows(self.rows[ri], w)
        ):
            self.cursor = ri
            self._toggle_name_expand(self.rows[ri])
            return
        if (
            self.rows[ri]["kind"] == ROW_GROUP_HEADER
            and self.rows[ri].get("collapsible")
            and getattr(self, "tab", TAB_JOBS) != TAB_PRS
        ):
            self.cursor = ri
            self._toggle_group(self.rows[ri]["group_id"])
            self._clamp_scroll()
            return
        if not self.rows[ri].get("selectable", True):
            return
        self.cursor = ri
        self._clamp_scroll()
        if getattr(self, "tab", TAB_JOBS) == TAB_PRS:
            row = self.rows[ri]
            span = pr_thread_button_span(row, w, row["id"] in self.selected)
            diff_span = pr_diff_button_span(row, w, row["id"] in self.selected)
            if span and my == y and span[0] <= mx < span[1]:
                self._action_pr_thread()
            elif diff_span and my == y and diff_span[0] <= mx < diff_span[1]:
                self._action_pr_diff()
            else:
                self._action_pr_open()
            return
        row = self.rows[ri]
        if row["kind"] == ROW_JOB_PR:
            spans = job_pr_button_spans(row, w, self._name_geometry(row, w)[0])
            method = next(
                (m for x0, x1, m in spans if my == y and x0 <= mx < x1), None
            )
            if method:
                getattr(self, method)()
            else:
                self._open_job_pr(row)
        elif (
            row["kind"] in JOB_ROW_KINDS and row.get("prs")
            and self._x_in_prs_cell(row, mx)
        ):
            self._toggle_job_prs(row)
        else:
            self._enter_job()

    def _clear_button_focus(self):
        """A click moves focus: drop the keyboard focus on any button strip."""
        self._topbar_focus = None
        self._view_focus = None
        self._tab_focus = None
        for flag, *_ in Dashboard.TABS_ROW_BUTTONS:
            setattr(self, flag, False)

    def _right_click(self, mx, my):
        """
        Right-click: move the cursor to the row under the pointer, then show
        the `.` Actions menu as a modal over the live dashboard.
        """
        if getattr(self, "zombie_mode", False):
            return
        tab = getattr(self, "tab", TAB_JOBS)
        lay = self._layout()
        if tab == TAB_JIRA:
            if my < Dashboard._row_y(self, MSG_Y):
                return
            for y0, y1, x0, x1, kind, payload in self.jira_hits or ():
                if y0 <= my < y1 and x0 <= mx < x1:
                    if kind not in ("ticket", "desc", "header", "jobs"):
                        return  # a button or other focusable region
                    self.jira_cursor = payload
                    self._action_menu(modal=True)
                    return
            self._global_menu()
            return
        elif tab == TAB_DOCKER:
            if my < lay.rows_y:
                return
            ri = self.scroll + my - lay.rows_y
            if not 0 <= ri < len(self.rows):
                self._global_menu()
                return
            self.cursor = ri
            self._clamp_scroll()
        else:
            if my < lay.rows_y:
                return
            w = self.scr.getmaxyx()[1]
            y, ri = lay.rows_y, self.scroll
            while ri < len(self.rows):
                hgt = self._row_height(ri, w)
                if my < y + hgt:
                    break
                y += hgt
                ri += 1
            if ri >= len(self.rows):
                self._global_menu()
                return
            self.cursor = ri
            self._clamp_scroll()
        self._action_menu(modal=True)

    def _global_menu(self):
        """Right-click on empty space (and ≡): a modal over the live dashboard
        with the actions that are not tied to any row (same look as `.`),
        the setup entry included."""
        entries = self._with_setup_entry(global_action_entries(
            getattr(self, "tab", TAB_JOBS), self._all_projects(),
            panel=(
                {"shift_tab": getattr(self, "panel_shift_tab", False)}
                if getattr(self, "panel_job", None) else None
            ),
        ))
        lw = max(display_width(e[0]) for e in entries)

        def label(e):
            pad = " " * (lw - display_width(e[0]))
            return [
                (e[0] + pad, 0),
                (f"  {e[1]}", curses.color_pair(C_DIM) | curses.A_DIM),
            ]

        choice = self._fuzzy_pick(
            "Actions — Dashboard", entries, label, lambda e: f"{e[0]} {e[1]}",
            footer=" Type to filter  ↑/↓=move  Enter=run  Esc=cancel",
            rank=True, modal=True,
        )
        if choice is not None:
            getattr(self, choice[2])(*choice[3])

    def _x_in_prs_cell(self, row, mx):
        hidden = Dashboard._hidden_cols(self)
        if "prs" in hidden:
            return False
        x0 = row_column_x("prs", row, hidden, self._show_group_column())
        return x0 <= mx < x0 + PRS_COL_CELLS

    def _handle_search_key(self, ch):
        if ch == 27 and not self._real_escape():
            return True
        if ch == 27:
            self.searching = False
            self.search = ""
            self._rebuild_rows()
        elif ch == 10 or ch == curses.KEY_ENTER:
            self.searching = False
            if getattr(self, "tab", None) == TAB_JIRA:
                self._jira_save_preset_pref()
        elif ch in (127, curses.KEY_BACKSPACE, 8):
            if self.search:
                self.search = self.search[:-1]
                self.selected.clear()
                self._rebuild_rows()
        elif ch == 21:  # Ctrl-U
            self.search = ""
            self.selected.clear()
            self._rebuild_rows()
        elif 32 <= ch <= 126:
            self.search += chr(ch)
            self.selected.clear()
            self._rebuild_rows()
        return True
