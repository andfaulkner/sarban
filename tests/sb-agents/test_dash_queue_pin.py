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


if __name__ == "__main__":
    unittest.main()
