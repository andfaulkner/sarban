# Part of scripts/sb-agents-dash.py: undo / redo, sidecar and groups writers.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashUndoMixin:
    # ── Undo / redo ──────────────────────────────────────────────────
    _undo_rec = None  # the step being recorded while an @_undoable action runs

    def _undo_stacks(self):
        """(undo, redo) lists of steps, oldest first."""
        if getattr(self, "_undo_stack", None) is None:
            self._undo_stack, self._redo_stack = [], []
        return self._undo_stack, self._redo_stack

    def _undo_snapshot(self):
        """What undo covers, read from disk (plus this dashboard's sort and
        expanded headers, which some of the actions change with it)."""
        jobs_dir = self.jobs_dir
        return {
            "pins": _helper.read_pins(jobs_dir),
            "current": read_current(jobs_dir),
            "active": read_active(jobs_dir),
            "order": read_order(jobs_dir),
            "groups": _helper.read_groups(jobs_dir),
            "sidecar": _helper.load_sidecar(self.sidecar_path),
            "sort": SORT_MODES[self.sort_idx],
            "expanded_groups": sorted(self.expanded_groups),
            "expanded_chains": sorted(self.expanded_chains),
        }

    def _undo_touch(self):
        """Called before every write an undoable action makes: the first call
        takes the step's "before" snapshot."""
        rec = getattr(self, "_undo_rec", None)
        if not isinstance(rec, dict) or "before" in rec or rec.get("failed"):
            return
        try:
            rec["before"] = Dashboard._undo_snapshot(self)
        except Exception:
            rec["failed"] = True  # no step for this action; the action goes on

    def _undo_note_name(self, jid, old, new):
        """Record a job's (name, nameSource) before and after a state.json
        rename; names are not in the snapshot."""
        Dashboard._undo_touch(self)
        rec = getattr(self, "_undo_rec", None)
        if isinstance(rec, dict):
            pair = rec.setdefault("names", {}).setdefault(jid, [list(old), None])
            pair[1] = list(new)

    def _undo_note_moved(self, jid):
        """Record that the action is moving this job's folder to the archive."""
        rec = getattr(self, "_undo_rec", None)
        if isinstance(rec, dict):
            rec.setdefault("moved", []).append(jid)

    def _undo_commit(self, rec):
        """Turn a finished recording into a step on the undo list."""
        if not isinstance(rec, dict) or "before" not in rec:
            return
        entry = undo_entry(
            rec["before"], Dashboard._undo_snapshot(self),
            label=getattr(self, "flash_msg", ""), row=rec.get("row"),
            names=rec.get("names"), moved=rec.get("moved"),
        )
        if entry is None:
            return
        undo, redo = Dashboard._undo_stacks(self)
        undo.append(entry)
        del undo[:-UNDO_MAX]
        redo.clear()

    def _action_undo(self):
        """u: take back the last recorded change."""
        self._undo_step(redo=False)

    def _action_redo(self):
        """Ctrl-Y / Ctrl-Shift-Y: apply again the change u took back."""
        self._undo_step(redo=True)

    def _undo_step(self, redo):
        undo, redo_list = self._undo_stacks()
        src, dst = (redo_list, undo) if redo else (undo, redo_list)
        word = "redo" if redo else "undo"
        if not src:
            self.flash_msg = f"Nothing to {word}"
            return
        entry = src[-1]
        frm, to = REDO_DIRECTION if redo else UNDO_DIRECTION
        try:
            changed, skipped = self._undo_apply(entry, frm, to)
        except OSError as exc:
            self.flash_msg = f"Could not {word}: {exc}"
            return
        dst.append(src.pop())
        if entry.get("row"):
            self._select_by_id(entry["row"])
        label = entry.get("label") or "last change"
        if not changed:
            self.flash_msg = f"Nothing left to {word}: {label}"
        else:
            self.flash_msg = f"{'Redid' if redo else 'Undid'}: {label}"
        if skipped:
            self.flash_msg += f" ({skipped} running job(s) left unarchived)"

    def _undo_apply(self, entry, frm, to):
        """Apply one step from its `frm` side to its `to` side, on top of what
        is on disk now. Returns (anything changed, jobs a redo left unarchived
        because they are running again)."""
        jobs_dir = self.jobs_dir
        changed, skipped = False, 0
        for key, read, write in (
            ("pins", _helper.read_pins, self._write_pins),
            ("current", read_current, self._write_current),
            ("active", read_active, self._write_active),
        ):
            if key in entry:
                cur = read(jobs_dir)
                new = undo_shift_ids(cur, entry[key][frm], entry[key][to])
                if new != cur:
                    write(new)
                    changed = True
        if "order" in entry and read_order(jobs_dir) != entry["order"][to]:
            changed = self._write_order(list(entry["order"][to])) or changed
        if "groups" in entry:
            cur = _helper.read_groups(jobs_dir)
            new, _ = _helper.prune_empty_groups(
                undo_shift_groups(cur, entry["groups"][frm], entry["groups"][to])
            )
            if new != cur:
                self._groups_seen = {g["id"]: set(g["jobs"]) for g in cur}
                self._save_groups(new)
                changed = True
        if "sidecar" in entry:
            with _helper.meta_lock(jobs_dir):
                disk = _helper.load_sidecar(self.sidecar_path)
                if undo_shift_sidecar(disk, entry["sidecar"], frm, to):
                    _helper.save_sidecar(self.sidecar_path, disk)
                    changed = True
        to_archive = to == 1
        unmoved = set()
        for jid in entry.get("moved", ()):
            if to_archive and not self._undo_can_archive(jid):
                skipped += 1
                unmoved.add(jid)
            elif self._undo_move_job(jid, to_archive):
                changed = True
            else:
                unmoved.add(jid)
        for jid, pair in entry.get("names", {}).items():
            # A job a redo could not archive keeps its live name.
            if not (to_archive and jid in unmoved):
                changed = self._undo_set_name(jid, pair[frm], pair[to]) or changed

        # Names, archived folders and most sidecar keys feed the job list
        # itself; the rest only needs the rows rebuilt.
        if entry.get("names") or entry.get("moved") or any(
            key != "done" for keys in entry.get("sidecar", {}).values() for key in keys
        ):
            self.reload(force_devin=True)
        else:
            self.sidecar = _helper.load_sidecar(self.sidecar_path)
            self._sidecar_seen = set(self.sidecar)
            self.order = read_order(jobs_dir)
            groups = _helper.read_groups(jobs_dir)
            self._groups_seen = {g["id"]: set(g["jobs"]) for g in groups}
            self._apply_state(
                pins=_helper.read_pins(jobs_dir), current=read_current(jobs_dir),
                active=read_active(jobs_dir), groups=groups,
            )

        # View state the action changed along with the data. After the
        # refresh above: persisting the expanded groups drops unknown ids.
        view_changed = False
        if ("sort" in entry and SORT_MODES[self.sort_idx] == entry["sort"][frm]
                and entry["sort"][to] in SORT_MODES):
            self.sort_idx = SORT_MODES.index(entry["sort"][to])
            self._persist_view_mode()
            view_changed = True
        for attr, persist in (
            ("expanded_groups", self._persist_expanded_groups),
            ("expanded_chains", self._persist_expanded),
        ):
            if attr in entry:
                was, now = set(entry[attr][frm]), set(entry[attr][to])
                setattr(self, attr, (set(getattr(self, attr)) - (was - now)) | (now - was))
                persist()
                view_changed = True
        if view_changed:
            self._rebuild_rows()
        return changed, skipped

    def _undo_can_archive(self, jid):
        """Redo of an archive: only a job that is still finished goes back."""
        job = next((j for j in self.jobs if j["_id"] == jid), None)
        if job is None:
            return False
        row = enrich_job(
            job, self.sidecar, self.pin_set, self.current_set, self.active_set,
            getattr(self, "mem_map", {}),
            activity_map=getattr(self, "activity_map", None),
        )
        return row["state"] in TERMINAL_STATES

    def _undo_move_job(self, jid, to_archive):
        """Move a job's folder between the live jobs dir and the archive.
        False when it is not where the step left it."""
        live, archived = self.jobs_dir / jid, self.archive_dir / jid
        src, dst = (live, archived) if to_archive else (archived, live)
        if not src.is_dir() or dst.exists():
            return False
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
        verb = "ARCHIVE" if to_archive else "RESTORE"
        with open(self.archive_log, "a") as f:
            f.write(f"{stamp} {verb} {jid} (dashboard {'redo' if to_archive else 'undo'})\n")
        return True

    def _undo_set_name(self, jid, frm, to):
        """Put a job's state.json name (and nameSource) back to the `to` pair,
        only if it still holds the `frm` name. Returns True when written."""
        for base in (self.jobs_dir, getattr(self, "archive_dir", None)):
            state_file = base / jid / "state.json" if base else None
            if state_file is not None and state_file.exists():
                break
        else:
            return False
        try:
            with open(state_file) as f:
                sdata = json.load(f)
        except (OSError, json.JSONDecodeError):
            return False
        if sdata.get("name", "") != frm[0]:
            return False
        sdata["name"] = to[0]
        if to[1] is None:
            sdata.pop("nameSource", None)
        else:
            sdata["nameSource"] = to[1]
        with open(state_file, "w") as f:
            json.dump(sdata, f, indent=2, ensure_ascii=False)
        return True

    def _undo_file(self):
        """Where the steps wait while a job is open full screen: the wrapper
        relaunches the dashboard afterwards, and removes this file on exit."""
        resume = getattr(self, "resume_file", None)
        return f"{resume}.undo" if resume else None

    def _undo_save(self):
        path = Dashboard._undo_file(self)
        undo, redo = Dashboard._undo_stacks(self)
        if not path or not (undo or redo):
            return
        try:
            with open(path, "w") as f:
                json.dump({"undo": undo, "redo": redo}, f)
        except OSError:
            pass

    def _undo_load(self):
        path = Dashboard._undo_file(self)
        if not path or not os.path.exists(path):
            return
        try:
            with open(path) as f:
                data = json.load(f)
            os.remove(path)
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(data, dict):
            self._undo_stack = [e for e in data.get("undo", []) if isinstance(e, dict)]
            self._redo_stack = [e for e in data.get("redo", []) if isinstance(e, dict)]

    def _save_sidecar(self):
        """Write self.sidecar under the shared lock, first folding in entries the
        queue watcher added for jobs this dash has not loaded yet. `launchedBy`
        is taken from the file both ways (the chain runner and `launched-by`
        write it; the dash never does), so a link written since the last reload
        is kept and one cleared on disk is not brought back."""
        Dashboard._undo_touch(self)
        seen = getattr(self, "_sidecar_seen", None)
        if seen is None:
            seen = self._sidecar_seen = set()
        with _helper.meta_lock(self.jobs_dir):
            disk = _helper.load_sidecar(self.sidecar_path)
            for jid, meta in disk.items():
                if jid not in seen:
                    self.sidecar.setdefault(jid, meta)
            _helper.sync_launched_by(self.sidecar, disk)
            seen.update(self.sidecar)
            _helper.save_sidecar(self.sidecar_path, self.sidecar)

    def _stamp_opened(self, jid):
        """Record the current time as opened_at in the sidecar for `jid`."""
        sidecar = getattr(self, "sidecar", None)
        if sidecar is None or not getattr(self, "sidecar_path", None):
            return
        now = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        sidecar.setdefault(jid, {})["opened_at"] = now
        self._save_sidecar()

    def _save_groups(self, new_groups):
        """Write new_groups under the shared lock, keeping job ids the queue
        watcher appended to a group since this dash last loaded it. Returns the
        list actually written."""
        Dashboard._undo_touch(self)
        seen = getattr(self, "_groups_seen", None)
        if seen is None:
            seen = self._groups_seen = {}
        with _helper.meta_lock(self.jobs_dir):
            on_disk = {g["id"]: g for g in _helper.read_groups(self.jobs_dir)}
            merged = []
            for g in new_groups:
                disk = on_disk.get(g["id"])
                if disk:
                    known = seen.get(g["id"], set())
                    extra = [j for j in disk["jobs"]
                             if j not in known and j not in g["jobs"]]
                    if extra:
                        g = {**g, "jobs": g["jobs"] + extra}
                merged.append(g)
            seen.clear()
            seen.update({g["id"]: set(g["jobs"]) for g in merged})
            _helper.write_groups(self.jobs_dir, merged)
        return merged

    def _write_groups_or_flash(self, new_groups):
        """Write groups.json; flash and return None when it fails, else the
        list written."""
        try:
            return self._save_groups(new_groups)
        except OSError as exc:
            self.flash_msg = f"Could not write groups.json: {exc}"
            return None

    def _prune_groups(self, gone_ids):
        """Drop deleted jobs from groups.json (and groups left empty).
        Best effort: the jobs are already gone, so a write error is ignored."""
        gone = set(gone_ids)
        if not gone or not any(gone & set(g["jobs"]) for g in self.groups):
            return
        new_groups, dropped = _helper.prune_empty_groups([
            {**g, "jobs": [j for j in g["jobs"] if j not in gone]}
            for g in self.groups
        ])
        dropped = set(dropped)
        try:
            merged = self._save_groups(new_groups)
        except OSError:
            return
        self.groups = merged
        self.expanded_groups = self.expanded_groups - dropped
        self._persist_expanded_groups()

    @_undoable
    def _rename_group(self, row):
        if row.get("pr_url"):
            self.flash_msg = "PR groups follow the PR — use L to change links"
            return
        new = self._input_prompt("Rename group", initial=row["name"])
        new = new.strip() if new else ""
        if not new:
            return
        if new == row["name"]:
            self.flash_msg = "Name unchanged"
            return
        gid = row["group_id"]
        if any(
            g["id"] != gid and g["name"].lower() == new.lower()
            for g in self.groups
        ):
            self.flash_msg = f"A group named {new!r} already exists"
            return
        new_groups = [
            {**g, "name": new} if g["id"] == gid else g for g in self.groups
        ]
        merged = self._write_groups_or_flash(new_groups)
        if merged is None:
            return
        self.groups = merged
        self._apply_state()
        self._select_by_id(row["id"])
        self.flash_msg = f"Renamed group → {new[:50]}"

    @_undoable
    def _dissolve_group(self, row):
        if row.get("pr_url"):
            self.flash_msg = "PR groups follow the PR — use L to change links"
            return
        n = len(row["member_ids"])
        by_id = {j["_id"]: j for j in self.jobs}
        items = []
        for jid in row["member_ids"]:
            if jid not in by_id:
                continue
            e = enrich_job(by_id[jid], self.sidecar, self.pin_set,
                           self.current_set, self.active_set, self.mem_map,
                           activity_map=self.activity_map)
            items.append(f"{jid[:8]}  {e['state']:8s}  {e['name'][:40]}")
        gid = row["group_id"]
        k = len(row.get("child_ids") or [])
        subgroups = f", {k} subgroup{'s' if k != 1 else ''} move to top level" if k else ""
        if not self._confirm(
            f"Dissolve group {row['name']!r}? ({n} jobs are kept{subgroups})", items
        ):
            return
        new_groups, dropped = _helper.prune_empty_groups([
            {k_: v for k_, v in g.items() if k_ != "parent"}
            if g.get("parent") == gid else g
            for g in self.groups if g["id"] != gid
        ])
        merged = self._write_groups_or_flash(new_groups)
        if merged is None:
            return
        self.groups = merged
        self.expanded_groups = self.expanded_groups - {gid} - set(dropped)
        self._persist_expanded_groups()
        self._apply_state()
        self._select_by_id(row["member_ids"][0])
        self.flash_msg = (
            f"Dissolved group {row['name']!r} ({n} job{'s' if n != 1 else ''})"
        )
