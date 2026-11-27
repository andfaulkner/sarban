#!/usr/bin/env python3
"""Unit tests for the PR diff & review-threads modal (PRs / Jobs tabs).

gh is never contacted: fetch / post / resolve helpers are patched or given a
fake runner.

Run directly:  python3 tests/sb-agents/test_dash_pr_diff.py
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_prs as base  # noqa: E402

dash = base.dash

ENTER = 13
URL = "https://github.com/my-org/my-backend/pull/5"
NOW = 1_800_000_000.0

SAMPLE_DIFF = """\
diff --git a/a.py b/a.py
index 111..222 100644
--- a/a.py
+++ b/a.py
@@ -1,3 +1,4 @@ def f
 one
-two
+TWO
+two-b
 three
@@ -10,2 +11,2 @@
 ten
-old
+new
\\ No newline at end of file
diff --git a/old.txt b/new.txt
similarity index 90%
rename from old.txt
rename to new.txt
diff --git a/img.png b/img.png
Binary files a/img.png and b/img.png differ
"""


def setUpModule():
    base.setUpModule()


def tearDownModule():
    base.tearDownModule()


def completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def comment(cid=1, author="bob", body="Looks off", created="2026-01-01T00:00:00Z"):
    return dash.ReviewComment(cid, author, body, created, f"https://x/c{cid}")


def thread(tid="T1", path="a.py", line=2, side="RIGHT", resolved=False,
           outdated=False, comments=None):
    return dash.ReviewThread(
        tid, path, line, side, resolved, outdated,
        tuple(comments if comments is not None else [comment()]),
    )


def review_data(threads, **kw):
    return dash.PrReviewData(
        "Fix thing", "alice", "OPEN", False, "feat/x", "main", "body", 10, 2, 3,
        tuple(threads), **kw,
    )


def sample_threads():
    return [
        thread("T1", "a.py", 2, "RIGHT", comments=[comment(1), comment(2, "carol", "ok")]),
        thread("T2", "new.txt", 99, "RIGHT", resolved=True),
        thread("T3", "gone.py", 4, "RIGHT", outdated=True),
    ]


def pr_row(number=5, **kw):
    row = base.make_pr(number, **kw)
    row["kind"] = dash.ROW_PR
    return row


class ParseDiffTests(unittest.TestCase):
    def setUp(self):
        self.lines = dash.parse_unified_diff(SAMPLE_DIFF)

    def kinds(self):
        return [dl.kind for dl in self.lines]

    def test_files_and_paths(self):
        files = [(dl.text, dl.path) for dl in self.lines if dl.kind == "file"]
        self.assertEqual(
            files,
            [("a.py", "a.py"), ("old.txt → new.txt", "new.txt"), ("img.png", "img.png")],
        )

    def test_numbering_across_hunks(self):
        body = [(dl.kind, dl.old_no, dl.new_no) for dl in self.lines
                if dl.kind in ("add", "del", "ctx")]
        self.assertEqual(body, [
            ("ctx", 1, 1), ("del", 2, None), ("add", None, 2), ("add", None, 3),
            ("ctx", 3, 4), ("ctx", 10, 11), ("del", 11, None), ("add", None, 12),
        ])
        self.assertEqual(self.kinds().count("hunk"), 2)

    def test_meta_rows(self):
        meta = [dl.text for dl in self.lines if dl.kind == "meta"]
        self.assertIn("\\ No newline at end of file", meta)
        self.assertIn("index 111..222 100644", meta)
        self.assertIn("rename from old.txt", meta)
        self.assertIn("Binary files a/img.png and b/img.png differ", meta)

    def test_text_excludes_marker(self):
        add = next(dl for dl in self.lines if dl.kind == "add")
        self.assertEqual(add.text, "TWO")

    def test_garbage_never_raises(self):
        for junk in ("", None, "@@ nonsense", "+++\n---\n@@ -x +y @@", "\x00\xff\n \n-\n+",
                     "diff --git a/x", "@@ -1 +1 @@\n+a\n+b\n-c\n"):
            self.assertIsInstance(dash.parse_unified_diff(junk), list)


class ReviewThreadsTests(unittest.TestCase):
    def test_normalizes_nodes(self):
        nodes = [
            {"id": "A", "isResolved": True, "isOutdated": False, "path": "a.py",
             "line": 7, "originalLine": 5, "diffSide": "LEFT",
             "comments": {"nodes": [{
                 "databaseId": 11, "author": {"login": "bob"}, "body": "hi",
                 "createdAt": "2026-01-01T00:00:00Z", "url": "https://x/1",
             }]}},
            {"id": "B", "isResolved": False, "isOutdated": False, "path": "b.py",
             "line": None, "originalLine": 3, "diffSide": None,
             "comments": {"nodes": [{"databaseId": 12, "author": None, "body": "x"}]}},
            None,
        ]
        a, b = dash.pr_review_threads(nodes)
        self.assertEqual((a.id, a.path, a.line, a.side, a.resolved, a.outdated),
                         ("A", "a.py", 7, "LEFT", True, False))
        self.assertEqual(a.comments[0], dash.ReviewComment(
            11, "bob", "hi", "2026-01-01T00:00:00Z", "https://x/1"))
        self.assertEqual((b.line, b.outdated, b.side), (3, True, "RIGHT"))
        self.assertEqual(b.comments[0].author, "ghost")


class AnchorTests(unittest.TestCase):
    def setUp(self):
        self.lines = dash.parse_unified_diff(SAMPLE_DIFF)

    def index(self, kind, **match):
        return next(i for i, dl in enumerate(self.lines)
                    if dl.kind == kind and all(getattr(dl, k) == v for k, v in match.items()))

    def test_right_left_file_and_unplaced(self):
        right = thread("R", "a.py", 3, "RIGHT")
        left = thread("L", "a.py", 2, "LEFT")
        wrong_side = thread("W", "a.py", 2, "RIGHT", comments=[comment(5)])
        no_line = thread("N", "new.txt", 50, "RIGHT")
        no_file = thread("X", "zzz.py", 1, "RIGHT")
        anchors, unplaced = dash.anchor_review_threads(
            self.lines, [right, left, wrong_side, no_line, no_file]
        )
        self.assertEqual([t.id for t in anchors[self.index("add", new_no=3)]], ["R"])
        self.assertEqual([t.id for t in anchors[self.index("del", old_no=2)]], ["L"])
        self.assertEqual([t.id for t in anchors[self.index("add", new_no=2)]], ["W"])
        self.assertEqual(
            [t.id for t in anchors[self.index("file", path="new.txt")]], ["N"]
        )
        self.assertEqual([t.id for t in unplaced], ["X"])

    def test_deleted_line_cannot_match_right_side(self):
        anchors, _ = dash.anchor_review_threads(
            self.lines, [thread("D", "a.py", 11, "RIGHT")]
        )
        self.assertNotIn(self.index("del", old_no=11), anchors)
        self.assertIn(self.index("ctx", new_no=11), anchors)


class ReviewRowsTests(unittest.TestCase):
    def rows(self, expanded=(), width=100, threads=None):
        lines = dash.parse_unified_diff(SAMPLE_DIFF)
        anchors, unplaced = dash.anchor_review_threads(
            lines, threads if threads is not None else sample_threads()
        )
        return dash.pr_review_rows(lines, anchors, unplaced, set(expanded), width, NOW)

    @staticmethod
    def text(row):
        return "".join(t for t, _ in row.segments)

    def headers(self, rows):
        return [r for r in rows if r.is_header]

    def test_meta_hidden_and_code_rows(self):
        rows = self.rows()
        joined = "\n".join(self.text(r) for r in rows)
        self.assertNotIn("index 111", joined)
        self.assertNotIn("No newline", joined)
        self.assertIn("── a.py ", joined)
        self.assertIn("── old.txt → new.txt ", joined)
        self.assertTrue(any(
            r.segments[0] == ("    2 ", "muted") and r.segments[1] == ("+", "add")
            for r in rows
        ))
        self.assertTrue(any(len(r.segments) > 1 and r.segments[1] == ("-", "del") for r in rows))
        self.assertTrue(any(r.segments[0][1] == "hunk" for r in rows))

    def test_collapsed_vs_expanded_header(self):
        collapsed = self.headers(self.rows())
        self.assertEqual([r.thread_id for r in collapsed], ["T1", "T2", "T3"])
        first = self.text(collapsed[0])
        self.assertIn("▸ 💬", first)
        self.assertIn("2 comments · bob: Looks off", first)
        expanded_rows = self.rows(expanded={"T1"})
        header = self.headers(expanded_rows)[0]
        self.assertIn("▾ 💬", self.text(header))
        self.assertIn("2 comments", self.text(header))
        self.assertNotIn("Looks off", self.text(header))
        body = [r for r in expanded_rows if r.thread_id == "T1" and not r.is_header]
        joined = "\n".join(self.text(r) for r in body)
        self.assertIn("bob · ", joined)
        self.assertIn("carol · ", joined)
        self.assertIn("Looks off", joined)
        self.assertEqual(self.text(body[-1]), "")

    def test_unplaced_thread_without_line_has_no_none(self):
        t = thread("T9", "gone.py", None)
        joined = "\n".join(self.text(r) for r in self.rows(threads=[t]))
        self.assertIn("gone.py · 1 comment", joined)
        self.assertNotIn("None", joined)

    def test_suffixes(self):
        headers = self.headers(self.rows())
        self.assertIn("✓ resolved", self.text(headers[1]))
        self.assertIn("⚠ outdated", self.text(headers[2]))
        self.assertNotIn("resolved", self.text(headers[0]))

    def test_header_leaves_room_for_button(self):
        for width in (40, 60, 100):
            for r in self.headers(self.rows(width=width, expanded=())):
                self.assertLessEqual(
                    dash.display_width(self.text(r)), width - dash.BTN_CELLS - 1
                )

    def test_wide_rows_fit(self):
        long = thread("T1", "a.py", 2, comments=[comment(body="word " * 60)])
        for r in self.rows(width=50, expanded={"T1"}, threads=[long]):
            if r.thread_id and not r.is_header:
                self.assertLessEqual(dash.display_width(self.text(r)), 50)

    def test_thread_rows_tagged_and_file_idx(self):
        rows = self.rows(expanded={"T1"})
        for i, r in enumerate(rows):
            if r.thread_id == "T1":
                self.assertEqual(rows[r.file_idx].segments[0][1], "emphasis")
                self.assertIn("a.py", self.text(rows[r.file_idx]))
        files = [i for i, r in enumerate(rows) if r.file_idx == i]
        self.assertEqual(len(files), 4)

    def test_unplaced_divider_only_when_needed(self):
        with_unplaced = "\n".join(self.text(r) for r in self.rows())
        self.assertIn("Other review threads", with_unplaced)
        self.assertIn("gone.py:4", with_unplaced)
        placed_only = "\n".join(
            self.text(r) for r in self.rows(threads=sample_threads()[:2])
        )
        self.assertNotIn("Other review threads", placed_only)


class GhFetchTests(unittest.TestCase):
    def runner(self, *results):
        calls = []
        it = iter(results)

        def run(cmd, **kw):
            calls.append((cmd, kw))
            res = next(it)
            if isinstance(res, Exception):
                raise res
            return res

        run.calls = calls
        return run

    def test_fetch_pr_diff(self):
        run = self.runner(completed(stdout="DIFF"))
        self.assertEqual(dash.fetch_pr_diff(URL, runner=run), ("DIFF", ""))
        self.assertEqual(run.calls[0][0], ["gh", "pr", "diff", URL])
        self.assertEqual(run.calls[0][1]["timeout"], 60)
        out, err = dash.fetch_pr_diff(URL, runner=self.runner(completed(1, "", "boom\nmore")))
        self.assertEqual((out, err), ("", "boom"))
        out, err = dash.fetch_pr_diff(URL, runner=self.runner(OSError("no gh")))
        self.assertEqual((out, err), ("", "no gh"))

    def page(self, ids, has_next, cursor=None):
        return completed(stdout=json.dumps({"data": {"repository": {"pullRequest": {
            "title": "T", "isDraft": True, "state": "OPEN", "baseRefName": "main",
            "headRefName": "feat", "body": "b", "additions": 4, "deletions": 1,
            "changedFiles": 2, "author": {"login": "alice"},
            "reviewThreads": {
                "pageInfo": {"hasNextPage": has_next, "endCursor": cursor},
                "nodes": [{"id": i, "isResolved": False, "isOutdated": False,
                           "path": "a.py", "line": 1, "diffSide": "RIGHT",
                           "comments": {"nodes": []}} for i in ids],
            },
        }}}}))

    def test_fetch_pr_review_paginates(self):
        run = self.runner(self.page(["A"], True, "c1"), self.page(["B"], False))
        data, err = dash.fetch_pr_review(URL, runner=run)
        self.assertEqual(err, "")
        self.assertEqual([t.id for t in data.threads], ["A", "B"])
        self.assertEqual((data.title, data.author, data.is_draft, data.head_ref,
                          data.base_ref, data.additions, data.deletions,
                          data.changed_files), ("T", "alice", True, "feat", "main", 4, 1, 2))
        first, second = run.calls[0][0], run.calls[1][0]
        self.assertEqual(first[:3], ["gh", "api", "graphql"])
        self.assertIn("owner=my-org", first)
        self.assertIn("number=5", first)
        self.assertFalse(any(a.startswith("cursor=") for a in first))
        self.assertIn("cursor=c1", second)

    def test_fetch_pr_review_page_cap(self):
        pages = [self.page([str(i)], True, f"c{i}") for i in range(20)]
        run = self.runner(*pages)
        data, _ = dash.fetch_pr_review(URL, runner=run)
        self.assertEqual(len(run.calls), dash.REVIEW_THREAD_MAX_PAGES)
        self.assertEqual(len(data.threads), dash.REVIEW_THREAD_MAX_PAGES)

    def test_fetch_pr_review_failures(self):
        for res, needle in (
            (completed(1, "", "HTTP 401"), "HTTP 401"),
            (completed(stdout="not json"), "bad JSON"),
            (completed(stdout=json.dumps({"errors": [{"message": "nope"}]})), "nope"),
            (completed(stdout=json.dumps({"data": {"repository": {"pullRequest": None}}})),
             "not found"),
            (OSError("down"), "down"),
        ):
            data, err = dash.fetch_pr_review(URL, runner=self.runner(res))
            self.assertIsNone(data)
            self.assertIn(needle, err)
        data, err = dash.fetch_pr_review("https://example.com", runner=self.runner())
        self.assertEqual((data, err), (None, "not a PR URL"))

    def test_post_reply(self):
        body = {"id": 77, "user": {"login": "me"}, "body": "hi",
                "created_at": "2026-01-02T00:00:00Z", "html_url": "https://x/77"}
        run = self.runner(completed(stdout=json.dumps(body)))
        c, err = dash.post_pr_review_reply("my-org", "my-backend", 5, 42, "hi", runner=run)
        self.assertEqual(err, "")
        self.assertEqual(c, dash.ReviewComment(77, "me", "hi", "2026-01-02T00:00:00Z", "https://x/77"))
        self.assertEqual(run.calls[0][0], [
            "gh", "api", "repos/my-org/my-backend/pulls/5/comments/42/replies", "-f", "body=hi",
        ])
        for res, needle in (
            (completed(1, "", "Not Found"), "Not Found"),
            (completed(stdout="garbage"), "bad JSON"),
            (completed(stdout="{}"), "unexpected"),
            (OSError("down"), "down"),
        ):
            c, err = dash.post_pr_review_reply("o", "r", 1, 2, "x", runner=self.runner(res))
            self.assertIsNone(c)
            self.assertIn(needle, err)

    def test_resolve_thread(self):
        ok = completed(stdout=json.dumps({"data": {"resolveReviewThread": {}}}))
        run = self.runner(ok)
        self.assertEqual(dash.resolve_pr_review_thread("T1", True, runner=run), "")
        args = run.calls[0][0]
        self.assertTrue(any("resolveReviewThread" in a for a in args))
        self.assertIn("id=T1", args)
        run = self.runner(ok)
        dash.resolve_pr_review_thread("T1", False, runner=run)
        self.assertTrue(any("unresolveReviewThread" in a for a in run.calls[0][0]))
        for res, needle in (
            (completed(1, "", "forbidden"), "forbidden"),
            (completed(stdout=json.dumps({"errors": [{"message": "denied"}]})), "denied"),
            (OSError("down"), "down"),
        ):
            self.assertIn(
                needle, dash.resolve_pr_review_thread("T", True, runner=self.runner(res))
            )


class ApprovalTests(unittest.TestCase):
    def test_fetch_parses_approval_fields(self):
        payload = {"data": {
            "viewer": {"login": "me"},
            "repository": {"pullRequest": {
                "title": "T", "viewerDidAuthor": False, "reviewDecision": "REVIEW_REQUIRED",
                "latestReviews": {"nodes": [
                    {"author": {"login": "zed"}, "state": "APPROVED"},
                    {"author": {"login": "me"}, "state": "COMMENTED"},
                    {"author": {"login": "amy"}, "state": "APPROVED"},
                    {"author": {"login": "bo"}, "state": "CHANGES_REQUESTED"},
                ]},
                "reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": []},
            }},
        }}
        calls = []

        def run(cmd, **kw):
            calls.append(cmd)
            return completed(stdout=json.dumps(payload))

        data, err = dash.fetch_pr_review(URL, runner=run)
        self.assertEqual(err, "")
        self.assertEqual(data.viewer_login, "me")
        self.assertFalse(data.viewer_is_author)
        self.assertEqual(data.review_decision, "REVIEW_REQUIRED")
        self.assertEqual(data.approvers, ("zed", "amy"))
        self.assertEqual(data.my_review, "COMMENTED")
        query = next(a for a in calls[0] if a.startswith("query="))
        for needle in ("viewer{login}", "viewerDidAuthor", "reviewDecision", "latestReviews"):
            self.assertIn(needle, query)
        payload["data"]["repository"]["pullRequest"].update(
            viewerDidAuthor=True, latestReviews=None, reviewDecision=None
        )
        data, _ = dash.fetch_pr_review(URL, runner=run)
        self.assertTrue(data.viewer_is_author)
        self.assertEqual((data.approvers, data.my_review, data.review_decision), ((), "", ""))

    def test_block(self):
        self.assertEqual(
            dash.pr_approval_block(review_data([], viewer_is_author=True)),
            "You can't approve your own PR",
        )
        self.assertEqual(
            dash.pr_approval_block(review_data([], my_review="APPROVED")),
            "You already approved this PR",
        )
        self.assertEqual(
            dash.pr_approval_block(review_data([], my_review="COMMENTED")), ""
        )

    def test_approve_pr_argv_and_errors(self):
        calls = []

        def run(cmd, **kw):
            calls.append((cmd, kw))
            return completed()

        self.assertEqual(dash.approve_pr(URL, "", runner=run), "")
        self.assertEqual(calls[0][0], ["gh", "pr", "review", URL, "--approve"])
        self.assertEqual(calls[0][1]["timeout"], 30)
        dash.approve_pr(URL, "LGTM", runner=run)
        self.assertEqual(
            calls[1][0], ["gh", "pr", "review", URL, "--approve", "--body", "LGTM"]
        )
        err = dash.approve_pr(URL, "", runner=lambda c, **k: completed(1, "", "denied\nx"))
        self.assertEqual(err, "denied")
        err = dash.approve_pr(URL, "", runner=mock.Mock(side_effect=OSError("no gh")))
        self.assertEqual(err, "no gh")


class ButtonSpanTests(unittest.TestCase):
    def test_pr_row_span(self):
        row = pr_row()
        parts = dash.pr_row_parts(row, 120)
        self.assertTrue(parts[-1].startswith("± "))
        x0 = sum(dash.display_width(p) for p in parts[:-1])
        self.assertEqual(dash.pr_diff_button_span(row, 120), (x0, x0 + 2))

    def test_coexists_with_thread_span(self):
        row = pr_row()
        row["slack_permalink"] = "https://example.slack.com/archives/C1/p1712345678123456"
        thread_span = dash.pr_thread_button_span(row, 120)
        diff_span = dash.pr_diff_button_span(row, 120)
        self.assertIsNotNone(thread_span)
        self.assertLessEqual(thread_span[1], diff_span[0])
        self.assertIn("💬 ± ", "".join(dash.pr_row_parts(row, 120)))

    def test_none_for_issues_and_other_kinds(self):
        issue = {**pr_row(), "is_issue": True}
        self.assertIsNone(dash.pr_diff_button_span(issue, 120))
        self.assertNotIn(dash.PR_DIFF_GLYPH, dash.pr_row_parts(issue, 120)[-1])
        self.assertIsNone(
            dash.pr_diff_button_span({**pr_row(), "kind": dash.ROW_PR_JOB}, 120)
        )

    def test_plain_render_stays_sane(self):
        row = pr_row()
        plain = dash.format_pr_row_plain(row)
        self.assertNotIn(dash.PR_DIFF_GLYPH, plain)
        self.assertIn(" Fix thing", plain)
        self.assertTrue(dash.pr_row_parts(row, 120)[-1].startswith("± "))
        row["slack_permalink"] = "https://example.slack.com/archives/C1/p1712345678123456"
        plain = dash.format_pr_row_plain(row)
        self.assertIn("💬 Fix thing", plain)
        self.assertNotIn(dash.PR_DIFF_GLYPH, plain)


class UrlAtCursorTests(unittest.TestCase):
    def make(self, row, tab=dash.TAB_PRS):
        d = base.make_dash(tab)
        d.rows = [row]
        return d

    def test_each_kind(self):
        cases = (
            ({**pr_row()}, URL),
            ({"kind": dash.ROW_PR_JOB, "id": "j", "pr_url": "u1"}, "u1"),
            ({"kind": dash.ROW_JOB_PR, "id": "jp", "url": "u2"}, "u2"),
            ({"kind": dash.ROW_JOBGROUP_HEADER, "id": "g", "pr_url": "u3"}, "u3"),
            ({"kind": dash.ROW_JOBGROUP_HEADER, "id": "g"}, None),
            ({"kind": dash.ROW_JOB, "id": "j"}, None),
        )
        for row, expected in cases:
            self.assertEqual(
                self.make(row)._pr_url_at_cursor(), (expected, ""), row["kind"]
            )

    def test_issue_flashes(self):
        d = self.make({**pr_row(), "is_issue": True})
        self.assertEqual(
            d._pr_url_at_cursor(), (None, "Issues have no diff to review")
        )
        self.assertEqual(d.flash_msg, "")
        with mock.patch.object(d, "_pr_diff_modal") as modal:
            d._action_pr_diff()
        modal.assert_not_called()
        self.assertEqual(d.flash_msg, "Issues have no diff to review")

    def test_action_opens_modal_or_flashes(self):
        d = self.make(pr_row())
        with mock.patch.object(d, "_pr_diff_modal") as modal:
            d._action_pr_diff()
        modal.assert_called_once_with(URL)
        d = self.make({"kind": dash.ROW_JOB, "id": "j"})
        with mock.patch.object(d, "_pr_diff_modal") as modal:
            d._action_pr_diff()
        modal.assert_not_called()
        self.assertEqual(d.flash_msg, "Select a PR first")


class TabApproveTests(unittest.TestCase):
    def make(self, row=None):
        d = base.make_dash(dash.TAB_PRS)
        d.rows = [row or pr_row()]
        d._fetch_prs = mock.Mock()
        d._edit_text = mock.Mock(return_value="ok")
        return d

    def test_key_routes(self):
        d = self.make()
        with mock.patch.object(d, "_action_pr_approve") as approve:
            d._handle_prs_key(ord("A"))
        approve.assert_called_once_with()

    def test_success_refetches_prs(self):
        d = self.make()
        review = mock.Mock(return_value=(review_data([]), ""))
        approve = mock.Mock(return_value="")
        with mock.patch.object(dash, "fetch_pr_review", review), \
                mock.patch.object(dash, "approve_pr", approve):
            d._action_pr_approve()
        review.assert_called_once_with(URL)
        approve.assert_called_once_with(URL, "ok")
        d._fetch_prs.assert_called_once_with()
        self.assertEqual(d.flash_msg, "Approved my-backend#5 ✓")
        self.assertIsNone(d._editor_backdrop)

    def test_fetch_error_and_blocked(self):
        d = self.make()
        approve = mock.Mock()
        with mock.patch.object(dash, "approve_pr", approve):
            with mock.patch.object(dash, "fetch_pr_review", return_value=(None, "boom")):
                d._action_pr_approve()
            self.assertEqual(d.flash_msg, "gh: boom")
            blocked = review_data([], viewer_is_author=True)
            with mock.patch.object(dash, "fetch_pr_review", return_value=(blocked, "")):
                d._action_pr_approve()
            self.assertEqual(d.flash_msg, "You can't approve your own PR")
        d._edit_text.assert_not_called()
        approve.assert_not_called()
        d._fetch_prs.assert_not_called()

    def test_issue_and_no_pr_flashes(self):
        d = self.make({**pr_row(), "is_issue": True})
        with mock.patch.object(dash, "fetch_pr_review") as fetch:
            d._action_pr_approve()
        self.assertEqual(d.flash_msg, "Issues have no diff to review")
        d = self.make({"kind": dash.ROW_JOB, "id": "j"})
        with mock.patch.object(dash, "fetch_pr_review") as fetch:
            d._action_pr_approve()
        self.assertEqual(d.flash_msg, "Select a PR first")
        fetch.assert_not_called()

    def test_error_reopens_editor_with_text(self):
        d = self.make()
        d._edit_text = mock.Mock(side_effect=["lgtm", None])
        with mock.patch.object(dash, "fetch_pr_review", return_value=(review_data([]), "")), \
                mock.patch.object(dash, "approve_pr", return_value="HTTP 422"):
            d._action_pr_approve()
        self.assertEqual(d._edit_text.call_args_list[1].kwargs["initial"], "lgtm")
        d._fetch_prs.assert_not_called()


class KeyRoutingTests(unittest.TestCase):
    def test_prs_tab_d(self):
        d = base.make_dash(dash.TAB_PRS)
        d.rows = [pr_row()]
        with mock.patch.object(d, "_action_pr_diff") as diff:
            d._handle_prs_key(ord("d"))
        diff.assert_called_once_with()

    def jobs_dash(self, row):
        d = base.make_dash(dash.TAB_JOBS)
        d.rows = [row]
        return d

    def test_jobs_tab_d(self):
        pr_rows = (
            {"kind": dash.ROW_JOB_PR, "id": "jp", "url": "u"},
            {"kind": dash.ROW_JOBGROUP_HEADER, "id": "g", "pr_url": "u"},
        )
        for row in pr_rows:
            d = self.jobs_dash(row)
            with mock.patch.object(d, "_action_pr_diff") as diff, \
                    mock.patch.object(d, "_action_duplicate") as dup:
                d._handle_key(ord("d"))
            diff.assert_called_once_with()
            dup.assert_not_called()
        d = self.jobs_dash({"kind": dash.ROW_JOB, "id": "j"})
        with mock.patch.object(d, "_action_pr_diff") as diff, \
                mock.patch.object(d, "_action_duplicate") as dup:
            d._handle_key(ord("d"))
        dup.assert_called_once_with()
        diff.assert_not_called()

    def test_peek_job_on_pr_row(self):
        d = self.jobs_dash({"kind": dash.ROW_JOB_PR, "id": "jp", "url": "u"})
        with mock.patch.object(d, "_action_pr_diff") as diff:
            d._peek_job()
        diff.assert_called_once_with()


class MouseTests(unittest.TestCase):
    def test_diff_button_vs_row_click(self):
        row = pr_row()
        d = base.make_dash(dash.TAB_PRS)
        d.rows = [row]
        d._layout = lambda: dash.PLAIN_LAYOUT
        d._row_height = lambda ri, w: 1
        d._keylog = lambda *a, **k: None
        x0, x1 = dash.pr_diff_button_span(row, 120)
        click = dash.curses.BUTTON1_CLICKED
        y = dash.PLAIN_LAYOUT.rows_y
        with mock.patch.object(d, "_action_pr_diff") as diff, \
                mock.patch.object(d, "_action_pr_open") as opened:
            d._on_mouse(x0, y, click)
            d._on_mouse(x1 - 1, y, click)
            self.assertEqual(diff.call_count, 2)
            opened.assert_not_called()
            d._on_mouse(x1, y, click)
            d._on_mouse(0, y, click)
        self.assertEqual(diff.call_count, 2)
        self.assertEqual(opened.call_count, 2)


class ActionEntryTests(unittest.TestCase):
    DIFF = "_action_pr_diff"

    def methods(self, entries):
        return [e[2] for e in entries]

    def test_pr_row(self):
        row = pr_row()
        entries = dash.pr_action_entries(row, [row])
        self.assertEqual(entries[1][2], self.DIFF)
        self.assertEqual(entries[0][2], "_action_pr_open")

    def test_pr_job_row(self):
        entries = dash.pr_action_entries({"kind": dash.ROW_PR_JOB}, [])
        labels = [e[0] for e in entries]
        self.assertEqual(labels.index("Review diff & comments…"),
                         labels.index("Peek at transcript") + 1)

    def test_absent_for_issues_and_multi_select(self):
        issue = {**pr_row(), "is_issue": True}
        self.assertNotIn(self.DIFF, self.methods(dash.pr_action_entries(issue, [issue])))
        a, b = pr_row(1), pr_row(2)
        self.assertNotIn(self.DIFF, self.methods(dash.pr_action_entries(a, [a, b])))
        for row, targets in ((issue, [issue]), (a, [a, b])):
            self.assertNotIn(
                "_action_pr_approve", self.methods(dash.pr_action_entries(row, targets))
            )

    def test_approve_entries(self):
        row = pr_row()
        entries = dash.pr_action_entries(row, [row])
        self.assertEqual(entries[2], ("Approve PR…", "A", "_action_pr_approve", ()))
        self.assertEqual(entries[1][2], self.DIFF)
        job = dash.pr_action_entries({"kind": dash.ROW_PR_JOB}, [])
        self.assertIn(("Approve the PR…", "A", "_action_pr_approve", ()), job)
        jp = dash.job_action_entries({"kind": dash.ROW_JOB_PR, "url": "u"}, 0)
        self.assertIn(("Approve the PR…", "", "_action_pr_approve", ()), jp)

    def test_job_pr_and_group_header(self):
        entries = dash.job_action_entries({"kind": dash.ROW_JOB_PR, "url": "u"}, 0)
        labels = [e[0] for e in entries]
        self.assertEqual(labels.index("Review diff & comments…"),
                         labels.index("Open PR in browser") + 1)
        entries = dash.job_action_entries(
            {"kind": dash.ROW_JOBGROUP_HEADER, "pr_url": "u"}, 0
        )
        labels = [e[0] for e in entries]
        self.assertEqual(labels.index("Review PR diff & comments…"),
                         labels.index("Open PR in browser") + 1)
        plain = dash.job_action_entries({"kind": dash.ROW_JOBGROUP_HEADER}, 0)
        self.assertNotIn(self.DIFF, self.methods(plain))


class ModalTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)
        self.d = base.make_dash(dash.TAB_PRS)
        self.d._read_escape_seq = lambda: ""
        self.d._disable_mouse = mock.Mock()
        self.d._enable_mouse = mock.Mock()
        self.states = []
        self.frame_starts = []
        real_draw = self.d._draw_pr_diff

        def spy(st, *a, **kw):
            self.states.append(st)
            self.frame_starts.append(len(self.d.scr.addnstr.call_args_list))
            return real_draw(st, *a, **kw)

        self.draw = mock.Mock(side_effect=spy)
        self.d._draw_pr_diff = self.draw

    def run_modal(self, keys, size=(40, 120), diff=None, review=None, mouse=()):
        self.d.scr.getmaxyx.return_value = size
        it = iter(keys)
        self.d._getch = lambda: next(it)
        fetch_diff = diff or mock.Mock(return_value=(SAMPLE_DIFF, ""))
        fetch_review = review or mock.Mock(
            return_value=(review_data(sample_threads()), "")
        )
        with mock.patch.object(dash, "fetch_pr_diff", fetch_diff), \
                mock.patch.object(dash, "fetch_pr_review", fetch_review), \
                mock.patch.object(dash.curses, "getmouse", side_effect=list(mouse)):
            self.d._pr_diff_modal(URL)
        self.fetch_diff, self.fetch_review = fetch_diff, fetch_review
        return self.states[-1]

    def reversed_rows(self):
        calls = self.d.scr.addnstr.call_args_list[self.frame_starts[-1]:]
        return sorted({c.args[0] for c in calls if c.args[-1] & dash.curses.A_REVERSE})

    def drawn(self):
        return "".join(str(c.args[2]) for c in self.d.scr.addnstr.call_args_list)

    def test_quit_one_refresh_per_frame(self):
        self.run_modal([ord("q")])
        self.assertEqual(self.d.scr.refresh.call_count, self.draw.call_count)
        self.assertEqual(self.draw.call_count, 2)
        self.d._disable_mouse.assert_not_called()

    def test_loading_frame_then_content(self):
        self.run_modal([ord("q")])
        first = self.draw.call_args_list[0].args[0]
        self.assertIsNotNone(first)
        out = self.drawn()
        for needle in ("Loading PR diff…", "± my-backend#5 — Fix thing", "alice · feat/x → main",
                       "+10 −2 · 3 files · 3 threads (2 open)", "── a.py", "n/p=thread",
                       "[+]"):
            self.assertIn(needle, out)

    def test_close_keys(self):
        for key in (ord("q"), ord("h"), dash.curses.KEY_LEFT):
            self.run_modal([key])
            self.assertEqual(self.d.scr.refresh.call_count, self.draw.call_count)
            self.d.scr.reset_mock()
            self.draw.reset_mock()
            self.states.clear()

    def test_esc_closes(self):
        self.d._escape_key = lambda: 27
        self.run_modal([27])
        self.assertEqual(self.draw.call_count, 2)

    def test_cursor_starts_on_first_row_drawn_reversed(self):
        st = self.run_modal([ord("q")])
        self.assertEqual(st.cursor, 0)
        self.assertEqual(self.reversed_rows(), [2])

    def test_j_k_move_cursor(self):
        self.run_modal([ord("j"), ord("j"), ord("q")])
        self.assertEqual(self.reversed_rows(), [4])
        st = self.run_modal([ord("j"), ord("j"), ord("k"), ord("q")])
        self.assertEqual(st.cursor, 1)
        self.assertEqual(self.reversed_rows(), [3])
        st = self.run_modal([ord("k"), ord("q")])
        self.assertEqual(st.cursor, 0)

    def test_n_p_land_on_header_rows(self):
        st = self.run_modal([ord("n"), ord("q")])
        first, second, third = [i for i, r in enumerate(st.rows) if r.is_header]
        self.assertEqual(st.cursor, first)
        self.assertEqual(self.reversed_rows(), [2 + first])
        st = self.run_modal([ord("n"), ord("n"), ord("q")])
        self.assertEqual(st.cursor, second)
        st = self.run_modal([ord("n"), ord("n"), ord("p"), ord("q")])
        self.assertEqual(st.cursor, first)

    def test_n_p_scroll_cursor_into_view(self):
        st = self.run_modal([ord("n")] * 3 + [ord("q")], size=(10, 120))
        third = [i for i, r in enumerate(st.rows) if r.is_header][2]
        self.assertEqual(st.cursor, third)
        self.assertTrue(st.scroll <= third < st.scroll + 7)
        self.assertGreater(st.scroll, 0)

    def test_n_p_ends_flash(self):
        st = self.run_modal([ord("n")] * 4 + [ord("q")])
        self.assertEqual(self.d.flash_msg, "No more threads")
        self.run_modal([ord("p"), ord("q")])
        self.assertEqual(self.d.flash_msg, "No more threads")

    def test_no_threads_flash(self):
        review = mock.Mock(return_value=(review_data([]), ""))
        self.run_modal([ord("n"), ord("q")], review=review)
        self.assertEqual(self.d.flash_msg, "No review threads")

    def test_enter_toggles_and_E_all(self):
        st = self.run_modal([ord("n"), ENTER, ord("q")])
        self.assertEqual(st.expanded, {"T1"})
        st = self.run_modal([ord("n"), ENTER, ENTER, ord("q")])
        self.assertEqual(st.expanded, set())
        st = self.run_modal([ord("E"), ord("q")])
        self.assertEqual(st.expanded, {"T1", "T2", "T3"})
        st = self.run_modal([ord("E"), ord("E"), ord("q")])
        self.assertEqual(st.expanded, set())
        st = self.run_modal([ord("n"), ord("e"), ord(" "), ord("e"), ord("q")])
        self.assertEqual(st.expanded, {"T1"})

    def test_expand_scrolls_body_into_view(self):
        st = self.run_modal([ord("n"), ord("n"), ord("n"), ENTER, ord("q")], size=(10, 120))
        header = next(i for i, r in enumerate(st.rows) if r.is_header and r.thread_id == "T3")
        last = max(i for i, r in enumerate(st.rows) if r.thread_id == "T3")
        self.assertLessEqual(st.scroll, header)
        self.assertLess(last, st.scroll + 7)

    def test_enter_on_line_above_thread_toggles_it(self):
        st = self.run_modal([ord("j")] * 4 + [ENTER, ord("q")])
        self.assertEqual(st.expanded, {"T1"})
        self.assertEqual(st.rows[st.cursor].thread_id, "T1")
        self.assertTrue(st.rows[st.cursor].is_header)

    def test_enter_on_plain_line_flashes(self):
        st = self.run_modal([ENTER, ord("q")])
        self.assertEqual(st.expanded, set())
        self.assertEqual(self.d.flash_msg, "No review thread here — n / p jump to one")

    def test_E_keeps_cursor_on_thread(self):
        st = self.run_modal([ord("n"), ord("n"), ord("E"), ord("q")])
        self.assertEqual(st.rows[st.cursor].thread_id, "T2")
        self.assertTrue(st.rows[st.cursor].is_header)

    def test_file_jump(self):
        st = self.run_modal([ord("]"), ord("q")], size=(10, 120))
        files = [i for i, r in enumerate(st.rows) if r.file_idx == i]
        self.assertEqual(st.cursor, files[1])
        self.assertTrue(st.scroll <= files[1] < st.scroll + 7)
        st = self.run_modal([ord("]"), ord("]"), ord("q")], size=(10, 120))
        self.assertEqual(st.cursor, files[2])
        st = self.run_modal([ord("]"), ord("]"), ord("["), ord("q")], size=(10, 120))
        self.assertEqual(st.cursor, files[1])
        st = self.run_modal([ord("]"), ord("["), ord("q")], size=(10, 120))
        self.assertEqual(st.cursor, files[0])

    def test_move_keys(self):
        size = (10, 120)
        st = self.run_modal([ord("G"), ord("q")], size=size)
        self.assertEqual(st.cursor, len(st.rows) - 1)
        self.assertEqual(st.scroll, len(st.rows) - 7)
        st = self.run_modal([ord("G"), ord("g"), ord("q")], size=size)
        self.assertEqual((st.cursor, st.scroll), (0, 0))
        st = self.run_modal([dash.curses.KEY_NPAGE, ord("q")], size=size)
        self.assertEqual(st.cursor, 7)
        self.assertTrue(st.scroll <= 7 < st.scroll + 7)
        st = self.run_modal([4, ord("q")], size=size)
        self.assertEqual(st.cursor, dash.JUMP_ROWS)
        st = self.run_modal([21, ord("q")], size=size)
        self.assertEqual(st.cursor, 0)
        st = self.run_modal([dash.curses.KEY_END, dash.curses.KEY_HOME, ord("q")], size=size)
        self.assertEqual(st.cursor, 0)

    def header_y(self, st, tid="T1"):
        idx = next(i for i, r in enumerate(st.rows) if r.is_header and r.thread_id == tid)
        return 2 + idx - st.scroll

    def test_click_header_toggles(self):
        probe = self.run_modal([ord("q")])
        y = self.header_y(probe)
        click = (0, 118, y, 0, dash.curses.BUTTON1_CLICKED)
        st = self.run_modal([dash.curses.KEY_MOUSE, ord("q")], mouse=[click])
        self.assertEqual(st.expanded, {"T1"})
        self.assertEqual(st.cursor, y - 2)
        click2 = (0, 0, y, 0, dash.curses.BUTTON1_CLICKED)
        st = self.run_modal(
            [dash.curses.KEY_MOUSE, dash.curses.KEY_MOUSE, ord("q")], mouse=[click, click2]
        )
        self.assertEqual(st.expanded, set())

    def test_click_sets_cursor_on_any_row(self):
        click = (0, 20, 5, 0, dash.curses.BUTTON1_CLICKED)
        st = self.run_modal([dash.curses.KEY_MOUSE, ord("q")], mouse=[click])
        self.assertEqual(st.cursor, 3)
        self.assertEqual(st.expanded, set())
        self.assertEqual(self.reversed_rows(), [5])
        top = (0, 20, 1, 0, dash.curses.BUTTON1_CLICKED)
        st = self.run_modal([dash.curses.KEY_MOUSE, ord("q")], mouse=[top])
        self.assertEqual(st.cursor, 0)

    def test_click_body_row_only_selects(self):
        probe = self.run_modal([ord("E"), ord("q")])
        y = self.header_y(probe) + 1
        click = (0, 20, y, 0, dash.curses.BUTTON1_CLICKED)
        st = self.run_modal(
            [ord("E"), dash.curses.KEY_MOUSE, ord("q")], mouse=[click]
        )
        self.assertEqual(st.expanded, {"T1", "T2", "T3"})
        self.assertEqual(st.cursor, y - 2)

    def test_wheel_scrolls_and_pulls_cursor_into_view(self):
        up = (0, 5, 5, 0, dash.curses.BUTTON4_PRESSED)
        st = self.run_modal(
            [dash.curses.KEY_MOUSE, ord("q")], size=(10, 120), mouse=[dash.curses.error()]
        )
        self.assertEqual((st.scroll, st.cursor), (0, 0))
        with mock.patch.object(dash.Dashboard, "_is_wheel_down", return_value=True):
            st = self.run_modal(
                [dash.curses.KEY_MOUSE, ord("q")], size=(10, 120),
                mouse=[(0, 5, 5, 0, 0)],
            )
        self.assertEqual((st.scroll, st.cursor), (3, 3))
        st = self.run_modal(
            [ord("G"), dash.curses.KEY_MOUSE, ord("q")], size=(10, 120), mouse=[up]
        )
        self.assertEqual(st.scroll, len(st.rows) - 7 - 3)
        self.assertEqual(st.cursor, st.scroll + 6)

    def test_refresh_refetches_and_keeps_cursor_on_thread(self):
        st = self.run_modal([ord("n"), ord("n"), ENTER, ord("r"), ord("q")])
        self.assertEqual(self.fetch_diff.call_count, 2)
        self.assertEqual(self.fetch_review.call_count, 2)
        self.assertEqual(st.expanded, {"T2"})
        self.assertEqual(st.rows[st.cursor].thread_id, "T2")
        self.assertTrue(st.rows[st.cursor].is_header)

    def test_refresh_clamps_cursor_when_rows_shrink(self):
        full = (SAMPLE_DIFF, "")
        short = ("", "")
        diff = mock.Mock(side_effect=[full, short])
        st = self.run_modal([ord("G"), ord("r"), ord("q")], diff=diff)
        self.assertLess(st.cursor, len(st.rows))

    def test_a_x_act_on_thread_at_cursor_body_row(self):
        self.d._edit_text = mock.Mock(return_value=None)
        resolve = mock.Mock(return_value="")
        with mock.patch.object(dash, "resolve_pr_review_thread", resolve):
            st = self.run_modal([ord("n"), ENTER, ord("j"), ord("a"), ord("x"), ord("q")])
        self.assertEqual(st.rows[st.cursor].thread_id, "T1")
        self.assertFalse(st.rows[st.cursor].is_header)
        self.assertEqual(self.d._edit_text.call_args.args[0], "Reply to bob on a.py:2")
        resolve.assert_called_once_with("T1", True)

    def test_a_x_without_thread_flash(self):
        resolve = mock.Mock()
        with mock.patch.object(dash, "resolve_pr_review_thread", resolve):
            self.run_modal([ord("x"), ord("q")])
            self.assertEqual(
                self.d.flash_msg, "No review thread here — n / p jump to one"
            )
            self.d.flash_msg = ""
            self.run_modal([ord("a"), ord("q")])
        resolve.assert_not_called()
        self.assertEqual(self.d.flash_msg, "No review thread here — n / p jump to one")

    def meta_text(self):
        return "".join(
            str(c.args[2]) for c in self.d.scr.addnstr.call_args_list if c.args[0] == 0
        )

    def footer_text(self):
        h = self.d.scr.getmaxyx.return_value[0]
        return "".join(
            str(c.args[2]) for c in self.d.scr.addnstr.call_args_list if c.args[0] == h - 1
        )

    def approve_review(self, **kw):
        return mock.Mock(return_value=(review_data(sample_threads(), **kw), ""))

    def test_header_and_footer_for_approvable_pr(self):
        review = self.approve_review(
            viewer_login="me", approvers=("amy", "zed"), review_decision="CHANGES_REQUESTED"
        )
        self.run_modal([ord("q")], size=(40, 200), review=review)
        self.assertIn("2 approvals", self.meta_text())
        self.assertIn("changes requested", self.meta_text())
        self.assertIn("A=approve", self.footer_text())

    def test_header_and_footer_when_already_approved(self):
        review = self.approve_review(
            viewer_login="me", approvers=("me",), my_review="APPROVED"
        )
        self.run_modal([ord("q")], review=review)
        self.assertIn("✓ you approved", self.meta_text())
        self.assertNotIn("approvals", self.meta_text())
        self.assertNotIn("A=approve", self.footer_text())

    def test_approve_blocked_flashes_without_editor(self):
        self.d._edit_text = mock.Mock()
        approve = mock.Mock(return_value="")
        with mock.patch.object(dash, "approve_pr", approve):
            self.run_modal(
                [ord("A"), ord("q")], review=self.approve_review(my_review="APPROVED")
            )
            self.assertEqual(self.d.flash_msg, "You already approved this PR")
            self.run_modal(
                [ord("A"), ord("q")], review=self.approve_review(viewer_is_author=True)
            )
            self.assertEqual(self.d.flash_msg, "You can't approve your own PR")
            self.run_modal(
                [ord("A"), ord("q")], review=mock.Mock(return_value=(None, "boom"))
            )
            self.assertEqual(self.d.flash_msg, "PR details unavailable — r to retry")
        self.d._edit_text.assert_not_called()
        approve.assert_not_called()

    def test_approve_success(self):
        seen = []

        def edit(label, **kw):
            seen.append((label, kw, self.d._editor_backdrop))
            return "ship it"

        self.d._edit_text = edit
        approve = mock.Mock(return_value="")
        review = self.approve_review(viewer_login="me", approvers=("amy",),
                                     review_decision="REVIEW_REQUIRED")
        with mock.patch.object(dash, "approve_pr", approve):
            st = self.run_modal([ord("A"), ord("q")], review=review)
        approve.assert_called_once_with(URL, "ship it")
        self.assertEqual(seen[0][0], "Approve my-backend#5 — optional comment")
        self.assertTrue(seen[0][1]["allow_empty"])
        self.assertFalse(seen[0][1]["confirm_cancel"])
        self.assertIsNotNone(seen[0][2])
        self.assertIsNone(self.d._editor_backdrop)
        self.assertEqual(st.data.my_review, "APPROVED")
        self.assertEqual(st.data.approvers, ("amy", "me"))
        self.assertEqual(st.data.review_decision, "APPROVED")
        self.assertEqual(self.d.flash_msg, "Approved ✓")
        self.assertIn("✓ you approved", self.meta_text())
        self.assertNotIn("A=approve", self.footer_text())

    def test_approve_keeps_changes_requested_decision(self):
        self.d._edit_text = mock.Mock(return_value="")
        review = self.approve_review(viewer_login="me", review_decision="CHANGES_REQUESTED")
        with mock.patch.object(dash, "approve_pr", return_value=""):
            st = self.run_modal([ord("A"), ord("q")], review=review)
        self.assertEqual(st.data.review_decision, "CHANGES_REQUESTED")

    def test_approve_cancel_and_error_reopen(self):
        self.d._edit_text = mock.Mock(return_value=None)
        approve = mock.Mock()
        with mock.patch.object(dash, "approve_pr", approve):
            st = self.run_modal([ord("A"), ord("q")], review=self.approve_review())
        approve.assert_not_called()
        self.assertEqual(st.data.my_review, "")
        edits = iter(["lgtm", None])
        seen = []

        def edit(label, **kw):
            seen.append(kw["initial"])
            return next(edits)

        self.d._edit_text = edit
        with mock.patch.object(dash, "approve_pr", return_value="HTTP 422"):
            st = self.run_modal([ord("A"), ord("q")], review=self.approve_review())
        self.assertEqual(seen, ["", "lgtm"])
        self.assertEqual(self.d.flash_msg, "gh: HTTP 422")
        self.assertEqual(st.data.my_review, "")

    def test_a_calls_reply(self):
        with mock.patch.object(self.d, "_pr_diff_reply") as reply:
            self.run_modal([ord("a"), ord("i"), ord("q")])
        self.assertEqual(reply.call_count, 2)

    def test_x_resolves_and_flips_state(self):
        resolve = mock.Mock(return_value="")
        with mock.patch.object(dash, "resolve_pr_review_thread", resolve):
            st = self.run_modal([ord("n"), ord("x"), ord("q")])
        resolve.assert_called_once_with("T1", True)
        self.assertTrue(st.data.threads[0].resolved)
        self.assertEqual(self.d.flash_msg, "Thread resolved")
        with mock.patch.object(dash, "resolve_pr_review_thread", resolve):
            st = self.run_modal([ord("n"), ord("n"), ord("x"), ord("q")])
        resolve.assert_called_with("T2", False)
        self.assertFalse(st.data.threads[1].resolved)
        self.assertEqual(self.d.flash_msg, "Thread reopened")

    def test_x_error_flashes(self):
        with mock.patch.object(dash, "resolve_pr_review_thread", return_value="denied"):
            st = self.run_modal([ord("n"), ord("x"), ord("q")])
        self.assertFalse(st.data.threads[0].resolved)
        self.assertEqual(self.d.flash_msg, "gh: denied")

    def test_open_and_copy(self):
        with mock.patch.object(dash, "open_urls") as op, \
                mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            self.run_modal([ord("o"), ord("y"), ord("q")])
        op.assert_called_once_with([URL])
        cp.assert_called_once_with(URL)
        self.assertEqual(self.d.flash_msg, "Copied PR URL")

    def row1(self):
        return [str(c.args[2]) for c in self.d.scr.addnstr.call_args_list if c.args[0] == 1]

    def test_fetch_error_shows_on_row_one(self):
        diff = mock.Mock(return_value=("", "boom"))
        st = self.run_modal([ord("q")], diff=diff)
        self.assertTrue(any("gh: boom" in t for t in self.row1()))
        self.assertIn("(diff unavailable)", self.drawn())
        self.assertIn("▸ 💬", self.drawn())
        self.assertEqual(len(st.unplaced), 3)

    def test_review_error_keeps_diff(self):
        review = mock.Mock(return_value=(None, "rate limited"))
        self.run_modal([ord("q")], review=review)
        self.assertTrue(any("gh: rate limited" in t for t in self.row1()))
        self.assertIn("── a.py", self.drawn())

    def test_too_small_still_quits(self):
        self.run_modal([ord("q")], size=(5, 30))
        self.assertIn("Terminal too small", self.drawn())
        self.assertEqual(self.d.scr.refresh.call_count, self.draw.call_count)

    def test_current_header_reversed_and_button_drawn(self):
        with mock.patch.object(dash.curses, "A_REVERSE", 0x40000):
            self.run_modal([ord("n"), ord("q")])
        attrs = [c.args[-1] if len(c.args) > 3 else None
                 for c in self.d.scr.addnstr.call_args_list]
        self.assertTrue(any(a is not None and a & 0x40000 for a in attrs))
        self.assertIn("[+]", self.drawn())

    def launch(self, keys, categories=("FIX",), **kw):
        self.seen_backdrop = []
        self.d._edit_and_launch = mock.Mock(
            side_effect=lambda *a, **k: self.seen_backdrop.append(self.d._editor_backdrop)
        )
        with mock.patch.object(dash._helper, "load_categories", return_value=list(categories)):
            return self.run_modal(keys, size=(40, 160), **kw)

    def test_F_dispatches_thread_job(self):
        self.launch([ord("n"), ord("F"), ord("q")])
        self.d._edit_and_launch.assert_called_once()
        call = self.d._edit_and_launch.call_args
        self.assertEqual(call.args[0], "Address my-backend#5 a.py:2 — job prompt")
        self.assertEqual(call.kwargs["backend"], "claude")
        self.assertEqual(call.kwargs["name"], "Fix my-backend#5 a.py:2 — bob: Looks off")
        self.assertEqual(call.kwargs["link_pr_url"], URL)
        self.assertTrue(call.kwargs["initial"].startswith("[FIX] Address this review thread on"))
        self.assertIsNotNone(self.seen_backdrop[0])
        self.assertIsNone(self.d._editor_backdrop)

    def test_F_without_category_prefix(self):
        self.launch([ord("n"), ord("F"), ord("q")], categories=())
        initial = self.d._edit_and_launch.call_args.kwargs["initial"]
        self.assertTrue(initial.startswith("Address this review thread"))

    def test_F_flash_rewritten_after_launch(self):
        def launched(*a, **k):
            self.d.flash_msg = "Launched: [FIX] Fix my-backend#5 …"

        for tab, expected in (
            (dash.TAB_PRS, "Launched job for my-backend#5 a.py:2 — see Jobs tab (1)"),
            (dash.TAB_JOBS, "Launched job for my-backend#5 a.py:2"),
        ):
            self.d.tab = tab
            self.d._edit_and_launch = mock.Mock(side_effect=launched)
            self.run_modal([ord("n"), ord("F"), ord("q")], size=(40, 160))
            self.assertEqual(self.d.flash_msg, expected)

    def test_F_on_plain_line_flashes(self):
        self.launch([ord("F"), ord("q")])
        self.d._edit_and_launch.assert_not_called()
        self.assertEqual(self.d.flash_msg, dash.Dashboard.PR_DIFF_NO_THREAD_MSG)

    def test_D_dispatches_devin(self):
        with mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"):
            self.launch([ord("n"), ord("D"), ord("q")])
        call = self.d._edit_and_launch.call_args
        self.assertEqual(call.kwargs["backend"], "devin")
        self.assertEqual(call.args[0], "Address my-backend#5 a.py:2 — Devin session prompt")
        with mock.patch.object(dash.shutil, "which", return_value=None):
            self.launch([ord("n"), ord("D"), ord("q")])
        self.d._edit_and_launch.assert_not_called()
        self.assertEqual(self.d.flash_msg, "devin CLI not found")

    def test_U_launches_fix_loop_for_whole_pr(self):
        self.d._skills = lambda: ["fix-pr-loop"]
        self.launch([ord("U"), ord("q")])
        call = self.d._edit_and_launch.call_args
        self.assertEqual(call.args[0], "Fix my-backend#5 until clean — prompt")
        self.assertEqual(call.kwargs["backend"], "claude")
        self.assertTrue(call.kwargs["initial"].startswith("[FIX] /fix-pr-loop "))
        self.assertTrue(call.kwargs["initial"].endswith(URL))
        self.assertTrue(call.kwargs["name"].startswith("Fix-loop my-backend#5"))
        self.assertEqual(call.kwargs["link_pr_url"], URL)
        self.assertIsNotNone(self.seen_backdrop[0])
        self.assertIsNone(self.d._editor_backdrop)

    def test_U_devin_when_skill_not_on_claude_path(self):
        self.d._skills = lambda: []
        with mock.patch.object(dash.shutil, "which", return_value=None):
            self.launch([ord("U"), ord("q")])
        self.d._edit_and_launch.assert_not_called()
        self.assertIn("devin CLI not found", self.d.flash_msg)
        self.d._skills = lambda: []
        with mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"):
            self.launch([ord("U"), ord("q")])
        self.assertEqual(self.d._edit_and_launch.call_args.kwargs["backend"], "devin")

    def test_footer_lists_dispatch_keys(self):
        self.run_modal([ord("q")], size=(40, 160))
        self.assertIn("F=fix job  D=Devin  U=fix loop", self.drawn())

    def test_backdrop_cleared_on_dispatch_exception(self):
        self.d._edit_and_launch = mock.Mock(side_effect=RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            self.run_modal([ord("n"), ord("F")])
        self.assertIsNone(self.d._editor_backdrop)


class ThreadJobTests(unittest.TestCase):
    def test_name(self):
        t = thread("T1", "a.py", 2, comments=[comment(1, "bob", "Looks off\nmore")])
        self.assertEqual(dash.thread_job_name("my-backend", 5, t), "Fix my-backend#5 a.py:2 — bob: Looks off")
        t = thread("T1", "a.py", None, comments=[comment(1, "bob", "Looks off")])
        self.assertEqual(dash.thread_job_name("my-backend", 5, t), "Fix my-backend#5 a.py — bob: Looks off")
        t = thread("T1", "a.py", 2, comments=[comment(1, "bob", "x" * 200)])
        self.assertEqual(len(dash.thread_job_name("my-backend", 5, t)), 60)
        self.assertEqual(dash.thread_job_name("my-backend", 5, thread(comments=[])), "Fix my-backend#5 a.py:2")

    def test_prompt(self):
        t = thread("T1", "a.py", 2, comments=[
            comment(1, "bob", "Looks off"), comment(2, "carol", "line one\nline two"),
        ])
        out = dash.thread_job_prompt(URL, review_data([t]), t)
        for needle in (
            f"Address this review thread on {URL} (branch feat/x → main).",
            "Thread on a.py:2 — https://x/c1",
            "- bob: Looks off",
            "- carol: line one\n  line two",
            "GraphQL thread id T1",
        ):
            self.assertIn(needle, out)
        self.assertNotIn("(branch", dash.thread_job_prompt(URL, None, t))

    def test_prompt_flags_and_control_chars(self):
        t = thread("T1", "a.py", 2, resolved=True, outdated=True,
                   comments=[comment(1, "bob", "\x1b[31mred")])
        out = dash.thread_job_prompt(URL, None, t)
        self.assertIn("(resolved) (outdated)", out)
        self.assertNotIn("\x1b", out)


class ReplyTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)
        self.d = base.make_dash(dash.TAB_PRS)
        self.d._draw_pr_diff = mock.Mock()
        lines = dash.parse_unified_diff(SAMPLE_DIFF)
        data = review_data(sample_threads())
        anchors, unplaced = dash.anchor_review_threads(lines, data.threads)
        rows = dash.pr_review_rows(lines, anchors, unplaced, set(), 100, NOW)
        self.st = dash.SimpleNamespace(
            url=URL, owner="my-org", repo="my-backend", number=5, diff_lines=lines,
            data=data, anchors=anchors, unplaced=unplaced, expanded=set(), rows=rows,
            wrapped_w=100, scroll=0,
            cursor=next(i for i, r in enumerate(rows) if r.is_header), reseat=None,
            loading=False, diff_failed=False,
        )

    def reply(self, edits, post):
        seen = []

        def edit(label, **kw):
            seen.append((label, kw, self.d._editor_backdrop))
            return next(edits)

        self.d._edit_text = edit
        with mock.patch.object(dash, "post_pr_review_reply", post):
            self.d._pr_diff_reply(self.st)
        return seen

    def test_post_ok(self):
        new = comment(9, "me", "LGTM")
        post = mock.Mock(return_value=(new, ""))
        seen = self.reply(iter(["LGTM"]), post)
        post.assert_called_once_with("my-org", "my-backend", 5, 1, "LGTM")
        self.assertEqual(seen[0][0], "Reply to bob on a.py:2")
        self.assertFalse(seen[0][1]["allow_images"])
        self.assertTrue(seen[0][1]["multiline"])
        self.assertIsNotNone(seen[0][2])
        self.assertEqual(self.st.data.threads[0].comments[-1], new)
        self.assertEqual(len(self.st.data.threads[0].comments), 3)
        self.assertIn("T1", self.st.expanded)
        self.assertEqual(self.st.reseat, "T1")
        self.assertEqual(self.st.wrapped_w, -1)
        self.assertEqual(self.d.flash_msg, "Reply posted")
        self.assertIsNone(self.d._editor_backdrop)

    def test_label_without_line(self):
        self.st.data = review_data([thread("T1", "a.py", None)])
        seen = self.reply(iter([None]), mock.Mock())
        self.assertEqual(seen[0][0], "Reply to bob on a.py")

    def test_discard(self):
        post = mock.Mock()
        self.reply(iter([None]), post)
        post.assert_not_called()
        self.assertEqual(len(self.st.data.threads[0].comments), 2)
        self.assertIsNone(self.d._editor_backdrop)

    def test_error_reopens_with_initial(self):
        post = mock.Mock(side_effect=[(None, "HTTP 422"), (comment(9), "")])
        seen = self.reply(iter(["LGTM", "LGTM"]), post)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0][1]["initial"], "")
        self.assertEqual(seen[1][1]["initial"], "LGTM")
        self.assertEqual(len(self.st.data.threads[0].comments), 3)

    def test_error_flash_then_discard(self):
        post = mock.Mock(return_value=(None, "HTTP 422"))
        self.reply(iter(["LGTM", None]), post)
        self.assertEqual(self.d.flash_msg, "gh: HTTP 422")
        self.assertEqual(len(self.st.data.threads[0].comments), 2)

    def test_backdrop_cleared_on_exception(self):
        self.d._edit_text = mock.Mock(side_effect=RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            self.d._pr_diff_reply(self.st)
        self.assertIsNone(self.d._editor_backdrop)

    def test_backdrop_draws_modal(self):
        def edit(label, **kw):
            self.d.scr.getmaxyx.return_value = (40, 120)
            self.d._editor_backdrop(flush=False)
            return None

        self.d._edit_text = edit
        self.d._pr_diff_reply(self.st)
        self.d._draw_pr_diff.assert_called_once_with(self.st, 40, 120, flush=False)


if __name__ == "__main__":
    unittest.main()
