# Part of scripts/sb-agents-dash.py: Jira groups, sort, presets, open, implement, links, description.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashJiraActionsMixin:
    def _commit_jira_groups(self, new_groups):
        new_groups, _dropped = _jira.prune_empty_jira_groups(new_groups)
        if not _jira.save_jira_groups(self.jobs_dir, new_groups):
            self.flash_msg = "Could not write jira-groups.json"
            return False
        keep = self._jira_cursor_key()
        self.jira.groups = new_groups
        self.selected.clear()
        self._rebuild_rows()
        self._jira_select_key(keep)
        return True

    def _jira_new_group_from_prompt(self, keys, initial=""):
        name = self._input_prompt("New ticket group name", initial=initial)
        name = name.strip() if name else ""
        if not name:
            return
        if any(g["name"].lower() == name.lower() for g in self.jira.groups):
            self.flash_msg = f"A ticket group named {name!r} already exists"
            return
        moved = set(keys)
        new_groups = [
            {**g, "keys": [k for k in g["keys"] if k not in moved]}
            for g in self.jira.groups
        ]
        new_groups.append(_jira.new_jira_group(name, keys))
        if not self._commit_jira_groups(new_groups):
            return
        n = len(set(keys))
        tail = " — g sorts by group" if self.jira_sort != "group" else ""
        self.flash_msg = f"Created ticket group {name!r} ({n} ticket{'s' if n != 1 else ''}){tail}"

    def _action_jira_new_group(self):
        keys = self._jira_target_keys()
        if not keys:
            self.flash_msg = "Select a ticket first"
            return
        self._jira_new_group_from_prompt(keys)

    def _action_jira_add_to_group(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        keys = [c["key"] for c in targets]
        keyset = set(keys)
        source = [g for g in self.jira.groups if keyset & set(g["keys"])]
        candidates = [
            g for g in self.jira.groups
            if not (g["keys"] and set(g["keys"]) <= keyset)
        ]
        if not candidates and not source:
            self._jira_new_group_from_prompt(keys)
            return
        n = len(keys)
        plural = "s" if n != 1 else ""
        choice = self._pick_group(
            f"Add {n} ticket{plural} to group", candidates,
            allow_remove=bool(source),
            names=[f"{c['key']}  {c.get('summary', '')}" for c in targets],
            allow_new=True, members_key="keys", unit="ticket",
        )
        if choice is None:
            return
        if isinstance(choice, tuple) and choice[0] == "new":
            self._jira_new_group_from_prompt(keys, initial=choice[1])
            return
        new_groups = []
        for g in self.jira.groups:
            remaining = [k for k in g["keys"] if k not in keyset]
            if isinstance(choice, dict) and g["id"] == choice["id"]:
                remaining = remaining + keys
            new_groups.append({**g, "keys": remaining})
        if not self._commit_jira_groups(new_groups):
            return
        if isinstance(choice, dict):
            self.flash_msg = f"Added {n} ticket{plural} to {choice['name']!r}"
        else:
            self.flash_msg = f"Removed {n} ticket{plural} from {len(source)} group(s)"

    def _action_jira_rename_group(self):
        card = self._jira_cursor_card()
        group = next(
            (g for g in self.jira.groups if card and card["key"] in g["keys"]), None
        )
        if group is None:
            self.flash_msg = "Ticket is not in a group — G creates one"
            return
        old = group["name"]
        name = self._input_prompt("Rename ticket group", initial=old)
        name = name.strip() if name else ""
        if not name or name == old:
            return
        if any(g["id"] != group["id"] and g["name"].lower() == name.lower()
               for g in self.jira.groups):
            self.flash_msg = f"A ticket group named {name!r} already exists"
            return
        new_groups = [
            {**g, "name": name} if g["id"] == group["id"] else g for g in self.jira.groups
        ]
        if self._commit_jira_groups(new_groups):
            self.flash_msg = f"Renamed ticket group {old!r} → {name!r}"

    def _jira_fold(self, fold=None):
        row = self._jira_cursor_row()
        if row is None:
            return
        group = row.group
        want = (not group.folded) if fold is None else fold
        if want == group.folded:
            self._jira_select_group(group.id)
            return
        if want:
            self.jira.collapsed.add(group.pref_id)
        else:
            self.jira.collapsed.discard(group.pref_id)
        prefs = _load_dash_prefs()
        prefs["jira_collapsed_columns"] = sorted(self.jira.collapsed)
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self._jira_select_group(group.id)
        self.flash_msg = f"{'Folded' if want else 'Unfolded'} {group.title}"

    def _jira_set_sort(self, mode):
        keep = self._jira_cursor_key()
        self.jira_sort = mode
        prefs = _load_dash_prefs()
        prefs["jira_sort"] = mode
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self._jira_select_key(keep)
        self.flash_msg = f"Sort within group: {mode}"

    def _jira_cycle_sort(self):
        self._jira_set_sort(next_mode(
            self.jira_sort, _jira.JIRA_SORT_MODES, self.pinned_jira_sort_modes,
        ))

    def _action_jira_open_current(self):
        keys = list((self.jira.pins if self.jira else {}).get("current") or [])
        if not keys:
            self.flash_msg = "No current ticket - press c to mark one"
            return
        issues = self.jira.cache.get("issues") or {}
        base_url = _jira.jira_base_url(_env_value).rstrip("/")
        urls = [
            (issues.get(key) or {}).get("url") or "%s/browse/%s" % (base_url, key)
            for key in keys
        ]
        n = open_urls(urls)
        if len(keys) == 1:
            self.flash_msg = f"Opened {keys[0]} in browser"
        else:
            self.flash_msg = f"Opened {n} current ticket(s) in browser"

    def _jira_save_preset_pref(self):
        tokens = _jira.preset_tokens(self.search)
        prefs = _load_dash_prefs()
        prefs["jira_filters"] = tokens
        _save_dash_prefs(prefs)
        self.jira_preset = tokens

    def _jira_remember_preset(self):
        self._jira_save_preset_pref()
        self.selected.clear()
        self._rebuild_rows()
        self._jira_clamp()
        self.flash_msg = f"Filter: {self.search}" if self.search else "Presets cleared"

    def _jira_escape(self):
        if self.selected:
            self.selected.clear()
            return True
        if self.search:
            self.search = ""
            self._rebuild_rows()
            self.flash_msg = "Filter cleared"
            return True
        if self.jira_expanded:
            self.jira_expanded = set()
            return True
        return False

    def _action_jira_presets(self):
        if self.jira is None:
            return
        sections = _jira.preset_sections(
            self.jira.cache["issues"], self.jira.pins,
            self.jira.cache.get("ghosts"), self.jira.cache.get("identity"),
        )
        flat = [row for _title, rows in sections for row in rows]
        if not flat:
            return
        sel = 0
        click_mask = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED
        )
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def apply(token):
            self.search = _jira.set_token(self.search, token)
            self._jira_remember_preset()

        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Filter presets", curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            active = {t.lower() for t in _jira._raw_tokens(_jira.preset_tokens(self.search))}
            lines, idx = [], 0
            for title, rows in sections:
                lines.append(("hdr", title))
                for _ in rows:
                    lines.append(("row", idx))
                    idx += 1
            room = max(1, h - 5)
            sel_line = next(i for i, (k, v) in enumerate(lines) if k == "row" and v == sel)
            top = max(0, min(sel_line - room + 1, len(lines) - room)) \
                if sel_line >= room else 0
            row_of = {}
            y = 3
            for kind, value in lines[top:top + room]:
                if kind == "hdr":
                    put(y, 2, f"── {value} ──", dim)
                else:
                    token, label, count = flat[value]
                    row_of[y] = value
                    put(
                        y, 2, f" {label:<18}  {count:>4} ",
                        curses.A_REVERSE if value == sel else 0,
                    )
                    if token.lower() in active:
                        put(y, 2 + 26, " ◂ current", dim)
                y += 1
            put(
                h - 1, 0,
                " ↑/↓=move  Enter=apply  click=apply  c=clear presets  Esc/q=cancel", dim,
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
                    _id, _mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    apply(flat[row_of[my]][0])
                    return
            elif (nav := menu_nav(ch, sel, len(flat), room, vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l")):
                apply(flat[sel][0])
                return
            elif ch == ord("c"):
                self.search = _jira.clear_presets(self.search)
                self._jira_remember_preset()
                return
            elif ch == ord("q"):
                return

    def _action_jira_open(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        n = open_urls([c["url"] for c in targets])
        self.flash_msg = f"Opened {n} ticket(s) in browser"

    def _jira_pr_labels(self, key):
        return [label for label, _ in (self.jira_card_links.get(key) or {}).get("prs", [])]

    def _action_jira_implement(self, devin=False):
        if devin:
            card = self._jira_cursor_card()
            targets = [card] if card else []
            if card:
                self._jira_multi_note(card["key"])
        else:
            targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        live = [c for c in targets if not c.get("ghost")]
        if not live:
            self.flash_msg = f"{targets[0]['key']} left your board"
            return
        skills = self._skills()
        if devin:
            refusal = devin_refusal()
            if refusal:
                self.flash_msg = refusal
                return
            card = live[0]
            prompt = _jira.implement_prompt(card, self._jira_pr_labels(card["key"]), skills)
            self._edit_and_launch(
                f"Implement {card['key']} — Devin prompt", initial=prompt, backend="devin"
            )
            return
        if len(live) == 1:
            card = live[0]
            key = card["key"]
            prompt = _jira.implement_prompt(card, self._jira_pr_labels(key), skills)
            self._edit_and_launch(
                f"Implement {key} — prompt", initial=prompt,
                name=_jira.implement_job_name(card), link_jira_key=key,
            )
            if self.flash_msg.startswith("Launched"):
                self.flash_msg = f"Launched implement job for {key}"
            return
        n = len(live)
        if not self._confirm(
            f"Launch an implement job for {n} ticket(s)?",
            [f"{c['key']}  {c.get('summary', '')[:50]}" for c in live],
        ):
            return
        for card in live:
            key = card["key"]
            prompt = _jira.implement_prompt(card, self._jira_pr_labels(key), skills)
            body = re.sub(r"^\[[^\]]+\]\s*", "", prompt, count=1)
            self._launch_job(key, _jira.implement_job_name(card), body,
                             link_jira_key=key, open_after=False)
            if self.flash_msg.startswith("Launch failed"):
                return
        self.selected.clear()
        self.flash_msg = f"Launched {n} implement job(s) — see Jobs tab (1)"

    def _apply_jira_link_toggles(self, pairs):
        """Toggle each (job_id, key) in the sidecar; returns (linked, unlinked)
        counts, or None when the sidecar could not be written."""
        jobs = {j["_id"]: j for j in self.jobs}
        kw = {"name_of": _helper.display_name, "branch_of": branch_of_cwd}

        def maps_to(job, key, meta):
            entry = _jira.jira_links_map([job], {job["_id"]: meta}, (), {}, **kw).get(key)
            return bool(entry and entry["jobs"])

        linked = unlinked = 0
        for jid, key in pairs:
            job = jobs.get(jid)
            if job is None:
                continue
            meta = self.sidecar.get(jid, {})
            bare = {**meta, "jiraLinks": [], "jiraUnlinks": []}
            new_meta = _helper.toggle_jira_link(meta, key, maps_to(job, key, bare))
            if new_meta:
                self.sidecar[jid] = new_meta
            else:
                self.sidecar.pop(jid, None)
            if maps_to(job, key, new_meta):
                linked += 1
            else:
                unlinked += 1
        try:
            self._save_sidecar()
        except OSError as exc:
            self.flash_msg = f"Could not write sidecar: {exc}"
            return None
        return linked, unlinked

    def _action_jira_link_job(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        keys = [c["key"] for c in targets]
        linked_ids = {
            jid for k in keys for jid, _ in self.jira_links.get(k, {}).get("jobs", [])
        }
        candidates = sort_jobs_running_first(self._enriched_jobs())
        title = (
            f"Link a job to {keys[0]}" if len(keys) == 1
            else f"Link a job to {len(keys)} tickets"
        )
        jid = self._pick_job(title, candidates, linked_ids)
        if jid is None:
            return
        job = next((j for j in self.jobs if j["_id"] == jid), None)
        counts = self._apply_jira_link_toggles([(jid, k) for k in keys])
        if counts is None:
            return
        self._recompute_pr_links()
        self._rebuild_rows()
        linked, unlinked = counts
        name = _helper.display_name(job, self.sidecar.get(jid, {}))[:30] if job else jid[:8]
        label = keys[0] if len(keys) == 1 else f"{len(keys)} tickets"
        parts = []
        if linked:
            parts.append(f"Linked {name} → {label}")
        if unlinked:
            parts.append(f"Unlinked {name} from {label}")
        self.flash_msg = "; ".join(parts) or "No change"

    def _action_jira_open_prs(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        keys = [c["key"] for c in targets]
        urls = list(dict.fromkeys(
            url for k in keys for url, _ in self.jira_links.get(k, {}).get("prs", [])
        ))
        if not urls:
            self.flash_msg = (
                f"No PRs linked to {keys[0]}" if len(keys) == 1
                else f"No PRs linked to {len(keys)} tickets"
            )
            return
        self.flash_msg = f"Opened {open_urls(urls)} PR(s) in browser"

    def _action_jira_fix_loop(self, devin=False):
        """
        U (Jira tab): launch /fix-pr-loop on the PR linked to the ticket under
        the cursor (a picker when several), linked to the PR and the ticket.
        Claude job when the skill is on Claude's path, else Devin; the
        menu's "as Devin" entry forces a Devin session.
        """
        card = self._jira_cursor_card()
        if card is None:
            self.flash_msg = "Select a ticket first"
            return
        key = card["key"]
        if card.get("ghost"):
            self.flash_msg = f"{key} left your board"
            return
        self._jira_multi_note(key)
        urls = list(dict.fromkeys(
            url for url, _ in self.jira_links.get(key, {}).get("prs", [])
        ))
        if not urls:
            self.flash_msg = f"No PRs linked to {key}"
            return
        prs = [p for p in map(self._pr_dict_for_url, urls) if p]
        if not prs:
            self.flash_msg = f"No PRs linked to {key}"
            return
        if len(prs) == 1:
            pr = prs[0]
        else:
            pr = self._fuzzy_pick(
                f"Fix-loop which PR for {key}?", prs, label=self._pr_label,
                haystack=lambda p: f"{p['repo_short']}#{p['number']} {p['title']}",
            )
            if pr is None:
                return
        backend = "devin" if devin else loop_fix_backend(self._skills())
        refusal = backend == "devin" and devin_refusal("devin CLI not found — /fix-pr-loop runs as a Devin session")
        if refusal:
            self.flash_msg = refusal
            return
        if backend == "devin" and not loop_fix_devin_skill_installed():
            self.flash_msg = LOOP_FIX_MISSING_MSG
            return
        cat = fix_job_category(_helper.load_categories())
        self._fix_loop_launch_one(pr, backend, cat, link_jira_key=key)

    def _action_jira_jump_jobs(self):
        card = self._jira_cursor_card()
        if card is None:
            self.flash_msg = "Select a ticket first"
            return
        key = card["key"]
        self._jira_multi_note(key)
        self._switch_tab(TAB_JOBS)
        self.search = f"jira:{key}"
        self._rebuild_rows()
        self.flash_msg = f"Jobs tab filtered to jira:{key}"

    def _action_jira_copy(self, field, label):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        if _copy_to_clipboard("\n".join(c[field] for c in targets)):
            self.flash_msg = f"Copied {len(targets)} {label}(s)"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _jira_write_ready(self, card):
        if card is None:
            return "Select a ticket first"
        if self.jira is None or self.jira.client is None:
            return "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
        if (self.jira.cache.get("error") or {}).get("kind") == "auth":
            return self.jira_error or "jira: check JIRA_API_TOKEN  (r=retry)"
        if card.get("ghost"):
            return "Ghost tickets are read-only (o/y/Y only)"
        return None

    def _jira_multi_note(self, key):
        if self.selected:
            self.flash_msg = (
                f"Acting on {key} (cursor); {len(self.selected)} selected ignored"
            )

    def _jira_card_for(self, key):
        for col in self._jira_visible_columns():
            for card in col["cards"]:
                if card["key"] == key:
                    return card
        return None

    def _action_jira_expand(self):
        key = self._jira_cursor_key()
        if key is None:
            self.flash_msg = "Select a ticket first"
            return
        self.jira_expanded.symmetric_difference_update({key})
        self._jira_multi_note(key)

    def _action_jira_expand_all(self):
        keys = {
            card["key"] for col in self._jira_visible_columns()
            for card in col["cards"]
        }
        if keys & set(self.jira_expanded):
            self.jira_expanded.clear()
        else:
            self.jira_expanded.update(keys)

    def _jira_merge_issue(self, key, extra_fields=()):
        jira = self.jira
        field_ids = jira.columns.get("field_ids")
        fields = _jira.jira_fields(field_ids)
        if extra_fields:
            fields += "," + ",".join(extra_fields)
        try:
            status, data = jira.client.issue(key, fields)
        except _jira.JiraError:
            return None
        if status != 200 or not isinstance(data, dict):
            return None
        issue = _jira.normalize_issue(data, field_ids, jira.client.base_url)
        old = jira.cache["issues"].get(key) or {}
        issue["custom"] = {**(old.get("custom") or {}), **issue["custom"]}
        jira.cache["issues"][key] = issue
        _jira.prune_hidden(jira.cache)
        _jira.save_jira_cache(jira.cache)
        return issue

    def _jira_reselect(self, key):
        self._rebuild_rows()
        self._jira_select_key(key)

    def _action_jira_edit_description(self):
        card = self._jira_cursor_card()
        err = self._jira_write_ready(card)
        if err:
            self.flash_msg = err
            return
        key = card["key"]
        client = self.jira.client
        self._jira_multi_note(key)
        updated = _jira.parse_jira_time(card.get("updated"))
        if updated is None or time.time() - updated > _jira.JIRA_DESC_CONFLICT_SECS:
            fresh = self._jira_merge_issue(key)
            if fresh and fresh["description"] != card["description"]:
                self.flash_msg = "Description changed on Jira - reloaded"
                self._jira_reselect(key)
            text0 = (fresh or card)["description"]
        else:
            text0 = card["description"]
        prefs = _load_dash_prefs()
        if (
            prefs.get("jira_warn_rich_desc", True)
            and _jira.has_rich_blocks(text0)
            and key not in self._jira_rich_warned
        ):
            self._jira_rich_warned.add(key)
            if not self._confirm(
                f"{key} has media / rich blocks",
                ["Editing here may flatten them.", "Continue?"],
            ):
                return
        initial = text0
        while True:
            text = self._edit_text(
                f"Edit description — {key}", multiline=True, initial=initial,
                confirm_cancel=True, allow_images=False, complete_slash=False,
                hint=JIRA_DESC_EDITOR_HINT,
                cancel_title="Discard the description edit?",
            )
            if text is None:
                return
            if text == text0.strip():
                self.flash_msg = "No changes"
                return
            try:
                status, data = client.set_description(key, text)
            except _jira.JiraError as exc:
                status, data = 0, {"errorMessages": [exc.msg]}
            if status in (200, 204):
                issue = self.jira.cache["issues"][key]
                issue["description"] = text
                issue["updated"] = _jira.iso_utc(time.time())
                _jira.save_jira_cache(self.jira.cache)
                self._jira_reselect(key)
                self.flash_msg = f"Saved description for {key}"
                if self._jira_merge_issue(key):
                    self._jira_reselect(key)
                return
            self.flash_msg = "jira: " + _jira.write_error_message(status, data)
            initial = text

    def _jira_write_targets(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return None
        for card in targets:
            err = self._jira_write_ready(card)
            if err:
                self.flash_msg = err
                return None
        return targets
