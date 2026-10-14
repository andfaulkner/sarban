#!/usr/bin/env python3
"""Unit tests for the Jira tab's ticket detail modal (field editing, one PUT per save).

Every request goes to the in-process FakeJira; nothing touches the network.

Run directly:  python3 tests/cb-agents/test_dash_jira_modal.py
"""

import curses
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fake_jira  # noqa: E402
import test_dash_jira as base  # noqa: E402
import test_dash_jira_change as change  # noqa: E402
import test_dash_jira_edit as edit  # noqa: E402

dash = base.dash
_jira = base._jira
drive = edit.drive
drawn = edit.drawn
calls = change.calls
bodies = change.bodies

ESC, ENTER, CTRL_S, SPACE = 27, 10, 19, ord(" ")
DOWN, UP, LEFT, RIGHT = curses.KEY_DOWN, curses.KEY_UP, curses.KEY_LEFT, curses.KEY_RIGHT
PAYM2 = "/rest/api/2/issue/PAYM-2"
SPRINT = [{"id": 1, "name": "PAYM 2026-20", "state": "active"}]
QC_THIRD = "12401"
DESCS = _jira.editable_fields(fake_jira.default_editmeta())
IDX = {d["id"]: i for i, d in enumerate(DESCS)}
CF_RED, CF_FLAGGED = "customfield_12525", "customfield_10100"
CF_RESP, CF_POINTS, CF_QC = "customfield_11813", "customfield_10102", "customfield_11659"
CF_FF = "customfield_12021"


def setUpModule():
    base.setUpModule()


def tearDownModule():
    for patch in reversed(base._patches):
        patch.stop()


def make(client=True, ghost=False, **descriptions):
    base.TMP.joinpath("prefs.json").unlink(missing_ok=True)
    issues = edit.fresh_issues(**descriptions)
    for raw in issues:
        if raw["key"] == "PAYM-2":
            raw["fields"]["customfield_10105"] = SPRINT
            raw["fields"][CF_RED] = {"id": "13450", "value": "Yes"}
    d = base.make_dash(client=client, issues=issues)
    d.jira_error = ""
    d.confirms = []
    d.confirm_answers = []

    def confirm(title, items, **_):
        d.confirms.append((title, list(items)))
        return d.confirm_answers.pop(0) if d.confirm_answers else True

    d._confirm = confirm
    if ghost:
        d.jira.cache["ghosts"]["PAYM-2"] = {"to": "Bob", "reason": "reassigned"}
        d.jira_ghosts_session.add("PAYM-2")
    d._jira_select_key("PAYM-2")
    return d


def answers(d, items):
    queue = list(items)
    d.prompts = []

    def prompt(title, allow_empty=False, initial=""):
        d.prompts.append((title, initial))
        return queue.pop(0)

    d._input_prompt = prompt


def play(d, keys, entry=None):
    """Replay keys; returns one {y: text} frame per key read (the frame shown before it)."""
    frames = []

    def gen():
        for key in keys:
            frames.append(change.screen_rows(d.scr.addnstr.call_args_list))
            d.scr.addnstr.reset_mock()
            yield key

    drive(d, gen(), entry or (lambda: d._handle_jira_key(ENTER)))
    return frames


def text_of(frame):
    return "\n".join(frame[y] for y in sorted(frame))


def row_with(frame, needle):
    return next((t for t in frame.values() if needle in t), None)


def puts(d):
    return calls(d, "PUT", PAYM2)


def issue_gets(d, key="PAYM-2"):
    return [c for c in d.fake.calls
            if c[0] == "GET" and c[1] == "/rest/api/2/issue/" + key]


def editmeta_gets(d):
    return calls(d, "GET", "/editmeta")


def arm_before(d, keys, marker, status, body):
    for key in keys:
        if key == marker:
            d.fake.fail_next(status, body)
        yield key


def downs(n):
    return [DOWN] * n


def at(d, kind, predicate):
    for y, x0, _x1, k, payload in d.jira_modal_hits:
        if k == kind and predicate(payload):
            return x0, y
    raise AssertionError((kind, d.jira_modal_hits))


def click(kind, predicate):
    return lambda d: at(d, kind, predicate)


def mouse_keys(d, picks):
    queued = []

    def gen():
        for pick in picks:
            if isinstance(pick, int):
                yield pick
                continue
            x, y = pick(d)
            queued.append((0, x, y, 0, curses.BUTTON1_CLICKED))
            yield curses.KEY_MOUSE

    return gen(), mock.patch.object(dash.curses, "getmouse", side_effect=lambda: queued.pop(0))


class OpenTests(unittest.TestCase):
    def test_enter_opens_modal_and_o_opens_browser(self):
        d = make()
        d._jira_modal = mock.Mock()
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._handle_jira_key(ENTER)
            d._jira_modal.assert_called_once_with("PAYM-2")
            opener.assert_not_called()
            d._handle_jira_key(ord("o"))
        d._jira_modal.assert_called_once()
        opener.assert_called_once_with(["https://jira.test/browse/PAYM-2"])

    def test_header_shows_filed_age_and_reporter(self):
        d = make()
        header = play(d, [ESC])[0][0]
        self.assertRegex(header, r"updated (now|\d+[mhd] ago) · filed \d+[mhd] ago by \S+")

    def test_enter_without_ticket_flashes(self):
        d = make()
        d.jira.cache["issues"].clear()
        d._rebuild_rows()
        d._handle_jira_key(ENTER)
        self.assertEqual(d.flash_msg, "Select a ticket first")

    def test_editmeta_cached_per_project_type_and_issue_fetched_with_custom_fields(self):
        d = make()
        play(d, [ESC])
        play(d, [ESC])
        self.assertEqual(len(editmeta_gets(d)), 1)
        gets = issue_gets(d)
        self.assertEqual(len(gets), 2)
        for get in gets:
            self.assertIn(CF_QC, get[2]["fields"])
            self.assertIn(CF_RED, get[2]["fields"])
        self.assertIn("PAYM/Task", d.jira.cache["editmeta"])

    def test_rows(self):
        d = make()
        frame = play(d, [ESC])[0]
        self.assertIn("PAYM-2  Task · Major · In Progress · PAYM 2026-20", frame[0])
        self.assertIn("Summary", row_with(frame, "Summary"))
        self.assertIn("Ticket beta", row_with(frame, "Summary"))
        self.assertIn("[ ] Impediment", row_with(frame, "Flagged"))
        red = row_with(frame, "Red Alert?")
        self.assertIn("(•) Yes", red)
        self.assertIn("( ) No", red)
        self.assertIn("Feature Flag", text_of(frame))
        parent = row_with(frame, "Parent")
        self.assertIn("(read-only)", parent)
        sprint = row_with(frame, "Sprint")
        self.assertIn("PAYM 2026-20", sprint)
        self.assertIn("(edit in browser)", sprint)
        self.assertNotIn("Release Schedule", text_of(frame))
        self.assertNotIn("Issue Type", text_of(frame))
        self.assertIn("Description", text_of(frame))
        self.assertIn("Comments", text_of(frame))
        self.assertIn("(v to load)", text_of(frame))
        self.assertIn("[ Save ]", text_of(frame))
        self.assertTrue(frame[max(frame)].startswith(" ↑↓=field"))


class RowOrderTests(unittest.TestCase):
    def rows(self, d, w=80, expanded=False):
        st = d._jira_modal_open("PAYM-2")
        return d._jira_modal_rows("PAYM-2", st.issue, st.descs, {}, {}, None, expanded, w), st

    def test_fixed_fields_then_description_section_then_custom_fields(self):
        d = make()
        rows, st = self.rows(d)
        names = []
        for r in rows:
            if isinstance(r["field"], int) and DESCS[r["field"]]["name"] not in names[-1:]:
                names.append(DESCS[r["field"]]["name"])
        self.assertEqual(names[:6], ["Summary", "Status", "Assignee", "Priority", "Labels", "Parent"])
        self.assertNotIn("Description", names)
        texts = ["".join(t for t, _ in r["segments"]) for r in rows]
        desc_at = next(i for i, t in enumerate(texts) if t.startswith("Description  (D=edit"))
        first_custom = next(i for i, r in enumerate(rows)
                            if isinstance(r["field"], int) and not DESCS[r["field"]]["fixed"])
        last_fixed = max(i for i, r in enumerate(rows)
                         if isinstance(r["field"], int) and DESCS[r["field"]]["fixed"])
        self.assertLess(last_fixed, desc_at)
        self.assertLess(desc_at, first_custom)
        self.assertEqual(rows[-1]["field"], "save")

    def test_description_text_is_not_a_form_row(self):
        d = make(**{"PAYM-2": "h2. Background\nbody text"})
        rows, _ = self.rows(d)
        form = ["".join(t for t, _ in r["segments"]) for r in rows if r["field"] is not None]
        self.assertFalse(any("h2." in t for t in form))
        self.assertTrue(any("Background" in "".join(t for t, _ in r["segments"]) for r in rows))

    def test_description_header_is_on_screen_at_80x24(self):
        d = make()
        frame = play(d, [ESC])[0]
        y = next(y for y, t in frame.items() if t.startswith("Description  (D=edit"))
        self.assertTrue(2 <= y <= 12, y)


class EditTests(unittest.TestCase):
    def test_stage_everything_then_one_put(self):
        d = make()
        answers(d, ["New summary", "urgent, new-label", "payments.foo"])
        keys = (
            [ENTER] + downs(3) + [RIGHT] + [DOWN, ENTER] + [DOWN, DOWN, SPACE]
            + [DOWN, RIGHT, RIGHT, SPACE] + [DOWN, RIGHT] + [DOWN, DOWN, ENTER]
            + [CTRL_S, ESC]
        )
        before_save = keys.index(CTRL_S)
        frames = play(d, keys)
        self.assertIn("7 unsaved", frames[before_save][0])
        starred = [t for t in frames[before_save].values() if t.startswith("*")]
        self.assertEqual(len(starred), 7)
        self.assertEqual(len(puts(d)), 1)
        self.assertEqual(bodies(d, "PUT", PAYM2), [{
            "fields": {
                "summary": "New summary",
                "priority": {"name": "Standard"},
                CF_FLAGGED: [{"id": "10000"}],
                CF_QC: [{"id": QC_THIRD}],
                CF_RED: {"id": "13451"},
                CF_FF: "payments.foo",
            },
            "update": {"labels": [{"add": "new-label"}]},
        }])
        put_at = d.fake.calls.index(puts(d)[0])
        self.assertTrue(any(c in issue_gets(d) for c in d.fake.calls[put_at + 1:]))
        self.assertEqual(d.jira.cache["issues"]["PAYM-2"]["summary"], "New summary")
        self.assertEqual(
            d.flashes[-1],
            "Saved Summary, Priority, Labels, Flagged, Quality Check, Red Alert?, Feature Flag",
        )
        self.assertEqual(d.confirms, [])
        self.assertNotIn("unsaved", frames[-1][0])

    def test_labels_add_and_remove(self):
        d = make()
        answers(d, ["other, new"])
        play(d, downs(4) + [ENTER, CTRL_S, ESC])
        self.assertEqual(d.prompts[0][1], "urgent")
        self.assertEqual(bodies(d, "PUT", PAYM2), [{
            "update": {"labels": [{"add": "other"}, {"add": "new"}, {"remove": "urgent"}]},
        }])

    def test_toggle_twice_leaves_nothing_pending(self):
        d = make()
        frames = play(d, downs(6) + [SPACE, SPACE, ESC])
        self.assertIn("unsaved", frames[7][0])
        self.assertNotIn("unsaved", frames[8][0])
        self.assertEqual(d.confirms, [])
        self.assertEqual(puts(d), [])

    def test_escape_with_pending_asks_and_can_stay(self):
        d = make()
        d.confirm_answers = [False]
        frames = play(d, downs(6) + [SPACE, ESC, SPACE, ESC])
        self.assertEqual(d.confirms, [("Discard 1 unsaved change?", ["Flagged"])])
        self.assertIn("1 unsaved", frames[8][0])
        self.assertNotIn("unsaved", frames[9][0])

    def test_escape_confirmed_discards_without_put(self):
        d = make()
        play(d, downs(6) + [SPACE, ESC])
        self.assertEqual(len(d.confirms), 1)
        self.assertEqual(puts(d), [])

    def test_readonly_rows_flash(self):
        d = make()
        frames = play(d, downs(5) + [ENTER, ESC])
        self.assertEqual(d.flashes[-1], "Parent is read-only")
        d = make()
        play(d, [dash.curses.KEY_END, UP, ENTER, ESC])
        self.assertEqual(d.flashes[-1], "Sprint: edit in browser")
        self.assertEqual(puts(d), [])

    def test_story_points_not_a_number_then_number(self):
        d = make()
        answers(d, ["abc"])
        frames = play(d, downs(11) + [ENTER, ESC])
        self.assertEqual(d.flashes[-1], "Story Points: not a number")
        self.assertNotIn("unsaved", frames[-1][0])
        d = make()
        answers(d, ["5"])
        play(d, downs(11) + [ENTER, CTRL_S, ESC])
        self.assertEqual(bodies(d, "PUT", PAYM2), [{"fields": {CF_POINTS: 5}}])

    def test_blank_summary_is_refused(self):
        d = make()
        answers(d, ["   "])
        frames = play(d, [ENTER, ESC])
        self.assertEqual(d.flashes[-1], "Summary is required")
        self.assertNotIn("unsaved", frames[-1][0])

    def test_responsibility_picker(self):
        d = make()
        keys = downs(9) + [ENTER, DOWN, ENTER, CTRL_S, ESC]
        frames = play(d, keys)
        self.assertIn("Responsibility — PAYM-2", text_of(frames[11]))
        self.assertEqual(bodies(d, "PUT", PAYM2), [{"fields": {CF_RESP: {"id": "12587"}}}])

    def test_nothing_to_save(self):
        d = make()
        play(d, [CTRL_S, ESC])
        self.assertEqual(d.flashes[-1], "Nothing to save")
        self.assertEqual(puts(d), [])

    def test_400_naming_a_field_refreshes_editmeta_and_keeps_pending(self):
        d = make()
        keys = downs(8) + [RIGHT, CTRL_S, ESC]
        body = {"errorMessages": [], "errors": {CF_RED: "Option id 'x' is not valid"}}
        frames = play(d, arm_before(d, keys, CTRL_S, 400, body))
        self.assertEqual(len(editmeta_gets(d)), 2)
        self.assertEqual(d.flashes[-1], "jira: Red Alert?: Option id 'x' is not valid")
        self.assertIn("1 unsaved", frames[-1][0])
        self.assertTrue(row_with(frames[-1], "Red Alert?").startswith("*"))
        self.assertEqual(len(d.confirms), 1)

    def test_other_failure_keeps_modal_open(self):
        d = make()
        keys = downs(6) + [SPACE, CTRL_S, ESC]
        frames = play(d, arm_before(d, keys, CTRL_S, 409, {"errorMessages": ["conflict"]}))
        self.assertEqual(d.flashes[-1], "jira: conflict")
        self.assertIn("1 unsaved", frames[-1][0])
        self.assertEqual(len(editmeta_gets(d)), 1)


class NavigationTests(unittest.TestCase):
    def test_brackets_move_between_cards(self):
        d = make()
        frames = play(d, [ord("]"), ord("["), ord("["), ESC])
        self.assertIn("PAYM-3", frames[1][0])
        self.assertIn("PAYM-2", frames[2][0])
        self.assertIn("PAYM-2", frames[3][0])
        self.assertEqual(len(issue_gets(d, "PAYM-3")), 1)
        self.assertEqual(len(issue_gets(d, "PAYM-2")), 2)
        self.assertEqual(d._jira_cursor_key(), "PAYM-2")

    def test_bracket_with_pending_asks_first(self):
        d = make()
        frames = play(d, downs(6) + [SPACE, ord("]"), ESC])
        self.assertEqual(d.confirms, [("Discard 1 unsaved change?", ["Flagged"])])
        self.assertIn("PAYM-3", frames[-1][0])

    def test_bracket_declined_stays(self):
        d = make()
        d.confirm_answers = [False]
        frames = play(d, downs(6) + [SPACE, ord("]"), SPACE, ESC])
        self.assertIn("PAYM-2", frames[-1][0])
        self.assertEqual(len(issue_gets(d, "PAYM-3")), 0)


class PhaseThreeTests(unittest.TestCase):
    def test_status_menu_inside_modal(self):
        d = make()
        d.selected = {"PAYM-3", "PAYM-4"}
        frames = play(d, [ord("s"), ENTER, ESC])
        self.assertIn("Move PAYM-2 (In Progress) →", text_of(frames[1]))
        self.assertEqual(bodies(d, "POST", "/transitions"), [{"transition": {"id": "91"}}])
        self.assertEqual(calls(d, "POST", "PAYM-3"), [])
        self.assertIn("In Review", frames[2][0])
        self.assertEqual(d.selected, {"PAYM-3", "PAYM-4"})

    def test_assign_to_unassigned_makes_ghost_and_blocks_edits(self):
        d = make()
        frames = play(d, [ord("a"), DOWN, ENTER] + downs(6) + [SPACE, ESC])
        self.assertEqual(bodies(d, "PUT", "/assignee"), [{"accountId": None}])
        self.assertIn("Unassigned", row_with(frames[3], "Assignee"))
        self.assertEqual(d.flashes[-1], "Ghost tickets are read-only (o/y/Y only)")
        self.assertNotIn("unsaved", frames[-1][0])

    def test_assign_to_me_key(self):
        d = make()
        d.jira.cache["issues"]["PAYM-2"]["assignee"] = dict(fake_jira.OTHER)
        d.fake.issues[1]["fields"]["assignee"] = dict(fake_jira.OTHER)
        d._rebuild_rows()
        d._jira_select_key("PAYM-2")
        play(d, [ord("A"), ESC])
        self.assertEqual(bodies(d, "PUT", "/assignee"), [{"accountId": fake_jira.ME["accountId"]}])

    def test_description_editor_from_modal(self):
        d = make()
        d._edit_text = lambda *a, **k: "new text"
        frames = play(d, [ord("D"), ESC])
        self.assertEqual(bodies(d, "PUT", PAYM2), [{"fields": {"description": "new text"}}])
        self.assertIn("new text", text_of(frames[1]))


class ClickTests(unittest.TestCase):
    def test_click_map(self):
        d = make()
        picks = [
            click("box", lambda p: p == (IDX[CF_FLAGGED], 0)),
            click("box", lambda p: p == (IDX[CF_RED], 1)),
            click("field", lambda p: p == IDX["status"]),
            ESC,
            click("save", lambda p: True),
            ESC,
        ]
        keys, patched = mouse_keys(d, picks)
        with patched:
            frames = play(d, keys)
        self.assertIn("Move PAYM-2", text_of(frames[3]))
        self.assertIn("[x] Impediment", row_with(frames[2], "Flagged"))
        self.assertIn("(•) No", row_with(frames[2], "Red Alert?"))
        self.assertEqual(bodies(d, "PUT", PAYM2), [{
            "fields": {CF_FLAGGED: [{"id": "10000"}], CF_RED: {"id": "13451"}},
        }])
        self.assertEqual(d.confirms, [])


class GuardTests(unittest.TestCase):
    def test_ghost_ticket_is_read_only(self):
        d = make(ghost=True)
        frames = play(d, downs(6) + [SPACE, ESC])
        self.assertEqual(d.flashes[-1], "Ghost tickets are read-only (o/y/Y only)")
        self.assertNotIn("unsaved", frames[-1][0])
        self.assertIn("Flagged", text_of(frames[0]))

    def test_no_client_shows_fixed_rows_and_credentials_hint(self):
        d = make(client=False)
        hint = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
        frames = play(d, [ENTER, ESC])
        self.assertNotIn("Flagged", text_of(frames[0]))
        self.assertIn("Priority", text_of(frames[0]))
        self.assertEqual(d.flashes[-1], hint)
        d = make(client=False)
        play(d, downs(3) + [SPACE, ESC])
        self.assertEqual(d.flashes[-1], hint)
        self.assertEqual(d.fake.calls, [])

    def test_editmeta_failure_falls_back_to_fixed_rows(self):
        d = make()
        d.fake.fail_next(500, {"errorMessages": ["boom"]})
        frames = play(d, [ESC])
        self.assertEqual(d.flashes[0], "jira: boom")
        self.assertNotIn("Flagged", text_of(frames[0]))
        self.assertIn("Summary", text_of(frames[0]))


class ViewTests(unittest.TestCase):
    def test_e_expands_long_description(self):
        text = "\n".join("line%d" % i for i in range(10))
        d = make(**{"PAYM-2": text})
        frames = play(d, [ord("e"), ESC])
        self.assertIn("… (e to expand)", text_of(frames[0]))
        self.assertIn("line5", text_of(frames[0]))
        self.assertNotIn("line9", text_of(frames[0]))
        self.assertIn("line9", text_of(frames[1]))
        self.assertNotIn("(e to expand)", text_of(frames[1]))

    def test_copy_open_comments(self):
        d = make()
        d._jira_comments = mock.Mock()
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as copy, \
                mock.patch.object(dash, "open_urls", return_value=1) as opener:
            play(d, [ord("y"), ord("o"), ord("v"), ESC])
        copy.assert_called_once_with("PAYM-2")
        opener.assert_called_once_with(["https://jira.test/browse/PAYM-2"])
        d._jira_comments.assert_called_once_with("PAYM-2")

    def test_cached_comments_are_shown_without_fetching(self):
        d = make()
        d.jira.cache["comments"]["PAYM-2"] = {
            "fetched_at": _jira.iso_utc(0),
            "items": [{"id": "1", "author": fake_jira.OTHER, "body": "hello there",
                       "created": "2026-10-07T10:00:00.000+0000"}],
        }
        frames = play(d, [ESC])
        text = text_of(frames[0])
        self.assertIn("Comments (1)", text)
        self.assertIn("Jane Doe ·", text)
        self.assertIn("hello there", text)
        self.assertEqual(calls(d, "GET", "/comment"), [])


if __name__ == "__main__":
    unittest.main()
