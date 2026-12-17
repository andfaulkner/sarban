# Part of scripts/sb-agents-dash.py: Settings menu, mode pickers, model and effort pickers.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashSettingsModelsMixin:
    # ── Settings menu ──────────────────────────────────────────────────

    def _settings_sections(self, tab):
        """The Settings rows by category, in menu order, as (name, rows).

        A row is (label, handler) or (label, handler, value): value() gives
        the text drawn dimmed after the label, re-read on every repaint so a
        toggle shows its new state without leaving the menu.

        The categories follow a job through the Jobs tab: which jobs are
        listed, how they are arranged, what a row shows, what opening one
        does, writing a prompt, what a new job runs on, what happens to a
        job that gets stuck, and who you are.
        PRs and Jira are listed on their own tab only, and first there, so
        the open tab's rows are the ones on screen when the menu opens.
        Give a new row the category that says what it changes; there is no
        catch-all one. A category with no rows is left out."""
        # Outside the side panel host there are no panel rows.
        panel_rows = Dashboard._settings_panel_rows(self)
        sections = [
            ("Filters", [
                ("Jobs shown: this project only / all projects (*)",
                 self._settings_job_scope, self._settings_job_scope_value),
                ("Filter: show only chain jobs",
                 self._settings_only_chains, self._settings_only_chains_value),
                ("Filter: show only queues",
                 self._settings_only_queues, self._settings_only_queues_value),
                ("Filter: show only grouped jobs",
                 self._settings_only_groups, self._settings_only_groups_value),
            ]),
            ("Sort & group", [
                ("Sort modes in s cycle", self._settings_sort_cycle,
                 self._settings_sort_cycle_value),
                ("Grouping modes in g cycle", self._settings_group_cycle,
                 self._settings_group_cycle_value),
                ("Cluster jobs by their group", self._settings_group_clustering,
                 self._settings_group_clustering_value),
                ("Flat view: show all jobs in a plain list",
                 self._settings_flat_view, self._settings_flat_view_value),
            ]),
            ("Columns & tags", [
                ("Hide/show columns", self._settings_columns),
                ("Name column: given name / original prompt",
                 self._settings_name_display, self._settings_name_display_value),
                ("Customize tag colours", self._settings_tag_colours),
                ("Customize tag icons", self._settings_tag_icons),
            ]),
            ("Opening jobs", [
                *panel_rows[:1],  # Open jobs in: side panel / full screen
                ("Open new jobs as they launch (n / N / Ctrl-N / Ctrl-Alt-N / d)",
                 self._settings_open_new_jobs,
                 self._settings_open_new_jobs_value),
                *panel_rows[1:],  # Shift-Tab switches panels
            ]),
            ("Prompt editor", [
                ("Editor mode: vim keybindings in multiline prompts",
                 self._settings_editor_mode, self._settings_editor_mode_value),
                ("Manage prompt templates (Ctrl-T in the prompt editor)",
                 self._settings_prompt_templates,
                 self._settings_prompt_templates_value),
            ]),
            ("Model", [
                ("Claude Code model", self._settings_claude_model,
                 self._settings_claude_model_value),
                ("Claude Code effort level", self._settings_claude_effort,
                 self._settings_claude_effort_value),
                ("Mode new Claude jobs start in", self._settings_job_mode,
                 self._settings_job_mode_value),
                ("Devin (off hides it and blocks new Devin sessions)",
                 self._settings_devin_off, self._settings_devin_off_value),
                ("Devin model", self._settings_devin_model,
                 self._settings_devin_model_value),
            ]),
            ("Stuck jobs", [
                ("Stop a hung background command by itself",
                 self._settings_stuck_auto, self._settings_stuck_auto_value),
            ]),
            ("Account", [
                ("Username (GitHub / Slack handle)", self._settings_username,
                 self._settings_username_value),
            ]),
        ]
        if tab == TAB_PRS:
            sections.insert(0, ("PRs", [
                ("Slack sign-in (Claude Code login / SLACK_USER_TOKEN in .env)",
                 self._settings_slack_signin, self._settings_slack_signin_value),
                ("Slack review channels", self._settings_review_channels,
                 self._settings_review_channels_value),
                ("Min PR link confidence", self._settings_pr_confidence),
                ("Repo abbreviations", self._settings_repo_abbrevs),
            ]))
        if tab == TAB_JIRA:
            sections.insert(0, ("Jira", [
                ("Credentials (JIRA_EMAIL / JIRA_API_TOKEN in .env)",
                 self._settings_jira_credentials,
                 self._settings_jira_credentials_value),
                ("Columns", self._settings_jira_columns,
                 self._settings_jira_columns_value),
                ("Warn before editing rich descriptions",
                 self._settings_jira_rich_warning,
                 self._settings_jira_rich_warning_value),
                ("Ghost TTL", self._settings_jira_ghost_ttl,
                 self._settings_jira_ghost_ttl_value),
                ("Done window", self._settings_jira_done_days,
                 self._settings_jira_done_days_value),
                ("Sort within group", self._settings_jira_sort,
                 self._settings_jira_sort_value),
                ("Sort modes in g cycle", self._settings_jira_sort_cycle,
                 self._settings_jira_sort_cycle_value),
                ("Stale after N days", self._settings_jira_stale_days,
                 self._settings_jira_stale_days_value),
                ("Card lines (1 = one row, 2 = adds sprint · labels · parent)",
                 self._settings_jira_card_lines,
                 self._settings_jira_card_lines_value),
                ("Hide empty groups", self._settings_jira_hide_empty,
                 self._settings_jira_hide_empty_value),
                ("Add to active sprint on In Progress / In Review",
                 self._settings_jira_sprint_join,
                 self._settings_jira_sprint_join_value),
                ("Notify on watched/pinned ticket changes", self._settings_jira_notify,
                 self._settings_jira_notify_value),
            ]))
        return [(name, rows) for name, rows in sections if rows]

    def _action_settings(self):
        self._slack_signin_status = None
        sections = self._settings_sections(getattr(self, "tab", TAB_JOBS))
        sel = 0
        top = 0
        query = ""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            h, w, put = self._menu_frame(
                rows=self.SETTINGS_MAX_ROWS, cols=self.SETTINGS_MAX_COLS
            )
            entries = filter_settings_items(sections, query)
            sel = max(0, min(sel, len(entries) - 1))
            put(0, 0, " Settings", curses.A_BOLD)
            put(1, 0, "─" * min(w, 40), curses.A_DIM)
            bar = f" > {query}"
            put(2, 0, bar, curses.color_pair(C_GREEN))
            if query:
                put(
                    2, display_width(bar), f"  {len(entries)} match(es)", dim
                )
            # Lay the menu out as (rel_y, x, text, attr) lines first, then
            # draw the window of them that fits between the rule and the
            # footer. On a short terminal the list is taller than the
            # screen, so the window scrolls to keep the selected item in
            # view instead of letting ↑/↓ walk onto rows that never draw.
            lines, y, sel_y = [], 0, 0
            item_rows = []
            head_y = sel_head = None
            if not entries:
                lines.append((0, 1, " No settings match", dim))
            elif query:
                for i, (name, item) in enumerate(entries):
                    chosen = i == sel
                    item_rows.append(y)
                    crumb = f" {name} › "
                    label = f"{item[0]} "
                    lines.append(
                        (y, 2, crumb, curses.A_REVERSE if chosen else dim)
                    )
                    lines.append(
                        (y, 2 + len(crumb), label, curses.A_REVERSE if chosen else 0)
                    )
                    if len(item) > 2:
                        lines.append(
                            (y, 2 + len(crumb) + len(label) + 1, item[2](), dim)
                        )
                    if chosen:
                        sel_y = y
                    y += 1
            else:
                current = None
                for i, (name, item) in enumerate(entries):
                    if name != current:
                        if current is not None:
                            y += 1
                        current = name
                        head_y = y
                        lines.append((y, 2, f"── {name} ──", dim))
                        y += 1
                    text = f" {item[0]} "
                    item_rows.append(y)
                    if i == sel:
                        sel_y = y
                        sel_head = head_y
                    lines.append(
                        (y, 2, text, curses.A_REVERSE if i == sel else 0)
                    )
                    if len(item) > 2:
                        lines.append((y, 2 + len(text) + 1, item[2](), dim))
                    y += 1
            visible = max(1, h - 4)  # rows 3 .. h-2; footer owns h-1
            if sel_y < top:
                top = sel_y
            elif sel_y >= top + visible:
                top = sel_y - visible + 1
            # Scrolling up to a category's first row brings its header along,
            # so the top row of the window is never a row with no category.
            if sel_head == sel_y - 1 and sel_head < top and visible > 1:
                top = sel_head
            for rel_y, x, text, attr in lines:
                if top <= rel_y < top + visible:
                    put(3 + rel_y - top, x, text, attr)
            footer = (
                " ↑/↓=navigate  Enter=select  Backspace=edit  Ctrl-U=clear  Esc=clear filter"
                if query else
                " Type to filter  ↑/↓=navigate  Enter=select  Esc/q=back"
            )
            put(h - 1, 0, footer, dim)
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    if query:
                        query = ""
                        sel = 0
                        continue
                    return
                if seq == _PASTE_SEQ:
                    text = (self._paste_buf or "").strip()
                    self._paste_buf = None
                    query += text.splitlines()[0].strip() if text else ""
                    sel = 0
                    continue
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == curses.KEY_DOWN:
                sel = min(sel + 1, len(entries) - 1)
            elif ch == curses.KEY_UP:
                sel = max(sel - 1, 0)
            elif ch == curses.KEY_SF:
                sel = min(sel + 5, len(entries) - 1)
            elif ch == curses.KEY_SR:
                sel = max(sel - 5, 0)
            elif ch == curses.KEY_NPAGE and entries:
                target = item_rows[sel] + visible
                below = max(i for i, r in enumerate(item_rows) if r <= target)
                sel = min(max(below, sel + 1), len(entries) - 1)
            elif ch == curses.KEY_PPAGE and entries:
                target = item_rows[sel] - visible
                above = min(i for i, r in enumerate(item_rows) if r >= target)
                sel = max(min(above, sel - 1), 0)
            elif ch == curses.KEY_HOME:
                sel = 0
            elif ch == curses.KEY_END:
                sel = max(len(entries) - 1, 0)
            elif ch in (10, curses.KEY_ENTER):
                if entries:
                    entries[sel][1][1]()
            elif ch in (127, 8, curses.KEY_BACKSPACE):
                query = query[:-1]
                sel = 0
            elif ch == 21:
                query = ""
                sel = 0
            elif ch == ord("q") and not query:
                return
            elif 32 <= ch <= 126:
                query += chr(ch)
                sel = 0

    def _set_group_mode(self, mode):
        self.group_idx = GROUP_MODES.index(mode)
        reset_sort = (
            SORT_MODES[self.sort_idx] == "group" and not self._show_group_column()
        )
        if reset_sort:
            self.sort_idx = 0
        self._persist_view_mode()
        self.selected.clear()
        self._rebuild_rows()
        flash = "Grouping off" if mode == "none" else f"Grouped by {mode}"
        self.flash_msg = f"{flash} (sort by group → date)" if reset_sort else flash

    def _pick_mode(self, title, entries, descriptions, current, apply, toggle_pin, pin_hint):
        modes = [m for m, _ in entries]
        sel = modes.index(current) if current in modes else 0
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, title, curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            y = 3
            row_of = {}
            n_pinned = len([1 for _, p in entries if p])
            for i, (mode, is_pinned) in enumerate(entries):
                if n_pinned and i == 0:
                    put(y, 2, "── Pinned ──", dim)
                    y += 1
                elif n_pinned and i == n_pinned:
                    put(y, 2, "── All ──", dim)
                    y += 1
                row_of[y] = i
                hotkey = str(i + 1) if i < 9 else "0"
                label = f" {hotkey}:{'★' if is_pinned else ' '} {mode:<9} "
                put(y, 2, label, curses.A_REVERSE if i == sel else 0)
                x = 2 + len(label) + 1
                desc = descriptions[mode]
                put(y, x, desc, dim)
                if mode == current:
                    put(y, x + len(desc), " ◂ current", dim)
                y += 1
            put(h - 2, 0, pin_hint, dim)
            put(
                h - 1, 0,
                " ↑/↓=move  Enter=select  1-9/0=pick  p=pin/unpin  Esc/q=cancel",
                dim,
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
            if ch == curses.KEY_MOUSE:
                try:
                    _id, mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    apply(modes[row_of[my]])
                    return
            elif (nav := menu_nav(ch, sel, len(entries), len(entries), vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l")):
                apply(modes[sel])
                return
            elif ord("0") <= ch <= ord("9"):
                idx = 9 if ch == ord("0") else ch - ord("1")
                if idx < len(modes):
                    apply(modes[idx])
                    return
            elif ch in (ord("p"), ord("t"), ord("*")):
                mode = modes[sel]
                entries = toggle_pin(mode)
                modes = [m for m, _ in entries]
                sel = modes.index(mode)
            elif ch == ord("q"):
                return

    def _action_pick_group_mode(self):
        def toggle_pin(mode):
            pinned = list(self.pinned_group_modes)
            if mode in pinned:
                pinned.remove(mode)
            else:
                pinned.append(mode)
            self.pinned_group_modes = pinned
            _save_pinned_group_modes(pinned)
            return group_picker_entries(pinned)

        self._pick_mode(
            " Group by", group_picker_entries(list(self.pinned_group_modes)),
            GROUP_MODE_DESCRIPTIONS, GROUP_MODES[self.group_idx], self._set_group_mode,
            toggle_pin, " ★ pinned modes are what g cycles through (plus none)",
        )

    def _set_sort_mode(self, mode):
        self.sort_idx = SORT_MODES.index(mode)
        self._persist_view_mode()
        self._rebuild_rows()
        self.flash_msg = f"Sorted by {mode}"

    def _action_pick_sort_mode(self):
        show_group = self._show_group_column()

        def toggle_pin(mode):
            pinned = list(self.pinned_sort_modes)
            if mode in pinned:
                pinned.remove(mode)
            else:
                pinned.append(mode)
            self.pinned_sort_modes = pinned
            _save_pinned_sort_modes(pinned)
            return sort_picker_entries(pinned, show_group)

        self._pick_mode(
            " Sort by", sort_picker_entries(list(self.pinned_sort_modes), show_group),
            SORT_MODE_DESCRIPTIONS, SORT_MODES[self.sort_idx], self._set_sort_mode,
            toggle_pin, " ★ pinned modes are what s cycles through",
        )

    def _action_pick_jira_sort_mode(self):
        offered = _jira.JIRA_SORT_MODES

        def toggle_pin(mode):
            pinned = list(self.pinned_jira_sort_modes)
            if mode in pinned:
                pinned.remove(mode)
            else:
                pinned.append(mode)
            self.pinned_jira_sort_modes = pinned
            _save_pinned_jira_sort_modes(pinned)
            return mode_picker_entries(offered, pinned)

        self._pick_mode(
            " Sort by (Jira)", mode_picker_entries(offered, list(self.pinned_jira_sort_modes)),
            JIRA_SORT_MODE_DESCRIPTIONS, self.jira_sort, self._jira_set_sort,
            toggle_pin, " ★ pinned modes are what g cycles through · 🔥/📌 always sort first",
        )

    # ── Model / effort pickers ───────────────────────────────────────

    def _action_pick_claude_model(self):
        """Pick the default Claude Code model (writes to ~/.claude/settings.json)."""
        current = _get_model()
        self._model_picker("Claude Code model", current, self._apply_claude_model,
                           CLAUDE_MODELS)

    def _action_pick_devin_model(self):
        """Pick the default Devin model (writes to dash prefs).
        Selecting Fusion opens a 2-step sub-picker for primary + sidekick."""
        current = _get_devin_model()
        self._model_picker("Devin model", current, self._apply_devin_model_or_fusion,
                           DEVIN_MODELS)

    def _apply_devin_model_or_fusion(self, model):
        if model == "fusion":
            slug = self._fusion_picker()
            if slug is None:
                return
            self._apply_devin_model(slug)
        else:
            self._apply_devin_model(model)

    def _fusion_picker(self):
        """Two-step Fusion picker: primary model (family + effort/speed)
        then sidekick. Returns the full slug or None."""
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def colored_label(entry, pad=20):
            mid, alias = entry
            cp = model_color(mid)
            attr = curses.color_pair(cp)
            if cp != C_DIM:
                attr |= curses.A_BOLD
            return [(f"{alias:<{pad}}", attr)]

        # Step 1: pick primary family
        primary = self._fuzzy_pick(
            "Fusion — pick the lead model", list(FUSION_PRIMARY),
            lambda e: colored_label(e, 20),
            lambda e: f"{e[0]} {e[1]}",
            footer=" ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if primary is None:
            return None
        p_slug, p_name = primary

        # Step 2: pick effort + speed
        effort_items = []
        for eff_slug, eff_name in FUSION_EFFORTS:
            effort_items.append((f"{p_slug}-{eff_slug}", eff_name))
            effort_items.append((f"{p_slug}-{eff_slug}-fast", f"{eff_name} Fast"))

        def eff_label(entry):
            mid, alias = entry
            lvl = "medium"
            for es, _ in FUSION_EFFORTS:
                if f"-{es}" in mid:
                    lvl = es
                    break
            fast_tag = ""
            if mid.endswith("-fast"):
                fast_tag = "  ⚡"
            return [(f"{alias:<14}", _effort_attr(lvl)), (fast_tag, dim)]

        effort = self._fuzzy_pick(
            f"Fusion {p_name} — pick effort & speed", effort_items, eff_label,
            lambda e: f"{e[0]} {e[1]}",
            footer=" ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if effort is None:
            return None

        # Step 3: pick sidekick
        sidekick = self._fuzzy_pick(
            f"Fusion {p_name} — pick the sidekick", list(FUSION_SIDEKICK),
            lambda e: colored_label(e, 24),
            lambda e: f"{e[0]} {e[1]}",
            footer=" ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if sidekick is None:
            return None

        return f"fusion-{effort[0]}-sidekick-{sidekick[0]}"

    def _apply_claude_model(self, model):
        _set_claude_model(model)
        _model_cache["ts"] = 0.0
        self.flash_msg = f"Claude model → {model_display_name(model)}"

    def _apply_devin_model(self, model):
        _set_devin_model(model)
        self.flash_msg = f"Devin model → {model_display_name(model)}"

    def _model_picker(self, title, current, apply_fn, models):
        """Model picker using fuzzy search. Works for both short (Claude)
        and long (Devin) model lists. Type to filter, Enter selects,
        c types a custom name."""
        current_display = model_display_name(current) if current else ""

        def label(entry):
            mid, alias = entry
            cp = model_color(mid)
            attr = curses.color_pair(cp)
            if cp != C_DIM:
                attr |= curses.A_BOLD
            dim = curses.color_pair(C_DIM) | curses.A_DIM
            marker = " ◂" if mid == current else ""
            return [
                (f"{alias:<22}", attr),
                (f" {mid}{marker}", dim),
            ]

        def synthetic(query):
            if not query:
                return None
            q = query.strip()
            if any(m[0] == q or m[1].lower() == q.lower() for m in models):
                return None
            return (q, f"custom: {q}")

        choice = self._fuzzy_pick(
            title, list(models), label,
            lambda e: f"{e[0]} {e[1]}",
            empty_hint="Type to search models, or c for custom",
            synthetic=synthetic,
            footer=" Type to filter  ↑/↓=move  Enter=select  Esc/q=cancel",
            rank=True,
        )
        if choice is None:
            return
        apply_fn(choice[0])

    def _action_pick_effort(self):
        """Pick the default effort level (writes to ~/.claude/settings.json)."""
        current = _get_effort_level()
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        entries = EFFORT_LEVELS
        sel = 0
        for i, lvl in enumerate(entries):
            if lvl == current:
                sel = i
                break
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Effort level", curses.A_BOLD)
            put(1, 0, "─" * min(w, 40), curses.A_DIM)
            for i, lvl in enumerate(entries):
                attr = curses.A_REVERSE if i == sel else 0
                marker = " ◂" if lvl == current else ""
                cp = EFFORT_COLORS.get(lvl, C_DIM)
                label_attr = curses.color_pair(cp)
                if cp != C_DIM:
                    label_attr |= curses.A_BOLD
                put(3 + i, 2, f" {lvl:<8}", attr | label_attr)
                if marker:
                    put(3 + i, 12, marker, dim)
            put(
                h - 1, 0, " ↑/↓=move  Enter=select  Esc/q=cancel", dim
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
            if (nav := menu_nav(ch, sel, len(entries), len(entries), vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                _set_effort_level(entries[sel])
                self.flash_msg = f"Effort → {entries[sel]}"
                return
            elif ch == ord("q"):
                return

    def _action_pick_job_mode(self):
        """M: pick the mode new Claude jobs start in (dash pref job_mode).
        From then on it is passed as `claude --permission-mode` to every
        Claude job this dashboard launches, and a job queued with A keeps
        it until its turn. Devin sessions are not affected."""
        current = getattr(self, "job_mode", JOB_MODE_DEFAULT)
        own = _get_default_mode()
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def label(entry):
            mode, text = entry
            if not mode and own:
                text = f"{text} (now {own})"
            marker = " ◂" if mode == current else ""
            return [
                (f"{mode or job_mode_label(mode):<18}", _job_mode_attr(mode)),
                (f" {text}{marker}", dim),
            ]

        choice = self._fuzzy_pick(
            "Mode for new Claude jobs", list(JOB_MODES), label,
            lambda e: f"{e[0] or job_mode_label(e[0])} {e[1]}",
            footer=" Type to filter  ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if choice is None:
            return
        self._set_job_mode(choice[0])

    def _set_job_mode(self, mode):
        """Make `mode` the one new Claude jobs start in, and remember it.
        Turning every permission check off is asked about first."""
        current = getattr(self, "job_mode", JOB_MODE_DEFAULT)
        if mode == JOB_MODE_UNCHECKED and mode != current and not self._confirm(
            "Start new jobs with every permission check off?",
            ["Each new Claude job will run any command without asking,",
             "until you pick another mode (M)."],
        ):
            self.flash_msg = "Mode for new jobs unchanged: " + job_mode_label(current)
            return
        self.job_mode = mode
        _save_job_mode(mode)
        self.flash_msg = job_mode_message(mode)

    def _job_launch_mode(self):
        """The mode the job in the prompt editor will start in: the one
        picked for it with Ctrl-O (_job_mode_override, '' = no flag), else
        the one new jobs start in (M)."""
        picked = getattr(self, "_job_mode_override", None)
        if picked is None:
            return getattr(self, "job_mode", JOB_MODE_DEFAULT)
        return picked

    def _pick_job_launch_mode(self, mode):
        """Use `mode`, picked with Ctrl-O, for this one job only; M stays
        as it is. Turning every permission check off is asked about first:
        False when that was declined (the mode is then unchanged)."""
        if mode == self._job_launch_mode():
            return True
        if mode == JOB_MODE_UNCHECKED and not self._confirm(
            "Start this job with every permission check off?",
            ["It will run any command without asking."],
        ):
            return False
        self._job_mode_override = mode
        return True

    def _action_pick_job_model_effort(self, title=None, keep=None, mode=None):
        """Modal for picking per-job model + effort override. Returns
        (model, effort) or (None, None) on cancel. Used by the prompt
        editor's Ctrl-O hotkey (Claude jobs; Devin sessions use
        _action_pick_job_devin_model). `title` replaces the heading.
        `keep` = (model label, effort label) puts a first row in each list
        that means "leave it as it is": it is returned as '' and is where
        the cursor starts unless an override is set (a parked job, whose
        own model need not be in the list).
        `mode` (a JOB_MODES value, '' included) adds a Mode list beside the
        models, starting on that mode, and the return becomes (model,
        effort, mode), or (None, None, None) on cancel."""
        models = list(CLAUDE_MODELS)
        efforts = [(lvl, lvl) for lvl in EFFORT_LEVELS]
        modes = list(JOB_MODES) if mode is not None else []
        cur_model = getattr(self, "_job_model_override", "")
        cur_effort = getattr(self, "_job_effort_override", "")
        if keep:
            models.insert(0, ("", keep[0]))
            efforts.insert(0, ("", keep[1]))
        else:
            cur_model = cur_model or _get_model()
            cur_effort = cur_effort or _get_effort_level()
        model_w = max(16, *(display_width(alias) for _, alias in models))
        effort_w = max(8, *(display_width(label) for _, label in efforts))
        mode_x = 14 + model_w  # 6 blank cells between the model marker and Mode
        own_mode = _get_default_mode() if modes else ""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        fields = 3 if modes else 2
        field = 0  # 0=model, 1=effort, 2=mode
        model_sel = 0
        for i, (mid, _) in enumerate(models):
            if mid == cur_model:
                model_sel = i
                break
        effort_sel = 0
        for i, (lvl, _) in enumerate(efforts):
            if lvl == cur_effort:
                effort_sel = i
                break
        mode_sel = next(
            (i for i, (m, _) in enumerate(modes) if m == mode), 0)
        chosen_model = cur_model
        chosen_effort = cur_effort
        chosen_mode = mode
        cancel = (None, None, None) if modes else (None, None)
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, title or (
                " Job model, effort & mode (one-time override)" if modes
                else " Job model & effort (one-time override)"),
                curses.A_BOLD)
            put(1, 0, "─" * min(w, mode_x + 24 if modes else 50), curses.A_DIM)

            # Model section
            section_attr = curses.A_BOLD if field == 0 else dim
            put(3, 2, "Model:", section_attr)
            for i, (mid, alias) in enumerate(models):
                y = 4 + i
                is_sel = (field == 0 and i == model_sel)
                attr = curses.A_REVERSE if is_sel else 0
                marker = " ◂" if mid == chosen_model else ""
                cp = model_color(mid)
                label_attr = curses.color_pair(cp)
                if cp != C_DIM:
                    label_attr |= curses.A_BOLD
                put(y, 4, " " + _cell_pad(alias, model_w), attr | label_attr)
                if marker:
                    put(y, 6 + model_w, marker, dim)

            # Effort section
            effort_y = 4 + len(models) + 1
            section_attr = curses.A_BOLD if field == 1 else dim
            put(effort_y, 2, "Effort:", section_attr)
            for i, (lvl, label) in enumerate(efforts):
                y = effort_y + 1 + i
                is_sel = (field == 1 and i == effort_sel)
                attr = curses.A_REVERSE if is_sel else 0
                marker = " ◂" if lvl == chosen_effort else ""
                cp = EFFORT_COLORS.get(lvl, C_DIM)
                label_attr = curses.color_pair(cp)
                if cp != C_DIM:
                    label_attr |= curses.A_BOLD
                put(y, 4, " " + _cell_pad(label, effort_w), attr | label_attr)
                if marker:
                    put(y, 6 + effort_w, marker, dim)

            # Mode section, beside the models
            if modes:
                section_attr = curses.A_BOLD if field == 2 else dim
                put(3, mode_x - 2, "Mode:", section_attr)
                for i, (m, _text) in enumerate(modes):
                    y = 4 + i
                    is_sel = (field == 2 and i == mode_sel)
                    attr = curses.A_REVERSE if is_sel else 0
                    put(y, mode_x, " " + _cell_pad(m or job_mode_label(m), 18),
                        attr | _job_mode_attr(m))
                    if m == chosen_mode:
                        put(y, mode_x + 20, " ◂", dim)
                about_m, about = modes[mode_sel if field == 2 else next(
                    (i for i, (m, _) in enumerate(modes) if m == chosen_mode),
                    mode_sel)]
                if not about_m and own_mode:
                    about = f"{about} (now {own_mode})"
                put(4 + len(modes) + 1, mode_x + 1, about, dim)

            put(
                h - 1, 0,
                " ↑/↓=move  Tab=switch section  Enter=confirm  Esc/q=cancel"
                if not modes else
                " ↑/↓=move  Tab/←/→=switch section  Enter=confirm  Esc/q=cancel",
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return cancel
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            # Tab steps through the sections; with a Mode list, ← / → move
            # between the two columns (models and effort | mode).
            to_field = None
            if ch == 9:
                to_field = (field + 1) % fields
            elif modes and ch == curses.KEY_RIGHT and field != 2:
                to_field = 2
            elif modes and ch == curses.KEY_LEFT and field == 2:
                to_field = 0
            if to_field is not None:
                if field == 0:
                    chosen_model = models[model_sel][0]
                elif field == 1:
                    chosen_effort = efforts[effort_sel][0]
                else:
                    chosen_mode = modes[mode_sel][0]
                field = to_field
            elif (nav := (
                menu_nav(ch, model_sel, len(models), len(models), vi=True)
                if field == 0 else
                menu_nav(ch, effort_sel, len(efforts), len(efforts), vi=True)
                if field == 1 else
                menu_nav(ch, mode_sel, len(modes), len(modes), vi=True)
            )) is not None:
                if field == 0:
                    model_sel = nav
                elif field == 1:
                    effort_sel = nav
                else:
                    mode_sel = nav
            elif ch in (10, curses.KEY_ENTER):
                chosen_model = models[model_sel][0]
                chosen_effort = efforts[effort_sel][0]
                if modes:
                    return chosen_model, chosen_effort, modes[mode_sel][0]
                return chosen_model, chosen_effort
            elif ch == ord("q"):
                return cancel

    def _action_pick_job_devin_model(self):
        """Per-launch Devin model override. Returns a model slug/UID or
        None on cancel."""
        current = getattr(self, "_job_model_override", "") or _get_devin_model()
        chosen = []
        self._model_picker(
            "Devin model (one-time override)", current, chosen.append, DEVIN_MODELS
        )
        if not chosen:
            return None
        if chosen[0] == "fusion":
            return self._fusion_picker()
        return self._devin_effort_picker(chosen[0])

    def _devin_effort_picker(self, family):
        """Second step: append the effort suffix for families with the
        low..max ladder. Returns the slug or None on cancel."""
        base = family.replace(".", "-")
        if not any(mid == base for mid, _ in FUSION_PRIMARY):
            return family
        items = [(family, "Default")] + [
            (f"{base}-{eff}", name) for eff, name in FUSION_EFFORTS
        ]
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def label(entry):
            mid, alias = entry
            level = ""
            for es, _ in FUSION_EFFORTS:
                if f"-{es}" in mid:
                    level = es
                    break
            return [(f"{alias:<14}", _effort_attr(level)), (f" {mid}", dim)]

        choice = self._fuzzy_pick(
            f"{model_display_name(family)} — pick effort", items, label,
            lambda e: f"{e[0]} {e[1]}",
            footer=" ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if choice is None:
            return None
        return choice[0]
