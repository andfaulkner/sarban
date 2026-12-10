#!/usr/bin/env python3
"""Unit tests for chains nested under the job that launched them in
scripts/sb-agents-dash.py (plan: docs/todos/todo-agents-nested-chains.md,
step 2).

A chain step whose sidecar entry has `launchedBy: <job id>` makes its chain
show right after that job's row, one level deeper, in the `none` and `chain`
groupings. Everything here builds jobs and a sidecar in memory and calls
`dash.prepare_rows`, except the step 3 cases at the end (DashboardBase and
after), which build a `Dashboard` over temp job dirs, and the run of the real
`--render` CLI.

Run directly:  python3 tests/sb-agents/test_dash_nested_chains.py
"""

import curses
import os

os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")
import importlib.util
import json
import subprocess
import sys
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
helper = dash._helper

_tmp = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
    "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp.name) / "prompt-history.json"),
})


def setUpModule():
    _env_patch.start()


def tearDownModule():
    _env_patch.stop()
    _tmp.cleanup()


def job(jid, name, created, state="done", **extra):
    return {
        "_id": jid, "name": name, "state": state,
        "createdAt": created, "updatedAt": created, **extra,
    }


def t(hour):
    return f"2026-01-01T{hour:02d}:00:00Z"


# Newest first by date: O, S2, S1, P. Without links the chain sits above P.
P = job("p1", "Launch Feat", t(1), intent="/feature-chain build it")
S1 = job("s1", "Feat [1/2] alpha", t(2), intent="step one prompt")
S2 = job("s2", "Feat [2/2] beta", t(3), intent="step two prompt")
O = job("o1", "Other job", t(5))
JOBS = [P, S1, S2, O]
LINKS = {"s1": "p1", "s2": "p1"}
CHAIN = "chain:Feat"
PR1 = "https://github.com/acme/web/pull/1"
PR2 = "https://github.com/acme/web/pull/2"
OTHER_MODES = ("pr", "category", "date", "state")


def sidecar_for(links):
    return {jid: {helper.LAUNCHED_BY_KEY: pid} for jid, pid in (links or {}).items()}


def rows_for(jobs=JOBS, links=None, groups=None, expanded_chains=(),
             expanded_groups=(), pins=(), **kw):
    kw.setdefault("sort_key", "date")
    kw.setdefault("group_mode", "none")
    return dash.prepare_rows(
        jobs, sidecar_for(links), set(pins),
        groups=list(groups or []), expanded_groups=set(expanded_groups),
        expanded_chains=set(expanded_chains), **kw
    )


# Rows that only draw a line: tier dividers and the end of a block.
LINE_ROWS = (dash.ROW_SEPARATOR, dash.ROW_BLOCK_END)


def ids(rows):
    return [r["id"] for r in rows if r["kind"] not in LINE_ROWS]


def kinds(rows):
    return [(r["kind"], r["id"]) for r in rows]


def by_id(rows, rid):
    return next(r for r in rows if r.get("id") == rid)


def group(gid, name, jobs, created="2026-01-01T00:00:00.000Z", **extra):
    return {"id": gid, "name": name, "created": created, "jobs": jobs, **extra}


def entry(qid, after, **kw):
    return {
        "id": qid, "after": [after], "backend": "claude", "category": "",
        "name": f"name {qid}", "prompt": f"prompt {qid}", "cwd": "/tmp",
        "group_id": "", "created": "2026-01-01T00:00:00.000Z", **kw,
    }


class EnrichTests(unittest.TestCase):
    def test_launched_by_from_sidecar(self):
        e = dash.enrich_job(S1, sidecar_for(LINKS), set())
        self.assertEqual(e["launched_by"], "p1")

    def test_launched_by_missing_or_bad_is_empty(self):
        for meta in ({}, {"launchedBy": ""}, {"launchedBy": 5},
                     {"launchedBy": None}, {"launchedBy": ["p1"]}):
            with self.subTest(meta=meta):
                e = dash.enrich_job(S1, {"s1": meta}, set())
                self.assertEqual(e["launched_by"], "")


class BasicTests(unittest.TestCase):
    def test_header_right_after_parent(self):
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            with self.subTest(mode=mode):
                rows = rows_for(links=LINKS, group_mode=mode)
                got = ids(rows)
                self.assertEqual(got.index(CHAIN), got.index("p1") + 1)
                header = by_id(rows, CHAIN)
                self.assertEqual(header["kind"], dash.ROW_CHAIN_HEADER)
                self.assertEqual(header["indent"], 0)
                self.assertEqual(header["nested_under"], "p1")
                self.assertFalse(header["expanded"])
                self.assertNotIn("s1", got)
                self.assertNotIn("s2", got)

    def test_none_mode_order(self):
        rows = rows_for(links=LINKS)
        self.assertEqual(ids(rows), ["o1", "p1", CHAIN])
        self.assertEqual(ids(rows_for()), ["o1", CHAIN, "p1"])

    def test_expanded_steps_in_step_order(self):
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            with self.subTest(mode=mode):
                rows = rows_for(links=LINKS, group_mode=mode,
                                expanded_chains={"Feat"})
                got = ids(rows)
                i = got.index("p1")
                self.assertEqual(got[i + 1:i + 4], [CHAIN, "s1", "s2"])
                for sid in ("s1", "s2"):
                    step = by_id(rows, sid)
                    self.assertEqual(step["kind"], dash.ROW_CHAIN_STEP)
                    self.assertEqual(step["indent"], 1)
                    self.assertEqual(step["nested_under"], "p1")
                # Nothing of the chain at top level.
                self.assertEqual(got.count(CHAIN), 1)
                self.assertEqual(got.count("s1"), 1)

    def test_unlinked_rows_have_no_nested_under(self):
        rows = rows_for(links=LINKS, expanded_chains={"Feat"})
        for r in rows:
            if r["id"] in ("o1", "p1"):
                self.assertNotIn("nested_under", r)


class UnchangedTests(unittest.TestCase):
    """Cases that must give exactly the rows of the same call with no links."""

    def assert_same_as_unlinked(self, jobs, links, **kw):
        for mode in dash.GROUP_MODES:
            for chains in ((), {"Feat"}):
                with self.subTest(mode=mode, expanded=bool(chains)):
                    self.assertEqual(
                        rows_for(jobs, links, group_mode=mode,
                                 expanded_chains=chains, **kw),
                        rows_for(jobs, None, group_mode=mode,
                                 expanded_chains=chains, **kw),
                    )

    def test_no_link(self):
        self.assert_same_as_unlinked(JOBS, {})

    def test_parent_missing(self):
        self.assert_same_as_unlinked(JOBS, {"s1": "zz999999", "s2": "zz999999"})

    def test_parent_is_a_chain_step(self):
        jobs = JOBS + [job("x1", "Other [1/1] only", t(4))]
        self.assert_same_as_unlinked(jobs, {"s1": "x1", "s2": "x1"})

    def test_parent_is_a_step_of_the_same_chain(self):
        self.assert_same_as_unlinked(JOBS, {"s2": "s1"})

    def test_other_groupings_unchanged(self):
        prs = {"p1": [PR1], "s1": [PR2]}
        for mode in OTHER_MODES:
            for sort_key in dash.SORT_MODES:
                with self.subTest(mode=mode, sort=sort_key):
                    kw = dict(group_mode=mode, sort_key=sort_key,
                              expanded_chains={"Feat"}, pr_links=prs,
                              expanded_job_prs={"p1", "s1"})
                    self.assertEqual(rows_for(links=LINKS, **kw),
                                     rows_for(links=None, **kw))

    def test_other_groupings_with_groups_unchanged(self):
        groups = [group("g1", "G one", ["p1"]), group("g2", "G two", ["s1"])]
        for mode in OTHER_MODES:
            with self.subTest(mode=mode):
                kw = dict(group_mode=mode, groups=groups,
                          expanded_groups={"g1", "g2"}, expanded_chains={"Feat"})
                self.assertEqual(rows_for(links=LINKS, **kw),
                                 rows_for(links=None, **kw))


class SearchTests(unittest.TestCase):
    def test_only_steps_match_chain_top_level(self):
        rows = rows_for(links=LINKS, filter_query="alpha")
        self.assertEqual(ids(rows), [CHAIN])
        header = by_id(rows, CHAIN)
        self.assertEqual(header["indent"], 0)
        self.assertNotIn("nested_under", header)

    def test_only_parent_matches(self):
        self.assertEqual(ids(rows_for(links=LINKS, filter_query="Launch")), ["p1"])

    def test_both_match_nested(self):
        rows = rows_for(links=LINKS, filter_query="Feat")
        self.assertEqual(ids(rows), ["p1", CHAIN])
        self.assertEqual(by_id(rows, CHAIN)["nested_under"], "p1")


class ParentChoiceTests(unittest.TestCase):
    P2 = job("p2", "Second launcher", t(0))

    def test_latest_launch_wins(self):
        rows = rows_for(JOBS + [self.P2], {"s1": "p1", "s2": "p2"})
        self.assertEqual(by_id(rows, CHAIN)["nested_under"], "p2")
        got = ids(rows)
        self.assertEqual(got.index(CHAIN), got.index("p2") + 1)

    def test_tie_on_created_goes_to_higher_step(self):
        a = job("s1", "Feat [1/2] alpha", t(3))
        jobs = [P, a, S2, O, self.P2]
        rows = rows_for(jobs, {"s1": "p2", "s2": "p1"})
        self.assertEqual(by_id(rows, CHAIN)["nested_under"], "p1")
        rows = rows_for(jobs, {"s1": "p1", "s2": "p2"})
        self.assertEqual(by_id(rows, CHAIN)["nested_under"], "p2")

    def test_unlinked_newer_step_does_not_change_parent(self):
        rows = rows_for(JOBS + [self.P2], {"s1": "p2"})
        self.assertEqual(by_id(rows, CHAIN)["nested_under"], "p2")

    def test_some_steps_linked_whole_chain_nests(self):
        rows = rows_for(links={"s1": "p1"}, expanded_chains={"Feat"})
        got = ids(rows)
        i = got.index("p1")
        self.assertEqual(got[i + 1:], [CHAIN, "s1", "s2"])
        self.assertEqual(by_id(rows, CHAIN)["step_count"], 2)

    def test_two_chains_under_one_parent(self):
        b1 = job("b1", "Bar [1/1] gamma", t(4))
        rows = rows_for(JOBS + [b1], {"s1": "p1", "b1": "p1"},
                        expanded_chains={"Feat", "Bar"})
        got = ids(rows)
        i = got.index("p1")
        # Order the chains first appear in the sorted jobs: Bar is newer.
        self.assertEqual(got[i + 1:], ["chain:Bar", "b1", CHAIN, "s1", "s2"])
        for rid in ("chain:Bar", CHAIN):
            self.assertEqual(by_id(rows, rid)["indent"], 0)

    def test_parents_helper(self):
        enriched = [dash.enrich_job(j, sidecar_for(LINKS), set()) for j in JOBS]
        self.assertEqual(dash._nested_chain_parents(enriched), {"Feat": "p1"})
        remaining, nested = dash._split_nested_chains(enriched, {"Feat": "p1"})
        self.assertEqual([e["id"] for e in remaining], ["p1", "o1"])
        self.assertEqual(list(nested), ["p1"])
        self.assertEqual([s["id"] for s in nested["p1"][0]["steps"]], ["s1", "s2"])
        self.assertEqual(dash._split_nested_chains(enriched, {}), (enriched, {}))


class GroupTests(unittest.TestCase):
    def test_parent_in_expanded_group_chain_in_none(self):
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            with self.subTest(mode=mode):
                rows = rows_for(links=LINKS, group_mode=mode,
                                groups=[group("g1", "G", ["p1"])],
                                expanded_groups={"g1"}, expanded_chains={"Feat"})
                got = ids(rows)
                i = got.index("p1")
                self.assertEqual(by_id(rows, "p1")["kind"], dash.ROW_JOBGROUP_MEMBER)
                self.assertEqual(got[i + 1:i + 4], [CHAIN, "s1", "s2"])
                self.assertEqual(by_id(rows, CHAIN)["indent"], 1)
                self.assertEqual(by_id(rows, "s1")["indent"], 2)
                self.assertEqual(got.count(CHAIN), 1)

    def test_parent_group_collapsed_hides_both(self):
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            with self.subTest(mode=mode):
                rows = rows_for(links=LINKS, group_mode=mode,
                                groups=[group("g1", "G", ["p1"])],
                                expanded_chains={"Feat"})
                got = ids(rows)
                for rid in ("p1", CHAIN, "s1", "s2"):
                    self.assertNotIn(rid, got)
                self.assertEqual(by_id(rows, "jobgroup:g1")["member_count"], 1)

    def test_chain_and_parent_in_same_group_nests(self):
        rows = rows_for(links=LINKS, groups=[group("g1", "G", ["p1", "s1"])],
                        expanded_groups={"g1"})
        got = ids(rows)
        self.assertEqual(got.index(CHAIN), got.index("p1") + 1)
        self.assertEqual(by_id(rows, CHAIN)["indent"], 1)
        self.assertEqual(by_id(rows, CHAIN)["nested_under"], "p1")
        self.assertEqual(by_id(rows, "jobgroup:g1")["member_ids"], ["p1"])

    def test_chain_in_other_group_stays_in_its_group(self):
        for parent_groups in ([], [group("g1", "G one", ["p1"])]):
            groups = parent_groups + [group("g2", "G two", ["s2"])]
            with self.subTest(parent_grouped=bool(parent_groups)):
                rows = rows_for(links=LINKS, groups=groups,
                                expanded_groups={"g1", "g2"},
                                expanded_chains={"Feat"})
                header = by_id(rows, CHAIN)
                self.assertNotIn("nested_under", header)
                got = ids(rows)
                g2 = got.index("jobgroup:g2")
                self.assertEqual(got[g2 + 1:g2 + 4], [CHAIN, "s1", "s2"])
                self.assertEqual(header["indent"], 1)
                self.assertEqual(rows, rows_for(
                    links=None, groups=groups, expanded_groups={"g1", "g2"},
                    expanded_chains={"Feat"}))

    def test_groups_not_clustered_nests(self):
        groups = [group("g1", "G one", ["p1"]), group("g2", "G two", ["s2"])]
        rows = rows_for(links=LINKS, groups=groups, expanded_groups={"g1", "g2"},
                        cluster_groups=False)
        self.assertEqual(ids(rows), ["o1", "p1", CHAIN])
        self.assertEqual(by_id(rows, CHAIN)["indent"], 0)

    def test_fold_jobgroups_uses_shared_ownership(self):
        groups = [group("g1", "G", ["p1"])]
        with mock.patch.object(dash, "_jobgroup_ownership",
                               wraps=dash._jobgroup_ownership) as spy:
            rows_for(groups=groups, expanded_groups={"g1"})
        self.assertTrue(spy.called)

    def test_ownership_first_group_wins_and_chain_is_whole(self):
        enriched = [dash.enrich_job(j, {}, set()) for j in JOBS]
        owned = dash._jobgroup_ownership(enriched, [
            group("g1", "A", ["s2"]), group("g2", "B", ["s1", "p1"]),
        ])
        self.assertEqual([(g["id"], ids_) for g, ids_ in owned],
                         [("g1", {"s1", "s2"}), ("g2", {"p1"})])


class TierTests(unittest.TestCase):
    def test_pinned_parent_takes_chain_with_it(self):
        rows = rows_for(links=LINKS, pins=["p1"], expanded_chains={"Feat"})
        self.assertEqual(
            [r["kind"] for r in rows][:6],
            [dash.ROW_JOB, dash.ROW_CHAIN_HEADER, dash.ROW_CHAIN_STEP,
             dash.ROW_CHAIN_STEP, dash.ROW_BLOCK_END, dash.ROW_SEPARATOR],
        )
        self.assertEqual(ids(rows), ["p1", CHAIN, "s1", "s2", "o1"])

    def test_pinned_chain_under_unpinned_parent(self):
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            with self.subTest(mode=mode):
                rows = rows_for(links=LINKS, pins=["s1"], group_mode=mode,
                                expanded_chains={"Feat"})
                got = ids(rows)
                i = got.index("p1")
                self.assertEqual(got[i + 1:i + 4], [CHAIN, "s1", "s2"])
                self.assertEqual(got.count(CHAIN), 1)

    def test_no_separator_inside_block(self):
        for pins in (["p1"], ["s1"], ["o1"], []):
            with self.subTest(pins=pins):
                rows = rows_for(links=LINKS, pins=pins, expanded_chains={"Feat"},
                                current_set={"o1"})
                i = next(n for n, r in enumerate(rows) if r["id"] == "p1")
                block = [r["kind"] for r in rows[i:i + 4]]
                self.assertNotIn(dash.ROW_SEPARATOR, block)
                self.assertEqual([r["id"] for r in rows[i:i + 4]],
                                 ["p1", CHAIN, "s1", "s2"])


class NoSideEffectTests(unittest.TestCase):
    """A nested chain is part of its parent: outside its own block the rows
    are exactly what the same list gives without the chain's steps."""

    FLAGS = (
        {},
        {"pins": ["s1"]},
        {"current_set": {"s2"}},
        {"active_set": {"s1"}},
        {"pins": ["s2"], "active_set": {"s2"}, "current_set": {"s1"}},
    )

    def outside(self, rows):
        return [r for r in rows if not r.get("nested_under")]

    def check(self, jobs, groups, expanded_groups=(), **kw):
        rest = [j for j in jobs if j["_id"] not in ("s1", "s2")]
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            for sort_key in dash.SORT_MODES:
                for flags in self.FLAGS:
                    with self.subTest(mode=mode, sort=sort_key, flags=flags):
                        opts = dict(group_mode=mode, sort_key=sort_key,
                                    groups=groups, expanded_groups=expanded_groups,
                                    expanded_chains={"Feat"}, **flags, **kw)
                        rows = rows_for(jobs, LINKS, **opts)
                        self.assertEqual(by_id(rows, CHAIN)["nested_under"], "p1")
                        self.assertEqual(self.outside(rows),
                                         rows_for(rest, None, **opts))

    def test_top_level_parent(self):
        self.check(JOBS, [])

    def test_parent_in_group_chain_in_no_group(self):
        m = job("m1", "Member", t(6))
        self.check(JOBS + [m], [group("g1", "G", ["p1", "m1"])], {"g1"})

    def test_chain_and_parent_in_the_same_group(self):
        # The steps are members of the parent's group. Promoting or pinning
        # them must not hoist the group, and they are not counted in it.
        m = job("m1", "Member", t(6))
        groups = [group("g1", "G", ["p1", "s1", "s2"]), group("g2", "H", ["m1"])]
        self.check(JOBS + [m], groups, {"g1", "g2"})
        rows = rows_for(JOBS + [m], LINKS, groups=groups,
                        expanded_groups={"g1", "g2"}, active_set={"s1"})
        header = by_id(rows, "jobgroup:g1")
        self.assertEqual(header["member_ids"], ["p1"])
        self.assertFalse(header["active"])
        self.assertTrue(by_id(rows, CHAIN)["active"])

    def test_collapsed_group_with_flagged_nested_chain(self):
        groups = [group("g1", "G", ["p1", "s1", "s2"])]
        self.check_collapsed(groups)

    def check_collapsed(self, groups):
        rest = [j for j in JOBS if j["_id"] not in ("s1", "s2")]
        for flags in self.FLAGS:
            with self.subTest(flags=flags):
                rows = rows_for(JOBS, LINKS, groups=groups, **flags)
                self.assertEqual(rows, rows_for(rest, None, groups=groups, **flags))
                self.assertNotIn(CHAIN, ids(rows))


class SortTests(unittest.TestCase):
    def test_every_sort_key_header_after_parent(self):
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            for sort_key in dash.SORT_MODES:
                for prs in ({}, {"p1": [PR1, PR2]}):
                    with self.subTest(mode=mode, sort=sort_key, prs=bool(prs)):
                        rows = rows_for(
                            links=LINKS, group_mode=mode, sort_key=sort_key,
                            pr_links=prs, expanded_job_prs={"p1"},
                            manual_order=["s2", "o1", "p1", "s1"],
                        )
                        got = ids(rows)
                        self.assertEqual(got.index(CHAIN),
                                         got.index("p1") + 1 + len(prs.get("p1", [])))

    def test_prioritize_off(self):
        rows = rows_for(links=LINKS, prioritize=False, pins=["o1"])
        got = ids(rows)
        self.assertEqual(got.index(CHAIN), got.index("p1") + 1)


class PrRowTests(unittest.TestCase):
    def test_parent_with_expanded_prs(self):
        rows = rows_for(links=LINKS, pr_links={"p1": [PR1, PR2]},
                        expanded_job_prs={"p1"}, expanded_chains={"Feat"})
        got = ids(rows)
        i = got.index("p1")
        self.assertEqual(got[i + 1:], [
            f"jobpr:p1:{PR1}", f"jobpr:p1:{PR2}", CHAIN, "s1", "s2",
        ])
        self.assertNotIn("nested_under", by_id(rows, f"jobpr:p1:{PR1}"))

    def test_nested_step_pr_rows_carry_nested_under(self):
        rows = rows_for(links=LINKS, pr_links={"s1": [PR1]},
                        expanded_job_prs={"s1"}, expanded_chains={"Feat"})
        got = ids(rows)
        i = got.index("s1")
        self.assertEqual(got[i + 1], f"jobpr:s1:{PR1}")
        pr_row = by_id(rows, f"jobpr:s1:{PR1}")
        self.assertEqual(pr_row["nested_under"], "p1")
        self.assertEqual(pr_row["indent"], 1)


class QueueTests(unittest.TestCase):
    def test_queue_on_parent_expanded(self):
        rows = rows_for(links=LINKS, queue=[entry("q1", "p1")],
                        pr_links={"p1": [PR1]}, expanded_job_prs={"p1"},
                        expanded_chains={"Feat"})
        got = ids(rows)
        i = got.index("queuehdr:p1")
        # The chain stays right under the job (after its PR rows); the
        # job's queued rows come after the chain.
        self.assertEqual(got[i:], [
            "queuehdr:p1", "p1", f"jobpr:p1:{PR1}",
            CHAIN, "s1", "s2", "queued:q1",
        ])

    def test_long_queue_on_parent_keeps_chain_next_to_it(self):
        queue = [entry("q1", "p1")] + [
            entry(f"q{n}", f"queued:q{n - 1}") for n in range(2, 15)
        ]
        for chains in ((), ("Feat",)):
            with self.subTest(expanded=bool(chains)):
                rows = rows_for(links=LINKS, queue=queue, expanded_chains=chains)
                got = ids(rows)
                i = got.index("p1")
                self.assertEqual(got[i + 1], CHAIN)
                steps = ["s1", "s2"] if chains else []
                self.assertEqual(got[i + 2:i + 2 + len(steps)], steps)
                self.assertEqual(
                    got[i + 2 + len(steps):],
                    [f"queued:q{n}" for n in range(1, 15)],
                )

    def test_queue_on_parent_and_on_nested_step(self):
        rows = rows_for(links=LINKS, expanded_chains={"Feat"},
                        queue=[entry("q1", "p1"), entry("q2", "s1")])
        got = ids(rows)
        i = got.index("queuehdr:p1")
        self.assertEqual(got[i:], [
            "queuehdr:p1", "p1", CHAIN, "queuehdr:s1", "s1", "queued:q2",
            "s2", "queued:q1",
        ])
        self.assertEqual(by_id(rows, "queued:q1")["indent"], 1)
        self.assertEqual(by_id(rows, "queued:q2")["indent"], 2)

    def test_queue_rows_unchanged_without_links(self):
        queue = [entry("q1", "p1"), entry("q2", "s1"), entry("q3", "gone")]
        for mode in ("none", "chain"):
            with self.subTest(mode=mode):
                rows = rows_for(queue=queue, expanded_chains={"Feat"},
                                group_mode=mode,
                                pr_links={"p1": [PR1]}, expanded_job_prs={"p1"})
                got = ids(rows)
                i = got.index("queuehdr:p1")
                self.assertEqual(
                    got[i:i + 4],
                    ["queuehdr:p1", "p1", f"jobpr:p1:{PR1}", "queued:q1"],
                )
                j = got.index("queuehdr:s1")
                self.assertEqual(got[j:j + 3], ["queuehdr:s1", "s1", "queued:q2"])
                # The entry whose parent is gone is still listed as an orphan.
                self.assertIn("queued:q3", got)

    def test_queue_on_parent_collapsed_hides_nested_rows(self):
        rows = rows_for(links=LINKS, queue=[entry("q1", "p1")],
                        collapsed_queues={"p1"},
                        pr_links={"p1": [PR1], "s1": [PR2]},
                        expanded_job_prs={"p1", "s1"}, expanded_chains={"Feat"})
        got = ids(rows)
        self.assertEqual(got, ["o1", "queuehdr:p1"])

    def test_queue_on_parent_collapsed_keeps_following_rows(self):
        p0 = job("p0", "Older job", t(0))
        rows = rows_for(JOBS + [p0], LINKS, queue=[entry("q1", "p1")],
                        collapsed_queues={"p1"}, expanded_chains={"Feat"})
        self.assertEqual(ids(rows), ["o1", "queuehdr:p1", "p0"])

    def test_queue_on_nested_step(self):
        rows = rows_for(links=LINKS, queue=[entry("q1", "s1")],
                        expanded_chains={"Feat"})
        got = ids(rows)
        i = got.index("p1")
        self.assertEqual(got[i:], [
            "p1", CHAIN, "queuehdr:s1", "s1", "queued:q1", "s2",
        ])
        self.assertEqual(by_id(rows, "queued:q1")["indent"], 2)

    def test_queue_on_nested_step_collapsed_chain(self):
        rows = rows_for(links=LINKS, queue=[entry("q1", "s1")])
        # The step is hidden by its collapsed chain, so its queue is too
        # (no orphan rows).
        self.assertEqual(ids(rows), ["o1", "p1", CHAIN])

    def test_held_parent_chain_top_level(self):
        rows = rows_for(links=LINKS, queue=[entry("h1", "o1", job_id="p1")])
        header = by_id(rows, CHAIN)
        self.assertEqual(header["indent"], 0)
        self.assertNotIn("nested_under", header)
        job_rows = [r["id"] for r in rows if r["kind"] in dash.JOB_ROW_KINDS]
        self.assertNotIn("p1", job_rows)


def cell_x(text, glyph):
    """Screen cell where `glyph` starts in a rendered line."""
    return dash.display_width(text[: text.index(glyph)])


class QueueChainLinkTests(unittest.TestCase):
    """The header of a chain nested under a job that heads a queue has a ↳
    left of its fold arrow, two cells right of the ↳ of the queued rows."""

    HIDDEN = (
        set(), {"id"}, {"pin"}, {"id", "pin"}, {"done", "icon"}, {"state"},
        {"state", "id", "pin"},
    )
    QUEUE = [entry("q1", "p1"), entry("q2", "queued:q1")]

    def rows(self, **kw):
        return rows_for(links=LINKS, queue=self.QUEUE, **kw)

    def test_flag_set_under_a_job_with_a_queue(self):
        for chains in ((), ("Feat",)):
            with self.subTest(expanded=bool(chains)):
                rows = self.rows(expanded_chains=chains)
                self.assertTrue(by_id(rows, CHAIN).get("queue_nested"))
                flagged = [r["id"] for r in rows if r.get("queue_nested")]
                self.assertEqual(flagged, [CHAIN])

    def test_no_queue_nested_flag_without_a_queue_on_the_parent(self):
        cases = {
            "no queue": rows_for(links=LINKS),
            "queue on another job": rows_for(links=LINKS, queue=[entry("q1", "o1")]),
            "queue on a nested step": rows_for(
                links=LINKS, queue=[entry("q1", "s1")], expanded_chains={"Feat"},
            ),
            "chain not nested": rows_for(queue=[entry("q1", "p1")]),
        }
        for name, rows in cases.items():
            with self.subTest(name):
                header = by_id(rows, CHAIN)
                self.assertNotIn("queue_nested", header)

    def test_nested_chain_has_arrow_even_without_a_queue(self):
        for label, rows in (
            ("no queue", rows_for(links=LINKS)),
            ("queue on another job",
             rows_for(links=LINKS, queue=[entry("q1", "o1")])),
        ):
            with self.subTest(label):
                header = by_id(rows, CHAIN)
                self.assertIn("↳", dash.format_row_plain(header))

    def test_non_nested_chain_has_no_arrow(self):
        rows = rows_for(queue=[entry("q1", "p1")])
        header = by_id(rows, CHAIN)
        self.assertNotIn("↳", dash.format_row_plain(header))

    def test_nested_arrow_at_state_column(self):
        rows = rows_for(links=LINKS)
        for hidden in self.HIDDEN:
            with self.subTest(hidden=sorted(hidden)):
                chain = dash.format_row_plain(by_id(rows, CHAIN), hidden=hidden)
                if "state" not in hidden:
                    self.assertEqual(
                        cell_x(chain, "↳"), dash.column_x("state", hidden)
                    )

    def test_plain_arrow_two_cells_right_of_the_queued_rows(self):
        rows = self.rows()
        for hidden in self.HIDDEN:
            with self.subTest(hidden=sorted(hidden)):
                chain = dash.format_row_plain(by_id(rows, CHAIN), hidden=hidden)
                self.assertIn("↳ ▸ ⛓ ✅ Feat", chain)
                for qid in ("queued:q1", "queued:q2"):
                    queued = dash.format_row_plain(by_id(rows, qid), hidden=hidden)
                    self.assertEqual(cell_x(chain, "↳"), cell_x(queued, "↳") + 2)
                if "state" not in hidden:
                    # Two cells in from the state of the job it hangs off,
                    # which is itself two cells in: it is in its queue's block.
                    parent = dash.format_row_plain(by_id(rows, "p1"), hidden=hidden)
                    self.assertEqual(
                        cell_x(parent, "done"), dash.column_x("state", hidden) + 2
                    )
                    self.assertEqual(cell_x(chain, "↳"), cell_x(parent, "done") + 2)

    def test_plain_arrow_follows_the_parent_into_a_group(self):
        rows = self.rows(groups=[group("g1", "G", ["p1"])], expanded_groups={"g1"})
        header = by_id(rows, CHAIN)
        self.assertEqual(header["indent"], 1)
        for hidden in self.HIDDEN:
            with self.subTest(hidden=sorted(hidden)):
                chain = dash.format_row_plain(header, hidden=hidden)
                queued = dash.format_row_plain(by_id(rows, "queued:q1"), hidden=hidden)
                self.assertEqual(cell_x(chain, "↳"), cell_x(queued, "↳") + 2)

    def test_lead_cells_unchanged(self):
        rows = self.rows(pins=["s1"])
        header = by_id(rows, CHAIN)
        bare = {k: v for k, v in header.items()
                if k not in ("queue_nested", "nested_under")}
        for hidden in self.HIDDEN:
            with self.subTest(hidden=sorted(hidden)):
                with_link = dash.format_row_plain(header, hidden=hidden)
                without = dash.format_row_plain(bare, hidden=hidden)
                # The lead cells (its blank end aside, where the lines and
                # the arrow go) and everything from the fold arrow on.
                lead = dash.block_header_lead(header, hidden, plain=True)[0].rstrip(" ")
                if "pin" not in hidden:
                    # Pinned through its step: the mark is in the Pin column.
                    self.assertEqual(cell_x(lead, "📌"), dash.column_x("pin", hidden))
                self.assertTrue(with_link.startswith(lead))
                self.assertTrue(without.startswith(lead))
                self.assertEqual(
                    with_link[with_link.index("▸"):], without[without.index("▸"):]
                )
                self.assertIn("↳ ▸", with_link)
                self.assertNotIn("↳", without)
                # The ↳ and its space push the arrow right, past the cells
                # the ↳ steps in by.
                self.assertEqual(
                    cell_x(with_link, "▸"), cell_x(without, "▸") + 6
                )

    def draw(self, rows, hidden=frozenset(), w=170, cursor=None):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = CellGrid(len(rows), w)
        d.hidden_columns = set(hidden)
        d.expanded_names = set()
        d.show_full_name = False
        d.sort_idx = d.group_idx = 0
        d.zombie_mode = False
        d.panel_hosted = False
        d.panel_job = None
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            for y, row in enumerate(rows):
                d._draw_row(y, w, row, y == cursor, False)
        return d.scr

    def test_drawn_arrow_two_cells_right_of_the_queued_rows(self):
        rows = [r for r in self.rows() if r["kind"] != dash.ROW_SEPARATOR]
        ys = {r["id"]: y for y, r in enumerate(rows)}
        y = ys[CHAIN]
        for hidden in self.HIDDEN:
            with self.subTest(hidden=sorted(hidden)):
                grid = self.draw(rows, hidden)
                x = grid.cell_x(y, "↳")
                self.assertEqual(grid.cell_x(y, "↳ ▸ ⛓ ✅ Feat"), x)
                for qid in ("queued:q1", "queued:q2"):
                    self.assertEqual(x, grid.cell_x(ys[qid], "↳") + 2)
                if "state" not in hidden:
                    self.assertEqual(x, grid.cell_x(ys["p1"], "done") + 2)
                # Each cell of the header is written once.
                self.assertLessEqual(max(grid.writes[y]), 1)

    def test_drawn_arrow_is_dim_and_takes_the_cursor_bar(self):
        rows = [r for r in self.rows() if r["kind"] != dash.ROW_SEPARATOR]
        y = [r["id"] for r in rows].index(CHAIN)
        for cursor in (None, y):
            with self.subTest(cursor=cursor):
                grid = self.draw(rows, cursor=cursor)
                attr = grid.attrs[y][grid.cell_x(y, "↳")]
                self.assertTrue(attr & curses.A_DIM)
                self.assertEqual(bool(attr & curses.A_REVERSE), cursor == y)
                if cursor == y:     # the bar has no gap left of the arrow
                    arrow_x = grid.cell_x(y, "▸")
                    self.assertTrue(all(
                        a & curses.A_REVERSE for a in grid.attrs[y][:arrow_x]
                    ))

    def test_drawn_header_without_a_queue_has_arrow_at_state_col(self):
        rows = [r for r in rows_for(links=LINKS) if r["kind"] != dash.ROW_SEPARATOR]
        y = [r["id"] for r in rows].index(CHAIN)
        grid = self.draw(rows)
        self.assertIn("↳", "".join(grid.text[y]))
        self.assertEqual(grid.cell_x(y, "↳"), dash.queued_glyph_x())

    def test_drawn_non_nested_header_has_no_arrow(self):
        rows = [r for r in rows_for() if r["kind"] != dash.ROW_SEPARATOR]
        y = [r["id"] for r in rows].index(CHAIN)
        grid = self.draw(rows)
        self.assertNotIn("↳", "".join(grid.text[y]))
        # The arrow in the two cells left of the State column, the chain
        # glyph (the start of its text) at the State column.
        self.assertEqual(grid.cell_x(y, "▸"), dash.column_x("state") - 2)
        self.assertEqual(
            grid.cell_x(y, dash.CHAIN_HEADER_GLYPH), dash.column_x("state")
        )


class CellGrid:
    """A cell grid filled from the dashboard's addnstr calls: the text, the
    attribute and the number of writes of every cell."""

    def __init__(self, h, w):
        self.h, self.w = h, w
        self.text = [[" "] * w for _ in range(h)]
        self.attrs = [[0] * w for _ in range(h)]
        self.writes = [[0] * w for _ in range(h)]

    def getmaxyx(self):
        return (self.h, self.w)

    def addnstr(self, y, x, text, n, attr=0):
        for ch in text:
            cw = dash.char_width(ch)
            if cw == 0 or x >= self.w:
                continue
            self.text[y][x] = ch
            for cx in range(x, min(self.w, x + cw)):
                self.attrs[y][cx] = attr
                self.writes[y][cx] += 1
            if cw == 2 and x + 1 < self.w:
                self.text[y][x + 1] = ""
            x += cw

    def cell_x(self, y, needle):
        line = self.text[y]
        for x in range(self.w):
            if "".join(line[x:]).startswith(needle):
                return x
        raise AssertionError(f"{needle!r} not on line {y}: {''.join(line)!r}")


class InvariantTests(unittest.TestCase):
    """Every job exactly once, no repeated row id, with everything open."""

    def jobs(self):
        return [
            P, S1, S2, O,
            job("b1", "Bar [1/2] one", t(6)), job("b2", "Bar [2/2] two", t(7)),
            job("c1", "Cee [1/1] one", t(8)),
            job("m1", "Member", t(9)), job("m2", "Member two", t(4)),
            job("p2", "Second launcher", t(10)),
        ]

    def test_each_job_once(self):
        links = {"s1": "p1", "s2": "p1", "b2": "m1", "c1": "p2"}
        groups = [group("g1", "G one", ["m1", "m2"]),
                  group("g2", "G two", ["c1"], parent="g1"),
                  group("g3", "G three", ["p2"])]
        jobs = self.jobs()
        expected = sorted(j["_id"] for j in jobs)
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            for sort_key in dash.SORT_MODES:
                with self.subTest(mode=mode, sort=sort_key):
                    rows = rows_for(
                        jobs, links, group_mode=mode, sort_key=sort_key,
                        groups=groups, expanded_groups={"g1", "g2", "g3"},
                        expanded_chains={"Feat", "Bar", "Cee"},
                        pr_links={"p1": [PR1], "s1": [PR2], "b1": [PR1]},
                        expanded_job_prs={"p1", "s1", "b1"},
                        queue=[entry("q1", "p1"), entry("q2", "s2")],
                    )
                    job_ids = sorted(r["id"] for r in rows
                                     if r["kind"] in dash.JOB_ROW_KINDS)
                    self.assertEqual(job_ids, expected)
                    row_ids = ids(rows)
                    self.assertEqual(len(row_ids), len(set(row_ids)))
                    # b2's chain nests under m1, inside group g1.
                    self.assertEqual(by_id(rows, "chain:Bar")["nested_under"], "m1")
                    # c1's chain is owned by g2, p2 by g3: not nested.
                    self.assertNotIn("nested_under", by_id(rows, "chain:Cee"))


class RevealAncestorTests(unittest.TestCase):
    def test_nested_step_reveals_only_its_chain(self):
        jobs = [
            P, S1, S2,
            job("o1", "Other", t(6)),
            job("b1", "Bar [1/2] one", t(5)), job("b2", "Bar [2/2] two", t(4)),
        ]
        rows = rows_for(jobs, LINKS, groups=[group("g1", "G", ["o1"])],
                        expanded_groups={"g1"}, expanded_chains={"Feat", "Bar"})
        self.assertEqual(ids(rows)[:5], ["jobgroup:g1", "o1", "chain:Bar", "b1", "b2"])
        self.assertEqual(dash.reveal_ancestors(rows, "s2"), ({"Feat"}, set()))
        self.assertEqual(dash.reveal_ancestors(rows, "p1"), (set(), set()))
        self.assertEqual(dash.reveal_ancestors(rows, "b2"), ({"Bar"}, set()))

    def test_nested_under_group_member(self):
        jobs = JOBS + [job("b1", "Bar [1/1] one", t(9))]
        rows = rows_for(jobs, LINKS, groups=[group("g1", "G", ["p1"])],
                        expanded_groups={"g1"}, expanded_chains={"Feat", "Bar"})
        self.assertEqual(dash.reveal_ancestors(rows, "s1"), ({"Feat"}, {"g1"}))
        self.assertEqual(dash.reveal_ancestors(rows, "p1"), (set(), {"g1"}))

    def test_existing_cases_unchanged(self):
        rows = [
            {"kind": dash.ROW_GROUP_HEADER, "group_id": "date:today", "collapsible": True},
            {"kind": dash.ROW_JOB, "id": "top", "indent": 0},
            {"kind": dash.ROW_JOBGROUP_HEADER, "group_id": "g1", "indent": 0},
            {"kind": dash.ROW_CHAIN_HEADER, "name": "chain x", "indent": 1},
            {"kind": dash.ROW_CHAIN_STEP, "id": "step2", "indent": 2},
            {"kind": dash.ROW_JOBGROUP_MEMBER, "id": "member", "indent": 1},
            {"kind": dash.ROW_GROUP_HEADER, "group_id": "date:old", "collapsible": True},
            {"kind": dash.ROW_JOB, "id": "old", "indent": 0},
        ]
        self.assertEqual(dash.reveal_ancestors(rows, "step2"),
                         ({"chain x"}, {"g1", "date:today"}))
        self.assertEqual(dash.reveal_ancestors(rows, "member"), (set(), {"g1", "date:today"}))
        self.assertEqual(dash.reveal_ancestors(rows, "old"), (set(), {"date:old"}))
        self.assertEqual(dash.reveal_ancestors(rows, "nope"), (None, None))

    def test_real_rows_without_links_unchanged(self):
        """Old and new rule agree on rows built today (no nesting)."""
        def old_rule(rows, jid):
            idx = next(i for i, r in enumerate(rows)
                       if r.get("id") == jid and r.get("kind") in dash.JOB_ROW_KINDS)
            chains, gids = set(), set()
            level = rows[idx].get("indent", 0)
            for r in reversed(rows[:idx]):
                kind = r.get("kind")
                if kind == dash.ROW_GROUP_HEADER:
                    if r.get("collapsible") and r.get("group_id"):
                        gids.add(r["group_id"])
                    break
                if (kind in (dash.ROW_CHAIN_HEADER, dash.ROW_JOBGROUP_HEADER)
                        and r.get("indent", 0) < level):
                    if kind == dash.ROW_CHAIN_HEADER:
                        chains.add(r["name"])
                    elif r.get("group_id"):
                        gids.add(r["group_id"])
                    level = r.get("indent", 0)
            return chains, gids

        jobs = InvariantTests().jobs()
        groups = [group("g1", "G one", ["m1", "b1"]),
                  group("g2", "G two", ["m2"], parent="g1")]
        for mode in dash.GROUP_MODES:
            with self.subTest(mode=mode):
                rows = rows_for(
                    jobs, None, group_mode=mode, groups=groups,
                    expanded_groups={"g1", "g2"},
                    expanded_chains={"Feat", "Bar", "Cee"},
                    pr_links={"s1": [PR1]}, expanded_job_prs={"s1"},
                    queue=[entry("q1", "s2"), entry("q2", "m1")],
                )
                for r in rows:
                    if r["kind"] in dash.JOB_ROW_KINDS:
                        self.assertEqual(dash.reveal_ancestors(rows, r["id"]),
                                         old_rule(rows, r["id"]), r["id"])


class PlainRenderTests(unittest.TestCase):
    def test_nested_header_indented_four_spaces_per_group_level(self):
        rows = rows_for(links=LINKS, expanded_chains={"Feat"})
        header = by_id(rows, CHAIN)
        self.assertEqual((header["indent"], header["pad"]), (0, 0))
        flat = dash.format_row_plain(dict(header, pad=0))
        indented = dash.format_row_plain(dict(header, pad=1))
        self.assertEqual(indented.index("▾"), flat.index("▾") + 4)
        deeper = dash.format_row_plain(dict(header, pad=2))
        self.assertEqual(deeper.index("▾"), flat.index("▾") + 8)

    def test_nested_steps_are_a_block_under_the_chains_arrow(self):
        rows = rows_for(links=LINKS, expanded_chains={"Feat"})
        parent = dash.format_row_plain(by_id(rows, "p1"))
        header = dash.format_row_plain(by_id(rows, CHAIN))
        arrow_x = header.index("▾")
        # ↳ where the parent's state starts, the fold arrow right after it.
        self.assertEqual(header.index("↳"), parent.index("done"))
        self.assertEqual(arrow_x, parent.index("done") + 2)
        for sid in ("s1", "s2"):
            step = dash.format_row_plain(by_id(rows, sid))
            # The lead cells stay in their columns: only a job group indents.
            self.assertEqual(step.index(sid), parent.index("p1"))
            self.assertEqual(step[arrow_x], dash.TREE_LINE)
            self.assertEqual(step.index("done"), arrow_x + 4)
        end = next(r for r in rows if r.get("block") == CHAIN)
        self.assertEqual(end["nested_under"], "p1")
        end_line = dash.format_row_plain(end)
        self.assertEqual(end_line.index(dash.BLOCK_END_CORNER), arrow_x)
        self.assertEqual(end_line[:arrow_x].strip(), "")

    def test_header_in_group_indent_one(self):
        rows = rows_for(links=LINKS, groups=[group("g1", "G", ["p1"])],
                        expanded_groups={"g1"})
        header = by_id(rows, CHAIN)
        self.assertEqual(header["pad"], 1)
        flat = dash.format_row_plain(dict(header, pad=0))
        self.assertEqual(dash.format_row_plain(header).index("▸"),
                         flat.index("▸") + 4)


class NameDisplayTests(unittest.TestCase):
    def test_prompt_mode_on_nested_rows(self):
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            with self.subTest(mode=mode):
                rows = rows_for(links=LINKS, group_mode=mode,
                                expanded_chains={"Feat"}, name_display="prompt",
                                pr_links={"s1": [PR1]}, expanded_job_prs={"s1"})
                got = ids(rows)
                self.assertEqual(got.index(CHAIN), got.index("p1") + 1)
                for r in rows:
                    dash.format_row_plain(r)
                self.assertEqual(by_id(rows, "s1")["given_name"], "Feat [1/2] alpha")


# ── Step 3: Dashboard behaviour ─────────────────────────────────────────────

REPO_ROOT = SCRIPTS_DIR.parent
Q = job("q1", "Queue job", t(4))


class FakeScr:
    def getmaxyx(self):
        return (30, 100)


class RealDash(dash.Dashboard):
    """Dashboard over a temp jobs dir and sidecar file, so reload() and
    _save_sidecar() run for real (pattern of test_dash_groups.py)."""

    def __init__(self, jobs_dir, sidecar_path):
        self.scr = FakeScr()
        self.jobs_dir = jobs_dir
        self.sidecar_path = sidecar_path
        self.archive_dir = jobs_dir.parent / "archive"
        self.pins = []
        self.pin_set = set()
        self.current = []
        self.current_set = set()
        self.mem_map = {}
        self.sort_idx = dash.SORT_MODES.index("date")
        self.group_idx = 0
        self.search = ""
        self.expanded_chains = set()
        self.expanded_groups = set()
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

    def _start_mem_map(self):
        pass

    def _start_pr_link_scan(self):
        pass

    def goto(self, kind, **match):
        for i, r in enumerate(self.rows):
            if r["kind"] == kind and all(r.get(k) == v for k, v in match.items()):
                self.cursor = i
                return
        raise AssertionError(f"no {kind} row {match}")

    def at(self):
        return self.rows[self.cursor]

    def ids(self):
        return [r["id"] for r in self.rows if r["kind"] not in LINE_ROWS]


def write_jobs(jobs_dir, jobs):
    for j in jobs:
        d = jobs_dir / j["_id"]
        d.mkdir(parents=True, exist_ok=True)
        state = {k: v for k, v in j.items() if k != "_id"}
        (d / "state.json").write_text(json.dumps(state))


class DashboardBase(unittest.TestCase):
    """P (t1) launched the chain Feat (S1, S2); O (t5) and Q (t4) are
    unrelated. Date sort, newest first: O, Q, P, then Feat nested under P."""

    JOBS = [P, S1, S2, O, Q]
    LINKS = LINKS

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        base = Path(self._tmpdir.name)
        self.prefs = base / "prefs.json"
        self._env = mock.patch.dict(os.environ, {
            "SB_AGENTS_DASH_PREFS": str(self.prefs),
        })
        self._env.start()
        self._orig_prefs = dash.DASH_PREFS_FILE
        dash.DASH_PREFS_FILE = self.prefs
        self.jobs_dir = base / "jobs"
        self.jobs_dir.mkdir()
        self.sidecar_path = base / "meta.json"
        write_jobs(self.jobs_dir, self.JOBS)
        self.write_sidecar(sidecar_for(self.LINKS))
        self.d = RealDash(self.jobs_dir, self.sidecar_path)

    def tearDown(self):
        dash.DASH_PREFS_FILE = self._orig_prefs
        self._env.stop()
        self._tmpdir.cleanup()

    def write_sidecar(self, data):
        self.sidecar_path.write_text(json.dumps(data))

    def disk(self):
        return json.loads(self.sidecar_path.read_text())

    def assert_nested(self, chain=CHAIN, parent="p1"):
        got = self.d.ids()
        self.assertIn(chain, got)
        self.assertEqual(got.index(chain), got.index(parent) + 1, got)
        self.assertEqual(by_id(self.d.rows, chain).get("nested_under"), parent)


class LeftKeyTests(DashboardBase):
    def test_collapsed_nested_header_selects_parent(self):
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._collapse_chain_at_cursor()
        self.assertEqual(self.d.at()["id"], "p1")
        self.assertEqual(self.d.expanded_chains, set())

    def test_collapsed_nested_header_in_group_selects_member_not_group(self):
        groups = [group("g1", "G", ["p1"])]
        (self.jobs_dir / "groups.json").write_text(json.dumps(groups))
        self.d.expanded_groups = {"g1"}
        self.d.reload()
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.assertEqual(self.d.at()["indent"], 1)
        self.d._collapse_chain_at_cursor()
        self.assertEqual(self.d.at()["kind"], dash.ROW_JOBGROUP_MEMBER)
        self.assertEqual(self.d.at()["id"], "p1")
        self.assertTrue(self.d._group_expanded("g1"))

    def test_expanded_nested_header_collapses(self):
        self.d.expanded_chains = {"Feat"}
        self.d._rebuild_rows()
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._collapse_chain_at_cursor()
        self.assertEqual(self.d.expanded_chains, set())
        self.assertEqual(self.d.at()["id"], CHAIN)
        self.assertNotIn("s1", self.d.ids())
        self.assert_nested()

    def test_nested_step_collapses_chain_and_lands_on_header(self):
        self.d.expanded_chains = {"Feat"}
        self.d._rebuild_rows()
        self.d.goto(dash.ROW_CHAIN_STEP, id="s2")
        self.d._collapse_chain_at_cursor()
        self.assertEqual(self.d.expanded_chains, set())
        self.assertEqual(self.d.at()["id"], CHAIN)
        self.assert_nested()

    def test_top_level_chain_unchanged(self):
        self.write_sidecar({})
        self.d.reload()
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        before = self.d.cursor
        self.d._collapse_chain_at_cursor()
        self.assertEqual(self.d.cursor, before)


class ToggleTests(DashboardBase):
    def test_enter_toggles_nested_header(self):
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._enter_job()
        self.assertEqual(self.d.expanded_chains, {"Feat"})
        got = self.d.ids()
        self.assertEqual(got[got.index("p1"):got.index("p1") + 4],
                         ["p1", CHAIN, "s1", "s2"])
        self.assertEqual(by_id(self.d.rows, "s1")["indent"], 1)
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._enter_job()
        self.assertEqual(self.d.expanded_chains, set())
        self.assertNotIn("s1", self.d.ids())

    def test_toggle_expand_e_key_path(self):
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._toggle_expand()
        self.assertEqual(self.d.expanded_chains, {"Feat"})

    def test_expand_all_includes_nested_chain(self):
        jobs = [job("c1", "Top [1/2] a", t(6)), job("c2", "Top [2/2] b", t(7))]
        write_jobs(self.jobs_dir, jobs)
        self.d.reload()
        self.d._action_expand_all()
        self.assertEqual(self.d.expanded_chains, {"Feat", "Top"})
        self.assertIn("s1", self.d.ids())
        self.assertIn("c1", self.d.ids())
        self.assert_nested()
        self.d._action_expand_all()
        self.assertEqual(self.d.expanded_chains, set())
        self.assertNotIn("s1", self.d.ids())


class MoveTests(DashboardBase):
    @property
    def order_file(self):
        return self.jobs_dir / "order.json"

    def test_move_refused_on_nested_header(self):
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        for delta in (-1, 1):
            with self.subTest(delta=delta):
                self.d.flash_msg = ""
                before = self.d.ids()
                self.d._action_move(delta)
                self.assertEqual(self.d.flash_msg,
                                 "A nested chain stays under the job that launched it")
                self.assertEqual(self.d.ids(), before)
                self.assertFalse(self.order_file.exists())
                self.assertEqual(dash.SORT_MODES[self.d.sort_idx], "date")

    def test_move_on_nested_step_keeps_step_order_message(self):
        self.d.expanded_chains = {"Feat"}
        self.d._rebuild_rows()
        self.d.goto(dash.ROW_CHAIN_STEP, id="s1")
        self.d._action_move(-1)
        self.assertEqual(self.d.flash_msg, "Chain steps keep their step order")
        self.assertFalse(self.order_file.exists())

    def test_moving_parent_keeps_chain_under_it(self):
        self.d.expanded_chains = {"Feat"}
        self.d._rebuild_rows()
        self.assertEqual(self.d.ids(), ["o1", "q1", "p1", CHAIN, "s1", "s2"])
        self.d.goto(dash.ROW_JOB, id="p1")
        self.d._action_move(-1)
        self.assertEqual(dash.SORT_MODES[self.d.sort_idx], "manual")
        self.assertEqual(self.d.ids(), ["o1", "p1", CHAIN, "s1", "s2", "q1"])
        self.assertEqual(self.d.at()["id"], "p1")
        self.d._action_move(-1)
        self.assertEqual(self.d.ids(), ["p1", CHAIN, "s1", "s2", "o1", "q1"])
        self.d._action_move(1)
        self.assertEqual(self.d.ids(), ["o1", "p1", CHAIN, "s1", "s2", "q1"])
        self.assert_nested()

    def test_moving_job_past_nested_block_skips_it(self):
        self.d.expanded_chains = {"Feat"}
        self.d._rebuild_rows()
        self.d.goto(dash.ROW_JOB, id="q1")
        self.d._action_move(1)
        self.assertEqual(self.d.ids(), ["o1", "p1", CHAIN, "s1", "s2", "q1"])
        self.d._action_move(-1)
        self.assertEqual(self.d.ids(), ["o1", "q1", "p1", CHAIN, "s1", "s2"])


class SaveSidecarTests(DashboardBase):
    def save_with_done(self, jid="o1"):
        self.d.sidecar.setdefault(jid, {})["done"] = True
        self.d._save_sidecar()

    def test_link_written_after_load_survives_save(self):
        disk = self.disk()
        disk["q1"] = {helper.LAUNCHED_BY_KEY: "o1"}
        disk["s1"]["category"] = "X"
        self.write_sidecar(disk)
        self.save_with_done()
        got = self.disk()
        self.assertEqual(got["q1"], {helper.LAUNCHED_BY_KEY: "o1"})
        self.assertEqual(got["o1"], {"done": True})
        self.assertEqual(got["s1"][helper.LAUNCHED_BY_KEY], "p1")

    def test_link_added_to_known_entry_survives_save(self):
        """o1 is already in memory with a key of the dash's own when the
        runner links it on disk."""
        self.d.sidecar.setdefault("o1", {})["category"] = "MINE"
        self.d._save_sidecar()
        disk = self.disk()
        disk["o1"][helper.LAUNCHED_BY_KEY] = "q1"
        self.write_sidecar(disk)
        self.save_with_done()
        got = self.disk()
        self.assertEqual(got["o1"], {"category": "MINE", "done": True,
                                     helper.LAUNCHED_BY_KEY: "q1"})
        self.assertEqual(self.d.sidecar["o1"][helper.LAUNCHED_BY_KEY], "q1")

    def test_link_cleared_in_file_is_gone_after_save(self):
        self.d.sidecar["s1"]["category"] = "X"
        self.d._save_sidecar()
        disk = self.disk()
        del disk["s2"]  # what `launched-by clear s2` does to a link-only entry
        disk["s1"] = {"category": "X"}  # link cleared, other key kept
        self.write_sidecar(disk)
        self.save_with_done()
        got = self.disk()
        self.assertNotIn("s2", got)
        self.assertEqual(got["s1"], {"category": "X"})
        self.assertNotIn("s2", self.d.sidecar)
        self.assertNotIn(helper.LAUNCHED_BY_KEY, self.d.sidecar["s1"])

    def test_dash_never_writes_a_link_itself(self):
        self.d.sidecar.setdefault("q1", {})[helper.LAUNCHED_BY_KEY] = "o1"
        self.save_with_done()
        got = self.disk()
        self.assertNotIn("q1", got)
        self.assertEqual(got["s1"], {helper.LAUNCHED_BY_KEY: "p1"})

    def test_other_keys_behave_as_before(self):
        # An entry the queue watcher added after load is folded in ...
        disk = self.disk()
        disk["new1"] = {"category": "Q"}
        self.write_sidecar(disk)
        self.save_with_done()
        self.assertEqual(self.disk()["new1"], {"category": "Q"})
        # ... but once seen, the dash's copy wins for keys other than the link.
        disk = self.disk()
        disk["new1"] = {"category": "CHANGED"}
        disk["o1"] = {}
        self.write_sidecar(disk)
        self.save_with_done("q1")
        got = self.disk()
        self.assertEqual(got["new1"], {"category": "Q"})
        self.assertEqual(got["o1"], {"done": True})
        self.assertEqual(got["q1"], {"done": True})

    def test_done_on_nested_header_marks_steps_and_keeps_links(self):
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._action_done()
        got = self.disk()
        for jid in ("s1", "s2"):
            self.assertEqual(got[jid], {helper.LAUNCHED_BY_KEY: "p1", "done": True})
        self.assert_nested()


class ReloadTests(DashboardBase):
    LINKS = {}

    def test_new_link_in_file_nests_after_reload(self):
        got = self.d.ids()
        self.assertNotEqual(got.index(CHAIN), got.index("p1") + 1)
        self.assertNotIn("nested_under", by_id(self.d.rows, CHAIN))
        self.write_sidecar(sidecar_for(LINKS))
        self.d.reload()
        self.assert_nested()

    def test_link_cleared_in_file_unnests_after_reload(self):
        self.write_sidecar(sidecar_for(LINKS))
        self.d.reload()
        self.assert_nested()
        self.write_sidecar({})
        self.d.reload()
        self.assertNotIn("nested_under", by_id(self.d.rows, CHAIN))


class HeaderActionTests(DashboardBase):
    """Actions that act on a chain header keep working when it is nested."""

    def test_action_ids_and_select(self):
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.assertEqual(self.d._get_action_ids(), ["s1", "s2"])
        self.d._toggle_select()
        self.assertEqual(self.d.selected, {CHAIN})
        self.assertEqual(self.d._resolve_ids(list(self.d.selected)), ["s1", "s2"])

    def test_tier_key_pins_whole_chain_and_it_stays_nested(self):
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._action_tier(1)
        self.assertEqual(set(self.d.pins), {"s1", "s2"})
        self.assertEqual(set(json.loads((self.jobs_dir / "pins.json").read_text())),
                         {"s1", "s2"})
        self.assert_nested()

    def test_tier_key_on_parent_takes_chain_along(self):
        self.d.goto(dash.ROW_JOB, id="p1")
        self.d._action_tier(1)
        self.assertEqual(self.d.pins, ["p1"])
        got = self.d.ids()
        self.assertEqual(got[:2], ["p1", CHAIN])
        self.assert_nested()

    def test_rename_chain(self):
        self.d.expanded_chains = {"Feat"}
        self.d._rebuild_rows()
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._input_prompt = lambda *a, **k: "Renamed"
        self.d._action_rename()
        self.assertEqual(self.d.at()["id"], "chain:Renamed")
        self.assert_nested("chain:Renamed")
        self.assertEqual(self.d.expanded_chains, {"Renamed"})
        got = self.disk()
        self.assertEqual(got["s1"][helper.LAUNCHED_BY_KEY], "p1")
        self.assertEqual(got["s1"]["originalName"], "Feat [1/2] alpha")

    def test_archive_nested_header_archives_steps_only(self):
        # Archive acts on the step rows shown, so the chain is expanded (a
        # collapsed chain is refused the same way at top level).
        self.d.expanded_chains = {"Feat"}
        self.d._rebuild_rows()
        self.d.goto(dash.ROW_CHAIN_HEADER, id=CHAIN)
        self.d._confirm = lambda *a, **k: True
        self.d.archive_log = self.jobs_dir.parent / "archive.log"
        self.d._action_archive()
        self.assertFalse((self.jobs_dir / "s1").exists())
        self.assertFalse((self.jobs_dir / "s2").exists())
        self.assertTrue((self.jobs_dir / "p1").exists())
        self.assertTrue((self.d.archive_dir / "s1").exists())
        self.d.reload()
        self.assertNotIn(CHAIN, self.d.ids())
        self.assertIn("p1", self.d.ids())


class RenderCliTests(unittest.TestCase):
    """The real `scripts/sb-agents-dash.py --render` on temp job dirs."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        base = Path(self._tmpdir.name)
        self.jobs_dir = base / "jobs"
        self.jobs_dir.mkdir()
        self.sidecar = base / "meta.json"
        write_jobs(self.jobs_dir, JOBS)
        self.sidecar.write_text(json.dumps(sidecar_for(LINKS)))
        self.env = {
            k: v for k, v in os.environ.items()
            if not k.startswith("SB_AGENTS_")
        }
        self.env.update({
            "SB_AGENTS_DASH_PREFS": str(base / "prefs.json"),
            "SB_AGENTS_PR_LINKS_CACHE": str(base / "pr-links.json"),
            "SB_AGENTS_PRS_CACHE": str(base / "prs.json"),
            "SB_AGENTS_PROMPT_HISTORY": str(base / "prompt-history.json"),
            "SB_AGENTS_PANEL": "0",
            "HOME": str(base / "home"),
        })

    def tearDown(self):
        self._tmpdir.cleanup()

    def render(self, *extra):
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"), "--render",
             "--jobs-dir", str(self.jobs_dir), "--sidecar", str(self.sidecar),
             *extra],
            capture_output=True, text=True, env=self.env, cwd=str(REPO_ROOT),
            timeout=60,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.splitlines()

    @staticmethod
    def line_with(lines, text):
        return next(i for i, l in enumerate(lines) if text in l)

    def test_parent_then_header_then_steps(self):
        for mode in dash.NESTED_CHAIN_GROUP_MODES:
            with self.subTest(group=mode):
                lines = self.render("--expand-chains", "--group", mode)
                p = self.line_with(lines, "Launch Feat")
                self.assertIn("⛓", lines[p + 1])
                self.assertIn("Feat", lines[p + 1])
                self.assertIn("↳", lines[p + 1])
                self.assertIn("alpha", lines[p + 2])
                self.assertIn("beta", lines[p + 3])
                # The steps keep their lead cells under the parent's and
                # hang off a line under the chain's fold arrow, down to the
                # dashed line that closes the chain.
                parent = lines[p].index("p1")
                self.assertEqual(lines[p + 2].index("s1"), parent)
                self.assertEqual(lines[p + 3].index("s2"), parent)
                arrow_x = lines[p + 1].index("▾")
                self.assertEqual(lines[p + 2][arrow_x], dash.TREE_LINE)
                self.assertEqual(lines[p + 3][arrow_x], dash.TREE_LINE)
                self.assertEqual(
                    lines[p + 4][arrow_x:arrow_x + 2],
                    dash.BLOCK_END_CORNER + dash.BLOCK_END_DASH,
                )

    def test_category_grouping_not_nested(self):
        lines = self.render("--expand-chains", "--group", "category")
        p = self.line_with(lines, "Launch Feat")
        self.assertNotIn("⛓", lines[p + 1])
        self.assertNotIn("alpha", lines[p + 1])
        self.assertNotIn("beta", lines[p + 1])
        self.assertEqual(self.render("--expand-chains", "--group", "category"),
                         self.unlinked("--expand-chains", "--group", "category"))

    def unlinked(self, *extra):
        links = self.sidecar.read_text()
        self.sidecar.write_text("{}")
        try:
            return self.render(*extra)
        finally:
            self.sidecar.write_text(links)

    def test_no_links_not_nested(self):
        lines = self.unlinked("--expand-chains")
        p = self.line_with(lines, "Launch Feat")
        h = self.line_with(lines, "⛓")
        self.assertNotEqual(h, p + 1)

    def test_collapsed_chain_shows_header_only(self):
        lines = self.render()
        p = self.line_with(lines, "Launch Feat")
        self.assertIn("⛓", lines[p + 1])
        self.assertFalse(any("alpha" in l for l in lines))


if __name__ == "__main__":
    unittest.main()
