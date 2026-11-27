#!/usr/bin/env python3
"""Unit tests for dispatching AI review / fix jobs from PRs on the Jobs tab.

Run directly:  python3 tests/sb-agents/test_dash_job_pr_actions.py
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_prs as base  # noqa: E402

dash = base.dash

URL = "https://github.com/my-org/my-core/pull/12"
URL2 = "https://github.com/my-org/my-backend/pull/7"
NO_PR = "No PR here — expand a job's PRs (e) or link one (L)"


def setUpModule():
    base.setUpModule()


def tearDownModule():
    base.tearDownModule()


def job_pr_row(url=URL, **kw):
    row = {"kind": dash.ROW_JOB_PR, "id": f"jobpr:j1:{url}", "job_id": "j1",
           "url": url, "name": "MC#12", "title": "A long title " * 5,
           "checks": "", "indent": 0, "selectable": True}
    row.update(kw)
    return row


def pr_group_row(url=URL):
    return {"kind": dash.ROW_JOBGROUP_HEADER, "id": f"jobgroup:pr:{url}",
            "group_id": f"pr:{url}", "pr_url": url, "name": "MC#12"}


def job_row(prs=()):
    return {"kind": dash.ROW_JOB, "id": "j1", "name": "My job",
            "state": "done", "prs": list(prs)}


def make_dash(rows, tab=dash.TAB_JOBS):
    d = base.make_dash(tab)
    d.rows = rows
    d.pr_by_url = {}
    d._rebuild_rows = lambda: None
    d._skills = lambda: ["review-pr", "fix-pr-checks"]
    d.launches = []
    d._launch_job = lambda *a, **k: d.launches.append((a, k))
    d._confirm = mock.Mock(return_value=True)
    return d


class PrDictTests(unittest.TestCase):
    def test_cache_hit(self):
        d = make_dash([])
        cached = {"url": URL, "title": "cached"}
        d.pr_by_url = {URL: cached}
        self.assertIs(d._pr_dict_for_url(URL), cached)

    def test_parsed_from_url(self):
        pr = make_dash([])._pr_dict_for_url(URL)
        self.assertEqual(
            (pr["repo_short"], pr["number"], pr["title"], pr["is_issue"]),
            ("my-core", 12, "", False),
        )

    def test_junk_url(self):
        self.assertIsNone(make_dash([])._pr_dict_for_url("nope"))

    def test_job_names_tolerate_empty_title(self):
        pr = make_dash([])._pr_dict_for_url(URL)
        self.assertEqual(dash.review_job_name(pr), "Review my-core#12")
        self.assertEqual(dash.fix_job_name(pr), "Fix my-core#12")


class ReviewTests(unittest.TestCase):
    def assert_review(self, d, url=URL, short="my-core#12"):
        self.assertEqual(len(d.launches), 1)
        args, kwargs = d.launches[0]
        self.assertEqual(args, ("REVIEW", f"Review {short}", f"/review-pr {url}"))
        self.assertIs(kwargs["open_after"], False)
        self.assertIn("Dispatched 1", d.flash_msg)
        self.assertNotIn("Jobs tab", d.flash_msg)

    def test_job_pr_row(self):
        d = make_dash([job_pr_row()])
        d._action_pr_review()
        self.assert_review(d)

    def test_pr_group_header(self):
        d = make_dash([pr_group_row()])
        d._action_pr_review()
        self.assert_review(d)

    def test_job_with_two_prs_picks_second(self):
        d = make_dash([job_row([URL, URL2])])
        d._fuzzy_pick = mock.Mock(side_effect=lambda t, items, **k: items[1])
        d._action_pr_review()
        self.assert_review(d, URL2, "my-backend#7")

    def test_job_with_one_pr_skips_picker(self):
        d = make_dash([job_row([URL])])
        d._fuzzy_pick = mock.Mock()
        d._action_pr_review()
        d._fuzzy_pick.assert_not_called()
        self.assert_review(d)

    def test_picker_cancel_is_silent(self):
        d = make_dash([job_row([URL, URL2])])
        d._fuzzy_pick = mock.Mock(return_value=None)
        d._action_pr_review()
        self.assertEqual(d.launches, [])
        d._confirm.assert_not_called()
        self.assertEqual(d.flash_msg, "")

    def test_job_without_prs(self):
        d = make_dash([job_row()])
        d._action_pr_review()
        self.assertEqual(d.launches, [])
        self.assertEqual(d.flash_msg, NO_PR)

    def test_selection_keeps_bulk_semantics(self):
        row = job_pr_row()
        d = make_dash([row])
        d.selected = {row["id"]}
        d._action_pr_review()
        self.assertEqual(d.launches, [])
        self.assertEqual(d.flash_msg, NO_PR)


class FixTests(unittest.TestCase):
    def run_fix(self, categories):
        d = make_dash([job_pr_row()])
        d._edit_and_launch = mock.Mock()
        with mock.patch.object(dash._helper, "load_categories",
                               return_value=categories):
            d._action_pr_fix()
        return d

    def test_job_pr_row(self):
        d = self.run_fix(["FIX"])
        d._edit_and_launch.assert_called_once()
        _, kwargs = d._edit_and_launch.call_args
        self.assertEqual(kwargs["name"], "Fix my-core#12")
        self.assertEqual(kwargs["link_pr_url"], URL)
        self.assertEqual(kwargs["initial"], f"[FIX] /fix-pr-checks {URL}")

    def test_no_category_prefix(self):
        d = self.run_fix([])
        _, kwargs = d._edit_and_launch.call_args
        self.assertEqual(kwargs["initial"], f"/fix-pr-checks {URL}")

    def test_prs_tab_still_requires_selection(self):
        d = make_dash([{"kind": dash.ROW_PR_SECTION, "id": "s", "name": "s"}],
                      tab=dash.TAB_PRS)
        d._action_pr_fix()
        self.assertEqual(d.flash_msg, "Select a PR first")


class ButtonSpanTests(unittest.TestCase):
    def test_spans(self):
        spans = dash.job_pr_button_spans(job_pr_row(), 120)
        self.assertEqual(
            [m for *_, m in spans],
            ["_action_pr_diff", "_action_pr_review", "_action_pr_fix", "_action_pr_fix_loop"],
        )
        self.assertEqual(spans[-1][1], 119)
        for (_, a1, _m), (b0, _b1, _n) in zip(spans, spans[1:]):
            self.assertEqual(b0 - a1, dash.JOB_PR_BUTTONS_GAP)

    def test_too_narrow(self):
        self.assertEqual(dash.job_pr_button_spans(job_pr_row(), 40), [])

    def test_reserve_shortens_title(self):
        row = job_pr_row(title="word " * 40)
        full = dash.job_pr_row_parts(row, 120)[2]
        short = dash.job_pr_row_parts(row, 120, reserve=30)[2]
        self.assertLess(dash.display_width(short), dash.display_width(full))

    def test_plain_format_has_no_buttons(self):
        row = job_pr_row(state="", date_display="", age="", run="", mem="",
                         category="", pinned=False, current=False)
        self.assertNotIn("[R review]", dash.format_row_plain(row))

    def test_draw_row_paints_buttons_at_their_spans(self):
        row = job_pr_row(title="word " * 40)
        d = make_dash([row])
        d._safe_addstr = mock.Mock()
        d._name_geometry = lambda r, w: (None, None)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(5, 120, row, False, False)
        painted = {c.args[2]: c.args[1] for c in d._safe_addstr.call_args_list}
        spans = dash.job_pr_button_spans(row, 120)
        for (x0, _, _), (text, _) in zip(spans, dash.JOB_PR_BUTTONS):
            self.assertEqual(painted.get(f"[{text}]"), x0)
        title_x = next(x for t, x in painted.items() if t.startswith("  word"))
        title = next(t for t in painted if t.startswith("  word"))
        self.assertLessEqual(title_x + dash.display_width(title), spans[0][0])


class MouseTests(unittest.TestCase):
    def test_button_clicks(self):
        row = job_pr_row()
        d = make_dash([row])
        d._layout = lambda: dash.JOBS_LAYOUT
        d._row_height = lambda ri, w: 1
        d._keylog = lambda *a, **k: None
        d._name_overflows = lambda r, w: False
        d.hidden_columns = set()
        d._name_geometry = lambda r, w: (None, None)
        click = dash.curses.BUTTON1_CLICKED
        y = dash.JOBS_LAYOUT.rows_y
        spans = dash.job_pr_button_spans(row, 120)
        names = ("_action_pr_diff", "_action_pr_review", "_action_pr_fix", "_action_pr_fix_loop")
        for (x0, x1, method), name in zip(spans, names):
            self.assertEqual(method, name)
            with mock.patch.object(d, name) as hit, \
                    mock.patch.object(d, "_open_job_pr") as opened:
                d._on_mouse(x0, y, click)
                d._on_mouse(x1 - 1, y, click)
            self.assertEqual(hit.call_count, 2)
            opened.assert_not_called()
        with mock.patch.object(d, "_open_job_pr") as opened:
            d._on_mouse(0, y, click)
        opened.assert_called_once_with(row)


class FooterTests(unittest.TestCase):
    def test_pr_row_footer(self):
        text = make_dash([job_pr_row()])._footer_text(120)
        self.assertIn("d/v=diff  R=review  F=fix", text)
        self.assertIn("L=unlink", text)

    def test_job_row_footer(self):
        text = make_dash([job_row([URL])])._footer_text(120)
        self.assertIn("P=open PRs  R=review  F=fix", text)


if __name__ == "__main__":
    unittest.main()
