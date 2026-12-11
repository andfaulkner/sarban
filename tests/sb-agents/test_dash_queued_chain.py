#!/usr/bin/env python3
"""Unit tests for a chain shown as a queue step in the Jobs tab
(scripts/sb-agents-dash/queue_chains.py and the handlers that use it): its
row is a chain header at the queue's ↳, its steps are listed under it (the
jobs of its run once it runs, a `queued` line for each step not launched
yet), and the queue's own actions work on it.

The helper side (starting and following the run) is test_chain_queue.py.

Run directly:  python3 tests/sb-agents/test_dash_queued_chain.py
"""

import calendar
import importlib.util
import time
import unittest
from pathlib import Path
from unittest import mock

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


def epoch(iso):
    return calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ"))


RUN_START = epoch("2026-01-01T02:59:00Z")


def job(jid, name, created, state="done", **kw):
    return {"_id": jid, "name": name, "state": state,
            "createdAt": created, "updatedAt": created, **kw}


PARENT = job("j1", "Parent job", "2026-01-01T01:00:00Z", "working")
OTHER = job("zz", "Other job", "2026-01-01T05:00:00Z", "idle")
OLD_RUN = job("o1", "[C] Demo [1/3] plan", "2025-12-01T03:00:00Z")
STEP1 = job("s1", "[C] Demo [1/3] plan", "2026-01-01T03:00:00Z")
STEP2 = job("s2", "[C] Demo [2/3] build", "2026-01-01T03:10:00Z", "working")
IDLE_JOBS = [PARENT, OLD_RUN, OTHER]
RUN_JOBS = [PARENT, OLD_RUN, OTHER, STEP1, STEP2]


def chain(qid="c1", after="j1", **kw):
    fields = dict(
        backend="chain", prompt="", name="Demo", chain_path="/p/demo-prompt.md",
        chain_category="C", chain_steps=["plan", "build", "verify"],
    )
    return entry(qid, after, **{**fields, **kw})


FOLLOW = entry("d1", after="queued:c1", name="Follow up")
KEY = "queued:c1"


def rows_for(queue, jobs=IDLE_JOBS, expanded=(), group_mode="none", **kw):
    return dash.prepare_rows(
        jobs, {}, set(), sort_key="date", queue=queue, group_mode=group_mode,
        expanded_chains=set(expanded), **kw,
    )


def header_of(rows, qid="c1"):
    return next(r for r in rows if r.get("qid") == qid)


def kinds_ids(rows):
    return [(r["kind"], r["id"]) for r in rows]


class NameTests(unittest.TestCase):
    def test_cluster_name_is_what_the_step_jobs_are_filed_under(self):
        self.assertEqual(dash.chain_cluster_name("Demo", "C"), "[C] Demo")
        self.assertEqual(dash.chain_cluster_name("Demo"), "Demo")
        # The table drops a trailing " Chain" from a chain's title.
        self.assertEqual(dash.chain_cluster_name("Widget Chain", "C"), "[C] Widget")
        for title, cat in (("Demo", "C"), ("Widget Chain", "C"), ("Plain", "")):
            step = dash._chains.chain_job_title(title, cat) + " [2/3] build"
            self.assertEqual(
                helper.match_chain(step).group(1).strip(),
                dash.chain_cluster_name(title, cat),
            )

    def test_entry_without_recorded_steps_reads_its_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x-prompt.md"
            path.write_text("# Demo\n\ncategory: AIW\n\n## plan\n\ndo\n"
                            "-----[NEXT_PROMPT]-----\n## build\n\nmore\n")
            legacy = entry("c1", backend="chain", prompt="", name="Demo",
                           chain_path=str(path))
            cat, names, meta = dash.queue_chain_info(legacy)
            self.assertEqual((cat, names), ("AIW", ["plan", "build"]))
            self.assertEqual(len(meta), 2)
            self.assertEqual(dash.queue_chain_name(legacy), "[AIW] Demo")
        gone = entry("c2", backend="chain", prompt="", name="Demo",
                     chain_path="/no/such-prompt.md")
        self.assertEqual(dash.queue_chain_info(gone), ("", [], []))

    def test_recorded_steps_win_over_the_file(self):
        self.assertEqual(dash.queue_chain_info(chain()),
                         ("C", ["plan", "build", "verify"], []))

    def test_chain_file_category(self):
        chains = dash._chains
        self.assertEqual(chains.parse_chain_category("# T\n\ncategory: C\n\n## a\n"), "C")
        self.assertEqual(chains.parse_chain_category("# T\n\n## a\ncategory: X\n"), "")
        self.assertEqual(chains.parse_chain_category("category: X\n# T\n\n## a\n"), "")


class QueuedChainRowTests(unittest.TestCase):
    def test_it_is_a_queued_row_dressed_as_a_chain_header(self):
        rows = rows_for([chain(), FOLLOW])
        self.assertEqual(kinds_ids(rows)[:4], [
            (dash.ROW_QUEUE_HEADER, "queuehdr:j1"), (dash.ROW_JOB, "j1"),
            (dash.ROW_QUEUED, KEY), (dash.ROW_QUEUED, "queued:d1"),
        ])
        row = header_of(rows)
        self.assertTrue(row["chain_header"])
        self.assertEqual((row["chain_name"], row["name"]), ("[C] Demo", "Demo"))
        self.assertEqual((row["step_count"], row["total"], row["summary"]),
                         (3, 3, "3 queued"))
        self.assertEqual((row["expanded"], row["chain_started"], row["chain_running"]),
                         (False, False, False))
        self.assertEqual(row["step_ids"], [])
        self.assertEqual(row["state"], "queued")

    def test_unfolded_it_lists_every_step_as_queued(self):
        rows = rows_for([chain(), FOLLOW], expanded={KEY})
        steps = [r for r in rows if r.get("queue_chain") == "c1"]
        self.assertEqual([r["name"] for r in steps], [
            "[C] Demo [1/3] plan", "[C] Demo [2/3] build", "[C] Demo [3/3] verify",
        ])
        self.assertTrue(all(r["kind"] == dash.ROW_CHAIN_STEP and r["_pending"]
                            and r["state"] == "queued" for r in steps))
        self.assertEqual(len({r["id"] for r in steps}), 3)
        # One level deeper than the job the queue hangs off.
        self.assertEqual({r["indent"] for r in steps}, {1})
        # The step queued behind the chain still comes after its steps and
        # the line that closes the chain's block.
        after = rows[rows.index(steps[-1]) + 1:]
        self.assertEqual(
            (after[0]["kind"], after[0]["block"]), (dash.ROW_BLOCK_END, KEY)
        )
        self.assertEqual(after[1]["id"], "queued:d1")

    def test_an_earlier_run_keeps_its_own_accordion(self):
        rows = rows_for([chain()], expanded={KEY})
        tops = [r for r in rows if r["kind"] == dash.ROW_CHAIN_HEADER]
        self.assertEqual([(r["name"], r["step_ids"]) for r in tops],
                         [("[C] Demo", ["o1"])])

    def test_running_it_lists_the_jobs_of_its_run(self):
        queue = [chain(chain_started=RUN_START), FOLLOW]
        rows = rows_for(queue, RUN_JOBS, expanded={KEY})
        row = header_of(rows)
        self.assertEqual((row["chain_running"], row["state"]), (True, "running"))
        self.assertEqual(row["step_ids"], ["s1", "s2"])
        self.assertEqual(row["summary"], "1 done, 1 queued, 1 working")
        steps = [r for r in rows if r.get("queue_chain") == "c1"]
        self.assertEqual([(r["id"], r["state"]) for r in steps[:2]],
                         [("s1", "done"), ("s2", "working")])
        self.assertTrue(steps[2]["_pending"])
        self.assertEqual(steps[2]["name"], "[C] Demo [3/3] verify")
        # The run's jobs are nowhere else; the earlier run's job is.
        self.assertEqual(sum(1 for r in rows if r["id"] in ("s1", "s2")), 2)
        tops = [r for r in rows if r["kind"] == dash.ROW_CHAIN_HEADER]
        self.assertEqual([r["step_ids"] for r in tops], [["o1"]])

    def test_folded_and_running_its_jobs_are_hidden_with_it(self):
        rows = rows_for([chain(chain_started=RUN_START)], RUN_JOBS)
        self.assertFalse(any(r["id"] in ("s1", "s2") for r in rows))
        self.assertEqual(header_of(rows)["summary"], "1 done, 1 queued, 1 working")

    def test_a_grouping_that_lists_steps_flat_keeps_them_in_their_sections(self):
        rows = rows_for([chain(chain_started=RUN_START)], RUN_JOBS,
                        expanded={KEY}, group_mode="state")
        under = [r for r in rows if r.get("queue_chain") == "c1"]
        self.assertEqual([r["name"] for r in under], ["[C] Demo [3/3] verify"])
        flat = [r["id"] for r in rows if r["kind"] == dash.ROW_JOB]
        self.assertIn("s1", flat)
        self.assertIn("s2", flat)
        self.assertEqual(header_of(rows)["summary"], "1 done, 1 queued, 1 working")

    def test_a_failed_chain_keeps_its_steps_and_its_error(self):
        failed = chain(chain_started=RUN_START, error="chain stopped at step 2")
        row = header_of(rows_for([failed], RUN_JOBS))
        self.assertEqual((row["state"], row["chain_started"], row["chain_running"]),
                         ("failed", True, False))
        self.assertEqual(row["step_ids"], ["s1", "s2"])

    def test_a_resumed_run_keeps_the_steps_of_its_first_attempt(self):
        later = epoch("2026-01-01T03:05:00Z")      # after s1, before s2
        resumed = chain(chain_started=later, chain_since=RUN_START)
        self.assertEqual(header_of(rows_for([resumed], RUN_JOBS))["step_ids"],
                         ["s1", "s2"])

    def test_two_runs_of_one_chain_each_take_their_own_jobs(self):
        second = epoch("2026-01-01T03:05:00Z")
        queue = [chain(chain_started=RUN_START, error="stopped"),
                 chain("c2", after="queued:c1", chain_started=second)]
        rows = rows_for(queue, RUN_JOBS)
        self.assertEqual(header_of(rows, "c1")["step_ids"], ["s1"])
        self.assertEqual(header_of(rows, "c2")["step_ids"], ["s2"])

    def test_a_run_with_more_steps_than_were_recorded(self):
        extra = job("s4", "[C] Demo [4/4] ship", "2026-01-01T03:20:00Z", "working")
        row = header_of(rows_for([chain(chain_started=RUN_START)],
                                 RUN_JOBS + [extra]))
        self.assertEqual((row["step_count"], row["total"]), (4, 4))

    def test_no_steps_known(self):
        blank = chain(chain_steps=[], chain_category="")
        rows = rows_for([blank], expanded={KEY})
        row = header_of(rows)
        self.assertEqual((row["total"], row["step_count"]), (0, 0))
        self.assertFalse(any(r.get("queue_chain") for r in rows))
        self.assertEqual(dash.queued_chain_text(row), "Demo")

    def test_orphan_when_the_parent_is_not_listed(self):
        rows = rows_for([chain(after="gone1234")], expanded={KEY})
        row = header_of(rows)
        self.assertTrue(row["orphan"])
        steps = [r for r in rows if r.get("queue_chain") == "c1"]
        self.assertEqual({r["indent"] for r in steps}, {1})

    def test_a_step_can_head_its_own_queue(self):
        queue = [chain(chain_started=RUN_START), entry("x1", after="s2")]
        rows = rows_for(queue, RUN_JOBS, expanded={KEY})
        ids = [r["id"] for r in rows]
        self.assertLess(ids.index("s2"), ids.index("queued:x1"))
        self.assertEqual(ids.count("queued:x1"), 1)

    def test_pending_rows_have_no_id_text(self):
        rows = rows_for([chain()], expanded={KEY})
        pending = next(r for r in rows if r.get("_pending"))
        cells = dict(dash.job_row_cells(pending))
        self.assertEqual(cells["id"].strip(), "")

    def test_pending_steps_carry_model_and_effort_from_metadata(self):
        meta = [
            {"model": "sonnet", "effort": "high"},
            {"model": "opus", "effort": "low"},
            {"model": "haiku", "effort": "medium"},
        ]
        q = [chain(chain_step_metadata=meta), FOLLOW]
        rows = rows_for(q, expanded={KEY})
        steps = [r for r in rows if r.get("queue_chain") == "c1"]
        self.assertEqual(len(steps), 3)
        self.assertEqual(
            [(s["model"], s["effort"]) for s in steps],
            [("sonnet", "high"), ("opus", "low"), ("haiku", "medium")],
        )

    def test_pending_steps_without_metadata_have_empty_model_effort(self):
        q = [chain(), FOLLOW]
        rows = rows_for(q, expanded={KEY})
        steps = [r for r in rows if r.get("queue_chain") == "c1"]
        self.assertTrue(all(s["model"] == "" and s["effort"] == "" for s in steps))


class QueueHeaderTests(unittest.TestCase):
    def header(self, queue, jobs=IDLE_JOBS, **kw):
        return next(r for r in rows_for(queue, jobs, **kw)
                    if r["kind"] == dash.ROW_QUEUE_HEADER)

    def test_a_queued_chain_counts_as_queued(self):
        h = self.header([chain(), FOLLOW])
        self.assertEqual((h["queue_count"], h["queue_running"], h["head_state"]),
                         (2, 0, "working"))

    def test_a_running_chain_is_under_way_not_queued(self):
        h = self.header([chain(chain_started=RUN_START), FOLLOW], RUN_JOBS)
        self.assertEqual((h["queue_count"], h["queue_running"], h["head_state"]),
                         (1, 1, "running"))
        self.assertEqual(h["qids"], ["c1", "d1"])

    def test_a_folded_queue_says_running(self):
        h = self.header([chain(chain_started=RUN_START)], RUN_JOBS,
                        collapsed_queues={"j1"})
        text = "".join(t for t, _ in dash.queue_header_segments(h, 200))
        self.assertIn("running", text)
        self.assertNotIn("queued", text)

    def test_a_failed_chain_counts_as_failed(self):
        h = self.header([chain(chain_started=RUN_START, error="x"), FOLLOW], RUN_JOBS)
        self.assertEqual((h["queue_failed"], h["queue_running"]), (1, 0))


class PlainRenderTests(unittest.TestCase):
    def lines(self, queue, jobs=IDLE_JOBS, hidden=frozenset(), **kw):
        return [dash.format_row_plain(r, hidden=set(hidden))
                for r in rows_for(queue, jobs, **kw)]

    def find(self, lines, needle):
        return next(line for line in lines if needle in line)

    def test_header_line(self):
        line = self.find(self.lines([chain(), FOLLOW]), "⛓ [C] Demo")
        self.assertIn("↳ ▸ ⛓ [C] Demo (3/3 steps: 3 queued) — 3 steps hidden", line)

    def test_its_glyph_is_under_the_queued_rows_glyph(self):
        for hidden in (set(), {"id"}, {"pin"}, {"state"}, {"done", "icon"},
                       {"id", "pin", "done", "icon"}):
            lines = self.lines([chain(), FOLLOW], hidden=hidden)
            chain_line = self.find(lines, "⛓ [C] Demo")
            plain_line = self.find(lines, "Follow up")
            self.assertEqual(
                dash.display_width(chain_line[:chain_line.index("↳")]),
                dash.display_width(plain_line[:plain_line.index("↳")]),
                sorted(hidden),
            )

    def test_unfolded_arrow_and_no_hidden_note(self):
        line = self.find(self.lines([chain()], expanded={KEY}), "⛓ [C] Demo (")
        self.assertIn("↳ ▾ ⛓ [C] Demo (3/3 steps: 3 queued)", line)
        self.assertNotIn("hidden", line)

    def test_paused_and_failed_notes(self):
        paused = self.find(self.lines([chain(paused=True)]), "⛓ [C] Demo")
        self.assertTrue(paused.endswith("· paused"))
        failed = self.find(
            self.lines([chain(chain_started=RUN_START, error="chain stopped at step 2")],
                       RUN_JOBS), "↳ ▸ ⛓ [C] Demo",
        )
        self.assertTrue(failed.endswith("· chain stopped at step 2"))
        self.assertNotIn("paused", failed)

    def test_no_complete_mark_while_it_is_a_queue_step(self):
        """Every step of a failed chain has ended, but it is not complete."""
        steps = [job("s1", "[C] Demo [1/2] plan", "2026-01-01T03:00:00Z"),
                 job("s2", "[C] Demo [2/2] build", "2026-01-01T03:10:00Z", "failed")]
        short = chain(chain_steps=["plan", "build"], chain_started=RUN_START,
                      error="chain stopped at step 2: build (failed)")
        line = self.find(self.lines([short], [PARENT, *steps]), "⛓ [C] Demo")
        self.assertIn("↳ ▸ ⛓ [C] Demo (2/2 steps: 1 done, 1 failed)", line)
        self.assertNotIn("✅", line)

    def test_a_running_chain_does_not_say_paused(self):
        line = self.find(
            self.lines([chain(chain_started=RUN_START, paused=True)], RUN_JOBS),
            "↳ ▸ ⛓ [C] Demo",
        )
        self.assertNotIn("paused", line)


class DrawTests(unittest.TestCase):
    def draw(self, rows, hidden=frozenset(), w=170, cursor=None):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = tq.Grid(len(rows) + 1, w)
        d.hidden_columns = set(hidden)
        d.expanded_names = set()
        d.show_full_name = False
        d.sort_idx = d.group_idx = 0
        d.zombie_mode = False
        d.panel_hosted = False
        d.panel_job = None
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            for y, row in enumerate(rows):
                d._draw_row(y, w, row, y == cursor, False)
        return d.scr

    def test_drawn_as_the_plain_render_says(self):
        for queue, jobs, expanded in (
            ([chain(), FOLLOW], IDLE_JOBS, ()),
            ([chain(paused=True), FOLLOW], IDLE_JOBS, (KEY,)),
            ([chain(chain_started=RUN_START), FOLLOW], RUN_JOBS, (KEY,)),
            ([chain(chain_started=RUN_START, error="boom")], RUN_JOBS, ()),
        ):
            rows = rows_for(queue, jobs, expanded=expanded)
            grid = self.draw(rows)
            for y, row in enumerate(rows):
                if not row.get("chain_header"):
                    continue
                # The grid keeps cells: a zero-width mark (the icon's
                # variation selector) has none.
                plain = "".join(
                    ch for ch in dash.format_row_plain(row) if dash.char_width(ch)
                )
                self.assertEqual("".join(grid.text[y]).rstrip(), plain.rstrip())

    def test_glyph_column_matches_the_queued_rows(self):
        for hidden in (set(), {"id", "pin"}, {"state"}):
            rows = rows_for([chain(), FOLLOW])
            grid = self.draw(rows, hidden)
            ys = {r["id"]: y for y, r in enumerate(rows)}
            self.assertEqual(
                grid.cell_x(ys[KEY], "↳"), grid.cell_x(ys["queued:d1"], "↳"),
                sorted(hidden),
            )

    def test_narrow_screen_cuts_the_text_not_the_row(self):
        rows = rows_for([chain(chain_started=RUN_START, error="e" * 80)], RUN_JOBS)
        grid = self.draw(rows, w=60)
        y = next(i for i, r in enumerate(rows) if r.get("chain_header"))
        self.assertIn("⛓", "".join(grid.text[y]))

    def test_unfolded_steps_are_a_block_inside_the_queues_block(self):
        rows = rows_for([chain(), FOLLOW], expanded={KEY})
        by_id = {r["id"]: r for r in rows}
        header, follow = by_id[KEY], by_id["queued:d1"]
        steps = [r for r in rows if r.get("queue_chain") == "c1"]
        # The chain and the step behind it: in the queue's block only.
        self.assertEqual((header["tree"], header["shift"]), ((-2,), 2))
        self.assertEqual((follow["tree"], follow["shift"]), ((-2,), 2))
        # Its steps: a second line under the chain's own fold arrow, which
        # is right of its ↳; their text starts two cells right of its text.
        self.assertEqual({(r["tree"], r["shift"]) for r in steps}, {((-2, 4), 8)})
        self.assertEqual({r["pad"] for r in rows if "pad" in r}, {0})
        grid = self.draw(rows)
        ys = {r["id"]: y for y, r in enumerate(rows)}
        link_x = grid.cell_x(ys[KEY], "↳")
        arrow_x = grid.cell_x(ys[KEY], "▾")
        self.assertEqual(arrow_x, link_x + 2)
        self.assertEqual(link_x, grid.cell_x(ys["queued:d1"], "↳"))
        for step in steps:
            y = ys[step["id"]]
            self.assertEqual(grid.text[y][arrow_x], dash.TREE_LINE)
            self.assertEqual(grid.cell_x(y, "queued"), arrow_x + 4)
        end = ys[f"end:{KEY}"]
        self.assertEqual(grid.text[end][arrow_x], dash.BLOCK_END_CORNER)
        # The queue's own line goes on past the chain, down to its own end.
        queue_x = link_x - 4
        for y in range(ys[KEY], ys["queued:d1"] + 1):
            self.assertEqual(grid.text[y][queue_x], dash.TREE_LINE, y)
        self.assertEqual(grid.text[ys["queued:d1"] + 1][queue_x], dash.BLOCK_END_CORNER)


class ChainDash(tq.DashBase):
    """A dashboard over a temp jobs dir with a chain queued behind j2."""

    QUEUE = None

    def setUp(self):
        super().setUp()
        queue = self.QUEUE if self.QUEUE is not None else [
            chain(after="j2"), entry("d1", after="queued:c1", name="Follow up"),
        ]
        helper.write_queue(self.jobs_dir, queue)
        self.d.reload()
        self.d.goto(dash.ROW_QUEUED, qid="c1")

    def row(self):
        return self.d.rows[self.d.cursor]

    def run_started(self, **fields):
        """Mark the chain as started, with two step jobs of its run."""
        started = epoch("2026-01-01T03:59:00Z")
        tq.write_state(self.jobs_dir, "st1", name="[C] Demo [1/3] plan",
                       createdAt="2026-01-01T04:00:00Z")
        tq.write_state(self.jobs_dir, "st2", name="[C] Demo [2/3] build",
                       state="working", createdAt="2026-01-01T04:10:00Z")
        queue = self.queue()
        queue[0].update(chain_started=started, chain_since=started, **fields)
        helper.write_queue(self.jobs_dir, queue)
        self.d.reload()
        self.d.goto(dash.ROW_QUEUED, qid="c1")


class FoldTests(ChainDash):
    def test_enter_unfolds_and_folds_and_never_launches(self):
        d = self.d
        with mock.patch.object(helper, "start_chain_entry") as start, \
                mock.patch.object(helper, "launch_queued") as launch:
            d._enter_job()
            self.assertTrue(self.row()["expanded"])
            self.assertEqual(self.row()["id"], KEY)
            self.assertEqual(sum(1 for r in d.rows if r.get("queue_chain")), 3)
            d._enter_job()
            self.assertFalse(self.row()["expanded"])
        start.assert_not_called()
        launch.assert_not_called()
        self.assertEqual(len(self.queue()), 2)

    def test_e_toggles(self):
        self.d._toggle_expand()
        self.assertIn(KEY, self.d.expanded_chains)
        self.d._toggle_expand()
        self.assertNotIn(KEY, self.d.expanded_chains)

    def test_fold_state_survives_a_reload_and_is_saved(self):
        d = self.d
        d._toggle_expand()
        d.reload()
        self.assertIn(KEY, d.expanded_chains)
        self.assertIn(KEY, dash._load_expanded_chains())

    def test_fold_state_goes_when_the_entry_does(self):
        d = self.d
        d._toggle_expand()
        helper.remove_queue_entry(self.jobs_dir, "c1")
        d.reload()
        d._persist_expanded()
        self.assertNotIn(KEY, d.expanded_chains)

    def test_left_folds_it_then_folds_the_queue(self):
        d = self.d
        d._toggle_expand()
        d._collapse_chain_at_cursor()
        self.assertFalse(self.row()["expanded"])
        self.assertEqual(self.row()["id"], KEY)
        d._collapse_chain_at_cursor()
        self.assertEqual(self.row()["kind"], dash.ROW_QUEUE_HEADER)

    def test_left_on_a_step_folds_the_chain_onto_its_header(self):
        d = self.d
        d._toggle_expand()
        d.cursor += 2
        self.assertEqual(self.row().get("queue_chain"), "c1")
        d._collapse_chain_at_cursor()
        self.assertEqual(self.row()["id"], KEY)
        self.assertFalse(self.row()["expanded"])

    def test_expand_all_takes_it_along(self):
        d = self.d
        d._action_expand_all()
        self.assertIn(KEY, d.expanded_chains)
        d._action_expand_all()
        self.assertNotIn(KEY, d.expanded_chains)

    def test_a_step_under_it_can_be_revealed(self):
        self.run_started()
        d = self.d
        self.assertFalse(any(r["id"] == "st2" for r in d.rows))
        self.assertTrue(d._reveal_job("st2"))
        self.assertEqual(self.row()["id"], "st2")
        self.assertIn(KEY, d.expanded_chains)

    def test_pending_step_says_it_has_not_started(self):
        d = self.d
        d._toggle_expand()
        d.cursor += 1
        d._enter_job()
        self.assertIn("hasn't started", d.flash_msg)


class StartNowTests(ChainDash):
    def test_start_now_keeps_it_in_the_queue(self):
        d = self.d
        with mock.patch.object(
            helper, "_chain_watch_start", return_value=(1234, ""),
        ) as start, mock.patch.object(helper, "launch_queued") as launch:
            d._action_launch_queued_now(self.row())
        start.assert_called_once()
        launch.assert_not_called()
        q = {e["id"]: e for e in self.queue()}
        self.assertEqual(q["c1"]["chain_started"], 1234)
        # What is queued behind it still waits for it.
        self.assertEqual(q["d1"]["after"], ["queued:c1"])
        self.assertEqual((self.row()["id"], self.row()["state"]), (KEY, "running"))
        self.assertIn("Chain started", d.flash_msg)

    def test_declined(self):
        self.d._confirm = lambda *a, **k: False
        with mock.patch.object(helper, "start_chain_entry") as start:
            self.d._action_launch_queued_now(self.row())
        start.assert_not_called()

    def test_start_error_shows_and_marks_it_failed(self):
        d = self.d
        with mock.patch.object(helper, "_chain_watch_start",
                               return_value=(0, "chain file not found: /p/x")):
            d._action_launch_queued_now(self.row())
        self.assertIn("Chain not started", d.flash_msg)
        self.assertEqual(self.row()["state"], "failed")

    def test_a_running_chain_is_not_started_again(self):
        self.run_started()
        with mock.patch.object(helper, "start_chain_entry") as start:
            self.d._action_launch_queued_now(self.row())
        start.assert_not_called()
        self.assertIn("already running", self.d.flash_msg)

    def test_a_failed_chain_asks_to_resume(self):
        self.run_started(error="chain stopped at step 2")
        asked = []
        self.d._confirm = lambda q, items=None: asked.append((q, items)) or True
        with mock.patch.object(helper, "_chain_watch_start",
                               return_value=(9999, "")) as start:
            self.d._action_launch_queued_now(self.row())
        self.assertEqual(asked[0][0], "Start this chain again?")
        self.assertIn("resumes", " ".join(asked[0][1]))
        self.assertEqual(start.call_args[1], {"resume": True})
        self.assertEqual(self.row()["state"], "running")

    def test_queue_editor_enter_goes_the_same_way(self):
        d = self.d
        nodes = dash.chain_tree_nodes("j2", "Job j2", "done", self.queue())
        stub = d._queued_stub(nodes[1])
        self.assertTrue(stub["chain_header"])
        with mock.patch.object(helper, "_chain_watch_start",
                               return_value=(1234, "")), \
                mock.patch.object(helper, "launch_queued") as launch:
            d._action_launch_queued_now(stub)
        launch.assert_not_called()
        self.assertEqual(self.queue()[0]["chain_started"], 1234)


class RemoveTests(ChainDash):
    def remove(self):
        """x, confirmed -> the question and its lines as one text. The box
        does not cut its title, so the title has to fit in it."""
        asked = []
        self.d._confirm = lambda q, items=None: asked.append((q, items)) or True
        self.d._action_kill()
        question, lines = asked[0]
        self.assertLessEqual(len(question), 60)
        return " ".join([question, *lines])

    def test_a_queued_chain_will_not_run(self):
        question = self.remove()
        self.assertIn("will not run", question)
        self.assertEqual([e["id"] for e in self.queue()], ["d1"])
        self.assertEqual(self.queue()[0]["after"], ["j2"])
        self.assertEqual(self.row()["id"], "j2")
        self.assertIn("Removed queued chain", self.d.flash_msg)

    def test_a_running_chain_keeps_running(self):
        self.run_started()
        question = self.remove()
        self.assertIn("keeps running", question)
        self.assertIn("still running", self.d.flash_msg)
        self.assertEqual([e["id"] for e in self.queue()], ["d1"])
        # Its jobs are an ordinary chain again.
        tops = [r for r in self.d.rows if r["kind"] == dash.ROW_CHAIN_HEADER]
        self.assertEqual([r["step_ids"] for r in tops], [["st1", "st2"]])

    def test_a_failed_chain(self):
        self.run_started(error="chain stopped at step 2")
        self.assertIn("failed chain", self.remove())
        self.assertEqual([e["id"] for e in self.queue()], ["d1"])

    def test_declined(self):
        self.d._confirm = lambda *a, **k: False
        self.d._action_kill()
        self.assertEqual(len(self.queue()), 2)


class EditRefusalTests(ChainDash):
    def assert_refused(self):
        self.assertEqual(self.d.flash_msg, dash.QUEUE_CHAIN_EDIT_MSG)
        e = self.queue()[0]
        self.assertEqual((e["name"], e["prompt"], e["backend"]), ("Demo", "", "chain"))

    def test_rename(self):
        self.d._input_prompt = mock.Mock(return_value="New name")
        self.d._action_rename()
        self.d._input_prompt.assert_not_called()
        self.assert_refused()

    def test_model_and_effort(self):
        self.d._action_queued_model_effort()
        self.assert_refused()

    def test_backend(self):
        self.d._action_queued_backend()
        self.assert_refused()

    def test_edit_prompt_in_the_queue_editor(self):
        self.d._edit_text = mock.Mock(return_value="new prompt")
        self.assertFalse(self.d._queued_edit_prompt(self.queue()[0]))
        self.d._edit_text.assert_not_called()
        self.assert_refused()

    def test_duplicate_points_at_the_launcher(self):
        self.d._edit_and_launch = mock.Mock()
        self.d._action_duplicate()
        self.d._edit_and_launch.assert_not_called()
        self.assertIn("chain launcher", self.d.flash_msg)

    def test_i_and_v_show_the_chain_file(self):
        shown = []
        self.d._show_text_modal = lambda title, sections, **kw: shown.append(
            (title, dict(sections), kw)
        )
        self.d._action_view_prompt()
        self.d._peek_job()
        self.assertEqual(len(shown), 2)
        title, sections, kw = shown[0]
        self.assertIn("Queued chain", title)
        self.assertEqual(sections["Chain file"], "/p/demo-prompt.md")
        self.assertEqual(sections["Runs after"], "j2")
        self.assertEqual(kw["copy_text"], "/p/demo-prompt.md")


class QueueActionTests(ChainDash):
    def test_p_pauses_and_resumes_a_queued_chain(self):
        d = self.d
        d._action_pin()
        self.assertTrue(self.queue()[0]["paused"])
        self.assertEqual(self.row()["state"], helper.STATE_PAUSED)
        d._action_pin()
        self.assertFalse(self.queue()[0].get("paused"))

    def test_p_on_a_running_chain_points_at_k_and_z(self):
        self.run_started()
        self.d._action_pin()
        self.assertEqual(self.d.flash_msg, dash.QUEUE_CHAIN_RUNNING_MSG)
        self.assertFalse(self.queue()[0].get("paused"))

    def test_move_swaps_it_with_the_step_behind_it(self):
        self.d._action_move(1)
        q = {e["id"]: e for e in self.queue()}
        self.assertEqual(q["d1"]["after"], ["j2"])
        self.assertEqual(q["c1"]["after"], ["queued:d1"])
        self.assertEqual(self.row()["id"], KEY)

    def test_a_job_can_be_queued_behind_it(self):
        self.d._edit_text = lambda *a, **k: "Then this"
        self.d._action_queue_after()
        added = [e for e in self.queue() if e["id"] not in ("c1", "d1")]
        self.assertEqual(added[0]["after"], ["queued:c1"])

    def test_k_and_z_reach_the_steps_of_a_running_chain(self):
        self.run_started()
        self.assertEqual(self.d._queued_chain_step_ids(), ["st1", "st2"])

    def test_k_and_z_leave_other_rows_to_the_usual_rules(self):
        self.assertIsNone(self.d._queued_chain_step_ids())     # not running
        self.run_started()
        self.d.selected = {"j1"}
        self.assertIsNone(self.d._queued_chain_step_ids())     # a selection
        self.d.selected = set()
        self.d.goto(dash.ROW_QUEUED, qid="d1")
        self.assertIsNone(self.d._queued_chain_step_ids())     # a plain queued row

    def test_q_on_one_of_its_steps_is_refused(self):
        self.run_started()
        d = self.d
        d._toggle_expand()
        d.goto(dash.ROW_CHAIN_STEP, id="st2")
        d._fuzzy_pick = mock.Mock()
        d._action_move_to_queue()
        d._fuzzy_pick.assert_not_called()
        self.assertIn("already a queue step", d.flash_msg)

    def test_chains_only_filter_keeps_the_job_its_queue_hangs_off(self):
        d = self.d
        d.only_chains = True
        kept = d._only_chain_jobs(d.jobs)
        self.assertEqual([j["_id"] for j in kept], ["j2"])


class ActionMenuTests(unittest.TestCase):
    def entries(self, **kw):
        row = header_of(rows_for([chain(**kw), FOLLOW],
                                 RUN_JOBS if "chain_started" in kw else IDLE_JOBS))
        return row, dash.job_action_entries(row, 0)

    def methods(self, entries):
        return [e[2] for e in entries]

    def test_queued(self):
        row, entries = self.entries()
        labels = [e[0] for e in entries]
        self.assertEqual(entries[0], ("Expand / collapse chain", "Enter / e",
                                      "_toggle_expand", ()))
        self.assertIn(("Start now (skip the wait)…", "",
                       "_action_launch_queued_now", (row,)), entries)
        self.assertIn("Pause (the queue will skip it)", labels)
        self.assertIn("Remove from queue", labels)
        for method in ("_action_queue_after", "_action_queue_after_devin",
                       "_action_queue_editor", "_action_kill", "_peek_job"):
            self.assertIn(method, self.methods(entries))
        self.assertEqual(self.methods(entries).count("_action_move"), 2)

    def test_nothing_that_edits_a_job(self):
        _row, entries = self.entries()
        for method in ("_action_rename", "_action_queued_backend",
                       "_action_queued_model_effort", "_action_view_prompt"):
            self.assertNotIn(method, self.methods(entries))

    def test_paused(self):
        _row, entries = self.entries(paused=True)
        self.assertIn("Unpause (the queue starts it at its turn)",
                      [e[0] for e in entries])

    def test_running(self):
        _row, entries = self.entries(chain_started=RUN_START)
        methods = self.methods(entries)
        self.assertIn("_action_stop", methods)
        self.assertIn("_action_pause", methods)
        self.assertNotIn("_action_launch_queued_now", methods)
        self.assertNotIn("_action_pin", methods)
        self.assertIn("Take out of the queue (the chain keeps running)",
                      [e[0] for e in entries])

    def test_failed(self):
        row, entries = self.entries(chain_started=RUN_START, error="boom")
        self.assertIn(("Start again (resumes after the completed steps)…", "",
                       "_action_launch_queued_now", (row,)), entries)
        self.assertNotIn("_action_stop", self.methods(entries))

    def test_a_plain_queued_row_is_unchanged(self):
        row = next(r for r in rows_for([chain(), FOLLOW]) if r.get("qid") == "d1")
        methods = self.methods(dash.job_action_entries(row, 0))
        self.assertIn("_action_queued_backend", methods)
        self.assertEqual(methods[0], "_enter_job")


class LauncherTests(tq.DashBase):
    CHAIN = {
        "path": "/p/demo-prompt.md", "rel": "docs/prompts/demo-prompt.md",
        "title": "Demo", "category": "C", "steps": 3,
        "step_names": ["plan", "build", "verify"], "status": "never",
    }

    def test_q_records_what_the_file_says(self):
        d = self.d
        d._fuzzy_pick = lambda title, targets, *a, **k: next(
            t for t in targets if t["root"] == "j2"
        )
        with mock.patch.object(d, "_job_live", return_value=True):
            self.assertTrue(d._enqueue_chain(self.CHAIN))
        [e] = self.queue()
        self.assertEqual(
            (e["backend"], e["after"], e["name"], e["chain_path"],
             e["chain_category"], e["chain_steps"], e["prompt"]),
            ("chain", ["j2"], "Demo", "/p/demo-prompt.md", "C",
             ["plan", "build", "verify"], ""),
        )
        row = d.rows[d.cursor]
        self.assertEqual((row["id"], row["chain_name"]),
                         (f"queued:{e['id']}", "[C] Demo"))
        self.assertIn("Queued chain", d.flash_msg)

    def test_q_while_the_queues_first_step_is_launching(self):
        """j2 → q1 → q2, and q1 is out of the queue with no job yet. The
        chain goes behind q2, not behind j2 on its own."""
        d = self.d
        helper.write_queue(self.jobs_dir, [
            tq.entry("q1", after="j2"), tq.entry("q2", after="queued:q1"),
        ])
        helper.claim_queue_entry(self.jobs_dir, "q1")
        d.reload()
        d._fuzzy_pick = lambda title, targets, *a, **k: next(
            t for t in targets if t["root"] == "j2"
        )
        with mock.patch.object(d, "_job_live", return_value=True):
            self.assertTrue(d._enqueue_chain(self.CHAIN))
        after = {e["id"]: e["after"] for e in self.queue()}
        [new] = [qid for qid in after if qid != "q2"]
        self.assertEqual(after, {"q2": ["queued:q1"], new: ["queued:q2"]})

    def collect(self, queue, status="done"):
        d = self.d
        d.queue = queue
        found = [{**self.CHAIN, "status": status, "jobs": []}]
        with mock.patch.object(dash._chains, "collect_chains", return_value=found):
            return d._chain_launcher_collect("/p")[0]["status"]

    def test_launcher_says_queued_only_while_it_waits(self):
        self.assertEqual(self.collect([chain()]), "queued")
        self.assertEqual(self.collect([chain(paused=True)]), "queued")
        self.assertEqual(self.collect([]), "done")
        self.assertEqual(self.collect([chain(error="could not start")]), "done")
        self.assertEqual(
            self.collect([chain(chain_started=5, error="step 2")], "failed"), "failed"
        )
        self.assertEqual(self.collect([chain(chain_started=5)], "running"), "running")

    def test_pending_names_are_found_under_the_cluster_name(self):
        d = self.d
        found = [{**self.CHAIN, "all_step_names": self.CHAIN["step_names"],
                  "step_metadata": [{"model": "sonnet", "effort": "high"}] * 3},
                 {**self.CHAIN, "title": "Widget Chain", "category": "",
                  "all_step_names": ["a"],
                  "step_metadata": [{"model": "opus", "effort": "low"}]}]
        with mock.patch.object(dash._chains, "collect_chains", return_value=found):
            names = d._build_chain_pending_names()
        self.assertEqual(names["[C] Demo"]["names"], ["plan", "build", "verify"])
        self.assertEqual(names["Demo"]["names"], ["plan", "build", "verify"])
        self.assertEqual(names["Widget"]["names"], ["a"])
        self.assertEqual(len(names["[C] Demo"]["metadata"]), 3)
        self.assertEqual(names["Widget"]["metadata"][0]["model"], "opus")


if __name__ == "__main__":
    unittest.main()
