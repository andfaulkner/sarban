# Part of scripts/sb-agents-dash.py: footer, row drawing, modal frame, confirm and input prompts.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashDrawRowsMixin:
    def _draw_tree_lines(self, y, row, hidden, upto):
        """The lines of the blocks `row` is in, on a screen line that has
        nothing else left of `upto` (the wrapped lines of a long name)."""
        x0 = row_state_x(row, hidden)
        for off in row.get("tree") or ():
            if 0 <= x0 + off < upto:
                self._safe_addstr(y, x0 + off, TREE_LINE, curses.A_DIM)

    def _draw_sticky_open(self, y, w):
        """`▶ open: <state> <name>   o = go to it` on the last table line,
        for an open job whose row is not on screen."""
        state, name = Dashboard._panel_job_label(self)
        text = sticky_open_text(state, name, w - 1)
        self._safe_addstr(y, 0, text, curses.A_UNDERLINE)
        self._safe_addstr(y, 1, OPEN_ROW_GLYPH, Dashboard._open_marker_attr(self))

    def _footer_text(self, w):
        if self.searching:
            foot = (
                " Type to filter  "
                "Bksp=delete  Esc=clear  Enter=keep"
            )
        elif self.zombie_mode:
            foot = (
                " ↑/↓=nav  Space=sel  Enter/→/click=open  v=peek  w=full name  "
                "W=stuck: what it waits on  K=stop  x=delete  r=refresh  Esc/z/q=back"
            )
        elif self.tab == TAB_JIRA:
            foot = _jira.footer_hints_text(JIRA_EMPTY_FOOTER_HINTS[self._jira_state()], w)
        elif self.tab == TAB_DOCKER:
            foot = (
                " 1-4=tabs  .=actions  ↑/↓=nav  Spc=sel  Enter/l=logs  i=info  "
                "R=restart  x=stop/start  t=pin  s=sort  y=copy  /=filter  "
                "r=refresh  ?=help  q=quit"
            )
        elif self.tab == TAB_PRS:
            foot = (
                " 1/2=tabs  .=actions  ↑/↓=nav  Spc=sel  Enter/o=open  v=thread  "
                "!/c/t/±=tier  O=to-review  R=review  n=fix  "
                "y=copy  e/E=jobs  L=link  /=filter  r=fetch  ?=help  q=quit"
            )
        elif (
            self.rows and self.cursor < len(self.rows)
            and self.rows[self.cursor]["kind"] == ROW_JOB_PR
        ):
            foot = (
                " ↑/↓=nav  Enter/click=open PR  d/v=diff  R=review  F=fix  J=PRs tab  L=unlink  "
                "←=collapse  .=actions  ?=help  q=quit"
            )
        else:
            foot = (
                " 1/2=tabs  .=actions  /=search  s=sort  g=group  e/E=expand  w=full name  n/^n=new job  "
                + ("N/^⌥n=devin  " if devin_available() else "")
                + "!/c/t/±=tier  G/^g=group  L=link PR  P=open PRs  R=review  F=fix  K=stop  "
                "Q=park in queue  x=delete  u=undo  ^y=redo  r=refresh  *=scope  ?=help  q=quit"
            )
            row = (self.rows[self.cursor]
                   if self.rows and self.cursor < len(self.rows) else None)
            if row is not None and row.get("state") == "stuck":
                # first, where a narrow pane still shows it
                foot = " W=stuck: what it waits on, and what to do " + foot
        if (getattr(self, "panel_hosted", False) and getattr(self, "panel_job", None)
                and not self.searching):
            foot = panel_footer_hints(
                getattr(self, "tab", TAB_JOBS) == TAB_JOBS and not self.zombie_mode,
                getattr(self, "panel_shift_tab", False),
                getattr(self, "panel_zoomed", False),
            ) + foot
        return foot

    def _draw_row(self, y, w, row, is_cursor, is_sel,
                  name_lines=None, name_x=None):
        """One table row. While the job pane is active the cursor row is
        drawn plain with a hollow marker; the open job's row is underlined
        and points at the panel with a ▶ at the right edge."""
        hollow = is_cursor and Dashboard._hollow_cursor(self)
        is_open = Dashboard._panel_row_is_open(self, row)
        rw = Dashboard._row_width(self, row, w)
        Dashboard._draw_row_body(
            self, y, rw, row, is_cursor and not hollow, is_sel,
            name_lines=name_lines, name_x=name_x, is_open=is_open,
        )
        if hollow:
            self._safe_addstr(
                y, hollow_cursor_x(row, Dashboard._hidden_cols(self, w)), HOLLOW_CURSOR_GLYPH,
                curses.A_BOLD,
            )
        if is_open:
            self._safe_addstr(
                y, rw, " " + OPEN_ROW_GLYPH, Dashboard._open_marker_attr(self),
            )

    def _draw_row_body(self, y, w, row, is_cursor, is_sel,
                       name_lines=None, name_x=None, is_open=False):
        kind = row["kind"]
        hidden = Dashboard._hidden_cols(self)

        if kind == ROW_SEPARATOR:
            self._safe_addstr(y, 2, "─" * min(w - 4, 80), curses.A_DIM)
            return

        if kind == ROW_BLOCK_END:
            # The dashed line that closes an unfolded queue or chain.
            self._safe_addstr(y, 0, block_end_text(row, hidden, w), curses.A_DIM)
            return

        if kind == ROW_PR_SECTION:
            self._safe_addstr(
                y, 0, f"   {row['name']}"[:w],
                curses.color_pair(C_MAGENTA) | curses.A_BOLD,
            )
            return

        if kind == ROW_JOB_PR:
            name_x, _ = self._name_geometry(row, w)
            spans = job_pr_button_spans(row, w, name_x)
            reserve = (w - spans[0][0]) if spans else 0
            prefix, label, title = job_pr_row_parts(row, w, name_x, reserve)
            prefix = tree_overlay(prefix, row, hidden)
            base = curses.A_REVERSE if is_cursor else 0
            suggested = curses.A_DIM if row.get("source") == "jira" else 0
            x = 0
            for text, attr in (
                (prefix, base | curses.A_DIM),
                (label, base | curses.color_pair(C_MAGENTA) | suggested),
                (title, base | curses.A_DIM),
            ):
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            for (x0, _, _), (text, _) in zip(spans, JOB_PR_BUTTONS):
                self._safe_addstr(
                    y, x0, f"[{text}]",
                    base | curses.color_pair(C_CYAN) | curses.A_BOLD,
                )
            return

        if kind == ROW_QUEUE_HEADER:
            # The same lead as a chain header: done + icon + sel, then the
            # arrow in the two cells left of the State column.
            prefix, link = block_header_lead(row, hidden, selected=is_sel)
            arrow_x, x = queue_header_x(row, hidden)
            base = curses.A_REVERSE if is_cursor else 0
            name_attr = base | queue_header_attr()
            attrs = {
                "name": name_attr,
                "note": base | curses.A_DIM,
                "failed": base | curses.color_pair(C_RED),
                "state": base | curses.color_pair(
                    STATE_COLORS.get(row.get("head_state"), C_DEFAULT)
                ),
            }
            self._safe_addstr(y, 0, prefix, base)
            self._safe_addstr(y, display_width(prefix), link, base | curses.A_DIM)
            self._safe_addstr(y, arrow_x, queue_header_arrow(row), name_attr)
            for text, style in queue_header_segments(row, w - x):
                self._safe_addstr(y, x, text, attrs[style])
                x += display_width(text)
            return

        if kind == ROW_QUEUED and row.get("chain_header"):
            # A chain queued as a queue step: a chain header at the queue's ↳.
            base = curses.A_REVERSE if is_cursor else 0
            tail_attrs = {
                "paused": base | curses.color_pair(
                    STATE_COLORS.get(_helper.STATE_PAUSED, C_DEFAULT)
                ),
                "failed": base | curses.color_pair(C_RED),
                "note": base | curses.A_DIM,
            }
            Dashboard._draw_chain_header(
                self, y, w, queued_chain_shell(row), is_cursor, is_sel, hidden,
                text=queued_chain_text(row),
                tail=[(text, tail_attrs[style])
                      for text, style in queued_chain_tail(row, hidden)],
            )
            return

        if kind == ROW_QUEUED:
            show_group = self._show_group_column()
            cells = queued_row_cells(
                row, hidden, show_group, selected=is_sel, width=w,
            )
            *_, label, tail = queued_row_parts(
                row, w, hidden, show_group, selected=is_sel,
            )
            base = curses.A_REVERSE if is_cursor else 0
            dim = base | curses.A_DIM
            # A parked row with a known job is a real job: its cells draw
            # like a job row's. A fresh queued row has not run: they are dim.
            plain_attr = dim if queued_row_is_compact(row) else base
            col_attrs = {
                "tree": dim,
                "glyph": dim,
                "state": base | curses.color_pair(
                    STATE_COLORS.get(row["state"], C_DEFAULT)
                ),
                "group": base | curses.color_pair(C_MAGENTA),
            }
            if queued_row_is_compact(row):
                # Readable, but a step below a job row's plain stamp: the
                # grey pair without A_DIM.
                col_attrs["datetime"] = base | curses.color_pair(C_DIM)
            cat_override = category_attr(row.get("category", ""))
            if cat_override is not None:
                col_attrs["category"] = base | cat_override
            # Model and effort look as they do on a job row: the model in its
            # family colour, the effort plain.
            if row.get("model"):
                col_attrs["model"] = base | curses.color_pair(
                    _short_model_color_pair(queued_model_cell(row))
                )
            if row.get("effort") in EFFORT_COLORS:
                col_attrs["effort"] = base | curses.color_pair(
                    EFFORT_COLORS[row["effort"]]
                )
            else:
                col_attrs["effort"] = base
            x = 0
            for col, text in cells:
                attr = dim if col in LEAD_COLUMNS else col_attrs.get(col, plain_attr)
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            for text, attr in ((label, base), (tail, dim)):
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            return

        if kind == ROW_PR_JOB:
            prefix, state_text, rest = pr_job_row_parts(row, w)
            base = curses.A_REVERSE if is_cursor else 0
            state_cp = STATE_COLORS.get(row["state"], C_DEFAULT)
            suggested = curses.A_DIM if row.get("source") == "jira" else 0
            x = 0
            for text, attr in (
                (prefix, base | curses.A_DIM),
                (state_text, base | curses.color_pair(state_cp) | suggested),
                (rest, base | suggested),
            ):
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            return

        if kind == ROW_PR:
            parts = pr_row_parts(row, w, selected=is_sel)
            base = curses.A_REVERSE if is_cursor else 0
            if row.get("is_issue"):
                state_cp = C_CYAN
            else:
                state_cp = C_YELLOW if row.get("is_draft") else C_GREEN
            checks_attr = {
                "ok": curses.color_pair(C_GREEN),
                "bad": curses.color_pair(C_RED),
                "pending": curses.color_pair(C_YELLOW),
                "none": curses.A_DIM,
            }.get(pr_checks_tone(row), 0)
            attrs = (
                base | curses.A_DIM, base | curses.color_pair(state_cp),
                base | checks_attr,
                base, base, base | curses.A_DIM, base, base,
            )
            x = 0
            for text, attr in zip(parts, attrs):
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            if row.get("slack_permalink") and parts[-1].startswith("💬"):
                self._safe_addstr(
                    y, x - display_width(parts[-1]), "💬",
                    base | curses.color_pair(C_CYAN) | curses.A_BOLD,
                )
            diff_span = pr_diff_button_span(row, w, selected=is_sel)
            if diff_span:
                self._safe_addstr(
                    y, diff_span[0], PR_DIFF_GLYPH,
                    base | curses.color_pair(C_CYAN) | curses.A_BOLD,
                )
            return

        if kind == ROW_GROUP_HEADER:
            # Category group headers take the category's own colour (e.g.
            # AIW → blue); other groupings (date/state) stay magenta.
            attr = category_attr(row.get("name", ""))
            if attr is None:
                attr = curses.color_pair(C_MAGENTA) | curses.A_BOLD
            lead = " " * column_x("sel", hidden)
            name = _group_header_name(row)
            if row.get("collapsible") and not row.get("expanded"):
                attr &= ~curses.A_BOLD
            if is_cursor:
                attr |= curses.A_REVERSE
            self._safe_addstr(y, 0, f"{lead}  {name}"[:w], attr)
            return

        if kind == ROW_CHAIN_HEADER:
            Dashboard._draw_chain_header(
                self, y, w, row, is_cursor, is_sel, hidden,
            )
            return

        if kind == ROW_JOBGROUP_HEADER:
            expanded = row.get("expanded")
            arrow = "▾" if expanded else "▸"
            prefix = header_row_lead(row, hidden, selected=is_sel)
            glyph = f"{arrow} {JOBGROUP_HEADER_GLYPH} "
            text = _jobgroup_header_text(row)
            attr = curses.A_BOLD if expanded else curses.A_DIM
            if is_cursor:
                attr |= curses.A_REVERSE
            # Name stays full-strength: dim magenta is unreadable off-cursor;
            # arrow + "N hidden" already show collapsed state.
            text_attr = (
                (curses.A_BOLD if expanded else 0)
                | (curses.A_REVERSE if is_cursor else 0)
                | curses.color_pair(C_MAGENTA)
            )
            self._safe_addstr(y, 0, prefix, attr)
            self._safe_addstr(y, display_width(prefix), glyph, text_attr)
            x = display_width(prefix) + display_width(glyph)
            self._safe_addstr(y, x, text[:max(0, w - x)], text_attr)
            return

        state = row["state"]
        state_cp = STATE_COLORS.get(state, C_DEFAULT)
        cells, cells_end = _job_row_cells(
            {**row, "_selected": is_sel}, hidden, self._show_group_column(),
            width=w,
        )

        base_attr = (curses.A_REVERSE if is_cursor else 0) | (
            curses.A_UNDERLINE if is_open else 0
        )
        cat_override = category_attr(row.get("category", ""))
        # Each column is drawn once, in its own style: no cell is painted
        # over afterwards (see JOB_COLUMNS). Unlisted columns are plain.
        col_attrs = {
            "tree": base_attr | curses.A_DIM,
            "state": base_attr | curses.color_pair(state_cp),
            "category": (
                base_attr if cat_override is None else base_attr | cat_override
            ),
            "group": base_attr | curses.color_pair(C_MAGENTA),
        }
        if row.get("model"):
            col_attrs["model"] = base_attr | curses.color_pair(
                _short_model_color_pair(row["model"])
            )
        if row.get("effort") in EFFORT_COLORS:
            col_attrs["effort"] = base_attr | curses.color_pair(
                EFFORT_COLORS[row["effort"]]
            )
        # The glyphs in the cells are 1 char / 2 cells; display_width tracks
        # cells (_safe_addstr clamps to the screen width).
        button = ""
        if name_lines:
            name_part, button = name_lines[0], "[-]"
        elif self._name_overflows(row, w):
            room = w - cells_end
            keep = room - BTN_CELLS - 1
            name = row.get("name") or ""
            if keep <= 0:
                name_part = ""
            elif display_width(name) <= keep:
                name_part = name
            else:
                name_part = fit_cells(name, keep) + "…"
            button = "[+]"
        else:
            name_part = fit_cells(row.get("name") or "", max(0, w - cells_end))
        # Neighbouring cells in one style go out as one write.
        runs = []
        for col_id, text in cells:
            attr = col_attrs.get(
                col_id,
                base_attr | curses.A_DIM if col_id in LEAD_COLUMNS else base_attr,
            )
            if runs and runs[-1][1] == attr:
                runs[-1][0] += text
            else:
                runs.append([text, attr])
        x = 0
        for text, attr in (*runs, (name_part, base_attr)):
            self._safe_addstr(y, x, text, attr)
            x += display_width(text)
        for i, extra in enumerate(name_lines[1:] if name_lines else ()):
            Dashboard._draw_tree_lines(self, y + 1 + i, row, hidden, name_x)
            self._safe_addstr(y + 1 + i, name_x, extra, base_attr)
        if button:
            self._safe_addstr(
                y, w - 3, button, base_attr | curses.color_pair(C_CYAN)
            )

    def _draw_chain_header(self, y, w, row, is_cursor, is_sel, hidden,
                           text=None, tail=()):
        """A chain header line: lead, the cells up to the fold arrow (the
        lines of the blocks it is in, its ↳ when it has one), fold arrow,
        chain glyph and `text` (the chain header text by default), then the
        `tail` notes as (text, attr) pairs, each in its own style."""
        expanded = row.get("expanded")
        arrow = "▾" if expanded else "▸"
        prefix, link = block_header_lead(row, hidden, selected=is_sel)
        glyph = f"{arrow} {CHAIN_HEADER_GLYPH} "
        if text is None:
            text = _chain_header_text(row)
        attr = curses.A_BOLD if expanded else curses.A_DIM
        if is_cursor:
            attr |= curses.A_REVERSE
        # Name stays full-strength: dim cyan is unreadable off-cursor;
        # arrow already shows collapsed state.
        text_attr = (
            (curses.A_BOLD if expanded else 0)
            | (curses.A_REVERSE if is_cursor else 0)
        )
        glyph_attr = text_attr | (category_attr("C") or curses.color_pair(C_CYAN))
        self._safe_addstr(y, 0, prefix, attr)
        x = display_width(prefix)
        # Block lines and the ↳ of a chain that hangs off a job: dim, like
        # the ↳ of the queued rows.
        if link:
            self._safe_addstr(
                y, x, link,
                curses.A_DIM | (curses.A_REVERSE if is_cursor else 0),
            )
            x += display_width(link)
        self._safe_addstr(y, x, glyph, glyph_attr)
        x += display_width(glyph)
        text = fit_cells(text, max(0, w - x))
        self._safe_addstr(y, x, text, text_attr | curses.color_pair(C_CYAN))
        x += display_width(text)
        for note, note_attr in tail:
            note = fit_cells(note, max(0, w - x))
            self._safe_addstr(y, x, note, note_attr)
            x += display_width(note)

    def _safe_addstr(self, y, x, text, attr=0):
        h, w = self.scr.getmaxyx()
        if y >= h or x >= w:
            return
        # Clip by screen cells, not characters: addnstr's limit counts
        # chars, so text with emoji would still cross the right margin and
        # ncurses would wrap the overflow onto the next line.
        text = fit_cells(text, w - x)
        try:
            self.scr.addnstr(y, x, text, w - x, attr)
        except curses.error:
            pass

    # ── Modal frame for submenus ───────────────────────────────────────

    # Submenus (pickers, settings, confirms) open as a box over the live
    # dashboard. SB_AGENTS_MODAL_MENUS=0 brings back the old full-screen look.
    MODAL_MENUS = os.environ.get("SB_AGENTS_MODAL_MENUS", "1") != "0"

    def _paint_backdrop(self):
        """Paint the live dashboard under a modal box. A dashboard that
        cannot draw (half-built state) falls back to a blank screen
        rather than taking the menu down with it."""
        if not self.MODAL_MENUS:
            self.scr.erase()
            return
        try:
            self.draw(flush=False)
        except Exception:
            self.scr.erase()

    MENU_MAX_COLS = 78
    MENU_MAX_ROWS = 26
    # The Settings modal is the biggest menu: it fills most of the terminal.
    SETTINGS_MAX_COLS = 140
    SETTINGS_MAX_ROWS = 50

    def _menu_frame(self, rows=None, cols=None):
        """Paint the live dashboard, then a blank framed box centred over
        it. Returns (h, w, put): the box's inner size and a `put(y, x,
        text, attr)` that draws in box coordinates, clipped to the box.
        Submenus call this where they used to erase the whole screen."""
        if not self.MODAL_MENUS:
            self.scr.erase()
            self._modal_box = None
            h, w = self.scr.getmaxyx()
            return h, w, self._safe_addstr
        self._paint_backdrop()
        sh, sw = self.scr.getmaxyx()
        bw = max(24, min(sw - 4, cols or self.MENU_MAX_COLS))
        bh = max(7, min(sh - 2, rows or self.MENU_MAX_ROWS))
        oy, ox = max(0, (sh - bh) // 2), max(0, (sw - bw) // 2)
        blank = " " * bw
        for yy in range(bh):
            self._safe_addstr(oy + yy, ox, blank)
        edge = curses.A_DIM
        self._safe_addstr(oy, ox, "┌" + "─" * (bw - 2) + "┐", edge)
        self._safe_addstr(oy + bh - 1, ox, "└" + "─" * (bw - 2) + "┘", edge)
        for yy in range(1, bh - 1):
            self._safe_addstr(oy + yy, ox, "│", edge)
            self._safe_addstr(oy + yy, ox + bw - 1, "│", edge)
        self._modal_box = (oy, ox, bh, bw)
        iy, ix, ih, iw = oy + 1, ox + 1, bh - 2, bw - 2

        def put(y, x, text, attr=0):
            if 0 <= y < ih and x < iw:
                self._safe_addstr(iy + y, ix + max(0, x), fit_cells(text, iw - max(0, x)), attr)

        return ih, iw, put

    def _menu_mouse(self):
        """curses.getmouse(), with the position made relative to the box
        drawn by the last _menu_frame. Same tuple shape as getmouse."""
        mid, mx, my, mz, bst = curses.getmouse()
        box = getattr(self, "_modal_box", None)
        if box:
            mx, my = mx - box[1] - 1, my - box[0] - 1
        return mid, mx, my, mz, bst

    # ── Confirm dialog ─────────────────────────────────────────────────

    def _confirm(self, title, items, max_show=10):
        """Show a confirm dialog. Returns True if confirmed."""
        h, w = self.scr.getmaxyx()
        shown = items[:max_show]
        more = len(items) - max_show
        box_h = len(shown) + 5 + (1 if more > 0 else 0)
        box_w = min(w - 4, 70)
        start_y = max(0, (h - box_h) // 2)
        start_x = max(0, (w - box_w) // 2)

        while True:
            self._paint_backdrop()
            border = "─" * (box_w - 2)
            self._safe_addstr(
                start_y, start_x,
                f"┌{border}┐",
                curses.color_pair(C_YELLOW)
            )
            self._safe_addstr(
                start_y + 1, start_x,
                f"│ {title:{box_w - 4}s} │",
                curses.color_pair(C_YELLOW) | curses.A_BOLD
            )
            self._safe_addstr(
                start_y + 2, start_x,
                f"│{' ' * (box_w - 2)}│",
                curses.color_pair(C_YELLOW)
            )

            for i, item in enumerate(shown):
                # Cut and padded by screen cells: an item may hold wide
                # characters (a page title), which len() counts as one.
                line = _cell_pad(f"  {item}", box_w - 4)
                self._safe_addstr(
                    start_y + 3 + i, start_x,
                    f"│{line}  │"
                )

            extra_y = start_y + 3 + len(shown)
            if more > 0:
                self._safe_addstr(
                    extra_y, start_x,
                    f"│  ... and {more} more{' ' * (box_w - 17 - len(str(more)))}│",
                    curses.A_DIM
                )
                extra_y += 1

            self._safe_addstr(
                extra_y, start_x,
                f"│{' ' * (box_w - 2)}│",
                curses.color_pair(C_YELLOW)
            )
            prompt = " y = confirm, n = cancel"
            self._safe_addstr(
                extra_y + 1, start_x,
                f"│{prompt:{box_w - 2}s}│",
                curses.color_pair(C_DIM)
            )
            self._safe_addstr(
                extra_y + 2, start_x,
                f"└{border}┘",
                curses.color_pair(C_YELLOW)
            )

            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == _PASTE_SEQ:
                    self._paste_buf = None
                    continue
                if seq == "":
                    return False  # real Esc = cancel
                continue  # other escape sequences: ignore
            if ch == ord("y") or ch == ord("Y"):
                return True
            if ch == ord("n") or ch == ord("N"):
                return False

    def _input_prompt(self, prompt_text, allow_empty=False, initial="", mask=False,
                      also_submit=()):
        """
        Single-line text input (used by actions like tag). Returns the
        entered string, or None on Esc. A blank Enter returns None unless
        allow_empty is set (then it returns "" so callers can tell
        "skipped" apart from "cancelled"). Plain editing is forced: these
        are one-line field edits where vim NORMAL mode just gets in the way.
        `also_submit` names more keys that submit, like Enter.
        """
        extra = {"also_submit": also_submit} if also_submit else {}
        return self._edit_text(
            prompt_text, allow_empty=allow_empty, initial=initial,
            editor_mode="normal", mask=mask, **extra,
        )
