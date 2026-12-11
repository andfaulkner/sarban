#!/usr/bin/env python3
"""Unit tests for Devin CLI session support in scripts/sb-agents-dash.py.

Covers session discovery mapping (devin_session_to_job), ATIF transcript
parsing, launch/resume command building, enrich_job defaults, and the
"devin:latest[:CAT]" select token.

Run directly:  python3 tests/sb-agents/test_dash_devin.py
"""

import fcntl
import importlib.util
import json
import os
import pty
import select
import shlex
import shutil
import struct
import subprocess
import tempfile
import termios
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def _session(sid="abc123", **kw):
    sess = {
        "id": sid,
        "short_id": sid[:6],
        "working_directory": "/tmp/work",
        "last_activity_at": 1700000000,
        "title": "My session",
    }
    sess.update(kw)
    return sess


class TestSessionToJob(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.locks = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_live_lock_is_open(self):
        (self.locks / "abc123.lock").write_text(str(os.getpid()))
        job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["state"], "open")
        self.assertEqual(job["_pid"], os.getpid())

    def test_stale_pid_is_stopped(self):
        (self.locks / "abc123.lock").write_text(str(2**22 - 1))
        with mock.patch.object(dash._helper.os, "kill", side_effect=ProcessLookupError):
            job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["state"], "stopped")
        self.assertIsNone(job["_pid"])

    def test_missing_lock_is_stopped(self):
        job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["state"], "stopped")

    def test_fields(self):
        job = dash.devin_session_to_job(_session(), self.locks)
        self.assertEqual(job["createdAt"], "2023-11-14T22:13:20Z")
        self.assertEqual(job["updatedAt"], job["createdAt"])
        self.assertEqual(job["backend"], "devin")
        self.assertEqual(job["template"], "devin")
        self.assertEqual(job["_id"], "abc123")
        self.assertEqual(job["cwd"], "/tmp/work")

    def test_name_falls_back_to_id(self):
        job = dash.devin_session_to_job(_session(title=""), self.locks)
        self.assertEqual(job["name"], "abc123")


class TestTranscript(unittest.TestCase):
    def test_parse(self):
        data = {"steps": [
            {"step_id": 1, "source": "system", "message": "sys"},
            {"step_id": 2, "source": "user", "message": "hello"},
            {"step_id": 3, "source": "agent", "message": "on it", "tool_calls": [
                {"tool_call_id": "t", "function_name": "exec",
                 "arguments": {"command": "ls -1 repos/\nsecond line"}},
            ]},
            {"step_id": 4, "source": "agent", "message": "done"},
        ]}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s.json"
            path.write_text(json.dumps(data))
            segs = dash.parse_devin_transcript(str(path))
            self.assertEqual(dash.find_devin_transcript("s", d), str(path))
        self.assertEqual(segs, [
            ("user", "hello"),
            ("assistant", "on it"),
            ("tool", "exec: ls -1 repos/"),
            ("assistant", "done"),
        ])

    def test_missing_file(self):
        self.assertEqual(dash.parse_devin_transcript("/nonexistent/x.json"), [])
        self.assertEqual(dash.find_devin_transcript("nope", "/nonexistent"), "")

    def test_invalid_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.json"
            path.write_text("{not json")
            self.assertEqual(dash.parse_devin_transcript(str(path)), [])


class TestCommands(unittest.TestCase):
    """Devin sessions open under the sb-agents-attach supervisor
    (`--devin-tmux [--session-id SID] --cwd DIR -- <devin argv>`) so ← returns to the dashboard."""

    @classmethod
    def _split(cls, cmd):
        """(supervisor argv, devin argv) as bash's eval would split `cmd`;
        the wrapped prompt is multi-line, so it arrives $'…'-quoted, which
        shlex.split cannot parse."""
        argv = cls._bash_argv(cmd)
        cut = argv.index("--")
        return argv[:cut], argv[cut + 1:]

    def test_launch_quotes_prompt(self):
        prompt = "fix 'it' now $HOME \"x\""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SB_AGENTS_DEVIN_ARGS", None)
            cmd = dash.devin_launch_cmd(prompt, "/tmp/my dir")
        sup, devin = self._split(cmd)
        self.assertTrue(sup[1].endswith("sb-agents-attach.py"), sup)
        self.assertEqual(sup[2:], ["--devin-tmux", "--cwd", "/tmp/my dir"])
        self.assertEqual(
            devin, [dash.DEVIN_BIN, "--permission-mode", "dangerous",
                "--respect-workspace-trust", "false", "--",
                    dash._helper.wrap_devin_prompt(prompt)]
        )

    @staticmethod
    def _bash_argv(cmd):
        """Argv bash's eval would run `cmd` with (what the wrapper loop does)."""
        out = subprocess.run(
            ["bash", "-c", 'eval "set -- $1"; printf "%s\\0" "$@"', "_", cmd],
            capture_output=True, check=True,
        ).stdout.decode()
        return out.split("\0")[:-1]

    def test_launch_cmd_stays_on_one_line(self):
        """The wrapper loop evals line 1 of the resume file only, so the
        wrapped (multi-line) prompt must not break the command across lines."""
        prompt = "## Task\n\nfix 'it' — now\n\nBegin.\n"
        with mock.patch.dict(os.environ, {"SB_AGENTS_DEVIN_ARGS": ""}):
            cmd = dash.devin_launch_cmd(prompt, "/tmp/my dir")
        self.assertNotIn("\n", cmd)
        argv = self._bash_argv(cmd)
        self.assertEqual(argv[-1], dash._helper.wrap_devin_prompt(prompt))
        self.assertEqual(argv[-2], "--")
        self.assertIn("/tmp/my dir", argv)

    def test_shell_quote_round_trips_control_chars(self):
        cases = [
            "plain", "", "a b", "it's", "$HOME \"x\"", "a\nb", "a\n\nab",
            "tab\there", "cr\rlf\n", "back\\slash'n\n", "\x01ctl\x7f",
            "em — dash\n", "\n", "\\",
        ]
        for text in cases:
            quoted = dash._shell_quote(text)
            self.assertNotIn("\n", quoted, text)
            self.assertEqual(self._bash_argv(f"x {quoted}"), ["x", text], text)

    def test_launch_empty_args_disables_default(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_DEVIN_ARGS": ""}):
            cmd = dash.devin_launch_cmd("hi", "/tmp")
        _sup, devin = self._split(cmd)
        self.assertEqual(
            devin, [dash.DEVIN_BIN, "--", dash._helper.wrap_devin_prompt("hi")]
        )

    def test_launch_extra_args_before_separator(self):
        with mock.patch.dict(
            os.environ, {"SB_AGENTS_DEVIN_ARGS": "--permission-mode smart"}
        ):
            cmd = dash.devin_launch_cmd("hi", "/tmp")
        _sup, devin = self._split(cmd)
        self.assertEqual(
            devin,
            [dash.DEVIN_BIN, "--permission-mode", "smart", "--",
             dash._helper.wrap_devin_prompt("hi")],
        )

    def test_resume(self):
        cmd = dash.devin_resume_cmd("sid 1", "/tmp/x")
        sup, devin = self._split(cmd)
        self.assertTrue(sup[1].endswith("sb-agents-attach.py"), sup)
        self.assertEqual(sup[2:], ["--devin-tmux", "--session-id", "sid 1", "--cwd", "/tmp/x"])
        self.assertEqual(devin, [dash.DEVIN_BIN, "--resume", "sid 1"])

    def test_supervisor_accepts_the_generated_command(self):
        # The supervisor's own parser must agree with what the dash emits.
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "attach", SCRIPTS_DIR / "sb-agents-attach.py"
        )
        attach = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(attach)
        import shlex
        argv = shlex.split(dash.devin_resume_cmd("abc", "/tmp"))[2:]
        with mock.patch.object(attach, "open_in_tmux") as outer:
            attach.main(argv)
        args, kwargs = outer.call_args
        self.assertEqual(args[0], "abc")
        self.assertEqual(args[1], "/tmp")
        self.assertEqual(args[2], [dash.DEVIN_BIN, "--resume", "abc"])

    def test_outer_without_tmux_falls_back_to_plain_supervisor(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "attach", SCRIPTS_DIR / "sb-agents-attach.py"
        )
        attach = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(attach)
        import shlex
        argv = shlex.split(dash.devin_resume_cmd("abc", "/tmp"))[2:]
        with mock.patch.object(attach.shutil, "which", return_value=None), \
                mock.patch.object(attach, "supervise") as sup:
            attach.main(argv)
        (child,), kwargs = sup.call_args
        self.assertEqual(child, [dash.DEVIN_BIN, "--resume", "abc"])
        self.assertEqual(kwargs["cwd"], "/tmp")
        self.assertIsInstance(kwargs["gate"], attach.DevinGate)
        self.assertFalse(kwargs["gate"].detach)

    def test_inner_detach_needs_tmux_pane(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "attach", SCRIPTS_DIR / "sb-agents-attach.py"
        )
        attach = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(attach)
        argv = ["--devin", "--tmux-detach", "--cwd", "/tmp", "--", "devin"]
        for pane, expected in (("%1", True), (None, False)):
            env = {"TMUX_PANE": pane} if pane else {}
            with mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.object(attach.shutil, "which", return_value="/x/tmux"), \
                    mock.patch.object(attach, "supervise") as sup:
                if not pane:
                    os.environ.pop("TMUX_PANE", None)
                attach.main(argv)
            self.assertEqual(sup.call_args[1]["gate"].detach, expected)

    @staticmethod
    def _load_attach():
        spec = importlib.util.spec_from_file_location(
            "attach", SCRIPTS_DIR / "sb-agents-attach.py"
        )
        attach = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(attach)
        return attach

    def test_launch_detached_adds_flag(self):
        with mock.patch.dict(os.environ, {"SB_AGENTS_DEVIN_ARGS": ""}):
            cmd = dash.devin_launch_cmd("hi", "/tmp/my dir", detached=True)
        sup, devin = self._split(cmd)
        self.assertEqual(
            sup[2:], ["--devin-tmux", "--detached", "--cwd", "/tmp/my dir"]
        )
        self.assertEqual(
            devin, [dash.DEVIN_BIN, "--", dash._helper.wrap_devin_prompt("hi")]
        )

    def test_supervisor_detached_skips_attach(self):
        attach = self._load_attach()
        import shlex
        with mock.patch.dict(os.environ, {"SB_AGENTS_DEVIN_ARGS": ""}):
            cmd = dash.devin_launch_cmd("hi", "/tmp", detached=True)
        argv = self._bash_argv(cmd)[2:]
        with mock.patch.object(attach, "open_in_tmux", return_value=0) as outer:
            self.assertEqual(attach.main(argv), 0)
        self.assertIs(outer.call_args[1]["attach"], False)
        argv = shlex.split(dash.devin_resume_cmd("abc", "/tmp"))[2:]
        with mock.patch.object(attach, "open_in_tmux", return_value=0) as outer:
            attach.main(argv)
        self.assertTrue(outer.call_args[1].get("attach", True))

    def test_detached_requires_devin_tmux(self):
        attach = self._load_attach()
        with self.assertRaises(SystemExit):
            attach.main(["--detached", "--devin", "--cwd", "/tmp", "--", "devin"])

    def test_open_in_tmux_detached_creates_without_attaching(self):
        attach = self._load_attach()
        results = {"has-session": 1}

        def fake_tmux(*args, **kw):
            rc = results.get(args[0] if args[0] != "-f" else args[2], 0)
            return mock.Mock(returncode=rc, stdout="", stderr="")

        with mock.patch.object(attach.shutil, "which", return_value="/x/tmux"), \
                mock.patch.object(attach, "_tmux", side_effect=fake_tmux) as tmux, \
                mock.patch.object(attach.os, "execvpe") as execvpe:
            rc = attach.open_in_tmux("", "/tmp", ["devin"], attach=False)
        self.assertEqual(rc, 0)
        execvpe.assert_not_called()
        created = [c for c in tmux.call_args_list if "new-session" in c[0]]
        self.assertEqual(len(created), 1)
        self.assertIn("-d", created[0][0])

    def test_open_in_tmux_sets_extended_keys_before_new_session(self):
        attach = self._load_attach()

        def fake_tmux(*args, **kw):
            rc = 1 if args[0] == "has-session" else 0
            return mock.Mock(returncode=rc, stdout="", stderr="")

        with mock.patch.object(attach.shutil, "which", return_value="/x/tmux"), \
                mock.patch.object(attach, "_tmux", side_effect=fake_tmux) as tmux, \
                mock.patch.object(attach.os, "execvpe"):
            attach.open_in_tmux("", "/tmp", ["devin"], attach=False)
        calls = [c[0] for c in tmux.call_args_list]
        created = next(i for i, c in enumerate(calls) if "new-session" in c)
        for opt, val in (("extended-keys", "always"),
                         ("extended-keys-format", "csi-u")):
            idx = calls.index(("set-option", "-s", opt, val))
            self.assertLess(idx, created)

    def test_tmux_conf_forces_csi_u_extended_keys(self):
        attach = self._load_attach()
        with open(attach.TMUX_CONF) as f:
            lines = [ln.strip() for ln in f]
        self.assertIn("set -s extended-keys always", lines)
        self.assertIn("set -s extended-keys-format csi-u", lines)

    @unittest.skipUnless(shutil.which("tmux"), "tmux not installed")
    @unittest.skipIf(os.environ.get("CI"), "tmux pty tests flake on CI runners")
    def test_tmux_shift_enter_reaches_pane_as_csi_u(self):
        attach = self._load_attach()
        sock = f"sbtest-{os.getpid()}"
        env = {k: v for k, v in os.environ.items() if k != "TMUX"}

        def tmux(*args):
            return subprocess.run(["tmux", "-L", sock, *args], env=env,
                                  capture_output=True, text=True)

        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "keys.bin")
            try:
                started = tmux(
                    "-f", attach.TMUX_CONF, "new-session", "-d", "-s", "t",
                    "-x", "80", "-y", "20",
                    f"stty raw -echo; cat > {shlex.quote(out)}",
                )
                self.assertEqual(started.returncode, 0, started.stderr)
                time.sleep(0.3)
                mode = tmux("display", "-p", "-t", "t", "#{pane_key_mode}")
                self.assertEqual(mode.stdout.strip(), "Ext 1")
                tmux("send-keys", "-t", "t", "S-Enter", "C-a", "Enter")
                time.sleep(0.3)
            finally:
                tmux("kill-server")
            with open(out, "rb") as f:
                self.assertEqual(f.read(), b"\x1b[13;2u\x01\r")

    def test_tmux_conf_binds_scrolling_through_copy_mode(self):
        attach = self._load_attach()
        with open(attach.TMUX_CONF) as f:
            lines = [ln.strip() for ln in f]
        self.assertIn("set -g mouse on", lines)
        ppage = [ln for ln in lines if ln.startswith("bind -n PPage")]
        self.assertTrue(ppage and "copy-mode -eu" in ppage[0]
                        and "send-keys PPage" in ppage[0])
        wheel_up = [ln for ln in lines if ln.startswith("bind -n WheelUpPane")]
        self.assertTrue(
            wheel_up
            and "copy-mode -e ; send-keys -X -N 5 scroll-up" in wheel_up[0]
            and "send-keys -N 3 Up" in wheel_up[0])
        self.assertIn("bind -T copy-mode-vi Left send-keys -X cancel", lines)
        self.assertIn("bind -T copy-mode Left send-keys -X cancel", lines)
        for opt in ("unbind -n WheelUpStatus", "unbind -n WheelDownStatus"):
            self.assertFalse([ln for ln in lines if ln.startswith(opt)])

    def test_status_line_format_only_wraps_line_two(self):
        attach = self._load_attach()
        self.assertEqual(attach.status_line_format(0, "#(cmd)"), "#(cmd)")
        fmt = attach.status_line_format(1, "#(cmd)")
        self.assertTrue(fmt.startswith("#{?pane_in_mode,"))
        self.assertIn("scroll_position", fmt)
        self.assertTrue(fmt.endswith(",#(cmd)}"))
        self.assertNotIn(",", attach.SCROLL_HINT)

    def test_open_in_tmux_resources_conf_and_sets_scroll_hint(self):
        attach = self._load_attach()

        def fake_tmux(*args, **kw):
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(attach.shutil, "which", return_value="/x/tmux"), \
                mock.patch.object(attach, "_tmux", side_effect=fake_tmux) as tmux, \
                mock.patch.object(attach.os, "execvpe") as execvpe:
            attach.open_in_tmux("", "/tmp", ["devin"], attach=True)
        calls = [c[0] for c in tmux.call_args_list]
        execvpe.assert_called_once()
        self.assertIn(("source-file", attach.TMUX_CONF), calls)
        line2 = next(c for c in calls
                     if c[:3] == ("set-option", "-g", "status-format[1]"))
        self.assertTrue(line2[3].startswith("#{?pane_in_mode,"))
        self.assertIn("scroll_position", line2[3])
        self.assertIn(attach.STATUSLINE_SCRIPT, line2[3])

    @unittest.skipUnless(shutil.which("tmux"), "tmux not installed")
    @unittest.skipIf(os.environ.get("CI"), "tmux pty tests flake on CI runners")
    def test_tmux_wheel_and_pgup_scroll_pane_history(self):
        attach = self._load_attach()
        sock = f"sbtest-{os.getpid()}"
        env = {k: v for k, v in os.environ.items() if k != "TMUX"}

        def tmux(*args):
            return subprocess.run(["tmux", "-L", sock, *args], env=env,
                                  capture_output=True, text=True)

        def state():
            out = tmux("display", "-p", "-t", "t",
                       "#{pane_in_mode} #{scroll_position}").stdout.split()
            return int(out[0]), int(out[1]) if len(out) > 1 else 0

        pid = fd = None

        def drain(seconds):
            end = time.time() + seconds
            while time.time() < end:
                if select.select([fd], [], [], 0.05)[0]:
                    try:
                        os.read(fd, 65536)
                    except OSError:
                        return

        def press(data):
            os.write(fd, data)
            time.sleep(0.4)
            drain(0.1)

        try:
            started = tmux(
                "-f", attach.TMUX_CONF, "new-session", "-d", "-s", "t",
                "-x", "80", "-y", "20", "seq 1 300; exec cat",
            )
            self.assertEqual(started.returncode, 0, started.stderr)
            pid, fd = pty.fork()
            if pid == 0:
                os.execvpe("tmux", ["tmux", "-L", sock, "attach", "-t", "t"], env)
            fcntl.ioctl(fd, termios.TIOCSWINSZ,
                        struct.pack("HHHH", 20, 80, 0, 0))
            drain(1.5)
            self.assertEqual(state()[0], 0)

            press(b"\x1b[5~")
            mode, pos = state()
            self.assertEqual(mode, 1)
            self.assertGreater(pos, 0)

            press(b"\x1b[D")
            self.assertEqual(state()[0], 0)

            press(b"\x1b[<64;10;10M")
            self.assertEqual(state(), (1, 5))

            press(b"\x1b[<65;10;10M")
            self.assertEqual(state()[0], 0)

            shown = [ln for ln in tmux("capture-pane", "-p", "-t", "t")
                     .stdout.splitlines() if ln.strip()]
            self.assertEqual(shown[-1].strip(), "300")
        finally:
            tmux("detach-client", "-s", "t")
            tmux("kill-server")
            if pid:
                try:
                    os.close(fd)
                    os.waitpid(pid, 0)
                except (OSError, ChildProcessError):
                    pass

    def test_open_in_tmux_detached_without_tmux_fails(self):
        attach = self._load_attach()
        with mock.patch.object(attach.shutil, "which", return_value=None), \
                mock.patch.object(attach, "supervise") as sup, \
                mock.patch.object(attach.sys, "stderr") as err:
            rc = attach.open_in_tmux("", "/tmp", ["devin"], attach=False)
        self.assertEqual(rc, 1)
        sup.assert_not_called()
        self.assertIn("tmux is required", err.write.call_args[0][0])


class TestEnrich(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.locks = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_live_lock_pid_reaches_row(self):
        (self.locks / "abc123.lock").write_text(str(os.getpid()))
        job = dash.devin_session_to_job(_session(), self.locks)
        e = dash.enrich_job(job, {}, set())
        row = dash._make_job_row(e)
        self.assertEqual(row["pid"], os.getpid())
        self.assertEqual(row["backend"], "devin")
        member = dash._make_job_row(e, kind=dash.ROW_JOBGROUP_MEMBER, indent=1)
        self.assertEqual(member["pid"], os.getpid())

    def test_stopped_session_row_has_no_pid(self):
        job = dash.devin_session_to_job(_session(), "/nonexistent")
        e = dash.enrich_job(job, {}, set())
        self.assertIsNone(dash._make_job_row(e)["pid"])

    def test_devin_has_no_default_category(self):
        job = dash.devin_session_to_job(_session(title="zzz qqq"), "/nonexistent")
        row = dash.enrich_job(job, {}, set())
        self.assertEqual(row["category"], "")
        self.assertEqual(row["backend"], "devin")

    def test_sidecar_category_wins(self):
        job = dash.devin_session_to_job(_session(), "/nonexistent")
        row = dash.enrich_job(job, {"abc123": {"category": "FOO"}}, set())
        self.assertEqual(row["category"], "FOO")


class FakeDash:
    _select_by_id = dash.Dashboard._select_by_id
    _resolve_latest_devin = dash.Dashboard._resolve_latest_devin
    _save_sidecar = dash.Dashboard._save_sidecar

    def __init__(self, rows):
        self.rows = rows
        self.cursor = 0
        self.sidecar = {}
        self.jobs_dir = Path(tempfile.mkdtemp())
        self.sidecar_path = Path("/nonexistent/sidecar.json")
        self.rebuilt = 0

    def _clamp_scroll(self):
        pass

    def _rebuild_rows(self):
        self.rebuilt += 1


class TestSelectLatest(unittest.TestCase):
    def test_picks_newest_and_records_category(self):
        rows = [
            {"id": "claude1", "backend": "claude", "updated": "2030-01-01T00:00:00Z"},
            {"id": "old", "backend": "devin", "updated": "2024-01-01T00:00:00Z"},
            {"id": "new", "backend": "devin", "updated": "2025-01-01T00:00:00Z"},
        ]
        d = FakeDash(rows)
        with mock.patch.object(dash._helper, "save_sidecar") as save:
            d._select_by_id("devin:latest:FOO")
        self.assertEqual(d.cursor, 2)
        self.assertEqual(d.sidecar["new"]["category"], "FOO")
        save.assert_called_once()

    def test_no_category_suffix(self):
        d = FakeDash([{"id": "a", "backend": "devin", "updated": "1"}])
        with mock.patch.object(dash._helper, "save_sidecar") as save:
            d._select_by_id("devin:latest")
        save.assert_not_called()
        self.assertEqual(d.sidecar, {})



class TestSidecarHelpers(unittest.TestCase):
    def test_display_name_override(self):
        job = {"name": "orig"}
        self.assertEqual(dash._helper.display_name(job, {"displayName": "mine"}), "mine")
        self.assertEqual(dash._helper.display_name(job, {}), "orig")
        self.assertEqual(dash._helper.display_name({}, {}), "")

    def test_enrich_uses_display_name(self):
        job = dash.devin_session_to_job(_session(title="orig"), "/nonexistent")
        row = dash.enrich_job(job, {"abc123": {"displayName": "mine"}}, set())
        self.assertEqual(row["name"], "mine")

    def test_devin_archived_ids_requires_backend_marker(self):
        sidecar = {
            "d1": {"backend": "devin", "archivedAt": "2025-01-01"},
            "d2": {"backend": "devin"},
            "c1": {"archivedAt": "2025-01-01"},
        }
        self.assertEqual(dash._helper.devin_archived_ids(sidecar), {"d1"})

    def test_reload_drops_archived_devin_sessions(self):
        class Reloader:
            reload = dash.Dashboard.reload

            def __init__(self):
                self.jobs_dir = Path("/nonexistent")
                self.sidecar_path = Path("/nonexistent/sidecar.json")

            def _devin_sessions(self, force=False):
                return [_session("keep"), _session("gone")], set(), set()

            def _read_current(self):
                return []

            def _read_active(self):
                return []

            def _build_chain_pending_names(self):
                return {}

            def _sync_chain_tiers(self):
                pass

            def _sync_chain_groups(self):
                pass

            def _sync_queue_groups(self):
                pass

            def _rebuild_rows(self):
                pass

            _start_mem_map = dash.Dashboard._start_mem_map
            _mem_map_thread = None
            _mem_map_rerun = False

            def _recompute_pr_links(self):
                pass

            def _start_pr_link_scan(self):
                pass

        sidecar = {"gone": {"backend": "devin", "archivedAt": "2025-01-01"}}
        d = Reloader()
        with mock.patch.object(dash._helper, "read_jobs", return_value=[]), \
                mock.patch.object(dash._helper, "load_sidecar", return_value=sidecar), \
                mock.patch.object(dash._helper, "read_pins", return_value=[]), \
                mock.patch.object(dash, "build_mem_map", return_value={}):
            d.reload()
        self.assertEqual([j["_id"] for j in d.jobs], ["keep"])


class MemMapDash:
    reload = dash.Dashboard.reload
    _start_mem_map = dash.Dashboard._start_mem_map
    _poll_mem_map = dash.Dashboard._poll_mem_map
    _select_by_id = dash.Dashboard._select_by_id
    _clamp_scroll = dash.Dashboard._clamp_scroll
    _layout = dash.Dashboard._layout

    def _recompute_pr_links(self):
        pass

    def _start_pr_link_scan(self):
        pass

    def _cursor_name_lines(self, w):
        return [""]

    def __init__(self):
        self.jobs_dir = Path("/nonexistent")
        self.sidecar_path = Path("/nonexistent/sidecar.json")
        self.mem_map = {}
        self._mem_map_thread = None
        self._mem_map_result = None
        self._mem_map_rerun = False
        self.scr = mock.Mock()
        self.scr.getmaxyx.return_value = (40, 120)
        self.scroll = 0
        self.cursor = 0
        self.rows = []
        self.rebuilt_with = []

    def _devin_sessions(self, force=False):
        return [_session("aaa"), _session("bbb")], set(), set()

    def _read_current(self):
        return []

    def _read_active(self):
        return []

    def _build_chain_pending_names(self):
        return {}

    def _sync_chain_tiers(self):
        pass

    def _sync_chain_groups(self):
        pass

    def _sync_queue_groups(self):
        pass

    def _rebuild_rows(self):
        self.rebuilt_with.append(dict(self.mem_map))
        mem = self.mem_map
        self.rows = [{"id": j["_id"], "mem": mem.get(j["_id"])} for j in self.jobs]


class TestMemMapAsync(unittest.TestCase):
    def _reload(self, d, result):
        with mock.patch.object(dash._helper, "read_jobs", return_value=[]), \
                mock.patch.object(dash._helper, "load_sidecar", return_value={}), \
                mock.patch.object(dash._helper, "read_pins", return_value=[]), \
                mock.patch.object(dash, "build_mem_map", return_value=result):
            d.reload()
            if d._mem_map_thread:
                d._mem_map_thread.join(5)

    def test_reload_defers_mem_map_until_poll(self):
        d = MemMapDash()
        self._reload(d, {"aaa": 12345})
        self.assertEqual(d.mem_map, {})
        self.assertEqual(d.rows[0]["mem"], None)
        self.assertTrue(d._poll_mem_map())
        self.assertEqual(d.mem_map, {"aaa": 12345})
        self.assertEqual(d.rows[0]["mem"], 12345)

    def test_poll_without_pending_result_is_false(self):
        d = MemMapDash()
        self.assertFalse(d._poll_mem_map())
        self._reload(d, {})
        self.assertTrue(d._poll_mem_map())
        self.assertFalse(d._poll_mem_map())

    def test_poll_keeps_cursor_on_same_row(self):
        d = MemMapDash()
        self._reload(d, {"bbb": 1})
        d.cursor = 1
        keep = d.rows[1]["id"]
        d._rebuild_rows = lambda: setattr(d, "rows", list(reversed(d.rows)))
        self.assertTrue(d._poll_mem_map())
        self.assertEqual(d.rows[d.cursor]["id"], keep)

    def test_rerun_after_in_flight_pass(self):
        d = MemMapDash()
        gate = threading.Event()
        calls = []

        def slow(jobs):
            calls.append(1)
            gate.wait(5)
            return {"aaa": len(calls)}

        with mock.patch.object(dash, "build_mem_map", side_effect=slow):
            d.jobs = [{"_id": "aaa"}]
            d._start_mem_map()
            d._start_mem_map()
            self.assertTrue(d._mem_map_rerun)
            gate.set()
            d._mem_map_thread.join(5)
            d._poll_mem_map()
            d._mem_map_thread.join(5)
            self.assertEqual(len(calls), 2)


class ActionDash:
    _write_devin_name = dash.Dashboard._write_devin_name
    _archive_devin_row = dash.Dashboard._archive_devin_row
    _action_archive = dash.Dashboard._action_archive
    _action_stop = dash.Dashboard._action_stop
    _action_kill = dash.Dashboard._action_kill
    _delete_job_rows = dash.Dashboard._delete_job_rows
    _resume_rows = dash.Dashboard._resume_rows
    _resolve_ids = dash.Dashboard._resolve_ids
    _prune_groups = dash.Dashboard._prune_groups
    _save_sidecar = dash.Dashboard._save_sidecar
    groups = ()

    def __init__(self, rows, ids):
        self.rows = rows
        self.cursor = 0
        self._ids = ids
        self.sidecar = {}
        self.jobs_dir = Path(tempfile.mkdtemp())
        self.sidecar_path = Path("/nonexistent/sidecar.json")
        self.selected = set()
        self.flash_msg = ""
        self.reloads = []
        self.confirms = []

    def _get_action_ids(self):
        return self._ids

    def _confirm(self, title, items):
        self.confirms.append((title, items))
        return True

    def reload(self, force_devin=False):
        self.reloads.append(force_devin)


def _row(rid, state, pid=None, name="title", backend="devin"):
    return {
        "id": rid, "kind": dash.ROW_JOB, "state": state, "pid": pid,
        "name": name, "backend": backend, "category": "", "date_display": "",
    }


class TestWriteDevinName(unittest.TestCase):
    def _dash(self, name="orig"):
        return ActionDash([_row("s1", "stopped", name=name)], ["s1"])

    def test_writes_sidecar_only_with_category_sync(self):
        d = self._dash()
        with mock.patch.object(dash._helper, "save_sidecar") as save:
            self.assertIsNone(d._write_devin_name("s1", "[ABC-1] new"))
        meta = d.sidecar["s1"]
        self.assertEqual(meta["displayName"], "[ABC-1] new")
        self.assertEqual(meta["backend"], "devin")
        self.assertEqual(meta["category"], "ABC-1")
        self.assertEqual(meta["originalName"], "orig")
        self.assertIn("renamedAt", meta)
        save.assert_called_once()

    def test_original_name_preserved_across_renames(self):
        d = self._dash()
        with mock.patch.object(dash._helper, "save_sidecar"):
            d._write_devin_name("s1", "first")
            d.rows[0]["name"] = "first"
            d._write_devin_name("s1", "second")
        self.assertEqual(d.sidecar["s1"]["originalName"], "orig")
        self.assertEqual(d.sidecar["s1"]["displayName"], "second")

    def test_unchanged_name_reports_problem(self):
        d = self._dash()
        with mock.patch.object(dash._helper, "save_sidecar") as save:
            self.assertEqual(d._write_devin_name("s1", "orig"), "Name unchanged")
        save.assert_not_called()


class TestDevinArchive(unittest.TestCase):
    def test_stopped_devin_archived_in_sidecar_only(self):
        d = ActionDash([_row("s1", "stopped", name="orig")], ["s1"])
        with mock.patch.object(dash._helper, "save_sidecar") as save:
            d._action_archive()
        meta = d.sidecar["s1"]
        self.assertEqual(meta["backend"], "devin")
        self.assertEqual(meta["originalName"], "orig")
        self.assertIn("archivedAt", meta)
        self.assertEqual(d.reloads, [True])
        self.assertIn("[devin]", d.confirms[0][1][0])
        save.assert_called_once()
        self.assertEqual(d.flash_msg, "Archived 1 job(s)")

    def test_open_devin_requires_stop_first(self):
        d = ActionDash([_row("s1", "open", pid=99)], ["s1"])
        d._action_archive()
        self.assertEqual(d.flash_msg, "Stop the Devin session before archiving it")
        self.assertEqual(d.sidecar, {})
        self.assertEqual(d.confirms, [])


class TestDevinStop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_stop_sees_pid_from_built_row(self):
        (Path(self.tmp.name) / "abc123.lock").write_text(str(os.getpid()))
        job = dash.devin_session_to_job(_session(), Path(self.tmp.name))
        row = dash._make_job_row(dash.enrich_job(job, {}, set()))
        d = ActionDash([row], ["abc123"])
        with mock.patch.object(
            dash._helper, "stop_devin_session", return_value=True
        ) as stop:
            d._action_stop()
        stop.assert_called_once_with(os.getpid())
        self.assertEqual(d.flash_msg, "Stopped 1 job(s)")

    def test_live_devin_stopped_through_helper(self):
        d = ActionDash([_row("s1", "open", pid=4242)], ["s1"])
        with mock.patch.object(
            dash._helper, "stop_devin_session", return_value=True
        ) as stop:
            d._action_stop()
        stop.assert_called_once_with(4242)
        self.assertEqual(d.reloads, [True])
        self.assertEqual(d.flash_msg, "Stopped 1 job(s)")
        self.assertIn("[devin]", d.confirms[0][1][0])

    def test_frontend_that_will_not_die_is_reported(self):
        d = ActionDash([_row("s1", "open", pid=4242)], ["s1"])
        with mock.patch.object(
            dash._helper, "stop_devin_session", return_value=False
        ):
            d._action_stop()
        self.assertEqual(d.flash_msg, "Stopped 0 job(s) \u2014 1 still running: s1")
        self.assertEqual(d.reloads, [True])

    def test_devin_without_pid_not_eligible(self):
        d = ActionDash([_row("s1", "stopped")], ["s1"])
        with mock.patch.object(dash._helper, "stop_devin_session") as stop:
            d._action_stop()
        stop.assert_not_called()
        self.assertEqual(d.flash_msg, "No running jobs selected")


class TestDevinDelete(unittest.TestCase):
    def _run(self, d, stop_result=True, **run_kwargs):
        with mock.patch.object(dash.subprocess, "run", **run_kwargs) as run, \
                mock.patch.object(
                    dash._helper, "stop_devin_session", return_value=stop_result
                ) as stop, \
                mock.patch.object(dash._helper, "remove_devin_lock") as rm_lock, \
                mock.patch.object(dash._helper, "save_sidecar") as save:
            d._action_kill()
        return run, stop, rm_lock, save

    def test_stopped_devin_rm_forced_without_prompt(self):
        d = ActionDash([_row("s1", "stopped")], ["s1"])
        d.sidecar = {"s1": {"backend": "devin", "displayName": "x"}}
        run, stop, rm_lock, save = self._run(
            d, return_value=mock.Mock(returncode=0, stderr="")
        )
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], [dash.DEVIN_BIN, "rm", "--force", "s1"])
        self.assertEqual(run.call_args.kwargs["stdin"], dash.subprocess.DEVNULL)
        self.assertNotIn("s1", d.sidecar)
        save.assert_called_once()
        self.assertEqual(d.reloads, [True])
        self.assertEqual(d.flash_msg, "Deleted 1 job(s)")
        self.assertIn("Delete", d.confirms[0][0])
        self.assertIn("[devin]", d.confirms[0][1][0])
        stop.assert_not_called()
        rm_lock.assert_called_once_with("s1")

    def test_open_devin_stopped_before_rm(self):
        d = ActionDash([_row("s1", "open", pid=4242)], ["s1"])
        run, stop, _, _ = self._run(
            d, return_value=mock.Mock(returncode=0, stderr="")
        )
        stop.assert_called_once_with(4242)
        self.assertEqual(run.call_args.args[0], [dash.DEVIN_BIN, "rm", "--force", "s1"])

    def test_open_devin_still_running_skips_rm(self):
        d = ActionDash([_row("s1", "open", pid=4242)], ["s1"])
        d.sidecar = {"s1": {"backend": "devin"}}
        run, _, rm_lock, save = self._run(d, stop_result=False)
        run.assert_not_called()
        rm_lock.assert_not_called()
        self.assertIn("s1", d.sidecar)
        save.assert_not_called()
        self.assertTrue(d.flash_msg.startswith("Deleted 0 job(s)"))
        self.assertIn("still running (pid 4242)", d.flash_msg)
        self.assertEqual(d.reloads, [True])

    def test_rm_failure_not_counted(self):
        d = ActionDash([_row("s1", "stopped")], ["s1"])
        d.sidecar = {"s1": {"backend": "devin"}}
        _, _, rm_lock, save = self._run(
            d,
            return_value=mock.Mock(
                returncode=1, stderr="Error: no session found matching 's1'\n"
            ),
        )
        self.assertIn("s1", d.sidecar)
        save.assert_not_called()
        rm_lock.assert_not_called()
        self.assertTrue(d.flash_msg.startswith("Deleted 0 job(s)"))
        self.assertIn("no session found", d.flash_msg)
        self.assertEqual(d.reloads, [True])

    def test_rm_timeout_not_counted(self):
        d = ActionDash([_row("s1", "stopped")], ["s1"])
        self._run(
            d,
            side_effect=dash.subprocess.TimeoutExpired(cmd="devin", timeout=10),
        )
        self.assertTrue(d.flash_msg.startswith("Deleted 0 job(s)"))
        self.assertIn("1 failed", d.flash_msg)


class TestStopDevinSession(unittest.TestCase):
    LOCK = 901
    FRONTEND = 900

    def _stop(self, parent, dies_on, grace_s=5.0):
        """dies_on: {(pid, signal): [pids that die]}"""
        dead = set()
        sent = []

        def fake_kill(pid, sig):
            if sig == 0:
                if pid in dead:
                    raise ProcessLookupError
                return
            sent.append((pid, sig))
            dead.update(dies_on.get((pid, sig), ()))

        with mock.patch.object(dash._helper, "_ps_parent", return_value=parent), \
                mock.patch.object(dash._helper, "DEVIN_BIN", "devin"), \
                mock.patch.object(dash._helper.os, "kill", side_effect=fake_kill), \
                mock.patch.object(dash._helper.time, "sleep"):
            result = dash._helper.stop_devin_session(self.LOCK, grace_s=grace_s)
        return result, sent

    def test_frontend_signalled_not_backend(self):
        term = dash.signal.SIGTERM
        result, sent = self._stop(
            (self.FRONTEND, "/Users/x/.local/bin/devin"),
            {(self.FRONTEND, term): [self.FRONTEND, self.LOCK]},
        )
        self.assertTrue(result)
        self.assertEqual(sent, [(self.FRONTEND, term)])

    def test_orphaned_backend_signalled_directly(self):
        term = dash.signal.SIGTERM
        result, sent = self._stop((1, "launchd"), {(self.LOCK, term): [self.LOCK]})
        self.assertTrue(result)
        self.assertEqual(sent, [(self.LOCK, term)])

    def test_non_devin_parent_not_signalled(self):
        term = dash.signal.SIGTERM
        result, sent = self._stop(
            (500, "/Applications/Devin.app/Contents/MacOS/Devin"),
            {(self.LOCK, term): [self.LOCK]},
        )
        self.assertTrue(result)
        self.assertEqual(sent, [(self.LOCK, term)])

    def test_escalates_to_sigkill(self):
        term, kill = dash.signal.SIGTERM, dash.signal.SIGKILL
        result, sent = self._stop(
            (self.FRONTEND, "devin"), {(self.LOCK, kill): [self.LOCK]}, grace_s=0
        )
        self.assertTrue(result)
        self.assertEqual(
            sent,
            [(self.FRONTEND, term), (self.LOCK, term), (self.LOCK, kill)],
        )

    def test_nothing_dies(self):
        result, sent = self._stop((self.FRONTEND, "devin"), {}, grace_s=0)
        self.assertFalse(result)
        self.assertEqual(sent[-1], (self.LOCK, dash.signal.SIGKILL))

    def test_frontend_pid_basename_matching(self):
        cases = [
            ((900, "devin"), 900),
            ((900, "/x/devin"), 900),
            ((900, "python3"), None),
            ((None, ""), None),
        ]
        for parent, expected in cases:
            with self.subTest(parent=parent), mock.patch.object(
                dash._helper, "_ps_parent", return_value=parent
            ), mock.patch.object(dash._helper, "DEVIN_BIN", "devin"):
                self.assertEqual(dash._helper.devin_frontend_pid(self.LOCK), expected)


class TestPsParent(unittest.TestCase):
    def test_parses_ppid_and_argv0(self):
        outs = [
            mock.Mock(stdout=" 900\n"),
            mock.Mock(
                stdout="/Users/x/.local/bin/devin --permission-mode dangerous -- prompt\n"
            ),
        ]
        with mock.patch.object(dash._helper.subprocess, "run", side_effect=outs):
            self.assertEqual(
                dash._helper._ps_parent(901), (900, "/Users/x/.local/bin/devin")
            )

    def test_failure_is_unknown(self):
        with mock.patch.object(dash._helper.subprocess, "run", side_effect=OSError):
            self.assertEqual(dash._helper._ps_parent(901), (None, ""))


class LaunchDash(dash.Dashboard):
    def __init__(self, tmp):
        self.scr = mock.Mock()
        self.scr.getmaxyx.return_value = (40, 120)
        self.jobs = [{"_id": "old1", "backend": "devin"},
                     {"_id": "c1", "backend": "claude"}]
        self.sidecar = {}
        self.jobs_dir = Path(tmp)
        self.sidecar_path = Path(tmp) / "sidecar.json"
        self.tab = dash.TAB_JOBS
        self.flash_msg = ""
        self._pending_launches = []
        self._handoff_or_run = mock.Mock()
        self.reload = mock.Mock()
        self._rebuild_rows = mock.Mock()
        self._start_mem_map = mock.Mock()
        self._select_by_id = mock.Mock()
        self._add_job_to_group = mock.Mock(return_value={"name": "grp"})
        self.groups = [{"id": "g1", "name": "grp", "jobs": []}]
        self.expanded_groups = set()
        self._persist_expanded_groups = mock.Mock()
        self.activity_map = {}


ACTIVITY_KEYS = {
    "alive", "pid", "last_output", "bg_active", "tool_shells", "cpu_secs",
    "cpu_mono", "cpu_busy", "level", "paused",
}


class TestLaunchDevin(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.d = LaunchDash(self._tmp.name)
        signals = mock.patch.object(
            dash._helper, "devin_session_signals", return_value=(set(), set())
        )
        signals.start()
        self.addCleanup(signals.stop)

    def _done(self, rc=0, out="", err=""):
        return mock.Mock(returncode=rc, stdout=out, stderr=err)

    def _launch(self, prompt="do it", cat="FOO", gid="g1"):
        with mock.patch.object(dash.subprocess, "run",
                               return_value=self._done()) as run:
            self.d._launch_devin(cat, prompt, group_id=gid)
        return run

    def test_off_launches_detached_and_records_pending(self):
        d = self.d
        d.open_new_jobs = False
        run = self._launch()
        run.assert_called_once()
        self.assertIn("--detached", run.call_args[0][0])
        env = run.call_args[1]["env"]
        self.assertEqual((env["COLUMNS"], env["LINES"]), ("120", "40"))
        d._handoff_or_run.assert_not_called()
        (p,) = d._pending_launches
        self.assertEqual(p["before"], {"old1"})
        self.assertEqual((p["cat"], p["gid"]), ("FOO", "g1"))
        self.assertEqual(d.flash_msg, "Starting Devin session…")

    def test_off_adds_selected_placeholder_row(self):
        d = self.d
        d.open_new_jobs = False
        self._launch()
        ph = d._pending_launches[0]["job"]
        self.assertIn(ph, d.jobs)
        self.assertTrue(ph["_pending"])
        self.assertEqual(ph["backend"], "devin")
        self.assertEqual(ph["state"], "starting")
        self.assertEqual(ph["name"], "[FOO] do it")
        d._rebuild_rows.assert_called()
        d._select_by_id.assert_called_once_with(ph["_id"])

    def test_off_failure_flashes(self):
        d = self.d
        with mock.patch.object(dash.subprocess, "run",
                               return_value=self._done(1, "", "boom\nmore")):
            d._launch_devin("", "do it")
        self.assertTrue(d.flash_msg.startswith("Devin launch failed"))
        self.assertIn("boom", d.flash_msg)
        self.assertEqual(d._pending_launches, [])
        self.assertFalse(any(j.get("_pending") for j in d.jobs))

    def test_on_hands_off(self):
        d = self.d
        d.open_new_jobs = True
        with mock.patch.object(dash.subprocess, "run") as run:
            d._launch_devin("FOO", "do it", group_id="gid")
        run.assert_not_called()
        self.assertEqual(d._handoff_or_run.call_args[0][1], "devin:latest:FOO@gid")
        self.assertEqual(d._pending_launches, [])

    def test_off_passes_override_model_on_argv(self):
        self.d.open_new_jobs = False
        with mock.patch.object(dash.subprocess, "run",
                               return_value=self._done()) as run:
            self.d._launch_devin("FOO", "do it", model="swe-2")
        self.assertIn("--model swe-2", run.call_args[0][0])
        env = run.call_args[1]["env"]
        self.assertTrue("DEVIN_MODEL" not in env
                        or env["DEVIN_MODEL"] == os.environ.get("DEVIN_MODEL"))

    def test_off_falls_back_to_default_devin_model_pref(self):
        self.d.open_new_jobs = False
        with mock.patch.object(dash, "_get_devin_model", return_value="gpt-6-sol"), \
                mock.patch.object(dash.subprocess, "run",
                                  return_value=self._done()) as run:
            self.d._launch_devin("", "do it")
        self.assertIn("--model gpt-6-sol", run.call_args[0][0])

    def test_on_handoff_carries_model(self):
        self.d.open_new_jobs = True
        with mock.patch.object(dash, "_get_devin_model", return_value="swe-2"):
            self.d._launch_devin("FOO", "do it")
        self.assertIn("--model swe-2", self.d._handoff_or_run.call_args[0][0])

    def _pending(self, **kw):
        ph = dash.pending_launch_job("devin", "FOO", "T", "p", "/tmp")
        p = {"job": ph, "before": {"old1"}, "cat": "FOO", "gid": "gid",
             "deadline": dash.time.monotonic() + 60, "next_poll": 0.0}
        p.update(kw)
        self.d.jobs.append(p["job"])
        self.d._pending_launches.append(p)
        return p

    def _listing(self):
        return [{"id": "old1", "last_activity_at": "1"},
                {"id": "new1", "title": "T", "last_activity_at": "2"}]

    def test_poll_swaps_placeholder_for_new_session(self):
        d = self.d
        p = self._pending()
        d._devin_cache = (0, ([], set(), set()))
        with mock.patch.object(dash, "list_devin_sessions",
                               return_value=self._listing()), \
                mock.patch.object(dash._helper, "save_sidecar") as save:
            d._poll_devin_launch()
        self.assertEqual(d.sidecar["new1"]["category"], "FOO")
        save.assert_called_once()
        d._add_job_to_group.assert_called_once_with("gid", "new1")
        d.reload.assert_not_called()
        d._rebuild_rows.assert_called()
        d._start_mem_map.assert_called_once()
        d._select_by_id.assert_called_once_with("new1")
        self.assertIsNone(d._devin_cache)
        self.assertEqual(d._pending_launches, [])
        ids = [j["_id"] for j in d.jobs]
        self.assertNotIn(p["job"]["_id"], ids)
        self.assertIn("new1", ids)
        self.assertTrue(d.flash_msg.startswith("Launched Devin session"))

    def test_poll_seeds_full_activity_entry(self):
        d = self._pending_and_poll()
        entry = d.activity_map["new1"]
        self.assertEqual(set(entry), ACTIVITY_KEYS)
        self.assertEqual(entry["level"], dash._helper.ACTIVITY_ACTIVE)

    def _pending_and_poll(self):
        d = self.d
        self._pending()
        with mock.patch.object(dash, "list_devin_sessions",
                               return_value=self._listing()), \
                mock.patch.object(dash._helper, "save_sidecar"):
            d._poll_devin_launch()
        return d

    def test_poll_skips_sessions_started_before_submission(self):
        d = self.d
        now = int(dash.time.time())
        self._pending(submitted=now)
        listing = [
            {"id": "old1"},
            {"id": "external", "last_activity_at": str(now - 30)},
            {"id": "mine", "last_activity_at": str(now)},
        ]
        with mock.patch.object(dash, "list_devin_sessions",
                               return_value=listing), \
                mock.patch.object(dash._helper, "save_sidecar"):
            d._poll_devin_launch()
        ids = [j["_id"] for j in d.jobs]
        self.assertIn("mine", ids)
        self.assertNotIn("external", ids)

    def test_unparsable_timestamp_is_still_a_candidate(self):
        d = self.d
        launch = self._pending(submitted=1000)
        s = {"id": "x", "last_activity_at": ""}
        picked = d._next_launch_session(launch, [s], set(), set())
        self.assertEqual(picked, s)

    def test_poll_other_tab_does_not_select(self):
        d = self.d
        d.tab = dash.TAB_PRS
        self._pending()
        with mock.patch.object(dash, "list_devin_sessions",
                               return_value=self._listing()), \
                mock.patch.object(dash._helper, "save_sidecar"):
            d._poll_devin_launch()
        d._select_by_id.assert_not_called()
        self.assertIn("Jobs tab", d.flash_msg)

    def test_poll_deadline_gives_up(self):
        d = self.d
        p = self._pending(deadline=dash.time.monotonic() - 1)
        with mock.patch.object(dash, "list_devin_sessions",
                               return_value=[{"id": "old1"}]):
            d._poll_devin_launch()
        self.assertEqual(d._pending_launches, [])
        self.assertNotIn(p["job"], d.jobs)
        self.assertIn("not listed yet", d.flash_msg)

    def test_poll_throttles(self):
        d = self.d
        self._pending()
        with mock.patch.object(dash, "list_devin_sessions",
                               return_value=[{"id": "old1"}]) as lst:
            d._poll_devin_launch()
            d._poll_devin_launch()
        self.assertEqual(lst.call_count, 1)
        self.assertEqual(len(d._pending_launches), 1)

    def test_back_to_back_launches_resolve_by_age(self):
        d = self.d
        d.open_new_jobs = False
        self._launch(prompt="first", cat="A", gid="")
        self._launch(prompt="second", cat="B", gid="")
        self.assertEqual(
            len([j for j in d.jobs if j.get("_pending")]), 2
        )
        now = int(dash.time.time())
        listing = [
            {"id": "old1"},
            {"id": "newer", "title": "second",
             "last_activity_at": str(now + 2)},
            {"id": "older", "title": "first",
             "last_activity_at": str(now + 1)},
        ]
        with mock.patch.object(dash, "list_devin_sessions",
                               return_value=listing), \
                mock.patch.object(dash._helper, "save_sidecar"):
            d._poll_devin_launch()
        self.assertEqual(d._pending_launches, [])
        self.assertEqual(d.sidecar["older"]["category"], "A")
        self.assertEqual(d.sidecar["newer"]["category"], "B")
        self.assertFalse(any(j.get("_pending") for j in d.jobs))

    def test_second_launch_does_not_drop_first(self):
        d = self.d
        d.open_new_jobs = False
        self._launch(prompt="first", cat="A")
        self._launch(prompt="second", cat="B")
        self.assertEqual([p["cat"] for p in d._pending_launches], ["A", "B"])


class TestPendingRows(unittest.TestCase):
    def test_effective_state_ignores_activity(self):
        job = {"_pending": True, "state": "starting"}
        act = {"level": dash._helper.ACTIVITY_STALE}
        self.assertEqual(dash._helper.effective_state(job, act), "starting")

    def test_state_known_to_ui(self):
        self.assertIn("starting", dash.STATE_COLORS)
        self.assertEqual(dash.attention_rank("starting"), 0)

    def _jobs(self):
        old = {"_id": "a", "name": "old", "state": "running", "backend": "claude",
               "createdAt": "2026-01-01T00:00:00Z",
               "updatedAt": "2026-01-01T00:00:00Z"}
        newer = {"_id": "b", "name": "newer", "state": "running",
                 "backend": "claude", "createdAt": "2026-01-02T00:00:00Z",
                 "updatedAt": "2026-01-02T00:00:00Z"}
        ph = dash.pending_launch_job("devin", "FOO", "go", "p", "/tmp")
        return [old, newer, ph], ph

    def test_pending_row_leads_its_tier(self):
        for sort in ("date", "manual"):
            jobs, ph = self._jobs()
            act = {j["_id"]: {"level": dash._helper.ACTIVITY_IDLE,
                              "bg_active": 0, "alive": True,
                              "last_output": None}
                   for j in jobs[:2]}
            rows = dash.prepare_rows(
                jobs, {}, set(), sort_key=sort, activity_map=act
            )
            self.assertEqual(rows[0]["id"], ph["_id"], sort)
            self.assertEqual(rows[0]["state"], "starting")
            self.assertEqual(rows[0]["category"], "FOO")

    def _key_dash(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.tab = dash.TAB_JOBS
        d.cursor = 0
        d.scroll = 0
        d.selected = set()
        d.flash_msg = ""
        d.rows = [{"id": "pending:abc", "kind": dash.ROW_JOB, "selectable": True}]
        return d

    def test_destructive_keys_are_blocked_on_pending_row(self):
        for ch, attr in (
            (10, "_enter_job"),
            (ord(" "), "_toggle_select"), (ord("c"), "_action_current"),
            (ord("t"), "_action_pin"),
        ):
            d = self._key_dash()
            m = mock.Mock()
            setattr(d, attr, m)
            self.assertTrue(d._handle_key(ch))
            m.assert_not_called()
            self.assertEqual(d.flash_msg, dash.PENDING_ROW_MSG, attr)

    def test_x_discards_pending_row_instead_of_deleting(self):
        d = self._key_dash()
        d._action_kill = mock.Mock()
        d._discard_pending_launch = mock.Mock()
        self.assertTrue(d._handle_key(ord("x")))
        d._action_kill.assert_not_called()
        d._discard_pending_launch.assert_called_once_with("pending:abc")

    def test_navigation_keys_still_dispatch_on_pending_row(self):
        d = self._key_dash()
        d._move_cursor = mock.Mock()
        d._action_refresh = mock.Mock()
        d._action_new_job = mock.Mock()
        d._handle_key(dash.curses.KEY_DOWN)
        d._handle_key(ord("r"))
        d._handle_key(ord("n"))
        d._move_cursor.assert_called_once_with(1)
        d._action_refresh.assert_called_once()
        d._action_new_job.assert_called_once()

    def test_action_ids_drop_pending(self):
        d = self._key_dash()
        self.assertEqual(d._get_action_ids(), [])
        d.selected = {"pending:abc", "real"}
        self.assertEqual(d._get_action_ids(), ["real"])
        self.assertEqual(d._resolve_ids(["pending:abc", "real"]), ["real"])


class TestReloadKeepsPending(unittest.TestCase):
    def _reloader(self, launches, sessions):
        class Reloader:
            reload = dash.Dashboard.reload
            _merge_pending_launches = dash.Dashboard._merge_pending_launches
            _next_launch_session = dash.Dashboard._next_launch_session
            _land_launch = dash.Dashboard._land_launch
            _seed_activity = dash.Dashboard._seed_activity
            _cursor_row_id = dash.Dashboard._cursor_row_id

            def __init__(self):
                self.jobs_dir = Path("/nonexistent")
                self.sidecar_path = Path("/nonexistent/sidecar.json")
                self._pending_launches = launches
                self.rows = []
                self.cursor = 0
                self._add_job_to_group = mock.Mock()
                self.activity_map = {}

            def _devin_sessions(self, force=False):
                return sessions, set(), set()

            def _read_current(self):
                return []

            def _read_active(self):
                return []

            def _build_chain_pending_names(self):
                return {}

            def _sync_chain_tiers(self):
                pass

            def _sync_chain_groups(self):
                pass

            def _sync_queue_groups(self):
                pass

            def _rebuild_rows(self):
                pass

            _start_mem_map = dash.Dashboard._start_mem_map
            _mem_map_thread = None
            _mem_map_rerun = False

            def _recompute_pr_links(self):
                pass

            def _start_pr_link_scan(self):
                pass

        return Reloader()

    def _reload(self, d):
        with mock.patch.object(dash._helper, "read_jobs", return_value=[]), \
                mock.patch.object(dash._helper, "load_sidecar", return_value={}), \
                mock.patch.object(dash._helper, "read_pins", return_value=[]), \
                mock.patch.object(dash, "build_mem_map", return_value={}):
            d.reload()

    def test_unresolved_placeholder_survives_reload(self):
        ph = dash.pending_launch_job("devin", "", "x", "x", "/tmp")
        launch = {"job": ph, "before": {"old"}, "cat": "", "gid": "",
                  "deadline": 1e12, "next_poll": 0.0}
        d = self._reloader([launch], [_session("old")])
        self._reload(d)
        self.assertEqual([j["_id"] for j in d.jobs], ["old", ph["_id"]])

    def test_listed_session_resolves_placeholder(self):
        ph = dash.pending_launch_job("devin", "", "x", "x", "/tmp")
        launch = {"job": ph, "before": {"old"}, "cat": "", "gid": "",
                  "deadline": 1e12, "next_poll": 0.0}
        d = self._reloader([launch], [_session("old"), _session("new1")])
        self._reload(d)
        self.assertEqual([j["_id"] for j in d.jobs], ["old", "new1"])
        self.assertEqual(d._pending_launches, [])
        self.assertEqual(set(d.activity_map["new1"]), ACTIVITY_KEYS)


if __name__ == "__main__":
    unittest.main()
