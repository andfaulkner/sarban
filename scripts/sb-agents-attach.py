#!/usr/bin/env python3
"""
sb-agents-attach — PTY supervisor that opens a background job with
`claude attach <id>` and guarantees that LEAVING the job returns to the
sb-agents dashboard instead of Claude Code's built-in agents view.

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
   exits and the sb-agents wrapper loop relaunches the dashboard. The
   user experiences ← as "back to the dashboard";
4. if the ← was just cursor movement (text in the prompt), the held bytes
   are flushed after a short quiet window and nothing is lost;
5. any other way the user exits claude (Ctrl+Z detach, Ctrl+D, /exit)
   simply ends the child, and the wrapper relaunches the dashboard too.

Devin sessions (`sb agents` lists them next to Claude jobs) run under the
same supervisor so ← leaves them the same way. Devin has no detach of its
own, so each session is hosted in a dedicated tmux server (socket
`sb-agents`, config sb-agents-tmux.conf: no prefix, status line is the Devin
statusline, keys go straight to Devin; wheel / PgUp open tmux copy-mode over
the pane history, scrolling to the bottom or ← / q returns to the live view,
and Devin's alternate-screen viewers get the keys / arrows instead; the conf is
re-sourced on every attach). `--devin-tmux` is the outer entry
point: it creates or re-finds the session `devin-<session-id>` and attaches to
it; the inner supervisor (`--devin --tmux-detach`) runs inside the pane.

Devin's TUI treats ← as a plain cursor move: nothing to detect in its
output, and it repaints only the cells that changed, so the prompt line is
not even redrawn. The supervisor therefore READS THE SCREEN on ←: inside
tmux, `tmux capture-pane` returns exactly what the pane shows, and the
last prompt line (`❭ …`) says what the ← means:
- idle placeholder ("Ask Devin to build features, …"): the prompt is empty
  and Devin is idle -> Ctrl-D is sent — Devin's clean quit (~0.2 s;
  SIGTERM is the fallback). The tmux session ends with it and the wrapper
  relaunches the dashboard;
- busy placeholder ("Guide Devin while it works"): empty prompt mid-turn ->
  the tmux client is detached; Devin keeps running inside tmux, the row
  shows as open, and re-opening it reattaches;
  When a second tab has the same session open (two tmux clients on
  `devin-<id>`), ← only detaches the client that pressed it — idle or busy —
  so the other tab keeps its Devin; a root-table binding records the
  pressing client (`@sb_last_client`) before forwarding the arrow.
- neither (text in the prompt, or no prompt line on screen): the ← is
  forwarded unchanged, so cursor movement and history recall via ↑
  behave normally.
Devin has no prompt stash, so Ctrl-S is emulated (needs tmux for the screen
read; SB_AGENTS_DEVIN_STASH=0 turns it off, SB_AGENTS_STASH_ROOT
relocates its temp dir). With text in the prompt the gate
sends Ctrl-G; Devin opens its editor, which is the wrapper
sb-agents-stash-editor.sh: it copies the draft out and hands Devin an empty
file, so Devin keeps the draft. The gate then empties the prompt with
Ctrl-U/Backspace and Ctrl-K/Delete. On an empty prompt (idle or busy
placeholder) the stash is typed back by paste_chunks: bracketed pastes of at
most 10 lines / 2000 chars joined with Ctrl-J, one per 40 ms, because Devin
applies pastes asynchronously and collapses big ones into a "[Pasted text]"
chip. Output is held during the stash round-trip and released as one
write, so the bare ESC[2J Devin emits before its editor never paints on
its own.

Devin also lacks Claude Code's "paste again to expand": a second paste of a
collapsed block just adds another "[Pasted text #N +M lines]" chip. The gate
remembers the last paste (bracketed, or Devin's own Ctrl-V, read from the
clipboard); when the same text arrives again with a chip right before the
cursor (screen + `#{cursor_x}` read), it backspaces the chip and types the
text back with paste_chunks. Needs tmux too.
Queued messages ("Press Enter to send queued messages now") count as the busy
placeholder, so ← detaches there instead of being forwarded.
Two more Claude Code behaviours are emulated on plain keys: backslash +
Enter inserts a newline (Devin would submit it), and `?` on an empty prompt
types /shortcuts + Enter (Devin would insert a literal "?").

Without tmux (no `tmux` binary, or the capture fails) the supervisor falls
back to PROBING: it sends Ctrl-L and holds Devin's redraw until a
placeholder shows or it goes quiet, then releases it and forwards the ←.
That fallback is cosmetic-lossy: Devin's Ctrl-L clears the whole screen
(ESC[1;1H ESC[J, measured on 3000.11.3) and repaints only its input box
and footer, so any conversation text above the prompt is wiped — which is
why the screen read comes first. Without tmux a busy ← is forwarded and
Ctrl-D still quits by hand.

Blank first paint: `claude attach` occasionally opens on an empty thread
view (just the prompt line). It never reproduced headlessly and matches
Claude Code's fullscreen-renderer first-paint bugs, so the supervisor (a)
runs claude with CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT=1, which makes every
frame a full repaint of the alternate screen (SB_AGENTS_ATTACH_FULL_REPAINT=0
turns that off), and (b) records the first 5 s of output/input and the PTY
size under tmp/attach-debug/ (SB_AGENTS_ATTACH_CAPTURE=0 turns that off,
SB_AGENTS_ATTACH_CAPTURE_DIR relocates it) so the next occurrence leaves
evidence. See StartupCapture below.

Standalone usage:
  sb-agents-attach.py <job-id> [--cwd DIR] [--claude-bin BIN]
  sb-agents-attach.py --devin [--cwd DIR] [--tmux-detach] -- <devin argv…>
      e.g. -- devin --resume <session-id>   or   -- devin -- "<prompt>"
  sb-agents-attach.py --devin-tmux [--detached] [--session-id SID] --cwd DIR -- <devin argv…>
      --detached creates the tmux session without attaching to it
"""

import argparse
import collections
import fcntl
import json
import os
import pty
import re
import select
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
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


# ── Startup capture ────────────────────────────────────────────────────────
#
# `claude attach` sometimes opens on a blank thread view (prompt line only,
# transcript missing) - intermittent, never reproduced headlessly, and
# consistent with Claude Code's fullscreen-renderer first-paint bugs
# (anthropics/claude-code #93611, #85744). To get evidence from the next
# real occurrence, the supervisor records the first few seconds of the
# child's output and the user's input, plus the PTY size, under
# tmp/attach-debug/. Replay the .out file through a terminal emulator
# (python3 -m pip install pyte; feed the bytes to a pyte.Screen of the
# recorded size) to see exactly what claude painted. Input is timings and
# lengths only unless SB_AGENTS_ATTACH_CAPTURE_INPUT=1 (raw keystrokes can
# include credentials).

CAPTURE_WINDOW_S = 5.0
CAPTURE_MAX_OUT = 1_048_576
CAPTURE_MAX_IN = 16_384
CAPTURE_KEEP = 20
CAPTURE_MAX_INPUT_EVENTS = 200
ALT_SCREEN_ON = b"\x1b[?1049h"


class StartupCapture:
    """Records the first `window_s` seconds of a supervised session.

    Three files per session in `directory`: <label>-<stamp>.out (raw child
    output), .in (raw user input, only with `record_input`) and .json (PTY
    size, argv, timings, input event lengths).
    Only the newest `keep` sessions are retained. Every write is best-effort:
    a failure here must never affect the session itself.
    """

    def __init__(self, directory, label, window_s=CAPTURE_WINDOW_S,
                 max_out=CAPTURE_MAX_OUT, max_in=CAPTURE_MAX_IN,
                 keep=CAPTURE_KEEP, record_input=False):
        self.directory = str(directory)
        self.label = label
        self.window_s = window_s
        self.max_out = max_out
        self.max_in = max_in
        self.keep = keep
        self.record_input = record_input
        self.out = bytearray()
        self.inp = bytearray()
        self.meta = {}
        self.t0 = None
        self.done = False
        self.paths = ()

    def start(self, now, **meta):
        self.t0 = now
        self.meta = dict(meta)
        self.meta["started"] = time.strftime("%Y-%m-%dT%H:%M:%S")

    def _expired(self, now):
        return self.t0 is not None and now - self.t0 >= self.window_s

    def on_output(self, data, now):
        if self.done or self.t0 is None:
            return
        if self._expired(now):
            self.flush("window")
            return
        if "first_output_s" not in self.meta:
            self.meta["first_output_s"] = round(now - self.t0, 3)
        if "alt_screen_s" not in self.meta and ALT_SCREEN_ON in data:
            self.meta["alt_screen_s"] = round(now - self.t0, 3)
        room = self.max_out - len(self.out)
        if room > 0:
            self.out += data[:room]
        self.meta["bytes_out"] = self.meta.get("bytes_out", 0) + len(data)

    def on_input(self, data, now):
        if self.done or self.t0 is None:
            return
        if self._expired(now):
            self.flush("window")
            return
        if self.record_input:
            room = self.max_in - len(self.inp)
            if room > 0:
                self.inp += data[:room]
        else:
            events = self.meta.setdefault("input_events", [])
            if len(events) < CAPTURE_MAX_INPUT_EVENTS:
                events.append([round(now - self.t0, 3), len(data)])
        self.meta["bytes_in"] = self.meta.get("bytes_in", 0) + len(data)

    def on_tick(self, now):
        if not self.done and self._expired(now):
            self.flush("window")

    def flush(self, reason):
        """Write the capture files once; later calls are no-ops."""
        if self.done:
            return
        self.done = True
        self.meta["flush_reason"] = reason
        self.meta.setdefault("bytes_out", 0)
        self.meta.setdefault("bytes_in", 0)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = os.path.join(self.directory, f"{self.label}-{stamp}")
        try:
            os.makedirs(self.directory, mode=0o700, exist_ok=True)
            with self._open_private(base + ".out", "wb") as f:
                f.write(self.out)
            if self.record_input:
                with self._open_private(base + ".in", "wb") as f:
                    f.write(self.inp)
            with self._open_private(base + ".json", "w") as f:
                json.dump(self.meta, f, indent=2, sort_keys=True)
            self.paths = (
                base + ".out", base + ".in" if self.record_input else None,
                base + ".json",
            )
            self._rotate()
        except OSError:
            pass

    @staticmethod
    def _open_private(path, mode):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        return open(fd, mode)

    def _rotate(self):
        metas = sorted(
            (os.path.join(self.directory, n) for n in os.listdir(self.directory)
             if n.endswith(".json")),
            key=os.path.getmtime,
        )
        for old in metas[:-self.keep] if self.keep > 0 else metas:
            for ext in (".json", ".out", ".in"):
                try:
                    os.remove(old[:-5] + ext)
                except OSError:
                    pass


def capture_dir_from_env(env=None):
    """Capture directory from SB_AGENTS_ATTACH_CAPTURE_DIR, the default
    tmp/attach-debug next to the workspace scripts, or "" when
    SB_AGENTS_ATTACH_CAPTURE=0 turns capturing off. In an unpacked sbagents
    bundle (marker file in the code root) the default is attach-debug beside
    the version folders, so captures outlive old versions."""
    env = os.environ if env is None else env
    if env.get("SB_AGENTS_ATTACH_CAPTURE", "1") == "0":
        return ""
    explicit = env.get("SB_AGENTS_ATTACH_CAPTURE_DIR", "")
    if explicit:
        return explicit
    code_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # Same name as BUNDLE_MARKER in sb-agents-helper.py.
    if os.path.isfile(os.path.join(code_root, ".sbagents-bundle.json")):
        return os.path.join(os.path.dirname(code_root), "attach-debug")
    return os.path.join(code_root, "tmp", "attach-debug")


def capture_input_from_env(env=None):
    """True when SB_AGENTS_ATTACH_CAPTURE_INPUT=1 opts in to recording raw
    keystrokes in the startup capture."""
    env = os.environ if env is None else env
    return env.get("SB_AGENTS_ATTACH_CAPTURE_INPUT", "0") == "1"


def claude_child_env(env=None):
    """Extra environment for a supervised `claude attach`.

    CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT=1 makes Claude's fullscreen renderer
    repaint the whole alternate screen on every frame instead of diffing
    against what it believes is already on screen - the knob Claude itself
    turns on for background sessions on Windows. It sidesteps the
    first-paint bug where the thread view opens blank. Set
    SB_AGENTS_ATTACH_FULL_REPAINT=0 to leave the renderer's default, and a
    value the user already exported always wins.
    """
    env = os.environ if env is None else env
    if env.get("SB_AGENTS_ATTACH_FULL_REPAINT", "1") == "0":
        return {}
    if "CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT" in env:
        return {}
    return {"CLAUDE_CODE_ALT_SCREEN_FULL_REPAINT": "1"}


# ── Devin sessions ─────────────────────────────────────────────────────────

# Placeholder Devin paints in an EMPTY, IDLE prompt (devin 3000.11.3). It is
# repainted whenever the prompt becomes empty and on every Ctrl-L redraw;
# typed text replaces it, and mid-turn it reads "Guide Devin while it
# works" — which deliberately does not match, so ← never aborts a turn.
DEVIN_IDLE_PLACEHOLDER = b"Ask Devin to build features, fix bugs, or work on your code"

# Ctrl-L: Devin repaints its input area — after clearing the whole screen
# (ESC[1;1H ESC[J on 3000.11.3), which wipes the conversation above the
# prompt. Only used as the fallback when the pane cannot be read.
DEVIN_PROBE = b"\x0c"
# Placeholder Devin shows in an empty prompt while a turn is running.
DEVIN_BUSY_PLACEHOLDER = b"Guide Devin while it works"
# Shown instead of the busy placeholder while messages are queued behind a turn.
DEVIN_QUEUED_PLACEHOLDER = b"Press Enter to send queued messages now"
# Ctrl-D at an empty prompt quits Devin cleanly (with text it is a
# forward-delete, which is why the gate only sends it after the probe).
DEVIN_QUIT = b"\x04"
# How long Devin gets to exit on Ctrl-D before SIGTERM (measured ~0.2 s).
DEVIN_QUIT_GRACE_S = 3.0

# Glyph Devin's TUI puts in front of the prompt line (U+276D).
DEVIN_PROMPT_GLYPH = "\u276d"

DEVIN_STASH_KEY = b"\x13"
# Opens $VISUAL on the exact prompt text.
DEVIN_EDITOR = b"\x07"
DEVIN_STASH_TIMEOUT_S = 3.0
# Cap on waiting for Devin's redraw to settle after the clear keys.
DEVIN_STASH_SETTLE_S = 1.0

DEVIN_PASTE_KEY = b"\x16"
DEVIN_PASTE_TIMEOUT_S = 2.0
DEVIN_PASTE_GAP_S = 0.04
DEVIN_PASTE_MAX_BYTES = 4_194_304
DEVIN_BACKSPACE = b"\x7f"
DEVIN_ENTER = b"\r"
DEVIN_HELP_KEY = b"?"
DEVIN_SHORTCUTS_CMD = b"/shortcuts"
PASTED_CHIP_RE = re.compile(
    r"\[Pasted text #\d+ (?:\+\d+ lines|\(\d+ chars\))\]$")
# Ctrl-U/Backspace then Ctrl-K/Delete, repeated, empty a prompt wherever the
# cursor is; Ctrl-C would cancel a running turn and Ctrl-D would quit.
DEVIN_CLEAR_BEFORE = b"\x15\x7f"
DEVIN_CLEAR_AFTER = b"\x0b\x1b[3~"
DEVIN_NEWLINE = b"\x0a"
PASTE_START = b"\x1b[200~"
PASTE_END = b"\x1b[201~"
STASH_EDITOR_SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sb-agents-stash-editor.sh"
)


def clear_keys(text):
    """Keystrokes that empty a Devin prompt currently holding `text`."""
    reps = text.count("\n") + 2
    return DEVIN_CLEAR_BEFORE * reps + DEVIN_CLEAR_AFTER * reps


def paste_chunks(text, max_lines=10, max_chars=2000):
    """Bracketed pastes (with Ctrl-J separators) that type `text` into Devin
    without a chip. Devin applies pastes asynchronously, scrambling ones
    closer than ~5 ms, and collapses >=10-newline or very long ones."""
    def paste(body):
        return PASTE_START + body.encode("utf-8") + PASTE_END

    lines = text.split("\n")
    chunks = []
    i = 0
    while i < len(lines):
        line = lines[i]
        prefix = DEVIN_NEWLINE if i > 0 else b""
        if not line:
            if i > 0:
                chunks.append(DEVIN_NEWLINE)
            i += 1
        elif len(line) > max_chars:
            for start in range(0, len(line), max_chars):
                chunks.append(prefix + paste(line[start:start + max_chars]))
                prefix = b""
            i += 1
        else:
            group = [line]
            i += 1
            while (i < len(lines) and lines[i] and len(group) < max_lines
                   and len(lines[i]) <= max_chars
                   and len("\n".join(group + [lines[i]])) <= max_chars):
                group.append(lines[i])
                i += 1
            chunks.append(prefix + paste("\n".join(group)))
    return chunks


def devin_child_env(stash_dir, env=None):
    """Environment that routes Devin's Ctrl-G editor to the stash wrapper."""
    env = os.environ if env is None else env
    return {
        "VISUAL": STASH_EDITOR_SCRIPT,
        "EDITOR": STASH_EDITOR_SCRIPT,
        "SB_AGENTS_STASH_DIR": stash_dir,
        "SB_AGENTS_REAL_EDITOR": env.get("VISUAL") or env.get("EDITOR") or "vi",
    }


def stash_enabled(env=None):
    env = os.environ if env is None else env
    return env.get("SB_AGENTS_DEVIN_STASH", "1") != "0"


def _placeholder_shown(shown, placeholder):
    """True if `shown` (the prompt line after the glyph) is the placeholder,
    allowing a narrow pane to have truncated it."""
    return shown.startswith(placeholder) or (
        len(shown) >= 16 and placeholder.startswith(shown))


def devin_prompt_state(text, idle=DEVIN_IDLE_PLACEHOLDER,
                       busy=DEVIN_BUSY_PLACEHOLDER,
                       queued=DEVIN_QUEUED_PLACEHOLDER):
    """What Devin's prompt shows on a captured screen: "idle" (empty prompt,
    idle placeholder), "busy" (empty prompt, mid-turn or queued-messages
    placeholder), "text"
    (something typed) or None when no prompt line is visible. The LAST line
    starting with the prompt glyph is the input box — the conversation
    above it may quote the placeholder itself."""
    if isinstance(idle, bytes):
        idle = idle.decode("utf-8", "replace")
    if isinstance(busy, bytes):
        busy = busy.decode("utf-8", "replace")
    if isinstance(queued, bytes):
        queued = queued.decode("utf-8", "replace")
    prompt = None
    for line in text.splitlines():
        if line.lstrip().startswith(DEVIN_PROMPT_GLYPH):
            prompt = line.lstrip()[len(DEVIN_PROMPT_GLYPH):].strip()
    if prompt is None:
        return None
    if _placeholder_shown(prompt, idle):
        return "idle"
    if _placeholder_shown(prompt, busy) or _placeholder_shown(prompt, queued):
        return "busy"
    return "text"


def pane_text():
    """Text currently shown on this tmux pane (`tmux capture-pane`), or
    None when it cannot be read (not inside tmux, server gone, timeout)."""
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return None
    try:
        out = subprocess.run(["tmux", "capture-pane", "-p", "-t", pane],
                             capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def pane_cursor():
    """(x, y) of the cursor on this tmux pane, or None when unreadable."""
    pane = os.environ.get("TMUX_PANE")
    if not pane:
        return None
    try:
        out = subprocess.run(
            ["tmux", "display", "-p", "-t", pane, "#{cursor_x} #{cursor_y}"],
            capture_output=True, text=True, timeout=2)
        x, y = out.stdout.split()
        return int(x), int(y)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def clipboard_text():
    """What Devin's own Ctrl-V would paste (pbpaste by default); None when
    the command fails, times out or prints nothing."""
    cmd = os.environ.get("SB_AGENTS_CLIPBOARD_CMD") or "pbpaste"
    try:
        out = subprocess.run(shlex.split(cmd), capture_output=True, timeout=1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    text = out.stdout.decode("utf-8", "replace")
    return text if out.returncode == 0 and text else None


def chip_before_cursor(screen_text, cursor):
    """The "[Pasted text …]" chip that ends right at the cursor, or None.
    Devin soft-wraps the prompt, so a chip may span the previous row too."""
    x, y = cursor
    rows = screen_text.split("\n")
    if y >= len(rows):
        return None
    left = rows[y][:x]
    found = PASTED_CHIP_RE.search(left.rstrip())
    if not found and y > 0:
        found = PASTED_CHIP_RE.search(rows[y - 1].rstrip() + " " + left.strip())
    return found.group(0) if found else None


class DevinGate:
    """
    Decides what a left arrow means in a Devin session.

    on_input: with a `screen` callable (tmux capture-pane), a ← is decided
    on the spot from the prompt line it shows (devin_prompt_state): idle
    placeholder -> ("quit",) (or ("detach",) when `shared()`), busy
    placeholder -> ("detach",) when `detach` is on, anything else -> the ←
    is forwarded unchanged. Nothing is sent to Devin and nothing is held.
    Bytes typed before the ← in the same read make the prompt non-empty,
    so that case is forwarded too rather than judged from a stale screen.

    Without `screen` (or when it returns None) the gate falls back to a
    probe: it emits ("send", DEVIN_PROBE) (Ctrl-L), remembers the ← and
    anything typed after it in `pending_input`, and HOLDS the child's
    output.

    on_output / on_tick while probing:
    - the idle placeholder appears (ANSI-stripped, across chunks) ->
      ("quit",): held bytes and pending input are dropped, `quit` is set;
    - with `detach` on, the busy placeholder appears -> ("write", held),
      ("detach",): the child keeps running, the gate stays usable;
    - with `detach` on and `shared()` true (another tmux client is
      attached), the idle placeholder detaches instead of quitting, so ← in
      one tab never kills Devin for the other;
    - otherwise, once the redraw has gone quiet for `quiet_s` (or at
      `probe_s` from the ← if nothing ever arrived, or when the hold
      grows past `max_held_bytes`) -> the held bytes are written and the
      pending input (← first) is sent to the child, in order.

    During a stash round-trip output is held and released as one write once
    the redraw after the clear keys goes quiet (see _tick_stash).

    Outside a probe everything passes through in both directions. Timing
    is injected via `now` so the logic is unit-testable without a PTY.
    """

    # probe_s is a ceiling, not the usual wait: the redraw normally lands
    # within ~10 ms and is released `quiet_s` after it goes quiet. The
    # first redraw after startup was measured at ~310 ms, hence the slack.
    def __init__(
        self,
        probe_s=0.75,
        quiet_s=0.08,
        placeholder=DEVIN_IDLE_PLACEHOLDER,
        max_held_bytes=1_048_576,
        max_scan_bytes=65_536,
        busy_placeholder=DEVIN_BUSY_PLACEHOLDER,
        detach=False,
        shared=None,
        screen=None,
        stash_dir=None,
        cursor=None,
        clipboard=None,
    ):
        self.cursor = cursor
        self.clipboard = clipboard
        self.last_paste = None
        self.paste_buf = None
        self.paste_started = 0.0
        self.typing = collections.deque()
        self.type_last = 0.0
        self.type_pending = b""
        self.last_key = b""
        self.stash_dir = stash_dir
        self.stash = None
        self.stashing = False
        self.stash_started = 0.0
        self.stash_pending = b""
        self.stash_held = b""
        self.stash_cleared = 0.0
        self.stash_last_output = 0.0
        self.probe_s = probe_s
        self.quiet_s = quiet_s
        self.placeholder = placeholder
        self.max_held_bytes = max_held_bytes
        self.max_scan_bytes = max_scan_bytes
        self.busy_placeholder = busy_placeholder
        self.detach = detach
        self.shared = shared
        self.screen = screen

        self.probing = False
        self.quit = False
        self.held = b""
        self.scan_buf = b""
        self.pending_input = b""
        self.probe_started = 0.0
        self.last_output = 0.0

    @staticmethod
    def _first_left(data: bytes) -> int:
        hits = [i for i in (data.find(seq) for seq in LEFT_SEQS) if i >= 0]
        return min(hits) if hits else -1

    def on_input(self, data: bytes, now: float):
        """User keystrokes -> actions. A ← is settled from the screen when
        one can be read, else it starts a probe instead of being forwarded;
        input typed during a probe is queued behind it."""
        if self.quit:
            return []
        if self.probing:
            self.pending_input += data
            return []
        if self.stashing:
            self.stash_pending += data
            return []
        if self.typing or self.type_pending:
            self.type_pending += data
            return []
        # Paste bodies are opaque: assembled first so a ← or Ctrl-S inside
        # one is never acted on.
        if self.paste_buf is not None:
            return self._feed_paste(data, now)
        start = data.find(PASTE_START)
        if start > 0:
            return self.on_input(data[:start], now) + self.on_input(data[start:], now)
        if start == 0:
            self.last_key = b""
            self.paste_buf = b""
            self.paste_started = now
            return self._feed_paste(data, now)
        key = data.find(DEVIN_PASTE_KEY)
        if key > 0:
            return self.on_input(data[:key], now) + self.on_input(data[key:], now)
        if key == 0:
            self.last_key = b""
            actions = self._on_clipboard_paste(now)
            return actions + self.on_input(data[1:], now) if len(data) > 1 else actions
        return self._on_keys(data, now)

    def _feed_paste(self, data, now):
        self.paste_buf += data
        end = self.paste_buf.find(PASTE_END, len(PASTE_START))
        if end < 0:
            if len(self.paste_buf) > DEVIN_PASTE_MAX_BYTES:
                raw, self.paste_buf = self.paste_buf, None
                return [("send", raw)]
            return []
        cut = end + len(PASTE_END)
        raw, rest = self.paste_buf[:cut], self.paste_buf[cut:]
        self.paste_buf = None
        actions = self._on_paste(raw, now)
        return actions + self.on_input(rest, now) if rest else actions

    def _schedule_typing(self, chunks, now):
        self.typing.extend(chunks)
        self.type_last = now

    def _expansion(self, text, now):
        """Keys that swap the chip before the cursor for `text`, or None."""
        if text != self.last_paste or self.screen is None or self.cursor is None:
            return None
        try:
            screen, cursor = self.screen(), self.cursor()
        except Exception:
            return None
        if screen is None or cursor is None:
            return None
        chip = chip_before_cursor(screen, cursor)
        if chip is None:
            return None
        self.last_paste = None
        self._schedule_typing(paste_chunks(text), now)
        return [("send", DEVIN_BACKSPACE * len(chip))]

    def _on_paste(self, raw, now):
        body = raw[len(PASTE_START):-len(PASTE_END)]
        # terminals paste newlines as CR; Devin counts them as line breaks
        text = body.decode("utf-8", "replace")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        expanded = self._expansion(text, now)
        if expanded is not None:
            return expanded
        self.last_paste = text
        return [("send", raw)]

    def _on_clipboard_paste(self, now):
        text = self.clipboard() if self.clipboard else None
        if text is None:
            return [("send", DEVIN_PASTE_KEY)]
        expanded = self._expansion(text, now)
        if expanded is not None:
            return expanded
        self.last_paste = text
        return [("send", DEVIN_PASTE_KEY)]

    def _newline_for_backslash_enter(self, data):
        """Claude Code turns `\\` + Enter into a newline; Devin submits."""
        out = bytearray()
        rewrote = False
        for i, byte in enumerate(data):
            if byte == DEVIN_ENTER[0]:
                if out and out[-1:] == b"\\":
                    out[-1:] = DEVIN_NEWLINE
                    rewrote = True
                    continue
                if i == 0 and self.last_key == b"\\":
                    out += DEVIN_BACKSPACE + DEVIN_NEWLINE
                    rewrote = True
                    continue
            out.append(byte)
        self.last_key = b"" if rewrote else bytes(out[-1:])
        return bytes(out)

    def _is_empty_prompt(self):
        if self.screen is None:
            return False
        try:
            text = self.screen()
        except Exception:
            return False
        state = devin_prompt_state(
            text, self.placeholder, self.busy_placeholder) if text else None
        return state in ("idle", "busy")

    def _on_keys(self, data, now):
        data = self._newline_for_backslash_enter(data)
        # Claude Code's `?` opens shortcuts help; Devin's is /shortcuts, and
        # its slash-command popup swallows an Enter sent in the same write
        if data == DEVIN_HELP_KEY and self._is_empty_prompt():
            self._schedule_typing([DEVIN_ENTER], now)
            return [("send", DEVIN_SHORTCUTS_CMD)]
        if self.stash_dir is not None and self.screen is not None:
            key = data.find(DEVIN_STASH_KEY)
            if key >= 0:
                return self._on_stash_key(data, key, now)
        idx = self._first_left(data)
        if idx < 0:
            return [("send", data)]
        before, rest = data[:idx], data[idx:]
        if self.screen is not None:
            decided = self._decide_from_screen(before, rest)
            if decided is not None:
                return decided
        self.probing = True
        self.probe_started = now
        self.last_output = 0.0
        self.held = b""
        self.scan_buf = b""
        self.pending_input = rest
        actions = [("send", before)] if before else []
        actions.append(("send", DEVIN_PROBE))
        return actions

    def _on_stash_key(self, data, key, now):
        """Ctrl-S: stash a non-empty draft, restore the stash into an empty
        prompt, else forward the key untouched."""
        before, rest = data[:key], data[key + len(DEVIN_STASH_KEY):]
        if before:
            state = "text"
        else:
            try:
                text = self.screen()
            except Exception:
                text = None
            state = devin_prompt_state(text, self.placeholder,
                                       self.busy_placeholder) if text else None
        if state == "text":
            open(os.path.join(self.stash_dir, "request"), "w").close()
            self.stashing = True
            self.stash_started = now
            self.stash_pending = rest
            actions = [("send", before)] if before else []
            actions.append(("send", DEVIN_EDITOR))
            return actions
        if state in ("idle", "busy") and self.stash is not None:
            text, self.stash = self.stash, None
            self._schedule_typing(paste_chunks(text), now)
            self.type_pending = rest
            return []
        return [("send", data)]

    def _decide_from_screen(self, before, rest):
        """Settle a ← from the captured pane text; None means the screen
        could not be read and the probe should run instead."""
        if before:
            return [("send", before + rest)]  # prompt is about to get text
        try:
            text = self.screen()
        except Exception:
            text = None
        if text is None:
            return None
        state = devin_prompt_state(text, self.placeholder, self.busy_placeholder)
        if state == "idle":
            if self.detach and self.shared and self.shared():
                return [("detach",)]
            self.quit = True
            return [("quit",)]
        if state == "busy" and self.detach:
            return [("detach",)]
        return [("send", rest)]

    def on_output(self, data: bytes, now: float):
        """Child output -> actions ("write" to the terminal, "quit", "detach")."""
        if self.stashing:
            self.stash_held += data
            self.stash_last_output = now
            if len(self.stash_held) > self.max_held_bytes:
                held, self.stash_held = self.stash_held, b""
                return [("write", held)]
            return []
        if not self.probing:
            return [("write", data)]
        self.held += data
        self.scan_buf = (self.scan_buf + data)[-self.max_scan_bytes:]
        self.last_output = now
        if self.placeholder in strip_ansi(self.scan_buf):
            if self.detach and self.shared and self.shared():
                return self._detach()
            return self._quit()
        if self.detach and (
                self.busy_placeholder in strip_ansi(self.scan_buf)
                or DEVIN_QUEUED_PLACEHOLDER in strip_ansi(self.scan_buf)):
            return self._detach()
        if len(self.held) > self.max_held_bytes:
            return self._release()
        return []

    def on_tick(self, now: float):
        """Periodic check: end the probe once the redraw has settled, or
        finish a stash once the editor wrapper has delivered the draft; a
        paste that never ends is forwarded raw."""
        if (self.paste_buf is not None
                and now - self.paste_started >= DEVIN_PASTE_TIMEOUT_S):
            raw, self.paste_buf = self.paste_buf, None
            return [("send", raw)] + self.on_tick(now)
        if self.typing:
            if now - self.type_last < DEVIN_PASTE_GAP_S:
                return []
            self.type_last = now
            self.last_key = b""
            return [("send", self.typing.popleft())]
        if self.type_pending:
            if now - self.type_last < DEVIN_PASTE_GAP_S:
                return []
            pending, self.type_pending = self.type_pending, b""
            return self.on_input(pending, now)
        if self.stashing:
            return self._tick_stash(now)
        if not self.probing:
            return []
        if now - self.probe_started >= self.probe_s:
            return self._release()
        if self.last_output and now - self.last_output >= self.quiet_s:
            return self._release()
        return []

    def _tick_stash(self, now):
        if self.stash_cleared:
            quiet = (self.stash_last_output
                     and now - self.stash_last_output >= self.quiet_s)
            if quiet or now - self.stash_cleared >= DEVIN_STASH_SETTLE_S:
                return self._finish_stash()
            return []
        stash_file = os.path.join(self.stash_dir, "stash")
        if os.path.exists(stash_file):
            with open(stash_file, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            os.unlink(stash_file)
            if not text:
                return self._finish_stash()
            self.stash = text
            self.stash_cleared = now
            self.stash_last_output = 0.0
            return [("send", clear_keys(text))]
        if now - self.stash_started >= DEVIN_STASH_TIMEOUT_S:
            try:
                os.unlink(os.path.join(self.stash_dir, "request"))
            except OSError:
                pass
            return self._finish_stash()
        return []

    def _finish_stash(self):
        held, self.stash_held = self.stash_held, b""
        pending, self.stash_pending = self.stash_pending, b""
        self.stashing = False
        self.stash_cleared = 0.0
        self.stash_last_output = 0.0
        actions = [("write", held)] if held else []
        if pending:
            actions.append(("send", pending))
        return actions

    def _quit(self):
        self.probing = False
        self.quit = True
        self.held = b""
        self.scan_buf = b""
        self.pending_input = b""
        return [("quit",)]

    def _detach(self):
        self.probing = False
        held, self.held = self.held, b""
        self.scan_buf = b""
        self.pending_input = b""
        actions = [("write", held)] if held else []
        actions.append(("detach",))
        return actions

    def _release(self):
        self.probing = False
        held, self.held = self.held, b""
        pending, self.pending_input = self.pending_input, b""
        self.scan_buf = b""
        actions = [("write", held)] if held else []
        if pending:
            actions.append(("send", pending))
        return actions


# ── Terminal plumbing ──────────────────────────────────────────────────────

# Conservative cleanup in case suppressed frames contained mode changes:
# reset SGR, show cursor, disable bracketed paste, mouse reporting, focus
# events and any open synchronized-output block (Devin uses the last two
# and its own resets are dropped with the rest of the exit output).
TERMINAL_RESET = (
    b"\x1b[0m\x1b[?25h\x1b[?2004l\x1b[?1000l\x1b[?1002l\x1b[?1003l\x1b[?1006l"
    b"\x1b[?1004l\x1b[?2026l"
)


def _copy_winsize(from_fd, to_fd):
    try:
        ws = fcntl.ioctl(from_fd, termios.TIOCGWINSZ, b"\0" * 8)
        fcntl.ioctl(to_fd, termios.TIOCSWINSZ, ws)
    except OSError:
        pass


def _winsize_meta(fd):
    """{"rows": r, "cols": c} of the PTY, or {} if it cannot be read."""
    try:
        ws = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8)
        rows, cols = struct.unpack("HHHH", ws)[:2]
        return {"rows": rows, "cols": cols}
    except OSError:
        return {}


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


def _tmux_env():
    """Environment for talking to our own tmux server even when the user is
    inside another tmux (a set $TMUX makes `attach-session` refuse)."""
    env = dict(os.environ)
    env.pop("TMUX", None)
    return env


def _pane_session():
    """Name of the tmux session hosting this pane (resolved late: the outer
    renames it once the Devin session id is known)."""
    return subprocess.check_output(
        ["tmux", "display-message", "-p", "-t", os.environ["TMUX_PANE"], "#{session_name}"],
        text=True).strip()


def _session_clients(name):
    """(focused, activity, client_name) per client attached to `name`."""
    out = subprocess.check_output(
        ["tmux", "list-clients", "-t", "=" + name, "-F",
         "#{client_flags}\t#{client_activity}\t#{client_name}"], text=True)
    clients = []
    for line in out.splitlines():
        flags, _, rest = line.partition("\t")
        activity, _, client = rest.partition("\t")
        if client:
            clients.append(("focused" in flags.split(","), int(activity or 0), client))
    return clients


def _pick_client(clients):
    """Fallback when the ← binding has not recorded a client: a focused
    client (focus-events on, terminal reports focus) beats the rest, then
    the most recent activity. tmux does not say which client a key came
    from, so a same-second tie is unresolvable and the last listed wins."""
    return max(clients, key=lambda c: (c[0], c[1]))[2]


def _pressing_client():
    """Client the root-table ← binding recorded for this pane's session ("" if none)."""
    try:
        return subprocess.check_output(
            ["tmux", "show", "-v", "-t", os.environ["TMUX_PANE"], LAST_CLIENT_OPT],
            text=True).strip()
    except (OSError, KeyError, subprocess.SubprocessError):
        return ""


def _detach_target(recorded, clients):
    """Prefer the client the ← binding recorded; fall back to the focus /
    activity guess when it is missing or has already gone."""
    if recorded in {c[2] for c in clients}:
        return recorded
    return _pick_client(clients)


def session_is_shared():
    """True when more than one tmux client is attached to this pane's session."""
    try:
        return len(_session_clients(_pane_session())) > 1
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        return False


def detach_client(dbg=None):
    """Detach the client that pressed ← from the tmux session hosting this
    pane; with a single client that is the whole session. Run from inside
    the pane, `tmux` finds the right server through $TMUX."""
    dbg = dbg or (lambda msg: None)
    try:
        name = _pane_session()
        clients = _session_clients(name)
        if len(clients) > 1:
            client = _detach_target(_pressing_client(), clients)
            subprocess.run(["tmux", "detach-client", "-t", client], check=True)
            dbg(f"DETACHED tmux client {client} from {name}")
        else:
            subprocess.run(["tmux", "detach-client", "-s", name], check=True)
            dbg(f"DETACHED tmux session {name}")
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        dbg(f"DETACH FAILED {exc!r}")


def _write_all(fd, data):
    """os.write until everything is out; a restored stash can exceed one write."""
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def supervise(argv, cwd="", gate=None, debug_log="", child_env=None,
              capture=None):
    """Run `argv` (e.g. ["claude", "attach", <job>] or ["devin", "--resume",
    <sid>]) on a PTY under `gate` (AttachGate by default; DevinGate for
    Devin sessions). `child_env` adds variables to the child's environment;
    `capture` (a StartupCapture) records the session's first seconds.

    Returns the reason the session ended: "bounce" (Claude: left-arrow
    back to the dashboard), "quit" (Devin: left-arrow at an empty idle
    prompt) or "child-exit" (the user left the child some other way).
    A gate "detach" only detaches the tmux client and keeps supervising.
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
        for key, value in (child_env or {}).items():
            os.environ[key] = value
        try:
            os.execvp(argv[0], list(argv))
        except OSError as exc:
            sys.stderr.write(f"sb-agents-attach: cannot run {argv[0]}: {exc}\n")
            os._exit(127)

    if os.isatty(stdout_fd):
        _copy_winsize(stdout_fd, master)
    else:
        _set_default_winsize(master)
    if capture is not None:
        capture.start(
            time.time(), argv=list(argv), cwd=cwd, **_winsize_meta(master),
            term=os.environ.get("TERM", ""),
            term_program=os.environ.get("TERM_PROGRAM", ""),
            child_env=dict(child_env or {}),
        )

    if stdin_tty:
        def _on_winch(signum, frame):
            _copy_winsize(stdout_fd, master)
        signal.signal(signal.SIGWINCH, _on_winch)

    saved_termios = None
    if stdin_tty:
        saved_termios = termios.tcgetattr(stdin_fd)
        tty.setraw(stdin_fd)

    def apply(actions):
        """Perform gate actions; returns "bounce"/"quit" if one asked
        for the session to end, "detach" if the client should be detached
        (the session lives on), else None."""
        ending = None
        for action in actions:
            if action[0] == "write":
                _write_all(stdout_fd, action[1])
            elif action[0] == "send":
                _write_all(master, action[1])
            elif action[0] in ("bounce", "quit", "detach"):
                ending = action[0]
        return ending

    def end_session(how):
        if how == "bounce":
            dbg("BOUNCE -> Esc + SIGTERM")
            # Esc quits the agents view on older claude; current claude
            # ignores it, so do not wait for it - end the child right
            # away (see _terminate / BOUNCE_TERM_GRACE_S).
            os.write(master, b"\x1b")
            _terminate(pid, master, term_wait_s=BOUNCE_TERM_GRACE_S, dbg=dbg)
        else:
            dbg("QUIT -> Ctrl-D")
            # Devin quits cleanly on Ctrl-D at an empty prompt; its exit
            # text is drained (never painted). SIGTERM if it lingers.
            os.write(master, DEVIN_QUIT)
            if _drain_and_wait(pid, master, DEVIN_QUIT_GRACE_S) is None:
                _terminate(pid, master, dbg=dbg)
        dbg("TEARDOWN DONE")

    def gate_state():
        return (f"holding={gate.holding}" if hasattr(gate, "holding")
                else f"probing={gate.probing}")

    reason = "child-exit"
    stdin_open = True
    try:
        while True:
            now = time.time()
            if capture is not None:
                capture.on_tick(now)
            ending = apply(gate.on_tick(now))
            if ending == "detach":
                detach_client(dbg)
            elif ending:
                reason = ending
                end_session(ending)
                break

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
                    if capture is not None:
                        capture.on_input(data, time.time())
                    actions = gate.on_input(data, time.time())
                    dbg(f"IN  {data[:48]!r} {gate_state()}")
                    if actions is None:
                        _write_all(master, data)  # AttachGate: forward as-is
                    else:
                        # DevinGate settles a ← from the screen right here.
                        ending = apply(actions)
                        if ending == "detach":
                            detach_client(dbg)
                        elif ending:
                            reason = ending
                            end_session(ending)
                            break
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
                if capture is not None:
                    capture.on_output(data, time.time())
                actions = gate.on_output(data, time.time())
                if actions != [("write", data)]:
                    dbg(
                        f"OUT len={len(data)} {gate_state()} "
                        f"actions={[(a[0], len(a[1]) if len(a) > 1 else 0) for a in actions]}"
                    )
                ending = apply(actions)
                if ending == "detach":
                    detach_client(dbg)
                elif ending:
                    reason = ending
                    end_session(ending)
                    break

        if reason == "child-exit":
            # Forward anything still held (child died mid-hold) and reap.
            if gate.held:
                os.write(stdout_fd, gate.held)
                gate.held = b""
            if _drain_and_wait(pid, master, 2.0) is None:
                _terminate(pid, master, dbg=dbg)
    finally:
        if capture is not None:
            capture.flush(reason)
        if saved_termios is not None:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_termios)
        if os.isatty(stdout_fd):
            os.write(stdout_fd, TERMINAL_RESET)
        try:
            os.close(master)
        except OSError:
            pass

    return reason


# ── Devin hosted in tmux ───────────────────────────────────────────────────

TMUX_SOCKET = os.environ.get("SB_AGENTS_TMUX_SOCKET") or "sb-agents"
TMUX_CONF = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sb-agents-tmux.conf"
)
# Mirrors sb-agents-tmux.conf; a running server never re-reads the conf.
EXTENDED_KEYS_OPTS = (("extended-keys", "always"), ("extended-keys-format", "csi-u"))
STATUSLINE_SCRIPT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "sb-agents-devin-statusline.py"
)

# No commas: they would split the branches of the #{?...} conditional.
SCROLL_HINT = ("#[fg=yellow]#[bold]↑ scrolled #{scroll_position} lines#[default]  "
               "wheel / PgUp / PgDn scroll · ← or q back to live")


def status_line_format(idx, statusline_cmd):
    """Status line 2 shows the scroll hint while the pane is in copy-mode."""
    if idx == 1:
        return f"#{{?pane_in_mode,{SCROLL_HINT},{statusline_cmd}}}"
    return statusline_cmd


# Session option the root-table ← binding fills with the pressing client.
LAST_CLIENT_OPT = "@sb_last_client"
# tmux cannot tell a pane which client a key came from, but a root-table
# binding runs as that client: record it, then forward the arrow unchanged.
LAST_CLIENT_BIND = ["bind", "-n", "Left", "set", "-F", LAST_CLIENT_OPT,
                    "#{client_name}", "\\;", "send-keys", "Left"]


def _tmux(*args, **kwargs):
    return subprocess.run(
        ["tmux", "-L", TMUX_SOCKET, *args],
        env=_tmux_env(), capture_output=True, text=True, **kwargs,
    )


def _devin_lock_pid(session_id):
    data_dir = os.environ.get("SB_AGENTS_DEVIN_DATA_DIR") or os.path.expanduser(
        "~/.local/share/devin/cli"
    )
    try:
        with open(os.path.join(data_dir, "session_locks", f"{session_id}.lock")) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        return None
    return pid if pid > 0 else None


def _ancestors(pid, max_levels=8):
    for _ in range(max_levels):
        out = subprocess.run(
            ["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True
        ).stdout.strip()
        if not out.isdigit() or int(out) <= 1:
            return
        pid = int(out)
        yield pid


def _owning_session(lock_pid):
    """Our tmux session whose pane process is an ancestor of `lock_pid`."""
    listing = _tmux("list-panes", "-a", "-F", "#{session_name} #{pane_pid}")
    panes = {}
    for line in listing.stdout.splitlines():
        name, _, pane_pid = line.rpartition(" ")
        if pane_pid.isdigit():
            panes[int(pane_pid)] = name
    for ancestor in _ancestors(lock_pid):
        if ancestor in panes:
            return panes[ancestor]
    return None


def _session_name(session_id):
    if not session_id:
        return f"devin-new-{os.getpid()}-{int(time.time())}"
    return "devin-" + session_id.replace(".", "_").replace(":", "_")


def open_in_tmux(session_id, cwd, devin_argv, attach_script=None, debug_log="",
                 attach=True):
    """Attach to (creating or adopting if needed) the tmux session hosting
    this Devin session; returns only when tmux is unavailable or with
    attach=False once the session exists (0 on success, 1 on failure)."""
    if not shutil.which("tmux"):
        if not attach:
            sys.stderr.write("sb-agents-attach: tmux is required to start a "
                             "Devin session detached\n")
            return 1
        supervise(devin_argv, cwd=cwd, gate=DevinGate(), debug_log=debug_log)
        return 0

    attach_script = attach_script or os.path.abspath(__file__)
    name = _session_name(session_id)
    target = "=" + name

    exists = _tmux("has-session", "-t", target).returncode == 0
    if not exists and session_id:
        lock_pid = _devin_lock_pid(session_id)
        owner = _owning_session(lock_pid) if lock_pid else None
        if owner:
            exists = _tmux("rename-session", "-t", "=" + owner, name).returncode == 0
            if not exists:
                name, target = owner, "=" + owner
                exists = True
    if not exists:
        inner = [sys.executable, attach_script, "--devin", "--tmux-detach",
                 "--cwd", cwd]
        if debug_log:
            inner += ["--debug-log", debug_log]
        inner += ["--", *devin_argv]
        size = shutil.get_terminal_size()
        env_args = []
        for key, value in _tmux_env().items():
            if key != "TMUX_PANE" and "=" not in key:
                env_args += ["-e", f"{key}={value}"]
        for opt, val in EXTENDED_KEYS_OPTS:
            _tmux("set-option", "-s", opt, val)
        created = _tmux(
            "-f", TMUX_CONF, "new-session", "-d", "-s", name,
            "-c", cwd or os.getcwd(),
            "-x", str(size.columns), "-y", str(size.lines),
            *env_args, shlex.join(inner),
        )
        if created.returncode != 0:
            sys.stderr.write(f"sb-agents-attach: tmux new-session failed: "
                             f"{created.stderr}\n")
            if not attach:
                return 1
            supervise(devin_argv, cwd=cwd, gate=DevinGate(),
                      debug_log=debug_log)
            return 0

    if not attach:
        return 0
    _tmux("source-file", TMUX_CONF)
    _tmux("set-option", "-g", "status", "2")
    for idx in (0, 1):
        cmd = (f"#({shlex.quote(sys.executable)} {shlex.quote(STATUSLINE_SCRIPT)} "
               f"--line {idx + 1} --socket '#{{socket_path}}' '#{{session_name}}')")
        _tmux("set-option", "-g", f"status-format[{idx}]",
              status_line_format(idx, cmd))
    _tmux(*LAST_CLIENT_BIND)
    os.execvpe(
        "tmux", ["tmux", "-L", TMUX_SOCKET, "attach-session", "-t", target],
        _tmux_env(),
    )


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Everything after a bare `--` is the Devin command line, verbatim.
    devin_argv = None
    if "--" in argv:
        cut = argv.index("--")
        devin_argv, argv = argv[cut + 1:], argv[:cut]

    parser = argparse.ArgumentParser(
        prog="sb-agents-attach",
        usage="%(prog)s <job-id> [--cwd DIR] [--claude-bin BIN]\n"
              "       %(prog)s --devin [--cwd DIR] [--tmux-detach] -- <devin argv…>\n"
              "       %(prog)s --devin-tmux [--detached] [--session-id SID] --cwd DIR -- <devin argv…>",
    )
    parser.add_argument("job_id", nargs="?", default="",
                        help="background job id (claude attach target)")
    parser.add_argument("--devin", action="store_true",
                        help="supervise the Devin command given after --")
    parser.add_argument("--devin-tmux", action="store_true",
                        help="attach to (or create) the tmux session hosting "
                             "the Devin command given after --")
    parser.add_argument("--detached", action="store_true",
                        help="with --devin-tmux: create the tmux session "
                             "hosting the Devin command but do not attach")
    parser.add_argument("--session-id", default="",
                        help="Devin session id (names the tmux session)")
    parser.add_argument("--tmux-detach", action="store_true",
                        help="with --devin: ← at an empty busy prompt detaches "
                             "the tmux client (needs to run inside tmux)")
    parser.add_argument("--cwd", default="", help="working directory for the child")
    parser.add_argument("--claude-bin", default="claude",
                        help="claude binary (overridable for tests)")
    parser.add_argument("--debug-log", default="",
                        help="append gate/IO event log to this file")
    args = parser.parse_args(argv)

    if args.devin_tmux:
        if args.devin or args.job_id or not devin_argv:
            parser.error("--devin-tmux takes no job id or --devin and needs "
                         "the Devin command after --")
        if args.detached:
            return open_in_tmux(args.session_id, args.cwd, devin_argv,
                                debug_log=args.debug_log, attach=False)
        return open_in_tmux(args.session_id, args.cwd, devin_argv,
                            debug_log=args.debug_log)
    if args.detached:
        parser.error("--detached needs --devin-tmux")
    child_env, capture, stash_dir = None, None, None
    if args.devin:
        if args.job_id or not devin_argv:
            parser.error("--devin takes no job id and needs the Devin "
                         "command after -- (e.g. -- devin --resume <id>)")
        in_tmux = bool(os.environ.get("TMUX_PANE") and shutil.which("tmux"))
        can_detach = args.tmux_detach and in_tmux
        if in_tmux and stash_enabled():
            # tests point the root at their scratch dir; real sessions on the
            # same machine hold their own sb-agents-stash-* dirs
            stash_dir = tempfile.mkdtemp(
                prefix="sb-agents-stash-",
                dir=os.environ.get("SB_AGENTS_STASH_ROOT") or None)
            child_env = devin_child_env(stash_dir)
        child, gate = devin_argv, DevinGate(
            detach=bool(can_detach),
            shared=session_is_shared if can_detach else None,
            screen=pane_text if in_tmux else None,
            stash_dir=stash_dir,
            cursor=pane_cursor if in_tmux else None,
            clipboard=clipboard_text,
        )
    else:
        if not args.job_id:
            parser.error("a job id is required (or --devin -- <devin argv…>)")
        child, gate = [args.claude_bin, "attach", args.job_id], AttachGate()
        child_env = claude_child_env()
        cap_dir = capture_dir_from_env()
        if cap_dir:
            capture = StartupCapture(
                cap_dir, f"attach-{args.job_id}",
                record_input=capture_input_from_env(),
            )

    try:
        supervise(child, cwd=args.cwd, gate=gate, debug_log=args.debug_log,
                  child_env=child_env, capture=capture)
    finally:
        if stash_dir:
            shutil.rmtree(stash_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
