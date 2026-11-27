#!/usr/bin/env python3
"""
sb-agents-awake — curses-free "keep the computer awake" backend for the
sb agents dashboard's awake button (left of the top-right clock).

Picks the platform's keep-awake tool, launches it detached for a set time,
and tracks the running process in a small JSON state file so any dash can
show the countdown or turn it off. The dashboard (scripts/sb-agents-dash.py)
imports this file via importlib, the same way it imports sb-agents-jira.py;
nothing here touches curses or the helper.

Tools:
- macOS: `caffeinate -dimsu -t N` (ships with macOS; cannot be installed).
- Linux: `systemd-inhibit --what=idle:sleep ... sleep N` (part of systemd),
  else `elogind-inhibit` (same CLI, non-systemd distros), else
  `gnome-session-inhibit --inhibit idle:suspend ... sleep N`.

Overrides: SB_AGENTS_AWAKE_STATE (state file path), SB_AGENTS_AWAKE_BIN
(tool path; its basename picks the argument style, and an unknown basename
is run as `<bin> <seconds>`, like `sleep`).
"""

import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple, Optional

# ── Constants ───────────────────────────────────────────────────────────────

AWAKE_STATE_FILE = Path.home() / ".claude" / "aiw-agents-awake.json"

# Menu entries, in order: (label, seconds).
MENU_DURATIONS = tuple(
    (f"{h} hour" + ("" if h == 1 else "s"), h * 3600)
    for h in (1, 2, 4, 8, 12, 24, 48)
)

# Custom durations must fall in this range (inclusive).
MIN_SECONDS = 60
MAX_SECONDS = 7 * 24 * 3600

WHY = "Kept awake from the sb agents dashboard"
WHO = "sb agents"

# Linux tools in preference order: (binary, argument style).
LINUX_TOOLS = (
    ("systemd-inhibit", "inhibit"),
    ("elogind-inhibit", "inhibit"),
    ("gnome-session-inhibit", "gnome"),
)

# Package that provides a keep-awake tool, per Linux package manager, with
# the install command (run as root). apk targets Alpine, which has no systemd.
PACKAGE_MANAGERS = (
    ("apt-get", "systemd", ["apt-get", "install", "-y", "systemd"]),
    ("dnf", "systemd", ["dnf", "install", "-y", "systemd"]),
    ("pacman", "systemd", ["pacman", "-S", "--noconfirm", "systemd"]),
    ("zypper", "systemd", ["zypper", "--non-interactive", "install", "systemd"]),
    ("apk", "elogind", ["apk", "add", "elogind"]),
)

INSTALL_TIMEOUT = 600


class AwakeError(Exception):
    """A keep-awake action could not be done; the message says why."""


class Tool(NamedTuple):
    """A keep-awake binary found on this machine."""
    name: str   # basename, e.g. "caffeinate"
    path: str   # absolute path
    kind: str   # argument style: caffeinate | inhibit | gnome | generic


class InstallPlan(NamedTuple):
    """
    How the keep-awake tool could be installed here:
    - installable: an install command exists for this machine;
    - command: argv to run (already prefixed with sudo when not root);
    - hint: one line for the user (the exact shell command, or why not).
    """
    installable: bool
    command: Optional[list]
    hint: str


# ── Paths ───────────────────────────────────────────────────────────────────


def state_path():
    """The state file, honouring SB_AGENTS_AWAKE_STATE."""
    override = os.environ.get("SB_AGENTS_AWAKE_STATE")
    return Path(override).expanduser() if override else AWAKE_STATE_FILE


def _platform():
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform


# ── Tool selection ──────────────────────────────────────────────────────────


def _kind_for(name):
    if name == "caffeinate":
        return "caffeinate"
    if name in ("systemd-inhibit", "elogind-inhibit"):
        return "inhibit"
    if name == "gnome-session-inhibit":
        return "gnome"
    return "generic"


def find_tool(platform=None, which=None):
    """
    The keep-awake tool for this machine, or None when none is on PATH.
    SB_AGENTS_AWAKE_BIN wins when set (returned even if not executable, so
    start() reports the real error). `platform` / `which` are for tests.
    """
    which = which or shutil.which
    override = os.environ.get("SB_AGENTS_AWAKE_BIN")
    if override:
        path = which(override) or override
        name = os.path.basename(path)
        return Tool(name, path, _kind_for(name))
    plat = platform or _platform()
    if plat == "darwin":
        path = which("caffeinate")
        return Tool("caffeinate", path, "caffeinate") if path else None
    if plat == "linux":
        for name, kind in LINUX_TOOLS:
            path = which(name)
            if path:
                return Tool(name, path, kind)
    return None


def tool_argv(tool, seconds):
    """The argv that holds the machine awake for `seconds` with `tool`."""
    n = str(int(seconds))
    if tool.kind == "caffeinate":
        return [tool.path, "-dimsu", "-t", n]
    if tool.kind == "inhibit":
        return [
            tool.path, "--what=idle:sleep", f"--who={WHO}", f"--why={WHY}",
            "--mode=block", "sleep", n,
        ]
    if tool.kind == "gnome":
        return [
            tool.path, "--inhibit", "idle:suspend", "--reason", WHY,
            "--app-id", "sb-agents", "sleep", n,
        ]
    return [tool.path, n]


# ── Install ─────────────────────────────────────────────────────────────────


def _is_root():
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


def install_plan(platform=None, which=None, is_root=None):
    """
    Work out how the tool would be installed, without running anything.
    macOS: caffeinate is part of the OS, so there is nothing to install.
    Linux: the first package manager found (apt-get, dnf, pacman, zypper,
    apk) installs the package that provides an inhibit tool.
    """
    which = which or shutil.which
    plat = platform or _platform()
    root = _is_root() if is_root is None else is_root
    if plat == "darwin":
        return InstallPlan(
            False, None,
            "caffeinate ships with macOS and cannot be installed; "
            "check /usr/bin/caffeinate exists and PATH includes /usr/bin",
        )
    if plat != "linux":
        return InstallPlan(False, None, f"No keep-awake tool known for {plat}")
    for mgr, _pkg, argv in PACKAGE_MANAGERS:
        if which(mgr):
            cmd = list(argv) if root else ["sudo"] + list(argv)
            return InstallPlan(True, cmd, " ".join(cmd))
    return InstallPlan(
        False, None,
        "No supported package manager found (apt-get, dnf, pacman, zypper, "
        "apk); install systemd or elogind to get an inhibit tool",
    )


def install_hint(platform=None, which=None, is_root=None):
    """One line telling the user how to get the tool (or why they can't)."""
    return install_plan(platform, which, is_root).hint


def _sudo_works(run):
    try:
        return run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install_tool(platform=None, which=None, is_root=None, run=None):
    """
    Try to install the keep-awake tool. Only call this from the explicit
    first-run flow (the user said yes). Records `install_checked` whatever
    happens, so it is attempted at most once per machine.

    Uses `sudo -n` only when passwordless sudo works; otherwise nothing runs
    and the result carries the exact command for the user. Returns
    {"ok": bool, "ran": bool, "message": str, "command": str | None}.
    """
    run = run or subprocess.run
    plan = install_plan(platform, which, is_root)
    mark_install_checked()
    if not plan.installable:
        return {"ok": False, "ran": False, "message": plan.hint, "command": None}
    cmd = plan.command
    if cmd[0] == "sudo":
        if not _sudo_works(run):
            return {
                "ok": False, "ran": False, "command": plan.hint,
                "message": f"Needs a password; run it yourself: {plan.hint}",
            }
        cmd = ["sudo", "-n"] + cmd[1:]
    try:
        proc = run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                   text=True, timeout=INSTALL_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "ran": True, "command": plan.hint,
                "message": f"Install failed: {exc}"}
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-1:]
        why = tail[0] if tail else f"exit {proc.returncode}"
        return {"ok": False, "ran": True, "command": plan.hint,
                "message": f"Install failed: {why}"}
    found = find_tool(platform, which)
    if not found:
        return {"ok": False, "ran": True, "command": plan.hint,
                "message": "Installed, but no keep-awake tool is on PATH yet"}
    return {"ok": True, "ran": True, "command": plan.hint,
            "message": f"Installed {found.name}"}


def first_run_check(platform=None, which=None, is_root=None):
    """
    What the dash's first-run flow should do. Never installs anything.
    Returns {"needed": bool, "tool": Tool | None, "plan": InstallPlan | None}:
    - needed False: the check already ran once, or the tool is present (in
      which case this records install_checked so it never asks again);
    - needed True: the tool is missing; `plan` says whether to offer an
      install (installable) or just show `plan.hint`.
    """
    if load_state().get("install_checked"):
        return {"needed": False, "tool": None, "plan": None}
    tool = find_tool(platform, which)
    if tool:
        mark_install_checked()
        return {"needed": False, "tool": tool, "plan": None}
    return {"needed": True, "tool": None,
            "plan": install_plan(platform, which, is_root)}


def mark_install_checked():
    """Record that the first-run tool check / install offer has happened."""
    state = load_state()
    if state.get("install_checked"):
        return
    state["install_checked"] = True
    state["install_checked_at"] = time.time()
    save_state(state)


# ── State file ──────────────────────────────────────────────────────────────


def load_state():
    """The state dict ({} when missing or unreadable)."""
    try:
        with open(state_path()) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state):
    """Write the state atomically (temp file in the same dir + rename)."""
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".awake-", suffix=".json",
                               dir=str(path.parent))
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _set_active(active):
    state = load_state()
    if active:
        state["active"] = active
    else:
        state.pop("active", None)
    save_state(state)


# ── Process checks ──────────────────────────────────────────────────────────


# Tools this process launched, by pid. Holding the Popen keeps it from
# warning on garbage collection; _reap polls it so exits are noticed.
_CHILDREN = {}


def _reap(pid):
    """Reap `pid` if it is our exited child, so it does not linger as a
    zombie that still answers kill(pid, 0)."""
    proc = _CHILDREN.get(pid)
    if proc is not None:
        if proc.poll() is None:
            return False
        _CHILDREN.pop(pid, None)
        return True
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == pid
    except (ChildProcessError, OSError):
        return False


def _process_args(pid):
    """
    The command line of `pid`: '' when it is gone or a zombie, None when it
    cannot be read here (no /proc and `ps` will not run, e.g. in a sandbox).
    """
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except FileNotFoundError:
        if os.path.isdir("/proc/self"):
            return ""
    except OSError:
        pass
    try:
        out = subprocess.run(
            ["ps", "-p", str(pid), "-o", "stat=", "-o", "command="],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    line = out.stdout.strip()
    if not line or line.split()[0].startswith("Z"):
        return ""
    return line.split(None, 1)[1] if " " in line else ""


def pid_matches(pid, tool_name):
    """
    True when `pid` is alive and its command line names `tool_name`. When
    the command line cannot be read, a live pid is trusted: the record is
    ours and short-lived, so pid reuse inside its window is unlikely.
    """
    if not isinstance(pid, int) or pid <= 0 or not tool_name:
        return False
    if _reap(pid):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    args = _process_args(pid)
    return True if args is None else tool_name in args


# ── Public API ──────────────────────────────────────────────────────────────


def status(now=None):
    """
    The current keep-awake state. Returns {"active": False} when idle, else
    {"active": True, "remaining": secs, "ends_at", "started_at", "seconds",
    "pid", "tool"}. A recorded process that has ended, been replaced by an
    unrelated pid, or run past its end time is cleared from the state file.
    """
    now = time.time() if now is None else now
    active = load_state().get("active")
    if not isinstance(active, dict):
        return {"active": False}
    ends_at = active.get("ends_at") or 0
    alive = pid_matches(active.get("pid"), active.get("tool"))
    if not alive or ends_at <= now:
        if alive:
            _kill(active.get("pid"))
        _set_active(None)
        return {"active": False}
    out = dict(active)
    out["active"] = True
    out["remaining"] = max(0, int(math.ceil(ends_at - now)))
    return out


def _kill(pid):
    """SIGTERM the tool's whole session (it leads its own process group,
    so an inhibitor's `sleep` child goes too)."""
    try:
        if os.getpgid(pid) == pid:
            os.killpg(pid, signal.SIGTERM)
        else:
            os.kill(pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        return
    for _ in range(20):
        if _reap(pid):
            return
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(0.05)


def stop():
    """Turn keep-awake off. Returns True when a running tool was stopped."""
    active = load_state().get("active")
    if not isinstance(active, dict):
        return False
    pid = active.get("pid")
    was_running = pid_matches(pid, active.get("tool"))
    if was_running:
        _kill(pid)
    _set_active(None)
    return was_running


def start(seconds, now=None):
    """
    Keep the machine awake for `seconds` (MIN_SECONDS..MAX_SECONDS). Any
    keep-awake already running is replaced. The tool runs detached in its
    own session, so it outlives the dash. Returns status().
    Raises AwakeError when the duration is out of range, no tool is found,
    or the tool fails to launch.
    """
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        raise AwakeError(f"Not a duration: {seconds!r}")
    if not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise AwakeError(
            f"Duration must be between {format_remaining(MIN_SECONDS)} "
            f"and {format_remaining(MAX_SECONDS)}"
        )
    tool = find_tool()
    if not tool:
        raise AwakeError(f"No keep-awake tool found. {install_hint()}")
    stop()
    try:
        proc = subprocess.Popen(
            tool_argv(tool, seconds),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True,
        )
    except OSError as exc:
        raise AwakeError(f"Could not start {tool.name}: {exc}")
    _CHILDREN[proc.pid] = proc
    started = time.time() if now is None else now
    _set_active({
        "pid": proc.pid,
        "started_at": started,
        "ends_at": started + seconds,
        "seconds": seconds,
        "tool": tool.name,
    })
    return status(now=started)


# ── Durations ───────────────────────────────────────────────────────────────

_UNIT_SECS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
_PART_RE = re.compile(r"(\d+(?:\.\d+)?|\.\d+)\s*([dhms])")


def parse_duration(text):
    """
    Seconds for a duration typed by the user. Accepts `90m`, `3h`, `1.5h`,
    `2h30m`, `1h 30m`, `45s`, `2d`, and a bare number meaning hours (`4`,
    `0.5`). Case and spaces are ignored. Raises ValueError (message fit for
    the UI) on junk or outside MIN_SECONDS..MAX_SECONDS.
    """
    raw = (text or "").strip().lower().replace(" ", "")
    if not raw:
        raise ValueError("Enter a duration, e.g. 90m, 3h, 2h30m")
    if re.fullmatch(r"\d+(?:\.\d+)?|\.\d+", raw):
        total = float(raw) * 3600
    else:
        pos, total, seen = 0, 0.0, set()
        for m in _PART_RE.finditer(raw):
            if m.start() != pos or m.group(2) in seen:
                break
            seen.add(m.group(2))
            total += float(m.group(1)) * _UNIT_SECS[m.group(2)]
            pos = m.end()
        if pos != len(raw) or not seen:
            raise ValueError(
                f"Not a duration: {text.strip()!r} (try 90m, 3h, 1.5h, 2h30m)"
            )
    seconds = int(round(total))
    if seconds < MIN_SECONDS:
        raise ValueError(f"Too short: minimum is {format_remaining(MIN_SECONDS)}")
    if seconds > MAX_SECONDS:
        raise ValueError(f"Too long: maximum is {format_remaining(MAX_SECONDS)}")
    return seconds


def format_remaining(seconds):
    """
    Short countdown text: `45s` under a minute, `12m` under an hour,
    `3h12m` (minutes zero-padded) from an hour up, `2d03h` from a day up.
    Partial minutes round up, so an active countdown never shows `0m`.
    """
    seconds = max(0, int(math.ceil(seconds)))
    if seconds < 60:
        return f"{seconds}s"
    mins = int(math.ceil(seconds / 60))
    if mins < 60:
        return f"{mins}m"
    hours, mins = divmod(mins, 60)
    if hours < 24:
        return f"{hours}h{mins:02d}m"
    days, hours = divmod(hours, 24)
    return f"{days}d{hours:02d}h"
