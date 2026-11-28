#!/usr/bin/env python3
"""Unit tests for the Jobs tab "hide done" button in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_hide_done.py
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
_env_patch = mock.patch.object(
    dash, "DASH_PREFS_FILE", Path(_tmp.name) / "prefs.json"
)


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp.cleanup()


def job(jid, state):
    return {"_id": jid, "state": state, "createdAt": "", "updatedAt": ""}


class Fake:
    _without_done = dash.Dashboard._without_done
    activity_map = {}
    sidecar = {"c": {"done": True}}
    hide_done = False


class HideDoneTests(unittest.TestCase):
    jobs = [job("a", "done"), job("b", "failed"), job("c", "failed")]

    def test_off_keeps_everything(self):
        f = Fake()
        self.assertEqual(f._without_done(self.jobs), self.jobs)

    def test_on_drops_done_state_and_done_flag(self):
        f = Fake()
        f.hide_done = True
        self.assertEqual([j["_id"] for j in f._without_done(self.jobs)], ["b"])

    def test_pref_round_trip(self):
        self.assertFalse(dash._load_hide_done())
        dash._save_hide_done(True)
        self.assertTrue(dash._load_hide_done())
        dash._save_hide_done(False)
        self.assertFalse(dash._load_hide_done())


if __name__ == "__main__":
    unittest.main()
