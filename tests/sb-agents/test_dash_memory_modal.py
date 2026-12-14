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

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefs_file = Path(tmp.name) / "prefs.json"
        self.kill = mock.Mock()
        self.clicks = []
        for p in (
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


if __name__ == "__main__":
    unittest.main()
