# Part of scripts/sb-agents-dash.py: review, fix, fix loop, copy, zombies.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashPrReviewZombieMixin:
    def _action_pr_open_all_review(self):
        prs = self.prs["review"]
        if not prs:
            self.flash_msg = "No PRs awaiting your review"
            return
        if not self._confirm(
            f"Open {len(prs)} PR(s) awaiting review in the browser?",
            [self._pr_label(p) for p in prs],
        ):
            return
        n = open_urls([p["url"] for p in prs])
        self.flash_msg = f"Opened {n} PR(s) in browser"

    def _action_pr_review(self):
        targets = self._pr_targets()
        if not targets and getattr(self, "tab", TAB_JOBS) == TAB_JOBS:
            targets = self._job_tab_pr_targets("Review")
            if targets is None:
                return
            if not targets:
                self.flash_msg = "No PR here — expand a job's PRs (e) or link one (L)"
                return
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        targets = [r for r in targets if not r.get("is_issue")]
        if not targets:
            self.flash_msg = "Issues can't be AI-reviewed — select a PR"
            return
        skill = review_skill_name(self._skills())
        if not self._confirm(
            f"Dispatch AI review via /{skill} for {len(targets)} PR(s)?",
            [self._pr_label(p) for p in targets],
        ):
            return
        launched = 0
        for pr in targets:
            self._launch_job(
                "REVIEW", review_job_name(pr), review_job_prompt(skill, pr),
                open_after=False,
            )
            if self.flash_msg.startswith("Launch failed"):
                return
            launched += 1
        self.selected.clear()
        self.flash_msg = f"Dispatched {launched} review job(s) via /{skill}" + (
            " — see Jobs tab (1)" if self.tab == TAB_PRS else ""
        )

    def _pr_fix_targets(self, verb):
        """PR rows a fix action applies to, or None once it has flashed why not."""
        targets = self._pr_targets()
        job = self._pr_job_at_cursor()
        if not targets and job:
            targets = [
                r for r in self.rows
                if r["kind"] == ROW_PR and r["url"] == job["pr_url"]
            ]
        if not targets and getattr(self, "tab", TAB_JOBS) == TAB_JOBS:
            targets = self._job_tab_pr_targets(verb)
            if targets is None:
                return None
            if not targets:
                self.flash_msg = "No PR here — expand a job's PRs (e) or link one (L)"
                return None
        if not targets:
            self.flash_msg = "Select a PR first"
            return None
        targets = [r for r in targets if not r.get("is_issue")]
        if not targets:
            self.flash_msg = "Issues have no checks to fix — select a PR"
            return None
        return targets

    def _action_pr_fix(self):
        """
        n (PRs tab): launch a job that fixes the PR (failing checks,
        review comments) and link it to the PR. One PR opens the prompt
        editor pre-filled with the fix skill so it can be tweaked; a
        selection confirms and launches one job per PR. On an expanded
        PR's job row the parent PR is the target.
        """
        targets = self._pr_fix_targets("Fix")
        if targets is None:
            return
        skill = fix_skill_name(self._skills())
        cat = fix_job_category(_helper.load_categories())
        if len(targets) == 1:
            pr = targets[0]
            short = self._pr_flash_label(pr["url"])
            prompt = fix_job_prompt(skill, pr)
            self._edit_and_launch(
                f"Fix {short} — prompt",
                initial=f"[{cat}] {prompt}" if cat else prompt,
                name=fix_job_name(pr), link_pr_url=pr["url"],
            )
            if self.flash_msg.startswith("Launched"):
                self.flash_msg = f"Launched fix job for {short}"
            return
        if not self._confirm(
            f"Launch a fix job via /{skill} for {len(targets)} PR(s)?",
            [self._pr_label(p) for p in targets],
        ):
            return
        launched = 0
        for pr in targets:
            self._launch_job(
                cat, fix_job_name(pr), fix_job_prompt(skill, pr),
                link_pr_url=pr["url"], open_after=False,
            )
            if self.flash_msg.startswith("Launch failed"):
                return
            launched += 1
        self.selected.clear()
        self.flash_msg = f"Launched {launched} fix job(s) via /{skill}" + (
            " — see Jobs tab (1)" if self.tab == TAB_PRS else ""
        )

    def _fix_loop_launch_one(self, pr, backend, cat, link_jira_key=None):
        short = self._pr_flash_label(pr["url"])
        prompt = loop_fix_job_prompt(pr)
        self._edit_and_launch(
            f"Fix {short} until clean — prompt",
            initial=f"[{cat}] {prompt}" if cat else prompt,
            backend=backend, name=loop_fix_job_name(pr),
            link_pr_url=pr["url"], link_jira_key=link_jira_key,
        )
        if self.flash_msg.startswith("Launched"):
            self.flash_msg = f"Launched fix-loop job for {short}"

    def _action_pr_fix_loop(self, devin=False):
        """
        U (PRs tab / PR rows in Jobs tab): launch /fix-pr-loop, which fixes
        the PR until checks are green and threads resolved, linked to the
        PR. U = Claude job when /fix-pr-loop is on Claude's skill path (the
        .claude/skills symlink), else Devin; the menu's "as Devin" entry
        forces a Devin session. One PR opens the prompt editor pre-filled; a selection confirms and
        launches one job per PR.
        """
        targets = self._pr_fix_targets("Fix-loop")
        if targets is None:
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
        if len(targets) == 1:
            self._fix_loop_launch_one(targets[0], backend, cat)
            return
        if not self._confirm(
            f"Launch a fix-until-clean job via /{LOOP_FIX_SKILL} ({backend}) "
            f"for {len(targets)} PR(s)?",
            [self._pr_label(p) for p in targets],
        ):
            return
        launched = 0
        for pr in targets:
            prompt = loop_fix_job_prompt(pr)
            if backend == "devin":
                self._launch_devin(cat, prompt)
            else:
                self._launch_job(
                    cat, loop_fix_job_name(pr), prompt,
                    link_pr_url=pr["url"], open_after=False,
                )
            if self.flash_msg.startswith(("Launch failed", "Devin launch failed")):
                return
            launched += 1
        self.selected.clear()
        self.flash_msg = f"Launched {launched} fix-loop job(s) via /{LOOP_FIX_SKILL}" + (
            " — see Jobs tab (1)" if self.tab == TAB_PRS else ""
        )

    def _action_pr_copy(self):
        targets = self._pr_targets()
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        if _copy_to_clipboard("\n".join(r["url"] for r in targets)):
            self.flash_msg = f"Copied {len(targets)} URL(s)"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _action_zombie(self):
        """
        z: enter the zombie sub-view - every idle/blocked/stuck/stale job (oldest
        output first) in the same table layout, with age and worker memory. It is
        fully navigable: up/down and Space select, K stops and x deletes the
        selected jobs, Enter/v open or peek. Esc, z or q return to the
        main list.
        """
        if not any(
            _helper.is_zombie(j, self.activity_map.get(j["_id"]))
            for j in self.jobs
        ):
            self.flash_msg = "No zombie jobs (idle / blocked / stuck / stale)"
            return

        saved_cursor, saved_scroll = self.cursor, self.scroll
        self.zombie_mode = True
        self._tab_focus = None
        self.selected.clear()
        self.cursor, self.scroll = 0, 0
        self._rebuild_rows()
        try:
            while True:
                if not self.rows:
                    self.flash_msg = "No zombie jobs left"
                    return
                self.draw()
                ch = self._getch()
                if ch == -1:
                    self._maybe_auto_refresh()
                    continue
                if self.flash_msg:
                    self.flash_msg = ""
                if not self._handle_zombie_key(ch):
                    return
                if self.handoff_exit:
                    return
        finally:
            self.zombie_mode = False
            self.selected.clear()
            self.cursor, self.scroll = saved_cursor, saved_scroll
            self._rebuild_rows()

    def _handle_zombie_key(self, ch):
        """Key handling for the zombie sub-view. False = leave the view."""
        nrows = len(self.rows)
        if ch == 27:
            ch = self._escape_key()
            if ch == -1:
                return True
        if ch in (ord("z"), ord("q"), 27):
            return False
        elif ch == curses.KEY_DOWN:
            self._move_cursor(1)
        elif ch == curses.KEY_UP:
            self._move_cursor(-1)
        elif ch in (4, curses.KEY_SF):  # Ctrl-D / Shift+↓
            self._jump_cursor(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):  # Ctrl-U / Shift+↑
            self._jump_cursor(-JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._move_cursor(self._page_step())
        elif ch == curses.KEY_PPAGE:
            self._move_cursor(-self._page_step())
        elif ch == curses.KEY_HOME:
            self.cursor = 0
            self._clamp_scroll()
        elif ch == curses.KEY_END:
            self.cursor = max(0, nrows - 1)
            self._clamp_scroll()
        elif ch == ord(" "):
            self._toggle_select()
        elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l")):
            self._enter_job()
        elif ch == ord("v"):
            self._peek_job()
        elif ch == ord("w"):
            self._action_toggle_full_name()
        elif ch == ord("K"):
            self._action_stop()
        elif ch == ord("W"):  # what a job waits on: the stuck dialog
            self._action_bg_command()
        elif ch == 16:  # Ctrl-P: pause / resume
            self._action_pause()
        elif ch == ord("x"):
            self._action_kill()
        elif ch == ord("r"):
            self._action_refresh()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._clamp_scroll()
        return True
