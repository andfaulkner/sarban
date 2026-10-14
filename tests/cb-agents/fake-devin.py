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
- Ctrl-C exits 0 from anywhere (stands in for leaving Devin by hand);
- Ctrl-G runs $VISUAL (else $EDITOR) on a temp file holding the prompt: an
  empty file keeps the prompt, a non-empty one is SUBMITTED ("SUBMITTED
  <text>") and the prompt cleared, like real Devin;
- Ctrl-U kills back to the last newline (or the start), Ctrl-K kills
  forward (the fake cursor is always at the end, so a no-op), Delete is a
  no-op at the end of the buffer, backspace at column 0 removes the "\n";
- FAKE_DEVIN_PROMPT_LINE=1 keeps the prompt on one live "❭ …" line that is
  repainted after every read (newlines shown as " | "), so a screen read
  sees the typed text like real Devin's input box;
- a bracketed paste with >= 10 newlines collapses into literal prompt text
  "[Pasted text #N +M lines]" (N counts up per paste); Ctrl-V pastes the
  contents of FAKE_DEVIN_CLIPBOARD_FILE the same way;
- FAKE_DEVIN_PASTE_MIN_GAP_MS=N: a bracketed paste arriving less than N ms
  after the previous one is inserted as the literal "<SCRAMBLED>" (models
  Devin's async paste race); FAKE_DEVIN_QUEUED=1 shows the "queued
  messages" placeholder instead of the busy one;
- Enter (CR) submits a non-empty prompt ("SUBMITTED <text>"); a prompt of
  "/shortcuts" instead prints "Keyboard shortcuts — choose a category:" and
  the next lone Esc closes it;
- Ctrl-J inserts a newline; bracketed paste (ESC[200~ … ESC[201~) is
  appended to the prompt literally.
"""

import os
import subprocess
import sys
import tempfile
import time
import tty

IDLE = "Ask Devin to build features, fix bugs, or work on your code"
BUSY = "Guide Devin while it works"
QUEUED = "Press Enter to send queued messages now"


def emit(s: str) -> None:
    sys.stdout.write(s)
    sys.stdout.flush()


def make_paste_text():
    count = 0

    def paste_text(text: bytes) -> bytes:
        nonlocal count
        text = text.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        lines = text.count(b"\n")
        if lines < 10:
            return text
        count += 1
        return f"[Pasted text #{count} +{lines} lines]".encode()

    return paste_text


def main() -> int:
    paste_text = make_paste_text()
    if os.isatty(0):
        tty.setraw(0)
    busy = os.environ.get("FAKE_DEVIN_BUSY") == "1"
    ignore_ctrl_d = os.environ.get("FAKE_DEVIN_IGNORE_CTRL_D") == "1"
    placeholder = BUSY if busy else IDLE
    if os.environ.get("FAKE_DEVIN_QUEUED") == "1":
        placeholder = QUEUED
    min_gap = int(os.environ.get("FAKE_DEVIN_PASTE_MIN_GAP_MS") or 0) / 1000.0
    last_paste = 0.0
    shortcuts_open = False
    live = os.environ.get("FAKE_DEVIN_PROMPT_LINE") == "1"
    if live:
        emit("\x1b[?2004h")
    emit(f"DEVIN banner pid={os.getpid()}\r\n❭ {placeholder}"
         + ("" if live else "\r\n"))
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
            if pending.startswith(b"\x1b[200~"):
                end = pending.find(b"\x1b[201~")
                if end < 0:
                    break  # paste still arriving; wait for the end marker
                text = pending[6:end]
                pending = pending[end + 6:]
                shown = paste_text(text)
                arrived = time.monotonic()
                if min_gap and arrived - last_paste < min_gap:
                    shown = b"<SCRAMBLED>"
                last_paste = arrived
                prompt += shown
                emit(shown.decode("utf-8", "replace"))
            elif pending.startswith(b"\x1b[3~"):
                pending = pending[4:]
            elif len(pending) >= 3 and (b"\x1b[200~".startswith(pending)
                                      or b"\x1b[3~".startswith(pending)):
                break  # incomplete sequence; wait for more bytes
            elif pending.startswith((b"\x1b[D", b"\x1bOD")):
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
                pending = pending[1:]  # lone Esc: closes /shortcuts
                if shortcuts_open:
                    shortcuts_open = False
                    emit(f"\r❭ {placeholder}")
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
            elif pending.startswith(b"\x16"):  # Ctrl-V: clipboard paste
                pending = pending[1:]
                try:
                    with open(os.environ["FAKE_DEVIN_CLIPBOARD_FILE"], "rb") as fh:
                        shown = paste_text(fh.read())
                except (KeyError, OSError):
                    shown = b""
                prompt += shown
                emit(shown.decode("utf-8", "replace"))
            elif pending.startswith(b"\x07"):  # Ctrl-G: external editor
                pending = pending[1:]
                with tempfile.NamedTemporaryFile(delete=False) as tmp:
                    tmp.write(prompt)
                emit("\x1b[2J\x1b[1;1H")
                editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "true"
                subprocess.run([editor, tmp.name])
                with open(tmp.name, "rb") as fh:
                    edited = fh.read()
                os.unlink(tmp.name)
                if edited:
                    emit("SUBMITTED " + edited.decode("utf-8", "replace") + "\r\n")
                    prompt = b""
                    emit(f"\r❭ {placeholder}")
            elif pending.startswith(b"\r"):  # Enter
                pending = pending[1:]
                if prompt == b"/shortcuts":
                    emit("\r\x1b[2KKeyboard shortcuts — choose a category:\r\n")
                    shortcuts_open = True
                    prompt = b""
                elif prompt:
                    emit("\r\x1b[2KSUBMITTED "
                         + prompt.decode("utf-8", "replace") + "\r\n")
                    prompt = b""
            elif pending.startswith(b"\x15"):  # Ctrl-U
                pending = pending[1:]
                prompt = prompt[:prompt.rfind(b"\n") + 1]
                if not prompt:
                    emit(f"\r❭ {placeholder}")
            elif pending.startswith(b"\x0b"):  # Ctrl-K: cursor is at the end
                pending = pending[1:]
            elif pending.startswith(b"\x0a"):  # Ctrl-J
                pending = pending[1:]
                prompt += b"\n"
                emit("\r\n  ")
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
        if live:
            shown = prompt.decode("utf-8", "replace").replace("\n", " | ")
            emit(f"\r\x1b[2K❭ {shown or placeholder}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
