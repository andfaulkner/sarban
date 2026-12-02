#!/usr/bin/env python3
"""Unit tests for pending chain steps shown as 'queued' in the Jobs tab.

When a chain is running and has fewer launched steps than its total, the
missing steps appear as ROW_CHAIN_STEP rows with state ``queued`` and the
``_pending`` flag set.  Users cannot open or launch them.

Run directly:  python3 tests/sb-agents/test_dash_chain_pending.py
"""

import os

os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dash = _load("dash", "sb-agents-dash.py")
helper = dash._helper

_tmp = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp.name) / "prompt-history.json"),
})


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


def t(hour):
    return f"2026-01-01T{hour:02d}:00:00Z"


# A chain with 4 steps but only 2 launched (step 1 done, step 2 working).
S1 = job("s1", "Build [1/4] plan", t(1), state="done")
S2 = job("s2", "Build [2/4] code", t(2), state="working")
OTHER = job("o1", "Other job", t(5))
JOBS = [S1, S2, OTHER]
PENDING_NAMES = {"Build": ["plan", "code", "test", "deploy"]}


def rows_for(jobs=JOBS, pending_chain_names=None, expanded_chains=(),
             group_mode="none", **kw):
    kw.setdefault("sort_key", "date")
    return dash.prepare_rows(
        jobs, {}, set(),
        group_mode=group_mode,
        expanded_chains=set(expanded_chains),
        pending_chain_names=pending_chain_names or {},
        **kw,
    )


def ids(rows):
    return [r["id"] for r in rows if r["kind"] != dash.ROW_SEPARATOR]


def by_id(rows, rid):
    return next(r for r in rows if r.get("id") == rid)


class PendingChainStepTests(unittest.TestCase):
    def test_synthetic_entry_has_correct_fields(self):
        e = dash._pending_chain_step("Build", 3, 4, "test")
        self.assertEqual(e["id"], "chain_pending:Build:3")
        self.assertEqual(e["name"], "Build [3/4] test")
        self.assertEqual(e["state"], "queued")
        self.assertTrue(e["_pending"])
        self.assertEqual(e["_step_num"], 3)
        self.assertEqual(e["category"], "")
        self.assertFalse(e["pinned"])

    def test_synthetic_entry_name_matches_chain_pattern(self):
        e = dash._pending_chain_step("Build", 2, 5, "do stuff")
        m = helper.match_chain(e["name"])
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1).strip(), "Build")
        self.assertEqual(int(m.group(2)), 2)
        self.assertEqual(int(m.group(3)), 5)


class AugmentChainPendingTests(unittest.TestCase):
    def _cluster(self, steps, total):
        return {"name": "Build", "steps": steps, "total": total}

    def _step(self, num, state="done"):
        return {"_step_num": num, "state": state, "id": f"s{num}",
                "name": f"Build [{num}/4] step{num}",
                "created": "", "updated": "", "date_display": "",
                "age": "", "category": "", "pinned": False}

    def test_no_pending_when_all_steps_present(self):
        cl = self._cluster([self._step(i) for i in range(1, 5)], 4)
        result = dash._augment_chain_pending(cl, PENDING_NAMES)
        self.assertEqual(len(result), 4)
        self.assertFalse(any(s.get("_pending") for s in result))

    def test_no_pending_when_all_terminal(self):
        cl = self._cluster([self._step(1, "done"), self._step(2, "failed")], 4)
        result = dash._augment_chain_pending(cl, PENDING_NAMES)
        self.assertEqual(len(result), 2)

    def test_pending_added_when_running(self):
        cl = self._cluster(
            [self._step(1, "done"), self._step(2, "working")], 4)
        result = dash._augment_chain_pending(cl, PENDING_NAMES)
        self.assertEqual(len(result), 4)
        pending = [s for s in result if s.get("_pending")]
        self.assertEqual(len(pending), 2)
        self.assertEqual(pending[0]["_step_num"], 3)
        self.assertEqual(pending[1]["_step_num"], 4)
        self.assertEqual(pending[0]["state"], "queued")
        self.assertEqual(pending[1]["state"], "queued")

    def test_pending_uses_names_from_lookup(self):
        cl = self._cluster([self._step(1, "working")], 4)
        result = dash._augment_chain_pending(cl, PENDING_NAMES)
        pending = [s for s in result if s.get("_pending")]
        self.assertEqual(pending[0]["name"], "Build [2/4] code")
        self.assertEqual(pending[1]["name"], "Build [3/4] test")
        self.assertEqual(pending[2]["name"], "Build [4/4] deploy")

    def test_pending_falls_back_to_step_n(self):
        cl = self._cluster([self._step(1, "working")], 4)
        result = dash._augment_chain_pending(cl, {})
        pending = [s for s in result if s.get("_pending")]
        self.assertEqual(pending[0]["name"], "Build [2/4] step-2")

    def test_no_pending_when_empty_steps(self):
        cl = self._cluster([], 4)
        result = dash._augment_chain_pending(cl, PENDING_NAMES)
        self.assertEqual(len(result), 0)


class ChainHeaderPendingTests(unittest.TestCase):
    def _cluster(self):
        return {
            "name": "Build",
            "total": 4,
            "steps": [
                {"_step_num": 1, "state": "done", "id": "s1",
                 "name": "Build [1/4] plan", "created": t(1), "updated": t(1),
                 "date_display": "", "age": "", "category": "C",
                 "pinned": False, "run_secs": 10, "mem_kb": None,
                 "active": False, "current": False, "done": True},
                {"_step_num": 2, "state": "working", "id": "s2",
                 "name": "Build [2/4] code", "created": t(2), "updated": t(2),
                 "date_display": "", "age": "", "category": "C",
                 "pinned": False, "run_secs": 5, "mem_kb": None,
                 "active": False, "current": False, "done": False},
            ],
        }

    def test_header_counts_include_pending(self):
        cl = self._cluster()
        header = dash._chain_header_row("Build", cl, set(),
                                        pending_chain_names=PENDING_NAMES)
        self.assertEqual(header["step_count"], 4)
        self.assertIn("queued", header["summary"])
        self.assertEqual(header["pending_count"], 2)

    def test_step_ids_exclude_pending(self):
        cl = self._cluster()
        header = dash._chain_header_row("Build", cl, set(),
                                        pending_chain_names=PENDING_NAMES)
        self.assertEqual(header["step_ids"], ["s1", "s2"])
        for sid in header["step_ids"]:
            self.assertFalse(sid.startswith("chain_pending:"))

    def test_all_done_false_with_pending(self):
        cl = self._cluster()
        header = dash._chain_header_row("Build", cl, set(),
                                        pending_chain_names=PENDING_NAMES)
        self.assertFalse(header["all_done"])

    def test_all_steps_on_header_popped_by_helper(self):
        cl = self._cluster()
        header = dash._chain_header_row("Build", cl, set(),
                                        pending_chain_names=PENDING_NAMES)
        all_steps = dash._pop_all_steps(header)
        self.assertEqual(len(all_steps), 4)
        self.assertFalse(all_steps[0].get("_pending"))
        self.assertFalse(all_steps[1].get("_pending"))
        self.assertTrue(all_steps[2].get("_pending"))
        self.assertTrue(all_steps[3].get("_pending"))
        self.assertNotIn("_all_steps", header)


class PrepareRowsPendingTests(unittest.TestCase):
    def test_expanded_chain_shows_pending_steps(self):
        rows = rows_for(
            pending_chain_names=PENDING_NAMES,
            expanded_chains={"Build"},
        )
        chain_steps = [r for r in rows if r["kind"] == dash.ROW_CHAIN_STEP]
        self.assertEqual(len(chain_steps), 4)
        pending = [r for r in chain_steps if r.get("_pending")]
        self.assertEqual(len(pending), 2)
        self.assertEqual(pending[0]["state"], "queued")
        self.assertEqual(pending[1]["state"], "queued")

    def test_collapsed_chain_hides_pending_steps(self):
        rows = rows_for(pending_chain_names=PENDING_NAMES)
        chain_steps = [r for r in rows if r["kind"] == dash.ROW_CHAIN_STEP]
        self.assertEqual(len(chain_steps), 0)

    def test_pending_step_ids_not_in_header_step_ids(self):
        rows = rows_for(pending_chain_names=PENDING_NAMES)
        header = next(r for r in rows if r["kind"] == dash.ROW_CHAIN_HEADER)
        for sid in header["step_ids"]:
            self.assertFalse(sid.startswith("chain_pending:"))

    def test_header_summary_includes_queued(self):
        rows = rows_for(pending_chain_names=PENDING_NAMES)
        header = next(r for r in rows if r["kind"] == dash.ROW_CHAIN_HEADER)
        self.assertIn("queued", header["summary"])

    def test_pending_uses_fallback_names_without_lookup(self):
        rows = rows_for(
            pending_chain_names={},
            expanded_chains={"Build"},
        )
        chain_steps = [r for r in rows if r["kind"] == dash.ROW_CHAIN_STEP]
        self.assertEqual(len(chain_steps), 4)
        pending = [r for r in chain_steps if r.get("_pending")]
        self.assertEqual(len(pending), 2)
        self.assertIn("step-3", pending[0]["name"])
        self.assertIn("step-4", pending[1]["name"])

    def test_chain_grouping_shows_pending(self):
        rows = rows_for(
            pending_chain_names=PENDING_NAMES,
            expanded_chains={"Build"},
            group_mode="chain",
        )
        chain_steps = [r for r in rows if r["kind"] == dash.ROW_CHAIN_STEP]
        pending = [r for r in chain_steps if r.get("_pending")]
        self.assertEqual(len(pending), 2)

    def test_completed_chain_no_pending(self):
        s1 = job("s1", "Done [1/2] alpha", t(1), state="done")
        s2 = job("s2", "Done [2/2] beta", t(2), state="done")
        rows = rows_for(
            jobs=[s1, s2, OTHER],
            pending_chain_names={"Done": ["alpha", "beta"]},
            expanded_chains={"Done"},
        )
        chain_steps = [r for r in rows if r["kind"] == dash.ROW_CHAIN_STEP]
        self.assertEqual(len(chain_steps), 2)
        self.assertFalse(any(r.get("_pending") for r in chain_steps))


class ActionEntriesPendingTests(unittest.TestCase):
    def test_pending_step_has_minimal_actions(self):
        row = {
            "kind": dash.ROW_CHAIN_STEP, "_pending": True,
            "id": "chain_pending:Build:3", "name": "Build [3/4] test",
        }
        entries = dash.job_action_entries(row, 0)
        self.assertEqual(len(entries), 1)
        self.assertIn("hasn't started", entries[0][0])


if __name__ == "__main__":
    unittest.main()
