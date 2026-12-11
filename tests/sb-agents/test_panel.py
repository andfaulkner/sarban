#!/usr/bin/env python3
"""Unit tests for scripts/sb-agents-panel.py: pure width maths, enablement,
host argv building, state parsing and every tmux call, with a fake runner in
place of tmux (no tmux server is started)."""

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent.parent
_spec = importlib.util.spec_from_file_location("sb_agents_panel", REPO / "scripts" / "sb-agents-panel.py")
panel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(panel)

TMUX = "/fake/bin/tmux"
ENV = {"SB_AGENTS_PANEL_HOST": "1", "TMUX_PANE": "%0", "SB_AGENTS_PANEL_SOCKET": "sb-panel-unit",
       "SB_AGENTS_PANEL_TMUX": TMUX}


class FakeTmux:
    """Records each tmux argv; answers list-panes from `panes` and split-window
    with a new pane id. `fail` makes every call return 1; `raise_exc` raises."""

    def __init__(self, panes=None, fail=False, raise_exc=None):
        self.calls = []
        self.panes = panes or [("%0", 160, True, 160, False, "")]
        self.fail = fail
        self.raise_exc = raise_exc

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if self.raise_exc:
            raise self.raise_exc
        if self.fail:
            return SimpleNamespace(returncode=1, stdout="", stderr="no server")
        args = argv[3:]
        out = ""
        if args[:1] == ["list-panes"]:
            out = "\n".join("\t".join([p, str(w), "1" if a else "0", str(wc), "1" if z else "0", j])
                            for p, w, a, wc, z, j in self.panes) + "\n"
        elif args[:1] == ["split-window"]:
            out = "%7\n"
        elif args[:1] == ["-V"] or argv[1:2] == ["-V"]:
            out = "tmux 3.8\n"
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    def cmds(self):
        """The tmux subcommands after the socket args, list-panes left out."""
        return [c[3:] for c in self.calls if c[3:4] != ["list-panes"]]


def two_panes(active_dash=False, zoomed=False, panel_cols=70, window=160):
    return [("%0", window - panel_cols - 1, active_dash, window, zoomed, ""),
            ("%3", panel_cols, not active_dash, window, zoomed, "job-a")]


class TestWidths(unittest.TestCase):
    def test_can_split_needs_121(self):
        self.assertFalse(panel.can_split(120))
        self.assertTrue(panel.can_split(121))
        self.assertFalse(panel.can_split(80))

    def test_clamp(self):
        self.assertEqual(panel.clamp_width(10, 200), panel.MIN_PANEL_COLS)
        self.assertEqual(panel.clamp_width(190, 200), 200 - 1 - panel.MIN_DASH_COLS)
        self.assertEqual(panel.clamp_width(100, 200), 100)
        self.assertEqual(panel.clamp_width(60, 121), 60)
        # Too narrow to split: whatever is left after the dashboard minimum.
        self.assertEqual(panel.clamp_width(70, 100), 39)
        self.assertGreaterEqual(panel.clamp_width(70, 40), 1)

    def test_default_width(self):
        self.assertEqual(panel.default_width(200), 120)
        self.assertEqual(panel.default_width(160), 96)
        # 60% of 121 would leave the dashboard under 60 columns.
        self.assertEqual(panel.default_width(121), 60)

    def test_width_pref_roundtrip(self):
        pref = panel.width_pref(90, 200)
        self.assertEqual(pref, {"cols": 90, "of": 200})
        self.assertEqual(panel.restore_width(pref, 200), 90)

    def test_restore_scales_by_ratio(self):
        self.assertEqual(panel.restore_width({"cols": 100, "of": 200}, 160), 80)
        # Scaled then clamped.
        self.assertEqual(panel.restore_width({"cols": 190, "of": 200}, 160), 160 - 1 - 60)
        self.assertEqual(panel.restore_width({"cols": 20, "of": 200}, 300), 60)

    def test_restore_missing_or_bad(self):
        for pref in (None, {}, {"cols": "x", "of": 1}, {"cols": 0, "of": 200}, {"cols": 50},
                     "junk", {"cols": 10, "of": -1}):
            self.assertEqual(panel.restore_width(pref, 200), panel.default_width(200), pref)


class TestEnablement(unittest.TestCase):
    def test_panel_enabled(self):
        self.assertTrue(panel.panel_enabled({"SB_AGENTS_PANEL": "1"}))
        self.assertFalse(panel.panel_enabled({"SB_AGENTS_PANEL": "0"}))
        with mock.patch.object(panel, "PANEL_DEFAULT_ON", True):
            self.assertFalse(panel.panel_enabled({"SB_AGENTS_PANEL": "0"}), "0 always wins")
            self.assertTrue(panel.panel_enabled({}))
        with mock.patch.object(panel, "PANEL_DEFAULT_ON", False):
            self.assertFalse(panel.panel_enabled({}))

    def test_ships_on(self):
        self.assertIs(panel.PANEL_DEFAULT_ON, True)
        # scripts/sb-agents greps for this exact line shape.
        src = (REPO / "scripts" / "sb-agents-panel.py").read_text()
        self.assertIn("\nPANEL_DEFAULT_ON = True\n", src)
        self.assertIn("'^PANEL_DEFAULT_ON = True'", (REPO / "scripts" / "sb-agents").read_text())

    def test_in_host(self):
        self.assertTrue(panel.in_host({"SB_AGENTS_PANEL_HOST": "1", "TMUX_PANE": "%1"}))
        self.assertFalse(panel.in_host({"SB_AGENTS_PANEL_HOST": "1"}))
        self.assertFalse(panel.in_host({"TMUX_PANE": "%1"}))
        self.assertFalse(panel.in_host({}))

    def test_parse_version(self):
        self.assertEqual(panel.parse_tmux_version("tmux 3.8"), (3, 8))
        self.assertEqual(panel.parse_tmux_version("tmux 3.3a"), (3, 3))
        self.assertEqual(panel.parse_tmux_version("tmux next-3.6"), (3, 6))
        self.assertIsNone(panel.parse_tmux_version("tmux master"))
        self.assertIsNone(panel.parse_tmux_version(""))


class TestShouldHost(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = Path(self.tmp.name) / "tmux"
        self.bin.write_text("#!/bin/sh\n")
        self.cache = Path(self.tmp.name) / "ver.json"
        self.p = mock.patch.object(panel, "_version_cache_file", lambda: self.cache)
        self.p.start()
        self.env = {"SB_AGENTS_PANEL": "1", "SB_AGENTS_PANEL_TMUX": str(self.bin)}

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def runner(self, version="tmux 3.8"):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=version + "\n", stderr="")
        run.calls = calls
        return run

    def test_hosts_when_everything_holds(self):
        self.assertTrue(panel.should_host([], self.env, isatty=True, runner=self.runner()))

    def test_not_without_a_tty(self):
        self.assertFalse(panel.should_host([], self.env, isatty=False, runner=self.runner()))

    def test_not_in_plain_modes(self):
        for argv in (["--render"], ["--render-json"], ["--tab", "jobs", "--render"],
                     ["--render=x"]):
            self.assertFalse(panel.should_host(argv, self.env, isatty=True, runner=self.runner()), argv)
        self.assertTrue(panel.should_host(["--open", "abc"], self.env, isatty=True, runner=self.runner()))

    def test_not_nested(self):
        env = dict(self.env, SB_AGENTS_PANEL_HOST="1")
        self.assertFalse(panel.should_host([], env, isatty=True, runner=self.runner()))

    def test_not_when_off(self):
        env = dict(self.env, SB_AGENTS_PANEL="0")
        self.assertFalse(panel.should_host([], env, isatty=True, runner=self.runner()))
        env = {"SB_AGENTS_PANEL_TMUX": str(self.bin)}
        with mock.patch.object(panel, "PANEL_DEFAULT_ON", False):
            self.assertFalse(panel.should_host([], env, isatty=True, runner=self.runner()))
        with mock.patch.object(panel, "PANEL_DEFAULT_ON", True):
            self.assertTrue(panel.should_host([], env, isatty=True, runner=self.runner()))

    def test_not_without_tmux(self):
        env = {"SB_AGENTS_PANEL": "1", "PATH": self.tmp.name + "/nowhere"}
        self.assertFalse(panel.should_host([], env, isatty=True, runner=self.runner()))

    def test_not_with_old_tmux(self):
        self.assertFalse(panel.should_host([], self.env, isatty=True, runner=self.runner("tmux 3.1c")))
        self.cache.unlink(missing_ok=True)
        self.assertFalse(panel.should_host([], self.env, isatty=True, runner=self.runner("tmux ?")))

    def test_version_is_cached(self):
        r = self.runner()
        self.assertTrue(panel.should_host([], self.env, isatty=True, runner=r))
        self.assertTrue(panel.should_host([], self.env, isatty=True, runner=r))
        self.assertEqual(len(r.calls), 1, "second start reads the cache")
        # A changed binary invalidates the cache.
        self.bin.write_text("#!/bin/sh\n# upgraded\n")
        panel.should_host([], self.env, isatty=True, runner=r)
        self.assertEqual(len(r.calls), 2)

    def test_version_failure_is_false(self):
        def boom(argv, **kw):
            raise subprocess.TimeoutExpired(argv, 2)
        self.assertFalse(panel.should_host([], self.env, isatty=True, runner=boom))


class TestHostArgv(unittest.TestCase):
    def argv(self, env=None):
        env = env if env is not None else {"SB_AGENTS_PANEL_SOCKET": "sb-panel-x", "FOO": "bar",
                                           "TMUX": "/tmp/x,1,0", "TERM": "xterm", "PATH": "/bin"}
        return panel.host_argv(["/s/sb-agents", "dash", "--open", "j1"], env=env, pid=99,
                               cwd="/work", term="tmux-256color", copy_cmd="pbcopy")

    def test_socket_conf_and_session(self):
        a = self.argv()
        self.assertEqual(a[1:5], ["-L", "sb-panel-x", "-f", str(panel.CONF_FILE)])
        self.assertIn(["source-file", "-q", str(panel.CONF_FILE)], _split(a[5:]))
        i = a.index("new-session")
        self.assertEqual(a[i:i + 5], ["new-session", "-s", "dash-99", "-c", "/work"])

    def test_default_socket(self):
        a = self.argv({"PATH": "/bin"})
        self.assertEqual(a[1:3], ["-L", "sb-agents-ui"])
        self.assertNotEqual(panel.DEFAULT_SOCKET, "sb-agents", "must differ from the Devin socket")

    def test_pane_env(self):
        a = self.argv()
        envs = [a[i + 1] for i, x in enumerate(a) if x == "-e"]
        self.assertIn("SB_AGENTS_PANEL_HOST=1", envs)
        self.assertIn("SB_AGENTS_PANEL_SOCKET=sb-panel-x", envs)
        self.assertIn("SB_AGENTS_PANEL_SESSION=dash-99", envs)
        self.assertIn("FOO=bar", envs)
        self.assertIn("PATH=/bin", envs)
        self.assertFalse(any(e.startswith(("TMUX=", "TERM=")) for e in envs), envs)

    def test_command_and_options(self):
        a = self.argv()
        i = a.index("--")
        self.assertEqual(a[i + 1:i + 5], ["/s/sb-agents", "dash", "--open", "j1"])
        groups = _split(a)
        self.assertIn(["set", "-g", "default-terminal", "tmux-256color"], groups)
        self.assertIn(["set", "-s", "copy-command", "pbcopy"], groups)
        self.assertIn(["set", "-p", panel.OPT_TITLE, "Dashboard"], groups)
        py = next(g for g in groups if g[:3] == ["set", "-s", "@sb_panel_py"])
        self.assertIn("sb-agents-panel.py", py[3])

    def test_dash_term(self):
        a = self.argv()
        i = a.index("--")
        self.assertEqual(a[i + 1], "/s/sb-agents", "same TERM: no env prefix")
        a = panel.host_argv(["/s/sb-agents", "dash"], env={}, pid=1, cwd="/",
                            term="tmux-256color", dash_term="xterm-256color", copy_cmd="")
        i = a.index("--")
        self.assertEqual(a[i + 1:i + 5], ["/usr/bin/env", "TERM=xterm-256color", "/s/sb-agents", "dash"])

    def test_terminal_types_shape(self):
        default, dash = panel.terminal_types()
        self.assertIn(default, ("tmux-256color", "screen-256color"))
        self.assertIn(dash, ("tmux-256color", "xterm-256color"))

    def test_no_color_drops_the_colour_cue(self):
        groups = _split(self.argv({"PATH": "/bin", "NO_COLOR": "1"}))
        self.assertIn(["set", "-w", "pane-active-border-style", "bold"], groups)
        self.assertIn(["set", "-w", "window-style", "default"], groups)
        self.assertFalse(any("window-style" in g for g in _split(self.argv({"PATH": "/bin"}))))

    def test_no_copy_command(self):
        a = panel.host_argv(["x"], env={}, pid=1, cwd="/", term="screen-256color", copy_cmd="")
        self.assertNotIn("copy-command", a)

    def test_copy_command_pick(self):
        self.assertEqual(panel.copy_command(lambda c: c == "pbcopy"), "pbcopy")
        self.assertEqual(panel.copy_command(lambda c: c == "wl-copy"), "wl-copy")
        self.assertEqual(panel.copy_command(lambda c: c == "xclip"), "xclip -selection clipboard")
        self.assertEqual(panel.copy_command(lambda c: False), "")


def _split(argv):
    """tmux command list → groups split on ';'."""
    groups, cur = [], []
    for x in argv:
        if x == ";":
            groups.append(cur)
            cur = []
        else:
            cur.append(x)
    groups.append(cur)
    return groups


class TestState(unittest.TestCase):
    def test_outside_host(self):
        fake = FakeTmux()
        self.assertIsNone(panel.state(runner=fake, env={}))
        self.assertEqual(fake.calls, [])

    def test_one_pane(self):
        fake = FakeTmux()
        st = panel.state(runner=fake, env=ENV)
        self.assertEqual(st, panel.PanelState(160, "%0", 160, True, None, None, 0, False))
        self.assertEqual(fake.calls[0][:3], [TMUX, "-L", "sb-panel-unit"])
        self.assertEqual(fake.calls[0][3:6], ["list-panes", "-t", "%0"])

    def test_two_panes(self):
        st = panel.state(runner=FakeTmux(two_panes(zoomed=True)), env=ENV)
        self.assertEqual(st.panel_pane, "%3")
        self.assertEqual(st.panel_job, "job-a")
        self.assertEqual(st.panel_cols, 70)
        self.assertEqual(st.dash_cols, 89)
        self.assertFalse(st.dash_active)
        self.assertTrue(st.zoomed)
        self.assertEqual(json.loads(json.dumps(st.to_dict()))["panel_pane"], "%3")

    def test_pane_arg_from_a_binding(self):
        # A key binding passes the job pane's id: the dashboard is still found.
        st = panel.state(runner=FakeTmux(two_panes()), env={"SB_AGENTS_PANEL_SOCKET": "s"}, pane="%3")
        self.assertEqual((st.dash_pane, st.panel_pane), ("%0", "%3"))

    def test_failures_are_none(self):
        self.assertIsNone(panel.state(runner=FakeTmux(fail=True), env=ENV))
        self.assertIsNone(panel.state(runner=FakeTmux(raise_exc=subprocess.TimeoutExpired("t", 2)), env=ENV))
        self.assertIsNone(panel.state(runner=FakeTmux(raise_exc=OSError("gone")), env=ENV))
        self.assertIsNone(panel.parse_state("garbage\n", "%0"))

    def test_socket_from_tmux_var(self):
        fake = FakeTmux()
        panel.state(runner=fake, env={"SB_AGENTS_PANEL_HOST": "1", "TMUX_PANE": "%0",
                                      "TMUX": "/tmp/tmux-501/sb-agents-ui,123,0",
                                      "SB_AGENTS_PANEL_TMUX": TMUX})
        self.assertEqual(fake.calls[0][1:3], ["-S", "/tmp/tmux-501/sb-agents-ui"])


class TestCalls(unittest.TestCase):
    def test_open_splits_at_width(self):
        fake = FakeTmux()
        pid = panel.open_panel(["claude", "attach", "j1"], "/w", "j1", "fix login · working", 80,
                               runner=fake, env=ENV)
        self.assertEqual(pid, "%7")
        split = fake.cmds()[0]
        self.assertEqual(split[:8], ["split-window", "-h", "-l", "80", "-t", "%0", "-c", "/w"])
        self.assertEqual(split[-4:], ["--", "claude", "attach", "j1"])
        groups = _split(fake.cmds()[1])
        self.assertIn(["set", "-p", "-t", "%7", panel.OPT_JOB, "j1"], groups)
        self.assertIn(["set", "-p", "-t", "%7", panel.OPT_TITLE, "fix login · working"], groups)
        self.assertIn(["set", "-w", "-t", "%7", "pane-border-status", "top"], groups)
        self.assertIn(["select-pane", "-t", "%7"], groups)
        self.assertNotIn(["resize-pane", "-Z", "-t", "%7"], groups)

    def test_open_clamps_width(self):
        fake = FakeTmux()
        panel.open_panel(["x"], "/w", "j", "t", 500, runner=fake, env=ENV)
        self.assertEqual(fake.cmds()[0][3], str(160 - 1 - 60))

    def test_open_full_zooms(self):
        fake = FakeTmux()
        panel.open_panel(["x"], "/w", "j", "t", 80, full=True, runner=fake, env=ENV)
        self.assertIn(["resize-pane", "-Z", "-t", "%7"], _split(fake.cmds()[1]))

    def test_open_again_swaps_in_place(self):
        fake = FakeTmux(two_panes())
        pid = panel.open_panel(["claude", "attach", "j2"], "/w", "j2", "t2", 120, runner=fake, env=ENV)
        self.assertEqual(pid, "%3")
        self.assertEqual(fake.cmds()[0], ["respawn-pane", "-k", "-t", "%3", "-c", "/w",
                                          "--", "claude", "attach", "j2"])
        self.assertFalse(any(c[0] == "split-window" for c in fake.cmds()))
        self.assertIn(["set", "-p", "-t", "%3", panel.OPT_JOB, "j2"], _split(fake.cmds()[1]))

    def test_open_again_unzooms_for_panel_mode(self):
        fake = FakeTmux(two_panes(zoomed=True))
        panel.open_panel(["x"], "/w", "j2", "t", 80, full=False, runner=fake, env=ENV)
        self.assertIn(["resize-pane", "-Z", "-t", "%3"], _split(fake.cmds()[1]))
        fake = FakeTmux(two_panes(zoomed=True))
        panel.open_panel(["x"], "/w", "j2", "t", 80, full=True, runner=fake, env=ENV)
        self.assertNotIn(["resize-pane", "-Z", "-t", "%3"], _split(fake.cmds()[1]))

    def test_open_fails_neutral(self):
        self.assertIsNone(panel.open_panel(["x"], "/", "j", "t", 80, runner=FakeTmux(fail=True), env=ENV))
        self.assertIsNone(panel.open_panel(["x"], "/", "j", "t", 80, runner=FakeTmux(), env={}))

    def test_close(self):
        fake = FakeTmux(two_panes())
        self.assertTrue(panel.close_panel(runner=fake, env=ENV))
        self.assertEqual(fake.cmds()[0], ["kill-pane", "-t", "%3"])
        self.assertEqual(fake.cmds()[1], ["set", "-w", "-t", "%0", "pane-border-status", "off"])
        self.assertFalse(panel.close_panel(runner=FakeTmux(), env=ENV))

    def test_focus(self):
        for which, active_dash, target in (("dash", False, "%0"), ("panel", True, "%3"),
                                           ("other", True, "%3"), ("other", False, "%0")):
            fake = FakeTmux(two_panes(active_dash=active_dash))
            self.assertTrue(panel.focus(which, runner=fake, env=ENV))
            self.assertEqual(fake.cmds(), [["select-pane", "-t", target]], (which, active_dash))
        self.assertFalse(panel.focus("panel", runner=FakeTmux(), env=ENV))
        self.assertFalse(panel.focus("sideways", runner=FakeTmux(two_panes()), env=ENV))

    def test_zoom(self):
        fake = FakeTmux(two_panes())
        self.assertTrue(panel.zoom("on", runner=fake, env=ENV))
        self.assertEqual(_split(fake.cmds()[0]), [["select-pane", "-t", "%3"], ["resize-pane", "-Z", "-t", "%3"]])
        fake = FakeTmux(two_panes())
        self.assertTrue(panel.zoom("off", runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [], "already off: no call")
        fake = FakeTmux(two_panes(zoomed=True))
        self.assertTrue(panel.zoom("toggle", runner=fake, env=ENV))
        self.assertEqual(len(fake.cmds()), 1)
        self.assertFalse(panel.zoom("on", runner=FakeTmux(), env=ENV), "no panel")

    def test_zoom_off_leaves_the_focus(self):
        fake = FakeTmux(two_panes(active_dash=True, zoomed=True))
        self.assertTrue(panel.zoom("off", runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [["resize-pane", "-Z", "-t", "%3"]])

    def test_zoom_active(self):
        for active_dash, target in ((True, "%0"), (False, "%3")):
            fake = FakeTmux(two_panes(active_dash=active_dash))
            self.assertTrue(panel.zoom_active(runner=fake, env=ENV))
            self.assertEqual(fake.cmds(), [["resize-pane", "-Z", "-t", target]], active_dash)
        self.assertFalse(panel.zoom_active(runner=FakeTmux(two_panes(zoomed=True)), env=ENV),
                         "already zoomed")
        self.assertFalse(panel.zoom_active(runner=FakeTmux(), env=ENV), "no panel")

    def test_resize_and_reset(self):
        fake = FakeTmux(two_panes(panel_cols=70))
        self.assertTrue(panel.resize(4, runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [["resize-pane", "-t", "%3", "-x", "74"]])
        fake = FakeTmux(two_panes(panel_cols=70))
        panel.resize(-40, runner=fake, env=ENV)
        self.assertEqual(fake.cmds()[0][-1], str(panel.MIN_PANEL_COLS), "clamped")
        fake = FakeTmux(two_panes(panel_cols=70))
        self.assertTrue(panel.reset_width(runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [["resize-pane", "-t", "%3", "-x", "96"]])
        self.assertFalse(panel.resize(4, runner=FakeTmux(two_panes(zoomed=True)), env=ENV))
        self.assertFalse(panel.reset_width(runner=FakeTmux(), env=ENV))

    def test_title_and_shift_tab(self):
        fake = FakeTmux(two_panes())
        self.assertTrue(panel.set_title("job · done", runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [["set", "-p", "-t", "%3", panel.OPT_TITLE, "job · done"]])
        self.assertFalse(panel.set_title("x", runner=FakeTmux(), env=ENV))
        fake = FakeTmux()
        self.assertTrue(panel.set_shift_tab(False, runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [["set", "-w", "-t", "%0", panel.OPT_SHIFT_TAB, "0"]])
        fake = FakeTmux()
        panel.set_shift_tab(True, runner=fake, env=ENV)
        self.assertEqual(fake.cmds()[0][-1], "1")
        self.assertFalse(panel.set_shift_tab(True, runner=FakeTmux(fail=True), env=ENV))
        self.assertFalse(panel.set_shift_tab(True, runner=FakeTmux(), env={}))

    def test_wheel_keys_is_a_pane_option(self):
        fake = FakeTmux()
        self.assertTrue(panel.set_wheel_keys(True, runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [["set", "-p", "-t", "%0", panel.OPT_WHEEL_KEYS, "1"]])
        fake = FakeTmux()
        self.assertTrue(panel.set_wheel_keys(False, runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [["set", "-p", "-t", "%0", panel.OPT_WHEEL_KEYS, "0"]])
        self.assertFalse(panel.set_wheel_keys(True, runner=FakeTmux(fail=True), env=ENV))
        self.assertFalse(panel.set_wheel_keys(True, runner=FakeTmux(), env={}))

    def test_refresh_conf_sources_the_conf_and_clears_wheel_keys(self):
        fake = FakeTmux()
        self.assertTrue(panel.refresh_conf(runner=fake, env=ENV))
        self.assertEqual(fake.cmds(), [[
            "source-file", "-q", str(panel.CONF_FILE), ";",
            "set", "-p", "-t", "%0", panel.OPT_WHEEL_KEYS, "0",
        ]])
        self.assertFalse(panel.refresh_conf(runner=FakeTmux(fail=True), env=ENV))
        self.assertFalse(panel.refresh_conf(runner=FakeTmux(), env={}))

    def test_conf_wheel_bindings_read_the_option(self):
        conf = panel.CONF_FILE.read_text()
        for key, arrow in (("WheelUpPane", "Up"), ("WheelDownPane", "Down")):
            line = next(ln for ln in conf.splitlines() if ln.startswith(f"bind -n {key} "))
            self.assertIn("#{==:#{" + panel.OPT_WHEEL_KEYS + "},1}", line)
            self.assertIn("{ send-keys -N 3 -t = " + arrow + " }", line)
            self.assertIn("#{mouse_any_flag}", line)

    def test_calls_have_timeout(self):
        seen = []

        def run(argv, **kw):
            seen.append(kw.get("timeout"))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        panel.state(runner=run, env=ENV)
        self.assertEqual(seen, [panel.TMUX_TIMEOUT])


class TestCli(unittest.TestCase):
    def test_host_not_hosting_exits_3(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_PANEL": "0"}):
            self.assertEqual(panel.main(["host", "--", "/s/sb-agents", "dash"]), panel.EXIT_NOT_HOSTING)

    def test_host_error_exits_3(self):
        with mock.patch.object(panel, "should_host", side_effect=RuntimeError("bad")), \
                redirect_stderr(io.StringIO()):
            self.assertEqual(panel.main(["host", "--", "/s/sb-agents", "dash"]), panel.EXIT_NOT_HOSTING)

    def test_host_strips_dash_word(self):
        seen = []
        with mock.patch.object(panel, "should_host", side_effect=lambda a: seen.append(a) or False):
            panel.main(["host", "--", "/s/sb-agents", "dash", "--render"])
        self.assertEqual(seen, [["--render"]])

    def test_host_execs_tmux(self):
        with mock.patch.object(panel, "should_host", return_value=True), \
                mock.patch.object(panel, "host_argv", return_value=["/fake/tmux", "a"]), \
                mock.patch.object(panel.os, "execv") as ex:
            panel.main(["host", "--", "/s/sb-agents", "dash"])
        ex.assert_called_once_with("/fake/tmux", ["/fake/tmux", "a"])

    def test_state_json_outside_host(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch("sys.stdout", out):
            os.environ.pop("SB_AGENTS_PANEL_HOST", None)
            rc = panel.main(["state", "--json"])
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.getvalue()), None)

    def test_state_json(self):
        out = io.StringIO()
        st = panel.PanelState(160, "%0", 89, False, "%3", "job-a", 70, False)
        with mock.patch.object(panel, "state", return_value=st), mock.patch("sys.stdout", out):
            self.assertEqual(panel.main(["state", "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue())["panel_cols"], 70)

    def test_wrappers(self):
        with mock.patch.object(panel, "resize", return_value=True) as r:
            self.assertEqual(panel.main(["--pane", "%3", "resize", "-4"]), 0)
        r.assert_called_once_with(-4, pane="%3")
        with mock.patch.object(panel, "reset_width", return_value=False):
            self.assertEqual(panel.main(["reset-width"]), 1)
        with mock.patch.object(panel, "set_shift_tab", return_value=True) as s:
            panel.main(["shift-tab", "off"])
        s.assert_called_once_with(False, pane=None)


class TestConf(unittest.TestCase):
    """The conf has the bindings the plan names (behaviour is covered by
    integration_panel.py on real tmux)."""

    conf = (REPO / "scripts" / "sb-agents-panel.conf").read_text()

    def test_bindings_present(self):
        for key in ("BTab", "C-S-Left", "C-S-Right", "C-M-Left", "C-M-Right", "C-S-Up", "C-S-Down",
                    "M-S-Left", "M-S-Right", "MouseDown1Pane", "DoubleClick1Border"):
            self.assertRegex(self.conf, rf"\nbind -n {key} ", key)

    def test_guarded_pass_through(self):
        for key in ("BTab", "C-S-Left", "C-S-Right", "C-M-Left", "C-M-Right", "C-S-Up", "C-S-Down",
                    "M-S-Left", "M-S-Right"):
            line = next(l for l in self.conf.splitlines() if l.startswith(f"bind -n {key} "))
            self.assertIn("window_panes", line, key)
            self.assertIn(f"send-keys {key} }}", line, key)

    def test_ctrl_alt_arrows_move_by_direction(self):
        # Ctrl-Alt-← goes left and Ctrl-Alt-→ goes right (tmux wraps at the
        # window edge), so they stay right when there are more than two panes.
        for key, flag in (("C-M-Left", "-L"), ("C-M-Right", "-R")):
            line = next(l for l in self.conf.splitlines() if l.startswith(f"bind -n {key} "))
            self.assertIn(f"{{ select-pane {flag} }}", line, key)

    def test_options(self):
        for opt in ("prefix None", "status off", "escape-time 0", "mouse on", "focus-events on",
                    "set-clipboard on", "allow-passthrough on", "history-limit 50000",
                    "exit-empty on", "destroy-unattached on", "extended-keys always",
                    "extended-keys-format csi-u", "pane-border-status off"):
            self.assertIn(opt, self.conf, opt)


if __name__ == "__main__":
    unittest.main()
