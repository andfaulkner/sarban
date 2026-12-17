#!/usr/bin/env python3
"""Unit tests for the mode new Claude jobs start in (M on the Jobs tab of
sb-agents-dash): the helper's --permission-mode flag, the dash pref, the
picker, the Models row chip, the launch and queue paths, and the menu, help
and Settings entries.

Run directly:  python3 tests/sb-agents/test_dash_job_mode.py
"""

import curses
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_jira as tj  # noqa: E402

dash = tj.dash
helper = dash._helper

# The folder these tests run in counts as trusted by Claude Code, whatever the
# machine's ~/.claude.json says: no test here opens its trust prompt
# (test_trust.py covers that).
dash._helper.dir_trusted = lambda cwd, config_path=None: True

ENTRY = ("Mode for new Claude jobs…", "M", "_action_pick_job_mode", ())


def queue_entry(**kw):
    return {
        "id": "q1", "after": ["j1"], "backend": "claude", "category": "",
        "name": "name q1", "prompt": "prompt q1", "cwd": "/tmp",
        "group_id": "", "created": "2026-01-01T00:00:00.000Z", **kw,
    }


class PrefsCase(unittest.TestCase):
    """Points the dash prefs at a temp file."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.prefs_file = self.tmp / "prefs.json"
        patch = mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs_file)
        patch.start()
        self.addCleanup(patch.stop)

    def prefs(self):
        return json.loads(self.prefs_file.read_text())


class HelperTests(unittest.TestCase):
    def test_a_known_mode_gives_the_flag(self):
        for mode in helper.PERMISSION_MODES:
            self.assertEqual(
                helper.permission_mode_args(mode), ["--permission-mode", mode])

    def test_no_mode_and_unknown_modes_give_nothing(self):
        for mode in ("", None, "bogus", "Plan", ["plan"]):
            self.assertEqual(helper.permission_mode_args(mode), [], mode)

    def test_the_modes_are_the_ones_the_picker_offers(self):
        self.assertEqual(
            tuple(m for m, _ in dash.JOB_MODES),
            (dash.JOB_MODE_DEFAULT,) + helper.PERMISSION_MODES,
        )


class LaunchQueuedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.jobs_dir = self.base / "jobs"
        self.jobs_dir.mkdir()
        self.sidecar = self.base / "sidecar.json"

    def launch(self, entry):
        # A job the launch before this one made would not count as new.
        shutil.rmtree(self.jobs_dir / "new1", ignore_errors=True)

        def fake_run(argv, **kw):
            d = self.jobs_dir / "new1"
            d.mkdir(exist_ok=True)
            (d / "state.json").write_text(json.dumps({
                "name": argv[3], "state": "working",
                "createdAt": "2026-01-01T01:00:00Z",
                "updatedAt": "2026-01-01T01:00:00Z",
            }))
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        with mock.patch.object(helper.subprocess, "run", side_effect=fake_run) as run:
            jid, err = helper.launch_queued(entry, self.jobs_dir, self.sidecar)
        self.assertEqual((jid, err), ("new1", ""))
        return run.call_args[0][0]

    def test_the_entry_mode_is_passed_before_the_prompt(self):
        argv = self.launch(queue_entry(mode="plan", cwd=str(self.base)))
        self.assertEqual(argv, [
            "claude", "--bg", "--name", "name q1",
            "--permission-mode", "plan", "prompt q1",
        ])

    def test_it_follows_the_model_and_effort(self):
        argv = self.launch(queue_entry(
            mode="acceptEdits", model="sonnet", effort="low", cwd=str(self.base)))
        self.assertEqual(argv, [
            "claude", "--bg", "--name", "name q1", "--model", "sonnet",
            "--effort", "low", "--permission-mode", "acceptEdits", "prompt q1",
        ])

    def test_no_mode_passes_no_flag(self):
        for entry in (queue_entry(cwd=str(self.base)),
                      queue_entry(mode="", cwd=str(self.base)),
                      queue_entry(mode="bogus", cwd=str(self.base))):
            argv = self.launch(entry)
            self.assertEqual(
                argv, ["claude", "--bg", "--name", "name q1", "prompt q1"])

    def test_the_mode_survives_the_queue_file(self):
        with mock.patch.object(helper, "ensure_queue_watcher"):
            stored = helper.enqueue(self.jobs_dir, queue_entry(mode="plan"))
        self.assertEqual(stored["mode"], "plan")
        self.assertEqual(helper.read_queue(self.jobs_dir)[0]["mode"], "plan")


class PrefTests(PrefsCase):
    def test_nothing_stored_is_the_default(self):
        self.assertEqual(dash._load_job_mode(), "")
        self.assertEqual(dash.Dashboard.job_mode, "")

    def test_a_stored_mode_is_read_back(self):
        dash._save_job_mode("plan")
        self.assertEqual(self.prefs()["job_mode"], "plan")
        self.assertEqual(dash._load_job_mode(), "plan")

    def test_the_default_is_stored_as_no_key(self):
        dash._save_job_mode("plan")
        dash._save_job_mode("")
        self.assertNotIn("job_mode", self.prefs())

    def test_a_value_that_is_no_mode_reads_as_the_default(self):
        for junk in ("bogus", 3, None, ["plan"], "default"):
            self.prefs_file.write_text(json.dumps({"job_mode": junk}))
            self.assertEqual(dash._load_job_mode(), "", junk)

    def test_other_prefs_are_kept(self):
        self.prefs_file.write_text(json.dumps({"job_scope": "all"}))
        dash._save_job_mode("auto")
        self.assertEqual(self.prefs(), {"job_scope": "all", "job_mode": "auto"})


class DefaultModeTests(unittest.TestCase):
    def test_the_first_file_that_sets_it_wins(self):
        self.assertEqual(dash.resolve_default_mode([
            {"model": "x"},
            {"permissions": {"defaultMode": "plan"}},
            {"permissions": {"defaultMode": "auto"}},
        ]), "plan")

    def test_nothing_set(self):
        for junk in ([], [{}], [None, "x"], [{"permissions": []}],
                     [{"permissions": {"defaultMode": ""}}],
                     [{"permissions": {"defaultMode": 3}}]):
            self.assertEqual(dash.resolve_default_mode(junk), "", junk)


class LabelTests(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(dash.job_mode_label(""), "default")
        self.assertEqual(dash.job_mode_label("plan"), "plan")
        self.assertEqual(dash.job_mode_label("bypassPermissions"), "bypass")
        self.assertEqual(dash.job_mode_chip(""), "mode: default")
        self.assertEqual(dash.job_mode_chip("acceptEdits"), "mode: acceptEdits")

    def test_messages(self):
        self.assertEqual(dash.job_mode_message("plan"),
                         "New Claude jobs start in plan mode")
        self.assertEqual(dash.job_mode_message(""),
                         "New Claude jobs start in Claude Code's own mode")

    def test_picker_text_fits_its_box(self):
        # The fuzzy picker's box is 74 cells inside; a row is an 18-cell
        # name, a blank, the text, and the mark of the mode that is set.
        longest_default = " (now bypassPermissions)"
        for mode, text in dash.JOB_MODES:
            extra = longest_default if not mode else ""
            self.assertLessEqual(
                18 + 1 + dash.display_width(text + extra) + 2, 74, mode)
            self.assertLessEqual(dash.display_width(mode), 18, mode)


class PickerTests(PrefsCase):
    def make(self, choice, mode="", confirm=True, own="auto"):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.job_mode = mode
        d._fuzzy_pick = mock.Mock(
            return_value=None if choice is None
            else next(e for e in dash.JOB_MODES if e[0] == choice))
        d._confirm = mock.Mock(return_value=confirm)
        with mock.patch.object(dash, "_get_default_mode", return_value=own), \
                mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._action_pick_job_mode()
            self.labels = [
                "".join(text for text, _ in d._fuzzy_pick.call_args.args[2](e))
                for e in d._fuzzy_pick.call_args.args[1]
            ]
        return d

    def test_m_opens_the_picker(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._action_pick_job_mode = mock.Mock()
        d._handle_key(ord("M"))
        d._action_pick_job_mode.assert_called_once_with()

    def test_m_is_not_a_jobs_key_on_the_other_tabs(self):
        for tab in (dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            d = tj.make_dash(tab=tab)
            d._action_pick_job_mode = mock.Mock()
            for name in ("_handle_prs_key", "_handle_jira_key", "_handle_docker_key"):
                setattr(d, name, mock.Mock(return_value=True))
            d._handle_key(ord("M"))
            d._action_pick_job_mode.assert_not_called()

    def test_it_lists_every_mode_with_the_set_one_marked(self):
        d = self.make(None, mode="plan")
        self.assertEqual(d._fuzzy_pick.call_args.args[0], "Mode for new Claude jobs")
        self.assertEqual(len(self.labels), len(helper.PERMISSION_MODES) + 1)
        marked = [text for text in self.labels if text.endswith("◂")]
        self.assertEqual(len(marked), 1)
        self.assertTrue(marked[0].startswith("plan "), marked)

    def test_the_default_row_names_claude_codes_own_setting(self):
        self.make(None, own="auto")
        self.assertTrue(self.labels[0].startswith("default "), self.labels[0])
        self.assertIn("Claude Code's own setting (now auto)", self.labels[0])
        self.make(None, own="")
        self.assertNotIn("(now", self.labels[0])

    def test_a_pick_is_set_saved_and_said(self):
        d = self.make("plan")
        self.assertEqual(d.job_mode, "plan")
        self.assertEqual(self.prefs()["job_mode"], "plan")
        self.assertEqual(d.flash_msg, "New Claude jobs start in plan mode")
        d._confirm.assert_not_called()

    def test_esc_changes_nothing(self):
        d = self.make(None, mode="plan")
        self.assertEqual(d.job_mode, "plan")
        self.assertFalse(self.prefs_file.exists())
        self.assertEqual(d.flash_msg, "")

    def test_picking_the_default_drops_the_mode(self):
        dash._save_job_mode("plan")
        d = self.make("", mode="plan")
        self.assertEqual(d.job_mode, "")
        self.assertNotIn("job_mode", self.prefs())
        self.assertEqual(
            d.flash_msg, "New Claude jobs start in Claude Code's own mode")

    def test_no_permission_checks_is_asked_about_first(self):
        d = self.make("bypassPermissions", mode="auto", confirm=False)
        d._confirm.assert_called_once()
        self.assertEqual(d.job_mode, "auto")
        self.assertFalse(self.prefs_file.exists())
        self.assertEqual(d.flash_msg, "Mode for new jobs unchanged: auto")

    def test_no_permission_checks_once_confirmed(self):
        d = self.make("bypassPermissions", confirm=True)
        self.assertEqual(d.job_mode, "bypassPermissions")
        self.assertEqual(self.prefs()["job_mode"], "bypassPermissions")
        self.assertEqual(d.flash_msg, "New Claude jobs start in bypass mode")

    def test_picking_it_again_does_not_ask(self):
        d = self.make("bypassPermissions", mode="bypassPermissions")
        d._confirm.assert_not_called()
        self.assertEqual(d.job_mode, "bypassPermissions")


class LaunchTests(unittest.TestCase):
    def launch(self, job_mode=None, **kw):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        if job_mode is not None:
            d.job_mode = job_mode
        d.sidecar_path = d.jobs_dir / "meta.json"
        d.sidecar = {}
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._rebuild_rows = mock.Mock()
        d.draw = mock.Mock()
        d._save_sidecar = mock.Mock()
        d._find_new_job = lambda before, name: "newjob01"
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(dash.subprocess, "run", return_value=done) as run, \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            d._launch_job("", "go", "body", open_after=False, **kw)
        return d, run.call_args.args[0]

    def test_no_mode_set_passes_no_flag(self):
        for mode in (None, ""):
            d, argv = self.launch(mode)
            self.assertEqual(argv, ["claude", "--bg", "--name", "go", "body"])
            self.assertEqual(d.flash_msg, "Launched: go")

    def test_the_mode_is_passed_before_the_prompt(self):
        d, argv = self.launch("plan")
        self.assertEqual(argv, [
            "claude", "--bg", "--name", "go", "--permission-mode", "plan", "body"])
        self.assertEqual(d.flash_msg, "Launched in plan mode: go")

    def test_it_follows_a_model_and_effort_override(self):
        _, argv = self.launch("auto", model="sonnet", effort="low")
        self.assertEqual(argv, [
            "claude", "--bg", "--name", "go", "--model", "sonnet",
            "--effort", "low", "--permission-mode", "auto", "body"])

    def test_a_value_that_is_no_mode_is_not_passed(self):
        d, argv = self.launch("bogus")
        self.assertEqual(argv, ["claude", "--bg", "--name", "go", "body"])
        self.assertEqual(d.flash_msg, "Launched: go")


class QueueTests(unittest.TestCase):
    def enqueue(self, mode, backend="claude"):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.job_mode = mode
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._row_name = lambda rid: "parent"
        with mock.patch.object(dash._helper, "enqueue",
                               side_effect=lambda jobs_dir, entry, **k: entry) as enq:
            d._enqueue_after(["j1"], backend, "", "next", "do it", None)
        return d, enq.call_args.args[1]

    def test_a_queued_claude_job_keeps_the_mode_set_now(self):
        d, entry = self.enqueue("plan")
        self.assertEqual(entry["mode"], "plan")
        self.assertEqual(d.flash_msg, "Queued after parent: next (plan mode)")

    def test_no_mode_set_stores_none(self):
        d, entry = self.enqueue("")
        self.assertNotIn("mode", entry)
        self.assertEqual(d.flash_msg, "Queued after parent: next")

    def test_a_queued_devin_session_has_no_mode(self):
        d, entry = self.enqueue("plan", backend="devin")
        self.assertNotIn("mode", entry)
        self.assertEqual(d.flash_msg, "Queued after parent: next")

    def test_the_queued_row_carries_it_and_v_shows_it(self):
        row = dash.queued_row(queue_entry(mode="plan"), {})
        self.assertEqual(row["mode"], "plan")
        self.assertEqual(dash.queued_row(queue_entry(), {})["mode"], "")
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._show_text_modal = mock.Mock()
        d._view_queued_prompt(row)
        sections = d._show_text_modal.call_args.args[1]
        self.assertIn(("Mode", "plan"), sections)
        d._view_queued_prompt(dash.queued_row(queue_entry(), {}))
        self.assertNotIn(
            "Mode", [title for title, _ in d._show_text_modal.call_args.args[1]])


class EditorTitleTests(unittest.TestCase):
    def title(self, mode, backend="claude"):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.job_mode = mode
        d._group_id_at_cursor = lambda: None
        d._edit_text = mock.Mock(return_value=None)
        with mock.patch.object(dash, "load_prompt_history", return_value=[]):
            d._edit_and_launch("New job — prompt", backend=backend)
        return d._edit_text.call_args.args[0]

    def test_the_editor_names_the_mode_the_job_starts_in(self):
        self.assertEqual(self.title("plan"), "New job — prompt [plan mode]")
        self.assertEqual(self.title("bypassPermissions"),
                         "New job — prompt [bypass mode]")

    def test_no_mode_set_leaves_the_title_alone(self):
        self.assertEqual(self.title(""), "New job — prompt")

    def test_a_devin_session_has_no_mode(self):
        self.assertEqual(self.title("plan", backend="devin"), "New job — prompt")


class PerJobModeTests(unittest.TestCase):
    """Ctrl-O in a job's prompt picks the mode of that one job."""

    def picker(self, keys, mode="plan"):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        drawn = []
        d._menu_frame = lambda: (30, 76, lambda y, x, t, a=0: drawn.append(
            (y, x, t)))
        it = iter(keys)
        d._getch = lambda: next(it)
        d._read_escape_seq = lambda: ""
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_model", return_value="sonnet"), \
                mock.patch.object(dash, "_get_effort_level", return_value="low"), \
                mock.patch.object(dash, "_get_default_mode", return_value=""):
            got = d._action_pick_job_model_effort(mode=mode)
        return got, drawn

    def test_the_picker_lists_the_modes_beside_the_models(self):
        got, drawn = self.picker([9, 9, curses.KEY_DOWN, 10])
        self.assertEqual(got, ("sonnet", "low", "acceptEdits"))
        texts = [t.strip() for _, _, t in drawn]
        for m in helper.PERMISSION_MODES:
            self.assertIn(m, texts)
        self.assertIn("Mode:", texts)
        self.assertIn("default", texts)
        self.assertEqual(drawn[0][2],
                         " Job model, effort & mode (one-time override)")

    def test_right_goes_to_the_modes_and_left_back(self):
        got, _ = self.picker([curses.KEY_RIGHT, curses.KEY_UP, 10])
        self.assertEqual(got, ("sonnet", "low", ""))
        got, _ = self.picker(
            [curses.KEY_RIGHT, curses.KEY_LEFT, curses.KEY_DOWN, 10])
        self.assertEqual(got[2], "plan")
        self.assertNotEqual(got[0], "sonnet")

    def test_it_starts_on_the_mode_given(self):
        self.assertEqual(self.picker([10], mode="dontAsk")[0][2], "dontAsk")
        self.assertEqual(self.picker([10], mode="")[0][2], "")

    def test_esc_cancels_all_three(self):
        self.assertEqual(self.picker([27])[0], (None, None, None))

    def edit(self, job_mode, picked=None, backend="claude", after=None):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.job_mode = job_mode
        d._group_id_at_cursor = lambda: None
        seen = {}

        def edit_text(label, **kw):
            seen["modes"] = d._job_editor_modes
            if picked is not None:
                d._job_mode_override = picked
            return "do it"

        d._edit_text = edit_text
        d._launch_job = mock.Mock()
        d._launch_devin = mock.Mock()
        d._enqueue_after = mock.Mock()
        with mock.patch.object(dash, "load_prompt_history", return_value=[]), \
                mock.patch.object(dash, "record_prompt_history"):
            d._edit_and_launch("New job — prompt", backend=backend, after=after,
                               seen_tail="")
        self.assertFalse(d._job_editor_modes)
        return d, seen

    def test_the_pick_is_the_mode_the_job_launches_in(self):
        d, seen = self.edit("plan", picked="acceptEdits")
        self.assertTrue(seen["modes"])
        self.assertEqual(d._launch_job.call_args.kwargs["mode"], "acceptEdits")

    def test_no_pick_launches_in_the_m_mode(self):
        d, _ = self.edit("plan")
        self.assertEqual(d._launch_job.call_args.kwargs["mode"], "plan")

    def test_picking_the_default_drops_the_m_mode_for_this_job(self):
        d, _ = self.edit("plan", picked="")
        self.assertEqual(d._launch_job.call_args.kwargs["mode"], "")

    def test_a_queued_job_keeps_the_pick(self):
        d, _ = self.edit("plan", picked="auto", after=["j1"])
        self.assertEqual(d._enqueue_after.call_args.kwargs["mode"], "auto")

    def test_a_devin_prompt_has_no_mode_list(self):
        _, seen = self.edit("plan", backend="devin")
        self.assertFalse(seen["modes"])

    def test_a_new_prompt_forgets_the_last_pick(self):
        d, _ = self.edit("plan", picked="auto")
        d._edit_text = mock.Mock(return_value=None)
        with mock.patch.object(dash, "load_prompt_history", return_value=[]):
            d._edit_and_launch("New job — prompt")
        self.assertEqual(d._edit_text.call_args.args[0],
                         "New job — prompt [plan mode]")

    def test_the_title_names_a_picked_default(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.job_mode = "plan"
        d._job_backend = "claude"
        d._job_mode_override = ""
        d._edit_text = mock.Mock(return_value=None)
        d._edit_job_prompt("New job — prompt", "", [])
        self.assertEqual(d._edit_text.call_args.args[0],
                         "New job — prompt [default mode]")

    def test_launch_and_queue_take_the_mode_over_m(self):
        launch = LaunchTests()
        _, argv = launch.launch("plan", mode="auto")
        self.assertEqual(argv, [
            "claude", "--bg", "--name", "go", "--permission-mode", "auto", "body"])
        _, argv = launch.launch("plan", mode="")
        self.assertEqual(argv, ["claude", "--bg", "--name", "go", "body"])
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.job_mode = "plan"
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._row_name = lambda rid: "parent"
        with mock.patch.object(dash._helper, "enqueue",
                               side_effect=lambda jobs_dir, entry, **k: entry) as enq:
            d._enqueue_after(["j1"], "claude", "", "next", "do it", None,
                             mode="dontAsk")
        self.assertEqual(enq.call_args.args[1]["mode"], "dontAsk")

    def test_editing_a_queued_prompt_keeps_or_changes_its_mode(self):
        for picked, want in ((None, "plan"), ("auto", "auto"), ("", "")):
            with self.subTest(picked=picked):
                d = tj.make_dash(tab=dash.TAB_JOBS)
                d.job_mode = ""
                seen = {}

                def edit_text(label, **kw):
                    seen.update(label=label, modes=d._job_editor_modes,
                                mode=d._job_launch_mode())
                    if picked is not None:
                        d._job_mode_override = picked
                    return "new prompt"

                d._edit_text = edit_text
                with mock.patch.object(dash._helper, "update_queue_entry") as upd:
                    d._queued_edit_prompt(queue_entry(mode="plan"))
                self.assertTrue(seen["modes"])
                self.assertEqual(seen["mode"], "plan")
                self.assertEqual(seen["label"], "Edit queued prompt [plan mode]")
                self.assertEqual(upd.call_args.kwargs["mode"], want)
                self.assertIsNone(d._job_mode_override)
                self.assertFalse(d._job_editor_modes)

    def test_a_queued_title_names_no_mode_only_when_m_agrees(self):
        for m_mode, want in (("", "Edit queued prompt"),
                             ("plan", "Edit queued prompt [default mode]")):
            with self.subTest(m_mode=m_mode):
                d = tj.make_dash(tab=dash.TAB_JOBS)
                d.job_mode = m_mode
                d._edit_text = mock.Mock(return_value=None)
                d._queued_edit_prompt(queue_entry())
                self.assertEqual(d._edit_text.call_args.args[0], want)

    def test_a_queued_devin_prompt_sets_no_mode(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d._edit_text = mock.Mock(return_value="new prompt")
        with mock.patch.object(dash._helper, "update_queue_entry") as upd:
            d._queued_edit_prompt(queue_entry(backend="devin"))
        self.assertNotIn("mode", upd.call_args.kwargs)

    def test_the_helper_stores_and_drops_the_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs_dir = Path(tmp)
            with mock.patch.object(helper, "ensure_queue_watcher"):
                helper.enqueue(jobs_dir, queue_entry(mode="plan"))
            helper.update_queue_entry(jobs_dir, "q1", mode="auto")
            self.assertEqual(helper.read_queue(jobs_dir)[0]["mode"], "auto")
            helper.update_queue_entry(jobs_dir, "q1", mode="")
            self.assertNotIn("mode", helper.read_queue(jobs_dir)[0])


def draw_jobs(mode="", w=120, effort=(), model="claude-fable-5-2"):
    d = tj.make_dash(tab=dash.TAB_JOBS)
    d.job_mode = mode
    d.scr.getmaxyx.return_value = (40, w)
    with mock.patch.object(dash.curses, "color_pair", return_value=0), \
            mock.patch.object(dash, "_get_model", return_value=model), \
            mock.patch.object(dash, "_get_effort", return_value=list(effort)), \
            mock.patch.object(dash, "_get_rate_limits", return_value=[]):
        d.draw()
    return d


def drawn(d, y):
    return [(c.args[1], c.args[2]) for c in d.scr.addnstr.call_args_list
            if c.args[0] == y]


class ChipTests(unittest.TestCase):
    def test_the_chip_is_on_the_models_row(self):
        d = draw_jobs("plan")
        x0, x1 = d._job_mode_span
        self.assertEqual(x1 - x0, len("mode: plan"))
        self.assertIn((x0, "mode: plan"), drawn(d, dash.MODELS_Y))

    def test_no_mode_set_reads_default(self):
        d = draw_jobs("")
        self.assertIn((d._job_mode_span[0], "mode: default"), drawn(d, dash.MODELS_Y))

    def test_it_follows_the_model_and_effort(self):
        d = draw_jobs("auto", effort=[("high", dash.C_CYAN)])
        actions = [a for _, _, a in d._topbar_items]
        self.assertEqual(actions[:4], [
            "_action_pick_claude_model", "_action_pick_effort",
            "_action_pick_job_mode", "_action_pick_devin_model"])
        self.assertEqual(d._effort_span[1] + 2, d._job_mode_span[0])
        self.assertEqual(d._claude_model_span[1] + 2, d._effort_span[0])

    def test_it_is_there_with_no_model_or_effort_to_show(self):
        d = draw_jobs("plan", model="")
        self.assertIsNone(d._claude_model_span)
        self.assertIsNone(d._effort_span)
        self.assertEqual(d._topbar_items[0][2], "_action_pick_job_mode")
        self.assertEqual(d._job_mode_span[0], 1 + len("Claude "))

    def test_chips_do_not_overlap(self):
        for mode in ("",) + helper.PERMISSION_MODES:
            d = draw_jobs(mode, effort=[("high", dash.C_CYAN)])
            spans = sorted((x0, x1) for x0, x1, _ in d._topbar_items)
            for (_, end), (start, _) in zip(spans, spans[1:]):
                self.assertLess(end, start, mode)

    def test_a_click_opens_the_picker(self):
        d = draw_jobs("plan")
        d._action_pick_job_mode = mock.Mock()
        d._on_mouse(d._job_mode_span[0] + 1, dash.MODELS_Y, curses.BUTTON1_CLICKED)
        d._action_pick_job_mode.assert_called_once_with()

    def test_enter_on_the_focused_chip_opens_the_picker(self):
        d = draw_jobs("plan")
        d._action_pick_job_mode = mock.Mock()
        d._topbar_focus = [a for _, _, a in d._topbar_items].index(
            "_action_pick_job_mode")
        d._handle_key(10)
        d._action_pick_job_mode.assert_called_once_with()


class MenuHelpSettingsTests(unittest.TestCase):
    def test_the_global_menu_on_the_jobs_tab_lists_it(self):
        entries = dash.global_action_entries(dash.TAB_JOBS, False)
        self.assertEqual([e for e in entries if e[2] == ENTRY[2]], [ENTRY])
        self.assertTrue(callable(getattr(dash.Dashboard, ENTRY[2])))

    def test_the_other_tabs_do_not(self):
        for tab in (dash.TAB_PRS, dash.TAB_JIRA, dash.TAB_DOCKER):
            self.assertNotIn(ENTRY, dash.global_action_entries(tab, False))

    def test_a_rows_own_menu_does_not(self):
        row = {"kind": dash.ROW_JOB, "id": "j1", "name": "My job", "state": "running"}
        self.assertNotIn(ENTRY, dash.job_action_entries(row, 0))

    def test_help_lists_the_key_under_start_a_job(self):
        rows = dict(dash.Dashboard.HELP_JOBS_SECTIONS)["Start a job"]
        text = dict(rows)["M / click mode:"]
        for word in ("plan", "auto", "--permission-mode", "queued", "Devin"):
            self.assertIn(word, text)

    def test_settings_has_it_under_model(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        rows = dict(d._settings_sections(dash.TAB_JOBS))["Model"]
        row = next(r for r in rows if r[0] == "Mode new Claude jobs start in")
        d.job_mode = "plan"
        self.assertEqual(row[2](), "plan")
        d.job_mode = ""
        self.assertEqual(row[2](), "default")
        d._action_pick_job_mode = mock.Mock()
        row[1]()
        d._action_pick_job_mode.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
