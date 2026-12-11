#!/usr/bin/env python3
"""Integration tests for scripts/sb-agents-attach.py against fake-claude.py.

Drives the real supervisor process (piped stdio, PTY child) through the
user-visible scenarios:

1. bounce:   LEFT at empty prompt -> agents frame suppressed, Esc sent,
             fake claude exits, supervisor exits 0, signature NEVER reaches
             the terminal.
2. editing:  typed text then LEFT -> cursor echo is flushed to the terminal
             after the quiet window; no bounce (fake stays alive).
3. detach:   Ctrl+Z -> fake exits by itself, supervisor exits 0 and the
             remaining output is forwarded.
4. passthru: transcript text that merely CONTAINS the signature string is
             forwarded untouched when no LEFT was pressed.
5. sticky:   like 1, but the fake ignores Esc (as claude 2.1.259 does) ->
             the supervisor must still end the child promptly (SIGTERM,
             not a 3 s drain timeout) and exit with the child gone. The
             fake leaves the alternate screen first, so the bounce must
             fire on that early marker, well before the frame text.
6. fallback: sticky, but the fake never leaves the alternate screen ->
             the agents-view text signature alone must still bounce.

Devin sessions (supervisor `--devin -- <argv>` against fake-devin.py):

7. devin-quit:    LEFT at an empty idle prompt -> Ctrl-L probe redraw is
                  never painted, Ctrl-D sent, fake exits, supervisor exits
                  0 and the resume hint never reaches the terminal.
8. devin-editing: typed text then LEFT -> probe redraw released, cursor
                  echo forwarded, no quit.
9. devin-history: UP recalls text, then LEFT -> no quit (the probe sees
                  the recalled text even though no key was "typed").
10. devin-busy:   mid-turn placeholder -> LEFT is forwarded, no quit.
11. devin-sticky: the fake ignores Ctrl-D -> SIGTERM fallback still ends
                  it promptly.
12. devin-exit:   Ctrl-C -> fake exits by itself, supervisor exits 0.

Devin hosted in tmux (outer `--devin-tmux`, private tmux socket, PTY
client; SKIPped when tmux is missing):

13. devin-tmux-detach: LEFT at an empty BUSY prompt detaches the client
                       (outer exits) while the tmux session and the fake
                       stay alive; re-running the outer reattaches to the
                       same fake; Ctrl-C then ends the session.
14. devin-tmux-adopt:  a session started under another name whose Devin
                       lock PID lives in its pane is renamed to
                       devin-<sid> and attached.

Devin prompt stash (Ctrl-S, inner supervisor in a private tmux server):

15. devin-tmux-stash:  Ctrl-S with a draft empties the prompt (idle
                       placeholder back) without submitting it; Ctrl-S on
                       the empty prompt restores the draft; the stash temp
                       dir is gone after the session ends.

Devin paste-again-to-expand (same tmux setup):

16. devin-tmux-paste-expand: a 12-line bracketed paste collapses into the
                       chip, pasting it again expands it in place; the same
                       with Devin's own Ctrl-V (clipboard read from a file).

Devin queued-messages placeholder:

17. devin-tmux-queued-left: LEFT at an empty prompt showing "Press Enter to
                       send queued messages now" detaches the client like
                       the busy placeholder; the fake keeps running.

Devin Claude-Code key emulation:

18. devin-tmux-keys:   backslash + Enter inserts a newline instead of
                       submitting; ? on an empty prompt opens /shortcuts.

Startup capture:

19. capture: the claude-attach scenarios leave startup captures (raw
             output, input timings, PTY-size meta) in a scratch dir; Devin
             sessions leave none.

Run directly:  python3 tests/sb-agents/integration_attach.py
Prints ALL PASS and exits 0 on success.
"""

import faulthandler
import fcntl
import os
import pty
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUPERVISOR = HERE.parent.parent / "scripts" / "sb-agents-attach.py"
FAKE = HERE / "fake-claude.py"
FAKE_DEVIN = HERE / "fake-devin.py"

SIG = "describe a task for a new session"
HINT = "← for agents"

FAILURES = []

# Startup captures from these runs go to a scratch dir, never the real
# tmp/attach-debug/ (they would rotate out genuine evidence).
CAPTURE_DIR = tempfile.mkdtemp(prefix="sb-attach-capture-")
os.environ["SB_AGENTS_ATTACH_CAPTURE_DIR"] = CAPTURE_DIR


def check(label, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"{status}: {label}" + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(label)


class Supervisor:
    """Runs the supervisor with piped stdio and non-blocking reads."""

    def __init__(self, *extra_args, env=None, devin=False):
        run_env = dict(os.environ)
        run_env.update(env or {})
        if devin:
            cmd = [sys.executable, str(SUPERVISOR), "--devin", *extra_args,
                   "--", str(FAKE_DEVIN), "--resume", "fake-session"]
        else:
            cmd = [sys.executable, str(SUPERVISOR), "test-job",
                   "--claude-bin", str(FAKE), *extra_args]
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=run_env,
        )
        os.set_blocking(self.proc.stdout.fileno(), False)
        self.out = b""

    def read_for(self, seconds):
        deadline = time.time() + seconds
        while time.time() < deadline:
            try:
                chunk = self.proc.stdout.read()
            except (OSError, TypeError, ValueError):
                chunk = None
            if chunk:
                self.out += chunk
            time.sleep(0.02)
        return self.out

    def wait_output(self, needle, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                chunk = self.proc.stdout.read()
            except (OSError, TypeError, ValueError):
                chunk = None
            if chunk:
                self.out += chunk
            if needle.encode() in self.out:
                return True
            time.sleep(0.02)
        return False

    def send(self, data: bytes):
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def wait_exit(self, timeout):
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return None

    def cleanup(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        # capture any stderr for debugging
        try:
            err = self.proc.stderr.read()
            if err:
                sys.stderr.write(err.decode("utf-8", "replace"))
        except Exception:
            pass


def scenario_bounce():
    sup = Supervisor()
    try:
        ok = sup.wait_output(HINT, 10)
        check("bounce: thread view forwarded", ok)
        sup.send(b"\x1b[D")
        rc = sup.wait_exit(8)
        check("bounce: supervisor exits after LEFT", rc is not None, f"rc={rc}")
        check("bounce: exit code 0", rc == 0, f"rc={rc}")
        sup.read_for(0.2)
        check(
            "bounce: agents-view signature never reached terminal",
            SIG.encode() not in sup.out,
        )
    finally:
        sup.cleanup()


def _fake_pid(out: bytes):
    m = re.search(rb"pid=(\d+)", out)
    return int(m.group(1)) if m else None


def _pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _sticky_bounce(label, env, max_elapsed):
    # Real claude (2.1.259) does not quit its agents view on Esc; only a
    # signal ends `claude attach`. The supervisor must not sit in the old
    # 3 s drain timeout before signalling.
    sup = Supervisor(env=env)
    try:
        ok = sup.wait_output(HINT, 10)
        check(f"{label}: thread view forwarded", ok)
        fake_pid = _fake_pid(sup.out)
        check(f"{label}: fake pid parsed from banner", fake_pid is not None)
        t0 = time.time()
        sup.send(b"\x1b[D")
        rc = sup.wait_exit(8)
        elapsed = time.time() - t0
        check(f"{label}: supervisor exits after LEFT", rc is not None, f"rc={rc}")
        check(f"{label}: exit code 0", rc == 0, f"rc={rc}")
        check(
            f"{label}: return within {max_elapsed}s",
            elapsed < max_elapsed, f"took {elapsed:.2f}s",
        )
        sup.read_for(0.2)
        check(
            f"{label}: agents-view signature never reached terminal",
            SIG.encode() not in sup.out,
        )
        check(
            f"{label}: alt-screen switch never reached terminal",
            b"\x1b[?1049l" not in sup.out,
        )
        if fake_pid is not None:
            time.sleep(0.1)
            check(f"{label}: fake claude process is gone",
                  not _pid_alive(fake_pid), f"pid {fake_pid} alive")
    finally:
        sup.cleanup()


def scenario_sticky():
    # The fake leaves the alt screen at once and paints the frame 0.4 s
    # later; bouncing on the early marker must beat that comfortably.
    _sticky_bounce("sticky", {"FAKE_CLAUDE_STICKY_AGENTS_VIEW": "1"}, 0.35)


def scenario_fallback():
    _sticky_bounce("fallback", {"FAKE_CLAUDE_STICKY_AGENTS_VIEW": "1",
                                "FAKE_CLAUDE_NO_ALT_SCREEN": "1"}, 2.0)


def scenario_editing():
    sup = Supervisor()
    try:
        ok = sup.wait_output(HINT, 10)
        check("editing: thread view forwarded", ok)
        sup.send(b"hi")
        ok = sup.wait_output("hi", 3)
        check("editing: typed text echoed", ok)
        sup.send(b"\x1b[D")  # cursor move, prompt has text
        ok = sup.wait_output("\x1b[1D", 3)
        check("editing: cursor echo flushed after quiet window", ok)
        alive = sup.proc.poll() is None
        check("editing: no bounce (supervisor still running)", alive)
        sup.send(b"\x1a")  # Ctrl+Z -> fake exits
        rc = sup.wait_exit(5)
        check("editing: clean exit after detach", rc == 0, f"rc={rc}")
    finally:
        sup.cleanup()


def scenario_detach():
    sup = Supervisor()
    try:
        sup.wait_output(HINT, 10)
        sup.send(b"\x1a")
        rc = sup.wait_exit(5)
        check("detach: supervisor exits 0 when child exits", rc == 0, f"rc={rc}")
    finally:
        sup.cleanup()


def scenario_passthru():
    sup = Supervisor()
    try:
        sup.wait_output(HINT, 10)
        # Type the signature text as prompt input — it echoes back and must
        # be forwarded (no LEFT pressed, no bounce).
        sup.send(SIG.encode())
        ok = sup.wait_output(SIG, 3)
        check("passthru: signature text in transcript forwarded", ok)
        alive = sup.proc.poll() is None
        check("passthru: no bounce for signature without LEFT", alive)
        sup.send(b"\x1a")
        rc = sup.wait_exit(5)
        check("passthru: clean exit", rc == 0, f"rc={rc}")
    finally:
        sup.cleanup()


# ── Devin scenarios ────────────────────────────────────────────────────────

DEVIN_IDLE = "Ask Devin to build features"
DEVIN_REDRAW = "REDRAW"
DEVIN_EXIT_HINT = "resumes this session"


def scenario_devin_quit():
    sup = Supervisor(devin=True)
    try:
        ok = sup.wait_output(DEVIN_IDLE, 10)
        check("devin-quit: banner forwarded", ok)
        fake_pid = _fake_pid(sup.out)
        check("devin-quit: fake pid parsed from banner", fake_pid is not None)
        t0 = time.time()
        sup.send(b"\x1b[D")
        rc = sup.wait_exit(8)
        elapsed = time.time() - t0
        check("devin-quit: supervisor exits after LEFT", rc is not None, f"rc={rc}")
        check("devin-quit: exit code 0", rc == 0, f"rc={rc}")
        check("devin-quit: return within 1s", elapsed < 1.0, f"took {elapsed:.2f}s")
        sup.read_for(0.2)
        check("devin-quit: probe redraw never reached terminal",
              DEVIN_REDRAW.encode() not in sup.out)
        check("devin-quit: resume hint never reached terminal",
              DEVIN_EXIT_HINT.encode() not in sup.out)
        if fake_pid is not None:
            time.sleep(0.1)
            check("devin-quit: fake devin process is gone",
                  not _pid_alive(fake_pid), f"pid {fake_pid} alive")
    finally:
        sup.cleanup()


def _devin_no_quit(label, prime, expect_echo, env=None):
    sup = Supervisor(env=env, devin=True)
    try:
        ok = sup.wait_output("DEVIN banner", 10)
        check(f"{label}: banner forwarded", ok)
        if prime:
            sup.send(prime)
            ok = sup.wait_output(expect_echo, 3)
            check(f"{label}: prompt text echoed", ok)
        sup.send(b"\x1b[D")
        ok = sup.wait_output(DEVIN_REDRAW, 3)
        check(f"{label}: probe redraw released to terminal", ok)
        sup.read_for(0.3)
        alive = sup.proc.poll() is None
        check(f"{label}: no quit (supervisor still running)", alive)
        if prime:
            check(f"{label}: LEFT forwarded as cursor move",
                  b"\x1b[1D" in sup.out)
        else:
            check(f"{label}: LEFT forwarded to the child",
                  b"\x1b[?2026h\x1b[?2026l" in sup.out)
        sup.send(b"\x03")
        rc = sup.wait_exit(5)
        check(f"{label}: clean exit by hand", rc == 0, f"rc={rc}")
    finally:
        sup.cleanup()


def scenario_devin_editing():
    _devin_no_quit("devin-editing", b"hi", "hi")


def scenario_devin_history():
    _devin_no_quit("devin-history", b"\x1b[A", "continue")


def scenario_devin_busy():
    _devin_no_quit("devin-busy", b"", "", env={"FAKE_DEVIN_BUSY": "1"})


def scenario_devin_sticky():
    sup = Supervisor(env={"FAKE_DEVIN_IGNORE_CTRL_D": "1"}, devin=True)
    try:
        ok = sup.wait_output(DEVIN_IDLE, 10)
        check("devin-sticky: banner forwarded", ok)
        fake_pid = _fake_pid(sup.out)
        t0 = time.time()
        sup.send(b"\x1b[D")
        rc = sup.wait_exit(10)
        elapsed = time.time() - t0
        check("devin-sticky: supervisor exits after LEFT", rc is not None, f"rc={rc}")
        check("devin-sticky: exit code 0", rc == 0, f"rc={rc}")
        check("devin-sticky: SIGTERM fallback within 5s", elapsed < 5.0,
              f"took {elapsed:.2f}s")
        if fake_pid is not None:
            time.sleep(0.1)
            check("devin-sticky: fake devin process is gone",
                  not _pid_alive(fake_pid), f"pid {fake_pid} alive")
    finally:
        sup.cleanup()


def scenario_devin_exit():
    sup = Supervisor(devin=True)
    try:
        sup.wait_output(DEVIN_IDLE, 10)
        sup.send(b"\x03")
        rc = sup.wait_exit(5)
        check("devin-exit: supervisor exits 0 when child exits", rc == 0, f"rc={rc}")
    finally:
        sup.cleanup()


class PtyClient:
    """Runs a command with a real PTY as its terminal (tmux attach needs
    one) and non-blocking reads of what it paints."""

    def __init__(self, cmd, env):
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        self.proc = subprocess.Popen(
            cmd, stdin=slave, stdout=slave, stderr=slave, env=env,
            start_new_session=True,
        )
        os.close(slave)
        os.set_blocking(self.master, False)
        self.out = b""

    def _drain(self):
        try:
            chunk = os.read(self.master, 65536)
        except (BlockingIOError, OSError):
            chunk = b""
        self.out += chunk

    def wait_output(self, needle, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self._drain()
            if needle.encode() in self.out:
                return True
            time.sleep(0.03)
        return False

    def send(self, data: bytes):
        os.write(self.master, data)

    def wait_exit(self, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self._drain()
            rc = self.proc.poll()
            if rc is not None:
                return rc
            time.sleep(0.03)
        return None

    def cleanup(self, timeout=10):
        """Kill the client if it still runs and wait for it, reading its
        terminal meanwhile and never for longer than `timeout`.

        A bare kill() + wait() can hang for good on macOS: a killed session
        leader stays in exit (`ps` state E) until the output it wrote to its
        terminal is read, when another process still has the terminal open
        (SizedPty keeps the slave). Nothing reads while wait() blocks, so
        neither side ever moves. Closing the master lets it go as well."""
        if self.proc.poll() is None:
            self.proc.kill()
            self.wait_exit(timeout)
        os.close(self.master)
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


class TmuxEnv:
    """Private tmux socket + Devin data dir; kills the server on exit."""

    def __init__(self, busy=True):
        self.sock = f"sb-agents-test-{os.getpid()}"
        self.data_dir = tempfile.mkdtemp(prefix="sb-agents-devin-")
        self.cwd = tempfile.mkdtemp(prefix="sb-agents-cwd-")
        self.env = dict(os.environ)
        self.env.update({
            "SB_AGENTS_TMUX_SOCKET": self.sock,
            "SB_AGENTS_DEVIN_DATA_DIR": self.data_dir,
            "TERM": "xterm-256color",
        })
        self.env.pop("TMUX", None)
        if busy:
            self.env["FAKE_DEVIN_BUSY"] = "1"

    def tmux(self, *args):
        return subprocess.run(["tmux", "-L", self.sock, *args],
                              capture_output=True, text=True, env=self.env)

    def has(self, name):
        return self.tmux("has-session", "-t", "=" + name).returncode == 0

    def sessions(self):
        return self.tmux("list-sessions", "-F", "#{session_name}").stdout.split()

    def fake_cmd(self, sid):
        return [sys.executable, str(FAKE_DEVIN), "--resume", sid]

    def outer(self, sid):
        return PtyClient(
            [sys.executable, str(SUPERVISOR), "--devin-tmux",
             "--session-id", sid, "--cwd", self.cwd, "--",
             *self.fake_cmd(sid)],
            self.env,
        )

    def close(self):
        self.tmux("kill-server")
        shutil.rmtree(self.data_dir, ignore_errors=True)
        shutil.rmtree(self.cwd, ignore_errors=True)


def _wait_for(pred, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.05)
    return False


def scenario_devin_tmux_detach():
    if not shutil.which("tmux"):
        print("SKIP: tmux not installed")
        return
    tenv = TmuxEnv(busy=True)
    name = "devin-fake-session"
    first = second = None
    try:
        first = tenv.outer("fake-session")
        check("devin-tmux-detach: fake devin banner via tmux",
              first.wait_output("DEVIN banner", 10))
        fake_pid = _fake_pid(first.out)
        check("devin-tmux-detach: session created under canonical name",
              tenv.has(name), str(tenv.sessions()))
        t0 = time.time()
        first.send(b"\x1b[D")
        rc = first.wait_exit(3)
        check("devin-tmux-detach: outer exits (client detached) within 3s",
              rc is not None, f"rc={rc} after {time.time() - t0:.2f}s")
        check("devin-tmux-detach: tmux session survives", tenv.has(name))
        check("devin-tmux-detach: fake devin still alive",
              fake_pid is not None and _pid_alive(fake_pid), f"pid={fake_pid}")

        second = tenv.outer("fake-session")
        check("devin-tmux-detach: re-open reattaches to the live fake",
              second.wait_output("DEVIN banner", 10))
        check("devin-tmux-detach: no second session created",
              tenv.sessions() == [name], str(tenv.sessions()))
        second.send(b"\x1b[D")
        check("devin-tmux-detach: second detach works (gate still usable)",
              second.wait_exit(3) is not None)
        check("devin-tmux-detach: fake devin still alive after 2nd detach",
              fake_pid is not None and _pid_alive(fake_pid))

        third = tenv.outer("fake-session")
        try:
            third.wait_output("DEVIN banner", 10)
            third.send(b"\x03")
            check("devin-tmux-detach: Ctrl-C ends the outer",
                  third.wait_exit(5) is not None)
        finally:
            third.cleanup()
        check("devin-tmux-detach: session gone after fake exits",
              _wait_for(lambda: not tenv.has(name), 3))
        if fake_pid is not None:
            check("devin-tmux-detach: fake devin process is gone",
                  _wait_for(lambda: not _pid_alive(fake_pid), 2))
    finally:
        for c in (first, second):
            if c:
                c.cleanup()
        tenv.close()


def scenario_devin_tmux_queued_left():
    if not shutil.which("tmux"):
        print("SKIP: tmux not installed")
        return
    tenv = TmuxEnv(busy=False)
    tenv.env["FAKE_DEVIN_QUEUED"] = "1"
    name = "devin-fake-session"
    first = second = None
    try:
        first = tenv.outer("fake-session")
        check("devin-tmux-queued-left: fake devin banner via tmux",
              first.wait_output("DEVIN banner", 10))
        fake_pid = _fake_pid(first.out)
        first.send(b"\x1b[D")
        check("devin-tmux-queued-left: outer exits (client detached) within 3s",
              first.wait_exit(3) is not None)
        check("devin-tmux-queued-left: tmux session survives", tenv.has(name))
        check("devin-tmux-queued-left: fake devin still alive",
              fake_pid is not None and _pid_alive(fake_pid), f"pid={fake_pid}")
        second = tenv.outer("fake-session")
        second.wait_output("DEVIN banner", 10)
        second.send(b"\x03")
        check("devin-tmux-queued-left: Ctrl-C ends the session",
              _wait_for(lambda: not tenv.has(name), 5))
    finally:
        for c in (first, second):
            if c:
                c.cleanup()
        tenv.close()


def scenario_devin_tmux_keys():
    if not shutil.which("tmux"):
        print("SKIP: tmux not installed")
        return
    tenv = TmuxEnv(busy=False)
    tenv.env["FAKE_DEVIN_PROMPT_LINE"] = "1"
    name = "devin-fake-session"
    target = "=" + name + ":"

    def pane():
        return tenv.tmux("capture-pane", "-p", "-J", "-t", target).stdout

    def last_prompt():
        lines = [ln for ln in pane().splitlines() if ln.startswith("\u276d")]
        return lines[-1] if lines else ""

    try:
        import shlex
        inner = [sys.executable, str(SUPERVISOR), "--devin", "--tmux-detach",
                 "--cwd", tenv.cwd, "--", *tenv.fake_cmd("fake-session")]
        created = tenv.tmux("new-session", "-d", "-s", name, "-x", "100",
                            "-y", "30",
                            *sum((["-e", f"{k}={v}"] for k, v in tenv.env.items()), []),
                            shlex.join(inner))
        check("devin-tmux-keys: session created",
              created.returncode == 0, created.stderr)
        check("devin-tmux-keys: idle placeholder painted",
              _wait_for(lambda: "Ask Devin" in last_prompt(), 10), last_prompt())
        tenv.tmux("send-keys", "-t", target, "-l", "abc\\")
        _wait_for(lambda: last_prompt().endswith("abc\\"), 5)
        tenv.tmux("send-keys", "-t", target, "Enter")
        check("devin-tmux-keys: backslash+Enter inserts a newline",
              _wait_for(lambda: last_prompt() == "\u276d abc | ", 5), last_prompt())
        check("devin-tmux-keys: nothing was submitted", "SUBMITTED" not in pane())
        for key in ("C-u", "BSpace", "C-u"):
            tenv.tmux("send-keys", "-t", target, key)
        check("devin-tmux-keys: prompt cleared",
              _wait_for(lambda: "Ask Devin" in last_prompt(), 5), last_prompt())
        tenv.tmux("send-keys", "-t", target, "-l", "?")
        check("devin-tmux-keys: ? opens the shortcuts picker",
              _wait_for(lambda: "Keyboard shortcuts" in pane(), 5), pane())
        tenv.tmux("send-keys", "-t", target, "Escape")
        check("devin-tmux-keys: Esc brings the placeholder back",
              _wait_for(lambda: "Ask Devin" in last_prompt(), 5), last_prompt())
        check("devin-tmux-keys: no literal ? typed", "?" not in last_prompt())
    finally:
        tenv.close()


def scenario_devin_tmux_adopt():
    if not shutil.which("tmux"):
        print("SKIP: tmux not installed")
        return
    tenv = TmuxEnv(busy=False)
    sid = "fake-session"
    client = None
    try:
        inner = [sys.executable, str(SUPERVISOR), "--devin", "--tmux-detach",
                 "--cwd", tenv.cwd, "--", *tenv.fake_cmd(sid)]
        import shlex
        created = tenv.tmux("new-session", "-d", "-s", "devin-new-1-1",
                            "-x", "100", "-y", "30",
                            *sum((["-e", f"{k}={v}"] for k, v in tenv.env.items()), []),
                            shlex.join(inner))
        check("devin-tmux-adopt: seed session created",
              created.returncode == 0, created.stderr)
        pane = ""
        fake_pid = None
        def banner():
            nonlocal pane, fake_pid
            pane = tenv.tmux("capture-pane", "-p", "-t", "=devin-new-1-1:").stdout
            m = re.search(r"pid=(\d+)", pane)
            fake_pid = int(m.group(1)) if m else None
            return fake_pid is not None
        check("devin-tmux-adopt: fake banner in seed pane", _wait_for(banner, 10))
        if fake_pid is None:
            return
        Path(tenv.data_dir, "session_locks").mkdir()
        Path(tenv.data_dir, "session_locks", f"{sid}.lock").write_text(str(fake_pid))

        client = tenv.outer(sid)
        check("devin-tmux-adopt: outer attaches to the live fake",
              client.wait_output("DEVIN banner", 10))
        check("devin-tmux-adopt: seed session renamed to canonical name",
              tenv.sessions() == ["devin-" + sid], str(tenv.sessions()))
        check("devin-tmux-adopt: same fake still running", _pid_alive(fake_pid))
        client.send(b"\x03")
        check("devin-tmux-adopt: Ctrl-C ends the outer",
              client.wait_exit(5) is not None)
    finally:
        if client:
            client.cleanup()
        tenv.close()


def scenario_devin_tmux_stash():
    if not shutil.which("tmux"):
        print("SKIP: tmux not installed")
        return
    tenv = TmuxEnv(busy=False)
    tenv.env["FAKE_DEVIN_PROMPT_LINE"] = "1"
    tenv.env["FAKE_DEVIN_PASTE_MIN_GAP_MS"] = "5"
    stash_root = tempfile.mkdtemp(prefix="sb-agents-stash-root-")
    tenv.env["SB_AGENTS_STASH_ROOT"] = stash_root
    sid = "fake-session"
    name = "devin-" + sid
    client = None
    draft_lines = [f"a{n}" for n in range(1, 13)]
    expanded = "\u276d " + " | ".join(draft_lines)

    def prompt_line():
        pane = tenv.tmux("capture-pane", "-p", "-t", "=" + name + ":").stdout
        lines = [ln for ln in pane.splitlines() if ln.startswith("\u276d")]
        return lines[-1] if lines else ""

    try:
        inner = [sys.executable, str(SUPERVISOR), "--devin", "--tmux-detach",
                 "--cwd", tenv.cwd, "--", *tenv.fake_cmd(sid)]
        import shlex
        created = tenv.tmux("new-session", "-d", "-s", name, "-x", "100",
                            "-y", "30",
                            *sum((["-e", f"{k}={v}"] for k, v in tenv.env.items()), []),
                            shlex.join(inner))
        check("devin-tmux-stash: session created",
              created.returncode == 0, created.stderr)
        check("devin-tmux-stash: idle placeholder painted",
              _wait_for(lambda: "Ask Devin" in prompt_line(), 10), prompt_line())
        client = tenv.outer(sid)
        client.wait_output("DEVIN banner", 10)
        client.send("\n".join(draft_lines).encode())
        check("devin-tmux-stash: draft typed",
              _wait_for(lambda: prompt_line() == expanded, 5), prompt_line())
        client.send(b"\x13")
        check("devin-tmux-stash: Ctrl-S empties the prompt",
              _wait_for(lambda: "Ask Devin" in prompt_line(), 8), prompt_line())
        client.send(b"\x13")
        check("devin-tmux-stash: second Ctrl-S restores the draft",
              _wait_for(lambda: prompt_line() == expanded, 8), prompt_line())
        check("devin-tmux-stash: restored text is verbatim (no scramble, no chip)",
              "<SCRAMBLED>" not in prompt_line() and "[Pasted" not in prompt_line())
        pane = tenv.tmux("capture-pane", "-p", "-t", "=" + name + ":").stdout
        check("devin-tmux-stash: draft never submitted",
              "SUBMITTED" not in pane and "SUBMITTED" not in client.out.decode("utf-8", "replace"))
        client.send(b"\x03")
        client.wait_exit(5)
        check("devin-tmux-stash: session ends",
              _wait_for(lambda: not tenv.has(name), 5))
        check("devin-tmux-stash: stash temp dir removed",
              _wait_for(lambda: not os.listdir(stash_root), 3),
              str(os.listdir(stash_root)))
    finally:
        shutil.rmtree(stash_root, ignore_errors=True)
        if client:
            client.cleanup()
        tenv.close()


def scenario_devin_tmux_paste_expand():
    if not shutil.which("tmux"):
        print("SKIP: tmux not installed")
        return
    tenv = TmuxEnv(busy=False)
    clip = os.path.join(tenv.cwd, "clipboard.txt")
    block = "\n".join(f"a{n}" for n in range(1, 13)) + "\n"
    Path(clip).write_text(block)
    tenv.env.update({
        "FAKE_DEVIN_PROMPT_LINE": "1",
        "FAKE_DEVIN_PASTE_MIN_GAP_MS": "5",
        "FAKE_DEVIN_CLIPBOARD_FILE": clip,
        "SB_AGENTS_CLIPBOARD_CMD": f"cat {clip}",
    })
    sid = "fake-session"
    name = "devin-" + sid
    expanded = " | ".join(f"a{n}" for n in range(1, 13))

    def pane():
        return tenv.tmux("capture-pane", "-p", "-J", "-t", "=" + name + ":").stdout

    def last_prompt():
        lines = [ln for ln in pane().splitlines() if ln.startswith("\u276d")]
        return lines[-1] if lines else ""

    def paste():
        tenv.tmux("load-buffer", clip)
        tenv.tmux("paste-buffer", "-p", "-t", "=" + name + ":")

    try:
        import shlex
        inner = [sys.executable, str(SUPERVISOR), "--devin", "--tmux-detach",
                 "--cwd", tenv.cwd, "--", *tenv.fake_cmd(sid)]
        created = tenv.tmux("new-session", "-d", "-s", name, "-x", "100",
                            "-y", "30",
                            *sum((["-e", f"{k}={v}"] for k, v in tenv.env.items()), []),
                            shlex.join(inner))
        check("devin-tmux-paste-expand: session created",
              created.returncode == 0, created.stderr)
        check("devin-tmux-paste-expand: idle placeholder painted",
              _wait_for(lambda: "Ask Devin" in last_prompt(), 10), last_prompt())
        for label, trigger in (("bracketed", paste),
                               ("ctrl-v", lambda: tenv.tmux("send-keys", "-t", "=" + name + ":", "C-v"))):
            trigger()
            check(f"devin-tmux-paste-expand: {label} paste collapses to a chip",
                  _wait_for(lambda: "[Pasted text #" in last_prompt(), 5), last_prompt())
            trigger()
            check(f"devin-tmux-paste-expand: {label} repeat expands the chip",
                  _wait_for(lambda: expanded in last_prompt()
                            and "[Pasted text" not in last_prompt(), 5),
                  last_prompt())
            check(f"devin-tmux-paste-expand: {label} expansion is verbatim",
                  "<SCRAMBLED>" not in last_prompt(), last_prompt())
            tenv.tmux("send-keys", "-t", "=" + name + ":", "C-u")
            tenv.tmux("send-keys", "-t", "=" + name + ":", "BSpace")
            _wait_for(lambda: "Ask Devin" in last_prompt(), 5)
    finally:
        tenv.close()


# A run still going after this long has hung: print where every thread is and
# exit 1, so nothing that waits on the run (a job's background task, a queue
# behind that job) waits for good. Vitest's own limit is shorter.
HARD_LIMIT_SECS = 600


def main():
    faulthandler.dump_traceback_later(HARD_LIMIT_SECS, exit=True)
    for fn in (scenario_bounce, scenario_sticky, scenario_fallback,
               scenario_editing, scenario_detach, scenario_passthru,
               scenario_devin_quit, scenario_devin_editing,
               scenario_devin_history, scenario_devin_busy,
               scenario_devin_sticky, scenario_devin_exit,
               scenario_devin_tmux_detach, scenario_devin_tmux_adopt,
               scenario_devin_tmux_stash,
               scenario_devin_tmux_paste_expand,
               scenario_devin_tmux_queued_left,
               scenario_devin_tmux_keys):
        print(f"--- {fn.__name__} ---")
        fn()
    # 19. capture: every claude-attach scenario above left a startup
    #     capture (raw output, input timings, PTY-size meta) in the scratch dir.
    captures = [n for n in os.listdir(CAPTURE_DIR) if n.endswith(".json")]
    check("capture: claude attach sessions wrote startup captures",
          len(captures) >= 1, f"files={os.listdir(CAPTURE_DIR)}")
    check("capture: Devin sessions are not captured",
          not any(n.startswith("devin") for n in captures), str(captures))
    shutil.rmtree(CAPTURE_DIR, ignore_errors=True)

    if FAILURES:
        print(f"\n{len(FAILURES)} FAILURE(S): {FAILURES}")
        return 1
    print("\nALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
