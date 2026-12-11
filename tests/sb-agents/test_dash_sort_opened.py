#!/usr/bin/env python3
"""Tests for the Jobs-tab `opened` sort: inside a tier the order is by last
opened time alone, never by state, and a queue counts as opened when the
most recently opened of its jobs was (the job it hangs off, the jobs parked
in it, the jobs of a chain it is running). A queue is placed by that time
alone: the pin, current or active mark of the job it hangs off does not hold
it above a job opened later.

Run directly:  python3 tests/sb-agents/test_dash_sort_opened.py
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


def stamp(hour):
    return f"2026-01-01T{hour:02d}:00:00.000000Z"


def job(jid, hour, state="done"):
    """A job made (and so last opened) at `hour`."""
    return {"_id": jid, "name": f"Job {jid}", "state": state,
            "createdAt": stamp(hour), "updatedAt": stamp(hour)}


def entry(qid, after, **kw):
    return {
        "id": qid, "after": [after], "backend": "claude", "category": "",
        "name": f"name {qid}", "prompt": f"prompt {qid}", "cwd": "/tmp",
        "group_id": "", "created": stamp(0), **kw,
    }


def order(rows):
    """Ids of the top-level job rows and queue headers, top to bottom."""
    return [
        r["id"] for r in rows
        if r["kind"] in (dash.ROW_JOB, dash.ROW_QUEUE_HEADER)
        and not r.get("indent")
    ]


def rows(jobs, sidecar=None, pins=(), sort_key="opened", **kw):
    return dash.prepare_rows(
        jobs, sidecar or {}, set(pins), sort_key=sort_key, **kw
    )


class OpenedSortTests(unittest.TestCase):
    def test_a_done_job_opened_later_goes_above_a_working_one(self):
        jobs = [job("w", 2, "working"), job("b", 1, "blocked"), job("d", 3)]
        for prioritize in (True, False):
            with self.subTest(prioritize=prioritize):
                got = order(rows(jobs, prioritize=prioritize))
                self.assertEqual(got, ["d", "w", "b"])

    def test_opening_a_job_moves_it_to_the_top(self):
        jobs = [job("w", 5, "working"), job("i", 4, "idle"), job("d", 1)]
        got = order(rows(jobs, {"d": {"opened_at": stamp(9)}}))
        self.assertEqual(got, ["d", "w", "i"])

    def test_tiers_still_lead_when_prioritized(self):
        jobs = [job("w", 2, "working"), job("old", 1), job("d", 3)]
        self.assertEqual(order(rows(jobs, pins={"old"})), ["old", "d", "w"])
        self.assertEqual(
            order(rows(jobs, pins={"old"}, prioritize=False)),
            ["d", "w", "old"],
        )

    def test_other_sorts_keep_live_jobs_first(self):
        jobs = [job("w", 2, "working"), job("d", 3)]
        for sort_key in ("date", "age", "mem", "run"):
            with self.subTest(sort=sort_key):
                self.assertEqual(order(rows(jobs, sort_key=sort_key)), ["w", "d"])

    def test_group_members_are_in_opened_order(self):
        jobs = [job("w", 2, "working"), job("d", 3), job("x", 1)]
        groups = [{"id": "g1", "name": "G", "jobs": ["w", "d"]}]
        got = [
            r["id"] for r in rows(jobs, groups=groups, expanded_groups={"g1"})
            if r["kind"] == dash.ROW_JOBGROUP_MEMBER
        ]
        self.assertEqual(got, ["d", "w"])


class OpenedSortQueueTests(unittest.TestCase):
    """The queue hangs off `r`, which is working."""

    def test_a_job_opened_after_the_queues_job_goes_above_the_queue(self):
        jobs = [job("r", 2, "working"), job("d", 3), job("old", 1)]
        queue = [entry("q1", "r")]
        for prioritize in (True, False):
            with self.subTest(prioritize=prioritize):
                got = order(rows(jobs, queue=queue, prioritize=prioritize))
                self.assertEqual(got, ["d", "queuehdr:r", "r", "old"])

    def test_a_folded_queue_sorts_the_same_way(self):
        jobs = [job("r", 2, "working"), job("d", 3), job("old", 1)]
        got = order(rows(
            jobs, queue=[entry("q1", "r")], collapsed_queues={"r"},
        ))
        self.assertEqual(got, ["d", "queuehdr:r", "old"])

    def test_a_queue_is_as_recent_as_its_newest_parked_job(self):
        # `p` is parked in the queue and was opened at 4, after `r` (2).
        jobs = [job("r", 2, "working"), job("p", 1, "idle"),
                job("x", 3), job("y", 5)]
        queue = [entry("q1", "r"), entry("h1", "queued:q1", job_id="p")]
        sidecar = {"p": {"opened_at": stamp(4)}}
        for prioritize in (True, False):
            with self.subTest(prioritize=prioritize):
                got = order(rows(jobs, sidecar, queue=queue,
                                 prioritize=prioritize))
                self.assertEqual(got, ["y", "queuehdr:r", "r", "x"])

    def test_a_parked_job_opened_earlier_changes_nothing(self):
        jobs = [job("r", 4, "working"), job("p", 1, "idle"),
                job("x", 3), job("y", 5)]
        queue = [entry("h1", "r", job_id="p")]
        got = order(rows(jobs, queue=queue))
        self.assertEqual(got, ["y", "queuehdr:r", "r", "x"])

    def test_a_queue_is_as_recent_as_the_jobs_of_its_running_chain(self):
        # The chain step `s` runs inside the queue and was opened at 4.
        step = {**job("s", 1, "working"), "name": "[C] Demo [1/2] First"}
        jobs = [job("r", 2), step, job("x", 3), job("y", 5)]
        chain = entry(
            "c1", "r", name="Demo", chain_path="/tmp/demo-prompt.md",
            chain_started=1.0, chain_category="C",
            chain_steps=["First", "Second"],
        )
        self.assertIn("c1", dash.queue_chain_clusters(
            [dash.enrich_job(step, {}, set())], [chain],
        ))
        sidecar = {"s": {"opened_at": stamp(4)}}
        got = order(rows(jobs, sidecar, queue=[chain]))
        self.assertEqual(got, ["y", "queuehdr:r", "r", "x"])

    def test_the_date_sort_is_not_changed_by_a_parked_job(self):
        jobs = [job("r", 2), job("p", 1, "idle"), job("x", 3)]
        queue = [entry("h1", "r", job_id="p")]
        sidecar = {"p": {"opened_at": stamp(9)}}
        got = order(rows(jobs, sidecar, queue=queue, sort_key="date",
                         prioritize=False))
        self.assertEqual(got, ["x", "queuehdr:r", "r"])


def kinds(rows):
    """Kind (or id, for a job or a queue header) of each top-level row."""
    return [
        r["id"] if r["kind"] in (dash.ROW_JOB, dash.ROW_QUEUE_HEADER)
        else r["kind"]
        for r in rows if not r.get("indent")
    ]


class OpenedSortMarkedQueueTests(unittest.TestCase):
    """The queue hangs off `r`, which is pinned, current or active."""

    MARKS = ("pins", "current_set", "active_set")

    def test_a_job_opened_later_goes_above_a_marked_queue(self):
        jobs = [job("r", 2, "working"), job("d", 3), job("old", 1)]
        queue = [entry("q1", "r")]
        for mark in self.MARKS:
            with self.subTest(mark=mark):
                got = order(rows(jobs, queue=queue, **{mark: {"r"}}))
                self.assertEqual(got, ["d", "queuehdr:r", "r", "old"])

    def test_a_folded_marked_queue_sorts_the_same_way(self):
        jobs = [job("r", 2, "working"), job("d", 3), job("old", 1)]
        got = order(rows(
            jobs, queue=[entry("q1", "r")], collapsed_queues={"r"},
            active_set={"r"},
        ))
        self.assertEqual(got, ["d", "queuehdr:r", "old"])

    def test_a_marked_queue_opened_last_leads_the_unmarked_jobs(self):
        jobs = [job("r", 5, "working"), job("d", 3), job("old", 1)]
        got = order(rows(jobs, queue=[entry("q1", "r")], pins={"r"}))
        self.assertEqual(got, ["queuehdr:r", "r", "d", "old"])

    def test_marked_jobs_without_a_queue_still_lead(self):
        jobs = [job("p", 1), job("r", 2, "working"), job("d", 3)]
        got = rows(jobs, queue=[entry("q1", "r")], pins={"p", "r"})
        self.assertEqual(order(got), ["p", "d", "queuehdr:r", "r"])
        # One line, under the pinned job: none around the queue.
        self.assertEqual(
            [k for k in kinds(got) if k != dash.ROW_BLOCK_END],
            ["p", dash.ROW_SEPARATOR, "d", "queuehdr:r", "r"],
        )

    def test_the_queue_header_keeps_its_mark(self):
        jobs = [job("r", 2, "working"), job("d", 3)]
        got = rows(jobs, queue=[entry("q1", "r")], active_set={"r"})
        header = next(r for r in got if r["kind"] == dash.ROW_QUEUE_HEADER)
        self.assertTrue(header["active"])

    def test_a_parked_job_opened_later_lifts_a_marked_queue(self):
        jobs = [job("r", 2, "working"), job("p", 1, "idle"),
                job("x", 3), job("y", 5)]
        queue = [entry("h1", "r", job_id="p")]
        sidecar = {"p": {"opened_at": stamp(4)}}
        got = order(rows(jobs, sidecar, queue=queue, pins={"r"}))
        self.assertEqual(got, ["y", "queuehdr:r", "r", "x"])

    def test_other_sorts_keep_a_marked_queue_in_its_tier(self):
        jobs = [job("r", 2), job("d", 3), job("old", 1)]
        queue = [entry("q1", "r")]
        for sort_key in ("date", "age", "name", "state", "manual"):
            with self.subTest(sort=sort_key):
                got = order(rows(jobs, queue=queue, pins={"r"},
                                 sort_key=sort_key))
                self.assertEqual(got[:2], ["queuehdr:r", "r"])

    def test_a_marked_group_keeps_the_queue_of_its_member(self):
        # `r` is in a pinned group: the group is what is pinned.
        jobs = [job("r", 2, "working"), job("m", 1), job("d", 3)]
        groups = [{"id": "g1", "name": "G", "jobs": ["r", "m"],
                   "pinned": True}]
        got = rows(jobs, queue=[entry("q1", "r")], groups=groups,
                   expanded_groups={"g1"})
        top = [r["id"] for r in got if not r.get("indent")
               and r["kind"] in (dash.ROW_JOB, dash.ROW_JOBGROUP_HEADER)]
        self.assertEqual(top, ["jobgroup:g1", "d"])


if __name__ == "__main__":
    unittest.main()
