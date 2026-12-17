#!/usr/bin/env python3
"""Unit tests for shutting Devin off in sb-agents-dash (Settings › Model ›
Devin, dash pref `devin_off`): the pref, the Settings row, the Models row
without its Devin model, the dead keys, the menus, footer and help without
Devin, and every launch path refusing a new Devin session.

Run directly:  python3 tests/sb-agents/test_dash_devin_off.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import test_dash_jira as tj  # noqa: E402

dash = tj.dash

# The folder these tests run in counts as trusted by Claude Code, whatever the
# machine's ~/.claude.json says.
dash._helper.dir_trusted = lambda cwd, config_path=None: True

DEVIN_MODEL = "_action_pick_devin_model"


class DevinCase(unittest.TestCase):
    """The devin CLI counts as installed, Devin starts on, and the dash prefs
    are a temp file. Everything is put back after each test."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefs_file = Path(tmp.name) / "prefs.json"
        for patch in (
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs_file),
            mock.patch.object(dash, "_devin_available_cache", True),
            mock.patch.object(dash, "_devin_off", False),
            mock.patch.object(dash.shutil, "which", return_value="/bin/devin"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def prefs(self):
        return json.loads(self.prefs_file.read_text())

    def jobs_dash(self):
        d = tj.make_dash(tab=dash.TAB_JOBS)
        d.job_mode = ""
        return d

    def draw(self, d, w=120):
        d.scr.getmaxyx.return_value = (40, w)
        d.scr.addnstr.reset_mock()
        with mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "_get_model", return_value="claude-fable-5-2"), \
                mock.patch.object(dash, "_get_effort", return_value=[("high", dash.C_CYAN)]), \
                mock.patch.object(dash, "_get_rate_limits", return_value=[]), \
                mock.patch.object(dash, "_get_devin_model", return_value="swe-1"):
            d.draw()
        return [(c.args[1], c.args[2]) for c in d.scr.addnstr.call_args_list
                if c.args[0] == dash.MODELS_Y]


class PrefTests(DevinCase):
    def test_devin_is_on_with_no_pref(self):
        self.assertFalse(dash._load_devin_off())
        self.assertFalse(dash._load_devin_off({}))

    def test_only_true_means_off(self):
        self.assertTrue(dash._load_devin_off({"devin_off": True}))
        for value in (False, None, "yes", 1, "true"):
            self.assertFalse(dash._load_devin_off({"devin_off": value}), value)

    def test_off_is_saved_and_on_removes_the_key(self):
        self.prefs_file.write_text(json.dumps({"sort_mode": "name"}))
        dash._save_devin_off(True)
        self.assertEqual(self.prefs(), {"sort_mode": "name", "devin_off": True})
        self.assertTrue(dash._load_devin_off())
        dash._save_devin_off(False)
        self.assertEqual(self.prefs(), {"sort_mode": "name"})

    def test_the_dashboard_reads_the_pref_when_it_starts(self):
        src = (dash.PARTS_DIR / "dash_init.py").read_text()
        self.assertIn("set_devin_off(_load_devin_off())", src)


class GateTests(DevinCase):
    def test_off_makes_devin_unavailable(self):
        self.assertTrue(dash.devin_available())
        dash.set_devin_off(True)
        self.assertTrue(dash.devin_off())
        self.assertFalse(dash.devin_available())
        dash.set_devin_off(False)
        self.assertTrue(dash.devin_available())

    def test_off_wins_over_the_env_force(self):
        dash.set_devin_off(True)
        with mock.patch.object(dash, "_devin_available_cache", None), \
                mock.patch.dict(dash.os.environ, {"SB_DEVIN": "1"}):
            self.assertFalse(dash.devin_available())

    def test_refusal_says_why(self):
        self.assertEqual(dash.devin_refusal(), "")
        with mock.patch.object(dash.shutil, "which", return_value=None):
            self.assertEqual(dash.devin_refusal(), dash.DEVIN_MISSING_MSG)
            self.assertEqual(dash.devin_refusal("no devin here"), "no devin here")
            dash.set_devin_off(True)
            self.assertEqual(dash.devin_refusal(), dash.DEVIN_OFF_MSG)
        self.assertEqual(dash.devin_refusal("no devin here"), dash.DEVIN_OFF_MSG)


class SettingTests(DevinCase):
    def test_the_row_is_in_the_model_category(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.panel_hosted = False
        model = dict(d._settings_sections(dash.TAB_JOBS))["Model"]
        labels = [row[0] for row in model]
        row = next(r for r in model if r[0].startswith("Devin ("))
        self.assertEqual(labels.index(row[0]) + 1, labels.index("Devin model"))
        self.assertEqual(row[1], d._settings_devin_off)
        self.assertEqual(row[2](), "on")

    def test_the_row_is_found_by_typing_devin(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.panel_hosted = False
        hits = dash.filter_settings_items(d._settings_sections(dash.TAB_JOBS), "devin")
        self.assertEqual(len([i for _s, i in hits if i[0].startswith("Devin")]), 2)

    def test_toggle_turns_devin_off_and_on(self):
        d = self.jobs_dash()
        d._settings_devin_off()
        self.assertTrue(dash.devin_off())
        self.assertTrue(self.prefs()["devin_off"])
        self.assertEqual(d._settings_devin_off_value(), "off")
        self.assertIn("off", d.flash_msg)
        d._settings_devin_off()
        self.assertFalse(dash.devin_off())
        self.assertNotIn("devin_off", self.prefs())
        self.assertEqual(d._settings_devin_off_value(), "on")
        self.assertEqual(d.flash_msg, "Devin: on")

    def test_on_without_the_cli_says_so(self):
        d = self.jobs_dash()
        with mock.patch.object(dash, "_devin_available_cache", False):
            self.assertEqual(d._settings_devin_off_value(), "on (devin CLI not found)")


class ModelsRowTests(DevinCase):
    def test_on_shows_the_devin_model_as_a_stop(self):
        d = self.jobs_dash()
        row = self.draw(d)
        self.assertIn("Devin ", [t for _x, t in row])
        self.assertIn(DEVIN_MODEL, [a for _x0, _x1, a in d._topbar_items])
        x0, x1 = d._devin_model_span
        self.assertLess(x0, x1)

    def test_off_takes_it_off_the_row(self):
        d = self.jobs_dash()
        on_actions = [a for _x0, _x1, a in (self.draw(d), d._topbar_items)[1]]
        dash.set_devin_off(True)
        row = self.draw(d)
        self.assertFalse([t for _x, t in row if "Devin" in t])
        self.assertFalse([t for _x, t in row if "swe-1" in t.lower()])
        actions = [a for _x0, _x1, a in d._topbar_items]
        self.assertNotIn(DEVIN_MODEL, actions)
        self.assertEqual(actions, [a for a in on_actions if a != DEVIN_MODEL])
        self.assertEqual(d._devin_model_span, (0, 0))

    def test_off_leaves_the_claude_stops_where_they_were(self):
        d = self.jobs_dash()
        self.draw(d)
        spans = (d._claude_model_span, d._effort_span, d._job_mode_span)
        dash.set_devin_off(True)
        self.draw(d)
        self.assertEqual(
            (d._claude_model_span, d._effort_span, d._job_mode_span), spans)
        self.assertIsNotNone(d._chains_span)
        self.assertIsNotNone(d._menu_span)

    def test_a_click_where_the_model_was_opens_nothing(self):
        d = self.jobs_dash()
        self.draw(d)
        x0 = d._devin_model_span[0]
        dash.set_devin_off(True)
        self.draw(d)
        d._action_pick_devin_model = mock.Mock()
        d._on_mouse(x0, dash.MODELS_Y, dash.curses.BUTTON1_CLICKED)
        d._action_pick_devin_model.assert_not_called()


class KeyTests(DevinCase):
    def keys(self, d):
        d._action_new_devin = mock.Mock()
        d._action_queue_after_devin = mock.Mock()
        for ch in (ord("N"), dash.KEY_NEW_DEVIN, dash.KEY_QUEUE_DEVIN):
            d._handle_key(ch)
        return d._action_new_devin.call_count, d._action_queue_after_devin.call_count

    def test_on_the_keys_launch(self):
        self.assertEqual(self.keys(self.jobs_dash()), (2, 1))

    def test_off_the_keys_do_nothing(self):
        dash.set_devin_off(True)
        d = self.jobs_dash()
        d._action_new_job = mock.Mock()
        self.assertEqual(self.keys(d), (0, 0))
        d._action_new_job.assert_not_called()

    def test_off_the_jira_tab_key_does_nothing(self):
        dash.set_devin_off(True)
        d = tj.make_dash(tab=dash.TAB_JIRA)
        d._action_jira_implement = mock.Mock()
        d._handle_jira_key(ord("N"))
        d._action_jira_implement.assert_not_called()


class LaunchTests(DevinCase):
    def setUp(self):
        super().setUp()
        dash.set_devin_off(True)
        self.d = self.jobs_dash()
        self.d._edit_text = mock.Mock(return_value="Do the thing")
        self.d._handoff_or_run = mock.Mock()
        popen = mock.patch.object(dash.subprocess, "Popen")
        run = mock.patch.object(dash.subprocess, "run")
        self.popen, self.run = popen.start(), run.start()
        self.addCleanup(popen.stop)
        self.addCleanup(run.stop)

    def refused(self):
        self.assertEqual(self.d.flash_msg, dash.DEVIN_OFF_MSG)
        self.d._edit_text.assert_not_called()
        self.d._handoff_or_run.assert_not_called()
        self.popen.assert_not_called()
        self.run.assert_not_called()

    def test_new_devin_session(self):
        self.d._action_new_devin()
        self.refused()

    def test_queue_a_devin_session(self):
        self.d._action_queue_after = mock.Mock()
        self.d._action_queue_after_devin()
        self.d._action_queue_after.assert_not_called()
        self.refused()

    def test_the_prompt_editor_for_a_devin_session(self):
        self.d._edit_and_launch("Duplicate Devin session — prompt",
                                initial="again", backend="devin")
        self.refused()

    def test_the_launch_itself(self):
        self.d.open_new_jobs = True
        self.d._launch_devin("", "Do the thing")
        self.refused()
        self.d.open_new_jobs = False
        self.d._launch_devin("", "Do the thing")
        self.refused()

    def test_a_devin_step_in_the_queue_editor(self):
        with mock.patch.object(dash._helper, "read_queue") as read_queue:
            self.assertIsNone(self.d._queue_editor_add("j1", True))
        read_queue.assert_not_called()
        self.refused()

    def test_a_queued_devin_step_is_not_launched_by_hand(self):
        row = {"kind": dash.ROW_QUEUED, "id": "queued:q1", "qid": "q1",
               "name": "Later", "backend": "devin"}
        self.d._confirm = mock.Mock(return_value=True)
        with mock.patch.object(dash._helper, "claim_queue_entry") as claim, \
                mock.patch.object(dash._helper, "launch_queued_paused") as paused:
            self.d._action_launch_queued_now(row)
            self.assertEqual(self.d.flash_msg, dash.DEVIN_OFF_MSG)
            self.d.flash_msg = ""
            self.d._unqueue_queued(row)
        claim.assert_not_called()
        paused.assert_not_called()
        self.d._confirm.assert_not_called()
        self.refused()

    def test_a_parked_devin_session_is_still_resumed(self):
        row = {"kind": dash.ROW_QUEUED, "id": "queued:q1", "qid": "q1",
               "name": "Parked", "backend": "devin", "held": True}
        self.d._confirm = mock.Mock(return_value=False)
        self.d._action_launch_queued_now(row)
        self.d._confirm.assert_called_once()
        self.assertNotEqual(self.d.flash_msg, dash.DEVIN_OFF_MSG)

    def test_a_claude_job_still_opens_its_editor(self):
        self.d._edit_text = mock.Mock(return_value=None)
        self.d._edit_and_launch("New job — prompt")
        self.d._edit_text.assert_called_once()
        self.assertNotEqual(self.d.flash_msg, dash.DEVIN_OFF_MSG)


class MenuTests(DevinCase):
    ROW = {"kind": dash.ROW_JOB, "id": "j1", "state": "done", "backend": "claude",
           "name": "One"}

    @staticmethod
    def devin_entries(entries):
        return [e[0] for e in entries if "Devin" in e[0] or "devin" in e[2]]

    def test_on_the_jobs_menu_offers_devin(self):
        self.assertTrue(self.devin_entries(dash.job_action_entries(None, 0)))
        self.assertTrue(self.devin_entries(dash.job_action_entries(self.ROW, 0)))

    def test_off_no_menu_offers_devin(self):
        dash.set_devin_off(True)
        card = {"key": "PROJ-1", "ghost": False}
        for entries in (
            dash.job_action_entries(None, 0),
            dash.job_action_entries(self.ROW, 0),
            dash.jira_action_entries(card, 0),
        ):
            self.assertEqual(self.devin_entries(entries), [])

    def test_off_the_footer_does_not_name_the_key(self):
        d = self.jobs_dash()
        self.assertIn("=devin", d._footer_text(400))
        dash.set_devin_off(True)
        foot = d._footer_text(400)
        self.assertNotIn("devin", foot.lower())
        self.assertIn("n/^n=new job  !/c/t/±=tier", foot)

    def test_off_the_help_has_no_devin_keys(self):
        d = self.jobs_dash()
        keys = lambda: [  # noqa: E731
            k for _t, rows in d._help_sections() for k, _v in rows]
        for key in ("N / Ctrl-Alt-N", "Ctrl-Alt-A"):
            self.assertIn(key, keys())
        dash.set_devin_off(True)
        for key in ("N / Ctrl-Alt-N", "Ctrl-Alt-A"):
            self.assertNotIn(key, keys())
        d.tab = dash.TAB_JIRA
        self.assertNotIn("N / Ctrl-Alt-N", keys())

if __name__ == "__main__":
    unittest.main()
