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

import importlib.util
import json
import os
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


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    if not cond:
        FAILS.append(label)


# ─── Recorder (pane program) ───────────────────────────────────────────────


def recorder(log_path):
    """Raw tty, ask for SGR mouse and focus reports, log every read as JSON.
    Exits on a lone 'Q'."""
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
    sys.stdout.write("\x1b[?1000h\x1b[?1006h\x1b[?1004hRECORDER UP\r\n")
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

    def __init__(self, cmd, env, rows, cols):
        import fcntl
        import pty
        import struct
        import termios

        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.proc = subprocess.Popen(cmd, stdin=slave, stdout=slave, stderr=slave, env=env,
                                     start_new_session=True)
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
        for key in ("BTab", "C-S-Left", "C-S-Right", "C-S-Up", "C-S-Down", "M-S-Left", "M-S-Right"):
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
"""

RESTORE = (b"\x1b[?1049l", b"\x1b[?1004l", b"\x1b[?2004l", b"\x1b[?1000l", b"\x1b[?1006l")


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
        check(f"{tag}: terminal restored after quit", all(p in tail for p in RESTORE), repr(tail[-120:]))
        check(f"{tag}: dashboard ran once", log.count("run ") == 1, log)


def scenario_wrapper_off():
    for label, extra in (("SB_AGENTS_PANEL=0", {"SB_AGENTS_PANEL": "0"}), ("unset", {})):
        up, running, rc, left, log, _ = _wrapper_run(extra)
        check(f"wrapper {label}: no tmux, dashboard runs as before",
              up and not running and "host=None tmux=False" in log and rc == 0, (up, running, log, rc))


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--recorder":
        return recorder(sys.argv[2])
    binary = shutil.which("tmux")
    ver = panel.parse_tmux_version(
        subprocess.run([binary, "-V"], capture_output=True, text=True).stdout) if binary else None
    if not ver or ver < panel.MIN_TMUX:
        print("SKIP: tmux 3.2+ not installed")
        return 0
    for sc in (scenario_host_starts, scenario_open_and_state, scenario_hop_keys,
               scenario_zoom_resize_keys, scenario_pass_through, scenario_click_focus,
               scenario_pane_closes, scenario_session_end, scenario_wrapper_hosted,
               scenario_wrapper_off):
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
