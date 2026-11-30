#!/usr/bin/env python3
"""Unit tests for chains nested under the job that launched them in
scripts/sb-agents-dash.py (plan: docs/todos/todo-agents-nested-chains.md,
step 2).

A chain step whose sidecar entry has `launchedBy: <job id>` makes its chain
show right after that job's row, one level deeper, in the `none` and `chain`
groupings. Everything here builds jobs and a sidecar in memory and calls
`dash.prepare_rows`.

Run directly:  python3 tests/sb-agents/test_dash_nested_chains.py
"""

import os

os.environ.setdefault("SB_AGENTS_MODAL_MENUS", "0")
import importlib.util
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


def ids(rows):
    return [r["id"] for r in rows if r["kind"] != dash.ROW_SEPARATOR]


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
                self.assertEqual(header["indent"], 1)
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
                    self.assertEqual(step["indent"], 2)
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
            self.assertEqual(by_id(rows, rid)["indent"], 1)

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
                self.assertEqual(by_id(rows, CHAIN)["indent"], 2)
                self.assertEqual(by_id(rows, "s1")["indent"], 3)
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
        self.assertEqual(by_id(rows, CHAIN)["indent"], 2)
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
        self.assertEqual(by_id(rows, CHAIN)["indent"], 1)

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
            [r["kind"] for r in rows][:5],
            [dash.ROW_JOB, dash.ROW_CHAIN_HEADER, dash.ROW_CHAIN_STEP,
             dash.ROW_CHAIN_STEP, dash.ROW_SEPARATOR],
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
        self.assertEqual(pr_row["indent"], 2)


class QueueTests(unittest.TestCase):
    def test_queue_on_parent_expanded(self):
        rows = rows_for(links=LINKS, queue=[entry("q1", "p1")],
                        pr_links={"p1": [PR1]}, expanded_job_prs={"p1"},
                        expanded_chains={"Feat"})
        got = ids(rows)
        i = got.index("queuehdr:p1")
        self.assertEqual(got[i:], [
            "queuehdr:p1", "p1", f"jobpr:p1:{PR1}", "queued:q1",
            CHAIN, "s1", "s2",
        ])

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
        self.assertEqual(by_id(rows, "queued:q1")["indent"], 3)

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
    def test_nested_header_indented_four_spaces_per_level(self):
        rows = rows_for(links=LINKS, expanded_chains={"Feat"})
        header = by_id(rows, CHAIN)
        flat = dash.format_row_plain(dict(header, indent=0))
        nested = dash.format_row_plain(header)
        self.assertEqual(nested.index("▾"), flat.index("▾") + 4)
        deeper = dash.format_row_plain(dict(header, indent=2))
        self.assertEqual(deeper.index("▾"), flat.index("▾") + 8)

    def test_nested_steps_four_more(self):
        rows = rows_for(links=LINKS, expanded_chains={"Feat"})
        parent = dash.format_row_plain(by_id(rows, "p1"))
        step = dash.format_row_plain(by_id(rows, "s1"))
        self.assertEqual(step.index("s1"), parent.index("p1") + 8)

    def test_header_in_group_indent_two(self):
        rows = rows_for(links=LINKS, groups=[group("g1", "G", ["p1"])],
                        expanded_groups={"g1"})
        header = by_id(rows, CHAIN)
        flat = dash.format_row_plain(dict(header, indent=0))
        self.assertEqual(dash.format_row_plain(header).index("▸"),
                         flat.index("▸") + 8)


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


if __name__ == "__main__":
    unittest.main()
