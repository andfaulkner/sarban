#!/usr/bin/env python3
"""Unit tests for user-defined job groups in scripts/sb-agents-dash.py.

Covers groups.json storage (read_groups / write_groups / new_group), row
folding in prepare_rows for every grouping mode, expanded-group prefs, and
the Dashboard plumbing (toggle, collapse, expand-all, action ids).

Run directly:  python3 tests/sb-agents/test_dash_groups.py
"""

import os

# These suites assert full-screen menu layouts; test_dash_modal_menus.py covers the modal box.
os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
import types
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
helper = dash._helper

_tmp_links = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_links.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp_links.name) / "prompt-history.json"),
})


def setUpModule():
    _env_patch.start()
    dash._devin_available_cache = True


def tearDownModule():
    _env_patch.stop()
    _tmp_links.cleanup()
    dash._devin_available_cache = None


def job(jid, name, created, state="done", **extra):
    return {
        "_id": jid, "name": name, "state": state,
        "createdAt": created, "updatedAt": created, **extra,
    }


J1 = job("j1", "One", "2026-01-01T01:00:00Z")
J2 = job("j2", "Two", "2026-01-01T02:00:00Z", state="working")
J3 = job("j3", "Three", "2026-01-01T03:00:00Z")
J4 = job("j4", "Four", "2026-01-01T04:00:00Z")
J5 = job("j5", "Five", "2026-01-01T05:00:00Z")
JOBS = [J1, J2, J3, J4, J5]


def group(gid, name, jobs, created="2026-01-01T00:00:00.000Z"):
    return {"id": gid, "name": name, "created": created, "jobs": jobs}


def rows_for(jobs=JOBS, groups=(), expanded=(), pins=(), **kw):
    kw.setdefault("sort_key", "date")
    kw.setdefault("group_mode", "none")
    return dash.prepare_rows(
        jobs, {}, set(pins),
        groups=list(groups), expanded_groups=set(expanded), **kw
    )


def kinds(rows):
    return [(r["kind"], r["id"]) for r in rows]


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def test_missing_file(self):
        self.assertEqual(helper.read_groups(self.dir), [])

    def test_corrupt_file(self):
        (self.dir / "groups.json").write_text("{not json")
        self.assertEqual(helper.read_groups(self.dir), [])
        (self.dir / "groups.json").write_text('{"a": 1}')
        self.assertEqual(helper.read_groups(self.dir), [])

    def test_malformed_entries_dropped(self):
        good = group("g1", "Good", ["a"])
        (self.dir / "groups.json").write_text(json.dumps([
            good, "str", 3, None,
            {"name": "no id", "jobs": []},
            {"id": "x", "jobs": []},
            {"id": "y", "name": "bad jobs", "jobs": "abc"},
            {"id": "z", "name": "no jobs"},
        ]))
        self.assertEqual(helper.read_groups(self.dir), [good])

    def test_new_group(self):
        g = helper.new_group("Name", ["a", "b", "a", "c"])
        self.assertEqual(len(g["id"]), 8)
        self.assertEqual(g["name"], "Name")
        self.assertEqual(g["jobs"], ["a", "b", "c"])
        self.assertRegex(g["created"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")
        self.assertNotEqual(g["id"], helper.new_group("Name", [])["id"])

    def test_write_round_trip(self):
        groups = [
            {**group("g1", "A", ["x", "y"]), "current": True},
            {**group("g2", "B", []), "pinned": True},
        ]
        helper.write_groups(self.dir, groups)
        self.assertEqual(helper.read_groups(self.dir), groups)

    def test_read_jobs_ignores_groups_file(self):
        helper.write_groups(self.dir, [group("g1", "A", [])])
        self.assertEqual(helper.read_jobs(self.dir), [])

    def test_parent_round_trip(self):
        groups = [
            group("a", "A", ["x"]),
            {**group("b", "B", ["y"]), "parent": "a"},
        ]
        helper.write_groups(self.dir, groups)
        self.assertEqual(helper.read_groups(self.dir), groups)

    def test_invalid_parents_stripped(self):
        a = group("a", "A", [])
        raw = [
            a,
            {**group("b", "B", []), "parent": "a"},
            {**group("c", "C", []), "parent": "zz"},
            {**group("d", "D", []), "parent": "d"},
            {**group("e", "E", []), "parent": "b"},
            {**group("f", "F", []), "parent": ""},
            {**group("g", "G", []), "parent": 7},
        ]
        (self.dir / "groups.json").write_text(json.dumps(raw))
        got = {g["id"]: g.get("parent") for g in helper.read_groups(self.dir)}
        self.assertEqual(got, {
            "a": None, "b": "a", "c": None, "d": None,
            "e": None, "f": None, "g": None,
        })
        self.assertTrue(all(
            "parent" not in g or g["id"] == "b"
            for g in helper.read_groups(self.dir)
        ))

    def test_new_group_parent(self):
        self.assertNotIn("parent", helper.new_group("N", []))
        self.assertEqual(helper.new_group("N", [], parent="a")["parent"], "a")

    def test_prune_empty_groups(self):
        a = group("a", "A", [])
        b = {**group("b", "B", []), "parent": "a"}
        kept, dropped = helper.prune_empty_groups([a, b])
        self.assertEqual((kept, sorted(dropped)), ([], ["a", "b"]))
        b = {**group("b", "B", ["x"]), "parent": "a"}
        kept, dropped = helper.prune_empty_groups([a, b])
        self.assertEqual((kept, dropped), ([a, b], []))
        self.assertEqual(helper.prune_empty_groups([a]), ([], ["a"]))


class FoldTests(unittest.TestCase):
    def test_collapsed_group_header_at_first_member(self):
        rows = rows_for(groups=[group("g1", "Grp", ["j2", "j4"])])
        self.assertEqual(
            [r["id"] for r in rows], ["jobgroup:g1", "j5", "j3", "j1"]
        )
        header = rows[0]
        self.assertEqual(header["kind"], dash.ROW_JOBGROUP_HEADER)
        self.assertEqual(header["member_count"], 2)
        self.assertEqual(header["member_ids"], ["j2", "j4"])
        self.assertFalse(header["expanded"])
        self.assertTrue(dash._jobgroup_header_text(header).endswith("— 2 hidden"))
        self.assertNotIn("member_rows", header)
        json.dumps(rows)

    def test_expanded_group_emits_indented_members(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j2", "j4"])], expanded=["g1"]
        )
        self.assertEqual(
            [r["id"] for r in rows],
            ["jobgroup:g1", "j2", "j4", "j5", "j3", "j1"],
        )
        members = rows[1:3]
        self.assertTrue(all(
            r["kind"] == dash.ROW_JOBGROUP_MEMBER and r["indent"] == 1
            for r in members
        ))
        self.assertTrue(rows[0]["expanded"])
        self.assertNotIn("hidden", dash._jobgroup_header_text(rows[0]))
        self.assertNotIn("member_rows", rows[0])

    def test_header_text_singular_and_done(self):
        rows = rows_for(groups=[group("g1", "Solo", ["j1"])])
        header = [r for r in rows if r["kind"] == dash.ROW_JOBGROUP_HEADER][0]
        self.assertEqual(
            dash._jobgroup_header_text(header),
            "✅ Solo (1 job: 1 done) — 1 hidden",
        )

    def test_current_group_header_hoisted_members_not_current(self):
        rows = rows_for(
            groups=[{**group("g1", "Grp", ["j2", "j4"]), "current": True}],
            expanded=["g1"],
        )
        self.assertEqual(rows[0]["id"], "jobgroup:g1")
        self.assertIs(rows[0]["current"], True)
        members = [r for r in rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]
        self.assertEqual(len(members), 2)
        self.assertTrue(all(r["current"] is False for r in members))
        self.assertEqual(rows[3]["kind"], dash.ROW_SEPARATOR)
        self.assertEqual(rows[4]["id"], "j5")

    def test_pinned_group_header_hoisted_members_not_pinned(self):
        rows = rows_for(
            groups=[{**group("g1", "Grp", ["j2", "j4"]), "pinned": True}],
            expanded=["g1"],
        )
        self.assertEqual(rows[0]["id"], "jobgroup:g1")
        self.assertIs(rows[0]["pinned"], True)
        self.assertIs(rows[0]["current"], False)
        members = [r for r in rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]
        self.assertEqual(len(members), 2)
        self.assertTrue(all(r["pinned"] is False for r in members))
        self.assertEqual(rows[3]["kind"], dash.ROW_SEPARATOR)
        self.assertEqual(rows[4]["id"], "j5")

    def test_pinned_group_sorts_below_current_group(self):
        rows = rows_for(
            groups=[
                {**group("g1", "P", ["j1"]), "pinned": True},
                {**group("g2", "C", ["j2"]), "current": True},
            ]
        )
        headers = [r["id"] for r in rows if r["kind"] == dash.ROW_JOBGROUP_HEADER]
        self.assertEqual(headers, ["jobgroup:g2", "jobgroup:g1"])

    def test_current_member_does_not_hoist_header(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j1", "j3"])],
            current_set={"j3"}, expanded=["g1"],
        )
        self.assertEqual(
            [r["id"] for r in rows],
            ["j2", "j5", "j4", "jobgroup:g1", "j3", "j1"],
        )
        by_id = {r["id"]: r for r in rows}
        self.assertIs(by_id["jobgroup:g1"]["current"], False)
        self.assertIs(by_id["jobgroup:g1"]["pinned"], False)
        self.assertIs(by_id["j3"]["current"], True)
        self.assertFalse([r for r in rows if r["kind"] == dash.ROW_SEPARATOR])

    def test_pinned_member_does_not_hoist_header(self):
        rows = rows_for(groups=[group("g1", "Grp", ["j1", "j3"])], pins=["j1"])
        self.assertEqual(
            [r["id"] for r in rows], ["j2", "j5", "j4", "jobgroup:g1"]
        )
        self.assertIs(rows[3]["pinned"], False)
        self.assertFalse([r for r in rows if r["kind"] == dash.ROW_SEPARATOR])

    def test_group_leaves_current_tier_when_only_member_is_current(self):
        g = group("g1", "Grp", ["j1", "j3"])
        rows = rows_for(groups=[{**g, "current": True}], current_set={"j3"})
        self.assertEqual(rows[0]["id"], "jobgroup:g1")
        self.assertIs(rows[0]["current"], True)
        self.assertEqual(rows[1]["kind"], dash.ROW_SEPARATOR)
        rows = rows_for(groups=[g], current_set={"j3"})
        self.assertIs(rows[3]["current"], False)
        self.assertEqual(rows[3]["id"], "jobgroup:g1")

    def test_chain_step_current_does_not_hoist_group(self):
        g = group("g1", "Grp", ["c1"])
        rows = rows_for(
            jobs=self.CHAIN_JOBS, groups=[g], current_set={"c2"},
            expanded=["g1"], expanded_chains={"Chain"},
        )
        self.assertIs(rows[0]["current"], False)
        self.assertEqual(
            [r["id"] for r in rows],
            ["jobgroup:g1", "chain:Chain", "c1", "c2", "end:chain:Chain", "j3"],
        )
        self.assertFalse([
            r for r in dash._insert_tier_separators(rows)
            if r["kind"] == dash.ROW_SEPARATOR
        ])
        rows = rows_for(
            jobs=self.CHAIN_JOBS, groups=[{**g, "current": True}],
            expanded=["g1"], expanded_chains={"Chain"},
        )
        rows = dash._insert_tier_separators(rows)
        ids = [r["id"] for r in rows]
        seps = [i for i, r in enumerate(rows) if r["kind"] == dash.ROW_SEPARATOR]
        self.assertEqual(seps, [ids.index("j3") - 1])

    def test_state_grouping_sorts_grouped_jobs_by_own_tier(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j1", "j3"])],
            current_set={"j1"}, group_mode="state",
        )
        self.assertEqual(
            [r["id"] for r in rows if r["kind"] == dash.ROW_JOB],
            ["j2", "j1", "j5", "j4", "j3"],
        )

    def test_separators_never_split_header_from_members(self):
        rows = rows_for(
            groups=[{**group("g1", "Grp", ["j1", "j2"]), "pinned": True}],
            expanded=["g1"], pins=["j1"],
        )
        self.assertEqual(
            [r["kind"] for r in rows[:4]],
            [dash.ROW_JOBGROUP_HEADER, dash.ROW_JOBGROUP_MEMBER,
             dash.ROW_JOBGROUP_MEMBER, dash.ROW_SEPARATOR],
        )

    def test_job_in_two_groups_goes_to_first(self):
        rows = rows_for(
            groups=[group("g1", "A", ["j1", "j2"]), group("g2", "B", ["j2", "j3"])],
            expanded=["g1", "g2"],
        )
        by_header = {}
        current = None
        for r in rows:
            if r["kind"] == dash.ROW_JOBGROUP_HEADER:
                current = r["group_id"]
                by_header[current] = []
            elif r["kind"] == dash.ROW_JOBGROUP_MEMBER:
                by_header[current].append(r["id"])
        self.assertEqual(by_header, {"g1": ["j2", "j1"], "g2": ["j3"]})

    def test_group_with_no_present_members_emits_nothing(self):
        rows = rows_for(groups=[group("g1", "Ghost", ["x", "y"])])
        self.assertEqual([r["id"] for r in rows], ["j2", "j5", "j4", "j3", "j1"])

    CHAIN_JOBS = [
        job("c1", "Chain [1/2] first", "2026-01-01T05:00:00Z"),
        job("c2", "Chain [2/2] second", "2026-01-01T06:00:00Z"),
        J3,
    ]

    def _assert_nested_chain(self, rows):
        self.assertEqual(
            [r["id"] for r in rows],
            ["jobgroup:g1", "chain:Chain", "c1", "c2", "end:chain:Chain", "j3"],
        )
        by_id = {r["id"]: r for r in rows}
        header = by_id["chain:Chain"]
        self.assertEqual(header["kind"], dash.ROW_CHAIN_HEADER)
        self.assertEqual(header["indent"], 1)
        self.assertEqual(header["step_ids"], ["c1", "c2"])
        for sid in ("c1", "c2"):
            self.assertEqual(by_id[sid]["kind"], dash.ROW_CHAIN_STEP)
            self.assertEqual(by_id[sid]["indent"], 2)
        self.assertCountEqual(by_id["jobgroup:g1"]["member_ids"], ["c1", "c2"])
        self.assertEqual(by_id["jobgroup:g1"]["member_count"], 2)
        json.dumps(rows)
        self.assertFalse([
            r for r in rows
            if r["kind"] == dash.ROW_CHAIN_HEADER and not r["indent"]
        ])

    def test_chain_in_group_renders_nested_accordion(self):
        rows = rows_for(
            jobs=self.CHAIN_JOBS, groups=[group("g1", "Grp", ["c1", "c2"])],
            expanded=["g1"], expanded_chains={"Chain"},
        )
        self._assert_nested_chain(rows)

    def test_chain_in_group_collapsed_chain_hides_steps(self):
        rows = rows_for(
            jobs=self.CHAIN_JOBS, groups=[group("g1", "Grp", ["c1", "c2"])],
            expanded=["g1"], expanded_chains=set(),
        )
        self.assertEqual(
            [r["id"] for r in rows], ["jobgroup:g1", "chain:Chain", "j3"]
        )
        header = rows[1]
        self.assertFalse(header["expanded"])
        self.assertTrue(dash._chain_header_text(header).endswith("hidden"))

    def test_group_lists_one_step_claims_whole_chain(self):
        rows = rows_for(
            jobs=self.CHAIN_JOBS, groups=[group("g1", "Grp", ["c1"])],
            expanded=["g1"], expanded_chains={"Chain"},
        )
        self._assert_nested_chain(rows)
        self.assertFalse(
            [r for r in rows if r["id"] == "c2" and r["kind"] == dash.ROW_JOB]
        )

    def test_chain_steps_stay_in_order_inside_group(self):
        jobs = [
            job("c1", "Chain [1/3] a", "2026-01-01T01:00:00Z"),
            job("c2", "Chain [2/3] b", "2026-01-01T02:00:00Z", state="working"),
            job("c3", "Chain [3/3] c", "2026-01-01T03:00:00Z"),
        ]
        rows = rows_for(
            jobs=jobs, groups=[group("g1", "Grp", ["c1", "c2", "c3"])],
            expanded=["g1"], expanded_chains={"Chain"},
        )
        self.assertEqual(
            [r["id"] for r in rows if r["kind"] == dash.ROW_CHAIN_STEP],
            ["c1", "c2", "c3"],
        )

    def test_nested_chain_never_triggers_separator(self):
        g = {**group("g1", "Grp", ["c1", "c2"]), "pinned": True}
        rows = rows_for(
            jobs=self.CHAIN_JOBS, groups=[g],
            expanded=["g1"], expanded_chains={"Chain"},
        )
        rows = dash._insert_tier_separators(rows)
        ids = [r["id"] for r in rows]
        seps = [i for i, r in enumerate(rows) if r["kind"] == dash.ROW_SEPARATOR]
        self.assertEqual(seps, [ids.index("j3") - 1])
        self.assertGreater(seps[0], ids.index("c2"))

    def test_chain_in_group_in_category_mode(self):
        rows = rows_for(
            jobs=self.CHAIN_JOBS, groups=[group("g1", "Grp", ["c1", "c2"])],
            expanded=["g1"], expanded_chains={"Chain"}, group_mode="category",
        )
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(by_id["chain:Chain"]["indent"], 1)
        self.assertFalse([
            r for r in rows
            if r["id"] in ("c1", "c2") and r["kind"] == dash.ROW_JOB
        ])

    def test_chain_group_mode_folds(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j2", "j4"])], group_mode="chain"
        )
        ids = [r["id"] for r in rows]
        self.assertIn("jobgroup:g1", ids)
        self.assertNotIn("j2", ids)
        self.assertNotIn("j4", ids)
        rows = rows_for(
            groups=[group("g1", "Grp", ["j2", "j4"])],
            group_mode="chain", expanded=["g1"],
        )
        self.assertEqual(
            [r["id"] for r in rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER],
            ["j2", "j4"],
        )

    def test_category_group_mode_folds(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j2", "j4"])], group_mode="category"
        )
        ids = [r["id"] for r in rows]
        self.assertEqual(ids.count("jobgroup:g1"), 1)
        self.assertNotIn("j2", ids)
        self.assertNotIn("j4", ids)
        section = rows[0]
        self.assertEqual(section["kind"], dash.ROW_GROUP_HEADER)
        self.assertIn("(5)", section["name"])

    def test_date_group_mode_still_folds(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j2", "j4"])], group_mode="date"
        )
        self.assertIn("jobgroup:g1", [r["id"] for r in rows])

    def test_state_group_mode_lists_members_flat(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j2", "j4"])], group_mode="state"
        )
        self.assertFalse([
            r for r in rows
            if r["kind"] in (dash.ROW_JOBGROUP_HEADER, dash.ROW_JOBGROUP_MEMBER)
        ])
        self.assertEqual(
            [r["id"] for r in rows],
            ["group:working", "j2", "group:done", "j5", "j4", "j3", "j1"],
        )
        names = [r["name"] for r in rows if r["kind"] == dash.ROW_GROUP_HEADER]
        self.assertEqual(names, ["── working (1) ──", "── done (4) ──"])

    def test_state_group_mode_section_order_follows_state_rank(self):
        states = ["done", "failed", "working", "stale", "blocked"]
        jobs = [
            job(f"s{i}", f"S{i}", f"2026-01-01T0{i}:00:00Z", state=s)
            for i, s in enumerate(states, 1)
        ]
        groups = [group("g1", "Grp", ["s1", "s3"])]
        rows = rows_for(jobs, groups=groups, group_mode="state")
        headers = [
            r["id"] for r in rows if r["kind"] == dash.ROW_GROUP_HEADER
        ]
        self.assertEqual(
            headers,
            ["group:blocked", "group:working", "group:stale",
             "group:done", "group:failed"],
        )
        expanded = rows_for(
            jobs, groups=groups, group_mode="state", expanded=["g1"]
        )
        self.assertEqual(
            [r["id"] for r in expanded], [r["id"] for r in rows]
        )

    def test_filter_keeps_header_with_matching_members(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j2", "j4"])], filter_query="Four"
        )
        header = [r for r in rows if r["kind"] == dash.ROW_JOBGROUP_HEADER]
        self.assertEqual(len(header), 1)
        self.assertEqual(header[0]["member_count"], 1)

    def test_plain_render(self):
        rows = rows_for(groups=[group("g1", "Grp", ["j2", "j4"])])
        header = [r for r in rows if r["kind"] == dash.ROW_JOBGROUP_HEADER][0]
        text = dash.format_row_plain(header)
        self.assertIn("▸ ▣ Grp (2 jobs:", text)
        header["expanded"] = True
        self.assertIn("▾ ▣", dash.format_row_plain(header))

    def test_open_and_blocked_members_hoisted_under_pinned(self):
        jobs = [
            job("a", "A", "2026-01-01T06:00:00Z"),
            job("b", "B", "2026-01-01T05:00:00Z", state="open"),
            job("c", "C", "2026-01-01T04:00:00Z", state="working"),
            job("d", "D", "2026-01-01T03:00:00Z", state="blocked"),
            job("e", "E", "2026-01-01T02:00:00Z", state="open"),
            job("p", "P", "2026-01-01T01:00:00Z"),
        ]
        rows = rows_for(
            jobs=jobs, groups=[group("g1", "Grp", ["a", "b", "c", "d", "e", "p"])],
            expanded=["g1"], pins=["p"],
        )
        self.assertEqual(rows[0]["id"], "jobgroup:g1")
        members = [r["id"] for r in rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]
        self.assertEqual(members, ["p", "d", "c", "b", "e", "a"])
        self.assertEqual(rows[0]["member_ids"], ["p", "d", "c", "b", "e", "a"])

    def test_group_header_sits_at_highest_attention_member(self):
        jobs = [
            job("x", "X", "2026-01-01T09:00:00Z"),
            job("a", "A", "2026-01-01T08:00:00Z"),
            job("y", "Y", "2026-01-01T07:00:00Z"),
            job("b", "B", "2026-01-01T06:00:00Z", state="open"),
        ]
        rows = rows_for(jobs=jobs, groups=[group("g1", "Grp", ["a", "b"])], expanded=["g1"])
        self.assertEqual([r["id"] for r in rows], ["jobgroup:g1", "b", "a", "x", "y"])

    def test_hoisting_applies_within_each_member_tier_of_current_group(self):
        jobs = [
            job("cur_done", "cur_done", "2026-01-01T09:00:00Z"),
            job("cur_open", "cur_open", "2026-01-01T08:00:00Z", state="open"),
            job("pin_done", "pin_done", "2026-01-01T07:00:00Z"),
            job("pin_blocked", "pin_blocked", "2026-01-01T06:00:00Z", state="blocked"),
            job("std_stopped", "std_stopped", "2026-01-01T05:00:00Z", state="stopped"),
            job("std_open", "std_open", "2026-01-01T04:00:00Z", state="open"),
        ]
        ids = [j["_id"] for j in jobs]
        expected = [
            "cur_open", "cur_done", "pin_blocked", "pin_done",
            "std_open", "std_stopped",
        ]
        for current in (False, True):
            with self.subTest(group_current=current):
                rows = rows_for(
                    jobs=jobs,
                    groups=[{**group("g1", "Grp", ids), "current": current}],
                    expanded=["g1"], pins=["pin_done", "pin_blocked"],
                    current_set={"cur_done", "cur_open"},
                )
                members = [
                    r["id"] for r in rows
                    if r["kind"] == dash.ROW_JOBGROUP_MEMBER
                ]
                self.assertEqual(members, expected)


class ClusteringOffTests(unittest.TestCase):
    HEADER_KINDS = (dash.ROW_JOBGROUP_HEADER, dash.ROW_JOBGROUP_MEMBER)

    def flat(self, group_mode, **kw):
        return rows_for(
            groups=[group("g1", "Grp", ["j1", "j3"])],
            group_mode=group_mode, cluster_groups=False, **kw
        )

    def test_no_job_group_rows_in_any_mode(self):
        for mode in ("none", "chain", "category", "pr"):
            with self.subTest(mode=mode):
                rows = self.flat(mode, expanded=["g1"])
                self.assertFalse(
                    [r for r in rows if r["kind"] in self.HEADER_KINDS]
                )
                self.assertEqual(
                    sorted(r["id"] for r in rows if r["kind"] == dash.ROW_JOB),
                    ["j1", "j2", "j3", "j4", "j5"],
                )

    def test_members_keep_group_name_but_are_not_grouped(self):
        seen = {}

        def capture(enriched):
            seen.update({e["id"]: e for e in enriched})
            return enriched

        with mock.patch.object(dash, "_propagate_chain_tiers", capture):
            self.flat("none")
        for jid in ("j1", "j3"):
            self.assertEqual(seen[jid]["group_name"], "Grp")
            self.assertFalse(seen[jid]["grouped"])
        self.assertEqual(seen["j2"]["group_name"], "")

    def test_clustering_on_still_folds(self):
        rows = rows_for(groups=[group("g1", "Grp", ["j1", "j3"])])
        self.assertTrue(
            [r for r in rows if r["kind"] == dash.ROW_JOBGROUP_HEADER]
        )


class PrefsTests(unittest.TestCase):
    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def test_missing_and_corrupt(self):
        self.assertEqual(dash._load_expanded_groups(), set())
        self.prefs.write_text("{broken")
        self.assertEqual(dash._load_expanded_groups(), set())
        self.prefs.write_text('{"expanded_groups": "nope"}')
        self.assertEqual(dash._load_expanded_groups(), set())
        self.prefs.write_text('{"expanded_groups": ["a", 3, null, "b"]}')
        self.assertEqual(dash._load_expanded_groups(), {"a", "b"})

    def test_save_merges_with_other_prefs(self):
        self.prefs.write_text(json.dumps({
            "hidden_columns": ["mem"], "expanded_chains": ["C"],
        }))
        dash._save_expanded_groups({"b", "a"})
        saved = json.loads(self.prefs.read_text())
        self.assertEqual(saved["expanded_groups"], ["a", "b"])
        self.assertEqual(saved["hidden_columns"], ["mem"])
        self.assertEqual(saved["expanded_chains"], ["C"])
        self.assertEqual(dash._load_expanded_groups(), {"a", "b"})


class FakeScr:
    def getmaxyx(self):
        return (30, 100)
    def erase(self):
        pass


class FakeDash(dash.Dashboard):
    def __init__(self, jobs, groups):
        self.scr = FakeScr()
        self.jobs = jobs
        self.groups = groups
        self.sidecar = {}
        self.pins = []
        self.pin_set = set()
        self.current = []
        self.current_set = set()
        self.mem_map = {}
        self.sort_idx = 0
        self.group_idx = 0
        self.search = ""
        self.expanded_chains = dash._load_expanded_chains()
        self.expanded_groups = dash._load_expanded_groups()
        self.selected = set()
        self.cursor = 0
        self.scroll = 0
        self.flash_msg = ""
        self.handoff_exit = False
        self.zombie_mode = False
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


class DashboardTests(unittest.TestCase):
    GROUPS = [group("g1", "Grp", ["j2", "j4"])]

    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def stored(self):
        return json.loads(self.prefs.read_text())["expanded_groups"]

    def test_toggle_persists_and_restores(self):
        d = FakeDash(JOBS, self.GROUPS)
        d.goto(dash.ROW_JOBGROUP_HEADER)
        d._toggle_expand()
        self.assertEqual(d.expanded_groups, {"g1"})
        self.assertEqual(self.stored(), ["g1"])
        self.assertEqual(
            len([r for r in d.rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]), 2
        )
        d2 = FakeDash(JOBS, self.GROUPS)
        self.assertEqual(d2.expanded_groups, {"g1"})
        d.goto(dash.ROW_JOBGROUP_HEADER)
        d._toggle_expand()
        self.assertEqual(self.stored(), [])

    def test_enter_on_header_toggles(self):
        d = FakeDash(JOBS, self.GROUPS)
        d.goto(dash.ROW_JOBGROUP_HEADER)
        d._enter_job()
        self.assertEqual(d.expanded_groups, {"g1"})

    def test_unknown_group_ids_not_persisted(self):
        self.prefs.write_text(json.dumps({"expanded_groups": ["g1", "stale"]}))
        d = FakeDash(JOBS, self.GROUPS)
        d._toggle_group("g1")
        d._toggle_group("g1")
        self.assertEqual(self.stored(), ["g1"])

    def test_left_on_member_collapses_and_lands_on_header(self):
        self.prefs.write_text(json.dumps({"expanded_groups": ["g1"]}))
        d = FakeDash(JOBS, self.GROUPS)
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        d._collapse_chain_at_cursor()
        self.assertEqual(d.expanded_groups, set())
        self.assertEqual(d.rows[d.cursor]["kind"], dash.ROW_JOBGROUP_HEADER)
        self.assertEqual(self.stored(), [])

    def test_expand_all_toggles_chains_and_groups(self):
        jobs = JOBS + [
            job("c1", "Chain [1/2] a", "2026-01-01T06:00:00Z"),
            job("c2", "Chain [2/2] b", "2026-01-01T07:00:00Z"),
        ]
        d = FakeDash(jobs, self.GROUPS)
        d._action_expand_all()
        self.assertEqual(d.expanded_groups, {"g1"})
        self.assertEqual(d.expanded_chains, {"Chain"})
        d._action_expand_all()
        self.assertEqual(d.expanded_groups, set())
        self.assertEqual(d.expanded_chains, set())

    def test_action_ids_and_resolve(self):
        d = FakeDash(JOBS, self.GROUPS)
        d.goto(dash.ROW_JOBGROUP_HEADER)
        self.assertEqual(d._get_action_ids(), ["j2", "j4"])
        self.assertEqual(d._resolve_ids(["jobgroup:g1", "j1"]), ["j2", "j4", "j1"])

    def test_member_row_is_actionable_job_row(self):
        self.prefs.write_text(json.dumps({"expanded_groups": ["g1"]}))
        d = FakeDash(JOBS, self.GROUPS)
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j4")
        self.assertEqual(d._get_action_ids(), ["j4"])


class RecScr:
    def __init__(self):
        self.calls = []

    def getmaxyx(self):
        return (30, 100)

    def addnstr(self, y, x, text, n, attr=0):
        self.calls.append((x, text, attr))


class JobGroupHeaderDrawTests(unittest.TestCase):
    GROUPS = [group("g1", "Grp", ["j2", "j4"])]

    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def draw_header(self, expanded):
        d = FakeDash(JOBS, self.GROUPS)
        d.hidden_columns = set()
        d.scr = RecScr()
        if expanded:
            d.expanded_groups.add("g1")
            d._rebuild_rows()
        d.goto(dash.ROW_JOBGROUP_HEADER)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(0, 100, d.rows[d.cursor], is_cursor=False, is_sel=False)
        return d.scr.calls

    def attr_for(self, calls, needle):
        return next(a for _, t, a in calls if needle in t)

    def test_collapsed_group_name_is_not_dimmed(self):
        calls = self.draw_header(expanded=False)
        name_attr = self.attr_for(calls, "Grp")
        self.assertEqual(name_attr & dash.curses.A_DIM, 0)
        self.assertEqual(name_attr & dash.curses.A_BOLD, 0)
        glyph_attr = self.attr_for(calls, dash.JOBGROUP_HEADER_GLYPH)
        self.assertEqual(glyph_attr & dash.curses.A_DIM, 0)

    def test_expanded_group_name_is_bold(self):
        calls = self.draw_header(expanded=True)
        name_attr = self.attr_for(calls, "Grp")
        self.assertNotEqual(name_attr & dash.curses.A_BOLD, 0)
        self.assertEqual(name_attr & dash.curses.A_DIM, 0)


class ChainHeaderDrawTests(unittest.TestCase):
    CHAIN_JOBS = [
        job("k1", "Alpha [1/2] one", "2026-01-01T01:00:00Z"),
        job("k2", "Alpha [2/2] two", "2026-01-01T02:00:00Z"),
    ]

    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def draw_header(self, expanded):
        d = FakeDash(self.CHAIN_JOBS, [])
        d.hidden_columns = set()
        d.scr = RecScr()
        d.expanded_chains = {"Alpha"} if expanded else set()
        d._rebuild_rows()
        d.goto(dash.ROW_CHAIN_HEADER)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(0, 100, d.rows[d.cursor], is_cursor=False, is_sel=False)
        return d.scr.calls

    def attr_for(self, calls, needle):
        return next(a for _, t, a in calls if needle in t)

    def test_collapsed_chain_name_is_not_dimmed(self):
        calls = self.draw_header(expanded=False)
        name_attr = self.attr_for(calls, "Alpha")
        self.assertEqual(name_attr & dash.curses.A_DIM, 0)
        self.assertEqual(name_attr & dash.curses.A_BOLD, 0)
        glyph_attr = self.attr_for(calls, dash.CHAIN_HEADER_GLYPH)
        self.assertEqual(glyph_attr & dash.curses.A_DIM, 0)

    def test_expanded_chain_name_is_bold(self):
        calls = self.draw_header(expanded=True)
        name_attr = self.attr_for(calls, "Alpha")
        self.assertNotEqual(name_attr & dash.curses.A_BOLD, 0)
        self.assertEqual(name_attr & dash.curses.A_DIM, 0)


class SectionHeaderDrawTests(unittest.TestCase):
    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def draw_header(self, collapsed):
        d = FakeDash(JOBS, [])
        d.hidden_columns = set()
        d.scr = RecScr()
        d.group_idx = dash.GROUP_MODES.index("state")
        d.collapsed_sections = (
            frozenset({"state:working"}) if collapsed else frozenset()
        )
        d._rebuild_rows()
        d.goto(dash.ROW_GROUP_HEADER, id="group:working")
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(0, 100, d.rows[d.cursor], is_cursor=False, is_sel=False)
        return d.scr.calls

    def test_collapsed_section_header_is_not_dimmed(self):
        (_, text, attr), = self.draw_header(collapsed=True)
        self.assertIn("▸", text)
        self.assertEqual(attr & dash.curses.A_DIM, 0)
        self.assertEqual(attr & dash.curses.A_BOLD, 0)

    def test_expanded_section_header_is_bold(self):
        (_, text, attr), = self.draw_header(collapsed=False)
        self.assertIn("▾", text)
        self.assertNotEqual(attr & dash.curses.A_BOLD, 0)
        self.assertEqual(attr & dash.curses.A_DIM, 0)


class HeaderTierGlyphTests(unittest.TestCase):
    CHAIN_JOBS = [
        job("k1", "Alpha [1/2] one", "2026-01-01T01:00:00Z"),
        job("k2", "Alpha [2/2] two", "2026-01-01T02:00:00Z"),
    ]

    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def group_header(self, flags=None, pins=()):
        rows = rows_for(
            groups=[{**group("g1", "Grp", ["j2", "j4"]), **(flags or {})}],
            pins=pins,
        )
        return next(r for r in rows if r["kind"] == dash.ROW_JOBGROUP_HEADER)

    def chain_header(self, **kw):
        rows = rows_for(jobs=self.CHAIN_JOBS, **kw)
        return next(r for r in rows if r["kind"] == dash.ROW_CHAIN_HEADER)

    def test_group_header_glyphs(self):
        cases = {
            "current": self.group_header({"current": True}),
            "pinned": self.group_header({"pinned": True}),
            "member_pinned": self.group_header(pins=["j2"]),
            "none": self.group_header(),
        }
        glyphs = {"current": "🔥", "pinned": "📌"}
        widths = set()
        for name, header in cases.items():
            text = dash.format_row_plain(header)
            for glyph in ("🔥", "📌"):
                self.assertEqual(glyph in text, glyphs.get(name) == glyph, name)
            widths.add(dash.display_width(text[: text.index("▸") + 1]))
        self.assertEqual(len(widths), 1)

    def test_group_header_glyph_hidden_with_pin_column(self):
        header = self.group_header({"current": True})
        text = dash.format_row_plain(header, hidden={"pin"})
        self.assertNotIn("🔥", text)
        self.assertNotIn("📌", text)

    def test_chain_header_glyphs(self):
        pinned = self.chain_header(pins=["k1"])
        self.assertIs(pinned["kind"], dash.ROW_CHAIN_HEADER)
        self.assertTrue(pinned["pinned"])
        self.assertIn("📌", dash.format_row_plain(pinned))
        current = self.chain_header(current_set={"k1"})
        self.assertIn("🔥", dash.format_row_plain(current))
        plain = dash.format_row_plain(self.chain_header())
        self.assertNotIn("🔥", plain)
        self.assertNotIn("📌", plain)
        self.assertEqual(
            dash.display_width(plain[: plain.index("▸") + 1]),
            dash.display_width(
                dash.format_row_plain(pinned)[: dash.format_row_plain(pinned).index("▸") + 1]
            ),
        )

    DEVIN_JOB = {
        "id": "abcdef12", "state": "working", "date_display": "", "age": "",
        "mem": "-", "category": "", "name": "n", "backend": "devin",
        "prs": [], "pinned": False, "indent": 0,
    }

    def devin_margin_x(self, hidden=None):
        prefix = dash.job_row_parts(self.DEVIN_JOB, 100, hidden)[0]
        return dash.display_width(prefix[: prefix.index(dash.DEVIN_GLYPH)])

    def test_header_tier_glyph_aligns_with_devin_margin(self):
        header = self.group_header({"current": True})
        for hidden in (set(), {"icon"}):
            plain = dash.format_row_plain(header, hidden=hidden)
            self.assertEqual(
                dash.display_width(plain[: plain.index("🔥")]),
                self.devin_margin_x(hidden), hidden,
            )

    def test_chain_header_tier_glyph_is_in_the_pin_column(self):
        # A chain header's text starts at the State column, so its Pin cell
        # is free: the mark goes where a job row has its own.
        header = self.chain_header(pins=["k1"])
        for hidden in (set(), {"icon"}, {"id"}, {"done", "icon", "id"}):
            plain = dash.format_row_plain(header, hidden=hidden)
            self.assertEqual(
                dash.display_width(plain[: plain.index("📌")]),
                dash.column_x("pin", hidden), sorted(hidden),
            )
            self.assertEqual(
                dash.display_width(plain[: plain.index("▸")]),
                dash.column_x("state", hidden) - 2, sorted(hidden),
            )

    def test_drawn_header_tier_glyph_aligns_with_devin_margin(self):
        d = FakeDash(JOBS, [{**group("g1", "Grp", ["j2", "j4"]), "current": True}])
        (first_x, prefix, _), *_ = self.draw(d, dash.ROW_JOBGROUP_HEADER)
        self.assertEqual(first_x, 0)
        self.assertEqual(
            dash.display_width(prefix[: prefix.index("🔥")]), self.devin_margin_x()
        )

    def draw(self, d, kind):
        d.hidden_columns = set()
        d.scr = RecScr()
        d.goto(kind)
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(0, 100, d.rows[d.cursor], is_cursor=False, is_sel=False)
        return d.scr.calls

    def assert_glyph_drawn(self, d, kind, header_glyph):
        calls = self.draw(d, kind)
        self.assertTrue(any("🔥" in t or "📌" in t for _, t, _ in calls))
        first_x = calls[0][0]
        at = next(i for i, (_, t, _) in enumerate(calls) if header_glyph in t)
        glyph_x = calls[at][0]
        # Everything left of the header glyph, written end to end (a chain
        # header has the blank cells up to its fold arrow after the lead).
        lead = "".join(t for _, t, _ in calls[:at])
        self.assertEqual(glyph_x, first_x + dash.display_width(lead))
        self.assertNotEqual(glyph_x, first_x + len(lead))
        d.hidden_columns = {"pin"}
        d.scr = RecScr()
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(0, 100, d.rows[d.cursor], is_cursor=False, is_sel=False)
        self.assertFalse(any("🔥" in t or "📌" in t for _, t, _ in d.scr.calls))

    def test_group_header_drawn_with_glyph(self):
        d = FakeDash(JOBS, [{**group("g1", "Grp", ["j2", "j4"]), "current": True}])
        calls = self.draw(d, dash.ROW_JOBGROUP_HEADER)
        self.assertTrue(any("🔥" in t for _, t, _ in calls))
        self.assert_glyph_drawn(d, dash.ROW_JOBGROUP_HEADER, dash.JOBGROUP_HEADER_GLYPH)

    def test_chain_header_drawn_with_glyph(self):
        d = FakeDash(self.CHAIN_JOBS, [])
        d.pins = ["k1"]
        d.pin_set = {"k1"}
        d._rebuild_rows()
        self.assert_glyph_drawn(d, dash.ROW_CHAIN_HEADER, dash.CHAIN_HEADER_GLYPH)

    def test_read_current(self):
        jobs_dir = Path(tempfile.mkdtemp())
        self.assertEqual(dash.read_current(jobs_dir), [])
        (jobs_dir / "current.json").write_text("{bad")
        self.assertEqual(dash.read_current(jobs_dir), [])
        (jobs_dir / "current.json").write_text('["a"]')
        self.assertEqual(dash.read_current(jobs_dir), ["a"])

    def test_render_mode_reads_current_json(self):
        jobs_dir = Path(tempfile.mkdtemp())
        for jid, name, created in (
            ("aaaaaaaa", "Cur job", "2026-01-01T01:00:00Z"),
            ("bbbbbbbb", "Other job", "2026-01-01T02:00:00Z"),
        ):
            (jobs_dir / jid).mkdir()
            (jobs_dir / jid / "state.json").write_text(json.dumps({
                "name": name, "state": "done",
                "createdAt": created, "updatedAt": created,
            }))
        (jobs_dir / "current.json").write_text('["aaaaaaaa"]')
        env = {
            **os.environ,
            "SB_AGENTS_JOBS_DIR": str(jobs_dir),
            "SB_AGENTS_SIDECAR": str(jobs_dir / "sidecar.json"),
        }
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"),
             "--render", "--color", "never"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.splitlines()
        cur = next(l for l in out if "Cur job" in l)
        other = next(l for l in out if "Other job" in l)
        # The pin mark sits just left of the state.
        self.assertRegex(cur, r" C +done ")
        self.assertNotRegex(other, r" C +done ")
        self.assertRegex(other, r"   done ")

    def test_render_group_column_follows_clustering_pref(self):
        jobs_dir = Path(tempfile.mkdtemp())
        for jid, name, created in (
            ("aaaaaaaa", "Grouped job", "2026-01-01T01:00:00Z"),
            ("bbbbbbbb", "Loose job", "2026-01-01T02:00:00Z"),
        ):
            (jobs_dir / jid).mkdir()
            (jobs_dir / jid / "state.json").write_text(json.dumps({
                "name": name, "state": "done",
                "createdAt": created, "updatedAt": created,
            }))
        (jobs_dir / "groups.json").write_text(json.dumps([{
            "id": "g1", "name": "Grp", "created": "2026-01-01T00:00:00Z",
            "jobs": ["aaaaaaaa"],
        }]))

        def render(prefs):
            home = Path(tempfile.mkdtemp())
            (home / ".claude").mkdir()
            (home / ".claude" / "aiw-dash-prefs.json").write_text(
                json.dumps(prefs)
            )
            env = {
                **os.environ,
                "HOME": str(home),
                "SB_AGENTS_JOBS_DIR": str(jobs_dir),
                "SB_AGENTS_SIDECAR": str(jobs_dir / "sidecar.json"),
            }
            return subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"),
                 "--render", "--color", "never", "--group", "none"],
                env=env, capture_output=True, text=True, check=True,
            ).stdout.splitlines()

        out = render({"group_clustering": False})
        grouped = next(l for l in out if "Grouped job" in l)
        loose = next(l for l in out if "Loose job" in l)
        self.assertIn("Grp", grouped)
        self.assertNotIn("Grp", loose)
        self.assertFalse(any(dash.JOBGROUP_HEADER_GLYPH in l for l in out))

        out = render({"group_clustering": False, "hidden_columns": ["group"]})
        self.assertFalse(any("Grp" in l for l in out))

        out = render({"group_clustering": True})
        self.assertTrue(any(dash.JOBGROUP_HEADER_GLYPH in l for l in out))
        self.assertFalse(
            any("Grp" in l for l in out if "Grouped job" in l)
        )


class RealDash(dash.Dashboard):
    """Dashboard over a real temp jobs dir so reload() runs for real."""

    def __init__(self, jobs_dir):
        self.scr = FakeScr()
        self.jobs_dir = jobs_dir
        self.sidecar_path = jobs_dir / "sidecar.json"
        self.pins = []
        self.pin_set = set()
        self.current = []
        self.current_set = set()
        self.mem_map = {}
        self.sort_idx = 0
        self.group_idx = 0
        self.search = ""
        self.expanded_chains = dash._load_expanded_chains()
        self.expanded_groups = dash._load_expanded_groups()
        self.groups = []
        self.selected = set()
        self.cursor = 0
        self.scroll = 0
        self.flash_msg = ""
        self.handoff_exit = False
        self.zombie_mode = False
        self.jobs = []
        self.total_jobs = 0
        self.reload()

    def _devin_sessions(self, force=False):
        return [], set(), set()

    def _clamp_scroll(self):
        pass

    def goto(self, kind, **match):
        for i, r in enumerate(self.rows):
            if r["kind"] == kind and all(r.get(k) == v for k, v in match.items()):
                self.cursor = i
                return
        raise AssertionError(f"no {kind} row {match}")


class TempJobsBase(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.prefs = base / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs
        self._orig_devin_cache = dash._devin_available_cache
        dash._devin_available_cache = True
        self.jobs_dir = base / "jobs"
        self.jobs_dir.mkdir()
        for j in JOBS + [
            job("c1", "Chain [1/2] a", "2026-01-01T06:00:00Z"),
            job("c2", "Chain [2/2] b", "2026-01-01T07:00:00Z"),
        ]:
            d = self.jobs_dir / j["_id"]
            d.mkdir()
            state = {k: v for k, v in j.items() if k != "_id"}
            (d / "state.json").write_text(json.dumps(state))
        self.d = RealDash(self.jobs_dir)
        self.name = "Release work"
        self.d._input_prompt = lambda *a, **k: self.name

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig
        dash._devin_available_cache = self._orig_devin_cache

    @property
    def groups_file(self):
        return self.jobs_dir / "groups.json"

    def stored(self):
        return json.loads(self.groups_file.read_text())



class NewGroupTests(TempJobsBase):
    def test_creates_group_from_selection(self):
        d = self.d
        d.selected = {"j1", "j3"}
        d.flash_msg = ""
        d._action_new_group()
        (g,) = self.stored()
        self.assertRegex(g["id"], r"^[0-9a-f]{8}$")
        self.assertEqual(g["name"], "Release work")
        self.assertRegex(g["created"], r"^\d{4}-\d\d-\d\dT[\d:.]+Z$")
        self.assertEqual(g["jobs"], ["j3", "j1"])
        self.assertIn(g["id"], d.expanded_groups)
        self.assertEqual(d.rows[d.cursor]["id"], f"jobgroup:{g['id']}")
        self.assertEqual(d.selected, set())
        self.assertIn("'Release work'", d.flash_msg)
        self.assertIn("2 jobs", d.flash_msg)
        self.assertEqual(
            len([r for r in d.rows if r["kind"] == dash.ROW_JOBGROUP_MEMBER]), 2
        )

    def test_cursor_only_makes_single_job_group(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        d._action_new_group()
        (g,) = self.stored()
        self.assertEqual(g["jobs"], ["j2"])
        self.assertIn("1 job)", d.flash_msg)

    def test_cancel_and_blank_write_nothing(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        d.flash_msg = "before"
        for answer in (None, "", "   "):
            d._input_prompt = lambda *a, _a=answer, **k: _a
            d._action_new_group()
            self.assertFalse(self.groups_file.exists())
            self.assertEqual(d.flash_msg, "before")

    def test_duplicate_name_rejected(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        d._action_new_group()
        before = self.groups_file.read_text()
        d.goto(dash.ROW_JOB, id="j1")
        self.name = "RELEASE work"
        d._action_new_group()
        self.assertIn("already exists", d.flash_msg)
        self.assertEqual(self.groups_file.read_text(), before)

    def test_chain_step_pulls_whole_chain(self):
        d = self.d
        d.selected = {"c1"}
        d._action_new_group()
        (g,) = self.stored()
        self.assertEqual(sorted(g["jobs"]), ["c1", "c2"])

    def test_chain_step_pulls_whole_chain_in_category_mode(self):
        d = self.d
        d.group_idx = dash.GROUP_MODES.index("category")
        d._rebuild_rows()
        d.goto(dash.ROW_JOB, id="c1")
        d._action_new_group()
        (g,) = self.stored()
        self.assertEqual(sorted(g["jobs"]), ["c1", "c2"])

    def test_moving_job_empties_old_group(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        self.name = "A"
        d._action_new_group()
        gid_a = self.stored()[0]["id"]
        self.assertIn(gid_a, dash._load_expanded_groups())
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        self.name = "B"
        d._action_new_group()
        groups = self.stored()
        self.assertEqual([g["name"] for g in groups], ["B"])
        self.assertEqual(groups[0]["jobs"], ["j2"])
        self.assertNotIn(gid_a, d.expanded_groups)
        self.assertNotIn(gid_a, dash._load_expanded_groups())

    def test_moving_job_keeps_nonempty_old_group(self):
        d = self.d
        d.selected = {"j1", "j2"}
        self.name = "A"
        d._action_new_group()
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        self.name = "B"
        d._action_new_group()
        by_name = {g["name"]: g["jobs"] for g in self.stored()}
        self.assertEqual(by_name, {"A": ["j1"], "B": ["j2"]})

    def test_write_failure_leaves_state_untouched(self):
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        orig = dash._helper.write_groups

        def boom(*a, **k):
            raise OSError("read-only")

        dash._helper.write_groups = boom
        try:
            d._action_new_group()
        finally:
            dash._helper.write_groups = orig
        self.assertTrue(d.flash_msg.startswith("Could not write"))
        self.assertEqual(d.groups, [])
        self.assertEqual(d.expanded_groups, set())

    def test_no_jobs_selected(self):
        d = self.d
        d.rows = []
        d._action_new_group()
        self.assertEqual(d.flash_msg, "No jobs selected")
        self.assertFalse(self.groups_file.exists())

    def test_G_key_dispatches(self):
        d = self.d
        calls = []
        d._action_new_group = lambda: calls.append(1)
        d._handle_key(ord("G"))
        self.assertEqual(calls, [1])

    def test_n_and_ctrl_n_are_claude_and_ctrl_alt_n_is_devin(self):
        d = self.d
        d.tab = dash.TAB_JOBS
        calls = []
        d._action_new_devin = lambda: calls.append("devin")
        d._action_new_job = lambda: calls.append("job")
        d._handle_key(ord("n"))
        d._handle_key(14)
        self.assertEqual(calls, ["job", "job"])
        for seq in ("\x0e", "[110;7u", "[27;7;110~", "[110;5u"):
            d._read_escape_seq = lambda seq=seq: seq
            self.assertTrue(d._handle_key(27))
        self.assertEqual(calls, ["job", "job", "devin", "devin", "devin", "job"])

    def test_q_and_bare_esc_ask_before_quitting(self):
        d = self.d
        d.tab = dash.TAB_JOBS
        d._read_escape_seq = lambda: ""
        asked = []
        d._confirm = lambda title, items: asked.append(title) or False
        self.assertTrue(d._handle_key(27))
        self.assertEqual(asked, ["Quit the dashboard?"])
        d._confirm = lambda title, items: True
        self.assertFalse(d._handle_key(27))
        # q asks the same question
        asked.clear()
        d._confirm = lambda title, items: asked.append(title) or False
        self.assertTrue(d._handle_key(ord("q")))
        self.assertEqual(asked, ["Quit the dashboard?"])
        d._confirm = lambda title, items: True
        self.assertFalse(d._handle_key(ord("q")))

    def test_ctrl_c_asks_before_quitting(self):
        d = self.d
        d.tab = dash.TAB_JOBS
        d.searching = False
        d.draw = lambda: None
        d._disable_bracketed_paste = lambda: None

        def getch():
            raise KeyboardInterrupt

        d._getch = getch
        asked = []
        answers = iter([False, True])
        d._confirm = lambda title, items: asked.append((title, items)) or next(answers)
        d.run()  # first Ctrl-C declined → loop continues; second confirmed → returns
        self.assertEqual(asked, [("Quit the dashboard?", []), ("Quit the dashboard?", [])])

    def test_ctrl_c_inside_quit_prompt_cancels(self):
        d = self.d

        def confirm(title, items):
            raise KeyboardInterrupt

        d._confirm = confirm
        self.assertTrue(d._confirm_quit())

    def test_quit_prompt_has_no_bypass_hint(self):
        src = inspect.getsource(dash.Dashboard._confirm_quit)
        self.assertNotIn("without asking", src)

    def test_shift_n_is_devin(self):
        # Ctrl-Alt-N reaches the app as plain Ctrl-N on macOS terminals that
        # don't send Option as Esc+, so N must launch Devin on its own.
        d = self.d
        d.tab = dash.TAB_JOBS
        calls = []
        d._action_new_devin = lambda: calls.append("devin")
        d._action_new_job = lambda: calls.append("job")
        d._handle_key(ord("N"))
        self.assertEqual(calls, ["devin"])


def named(gid, name, created):
    return {"id": gid, "name": name, "created": created, "jobs": ["x"]}


class FilterSortGroupsTests(unittest.TestCase):
    GS = [
        named("a", "release work", "2026-01-02T00:00:00.000Z"),
        named("b", "Bugfix", "2026-01-03T00:00:00.000Z"),
        named("c", "Alpha", "2026-01-01T00:00:00.000Z"),
        named("d", "alpha", "2026-01-01T00:00:00.000Z"),
    ]

    def ids(self, q, mode):
        return [g["id"] for g in dash.filter_sort_groups(self.GS, q, mode)]

    def test_created_newest_first_with_name_ties(self):
        self.assertEqual(self.ids("", "created"), ["b", "a", "c", "d"])

    def test_name_sort_case_insensitive(self):
        self.assertEqual(self.ids("", "name"), ["c", "d", "b", "a"])

    def test_name_ties_by_created_desc(self):
        gs = [
            named("old", "Same", "2026-01-01T00:00:00.000Z"),
            named("new", "same", "2026-02-01T00:00:00.000Z"),
        ]
        self.assertEqual(
            [g["id"] for g in dash.filter_sort_groups(gs, "", "name")],
            ["new", "old"],
        )

    def test_fuzzy_subsequence(self):
        self.assertEqual(self.ids("rw", "created"), ["a"])
        self.assertEqual(self.ids("zzz", "created"), [])


class PickerDash(dash.Dashboard):
    def __init__(self, keys):
        self.scr = mock.Mock()
        self.scr.getmaxyx.return_value = (30, 100)
        self._keys = iter(keys)
        self._read_escape_seq = lambda: ""

    def _getch(self):
        return next(self._keys)


def pick(keys, groups, allow_remove=False, sort=None, names=(), allow_new=False):
    d = PickerDash(keys)
    if sort:
        d.group_picker_sort = sort
    with mock.patch.object(dash.curses, "color_pair", return_value=0):
        return d, d._pick_group(
            "T", groups, allow_remove, names=names, allow_new=allow_new
        )


def drawn(d):
    """(y, text) of every addnstr call on the picker's mock screen."""
    return [(c.args[0], c.args[2]) for c in d.scr.addnstr.call_args_list]


class PickGroupTests(unittest.TestCase):
    GS = FilterSortGroupsTests.GS

    def test_enter_returns_highlighted(self):
        _, r = pick([10], self.GS)
        self.assertEqual(r["id"], "b")
        _, r = pick([dash.curses.KEY_DOWN, 10], self.GS)
        self.assertEqual(r["id"], "a")

    def test_typing_narrows(self):
        _, r = pick([ord("r"), ord("w"), 10], self.GS)
        self.assertEqual(r["id"], "a")

    def test_tab_flips_sort(self):
        d, r = pick([9, 10], self.GS)
        self.assertEqual(d.group_picker_sort, "name")
        self.assertEqual(r["id"], "b")  # cursor stays on the same group
        d, r = pick([9, ord("a"), 10], self.GS)
        self.assertEqual(r["id"], "c")

    def test_esc_cancels(self):
        _, r = pick([27], self.GS)
        self.assertIsNone(r)

    def test_remove_row_first(self):
        _, r = pick([10], self.GS, allow_remove=True)
        self.assertEqual(r, "remove")
        _, r = pick([ord("z"), ord("z"), 10], self.GS, allow_remove=True)
        self.assertEqual(r, "remove")

    def test_empty_list_returns_none(self):
        _, r = pick([ord("z"), 10], self.GS)
        self.assertIsNone(r)

    def test_backspace_and_ctrl_u_restore(self):
        _, r = pick([ord("z"), 127, 10], self.GS)
        self.assertEqual(r["id"], "b")
        _, r = pick([ord("z"), ord("z"), 21, 10], self.GS)
        self.assertEqual(r["id"], "b")

    def test_names_do_not_affect_navigation(self):
        _, r = pick([10], self.GS, names=["A long job name"])
        self.assertEqual(r["id"], "b")

    def test_names_block_shifts_layout(self):
        d, _ = pick([10], self.GS, names=["A long job name"])
        calls = drawn(d)
        self.assertIn((1, "  • A long job name"), calls)
        self.assertIn((3, " > "), calls)

    def test_long_name_wraps_within_screen(self):
        name = " ".join(["word"] * 40)
        self.assertGreater(len(name), 100)
        d, _ = pick([10], self.GS, names=[name])
        block = [t for y, t in drawn(d) if t.startswith(("  • ", "    "))
                 and y < 5]
        self.assertGreaterEqual(len(block), 2)
        for t in block:
            self.assertLessEqual(dash.display_width(t), 100)

    def test_new_row_absent_by_default(self):
        d, _ = pick([10], self.GS)
        self.assertFalse(any("New group" in t for _, t in drawn(d)))

    def test_new_row_is_last_and_returns_query(self):
        # 4 groups + the new row: Enter on the top row still picks a group
        _, r = pick([10], self.GS, allow_new=True)
        self.assertEqual(r["id"], "b")
        keys = [dash.curses.KEY_DOWN] * 4 + [10]
        _, r = pick(keys, self.GS, allow_new=True)
        self.assertEqual(r, ("new", ""))

    def test_new_row_survives_filter_and_carries_query(self):
        _, r = pick([ord("z"), ord("z"), 10], self.GS, allow_new=True)
        self.assertEqual(r, ("new", "zz"))

    def test_new_row_after_remove_row_when_both(self):
        _, r = pick([10], self.GS, allow_remove=True, allow_new=True)
        self.assertEqual(r, "remove")
        keys = [ord("z")] + [dash.curses.KEY_DOWN, 10]
        _, r = pick(keys, self.GS, allow_remove=True, allow_new=True)
        self.assertEqual(r, ("new", "z"))

    def test_new_row_keeps_cursor_across_tab(self):
        keys = [ord("z"), 9, 10]
        d, r = pick(keys, self.GS, allow_new=True)
        self.assertEqual(d.group_picker_sort, "name")
        self.assertEqual(r, ("new", "z"))

    def test_names_block_capped_with_more_line(self):
        names = [f"job {i}" for i in range(20)]
        d, _ = pick([10], self.GS, names=names)
        ys = {y: t for y, t in drawn(d) if y <= 9}
        self.assertEqual(ys[8], "  … and 13 more")
        self.assertEqual(ys[1], "  • job 0")
        self.assertEqual(ys[7], "  • job 6")
        self.assertTrue(ys[9].startswith("─"))


class ChainGroupSyncTests(TempJobsBase):
    def write(self, groups):
        self.groups_file.write_text(json.dumps(groups))

    def g(self, gid, name, jobs):
        return group(gid, name, jobs)

    def test_reload_pulls_missing_step_into_group(self):
        self.write([self.g("g1", "A", ["c1"])])
        self.d.reload()
        self.assertEqual(self.stored()[0]["jobs"], ["c1", "c2"])
        self.assertEqual(self.d.groups[0]["jobs"], ["c1", "c2"])

    def test_reload_moves_chain_to_first_group_and_drops_empty(self):
        self.write([
            self.g("gA", "A", ["c1"]),
            self.g("gB", "B", ["c2"]),
            self.g("gC", "C", ["j1", "c2"]),
        ])
        self.d.reload()
        by_name = {g["name"]: g["jobs"] for g in self.stored()}
        self.assertEqual(by_name, {"A": ["c1", "c2"], "C": ["j1"]})

    def test_reload_leaves_consistent_groups_untouched(self):
        self.write([self.g("g1", "A", ["c1", "c2"])])
        before = self.groups_file.read_text()
        self.d.reload()
        self.assertEqual(self.groups_file.read_text(), before)

    def _nested_setup(self, chains):
        self.write([self.g("g1", "A", ["c1", "c2"])])
        d = self.d
        d.expanded_groups = {"g1"}
        d.expanded_chains = set(chains)
        d.reload()
        return d

    def test_group_id_at_cursor_for_nested_chain_rows(self):
        d = self._nested_setup({"Chain"})
        d.goto(dash.ROW_CHAIN_HEADER, name="Chain")
        self.assertEqual(d._group_id_at_cursor(), "g1")
        d.goto(dash.ROW_CHAIN_STEP, id="c2")
        self.assertEqual(d._group_id_at_cursor(), "g1")
        d.goto(dash.ROW_JOB, id="j1")
        self.assertIsNone(d._group_id_at_cursor())

    def test_left_on_collapsed_nested_chain_collapses_group(self):
        d = self._nested_setup(set())
        d.goto(dash.ROW_CHAIN_HEADER, name="Chain")
        d._collapse_chain_at_cursor()
        self.assertNotIn("g1", d.expanded_groups)
        self.assertEqual(d.rows[d.cursor]["id"], "jobgroup:g1")


class SharedMetaWriteTests(TempJobsBase):
    @property
    def sidecar_file(self):
        return self.jobs_dir / "sidecar.json"

    def load_dash(self, sidecar=None, groups=None):
        if sidecar is not None:
            helper.save_sidecar(self.sidecar_file, sidecar)
        if groups is not None:
            helper.write_groups(self.jobs_dir, groups)
        self.d.reload()
        return self.d

    def test_sidecar_keeps_entries_added_since_reload(self):
        d = self.load_dash(sidecar={"a": {"category": "A"}})
        helper.save_sidecar(self.sidecar_file, {
            "a": {"category": "A"}, "newjob": {"category": "X"},
        })
        d.sidecar["a"]["note"] = "n"
        d._save_sidecar()
        self.assertEqual(json.loads(self.sidecar_file.read_text()), {
            "a": {"category": "A", "note": "n"}, "newjob": {"category": "X"},
        })
        self.assertIn("newjob", d.sidecar)

    def test_sidecar_deletion_is_not_resurrected(self):
        d = self.load_dash(sidecar={"a": {"category": "A"}, "b": {"category": "B"}})
        d.sidecar.pop("b")
        d._save_sidecar()
        self.assertEqual(
            json.loads(self.sidecar_file.read_text()), {"a": {"category": "A"}}
        )

    def test_groups_keep_jobs_appended_since_reload(self):
        d = self.load_dash(groups=[group("g1", "Old", ["j1"])])
        helper.write_groups(self.jobs_dir, [group("g1", "Old", ["j1", "j2"])])
        merged = d._save_groups([{**d.groups[0], "name": "New"}])
        self.assertEqual(self.stored(), merged)
        self.assertEqual(self.stored()[0]["name"], "New")
        self.assertEqual(self.stored()[0]["jobs"], ["j1", "j2"])

    def test_rename_group_adopts_merged_jobs(self):
        d = self.load_dash(groups=[group("g1", "Old", ["j1"])])
        helper.write_groups(self.jobs_dir, [group("g1", "Old", ["j1", "j2"])])
        d._input_prompt = lambda *a, **k: "New"
        d.expanded_groups = {"g1"}
        d.reload()
        helper.write_groups(self.jobs_dir, [group("g1", "Old", ["j1", "j2", "j3"])])
        d._rename_group({"group_id": "g1", "name": "Old", "id": "jobgroup:g1"})
        self.assertEqual(self.stored()[0]["jobs"], ["j1", "j2", "j3"])
        self.assertEqual(d.groups[0]["jobs"], ["j1", "j2", "j3"])
        self.assertEqual(d.groups[0]["name"], "New")

    def test_groups_removal_is_not_resurrected(self):
        d = self.load_dash(groups=[group("g1", "G", ["j1", "j2"])])
        d._save_groups([{**d.groups[0], "jobs": ["j1"]}])
        self.assertEqual(self.stored()[0]["jobs"], ["j1"])
        d._save_groups([{**d.groups[0], "jobs": ["j1"]}])
        self.assertEqual(self.stored()[0]["jobs"], ["j1"])


class AddToGroupTests(TempJobsBase):
    def make(self, name, ids):
        self.d.selected = set(ids)
        self.name = name
        self.d._action_new_group()
        self.d.selected = set()
        return [g for g in self.stored() if g["name"] == name][0]

    def pick_returns(self, value):
        seen = {}

        def fake(title, groups, allow_remove=False, names=(), allow_new=False,
                 remove_label=None):
            seen.update(
                title=title, groups=groups, allow_remove=allow_remove,
                names=list(names), allow_new=allow_new,
            )
            return value(groups) if callable(value) else value

        self.d._pick_group = fake
        return seen

    def test_passes_selected_names_in_row_order(self):
        a = self.make("A", ["j3"])
        self.d.selected = {"j1", "j5"}
        seen = self.pick_returns(None)
        self.d._action_add_to_group()
        self.assertEqual(seen["names"], ["Five", "One"])

    def test_ordered_ids(self):
        d = self.d
        order = [r["id"] for r in d.rows]
        self.assertEqual(d._ordered_ids(["j1", "j5"]), ["j5", "j1"])
        self.assertLess(order.index("j5"), order.index("j1"))
        self.assertEqual(
            d._ordered_ids(["zz", "j1", "yy", "j5"]), ["j5", "j1", "zz", "yy"]
        )

    def test_adds_cursor_job_to_chosen_group(self):
        a = self.make("A", ["j1"])
        self.d.goto(dash.ROW_JOB, id="j2")
        self.pick_returns(lambda gs: [g for g in gs if g["id"] == a["id"]][0])
        self.d._action_add_to_group()
        (g,) = self.stored()
        self.assertEqual(g["jobs"], ["j1", "j2"])
        self.assertIn(a["id"], self.d.expanded_groups)
        self.assertEqual(self.d.rows[self.d.cursor]["id"], f"jobgroup:{a['id']}")
        self.assertIn("Added 1 job to 'A'", self.d.flash_msg)

    def test_chain_step_moves_whole_chain_into_group(self):
        d = self.d
        a = self.make("Release work", ["j2"])
        d.expanded_chains = d.expanded_chains | {"Chain"}
        d._rebuild_rows()
        d.goto(dash.ROW_CHAIN_STEP, id="c1")
        seen = self.pick_returns(lambda gs: [g for g in gs if g["id"] == a["id"]][0])
        d._action_add_to_group()
        (g,) = self.stored()
        self.assertEqual(g["jobs"], ["j2", "c1", "c2"])
        self.assertEqual(seen["names"], ["⛓ Chain (2 steps)"])
        self.assertEqual(d.flash_msg, "Added chain (2 steps) to 'Release work'")
        self.assertIn(a["id"], d.expanded_groups)
        nested = [
            r for r in d.rows
            if r["kind"] == dash.ROW_CHAIN_HEADER and r["id"] == "chain:Chain"
        ]
        self.assertEqual([r["indent"] for r in nested], [1])

    def test_move_between_groups(self):
        a = self.make("A", ["j1", "j2"])
        b = self.make("B", ["j3"])
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        self.pick_returns(lambda gs: [g for g in gs if g["id"] == b["id"]][0])
        self.d._action_add_to_group()
        by_name = {g["name"]: g["jobs"] for g in self.stored()}
        self.assertEqual(by_name, {"A": ["j1"], "B": ["j3", "j2"]})

    def test_move_empties_source(self):
        a = self.make("A", ["j1"])
        b = self.make("B", ["j3"])
        self.assertIn(a["id"], dash._load_expanded_groups())
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j1")
        seen = self.pick_returns(lambda gs: [g for g in gs if g["id"] == b["id"]][0])
        self.d._action_add_to_group()
        self.assertEqual([g["name"] for g in self.stored()], ["B"])
        self.assertNotIn(a["id"], self.d.expanded_groups)
        self.assertNotIn(a["id"], dash._load_expanded_groups())
        self.assertEqual([g["name"] for g in seen["groups"]], ["B"])
        self.assertTrue(seen["allow_remove"])

    def test_remove_path(self):
        a = self.make("A", ["j1", "j2"])
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        self.pick_returns("remove")
        self.d._action_add_to_group()
        (g,) = self.stored()
        self.assertEqual(g["jobs"], ["j1"])
        self.assertEqual(self.d.rows[self.d.cursor]["id"], "j2")
        self.assertIn("Removed 1 job from 1 group(s)", self.d.flash_msg)

    def test_no_groups_goes_straight_to_name_prompt(self):
        self.d.goto(dash.ROW_JOB, id="j2")
        seen = self.pick_returns(None)
        self.name = "Fresh"
        self.d._action_add_to_group()
        self.assertEqual(seen, {})
        (g,) = self.stored()
        self.assertEqual((g["name"], g["jobs"]), ("Fresh", ["j2"]))
        self.assertIn("Created group 'Fresh'", self.d.flash_msg)

    def test_no_groups_cancelled_prompt_writes_nothing(self):
        self.d.goto(dash.ROW_JOB, id="j2")
        self.pick_returns(None)
        self.d._input_prompt = lambda *a, **k: None
        self.d._action_add_to_group()
        self.assertFalse(self.groups_file.exists())

    def test_new_choice_creates_group_prefilled_with_query(self):
        a = self.make("A", ["j1"])
        self.d.selected = {"j2", "j3"}
        prompts = []

        def prompt(text, allow_empty=False, initial=""):
            prompts.append((text, initial))
            return "Rel work"

        self.d._input_prompt = prompt
        seen = self.pick_returns(("new", "Rel"))
        self.d._action_add_to_group()
        self.assertTrue(seen["allow_new"])
        self.assertEqual(prompts, [("New group name", "Rel")])
        by_name = {g["name"]: g["jobs"] for g in self.stored()}
        self.assertEqual(by_name, {"A": ["j1"], "Rel work": ["j2", "j3"]})
        new = [g for g in self.d.groups if g["name"] == "Rel work"][0]
        self.assertIn(new["id"], self.d.expanded_groups)
        self.assertEqual(self.d.rows[self.d.cursor]["id"], f"jobgroup:{new['id']}")
        self.assertEqual(self.d.selected, set())
        self.assertIn("Created group 'Rel work' (2 jobs)", self.d.flash_msg)

    def test_new_choice_moves_job_out_of_old_group(self):
        a = self.make("A", ["j1", "j2"])
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        self.name = "B"
        self.pick_returns(("new", ""))
        self.d._action_add_to_group()
        by_name = {g["name"]: g["jobs"] for g in self.stored()}
        self.assertEqual(by_name, {"A": ["j1"], "B": ["j2"]})

    def test_new_choice_duplicate_name_rejected(self):
        a = self.make("A", ["j1"])
        before = self.groups_file.read_text()
        self.d.goto(dash.ROW_JOB, id="j2")
        self.name = "a"
        self.pick_returns(("new", ""))
        self.d._action_add_to_group()
        self.assertIn("already exists", self.d.flash_msg)
        self.assertEqual(self.groups_file.read_text(), before)

    def test_new_choice_cancelled_prompt_writes_nothing(self):
        self.make("A", ["j1"])
        before = self.groups_file.read_text()
        self.d.goto(dash.ROW_JOB, id="j2")
        self.d._input_prompt = lambda *a, **k: None
        self.pick_returns(("new", ""))
        self.d._action_add_to_group()
        self.assertEqual(self.groups_file.read_text(), before)

    def test_cancel_writes_nothing(self):
        self.make("A", ["j1"])
        before = self.groups_file.read_text()
        self.d.goto(dash.ROW_JOB, id="j2")
        self.pick_returns(None)
        self.d._action_add_to_group()
        self.assertEqual(self.groups_file.read_text(), before)

    def test_write_failure_leaves_state(self):
        a = self.make("A", ["j1"])
        self.d.goto(dash.ROW_JOB, id="j2")
        self.pick_returns(lambda gs: gs[0])
        before = [dict(g) for g in self.d.groups]
        orig = dash._helper.write_groups

        def boom(*a, **k):
            raise OSError("ro")

        dash._helper.write_groups = boom
        try:
            self.d._action_add_to_group()
        finally:
            dash._helper.write_groups = orig
        self.assertTrue(self.d.flash_msg.startswith("Could not write"))
        self.assertEqual(self.d.groups, before)

    def test_fully_selected_group_not_offered(self):
        a = self.make("A", ["j1", "j2"])
        b = self.make("B", ["j3"])
        self.d.selected = {"j1", "j2"}
        seen = self.pick_returns(None)
        self.d._action_add_to_group()
        self.assertEqual([g["name"] for g in seen["groups"]], ["B"])

    def test_ctrl_g_key_dispatches(self):
        calls = []
        self.d._action_add_to_group = lambda: calls.append(1)
        self.d._handle_key(7)
        self.assertEqual(calls, [1])

    def test_csi_u_ctrl_g_decodes(self):
        self.assertEqual(dash.Dashboard.decode_csi_key("[103;5u"), 7)


class ScopedGroupPickerTests(TempJobsBase):
    """Ctrl-G group picker respects the project/all scope: in project mode
    only groups containing at least one in-scope job appear; in all mode
    every group appears."""

    def setUp(self):
        super().setUp()
        # Give j1, j2, c1, c2 a cwd inside the project; j3-j5 outside it.
        self.d.project_dir = str(self.jobs_dir)
        for jid in ("j1", "j2", "c1", "c2"):
            sf = self.jobs_dir / jid / "state.json"
            data = json.loads(sf.read_text())
            data["cwd"] = str(self.jobs_dir / "sub")
            sf.write_text(json.dumps(data))
        for jid in ("j3", "j4", "j5"):
            sf = self.jobs_dir / jid / "state.json"
            data = json.loads(sf.read_text())
            data["cwd"] = "/elsewhere/other-project"
            sf.write_text(json.dumps(data))
        self.d.job_scope = dash.JOB_SCOPE_PROJECT
        self.d.reload()

    def make(self, name, ids):
        self.d.selected = set(ids)
        self.name = name
        self.d._action_new_group()
        self.d.selected = set()
        return [g for g in self.stored() if g["name"] == name][0]

    def pick_returns(self, value):
        seen = {}

        def fake(title, groups, allow_remove=False, names=(), allow_new=False,
                 remove_label=None):
            seen.update(
                title=title, groups=groups, allow_remove=allow_remove,
                names=list(names), allow_new=allow_new,
            )
            return value(groups) if callable(value) else value

        self.d._pick_group = fake
        return seen

    def test_project_scope_hides_out_of_scope_groups(self):
        self.make("InScope", ["j1"])
        self.make("OutScope", ["j3"])
        self.d.goto(dash.ROW_JOB, id="j2")
        seen = self.pick_returns(None)
        self.d._action_add_to_group()
        offered = [g["name"] for g in seen["groups"]]
        self.assertIn("InScope", offered)
        self.assertNotIn("OutScope", offered)

    def test_all_scope_shows_every_group(self):
        self.make("InScope", ["j1"])
        self.make("OutScope", ["j3"])
        self.d.job_scope = dash.JOB_SCOPE_ALL
        self.d.goto(dash.ROW_JOB, id="j2")
        seen = self.pick_returns(None)
        self.d._action_add_to_group()
        offered = [g["name"] for g in seen["groups"]]
        self.assertIn("InScope", offered)
        self.assertIn("OutScope", offered)

    def test_source_group_still_shown_when_out_of_scope(self):
        """The group the selected job is already in appears even when that
        group only contains out-of-scope jobs — it has to, because the
        remove path needs it."""
        mixed = self.make("Mixed", ["j1", "j3"])
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j1")
        seen = self.pick_returns(None)
        self.d._action_add_to_group()
        offered_ids = {g["id"] for g in seen["groups"]}
        self.assertIn(mixed["id"], offered_ids)
        self.assertTrue(seen["allow_remove"])

    def test_nest_group_project_scope_hides_out_of_scope(self):
        in_g = self.make("InScope", ["j1"])
        out_g = self.make("OutScope", ["j3"])
        self.d.goto(dash.ROW_JOBGROUP_HEADER, group_id=in_g["id"])
        seen = self.pick_returns(None)
        self.d._action_add_to_group()
        offered = [g["name"] for g in seen.get("groups", seen.get("ids", []))]
        self.assertNotIn("InScope", offered)
        self.assertNotIn("OutScope", offered)

    def test_nest_group_all_scope_shows_every_group(self):
        in_g = self.make("InScope", ["j1"])
        out_g = self.make("OutScope", ["j3"])
        self.d.job_scope = dash.JOB_SCOPE_ALL
        self.d.goto(dash.ROW_JOBGROUP_HEADER, group_id=in_g["id"])
        seen = self.pick_returns(None)
        self.d._action_add_to_group()
        offered = [g["name"] for g in seen.get("groups", seen.get("ids", []))]
        self.assertIn("OutScope", offered)


class ManageGroupTests(TempJobsBase):
    def make(self, name, ids):
        self.d.selected = set(ids)
        self.name = name
        self.d._action_new_group()
        self.d.selected = set()
        return [g for g in self.stored() if g["name"] == name][0]

    def on_header(self, g):
        self.d.goto(dash.ROW_JOBGROUP_HEADER, group_id=g["id"])

    def pins(self):
        f = self.jobs_dir / "pins.json"
        return set(json.loads(f.read_text())) if f.exists() else set()

    def currents(self):
        f = self.jobs_dir / "current.json"
        return set(json.loads(f.read_text())) if f.exists() else set()

    def failing_write(self):
        def boom(*a, **k):
            raise OSError("ro")

        orig = dash._helper.write_groups
        dash._helper.write_groups = boom
        self.addCleanup(setattr, dash._helper, "write_groups", orig)

    def header_index(self, g):
        ids = [r["id"] for r in self.d.rows]
        return ids.index(f"jobgroup:{g['id']}")

    def test_current_on_header_moves_group_out_of_current_tier(self):
        g = self.make("A", ["j1", "j3"])
        self.d.expanded_groups.add(g["id"])
        self.d._apply_state()
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j3")
        self.d._action_current()
        self.assertEqual(self.currents(), {"j3"})
        header = self.d.rows[self.header_index(g)]
        self.assertIs(header["current"], False)
        self.assertGreater(self.header_index(g), 0)
        self.on_header(g)
        self.d._action_current()
        self.assertIs(self.stored()[0]["current"], True)
        self.assertEqual(self.header_index(g), 0)
        self.assertIs(self.d.rows[0]["current"], True)
        self.on_header(g)
        self.d._action_current()
        self.assertNotIn("current", self.stored()[0])
        self.assertIs(self.d.rows[self.header_index(g)]["current"], False)
        self.assertGreater(self.header_index(g), 0)
        self.assertEqual(self.currents(), {"j3"})

    # rename
    def test_rename_happy_path(self):
        g = self.make("A", ["j1", "j2"])
        self.on_header(g)
        self.d._input_prompt = lambda *a, **k: "  Renamed  "
        self.d._action_rename()
        self.assertEqual(self.stored()[0]["name"], "Renamed")
        self.assertEqual(self.d.rows[self.d.cursor]["id"], f"jobgroup:{g['id']}")
        self.assertEqual(self.d.flash_msg, "Renamed group → Renamed")

    def test_rename_unchanged_clash_cancel(self):
        g = self.make("A", ["j1"])
        self.make("B", ["j2"])
        self.on_header(g)
        before = self.groups_file.read_text()
        self.d._input_prompt = lambda *a, **k: "A"
        self.d._action_rename()
        self.assertEqual(self.d.flash_msg, "Name unchanged")
        self.d._input_prompt = lambda *a, **k: "b"
        self.d._action_rename()
        self.assertIn("already exists", self.d.flash_msg)
        self.d.flash_msg = ""
        self.d._input_prompt = lambda *a, **k: None
        self.d._action_rename()
        self.assertEqual(self.d.flash_msg, "")
        self.assertEqual(self.groups_file.read_text(), before)

    def test_rename_write_failure(self):
        g = self.make("A", ["j1"])
        self.on_header(g)
        self.d._input_prompt = lambda *a, **k: "New"
        self.failing_write()
        self.d._action_rename()
        self.assertTrue(self.d.flash_msg.startswith("Could not write"))
        self.assertEqual(self.d.groups[0]["name"], "A")

    # dissolve
    def test_dissolve_yes(self):
        g = self.make("A", ["j1", "j3"])
        self.on_header(g)
        self.d._confirm = lambda *a, **k: True
        self.d._action_kill()
        self.assertEqual(self.stored(), [])
        self.assertNotIn(g["id"], dash._load_expanded_groups())
        self.assertTrue((self.jobs_dir / "j1" / "state.json").exists())
        self.assertEqual(
            [r["kind"] for r in self.d.rows if r["id"] in ("j1", "j3")],
            [dash.ROW_JOB, dash.ROW_JOB],
        )
        self.assertEqual(self.d.rows[self.d.cursor]["id"], g["jobs"][0])
        self.assertIn("Dissolved group 'A' (2 jobs)", self.d.flash_msg)

    def test_dissolve_no(self):
        g = self.make("A", ["j1"])
        self.on_header(g)
        before = self.groups_file.read_text()
        self.d._confirm = lambda *a, **k: False
        self.d._action_kill()
        self.assertEqual(self.groups_file.read_text(), before)

    def test_selected_header_deletes_members_and_prunes(self):
        g = self.make("A", ["j1", "j2"])
        self.d.selected = {f"jobgroup:{g['id']}"}
        self.d._confirm = lambda *a, **k: True
        calls = []

        def fake_run(cmd, **k):
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(dash.subprocess, "run", fake_run):
            self.d._action_kill()
        rm = [c[2] for c in calls if c[:2] == ["claude", "rm"]]
        self.assertEqual(sorted(rm), ["j1", "j2"])
        self.assertEqual(self.stored(), [])
        self.assertNotIn(g["id"], self.d.expanded_groups)

    def test_prune_partial_and_full(self):
        g = self.make("A", ["j1", "j2"])
        self.d._prune_groups(["j1"])
        self.assertEqual(self.stored()[0]["jobs"], ["j2"])
        self.d._prune_groups(["j2"])
        self.assertEqual(self.stored(), [])
        self.assertNotIn(g["id"], self.d.expanded_groups)
        self.assertNotIn(g["id"], dash._load_expanded_groups())

    def test_prune_write_failure_ignored(self):
        self.make("A", ["j1"])
        self.failing_write()
        self.d._prune_groups(["j1"])
        self.assertEqual(len(self.d.groups), 1)

    # tiers
    def test_pin_marks_group_not_members(self):
        g = self.make("A", ["j1", "j2", "j3"])
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j1")
        self.d._action_pin()
        self.assertEqual(self.pins(), {"j1"})
        self.on_header(g)
        self.d._action_pin()
        self.assertIs(self.stored()[0]["pinned"], True)
        self.assertEqual(self.pins(), {"j1"})
        self.assertIs(self.d.rows[self.d.cursor]["pinned"], True)
        self.assertIn("Pinned group 'A'", self.d.flash_msg)
        self.d.expanded_groups.add(g["id"])
        self.d._apply_state()
        member = next(r for r in self.d.rows if r["id"] == "j2")
        self.assertIs(member["pinned"], False)
        self.on_header(g)
        self.d._action_pin()
        self.assertNotIn("pinned", self.stored()[0])
        self.assertEqual(self.pins(), {"j1"})
        self.assertIn("Unpinned group 'A'", self.d.flash_msg)

    def test_current_marks_group_not_members(self):
        g = self.make("A", ["j1", "j2"])
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j1")
        self.d._action_current()
        self.assertEqual(self.currents(), {"j1"})
        self.on_header(g)
        self.d._action_current()
        self.assertIs(self.stored()[0].get("current"), True)
        self.assertEqual(self.currents(), {"j1"})
        self.assertIs(self.d.rows[self.d.cursor]["current"], True)
        self.assertIn("Marked group 'A' as current", self.d.flash_msg)
        self.d.expanded_groups.add(g["id"])
        self.d._apply_state()
        member = next(r for r in self.d.rows if r["id"] == "j2")
        self.assertIs(member["current"], False)
        self.on_header(g)
        self.d._action_current()
        self.assertNotIn("current", self.stored()[0])
        self.assertEqual(self.currents(), {"j1"})
        self.assertIn("Unmarked group 'A'", self.d.flash_msg)

    def test_active_toggle_clears_all_tier_flags(self):
        g = self.make("A", ["j1", "j2"])
        self.on_header(g)
        self.d._action_active()
        self.assertIs(self.stored()[0].get("active"), True)
        self.assertNotIn("current", self.stored()[0])
        self.assertNotIn("pinned", self.stored()[0])
        self.assertIs(self.d.rows[self.d.cursor]["active"], True)
        self.assertIn("Marked group 'A' as active", self.d.flash_msg)
        self.on_header(g)
        self.d._action_active()
        self.assertNotIn("active", self.stored()[0])
        self.assertNotIn("current", self.stored()[0])
        self.assertNotIn("pinned", self.stored()[0])
        self.assertIs(self.d.rows[self.d.cursor]["active"], False)
        self.assertIs(self.d.rows[self.d.cursor]["current"], False)
        self.assertIs(self.d.rows[self.d.cursor]["pinned"], False)
        self.assertIn("Unmarked group 'A'", self.d.flash_msg)

    def test_tier_promote_demote_group(self):
        g = self.make("A", ["j1", "j2"])
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j1")
        self.d._action_pin()
        self.on_header(g)
        self.d._action_tier(1)
        self.assertIs(self.stored()[0]["pinned"], True)
        self.assertNotIn("current", self.stored()[0])
        self.assertNotIn("active", self.stored()[0])
        self.assertIn("Promoted group 'A' to pinned", self.d.flash_msg)
        self.on_header(g)
        self.d._action_tier(1)
        self.assertIs(self.stored()[0]["current"], True)
        self.assertNotIn("pinned", self.stored()[0])
        self.assertNotIn("active", self.stored()[0])
        self.assertEqual(self.pins(), {"j1"})
        self.assertEqual(self.currents(), set())
        self.assertIn("Promoted group 'A' to current", self.d.flash_msg)
        self.on_header(g)
        self.d._action_tier(1)
        self.assertIs(self.stored()[0]["active"], True)
        self.assertNotIn("current", self.stored()[0])
        self.assertNotIn("pinned", self.stored()[0])
        self.assertIn("Promoted group 'A' to active", self.d.flash_msg)
        self.on_header(g)
        self.d._action_tier(1)
        self.assertIn("Already active", self.d.flash_msg)
        self.on_header(g)
        self.d._action_tier(-1)
        self.assertNotIn("active", self.stored()[0])
        self.assertIs(self.stored()[0]["current"], True)
        self.assertNotIn("pinned", self.stored()[0])
        self.assertIn("Demoted group 'A' to current", self.d.flash_msg)
        self.on_header(g)
        self.d._action_tier(-1)
        self.assertNotIn("current", self.stored()[0])
        self.assertIs(self.stored()[0]["pinned"], True)
        self.assertNotIn("active", self.stored()[0])
        self.assertEqual(self.pins(), {"j1"})
        self.assertIn("Demoted group 'A' to pinned", self.d.flash_msg)
        self.on_header(g)
        self.d._action_tier(-1)
        self.assertNotIn("pinned", self.stored()[0])
        self.assertEqual(self.pins(), {"j1"})
        self.assertIn("Demoted group 'A' to standard", self.d.flash_msg)
        self.on_header(g)
        self.d._action_tier(-1)
        self.assertIn("Already standard", self.d.flash_msg)

    def test_plain_rows_and_multiselect_unchanged(self):
        self.make("A", ["j1", "j2"])
        self.d.goto(dash.ROW_JOB, id="j4")
        self.d._action_pin()
        self.assertEqual(self.pins(), {"j4"})
        self.d.selected = {"j4", "j5"}
        self.d._action_pin()
        self.assertEqual(self.pins(), {"j5"})
        self.assertIsNone(self.d._group_under_cursor())


class LocalRefreshTests(TempJobsBase):
    make = ManageGroupTests.make
    on_header = ManageGroupTests.on_header
    pins = ManageGroupTests.pins

    def setUp(self):
        super().setUp()
        self.reload_calls = []
        self.d.reload = lambda *a, **k: self.reload_calls.append(1)

    def row(self, jid):
        return next(r for r in self.d.rows if r["id"] == jid)

    def read_json(self, name):
        return json.loads((self.jobs_dir / name).read_text())

    def test_pin_does_not_reload(self):
        self.d.goto(dash.ROW_JOB, id="j2")
        self.d._action_pin()
        self.assertEqual(self.reload_calls, [])
        self.assertEqual(self.read_json("pins.json"), ["j2"])
        self.assertIs(self.row("j2")["pinned"], True)
        self.assertEqual(self.d.rows[self.d.cursor]["id"], "j2")

    def test_current_does_not_reload(self):
        self.d.goto(dash.ROW_JOB, id="j2")
        self.d._action_current()
        self.assertEqual(self.reload_calls, [])
        self.assertEqual(self.read_json("current.json"), ["j2"])
        self.assertIs(self.row("j2")["current"], True)
        self.assertEqual(self.d.rows[self.d.cursor]["id"], "j2")

    def test_tier_does_not_reload(self):
        self.d.goto(dash.ROW_JOB, id="j2")
        self.d._action_tier(1)
        self.assertEqual(self.read_json("pins.json"), ["j2"])
        self.assertEqual(self.read_json("current.json"), [])
        self.d._action_tier(1)
        self.assertEqual(self.read_json("current.json"), ["j2"])
        self.assertEqual(self.reload_calls, [])

    def test_pin_chain_step_propagates_without_reload(self):
        self.d.goto(dash.ROW_CHAIN_HEADER, id="chain:Chain")
        self.d._action_pin()
        self.assertEqual(self.reload_calls, [])
        self.assertEqual(self.pins(), {"c1", "c2"})
        self.assertEqual(self.d.pin_set, {"c1", "c2"})

    def test_new_group_does_not_reload(self):
        self.d.selected = {"j1", "j3"}
        self.d._action_new_group()
        self.assertEqual(self.reload_calls, [])
        (g,) = self.stored()
        headers = [
            r for r in self.d.rows if r["kind"] == dash.ROW_JOBGROUP_HEADER
        ]
        self.assertEqual([h["group_id"] for h in headers], [g["id"]])
        self.assertEqual(self.d.rows[self.d.cursor]["id"], f"jobgroup:{g['id']}")

    def test_add_to_group_does_not_reload(self):
        self.make("A", ["j1"])
        self.reload_calls.clear()
        self.d._pick_group = lambda *a, **k: self.d.groups[0]
        self.d.goto(dash.ROW_JOB, id="j2")
        self.d._action_add_to_group()
        self.assertEqual(self.reload_calls, [])
        (g,) = self.stored()
        self.assertEqual(set(g["jobs"]), {"j1", "j2"})
        self.assertEqual(len(g["jobs"]), 2)

    def test_rename_and_dissolve_do_not_reload(self):
        g = self.make("A", ["j1", "j2"])
        self.on_header(g)
        header = self.d.rows[self.d.cursor]
        self.d._input_prompt = lambda *a, **k: "B"
        self.d._rename_group(header)
        self.assertEqual(self.reload_calls, [])
        self.assertEqual(self.stored()[0]["name"], "B")
        self.on_header(g)
        header = self.d.rows[self.d.cursor]
        self.assertEqual(header["name"], "B")
        self.d._confirm = lambda *a, **k: True
        self.d._dissolve_group(header)
        self.assertEqual(self.reload_calls, [])
        self.assertEqual(self.stored(), [])
        self.assertFalse(
            [r for r in self.d.rows if r["kind"] == dash.ROW_JOBGROUP_HEADER]
        )
        self.assertEqual(self.d.rows[self.d.cursor]["id"], header["member_ids"][0])

    def test_unpin_does_not_reload(self):
        self.d.goto(dash.ROW_JOB, id="j2")
        self.d._action_pin()
        self.d._confirm = lambda *a, **k: True
        self.d.goto(dash.ROW_JOB, id="j2")
        self.d._action_unpin()
        self.assertEqual(self.reload_calls, [])
        self.assertEqual(self.read_json("pins.json"), [])
        self.assertIs(self.row("j2")["pinned"], False)


class LaunchIntoGroupTests(TempJobsBase):
    def setUp(self):
        super().setUp()
        d = self.d
        d.goto(dash.ROW_JOB, id="j2")
        d._action_new_group()
        self.gid = self.stored()[0]["id"]
        d._edit_text = lambda *a, **k: "Follow-up task"

    def launch(self, action="_action_new_job"):
        d = self.d

        def fake_find(before, full_name, attempts=10):
            new = self.jobs_dir / "new1"
            new.mkdir(exist_ok=True)
            (new / "state.json").write_text(json.dumps({
                "name": full_name, "state": "working",
                "createdAt": "2026-01-02T00:00:00Z",
                "updatedAt": "2026-01-02T00:00:00Z",
            }))
            return "new1"

        done = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(dash.subprocess, "run", return_value=done), \
                mock.patch.object(d, "draw"), \
                mock.patch.object(d, "_find_new_job", side_effect=fake_find), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            getattr(d, action)()

    def assert_joined(self):
        d = self.d
        self.assertEqual(self.stored()[0]["jobs"], ["j2", "new1"])
        self.assertIn(self.gid, d.expanded_groups)
        self.assertEqual(d.rows[d.cursor]["id"], "new1")
        self.assertEqual(d.rows[d.cursor]["kind"], dash.ROW_JOBGROUP_MEMBER)
        self.assertIn("→ 'Release work'", d.flash_msg)

    def test_new_job_on_group_header_joins_group(self):
        self.d.goto(dash.ROW_JOBGROUP_HEADER, group_id=self.gid)
        self.launch()
        self.assert_joined()

    def test_new_job_on_group_member_joins_group(self):
        self.d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        self.launch()
        self.assert_joined()

    def test_new_job_on_plain_row_is_ungrouped(self):
        self.d.goto(dash.ROW_JOB, id="j1")
        self.launch()
        self.assertEqual(self.stored()[0]["jobs"], ["j2"])
        self.assertNotIn("→", self.d.flash_msg)

    def test_new_job_stays_in_table_by_default(self):
        d = self.d
        d._open_in_claude = mock.Mock()
        self.launch()
        d._open_in_claude.assert_not_called()

    def test_new_job_opens_when_open_new_jobs_on(self):
        d = self.d
        d._open_in_claude = mock.Mock()
        d.open_new_jobs = True
        self.launch()
        d._open_in_claude.assert_called_once()
        row = d._open_in_claude.call_args[0][0]
        self.assertEqual(row["id"], "new1")
        self.assertEqual(row["backend"], "claude")

    def test_group_id_at_cursor(self):
        d = self.d
        d.goto(dash.ROW_JOBGROUP_HEADER, group_id=self.gid)
        self.assertEqual(d._group_id_at_cursor(), self.gid)
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j2")
        self.assertEqual(d._group_id_at_cursor(), self.gid)
        d.goto(dash.ROW_JOB, id="j1")
        self.assertIsNone(d._group_id_at_cursor())
        d.rows = []
        self.assertIsNone(d._group_id_at_cursor())

    def devin_token(self, prompt):
        d = self.d
        d._edit_text = lambda *a, **k: prompt
        d._handoff_or_run = mock.Mock()
        d.open_new_jobs = True
        d.goto(dash.ROW_JOBGROUP_HEADER, group_id=self.gid)
        with mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"):
            d._action_new_devin()
        return d._handoff_or_run.call_args[0][1]

    def test_devin_launch_detached_when_open_new_jobs_off(self):
        d = self.d
        d._edit_text = lambda *a, **k: "[FOO] do things"
        d._handoff_or_run = mock.Mock()
        d.open_new_jobs = False
        d.goto(dash.ROW_JOBGROUP_HEADER, group_id=self.gid)
        done = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"), \
                mock.patch.object(dash.subprocess, "run", return_value=done) as run:
            d._action_new_devin()
        d._handoff_or_run.assert_not_called()
        # subprocess.run is patched for the whole process, and a live-map
        # thread left by an earlier test may run `ps` (a list) through it:
        # count only the launch, which is a shell string.
        launches = [c for c in run.call_args_list
                    if c[0] and isinstance(c[0][0], str)]
        self.assertEqual(len(launches), 1, run.call_args_list)
        self.assertIn("--detached", launches[0][0][0])
        (launch,) = d._pending_launches
        self.assertEqual(launch["gid"], self.gid)
        self.assertEqual(launch["cat"], "FOO")

    def launch_devin_detached(self):
        d = self.d
        d._edit_text = lambda *a, **k: "[FOO] do things"
        d._handoff_or_run = mock.Mock()
        d.open_new_jobs = False
        d.goto(dash.ROW_JOBGROUP_HEADER, group_id=self.gid)
        done = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"), \
                mock.patch.object(dash.subprocess, "run", return_value=done):
            d._action_new_devin()
        (launch,) = d._pending_launches
        return launch

    def test_devin_placeholder_shows_in_group_at_once(self):
        d = self.d
        launch = self.launch_devin_detached()
        ph_id = launch["job"]["_id"]
        row = d.rows[d.cursor]
        self.assertEqual(row["id"], ph_id)
        self.assertEqual(row["kind"], dash.ROW_JOBGROUP_MEMBER)
        header = next(
            r for r in reversed(d.rows[:d.cursor])
            if r["kind"] == dash.ROW_JOBGROUP_HEADER
        )
        self.assertEqual(header["group_id"], self.gid)
        self.assertIn(self.gid, d.expanded_groups)
        self.assertEqual(self.stored()[0]["jobs"], ["j2"])
        for g in self.stored():
            for jid in g["jobs"]:
                self.assertFalse(jid.startswith(dash.PENDING_PREFIX))

    def test_devin_placeholder_lands_in_group(self):
        d = self.d
        launch = self.launch_devin_detached()
        sessions = [{
            "id": "dv-new", "title": "T",
            "last_activity_at": str(int(dash.time.time()) + 1),
            # The dash lists only its own directory's sessions, and the Jobs
            # tab shows only this project's jobs by default.
            "working_directory": os.getcwd(),
        }]
        launch["next_poll"] = 0.0
        with mock.patch.object(dash, "list_devin_sessions", return_value=sessions), \
                mock.patch.object(
                    dash._helper, "devin_session_signals",
                    return_value=(set(), set()),
                ):
            d._poll_devin_launch()
        self.assertEqual(self.stored()[0]["jobs"], ["j2", "dv-new"])
        self.assertFalse(
            any(j["_id"].startswith(dash.PENDING_PREFIX) for j in d.jobs)
        )
        self.assertEqual(d.rows[d.cursor]["id"], "dv-new")
        self.assertEqual(d.rows[d.cursor]["kind"], dash.ROW_JOBGROUP_MEMBER)

    def test_devin_launch_token_carries_group(self):
        self.assertEqual(
            self.devin_token("[FOO] do things"), f"devin:latest:FOO@{self.gid}"
        )
        self.assertEqual(
            self.devin_token("do things"), f"devin:latest@{self.gid}"
        )

    def test_resolve_latest_devin_joins_group(self):
        d = self.d
        d.rows = d.rows + [{
            "id": "dv1", "backend": "devin",
            "updated": "2030-01-01T00:00:00Z", "kind": dash.ROW_JOB,
        }]
        with mock.patch.object(dash._helper, "save_sidecar") as save, \
                mock.patch.object(d, "_rebuild_rows") as rebuild:
            d._select_by_id(f"devin:latest:FOO@{self.gid}")
        self.assertIn("dv1", self.stored()[0]["jobs"])
        self.assertEqual(d.sidecar["dv1"]["category"], "FOO")
        save.assert_called_once()
        rebuild.assert_called_once()

    def test_add_job_to_group_unknown_gid_is_noop(self):
        before = self.groups_file.read_text()
        self.assertIsNone(self.d._add_job_to_group("nope", "j1"))
        self.assertEqual(self.groups_file.read_text(), before)

    def test_add_job_to_group_write_failure_flashes(self):
        d = self.d
        before = list(d.groups)
        with mock.patch.object(dash._helper, "write_groups", side_effect=OSError("boom")):
            self.assertIsNone(d._add_job_to_group(self.gid, "j1"))
        self.assertEqual(d.groups, before)
        self.assertTrue(d.flash_msg.startswith("Could not write"))


class GroupColumnTests(unittest.TestCase):
    ROW = {"id": "job-aaaa1111", "state": "done", "date_display": "26-07-30 14:32",
           "age": "<1d", "mem": "42M", "category": "PROJ", "pinned": False,
           "name": "Some job", "indent": 0, "group_name": "Grp"}

    def test_state_rows_carry_group_name(self):
        rows = rows_for(
            groups=[group("g1", "Grp", ["j2", "j4"])], group_mode="state"
        )
        names = {r["id"]: r["group_name"] for r in rows if r["id"].startswith("j")}
        self.assertEqual(
            names, {"j1": "", "j2": "Grp", "j3": "", "j4": "Grp", "j5": ""}
        )

    def test_first_group_wins(self):
        rows = rows_for(
            groups=[group("g1", "A", ["j2"]), group("g2", "B", ["j2", "j3"])],
            group_mode="state",
        )
        names = {r["id"]: r["group_name"] for r in rows if r["id"].startswith("j")}
        self.assertEqual(names["j2"], "A")
        self.assertEqual(names["j3"], "B")

    def test_segments(self):
        ids = [s[2] for s in dash.visible_segments(show_group=True)]
        self.assertEqual(ids[-3:], ["category", "group", None])
        self.assertNotIn("group", [s[2] for s in dash.visible_segments()])
        self.assertNotIn(
            "group", [s[2] for s in dash.visible_segments({"group"}, show_group=True)]
        )

    def test_sort_key_at_x(self):
        offs, pos = {}, 0
        for label, _k, _c in dash.visible_segments(show_group=True):
            offs[label.strip() or "margin"] = pos
            pos += len(label)
        self.assertEqual(dash.sort_key_at_x(offs["Group"] + 2, show_group=True), "group")
        self.assertEqual(dash.sort_key_at_x(offs["Name"] + 1, show_group=True), "name")

    def test_sort_by_group_orders_grouped_first_alpha_then_newest(self):
        def item(name, created, group_name, pinned=False):
            return {"name": name, "created": created, "group_name": group_name,
                    "pinned": pinned, "current": False, "active": False}

        a = item("A", 5, None)
        b = item("B", 4, "beta")
        c = item("C", 1, "Alpha")
        d = item("D", 2, "Alpha")
        out = dash._sort_enriched([a, b, c, d], "group")
        self.assertEqual([e["name"] for e in out], ["D", "C", "B", "A"])
        p = item("P", 0, None, pinned=True)
        out = dash._sort_enriched([a, b, c, d, p], "group")
        self.assertEqual(out[0]["name"], "P")

    def test_state_mode_rows_sorted_by_group(self):
        rows = rows_for(
            groups=[group("g1", "Zed", ["j1"]), group("g2", "Alpha", ["j3"])],
            group_mode="state", sort_key="group",
        )
        ids = [r["id"] for r in rows if r.get("kind") == "job"]
        done = [i for i in ids if i != "j2"]
        self.assertEqual(done, ["j3", "j1", "j5", "j4"])

    def test_next_sort_mode(self):
        self.assertEqual(dash.next_sort_mode("prs", False), "opened")
        self.assertEqual(dash.next_sort_mode("prs", True), "opened")
        self.assertEqual(dash.next_sort_mode("opened", True), "group")
        self.assertEqual(dash.next_sort_mode("opened", False), "manual")
        self.assertEqual(dash.next_sort_mode("group", True), "manual")
        self.assertEqual(dash.next_sort_mode("manual", True), "date")
        self.assertEqual(dash.next_sort_mode("group", False), "date")
        self.assertNotIn("group", dash.sort_modes_for(False))

    def test_row_parts(self):
        parts = dash.job_row_parts(self.ROW, 170)
        self.assertEqual(len(parts), 6)
        self.assertEqual(parts[4], "")
        parts = dash.job_row_parts(self.ROW, 170, show_group=True)
        self.assertEqual(
            dash.display_width(parts[4]), dash.GROUP_COL_CELLS + dash.COL_GAP
        )
        self.assertTrue(parts[4].startswith("Grp"))
        offs, pos = {}, 0
        for label, _k, _c in dash.visible_segments(show_group=True):
            offs[label.strip() or "margin"] = pos
            pos += len(label)
        full = "".join(parts)
        self.assertEqual(full.index("Grp"), offs["Group"])
        self.assertEqual(full.index("Some job"), offs["Name"])

    def test_row_parts_hidden_and_truncated(self):
        parts = dash.job_row_parts(self.ROW, 200, {"group"}, show_group=True)
        self.assertEqual(parts[4], "")
        long_row = dict(self.ROW, group_name="G" * 30)
        cell = dash.job_row_parts(long_row, 200, show_group=True)[4]
        self.assertEqual(cell.rstrip(), "G" * dash.GROUP_COL_CELLS)
        self.assertEqual(
            dash.display_width(cell), dash.GROUP_COL_CELLS + dash.COL_GAP
        )

    def test_format_row_plain(self):
        row = dict(self.ROW, kind=dash.ROW_JOB)
        self.assertIn("Grp", dash.format_row_plain(row, show_group=True))
        self.assertNotIn("Grp", dash.format_row_plain(row))

    def test_show_group_column(self):
        state = dash.GROUP_MODES.index("state")
        none = dash.GROUP_MODES.index("none")
        d = dash.Dashboard.__new__(dash.Dashboard)
        self.assertFalse(d._show_group_column())
        d.group_idx = state
        self.assertTrue(d._show_group_column())
        d.group_idx = none
        self.assertFalse(d._show_group_column())
        d.group_idx = state
        d.zombie_mode = True
        self.assertFalse(d._show_group_column())
        d.zombie_mode = False
        d.hidden_columns = {"group"}
        self.assertFalse(d._show_group_column())
        d.hidden_columns = set()
        self.assertTrue(d._show_group_column())
        d.group_idx = none
        d.zombie_mode = False
        d.group_clustering = False
        self.assertTrue(d._show_group_column())
        d.hidden_columns = {"group"}
        self.assertFalse(d._show_group_column())
        d.hidden_columns = set()
        d.group_clustering = True
        self.assertFalse(d._show_group_column())


DAY_A = ["2026-01-01T12:00:00Z", "2026-01-01T14:00:00Z", "2026-01-01T16:00:00Z"]
DAY_B = ["2026-01-03T12:00:00Z", "2026-01-03T14:00:00Z"]
DATE_JOBS = [
    job(f"d{i}", f"Job{i}", iso) for i, iso in enumerate(DAY_A + DAY_B)
]
DATE_A = helper.format_day(DAY_A[0])
DATE_B = helper.format_day(DAY_B[0])


def section_headers(rows):
    return [r for r in rows if r["kind"] == dash.ROW_GROUP_HEADER]


class EffectiveGroupModeTests(unittest.TestCase):
    def test_grouped_view_uses_the_chosen_mode(self):
        for mode in dash.GROUP_MODES:
            self.assertEqual(dash.effective_group_mode(mode, False), mode)

    def test_flat_view_keeps_section_modes_only(self):
        self.assertEqual(
            {m: dash.effective_group_mode(m, True) for m in dash.GROUP_MODES},
            {"none": "none", "chain": "none", "pr": "none",
             "category": "category", "date": "date", "state": "state"},
        )


class OpenedSortInStateSectionsTests(unittest.TestCase):
    """`sort: opened` with `group: state` in flat view: every state section
    lists its jobs newest-opened first. A job never opened counts from its
    creation time, and `stopped` jobs sit among the `done` ones."""

    STOPPED = job("j6", "Six", "2026-01-01T04:30:00Z", state="stopped")
    SIDECAR = {
        "j1": {"opened_at": "2026-01-01T09:00:00.000000Z"},
        "j3": {"opened_at": "2026-01-01T06:00:00.000000Z"},
    }

    def sections(self, pins=(), **kw):
        rows = dash.prepare_rows(
            JOBS + [self.STOPPED], self.SIDECAR, set(pins),
            sort_key="opened",
            group_mode=dash.effective_group_mode("state", True),
            cluster_groups=False, **kw
        )
        out, name = {}, None
        for r in rows:
            if r["kind"] == dash.ROW_GROUP_HEADER:
                name = r["group_id"]
                out[name] = []
            elif r["kind"] == dash.ROW_JOB:
                out[name].append(r["id"])
        return out

    def test_each_section_is_newest_opened_first(self):
        for prioritize in (True, False):
            self.assertEqual(
                self.sections(prioritize=prioritize),
                {"state:working": ["j2"],
                 "state:done": ["j1", "j3", "j5", "j6", "j4"]},
            )

    def test_pinned_job_leads_its_section_only_when_prioritized(self):
        self.assertEqual(
            self.sections(pins=["j4"], prioritize=True)["state:done"],
            ["j4", "j1", "j3", "j5", "j6"],
        )
        self.assertEqual(
            self.sections(pins=["j4"], prioritize=False)["state:done"],
            ["j1", "j3", "j5", "j6", "j4"],
        )


class DateGroupingTests(unittest.TestCase):
    def date_rows(self, **kw):
        return rows_for(DATE_JOBS, group_mode="date", **kw)

    def test_groups_by_day_not_minute(self):
        headers = section_headers(self.date_rows())
        self.assertEqual(
            sorted(h["name"] for h in headers),
            sorted([f"── {DATE_A} (3) ──", f"── {DATE_B} (2) ──"]),
        )

    def test_format_day(self):
        self.assertEqual(helper.format_day(""), "")
        iso = "2026-01-01T12:00:00Z"
        self.assertEqual(helper.format_day(iso), helper.format_date(iso)[:8])
        self.assertEqual(helper.format_day("garbage-value"), "garbage-va")

    def test_collapsed_day_hides_members_keeps_count(self):
        rows = self.date_rows(collapsed_sections={f"date:{DATE_A}"})
        header = next(r for r in rows if r["id"] == f"group:{DATE_A}")
        self.assertFalse(header["expanded"])
        self.assertTrue(header["collapsible"])
        self.assertEqual(header["group_id"], f"date:{DATE_A}")
        self.assertIn("(3)", header["name"])
        ids = [r["id"] for r in rows]
        self.assertEqual(ids.count(f"group:{DATE_B}"), 1)
        self.assertEqual(
            [i for i in ids if i.startswith("d")], ["d4", "d3"]
        )
        open_header = next(r for r in rows if r["id"] == f"group:{DATE_B}")
        self.assertTrue(open_header["expanded"])
        lead = " " * dash.column_x("sel")       # the done and icon columns
        self.assertTrue(
            dash.format_row_plain(header).startswith(lead + "▸ ──"), dash.format_row_plain(header)
        )
        self.assertTrue(dash.format_row_plain(open_header).startswith(lead + "▾ ──"))

    def test_state_headers_collapsible(self):
        jobs = DATE_JOBS + [job("w1", "Busy", DAY_B[0], state="working")]
        rows = rows_for(jobs, group_mode="state")
        headers = section_headers(rows)
        self.assertEqual(len(headers), 2)
        for h in headers:
            self.assertTrue(h["collapsible"])
            self.assertEqual(h["group_id"], f"state:{h['id'][len('group:'):]}")
        folded = rows_for(
            jobs, group_mode="state", collapsed_sections={"state:working"}
        )
        ids = [r["id"] for r in folded]
        self.assertNotIn("w1", ids)
        self.assertEqual(sum(i.startswith("d") for i in ids), 5)
        header = next(r for r in folded if r["id"] == "group:working")
        self.assertFalse(header["expanded"])
        self.assertIn("(1)", header["name"])
        done = next(r for r in folded if r["id"] == "group:done")
        self.assertTrue(done["expanded"])

    def test_state_mode_merges_stopped_into_done(self):
        jobs = DATE_JOBS[:2] + [
            job("s1", "Halted", DAY_B[0], state="stopped"),
            job("f1", "Broke", DAY_B[1], state="failed"),
        ]
        rows = rows_for(jobs, group_mode="state")
        names = [h["id"][len("group:"):] for h in section_headers(rows)]
        self.assertEqual(names, ["done", "failed"])
        done = next(r for r in rows if r["id"] == "group:done")
        self.assertIn("(3)", done["name"])
        ids = [r["id"] for r in rows]
        self.assertLess(ids.index("group:done"), ids.index("s1"))
        self.assertLess(ids.index("s1"), ids.index("group:failed"))
        stopped = next(r for r in rows if r["id"] == "s1")
        self.assertEqual(stopped["state"], "stopped")
        folded = rows_for(
            jobs, group_mode="state", collapsed_sections={"state:done"}
        )
        self.assertNotIn("s1", [r["id"] for r in folded])

    def test_category_headers_collapsible(self):
        sidecar = {"d0": {"category": "alpha"}, "d1": {"category": "alpha"}}
        def build(collapsed=()):
            return dash.prepare_rows(
                DATE_JOBS, sidecar, set(), sort_key="date",
                group_mode="category", groups=[], expanded_groups=set(),
                collapsed_sections=set(collapsed),
            )
        for h in section_headers(build()):
            self.assertTrue(h["collapsible"])
            self.assertEqual(h["group_id"], f"category:{h['id'][len('group:'):]}")
        folded = build({"category:alpha"})
        ids = [r["id"] for r in folded]
        self.assertNotIn("d0", ids)
        self.assertNotIn("d1", ids)
        self.assertIn("d2", ids)
        header = next(r for r in folded if r["id"] == "group:alpha")
        self.assertFalse(header["expanded"])
        self.assertIn("(2)", header["name"])

    def test_no_pr_header_not_collapsible(self):
        rows = rows_for(DATE_JOBS, group_mode="pr")
        header = next(r for r in rows if r["id"] == "group:No PR")
        self.assertFalse(header["collapsible"])
        self.assertNotIn("group_id", header)

    def test_date_header_still_folds_user_groups(self):
        groups = [group("g1", "Grp", ["d3", "d4"])]
        open_rows = self.date_rows(groups=groups)
        self.assertIn("jobgroup:g1", [r["id"] for r in open_rows])
        collapsed = self.date_rows(groups=groups, collapsed_sections={f"date:{DATE_B}"})
        self.assertNotIn("jobgroup:g1", [r["id"] for r in collapsed])
        self.assertIn("(2)", next(
            r for r in collapsed if r["id"] == f"group:{DATE_B}"
        )["name"])


class CollapsedSectionsPrefTests(unittest.TestCase):
    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def test_round_trip_keeps_other_prefs(self):
        dash._save_dash_prefs({
            "expanded_groups": ["g1"], "collapsed_pr_groups": ["u"],
        })
        dash._save_collapsed_sections({"date:26-01-01"})
        self.assertEqual(dash._load_collapsed_sections(), {"date:26-01-01"})
        saved = json.loads(self.prefs.read_text())
        self.assertEqual(saved["expanded_groups"], ["g1"])
        self.assertEqual(saved["collapsed_pr_groups"], ["u"])

    def test_bad_pref(self):
        self.assertEqual(dash._load_collapsed_sections(), set())
        self.assertEqual(
            dash._load_collapsed_sections({"collapsed_sections": "x"}), set()
        )
        self.assertEqual(
            dash._load_collapsed_sections({"collapsed_sections": ["a", 3]}),
            {"a"},
        )

    def test_legacy_days_migrate(self):
        self.prefs.write_text(json.dumps({
            "collapsed_date_groups": ["26-01-01"],
            "collapsed_sections": ["state:running"],
        }))
        loaded = dash._load_collapsed_sections()
        self.assertEqual(loaded, {"date:26-01-01", "state:running"})
        dash._save_collapsed_sections(loaded)
        saved = json.loads(self.prefs.read_text())
        self.assertEqual(
            saved["collapsed_sections"], ["date:26-01-01", "state:running"]
        )
        self.assertNotIn("collapsed_date_groups", saved)


class SectionDash(dash.Dashboard):
    def __init__(self, jobs=DATE_JOBS, group_mode="date", sidecar=None):
        self.scr = FakeScr()
        self.jobs = jobs
        self.groups = []
        self.sidecar = sidecar or {}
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
        self.expanded_groups = set()
        self.collapsed_pr_groups = dash._load_collapsed_pr_groups()
        self.collapsed_sections = dash._load_collapsed_sections()
        self.pr_links_by_job = {}
        self.pr_abbrevs = {}
        self.pr_link_sources = {}
        self.prs = {}
        self.selected = set()
        self.cursor = 0
        self.scroll = 0
        self.flash_msg = ""
        self.handoff_exit = False
        self.zombie_mode = False
        self.show_full_name = False
        self.expanded_names = set()
        self.tab = dash.TAB_JOBS
        self.total_jobs = len(jobs)
        self._rebuild_rows()

    def _clamp_scroll(self):
        pass

    def header_y(self, name):
        idx = next(i for i, r in enumerate(self.rows) if r["id"] == f"group:{name}")
        return dash.ROWS_Y + idx

    def job_ids(self):
        return [r["id"] for r in self.rows if r["kind"] in dash.JOB_ROW_KINDS]


class DashboardSectionGroupTests(unittest.TestCase):
    def setUp(self):
        self.prefs = Path(tempfile.mkdtemp()) / "prefs.json"
        self._orig = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig

    def stored(self):
        return json.loads(self.prefs.read_text()).get("collapsed_sections", [])

    def click(self, d, name):
        d._on_mouse(5, d.header_y(name), dash.curses.BUTTON1_CLICKED)

    def test_click_header_toggles_and_persists(self):
        d = SectionDash()
        self.assertEqual(len(d.job_ids()), 5)
        self.click(d, DATE_A)
        self.assertEqual(d.collapsed_sections, {f"date:{DATE_A}"})
        self.assertEqual(self.stored(), [f"date:{DATE_A}"])
        self.assertEqual(sorted(d.job_ids()), ["d3", "d4"])
        self.click(d, DATE_A)
        self.assertEqual(d.collapsed_sections, set())
        self.assertEqual(self.stored(), [])
        self.assertEqual(len(d.job_ids()), 5)

    def test_no_date_section_survives_persist(self):
        jobs = [job("u1", "Undated", ""), job("d1", "Dated", DAY_A[0])]
        d = SectionDash(jobs=jobs)
        self.click(d, dash.NO_DATE_SECTION)
        self.assertEqual(d.collapsed_sections, {f"date:{dash.NO_DATE_SECTION}"})
        d._persist_collapsed_sections()
        self.assertEqual(d.collapsed_sections, {f"date:{dash.NO_DATE_SECTION}"})
        self.assertEqual(self.stored(), [f"date:{dash.NO_DATE_SECTION}"])

    def test_click_state_header_toggles_and_persists(self):
        jobs = DATE_JOBS + [job("w1", "Busy", DAY_B[0], state="working")]
        d = SectionDash(jobs=jobs, group_mode="state")
        self.assertEqual(len(d.job_ids()), 6)
        self.click(d, "working")
        self.assertEqual(d.collapsed_sections, {"state:working"})
        self.assertEqual(self.stored(), ["state:working"])
        self.assertNotIn("w1", d.job_ids())
        self.assertEqual(len(d.job_ids()), 5)
        self.click(d, "working")
        self.assertEqual(d.collapsed_sections, set())
        self.assertEqual(self.stored(), [])
        self.assertEqual(len(d.job_ids()), 6)

    def flat_dash(self, group_mode):
        jobs = DATE_JOBS + [job("w1", "Busy", DAY_B[0], state="working")]
        d = SectionDash(jobs=jobs, group_mode=group_mode)
        d.flat_view = True
        d._rebuild_rows()
        return d

    def test_flat_view_keeps_state_section_titles(self):
        d = self.flat_dash("state")
        self.assertEqual(
            [h["id"] for h in section_headers(d.rows)],
            ["group:working", "group:done"],
        )
        self.assertEqual(d.rows[0]["id"], "group:working")
        self.assertEqual(d.rows[1]["id"], "w1")
        self.assertEqual(len(d.job_ids()), 6)

    def test_flat_view_state_title_folds_like_other_accordions(self):
        d = self.flat_dash("state")
        d.cursor = next(
            i for i, r in enumerate(d.rows) if r["id"] == "group:done"
        )
        d._handle_key(dash.curses.KEY_LEFT)
        self.assertEqual(d.collapsed_sections, {"state:done"})
        self.assertEqual(d.job_ids(), ["w1"])
        self.assertEqual(d.rows[d.cursor]["id"], "group:done")
        d._handle_key(dash.curses.KEY_RIGHT)
        self.assertEqual(d.collapsed_sections, set())
        self.assertEqual(len(d.job_ids()), 6)
        self.click(d, "working")
        self.assertEqual(d.collapsed_sections, {"state:working"})
        self.assertNotIn("w1", d.job_ids())

    def test_flat_view_keeps_category_and_date_section_titles(self):
        for mode in ("category", "date"):
            with self.subTest(mode=mode):
                self.assertTrue(section_headers(self.flat_dash(mode).rows))

    def test_flat_view_still_drops_nesting_groupings(self):
        for mode in ("none", "chain", "pr"):
            with self.subTest(mode=mode):
                d = self.flat_dash(mode)
                self.assertEqual(section_headers(d.rows), [])
                self.assertEqual(len(d.job_ids()), 6)

    def test_flat_view_sorted_ids_follow_the_section_grouping(self):
        d = self.flat_dash("state")
        with mock.patch.object(
            dash, "sorted_enriched_jobs", wraps=dash.sorted_enriched_jobs
        ) as spy:
            d._sorted_job_ids("date")
        self.assertEqual(spy.call_args.args[9], "state")

    def test_expand_all_toggles_sections(self):
        d = SectionDash()
        d._action_expand_all()
        self.assertEqual(
            d.collapsed_sections, {f"date:{DATE_A}", f"date:{DATE_B}"}
        )
        self.assertEqual(d.job_ids(), [])
        d._action_expand_all()
        self.assertEqual(d.collapsed_sections, set())
        self.assertEqual(len(d.job_ids()), 5)

    def test_click_header_leaves_cursor_selectable(self):
        d = SectionDash()
        d.cursor = next(i for i, r in enumerate(d.rows) if r.get("selectable", True))
        self.click(d, DATE_B)
        self.assertTrue(d.rows[d.cursor].get("selectable", True))

    def test_section_headers_selectable_and_cursor_lands_on_them(self):
        d = SectionDash()
        self.assertTrue(all(h["selectable"] for h in section_headers(d.rows)))
        d.cursor = 1
        d._move_cursor(-1)
        self.assertEqual(d.cursor, 0)
        self.assertEqual(d.rows[0]["kind"], dash.ROW_GROUP_HEADER)

    def test_enter_toggles_section_and_keeps_cursor_on_header(self):
        d = SectionDash()
        d.cursor = d.header_y(DATE_A) - dash.ROWS_Y
        d._enter_job()
        self.assertEqual(d.collapsed_sections, {f"date:{DATE_A}"})
        self.assertEqual(self.stored(), [f"date:{DATE_A}"])
        self.assertEqual(d.rows[d.cursor]["id"], f"group:{DATE_A}")
        self.assertEqual(sorted(d.job_ids()), ["d3", "d4"])
        d._toggle_expand()
        self.assertEqual(d.collapsed_sections, set())
        self.assertEqual(len(d.job_ids()), 5)
        d._peek_job()
        self.assertEqual(d.collapsed_sections, {f"date:{DATE_A}"})

    def test_left_collapses_section_from_header_and_from_member(self):
        d = SectionDash()
        d.cursor = d.header_y(DATE_A) - dash.ROWS_Y
        d._collapse_chain_at_cursor()
        self.assertEqual(d.collapsed_sections, {f"date:{DATE_A}"})
        self.assertEqual(d.rows[d.cursor]["id"], f"group:{DATE_A}")
        cursor = d.cursor
        d._collapse_chain_at_cursor()
        self.assertEqual(d.collapsed_sections, {f"date:{DATE_A}"})
        self.assertEqual(d.cursor, cursor)

        self.prefs.unlink()
        d = SectionDash()
        d.cursor = d.header_y(DATE_B) - dash.ROWS_Y + 1
        self.assertEqual(d.rows[d.cursor]["kind"], dash.ROW_JOB)
        d._collapse_chain_at_cursor()
        self.assertEqual(d.collapsed_sections, {f"date:{DATE_B}"})
        self.assertEqual(d.rows[d.cursor]["id"], f"group:{DATE_B}")

    def test_click_header_moves_cursor_to_it(self):
        d = SectionDash()
        self.click(d, DATE_B)
        self.assertEqual(d.rows[d.cursor]["id"], f"group:{DATE_B}")
        self.assertEqual(d.collapsed_sections, {f"date:{DATE_B}"})

    def test_space_and_actions_ignore_section_header(self):
        d = SectionDash()
        d.cursor = d.header_y(DATE_A) - dash.ROWS_Y
        d._toggle_select()
        self.assertEqual(d.selected, set())
        self.assertEqual(d.cursor, d.header_y(DATE_A) - dash.ROWS_Y)
        self.assertEqual(d._get_action_ids(), [])

    def test_cursor_header_draws_reversed(self):
        d = SectionDash()
        header = d.rows[0]
        drawn = []
        d._safe_addstr = lambda y, x, text, attr=0: drawn.append((text, attr))
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            d._draw_row(0, 100, header, True, False)
            d._draw_row(0, 100, header, False, False)
        self.assertEqual(len(drawn), 2)
        self.assertTrue(drawn[0][1] & dash.curses.A_REVERSE)
        self.assertFalse(drawn[1][1] & dash.curses.A_REVERSE)

    def test_stale_sections_pruned_on_persist(self):
        d = SectionDash(sidecar={"d0": {"category": "alpha"}})
        d.collapsed_sections = frozenset({
            f"date:{DATE_A}", "date:20-01-01", "state:running",
            "category:alpha", "category:nope",
        })
        d._persist_collapsed_sections()
        self.assertEqual(
            self.stored(),
            ["category:alpha", f"date:{DATE_A}", "state:running"],
        )


def child(gid, name, jobs, parent):
    return {**group(gid, name, jobs), "parent": parent}


class NestedFoldTests(unittest.TestCase):
    JOBS_FLAT = [J1, {**J2, "state": "done"}, J3, J4, J5]
    A = group("a", "A", ["j4"])
    B = child("b", "B", ["j2", "j1"], "a")

    def rows(self, groups=None, expanded=("a", "b"), **kw):
        kw.setdefault("jobs", self.JOBS_FLAT)
        return rows_for(
            groups=[self.A, self.B] if groups is None else groups,
            expanded=expanded, **kw
        )

    def test_expanded_nesting(self):
        rows = self.rows()
        self.assertEqual(
            [r["id"] for r in rows],
            ["j5", "jobgroup:a", "j4", "jobgroup:b", "j2", "j1", "j3"],
        )
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(
            [by_id[i]["indent"] for i in ("jobgroup:a", "j4", "jobgroup:b", "j2", "j1")],
            [0, 1, 1, 2, 2],
        )
        a, b = by_id["jobgroup:a"], by_id["jobgroup:b"]
        self.assertEqual(a["member_count"], 3)
        self.assertEqual(a["member_ids"], ["j4", "j2", "j1"])
        self.assertEqual(a["child_ids"], ["b"])
        self.assertEqual(a["parent_id"], "")
        self.assertEqual(b["member_count"], 2)
        self.assertEqual(b["parent_id"], "a")
        for jid in ("j4", "j2", "j1"):
            self.assertEqual(by_id[jid]["kind"], dash.ROW_JOBGROUP_MEMBER)
        json.dumps(rows)

    def test_current_child_hoists_within_parent(self):
        rows = self.rows(groups=[self.A, {**self.B, "current": True}])
        self.assertEqual(
            [r["id"] for r in rows],
            ["j5", "jobgroup:a", "jobgroup:b", "j2", "j1", "j4", "j3"],
        )
        by_id = {r["id"]: r for r in rows}
        self.assertIs(by_id["jobgroup:b"]["current"], True)
        self.assertIs(by_id["jobgroup:a"]["current"], False)
        self.assertIs(by_id["jobgroup:a"]["pinned"], False)
        for jid in ("j2", "j1", "j4"):
            self.assertIs(by_id[jid]["current"], False)

    def test_pinned_child_sorts_below_current_member(self):
        rows = self.rows(
            groups=[group("a", "A", ["j4", "j3"]), {**self.B, "pinned": True}],
            current_set={"j3"}, pins=("j3",),
        )
        self.assertEqual(
            [r["id"] for r in rows],
            ["j5", "jobgroup:a", "j3", "jobgroup:b", "j2", "j1", "j4"],
        )

    def test_child_flag_does_not_hoist_parent(self):
        groups = [group("a", "A", ["j1"]),
                  {**child("b", "B", ["j2"], "a"), "current": True}]
        rows = self.rows(groups=groups)
        self.assertEqual(rows[0]["id"], "j5")
        self.assertIs({r["id"]: r for r in rows}["jobgroup:a"]["current"], False)

    def test_manual_sort_ignores_subgroup_tier(self):
        rows = self.rows(
            groups=[self.A, {**self.B, "current": True}],
            sort_key="manual", manual_order=["j5", "j4", "j3", "j2", "j1"],
        )
        ids = [r["id"] for r in rows]
        self.assertLess(ids.index("j4"), ids.index("jobgroup:b"))

    def test_child_collapsed(self):
        rows = self.rows(expanded=("a",))
        self.assertEqual(
            [r["id"] for r in rows],
            ["j5", "jobgroup:a", "j4", "jobgroup:b", "j3"],
        )
        header = next(r for r in rows if r["id"] == "jobgroup:b")
        self.assertTrue(dash._jobgroup_header_text(header).endswith("— 2 hidden"))

    def test_parent_collapsed(self):
        rows = self.rows(expanded=())
        self.assertEqual([r["id"] for r in rows], ["j5", "jobgroup:a", "j3"])
        self.assertTrue(dash._jobgroup_header_text(rows[1]).endswith("— 3 hidden"))

    def test_jobless_parent_header_at_child_slot(self):
        rows = self.rows(
            groups=[group("a", "A", []), child("b", "B", ["j2"], "a")]
        )
        self.assertEqual(
            [r["id"] for r in rows],
            ["j5", "j4", "j3", "jobgroup:a", "jobgroup:b", "j2", "j1"],
        )
        self.assertEqual(rows[3]["member_count"], 1)

    def test_child_with_missing_parent_is_top_level(self):
        rows = self.rows(groups=[child("b", "B", ["j2"], "zz")], expanded=("b",))
        header = next(r for r in rows if r["id"] == "jobgroup:b")
        self.assertEqual(header["indent"], 0)
        self.assertEqual(
            next(r for r in rows if r["id"] == "j2")["indent"], 1
        )

    def test_chain_inside_child(self):
        jobs = NestedFoldTests_CHAIN_JOBS
        rows = self.rows(
            jobs=jobs,
            groups=[group("a", "A", ["j3"]), child("b", "B", ["c1", "c2"], "a")],
            expanded_chains={"Chain"},
        )
        self.assertEqual(
            [r["id"] for r in rows],
            ["jobgroup:a", "jobgroup:b", "chain:Chain", "c1", "c2",
             "end:chain:Chain", "j3"],
        )
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(by_id["chain:Chain"]["indent"], 2)
        self.assertEqual(by_id["c1"]["indent"], 3)
        self.assertEqual(by_id["c2"]["indent"], 3)
        self.assertEqual(by_id["j3"]["indent"], 1)

    def test_current_parent_tier_covers_child_jobs(self):
        rows = self.rows(groups=[{**self.A, "current": True}, self.B])
        ids = [r["id"] for r in rows]
        self.assertEqual(ids[0], "jobgroup:a")
        self.assertEqual(ids[-2:], ["j5", "j3"])
        self.assertTrue(rows[0]["current"])
        for r in rows:
            if r["id"] in ("j4", "j2", "j1"):
                self.assertFalse(r.get("current"))

    def test_category_section_count_covers_descendants(self):
        rows = self.rows(group_mode="category")
        self.assertEqual(rows[0]["kind"], dash.ROW_GROUP_HEADER)
        self.assertIn("(5)", rows[0]["name"])
        self.assertEqual(
            [r["id"] for r in rows if r["kind"] == dash.ROW_JOBGROUP_HEADER],
            ["jobgroup:a", "jobgroup:b"],
        )

    def test_plain_render_indents_child_header(self):
        rows = self.rows()
        a = next(r for r in rows if r["id"] == "jobgroup:a")
        b = next(r for r in rows if r["id"] == "jobgroup:b")
        fa, fb = dash.format_row_plain(a), dash.format_row_plain(b)
        self.assertEqual(
            dash.display_width(fb[:fb.index("▾")])
            - dash.display_width(fa[:fa.index("▾")]),
            4,
        )

    def test_render_subprocess_indents_child_header(self):
        jobs_dir = Path(tempfile.mkdtemp())
        for jid, name, created in (
            ("aaaaaaaa", "Parent job", "2026-01-01T01:00:00Z"),
            ("bbbbbbbb", "Child job", "2026-01-01T02:00:00Z"),
            ("cccccccc", "Loose job", "2026-01-01T03:00:00Z"),
        ):
            (jobs_dir / jid).mkdir()
            (jobs_dir / jid / "state.json").write_text(json.dumps({
                "name": name, "state": "done",
                "createdAt": created, "updatedAt": created,
            }))
        (jobs_dir / "groups.json").write_text(json.dumps([
            group("g1", "Parent grp", ["aaaaaaaa"]),
            child("g2", "Child grp", ["bbbbbbbb"], "g1"),
        ]))
        env = {
            **os.environ,
            "SB_AGENTS_JOBS_DIR": str(jobs_dir),
            "SB_AGENTS_SIDECAR": str(jobs_dir / "sidecar.json"),
            "SB_AGENTS_DASH_PREFS": str(jobs_dir / "prefs.json"),
        }
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"),
             "--render", "--color", "never", "--group", "none",
             "--expand-groups"],
            env=env, capture_output=True, text=True, check=True,
        ).stdout.splitlines()
        parent = next(l for l in out if "Parent grp" in l)
        kid = next(l for l in out if "Child grp" in l)
        self.assertEqual(
            dash.display_width(kid[:kid.index("▾")])
            - dash.display_width(parent[:parent.index("▾")]),
            4,
        )
        self.assertIn("(2 jobs", parent)

    def test_pr_pseudo_groups_unaffected(self):
        header = dash._jobgroup_header_row(
            group("pr1", "PR", ["j1"]), [], set()
        )
        self.assertEqual(header["indent"], 0)
        self.assertEqual(header["child_ids"], [])
        self.assertEqual(dash._jobgroup_rows(header), [header])


NestedFoldTests_CHAIN_JOBS = FoldTests.CHAIN_JOBS


class NestGroupTests(TempJobsBase):
    def put(self, groups, expanded=("a", "b")):
        helper.write_groups(self.jobs_dir, groups)
        self.d.reload()
        self.d.expanded_groups = set(expanded)
        self.d._apply_state()

    def pick(self, value):
        seen = {}

        def fake(title, groups, allow_remove=False, names=(),
                 allow_new=False, remove_label=None):
            seen.update(
                title=title, ids=[g["id"] for g in groups],
                allow_remove=allow_remove, names=list(names),
                allow_new=allow_new, remove_label=remove_label,
            )
            return value

        self.d._pick_group = fake
        return seen

    def header(self, gid):
        self.d.goto(dash.ROW_JOBGROUP_HEADER, group_id=gid)
        return self.d.rows[self.d.cursor]

    def stored_by_id(self):
        return {g["id"]: g for g in self.stored()}

    def two(self):
        self.put([group("a", "A", ["j1"]), group("b", "B", ["j3"])], expanded=())

    def nested(self):
        self.put([group("a", "A", ["j1"]), child("b", "B", ["j3"], "a")])

    def test_ctrl_g_nests_under_pick(self):
        d = self.d
        self.two()
        self.header("b")
        seen = self.pick(d.groups[0])
        d._action_add_to_group()
        self.assertEqual(self.stored_by_id()["b"]["parent"], "a")
        self.assertIn("a", d.expanded_groups)
        self.assertEqual(d.rows[d.cursor]["id"], "jobgroup:b")
        self.assertEqual(d.flash_msg, "Nested 'B' under 'A'")
        self.assertEqual(seen["ids"], ["a"])
        self.assertFalse(seen["allow_remove"])
        self.assertTrue(seen["allow_new"])

    def test_remove_un_nests(self):
        d = self.d
        self.nested()
        self.header("b")
        seen = self.pick("remove")
        d._action_add_to_group()
        self.assertNotIn("parent", self.stored_by_id()["b"])
        self.assertTrue(seen["allow_remove"])
        self.assertIn("Un-nest", seen["remove_label"])
        self.assertEqual(d.flash_msg, "Un-nested 'B'")
        self.assertEqual(
            next(r for r in d.rows if r["id"] == "jobgroup:b")["indent"], 0
        )

    def test_new_creates_jobless_parent(self):
        d = self.d
        self.two()
        self.header("b")
        self.pick(("new", "Epic"))
        self.name = "Epic"
        d._action_add_to_group()
        stored = self.stored_by_id()
        (epic,) = [g for g in stored.values() if g["name"] == "Epic"]
        self.assertEqual(epic["jobs"], [])
        self.assertEqual(stored["b"]["parent"], epic["id"])
        self.assertIn(epic["id"], d.expanded_groups)
        self.assertEqual(d.rows[d.cursor]["id"], f"jobgroup:{epic['id']}")
        self.assertIn("Created group 'Epic' around 'B'", d.flash_msg)

    def test_group_with_children_refuses(self):
        d = self.d
        self.nested()
        self.header("a")

        def boom(*a, **k):
            raise AssertionError("picker must not open")

        d._pick_group = boom
        d._action_add_to_group()
        self.assertIn("nest one level deep", d.flash_msg)
        d.flash_msg = ""
        d._action_new_group()
        self.assertIn("nest one level deep", d.flash_msg)
        self.assertNotIn("parent", self.stored_by_id()["a"])

    def test_candidates_exclude_self_and_nested(self):
        d = self.d
        self.put([
            group("a", "A", ["j1"]), child("b", "B", ["j3"], "a"),
            group("c", "C", ["j4"]),
        ])
        self.header("c")
        seen = self.pick(None)
        d._action_add_to_group()
        self.assertEqual(seen["ids"], ["a"])
        self.assertFalse(seen["allow_remove"])
        self.header("b")
        d._action_add_to_group()
        self.assertEqual(sorted(seen["ids"]), ["a", "c"])
        self.assertTrue(seen["allow_remove"])

    def test_g_on_header_wraps_in_parent(self):
        d = self.d
        self.two()
        self.header("b")
        self.name = "Epic"
        d._action_new_group()
        stored = self.stored_by_id()
        (epic,) = [g for g in stored.values() if g["name"] == "Epic"]
        self.assertEqual(stored["b"]["parent"], epic["id"])
        self.assertEqual(epic["jobs"], [])
        self.assertTrue({epic["id"], "b"} <= d.expanded_groups)

    def test_group_id_at_cursor_in_nested_block(self):
        d = self.d
        self.nested()
        self.assertEqual(
            [r["id"] for r in d.rows if r["id"] in ("jobgroup:a", "jobgroup:b", "j3", "j1")],
            ["jobgroup:a", "jobgroup:b", "j3", "j1"],
        )
        for kind, match, want in (
            (dash.ROW_JOBGROUP_MEMBER, {"id": "j3"}, "b"),
            (dash.ROW_JOBGROUP_MEMBER, {"id": "j1"}, "a"),
            (dash.ROW_JOBGROUP_HEADER, {"group_id": "b"}, "b"),
            (dash.ROW_JOBGROUP_HEADER, {"group_id": "a"}, "a"),
        ):
            d.goto(kind, **match)
            self.assertEqual(d._group_id_at_cursor(), want)

    def test_left_collapses_child_then_parent(self):
        d = self.d
        self.nested()
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j3")
        d._collapse_chain_at_cursor()
        self.assertEqual(d.expanded_groups, {"a"})
        self.assertEqual(d.rows[d.cursor]["id"], "jobgroup:b")
        d._collapse_chain_at_cursor()
        self.assertEqual(d.expanded_groups, set())
        self.assertEqual(d.rows[d.cursor]["id"], "jobgroup:a")

    def test_expand_child_expands_parent(self):
        d = self.d
        self.nested()
        d.expanded_groups = set()
        d._expand_group("b")
        self.assertEqual(d.expanded_groups, {"a", "b"})

    def test_dissolve_parent_lifts_child(self):
        d = self.d
        self.nested()
        asked = []
        d._confirm = lambda title, items: asked.append(title) or True
        d._dissolve_group(self.header("a"))
        self.assertIn("1 subgroup", asked[0])
        stored = self.stored_by_id()
        self.assertEqual(list(stored), ["b"])
        self.assertNotIn("parent", stored["b"])

    def test_jobless_parent_offered_for_jobs(self):
        d = self.d
        self.put([group("a", "A", []), child("b", "B", ["j3"], "a")])
        d.goto(dash.ROW_JOB, id="j5")
        seen = self.pick(None)
        d._action_add_to_group()
        self.assertIn("a", seen["ids"])

    def test_moving_last_job_drops_child_and_jobless_parent(self):
        d = self.d
        self.put([group("a", "A", []), child("b", "B", ["j3"], "a")])
        d.goto(dash.ROW_JOBGROUP_MEMBER, id="j3")
        self.name = "Fresh"
        d._action_new_group()
        self.assertEqual([g["name"] for g in self.stored()], ["Fresh"])
        self.assertFalse({"a", "b"} & d.expanded_groups)

    def test_g_on_nested_header_prunes_old_jobless_parent(self):
        d = self.d
        self.put([group("a", "A", []), child("b", "B", ["j2"], "a")])
        self.header("b")
        self.name = "Epic"
        d._action_new_group()
        stored = self.stored_by_id()
        (epic,) = [g for g in stored.values() if g["name"] == "Epic"]
        self.assertEqual(set(stored), {epic["id"], "b"})
        self.assertEqual(epic["jobs"], [])
        self.assertEqual(stored["b"]["parent"], epic["id"])
        self.assertNotIn("a", d.expanded_groups)

    def test_renest_prunes_old_jobless_parent(self):
        d = self.d
        self.put([
            group("a", "A", []), child("b", "B", ["j2"], "a"),
            group("c", "C", ["j3"]),
        ])
        self.header("b")
        self.pick(d.groups[2])
        d._action_add_to_group()
        stored = self.stored_by_id()
        self.assertEqual(set(stored), {"b", "c"})
        self.assertEqual(stored["b"]["parent"], "c")
        self.assertNotIn("a", d.expanded_groups)

    def test_pin_nested_header(self):
        d = self.d
        self.nested()
        self.header("b")
        d._action_pin()
        stored = self.stored_by_id()
        self.assertIs(stored["b"]["pinned"], True)
        self.assertNotIn("pinned", stored["a"])
        self.assertEqual(d.flash_msg, "Pinned group 'B'")
        row = d.rows[d.cursor]
        self.assertEqual(row["id"], "jobgroup:b")
        self.assertIs(row["pinned"], True)
        self.assertFalse((self.jobs_dir / "pins.json").exists())
        d._action_pin()
        self.assertNotIn("pinned", self.stored_by_id()["b"])
        self.assertEqual(d.flash_msg, "Unpinned group 'B'")

    def test_current_nested_header(self):
        d = self.d
        self.nested()
        self.header("b")
        d._action_current()
        stored = self.stored_by_id()
        self.assertIs(stored["b"]["current"], True)
        self.assertNotIn("current", stored["a"])
        self.assertEqual(d.flash_msg, "Marked group 'B' as current")
        row = d.rows[d.cursor]
        self.assertEqual(row["id"], "jobgroup:b")
        self.assertIs(row["current"], True)
        self.assertFalse((self.jobs_dir / "current.json").exists())

    def test_tier_nested_header(self):
        d = self.d
        self.nested()
        self.header("b")
        d._action_tier(1)
        stored = self.stored_by_id()
        self.assertIs(stored["b"]["pinned"], True)
        self.assertNotIn("current", stored["b"])
        self.assertNotIn("active", stored["b"])
        self.assertIn("Promoted group 'B' to pinned", d.flash_msg)
        self.header("b")
        d._action_tier(1)
        stored = self.stored_by_id()
        self.assertIs(stored["b"]["current"], True)
        self.assertNotIn("pinned", stored["b"])
        self.assertNotIn("active", stored["b"])
        self.assertIn("to current", d.flash_msg)
        self.header("b")
        d._action_tier(-1)
        stored = self.stored_by_id()
        self.assertNotIn("current", stored["b"])
        self.assertIs(stored["b"]["pinned"], True)
        self.assertIn("Demoted group 'B' to pinned", d.flash_msg)
        self.assertNotIn("pinned", stored["a"])
        self.assertNotIn("current", stored["a"])

    def test_nested_header_hoists_in_live_dash(self):
        d = self.d
        self.put([group("a", "A", ["j1", "j4"]), child("b", "B", ["j3"], "a")])
        ids = [r["id"] for r in d.rows]
        above = next(i for i in ids[:ids.index("jobgroup:a")]
                     if not i.startswith("jobgroup:"))
        self.header("b")
        d._action_current()
        ids = [r["id"] for r in d.rows]
        self.assertLess(ids.index("jobgroup:b"), ids.index("j1"))
        self.assertLess(ids.index("jobgroup:b"), ids.index("j4"))
        self.assertLess(ids.index(above), ids.index("jobgroup:a"))

    def test_scope_ids_cover_descendants(self):
        d = self.d
        self.nested()
        self.header("a")
        self.assertCountEqual(d._action_scope_ids(), ["j3", "j1"])


class ModelEffortColumnTests(unittest.TestCase):
    def test_short_model(self):
        self.assertEqual(dash.short_model("claude-sonnet-5-5"), "sonnet 5.5")
        self.assertEqual(dash.short_model("claude-opus-4-6[1m]"), "opus 4.6")
        self.assertEqual(dash.short_model("opus"), "opus")
        self.assertEqual(dash.short_model(""), "")

    def test_job_model_effort_reads_respawn_flags(self):
        job = {"respawnFlags": ["--name", "x", "--effort", "high", "--model", "sonnet"]}
        self.assertEqual(dash.job_model_effort(job), ("sonnet", "high"))
        self.assertEqual(dash.job_model_effort({"respawnFlags": ["--model", "fable"]}),
                         ("fable", ""))
        self.assertEqual(dash.job_model_effort({}), ("", ""))

    def test_cells_sit_under_their_headers_and_can_hide(self):
        row = dict(GroupColumnTests.ROW, model="sonnet 5.5", effort="high")
        offs, pos = {}, 0
        for label, _k, _c in dash.visible_segments():
            offs[label.strip() or "margin"] = pos
            pos += len(label)
        full = "".join(dash.job_row_parts(row, 170))
        self.assertEqual(full.index("sonnet 5.5"), offs["Model"])
        self.assertEqual(full.index("high"), offs["Effort"])
        hidden = "".join(dash.job_row_parts(row, 170, {"model", "effort"}))
        self.assertNotIn("sonnet 5.5", hidden)


if __name__ == "__main__":
    unittest.main()
