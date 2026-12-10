#!/usr/bin/env python3
"""Unit tests for PR <-> job links in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_pr_links.py
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"

_spec = importlib.util.spec_from_file_location(
    "dash", SCRIPTS_DIR / "sb-agents-dash.py"
)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

_tmp_dir = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_dir.name) / "pr-links.json"),
    "SB_AGENTS_PRS_CACHE": str(Path(_tmp_dir.name) / "prs.json"),
})
_prefs_patch = mock.patch.object(
    dash, "DASH_PREFS_FILE", Path(_tmp_dir.name) / "prefs.json"
)


def setUpModule():
    _env_patch.start()
    _prefs_patch.start()


def tearDownModule():
    _prefs_patch.stop()
    _env_patch.stop()
    _tmp_dir.cleanup()


def url(repo, n, owner="my-org"):
    return f"https://github.com/{owner}/{repo}/pull/{n}"


KNOWN = {"my-core": "my-org/my-core", "my-backend": "my-org/my-backend"}


def pr_item(repo, n, title="t", created="2026-01-01T00:00:00Z", **kw):
    return {
        "id": url(repo, n), "url": url(repo, n), "repo": f"my-org/{repo}",
        "repo_short": repo, "number": n, "title": title, "author": "al",
        "is_draft": False, "is_issue": False, "created": created,
        "updated": created, **kw,
    }


def job(jid, name="job", backend="claude", **kw):
    return {
        "_id": jid, "name": name, "state": "done", "backend": backend,
        "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z",
        "sessionId": jid, "cwd": "/tmp", **kw,
    }


def jsonl_line(obj):
    return json.dumps(obj) + "\n"


def user(content, **kw):
    return {"type": "user", "message": {"content": content}, **kw}


def assistant(blocks):
    return {"type": "assistant", "message": {"content": blocks}}


class AbbrevTests(unittest.TestCase):
    def test_single_and_multi_segment(self):
        self.assertEqual(dash.repo_abbrevs({"my-frontend"}), {"my-frontend": "MF"})
        self.assertEqual(dash.repo_abbrevs({"my-backend"}), {"my-backend": "MB"})
        self.assertEqual(dash.repo_abbrev("a_b-c"), "ABC")

    def test_collisions_extend_last_segment(self):
        out = dash.repo_abbrevs({"my-core", "my-common"})
        self.assertEqual(out, {"my-core": "MCor", "my-common": "MCom"})
        out = dash.repo_abbrevs({"my-core", "my-common", "my-cache", "my-frontend"})
        self.assertEqual(len(set(out.values())), 4)
        self.assertTrue(all(v.startswith("MC") for k, v in out.items() if k != "my-frontend"))
        self.assertEqual(out["my-frontend"], "MF")

    def test_deterministic_regardless_of_order(self):
        names = ["my-core", "my-common", "my-cache", "x"]
        self.assertEqual(
            dash.repo_abbrevs(names), dash.repo_abbrevs(reversed(names))
        )

    def test_labels(self):
        ab = {"my-frontend": "MF", "my-core": "MCor"}
        self.assertEqual(dash.pr_short_label(url("my-frontend", 234), ab), "MF#234")
        self.assertEqual(dash.pr_short_label(url("other-repo", 5), ab), "OR#5")

    def test_format_job_prs_labels_all(self):
        ab = {"my-frontend": "MF", "my-core": "MCor"}
        urls = [url("my-frontend", 234), url("my-core", 2674), url("my-core", 9)]
        self.assertEqual(
            dash.format_job_prs(urls, ab), "MF#234, MCor#2674, MCor#9"
        )
        self.assertEqual(dash.format_job_prs([], ab), "")


class UrlsInTextTests(unittest.TestCase):
    def test_full_urls(self):
        u = url("my-core", 5)
        self.assertEqual(dash.pr_urls_in_text(f"see {u}.", {}), [u])
        self.assertEqual(dash.pr_urls_in_text(f"({u})", {}), [u])

    def test_shorthand_needs_known_repo(self):
        got = dash.pr_urls_in_text("fix my-core#2674 now", KNOWN)
        self.assertEqual(got, [url("my-core", 2674)])
        got = dash.pr_urls_in_text("my-org/my-core#2674", KNOWN)
        self.assertEqual(got, [url("my-core", 2674)])
        self.assertEqual(dash.pr_urls_in_text("nope#12 C#5", KNOWN), [])
        self.assertEqual(dash.pr_urls_in_text("my-core#1", {}), [])
        self.assertEqual(dash.pr_urls_in_text("C#5", {"C": "x/C"}), [url("C", 5, "x")])

    def test_dedupe_and_order(self):
        u = url("my-backend", 7)
        text = f"my-core#2 {u} my-backend#7 my-core#2"
        self.assertEqual(
            dash.pr_urls_in_text(text, KNOWN), [url("my-core", 2), u]
        )


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def write(self, name, lines, mode="w"):
        p = self.dir / name
        with open(p, mode) as f:
            f.write("".join(lines))
        return str(p)

    def test_claude_sources(self):
        a, b, c, d, e = (url("r", n) for n in range(1, 6))
        lines = [
            jsonl_line(user(f"look at {a}")),
            jsonl_line(user([{"type": "tool_result", "content": b}])),
            jsonl_line(assistant([{"type": "text", "text": f"opened {c}"}])),
            jsonl_line(assistant([{
                "type": "tool_use", "name": "Bash",
                "input": {"command": f"gh pr view {d}"}}])),
            jsonl_line(user(f"meta {e}", isMeta=True)),
            "garbage /pull/ not json\n",
        ]
        path = self.write("t.jsonl", lines)
        urls, off = dash.scan_transcript_pr_urls(path, 0)
        self.assertEqual(urls, [a, c, d])
        self.assertEqual(off, os.path.getsize(path))

    def test_incremental_and_partial_line(self):
        a, b, c = url("r", 1), url("r", 2), url("r", 3)
        path = self.write("t.jsonl", [jsonl_line(user(a))])
        urls, off = dash.scan_transcript_pr_urls(path, 0)
        self.assertEqual(urls, [a])
        partial = json.dumps(user(c))
        self.write("t.jsonl", [jsonl_line(user(b)), partial], mode="a")
        urls, off2 = dash.scan_transcript_pr_urls(path, off)
        self.assertEqual(urls, [b])
        self.assertEqual(off2, off + len(jsonl_line(user(b)).encode()))
        self.write("t.jsonl", ["\n"], mode="a")
        urls, off3 = dash.scan_transcript_pr_urls(path, off2)
        self.assertEqual(urls, [c])
        self.assertEqual(off3, os.path.getsize(path))

    def test_missing_file(self):
        self.assertEqual(
            dash.scan_transcript_pr_urls(str(self.dir / "nope.jsonl"), 7),
            ([], 7),
        )

    def test_devin_atif(self):
        u = url("r", 9)
        path = self.write("s.json", [json.dumps({"steps": [
            {"source": "agent", "message": f"opened {u}"},
        ]})])
        size = os.path.getsize(path)
        self.assertEqual(dash.scan_transcript_pr_urls(path, 0), ([u], size))
        self.assertEqual(dash.scan_transcript_pr_urls(path, size), ([], size))

    def test_build_scan_merges_and_survives(self):
        a, b = url("r", 1), url("r", 2)
        p1 = self.write("one.jsonl", [jsonl_line(user(a))])
        p2 = self.write("two.jsonl", [jsonl_line(user(b))])
        jobs = [job("j1"), job("j2"), job("j3"), job("j4")]
        paths = {"j1": p1, "j2": None, "j3": p2}

        def fake_path(j):
            if j["_id"] == "j4":
                raise RuntimeError("boom")
            return paths.get(j["_id"])

        old = {
            "j1": {"path": p1, "offset": 0, "urls": [url("r", 99)]},
            "j2": {"path": "/gone", "offset": 3, "urls": [url("r", 98)]},
        }
        snapshot = json.loads(json.dumps(old))
        with mock.patch.object(dash, "job_transcript_path", fake_path):
            out = dash.build_pr_link_scan(jobs, old)
        self.assertEqual(old, snapshot)
        self.assertIsNot(out, old)
        self.assertEqual(out["j1"]["urls"], [url("r", 99), a])
        self.assertEqual(out["j2"], snapshot["j2"])
        self.assertEqual(out["j3"]["urls"], [b])
        self.assertNotIn("j4", out)
        with mock.patch.object(dash, "job_transcript_path", fake_path):
            again = dash.build_pr_link_scan(jobs, out)
        self.assertEqual(again["j1"]["urls"], out["j1"]["urls"])

    def test_cache_roundtrip_and_bad_file(self):
        path = self.dir / "c.json"
        cache = {"j": {"path": "p", "offset": 3, "urls": ["u"]}}
        dash.save_pr_links_cache(cache, path=path)
        self.assertEqual(dash.load_pr_links_cache(path), cache)
        path.write_text("{bad")
        self.assertEqual(dash.load_pr_links_cache(path), {})
        self.assertEqual(dash.load_pr_links_cache(self.dir / "none"), {})


class LinkMapTests(unittest.TestCase):
    def test_order_and_unlinks(self):
        manual, named, scanned = url("my-backend", 1), url("my-core", 2), url("my-backend", 3)
        j = job("j1", name="Review my-core#2: x", intent="")
        meta = {"prLinks": [manual]}
        got = dash.job_pr_links(j, meta, [scanned, named], KNOWN)
        self.assertEqual(list(got), [manual, named, scanned])
        self.assertEqual(
            got, {manual: "manual", named: "name", scanned: "transcript"}
        )
        meta = {"prLinks": [manual], "prUnlinks": [named, manual]}
        got = dash.job_pr_links(j, meta, [scanned], KNOWN)
        self.assertEqual(list(got), [manual, scanned])

    def test_intent_is_scanned(self):
        j = job("j1", intent="please do my-backend#44")
        self.assertEqual(
            list(dash.job_pr_links(j, {}, [], KNOWN)), [url("my-backend", 44)]
        )

    def test_map(self):
        u = url("my-backend", 1)
        jobs = [job("a"), job("b"), job("c")]
        scan = {"a": {"urls": [u]}, "c": {"urls": [u]}}
        by_job, by_pr, sources = dash.pr_links_map(jobs, {}, scan, KNOWN)
        self.assertEqual(by_job, {"a": [u], "c": [u]})
        self.assertEqual(sources, {"a": {u: "transcript"}, "c": {u: "transcript"}})
        self.assertEqual(by_pr, {u: ["a", "c"]})


class ToggleTests(unittest.TestCase):
    U = url("my-backend", 1)

    def test_link_and_unlink_manual(self):
        meta = dash.toggle_pr_link({"category": "X"}, self.U, False)
        self.assertEqual(meta, {"category": "X", "prLinks": [self.U]})
        self.assertEqual(
            dash.toggle_pr_link(meta, self.U, False), {"category": "X"}
        )

    def test_unlink_auto_and_relink(self):
        meta = dash.toggle_pr_link({}, self.U, True)
        self.assertEqual(meta, {"prUnlinks": [self.U]})
        self.assertEqual(dash.toggle_pr_link(meta, self.U, True), {})

    def test_unlink_manual_that_is_also_auto(self):
        meta = dash.toggle_pr_link({"prLinks": [self.U]}, self.U, True)
        self.assertEqual(meta, {"prUnlinks": [self.U]})

    def test_pure(self):
        orig = {"prLinks": [self.U]}
        dash.toggle_pr_link(orig, self.U, False)
        self.assertEqual(orig, {"prLinks": [self.U]})


class ColumnTests(unittest.TestCase):
    ROW = {"id": "job-aaaa1111", "state": "done", "date_display": "26-07-30 14:32",
           "age": "<1d", "mem": "42M", "category": "PROJ", "pinned": False,
           "name": "Some job", "indent": 0,
           "prs": [url("my-frontend", 234), url("my-core", 2674)]}

    def test_alignment(self):
        offs, pos = {}, 0
        for label, _k, _c in dash.HEADER_SEGMENTS:
            offs[label.strip() or "margin"] = pos
            pos += len(label)
        prs_seg = next(s for s in dash.HEADER_SEGMENTS if s[2] == "prs")
        self.assertEqual(len(prs_seg[0]), dash.PRS_COL_CELLS + dash.COL_GAP)
        parts = dash.job_row_parts(self.ROW, 200)
        full = "".join(parts)
        self.assertEqual(full.index("▸ 2 PRs"), offs["PRs"])
        self.assertEqual(full.index("[PROJ]"), offs["Category"])
        self.assertEqual(full.index("Some job"), offs["Name"])
        self.assertEqual(dash.sort_key_at_x(offs["PRs"]), "prs")
        self.assertEqual(dash.sort_key_at_x(offs["Category"]), "category")

    def test_pr_count_cell(self):
        self.assertEqual(dash.format_pr_count(0), "")
        self.assertEqual(dash.format_pr_count(1), "▸ 1 PR")
        self.assertEqual(dash.format_pr_count(3, True), "▾ 3 PRs")
        x0 = dash.column_x("prs")
        x1 = x0 + dash.PRS_COL_CELLS + dash.COL_GAP
        empty = "".join(dash.job_row_parts(dict(self.ROW, prs=[]), 200))
        filled = "".join(dash.job_row_parts(self.ROW, 200))
        self.assertEqual(empty[x0:x1], " " * (x1 - x0))
        self.assertEqual(filled[x0:x1], "▸ 2 PRs".ljust(x1 - x0))

    def test_hidden(self):
        parts = dash.job_row_parts(self.ROW, 200, {"prs"})
        full = "".join(parts)
        self.assertNotIn("PRs", full)
        offs_hidden, pos_h = {}, 0
        for label, _k, _c in dash.visible_segments({"prs"}):
            offs_hidden[label.strip() or "margin"] = pos_h
            pos_h += len(label)
        self.assertEqual(full.index("[PROJ]"), offs_hidden["Category"])
        self.assertEqual(
            sum(len(l) for l, _k, c in dash.visible_segments({"prs"}))
            - len("Name"), full.index("Some job"),
        )

    def test_enrich_and_filter(self):
        u = url("my-frontend", 234)
        rows = dash.prepare_rows(
            [job("a", "alpha"), job("b", "beta")], {}, set(),
            pr_links={"a": [u]}, pr_abbrevs={"my-frontend": "MF"},
        )
        by_id = {r["id"]: r for r in rows if r.get("id")}
        self.assertEqual(by_id["a"]["prs_text"], "MF#234")
        self.assertEqual(by_id["b"]["prs_text"], "")
        rows = dash.prepare_rows(
            [job("a", "alpha"), job("b", "beta")], {}, set(),
            filter_query="MF#2", pr_links={"a": [u]},
            pr_abbrevs={"my-frontend": "MF"},
        )
        self.assertEqual([r["id"] for r in rows], ["a"])


class JobPrRowTests(unittest.TestCase):
    U1 = url("my-frontend", 234)
    U2 = url("my-frontend", 235)

    def rows(self, **kw):
        return dash.prepare_rows(
            [job("a", "alpha")], {}, set(), pr_links={"a": [self.U1, self.U2]},
            pr_abbrevs={"my-frontend": "MF"}, **kw,
        )

    def test_collapsed_has_no_children(self):
        rows = self.rows()
        self.assertEqual([r["kind"] for r in rows], [dash.ROW_JOB])
        self.assertFalse(rows[0]["prs_expanded"])

    def test_expanded_children_follow_job(self):
        rows = self.rows(
            expanded_job_prs={"a"}, pr_titles={self.U1: "Frontend fix"}
        )
        self.assertTrue(rows[0]["prs_expanded"])
        kids = rows[1:]
        self.assertEqual([r["kind"] for r in kids], [dash.ROW_JOB_PR] * 2)
        self.assertEqual([r["job_id"] for r in kids], ["a", "a"])
        self.assertEqual(kids[0]["name"], "MF#234")
        self.assertEqual(kids[0]["title"], "Frontend fix")
        self.assertEqual(kids[1]["title"], "")
        self.assertEqual(kids[0]["id"], f"jobpr:a:{self.U1}")
        prefix, _label, _title = dash.job_pr_row_parts(kids[0], 120)
        self.assertEqual(prefix, "     ├ ")
        plain = dash.format_row_plain(kids[0])
        self.assertIn("MF#234", plain)
        self.assertIn("Frontend fix", plain)

    def test_parts_hang_under_name_column(self):
        kids = self.rows(expanded_job_prs={"a"})[1:]
        self.assertEqual(
            dash.job_pr_row_parts(kids[0], 120, name_x=61)[0], " " * 59 + "├ "
        )
        self.assertEqual(
            dash.job_pr_row_parts(kids[0], 70, name_x=61)[0], "     ├ "
        )
        nested = dict(kids[0], pad=1)
        self.assertEqual(
            dash.job_pr_row_parts(nested, 70, name_x=61)[0], "    " + "     ├ "
        )

    def test_plain_render_aligns_pr_under_name(self):
        rows = dash.prepare_rows(
            [job("jobaaaa1", "alpha")], {}, set(), pr_links={"jobaaaa1": [self.U1]},
            pr_abbrevs={"my-frontend": "MF"}, expanded_job_prs={"jobaaaa1"},
        )
        parent, kid = rows[0], rows[1]
        for kw in ({}, {"hidden": {"id", "category"}}):
            plain_parent = dash.format_row_plain(parent, **kw)
            plain_kid = dash.format_row_plain(kid, **kw)
            self.assertEqual(
                plain_kid.index("├"),
                dash.display_width(plain_parent)
                - dash.display_width(parent["name"]) - 2,
            )

    def test_transcript_source_glyph_only(self):
        rows = dash.prepare_rows(
            [job("a", "alpha")], {}, set(), pr_links={"a": [self.U1]},
            pr_sources={"a": {self.U1: "transcript"}}, expanded_job_prs={"a"},
            pr_abbrevs={"my-frontend": "MF"},
        )
        plain = dash.format_row_plain(rows[1])
        self.assertIn("MF#234~", plain)
        self.assertNotIn("~transcript", plain)


class JobPrDrawTests(unittest.TestCase):
    U1 = url("my-frontend", 234)

    def setUp(self):
        d = dash.Dashboard.__new__(dash.Dashboard)
        d.scr = mock.Mock()
        d.scr.getmaxyx.return_value = (40, 170)
        d.hidden_columns = set()
        d.group_idx = 0
        d.group_clustering = True
        d.zombie_mode = False
        d.expanded_names = set()
        d.show_full_name = False
        self.writes = []
        d._safe_addstr = lambda y, x, text, attr=0: self.writes.append((y, x, text))
        self.d = d

    def draw_case(self, parent, kid):
        name_x = self.d._name_geometry(parent, 170)[0]
        self.writes.clear()
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            self.d._draw_row(0, 170, kid, False, False)
        self.assertEqual(self.writes[0], (0, 0, " " * (name_x - 2) + "├ "))
        self.assertEqual(self.writes[1][1], name_x)
        self.assertEqual(self.writes[1][2], kid["name"])
        return name_x

    def test_pr_hangs_under_name_column(self):
        rows = dash.prepare_rows(
            [job("jobaaaa1", "alpha")], {}, set(), pr_links={"jobaaaa1": [self.U1]},
            pr_abbrevs={"my-frontend": "MF"}, expanded_job_prs={"jobaaaa1"},
        )
        parent, kid = rows[0], rows[1]
        flat_x = self.draw_case(parent, kid)
        grouped_x = self.draw_case(
            dict(parent, kind=dash.ROW_JOBGROUP_MEMBER, indent=1, pad=1),
            dict(kid, indent=1, pad=1),
        )
        self.assertEqual(grouped_x, flat_x + 4)

    def test_pr_under_a_chain_step_keeps_the_chains_line(self):
        jobs = [job("stepaaa1", "Chain [1/2] one"),
                job("stepaaa2", "Chain [2/2] two")]
        rows = dash.prepare_rows(
            jobs, {}, set(), pr_links={"stepaaa1": [self.U1]},
            pr_abbrevs={"my-frontend": "MF"}, expanded_job_prs={"stepaaa1"},
            expanded_chains={"Chain"},
        )
        kinds = [r["kind"] for r in rows]
        self.assertEqual(kinds, [
            dash.ROW_CHAIN_HEADER, dash.ROW_CHAIN_STEP, dash.ROW_JOB_PR,
            dash.ROW_CHAIN_STEP, dash.ROW_BLOCK_END,
        ])
        parent, kid = rows[1], rows[2]
        name_x = self.d._name_geometry(parent, 170)[0]
        self.writes.clear()
        with mock.patch.object(dash.curses, "color_pair", return_value=0):
            self.d._draw_row(0, 170, kid, False, False)
        prefix = self.writes[0][2]
        line_x = dash.column_x("state") - 2
        self.assertEqual(prefix[line_x], dash.TREE_LINE)
        self.assertEqual(prefix.replace(dash.TREE_LINE, " "), " " * (name_x - 2) + "├ ")
        self.assertEqual(self.writes[1][1], name_x)


def enriched(jid, name="job", state="done"):
    return dash.enrich_job(job(jid, name, state=state), {}, set())


class PrRowTests(unittest.TestCase):
    P1 = url("my-backend", 1)
    P2 = url("my-backend", 2)

    def prs(self):
        return {"mine": [pr_item("my-backend", 1, "one"), pr_item("my-backend", 2, "two")],
                "assigned": [], "review": [], "involves": []}

    def build(self, expanded=(), **kw):
        by_id = {"a": enriched("a", "alpha"), "b": enriched("b", "beta")}
        return dash.build_pr_rows(
            self.prs(), job_links={self.P1: ["a", "ghost", "b"]},
            jobs_by_id=by_id, expanded_prs=expanded, **kw,
        )

    def test_collapsed(self):
        rows = self.build()
        self.assertFalse([r for r in rows if r["kind"] == dash.ROW_PR_JOB])
        pr = next(r for r in rows if r.get("url") == self.P1)
        self.assertEqual(pr["job_count"], 2)
        prefix, *_rest, title = dash.pr_row_parts(pr, 120)
        self.assertTrue(prefix.endswith("▸ "))
        self.assertIn("[2 jobs]", title)
        other = next(r for r in rows if r.get("url") == self.P2)
        self.assertEqual(other["job_count"], 0)
        self.assertTrue(dash.pr_row_parts(other, 120)[0].endswith(" "))

    def test_expanded(self):
        rows = self.build(expanded={self.P1})
        i = next(i for i, r in enumerate(rows) if r.get("url") == self.P1)
        kids = rows[i + 1:i + 3]
        self.assertEqual([k["job_id"] for k in kids], ["a", "b"])
        self.assertTrue(all(k["kind"] == dash.ROW_PR_JOB for k in kids))
        self.assertEqual(rows[i + 3]["url"], self.P2)
        self.assertTrue(dash.pr_row_parts(rows[i], 120)[0].endswith("▾ "))
        parts = dash.pr_job_row_parts(kids[0], 100)
        self.assertEqual(parts[0], "     ├ ")
        self.assertIn("alpha", parts[2])
        self.assertIn("alpha", dash.format_pr_row_plain(kids[0]))

    def test_filter_matches_job_names(self):
        rows = self.build(filter_query="beta")
        self.assertEqual(
            [r["url"] for r in rows if r["kind"] == dash.ROW_PR], [self.P1]
        )


class ChildOrderTests(unittest.TestCase):
    def test_running_first_then_newest(self):
        def e(jid, state, created):
            return {**enriched(jid, state=state), "created": created}

        jobs = {
            "old-run": e("old-run", "working", "2026-01-01"),
            "new-done": e("new-done", "done", "2026-03-01"),
            "new-run": e("new-run", "blocked", "2026-02-01"),
            "old-done": e("old-done", "failed", "2026-01-15"),
        }
        u = url("my-backend", 1)
        got = dash._pr_job_children(u, {u: list(jobs)}, jobs)
        self.assertEqual(
            [x["id"] for x in got],
            ["new-run", "old-run", "new-done", "old-done"],
        )


class RenderCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.jobs = self.dir / "jobs"
        (self.jobs / "jobaaaa1").mkdir(parents=True)
        (self.jobs / "jobaaaa1" / "state.json").write_text(json.dumps({
            "state": "done", "name": "Fix the thing",
            "intent": f"please look at {url('my-frontend', 234)}",
            "createdAt": "2026-06-15T10:00:00.000Z",
            "updatedAt": "2026-06-15T10:05:00.000Z",
            "sessionId": "s", "cwd": str(self.dir),
        }))
        self.env = dict(
            os.environ,
            SB_AGENTS_JOBS_DIR=str(self.jobs),
            SB_AGENTS_SIDECAR=str(self.dir / "meta.json"),
            SB_AGENTS_PR_LINKS_CACHE=str(self.dir / "links.json"),
            SB_AGENTS_PRS_CACHE=str(self.dir / "prs.json"),
            # Not the real prefs: a PRs column hidden there hides the count.
            SB_AGENTS_DASH_PREFS=str(self.dir / "prefs.json"),
        )

    def render(self, *args):
        out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "sb-agents-dash.py"), *args],
            env=self.env, capture_output=True, text=True, check=True,
        )
        return out.stdout

    def test_jobs_render_shows_pr_count_and_expands(self):
        out = self.render("--render")
        self.assertIn("▸ 1 PR", out)
        self.assertNotIn("MF#234", out)
        out = self.render("--render", "--expand-job-prs")
        self.assertIn("▾ 1 PR", out)
        self.assertIn("├", out)
        self.assertIn("MF#234", out)

    def test_prs_render_expands_linked_jobs(self):
        prs = {k: [] for k in dash.PR_KINDS}
        prs["mine"] = [pr_item("my-frontend", 234, "frontend thing")]
        dash.save_prs_cache(prs, Path(self.env["SB_AGENTS_PRS_CACHE"]))
        collapsed = self.render("--render", "--tab", "prs", "--prs-from-cache")
        self.assertIn("▸", collapsed)
        self.assertIn("[1 job]", collapsed)
        self.assertNotIn("Fix the thing", collapsed)
        out = self.render(
            "--render", "--tab", "prs", "--prs-from-cache", "--expand-prs"
        )
        self.assertIn("▾", out)
        self.assertIn("├", out)
        self.assertIn("Fix the thing", out)


def make_dash(tab=dash.TAB_PRS):
    d = dash.Dashboard.__new__(dash.Dashboard)
    d.scr = mock.Mock()
    d.scr.getmaxyx.return_value = (40, 170)
    d.tab = tab
    d._tab_state = {}
    d.cursor = 0
    d.scroll = 0
    d.selected = set()
    d.search = ""
    d.searching = False
    d.rows = []
    d.prs = {"mine": [pr_item("my-backend", 1, "one")], "assigned": [],
             "review": [], "involves": []}
    d.pr_pinned = []
    d.pr_current = []
    d.pin_set = set()
    d.current_set = set()
    d.mem_map = {}
    d.jobs_dir = Path(tempfile.mkdtemp())
    d.sidecar_path = d.jobs_dir / "meta.json"
    d.sidecar = {}
    d.jobs = [job("jobaaaa1", "alpha")]
    d.job_scope = dash.JOB_SCOPE_ALL  # fixture jobs carry made-up cwds
    d.zombie_mode = False
    d.flash_msg = ""
    d._prs_thread = None
    d.pr_link_scan = {}
    d.expanded_prs = set()
    d.groups = []
    d.expanded_chains = set()
    d.expanded_groups = set()
    d.sort_idx = 0
    d.group_idx = 0
    d.hidden_columns = set()
    d.prs_fetched_at = 1.0
    d._prs_cache_loaded = True
    d.prs_data_at = ""
    d.prs_error = ""
    d.prs_slack_error = ""
    d.jira = None
    d.jira_rows = []
    d.jira_cursor = 0
    d.jira_scroll = 0
    d._recompute_pr_links()
    return d


class DashboardFlowTests(unittest.TestCase):
    P1 = url("my-backend", 1)

    def sidecar_on_disk(self, d):
        return json.loads(d.sidecar_path.read_text())

    def test_select_does_nothing_on_child_and_expand_collapse(self):
        d = make_dash()
        d.sidecar["jobaaaa1"] = {"prLinks": [self.P1]}
        d._recompute_pr_links()
        d._rebuild_rows()
        pr_i = next(i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_PR)
        d.cursor = pr_i
        d._toggle_pr_expand()
        self.assertEqual(d.expanded_prs, {self.P1})
        child_i = next(
            i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_PR_JOB
        )
        d.cursor = child_i
        d._toggle_select()
        self.assertEqual(d.selected, set())
        d._toggle_pr_expand()
        self.assertEqual(d.expanded_prs, set())
        self.assertEqual(d.rows[d.cursor]["kind"], dash.ROW_PR)
        d._toggle_pr_expand()
        d.cursor = child_i
        d._collapse_pr_at_cursor()
        self.assertEqual(d.expanded_prs, set())
        d.cursor = pr_i
        d._collapse_pr_at_cursor()
        self.assertEqual(d.expanded_prs, set())

    def test_expand_all_and_no_jobs_flash(self):
        d = make_dash()
        d._rebuild_rows()
        d.cursor = next(i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_PR)
        d._toggle_pr_expand()
        self.assertIn("No jobs linked", d.flash_msg)
        d.sidecar["jobaaaa1"] = {"prLinks": [self.P1]}
        d._recompute_pr_links()
        d._rebuild_rows()
        d._action_pr_expand_all()
        self.assertEqual(d.expanded_prs, {self.P1})
        d._action_pr_expand_all()
        self.assertEqual(d.expanded_prs, set())

    def test_child_opens_job(self):
        d = make_dash()
        d.sidecar["jobaaaa1"] = {"prLinks": [self.P1]}
        d.expanded_prs = {self.P1}
        d._recompute_pr_links()
        d._rebuild_rows()
        d.cursor = next(
            i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_PR_JOB
        )
        with mock.patch.object(d, "_open_in_claude") as op:
            d._action_pr_open()
        self.assertEqual(op.call_args[0][0]["id"], "jobaaaa1")

    def test_link_from_jobs_tab_toggles(self):
        d = make_dash(dash.TAB_JOBS)
        d._rebuild_rows()
        d.cursor = next(i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_JOB)
        with mock.patch.object(d, "_pick_pr", return_value=self.P1):
            d._action_link_pr()
            self.assertEqual(
                self.sidecar_on_disk(d), {"jobaaaa1": {"prLinks": [self.P1]}}
            )
            self.assertEqual(d.pr_links_by_job, {"jobaaaa1": [self.P1]})
            self.assertIn("Linked 1 job(s) → my-backend#1", d.flash_msg)
            self.assertEqual(d.rows[d.cursor]["prs_text"], "MB#1")
            self.assertEqual(d.rows[d.cursor]["prs"], [self.P1])
            d._action_link_pr()
        self.assertEqual(self.sidecar_on_disk(d), {})
        self.assertIn("Unlinked 1", d.flash_msg)

    P2 = url("my-backend", 2)

    def jobs_dash(self, expanded=False):
        d = make_dash(dash.TAB_JOBS)
        d.sidecar["jobaaaa1"] = {"prLinks": [self.P1, self.P2]}
        if expanded:
            d.expanded_job_prs = {"jobaaaa1"}
        d._recompute_pr_links()
        d._rebuild_rows()
        return d

    def child_index(self, d):
        return next(
            i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_JOB_PR
        )

    def test_toggle_job_prs_with_e_and_collapse(self):
        d = self.jobs_dash()
        d.cursor = 0
        d._toggle_expand()
        self.assertEqual(d.expanded_job_prs, {"jobaaaa1"})
        self.assertEqual(
            [r["kind"] for r in d.rows],
            [dash.ROW_JOB, dash.ROW_JOB_PR, dash.ROW_JOB_PR],
        )
        self.assertEqual(d.cursor, 0)
        d.cursor = 1
        d._toggle_select()
        self.assertEqual(d.selected, set())
        self.assertEqual(d._get_action_ids(), [])
        d._collapse_chain_at_cursor()
        self.assertEqual(d.expanded_job_prs, set())
        self.assertEqual(d.cursor, 0)
        d2 = make_dash(dash.TAB_JOBS)
        d2._rebuild_rows()
        d2.cursor = 0
        d2._toggle_expand()
        self.assertIn("No PRs linked", d2.flash_msg)

    def test_enter_on_pr_row_opens_browser(self):
        d = self.jobs_dash(expanded=True)
        d.cursor = self.child_index(d)
        with mock.patch.object(dash, "open_urls", return_value=1) as op, \
                mock.patch.object(d, "_open_in_claude") as claude:
            d._enter_job()
        op.assert_called_once_with([self.P1])
        claude.assert_not_called()

    def test_click_prs_cell_toggles_and_click_child_opens(self):
        d = self.jobs_dash()
        d.show_full_name = False
        row = d.rows[0]
        mx = next(x for x in range(170) if d._x_in_prs_cell(row, x))
        click = dash.curses.BUTTON1_CLICKED
        with mock.patch.object(d, "_open_in_claude") as claude:
            d._on_mouse(mx, dash.ROWS_Y, click)
            self.assertEqual(d.expanded_job_prs, {"jobaaaa1"})
            d._on_mouse(mx, dash.ROWS_Y, click)
            self.assertEqual(d.expanded_job_prs, set())
            claude.assert_not_called()
            d._on_mouse(119, dash.ROWS_Y, click)
            claude.assert_called_once()
        d._set_job_prs_expanded("jobaaaa1", True)
        with mock.patch.object(dash, "open_urls", return_value=1) as op:
            d._on_mouse(0, dash.ROWS_Y + 1, click)
        op.assert_called_once_with([self.P1])

    def test_unlink_from_child_row_with_L(self):
        d = self.jobs_dash(expanded=True)
        d.cursor = self.child_index(d)
        d._action_link_pr()
        self.assertEqual(
            self.sidecar_on_disk(d)["jobaaaa1"]["prLinks"], [self.P2]
        )
        self.assertEqual(
            [r["url"] for r in d.rows if r["kind"] == dash.ROW_JOB_PR],
            [self.P2],
        )
        self.assertEqual(d.rows[d.cursor]["id"], "jobaaaa1")

    def test_persist_drops_unknown_jobs(self):
        d = make_dash(dash.TAB_JOBS)
        d.expanded_job_prs = {"jobaaaa1", "ghost"}
        d._persist_expanded_job_prs()
        self.assertEqual(d.expanded_job_prs, {"jobaaaa1"})
        self.assertEqual(
            dash._load_dash_prefs()["expanded_job_prs"], ["jobaaaa1"]
        )

    def test_unlink_auto_link_from_jobs_tab(self):
        d = make_dash(dash.TAB_JOBS)
        d.jobs = [job("jobaaaa1", "Review my-backend#1: one")]
        d._recompute_pr_links()
        d._rebuild_rows()
        self.assertEqual(d.pr_links_by_job, {"jobaaaa1": [self.P1]})
        d.cursor = next(i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_JOB)
        with mock.patch.object(d, "_pick_pr", return_value=self.P1):
            d._action_link_pr()
        self.assertEqual(
            self.sidecar_on_disk(d), {"jobaaaa1": {"prUnlinks": [self.P1]}}
        )
        self.assertEqual(d.pr_links_by_job, {})

    def test_link_from_prs_tab_and_unlink_child(self):
        d = make_dash()
        d._rebuild_rows()
        d.cursor = next(i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_PR)
        with mock.patch.object(d, "_pick_job", return_value="jobaaaa1"):
            d._action_pr_link_job()
        self.assertEqual(
            self.sidecar_on_disk(d), {"jobaaaa1": {"prLinks": [self.P1]}}
        )
        self.assertEqual(d.expanded_prs, {self.P1})
        child = next(
            i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_PR_JOB
        )
        d.cursor = child
        d._action_pr_link_job()
        self.assertEqual(self.sidecar_on_disk(d), {})
        self.assertFalse([r for r in d.rows if r["kind"] == dash.ROW_PR_JOB])
        self.assertEqual(d.rows[d.cursor]["kind"], dash.ROW_PR)

    def test_open_job_prs(self):
        d = make_dash(dash.TAB_JOBS)
        d.sidecar["jobaaaa1"] = {"prLinks": [self.P1, url("my-backend", 2)]}
        d._recompute_pr_links()
        d._rebuild_rows()
        d.cursor = next(i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_JOB)
        with mock.patch.object(dash, "open_urls", return_value=2) as op:
            d._action_open_job_prs()
        op.assert_called_once_with([self.P1, url("my-backend", 2)])
        d.sidecar = {}
        d._recompute_pr_links()
        d._rebuild_rows()
        d._action_open_job_prs()
        self.assertIn("No PRs linked", d.flash_msg)

    def linked_jobs_dash(self, *urls, expanded=False):
        d = make_dash(dash.TAB_JOBS)
        d.sidecar["jobaaaa1"] = {"prLinks": list(urls)}
        d._recompute_pr_links()
        if expanded:
            d._set_job_prs_expanded("jobaaaa1", True)
        d._rebuild_rows()
        return d

    def assert_on_pr(self, d, pr_url):
        self.assertEqual(d.tab, dash.TAB_PRS)
        self.assertEqual(d.rows[d.cursor]["id"], pr_url)

    def test_jump_to_pr_tab_from_job_row(self):
        d = self.linked_jobs_dash(self.P1)
        d.cursor = next(i for i, r in enumerate(d.rows) if r["kind"] == dash.ROW_JOB)
        d._action_jump_pr_tab()
        self.assert_on_pr(d, self.P1)
        self.assertIn("my-backend#1", d.flash_msg)

    def test_jump_to_pr_tab_from_child_row(self):
        d = self.linked_jobs_dash(self.P1, expanded=True)
        d.cursor = self.child_index(d)
        d._action_jump_pr_tab()
        self.assert_on_pr(d, self.P1)
        self.assertIn("my-backend#1", d.flash_msg)

    def test_jump_clears_hiding_filter(self):
        d = self.linked_jobs_dash(self.P1)
        d._tab_state[dash.TAB_PRS] = (0, 0, set(), "zzz-nomatch", (None, 0))
        d.cursor = 0
        d._action_jump_pr_tab()
        self.assert_on_pr(d, self.P1)
        self.assertEqual(d.search, "")

    def test_jump_with_several_prs_asks_which(self):
        d = self.linked_jobs_dash(self.P1, self.P2)
        d.cursor = 0
        titles = []

        def pick(title, items, **kwargs):
            titles.append(title)
            return next(p for p in items if p["url"] == self.P1)

        with mock.patch.object(d, "_fuzzy_pick", side_effect=pick):
            d._action_jump_pr_tab()
        self.assertEqual(titles, ["Show which PR?"])
        self.assert_on_pr(d, self.P1)
        d = self.linked_jobs_dash(self.P1, self.P2)
        d.cursor = 0
        with mock.patch.object(d, "_fuzzy_pick", return_value=None):
            d._action_jump_pr_tab()
        self.assertEqual(d.tab, dash.TAB_JOBS)
        self.assertEqual(d.flash_msg, "")

    def test_jump_bounces_back_when_pr_not_listed(self):
        d = self.linked_jobs_dash(self.P2)
        d.cursor = 0
        d._action_jump_pr_tab()
        self.assertEqual(d.tab, dash.TAB_JOBS)
        self.assertEqual(d.rows[d.cursor]["id"], "jobaaaa1")
        self.assertIn("isn't in the PRs tab", d.flash_msg)

    def test_jump_no_prs(self):
        d = self.linked_jobs_dash()
        d.cursor = 0
        d._action_jump_pr_tab()
        self.assertEqual(d.tab, dash.TAB_JOBS)
        self.assertIn("No PR here", d.flash_msg)

    def test_scan_poll_adopts_result(self):
        d = make_dash(dash.TAB_JOBS)
        d._rebuild_rows()
        d._pr_scan_result = {
            "jobaaaa1": {"path": "p", "offset": 1, "urls": [self.P1]}
        }
        self.assertTrue(d._poll_pr_link_scan())
        self.assertEqual(d.pr_links_by_job, {"jobaaaa1": [self.P1]})
        self.assertEqual(
            dash.load_pr_links_cache()["jobaaaa1"]["urls"], [self.P1]
        )


if __name__ == "__main__":
    unittest.main()
