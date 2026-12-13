#!/usr/bin/env python3
"""Unit tests for the 15s auto-refresh in scripts/sb-agents-dash.py.

The dashboard polls the jobs dir on its idle tick so a job that starts,
changes state or finishes shows up without pressing r. Covers
auto_refresh_secs() (the interval, and its SB_AGENTS_REFRESH_SECS override)
and Dashboard._maybe_auto_refresh (when a poll fires and what it preserves).

Run directly:  python3 tests/sb-agents/test_dash_auto_refresh.py
"""

import importlib.util
import os
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)


def env(**kw):
    """Patch os.environ with SB_AGENTS_REFRESH_SECS cleared by default."""
    base = {k: v for k, v in os.environ.items()
            if k != "SB_AGENTS_REFRESH_SECS"}
    base.update(kw)
    return mock.patch.dict(os.environ, base, clear=True)


class FakeDash:
    """Minimal stand-in exposing only what _maybe_auto_refresh touches."""

    _maybe_auto_refresh = dash.Dashboard._maybe_auto_refresh
    _select_by_id = dash.Dashboard._select_by_id

    def __init__(self, rows=None, cursor=0, elapsed=0.0, searching=False):
        self.rows = rows if rows is not None else jobs(3)
        self.cursor = cursor
        self.searching = searching
        self.flash_msg = ""
        self.last_reload = time.monotonic() - elapsed
        self.reloads = 0
        self.next_rows = None

    def reload(self):
        self.reloads += 1
        self.last_reload = time.monotonic()
        if self.next_rows is not None:
            self.rows = self.next_rows

    def _clamp_scroll(self):
        pass


def jobs(n, prefix="j"):
    return [{"id": f"{prefix}{i}", "selectable": True} for i in range(n)]


class AutoRefreshSecs(unittest.TestCase):
    def test_defaults_to_fifteen_seconds(self):
        with env():
            self.assertEqual(dash.auto_refresh_secs(), 15)
        self.assertEqual(dash.AUTO_REFRESH_SECS, 15)

    def test_env_override_sets_the_interval(self):
        with env(SB_AGENTS_REFRESH_SECS="5"):
            self.assertEqual(dash.auto_refresh_secs(), 5)

    def test_zero_turns_polling_off(self):
        with env(SB_AGENTS_REFRESH_SECS="0"):
            self.assertEqual(dash.auto_refresh_secs(), 0)

    def test_negative_turns_polling_off(self):
        with env(SB_AGENTS_REFRESH_SECS="-1"):
            self.assertEqual(dash.auto_refresh_secs(), 0)

    def test_unparseable_value_falls_back_to_the_default(self):
        with env(SB_AGENTS_REFRESH_SECS="soon"):
            self.assertEqual(dash.auto_refresh_secs(), 15)

    def test_blank_value_falls_back_to_the_default(self):
        with env(SB_AGENTS_REFRESH_SECS="   "):
            self.assertEqual(dash.auto_refresh_secs(), 15)


class MaybeAutoRefresh(unittest.TestCase):
    def test_does_not_reload_before_the_interval_elapses(self):
        d = FakeDash(elapsed=14)
        with env():
            self.assertFalse(d._maybe_auto_refresh())
        self.assertEqual(d.reloads, 0)

    def test_reloads_once_the_interval_elapses(self):
        d = FakeDash(elapsed=31)
        with env():
            self.assertTrue(d._maybe_auto_refresh())
        self.assertEqual(d.reloads, 1)

    def test_one_poll_per_interval_not_per_tick(self):
        d = FakeDash(elapsed=31)
        with env():
            d._maybe_auto_refresh()
            d._maybe_auto_refresh()
            d._maybe_auto_refresh()
        self.assertEqual(d.reloads, 1)

    def test_keeps_the_cursor_on_the_same_job_when_rows_reorder(self):
        d = FakeDash(jobs(3), cursor=2, elapsed=31)  # on j2
        d.next_rows = [{"id": "new", "selectable": True}] + jobs(3)
        with env():
            d._maybe_auto_refresh()
        self.assertEqual(d.rows[d.cursor]["id"], "j2")

    def test_survives_the_cursor_job_disappearing(self):
        d = FakeDash(jobs(3), cursor=1, elapsed=31)
        d.next_rows = jobs(2, prefix="other")
        with env():
            d._maybe_auto_refresh()
        self.assertEqual(d.reloads, 1)

    def test_handles_an_empty_table(self):
        d = FakeDash(rows=[], elapsed=31)
        with env():
            self.assertTrue(d._maybe_auto_refresh())
        self.assertEqual(d.reloads, 1)

    def test_leaves_the_flash_message_alone(self):
        d = FakeDash(elapsed=31)
        d.flash_msg = "Stopped 2 job(s)"
        with env():
            d._maybe_auto_refresh()
        self.assertEqual(d.flash_msg, "Stopped 2 job(s)")

    def test_skipped_while_a_search_is_being_typed(self):
        d = FakeDash(elapsed=31, searching=True)
        with env():
            self.assertFalse(d._maybe_auto_refresh())
        self.assertEqual(d.reloads, 0)

    def test_skipped_when_polling_is_switched_off(self):
        d = FakeDash(elapsed=31)
        with env(SB_AGENTS_REFRESH_SECS="0"):
            self.assertFalse(d._maybe_auto_refresh())
        self.assertEqual(d.reloads, 0)

    def test_env_override_shortens_the_wait(self):
        d = FakeDash(elapsed=6)
        with env(SB_AGENTS_REFRESH_SECS="5"):
            self.assertTrue(d._maybe_auto_refresh())
        self.assertEqual(d.reloads, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
