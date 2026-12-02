# Part of scripts/sb-agents-dash.py: PR links, expand, pins, tiers, open, Slack thread modal.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashPrActionsMixin:
    # ── PR ↔ job links ────────────────────────────────────────────────

    @staticmethod
    def _pr_flash_label(url):
        m = PR_URL_RE.search(url)
        return f"{m.group(2)}#{m.group(3)}" if m else url

    def _apply_pr_link_toggles(self, pairs):
        """Toggle each (job_id, url) in the sidecar (a Jira suggestion is
        confirmed instead); returns (linked, unlinked, confirmed) counts, or
        None when the sidecar could not be written."""
        known = known_repos_from_prs(self.prs)
        jobs = {j["_id"]: j for j in self.jobs}
        linked = unlinked = confirmed = 0
        for jid, url in pairs:
            job = jobs.get(jid)
            if job is None:
                continue
            meta = self.sidecar.get(jid, {})
            scan = (self.pr_link_scan.get(jid) or {}).get("urls", [])
            jira = jira_pr_candidates(
                [job], self.sidecar, known, self.prs
            ).get(jid)
            bare = {**meta, "prLinks": [], "prUnlinks": []}
            auto = url in job_pr_links(job, bare, scan, known, jira)
            current = job_pr_links(job, meta, scan, known, jira)
            suggested = current.get(url) == "jira"
            new_meta = toggle_pr_link(meta, url, auto, suggested)
            if new_meta:
                self.sidecar[jid] = new_meta
            else:
                self.sidecar.pop(jid, None)
            if suggested:
                confirmed += 1
            elif url in job_pr_links(job, new_meta, scan, known, jira):
                linked += 1
            else:
                unlinked += 1
        try:
            self._save_sidecar()
        except OSError as exc:
            self.flash_msg = f"Could not write sidecar: {exc}"
            return None
        self._recompute_pr_links()
        return linked, unlinked, confirmed

    @staticmethod
    def _link_flash(counts, label):
        linked, unlinked, confirmed = counts
        parts = []
        if confirmed:
            parts.append(f"Confirmed {confirmed} job(s) → {label}")
        if linked:
            parts.append(f"Linked {linked} job(s) → {label}")
        if unlinked:
            parts.append(f"Unlinked {unlinked} job(s) from {label}")
        return "; ".join(parts) or "No change"

    def _pr_picker_candidates(self):
        seen, prs = set(), []
        for kind in PR_KINDS:
            for p in self.prs.get(kind, []):
                if p["url"] not in seen and not p.get("is_issue"):
                    seen.add(p["url"])
                    prs.append(p)
        prs.sort(key=lambda p: p.get("created", ""), reverse=True)
        prs.sort(key=lambda p: -self._pr_tier(p["url"]))
        return prs

    def _action_link_pr(self):
        """L (Jobs tab): toggle a PR link on the selected job(s); on a PR
        row, unlink that PR."""
        row = self.rows[self.cursor] if self.rows else None
        if not self.selected and row and row["kind"] == ROW_JOB_PR:
            counts = self._apply_pr_link_toggles([(row["job_id"], row["url"])])
            if counts is None:
                return
            self._rebuild_rows()
            self._select_by_id(row["job_id"])
            self.flash_msg = self._link_flash(
                counts, self._pr_flash_label(row["url"])
            )
            return
        ids = self._selected_job_ids()
        if not ids:
            self.flash_msg = "Select a job first"
            return
        by_source = [
            (u, src) for jid in ids
            for u, src in self.pr_link_sources.get(jid, {}).items()
        ]
        linked_urls = {u for u, src in by_source if src != "jira"}
        suggested_urls = {u for u, src in by_source if src == "jira"} - linked_urls
        n = len(ids)
        url = self._pick_pr(
            f"Link PR to {n} job{'s' if n != 1 else ''}",
            self._pr_picker_candidates(), linked_urls, suggested_urls,
        )
        if not url:
            return
        counts = self._apply_pr_link_toggles([(jid, url) for jid in ids])
        if counts is None:
            return
        self._rebuild_keeping_cursor()
        self.flash_msg = self._link_flash(counts, self._pr_flash_label(url))

    def _action_open_job_prs(self):
        """P (Jobs tab): open every PR linked to the job under the cursor."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_JOBGROUP_HEADER and row.get("pr_url"):
            self.flash_msg = f"Opened {open_urls([row['pr_url']])} PR(s) in browser"
            return
        job_id = row["job_id"] if row["kind"] == ROW_JOB_PR else row["id"]
        if row["kind"] not in JOB_ROW_KINDS + (ROW_JOB_PR,):
            return
        urls = self.pr_links_by_job.get(job_id, [])
        if not urls:
            self.flash_msg = "No PRs linked — press L to link one"
            return
        self.flash_msg = f"Opened {open_urls(urls)} PR(s) in browser"

    def _action_jump_pr_tab(self):
        """J (Jobs tab): show the row's linked PR in the PRs tab."""
        targets = self._job_tab_pr_targets("Show")
        if targets is None:
            return
        if not targets:
            self.flash_msg = "No PR here — expand a job's PRs (e) or link one (L)"
            return
        url = targets[0]["url"]
        label = self._pr_flash_label(url)
        self._switch_tab(TAB_PRS)
        if not self._select_pr_row(url) and self.search:
            self.search = ""
            self._rebuild_rows()
            self._select_pr_row(url)
        if self.rows and self.rows[self.cursor].get("id") == url:
            self.flash_msg = f"Showing {label} in the PRs tab"
            return
        self._switch_tab(TAB_JOBS)
        self.flash_msg = (
            f"{label} isn't listed yet — PRs still loading, try again"
            if self._prs_fetch_in_flight()
            else f"{label} isn't in the PRs tab (it only lists PRs involving you)"
        )

    def _select_pr_row(self, url):
        """Cursor onto the PRs-tab row for `url`; False when it isn't listed."""
        for i, r in enumerate(self.rows):
            if r["kind"] == ROW_PR and r["id"] == url:
                self.cursor = i
                self._clamp_scroll()
                return True
        return False

    def _action_pr_link_job(self):
        """L (PRs tab): unlink the highlighted job row, else pick a job to
        toggle on the selected PR(s)."""
        row = self.rows[self.cursor] if self.rows else None
        if row and row["kind"] == ROW_PR_JOB and not self.selected:
            counts = self._apply_pr_link_toggles(
                [(row["job_id"], row["pr_url"])]
            )
            if counts is None:
                return
            self._rebuild_rows()
            self._select_by_id(row["pr_url"])
            self.flash_msg = self._link_flash(
                counts, self._pr_flash_label(row["pr_url"])
            )
            return
        targets = [
            r["url"] for r in self._pr_targets() if not r.get("is_issue")
        ]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        tset = set(targets)
        linked_ids = {
            jid for url in tset for jid in self.pr_links_by_pr.get(url, [])
        }
        candidates = sort_jobs_running_first(self._enriched_jobs())
        n = len(targets)
        jid = self._pick_job(
            f"Link a job to {n} PR{'s' if n != 1 else ''}",
            candidates, linked_ids,
        )
        if not jid:
            return
        counts = self._apply_pr_link_toggles([(jid, url) for url in targets])
        if counts is None:
            return
        self.expanded_prs = set(self.expanded_prs) | tset
        self._persist_expanded_prs()
        self._rebuild_keeping_cursor()
        label = (
            self._pr_flash_label(targets[0]) if n == 1 else f"{n} PRs"
        )
        self.flash_msg = self._link_flash(counts, label)

    def _persist_expanded_prs(self):
        """Write the expanded-PR set to the prefs file, dropping URLs that
        left the PR cache."""
        live = {p["url"] for items in self.prs.values() for p in items}
        if live:
            self.expanded_prs = set(self.expanded_prs) & live
        try:
            _save_expanded_prs(self.expanded_prs)
        except OSError:
            pass

    def _persist_expanded_job_prs(self):
        live = {j["_id"] for j in self.jobs}
        self.expanded_job_prs = set(self.expanded_job_prs) & live
        try:
            _save_expanded_job_prs(self.expanded_job_prs)
        except OSError:
            pass

    def _set_job_prs_expanded(self, jid, expanded):
        current = set(self.expanded_job_prs)
        self.expanded_job_prs = current | {jid} if expanded else current - {jid}
        self._persist_expanded_job_prs()
        self._rebuild_rows()
        self._select_by_id(jid)

    def _toggle_job_prs(self, row):
        if not row.get("prs"):
            self.flash_msg = "No PRs linked — press L to link one"
            return
        self._set_job_prs_expanded(row["id"], row["id"] not in self.expanded_job_prs)

    def _set_pr_expanded(self, urls, expanded, land_on=None):
        urls = set(urls)
        current = set(self.expanded_prs)
        self.expanded_prs = current | urls if expanded else current - urls
        self._persist_expanded_prs()
        self._rebuild_rows()
        if land_on:
            self._select_by_id(land_on)

    def _toggle_pr_expand(self):
        """e (PRs tab): expand / collapse the linked jobs of the PR under
        the cursor (or of a job row's parent PR)."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_PR_JOB:
            url = row["pr_url"]
        elif row["kind"] == ROW_PR:
            url = row["url"]
            if not row.get("job_count"):
                self.flash_msg = "No jobs linked — press L to link one"
                return
        else:
            return
        self._set_pr_expanded(
            [url], url not in self.expanded_prs, land_on=url
        )

    def _action_pr_expand_all(self):
        """E (PRs tab): expand every PR that has linked jobs, or collapse
        them all when every one is already expanded."""
        urls = {
            r["url"] for r in self.rows
            if r["kind"] == ROW_PR and r.get("job_count")
        }
        if not urls:
            self.flash_msg = "No linked jobs to expand"
            return
        expand = not urls <= set(self.expanded_prs)
        self._set_pr_expanded(urls, expand)
        self.flash_msg = (
            f"{'Expanded' if expand else 'Collapsed'} {len(urls)} PR(s)"
        )

    def _collapse_pr_at_cursor(self):
        """←: collapse the PR's job rows (never expands)."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_PR_JOB:
            url = row["pr_url"]
        elif row["kind"] == ROW_PR and row.get("expanded"):
            url = row["url"]
        else:
            return
        self._set_pr_expanded([url], False, land_on=url)

    def _pr_job_at_cursor(self):
        if self.rows and self.cursor < len(self.rows):
            row = self.rows[self.cursor]
            if row["kind"] == ROW_PR_JOB:
                return {**row, "id": row["job_id"]}
        return None

    def _peek_pr_job(self):
        job = self._pr_job_at_cursor()
        if job:
            self._view_thread(job)

    def _pr_tier(self, url):
        if url in self.pr_active:
            return 3
        if url in self.pr_current:
            return 2
        if url in self.pr_pinned:
            return 1
        return 0

    def _commit_pr_pins(self, pinned, current, active=None):
        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        if active is None:
            active = self.pr_active
        self.pr_pinned, self.pr_current, self.pr_active = pinned, current, active
        write_pr_pins(self.jobs_dir, pinned, current, active)
        self.selected.clear()
        self._rebuild_rows()
        if keep_id:
            self._select_by_id(keep_id)
        self._clamp_scroll()

    @staticmethod
    def _toggle_urls(urls, targets):
        urls = list(urls)
        on = off = 0
        for url in targets:
            if url in urls:
                urls.remove(url)
                off += 1
            else:
                urls.append(url)
                on += 1
        return urls, on, off

    def _action_pr_current(self):
        targets = [r["url"] for r in self._pr_targets()]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        current, on, off = self._toggle_urls(self.pr_current, targets)
        self._commit_pr_pins(list(self.pr_pinned), current)
        if on and off:
            self.flash_msg = f"Marked {on} current, unmarked {off}"
        elif on:
            self.flash_msg = f"Marked {on} as current"
        else:
            self.flash_msg = f"Unmarked {off} current"

    def _action_pr_active(self):
        targets = [r["url"] for r in self._pr_targets()]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        active, on, off = self._toggle_urls(self.pr_active, targets)
        pinned = list(self.pr_pinned)
        current = list(self.pr_current)
        for url in targets:
            if url in active:
                if url not in pinned:
                    pinned.append(url)
                if url not in current:
                    current.append(url)
        self._commit_pr_pins(pinned, current, active)
        if on and off:
            self.flash_msg = f"Marked {on} active, unmarked {off}"
        elif on:
            self.flash_msg = f"Marked {on} as active"
        else:
            self.flash_msg = f"Unmarked {off} active"

    def _action_pr_pin(self):
        targets = [r["url"] for r in self._pr_targets()]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        pinned, on, off = self._toggle_urls(self.pr_pinned, targets)
        self._commit_pr_pins(pinned, list(self.pr_current))
        if on and off:
            self.flash_msg = f"Pinned {on}, unpinned {off} PR(s)"
        elif on:
            self.flash_msg = f"Pinned {on} PR(s) — moved to top"
        else:
            self.flash_msg = f"Unpinned {off} PR(s)"

    def _action_pr_tier(self, delta):
        targets = [r["url"] for r in self._pr_targets()]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        pinned, current, active = (
            list(self.pr_pinned), list(self.pr_current), list(self.pr_active)
        )
        changed = Counter()
        for url in targets:
            old = self._pr_tier(url)
            new = max(0, min(3, old + delta))
            if new == old:
                continue
            if new >= 1 and url not in pinned:
                pinned.append(url)
            if new == 0 and url in pinned:
                pinned.remove(url)
            if new >= 2 and url not in current:
                current.append(url)
            if new < 2 and url in current:
                current.remove(url)
            if new == 3 and url not in active:
                active.append(url)
            if new < 3 and url in active:
                active.remove(url)
            changed[self.TIER_NAMES[new]] += 1
        if not changed:
            edge = 3 if delta > 0 else 0
            self.flash_msg = f"Already {self.TIER_NAMES[edge]}"
            return
        self._commit_pr_pins(pinned, current, active)
        verb = "Promoted" if delta > 0 else "Demoted"
        summary = ", ".join(f"{n} to {tier}" for tier, n in changed.items())
        self.flash_msg = f"{verb} {summary}"

    @staticmethod
    def _pr_label(pr):
        return f"{pr['repo_short']}#{pr['number']}  {pr['title'][:50]}"

    def _action_pr_open(self):
        job = None if self.selected else self._pr_job_at_cursor()
        if job:
            self._open_in_claude(job)
            return
        targets = self._pr_targets()
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        n = open_urls([r["url"] for r in targets])
        self.flash_msg = f"Opened {n} PR(s) in browser"

    def _action_pr_open_slack(self):
        """s (PRs tab): open the Slack review thread of the selected PR(s)."""
        targets = self._pr_targets()
        job = self._pr_job_at_cursor()
        if not targets and job:
            targets = [
                r for r in self.rows
                if r["kind"] == ROW_PR and r["url"] == job["pr_url"]
            ]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        urls = [t["slack_permalink"] for t in targets if t.get("slack_permalink")]
        if not urls:
            self.flash_msg = "No Slack thread known for " + (
                "these PRs" if len(targets) > 1 else "this PR"
            )
            return
        n = open_urls(urls)
        missing = len(targets) - len(urls)
        self.flash_msg = f"Opened {n} Slack thread(s)" + (
            f" — {missing} PR(s) have none" if missing else ""
        )

    def _action_pr_thread(self):
        """v / click 💬 (PRs tab): Slack thread modal with a reply box."""
        pr = None
        row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
        if row is not None and row["kind"] == ROW_PR:
            pr = row
        elif row is not None and row["kind"] == ROW_PR_JOB:
            pr = next(
                (r for r in self.rows
                 if r["kind"] == ROW_PR and r["url"] == row["pr_url"]),
                None,
            )
        else:
            targets = self._pr_targets()
            pr = targets[0] if targets else None
        if pr is None:
            self.flash_msg = "Select a PR first"
            return
        ref = slack_thread_ref(pr)
        if ref is None:
            self.flash_msg = "No Slack thread known for this PR"
            return
        token, err = slack_token()
        if not token:
            self.flash_msg = err
            return
        self._slack_thread_modal(pr, ref[0], ref[1], token)

    def _slack_thread_load(self, st, token):
        messages, err = fetch_slack_thread(st.channel_id, st.ts, token)
        if err:
            self.flash_msg = "slack: " + err
            return
        st.messages = messages
        self._slack_thread_names(st, token)

    def _slack_thread_names(self, st, token):
        if not hasattr(self, "_slack_user_names"):
            self._slack_user_names = {}
        ids = sorted({m["user"] for m in st.messages if m.get("user")})
        st.names = slack_user_names(ids, token, self._slack_user_names)

    @staticmethod
    def _slack_thread_avail(h):
        return max(1, h - 3 - (3 if h >= 12 else 0))

    def _draw_slack_thread(self, st, h, w, flush=True):
        pr = st.pr
        self.scr.erase()
        title = f" 💬 {pr['repo_short']}#{pr['number']} — #{st.channel} thread ({len(st.messages)})"
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        used = display_width(title)
        self._safe_addstr(
            0, used,
            _jira.fit(f"  {pr.get('title', '')}", max(0, w - used - 1)).rstrip(),
            curses.A_DIM,
        )
        # The rule row doubles as the flash line: the footer is hidden under
        # the reply editor, so a failed post would otherwise go unexplained.
        if self.flash_msg:
            self._safe_addstr(
                1, 0, fit_cells(f" {self.flash_msg}", w - 1),
                curses.color_pair(C_YELLOW) | curses.A_BOLD,
            )
        else:
            self._safe_addstr(1, 0, "─" * (w - 1), curses.A_DIM)
        avail = self._slack_thread_avail(h)
        for i in range(avail):
            if st.scroll + i >= len(st.lines):
                break
            segments, attr = st.lines[st.scroll + i]
            self._jira_draw_segments(2 + i, 0, segments, attr, w - 1)
        if h >= 12:
            inner = max(0, w - 3)
            border = curses.A_DIM
            top = "╭─ Reply " + "─" * max(0, inner - 8) + "╮"
            self._safe_addstr(h - 4, 0, fit_cells(top, w - 1), border)
            self._safe_addstr(h - 3, 0, "│ > ", border)
            hint = fit_cells("Type a reply… (Enter or a)", max(0, inner - 3))
            self._safe_addstr(
                h - 3, 4, hint, curses.color_pair(C_DIM) | curses.A_DIM
            )
            self._safe_addstr(h - 3, w - 2, "│", border)
            self._safe_addstr(h - 2, 0, fit_cells("╰" + "─" * inner + "╯", w - 1), border)
        self._safe_addstr(
            h - 1, 0,
            " ←/q=back  Enter/a=reply  j/k=scroll  PgUp/PgDn  g/G=top/end  "
            "r=refresh  o=Slack  y=copy link",
            curses.color_pair(C_DIM) | curses.A_DIM,
        )
        if flush:
            self.scr.refresh()

    def _slack_thread_reply(self, st, token):
        initial = ""
        self._editor_backdrop = lambda flush=False: self._draw_slack_thread(
            st, *self.scr.getmaxyx(), flush=flush
        )
        try:
            while True:
                text = self._edit_text(
                    f"Reply in #{st.channel}", multiline=True, required=True,
                    confirm_cancel=True, allow_images=False, complete_slash=False,
                    hint=SLACK_REPLY_EDITOR_HINT, cancel_title="Discard this reply?",
                    initial=initial,
                )
                if text is None:
                    return
                try:
                    data = slack_api_post(
                        "chat.postMessage",
                        {"channel": st.channel_id, "thread_ts": st.ts, "text": text},
                        token,
                    )
                except Exception as exc:  # noqa: BLE001 - network/URL errors become a status line
                    self.flash_msg = "slack: " + _first_line(exc, "slack unreachable")
                    initial = text
                    continue
                if data.get("ok"):
                    st.messages.append(data.get("message") or {
                        "user": "", "text": text,
                        "ts": data.get("ts") or f"{time.time():.6f}",
                    })
                    self._slack_thread_names(st, token)
                    st.follow_end = True
                    st.wrapped_w = -1
                    self.flash_msg = f"Reply posted to #{st.channel}"
                    return
                error = data.get("error") or "slack error"
                if error in ("missing_scope", "not_allowed_token_type"):
                    self.flash_msg = (
                        "slack: token can't post (needs chat:write) — paste a user "
                        "token with chat:write (Settings › PRs › Slack sign-in)"
                    )
                else:
                    self.flash_msg = "slack: " + error
                initial = text
        finally:
            self._editor_backdrop = None

    def _slack_thread_modal(self, pr, channel_id, ts, token):
        st = SimpleNamespace(
            pr=pr, channel_id=channel_id, ts=ts,
            channel=pr.get("slack_channel") or channel_id,
            messages=[], names={}, lines=[], wrapped_w=-1, scroll=0, follow_end=True,
        )
        self._slack_thread_load(st, token)
        self._disable_mouse()
        try:
            while True:
                h, w = self.scr.getmaxyx()
                if w != st.wrapped_w:
                    st.lines = slack_thread_lines(st.messages, st.names, w, time.time())
                    st.wrapped_w = w
                avail = self._slack_thread_avail(h)
                max_scroll = max(0, len(st.lines) - avail)
                if st.follow_end:
                    st.scroll = max_scroll
                st.scroll = min(max(0, st.scroll), max_scroll)
                self._draw_slack_thread(st, h, w)
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue
                if ch in (curses.KEY_LEFT, ord("h"), ord("q"), 27):
                    return
                self.flash_msg = ""
                if ch in (curses.KEY_DOWN, ord("j")):
                    st.scroll += 1
                    st.follow_end = st.scroll >= max_scroll
                elif ch in (curses.KEY_UP, ord("k")):
                    st.scroll -= 1
                    st.follow_end = False
                elif ch == curses.KEY_SF:
                    st.scroll += JUMP_ROWS
                    st.follow_end = st.scroll >= max_scroll
                elif ch == curses.KEY_SR:
                    st.scroll -= JUMP_ROWS
                    st.follow_end = False
                elif ch == curses.KEY_NPAGE:
                    st.scroll += avail
                    st.follow_end = st.scroll >= max_scroll
                elif ch == curses.KEY_PPAGE:
                    st.scroll -= avail
                    st.follow_end = False
                elif ch in (curses.KEY_HOME, ord("g")):
                    st.scroll, st.follow_end = 0, False
                elif ch in (curses.KEY_END, ord("G")):
                    st.follow_end = True
                elif ch == ord("r"):
                    self._slack_thread_load(st, token)
                    st.wrapped_w = -1
                elif ch == ord("o"):
                    open_urls([pr["slack_permalink"]])
                elif ch == ord("y"):
                    ok = _copy_to_clipboard(pr["slack_permalink"])
                    self.flash_msg = "Copied Slack link" if ok else "Copy failed"
                elif ch in (10, 13, curses.KEY_ENTER, ord("a"), ord("i")):
                    self._slack_thread_reply(st, token)
        finally:
            self._enable_mouse()
