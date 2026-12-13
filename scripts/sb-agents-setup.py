#!/usr/bin/env python3
"""Data layer for Sarban setup in any folder (curses-free, stdlib only).

Plan: docs/todos/todo-sarban-project-setup.md, Part 2. The helper loads this
file as `_setup_module()` and exposes it as `sb agents-cli setup …`.

Every function takes what it needs (`cwd`, `code_root`, `home`) so tests can
pass temp folders. A git work tree is found by walking up for a `.git`
entry; `git` itself is never run here.

Words:
- root: the folder that is set up. Its record is `<root>/.sarban/setup.json`
  and its own settings file (the folder file) `<root>/.sarban/.env`.
- kind: `checkout` (inside a Sarban checkout), else `project`.
- type: `single` or `polyrepo` (a project only).
"""

import hashlib
import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

RECORD_REL = ".sarban/setup.json"
ENV_REL = ".sarban/.env"
RECORD_VERSION = 1
TYPES = ("single", "polyrepo")
TYPE_TEXT = {"single": "a single repo", "polyrepo": "a polyrepo workspace"}

SETUP_LABEL = "Setup"
RERUN_LABEL = "Rerun setup"

# Names that make a folder look like one codebase (codebase_signs).
BUILD_FILES = (
    "package.json", "pyproject.toml", "setup.py", "requirements.txt",
    "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts",
    "Gemfile", "composer.json", "Makefile", "CMakeLists.txt", "mix.exs",
    "Package.swift", "deno.json",
)
BUILD_SUFFIXES = (".sln", ".csproj")
CODE_DIRS = ("src", "lib", "app")
SOURCE_SUFFIXES = (
    ".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".rb", ".php",
    ".c", ".cc", ".cpp", ".h", ".cs", ".swift", ".kt", ".sh",
)
SOURCE_FILES_MIN = 5

LINE_MAX = 70
LINES_MAX = 12


# ── Finding folders ─────────────────────────────────────────────────────────

def _real(path):
    return Path(os.path.realpath(os.path.expanduser(str(path))))


def _up(path):
    """`path` and every folder above it, nearest first."""
    path = _real(path)
    yield path
    yield from path.parents


def is_checkout(path):
    """True when `path` is a Sarban checkout (has `sb` and scripts/sb-agents)."""
    path = Path(path)
    return (path / "sb").is_file() and (path / "scripts" / "sb-agents").is_file()


def find_checkout(cwd):
    """The nearest folder at or above `cwd` that is a Sarban checkout, else None."""
    for folder in _up(cwd):
        if is_checkout(folder):
            return folder
    return None


def git_top(cwd):
    """The nearest folder at or above `cwd` that has a .git entry, else None."""
    for folder in _up(cwd):
        if (folder / ".git").exists():
            return folder
    return None


def _is_under(path, top):
    """True when `path` is `top` or inside it."""
    return path == top or top in path.parents


def _listed_repo_paths(root):
    """The repo paths a polyrepo root lists in .claude/selected-repo-paths.txt
    (lines `name<TAB>abs path`)."""
    paths = []
    try:
        lines = (root / ".claude" / "selected-repo-paths.txt").read_text().splitlines()
    except OSError:
        return paths
    for line in lines:
        raw = line.split("\t", 1)[-1].strip()
        if raw and not raw.startswith("#"):
            paths.append(_real(raw))
    return paths


def _record_covers(root, rtype, cwd):
    """Whether the record at `root`, of type `rtype`, covers `cwd`.

    Neither type covers a git repo that sits between `cwd` and `root`, unless
    a polyrepo root lists it or holds it under repos/."""
    top = git_top(cwd)
    if top is None or top == root or (top != root and _is_under(root, top)):
        return True
    if rtype != "polyrepo":
        return False
    return top in _listed_repo_paths(root) or _is_under(top, root / "repos")


def find_record(cwd, home):
    """(root, record) for the set-up project that covers `cwd`, else None.

    The nearest folder at or above `cwd` with a record is the only candidate.
    `home` and `/` are never looked in, nor anything above `home`.
    - single: covers its own git work tree, and plain folders under a root
      that is not in one; never a repo beside or below it.
    - polyrepo: covers its root, plain folders under it, the repos listed in
      .claude/selected-repo-paths.txt and anything under repos/.
    """
    home = _real(home)
    cwd = _real(cwd)
    for folder in _up(cwd):
        if folder == home or folder == folder.parent:
            break
        record = read_record(folder)
        if record is None:
            continue
        rtype = record.get("type")
        if rtype in TYPES and _record_covers(folder, rtype, cwd):
            return folder, record
        return None
    return None


def new_root(cwd, setup_type):
    """The root a new setup of `setup_type` uses: for single, the git top level
    of `cwd` (`cwd` when not in a repo); for polyrepo, `cwd`."""
    cwd = _real(cwd)
    if setup_type == "single":
        return git_top(cwd) or cwd
    return cwd


def root_refused(root, home):
    """Why `root` cannot be set up, else None."""
    root = _real(root)
    if root == root.parent:
        return "it is the top folder of the disk (/)"
    if root == _real(home):
        return "it is your home folder"
    return None


def state(cwd, home):
    """What the dashboard and the scripts need to know about `cwd`.

    {"kind": "checkout" | "project", "status": "none" | "done",
     "type": "single" | "polyrepo" | None, "root": "<abs path>",
     "record": {...} | None, "label": "Setup" | "Rerun setup"}

    A checkout is found first; it is done when its
    .claude/selected-repos.txt exists. Else a record gives done, its type and
    root. Else none, with the root a single-repo setup would use."""
    checkout = find_checkout(cwd)
    if checkout is not None:
        done = (checkout / ".claude" / "selected-repos.txt").is_file()
        return _state("checkout", done, None, checkout, None)
    found = find_record(cwd, home)
    if found is not None:
        root, record = found
        return _state("project", True, record.get("type"), root, record)
    return _state("project", False, None, new_root(cwd, "single"), None)


def _state(kind, done, setup_type, root, record):
    return {
        "kind": kind,
        "status": "done" if done else "none",
        "type": setup_type,
        "root": str(root),
        "record": record,
        "label": RERUN_LABEL if done else SETUP_LABEL,
    }


def project_env(cwd, home):
    """The folder file of the set-up project that covers `cwd`, when that file
    exists; None in a Sarban checkout and when no project covers `cwd`."""
    if find_checkout(cwd) is not None:
        return None
    found = find_record(cwd, home)
    if found is None:
        return None
    path = found[0] / ENV_REL
    return path if path.is_file() else None


# ── Does the folder look like one codebase? ─────────────────────────────────

def _has_file_below(folder):
    for _dirpath, _dirs, files in os.walk(folder):
        if files:
            return True
    return False


def codebase_signs(path):
    """Why `path` looks like one codebase, as short phrases; [] when it does not.

    Reads names only, never file contents. A folder that is empty, or holds
    only repos/, .sarban/, .claude/, CLAUDE.md, README*, docs/, dot files or
    sub-folders that are each their own git repo, gives []."""
    path = _real(path)
    signs = []
    if (path / ".git").exists():
        signs.append("it is a git repository")
    else:
        top = git_top(path.parent) if path != path.parent else None
        if top is not None:
            signs.append(f"it is inside the git repository {top}")
    try:
        entries = sorted(os.scandir(path), key=lambda e: e.name)
    except OSError:
        return signs
    files = [e.name for e in entries if e.is_file()]
    for name in BUILD_FILES:
        if name in files:
            signs.append(f"it has {name}")
    for name in files:
        if name.endswith(BUILD_SUFFIXES):
            signs.append(f"it has {name}")
    for name in CODE_DIRS:
        folder = path / name
        if folder.is_dir() and _has_file_below(folder):
            signs.append(f"it has a {name}/ folder with files")
    sources = [n for n in files if n.endswith(SOURCE_SUFFIXES)]
    if len(sources) >= SOURCE_FILES_MIN:
        signs.append(f"it has {len(sources)} source files")
    return signs


# ── The rerun description ───────────────────────────────────────────────────

def _cut_middle(text, width):
    if len(text) <= width:
        return text
    keep = width - 1
    head = keep // 2
    return text[:head] + "…" + text[len(text) - (keep - head):]


def _folder_line(root, home):
    root = str(root)
    home = str(_real(home)) if home else ""
    if home and (root == home or root.startswith(home + os.sep)):
        root = "~" + root[len(home):]
    prefix = "Folder: "
    return prefix + _cut_middle(root, LINE_MAX - len(prefix))


def _set_up_line(record, setup_type):
    created = str((record or {}).get("created_at") or "")[:10] or "earlier"
    runs = (record or {}).get("runs") or 1
    times = "time" if runs == 1 else "times"
    return f"Set up {created} as {TYPE_TEXT[setup_type]}. Run {runs} {times}."


def rerun_lines(state, home=None):
    """The description of a rerun shown before it starts (Part 6 of the plan):
    at most 12 lines of at most 70 cells. [] when the folder is not set up."""
    home = home if home is not None else Path.home()
    folder = _folder_line(state["root"], home)
    if state["kind"] == "checkout":
        return [
            folder,
            "Runs ./sb setup there: settings, repo selection, cloning and the",
            "generated context files. Your previous choices are the defaults.",
        ]
    setup_type = state.get("type")
    if state.get("status") != "done" or setup_type not in TYPES:
        return []
    lines = [
        folder,
        _set_up_line(state.get("record"), setup_type),
        "A rerun goes through the same steps again. It:",
        "  asks about Sarban's settings that are new since, and offers to",
        "  go through all of them again",
        "  updates Sarban's skills, agents and rules that you have not edited",
    ]
    if setup_type == "single":
        lines += [
            "  leaves the ones you edited alone and lists them",
            "  offers the tool groups you skipped last time",
            "  checks the turn hook and the optional tools again",
            "It does not touch your code, commits, jobs, chains or queues.",
        ]
    else:
        lines += [
            "  scans repos/ again with your selection kept, and can clone more",
            "  rewrites the repo lists and base branches",
            "  rebuilds repo details and the integration map only when the repo",
            "  list changed or they are missing",
            "It never deletes a repo. It does not touch commits, jobs or chains.",
        ]
    return [line[:LINE_MAX] for line in lines[:LINES_MAX]]


# ── Running setup ───────────────────────────────────────────────────────────

def setup_argv(code_root, state, setup_type, confirmed_codebase=False):
    """The command the dashboard runs for setup.

    - checkout: `bash <checkout>/sb setup`, that checkout's own setup.
    - project: `bash <code root>/scripts/setup/setup-project.sh --type T
      --root R`, plus `--rerun` when the folder is set up and
      `--confirmed-codebase` when the user said yes to the codebase warning.
    $SB_AGENTS_SETUP_BIN replaces the script path (tests)."""
    override = os.environ.get("SB_AGENTS_SETUP_BIN", "").strip()
    if state["kind"] == "checkout":
        script = override or str(Path(state["root"]) / "sb")
        return ["bash", script, "setup"]
    script = override or str(Path(code_root) / "scripts" / "setup" / "setup-project.sh")
    argv = ["bash", script, "--type", setup_type, "--root", str(state["root"])]
    if state.get("status") == "done":
        argv.append("--rerun")
    if confirmed_codebase:
        argv.append("--confirmed-codebase")
    return argv


# ── The record ──────────────────────────────────────────────────────────────

def read_record(root):
    """The record at `<root>/.sarban/setup.json` as a dict, else None."""
    try:
        data = json.loads((Path(root) / RECORD_REL).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def sarban_dir(root, create=False):
    """`<root>/.sarban`. With create=True the folder is made, with a .gitignore
    holding `*` when it has none, so the host repo stays clean."""
    path = Path(root) / ".sarban"
    if create:
        path.mkdir(parents=True, exist_ok=True)
        ignore = path / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n")
    return path


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_record(root, setup_type, now=None, **fields):
    """Write the record for `root` and return it.

    Fields given are laid over the record that is there; `created_at` is kept,
    `runs` goes up by one and `updated_at` is now. Written through a temp file
    and os.replace, so a reader never sees half a file."""
    if setup_type not in TYPES:
        raise ValueError(f"unknown setup type: {setup_type}")
    root = _real(root)
    stamp = now or _now()
    old = read_record(root) or {}
    record = {
        "version": RECORD_VERSION,
        "type": setup_type,
        "root": str(root),
        "created_at": old.get("created_at") or stamp,
        "updated_at": stamp,
        "runs": int(old.get("runs") or 0) + 1,
    }
    for key, value in list(old.items()) + list(fields.items()):
        if key not in ("version", "type", "root", "created_at", "updated_at", "runs"):
            record[key] = value
    _write_record_file(root, record)
    return record


def _write_record_file(root, record):
    folder = sarban_dir(root, create=True)
    text = json.dumps(record, indent=2) + "\n"
    _write_atomic(Path(root) / RECORD_REL, text.encode(), folder=folder)


def _write_atomic(path, data, mode=None, folder=None):
    """Write `data` to `path` through a temp file in the same folder and
    os.replace, so a reader never sees half a file."""
    path = Path(path)
    folder = Path(folder) if folder else path.parent
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".sarban-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def update_record(root, setup_type, now=None, **fields):
    """Lay `fields` over the record for `root` without counting a run.

    With no record yet, one is made with `runs` 0: write_record, at the end of
    a setup run, makes it 1. A record of another type is an error."""
    if setup_type not in TYPES:
        raise ValueError(f"unknown setup type: {setup_type}")
    root = _real(root)
    old = read_record(root)
    if old is not None and old.get("type") not in (None, setup_type):
        raise ValueError(f"this folder was set up as {old['type']}; "
                         "a rerun keeps the type")
    stamp = now or _now()
    record = dict(old or {
        "version": RECORD_VERSION,
        "type": setup_type,
        "root": str(root),
        "created_at": stamp,
        "updated_at": stamp,
        "runs": 0,
    })
    record.update(fields)
    _write_record_file(root, record)
    return record


if __name__ == "__main__":
    print(json.dumps(state(os.getcwd(), Path.home()), indent=2))
