#!/usr/bin/env python3
"""Tests for the Jobs-tab sort tiebreak: jobs that tie on the chosen sort
(no memory, same category, same name, same state) are listed newest-opened
first, never in the order their folders happen to be read.

Run directly:  python3 tests/sb-agents/test_dash_sort_tiebreak.py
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


def job(jid, created, name="Same name", state="done"):
    return {"_id": jid, "name": name, "state": state,
            "createdAt": created, "updatedAt": created}


A = job("a", "2026-01-01T01:00:00Z")
B = job("b", "2026-01-01T02:00:00Z")
C = job("c", "2026-01-01T03:00:00Z")
D = job("d", "2026-01-01T04:00:00Z")
E = job("e", "2026-01-01T05:00:00Z")
# Deliberately not in any sorted order, like folders read from disk.
JOBS = [D, A, E, B, C]
# `a` and `c` were opened after they were made; the rest count from creation.
SIDECAR = {
    "a": {"opened_at": "2026-01-01T09:00:00.000000Z"},
    "c": {"opened_at": "2026-01-01T06:00:00.000000Z"},
}
BY_OPENED = ["a", "c", "e", "d", "b"]


def ids(rows):
    return [r["id"] for r in rows if r.get("kind") == dash.ROW_JOB]


def rows(sort_key, jobs=JOBS, **kw):
    return dash.prepare_rows(jobs, SIDECAR, set(), sort_key=sort_key, **kw)


class SortTiebreakTests(unittest.TestCase):
    def test_tied_jobs_are_newest_opened_first(self):
        # No job has memory or a category, and all share a name and a state.
        for sort_key in ("mem", "run", "category", "name", "state"):
            for prioritize in (True, False):
                with self.subTest(sort=sort_key, prioritize=prioritize):
                    self.assertEqual(
                        ids(rows(sort_key, prioritize=prioritize)), BY_OPENED,
                    )

    def test_input_order_does_not_matter(self):
        for sort_key in ("mem", "category", "name"):
            with self.subTest(sort=sort_key):
                self.assertEqual(
                    ids(rows(sort_key, jobs=list(reversed(JOBS)))), BY_OPENED,
                )

    def test_the_chosen_sort_still_comes_first(self):
        got = ids(rows("mem", mem_map={"b": 500, "d": 900}))
        self.assertEqual(got, ["d", "b", "a", "c", "e"])

    def test_same_created_time_falls_back_to_opened(self):
        twins = [job("x", "2026-01-01T01:00:00Z"), job("a", "2026-01-01T01:00:00Z")]
        for jobs in (twins, list(reversed(twins))):
            self.assertEqual(ids(rows("date", jobs=jobs)), ["a", "x"])

    def test_memory_view_orders_each_state_section_by_opened(self):
        # sort: mem, group: state, flat (the saved "Memory" view).
        working = job("w", "2026-01-01T00:30:00Z", state="working")
        got = ids(rows(
            "mem", jobs=JOBS + [working],
            group_mode=dash.effective_group_mode("state", True),
            cluster_groups=False, prioritize=False,
        ))
        self.assertEqual(got, ["w"] + BY_OPENED)

    def test_pinned_tier_still_leads_when_prioritized(self):
        got = dash.prepare_rows(JOBS, SIDECAR, {"b"}, sort_key="mem")
        self.assertEqual(ids(got), ["b", "a", "c", "e", "d"])


if __name__ == "__main__":
    unittest.main()
