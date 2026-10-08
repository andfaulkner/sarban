#!/usr/bin/env python3
"""Unit tests for the PRs tab in cb-agents-dash.

Never calls the real `gh` or `open`.

Run directly:  python3 tests/cb-agents/test_dash_prs.py
"""

import curses
import importlib.util
import datetime
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

_tmp_cache_dir = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "CB_AGENTS_PRS_CACHE": str(Path(_tmp_cache_dir.name) / "default-prs.json"),
})


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp_cache_dir.cleanup()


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
        self.assertEqual(dash.read_pr_pins(self.tmp.name), (["a", "b"], ["b"]))

    def test_unusable_files(self):
        self.assertEqual(dash.read_pr_pins(self.tmp.name), ([], []))
        for text in ("{nope", "[]", json.dumps({"pinned": "x", "current": []}),
                     json.dumps({"pinned": [], "current": {}})):
            self.path.write_text(text)
            self.assertEqual(dash.read_pr_pins(self.tmp.name), ([], []))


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
        with mock.patch.dict(os.environ, {"CB_AGENTS_PRS_CACHE": "/x/y.json"}):
            self.assertEqual(dash.prs_cache_path(), Path("/x/y.json"))
        with mock.patch.dict(os.environ, {"CB_AGENTS_PRS_CACHE": "  "}):
            self.assertEqual(dash.prs_cache_path(), dash.PRS_CACHE_FILE)
        with mock.patch.dict(os.environ):
            os.environ.pop("CB_AGENTS_PRS_CACHE", None)
            self.assertEqual(dash.prs_cache_path(), dash.PRS_CACHE_FILE)


class BackgroundFetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "prs.json"
        patcher = mock.patch.dict(os.environ, {"CB_AGENTS_PRS_CACHE": str(self.cache)})
        patcher.start()
        self.addCleanup(patcher.stop)
        d = self.d = make_dash(dash.TAB_PRS)
        for name in ("_fetch_prs", "_poll_prs_fetch", "_prs_fetch_in_flight"):
            setattr(d, name, getattr(dash.Dashboard, name).__get__(d))
        d._rebuild_rows = mock.Mock()
        for target, value in (
            ("review_channel_config", ([], "", "")),
            ("fetch_slack_review_prs", ([], "")),
        ):
            patcher = mock.patch.object(dash, target, return_value=value)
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
        gone = "https://github.com/cloudbeds/mfd/pull/999"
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
        self.assertEqual(dash.read_pr_pins(d.jobs_dir), ([live], []))

    def test_no_second_thread_while_in_flight(self):
        d = self.d
        d._prs_thread = mock.Mock(is_alive=lambda: True)
        with mock.patch.object(dash.threading, "Thread") as thread:
            d._fetch_prs()
        thread.assert_not_called()

    def test_slack_error_alone_still_applies_and_caches(self):
        d = self.d
        slack_pr = {**make_pr(77, kind="assigned"), "via": "slack"}
        with mock.patch.object(dash, "fetch_prs", side_effect=self._fake_fetch), \
                mock.patch.object(dash, "fetch_slack_review_prs",
                                  return_value=([slack_pr], "missing_scope")):
            self._run_fetch()
        self.assertTrue(d._poll_prs_fetch())
        self.assertEqual(d.prs_error, "")
        self.assertEqual(d.prs_slack_error, "missing_scope")
        self.assertIn(77, [p["number"] for p in d.prs["assigned"]])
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
        base = {"CB_AGENTS_ENV_FILE": str(self.env)}
        with mock.patch.dict(os.environ, {**base, **(environ or {})}):
            for key in ("CB_AGENTS_REVIEW_CHANNELS", "SLACK_USER_TOKEN", "slack_user_id"):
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
        channels, token, user = self._config(
            "CB_AGENTS_REVIEW_CHANNELS=#payments_devs, squad_payment_processing\n"
            "SLACK_USER_TOKEN=xoxp-fake\nslack_user_id=U123\n"
        )
        self.assertEqual(channels, ["payments_devs", "squad_payment_processing"])
        self.assertEqual((token, user), ("xoxp-fake", "U123"))

    def test_environ_overrides_file(self):
        channels, token, _ = self._config(
            "CB_AGENTS_REVIEW_CHANNELS=a\nSLACK_USER_TOKEN=file\n",
            {"CB_AGENTS_REVIEW_CHANNELS": "b,,#c", "SLACK_USER_TOKEN": "env"},
        )
        self.assertEqual((channels, token), (["b", "c"], "env"))

    def test_env_path_override(self):
        with mock.patch.dict(os.environ, {"CB_AGENTS_ENV_FILE": "/x/.env"}):
            self.assertEqual(dash.workspace_env_path(), Path("/x/.env"))


REVIEW_POST = (
    ":point_right: *PR link* <https://github.com/cloudbeds/mfd-payments/pull/123>\n"
    ":mag_right: *Reviewers*<@U111>, <@U222>\n"
    ":technologist: *Requested by* <@U333>\n"
    ":noted: *Additional info* please look"
)


class ParseReviewRequestTests(unittest.TestCase):
    def test_skill_format(self):
        self.assertEqual(dash.parse_review_request(REVIEW_POST), {
            "url": "https://github.com/cloudbeds/mfd-payments/pull/123",
            "owner": "cloudbeds", "repo": "mfd-payments", "number": 123,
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


def slack_msg(url, reviewers, age_days=1, ts=None):
    text = (f"*PR link* <{url}>\n*Reviewers*"
            + ", ".join(f"<@{u}>" for u in reviewers))
    when = ts if ts is not None else NOW.timestamp() - age_days * 86400
    return {"text": text, "ts": f"{when:.6f}", "permalink": "https://slack/p1"}


def slack_page(matches, page=1, pages=1):
    return {"ok": True, "messages": {
        "matches": matches, "paging": {"page": page, "pages": pages}}}


class FakeSlackApi:
    def __init__(self, pages):
        self.pages = list(pages)
        self.calls = []

    def __call__(self, url, params, token):
        self.calls.append((url, dict(params), token))
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return page


def gh_runner(state="OPEN", fail=False):
    def runner(argv, **kw):
        if fail:
            return completed(1, stderr="nope")
        url = argv[3]
        number = int(url.rsplit("/", 1)[1])
        return completed(0, json.dumps({
            "number": number, "title": f"Title {number}", "url": url,
            "author": {"login": "bob"}, "isDraft": False, "state": state,
            "createdAt": "2026-03-18T00:00:00Z",
            "updatedAt": "2026-03-19T00:00:00Z",
        }))
    return runner


PR1 = "https://github.com/cloudbeds/mfd-payments/pull/1"
PR2 = "https://github.com/cloudbeds/mfd-payments/pull/2"


class SlackFetchTests(unittest.TestCase):
    def _fetch(self, api, runner=None, channels=("payments_devs",), token="t"):
        return dash.fetch_slack_review_prs(
            list(channels), token, "UME", now=NOW, api_get=api,
            runner=runner or gh_runner(),
        )

    def test_no_channels(self):
        api = FakeSlackApi([])
        self.assertEqual(self._fetch(api, channels=()), ([], ""))
        self.assertEqual(api.calls, [])

    def test_no_token(self):
        api = FakeSlackApi([])
        prs, err = self._fetch(api, token="")
        self.assertEqual(prs, [])
        self.assertIn("SLACK_USER_TOKEN", err)
        self.assertEqual(api.calls, [])

    def test_no_user_id(self):
        prs, err = dash.fetch_slack_review_prs(
            ["c"], "t", "", now=NOW, api_get=FakeSlackApi([]))
        self.assertIn("slack_user_id", err)

    def test_query_and_item_shape(self):
        api = FakeSlackApi([slack_page([slack_msg(PR1, ["UME"])])])
        prs, err = self._fetch(api)
        _, params, token = api.calls[0]
        self.assertEqual(token, "t")
        self.assertIn("in:#payments_devs", params["query"])
        self.assertIn("Reviewers", params["query"])
        self.assertIn("after:2026-03-09", params["query"])
        self.assertEqual(err, "")
        self.assertEqual(prs, [{
            "id": PR1, "kind": "assigned", "repo": "cloudbeds/mfd-payments",
            "repo_short": "mfd-payments", "number": 1, "title": "Title 1",
            "url": PR1, "author": "bob", "is_draft": False, "is_issue": False,
            "created": "2026-03-18T00:00:00Z", "updated": "2026-03-19T00:00:00Z",
            "via": "slack", "slack_channel": "payments_devs",
            "slack_permalink": "https://slack/p1",
            "slack_ts": prs[0]["slack_ts"],
        }])

    def test_pagination(self):
        api = FakeSlackApi([
            slack_page([slack_msg(PR1, ["UME"])], page=1, pages=2),
            slack_page([slack_msg(PR2, ["UME"])], page=2, pages=2),
        ])
        prs, _ = self._fetch(api)
        self.assertEqual([c[1]["page"] for c in api.calls], [1, 2])
        self.assertEqual(sorted(p["number"] for p in prs), [1, 2])

    def test_other_reviewers_excluded(self):
        api = FakeSlackApi([slack_page([slack_msg(PR1, ["UOTHER"])])])
        self.assertEqual(self._fetch(api), ([], ""))

    def test_old_message_excluded(self):
        api = FakeSlackApi([slack_page([slack_msg(PR1, ["UME"], age_days=11)])])
        self.assertEqual(self._fetch(api), ([], ""))

    def test_dedupe_keeps_newest(self):
        api = FakeSlackApi([slack_page([
            slack_msg(PR1, ["UME"], age_days=5),
            slack_msg(PR1, ["UME"], age_days=1),
        ])])
        prs, _ = self._fetch(api)
        self.assertEqual(len(prs), 1)
        self.assertEqual(float(prs[0]["slack_ts"]), NOW.timestamp() - 86400)

    def test_closed_pr_dropped(self):
        api = FakeSlackApi([slack_page([slack_msg(PR1, ["UME"])])])
        self.assertEqual(self._fetch(api, gh_runner(state="MERGED")), ([], ""))

    def test_gh_failure_keeps_fallback(self):
        api = FakeSlackApi([slack_page([slack_msg(PR1, ["UME"])])])
        prs, err = self._fetch(api, gh_runner(fail=True))
        self.assertEqual(err, "")
        self.assertIn("#payments_devs", prs[0]["title"])
        self.assertEqual(prs[0]["author"], "")
        self.assertRegex(prs[0]["created"], r"^2026-03-19T12:00:00Z$")

    def test_slack_error_string(self):
        api = FakeSlackApi([{"ok": False, "error": "missing_scope"}])
        self.assertEqual(self._fetch(api), ([], "missing_scope"))

    def test_api_exception_does_not_raise(self):
        api = FakeSlackApi([OSError("boom\nsecond line")])
        prs, err = self._fetch(api)
        self.assertEqual((prs, err), ([], "boom"))

    def test_earlier_channel_items_survive_error(self):
        api = FakeSlackApi([
            slack_page([slack_msg(PR1, ["UME"])]),
            {"ok": False, "error": "ratelimited"},
        ])
        prs, err = self._fetch(api, channels=("a", "b"))
        self.assertEqual(([p["number"] for p in prs], err), ([1], "ratelimited"))


class MergeAndFetchAllTests(unittest.TestCase):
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

    def test_fetch_all_prs_separates_errors(self):
        slack_pr = {**make_pr(9, kind="assigned"), "via": "slack"}
        with mock.patch.object(dash, "fetch_prs", return_value=([], "gh down")), \
                mock.patch.object(dash, "review_channel_config",
                                  return_value=(["c"], "t", "U")), \
                mock.patch.object(dash, "fetch_slack_review_prs",
                                  return_value=([slack_pr], "slack down")) as fs:
            prs, gh_err, slack_err = dash.fetch_all_prs()
        fs.assert_called_once_with(["c"], "t", "U")
        self.assertEqual((gh_err, slack_err), ("gh down", "slack down"))
        self.assertEqual([p["number"] for p in prs["assigned"]], [9])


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
        issue = make_pr(8, kind="assigned")
        self.assertEqual(dash.pr_row_parts(issue, 120)[1], "Issue ")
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


class RowPartsTierTests(unittest.TestCase):
    def test_prefix_by_tier(self):
        for tier, glyph in ((2, "🔥"), (1, "📌"), (0, None)):
            for selected in (False, True):
                row = {**make_pr(1), "tier": tier}
                prefix = dash.pr_row_parts(row, 120, selected=selected)[0]
                self.assertEqual(dash.display_width(prefix), 4)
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
            with mock.patch.dict(os.environ, {"CB_AGENTS_PRS_CACHE": str(path)}):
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
        self.assertEqual(d.tab, dash.TAB_JOBS)
        d._handle_key(ord("["))
        self.assertEqual(d.tab, dash.TAB_PRS)


class PrsKeyTests(unittest.TestCase):
    def setUp(self):
        self.d = make_dash(dash.TAB_PRS)
        self.calls = []
        for name in ("_action_kill", "_action_stop", "_action_pr_review",
                     "_action_pr_open_all_review", "_action_pr_open",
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
        self.assertEqual(
            self.calls,
            ["_action_pr_review", "_action_pr_open_all_review",
             "_action_pr_open", "_action_pr_open"],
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

    def test_quit(self):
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
        self.review = [make_pr(3, repo="mfd-core", title="C")]
        self.d.prs = prs_of(mine=self.mine, review=self.review)
        self.d.rows = dash.build_pr_rows(self.d.prs)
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
        self.assertEqual(self.launched[0][2], f"/cb:review {self.mine[0]['url']}")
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
        self.assertEqual(dash.read_pr_pins(d.jobs_dir), ([self.url], []))
        self.assertEqual(d.rows[0]["name"], "Current / pinned (1)")
        self.assertEqual(self._cursor_id(), self.id)
        self.assertEqual(d.selected, set())
        self.assertIn("Pinned 1", d.flash_msg)
        d._action_pr_pin()
        self.assertEqual(dash.read_pr_pins(d.jobs_dir), ([], []))
        self.assertIn("Unpinned 1", d.flash_msg)
        self.assertEqual(self._cursor_id(), self.id)

    def test_current_toggles(self):
        d = self.d
        d._action_pr_current()
        self.assertEqual(dash.read_pr_pins(d.jobs_dir), ([], [self.url]))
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
        self.assertEqual(d.flash_msg, "Already current")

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
        for t in ("Manage jobs", "Chain accordions", "Job groups"):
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
        self.assertTrue(any("c=current" in t for t in texts))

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
