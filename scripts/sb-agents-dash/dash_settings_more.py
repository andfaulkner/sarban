# Part of scripts/sb-agents-dash.py: PR confidence, templates, repo labels, columns, cycles, Jira numbers, username, toggles.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashSettingsMoreMixin:
    PR_CONFIDENCE_HELP = {
        "any": "every link, including Jira-key suggestions (?) and transcript guesses (~)",
        "medium": "hide Jira-key suggestions (?)",
        "certain": "only manual links and PRs named in the job's name or prompt",
    }

    def _settings_pr_confidence(self):
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            h, _w, put = self._menu_frame()
            put(0, 0, " Min PR link confidence", curses.A_BOLD)
            put(1, 0, "─" * 50, curses.A_DIM)
            put(3, 2, f" ◂ {self.pr_link_min} ▸ ", curses.A_REVERSE)
            put(5, 2, self.PR_CONFIDENCE_HELP[self.pr_link_min], dim)
            put(
                h - 1, 0, " ←/→/Enter=change  Esc/q=back", dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            step = {curses.KEY_RIGHT: 1, 10: 1, curses.KEY_ENTER: 1,
                    curses.KEY_LEFT: -1}.get(ch)
            if step:
                idx = PR_LINK_MIN_CHOICES.index(self.pr_link_min)
                self.pr_link_min = PR_LINK_MIN_CHOICES[
                    (idx + step) % len(PR_LINK_MIN_CHOICES)
                ]
                prefs = _load_dash_prefs()
                prefs["pr_link_min_confidence"] = self.pr_link_min
                _save_dash_prefs(prefs)
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    _NEW_TEMPLATE_SENTINEL = {"name": "", "text": "", "replacement": "",
                              "_new": True}

    def _pick_prompt_template(self):
        """Ctrl-T in the prompt editor: modal list of saved templates.
        Returns the chosen template dict, or None.  The first row is
        always '+ New template…'; picking it runs the wizard inline."""
        sentinel = self._NEW_TEMPLATE_SENTINEL
        while True:
            templates = load_prompt_templates()

            def label(t):
                if t is sentinel:
                    return [("＋ New template…",
                             curses.color_pair(C_DIM) | curses.A_BOLD)]
                first = (t["text"].strip().splitlines()[0]
                         if t["text"].strip() else "")
                return f"{t['name']}  — {first}"

            choice = self._fuzzy_pick(
                "Prompt templates", templates, label,
                lambda t: (t["name"] + " " + t["text"]
                           if t is not sentinel else "new template add"),
                empty_hint="No templates yet — pick ＋ New template… to add one",
                synthetic=lambda _q: sentinel,
                footer=" Type to filter  ↑/↓=move  Enter=insert  "
                       "＋=new template  Esc=cancel",
            )
            if choice is None:
                return None
            if choice is sentinel:
                new = self._template_wizard()
                if new is not None:
                    self._save_templates(load_prompt_templates() + [new])
                    self.flash_msg = f"Saved template: {new['name']}"
                    return new
                continue
            return choice

    def _template_wizard(self, template=None):
        """Three-step wizard: name → text to insert → job-name replacement.
        Esc goes back a step (cancels on the first). Returns the template
        dict, or None when cancelled."""
        t = template or {"name": "", "text": "", "replacement": ""}
        vals = [t["name"], t["text"], t["replacement"]]
        verb = "Edit" if template else "New"
        step = 0
        while step < 3:
            title = f"{verb} prompt template ({step + 1}/3) — "
            if step == 0:
                v = self._edit_text(
                    title + "name", allow_empty=False, initial=vals[0],
                    editor_mode="normal",
                )
            elif step == 1:
                v = self._edit_text(
                    title + "text to insert", multiline=True, required=True,
                    initial=vals[1],
                    hint="Enter=next · Shift-Enter=newline · Esc=back",
                )
            else:
                v = self._edit_text(
                    title + "job-name replacement for that text "
                    "(empty = keep it in the name)",
                    allow_empty=True, initial=vals[2], editor_mode="normal",
                )
            if v is None:
                if step == 0:
                    return None
                step -= 1
                continue
            vals[step] = v
            step += 1
        return {"name": vals[0], "text": vals[1], "replacement": vals[2]}

    def _settings_prompt_templates(self):
        sel = 0
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            templates = load_prompt_templates()
            sel = max(0, min(sel, len(templates) - 1))
            h, w, put = self._menu_frame()
            put(0, 0, " Prompt templates", curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            avail = max(1, h - 5)
            scroll = max(0, sel - avail + 1)
            if not templates:
                put(3, 2, " No templates yet — press a to add one", dim)
            for vi, t in enumerate(templates[scroll:scroll + avail]):
                first = t["text"].strip().splitlines()[0] if t["text"].strip() else ""
                rep = f" → {t['replacement']}" if t["replacement"] else ""
                attr = curses.A_REVERSE if scroll + vi == sel else 0
                put(3 + vi, 2, fit_cells(f" {t['name']}  {first}{rep} ", w - 6), attr)
            put(
                h - 1, 0,
                " ↑/↓=navigate  a=add  Enter/e=edit  d=delete  Esc/q=back", dim,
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
            if (nav := menu_nav(ch, sel, len(templates), avail)) is not None:
                sel = nav
            elif ch in (ord("a"), ord("A")):
                new = self._template_wizard()
                if new is not None:
                    self._save_templates(templates + [new])
                    sel = len(templates)
            elif ch in (10, curses.KEY_ENTER, ord("e")) and templates:
                new = self._template_wizard(templates[sel])
                if new is not None:
                    edited = list(templates)
                    edited[sel] = new
                    self._save_templates(edited)
            elif ch in (ord("d"), curses.KEY_DC) and templates:
                if self._confirm(
                    "Delete this template?", [templates[sel]["name"]]
                ):
                    self._save_templates(templates[:sel] + templates[sel + 1:])
            elif ch == ord("q"):
                return

    def _save_templates(self, templates):
        try:
            save_prompt_templates(templates)
        except OSError as exc:
            self.flash_msg = f"Could not save templates: {exc}"

    @staticmethod
    def _settings_prompt_templates_value():
        n = len(load_prompt_templates())
        return f"{n} saved" if n else "none"

    def _settings_repo_abbrevs(self):
        repos = sorted(self.pr_abbrevs)
        if not repos:
            self.flash_msg = "No repos with PRs yet"
            return
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        sel = 0
        while True:
            h, _w, put = self._menu_frame()
            put(0, 0, " Repo abbreviations", curses.A_BOLD)
            put(1, 0, "─" * 50, curses.A_DIM)
            avail = max(1, h - 5)
            scroll = max(0, sel - avail + 1)
            for vi, repo in enumerate(repos[scroll:scroll + avail]):
                mark = " *" if repo in self.abbrev_overrides else ""
                attr = curses.A_REVERSE if scroll + vi == sel else 0
                put(
                    3 + vi, 2, f" {self.pr_abbrevs[repo]:<8} {repo}{mark} ", attr
                )
            put(
                h - 1, 0,
                " ↑/↓=navigate  Enter=edit (empty clears)  Esc/q=back", dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(repos), avail)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                repo = repos[sel]
                value = self._input_prompt(
                    f"Abbreviation for {repo}", allow_empty=True,
                    initial=self.abbrev_overrides.get(repo, ""),
                )
                if value is None:
                    continue
                overrides = dict(self.abbrev_overrides)
                if value.strip():
                    overrides[repo] = value.strip()
                else:
                    overrides.pop(repo, None)
                try:
                    save_repo_abbrev_overrides(overrides)
                except OSError as exc:
                    self.flash_msg = f"Could not save abbreviations: {exc}"
                    continue
                self.abbrev_overrides = overrides
                self._recompute_pr_links()
                repos = sorted(self.pr_abbrevs)
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _settings_columns(self):
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Hide/show columns", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            for i, (col_id, col_label) in enumerate(HIDEABLE_COLUMNS):
                visible = col_id not in self.hidden_columns
                mark = "✓" if visible else " "
                attr = curses.A_REVERSE if i == sel else 0
                put(3 + i, 2, f" [{mark}] {col_label} ", attr)
            put(
                h - 1, 0,
                " ↑/↓=navigate  Space/Enter=toggle  Esc/q=back",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(
                    ch, sel, len(HIDEABLE_COLUMNS), len(HIDEABLE_COLUMNS))) is not None:
                sel = nav
            elif ch in (ord(" "), 10, curses.KEY_ENTER):
                col_id = HIDEABLE_COLUMNS[sel][0]
                if col_id in self.hidden_columns:
                    self.hidden_columns.discard(col_id)
                else:
                    self.hidden_columns.add(col_id)
                prefs = _load_dash_prefs()
                prefs["hidden_columns"] = sorted(self.hidden_columns)
                _save_dash_prefs(prefs)
                # Hiding the Group column takes group sorting with it, the
                # same way switching grouping off does, so jobs never sort
                # by a value nobody can see.
                if (SORT_MODES[self.sort_idx] == "group"
                        and not self._show_group_column()):
                    self.sort_idx = 0
                    self._persist_view_mode()
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _settings_sort_cycle_value(self):
        return sort_cycle_summary(self.pinned_sort_modes)

    def _settings_sort_cycle(self):
        self.pinned_sort_modes = self._settings_mode_cycle(
            " Sort modes in s cycle", SORT_MODES, SORT_MODE_DESCRIPTIONS,
            self.pinned_sort_modes, _save_pinned_sort_modes, "s", "Sort-by picker",
        )

    def _settings_jira_sort_cycle_value(self):
        return sort_cycle_summary(self.pinned_jira_sort_modes)

    def _settings_jira_sort_cycle(self):
        self.pinned_jira_sort_modes = self._settings_mode_cycle(
            " Sort modes in g cycle", _jira.JIRA_SORT_MODES, JIRA_SORT_MODE_DESCRIPTIONS,
            self.pinned_jira_sort_modes, _save_pinned_jira_sort_modes, "g", "Sort-by picker",
        )

    def _settings_mode_cycle(self, title, modes, descriptions, pinned, save, keys, picker):
        pinned = list(pinned)
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, title, curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            for i, mode in enumerate(modes):
                mark = "✓" if mode in pinned else " "
                attr = curses.A_REVERSE if i == sel else 0
                label = f" [{mark}] {mode:<9} "
                put(3 + i, 2, label, attr)
                put(3 + i, 2 + len(label), descriptions[mode], curses.A_DIM)
            put(
                h - 2, 0,
                f" Nothing checked = {keys} cycles through every mode. "
                f"Same as ★ pins in the {picker}.",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            put(
                h - 1, 0,
                " ↑/↓=navigate  Space/Enter=toggle  Esc/q=back",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return pinned
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(modes), len(modes))) is not None:
                sel = nav
            elif ch in (ord(" "), 10, curses.KEY_ENTER):
                mode = modes[sel]
                if mode in pinned:
                    pinned.remove(mode)
                else:
                    pinned.append(mode)
                save(pinned)
            elif ch == ord("q"):
                return pinned

    def _settings_group_cycle_value(self):
        return group_cycle_summary(self.pinned_group_modes)

    def _settings_group_cycle(self):
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Grouping modes in g cycle", curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            for i, mode in enumerate(GROUP_MODES):
                checked = mode == "none" or mode in self.pinned_group_modes
                mark = "✓" if checked else " "
                attr = curses.A_REVERSE if i == sel else 0
                label = f" [{mark}] {mode:<9} "
                put(3 + i, 2, label, attr)
                desc = GROUP_MODE_DESCRIPTIONS[mode]
                if mode == "none":
                    desc += "  (always in cycle)"
                put(3 + i, 2 + len(label), desc, curses.A_DIM)
            put(
                h - 2, 0,
                " Nothing checked = g cycles through every mode. "
                "Same as ★ pins in the Group-by picker (b).",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            put(
                h - 1, 0,
                " ↑/↓=navigate  Space/Enter=toggle  Esc/q=back",
                curses.color_pair(C_DIM) | curses.A_DIM,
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
            if (nav := menu_nav(ch, sel, len(GROUP_MODES), len(GROUP_MODES))) is not None:
                sel = nav
            elif ch in (ord(" "), 10, curses.KEY_ENTER):
                mode = GROUP_MODES[sel]
                if mode == "none":
                    continue
                pinned = list(self.pinned_group_modes)
                if mode in pinned:
                    pinned.remove(mode)
                else:
                    pinned.append(mode)
                self.pinned_group_modes = pinned
                _save_pinned_group_modes(pinned)
            elif ch == ord("q"):
                return

    def _settings_jira_rich_warning(self):
        prefs = _load_dash_prefs()
        on = not prefs.get("jira_warn_rich_desc", True)
        prefs["jira_warn_rich_desc"] = on
        _save_dash_prefs(prefs)
        self.flash_msg = "Rich-description warning " + ("on" if on else "off")

    def _settings_jira_number(self, prompt, pref, current):
        text = self._input_prompt(prompt, initial=str(current))
        if text is None:
            return None
        text = text.strip()
        if not text.isdigit():
            self.flash_msg = "Enter a whole number of " + (
                "minutes" if pref == "jira_ghost_ttl_mins" else "days"
            )
            return None
        value = int(text)
        prefs = _load_dash_prefs()
        prefs[pref] = value
        _save_dash_prefs(prefs)
        return value

    def _settings_jira_ghost_ttl(self):
        value = self._settings_jira_number(
            "Ghost TTL in minutes (0 = this session only)",
            "jira_ghost_ttl_mins", self.jira_ghost_ttl,
        )
        if value is None:
            return
        self.jira_ghost_ttl = value
        self._rebuild_rows()
        self.flash_msg = f"Ghost TTL: {value} min"

    def _settings_jira_done_days(self):
        value = self._settings_jira_number(
            "Done window in days (0 = hide resolved tickets)",
            "jira_done_days", self.jira_done_days,
        )
        if value is None:
            return
        changed = value != self.jira_done_days
        self.jira_done_days = value
        if changed and self.jira and self.jira.client:
            self._start_jira_sync("full", announce=True, force=True)
            self.flash_msg = f"Done window: {value} days — full sync…"
        else:
            self.flash_msg = f"Done window: {value} days"

    def _settings_jira_sort(self):
        choice = self._fuzzy_pick(
            " Sort within group", list(_jira.JIRA_SORT_MODES),
            label=lambda m: ("✓ " if m == self.jira_sort else "  ") + m,
            haystack=lambda m: m,
        )
        if choice:
            self._jira_set_sort(choice)

    def _settings_jira_stale_days(self):
        value = self._settings_jira_number(
            "Stale after N days (0 = off)", "jira_stale_days", self.jira_stale_days,
        )
        if value is None:
            return
        self.jira_stale_days = value
        self._rebuild_rows()
        self.flash_msg = f"Stale after: {value} days"

    def _settings_jira_card_lines(self):
        choices = _jira.JIRA_CARD_LINE_CHOICES
        nxt = choices[(choices.index(self.jira_card_lines) + 1) % len(choices)] \
            if self.jira_card_lines in choices else 1
        self.jira_card_lines = nxt
        prefs = _load_dash_prefs()
        prefs["jira_card_lines"] = nxt
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self.flash_msg = f"Card lines: {nxt}"

    def _settings_username(self):
        value = self._input_prompt(
            "Username (GitHub / Slack handle; saved to .env)",
            allow_empty=True, initial=_helper.username(),
        )
        if value is None:
            return
        try:
            written = _helper.save_username(value)
        except OSError as exc:
            self.flash_msg = f"Could not save username: {exc}"
            return
        self.flash_msg = (
            f"Saved {', '.join(written)} to {_helper.env_write_paths_text(written)}"
            if value.strip() else "Cleared username in .env"
        )

    @staticmethod
    def _settings_username_value():
        return _helper.username() or "not set"

    def _settings_jira_credentials(self):
        """Prompt for JIRA_EMAIL then JIRA_API_TOKEN, save to .env, rebuild the
        client and start a full sync. Returns True when credentials were saved."""
        cur_email, cur_token = _jira.jira_credentials(_helper.env_value)
        email = self._input_prompt(
            "Jira email (saved to .env)", initial=cur_email,
        )
        if email is None or not email.strip():
            return False
        where = open_in_logged_in_chrome(ATLASSIAN_TOKENS_URL, ATLASSIAN_WINDOW_HINTS)
        self.flash_msg = {
            "window": "Opened the API-tokens page in your Atlassian Chrome window — create a token, copy it, paste it here",
            "chrome": "Opened the API-tokens page in Chrome (no logged-in Atlassian window found) — create a token, copy it, paste it here",
            "browser": "Opened the API-tokens page in your browser — create a token, copy it, paste it here",
        }.get(where, f"Could not open a browser — visit {ATLASSIAN_TOKENS_URL}")
        token = self._input_prompt(
            "Jira API token — create one at id.atlassian.com/manage-profile/security/api-tokens"
            + (" (blank = keep current)" if cur_token else ""),
            allow_empty=True, mask=True,
        )
        if token is None:
            return False
        token = token.strip()
        if not token:
            if not cur_token:
                self.flash_msg = "Jira API token is required"
                return False
            token = None
        try:
            written = _helper.save_jira_credentials(email, token)
        except OSError as exc:
            self.flash_msg = f"Could not save Jira credentials: {exc}"
            return False
        new_email, new_token = _jira.jira_credentials(_helper.env_value)
        if self.jira is not None:
            if new_email != cur_email:
                self.jira.cache = _jira.fresh_cache(_jira.jira_base_url(_env_value))
                _jira.save_jira_cache(self.jira.cache)
                self.jira_ghosts_session = set()
                self.jira_cursor, self.jira_scroll = 0, 0
            self.jira.client = _jira.JiraClient(
                _jira.jira_base_url(_env_value), new_email, new_token
            )
            self.jira_error = ""
            self._start_jira_sync("full", announce=True, force=True)
            self._rebuild_rows()
        if os.environ.get("JIRA_EMAIL") or os.environ.get("JIRA_API_TOKEN"):
            self.flash_msg = (
                "Saved to .env, but JIRA_EMAIL/JIRA_API_TOKEN are exported in "
                "this shell and take precedence"
            )
        else:
            self.flash_msg = (
                f"Saved {', '.join(written)} to {_helper.env_write_paths_text(written)} — syncing Jira…"
            )
        return True

    @staticmethod
    def _settings_jira_credentials_value():
        email, token = _jira.jira_credentials(_helper.env_value)
        if not email and not token:
            return "not set"
        return f"{email or '(no email)'} · " + ("token set" if token else "no token")

    def _settings_editor_mode(self):
        prefs = _load_dash_prefs()
        nxt = "normal" if resolve_editor_mode(prefs) == "vim" else "vim"
        prefs["editor_mode"] = nxt
        _save_dash_prefs(prefs)
        self.flash_msg = f"Editor mode: {nxt}"

    @staticmethod
    def _settings_editor_mode_value():
        """Current value shown next to the Settings entry: 'vim' or 'normal',
        noting when it comes from Claude Code's settings.json."""
        prefs = _load_dash_prefs()
        mode = resolve_editor_mode(prefs)
        if prefs.get("editor_mode") in EDITOR_MODES:
            return mode
        if _load_claude_user_settings().get("editorMode") in EDITOR_MODES:
            return f"{mode} (from Claude Code settings)"
        return f"{mode} (default)"

    def _settings_group_clustering(self):
        self.group_clustering = not self.group_clustering
        prefs = _load_dash_prefs()
        prefs["group_clustering"] = self.group_clustering
        _save_dash_prefs(prefs)
        reset_sort = (
            SORT_MODES[self.sort_idx] == "group" and not self._show_group_column()
        )
        if reset_sort:
            self.sort_idx = 0
            self._persist_view_mode()
        self.selected.clear()
        self._rebuild_rows()
        state = "on" if self.group_clustering else "off (members listed flat; Group column shown)"
        self.flash_msg = f"Group clustering {state}" + (
            " (sort by group → date)" if reset_sort else ""
        )

    def _toggle_prioritize(self):
        """Jobs tab ⇅ button: switch the current / pinned / active tiers and
        the blocked-first hoist on or off; off sorts by the chosen mode only."""
        self.prioritize = not getattr(self, "prioritize", True)
        prefs = _load_dash_prefs()
        prefs["prioritize"] = self.prioritize
        _save_dash_prefs(prefs)
        self.selected.clear()
        self._rebuild_rows()
        self.flash_msg = (
            "Prioritizing on (current / pinned / blocked first)"
            if self.prioritize else
            "Prioritizing off: jobs sorted by the chosen sort only"
        )

    def _toggle_flat_view(self):
        self.flat_view = not self.flat_view
        prefs = _load_dash_prefs()
        prefs["flat_view"] = self.flat_view
        _save_dash_prefs(prefs)
        self.selected.clear()
        self._rebuild_rows()
        self.flash_msg = (
            self._flat_view_flash()
            if self.flat_view else
            "Grouped view restored"
        )

    def _flat_view_flash(self):
        mode = GROUP_MODES[self.group_idx]
        if effective_group_mode(mode, True) == mode and mode != "none":
            return f"Flat view: a plain list under each {mode} title"
        return "Flat view: all jobs in a plain list with a Group column"

    def _settings_flat_view(self):
        self._toggle_flat_view()

    def _settings_flat_view_value(self):
        return "on" if self.flat_view else "off"

    def _settings_only_chains(self):
        self._action_toggle_only_chains()

    def _settings_only_chains_value(self):
        return "on" if getattr(self, "only_chains", False) else "off"

    def _settings_only_queues(self):
        self._action_toggle_only_queues()

    def _settings_only_queues_value(self):
        return "on" if getattr(self, "only_queues", False) else "off"

    def _settings_only_groups(self):
        self._action_toggle_only_groups()

    def _settings_only_groups_value(self):
        return "on" if getattr(self, "only_groups", False) else "off"

    def _settings_name_display(self):
        self.name_display = "name" if self.name_display == "prompt" else "prompt"
        prefs = _load_dash_prefs()
        prefs["name_display"] = self.name_display
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self.flash_msg = (
            "Name column: original prompt" if self.name_display == "prompt"
            else "Name column: given name"
        )

    def _settings_name_display_value(self):
        return "original prompt" if self.name_display == "prompt" else "given name"

    def _settings_group_clustering_value(self):
        return "on" if self.group_clustering else "off"

    def _settings_open_new_jobs(self):
        self.open_new_jobs = not getattr(self, "open_new_jobs", False)
        prefs = _load_dash_prefs()
        prefs["open_new_jobs"] = self.open_new_jobs
        _save_dash_prefs(prefs)
        self.flash_msg = "Open new jobs: " + (
            "on (new jobs open straight away)" if self.open_new_jobs
            else "off (new jobs stay in the table)"
        )

    def _settings_open_new_jobs_value(self):
        return "on" if getattr(self, "open_new_jobs", False) else "off"

    def _settings_job_scope(self):
        self._action_toggle_scope()

    def _settings_job_scope_value(self):
        return "all projects" if self._all_projects() else "this project"
