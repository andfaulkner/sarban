#!/usr/bin/env python3
"""Unit tests for < / > (and Ctrl-↑/↓) job moves (manual sort) in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_move.py
"""

import curses
import importlib.util
import json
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

_tmp_links = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_links.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp_links.name) / "prompt-history.json"),
})


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp_links.cleanup()


def job(jid, name, created, state="done"):
    return {
        "_id": jid, "name": name, "state": state,
        "createdAt": created, "updatedAt": created,
    }


class FakeScr:
    def getmaxyx(self):
        return (30, 100)


class RealDash(dash.Dashboard):
    """Dashboard over a real temp jobs dir so reload() runs for real."""

    def __init__(self, jobs_dir, sort_idx=0):
        self.scr = FakeScr()
        self.jobs_dir = jobs_dir
        self.sidecar_path = jobs_dir / "sidecar.json"
        self.pins = []
        self.pin_set = set()
        self.current = []
        self.current_set = set()
        self.mem_map = {}
        self.sort_idx = sort_idx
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

    def ids(self):
        return [r["id"] for r in self.rows if r["kind"] != dash.ROW_SEPARATOR]


def write_job(jobs_dir, j):
    d = jobs_dir / j["_id"]
    d.mkdir(exist_ok=True)
    state = {k: v for k, v in j.items() if k != "_id"}
    (d / "state.json").write_text(json.dumps(state))


class MoveBase(unittest.TestCase):
    JOBS = [
        job("j1", "One", "2026-01-01T01:00:00Z"),
        job("j2", "Two", "2026-01-01T02:00:00Z"),
        job("j3", "Three", "2026-01-01T03:00:00Z"),
        job("p1", "Pinned", "2026-01-01T04:00:00Z"),
        job("cur1", "Current", "2026-01-01T05:00:00Z"),
    ]
    PINS = ["p1", "cur1"]
    CURRENT = ["cur1"]
    GROUPS = []

    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.prefs = base / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs
        self.jobs_dir = base / "jobs"
        self.jobs_dir.mkdir()
        for j in self.JOBS:
            write_job(self.jobs_dir, j)
        (self.jobs_dir / "pins.json").write_text(json.dumps(self.PINS))
        (self.jobs_dir / "current.json").write_text(json.dumps(self.CURRENT))
        if self.GROUPS:
            (self.jobs_dir / "groups.json").write_text(json.dumps(self.GROUPS))
        self.d = RealDash(self.jobs_dir)

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    @property
    def order_file(self):
        return self.jobs_dir / "order.json"

    def order(self):
        return json.loads(self.order_file.read_text())


class DecodeTests(unittest.TestCase):
    def test_csi_arrows(self):
        dec = dash.Dashboard.decode_csi_arrow
        self.assertEqual(dec("[1;5A"), dash.KEY_MOVE_UP)
        self.assertEqual(dec("[1;5B"), dash.KEY_MOVE_DOWN)
        self.assertIsNone(dec("[1;9A"))
        self.assertEqual(dec("[1;2A"), curses.KEY_SR)
        self.assertEqual(dec("[1;2B"), curses.KEY_SF)
        self.assertIsNone(dec("[1;3A"))
        self.assertIsNone(dec("[1;5C"))

    def test_translate_move_key(self):
        tr = dash.Dashboard.translate_move_key
        names = {600: b"kUP5", 601: b"kDN5", 602: b"kUP3"}
        with mock.patch.object(curses, "keyname", side_effect=names.__getitem__):
            self.assertEqual(tr(600), dash.KEY_MOVE_UP)
            self.assertEqual(tr(601), dash.KEY_MOVE_DOWN)
            self.assertEqual(tr(602), 602)
        with mock.patch.object(curses, "keyname") as keyname:
            self.assertEqual(tr(ord("j")), ord("j"))
            keyname.assert_not_called()

    def _dash(self, tab):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.tab = tab
        d.rows = []
        d.selected = set()
        d.flash_msg = ""
        d._action_move = mock.Mock()
        return d

    def test_jobs_tab_dispatch(self):
        d = self._dash(dash.TAB_JOBS)
        d._handle_key(dash.KEY_MOVE_UP)
        d._action_move.assert_called_once_with(-1)
        d._handle_key(dash.KEY_MOVE_DOWN)
        d._action_move.assert_called_with(1)

    def test_prs_tab_ignores_move(self):
        d = self._dash(dash.TAB_PRS)
        d._handle_key(dash.KEY_MOVE_UP)
        d._action_move.assert_not_called()


class ManualSortTests(unittest.TestCase):
    @staticmethod
    def e(jid, created, **kw):
        return {
            "id": jid, "created": created, "active": False, "current": False, "pinned": False,
            "state": "done", **kw,
        }

    def test_new_jobs_top_of_tier(self):
        items = [self.e("a", "1"), self.e("b", "2"), self.e("c", "3")]
        out = dash._sort_enriched(items, "manual", ["b", "a"])
        self.assertEqual([x["id"] for x in out], ["c", "b", "a"])

    def test_pinned_stays_above(self):
        items = [self.e("a", "1"), self.e("b", "2", pinned=True), self.e("c", "3")]
        out = dash._sort_enriched(items, "manual", ["b", "a"])
        self.assertEqual([x["id"] for x in out], ["b", "c", "a"])


class MoveTests(MoveBase):
    def test_angle_keys_move_like_ctrl_arrows(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        d._handle_key(ord("<"))
        self.assertEqual(d.ids(), ["cur1", "p1", "j2", "j3", "j1"])
        self.assertEqual(d.rows[d.cursor]["id"], "j2")
        d._handle_key(ord(">"))
        self.assertEqual(d.ids(), ["cur1", "p1", "j3", "j2", "j1"])
        d._handle_key(dash.KEY_MOVE_UP)
        self.assertEqual(d.ids(), ["cur1", "p1", "j2", "j3", "j1"])

    def test_move_up_switches_to_manual(self):
        d = self.d
        self.assertEqual(d.ids(), ["cur1", "p1", "j3", "j2", "j1"])
        d.goto(dash.ROW_JOB, id="j2")
        d._handle_key(dash.KEY_MOVE_UP)
        self.assertEqual(d.ids(), ["cur1", "p1", "j2", "j3", "j1"])
        order = self.order()
        self.assertLess(order.index("j2"), order.index("j3"))
        self.assertEqual(dash._load_view_mode()[0], "manual")
        self.assertEqual(d.rows[d.cursor]["id"], "j2")
        self.assertIn("manual", d.flash_msg)

    def test_move_up_stops_at_tier_edge(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        d._action_move(-1)
        d._action_move(-1)
        self.assertEqual(d.ids(), ["cur1", "p1", "j2", "j3", "j1"])
        self.assertEqual(d.flash_msg, "Standard jobs stay below pinned ones")
        self.assertEqual(d.rows[d.cursor]["id"], "j2")

    def test_pinned_and_current_cannot_cross_tiers(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="p1")
        d._action_move(1)
        self.assertFalse(self.order_file.exists())
        self.assertEqual(d.flash_msg, "Pinned jobs stay above standard ones")
        d.goto(dash.ROW_JOB, id="cur1")
        d._action_move(1)
        self.assertFalse(self.order_file.exists())
        self.assertEqual(d.flash_msg, "Current jobs stay above pinned ones")
        self.assertEqual(d.ids(), ["cur1", "p1", "j3", "j2", "j1"])

    def test_top_edge(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="cur1")
        d._action_move(-1)
        self.assertEqual(d.flash_msg, "Already at the top")

    def test_selection_blocks_move(self):
        d = self.d
        d.selected = {"j1"}
        d.goto(dash.ROW_JOB, id="j2")
        d._action_move(-1)
        self.assertIn("deselect", d.flash_msg)
        self.assertFalse(self.order_file.exists())

    def test_persists_across_restart_and_new_job_on_top(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        d._action_move(-1)
        sort_key, _ = dash._load_view_mode()
        fresh = RealDash(self.jobs_dir, sort_idx=dash.SORT_MODES.index(sort_key))
        self.assertEqual(fresh.ids(), ["cur1", "p1", "j2", "j3", "j1"])
        write_job(self.jobs_dir, job("j9", "Nine", "2026-01-01T09:00:00Z"))
        fresh.reload()
        self.assertEqual(
            fresh.ids(), ["cur1", "p1", "j9", "j2", "j3", "j1"]
        )


class ChainMoveTests(MoveBase):
    JOBS = MoveBase.JOBS[:3] + [
        job("c1", "Chain [1/2] a", "2026-01-01T06:00:00Z"),
        job("c2", "Chain [2/2] b", "2026-01-01T07:00:00Z"),
    ]
    PINS = []
    CURRENT = []

    def test_chain_header_moves_as_block(self):
        d = self.d
        d.goto(dash.ROW_CHAIN_HEADER)
        d._action_move(1)
        order = self.order()
        self.assertEqual(order, ["j3", "c1", "c2", "j2", "j1"])
        self.assertEqual(
            [r["kind"] for r in d.rows][:3],
            [dash.ROW_JOB, dash.ROW_CHAIN_HEADER, dash.ROW_JOB],
        )

    def test_chain_step_not_movable(self):
        d = self.d
        d.expanded_chains = {"Chain"}
        d._rebuild_rows()
        d.goto(dash.ROW_CHAIN_STEP, id="c1")
        d._action_move(1)
        self.assertEqual(d.flash_msg, "Chain steps keep their step order")
        self.assertFalse(self.order_file.exists())


class GroupMoveTests(MoveBase):
    JOBS = [
        job("j1", "One", "2026-01-01T01:00:00Z"),
        job("j2", "Two", "2026-01-01T02:00:00Z"),
        job("j3", "Three", "2026-01-01T03:00:00Z"),
        job("j4", "Four", "2026-01-01T04:00:00Z"),
    ]
    PINS = []
    CURRENT = []
    GROUPS = [{
        "id": "g1", "name": "Grp", "created": "2026-01-01T00:00:00.000Z",
        "jobs": ["j2", "j4"],
    }]

    def setUp(self):
        super().setUp()
        self.d.expanded_groups = {"g1"}
        self.d._rebuild_rows()

    def test_member_moves_inside_group_only(self):
        d = self.d
        self.assertEqual(d.ids(), ["jobgroup:g1", "j4", "j2", "j3", "j1"])
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        d._action_move(-1)
        self.assertEqual(d.ids(), ["jobgroup:g1", "j2", "j4", "j3", "j1"])
        self.assertEqual(d.rows[d.cursor]["id"], "j2")
        before = self.order()
        d._action_move(-1)
        self.assertEqual(d.flash_msg, "Jobs stay inside their group")
        self.assertEqual(d.ids(), ["jobgroup:g1", "j2", "j4", "j3", "j1"])
        self.assertEqual(self.order(), before)

    def test_group_header_moves_all_members(self):
        d = self.d
        d.goto(dash.ROW_JOBGROUP_HEADER)
        d._action_move(1)
        self.assertEqual(d.ids(), ["j3", "jobgroup:g1", "j4", "j2", "j1"])
        order = self.order()
        self.assertEqual(
            sorted(order.index(i) for i in ("j4", "j2")),
            [order.index("j3") + 1, order.index("j3") + 2],
        )


helper = dash._helper


def queue_entry(qid, after, **kw):
    return {
        "id": qid, "after": [after] if isinstance(after, str) else list(after),
        "backend": "claude", "category": "", "name": f"name {qid}",
        "prompt": f"prompt {qid}", "cwd": "/tmp", "group_id": "",
        "created": "2026-01-01T00:00:00.000Z", **kw,
    }


class QueueBypassMoveTests(MoveBase):
    """Jobs that aren't in a queue can move past queue headers."""

    JOBS = [
        job("j1", "One", "2026-01-01T01:00:00Z"),
        job("j2", "Two", "2026-01-01T02:00:00Z"),
        job("j3", "Three", "2026-01-01T03:00:00Z"),
    ]
    PINS = []
    CURRENT = []

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            queue_entry("q1", after="j2", name="Queued step"),
        ])
        self._watcher = mock.patch.object(helper, "ensure_queue_watcher")
        self._watcher.start()
        self.d.reload()

    def tearDown(self):
        self._watcher.stop()
        super().tearDown()

    def test_move_down_past_queue(self):
        d = self.d
        # Default sort is newest first: j3, [queue header for j2], j2, q1, j1.
        d.goto(dash.ROW_JOB, id="j3")
        d._action_move(1)
        order = self.order()
        self.assertLess(order.index("j2"), order.index("j3"))
        self.assertEqual(d.rows[d.cursor]["id"], "j3")
        self.assertIn("Moved down", d.flash_msg)

    def test_move_up_past_queue(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j1")
        d._action_move(-1)
        order = self.order()
        self.assertLess(order.index("j1"), order.index("j2"))
        self.assertEqual(d.rows[d.cursor]["id"], "j1")

    def test_tier_check_uses_queue_parent_tier(self):
        """A standard job can't move past a collapsed queue whose parent is
        pinned. When a queue is collapsed, only the header shows (the parent
        job's row is hidden) and the header carries pinned=False. The fix
        resolves the parent's actual tier from pin_set."""
        (self.jobs_dir / "pins.json").write_text(json.dumps(["j2"]))
        self.d.collapsed_queues = {"j2"}
        self.d.reload()
        d = self.d
        # Collapsed queue header sits above j3 and j1 (standard). The
        # separator that _insert_tier_separators would put between pinned
        # and standard is not there because the queue header does not set
        # a tier. So j3 scanning up hits the header directly.
        d.goto(dash.ROW_JOB, id="j3")
        before = d.ids()
        d._action_move(-1)
        self.assertEqual(d.flash_msg, "Standard jobs stay below pinned ones")
        self.assertFalse(self.order_file.exists())
        self.assertEqual(d.ids(), before)


if __name__ == "__main__":
    unittest.main()
