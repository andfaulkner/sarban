#!/usr/bin/env python3
"""p / c / ! on a queue header act on the job the queue hangs off.

Run directly:  python3 tests/sb-agents/test_dash_queue_pin.py
"""

import importlib.util
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tq = _load("test_dash_queue", TESTS_DIR / "test_dash_queue.py")
dash, helper, entry = tq.dash, tq.helper, tq.entry


def setUpModule():
    tq.setUpModule()


def tearDownModule():
    tq.tearDownModule()


class QueueHeaderMarkTests(tq.DashBase):
    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [entry("q1", after="j1", name="Next")])
        self.d.reload()

    def on_header(self):
        self.d.goto(dash.ROW_QUEUE_HEADER, parent_id="j1")

    def test_pin_toggles_parent_job(self):
        self.on_header()
        self.d._action_pin()
        self.assertIn("j1", self.d.pin_set)
        self.assertNotIn("queuehdr:j1", self.d.pin_set)
        self.on_header()
        self.d._action_pin()
        self.assertNotIn("j1", self.d.pin_set)

    def test_current_and_active(self):
        self.on_header()
        self.d._action_current()
        self.assertIn("j1", self.d.current_set)
        self.on_header()
        self.d._action_active()
        self.assertIn("j1", self.d.active_set)
        self.assertNotIn("j1", self.d.pin_set)


class QueueHeaderGlyphTests(tq.DashBase):
    """The queue header row shows pin/current/active glyphs."""

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [entry("q1", after="j1", name="Next")])

    def _header_row(self):
        self.d.reload()
        for r in self.d.rows:
            if r["kind"] == dash.ROW_QUEUE_HEADER and r.get("parent_id") == "j1":
                return r
        self.fail("queue header not found")

    def test_pinned_header_has_glyph(self):
        self.d._write_pins(["j1"])
        row = self._header_row()
        self.assertTrue(row["pinned"])
        self.assertEqual(dash.tier_glyph(row), "📌")

    def test_current_header_has_glyph(self):
        self.d._write_current(["j1"])
        row = self._header_row()
        self.assertTrue(row["current"])
        self.assertEqual(dash.tier_glyph(row), "🔥")

    def test_active_header_has_glyph(self):
        self.d._write_active(["j1"])
        row = self._header_row()
        self.assertTrue(row["active"])
        self.assertEqual(dash.tier_glyph(row), "⭐")

    def test_unpinned_header_blank_glyph(self):
        row = self._header_row()
        self.assertFalse(row["pinned"])
        self.assertFalse(row["current"])
        self.assertFalse(row.get("active"))
        self.assertEqual(dash.tier_glyph(row).strip(), "")

    def test_plain_render_shows_pin_glyph(self):
        self.d._write_pins(["j1"])
        row = self._header_row()
        plain = dash.format_row_plain(row, hidden=set())
        self.assertIn("📌", plain)

    def test_plain_render_shows_current_glyph(self):
        self.d._write_current(["j1"])
        row = self._header_row()
        plain = dash.format_row_plain(row, hidden=set())
        self.assertIn("🔥", plain)


class QueueMarkOpenedSortTests(tq.DashBase):
    """Under the opened sort a mark on a queue moves it into its tier,
    just like every other sort. j1 (the queue's job) was opened before
    j2 and j3."""

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [entry("q1", after="j1", name="Next")])
        self.d.reload()

    def sort_by(self, key):
        self.d.sort_idx = dash.SORT_MODES.index(key)
        self.d._rebuild_rows()

    def top_level(self):
        return [
            r["id"] for r in self.d.rows
            if r["kind"] in (dash.ROW_JOB, dash.ROW_QUEUE_HEADER)
            and not r.get("indent")
        ]

    def mark_header(self, action):
        self.d.goto(dash.ROW_QUEUE_HEADER, parent_id="j1")
        getattr(self.d, action)()

    def test_each_mark_moves_the_queue_to_the_top(self):
        self.sort_by("opened")
        before = self.top_level()
        self.assertEqual(before, ["j3", "j2", "queuehdr:j1", "j1"])
        for action, held in (("_action_pin", "pin_set"),
                             ("_action_current", "current_set"),
                             ("_action_active", "active_set")):
            with self.subTest(action=action):
                self.d._apply_state(pins=[], current=[], active=[])
                self.mark_header(action)
                self.assertIn("j1", getattr(self.d, held))
                self.assertEqual(self.top_level()[0], "queuehdr:j1")

    def test_tier_up_moves_the_queue(self):
        self.sort_by("opened")
        self.d._write_current(["j1"])
        self.d._apply_state(current=["j1"])
        self.d.goto(dash.ROW_QUEUE_HEADER, parent_id="j1")
        self.d._action_tier(1)
        self.assertIn("j1", self.d.active_set)
        self.assertEqual(self.top_level()[0], "queuehdr:j1")

    def test_a_folded_queue_moves_too(self):
        self.sort_by("opened")
        self.d.collapsed_queues = {"j1"}
        self.d._rebuild_rows()
        self.mark_header("_action_active")
        self.assertEqual(self.top_level()[0], "queuehdr:j1")

    def test_taking_the_mark_off_moves_it_back(self):
        self.sort_by("opened")
        self.mark_header("_action_active")
        self.assertEqual(self.top_level()[0], "queuehdr:j1")
        self.mark_header("_action_active")
        self.assertNotIn("j1", self.d.active_set)
        top = self.top_level()
        self.assertEqual(top[-2:], ["queuehdr:j1", "j1"])

    def test_a_job_with_no_queue_still_moves(self):
        self.sort_by("opened")
        self.d.goto(dash.ROW_JOB, id="j2")
        self.d._action_pin()
        self.assertEqual(self.top_level()[0], "j2")
        self.assertIn("moved to top", self.d.flash_msg)

    def test_date_sort_moves_the_queue_too(self):
        self.sort_by("date")
        self.mark_header("_action_pin")
        self.assertEqual(self.top_level()[:2], ["queuehdr:j1", "j1"])

    def test_no_tier_when_not_prioritized(self):
        self.sort_by("opened")
        self.d.prioritize = False
        self.d._rebuild_rows()
        before = self.top_level()
        self.mark_header("_action_pin")
        self.assertEqual(self.top_level(), before)


if __name__ == "__main__":
    unittest.main()
