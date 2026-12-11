#!/usr/bin/env python3
"""
sb-agents-panel — tmux host and side panel for the `./sb agents` dashboard.

Curses-free. The dashboard runs in the left pane of a tmux window on its own
server (socket `sb-agents-ui`, `SB_AGENTS_PANEL_SOCKET` overrides it); a job
opened from it runs in a right-hand pane beside it. tmux does the terminal
emulation, the draggable divider, click-to-focus, focus events and zoom.

Plan: docs/todos/todo-agents-job-panel.md.

Pieces:
  - should_host / in_host / host_argv: whether and how `scripts/sb-agents dash`
    starts the dashboard inside the host.
  - Pure width maths: can_split, default_width, clamp_width, restore_width,
    width_pref.
  - tmux calls: state, open_panel, close_panel, focus, zoom, zoom_active,
    resize, reset_width, set_title, set_shift_tab. Each takes `runner=` (default
    subprocess.run) and `env=` (default os.environ) so tests can fake tmux.
    None of them raises: a failed or timed-out tmux call returns a neutral
    value (None / False).

CLI:
  sb-agents-panel.py host -- <cmd…>   exec tmux with <cmd…> as the dashboard
                                       pane's program; exit 3 when not hosting
  sb-agents-panel.py state [--json]   print the panel state
  sb-agents-panel.py open|close|focus|zoom|resize|reset-width|title|shift-tab
                                       thin wrappers over the functions above
  Every subcommand but `host` takes `--pane <id>`: a pane in the dashboard's
  window (default $TMUX_PANE). tmux key bindings pass it as #{pane_id}.

Env:
  SB_AGENTS_PANEL         1 = on, 0 = off (always wins); unset = PANEL_DEFAULT_ON
  SB_AGENTS_PANEL_SOCKET  tmux socket name (-L) for the host server
  SB_AGENTS_PANEL_HOST    set to 1 inside the host (no nesting)
  SB_AGENTS_PANEL_SESSION the host session's name (dash-<pid>)
  SB_AGENTS_PANEL_TMUX    tmux binary (default: tmux on PATH)
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple, Optional

# On by default since the last chain step checked the feature (see the plan's
# "Rollout"); SB_AGENTS_PANEL=0 turns it off. scripts/sb-agents greps this
# line, so keep its exact shape.
PANEL_DEFAULT_ON = True

DEFAULT_SOCKET = "sb-agents-ui"
CONF_FILE = Path(__file__).resolve().parent / "sb-agents-panel.conf"
SCRIPT_FILE = Path(__file__).resolve()
MIN_TMUX = (3, 2)
TMUX_TIMEOUT = 2.0

MIN_DASH_COLS = 60
MIN_PANEL_COLS = 60
DEFAULT_PANEL_FRACTION = 0.6

# Pane options. Titles live in a user option, not #{pane_title}, because
# Claude Code sets the terminal title and would overwrite it.
OPT_JOB = "@sb_panel_job"
OPT_TITLE = "@sb_panel_title"
OPT_SPLIT_COLS = "@sb_panel_split_cols"
OPT_SHIFT_TAB = "@sb_panel_shift_tab"
OPT_WHEEL_KEYS = "@sb_panel_wheel_keys"
DASH_TITLE = "Dashboard"

# `host` exit code meaning "not hosting, run the dashboard as usual".
EXIT_NOT_HOSTING = 3

# Variables not copied into the host session: tmux sets its own.
_ENV_SKIP = {
    "TMUX", "TMUX_PANE", "TERM", "TERM_PROGRAM", "TERM_PROGRAM_VERSION",
    "COLUMNS", "LINES", "SHLVL", "_", "OLDPWD",
}
_PLAIN_MODES = ("--render", "--render-json")


class PanelState(NamedTuple):
    window_cols: int
    dash_pane: str
    dash_cols: int
    dash_active: bool
    panel_pane: Optional[str]
    panel_job: Optional[str]
    panel_cols: int
    zoomed: bool

    def to_dict(self):
        return self._asdict()


# ─── Enablement ─────────────────────────────────────────────────────────────


def panel_enabled(env=None):
    env = os.environ if env is None else env
    val = (env.get("SB_AGENTS_PANEL") or "").strip().lower()
    if val in ("0", "false", "no", "off"):
        return False
    if val in ("1", "true", "yes", "on"):
        return True
    return PANEL_DEFAULT_ON


def in_host(env=None):
    """True inside the host's dashboard pane."""
    env = os.environ if env is None else env
    return env.get("SB_AGENTS_PANEL_HOST") == "1" and bool(env.get("TMUX_PANE"))


def tmux_bin(env=None):
    env = os.environ if env is None else env
    return env.get("SB_AGENTS_PANEL_TMUX") or shutil.which("tmux", path=env.get("PATH"))


def socket_name(env=None):
    env = os.environ if env is None else env
    return env.get("SB_AGENTS_PANEL_SOCKET") or DEFAULT_SOCKET


def parse_tmux_version(text):
    """'tmux 3.8' / 'tmux 3.3a' / 'tmux next-3.6' → (3, 8); None if unparsable."""
    m = re.search(r"(\d+)\.(\d+)", text or "")
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)))


def _version_cache_file():
    return Path(tempfile.gettempdir()) / f"sb-agents-panel-tmux-{os.getuid()}.json"


def tmux_version(binary, runner=subprocess.run):
    """Version of `binary`, cached by path / size / mtime so a normal start
    does not spawn `tmux -V`."""
    try:
        st = os.stat(binary)
        key = f"{os.path.realpath(binary)}:{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return None
    cache = _version_cache_file()
    try:
        data = json.loads(cache.read_text())
        if data.get("key") == key and data.get("version"):
            return tuple(data["version"])
    except (OSError, ValueError, TypeError):
        pass
    try:
        out = runner([binary, "-V"], capture_output=True, text=True, timeout=TMUX_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    ver = parse_tmux_version(getattr(out, "stdout", "") or "")
    if ver:
        try:
            cache.write_text(json.dumps({"key": key, "version": list(ver)}))
        except OSError:
            pass
    return ver


def should_host(argv, env=None, isatty=None, runner=subprocess.run):
    """Whether `sb-agents dash <argv>` should start inside the host."""
    env = os.environ if env is None else env
    if not panel_enabled(env):
        return False
    if env.get("SB_AGENTS_PANEL_HOST"):
        return False
    if any(a in _PLAIN_MODES or a.split("=", 1)[0] in _PLAIN_MODES for a in argv):
        return False
    if isatty is None:
        isatty = sys.stdin.isatty() and sys.stdout.isatty()
    if not isatty:
        return False
    binary = tmux_bin(env)
    if not binary:
        return False
    ver = tmux_version(binary, runner=runner)
    return bool(ver) and ver >= MIN_TMUX


def terminal_types():
    """(default-terminal for job panes, TERM for the dashboard pane).

    Job panes get tmux-256color when this python's curses knows it, else
    screen-256color. The dashboard pane needs a terminfo entry that names the
    modified-arrow keys tmux sends (xterm style, ESC[1;2A …): macOS's system
    ncurses 5.4 has a tmux-256color without them (no kri / kRIT3 / kUP5), so
    Shift-, Alt- and Ctrl-arrows would reach the dashboard as raw escapes.
    Then the dashboard pane runs with TERM=xterm-256color instead."""
    try:
        import curses

        curses.setupterm("tmux-256color", sys.__stdout__.fileno())
    except Exception:
        return "screen-256color", "xterm-256color"
    try:
        has_mods = bool(curses.tigetstr("kri")) and bool(curses.tigetstr("kRIT3"))
    except Exception:
        has_mods = False
    return "tmux-256color", ("tmux-256color" if has_mods else "xterm-256color")


def copy_command(which=shutil.which):
    for cmd in ("pbcopy", "wl-copy"):
        if which(cmd):
            return cmd
    if which("xclip"):
        return "xclip -selection clipboard"
    return ""


def session_name(pid=None):
    return f"dash-{os.getpid() if pid is None else pid}"


def host_argv(dash_cmd, env=None, pid=None, cwd=None, term=None, dash_term=None,
              copy_cmd=None):
    """argv that starts the host server (if needed) and a new session whose
    one pane runs `dash_cmd` with SB_AGENTS_PANEL_HOST=1. The conf is sourced
    on every start because a running server does not re-read it. `term` is
    tmux's default-terminal, `dash_term` the dashboard pane's TERM when it
    must differ (see terminal_types)."""
    env = os.environ if env is None else env
    sock = socket_name(env)
    name = session_name(pid)
    if term is None:
        term, probed = terminal_types()
        dash_term = dash_term or probed
    dash_term = dash_term or term
    copy_cmd = copy_command() if copy_cmd is None else copy_cmd
    conf = str(CONF_FILE)
    argv = [tmux_bin(env) or "tmux", "-L", sock, "-f", conf]
    argv += ["source-file", "-q", conf, ";"]
    argv += ["set", "-g", "default-terminal", term, ";"]
    argv += ["set", "-s", "@sb_panel_py", shlex.join([sys.executable, str(SCRIPT_FILE)]), ";"]
    # Narrowest window that splits (can_split); the conf's C-S-Down and the
    # title chip read it so a narrow window never un-zooms into a sliver.
    argv += ["set", "-g", OPT_SPLIT_COLS, str(MIN_DASH_COLS + 1 + MIN_PANEL_COLS), ";"]
    if copy_cmd:
        argv += ["set", "-s", "copy-command", copy_cmd, ";"]
    argv += ["new-session", "-s", name, "-c", cwd or os.getcwd()]
    pane_env = {k: v for k, v in env.items() if k not in _ENV_SKIP and "=" not in k}
    pane_env.update({
        "SB_AGENTS_PANEL_HOST": "1",
        "SB_AGENTS_PANEL_SOCKET": sock,
        "SB_AGENTS_PANEL_SESSION": name,
    })
    for k in sorted(pane_env):
        argv += ["-e", f"{k}={pane_env[k]}"]
    argv += ["--"]
    if dash_term != term:
        argv += ["/usr/bin/env", f"TERM={dash_term}"]
    argv += list(dash_cmd)
    # Title of the dashboard pane, read by the border format.
    argv += [";", "set", "-p", OPT_TITLE, DASH_TITLE]
    if env.get("NO_COLOR"):
        argv += no_color_styles()
    return argv


def no_color_styles():
    """Window options that drop the conf's colour cue (accent border, faded
    inactive pane) under NO_COLOR. The title chips (● / ○, reverse) and the
    dashboard's selector still tell the active pane."""
    return [";", "set", "-w", "pane-border-style", "default",
            ";", "set", "-w", "pane-active-border-style", "bold",
            ";", "set", "-w", "window-style", "default",
            ";", "set", "-w", "window-active-style", "default"]


# ─── Width maths (pure) ─────────────────────────────────────────────────────


def can_split(window_cols):
    """A divider column plus two panes of at least the minimum width."""
    return window_cols >= MIN_DASH_COLS + 1 + MIN_PANEL_COLS


def clamp_width(cols, window_cols):
    """Panel width kept so both panes stay at least their minimum."""
    hi = window_cols - 1 - MIN_DASH_COLS
    lo = MIN_PANEL_COLS
    if hi < lo:
        return max(1, hi)
    return max(lo, min(int(cols), hi))


def default_width(window_cols):
    return clamp_width(round(window_cols * DEFAULT_PANEL_FRACTION), window_cols)


def width_pref(panel_cols, window_cols):
    return {"cols": int(panel_cols), "of": int(window_cols)}


def restore_width(pref, window_cols):
    """Panel width for this window from a saved {"cols": N, "of": W}: the same
    columns in a window of the same width, scaled by the ratio otherwise."""
    try:
        cols = int(pref["cols"])
        of = int(pref["of"])
    except (TypeError, KeyError, ValueError):
        return default_width(window_cols)
    if cols <= 0 or of <= 0:
        return default_width(window_cols)
    if of != window_cols:
        cols = round(cols * window_cols / of)
    return clamp_width(cols, window_cols)


# ─── tmux calls ─────────────────────────────────────────────────────────────


def _tmux_base(env):
    binary = tmux_bin(env) or "tmux"
    if env.get("SB_AGENTS_PANEL_SOCKET"):
        return [binary, "-L", env["SB_AGENTS_PANEL_SOCKET"]]
    tmux_var = env.get("TMUX", "")
    if tmux_var:
        return [binary, "-S", tmux_var.split(",", 1)[0]]
    return [binary, "-L", DEFAULT_SOCKET]


def _tmux(args, runner, env):
    """Run one tmux command list; stdout on success, None on any failure."""
    try:
        out = runner(_tmux_base(env) + list(args), capture_output=True, text=True,
                     timeout=TMUX_TIMEOUT)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if getattr(out, "returncode", 1) != 0:
        return None
    return getattr(out, "stdout", "") or ""


def _target(env, pane=None):
    return pane or env.get("TMUX_PANE") or ""


_STATE_FMT = "\t".join([
    "#{pane_id}", "#{pane_width}", "#{pane_active}", "#{window_width}",
    "#{window_zoomed_flag}", "#{" + OPT_JOB + "}",
])


def parse_state(text, dash_pane):
    """PanelState from `list-panes -F _STATE_FMT` output."""
    panes = []
    for line in (text or "").splitlines():
        parts = line.split("\t")
        if len(parts) < 6:
            continue
        pid, width, active, wcols, zoomed, job = parts[:6]
        try:
            panes.append((pid, int(width), active == "1", int(wcols), zoomed == "1", job))
        except ValueError:
            continue
    if not panes:
        return None
    window_cols = panes[0][3]
    zoomed = panes[0][4]
    # The panel is the pane tagged with a job. The dashboard is the pane we
    # were given, unless that is the panel (a key binding passes whichever
    # pane it fired in): then it is the untagged one.
    panel = next((p for p in panes if p[5]), None)
    dash = next((p for p in panes if p[0] == dash_pane and p is not panel), None)
    if dash is None:
        dash = next((p for p in panes if p is not panel), panes[0])
    return PanelState(
        window_cols=window_cols,
        dash_pane=dash[0],
        dash_cols=dash[1],
        dash_active=dash[2],
        panel_pane=panel[0] if panel else None,
        panel_job=panel[5] if panel else None,
        panel_cols=panel[1] if panel else 0,
        zoomed=zoomed,
    )


def state(runner=subprocess.run, env=None, pane=None):
    """The window's panel state from one `list-panes` call; None outside the host."""
    env = os.environ if env is None else env
    target = _target(env, pane)
    if not target or not (pane or in_host(env)):
        return None
    out = _tmux(["list-panes", "-t", target, "-F", _STATE_FMT], runner, env)
    if out is None:
        return None
    return parse_state(out, target)


def _border(on, target):
    return ["set", "-w", "-t", target, "pane-border-status", "top" if on else "off"]


def open_panel(cmd, cwd, job_id, title, width, full=False,
               runner=subprocess.run, env=None, pane=None):
    """Show `cmd` (argv list) in the panel and focus it. Splits beside the
    dashboard pane at `width` columns, or swaps the job in place (same width)
    when a panel is already open. Returns the panel's pane id, or None."""
    env = os.environ if env is None else env
    st = state(runner, env, pane)
    if st is None:
        return None
    cmd = list(cmd)
    if st.panel_pane:
        pid = st.panel_pane
        if _tmux(["respawn-pane", "-k", "-t", pid, "-c", cwd, "--", *cmd], runner, env) is None:
            return None
    else:
        width = clamp_width(width, st.window_cols)
        out = _tmux(["split-window", "-h", "-l", str(width), "-t", st.dash_pane, "-c", cwd,
                     "-P", "-F", "#{pane_id}", "--", *cmd], runner, env)
        pid = (out or "").strip()
        if not pid:
            return None
    seq = ["set", "-p", "-t", pid, OPT_JOB, str(job_id), ";",
           "set", "-p", "-t", pid, OPT_TITLE, title or str(job_id), ";",
           *_border(True, pid), ";",
           "select-pane", "-t", pid]
    if full and not st.zoomed:
        seq += [";", "resize-pane", "-Z", "-t", pid]
    elif not full and st.zoomed:
        seq += [";", "resize-pane", "-Z", "-t", pid]
    _tmux(seq, runner, env)
    return pid


def close_panel(runner=subprocess.run, env=None, pane=None):
    env = os.environ if env is None else env
    st = state(runner, env, pane)
    if st is None or not st.panel_pane:
        return False
    ok = _tmux(["kill-pane", "-t", st.panel_pane], runner, env) is not None
    _tmux(_border(False, st.dash_pane), runner, env)
    return ok


def focus(which, runner=subprocess.run, env=None, pane=None):
    """Activate "dash", "panel" or "other" (whichever is not active)."""
    env = os.environ if env is None else env
    st = state(runner, env, pane)
    if st is None:
        return False
    if which == "other":
        which = "panel" if st.dash_active else "dash"
    if which == "panel":
        if not st.panel_pane:
            return False
        target = st.panel_pane
    elif which == "dash":
        target = st.dash_pane
    else:
        return False
    return _tmux(["select-pane", "-t", target], runner, env) is not None


def zoom(mode, runner=subprocess.run, env=None, pane=None):
    """Panel full screen: "on", "off" or "toggle". Zooming in focuses the
    panel; zooming out leaves the focus where it is."""
    env = os.environ if env is None else env
    st = state(runner, env, pane)
    if st is None or not st.panel_pane:
        return False
    want = (not st.zoomed) if mode == "toggle" else (mode == "on")
    if want == st.zoomed:
        return True
    seq = ["resize-pane", "-Z", "-t", st.panel_pane]
    if want:
        seq = ["select-pane", "-t", st.panel_pane, ";", *seq]
    return _tmux(seq, runner, env) is not None


def zoom_active(runner=subprocess.run, env=None, pane=None):
    """Zoom whichever pane is active, so a window too narrow to split shows
    one pane at a time. Hopping to the other pane leaves zoom, and the
    dashboard calls this again for the newly active one."""
    env = os.environ if env is None else env
    st = state(runner, env, pane)
    if st is None or not st.panel_pane or st.zoomed:
        return False
    target = st.dash_pane if st.dash_active else st.panel_pane
    return _tmux(["resize-pane", "-Z", "-t", target], runner, env) is not None


def _set_width(st, cols, runner, env):
    cols = clamp_width(cols, st.window_cols)
    return _tmux(["resize-pane", "-t", st.panel_pane, "-x", str(cols)], runner, env) is not None


def resize(delta_cols, runner=subprocess.run, env=None, pane=None):
    """Panel wider (positive) or narrower (negative) by `delta_cols`."""
    env = os.environ if env is None else env
    st = state(runner, env, pane)
    if st is None or not st.panel_pane or st.zoomed:
        return False
    return _set_width(st, st.panel_cols + int(delta_cols), runner, env)


def reset_width(runner=subprocess.run, env=None, pane=None):
    env = os.environ if env is None else env
    st = state(runner, env, pane)
    if st is None or not st.panel_pane or st.zoomed:
        return False
    return _set_width(st, default_width(st.window_cols), runner, env)


def set_title(text, runner=subprocess.run, env=None, pane=None):
    env = os.environ if env is None else env
    st = state(runner, env, pane)
    if st is None or not st.panel_pane:
        return False
    return _tmux(["set", "-p", "-t", st.panel_pane, OPT_TITLE, text], runner, env) is not None


def set_shift_tab(enabled, runner=subprocess.run, env=None, pane=None):
    """Whether Shift-Tab switches panels in this window (the conf's BTab
    binding reads the window option; Ctrl-Shift-←/→ always do)."""
    env = os.environ if env is None else env
    target = _target(env, pane)
    if not target:
        return False
    val = "1" if enabled else "0"
    return _tmux(["set", "-w", "-t", target, OPT_SHIFT_TAB, val], runner, env) is not None


def set_wheel_keys(enabled, runner=subprocess.run, env=None, pane=None):
    """Whether the wheel over this pane types ↑/↓ while its program has the
    mouse off (the conf's wheel bindings read the pane option). The `?` help
    turns it on while it is open: it gives up the mouse so a drag selects
    text, and without this the wheel would do nothing there."""
    env = os.environ if env is None else env
    target = _target(env, pane)
    if not target:
        return False
    val = "1" if enabled else "0"
    return _tmux(["set", "-p", "-t", target, OPT_WHEEL_KEYS, val], runner, env) is not None


def refresh_conf(runner=subprocess.run, env=None, pane=None):
    """Apply the conf again and switch this pane's wheel keys off. The
    dashboard calls it at start: one restarted in place (the "new code" chip)
    runs in a server that last read the conf when some dashboard was started
    from a shell, so bindings its new code relies on could be missing; and a
    run that died inside the ? help left the wheel typing arrows."""
    env = os.environ if env is None else env
    target = _target(env, pane)
    if not target:
        return False
    return _tmux(["source-file", "-q", str(CONF_FILE), ";",
                  "set", "-p", "-t", target, OPT_WHEEL_KEYS, "0"], runner, env) is not None


# ─── CLI ────────────────────────────────────────────────────────────────────


def _cmd_host(cmd):
    if not cmd:
        print("usage: sb-agents-panel.py host -- <cmd…>", file=sys.stderr)
        return 2
    try:
        if not should_host(cmd[2:] if cmd[1:2] == ["dash"] else cmd[1:]):
            return EXIT_NOT_HOSTING
        argv = host_argv(cmd)
    except Exception as e:  # never block the dashboard from starting
        print(f"sb-agents-panel: {e}", file=sys.stderr)
        return EXIT_NOT_HOSTING
    try:
        os.execv(argv[0], argv)
    except OSError as e:
        print(f"sb-agents-panel: cannot start tmux: {e}", file=sys.stderr)
        return EXIT_NOT_HOSTING
    return 0  # not reached


def main(argv=None):
    import argparse

    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "host":
        rest = argv[1:]
        if rest and rest[0] == "--":
            rest = rest[1:]
        return _cmd_host(rest)

    p = argparse.ArgumentParser(prog="sb-agents-panel.py")
    p.add_argument("--pane", default=None, help="a pane in the dashboard's window")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("state")
    s.add_argument("--json", action="store_true")
    o = sub.add_parser("open")
    o.add_argument("--job", required=True)
    o.add_argument("--title", default="")
    o.add_argument("--width", type=int, default=0)
    o.add_argument("--cwd", default=os.getcwd())
    o.add_argument("--full", action="store_true")
    o.add_argument("command", nargs=argparse.REMAINDER)
    sub.add_parser("close")
    f = sub.add_parser("focus")
    f.add_argument("which", choices=("dash", "panel", "other"))
    z = sub.add_parser("zoom")
    z.add_argument("mode", choices=("on", "off", "toggle", "active"))
    r = sub.add_parser("resize")
    r.add_argument("delta", type=int)
    sub.add_parser("reset-width")
    t = sub.add_parser("title")
    t.add_argument("text")
    st_ = sub.add_parser("shift-tab")
    st_.add_argument("value", choices=("on", "off"))
    a = p.parse_args(argv)

    kw = {"pane": a.pane}
    if a.cmd == "state":
        st = state(**kw)
        if a.json:
            print(json.dumps(st.to_dict() if st else None))
        else:
            print(st if st else "not in the panel host")
        return 0 if st else 1
    if a.cmd == "open":
        cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
        if not cmd:
            p.error("open needs -- <cmd…>")
        st = state(**kw)
        width = a.width or (default_width(st.window_cols) if st else MIN_PANEL_COLS)
        pid = open_panel(cmd, a.cwd, a.job, a.title, width, full=a.full, **kw)
        if pid:
            print(pid)
        return 0 if pid else 1
    ok = {
        "close": lambda: close_panel(**kw),
        "focus": lambda: focus(a.which, **kw),
        "zoom": lambda: zoom_active(**kw) if a.mode == "active" else zoom(a.mode, **kw),
        "resize": lambda: resize(a.delta, **kw),
        "reset-width": lambda: reset_width(**kw),
        "title": lambda: set_title(a.text, **kw),
        "shift-tab": lambda: set_shift_tab(a.value == "on", **kw),
    }[a.cmd]()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
