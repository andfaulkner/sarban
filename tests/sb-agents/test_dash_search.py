#!/usr/bin/env python3
"""Unit tests for `-term` exclusion in the dashboard `/` search
(scripts/sb-agents-dash.py: parse_search_terms, search_matches, and their
use by prepare_rows (Jobs tab) and _pr_matches (PRs tab)).

Run directly:  python3 tests/sb-agents/test_dash_search.py
"""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dash = _load("dash", "sb-agents-dash.py")

_tmp_links = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "CB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_links.name) / "pr-links.json"),
})


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp_links.cleanup()


def job(jid, name, created, state="done", **extra):
    return {
        "_id": jid, "name": name, "state": state,
        "createdAt": created, "updatedAt": created, **extra,
    }


JOBS = [
    job("j1", "Fix payment bug", "2026-01-01T01:00:00Z"),
    job("j2", "Slack catchup", "2026-01-01T02:00:00Z"),
    job("j3", "Payment slack sync", "2026-01-01T03:00:00Z"),
]


def job_names(query):
    rows = dash.prepare_rows(JOBS, {}, set(), filter_query=query)
    return [r["name"] for r in rows if r["kind"] == "job"]


class TestParseSearchTerms(unittest.TestCase):
    def test_include_and_exclude(self):
        self.assertEqual(dash.parse_search_terms("pay -slack"), (["pay"], ["slack"]))

    def test_bare_dash_ignored(self):
        self.assertEqual(dash.parse_search_terms("-"), ([], []))

    def test_whitespace(self):
        self.assertEqual(
            dash.parse_search_terms("  a   -b  c "), (["a", "c"], ["b"])
        )


class TestSearchMatches(unittest.TestCase):
    def test_include_only(self):
        self.assertTrue(dash.search_matches("pay", "Fix payment bug"))

    def test_include_and_exclude(self):
        self.assertFalse(dash.search_matches("pay -bug", "Fix payment bug"))

    def test_exclude_only(self):
        self.assertTrue(dash.search_matches("-bug", "Slack catchup"))

    def test_exclude_case_insensitive(self):
        self.assertFalse(dash.search_matches("-BUG", "fix bug"))

    def test_empty_and_bare_dash(self):
        self.assertTrue(dash.search_matches("", "anything"))
        self.assertTrue(dash.search_matches("-", "anything"))

    def test_exclusion_is_substring_not_fuzzy(self):
        self.assertTrue(dash.search_matches("-ab", "a cat b"))


class TestJobsTabSearch(unittest.TestCase):
    def test_include_and_exclude(self):
        self.assertEqual(job_names("pay -slack"), ["Fix payment bug"])

    def test_exclude_only(self):
        self.assertEqual(job_names("-slack"), ["Fix payment bug"])

    def test_include_only(self):
        self.assertCountEqual(
            job_names("pay"), ["Fix payment bug", "Payment slack sync"]
        )


class TestPrsTabSearch(unittest.TestCase):
    PR = {"repo": "mfd-core", "title": "Fix payment bug",
          "author": "andrew", "number": 42}

    def test_exclude_repo(self):
        self.assertFalse(dash._pr_matches(self.PR, "payment -core"))

    def test_exclude_absent(self):
        self.assertTrue(dash._pr_matches(self.PR, "payment -slack"))

    def test_exclude_author_with_number(self):
        self.assertFalse(dash._pr_matches(self.PR, "#42 -andrew"))


if __name__ == "__main__":
    unittest.main()
