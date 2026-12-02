#!/usr/bin/env python3
"""Unit tests for undo / redo on the Jobs tab (u, Ctrl-Y, Ctrl-Shift-Y) in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_undo.py
"""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)
helper = dash._helper

_tmp = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp.name) / "prompt-history.json"),
    "SB_AGENTS_LIVE_CACHE": str(Path(_tmp.name) / "live-cache.json"),
})

UNDO, REDO = dash.UNDO_DIRECTION, dash.REDO_DIRECTION


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp.cleanup()


def job(jid, name, created, state="done", **extra):
    return {
        "_id": jid, "name": name, "state": state,
        "createdAt": created, "updatedAt": created, **extra,
    }


def group(gid, name, jobs, **extra):
    return {"id": gid, "name": name, "created": "2026-01-01T00:00:00.000Z",
            "jobs": jobs, **extra}


def write_job(jobs_dir, j):
    d = jobs_dir / j["_id"]
    d.mkdir(exist_ok=True)
    state = {k: v for k, v in j.items() if k != "_id"}
    (d / "state.json").write_text(json.dumps(state))


class FakeScr:
    def getmaxyx(self):
        return (30, 100)


class RealDash(dash.Dashboard):
    """Dashboard over a real temp jobs dir so reload() runs for real."""

    def __init__(self, jobs_dir, resume_file=None):
        self.scr = FakeScr()
        self.jobs_dir = jobs_dir
        self.sidecar_path = jobs_dir / "sidecar.json"
        self.archive_dir = jobs_dir.parent / "archive"
        self.archive_log = jobs_dir.parent / "archive.log"
        self.resume_file = resume_file
        self.pins = []
        self.pin_set = set()
        self.current = []
        self.current_set = set()
        self.mem_map = {}
        self.sort_idx = 0
        self.group_idx = 0
        self.search = ""
        self.expanded_chains = set()
        self.expanded_groups = set()
        self.groups = []
        self.selected = set()
        self.cursor = 0
        self.scroll = 0
        self.flash_msg = ""
        self.handoff_exit = False
        self.zombie_mode = False
        self.jobs = []
        self.total_jobs = 0
        self.reload()

    def _devin_sessions(self, force=False):
        return [], set(), set()

    def _clamp_scroll(self):
        pass

    def goto(self, kind, **match):
        for i, r in enumerate(self.rows):
            if r["kind"] == kind and all(r.get(k) == v for k, v in match.items()):
                self.cursor = i
                return
        raise AssertionError(f"no {kind} row {match}")

    def on(self, jid):
        self.goto(dash.ROW_JOB, id=jid)
        return self


class Base(unittest.TestCase):
    JOBS = [
        job("j1", "One", "2026-01-01T01:00:00Z"),
        job("j2", "Two", "2026-01-01T02:00:00Z"),
        job("j3", "Three", "2026-01-01T03:00:00Z"),
        job("c1", "Chain [1/2] a", "2026-01-01T06:00:00Z"),
        job("c2", "Chain [2/2] b", "2026-01-01T07:00:00Z"),
    ]
    GROUPS = []

    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.base = base
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = base / "prefs.json"
        self.jobs_dir = base / "jobs"
        self.jobs_dir.mkdir()
        for j in self.JOBS:
            write_job(self.jobs_dir, j)
        if self.GROUPS:
            self.write("groups.json", self.GROUPS)
        self.d = RealDash(self.jobs_dir)

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def read(self, name, default=None):
        path = self.jobs_dir / name
        return json.loads(path.read_text()) if path.exists() else default

    def write(self, name, data):
        (self.jobs_dir / name).write_text(json.dumps(data))

    def state(self, jid, base=None):
        return json.loads(((base or self.jobs_dir) / jid / "state.json").read_text())

    def sidecar(self):
        return helper.load_sidecar(self.d.sidecar_path)


# ── Pure functions ─────────────────────────────────────────────────────

class ShiftIdsTests(unittest.TestCase):
    def test_exact_state_restores_order(self):
        self.assertEqual(dash.undo_shift_ids(["b", "a"], ["b", "a"], ["a", "b"]), ["a", "b"])

    def test_changed_since_touches_only_the_delta(self):
        # frm → to removed "x" and added "y"; "z" arrived since and stays.
        self.assertEqual(
            dash.undo_shift_ids(["a", "x", "z"], ["a", "x"], ["a", "y"]),
            ["a", "z", "y"],
        )

    def test_applying_twice_is_stable(self):
        once = dash.undo_shift_ids(["a", "x", "z"], ["a", "x"], ["a"])
        self.assertEqual(dash.undo_shift_ids(once, ["a", "x"], ["a"]), once)


class ShiftGroupsTests(unittest.TestCase):
    def test_exact_state_restores_everything(self):
        frm = [group("g1", "A", ["j1", "j2"])]
        to = [group("g1", "A", ["j1"]), group("g2", "B", ["j2"])]
        out = dash.undo_shift_groups(copy_of(frm), frm, to)
        self.assertEqual(out, to)
        self.assertIsNot(out[0], to[0])

    def test_concurrent_group_and_member_survive(self):
        frm = [group("g1", "A", ["j1", "j2"])]
        to = [group("g1", "A", ["j1"])]
        cur = [group("g1", "A", ["j1", "j2", "new"]), group("g9", "Other", ["k"])]
        out = dash.undo_shift_groups(cur, frm, to)
        self.assertEqual([g["id"] for g in out], ["g1", "g9"])
        self.assertEqual(out[0]["jobs"], ["j1", "new"])

    def test_dropped_group_comes_back_and_claims_its_jobs(self):
        frm = [group("g2", "B", ["x"])]
        to = [group("g1", "A", ["j1", "j2"], pinned=True), group("g2", "B", ["x"])]
        cur = [group("g2", "B", ["x", "j2"])]  # j2 was put elsewhere since
        out = dash.undo_shift_groups(cur, frm, to)
        by = {g["id"]: g for g in out}
        self.assertEqual(by["g1"]["jobs"], ["j1", "j2"])
        self.assertTrue(by["g1"]["pinned"])
        self.assertEqual(by["g2"]["jobs"], ["x"])

    def test_field_edits_only(self):
        frm = [group("g1", "New", ["j1"], pinned=True)]
        to = [group("g1", "Old", ["j1"])]
        cur = [group("g1", "New", ["j1", "j5"], pinned=True, current=True)]
        (out,) = dash.undo_shift_groups(cur, frm, to)
        self.assertEqual(out["name"], "Old")
        self.assertNotIn("pinned", out)
        self.assertTrue(out["current"])
        self.assertEqual(out["jobs"], ["j1", "j5"])

    def test_parent_of_a_missing_group_is_dropped(self):
        frm = [group("g1", "A", ["j1"])]
        to = [group("g1", "A", ["j1"], parent="gone")]
        cur = [group("g1", "A", ["j1", "j2"])]
        (out,) = dash.undo_shift_groups(cur, frm, to)
        self.assertNotIn("parent", out)


def copy_of(value):
    return json.loads(json.dumps(value))


class SidecarDeltaTests(unittest.TestCase):
    def test_delta_and_round_trip(self):
        before = {"j1": {"done": True, "tags": ["x"]}, "j2": {"category": "FIX"}}
        after = {"j1": {"tags": ["x"]}, "j2": {"category": "DOC"}, "j3": {"done": True}}
        delta = dash.undo_sidecar_delta(before, after)
        self.assertEqual(delta, {
            "j1": {"done": [[True], []]},
            "j2": {"category": [["FIX"], ["DOC"]]},
            "j3": {"done": [[], [True]]},
        })
        side = copy_of(after)
        self.assertEqual(dash.undo_shift_sidecar(side, delta, *UNDO), 3)
        self.assertEqual(side, before)
        self.assertEqual(dash.undo_shift_sidecar(side, delta, *REDO), 3)
        self.assertEqual(side, after)

    def test_other_writers_keys_are_skipped(self):
        delta = dash.undo_sidecar_delta(
            {}, {"j1": {"opened_at": "t", "launchedBy": "p", "done": True}}
        )
        self.assertEqual(delta, {"j1": {"done": [[], [True]]}})

    def test_key_changed_since_is_left_alone(self):
        delta = {"j1": {"category": [["FIX"], ["DOC"]], "done": [[], [True]]}}
        side = {"j1": {"category": "OPS", "done": True}}
        self.assertEqual(dash.undo_shift_sidecar(side, delta, *UNDO), 1)
        self.assertEqual(side, {"j1": {"category": "OPS"}})


class EntryTests(unittest.TestCase):
    SNAP = {"pins": [], "current": [], "active": [], "order": [], "groups": [],
            "sidecar": {}, "sort": "date", "expanded_groups": [], "expanded_chains": []}

    def test_no_change_is_no_step(self):
        self.assertIsNone(dash.undo_entry(self.SNAP, dict(self.SNAP)))

    def test_view_state_alone_is_no_step(self):
        after = {**self.SNAP, "sort": "manual", "expanded_groups": ["g"]}
        self.assertIsNone(dash.undo_entry(self.SNAP, after))

    def test_step_holds_only_what_changed(self):
        after = {**self.SNAP, "pins": ["j1"], "sort": "manual"}
        entry = dash.undo_entry(
            self.SNAP, after, label="Pinned 1 job(s) — moved to top", row="j1"
        )
        self.assertEqual(entry, {
            "pins": [[], ["j1"]], "sort": ["date", "manual"],
            "label": "Pinned 1 job(s)", "row": "j1",
        })


# ── Dashboard ──────────────────────────────────────────────────────────

class EmptyStackTests(Base):
    def test_nothing_to_undo_or_redo(self):
        self.d._action_undo()
        self.assertEqual(self.d.flash_msg, "Nothing to undo")
        self.d._action_redo()
        self.assertEqual(self.d.flash_msg, "Nothing to redo")

    def test_refused_action_records_nothing(self):
        d = self.d.on("j1")
        d.selected = {"j1", "j2"}
        d._action_move(1)  # refused: move works on one row
        self.assertEqual(d._undo_stacks(), ([], []))

    def test_cancelled_prompt_records_nothing(self):
        d = self.d.on("j1")
        d._input_prompt = lambda *a, **k: None
        d._action_rename()
        d._action_new_group()
        self.assertEqual(d._undo_stacks(), ([], []))


class PinTests(Base):
    def test_pin_undo_redo(self):
        d = self.d.on("j2")
        d._action_pin()
        self.assertEqual(self.read("pins.json"), ["j2"])
        d._action_undo()
        self.assertEqual(self.read("pins.json"), [])
        self.assertEqual(d.pins, [])
        self.assertNotIn("j2", d.pin_set)
        self.assertEqual(d.flash_msg, "Undid: Pinned 1 job(s)")
        self.assertEqual(d.rows[d.cursor]["id"], "j2")
        d._action_redo()
        self.assertEqual(self.read("pins.json"), ["j2"])
        self.assertEqual(d.pin_set, {"j2"})
        self.assertEqual(d.flash_msg, "Redid: Pinned 1 job(s)")
        d._action_redo()
        self.assertEqual(d.flash_msg, "Nothing to redo")

    def test_new_change_clears_redo(self):
        d = self.d.on("j1")
        d._action_pin()
        d._action_undo()
        d.on("j2")._action_pin()
        d._action_redo()
        self.assertEqual(d.flash_msg, "Nothing to redo")
        self.assertEqual(self.read("pins.json"), ["j2"])

    def test_steps_unwind_in_order(self):
        d = self.d.on("j1")
        d._action_tier(1)   # pinned
        d._action_tier(1)   # current
        d._action_tier(1)   # active
        self.assertEqual(self.read("active.json"), ["j1"])
        d._action_undo()
        self.assertEqual(self.read("active.json"), [])
        self.assertEqual(self.read("current.json"), ["j1"])
        d._action_undo()
        self.assertEqual(self.read("current.json"), [])
        self.assertEqual(self.read("pins.json"), ["j1"])
        d._action_undo()
        self.assertEqual(self.read("pins.json"), [])
        d._action_redo()
        d._action_redo()
        self.assertEqual(self.read("current.json"), ["j1"])
        self.assertEqual(self.read("active.json"), [])

    def test_active_toggle_is_one_step(self):
        d = self.d.on("j3")
        d._action_active()  # only active — exclusive pin types
        self.assertEqual(self.read("active.json"), ["j3"])
        self.assertEqual(self.read("pins.json", []), [])
        self.assertEqual(self.read("current.json", []), [])
        d._action_undo()
        self.assertEqual(self.read("active.json"), [])
        self.assertEqual(len(d._undo_stacks()[1]), 1)

    def test_pin_made_elsewhere_survives_undo(self):
        d = self.d.on("j1")
        d._action_pin()
        self.write("pins.json", ["j1", "j3"])  # another dashboard pinned j3
        d._action_undo()
        self.assertEqual(self.read("pins.json"), ["j3"])
        self.assertEqual(d.pin_set, {"j3"})

    def test_already_undone_elsewhere(self):
        d = self.d.on("j1")
        d._action_pin()
        self.write("pins.json", [])
        d._action_undo()
        self.assertEqual(d.flash_msg, "Nothing left to undo: Pinned 1 job(s)")
        self.assertEqual(d._undo_stacks()[0], [])

    def test_chain_pins_and_unpins_as_one(self):
        d = self.d
        d.goto(dash.ROW_CHAIN_HEADER)
        d._action_pin()
        self.assertEqual(sorted(self.read("pins.json")), ["c1", "c2"])
        d._action_undo()
        self.assertEqual(self.read("pins.json"), [])

    def test_stack_is_capped(self):
        d = self.d.on("j1")
        with mock.patch.object(dash, "UNDO_MAX", 3):
            for _ in range(5):
                d._action_pin()
        self.assertEqual(len(d._undo_stacks()[0]), 3)


class DoneTests(Base):
    def test_done_undo_redo_keeps_other_keys(self):
        d = self.d
        d.sidecar["j1"] = {"opened_at": "2026-01-02T00:00:00Z", "tags": ["x"]}
        d._save_sidecar()
        d.on("j1")._action_done()
        self.assertTrue(self.sidecar()["j1"]["done"])
        d._action_undo()
        self.assertEqual(
            self.sidecar()["j1"], {"opened_at": "2026-01-02T00:00:00Z", "tags": ["x"]}
        )
        self.assertNotIn("done", d.sidecar["j1"])
        d._action_redo()
        self.assertTrue(self.sidecar()["j1"]["done"])
        self.assertTrue(d.sidecar["j1"]["done"])

    def test_empty_entry_is_removed_again(self):
        d = self.d.on("j2")
        d._action_done()
        d._action_undo()
        self.assertNotIn("j2", self.sidecar())

    def tiers(self):
        return tuple(self.read(f, []) for f in ("pins.json", "current.json", "active.json"))

    def test_done_takes_the_job_off_every_tier(self):
        d = self.d.on("j1")
        d._action_active()  # exclusive: only active, not pinned/current
        d.on("j2")._action_pin()
        self.assertEqual(self.tiers(), (["j2"], [], ["j1"]))
        d.on("j1")._action_done()
        self.assertEqual(self.tiers(), (["j2"], [], []))
        self.assertEqual((d.pins, d.current, d.active), (["j2"], [], []))
        self.assertEqual(d.flash_msg, "Marked 1 job(s) done, unpinned 1")
        row = next(r for r in d.rows if r["id"] == "j1")
        self.assertTrue(row["done"])
        self.assertFalse(row["pinned"] or row.get("current") or row.get("active"))

    def test_done_and_unpin_are_one_undo_step(self):
        d = self.d.on("j1")
        d._action_active()
        steps = len(d._undo_stacks()[0])
        d.on("j1")._action_done()
        self.assertEqual(len(d._undo_stacks()[0]), steps + 1)
        d._action_undo()
        self.assertEqual(self.tiers(), ([], [], ["j1"]))
        self.assertNotIn("j1", self.sidecar())
        d._action_redo()
        self.assertEqual(self.tiers(), ([], [], []))
        self.assertTrue(self.sidecar()["j1"]["done"])

    def test_clearing_done_leaves_the_tiers_alone(self):
        d = self.d.on("j1")
        d._action_done()
        d.on("j1")._action_pin()
        d.on("j1")._action_done()  # clears the mark
        self.assertNotIn("done", self.sidecar().get("j1", {}))
        self.assertEqual(self.tiers()[0], ["j1"])
        self.assertEqual(d.flash_msg, "Cleared done on 1 job(s)")

    def test_chain_keeps_its_pin_until_every_step_is_done(self):
        d = self.d
        d.expanded_chains = {"Chain"}
        d._rebuild_rows()
        d.goto(dash.ROW_CHAIN_STEP, id="c1")
        d._action_pin()  # pins the whole chain
        self.assertEqual(set(self.tiers()[0]), {"c1", "c2"})
        d.goto(dash.ROW_CHAIN_STEP, id="c1")
        d._action_done()
        self.assertEqual(set(self.tiers()[0]), {"c1", "c2"})
        self.assertEqual(d.flash_msg, "Marked 1 job(s) done")
        d.reload()  # _sync_chain_tiers must not change anything either
        self.assertEqual(set(self.tiers()[0]), {"c1", "c2"})
        d.goto(dash.ROW_CHAIN_STEP, id="c2")
        d._action_done()
        self.assertEqual(self.tiers()[0], [])
        self.assertEqual(d.pins, [])
        self.assertEqual(d.flash_msg, "Marked 1 job(s) done, unpinned 2")

    def test_chain_header_done_unpins_the_chain(self):
        d = self.d
        d.goto(dash.ROW_CHAIN_HEADER)
        d._action_pin()
        self.assertEqual(set(self.tiers()[0]), {"c1", "c2"})
        d.goto(dash.ROW_CHAIN_HEADER)
        d._action_done()
        self.assertEqual(self.tiers()[0], [])
        self.assertEqual(d.flash_msg, "Marked 2 job(s) done, unpinned 2")


class MoveTests(Base):
    def test_move_restores_order_and_sort(self):
        d = self.d
        date = dash.SORT_MODES[d.sort_idx]
        self.assertNotEqual(date, "manual")
        before = [r["id"] for r in d.rows]
        d.on("j2")._action_move(1)
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "manual")
        self.assertNotEqual([r["id"] for r in d.rows], before)
        d._action_undo()
        self.assertEqual(dash.SORT_MODES[d.sort_idx], date)
        self.assertEqual(self.read("order.json"), [])
        self.assertEqual([r["id"] for r in d.rows], before)
        self.assertEqual(d.flash_msg, "Undid: Moved down")
        d._action_redo()
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "manual")
        moved = self.read("order.json")
        self.assertEqual(sorted(moved), sorted(j["_id"] for j in self.JOBS))

    def test_second_move_undoes_to_the_first(self):
        d = self.d.on("j2")
        d._action_move(1)
        first = self.read("order.json")
        d.on("j3")._action_move(1)
        self.assertNotEqual(self.read("order.json"), first)
        d._action_undo()
        self.assertEqual(self.read("order.json"), first)
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "manual")


class GroupTests(Base):
    GROUPS = [group("g1", "Alpha", ["j1"])]

    def setUp(self):
        super().setUp()
        self.d._input_prompt = lambda *a, **k: "Release work"

    def test_new_group_undo_redo(self):
        d = self.d
        d.selected = {"j2", "j3"}
        d._action_new_group()
        made = self.read("groups.json")[-1]
        self.assertEqual(made["name"], "Release work")
        self.assertIn(made["id"], d.expanded_groups)
        d._action_undo()
        self.assertEqual(self.read("groups.json"), self.GROUPS)
        self.assertEqual(d.groups, self.GROUPS)
        self.assertNotIn(made["id"], d.expanded_groups)
        d._action_redo()
        self.assertEqual(self.read("groups.json")[-1], made)
        self.assertIn(made["id"], d.expanded_groups)

    def test_moving_jobs_between_groups(self):
        d = self.d.on("j2")
        d._pick_group = lambda *a, **k: d.groups[0]
        d._action_add_to_group()
        self.assertEqual(self.read("groups.json")[0]["jobs"], ["j1", "j2"])
        d._action_undo()
        self.assertEqual(self.read("groups.json"), self.GROUPS)

    def test_member_added_by_the_watcher_survives(self):
        d = self.d.on("j2")
        d._pick_group = lambda *a, **k: d.groups[0]
        d._action_add_to_group()
        self.write("groups.json", [group("g1", "Alpha", ["j1", "j2", "j3"])])
        d._action_undo()
        self.assertEqual(self.read("groups.json")[0]["jobs"], ["j1", "j3"])

    def test_dissolve_and_rename_group(self):
        d = self.d
        d.goto(dash.ROW_JOBGROUP_HEADER, group_id="g1")
        d._input_prompt = lambda *a, **k: "Beta"
        d._action_rename()
        self.assertEqual(self.read("groups.json")[0]["name"], "Beta")
        d.goto(dash.ROW_JOBGROUP_HEADER, group_id="g1")
        d._confirm = lambda *a, **k: True
        d._dissolve_group(d.rows[d.cursor])
        self.assertEqual(self.read("groups.json"), [])
        d._action_undo()
        self.assertEqual(self.read("groups.json")[0]["name"], "Beta")
        d._action_undo()
        self.assertEqual(self.read("groups.json"), self.GROUPS)

    def test_group_flag_toggle(self):
        d = self.d
        d.goto(dash.ROW_JOBGROUP_HEADER, group_id="g1")
        d._action_pin()
        self.assertTrue(self.read("groups.json")[0]["pinned"])
        d._action_undo()
        self.assertEqual(self.read("groups.json"), self.GROUPS)


class RenameTests(Base):
    def test_rename_job(self):
        d = self.d.on("j1")
        d._input_prompt = lambda *a, **k: "[FIX] Better name"
        d._action_rename()
        self.assertEqual(self.state("j1")["name"], "[FIX] Better name")
        self.assertEqual(self.state("j1")["nameSource"], "user")
        self.assertEqual(self.sidecar()["j1"]["category"], "FIX")
        d._action_undo()
        self.assertEqual(self.state("j1")["name"], "One")
        self.assertNotIn("nameSource", self.state("j1"))
        self.assertNotIn("j1", self.sidecar())
        self.assertEqual(d.rows[d.cursor]["id"], "j1")
        self.assertEqual(d.rows[d.cursor]["name"], "One")
        d._action_redo()
        self.assertEqual(self.state("j1")["name"], "[FIX] Better name")
        self.assertEqual(self.sidecar()["j1"]["originalName"], "One")

    def test_name_changed_since_is_kept(self):
        d = self.d.on("j1")
        d._input_prompt = lambda *a, **k: "Mine"
        d._action_rename()
        write_job(self.jobs_dir, job("j1", "Theirs", "2026-01-01T01:00:00Z"))
        d._action_undo()
        self.assertEqual(self.state("j1")["name"], "Theirs")

    def test_rename_chain(self):
        d = self.d
        d.goto(dash.ROW_CHAIN_HEADER)
        d._input_prompt = lambda *a, **k: "Renamed"
        d._action_rename()
        self.assertEqual(self.state("c1")["name"], "Renamed [1/2] a")
        d._action_undo()
        self.assertEqual(self.state("c1")["name"], "Chain [1/2] a")
        self.assertEqual(self.state("c2")["name"], "Chain [2/2] b")
        self.assertEqual(len(d._undo_stacks()[1]), 1)


class ArchiveTests(Base):
    def setUp(self):
        super().setUp()
        self.d._confirm = lambda *a, **k: True
        self.archive = self.base / "archive"

    def test_archive_undo_redo(self):
        d = self.d.on("j1")
        d.sidecar["j1"] = {"tags": ["x"]}
        d._save_sidecar()
        d._action_archive()
        self.assertFalse((self.jobs_dir / "j1").exists())
        archived_name = self.state("j1", self.archive)["name"]
        self.assertNotEqual(archived_name, "One")
        self.assertIn("archivedAt", self.sidecar()["j1"])

        d._action_undo()
        self.assertFalse((self.archive / "j1").exists())
        self.assertEqual(self.state("j1")["name"], "One")
        self.assertEqual(self.sidecar()["j1"], {"tags": ["x"]})
        self.assertIn("j1", [r["id"] for r in d.rows])
        self.assertEqual(d.flash_msg, "Undid: Archived 1 job(s)")
        self.assertIn("RESTORE j1", (self.base / "archive.log").read_text())

        d._action_redo()
        self.assertFalse((self.jobs_dir / "j1").exists())
        self.assertEqual(self.state("j1", self.archive)["name"], archived_name)
        self.assertIn("archivedAt", self.sidecar()["j1"])
        self.assertNotIn("j1", [r["id"] for r in d.rows])

    def test_redo_leaves_a_running_job_alone(self):
        d = self.d.on("j1")
        d._action_archive()
        d._action_undo()
        self.assertTrue(d._undo_can_archive("j1"))
        self.assertFalse(d._undo_can_archive("nope"))
        d._undo_can_archive = lambda jid: False  # it was resumed since
        d._action_redo()
        self.assertTrue((self.jobs_dir / "j1").exists())
        self.assertEqual(self.state("j1")["name"], "One")
        self.assertIn("1 running job(s) left unarchived", d.flash_msg)

    def test_job_restored_elsewhere(self):
        d = self.d.on("j1")
        d._action_archive()
        os.rename(self.archive / "j1", self.jobs_dir / "j1")
        d._action_undo()  # folder already back: only the name and sidecar move
        self.assertEqual(self.state("j1")["name"], "One")
        self.assertNotIn("j1", self.sidecar())


class PersistTests(Base):
    def test_steps_survive_the_open_a_job_relaunch(self):
        resume = str(self.base / "resume")
        d = RealDash(self.jobs_dir, resume_file=resume)
        d.on("j1")._action_pin()
        d.on("j2")._action_pin()
        d._action_undo()
        d._undo_save()
        self.assertTrue(os.path.exists(resume + ".undo"))

        fresh = RealDash(self.jobs_dir, resume_file=resume)
        fresh._undo_load()
        self.assertFalse(os.path.exists(resume + ".undo"))
        fresh._action_redo()
        self.assertEqual(self.read("pins.json"), ["j1", "j2"])
        fresh._action_undo()
        fresh._action_undo()
        self.assertEqual(self.read("pins.json"), [])

    def test_no_resume_file_no_save(self):
        self.d.on("j1")._action_pin()
        self.d._undo_save()  # nothing to write to: must not raise
        self.d._undo_load()
        self.assertEqual(len(self.d._undo_stacks()[0]), 1)

    def test_corrupt_file_is_ignored(self):
        resume = str(self.base / "resume")
        Path(resume + ".undo").write_text("{nope")
        d = RealDash(self.jobs_dir, resume_file=resume)
        d._undo_load()
        self.assertEqual(d._undo_stacks(), ([], []))


class KeyTests(unittest.TestCase):
    def _dash(self, tab=dash.TAB_JOBS):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.tab = tab
        d.rows = []
        d.selected = set()
        d.flash_msg = ""
        d._action_undo = mock.Mock()
        d._action_redo = mock.Mock()
        return d

    def test_u_undoes(self):
        d = self._dash()
        d._handle_key(ord("u"))
        d._action_undo.assert_called_once_with()
        d._action_redo.assert_not_called()

    def test_ctrl_y_redoes(self):
        d = self._dash()
        d._handle_key(25)
        d._action_redo.assert_called_once_with()
        d._action_undo.assert_not_called()

    def test_ctrl_shift_y_escape_forms_redo(self):
        # CSI-u (lower and upper case codepoint) and modifyOtherKeys; mods 6 =
        # 1 + Shift + Ctrl, mods 5 = 1 + Ctrl.
        for seq in ("[121;6u", "[89;6u", "[27;6;89~", "[27;6;121~", "[121;5u"):
            d = self._dash()
            d._read_escape_seq = lambda seq=seq: seq
            d._handle_key(27)
            d._action_redo.assert_called_once_with()

    def test_other_tabs_do_not_undo(self):
        for tab in (dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            d = self._dash(tab)
            for name in ("_handle_prs_key", "_handle_jira_key", "_handle_docker_key"):
                setattr(d, name, mock.Mock(return_value=True))
            d._handle_key(ord("u"))
            d._handle_key(25)
            d._action_undo.assert_not_called()
            d._action_redo.assert_not_called()

    def test_keys_work_on_a_pending_row(self):
        self.assertIn(ord("u"), dash.Dashboard._PENDING_ROW_KEYS)
        self.assertIn(25, dash.Dashboard._PENDING_ROW_KEYS)

    def test_menu_entries(self):
        undo = ("Undo last change", "u", "_action_undo", ())
        redo = ("Redo", "Ctrl-Y", "_action_redo", ())
        self.assertEqual(dash.UNDO_MENU_ENTRIES, [undo, redo])
        jobs = dash.global_action_entries(dash.TAB_JOBS, False)
        self.assertIn(undo, jobs)
        self.assertIn(redo, jobs)
        for tab in (dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            self.assertNotIn(undo, dash.global_action_entries(tab, False))

    def test_row_menu_offers_undo(self):
        d = self._dash()
        d.rows = [{"kind": dash.ROW_JOB, "id": "j1", "name": "One", "state": "done"}]
        d.cursor = 0
        d.MODAL_MENUS = False
        d._all_projects = lambda: False
        seen = {}

        def pick(title, entries, *a, **k):
            seen["entries"] = entries
            return None

        d._fuzzy_pick = pick
        d._action_menu()
        methods = [e[2] for e in seen["entries"]]
        self.assertIn("_action_undo", methods)
        self.assertIn("_action_redo", methods)

    def test_footer_names_the_keys(self):
        d = self._dash()
        d.searching = False
        d.zombie_mode = False
        self.assertIn("u=undo  ^y=redo", d._footer_text(400))

if __name__ == "__main__":
    unittest.main()
