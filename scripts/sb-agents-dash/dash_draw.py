# Part of scripts/sb-agents-dash.py: view block, draw.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashDrawMixin:
    # ── Drawing ────────────────────────────────────────────────────────

    # View-block boxes drawn against the right edge of the row; the rest pack
    # from the left. Saved views (docs/todos/todo-agents-saved-views.md):
    # save / load, hotkeys Ctrl-S / Ctrl-L.
    VIEW_RIGHT_ACTIONS = ("_action_save_view", "_action_load_view")

    # Toggle chips that highlight (reverse) when on.
    _LIT_TOGGLE_ACTIONS = frozenset((
        "_action_toggle_hide_done", "_toggle_prioritize",
        "_toggle_flat_view",
        "_action_toggle_only_chains", "_action_toggle_only_groups",
        "_action_toggle_only_queues",
    ))

    def _draw_view_block(self, w, sort_name, group_name):
        rule = list("─" * max(w - 1, 0))
        hide_on = getattr(self, "hide_done", False)
        prio_on = getattr(self, "prioritize", True)
        flat_on = getattr(self, "flat_view", False)
        chains_on = getattr(self, "only_chains", False)
        groups_on = getattr(self, "only_groups", False)
        lit = set()
        if hide_on:
            lit.add("_action_toggle_hide_done")
        if prio_on:
            lit.add("_toggle_prioritize")
        if flat_on:
            lit.add("_toggle_flat_view")
        if chains_on:
            lit.add("_action_toggle_only_chains")
        if groups_on:
            lit.add("_action_toggle_only_groups")
        if getattr(self, "only_queues", False):
            lit.add("_action_toggle_only_queues")
        flat_value = "flat" if flat_on else "grouped"
        # Right-side boxes (save/load) are placed at the right edge. Space
        # for them is reserved before left-side boxes are laid out, so a
        # left-side overflow does not prevent them from appearing. At very
        # narrow widths the right side is dropped back to what fits.
        right_defs = (
            ("", "save", " ^S", "_action_save_view"),
            ("", "load", " ^L", "_action_load_view"),
        )
        right = []
        right_used = 0
        for prefix, value, hint, action in right_defs:
            inner = len(prefix) + len(value) + len(hint) + 2
            right.append((prefix, value, hint, action, inner))
            right_used += inner + 3
        # Shrink the right side until at least sort + group still fit in
        # the left budget (their combined width is roughly 40 at most).
        MIN_LEFT = 40
        while right and 1 + right_used + MIN_LEFT > len(rule):
            dropped = right.pop()
            right_used -= dropped[4] + 3
        # Left-side boxes by priority: the first that does not fit in the
        # budget left over and every one after it are skipped.
        left = []
        used = 1
        budget = len(rule) - right_used
        for prefix, value, hint, action in (
            ("sort: ", sort_name, " s", "_action_pick_sort_mode"),
            ("group: ", group_name, " g", "_action_pick_group_mode"),
            ("", "active", "", "_action_toggle_hide_done"),
            ("", "prioritized", "", "_toggle_prioritize"),
            ("⛓ ", "chains", "", "_action_toggle_only_chains"),
            ("≣ ", flat_value, "", "_toggle_flat_view"),
            ("", "queues", "", "_action_toggle_only_queues"),
            ("", "?", "", "_action_show_legend"),
        ):
            inner = len(prefix) + len(value) + len(hint) + 2
            if used + inner + 2 > budget:
                break
            left.append((prefix, value, hint, action, inner))
            used += inner + 3
        # Screen order, which is also the ←/→ focus order: the left-hand boxes
        # from column 1, then the right-hand ones ending where the rule ends
        # (the same column as the ≡ button on the Models row).
        placed = []
        x = 1
        for box in left:
            placed.append((x, box))
            x += box[4] + 3
        x = len(rule) - sum(box[4] + 3 for box in right) + 1
        for box in right:
            placed.append((x, box))
            x += box[4] + 3
        items = []
        for i, (x, (prefix, value, hint, action, inner)) in enumerate(placed):
            self._safe_addstr(VIEW_TOP_Y, x, "╭" + "─" * inner + "╮", curses.A_DIM)
            self._safe_addstr(VIEW_Y, x, "│", curses.A_DIM)
            self._safe_addstr(VIEW_Y, x + inner + 1, "│", curses.A_DIM)
            if self._view_focus == i:
                if action in lit:
                    focus_attr = (curses.color_pair(C_CYAN)
                                  | curses.A_REVERSE | curses.A_BOLD)
                else:
                    focus_attr = (curses.color_pair(C_CYAN) | curses.A_BOLD)
                self._safe_addstr(
                    VIEW_Y, x + 1, f" {prefix}{value}{hint} ",
                    focus_attr,
                )
            elif action in lit:
                self._safe_addstr(
                    VIEW_Y, x + 1, f" {prefix}{value} ",
                    curses.A_REVERSE | curses.A_BOLD,
                )
            else:
                self._safe_addstr(VIEW_Y, x + 1, " " + prefix, curses.color_pair(C_DIM) | curses.A_DIM)
                vx = x + 1 + 1 + len(prefix)
                self._safe_addstr(VIEW_Y, vx, value, 0)
                if hint:
                    self._safe_addstr(
                        VIEW_Y, vx + len(value), hint, curses.A_BOLD | curses.A_DIM
                    )
            rule[x:x + inner + 2] = "┴" + "─" * inner + "┴"
            items.append((x, x + inner + 2, action))
        self._safe_addstr(TABLE_TOP_Y, 0, "".join(rule), curses.A_DIM)
        self._view_items = tuple(items)
        # A narrower redraw may drop boxes: keep keyboard focus on a real one.
        if self._view_focus is not None and self._view_focus >= len(items):
            self._view_focus = len(items) - 1 if items else None

    def draw(self, flush=True):
        self.scr.erase()
        self._sticky_y = None
        h, w = self.scr.getmaxyx()
        self._tab_spans = []
        self._awake_span = None
        self._cog_span = None
        self._restart_span = None
        self._stuck_span = None
        self._scope_span = None
        self._branch_span = None
        self._view_items = ()
        self._cursor_y = None
        lay = self._layout()
        if h < lay.rows_y + 2 or w < 40:
            self._safe_addstr(0, 0, f"Terminal too small — need 40×{lay.rows_y + 2}")
            if flush:
                self.scr.refresh()
            return

        sort_name = SORT_MODES[self.sort_idx]
        group_name = GROUP_MODES[self.group_idx]
        vis = len(self.rows)
        if self.tab == TAB_JIRA and not self.zombie_mode and self.jira_board:
            vis = self.jira_board["total"]
        sel = len(self.selected)

        # Title row: no app name; the counts (and the tab row below) say
        # where we are. Zombie mode keeps a short label since it has no tabs.
        if self.zombie_mode:
            title = " zombies"
            counts = f" {vis} idle/blocked/stuck/stale job(s)"
        else:
            title = ""
            if self.tab == TAB_PRS:
                counts = (
                    f" {len(self.prs['mine'])} mine  "
                    f"{len(self.prs['assigned'])} assigned  "
                    f"{len(self.prs['review'])} to review  "
                    f"{len(self.prs['involves'])} wider"
                )
            elif self.tab == TAB_JIRA:
                counts = self._jira_title_counts()
            elif self.tab == TAB_DOCKER:
                counts = self._docker_title_counts()
            else:
                scope = self._scope_label()
                branch = self._git_branch() if not self._all_projects() else ""
                if branch:
                    counts = f" {vis}/{self.total_jobs} jobs ─ 📂 {scope} ─ 🌿 {branch}"
                else:
                    counts = f" {vis}/{self.total_jobs} jobs ─ 📂 {scope}"
        if sel:
            counts += f"  [{sel} selected]"
        base_line = "─" * w
        active_base = []
        if title:
            self._safe_addstr(TABS_Y, 0, title, curses.A_BOLD)
        x = len(title)
        if not self.zombie_mode:
            x = 1
            for name, label in (
                (TAB_JOBS, "1:Jobs"), (TAB_PRS, "2:PRs"), (TAB_JIRA, "3:Jira"),
                (TAB_DOCKER, "4:Docker"),
            ):
                inner = len(label) + 2
                active = name == self.tab
                attr = curses.A_BOLD if active else curses.A_DIM
                self._safe_addstr(TABS_TOP_Y, x, "╭" + "─" * inner + "╮", attr)
                if (self._tab_focus is not None
                        and TABS[self._tab_focus] == name):
                    self._safe_addstr(TABS_Y, x, "│", attr)
                    self._safe_addstr(TABS_Y, x + inner + 1, "│", attr)
                    self._safe_addstr(
                        TABS_Y, x + 1, f" {label} ",
                        curses.color_pair(C_CYAN) | curses.A_BOLD,
                    )
                else:
                    self._safe_addstr(TABS_Y, x, f"│ {label} │", attr)
                if active:
                    active_base.append((x, "╯" + " " * inner + "╰"))
                else:
                    base_line = (
                        base_line[:x] + "┴" + "─" * inner + "┴"
                        + base_line[x + inner + 2:]
                    )
                self._tab_spans.append((x, x + inner + 2, name))
                x += inner + 3
            x -= 1
        counts_x = x + 1 if not self.zombie_mode else 1
        counts_text = counts + " "
        self._safe_addstr(TABS_BASE_Y, 0, base_line, curses.A_DIM)
        for bx, seg in active_base:
            self._safe_addstr(TABS_BASE_Y, bx, seg, curses.A_BOLD)
        self._safe_addstr(
            TABS_BASE_Y, counts_x, counts_text, curses.color_pair(C_DIM)
        )
        # The folder name is a button: Enter / click shows its full path.
        if (self.tab == TAB_JOBS and not self.zombie_mode
                and not self._all_projects()):
            label = self._scope_label()
            folder_marker = "📂 " + label
            at = counts_text.find(folder_marker)
            if at >= 0:
                lx = counts_x + display_width(counts_text[:at]) + display_width("📂 ")
                lw = display_width(label)
                if lx + lw <= w:
                    attr = curses.color_pair(C_DIM) | curses.A_UNDERLINE
                    if self._scope_focus:
                        attr = curses.color_pair(C_CYAN) | curses.A_UNDERLINE | curses.A_BOLD
                    self._safe_addstr(TABS_BASE_Y, lx, label, attr)
                    self._scope_span = (lx, lx + lw)
            # The branch name too: Enter / click opens the branch modal.
            branch_marker = "─ 🌿 "
            at = counts_text.find(branch_marker)
            if at >= 0:
                branch = counts_text[at + len(branch_marker):].split("  [")[0].rstrip()
                bx = counts_x + display_width(counts_text[:at + len(branch_marker)])
                bw = display_width(branch)
                if branch and bx + bw <= w:
                    attr = curses.color_pair(C_DIM) | curses.A_UNDERLINE
                    if self._branch_focus:
                        attr = curses.color_pair(C_CYAN) | curses.A_UNDERLINE | curses.A_BOLD
                    self._safe_addstr(TABS_BASE_Y, bx, branch, attr)
                    self._branch_span = (bx, bx + bw)
        if self._scope_focus and not self._scope_span:
            self._scope_focus = False
        if self._branch_focus and not self._branch_span:
            self._branch_focus = False
        # Digital 24-hour clock, top right (row 0 is empty right of the tab tops).
        clock = format_clock()
        clock_x = w - 1 - len(clock)
        if clock_x > x + 2:
            self._safe_addstr(TABS_TOP_Y, clock_x, clock, curses.A_BOLD)
            # Settings cog, left of the clock; awake button left of the cog.
            # Both drop words, then the awake button, as the row narrows.
            self._draw_top_right(clock_x, x)
        if self._cog_focus and not self._cog_span:
            self._cog_focus = False
        if self._awake_focus and not self._awake_span:
            self._awake_focus = False  # button hidden (narrow): drop its focus
        ram_text = _get_system_ram()
        self._ram_span = None
        self._ram_y = TABS_Y
        ram_on_tabs_row = self.tab == TAB_JOBS and not self.zombie_mode
        if ram_text and not ram_on_tabs_row:
            ram_full = f" {ram_text} "
            rx = w - 1 - len(ram_full)
            if rx > counts_x + len(counts_text):
                self._safe_addstr(TABS_BASE_Y, rx, ram_full, dark_attr())
        # ── Sort / group / auto — on the tabs row, right side ─────────
        self._jira_sort_span = None
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        if self.zombie_mode:
            opts = "  (oldest first)"
        elif self.tab == TAB_PRS:
            if self._prs_fetch_in_flight():
                opts = "  fetching…"
                if self.prs_data_at:
                    opts += f" (cached {pr_age(self.prs_data_at)} ago)"
            elif self.prs_fetched_at is not None:
                ago = int(time.monotonic() - self.prs_fetched_at)
                opts = f"  fetched {ago}s ago"
            elif self.prs_data_at:
                opts = f"  cached {pr_age(self.prs_data_at)} ago"
            else:
                opts = "  not fetched"
        elif self.tab == TAB_JIRA:
            opts = self._jira_title_opts()
        elif self.tab == TAB_DOCKER:
            opts = self._docker_title_opts()
        else:
            opts = ""
        if self.tab == TAB_PRS:
            every = pr_refresh_secs()
        elif self.tab == TAB_JIRA:
            every = _jira.jira_refresh_secs()
        elif self.tab == TAB_DOCKER:
            every = _docker.docker_refresh_secs()
        else:
            every = auto_refresh_secs()
        backing_off = self.tab == TAB_JIRA and (
            self._jira_backoff_secs() > 0 or self._jira_auth_blocked()
        )
        if every and not backing_off:
            opts += f"  auto:{every:g}s"
        # Draw on the tabs row, after the tab labels
        opts_x = x
        self._safe_addstr(TABS_Y, opts_x, opts, dim)
        # This dashboard is older than its code on disk: say so, as a chip
        # that restarts it when clicked.
        restart_x = opts_x + display_width(opts) + 2
        if (
            not self.zombie_mode and Dashboard._stale_code(self)
            and restart_x + display_width(RESTART_LABEL) < w - 1
        ):
            self._safe_addstr(
                TABS_Y, restart_x, RESTART_LABEL,
                curses.color_pair(C_YELLOW) | curses.A_REVERSE | curses.A_BOLD,
            )
            self._restart_span = (restart_x, restart_x + display_width(RESTART_LABEL))
            restart_x = self._restart_span[1] + 2
        # Jobs that wait on a background command in which nothing runs: a
        # red chip, so they are seen from anywhere in the table. A click,
        # or Enter while it has the focus, lists them.
        after_stuck_x = Dashboard._draw_stuck_chip(self, restart_x, w)
        # RAM button on the tabs row (Jobs tab only). Click or Enter
        # (when focused) opens the memory modal. When it does not fit
        # on TABS_Y, it wraps to TABS_BASE_Y.
        if ram_text and ram_on_tabs_row:
            ram_seg = f"  {ram_text}"
            ram_x = after_stuck_x
            ram_w = display_width(ram_seg)
            if ram_x + ram_w < w - 1:
                ram_attr = dark_attr()
                if self._ram_focus:
                    ram_attr = curses.color_pair(C_CYAN) | curses.A_UNDERLINE | curses.A_BOLD
                self._safe_addstr(TABS_Y, ram_x, ram_seg, ram_attr)
                self._ram_span = (ram_x, ram_x + ram_w)
                self._ram_y = TABS_Y
            else:
                ram_full = f" {ram_text} "
                rfx = w - 1 - len(ram_full)
                if rfx > counts_x + len(counts_text):
                    ram_attr = dark_attr()
                    if self._ram_focus:
                        ram_attr = curses.color_pair(C_CYAN) | curses.A_UNDERLINE | curses.A_BOLD
                    self._safe_addstr(TABS_BASE_Y, rfx, ram_full, ram_attr)
                    self._ram_span = (rfx, rfx + len(ram_full))
                    self._ram_y = TABS_BASE_Y
        if self._ram_focus and not self._ram_span:
            self._ram_focus = False
        if self.tab == TAB_JIRA and self._jira_cache_is_stale():
            start = opts.find("cached ")
            end = opts.find(" ago", start) + 4
            self._safe_addstr(
                TABS_Y, opts_x + display_width(opts[:start]), opts[start:end],
                self._jira_tone_styles()["sync.warn"],
            )
        if self.tab == TAB_JIRA and not self.zombie_mode:
            self._jira_sort_span = (opts_x, opts_x + len("  sort:" + self.jira_sort))
        self._docker_sort_span = None
        if self.tab == TAB_DOCKER and not self.zombie_mode:
            if self.docker_error:
                self._safe_addstr(TABS_Y, opts_x, opts, curses.color_pair(C_YELLOW))
            elif opts.startswith("  sort:"):
                self._docker_sort_span = (
                    opts_x, opts_x + len(f"  sort:{self.docker_sort}▲"),
                )

        # ── Models row: Claude model + effort + rate limits + Devin ────
        self._claude_model_span = None
        self._effort_span = None
        self._job_mode_span = None
        self._devin_model_span = None
        self._menu_span = None
        self._flat_span = None
        self._chains_span = None
        self._setup_span = None
        self._setup_cta_span = None
        self._topbar_items = ()
        if self.tab == TAB_JOBS:
            rx = 1
            claude_model = _get_model()
            effort_segs = _get_effort()
            rate_segs = _get_rate_limits()
            model_segs = format_model(claude_model)
            topbar = []

            # Claude: model, effort, the mode new jobs start in (always
            # shown, so there is always something to click), rate limits.
            self._safe_addstr(MODELS_Y, rx, "Claude ", curses.color_pair(C_DIM))
            rx += len("Claude ")
            chips = []
            if model_segs:
                chips.append((*model_segs[0], "_action_pick_claude_model"))
            if effort_segs:
                chips.append((*effort_segs[0], "_action_pick_effort"))
            job_mode = getattr(self, "job_mode", JOB_MODE_DEFAULT)
            chips.append((
                job_mode_chip(job_mode), JOB_MODE_COLORS.get(job_mode, C_DIM),
                "_action_pick_job_mode",
            ))
            for i, (text, cp, action) in enumerate(chips):
                if i:
                    self._safe_addstr(MODELS_Y, rx, "  ", curses.color_pair(C_DIM))
                    rx += 2
                attr = curses.color_pair(cp)
                if cp != C_DIM:
                    attr |= curses.A_BOLD
                self._safe_addstr(MODELS_Y, rx, text, attr)
                span = (rx, rx + len(text))
                rx = span[1]
                topbar.append((*span, action))
                if action == "_action_pick_claude_model":
                    self._claude_model_span = span
                elif action == "_action_pick_effort":
                    self._effort_span = span
                else:
                    self._job_mode_span = span
            if rate_segs:
                self._safe_addstr(MODELS_Y, rx, "  ", curses.color_pair(C_DIM))
                rx += 2
            for text, cp in rate_segs:
                attr = curses.color_pair(cp)
                if cp != C_DIM:
                    attr |= curses.A_BOLD
                self._safe_addstr(MODELS_Y, rx, text, attr)
                rx += len(text)

            # Devin model — shown only when the devin CLI is available
            self._devin_model_span = (0, 0)
            if devin_available():
                devin_model = _get_devin_model()
                rx += 3
                self._safe_addstr(MODELS_Y, rx, "Devin ", curses.color_pair(C_DIM))
                rx += len("Devin ")
                d_x0 = rx
                if devin_model:
                    d_name = model_display_name(devin_model)
                    d_cp = model_color(devin_model)
                else:
                    d_name = "not set"
                    d_cp = C_DIM
                d_attr = curses.color_pair(d_cp)
                if d_cp != C_DIM:
                    d_attr |= curses.A_BOLD
                else:
                    d_attr |= curses.A_DIM
                self._safe_addstr(MODELS_Y, rx, d_name, d_attr)
                rx += len(d_name)
                self._devin_model_span = (d_x0, rx)
                topbar.append((d_x0, rx, "_action_pick_devin_model"))

            # ≡ button: global options, right edge of the row. Dropped when
            # the row has no room left for it.
            menu_label = self.MENU_LABEL
            mx0 = w - 1 - display_width(menu_label)
            if mx0 > rx + 2:
                self._safe_addstr(
                    MODELS_Y, mx0, menu_label,
                    curses.color_pair(C_DIM) | curses.A_REVERSE
                )
                self._menu_span = (mx0, mx0 + display_width(menu_label))
                # ⛓ Chains button (chain launcher, H), left of ≡. Dropped
                # when the row has no room left for it.
                chains_label = self.CHAINS_LABEL
                cx0 = mx0 - 1 - display_width(chains_label)
                if cx0 > rx + 2:
                    self._safe_addstr(
                        MODELS_Y, cx0, chains_label,
                        curses.color_pair(C_DIM) | curses.A_REVERSE
                    )
                    self._chains_span = (cx0, cx0 + display_width(chains_label))
                    # Setup / Rerun setup, left of Chains: the first to go
                    # on a narrow row.
                    setup_item = self._draw_setup_button(cx0, rx)
                    if setup_item is not None:
                        topbar.append(setup_item)
                    topbar.append(
                        (cx0, self._chains_span[1], "_action_chain_launcher")
                    )
                topbar.append((mx0, self._menu_span[1], "_global_menu"))

            self._topbar_items = tuple(topbar)

            # Topbar focus highlight
            tf = self._topbar_focus
            if tf is not None and 0 <= tf < len(topbar):
                x0, x1, action = topbar[tf]
                # Filled buttons redraw their own label, filled in the focus
                # colour. instr() counts bytes, not cells, so reading back a
                # label with a multi-byte glyph (⛓, ≡) would stop short.
                button_label = {
                    "_action_chain_launcher": self.CHAINS_LABEL,
                    "_global_menu": self.MENU_LABEL,
                    "_action_setup": self._setup_label(),
                }.get(action)
                if button_label is not None:
                    self._safe_addstr(
                        MODELS_Y, x0, button_label,
                        curses.color_pair(C_CYAN) | curses.A_REVERSE | curses.A_BOLD,
                    )
                else:
                    try:
                        text = self.scr.instr(MODELS_Y, x0, x1 - x0).decode(
                            "utf-8", "replace")
                        self._safe_addstr(
                            MODELS_Y, x0, text,
                            curses.color_pair(C_CYAN) | curses.A_UNDERLINE | curses.A_BOLD,
                        )
                    except curses.error:
                        pass

        # Search bar or flash message
        y = MSG_Y
        if self.searching:
            prompt = f" > {self.search}"
            self._safe_addstr(
                y, 0, prompt, curses.color_pair(C_GREEN)
            )
            filt_count = f"  {vis} match"
            self._safe_addstr(
                y, len(prompt), filt_count,
                curses.color_pair(C_DIM) | curses.A_DIM
            )
        elif self.search:
            prompt = f" filter: {self.search}"
            self._safe_addstr(
                y, 0, prompt, curses.color_pair(C_DIM)
            )
        elif self.flash_msg:
            self._safe_addstr(
                y, 0, f" {self.flash_msg}",
                curses.color_pair(C_YELLOW) | curses.A_BOLD
            )
        elif self.tab == TAB_JIRA and (
            self.jira is None or self.jira.client is None
        ):
            self._safe_addstr(y, 0, "")
        elif self.tab == TAB_JIRA and self.jira_error:
            self._safe_addstr(
                y, 0, f" {self.jira_error}", curses.color_pair(C_YELLOW)
            )
        elif self.tab == TAB_PRS and self.prs_error:
            self._safe_addstr(
                y, 0, f" gh error: {self.prs_error}  (r=retry)",
                curses.color_pair(C_YELLOW)
            )
        elif self.tab == TAB_DOCKER and self.docker_error:
            self._safe_addstr(
                y, 0, f" {self.docker_error}  (r=retry)", curses.color_pair(C_YELLOW)
            )
        elif self.tab == TAB_PRS and self.prs_slack_error:
            self._safe_addstr(
                y, 0, f" slack: {self.prs_slack_error}  (r=retry)",
                curses.color_pair(C_DIM)
            )
        else:
            self._safe_addstr(y, 0, "")

        if lay is JOBS_LAYOUT:
            self._draw_view_block(w, sort_name, group_name)

        if self.tab == TAB_JIRA and not self.zombie_mode:
            self._draw_jira(h, w)
        elif self.tab == TAB_DOCKER and not self.zombie_mode:
            self._draw_docker(h, w)
        else:
            # Column header — segment by segment so clicks map to columns and
            # the active sort column is highlighted.
            y = lay.header_y
            x = 0
            active_sort = SORT_MODES[self.sort_idx]
            if self.tab == TAB_PRS and not self.zombie_mode:
                self._safe_addstr(y, 0, PR_COLUMN_HEADER, curses.A_DIM)
            else:
                for label, key, _col_id in visible_segments(
                    Dashboard._hidden_cols(self, w), show_group=self._show_group_column()
                ):
                    if key == active_sort:
                        attr = curses.A_BOLD | curses.A_UNDERLINE
                    else:
                        attr = curses.A_DIM
                    # Only the label's own text is marked: the padding and
                    # the gap around it stay plain.
                    text = label.strip()
                    self._safe_addstr(
                        y, x + len(label) - len(label.lstrip()), text, attr
                    )
                    x += len(label)

            # Separator
            y = lay.sep_y
            self._safe_addstr(y, 0, "─" * max(w - 1, 0), curses.A_DIM)

            # Rows
            avail = h - lay.rows_y - 1
            row_y = lay.rows_y
            ri = self.scroll
            sticky = avail > 1 and Dashboard._sticky_needed(
                self, avail, lambda i: self._row_height(i, w)
            )
            if sticky:
                avail -= 1
                Dashboard._draw_sticky_open(self, lay.rows_y + avail, w)
            self._sticky_y = lay.rows_y + avail if sticky else None
            bottom = lay.rows_y + avail
            while row_y < bottom and ri < len(self.rows):
                row = self.rows[ri]
                is_cursor = (ri == self.cursor)
                is_sel = row["id"] in self.selected
                name_x, lines = self._name_lines(row, w, is_cursor)
                lines = lines[:bottom - row_y]
                if is_cursor:
                    self._cursor_y = row_y
                self._draw_row(
                    row_y, w, row, is_cursor, is_sel,
                    name_lines=lines, name_x=name_x,
                )
                row_y += max(1, len(lines))
                ri += 1
            self._setup_cta_span = None
            if self.tab == TAB_JOBS and Dashboard._setup_cta_visible(self):
                Dashboard._draw_setup_cta(self, lay.rows_y, bottom)

        # Footer
        foot_y = h - 1
        foot = self._footer_text(w)
        self._safe_addstr(
            foot_y, 0, foot[:w],
            curses.color_pair(C_DIM) | curses.A_DIM
        )
        self._draw_tooltip(h, w)

        if flush:
            self.scr.refresh()
