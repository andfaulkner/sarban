#!/usr/bin/env python3
"""Scripted stand-in for `claude attach` used by supervisor integration tests.

Mimics the input semantics the supervisor cares about:
- prints a thread-view banner with the "← for agents" hint on startup;
- printable keys are echoed (prompt text) and tracked in a buffer;
- LEFT with text in the prompt emits a small cursor-move echo;
- LEFT at an empty prompt first leaves the alternate screen (the early
  view-switch marker real claude emits ~3 ms after the key), waits 0.4 s,
  then emits the agents-view frame (the text signature the supervisor must
  detect and suppress). FAKE_CLAUDE_NO_ALT_SCREEN=1 skips the marker so
  the text-signature fallback can be exercised;
- Esc while the agents view is showing exits 0 (like old claude) unless
  FAKE_CLAUDE_STICKY_AGENTS_VIEW=1, in which case Esc is ignored and the
  view stays up (like claude 2.1.259, which only exits on a signal);
- the banner carries `pid=<n>` so tests can check the process is gone;
- Ctrl+Z exits 0 from anywhere (detach);
- backspace removes a char from the prompt buffer.
"""

import os
import sys
import time
import tty

def emit(s: str) -> None:
    sys.stdout.write(s)
    sys.stdout.flush()


def main() -> int:
    # Like real claude, own the pty slave: raw mode so bytes (escape
    # sequences, Ctrl+Z) reach us directly instead of the line discipline.
    if os.isatty(0):
        tty.setraw(0)
    sticky = os.environ.get("FAKE_CLAUDE_STICKY_AGENTS_VIEW") == "1"
    no_alt = os.environ.get("FAKE_CLAUDE_NO_ALT_SCREEN") == "1"
    emit(f"THREAD VIEW banner pid={os.getpid()}\r\n-- INSERT -- ← for agents\r\n")
    prompt = b""
    in_agents_view = False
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
            if pending.startswith(b"\x1b[D") or pending.startswith(b"\x1bOD"):
                pending = pending[3:]
                if in_agents_view:
                    continue
                if prompt:
                    emit("\x1b[1D")  # cursor-move echo
                else:
                    in_agents_view = True
                    if not no_alt:
                        emit("\x1b[?1049l")  # leave alt screen: view switch
                        time.sleep(0.4)      # real claude paints ~650 ms later
                        emit("\x1b[?1049h")
                    emit(
                        "\x1b[2J\x1b[H AGENTS LIST\r\n"
                        " ✳ some job         summary text\r\n"
                        "❯ describe a task for a new session\r\n"
                        "  enter to return · → to return · "
                        "space to reply · ? for shortcuts\r\n"
                    )
            elif pending.startswith(b"\x1b[C") or pending.startswith(b"\x1bOC"):
                pending = pending[3:]
                if in_agents_view:
                    in_agents_view = False
                    emit("BACK TO THREAD\r\n-- INSERT -- ← for agents\r\n")
            elif pending.startswith(b"\x1b"):
                # Lone Esc (not part of a recognized sequence)
                if len(pending) >= 2 and pending[1:2] in (b"[", b"O"):
                    if len(pending) < 3:
                        break  # incomplete sequence; wait for more bytes
                    pending = pending[3:]  # unknown 3-byte sequence: drop
                    continue
                pending = pending[1:]
                if in_agents_view and not sticky:
                    return 0  # Esc quits from agents view (old claude)
                # Sticky mode: Esc ignored, keep running until signalled.
                # Esc in thread view: ignored (chat:cancel)
            elif pending.startswith(b"\x1a"):  # Ctrl+Z detach
                return 0
            elif pending.startswith(b"\x7f") or pending.startswith(b"\x08"):
                pending = pending[1:]
                if prompt:
                    prompt = prompt[:-1]
                    emit("\x08 \x08")
                if not prompt:
                    emit("\r\n-- INSERT -- ← for agents\r\n")
            else:
                ch = pending[:1]
                pending = pending[1:]
                if 0x20 <= ch[0] <= 0x7E:
                    prompt += ch
                    emit(ch.decode("latin-1"))

    return 0


if __name__ == "__main__":
    sys.exit(main())
