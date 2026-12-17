# Part of scripts/sb-agents-dash.py: PR diff modal.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashPrDiffMixin:
    _PR_DIFF_FOOTER_BASE = (
        " ←/q=back  ↑/↓=move  n/p=thread  ]/[=file  Enter/e=expand  E=all  "
        "a=reply  x=resolve  F=fix job  "
    )
    _PR_DIFF_FOOTER_DEVIN = "D=Devin  "
    _PR_DIFF_FOOTER_TAIL = "U=fix loop  r=refresh  o=browser  y=copy"

    @property
    def PR_DIFF_FOOTER(self):
        d = self._PR_DIFF_FOOTER_DEVIN if devin_available() else ""
        return self._PR_DIFF_FOOTER_BASE + d + self._PR_DIFF_FOOTER_TAIL
    PR_DIFF_FOOTER_APPROVE = "  A=approve"
    PR_DIFF_NO_ISSUE_MSG = "Issues have no diff to review"
    PR_DIFF_NO_THREAD_MSG = "No review thread here — n / p jump to one"

    def _pr_url_at_cursor(self):
        row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
        if row is None:
            return None, ""
        kind = row["kind"]
        if kind == ROW_PR:
            if row.get("is_issue"):
                return None, self.PR_DIFF_NO_ISSUE_MSG
            return row["url"], ""
        if kind in (ROW_PR_JOB, ROW_JOBGROUP_HEADER):
            return row.get("pr_url"), ""
        if kind == ROW_JOB_PR:
            return row["url"], ""
        return None, ""

    def _pr_url_to_review(self):
        """URL for d / A: the row's PR, else the single selected PR; flashes when none."""
        url, msg = self._pr_url_at_cursor()
        if url is None and msg:
            self.flash_msg = msg
            return None
        if url is None:
            targets = [t for t in self._pr_targets() if not t.get("is_issue")]
            url = targets[0]["url"] if len(targets) == 1 else None
        if url is None:
            self.flash_msg = "Select a PR first"
        return url

    def _action_pr_diff(self):
        """d / click ± / v on a job's PR row: diff + review threads modal."""
        url = self._pr_url_to_review()
        if url is not None:
            self._pr_diff_modal(url)

    def _action_pr_approve(self):
        """A (PRs tab): approve the PR under the cursor with an optional comment."""
        url = self._pr_url_to_review()
        if url is None:
            return
        data, err = fetch_pr_review(url)
        if err:
            self.flash_msg = "gh: " + err
            return
        block = pr_approval_block(data)
        if block:
            self.flash_msg = block
            return
        if self._approve_pr_flow(url):
            m = PR_URL_RE.search(url)
            self._fetch_prs()
            self.flash_msg = f"Approved {m.group(2)}#{m.group(3)} ✓"

    @staticmethod
    def _pr_diff_avail(h):
        return max(1, h - 3)

    def _pr_diff_anchor(self, st):
        threads = st.data.threads if st.data else ()
        st.anchors, st.unplaced = anchor_review_threads(st.diff_lines, threads)
        st.wrapped_w = -1

    def _pr_diff_rebuild(self, st, w):
        rows = pr_review_rows(
            st.diff_lines, st.anchors, st.unplaced, st.expanded, w - 1, time.time()
        )
        if st.diff_failed and not st.diff_lines:
            rows.insert(0, ReviewRow((("(diff unavailable)", "muted"),), None, False, None))
        elif not rows:
            rows.append(ReviewRow((("(no changes)", "muted"),), None, False, None))
        st.rows = rows
        st.wrapped_w = w
        header = self._pr_diff_header_row(st, st.reseat) if st.reseat else None
        st.reseat = None
        st.cursor = header if header is not None else min(max(0, st.cursor), len(rows) - 1)

    @staticmethod
    def _pr_diff_thread_at_cursor(st):
        """Thread of the cursor row, or the thread anchored right below a diff line."""
        rows = st.rows
        if not 0 <= st.cursor < len(rows):
            return None
        tid = rows[st.cursor].thread_id
        if tid is None and st.cursor + 1 < len(rows) and rows[st.cursor + 1].is_header:
            tid = rows[st.cursor + 1].thread_id
        return tid

    @staticmethod
    def _pr_diff_header_row(st, thread_id):
        return next(
            (i for i, r in enumerate(st.rows) if r.is_header and r.thread_id == thread_id),
            None,
        )

    def _pr_diff_reveal(self, st, row_idx, avail):
        if row_idx is None:
            return
        if row_idx < st.scroll:
            st.scroll = row_idx
        elif row_idx >= st.scroll + avail:
            st.scroll = row_idx - avail + 1

    def _pr_diff_load(self, st):
        diff, diff_err = fetch_pr_diff(st.url)
        data, review_err = fetch_pr_review(st.url)
        if not diff_err:
            st.diff_lines = parse_unified_diff(diff)
            st.diff_failed = False
        elif not st.diff_lines:
            st.diff_failed = True
        if not review_err:
            st.data = data
        if diff_err or review_err:
            self.flash_msg = "gh: " + (diff_err or review_err)
        self._pr_diff_anchor(st)

    def _pr_diff_thread(self, st, thread_id):
        return next(
            (t for t in (st.data.threads if st.data else ()) if t.id == thread_id), None
        )

    def _pr_diff_move(self, st, target):
        st.cursor = min(max(0, target), max(0, len(st.rows) - 1))

    def _pr_diff_step_thread(self, st, step):
        headers = [i for i, r in enumerate(st.rows) if r.is_header]
        if not headers:
            self.flash_msg = "No review threads"
            return
        targets = (
            [i for i in headers if i > st.cursor] if step > 0
            else [i for i in headers if i < st.cursor][::-1]
        )
        if targets:
            st.cursor = targets[0]
        else:
            self.flash_msg = "No more threads"

    def _pr_diff_step_file(self, st, step):
        files = [i for i, r in enumerate(st.rows) if r.file_idx == i]
        targets = (
            [i for i in files if i > st.cursor] if step > 0
            else [i for i in files if i < st.cursor][::-1]
        )
        if targets:
            st.cursor = targets[0]

    def _pr_diff_toggle(self, st, thread_id, avail):
        st.expanded ^= {thread_id}
        st.reseat = thread_id
        self._pr_diff_rebuild(st, st.wrapped_w)
        header = st.cursor
        if thread_id in st.expanded:
            last = header
            while last + 1 < len(st.rows) and st.rows[last + 1].thread_id == thread_id:
                last += 1
            self._pr_diff_reveal(st, last, avail)
        self._pr_diff_reveal(st, header, avail)

    def _pr_diff_toggle_all(self, st):
        ids = {r.thread_id for r in st.rows if r.is_header}
        st.expanded = set(ids) if ids - st.expanded else set()
        st.reseat = st.rows[st.cursor].thread_id if st.rows else None
        self._pr_diff_rebuild(st, st.wrapped_w)

    def _draw_pr_diff(self, st, h, w, flush=True):
        self.scr.erase()
        if h < 8 or w < 40:
            self._safe_addstr(0, 0, fit_cells("Terminal too small", max(0, w - 1)))
            if flush:
                self.scr.refresh()
            return
        data = st.data
        title = f" {PR_DIFF_GLYPH} {st.repo}#{st.number}"
        if data:
            title += f" — {data.title}"
        title = fit_cells(title, w - 1)
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        if data:
            used = display_width(title)
            open_threads = sum(1 for t in data.threads if not t.resolved)
            meta = (
                f"  {data.author} · {data.head_ref} → {data.base_ref} · "
                f"{'Draft' if data.is_draft else data.state.capitalize()} · "
                f"+{data.additions} −{data.deletions} · {data.changed_files} files · "
                f"{len(data.threads)} threads ({open_threads} open)"
            )
            if data.my_review == "APPROVED":
                meta += " · ✓ you approved"
            elif data.approvers:
                meta += f" · {len(data.approvers)} approval{'s' if len(data.approvers) != 1 else ''}"
            if data.review_decision == "CHANGES_REQUESTED":
                meta += " · changes requested"
            self._safe_addstr(0, used, fit_cells(meta, max(0, w - used - 1)), curses.A_DIM)
        if self.flash_msg:
            self._safe_addstr(
                1, 0, fit_cells(f" {self.flash_msg}", w - 1),
                curses.color_pair(C_YELLOW) | curses.A_BOLD,
            )
        else:
            self._safe_addstr(1, 0, "─" * (w - 1), curses.A_DIM)
        avail = self._pr_diff_avail(h)
        if st.loading:
            self._safe_addstr(2, 0, "Loading PR diff…", curses.A_DIM)
        styles = self._review_tone_styles()
        for i in range(avail):
            if st.scroll + i >= len(st.rows):
                break
            row = st.rows[st.scroll + i]
            is_current = st.scroll + i == st.cursor
            base = curses.A_REVERSE if is_current else 0
            if is_current:
                self._safe_addstr(2 + i, 0, " " * (w - 1), base)
            self._jira_draw_segments(2 + i, 0, row.segments, base, w - 1, styles)
            if row.is_header:
                button = "[-]" if row.thread_id in st.expanded else "[+]"
                self._safe_addstr(2 + i, w - 3, button, base | curses.color_pair(C_CYAN))
        footer = self.PR_DIFF_FOOTER
        if data and not pr_approval_block(data):
            footer += self.PR_DIFF_FOOTER_APPROVE
        self._safe_addstr(
            h - 1, 0, fit_cells(footer, w - 1),
            curses.color_pair(C_DIM) | curses.A_DIM,
        )
        if flush:
            self.scr.refresh()

    def _pr_diff_dispatch(self, st, backend="claude"):
        """F / D: launch a Claude job / Devin session that addresses the thread under the cursor."""
        tid = self._pr_diff_thread_at_cursor(st)
        thread = self._pr_diff_thread(st, tid) if tid else None
        if thread is None:
            self.flash_msg = self.PR_DIFF_NO_THREAD_MSG
            return
        refusal = backend == "devin" and devin_refusal()
        if refusal:
            self.flash_msg = refusal
            return
        cat = fix_job_category(_helper.load_categories())
        prompt = thread_job_prompt(st.url, st.data, thread)
        where = _review_location(thread)
        short = self._pr_flash_label(st.url)
        noun = "Devin session" if backend == "devin" else "job"
        self._editor_backdrop = lambda flush=False: self._draw_pr_diff(
            st, *self.scr.getmaxyx(), flush=flush
        )
        try:
            self._edit_and_launch(
                f"Address {short} {where} — {noun} prompt",
                initial=f"[{cat}] {prompt}" if cat else prompt,
                backend=backend, name=thread_job_name(st.repo, st.number, thread),
                link_pr_url=st.url,
            )
        finally:
            self._editor_backdrop = None
        if self.flash_msg.startswith("Launched"):
            self.flash_msg = f"Launched {noun} for {short} {where}" + (
                " — see Jobs tab (1)" if getattr(self, "tab", TAB_JOBS) == TAB_PRS else ""
            )

    def _pr_diff_fix_loop(self, st):
        """U: launch /fix-pr-loop for the whole PR (not the thread under the cursor)."""
        backend = loop_fix_backend(self._skills())
        refusal = backend == "devin" and devin_refusal("devin CLI not found — /fix-pr-loop runs as a Devin session")
        if refusal:
            self.flash_msg = refusal
            return
        if backend == "devin" and not loop_fix_devin_skill_installed():
            self.flash_msg = LOOP_FIX_MISSING_MSG
            return
        cat = fix_job_category(_helper.load_categories())
        pr = {
            "repo_short": st.repo, "number": st.number,
            "title": getattr(st.data, "title", "") or "", "url": st.url,
        }
        prompt = loop_fix_job_prompt(pr)
        short = self._pr_flash_label(st.url)
        self._editor_backdrop = lambda flush=False: self._draw_pr_diff(
            st, *self.scr.getmaxyx(), flush=flush
        )
        try:
            self._edit_and_launch(
                f"Fix {short} until clean — prompt",
                initial=f"[{cat}] {prompt}" if cat else prompt,
                backend=backend, name=loop_fix_job_name(pr), link_pr_url=st.url,
            )
        finally:
            self._editor_backdrop = None
        if self.flash_msg.startswith("Launched"):
            self.flash_msg = f"Launched fix-loop job for {short}" + (
                " — see Jobs tab (1)" if getattr(self, "tab", TAB_JOBS) == TAB_PRS else ""
            )

    def _pr_diff_reply(self, st):
        tid = self._pr_diff_thread_at_cursor(st)
        thread = self._pr_diff_thread(st, tid) if tid else None
        if thread is None:
            self.flash_msg = self.PR_DIFF_NO_THREAD_MSG
            return
        if not thread.comments:
            self.flash_msg = "Thread has no comments to reply to"
            return
        first = thread.comments[0]
        initial = ""
        self._editor_backdrop = lambda flush=False: self._draw_pr_diff(
            st, *self.scr.getmaxyx(), flush=flush
        )
        try:
            while True:
                text = self._edit_text(
                    f"Reply to {first.author} on {_review_location(thread)}",
                    multiline=True, required=True, confirm_cancel=True,
                    allow_images=False, complete_slash=False,
                    hint="Enter=post · Shift-Enter=newline · Esc=discard",
                    cancel_title="Discard this reply?", initial=initial,
                )
                if text is None:
                    return
                comment, err = post_pr_review_reply(
                    st.owner, st.repo, st.number, first.id, text
                )
                if err:
                    self.flash_msg = "gh: " + err
                    initial = text
                    continue
                st.data = st.data._replace(threads=tuple(
                    t._replace(comments=t.comments + (comment,)) if t.id == tid else t
                    for t in st.data.threads
                ))
                st.expanded.add(tid)
                st.reseat = tid
                self._pr_diff_anchor(st)
                self.flash_msg = "Reply posted"
                return
        finally:
            self._editor_backdrop = None

    def _approve_pr_flow(self, url, backdrop=None):
        """Comment editor then `gh pr review --approve`; True once approved."""
        m = PR_URL_RE.search(url)
        label = f"Approve {m.group(2)}#{m.group(3)} — optional comment"
        initial = ""
        self._editor_backdrop = backdrop
        try:
            while True:
                text = self._edit_text(
                    label, multiline=True, allow_empty=True, confirm_cancel=False,
                    allow_images=False, complete_slash=False,
                    hint="Enter=approve · Shift-Enter=newline · Esc=cancel",
                    initial=initial,
                )
                if text is None:
                    return False
                err = approve_pr(url, text)
                if not err:
                    return True
                self.flash_msg = "gh: " + err
                initial = text
        finally:
            self._editor_backdrop = None

    def _pr_diff_approve(self, st):
        data = st.data
        if data is None:
            self.flash_msg = "PR details unavailable — r to retry"
            return
        block = pr_approval_block(data)
        if block:
            self.flash_msg = block
            return
        backdrop = lambda flush=False: self._draw_pr_diff(  # noqa: E731
            st, *self.scr.getmaxyx(), flush=flush
        )
        if not self._approve_pr_flow(st.url, backdrop):
            return
        approvers = data.approvers
        if data.viewer_login and data.viewer_login not in approvers:
            approvers = (*approvers, data.viewer_login)
        st.data = data._replace(
            my_review="APPROVED", approvers=approvers,
            review_decision=(
                "APPROVED" if data.review_decision in ("", "REVIEW_REQUIRED")
                else data.review_decision
            ),
        )
        self.flash_msg = "Approved ✓"

    def _pr_diff_resolve(self, st):
        tid = self._pr_diff_thread_at_cursor(st)
        thread = self._pr_diff_thread(st, tid) if tid else None
        if thread is None:
            self.flash_msg = self.PR_DIFF_NO_THREAD_MSG
            return
        err = resolve_pr_review_thread(tid, not thread.resolved)
        if err:
            self.flash_msg = "gh: " + err
            return
        st.data = st.data._replace(threads=tuple(
            t._replace(resolved=not t.resolved) if t.id == tid else t
            for t in st.data.threads
        ))
        self._pr_diff_anchor(st)
        self.flash_msg = "Thread reopened" if thread.resolved else "Thread resolved"

    def _pr_diff_mouse(self, st, avail):
        try:
            _, _, my, _, bstate = curses.getmouse()
        except curses.error:
            return
        wheel = -3 if bstate & curses.BUTTON4_PRESSED else 3 if self._is_wheel_down(bstate) else 0
        if wheel:
            max_scroll = max(0, len(st.rows) - avail)
            st.scroll = min(max(0, st.scroll + wheel), max_scroll)
            st.cursor = min(max(st.cursor, st.scroll), st.scroll + avail - 1)
            self._pr_diff_move(st, st.cursor)
        elif bstate & (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        ):
            ri = st.scroll + my - 2
            if my < 2 or my - 2 >= avail or ri >= len(st.rows):
                return
            st.cursor = ri
            if st.rows[ri].is_header:
                self._pr_diff_toggle(st, st.rows[ri].thread_id, avail)

    def _pr_diff_key(self, st, ch, avail):
        last = len(st.rows) - 1
        if ch in (curses.KEY_DOWN, ord("j")):
            self._pr_diff_move(st, st.cursor + 1)
        elif ch in (curses.KEY_UP, ord("k")):
            self._pr_diff_move(st, st.cursor - 1)
        elif ch in (curses.KEY_SF, 4):
            self._pr_diff_move(st, st.cursor + JUMP_ROWS)
        elif ch in (curses.KEY_SR, 21):
            self._pr_diff_move(st, st.cursor - JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._pr_diff_move(st, st.cursor + avail)
        elif ch == curses.KEY_PPAGE:
            self._pr_diff_move(st, st.cursor - avail)
        elif ch in (curses.KEY_HOME, ord("g")):
            self._pr_diff_move(st, 0)
        elif ch in (curses.KEY_END, ord("G")):
            self._pr_diff_move(st, last)
        elif ch == ord("n"):
            self._pr_diff_step_thread(st, 1)
        elif ch == ord("p"):
            self._pr_diff_step_thread(st, -1)
        elif ch == ord("]"):
            self._pr_diff_step_file(st, 1)
        elif ch == ord("["):
            self._pr_diff_step_file(st, -1)
        elif ch in (ord("e"), 10, 13, curses.KEY_ENTER, ord(" ")):
            tid = self._pr_diff_thread_at_cursor(st)
            if tid is None:
                self.flash_msg = self.PR_DIFF_NO_THREAD_MSG
            else:
                self._pr_diff_toggle(st, tid, avail)
        elif ch == ord("E"):
            self._pr_diff_toggle_all(st)
        elif ch in (ord("a"), ord("i")):
            self._pr_diff_reply(st)
        elif ch == ord("x"):
            self._pr_diff_resolve(st)
        elif ch == ord("F"):
            self._pr_diff_dispatch(st)
        elif ch == ord("D"):
            if devin_available():
                self._pr_diff_dispatch(st, backend="devin")
        elif ch == ord("U"):
            self._pr_diff_fix_loop(st)
        elif ch == ord("A"):
            self._pr_diff_approve(st)
        elif ch == ord("r"):
            st.reseat = st.rows[st.cursor].thread_id if st.rows else None
            self._pr_diff_load(st)
        elif ch == ord("o"):
            open_urls([st.url])
        elif ch == ord("y"):
            ok = _copy_to_clipboard(st.url)
            self.flash_msg = "Copied PR URL" if ok else "Copy failed"

    def _pr_diff_modal(self, url):
        m = PR_URL_RE.search(url)
        st = SimpleNamespace(
            url=url, owner=m.group(1), repo=m.group(2), number=int(m.group(3)),
            diff_lines=[], data=None, anchors={}, unplaced=[], expanded=set(),
            rows=[], wrapped_w=-1, scroll=0, cursor=0, reseat=None,
            loading=True, diff_failed=False,
        )
        self._draw_pr_diff(st, *self.scr.getmaxyx())
        st.loading = False
        self._pr_diff_load(st)
        while True:
            h, w = self.scr.getmaxyx()
            if w != st.wrapped_w:
                self._pr_diff_rebuild(st, w)
            avail = self._pr_diff_avail(h)
            self._pr_diff_reveal(st, st.cursor, avail)
            st.scroll = min(max(0, st.scroll), max(0, len(st.rows) - avail))
            self._draw_pr_diff(st, h, w)
            ch = self._getch()
            if ch in (-1, curses.KEY_RESIZE):
                continue
            if ch == curses.KEY_MOUSE:
                self._pr_diff_mouse(st, avail)
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == -1:
                    continue
            if ch in (curses.KEY_LEFT, ord("h"), ord("q"), 27):
                return
            self.flash_msg = ""
            self._pr_diff_key(st, ch, avail)
