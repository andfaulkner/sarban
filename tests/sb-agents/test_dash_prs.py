#!/usr/bin/env python3
"""Unit tests for the PRs tab in sb-agents-dash.

Never calls the real `gh` or `open`.

Run directly:  python3 tests/sb-agents/test_dash_prs.py
"""

import curses
import importlib.util
import datetime
import json
import os
import subprocess
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

_tmp_cache_dir = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PRS_CACHE": str(Path(_tmp_cache_dir.name) / "default-prs.json"),
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_cache_dir.name) / "pr-links.json"),
})


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp_cache_dir.cleanup()


def gh_item(number, title, created, repo="my-backend", author="alice", draft=False):
    return {
        "number": number,
        "title": title,
        "url": f"https://github.com/my-org/{repo}/pull/{number}",
        "repository": {"name": repo, "nameWithOwner": f"my-org/{repo}"},
        "isDraft": draft,
        "createdAt": created,
        "updatedAt": created,
        "author": {"login": author},
    }


def completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def make_pr(number, repo="my-backend", title="Fix thing", created="2026-01-01T00:00:00Z",
            author="alice", draft=False, kind="mine"):
    return dash.normalize_prs(
        [gh_item(number, title, created, repo, author, draft)], kind
    )[0]


def prs_of(**kw):
    return {k: kw.get(k, []) for k in dash.PR_KINDS}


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
    d.prs = prs_of()
    d.pr_pinned = []
    d.pr_current = []
    d.jobs_dir = Path(tempfile.mkdtemp())
    d.prs_fetched_at = None
    d.prs_error = ""
    d.prs_slack_error = ""
    d.prs_data_at = ""
    d._prs_thread = None
    d._prs_result = None
    d._prs_announce = False
    d._prs_cache_loaded = False
    d.zombie_mode = False
    d.flash_msg = ""
    d.fetch_calls = 0
    d._rebuild_rows = lambda: None

    def fake_fetch(announce=False):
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

    def test_argv_assigned_is_issue_search(self):
        argv = dash.gh_search_prs_argv("assigned")
        self.assertEqual(argv[:3], ["gh", "search", "issues"])
        self.assertIn("--assignee=@me", argv)
        self.assertIn("--state=open", argv)
        fields = argv[argv.index("--json") + 1]
        self.assertIn("isPullRequest", fields)
        self.assertNotIn("isDraft", fields)

    def test_argv_involves(self):
        argv = dash.gh_search_prs_argv("involves")
        self.assertEqual(argv[:3], ["gh", "search", "prs"])
        self.assertIn("--involves=@me", argv)
        self.assertIn("--state=open", argv)

    def test_normalize_issue_items(self):
        issue = {**gh_item(5, "bug", "2026-01-01T00:00:00Z"), "isPullRequest": False}
        pr_item = {**gh_item(6, "pr", "2026-01-02T00:00:00Z"), "isPullRequest": True}
        out = dash.normalize_prs([issue, pr_item], "assigned")
        self.assertEqual([p["number"] for p in out], [5])
        self.assertIs(out[0]["is_issue"], True)
        self.assertIs(out[0]["is_draft"], False)
        self.assertIs(make_pr(1)["is_issue"], False)
        self.assertIs(make_pr(1, kind="involves")["is_issue"], False)

    def test_fetch_normalizes_and_sorts_newest_first(self):
        data = [
            gh_item(1, "old", "2026-01-01T00:00:00Z", author="bob"),
            gh_item(2, "new", "2026-03-01T00:00:00Z", repo="my-core", draft=True),
        ]
        runner = mock.Mock(return_value=completed(0, json.dumps(data)))
        prs, err = dash.fetch_prs("mine", runner=runner)
        self.assertEqual(err, "")
        self.assertEqual([p["number"] for p in prs], [2, 1])
        self.assertEqual(prs[0]["repo_short"], "my-core")
        self.assertEqual(prs[0]["repo"], "my-org/my-core")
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
        self.review = [make_pr(99, repo="my-core", title="Review me")]
        self.assigned = [make_pr(50, title="Issue", kind="assigned")]
        self.involves = [make_pr(70, title="Wide"), make_pr(756, title="Add tabs")]
        self.all = prs_of(mine=self.mine, assigned=self.assigned,
                          review=self.review, involves=self.involves)

    def _sections(self, rows):
        return [r["name"] for r in rows if r["kind"] == dash.ROW_PR_SECTION]

    def test_sections_and_rows(self):
        rows = dash.build_pr_rows(prs_of(mine=self.mine, review=self.review))
        kinds = [r["kind"] for r in rows]
        self.assertEqual(
            kinds,
            [dash.ROW_PR_SECTION, dash.ROW_PR, dash.ROW_PR,
             dash.ROW_PR_SECTION, dash.ROW_PR_SECTION,
             dash.ROW_PR, dash.ROW_PR_SECTION],
        )
        self.assertEqual(rows[0]["name"], "My PRs (2)")
        self.assertEqual(rows[4]["name"], "Review requested (1)")
        self.assertFalse(rows[0]["selectable"])
        self.assertTrue(rows[1]["selectable"])
        self.assertEqual([r["number"] for r in rows if r["kind"] == dash.ROW_PR],
                         [756, 12, 99])

    def test_four_sections_in_order_and_dedupe(self):
        rows = dash.build_pr_rows(self.all)
        self.assertEqual(
            self._sections(rows),
            ["My PRs (2)", "Assigned to me (1)", "Review requested (1)",
             "Wider scope (1)"],
        )
        names = [r.get("name") for r in rows]
        wider = rows[names.index("Wider scope (1)") + 1:]
        self.assertEqual([r["number"] for r in wider], [70])

    def test_assigned_and_review_overlap_listed_once(self):
        shared = make_pr(50, title="Both", kind="assigned")
        rows = dash.build_pr_rows(prs_of(assigned=[shared], review=[dict(shared)]))
        self.assertEqual(self._sections(rows)[1:3],
                         ["Assigned to me (1)", "Review requested (0)"])
        self.assertEqual([r["number"] for r in rows if r["kind"] == dash.ROW_PR], [50])

    def test_hoisting(self):
        url_mine = self.mine[0]["url"]
        url_review = self.review[0]["url"]
        rows = dash.build_pr_rows(
            self.all, pinned=[url_mine, url_review], current=[url_review],
        )
        self.assertEqual(rows[0]["name"], "Current / pinned (2)")
        self.assertEqual(rows[0]["id"], "prsec:pinned")
        self.assertEqual([rows[1]["url"], rows[2]["url"]], [url_review, url_mine])
        self.assertEqual([rows[1]["tier"], rows[2]["tier"]], [2, 1])
        self.assertEqual(
            self._sections(rows),
            ["Current / pinned (2)", "My PRs (1)", "Assigned to me (1)",
             "Review requested (0)", "Wider scope (1)"],
        )
        shown = [r["url"] for r in rows[3:] if r["kind"] == dash.ROW_PR]
        self.assertNotIn(url_mine, shown)
        self.assertNotIn(url_review, shown)
        self.assertTrue(all(r["tier"] == 0 for r in rows[3:] if r["kind"] == dash.ROW_PR))

    def test_no_hoisted_section_without_pins(self):
        rows = dash.build_pr_rows(self.all)
        self.assertNotIn("Current / pinned", " ".join(self._sections(rows)))
        self.assertTrue(all(r["tier"] == 0 for r in rows if r["kind"] == dash.ROW_PR))

    def test_filter_drops_empty_hoisted_section(self):
        rows = dash.build_pr_rows(
            self.all, "Other", pinned=[self.review[0]["url"]],
        )
        self.assertEqual(
            self._sections(rows),
            ["My PRs (1)", "Assigned to me (0)", "Review requested (0)",
             "Wider scope (0)"],
        )

    def test_filter_applies_to_hoisted(self):
        rows = dash.build_pr_rows(
            self.all, "Review me", pinned=[self.review[0]["url"]],
        )
        self.assertEqual(rows[0]["name"], "Current / pinned (1)")

    def test_filter_by_number(self):
        rows = dash.build_pr_rows(prs_of(mine=self.mine, review=self.review), "#756")
        prs = [r for r in rows if r["kind"] == dash.ROW_PR]
        self.assertEqual([r["number"] for r in prs], [756])
        self.assertEqual(rows[0]["name"], "My PRs (1)")
        self.assertEqual(self._sections(rows)[2], "Review requested (0)")

    def test_empty(self):
        rows = dash.build_pr_rows(prs_of())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "No open PRs")
        self.assertFalse(rows[0]["selectable"])

    def test_loading_placeholder(self):
        rows = dash.build_pr_rows(prs_of(), loading=True)
        self.assertEqual([r["name"] for r in rows], ["Fetching PRs…"])
        self.assertFalse(rows[0]["selectable"])
        rows = dash.build_pr_rows(prs_of(), "zzz", loading=True)
        self.assertEqual(
            [r["name"] for r in rows],
            ["My PRs (0)", "Assigned to me (0)", "Review requested (0)",
             "Wider scope (0)"],
        )
        self.assertEqual(dash.build_pr_rows(prs_of())[0]["name"], "No open PRs")


class PrPinsFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "pr-pins.json"

    def test_round_trip(self):
        dash.write_pr_pins(self.tmp.name, ["a", "b"], ["b"])
        self.assertEqual(dash.read_pr_pins(self.tmp.name), (["a", "b"], ["b"], []))

    def test_unusable_files(self):
        self.assertEqual(dash.read_pr_pins(self.tmp.name), ([], [], []))
        for text in ("{nope", "[]", json.dumps({"pinned": "x", "current": []}),
                     json.dumps({"pinned": [], "current": {}})):
            self.path.write_text(text)
            self.assertEqual(dash.read_pr_pins(self.tmp.name), ([], [], []))


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "prs.json"

    def test_round_trip(self):
        now = datetime.datetime(2026, 10, 7, 18, 0, tzinfo=datetime.timezone.utc)
        prs = prs_of(mine=[make_pr(1)], review=[make_pr(2)],
                     assigned=[make_pr(3, kind="assigned")],
                     involves=[make_pr(4)])
        stamp = dash.save_prs_cache(prs, path=self.path, now=now)
        self.assertEqual(stamp, "2026-10-07T18:00:00Z")
        self.assertEqual(dash.load_prs_cache(self.path), (prs, stamp))
        self.assertEqual(os.listdir(self.tmp.name), ["prs.json"])

    def test_old_format_loads(self):
        self.path.write_text(json.dumps(
            {"fetched_at": "2026-01-01T00:00:00Z", "mine": [make_pr(1)],
             "review": [make_pr(2)]}))
        prs, stamp = dash.load_prs_cache(self.path)
        self.assertEqual(prs["assigned"], [])
        self.assertEqual(prs["involves"], [])
        self.assertEqual(prs["mine"][0]["number"], 1)
        self.assertEqual(stamp, "2026-01-01T00:00:00Z")

    def test_missing_file(self):
        self.assertIsNone(dash.load_prs_cache(self.path))

    def test_corrupt_json(self):
        self.path.write_text("{not json")
        self.assertIsNone(dash.load_prs_cache(self.path))

    def test_wrong_shape(self):
        self.path.write_text("[]")
        self.assertIsNone(dash.load_prs_cache(self.path))
        self.path.write_text(json.dumps({"mine": "x", "review": []}))
        self.assertIsNone(dash.load_prs_cache(self.path))

    def test_cache_path_env(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_PRS_CACHE": "/x/y.json"}):
            self.assertEqual(dash.prs_cache_path(), Path("/x/y.json"))
        with mock.patch.dict(os.environ, {"SB_AGENTS_PRS_CACHE": "  "}):
            self.assertEqual(dash.prs_cache_path(), dash.PRS_CACHE_FILE)
        with mock.patch.dict(os.environ):
            os.environ.pop("SB_AGENTS_PRS_CACHE", None)
            self.assertEqual(dash.prs_cache_path(), dash.PRS_CACHE_FILE)


class BackgroundFetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "prs.json"
        patcher = mock.patch.dict(os.environ, {
            "SB_AGENTS_PRS_CACHE": str(self.cache),
            "SB_AGENTS_SLACK_REVIEWS_CACHE": str(Path(self.tmp.name) / "slack.json"),
        })
        patcher.start()
        self.addCleanup(patcher.stop)
        d = self.d = make_dash(dash.TAB_PRS)
        for name in ("_fetch_prs", "_poll_prs_fetch", "_prs_fetch_in_flight"):
            setattr(d, name, getattr(dash.Dashboard, name).__get__(d))
        d._rebuild_rows = mock.Mock()
        patcher = mock.patch.object(dash, "review_channel_config", return_value=([], ""))
        patcher.start()
        self.addCleanup(patcher.stop)
        # never let the state lookup reach the real gh
        patcher = mock.patch.object(dash, "_graphql_pr_states", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _fake_fetch(self, kind):
        n = {"mine": 1, "assigned": 3, "review": 2, "involves": 4}[kind]
        return [make_pr(n)], ""

    def _run_fetch(self, **kw):
        self.d._fetch_prs(**kw)
        self.d._prs_thread.join(5)

    def test_fetch_and_apply(self):
        d = self.d
        with mock.patch.object(dash, "fetch_prs", side_effect=self._fake_fetch):
            self._run_fetch()
        self.assertTrue(d._poll_prs_fetch())
        self.assertEqual(d.prs["mine"][0]["number"], 1)
        self.assertEqual(d.prs["review"][0]["number"], 2)
        self.assertEqual(d.prs["assigned"][0]["number"], 3)
        self.assertEqual(d.prs["involves"][0]["number"], 4)
        self.assertIsNotNone(d.prs_fetched_at)
        self.assertEqual(d.prs_error, "")
        prs, stamp = dash.load_prs_cache(self.cache)
        self.assertEqual((prs["mine"][0]["number"], prs["review"][0]["number"]), (1, 2))
        self.assertEqual(d.prs_data_at, stamp)
        d._rebuild_rows.assert_called()

    def test_poll_before_result(self):
        d = self.d
        self.assertFalse(d._poll_prs_fetch())
        self.assertIsNone(d.prs_fetched_at)
        d._rebuild_rows.assert_not_called()

    def test_poll_deferred_while_searching(self):
        d = self.d
        with mock.patch.object(dash, "fetch_prs", side_effect=self._fake_fetch):
            self._run_fetch()
        d.searching = True
        self.assertFalse(d._poll_prs_fetch())
        self.assertIsNotNone(d._prs_result)
        d.searching = False
        self.assertTrue(d._poll_prs_fetch())

    def test_error_keeps_previous_list(self):
        d = self.d
        d.prs["mine"] = [make_pr(9)]
        with mock.patch.object(dash, "fetch_prs", return_value=([], "bad creds")):
            self._run_fetch()
        self.assertTrue(d._poll_prs_fetch())
        self.assertEqual(d.prs_error, "bad creds")
        self.assertEqual(d.prs["mine"][0]["number"], 9)
        self.assertFalse(self.cache.exists())

    def test_prune_after_success_only(self):
        d = self.d
        gone = "https://github.com/my-org/my-backend/pull/999"
        live = make_pr(1)["url"]
        d.pr_pinned, d.pr_current = [live, gone], [gone]
        dash.write_pr_pins(d.jobs_dir, d.pr_pinned, d.pr_current)
        with mock.patch.object(dash, "fetch_prs", return_value=([], "bad creds")):
            self._run_fetch()
        d._poll_prs_fetch()
        self.assertEqual(d.pr_pinned, [live, gone])
        with mock.patch.object(dash, "fetch_prs", side_effect=self._fake_fetch):
            self._run_fetch()
        d._poll_prs_fetch()
        self.assertEqual((d.pr_pinned, d.pr_current), ([live], []))
        self.assertEqual(dash.read_pr_pins(d.jobs_dir), ([live], [], []))

    def test_no_second_thread_while_in_flight(self):
        d = self.d
        d._prs_thread = mock.Mock(is_alive=lambda: True)
        with mock.patch.object(dash.threading, "Thread") as thread:
            d._fetch_prs()
        thread.assert_not_called()

    def test_slack_error_alone_still_applies_and_caches(self):
        d = self.d
        url = "https://github.com/my-org/my-backend/pull/77"

        def fake_sync(store, *args, **kw):
            store["requests"][url] = {
                "channel": "team_devs", "ts": f"{time.time():.6f}",
                "permalink": "", "requested_by": ""}
            return "missing_scope"

        with mock.patch.object(dash, "fetch_prs", side_effect=self._fake_fetch), \
                mock.patch.object(dash, "review_channel_config",
                                  return_value=(["team_devs"], "UME")), \
                mock.patch.object(dash, "slack_token", return_value=("t", "")), \
                mock.patch.object(dash, "sync_slack_requests", side_effect=fake_sync), \
                mock.patch.object(dash, "refresh_slack_pr_state",
                                  side_effect=lambda store, *a, **k: store["prs"].update(
                                      {url: {"title": "Slack only", "author": "", "is_draft": False,
                                             "created": "2026-01-01T00:00:00Z", "updated": "",
                                             "state": "OPEN", "checked_at": ""}})):
            self._run_fetch()
        self.assertTrue(d._poll_prs_fetch())
        self.assertEqual(d.prs_error, "")
        self.assertEqual(d.prs_slack_error, "missing_scope")
        self.assertIn(77, [p["number"] for p in d.prs["assigned"]])
        self.assertIn("slack", [p.get("via") for p in d.prs["assigned"]])
        self.assertTrue(self.cache.exists())

    def test_announce_flash(self):
        d = self.d
        with mock.patch.object(dash, "fetch_prs", side_effect=self._fake_fetch):
            self._run_fetch(announce=True)
        d._poll_prs_fetch()
        self.assertTrue(d.flash_msg.startswith("Refreshed — 1 mine, 1 assigned (0 via Slack), 1 to review, 1 wider"))


class EnvFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = Path(self.tmp.name) / ".env"

    def _config(self, text, environ=None):
        self.env.write_text(text)
        base = {"SB_AGENTS_ENV_FILE": str(self.env)}
        no_prefs = Path(self.tmp.name) / "no-prefs.json"
        with mock.patch.dict(os.environ, {**base, **(environ or {})}), \
                mock.patch.object(dash, "DASH_PREFS_FILE", no_prefs):
            for key in ("SB_AGENTS_REVIEW_CHANNELS", "slack_user_id"):
                if key not in (environ or {}):
                    os.environ.pop(key, None)
            return dash.review_channel_config()

    def test_read_env_file(self):
        self.env.write_text(
            "# comment\n\nA=1\nB=\"two\"\nC='three'\nD=a#b\n  # E=5\n"
        )
        self.assertEqual(
            dash.read_env_file(self.env),
            {"A": "1", "B": "two", "C": "three", "D": "a#b"},
        )

    def test_missing_file(self):
        self.assertEqual(dash.read_env_file(Path(self.tmp.name) / "nope"), {})

    def test_review_channel_config_from_file(self):
        channels, user = self._config(
            "SB_AGENTS_REVIEW_CHANNELS=#team_devs, team_backend\n"
            "slack_user_id=U123\n"
        )
        self.assertEqual(channels, ["team_devs", "team_backend"])
        self.assertEqual(user, "U123")

    def test_environ_overrides_file(self):
        channels, user = self._config(
            "SB_AGENTS_REVIEW_CHANNELS=a\nslack_user_id=Ufile\n",
            {"SB_AGENTS_REVIEW_CHANNELS": "b,,#c", "slack_user_id": "Uenv"},
        )
        self.assertEqual((channels, user), (["b", "c"], "Uenv"))

    def test_env_path_override(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_ENV_FILE": "/x/.env"}):
            self.assertEqual(dash.workspace_env_path(), Path("/x/.env"))


REVIEW_POST = (
    ":point_right: *PR link* <https://github.com/my-org/my-backend/pull/123>\n"
    ":mag_right: *Reviewers*<@U111>, <@U222>\n"
    ":technologist: *Requested by* <@U333>\n"
    ":memo: *Additional info* please look"
)


class ParseReviewRequestTests(unittest.TestCase):
    def test_skill_format(self):
        self.assertEqual(dash.parse_review_request(REVIEW_POST), {
            "url": "https://github.com/my-org/my-backend/pull/123",
            "owner": "my-org", "repo": "my-backend", "number": 123,
            "reviewers": ["U111", "U222"], "requested_by": "U333",
        })

    def test_labelled_link(self):
        text = ("*PR link* <https://github.com/o/r/pull/9|my pr>\n"
                "*Reviewers* <@UAAA>")
        req = dash.parse_review_request(text)
        self.assertEqual(req["url"], "https://github.com/o/r/pull/9")
        self.assertEqual(req["reviewers"], ["UAAA"])
        self.assertEqual(req["requested_by"], "")

    def test_colon_variant(self):
        text = "<https://github.com/o/r/pull/9>\n*Reviewers*: <@UAAA> <@UBBB>"
        self.assertEqual(dash.parse_review_request(text)["reviewers"], ["UAAA", "UBBB"])

    def test_no_pr_link(self):
        self.assertIsNone(dash.parse_review_request("*Reviewers* <@UAAA>"))

    def test_no_reviewers_line(self):
        self.assertIsNone(
            dash.parse_review_request("<https://github.com/o/r/pull/9> hi")
        )


NOW = datetime.datetime(2026, 3, 20, 12, 0, tzinfo=datetime.timezone.utc)
NOW_TS = NOW.timestamp()
CHAN_ID = "G0123ABCDEF"
PR1 = "https://github.com/my-org/my-core/pull/2674"
PR2 = "https://github.com/my-org/my-backend/pull/2"


def post_text(url, reviewers):
    return (
        f":point_right: *PR link* <{url}>\n"
        f":mag_right: *Reviewers*{', '.join(f'<@{u}>' for u in reviewers)}\n"
        ":technologist: *Requested by* <@UREQ>\n:memo: *Additional info* hi"
    )


def history_msg(url, reviewers, age_days=1.0):
    ts = f"{NOW_TS - age_days * 86400:.6f}"
    return {"ts": ts, "text": post_text(url, reviewers),
            "subtype": "bot_message", "bot_id": "B1"}


def history_page(msgs, cursor=""):
    return {"ok": True, "messages": msgs, "has_more": bool(cursor),
            "response_metadata": {"next_cursor": cursor}}


class FakeSlack:
    def __init__(self, **responses):
        self.responses = {
            "auth.test": [{"ok": True, "user_id": "UME", "team_id": "E1",
                           "enterprise_id": "E1", "url": "https://x/"}],
            "auth.teams.list": [{"ok": True, "teams": [
                {"id": "T1", "name": "Example Workspace"}]}],
            "users.conversations": [{"ok": True, "channels": [
                {"id": CHAN_ID, "name": "team_devs", "is_private": True}],
                "response_metadata": {"next_cursor": ""}}],
            "conversations.history": [history_page([])],
        }
        self.responses.update(responses)
        self.calls = []

    def __call__(self, method, params, token):
        self.calls.append((method, dict(params), token))
        queue = self.responses[method]
        return queue.pop(0) if len(queue) > 1 else queue[0]

    def methods(self):
        return [c[0] for c in self.calls]

    def params(self, method):
        return [c[1] for c in self.calls if c[0] == method]


def keychain_json(entries):
    return json.dumps({"mcpOAuth": entries})


def slack_entry(token="xoxe.xoxp-1", expires_ms=None, refresh=None,
                url="https://mcp.slack.com/mcp"):
    entry = {"serverUrl": url, "accessToken": token}
    if expires_ms is not None:
        entry["expiresAt"] = expires_ms
    if refresh:
        entry["refreshToken"] = refresh
    return entry


class SlackTokenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "creds.json"

    def _keychain(self, entries, returncode=0):
        return lambda argv, **kw: completed(
            returncode, keychain_json(entries) if returncode == 0 else "")

    def _claude(self, runner=None, platform="darwin"):
        with mock.patch.object(dash.sys, "platform", platform):
            return dash.claude_code_slack_token(
                NOW, runner=runner, credentials_path=self.creds)

    def test_keychain_prefers_entry_with_expiry(self):
        runner = self._keychain({
            "slack|a": slack_entry("plain"),
            "plugin:slack:slack|b": slack_entry(
                "good", expires_ms=(NOW_TS + 3600) * 1000, refresh="r"),
            "other|c": slack_entry("nope", url="https://example.com/mcp"),
        })
        self.assertEqual(self._claude(runner), ("good", ""))

    def test_keychain_entry_without_expiry_is_used(self):
        runner = self._keychain({"slack|a": slack_entry("plain")})
        self.assertEqual(self._claude(runner), ("plain", ""))

    def test_expired(self):
        runner = self._keychain({
            "slack|a": slack_entry("old", expires_ms=(NOW_TS - 5) * 1000)})
        self.assertEqual(self._claude(runner), ("", dash.SLACK_TOKEN_EXPIRED))

    def test_nothing_found(self):
        self.assertEqual(
            self._claude(self._keychain({}, 0)), ("", dash.SLACK_NO_TOKEN))
        self.assertEqual(
            self._claude(self._keychain({}, 44)), ("", dash.SLACK_NO_TOKEN))

    def test_file_fallback_off_macos(self):
        self.creds.write_text(keychain_json({"slack|a": slack_entry("filetok")}))
        runner = mock.Mock()
        self.assertEqual(self._claude(runner, platform="linux"), ("filetok", ""))
        runner.assert_not_called()

    def test_env_beats_keychain(self):
        env_file = Path(self.tmp.name) / ".env"
        env_file.write_text("SLACK_USER_TOKEN=from-file\n")
        with mock.patch.dict(os.environ, {"SB_AGENTS_ENV_FILE": str(env_file)}), \
                mock.patch.object(dash, "claude_code_slack_token") as cc:
            os.environ.pop("SLACK_USER_TOKEN", None)
            self.assertEqual(dash.slack_token(NOW), ("from-file", ""))
            os.environ["SLACK_USER_TOKEN"] = "from-env"
            self.assertEqual(dash.slack_token(NOW), ("from-env", ""))
        cc.assert_not_called()

    def test_falls_back_to_claude(self):
        env_file = Path(self.tmp.name) / ".env"
        env_file.write_text("")
        with mock.patch.dict(os.environ, {"SB_AGENTS_ENV_FILE": str(env_file)}), \
                mock.patch.object(dash, "claude_code_slack_token",
                                  return_value=("", "x")) as cc:
            os.environ.pop("SLACK_USER_TOKEN", None)
            self.assertEqual(dash.slack_token(NOW), ("", "x"))
        cc.assert_called_once()


class SlackSigninHelperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.creds = Path(self.tmp.name) / "creds.json"

    def _keychain(self, entries):
        return lambda argv, **kw: completed(0, keychain_json(entries))

    def _name(self, entries):
        with mock.patch.object(dash.sys, "platform", "darwin"):
            return dash.claude_slack_server_name(
                runner=self._keychain(entries), credentials_path=self.creds)

    def test_empty_access_token_is_not_a_login(self):
        entry = slack_entry("")
        entry["serverName"] = "plugin:slack:slack"
        with mock.patch.object(dash.sys, "platform", "darwin"):
            got = dash.claude_code_slack_token(
                NOW, runner=self._keychain({"plugin:slack:slack|x": entry}),
                credentials_path=self.creds)
        self.assertEqual(got, ("", dash.SLACK_NO_TOKEN))

    def test_server_name_from_credentials(self):
        entry = slack_entry("")
        entry["serverName"] = "plugin:slack:slack"
        self.assertEqual(self._name({"plugin:slack:slack|x": entry}), "plugin:slack:slack")
        entry = slack_entry("t")
        entry["serverName"] = "slack"
        self.assertEqual(self._name({"slack|x": entry}), "slack")
        self.assertEqual(self._name({}), dash.SLACK_MCP_DEFAULT_SERVER)


class SlackWhoamiTests(unittest.TestCase):
    def test_ok(self):
        api = mock.Mock(return_value={"ok": True, "user": "sam", "team": "Example"})
        self.assertEqual(dash.slack_whoami("tok", api), ("@sam (Example)", ""))
        api.assert_called_once_with("auth.test", {}, "tok")

    def test_slack_error(self):
        api = mock.Mock(return_value={"ok": False, "error": "invalid_auth"})
        self.assertEqual(dash.slack_whoami("tok", api), ("", "invalid_auth"))

    def test_network_error(self):
        api = mock.Mock(side_effect=OSError("boom"))
        self.assertEqual(dash.slack_whoami("tok", api), ("", "boom"))


class SlackTokenSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = Path(self.tmp.name) / ".env"
        self.env.write_text("")
        patch = mock.patch.dict(os.environ, {"SB_AGENTS_ENV_FILE": str(self.env)})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("SLACK_USER_TOKEN", None)

    def _source(self, claude):
        with mock.patch.object(dash, "claude_code_slack_token", return_value=claude):
            return dash.slack_token_source(NOW)

    def test_env_exported(self):
        os.environ["SLACK_USER_TOKEN"] = "x"
        self.assertEqual(self._source(("t", "")), "env")

    def test_dotenv(self):
        self.env.write_text("SLACK_USER_TOKEN=x\n")
        self.assertEqual(self._source(("t", "")), "dotenv")

    def test_claude(self):
        self.assertEqual(self._source(("t", "")), "claude")

    def test_expired(self):
        self.assertEqual(self._source(("", dash.SLACK_TOKEN_EXPIRED)), "expired")

    def test_none(self):
        self.assertEqual(self._source(("", dash.SLACK_NO_TOKEN)), "")


class ReviewStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "store.json"

    def test_round_trip_and_prune(self):
        store = dash.fresh_review_store()
        fresh_ts, old_ts = f"{NOW_TS - 86400:.6f}", f"{NOW_TS - 11 * 86400:.6f}"
        store["requests"] = {
            PR1: {"channel": "c", "ts": fresh_ts, "permalink": "", "requested_by": ""},
            PR2: {"channel": "c", "ts": old_ts, "permalink": "", "requested_by": ""},
        }
        store["prs"] = {PR1: {"state": "OPEN"}, PR2: {"state": "OPEN"},
                        "https://github.com/o/r/pull/9": {"state": "OPEN"}}
        dash.save_review_store(store, self.path, NOW)
        loaded = dash.load_review_store(self.path)
        self.assertEqual(list(loaded["requests"]), [PR1])
        self.assertEqual(list(loaded["prs"]), [PR1])

    def test_threads_pruned_by_age_unless_live(self):
        pr3 = "https://github.com/o/r/pull/9"
        old_ts = f"{NOW_TS - 11 * 86400:.6f}"

        def make_store():
            store = dash.fresh_review_store()
            store["threads"] = {
                PR1: {"channel": "c", "ts": f"{NOW_TS - 86400:.6f}",
                      "permalink": "", "is_request": False},
                PR2: {"channel": "c", "ts": old_ts, "permalink": "", "is_request": False},
                pr3: {"channel": "c", "ts": old_ts, "permalink": "", "is_request": False},
            }
            return store
        dash.save_review_store(make_store(), self.path, NOW, live_urls={pr3})
        self.assertEqual(set(dash.load_review_store(self.path)["threads"]), {PR1, pr3})
        dash.save_review_store(make_store(), self.path, NOW, live_urls=None)
        self.assertEqual(
            set(dash.load_review_store(self.path)["threads"]), {PR1, PR2, pr3})

    def test_legacy_store_without_threads_loads_empty(self):
        self.path.write_text(json.dumps({
            "version": 1, "identity": {}, "channels": {}, "requests": {}, "prs": {}}))
        self.assertEqual(dash.load_review_store(self.path)["threads"], {})

    def test_legacy_store_resets_last_ts_for_backfill(self):
        channels = {"team_devs": {"id": CHAN_ID, "last_ts": "1700000000.000000"}}
        legacy = {"version": 1, "identity": {}, "channels": channels,
                  "requests": {}, "prs": {}}
        self.path.write_text(json.dumps(legacy))
        loaded = dash.load_review_store(self.path)
        self.assertEqual(loaded["channels"]["team_devs"]["last_ts"], "")
        self.path.write_text(json.dumps({**legacy, "threads": {}}))
        loaded = dash.load_review_store(self.path)
        self.assertEqual(
            loaded["channels"]["team_devs"]["last_ts"], "1700000000.000000")

    def test_missing_and_corrupt_give_fresh_store(self):
        self.assertEqual(dash.load_review_store(self.path), dash.fresh_review_store())
        self.path.write_text("{not json")
        self.assertEqual(dash.load_review_store(self.path), dash.fresh_review_store())
        self.path.write_text("[]")
        self.assertEqual(dash.load_review_store(self.path), dash.fresh_review_store())

    def test_cache_path_env_override(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_SLACK_REVIEWS_CACHE": "/x/s.json"}):
            self.assertEqual(dash.slack_reviews_cache_path(), Path("/x/s.json"))


class SlackSyncTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(
            os.environ, {"SLACK_WORKSPACE_URL": "https://example.slack.com"})
        patch.start()
        self.addCleanup(patch.stop)

    def _sync(self, api, store=None, channels=("team_devs",), user_id="", now=NOW):
        store = store if store is not None else dash.fresh_review_store()
        err = dash.sync_slack_requests(
            store, list(channels), "tok", user_id, now, api_get=api)
        return store, err

    def test_real_post_shape_and_link_forms(self):
        api = FakeSlack(**{"conversations.history": [history_page([
            history_msg(PR1 + "/changes", ["UOTHER", "UME", "UXYZ"]),
            history_msg(PR2, ["UOTHER"]),
        ])]})
        store, err = self._sync(api)
        self.assertEqual(err, "")
        self.assertEqual(list(store["requests"]), [PR1])
        req = store["requests"][PR1]
        self.assertEqual(req["channel"], "team_devs")
        self.assertEqual(req["requested_by"], "UREQ")
        ts = req["ts"]
        self.assertEqual(
            req["permalink"],
            f"https://example.slack.com/archives/{CHAN_ID}/p{ts.replace('.', '')}")

    def _plain(self, text, age_days):
        return {"ts": f"{NOW_TS - age_days * 86400:.6f}", "text": text}

    def test_threads_recorded_for_any_pr_mention(self):
        request = history_msg(PR1, ["UOTHER"])
        plain = self._plain(f"merged <{PR2}> finally", 2)
        store, _ = self._sync(FakeSlack(**{"conversations.history": [
            history_page([request, plain])]}))
        self.assertEqual(store["requests"], {})
        self.assertEqual(set(store["threads"]), {PR1, PR2})
        self.assertIs(store["threads"][PR1]["is_request"], True)
        self.assertIs(store["threads"][PR2]["is_request"], False)
        for url, msg in ((PR1, request), (PR2, plain)):
            thread = store["threads"][url]
            self.assertEqual(thread["channel"], "team_devs")
            self.assertEqual(
                thread["permalink"],
                f"https://example.slack.com/archives/{CHAN_ID}"
                f"/p{msg['ts'].replace('.', '')}")

    def test_thread_request_beats_plain_mention(self):
        old_request = history_msg(PR1, ["UOTHER"], age_days=3)
        new_mention = self._plain(f"see {PR1}", 1)
        for msgs in ([new_mention, old_request], [old_request, new_mention]):
            store, _ = self._sync(FakeSlack(**{"conversations.history": [
                history_page(msgs)]}))
            self.assertEqual(store["threads"][PR1]["ts"], old_request["ts"])
        old_mention = self._plain(f"see {PR1}", 3)
        new_request = history_msg(PR1, ["UOTHER"], age_days=1)
        store, _ = self._sync(FakeSlack(**{"conversations.history": [
            history_page([old_mention, new_request])]}))
        self.assertEqual(store["threads"][PR1]["ts"], new_request["ts"])
        older, newer = self._plain(f"a {PR2}", 3), self._plain(f"b {PR2}", 1)
        for msgs in ([older, newer], [newer, older]):
            store, _ = self._sync(FakeSlack(**{"conversations.history": [
                history_page(msgs)]}))
            self.assertEqual(store["threads"][PR2]["ts"], newer["ts"])

    def test_multi_pr_message_records_each_url(self):
        msg = self._plain(f"{PR1} and {PR2} and {PR1}/files", 1)
        store, _ = self._sync(FakeSlack(**{"conversations.history": [
            history_page([msg])]}))
        self.assertEqual(set(store["threads"]), {PR1, PR2})

    def test_identity_and_channel_resolved_once(self):
        api = FakeSlack()
        store, _ = self._sync(api)
        self.assertEqual(store["identity"], {"user_id": "UME", "team_id": "T1"})
        self.assertEqual(store["channels"]["team_devs"]["id"], CHAN_ID)
        first = list(api.methods())
        self.assertEqual(first.count("auth.test"), 1)
        api.calls.clear()
        self._sync(api, store)
        self.assertEqual(api.methods(), ["conversations.history"])

    def test_team_id_on_every_call_after_identity(self):
        api = FakeSlack()
        self._sync(api)
        for method, params, _ in api.calls:
            if method not in ("auth.test", "auth.teams.list"):
                self.assertEqual(params["team_id"], "T1", method)

    def test_team_falls_back_to_auth_test(self):
        api = FakeSlack(**{"auth.teams.list": [{"ok": False, "error": "x"}]})
        store, _ = self._sync(api)
        self.assertEqual(store["identity"]["team_id"], "E1")

    def test_user_id_override_wins(self):
        api = FakeSlack(**{"conversations.history": [
            history_page([history_msg(PR1, ["UOVERRIDE"])])]})
        store, _ = self._sync(api, user_id="UOVERRIDE")
        self.assertEqual(list(store["requests"]), [PR1])

    def test_channel_id_entries_skip_resolution(self):
        api = FakeSlack()
        store, _ = self._sync(api, channels=(CHAN_ID,))
        self.assertNotIn("users.conversations", api.methods())
        self.assertEqual(store["channels"][CHAN_ID]["id"], CHAN_ID)
        self.assertEqual(api.params("conversations.history")[0]["channel"], CHAN_ID)

    def test_unknown_channel_reported(self):
        store, err = self._sync(FakeSlack(), channels=("nope_channel",))
        self.assertIn("nope_channel", err)

    def test_oldest_floor_then_last_ts_and_advance(self):
        msg = history_msg(PR2, ["UOTHER"], age_days=2)
        api = FakeSlack(**{"conversations.history": [history_page([msg])]})
        store, _ = self._sync(api)
        self.assertEqual(
            api.params("conversations.history")[0]["oldest"],
            f"{NOW_TS - 10 * 86400:.6f}")
        self.assertEqual(store["channels"]["team_devs"]["last_ts"], msg["ts"])
        self.assertEqual(store["requests"], {})
        api.calls.clear()
        self._sync(api, store)
        self.assertEqual(api.params("conversations.history")[0]["oldest"], msg["ts"])

    def test_cursor_pagination_and_last_ts_is_max(self):
        newer = history_msg(PR1, ["UME"], age_days=1)
        older = history_msg(PR2, ["UME"], age_days=3)
        api = FakeSlack(**{"conversations.history": [
            history_page([newer], cursor="CUR1"), history_page([older])]})
        store, _ = self._sync(api)
        pages = api.params("conversations.history")
        self.assertEqual(len(pages), 2)
        self.assertNotIn("cursor", pages[0])
        self.assertEqual(pages[1]["cursor"], "CUR1")
        self.assertEqual(sorted(store["requests"]), sorted([PR1, PR2]))
        self.assertEqual(store["channels"]["team_devs"]["last_ts"], newer["ts"])

    def test_page_cap_does_not_advance_last_ts(self):
        # More pages than SLACK_HISTORY_MAX_PAGES: the sync stops early, so
        # last_ts must stay put or the unread older pages are skipped for good.
        pages = [
            history_page([history_msg(PR1, ["UME"], age_days=n + 1)], cursor=f"C{n}")
            for n in range(dash.SLACK_HISTORY_MAX_PAGES + 2)
        ]
        api = FakeSlack(**{"conversations.history": pages})
        store, err = self._sync(api)
        self.assertEqual(err, "")
        self.assertEqual(len(api.params("conversations.history")),
                         dash.SLACK_HISTORY_MAX_PAGES)
        self.assertEqual(store["channels"]["team_devs"]["last_ts"], "")
        self.assertIn(PR1, store["requests"])

    def test_error_mid_pagination_does_not_advance(self):
        api = FakeSlack(**{"conversations.history": [
            history_page([history_msg(PR1, ["UME"])], cursor="C"),
            {"ok": False, "error": "ratelimited"}]})
        store, err = self._sync(api)
        self.assertEqual(err, "ratelimited")
        self.assertEqual(store["channels"]["team_devs"]["last_ts"], "")

    def test_newest_ts_wins_per_url(self):
        old = history_msg(PR1, ["UME"], age_days=5)
        new = history_msg(PR1, ["UME"], age_days=1)
        store, _ = self._sync(FakeSlack(**{
            "conversations.history": [history_page([new, old])]}))
        self.assertEqual(store["requests"][PR1]["ts"], new["ts"])

    def test_slack_error_string_and_exception(self):
        _, err = self._sync(FakeSlack(**{"auth.test": [
            {"ok": False, "error": "invalid_auth"}]}))
        self.assertEqual(err, "invalid_auth")

        def boom(method, params, token):
            raise OSError("boom\nsecond")
        _, err = self._sync(boom)
        self.assertEqual(err, "boom")


def graphql_result(pairs):
    return json.dumps({"data": {
        f"p{i}": ({"pullRequest": None} if pr is None else {"pullRequest": {
            "number": pr["number"], "url": pr["url"], "title": pr["title"],
            "isDraft": False, "state": pr["state"],
            "createdAt": "2026-03-18T00:00:00Z",
            "updatedAt": "2026-03-19T00:00:00Z",
            "author": {"login": "bob"}}})
        for i, pr in enumerate(pairs)}})


def gql_pr(url, state="OPEN"):
    return {"number": int(url.rsplit("/", 1)[1]), "url": url,
            "title": f"Title {url.rsplit('/', 1)[1]}", "state": state}


def tracked_store(*urls):
    store = dash.fresh_review_store()
    for url in urls:
        store["requests"][url] = {
            "channel": "team_devs", "ts": f"{NOW_TS - 86400:.6f}",
            "permalink": "https://example.slack.com/archives/G/p1",
            "requested_by": "UREQ"}
    return store


class SlackPrStateTests(unittest.TestCase):
    def _runner(self, stdout="", returncode=0):
        calls = []

        def runner(argv, **kw):
            calls.append(argv)
            return completed(returncode, stdout, "" if returncode == 0 else "err")
        runner.calls = calls
        return runner

    def test_url_in_gh_results_needs_no_graphql(self):
        item = {**make_pr(2674, repo="my-core", title="From search", author="al"),
                "kind": "review"}
        store = tracked_store(PR1)
        runner = self._runner()
        dash.refresh_slack_pr_state(store, prs_of(review=[item]), NOW, runner)
        self.assertEqual(runner.calls, [])
        self.assertEqual(store["prs"][PR1]["title"], "From search")
        self.assertEqual(store["prs"][PR1]["state"], "OPEN")

    def test_slack_only_url_one_graphql_call(self):
        store = tracked_store(PR1, PR2)
        runner = self._runner(graphql_result([gql_pr(PR1), gql_pr(PR2)]))
        dash.refresh_slack_pr_state(store, prs_of(), NOW, runner)
        self.assertEqual(len(runner.calls), 1)
        argv = runner.calls[0]
        self.assertEqual(argv[:4], ["gh", "api", "graphql", "-f"])
        self.assertIn("pullRequest(number: 2674)", argv[4])
        self.assertIn("pullRequest(number: 2)", argv[4])
        self.assertEqual(store["prs"][PR1]["author"], "bob")
        self.assertEqual(len(dash.slack_assigned_items(store)), 2)

    def test_merged_dropped_and_never_requeried(self):
        store = tracked_store(PR1)
        runner = self._runner(graphql_result([gql_pr(PR1, "MERGED")]))
        dash.refresh_slack_pr_state(store, prs_of(), NOW, runner)
        self.assertEqual(dash.slack_assigned_items(store), [])
        dash.refresh_slack_pr_state(store, prs_of(), NOW, runner)
        self.assertEqual(len(runner.calls), 1)

    def test_null_pull_request_is_missing(self):
        store = tracked_store(PR1)
        dash.refresh_slack_pr_state(
            store, prs_of(), NOW, self._runner(graphql_result([None])))
        self.assertEqual(store["prs"][PR1]["state"], "MISSING")
        self.assertEqual(dash.slack_assigned_items(store), [])

    def test_gh_failure_gives_fallback_row_then_retries(self):
        store = tracked_store(PR1)
        failing = self._runner(returncode=1)
        dash.refresh_slack_pr_state(store, prs_of(), NOW, failing)
        items = dash.slack_assigned_items(store)
        self.assertEqual(len(items), 1)
        self.assertIn("#team_devs", items[0]["title"])
        self.assertEqual(store["prs"][PR1]["state"], "UNKNOWN")
        ok = self._runner(graphql_result([gql_pr(PR1)]))
        dash.refresh_slack_pr_state(store, prs_of(), NOW, ok)
        self.assertEqual(store["prs"][PR1]["state"], "OPEN")

    def test_batches_of_fifty(self):
        urls = [f"https://github.com/o/r/pull/{n}" for n in range(1, 52)]
        store = tracked_store(*urls)
        runner = self._runner(returncode=1)
        dash.refresh_slack_pr_state(store, prs_of(), NOW, runner)
        self.assertEqual(len(runner.calls), 2)

    def test_item_shape(self):
        store = tracked_store(PR1)
        dash.refresh_slack_pr_state(
            store, prs_of(), NOW, self._runner(graphql_result([gql_pr(PR1)])))
        item = dash.slack_assigned_items(store)[0]
        self.assertEqual(item["kind"], "assigned")
        self.assertFalse(item["is_issue"])
        self.assertEqual(
            (item["repo"], item["repo_short"], item["number"], item["via"],
             item["slack_channel"], item["id"]),
            ("my-org/my-core", "my-core", 2674, "slack",
             "team_devs", PR1))


class MergeAndFetchAllTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {
            "SB_AGENTS_SLACK_REVIEWS_CACHE": str(Path(self.tmp.name) / "s.json")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_merge_skips_mine_and_existing(self):
        mine = make_pr(1)
        existing = make_pr(2, kind="assigned", created="2026-01-02T00:00:00Z")
        fresh = {**make_pr(3, kind="assigned", created="2026-01-03T00:00:00Z"),
                 "via": "slack"}
        dup_mine = {**make_pr(1, kind="assigned"), "via": "slack"}
        dup_existing = {**existing, "via": "slack"}
        prs = dash.merge_slack_assigned(
            prs_of(mine=[mine], assigned=[existing]),
            [dup_mine, dup_existing, fresh],
        )
        self.assertEqual([p["number"] for p in prs["assigned"]], [3, 2])
        self.assertNotIn("via", prs["assigned"][1])

    def test_no_channels_does_nothing(self):
        with mock.patch.object(dash, "fetch_prs", return_value=([], "")), \
                mock.patch.object(dash, "review_channel_config", return_value=([], "")), \
                mock.patch.object(dash, "slack_token") as tok:
            prs, gh_err, slack_err = dash.fetch_all_prs()
        tok.assert_not_called()
        self.assertEqual((gh_err, slack_err), ("", ""))

    def test_slack_error_keeps_stored_rows_and_gh_err_separate(self):
        store = tracked_store(PR1)
        store["requests"][PR1]["ts"] = f"{time_now() - 3600:.6f}"
        store["prs"][PR1] = {
            "title": "Stored", "author": "bob", "is_draft": False,
            "created": "2026-03-18T00:00:00Z", "updated": "2026-03-19T00:00:00Z",
            "state": "OPEN", "checked_at": ""}
        dash.save_review_store(store)
        with mock.patch.object(dash, "fetch_prs", return_value=([], "")), \
                mock.patch.object(dash, "review_channel_config",
                                  return_value=(["team_devs"], "UME")), \
                mock.patch.object(dash, "slack_token", return_value=("t", "")), \
                mock.patch.object(dash, "sync_slack_requests",
                                  return_value="missing_scope"), \
                mock.patch.object(dash, "refresh_slack_pr_state"):
            prs, gh_err, slack_err = dash.fetch_all_prs()
        self.assertEqual((gh_err, slack_err), ("", "missing_scope"))
        self.assertEqual([p["title"] for p in prs["assigned"]], ["Stored"])

    def test_token_error_still_uses_store(self):
        store = tracked_store(PR1)
        store["requests"][PR1]["ts"] = f"{time_now() - 3600:.6f}"
        store["prs"][PR1] = {
            "title": "Stored", "author": "", "is_draft": False,
            "created": "2026-03-18T00:00:00Z", "updated": "", "state": "OPEN",
            "checked_at": ""}
        dash.save_review_store(store)
        with mock.patch.object(dash, "fetch_prs", return_value=([], "")), \
                mock.patch.object(dash, "review_channel_config",
                                  return_value=(["team_devs"], "")), \
                mock.patch.object(dash, "slack_token",
                                  return_value=("", dash.SLACK_NO_TOKEN)), \
                mock.patch.object(dash, "sync_slack_requests") as sync, \
                mock.patch.object(dash, "refresh_slack_pr_state"):
            prs, _, slack_err = dash.fetch_all_prs()
        sync.assert_not_called()
        self.assertEqual(slack_err, dash.SLACK_NO_TOKEN)
        self.assertEqual(len(prs["assigned"]), 1)

    def test_fetch_all_drops_requests_from_deselected_channels(self):
        store = tracked_store(PR1)
        store["requests"][PR1]["channel"] = "old"
        store["requests"][PR1]["ts"] = f"{time_now() - 3600:.6f}"
        store["channels"]["old"] = {"id": "C1", "last_ts": ""}
        store["prs"][PR1] = {
            "title": "Old", "author": "", "is_draft": False,
            "created": "2026-03-18T00:00:00Z", "updated": "", "state": "OPEN",
            "checked_at": ""}
        dash.save_review_store(store)
        with mock.patch.object(dash, "fetch_prs", return_value=([], "")), \
                mock.patch.object(dash, "review_channel_config",
                                  return_value=(["new"], "")), \
                mock.patch.object(dash, "slack_token", return_value=("t", "")), \
                mock.patch.object(dash, "sync_slack_requests", return_value=""), \
                mock.patch.object(dash, "refresh_slack_pr_state"):
            prs, _, _ = dash.fetch_all_prs()
        self.assertEqual(prs["assigned"], [])
        saved = dash.load_review_store()
        self.assertNotIn(PR1, saved["requests"])
        self.assertNotIn("old", saved["channels"])

    def _fetch_with_old_thread(self, fetch_prs):
        url1 = make_pr(1)["url"]
        thread = {"channel": "team_devs", "ts": f"{time_now() - 11 * 86400:.6f}",
                  "permalink": "https://example.slack.com/archives/G/p2",
                  "is_request": True}

        def sync(store, *a, **k):
            store["threads"][url1] = dict(thread)
            return ""
        with mock.patch.object(dash, "fetch_prs", side_effect=fetch_prs), \
                mock.patch.object(dash, "_graphql_pr_states", return_value=None), \
                mock.patch.object(dash, "review_channel_config",
                                  return_value=(["team_devs"], "UME")), \
                mock.patch.object(dash, "slack_token", return_value=("t", "")), \
                mock.patch.object(dash, "sync_slack_requests", side_effect=sync), \
                mock.patch.object(dash, "refresh_slack_pr_state"):
            return url1, dash.fetch_all_prs()

    def test_fetch_all_attaches_threads_and_keeps_live_old_threads(self):
        url1, (prs, _, _) = self._fetch_with_old_thread(
            lambda kind: ([make_pr(1)] if kind == "mine" else [], ""))
        link = "https://example.slack.com/archives/G/p2"
        self.assertEqual(prs["mine"][0]["slack_permalink"], link)
        self.assertIn(url1, dash.load_review_store()["threads"])
        dash.save_prs_cache(prs)
        self.assertEqual(dash.load_prs_cache()[0]["mine"][0]["slack_permalink"], link)

    def test_fetch_all_gh_error_does_not_prune_threads(self):
        url1, (_, gh_err, _) = self._fetch_with_old_thread(
            lambda kind: ([], "gh failed"))
        self.assertEqual(gh_err, "gh failed")
        self.assertIn(url1, dash.load_review_store()["threads"])


class ReviewChannelPrefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prefs = Path(self.tmp.name) / "prefs.json"
        env = Path(self.tmp.name) / ".env"
        env.write_text("SB_AGENTS_REVIEW_CHANNELS=a\n")
        patcher = mock.patch.dict(os.environ, {"SB_AGENTS_ENV_FILE": str(env)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("SB_AGENTS_REVIEW_CHANNELS", None)
        pp = mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs)
        pp.start()
        self.addCleanup(pp.stop)

    def _channels(self, prefs):
        if prefs is not None:
            self.prefs.write_text(json.dumps(prefs))
        return dash.review_channel_config()[0]

    def test_pref_list_is_normalised(self):
        self.assertEqual(
            self._channels({"review_channels": ["b", "#c", " c ", ""]}), ["b", "c"])

    def test_empty_pref_list_means_none(self):
        self.assertEqual(self._channels({"review_channels": []}), [])

    def test_non_list_pref_falls_back_to_env(self):
        self.assertEqual(self._channels({"review_channels": "a,b"}), ["a"])

    def test_no_pref_uses_env(self):
        self.assertEqual(self._channels(None), ["a"])


class ListSlackChannelsTests(unittest.TestCase):
    def test_pages_merged_sorted_with_team_id(self):
        calls = []
        pages = [
            {"ok": True,
             "channels": [{"name": "zeta", "id": "C3", "is_private": True,
                           "created": 1600000000, "updated": 1700000000500}],
             "response_metadata": {"next_cursor": "CUR"}},
            {"ok": True,
             "channels": [{"name": "alpha", "id": "C1"}], "response_metadata": {}},
        ]

        def api_get(method, params, token):
            calls.append((method, dict(params), token))
            return pages[len(calls) - 1]
        store = {"identity": {"team_id": "T1"}}
        chans, err = dash.list_slack_channels(store, "tok", api_get)
        self.assertEqual(err, "")
        self.assertEqual(
            chans,
            [{"name": "alpha", "id": "C1", "is_private": False, "created": None,
              "updated": None, "last_read": None, "own_last_ts": None},
             {"name": "zeta", "id": "C3", "is_private": True, "created": 1600000000.0,
              "updated": 1700000000.5, "last_read": None, "own_last_ts": None}])
        self.assertEqual(len(calls), 2)
        self.assertNotIn("cursor", calls[0][1])
        self.assertEqual(calls[1][1]["cursor"], "CUR")
        self.assertTrue(all(c[1]["team_id"] == "T1" for c in calls))

    def test_error_page(self):
        chans, err = dash.list_slack_channels(
            {"identity": {}}, "tok",
            lambda m, p, t: {"ok": False, "error": "missing_scope"})
        self.assertEqual((chans, err), ([], "missing_scope"))


class ChannelActivityTests(unittest.TestCase):
    def test_signal_priority(self):
        chan = {"own_last_ts": 4, "last_read": 3, "updated": 2, "created": 1}
        self.assertEqual(dash.channel_activity(chan), ("you", 4.0))
        chan["own_last_ts"] = None
        self.assertEqual(dash.channel_activity(chan), ("read", 3.0))
        chan["last_read"] = None
        self.assertEqual(dash.channel_activity(chan), ("updated", 2.0))
        chan["updated"] = None
        self.assertEqual(dash.channel_activity(chan), ("created", 1.0))
        chan["created"] = None
        self.assertIsNone(dash.channel_activity(chan))

    def test_sort_modes(self):
        chans = [
            {"name": "b", "updated": 10}, {"name": "A"}, {"name": "c", "own_last_ts": 5},
            {"name": "d", "updated": 20}, {"name": "Z"},
        ]
        names = lambda mode: [c["name"] for c in dash.sort_review_channels(chans, mode)]
        self.assertEqual(names("name"), ["A", "b", "c", "d", "Z"])
        self.assertEqual(names("activity"), ["d", "b", "c", "A", "Z"])

    def test_filter_is_fuzzy_and_ranked_stably(self):
        rows = [{"name": "xrel"}, {"name": "releases"}, {"name": "r_e_l"}, {"name": "other"}]
        hay = lambda r: r["name"]
        out = dash.filter_review_channels(rows, "rel", hay)
        self.assertEqual([r["name"] for r in out], ["releases", "xrel", "r_e_l"])
        self.assertEqual(dash.filter_review_channels(rows, "", hay), rows)


def _http_429(retry_after="1"):
    return urllib.error.HTTPError(
        "https://slack.com/api/x", 429, "rate", {"Retry-After": retry_after}, None)


class EnrichChannelActivityTests(unittest.TestCase):
    def _cache(self):
        return {"team_id": "T1", "channels": [
            {"id": "C1", "name": "a", "last_read": None, "own_last_ts": None},
            {"id": "C2", "name": "b", "last_read": None, "own_last_ts": None},
        ]}

    def test_search_pages_and_read_markers(self):
        def api_get(method, params, token):
            self.assertEqual(params["team_id"], "T1")
            if method == "search.messages":
                self.assertEqual(params["query"], "from:<@U1>")
                matches = {
                    1: [{"ts": "100.1", "channel": {"id": "C1"}},
                        {"ts": "300.0", "channel": {"id": "C2"}}],
                    2: [{"ts": "200.0", "channel": {"id": "C1"}},
                        {"ts": "50.0", "channel": {"id": "CX"}}],
                }[params["page"]]
                return {"ok": True, "messages": {"matches": matches, "paging": {"pages": 2}}}
            return {"ok": True, "channel": {"last_read": "7.5"}}
        cache, progress = self._cache(), []
        sources = dash.enrich_channel_activity(
            cache, "tok", "U1", api_get, progress=lambda d, t: progress.append((d, t)))
        self.assertEqual(sources, ["search", "last_read"])
        self.assertEqual([c["own_last_ts"] for c in cache["channels"]], [200.0, 300.0])
        self.assertEqual([c["last_read"] for c in cache["channels"]], [7.5, 7.5])
        self.assertEqual(progress, [(1, 2), (2, 2)])
        self.assertEqual(cache["activity_sources"], sources)
        self.assertIsNotNone(cache["enriched_at"])

    def test_missing_scope_skips_search(self):
        def api_get(method, params, token):
            if method == "search.messages":
                return {"ok": False, "error": "missing_scope"}
            return {"ok": True, "channel": {"last_read": "9"}}
        cache = self._cache()
        self.assertEqual(dash.enrich_channel_activity(cache, "tok", "U1", api_get),
                         ["last_read"])
        self.assertEqual([c["own_last_ts"] for c in cache["channels"]], [None, None])
        self.assertEqual([c["last_read"] for c in cache["channels"]], [9.0, 9.0])

    def test_429_retried_once_with_sleep(self):
        state = {"info_calls": 0}

        def api_get(method, params, token):
            if method == "search.messages":
                return {"ok": False, "error": "missing_scope"}
            state["info_calls"] += 1
            if state["info_calls"] == 1:
                raise _http_429("2")
            return {"ok": True, "channel": {"last_read": "5"}}
        cache, sleeps = self._cache(), []
        dash.enrich_channel_activity(cache, "tok", "U1", api_get, sleep=sleeps.append)
        self.assertEqual(sleeps, [2])
        self.assertEqual(state["info_calls"], 3)
        self.assertEqual([c["last_read"] for c in cache["channels"]], [5.0, 5.0])

    def test_non_ok_info_leaves_none(self):
        def api_get(method, params, token):
            if method == "search.messages":
                return {"ok": False, "error": "missing_scope"}
            if params["channel"] == "C1":
                return {"ok": False, "error": "channel_not_found"}
            return {"ok": True, "channel": {"last_read": "5"}}
        cache = self._cache()
        self.assertEqual(dash.enrich_channel_activity(cache, "tok", "U1", api_get),
                         ["last_read"])
        self.assertEqual([c["last_read"] for c in cache["channels"]], [None, 5.0])

    def test_nothing_succeeds(self):
        def api_get(method, params, token):
            raise OSError("down")
        cache = self._cache()
        self.assertEqual(dash.enrich_channel_activity(cache, "tok", "U1", api_get), [])


class ChannelDirCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sub" / "channels.json"
        patcher = mock.patch.dict(os.environ, {"SB_AGENTS_SLACK_CHANNELS_CACHE": str(self.path)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_round_trip_and_clear(self):
        cache = dash.empty_channel_dir()
        cache.update(fetched_at=12.0, user_id="U1", channels=[{"id": "C1", "name": "a"}])
        dash.save_channel_dir(cache)
        self.assertEqual(dash.load_channel_dir(), cache)
        dash.clear_channel_dir()
        self.assertFalse(self.path.exists())
        self.assertEqual(dash.load_channel_dir(), dash.empty_channel_dir())

    def test_corrupt_file_gives_empty_shape(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{nope")
        cache = dash.load_channel_dir()
        self.assertEqual((cache["channels"], cache["fetched_at"]), ([], None))
        self.path.write_text('{"channels": "x"}')
        self.assertEqual(dash.load_channel_dir(), dash.empty_channel_dir())


class PruneUnlistedChannelsTests(unittest.TestCase):
    def test_keeps_only_listed_channels(self):
        store = {
            "channels": {"a": {"id": "A"}, "b": {"id": "B"}},
            "requests": {"u1": {"channel": "a"}, "u2": {"channel": "b"}},
            "threads": {"u1": {"channel": "a"}, "u2": {"channel": "b"}},
        }
        dash.prune_unlisted_channels(store, ["a"])
        self.assertEqual(list(store["channels"]), ["a"])
        self.assertEqual(list(store["requests"]), ["u1"])
        self.assertEqual(list(store["threads"]), ["u1"])


class AttachThreadsTests(unittest.TestCase):
    def test_attach_from_threads_then_requests_fallback(self):
        prs = prs_of(mine=[make_pr(1)], review=[make_pr(2)], involves=[make_pr(3)])
        url1, url2 = prs["mine"][0]["url"], prs["review"][0]["url"]
        store = tracked_store(url2)
        store["threads"][url1] = {
            "channel": "team_devs", "ts": "111.000000",
            "permalink": "https://example.slack.com/archives/G/p111000000",
            "is_request": False}
        dash.attach_slack_threads(prs, store)
        self.assertEqual(
            (prs["mine"][0]["slack_permalink"], prs["mine"][0]["slack_channel"],
             prs["mine"][0]["slack_ts"]),
            ("https://example.slack.com/archives/G/p111000000",
             "team_devs", "111.000000"))
        self.assertEqual(prs["review"][0]["slack_permalink"],
                         "https://example.slack.com/archives/G/p1")
        self.assertNotIn("slack_permalink", prs["involves"][0])


def time_now():
    return datetime.datetime.now(datetime.timezone.utc).timestamp()


class HelperTests(unittest.TestCase):
    def test_review_skill_name(self):
        self.assertEqual(dash.review_skill_name(["foo", "review-pr"]), "review-pr")
        self.assertEqual(dash.review_skill_name(["code-review"]), "code-review")
        self.assertEqual(dash.review_skill_name([]), "code-review")

    def test_review_job_name_and_prompt(self):
        pr = make_pr(12079, title="x" * 100)
        name = dash.review_job_name(pr)
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.startswith("Review my-backend#12079: "))
        self.assertEqual(
            dash.review_job_prompt("review-pr", pr),
            "/review-pr https://github.com/my-org/my-backend/pull/12079",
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
        issue = make_pr(8, kind="assigned")
        self.assertEqual(dash.pr_row_parts(issue, 120)[1], "Issue ")
        ready = make_pr(757, title="t" * 300)
        self.assertEqual(dash.pr_row_parts(draft, 120)[1], "Draft ")
        self.assertEqual(dash.pr_row_parts(ready, 120)[1], "Ready ")
        parts = dash.pr_row_parts(ready, 100)
        self.assertLessEqual(len("".join(parts)), 100)
        linked = {**make_pr(5), "slack_permalink": "x"}
        self.assertTrue(dash.pr_row_parts(linked, 120)[-1].startswith("💬 "))
        self.assertFalse(dash.pr_row_parts(make_pr(5), 120)[-1].startswith("💬 "))
        plain = dash.format_pr_row_plain(draft)
        self.assertIn("#756", plain)
        self.assertIn("Draft", plain)
        self.assertEqual(
            dash.format_pr_row_plain(
                {"kind": dash.ROW_PR_SECTION, "name": "My PRs (0)"}
            ).strip(),
            "My PRs (0)",
        )


class RowPartsTierTests(unittest.TestCase):
    def test_prefix_by_tier(self):
        for tier, glyph in ((2, "🔥"), (1, "📌"), (0, None)):
            for selected in (False, True):
                row = {**make_pr(1), "tier": tier}
                prefix = dash.pr_row_parts(row, 120, selected=selected)[0]
                self.assertEqual(dash.display_width(prefix), 5)
                if glyph:
                    self.assertIn(glyph, prefix)
                else:
                    self.assertNotIn("🔥", prefix)
                    self.assertNotIn("📌", prefix)
                self.assertEqual("●" in prefix, selected)

    def test_plain_contains_pin(self):
        plain = dash.format_pr_row_plain({**make_pr(1), "tier": 1})
        self.assertIn("📌", plain)


class TabSwitchTests(unittest.TestCase):
    def test_fetch_once_on_first_switch(self):
        d = make_dash()
        d._switch_tab(dash.TAB_PRS)
        d._switch_tab(dash.TAB_JOBS)
        d._switch_tab(dash.TAB_PRS)
        self.assertEqual(d.fetch_calls, 1)

    def test_first_switch_shows_cache_then_fetches(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prs.json"
            stamp = dash.save_prs_cache(prs_of(mine=[make_pr(5)]), path=path)
            d = make_dash()
            with mock.patch.dict(os.environ, {"SB_AGENTS_PRS_CACHE": str(path)}):
                d._switch_tab(dash.TAB_PRS)
                self.assertEqual(d.prs["mine"][0]["number"], 5)
                self.assertEqual(d.prs_data_at, stamp)
                self.assertEqual(d.fetch_calls, 1)
                d._switch_tab(dash.TAB_JOBS)
                with mock.patch.object(dash, "load_prs_cache") as load:
                    d._switch_tab(dash.TAB_PRS)
                load.assert_not_called()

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
        self.assertEqual(d.tab, dash.TAB_JIRA)
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_DOCKER)
        d._handle_key(ord("]"))
        self.assertEqual(d.tab, dash.TAB_JOBS)
        d._handle_key(ord("["))
        self.assertEqual(d.tab, dash.TAB_DOCKER)


class PrsKeyTests(unittest.TestCase):
    def setUp(self):
        self.d = make_dash(dash.TAB_PRS)
        self.calls = []
        for name in ("_action_kill", "_action_stop", "_action_pr_review",
                     "_action_pr_open_all_review", "_action_pr_open",
                     "_action_pr_fix",
                     "_enter_job", "_action_pin", "_action_current"):
            setattr(self.d, name, lambda n=name: self.calls.append(n))
        for name in ("_action_pr_current", "_action_pr_pin"):
            setattr(self.d, name, lambda n=name: self.calls.append(n))
        self.d._action_pr_tier = lambda delta: self.calls.append(("tier", delta))
        self.d._action_tier = lambda delta: self.calls.append(("jobtier", delta))

    def test_job_actions_unreachable(self):
        self.d._handle_key(ord("x"))
        self.d._handle_key(ord("K"))
        self.assertEqual(self.calls, [])

    def test_pr_keys(self):
        self.d._handle_key(ord("R"))
        self.d._handle_key(ord("O"))
        self.d._handle_key(ord("o"))
        self.d._handle_key(10)
        self.d._handle_key(ord("n"))
        self.assertEqual(
            self.calls,
            ["_action_pr_review", "_action_pr_open_all_review",
             "_action_pr_open", "_action_pr_open", "_action_pr_fix"],
        )

    def test_prioritise_keys(self):
        for ch in "ctp+-=":
            self.d._handle_key(ord(ch))
        self.assertEqual(
            self.calls,
            ["_action_pr_current", "_action_pr_pin", "_action_pr_pin",
             ("tier", 1), ("tier", -1), ("tier", 1)],
        )

    def test_refresh_key_is_non_blocking(self):
        self.d._fetch_prs = mock.Mock()
        self.d._handle_key(ord("r"))
        self.d._fetch_prs.assert_called_once_with(announce=True)
        self.assertEqual(self.d.flash_msg, "Refreshing PRs…")

    def test_quit_asks_first(self):
        self.d._confirm = lambda title, items: False
        self.assertTrue(self.d._handle_key(ord("q")))
        self.d._confirm = lambda title, items: True
        self.assertFalse(self.d._handle_key(ord("q")))

    def test_home_end_skip_headers(self):
        d = self.d
        d.rows = dash.build_pr_rows(
            prs_of(mine=[make_pr(1), make_pr(2)], review=[make_pr(3)]))
        d._handle_key(curses.KEY_HOME)
        self.assertEqual(d.cursor, 1)
        d._handle_key(curses.KEY_END)
        self.assertEqual(d.cursor, 5)


class PrActionTests(unittest.TestCase):
    def setUp(self):
        self.d = make_dash(dash.TAB_PRS)
        self.mine = [make_pr(1, title="A"), make_pr(2, title="B")]
        self.review = [make_pr(3, repo="my-core", title="C")]
        self.d.prs = prs_of(mine=self.mine, review=self.review)
        self.d.rows = dash.build_pr_rows(self.d.prs)
        self.launched = []
        self.launch_kwargs = []

        def launch(*a, **k):
            self.launched.append(a)
            self.launch_kwargs.append(k)

        self.d._launch_job = launch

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

    def test_batch_dispatch_never_opens_the_launched_jobs(self):
        d = self.d
        d._confirm = lambda *a, **k: True
        d._skills = lambda: []
        d.open_new_jobs = True
        d.selected = {p["id"] for p in self.mine}
        d._action_pr_review()
        self.assertEqual(len(self.launched), 2)
        self.assertTrue(all(k.get("open_after") is False for k in self.launch_kwargs))
        self.launch_kwargs.clear()
        d.selected = {p["id"] for p in self.mine}
        d._action_pr_fix()
        self.assertEqual(len(self.launch_kwargs), 2)
        self.assertTrue(all(k.get("open_after") is False for k in self.launch_kwargs))

    def test_review_dispatch_falls_back_to_code_review(self):
        d = self.d
        d._confirm = lambda *a, **k: True
        d._skills = lambda: []
        d.cursor = 1
        d._action_pr_review()
        self.assertEqual(self.launched[0][2], f"/code-review {self.mine[0]['url']}")

    def test_review_skips_issue_rows(self):
        d = self.d
        d._confirm = mock.Mock(return_value=True)
        d._skills = lambda: []
        issue = make_pr(50, title="Issue", kind="assigned")
        d.prs = prs_of(mine=self.mine, assigned=[issue])
        d.rows = dash.build_pr_rows(d.prs)
        d.cursor = next(i for i, r in enumerate(d.rows) if r.get("is_issue"))
        d._action_pr_review()
        self.assertEqual(self.launched, [])
        d._confirm.assert_not_called()
        self.assertIn("Issues can't be AI-reviewed", d.flash_msg)
        d.selected = {issue["id"], self.mine[0]["id"]}
        d._action_pr_review()
        self.assertEqual(len(self.launched), 1)
        self.assertEqual(self.launched[0][2], f"/code-review {self.mine[0]['url']}")
        self.assertEqual(len(d._confirm.call_args.args[1]), 1)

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

        def failing(*a, **k):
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
        d.prs["review"] = []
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

    def _with_thread(self, *indexes):
        for i in indexes:
            self.mine[i]["slack_permalink"] = f"https://example.slack.com/archives/G/p{i}"
        self.d.rows = dash.build_pr_rows(self.d.prs)

    def test_s_opens_slack_thread_for_cursor_pr(self):
        d = self.d
        self._with_thread(0)
        d.cursor = 1
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._handle_prs_key(ord("s"))
        opener.assert_called_once_with([self.mine[0]["slack_permalink"]])
        self.assertTrue(d.flash_msg.startswith("Opened 1 Slack thread"))

    def test_s_without_thread_flashes(self):
        d = self.d
        d.cursor = 1
        with mock.patch.object(dash, "open_urls") as opener:
            d._handle_prs_key(ord("s"))
        opener.assert_not_called()
        self.assertEqual(d.flash_msg, "No Slack thread known for this PR")

    def test_s_mixed_selection_reports_missing(self):
        d = self.d
        self._with_thread(0)
        d.selected = {self.mine[0]["id"], self.mine[1]["id"]}
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._handle_prs_key(ord("s"))
        opener.assert_called_once_with([self.mine[0]["slack_permalink"]])
        self.assertIn("1 PR(s) have none", d.flash_msg)

    def test_selection_wins_over_cursor_job_row(self):
        d = self.d
        pr_row = next(r for r in d.rows if r["kind"] == dash.ROW_PR)
        d.rows = [pr_row, {"kind": dash.ROW_PR_JOB, "id": "prjob:x", "job_id": "j1",
                           "pr_url": pr_row["url"]}]
        d.cursor = 1
        d.selected = {pr_row["id"]}
        d._open_in_claude = mock.Mock()
        d._apply_pr_link_toggles = mock.Mock()
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._action_pr_open()
        opener.assert_called_once_with([pr_row["url"]])
        d._open_in_claude.assert_not_called()
        d._pick_job = mock.Mock(return_value=None)
        d._action_pr_link_job()
        d._apply_pr_link_toggles.assert_not_called()


class PrPinActionTests(unittest.TestCase):
    def setUp(self):
        d = self.d = make_dash(dash.TAB_PRS)
        self.mine = [make_pr(1, title="A"), make_pr(2, title="B")]
        d.prs = prs_of(mine=self.mine)
        d._rebuild_rows = dash.Dashboard._rebuild_rows.__get__(d)
        d._prs_fetch_in_flight = lambda: False
        for name in ("_action_pr_current", "_action_pr_pin", "_action_pr_tier",
                     "_pr_tier", "_commit_pr_pins", "_pr_targets",
                     "_select_by_id", "_clamp_scroll"):
            setattr(d, name, getattr(dash.Dashboard, name).__get__(d))
        d._toggle_urls = dash.Dashboard._toggle_urls
        d.TIER_NAMES = dash.Dashboard.TIER_NAMES
        d.rows = dash.build_pr_rows(d.prs)
        d.cursor = 2
        self.url = self.mine[1]["url"]
        self.id = self.mine[1]["id"]

    def _cursor_id(self):
        return self.d.rows[self.d.cursor]["id"]

    def test_pin_hoists_and_unpins(self):
        d = self.d
        d.selected = {self.id}
        d._action_pr_pin()
        self.assertEqual(dash.read_pr_pins(d.jobs_dir), ([self.url], [], []))
        self.assertEqual(d.rows[0]["name"], "Current / pinned (1)")
        self.assertEqual(self._cursor_id(), self.id)
        self.assertEqual(d.selected, set())
        self.assertIn("Pinned 1", d.flash_msg)
        d._action_pr_pin()
        self.assertEqual(dash.read_pr_pins(d.jobs_dir), ([], [], []))
        self.assertIn("Unpinned 1", d.flash_msg)
        self.assertEqual(self._cursor_id(), self.id)

    def test_current_toggles(self):
        d = self.d
        d._action_pr_current()
        self.assertEqual(dash.read_pr_pins(d.jobs_dir), ([], [self.url], []))
        self.assertEqual(d.flash_msg, "Marked 1 as current")
        d._action_pr_current()
        self.assertEqual(d.pr_current, [])
        self.assertEqual(d.flash_msg, "Unmarked 1 current")

    def test_tier_up_twice(self):
        d = self.d
        d._action_pr_tier(1)
        self.assertEqual((d.pr_pinned, d.pr_current), ([self.url], []))
        self.assertEqual(self._cursor_id(), self.id)
        d._action_pr_tier(1)
        self.assertEqual((d.pr_pinned, d.pr_current), ([self.url], [self.url]))
        self.assertEqual(d.rows[1]["tier"], 2)
        self.assertEqual(d.flash_msg, "Promoted 1 to current")
        d._action_pr_tier(1)
        self.assertEqual(d.pr_active, [self.url])
        self.assertEqual(d.rows[1]["tier"], 3)
        self.assertEqual(d.flash_msg, "Promoted 1 to active")
        d._action_pr_tier(1)
        self.assertEqual(d.flash_msg, "Already active")

    def test_tier_down(self):
        d = self.d
        d.pr_pinned, d.pr_current = [self.url], [self.url]
        d._rebuild_rows()
        d._select_by_id(self.id)
        d._action_pr_tier(-1)
        self.assertEqual((d.pr_pinned, d.pr_current), ([self.url], []))
        self.assertEqual(d.flash_msg, "Demoted 1 to pinned")
        d._action_pr_tier(-1)
        self.assertEqual((d.pr_pinned, d.pr_current), ([], []))
        d._action_pr_tier(-1)
        self.assertEqual(d.flash_msg, "Already standard")

    def test_no_target(self):
        d = self.d
        d.cursor = 0
        for action in (d._action_pr_pin, d._action_pr_current,
                       lambda: d._action_pr_tier(1)):
            d.flash_msg = ""
            action()
            self.assertEqual(d.flash_msg, "Select a PR first")


class HelpTests(unittest.TestCase):
    def _titles(self, tab):
        d = make_dash(tab)
        return [t for t, _ in d._help_sections()]

    def test_prs_tab(self):
        titles = self._titles(dash.TAB_PRS)
        self.assertIn("PRs", titles)
        self.assertIn("Prioritise", titles)
        for t in ("Manage jobs", "Expand & collapse", "Job groups"):
            self.assertNotIn(t, titles)

    def test_jobs_tab(self):
        titles = self._titles(dash.TAB_JOBS)
        self.assertIn("Manage jobs", titles)
        self.assertNotIn("PRs", titles)

    def test_sections_composition(self):
        D = dash.Dashboard
        self.assertEqual(D.HELP_SECTIONS, D.HELP_TABS + D.HELP_JOBS_SECTIONS)


class DrawSmokeTests(unittest.TestCase):
    def test_draw_prs_tab(self):
        d = make_dash(dash.TAB_PRS)
        d.sort_idx = d.group_idx = 0
        d.hidden_columns = set()
        d.total_jobs = 0
        d.prs["mine"] = [make_pr(1)]
        d.rows = dash.build_pr_rows(d.prs)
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
        self.assertTrue(any("assigned" in t and "wider" in t for t in texts))
        self.assertTrue(any("!/c/t" in t for t in texts))

    def _draw_texts(self, in_flight):
        d = make_dash(dash.TAB_PRS)
        d.sort_idx = d.group_idx = 0
        d.hidden_columns = set()
        d.total_jobs = 0
        d.prs_data_at = "2026-01-01T00:00:00Z"
        d.rows = dash.build_pr_rows(prs_of())
        d._prs_fetch_in_flight = lambda: in_flight
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw()
        return [c.args[2] for c in d.scr.addnstr.call_args_list]

    def test_header_fetching_with_cache(self):
        texts = self._draw_texts(True)
        self.assertTrue(any("fetching…" in t and "cached" in t for t in texts))

    def test_header_cached_only(self):
        texts = self._draw_texts(False)
        self.assertTrue(any("cached" in t for t in texts))
        self.assertFalse(any("fetching…" in t for t in texts))


if __name__ == "__main__":
    unittest.main()
