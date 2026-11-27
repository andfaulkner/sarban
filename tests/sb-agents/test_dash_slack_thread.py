#!/usr/bin/env python3
"""Unit tests for the PRs tab Slack thread modal and reply box.

Slack is never contacted: fetch / post / token helpers are patched.

Run directly:  python3 tests/sb-agents/test_dash_slack_thread.py
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_prs as base  # noqa: E402

dash = base.dash

PERMALINK = "https://example.slack.com/archives/C0123ABCD/p1712345678123456"
THREAD_TS = "1712345678.123456"
ENTER = 13


def setUpModule():
    base.setUpModule()


def tearDownModule():
    base.tearDownModule()


def pr_row(number=5, permalink=PERMALINK, **kw):
    row = base.make_pr(number, **kw)
    row["kind"] = dash.ROW_PR
    row["slack_channel"] = "eng-reviews"
    if permalink:
        row["slack_permalink"] = permalink
    return row


def msgs():
    return [
        {"user": "U1", "text": "Please review <@U2>", "ts": "1712345678.123456"},
        {"user": "U2", "text": "on it", "ts": "1712345700.000000"},
    ]


class ThreadRefTests(unittest.TestCase):
    def test_from_permalink(self):
        self.assertEqual(
            dash.slack_thread_ref({"slack_permalink": PERMALINK}),
            ("C0123ABCD", THREAD_TS),
        )

    def test_slack_ts_preferred(self):
        pr = {"slack_permalink": PERMALINK, "slack_ts": "1712345678.999999"}
        self.assertEqual(dash.slack_thread_ref(pr)[1], "1712345678.999999")

    def test_missing_or_junk(self):
        self.assertIsNone(dash.slack_thread_ref({}))
        self.assertIsNone(dash.slack_thread_ref({"slack_permalink": "https://x/y"}))


class TextToPlainTests(unittest.TestCase):
    def test_tokens(self):
        text = (
            "<@U1> see <https://github.com/x/y/pull/1|PR> &amp; <#C9|general> "
            "<!here> <!subteam^S1|@sre>"
        )
        self.assertEqual(
            dash.slack_text_to_plain(text, {"U1": "alice"}),
            "@alice see PR (https://github.com/x/y/pull/1) & #general @here @sre",
        )

    def test_unknown_user_and_bare_forms(self):
        self.assertEqual(dash.slack_text_to_plain("<@U2>", {}), "@U2")
        self.assertEqual(dash.slack_text_to_plain("<#C1> <http://a.b>", {}), "#C1 http://a.b")
        self.assertEqual(dash.slack_text_to_plain("<!subteam^S1>", {}), "@group")
        self.assertEqual(dash.slack_text_to_plain("a &lt;b&gt;", {}), "a <b>")


class FetchThreadTests(unittest.TestCase):
    def test_pages_are_joined_and_sorted(self):
        calls = []

        def api_get(method, params, token):
            calls.append((method, dict(params), token))
            if "cursor" not in params:
                return {
                    "ok": True, "has_more": True,
                    "messages": [{"ts": "3.0"}, {"ts": "1.0"}],
                    "response_metadata": {"next_cursor": "c2"},
                }
            return {"ok": True, "messages": [{"ts": "2.0"}]}

        out, err = dash.fetch_slack_thread("C1", "1.0", "tok", api_get=api_get)
        self.assertEqual(err, "")
        self.assertEqual([m["ts"] for m in out], ["1.0", "2.0", "3.0"])
        self.assertEqual(calls[0][0], "conversations.replies")
        self.assertEqual(calls[0][1]["channel"], "C1")
        self.assertEqual(calls[0][1]["ts"], "1.0")
        self.assertEqual(calls[1][1]["cursor"], "c2")

    def test_not_ok(self):
        out, err = dash.fetch_slack_thread(
            "C1", "1.0", "t", api_get=lambda *a: {"ok": False, "error": "not_in_channel"}
        )
        self.assertEqual((out, err), ([], "not_in_channel"))

    def test_exception(self):
        def boom(*a):
            raise OSError("down")

        out, err = dash.fetch_slack_thread("C1", "1.0", "t", api_get=boom)
        self.assertEqual(out, [])
        self.assertIn("down", err)


class UserNamesTests(unittest.TestCase):
    def test_cache_and_fallback(self):
        cache = {"U1": "alice"}
        calls = []

        def api_get(method, params, token):
            calls.append(params["user"])
            if params["user"] == "U3":
                raise OSError("x")
            if params["user"] == "U4":
                return {"ok": False}
            return {"ok": True, "user": {"name": "bob", "profile": {"display_name": "Bobby"}}}

        out = dash.slack_user_names(["U1", "U2", "U3", "U4"], "t", cache, api_get=api_get)
        self.assertEqual(out, {"U1": "alice", "U2": "Bobby", "U3": "U3", "U4": "U4"})
        self.assertEqual(calls, ["U2", "U3", "U4"])
        self.assertEqual(cache["U2"], "Bobby")


class ThreadLinesTests(unittest.TestCase):
    def test_lines(self):
        messages = [
            {"user": "U1", "text": "hello " * 20, "ts": "100.0",
             "reactions": [{"name": "eyes", "count": 2}, {"name": "+1", "count": 1}]},
            {"username": "ci-bot", "text": "built", "ts": "160.0",
             "files": [{"name": "log.txt"}]},
        ]
        lines = dash.slack_thread_lines(messages, {"U1": "alice"}, 30, 160.0)
        head = lines[0][0]
        self.assertEqual(head[0][1], "emphasis")
        self.assertTrue(head[0][0].startswith("alice · "))
        bodies = [seg[1][0] for seg, _ in lines if len(seg) == 2 and seg[1][1] == ""]
        self.assertGreater(len(bodies), 1)
        self.assertTrue(all(dash.display_width(b) <= 28 for b in bodies))
        muted = [seg[1][0] for seg, _ in lines if len(seg) == 2 and seg[1][1] == "muted"]
        self.assertIn(":eyes: 2  :+1: 1", muted)
        self.assertIn("[file: log.txt]", muted)
        self.assertTrue(any(seg[0][0].startswith("ci-bot · ") for seg, _ in lines))

    def test_empty(self):
        self.assertEqual(
            dash.slack_thread_lines([], {}, 40, 0), [([("(no messages)", "muted")], 0)]
        )


class ButtonSpanTests(unittest.TestCase):
    def test_span(self):
        row = pr_row()
        parts = dash.pr_row_parts(row, 120)
        x0 = sum(dash.display_width(p) for p in parts[:-1])
        self.assertEqual(dash.pr_thread_button_span(row, 120), (x0, x0 + 2))

    def test_none(self):
        self.assertIsNone(dash.pr_thread_button_span(pr_row(permalink=""), 120))
        job_row = {**pr_row(), "kind": dash.ROW_PR_JOB}
        self.assertIsNone(dash.pr_thread_button_span(job_row, 120))


class ActionEntryTests(unittest.TestCase):
    def test_pr_entries(self):
        e = dash.pr_action_entries(pr_row(), [pr_row()])
        self.assertIn(
            ("View Slack thread & reply…", "v", "_action_pr_thread", ()), e
        )
        e = dash.pr_action_entries(pr_row(permalink=""), [pr_row(permalink="")])
        self.assertNotIn("_action_pr_thread", [x[2] for x in e])

    def test_job_row_entries(self):
        e = dash.pr_action_entries({"kind": dash.ROW_PR_JOB}, [])
        self.assertIn(
            "View the PR's Slack thread & reply…", [x[0] for x in e]
        )


class KeyAndActionTests(unittest.TestCase):
    def make(self, row):
        d = base.make_dash(dash.TAB_PRS)
        d.rows = [row]
        return d

    def test_v_routes(self):
        d = self.make(pr_row())
        with mock.patch.object(d, "_action_pr_thread") as thread, \
                mock.patch.object(d, "_peek_pr_job") as peek:
            d._handle_prs_key(ord("v"))
        thread.assert_called_once_with()
        peek.assert_not_called()
        d = self.make({"kind": dash.ROW_PR_JOB, "id": "j", "job_id": "j", "pr_url": "u"})
        with mock.patch.object(d, "_action_pr_thread") as thread, \
                mock.patch.object(d, "_peek_pr_job") as peek:
            d._handle_prs_key(ord("v"))
        peek.assert_called_once_with()
        thread.assert_not_called()

    def test_no_thread(self):
        d = self.make(pr_row(permalink=""))
        with mock.patch.object(d, "_slack_thread_modal") as modal:
            d._action_pr_thread()
        self.assertEqual(d.flash_msg, "No Slack thread known for this PR")
        modal.assert_not_called()

    def test_token_error_then_open(self):
        row = pr_row()
        d = self.make(row)
        with mock.patch.object(d, "_slack_thread_modal") as modal:
            with mock.patch.object(dash, "slack_token", return_value=("", "nope")):
                d._action_pr_thread()
            self.assertEqual(d.flash_msg, "nope")
            modal.assert_not_called()
            with mock.patch.object(dash, "slack_token", return_value=("tok", "")):
                d._action_pr_thread()
        modal.assert_called_once_with(row, "C0123ABCD", THREAD_TS, "tok")

    def test_job_row_resolves_parent_pr(self):
        row = pr_row()
        job_row = {"kind": dash.ROW_PR_JOB, "id": "j", "job_id": "j", "pr_url": row["url"]}
        d = self.make(row)
        d.rows = [row, job_row]
        d.cursor = 1
        with mock.patch.object(d, "_slack_thread_modal") as modal, \
                mock.patch.object(dash, "slack_token", return_value=("tok", "")):
            d._action_pr_thread()
        modal.assert_called_once_with(row, "C0123ABCD", THREAD_TS, "tok")


class ModalTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)
        self.row = pr_row()
        self.d = base.make_dash(dash.TAB_PRS)
        self.d._read_escape_seq = lambda: ""
        self.d._disable_mouse = mock.Mock()
        self.d._enable_mouse = mock.Mock()

    def run_modal(self, keys, fetch=None):
        it = iter(keys)
        self.d._getch = lambda: next(it)
        fetch = fetch or mock.Mock(return_value=(msgs(), ""))
        with mock.patch.object(dash, "fetch_slack_thread", fetch), \
                mock.patch.object(
                    dash, "slack_user_names",
                    side_effect=lambda ids, t, c: {i: i.lower() for i in ids},
                ):
            self.d._slack_thread_modal(self.row, "C0123ABCD", THREAD_TS, "tok")
        return fetch

    def drawn(self):
        return "".join(str(c.args[2]) for c in self.d.scr.addnstr.call_args_list)

    def test_quit_and_mouse_toggle(self):
        self.run_modal([ord("q")])
        self.d._disable_mouse.assert_called_once()
        self.d._enable_mouse.assert_called_once()
        self.assertEqual(self.d.scr.refresh.call_count, 1)

    def test_frame_text(self):
        self.run_modal([ord("q")])
        out = self.drawn()
        for needle in ("💬 my-backend#5", "Reply", "Type a reply", "r=refresh", "u1 · ", "@u2"):
            self.assertIn(needle, out)

    def test_reply_box_borders_line_up(self):
        self.run_modal([ord("q")])
        h, w = self.d.scr.getmaxyx()
        by_row = {}
        for c in self.d.scr.addnstr.call_args_list:
            y, x, text = c.args[0], c.args[1], str(c.args[2])
            by_row[y] = max(by_row.get(y, 0), x + dash.display_width(text))
        self.assertEqual(by_row[h - 4], w - 1)
        self.assertEqual(by_row[h - 3], w - 1)
        self.assertEqual(by_row[h - 2], w - 1)

    def test_open_refresh_copy(self):
        with mock.patch.object(dash, "open_urls") as op, \
                mock.patch.object(dash, "_copy_to_clipboard", return_value=True):
            fetch = self.run_modal([ord("o"), ord("r"), ord("y"), ord("q")])
        op.assert_called_once_with([PERMALINK])
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(self.d.flash_msg, "Copied Slack link")

    def test_fetch_error_keeps_messages(self):
        fetch = mock.Mock(side_effect=[(msgs(), ""), ([], "ratelimited")])
        self.run_modal([ord("r"), ord("q")], fetch=fetch)
        self.assertEqual(self.d.flash_msg, "slack: ratelimited")
        self.assertIn("u1 · ", self.drawn())

    def test_flash_shows_on_rule_row_until_next_key(self):
        fetch = mock.Mock(return_value=([], "invalid_auth"))
        self.run_modal([ord("j"), ord("q")], fetch=fetch)
        row1 = [str(c.args[2]) for c in self.d.scr.addnstr.call_args_list if c.args[0] == 1]
        self.assertEqual(len(row1), 2)
        self.assertIn("slack: invalid_auth", row1[0])
        self.assertTrue(row1[1].startswith("─"))
        self.assertEqual(self.d.flash_msg, "")

    def test_enter_and_a_open_reply(self):
        for key in (ENTER, ord("a")):
            with mock.patch.object(self.d, "_slack_thread_reply") as reply:
                self.run_modal([key, ord("q")])
            reply.assert_called_once()


class ReplyTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)
        self.d = base.make_dash(dash.TAB_PRS)
        self.st = dash.SimpleNamespace(
            pr=pr_row(), channel_id="C0123ABCD", ts=THREAD_TS, channel="eng-reviews",
            messages=msgs(), names={}, lines=[], wrapped_w=5, scroll=0, follow_end=False,
        )
        self.d._slack_user_names = {}

    def reply(self, edits, post):
        seen = []

        def edit(label, **kw):
            seen.append((label, kw, self.d._editor_backdrop))
            return next(edits)

        self.d._edit_text = edit
        with mock.patch.object(dash, "slack_api_post", post), \
                mock.patch.object(dash, "slack_user_names", return_value={}):
            self.d._slack_thread_reply(self.st, "tok")
        return seen

    def test_post_ok(self):
        post = mock.Mock(return_value={
            "ok": True, "message": {"user": "U1", "text": "LGTM", "ts": "1.2"},
        })
        seen = self.reply(iter(["LGTM"]), post)
        post.assert_called_once_with(
            "chat.postMessage",
            {"channel": "C0123ABCD", "thread_ts": THREAD_TS, "text": "LGTM"},
            "tok",
        )
        self.assertEqual(len(self.st.messages), 3)
        self.assertTrue(self.d.flash_msg.startswith("Reply posted"))
        self.assertTrue(self.st.follow_end)
        self.assertEqual(self.st.wrapped_w, -1)
        self.assertIsNotNone(seen[0][2])
        self.assertIsNone(self.d._editor_backdrop)

    def test_discard(self):
        post = mock.Mock()
        self.reply(iter([None]), post)
        post.assert_not_called()
        self.assertEqual(len(self.st.messages), 2)
        self.assertIsNone(self.d._editor_backdrop)

    def test_missing_scope_reopens_editor(self):
        post = mock.Mock(side_effect=[{"ok": False, "error": "missing_scope"}, {"ok": True}])
        seen = self.reply(iter(["LGTM", None]), post)
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[1][1]["initial"], "LGTM")
        self.assertIn("chat:write", self.d.flash_msg)

    def test_other_error_and_exception(self):
        post = mock.Mock(side_effect=[
            {"ok": False, "error": "channel_not_found"}, OSError("down"), {"ok": True},
        ])
        seen = self.reply(iter(["x", "x", "x"]), post)
        self.assertEqual(len(seen), 3)
        self.assertEqual(len(self.st.messages), 3)
        self.assertEqual(self.st.messages[-1]["text"], "x")

    def test_backdrop_cleared_on_editor_exception(self):
        self.d._edit_text = mock.Mock(side_effect=RuntimeError("boom"))
        with self.assertRaises(RuntimeError):
            self.d._slack_thread_reply(self.st, "tok")
        self.assertIsNone(self.d._editor_backdrop)


class DrawEditorBackdropTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(dash.curses, "color_pair", return_value=0)
        p.start()
        self.addCleanup(p.stop)

    def shell(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.MagicMock()
        d.scr.getmaxyx.return_value = (40, 120)
        d.draw = mock.Mock()
        d._safe_addstr = lambda *a, **k: None
        d._editor_width = lambda: 100
        d._arg_hint_ghost = lambda buf: ""
        d._ac = None
        return d

    def test_backdrop_used_when_set(self):
        d = self.shell()
        d._editor_backdrop = mock.Mock()
        d._draw_editor("Reply", "hi", 2, False, "hint")
        d._editor_backdrop.assert_called_once_with(flush=False)
        d.draw.assert_not_called()

    def test_draw_used_otherwise(self):
        d = self.shell()
        d._draw_editor("Reply", "hi", 2, False, "hint")
        d.draw.assert_called_once_with(flush=False)


class MouseTests(unittest.TestCase):
    def shell(self):
        row = pr_row()
        d = base.make_dash(dash.TAB_PRS)
        d.rows = [row]
        d._layout = lambda: dash.PLAIN_LAYOUT
        d._row_height = lambda ri, w: 1
        d._keylog = lambda *a, **k: None
        return d, row

    def test_button_vs_row_click(self):
        d, row = self.shell()
        x0, x1 = dash.pr_thread_button_span(row, 120)
        click = dash.curses.BUTTON1_CLICKED
        y = dash.PLAIN_LAYOUT.rows_y
        with mock.patch.object(d, "_action_pr_thread") as thread, \
                mock.patch.object(d, "_action_pr_open") as opened:
            d._on_mouse(x0, y, click)
            d._on_mouse(x1 - 1, y, click)
            self.assertEqual(thread.call_count, 2)
            opened.assert_not_called()
            d._on_mouse(x1, y, click)
            d._on_mouse(0, y, click)
        self.assertEqual(thread.call_count, 2)
        self.assertEqual(opened.call_count, 2)


if __name__ == "__main__":
    unittest.main()
