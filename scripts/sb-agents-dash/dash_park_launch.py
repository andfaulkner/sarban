# Part of scripts/sb-agents-dash.py: park in a queue, duplicate, _launch_job, current / active, copy.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashParkLaunchMixin:
    # ── Q: park one job or many at the end of a queue ────────────────────
    # Plans: docs/todos/todo-agents-queue-move-job.md (the first build) and
    # docs/todos/todo-agents-queue-park.md (step 3: many jobs, any live job
    # as the target, no modal, _helper.park_job does the pause and the write).

    # ── Q on a chain: park the running step ────────────────────────────
    # When the cursor is on a chain header or chain step (and no selection
    # is active), Q finds the chain's currently running step and parks it.
    # The chain runner blocks on that step, so the whole chain pauses;
    # when the queue resumes the step it finishes and the chain continues.

    def _step_is_parkable(self, row):
        """Whether a step row is parkable by the same criteria as a regular
        job (alive with a pid, or stopped/stale/paused)."""
        if row.get("backend") == "devin":
            return bool(row.get("pid"))
        if row.get("alive") and row.get("pid"):
            return True
        state = row.get("state", "")
        if state in ("stopped", _helper.STATE_STALE, _helper.STATE_PAUSED):
            return True
        if row.get("raw_state") == "stopped":
            return True
        return False

    def _chain_parkable_step(self):
        """When the cursor is on a chain header or chain step (no selection),
        return the row of the step to park (the first non-terminal parkable
        step), or None."""
        if not self.rows or self.selected:
            return None
        row = self.rows[self.cursor]
        kind = row.get("kind")
        if kind == ROW_CHAIN_HEADER:
            step_ids = row.get("step_ids") or []
        elif kind == ROW_CHAIN_STEP:
            step_ids = self._chain_ids_for_step(row["id"])
        else:
            return None
        if not step_ids:
            return None
        for sid in step_ids:
            step_row = next(
                (r for r in self.rows
                 if r["id"] == sid and r.get("kind") in JOB_ROW_KINDS),
                None,
            )
            if step_row is None:
                continue
            if self._step_is_parkable(step_row):
                return step_row
        return None

    def _chain_name_for_step(self, step_id):
        """The chain name that owns step_id, or ""."""
        for cname, ids in self._chains_by_name().items():
            if step_id in ids:
                return cname
        return ""

    def _park_chain_step(self, step_row):
        """Park a chain's running step in a queue (the chain pauses until
        the queue reaches it)."""
        ids = [step_row["id"]]
        targets = self._move_targets(set(ids))
        if not targets:
            self.flash_msg = "No queue or running job to move it behind"
            return
        chain_name = self._chain_name_for_step(step_row["id"])
        title = (f"Park chain {fit_cells(chain_name, 40)} in a queue"
                 if chain_name
                 else "Park chain step in a queue")
        target = self._fuzzy_pick(
            title, targets, self._park_target_line,
            lambda t: f"{t['name']} {t['root_name']}",
            footer=" Type to filter  Enter=park here (the running step is paused)  Esc=cancel",
        )
        if target is None:
            return
        root = target["root"]
        group_id = next(
            (g["id"] for g in (getattr(self, "groups", None) or [])
             if root in g.get("jobs", [])),
            "",
        )
        try:
            entry, error = _helper.park_job(
                self.jobs_dir, step_row["id"], root,
                sidecar_path=self.sidecar_path, group_id=group_id,
                backend=step_row.get("backend") or "claude",
                name=self._bare_job_name(step_row),
                category=step_row.get("category") or "",
                prompt=self._move_prompt_for_row(step_row),
                cwd=step_row.get("cwd") or os.getcwd(),
                seen_tail=target.get("tail") or "",
            )
        except OSError as exc:
            entry, error = None, f"could not write queue.json: {exc}"
        if entry is None:
            self.flash_msg = f"Not parked: {error}"
            return
        collapsed = getattr(self, "collapsed_queues", None)
        if collapsed is not None and root in collapsed:
            collapsed.discard(root)
            self._persist_collapsed_queues()
        self.selected.clear()
        if self.search:
            self.search = ""
        self.reload(force_devin=True)
        self._select_by_id(f"queued:{entry['id']}")
        where = (f"queue {target['name']}" if not target.get("new")
                 else f"a new queue after {target['root_name']}")
        step_name = fit_cells(str(step_row.get("name") or step_row["id"][:8]), 30)
        if chain_name:
            self.flash_msg = f"Parked chain in {where} (running step: {step_name})"
        else:
            self.flash_msg = f"Parked chain step in {where}"

    def _park_refusal(self, row):
        """Why Q can't park this row ("" when it can)."""
        kind = row.get("kind")
        if kind == ROW_QUEUED:
            return ("Already in a queue — X takes it out first" if row.get("held")
                    else "Queued job is not running yet")
        if kind in (ROW_CHAIN_STEP, ROW_CHAIN_HEADER):
            return "A chain step can't be moved to a queue"
        if kind not in (ROW_JOB, ROW_JOBGROUP_MEMBER) or is_pending_id(row["id"]):
            return MOVE_NOT_LIVE_MSG
        if _helper.match_chain(str(row.get("name") or "")):
            return "A chain step can't be moved to a queue"
        if row.get("backend") == "devin":
            return "" if row.get("pid") else MOVE_NOT_LIVE_MSG
        if row.get("alive") and row.get("pid"):
            return ""
        if row.get("state") in (
            "stopped", _helper.STATE_STALE, _helper.STATE_PAUSED,
        ) or row.get("raw_state") == "stopped":
            return ""
        return MOVE_NOT_LIVE_MSG

    def _move_to_queue_rows(self):
        """The rows Q parks, in screen order -> (rows, skipped). The
        selection when there is one (rows that can't be parked are skipped
        and counted), else the cursor row. Empty rows: flash_msg says why."""
        if not self.rows:
            self.flash_msg = MOVE_NOT_LIVE_MSG
            return [], 0
        if self.selected:
            picked, seen = [], set()
            for r in self.rows:
                if r["id"] in self.selected and r["id"] not in seen:
                    seen.add(r["id"])
                    picked.append(r)
            if not picked:
                self.flash_msg = MOVE_NOT_LIVE_MSG
                return [], 0
        else:
            picked = [self.rows[self.cursor]]
        reasons = [(r, self._park_refusal(r)) for r in picked]
        rows = [r for r, why in reasons if not why]
        if not rows:
            self.flash_msg = reasons[0][1]
            return [], 0
        return rows, len(picked) - len(rows)

    def _job_label(self, jid):
        """A job's shown name: its row, else its raw record, else the id."""
        row = next((r for r in self.rows if r["id"] == jid), None)
        if row:
            return str(row.get("name") or jid[:8])
        job = next((j for j in self.jobs if j.get("_id") == jid), None)
        return str((job or {}).get("name") or jid[:8])

    def _job_live(self, job, row=None):
        """Whether a job has a live process: its row when it is on screen,
        else the activity map (Claude) or its pid (Devin)."""
        if row is not None:
            return bool(row.get("alive") or (
                row.get("backend") == "devin" and row.get("pid")
            ))
        activity = (getattr(self, "activity_map", None) or {}).get(job["_id"]) or {}
        if job.get("backend") == "devin":
            return bool(job.get("_pid") or activity.get("pid"))
        return bool(activity.get("alive"))

    def _move_targets(self, job_ids):
        """Where Q can park the jobs in job_ids, in picker order: every
        queue in scope ({root, name, root_name, steps, tail, new: False};
        not a queue whose root is one of the jobs or is unknown or parked),
        then every other live job in scope with no queue behind it ({...,
        tail: "", new: True}; not a job being moved, a parked job or a chain
        step). Live jobs come in screen order, then the ones the screen
        doesn't show. `tail` is the queue's last step as read here
        (`queued:<id>`): park_job gets it as seen_tail, so the job still
        goes to the end of that queue when the watcher has moved it on to
        another job by the time a target is picked. A queue whose first
        step is launching right now is still listed under the job that step
        waited behind (queue_root_job with the gone records)."""
        if isinstance(job_ids, str):
            job_ids = {job_ids}
        moving = set(job_ids)
        full = getattr(self, "queue", None) or []
        by_id = {e["id"]: e for e in full}
        known = {j["_id"] for j in self.jobs}
        held = _helper.held_job_ids(full)
        gone = _helper.read_queue_gone(self.jobs_dir)
        by_root = OrderedDict()
        for e in self._scoped_queue():
            root = _helper.queue_root_job(e, by_id, gone)
            if not root or root in moving or root not in known or root in held:
                continue
            by_root.setdefault(root, []).append(e)
        names = getattr(self, "queue_names", None) or {}
        targets = []
        for root, entries in by_root.items():
            # The header's name: the queue's own name, else its first step's.
            first = next(
                (e for e in entries if (_helper.entry_parents(e) or [""])[0] == root),
                entries[0],
            )
            # The whole queue as listed, also while its first step launches
            # (nothing waits behind `root` itself then).
            line = _helper.queue_listed_with(full, entries[0])
            targets.append({
                "root": root,
                "name": names.get(root) or first.get("name") or "Queue",
                "root_name": self._job_label(root),
                "steps": len(entries),
                "tail": f"{_helper.QUEUE_PREFIX}{line[-1]['id']}" if line else "",
                "new": False,
            })

        has_queue = {_helper.queue_root_job(e, by_id, gone) for e in full}
        rows_by_id = {}
        for r in self.rows:
            if r.get("kind") in (ROW_JOB, ROW_JOBGROUP_MEMBER):
                rows_by_id.setdefault(r["id"], r)
        on_screen = {jid: i for i, jid in enumerate(rows_by_id)}
        sidecar = getattr(self, "sidecar", None) or {}
        live = []
        for job in self._scoped_jobs():
            jid = job["_id"]
            if (jid in moving or jid in held or jid in has_queue
                    or is_pending_id(jid)):
                continue
            row = rows_by_id.get(jid)
            if not self._job_live(job, row):
                continue
            shown = (row or {}).get("name") or _helper.display_name(
                job, sidecar.get(jid) or {}) or ""
            if _helper.match_chain(str(shown)):
                continue
            live.append(job)
        live.sort(key=lambda j: on_screen.get(j["_id"], len(on_screen)))
        for job in live:
            label = self._job_label(job["_id"])
            targets.append({
                "root": job["_id"], "name": label, "root_name": label,
                "steps": 0, "tail": "", "new": True,
            })
        return targets

    def _move_prompt_for_row(self, row):
        """What the parked entry stores as its prompt (never empty)."""
        try:
            prompt = self._original_prompt_for_row(row)
        except (OSError, ValueError):
            prompt = ""
        return prompt or row.get("intent") or self._bare_job_name(row) or row["id"]

    @staticmethod
    def _bare_job_name(row):
        """The job's name without the [CAT] prefix the queued row adds back."""
        name = str(row.get("name") or "")
        cat = row.get("category") or ""
        prefix = f"[{cat}]"
        if cat and name.startswith(prefix):
            name = name[len(prefix):].lstrip()
        return name

    # Cells of a picker line the box shows: 76 wide, 74 inside, 1 indent.
    PARK_LINE_CELLS = 73

    @classmethod
    def _park_target_line(cls, t):
        if t.get("new"):
            return f"after {fit_cells(t['root_name'], 50)}  (starts a queue)"
        # The head job's name and the step count always show; the queue's
        # name gets the cells that are left (a queue with no name of its own
        # shows its first step's, which is often long).
        root = fit_cells(t["root_name"], 30)
        tail = f"  —  after {root}  ({t['steps']} step{'' if t['steps'] == 1 else 's'})"
        room = cls.PARK_LINE_CELLS - display_width(tail)
        return fit_cells(t["name"], max(8, min(40, room))) + tail

    def _action_move_to_queue(self):
        """Q: park the cursor's job, or every selected job, at the end of a
        queue, or behind a live job that has none (that starts a queue). The
        picker is the only question: _helper.park_job pauses a running job,
        writes the entry and undoes the pause if the write fails. The jobs
        go in screen order, each to the tail, so the queue keeps that order.
        A job's own queued steps come along and its old queue goes away.
        On a chain header or chain step (no selection): parks the running
        step, which pauses the whole chain until the queue reaches it."""
        if not self.selected and self.rows:
            kind = self.rows[self.cursor].get("kind")
            if self.rows[self.cursor].get("queue_chain"):
                self.flash_msg = "This chain is already a queue step"
                return
            if kind in (ROW_CHAIN_HEADER, ROW_CHAIN_STEP):
                step = self._chain_parkable_step()
                if step is None:
                    self.flash_msg = "No running step to park"
                    return
                self._park_chain_step(step)
                return
        rows, skipped = self._move_to_queue_rows()
        if not rows:
            return
        ids = [r["id"] for r in rows]
        targets = self._move_targets(set(ids))
        if not targets:
            self.flash_msg = "No queue or running job to move it behind"
            return
        name = self._job_label(ids[0])
        title = (f"Park {fit_cells(name, 40)} at the end of a queue" if len(rows) == 1
                 else f"Park {len(rows)} jobs at the end of a queue")
        target = self._fuzzy_pick(
            title, targets, self._park_target_line,
            lambda t: f"{t['name']} {t['root_name']}",
            # Fits the picker box (74 cells inside): the plan's footer text,
            # plus "Type to filter" the other pickers start with.
            footer=" Type to filter  Enter=park here (a running job is paused)  Esc=cancel",
        )
        if target is None:
            return

        root = target["root"]
        group_id = next(
            (g["id"] for g in (getattr(self, "groups", None) or [])
             if root in g.get("jobs", [])),
            "",
        )
        full = getattr(self, "queue", None) or []
        by_id = {e["id"]: e for e in full}
        steps_of = {}
        for e in full:
            r = _helper.queue_root_job(e, by_id)
            steps_of[r] = steps_of.get(r, 0) + 1
        parked, errors, brought = [], [], 0
        for row in rows:
            job_id = row["id"]
            try:
                entry, error = _helper.park_job(
                    self.jobs_dir, job_id, root,
                    sidecar_path=self.sidecar_path, group_id=group_id,
                    backend=row.get("backend") or "claude",
                    name=self._bare_job_name(row),
                    category=row.get("category") or "",
                    prompt=self._move_prompt_for_row(row),
                    cwd=row.get("cwd") or os.getcwd(),
                    seen_tail=target.get("tail") or "",
                )
            except OSError as exc:
                entry, error = None, f"could not write queue.json: {exc}"
            if entry is None:
                errors.append(error or "unknown error")
                continue
            parked.append((job_id, entry, self._job_label(job_id)))
            brought += steps_of.get(job_id, 0)

        # Each moved job's old queue is merged in: forget its name and
        # collapse state, and open the target queue so the parked rows show.
        moved = [p[0] for p in parked]
        names = getattr(self, "queue_names", None)
        if names is not None and moved:
            dropped = [names.pop(jid) for jid in moved if jid in names]
            if dropped:
                try:
                    _save_queue_names(names)
                except OSError:
                    pass
        collapsed = getattr(self, "collapsed_queues", None)
        if collapsed is not None and moved:
            gone = collapsed & (set(moved) | {root})
            if gone:
                collapsed -= gone
                self._persist_collapsed_queues()

        self.selected.clear()
        if self.search:
            self.search = ""
        # reload() starts the queue watcher (ensure_queue_watcher).
        self.reload(force_devin=True)
        if not parked:
            self.flash_msg = f"Not moved: {errors[0]}"
        else:
            self._select_by_id(f"queued:{parked[0][1]['id']}")
            where = (f"queue {target['name']}" if not target.get("new")
                     else f"a new queue after {target['root_name']}")
            if len(parked) == 1:
                msg = f"Parked in {where}: {parked[0][2]}"
            else:
                msg = f"Parked {len(parked)} jobs in {where}"
            if brought:
                msg += f" (+{brought} queued step{'' if brought == 1 else 's'})"
            if errors:
                msg += f" — {len(errors)} not moved: {errors[0]}"
            self.flash_msg = msg
        if skipped:
            self.flash_msg += f" ({skipped} skipped: can't be parked)"

    def _enqueue_chain(self, chain):
        """Queue chain file `chain` (a collect_chains dict) at the end of a
        queue, or behind a live job that has none: the same target picker as
        Q (park). The entry records what the file says now (its category
        and step names) and shows in the queue as a chain header; see
        "Chains as queue steps" in the helper for how it runs."""
        targets = self._move_targets(set())
        if not targets:
            self.flash_msg = "No queue or running job to queue it after"
            return False
        title = f"Queue chain: {fit_cells(chain['title'], 40)}"
        target = self._fuzzy_pick(
            title, targets, self._park_target_line,
            lambda t: f"{t['name']} {t['root_name']}",
            footer=" Type to filter  Enter=queue here  Esc=cancel",
        )
        if target is None:
            return False
        # The queue's last step as the picker read it: enqueue follows it
        # if it has launched or been taken out since.
        tail = target.get("tail") or target["root"]
        repo_root = _chains.project_root()
        if not self._ensure_trusted(repo_root, "Not queued"):
            return False
        entry = _helper.new_queue_entry(
            tail, "chain", "", chain["title"], "",
            repo_root, chain_path=chain["path"],
            chain_category=chain.get("category") or "",
            chain_steps=chain.get("step_names") or [],
            chain_step_metadata=chain.get("step_metadata") or [],
        )
        try:
            entry = _helper.enqueue(self.jobs_dir, entry)
        except OSError as exc:
            self.flash_msg = f"Could not write queue.json: {exc}"
            return False
        self.selected.clear()
        if self.search:
            self.search = ""
        self.reload()
        self._select_by_id(f"queued:{entry['id']}")
        where = (f"queue {target['name']}" if not target.get("new")
                 else f"a new queue after {target['root_name']}")
        self.flash_msg = f"Queued chain in {where}: {chain['title']}"
        return True

    def _seen_queue_tail(self, after, queue=None):
        """The last step of the queue behind the job `after` names first,
        as `queue` lists it (default: the dashboard's last read), as a
        `queued:<id>` ref. "" when nothing is queued behind that job or
        `after` starts with a queued row. Taken before the prompt editor
        opens and given to _helper.enqueue with the entry, so the step
        still goes to the end of that queue when the watcher has moved it
        on to another job by the time the prompt is typed."""
        first = (after or [""])[0]
        if not first or first.startswith(_helper.QUEUE_PREFIX):
            return ""
        if queue is None:
            queue = getattr(self, "queue", None) or []
        tail = _helper.queue_tail_ref(queue, first)
        return tail if tail != first else ""

    def _enqueue_after(self, after, backend, cat, name, prompt, group_id,
                       n_images=0, model="", effort="", seen_tail="",
                       mode=None):
        # Asked now: when its turn comes nobody may be there to answer.
        if backend == "claude" and not self._ensure_trusted(
                os.getcwd(), "Not queued"):
            return
        entry = _helper.new_queue_entry(
            after, backend, cat, name, prompt, os.getcwd(), group_id or ""
        )
        if model:
            entry["model"] = model
        if effort:
            entry["effort"] = effort
        # The mode set now (Ctrl-O's pick, else M) is the one it starts in,
        # whatever M says by the time its turn comes.
        if mode is None:
            mode = getattr(self, "job_mode", JOB_MODE_DEFAULT)
        mode_args = (
            _helper.permission_mode_args(mode) if backend == "claude" else []
        )
        if mode_args:
            entry["mode"] = mode_args[1]
        try:
            # The stored entry: a parent that launched or was removed while
            # the prompt was being typed has been swapped for what it became,
            # and a job's queue that moved on is followed (seen_tail).
            entry = _helper.enqueue(self.jobs_dir, entry, seen_tail=seen_tail)
        except OSError as exc:
            self.flash_msg = f"Could not write queue.json: {exc}"
            return
        self.selected.clear()
        if self.search:
            self.search = ""
        self.reload()
        self._select_by_id(f"queued:{entry['id']}")
        parents = entry["after"]
        parent_short = (
            fit_cells(self._row_name(parents[0]), 30) if len(parents) == 1
            else f"{len(parents)} jobs"
        )
        full_name = f"[{cat}] {name}" if cat else name
        self.flash_msg = f"Queued after {parent_short}: {full_name}"
        if mode_args:
            self.flash_msg += f" ({job_mode_label(mode_args[1])} mode)"
        if n_images:
            self.flash_msg += f" (+{n_images} image{'s' if n_images > 1 else ''})"

    def _original_prompt_for_row(self, row):
        """
        Best-effort recovery of the prompt a job was launched with, from
        its session transcript's first user message. Returns "" if the
        job has no session or transcript, or the transcript has no user
        message to recover.
        """
        session_id = row.get("session_id", "")
        if row.get("backend") == "devin":
            path = find_devin_transcript(session_id)
            parse_fn = parse_devin_transcript
        else:
            path = find_transcript(session_id)
            parse_fn = parse_transcript
        if not path:
            return ""
        for kind, text in parse_fn(path):
            if kind == "user":
                return text
        return ""

    def _action_duplicate(self):
        """
        d: duplicate the job under the cursor - opens the new-job editor
        pre-populated with its original prompt (recovered from the
        session transcript) so it can be tweaked before relaunching.
        Falls back to the job name when the prompt can't be recovered.
        """
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row.get("chain_header"):
            self.flash_msg = "Queue the chain again from the chain launcher (H, then Q)"
            return
        if row.get("kind") == ROW_QUEUED:
            self._edit_and_launch(
                "Duplicate queued job — prompt", initial=row["prompt"],
                backend=row["backend"],
            )
            return
        if row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
            return

        initial = (
            row.get("intent")
            or self._original_prompt_for_row(row)
            or given_name(row)
        )
        if row.get("backend") == "devin":
            self._edit_and_launch(
                "Duplicate Devin session — prompt", initial=initial,
                backend="devin",
            )
            return
        self._edit_and_launch("Duplicate job — prompt", initial=initial)

    def _ensure_trusted(self, cwd, cancelled="Cancelled"):
        """True when Claude Code trusts `cwd`. `claude --bg` starts nothing
        in a folder it does not trust, so when it does not, Claude Code is
        opened there on the dashboard's terminal and asks its own trust
        question; it closes once that is answered (_helper.ask_trust).
        False, with `cancelled` and the reason as the flash, when the folder
        is still not trusted after that."""
        if _helper.dir_trusted(cwd):
            return True
        with self._terminal_released():
            print(f"\nClaude Code does not trust this folder yet:\n  {cwd}\n"
                  "It opens here to ask you; it closes once you have "
                  "answered.\n", flush=True)
            err = _helper.ask_trust(cwd)
        with contextlib.suppress(curses.error):
            curses.flushinp()
        if err:
            self.flash_msg = f"{cancelled}: {err[:60]}"
            return False
        return True

    def _launch_job(self, cat, name, prompt, group_id=None, link_pr_url=None,
                    link_jira_key=None, open_after=None, model="", effort="",
                    mode=None):
        """
        Launch a named background job via `claude --bg --name`. The name
        carries the "[CAT] " prefix when a category was given, and the
        category is also recorded in the sidecar for the new job, as is
        `link_pr_url` (a manual prLinks entry) and `link_jira_key` (a manual
        jiraLinks entry). Any [image: …] markers in
        the prompt become "[Image #N]" references plus a footer of paths
        (see prompt_with_attachments). `model` and `effort` are per-job
        overrides passed as --model/--effort to claude. The job starts in
        `mode` (picked for it with Ctrl-O), else the mode picked with M
        (self.job_mode), passed as --permission-mode; '' passes no flag.
        """
        full_name = f"[{cat}] {name}" if cat else name
        if not self._ensure_trusted(os.getcwd(), "Launch cancelled"):
            return
        before = {j["_id"] for j in self.jobs}
        prompt, images = prompt_with_attachments(prompt)
        cmd = ["claude", "--bg", "--name", full_name]
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["--effort", effort]
        mode_args = _helper.permission_mode_args(
            getattr(self, "job_mode", JOB_MODE_DEFAULT) if mode is None else mode)
        cmd += mode_args
        cmd.append(prompt)
        placeholder = pending_launch_job(
            "claude", "", full_name, prompt, os.getcwd()
        )
        self.jobs.append(placeholder)
        self._rebuild_rows()
        self._select_by_id(placeholder["_id"])
        self.flash_msg = "Starting job…"
        (getattr(self, "_editor_backdrop", None) or self.draw)(flush=True)
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=90,
            )
        except (subprocess.SubprocessError, FileNotFoundError) as exc:
            self._drop_job(placeholder["_id"])
            self._rebuild_rows()
            self.flash_msg = f"Launch failed: {exc}"
            return
        self._drop_job(placeholder["_id"])

        if proc.returncode != 0:
            self._rebuild_rows()
            err_lines = _strip_ansi_text(
                proc.stderr or proc.stdout or ""
            ).strip().splitlines()
            detail = err_lines[0][:70] if err_lines else "unknown error"
            self.flash_msg = f"Launch failed: {detail}"
            return

        new_id = self._find_new_job(before, full_name)
        if new_id:
            meta = self.sidecar.setdefault(new_id, {})
            now = datetime.datetime.now(datetime.timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S.%fZ"
            )
            meta["opened_at"] = now
            if cat:
                meta["category"] = cat
            if link_pr_url:
                self.sidecar[new_id] = toggle_pr_link(
                    meta, link_pr_url, auto_linked=True, suggested=True
                )
            if link_jira_key:
                meta = self.sidecar[new_id]
                links = list(meta.get("jiraLinks") or [])
                if link_jira_key not in links:
                    meta["jiraLinks"] = links + [link_jira_key]
            self._save_sidecar()
        joined = None
        if new_id and group_id:
            joined = self._add_job_to_group(group_id, new_id)
        # Land the cursor on the new job: drop any filter that would hide
        # it, then select it by id.
        if new_id and self.search:
            self.search = ""
        self.selected.clear()
        self.reload()
        if new_id:
            self._select_by_id(new_id)
        launched = (
            f"Launched in {job_mode_label(mode_args[1])} mode" if mode_args
            else "Launched"
        )
        if joined:
            self.flash_msg = f"{launched}: {full_name} → {joined['name']!r}"
        else:
            self.flash_msg = f"{launched}: {full_name}"
        if images:
            self.flash_msg += f" (+{len(images)} image{'s' if len(images) > 1 else ''})"
        if open_after is None:
            open_after = getattr(self, "open_new_jobs", False)
        if new_id and open_after:
            self._open_in_claude({
                "id": new_id, "kind": ROW_JOB, "backend": "claude",
                "cwd": job_cwd(self.jobs_dir, new_id),
            })

    def _find_new_job(self, before, full_name, attempts=10):
        return _helper.find_new_job(self.jobs_dir, before, full_name, attempts)

    @_undoable
    def _action_current(self):
        """c: toggle current-task on the cursor/selected job(s). A chain
        step (cursor or selected) always acts on its whole chain. A group
        header toggles the group's own current flag, not its members.
        Only one pin type at a time: marking current removes any
        active/pinned status; unmarking current fully unpins."""
        ids = [
            i for i in self._get_action_ids_wholechain()
            if not i.startswith(("chain:", "group:", "jobgroup:"))
        ]
        if not ids:
            self.flash_msg = "No jobs selected"
            return

        chain_steps = self._chain_label_for_ids(ids)

        group = self._group_under_cursor()
        new_groups = None
        if group:
            gid = group["group_id"]
            turn_on = not any(
                g.get("current") for g in self.groups if g["id"] == gid
            )
            if turn_on:
                new_groups = [
                    {k: v for k, v in ({**g, "current": True}).items()
                     if k not in ("active", "pinned")}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
                to_remove, to_add = [], []
            else:
                new_groups = [
                    {k: v for k, v in g.items()
                     if k not in ("current", "active", "pinned")}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
                to_remove, to_add = [], []
            merged = self._write_groups_or_flash(new_groups)
            if merged is None:
                return
            new_groups = merged
        else:
            to_remove = [i for i in ids if i in self.current_set]
            to_add = [i for i in ids if i not in self.current_set]
        new_current = [c for c in self.current if c not in to_remove] + to_add
        if new_current != self.current:
            self._write_current(new_current)

        ids_set = set(ids)
        new_pins = [p for p in self.pins if p not in ids_set]
        new_active = [a for a in self.active if a not in ids_set]
        if not group:
            if new_pins != self.pins:
                self._write_pins(new_pins)
            if new_active != self.active:
                self._write_active(new_active)

        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        self._apply_state(
            pins=new_pins, current=new_current, active=new_active,
            groups=new_groups,
        )
        if keep_id:
            for i, r in enumerate(self.rows):
                if r["id"] == keep_id:
                    self.cursor = i
                    break
            self._clamp_scroll()

        if group:
            verb = "Marked" if turn_on else "Unmarked"
            tail = " as current" if turn_on else ""
            self.flash_msg = f"{verb} group {group['name']!r}{tail}"
        elif to_add and to_remove:
            self.flash_msg = (
                f"Marked {len(to_add)} current, unmarked {len(to_remove)}"
            )
        elif to_add and chain_steps:
            self.flash_msg = f"Marked chain ({chain_steps} steps) as current task"
        elif to_add:
            self.flash_msg = (
                f"Marked {len(to_add)} as current task"
                + self._queue_mark_note(to_add)
            )
        elif chain_steps:
            self.flash_msg = f"Unmarked chain ({chain_steps} steps) current task"
        else:
            self.flash_msg = f"Unmarked {len(to_remove)} current task(s)"

    @_undoable
    def _action_active(self):
        """!: toggle active (highest-priority) status on the cursor/selected
        job(s). A chain step (cursor or selected) always acts on its whole
        chain. A group header toggles the group's own active flag, not its
        members. Only one pin type at a time: marking active removes any
        current/pinned status; unmarking active fully unpins."""
        ids = [
            i for i in self._get_action_ids_wholechain()
            if not i.startswith(("chain:", "group:", "jobgroup:"))
        ]
        if not ids:
            self.flash_msg = "No jobs selected"
            return

        chain_steps = self._chain_label_for_ids(ids)

        group = self._group_under_cursor()
        new_groups = None
        if group:
            gid = group["group_id"]
            turn_on = not any(
                g.get("active") for g in self.groups if g["id"] == gid
            )
            if turn_on:
                new_groups = [
                    {k: v for k, v in ({**g, "active": True}).items()
                     if k not in ("current", "pinned")}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
                to_remove, to_add = [], []
            else:
                new_groups = [
                    {k: v for k, v in g.items()
                     if k not in ("active", "current", "pinned")}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
                to_remove, to_add = [], []
            merged = self._write_groups_or_flash(new_groups)
            if merged is None:
                return
            new_groups = merged
        else:
            to_remove = [i for i in ids if i in self.active_set]
            to_add = [i for i in ids if i not in self.active_set]
        new_active = [c for c in self.active if c not in to_remove] + to_add

        if not group:
            ids_set = set(ids)
            new_pins = [p for p in self.pins if p not in ids_set]
            new_current = [c for c in self.current if c not in ids_set]
            if new_pins != self.pins:
                self._write_pins(new_pins)
            if new_current != self.current:
                self._write_current(new_current)
        else:
            new_pins = self.pins
            new_current = self.current
        if new_active != self.active:
            self._write_active(new_active)

        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        self._apply_state(
            pins=new_pins, current=new_current, active=new_active, groups=new_groups
        )
        if keep_id:
            for i, r in enumerate(self.rows):
                if r["id"] == keep_id:
                    self.cursor = i
                    break
            self._clamp_scroll()

        if group:
            verb = "Marked" if turn_on else "Unmarked"
            tail = " as active" if turn_on else ""
            self.flash_msg = f"{verb} group {group['name']!r}{tail}"
        elif to_add and to_remove:
            self.flash_msg = (
                f"Marked {len(to_add)} active, unmarked {len(to_remove)}"
            )
        elif to_add and chain_steps:
            self.flash_msg = f"Marked chain ({chain_steps} steps) as active"
        elif to_add:
            self.flash_msg = (
                f"Marked {len(to_add)} as active"
                + self._queue_mark_note(to_add)
            )
        elif chain_steps:
            self.flash_msg = f"Unmarked chain ({chain_steps} steps) active"
        else:
            self.flash_msg = f"Unmarked {len(to_remove)} active"

    def _action_copy(self):
        """
        y: copy job name(s) to the clipboard. With a multi-select active,
        copies every selected row's name (one per line, chain headers
        copy the chain name, not their steps). Otherwise copies the name
        of the row under the cursor.
        """
        if self.selected:
            ids = set(self.selected)
            names = [
                row["name"] for row in self.rows if row["id"] in ids
            ]
            if not names:
                self.flash_msg = "No jobs selected"
                return
            if _copy_to_clipboard("\n".join(names)):
                self.flash_msg = f"Copied {len(names)} job name(s)"
            else:
                self.flash_msg = "Copy failed (pbcopy unavailable)"
            return

        if (
            not self.rows
            or not self.rows[self.cursor].get("selectable")
            or self.rows[self.cursor]["kind"] == ROW_GROUP_HEADER
        ):
            self.flash_msg = "Nothing to copy"
            return

        name = self.rows[self.cursor]["name"]
        if _copy_to_clipboard(name):
            self.flash_msg = f"Copied: {name}"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"
