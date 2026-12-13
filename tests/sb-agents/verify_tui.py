#!/usr/bin/env python3
"""verify-tui: check what the `./sb agents` dashboard draws against golden frames.

It runs the real curses dashboard in a headless terminal (`ht`) at each size,
on an isolated copy of the seed state (`fixtures/verify-tui/state.json`: jobs,
sidecar, pins, groups and prefs, written into a temp root with a temp HOME),
replays the screen tour (`fixtures/verify-tui/tour.json`), saves every frame,
and compares each one with its golden frame cell by cell.

Only changed cells are printed, as runs with 0-based row and column numbers
(curses `y`, `x`). A change is allowed when it is inside a region passed with
`--expect`; any other change fails the run.

    python3 tests/sb-agents/verify_tui.py                       # must match
    python3 tests/sb-agents/verify_tui.py --expect 'r-1'        # footer may change
    python3 tests/sb-agents/verify_tui.py --expect '80:03-help:r2-9,c0-39'
    python3 tests/sb-agents/verify_tui.py --expect 'r-1' --update

Region: `[SIZE:][STEP:]RECT`. SIZE is a width (`80`) or `80x24`. STEP is a
tour step name or glob (`03-*`). RECT is `all`, or `r<A>[-<B>]` and / or
`c<A>[-<B>]` joined by a comma; a missing part means every row or column, and
a negative number counts from the bottom or right edge (`r-1` is the last row).

Exit 0: no change, or every change is inside an expected region.
Exit 1: a change outside the expected regions, or a golden frame is missing.
Exit 2: it could not run (no `ht`, the dashboard did not start, bad arguments).

Needs a PTY, so run it outside the Bash sandbox.
"""

import argparse
import fnmatch
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import ht_frames as hf  # noqa: E402

FIXTURES = HERE / "fixtures" / "verify-tui"
SEED_FILE = FIXTURES / "state.json"
TOUR_FILE = FIXTURES / "tour.json"
GOLDEN_DIR = FIXTURES / "frames"
OUT_BASE = REPO / "tmp" / "verify-tui"
OUT_KEEP = 10

# Width → height of the terminal each width is run in.
HEIGHTS = {80: 24, 120: 40, 200: 50}
DEFAULT_WIDTHS = (80, 120, 200)
DEFAULT_HEIGHT = 40

EXIT_OK, EXIT_CHANGED, EXIT_ERROR = 0, 1, 2

OFFSET_RE = re.compile(r"^[-+](?:\d+[dhms])+$")
OFFSET_PART_RE = re.compile(r"(\d+)([dhms])")
OFFSET_SECS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
PROJECT_TOKEN = "{PROJECT}"
PROJECT_DIR = "project"

# The seed's times are offsets from now, so a date cell differs every day:
# its digits are masked and its place is kept.
DATE_TIME_RE = re.compile(r"\b\d\d-\d\d-\d\d \d\d:\d\d\b")
DATE_RE = re.compile(r"\b\d\d-\d\d-\d\d\b")


class VerifyError(Exception):
    """The run could not be made (not a frame difference)."""


# ── Seed: the isolated copy of the state ────────────────────────────────────

def offset_time(spec: str, now: float) -> str:
    """`-3d12h` → the ISO time that far from `now`, as Claude Code writes it."""
    secs = sum(int(n) * OFFSET_SECS[unit] for n, unit in OFFSET_PART_RE.findall(spec))
    at = now - secs if spec[0] == "-" else now + secs
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def resolve_seed(value, now: float, project: str):
    """A copy of a seed value with time offsets and `{PROJECT}` filled in."""
    if isinstance(value, dict):
        return {k: resolve_seed(v, now, project) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_seed(v, now, project) for v in value]
    if isinstance(value, str):
        if OFFSET_RE.match(value):
            return offset_time(value, now)
        return value.replace(PROJECT_TOKEN, project)
    return value


def job_state(jid: str, job: dict, project: str) -> dict:
    """A seed job as a `state.json` shaped like Claude Code's."""
    state = {
        "state": "done", "tempo": "idle", "detail": "", "nameSource": "user",
        "template": "bg", "sessionId": jid + "-sess", "daemonShort": jid,
        "cwd": project, "backend": "daemon", "intent": "",
    }
    state.update(job)
    return state


def build_root(seed: dict, root: Path, now: float | None = None) -> None:
    """Write the seed into `root` as the files the dashboard reads. The
    dashboard runs in `root/project`, a folder that is not a Sarban checkout,
    so nothing of the checkout's own setup shows in a frame."""
    project = str(root / PROJECT_DIR)
    data = resolve_seed(seed, time.time() if now is None else now, project)
    for d in ("home/.claude", "home/.config", "jobs", "state", "logs", "turns", PROJECT_DIR):
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / "state/env").write_text("")
    for jid, job in data.get("jobs", {}).items():
        folder = root / "jobs" / jid
        folder.mkdir()
        (folder / "state.json").write_text(json.dumps(job_state(jid, job, project), indent=2))
    files = {
        "state/sidecar.json": data.get("sidecar", {}),
        "state/prefs.json": data.get("prefs", {}),
        "jobs/pins.json": data.get("pins", []),
        "jobs/groups.json": data.get("groups", []),
    }
    for rel, content in files.items():
        (root / rel).write_text(json.dumps(content, indent=2))


def dash_env(root: Path) -> dict:
    """Environment of the dashboard under test: nothing of the user's is read."""
    env = hf.FrameEnv(root, "http://127.0.0.1:9").env()
    env.update({
        "TZ": "UTC", "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8",
        "XDG_CONFIG_HOME": str(root / "home/.config"),
        "SBAGENTS_CONFIG_DIR": str(root / "home/.config/sarban"),
        "SB_AGENTS_DASH_PREFS": str(root / "state/prefs.json"),
        "SB_AGENTS_VIEWS": str(root / "state/views.json"),
        "SB_AGENTS_TURNS_DIR": str(root / "turns"),
        "SB_AGENTS_AWAKE_STATE": str(root / "state/awake.json"),
        "SB_AGENTS_CLAUDE_HOME": str(root / "home/.claude"),
        "SB_AGENTS_CLAUDE_SETTINGS": str(root / "home/.claude/settings.json"),
        "SB_AGENTS_PANEL": "0",
        "SB_AGENTS_USAGE_POLL_SECS": "0",
    })
    return env


# ── Driving the dashboard ──────────────────────────────────────────────────

UNSET = ("JIRA_EMAIL", "JIRA_API_TOKEN", "SLACK_USER_TOKEN", "CLAUDE_JOB_DIR",
         "SB_AGENTS_MODAL_MENUS", "SB_AGENTS_BG_QUIET_SECS", "SB_AGENTS_REFRESH_SECS")


class Session:
    """One dashboard in a headless terminal of a given size."""

    def __init__(self, root: Path, size: str):
        self.root, self.size = root, size
        envargs = []
        for key, value in dash_env(root).items():
            envargs += ["--env", "%s=%s" % (key, value)]
        cmd = "cd %s && env %s %s %s --jobs-dir %s --sidecar %s --archive-dir %s --archive-log %s 2>%s" % (
            shlex.quote(str(root / PROJECT_DIR)), " ".join("-u " + name for name in UNSET),
            shlex.quote(sys.executable), shlex.quote(str(hf.DASH)),
            shlex.quote(str(root / "jobs")), shlex.quote(str(root / "state/sidecar.json")),
            shlex.quote(str(root / "state/archive")), shlex.quote(str(root / "state/archive.log")),
            shlex.quote(str(root / "logs/dash.stderr")))
        r = hf.sh("ht", "run", "--size", size, *envargs, "bash", "-c", cmd)
        if r.returncode:
            raise VerifyError("ht run failed (a PTY is needed: run outside the sandbox): "
                              + (r.stderr or r.stdout).strip())
        self.sid = json.loads(r.stdout)["id"]

    def send(self, *keys, idle="700ms"):
        for key in keys:
            hf.sh("ht", "send", "--wait-idle", idle, "--timeout", "15s", self.sid, key)

    def frame(self) -> str:
        return normalize(hf.sh("ht", "view", self.sid).stdout)

    def wait_for(self, text: str, secs: float = 30) -> bool:
        end = time.time() + secs
        while time.time() < end:
            if text in self.frame():
                return True
            time.sleep(0.3)
        return False

    def settled(self, tries: int = 10) -> str:
        """The frame once two reads in a row agree."""
        last = self.frame()
        for _ in range(tries):
            time.sleep(0.25)
            now = self.frame()
            if now == last:
                return now
            last = now
        return last

    def stderr(self) -> str:
        path = self.root / "logs/dash.stderr"
        return path.read_text(errors="replace").strip() if path.exists() else ""

    def close(self):
        hf.sh("ht", "stop", self.sid)
        time.sleep(0.3)
        hf.sh("ht", "kill", self.sid)
        hf.sh("ht", "remove", self.sid)


def normalize(text: str) -> str:
    """A frame with what differs from run to run masked: the clock, RAM and
    date digits. Nothing moves: a mask is as wide as what it covers."""
    text = hf.normalize_frame(text)
    text = DATE_TIME_RE.sub("YY-MM-DD HH:MM", text)
    return DATE_RE.sub("YY-MM-DD", text)


def size_of(width: int) -> str:
    return "%dx%d" % (width, HEIGHTS.get(width, DEFAULT_HEIGHT))


def frame_name(size: str, step: str) -> str:
    return "%s__%s.txt" % (size, step)


def split_frame_name(name: str) -> tuple:
    size, _, step = name.removesuffix(".txt").partition("__")
    return size, step


def steps_for(tour: dict, size: str) -> list:
    width = size.split("x")[0]
    return [s for s in tour["steps"]
            if not s.get("sizes") or size in s["sizes"] or width in [str(x) for x in s["sizes"]]]


def capture(size: str, seed: dict, tour: dict) -> dict:
    """Replay the tour at one size: {frame name: frame text}."""
    root = Path(tempfile.mkdtemp(prefix="sb-verify-tui-"))
    frames = {}
    session = None
    try:
        build_root(seed, root)
        session = Session(root, size)
        ready = tour.get("ready", "")
        if ready and not session.wait_for(ready):
            raise VerifyError("%s: the dashboard never showed %r\n%s\n%s" % (
                size, ready, session.frame(), session.stderr()))
        for step in steps_for(tour, size):
            session.send(*step.get("keys", []))
            if step.get("wait") and not session.wait_for(step["wait"], 15):
                raise VerifyError("%s %s: never showed %r\n%s" % (
                    size, step["name"], step["wait"], session.frame()))
            frames[frame_name(size, step["name"])] = session.settled()
    finally:
        if session:
            session.close()
        stop_strays(root)
        shutil.rmtree(root, ignore_errors=True)
    return frames


def stop_strays(root: Path) -> None:
    """End anything the dashboard left running on the temp root (a queue watcher)."""
    out = hf.sh("ps", "-eo", "pid=,command=").stdout
    for line in out.splitlines():
        pid, _, command = line.strip().partition(" ")
        if str(root) in command and pid.isdigit() and int(pid) != os.getpid():
            try:
                os.kill(int(pid), 15)
            except OSError:
                pass


def capture_all(sizes: list, seed: dict, tour: dict) -> dict:
    frames = {}
    with ThreadPoolExecutor(max_workers=len(sizes)) as pool:
        for part in pool.map(lambda size: capture(size, seed, tour), sizes):
            frames.update(part)
    return frames


# ── Cells ───────────────────────────────────────────────────────────────────

VS16 = "\ufe0f"
ZERO_WIDTH = {"\u200d", "\ufe0e", VS16, "\u200b"}


def char_cells(ch: str) -> int:
    """Terminal cells a character takes: 0, 1 or 2."""
    if ch in ZERO_WIDTH or unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def to_cells(line: str, width: int) -> list:
    """`line` as one string per terminal cell, padded with spaces to `width`.
    The second cell of a wide character is ''. A character with no width of
    its own stays with the one before it; U+FE0F makes that one wide."""
    cells = []
    lead = -1
    for ch in line:
        w = char_cells(ch)
        if w == 0:
            if lead >= 0:
                cells[lead] += ch
                if ch == VS16 and lead == len(cells) - 1:
                    cells.append("")
            continue
        lead = len(cells)
        cells.append(ch)
        if w == 2:
            cells.append("")
    if len(cells) < width:
        cells += [" "] * (width - len(cells))
    return cells


def frame_cells(text: str, width: int, height: int) -> list:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    lines += [""] * (height - len(lines))
    return [to_cells(line, width) for line in lines]


# ── Regions ─────────────────────────────────────────────────────────────────

SPAN_RE = re.compile(r"^([rc])(-?\d+)(?:(?:-|\.\.)(-?\d+))?$")
SIZE_RE = re.compile(r"^\d+(?:x\d+)?$")


class Region(NamedTuple):
    spec: str
    size: str          # '' any, a width ('80') or a full size ('80x24')
    step: str          # glob over step names
    rows: tuple | None  # (first, last), negatives count from the bottom; None = all
    cols: tuple | None

    def covers(self, size: str, step: str, row: int, col: int) -> bool:
        width, height = (int(n) for n in size.split("x"))
        if self.size and self.size not in (size, str(width)):
            return False
        if not fnmatch.fnmatchcase(step, self.step):
            return False
        return _in_span(self.rows, row, height) and _in_span(self.cols, col, width)


def _in_span(span, value: int, limit: int) -> bool:
    if span is None:
        return True
    first, last = (n + limit if n < 0 else n for n in span)
    return min(first, last) <= value <= max(first, last)


def parse_region(spec: str) -> Region:
    """`[SIZE:][STEP:]RECT` → Region. Raises ValueError on a bad spec."""
    *scope, rect = [part.strip() for part in spec.split(":")]
    size, step = "", "*"
    for part in scope:
        if SIZE_RE.match(part) and not size:
            size = part
        elif part and step == "*" and not SIZE_RE.match(part):
            step = part
        else:
            raise ValueError("bad region %r: expected [SIZE:][STEP:]RECT" % spec)
    rows = cols = None
    if rect != "all":
        for part in rect.split(","):
            m = SPAN_RE.match(part.strip())
            if not m:
                raise ValueError(
                    "bad region %r: RECT is 'all', or r<A>[-<B>] and / or c<A>[-<B>]" % spec)
            first = int(m.group(2))
            span = (first, int(m.group(3)) if m.group(3) is not None else first)
            if m.group(1) == "r":
                rows = span
            else:
                cols = span
    return Region(spec, size, step, rows, cols)


# ── Diff ────────────────────────────────────────────────────────────────────

class Run(NamedTuple):
    """Changed cells next to each other on one row, all inside or all outside."""
    row: int
    col: int
    end: int       # last column, inclusive
    old: str
    new: str
    expected: bool

    @property
    def cells(self) -> int:
        return self.end - self.col + 1

    def text(self) -> str:
        cols = "c%d" % self.col if self.col == self.end else "c%d-%d" % (self.col, self.end)
        return "r%d %s  %s -> %s" % (self.row, cols, json.dumps(self.old, ensure_ascii=False),
                                     json.dumps(self.new, ensure_ascii=False))


def diff_frames(golden: str, actual: str, size: str, step: str, regions=()) -> list:
    """Runs of cells that differ between two frames of one size and step."""
    width, height = (int(n) for n in size.split("x"))
    old_rows = frame_cells(golden, width, height)
    new_rows = frame_cells(actual, width, height)
    rows = max(len(old_rows), len(new_rows))
    blank = [" "] * width
    runs = []
    for row in range(rows):
        old = old_rows[row] if row < len(old_rows) else blank
        new = new_rows[row] if row < len(new_rows) else blank
        cols = max(len(old), len(new))
        old = old + [" "] * (cols - len(old))
        new = new + [" "] * (cols - len(new))
        start = None
        inside = False
        for col in range(cols + 1):
            changed = col < cols and old[col] != new[col]
            here = changed and any(r.covers(size, step, row, col) for r in regions)
            if start is not None and (not changed or here != inside):
                runs.append(Run(row, start, col - 1, "".join(old[start:col]),
                                "".join(new[start:col]), inside))
                start = None
            if changed and start is None:
                start, inside = col, here
    return runs


class FrameResult(NamedTuple):
    name: str
    status: str        # same / changed / new / stale
    runs: list
    lines: dict = {}   # changed row → (golden line, captured line)

    @property
    def outside(self) -> int:
        return sum(r.cells for r in self.runs if not r.expected)

    @property
    def inside(self) -> int:
        return sum(r.cells for r in self.runs if r.expected)

    @property
    def ok(self) -> bool:
        return self.status == "same" or (self.status == "changed" and not self.outside)


def compare(frames: dict, golden_dir: Path, regions=(), sizes=()) -> list:
    """Every captured frame against its golden, then goldens with no frame."""
    results = []
    for name in sorted(frames):
        path = golden_dir / name
        if not path.exists():
            results.append(FrameResult(name, "new", []))
            continue
        size, step = split_frame_name(name)
        golden = path.read_text()
        runs = diff_frames(golden, frames[name], size, step, regions)
        old, new = golden.split("\n"), frames[name].split("\n")
        lines = {row: (old[row] if row < len(old) else "", new[row] if row < len(new) else "")
                 for row in sorted({run.row for run in runs})}
        results.append(FrameResult(name, "changed" if runs else "same", runs, lines))
    if golden_dir.is_dir():
        for path in sorted(golden_dir.glob("*.txt")):
            if path.name not in frames and split_frame_name(path.name)[0] in sizes:
                results.append(FrameResult(path.name, "stale", []))
    return results


def report(results: list, regions=(), show_rows: bool = False) -> str:
    """The changed cells of every frame, then one line of totals. With
    `show_rows`, each changed row follows whole, before (-) and after (+)."""
    lines = []
    for res in results:
        size, step = split_frame_name(res.name)
        if res.status == "new":
            lines.append("%s %s: no golden frame (run with --update to add it)" % (size, step))
        elif res.status == "stale":
            lines.append("%s %s: golden frame with no tour step (--update removes it)" % (size, step))
        elif res.status == "changed":
            lines.append("%s %s: %d changed cell%s" % (
                size, step, res.inside + res.outside, "" if res.inside + res.outside == 1 else "s"))
            for run in res.runs:
                mark = "" if run.expected else "   <-- outside the expected region"
                lines.append("  " + run.text() + (mark if regions else ""))
            for row, (old, new) in (res.lines.items() if show_rows else ()):
                lines.append("  - r%-3d|%s" % (row, old))
                lines.append("  + r%-3d|%s" % (row, new))
    changed = [r for r in results if r.status == "changed"]
    inside = sum(r.inside for r in changed)
    outside = sum(r.outside for r in changed)
    missing = sum(1 for r in results if r.status in ("new", "stale"))
    same = sum(1 for r in results if r.status == "same")
    lines.append("")
    lines.append("%d frames: %d match, %d changed (%d cells inside the expected region, %d outside)%s" % (
        len(results), same, len(changed), inside, outside,
        ", %d without a matching golden" % missing if missing else ""))
    return "\n".join(lines)


def passed(results: list) -> bool:
    return all(r.ok for r in results)


def update_goldens(results: list, frames: dict, golden_dir: Path, force: bool = False) -> list:
    """Write the goldens that changed. Without `force` nothing is written
    while a change is outside the expected regions. Returns the paths written
    or removed."""
    if not force and any(r.status == "changed" and r.outside for r in results):
        return []
    golden_dir.mkdir(parents=True, exist_ok=True)
    touched = []
    for res in results:
        path = golden_dir / res.name
        if res.status in ("changed", "new"):
            path.write_text(frames[res.name])
            touched.append(path)
        elif res.status == "stale":
            path.unlink()
            touched.append(path)
    return touched


# ── Command line ────────────────────────────────────────────────────────────

def save_frames(frames: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, text in frames.items():
        (out / name).write_text(text)


def default_out() -> Path:
    if OUT_BASE.is_dir():
        old = sorted(p for p in OUT_BASE.iterdir() if p.is_dir())
        for path in old[:-(OUT_KEEP - 1)] if len(old) >= OUT_KEEP else []:
            shutil.rmtree(path, ignore_errors=True)
    return OUT_BASE / ("%s-%d" % (time.strftime("%Y%m%d-%H%M%S"), os.getpid()))


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="verify_tui.py", formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__.split("\n\n")[0], epilog="\n\n".join(__doc__.split("\n\n")[1:]))
    p.add_argument("--expect", action="append", default=[], metavar="REGION",
                   help="a region where changes are expected (repeatable)")
    p.add_argument("--widths", default=",".join(str(w) for w in DEFAULT_WIDTHS),
                   help="terminal widths to run, comma-separated (default: %(default)s)")
    p.add_argument("--update", action="store_true",
                   help="write the changed frames as the new goldens; refused while a "
                        "change is outside the expected regions")
    p.add_argument("--force", action="store_true",
                   help="with --update: write the goldens whatever changed")
    p.add_argument("--state", default=str(SEED_FILE), help="seed state file (default: %(default)s)")
    p.add_argument("--tour", default=str(TOUR_FILE), help="tour file (default: %(default)s)")
    p.add_argument("--golden", default=str(GOLDEN_DIR), help="golden frames folder")
    p.add_argument("--out", default="", help="where the captured frames go (default: tmp/verify-tui/<run>)")
    p.add_argument("--rows", action="store_true",
                   help="also print each changed row whole, before (-) and after (+)")
    p.add_argument("--list", action="store_true", help="print the tour's steps and stop")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        regions = [parse_region(spec) for spec in args.expect]
        widths = [int(w) for w in args.widths.split(",") if w.strip()]
        seed = json.loads(Path(args.state).read_text())
        tour = json.loads(Path(args.tour).read_text())
    except (ValueError, OSError) as exc:
        print("verify-tui: %s" % exc, file=sys.stderr)
        return EXIT_ERROR
    sizes = [size_of(w) for w in widths]
    if args.list:
        for step in tour["steps"]:
            print("%-22s %s" % (step["name"], " ".join(step.get("keys", [])) or "(no keys)"))
        return EXIT_OK
    if shutil.which("ht") is None:
        print("verify-tui: ht not installed: brew install montanaflynn/tap/ht", file=sys.stderr)
        return EXIT_ERROR
    try:
        frames = capture_all(sizes, seed, tour)
    except VerifyError as exc:
        print("verify-tui: %s" % exc, file=sys.stderr)
        return EXIT_ERROR
    out = Path(args.out) if args.out else default_out()
    save_frames(frames, out)
    golden_dir = Path(args.golden)
    results = compare(frames, golden_dir, regions, sizes)
    print(report(results, regions, args.rows))
    print("captured frames: %s" % out)
    ok = passed(results)
    if args.update:
        touched = update_goldens(results, frames, golden_dir, args.force)
        if touched:
            print("updated %d golden frame%s in %s" % (
                len(touched), "" if len(touched) == 1 else "s", golden_dir))
            for path in touched:
                print("  " + str(path))
            return EXIT_OK
        if not ok and not args.force:
            print("goldens not updated: a change is outside the expected regions "
                  "(--force writes them anyway)")
        else:
            print("goldens already match: nothing to update")
    print("PASS" if ok else "FAIL")
    return EXIT_OK if ok else EXIT_CHANGED


if __name__ == "__main__":
    sys.exit(main())
