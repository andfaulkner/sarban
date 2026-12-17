#!/usr/bin/env python3
"""Structure guard for sb-agents-dash: scripts/sb-agents-dash.py runs the
parts in scripts/sb-agents-dash/ in its own namespace (see PARTS there), and
no file may grow past MAX_LINES. Dashboard is one class built from the
dash_*.py mixins.

Run directly:  python3 tests/sb-agents/test_dash_parts.py
"""

import importlib.util
import inspect
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
ENTRY = SCRIPTS_DIR / "sb-agents-dash.py"
PARTS_DIR = SCRIPTS_DIR / "sb-agents-dash"
_spec = importlib.util.spec_from_file_location("dash", ENTRY)
dash = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dash)

# Split a part that would pass this (pick the part by the table in
# docs/reference/sb-agents-code-map.md, and list a new part in PARTS).
MAX_LINES = 1000
HELPERS = (
    "sb-agents-helper.py", "sb-agents-jira.py", "sb-agents-docker.py",
    "sb-agents-chains.py", "sb-agents-views.py", "sb-agents-branches.py",
    "sb-agents-awake.py",
    "sb-agents-panel.py", "sb-agents-turns.py", "sb-agents-sidekick.py",
    "sb-agents-setup.py",
)


def mixin_parts():
    return [name for name in dash.PARTS if name.startswith("dash_")]


class PartFilesTests(unittest.TestCase):
    def test_parts_are_the_files_in_the_folder(self):
        self.assertEqual(len(dash.PARTS), len(set(dash.PARTS)), "PARTS has a duplicate")
        on_disk = {p.name for p in PARTS_DIR.glob("*.py")}
        self.assertEqual(set(dash.PARTS), on_disk)

    def test_no_file_is_over_the_limit(self):
        for path in [ENTRY] + sorted(PARTS_DIR.glob("*.py")):
            with self.subTest(path=path.name):
                lines = path.read_text(encoding="utf-8").count("\n")
                self.assertLessEqual(
                    lines, MAX_LINES,
                    f"{path.relative_to(SCRIPTS_DIR)} has {lines} lines (limit {MAX_LINES})")

    def test_code_files_are_the_entry_the_parts_and_the_helpers(self):
        want = {ENTRY.resolve()}
        want |= {(PARTS_DIR / name).resolve() for name in dash.PARTS}
        want |= {(SCRIPTS_DIR / name).resolve() for name in HELPERS}
        self.assertEqual(set(dash.CODE_FILES), want)
        self.assertEqual(len(dash.CODE_FILES), len(want))

    def test_every_code_file_compiles(self):
        self.assertEqual(dash.broken_code_files(), [])


class DashboardClassTests(unittest.TestCase):
    def test_bases_are_the_mixins_in_parts_order(self):
        bases = dash.Dashboard.__bases__
        self.assertEqual(len(bases), len(mixin_parts()))
        for base, part in zip(bases, mixin_parts()):
            with self.subTest(part=part):
                # A class's file comes from its methods: the module is not
                # in sys.modules, so inspect.getsourcefile(base) cannot say.
                files = {Path(inspect.unwrap(v).__code__.co_filename).name
                         for v in vars(base).values()
                         if inspect.isfunction(v)}
                self.assertEqual(files, {part})
                stem = part[len("dash_"):-len(".py")]
                want = "Dash" + "".join(w.capitalize() for w in stem.split("_")) + "Mixin"
                self.assertEqual(base.__name__, want)

    def test_no_attribute_is_defined_by_two_mixins(self):
        seen = {}
        for base in dash.Dashboard.__bases__:
            for name in vars(base):
                if name in ("__module__", "__qualname__", "__dict__", "__weakref__",
                            "__doc__", "__firstlineno__", "__static_attributes__"):
                    continue
                with self.subTest(attr=name):
                    self.assertNotIn(name, seen,
                                     f"{name} is in {seen.get(name)} and {base.__name__}")
                seen[name] = base.__name__

    def test_dashboard_has_no_doc_and_no_methods_of_its_own(self):
        self.assertIsNone(dash.Dashboard.__doc__)
        own = [n for n, v in vars(dash.Dashboard).items() if callable(v)
               or isinstance(v, (staticmethod, classmethod, property))]
        self.assertEqual(own, [])

    def test_source_of_a_method_is_found_in_its_part(self):
        src = inspect.getsource(dash.Dashboard._handle_key)
        self.assertTrue(src.lstrip().startswith("def _handle_key"))
        path = Path(inspect.getsourcefile(dash.Dashboard._handle_key)).resolve()
        self.assertEqual(path.parent, PARTS_DIR.resolve())
        self.assertIn(path.name, dash.PARTS)


if __name__ == "__main__":
    unittest.main()
