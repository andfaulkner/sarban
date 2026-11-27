#!/usr/bin/env python3
"""Link sources, Jira bridge, Devin db scan, cache v2 and abbreviation
overrides for PR <-> job links in sb-agents-dash.

Run directly:  python3 tests/sb-agents/test_dash_pr_links_sources.py
"""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_dash_pr_links as base

dash = base.dash
url, job, pr_item, KNOWN = base.url, base.job, base.pr_item, base.KNOWN

_tmp_dir = tempfile.TemporaryDirectory()
_env_patch = mock.patch.dict(os.environ, {
    "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp_dir.name) / "pr-links.json"),
    "SB_AGENTS_PRS_CACHE": str(Path(_tmp_dir.name) / "prs.json"),
    "SB_AGENTS_REPO_ABBREVS": str(Path(_tmp_dir.name) / "abbrevs.json"),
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


def jira_pr(repo, n, title, **kw):
    return pr_item(repo, n, title, **kw)


def prs_of(*items):
    return {"mine": list(items), "assigned": [], "review": [], "involves": []}


class SourceTests(unittest.TestCase):
    def test_priority(self):
        u = url("my-core", 5)
        j = job("j", name="Review my-core#5")
        got = dash.job_pr_links(
            j, {"prLinks": [u]}, [u], KNOWN, {u: {}}
        )
        self.assertEqual(got, {u: "manual"})
        got = dash.job_pr_links(j, {}, [u], KNOWN, {u: {}})
        self.assertEqual(got, {u: "name"})
        got = dash.job_pr_links(job("j"), {}, [u], KNOWN, {u: {}})
        self.assertEqual(got, {u: "transcript"})
        got = dash.job_pr_links(job("j"), {}, [], KNOWN, {u: {}})
        self.assertEqual(got, {u: "jira"})

    def test_unlinks_drop_jira_not_manual(self):
        u = url("my-core", 5)
        j = job("j")
        self.assertEqual(
            dash.job_pr_links(j, {"prUnlinks": [u]}, [], KNOWN, {u: {}}), {}
        )
        self.assertEqual(
            dash.job_pr_links(
                j, {"prLinks": [u], "prUnlinks": [u]}, [], KNOWN, {u: {}}
            ), {u: "manual"},
        )

    def test_at_least(self):
        urls = ["m", "n", "t", "j"]
        src = {"m": "manual", "n": "name", "t": "transcript", "j": "jira"}
        self.assertEqual(dash.pr_links_at_least(urls, src, "any"), urls)
        self.assertEqual(dash.pr_links_at_least(urls, src, "medium"), ["m", "n", "t"])
        self.assertEqual(dash.pr_links_at_least(urls, src, "certain"), ["m", "n"])

    def test_glyphs(self):
        ab = {"my-frontend": "MF"}
        u = url("my-frontend", 234)
        self.assertEqual(dash.pr_short_label(u, ab), "MF#234")
        self.assertEqual(dash.pr_short_label(u, ab, "manual"), "MF#234")
        self.assertEqual(dash.pr_short_label(u, ab, "transcript"), "MF#234~")
        self.assertEqual(dash.pr_short_label(u, ab, "jira"), "MF#234?")
        urls = [u, url("my-frontend", 1)]
        self.assertEqual(
            dash.format_job_prs(urls, ab, {u: "jira"}), "MF#234?, MF#1"
        )

    def test_min_confidence_in_enrich(self):
        u1, u2 = url("my-frontend", 1), url("my-frontend", 2)
        sources = {"a": {u1: "name", u2: "jira"}}
        args = ({}, set())
        e = dash.enrich_job(job("a"), *args, pr_links={"a": [u1, u2]},
                            pr_abbrevs={"my-frontend": "MF"}, pr_sources=sources)
        self.assertEqual(e["prs_text"], "MF#1, MF#2?")
        e = dash.enrich_job(job("a"), *args, pr_links={"a": [u1, u2]},
                            pr_abbrevs={"my-frontend": "MF"}, pr_sources=sources,
                            pr_min="medium")
        self.assertEqual(e["prs"], [u1])

    def test_accordion_rows_carry_source(self):
        u = url("my-backend", 1)
        by_id = {"a": base.enriched("a", "alpha"), "b": base.enriched("b", "beta")}
        rows = dash.build_pr_rows(
            prs_of(pr_item("my-backend", 1)), job_links={u: ["a", "b"]},
            jobs_by_id=by_id, expanded_prs={u},
            job_sources={"a": {u: "jira"}, "b": {u: "transcript"}},
        )
        kids = {r["job_id"]: r for r in rows if r["kind"] == dash.ROW_PR_JOB}
        self.assertEqual(kids["a"]["source"], "jira")
        self.assertIn("?suggested", dash.pr_job_row_parts(kids["a"], 120)[2])
        self.assertIn("~transcript", dash.pr_job_row_parts(kids["b"], 120)[2])
        plain = {**kids["a"], "source": "name"}
        self.assertNotIn("suggested", dash.pr_job_row_parts(plain, 120)[2])


class JiraBridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def repo_dir(self, name, head):
        d = self.dir / name
        (d / ".git").mkdir(parents=True)
        (d / ".git" / "HEAD").write_text(head)
        return d

    def test_branch_of_cwd(self):
        d = self.repo_dir("r", "ref: refs/heads/feature/PROJ-123-x\n")
        self.assertEqual(dash.branch_of_cwd(str(d)), "feature/PROJ-123-x")
        det = self.repo_dir("det", "0123abcd\n")
        self.assertEqual(dash.branch_of_cwd(str(det)), "")
        self.assertEqual(dash.branch_of_cwd(str(self.dir / "none")), "")
        self.assertEqual(dash.branch_of_cwd(""), "")

    def test_worktree_git_file(self):
        gitdir = self.dir / "main" / ".git" / "worktrees" / "wt"
        gitdir.mkdir(parents=True)
        (gitdir / "HEAD").write_text("ref: refs/heads/fix/ABC-9-y\n")
        wt = self.dir / "wt"
        wt.mkdir()
        (wt / ".git").write_text(f"gitdir: {gitdir}\n")
        self.assertEqual(dash.branch_of_cwd(str(wt)), "fix/ABC-9-y")
        rel = self.dir / "rel"
        rel.mkdir()
        (rel / "gd").mkdir()
        (rel / "gd" / "HEAD").write_text("ref: refs/heads/b/ABC-1\n")
        (rel / ".git").write_text("gitdir: gd\n")
        self.assertEqual(dash.branch_of_cwd(str(rel)), "b/ABC-1")

    def links(self, jobs, prs, sidecar=None):
        known = dash.known_repos_from_prs(prs)
        return dash.pr_links_map(jobs, sidecar or {}, {}, known, prs)

    def test_name_key_matches_title(self):
        prs = prs_of(jira_pr("my-backend", 1, "PROJ-77: fix thing"),
                     jira_pr("my-backend", 2, "unrelated"))
        by_job, by_pr, sources = self.links(
            [job("a", name="[C] PROJ-77 work", cwd=str(self.dir))], prs
        )
        self.assertEqual(by_job, {"a": [url("my-backend", 1)]})
        self.assertEqual(sources["a"], {url("my-backend", 1): "jira"})

    def test_branch_key_and_head_ref(self):
        d = self.repo_dir("w", "ref: refs/heads/feature/PROJ-123-x\n")
        prs = prs_of(jira_pr("my-backend", 1, "no key", head_ref="feat/PROJ-123-z"),
                     jira_pr("my-backend", 2, "other PROJ-124"))
        by_job, _, _ = self.links([job("a", name="plain", cwd=str(d))], prs)
        self.assertEqual(by_job, {"a": [url("my-backend", 1)]})

    def test_repo_restriction_by_cwd_basename(self):
        d = self.dir / "my-core"
        d.mkdir()
        prs = prs_of(jira_pr("my-backend", 1, "PROJ-5 a"), jira_pr("my-core", 2, "PROJ-5 b"))
        by_job, _, _ = self.links([job("a", name="PROJ-5", cwd=str(d))], prs)
        self.assertEqual(by_job, {"a": [url("my-core", 2)]})
        other = self.dir / "elsewhere"
        other.mkdir()
        by_job, _, _ = self.links([job("a", name="PROJ-5", cwd=str(other))], prs)
        self.assertEqual(set(by_job["a"]), {url("my-backend", 1), url("my-core", 2)})

    def test_no_keys_no_link_and_higher_source_wins(self):
        prs = prs_of(jira_pr("my-backend", 1, "PROJ-5 a"))
        by_job, _, _ = self.links([job("a", name="nothing here")], prs)
        self.assertEqual(by_job, {})
        _, _, sources = self.links(
            [job("a", name="PROJ-5")], prs, {"a": {"prLinks": [url("my-backend", 1)]}}
        )
        self.assertEqual(sources["a"], {url("my-backend", 1): "manual"})

    def test_issues_ignored(self):
        prs = prs_of(jira_pr("my-backend", 1, "PROJ-5 a", is_issue=True))
        by_job, _, _ = self.links([job("a", name="PROJ-5")], prs)
        self.assertEqual(by_job, {})

    def test_confirm_lands_in_pr_links(self):
        u = url("my-backend", 1)
        self.assertEqual(
            dash.toggle_pr_link({}, u, True, suggested=True), {"prLinks": [u]}
        )
        self.assertEqual(
            dash.toggle_pr_link({"prUnlinks": [u]}, u, True, suggested=True),
            {"prLinks": [u]},
        )
        self.assertEqual(
            dash.toggle_pr_link({"prLinks": [u]}, u, True, suggested=True),
            {"prUnlinks": [u]},
        )


def _make_db(path, rows):
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE message_nodes (row_id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " session_id TEXT NOT NULL, node_id INTEGER NOT NULL,"
        " parent_node_id INTEGER, chat_message TEXT NOT NULL,"
        " created_at INTEGER NOT NULL, metadata TEXT,"
        " UNIQUE(session_id, node_id))"
    )
    con.executemany(
        "INSERT INTO message_nodes (session_id, node_id, parent_node_id,"
        " chat_message, created_at) VALUES (?, ?, NULL, ?, 0)",
        [(s, n, json.dumps(m)) for s, n, m in rows],
    )
    con.commit()
    con.close()


class DevinDbScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.db = str(self.dir / "sessions.db")

    def test_roles_and_tool_calls(self):
        u1, u2, u3, u4 = (url("r", n) for n in range(1, 5))
        _make_db(self.db, [
            ("s", 1, {"role": "user", "content": f"see {u1}"}),
            ("s", 2, {"role": "assistant", "content": "ok", "tool_calls": [
                {"name": "exec", "arguments": {"command": f"gh pr view {u2}"}}]}),
            ("s", 3, {"role": "tool", "content": f"output {u3}"}),
            ("s", 4, {"role": "system", "content": u3}),
            ("other", 1, {"role": "user", "content": u4}),
        ])
        urls, last = dash.scan_devin_db_pr_urls("s", 0, self.db)
        self.assertEqual(urls, [u1, u2])
        self.assertEqual(last, 4)

    def test_incremental(self):
        u1, u2 = url("r", 1), url("r", 2)
        _make_db(self.db, [("s", 1, {"role": "user", "content": u1})])
        urls, last = dash.scan_devin_db_pr_urls("s", 0, self.db)
        self.assertEqual((urls, last), ([u1], 1))
        con = sqlite3.connect(self.db)
        con.execute(
            "INSERT INTO message_nodes (session_id, node_id, chat_message,"
            " created_at) VALUES ('s', 2, ?, 0)",
            (json.dumps({"role": "assistant", "content": u2}),),
        )
        con.commit()
        con.close()
        urls, last2 = dash.scan_devin_db_pr_urls("s", last, self.db)
        self.assertEqual((urls, last2), ([u2], 2))
        self.assertEqual(dash.scan_devin_db_pr_urls("s", last2, self.db), ([], 2))

    def test_build_scan_uses_db_then_falls_back_to_atif(self):
        u1, u2 = url("r", 1), url("r", 2)
        _make_db(self.db, [("sess", 1, {"role": "user", "content": u1})])
        devin_job = job("sess", backend="devin", sessionId="sess")
        real = dash.scan_devin_db_pr_urls
        with mock.patch.object(
            dash, "scan_devin_db_pr_urls",
            lambda sid, off: real(sid, off, self.db),
        ):
            out = dash.build_pr_link_scan([devin_job], {})
        self.assertEqual(
            out["sess"], {"path": "db:sess", "offset": 1, "urls": [u1]}
        )
        atif = self.dir / "sess.json"
        atif.write_text(json.dumps({"steps": [
            {"source": "agent", "message": f"opened {u2}"}]}))
        missing = str(self.dir / "missing.db")
        with mock.patch.object(
            dash, "scan_devin_db_pr_urls",
            lambda sid, off: real(sid, off, missing),
        ), mock.patch.object(
            dash, "find_devin_transcript", lambda sid: str(atif)
        ):
            out2 = dash.build_pr_link_scan([devin_job], out)
        self.assertEqual(out2["sess"]["path"], str(atif))
        self.assertEqual(out2["sess"]["urls"], [u1, u2])
        # Devin rewrites the transcript wholesale; a rewrite that lands on
        # the same byte length must still surface the PR it added.
        u3 = url("r", 3)
        before = atif.stat().st_size
        atif.write_text(json.dumps({"steps": [
            {"source": "agent", "message": f"opened {u3}"}]}))
        self.assertEqual(atif.stat().st_size, before)
        with mock.patch.object(
            dash, "scan_devin_db_pr_urls",
            lambda sid, off: real(sid, off, missing),
        ), mock.patch.object(
            dash, "find_devin_transcript", lambda sid: str(atif)
        ):
            out3 = dash.build_pr_link_scan([devin_job], out2)
        self.assertEqual(out3["sess"]["urls"], [u1, u2, u3])


class CacheV2Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "c.json"

    def test_v1_migrates_into_scan(self):
        entry = {"path": "p", "offset": 2, "urls": ["u"]}
        self.path.write_text(json.dumps({"j": entry}))
        self.assertEqual(dash.load_pr_links_cache(self.path), {"j": entry})
        data = dash.load_pr_links_data(self.path)
        self.assertEqual(data["links"], {})
        self.assertEqual(data["abbrevs"], {})

    def test_v2_roundtrip(self):
        scan = {"j": {"path": "p", "offset": 2, "urls": ["u"]}}
        links = {"j": [{"url": "u", "source": "name"}]}
        abbrevs = {"my-frontend": "MF"}
        dash.save_pr_links_cache(scan, links, abbrevs, path=self.path)
        raw = json.loads(self.path.read_text())
        self.assertEqual(raw["version"], 2)
        self.assertEqual(
            dash.load_pr_links_data(self.path),
            {"scan": scan, "links": links, "abbrevs": abbrevs,
             "abbrevs_prev": {}},
        )

    def test_recompute_persists_links_and_abbrevs(self):
        d = base.make_dash(dash.TAB_JOBS)
        d.sidecar["jobaaaa1"] = {"prLinks": [url("my-frontend", 3)]}
        with mock.patch.dict(os.environ, {
            "SB_AGENTS_PR_LINKS_CACHE": str(self.path)
        }):
            d._recompute_pr_links()
        data = dash.load_pr_links_data(self.path)
        self.assertEqual(
            data["links"],
            {"jobaaaa1": [{"url": url("my-frontend", 3), "source": "manual"}]},
        )
        self.assertEqual(data["abbrevs"]["my-frontend"], "MF")


class AbbrevOverrideTests(unittest.TestCase):
    def test_override_verbatim_and_excluded_from_growth(self):
        out = dash.repo_abbrevs(
            {"my-core", "my-common"}, {"my-core": "CORE"}
        )
        self.assertEqual(out["my-core"], "CORE")
        self.assertEqual(out["my-common"], "MC")

    def test_others_grow_past_an_override(self):
        out = dash.repo_abbrevs({"my-frontend", "x"}, {"x": "MF"})
        self.assertEqual(out["x"], "MF")
        self.assertNotEqual(out["my-frontend"], "MF")
        self.assertTrue(out["my-frontend"].startswith("MF"))

    def test_override_for_unknown_repo_ignored_and_file_roundtrip(self):
        self.assertEqual(dash.repo_abbrevs({"a"}, {"zzz": "Q"}), {"a": "A"})
        path = Path(_tmp_dir.name) / "ov.json"
        dash.save_repo_abbrev_overrides({"my-backend": "BE", "e": ""}, path)
        self.assertEqual(
            dash.load_repo_abbrev_overrides(path), {"my-backend": "BE"}
        )
        self.assertEqual(
            dash.load_repo_abbrev_overrides(Path(_tmp_dir.name) / "none"), {}
        )

    def test_overrides_thread_into_links(self):
        u = url("my-frontend", 3)
        _, _, abbrevs, _ = dash.pr_links_and_abbrevs(
            [job("a")], {"a": {"prLinks": [u]}}, {}, {}, {"my-frontend": "FOL"}
        )
        self.assertEqual(abbrevs["my-frontend"], "FOL")


class DashboardConfirmTests(unittest.TestCase):
    P1 = url("my-backend", 1)

    def test_l_confirms_jira_suggestion_then_unlinks(self):
        d = base.make_dash(dash.TAB_JOBS)
        d.prs = prs_of(jira_pr("my-backend", 1, "PROJ-9 thing"))
        d.jobs = [job("jobaaaa1", "PROJ-9 work")]
        d._recompute_pr_links()
        d._rebuild_rows = lambda: None
        self.assertEqual(d.pr_link_sources["jobaaaa1"], {self.P1: "jira"})
        d.rows = [r for r in dash.prepare_rows(d.jobs, {}, set()) if r["kind"] == dash.ROW_JOB]
        d.cursor = 0
        picks = []
        with mock.patch.object(
            d, "_pick_pr",
            lambda t, c, linked, suggested=(): picks.append(set(suggested)) or self.P1,
        ):
            d._action_link_pr()
            self.assertEqual(picks[0], {self.P1})
            self.assertIn("Confirmed 1 job(s)", d.flash_msg)
            self.assertEqual(
                json.loads(d.sidecar_path.read_text()),
                {"jobaaaa1": {"prLinks": [self.P1]}},
            )
            self.assertEqual(d.pr_link_sources["jobaaaa1"], {self.P1: "manual"})
            d._action_link_pr()
        self.assertIn("Unlinked 1", d.flash_msg)
        self.assertEqual(
            json.loads(d.sidecar_path.read_text()),
            {"jobaaaa1": {"prUnlinks": [self.P1]}},
        )
        self.assertEqual(d.pr_links_by_job, {})


if __name__ == "__main__":
    unittest.main()
