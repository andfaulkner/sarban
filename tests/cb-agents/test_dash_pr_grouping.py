#!/usr/bin/env python3
"""Unit tests for the PR-centric Jobs-tab views in scripts/cb-agents-dash.py.

Covers the "pr" grouping mode (one collapsible header per linked PR plus a
"No PR" tail, with the collapsed_pr_groups pref), the `pr:` filter token,
the "prs" sort key, and the PRs-cell click that opens the first linked PR.

Run directly:  python3 tests/cb-agents/test_dash_pr_grouping.py
"""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "cb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

_tmp_dir = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "CB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_dir.name) / "pr-links.json"),
    "CB_AGENTS_PRS_CACHE": str(Path(_tmp_dir.name) / "prs.json"),
})


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp_dir.cleanup()


def url(repo, n, owner="cloudbeds"):
    return f"https://github.com/{owner}/{repo}/pull/{n}"


MF234 = url("mfd-folio", 234)
MC12 = url("mfd-core", 12)
MFD7 = url("mfd", 7)
ABBREVS = {"mfd-folio": "MF", "mfd-core": "MC", "mfd": "M"}
PR_BY_URL = {
    MF234: {"url": MF234, "title": "Folio totals"},
    MC12: {"url": MC12, "title": "Core cache fix"},
}


def job(jid, name, created, state="done", **extra):
    return {
        "_id": jid, "name": name, "state": state,
        "createdAt": created, "updatedAt": created, **extra,
    }


# j1 newest .. j5 oldest; j2 is still working.
J1 = job("j1", "One review", "2026-01-05T00:00:00Z")
J2 = job("j2", "Two", "2026-01-04T00:00:00Z", state="working")
J3 = job("j3", "Three", "2026-01-03T00:00:00Z")
J4 = job("j4", "Four", "2026-01-02T00:00:00Z")
J5 = job("j5", "Five", "2026-01-01T00:00:00Z")
JOBS = [J1, J2, J3, J4, J5]

# MF#234 has the newest job (j1) but only done jobs; MC#12 has the working
# j2 so it must come first. j3 is linked to both. j4 / j5 have no PR.
LINKS = {"j1": [MF234], "j2": [MC12], "j3": [MF234, MC12]}


def rows_for(jobs=JOBS, links=LINKS, collapsed=(), group_mode="pr", **kw):
    kw.setdefault("sort_key", "date")
    return dash.prepare_rows(
        jobs, {}, set(kw.pop("pins", set())),
        group_mode=group_mode, pr_links=links, pr_abbrevs=ABBREVS,
        collapsed_pr_groups=set(collapsed), pr_by_url=PR_BY_URL,
        groups=kw.pop("groups", []), expanded_groups=set(), **kw,
    )


def kinds(rows):
    return [(r["kind"], r["id"]) for r in rows]


def headers(rows):
    return [r for r in rows if r["kind"] == dash.ROW_JOBGROUP_HEADER]


class PrGroupingTests(unittest.TestCase):
    def test_group_modes_include_pr_after_chain(self):
        self.assertIn("pr", dash.GROUP_MODES)
        self.assertEqual(
            dash.GROUP_MODES.index("pr"), dash.GROUP_MODES.index("chain") + 1
        )

    def test_one_header_per_url_running_first(self):
        hs = headers(rows_for())
        self.assertEqual([h["pr_url"] for h in hs], [MC12, MF234])
        self.assertEqual([h["group_id"] for h in hs], [f"pr:{MC12}", f"pr:{MF234}"])
        self.assertEqual([h["id"] for h in hs], [f"jobgroup:pr:{MC12}", f"jobgroup:pr:{MF234}"])

    def test_without_running_jobs_newest_member_first(self):
        jobs = [J1, job("j2", "Two", "2026-01-04T00:00:00Z"), J3, J4, J5]
        hs = headers(rows_for(jobs=jobs))
        self.assertEqual([h["pr_url"] for h in hs], [MF234, MC12])

    def test_job_linked_to_two_prs_appears_under_each(self):
        rows = rows_for()
        members = [r for r in rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]
        self.assertEqual([r["id"] for r in members].count("j3"), 2)
        for h in headers(rows):
            self.assertIn("j3", h["member_ids"])

    def test_no_pr_section_last_with_plain_job_rows(self):
        rows = rows_for()
        section = [r for r in rows if r["kind"] == dash.ROW_GROUP_HEADER]
        self.assertEqual(len(section), 1)
        self.assertEqual(section[0]["id"], "group:No PR")
        self.assertEqual(section[0]["name"], "── No PR (2) ──")
        self.assertFalse(section[0]["selectable"])
        idx = rows.index(section[0])
        tail = kinds(rows[idx + 1:])
        self.assertEqual(tail, [(dash.ROW_JOB, "j4"), (dash.ROW_JOB, "j5")])
        # Nothing after the section but its members.
        self.assertTrue(all(r["kind"] == dash.ROW_JOB for r in rows[idx + 1:]))

    def test_no_section_when_every_job_has_a_pr(self):
        rows = rows_for(jobs=[J1, J2, J3])
        self.assertFalse([r for r in rows if r["kind"] == dash.ROW_GROUP_HEADER])

    def test_no_pr_section_folds_user_job_groups(self):
        groups = [{"id": "g1", "name": "Grp", "created": "", "jobs": ["j4", "j5"]}]
        rows = rows_for(groups=groups)
        idx = [r["id"] for r in rows].index("group:No PR")
        self.assertEqual(rows[idx + 1]["id"], "jobgroup:g1")
        self.assertIsNone(rows[idx + 1].get("pr_url"))

    def test_headers_expanded_by_default(self):
        rows = rows_for()
        for h in headers(rows):
            self.assertTrue(h["expanded"])
        self.assertEqual(
            kinds(rows)[:3],
            [
                (dash.ROW_JOBGROUP_HEADER, f"jobgroup:pr:{MC12}"),
                (dash.ROW_JOBGROUP_MEMBER, "j2"),
                (dash.ROW_JOBGROUP_MEMBER, "j3"),
            ],
        )

    def test_collapsed_url_hides_members(self):
        rows = rows_for(collapsed={MC12})
        h = headers(rows)[0]
        self.assertEqual(h["pr_url"], MC12)
        self.assertFalse(h["expanded"])
        self.assertEqual(rows[1]["kind"], dash.ROW_JOBGROUP_HEADER)
        self.assertTrue(rows[1]["expanded"])

    def test_header_text_has_label_title_and_count(self):
        hs = {h["pr_url"]: h for h in headers(rows_for())}
        text = dash._jobgroup_header_text(hs[MF234])
        self.assertIn("MF#234", text)
        self.assertIn("Folio totals", text)
        self.assertIn("[2 jobs]", text)
        self.assertNotIn("hidden", text)
        collapsed = dash._jobgroup_header_text(
            headers(rows_for(collapsed={MF234}))[1]
        )
        self.assertIn("— 2 hidden", collapsed)

    def test_header_text_without_known_title(self):
        rows = rows_for(jobs=[J1], links={"j1": [MFD7]})
        h = headers(rows)[0]
        self.assertEqual(h["name"], "M#7")
        self.assertEqual(dash._jobgroup_header_text(h), "✅ M#7  [1 job]")

    def test_render_plain_shows_pr_header(self):
        line = dash.format_row_plain(headers(rows_for())[1])
        self.assertIn("▾", line)
        self.assertIn("MF#234  Folio totals  [2 jobs]", line)

    def test_pr_group_label(self):
        self.assertEqual(
            dash.pr_group_label(MF234, ABBREVS, PR_BY_URL), "MF#234  Folio totals"
        )
        self.assertEqual(dash.pr_group_label(MFD7, ABBREVS, PR_BY_URL), "M#7")
        self.assertEqual(dash.pr_group_label(MFD7, ABBREVS), "M#7")

    def test_pr_lookup_by_url(self):
        prs = {"mine": [{"url": MF234, "title": "a"}], "review": [{"url": MF234, "title": "b"}, {"url": MC12}]}
        look = dash.pr_lookup_by_url(prs)
        self.assertEqual(look[MF234]["title"], "a")
        self.assertIn(MC12, look)
        self.assertEqual(dash.pr_lookup_by_url({}), {})
        self.assertEqual(dash.pr_lookup_by_url(None), {})


class CollapsedPrGroupsPrefTests(unittest.TestCase):
    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def test_round_trip_and_other_prefs_untouched(self):
        dash._save_dash_prefs({"expanded_groups": ["g1"], "hidden_columns": ["mem"]})
        dash._save_collapsed_pr_groups({MF234, MC12})
        saved = json.loads(self.prefs.read_text())
        self.assertEqual(saved["collapsed_pr_groups"], sorted([MF234, MC12]))
        self.assertEqual(saved["expanded_groups"], ["g1"])
        self.assertEqual(saved["hidden_columns"], ["mem"])
        self.assertEqual(dash._load_collapsed_pr_groups(), {MF234, MC12})

    def test_missing_or_bad_pref(self):
        self.assertEqual(dash._load_collapsed_pr_groups(), set())
        self.assertEqual(dash._load_collapsed_pr_groups({"collapsed_pr_groups": "x"}), set())
        self.assertEqual(
            dash._load_collapsed_pr_groups({"collapsed_pr_groups": [MF234, 3]}), {MF234}
        )


class FakeScr:
    def getmaxyx(self):
        return (30, 120)


class FakeDash(dash.Dashboard):
    def __init__(self, jobs=JOBS, links=LINKS, groups=(), group_mode="pr"):
        self.scr = FakeScr()
        self.jobs = jobs
        self.groups = list(groups)
        self.sidecar = {}
        self.pins = []
        self.pin_set = set()
        self.current = []
        self.current_set = set()
        self.mem_map = {}
        self.sort_idx = 0
        self.group_idx = dash.GROUP_MODES.index(group_mode)
        self.search = ""
        self.hidden_columns = set()
        self.expanded_chains = set()
        self.expanded_groups = dash._load_expanded_groups()
        self.collapsed_pr_groups = dash._load_collapsed_pr_groups()
        self.pr_links_by_job = links
        self.pr_abbrevs = ABBREVS
        self.pr_link_sources = {}
        self.prs = {"mine": list(PR_BY_URL.values())}
        self.selected = set()
        self.cursor = 0
        self.scroll = 0
        self.flash_msg = ""
        self.handoff_exit = False
        self.zombie_mode = False
        self.tab = dash.TAB_JOBS
        self.total_jobs = len(jobs)
        self._rebuild_rows()

    def _clamp_scroll(self):
        pass

    def goto(self, kind, **match):
        for i, r in enumerate(self.rows):
            if r["kind"] == kind and all(r.get(k) == v for k, v in match.items()):
                self.cursor = i
                return
        raise AssertionError(f"no {kind} row {match}")


class DashboardPrGroupTests(unittest.TestCase):
    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def stored(self):
        return json.loads(self.prefs.read_text()).get("collapsed_pr_groups", [])

    def member_ids(self, d):
        return [r["id"] for r in d.rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]

    def test_e_toggles_and_persists_collapsed_url(self):
        d = FakeDash()
        d.goto(dash.ROW_JOBGROUP_HEADER, pr_url=MC12)
        d._toggle_expand()
        self.assertEqual(d.collapsed_pr_groups, {MC12})
        self.assertEqual(self.stored(), [MC12])
        self.assertEqual(self.member_ids(d), ["j1", "j3"])  # MF#234 still open
        d._toggle_expand()
        self.assertEqual(d.collapsed_pr_groups, set())
        self.assertEqual(self.stored(), [])
        self.assertEqual(self.member_ids(d), ["j2", "j3", "j1", "j3"])

    def test_enter_on_header_toggles(self):
        d = FakeDash()
        d.goto(dash.ROW_JOBGROUP_HEADER, pr_url=MF234)
        d._enter_job()
        self.assertEqual(d.collapsed_pr_groups, {MF234})

    def test_restored_from_pref(self):
        dash._save_collapsed_pr_groups({MF234})
        d = FakeDash()
        hs = headers(d.rows)
        self.assertEqual([h["expanded"] for h in hs], [True, False])

    def test_left_collapses_and_lands_on_header(self):
        d = FakeDash()
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j3")  # first j3: under MC#12
        d._collapse_chain_at_cursor()
        self.assertEqual(d.collapsed_pr_groups, {MC12})
        row = d.rows[d.cursor]
        self.assertEqual(row["kind"], dash.ROW_JOBGROUP_HEADER)
        self.assertEqual(row["pr_url"], MC12)
        # ← never expands.
        d._collapse_chain_at_cursor()
        self.assertEqual(d.collapsed_pr_groups, {MC12})

    def test_E_toggles_all_pr_groups(self):
        d = FakeDash()
        d._action_expand_all()
        self.assertEqual(d.collapsed_pr_groups, {MC12, MF234})
        self.assertEqual(self.member_ids(d), [])
        self.assertIn("Collapsed 2", d.flash_msg)
        d._action_expand_all()
        self.assertEqual(d.collapsed_pr_groups, set())
        self.assertIn("Expanded 2", d.flash_msg)
        self.assertEqual(len(self.member_ids(d)), 4)

    def test_E_expands_when_only_some_are_open(self):
        dash._save_collapsed_pr_groups({MF234})
        d = FakeDash()
        d._action_expand_all()
        self.assertEqual(d.collapsed_pr_groups, set())

    def test_pr_pref_does_not_touch_expanded_groups_pref(self):
        groups = [{"id": "g1", "name": "Grp", "created": "", "jobs": ["j4", "j5"]}]
        dash._save_expanded_groups({"g1"})
        d = FakeDash(groups=groups)
        d.goto(dash.ROW_JOBGROUP_HEADER, pr_url=MC12)
        d._toggle_expand()
        saved = json.loads(self.prefs.read_text())
        self.assertEqual(saved["expanded_groups"], ["g1"])
        self.assertEqual(saved["collapsed_pr_groups"], [MC12])
        self.assertEqual(d.expanded_groups, {"g1"})

    def test_persist_prunes_urls_no_longer_linked(self):
        dash._save_collapsed_pr_groups({MF234, MFD7})
        d = FakeDash()
        d.goto(dash.ROW_JOBGROUP_HEADER, pr_url=MC12)
        d._toggle_expand()
        self.assertEqual(d.collapsed_pr_groups, {MF234, MC12})
        self.assertEqual(self.stored(), sorted([MF234, MC12]))

    def test_rename_and_dissolve_refuse_pr_groups(self):
        d = FakeDash()
        d.jobs_dir = Path(tempfile.mkdtemp())
        d.goto(dash.ROW_JOBGROUP_HEADER, pr_url=MC12)
        d._input_prompt = mock.Mock(side_effect=AssertionError("prompted"))
        d._confirm = mock.Mock(side_effect=AssertionError("confirmed"))
        d._action_rename()
        self.assertIn("PR groups", d.flash_msg)
        d._dissolve_group(d.rows[d.cursor])
        self.assertIn("PR groups", d.flash_msg)

    def test_action_ids_on_pr_header_are_its_members(self):
        d = FakeDash()
        d.goto(dash.ROW_JOBGROUP_HEADER, pr_url=MC12)
        self.assertEqual(d._get_action_ids(), ["j2", "j3"])

    def test_real_groups_still_toggle_via_expanded_groups(self):
        groups = [{"id": "g1", "name": "Grp", "created": "", "jobs": ["j4", "j5"]}]
        d = FakeDash(groups=groups, group_mode="none")
        d.goto(dash.ROW_JOBGROUP_HEADER, group_id="g1")
        d._toggle_expand()
        self.assertEqual(d.expanded_groups, {"g1"})
        self.assertEqual(d.collapsed_pr_groups, set())
        self.assertNotIn("collapsed_pr_groups", json.loads(self.prefs.read_text()))


class ParseFilterQueryTests(unittest.TestCase):
    def test_plain_text(self):
        self.assertEqual(dash.parse_filter_query("foo bar"), ({}, "foo bar"))

    def test_empty(self):
        self.assertEqual(dash.parse_filter_query(""), ({}, ""))

    def test_token_only(self):
        self.assertEqual(dash.parse_filter_query("pr:none"), ({"pr": ["none"]}, ""))

    def test_token_plus_free_text_any_order(self):
        self.assertEqual(
            dash.parse_filter_query("pr:234 review"), ({"pr": ["234"]}, "review")
        )
        self.assertEqual(
            dash.parse_filter_query("review pr:MF#234 x"),
            ({"pr": ["MF#234"]}, "review x"),
        )

    def test_repeated_tokens_collect(self):
        self.assertEqual(
            dash.parse_filter_query("pr:any pr:MF"), ({"pr": ["any", "MF"]}, "")
        )

    def test_unknown_prefix_is_free_text(self):
        self.assertEqual(dash.parse_filter_query("state:done"), ({}, "state:done"))

    def test_prefix_case_insensitive(self):
        self.assertEqual(dash.parse_filter_query("PR:none"), ({"pr": ["none"]}, ""))

    def test_empty_value_dropped(self):
        self.assertEqual(dash.parse_filter_query("pr: foo"), ({}, "foo"))


class JobMatchesPrTokenTests(unittest.TestCase):
    def match(self, value, prs):
        return dash.job_matches_pr_token(value, prs, ABBREVS, PR_BY_URL)

    def test_none_any(self):
        self.assertTrue(self.match("none", []))
        self.assertFalse(self.match("none", [MF234]))
        self.assertTrue(self.match("any", [MF234]))
        self.assertFalse(self.match("any", []))
        self.assertTrue(self.match("NONE", []))

    def test_no_prs_never_matches_other_values(self):
        for v in ("234", "#234", "MF", "mfd-folio#234", "folio"):
            self.assertFalse(self.match(v, []), v)

    def test_repo_hash_number_exact(self):
        self.assertTrue(self.match("mfd-folio#234", [MF234]))
        self.assertTrue(self.match("MFD-FOLIO#234", [MF234]))
        self.assertFalse(self.match("mfd-folio#235", [MF234]))
        self.assertFalse(self.match("mfd-core#234", [MF234]))

    def test_owner_repo_hash_number(self):
        self.assertTrue(self.match("cloudbeds/mfd-folio#234", [MF234]))
        self.assertFalse(self.match("other/mfd-folio#234", [MF234]))

    def test_bare_number_in_any_repo(self):
        self.assertTrue(self.match("234", [MF234]))
        self.assertTrue(self.match("#234", [MF234]))
        self.assertTrue(self.match("#12", [MF234, MC12]))
        self.assertFalse(self.match("23", [MF234]))
        self.assertFalse(self.match("#2340", [MF234]))

    def test_short_label(self):
        self.assertTrue(self.match("MF#234", [MF234]))
        self.assertTrue(self.match("mf#234", [MF234]))
        self.assertFalse(self.match("MF#12", [MC12]))
        self.assertTrue(self.match("MF", [MF234]))
        self.assertTrue(self.match("mc", [MF234, MC12]))
        self.assertFalse(self.match("MC", [MF234]))
        # Exactly a known abbrev: label match only, not "mf" in "mfd-core".
        self.assertFalse(self.match("MF", [MC12]))
        self.assertTrue(dash.job_matches_pr_token("mf", [MC12], {}))  # unknown abbrev → substring

    def test_substring_fallback_url_label_title(self):
        self.assertTrue(self.match("folio", [MF234]))        # url
        self.assertTrue(self.match("totals", [MF234]))       # title
        self.assertTrue(self.match("Cache Fix", [MC12]))     # title, case-insens.
        self.assertTrue(self.match("mf#", [MF234]))          # label substring
        self.assertFalse(self.match("zzz", [MF234, MC12]))

    def test_title_lookup_optional(self):
        self.assertFalse(dash.job_matches_pr_token("totals", [MF234], ABBREVS))
        self.assertTrue(dash.job_matches_pr_token("folio", [MF234], ABBREVS, None))

    def test_empty_value_matches(self):
        self.assertTrue(self.match("", []))
        self.assertTrue(self.match(" ", [MF234]))


class PrepareRowsFilterTests(unittest.TestCase):
    def ids(self, query, **kw):
        rows = rows_for(group_mode="none", filter_query=query, **kw)
        return [r["id"] for r in rows if r["kind"] == dash.ROW_JOB]

    def test_pr_none(self):
        self.assertEqual(self.ids("pr:none"), ["j4", "j5"])

    def test_pr_any(self):
        self.assertEqual(self.ids("pr:any"), ["j1", "j2", "j3"])

    def test_pr_label(self):
        self.assertEqual(self.ids("pr:MF#234"), ["j1", "j3"])
        self.assertEqual(self.ids("pr:mc#12"), ["j2", "j3"])

    def test_pr_number_plus_free_text(self):
        self.assertEqual(self.ids("pr:234"), ["j1", "j3"])
        self.assertEqual(self.ids("pr:234 review"), ["j1"])
        self.assertEqual(self.ids("review pr:234"), ["j1"])

    def test_two_tokens_must_both_match(self):
        self.assertEqual(self.ids("pr:MF pr:MC"), ["j3"])

    def test_free_text_haystack_unchanged(self):
        self.assertEqual(self.ids("MF#2"), ["j1", "j3"])  # prs_text still searched
        self.assertEqual(self.ids("working"), ["j2"])
        self.assertEqual(self.ids("nomatch"), [])

    def test_token_applies_in_pr_grouping_too(self):
        # Only j1 and j3 survive; j3 is also linked to MC#12, so that
        # header stays (a job shows under every PR it links to), but j2
        # and the "No PR" tail are gone.
        rows = rows_for(filter_query="pr:MF#234")
        members = [r["id"] for r in rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]
        self.assertEqual(sorted(set(members)), ["j1", "j3"])
        self.assertEqual(
            {h["pr_url"]: h["member_ids"] for h in headers(rows)},
            {MF234: ["j1", "j3"], MC12: ["j3"]},
        )
        self.assertNotIn("group:No PR", [r["id"] for r in rows])


class PrsSortTests(unittest.TestCase):
    def ids(self, jobs=JOBS, links=LINKS, pins=()):
        rows = rows_for(
            jobs=jobs, links=links, pins=set(pins), sort_key="prs", group_mode="none"
        )
        return [r["id"] for r in rows if r["kind"] == dash.ROW_JOB]

    def test_sort_modes_include_prs(self):
        self.assertIn("prs", dash.SORT_MODES)

    def test_repo_then_number_then_no_pr_last(self):
        # j2: mfd-core#12 (first PR); j1 & j3: mfd-folio#234 (j3's first is MF234);
        # j4, j5 no PR -> last, newest first.
        self.assertEqual(self.ids(), ["j2", "j1", "j3", "j4", "j5"])

    def test_number_numeric_not_lexical(self):
        links = {"j1": [url("mfd", 100)], "j2": [url("mfd", 20)], "j3": [url("mfd", 3)]}
        self.assertEqual(self.ids(jobs=[J1, J2, J3], links=links), ["j3", "j2", "j1"])

    def test_ties_newest_first(self):
        links = {"j1": [MF234], "j3": [MF234], "j5": [MF234]}
        self.assertEqual(self.ids(links=links), ["j1", "j3", "j5", "j2", "j4"])

    def test_tier_dominates(self):
        # Pinned j5 (no PR) outranks every regular job with a PR.
        self.assertEqual(self.ids(pins={"j5"}), ["j5", "j2", "j1", "j3", "j4"])

    def test_first_pr_repo_number(self):
        self.assertEqual(dash._first_pr_repo_number([MF234, MC12]), ("mfd-folio", 234))
        self.assertEqual(dash._first_pr_repo_number([]), ("", 0))
        self.assertEqual(dash._first_pr_repo_number(["https://x/y"]), ("https://x/y", 0))

    def test_header_click_maps_to_prs(self):
        offs, pos = {}, 0
        for label, _k, _c in dash.HEADER_SEGMENTS:
            offs[label.strip() or "margin"] = pos
            pos += len(label)
        self.assertEqual(dash.sort_key_at_x(offs["PRs"]), "prs")
        self.assertEqual(dash.sort_key_at_x(offs["PRs"] + 18), "prs")
        self.assertEqual(dash.sort_key_at_x(offs["Category"]), "category")
        self.assertNotEqual(dash.sort_key_at_x(offs["PRs"], hidden={"prs"}), "prs")

    def test_header_click_sorts_dashboard(self):
        offs, pos = {}, 0
        for label, _k, _c in dash.HEADER_SEGMENTS:
            offs[label.strip() or "margin"] = pos
            pos += len(label)
        d = FakeDash(group_mode="none")
        d._on_mouse(offs["PRs"] + 2, 2, dash.curses.BUTTON1_CLICKED)
        self.assertEqual(dash.SORT_MODES[d.sort_idx], "prs")
        self.assertEqual(d.flash_msg, "Sorted by prs")
        self.assertEqual(
            [r["id"] for r in d.rows if r["kind"] == dash.ROW_JOB],
            ["j2", "j1", "j3", "j4", "j5"],
        )


def _offsets(hidden=None):
    offs, pos = {}, 0
    for label, _k, col in dash.visible_segments(hidden):
        offs[col or label.strip() or "margin"] = pos
        pos += len(label)
    return offs, pos


class ColumnIdAtXTests(unittest.TestCase):
    def test_each_column(self):
        offs, end = _offsets()
        for col in ("icon", "id", "state", "datetime", "age", "mem", "pin", "prs", "category"):
            self.assertEqual(dash.column_id_at_x(offs[col]), col, col)
        self.assertEqual(dash.column_id_at_x(offs["prs"] + dash.PRS_COL_CELLS), "prs")
        self.assertEqual(dash.column_id_at_x(offs["prs"] + dash.PRS_COL_CELLS + 1), "category")

    def test_unnamed_segments_and_name_tail(self):
        offs, end = _offsets()
        self.assertIsNone(dash.column_id_at_x(offs["Sel"]))
        self.assertIsNone(dash.column_id_at_x(offs["Name"]))
        self.assertIsNone(dash.column_id_at_x(end + 50))

    def test_hidden_columns_shift(self):
        hidden = {"icon", "id", "pin"}
        offs, _ = _offsets(hidden)
        self.assertEqual(dash.column_id_at_x(offs["prs"], hidden), "prs")
        # Same x with nothing hidden lands 16 cells earlier, in Date/Time.
        self.assertEqual(dash.column_id_at_x(offs["prs"], None), "datetime")
        self.assertNotIn("pin", offs)
        for x in range(0, 100):
            self.assertNotEqual(dash.column_id_at_x(x, {"prs"}), "prs")


class PrsCellClickTests(unittest.TestCase):
    def setUp(self):
        self.d = FakeDash(group_mode="none")
        self.d._enter_job = mock.Mock()
        self.opened = mock.patch.object(dash, "open_urls", return_value=1)
        self.open_urls = self.opened.start()
        self.offs, _ = _offsets()

    def tearDown(self):
        self.opened.stop()

    def row_y(self, jid):
        return 4 + [r["id"] for r in self.d.rows].index(jid) - self.d.scroll

    def test_click_on_prs_cell_opens_first_pr_only(self):
        self.d._on_mouse(self.offs["prs"] + 3, self.row_y("j3"), dash.curses.BUTTON1_CLICKED)
        self.open_urls.assert_called_once_with([MF234])
        self.d._enter_job.assert_not_called()
        self.assertEqual(self.d.rows[self.d.cursor]["id"], "j3")
        self.assertEqual(self.d.flash_msg, "Opened MF#234")

    def test_click_elsewhere_on_row_enters_job(self):
        self.d._on_mouse(self.offs["category"], self.row_y("j1"), dash.curses.BUTTON1_CLICKED)
        self.open_urls.assert_not_called()
        self.d._enter_job.assert_called_once()

    def test_click_on_prs_cell_without_prs_enters_job(self):
        self.d._on_mouse(self.offs["prs"], self.row_y("j4"), dash.curses.BUTTON1_CLICKED)
        self.open_urls.assert_not_called()
        self.d._enter_job.assert_called_once()

    def test_hidden_prs_column_never_opens(self):
        self.d.hidden_columns = {"prs"}
        self.d._on_mouse(self.offs["prs"], self.row_y("j1"), dash.curses.BUTTON1_CLICKED)
        self.open_urls.assert_not_called()
        self.d._enter_job.assert_called_once()

    def test_wheel_and_header_rows_untouched(self):
        self.d._on_mouse(self.offs["prs"], 3, dash.curses.BUTTON1_CLICKED)
        self.open_urls.assert_not_called()
        self.d._enter_job.assert_not_called()

    def test_click_shifted_by_wrapped_cursor_name(self):
        # With a 2-line cursor row above, the click index shifts by one.
        self.d.cursor = 0
        self.d._cursor_name_lines = lambda w: ["a", "b"]
        y_j2 = 4 + 1 + 1  # row 1 drawn one line lower
        self.d._on_mouse(self.offs["prs"], y_j2, dash.curses.BUTTON1_CLICKED)
        self.open_urls.assert_called_once_with([MC12])
        self.assertEqual(self.d.rows[self.d.cursor]["id"], "j2")


if __name__ == "__main__":
    unittest.main()
