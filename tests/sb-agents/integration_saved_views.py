#!/usr/bin/env python3
"""End-to-end run of the Jobs tab's saved views (save ^S / load ^L) on the
real dashboard, started the way a user starts it: `scripts/sb-agents dash`
inside the side panel host (real tmux, private socket) on a PTY.

Keys and SGR mouse clicks are typed into the tmux client, so tmux's own
bindings (the conf's click and double-click rules) sit between the test and
the dashboard, as they do for a user. The screen is read back with
`tmux capture-pane`. The views file is the default one under a temp HOME
(SB_AGENTS_VIEWS is not set), which is the path a user's dashboard writes.

Prints SKIP and exits 0 when tmux (3.2+) is missing. Ends with ALL PASS.
Needs a PTY, so it does not run inside the Bash sandbox.

    python3 tests/sb-agents/integration_saved_views.py [-v] [scenario…]
"""

import faulthandler
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import ht_frames as hf  # noqa: E402
from integration_panel import SizedPty  # noqa: E402

_spec = importlib.util.spec_from_file_location("sb_agents_panel", REPO / "scripts" / "sb-agents-panel.py")
panel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(panel)

VERBOSE = "-v" in sys.argv[1:]
FAILS = []
_n = [0]

CTRL_S, CTRL_L, ENTER, ESC = b"\x13", b"\x0c", b"\r", b"\x1b"
DOWN, UP = b"\x1b[B", b"\x1b[A"


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAILS.append(label)


def wait(pred, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            v = pred()
        except Exception:
            v = None
        if v:
            return v
        time.sleep(0.05)
    return None


class Dash:
    """The real dashboard in the panel host, on its own tmux server."""

    def __init__(self, cols=187, rows=50, views=None, prefs=None, own_code=False):
        _n[0] += 1
        self.sock = f"sb-panel-test-views-{os.getpid()}-{_n[0]}"
        self.root = Path(tempfile.mkdtemp(prefix="sb-saved-views-"))
        for d in ("home/.claude", "jobs", "state", "logs", "proj"):
            (self.root / d).mkdir(parents=True)
        (self.root / "state/env").write_text("")
        self.cwd = str((self.root / "proj").resolve())
        self.views_path = self.root / "home/.claude/aiw-agents-views.json"
        self.prefs_path = self.root / "state/prefs.json"
        self.prefs_path.write_text(json.dumps(
            prefs or {"sort_mode": "date", "group_mode": "none"}))
        if views is not None:
            self.views_path.write_text(json.dumps({"version": 1, "views": views}))
        for i, (jid, name, state) in enumerate((
            ("aaaa0001", "ALPHA job", "idle"), ("bbbb0002", "BRAVO job", "done"),
            ("cccc0003", "CHARLIE job", "working"),
        )):
            created = f"2026-12-01T0{i + 1}:00:00.000Z"
            (self.root / "jobs" / jid).mkdir()
            (self.root / "jobs" / jid / "state.json").write_text(json.dumps({
                "state": state, "tempo": "active" if state == "working" else "idle",
                "name": name, "nameSource": "user", "template": "bg",
                "sessionId": jid + "-sess", "daemonShort": jid, "cwd": self.cwd,
                "backend": "daemon", "intent": "prompt of " + name,
                "createdAt": created, "updatedAt": created}))
        env = hf.FrameEnv(self.root, "http://127.0.0.1:9").env()
        env.pop("NO_COLOR", None)
        env.update({
            "SB_AGENTS_DASH_PREFS": str(self.prefs_path),
            "SB_AGENTS_PANEL": "1", "SB_AGENTS_PANEL_SOCKET": self.sock,
            "SB_AGENTS_USAGE_POLL_SECS": "0", "SB_AGENTS_QUEUE_WATCH_RELOAD": "0",
            "SB_AGENTS_AWAKE_STATE": str(self.root / "state/awake.json"),
            "SB_AGENTS_KEYLOG": str(self.root / "logs/keys.log"),
            "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8",
            "TMPDIR": str(self.root / "state"),
        })
        # own_code: run a private copy of the dashboard's code, so a test can
        # change a code file on disk without touching the checkout. The
        # sb-agents-dash/ folder holds the dashboard's parts.
        self.scripts = REPO / "scripts"
        if own_code:
            self.scripts = self.root / "ws" / "scripts"
            self.scripts.mkdir(parents=True)
            for src in (REPO / "scripts").glob("sb-agents*"):
                if src.is_file():
                    shutil.copy2(src, self.scripts / src.name)
                elif src.is_dir():
                    shutil.copytree(src, self.scripts / src.name)
        self.env = env
        self.client = SizedPty(
            ["bash", str(self.scripts / "sb-agents"), "dash",
             "--jobs-dir", str(self.root / "jobs"),
             "--sidecar", str(self.root / "state/sidecar.json"),
             "--archive-dir", str(self.root / "state/archive"),
             "--archive-log", str(self.root / "state/archive.log")],
            env, rows, cols, cwd=self.cwd)
        self.cols, self.rows = cols, rows
        self.up = bool(wait(lambda: "ALPHA job" in self.screen() and "save" in self.screen(), 15))

    def tmux(self, *args):
        return subprocess.run(["tmux", "-L", self.sock, *args], capture_output=True, text=True)

    def screen(self):
        self.client._drain()
        return self.tmux("capture-pane", "-p").stdout

    def type(self, data, pause=0.35):
        if isinstance(data, str):
            data = data.encode()
        self.client.send(data)
        time.sleep(pause)
        self.client._drain()

    def press(self, x, y):
        """Left button down at 0-based cell (x, y), as an SGR mouse terminal sends it."""
        self.client.send(f"\x1b[<0;{x + 1};{y + 1}M".encode())

    def release(self, x, y):
        self.client.send(f"\x1b[<0;{x + 1};{y + 1}m".encode())

    def click(self, x, y, pause=0.35, hold=0.03):
        self.press(x, y)
        time.sleep(hold)
        self.release(x, y)
        time.sleep(pause)
        self.client._drain()

    def find(self, text, screen=None):
        """0-based (x, y) of the first cell of `text` on the screen, or None."""
        for y, line in enumerate((screen or self.screen()).splitlines()):
            x = line.find(text)
            if x >= 0:
                return x, y
        return None

    def wait_for(self, text, timeout=6.0):
        return bool(wait(lambda: text in self.screen(), timeout))

    def wait_gone(self, text, timeout=6.0):
        return bool(wait(lambda: text not in self.screen(), timeout))

    def dash_pids(self):
        """Pids of the dashboard's Python process (the wrapper's child)."""
        pane_pid = self.tmux("display", "-p", "#{pane_pid}").stdout.strip()
        out = subprocess.run(["pgrep", "-P", pane_pid], capture_output=True, text=True).stdout
        return sorted(out.split())

    def views(self):
        try:
            return [v["name"] for v in json.loads(self.views_path.read_text())["views"]]
        except (OSError, ValueError, KeyError):
            return []

    def show(self, title):
        if VERBOSE:
            print(f"\n----- {title} -----")
            for line in self.screen().splitlines():
                if line.strip():
                    print(line.rstrip())

    def close(self):
        self.tmux("kill-server")
        # Keep reading while the client exits: macOS holds a process in exit
        # until its tty output is read.
        if self.client.wait_exit(5) is None:
            self.client.proc.kill()
            self.client.wait_exit(5)
        self.client.cleanup()
        shutil.rmtree(self.root, ignore_errors=True)
        try:  # tmux leaves the dead server's socket file behind
            (Path(os.environ.get("TMUX_TMPDIR") or "/tmp") / f"tmux-{os.getuid()}" / self.sock).unlink()
        except OSError:
            pass


def picker_rows(d, title):
    """The list rows of an open picker box titled `title`, top to bottom."""
    lines = d.screen().splitlines()
    top = next((i for i, line in enumerate(lines) if f"│ {title}" in line), None)
    if top is None:
        return []
    rows = []
    for line in lines[top + 4:]:
        if "└" in line:
            break
        cell = line.split("│")[1] if line.count("│") >= 2 else ""
        if cell.strip():
            rows.append(cell.strip())
    return rows[:-1] if rows else rows  # the last one is the footer


# ─── Scenarios ─────────────────────────────────────────────────────────────


# The default views (DEFAULT_VIEWS in scripts/sb-agents-views.py), in the
# order the Load box lists them. They are in the code, not the views file.
DEFAULTS = ["Last opened", "Last opened - prioritized", "Job state", "Memory",
            "Chains only", "Queues only"]

# Beside the name of the view that is the live view (VIEW_CURRENT_TAG).
CURRENT = "✓ current"

# The one view the user has saved when most scenarios start.
SEED_VIEW = {
    "name": "My recent", "saved_at": "2026-12-01T05:03:00Z",
    "settings": {"hidden_columns": ["age", "id"], "sort_mode": "opened", "group_mode": "none",
                 "hide_done": True, "prioritize": False, "flat_view": True,
                 "group_clustering": True, "only_chains": False, "only_groups": False},
}
# tmux holds a lone Esc for up to 500 ms while a terminal has not answered
# its start-up queries, and this bare PTY never does. A real terminal has.
ESC_PAUSE = 0.9


def open_box(d, key, title):
    d.type(key)
    return d.wait_for(f"│ {title}")


def close_box(d, title):
    d.type(ESC, pause=ESC_PAUSE)
    return d.wait_gone(f"│ {title}")


def count_line(d, title):
    """The text beside the filter line of the open box, e.g. "2 saved views"."""
    lines = d.screen().splitlines()
    top = next((i for i, line in enumerate(lines) if f"│ {title}" in line), None)
    if top is None:
        return ""
    return lines[top + 2].split("│")[1].replace(">", "", 1).strip()


def both_boxes(d, label, names):
    """Save must list exactly the saved views `names`; Load the default views
    first and then `names`. Both give the same count of saved views."""
    saved = f"{len(names)} saved view" + ("" if len(names) == 1 else "s")
    for key, title in ((CTRL_S, "Save view"), (CTRL_L, "Load view")):
        load = title == "Load view"
        check(f"{label}: {title} opens", open_box(d, key, title), d.screen()[-600:])
        # The mark on the live view is scenario_current_view_is_marked's to
        # check: here a row reads the same with or without it.
        rows = [r.replace(f"  {CURRENT}", "", 1)
                for r in picker_rows(d, title) if not r.startswith("＋")]
        if load:
            head, rows = rows[:len(DEFAULTS)], rows[len(DEFAULTS):]
            check(f"{label}: {title} lists the default views first, in order",
                  len(head) == len(DEFAULTS)
                  and all(r.startswith(n + "  default") for r, n in zip(head, DEFAULTS)), head)
        else:
            check(f"{label}: {title} lists no default view",
                  not any(r.startswith(n + "  ") for r in rows for n in DEFAULTS), rows)
        check(f"{label}: {title} lists {len(names)} saved view(s)",
              len(rows) == len(names) and all(any(r.startswith(n) for r in rows) for n in names),
              rows)
        want = f"{len(DEFAULTS)} default, {saved}" if load else saved
        check(f"{label}: {title} says \"{want}\"", count_line(d, title) == want,
              count_line(d, title))
        check(f"{label}: {title} closes on Esc", close_box(d, title))


def scenario_second_view_by_keys():
    """The report: one view is saved; save a second; both boxes show two."""
    d = Dash(views=[SEED_VIEW])
    try:
        check("keys: dashboard is up in the panel host", d.up, d.screen()[-400:])
        both_boxes(d, "keys, before", ["My recent"])
        # ＋ New view… → the name prompt → Enter
        open_box(d, CTRL_S, "Save view")
        d.type(ENTER)
        check("keys: ＋ New view… asks for a name", d.wait_for("New view name"))
        d.type("By state")
        d.type(ENTER)
        check("keys: the second view is in the file", d.views() == ["My recent", "By state"],
              d.views())
        check("keys: the message counts two",
              d.wait_for('Saved view "By state" (2 views saved)'), d.screen()[:900])
        both_boxes(d, "keys, after New view…", ["By state", "My recent"])
        # a name typed into the box → Enter
        open_box(d, CTRL_S, "Save view")
        d.type("Third one")
        check("keys: a typed name gets its own first row",
              d.wait_for('＋ Save as new view "Third one"'))
        d.type(ENTER)
        check("keys: the third view is in the file",
              d.views() == ["My recent", "By state", "Third one"], d.views())
        check("keys: the message counts three",
              d.wait_for('Saved view "Third one" (3 views saved)'), d.screen()[:900])
        both_boxes(d, "keys, after a typed name", ["Third one", "By state", "My recent"])
        d.show("end")
    finally:
        d.close()


def scenario_second_view_by_mouse():
    d = Dash(views=[SEED_VIEW])
    try:
        check("mouse: dashboard is up in the panel host", d.up, d.screen()[-400:])
        for n, (name, gap) in enumerate((("Slow clicks", 0.7), ("Fast clicks", 0.15)), 2):
            x, y = d.find("save ^S")
            d.click(x + 1, y, pause=gap)
            pos = wait(lambda: d.find("＋ New view…"))
            check(f"mouse: the save box opens the picker ({name})", pos is not None)
            if pos is None:
                return
            d.click(pos[0] + 2, pos[1], pause=gap)
            check(f"mouse: ＋ New view… asks for a name ({name})", d.wait_for("New view name"))
            d.type(name)
            d.type(ENTER)
            check(f"mouse: view {n} is in the file ({name})",
                  d.views()[-1] == name and len(d.views()) == n, d.views())
            check(f"mouse: the message counts {n} ({name})",
                  d.wait_for(f'Saved view "{name}" ({n} views saved)'), d.screen()[:900])
            time.sleep(0.8)  # let tmux's double-click timer run out
        # a click on the typed-name row saves too
        x, y = d.find("save ^S")
        d.click(x + 1, y)
        d.type("Clicked row")
        pos = wait(lambda: d.find('＋ Save as new view "Clicked row"'))
        check("mouse: a typed name gets its own row", pos is not None)
        if pos:
            d.click(pos[0] + 2, pos[1])
        check("mouse: a click on the typed row saves it",
              bool(wait(lambda: d.views()[-1:] == ["Clicked row"])), d.views())
        # the load box, by mouse
        x, y = d.find("load ^L")
        d.click(x + 1, y)
        check("mouse: the load box opens", d.wait_for("│ Load view"))
        rows = picker_rows(d, "Load view")
        check("mouse: Load lists the six defaults and all four saved", len(rows) == 10, rows)
        check("mouse: Load says \"6 default, 4 saved views\"",
              count_line(d, "Load view") == "6 default, 4 saved views",
              count_line(d, "Load view"))
        pos = d.find("My recent  ")
        d.click(pos[0] + 2, pos[1])
        check("mouse: a click on a view loads it", d.wait_for('Loaded view "My recent"'),
              d.screen()[:900])
        check("mouse: the loaded view is applied", d.wait_for("sort: opened"), d.screen()[:900])
    finally:
        d.close()


def scenario_default_views_on_a_first_run():
    """No views file at all: the default views are there to load, and they
    cannot be saved over."""
    d = Dash()
    try:
        check("defaults: dashboard is up in the panel host", d.up, d.screen()[-400:])
        check("defaults: there is no views file", not d.views_path.exists())
        check("defaults: Load opens", open_box(d, CTRL_L, "Load view"), d.screen()[-600:])
        rows = picker_rows(d, "Load view")
        check("defaults: Load lists the six default views, in order",
              len(rows) == len(DEFAULTS)
              and all(r.startswith(n + "  default") for r, n in zip(rows, DEFAULTS)), rows)
        check("defaults: Load says none are saved yet",
              count_line(d, "Load view") == "6 default views, none saved yet",
              count_line(d, "Load view"))
        d.show("load box, first run")
        d.type("memory")
        d.type(ENTER)
        check("defaults: a default view loads", d.wait_for('Loaded view "Memory"'),
              d.screen()[:900])
        check("defaults: the loaded default is applied", d.wait_for("sort: mem"),
              d.screen()[:900])
        # Save: no default is offered, and a default's name is refused.
        check("defaults: Save opens", open_box(d, CTRL_S, "Save view"), d.screen()[-600:])
        check("defaults: Save says nothing is saved yet",
              count_line(d, "Save view") == "no saved views yet", count_line(d, "Save view"))
        check("defaults: Save lists no default view",
              [r for r in picker_rows(d, "Save view") if not r.startswith("＋")] == [],
              picker_rows(d, "Save view"))
        d.type("job state")
        check("defaults: a default's name typed into Save is marked as taken",
              d.wait_for('"Job state" is a default view: save under another name'),
              d.screen()[-900:])
        d.show("save box, a default's name typed")
        d.type(ENTER)
        check("defaults: Enter on it says the view was not saved",
              d.wait_for('Not saved: "Job state" is a default view'), d.screen()[:900])
        check("defaults: nothing was written", not d.views_path.exists(), d.views())
        # The name prompt refuses it too.
        open_box(d, CTRL_S, "Save view")
        d.type(ENTER)
        d.wait_for("New view name")
        d.type("Chains only")
        d.type(ENTER)
        check("defaults: the name prompt refuses a default's name",
              d.wait_for('Not saved: "Chains only" is a default view'), d.screen()[:900])
        check("defaults: still nothing written", not d.views_path.exists(), d.views())
        # A changed default is saved under a new name, after the defaults.
        open_box(d, CTRL_S, "Save view")
        d.type("Memory, mine")
        d.type(ENTER)
        check("defaults: a new name saves", d.wait_for('Saved view "Memory, mine" (1 view saved)'),
              d.screen()[:900])
        both_boxes(d, "defaults, after a save", ["Memory, mine"])
    finally:
        d.close()


def scenario_current_view_is_marked():
    """The view whose settings are the live view is marked in both boxes,
    and only while it still is the live view."""
    d = Dash(views=[SEED_VIEW])

    def marked(key, title):
        open_box(d, key, title)
        rows = picker_rows(d, title)
        d.show(title)
        close_box(d, title)
        return [r for r in rows if CURRENT in r], rows

    try:
        check("current: dashboard is up in the panel host", d.up, d.screen()[-400:])
        got, rows = marked(CTRL_L, "Load view")
        check("current: no view is marked while none is the live view", got == [], rows)
        open_box(d, CTRL_L, "Load view")
        d.type("my recent")
        d.type(ENTER)
        check("current: the view loads", d.wait_for('Loaded view "My recent"'), d.screen()[:900])
        for key, title in ((CTRL_L, "Load view"), (CTRL_S, "Save view")):
            got, rows = marked(key, title)
            check(f"current: {title} marks the loaded view, and only it",
                  len(got) == 1 and got[0].startswith(f"My recent  {CURRENT}  "), rows)
        d.type("s")  # the next sort mode: the live view is no longer "My recent"
        check("current: s changes the sort", d.wait_gone("sort: opened"), d.screen()[:900])
        for key, title in ((CTRL_L, "Load view"), (CTRL_S, "Save view")):
            got, rows = marked(key, title)
            check(f"current: {title} drops the mark when the view is changed", got == [], rows)
    finally:
        d.close()


def scenario_nothing_saved_says_so():
    """Every way out of Save that writes nothing leaves a message saying so."""
    d = Dash(views=[SEED_VIEW])
    try:
        check("quiet: dashboard is up in the panel host", d.up, d.screen()[-400:])
        open_box(d, CTRL_S, "Save view")
        close_box(d, "Save view")
        check("quiet: Esc in the box says nothing was saved",
              d.wait_for("Save cancelled: no view saved"), d.screen()[:900])
        open_box(d, CTRL_S, "Save view")
        d.type(ENTER)
        d.wait_for("New view name")
        d.type(ESC, pause=ESC_PAUSE)
        check("quiet: Esc in the name prompt says so",
              d.wait_for("No name given: view not saved"), d.screen()[:900])
        open_box(d, CTRL_S, "Save view")
        d.type(ENTER)
        d.wait_for("New view name")
        d.type(ENTER)
        check("quiet: a blank name says so",
              d.wait_for("No name given: view not saved"), d.screen()[:900])
        check("quiet: the file still holds one view", d.views() == ["My recent"], d.views())
        # Ctrl-S in the name prompt saves (it used to stash the name away).
        open_box(d, CTRL_S, "Save view")
        d.type(ENTER)
        d.wait_for("New view name")
        d.type("Saved with ctrl-s")
        d.type(CTRL_S)
        check("quiet: Ctrl-S in the name prompt saves the view",
              d.views() == ["My recent", "Saved with ctrl-s"], d.views())
        # Overwrite: No leaves it, Yes replaces it; the count stays at two.
        open_box(d, CTRL_S, "Save view")
        d.type("my recent")
        d.type(ENTER)
        check("quiet: an existing name asks before overwriting",
              d.wait_for('Overwrite view "My recent"?'), d.screen()[-900:])
        d.type("n")
        check("quiet: No leaves the view", d.wait_for('View "My recent" left as it was'))
        open_box(d, CTRL_S, "Save view")
        d.type("my recent")
        d.type(ENTER)
        d.wait_for('Overwrite view "My recent"?')
        d.type("y")
        check("quiet: Yes says Updated and still counts two",
              d.wait_for('Updated view "My recent" (2 views saved)'), d.screen()[:900])
        check("quiet: two views in the file", len(d.views()) == 2, d.views())
    finally:
        d.close()


def scenario_views_shared_between_dashboards():
    """A view saved in one open dashboard shows in another without a restart."""
    a = Dash(views=[SEED_VIEW])
    b = None
    try:
        check("shared: first dashboard is up", a.up)
        b = Dash(views=[SEED_VIEW])
        check("shared: second dashboard is up", b.up)
        b.views_path.unlink()
        b.views_path.symlink_to(a.views_path)
        open_box(a, CTRL_S, "Save view")
        a.type("From A")
        a.type(ENTER)
        check("shared: A saved a second view", a.views() == ["My recent", "From A"], a.views())
        both_boxes(b, "shared, in B", ["From A", "My recent"])
    finally:
        a.close()
        if b:
            b.close()


def scenario_restart_into_new_code():
    """A dashboard whose code changed on disk says so, and a click restarts it."""
    d = Dash(views=[SEED_VIEW], own_code=True)
    try:
        check("restart: dashboard is up in the panel host", d.up, d.screen()[-400:])
        check("restart: no notice while the code is unchanged",
              "new code: restart" not in d.screen())
        before = d.dash_pids()
        dash_file = d.scripts / "sb-agents-dash.py"
        dash_file.write_text(dash_file.read_text().replace(
            'RESTART_LABEL = " ⟳ new code: restart "',
            'RESTART_LABEL = " ⟳ newer code: restart "'))
        check("restart: the notice shows once the code changes on disk",
              d.wait_for("new code: restart", 12), d.screen()[:700])
        pos = d.find("new code: restart")
        if pos is None:
            return
        d.click(pos[0] + 2, pos[1])
        check("restart: the dashboard comes back",
              bool(wait(lambda: d.dash_pids() and d.dash_pids() != before
                        and "ALPHA job" in d.screen(), 15)), d.screen()[-600:])
        time.sleep(1.0)
        check("restart: it now runs the code on disk (no notice)",
              "code: restart" not in d.screen(), d.screen()[:700])
        both_boxes(d, "restart, after", ["My recent"])
        open_box(d, CTRL_S, "Save view")
        d.type("After restart")
        d.type(ENTER)
        check("restart: saving works in the restarted dashboard",
              d.views() == ["My recent", "After restart"], d.views())
    finally:
        d.close()


def scenario_restart_after_a_part_changes():
    """A change to one of the dashboard's parts (scripts/sb-agents-dash/)
    brings up the notice too, and the restart runs the changed part."""
    d = Dash(views=[SEED_VIEW], own_code=True)
    try:
        check("part restart: dashboard is up in the panel host", d.up, d.screen()[-400:])
        check("part restart: no notice while the code is unchanged",
              "new code: restart" not in d.screen())
        before = d.dash_pids()
        part = d.scripts / "sb-agents-dash" / "constants.py"
        check("part restart: the private copy has the parts", part.is_file(), str(part))
        part.write_text(part.read_text() + "\nPART_CHANGED_BY_TEST = True\n")
        check("part restart: the notice shows once a part changes on disk",
              d.wait_for("new code: restart", 12), d.screen()[:700])
        pos = d.find("new code: restart")
        if pos is None:
            return
        d.click(pos[0] + 2, pos[1])
        check("part restart: the dashboard comes back",
              bool(wait(lambda: d.dash_pids() and d.dash_pids() != before
                        and "ALPHA job" in d.screen(), 15)), d.screen()[-600:])
        time.sleep(1.0)
        check("part restart: it now runs the code on disk (no notice)",
              "code: restart" not in d.screen(), d.screen()[:700])
    finally:
        d.close()


SCENARIOS = {k[len("scenario_"):]: v for k, v in list(globals().items())
             if k.startswith("scenario_")}


# A run still going after this long has hung: print where every thread is and
# exit 1, so nothing that waits on the run (a job's background task, a queue
# behind that job) waits for good. Vitest's own limit is shorter.
HARD_LIMIT_SECS = 900


def main():
    faulthandler.dump_traceback_later(HARD_LIMIT_SECS, exit=True)
    binary = panel.tmux_bin()
    version = panel.tmux_version(binary) if binary else None
    if not version or version < (3, 2):
        print("SKIP: tmux 3.2+ not found")
        return 0
    names = [a for a in sys.argv[1:] if not a.startswith("-")] or list(SCENARIOS)
    for name in names:
        try:
            SCENARIOS[name]()
        except Exception as e:  # report and keep going
            check(f"{name} raised", False, repr(e))
    if FAILS:
        print(f"\n{len(FAILS)} FAILED: " + "; ".join(FAILS))
        return 1
    print("\nALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
