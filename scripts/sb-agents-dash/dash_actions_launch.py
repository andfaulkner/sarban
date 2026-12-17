# Part of scripts/sb-agents-dash.py: action ids and menu, chain launcher, Devin launch, queue-after.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashActionsLaunchMixin:
    # ── Actions ────────────────────────────────────────────────────────

    def _get_action_ids(self):
        """Get job IDs for the current action scope."""
        return [i for i in self._action_scope_ids() if not is_pending_id(i)]

    def _action_scope_ids(self):
        if self.selected:
            return list(self.selected)
        if self.rows and self.rows[self.cursor].get("selectable"):
            row = self.rows[self.cursor]
            if row["kind"] in (ROW_JOB_PR, ROW_GROUP_HEADER):
                return []
            if row["kind"] == ROW_CHAIN_HEADER:
                return row.get("step_ids", [])
            if row["kind"] == ROW_JOBGROUP_HEADER:
                return row["member_ids"]
            if row["kind"] == ROW_QUEUE_HEADER:
                return [row["parent_id"]]
            return [row["id"]]
        return []

    def _queued_chain_step_ids(self):
        """The step job ids of the running queued chain under the cursor
        (nothing selected), else None: K and Ctrl-P act on its steps, as they do
        on a chain header."""
        if self.selected or not self.rows:
            return None
        row = self.rows[self.cursor]
        if not (row.get("chain_header") and row.get("chain_running")):
            return None
        return list(row.get("step_ids") or [])

    def _resolve_ids(self, ids):
        """Expand chain: IDs to their step IDs."""
        result = []
        for rid in ids:
            if rid.startswith("chain:"):
                for row in self.rows:
                    if (
                        row["kind"] == ROW_CHAIN_HEADER
                        and row["id"] == rid
                    ):
                        result.extend(row.get("step_ids", []))
                        break
            elif rid.startswith("jobgroup:"):
                for row in self.rows:
                    if (
                        row["kind"] == ROW_JOBGROUP_HEADER
                        and row["id"] == rid
                    ):
                        result.extend(row["member_ids"])
                        break
            elif rid.startswith("queuehdr:"):
                # a queue is pinned / marked through the job it hangs off
                result.append(rid[len("queuehdr:"):])
            elif rid.startswith("queued:"):
                # a parked job is pinned / marked through its real job id
                row = next((r for r in self.rows if r["id"] == rid), None)
                if row and row.get("held") and row.get("job_id"):
                    result.append(row["job_id"])
                else:
                    result.append(rid)
            else:
                result.append(rid)
        return [
            i for i in dict.fromkeys(result) if not is_pending_id(i)
        ]

    def _chain_ids_for_step(self, step_id):
        """If step_id belongs to a chain, return every step ID of that
        chain (across every loaded job, regardless of grouping or filter);
        otherwise return [step_id] unchanged."""
        for ids in self._chains_by_name().values():
            if step_id in ids:
                return ids
        return [step_id]

    def _get_action_ids_wholechain(self):
        """Like _resolve_ids(_get_action_ids()), but a single chain step
        (cursor or selected) always pulls in every step of its chain —
        chains can only be pinned/tiered/marked current as a whole, never
        one step at a time."""
        ids = [
            i for i in self._resolve_ids(self._get_action_ids())
            if not i.startswith("queued:")
        ]
        expanded = []
        for i in ids:
            expanded.extend(self._chain_ids_for_step(i))
        return list(dict.fromkeys(expanded))

    def _chain_label_for_ids(self, ids):
        """If ids exactly match one chain's steps, return that chain's
        step count (for a "chain (N steps)" flash message); else None."""
        idset = set(ids)
        for step_ids in self._chains_by_name().values():
            if set(step_ids) == idset:
                return len(step_ids)
        return None

    JOB_EDITOR_HINT = (
        "Enter=launch · Shift-Enter=newline · Ctrl-T=template · Ctrl-O=model/effort/mode · Ctrl-V=attach clipboard image · "
        "Ctrl-Y=copy prompt · ↑ (empty)=prior prompts · [CAT] prefix sets category · /skill autocompletes · "
        "Esc=cancel"
    )

    def _action_menu(self, modal=None):
        """
        .: command palette listing every action that applies to the row
        under the cursor (or the selection); Enter runs the chosen one.
        """
        row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
        if getattr(self, "tab", TAB_JOBS) == TAB_JIRA:
            card = self._jira_cursor_card()
            n_sel = len(self.selected)
            entries = jira_action_entries(card, n_sel)
            if n_sel:
                title = f"Actions — {n_sel} selected"
            elif card is not None:
                title = "Actions — " + card["key"]
            else:
                title = "Actions — Jira"
        elif getattr(self, "tab", TAB_JOBS) == TAB_DOCKER:
            targets = self._docker_targets()
            if not targets:
                self.flash_msg = "No container to act on"
                return
            entries = docker_action_entries(targets[0], len(targets))
            title = (
                f"Actions — {len(targets)} selected" if len(targets) > 1
                else "Actions — " + targets[0].name
            )
        elif getattr(self, "tab", TAB_JOBS) == TAB_PRS:
            targets = self._pr_targets()
            entries = pr_action_entries(row, targets)
            if not entries:
                self.flash_msg = "Select a PR first"
                return
            if len(targets) > 1:
                title = f"Actions — {len(targets)} PRs selected"
            elif targets:
                title = "Actions — " + self._pr_label(targets[0])
            else:
                title = "Actions — job " + str(row.get("name", ""))
        else:
            n_sel = len(self.selected)
            entries = job_action_entries(row, n_sel)
            if not entries:
                self.flash_msg = "Nothing to act on here"
                return
            if (getattr(self, "panel_hosted", False) and not n_sel and row
                    and row.get("kind") in JOB_ROW_KINDS):
                entries = with_panel_job_entries(
                    entries, self.open_mode, Dashboard._panel_row_is_open(self, row)
                )
            entries = entries + UNDO_MENU_ENTRIES + [job_scope_entry(self._all_projects())]
            if row is None:
                title = "Actions — Jobs"
            else:
                name = str(row.get("name", ""))
                kind = row.get("kind")
                if n_sel:
                    title = f"Actions — {n_sel} selected"
                elif kind == ROW_CHAIN_HEADER:
                    title = "Actions — ⛓ " + name
                elif kind == ROW_JOBGROUP_HEADER:
                    title = "Actions — group " + name
                elif kind == ROW_GROUP_HEADER:
                    title = "Actions — section " + name
                elif kind == ROW_JOB_PR:
                    title = "Actions — PR " + name
                else:
                    title = "Actions — " + name
        title = fit_cells(title, 60)
        lw = max(display_width(e[0]) for e in entries)

        def label(e):
            pad = " " * (lw - display_width(e[0]))
            return [
                (e[0] + pad, 0),
                (f"  {e[1]}", curses.color_pair(C_DIM) | curses.A_DIM),
            ]

        choice = self._fuzzy_pick(
            title, entries, label, lambda e: f"{e[0]} {e[1]}",
            footer=" Type to filter  ↑/↓=move  Tab=sort  Enter=run  Esc=cancel",
            rank=True, sort_modes=ACTION_MENU_SORTS,
            sort_mode=self.action_menu_sort, sorter=sort_action_entries,
            on_sort=self._set_action_menu_sort, modal=modal,
        )
        if choice is None:
            return
        getattr(self, choice[2])(*choice[3])

    def _set_action_menu_sort(self, sort_mode):
        self.action_menu_sort = sort_mode
        _save_action_menu_sort(sort_mode)

    def _action_new_job(self):
        """
        n / Ctrl-N: launch a new background Claude job without leaving the
        dashboard.
        One step: the prompt (required, multiline) - see _edit_and_launch.
        On a queued row the new job is queued after it instead.
        """
        if self._cursor_on_queued():
            self._action_queue_after()
            return
        self._edit_and_launch("New job — prompt")

    def _cursor_on_queued(self):
        row = self.rows[self.cursor] if self.rows else None
        return bool(row) and row.get("kind") == ROW_QUEUED

    def _action_run_chain(self):
        """Old name for H: opens the chain launcher."""
        self._action_chain_launcher()

    def _launch_chain_file(self, item):
        """Run chain file `item` (a list_chain_files / collect_chains dict)
        via scripts/claude-chain, detached, so its steps fold into one chain
        accordion in the Jobs tab on the next poll. Asks first, and again
        when a process for the file already runs. True when launched."""
        lines = [f"{item['steps']} steps, --stop-on-fail", item["rel"]]
        if item.get("last_run"):
            status = CHAIN_STATUS_TEXT.get(item.get("status"), item.get("status") or "")
            lines.append(f"Last run {item['last_run']} ({status})")
        if not self._confirm(f"Run chain: {item['title']}", lines):
            return False
        try:
            result = subprocess.run(
                ["pgrep", "-f", item["path"]],
                capture_output=True, timeout=5,
            )
            if result.returncode == 0:
                if not self._confirm(
                    "Chain already running",
                    [f"A process matching {item['rel']} is already running.",
                     "Launch another? This risks corrupted chain state."],
                ):
                    return False
        except (OSError, subprocess.TimeoutExpired):
            pass
        repo_root = _chains.project_root()
        if not self._ensure_trusted(repo_root, "Chain not started"):
            return False
        log_path = chain_launch_log(repo_root, item["path"])
        cmd = chain_launch_cmd(repo_root, item["path"])
        try:
            with open(log_path, "ab") as log_file:
                subprocess.Popen(
                    cmd, cwd=repo_root, stdin=subprocess.DEVNULL,
                    stdout=log_file, stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
        except OSError as exc:
            self.flash_msg = f"Chain launch failed: {exc}"
            return False
        rel_log = os.path.relpath(log_path, repo_root)
        self.flash_msg = f"Chain started: {item['title']} → {rel_log}"
        self.reload()
        return True

    # ── Chain launcher (H) ─────────────────────────────────────────────
    # One row per docs/prompts/*-prompt.md with its status and last run
    # (sb-agents-chains.py); a run chain expands to its latest run's jobs.

    CHAIN_LAUNCHER_COLS = 96
    CHAIN_LAUNCHER_REFRESH_SECS = 3.0

    def _chain_launcher_collect(self, repo_root):
        """collect_chains over every listed job (not the table's filter),
        with 'queued' status overlaid for chains that have a queue entry."""
        try:
            chains = _chains.collect_chains(repo_root, getattr(self, "jobs", None) or [])
        except Exception:
            return []
        queue = getattr(self, "queue", None) or []
        queued_paths = {
            e.get("chain_path") for e in queue
            if e.get("chain_path") and not _helper.chain_entry_started(e)
            and not e.get("error")
        }
        if queued_paths:
            for c in chains:
                if c["path"] in queued_paths and c.get("status") != "running":
                    c["status"] = "queued"
        return chains

    @staticmethod
    def _chain_launcher_key(row):
        job = row.get("job") or {}
        return (row["kind"], row["chain"]["path"], job.get("id", ""))

    @staticmethod
    def _chain_launcher_attr(key):
        if key == "dim":
            return curses.color_pair(C_DIM) | curses.A_DIM
        if key is None:
            return 0
        return curses.color_pair(STATE_COLORS.get(key, C_DEFAULT))

    @staticmethod
    def _chain_launcher_hint(row, typing):
        if typing:
            return " Type to filter  Enter=keep  Esc=clear"
        if row is None:
            lead = ""
        elif row["kind"] == ROW_CL_JOB:
            lead = "Enter=go to job  ←=collapse  r=run again  Q=queue  "
        elif row["kind"] == ROW_CL_NOTE:
            lead = "←=collapse  r=run again  Q=queue  "
        elif chain_can_expand(row["chain"]):
            lead = "Enter=expand  r=run again  Q=queue  "
        else:
            lead = "Enter=run  Q=queue  "
        return f" {lead}o=copy path  /=filter  Esc=close"

    def _chain_launcher_jump(self, jid):
        """Put the Jobs-tab cursor on job `jid`, unfolding what hides it."""
        if getattr(self, "tab", TAB_JOBS) != TAB_JOBS:
            self._switch_tab(TAB_JOBS)
        if self._reveal_job(jid):
            return
        if getattr(self, "search", ""):
            self.flash_msg = f"That job is hidden by the filter {self.search!r}"
        else:
            self.flash_msg = "That job isn't in this list (* shows every project)"

    def _draw_chain_launcher(self, chains, rows, expanded, cursor, scroll,
                             query, typing, msg):
        """Paint the launcher box and refresh once. Returns (scroll, avail)
        with the scroll moved to keep the cursor in view."""
        jobs_max = max((len(c.get("jobs") or ()) for c in chains), default=0)
        # Sized for every chain plus the longest job list, so expanding a
        # chain does not move the box.
        want = len(chains) + max(1, jobs_max) + 5
        ih, iw, put = self._menu_frame(
            rows=min(self.MENU_MAX_ROWS, want), cols=self.CHAIN_LAUNCHER_COLS,
        )
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        running = sum(1 for c in chains if c.get("status") == "running")
        count = f"{len(chains)} chain{'' if len(chains) == 1 else 's'}"
        if running:
            count += f", {running} running"
        put(0, 0, " Chain launcher", curses.A_BOLD)
        put(0, max(16, iw - display_width(count) - 1), count, dim)
        if typing or query:
            bar = f" / {query}" + ("_" if typing else "")
            put(1, 0, bar, curses.color_pair(C_GREEN))
            matches = sum(1 for r in rows if r["kind"] == ROW_CL_CHAIN)
            put(1, display_width(bar), f"  {matches} match(es)", dim)
        else:
            put(1, 0, "─" * iw, curses.A_DIM)
        avail = max(1, ih - 3)
        if cursor < scroll:
            scroll = cursor
        elif cursor >= scroll + avail:
            scroll = cursor - avail + 1
        scroll = max(0, min(scroll, max(0, len(rows) - avail)))
        for i, row in enumerate(rows[scroll:scroll + avail]):
            rev = curses.A_REVERSE if scroll + i == cursor else 0
            x = 0
            for text, key in chain_launcher_line(row, expanded, iw):
                put(2 + i, x, text, self._chain_launcher_attr(key) | rev)
                x += display_width(text)
        if not rows:
            put(2, 0, f" No chains match {query!r}" if query else " No chain files",
                curses.A_DIM)
        if msg:
            put(ih - 1, 0, f" {msg}", curses.color_pair(C_YELLOW))
        else:
            row = rows[cursor] if rows else None
            put(ih - 1, 0, self._chain_launcher_hint(row, typing), dim)
        self.scr.refresh()
        return scroll, avail

    def _action_chain_launcher(self):
        """H: the chain launcher. Lists every chain file with whether it has
        run (and when) or is running; a run chain expands to its latest
        run's jobs. Enter runs an unrun chain, expands a run one, or jumps
        to a job; r runs again; o copies the path; / filters; Esc closes.
        The list re-reads on the idle tick so "running" keeps up."""
        repo_root = _chains.project_root()
        chains = self._chain_launcher_collect(repo_root)
        if not chains:
            self.flash_msg = "No chain files under docs/prompts/"
            return
        collected_at = time.monotonic()
        expanded = set()
        query, typing, msg = "", False, ""
        cursor, scroll, avail = 0, 0, 1
        sel = None  # key of the cursor row, held across refreshes

        def recollect():
            nonlocal chains, collected_at
            chains = self._chain_launcher_collect(repo_root)
            collected_at = time.monotonic()

        def launch(chain):
            nonlocal msg
            if self._launch_chain_file(chain):
                expanded.add(chain["path"])
                recollect()
            msg = self.flash_msg

        while True:
            rows = chain_launcher_rows(chains, expanded, query)
            if sel is not None:
                keys = [self._chain_launcher_key(r) for r in rows]
                if sel in keys:
                    cursor = keys.index(sel)
                elif (ROW_CL_CHAIN, sel[1], "") in keys:
                    # The job left the latest run: fall back to its chain.
                    cursor = keys.index((ROW_CL_CHAIN, sel[1], ""))
            cursor = max(0, min(cursor, len(rows) - 1))
            row = rows[cursor] if rows else None
            sel = self._chain_launcher_key(row) if row else None
            scroll, avail = self._draw_chain_launcher(
                chains, rows, expanded, cursor, scroll, query, typing, msg,
            )

            ch = self._getch()
            if ch == -1:
                reloaded = False
                try:
                    reloaded = bool(self._maybe_auto_refresh())
                except Exception:
                    pass
                if (reloaded or time.monotonic() - collected_at
                        >= self.CHAIN_LAUNCHER_REFRESH_SECS):
                    recollect()
                continue
            msg = ""
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == _PASTE_SEQ:
                    pasted = (self._paste_buf or "").strip().splitlines()
                    self._paste_buf = None
                    if typing and pasted:
                        query, cursor, sel = query + pasted[0].strip(), 0, None
                    continue
                if seq == "":
                    if not typing:
                        return
                    typing, query = False, ""
                    continue
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    continue
                ch = decoded

            if ch == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, bst = self._menu_mouse()
                except curses.error:
                    continue
                sel, act = None, False
                if bst & curses.BUTTON4_PRESSED:
                    cursor = max(0, cursor - 3)
                elif self._is_wheel_down(bst):
                    cursor = min(len(rows) - 1, cursor + 3)
                elif bst & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
                            | curses.BUTTON1_DOUBLE_CLICKED):
                    box = getattr(self, "_modal_box", None)
                    if box and not (-1 <= mx <= box[3] - 2 and -1 <= my <= box[2] - 2):
                        return  # a click outside the box closes it
                    idx = scroll + my - 2
                    if 2 <= my < 2 + avail and 0 <= idx < len(rows):
                        cursor = idx
                        act = bool(bst & curses.BUTTON1_DOUBLE_CLICKED)
                if not act:
                    continue
                row, ch, typing = rows[cursor], 10, False  # act as Enter does

            if typing:
                if ch in (10, 13, curses.KEY_ENTER):
                    typing = False
                    continue
                if ch in (127, 8, curses.KEY_BACKSPACE):
                    query, cursor, sel = query[:-1], 0, None
                    continue
                if ch == 21:  # Ctrl-U
                    query, cursor, sel = "", 0, None
                    continue
                if 32 <= ch <= 126:
                    query, cursor, sel = query + chr(ch), 0, None
                    continue

            if ch in (curses.KEY_DOWN, ord("j")):
                cursor, sel = min(cursor + 1, len(rows) - 1), None
            elif ch in (curses.KEY_UP, ord("k")):
                cursor, sel = max(cursor - 1, 0), None
            elif ch in (4, curses.KEY_SF):
                cursor, sel = min(cursor + JUMP_ROWS, len(rows) - 1), None
            elif ch in (21, curses.KEY_SR):
                cursor, sel = max(cursor - JUMP_ROWS, 0), None
            elif ch == curses.KEY_NPAGE:
                cursor, sel = min(cursor + avail, len(rows) - 1), None
            elif ch == curses.KEY_PPAGE:
                cursor, sel = max(cursor - avail, 0), None
            elif ch == curses.KEY_HOME:
                cursor, sel = 0, None
            elif ch == curses.KEY_END:
                cursor, sel = max(0, len(rows) - 1), None
            elif ch == ord("q"):
                return
            elif ch == ord("/"):
                typing = True
            elif row is None:
                continue
            elif ch in (10, 13, curses.KEY_ENTER):
                chain = row["chain"]
                if row["kind"] == ROW_CL_JOB:
                    self._chain_launcher_jump(row["job"]["id"])
                    return
                if row["kind"] == ROW_CL_CHAIN:
                    if chain_can_expand(chain):
                        expanded ^= {chain["path"]}
                    else:
                        launch(chain)
            elif ch in (ord("e"), curses.KEY_RIGHT, curses.KEY_LEFT):
                chain = row["chain"]
                if not chain_can_expand(chain):
                    continue
                if ch == curses.KEY_LEFT or (
                        ch == ord("e") and chain["path"] in expanded):
                    expanded.discard(chain["path"])
                    sel = (ROW_CL_CHAIN, chain["path"], "")
                else:
                    expanded.add(chain["path"])
            elif ch == ord("r"):
                launch(row["chain"])
            elif ch == ord("Q"):
                if self._enqueue_chain(row["chain"]):
                    recollect()
                msg = self.flash_msg
            elif ch == ord("o"):
                path = row["chain"]["path"]
                copied = _copy_to_clipboard(path)
                self.flash_msg = msg = f"Copied: {path}" if copied else path

    def _action_new_devin(self):
        """N / Ctrl-Alt-N: start a new Devin CLI session (in tmux; opened at once only when open_new_jobs is on)."""
        refusal = devin_refusal()
        if refusal:
            self.flash_msg = refusal
            return
        if self._cursor_on_queued():
            self._action_queue_after("devin")
            return
        self._edit_and_launch("New Devin session — prompt", backend="devin")

    def _launch_devin(self, cat, prompt, group_id=None, model=""):
        """Start `devin -- <prompt>` in tmux: opened at once when
        open_new_jobs is on, else detached with the table following it.
        Refused while Devin is off: every Devin launch ends here."""
        if devin_off():
            self.flash_msg = DEVIN_OFF_MSG
            return
        prompt, _images = prompt_with_attachments(prompt)
        model = model or _get_devin_model()
        if getattr(self, "open_new_jobs", False):
            cmd = devin_launch_cmd(prompt, os.getcwd(), model=model)
            token = f"{DEVIN_LATEST}:{cat}" if cat else DEVIN_LATEST
            if group_id:
                token += f"@{group_id}"
            self._handoff_or_run(cmd, token)
            return
        before = {j["_id"] for j in self.jobs if j.get("backend") == "devin"}
        cmd = devin_launch_cmd(prompt, os.getcwd(), detached=True, model=model)
        h, w = self.scr.getmaxyx()
        try:
            proc = subprocess.run(
                cmd, shell=True, capture_output=True, text=True, timeout=30,
                env={**os.environ, "COLUMNS": str(w), "LINES": str(h)},
            )
            failed = proc.returncode != 0
            err = proc.stderr or proc.stdout or ""
        except (subprocess.SubprocessError, OSError) as exc:
            failed, err = True, str(exc)
        if failed:
            err_lines = _strip_ansi_text(err).strip().splitlines()
            detail = err_lines[0][:70] if err_lines else "unknown error"
            self.flash_msg = f"Devin launch failed: {detail}"
            return
        placeholder = pending_launch_job(
            "devin", cat, _helper.devin_title_from_prompt(prompt), prompt,
            os.getcwd(),
        )
        self.jobs.append(placeholder)
        if not hasattr(self, "_pending_launches"):
            self._pending_launches = []
        self._pending_launches.append({
            "job": placeholder, "before": before, "cat": cat or "",
            "gid": group_id or "", "deadline": time.monotonic() + 60,
            "next_poll": 0.0, "submitted": time.time(),
        })
        if any(g["id"] == group_id for g in self.groups):
            self._expand_group(group_id)
        self._rebuild_rows()
        self._select_by_id(placeholder["_id"])
        self.flash_msg = "Starting Devin session…"

    def _poll_devin_launch(self):
        """Idle tick: swap each launch's placeholder row for the Devin
        session it started once that shows up in sessions.db."""
        launches = getattr(self, "_pending_launches", None)
        if not launches:
            return
        now = time.monotonic()
        if all(now < launch["next_poll"] for launch in launches):
            return
        for launch in launches:
            launch["next_poll"] = now + DEVIN_LAUNCH_POLL_SECS
        archived = _helper.devin_archived_ids(self.sidecar)
        sessions = list_devin_sessions(os.getcwd())
        listed = {j["_id"] for j in self.jobs if not j.get("_pending")}
        signals = None
        taken = set(listed)
        landed = None
        expired = False
        for launch in list(launches):
            placeholder = launch["job"]
            session = self._next_launch_session(
                launch, sessions, archived, taken
            )
            if session is None:
                if now >= launch["deadline"]:
                    launches.remove(launch)
                    self._drop_job(placeholder["_id"])
                    expired = True
                continue
            sid = session["id"]
            taken.add(sid)
            joined = self._land_launch(launch, sid)
            if signals is None:
                signals = _helper.devin_session_signals()
            real = devin_session_to_job(
                session, pending=signals[0], ignored=signals[1]
            )
            if not real.get("intent") and placeholder.get("intent"):
                real["intent"] = placeholder["intent"]
            self._seed_activity(real)
            idx = next(
                (i for i, j in enumerate(self.jobs)
                 if j["_id"] == placeholder["_id"]), None,
            )
            if idx is None:
                self.jobs.append(real)
            else:
                self.jobs[idx] = real
            title = session.get("title") or session.get("name") or sid
            msg = f"Launched Devin session: {title}"
            if joined:
                msg += f" → {joined['name']!r}"
            landed = (sid, msg)
        if landed is None and not expired:
            return
        if landed:
            self._devin_cache = None
        self._rebuild_rows()
        if landed:
            sid, msg = landed
            self._start_mem_map()
            if getattr(self, "tab", TAB_JOBS) == TAB_JOBS:
                self._select_by_id(sid)
                self.flash_msg = msg
            else:
                self.flash_msg = f"{msg} — see Jobs tab (1)"
        else:
            self.flash_msg = (
                "Devin session started but is not listed yet — "
                "press r to refresh"
            )

    def _seed_activity(self, job):
        """Until the mem map lands, a fresh session's raw "open" state would
        hide its row in a collapsed state section and the cursor would miss it."""
        activity = getattr(self, "activity_map", None)
        if activity is None:
            return
        activity[job["_id"]] = {
            "alive": True, "pid": job.get("_pid"), "last_output": None,
            "bg_active": 0, "tool_shells": 0, "cpu_secs": None,
            "cpu_mono": time.monotonic(), "cpu_busy": False,
            "level": _helper.ACTIVITY_ACTIVE, "paused": False,
        }

    def _discard_pending_launch(self, rid):
        """Delete a launch placeholder stuck in "starting": forget the launch
        and drop its row. A session it started later shows up as a normal row."""
        launches = getattr(self, "_pending_launches", None) or []
        launches[:] = [l for l in launches if l["job"]["_id"] != rid]
        self._drop_job(rid)
        self.selected.discard(rid)
        self._rebuild_rows()
        self.flash_msg = "Removed the launch stuck in starting"

    def _drop_job(self, jid):
        self.jobs = [j for j in self.jobs if j["_id"] != jid]

    def _edit_and_launch(self, label, initial="", backend="claude",
                         name=None, link_pr_url=None, link_jira_key=None,
                         after=None, seen_tail=None):
        """
        Shared tail of new-job and duplicate: run the prompt editor (with
        image attachments enabled), then launch. The job name is the
        prompt's first text line (see name_from_prompt) unless `name` is
        given; an optional "[CAT] " prefix on that line sets the category
        and is dropped from the prompt sent to Claude. `link_pr_url` is
        recorded as a manual PR link on the new job, `link_jira_key` as a
        manual Jira link. Esc asks for
        confirmation before discarding. If an [image: …] marker points at
        a file that no longer exists, the editor reopens with the text
        intact and the missing path flashed so the marker can be fixed
        or removed. With `after` (a job or queued-row id) the prompt is
        queued to run once that job finishes instead of launching now.
        `seen_tail` is the last step of that job's queue as the caller
        showed it (_seen_queue_tail; worked out here from the dashboard's
        last read when not given): it is taken before the editor opens,
        because the queue may move on to another job while the prompt is
        typed.
        """
        if backend == "devin" and devin_off():
            self.flash_msg = DEVIN_OFF_MSG
            return
        if after and seen_tail is None:
            seen_tail = self._seen_queue_tail(after)
        group_id = self._group_id_at_cursor()
        pr_group_url = self._pr_group_url(group_id) if group_id else None
        if pr_group_url:
            link_pr_url = link_pr_url or pr_group_url
            group_id = None
        self._job_model_override = ""
        self._job_effort_override = ""
        self._job_mode_override = None
        self._job_backend = backend
        history = load_prompt_history()
        # Ctrl-O offers a Mode list only for a Claude job's prompt
        self._job_editor_modes = backend == "claude"
        self._job_editor_base = label
        try:
            prompt = self._edit_job_prompt(label, initial, history)
        finally:
            self._job_editor_modes = False
            self._job_editor_base = None
        if prompt is None:
            return
        record_prompt_history(prompt)
        job_model = getattr(self, "_job_model_override", "")
        job_effort = getattr(self, "_job_effort_override", "")
        job_mode = self._job_launch_mode()
        cat, derived = split_category(name_from_prompt(
            apply_template_name(prompt, load_prompt_templates())
        ))
        name = name or derived
        stripped_prompt = prompt
        if cat:
            stripped_prompt = strip_category_prefix(prompt)
        if after:
            final_prompt, images = prompt_with_attachments(stripped_prompt)
            self._enqueue_after(
                after, backend, cat, name, final_prompt, group_id, len(images),
                model=job_model, effort=job_effort, seen_tail=seen_tail or "",
                mode=job_mode,
            )
        elif backend == "devin":
            self._launch_devin(cat, stripped_prompt, group_id=group_id,
                               model=job_model)
        else:
            self._launch_job(cat, name, stripped_prompt, group_id=group_id,
                             link_pr_url=link_pr_url, link_jira_key=link_jira_key,
                             model=job_model, effort=job_effort, mode=job_mode)

    def _job_editor_label(self, base):
        """`base` and what the job in the prompt editor launches with:
        [model effort] when overridden and, for a Claude job, [<mode> mode]
        when it starts in one, or in Claude Code's own while M names one.
        Ctrl-O redraws the editor title with it (_job_editor_base)."""
        tag = ""
        mo = getattr(self, "_job_model_override", "")
        eo = getattr(self, "_job_effort_override", "")
        parts = [p for p in (model_display_name(mo) if mo else "", eo) if p]
        if parts:
            tag = f" [{' '.join(parts)}]"
        mode = self._job_launch_mode()
        m_mode = getattr(self, "job_mode", JOB_MODE_DEFAULT)
        if getattr(self, "_job_backend", "claude") == "claude" and (
                mode or mode != m_mode):
            tag += f" [{job_mode_label(mode)} mode]"
        return base + tag

    def _edit_job_prompt(self, label, initial, history):
        """The prompt editor of _edit_and_launch, reopened while an
        [image: …] marker names a missing file. None when cancelled."""
        while True:
            prompt = self._edit_text(
                self._job_editor_label(label), multiline=True, required=True,
                confirm_cancel=True, complete_slash=True, allow_images=True,
                initial=initial, hint=self.JOB_EDITOR_HINT, history=history,
                allow_templates=True,
            )
            if prompt is None:
                return None
            missing = [
                p for p in find_image_markers(prompt) if not os.path.isfile(p)
            ]
            if not missing:
                return prompt
            self.flash_msg = f"Image not found: {missing[0]}"
            initial = prompt

    def _action_queue_after(self, backend="claude"):
        """A: queue a Claude background job behind the row under the
        cursor. On a job it goes to the end of the job's queue, on a queued
        row right below that row (_helper.enqueue places it: a queue is
        always one straight line)."""
        picked = [
            r["id"] for r in self.rows
            if r["id"] in self.selected
            and r.get("kind") in JOB_ROW_KINDS + (ROW_QUEUED,)
        ]
        if picked:
            self._edit_and_launch(
                f"After {len(picked)} jobs — prompt" if len(picked) > 1
                else f'After "{fit_cells(self._row_name(picked[0]), 40)}" — prompt',
                backend=backend, after=picked,
            )
            return
        row = self.rows[self.cursor] if self.rows else None
        if not row or row.get("kind") not in JOB_ROW_KINDS + (ROW_QUEUED,):
            self.flash_msg = "Move to a job row first"
            return
        name = fit_cells(str(row.get("name", "")), 40)
        self._edit_and_launch(
            f'After "{name}" — prompt', backend=backend, after=[row["id"]]
        )

    def _row_name(self, rid):
        row = next((r for r in self.rows if r["id"] == rid), None)
        return str(row["name"]) if row else rid[:8]

    def _action_queue_after_devin(self):
        """Ctrl-Alt-A: like A, as a Devin session."""
        refusal = devin_refusal()
        if refusal:
            self.flash_msg = refusal
            return
        self._action_queue_after("devin")
