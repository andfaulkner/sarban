#!/usr/bin/env python3
"""Unit tests of verify_tui.py: the seed copy, cells, regions, the cell diff,
the verdict and the golden update. No terminal is needed; the frames
themselves are checked by running verify_tui.py (see verify-tui.test.ts)."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_tui as vt  # noqa: E402

NOW = 1_800_000_000.0   # 2027-01-15T08:00:00Z


class SeedTests(unittest.TestCase):
    def test_offset_is_a_time_before_or_after_now(self):
        self.assertEqual(vt.offset_time("-1d2h3m4s", NOW), "2027-01-14T05:56:56.000Z")
        self.assertEqual(vt.offset_time("+90s", NOW), "2027-01-15T08:01:30.000Z")

    def test_resolve_fills_offsets_and_the_project_everywhere(self):
        seed = {"jobs": {"a": {"createdAt": "-1d", "cwd": "{PROJECT}/sub", "n": 3,
                               "name": "-not an offset", "list": ["-2h", "x"]}}}
        got = vt.resolve_seed(seed, NOW, "/p")
        self.assertEqual(got["jobs"]["a"], {
            "createdAt": "2027-01-14T08:00:00.000Z", "cwd": "/p/sub", "n": 3,
            "name": "-not an offset", "list": ["2027-01-15T06:00:00.000Z", "x"]})
        self.assertEqual(seed["jobs"]["a"]["createdAt"], "-1d")

    def test_build_root_writes_what_the_dashboard_reads(self):
        seed = {"prefs": {"sort_mode": "name"}, "pins": ["j1"], "sidecar": {"j1": {"done": True}},
                "jobs": {"j1": {"name": "One", "state": "stopped", "updatedAt": "-3d"},
                         "j2": {"name": "Two", "cwd": "/elsewhere"}}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vt.build_root(seed, root, NOW)
            one = json.loads((root / "jobs/j1/state.json").read_text())
            two = json.loads((root / "jobs/j2/state.json").read_text())
            self.assertEqual(one["cwd"], str(root / "project"))
            self.assertEqual((one["state"], one["backend"], one["sessionId"]),
                             ("stopped", "daemon", "j1-sess"))
            self.assertEqual(one["updatedAt"], "2027-01-12T08:00:00.000Z")
            self.assertEqual((two["state"], two["cwd"]), ("done", "/elsewhere"))
            self.assertEqual(json.loads((root / "jobs/pins.json").read_text()), ["j1"])
            self.assertEqual(json.loads((root / "jobs/groups.json").read_text()), [])
            self.assertEqual(json.loads((root / "state/sidecar.json").read_text()),
                             {"j1": {"done": True}})
            self.assertEqual(json.loads((root / "state/prefs.json").read_text()),
                             {"sort_mode": "name"})
            self.assertTrue((root / "project").is_dir())

    def test_the_dashboard_env_stays_inside_the_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = vt.dash_env(Path(tmp))
            for key in ("HOME", "SB_AGENTS_DASH_PREFS", "SB_AGENTS_JOBS_DIR", "SB_AGENTS_SIDECAR",
                        "SB_AGENTS_VIEWS", "SB_AGENTS_TURNS_DIR", "SB_AGENTS_CLAUDE_HOME",
                        "SB_AGENTS_CLAUDE_SETTINGS", "SBAGENTS_CONFIG_DIR", "XDG_CONFIG_HOME"):
                self.assertTrue(env[key].startswith(tmp), key)
            self.assertEqual(env["SB_AGENTS_PANEL"], "0")

    def test_the_committed_seed_and_tour_are_usable(self):
        seed = json.loads(vt.SEED_FILE.read_text())
        tour = json.loads(vt.TOUR_FILE.read_text())
        self.assertTrue(seed["jobs"])
        names = [step["name"] for step in tour["steps"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all("__" not in name for name in names))
        for size in (vt.size_of(w) for w in vt.DEFAULT_WIDTHS):
            for step in vt.steps_for(tour, size):
                self.assertTrue((vt.GOLDEN_DIR / vt.frame_name(size, step["name"])).exists(),
                                (size, step["name"]))


class NormalizeTests(unittest.TestCase):
    def test_dates_are_masked_in_place(self):
        line = "  a1  done   26-12-13 04:15    2d   26-12-01"
        got = vt.normalize("top\n" + line + "\n").splitlines()[1]
        self.assertEqual(got, "  a1  done   YY-MM-DD HH:MM    2d   YY-MM-DD")
        self.assertEqual(len(got), len(line))


class CellTests(unittest.TestCase):
    def test_plain_text_is_padded_to_the_width(self):
        self.assertEqual(vt.to_cells("ab", 4), ["a", "b", " ", " "])

    def test_a_wide_character_takes_two_cells(self):
        self.assertEqual(vt.to_cells("a✅b", 4), ["a", "✅", "", "b"])

    def test_a_variation_selector_widens_and_stays_with_its_character(self):
        self.assertEqual(vt.to_cells("⚠️x", 3), ["⚠️", "", "x"])

    def test_a_combining_mark_takes_no_cell(self):
        self.assertEqual(vt.to_cells("éx", 2), ["é", "x"])

    def test_frame_cells_pads_rows_to_the_height(self):
        rows = vt.frame_cells("ab\n\nc\n", 2, 4)
        self.assertEqual(rows, [["a", "b"], [" ", " "], ["c", " "], [" ", " "]])


class RegionTests(unittest.TestCase):
    def test_rows_and_columns(self):
        r = vt.parse_region("r2-4,c10-19")
        self.assertEqual((r.size, r.step, r.rows, r.cols), ("", "*", (2, 4), (10, 19)))
        self.assertTrue(r.covers("80x24", "01-landing", 2, 10))
        self.assertTrue(r.covers("200x50", "09-search", 4, 19))
        self.assertFalse(r.covers("80x24", "01-landing", 5, 10))
        self.assertFalse(r.covers("80x24", "01-landing", 2, 20))

    def test_a_missing_part_means_every_row_or_column(self):
        self.assertTrue(vt.parse_region("r3").covers("80x24", "x", 3, 79))
        self.assertTrue(vt.parse_region("c5..6").covers("80x24", "x", 23, 6))
        self.assertFalse(vt.parse_region("c5..6").covers("80x24", "x", 23, 7))
        self.assertTrue(vt.parse_region("all").covers("80x24", "x", 0, 0))

    def test_negative_numbers_count_from_the_bottom_and_right(self):
        footer = vt.parse_region("r-1")
        self.assertTrue(footer.covers("80x24", "x", 23, 0))
        self.assertTrue(footer.covers("120x40", "x", 39, 0))
        self.assertFalse(footer.covers("120x40", "x", 23, 0))
        last_two = vt.parse_region("r-2--1,c-10--1")
        self.assertTrue(last_two.covers("80x24", "x", 22, 70))
        self.assertFalse(last_two.covers("80x24", "x", 21, 70))
        self.assertFalse(last_two.covers("80x24", "x", 22, 69))

    def test_size_and_step_narrow_a_region(self):
        r = vt.parse_region("80:03-*:r1")
        self.assertTrue(r.covers("80x24", "03-help", 1, 0))
        self.assertFalse(r.covers("120x40", "03-help", 1, 0))
        self.assertFalse(r.covers("80x24", "04-settings", 1, 0))
        self.assertTrue(vt.parse_region("120x40:all").covers("120x40", "x", 9, 9))
        self.assertFalse(vt.parse_region("120x24:all").covers("120x40", "x", 9, 9))
        self.assertTrue(vt.parse_region("03-help:all").covers("200x50", "03-help", 0, 0))

    def test_a_bad_spec_is_refused(self):
        for spec in ("", "rows 3", "r1,c", "80:120:r1", "a:b:r1", "x1-2"):
            with self.assertRaises(ValueError, msg=spec):
                vt.parse_region(spec)


class DiffTests(unittest.TestCase):
    SIZE = "10x3"

    def diff(self, old, new, *specs):
        return vt.diff_frames(old, new, self.SIZE, "s", [vt.parse_region(s) for s in specs])

    def test_equal_frames_have_no_runs(self):
        self.assertEqual(self.diff("abc\n", "abc\n"), [])
        self.assertEqual(self.diff("abc\n", "abc   \n\n"), [])

    def test_a_run_names_its_row_and_columns(self):
        runs = self.diff("top\nabcdef\n", "top\nabXYef\n")
        self.assertEqual([(r.row, r.col, r.end, r.old, r.new) for r in runs], [(1, 2, 3, "cd", "XY")])
        self.assertEqual(runs[0].text(), 'r1 c2-3  "cd" -> "XY"')

    def test_one_cell_and_two_runs_on_a_row(self):
        runs = self.diff("abcdef\n", "Xbcdeg\n")
        self.assertEqual([(r.col, r.end) for r in runs], [(0, 0), (5, 5)])
        self.assertEqual(runs[0].text(), 'r0 c0  "a" -> "X"')

    def test_text_past_the_end_of_a_line_and_new_rows_count(self):
        runs = self.diff("ab\n", "abcd\n\nz\n")
        self.assertEqual([(r.row, r.col, r.end, r.old, r.new) for r in runs],
                         [(0, 2, 3, "  ", "cd"), (2, 0, 0, " ", "z")])

    def test_columns_are_cells_not_characters(self):
        runs = self.diff("✅ ab\n", "✅ aX\n")
        self.assertEqual([(r.col, r.end) for r in runs], [(4, 4)])
        runs = self.diff("x  ab\n", "✅ ab\n")
        self.assertEqual([(r.col, r.end, r.old, r.new) for r in runs], [(0, 1, "x ", "✅")])

    def test_a_run_is_split_where_the_expected_region_ends(self):
        runs = self.diff("abcdef\n", "ABCDEF\n", "r0,c0-2")
        self.assertEqual([(r.col, r.end, r.expected) for r in runs], [(0, 2, True), (3, 5, False)])
        self.assertTrue(all(r.expected for r in self.diff("abcdef\n", "ABCDEF\n", "r0")))
        self.assertFalse(any(r.expected for r in self.diff("abcdef\n", "ABCDEF\n")))


class VerdictTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.golden = Path(self.tmp.name) / "frames"
        self.golden.mkdir()
        (self.golden / "10x3__a.txt").write_text("one\ntwo\nend\n")
        (self.golden / "10x3__b.txt").write_text("same\n")
        (self.golden / "10x3__gone.txt").write_text("old\n")
        (self.golden / "20x3__other.txt").write_text("another size\n")
        self.frames = {"10x3__a.txt": "one\ntWo\nEND\n", "10x3__b.txt": "same\n",
                       "10x3__c.txt": "fresh\n"}

    def compare(self, *specs):
        return vt.compare(self.frames, self.golden, [vt.parse_region(s) for s in specs], ["10x3"])

    def by_name(self, results):
        return {r.name: r for r in results}

    def test_statuses(self):
        got = self.by_name(self.compare())
        self.assertEqual({n: r.status for n, r in got.items()}, {
            "10x3__a.txt": "changed", "10x3__b.txt": "same", "10x3__c.txt": "new",
            "10x3__gone.txt": "stale"})
        self.assertEqual((got["10x3__a.txt"].inside, got["10x3__a.txt"].outside), (0, 4))

    def test_a_change_outside_the_region_fails(self):
        del self.frames["10x3__c.txt"]
        (self.golden / "10x3__gone.txt").unlink()
        self.assertFalse(vt.passed(self.compare()))
        self.assertFalse(vt.passed(self.compare("r1")))
        self.assertTrue(vt.passed(self.compare("r1", "r-1")))
        self.assertTrue(vt.passed(self.compare("a:all")))
        self.assertFalse(vt.passed(self.compare("b:all")))

    def test_a_missing_or_stale_golden_fails(self):
        self.assertFalse(vt.passed(self.compare("all")))

    def test_the_report_lists_only_changed_cells(self):
        text = vt.report(self.compare("r1"), [vt.parse_region("r1")])
        self.assertIn('10x3 a: 4 changed cells\n  r1 c1  "w" -> "W"\n'
                      '  r2 c0-2  "end" -> "END"   <-- outside the expected region', text)
        self.assertIn("10x3 c: no golden frame", text)
        self.assertIn("10x3 gone: golden frame with no tour step", text)
        self.assertNotIn("10x3 b", text)
        self.assertIn("4 frames: 1 match, 1 changed (1 cells inside the expected region, 3 outside)"
                      ", 2 without a matching golden", text)

    def test_rows_prints_each_changed_row_before_and_after(self):
        text = vt.report(self.compare(), show_rows=True)
        self.assertIn('  r2 c0-2  "end" -> "END"\n'
                      "  - r1  |two\n  + r1  |tWo\n  - r2  |end\n  + r2  |END\n", text)
        self.assertNotIn("|one", text)
        self.assertNotIn("  - r", vt.report(self.compare()))

    def test_update_is_refused_while_a_change_is_outside(self):
        results = self.compare("r1")
        self.assertEqual(vt.update_goldens(results, self.frames, self.golden), [])
        self.assertEqual((self.golden / "10x3__a.txt").read_text(), "one\ntwo\nend\n")
        self.assertFalse((self.golden / "10x3__c.txt").exists())

    def test_update_writes_changed_and_new_frames_and_drops_stale_ones(self):
        results = self.compare("a:all")
        touched = vt.update_goldens(results, self.frames, self.golden)
        self.assertEqual(sorted(p.name for p in touched),
                         ["10x3__a.txt", "10x3__c.txt", "10x3__gone.txt"])
        self.assertEqual((self.golden / "10x3__a.txt").read_text(), "one\ntWo\nEND\n")
        self.assertEqual((self.golden / "10x3__c.txt").read_text(), "fresh\n")
        self.assertFalse((self.golden / "10x3__gone.txt").exists())
        self.assertTrue((self.golden / "20x3__other.txt").exists())
        self.assertTrue(vt.passed(self.compare()))

    def test_force_writes_whatever_changed(self):
        vt.update_goldens(self.compare(), self.frames, self.golden, force=True)
        self.assertEqual((self.golden / "10x3__a.txt").read_text(), "one\ntWo\nEND\n")


class CommandLineTests(unittest.TestCase):
    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = vt.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_list_prints_the_steps(self):
        code, out, _ = self.run_main("--list")
        self.assertEqual(code, vt.EXIT_OK)
        self.assertIn("01-landing", out)

    def test_a_bad_region_or_width_is_an_error_not_a_frame_change(self):
        code, _, err = self.run_main("--expect", "nonsense")
        self.assertEqual(code, vt.EXIT_ERROR)
        self.assertIn("bad region", err)
        self.assertEqual(self.run_main("--widths", "wide")[0], vt.EXIT_ERROR)

    def test_sizes(self):
        self.assertEqual([vt.size_of(w) for w in (80, 120, 200, 100)],
                         ["80x24", "120x40", "200x50", "100x40"])
        self.assertEqual(vt.split_frame_name("120x40__03-help.txt"), ("120x40", "03-help"))

    def test_a_step_can_be_limited_to_some_widths(self):
        tour = {"steps": [{"name": "a"}, {"name": "b", "sizes": [200]}, {"name": "c", "sizes": ["80x24"]}]}
        self.assertEqual([s["name"] for s in vt.steps_for(tour, "80x24")], ["a", "c"])
        self.assertEqual([s["name"] for s in vt.steps_for(tour, "200x50")], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
