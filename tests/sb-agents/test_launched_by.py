#!/usr/bin/env python3
"""Unit tests for the launched-by links in scripts/sb-agents-helper.py: the
sidecar key a chain step job gets naming the job that launched the chain
(docs/todos/todo-agents-nested-chains.md, step 1).

Every sidecar and lock lives in a temp dir; the real ~/.claude is never touched.

Run directly:  python3 tests/sb-agents/test_launched_by.py
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
HELPER_PATH = SCRIPTS_DIR / "sb-agents-helper.py"

_spec = importlib.util.spec_from_file_location("sb_agents_helper", HELPER_PATH)
helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helper)

KEY = helper.LAUNCHED_BY_KEY


class TempBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.jobs = self.root / "jobs"
        self.sidecar = self.root / "meta.json"

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, data):
        self.sidecar.write_text(json.dumps(data))

    def read(self):
        return json.loads(self.sidecar.read_text())

    def cli(self, *args):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("SB_AGENTS_")}
        return subprocess.run(
            [sys.executable, str(HELPER_PATH), "--sidecar", str(self.sidecar),
             "--jobs-dir", str(self.jobs), "launched-by", *args],
            capture_output=True, text=True, env=env, timeout=30,
        )


class ValidIdTests(unittest.TestCase):
    def test_accepts_job_and_session_ids(self):
        for value in ("aaaa1111", "86d45b0d", "devin-abc_123.x:y",
                      "a", "A" + "b" * 127):
            self.assertTrue(helper.valid_launch_id(value), value)

    def test_rejects_bad_ids(self):
        for value in ("", "-abc", ".abc", "a b", "a/b", "../x", "a" * 129,
                      None, 12345678, ["aaaa1111"], "aaaa1111\n"):
            self.assertFalse(helper.valid_launch_id(value), repr(value))


class SetClearTests(TempBase):
    def test_set_creates_a_missing_sidecar(self):
        self.assertFalse(self.sidecar.exists())
        helper.set_launched_by(self.jobs, self.sidecar, "aaaa1111", ["bbbb2222"])
        self.assertEqual(self.read(), {"bbbb2222": {KEY: "aaaa1111"}})

    def test_set_several_jobs_in_one_call(self):
        helper.set_launched_by(self.jobs, self.sidecar, "aaaa1111",
                               ["bbbb2222", "cccc3333", "devin-sess-1"])
        self.assertEqual(
            helper.launched_by_map(self.read()),
            {"bbbb2222": "aaaa1111", "cccc3333": "aaaa1111",
             "devin-sess-1": "aaaa1111"},
        )

    def test_set_keeps_other_keys_and_entries(self):
        self.write({
            "bbbb2222": {"tags": ["keep"], "displayName": "X"},
            "dddd4444": {"category": "AIW"},
        })
        helper.set_launched_by(self.jobs, self.sidecar, "aaaa1111", ["bbbb2222"])
        self.assertEqual(self.read(), {
            "bbbb2222": {"tags": ["keep"], "displayName": "X", KEY: "aaaa1111"},
            "dddd4444": {"category": "AIW"},
        })

    def test_set_is_idempotent_and_replaces_an_old_parent(self):
        helper.set_launched_by(self.jobs, self.sidecar, "aaaa1111", ["bbbb2222"])
        first = self.sidecar.read_text()
        helper.set_launched_by(self.jobs, self.sidecar, "aaaa1111", ["bbbb2222"])
        self.assertEqual(self.sidecar.read_text(), first)
        helper.set_launched_by(self.jobs, self.sidecar, "eeee5555", ["bbbb2222"])
        self.assertEqual(self.read(), {"bbbb2222": {KEY: "eeee5555"}})

    def test_set_refuses_bad_ids_and_self_links_without_writing(self):
        self.write({"x": {"tags": []}})
        before = self.sidecar.read_text()
        for parent, jobs in (("bad id", ["bbbb2222"]), ("aaaa1111", ["../x"]),
                             ("aaaa1111", ["bbbb2222", "aaaa1111"]),
                             ("", ["bbbb2222"])):
            with self.assertRaises(ValueError):
                helper.set_launched_by(self.jobs, self.sidecar, parent, jobs)
        self.assertEqual(self.sidecar.read_text(), before)

    def test_clear_removes_the_key_and_empty_entries(self):
        self.write({
            "bbbb2222": {KEY: "aaaa1111"},
            "cccc3333": {KEY: "aaaa1111", "tags": ["keep"]},
            "dddd4444": {"tags": []},
        })
        n = helper.clear_launched_by(self.jobs, self.sidecar,
                                     ["bbbb2222", "cccc3333", "dddd4444", "ffff6666"])
        self.assertEqual(n, 2)
        self.assertEqual(self.read(), {
            "cccc3333": {"tags": ["keep"]},
            "dddd4444": {"tags": []},
        })

    def test_clear_with_nothing_to_clear(self):
        self.assertEqual(helper.clear_launched_by(self.jobs, self.sidecar, ["bbbb2222"]), 0)
        self.assertFalse(self.sidecar.exists())

    def test_clear_refuses_bad_ids(self):
        with self.assertRaises(ValueError):
            helper.clear_launched_by(self.jobs, self.sidecar, ["a b"])


class MapAndSyncTests(unittest.TestCase):
    def test_map_skips_invalid_values(self):
        sidecar = {
            "a1": {KEY: "aaaa1111"},
            "a2": {KEY: ""},
            "a3": {KEY: 5},
            "a4": {KEY: "not valid"},
            "a5": {"tags": []},
            "a6": "not a dict",
        }
        self.assertEqual(helper.launched_by_map(sidecar), {"a1": "aaaa1111"})
        self.assertEqual(helper.launched_by_map({}), {})
        self.assertEqual(helper.launched_by_map(None), {})

    def test_sync_takes_a_link_the_file_gained(self):
        mem = {"b1": {"tags": ["keep"]}}
        disk = {"b1": {KEY: "aaaa1111"}, "b2": {KEY: "aaaa1111"}}
        helper.sync_launched_by(mem, disk)
        self.assertEqual(mem, {
            "b1": {"tags": ["keep"], KEY: "aaaa1111"},
            "b2": {KEY: "aaaa1111"},
        })

    def test_sync_drops_a_link_the_file_lost(self):
        mem = {
            "b1": {"tags": ["keep"], KEY: "aaaa1111"},
            "b2": {KEY: "aaaa1111"},
            "b3": {KEY: "aaaa1111", "category": "C"},
            "b4": {"displayName": "untouched"},
        }
        # b1 cleared in the file; b2 and b3 gone from the file (clear deletes
        # an entry left empty); b4 never had a link.
        disk = {"b1": {"tags": ["keep"]}}
        helper.sync_launched_by(mem, disk)
        self.assertEqual(mem, {
            "b1": {"tags": ["keep"]},
            "b3": {"category": "C"},
            "b4": {"displayName": "untouched"},
        })

    def test_sync_changes_only_the_link(self):
        mem = {"b1": {"tags": ["mine"], KEY: "old00000"}}
        disk = {"b1": {"tags": ["theirs"], KEY: "new00000"}}
        helper.sync_launched_by(mem, disk)
        self.assertEqual(mem, {"b1": {"tags": ["mine"], KEY: "new00000"}})


class CliTests(TempBase):
    def test_set_show_clear(self):
        r = self.cli("set", "aaaa1111", "cccc3333", "bbbb2222")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)

        r = self.cli("show")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "bbbb2222\taaaa1111\ncccc3333\taaaa1111\n")

        r = self.cli("show", "cccc3333")
        self.assertEqual(r.stdout, "cccc3333\taaaa1111\n")
        r = self.cli("show", "cccc")  # no prefix matching
        self.assertEqual(r.stdout, "")

        r = self.cli("clear", "bbbb2222")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        self.assertEqual(self.cli("show").stdout, "cccc3333\taaaa1111\n")

    def test_show_on_a_missing_sidecar_prints_nothing(self):
        r = self.cli("show")
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_bad_ids_and_self_links_exit_1(self):
        for args in (("set", "aaaa1111", "aaaa1111"), ("set", "bad id", "bbbb2222"),
                     ("set", "aaaa1111"), ("clear",), ("clear", "a/b"),
                     ("show", "a b")):
            r = self.cli(*args)
            self.assertEqual(r.returncode, 1, args)
            self.assertEqual(r.stdout, "", args)
            self.assertTrue(r.stderr.strip(), args)
        self.assertFalse(self.sidecar.exists())

    def test_env_paths_apply(self):
        env = dict(os.environ, SB_AGENTS_SIDECAR=str(self.sidecar),
                   SB_AGENTS_JOBS_DIR=str(self.jobs))
        r = subprocess.run(
            [sys.executable, str(HELPER_PATH), "launched-by", "set", "aaaa1111", "bbbb2222"],
            capture_output=True, text=True, env=env, timeout=30,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.read(), {"bbbb2222": {KEY: "aaaa1111"}})
        self.assertTrue((self.jobs / "meta.lock").exists())

    def test_concurrent_sets_all_land(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("SB_AGENTS_")}
        ids = [f"job{n:05d}" for n in range(20)]
        procs = [
            subprocess.Popen(
                [sys.executable, str(HELPER_PATH), "--sidecar", str(self.sidecar),
                 "--jobs-dir", str(self.jobs), "launched-by", "set", "aaaa1111", jid],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env,
            )
            for jid in ids
        ]
        for p in procs:
            _, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, err)
        self.assertEqual(helper.launched_by_map(self.read()),
                         {jid: "aaaa1111" for jid in ids})


if __name__ == "__main__":
    unittest.main()
