#!/usr/bin/env python3
"""Scripted stand-in for the Devin CLI used by supervisor integration tests.

Mimics the input semantics the supervisor's DevinGate cares about
(measured against devin 3000.11.3):
- prints a banner with `pid=<n>` and the idle placeholder on startup;
- printable keys are echoed and tracked in a prompt buffer;
- LEFT is a plain cursor move: with text it echoes "\\x1b[1D", at an
  empty prompt it emits only an empty synchronized-output block — the
  placeholder is NOT repainted (cell-diff rendering);
- backspace removes a char; when the prompt becomes empty the placeholder
  line is repainted;
- UP recalls "continue" into the prompt (history), echoing it;
- Ctrl-L redraws the input area only: a "REDRAW" marker, the prompt
  glyph and either the typed text or the placeholder. FAKE_DEVIN_BUSY=1
  shows the mid-turn placeholder ("Guide Devin while it works") instead;
- Ctrl-D at an empty prompt prints the resume hint and exits 0, like real
  Devin; with text it is a forward-delete (no-op at end of line).
  FAKE_DEVIN_IGNORE_CTRL_D=1 ignores it, to exercise the SIGTERM fallback;
- Ctrl-C exits 0 from anywhere (stands in for leaving Devin by hand).
"""

import os
import sys
import tty

IDLE = "Ask Devin to build features, fix bugs, or work on your code"
BUSY = "Guide Devin while it works"


def emit(s: str) -> None:
    sys.stdout.write(s)
    sys.stdout.flush()


def main() -> int:
    if os.isatty(0):
        tty.setraw(0)
    busy = os.environ.get("FAKE_DEVIN_BUSY") == "1"
    ignore_ctrl_d = os.environ.get("FAKE_DEVIN_IGNORE_CTRL_D") == "1"
    placeholder = BUSY if busy else IDLE
    emit(f"DEVIN banner pid={os.getpid()}\r\n❭ {placeholder}\r\n")
    prompt = b""
    pending = b""

    while True:
        try:
            data = os.read(0, 1024)
        except OSError:
            return 0
        if not data:
            return 0
        pending += data
        while pending:
            if pending.startswith((b"\x1b[D", b"\x1bOD")):
                pending = pending[3:]
                if prompt:
                    emit("\x1b[1D")
                else:
                    emit("\x1b[?2026h\x1b[?2026l")
            elif pending.startswith((b"\x1b[A", b"\x1bOA")):
                pending = pending[3:]
                if not prompt:
                    prompt = b"continue"
                    emit("\r❭ continue")
            elif pending.startswith((b"\x1b[C", b"\x1bOC", b"\x1b[B", b"\x1bOB")):
                pending = pending[3:]
            elif pending.startswith(b"\x1b"):
                if len(pending) >= 2 and pending[1:2] in (b"[", b"O"):
                    if len(pending) < 3:
                        break  # incomplete sequence; wait for more bytes
                    pending = pending[3:]
                    continue
                pending = pending[1:]  # lone Esc: ignored
            elif pending.startswith(b"\x0c"):  # Ctrl-L: input-area redraw
                pending = pending[1:]
                shown = prompt.decode("latin-1") if prompt else placeholder
                emit(f"\x1b[?2026h\x1b[20;1H\x1b[2KREDRAW ❭ {shown}\x1b[?2026l")
            elif pending.startswith(b"\x04"):  # Ctrl-D
                pending = pending[1:]
                if ignore_ctrl_d or prompt:
                    continue
                emit("\x1b[?2004l devin -r fake-session\r\n"
                     " resumes this session · devin -r lists recent sessions\r\n")
                return 0
            elif pending.startswith(b"\x03"):  # Ctrl-C: leave by hand
                return 0
            elif pending.startswith((b"\x7f", b"\x08")):
                pending = pending[1:]
                if prompt:
                    prompt = prompt[:-1]
                    emit("\x08 \x08")
                if not prompt:
                    emit(f"\r❭ {placeholder}")
            else:
                ch = pending[:1]
                pending = pending[1:]
                if 0x20 <= ch[0] <= 0x7E:
                    prompt += ch
                    emit(ch.decode("latin-1"))

    return 0


if __name__ == "__main__":
    sys.exit(main())
