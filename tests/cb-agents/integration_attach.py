#!/usr/bin/env python3
"""Integration tests for scripts/cb-agents-attach.py against fake-claude.py.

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

Run directly:  python3 tests/cb-agents/integration_attach.py
Prints ALL PASS and exits 0 on success.
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SUPERVISOR = HERE.parent.parent / "scripts" / "cb-agents-attach.py"
FAKE = HERE / "fake-claude.py"
FAKE_DEVIN = HERE / "fake-devin.py"

SIG = "describe a task for a new session"
HINT = "← for agents"

FAILURES = []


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


def main():
    for fn in (scenario_bounce, scenario_sticky, scenario_fallback,
               scenario_editing, scenario_detach, scenario_passthru,
               scenario_devin_quit, scenario_devin_editing,
               scenario_devin_history, scenario_devin_busy,
               scenario_devin_sticky, scenario_devin_exit):
        print(f"--- {fn.__name__} ---")
        fn()
    if FAILURES:
        print(f"\n{len(FAILURES)} FAILURE(S): {FAILURES}")
        return 1
    print("\nALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
