#!/usr/bin/env python3
"""Unit tests for the Claude rate-limit segments in scripts/cb-agents-dash.py.

format_rate_limits() turns the statusline mirror file
(~/.claude/aiw-rate-limits.json, written by .claude/statusline.sh) into the
[(text, color_pair)] segments drawn beside the RAM entry on the title row.
The dashboard also polls Anthropic's OAuth usage endpoint (headless jobs never
write the mirror) and _pick_rate_source() takes whichever source is fresher.

Run directly:  python3 tests/cb-agents/test_dash_rate_limits.py
"""

import importlib.util
import json
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

NOW = 1_800_000_000.0  # fixed "now" so reset-time formatting is stable


def mirror(five=None, seven=None, updated=NOW - 30):
    rl = {}
    if five is not None:
        rl["five_hour"] = five
    if seven is not None:
        rl["seven_day"] = seven
    return {"rate_limits": rl, "updated_at": updated, "session_id": "s"}


def texts(segs):
    return "".join(t for t, _ in segs)


class FormatRateLimits(unittest.TestCase):
    def test_both_windows_rendered_with_colors(self):
        data = mirror(
            {"used_percentage": 23.4, "resets_at": NOW + 3600},
            {"used_percentage": 91.0, "resets_at": NOW + 86400 * 3},
        )
        segs = dash.format_rate_limits(data, now=NOW)
        joined = texts(segs)
        self.assertIn("5h: 23%", joined)
        self.assertIn("7d: 91%", joined)
        colors = {t: c for t, c in segs}
        self.assertEqual(colors["5h: 23%"], dash.C_GREEN)
        self.assertEqual(colors["7d: 91%"], dash.C_RED)

    def test_yellow_at_70(self):
        data = mirror({"used_percentage": 70, "resets_at": NOW + 60})
        segs = dash.format_rate_limits(data, now=NOW)
        self.assertEqual(segs[0], ("5h: 70%", dash.C_YELLOW))

    def test_reset_time_shown_dim(self):
        resets = NOW + 3600
        data = mirror({"used_percentage": 10, "resets_at": resets})
        segs = dash.format_rate_limits(data, now=NOW)
        expected = time.strftime("%H:%M", time.localtime(resets))
        self.assertIn((f" ({expected})", dash.C_DIM), segs)

    def test_expired_window_dropped(self):
        data = mirror(
            {"used_percentage": 50, "resets_at": NOW - 1},
            {"used_percentage": 20, "resets_at": NOW + 1000},
        )
        joined = texts(dash.format_rate_limits(data, now=NOW))
        self.assertNotIn("5h", joined)
        self.assertIn("7d: 20%", joined)

    def test_missing_or_malformed_returns_empty(self):
        self.assertEqual(dash.format_rate_limits(None, now=NOW), [])
        self.assertEqual(dash.format_rate_limits({}, now=NOW), [])
        self.assertEqual(
            dash.format_rate_limits({"rate_limits": {"five_hour": {}}}, now=NOW),
            [],
        )
        bad = mirror({"used_percentage": "lots", "resets_at": NOW + 5})
        self.assertEqual(dash.format_rate_limits(bad, now=NOW), [])

    def test_stale_mirror_gets_age_note(self):
        data = mirror(
            {"used_percentage": 5, "resets_at": NOW + 5000},
            updated=NOW - 40 * 60,
        )
        segs = dash.format_rate_limits(data, now=NOW)
        self.assertEqual(segs[-1], ("  (40m old)", dash.C_DIM))

    def test_fresh_mirror_has_no_age_note(self):
        data = mirror({"used_percentage": 5, "resets_at": NOW + 5000})
        joined = texts(dash.format_rate_limits(data, now=NOW))
        self.assertNotIn("old", joined)


class GetRateLimits(unittest.TestCase):
    def setUp(self):
        self._orig_file = dash.RATE_LIMITS_FILE
        dash._rate_cache.update(segs=[], ts=float("-inf"))

    def tearDown(self):
        dash.RATE_LIMITS_FILE = self._orig_file
        dash._rate_cache.update(segs=[], ts=float("-inf"))

    def test_reads_mirror_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "aiw-rate-limits.json"
            f.write_text(json.dumps(mirror(
                {"used_percentage": 12, "resets_at": time.time() + 900},
                updated=time.time(),
            )))
            dash.RATE_LIMITS_FILE = f
            self.assertIn("5h: 12%", texts(dash._get_rate_limits()))

    def test_missing_file_is_empty(self):
        dash.RATE_LIMITS_FILE = Path("/nonexistent/aiw-rate-limits.json")
        self.assertEqual(dash._get_rate_limits(), [])


if __name__ == "__main__":
    unittest.main()
