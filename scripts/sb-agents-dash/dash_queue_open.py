# Part of scripts/sb-agents-dash.py: queue rows and editor, peek, thread view, opening a job.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashQueueOpenMixin:
    def _enter_job(self):
        """Enter/→: open the job in Claude, exactly like `claude agents`.

        Chain, group and section headers toggle expansion; job rows hand
        off to the sb-agents-attach supervisor (`claude attach` with
        left-arrow bounce-back to this dashboard). A parked row opens the
        job's transcript read-only (Ctrl-P resumes it); a fresh queued row
        launches now.
        """
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if is_pending_id(row["id"]):
            self.flash_msg = PENDING_ROW_MSG
            return
        if row.get("_pending"):
            self.flash_msg = "This step hasn't started yet — the chain will launch it"
            return
        if row["kind"] in (ROW_CHAIN_HEADER, ROW_JOBGROUP_HEADER, ROW_GROUP_HEADER,
                           ROW_QUEUE_HEADER):
            self._toggle_expand()
        elif row["kind"] in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
            self._open_in_claude(row)
        elif row["kind"] == ROW_JOB_PR:
            self._open_job_pr(row)
        elif row["kind"] == ROW_QUEUED and row.get("chain_header"):
            self._toggle_expand()  # a chain header, like any other
        elif row["kind"] == ROW_QUEUED and row.get("held"):
            self._peek_job()  # the transcript, read-only, as v does
        elif row["kind"] == ROW_QUEUED:
            self._action_launch_queued_now(row)

    def _queued_entry_cwd(self, qid):
        """The folder queue entry `qid` starts in, as launch_queued picks
        it: its own `cwd` when that still exists, else the dashboard's."""
        entry = next(
            (e for e in getattr(self, "queue", None) or []
             if e.get("id") == qid), {})
        cwd = entry.get("cwd") or ""
        return cwd if os.path.isdir(cwd) else os.getcwd()

    def _launch_queued_chain_now(self, row):
        """Start a queued chain now, where it stands in the queue: it stays
        that queue step while it runs, so what is queued behind it still
        waits for it. One that failed is started again and resumes after
        the steps that completed."""
        if row.get("chain_running"):
            self.flash_msg = "The chain is already running"
            return
        # The box does not cut its title: the detail goes on its lines.
        if row.get("chain_started"):
            question = "Start this chain again?"
            lines = [row["name"], "It resumes after the steps that completed."]
        else:
            question = "Start the queued chain now, without waiting?"
            lines = [row["name"]]
        if not self._confirm(question, lines):
            return
        if not self._ensure_trusted(
                self._queued_entry_cwd(row["qid"]), "Chain not started"):
            return
        outcome, detail = _helper.start_chain_entry(self.jobs_dir, row["qid"])
        self.selected.clear()
        self.reload()
        self._select_by_id(row["id"])
        if outcome == "error":
            self.flash_msg = f"Chain not started: {detail[:70]}"
        elif outcome == "gone":
            self.flash_msg = "Already started or removed"
        else:
            self.flash_msg = f"Chain started: {row['name']}"

    def _action_launch_queued_now(self, row):
        """Enter on a queued row: start it without waiting for its parent.
        Ctrl-P on a parked row resumes the parked job (same claim / launch /
        settle path: launch_queued continues the same session, by SIGCONT
        or by a wake, and never starts it again from its prompt). A wake
        can take a minute or two, so the row says so while it runs."""
        if row.get("chain_header"):
            self._launch_queued_chain_now(row)
            return
        held = bool(row.get("held"))
        # A parked Devin session is resumed, not started: off does not stop it.
        if not held and row.get("backend") == "devin" and devin_off():
            self.flash_msg = DEVIN_OFF_MSG
            return
        question = (
            "Resume this parked job now, ahead of the queue?" if held
            else "Launch the queued job now, without waiting?"
        )
        if not self._confirm(question, [row["name"]]):
            return
        qid = row["qid"]
        # A new Claude job only: a parked one already runs in its folder.
        if not held and row.get("backend") != "devin" and not self._ensure_trusted(
                self._queued_entry_cwd(qid), "Launch cancelled"):
            return
        if held:
            self._show_working(f"Resuming {row['name'][:60]}…")
        claimed = _helper.claim_queue_entry(self.jobs_dir, qid)
        if claimed is None:
            self.reload()
            self.flash_msg = "Already launched or removed"
            return
        try:
            jid, err = _helper.launch_queued(
                claimed, self.jobs_dir, self.sidecar_path
            )
        except Exception as exc:
            jid, err = "", f"launch error: {exc}"[:200]
        if err:
            _helper.enqueue(self.jobs_dir, {**claimed, "error": err})
            self.reload()
            self._select_by_id(row["id"])
            self.flash_msg = f"{'Resume' if held else 'Launch'} failed: {err[:70]}"
            return
        _helper.settle_queue_dependents(self.jobs_dir, qid, jid)
        self.selected.clear()
        self.reload(force_devin=True)
        if jid:
            self._select_by_id(jid)
        self.flash_msg = f"{'Resumed' if held else 'Launched'}: {row['name']}"

    def _remove_queues(self, headers, ask=True):
        """Drop every step of the queues under *headers* (they will not run)."""
        qids = [q for h in headers for q in h.get("qids", [])]
        if not qids:
            return 0
        items = [h["name"][:60] for h in headers]
        held = self._held_qids() & set(qids)
        if held:
            items.append(f"{len(held)} parked job(s) stay paused")
        if ask and not self._confirm(
            f"Delete {len(headers)} queue(s) with {len(qids)} step(s)? "
            "(they will not run)",
            items,
        ):
            return 0
        for qid in qids:
            _helper.remove_queue_entry(self.jobs_dir, qid)
        self.reload()
        self.flash_msg = f"Deleted {len(headers)} queue(s), {len(qids)} step(s)"
        return len(qids)

    def _action_clear_failed_queues(self):
        dead = [
            r for r in self.rows
            if r["kind"] == ROW_QUEUE_HEADER and r.get("qids")
            and r.get("queue_failed") == len(r["qids"])
        ]
        if not dead:
            self.flash_msg = "No fully failed queues"
            return
        self._remove_queues(dead)

    def _remove_queued(self, row):
        """x on a queued row: delete it. A parked row's job is deleted with
        its queue step (X takes a row out of the queue and keeps the job)."""
        if row.get("held"):
            self._delete_parked_job(row)
            return
        if row.get("chain_header"):
            self._remove_queued_chain(row)
            return
        if not self._confirm(
            "Delete the queued job? (it will not run)", [row["name"]]
        ):
            return
        _helper.remove_queue_entry(self.jobs_dir, row["qid"])
        self.reload()
        self._select_by_id(row["after_primary"])
        self.flash_msg = f"Deleted queued job: {row['name']}"

    def _remove_queued_chain(self, row):
        """x on a queued chain. One that is running keeps running: it only
        stops being a step of the queue, so what is queued behind it no
        longer waits for it."""
        lines = [row["name"]]
        if row.get("chain_running"):
            question = "Take this running chain out of the queue?"
            lines += ["It keeps running.",
                      "What is queued behind it stops waiting for it."]
            done = f"Taken out of the queue (still running): {row['name']}"
        elif row.get("chain_started"):
            question = "Take this failed chain out of the queue?"
            lines.append("What is queued behind it goes on.")
            done = f"Taken out of the queue: {row['name']}"
        else:
            question = "Remove the queued chain? (it will not run)"
            done = f"Removed queued chain: {row['name']}"
        if not self._confirm(question, lines):
            return
        _helper.remove_queue_entry(self.jobs_dir, row["qid"])
        self.reload()
        self._select_by_id(row["after_primary"])
        self.flash_msg = done

    def _view_queued_chain(self, row):
        """v / i on a queued chain: its chain file, read-only."""
        entry = self._queued_entry(row["qid"]) or {}
        path = entry.get("chain_path") or row.get("chain_path") or ""
        try:
            text = Path(path).read_text()
        except OSError as exc:
            text = f"(cannot read the chain file: {exc})"
        sections = [("Chain file", path), ("Contents", text)]
        if row.get("error"):
            sections.insert(0, ("Failed", row["error"]))
        sections.append((
            "Runs after", ", ".join(row["after"])
            + (" (job not found)" if row.get("orphan") else ""),
        ))
        self._show_text_modal(
            f" Queued chain — {row['name']}", sections, copy_text=path,
        )

    def _refuse_chain_edit(self, item):
        """True (and flash why) when `item` (a row, node or entry) is a
        queued chain: its name, prompt and model are its file's."""
        if item and (item.get("chain_header") or item.get("chain_path")):
            self.flash_msg = QUEUE_CHAIN_EDIT_MSG
            return True
        return False

    def _held_row_alive(self, row):
        """Whether a parked row's job has a live process. A queue-editor stub
        carries no job fields: the table's row for the same entry does."""
        if "alive" not in row:
            row = next((r for r in getattr(self, "rows", None) or []
                        if r.get("id") == row.get("id")), row)
        if row.get("backend") == "devin":
            return bool(row.get("pid"))
        return bool(row.get("alive"))

    def _show_working(self, msg):
        """Flash `msg` and draw it at once, before a call that blocks."""
        self.flash_msg = msg
        try:
            self.draw()
        except Exception:
            pass

    def _held_qids(self):
        """Ids of the queue entries that hold a live job."""
        return {
            e["id"] for e in (getattr(self, "queue", None) or [])
            if _helper.entry_is_held(e)
        }

    def _held_entry_for_job(self, jid):
        """The queue entry holding job `jid`, or None."""
        if not jid:
            return None
        return _helper.held_job_ids(getattr(self, "queue", None) or []).get(jid)

    def _refuse_held_edit(self, item):
        """True (and flash why) when `item` (a row, node or entry) is held:
        its prompt, name, backend and model belong to a running session."""
        if item and (item.get("held") or _helper.entry_is_held(item)):
            self.flash_msg = HELD_EDIT_MSG
            return True
        return False

    def _view_queued_prompt(self, row):
        sections = [
            ("Queued prompt", row["prompt"]),
            ("Runs after", ", ".join(row["after"])
             + (" (job not found)" if row.get("orphan") else "")),
        ]
        mtext = _queued_model_text(row)
        if mtext:
            sections.append(("Model", mtext))
        if row.get("mode"):
            sections.append(("Mode", row["mode"]))
        self._show_text_modal(f" Queued — {row['qid']}", sections)

    def _queued_after_label(self, ids):
        return ids[0][:8] if len(ids) == 1 else f"{len(ids)} jobs"

    def _queued_reload_to(self, rid):
        self.selected.clear()
        self.reload()
        self._select_by_id(rid)

    def _queued_row(self):
        row = self.rows[self.cursor] if self.rows else None
        if row and row.get("kind") == ROW_QUEUED:
            return row
        self.flash_msg = "Move to a queued row first"
        return None

    def _pause_queued_rows(self, rows):
        """p: pause every row when any is running, else resume them all.
        A parked row is paused like any other: parked means the queue
        resumes the job at its turn, paused means it will not until p
        again. Only the entry is flagged; the job stays frozen either way."""
        rows = [r for r in rows if not r.get("chain_running")]
        if not rows:
            self.flash_msg = QUEUE_CHAIN_RUNNING_MSG
            return
        pause = any(not r["paused"] for r in rows)
        n = _helper.set_queue_paused(self.jobs_dir, [r["qid"] for r in rows], pause)
        parked = sum(1 for r in rows if r.get("held"))
        keep = self.rows[self.cursor]["id"]
        self._queued_reload_to(keep)
        if not parked:
            self.flash_msg = f"{'Paused' if pause else 'Resumed'} {n}"
        elif pause:
            self.flash_msg = (
                f"Paused {n} — the queue will skip the parked "
                f"{'job' if parked == 1 else 'jobs'} until p again"
            )
        else:
            self.flash_msg = (
                f"Unpaused {n} — the queue resumes the parked "
                + ("job at its turn" if parked == 1 else "jobs at their turn")
            )

    @_undoable
    def _action_pin(self):
        queued = [
            r for r in self.rows
            if r["kind"] == ROW_QUEUED and r["id"] in self.selected
        ]
        if queued and len(queued) == len(self.selected):
            self._pause_queued_rows(queued)
            return
        if (not self.selected and self.rows
                and self.rows[self.cursor]["kind"] == ROW_QUEUED):
            self._pause_queued_rows([self.rows[self.cursor]])
            return
        self._action_pin_jobs()
        if queued:
            self.flash_msg += " (queued rows skipped — pause them separately)"

    def _queued_move(self, qid, delta):
        if _helper.move_queue_entry(self.jobs_dir, qid, delta):
            self.flash_msg = "Moved up" if delta < 0 else "Moved down"
            return True
        self.flash_msg = (
            "Already first in the queue" if delta < 0
            else "Already last in the queue"
        )
        return False

    def _action_rename_queue(self):
        row = self.rows[self.cursor] if self.rows else None
        if not row or row.get("kind") != ROW_QUEUE_HEADER:
            self.flash_msg = "Move to a queue header first"
            return
        parent_id = row["parent_id"]
        current = self.queue_names.get(parent_id, row.get("name", ""))
        new_name = self._input_prompt("Rename queue", initial=current)
        if not new_name or not new_name.strip():
            return
        self.queue_names[parent_id] = new_name.strip()
        try:
            _save_queue_names(self.queue_names)
        except OSError:
            pass
        self._rebuild_rows()
        self.flash_msg = f"Queue renamed → {new_name.strip()[:50]}"

    def _queued_rename(self, qid, current):
        if self._refuse_chain_edit(self._queued_entry(qid)):
            return False
        new_name = self._input_prompt("Rename queued job", initial=current)
        if not new_name or not new_name.strip():
            return False
        cat, name = split_category(new_name.strip())
        _helper.update_queue_entry(self.jobs_dir, qid, name=name, category=cat or "")
        self.flash_msg = f"Renamed → {new_name.strip()[:50]}"
        return True

    def _queued_edit_prompt(self, entry):
        if self._refuse_held_edit(entry) or self._refuse_chain_edit(entry):
            return False
        # Seed the Ctrl-O override from the entry so the edit keeps (or
        # changes) the model/effort, and a Claude job's mode, it was queued
        # with.
        self._job_backend = entry.get("backend") or "claude"
        self._job_model_override = entry.get("model") or ""
        self._job_effort_override = entry.get("effort") or ""
        claude = self._job_backend == "claude"
        self._job_mode_override = (entry.get("mode") or "") if claude else None
        self._job_editor_modes = claude
        self._job_editor_base = "Edit queued prompt"
        try:
            prompt = self._edit_text(
                self._job_editor_label(self._job_editor_base),
                multiline=True, required=True,
                confirm_cancel=True, complete_slash=True, allow_images=True,
                initial=entry["prompt"], hint=self.JOB_EDITOR_HINT,
            )
        finally:
            self._job_editor_modes = False
            self._job_editor_base = None
        mode = self._job_mode_override
        self._job_mode_override = None
        if prompt is None:
            return False
        cat, _ = split_category(name_from_prompt(prompt))
        final, _images = prompt_with_attachments(
            strip_category_prefix(prompt) if cat else prompt
        )
        fields = {
            "prompt": final,
            "model": self._job_model_override,
            "effort": self._job_effort_override,
        }
        if claude:
            fields["mode"] = mode
        if cat:
            fields["category"] = cat
        _helper.update_queue_entry(self.jobs_dir, entry["id"], **fields)
        self.flash_msg = "Updated queued prompt (name unchanged — Ctrl-R renames)"
        return True

    def _action_queued_model_effort(self):
        """Ctrl-O on a queued row: open the model / effort picker straight
        away (no prompt editor); Enter saves the pick on the queue entry."""
        row = self.rows[self.cursor] if self.rows else None
        if not row or row.get("kind") != ROW_QUEUED:
            return
        if self._refuse_chain_edit(row):
            return
        entry = self._queued_entry(row["qid"])
        if entry is None:
            return
        if _helper.entry_is_held(entry):
            self._parked_model_effort(row, entry)
            return
        self._job_backend = entry.get("backend") or "claude"
        self._job_model_override = entry.get("model") or ""
        self._job_effort_override = entry.get("effort") or ""
        if self._job_backend == "devin":
            m = self._action_pick_job_devin_model()
            e = ""
            if m is None:
                return
            _helper.update_queue_entry(self.jobs_dir, entry["id"], model=m, effort=e)
            tag = _queued_model_text({"model": m, "effort": e})
            self.flash_msg = "Queued job model → " + (tag or "default")
            self._queued_reload_to(row["id"])
            return
        # A Claude entry: the picker has its mode too
        self._job_mode_override = entry.get("mode") or ""
        try:
            m, e, mode = self._action_pick_job_model_effort(
                mode=self._job_mode_override)
            if m is None:
                return
            self._pick_job_launch_mode(mode)
            mode = self._job_mode_override
        finally:
            self._job_mode_override = None
        _helper.update_queue_entry(
            self.jobs_dir, entry["id"], model=m, effort=e, mode=mode)
        tag = _queued_model_text({"model": m, "effort": e})
        self.flash_msg = (
            "Queued job model → " + (tag or "default")
            + f", {job_mode_label(mode)} mode")
        self._queued_reload_to(row["id"])

    def _parked_model_effort(self, row, entry):
        """Ctrl-O on a parked row: pick the model and effort the job carries
        on with. Only the pick is saved, on the queue entry, and only where
        it differs from what the job has; the helper applies it when the
        job is resumed (resume_held_job). The first row of each list keeps
        the job's own, which clears a pick made earlier."""
        if entry.get("backend") == "devin":
            self.flash_msg = PARKED_DEVIN_MODEL_MSG
            return
        state = _helper._read_state_file(
            Path(self.jobs_dir) / entry["job_id"] / "state.json")
        if state is None:
            self.flash_msg = "Parked job not found"
            return
        own_model, own_effort = _helper.respawn_model_effort(
            state.get("respawnFlags"))
        self._job_backend = "claude"
        self._job_model_override = entry.get("model") or ""
        self._job_effort_override = entry.get("effort") or ""
        m, e = self._action_pick_job_model_effort(
            title=PARKED_MODEL_TITLE,
            keep=(f"keep {short_model(own_model)}" if own_model else PARKED_KEEP_OWN,
                  f"keep {own_effort}" if own_effort else PARKED_KEEP_OWN),
        )
        # The seed was for this picker only: the next new-job editor must
        # not start from a parked job's pick.
        self._job_model_override = self._job_effort_override = ""
        if m is None:
            return
        m = "" if m == own_model else m
        e = "" if e == own_effort else e
        _helper.update_queue_entry(self.jobs_dir, entry["id"], model=m, effort=e)
        tag = _queued_model_text({"model": m, "effort": e})
        self.flash_msg = (
            f"Parked job carries on with {tag} — its session restarts at its turn"
            if tag else "Parked job keeps its own model and effort"
        )
        self._queued_reload_to(row["id"])

    def _queued_toggle_backend(self, entry):
        if self._refuse_held_edit(entry):
            return False
        if self._refuse_chain_edit(entry):
            return False
        backend = "claude" if entry.get("backend") == "devin" else "devin"
        refusal = backend == "devin" and devin_refusal()
        if refusal:
            self.flash_msg = refusal
            return False
        # Model ids and effort levels differ per backend: drop the override.
        _helper.update_queue_entry(
            self.jobs_dir, entry["id"], backend=backend, model="", effort=""
        )
        self.flash_msg = f"Will run as a {backend} job (model reset to default)"
        return True

    def _action_queued_backend(self):
        row = self._queued_row()
        if self._refuse_held_edit(row):
            return
        entry = row and self._queued_entry(row["qid"])
        if entry and self._queued_toggle_backend(entry):
            self._queued_reload_to(row["id"])

    def _queued_entry(self, qid):
        return next(
            (e for e in _helper.read_queue(self.jobs_dir) if e["id"] == qid), None
        )

    def _queued_root_id(self, rid, queue=None):
        """The real job a queued id ultimately waits behind; a non-queued id
        comes back unchanged, a broken chain gives None."""
        if not rid.startswith(_helper.QUEUE_PREFIX):
            return rid
        by_id = {e["id"]: e for e in (self.queue if queue is None else queue)}
        entry = by_id.get(rid[len(_helper.QUEUE_PREFIX):])
        return _helper.queue_root_job(entry, by_id) if entry else None

    def _chain_root_id(self, row):
        """The real job a queued row ultimately waits behind."""
        return self._queued_root_id(row["id"], _helper.read_queue(self.jobs_dir))

    _QUEUE_EDITOR_FOOTER_BASE = " ↑/↓=move  </>=reorder  n/a=+Claude  "
    _QUEUE_EDITOR_FOOTER_DEVIN = "Ctrl-Alt-A=+Devin  "
    _QUEUE_EDITOR_FOOTER_TAIL = (
        "r=rename  e=prompt  b=backend  p=pause  x=delete  X=take out paused  "
        "Enter=launch / open parent  Esc=close"
    )

    @property
    def QUEUE_EDITOR_FOOTER(self):
        d = self._QUEUE_EDITOR_FOOTER_DEVIN if devin_available() else ""
        return self._QUEUE_EDITOR_FOOTER_BASE + d + self._QUEUE_EDITOR_FOOTER_TAIL

    def _action_queue_editor(self):
        """C: full-screen list of the job under the cursor and everything
        queued behind it, in run order, with every queue edit in place."""
        row = self.rows[self.cursor] if self.rows else None
        if not row or row.get("kind") not in JOB_ROW_KINDS + (ROW_QUEUED,):
            self.flash_msg = "Move to a job row first"
            return
        origin = row["id"]
        root = origin if row["kind"] != ROW_QUEUED else self._chain_root_id(row)
        if root is None:
            self.flash_msg = "Parent job not found"
            return
        root_row = next((r for r in self.rows if r["id"] == root), None)
        label = root_row["name"] if root_row else root[:8]
        state = root_row["state"] if root_row else ""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        sel_id, idx = origin, 0
        self._disable_mouse()
        try:
            while True:
                nodes = chain_tree_nodes(
                    root, label, state, _helper.read_queue(self.jobs_dir)
                )
                ids = [n["id"] for n in nodes]
                idx = ids.index(sel_id) if sel_id in ids else min(idx, len(nodes) - 1)
                sel_id = nodes[idx]["id"]
                node = nodes[idx]
                h, w = self.scr.getmaxyx()
                self.scr.erase()
                self._safe_addstr(0, 0, f" Queue — {fit_cells(label, 60)}", curses.A_BOLD)
                self._safe_addstr(1, 0, "─" * max(0, w - 1), curses.A_DIM)
                for i, n in enumerate(nodes[:max(0, h - 4)]):
                    text = chain_node_line(n)
                    attr = curses.A_REVERSE if i == idx else 0
                    self._safe_addstr(2 + i, 0, fit_cells(text, w - 1), attr)
                if self.flash_msg:
                    self._safe_addstr(h - 2, 0, fit_cells(self.flash_msg, w - 1), dim)
                self._safe_addstr(h - 1, 0, fit_cells(self.QUEUE_EDITOR_FOOTER, w - 1), dim)
                self.scr.refresh()
                ch = self._getch()
                if ch == -1:
                    continue
                if ch == 27:
                    seq = self._read_escape_seq()
                    if seq == "":
                        return
                    if self.decode_ctrl_alt_key(seq) == 1:
                        ch = KEY_QUEUE_DEVIN
                    else:
                        ch = self.decode_escape_key(seq) or ch
                self.flash_msg = ""
                if (nav := menu_nav(ch, idx, len(nodes), max(1, h - 4), vi=True)) is not None:
                    idx = nav
                    sel_id = nodes[idx]["id"]
                elif ch == ord("q"):
                    return
                elif ch in (ord("a"), ord("n"), KEY_QUEUE_DEVIN):
                    is_devin = ch == KEY_QUEUE_DEVIN and devin_available()
                    sel_id = self._queue_editor_add(node, is_devin) or sel_id
                elif node["kind"] == "root" and ch in (10, curses.KEY_ENTER):
                    # Enter on the parent job opens it (side panel when hosted).
                    self._open_in_claude(root_row or {"id": root})
                    return
                elif node["kind"] == "root":
                    self.flash_msg = "Select a queued step first"
                else:
                    sel_id = self._queue_editor_key(ch, node, sel_id)
        finally:
            self._enable_mouse()
            self.reload()
            exists = any(r["id"] == origin for r in self.rows)
            self._select_by_id(origin if exists else root)

    def _queue_editor_add(self, node, devin):
        """Queue a new step after `node`; returns its node id (or None)."""
        refusal = devin and devin_refusal()
        if refusal:
            self.flash_msg = refusal
            return None
        queue = _helper.read_queue(self.jobs_dir)
        before = {e["id"] for e in queue}
        self._edit_and_launch(
            "Queue after this step — prompt",
            backend="devin" if devin else "claude", after=[node["id"]],
            # The editor lists the queue as read just now, not as the Jobs
            # tab last read it.
            seen_tail=self._seen_queue_tail([node["id"]], queue),
        )
        added = [
            e for e in _helper.read_queue(self.jobs_dir) if e["id"] not in before
        ]
        return f"queued:{added[-1]['id']}" if added else None

    def _queue_editor_key(self, ch, node, sel_id):
        """One key on a queued node of the queue editor; returns the node id
        the cursor should stay on."""
        qid = node["qid"]
        entry = self._queued_entry(qid)
        if entry is None:
            return sel_id
        if node.get("held") and ch in (ord("r"), ord("e"), ord("i"), ord("b")):
            self.flash_msg = HELD_EDIT_MSG
            return sel_id
        if ch == ord("<"):
            self._queued_move(qid, -1)
        elif ch == ord(">"):
            self._queued_move(qid, 1)
        elif ch == ord("r"):
            self._queued_rename(qid, node["label"])
        elif ch in (ord("e"), ord("i")):
            self._queued_edit_prompt(entry)
        elif ch == ord("b"):
            self._queued_toggle_backend(entry)
        elif ch in (ord("p"), 16):  # p or Ctrl-P
            _helper.set_queue_paused(self.jobs_dir, [qid], not entry.get("paused"))
        elif ch == ord("x"):
            self._remove_queued(self._queued_stub(node))
        elif ch == ord("X"):
            self._unqueue_paused(self._queued_stub(node))
        elif ch in (10, curses.KEY_ENTER, ord("l")):
            self._action_launch_queued_now(self._queued_stub(node))
        return sel_id

    @staticmethod
    def _queued_stub(node):
        return {
            "qid": node["qid"], "id": node["id"], "name": node["label"],
            "after_primary": node["after"][0],
            "held": bool(node.get("held")), "job_id": node.get("job_id") or "",
            "chain_header": bool(node.get("chain_path")),
            "chain_started": bool(node.get("chain_started")),
            "chain_running": bool(node.get("chain_running")),
        }

    def _open_job_pr(self, row):
        if open_urls([row["url"]]):
            self.flash_msg = f"Opened {row['name']} in browser"
        else:
            self.flash_msg = f"Could not open {row['name']}"

    def _peek_job(self):
        """v: quick in-dash transcript peek (no Claude launch)."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if is_pending_id(row["id"]):
            intent = (row.get("intent") or "").strip()
            if intent:
                self._show_text_modal(
                    f" Original prompt — starting",
                    [("Original prompt", intent)],
                    copy_text=intent,
                )
            else:
                self.flash_msg = PENDING_ROW_MSG
            return
        if row.get("_pending"):
            self.flash_msg = "This step hasn't started yet — the chain will launch it"
            return
        if row["kind"] in (ROW_CHAIN_HEADER, ROW_JOBGROUP_HEADER, ROW_GROUP_HEADER):
            self._toggle_expand()
        elif row["kind"] in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
            self._view_thread(row)
        elif row["kind"] == ROW_QUEUED and row.get("held"):
            # A parked job is a real session: peek its transcript (read-only).
            self._view_thread(row)
        elif row["kind"] == ROW_QUEUED and row.get("chain_header"):
            self._view_queued_chain(row)
        elif row["kind"] == ROW_QUEUED:
            self._view_queued_prompt(row)
        elif row["kind"] == ROW_JOB_PR:
            self._action_pr_diff()

    def _view_thread(self, row):
        """
        In-process transcript viewer: ←/h/q/Esc back, i = interactive.
        Polls the transcript file (~1s) so working jobs stream in live;
        with the view pinned at the end, new turns appear as they land.
        """
        session_id = row.get("session_id", "")
        if row.get("backend") == "devin":
            find_transcript_fn, parse_fn = (
                find_devin_transcript, parse_devin_transcript
            )
        else:
            find_transcript_fn, parse_fn = find_transcript, parse_transcript
        path = find_transcript_fn(session_id)
        segments = parse_fn(path) if path else []
        stamp = _file_stamp(path)
        lines, wrapped_w = [], -1
        scroll, follow_end = 0, True
        ticks = 0

        while True:
            ticks += 1
            if ticks % 10 == 0:  # ~1s at the 100ms getch timeout
                new_path = path or find_transcript_fn(session_id)
                new_stamp = _file_stamp(new_path)
                if new_path != path or new_stamp != stamp:
                    path, stamp = new_path, new_stamp
                    segments = parse_fn(path) if path else []
                    wrapped_w = -1

            h, w = self.scr.getmaxyx()
            if w != wrapped_w:
                lines = wrap_transcript(segments, w)
                wrapped_w = w
            avail = max(1, h - 3)
            max_scroll = max(0, len(lines) - avail)
            if follow_end:
                scroll = max_scroll
            scroll = min(max(0, scroll), max_scroll)
            self._draw_thread(row, lines, scroll, h, w)

            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == -1:
                    continue
            if ch in (curses.KEY_LEFT, ord("h"), ord("q"), 27):
                return
            elif ch in (curses.KEY_DOWN, ord("j")):
                scroll += 1
                follow_end = scroll >= max_scroll
            elif ch in (curses.KEY_UP, ord("k")):
                scroll -= 1
                follow_end = False
            elif ch == curses.KEY_MOUSE:
                try:
                    _, _, _, _, bstate = curses.getmouse()
                except curses.error:
                    continue
                if bstate & curses.BUTTON4_PRESSED:
                    scroll -= 3
                    follow_end = False
                elif self._is_wheel_down(bstate):
                    scroll += 3
                    follow_end = scroll >= max_scroll
            elif ch == curses.KEY_SF:
                scroll += JUMP_ROWS
                follow_end = scroll >= max_scroll
            elif ch == curses.KEY_SR:
                scroll -= JUMP_ROWS
                follow_end = False
            elif ch == curses.KEY_NPAGE:
                scroll += avail
                follow_end = scroll >= max_scroll
            elif ch == curses.KEY_PPAGE:
                scroll -= avail
                follow_end = False
            elif ch in (curses.KEY_HOME, ord("g")):
                scroll, follow_end = 0, False
            elif ch in (curses.KEY_END, ord("G")):
                follow_end = True
            elif ch in (ord("i"), 10, curses.KEY_ENTER):
                self._open_in_claude(row)
                if self.handoff_exit or Dashboard._panel_showing(self, row.get("id")):
                    return
                path = path or find_transcript_fn(session_id)
                stamp = _file_stamp(path)
                segments = parse_fn(path) if path else []
                wrapped_w = -1

    def _draw_thread(self, row, lines, scroll, h, w):
        self.scr.erase()
        state = row.get("state", "?")
        title = f" {row['name'][:w - 20]}"
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        self._safe_addstr(
            0, min(w - 10, len(title) + 2), f"[{state}]",
            curses.color_pair(STATE_COLORS.get(state, C_DIM))
        )
        self._safe_addstr(1, 0, "─" * (w - 1), curses.A_DIM)

        style_attr = {
            "user_hdr": curses.color_pair(C_CYAN) | curses.A_BOLD,
            "asst_hdr": curses.color_pair(C_GREEN) | curses.A_BOLD,
            "tool": curses.color_pair(C_DIM) | curses.A_DIM,
            "body": 0,
        }
        avail = max(1, h - 3)
        if not lines:
            empty = [
                "(no conversation recorded yet)",
                "",
                "The session hasn't written any turns to its transcript.",
                "Working jobs stream in here as output lands (checked ~1s).",
                ("Parked in a queue: Ctrl-P on its row resumes it. ←/h/q to go back."
                 if row.get("held")
                 else "Press i to attach interactively, or ←/h/q to go back."),
            ]
            for i, text in enumerate(empty):
                self._safe_addstr(
                    3 + i, 2, text,
                    curses.color_pair(C_DIM) | curses.A_DIM
                )
        for i in range(avail):
            li = scroll + i
            if li >= len(lines):
                break
            text, style = lines[li]
            self._safe_addstr(2 + i, 0, text, style_attr.get(style, 0))

        foot = (
            " ←/h/q=back  j/k/wheel=scroll  PgUp/PgDn  g/G=top/end  "
            + ("parked: Ctrl-P on its row resumes it" if row.get("held")
               else "i/Enter=open claude")
        )
        self._safe_addstr(
            h - 1, 0, foot[:w],
            curses.color_pair(C_DIM) | curses.A_DIM
        )
        self.scr.refresh()

    def _open_in_claude(self, row, full=None):
        """Open the job with `claude attach` under the bounce supervisor.

        Inside the panel host it opens in the side panel instead (or full
        screen: `full` True, or None for the open_mode pref); on the job
        already open there it only moves the focus to the panel.

        The supervisor (scripts/sb-agents-attach.py) runs the real
        `claude attach <job>` thread view — identical to opening the job
        from `claude agents` — and intercepts the left-arrow navigation to
        Claude's built-in agents view, exiting instead. The bash wrapper
        loop then re-launches this dashboard, so ← lands the user back
        here. Any other exit (Ctrl+Z, Ctrl+D, /exit) returns here too.

        Devin rows run in tmux under the same supervisor: ← at an empty
        idle prompt quits Devin (Ctrl-D); mid-turn it detaches and Devin
        keeps running in tmux. Both return here. Ctrl-S in a Devin job
        stashes the prompt text (on an empty prompt it restores it); the
        supervisor emulates it, Devin has no such action.
        """
        jid = row.get("id", "")
        # A held job stays frozen until its queue reaches it: never resume or
        # attach it from here (also reached by `--open <id>` in the host).
        # Unbound call: test fakes borrow this method without the others.
        if row.get("held") or Dashboard._held_entry_for_job(self, jid):
            self.flash_msg = HELD_ROW_MSG
            return
        if row.get("paused") and row.get("pid"):
            self._resume_rows([row])
        self._keylog(f"open: id={jid!r} backend={row.get('backend')} resume_file={bool(self.resume_file)}")
        if not jid or jid.startswith(("chain:", "group:", "jobgroup:")):
            return
        stamp = getattr(self, "_stamp_opened", None)
        if stamp:
            stamp(jid)
        run_cwd = row.get("cwd", "")
        if not (run_cwd and os.path.isdir(run_cwd)):
            run_cwd = os.getcwd()

        if getattr(self, "panel_hosted", False):
            cmd = (
                devin_resume_cmd(jid, run_cwd) if row.get("backend") == "devin"
                else attach_handoff_cmd(jid, run_cwd)
            )
            if self._panel_open(cmd, jid, run_cwd,
                                self._panel_title_for(jid, row), full):
                return

        if row.get("backend") == "devin":
            self._handoff_or_run(devin_resume_cmd(jid, run_cwd), jid, panel=False)
            return

        if self.resume_file:
            write_handoff(self.resume_file, jid, run_cwd)
            self.handoff_exit = True
            return

        # Fallback when no resume file (e.g. standalone testing).
        self._run_foreground(attach_handoff_cmd(jid, run_cwd), jid)

    def _handoff_or_run(self, cmd, select_token, panel=True):
        """Run `cmd` via the wrapper's resume file, else in the foreground.
        Inside the panel host (and `panel`) it opens in the side panel."""
        if panel and getattr(self, "panel_hosted", False) and self._panel_open(
                cmd, select_token, os.getcwd(), "New Devin session"):
            return
        if self.resume_file:
            with open(self.resume_file, "w") as f:
                f.write(cmd + "\n")
                f.write(select_token + "\n")
            self.handoff_exit = True
            return
        self._run_foreground(cmd, select_token)

    @contextlib.contextmanager
    def _terminal_released(self):
        """Hand the tty to a foreground child, then restore curses state."""
        self._disable_mouse()
        Dashboard._disable_focus_reports(self)
        curses.def_prog_mode()
        curses.endwin()
        try:
            yield
        finally:
            curses.reset_prog_mode()
            self.scr.keypad(True)
            curses.curs_set(0)
            self.scr.timeout(100)
            self._enable_mouse()
            self._enable_bracketed_paste()
            Dashboard._enable_focus_reports(self)
            self._panel_dirty = True

    def _run_foreground(self, cmd, select_token):
        """Suspend curses, run a shell command, then reload and re-select."""
        with self._terminal_released():
            try:
                subprocess.run(cmd, shell=True)
            except (subprocess.SubprocessError, FileNotFoundError):
                pass
        self.reload(force_devin=True)
        self._select_by_id(select_token)
