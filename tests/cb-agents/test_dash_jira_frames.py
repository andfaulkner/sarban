#!/usr/bin/env python3
"""Golden frame snapshots of the Jira board, driven through ht (headless terminal).

UPDATE_GOLDEN=1 rewrites the goldens. Frames pin today's rendering, defects included;
a redesign step must change them deliberately.
"""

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

ALL_SIZES = ("80x24", "60x24")


class Step(NamedTuple):
    name: str
    keys: tuple
    sizes: tuple = ALL_SIZES
    min_cl: int = 1


class Scenario(NamedTuple):
    name: str
    cl: int
    steps: tuple


STEPS = (
    Step("01-landing", ()),
    Step("02-cursor207", ("<Home>",)),
    Step("03-collapsed", ("<Left>", "x"), min_cl=2),
    Step("04-hscroll-last", ("x",) + ("<Right>",) * 8, min_cl=2),
    Step("05-review-col", ("<Left>",) * 8 + ("<Right>",) * 3, min_cl=2),
    Step("06-filter-nomatch", ("/", "nomatch", "<CR>"), sizes=("80x24",), min_cl=2),
    Step("07-help-p1", ("<Esc>", "?"), sizes=("80x24",), min_cl=2),
)

SCENARIOS = tuple(Scenario("board", cl, tuple(s for s in STEPS if cl >= s.min_cl)) for cl in (1, 2))


def golden_path(frame_name: str) -> Path:
    return GOLDEN_DIR / frame_name


def capture_board(scenario: Scenario, size: str, fenv: hf.FrameEnv) -> dict:
    dash = hf.Dash(fenv, "%s-%s-cl%d" % (scenario.name, size, scenario.cl), size)
    frames = {}
    try:
        if not dash.wait_synced(40):
            raise RuntimeError("board never finished its first sync:\n" + dash.view())
        for step in scenario.steps:
            if size not in step.sizes:
                continue
            for key in step.keys:
                dash.send(key)
            name = "%s__%s__cl%d__%s.txt" % (scenario.name, size, scenario.cl, step.name)
            frames[name] = hf.normalize_frame(dash.view())
    finally:
        dash.close()
    return frames


def capture_plain(fenv: hf.FrameEnv) -> dict:
    env = fenv.env()
    env["COLUMNS"] = "80"
    r = subprocess.run(
        ["python3", str(hf.DASH), "--render", "--tab", "jira", "--jira-from-cache",
         "--color", "never", "--hyperlinks", "never"],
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
        jobs = [(sc, size) for sc in SCENARIOS for size in ALL_SIZES]
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            for frames in pool.map(lambda j: cls.run_job(*j), jobs):
                cls.frames.update(frames)

    @classmethod
    def run_job(cls, scenario: Scenario, size: str) -> dict:
        t0 = time.time()
        root = Path(tempfile.mkdtemp(prefix="cb-jira-frames-"))
        cls.roots.append(root)
        seed = hf.Seed(root, state="ok", cl=scenario.cl)
        try:
            frames = capture_board(scenario, size, seed.frame_env)
            if scenario.cl == 2 and size == ALL_SIZES[0]:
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

    def test_d1_current_row_keeps_job_count_over_long_pr_label(self):
        lines = self.frame("board__80x24__cl2__02-cursor207.txt").splitlines()
        row = next(l for l in lines if "PAYM-207" in l)
        self.assertIn("🔥 PAYM-207 ⚙2", row)
        self.assertNotIn("MPW#547", row)

    def test_d3_no_orphan_links_row(self):
        for path in sorted(GOLDEN_DIR.glob("board__*__cl2__*.txt")):
            self.assertNotIn("(no PRs or jobs)", path.read_text(), path.name)

    def test_d4_scroll_marker_leaves_header_intact(self):
        lines = self.frame("board__80x24__cl2__04-hscroll-last.txt").splitlines()
        header = next(l for l in lines if "Deployed (2)" in l)
        self.assertTrue(header.startswith("Deployed (2)"), header)
        rule = lines[lines.index(header) + 1]
        self.assertTrue(rule.startswith("‹"), rule)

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


if __name__ == "__main__":
    unittest.main()
