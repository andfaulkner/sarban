#!/usr/bin/env python3
"""
cb-agents-attach — PTY supervisor that opens a background job with
`claude attach <id>` and guarantees that LEAVING the job returns to the
cb-agents dashboard instead of Claude Code's built-in agents view.

Why this exists: `claude attach` (and the thread view inside `claude
agents`) intercepts the left arrow at an empty prompt and navigates to
Claude's own agents list in-process. There is no flag or setting to
disable that. The dashboard hands off to this supervisor, which:

1. runs `claude attach <job>` on a PTY and forwards bytes transparently;
2. when the user presses ← it briefly HOLDS claude's output and scans it
   for proof that claude is switching to the agents view: the raw
   "leave alternate screen" sequence claude emits ~3 ms after the ← as it
   tears the thread view down, or (fallback) the agents-view frame text
   (ANSI-stripped) that lands ~650 ms later;
3. if the agents view appears, the held frame is DROPPED (never painted)
   and `claude attach` is ended: Esc is sent (older claude quits its
   agents view on Esc) and SIGTERM straight after it, because current
   claude (2.1.259) ignores Esc there and only exits on a signal, taking
   about 0.8 s to do so. SIGKILL is the fallback. The supervisor then
   exits and the cb-agents wrapper loop relaunches the dashboard. The
   user experiences ← as "back to the dashboard";
4. if the ← was just cursor movement (text in the prompt), the held bytes
   are flushed after a short quiet window and nothing is lost;
5. any other way the user exits claude (Ctrl+Z detach, Ctrl+D, /exit)
   simply ends the child, and the wrapper relaunches the dashboard too.

Standalone usage:  cb-agents-attach.py <job-id> [--cwd DIR] [--claude-bin BIN]
"""

import argparse
import fcntl
import os
import pty
import re
import select
import signal
import struct
import sys
import termios
import time
import tty

# ── Output stream analysis ─────────────────────────────────────────────────

ANSI_RE = re.compile(
    rb"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"   # OSC ... BEL/ST
    rb"|\x1b\[[0-9;:?]*[ -/]*[@-~]"          # CSI sequences
    rb"|\x1b[PX^_][^\x1b]*\x1b\\"            # DCS/SOS/PM/APC ... ST
    rb"|\x1b[@-Z\\-_]"                       # other C1 escapes
)


def strip_ansi(data: bytes) -> bytes:
    """Remove ANSI/VT escape sequences so signatures match as plain text."""
    return ANSI_RE.sub(b"", data)


# Left-arrow byte sequences (normal and application cursor-keys mode).
LEFT_SEQS = (b"\x1b[D", b"\x1bOD")

# Plain-text markers that only the built-in agents view paints. Claude
# renders these as whole strings, so substring matching on the
# ANSI-stripped stream is reliable (verified against v2.1.198).
AGENTS_VIEW_SIGNATURES = (
    b"describe a task for a new session",
    "enter to return ·".encode("utf-8"),
)


# Raw (un-stripped) markers claude emits the instant it starts switching
# views: it leaves the alternate screen to tear the thread view down, ~3 ms
# after the ← and ~650 ms before the agents-view text is painted. Cursor
# movement and terminal resizes never leave the alternate screen (measured
# on 2.1.259), and these are only matched while a ← has armed the gate.
VIEW_SWITCH_MARKERS = (b"\x1b[?1049l",)


class AttachGate:
    """
    Decides what to do with claude's output after a left-arrow keypress.

    A ← press ARMS the gate for `scan_s` seconds. While armed, everything
    claude emits is appended to a scan buffer; if a view-switch marker
    (raw bytes) or the agents-view frame signature (ANSI-stripped) appears
    anywhere in that window, the gate emits ("bounce",) — correctness does
    not depend on buffering.

    Cosmetics are layered on top: while armed, output is also HELD so the
    agents-view frame is normally never painted. Held bytes are released
    without disarming when they are clearly not the frame:
    - a tiny, quiet buffer (cursor-move echo) is flushed after
      `quiet_flush_s` of silence;
    - a large buffer with no signature is flushed after `hold_cap_s`
      (streaming text — the scan still bounces late frames, with a brief
      flash as the only cost).

    All timing is injected via `now` arguments so the logic is unit-testable
    without a terminal.

    - `holding` is True from the arming ← until bounce or window expiry —
      trickle flushes do NOT clear it.
    """

    def __init__(
        self,
        scan_s=3.0,
        hold_cap_s=0.5,
        quiet_flush_s=0.03,
        quiet_max_bytes=4096,
        max_scan_bytes=524_288,
        max_held_bytes=1_048_576,
        signatures=AGENTS_VIEW_SIGNATURES,
        raw_signatures=VIEW_SWITCH_MARKERS,
    ):
        self.scan_s = scan_s
        self.hold_cap_s = hold_cap_s
        self.quiet_flush_s = quiet_flush_s
        self.quiet_max_bytes = quiet_max_bytes
        self.max_scan_bytes = max_scan_bytes
        self.max_held_bytes = max_held_bytes
        self.signatures = tuple(signatures)
        self.raw_signatures = tuple(raw_signatures)

        self.holding = False
        self.held = b""
        self.scan_buf = b""
        self.arm_time = 0.0
        self.armed_until = 0.0
        self.last_output = 0.0
        self.bounced = False

    def on_input(self, data: bytes, now: float) -> None:
        """Track user keystrokes; a left arrow arms (or extends) the scan."""
        if any(seq in data for seq in LEFT_SEQS):
            if not self.holding:
                self.holding = True
                self.held = b""
                self.scan_buf = b""
            # A repeat press extends the window instead of restarting state.
            self.arm_time = now
            self.armed_until = now + self.scan_s

    def on_output(self, data: bytes, now: float):
        """Feed a chunk of claude's output; returns a list of actions."""
        if not self.holding:
            return [("write", data)]
        if now >= self.armed_until:
            return self._disarm(extra=data)
        self.scan_buf = (self.scan_buf + data)[-self.max_scan_bytes:]
        self.held += data
        self.last_output = now
        if any(sig in self.scan_buf for sig in self.raw_signatures):
            return self._bounce()
        if any(sig in strip_ansi(self.scan_buf) for sig in self.signatures):
            return self._bounce()
        if len(self.held) > self.max_held_bytes:
            return self._release_held()
        return []

    def on_tick(self, now: float):
        """Periodic timeout check; returns flush actions as needed."""
        if not self.holding:
            return []
        if now >= self.armed_until:
            return self._disarm()
        if self.held:
            if now - self.arm_time > self.hold_cap_s:
                return self._release_held()
            quiet_ref = max(self.last_output, self.arm_time)
            if (
                now - quiet_ref > self.quiet_flush_s
                and len(self.held) <= self.quiet_max_bytes
            ):
                return self._release_held()
        return []

    def _bounce(self):
        self.holding = False
        self.held = b""
        self.scan_buf = b""
        self.bounced = True
        return [("bounce",)]

    def _release_held(self):
        """Flush held bytes to the terminal but stay armed (scan continues)."""
        held, self.held = self.held, b""
        return [("write", held)] if held else []

    def _disarm(self, extra=b""):
        self.holding = False
        out = self.held + extra
        self.held = b""
        self.scan_buf = b""
        return [("write", out)] if out else []


# ── Terminal plumbing ──────────────────────────────────────────────────────

# Conservative cleanup in case suppressed frames contained mode changes:
# reset SGR, show cursor, disable bracketed paste and mouse reporting.
TERMINAL_RESET = b"\x1b[0m\x1b[?25h\x1b[?2004l\x1b[?1000l\x1b[?1002l\x1b[?1003l\x1b[?1006l"


def _copy_winsize(from_fd, to_fd):
    try:
        ws = fcntl.ioctl(from_fd, termios.TIOCGWINSZ, b"\0" * 8)
        fcntl.ioctl(to_fd, termios.TIOCSWINSZ, ws)
    except OSError:
        pass


def _set_default_winsize(fd, rows=50, cols=220):
    try:
        fcntl.ioctl(
            fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0)
        )
    except OSError:
        pass


def _drain_and_wait(pid, master_fd, timeout_s):
    """Wait up to `timeout_s` for the child to exit, draining (discarding)
    its output so it never blocks on a full PTY. Once the PTY closes the
    child is on its way out, so keep waiting for the exit rather than
    giving up early. Returns the wait status, or None on timeout."""
    deadline = time.time() + timeout_s
    pty_open = True
    while time.time() < deadline:
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            return status
        if not pty_open:
            time.sleep(0.02)
            continue
        try:
            r, _, _ = select.select([master_fd], [], [], 0.05)
            if master_fd in r and not os.read(master_fd, 65536):
                pty_open = False
        except OSError:
            pty_open = False
    done, status = os.waitpid(pid, os.WNOHANG)
    if done:
        return status
    return None


# How long a bounced `claude attach` gets to exit on SIGTERM before SIGKILL.
# Measured: claude 2.1.259 exits ~0.8 s after SIGTERM (and never on Esc).
BOUNCE_TERM_GRACE_S = 1.5


def _terminate(pid, master_fd, term_wait_s=1.0, kill_wait_s=2.0, dbg=None):
    """SIGTERM the child, then SIGKILL if it is still alive after
    `term_wait_s`; drain its output throughout so it can never block on a
    full PTY while shutting down. Returns the wait status (None only if
    the child could not be reaped)."""
    dbg = dbg or (lambda msg: None)
    for sig, wait_s in ((signal.SIGTERM, term_wait_s),
                        (signal.SIGKILL, kill_wait_s)):
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            break
        dbg(f"SENT {sig.name}")
        status = _drain_and_wait(pid, master_fd, wait_s)
        if status is not None:
            dbg(f"CHILD EXIT status={status}")
            return status
    try:
        _, status = os.waitpid(pid, os.WNOHANG)
        return status
    except ChildProcessError:
        return None


def supervise(job_id, claude_bin="claude", cwd="", gate=None, debug_log=""):
    """Run `claude attach <job_id>` under the bounce-detecting supervisor.

    Returns the reason the session ended: "bounce" (left-arrow back to
    dashboard) or "child-exit" (user quit claude some other way).
    """
    gate = gate or AttachGate()

    if debug_log:
        _dbg_f = open(debug_log, "a", buffering=1)
        _t0 = time.time()

        def dbg(msg):
            _dbg_f.write(f"{time.time() - _t0:8.3f} {msg}\n")
    else:
        def dbg(msg):
            pass
    stdin_fd = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()
    stdin_tty = os.isatty(stdin_fd)

    pid, master = pty.fork()
    if pid == 0:  # child
        if cwd and os.path.isdir(cwd):
            os.chdir(cwd)
        os.environ.setdefault("TERM", "xterm-256color")
        try:
            os.execvp(claude_bin, [claude_bin, "attach", job_id])
        except OSError as exc:
            sys.stderr.write(f"cb-agents-attach: cannot run {claude_bin}: {exc}\n")
            os._exit(127)

    if os.isatty(stdout_fd):
        _copy_winsize(stdout_fd, master)
    else:
        _set_default_winsize(master)

    if stdin_tty:
        def _on_winch(signum, frame):
            _copy_winsize(stdout_fd, master)
        signal.signal(signal.SIGWINCH, _on_winch)

    saved_termios = None
    if stdin_tty:
        saved_termios = termios.tcgetattr(stdin_fd)
        tty.setraw(stdin_fd)

    reason = "child-exit"
    stdin_open = True
    try:
        while True:
            now = time.time()
            for action in gate.on_tick(now):
                if action[0] == "write":
                    os.write(stdout_fd, action[1])

            rfds = [master] + ([stdin_fd] if stdin_open else [])
            try:
                r, _, _ = select.select(rfds, [], [], 0.015)
            except InterruptedError:
                continue

            if stdin_fd in r:
                try:
                    data = os.read(stdin_fd, 4096)
                except OSError:
                    data = b""
                if data:
                    gate.on_input(data, time.time())
                    dbg(f"IN  {data[:48]!r} holding={gate.holding}")
                    os.write(master, data)
                else:
                    stdin_open = False  # EOF: keep serving child output

            if master in r:
                try:
                    data = os.read(master, 65536)
                except OSError:
                    data = b""
                if not data:
                    dbg("CHILD EOF")
                    break  # child exited / PTY closed
                bounce = False
                actions = gate.on_output(data, time.time())
                if gate.holding or actions != [("write", data)]:
                    dbg(
                        f"OUT len={len(data)} holding={gate.holding} "
                        f"actions={[(a[0], len(a[1]) if len(a) > 1 else 0) for a in actions]}"
                    )
                for action in actions:
                    if action[0] == "write":
                        os.write(stdout_fd, action[1])
                    elif action[0] == "bounce":
                        bounce = True
                if bounce:
                    dbg("BOUNCE -> Esc + SIGTERM")
                    reason = "bounce"
                    # Esc quits the agents view on older claude; current
                    # claude ignores it, so do not wait for it - end the
                    # child right away (see _terminate / BOUNCE_TERM_GRACE_S).
                    os.write(master, b"\x1b")
                    _terminate(pid, master,
                               term_wait_s=BOUNCE_TERM_GRACE_S, dbg=dbg)
                    dbg("TEARDOWN DONE")
                    break

        if reason != "bounce":
            # Forward anything still held (child died mid-hold) and reap.
            if gate.held:
                os.write(stdout_fd, gate.held)
                gate.held = b""
            if _drain_and_wait(pid, master, 2.0) is None:
                _terminate(pid, master, dbg=dbg)
    finally:
        if saved_termios is not None:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_termios)
        if os.isatty(stdout_fd):
            os.write(stdout_fd, TERMINAL_RESET)
        try:
            os.close(master)
        except OSError:
            pass

    return reason


def main():
    parser = argparse.ArgumentParser(prog="cb-agents-attach")
    parser.add_argument("job_id", help="background job id (claude attach target)")
    parser.add_argument("--cwd", default="", help="working directory for claude")
    parser.add_argument("--claude-bin", default="claude",
                        help="claude binary (overridable for tests)")
    parser.add_argument("--debug-log", default="",
                        help="append gate/IO event log to this file")
    args = parser.parse_args()

    supervise(args.job_id, claude_bin=args.claude_bin, cwd=args.cwd,
              debug_log=args.debug_log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
