#!/usr/bin/env python3
"""Unit tests for PR state (CI / review / threads) in sb-agents-dash:
the GraphQL fetch, the Checks column, the Jobs-tab CI glyph and the
`n` fix-job action on the PRs tab.

Never calls the real `gh`, `claude` or `open`.

Run directly:  python3 tests/sb-agents/test_dash_pr_state.py
"""

import importlib.util
import json
import os
import subprocess
import sys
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

_tmp_dir = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_dir.name) / "pr-links.json"),
    "SB_AGENTS_PRS_CACHE": str(Path(_tmp_dir.name) / "prs.json"),
    "SB_AGENTS_REPO_ABBREVS": str(Path(_tmp_dir.name) / "abbrevs.json"),
})
_prefs_patch = mock.patch.object(
    dash, "DASH_PREFS_FILE", Path(_tmp_dir.name) / "prefs.json"
)


def setUpModule():
    _env_patch.start()
    _prefs_patch.start()


def tearDownModule():
    _prefs_patch.stop()
    _env_patch.stop()
    _tmp_dir.cleanup()


def url(repo, n, owner="my-org"):
    return f"https://github.com/{owner}/{repo}/pull/{n}"


def pr_item(repo, n, title="t", created="2026-01-01T00:00:00Z", kind="mine", **kw):
    return {
        "id": url(repo, n), "url": url(repo, n), "repo": f"my-org/{repo}",
        "repo_short": repo, "number": n, "title": title, "author": "al",
        "is_draft": False, "is_issue": False, "created": created,
        "updated": created, "kind": kind, **kw,
    }


def issue_item(n, title="bug"):
    return {
        **pr_item("my-backend", n, title, kind="assigned"),
        "url": f"https://github.com/my-org/my-backend/issues/{n}",
        "id": f"https://github.com/my-org/my-backend/issues/{n}",
        "is_issue": True,
    }


def prs_of(**kw):
    return {k: kw.get(k, []) for k in dash.PR_KINDS}


def gql_node(ci="SUCCESS", review="APPROVED", mergeable="MERGEABLE",
             threads=(), total=None, head="feat/X-1-thing"):
    nodes = [{"isResolved": r} for r in threads]
    return {
        "number": 1, "url": "", "title": "t", "isDraft": False, "state": "OPEN",
        "createdAt": "", "updatedAt": "", "author": {"login": "al"},
        "headRefName": head,
        "reviewDecision": review,
        "mergeable": mergeable,
        "reviewThreads": {
            "totalCount": len(nodes) if total is None else total, "nodes": nodes,
        },
        "commits": {"nodes": [{"commit": {"statusCheckRollup": (
            {"state": ci} if ci else None
        )}}]},
    }


def completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def gql_runner(nodes_by_url):
    """Fake `gh api graphql` runner answering from {url: node}."""
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        query = argv[argv.index("-f") + 1]
        data = {}
        # Reconstruct the alias → url order from the query text.
        for i, (owner, repo, number) in enumerate(
            dash.re.findall(
                r'repository\(owner:"([^"]+)", name:"([^"]+)"\) \{ '
                r"pullRequest\(number: (\d+)\)", query)
        ):
            u = url(repo, int(number), owner)
            node = nodes_by_url.get(u)
            data[f"p{i}"] = {"pullRequest": node} if node else None
        return completed(0, json.dumps({"data": data}))

    run.calls = calls
    return run


class GraphqlQueryTests(unittest.TestCase):
    def test_query_requests_state_fields(self):
        q = dash._graphql_query([url("my-backend", 1)])
        for field in ("headRefName", "reviewDecision", "mergeable",
                      "reviewThreads(first:100)", "isResolved",
                      "statusCheckRollup", "isDraft", "author { login }"):
            self.assertIn(field, q)


class PrStateFieldsTests(unittest.TestCase):
    def test_all_fields(self):
        f = dash.pr_state_fields(gql_node(
            ci="FAILURE", review="CHANGES_REQUESTED", mergeable="CONFLICTING",
            threads=(False, True, False),
        ))
        self.assertEqual(f, {
            "head_ref": "feat/X-1-thing", "review_decision": "CHANGES_REQUESTED",
            "mergeable": "CONFLICTING", "ci": "FAILURE", "unresolved_threads": 2,
        })

    def test_review_states(self):
        for review in ("APPROVED", "CHANGES_REQUESTED", "REVIEW_REQUIRED", None):
            f = dash.pr_state_fields(gql_node(review=review))
            self.assertEqual(f["review_decision"], review)

    def test_ci_states(self):
        for ci in ("SUCCESS", "FAILURE", "PENDING", "ERROR", "EXPECTED", None):
            f = dash.pr_state_fields(gql_node(ci=ci))
            self.assertEqual(f["ci"], ci)

    def test_threads_beyond_first_page_count_as_unresolved(self):
        f = dash.pr_state_fields(gql_node(threads=(False, True), total=5))
        self.assertEqual(f["unresolved_threads"], 4)

    def test_missing_fields(self):
        self.assertEqual(dash.pr_state_fields({}), {
            "head_ref": None, "review_decision": None, "mergeable": None,
            "ci": None, "unresolved_threads": 0,
        })
        self.assertEqual(dash.pr_state_fields(None)["ci"], None)
        no_commits = {**gql_node(), "commits": {"nodes": []}}
        self.assertIsNone(dash.pr_state_fields(no_commits)["ci"])


class AttachPrStatesTests(unittest.TestCase):
    def test_stamps_every_kind_and_skips_issues(self):
        u1, u2 = url("my-backend", 1), url("my-core", 2)
        prs = prs_of(
            mine=[pr_item("my-backend", 1)],
            involves=[pr_item("my-backend", 1, kind="involves"),
                      pr_item("my-core", 2, kind="involves")],
            assigned=[issue_item(9)],
        )
        runner = gql_runner({
            u1: gql_node(ci="SUCCESS", review="APPROVED", threads=(False,)),
            u2: gql_node(ci="PENDING", review="REVIEW_REQUIRED"),
        })
        dash.attach_pr_states(prs, runner=runner)
        self.assertEqual(len(runner.calls), 1)
        self.assertNotIn("issues/9", runner.calls[0][-1])
        for pr in (prs["mine"][0], prs["involves"][0]):
            self.assertEqual(pr["ci"], "SUCCESS")
            self.assertEqual(pr["review_decision"], "APPROVED")
            self.assertEqual(pr["unresolved_threads"], 1)
            self.assertEqual(pr["head_ref"], "feat/X-1-thing")
        self.assertEqual(prs["involves"][1]["ci"], "PENDING")
        self.assertEqual(prs["involves"][1]["mergeable"], "MERGEABLE")
        self.assertNotIn("ci", prs["assigned"][0])

    def test_gh_failure_leaves_dicts_untouched(self):
        prs = prs_of(mine=[pr_item("my-backend", 1)])
        before = json.dumps(prs)
        dash.attach_pr_states(prs, runner=lambda *a, **k: completed(1, "", "boom"))
        self.assertEqual(json.dumps(prs), before)
        dash.attach_pr_states(prs, runner=mock.Mock(side_effect=OSError("no gh")))
        self.assertEqual(json.dumps(prs), before)

    def test_missing_node_leaves_that_pr_untouched(self):
        prs = prs_of(mine=[pr_item("my-backend", 1), pr_item("my-backend", 2)])
        dash.attach_pr_states(prs, runner=gql_runner({url("my-backend", 2): gql_node()}))
        self.assertNotIn("ci", prs["mine"][0])
        self.assertEqual(prs["mine"][1]["ci"], "SUCCESS")

    def test_batches_by_graphql_batch(self):
        prs = prs_of(mine=[pr_item("my-backend", n) for n in range(dash.GRAPHQL_BATCH + 1)])
        runner = gql_runner({})
        dash.attach_pr_states(prs, runner=runner)
        self.assertEqual(len(runner.calls), 2)

    def test_fetch_all_prs_calls_attach_before_cache(self):
        u = url("my-backend", 1)
        with mock.patch.object(dash, "fetch_prs",
                               side_effect=lambda k: ([pr_item("my-backend", 1)] if k == "mine" else [], "")), \
                mock.patch.object(dash, "review_channel_config", return_value=([], "")), \
                mock.patch.object(dash, "_graphql_pr_states",
                                  return_value={u: gql_node(ci="FAILURE")}):
            prs, gh_err, _ = dash.fetch_all_prs()
        self.assertEqual(gh_err, "")
        self.assertEqual(prs["mine"][0]["ci"], "FAILURE")
        path = Path(os.environ["SB_AGENTS_PRS_CACHE"])
        dash.save_prs_cache(prs, path)
        self.assertEqual(dash.load_prs_cache(path)[0]["mine"][0]["ci"], "FAILURE")

    def test_fetch_all_prs_stamps_state_on_slack_assigned(self):
        u = url("my-core", 2674)
        store = dash.fresh_review_store()
        store["requests"][u] = {
            "channel": "team_devs", "ts": "1700000000.000000",
            "permalink": "https://example.slack.com/archives/G/p1",
            "requested_by": "UREQ"}
        store["prs"][u] = {
            "title": "Slack PR", "author": "bob", "is_draft": False,
            "created": "2026-03-18T00:00:00Z", "updated": "2026-03-19T00:00:00Z",
            "state": "OPEN", "checked_at": "2026-03-19T00:00:00Z"}
        with mock.patch.object(dash, "fetch_prs", return_value=([], "")), \
                mock.patch.object(dash, "review_channel_config",
                                  return_value=(["team_devs"], "UME")), \
                mock.patch.object(dash, "slack_token", return_value=("t", "")), \
                mock.patch.object(dash, "sync_slack_requests", return_value=""), \
                mock.patch.object(dash, "refresh_slack_pr_state"), \
                mock.patch.object(dash, "load_review_store", return_value=store), \
                mock.patch.object(dash, "save_review_store"), \
                mock.patch.object(dash, "_graphql_pr_states",
                                  return_value={u: gql_node(ci="FAILURE",
                                                            review="REVIEW_REQUIRED")}):
            prs, gh_err, slack_err = dash.fetch_all_prs()
        self.assertEqual((gh_err, slack_err), ("", ""))
        self.assertEqual(len(prs["assigned"]), 1)
        pr = prs["assigned"][0]
        self.assertEqual(pr["via"], "slack")
        self.assertEqual(pr["ci"], "FAILURE")
        self.assertEqual(pr["review_decision"], "REVIEW_REQUIRED")
        self.assertEqual(dash.pr_checks_text(pr), "✗ R    ")

    def test_pr_states_by_url(self):
        prs = prs_of(
            mine=[pr_item("my-backend", 1, ci="SUCCESS")],
            involves=[pr_item("my-backend", 1, kind="involves"), pr_item("my-backend", 2)],
        )
        by_url = dash.pr_states_by_url(prs)
        self.assertEqual(set(by_url), {url("my-backend", 1), url("my-backend", 2)})
        self.assertEqual(by_url[url("my-backend", 1)]["ci"], "SUCCESS")
        self.assertEqual(dash.pr_states_by_url({}), {})
        self.assertEqual(dash.pr_states_by_url(None), {})


class ChecksTextTests(unittest.TestCase):
    def check(self, expected, **state):
        text = dash.pr_checks_text(pr_item("my-backend", 1, **state))
        self.assertEqual(text, expected)
        self.assertEqual(dash.display_width(text), dash.PR_CHECKS_CELLS)

    def test_combinations(self):
        self.check("✓ A  2⚑", ci="SUCCESS", review_decision="APPROVED",
                   unresolved_threads=2)
        self.check("✗ R! 1⚑", ci="FAILURE", review_decision="REVIEW_REQUIRED",
                   mergeable="CONFLICTING", unresolved_threads=1)
        self.check("✗ C    ", ci="ERROR", review_decision="CHANGES_REQUESTED")
        self.check("● ·    ", ci="PENDING")
        self.check("● A    ", ci="EXPECTED", review_decision="APPROVED",
                   mergeable="MERGEABLE")
        self.check("· ·    ")
        self.check("· ·!   ", mergeable="CONFLICTING")
        self.check("✓ A 12⚑", ci="SUCCESS", review_decision="APPROVED",
                   unresolved_threads=12)
        self.check("✓ A 99⚑", ci="SUCCESS", review_decision="APPROVED",
                   unresolved_threads=250)

    def test_issue_is_blank(self):
        text = dash.pr_checks_text({**issue_item(3), "ci": "FAILURE"})
        self.assertEqual(text, " " * 7)

    def test_tone(self):
        tone = lambda **s: dash.pr_checks_tone(pr_item("my-backend", 1, **s))  # noqa: E731
        self.assertEqual(tone(ci="SUCCESS", review_decision="APPROVED"), "ok")
        self.assertEqual(tone(ci="FAILURE", review_decision="APPROVED"), "bad")
        self.assertEqual(tone(ci="ERROR"), "bad")
        self.assertEqual(tone(ci="SUCCESS", review_decision="CHANGES_REQUESTED"), "bad")
        self.assertEqual(tone(ci="SUCCESS", review_decision="APPROVED",
                              mergeable="CONFLICTING"), "bad")
        self.assertEqual(tone(ci="PENDING"), "pending")
        self.assertEqual(tone(ci="EXPECTED", review_decision="APPROVED"), "pending")
        self.assertEqual(tone(), "none")
        self.assertEqual(tone(ci="SUCCESS", review_decision="REVIEW_REQUIRED"), "mixed")
        self.assertEqual(dash.pr_checks_tone({**issue_item(3), "ci": "FAILURE"}), "none")


class PrRowPartsTests(unittest.TestCase):
    def test_checks_part_sits_between_state_and_repo(self):
        row = {**pr_item("my-backend", 1, ci="SUCCESS", review_decision="APPROVED",
                         unresolved_threads=2), "kind": dash.ROW_PR}
        parts = dash.pr_row_parts(row, 120)
        self.assertEqual(len(parts), 8)
        self.assertEqual(parts[1], "Ready ")
        self.assertEqual(parts[2], "✓ A  2⚑ ")
        self.assertTrue(parts[3].startswith("my-backend "))

    def test_old_cache_dict_renders_unknown(self):
        row = {**pr_item("my-backend", 1), "kind": dash.ROW_PR}
        parts = dash.pr_row_parts(row, 120)
        self.assertEqual(parts[2], "· ·     ")
        plain = dash.format_pr_row_plain(row)
        self.assertIn("Ready · ·     my-backend", plain)
        self.assertTrue(plain.rstrip().endswith("t"))

    def test_plain_includes_checks(self):
        row = {**pr_item("my-core", 7, title="Seven", ci="FAILURE",
                         review_decision="REVIEW_REQUIRED",
                         mergeable="CONFLICTING", unresolved_threads=1),
               "kind": dash.ROW_PR}
        plain = dash.format_pr_row_plain(row)
        self.assertIn("Ready ✗ R! 1⚑ my-core", plain)
        self.assertTrue(plain.endswith("Seven"))

    def test_issue_row_blank_checks(self):
        row = {**issue_item(3), "kind": dash.ROW_PR}
        parts = dash.pr_row_parts(row, 120)
        self.assertEqual(parts[1], "Issue ")
        self.assertEqual(parts[2], " " * 8)

    def test_header_aligns_with_row_columns(self):
        row = {**pr_item("my-backend", 1), "kind": dash.ROW_PR}
        parts = dash.pr_row_parts(row, 120)
        offsets, x = [], 0
        for p in parts:
            offsets.append(x)
            x += dash.display_width(p)
        h = dash.PR_COLUMN_HEADER
        self.assertEqual(h.index("State"), offsets[1])
        self.assertEqual(h.index("Checks"), offsets[2])
        self.assertEqual(h.index("Repo"), offsets[3])
        self.assertEqual(h.index("#"), offsets[4])
        self.assertEqual(h.index("Author"), offsets[6])
        self.assertEqual(h.index("Title"), offsets[7])

    def test_title_width_accounts_for_checks(self):
        row = {**pr_item("my-backend", 1, title="x" * 200), "kind": dash.ROW_PR}
        parts = dash.pr_row_parts(row, 100)
        self.assertEqual(sum(dash.display_width(p) for p in parts), 100)


class JobPrRowTests(unittest.TestCase):
    ABBR = {"my-frontend": "MF"}

    def test_row_label_title_and_checks(self):
        u = url("my-frontend", 234)
        pr = {"title": "Fix it", "ci": "SUCCESS", "review_decision": "APPROVED",
              "mergeable": "MERGEABLE", "unresolved_threads": 0}
        parent = {"id": "j1", "pr_sources": {u: "transcript"}}
        row = dash.job_pr_row(parent, u, "Fix it", pr, self.ABBR)
        self.assertEqual(row["name"], "MF#234✓~")
        self.assertEqual(row["checks"], dash.pr_checks_text(pr))
        _prefix, label, title = dash.job_pr_row_parts(row, 120)
        self.assertIn("MF#234✓~", label)
        self.assertIn("Fix it", title)
        self.assertTrue(title.rstrip().endswith(dash.pr_checks_text(pr).rstrip()))

    def test_unknown_state_has_no_checks(self):
        u = url("my-frontend", 7)
        row = dash.job_pr_row({"id": "j1"}, u, "", None, self.ABBR)
        self.assertEqual((row["name"], row["checks"]), ("MF#7", ""))

    def test_attach_threads_pr_by_url(self):
        u = url("my-frontend", 234)
        parent = {"kind": dash.ROW_JOB, "id": "j1", "prs": [u]}
        rows = dash.attach_job_pr_rows(
            [parent], {"j1"}, None, {u: {"title": "T", "ci": "FAILURE"}},
            self.ABBR,
        )
        self.assertEqual(rows[1]["name"], "MF#234✗")
        self.assertEqual(rows[1]["title"], "T")

    def test_group_label_has_ci_glyph(self):
        u = url("my-frontend", 234)
        self.assertEqual(
            dash.pr_group_label(u, self.ABBR, {u: {"title": "T", "ci": "SUCCESS"}}),
            "MF#234✓  T",
        )


class JobLabelTests(unittest.TestCase):
    ABBR = {"my-frontend": "MF"}

    def test_short_label_with_state(self):
        u = url("my-frontend", 234)
        self.assertEqual(dash.pr_short_label(u, self.ABBR), "MF#234")
        self.assertEqual(
            dash.pr_short_label(u, self.ABBR, "transcript", {"ci": "SUCCESS"}),
            "MF#234✓~")
        self.assertEqual(
            dash.pr_short_label(u, self.ABBR, None, {"ci": "FAILURE"}), "MF#234✗")
        self.assertEqual(
            dash.pr_short_label(u, self.ABBR, "jira", {"ci": "PENDING"}), "MF#234●?")
        self.assertEqual(
            dash.pr_short_label(u, self.ABBR, "transcript", {}), "MF#234~")
        self.assertEqual(
            dash.pr_short_label(u, self.ABBR, "transcript", None), "MF#234~")

    def test_format_job_prs_with_pr_by_url(self):
        u1, u2, u3 = url("my-frontend", 234), url("my-frontend", 9), url("my-frontend", 10)
        by_url = {u1: {"ci": "SUCCESS"}, u3: {"ci": "FAILURE"}}
        self.assertEqual(
            dash.format_job_prs([u1, u2, u3], self.ABBR, {u1: "transcript"},
                                pr_by_url=by_url),
            "MF#234✓~, MF#9, MF#10✗")
        self.assertEqual(
            dash.format_job_prs([u1, u2], self.ABBR, {u1: "transcript"}),
            "MF#234~, MF#9")

    def test_enrich_job_threads_pr_by_url(self):
        u = url("my-frontend", 234)
        job = {"_id": "j1", "name": "x", "state": "done", "createdAt": "", "updatedAt": ""}
        e = dash.enrich_job(job, {}, set(), pr_links={"j1": [u]}, pr_abbrevs=self.ABBR,
                            pr_by_url={u: {"ci": "SUCCESS"}})
        self.assertEqual(e["prs_text"], "MF#234✓")
        e = dash.enrich_job(job, {}, set(), pr_links={"j1": [u]}, pr_abbrevs=self.ABBR)
        self.assertEqual(e["prs_text"], "MF#234")
        rows = dash.prepare_rows([job], {}, set(), pr_links={"j1": [u]},
                                 pr_abbrevs=self.ABBR, pr_by_url={u: {"ci": "PENDING"}})
        self.assertEqual([r["prs_text"] for r in rows if r["kind"] == dash.ROW_JOB],
                         ["MF#234●"])


class FixHelperTests(unittest.TestCase):
    def test_fix_skill_name(self):
        self.assertEqual(dash.fix_skill_name(["foo", "fix-pr-checks"]), "fix-pr-checks")
        self.assertEqual(dash.fix_skill_name(["acme:address-review"]), "fix-pr-checks")
        self.assertEqual(dash.fix_skill_name([]), "fix-pr-checks")

    def test_fix_job_name_and_prompt(self):
        pr = pr_item("my-backend", 12079, title="x" * 100)
        name = dash.fix_job_name(pr)
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.startswith("Fix my-backend#12079: "))
        self.assertEqual(dash.fix_job_prompt("fix-pr-checks", pr),
                         f"/fix-pr-checks {url('my-backend', 12079)}")

    def test_fix_job_category(self):
        self.assertEqual(dash.fix_job_category(["AIW", "FIX"]), "FIX")
        self.assertEqual(dash.fix_job_category(["AIW"]), "")
        self.assertEqual(dash.fix_job_category([]), "")
        self.assertEqual(dash.fix_job_category(None), "")


class LoopFixHelperTests(unittest.TestCase):
    def test_backend(self):
        self.assertEqual(dash.loop_fix_backend([]), "devin")
        self.assertEqual(dash.loop_fix_backend(["fix-pr-checks"]), "devin")
        self.assertEqual(dash.loop_fix_backend(["fix-pr-loop"]), "claude")

    def test_name_and_prompt(self):
        pr = pr_item("my-backend", 12079, title="x" * 100)
        name = dash.loop_fix_job_name(pr)
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.startswith("Fix-loop my-backend#12079: "))
        self.assertEqual(dash.loop_fix_job_prompt(pr), f"/fix-pr-loop {url('my-backend', 12079)}")


def job(jid, name="job", **kw):
    return {
        "_id": jid, "name": name, "state": "done", "backend": "claude",
        "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z",
        "sessionId": jid, "cwd": "/tmp", **kw,
    }


def make_dash(tab=dash.TAB_PRS):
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
    d.prs = prs_of(mine=[pr_item("my-backend", 1, "one"), pr_item("my-backend", 2, "two")],
                   assigned=[issue_item(9)])
    d.pr_pinned = []
    d.pr_current = []
    d.pin_set = set()
    d.current_set = set()
    d.mem_map = {}
    d.jobs_dir = Path(tempfile.mkdtemp())
    d.sidecar_path = d.jobs_dir / "meta.json"
    d.sidecar = {}
    d.jobs = [job("jobaaaa1", "alpha")]
    d.zombie_mode = False
    d.flash_msg = ""
    d._prs_thread = None
    d.pr_link_scan = {}
    d.expanded_prs = set()
    d.groups = []
    d.expanded_chains = set()
    d.expanded_groups = set()
    d.sort_idx = 0
    d.group_idx = 0
    d.hidden_columns = set()
    d._recompute_pr_links()
    d._rebuild_rows()
    return d


def row_index(d, kind, **match):
    return next(
        i for i, r in enumerate(d.rows)
        if r["kind"] == kind and all(r.get(k) == v for k, v in match.items())
    )


class FixActionTests(unittest.TestCase):
    P1 = url("my-backend", 1)
    P2 = url("my-backend", 2)

    def setUp(self):
        self.d = make_dash()
        self.launched = []
        self.edited = []
        d = self.d
        d._skills = lambda: ["fix-pr-checks"]
        d._launch_job = lambda *a, **k: self.launched.append((a, k))
        d._edit_and_launch = lambda *a, **k: self.edited.append((a, k))
        patcher = mock.patch.object(dash._helper, "load_categories",
                                    return_value=["AIW", "FIX"])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_n_key_dispatches(self):
        d = self.d
        d._action_pr_fix = mock.Mock()
        d._handle_prs_key(ord("n"))
        d._action_pr_fix.assert_called_once_with()

    def test_single_target_opens_editor_prefilled(self):
        d = self.d
        d.cursor = row_index(d, dash.ROW_PR, url=self.P1)
        d._action_pr_fix()
        self.assertEqual(self.launched, [])
        (label,), kw = self.edited[0]
        self.assertEqual(label, "Fix my-backend#1 — prompt")
        self.assertEqual(kw["initial"], f"[FIX] /fix-pr-checks {self.P1}")
        self.assertEqual(kw["name"], "Fix my-backend#1: one")
        self.assertEqual(kw["link_pr_url"], self.P1)

    def test_single_target_without_fix_category(self):
        d = self.d
        d._skills = lambda: []
        with mock.patch.object(dash._helper, "load_categories", return_value=["AIW"]):
            d.cursor = row_index(d, dash.ROW_PR, url=self.P2)
            d._action_pr_fix()
        _, kw = self.edited[0]
        self.assertEqual(kw["initial"], f"/fix-pr-checks {self.P2}")
        self.assertEqual(kw["name"], "Fix my-backend#2: two")

    def test_single_target_flash_after_launch(self):
        d = self.d

        def fake_edit(*a, **k):
            d.flash_msg = "Launched: [FIX] Fix my-backend#1: one"

        d._edit_and_launch = fake_edit
        d.cursor = row_index(d, dash.ROW_PR, url=self.P1)
        d._action_pr_fix()
        self.assertEqual(d.flash_msg, "Launched fix job for my-backend#1")
        d._edit_and_launch = lambda *a, **k: None  # cancelled in the editor
        d.flash_msg = ""
        d._action_pr_fix()
        self.assertEqual(d.flash_msg, "")

    def test_several_targets_confirm_then_launch(self):
        d = self.d
        d._confirm = mock.Mock(return_value=True)
        d.selected = {self.P1, self.P2}
        d._action_pr_fix()
        self.assertEqual(self.edited, [])
        self.assertEqual(len(self.launched), 2)
        for (cat, name, prompt), kw in self.launched:
            self.assertEqual(cat, "FIX")
            self.assertTrue(name.startswith("Fix my-backend#"))
            self.assertTrue(prompt.startswith("/fix-pr-checks https://"))
            self.assertEqual(
                kw, {"link_pr_url": prompt.split()[-1], "open_after": False}
            )
        self.assertIn("/fix-pr-checks", d._confirm.call_args.args[0])
        self.assertEqual(d.selected, set())
        self.assertIn("Launched 2 fix job(s)", d.flash_msg)

    def test_several_targets_declined(self):
        d = self.d
        d._confirm = lambda *a, **k: False
        d.selected = {self.P1, self.P2}
        d._action_pr_fix()
        self.assertEqual(self.launched, [])

    def test_stops_on_launch_failure(self):
        d = self.d
        d._confirm = lambda *a, **k: True
        d.selected = {self.P1, self.P2}

        def failing(*a, **k):
            self.launched.append((a, k))
            d.flash_msg = "Launch failed: boom"

        d._launch_job = failing
        d._action_pr_fix()
        self.assertEqual(len(self.launched), 1)
        self.assertTrue(d.flash_msg.startswith("Launch failed"))

    def test_issue_rows_are_skipped(self):
        d = self.d
        d._confirm = mock.Mock(return_value=True)
        d.cursor = row_index(d, dash.ROW_PR, is_issue=True)
        d._action_pr_fix()
        self.assertEqual((self.edited, self.launched), ([], []))
        self.assertIn("Issues have no checks", d.flash_msg)
        d.selected = {d.rows[d.cursor]["id"], self.P1}
        d._action_pr_fix()
        self.assertEqual(len(self.edited), 1)
        self.assertEqual(self.edited[0][1]["link_pr_url"], self.P1)

    def test_no_target(self):
        d = self.d
        d.cursor = 0  # section header
        d._action_pr_fix()
        self.assertEqual(d.flash_msg, "Select a PR first")

    def test_job_row_targets_parent_pr(self):
        d = self.d
        d.sidecar["jobaaaa1"] = {"prLinks": [self.P2]}
        d.expanded_prs = {self.P2}
        d._recompute_pr_links()
        d._rebuild_rows()
        d.cursor = row_index(d, dash.ROW_PR_JOB)
        d._action_pr_fix()
        self.assertEqual(self.edited[0][1]["link_pr_url"], self.P2)


class LoopFixActionTests(unittest.TestCase):
    P1 = url("my-backend", 1)
    P2 = url("my-backend", 2)

    def setUp(self):
        self.d = make_dash()
        self.launched = []
        self.devin = []
        self.edited = []
        d = self.d
        d._skills = lambda: []
        d._launch_job = lambda *a, **k: self.launched.append((a, k))
        d._launch_devin = lambda *a, **k: self.devin.append((a, k))
        d._edit_and_launch = lambda *a, **k: self.edited.append((a, k))
        for p in (
            mock.patch.object(dash._helper, "load_categories", return_value=["AIW", "FIX"]),
            mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_u_key_dispatches_on_prs_tab(self):
        d = self.d
        d._action_pr_fix_loop = mock.Mock()
        d._handle_prs_key(ord("U"))
        d._action_pr_fix_loop.assert_called_once_with()

    def test_single_target_devin(self):
        d = self.d
        d.cursor = row_index(d, dash.ROW_PR, url=self.P1)
        d._action_pr_fix_loop()
        (label,), kw = self.edited[0]
        self.assertEqual(label, "Fix my-backend#1 until clean — prompt")
        self.assertEqual(kw["backend"], "devin")
        self.assertEqual(kw["initial"], f"[FIX] /fix-pr-loop {self.P1}")
        self.assertEqual(kw["name"], "Fix-loop my-backend#1: one")
        self.assertEqual(kw["link_pr_url"], self.P1)

    def test_single_target_claude_when_skill_on_path(self):
        d = self.d
        d._skills = lambda: ["fix-pr-loop"]
        d.cursor = row_index(d, dash.ROW_PR, url=self.P1)
        d._action_pr_fix_loop()
        self.assertEqual(self.edited[0][1]["backend"], "claude")

    def test_single_target_flash_after_launch(self):
        d = self.d

        def fake_edit(*a, **k):
            d.flash_msg = "Launched: x"

        d._edit_and_launch = fake_edit
        d.cursor = row_index(d, dash.ROW_PR, url=self.P1)
        d._action_pr_fix_loop()
        self.assertEqual(d.flash_msg, "Launched fix-loop job for my-backend#1")

    def test_devin_cli_missing(self):
        d = self.d
        d.cursor = row_index(d, dash.ROW_PR, url=self.P1)
        with mock.patch.object(dash.shutil, "which", return_value=None):
            d._action_pr_fix_loop()
        self.assertIn("devin CLI not found", d.flash_msg)
        self.assertEqual((self.edited, self.launched, self.devin), ([], [], []))

    def test_several_targets_devin(self):
        d = self.d
        d._confirm = mock.Mock(return_value=True)
        d.selected = {self.P1, self.P2}
        d._action_pr_fix_loop()
        self.assertEqual(self.launched, [])
        self.assertEqual(self.edited, [])
        self.assertEqual(len(self.devin), 2)
        for (cat, prompt), kw in self.devin:
            self.assertEqual(cat, "FIX")
            self.assertTrue(prompt.startswith("/fix-pr-loop https://"))
        self.assertIn("/fix-pr-loop", d._confirm.call_args.args[0])
        self.assertEqual(d.selected, set())
        self.assertIn("Launched 2 fix-loop job(s)", d.flash_msg)

    def test_several_targets_claude(self):
        d = self.d
        d._skills = lambda: ["fix-pr-loop"]
        d._confirm = mock.Mock(return_value=True)
        d.selected = {self.P1, self.P2}
        d._action_pr_fix_loop()
        self.assertEqual(self.devin, [])
        self.assertEqual(len(self.launched), 2)
        for (cat, name, prompt), kw in self.launched:
            self.assertEqual(cat, "FIX")
            self.assertTrue(name.startswith("Fix-loop my-backend#"))
            self.assertEqual(kw, {"link_pr_url": prompt.split()[-1], "open_after": False})

    def test_devin_variant_forces_devin_backend(self):
        d = self.d
        d._skills = lambda: ["fix-pr-loop"]
        d.cursor = row_index(d, dash.ROW_PR, url=self.P1)
        d._action_pr_fix_loop(devin=True)
        self.assertEqual(self.edited[0][1]["backend"], "devin")

    def test_buttons_end_with_loop(self):
        self.assertEqual(dash.JOB_PR_BUTTONS[-1], ("U loop", "_action_pr_fix_loop"))

    def test_stops_on_devin_launch_failure(self):
        d = self.d
        d._confirm = lambda *a, **k: True
        d.selected = {self.P1, self.P2}

        def failing(*a, **k):
            self.devin.append((a, k))
            d.flash_msg = "Devin launch failed: boom"

        d._launch_devin = failing
        d._action_pr_fix_loop()
        self.assertEqual(len(self.devin), 1)
        self.assertTrue(d.flash_msg.startswith("Devin launch failed"))

    def test_issue_rows_skipped_and_no_target(self):
        d = self.d
        d.cursor = row_index(d, dash.ROW_PR, is_issue=True)
        d._action_pr_fix_loop()
        self.assertIn("Issues have no checks", d.flash_msg)
        d.cursor = 0
        d._action_pr_fix_loop()
        self.assertEqual(d.flash_msg, "Select a PR first")
        self.assertEqual((self.edited, self.launched, self.devin), ([], [], []))


class LaunchLinkTests(unittest.TestCase):
    """_launch_job(link_pr_url=) writes a manual prLinks entry for the new job."""

    def test_sidecar_gets_category_and_link(self):
        d = make_dash()
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._rebuild_rows = mock.Mock()
        d.draw = mock.Mock()
        d._find_new_job = lambda before, name: "newjob01"
        with mock.patch.object(dash.subprocess, "run", return_value=completed(0)), \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            d._launch_job("FIX", "Fix my-backend#1: one", "/fix-pr-checks x",
                          link_pr_url=url("my-backend", 1))
        on_disk = json.loads(d.sidecar_path.read_text())
        meta = on_disk["newjob01"]
        self.assertEqual(meta["category"], "FIX")
        self.assertEqual(meta["prLinks"], [url("my-backend", 1)])
        self.assertIn("opened_at", meta)
        self.assertEqual(d.sidecar["newjob01"]["prLinks"], [url("my-backend", 1)])
        d.reload.assert_called_once()

    def test_link_without_category(self):
        d = make_dash()
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._rebuild_rows = mock.Mock()
        d.draw = mock.Mock()
        d._find_new_job = lambda before, name: "newjob02"
        with mock.patch.object(dash.subprocess, "run", return_value=completed(0)), \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            d._launch_job("", "Fix my-backend#1: one", "/x", link_pr_url=url("my-backend", 1))
        on_disk = json.loads(d.sidecar_path.read_text())
        meta = on_disk["newjob02"]
        self.assertEqual(meta["prLinks"], [url("my-backend", 1)])
        self.assertIn("opened_at", meta)

    def test_starting_frame_uses_editor_backdrop(self):
        d = make_dash()
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._rebuild_rows = mock.Mock()
        d._drop_job = mock.Mock()
        d.draw = mock.Mock()
        d._find_new_job = lambda before, name: None
        d._editor_backdrop = mock.Mock()
        with mock.patch.object(dash.subprocess, "run", return_value=completed(0)), \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            d._launch_job("", "Fix", "/x")
        d._editor_backdrop.assert_called_once_with(flush=True)
        d.draw.assert_not_called()

    def test_link_lands_in_pr_links_after_reload(self):
        d = make_dash()
        d._select_by_id = mock.Mock()
        d._find_new_job = lambda before, name: "jobaaaa1"
        d.draw = mock.Mock()
        with mock.patch.object(dash.subprocess, "run", return_value=completed(0)), \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])), \
                mock.patch.object(dash._helper, "read_jobs", return_value=list(d.jobs)), \
                mock.patch.object(dash._helper, "read_pins", return_value=[]), \
                mock.patch.object(dash._helper, "read_groups", return_value=[]), \
                mock.patch.object(dash, "list_devin_sessions", return_value=[]), \
                mock.patch.object(dash._helper, "devin_session_signals",
                                  return_value=(set(), set())), \
                mock.patch.object(d, "_start_mem_map"), \
                mock.patch.object(d, "_start_pr_link_scan"), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            d._launch_job("FIX", "Fix", "/x", link_pr_url=url("my-backend", 1))
        self.assertEqual(d.pr_links_by_job, {"jobaaaa1": [url("my-backend", 1)]})
        self.assertEqual(d.pr_link_sources["jobaaaa1"][url("my-backend", 1)], "manual")
        self.assertEqual(d.pr_links_by_pr, {url("my-backend", 1): ["jobaaaa1"]})


class EditAndLaunchTests(unittest.TestCase):
    def test_name_and_link_pass_through(self):
        d = make_dash()
        d._group_id_at_cursor = lambda: None
        d._edit_text = lambda *a, **k: "[FIX] /fix-pr-checks u"
        d._launch_job = mock.Mock()
        with mock.patch.object(dash, "record_prompt_history"):
            d._edit_and_launch("L", initial="[FIX] /fix-pr-checks u",
                               name="Fix my-backend#1: one", link_pr_url=url("my-backend", 1))
        d._launch_job.assert_called_once_with(
            "FIX", "Fix my-backend#1: one", "/fix-pr-checks u", group_id=None,
            link_pr_url=url("my-backend", 1), link_jira_key=None, model="", effort="", mode="")

    def test_name_defaults_to_prompt_without_override(self):
        d = make_dash()
        d._group_id_at_cursor = lambda: None
        d._edit_text = lambda *a, **k: "Do the thing"
        d._launch_job = mock.Mock()
        with mock.patch.object(dash, "record_prompt_history"):
            d._edit_and_launch("L")
        d._launch_job.assert_called_once_with(
            "", "Do the thing", "Do the thing", group_id=None, link_pr_url=None,
            link_jira_key=None, model="", effort="", mode="")


class SlackFromAccordionTests(unittest.TestCase):
    def test_s_on_job_row_opens_parent_thread(self):
        d = make_dash()
        link = "https://example.slack.com/archives/G/p1"
        d.prs["mine"][1]["slack_permalink"] = link
        d.sidecar["jobaaaa1"] = {"prLinks": [url("my-backend", 2)]}
        d.expanded_prs = {url("my-backend", 2)}
        d._recompute_pr_links()
        d._rebuild_rows()
        d.cursor = row_index(d, dash.ROW_PR_JOB)
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._handle_prs_key(ord("s"))
        opener.assert_called_once_with([link])
        self.assertTrue(d.flash_msg.startswith("Opened 1 Slack thread"))

    def test_s_on_job_row_without_thread(self):
        d = make_dash()
        d.sidecar["jobaaaa1"] = {"prLinks": [url("my-backend", 2)]}
        d.expanded_prs = {url("my-backend", 2)}
        d._recompute_pr_links()
        d._rebuild_rows()
        d.cursor = row_index(d, dash.ROW_PR_JOB)
        with mock.patch.object(dash, "open_urls") as opener:
            d._handle_prs_key(ord("s"))
        opener.assert_not_called()
        self.assertEqual(d.flash_msg, "No Slack thread known for this PR")


class DashboardStateTests(unittest.TestCase):
    def test_pr_by_url_follows_prs(self):
        d = make_dash()
        self.assertEqual(set(d.pr_by_url), {url("my-backend", 1), url("my-backend", 2),
                                            issue_item(9)["url"]})
        d.prs = prs_of(mine=[pr_item("my-backend", 5, ci="SUCCESS")])
        d._recompute_pr_links()
        self.assertEqual(list(d.pr_by_url), [url("my-backend", 5)])

    def test_poll_rebuilds_jobs_tab_when_only_state_changed(self):
        d = make_dash(dash.TAB_JOBS)
        d._prs_result = (prs_of(mine=[pr_item("my-backend", 1, "one", ci="FAILURE"),
                                      pr_item("my-backend", 2, "two")],
                                assigned=[issue_item(9)]), "", "")
        d._prune_pr_pins = lambda: None
        d._prs_announce = False
        d._rebuild_keeping_cursor = mock.Mock()
        self.assertTrue(d._poll_prs_fetch())
        d._rebuild_keeping_cursor.assert_called_once()
        self.assertEqual(d.pr_by_url[url("my-backend", 1)]["ci"], "FAILURE")

    def test_draw_prs_tab_colours_checks(self):
        d = make_dash()
        d.total_jobs = 0
        d.prs_fetched_at = None
        d.prs_error = ""
        d.prs_slack_error = ""
        d.prs_data_at = ""
        d._prs_fetch_in_flight = lambda: False
        d.prs["mine"][0].update(ci="FAILURE", review_decision="REVIEW_REQUIRED")
        d.prs["mine"][1].update(ci="SUCCESS", review_decision="APPROVED")
        d._rebuild_rows()
        d.cursor = row_index(d, dash.ROW_PR, url=url("my-backend", 1))
        with mock.patch.object(dash.curses, "color_pair", side_effect=lambda n: n * 256), \
                mock.patch.object(dash, "_get_system_ram", return_value=""), \
                mock.patch.object(dash, "_get_effort", return_value=[]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]):
            d.draw()
        calls = [(c.args[2], c.args[4]) for c in d.scr.addnstr.call_args_list
                 if len(c.args) > 4]
        bad = [a for t, a in calls if t == "✗ R     "]
        ok = [a for t, a in calls if t == "✓ A     "]
        self.assertTrue(bad and all(a & (dash.C_RED * 256) for a in bad))
        self.assertTrue(ok and all(a & (dash.C_GREEN * 256) for a in ok))
        self.assertTrue(any("Checks" in t for t, _ in calls))
        self.assertTrue(any("n=fix" in t for t, _ in calls))

    def test_help_mentions_fix_and_checks(self):
        d = make_dash()
        lines = [desc for _, rows in d._help_sections() for _, desc in rows]
        self.assertTrue(any("/fix-pr-checks" in l for l in lines))
        self.assertTrue(any("Checks column" in l for l in lines))


class RenderCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.jobs = self.dir / "jobs"
        (self.jobs / "jobaaaa1").mkdir(parents=True)
        (self.jobs / "jobaaaa1" / "state.json").write_text(json.dumps({
            "state": "done", "name": "Fix the thing",
            "intent": f"please look at {url('my-frontend', 234)}",
            "createdAt": "2026-06-15T10:00:00.000Z",
            "updatedAt": "2026-06-15T10:05:00.000Z",
            "sessionId": "s", "cwd": str(self.dir),
        }))
        self.env = dict(
            os.environ,
            SB_AGENTS_JOBS_DIR=str(self.jobs),
            SB_AGENTS_SIDECAR=str(self.dir / "meta.json"),
            SB_AGENTS_PR_LINKS_CACHE=str(self.dir / "links.json"),
            SB_AGENTS_PRS_CACHE=str(self.dir / "prs.json"),
            SB_AGENTS_DEVIN_BIN="sb-agents-test-no-devin",
        )
        prs = prs_of(mine=[
            pr_item("my-frontend", 234, "frontend thing", ci="SUCCESS",
                    review_decision="APPROVED", mergeable="MERGEABLE",
                    unresolved_threads=2, head_ref="feat/F-1"),
            pr_item("my-frontend", 235, "old cache row"),
        ])
        dash.save_prs_cache(prs, Path(self.env["SB_AGENTS_PRS_CACHE"]))

    def render(self, *args):
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"), *args],
            env=self.env, capture_output=True, text=True, check=True,
        )
        return out.stdout

    def test_prs_render_shows_checks_column(self):
        out = self.render("--render", "--tab", "prs", "--prs-from-cache")
        self.assertIn("Ready ✓ A  2⚑ my-frontend", out)
        self.assertIn("Ready · ·     my-frontend", out)
        rows = json.loads(self.render(
            "--render-json", "--tab", "prs", "--prs-from-cache"))
        pr = next(r for r in rows if r.get("number") == 234)
        self.assertEqual((pr["ci"], pr["head_ref"]), ("SUCCESS", "feat/F-1"))

    def test_jobs_render_shows_ci_glyph(self):
        out = self.render("--render", "--expand-job-prs")
        self.assertIn("MF#234✓", out)


if __name__ == "__main__":
    unittest.main()
