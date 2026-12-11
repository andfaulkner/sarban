#!/usr/bin/env python3
"""Unit tests for "a queue is a straight line" in scripts/sb-agents-helper.py
and for < / > on a queued row.

A queue used to fork: A on a row that already had a step behind it left two
steps waiting behind the same one. The Jobs tab still drew one flat list, so
< / > (which went by the hidden tree) skipped rows and said "already last"
in the middle of the list, and forked steps would have started together.

Now every step waits behind the row listed above it:
- read_queue and write_queue straighten what they read / store
  (straighten_queue), so an old forked queue.json becomes the list it was
  shown as;
- enqueue gives a new step its place (_place_in_line): the end of the queue
  when queued on a job, right below the row when queued on a queued row;
- move_queue_entry trades places with the row listed next to it.

Q (park) made the same hidden levels: the parked job went behind the row
listed last, one level down from steps queued on the job itself, and its own
steps went a level below that. ParkTests and JobsTabParkTests cover a park,
and a queue.json written by one before this rule.

Run directly:  python3 tests/sb-agents/test_dash_queue_reorder.py
"""

import importlib.util
import json
import random
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# The queue tests' temp-dir dashboard and the dash module they loaded.
tq = _load("test_dash_queue", TESTS_DIR / "test_dash_queue.py")
dash = tq.dash
helper = tq.helper
entry = tq.entry


def setUpModule():
    tq.setUpModule()


def tearDownModule():
    tq.tearDownModule()


def forked_queue():
    """The queue from the bug report, in its file order. j1 → head → mid,
    then two steps behind mid: `long` (with three more behind it) and
    `leaf`. Shown as: head, mid, long, leaf, l2, l3, l4."""
    return [
        entry("mid", after="queued:head"),
        entry("long", after="queued:mid"),
        entry("l2", after="queued:long"),
        entry("leaf", after="queued:mid"),
        entry("l3", after="queued:l2"),
        entry("head", after="j1"),
        entry("l4", after="queued:l3"),
    ]


SHOWN = ["head", "mid", "long", "leaf", "l2", "l3", "l4"]


def shown(queue, root="j1"):
    """Ids in the order the dashboard lists root's queue."""
    nodes = dash.chain_tree_nodes(root, "Root", "working", queue)
    return [n["qid"] for n in nodes if n["kind"] == "queued"]


def line_of(order, root="j1"):
    """{id: after} of a straight line hanging off root."""
    refs = [root] + [f"queued:{qid}" for qid in order]
    return {qid: [refs[i]] for i, qid in enumerate(order)}


def afters(queue):
    return {e["id"]: e["after"] for e in queue}


def forks(queue):
    """First parents that more than one entry waits behind."""
    firsts = [e["after"][0] for e in queue]
    return sorted({f for f in firsts if firsts.count(f) > 1})


def swapped(order, i, j):
    out = list(order)
    out[i], out[j] = out[j], out[i]
    return out


class StraightenTests(unittest.TestCase):
    def test_a_fork_becomes_the_list_it_was_shown_as(self):
        queue = forked_queue()
        before = shown(queue)
        self.assertEqual(before, SHOWN)
        self.assertTrue(helper.straighten_queue(queue))
        self.assertEqual(afters(queue), line_of(SHOWN))
        self.assertEqual(shown(queue), before)
        self.assertFalse(helper.straighten_queue(queue))

    def test_a_straight_queue_is_left_alone(self):
        queue = [entry("a"), entry("b", after="queued:a")]
        self.assertFalse(helper.straighten_queue(queue))
        self.assertEqual(afters(queue), line_of(["a", "b"]))

    def test_several_steps_queued_on_the_job_itself(self):
        queue = [entry("a"), entry("b"), entry("c")]
        helper.straighten_queue(queue)
        self.assertEqual(afters(queue), line_of(["a", "b", "c"]))

    def test_queues_do_not_mix(self):
        queue = [
            entry("a"), entry("x", after="j9"), entry("b"),
            entry("y", after="j9"),
        ]
        helper.straighten_queue(queue)
        self.assertEqual(
            afters(queue), {**line_of(["a", "b"]), **line_of(["x", "y"], "j9")})

    def test_extra_parents_outside_the_queue_are_kept(self):
        queue = [
            entry("a"), entry("m", after=["j1", "j2", "queued:x", "j2"]),
            entry("x", after="j9"),
        ]
        helper.straighten_queue(queue)
        self.assertEqual(afters(queue)["m"], ["queued:a", "j2", "queued:x"])

    def test_extra_parents_inside_the_queue_are_dropped(self):
        """Above it: already implied. Below it: it would never start."""
        queue = [
            entry("a"), entry("m", after=["queued:a", "j1", "queued:z"]),
            entry("z", after="queued:m"),
        ]
        helper.straighten_queue(queue)
        self.assertEqual(afters(queue), line_of(["a", "m", "z"]))

    def test_steps_behind_a_step_that_is_gone(self):
        queue = [
            entry("a", after="queued:gone"), entry("b", after="queued:gone"),
            entry("c", after="queued:a"),
        ]
        helper.straighten_queue(queue)
        self.assertEqual(
            afters(queue), line_of(["a", "b", "c"], "queued:gone"))

    def test_entries_whose_parents_loop_are_left_alone(self):
        queue = [
            entry("a", after="queued:b"), entry("b", after="queued:a"),
            entry("c"), entry("d"),
        ]
        helper.straighten_queue(queue)
        self.assertEqual(afters(queue), {
            "a": ["queued:b"], "b": ["queued:a"], **line_of(["c", "d"]),
        })


class StoredQueueTests(tq.TempDirCase):
    """An old queue.json with a fork in it."""

    def setUp(self):
        super().setUp()
        self.path = self.jobs_dir / "queue.json"
        self.path.write_text(json.dumps(forked_queue()))

    def stored(self):
        return json.loads(self.path.read_text())

    def test_it_is_read_as_a_straight_line(self):
        queue = helper.read_queue(self.jobs_dir)
        self.assertEqual(afters(queue), line_of(SHOWN))
        self.assertEqual(forks(self.stored()), ["queued:mid"])

    def test_the_next_write_stores_it_straight(self):
        helper.set_queue_paused(self.jobs_dir, ["l4"], True)
        self.assertEqual(afters(self.stored()), line_of(SHOWN))

    def test_write_queue_never_stores_a_fork(self):
        helper.write_queue(self.jobs_dir, forked_queue())
        self.assertEqual(forks(self.stored()), [])
        self.assertEqual(afters(self.stored()), line_of(SHOWN))

    def test_steps_run_one_at_a_time(self):
        """`leaf` and `long` both waited on `mid`: they would have started
        together. Only the step listed first is next now."""
        queue = helper.read_queue(self.jobs_dir)
        waits_on_mid = [e["id"] for e in queue if "queued:mid" in e["after"]]
        self.assertEqual(waits_on_mid, ["long"])
        self.assertEqual(afters(queue)["leaf"], ["queued:long"])


class MoveTests(tq.TempDirCase):
    def setUp(self):
        super().setUp()
        (self.jobs_dir / "queue.json").write_text(json.dumps(forked_queue()))

    def reset(self):
        (self.jobs_dir / "queue.json").write_text(json.dumps(forked_queue()))

    def shown(self, root="j1"):
        return shown(helper.read_queue(self.jobs_dir), root)

    def move(self, qid, delta):
        return helper.move_queue_entry(self.jobs_dir, qid, delta)

    def test_a_step_with_nothing_behind_it_still_moves_down(self):
        """`leaf` is fourth of seven. It used to answer "already last"."""
        self.assertTrue(self.move("leaf", 1))
        self.assertEqual(
            self.shown(), ["head", "mid", "long", "l2", "leaf", "l3", "l4"])

    def test_moving_up_does_not_skip_a_row(self):
        """`l2` is right below `leaf`. It used to jump over it and `long`."""
        self.assertTrue(self.move("l2", -1))
        self.assertEqual(
            self.shown(), ["head", "mid", "long", "l2", "leaf", "l3", "l4"])

    def test_every_move_is_one_row(self):
        for at, qid in enumerate(SHOWN):
            for delta in (-1, 1):
                with self.subTest(qid=qid, delta=delta):
                    self.reset()
                    to = at + delta
                    if 0 <= to < len(SHOWN):
                        self.assertTrue(self.move(qid, delta))
                        want = swapped(SHOWN, at, to)
                    else:
                        self.assertFalse(self.move(qid, delta))
                        want = SHOWN
                    self.assertEqual(self.shown(), want)
                    self.assertEqual(
                        afters(helper.read_queue(self.jobs_dir)), line_of(want))

    def test_a_step_walks_the_whole_list_and_back(self):
        last = len(SHOWN) - 1
        for step in range(last):
            self.assertTrue(self.move("head", 1), step)
            self.assertEqual(self.shown().index("head"), step + 1)
        self.assertFalse(self.move("head", 1))
        for step in range(last):
            self.assertTrue(self.move("head", -1), step)
            self.assertEqual(self.shown().index("head"), last - step - 1)
        self.assertFalse(self.move("head", -1))
        self.assertEqual(self.shown(), SHOWN)

    def test_a_move_stays_inside_its_own_queue(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", after="j1"), entry("x", after="j9"),
            entry("b", after="queued:a"), entry("y", after="queued:x"),
        ])
        self.assertFalse(self.move("b", 1))
        self.assertFalse(self.move("x", -1))
        self.assertTrue(self.move("a", 1))
        self.assertEqual(self.shown("j1"), ["b", "a"])
        self.assertEqual(self.shown("j9"), ["x", "y"])

    def test_extra_parents_outside_the_queue_move_with_their_step(self):
        helper.write_queue(self.jobs_dir, [
            entry("a"), entry("m", after=["queued:a", "j2"]),
            entry("z", after="queued:m"),
        ])
        self.assertTrue(self.move("m", 1))
        self.assertEqual(afters(helper.read_queue(self.jobs_dir)), {
            "a": ["j1"], "z": ["queued:a"], "m": ["queued:z", "j2"],
        })

    def test_a_queue_whose_parent_step_is_gone(self):
        helper.write_queue(self.jobs_dir, [
            entry("a", after="queued:gone"), entry("b", after="queued:a"),
            entry("c", after="queued:b"),
        ])
        self.assertFalse(self.move("a", -1))
        self.assertTrue(self.move("b", 1))
        self.assertEqual(self.shown("queued:gone"), ["a", "c", "b"])

    def test_an_unknown_step_and_a_zero_move(self):
        self.assertFalse(self.move("nope", 1))
        self.assertFalse(self.move("mid", 0))
        self.assertEqual(self.shown(), SHOWN)

    def test_the_end_of_the_queue_follows_the_shown_order(self):
        """A step added at the end goes behind the row shown last."""
        self.move("l4", -1)
        queue = helper.read_queue(self.jobs_dir)
        self.assertEqual(self.shown()[-1], "l3")
        self.assertEqual(helper.queue_tail_ref(queue, "j1"), "queued:l3")


class EnqueueTests(tq.TempDirCase):
    """Where a new step lands. j1 → a → b → c; j9 → x."""

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("a"), entry("b", after="queued:a"),
            entry("c", after="queued:b"), entry("x", after="j9"),
        ])

    def add(self, after, qid="new"):
        return helper.enqueue(self.jobs_dir, entry(qid, after=after))

    def lines(self):
        queue = helper.read_queue(self.jobs_dir)
        self.assertEqual(forks(queue), [])
        return shown(queue, "j1"), shown(queue, "j9")

    def test_on_a_job_with_a_queue_it_goes_to_the_end(self):
        stored = self.add("j1")
        self.assertEqual(stored["after"], ["queued:c"])
        self.assertEqual(self.lines(), (["a", "b", "c", "new"], ["x"]))

    def test_on_a_queued_row_it_goes_right_below(self):
        stored = self.add("queued:a")
        self.assertEqual(stored["after"], ["queued:a"])
        self.assertEqual(self.lines(), (["a", "new", "b", "c"], ["x"]))
        self.assertEqual(
            afters(helper.read_queue(self.jobs_dir))["b"], ["queued:new"])

    def test_on_the_last_queued_row(self):
        self.add("queued:c")
        self.assertEqual(self.lines(), (["a", "b", "c", "new"], ["x"]))

    def test_on_a_job_with_no_queue(self):
        stored = self.add("j5")
        self.assertEqual(stored["after"], ["j5"])
        self.assertEqual(self.lines(), (["a", "b", "c"], ["x"]))

    def test_several_adds_on_the_job_keep_the_order_they_were_made_in(self):
        for qid in ("n1", "n2", "n3"):
            self.add("j1", qid)
        self.assertEqual(
            self.lines(), (["a", "b", "c", "n1", "n2", "n3"], ["x"]))

    def test_rows_picked_in_one_queue_put_it_below_the_lowest(self):
        stored = self.add(["queued:a", "queued:b"])
        self.assertEqual(stored["after"], ["queued:b"])
        self.assertEqual(self.lines(), (["a", "b", "new", "c"], ["x"]))

    def test_the_job_and_one_of_its_rows_picked(self):
        stored = self.add(["j1", "queued:a"])
        self.assertEqual(stored["after"], ["queued:a"])
        self.assertEqual(self.lines(), (["a", "new", "b", "c"], ["x"]))

    def test_jobs_picked_in_two_queues(self):
        """It joins the first one's queue and also waits for the other."""
        stored = self.add(["j1", "j9", "queued:x"])
        self.assertEqual(stored["after"], ["queued:c", "j9", "queued:x"])
        self.assertEqual(self.lines(), (["a", "b", "c", "new"], ["x"]))

    def test_a_step_put_back_after_a_failed_launch_keeps_its_place(self):
        for qid in ("a", "b"):
            with self.subTest(qid=qid):
                helper.write_queue(self.jobs_dir, [
                    entry("a"), entry("b", after="queued:a"),
                    entry("c", after="queued:b"),
                ])
                claimed = helper.claim_queue_entry(self.jobs_dir, qid)
                helper.enqueue(self.jobs_dir, {**claimed, "error": "boom"})
                queue = helper.read_queue(self.jobs_dir)
                self.assertEqual(afters(queue), line_of(["a", "b", "c"]))

    def test_no_run_of_edits_makes_a_fork(self):
        """Adds on any job or row, moves, removals and launches, at random."""
        rng = random.Random(20261208)
        made = 0
        for _ in range(300):
            queue = helper.read_queue(self.jobs_dir)
            ids = [e["id"] for e in queue]
            act = rng.choice(["add", "add", "move", "move", "remove", "launch"])
            if act == "add" or not ids:
                made += 1
                refs = ["j1", "j9"] + [f"queued:{i}" for i in ids]
                picked = rng.sample(refs, rng.choice([1, 1, 1, 2]))
                self.add(picked, f"n{made}")
            elif act == "move":
                helper.move_queue_entry(
                    self.jobs_dir, rng.choice(ids), rng.choice([-1, 1]))
            elif act == "remove":
                helper.remove_queue_entry(self.jobs_dir, rng.choice(ids))
            else:
                first = next(
                    e for e in queue if not e["after"][0].startswith("queued:"))
                helper.claim_queue_entry(self.jobs_dir, first["id"])
                helper.settle_queue_dependents(
                    self.jobs_dir, first["id"], first["after"][0])
            stored = json.loads((self.jobs_dir / "queue.json").read_text())
            self.assertEqual(forks(stored), [], act)
            by_id = {e["id"]: e for e in stored}
            for e in stored:
                self.assertIn(
                    helper.queue_root_job(e, by_id), ("j1", "j9"), (act, e))


def park(jobs_dir, job, root, qid=None, **kw):
    """Q on `job`: park it, with its own queue, at the end of root's queue.
    The parked entry is renamed to `qid` so tests can name it."""
    parked, error = helper.hold_job_in_queue(
        jobs_dir, job, root, backend="claude", name=f"Job {job}",
        category="", prompt="p", cwd="/tmp",
        hold={"pid": 0, "mid_turn": False, "at": "2026-01-01T00:00:00.000Z"},
        **kw,
    )
    if parked is None:
        raise AssertionError(error)
    if qid:
        queue = json.loads((Path(jobs_dir) / "queue.json").read_text())
        for e in queue:
            e["after"] = [
                f"queued:{qid}" if a == f"queued:{parked['id']}" else a
                for a in e["after"]
            ]
            if e["id"] == parked["id"]:
                e["id"] = qid
        (Path(jobs_dir) / "queue.json").write_text(json.dumps(queue))
    return qid or parked["id"]


def parked_level_queue(root="j1"):
    """A queue.json from before the straight-line rule, after Q. Three steps
    were queued on the job itself (b1, b2, b3), then a job with two steps of
    its own (a1, a2) was parked at the end (P, placed behind b3, the row
    listed last), then one more step was queued on the job (b4). P and its
    steps sat one level down from b1 … b4, which no row showed.
    Shown as: b1, b2, b3, b4, P, a1, a2."""
    return [
        entry("b1", after=root), entry("b2", after=root),
        entry("b3", after=root),
        entry("a1", after="queued:P"), entry("a2", after="queued:P"),
        entry("P", after="queued:b3", job_id="j3"),
        entry("b4", after=root),
    ]


PARKED_SHOWN = ["b1", "b2", "b3", "b4", "P", "a1", "a2"]


class ParkTests(tq.TempDirCase):
    """Q: a job parked, with its own queue, at the end of another queue.
    The report: after it, a row could not be moved past the parked job, and
    a row moved next to it traded places with some other row."""

    def shown(self, root="j1"):
        return shown(helper.read_queue(self.jobs_dir), root)

    def write(self, queue):
        (self.jobs_dir / "queue.json").write_text(json.dumps(queue))

    def assert_one_line(self, order, root="j1"):
        queue = helper.read_queue(self.jobs_dir)
        self.assertEqual(forks(queue), [])
        self.assertEqual(afters(queue), line_of(order, root))

    def test_the_parked_job_and_its_queue_join_the_end_of_the_line(self):
        helper.write_queue(self.jobs_dir, [
            entry("b1"), entry("b2", after="queued:b1"),
            entry("a1", after="j3"), entry("a2", after="queued:a1"),
        ])
        park(self.jobs_dir, "j3", "j1", qid="P")
        self.assert_one_line(["b1", "b2", "P", "a1", "a2"])
        self.assertEqual(self.shown("j3"), [])

    def test_steps_queued_on_the_job_itself_come_along_in_order(self):
        """Before the rule these were three steps behind the same job."""
        self.write([
            entry("b1"), entry("b2"), entry("b3"),
            entry("a1", after="j3"), entry("a2", after="j3"),
        ])
        park(self.jobs_dir, "j3", "j1", qid="P")
        self.assert_one_line(["b1", "b2", "b3", "P", "a1", "a2"])

    def test_a_paused_step_at_the_top_of_either_queue_changes_nothing(self):
        helper.write_queue(self.jobs_dir, [
            entry("b1", paused=True), entry("b2", after="queued:b1"),
            entry("a1", after="j3", paused=True),
            entry("a2", after="queued:a1"),
        ])
        park(self.jobs_dir, "j3", "j1", qid="P")
        self.assert_one_line(["b1", "b2", "P", "a1", "a2"])
        paused = {e["id"] for e in self.queue() if e.get("paused")}
        self.assertEqual(paused, {"b1", "a1"})

    def test_every_row_moves_one_place_after_a_park(self):
        helper.write_queue(self.jobs_dir, [
            entry("b1"), entry("b2", after="queued:b1"),
            entry("a1", after="j3"), entry("a2", after="queued:a1"),
        ])
        park(self.jobs_dir, "j3", "j1", qid="P")
        start = self.shown()
        stored = (self.jobs_dir / "queue.json").read_text()
        for i, qid in enumerate(start):
            for delta in (-1, 1):
                (self.jobs_dir / "queue.json").write_text(stored)
                moved = helper.move_queue_entry(self.jobs_dir, qid, delta)
                if 0 <= i + delta < len(start):
                    want = swapped(start, i, i + delta)
                    self.assertTrue(moved, (qid, delta))
                else:
                    want = start
                    self.assertFalse(moved, (qid, delta))
                self.assertEqual(self.shown(), want, (qid, delta))
                self.assert_one_line(want)

    def test_the_parked_row_walks_to_the_top_and_back_down(self):
        helper.write_queue(self.jobs_dir, [
            entry("b1"), entry("b2", after="queued:b1"),
            entry("a1", after="j3"), entry("a2", after="queued:a1"),
        ])
        park(self.jobs_dir, "j3", "j1", qid="P")
        order = self.shown()
        for delta, turns in ((-1, 2), (1, 4)):
            for _ in range(turns):
                at = order.index("P")
                order = swapped(order, at, at + delta)
                self.assertTrue(helper.move_queue_entry(self.jobs_dir, "P", delta))
                self.assertEqual(self.shown(), order)
        self.assertEqual(order, ["b1", "b2", "a1", "a2", "P"])
        self.assertFalse(helper.move_queue_entry(self.jobs_dir, "P", 1))
        # It is still the parked job, and nothing else became one.
        self.assertEqual(
            {e["id"]: e["job_id"] for e in self.queue() if e.get("job_id")},
            {"P": "j3"})

    def test_an_old_file_with_the_parked_job_a_level_down_reads_as_shown(self):
        self.write(parked_level_queue())
        self.assertEqual(self.shown(), PARKED_SHOWN)
        self.assert_one_line(PARKED_SHOWN)

    def test_a_row_moves_below_the_parked_job_in_an_old_file(self):
        """b4 was listed above P but said "already last"."""
        self.write(parked_level_queue())
        self.assertTrue(helper.move_queue_entry(self.jobs_dir, "b4", 1))
        self.assertEqual(self.shown(), ["b1", "b2", "b3", "P", "b4", "a1", "a2"])

    def test_the_parked_job_moves_up_one_row_in_an_old_file(self):
        """P traded places with b3, two rows up, and b3 went below b4."""
        self.write(parked_level_queue())
        self.assertTrue(helper.move_queue_entry(self.jobs_dir, "P", -1))
        self.assertEqual(self.shown(), ["b1", "b2", "b3", "P", "b4", "a1", "a2"])

    def test_no_run_of_parks_and_edits_makes_a_fork_or_a_wrong_move(self):
        """Parks, adds, moves, removals, pauses and launches, at random.
        After each one every queue is a straight line; a park puts the job
        and its queue at the end of the target's; a move changes two rows."""
        rng = random.Random(20261209)
        jobs, made = ["j1", "j2", "j3", "j4"], 0
        for _ in range(600):
            queue = helper.read_queue(self.jobs_dir)
            ids = [e["id"] for e in queue]
            act = rng.choice(["add", "add", "move", "move", "park", "park",
                              "remove", "launch", "pause"])
            if act == "add" or not ids:
                made += 1
                refs = jobs + [f"queued:{i}" for i in ids]
                helper.enqueue(self.jobs_dir, entry(
                    f"n{made}", after=rng.sample(refs, rng.choice([1, 1, 2]))))
            elif act == "move":
                qid, delta = rng.choice(ids), rng.choice([-1, 1])
                line = [e["id"] for e in helper.queue_listed_with(
                    queue, next(e for e in queue if e["id"] == qid))]
                at = line.index(qid)
                want = (swapped(line, at, at + delta)
                        if 0 <= at + delta < len(line) else line)
                helper.move_queue_entry(self.jobs_dir, qid, delta)
                after = helper.read_queue(self.jobs_dir)
                self.assertEqual([e["id"] for e in helper.queue_listed_with(
                    after, next(e for e in after if e["id"] == qid))], want)
            elif act == "park":
                job = rng.choice(jobs)
                root = rng.choice([j for j in jobs if j != job])
                before = shown(queue, root), shown(queue, job)
                parked, _error = helper.hold_job_in_queue(
                    self.jobs_dir, job, root, backend="claude", name=job,
                    category="", prompt="p", cwd="/tmp")
                if parked is not None:
                    after = helper.read_queue(self.jobs_dir)
                    self.assertEqual(
                        shown(after, root),
                        before[0] + [parked["id"]] + before[1])
                    self.assertEqual(shown(after, job), [])
            elif act == "remove":
                helper.remove_queue_entry(self.jobs_dir, rng.choice(ids))
            elif act == "pause":
                helper.set_queue_paused(
                    self.jobs_dir, [rng.choice(ids)], rng.choice([True, False]))
            else:
                first = rng.choice([
                    e for e in queue if not e["after"][0].startswith("queued:")])
                claimed = helper.claim_queue_entry(self.jobs_dir, first["id"])
                if claimed.get("job_id"):
                    jid = claimed["job_id"]      # a parked job is resumed
                else:
                    made += 1
                    jid = f"L{made}"
                    jobs.append(jid)
                helper.settle_queue_dependents(self.jobs_dir, first["id"], jid)
            stored = json.loads((self.jobs_dir / "queue.json").read_text())
            self.assertEqual(forks(stored), [], act)


class ParkAfterTheQueueMovedOnTests(tq.TempDirCase):
    """Q picks a queue from what the dashboard last read: the job it hung
    off (j1) and its last step (b3, passed as seen_tail). The watcher may
    have moved the queue on since: j1 finished and b1 launched, so the
    queue hangs off the new job. The report: the parked job then went
    behind j1, on its own, above or below the queue it was meant for."""

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("b1"), entry("b2", after="queued:b1"),
            entry("b3", after="queued:b2"),
        ])

    def launch(self, qid, job=None):
        """The watcher takes step `qid`; with `job`, it has launched as it."""
        self.assertIsNotNone(helper.claim_queue_entry(self.jobs_dir, qid))
        if job:
            helper.settle_queue_dependents(self.jobs_dir, qid, job)

    def park(self, seen_tail="queued:b3", root="j1"):
        return park(self.jobs_dir, "j3", root, qid="P", seen_tail=seen_tail)

    def afters(self):
        return afters(helper.read_queue(self.jobs_dir))

    def test_the_first_step_launched_since(self):
        self.launch("b1", "L1")
        self.park()
        self.assertEqual(self.afters(), line_of(["b2", "b3", "P"], "L1"))

    def test_the_first_step_is_still_launching(self):
        self.launch("b1")
        self.park()
        self.assertEqual(
            self.afters(), line_of(["b2", "b3", "P"], "queued:b1"))
        helper.settle_queue_dependents(self.jobs_dir, "b1", "L1")
        self.assertEqual(self.afters(), line_of(["b2", "b3", "P"], "L1"))

    def test_every_step_seen_launched_since(self):
        for qid, job in (("b1", "L1"), ("b2", "L2"), ("b3", "L3")):
            self.launch(qid, job)
        self.park()
        self.assertEqual(self.afters(), {"P": ["L3"]})

    def test_the_last_step_seen_is_still_launching(self):
        for qid, job in (("b1", "L1"), ("b2", "L2"), ("b3", None)):
            self.launch(qid, job)
        self.park()
        self.assertEqual(self.afters(), {"P": ["queued:b3"]})
        helper.settle_queue_dependents(self.jobs_dir, "b3", "L3")
        self.assertEqual(self.afters(), {"P": ["L3"]})

    def test_a_step_queued_behind_the_last_one_seen_is_still_ahead(self):
        helper.enqueue(self.jobs_dir, entry("b4", after="queued:b3"))
        self.launch("b1", "L1")
        self.park()
        self.assertEqual(self.afters(), line_of(["b2", "b3", "b4", "P"], "L1"))

    def test_steps_queued_behind_the_job_the_last_step_became(self):
        for qid, job in (("b1", "L1"), ("b2", "L2"), ("b3", "L3")):
            self.launch(qid, job)
        helper.enqueue(self.jobs_dir, entry("n1", after="L3"))
        self.park()
        self.assertEqual(self.afters(), line_of(["n1", "P"], "L3"))

    def test_the_last_step_seen_was_taken_out(self):
        helper.remove_queue_entry(self.jobs_dir, "b3")
        self.launch("b1", "L1")
        self.park()
        self.assertEqual(self.afters(), line_of(["b2", "P"], "L1"))

    def test_the_parked_jobs_own_steps_still_come_along(self):
        helper.enqueue(self.jobs_dir, entry("a1", after="j3"))
        self.launch("b1", "L1")
        self.park()
        self.assertEqual(
            self.afters(), line_of(["b2", "b3", "P", "a1"], "L1"))

    def test_a_queue_that_did_not_move_is_parked_in_as_before(self):
        self.park()
        self.assertEqual(self.afters(), line_of(["b1", "b2", "b3", "P"]))

    def test_a_step_nothing_is_known_of_falls_back_to_the_job(self):
        self.park(seen_tail="queued:nope")
        self.assertEqual(self.afters(), line_of(["b1", "b2", "b3", "P"]))

    def test_a_step_whose_launch_was_lost_falls_back_to_the_job(self):
        self.launch("b3")
        helper.settle_queue_dependents(self.jobs_dir, "b3", "")
        self.park()
        self.assertEqual(self.afters(), line_of(["b1", "b2", "P"]))

    def test_no_step_seen_goes_by_the_job(self):
        self.launch("b1", "L1")
        self.park(seen_tail="")
        self.assertEqual(self.afters()["P"], ["j1"])

    def test_the_queue_now_hangs_off_the_job_being_parked(self):
        """b1 launched as j3 itself: parking j3 there would wait on itself."""
        self.launch("b1", "j3")
        parked, error = helper.hold_job_in_queue(
            self.jobs_dir, "j3", "j1", backend="claude", name="Job j3",
            category="", prompt="p", cwd="/tmp", seen_tail="queued:b3",
        )
        self.assertIsNone(parked)
        self.assertEqual(error, "moving the job there would make a cycle")
        self.assertEqual(self.afters(), line_of(["b2", "b3"], "j3"))


class QueueAfterAJobWhoseQueueMovedOnTests(tq.TempDirCase):
    """A on a job: the step goes to the end of that job's queue. The prompt
    takes a while to type, and the watcher may move the queue on meanwhile
    (j1 finished, b1 launched): the step then went behind j1, outside the
    queue, and was launched at once. enqueue gets the last step the
    dashboard saw in the queue (seen_tail) and follows it."""

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("b1"), entry("b2", after="queued:b1"),
            entry("b3", after="queued:b2"),
        ])

    def launch(self, qid, job=None):
        self.assertIsNotNone(helper.claim_queue_entry(self.jobs_dir, qid))
        if job:
            helper.settle_queue_dependents(self.jobs_dir, qid, job)

    def add(self, after="j1", seen_tail="queued:b3"):
        return helper.enqueue(
            self.jobs_dir, entry("new", after=after), seen_tail=seen_tail)

    def afters(self):
        return afters(helper.read_queue(self.jobs_dir))

    def test_the_first_step_launched_while_the_prompt_was_typed(self):
        self.launch("b1", "L1")
        stored = self.add()
        self.assertEqual(stored["after"], ["queued:b3"])
        self.assertEqual(self.afters(), line_of(["b2", "b3", "new"], "L1"))

    def test_the_first_step_is_still_launching(self):
        self.launch("b1")
        self.add()
        self.assertEqual(
            self.afters(), line_of(["b2", "b3", "new"], "queued:b1"))
        helper.settle_queue_dependents(self.jobs_dir, "b1", "L1")
        self.assertEqual(self.afters(), line_of(["b2", "b3", "new"], "L1"))

    def test_every_step_seen_launched(self):
        for qid, job in (("b1", "L1"), ("b2", "L2"), ("b3", "L3")):
            self.launch(qid, job)
        self.add()
        self.assertEqual(self.afters(), {"new": ["L3"]})

    def test_the_last_step_seen_is_still_launching(self):
        for qid, job in (("b1", "L1"), ("b2", "L2"), ("b3", None)):
            self.launch(qid, job)
        self.add()
        self.assertEqual(self.afters(), {"new": ["queued:b3"]})
        helper.settle_queue_dependents(self.jobs_dir, "b3", "L3")
        self.assertEqual(self.afters(), {"new": ["L3"]})

    def test_a_queue_that_did_not_move_gets_it_at_the_end(self):
        self.add()
        self.assertEqual(self.afters(), line_of(["b1", "b2", "b3", "new"]))

    def test_a_step_added_since_is_still_ahead(self):
        helper.enqueue(self.jobs_dir, entry("b4", after="j1"))
        self.launch("b1", "L1")
        self.add()
        self.assertEqual(
            self.afters(), line_of(["b2", "b3", "b4", "new"], "L1"))

    def test_other_jobs_to_wait_for_are_kept(self):
        self.launch("b1", "L1")
        self.add(after=["j1", "j9"])
        self.assertEqual(self.afters()["new"], ["queued:b3", "j9"])

    def test_no_step_seen_goes_by_the_job(self):
        self.launch("b1", "L1")
        self.add(seen_tail="")
        self.assertEqual(self.afters()["new"], ["j1"])

    def test_a_on_a_queued_row_still_goes_right_below_it(self):
        self.add(after="queued:b2")
        self.assertEqual(self.afters(), line_of(["b1", "b2", "new", "b3"]))


class QueueRootWhileLaunchingTests(tq.TempDirCase):
    """queue_root_job with the gone records: a queue whose first step is
    launching still belongs to the job that step waited behind."""

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("b1"), entry("b2", after="queued:b1"),
            entry("b3", after="queued:b2"),
        ])

    def root(self, qid="b3", with_gone=True):
        queue = helper.read_queue(self.jobs_dir)
        by_id = {e["id"]: e for e in queue}
        gone = helper.read_queue_gone(self.jobs_dir) if with_gone else None
        return helper.queue_root_job(by_id[qid], by_id, gone)

    def test_a_step_that_is_launching_counts_as_still_there(self):
        helper.claim_queue_entry(self.jobs_dir, "b1")
        self.assertIsNone(self.root(with_gone=False))
        self.assertEqual(self.root(), "j1")
        self.assertEqual(self.root("b2"), "j1")

    def test_two_steps_launching_one_after_the_other(self):
        helper.claim_queue_entry(self.jobs_dir, "b1")
        helper.claim_queue_entry(self.jobs_dir, "b2")
        self.assertEqual(self.root(), "j1")

    def test_once_launched_it_is_the_new_job(self):
        helper.claim_queue_entry(self.jobs_dir, "b1")
        helper.settle_queue_dependents(self.jobs_dir, "b1", "L1")
        self.assertEqual(self.root(), "L1")

    def test_a_launch_given_up_on_is_no_root(self):
        helper.claim_queue_entry(self.jobs_dir, "b1")
        late = helper.time.time() + helper.QUEUE_LAUNCH_GRACE_SECS + 1
        with mock.patch.object(helper.time, "time", return_value=late):
            self.assertIsNone(self.root())

    def test_a_step_with_no_record_is_no_root(self):
        queue = [entry("b2", after="queued:nope")]
        self.assertIsNone(
            helper.queue_root_job(queue[0], {"b2": queue[0]}, {}))


class JobsTabTests(tq.DashBase):
    """A and < / > on the Jobs tab. j2 → head … l4, from an old forked file."""

    def setUp(self):
        super().setUp()
        self.write_forked()
        self.d.reload()

    def write_forked(self):
        queue = forked_queue()
        next(e for e in queue if e["id"] == "head")["after"] = ["j2"]
        (self.jobs_dir / "queue.json").write_text(json.dumps(queue))

    def queued_rows(self):
        return [r["qid"] for r in self.d.rows if r["kind"] == dash.ROW_QUEUED]

    def press(self, qid, key):
        self.d.goto(dash.ROW_QUEUED, qid=qid)
        self.d._handle_key(ord(key))

    def new_id(self):
        [qid] = [q for q in self.queued_rows() if q not in SHOWN]
        return qid

    def assert_rows_are_the_run_order(self):
        queue = self.queue()
        self.assertEqual(forks(queue), [])
        self.assertEqual(afters(queue), line_of(self.queued_rows(), "j2"))

    def test_rows_are_listed_in_the_shown_order(self):
        self.assertEqual(self.queued_rows(), SHOWN)
        self.assert_rows_are_the_run_order()

    def test_down_moves_the_row_one_place_and_keeps_the_cursor_on_it(self):
        self.press("leaf", ">")
        self.assertEqual(self.d.flash_msg, "Moved down")
        self.assertEqual(
            self.queued_rows(),
            ["head", "mid", "long", "l2", "leaf", "l3", "l4"])
        self.assertEqual(self.d.rows[self.d.cursor]["qid"], "leaf")
        self.assert_rows_are_the_run_order()

    def test_up_moves_the_row_one_place(self):
        self.press("l2", "<")
        self.assertEqual(self.d.flash_msg, "Moved up")
        self.assertEqual(
            self.queued_rows(),
            ["head", "mid", "long", "l2", "leaf", "l3", "l4"])
        self.assert_rows_are_the_run_order()

    def test_only_the_last_row_is_already_last(self):
        for qid in SHOWN:
            self.write_forked()
            self.d.reload()
            self.press(qid, ">")
            self.assertEqual(
                self.d.flash_msg,
                "Already last in the queue" if qid == "l4" else "Moved down",
                qid)
        self.press("head", "<")
        self.assertEqual(self.d.flash_msg, "Already first in the queue")

    def test_a_on_the_job_adds_at_the_end_of_its_queue(self):
        self.queue_after(dash.ROW_JOB, id="j2")
        new = self.new_id()
        self.assertEqual(self.queued_rows(), SHOWN + [new])
        self.assertEqual(self.d.rows[self.d.cursor]["qid"], new)
        self.assert_rows_are_the_run_order()

    def test_a_on_a_queued_row_adds_right_below_it(self):
        self.queue_after(dash.ROW_QUEUED, qid="mid")
        new = self.new_id()
        self.assertEqual(
            self.queued_rows(),
            ["head", "mid", new, "long", "leaf", "l2", "l3", "l4"])
        self.assertEqual(self.d.rows[self.d.cursor]["qid"], new)
        self.assert_rows_are_the_run_order()

    def test_the_queue_editor_lists_the_same_order(self):
        self.queue_after(dash.ROW_QUEUED, qid="mid")
        self.assertEqual(shown(self.queue(), "j2"), self.queued_rows())

    def test_the_editor_footer_offers_no_nesting(self):
        self.assertNotIn("nest", self.d.QUEUE_EDITOR_FOOTER)


class JobsTabQueueMovedOnTests(tq.DashBase):
    """A on the Jobs tab and in the queue editor (C, then a on the job)
    when the watcher moves the queue on. j1 → b1 → b2 as last read."""

    TEXT = "[FOO] Follow up\nmore"

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("b1"), entry("b2", after="queued:b1"),
        ])
        self.d.reload()

    def move_on(self):
        """j1 finished and b1 launched as L1: b2 waits behind L1."""
        helper.claim_queue_entry(self.jobs_dir, "b1")
        helper.settle_queue_dependents(self.jobs_dir, "b1", "L1")

    def typed_while_the_queue_moves_on(self, *a, **k):
        self.move_on()
        return self.TEXT

    def assert_new_step_is_last(self):
        after = afters(self.queue())
        [new] = [qid for qid in after if qid != "b2"]
        self.assertEqual(after, {"b2": ["L1"], new: ["queued:b2"]})

    def test_the_queue_moves_on_while_the_prompt_is_typed(self):
        d = self.d
        d._edit_text = self.typed_while_the_queue_moves_on
        d.goto(dash.ROW_JOB, id="j1")
        d._action_queue_after()
        self.assert_new_step_is_last()

    def test_the_queue_moved_on_before_a_was_pressed(self):
        """The screen still shows the queue under j1."""
        d = self.d
        self.move_on()
        d._edit_text = lambda *a, **k: self.TEXT
        d.goto(dash.ROW_JOB, id="j1")
        d._action_queue_after()
        self.assert_new_step_is_last()

    def test_a_on_several_selected_jobs(self):
        d = self.d
        d._edit_text = self.typed_while_the_queue_moves_on
        d.selected = {"j1", "j3"}
        d._action_queue_after()
        after = afters(self.queue())
        [new] = [qid for qid in after if qid != "b2"]
        first, other = [r["id"] for r in d.rows if r["id"] in ("j1", "j3")]
        # Only the first job picked gives the step its place in a queue.
        want = ["queued:b2", "j3"] if first == "j1" else ["j3", "j1"]
        self.assertEqual(after[new], want)

    def test_the_queue_editor_adds_after_the_job(self):
        d = self.d
        d._edit_text = self.typed_while_the_queue_moves_on
        new = d._queue_editor_add({"id": "j1", "kind": "root"}, False)
        self.assert_new_step_is_last()
        self.assertTrue(new.startswith("queued:"))

    def test_a_job_with_no_queue_is_queued_behind_as_before(self):
        d = self.d
        d._edit_text = lambda *a, **k: self.TEXT
        d.goto(dash.ROW_JOB, id="j2")
        d._action_queue_after()
        after = afters(self.queue())
        [new] = [qid for qid in after if qid not in ("b1", "b2")]
        self.assertEqual(after[new], ["j2"])


class JobsTabParkTests(tq.DashBase):
    """< / > on the Jobs tab after Q. j1 → b1 → b2, then j3 (with its own
    queue a1 → a2) parked at the end: b1, b2, P, a1, a2 under j1."""

    def setUp(self):
        super().setUp()
        helper.write_queue(self.jobs_dir, [
            entry("b1"), entry("b2", after="queued:b1"),
            entry("a1", after="j3"), entry("a2", after="queued:a1"),
        ])
        park(self.jobs_dir, "j3", "j1", qid="P")
        self.d.reload()

    def queued_rows(self):
        return [r["qid"] for r in self.d.rows if r["kind"] == dash.ROW_QUEUED]

    def press(self, qid, key):
        self.d.goto(dash.ROW_QUEUED, qid=qid)
        self.d._handle_key(ord(key))

    def assert_rows_are_the_run_order(self):
        queue = self.queue()
        self.assertEqual(forks(queue), [])
        self.assertEqual(afters(queue), line_of(self.queued_rows(), "j1"))

    def test_one_queue_lists_the_parked_job_between_the_two(self):
        self.assertEqual(self.queued_rows(), ["b1", "b2", "P", "a1", "a2"])
        headers = [r for r in self.d.rows if r["kind"] == dash.ROW_QUEUE_HEADER]
        self.assertEqual([h["parent_id"] for h in headers], ["j1"])
        parked = next(r for r in self.d.rows if r.get("qid") == "P")
        self.assertTrue(parked["held"])
        # The parked row stands in for the job: j3 has no row of its own.
        self.assertEqual(
            [r["id"] for r in self.d.rows if r["kind"] == dash.ROW_JOB
             and r["id"] == "j3"], [])
        self.assert_rows_are_the_run_order()

    def test_every_queued_row_is_at_the_same_indent(self):
        rows = [r for r in self.d.rows if r["kind"] == dash.ROW_QUEUED]
        self.assertEqual(len({r.get("indent") or 0 for r in rows}), 1)

    def test_the_parked_row_moves_up_one_place(self):
        self.press("P", "<")
        self.assertEqual(self.d.flash_msg, "Moved up")
        self.assertEqual(self.queued_rows(), ["b1", "P", "b2", "a1", "a2"])
        self.assertEqual(self.d.rows[self.d.cursor]["qid"], "P")
        self.assert_rows_are_the_run_order()

    def test_the_parked_row_moves_down_one_place(self):
        self.press("P", ">")
        self.assertEqual(self.d.flash_msg, "Moved down")
        self.assertEqual(self.queued_rows(), ["b1", "b2", "a1", "P", "a2"])
        self.assertEqual(self.d.rows[self.d.cursor]["qid"], "P")
        self.assert_rows_are_the_run_order()

    def test_a_row_moves_below_the_parked_row(self):
        self.press("b2", ">")
        self.assertEqual(self.queued_rows(), ["b1", "P", "b2", "a1", "a2"])
        self.assert_rows_are_the_run_order()

    def test_a_row_moves_above_the_parked_row(self):
        self.press("a1", "<")
        self.assertEqual(self.queued_rows(), ["b1", "b2", "a1", "P", "a2"])
        self.assert_rows_are_the_run_order()

    def test_any_row_walks_the_whole_queue(self):
        for qid in ("b1", "P", "a2"):
            order = self.queued_rows()
            for key, delta in ((">", 1), ("<", -1)):
                for _ in range(len(order) + 1):
                    at = order.index(qid)
                    if 0 <= at + delta < len(order):
                        order = swapped(order, at, at + delta)
                    self.press(qid, key)
                    self.assertEqual(self.queued_rows(), order, (qid, key))
                    self.assert_rows_are_the_run_order()

    def test_a_paused_parked_row_moves_like_any_other(self):
        self.press("P", "p")
        parked = next(r for r in self.d.rows if r.get("qid") == "P")
        self.assertTrue(parked["paused"])
        self.press("P", "<")
        self.press("b1", ">")
        self.assertEqual(self.queued_rows(), ["P", "b1", "b2", "a1", "a2"])
        self.assert_rows_are_the_run_order()

    def test_an_old_file_with_the_parked_job_a_level_down(self):
        (self.jobs_dir / "queue.json").write_text(
            json.dumps(parked_level_queue()))
        self.d.reload()
        self.assertEqual(self.queued_rows(), PARKED_SHOWN)
        self.press("b4", ">")
        self.assertEqual(self.d.flash_msg, "Moved down")
        self.assertEqual(
            self.queued_rows(), ["b1", "b2", "b3", "P", "b4", "a1", "a2"])
        self.press("P", "<")
        self.assertEqual(
            self.queued_rows(), ["b1", "b2", "P", "b3", "b4", "a1", "a2"])
        self.assert_rows_are_the_run_order()


if __name__ == "__main__":
    unittest.main()
