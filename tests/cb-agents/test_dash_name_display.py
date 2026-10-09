#!/usr/bin/env python3
"""Unit tests for the original-prompt view (`i`) and the Name-column
"given name / original prompt" setting in scripts/cb-agents-dash.py.

Run directly:  python3 tests/cb-agents/test_dash_name_display.py
"""

import curses
import importlib.util
import json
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

LONG = " ".join(f"word{i:03d}" for i in range(25))
STORED = "[PSW] Short name that was cut…"
INTENT = "Short name that was cut at creation " + LONG


def _job(jid, name, intent=None, hour=1):
    job = {
        "_id": jid, "name": name, "state": "done",
        "createdAt": f"2026-01-01T0{hour}:00:00Z",
        "updatedAt": f"2026-01-01T0{hour}:00:00Z",
    }
    if intent is not None:
        job["intent"] = intent
    return job


def _rows(jobs, **kw):
    return dash.prepare_rows(
        jobs, {}, set(), groups=[], expanded_groups=set(),
        sort_key="date", **{"group_mode": "none", **kw},
    )


class PromptLabelTests(unittest.TestCase):
    def test_first_line_with_category(self):
        self.assertEqual(
            dash.prompt_label("fix the thing.\nmore", "PSW"),
            "[PSW] Fix the thing",
        )

    def test_intent_prefix_not_doubled(self):
        self.assertEqual(dash.prompt_label("[AIW] do it", "AIW"), "[AIW] Do it")

    def test_blank_intent_has_no_label(self):
        self.assertEqual(dash.prompt_label("   \n", "X"), "")
        self.assertEqual(dash.prompt_label(None, "X"), "")

    def test_no_category_no_prefix(self):
        self.assertEqual(dash.prompt_label("do it"), "Do it")


class TaskPrefixTests(unittest.TestCase):
    """A leading "## Task in " is dropped from every name surface."""

    def test_strip_task_prefix(self):
        strip = dash._helper.strip_task_prefix
        self.assertEqual(strip("## Task in fix the thing"), "In fix the thing")
        self.assertEqual(strip("## Task In `./cb agents`, do it"), "In `./cb agents`, do it")
        self.assertEqual(strip("## Task fix it"), "Fix it")
        self.assertEqual(strip("## Task: fix it"), "Fix it")
        self.assertEqual(strip("## task\nfix it"), "Fix it")
        self.assertEqual(strip("## Task in /Users/me/repo fix it"), "Fix it")
        self.assertEqual(strip("## Task in `repo` fix it"), "Fix it")
        self.assertEqual(strip("  ## Task   fix it"), "Fix it")
        self.assertEqual(strip("[AIW] ## Task fix it"), "[AIW] Fix it")
        self.assertEqual(
            strip("## Task fix it Begin this task now. Do not ask what to work on — the task is above."),
            "Fix it",
        )
        self.assertEqual(strip("## Task"), "")
        self.assertEqual(strip("Task in the middle"), "Task in the middle")
        self.assertEqual(strip("Tasks: do it"), "Tasks: do it")
        self.assertEqual(strip("## Taskmaster"), "## Taskmaster")
        self.assertEqual(strip(""), "")
        self.assertEqual(strip(None), None)

    def test_display_name_strips_prefix(self):
        dn = dash._helper.display_name
        self.assertEqual(dn({"name": "## Task fix it"}, {}), "Fix it")
        self.assertEqual(dn({"name": "## Task In `./cb agents`, go"}, {}), "In `./cb agents`, go")
        self.assertEqual(dn({"name": "x"}, {"displayName": "## Task mine"}), "Mine")

    def test_name_from_prompt_strips_prefix(self):
        self.assertEqual(dash.name_from_prompt("## Task fix it\nmore"), "Fix it")
        self.assertEqual(dash.name_from_prompt("## Task\n\nfix it\nmore"), "Fix it")
        self.assertEqual(
            dash.name_from_prompt(dash._helper.wrap_devin_prompt("In x, fix it")),
            "In x, fix it",
        )

    def test_prompt_label_strips_prefix(self):
        self.assertEqual(
            dash.prompt_label("## Task fix it\nmore", "PSW"), "[PSW] Fix it"
        )

    def test_devin_title_strips_prefix(self):
        self.assertEqual(
            dash._helper.devin_title_from_prompt("## Task fix it\nrest"), "Fix it"
        )

    def test_rows_strip_prefix(self):
        rows = _rows([_job("a", "## Task fix it", "## Task fix it\nmore")])
        self.assertEqual(rows[0]["name"], "Fix it")
        rows = _rows(
            [_job("a", "## Task fix it", "## Task do more\nx")],
            name_display="prompt",
        )
        self.assertEqual(rows[0]["name"], "Do more")


class PrepareRowsTests(unittest.TestCase):
    def test_prompt_mode_relabels_and_keeps_given_name(self):
        rows = _rows([_job("a", STORED, INTENT)], name_display="prompt")
        row = rows[0]
        self.assertEqual(row["name"], "[PSW] " + INTENT)
        self.assertEqual(row["full_name"], row["name"])
        self.assertEqual(row["given_name"], STORED)

    def test_job_without_intent_untouched(self):
        rows = _rows([_job("a", "plain")], name_display="prompt")
        self.assertEqual(rows[0]["name"], "plain")
        self.assertNotIn("given_name", rows[0])

    def test_default_mode_changes_nothing(self):
        rows = _rows([_job("a", STORED, INTENT)])
        self.assertEqual(rows[0]["name"], STORED)
        self.assertNotIn("given_name", rows[0])

    def test_chain_header_untouched_steps_relabelled(self):
        jobs = [
            _job("s1", "[C] My chain [1/2] 1 — step a", "[C] Do alpha\nmore", 1),
            _job("s2", "[C] My chain [2/2] 2 — step b", "[C] Do beta", 2),
        ]
        rows = _rows(
            jobs, group_mode="chain", expanded_chains={"[C] My chain"},
            name_display="prompt",
        )
        headers = [r for r in rows if r["kind"] == dash.ROW_CHAIN_HEADER]
        steps = [r for r in rows if r["kind"] == dash.ROW_CHAIN_STEP]
        self.assertEqual(len(headers), 1)
        self.assertEqual(len(steps), 2)
        self.assertNotIn("given_name", headers[0])
        self.assertEqual(
            sorted(r["name"] for r in steps), ["[C] Do alpha", "[C] Do beta"]
        )
        self.assertTrue(all(r.get("given_name") for r in steps))

    def test_label_equal_to_name_leaves_row_alone(self):
        rows = [{
            "kind": dash.ROW_JOB, "name": "[A] Do it", "full_name": "[A] Do it",
            "intent": "do it", "category": "A",
        }]
        dash.apply_name_display(rows, "prompt")
        self.assertNotIn("given_name", rows[0])
        self.assertEqual(dash.given_name(rows[0]), "[A] Do it")


class FakeDash(dash.Dashboard):
    def __init__(self, rows, keys=(), size=(24, 80)):
        self.scr = mock.Mock()
        self.scr.getmaxyx.return_value = size
        self.rows = rows
        self.cursor = 0
        self.flash_msg = ""
        self.tab = dash.TAB_JOBS
        self._keys = iter(keys)
        self.drawn = []

    def _getch(self):
        return next(self._keys)

    def _real_escape(self):
        return True

    def _disable_mouse(self):
        pass

    def _enable_mouse(self):
        pass

    def _safe_addstr(self, y, x, text, attr=0):
        self.drawn.append((y, x, text))

    def _original_prompt_for_row(self, row):
        return ""


def _row(**kw):
    return {"kind": dash.ROW_JOB, "id": "abcdef1234", "name": "Given", **kw}


def _view(d):
    with mock.patch.object(dash.curses, "color_pair", return_value=0):
        d._action_view_prompt()
    return d


def _first_screen(d):
    """Texts of the first repaint (everything before the second erase)."""
    return [t for _, _, t in d.drawn]


class ViewPromptTests(unittest.TestCase):
    def test_default_leads_with_prompt_then_name(self):
        d = _view(FakeDash([_row(intent="line one\nline two")], [ord("q")]))
        texts = _first_screen(d)
        self.assertLess(texts.index("Original prompt"), texts.index("Name"))
        self.assertIn("  line one", texts)
        self.assertIn("  line two", texts)
        self.assertIn("  Given", texts)
        self.assertTrue(texts[0].startswith(" Original prompt — abcdef12"))

    def test_given_name_leads_when_column_shows_prompts(self):
        row = _row(intent="the prompt", given_name="Real name")
        d = _view(FakeDash([row], [ord("q")]))
        texts = _first_screen(d)
        self.assertLess(texts.index("Name"), texts.index("Original prompt"))
        self.assertIn("  Real name", texts)
        self.assertTrue(texts[0].startswith(" Name — "))

    def test_missing_prompt_placeholder(self):
        d = _view(FakeDash([_row()], [ord("q")]))
        self.assertIn("  (no prompt recorded)", _first_screen(d))

    def test_y_copies_full_prompt_and_flashes(self):
        d = FakeDash([_row(intent="a\nb")], [ord("y")])
        with mock.patch.object(dash, "_copy_to_clipboard", return_value=True) as cp:
            _view(d)
        cp.assert_called_once_with("a\nb")
        self.assertEqual(d.flash_msg, "Copied prompt")

    def test_scrolling_moves_body(self):
        intent = "\n".join(f"line {i}" for i in range(40))
        d = _view(FakeDash(
            [_row(intent=intent)], [curses.KEY_DOWN, ord("q")], size=(12, 80)
        ))
        first_pass, second_pass = [], []
        target = first_pass
        for y, _x, t in d.drawn:
            if y == 0:
                target = second_pass if first_pass and t.startswith(" Orig") and target is first_pass else target
            target.append((y, t))
        body = lambda lst: [t for y, t in lst if y == 2]
        self.assertEqual(body(first_pass)[0], "Original prompt")
        self.assertEqual(body(second_pass)[0], "  line 0")

    def test_esc_closes(self):
        d = FakeDash([_row(intent="x")], [27])
        _view(d)
        self.assertEqual(d.flash_msg, "")

    def test_non_job_row_is_ignored(self):
        d = FakeDash([{"kind": dash.ROW_SEPARATOR, "id": "x", "name": ""}], [])
        _view(d)
        self.assertEqual(d.drawn, [])

    def test_i_key_opens_view_on_jobs_tab(self):
        d = FakeDash([_row()])
        d._action_view_prompt = mock.Mock()
        d._handle_key(ord("i"))
        d._action_view_prompt.assert_called_once_with()


class ActionEntriesTests(unittest.TestCase):
    def _entry(self, row):
        entries = dash.job_action_entries(row, 0)
        return [e for e in entries if e[2] == "_action_view_prompt"]

    def test_plain_row_offers_original_prompt(self):
        (e,) = self._entry(_row(state="running"))
        self.assertEqual((e[0], e[1]), ("View original prompt", "i"))

    def test_relabelled_row_offers_given_name(self):
        (e,) = self._entry(_row(state="running", given_name="G"))
        self.assertEqual((e[0], e[1]), ("View given name", "i"))


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.prefs = Path(self.tmp.name) / "prefs.json"
        patcher = mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def _dash(self, mode="name"):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.name_display = mode
        d.flash_msg = ""
        d._rebuild_rows = mock.Mock()
        return d

    def test_toggle_writes_pref_and_rebuilds(self):
        d = self._dash()
        d._settings_name_display()
        self.assertEqual(d.name_display, "prompt")
        self.assertEqual(json.loads(self.prefs.read_text())["name_display"], "prompt")
        d._rebuild_rows.assert_called_once()
        self.assertEqual(d.flash_msg, "Name column: original prompt")
        d._settings_name_display()
        self.assertEqual(d.name_display, "name")
        self.assertEqual(d.flash_msg, "Name column: given name")

    def test_value_strings(self):
        self.assertEqual(self._dash("name")._settings_name_display_value(), "given name")
        self.assertEqual(
            self._dash("prompt")._settings_name_display_value(), "original prompt"
        )

    def test_load_ignores_garbage(self):
        self.assertEqual(dash._load_name_display({}), "name")
        self.assertEqual(dash._load_name_display({"name_display": 3}), "name")
        self.assertEqual(dash._load_name_display({"name_display": "x"}), "name")
        self.assertEqual(dash._load_name_display({"name_display": "prompt"}), "prompt")


class WriteSideTests(unittest.TestCase):
    RELABELLED = {
        "kind": dash.ROW_JOB, "id": "j1", "name": "[PSW] The prompt line",
        "given_name": "[PSW] Given", "state": "done", "category": "PSW",
        "date_display": "01-01-26", "backend": "claude",
    }

    def test_rename_starts_from_given_name(self):
        d = FakeDash([dict(self.RELABELLED)])
        d._input_prompt = mock.Mock(return_value="")
        d._action_rename()
        self.assertEqual(d._input_prompt.call_args.kwargs["initial"], "[PSW] Given")

    def test_duplicate_prefers_intent(self):
        d = FakeDash([dict(self.RELABELLED, intent="full prompt")])
        d._edit_and_launch = mock.Mock()
        d._action_duplicate()
        self.assertEqual(d._edit_and_launch.call_args.kwargs["initial"], "full prompt")

    def test_claude_archive_uses_given_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            jobs_dir, archive_dir = tmp / "jobs", tmp / "archive"
            (jobs_dir / "j1").mkdir(parents=True)
            (jobs_dir / "j1" / "state.json").write_text('{"name": "x"}')
            d = FakeDash([dict(self.RELABELLED)])
            d.jobs_dir, d.archive_dir = jobs_dir, archive_dir
            d.archive_log = tmp / "archive.log"
            d.sidecar, d.sidecar_path = {}, tmp / "sidecar.json"
            d.selected = set()
            d.groups = ()
            d.reload = mock.Mock()
            d._get_action_ids = lambda: ["j1"]
            d._confirm = lambda *a: True
            with mock.patch.object(dash._helper, "save_sidecar"):
                d._action_archive()
            self.assertEqual(d.sidecar["j1"]["originalName"], "[PSW] Given")
            archived = json.loads((archive_dir / "j1" / "state.json").read_text())
            self.assertIn("Given", archived["name"])
            self.assertNotIn("The prompt line", archived["name"])

    def test_devin_archive_uses_given_name(self):
        d = FakeDash([])
        d.sidecar = {}
        d._archive_devin_row(dict(self.RELABELLED, backend="devin"))
        self.assertEqual(d.sidecar["j1"]["originalName"], "[PSW] Given")


if __name__ == "__main__":
    unittest.main()
