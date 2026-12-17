#!/usr/bin/env python3
"""Unit tests for the Jira tab's jobs/PRs bridge (links, badges, implement, link, jump).

Never launches a real `claude` / `devin`, never touches the network or `open`.

Run directly:  python3 tests/sb-agents/test_dash_jira_links.py
"""

import curses
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fake_jira  # noqa: E402
import test_dash_jira as base  # noqa: E402
import test_dash_jira_modal as modal  # noqa: E402

dash = base.dash
_jira = base._jira
_helper = dash._helper

FRONTEND = "https://github.com/my-org/my-frontend/pull/234"
CORE = "https://github.com/my-org/my-core/pull/7"
ENTER, ESC = 10, 27

_tmp = tempfile.TemporaryDirectory()
_patches = [
    mock.patch.dict(os.environ, {
        "SB_AGENTS_PR_LINKS_CACHE": str(Path(_tmp.name) / "pr-links.json"),
        "SB_AGENTS_REPO_ABBREVS": str(Path(_tmp.name) / "abbrevs.json"),
        "SB_AGENTS_PROMPT_HISTORY": str(Path(_tmp.name) / "prompt-history.json"),
    }),
    mock.patch.object(
        dash, "branch_of_cwd",
        side_effect=lambda cwd: "feat/PROJ-3-fix" if cwd == "/tmp/wt-x" else "",
    ),
]


def setUpModule():
    base.setUpModule()
    for patch in _patches:
        patch.start()


def tearDownModule():
    for patch in reversed(_patches):
        patch.stop()
    base.tearDownModule()
    _tmp.cleanup()


def default_issues():
    mk = fake_jira.raw_issue
    return [
        mk("PROJ-1", summary="Ticket alpha", status="Ready for Development"),
        mk("PROJ-2", summary="Ticket beta", status="In Progress"),
        mk("PROJ-3", summary="Ticket gamma", status="In Review"),
        mk("PROJ-4", summary="Ticket delta", status="In Review"),
        mk("PROJ-5", summary="Ticket epsilon", status="In Progress"),
    ]


def job(jid, name, state="done", **kw):
    return {
        "_id": jid, "name": name, "state": state, "backend": "claude",
        "createdAt": "2026-01-01T00:00:00Z", "updatedAt": "2026-01-01T00:00:00Z",
        "sessionId": jid, "cwd": "/tmp", **kw,
    }


def default_jobs():
    return [
        job("jobaaaa1", "[PROJ-2] implement thing", state="working"),
        job("jobbbbb2", "other work", state="blocked", cwd="/tmp/wt-x"),
        job("jobcccc3", "done job"),
    ]


def pr(repo, n, title, **kw):
    return {
        "id": f"https://github.com/my-org/{repo}/pull/{n}",
        "url": f"https://github.com/my-org/{repo}/pull/{n}",
        "repo": f"my-org/{repo}", "repo_short": repo, "number": n,
        "title": title, "author": "al", "is_draft": False, "is_issue": False,
        "created": "2026-01-01T00:00:00Z", "updated": "2026-01-01T00:00:00Z",
        "kind": "mine", **kw,
    }


def default_prs():
    prs = {k: [] for k in dash.PR_KINDS}
    prs["mine"] = [
        pr("my-frontend", 234, "feat: PROJ-2 webhook", ci="SUCCESS",
           review_decision="APPROVED", head_ref="feat/x"),
        pr("my-core", 7, "feat: unrelated", ci="FAILURE", head_ref="feat/PROJ-5-x"),
    ]
    return prs


def make_dash(tab=dash.TAB_JIRA, issues=None, jobs=None, sidecar=None, prs=None):
    d = base.make_dash(issues=default_issues() if issues is None else issues)
    d.__dict__.pop("_rebuild_rows", None)
    d.tab = tab
    d.pin_set, d.current_set, d.mem_map = set(), set(), {}
    d.sidecar_path = d.jobs_dir / "meta.json"
    d.sidecar = json.loads(json.dumps(sidecar or {}))
    d.jobs = default_jobs() if jobs is None else jobs
    d.job_scope = dash.JOB_SCOPE_ALL  # fixture jobs carry made-up cwds
    d.prs = default_prs() if prs is None else prs
    d.pr_link_scan = {}
    d.expanded_prs, d.groups = set(), []
    d.expanded_chains, d.expanded_groups = set(), set()
    d.sort_idx = d.group_idx = 0
    d.jira_error = ""
    d._skills = lambda: []
    d._recompute_pr_links()
    d._rebuild_rows()
    return d


def at(d, key):
    d._jira_select_key(key)
    return d


def line_of(texts, key):
    return next(t for t in texts if key in t and "PROJ" in t)


def issue_dict(**kw):
    return {
        "key": "PROJ-2", "summary": "Ticket beta", "url": "https://jira.test/browse/PROJ-2",
        "status": "In Progress", "priority": "Major", "type": "Task",
        "description": "Do it", **kw,
    }


def job_ids(d):
    return [r["id"] for r in d.rows if r["kind"] == dash.ROW_JOB]


class LinksMapTests(unittest.TestCase):
    def setUp(self):
        self.jobs = [
            {"_id": "m1", "name": "x"},
            {"_id": "n1", "name": "[PROJ-2] foo"},
            {"_id": "i1", "name": "y", "intent": "do PROJ-3 stuff"},
            {"_id": "b1", "name": "z", "cwd": "/w"},
            {"_id": "n2", "name": "[PROJ-8] q"},
            {"_id": "b2", "name": "w", "cwd": "/w"},
            {"_id": "m2", "name": "[PROJ-8] r"},
            {"_id": "k1", "name": "[PROJ-10] only on a job"},
        ]
        self.sidecar = {
            "m1": {"jiraLinks": ["proj-1"]},
            "n2": {"jiraUnlinks": ["PROJ-8"]},
            "b2": {"jiraUnlinks": ["PROJ-4"]},
            "m2": {"jiraLinks": ["PROJ-8"], "jiraUnlinks": ["PROJ-8"]},
        }
        self.prs = {"mine": [
            {"url": "u1", "title": "PROJ-2 a", "head_ref": "feat/PROJ-2-b PROJ-6"},
            {"url": "u2", "title": "none", "head_ref": "x/PROJ-6"},
            {"url": "u1", "title": "PROJ-9 dup", "head_ref": ""},
            {"url": "u3", "is_issue": True, "title": "PROJ-7"},
            {"title": "PROJ-7 no url"},
        ], "assigned": [{"url": "u2", "title": "PROJ-2 again"}]}
        self.links = _jira.jira_links_map(
            self.jobs, self.sidecar, [{"key": "PROJ-1"}, "PROJ-9", {"key": "PROJ-11"}],
            self.prs, branch_of=lambda cwd: "feat/PROJ-4-x" if cwd == "/w" else "",
        )

    def test_job_sources(self):
        jobs = {k: v["jobs"] for k, v in self.links.items()}
        self.assertEqual(jobs["PROJ-1"], [("m1", "manual")])
        self.assertEqual(jobs["PROJ-2"], [("n1", "name")])
        self.assertEqual(jobs["PROJ-3"], [("i1", "name")])
        self.assertEqual(jobs["PROJ-4"], [("b1", "branch")])
        self.assertEqual(jobs["PROJ-10"], [("k1", "name")])

    def test_unlinks_drop_auto_links_but_not_manual(self):
        self.assertEqual(self.links["PROJ-8"]["jobs"], [("m2", "manual")])
        self.assertNotIn("b2", [j for j, _ in self.links["PROJ-4"]["jobs"]])

    def test_pr_sources_dedupe_and_skip_issues(self):
        self.assertEqual(self.links["PROJ-2"]["prs"], [("u1", "title")])
        self.assertEqual(self.links["PROJ-6"]["prs"], [("u1", "head_ref"), ("u2", "head_ref")])
        self.assertNotIn("PROJ-7", self.links)
        self.assertEqual(self.links["PROJ-9"]["prs"], [])

    def test_issue_without_links_has_empty_entry(self):
        self.assertEqual(self.links["PROJ-11"], {"jobs": [], "prs": []})

    def test_default_name_of_reads_meta_then_job(self):
        links = _jira.jira_links_map(
            [{"_id": "a", "name": "[PROJ-1] x"}], {"a": {"name": "[PROJ-2] y"}}, (), {})
        self.assertEqual(set(links), {"PROJ-2"})


class PrCardGlyphTests(unittest.TestCase):
    def test_matrix(self):
        glyph = dash.pr_card_glyph
        self.assertEqual(glyph({"ci": "SUCCESS"}), "✓")
        self.assertEqual(glyph({"ci": "SUCCESS", "review_decision": "APPROVED"}), "✓A")
        self.assertEqual(glyph({"ci": "FAILURE"}), "✗")
        self.assertEqual(glyph({"ci": None, "mergeable": "CONFLICTING"}), "✗")
        self.assertEqual(glyph({"ci": "PENDING"}), "●")
        self.assertEqual(glyph({"review_decision": "CHANGES_REQUESTED"}), "·C")
        self.assertEqual(glyph(None), "⇡")
        self.assertEqual(glyph({"state": "MERGED", "ci": "SUCCESS"}), "⇡")
        self.assertEqual(glyph({"state": "CLOSED"}), "⇡")
        self.assertEqual(glyph({"is_issue": True}), "")


class PromptTests(unittest.TestCase):
    def test_prompt_exact(self):
        self.assertEqual(
            _jira.implement_prompt(issue_dict(), ["MF#234✓A", "MC#7✗"]),
            "[PROJ-2] Implement PROJ-2: Ticket beta\n\n"
            "Jira: https://jira.test/browse/PROJ-2\n"
            "Status: In Progress · Priority: Major · Type: Task\n"
            "Linked PRs: MF#234✓A, MC#7✗\n\n"
            "## Description\nDo it",
        )

    def test_prompt_with_skill_and_empty_bits(self):
        text = _jira.implement_prompt(issue_dict(description=""), [], ["implement-ticket"])
        self.assertTrue(text.startswith("[PROJ-2] /implement-ticket PROJ-2\n\nJira:"))
        self.assertIn("Linked PRs: none", text)
        self.assertTrue(text.endswith("## Description\n(no description)"))

    def test_job_name_capped(self):
        name = _jira.implement_job_name(issue_dict(summary="x" * 200))
        self.assertEqual(len(name), 60)
        self.assertTrue(name.startswith("Implement PROJ-2: x"))


class CardRenderTests(unittest.TestCase):
    def board(self, links):
        issues = [
            _jira.normalize_issue(raw, base_url="https://jira.test")
            for raw in default_issues()
        ]
        board = _jira.build_board(issues, _jira.default_columns_config(), links=links)
        return {c["key"]: c for col in board["columns"] for c in col["cards"]}

    def links(self, jobs=0, blocked=0, working=0, prs=()):
        return {"prs": list(prs), "jobs": jobs, "blocked": blocked, "working": working}

    def test_build_board_attaches_links(self):
        links = {"PROJ-2": self.links(prs=[("MF#234✓A", FRONTEND)])}
        cards = self.board(links)
        self.assertEqual(cards["PROJ-2"]["links"], links["PROJ-2"])
        self.assertIsNone(cards["PROJ-1"]["links"])
        self.assertIsNone(self.board(None)["PROJ-2"]["links"])

    def text(self, card, width):
        group = _jira.Group(card["col"], card["col"], "G", [card], False, (), 0)
        row = _jira.Row("ticket", group, card, 0)
        segs = _jira.row_segments(row, _jira.row_layout(width, 8), False, None, 5)
        return "".join(t for t, _ in segs)

    def test_links_column_label_and_jobs(self):
        cards = self.board({"PROJ-2": self.links(jobs=1, working=1, prs=[("MF#234✓A", FRONTEND)])})
        line = self.text(cards["PROJ-2"], 80)
        self.assertIn("MF#234✓A ⚙1", line)
        self.assertNotIn("⚙1!", line)

    def test_blocked_marker(self):
        cards = self.board({"PROJ-2": self.links(jobs=1, blocked=1)})
        self.assertIn("⚙1!", self.text(cards["PROJ-2"], 80))

    def test_compact_links_keep_the_job_count_and_drop_the_label(self):
        cards = self.board({"PROJ-2": self.links(jobs=1, prs=[("MF#234✓A", FRONTEND)])})
        line = self.text(cards["PROJ-2"], 45)
        self.assertIn("PROJ-2", line)
        self.assertIn("PR✓ ⚙1", line)
        self.assertNotIn("MF#234", line)

    def test_no_per_row_no_pr_marker(self):
        empty = self.links()
        cards = self.board({
            "PROJ-2": empty, "PROJ-3": empty, "PROJ-4": self.links(prs=[("MF#1·", FRONTEND)]),
        })
        for key in ("PROJ-2", "PROJ-3", "PROJ-4"):
            self.assertNotIn("no PR", self.text(cards[key], 80))
        self.assertNotIn("no PR", self.text(self.board(None)["PROJ-3"], 80))

    def test_plain_board(self):
        issues = [
            _jira.normalize_issue(raw, base_url="https://jira.test")
            for raw in default_issues()
        ]
        links = {"PROJ-2": self.links(jobs=1, prs=[("MF#234✓A", FRONTEND)])}
        board = _jira.build_board(issues, _jira.default_columns_config(), links=links)
        groups = [g._replace(folded=False) for g in _jira.build_groups(board, None, 5)]
        text = _jira.format_list_plain(groups, 8, width=100)
        row = next(r for r in text.splitlines() if "PROJ-2 " in r)
        self.assertIn("MF#234✓A ⚙1", row)
        self.assertNotIn("⚙", next(r for r in text.splitlines() if "PROJ-1 " in r))


class DashLinksTests(unittest.TestCase):
    def test_card_links_computed(self):
        d = make_dash()
        links = d.jira_card_links["PROJ-2"]
        self.assertEqual(links["prs"][0], ("MF#234✓A", FRONTEND))
        self.assertEqual((links["jobs"], links["blocked"], links["working"]), (1, 0, 1))
        self.assertEqual(d.jira_card_links["PROJ-3"]["blocked"], 1)
        self.assertEqual(d.jira_card_links["PROJ-5"]["prs"][0][0], "MC#7✗")
        self.assertEqual(d.jira_card_links["PROJ-4"], {"prs": [], "jobs": 0, "blocked": 0, "working": 0})
        self.assertEqual(d.jira_keys_by_job["jobaaaa1"], ["PROJ-2"])
        self.assertEqual(d.jira_keys_by_pr[CORE], ["PROJ-5"])
        self.assertEqual(d.sidecar, {})

    def test_board_shows_badges_without_sidecar(self):
        d = make_dash()
        texts = base.draw_texts(d)
        line = line_of(texts, "PROJ-2")
        self.assertIn("MF#234✓A", line)
        self.assertIn("⚙1", line)
        self.assertIn("⚙1!", line_of(texts, "PROJ-3"))
        self.assertNotIn("no PR", line_of(texts, "PROJ-4"))
        self.assertIn("MC#7✗", line_of(texts, "PROJ-5"))

    def test_expanded_card_draws_links_line(self):
        d = at(make_dash(), "PROJ-2")
        d._handle_jira_key(ord("e"))
        texts = base.draw_texts(d)
        self.assertTrue(any("MF#234✓A ⚙1" in t for t in texts))
        self.assertFalse(any("jobs: 1" in t for t in texts))

    def test_activity_state_feeds_counts(self):
        d = make_dash()
        d.activity_map = {"jobaaaa1": {"level": "idle", "bg_active": 0, "last_output": None,
                                       "alive": True}}
        d._recompute_jira_links()
        self.assertEqual(d.jira_card_links["PROJ-2"]["working"], 1)


class ImplementTests(unittest.TestCase):
    def setUp(self):
        self.d = at(make_dash(), "PROJ-2")
        self.edits, self.launches = [], []
        self.d._edit_and_launch = lambda *a, **k: self.edits.append((a, k))
        self.d._launch_job = lambda *a, **k: self.launches.append((a, k))

    def test_n_single_opens_prefilled_editor(self):
        d = self.d
        d._handle_jira_key(ord("n"))
        (label,), kw = self.edits[0]
        self.assertEqual(label, "Implement PROJ-2 — prompt")
        self.assertTrue(kw["initial"].startswith("[PROJ-2] Implement PROJ-2: Ticket beta"))
        self.assertIn("Linked PRs: MF#234✓A", kw["initial"])
        self.assertEqual(kw["name"], "Implement PROJ-2: Ticket beta")
        self.assertEqual(kw["link_jira_key"], "PROJ-2")

    def editor(self, keys, initial):
        d = self.d
        d._paste_buf = None
        d._ac_expand = True
        d._draw_editor = lambda *a, **k: None
        d._keylog = lambda *a, **k: None
        d._editor_width = lambda: 40
        d._read_escape_seq = lambda: ""
        d._skills = lambda: []
        d._push_kitty_keys = mock.Mock()
        d._pop_kitty_keys = mock.Mock()
        d._flush_keys = mock.Mock()
        d._confirm = mock.Mock(return_value=True)
        it = iter(keys)
        d._getch = lambda: next(it)
        with mock.patch.object(dash.curses, "curs_set"), mock.patch.object(dash.curses, "nonl"), \
                mock.patch.object(dash.curses, "nl"), mock.patch.object(dash.curses, "mousemask"):
            result = dash.Dashboard._edit_text(
                d, "Implement", multiline=True, required=True, confirm_cancel=True,
                complete_slash=True, allow_images=False, initial=initial,
                editor_mode="normal")
        return result

    def test_escape_on_the_untouched_prefilled_prompt_closes_without_confirm(self):
        self.assertIsNone(self.editor([27], "[PROJ-2] Implement PROJ-2"))
        self.d._confirm.assert_not_called()
        self.assertEqual(self.launches, [])

    def test_escape_after_an_edit_still_confirms(self):
        self.assertIsNone(self.editor([ord("x"), 27], "[PROJ-2] Implement PROJ-2"))
        self.d._confirm.assert_called_once()

    def test_skill_changes_first_line(self):
        d = self.d
        d._skills = lambda: ["implement-ticket"]
        d._handle_jira_key(ord("n"))
        self.assertTrue(self.edits[0][1]["initial"].startswith("[PROJ-2] /implement-ticket PROJ-2"))

    def test_launched_flash_is_rewritten(self):
        d = self.d
        d._edit_and_launch = lambda *a, **k: setattr(d, "flash_msg", "Launched: x")
        d._handle_jira_key(ord("n"))
        self.assertEqual(d.flash_msg, "Launched implement job for PROJ-2")

    def test_bulk_confirms_and_launches_each(self):
        d = self.d
        d.selected = {"PROJ-1", "PROJ-2"}
        d._confirm = mock.Mock(return_value=True)
        d._handle_jira_key(ord("n"))
        self.assertEqual(d._confirm.call_args.args[0], "Launch an implement job for 2 ticket(s)?")
        self.assertEqual([a[0] for a, _ in self.launches], ["PROJ-2", "PROJ-1"])
        args, kw = self.launches[0]
        self.assertEqual(args[1], "Implement PROJ-2: Ticket beta")
        self.assertTrue(args[2].startswith("Implement PROJ-2: Ticket beta"))
        self.assertEqual(kw, {"link_jira_key": "PROJ-2", "open_after": False})
        self.assertEqual(d.selected, set())
        self.assertEqual(d.flash_msg, "Launched 2 implement job(s) — see Jobs tab (1)")

    def test_bulk_declined_launches_nothing(self):
        d = self.d
        d.selected = {"PROJ-1", "PROJ-2"}
        d._confirm = mock.Mock(return_value=False)
        d._handle_jira_key(ord("n"))
        self.assertEqual(self.launches, [])
        self.assertEqual(d.selected, {"PROJ-1", "PROJ-2"})

    def test_bulk_stops_on_failure(self):
        d = self.d
        d.selected = {"PROJ-1", "PROJ-2"}
        d._confirm = mock.Mock(return_value=True)
        d._launch_job = lambda *a, **k: (
            self.launches.append((a, k)), setattr(d, "flash_msg", "Launch failed: boom"))
        d._handle_jira_key(ord("n"))
        self.assertEqual(len(self.launches), 1)
        self.assertEqual(d.flash_msg, "Launch failed: boom")

    def test_ghost_only_target_refused(self):
        d = self.d
        d.jira.cache["ghosts"]["PROJ-2"] = {"to": "Bob", "reason": "reassigned"}
        d.jira_ghosts_session.add("PROJ-2")
        d._rebuild_rows()
        d._jira_select_key("PROJ-2")
        d._handle_jira_key(ord("n"))
        self.assertEqual(d.flash_msg, "PROJ-2 left your board")
        self.assertEqual(self.edits, [])

    def test_shift_n_launches_devin_editor(self):
        d = self.d
        with mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"):
            d._handle_jira_key(ord("N"))
        (label,), kw = self.edits[0]
        self.assertEqual(label, "Implement PROJ-2 — Devin prompt")
        self.assertEqual(kw["backend"], "devin")
        self.assertTrue(kw["initial"].startswith("[PROJ-2] Implement PROJ-2:"))

    def test_shift_n_without_devin(self):
        d = self.d
        with mock.patch.object(dash.shutil, "which", return_value=None):
            d._handle_jira_key(ord("N"))
        self.assertEqual(d.flash_msg, "devin CLI not found")
        self.assertEqual(self.edits, [])

    def test_no_card(self):
        d = make_dash(issues=[])
        d._handle_jira_key(ord("n"))
        self.assertEqual(d.flash_msg, "Select a ticket first")


class LaunchTests(unittest.TestCase):
    def test_launch_job_records_manual_jira_link(self):
        d = make_dash()
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._rebuild_rows = mock.Mock()
        d.draw = mock.Mock()
        d._find_new_job = lambda before, name: "newjob01"
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(dash.subprocess, "run", return_value=done) as run, \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            d._launch_job("PROJ-2", "Implement PROJ-2: x", "body", link_jira_key="PROJ-2")
        self.assertEqual(run.call_args.args[0], [
            "claude", "--bg", "--name", "[PROJ-2] Implement PROJ-2: x", "body"])
        on_disk = json.loads(d.sidecar_path.read_text())
        meta = on_disk["newjob01"]
        self.assertEqual(meta["category"], "PROJ-2")
        self.assertEqual(meta["jiraLinks"], ["PROJ-2"])
        self.assertIn("opened_at", meta)

    def _launch_seen(self, run_result):
        d = make_dash()
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._rebuild_rows = mock.Mock()
        d.draw = mock.Mock()
        d._find_new_job = lambda before, name: None
        seen = {}

        def fake_run(*a, **k):
            seen["pending"] = [j for j in d.jobs if j.get("_pending")]
            seen["drawn"] = d.draw.called
            if isinstance(run_result, Exception):
                raise run_result
            return run_result

        with mock.patch.object(dash.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            d._launch_job("FIX", "go", "body")
        return d, seen

    def test_launch_job_shows_placeholder_while_blocking(self):
        for result in (subprocess.CompletedProcess([], 0, "", ""),
                       subprocess.CompletedProcess([], 1, "", "boom"),
                       FileNotFoundError("nope")):
            d, seen = self._launch_seen(result)
            (ph,) = seen["pending"]
            self.assertEqual((ph["backend"], ph["name"]), ("claude", "[FIX] go"))
            self.assertTrue(seen["drawn"])
            d._select_by_id.assert_any_call(ph["_id"])
            self.assertFalse(any(j.get("_pending") for j in d.jobs))

    def test_launch_job_does_not_duplicate_link(self):
        d = make_dash(sidecar={"newjob01": {"jiraLinks": ["PROJ-2"]}})
        d.reload = mock.Mock()
        d._select_by_id = mock.Mock()
        d._rebuild_rows = mock.Mock()
        d.draw = mock.Mock()
        d._find_new_job = lambda before, name: "newjob01"
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(dash.subprocess, "run", return_value=done), \
                mock.patch.object(dash, "prompt_with_attachments",
                                  side_effect=lambda p: (p, [])), \
                mock.patch.object(dash._helper, "dir_trusted", return_value=True):
            d._launch_job("", "x", "body", link_jira_key="PROJ-2")
        self.assertEqual(d.sidecar["newjob01"]["jiraLinks"], ["PROJ-2"])

    def test_edit_and_launch_forwards_key_and_strips_prefix(self):
        d = make_dash()
        d._group_id_at_cursor = lambda: None
        d._edit_text = lambda *a, **k: "[PROJ-2] Implement PROJ-2: x\n\nbody"
        d._launch_job = mock.Mock()
        with mock.patch.object(dash, "record_prompt_history"):
            d._edit_and_launch("L", link_jira_key="PROJ-2")
        d._launch_job.assert_called_once_with(
            "PROJ-2", "Implement PROJ-2: x", "Implement PROJ-2: x\n\nbody",
            group_id=None, link_pr_url=None, link_jira_key="PROJ-2", model="", effort="", mode="")


class LinkJobTests(unittest.TestCase):
    def setUp(self):
        self.d = at(make_dash(), "PROJ-2")
        self.picks = []
        self.choice = "jobcccc3"

        def pick(title, candidates, linked_ids):
            self.picks.append((title, [c["id"] for c in candidates], set(linked_ids)))
            return self.choice

        self.d._pick_job = pick

    def test_link_then_unlink_manual(self):
        d = self.d
        d._handle_jira_key(ord("L"))
        self.assertEqual(d.sidecar["jobcccc3"], {"jiraLinks": ["PROJ-2"]})
        self.assertIn(("jobcccc3", "manual"), d.jira_links["PROJ-2"]["jobs"])
        self.assertEqual(d.jira_card_links["PROJ-2"]["jobs"], 2)
        self.assertEqual(d.flash_msg, "Linked done job → PROJ-2")
        self.assertEqual(json.loads(d.sidecar_path.read_text()), d.sidecar)
        d._handle_jira_key(ord("L"))
        self.assertNotIn("jobcccc3", d.sidecar)
        self.assertNotIn("jobcccc3", [j for j, _ in d.jira_links["PROJ-2"]["jobs"]])
        self.assertEqual(d.flash_msg, "Unlinked done job from PROJ-2")

    def test_picker_marks_already_linked(self):
        d = self.d
        d._handle_jira_key(ord("L"))
        title, ids, linked = self.picks[0]
        self.assertEqual(title, "Link a job to PROJ-2")
        self.assertIn("jobaaaa1", linked)
        self.assertEqual(set(ids), {"jobaaaa1", "jobbbbb2", "jobcccc3"})

    def test_unlinking_auto_linked_job_remembers_it(self):
        d = self.d
        self.choice = "jobaaaa1"
        d._handle_jira_key(ord("L"))
        self.assertEqual(d.sidecar["jobaaaa1"], {"jiraUnlinks": ["PROJ-2"]})
        self.assertNotIn("jobaaaa1", [j for j, _ in d.jira_links["PROJ-2"]["jobs"]])
        self.assertEqual(d.jira_card_links["PROJ-2"]["jobs"], 0)
        self.assertEqual(d.flash_msg, "Unlinked [PROJ-2] implement thing from PROJ-2")
        d._handle_jira_key(ord("L"))
        self.assertNotIn("jobaaaa1", d.sidecar)
        self.assertIn(("jobaaaa1", "name"), d.jira_links["PROJ-2"]["jobs"])

    def test_selection_toggles_every_key_with_one_picker(self):
        d = self.d
        d.selected = {"PROJ-1", "PROJ-2"}
        d._handle_jira_key(ord("L"))
        self.assertEqual(len(self.picks), 1)
        self.assertEqual(self.picks[0][0], "Link a job to 2 tickets")
        self.assertEqual(d.sidecar["jobcccc3"], {"jiraLinks": ["PROJ-2", "PROJ-1"]})
        self.assertEqual(d.flash_msg, "Linked done job → 2 tickets")

    def test_cancelled_picker_writes_nothing(self):
        d = self.d
        self.choice = None
        d._handle_jira_key(ord("L"))
        self.assertEqual(d.sidecar, {})
        self.assertFalse(d.sidecar_path.exists())

    def test_cursor_survives_rebuild(self):
        d = self.d
        d._handle_jira_key(ord("L"))
        self.assertEqual(d._jira_cursor_key(), "PROJ-2")

    def test_no_ticket(self):
        d = make_dash(issues=[])
        d._handle_jira_key(ord("L"))
        self.assertEqual(d.flash_msg, "Select a ticket first")


class OpenPrsTests(unittest.TestCase):
    def test_opens_linked_prs(self):
        d = at(make_dash(), "PROJ-2")
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._handle_jira_key(ord("P"))
        opener.assert_called_once_with([FRONTEND])
        self.assertEqual(d.flash_msg, "Opened 1 PR(s) in browser")

    def test_none_linked(self):
        d = at(make_dash(), "PROJ-1")
        with mock.patch.object(dash, "open_urls") as opener:
            d._handle_jira_key(ord("P"))
        opener.assert_not_called()
        self.assertEqual(d.flash_msg, "No PRs linked to PROJ-1")
        d.selected = {"PROJ-1", "PROJ-4"}
        d._handle_jira_key(ord("P"))
        self.assertEqual(d.flash_msg, "No PRs linked to 2 tickets")

    def test_selection_dedupes_urls(self):
        prs = default_prs()
        prs["mine"][0]["title"] = "PROJ-2 and PROJ-5"
        d = make_dash(prs=prs)
        d.selected = {"PROJ-2", "PROJ-5"}
        with mock.patch.object(dash, "open_urls", return_value=2) as opener:
            d._handle_jira_key(ord("P"))
        opener.assert_called_once_with([FRONTEND, CORE])


class JiraFixLoopTests(unittest.TestCase):
    def setUp(self):
        self.d = at(make_dash(), "PROJ-2")
        d = self.d
        d._skills = lambda: ["fix-pr-loop"]
        self.edited = []
        d._edit_and_launch = lambda *a, **k: self.edited.append((a, k))
        for p in (
            mock.patch.object(dash._helper, "load_categories", return_value=["FIX"]),
            mock.patch.object(dash.shutil, "which", return_value="/usr/bin/devin"),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_no_card(self):
        self.d._jira_cursor_card = lambda: None
        self.d._action_jira_fix_loop()
        self.assertEqual(self.d.flash_msg, "Select a ticket first")

    def test_no_linked_prs(self):
        d = at(self.d, "PROJ-1")
        d._handle_jira_key(ord("U"))
        self.assertEqual(d.flash_msg, "No PRs linked to PROJ-1")
        self.assertEqual(self.edited, [])

    def test_one_pr_launches_claude(self):
        self.d._handle_jira_key(ord("U"))
        (label,), kw = self.edited[0]
        self.assertEqual(kw["backend"], "claude")
        self.assertEqual(kw["initial"], f"[FIX] /fix-pr-loop {FRONTEND}")
        self.assertTrue(kw["name"].startswith("Fix-loop"))
        self.assertEqual(kw["link_pr_url"], FRONTEND)
        self.assertEqual(kw["link_jira_key"], "PROJ-2")

    def test_devin_variant(self):
        self.d._action_jira_fix_loop(devin=True)
        self.assertEqual(self.edited[0][1]["backend"], "devin")

    def test_several_prs_use_picker(self):
        prs = default_prs()
        prs["mine"][0]["title"] = "PROJ-2 and PROJ-5"
        d = at(make_dash(prs=prs), "PROJ-2")
        d._skills = lambda: ["fix-pr-loop"]
        d._edit_and_launch = lambda *a, **k: self.edited.append((a, k))
        d.selected = set()
        d.jira_links["PROJ-2"]["prs"] = [(FRONTEND, "a"), (CORE, "b")]
        pick = mock.Mock(side_effect=lambda title, items, **k: items[1])
        d._fuzzy_pick = pick
        d._action_jira_fix_loop()
        pick.assert_called_once()
        self.assertEqual(self.edited[0][1]["link_pr_url"], CORE)
        self.edited.clear()
        d._fuzzy_pick = lambda *a, **k: None
        d._action_jira_fix_loop()
        self.assertEqual(self.edited, [])

    def test_menu_entries(self):
        es = dash.jira_action_entries({"key": "PROJ-1"}, 0)
        fl = [e for e in es if e[2] == "_action_jira_fix_loop"]
        self.assertEqual([e[3] for e in fl], [(), (True,)])
        self.assertEqual(fl[0][1], "U")


class JumpTests(unittest.TestCase):
    def test_jump_filters_jobs_and_returns(self):
        d = at(make_dash(), "PROJ-5")
        d._jira_select_key("PROJ-2")
        cursor = d.jira_cursor
        d._handle_jira_key(ord("J"))
        self.assertEqual(d.tab, dash.TAB_JOBS)
        self.assertEqual(d.search, "jira:PROJ-2")
        self.assertEqual(job_ids(d), ["jobaaaa1"])
        self.assertEqual(d.flash_msg, "Jobs tab filtered to jira:PROJ-2")
        d._handle_key(ord("3"))
        self.assertEqual(d.tab, dash.TAB_JIRA)
        self.assertEqual(d.jira_cursor, cursor)

    def test_no_ticket(self):
        d = make_dash(issues=[])
        d._handle_jira_key(ord("J"))
        self.assertEqual(d.flash_msg, "Select a ticket first")
        self.assertEqual(d.tab, dash.TAB_JIRA)


class JobsTokenTests(unittest.TestCase):
    def ids(self, query):
        d = make_dash(tab=dash.TAB_JOBS)
        rows = dash.prepare_rows(
            d.jobs, d.sidecar, set(), filter_query=query, jira_keys=d.jira_keys_by_job)
        return [r["id"] for r in rows if r["kind"] == dash.ROW_JOB]

    def test_prefix_registered(self):
        self.assertIn("jira", dash.FILTER_TOKEN_PREFIXES)
        self.assertEqual(dash.parse_filter_query("jira:PROJ-2 x"), ({"jira": ["PROJ-2"]}, "x"))

    def test_tokens(self):
        self.assertEqual(self.ids("jira:PROJ-2"), ["jobaaaa1"])
        self.assertEqual(self.ids("jira:proj-2"), ["jobaaaa1"])
        self.assertEqual(sorted(self.ids("jira:any")), ["jobaaaa1", "jobbbbb2"])
        self.assertEqual(self.ids("jira:none"), ["jobcccc3"])
        self.assertEqual(sorted(self.ids("jira:PROJ")), ["jobaaaa1", "jobbbbb2"])
        self.assertEqual(self.ids("jira:PROJ other"), ["jobbbbb2"])
        self.assertEqual(self.ids("jira:PROJ-3"), ["jobbbbb2"])

    def test_free_text_matches_keys(self):
        self.assertEqual(self.ids("PROJ-3"), ["jobbbbb2"])

    def test_matcher_edges(self):
        match = dash.job_matches_jira_token
        self.assertTrue(match("", []))
        self.assertTrue(match("none", []))
        self.assertFalse(match("any", []))
        self.assertFalse(match("PROJ-1", ["PROJ-12"]))
        self.assertTrue(match("PROJ-1", ["PROJ-1", "X-2"]))
        self.assertTrue(match("PROJ", ["PROJ-12"]))
        self.assertFalse(match("PAY", ["PROJ-12"]))
        self.assertTrue(match("-12", ["PROJ-12"]))
        self.assertTrue(match("12", ["PROJ-12"]))
        self.assertFalse(match("PROJ", []))


class PrsTabFilterTests(unittest.TestCase):
    def test_build_pr_rows_matches_head_ref_key(self):
        d = make_dash(tab=dash.TAB_PRS)
        rows = dash.build_pr_rows(d.prs, "PROJ-5", jira_keys=d.jira_keys_by_pr)
        self.assertEqual([r["url"] for r in rows if r["kind"] == dash.ROW_PR], [CORE])
        rows = dash.build_pr_rows(d.prs, "PROJ-5")
        self.assertEqual([r for r in rows if r["kind"] == dash.ROW_PR], [])

    def test_dash_level_search(self):
        d = make_dash(tab=dash.TAB_PRS)
        d.search = "PROJ-5"
        d._rebuild_rows()
        urls = [r["url"] for r in d.rows if r["kind"] == dash.ROW_PR]
        self.assertIn(CORE, urls)
        self.assertNotIn(FRONTEND, urls)


class ModalTests(unittest.TestCase):
    def open_modal(self, d, keys):
        return modal.play(d, keys, lambda: d._action_jira_modal())

    def test_links_row_and_header(self):
        d = at(make_dash(), "PROJ-2")
        frames = self.open_modal(d, [ESC])
        text = modal.text_of(frames[0])
        self.assertIn("MF#234✓A", modal.row_with(frames[0], "PROJ-2"))
        self.assertIn("Links", text)
        links_row = modal.row_with(frames[0], "Links")
        self.assertIn("MF#234✓A", links_row)
        self.assertIn("jobs: 1 · 1 working", links_row)

    def test_rows_expose_links_field_with_pr_hit(self):
        d = at(make_dash(), "PROJ-2")
        descs = _jira.editable_fields(fake_jira.default_editmeta())
        rows = d._jira_modal_rows(
            "PROJ-2", d.jira.cache["issues"]["PROJ-2"], descs, {}, {}, None, False, 120)
        links = [r for r in rows if r["field"] == "links"]
        self.assertEqual(len(links), 1)
        self.assertIn(("pr", FRONTEND), [(k, p) for _, _, k, p in links[0]["hits"]])
        none = d._jira_modal_rows(
            "PROJ-4", d.jira.cache["issues"]["PROJ-4"], descs, {}, {}, None, False, 120)
        self.assertEqual([r for r in none if r["field"] == "links"], [])

    def test_enter_on_links_row_opens_prs(self):
        d = at(make_dash(), "PROJ-2")
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            self.open_modal(d, [curses.KEY_DOWN] * 6 + [ENTER, ESC])
        opener.assert_called_once_with([FRONTEND])

    def test_p_opens_prs(self):
        d = at(make_dash(), "PROJ-2")
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            self.open_modal(d, [ord("P"), ESC])
        opener.assert_called_once_with([FRONTEND])

    def test_l_links_a_job(self):
        d = at(make_dash(), "PROJ-2")
        d._pick_job = lambda *a: "jobcccc3"
        self.open_modal(d, [ord("L"), ESC])
        self.assertEqual(d.sidecar["jobcccc3"], {"jiraLinks": ["PROJ-2"]})

    def test_n_implements(self):
        d = at(make_dash(), "PROJ-2")
        edits = []
        d._edit_and_launch = lambda *a, **k: edits.append((a, k))
        self.open_modal(d, [ord("n"), ESC])
        self.assertEqual(edits[0][1]["link_jira_key"], "PROJ-2")

    def test_j_closes_and_jumps(self):
        d = at(make_dash(), "PROJ-2")
        self.open_modal(d, [ord("J")])
        self.assertEqual(d.tab, dash.TAB_JOBS)
        self.assertEqual(d.search, "jira:PROJ-2")

    def test_mouse_on_pr_label_opens_it(self):
        d = at(make_dash(), "PROJ-2")
        calls = []

        def getch():
            if not calls:
                calls.append(1)
                return curses.KEY_MOUSE
            return ESC

        def getmouse():
            y, x0, _x1, _kind, _payload = next(
                h for h in d.jira_modal_hits if h[3] == "pr")
            return 0, x0, y, 0, curses.BUTTON1_CLICKED

        d._getch = getch
        d._read_escape_seq = lambda: ""
        with mock.patch.object(dash.curses, "getmouse", side_effect=getmouse), \
                mock.patch.object(dash.curses, "curs_set"), \
                mock.patch.object(dash.curses, "color_pair", return_value=0), \
                mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._jira_modal("PROJ-2")
        opener.assert_called_once_with([FRONTEND])


class MouseTests(unittest.TestCase):
    def hit(self, d, kind):
        base.draw_texts(d)
        return next(h for h in d.jira_hits if h[4] == kind)

    def test_hit_rectangles_cover_the_drawn_text(self):
        d = at(make_dash(), "PROJ-2")
        texts_by_pos = {}
        base.draw_texts(d)
        for c in d.scr.addnstr.call_args_list:
            # The whole line is drawn first; toned overdraws at the same
            # position (the key at x0) must not replace it.
            texts_by_pos.setdefault((c.args[0], c.args[1]), c.args[2])
        for kind, token in (("pr", "MF#234✓A"), ("jobs", "⚙1")):
            y0, _y1, x0, x1, _k, _p = self.hit(d, kind)
            cx, text = next(
                (x, t) for (y, x), t in texts_by_pos.items() if y == y0 and "PROJ-2" in t)
            self.assertEqual(text[x0 - cx:x1 - cx], token)

    def test_pr_click_opens_url(self):
        d = at(make_dash(), "PROJ-2")
        y0, _y1, x0, _x1, _k, payload = self.hit(d, "pr")
        self.assertEqual(payload, FRONTEND)
        with mock.patch.object(dash, "open_urls", return_value=1) as opener:
            d._jira_mouse(x0, y0, curses.BUTTON1_CLICKED)
        opener.assert_called_once_with([FRONTEND])
        self.assertEqual(d.flash_msg, "Opened PR in browser")

    def test_jobs_click_jumps(self):
        d = make_dash()
        y0, _y1, x0, _x1, _k, _p = self.hit(d, "jobs")
        d._jira_mouse(x0, y0, curses.BUTTON1_CLICKED)
        self.assertEqual(d.tab, dash.TAB_JOBS)
        self.assertTrue(d.search.startswith("jira:PROJ-"))
        self.assertTrue(job_ids(d))


class HelperTests(unittest.TestCase):
    def test_toggle_four_paths(self):
        toggle = _helper.toggle_jira_link
        self.assertEqual(toggle({}, "X-1", False), {"jiraLinks": ["X-1"]})
        self.assertEqual(toggle({}, "X-1", True), {"jiraUnlinks": ["X-1"]})
        self.assertEqual(toggle({"jiraLinks": ["X-1"]}, "X-1", False), {})
        self.assertEqual(
            toggle({"jiraLinks": ["X-1"], "category": "c"}, "X-1", True),
            {"category": "c", "jiraUnlinks": ["X-1"]})
        self.assertEqual(toggle({"jiraUnlinks": ["X-1"]}, "X-1", True), {})

    def test_toggle_does_not_mutate_input(self):
        meta = {"jiraLinks": ["X-1"]}
        _helper.toggle_jira_link(meta, "X-2", False)
        self.assertEqual(meta, {"jiraLinks": ["X-1"]})

    def test_prune(self):
        sidecar = {
            "a": {"jiraLinks": ["X-1"]},
            "b": {"jiraUnlinks": ["X-1"], "archivedAt": "t", "category": "c"},
            "c": {"category": "q"},
        }
        self.assertEqual(_helper.prune_jira_links(sidecar, ["a", "b", "c", "zz"]), 2)
        self.assertEqual(sidecar, {"b": {"archivedAt": "t", "category": "c"},
                                   "c": {"category": "q"}})

    def test_archive_devin_row_drops_links(self):
        d = make_dash(sidecar={"dev1": {"jiraLinks": ["X-1"], "jiraUnlinks": ["X-2"]}})
        d._archive_devin_row({"id": "dev1", "name": "n", "category": ""})
        self.assertNotIn("jiraLinks", d.sidecar["dev1"])
        self.assertNotIn("jiraUnlinks", d.sidecar["dev1"])
        self.assertIn("archivedAt", d.sidecar["dev1"])


class HelpTests(unittest.TestCase):
    def test_jira_help_has_jobs_and_prs_section(self):
        titles = [t for t, _ in dash.Dashboard.HELP_JIRA_SECTIONS]
        self.assertIn("Jobs & PRs", titles)
        keys = [k for t, rows in dash.Dashboard.HELP_JIRA_SECTIONS for k, _ in rows]
        for key in ("n / Ctrl-N", "N / Ctrl-Alt-N", "L", "P", "J"):
            self.assertIn(key, keys)

    def test_ctrl_alt_n_runs_devin_implement_on_jira_tab(self):
        d = make_dash()
        d.tab = dash.TAB_JIRA
        calls = []
        d._action_jira_implement = lambda devin=False: calls.append(devin)
        d._read_escape_seq = lambda: "\x0e"
        self.assertTrue(d._handle_key(27))
        d._handle_key(14)
        self.assertEqual(calls, [True, False])

    def test_jobs_help_mentions_jira_token(self):
        text = " ".join(
            v for _, rows in dash.Dashboard.HELP_JOBS_SECTIONS for _, v in rows)
        self.assertIn("jira:none", text)

    def test_footers_list_new_keys(self):
        modal_keys = {h.key for h in dash.JIRA_MODAL_FOOTER_HINTS}
        for key in ("n", "P", "J", "L"):
            self.assertIn(key, modal_keys)
        self.assertIn("n", {h.key for h in dash.JIRA_FOOTER_HINTS})
        menu_keys = {e[1] for e in dash.jira_action_entries({"key": "PROJ-1"}, 0)}
        for key in ("L", "P", "J"):
            self.assertIn(key, menu_keys)


if __name__ == "__main__":
    unittest.main()
