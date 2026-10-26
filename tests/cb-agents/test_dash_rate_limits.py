#!/usr/bin/env python3
"""Unit tests for the Claude rate-limit segments in scripts/cb-agents-dash.py.

format_rate_limits() turns the statusline mirror file
(~/.claude/aiw-rate-limits.json, written by .claude/statusline.sh) into the
[(text, color_pair)] segments drawn beside the RAM entry on the title row.
The dashboard also polls Anthropic's OAuth usage endpoint (headless jobs never
write the mirror) and _pick_rate_source() takes whichever source is fresher.

Run directly:  python3 tests/cb-agents/test_dash_rate_limits.py
"""

import datetime
import importlib.util
import json
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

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


FRESH_POLL = {"data": {}, "next": 0.0, "thread": None, "token": ""}


def reset_poll():
    dash._usage_poll.clear()
    dash._usage_poll.update(FRESH_POLL)


class PollIsolated(unittest.TestCase):
    def setUp(self):
        self._orig_secs = dash.USAGE_POLL_SECS
        self._orig_poll = dict(dash._usage_poll)
        dash.USAGE_POLL_SECS = 0
        reset_poll()

    def tearDown(self):
        dash.USAGE_POLL_SECS = self._orig_secs
        dash._usage_poll.clear()
        dash._usage_poll.update(self._orig_poll)


class GetRateLimits(PollIsolated):
    def setUp(self):
        super().setUp()
        self._orig_file = dash.RATE_LIMITS_FILE
        dash._rate_cache.update(segs=[], ts=float("-inf"))

    def tearDown(self):
        dash.RATE_LIMITS_FILE = self._orig_file
        dash._rate_cache.update(segs=[], ts=float("-inf"))
        super().tearDown()

    def _write_mirror(self, d, pct, updated):
        f = Path(d) / "aiw-rate-limits.json"
        f.write_text(json.dumps(mirror(
            {"used_percentage": pct, "resets_at": time.time() + 900},
            updated=updated,
        )))
        dash.RATE_LIMITS_FILE = f

    def _live(self, pct, updated):
        dash._usage_poll["data"] = {
            "rate_limits": {"five_hour": {
                "used_percentage": pct, "resets_at": time.time() + 900}},
            "updated_at": updated, "source": "usage",
        }

    def test_reads_mirror_file(self):
        with tempfile.TemporaryDirectory() as d:
            self._write_mirror(d, 12, time.time())
            self.assertIn("5h: 12%", texts(dash._get_rate_limits()))

    def test_missing_file_is_empty(self):
        dash.RATE_LIMITS_FILE = Path("/nonexistent/aiw-rate-limits.json")
        self.assertEqual(dash._get_rate_limits(), [])

    def test_live_newer_than_mirror_wins(self):
        with tempfile.TemporaryDirectory() as d:
            self._write_mirror(d, 12, time.time() - 600)
            self._live(88, time.time())
            self.assertIn("5h: 88%", texts(dash._get_rate_limits()))

    def test_mirror_newer_than_live_wins(self):
        with tempfile.TemporaryDirectory() as d:
            self._write_mirror(d, 12, time.time())
            self._live(88, time.time() - 600)
            self.assertIn("5h: 12%", texts(dash._get_rate_limits()))

    def test_live_alone_without_mirror_file(self):
        dash.RATE_LIMITS_FILE = Path("/nonexistent/aiw-rate-limits.json")
        self._live(41, time.time())
        self.assertIn("5h: 41%", texts(dash._get_rate_limits()))


class UsageToMirror(unittest.TestCase):
    def test_maps_utilization_and_reset(self):
        iso = "2026-10-26T06:00:00.063985+00:00"
        out = dash.usage_to_mirror({
            "five_hour": {"utilization": 91.0, "resets_at": iso},
            "seven_day": {"utilization": 79, "resets_at": "2026-10-26T18:00:00+00:00"},
        }, now=NOW)
        five = out["rate_limits"]["five_hour"]
        self.assertEqual(five["used_percentage"], 91.0)
        self.assertEqual(five["resets_at"],
                         datetime.datetime.fromisoformat(iso).timestamp())
        self.assertEqual(out["rate_limits"]["seven_day"]["used_percentage"], 79.0)
        self.assertEqual(out["updated_at"], NOW)
        self.assertEqual(out["source"], "usage")

    def test_null_utilization_window_omitted(self):
        out = dash.usage_to_mirror({
            "five_hour": {"utilization": None, "resets_at": None},
            "seven_day": {"utilization": 5, "resets_at": None},
        }, now=NOW)
        self.assertNotIn("five_hour", out["rate_limits"])
        self.assertIn("seven_day", out["rate_limits"])

    def test_unparsable_reset_omitted_percentage_kept(self):
        out = dash.usage_to_mirror(
            {"five_hour": {"utilization": 30, "resets_at": "soon"}}, now=NOW)
        self.assertEqual(out["rate_limits"]["five_hour"], {"used_percentage": 30.0})

    def test_non_dict_is_empty(self):
        self.assertEqual(dash.usage_to_mirror(None), {})
        self.assertEqual(dash.usage_to_mirror([1]), {})


class PickRateSource(unittest.TestCase):
    def test_live_newer(self):
        live, mir = {"updated_at": 10, "x": 1}, {"updated_at": 5}
        self.assertIs(dash._pick_rate_source(live, mir), live)

    def test_mirror_newer(self):
        live, mir = {"updated_at": 5}, {"updated_at": 10, "x": 1}
        self.assertIs(dash._pick_rate_source(live, mir), mir)

    def test_missing_updated_at_loses(self):
        live, mir = {"rate_limits": {}}, {"updated_at": 1}
        self.assertIs(dash._pick_rate_source(live, mir), mir)
        self.assertIs(dash._pick_rate_source(mir, live), mir)

    def test_both_empty(self):
        self.assertEqual(dash._pick_rate_source({}, {}), {})
        self.assertEqual(dash._pick_rate_source(None, None), {})


class ClaudeCodeOauthToken(unittest.TestCase):
    def _token(self, creds):
        runner = lambda *a, **k: SimpleNamespace(returncode=1, stdout="")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "creds.json"
            p.write_text(json.dumps(creds))
            return dash.claude_code_oauth_token(runner=runner, credentials_path=p)

    def test_valid(self):
        exp = (time.time() + 3600) * 1000
        self.assertEqual(self._token(
            {"claudeAiOauth": {"accessToken": "tok", "expiresAt": exp}}), "tok")

    def test_expired(self):
        exp = (time.time() - 3600) * 1000
        self.assertEqual(self._token(
            {"claudeAiOauth": {"accessToken": "tok", "expiresAt": exp}}), "")

    def test_no_oauth_entry(self):
        self.assertEqual(self._token({"mcpOAuth": {}}), "")


class FakeResp:
    def __init__(self, body):
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._body


class FetchClaudeUsage(unittest.TestCase):
    def test_returns_dict_and_sends_headers(self):
        seen = []

        def opener(req, timeout=None):
            seen.append(req)
            return FakeResp(b'{"five_hour": {"utilization": 1}}')

        out = dash.fetch_claude_usage("tok", opener=opener)
        self.assertEqual(out, {"five_hour": {"utilization": 1}})
        self.assertEqual(seen[0].get_header("Anthropic-beta"), "oauth-2025-04-20")
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer tok")

    def test_url_error_is_none(self):
        def opener(req, timeout=None):
            raise urllib.error.URLError("down")
        self.assertIsNone(dash.fetch_claude_usage("tok", opener=opener))

    def test_non_json_is_none(self):
        self.assertIsNone(dash.fetch_claude_usage(
            "tok", opener=lambda req, timeout=None: FakeResp(b"<html>")))


class MaybePollUsage(PollIsolated):
    def _run(self, **patches):
        dash.USAGE_POLL_SECS = 30
        with mock.patch.object(dash, "claude_code_oauth_token",
                               return_value=patches.get("token", "tok")), \
                mock.patch.object(dash, "fetch_claude_usage",
                                  return_value=patches.get("payload")):
            dash._maybe_poll_usage(now_mono=1000.0)
            thread = dash._usage_poll["thread"]
            if thread:
                thread.join(2)

    def test_disabled_never_starts_thread(self):
        dash._maybe_poll_usage(now_mono=1e9)
        self.assertIsNone(dash._usage_poll["thread"])

    def test_not_due_no_thread(self):
        dash.USAGE_POLL_SECS = 30
        dash._usage_poll["next"] = 2000.0
        dash._maybe_poll_usage(now_mono=1000.0)
        self.assertIsNone(dash._usage_poll["thread"])

    def test_due_stores_normalised_data(self):
        self._run(payload={"five_hour": {"utilization": 55.0, "resets_at": None}})
        self.assertEqual(
            dash._usage_poll["data"]["rate_limits"]["five_hour"]["used_percentage"],
            55.0)
        self.assertEqual(dash._usage_poll["token"], "tok")
        self.assertEqual(dash._usage_poll["next"], 1030.0)

    def test_failure_backs_off_and_clears_token(self):
        dash._usage_poll["token"] = "stale"
        before = time.monotonic()
        self._run(payload=None)
        self.assertGreaterEqual(dash._usage_poll["next"],
                                before + dash.USAGE_BACKOFF_SECS)
        self.assertEqual(dash._usage_poll["token"], "")
        self.assertEqual(dash._usage_poll["data"], {})


if __name__ == "__main__":
    unittest.main()
