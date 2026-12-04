# Part of scripts/sb-agents-dash.py: rename, pause, stop, kill.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashRenameStopMixin:
    @_undoable
    def _action_rename(self):
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row.get("kind") == ROW_QUEUE_HEADER:
            self._action_rename_queue()
            return
        if row.get("kind") == ROW_JOBGROUP_HEADER:
            self._rename_group(row)
            return
        if row.get("kind") == ROW_CHAIN_HEADER:
            self._rename_chain(row)
            return
        if row.get("kind") == ROW_QUEUED:
            if self._refuse_held_edit(row):
                return
            if self._queued_rename(row["qid"], row["name"]):
                self._queued_reload_to(row["id"])
            return
        if row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
            return
        jid = row["id"]

        new_name = self._input_prompt(
            f"Rename {jid[:8]}", initial=given_name(row),
        )
        if not new_name:
            return

        if row.get("backend") == "devin":
            problem = self._write_devin_name(jid, new_name)
        else:
            problem = self._write_job_name(jid, new_name)
        if problem:
            self.flash_msg = problem
            return

        self.reload()
        self._select_by_id(jid)
        self.flash_msg = f"Renamed → {new_name[:50]}"

    def _write_job_name(self, jid, new_name):
        """
        Write new_name into the job's state.json and note the rename in
        the sidecar (original name, timestamp, [CAT] prefix). Returns None
        on success, else the flash message explaining why nothing changed.
        """
        state_file = self.jobs_dir / jid / "state.json"
        if not state_file.exists():
            return "state.json not found"

        try:
            with open(state_file) as f:
                sdata = json.load(f)
        except (OSError, json.JSONDecodeError):
            return "Failed to read state.json"

        old_name = sdata.get("name", "")
        if old_name == new_name:
            return "Name unchanged"

        Dashboard._undo_note_name(
            self, jid, (old_name, sdata.get("nameSource")), (new_name, "user")
        )
        sdata["name"] = new_name
        sdata["nameSource"] = "user"
        with open(state_file, "w") as f:
            json.dump(sdata, f, indent=2, ensure_ascii=False)

        if jid not in self.sidecar:
            self.sidecar[jid] = {}
        self.sidecar[jid].setdefault("originalName", old_name)
        from datetime import datetime, timezone
        self.sidecar[jid]["renamedAt"] = (
            datetime.now(timezone.utc).isoformat()
        )
        cat_match = re.match(r"^\[([A-Z0-9-]+)\]", new_name)
        if cat_match:
            self.sidecar[jid]["category"] = cat_match.group(1)
        self._save_sidecar()
        return None

    def _write_devin_name(self, jid, new_name):
        """
        Record a Devin session's display name in the sidecar only (Devin
        has no rename). Same None-or-flash-message contract as
        _write_job_name.
        """
        row = next((r for r in self.rows if r["id"] == jid), {})
        problem = _helper.write_devin_name(
            self.sidecar, jid, new_name, row.get("name", ""),
            row.get("cwd", ""),
        )
        if problem:
            return problem
        self._save_sidecar()
        return None

    def _rename_chain(self, row):
        """
        Ctrl-R on a chain header: rename the whole chain. The title part of
        every step's name is rewritten ("Old [n/m] rest" -> "New [n/m]
        rest") so the steps keep clustering under one header, the
        expanded/collapsed state follows the new name, and the cursor
        lands back on the renamed header.
        """
        old = row["name"]
        new = self._input_prompt("Rename chain", initial=old)
        if new is None:
            return
        new = new.strip()
        if not new or new == old:
            self.flash_msg = "Name unchanged"
            return

        renamed = 0
        failed = 0
        for jid in row.get("step_ids", []):
            state_file = self.jobs_dir / jid / "state.json"
            try:
                with open(state_file) as f:
                    step_name = json.load(f).get("name", "")
            except (OSError, json.JSONDecodeError):
                failed += 1
                continue
            new_step = rename_chain_step(step_name, new)
            if new_step == step_name:
                failed += 1
                continue
            if self._write_job_name(jid, new_step) is None:
                renamed += 1
            else:
                failed += 1

        if renamed == 0:
            self.flash_msg = "Rename failed: no step could be renamed"
            return

        if old in self.expanded_chains:
            self.expanded_chains.discard(old)
            self.expanded_chains.add(new)
        self.reload()
        self._persist_expanded()
        self._select_by_id(f"chain:{new}")
        msg = f"Renamed chain ({renamed} steps) → {new[:40]}"
        if failed:
            msg += f" ({failed} step(s) skipped)"
        self.flash_msg = msg

    def _pause_eligible_rows(self, ids):
        eligible = []
        for row in self.rows:
            if row["id"] not in ids:
                continue
            if row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
                continue
            if row.get("alive") or (row.get("backend") == "devin" and row.get("pid")):
                eligible.append(row)
        return eligible

    def _resume_rows(self, rows):
        """SIGCONT paused rows; a frozen process can't act on stop / SIGTERM or draw an attach."""
        if not rows:
            return []
        procs, children = _helper.read_process_table()
        return [
            r["id"] for r in rows
            if not _helper.resume_tree(r.get("backend", "claude"), r["pid"], procs, children)
        ]

    def _action_pause(self):
        chain_ids = Dashboard._queued_chain_step_ids(self)
        if (chain_ids is None and self.rows and not self.selected
                and self.rows[self.cursor]["kind"] == ROW_QUEUED):
            row = self.rows[self.cursor]
            if row.get("held"):
                # Z on a parked row resumes it now, ahead of the queue (and
                # tries again when its resume failed).
                self._action_launch_queued_now(row)
            else:
                self.flash_msg = "Queued job is not running yet"
            return
        # Queued and parked rows in a selection are skipped (not job rows).
        ids = chain_ids or self._resolve_ids(self._get_action_ids())
        eligible = self._pause_eligible_rows(ids)
        paused = [r for r in eligible if r.get("state") == "paused"]
        running = [r for r in eligible if r.get("state") != "paused"]
        if running:
            targets, resuming = running, False
        elif paused:
            targets, resuming = paused, True
        else:
            self.flash_msg = "No running jobs to pause"
            return

        procs, children = _helper.read_process_table()
        act = _helper.resume_tree if resuming else _helper.pause_tree
        done = 0
        failed = []
        for row in targets:
            if act(row.get("backend", "claude"), row["pid"], procs, children) > 0:
                done += 1
            else:
                failed.append(row["id"][:8])

        self.selected.clear()
        self.reload(force_devin=True)
        if resuming:
            self.flash_msg = f"Resumed {done} job(s)"
        else:
            self.flash_msg = f"Paused {done} job(s) — Z resumes"
        if failed:
            self.flash_msg += f" — {len(failed)} not {'resumed' if resuming else 'paused'}: {failed[0]}"

    def _action_stop(self):
        chain_ids = Dashboard._queued_chain_step_ids(self)
        if (chain_ids is None and self.rows and not self.selected
                and self.rows[self.cursor]["kind"] == ROW_QUEUED):
            self.flash_msg = (
                HELD_STOP_MSG if self.rows[self.cursor].get("held")
                else "Queued job is not running — x removes it"
            )
            return
        ids = chain_ids or self._resolve_ids(self._get_action_ids())
        live_rows = []
        for row in self.rows:
            if row["id"] not in ids:
                continue
            if row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
                continue
            if row.get("backend") == "devin":
                if row.get("pid"):
                    live_rows.append(row)
                continue
            if row.get("state") not in TERMINAL_STATES:
                live_rows.append(row)
            elif row.get("mem_kb"):
                live_rows.append(row)

        if not live_rows:
            self.flash_msg = "No running jobs selected"
            return

        items = [
            f"{r['id'][:8]}  {r['state']:8s}  "
            f"{'[devin] ' if r.get('backend') == 'devin' else ''}"
            f"{r['name'][:40]}"
            for r in live_rows
        ]
        if not self._confirm(
            f"Stop {len(live_rows)} job(s)? (claude stop / SIGTERM for devin)",
            items,
        ):
            return

        self._resume_rows([r for r in live_rows if r.get("state") == "paused"])
        stopped = 0
        still_running = []
        for row in live_rows:
            if row.get("backend") == "devin":
                if _helper.stop_devin_session(row["pid"]):
                    stopped += 1
                else:
                    still_running.append(row["id"][:8])
                continue
            try:
                subprocess.run(
                    ["claude", "stop", row["id"]],
                    capture_output=True, timeout=10,
                )
                stopped += 1
            except (subprocess.SubprocessError, FileNotFoundError):
                pass

        self.selected.clear()
        self.reload(force_devin=True)
        self.flash_msg = f"Stopped {stopped} job(s)"
        if still_running:
            self.flash_msg += (
                f" — {len(still_running)} still running: {still_running[0]}"
            )

    def _action_kill(self):
        if self.rows and not self.selected:
            row = self.rows[self.cursor]
            if row["kind"] == ROW_JOBGROUP_HEADER:
                self._dissolve_group(row)
                return
            if row["kind"] == ROW_QUEUED:
                self._remove_queued(row)
                return
            if row["kind"] == ROW_QUEUE_HEADER:
                self._remove_queues([row])
                return
        queued = [
            r for r in self.rows
            if r["kind"] == ROW_QUEUED and r["id"] in self.selected
        ]
        if queued:
            if not self._confirm(
                f"Remove {len(queued)} queued job(s)? (they will not run)",
                [r["name"][:60] for r in queued],
            ):
                return
            for r in queued:
                _helper.remove_queue_entry(self.jobs_dir, r["qid"])
            self.selected -= {r["id"] for r in queued}
            if not self.selected:
                self.reload()
                self.flash_msg = f"Removed {len(queued)} queued job(s)"
                return
        ids = self._resolve_ids(self._get_action_ids())
        eligible = []
        for row in self.rows:
            if (
                row["id"] in ids
                and row.get("kind") in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER)
            ):
                eligible.append(row)

        if not eligible:
            self.flash_msg = "No jobs selected"
            return

        items = [
            f"{r['id'][:8]}  {r['state']:8s}  "
            f"{'[devin] ' if r.get('backend') == 'devin' else ''}"
            f"{r['name'][:40]}"
            for r in eligible
        ]
        if not self._confirm(
            f"Delete {len(eligible)} job(s)? (cannot undo)", items
        ):
            return

        self._resume_rows([r for r in eligible if r.get("state") == "paused"])
        deleted = 0
        deleted_ids = []
        failures = []
        sidecar_dirty = False
        for row in eligible:
            jid = row["id"]
            if row.get("backend") == "devin":
                if row.get("pid") and not _helper.stop_devin_session(row["pid"]):
                    failures.append(f"{jid[:8]}: still running (pid {row['pid']})")
                    continue
                try:
                    # devin rm prompts y/N without --force
                    res = subprocess.run(
                        [DEVIN_BIN, "rm", "--force", jid],
                        capture_output=True, text=True,
                        stdin=subprocess.DEVNULL, timeout=10,
                    )
                except (subprocess.SubprocessError, FileNotFoundError) as exc:
                    failures.append(f"{jid[:8]}: {exc}")
                    continue
                if res.returncode != 0:
                    err = (res.stderr or "").strip().splitlines()
                    failures.append(
                        f"{jid[:8]}: {err[0] if err else f'exit {res.returncode}'}"
                    )
                    continue
                deleted += 1
                deleted_ids.append(jid)
                _helper.remove_devin_lock(jid)
                if self.sidecar.pop(jid, None) is not None:
                    sidecar_dirty = True
                continue
            try:
                if row.get("state") not in TERMINAL_STATES:
                    subprocess.run(
                        ["claude", "stop", jid],
                        capture_output=True, timeout=10,
                    )
                subprocess.run(
                    ["claude", "rm", jid],
                    capture_output=True, timeout=10,
                )
                deleted += 1
                deleted_ids.append(jid)
            except (subprocess.SubprocessError, FileNotFoundError):
                pass

        if sidecar_dirty:
            self._save_sidecar()
        self._prune_groups(deleted_ids)
        _helper.prune_pr_links_cache(deleted_ids)
        self.selected.clear()
        self.reload(force_devin=True)
        self.flash_msg = f"Deleted {deleted} job(s)"
        if failures:
            self.flash_msg += f" — {len(failures)} failed: {failures[0]}"
