# Part of scripts/sb-agents-dash.py: pin, done, tier, move, archive, unpin.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

class DashPinMoveArchiveMixin:
    @_undoable
    def _action_pin_jobs(self):
        """
        p: toggle pins on the current/selected job(s). Newly pinned jobs
        jump straight to the top of the list (pinned-first sorting); the
        cursor follows the job it was on. A chain step (cursor or
        selected) always acts on its whole chain — chains pin/unpin as a
        group, never one step at a time. A group header toggles the
        group's own pinned flag in groups.json; member jobs are untouched.
        Only one pin type at a time: pinning removes any current/active
        status; unpinning fully unpins.
        """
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
        new_pins = self.pins
        if group:
            gid = group["group_id"]
            to_pin = not any(
                g.get("pinned") for g in self.groups if g["id"] == gid
            )
            if to_pin:
                new_groups = [
                    {k: v for k, v in ({**g, "pinned": True}).items()
                     if k not in ("current", "active")}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
            else:
                new_groups = [
                    {k: v for k, v in g.items()
                     if k not in ("pinned", "current", "active")}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
            merged = self._write_groups_or_flash(new_groups)
            if merged is None:
                return
            new_groups = merged
        else:
            to_unpin = [i for i in ids if i in self.pin_set]
            to_pin = [i for i in ids if i not in self.pin_set]
            new_pins = [p for p in self.pins if p not in to_unpin] + to_pin
            self._write_pins(new_pins)

        if not group:
            all_ids = set(ids)
            new_current = [c for c in self.current if c not in all_ids]
            new_active = [a for a in self.active if a not in all_ids]
            if new_current != self.current:
                self._write_current(new_current)
            if new_active != self.active:
                self._write_active(new_active)
        else:
            new_current = self.current
            new_active = self.active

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
            verb = "Pinned" if to_pin else "Unpinned"
            self.flash_msg = f"{verb} group {group['name']!r}"
        elif to_pin and to_unpin:
            self.flash_msg = (
                f"Pinned {len(to_pin)}, unpinned {len(to_unpin)} job(s)"
            )
        elif to_pin and chain_steps:
            self.flash_msg = f"Pinned chain ({chain_steps} steps)"
        elif to_pin:
            self.flash_msg = f"Pinned {len(to_pin)} job(s)" + (
                self._queue_mark_note(to_pin) or " — moved to top"
            )
        elif chain_steps:
            self.flash_msg = f"Unpinned chain ({chain_steps} steps)"
        else:
            self.flash_msg = f"Unpinned {len(to_unpin)} job(s)"

    @_undoable
    def _action_done(self):
        """D: toggle the done mark (✅) on the cursor/selected job(s). A chain or
        group header marks every step / member; a single step marks only itself.
        When every target is already done the mark is cleared, else all are marked.
        Marking a job done also takes it off the pinned / current / active tiers
        (see _done_unpin_ids); clearing the mark does not put them back, undo does."""
        ids = [
            i for i in self._resolve_ids(self._get_action_ids())
            if not i.startswith(("chain:", "group:", "jobgroup:", "queued:"))
        ]
        if not ids:
            self.flash_msg = "No jobs selected"
            return
        mark = not all(self.sidecar.get(i, {}).get("done") for i in ids)
        for i in ids:
            meta = self.sidecar.setdefault(i, {})
            if mark:
                meta["done"] = True
            else:
                meta.pop("done", None)
        self._save_sidecar()
        unpinned = self._done_unpin_ids(ids) if mark else set()
        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        if unpinned:
            new_pins = [i for i in self.pins if i not in unpinned]
            new_current = [i for i in self.current if i not in unpinned]
            new_active = [i for i in self.active if i not in unpinned]
            if new_pins != self.pins:
                self._write_pins(new_pins)
            if new_current != self.current:
                self._write_current(new_current)
            if new_active != self.active:
                self._write_active(new_active)
            self._apply_state(
                pins=new_pins, current=new_current, active=new_active
            )
        else:
            self._rebuild_rows()
        if keep_id:
            for i, r in enumerate(self.rows):
                if r["id"] == keep_id:
                    self.cursor = i
                    break
            self._clamp_scroll()
        n = len(ids)
        self.flash_msg = (
            f"Marked {n} job(s) done" if mark else f"Cleared done on {n} job(s)"
        )
        if unpinned:
            self.flash_msg += f", unpinned {len(unpinned)}"

    def _done_unpin_ids(self, ids):
        """The jobs among `ids` (just marked done) to take off the pinned /
        current / active tiers: each one that is on a tier. A chain holds its
        tier as a whole (_sync_chain_tiers would pin a lone step again), so
        its steps come off only once every step of the chain is done."""
        tiered = self.pin_set | self.current_set | self.active_set
        if not tiered:
            return set()
        out = set()
        for i in ids:
            unit = self._chain_ids_for_step(i)
            if all(self.sidecar.get(s, {}).get("done") for s in unit):
                out.update(s for s in unit if s in tiered)
        return out

    # Importance tiers, lowest to highest. A job is "active" (3) when in
    # active.json, "current" (2) when in current.json, "pinned" (1) when
    # only in pins.json, else standard (0).
    TIER_NAMES = ("standard", "pinned", "current", "active")

    def _job_tier(self, jid):
        if jid in self.active_set:
            return 3
        if jid in self.current_set:
            return 2
        if jid in self.pin_set:
            return 1
        return 0

    def _group_tier(self, group_row):
        """The group's own tier from its flags in groups.json; member
        jobs' tiers are not considered."""
        rec = next(
            (g for g in self.groups if g["id"] == group_row["group_id"]), {}
        )
        return _group_flag_tier(rec)

    def _group_under_cursor(self):
        """The job-group header row under the cursor when nothing is
        selected, else None; tier actions treat it as one unit."""
        if self.selected or not self.rows:
            return None
        row = self.rows[self.cursor]
        if row["kind"] != ROW_JOBGROUP_HEADER or row.get("pr_url"):
            return None
        return row

    def _move_block_ids(self, row):
        if row["kind"] == ROW_CHAIN_HEADER:
            return list(row["step_ids"])
        if row["kind"] == ROW_JOBGROUP_HEADER:
            return list(row["member_ids"])
        if row["kind"] == ROW_QUEUE_HEADER:
            return [row["parent_id"]]
        return [row["id"]]

    def _move_target_row(self, delta):
        """(row, why): first row past the cursor row, in direction delta, at
        its indent or shallower; nested rows and decoration are skipped."""
        indent = self.rows[self.cursor].get("indent", 0)
        i = self.cursor + delta
        while 0 <= i < len(self.rows):
            r = self.rows[i]
            if (r["kind"] in (ROW_SEPARATOR, ROW_JOB_PR, ROW_BLOCK_END)
                    or r.get("indent", 0) > indent
                    or r.get("nested_under")):
                i += delta
                continue
            if r["kind"] == ROW_GROUP_HEADER:
                return None, "Can't move past the section"
            if r.get("indent", 0) < indent:
                return None, "Jobs stay inside their group"
            return r, ""
        return None, "Already at the " + ("top" if delta < 0 else "bottom")

    @_undoable
    def _action_move(self, delta):
        """
        < / > (Ctrl-↑/↓ alias): move the row under the cursor (job, chain or group block)
        one slot within its importance tier, then switch to sort:manual so
        the order is kept in order.json.
        """
        if self.selected:
            self.flash_msg = "Move works on one row — deselect first"
            return
        if not self.rows or self.cursor >= len(self.rows):
            return
        row = self.rows[self.cursor]
        kind = row["kind"]
        if kind == ROW_QUEUED:
            if self._queued_move(row["qid"], delta):
                self._queued_reload_to(row["id"])
            return
        if kind == ROW_CHAIN_STEP:
            self.flash_msg = "Chain steps keep their step order"
            return
        if kind == ROW_CHAIN_HEADER and row.get("nested_under"):
            self.flash_msg = NESTED_CHAIN_MOVE_MSG
            return
        if kind not in (
            ROW_JOB, ROW_CHAIN_HEADER, ROW_JOBGROUP_HEADER, ROW_JOBGROUP_MEMBER
        ):
            return
        target, why = self._move_target_row(delta)
        if target is None:
            self.flash_msg = why
            return
        if not row.get("indent", 0):
            tier = 2 if row.get("current") else 1 if row.get("pinned") else 0
            if target["kind"] == ROW_QUEUE_HEADER:
                pid = target["parent_id"]
                target_tier = (
                    2 if pid in self.current_set
                    else 1 if pid in self.pin_set else 0
                )
            else:
                target_tier = (
                    2 if target.get("current")
                    else 1 if target.get("pinned") else 0
                )
            if tier != target_tier:
                self.flash_msg = (
                    f"{self.TIER_NAMES[tier].capitalize()} jobs stay "
                    f"{'above' if tier > target_tier else 'below'} "
                    f"{self.TIER_NAMES[target_tier]} ones"
                )
                return

        block = self._move_block_ids(row)
        target_block = self._move_block_ids(target)
        ids = self._sorted_job_ids(SORT_MODES[self.sort_idx])
        ids = [i for i in ids if i not in block]
        spots = [ids.index(i) for i in target_block if i in ids]
        if not spots:
            return
        at = min(spots) if delta < 0 else max(spots) + 1
        ids[at:at] = block
        if not self._write_order(ids):
            return
        word = "up" if delta < 0 else "down"
        if SORT_MODES[self.sort_idx] != "manual":
            self.sort_idx = SORT_MODES.index("manual")
            self._persist_view_mode()
            self.flash_msg = f"Moved {word} · sort is now manual (s/Tab cycles)"
        else:
            self.flash_msg = f"Moved {word}"
        self._rebuild_rows()
        self._select_by_id(row["id"])
        self._clamp_scroll()

    @_undoable
    def _action_tier(self, delta):
        """
        +/-: promote or demote the cursor/selected job(s) one importance
        tier (standard → pinned → current → active, and back). Only one
        pin type at a time: each tier sets its own flag exclusively. A
        chain step (cursor or selected) always acts on its whole chain —
        chains move between tiers as a group, never one step at a time.
        On a group header only the group's own active/current/pinned
        flags change; member jobs are never touched.
        """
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
            top = self._group_tier(group)
            target = max(0, min(3, top + delta))
            if target == top:
                self.flash_msg = f"Already {self.TIER_NAMES[top]}"
                return
            gid = group["group_id"]
            drop = {"active", "current", "pinned"}
            flags = (
                {} if target == 0 else
                {"pinned": True} if target == 1 else
                {"current": True} if target == 2 else
                {"active": True}
            )
            new_groups = [
                {**{k: v for k, v in g.items() if k not in drop}, **flags}
                if g["id"] == gid else g
                for g in self.groups
            ]
            merged = self._write_groups_or_flash(new_groups)
            if merged is None:
                return
            new_groups = merged

        pins = list(self.pins)
        current = list(self.current)
        active = list(self.active)
        changed = Counter()
        for jid in () if group else ids:
            old = self._job_tier(jid)
            new = max(0, min(3, old + delta))
            if new == old:
                continue
            if jid in pins:
                pins.remove(jid)
            if jid in current:
                current.remove(jid)
            if jid in active:
                active.remove(jid)
            if new == 1:
                pins.append(jid)
            elif new == 2:
                current.append(jid)
            elif new == 3:
                active.append(jid)
            changed[self.TIER_NAMES[new]] += 1

        if not group and not changed:
            edge = "active" if delta > 0 else "standard"
            self.flash_msg = f"Already {edge}"
            return

        if not group:
            self._write_pins(pins)
            self._write_current(current)
            self._write_active(active)

        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        self._apply_state(pins=pins, current=current, active=active, groups=new_groups)
        if keep_id:
            self._select_by_id(keep_id)

        verb = "Promoted" if delta > 0 else "Demoted"
        summary = ", ".join(
            f"{n} to {tier}" for tier, n in changed.items()
        )
        if group:
            self.flash_msg = (
                f"{verb} group {group['name']!r} to {self.TIER_NAMES[target]}"
            )
        elif chain_steps and len(changed) == 1 and sum(changed.values()) == chain_steps:
            self.flash_msg = f"{verb} chain ({chain_steps} steps) to {next(iter(changed))}"
        else:
            self.flash_msg = f"{verb} {summary}" + self._queue_mark_note(ids)

    def _queue_mark_note(self, ids):
        """QUEUE_MARK_NOTE when one of `ids` now has a pin or mark that does
        not move its row: a job a queue hangs off, under the opened sort
        with tiers on. Else ''."""
        if not getattr(self, "prioritize", True):
            return ""
        ids = set(ids)
        for row in self.rows:
            jid = (
                row.get("parent_id") if row["kind"] == ROW_QUEUE_HEADER
                else row["id"]
            )
            if row.get("untiered") and jid in ids and self._job_tier(jid):
                return QUEUE_MARK_NOTE
        return ""

    @_undoable
    def _action_archive(self):
        ids = self._resolve_ids(self._get_action_ids())
        eligible = []
        devin_open = False
        for row in self.rows:
            if (
                row["id"] not in ids
                or row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER)
            ):
                continue
            if row.get("backend") == "devin" and row.get("state") != "stopped":
                devin_open = True
            elif row.get("state") in TERMINAL_STATES:
                eligible.append(row)
        if not eligible:
            self.flash_msg = (
                "Stop the Devin session before archiving it" if devin_open
                else "No terminal-state jobs selected"
            )
            return

        items = [
            f"{r['id'][:8]}  {r['state']:8s}  "
            f"{'[devin] ' if r.get('backend') == 'devin' else ''}"
            f"{r['name'][:40]}"
            for r in eligible
        ]
        if not self._confirm(
            f"Archive {len(eligible)} job(s)?", items
        ):
            return

        Dashboard._undo_touch(self)
        if any(r.get("backend") != "devin" for r in eligible):
            self.archive_dir.mkdir(parents=True, exist_ok=True)
        count = 0
        for row in eligible:
            jid = row["id"]
            if row.get("backend") == "devin":
                self._archive_devin_row(row)
                count += 1
                continue
            job_dir = self.jobs_dir / jid
            if not job_dir.exists():
                continue

            name = given_name(row)
            date_str = row["date_display"]
            cat = row["category"]

            import re
            clean = re.sub(r"^\d{2}-\d{2}-\d{2}\s+", "", name)
            clean = re.sub(r"^\[\d{4}-\d{2}-\d{2}\]\s+", "", clean)
            clean = re.sub(r"^\[[\w-]+\]\s*", "", clean)
            clean = re.sub(r"^\[[\w-]+\]\s*", "", clean)
            archived_name = f"{date_str}"
            if cat:
                archived_name += f" [{cat}]"

            chain_m = _helper.match_chain(clean)
            if chain_m:
                n, total = chain_m.group(2), chain_m.group(3)
                chain_title = chain_m.group(1).strip()
                step_rest = re.sub(
                    r"^(?:Step\s*)?\d+\s*[—–\-:]\s*", "",
                    chain_m.group(4),
                ).strip()
                if step_rest:
                    archived_name += (
                        f" {n}/{total}: {chain_title} — {step_rest}"
                    )
                else:
                    archived_name += f" {n}/{total}: {chain_title}"
            else:
                archived_name += f" {clean}"

            if jid not in self.sidecar:
                self.sidecar[jid] = {}
            self.sidecar[jid]["originalName"] = name
            from datetime import datetime, timezone
            self.sidecar[jid]["archivedAt"] = (
                datetime.now(timezone.utc).isoformat()
            )
            if cat and not self.sidecar[jid].get("category"):
                self.sidecar[jid]["category"] = cat

            state_file = job_dir / "state.json"
            with open(state_file) as f:
                sdata = json.load(f)
            source = sdata.get("nameSource")
            Dashboard._undo_note_name(
                self, jid, (sdata.get("name", ""), source), (archived_name, source)
            )
            Dashboard._undo_note_moved(self, jid)
            sdata["name"] = archived_name
            with open(state_file, "w") as f:
                json.dump(sdata, f, indent=2, ensure_ascii=False)

            import shutil
            dst = self.archive_dir / jid
            shutil.move(str(job_dir), str(dst))

            log_entry = (
                f"{datetime.now(timezone.utc).isoformat()} "
                f"ARCHIVE {jid} \"{name}\" -> "
                f"\"{archived_name}\"\n"
            )
            with open(self.archive_log, "a") as f:
                f.write(log_entry)
            count += 1

        _helper.prune_jira_links(self.sidecar, [r["id"] for r in eligible])
        self._save_sidecar()
        self.selected.clear()
        self.reload(force_devin=True)
        self.flash_msg = f"Archived {count} job(s)"

    def _archive_devin_row(self, row):
        meta = self.sidecar.setdefault(row["id"], {})
        meta["backend"] = "devin"
        meta["archivedAt"] = datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat()
        meta.setdefault("originalName", given_name(row))
        if row.get("category") and not meta.get("category"):
            meta["category"] = row["category"]
        for key in _helper.JIRA_LINK_KEYS:
            meta.pop(key, None)

    @_undoable
    def _action_unpin(self):
        ids = self._resolve_ids(self._get_action_ids())
        pinned_ids = [i for i in ids if i in self.pin_set]
        if not pinned_ids:
            self.flash_msg = "No pinned jobs selected"
            return

        items = []
        for row in self.rows:
            if row["id"] in pinned_ids:
                items.append(
                    f"{row['id'][:8]}  {row['name'][:45]}"
                )
        if not self._confirm(
            f"Unpin {len(pinned_ids)} job(s)?", items
        ):
            return

        new_pins = [p for p in self.pins if p not in pinned_ids]
        self._write_pins(new_pins)

        self.selected.clear()
        self._apply_state(pins=new_pins)
        self.flash_msg = f"Unpinned {len(pinned_ids)} job(s)"
