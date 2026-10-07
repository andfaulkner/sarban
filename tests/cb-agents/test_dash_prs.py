#!/usr/bin/env python3
"""Unit tests for the PRs tab in cb-agents-dash.

Never calls the real `gh` or `open`.

Run directly:  python3 tests/cb-agents/test_dash_prs.py
"""

import curses
import importlib.util
import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def gh_item(number, title, created, repo="mfd", author="alice", draft=False):
    return {
        "number": number,
        "title": title,
        "url": f"https://github.com/cloudbeds/{repo}/pull/{number}",
        "repository": {"name": repo, "nameWithOwner": f"cloudbeds/{repo}"},
        "isDraft": draft,
        "createdAt": created,
        "updatedAt": created,
        "author": {"login": author},
    }


def completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def make_pr(number, repo="mfd", title="Fix thing", created="2026-01-01T00:00:00Z",
            author="alice", draft=False):
    return dash.normalize_prs(
        [gh_item(number, title, created, repo, author, draft)], "mine"
    )[0]


def make_dash(tab=dash.TAB_JOBS):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 120)
    d.tab = tab
    d._tab_state = {}
    d.cursor = 0
    d.scroll = 0
    d.selected = set()
    d.search = ""
    d.searching = False
    d.rows = []
    d.jobs = []
    d.prs_mine = []
    d.prs_review = []
    d.prs_fetched_at = None
    d.prs_error = ""
    d.zombie_mode = False
    d.flash_msg = ""
    d.fetch_calls = 0
    d._rebuild_rows = lambda: None

    def fake_fetch():
        d.fetch_calls += 1
        d.prs_fetched_at = 1.0

    d._fetch_prs = fake_fetch
    return d


class FetchTests(unittest.TestCase):
    def test_argv_mine(self):
        argv = dash.gh_search_prs_argv("mine")
        self.assertIn("--author=@me", argv)
        self.assertIn("--state=open", argv)
        i = argv.index("--sort")
        self.assertEqual(argv[i + 1], "created")

    def test_argv_review(self):
        argv = dash.gh_search_prs_argv("review")
        self.assertIn("--review-requested=@me", argv)
        self.assertNotIn("--author=@me", argv)

    def test_fetch_normalizes_and_sorts_newest_first(self):
        data = [
            gh_item(1, "old", "2026-01-01T00:00:00Z", author="bob"),
            gh_item(2, "new", "2026-03-01T00:00:00Z", repo="mfd-core", draft=True),
        ]
        runner = mock.Mock(return_value=completed(0, json.dumps(data)))
        prs, err = dash.fetch_prs("mine", runner=runner)
        self.assertEqual(err, "")
        self.assertEqual([p["number"] for p in prs], [2, 1])
        self.assertEqual(prs[0]["repo_short"], "mfd-core")
        self.assertEqual(prs[0]["repo"], "cloudbeds/mfd-core")
        self.assertIs(prs[0]["is_draft"], True)
        self.assertEqual(prs[1]["author"], "bob")
        self.assertIs(prs[1]["is_draft"], False)
        self.assertEqual(prs[0]["id"], prs[0]["url"])

    def test_fetch_nonzero_exit(self):
        runner = mock.Mock(return_value=completed(1, "", "bad creds\nmore"))
        self.assertEqual(
            dash.fetch_prs("review", runner=runner), ([], "bad creds")
        )

    def test_fetch_timeout_does_not_raise(self):
        runner = mock.Mock(side_effect=subprocess.TimeoutExpired("gh", 30))
        prs, err = dash.fetch_prs("mine", runner=runner)
        self.assertEqual(prs, [])
        self.assertTrue(err)

    def test_fetch_missing_gh(self):
        runner = mock.Mock(side_effect=FileNotFoundError("gh"))
        prs, err = dash.fetch_prs("mine", runner=runner)
        self.assertEqual((prs, bool(err)), ([], True))


class BuildRowsTests(unittest.TestCase):
    def setUp(self):
        self.mine = [make_pr(756, title="Add tabs"), make_pr(12, title="Other")]
        self.review = [make_pr(99, repo="mfd-core", title="Review me")]

    def test_sections_and_rows(self):
        rows = dash.build_pr_rows(self.mine, self.review)
        kinds = [r["kind"] for r in rows]
        self.assertEqual(
            kinds,
            [dash.ROW_PR_SECTION, dash.ROW_PR, dash.ROW_PR,
             dash.ROW_PR_SECTION, dash.ROW_PR],
        )
        self.assertEqual(rows[0]["name"], "My PRs (2)")
        self.assertEqual(rows[3]["name"], "Review requested (1)")
        self.assertFalse(rows[0]["selectable"])
        self.assertFalse(rows[3]["selectable"])
        self.assertTrue(rows[1]["selectable"])
        self.assertEqual([r["number"] for r in rows if r["kind"] == dash.ROW_PR],
                         [756, 12, 99])

    def test_filter_by_number(self):
        rows = dash.build_pr_rows(self.mine, self.review, "#756")
        prs = [r for r in rows if r["kind"] == dash.ROW_PR]
        self.assertEqual([r["number"] for r in prs], [756])
        self.assertEqual(rows[0]["name"], "My PRs (1)")
        self.assertEqual(rows[2]["name"], "Review requested (0)")

    def test_empty(self):
        rows = dash.build_pr_rows([], [])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "No open PRs")
        self.assertFalse(rows[0]["selectable"])


class HelperTests(unittest.TestCase):
    def test_review_skill_name(self):
        self.assertEqual(dash.review_skill_name(["foo", "review-pr"]), "review-pr")
        self.assertEqual(dash.review_skill_name(["cb:review"]), "cb:review")
        self.assertEqual(dash.review_skill_name([]), "cb:review")

    def test_review_job_name_and_prompt(self):
        pr = make_pr(12079, title="x" * 100)
        name = dash.review_job_name(pr)
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.startswith("Review mfd#12079: "))
        self.assertEqual(
            dash.review_job_prompt("review-pr", pr),
            "/review-pr https://github.com/cloudbeds/mfd/pull/12079",
        )

    def test_open_urls_platform_command(self):
        opener = mock.Mock()
        with mock.patch.object(dash.sys, "platform", "darwin"):
            self.assertEqual(dash.open_urls(["u1", "u2"], opener=opener), 2)
        self.assertEqual(opener.call_args_list[0].args[0], ["open", "u1"])
        opener = mock.Mock()
        with mock.patch.object(dash.sys, "platform", "linux"):
            dash.open_urls(["u1"], opener=opener)
        self.assertEqual(opener.call_args.args[0], ["xdg-open", "u1"])

    def test_pr_age(self):
        now = dash.datetime.datetime(2026, 1, 10, tzinfo=dash.datetime.timezone.utc)
        self.assertEqual(dash.pr_age("2026-01-09T23:55:00Z", now), "5m")
        self.assertEqual(dash.pr_age("2026-01-09T21:00:00Z", now), "3h")
        self.assertEqual(dash.pr_age("2026-01-08T00:00:00Z", now), "2d")
        self.assertEqual(dash.pr_age("2025-12-20T00:00:00Z", now), "3w")

    def test_row_parts_and_plain(self):
        draft = make_pr(756, draft=True)
        ready = make_pr(757, title="t" * 300)
        self.assertEqual(dash.pr_row_parts(draft, 120)[1], "Draft ")
        self.assertEqual(dash.pr_row_parts(ready, 120)[1], "Ready ")
        parts = dash.pr_row_parts(ready, 100)
        self.assertLessEqual(len("".join(parts)), 100)
        plain = dash.format_pr_row_plain(draft)
        self.assertIn("#756", plain)
        self.assertIn("Draft", plain)
        self.assertEqual(
            dash.format_pr_row_plain(
                {"kind": dash.ROW_PR_SECTION, "name": "My PRs (0)"}
            ).strip(),
            "My PRs (0)",
        )


class TabSwitchTests(unittest.TestCase):
    def test_fetch_once_on_first_switch(self):
        d = make_dash()
        d._switch_tab(dash.TAB_PRS)
        d._switch_tab(dash.TAB_JOBS)
        d._switch_tab(dash.TAB_PRS)
        self.assertEqual(d.fetch_calls, 1)

    def test_state_restored_per_tab(self):
        d = make_dash()
        d.cursor, d.scroll, d.selected, d.search = 5, 2, {"a"}, "foo"
        d._switch_tab(dash.TAB_PRS)
        self.assertEqual((d.cursor, d.scroll, d.selected, d.search), (0, 0, set(), ""))
        d.cursor, d.selected = 3, {"u"}
        d._switch_tab(dash.TAB_JOBS)
        self.assertEqual((d.cursor, d.scroll, d.selected, d.search), (5, 2, {"a"}, "foo"))
        d._switch_tab(dash.TAB_PRS)
        self.assertEqual((d.cursor, d.selected), (3, {"u"}))

    def test_keys_switch_and_wrap(self):
        d = make_dash()
        self.assertTrue(d._handle_key(ord("2")))
        self.assertEqual(d.tab, dash.TAB_PRS)
        d._handle_key(ord("1"))
        self.assertEqual(d.tab, dash.TAB_JOBS)
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_PRS)
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_JOBS)
        d._handle_key(ord("["))
        self.assertEqual(d.tab, dash.TAB_PRS)


class PrsKeyTests(unittest.TestCase):
    def setUp(self):
        self.d = make_dash(dash.TAB_PRS)
        self.calls = []
        for name in ("_action_kill", "_action_stop", "_action_pr_review",
                     "_action_pr_open_all_review", "_action_pr_open",
                     "_enter_job"):
            setattr(self.d, name, lambda n=name: self.calls.append(n))

    def test_job_actions_unreachable(self):
        self.d._handle_key(ord("x"))
        self.d._handle_key(ord("K"))
        self.assertEqual(self.calls, [])

    def test_pr_keys(self):
        self.d._handle_key(ord("R"))
        self.d._handle_key(ord("O"))
        self.d._handle_key(ord("o"))
        self.d._handle_key(10)
        self.assertEqual(
            self.calls,
            ["_action_pr_review", "_action_pr_open_all_review",
             "_action_pr_open", "_action_pr_open"],
        )

    def test_quit(self):
        self.assertFalse(self.d._handle_key(ord("q")))

    def test_home_end_skip_headers(self):
        d = self.d
        d.rows = dash.build_pr_rows([make_pr(1), make_pr(2)], [make_pr(3)])
        d._handle_key(curses.KEY_HOME)
        self.assertEqual(d.cursor, 1)
        d._handle_key(curses.KEY_END)
        self.assertEqual(d.cursor, 4)


class PrActionTests(unittest.TestCase):
    def setUp(self):
        self.d = make_dash(dash.TAB_PRS)
        self.mine = [make_pr(1, title="A"), make_pr(2, title="B")]
        self.review = [make_pr(3, repo="mfd-core", title="C")]
        self.d.prs_mine, self.d.prs_review = self.mine, self.review
        self.d.rows = dash.build_pr_rows(self.mine, self.review)
        self.launched = []
        self.d._launch_job = lambda *a: self.launched.append(a)

    def test_review_dispatch_uses_skill_when_present(self):
        d = self.d
        d._confirm = lambda *a, **k: True
        d._skills = lambda: ["review-pr"]
        d.selected = {self.mine[0]["id"], self.mine[1]["id"]}
        d._action_pr_review()
        self.assertEqual(len(self.launched), 2)
        for (cat, name, prompt), pr in zip(self.launched, self.mine):
            self.assertEqual(cat, "REVIEW")
            self.assertEqual(name, dash.review_job_name(pr))
            self.assertEqual(prompt, f"/review-pr {pr['url']}")
        self.assertEqual(d.selected, set())
        self.assertIn("Dispatched 2", d.flash_msg)

    def test_review_dispatch_falls_back_to_cb_review(self):
        d = self.d
        d._confirm = lambda *a, **k: True
        d._skills = lambda: []
        d.cursor = 1
        d._action_pr_review()
        self.assertEqual(self.launched[0][2], f"/cb:review {self.mine[0]['url']}")

    def test_review_declined(self):
        d = self.d
        d._confirm = lambda *a, **k: False
        d._skills = lambda: []
        d.cursor = 1
        d._action_pr_review()
        self.assertEqual(self.launched, [])

    def test_review_without_target(self):
        d = self.d
        d._confirm = mock.Mock(return_value=True)
        d.cursor = 0
        d._action_pr_review()
        self.assertEqual(self.launched, [])
        d._confirm.assert_not_called()
        self.assertTrue(d.flash_msg)

    def test_review_stops_on_launch_failure(self):
        d = self.d
        d._confirm = lambda *a, **k: True
        d._skills = lambda: []
        d.selected = {p["id"] for p in self.mine}

        def failing(*a):
            self.launched.append(a)
            d.flash_msg = "Launch failed: boom"

        d._launch_job = failing
        d._action_pr_review()
        self.assertEqual(len(self.launched), 1)
        self.assertTrue(d.flash_msg.startswith("Launch failed"))

    def test_open_all_review_only_review_urls(self):
        d = self.d
        d._confirm = lambda *a, **k: True
        opener = mock.Mock()
        with mock.patch.object(dash, "open_urls",
                               side_effect=lambda urls: opener(urls) or len(urls)):
            d._action_pr_open_all_review()
        opener.assert_called_once_with([self.review[0]["url"]])

    def test_open_all_review_none(self):
        d = self.d
        d.prs_review = []
        with mock.patch.object(dash, "open_urls") as opener:
            d._action_pr_open_all_review()
        opener.assert_not_called()
        self.assertIn("No PRs", d.flash_msg)

    def test_open_uses_cursor_row(self):
        d = self.d
        d.cursor = 1
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._action_pr_open()
        opener.assert_called_once_with([self.mine[0]["url"]])


class DrawSmokeTests(unittest.TestCase):
    def test_draw_prs_tab(self):
        d = make_dash(dash.TAB_PRS)
        d.sort_idx = d.group_idx = 0
        d.hidden_columns = set()
        d.total_jobs = 0
        d.prs_mine = [make_pr(1)]
        d.rows = dash.build_pr_rows(d.prs_mine, [])
        d.cursor = 1
        d.prs_error = "boom"
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw()
        texts = [c.args[2] for c in d.scr.addnstr.call_args_list]
        self.assertTrue(any("2:PRs" in t for t in texts))
        self.assertTrue(any("gh error: boom" in t for t in texts))


if __name__ == "__main__":
    unittest.main()
