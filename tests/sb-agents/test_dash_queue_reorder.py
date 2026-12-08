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

Run directly:  python3 tests/sb-agents/test_dash_queue_reorder.py
"""

import importlib.util
import json
import random
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
