# Part of scripts/sb-agents-dash.py: view block, draw.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# Chips of the view block that carry an emoji, by action, in screen order.
# Full form "<emoji> <word>"; folded to the emoji alone when the row cannot
# hold every box with full labels (docs/todos/todo-agents-compact-top-rows.md).
VIEW_CHIP_EMOJI = (
    ("_toggle_prioritize", "⭐"),
    ("_action_toggle_only_chains", "⛓️"),
    ("_toggle_flat_view", "🫓"),
    ("_action_toggle_only_queues", "📥"),
)

# Glyphs ncurses and the terminal size differently (N-class base + VS16:
# ncurses counts 1 cell, the terminal draws 2). Curses gets two blank cells
# in their place; Dashboard._write_overlays paints the glyph on top.
OVERLAY_GLYPHS = ("⛓️", "⏏️")

# The save / load boxes at the right edge: (emoji, word, key hint, action).
# Full form "<emoji> <word> <hint>"; they fold to the emoji alone together
# with the chips above.
VIEW_RIGHT_BOXES = (
    ("💾", "save", " ^S", "_action_save_view"),
    ("⏏️", "load", " ^L", "_action_load_view"),
)


def _view_right_defs(folded):
    if folded:
        return [(emoji, "", "", action)
                for emoji, _word, _hint, action in VIEW_RIGHT_BOXES]
    return [(emoji + " ", word, hint, action)
            for emoji, word, hint, action in VIEW_RIGHT_BOXES]


def _view_left_defs(sort_name, group_name, flat_value, folded):
    words = {
        "_toggle_prioritize": "prioritized",
        "_action_toggle_only_chains": "chains",
        "_toggle_flat_view": flat_value,
        "_action_toggle_only_queues": "queues",
    }
    defs = [
        ("sort: ", sort_name, " s", "_action_pick_sort_mode"),
        ("group: ", group_name, " g", "_action_pick_group_mode"),
        ("", "active", "", "_action_toggle_hide_done"),
    ]
    for action, emoji in VIEW_CHIP_EMOJI:
        if folded:
            defs.append((emoji, "", "", action))
        else:
            defs.append((emoji + " ", words[action], "", action))
    defs.append(("", "?", "", "_action_show_legend"))
    return defs


def view_block_boxes(rule_len, sort_name, group_name, flat_value):
    """
    Lay out the view block for a rule of `rule_len` cells. Returns
    (placed, folded): placed is [(x, (prefix, value, hint, action, inner))]
    in screen order, inner in cells. Full labels when every box fits;
    else the emoji chips and the save / load boxes fold to the emoji alone,
    and then today's rules apply: the right boxes shrink, then the left
    ones drop from the end.
    """
    def box(prefix, value, hint, action):
        return (prefix, value, hint, action,
                glyph_cells(prefix + value + hint) + 2)

    def build(folded):
        # Right-side boxes (save/load) are placed at the right edge. Space
        # for them is reserved before left-side boxes are laid out, so a
        # left-side overflow does not prevent them from appearing.
        right = [box(*d) for d in _view_right_defs(folded)]
        right_used = sum(b[4] + 3 for b in right)
        defs = _view_left_defs(sort_name, group_name, flat_value, folded)
        # Shrink the right side until sort + group still fit in the left
        # budget: 41 cells as before, or what the two boxes really need
        # when that is more (long names).
        min_left = max(41, 1 + box(*defs[0])[4] + 3 + box(*defs[1])[4] + 2)
        while right and right_used + min_left > rule_len:
            right_used -= right.pop()[4] + 3
        # Left-side boxes by priority: the first that does not fit in the
        # budget left over and every one after it are skipped.
        left = []
        used = 1
        budget = rule_len - right_used
        for d in defs:
            b = box(*d)
            if used + b[4] + 2 > budget:
                break
            left.append(b)
            used += b[4] + 3
        whole = len(right) == len(VIEW_RIGHT_BOXES) and len(left) == len(defs)
        return left, right, whole

    left, right, whole = build(False)
    folded = not whole
    if folded:
        left, right, _ = build(True)
    # Screen order, which is also the ←/→ focus order: the left-hand boxes
    # from column 1, then the right-hand ones ending where the rule ends
    # (the same column as the ≡ button on the Models row).
    placed = []
    x = 1
    for b in left:
        placed.append((x, b))
        x += b[4] + 3
    x = rule_len - sum(b[4] + 3 for b in right) + 1
    for b in right:
        placed.append((x, b))
        x += b[4] + 3
    return placed, folded


def _curses_text(text):
    """`text` with each overlay glyph swapped for two blank cells."""
    for g in OVERLAY_GLYPHS:
        text = text.replace(g, "  ")
    return text


def overlay_sgr(attr):
    """SGR parameters ("1;7;36") for a curses attribute, for text written
    past ncurses by Dashboard._write_overlays."""
    params = []
    if attr & curses.A_BOLD:
        params.append("1")
    if attr & curses.A_DIM:
        params.append("2")
    if attr & curses.A_REVERSE:
        params.append("7")
    try:
        fg, _bg = curses.pair_content(curses.pair_number(attr))
    except (curses.error, ValueError, TypeError):
        fg = -1
    if 0 <= fg < 8:
        params.append(str(30 + fg))
    elif 8 <= fg < 16:
        params.append(str(90 + fg - 8))
    elif fg >= 16:
        params.append(f"38;5;{fg}")
    return ";".join(params)


DEVIN_PREFIX = "Devin "
DEVIN_GAP = 3   # blank cells between the rate limits and Devin on the Models row


def models_row_buttons(w, rx, widths):
    """How many right-edge buttons of the Models row are drawn when its
    left content ends at `rx`. `widths` are the button widths in the order
    they are placed from the right edge (≡, ⛓ Chains, Setup); None ends the
    list. Each needs a blank cell to its right (≡: the last column) and
    must start right of rx + 2; the first one that does not fit ends it."""
    n, edge = 0, w - 1
    for i, width in enumerate(widths):
        if width is None:
            break
        x0 = edge - width - (1 if i else 0)
        if x0 <= rx + 2:
            break
        n, edge = n + 1, x0
    return n


def devin_wraps(w, claude_end, devin_cells, right_buttons):
    """True when the Devin entry (`devin_cells` wide, its leading gap
    included) goes on its own row under the Models row: it stays only when
    it fits whole after `claude_end` and costs the row no right-edge
    button (docs/todos/todo-agents-compact-top-rows.md, Assumption 5)."""
    end = claude_end + devin_cells
    if end > w - 1:
        return True
    return (models_row_buttons(w, end, right_buttons)
            != models_row_buttons(w, claude_end, right_buttons))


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

    # Text written straight to the terminal after the refresh: (y, x, text,
    # curses attr). Set by draw(); see _write_overlays.
    _overlays = ()
    # True once a real curses screen owns fd 1 (set in __init__). Tests and
    # the --render paths leave it False, so nothing is written to fd 1.
    _overlay_tty = False
    # What _write_overlays last wrote and when: (overlays, monotonic time),
    # or None when the glyphs may have been wiped since (a modal drawn over
    # the dashboard, a resize). draw() runs every 100 ms; rewriting the same
    # bytes each time would keep the terminal busy for good.
    _overlays_sent = None
    # Some screens repaint stdscr past draw() (the legend, the editor): a
    # glyph they wiped comes back within this many seconds at most.
    OVERLAY_REFRESH_SECS = 2.0

    def _overlay(self, y, x, text, attr):
        """Show `text` (an OVERLAY_GLYPHS glyph) at (y, x) after the next
        refresh. The caller has drawn blank cells under it in curses."""
        if not isinstance(self._overlays, list):
            self._overlays = []
        self._overlays.append((y, x, text, attr))

    def _write_overlays(self):
        """
        Paint the overlays past ncurses: save the cursor and attributes,
        move, write, restore. ncurses holds blanks in those cells, so its
        idea of the row stays right; a repaint of them wipes the glyph
        until this runs again after the next draw(flush=True). A modal
        over the dashboard draws with flush=False, so no glyph lands on it.
        """
        if not self._overlays or not self._overlay_tty:
            self._overlays_sent = None
            return
        now = time.monotonic()
        key = tuple(self._overlays)
        sent = self._overlays_sent
        if sent and sent[0] == key and now - sent[1] < self.OVERLAY_REFRESH_SECS:
            return
        self._overlays_sent = (key, now)
        out = ["\x1b7"]
        for y, x, text, attr in self._overlays:
            sgr = overlay_sgr(attr)
            out.append(f"\x1b[{y + 1};{x + 1}H\x1b[0{';' if sgr else ''}{sgr}m"
                       f"{text}\x1b[0m")
        out.append("\x1b8")
        try:
            os.write(1, "".join(out).encode("utf-8"))
        except OSError:
            pass

    def _draw_view_block(self, w, sort_name, group_name):
        rule = list("─" * max(w - 1, 0))
        lit = set()
        for action, name, default in (
            ("_action_toggle_hide_done", "hide_done", False),
            ("_toggle_prioritize", "prioritize", True),
            ("_toggle_flat_view", "flat_view", False),
            ("_action_toggle_only_chains", "only_chains", False),
            ("_action_toggle_only_groups", "only_groups", False),
            ("_action_toggle_only_queues", "only_queues", False),
        ):
            if getattr(self, name, default):
                lit.add(action)
        flat_value = "flat" if getattr(self, "flat_view", False) else "grouped"
        placed, _folded = view_block_boxes(
            len(rule), sort_name, group_name, flat_value)
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        top_y = Dashboard._row_y(self, VIEW_TOP_Y)
        view_y = Dashboard._row_y(self, VIEW_Y)
        items = []
        for i, (x, (prefix, value, hint, action, inner)) in enumerate(placed):
            self._safe_addstr(top_y, x, "╭" + "─" * inner + "╮", curses.A_DIM)
            self._safe_addstr(view_y, x, "│", curses.A_DIM)
            self._safe_addstr(view_y, x + inner + 1, "│", curses.A_DIM)
            cprefix = _curses_text(prefix)
            if self._view_focus == i:
                focus = curses.color_pair(C_CYAN) | curses.A_BOLD
                if action in lit:
                    prefix_attr = focus | curses.A_REVERSE
                else:
                    prefix_attr = focus
                self._safe_addstr(
                    view_y, x + 1, f" {cprefix}{value}{hint} ", prefix_attr,
                )
                if x > 0:
                    self._safe_addstr(
                        view_y, x - 1, BUTTON_FOCUS_MARKS[0], focus)
                self._safe_addstr(
                    view_y, x + inner + 2, BUTTON_FOCUS_MARKS[1], focus)
            elif action in lit:
                prefix_attr = curses.A_REVERSE | curses.A_BOLD
                self._safe_addstr(
                    view_y, x + 1, f" {cprefix}{value} ", prefix_attr,
                )
            else:
                prefix_attr = dim
                self._safe_addstr(view_y, x + 1, " " + cprefix, dim)
                vx = x + 2 + glyph_cells(prefix)
                self._safe_addstr(view_y, vx, value, 0)
                if hint:
                    self._safe_addstr(
                        view_y, vx + glyph_cells(value), hint, curses.A_BOLD | curses.A_DIM
                    )
            for g in OVERLAY_GLYPHS:
                at = prefix.find(g)
                if at >= 0:
                    self._overlay(
                        view_y, x + 2 + glyph_cells(prefix[:at]), g, prefix_attr)
            rule[x:x + inner + 2] = "┴" + "─" * inner + "┴"
            items.append((x, x + inner + 2, action))
        self._safe_addstr(Dashboard._row_y(self, TABLE_TOP_Y), 0, "".join(rule), curses.A_DIM)
        self._view_items = tuple(items)
        # A narrower redraw may drop boxes: keep keyboard focus on a real one.
        if self._view_focus is not None and self._view_focus >= len(items):
            self._view_focus = len(items) - 1 if items else None

    def _models_row_parts(self, w):
        """What the Models row holds, read once per draw(): the Claude chips
        `(text, colour pair, action)`, the rate-limit segments, where they
        end, Devin `(name, colour pair)` or None, the right-edge button
        widths, and whether Devin wraps onto the row under it."""
        model_segs = format_model(_get_model())
        effort_segs = _get_effort()
        rate_segs = _get_rate_limits()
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
        # Same advance as the drawing below: "Claude ", chips two apart,
        # then two blanks and the rate limits.
        claude_end = 1 + len("Claude ") + sum(len(c[0]) for c in chips)
        claude_end += 2 * (len(chips) - 1)
        if rate_segs:
            claude_end += 2 + sum(len(t) for t, _cp in rate_segs)
        devin = None
        if devin_available():
            devin_model = _get_devin_model()
            if devin_model:
                devin = (model_display_name(devin_model), model_color(devin_model))
            else:
                devin = ("not set", C_DIM)
        setup_label = self._setup_button_label()
        buttons = (
            display_width(self.MENU_LABEL), display_width(self.CHAINS_LABEL),
            display_width(setup_label) if setup_label else None,
        )
        wraps = devin is not None and devin_wraps(
            w, claude_end,
            DEVIN_GAP + len(DEVIN_PREFIX) + display_width(devin[0]), buttons,
        )
        return {
            "chips": chips, "rate_segs": rate_segs, "claude_end": claude_end,
            "devin": devin, "wraps": wraps,
        }

    def draw(self, flush=True):
        self.scr.erase()
        self._sticky_y = None
        h, w = self.scr.getmaxyx()
        # The Models row decides first: a Devin row under it moves every
        # row below down one, and _layout() / _row_y() read that.
        models = self._models_row_parts(w) if self.tab == TAB_JOBS else None
        self._models_extra = 1 if models and models["wraps"] else 0
        self._tab_spans = []
        self._awake_span = None
        self._cog_span = None
        self._restart_span = None
        self._stuck_span = None
        self._scope_span = None
        self._branch_span = None
        self._view_items = ()
        self._overlays = []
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
        self._topbar_rows = ()
        if models is not None:
            rx = 1
            topbar = []
            rows = []

            # Claude: model, effort, the mode new jobs start in (always
            # shown, so there is always something to click), rate limits.
            self._safe_addstr(MODELS_Y, rx, "Claude ", curses.color_pair(C_DIM))
            rx += len("Claude ")
            for i, (text, cp, action) in enumerate(models["chips"]):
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
                rows.append(MODELS_Y)
                if action == "_action_pick_claude_model":
                    self._claude_model_span = span
                elif action == "_action_pick_effort":
                    self._effort_span = span
                else:
                    self._job_mode_span = span
            rate_segs = models["rate_segs"]
            if rate_segs:
                self._safe_addstr(MODELS_Y, rx, "  ", curses.color_pair(C_DIM))
                rx += 2
            for text, cp in rate_segs:
                attr = curses.color_pair(cp)
                if cp != C_DIM:
                    attr |= curses.A_BOLD
                self._safe_addstr(MODELS_Y, rx, text, attr)
                rx += len(text)

            # Devin model — shown only when the devin CLI is available. When
            # the Models row cannot hold it (devin_wraps), it goes on a row
            # of its own under the Models row, at the left edge.
            self._devin_model_span = (0, 0)
            if models["devin"] is not None:
                d_name, d_cp = models["devin"]
                if models["wraps"]:
                    dy, dx = MODELS_Y + 1, 1
                else:
                    dy, dx = MODELS_Y, rx + DEVIN_GAP
                self._safe_addstr(dy, dx, DEVIN_PREFIX, curses.color_pair(C_DIM))
                d_x0 = dx + len(DEVIN_PREFIX)
                d_attr = curses.color_pair(d_cp)
                if d_cp != C_DIM:
                    d_attr |= curses.A_BOLD
                else:
                    d_attr |= curses.A_DIM
                self._safe_addstr(dy, d_x0, d_name, d_attr)
                d_x1 = d_x0 + display_width(d_name)
                if not models["wraps"]:
                    rx = d_x1
                self._devin_model_span = (d_x0, d_x1)
                topbar.append((d_x0, d_x1, "_action_pick_devin_model"))
                rows.append(dy)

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
                        rows.append(MODELS_Y)
                    topbar.append(
                        (cx0, self._chains_span[1], "_action_chain_launcher")
                    )
                    rows.append(MODELS_Y)
                topbar.append((mx0, self._menu_span[1], "_global_menu"))
                rows.append(MODELS_Y)

            self._topbar_items = tuple(topbar)
            self._topbar_rows = tuple(rows)

            # Topbar focus highlight
            tf = self._topbar_focus
            if tf is not None and 0 <= tf < len(topbar):
                x0, x1, action = topbar[tf]
                ty = rows[tf]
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
                        ty, x0, button_label,
                        curses.color_pair(C_CYAN) | curses.A_REVERSE | curses.A_BOLD,
                    )
                else:
                    try:
                        text = self.scr.instr(ty, x0, x1 - x0).decode(
                            "utf-8", "replace")
                        self._safe_addstr(
                            ty, x0, text,
                            curses.color_pair(C_CYAN) | curses.A_UNDERLINE | curses.A_BOLD,
                        )
                    except curses.error:
                        pass

        # Search bar or flash message
        y = Dashboard._row_y(self, MSG_Y)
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

        if Dashboard._has_view_block(self):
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
            self._write_overlays()
        else:
            # A modal goes on top: when it closes, ncurses repaints the
            # cells under each glyph, so the next flush writes them again.
            self._overlays_sent = None
