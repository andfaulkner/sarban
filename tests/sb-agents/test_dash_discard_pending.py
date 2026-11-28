#!/usr/bin/env python3
"""x on a launch placeholder stuck in "starting" removes it.

Run directly:  python3 tests/sb-agents/test_dash_discard_pending.py
"""

import importlib.util
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


class TestDiscardPending(unittest.TestCase):
    def _shell(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        ph = dash.pending_launch_job("devin", "", "stuck", "p", "/tmp")
        other = {"_id": "real1", "state": "idle"}
        d.jobs = [ph, other]
        d._pending_launches = [{"job": ph}]
        d.selected = {ph["_id"]}
        d.flash_msg = ""
        d._rebuild_rows = mock.Mock()
        return d, ph

    def test_discard_removes_placeholder_and_launch(self):
        d, ph = self._shell()
        d._discard_pending_launch(ph["_id"])
        self.assertEqual([j["_id"] for j in d.jobs], ["real1"])
        self.assertEqual(d._pending_launches, [])
        self.assertNotIn(ph["_id"], d.selected)

    def test_x_key_on_pending_row_discards(self):
        d, ph = self._shell()
        d.tab = dash.TAB_JOBS
        d.rows = []
        d._cursor_row_id = lambda: ph["_id"]
        d._discard_pending_launch = mock.Mock()
        self.assertTrue(d._handle_key(ord("x")))
        d._discard_pending_launch.assert_called_once_with(ph["_id"])


if __name__ == "__main__":
    unittest.main()
