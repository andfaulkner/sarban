#!/usr/bin/env python3
"""Tests for the Jobs-tab ⇅ button: prioritize off = plain sort only.

Run directly:  python3 tests/sb-agents/test_dash_prioritize.py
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
_env = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
    "SB_AGENTS_DASH_PREFS": str(Path(_tmp.name) / "prefs.json"),
})


def setUpModule():
    _env.start()


def tearDownModule():
    _env.stop()
    _tmp.cleanup()


def job(jid, name, created):
    return {"_id": jid, "name": name, "state": "done",
            "createdAt": created, "updatedAt": created}


def ids(rows):
    return [r["id"] for r in rows if r.get("kind") == dash.ROW_JOB]


class PrioritizeTests(unittest.TestCase):
    jobs = [
        job("aaaaaaaa1", "alpha", "2026-01-03T00:00:00Z"),
        job("bbbbbbbb2", "bravo", "2026-01-02T00:00:00Z"),
        job("cccccccc3", "charlie", "2026-01-01T00:00:00Z"),
    ]

    def rows(self, **kw):
        return dash.prepare_rows(
            self.jobs, {}, set(), sort_key="name", **kw
        )

    def test_pinned_first_by_default(self):
        got = ids(self.rows(current_set={"cccccccc3"}))
        self.assertEqual(got[0], "cccccccc3")

    def test_off_sorts_plainly(self):
        got = ids(self.rows(current_set={"cccccccc3"}, prioritize=False))
        self.assertEqual(got, ["aaaaaaaa1", "bbbbbbbb2", "cccccccc3"])

    def test_off_has_no_tier_separators(self):
        kw = {"current_set": {"cccccccc3"}}
        on = self.rows(**kw)
        off = self.rows(prioritize=False, **kw)
        self.assertTrue(any(r["kind"] == dash.ROW_SEPARATOR for r in on))
        self.assertFalse(any(r["kind"] == dash.ROW_SEPARATOR for r in off))

    def test_pref_default_and_bad_value(self):
        self.assertTrue(dash._load_prioritize({}))
        self.assertTrue(dash._load_prioritize({"prioritize": "x"}))
        self.assertFalse(dash._load_prioritize({"prioritize": False}))

    def test_toggle_saves_pref(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.prioritize = True
        d.selected = set()
        d._rebuild_rows = lambda: None
        prefs = Path(_tmp.name) / "prefs.json"
        with mock.patch.object(dash, "DASH_PREFS_FILE", prefs):
            d._toggle_prioritize()
            self.assertFalse(d.prioritize)
            self.assertFalse(dash._load_prioritize())


if __name__ == "__main__":
    unittest.main()
