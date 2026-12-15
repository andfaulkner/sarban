#!/usr/bin/env python3
"""Unit tests for the memory modal (m) in sb-agents-dash and its Apps mode.

Covers the pure helpers in scripts/sb-agents-dash/mem_apps.py (lsappinfo
parsing, the app list, memory per app, the hint line), the ps reader in
models_limits.py, and Dashboard._show_top_memory driven with a fake screen:
the Processes / Apps switch (Tab, click, remembered in the dash prefs), app
rows by plain name, expand, K / x on an app, and a small screen.

No test runs the real ps or lsappinfo, or signals a real process.

Run directly:  python3 tests/sb-agents/test_dash_memory_modal.py
"""

import curses
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
_spec = importlib.util.spec_from_file_location("dash", SCRIPTS_DIR / "sb-agents-dash.py")
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

TAB = 9
ENTER = 10
MB = 1024 * 1024

CHROME = "/Applications/Google Chrome.app"
CHROME_HELPER = (
    CHROME + "/Contents/Frameworks/Google Chrome Framework.framework/Versions/1"
    "/Helpers/Google Chrome Helper (Renderer).app/Contents/MacOS"
    "/Google Chrome Helper (Renderer)"
)
SLACK = "/Applications/Slack.app"
FINDER = "/System/Library/CoreServices/Finder.app"
PAGES = "/Applications/Pages Creator Studio.app"


def proc(pid, mb, path, ppid=1):
    return {
        "rss": mb * MB, "pid": pid, "ppid": ppid,
        "name": os.path.basename(path), "path": path,
        "etime": "01:00", "pcpu": "0.0",
    }


def app(name, pid, bundle, kind="Foreground"):
    return {"name": name, "pid": pid, "type": kind, "bundle": bundle}


PROCS = [
    proc(100, 400, CHROME + "/Contents/MacOS/Google Chrome"),
    proc(101, 900, CHROME_HELPER, ppid=100),
    proc(200, 300, SLACK + "/Contents/MacOS/Slack"),
    proc(300, 50, FINDER + "/Contents/MacOS/Finder"),
    proc(400, 700, "/usr/bin/python3"),
    proc(401, 100, "/usr/bin/python3"),
    proc(500, 20, "/System/Library/CoreServices/Dock.app/Contents/MacOS/Dock"),
    proc(600, 80, PAGES + "/Contents/MacOS/Pages"),
]
APPS = [
    app("Google Chrome", 100, CHROME),
    app("Slack", 200, SLACK),
    app("Finder", 300, FINDER),
    app("Pages", 600, PAGES),
]

LSAPPINFO_TEXT = """\
 1) "loginwindow" ASN:0x0-0x2002:
    bundleID="com.apple.loginwindow"
    bundle path="/System/Library/CoreServices/loginwindow.app"
    executable path="/System/Library/CoreServices/loginwindow.app/Contents/MacOS/loginwindow"
    pid = 406 type="UIElement" flavor=3 Version="3085.6.3" fileType="APPL" creator="lgnw" Arch=ARM64
    coalition: 372
 2) "universalaccessd" ASN:0x0-0x8008:
    bundleID=[ NULL ]
    bundle path="/usr/sbin/universalaccessd"
    executable path="/usr/sbin/universalaccessd"
    pid = 610 !signalled type="BackgroundOnly" flavor=3 Version=[ NULL ]  fileType="????" creator="????" Arch=ARM64
 7) "Pages" ASN:0x0-0xe00e:
    bundleID="com.apple.Pages"
    bundle path="/Applications/Pages Creator Studio.app"
    executable path="/Applications/Pages Creator Studio.app/Contents/MacOS/Pages"
    pid = 638 type="Foreground" flavor=3 Version="7048.0.3" fileType="APPL" creator="page" Arch=ARM64 sandboxed
 8) "Google Chrome" ASN:0x0-0xf00f: (in front)
    bundleID="com.google.Chrome"
    bundle path="/Applications/Google Chrome.app"
    executable path="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    pid = 639 type="Foreground" flavor=3 Version="8127.108" fileType="APPL" creator="rimZ" Arch=ARM64
    parentASN="loginwindow" ASN:0x0-0x2002:
    launch time =  2026/12/10 00:02:47 ( 1 days ago )
"""


# ── Data ────────────────────────────────────────────────────────────────────


class LsappinfoTests(unittest.TestCase):
    def test_parse_reads_name_pid_type_and_bundle(self):
        apps = dash.parse_lsappinfo(LSAPPINFO_TEXT)
        self.assertEqual(
            [(a["name"], a["pid"], a["type"]) for a in apps],
            [("loginwindow", 406, "UIElement"),
             ("universalaccessd", 610, "BackgroundOnly"),
             ("Pages", 638, "Foreground"),
             ("Google Chrome", 639, "Foreground")],
        )
        self.assertEqual(apps[2]["bundle"], "/Applications/Pages Creator Studio.app")

    def test_parse_of_junk_is_empty(self):
        self.assertEqual(dash.parse_lsappinfo(""), [])
        self.assertEqual(dash.parse_lsappinfo("no apps here\n"), [])

    def run_apps(self, **result):
        base = {"returncode": 0, "stdout": LSAPPINFO_TEXT}
        base.update(result)
        run = mock.Mock(return_value=SimpleNamespace(**base))
        with mock.patch.object(dash.sys, "platform", "darwin"):
            return dash.running_apps(run=run), run

    def test_running_apps_keeps_the_force_quit_list_only(self):
        apps, run = self.run_apps()
        self.assertEqual([a["name"] for a in apps], ["Pages", "Google Chrome"])
        self.assertEqual(run.call_args.args[0], [dash.LSAPPINFO, "list"])

    def test_running_apps_is_none_when_it_cannot_be_read(self):
        self.assertIsNone(self.run_apps(returncode=1)[0])
        self.assertIsNone(self.run_apps(stdout="")[0])
        for exc in (OSError("no such file"),
                    subprocess.TimeoutExpired("lsappinfo", 2)):
            with mock.patch.object(dash.sys, "platform", "darwin"):
                self.assertIsNone(dash.running_apps(run=mock.Mock(side_effect=exc)))

    def test_running_apps_is_none_off_macos(self):
        run = mock.Mock()
        with mock.patch.object(dash.sys, "platform", "linux"):
            self.assertIsNone(dash.running_apps(run=run))
        run.assert_not_called()


class AppListTests(unittest.TestCase):
    def test_app_bundle_is_the_outermost_app_folder(self):
        self.assertEqual(dash.app_bundle(CHROME_HELPER), CHROME)
        self.assertEqual(dash.app_bundle(SLACK + "/Contents/MacOS/Slack"), SLACK)
        self.assertEqual(dash.app_bundle(SLACK), SLACK)
        self.assertEqual(dash.app_bundle("/usr/bin/python3"), "")
        self.assertEqual(dash.app_bundle("/opt/my.application/bin/x"), "")

    def test_apps_from_processes_lists_bundles_whose_own_executable_runs(self):
        apps = dash.apps_from_processes(PROCS)
        self.assertEqual(
            sorted((a["name"], a["pid"]) for a in apps),
            [("Finder", 300), ("Google Chrome", 100),
             ("Pages Creator Studio", 600), ("Slack", 200)],
        )

    def test_apps_from_processes_prefers_the_executable_named_like_the_app(self):
        procs = [
            proc(10, 5, "/Applications/Docker.app/Contents/MacOS/com.docker.backend"),
            proc(20, 5, "/Applications/Docker.app/Contents/MacOS/Docker"),
        ]
        self.assertEqual(dash.apps_from_processes(procs)[0]["pid"], 20)

    def test_groups_add_up_every_process_in_the_bundle(self):
        groups = dash.app_mem_groups(PROCS, APPS)
        self.assertEqual(
            [(g["name"], g["total_rss"] // MB, g["count"]) for g in groups],
            [("Google Chrome", 1300, 2), ("Slack", 300, 1),
             ("Pages", 80, 1), ("Finder", 50, 1)],
        )
        chrome = groups[0]
        self.assertTrue(chrome["app"])
        self.assertEqual(chrome["pids"], [100])
        self.assertEqual([c["pid"] for c in chrome["children"]], [101, 100])

    def test_a_process_goes_to_the_innermost_listed_bundle(self):
        inner = CHROME + "/Contents/Helpers/Updater.app"
        procs = PROCS + [proc(700, 10, inner + "/Contents/MacOS/Updater")]
        groups = dash.app_mem_groups(procs, APPS + [app("Updater", 700, inner)])
        by_name = {g["name"]: g for g in groups}
        self.assertEqual(by_name["Updater"]["count"], 1)
        self.assertEqual(by_name["Google Chrome"]["count"], 2)

    def test_an_app_open_twice_is_one_row(self):
        procs = PROCS + [proc(201, 100, SLACK + "/Contents/MacOS/Slack")]
        groups = dash.app_mem_groups(procs, APPS + [app("Slack", 201, SLACK)])
        slack = next(g for g in groups if g["name"] == "Slack")
        self.assertEqual(slack["pids"], [200, 201])
        self.assertEqual(slack["total_rss"] // MB, 400)

    def test_two_apps_with_one_name_are_told_apart(self):
        other = "/Users/me/Applications/Slack.app"
        procs = PROCS + [proc(210, 10, other + "/Contents/MacOS/Slack")]
        groups = dash.app_mem_groups(procs, APPS + [app("Slack", 210, other)])
        self.assertEqual(
            sorted(g["name"] for g in groups if g["name"].startswith("Slack")),
            ["Slack (/Applications)", "Slack (/Users/me/Applications)"],
        )

    def test_an_app_with_no_bundle_is_its_own_process(self):
        groups = dash.app_mem_groups(PROCS, [app("python3", 400, "")])
        self.assertEqual([(g["name"], g["count"]) for g in groups], [("python3", 1)])

    def test_an_app_whose_process_is_gone_is_left_out(self):
        groups = dash.app_mem_groups(PROCS, [app("Ghost", 9999, "/Applications/Ghost.app")])
        self.assertEqual(groups, [])

    def test_top_mem_apps_falls_back_to_the_process_paths(self):
        names = [g["name"] for g in dash.top_mem_apps(PROCS, None)]
        self.assertEqual(
            names, ["Google Chrome", "Slack", "Pages Creator Studio", "Finder"]
        )
        self.assertEqual(
            [g["name"] for g in dash.top_mem_apps(PROCS, APPS[:1])], ["Google Chrome"]
        )

    def test_mem_ancestors_walks_up_and_stops_on_a_loop(self):
        procs = [proc(3, 1, "/bin/c", ppid=2), proc(2, 1, "/bin/b", ppid=1),
                 proc(1, 1, "/sbin/launchd", ppid=0)]
        self.assertEqual(dash.mem_ancestors(procs, 3), {1, 2, 3})
        loop = [proc(3, 1, "/bin/c", ppid=2), proc(2, 1, "/bin/b", ppid=3)]
        self.assertEqual(dash.mem_ancestors(loop, 3), {2, 3})


class ProcessReaderTests(unittest.TestCase):
    PS = (
        " 1024   100     1    01:02:03   1.5 /Applications/Google Chrome.app"
        "/Contents/MacOS/Google Chrome\n"
        "  512   400   100       00:07   0.0 /usr/bin/python3\n"
        "junk line\n"
        "\n"
    )

    def test_reads_paths_with_spaces(self):
        with mock.patch.object(dash.subprocess, "check_output",
                               return_value=self.PS.encode()):
            procs = dash._read_mem_processes()
        self.assertEqual(len(procs), 2)
        self.assertEqual(procs[0], {
            "rss": 1024 * 1024, "pid": 100, "ppid": 1, "name": "Google Chrome",
            "path": "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "etime": "01:02:03", "pcpu": "1.5",
        })
        self.assertEqual(procs[1]["ppid"], 100)

    def test_processes_are_grouped_by_name_largest_first(self):
        groups = dash._group_mem_processes(PROCS, 3)
        self.assertEqual(
            [(g["name"], g["total_rss"] // MB, g["count"]) for g in groups],
            [("Google Chrome Helper + GCH Renderer", 900, 1),
             ("python3", 800, 2), ("Google Chrome", 400, 1)],
        )


class HintTests(unittest.TestCase):
    PARTS = [("nav", 1), ("expand", 3), ("copy", 4), ("close", 2)]

    def test_everything_when_it_fits(self):
        self.assertEqual(dash.fit_hint(self.PARTS, 40), " nav  expand  copy  close")

    def test_highest_rank_is_left_out_first(self):
        self.assertEqual(dash.fit_hint(self.PARTS, 20), " nav  expand  close")
        self.assertEqual(dash.fit_hint(self.PARTS, 12), " nav  close")
        self.assertEqual(dash.fit_hint(self.PARTS, 2), "")

    def test_separator(self):
        self.assertEqual(dash.fit_hint(self.PARTS, 40, " · "), " nav · expand · copy · close")
        self.assertEqual(dash.fit_hint(self.PARTS, 22, " · "), " nav · expand · close")


# ── The modal ───────────────────────────────────────────────────────────────


def frame_text(frame):
    """Text of one frame, one string per screen line, cells joined by x."""
    lines = {}
    for y, x, text, _attr in frame:
        lines.setdefault(y, []).append((x, text))
    return {y: "".join(t for _, t in sorted(parts)) for y, parts in lines.items()}


def frame_has(frame, needle):
    return any(needle in line for line in frame_text(frame).values())


def find_piece(frame, text):
    """(y, x, attr) of the write whose text is exactly `text`."""
    for y, x, piece, attr in frame:
        if piece == text:
            return y, x, attr
    return None


def row_y(frame, needle):
    for y, line in frame_text(frame).items():
        if needle in line:
            return y
    return None


def selected_line(frame):
    """Text of the first row drawn in reverse video, without the switch."""
    for _y, _x, text, attr in frame:
        if attr == curses.A_REVERSE:
            return text
    return ""


class ModalBase(unittest.TestCase):
    procs = PROCS
    apps = APPS
    own_pid = 4242
    # Chrome's tabs are off here, so no test asks a real Chrome for them.
    # ChromeTabTests turns them on with a made-up list.
    tabs_on = False

    def read_tabs(self, bundle):
        return {"windows": [], "error": ""}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefs_file = Path(tmp.name) / "prefs.json"
        self.kill = mock.Mock()
        self.close_tabs = mock.Mock(return_value={"closed": [], "error": ""})
        self.clicks = []
        for p in (
            mock.patch.object(dash, "chrome_tabs_supported",
                              side_effect=lambda: self.tabs_on),
            mock.patch.object(dash, "chrome_tabs",
                              side_effect=lambda bundle: self.read_tabs(bundle)),
            mock.patch.object(dash, "close_chrome_tabs", self.close_tabs),
            mock.patch.object(dash, "_chrome_tabs_start",
                              side_effect=lambda fn: fn()),
            mock.patch.object(dash.curses, "color_pair", return_value=0),
            mock.patch.object(dash.curses, "getmouse",
                              side_effect=lambda: self.clicks.pop(0)),
            mock.patch.object(dash, "DASH_PREFS_FILE", self.prefs_file),
            mock.patch.object(dash, "_read_mem_processes",
                              side_effect=lambda: list(self.procs)),
            mock.patch.object(dash, "running_apps", side_effect=lambda: self.apps),
            mock.patch.object(dash, "_fetch_process_commands", return_value={}),
            mock.patch.object(dash, "_get_system_ram",
                              return_value="RAM: 1.0GB / 8GB used"),
            mock.patch.object(dash, "_copy_to_clipboard", return_value=True),
            mock.patch.object(dash.os, "kill", self.kill),
            mock.patch.object(dash.os, "getpid", return_value=self.own_pid),
        ):
            p.start()
            self.addCleanup(p.stop)

    def prefs(self):
        return json.loads(self.prefs_file.read_text())

    def run_modal(self, keys, h=40, w=100, confirm=True):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (h, w)
        d._read_escape_seq = lambda: ""
        d._confirm = mock.Mock(return_value=confirm)
        d.flash_msg = ""
        d.frames = []
        it = iter(list(keys) + [ord("q")])
        d._getch = lambda: next(it)

        def snap():
            d.frames.append([
                (c.args[0], c.args[1], c.args[2], c.args[4])
                for c in d.scr.addnstr.call_args_list
            ])
            d.scr.addnstr.reset_mock()

        d.scr.refresh.side_effect = snap
        d._show_top_memory()
        return d

    def click(self, x, y):
        self.clicks.append((0, x, y, 0, curses.BUTTON1_CLICKED))
        return curses.KEY_MOUSE


class ModeSwitchTests(ModalBase):
    def test_opens_on_processes_with_the_switch_in_the_title_row(self):
        d = self.run_modal([])
        frame = d.frames[0]
        self.assertTrue(frame_has(frame, "RSS  Process"))
        self.assertTrue(frame_has(frame, "python3 (2)"))
        y, _x, attr = find_piece(frame, "[Processes]")
        self.assertEqual(attr, curses.A_REVERSE | curses.A_BOLD)
        self.assertEqual(find_piece(frame, " Apps ")[2], 0)
        self.assertEqual(find_piece(frame, " Apps ")[0], y)
        self.assertIn(" Memory  [Processes]  Apps   Tab=switch ", frame_text(frame)[y])
        self.assertIn("RAM: 1.0GB / 8GB used", frame_text(frame)[y])

    def test_tab_flips_to_apps_by_plain_name(self):
        d = self.run_modal([TAB])
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "Application"))
        text = frame_text(frame)
        chrome = text[row_y(frame, "Google Chrome")]
        self.assertIn("1.3G  ▸ Google Chrome ", chrome)
        self.assertNotIn("(2)", chrome)
        self.assertIn(" 300M    Slack ", text[row_y(frame, "Slack")])
        # The app's display name, not its folder's.
        self.assertTrue(frame_has(frame, "    Pages "))
        self.assertFalse(frame_has(frame, "Pages Creator Studio"))
        self.assertFalse(frame_has(frame, "python3"))
        self.assertFalse(frame_has(frame, "Dock"))
        self.assertEqual(find_piece(frame, "[Apps]")[2],
                         curses.A_REVERSE | curses.A_BOLD)
        self.assertEqual(find_piece(frame, " Processes ")[2], 0)
        self.assertTrue(frame_has(frame, "K=quit  x=force quit"))

    def test_the_hint_names_the_keys_of_the_open_list(self):
        d = self.run_modal([])
        self.assertTrue(frame_has(d.frames[0], "K=stop  x=kill"))

    def test_tab_again_goes_back(self):
        d = self.run_modal([TAB, TAB])
        self.assertTrue(frame_has(d.frames[-1], "python3 (2)"))
        self.assertEqual(self.prefs()["mem_modal_mode"], "processes")

    def test_shift_tab_flips_too(self):
        d = self.run_modal([curses.KEY_BTAB])
        self.assertTrue(frame_has(d.frames[-1], "Application"))

    def test_the_list_is_remembered(self):
        self.run_modal([TAB])
        self.assertEqual(self.prefs()["mem_modal_mode"], "apps")
        d = self.run_modal([])
        self.assertTrue(frame_has(d.frames[0], "Application"))

    def test_other_prefs_are_kept_and_a_junk_pref_is_ignored(self):
        self.prefs_file.write_text(json.dumps(
            {"job_scope": "all", "mem_modal_mode": "nonsense"}
        ))
        d = self.run_modal([])
        self.assertTrue(frame_has(d.frames[0], "RSS  Process"))
        self.run_modal([TAB])
        self.assertEqual(self.prefs(), {"job_scope": "all", "mem_modal_mode": "apps"})

    def test_a_click_on_the_switch_picks_that_list(self):
        probe = self.run_modal([])
        y, x, _ = find_piece(probe.frames[0], " Apps ")
        py, px, _ = find_piece(probe.frames[0], "[Processes]")
        d = self.run_modal([self.click(x + 1, y)])
        self.assertTrue(frame_has(d.frames[-1], "Application"))
        self.assertEqual(self.prefs()["mem_modal_mode"], "apps")
        # The switch stays where it was, so the next click needs no aim.
        self.assertEqual(find_piece(d.frames[-1], "[Apps]")[:2], (y, x))
        # A click on the list that is already open changes nothing.
        self.prefs_file.unlink()
        d = self.run_modal([self.click(x + 1, y), self.click(x + 1, y)])
        self.assertTrue(frame_has(d.frames[-1], "Application"))
        self.prefs_file.unlink()
        d = self.run_modal([self.click(x + 1, y), self.click(px, py)])
        self.assertTrue(frame_has(d.frames[-1], "RSS  Process"))

    def test_a_resize_centres_the_box_again(self):
        d = self.run_modal([TAB, curses.KEY_RESIZE])
        top = lambda frame: min(y for y, _x, _t, _a in frame)
        self.assertEqual(top(d.frames[1]), top(d.frames[0]))
        self.assertGreater(top(d.frames[2]), top(d.frames[1]))

    def test_a_click_beside_the_switch_does_nothing(self):
        probe = self.run_modal([])
        y, x, _ = find_piece(probe.frames[0], " Apps ")
        d = self.run_modal([self.click(x + len(" Apps "), y)])
        self.assertTrue(frame_has(d.frames[-1], "RSS  Process"))

    def test_each_list_keeps_its_own_cursor(self):
        d = self.run_modal([curses.KEY_DOWN, TAB, curses.KEY_DOWN,
                            curses.KEY_DOWN, TAB])
        self.assertIn("python3 (2)", selected_line(d.frames[-1]))
        d = self.run_modal([curses.KEY_DOWN, TAB, curses.KEY_DOWN,
                            curses.KEY_DOWN, TAB, TAB])
        self.assertIn("Pages", selected_line(d.frames[-1]))

    def test_open_rows_keep_their_commands_over_a_flip(self):
        cmds = {400: "python3 serve.py --port 8000", 401: "python3 worker.py"}
        with mock.patch.object(dash, "_fetch_process_commands",
                               side_effect=lambda pids: {p: cmds[p] for p in pids}) as fetch:
            d = self.run_modal([curses.KEY_DOWN, ENTER, TAB, TAB])
        self.assertTrue(frame_has(d.frames[2], "python3 serve.py --port 8000"))
        self.assertFalse(frame_has(d.frames[3], "serve.py"))
        self.assertTrue(frame_has(d.frames[4], "python3 serve.py --port 8000"))
        self.assertTrue(frame_has(d.frames[4], "python3 worker.py"))
        fetch.assert_called_once()

    def test_one_refresh_per_frame(self):
        d = self.run_modal([TAB])
        self.assertEqual(d.scr.refresh.call_count, len(d.frames))
        self.assertEqual(len(d.frames), 2)


class AppRowTests(ModalBase):
    def test_enter_lists_the_processes_of_an_app(self):
        d = self.run_modal([TAB, ENTER])
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "▾ Google Chrome"))
        self.assertTrue(frame_has(frame, "101"))
        self.assertTrue(frame_has(frame, "Google Chrome Helper (Renderer)"))

    def test_a_click_on_a_row_selects_it(self):
        self.run_modal([TAB])  # leaves the modal on Apps
        probe = self.run_modal([])
        self.assertIn("Google Chrome", selected_line(probe.frames[0]))
        y = row_y(probe.frames[0], "Slack")
        d = self.run_modal([self.click(30, y)])
        self.assertIn("Slack", selected_line(d.frames[-1]))

    def test_k_quits_the_apps_own_process_only(self):
        d = self.run_modal([TAB, ord("K")])
        title, items = d._confirm.call_args.args
        self.assertEqual(title, "Quit Google Chrome?")
        self.assertEqual(len(items), 3)
        self.assertIn("100", items[0])
        self.assertIn("Google Chrome", items[0])
        self.assertEqual(items[1], "Its 1 other process ends with it")
        self.assertIn("SIGTERM", items[2])
        self.kill.assert_called_once_with(100, signal.SIGTERM)
        self.assertTrue(frame_has(d.frames[-1], "Quit Google Chrome"))

    def test_x_force_quits_it(self):
        d = self.run_modal([TAB, ord("x")])
        title, items = d._confirm.call_args.args
        self.assertEqual(title, "Force quit Google Chrome?")
        self.assertEqual(len(items), 2)
        self.kill.assert_called_once_with(100, signal.SIGKILL)
        self.assertTrue(frame_has(d.frames[-1], "Force quit Google Chrome"))

    def test_nothing_is_signalled_when_the_confirm_is_declined(self):
        self.run_modal([TAB, ord("K")], confirm=False)
        self.kill.assert_not_called()

    def test_an_app_with_one_process_has_no_helper_line(self):
        d = self.run_modal([TAB, curses.KEY_DOWN, ord("x")])
        title, items = d._confirm.call_args.args
        self.assertEqual(title, "Force quit Slack?")
        self.assertEqual(len(items), 1)
        self.kill.assert_called_once_with(200, signal.SIGKILL)

    def test_a_failed_signal_is_reported(self):
        self.kill.side_effect = PermissionError()
        d = self.run_modal([TAB, ord("K")])
        self.assertTrue(frame_has(d.frames[-1], "Could not signal Google Chrome"))

    def test_k_on_a_process_inside_an_app_stops_that_process(self):
        d = self.run_modal([TAB, ENTER, curses.KEY_DOWN, ord("K")])
        self.assertEqual(
            d._confirm.call_args.args[0],
            "Stop PID 101 (Google Chrome Helper (Renderer))?",
        )
        self.kill.assert_called_once_with(101, signal.SIGTERM)

    def test_processes_list_still_stops_the_whole_group(self):
        d = self.run_modal([curses.KEY_DOWN, ord("K")])
        self.assertEqual(d._confirm.call_args.args[0], "Stop python3 (2 processes)?")
        self.assertEqual(
            [c.args for c in self.kill.call_args_list],
            [(400, signal.SIGTERM), (401, signal.SIGTERM)],
        )

    def test_copy_names_the_app(self):
        d = self.run_modal([TAB, ord("c")])
        self.assertTrue(
            frame_has(d.frames[-1], "Copied: Google Chrome (2 processes, 1.3G)")
        )


class HostAppTests(ModalBase):
    """The dashboard runs in a shell under Slack (stand-in for a terminal)."""

    procs = PROCS + [
        proc(250, 5, "/bin/zsh", ppid=200),
        proc(ModalBase.own_pid, 30, "/usr/bin/python3", ppid=250),
    ]

    def test_the_confirm_says_the_dashboard_closes_too(self):
        d = self.run_modal([TAB, curses.KEY_DOWN, ord("x")])
        title, items = d._confirm.call_args.args
        self.assertEqual(title, "Force quit Slack?")
        self.assertEqual(items[-1], "This dashboard runs inside it and closes too")

    def test_other_apps_carry_no_such_line(self):
        d = self.run_modal([TAB, ord("x")])
        self.assertNotIn("dashboard", " ".join(d._confirm.call_args.args[1]))


class FallbackTests(ModalBase):
    apps = None

    def test_without_lsappinfo_apps_come_from_the_process_paths(self):
        d = self.run_modal([TAB])
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "Google Chrome"))
        self.assertTrue(frame_has(frame, "Pages Creator Studio"))
        self.assertFalse(frame_has(frame, "Dock"))


class NoAppsTests(ModalBase):
    procs = [proc(400, 700, "/usr/bin/python3")]
    apps = None

    def test_an_empty_list_says_so_and_keys_do_nothing(self):
        d = self.run_modal([TAB, ord("K"), ENTER, curses.KEY_DOWN, ord("c")])
        self.assertTrue(frame_has(d.frames[1], "No applications found"))
        self.assertTrue(frame_has(d.frames[2], "Select a process or group first"))
        d._confirm.assert_not_called()
        self.kill.assert_not_called()


class SmallScreenTests(ModalBase):
    def test_narrow_screen_keeps_every_line_inside_the_box(self):
        for keys in ([], [TAB], [TAB, ENTER]):
            d = self.run_modal(keys, h=12, w=44)
            frame = d.frames[-1]
            widths = {len(line) for line in frame_text(frame).values()}
            self.assertEqual(widths, {40}, keys)
            self.assertTrue(frame_has(frame, "Apps"))
            self.assertTrue(frame_has(frame, "←/Esc/q=close"))


# ── Chrome tabs ─────────────────────────────────────────────────────────────

def tab(tab_id, title, url, active=False):
    return {"id": tab_id, "title": title, "url": url, "active": active}


def window(win_id, index, tabs, incognito=False, name=""):
    return {"id": win_id, "index": index, "incognito": incognito,
            "name": name, "tabs": tabs}


def two_windows():
    return [
        window("11", 1, [
            tab("101", "Inbox", "https://mail.example.com/u/0"),
            tab("102", "Pull request 5 · 日本語のページ",
                "https://www.github.com/o/r/pull/5", active=True),
        ]),
        window("12", 2, [
            tab("201", "Search", "https://www.example.org/?q=1", active=True),
        ], incognito=True),
    ]


# What the tab script prints for two_windows().
TABS_JSON = json.dumps({"windows": [
    {"id": "11", "mode": "normal", "name": "", "active": 2,
     "ids": ["101", "102"],
     "titles": ["Inbox", "Pull request 5 · 日本語のページ"],
     "urls": ["https://mail.example.com/u/0",
              "https://www.github.com/o/r/pull/5"]},
    {"id": "12", "mode": "incognito", "name": "", "active": 1,
     "ids": ["201"], "titles": ["Search"],
     "urls": ["https://www.example.org/?q=1"]},
]})

CHROME_GROUP = {"name": "Google Chrome", "bundle": CHROME, "app": True, "count": 2}


def script_result(stdout="", returncode=0, stderr=""):
    return SimpleNamespace(stdout=stdout, returncode=returncode, stderr=stderr)


class ChromeScriptTests(unittest.TestCase):
    def on_macos(self):
        p = mock.patch.object(dash.sys, "platform", "darwin")
        p.start()
        self.addCleanup(p.stop)

    def test_tabs_are_read_with_one_osascript_call(self):
        self.on_macos()
        run = mock.Mock(return_value=script_result(TABS_JSON))
        answer = dash.chrome_tabs(CHROME, run=run)
        self.assertEqual(answer, {"windows": two_windows(), "error": ""})
        self.assertEqual(
            run.call_args.args[0],
            [dash.OSASCRIPT, "-l", "JavaScript", "-", CHROME],
        )
        self.assertEqual(run.call_args.kwargs["input"], dash._CHROME_TABS_JXA)
        self.assertEqual(run.call_args.kwargs["timeout"], dash.CHROME_SCRIPT_TIMEOUT)

    def test_parse_cleans_titles_and_skips_junk(self):
        windows = dash.parse_chrome_tabs({"windows": [
            "junk",
            {"id": 3, "ids": []},
            {"id": 4, "ids": [7, 8], "titles": ["a\n\tb  c"], "urls": "junk"},
        ]})
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0]["id"], "4")
        self.assertEqual(windows[0]["index"], 1)
        self.assertEqual(
            windows[0]["tabs"],
            [tab("7", "a b c", ""), tab("8", "", "")],
        )
        self.assertEqual(dash.parse_chrome_tabs({"windows": "junk"}), [])
        self.assertEqual(dash.parse_chrome_tabs({}), [])

    def test_a_refused_permission_says_where_to_allow_it(self):
        self.on_macos()
        stderr = ("execution error: Error: Not authorized to send Apple "
                  "events to Google Chrome. (-1743)")
        for run in (
            mock.Mock(return_value=script_result(returncode=1, stderr=stderr)),
            mock.Mock(return_value=script_result(json.dumps({"error": stderr}))),
        ):
            answer = dash.chrome_tabs(CHROME, run=run)
            self.assertEqual(answer["windows"], [])
            self.assertEqual(answer["error"], dash.CHROME_ERR_AUTOMATION)
            self.assertIn("Automation", answer["error"])

    def test_other_failures_are_one_plain_line(self):
        self.on_macos()
        cases = [
            (mock.Mock(side_effect=subprocess.TimeoutExpired("osascript", 10)),
             dash.CHROME_ERR_TIMEOUT),
            (mock.Mock(side_effect=OSError("no osascript")),
             dash.CHROME_ERR_UNREACHABLE),
            (mock.Mock(return_value=script_result('{"error": "not-running"}')),
             dash.CHROME_ERR_NOT_RUNNING),
            (mock.Mock(return_value=script_result("not json")),
             "Chrome's answer could not be read"),
            (mock.Mock(return_value=script_result("[1]")),
             "Chrome's answer could not be read"),
            (mock.Mock(return_value=script_result(
                returncode=1, stderr="warning\nexecution error: boom (-50)\n")),
             "execution error: boom (-50)"),
            (mock.Mock(return_value=script_result(returncode=1)),
             dash.CHROME_ERR_UNREACHABLE),
        ]
        for run, error in cases:
            self.assertEqual(
                dash.chrome_tabs(CHROME, run=run), {"windows": [], "error": error}
            )

    def test_nothing_runs_off_macos(self):
        run = mock.Mock()
        with mock.patch.object(dash.sys, "platform", "linux"):
            self.assertEqual(dash.chrome_tabs(CHROME, run=run)["windows"], [])
            self.assertTrue(dash.close_chrome_tabs(CHROME, "11", ["101"], run=run)["error"])
            self.assertFalse(dash.chrome_tabs_supported())
        run.assert_not_called()

    def test_close_names_the_window_and_the_tabs(self):
        self.on_macos()
        run = mock.Mock(return_value=script_result('{"closed": ["Inbox", "a\\nb"]}'))
        answer = dash.close_chrome_tabs(CHROME, 11, ["101", 102], run=run)
        self.assertEqual(answer, {"closed": ["Inbox", "a b"], "error": ""})
        self.assertEqual(
            run.call_args.args[0],
            [dash.OSASCRIPT, "-l", "JavaScript", "-", CHROME, "11", "101", "102"],
        )
        self.assertEqual(run.call_args.kwargs["input"], dash._CHROME_CLOSE_JXA)

    def test_close_reports_a_failure(self):
        self.on_macos()
        run = mock.Mock(side_effect=subprocess.TimeoutExpired("osascript", 10))
        self.assertEqual(
            dash.close_chrome_tabs(CHROME, "11", ["101"], run=run),
            {"closed": [], "error": dash.CHROME_ERR_TIMEOUT},
        )

    def test_close_messages(self):
        msg = dash.close_tabs_message
        self.assertEqual(msg({"closed": ["Inbox"], "error": ""}, 1), "Closed tab: Inbox")
        self.assertEqual(msg({"closed": [""], "error": ""}, 1), "Closed tab: (no title)")
        self.assertEqual(msg({"closed": [], "error": ""}, 1), "Already closed")
        self.assertEqual(msg({"closed": ["a", "b"], "error": ""}, 2), "Closed 2 tabs")
        self.assertEqual(
            msg({"closed": ["a"], "error": ""}, 3),
            "Closed 1 of 3 tabs (the rest were gone)",
        )
        self.assertEqual(
            msg({"closed": [], "error": "Chrome did not answer"}, 1),
            "Could not close: Chrome did not answer",
        )


# A stand-in for JXA's Application object, enough of it for the two scripts:
# windows by index, `tabs` with one call per property for every tab, close().
FAKE_CHROME_JS = r"""
function elements(list) {
    const arr = list.slice();
    for (const key of ["id", "title", "url"]) {
        arr[key] = () => list.map((item) => item[key]());
    }
    return arr;
}
function makeWindow(id, mode, active, tabs) {
    const win = {live: []};
    for (const [tabId, title, url] of tabs) {
        const t = {id: () => tabId, title: () => title, url: () => url};
        t.close = () => { win.live.splice(win.live.indexOf(t), 1); };
        win.live.push(t);
    }
    win.id = () => id;
    win.mode = () => mode;
    win.activeTabIndex = () => active;
    win.givenName = () => "";
    Object.defineProperty(win, "tabs", {get: () => elements(win.live)});
    return win;
}
const state = {running: true, denied: false, windows: [
    makeWindow(11, "normal", 2, [
        [101, "Inbox", "https://mail.example.com/u/0"],
        [102, "Pull request 5 · 日本語のページ", "https://www.github.com/o/r/pull/5"],
    ]),
    makeWindow(12, "incognito", 1, [[201, "Search", "https://www.example.org/?q=1"]]),
]};
function Application(path) {
    return {
        running: () => state.running,
        get windows() {
            if (state.denied) {
                const err = new Error("Not authorized to send Apple events to Google Chrome.");
                err.errorNumber = -1743;
                throw err;
            }
            return state.windows.filter((w) => w.live.length);
        },
    };
}
function load(source) { return new Function("Application", source + "; return run;")(Application); }
const [setup, ...calls] = JSON.parse(require("fs").readFileSync(0, "utf8"));
Object.assign(state, setup);
console.log(JSON.stringify(calls.map(([source, argv]) => JSON.parse(load(source)(argv)))));
"""


@unittest.skipUnless(shutil.which("node"), "needs node to run the scripts")
class ChromeScriptLogicTests(unittest.TestCase):
    """The two scripts themselves, run by node against a stand-in Chrome.
    What they say to the real Chrome is not covered here."""

    def run_calls(self, calls, **setup):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake-chrome.js"
            fake.write_text(FAKE_CHROME_JS)
            out = subprocess.run(
                ["node", str(fake)], input=json.dumps([setup] + calls),
                capture_output=True, encoding="utf-8", timeout=30,
            )
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def tabs_call(self):
        return [dash._CHROME_TABS_JXA, [CHROME]]

    def close_call(self, window_id, *tab_ids):
        return [dash._CHROME_CLOSE_JXA, [CHROME, window_id, *tab_ids]]

    def test_the_tab_script_lists_every_window(self):
        (answer,) = self.run_calls([self.tabs_call()])
        self.assertEqual(answer, json.loads(TABS_JSON))
        self.assertEqual(dash.parse_chrome_tabs(answer), two_windows())

    def test_the_close_script_closes_only_the_tabs_named(self):
        closed, after = self.run_calls(
            [self.close_call("11", "101", "999"), self.tabs_call()]
        )
        self.assertEqual(closed, {"closed": ["Inbox"]})
        windows = dash.parse_chrome_tabs(after)
        self.assertEqual([t["id"] for t in windows[0]["tabs"]], ["102"])
        self.assertEqual([t["id"] for t in windows[1]["tabs"]], ["201"])

    def test_a_tab_id_is_only_looked_for_in_its_window(self):
        closed, after = self.run_calls(
            [self.close_call("12", "101"), self.tabs_call()]
        )
        self.assertEqual(closed, {"closed": []})
        self.assertEqual(dash.parse_chrome_tabs(after), two_windows())

    def test_closing_every_tab_of_a_window_closes_it(self):
        closed, after = self.run_calls(
            [self.close_call("11", "101", "102"), self.tabs_call()]
        )
        self.assertEqual(closed["closed"], ["Inbox", "Pull request 5 · 日本語のページ"])
        self.assertEqual([w["id"] for w in dash.parse_chrome_tabs(after)], ["12"])

    def test_a_chrome_that_is_not_running_is_not_started(self):
        answers = self.run_calls(
            [self.tabs_call(), self.close_call("11", "101")], running=False
        )
        self.assertEqual(answers, [{"error": "not-running"}] * 2)

    def test_a_refused_permission_comes_back_as_an_error(self):
        for answer in self.run_calls(
            [self.tabs_call(), self.close_call("11", "101")], denied=True
        ):
            self.assertEqual(
                dash.chrome_error_text(answer["error"]), dash.CHROME_ERR_AUTOMATION
            )


class ChromeRowTests(unittest.TestCase):
    def test_only_chrome_app_rows_have_tabs(self):
        self.assertTrue(dash.is_chrome_app(CHROME_GROUP))
        self.assertTrue(dash.is_chrome_app(
            {"app": True, "bundle": "/Users/me/Applications/Google Chrome Canary.app"}
        ))
        self.assertFalse(dash.is_chrome_app({"app": True, "bundle": SLACK}))
        self.assertFalse(dash.is_chrome_app({"app": True, "bundle": ""}))
        # The Processes list's "Google Chrome" group is not the app row.
        self.assertFalse(dash.is_chrome_app({"name": "Google Chrome"}))

    def test_host_of_a_url(self):
        self.assertEqual(dash.tab_host("https://www.github.com/o/r"), "github.com")
        self.assertEqual(dash.tab_host("http://localhost:3000/x"), "localhost")
        self.assertEqual(dash.tab_host("chrome://newtab/"), "chrome://newtab/")
        self.assertEqual(dash.tab_host(""), "")

    def test_one_window_has_no_window_row(self):
        result = {"windows": two_windows()[:1], "error": ""}
        rows = dash.chrome_tab_rows(result, CHROME_GROUP, 60)
        self.assertEqual([r[0] for r in rows], ["tab_note", "tab", "tab"])
        self.assertEqual(rows[0], ("tab_note", "Tabs (2)", False))
        self.assertEqual(rows[1][3], {"bundle": CHROME, "group": "Google Chrome", "depth": 0})
        self.assertTrue(rows[1][-1])

    def test_several_windows_cluster_their_tabs(self):
        result = {"windows": two_windows(), "error": ""}
        rows = dash.chrome_tab_rows(result, CHROME_GROUP, 60)
        self.assertEqual(
            [r[0] for r in rows],
            ["tab_note", "tab_win", "tab", "tab", "tab_win", "tab"],
        )
        self.assertEqual(rows[0][1], "Tabs (3 in 2 windows)")
        self.assertEqual(dash.chrome_window_label(rows[1][1]), "Window 1 · 2 tabs")
        self.assertEqual(
            dash.chrome_window_label(rows[4][1]), "Window 2 · 1 tab · incognito"
        )
        self.assertEqual(rows[5][2]["id"], "12")
        self.assertEqual(rows[5][3]["depth"], 1)

    def test_a_named_window_shows_its_name(self):
        win = window("9", 3, [tab("1", "a", "")], name="Work")
        self.assertEqual(dash.chrome_window_label(win), "Window 3 · 1 tab · Work")

    def test_notes_for_no_answer_yet_an_error_and_no_tabs(self):
        self.assertEqual(
            dash.chrome_tab_rows(None, CHROME_GROUP, 60),
            [("tab_note", "Tabs: asking Chrome…", False)],
        )
        self.assertEqual(
            dash.chrome_tab_rows({"windows": [], "error": ""}, CHROME_GROUP, 60),
            [("tab_note", "Tabs: none open", False)],
        )
        rows = dash.chrome_tab_rows(
            {"windows": [], "error": dash.CHROME_ERR_AUTOMATION}, CHROME_GROUP, 40
        )
        self.assertGreater(len(rows), 1)
        self.assertTrue(all(r[0] == "tab_note" and not r[-1] for r in rows))
        self.assertTrue(all(dash.display_width(r[1]) <= 40 for r in rows))
        self.assertEqual(
            " ".join(r[1] for r in rows), f"Tabs: {dash.CHROME_ERR_AUTOMATION}"
        )

    def test_a_tab_row_is_exactly_as_wide_as_asked(self):
        wide = tab("1", "日本語のページ" * 6, "https://www.example.com/a", active=True)
        for cells in (0, 5, 16, 33, 60, 100):
            for depth in (0, 1):
                parts = dash.chrome_tab_cells(wide, depth, cells)
                self.assertEqual(dash.display_width("".join(parts)), cells, (cells, depth))

    def test_a_tab_row_has_the_mark_the_title_and_the_site(self):
        lead, host, tail = dash.chrome_tab_cells(two_windows()[0]["tabs"][1], 1, 80)
        self.assertEqual(lead, " " * 15 + "● Pull request 5 · 日本語のページ  ")
        self.assertEqual(host, "github.com")
        lead, host, _ = dash.chrome_tab_cells(two_windows()[0]["tabs"][0], 0, 80)
        self.assertEqual(lead, " " * 13 + "  Inbox  ")
        self.assertEqual(host, "mail.example.com")

    def test_a_long_title_is_cut_before_the_site(self):
        long_tab = tab("1", "x" * 200, "https://example.com/")
        lead, host, tail = dash.chrome_tab_cells(long_tab, 0, 70)
        self.assertTrue(lead.rstrip().endswith("…"))
        self.assertEqual(host, "example.com")
        self.assertEqual(tail, "")

    def test_a_narrow_row_drops_the_site_and_a_tab_with_no_title_shows_its_url(self):
        lead, host, _ = dash.chrome_tab_cells(tab("1", "Inbox", "https://example.com/"), 0, 30)
        self.assertEqual(host, "")
        lead, host, _ = dash.chrome_tab_cells(tab("1", "", "chrome://newtab/"), 0, 80)
        self.assertIn("chrome://newtab/", lead)
        self.assertEqual(host, "")

    def test_the_cursor_follows_its_tab(self):
        result = {"windows": two_windows(), "error": ""}
        rows = dash.chrome_tab_rows(result, CHROME_GROUP, 60)
        key = dash.mem_row_key(rows[3])
        self.assertEqual(key, ("tab", CHROME, "11", "102"))
        self.assertEqual(dash.mem_row_key(rows[1]), ("tab_win", CHROME, "11"))
        self.assertIsNone(dash.mem_row_key(rows[0]))
        self.assertIsNone(dash.mem_row_key(("group", CHROME_GROUP, True)))
        self.assertEqual(dash.follow_mem_row(rows, 3, key), 3)
        result["windows"][0]["tabs"].pop(0)
        fewer = dash.chrome_tab_rows(result, CHROME_GROUP, 60)
        self.assertEqual(dash.follow_mem_row(fewer, 3, key), 2)
        # A tab that is gone, or a row that is no tab: the cursor stays.
        self.assertEqual(dash.follow_mem_row(fewer, 3, ("tab", CHROME, "11", "101")), 3)
        self.assertEqual(dash.follow_mem_row(fewer, 3, None), 3)
        self.assertEqual(dash.follow_mem_row([], 3, key), 3)

    def test_what_a_close_asks_for(self):
        rows = dash.chrome_tab_rows(
            {"windows": two_windows(), "error": ""}, CHROME_GROUP, 60
        )
        self.assertEqual(
            dash.close_tabs_request(rows[2]),
            (CHROME, "11", ["101"], "Close this Chrome tab?",
             ["Inbox", "https://mail.example.com/u/0"]),
        )
        self.assertEqual(
            dash.close_tabs_request(rows[1]),
            (CHROME, "11", ["101", "102"], "Close Chrome window 1 (2 tabs)?",
             ["Inbox", "Pull request 5 · 日本語のページ"]),
        )


class ChromeWatchTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.started = []
        self.answer = {"windows": two_windows(), "error": ""}
        self.read = mock.Mock(side_effect=lambda bundle: self.answer)
        for p in (
            mock.patch.object(dash.time, "monotonic", side_effect=lambda: self.now),
            mock.patch.object(dash, "chrome_tabs", self.read),
            mock.patch.object(dash, "_chrome_tabs_start", self.started.append),
        ):
            p.start()
            self.addCleanup(p.stop)

    def finish(self):
        self.started.pop(0)()

    def test_one_read_at_a_time_then_again_when_it_is_old(self):
        watch = dash.ChromeTabsWatch(CHROME)
        self.assertIsNone(watch.result)
        watch.poll()
        watch.poll()
        self.assertEqual(len(self.started), 1)
        self.finish()
        self.assertEqual(watch.result, self.answer)
        self.read.assert_called_once_with(CHROME)
        watch.poll()
        self.assertEqual(self.started, [])
        self.now += dash.CHROME_TABS_REFRESH_SECS
        watch.poll()
        self.assertEqual(len(self.started), 1)

    def test_a_failed_read_waits_longer(self):
        self.answer = {"windows": [], "error": "Chrome did not answer"}
        watch = dash.ChromeTabsWatch(CHROME)
        watch.poll()
        self.finish()
        self.now += dash.CHROME_TABS_REFRESH_SECS
        watch.poll()
        self.assertEqual(self.started, [])
        self.now += dash.CHROME_TABS_RETRY_SECS
        watch.poll()
        self.assertEqual(len(self.started), 1)

    def test_refresh_reads_again_at_once(self):
        watch = dash.ChromeTabsWatch(CHROME)
        watch.poll()
        self.finish()
        watch.refresh()
        watch.poll()
        self.assertEqual(len(self.started), 1)

    def test_refresh_during_a_read_reads_once_more(self):
        watch = dash.ChromeTabsWatch(CHROME)
        watch.poll()
        watch.refresh()
        self.finish()
        watch.poll()
        self.assertEqual(len(self.started), 1)

    def test_a_read_that_raises_is_an_error_row(self):
        self.read.side_effect = RuntimeError("boom")
        watch = dash.ChromeTabsWatch(CHROME)
        watch.poll()
        self.finish()
        self.assertEqual(watch.result["error"], dash.CHROME_ERR_UNREACHABLE)
        self.assertFalse(watch.busy)


class ChromeTabTests(ModalBase):
    """Apps list, Chrome opened: [TAB, ENTER] leaves the cursor on Chrome."""
    tabs_on = True
    OPEN = [TAB, ENTER]
    gone_from_read = 0  # the read from which the first tab is gone

    def setUp(self):
        super().setUp()
        self.windows = two_windows()
        self.tabs_error = ""
        self.reads = []

        def close(bundle, window_id, tab_ids):
            closed = []
            for win in self.windows:
                if win["id"] == window_id:
                    closed = [t["title"] for t in win["tabs"] if t["id"] in tab_ids]
                    win["tabs"] = [t for t in win["tabs"] if t["id"] not in tab_ids]
            self.windows = [w for w in self.windows if w["tabs"]]
            return {"closed": closed, "error": ""}

        self.close_tabs.side_effect = close

    def read_tabs(self, bundle):
        self.reads.append(bundle)
        if len(self.reads) == self.gone_from_read:
            self.windows[0]["tabs"].pop(0)
        windows = [dict(w, tabs=list(w["tabs"])) for w in self.windows]
        return {"windows": windows, "error": self.tabs_error}

    def lines(self, frame):
        return [line for _y, line in sorted(frame_text(frame).items())]

    def test_chrome_lists_its_tabs_by_window_above_its_processes(self):
        d = self.run_modal(self.OPEN)
        text = self.lines(d.frames[-1])
        wanted = [
            "▾ Google Chrome",
            "Tabs (3 in 2 windows)",
            "Window 1 · 2 tabs",
            "  Inbox  mail.example.com",
            "● Pull request 5 · 日本語のページ  github.com",
            "Window 2 · 1 tab · incognito",
            "● Search  example.org",
            "Processes (2)",
            "Google Chrome Helper (Renderer)",
        ]
        at = [next(i for i, line in enumerate(text) if w in line) for w in wanted]
        self.assertEqual(at, sorted(at))
        self.assertEqual(self.reads, [CHROME])

    def test_one_window_lists_tabs_with_no_window_row(self):
        self.windows = self.windows[:1]
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN])
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "Tabs (2)"))
        self.assertFalse(frame_has(frame, "Window 1"))
        self.assertIn("Inbox", selected_line(frame))

    def test_a_folded_chrome_and_other_apps_ask_nothing(self):
        d = self.run_modal([TAB, curses.KEY_DOWN, ENTER])  # Slack
        self.assertFalse(frame_has(d.frames[-1], "Tabs"))
        self.assertEqual(self.reads, [])

    def test_the_processes_list_has_no_tabs(self):
        self.procs = PROCS + [proc(102, 10, CHROME + "/Contents/MacOS/Google Chrome")]
        d = self.run_modal([curses.KEY_DOWN, curses.KEY_DOWN, ENTER])
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "▾ Google Chrome (2)"))
        self.assertFalse(frame_has(frame, "Tabs"))
        self.assertEqual(self.reads, [])

    def test_the_hint_names_tabs_only_on_chrome(self):
        d = self.run_modal([TAB, curses.KEY_DOWN], w=140)
        self.assertTrue(frame_has(d.frames[1], "Enter/→=tabs"))
        self.assertFalse(frame_has(d.frames[1], "Enter/→=expand"))
        self.assertTrue(frame_has(d.frames[2], "Enter/→=expand"))  # Slack

    def test_the_hint_on_a_tab_and_on_a_window(self):
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN], w=140)
        self.assertIn("Window 1", selected_line(d.frames[-2]))
        self.assertTrue(frame_has(d.frames[-2], "K/x=close window"))
        self.assertFalse(frame_has(d.frames[-2], "c=copy"))
        self.assertIn("Inbox", selected_line(d.frames[-1]))
        self.assertTrue(frame_has(d.frames[-1], "K/x=close tab"))
        self.assertTrue(frame_has(d.frames[-1], "c=copy URL"))
        self.assertFalse(frame_has(d.frames[-1], "K=quit"))

    def test_k_closes_the_tab_under_the_cursor(self):
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN, ord("K")])
        title, items = d._confirm.call_args.args
        self.assertEqual(title, "Close this Chrome tab?")
        self.assertEqual(items, ["Inbox", "https://mail.example.com/u/0"])
        self.close_tabs.assert_called_once_with(CHROME, "11", ["101"])
        self.kill.assert_not_called()
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "Closed tab: Inbox"))
        self.assertTrue(frame_has(frame, "Tabs (2 in 2 windows)"))
        self.assertFalse(frame_has(frame, "mail.example.com"))
        # The cursor is on the tab that took its place.
        self.assertIn("Pull request 5", selected_line(frame))

    def test_x_closes_it_too(self):
        self.run_modal(self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN, ord("x")])
        self.close_tabs.assert_called_once_with(CHROME, "11", ["101"])
        self.kill.assert_not_called()

    def test_nothing_is_closed_when_the_confirm_is_declined(self):
        d = self.run_modal(
            self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN, ord("K")], confirm=False
        )
        self.close_tabs.assert_not_called()
        self.assertTrue(frame_has(d.frames[-1], "mail.example.com"))

    def test_k_on_a_window_row_closes_every_tab_in_it(self):
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN, ord("K")])
        title, items = d._confirm.call_args.args
        self.assertEqual(title, "Close Chrome window 1 (2 tabs)?")
        self.assertEqual(items, ["Inbox", "Pull request 5 · 日本語のページ"])
        self.close_tabs.assert_called_once_with(CHROME, "11", ["101", "102"])
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "Closed 2 tabs"))
        self.assertTrue(frame_has(frame, "Tabs (1)"))
        self.assertFalse(frame_has(frame, "Window"))

    def test_a_failed_close_is_reported_and_the_tab_stays(self):
        self.close_tabs.side_effect = None
        self.close_tabs.return_value = {"closed": [], "error": "Chrome did not answer"}
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN, ord("K")])
        self.assertTrue(frame_has(d.frames[-1], "Could not close: Chrome did not answer"))
        self.assertTrue(frame_has(d.frames[-1], "mail.example.com"))

    def test_the_tabs_are_read_again_after_a_close(self):
        self.run_modal(self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN, ord("K")])
        self.assertEqual(self.reads, [CHROME, CHROME])

    def test_k_on_chrome_itself_still_quits_the_app(self):
        d = self.run_modal(self.OPEN + [ord("K")])
        self.assertEqual(d._confirm.call_args.args[0], "Quit Google Chrome?")
        self.kill.assert_called_once_with(100, signal.SIGTERM)
        self.close_tabs.assert_not_called()

    def test_k_on_a_chrome_process_still_stops_that_process(self):
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN] * 6 + [ord("K")])
        self.assertEqual(
            d._confirm.call_args.args[0],
            "Stop PID 101 (Google Chrome Helper (Renderer))?",
        )
        self.kill.assert_called_once_with(101, signal.SIGTERM)
        self.close_tabs.assert_not_called()

    def test_c_copies_the_url_of_a_tab(self):
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN, ord("c")])
        dash._copy_to_clipboard.assert_called_once_with("https://mail.example.com/u/0")
        self.assertTrue(frame_has(d.frames[-1], "Copied: https://mail.example.com/u/0"))

    def test_left_on_a_tab_folds_chrome(self):
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN, curses.KEY_LEFT])
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "▸ Google Chrome"))
        self.assertFalse(frame_has(frame, "Tabs"))
        self.assertIn("Google Chrome", selected_line(frame))

    def test_a_click_selects_a_tab(self):
        self.run_modal([TAB])  # leaves the modal on Apps
        probe = self.run_modal([ENTER])
        y = row_y(probe.frames[-1], "Search")
        d = self.run_modal([ENTER, self.click(30, y)])
        self.assertIn("Search", selected_line(d.frames[-1]))

    def test_the_cursor_stays_on_its_tab_when_one_above_it_closes(self):
        # Read on every frame; "Inbox" is gone from the fifth read on, the
        # frame after the cursor reached "Pull request 5".
        self.gone_from_read = 5
        with mock.patch.object(dash, "CHROME_TABS_REFRESH_SECS", 0):
            d = self.run_modal(self.OPEN + [curses.KEY_DOWN] * 3 + [-1])
        before, after = d.frames[-2:]
        self.assertTrue(frame_has(before, "mail.example.com"))
        self.assertIn("Pull request 5", selected_line(before))
        self.assertFalse(frame_has(after, "mail.example.com"))
        self.assertIn("Pull request 5", selected_line(after))

    def test_the_first_frame_says_it_is_asking(self):
        with mock.patch.object(dash, "_chrome_tabs_start"):
            d = self.run_modal(self.OPEN + [curses.KEY_DOWN])
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "Tabs: asking Chrome…"))
        self.assertTrue(frame_has(frame, "Processes (2)"))
        # No tab to stop on: the next row down is a process.
        self.assertIn("Google Chrome Helper (Renderer)", selected_line(frame))

    def test_a_refused_permission_is_explained_in_place_of_the_tabs(self):
        self.tabs_error = dash.CHROME_ERR_AUTOMATION
        d = self.run_modal(self.OPEN, w=80)
        text = " ".join(" ".join(self.lines(d.frames[-1])).split())
        self.assertIn("Tabs: macOS blocks this.", text)
        self.assertTrue(frame_has(d.frames[-1], "Automation"))
        self.assertTrue(frame_has(d.frames[-1], "Processes (2)"))

    def test_chrome_with_one_process_can_still_be_opened(self):
        self.procs = [p for p in PROCS if p["pid"] != 101]
        d = self.run_modal(self.OPEN)
        self.assertTrue(frame_has(d.frames[1], "▸ Google Chrome"))
        self.assertTrue(frame_has(d.frames[-1], "▾ Google Chrome"))
        self.assertTrue(frame_has(d.frames[-1], "Tabs (3 in 2 windows)"))

    def test_every_line_keeps_the_box_width_with_wide_titles(self):
        for w in (44, 80, 140):
            d = self.run_modal(self.OPEN + [curses.KEY_DOWN] * 3, h=30, w=w)
            for frame in d.frames[1:]:
                widths = {
                    dash.display_width(line) for line in frame_text(frame).values()
                }
                self.assertEqual(len(widths), 1, (w, widths))

    def test_one_refresh_per_frame_with_tabs_open(self):
        d = self.run_modal(self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN])
        self.assertEqual(d.scr.refresh.call_count, len(d.frames))
        self.assertEqual(len(d.frames), 5)


# ── Multi-select ───────────────────────────────────────────────────────────

SPACE = ord(" ")


class MultiSelectHelperTests(unittest.TestCase):
    def test_sel_key_for_each_row_type(self):
        g = {"name": "python3", "count": 2}
        self.assertEqual(
            dash._mem_sel_key(("group", g, True)), ("group", "python3")
        )
        child = {"pid": 100, "name": "python3", "rss": 1024}
        self.assertEqual(
            dash._mem_sel_key(("child_head", child, True)), ("child", 100)
        )
        ctx = {"bundle": CHROME, "group": "Google Chrome", "depth": 0}
        t = tab("101", "Inbox", "https://mail.example.com/u/0")
        win = window("11", 1, [t])
        self.assertEqual(
            dash._mem_sel_key((dash.ROW_TAB, t, win, ctx, True)),
            ("tab", CHROME, "11", "101"),
        )
        self.assertEqual(
            dash._mem_sel_key((dash.ROW_TAB_WINDOW, win, ctx, True)),
            ("win", CHROME, "11"),
        )
        self.assertIsNone(dash._mem_sel_key(("more", 5, "python3", True)))
        self.assertIsNone(dash._mem_sel_key(("note", "text", False)))
        self.assertIsNone(dash._mem_sel_key((dash.ROW_TAB_NOTE, "text", False)))

    def test_sel_line_replaces_first_char(self):
        self.assertEqual(dash._mem_sel_line("  hello"), "✓ hello")
        self.assertEqual(dash._mem_sel_line("    deep"), "✓   deep")

    def test_batch_plan_deduplicates_children_of_selected_groups(self):
        g = {
            "name": "python3", "count": 2, "children": [
                {"pid": 400, "name": "python3", "rss": 700 * MB},
                {"pid": 401, "name": "python3", "rss": 100 * MB},
            ],
        }
        vis = [
            ("group", g, True),
            ("child_head", g["children"][0], True),
            ("child_head", g["children"][1], True),
        ]
        # Select the group and one child: child should be deduplicated
        selected = {("group", "python3"), ("child", 400)}
        _, _, groups, procs = dash._mem_batch_plan(vis, selected)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(procs), 0)

    def test_batch_plan_deduplicates_tabs_of_selected_windows(self):
        t1 = tab("101", "Inbox", "https://mail.example.com/u/0")
        t2 = tab("102", "PR", "https://github.com/o/r/pull/5")
        win = window("11", 1, [t1, t2])
        ctx = {"bundle": CHROME, "group": "Google Chrome", "depth": 1}
        vis = [
            (dash.ROW_TAB_WINDOW, win, ctx, True),
            (dash.ROW_TAB, t1, win, ctx, True),
            (dash.ROW_TAB, t2, win, ctx, True),
        ]
        # Select the window and one tab: tab is deduplicated
        selected = {("win", CHROME, "11"), ("tab", CHROME, "11", "101")}
        tab_list, _, _, _ = dash._mem_batch_plan(vis, selected)
        self.assertEqual(len(tab_list), 1)
        self.assertEqual(sorted(tab_list[0][2]), ["101", "102"])

    def test_batch_confirm_builds_grouped_items(self):
        g = {
            "name": "Slack", "count": 1, "app": True, "pids": [200],
            "children": [{"pid": 200, "name": "Slack", "rss": 300 * MB}],
        }
        tab_list = [(CHROME, "11", ["101", "102"], ["Inbox", "PR"])]
        app_list = [(g, g["children"])]
        title, items = dash._mem_batch_confirm(
            tab_list, app_list, [], [], False, True, set(), 3,
        )
        self.assertEqual(title, "Quit 3 selected items?")
        self.assertIn("── 2 Chrome tabs ──", items)
        self.assertIn("  Inbox", items)
        self.assertIn("── 1 application ──", items)
        self.assertIn("  Slack", items)


class MultiSelectProcessTests(ModalBase):
    """Multi-select in the Processes list."""

    def test_space_toggles_selection_and_moves_down(self):
        d = self.run_modal([SPACE])
        # First frame: nothing selected. Second frame: first group selected,
        # cursor moved to second group.
        frame = d.frames[-1]
        # The first group should have the selection mark.
        text = frame_text(frame)
        lines_with_mark = [l for l in text.values() if dash.MEM_SEL_MARK in l]
        self.assertEqual(len(lines_with_mark), 1)
        # Cursor moved to the second group.
        self.assertNotIn(dash.MEM_SEL_MARK, selected_line(frame))

    def test_space_deselects(self):
        # Select then deselect: Space, Up, Space
        d = self.run_modal([SPACE, curses.KEY_UP, SPACE])
        frame = d.frames[-1]
        text = frame_text(frame)
        lines_with_mark = [l for l in text.values() if dash.MEM_SEL_MARK in l]
        self.assertEqual(len(lines_with_mark), 0)

    def test_space_on_more_row_does_nothing(self):
        # Expand first group, go to "(N more)" row, press Space
        d = self.run_modal([ENTER, curses.KEY_DOWN] * 2 + [SPACE])
        # The "more" row should not be selected
        frame = d.frames[-1]
        text = frame_text(frame)
        lines_with_mark = [l for l in text.values() if dash.MEM_SEL_MARK in l]
        self.assertEqual(len(lines_with_mark), 0)

    def test_hint_shows_selection_count(self):
        d = self.run_modal([SPACE], w=120)
        frame = d.frames[-1]
        self.assertTrue(frame_has(frame, "1 selected"))
        self.assertTrue(frame_has(frame, "K/x=kill selected"))

    def test_hint_shows_space_sel_when_nothing_selected(self):
        d = self.run_modal([], w=140)
        self.assertTrue(frame_has(d.frames[0], "Space=sel"))

    def test_batch_kill_two_groups(self):
        # Select two groups, press K
        d = self.run_modal([SPACE, SPACE, ord("K")])
        self.assertTrue(d._confirm.called)
        title, items = d._confirm.call_args.args
        self.assertIn("2 selected", title)
        # Both groups are in the items
        item_text = " ".join(items)
        self.assertIn("process group", item_text)
        # All processes from both groups should have been killed
        pids_killed = {c.args[0] for c in self.kill.call_args_list}
        self.assertTrue(pids_killed)
        self.assertGreater(len(pids_killed), 1)

    def test_batch_kill_clears_selection(self):
        d = self.run_modal([SPACE, SPACE, ord("K")])
        frame = d.frames[-1]
        text = frame_text(frame)
        lines_with_mark = [l for l in text.values() if dash.MEM_SEL_MARK in l]
        self.assertEqual(len(lines_with_mark), 0)

    def test_batch_kill_declined_keeps_selection(self):
        d = self.run_modal([SPACE, SPACE, ord("K")], confirm=False)
        self.kill.assert_not_called()
        frame = d.frames[-1]
        text = frame_text(frame)
        lines_with_mark = [l for l in text.values() if dash.MEM_SEL_MARK in l]
        self.assertEqual(len(lines_with_mark), 2)

    def test_individual_child_selection(self):
        # Expand python3 group, select two child processes
        d = self.run_modal([
            curses.KEY_DOWN, ENTER,  # expand python3
            curses.KEY_DOWN, SPACE,  # select first child
            SPACE,                    # select second child
            ord("K"),                 # kill
        ])
        self.assertTrue(d._confirm.called)
        title, items = d._confirm.call_args.args
        self.assertIn("2 selected", title)
        self.assertIn("process", " ".join(items))


class MultiSelectAppTests(ModalBase):
    """Multi-select in the Apps list."""

    def test_select_multiple_apps(self):
        d = self.run_modal([TAB, SPACE, SPACE, ord("x")])
        self.assertTrue(d._confirm.called)
        title, items = d._confirm.call_args.args
        self.assertIn("2 selected", title)
        self.assertIn("Force quit", title)
        item_text = " ".join(items)
        self.assertIn("application", item_text)
        # Both apps signalled
        pids = {c.args[0] for c in self.kill.call_args_list}
        self.assertIn(100, pids)
        self.assertIn(200, pids)

    def test_selection_per_mode(self):
        # Select in Processes, switch to Apps, select there, switch back
        d = self.run_modal([SPACE, TAB, SPACE, TAB])
        frame = d.frames[-1]
        # Back in Processes: original selection should be there
        text = frame_text(frame)
        lines_with_mark = [l for l in text.values() if dash.MEM_SEL_MARK in l]
        self.assertEqual(len(lines_with_mark), 1)


class MultiSelectChromeTabTests(ChromeTabTests):
    """Multi-select Chrome tabs in the Apps list."""

    def test_select_multiple_tabs(self):
        # Open Chrome tabs, move to first tab, select two
        d = self.run_modal(
            self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN,  # → Inbox
                         SPACE,                             # select Inbox
                         SPACE,                             # select PR, move to window 2
                         ],
        )
        frame = d.frames[-1]
        text = frame_text(frame)
        lines_with_mark = [l for l in text.values() if dash.MEM_SEL_MARK in l]
        self.assertEqual(len(lines_with_mark), 2)

    def test_batch_close_tabs(self):
        d = self.run_modal(
            self.OPEN + [curses.KEY_DOWN, curses.KEY_DOWN,
                         SPACE, SPACE, ord("K")],
        )
        self.assertTrue(d._confirm.called)
        title = d._confirm.call_args.args[0]
        self.assertIn("2 selected", title)
        self.close_tabs.assert_called_once()
        _, _, tab_ids = self.close_tabs.call_args.args
        self.assertEqual(sorted(tab_ids), ["101", "102"])
        self.kill.assert_not_called()

    def test_mixed_tabs_and_app(self):
        # Select a tab, go back to Chrome app row, select it too
        d = self.run_modal(
            self.OPEN + [
                curses.KEY_DOWN, curses.KEY_DOWN,  # → Window 1
                curses.KEY_DOWN,                    # → Inbox
                SPACE,                              # select Inbox
                curses.KEY_UP, curses.KEY_UP,       # → Window 1
                curses.KEY_UP,                      # → Chrome app
                SPACE,                              # select Chrome app
                ord("K"),                           # kill all selected
            ],
        )
        self.assertTrue(d._confirm.called)
        title = d._confirm.call_args.args[0]
        self.assertIn("2 selected", title)
        items = d._confirm.call_args.args[1]
        item_text = " ".join(items)
        # Should have both a Chrome tab section and an application section
        self.assertIn("Chrome tab", item_text)
        self.assertIn("application", item_text)
        # Tab should have been closed and app signalled
        self.close_tabs.assert_called_once()
        self.kill.assert_called_once_with(100, signal.SIGTERM)

    def test_window_selection_includes_all_its_tabs(self):
        d = self.run_modal(
            self.OPEN + [curses.KEY_DOWN,  # → Window 1
                         SPACE,            # select Window 1 (all 2 tabs)
                         ord("K")],
        )
        self.assertTrue(d._confirm.called)
        items = d._confirm.call_args.args[1]
        self.assertIn("── 2 Chrome tabs ──", items)
        self.close_tabs.assert_called_once()
        _, _, tab_ids = self.close_tabs.call_args.args
        self.assertEqual(sorted(tab_ids), ["101", "102"])


class ConfirmItemTests(unittest.TestCase):
    def test_items_with_wide_characters_keep_the_box_aligned(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (30, 60)
        d._paint_backdrop = mock.Mock()
        d._getch = lambda: ord("y")
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            self.assertTrue(d._confirm("Close this Chrome tab?", [
                "日本語のページ" * 12, "plain", "x" * 200,
            ]))
        lines = [c.args[2] for c in d.scr.addnstr.call_args_list]
        self.assertEqual({dash.display_width(line) for line in lines}, {56})
        self.assertIn("│  plain" + " " * 47 + "│", lines)


if __name__ == "__main__":
    unittest.main()
