#!/usr/bin/env python3
"""Golden frame snapshots of the Jira board, driven through ht (headless terminal).

UPDATE_GOLDEN=1 rewrites the goldens. Frames pin today's rendering, defects included;
a redesign step must change them deliberately.
"""

import os

# These suites assert full-screen menu layouts; test_dash_modal_menus.py covers the modal box.
os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ht_frames as hf  # noqa: E402

GOLDEN_DIR = Path(__file__).parent / "fixtures" / "jira-frames"
UPDATE = os.environ.get("UPDATE_GOLDEN") == "1"
HT_MISSING = shutil.which("ht") is None
SKIP_REASON = "ht not installed: brew install montanaflynn/tap/ht"

MAIN_SIZES = ("80x24", "60x24")
EXTRA_SIZES = ("120x40", "200x50", "40x24")
TALL_SIZE = "80x40"
NARROW_BELOW = 79


class Step(NamedTuple):
    name: str
    keys: tuple
    sizes: tuple | None = MAIN_SIZES
    min_cl: int = 1
    prefix: str = "board"
    only_cl: int | None = None


class Scenario(NamedTuple):
    name: str
    cl: int
    sizes: tuple
    steps: tuple


STEPS = (
    Step("01-landing", (), sizes=MAIN_SIZES + EXTRA_SIZES),
    Step("02-cursor207", ("<Home>", "<Down>"), sizes=MAIN_SIZES + EXTRA_SIZES),
    Step("01-enter-207", ("<CR>",), sizes=("80x24",), prefix="modal", only_cl=1),
    Step("03-folded", ("<Left>",), min_cl=2),
    Step("04-tab-groups", ("<Tab>",) * 3, min_cl=2),
    Step("05-review-group", ("<Home>", "<Tab>", "<Tab>") + ("<Down>",) * 6, min_cl=2),
    Step("06-filter-nomatch", ("/", "nomatch", "<CR>"), sizes=("80x24",), min_cl=2),
    Step("07-help-p1", ("<Esc>", "?"), sizes=("80x24",), min_cl=2),
    Step("08-expanded", ("<Esc>", "<Home>", "<Right>", "<Down>", "e"), sizes=("80x24",), min_cl=2),
    Step("09-expanded-next-row", ("<Home>", "<Down>", "e"), sizes=(TALL_SIZE,), min_cl=2),
)

SCENARIOS = (
    Scenario("board", 1, MAIN_SIZES + EXTRA_SIZES, tuple(s for s in STEPS if s.min_cl <= 1 and s.only_cl in (None, 1))),
    Scenario("board", 2, MAIN_SIZES + (TALL_SIZE,), tuple(s for s in STEPS if s.only_cl in (None, 2))),
)


class StateScenario(NamedTuple):
    frame: str
    state: str
    cache: str
    creds: str
    marker: str
    settle: float = 0.0


STATE_SCENARIOS = (
    StateScenario("nocreds__80x24__cl1__01-empty", "ok", "auto", "no", "No Jira credentials"),
    StateScenario("sync-auth__80x24__cl1__01-settled", "auth", "auto", "yes", "jira:"),
    StateScenario("sync-rate__80x24__cl1__01-settled", "rate", "auto", "yes", "jira:"),
    StateScenario("sync-down__80x24__cl1__01-settled", "down", "auto", "yes", "jira:"),
    StateScenario("sync-hang__80x24__cl1__01-syncing", "hang", "auto", "yes", "syncing…", 3.0),
    StateScenario("sync-hang-nocache__80x24__cl1__01-first-sync", "hang", "none", "yes",
                  "Syncing your tickets…", 3.0),
)


def capture_state(spec: StateScenario) -> dict:
    root = Path(tempfile.mkdtemp(prefix="sb-jira-frames-"))
    seed = hf.Seed(root, state=spec.state, cl=1, cache=spec.cache, creds=spec.creds)
    dash = hf.Dash(seed.frame_env, spec.frame.split("__")[0], "80x24")
    try:
        if not dash.wait_synced(40, marker=spec.marker):
            raise RuntimeError("never showed %r:\n%s" % (spec.marker, dash.view()))
        time.sleep(spec.settle)
        return {spec.frame + ".txt": hf.normalize_frame(dash.view())}
    finally:
        dash.close()
        seed.stop()
        shutil.rmtree(root, ignore_errors=True)


def golden_path(frame_name: str) -> Path:
    return GOLDEN_DIR / frame_name


def capture_board(scenario: Scenario, size: str, fenv: hf.FrameEnv) -> dict:
    dash = hf.Dash(fenv, "%s-%s-cl%d" % (scenario.name, size, scenario.cl), size)
    frames = {}
    try:
        narrow = int(size.split("x")[0]) < NARROW_BELOW
        if not dash.wait_synced(40, marker="PROJ-207" if narrow else ""):
            raise RuntimeError("board never finished its first sync:\n" + dash.view())
        for step in scenario.steps:
            if size not in scenario.sizes or size not in (step.sizes or scenario.sizes):
                continue
            for key in step.keys:
                dash.send(key)
            name = "%s__%s__cl%d__%s.txt" % (step.prefix, size, scenario.cl, step.name)
            frames[name] = hf.normalize_frame(dash.view())
    finally:
        dash.close()
    return frames


def capture_plain(fenv: hf.FrameEnv) -> dict:
    env = fenv.env()
    env["COLUMNS"] = "80"
    r = subprocess.run(
        [sys.executable, str(hf.DASH), "--render", "--tab", "jira", "--jira-from-cache",
         "--color", "never", "--hyperlinks", "never", "--width", "80"],
        env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    if r.returncode:
        raise RuntimeError(r.stderr)
    return {"plain__80.txt": hf.normalize_frame(r.stdout)}


@unittest.skipIf(HT_MISSING, SKIP_REASON)
class JiraFrameGoldens(unittest.TestCase):
    frames: dict = {}
    roots: list = []

    @classmethod
    def setUpClass(cls):
        cls.frames = {}
        jobs = [(sc, size) for sc in SCENARIOS for size in sc.sizes]
        with ThreadPoolExecutor(max_workers=len(jobs) + len(STATE_SCENARIOS)) as pool:
            states = [pool.submit(capture_state, spec) for spec in STATE_SCENARIOS]
            for frames in pool.map(lambda j: cls.run_job(*j), jobs):
                cls.frames.update(frames)
            for future in states:
                cls.frames.update(future.result())

    @classmethod
    def run_job(cls, scenario: Scenario, size: str) -> dict:
        t0 = time.time()
        root = Path(tempfile.mkdtemp(prefix="sb-jira-frames-"))
        cls.roots.append(root)
        seed = hf.Seed(root, state="ok", cl=scenario.cl)
        try:
            frames = capture_board(scenario, size, seed.frame_env)
            if scenario.cl == 2 and size == MAIN_SIZES[0]:
                frames.update(capture_plain(seed.frame_env))
        finally:
            seed.stop()
        print("%s %s cl%d: %.1fs" % (scenario.name, size, scenario.cl, time.time() - t0),
              file=sys.stderr)
        return frames

    @classmethod
    def tearDownClass(cls):
        for root in cls.roots:
            shutil.rmtree(root, ignore_errors=True)

    def test_frames_match_goldens(self):
        for name, actual in sorted(self.frames.items()):
            with self.subTest(frame=name):
                path = golden_path(name)
                if UPDATE:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(actual)
                    continue
                if not path.exists():
                    self.fail("missing golden %s: run UPDATE_GOLDEN=1" % name)
                expected = path.read_text()
                if expected != actual:
                    self.fail("frame %s differs:\n%s" % (name, hf.frame_diff(expected, actual, name)))


class PinnedDefects(unittest.TestCase):
    def frame(self, name):
        path = golden_path(name)
        if not path.exists():
            self.skipTest("golden %s not generated" % name)
        return path.read_text()

    def boards(self):
        paths = sorted(GOLDEN_DIR.glob("board__*.txt"))
        if not paths:
            self.skipTest("goldens not generated")
        return paths

    def test_d1_current_row_shows_pr_label_and_job_count(self):
        for cl in (1, 2):
            lines = self.frame("board__80x24__cl%d__02-cursor207.txt" % cl).splitlines()
            row = next(l for l in lines if "PROJ-207" in l)
            self.assertIn("MWA#547✓A ⚙2", row, cl)

    def test_d2_ghost_cue_survives(self):
        self.assertTrue(any("↷ unassigned" in p.read_text() for p in self.boards()))

    def test_d7_modal_shows_description_at_80x24(self):
        text = self.frame("modal__80x24__cl1__01-enter-207.txt")
        self.assertIn("Description", text)
        self.assertIn("Background", text)
        self.assertNotIn("h2.", text)

    def test_d3_no_orphan_links_row(self):
        for path in self.boards():
            self.assertNotIn("(no PRs or jobs)", path.read_text(), path.name)

    def test_d4_no_scroll_markers(self):
        for path in self.boards():
            text = path.read_text()
            self.assertNotIn("‹", text, path.name)
            self.assertNotIn("›", text, path.name)

    def test_d6_footer_lists_core_hints_and_help(self):
        landing80 = self.frame("board__80x24__cl2__01-landing.txt").splitlines()[-1]
        self.assertEqual(
            landing80,
            " Enter=view  s=status  a=assign  n=implement  /=filter  F=preset  .=menu  ?=help")
        landing60 = self.frame("board__60x24__cl2__01-landing.txt").splitlines()[-1]
        self.assertTrue(landing60.endswith("?=help"), landing60)

    def test_d8_help_page_wraps_and_footer_names_keys(self):
        lines = self.frame("board__80x24__cl2__07-help-p1.txt").splitlines()
        self.assertIn("Esc/q close", lines[-1])
        self.assertTrue(all(len(l) <= 80 for l in lines))

    def test_d9_plain_matches_rows(self):
        plain = self.frame("plain__80.txt").splitlines()
        row = next(l for l in plain if "PROJ-207" in l)
        tui = next(l for l in self.frame("board__80x24__cl1__02-cursor207.txt").splitlines()
                   if "PROJ-207" in l)
        self.assertEqual(row.rstrip(), tui.rstrip())
        self.assertIn("MWA#547✓A ⚙2", row)
        self.assertIn("◷12d", row)
        self.assertIn("✹ !!!", row)
        ages = {key: next(l for l in plain if key in l).rstrip().rfind(" ") for key in ("PROJ-103 ", "PROJ-102 ", "PROJ-104 ")}
        self.assertEqual(len(set(ages.values())), 1, ages)

    def test_g12_nocreds_says_it_once(self):
        lines = self.frame("nocreds__80x24__cl1__01-empty.txt").splitlines()
        self.assertEqual(sum("JIRA_EMAIL" in l for l in lines), 1)
        self.assertTrue(lines[-1].startswith(" Enter=set credentials"), lines[-1])
        self.assertEqual(lines[4].strip(), "")

    def test_g15_errno_stripped(self):
        text = self.frame("sync-down__80x24__cl1__01-settled.txt")
        self.assertIn("Jira unreachable", text)
        self.assertNotIn("Errno", text)

    def test_g6_no_per_row_no_pr(self):
        for path in self.boards():
            for line in path.read_text().splitlines():
                if "no PR" in line:
                    self.assertTrue(line.startswith(("▾ ", "▸ ")) and "· " in line, (path.name, line))

    def test_g7_title_counts(self):
        title = self.frame("board__200x50__cl1__01-landing.txt").splitlines()[2]
        self.assertIn("─ 59 tickets · 34 in progress · 2 blocked", title)

    def test_g10_expanded_row_uses_full_width(self):
        lines = self.frame("board__80x40__cl2__09-expanded-next-row.txt").splitlines()
        first = next(i for i, l in enumerate(lines) if "PROJ-207" in l)
        nxt = next(i for i, l in enumerate(lines) if l.startswith("📌  PROJ-208"))
        self.assertGreater(nxt - first, 2)
        summary_x = 15
        described = lines[first + 1:nxt]
        for line in described:
            self.assertEqual(line[:summary_x].strip(), "", line)
        self.assertGreater(sum(1 for line in described if line.strip()), 5)
        self.assertEqual(lines[nxt].index("PROJ-208"), lines[first].index("PROJ-207"))


if __name__ == "__main__":
    unittest.main()
