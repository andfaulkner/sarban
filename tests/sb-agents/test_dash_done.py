#!/usr/bin/env python3
"""Unit tests for the Jobs-tab "done" mark (✅ column, D key) in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_done.py
"""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

_tmp = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp.name) / "prompt-history.json"),
})

DONE_ENTRY = ("Toggle done ✅", "D", "_action_done", ())


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp.cleanup()


def row(**kw):
    base = {
        "kind": dash.ROW_JOB, "id": "abcdef123456", "name": "My job",
        "state": "done", "date_display": "26-01-01 01:00", "age": "1h",
        "run": "5m", "mem": "", "category": "", "pinned": False,
        "prs": [], "indent": 0, "selectable": True,
    }
    base.update(kw)
    return base


def raw_job(jid, name, created, state="done"):
    return {
        "_id": jid, "name": name, "state": state,
        "createdAt": created, "updatedAt": created,
    }


def state_offset(hidden=None):
    pos = 0
    for label, _key, _col in dash.visible_segments(hidden):
        if label.startswith("State"):
            return pos
        pos += len(label)
    raise AssertionError("no State segment")


class ColumnTests(unittest.TestCase):
    def test_done_prefix_shape_and_alignment(self):
        for done in (True, False):
            prefix = dash.job_row_parts(row(done=done), 120)[0]
            self.assertEqual(
                prefix.startswith(dash.DONE_CELL + " "), done, prefix
            )
            self.assertEqual(dash.display_width(prefix), state_offset())
            self.assertEqual(len(prefix), state_offset())

    def test_done_cell_normalised(self):
        self.assertEqual(len(dash.DONE_CELL), 2)
        self.assertEqual(dash.display_width(dash.DONE_CELL), 2)
        cells = 2 + dash.COL_GAP        # the mark and the gap after it
        self.assertEqual(dash.display_width(dash.done_cell(row(done=True))), cells)
        self.assertEqual(dash.display_width(dash.done_cell(row())), cells)

    def test_hidden_done_drops_its_cell_and_gap(self):
        shown = dash.job_row_parts(row(done=True), 120)[0]
        hidden = dash.job_row_parts(row(done=True), 120, {"done"})[0]
        self.assertEqual(len(shown) - len(hidden), 2 + dash.COL_GAP)
        self.assertFalse(hidden.startswith(dash.DONE_CELL))
        self.assertEqual(dash.display_width(hidden), state_offset({"done"}))
        self.assertNotIn("done", [s[2] for s in dash.visible_segments({"done"})])
        self.assertIn("done", [s[2] for s in dash.visible_segments()])
        self.assertIn("done", [c for c, _ in dash.HIDEABLE_COLUMNS])

    def test_header_click_maps_state(self):
        self.assertEqual(dash.sort_key_at_x(state_offset()), "state")
        self.assertEqual(dash.sort_key_at_x(state_offset() - 1), None)
        self.assertEqual(dash.sort_key_at_x(state_offset({"done"}), {"done"}), "state")
        self.assertEqual(dash.sort_key_at_x(state_offset({"done"}) - 1, {"done"}), None)

    def test_plain_rendering(self):
        self.assertTrue(dash.format_row_plain(row(done=True)).startswith("D "))
        self.assertTrue(dash.format_row_plain(row()).startswith("  "))
        self.assertFalse(dash.format_row_plain(row()).startswith("D "))
        self.assertTrue(
            dash.format_row_plain(row(done=True), hidden={"done"}).startswith("  ")
        )


class RowModelTests(unittest.TestCase):
    JOBS = [
        raw_job("j1", "One", "2026-01-01T01:00:00Z"),
        raw_job("j2", "Two", "2026-01-01T02:00:00Z"),
        raw_job("c1", "Chain [1/2] first", "2026-01-01T05:00:00Z"),
        raw_job("c2", "Chain [2/2] second", "2026-01-01T06:00:00Z"),
    ]

    def rows(self, sidecar, groups=()):
        return dash.prepare_rows(
            self.JOBS, sidecar, set(), sort_key="date", group_mode="none",
            groups=list(groups), expanded_groups=set(),
        )

    def by_id(self, rows):
        return {r["id"]: r for r in rows}

    def test_enrich_job_reads_sidecar(self):
        j = self.JOBS[0]
        self.assertTrue(dash.enrich_job(j, {"j1": {"done": True}}, set())["done"])
        self.assertFalse(dash.enrich_job(j, {}, set())["done"])
        self.assertFalse(dash.enrich_job(j, {"j1": {}}, set())["done"])

    def test_built_job_row_carries_done(self):
        rows = self.by_id(self.rows({"j1": {"done": True}}))
        self.assertTrue(rows["j1"]["done"])
        self.assertFalse(rows["j2"]["done"])
        self.assertTrue(dash.format_row_plain(rows["j1"]).startswith("D "))

    def test_chain_header_done_only_when_all_steps_done(self):
        none = self.by_id(self.rows({}))["chain:Chain"]
        some = self.by_id(self.rows({"c1": {"done": True}}))["chain:Chain"]
        every = self.by_id(
            self.rows({"c1": {"done": True}, "c2": {"done": True}})
        )["chain:Chain"]
        self.assertEqual((none["done"], some["done"], every["done"]),
                         (False, False, True))

    def test_jobgroup_header_done_only_when_all_members_done(self):
        g = [{"id": "g1", "name": "Grp", "created": "2026-01-01T00:00:00.000Z",
              "jobs": ["j1", "j2"]}]
        some = self.by_id(self.rows({"j1": {"done": True}}, g))["jobgroup:g1"]
        every = self.by_id(self.rows(
            {"j1": {"done": True}, "j2": {"done": True}}, g))["jobgroup:g1"]
        self.assertFalse(some["done"])
        self.assertTrue(every["done"])

    def test_group_header_row_has_no_done_flag(self):
        header = {"kind": dash.ROW_GROUP_HEADER, "name": "x", "id": "grp:x"}
        self.assertFalse(header.get("done"))
        plain = dash.format_row_plain({**header, "group_id": "x"})
        self.assertTrue(plain.startswith("      ") or plain.startswith("   "))


def make_dash(rows, cursor=0, selected=(), sidecar=None, pins=(),
              current=(), active=()):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 100)
    d.rows = rows
    d.cursor = cursor
    d.tab = dash.TAB_JOBS
    d.selected = set(selected)
    d.flash_msg = ""
    d.sidecar = {} if sidecar is None else sidecar
    d.jobs = []
    d.pins, d.current, d.active = list(pins), list(current), list(active)
    d.pin_set, d.current_set, d.active_set = set(pins), set(current), set(active)
    for name in ("_write_pins", "_write_current", "_write_active",
                 "_sync_chain_groups", "_sync_queue_groups"):
        setattr(d, name, mock.Mock())
    d._save_sidecar = mock.Mock()
    d._rebuild_rows = mock.Mock()
    d._clamp_scroll = mock.Mock()
    return d


def job_rows():
    return [row(id="j1"), row(id="j2")]


class ActionTests(unittest.TestCase):
    def test_cursor_job_marked(self):
        d = make_dash(job_rows())
        d._action_done()
        self.assertEqual(d.sidecar, {"j1": {"done": True}})
        self.assertEqual(d.flash_msg, "Marked 1 job(s) done")
        d._save_sidecar.assert_called_once_with()
        d._rebuild_rows.assert_called_once_with()

    def test_mixed_selection_marks_all(self):
        d = make_dash(job_rows(), selected=["j1", "j2"],
                      sidecar={"j1": {"done": True}})
        d._action_done()
        self.assertTrue(d.sidecar["j1"]["done"])
        self.assertTrue(d.sidecar["j2"]["done"])
        self.assertEqual(d.flash_msg, "Marked 2 job(s) done")
        self.assertEqual(d.selected, set())

    def test_all_done_clears(self):
        d = make_dash(job_rows(), selected=["j1", "j2"], sidecar={
            "j1": {"done": True, "tags": ["x"]}, "j2": {"done": True}})
        d._action_done()
        self.assertNotIn("done", d.sidecar["j1"])
        self.assertEqual(d.sidecar["j1"]["tags"], ["x"])
        self.assertNotIn("done", d.sidecar["j2"])
        self.assertEqual(d.flash_msg, "Cleared done on 2 job(s)")
        d._save_sidecar.assert_called_once_with()

    def test_chain_header_marks_every_step(self):
        header = {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:C",
                  "selectable": True, "step_ids": ["c1", "c2"]}
        d = make_dash([header])
        d._action_done()
        self.assertEqual(d.sidecar, {"c1": {"done": True}, "c2": {"done": True}})

    def test_no_targets(self):
        d = make_dash([{"kind": dash.ROW_GROUP_HEADER, "id": "g",
                        "selectable": True}])
        d._action_done()
        self.assertEqual(d.flash_msg, "No jobs selected")
        d._save_sidecar.assert_not_called()

    def test_cursor_restored(self):
        d = make_dash(job_rows(), cursor=1)
        d._rebuild_rows = mock.Mock(
            side_effect=lambda: setattr(d, "rows", list(reversed(d.rows)))
        )
        d._action_done()
        self.assertEqual(d.rows[d.cursor]["id"], "j2")
        d._clamp_scroll.assert_called_once_with()


class UnpinOnDoneTests(unittest.TestCase):
    """Marking a job done takes it off the pinned / current / active tiers."""

    def test_done_drops_all_three_tiers(self):
        d = make_dash(job_rows(), pins=["j1", "j2"], current=["j1"], active=["j1"])
        d._action_done()
        d._write_pins.assert_called_once_with(["j2"])
        d._write_current.assert_called_once_with([])
        d._write_active.assert_called_once_with([])
        self.assertEqual((d.pins, d.current, d.active), (["j2"], [], []))
        self.assertEqual((d.pin_set, d.current_set, d.active_set),
                         ({"j2"}, set(), set()))
        self.assertEqual(d.flash_msg, "Marked 1 job(s) done, unpinned 1")
        d._rebuild_rows.assert_called_once_with()

    def test_only_the_files_that_change_are_written(self):
        d = make_dash(job_rows(), pins=["j1"], current=["j2"])
        d._action_done()
        d._write_pins.assert_called_once_with([])
        d._write_current.assert_not_called()
        d._write_active.assert_not_called()
        self.assertEqual(d.current, ["j2"])

    def test_unpinned_job_writes_no_tier_file(self):
        d = make_dash(job_rows(), pins=["j2"])
        d._action_done()
        d._write_pins.assert_not_called()
        self.assertEqual(d.pins, ["j2"])
        self.assertEqual(d.flash_msg, "Marked 1 job(s) done")

    def test_selection_unpins_only_the_pinned_ones(self):
        d = make_dash(job_rows(), selected=["j1", "j2"], pins=["j2"], current=["j2"])
        d._action_done()
        d._write_pins.assert_called_once_with([])
        d._write_current.assert_called_once_with([])
        self.assertEqual(d.flash_msg, "Marked 2 job(s) done, unpinned 1")

    def test_clearing_done_keeps_the_pin(self):
        d = make_dash(job_rows(), pins=["j1"], sidecar={"j1": {"done": True}})
        d._action_done()
        d._write_pins.assert_not_called()
        self.assertEqual(d.pins, ["j1"])
        self.assertEqual(d.flash_msg, "Cleared done on 1 job(s)")

    def chain_dash(self, sidecar=None):
        rows = [row(id="c1", name="Chain [1/2] a"), row(id="c2", name="Chain [2/2] b")]
        d = make_dash(rows, pins=["c1", "c2"], active=["c1", "c2"], sidecar=sidecar)
        d.jobs = [raw_job("c1", "Chain [1/2] a", "2026-01-01T05:00:00Z"),
                  raw_job("c2", "Chain [2/2] b", "2026-01-01T06:00:00Z")]
        return d

    def test_one_chain_step_done_keeps_the_chain_pinned(self):
        d = self.chain_dash()
        d._action_done()
        d._write_pins.assert_not_called()
        d._write_active.assert_not_called()
        self.assertEqual(d.pins, ["c1", "c2"])
        self.assertEqual(d.flash_msg, "Marked 1 job(s) done")

    def test_last_chain_step_done_unpins_the_whole_chain(self):
        d = self.chain_dash(sidecar={"c2": {"done": True}})
        d._action_done()
        d._write_pins.assert_called_once_with([])
        d._write_active.assert_called_once_with([])
        self.assertEqual((d.pins, d.active), ([], []))
        self.assertEqual(d.flash_msg, "Marked 1 job(s) done, unpinned 2")


class MenuAndKeyTests(unittest.TestCase):
    def test_entries_include_done(self):
        rows = {
            "job": row(),
            "chain": {"kind": dash.ROW_CHAIN_HEADER, "id": "chain:c",
                      "name": "c", "all_done": False},
            "jobgroup": {"kind": dash.ROW_JOBGROUP_HEADER, "id": "g", "name": "g"},
        }
        for name, r in rows.items():
            self.assertIn(DONE_ENTRY, dash.job_action_entries(r, 0), name)
        self.assertIn(DONE_ENTRY, dash.job_action_entries(row(), 2))

    def test_done_menu_method_exists(self):
        self.assertTrue(callable(getattr(dash.Dashboard, DONE_ENTRY[2])))

    def test_d_key_dispatches(self):
        d = make_dash(job_rows())
        d._action_done = mock.Mock()
        d._handle_key(ord("D"))
        d._action_done.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
