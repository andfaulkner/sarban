#!/usr/bin/env python3
"""Integration tests for the side-panel host (scripts/sb-agents-panel.py +
scripts/sb-agents-panel.conf) on real tmux.

Every scenario runs its own tmux server on a private socket
(sb-panel-test-<pid>-<n>) and kills only that server. Keys are typed into a
real tmux client on a PTY (tmux send-keys bypasses key bindings), so the
conf's bindings are what is under test. The panes run a recorder (this file
with --recorder) that logs every byte it receives, so a test can tell whether
a key was taken by tmux or passed through.

Prints SKIP and exits 0 when tmux (3.2+) is missing. Ends with ALL PASS.
"""

import faulthandler
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
from integration_attach import PtyClient  # noqa: E402

_spec = importlib.util.spec_from_file_location("sb_agents_panel", REPO / "scripts" / "sb-agents-panel.py")
panel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(panel)

COLS, ROWS = 160, 40
FAILS = []
# A run still going after this long has hung: print where every thread is and
# exit 1, so nothing that waits on the run (a job's background task, a queue
# behind that job) waits for good. Vitest's own limit is shorter.
HARD_LIMIT_SECS = 900


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    if not cond:
        FAILS.append(label)


# ─── Recorder (pane program) ───────────────────────────────────────────────


def recorder(log_path, mode=""):
    """Raw tty, ask for SGR mouse and focus reports, log every read as JSON.
    Exits on a lone 'Q'. Mode "alt" is the alternate screen without the
    mouse, as the dashboard's ? help is."""
    import tty

    try:
        import curses

        curses.setupterm()
        shift_up = curses.tigetstr("kri")
    except Exception:
        shift_up = None
    with open(log_path, "a") as f:
        f.write(json.dumps({"start": True, "host": os.environ.get("SB_AGENTS_PANEL_HOST"),
                            "term": os.environ.get("TERM"),
                            "shift_up": shift_up.decode("latin-1") if shift_up else None,
                            "session": os.environ.get("SB_AGENTS_PANEL_SESSION"),
                            "pane": os.environ.get("TMUX_PANE")}) + "\n")
    if os.isatty(0):
        tty.setraw(0)
    modes = "\x1b[?1049h" if mode == "alt" else "\x1b[?1000h\x1b[?1006h\x1b[?1004h"
    sys.stdout.write(modes + "RECORDER UP\r\n")
    sys.stdout.flush()
    while True:
        data = os.read(0, 4096)
        if not data:
            return 0
        with open(log_path, "a") as f:
            f.write(json.dumps({"in": data.decode("latin-1")}) + "\n")
        if data == b"Q":
            return 0


def read_log(path):
    out = ""
    try:
        for line in Path(path).read_text().splitlines():
            rec = json.loads(line)
            out += rec.get("in", "")
    except (OSError, ValueError):
        pass
    return out


def log_start(path):
    try:
        return json.loads(Path(path).read_text().splitlines()[0])
    except (OSError, ValueError, IndexError):
        return None


# ─── Harness ───────────────────────────────────────────────────────────────

_n = [0]


class SizedPty(PtyClient):
    """PtyClient with the window size set before the client starts. The parent
    keeps its slave fd open, as the user's shell does for a real terminal:
    macOS drops unread output once the last slave fd closes, which would make
    a slow reader look like tmux never wrote the terminal-restore codes."""

    def __init__(self, cmd, env, rows, cols, cwd=None):
        import fcntl
        import pty
        import struct
        import termios

        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, env=env,
                                     start_new_session=True, cwd=cwd)
        self.slave = slave
        os.set_blocking(self.master, False)
        self.out = b""

    def drain_all(self, quiet=0.3):
        """Read until nothing new has arrived for `quiet` seconds."""
        last, n = time.time(), len(self.out)
        while time.time() - last < quiet:
            self._drain()
            if len(self.out) != n:
                last, n = time.time(), len(self.out)
            time.sleep(0.02)

    def cleanup(self):
        super().cleanup()
        try:
            os.close(self.slave)
        except OSError:
            pass


class Host:
    """A host server on a private socket with one PTY client attached."""

    def __init__(self, cols=COLS, rows=ROWS):
        _n[0] += 1
        self.sock = f"sb-panel-test-{os.getpid()}-{_n[0]}"
        self.dir = Path(tempfile.mkdtemp(prefix="sb-panel-test-"))
        self.dash_log = self.dir / "dash.log"
        self.env = dict(os.environ)
        self.env.pop("TMUX", None)
        self.env.pop("TMUX_PANE", None)
        self.env.update({
            "SB_AGENTS_PANEL_SOCKET": self.sock,
            "SB_AGENTS_DASH_PREFS": str(self.dir / "prefs.json"),
            "TERM": "xterm-256color",
        })
        argv = panel.host_argv(self.rec_cmd(self.dash_log), env=self.env,
                               pid=f"test{_n[0]}", cwd=str(self.dir))
        self.client = SizedPty(argv, self.env, rows, cols)
        self.dash_pane = None
        if _wait(lambda: log_start(self.dash_log), 8):
            self.dash_pane = log_start(self.dash_log).get("pane")
        self.penv = dict(self.env, TMUX_PANE=self.dash_pane or "", SB_AGENTS_PANEL_HOST="1")

    @staticmethod
    def rec_cmd(log):
        return [sys.executable, str(Path(__file__).resolve()), "--recorder", str(log)]

    def tmux(self, *args):
        return subprocess.run(["tmux", "-L", self.sock, *args], capture_output=True, text=True)

    def opt(self, name):
        """An option's effective value for the dashboard pane (inherited too)."""
        return self.tmux("display", "-p", "-t", self.dash_pane, "#{" + name + "}").stdout.strip()

    def state(self):
        return panel.state(env=self.penv)

    def open(self, width=70, full=False, name="job"):
        log = self.dir / f"{name}.log"
        pid = panel.open_panel(self.rec_cmd(log), str(self.dir), f"{name}-id", f"{name} title",
                               width, full=full, env=self.penv)
        _wait(lambda: log_start(log), 5)
        return pid, log

    def type(self, data: bytes, pause=0.15):
        self.client.send(data)
        time.sleep(pause)
        self.client._drain()

    def click(self, x, y, pause=0.2):
        """Left click at 1-based cell (x, y) as an SGR mouse terminal sends it."""
        self.client.send(f"\x1b[<0;{x};{y}M".encode())
        time.sleep(0.03)
        self.client.send(f"\x1b[<0;{x};{y}m".encode())
        time.sleep(pause)

    def close(self):
        self.tmux("kill-server")
        self.client.cleanup()
        shutil.rmtree(self.dir, ignore_errors=True)


def _wait(pred, timeout):
    # Generous: Vitest runs this beside other suites, and it returns early.
    deadline = time.time() + timeout * 3
    while time.time() < deadline:
        try:
            v = pred()
        except Exception:
            v = None
        if v:
            return v
        time.sleep(0.05)
    return None


KEYS = {
    "BTab": b"\x1b[Z",
    "C-S-Left": b"\x1b[1;6D",
    "C-S-Right": b"\x1b[1;6C",
    "C-M-Left": b"\x1b[1;7D",
    "C-M-Right": b"\x1b[1;7C",
    "C-S-Up": b"\x1b[1;6A",
    "C-S-Down": b"\x1b[1;6B",
    "M-S-Left": b"\x1b[1;4D",
    "M-S-Right": b"\x1b[1;4C",
}


# ─── Scenarios ─────────────────────────────────────────────────────────────


def scenario_host_starts():
    h = Host()
    try:
        start = log_start(h.dash_log)
        check("host: pane program runs", bool(start), "recorder never started")
        if not start:
            return
        check("host: SB_AGENTS_PANEL_HOST=1 in the pane", start.get("host") == "1", start)
        check("host: session named dash-<pid>", start.get("session") == f"dash-test{_n[0]}", start)
        st = h.state()
        check("host: state() with one pane", st is not None and st.panel_pane is None
              and st.dash_active and st.window_cols == COLS and st.dash_cols == COLS, st)
        title = h.tmux("display", "-p", "-t", h.dash_pane, "#{@sb_panel_title}").stdout.strip()
        check("host: dashboard pane titled", title == "Dashboard", title)
        bs = h.opt("pane-border-status")
        check("host: no title row without a panel", bs == "off", bs)
        check("host: in_host() true in the pane env", panel.in_host(h.penv))
        # tmux sends Shift-↑ as ESC[1;2A; the dashboard pane's terminfo must
        # name it or curses hands the dashboard a raw escape.
        check("host: dashboard TERM knows Shift-↑ as tmux sends it",
              start.get("shift_up") == "\x1b[1;2A", start)
    finally:
        h.close()


def scenario_open_and_state():
    h = Host()
    try:
        pid, log = h.open(width=70)
        check("open: returns a pane id", bool(pid) and pid.startswith("%"), pid)
        st = h.state()
        check("open: split at the asked width", st and st.panel_cols == 70, st)
        check("open: dashboard keeps the rest", st and st.dash_cols == COLS - 70 - 1, st)
        check("open: panel is active", st and not st.dash_active, st)
        check("open: job id read back", st and st.panel_job == "job-id", st)
        check("open: not zoomed", st and not st.zoomed, st)
        bs = h.opt("pane-border-status")
        check("open: title row on", bs == "top", bs)
        check("open: dashboard got a focus-out report",
              _wait(lambda: "\x1b[O" in read_log(h.dash_log), 2), repr(read_log(h.dash_log)))
        # A second open swaps the job in place and keeps the width.
        pid2, log2 = h.open(width=90, name="job2")
        st = h.state()
        check("open again: same pane, swapped job",
              pid2 == pid and st and st.panel_job == "job2-id", (pid, pid2, st))
        check("open again: width kept", st and st.panel_cols == 70, st)
        # Full screen open.
        panel.close_panel(env=h.penv)
        _wait(lambda: h.state() and not h.state().panel_pane, 3)
        h.open(width=70, full=True, name="job3")
        st = h.state()
        check("open full: zoomed", st and st.zoomed and not st.dash_active, st)
    finally:
        h.close()


def scenario_hop_keys():
    h = Host()
    try:
        _, log = h.open(width=70)
        panel.set_shift_tab(True, env=h.penv)  # off by default: Claude uses Shift-Tab
        for key in ("BTab", "C-S-Left", "C-S-Right"):
            before = h.state()
            h.type(KEYS[key])
            after = _wait(lambda: (s := h.state()) and s.dash_active != before.dash_active and s, 2)
            check(f"hop: {key} switches the active pane", bool(after), (before, h.state()))
        rec = read_log(log) + read_log(h.dash_log)
        check("hop: keys not passed to either pane",
              not any(KEYS[k] .decode() in rec for k in ("BTab", "C-S-Left", "C-S-Right")), repr(rec))
        # Shift-Tab off: it reaches the active pane instead.
        panel.set_shift_tab(False, env=h.penv)
        before = h.state()
        h.type(KEYS["BTab"])
        active_log = h.dash_log if before.dash_active else log
        _wait(lambda: "\x1b[Z" in read_log(active_log), 2)
        st = h.state()
        check("hop: Shift-Tab off passes it through",
              st.dash_active == before.dash_active and "\x1b[Z" in read_log(active_log),
              (before, st, repr(read_log(active_log))))
        before = h.state()
        h.type(KEYS["C-S-Left"])
        check("hop: Ctrl-Shift-← still switches with Shift-Tab off",
              bool(_wait(lambda: h.state().dash_active != before.dash_active, 2)))
        panel.set_shift_tab(True, env=h.penv)
    finally:
        h.close()


def _active_pane(h):
    out = h.tmux("list-panes", "-t", h.dash_pane, "-F", "#{pane_active} #{pane_id}").stdout
    return next((l.split()[1] for l in out.splitlines() if l.startswith("1 ")), None)


def _hop(h, key, want):
    """Type a key and wait for the pane `want` to be the active one."""
    h.type(KEYS[key])
    return bool(_wait(lambda: _active_pane(h) == want, 2))


def scenario_direction_keys():
    """Ctrl-Alt-← / → move left / right and wrap at the window edge."""
    h = Host()
    try:
        job, log = h.open(width=70)
        dash = h.dash_pane
        panel.focus("dash", env=h.penv)
        check("direction: Ctrl-Alt-→ on the dashboard goes right, to the job",
              _hop(h, "C-M-Right", job), _active_pane(h))
        check("direction: Ctrl-Alt-→ on the job wraps to the dashboard",
              _hop(h, "C-M-Right", dash), _active_pane(h))
        check("direction: Ctrl-Alt-← on the dashboard wraps to the job",
              _hop(h, "C-M-Left", job), _active_pane(h))
        check("direction: Ctrl-Alt-← on the job goes left, to the dashboard",
              _hop(h, "C-M-Left", dash), _active_pane(h))
        st = h.state()
        check("direction: the split is unchanged", st and st.panel_cols == 70 and not st.zoomed, st)
        # Full screen job: the keys still reach the other pane, as Shift-Tab does.
        panel.zoom("on", env=h.penv)
        check("direction: zoomed on the job", h.state().zoomed and not h.state().dash_active, h.state())
        check("direction: Ctrl-Alt-← from a full screen job goes to the dashboard",
              _hop(h, "C-M-Left", dash), _active_pane(h))
        check("direction: and leaves full screen, as Ctrl-Shift-← does", not h.state().zoomed, h.state())
        rec = read_log(log) + read_log(h.dash_log)
        check("direction: keys not passed to either pane",
              not any(KEYS[k].decode() in rec for k in ("C-M-Left", "C-M-Right")), repr(rec))
        # A third pane on the far right: a direction, not "the other pane".
        third = h.tmux("split-window", "-h", "-d", "-t", job, "-P", "-F", "#{pane_id}",
                       "sleep", "60").stdout.strip()
        check("direction: third pane made", third.startswith("%"), third)
        h.tmux("select-pane", "-t", dash)
        check("direction: three panes, → goes dashboard to job", _hop(h, "C-M-Right", job),
              _active_pane(h))
        check("direction: three panes, → goes job to the third", _hop(h, "C-M-Right", third),
              _active_pane(h))
        check("direction: three panes, → wraps to the dashboard", _hop(h, "C-M-Right", dash),
              _active_pane(h))
        check("direction: three panes, ← wraps to the third", _hop(h, "C-M-Left", third),
              _active_pane(h))
        check("direction: three panes, ← goes third to job", _hop(h, "C-M-Left", job),
              _active_pane(h))
    finally:
        h.close()


def scenario_zoom_resize_keys():
    h = Host()
    try:
        _, log = h.open(width=70)
        panel.focus("dash", env=h.penv)
        h.type(KEYS["C-S-Up"])
        st = _wait(lambda: (s := h.state()) and s.zoomed and s, 2)
        check("zoom: Ctrl-Shift-↑ zooms the job pane and focuses it",
              st and st.zoomed and not st.dash_active, h.state())
        h.type(KEYS["C-S-Up"])
        check("zoom: Ctrl-Shift-↑ again stays zoomed", h.state().zoomed, h.state())
        h.type(KEYS["C-S-Down"])
        st = _wait(lambda: (s := h.state()) and not s.zoomed and s, 2)
        check("zoom: Ctrl-Shift-↓ leaves zoom", bool(st), h.state())
        check("zoom: width back after unzoom", st and st.panel_cols == 70, st)
        rec = read_log(log) + read_log(h.dash_log)
        check("zoom: keys not passed on", "\x1b[1;6A" not in rec and "\x1b[1;6B" not in rec, repr(rec))
        h.type(KEYS["M-S-Left"])
        st = _wait(lambda: (s := h.state()) and s.panel_cols == 74 and s, 2)
        check("resize: Alt-Shift-← widens the panel by 4", bool(st), h.state())
        h.type(KEYS["M-S-Right"])
        h.type(KEYS["M-S-Right"])
        st = _wait(lambda: (s := h.state()) and s.panel_cols == 66 and s, 2)
        check("resize: Alt-Shift-→ narrows it", bool(st), h.state())
        rec = read_log(log) + read_log(h.dash_log)
        check("resize: keys not passed on", "\x1b[1;4D" not in rec and "\x1b[1;4C" not in rec, repr(rec))
        # Backend resize / reset.
        panel.resize(10, env=h.penv)
        check("resize(): +10", h.state().panel_cols == 76, h.state())
        panel.reset_width(env=h.penv)
        check("reset_width(): default", h.state().panel_cols == panel.default_width(COLS), h.state())
        # Double-click on the divider resets the width (run-shell → backend).
        panel.resize(-20, env=h.penv)
        dash_cols = h.state().dash_cols
        x = dash_cols + 1  # the divider column, 1-based
        for _ in range(2):
            h.client.send(f"\x1b[<0;{x};10M".encode())
            h.client.send(f"\x1b[<0;{x};10m".encode())
            time.sleep(0.05)
        st = _wait(lambda: (s := h.state()) and s.panel_cols == panel.default_width(COLS) and s, 3)
        check("mouse: double-click on the divider resets the width", bool(st), h.state())
        # Zoom / resize via the backend.
        panel.zoom("toggle", env=h.penv)
        check("zoom(toggle): on", h.state().zoomed)
        check("resize(): ignored while zoomed", panel.resize(4, env=h.penv) is False)
        panel.zoom("off", env=h.penv)
        check("zoom(off)", not h.state().zoomed)
        panel.focus("dash", env=h.penv)
        check("focus(dash)", h.state().dash_active)
        panel.focus("other", env=h.penv)
        check("focus(other)", not h.state().dash_active)
    finally:
        h.close()


def scenario_pass_through():
    h = Host()
    try:
        for key in ("BTab", "C-S-Left", "C-S-Right", "C-M-Left", "C-M-Right", "C-S-Up", "C-S-Down",
                    "M-S-Left", "M-S-Right"):
            h.type(KEYS[key])
            got = _wait(lambda: KEYS[key].decode() in read_log(h.dash_log), 2)
            check(f"one pane: {key} reaches the dashboard", bool(got), repr(read_log(h.dash_log)))
        st = h.state()
        check("one pane: still one pane, not zoomed", st.panel_pane is None and not st.zoomed, st)
    finally:
        h.close()


def scenario_click_focus():
    h = Host()
    try:
        _, log = h.open(width=70)
        n_before = len(read_log(h.dash_log))
        h.click(10, 10)
        st = _wait(lambda: (s := h.state()) and s.dash_active and s, 2)
        check("click: inactive dashboard pane becomes active", bool(st), h.state())
        new = read_log(h.dash_log)[n_before:]
        check("click: the press is not passed to the dashboard", "M" not in new.replace("\x1b[I", ""),
              repr(new))
        h.click(10, 10)
        new = read_log(h.dash_log)[n_before:]
        check("click: a click on the active pane reaches it", "\x1b[<0;" in new and new.count("M") >= 1,
              repr(new))
        n_job = len(read_log(log))
        h.click(COLS - 10, 10)
        st = _wait(lambda: (s := h.state()) and not s.dash_active and s, 2)
        check("click: inactive job pane becomes active", bool(st), h.state())
        new = read_log(log)[n_job:]
        check("click: the press is not passed to the job", "M" not in new.replace("\x1b[I", ""), repr(new))
    finally:
        h.close()


def scenario_pane_closes():
    h = Host()
    try:
        _, log = h.open(width=70)
        h.type(b"Q")  # the job pane is active; the recorder exits
        st = _wait(lambda: (s := h.state()) and s.panel_pane is None and s, 3)
        check("close: panel pane gone when its program exits", bool(st), h.state())
        check("close: dashboard back to full width", st and st.dash_cols == COLS, st)
        check("close: dashboard active again", st and st.dash_active, st)
        bs = h.opt("pane-border-status")
        check("close: title row off again (layout hook)", bs == "off", bs)
        h.open(width=70, name="job2")
        check("close_panel(): true with a panel", panel.close_panel(env=h.penv))
        st = _wait(lambda: (s := h.state()) and s.panel_pane is None and s, 3)
        check("close_panel(): back to one full-width pane", st and st.dash_cols == COLS, st)
        check("close_panel(): false with no panel", panel.close_panel(env=h.penv) is False)
    finally:
        h.close()


def scenario_session_end():
    h = Host()
    try:
        h.open(width=70)
        # Read what the client painted so far: macOS drops unread PTY output
        # once the slave side closes.
        h.client.wait_output("RECORDER UP", 3)
        # The dashboard (left) quitting ends the session in the real wrapper;
        # here kill-session stands in for it. The client must exit cleanly.
        h.tmux("kill-session", "-t", f"=dash-test{_n[0]}")
        rc = h.client.wait_exit(5)
        h.client.drain_all()
        check("end: client exits when the session ends", rc == 0, rc)
        check("end: client leaves the alternate screen", b"\x1b[?1049l" in h.client.out,
              repr(h.client.out[-200:]))
        alive = h.tmux("list-sessions").returncode == 0
        check("end: server exits with no sessions", not alive)
    finally:
        h.close()


FAKE_DASH = """
import os, sys, time
open(os.environ["FAKE_DASH_LOG"], "a").write(
    "run host=%s tmux=%s\\n" % (os.environ.get("SB_AGENTS_PANEL_HOST"), bool(os.environ.get("TMUX"))))
sys.stdout.write("\\x1b[?1049h\\x1b[?1004h\\x1b[?2004h\\x1b[?1000h\\x1b[?1006h")
# A full frame of box-drawing cells, like the dashboard's last redraw.
for _ in range(3):
    sys.stdout.write("\\x1b[H" + ("\\u2500" * 159 + "\\r\\n") * 39)
    sys.stdout.flush()
sys.stdout.write("\\x1b[2J\\x1b[HFAKE DASH UP\\r\\n")
sys.stdout.flush()
# Quit only when the test says so, so a slow machine cannot race it.
go = os.environ["FAKE_DASH_LOG"] + ".go"
deadline = time.time() + 20
while not os.path.exists(go) and time.time() < deadline:
    time.sleep(0.05)
for _ in range(3):
    sys.stdout.write("\\x1b[H" + ("\\u2550" * 159 + "\\r\\n") * 39)
sys.stdout.write("\\x1b[?1000l\\x1b[?1006l\\x1b[?2004l\\x1b[?1004l\\x1b[?1049l")
sys.stdout.flush()
# Crash stand-ins: FAKE_DASH_TRACE writes a traceback to the note the way
# write_panel_note does; FAKE_DASH_RC is the exit code.
note = os.environ.get("SB_AGENTS_PANEL_NOTE")
if os.environ.get("FAKE_DASH_TRACE") and note:
    open(note, "w").write("Traceback (most recent call last):\\nRuntimeError: boom\\n")
sys.exit(int(os.environ.get("FAKE_DASH_RC", "0")))
"""

RESTORE = (b"\x1b[?1049l",)


def _wrapper_run(panel_env):
    """scripts/sb-agents dash with a stand-in dashboard (SB_AGENTS_DASH_BIN)."""
    _n[0] += 1
    d = Path(tempfile.mkdtemp(prefix="sb-panel-wrap-"))
    fake = d / "fake-dash.py"
    fake.write_text(FAKE_DASH)
    sock = f"sb-panel-test-{os.getpid()}-{_n[0]}"
    env = dict(os.environ)
    for k in ("TMUX", "TMUX_PANE", "SB_AGENTS_PANEL_HOST", "SB_AGENTS_PANEL"):
        env.pop(k, None)
    env.update({"SB_AGENTS_PANEL_SOCKET": sock, "SB_AGENTS_DASH_BIN": str(fake),
                "FAKE_DASH_LOG": str(d / "log"), "TERM": "xterm-256color"})
    env.update(panel_env)
    c = SizedPty([str(REPO / "scripts" / "sb-agents"), "dash"], env, ROWS, COLS)
    up = c.wait_output("FAKE DASH UP", 20)
    running = subprocess.run(["tmux", "-L", sock, "list-sessions"], capture_output=True).returncode == 0
    (d / "log.go").write_text("")
    rc = c.wait_exit(20)
    c.drain_all()
    left = subprocess.run(["tmux", "-L", sock, "list-sessions"], capture_output=True).returncode == 0
    log = (d / "log").read_text() if (d / "log").exists() else ""
    subprocess.run(["tmux", "-L", sock, "kill-server"], capture_output=True)
    if rc is None:
        c.cleanup()
    shutil.rmtree(d, ignore_errors=True)
    return up, running, rc, left, log, c.out


def scenario_wrapper_hosted():
    for trial in range(3):
        up, running, rc, left, log, out = _wrapper_run({"SB_AGENTS_PANEL": "1"})
        tag = f"wrapper on #{trial + 1}"
        check(f"{tag}: dashboard runs inside the host", up and running and "host=1 tmux=True" in log,
              (up, running, log))
        check(f"{tag}: quitting exits 0 and ends the session", rc == 0 and not left, (rc, left))
        tail = out[-600:]
        check(f"{tag}: terminal restored after quit",
              all(p in tail for p in RESTORE) or b"[exited]" in tail,
              repr(tail[-120:]))
        check(f"{tag}: dashboard ran once", log.count("run ") == 1, log)


def scenario_wrapper_crash():
    """A dashboard that dies inside the host: its pane closes at once, so
    the outer run prints the note once the terminal is restored."""
    up, running, rc, left, log, out = _wrapper_run(
        {"SB_AGENTS_PANEL": "1", "FAKE_DASH_TRACE": "1", "FAKE_DASH_RC": "1"})
    check("crash: dashboard ran in the host", up and running, (up, running, log))
    check("crash: session ended, wrapper exits 1", rc == 1 and not left, (rc, left))
    tail = out.split(b"\x1b[?1049l")[-1]
    check("crash: traceback printed after the terminal is back", b"RuntimeError: boom" in tail,
          repr(out[-300:]))
    up, running, rc, left, log, out = _wrapper_run({"SB_AGENTS_PANEL": "1", "FAKE_DASH_RC": "5"})
    check("crash: a bare exit code is reported", rc == 1 and not left
          and b"the dashboard exited with code 5" in out.split(b"\x1b[?1049l")[-1],
          (rc, left, repr(out[-300:])))
    notes = list(Path(os.environ.get("TMPDIR", "/tmp")).glob("sb-agents-panel-note.*"))
    up, running, rc, left, log, out = _wrapper_run({"SB_AGENTS_PANEL": "1"})
    after = list(Path(os.environ.get("TMPDIR", "/tmp")).glob("sb-agents-panel-note.*"))
    check("crash: a clean quit prints nothing and leaves no note",
          rc == 0 and b"dashboard" not in out.split(b"\x1b[?1049l")[-1]
          and len(after) <= len(notes), (rc, len(notes), len(after)))


def scenario_wrapper_off():
    up, running, rc, left, log, _ = _wrapper_run({"SB_AGENTS_PANEL": "0"})
    check("wrapper SB_AGENTS_PANEL=0: no tmux, dashboard runs as before",
          up and not running and "host=None tmux=False" in log and rc == 0, (up, running, log, rc))
    # On by default since step 5: unset hosts, like SB_AGENTS_PANEL=1.
    up, running, rc, left, log, _ = _wrapper_run({})
    check("wrapper unset: hosts by default (PANEL_DEFAULT_ON)",
          up and running and "host=1 tmux=True" in log and rc == 0 and not left,
          (up, running, log, rc, left))


# ─── The real dashboard in the host ────────────────────────────────────────

FAKE_CLAUDE = HERE / "fake-claude.py"
JOBS = [("aaaa0000", "done", "alpha job"), ("aaaa0001", "idle", "beta job"),
        ("aaaa0002", "failed", "gamma job")]


def make_root():
    """Fixture jobs, shims (claude = fake-claude.py, the rest refuse) and
    temp paths for every piece of state the dashboard writes."""
    root = Path(tempfile.mkdtemp(prefix="sb-panel-dash-"))
    for d in ("home/.claude", "jobs", "state/archive", "shims"):
        (root / d).mkdir(parents=True, exist_ok=True)
    for i, (jid, st, name) in enumerate(JOBS):
        jd = root / "jobs" / jid
        jd.mkdir()
        (jd / "state.json").write_text(json.dumps({
            "state": st, "name": name, "nameSource": "auto", "template": "claude",
            "createdAt": f"2026-11-2{i}T10:00:00.000Z", "updatedAt": f"2026-11-2{i}T10:05:00.000Z",
            "sessionId": f"s{i}", "daemonShort": jid, "cwd": str(root), "tokens": 1}))
    claude = root / "shims" / "claude"
    claude.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(FAKE_CLAUDE))}\n")
    claude.chmod(0o755)
    for name in ("devin", "gh", "open", "osascript", "terminal-notifier", "pbcopy"):
        p = root / "shims" / name
        p.write_text("#!/bin/sh\nexit 1\n")
        p.chmod(0o755)
    return root


class DashHost:
    """`scripts/sb-agents dash` with SB_AGENTS_PANEL=1 on a private socket,
    driven through a PTY client like a real terminal."""

    def __init__(self, root, cols=COLS, rows=ROWS, args=(), extra_env=None):
        _n[0] += 1
        self.root = root
        self.cols = cols
        self.sock = f"sb-panel-test-{os.getpid()}-{_n[0]}"
        self.keylog = root / f"keys-{_n[0]}.log"
        st = root / "state"
        self.prefs = st / "prefs.json"
        self.env = {
            "HOME": str(root / "home"), "TERM": "xterm-256color", "LANG": "en_US.UTF-8",
            "PATH": str(root / "shims") + ":" + os.environ.get("PATH", "/usr/bin:/bin"),
            "SB_AGENTS_PANEL": "1", "SB_AGENTS_PANEL_SOCKET": self.sock,
            "SB_AGENTS_TMUX_SOCKET": self.sock + "-devin",
            "SB_AGENTS_KEYLOG": str(self.keylog), "SB_AGENTS_DASH_PREFS": str(self.prefs),
            "SB_AGENTS_JOBS_DIR": str(root / "jobs"), "SB_AGENTS_SIDECAR": str(st / "sidecar.json"),
            "SB_AGENTS_ARCHIVE_DIR": str(st / "archive"), "SB_AGENTS_ARCHIVE_LOG": str(st / "archive.log"),
            "SB_AGENTS_DEVIN_BIN": "sb-agents-test-no-devin", "SB_AGENTS_DEVIN_DATA_DIR": str(st / "devin"),
            "SB_AGENTS_PRS_CACHE": str(st / "prs.json"), "SB_AGENTS_PR_LINKS_CACHE": str(st / "links.json"),
            "SB_AGENTS_LIVE_CACHE": str(st / "live.json"), "SB_AGENTS_JIRA_CACHE": str(st / "jira.json"),
            "SB_AGENTS_JIRA_NOTIFY": "0", "SB_AGENTS_ENV_FILE": str(st / "env"),
            "SB_AGENTS_SLACK_REVIEWS_CACHE": str(st / "slack.json"),
            "SB_AGENTS_PROMPT_HISTORY": str(st / "history.json"),
            "SB_AGENTS_AWAKE_STATE": str(st / "awake.json"), "SB_AGENTS_AWAKE_BIN": "/usr/bin/true",
            "SB_AGENTS_USAGE_POLL_SECS": "0", "SB_AGENTS_DOCKER_REFRESH_SECS": "0",
            "SB_AGENTS_ATTACH_CAPTURE_DIR": str(st / "captures"),
        }
        self.env.update(extra_env or {})
        # Started in the fixture root: the default job scope lists only the
        # jobs whose cwd is the dashboard's directory.
        self.client = SizedPty([str(REPO / "scripts" / "sb-agents"), "dash", *args],
                               self.env, rows, cols, cwd=str(root))
        self.dash_pane = _wait(self._find_dash_pane, 10)
        self.penv = dict(self.env, TMUX_PANE=self.dash_pane or "", SB_AGENTS_PANEL_HOST="1")
        self.up = bool(self.dash_pane) and bool(_wait(lambda: "alpha" in self.screen(), 10))
        time.sleep(0.5)

    def _find_dash_pane(self):
        out = self.tmux("list-panes", "-a", "-F", "#{pane_id}\t#{@sb_panel_job}").stdout
        return next((ln.split("\t")[0] for ln in out.splitlines() if ln.endswith("\t")), None)

    def tmux(self, *args):
        return subprocess.run(["tmux", "-L", self.sock, *args], capture_output=True, text=True)

    def state(self):
        return panel.state(env=self.penv)

    def screen(self, pane=None):
        return self.tmux("capture-pane", "-p", "-t", pane or self.dash_pane or "").stdout

    def type(self, data, pause=0.4):
        self.client.send(data)
        time.sleep(pause)
        self.client._drain()

    def click_at(self, col, row, button=0, pause=0.6):
        """Click at 0-based (col, row) of the dashboard's pane: an SGR press
        and release sent through the client, as a terminal sends them."""
        pos = self.tmux("display", "-p", "-t", self.dash_pane, "#{pane_left} #{pane_top}").stdout.split()
        x, y = int(pos[0]) + col + 1, int(pos[1]) + row + 1
        self.client.send(f"\x1b[<{button};{x};{y}M".encode())
        time.sleep(0.03)
        self.client.send(f"\x1b[<{button};{x};{y}m".encode())
        time.sleep(pause)
        self.client._drain()

    def click_text(self, text, pause=0.6):
        """Left click on `text` in the dashboard's pane (its second cell).
        The line must be plain text up to `text` (one cell per character)."""
        lines = self.screen().splitlines()
        row = next((i for i, ln in enumerate(lines) if text in ln), None)
        if row is None:
            return False
        self.click_at(lines[row].index(text) + 1, row, pause=pause)
        return True

    def opened(self):
        """Job ids the dashboard opened, in order (from its key log)."""
        try:
            text = self.keylog.read_text()
        except OSError:
            return []
        return re.findall(r"^open: id='([^']*)'", text, re.M)

    def panel_opens(self):
        """Job ids the dashboard actually put in the panel, in order."""
        try:
            text = self.keylog.read_text()
        except OSError:
            return []
        return re.findall(r"^panel: open '([^']*)'.* -> '%", text, re.M)

    def width_pref(self):
        try:
            return json.loads(self.prefs.read_text()).get("panel_width")
        except (OSError, ValueError):
            return None

    def quit(self):
        self.type(b"q", 0.8)
        prompt = self.screen()
        self.type(b"y", 0)
        rc = self.client.wait_exit(10)
        self.client.drain_all()
        return prompt, rc

    def close(self):
        self.tmux("kill-server")
        subprocess.run(["tmux", "-L", self.sock + "-devin", "kill-server"], capture_output=True)
        self.client.cleanup()


def _panel_open(h, job=None, timeout=5):
    return _wait(lambda: (s := h.state()) and s.panel_pane and (job is None or s.panel_job == job)
                 and s, timeout)


def _panel_gone(h, timeout=5):
    return _wait(lambda: (s := h.state()) and s.panel_pane is None and s, timeout)


def scenario_dash_open_switch_resize_close():
    root = make_root()
    h = DashHost(root)
    try:
        check("dash: hosted dashboard is up", h.up and bool(h.dash_pane), h.screen()[-400:])
        h.type(b"\r", 0.2)
        st = _panel_open(h)
        first = (h.panel_opens() or [None])[-1]
        check("dash: Enter opens the job in the side panel", bool(st) and st.panel_job == first,
              (st, h.panel_opens()))
        check("dash: panel at the default width", st and st.panel_cols == panel.default_width(COLS), st)
        check("dash: the panel is the active pane", st and not st.dash_active, st)
        view = _wait(lambda: "THREAD VIEW" in h.screen(st.panel_pane) and True, 5) if st else None
        check("dash: the job's view runs in the panel", bool(view),
              h.screen(st.panel_pane) if st else "")
        log = h.keylog.read_text() if h.keylog.exists() else ""
        check("dash: focus reports reach the dashboard and are decoded",
              "focus:" in log or "key:" in log,
              log[-300:])
        check("dash: the dashboard did not quit or prompt on a focus report",
              "Quit the dashboard?" not in h.screen(), h.screen()[-300:])

        panel.set_shift_tab(True, env=h.penv)  # the dashboard starts with it off
        h.type(KEYS["BTab"])
        st2 = _wait(lambda: (s := h.state()) and s.dash_active and s, 3)
        check("dash: Shift-Tab moves to the dashboard", bool(st2), h.state())
        h.type(b"\r", 0.6)
        st3 = h.state()
        check("dash: Enter on the open job's row only focuses the panel",
              st3 and not st3.dash_active and h.panel_opens() == [first], (st3, h.panel_opens()))
        h.type(KEYS["BTab"])
        h.type(b"\x1b[B", 0.3)  # ↓ to another job
        h.type(b"\r", 0.2)
        second = _wait(lambda: len(h.panel_opens()) == 2 and h.panel_opens()[-1], 5)
        st4 = _panel_open(h, job=second)
        check("dash: opening another job swaps the panel in place",
              bool(st4) and second != first and st4.panel_pane == st.panel_pane,
              (st4, h.panel_opens()))

        h.type(KEYS["M-S-Right"], 0.3)  # divider 4 columns right: panel narrower
        want = panel.default_width(COLS) - 4
        pref = _wait(lambda: (p := h.width_pref()) and p.get("cols") == want and p, 4)
        check("dash: key resize is saved (debounced)", pref == {"cols": want, "of": COLS},
              (h.width_pref(), h.state()))
        st5 = h.state()
        bx = st5.dash_cols + 1 if st5 else 0  # 1-based column of the divider
        h.client.send(f"\x1b[<0;{bx};12M".encode())
        time.sleep(0.05)
        for dx in (2, 4, 6, 8):
            h.client.send(f"\x1b[<32;{bx + dx};12M".encode())
            time.sleep(0.04)
        h.client.send(f"\x1b[<0;{bx + 8};12m".encode())
        time.sleep(0.4)
        st6 = h.state()
        dragged = st6.panel_cols if st6 else 0
        check("dash: dragging the divider resizes the panel", st6 and dragged == want - 8,
              (st5, st6))
        check("dash: grabbing the divider leaves the focus in the panel",
              st6 and not st6.dash_active, st6)
        pref = _wait(lambda: (p := h.width_pref()) and p.get("cols") == dragged and p, 4)
        check("dash: dragged width is saved", pref == {"cols": dragged, "of": COLS}, h.width_pref())

        # A click on the inactive dashboard pane only activates it: no row
        # opens, and the release that follows is ignored.
        time.sleep(0.5)
        n = len(h.panel_opens())
        h.client.send(b"\x1b[<0;5;12M")
        time.sleep(0.03)
        h.client.send(b"\x1b[<0;5;12m")
        time.sleep(0.6)
        st7 = h.state()
        check("dash: click on the dashboard pane only focuses it",
              st7 and st7.dash_active and len(h.panel_opens()) == n, (st7, h.panel_opens()))
        # Move the cursor off the open job, so landing back on it is the
        # dashboard's doing.
        h.type(b"\x1b[A", 0.3)
        h.type(KEYS["BTab"])

        h.type(b"\x1b[D", 0.2)  # ← at the job's empty prompt
        gone = _panel_gone(h, 6)
        check("dash: ← in the job closes the panel", bool(gone) and gone.dash_cols == COLS, h.state())
        time.sleep(0.6)
        h.type(b"\r", 0.2)
        reopened = _wait(lambda: len(h.panel_opens()) == n + 1 and h.panel_opens()[-1], 5)
        st8 = _panel_open(h)
        check("dash: closing lands on the job that was open", reopened == second,
              (reopened, second, h.panel_opens()))
        check("dash: reopens at the saved width", st8 and st8.panel_cols == dragged, (st8, dragged))

        h.type(KEYS["BTab"])
        h.type(b"\x1b[D", 0.4)  # ← on the open job's row, dashboard side
        gone = _panel_gone(h, 4)
        check("dash: ← on the open job's row closes the panel", bool(gone), h.state())

        h.type(b"\r", 0.2)
        _panel_open(h)
        h.type(KEYS["BTab"])
        prompt, rc = h.quit()
        check("dash: quit prompt says the panel closes too", "side panel closes too" in prompt,
              prompt[-400:])
        check("dash: quitting exits cleanly", rc == 0, rc)
        check("dash: no host server left", h.tmux("list-sessions").returncode != 0)
        return root, dragged
    finally:
        h.close()


def scenario_dash_restart(root, saved):
    h = DashHost(root)
    try:
        check("restart: dashboard is up again", h.up)
        h.type(b"\r", 0.2)
        st = _panel_open(h)
        check("restart: width survives a restart", st and st.panel_cols == saved, (st, saved))
        h.type(KEYS["BTab"])
        h.quit()
    finally:
        h.close()
    wide = 200
    h = DashHost(root, cols=wide)
    try:
        h.type(b"\r", 0.2)
        st = _panel_open(h)
        want = panel.restore_width({"cols": saved, "of": COLS}, wide)
        check("restart: a wider window scales the saved width", st and st.panel_cols == want,
              (st, want))
        h.type(KEYS["BTab"])
        h.quit()
    finally:
        h.close()


def scenario_dash_open_flag(root):
    h = DashHost(root, args=("--open", JOBS[1][0]))
    try:
        st = _panel_open(h, job=JOBS[1][0], timeout=8)
        check("--open: opens the job in the side panel after the first draw", bool(st), h.state())
        check("--open: the dashboard stays up beside it", "1:Jobs" in h.screen(), h.screen()[-300:])
        h.type(KEYS["BTab"])
        h.quit()
    finally:
        h.close()


def _sort_pref(h):
    try:
        return json.loads(h.prefs.read_text()).get("sort_mode")
    except (OSError, ValueError):
        return None


def scenario_dash_tab_key(root):
    """Tab on the Jobs tab goes to the job in the panel. It is the
    dashboard's key, not a tmux binding: in the job it stays the job's own
    key. It never cycles the sort (s does)."""
    h = DashHost(root)
    try:
        sort = _sort_pref(h)
        h.type(b"\t", 0.5)
        check("tab: with no panel open the dashboard only says so",
              "none is open" in h.screen() and h.state() and h.state().panel_pane is None,
              h.screen()[-300:])
        check("tab: the sort is left alone", _sort_pref(h) == sort, (_sort_pref(h), sort))
        h.type(b"s", 0.5)
        check("tab: s still cycles the sort", _sort_pref(h) not in (None, sort),
              (_sort_pref(h), sort))
        sort = _sort_pref(h)

        h.type(b"\r", 0.2)
        st = _panel_open(h)
        check("tab: the job opens and is the active pane", bool(st) and not st.dash_active, st)
        h.type(b"\t", 0.5)
        st = h.state()
        check("tab: in the job, Tab stays with the job", st and not st.dash_active, st)
        h.type(KEYS["C-S-Left"])
        st = _wait(lambda: (s := h.state()) and s.dash_active and s, 3)
        check("tab: Ctrl-Shift-← goes back to the dashboard", bool(st), h.state())
        h.type(b"\x1b[B", 0.3)  # ↓: off the open job's row
        h.type(b"\t", 0.2)
        st = _wait(lambda: (s := h.state()) and not s.dash_active and s, 3)
        check("tab: on the Jobs tab, Tab moves to the job", bool(st), h.state())
        check("tab: and still leaves the sort alone", _sort_pref(h) == sort, (_sort_pref(h), sort))
        h.type(KEYS["C-S-Left"])
        _wait(lambda: (s := h.state()) and s.dash_active and s, 3)
        h.quit()
    finally:
        h.close()


def scenario_dash_narrow(root):
    h = DashHost(root, cols=100)
    try:
        h.type(b"\r", 0.2)
        st = _wait(lambda: (s := h.state()) and s.panel_pane and s.zoomed and s, 5)
        check("narrow: the job opens full screen (zoomed)", bool(st) and not st.dash_active, h.state())
        # Shift-Tab reaches the job by default (Claude cycles modes with it);
        # this scenario switches with it, so turn the setting on as a user would.
        panel.set_shift_tab(True, env=h.penv)
        h.type(KEYS["BTab"], 0.8)
        st2 = _wait(lambda: (s := h.state()) and s.dash_active and s.zoomed and s, 4)
        check("narrow: switching shows the dashboard alone", bool(st2), h.state())
        scr = h.screen()
        check("narrow: the dashboard said why",
              "the side panel needs" in scr or "panel" in scr.lower(),
              scr[-400:])
        # Ctrl-Alt-← / → flip the same way: one pane at a time, re-zoomed.
        h.type(KEYS["C-M-Right"], 0.8)
        st2 = _wait(lambda: (s := h.state()) and not s.dash_active and s.zoomed and s, 4)
        check("narrow: Ctrl-Alt-→ shows the job alone", bool(st2), h.state())
        h.type(KEYS["C-M-Left"], 0.8)
        st2 = _wait(lambda: (s := h.state()) and s.dash_active and s.zoomed and s, 4)
        check("narrow: Ctrl-Alt-← shows the dashboard alone", bool(st2), h.state())
        h.type(KEYS["BTab"], 0.8)
        h.type(KEYS["C-S-Down"], 0.6)
        st3 = h.state()
        check("narrow: Ctrl-Shift-↓ keeps one pane (no room for a side panel)",
              bool(st3) and st3.zoomed and not st3.dash_active, st3)
        border = h.tmux("display", "-p", "-t", st3.panel_pane if st3 else "",
                        "#{T:pane-border-format}").stdout
        check("narrow: the job's chip offers no 'side panel' key",
              "switch" in border and "side panel" not in border, border)
        h.type(KEYS["BTab"], 0.8)  # back to the dashboard, which quits
        _wait(lambda: (s := h.state()) and s.dash_active, 4)
        prompt, rc = h.quit()
        check("narrow: quit still works", rc == 0, rc)
    finally:
        h.close()


# ─── Setup run in the panel host (plan docs/todos/todo-sarban-setup-followups.md, Part B) ──

HELPER = REPO / "scripts" / "sb-agents-helper.py"


def _setup_root():
    """make_root plus a stub setup program ($SB_AGENTS_SETUP_BIN). The stub
    logs what tmux says about its own pane, waits while `stub-wait` exists
    (so a test can act during the run), writes the record as the real setup
    does at its end, and exits."""
    root = make_root()
    log = root / "setup-stub.log"
    stub = root / "shims" / "setup-stub.sh"
    stub.write_text(f"""#!/bin/sh
tmux display -p -t "$TMUX_PANE" \\
  '#{{window_zoomed_flag}} #{{pane_width}} #{{window_width}} #{{pane_id}} #{{pane_active}}' >> {log}
rootdir="" ; stype=""
while [ $# -gt 0 ]; do
  case "$1" in --root) rootdir=$2; shift ;; --type) stype=$2; shift ;; esac
  shift
done
if [ -e {root}/stub-wait ]; then echo "stub setup waiting"; fi
while [ -e {root}/stub-wait ]; do sleep 0.1; done
{shlex.quote(sys.executable)} {HELPER} setup record --root "$rootdir" --type "$stype" >/dev/null
echo "stub setup done"
""")
    stub.chmod(0o755)
    return root, log, {"SB_AGENTS_SETUP_BIN": str(stub)}


def _stub_seen(log, n):
    """The stub's n-th view of its pane: (zoomed, pane width, window width,
    pane id, active), or None while it has not run that often."""
    try:
        lines = log.read_text().splitlines()
    except OSError:
        return None
    if len(lines) < n:
        return None
    z, pw, ww, pid, act = lines[n - 1].split()
    return z == "1", int(pw), int(ww), pid, act == "1"


def _dash_waits(h, timeout=8):
    return _wait(lambda: "Press Enter to return to the dashboard" in h.screen(), timeout)


def _start_setup(h, label, title):
    """Click `label` on the Models row and wait for the box titled `title`."""
    _wait(lambda: label in h.screen(), 4)
    h.click_text(label)
    return _wait(lambda: title in h.screen(), 4)


def _rerun_setup(h):
    """Start a rerun the way a user can in a narrow dashboard pane (the
    Models row has no room for Rerun setup there): right-click empty space,
    type to filter the menu, Enter, then 2 = Rerun setup in the rerun box.
    True when the stub is running and waiting."""
    h.click_at(5, 25, button=2)
    if not _wait(lambda: "Actions — Dashboard" in h.screen(), 4):
        return False
    h.type(b"rerun setup", 0.4)
    h.type(b"\r", 0.5)
    if not _wait(lambda: "Rerun the single-repo setup?" in h.screen(), 4):
        return False
    h.type(b"2", 0.3)
    return bool(_wait(lambda: "stub setup waiting" in h.screen(), 6))


def _back_side_by_side(h, job, flash):
    """After the run: the panes side by side again, the same job in the
    panel, the dashboard active and showing `flash`."""
    return _wait(lambda: (s := h.state()) and not s.zoomed and s.panel_job == job
                 and s.dash_active and s.dash_cols < s.window_cols
                 and flash in h.screen() and s, 6)


def scenario_dash_setup_zoom():
    """A wide window with a job open beside the dashboard: Setup shows the
    dashboard's pane alone for the run and puts the two panes back after,
    when the run ends and when it is stopped with Ctrl-C; and leaves the
    layout alone when the user un-zooms by hand during the run."""
    root, log, extra = _setup_root()
    h = DashHost(root, extra_env=extra)
    try:
        h.type(b"\r", 0.3)
        st = _panel_open(h)
        job = st.panel_job if st else None
        h.type(KEYS["C-S-Left"])
        before = _wait(lambda: (s := h.state()) and s.dash_active and s, 3)
        check("setup zoom: a job is open beside the focused dashboard",
              bool(before) and before.panel_pane and not before.zoomed, before)

        # 1. A run that ends normally.
        ok = _start_setup(h, "Setup", "Set up Sarban in")
        check("setup zoom: the Setup button opens the type picker", ok, h.screen()[-600:])
        h.type(b"\r", 0.3)  # Single repo
        check("setup zoom: the run waits for Enter", _dash_waits(h), h.screen()[-400:])
        seen = _stub_seen(log, 1)
        check("setup zoom: during the run the window is zoomed on the dashboard's pane",
              bool(seen) and seen[0] and seen[3] == h.dash_pane and seen[4], seen)
        check("setup zoom: the setup program is as wide as the window",
              bool(seen) and seen[1] == seen[2] == COLS, seen)
        h.type(b"\r", 1.0)
        after = _back_side_by_side(h, job, "Setup finished: single")
        check("setup zoom: after Enter both panes are back, same job, dashboard focused",
              bool(after), (h.state(), h.screen()[:300]))
        check("setup zoom: the panel keeps its width",
              bool(after) and after.panel_cols == before.panel_cols, (before, after))

        # 2. A run stopped with Ctrl-C (the rerun box: 2 = Rerun setup).
        (root / "stub-wait").touch()
        ok = _rerun_setup(h)
        check("setup zoom: a rerun starts from the menu and waits", ok, h.screen()[-600:])
        if not ok:
            return
        st = h.state()
        check("setup zoom: the rerun is zoomed on the dashboard too",
              bool(st) and st.zoomed and st.dash_active, st)
        h.type(b"\x03", 0.5)
        check("setup zoom: Ctrl-C stops the run and the dashboard waits",
              _dash_waits(h), h.screen()[-400:])
        (root / "stub-wait").unlink()
        h.type(b"\r", 1.0)
        check("setup zoom: after Ctrl-C both panes are back too",
              bool(_back_side_by_side(h, job, "Setup did not finish")), h.state())

        # 3. The user un-zooms by hand during the run (Ctrl-Shift-↓): the
        # end of the run zooms nothing.
        (root / "stub-wait").touch()
        ok = _rerun_setup(h)
        check("setup zoom: a third run starts", ok, h.screen()[-600:])
        if not ok:
            return
        h.type(KEYS["C-S-Down"], 0.6)
        mid = h.state()
        check("setup zoom: Ctrl-Shift-↓ during the run un-zooms",
              bool(mid) and not mid.zoomed and mid.dash_active, mid)
        (root / "stub-wait").unlink()
        _dash_waits(h)
        h.type(b"\r", 1.0)
        _back_side_by_side(h, job, "Setup finished: single")
        time.sleep(0.5)
        end = h.state()
        check("setup zoom: un-zoomed by hand, the end of the run leaves the layout as it is",
              bool(end) and not end.zoomed and end.dash_active and end.panel_job == job
              and end.dash_cols == mid.dash_cols, (mid, end))

        # 4. The user zooms the job's pane during the run and the run ends
        # behind it: the end of the run leaves the job's zoom alone.
        (root / "stub-wait").touch()
        ok = _rerun_setup(h)
        check("setup zoom: a fourth run starts", ok, h.screen()[-600:])
        if not ok:
            return
        h.type(KEYS["C-S-Right"], 0.6)  # to the job: leaves the zoom
        h.type(KEYS["C-S-Up"], 0.6)  # full screen: the job's pane, focused
        mid = h.state()
        check("setup zoom: Ctrl-Shift-→ then ↑ during the run zooms the job's pane",
              bool(mid) and mid.zoomed and not mid.dash_active, mid)
        (root / "stub-wait").unlink()
        _dash_waits(h)
        h.tmux("send-keys", "-t", h.dash_pane, "Enter")  # Enter in the hidden dashboard
        time.sleep(1.5)
        end = h.state()
        check("setup zoom: the job's zoom is still there after the run",
              bool(end) and end.zoomed and not end.dash_active, end)
        h.type(KEYS["C-S-Left"])
        _wait(lambda: (s := h.state()) and s.dash_active and s, 3)
        h.quit()
    finally:
        h.close()
        shutil.rmtree(root, ignore_errors=True)


def scenario_dash_setup_zoomed_job():
    """The window is already zoomed on the job's pane when Setup starts.
    tmux keeps the zoom on the active pane, so a key typed into the client
    cannot do this; send-keys to the hidden dashboard can. The run must
    still show the dashboard's pane, and the job's zoom come back after."""
    root, log, extra = _setup_root()
    h = DashHost(root, extra_env=extra)
    try:
        h.type(b"\r", 0.3)
        st = _panel_open(h)
        job = st.panel_job if st else None
        h.type(KEYS["C-S-Left"])
        _wait(lambda: (s := h.state()) and s.dash_active and s, 3)
        _start_setup(h, "Setup", "Set up Sarban in")
        h.tmux("resize-pane", "-Z", "-t", st.panel_pane if st else "")
        zst = h.state()
        check("zoomed job: the window is zoomed on the job's pane",
              bool(zst) and zst.zoomed and not zst.dash_active, zst)
        h.tmux("send-keys", "-t", h.dash_pane, "Enter")  # Single repo
        _dash_waits(h)
        seen = _stub_seen(log, 1)
        check("zoomed job: the setup program runs in the pane that is shown, full width",
              bool(seen) and seen[0] and seen[3] == h.dash_pane and seen[4]
              and seen[1] == seen[2], seen)
        h.type(b"\r", 1.0)
        end = _wait(lambda: (s := h.state()) and s.zoomed and not s.dash_active
                    and s.panel_job == job and s, 6)
        check("zoomed job: after the run the job's pane is zoomed again", bool(end), h.state())
        h.type(KEYS["C-S-Left"])
        _wait(lambda: (s := h.state()) and s.dash_active and s, 3)
        check("zoomed job: the dashboard says the setup finished",
              _wait(lambda: "Setup finished: single" in h.screen(), 4), h.screen()[:400])
        h.quit()
    finally:
        h.close()
        shutil.rmtree(root, ignore_errors=True)


def scenario_dash_setup_narrow():
    """A window too narrow to split: the dashboard's pane is already the
    one zoomed when Setup starts, so the run uses it as it is and the view
    is the same after."""
    root, log, extra = _setup_root()
    h = DashHost(root, cols=100, extra_env=extra)
    try:
        h.type(b"\r", 0.3)
        st = _wait(lambda: (s := h.state()) and s.panel_pane and s.zoomed and s, 5)
        job = st.panel_job if st else None
        h.type(KEYS["C-S-Left"], 0.8)
        st = _wait(lambda: (s := h.state()) and s.dash_active and s.zoomed and s, 4)
        check("narrow setup: the dashboard is shown alone", bool(st), h.state())
        ok = _start_setup(h, "Setup", "Set up Sarban in")
        check("narrow setup: the Setup button opens the type picker", ok, h.screen()[-600:])
        h.type(b"\r", 0.3)
        _dash_waits(h)
        seen = _stub_seen(log, 1)
        check("narrow setup: the program runs in the dashboard's pane, full width",
              bool(seen) and seen[0] and seen[3] == h.dash_pane and seen[1] == seen[2] == 100, seen)
        h.type(b"\r", 1.0)
        end = _wait(lambda: (s := h.state()) and s.zoomed and s.dash_active
                    and s.panel_job == job and "Rerun setup" in h.screen()
                    and "Setup finished: single" in h.screen() and s, 6)
        check("narrow setup: after the run the dashboard is still shown alone", bool(end), h.state())
        h.quit()
    finally:
        h.close()
        shutil.rmtree(root, ignore_errors=True)


def _help_top(h):
    """First line shown by the ? help, from its "first-last/total" indicator
    (None when the help is not on screen)."""
    head = (h.screen().splitlines() or [""])[0]
    m = re.search(r"(\d+)-\d+/\d+\s*$", head)
    return int(m.group(1)) if m and "Keyboard shortcuts" in head else None


def scenario_dash_help_wheel(root):
    """The real dashboard: the wheel scrolls the ? help, which has the mouse
    off so that a drag still selects text."""
    h = DashHost(root, rows=24)
    try:
        check("help wheel: dashboard up", h.up, h.screen()[-300:])

        def opt():
            return h.tmux("display", "-p", "-t", h.dash_pane,
                          "#{" + panel.OPT_WHEEL_KEYS + "} #{mouse_any_flag}").stdout.split()

        check("help wheel: off outside the help", opt() == ["0", "1"], opt())
        h.type(b"?", 0.6)
        check("help wheel: help open at the top", _wait(lambda: _help_top(h) == 1, 4), h.screen()[:200])
        check("help wheel: mouse off, wheel keys on", opt() == ["1", "0"], opt())
        check("help wheel: footer names the wheel", "wheel scroll" in h.screen(), h.screen()[-200:])
        down, up = b"\x1b[<65;10;10M", b"\x1b[<64;10;10M"
        h.type(down, 0.3)
        check("help wheel: a notch down scrolls three lines", _wait(lambda: _help_top(h) == 4, 4),
              _help_top(h))
        h.type(down, 0.3)
        h.type(down, 0.3)
        check("help wheel: two more notches", _wait(lambda: _help_top(h) == 10, 4), _help_top(h))
        h.type(up, 0.3)
        check("help wheel: a notch up scrolls back", _wait(lambda: _help_top(h) == 7, 4), _help_top(h))
        h.type(b"q", 0.6)
        check("help wheel: q closes the help", _wait(lambda: _help_top(h) is None
                                                      and "alpha" in h.screen(), 4), h.screen()[:200])
        check("help wheel: mouse back on, wheel keys off", opt() == ["0", "1"], opt())
        prompt, rc = h.quit()
        check("help wheel: quit works", rc == 0, rc)
    finally:
        h.close()


def scenario_wheel_in_job_pane():
    h = Host()
    try:
        _, log = h.open(width=70)  # the recorder asks for the mouse
        st = h.state()
        x = st.dash_cols + 2 + 10
        h.type(f"\x1b[<64;{x};10M".encode(), 0.3)
        check("wheel: reaches a job that asked for the mouse", "\x1b[<64;" in read_log(log),
              repr(read_log(log)[-80:]))
        # A program on the normal screen without the mouse: history scrolls.
        h.tmux("respawn-pane", "-k", "-t", st.panel_pane, "sh", "-c", "seq 1 300; sleep 30")
        time.sleep(0.5)
        h.type(f"\x1b[<64;{x};10M".encode(), 0.3)
        mode = h.tmux("display", "-p", "-t", st.panel_pane, "#{pane_in_mode} #{scroll_position}").stdout.split()
        check("wheel: opens copy-mode and scrolls on the first notch",
              mode[:1] == ["1"] and int(mode[1] or 0) > 0, mode)
        h.type(b"\x1b[D", 0.3)
        mode = h.tmux("display", "-p", "-t", st.panel_pane, "#{pane_in_mode}").stdout.strip()
        check("wheel: ← returns to the live view", mode == "0", mode)
    finally:
        h.close()


def _arrows(log, letter):
    """How many of one arrow key a recorder got (normal or application mode)."""
    return len(re.findall(r"\x1b[\[O]" + letter, read_log(log)))


def scenario_wheel_keys_in_dash_pane():
    """@sb_panel_wheel_keys (set while the ? help is open): the wheel types
    arrows into a pane whose program has the mouse off, and only then."""
    h = Host()
    try:
        up, down = b"\x1b[<64;10;10M", b"\x1b[<65;10;10M"
        # A server that read an older conf (a dashboard restarted in place):
        # refresh_conf brings the bindings back and clears a stale option.
        h.tmux("unbind", "-n", "WheelDownPane")
        panel.set_wheel_keys(True, env=h.penv)
        keys = lambda: h.tmux("list-keys", "-T", "root").stdout  # noqa: E731
        check("wheel keys: refresh_conf applies the conf and clears the option",
              "WheelDownPane" not in keys() and panel.refresh_conf(env=h.penv)
              and "WheelDownPane" in keys() and h.opt(panel.OPT_WHEEL_KEYS) == "0", keys()[-300:])
        # The option on, the program has the mouse: the events pass as before.
        check("wheel keys: option is set", panel.set_wheel_keys(True, env=h.penv)
              and h.opt(panel.OPT_WHEEL_KEYS) == "1")
        h.type(up, 0.3)
        h.type(down, 0.3)
        got = read_log(h.dash_log)
        check("wheel keys: a pane with the mouse still gets wheel events",
              "\x1b[<64;" in got and "\x1b[<65;" in got and not _arrows(h.dash_log, "[AB]"),
              repr(got[-80:]))
        panel.set_wheel_keys(False, env=h.penv)
        # The dashboard pane as the ? help leaves it: alternate screen, no mouse.
        log = h.dir / "alt.log"
        h.tmux("respawn-pane", "-k", "-t", h.dash_pane, *h.rec_cmd(log), "alt")
        _wait(lambda: log_start(log), 5)
        time.sleep(0.3)
        h.type(up, 0.3)
        h.type(down, 0.3)
        check("wheel keys: off, the wheel types nothing", read_log(log) == "", repr(read_log(log)))
        panel.set_wheel_keys(True, env=h.penv)
        h.type(up, 0.3)
        check("wheel keys: on, a notch up types ↑ three times",
              (_arrows(log, "A"), _arrows(log, "B")) == (3, 0), repr(read_log(log)))
        h.type(down, 0.3)
        h.type(down, 0.3)
        check("wheel keys: on, two notches down type ↓ six times",
              (_arrows(log, "A"), _arrows(log, "B")) == (3, 6), repr(read_log(log)))
        # Another pane does not inherit it: a job without the mouse gets nothing.
        job_log = h.dir / "job-alt.log"
        st_pid = panel.open_panel(h.rec_cmd(job_log) + ["alt"], str(h.dir), "job-id", "job", 70,
                                  env=h.penv)
        _wait(lambda: log_start(job_log), 5)
        st = h.state()
        x = st.dash_cols + 2 + 10
        h.type(f"\x1b[<64;{x};10M".encode(), 0.3)
        check("wheel keys: the job pane does not get arrows",
              bool(st_pid) and read_log(job_log).replace("\x1b[I", "").replace("\x1b[O", "") == "",
              repr(read_log(job_log)))
        panel.set_wheel_keys(False, env=h.penv)
        before = read_log(log)
        h.type(b"\x1b[<64;10;10M", 0.3)
        check("wheel keys: off again, the wheel types nothing",
              read_log(log).replace("\x1b[I", "").replace("\x1b[O", "")
              == before.replace("\x1b[I", "").replace("\x1b[O", ""), repr(read_log(log)))
    finally:
        h.close()


def scenario_devin_nested():
    """A Devin session in the panel: the attach supervisor's own tmux client
    (socket SB_AGENTS_TMUX_SOCKET) nested in the host's job pane."""
    h = Host()
    dsock = h.sock + "-devin"
    data = h.dir / "devin-data"
    data.mkdir()
    cmd = ["/usr/bin/env", f"SB_AGENTS_TMUX_SOCKET={dsock}", f"SB_AGENTS_DEVIN_DATA_DIR={data}",
           "FAKE_DEVIN_BUSY=1", sys.executable, str(REPO / "scripts" / "sb-agents-attach.py"),
           "--devin-tmux", "--session-id", "fake-session", "--cwd", str(h.dir), "--",
           sys.executable, str(HERE / "fake-devin.py"), "--resume", "fake-session"]

    def dtmux(*a):
        return subprocess.run(["tmux", "-L", dsock, *a], capture_output=True, text=True)
    try:
        pid = panel.open_panel(cmd, str(h.dir), "devin-fake", "devin", 80, env=h.penv)
        up = _wait(lambda: "DEVIN banner" in h.tmux("capture-pane", "-p", "-t", pid or "").stdout, 8)
        check("devin: a Devin session runs nested in the panel", bool(pid) and bool(up),
              h.tmux("capture-pane", "-p", "-t", pid or "").stdout[-300:])
        h.type(b"\x1b[D", 0.3)  # ← mid-turn: detach, Devin keeps running
        gone = _wait(lambda: (s := h.state()) and s.panel_pane is None and s, 5)
        check("devin: ← detaches and the panel closes", bool(gone), h.state())
        check("devin: the Devin session keeps running",
              dtmux("has-session", "-t", "=devin-fake-session").returncode == 0,
              dtmux("list-sessions").stdout)
    finally:
        dtmux("kill-server")
        h.close()


def scenario_dash_suite():
    root, saved = scenario_dash_open_switch_resize_close()
    try:
        scenario_dash_restart(root, saved)
        scenario_dash_open_flag(root)
        scenario_dash_tab_key(root)
        scenario_dash_narrow(root)
        scenario_dash_help_wheel(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--recorder":
        return recorder(sys.argv[2], *sys.argv[3:4])
    faulthandler.dump_traceback_later(HARD_LIMIT_SECS, exit=True)
    binary = shutil.which("tmux")
    ver = panel.parse_tmux_version(
        subprocess.run([binary, "-V"], capture_output=True, text=True).stdout) if binary else None
    if not ver or ver < panel.MIN_TMUX:
        print("SKIP: tmux 3.2+ not installed")
        return 0
    for sc in (scenario_host_starts, scenario_open_and_state, scenario_hop_keys,
               scenario_direction_keys, scenario_zoom_resize_keys, scenario_pass_through, scenario_click_focus,
               scenario_pane_closes, scenario_session_end, scenario_wrapper_hosted,
               scenario_wrapper_crash, scenario_wrapper_off, scenario_wheel_in_job_pane,
               scenario_wheel_keys_in_dash_pane, scenario_devin_nested,
               scenario_dash_suite, scenario_dash_setup_zoom, scenario_dash_setup_zoomed_job,
               scenario_dash_setup_narrow):
        try:
            sc()
        except Exception as e:  # report and keep going
            check(f"{sc.__name__} raised", False, repr(e))
    if FAILS:
        print(f"FAILED {len(FAILS)}: " + ", ".join(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
