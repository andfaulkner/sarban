#!/usr/bin/env python3
"""Unit tests for the chain launcher data layer (scripts/sb-agents-chains.py).

Uses a temp repo with chain files, fake job dicts and fake run records. Never
starts a chain.

Run directly:  python3 tests/sb-agents/test_chains.py
"""

import datetime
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
    "chains_data", SCRIPTS_DIR / "sb-agents-chains.py"
)
ch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ch)

NOW = 1_800_000_000.0  # fixed "now" for every test


def iso(ts):
    return datetime.datetime.fromtimestamp(
        ts, datetime.timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_job(title, n, total, state="done", step="do it", created=NOW - 1000,
             cat="[C]", jid=None, backend=None):
    job = {
        "_id": jid or f"{title}-{n}-{int(created)}",
        "name": f"{cat} {title} [{n}/{total}] {step}",
        "state": state,
        "createdAt": iso(created),
    }
    if backend:
        job["backend"] = backend
    return job


def run_jobs(title, total, states, start=NOW - 1000, gap=60):
    return [
        make_job(title, i + 1, total, state=s, created=start + i * gap)
        for i, s in enumerate(states)
    ]


class ChainTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.addCleanup(self._tmp.cleanup)
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("CHAIN_STATE_DIR", None)

    def chain(self, name, title, steps=3):
        path = Path(self.root) / "docs" / "prompts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        body = f"# {title}\n\n"
        body += "\n-----[NEXT_PROMPT]-----\n".join(f"step {i}" for i in range(steps))
        path.write_text(body)
        return str(path)

    def write_run(self, chain_path, started_at=None, pid=None, exit_code=None):
        paths = ch.chain_run_paths(self.root, chain_path)
        paths["run_file"].parent.mkdir(parents=True, exist_ok=True)
        run = {"chain_file": chain_path, "started_at": started_at,
               "pid": pid if pid is not None else 0}
        if exit_code is not None:
            exit_file = paths["run_file"].parent / "x.exit"
            exit_file.write_text(f"{exit_code}\n")
            run["exit_file"] = str(exit_file)
        paths["run_file"].write_text(json.dumps(run))
        return paths

    def collect(self, jobs):
        return ch.collect_chains(self.root, jobs, now=NOW)

    def one(self, jobs):
        chains = self.collect(jobs)
        self.assertEqual(len(chains), 1)
        return chains[0]


class TestParseName(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(
            ch.parse_chain_job_name("[C] My chain [2/4] write tests"),
            ("My chain", 2, 4, "write tests"),
        )

    def test_date_and_tag_prefixes(self):
        self.assertEqual(ch.parse_chain_job_name("05-14-26 [C] My chain [1/2] a")[0],
                         "My chain")
        self.assertEqual(ch.parse_chain_job_name("[2026-05-14] [C] My chain [1/2] a")[0],
                         "My chain")

    def test_not_a_chain(self):
        self.assertIsNone(ch.parse_chain_job_name("[PR] fix the thing"))
        self.assertIsNone(ch.parse_chain_job_name(""))
        self.assertIsNone(ch.parse_chain_job_name(None))

    def test_empty_step_name(self):
        self.assertEqual(ch.parse_chain_job_name("[C] T [3/3]"), ("T", 3, 3, ""))


class TestListChainFiles(ChainTestBase):
    def test_only_prompt_files_sorted(self):
        self.chain("a-2026-01-01-prompt.md", "Old")
        self.chain("b-2026-03-01-prompt.md", "New")
        self.chain("undated-prompt.md", "Undated")
        self.chain("chain-step-preamble.md", "Preamble")
        self.chain("sub/c-2026-02-01-prompt.md", "Nested")
        items = ch.list_chain_files(self.root)
        self.assertEqual([i["title"] for i in items], ["New", "Nested", "Old", "Undated"])
        self.assertEqual(items[0]["steps"], 3)
        self.assertEqual(items[0]["date"], "2026-03-01")

    def test_title_falls_back_to_file_name(self):
        path = Path(self.root) / "docs" / "prompts" / "x-prompt.md"
        path.parent.mkdir(parents=True)
        path.write_text("no heading here")
        self.assertEqual(ch.list_chain_files(self.root)[0]["title"], "x-prompt.md")

    def test_no_prompts_dir(self):
        self.assertEqual(ch.collect_chains(self.root, [], now=NOW), [])


class TestStatuses(ChainTestBase):
    def test_never_run(self):
        self.chain("a-prompt.md", "Alpha")
        c = self.one([])
        self.assertEqual(c["status"], "never")
        self.assertEqual(c["last_run"], "")
        self.assertEqual(c["jobs"], [])
        self.assertEqual(c["steps"], 3)

    def test_unrelated_jobs_ignored(self):
        self.chain("a-prompt.md", "Alpha")
        c = self.one([make_job("Beta", 1, 3), {"_id": "x", "name": "[PR] review", "state": "done"}])
        self.assertEqual(c["status"], "never")

    def test_done(self):
        self.chain("a-prompt.md", "Alpha")
        start = NOW - 5000
        c = self.one(run_jobs("Alpha", 3, ["done"] * 3, start=start))
        self.assertEqual(c["status"], "done")
        self.assertEqual([j["step"] for j in c["jobs"]], [1, 2, 3])
        self.assertEqual(c["last_run"], ch.format_run_date(start))
        self.assertEqual(c["last_run_ts"], start)
        self.assertEqual(c["jobs"][0]["state"], "done")
        self.assertEqual(c["jobs"][0]["name"], "do it")
        self.assertEqual(c["jobs"][0]["backend"], "claude")

    def test_running_by_non_terminal_job(self):
        self.chain("a-prompt.md", "Alpha")
        for live in ("working", "idle", "blocked", "stale", "starting"):
            c = self.one(run_jobs("Alpha", 3, ["done", live]))
            self.assertEqual(c["status"], "running", live)

    def test_failed(self):
        self.chain("a-prompt.md", "Alpha")
        c = self.one(run_jobs("Alpha", 3, ["done", "failed"]))
        self.assertEqual(c["status"], "failed")

    def test_stopped_is_partial(self):
        self.chain("a-prompt.md", "Alpha")
        c = self.one(run_jobs("Alpha", 3, ["done", "stopped"]))
        self.assertEqual(c["status"], "partial")

    def test_cut_short_is_partial(self):
        self.chain("a-prompt.md", "Alpha")
        c = self.one(run_jobs("Alpha", 3, ["done", "done"]))
        self.assertEqual(c["status"], "partial")

    def test_resume_run_that_reaches_the_last_step_is_done(self):
        self.chain("a-prompt.md", "Alpha")
        jobs = run_jobs("Alpha", 3, ["done", "failed"], start=NOW - 5000)
        jobs += [make_job("Alpha", 2, 3, created=NOW - 100),
                 make_job("Alpha", 3, 3, created=NOW - 40)]
        c = self.one(jobs)
        self.assertEqual(c["status"], "done")
        self.assertEqual([j["step"] for j in c["jobs"]], [2, 3])

    def test_devin_jobs_match_too(self):
        self.chain("a-prompt.md", "Alpha", steps=1)
        job = make_job("Alpha", 1, 1, backend="devin", state="open")
        job["name"] = "Alpha [1/1] only step"  # no tag
        c = self.one([job])
        self.assertEqual(c["status"], "running")
        self.assertEqual(c["jobs"][0]["backend"], "devin")

    def test_unparseable_created_at(self):
        self.chain("a-prompt.md", "Alpha", steps=1)
        job = make_job("Alpha", 1, 1)
        job["createdAt"] = "garbage"
        c = self.one([job])
        self.assertEqual(c["status"], "done")
        self.assertEqual(c["last_run"], "")


class TestRerun(ChainTestBase):
    def test_latest_run_only(self):
        self.chain("a-prompt.md", "Alpha")
        old = run_jobs("Alpha", 3, ["done", "done", "failed"], start=NOW - 9000)
        new = run_jobs("Alpha", 3, ["done", "done", "done"], start=NOW - 3000)
        c = self.one(old + new)
        self.assertEqual(c["status"], "done")
        self.assertEqual(len(c["jobs"]), 3)
        self.assertEqual(c["last_run_ts"], NOW - 3000)
        self.assertTrue(all(j["created"] >= NOW - 3000 for j in c["jobs"]))

    def test_rerun_order_does_not_depend_on_input_order(self):
        self.chain("a-prompt.md", "Alpha")
        old = run_jobs("Alpha", 3, ["done"] * 3, start=NOW - 9000)
        new = run_jobs("Alpha", 3, ["working"], start=NOW - 300)
        c = self.one(new + list(reversed(old)))
        self.assertEqual(c["status"], "running")
        self.assertEqual([j["step"] for j in c["jobs"]], [1])
        self.assertEqual(c["last_run_ts"], NOW - 300)

    def test_old_run_live_job_does_not_count(self):
        self.chain("a-prompt.md", "Alpha")
        old = run_jobs("Alpha", 3, ["done", "stale"], start=NOW - 9000)
        new = run_jobs("Alpha", 3, ["done"] * 3, start=NOW - 3000)
        self.assertEqual(self.one(old + new)["status"], "done")

    def test_split_runs_boundary(self):
        jobs = [ch._chain_job(j, ch.parse_chain_job_name(j["name"]))
                for j in run_jobs("A", 2, ["done", "done"], start=1000)
                + run_jobs("A", 2, ["done", "done"], start=5000)]
        runs = ch.split_runs(jobs)
        self.assertEqual([[j["step"] for j in r] for r in runs], [[1, 2], [1, 2]])


class TestRunRecord(ChainTestBase):
    def test_run_json_only_gives_date(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_run(path, started_at=NOW - 7000)
        c = self.one([])
        self.assertEqual(c["status"], "partial")
        self.assertEqual(c["last_run"], ch.format_run_date(NOW - 7000))
        self.assertEqual(c["jobs"], [])

    def test_run_json_exit_codes(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_run(path, started_at=NOW - 7000, exit_code=0)
        self.assertEqual(self.one([])["status"], "done")
        self.write_run(path, started_at=NOW - 7000, exit_code=1)
        self.assertEqual(self.one([])["status"], "failed")

    def test_alive_runner_is_running_with_no_jobs(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_run(path, started_at=NOW - 20, pid=os.getpid())
        c = self.one([])
        self.assertEqual(c["status"], "running")
        self.assertEqual(c["last_run"], ch.format_run_date(NOW - 20))

    def test_exit_file_beats_pid(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_run(path, started_at=NOW - 20, pid=os.getpid(), exit_code=0)
        self.assertEqual(self.one([])["status"], "done")

    def test_dead_pid_is_not_running(self):
        path = self.chain("a-prompt.md", "Alpha")
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait()
        self.write_run(path, started_at=NOW - 20, pid=proc.pid)
        self.assertNotEqual(self.one([])["status"], "running")

    def test_archived_jobs_fall_back_to_run_json(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_run(path, started_at=NOW - 7000, exit_code=0)
        c = self.one([make_job("Beta", 1, 1)])  # only other chains' jobs left
        self.assertEqual(c["last_run"], ch.format_run_date(NOW - 7000))
        self.assertEqual(c["status"], "done")

    def test_jobs_older_than_run_record_belong_to_an_earlier_run(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_run(path, started_at=NOW - 30, pid=os.getpid())
        c = self.one(run_jobs("Alpha", 3, ["done"] * 3, start=NOW - 9000))
        self.assertEqual(c["status"], "running")
        self.assertEqual(c["jobs"], [])
        self.assertEqual(c["last_run_ts"], NOW - 30)

    def test_jobs_newer_than_run_record_win(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_run(path, started_at=NOW - 9000, exit_code=1)
        c = self.one(run_jobs("Alpha", 3, ["done"] * 3, start=NOW - 3000))
        self.assertEqual(c["status"], "done")
        self.assertEqual(c["last_run_ts"], NOW - 3000)

    def test_corrupt_run_json_is_ignored(self):
        path = self.chain("a-prompt.md", "Alpha")
        paths = ch.chain_run_paths(self.root, path)
        paths["run_file"].parent.mkdir(parents=True, exist_ok=True)
        paths["run_file"].write_text("{not json")
        self.assertEqual(self.one([])["status"], "never")

    def test_chain_state_dir_override(self):
        path = self.chain("a-prompt.md", "Alpha")
        other = Path(self.root) / "elsewhere"
        os.environ["CHAIN_STATE_DIR"] = str(other)
        paths = ch.chain_run_paths(self.root, path)
        self.assertEqual(paths["run_file"].parent, other)


class TestStateFile(ChainTestBase):
    def write_state(self, chain_path, rows, age=0):
        paths = ch.chain_run_paths(self.root, chain_path)
        paths["state_file"].parent.mkdir(parents=True, exist_ok=True)
        lines = [f"#chain\t{chain_path}\tabc\t{len(rows)}"]
        lines += [f"{i + 1}\t{s}\t0\tname" for i, s in enumerate(rows)]
        paths["state_file"].write_text("\n".join(lines) + "\n")
        t = NOW - age
        os.utime(paths["state_file"], (t, t))

    def test_fresh_pending_state_is_running(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_state(path, ["done", "pending", "pending"], age=10)
        self.assertEqual(self.one([])["status"], "running")

    def test_stale_pending_state_is_not_running(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_state(path, ["done", "pending"], age=ch.STATE_FRESH_SECS + 60)
        self.assertEqual(self.one([])["status"], "never")

    def test_failed_step_in_state_is_not_running(self):
        path = self.chain("a-prompt.md", "Alpha")
        self.write_state(path, ["done", "failed", "done (prev)"], age=10)
        self.assertEqual(self.one([])["status"], "never")


class TestSharedTitle(ChainTestBase):
    def test_two_files_one_title_share_jobs(self):
        self.chain("a-2026-01-01-prompt.md", "Same")
        self.chain("b-2026-02-01-prompt.md", "Same")
        chains = self.collect(run_jobs("Same", 3, ["done"] * 3))
        self.assertEqual(len(chains), 2)
        self.assertEqual([c["status"] for c in chains], ["done", "done"])
        self.assertEqual(chains[0]["jobs"], chains[1]["jobs"])

    def test_run_record_stays_per_file(self):
        a = self.chain("a-2026-01-01-prompt.md", "Same")
        self.chain("b-2026-02-01-prompt.md", "Same")
        self.write_run(a, started_at=NOW - 100, pid=os.getpid())
        by_rel = {c["rel"]: c for c in self.collect([])}
        self.assertEqual(by_rel[os.path.join("docs", "prompts", "a-2026-01-01-prompt.md")]["status"],
                         "running")
        self.assertEqual(by_rel[os.path.join("docs", "prompts", "b-2026-02-01-prompt.md")]["status"],
                         "never")


class TestRender(ChainTestBase):
    def test_render_lists_jobs(self):
        self.chain("a-prompt.md", "Alpha")
        text = ch.render(self.collect(run_jobs("Alpha", 3, ["done", "working"])))
        self.assertIn("running", text)
        self.assertIn("Alpha", text)
        self.assertIn("2/3 working", text)

    def test_format_run_date(self):
        self.assertEqual(ch.format_run_date(0), "")
        self.assertRegex(ch.format_run_date(NOW), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")


class ParseStepNamesTests(unittest.TestCase):
    def test_basic_chain(self):
        text = "# My Chain\n\n## Step A\nprompt\n-----[NEXT_PROMPT]-----\n## Step B\nprompt"
        self.assertEqual(ch.parse_step_names(text), ["Step A", "Step B"])

    def test_three_steps(self):
        text = (
            "# Chain\n\n## Plan\ndo plan\n-----[NEXT_PROMPT]-----\n"
            "## Build\ndo build\n-----[NEXT_PROMPT]-----\n## Test\ndo test"
        )
        self.assertEqual(ch.parse_step_names(text), ["Plan", "Build", "Test"])

    def test_missing_heading_gets_fallback(self):
        text = "# Chain\n\nprompt body\n-----[NEXT_PROMPT]-----\n## Named\nprompt"
        names = ch.parse_step_names(text)
        self.assertEqual(names, ["step-1", "Named"])

    def test_empty_text(self):
        self.assertEqual(ch.parse_step_names(""), [])
        self.assertEqual(ch.parse_step_names(None), [])

    def test_single_step_no_separator(self):
        text = "# Chain\n\n## Only Step\nprompt text"
        self.assertEqual(ch.parse_step_names(text), ["Only Step"])

    def test_metadata_between_h1_and_h2(self):
        text = "# Chain\n\neffort: low\npermissions: auto\n\n## First\nprompt"
        self.assertEqual(ch.parse_step_names(text), ["First"])

    def test_header_only_no_steps(self):
        self.assertEqual(ch.parse_step_names("# Chain\n\neffort: low"), [])

    def test_bare_text_after_header_is_one_step(self):
        text = "# Chain\n\njust a prompt"
        self.assertEqual(ch.parse_step_names(text), ["step-1"])

    def test_step_names_included_in_list_chain_files(self):
        tmp = tempfile.mkdtemp()
        try:
            prompts = os.path.join(tmp, "docs", "prompts")
            os.makedirs(prompts)
            Path(os.path.join(prompts, "a-prompt.md")).write_text(
                "# My Chain\n\n## Alpha\np\n-----[NEXT_PROMPT]-----\n## Beta\np"
            )
            items = ch.list_chain_files(tmp)
            self.assertEqual(items[0]["step_names"], ["Alpha", "Beta"])
        finally:
            import shutil
            shutil.rmtree(tmp)


class ParseStepMetadataTests(unittest.TestCase):
    def test_chain_level_defaults(self):
        text = "# Chain\nmodel: opus\neffort: high\n\n## A\nprompt\n-----[NEXT_PROMPT]-----\n## B\nprompt"
        meta = ch.parse_step_metadata(text)
        self.assertEqual(len(meta), 2)
        self.assertEqual(meta[0], {"model": "opus", "effort": "high"})
        self.assertEqual(meta[1], {"model": "opus", "effort": "high"})

    def test_per_step_overrides(self):
        text = (
            "# Chain\nmodel: sonnet\neffort: high\n\n"
            "## A\nmodel: sonnet\neffort: high\nprompt\n"
            "-----[NEXT_PROMPT]-----\n"
            "## B\neffort: low\nprompt\n"
            "-----[NEXT_PROMPT]-----\n"
            "## C\nprompt"
        )
        meta = ch.parse_step_metadata(text)
        self.assertEqual(len(meta), 3)
        self.assertEqual(meta[0], {"model": "sonnet", "effort": "high"})
        self.assertEqual(meta[1], {"model": "sonnet", "effort": "low"})
        self.assertEqual(meta[2], {"model": "sonnet", "effort": "high"})

    def test_no_metadata(self):
        text = "# Chain\n\n## A\nprompt\n-----[NEXT_PROMPT]-----\n## B\nprompt"
        meta = ch.parse_step_metadata(text)
        self.assertEqual(len(meta), 2)
        self.assertEqual(meta[0], {"model": "", "effort": ""})

    def test_empty_text(self):
        self.assertEqual(ch.parse_step_metadata(""), [])
        self.assertEqual(ch.parse_step_metadata(None), [])

    def test_header_only(self):
        self.assertEqual(ch.parse_step_metadata("# Chain\neffort: low"), [])

    def test_parallel_to_step_names(self):
        text = (
            "# Chain\nmodel: sonnet\n\n"
            "## Plan\neffort: high\nprompt\n"
            "-----[NEXT_PROMPT]-----\n"
            "## Build\nprompt"
        )
        names = ch.parse_step_names(text)
        meta = ch.parse_step_metadata(text)
        self.assertEqual(len(names), len(meta))

    def test_step_without_heading(self):
        text = "# Chain\nmodel: sonnet\n\njust a prompt"
        meta = ch.parse_step_metadata(text)
        names = ch.parse_step_names(text)
        self.assertEqual(len(meta), len(names))
        self.assertEqual(meta[0]["model"], "sonnet")

    def test_included_in_read_chain_file(self):
        tmp = tempfile.mkdtemp()
        try:
            prompts = os.path.join(tmp, "docs", "prompts")
            os.makedirs(prompts)
            Path(os.path.join(prompts, "a-prompt.md")).write_text(
                "# Chain\nmodel: opus\neffort: high\n\n"
                "## A\nprompt\n-----[NEXT_PROMPT]-----\n"
                "## B\nmodel: haiku\nprompt"
            )
            items = ch.list_chain_files(tmp)
            meta = items[0]["step_metadata"]
            self.assertEqual(len(meta), 2)
            self.assertEqual(meta[0], {"model": "opus", "effort": "high"})
            self.assertEqual(meta[1], {"model": "haiku", "effort": "high"})
        finally:
            import shutil
            shutil.rmtree(tmp)


class ReadStateStepsTests(unittest.TestCase):
    def test_basic_state_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".state", delete=False) as f:
            f.write("#chain\t/path\tabc\t3\n")
            f.write("1\tdone\t1234\tPlan\n")
            f.write("2\tpending\t1234\tBuild\n")
            f.write("3\tpending\t1234\tTest\n")
            f.flush()
            steps = ch.read_state_steps(f.name)
        os.unlink(f.name)
        self.assertEqual(len(steps), 3)
        self.assertEqual(steps[0], {"step": 1, "status": "done", "name": "Plan"})
        self.assertEqual(steps[1], {"step": 2, "status": "pending", "name": "Build"})
        self.assertEqual(steps[2], {"step": 3, "status": "pending", "name": "Test"})

    def test_missing_file(self):
        self.assertEqual(ch.read_state_steps("/no/such/file"), [])

    def test_missing_name_column(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".state", delete=False) as f:
            f.write("1\tdone\n")
            f.flush()
            steps = ch.read_state_steps(f.name)
        os.unlink(f.name)
        self.assertEqual(steps, [{"step": 1, "status": "done", "name": ""}])


class PendingStepsTests(ChainTestBase):
    def chain_with_headings(self, name, title, step_names):
        path = Path(self.root) / "docs" / "prompts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        body = f"# {title}\n\n"
        parts = []
        for sn in step_names:
            parts.append(f"## {sn}\nprompt for {sn}")
        body += "\n-----[NEXT_PROMPT]-----\n".join(parts)
        path.write_text(body)
        return str(path)

    def test_running_chain_has_pending_steps(self):
        self.chain_with_headings("a-prompt.md", "Alpha",
                                 ["Plan", "Build", "Test"])
        jobs = run_jobs("Alpha", 3, ["done", "working"])
        c = self.one(jobs)
        self.assertEqual(c["status"], "running")
        self.assertEqual(len(c["pending_steps"]), 1)
        p = c["pending_steps"][0]
        self.assertEqual(p["step"], 3)
        self.assertEqual(p["total"], 3)
        self.assertEqual(p["name"], "Test")
        self.assertEqual(p["state"], "queued")

    def test_done_chain_has_no_pending(self):
        self.chain_with_headings("a-prompt.md", "Alpha",
                                 ["Plan", "Build", "Test"])
        jobs = run_jobs("Alpha", 3, ["done", "done", "done"])
        c = self.one(jobs)
        self.assertEqual(c["status"], "done")
        self.assertEqual(c["pending_steps"], [])

    def test_never_run_chain_has_no_pending(self):
        self.chain_with_headings("a-prompt.md", "Alpha",
                                 ["Plan", "Build", "Test"])
        c = self.one([])
        self.assertEqual(c["status"], "never")
        self.assertEqual(c["pending_steps"], [])

    def test_running_chain_first_step_only(self):
        self.chain_with_headings("a-prompt.md", "Alpha",
                                 ["Plan", "Build", "Test", "Deploy"])
        jobs = run_jobs("Alpha", 4, ["working"])
        c = self.one(jobs)
        self.assertEqual(len(c["pending_steps"]), 3)
        self.assertEqual([p["step"] for p in c["pending_steps"]], [2, 3, 4])
        self.assertEqual([p["name"] for p in c["pending_steps"]],
                         ["Build", "Test", "Deploy"])

    def test_all_step_names_on_every_chain(self):
        self.chain_with_headings("a-prompt.md", "Alpha",
                                 ["Plan", "Build", "Test"])
        c = self.one([])
        self.assertEqual(c["all_step_names"], ["Plan", "Build", "Test"])

    def test_render_includes_pending(self):
        self.chain_with_headings("a-prompt.md", "Alpha",
                                 ["Plan", "Build", "Test"])
        chains = self.collect(run_jobs("Alpha", 3, ["working"]))
        text = ch.render(chains)
        self.assertIn("queued", text)
        self.assertIn("Build", text)
        self.assertIn("Test", text)

    def test_failed_chain_has_no_pending(self):
        self.chain_with_headings("a-prompt.md", "Alpha",
                                 ["Plan", "Build", "Test"])
        jobs = run_jobs("Alpha", 3, ["done", "failed"])
        c = self.one(jobs)
        self.assertEqual(c["status"], "failed")
        self.assertEqual(c["pending_steps"], [])


if __name__ == "__main__":
    unittest.main()
