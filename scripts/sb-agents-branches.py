#!/usr/bin/env python3
"""
sb-agents-branches — curses-free git data layer for the branch modal in `./sb agents`.

The Jobs tab shows `📂 <folder> ─ 🌿 <branch>`; the branch name opens a modal that lists
the branches and tags of the repo, switches branch, and merges the current branch into
another one, and pulls a branch (fast-forward only). Everything git-related lives here, so it can be tested against real temp
repos without curses. The dashboard (scripts/sb-agents-dash.py) imports this file via
importlib, the same way it imports sb-agents-views.py and sb-agents-chains.py.

Rules:
- stdlib only, importable by path, never raises to the caller. A failed git call gives an
  empty answer (read functions) or `{"ok": False, ...}` with git's own message (writes).
- Every git call goes through `git()`. Read-only calls pass `--no-optional-locks` so that
  looking never takes the index lock another job may need.
- The write functions take `cwd` with no default: the caller must name the repo.
  `delete_remote_branch` pushes a delete and `pull_branch` fetches; nothing else uses the
  network. Nothing here stashes or creates tags.

Design and assumptions: docs/todos/todo-agents-branch-modal.md.

Plain print for debugging:
    python3 scripts/sb-agents-branches.py [--dir D] [--sort MODE] [--remotes] [--tags]
"""

import argparse
import functools
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SORT_OPENED = "opened"
SORT_CREATED = "created"
SORT_NAME = "name"
SORT_MODES = (SORT_OPENED, SORT_CREATED, SORT_NAME)
SORT_LABELS = {
    SORT_OPENED: "last opened",
    SORT_CREATED: "date created",
    SORT_NAME: "alphabetical",
}
TAG_SORT_NEWEST = "newest"
TAG_SORT_MODES = (TAG_SORT_NEWEST, SORT_NAME)
TAG_SORT_LABELS = {TAG_SORT_NEWEST: "newest", SORT_NAME: "alphabetical"}
MERGE_BASES = ("main", "master")   # the branch "merged" is judged against, first found

READ_TIMEOUT = 15
WRITE_TIMEOUT = 120

_FS = "\x1f"  # field separator in git format strings
_RS = "\x00"  # record separator in git format strings

_CHECKOUT_RE = re.compile(r"^checkout: moving from (\S+) to (\S+)$")


# ── The one git runner ────────────────────────────────────────────────────

def git(cwd, *args, timeout=READ_TIMEOUT, readonly=True):
    """Run `git <args>` in `cwd`. Returns (returncode, stdout, stderr), never raises.

    A timeout gives 124, a git that cannot be started (missing binary, missing folder)
    gives 127; both with a message in stderr. `readonly` adds --no-optional-locks.
    """
    cmd = ["git"]
    if readonly:
        cmd.append("--no-optional-locks")
    cmd.extend(str(a) for a in args)
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_EDITOR"] = "true"
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), env=env, capture_output=True, text=True,
            errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return 124, "", f"git {args[0] if args else ''} timed out after {timeout}s"
    except (OSError, ValueError) as exc:
        return 127, "", f"cannot run git: {exc}"
    return proc.returncode, proc.stdout, proc.stderr


def _safe(fallback):
    """Decorator: a function that never raises. `fallback(exc, *args, **kwargs)` is returned."""
    def wrap(func):
        @functools.wraps(func)
        def inner(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - the contract is "never raises"
                return fallback(exc, *args, **kwargs)
        return inner
    return wrap


def _trim(text):
    return (text or "").strip()


def _int(text, default=0):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return default


def _name_of(branch):
    """The branch name from a list_branches dict or a plain string."""
    if isinstance(branch, dict):
        return branch.get("name") or ""
    return branch or ""


def _is_local_branch(cwd, name):
    if not name:
        return False
    rc, _, _ = git(cwd, "show-ref", "--verify", "--quiet", f"refs/heads/{name}")
    return rc == 0


# ── Read functions ────────────────────────────────────────────────────────

@_safe(lambda exc, *a, **k: False)
def is_repo(cwd):
    """True inside a git work tree."""
    rc, out, _ = git(cwd, "rev-parse", "--is-inside-work-tree")
    return rc == 0 and _trim(out) == "true"


@_safe(lambda exc, *a, **k: "")
def current_branch(cwd):
    """The checked-out branch, "" when HEAD is detached or this is not a repo."""
    rc, out, _ = git(cwd, "symbolic-ref", "--short", "-q", "HEAD")
    return _trim(out) if rc == 0 else ""


@_safe(lambda exc, *a, **k: {})
def checkout_times(cwd):
    """{branch: unix time it was last open}, read from the HEAD reflog.

    A `checkout: moving from A to B` line at time t means A was open until t and B from t,
    so both count as opened at t. The newest time per name wins.
    """
    rc, out, _ = git(cwd, "reflog", "show", "HEAD", "--date=unix", "--format=%gd" + _FS + "%gs")
    if rc != 0:
        return {}
    times = {}
    for line in out.splitlines():
        stamp, _, subject = line.partition(_FS)
        m = _CHECKOUT_RE.match(subject)
        if not m:
            continue
        when = _int(stamp[stamp.find("{") + 1:stamp.rfind("}")]) if "{" in stamp else 0
        if not when:
            continue
        for name in m.groups():
            if when > times.get(name, 0):
                times[name] = when
    return times


def _common_dir(cwd):
    rc, out, _ = git(cwd, "rev-parse", "--git-common-dir")
    if rc != 0 or not _trim(out):
        return None
    path = Path(_trim(out))
    return path if path.is_absolute() else Path(cwd) / path


@_safe(lambda exc, *a, **k: {})
def created_times(cwd, branches):
    """{name: unix time} from the first line of each branch's own reflog file.

    `branches` is a list of names or list_branches dicts (a remote branch has "remote").
    Git keeps no creation date and old reflog entries expire: a branch with no reflog file
    (or an empty one) has no entry.
    """
    common = _common_dir(cwd)
    if common is None:
        return {}
    times = {}
    for item in branches or []:
        name = _name_of(item)
        if not name:
            continue
        kind = "remotes" if isinstance(item, dict) and item.get("remote") else "heads"
        path = common / "logs" / "refs" / kind / name
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                first = fh.readline()
        except OSError:
            continue
        head = first.split("\t", 1)[0].split()
        # "<old> <new> Name <email> <unix time> <tz>"
        when = _int(head[-2]) if len(head) >= 2 else 0
        if when:
            times[name] = when
    return times


@_safe(lambda exc, *a, **k: [])
def list_branches(cwd, remotes=False):
    """Every local branch, plus every remote branch when `remotes`. No cap.

    Each is a dict: name (`main`, `origin/main`), short (the name without the remote),
    remote, current, sha, commit_at, author, subject, upstream, opened_at, created_at,
    merged. `<remote>/HEAD` is never listed. opened_at / created_at are 0 when git has no
    record. merged is True when the branch's tip is in the history of the merge base
    (`merge_base`), False when not, None for the base itself or when there is no base.
    """
    refs = ["refs/heads"] + (["refs/remotes"] if remotes else [])
    fmt = _FS.join(("%(refname)", "%(HEAD)", "%(objectname)", "%(committerdate:unix)",
                    "%(authorname)", "%(subject)", "%(upstream:short)")) + "%00"
    rc, out, _ = git(cwd, "for-each-ref", "--format=" + fmt, *refs)
    if rc != 0:
        return []
    found = []
    for record in out.split(_RS):
        record = record.strip("\n")
        if not record:
            continue
        parts = record.split(_FS)
        if len(parts) < 7:
            continue
        ref, head, sha, stamp, author, subject, upstream = parts[:7]
        if ref.startswith("refs/heads/"):
            name, is_remote = ref[len("refs/heads/"):], False
            short = name
        elif ref.startswith("refs/remotes/"):
            name, is_remote = ref[len("refs/remotes/"):], True
            if "/" not in name or name.endswith("/HEAD"):
                continue
            short = name.split("/", 1)[1]
        else:
            continue
        found.append({
            "name": name, "short": short, "remote": is_remote,
            "current": head.strip() == "*" and not is_remote,
            "sha": sha, "commit_at": _int(stamp), "author": author, "subject": subject,
            "upstream": upstream, "opened_at": 0, "created_at": 0, "merged": None,
        })
    opened = checkout_times(cwd)
    created = created_times(cwd, found)
    base = merge_base(cwd)
    merged = merged_names(cwd, base["ref"], remotes=remotes) if base else set()
    for b in found:
        if not b["remote"]:
            b["opened_at"] = opened.get(b["name"], 0)
        b["created_at"] = created.get(b["name"], 0)
        if base and b["name"] != base["name"]:
            b["merged"] = b["name"] in merged
    return found


@_safe(lambda exc, *a, **k: None)
def merge_base(cwd):
    """The branch "merged" is judged against: {"name", "ref"}, or None.

    The first of MERGE_BASES (`main`, then `master`) that exists, as a local branch, else
    as `origin/<name>`. So a repo with only `master` is judged against `master`.
    """
    for short in MERGE_BASES:
        for ref, name in ((f"refs/heads/{short}", short),
                          (f"refs/remotes/origin/{short}", f"origin/{short}")):
            rc, _, _ = git(cwd, "show-ref", "--verify", "--quiet", ref)
            if rc == 0:
                return {"name": name, "ref": ref}
    return None


@_safe(lambda exc, *a, **k: set())
def merged_names(cwd, base_ref, remotes=False):
    """Names (as list_branches gives them) of the branches whose tip is in the history of
    `base_ref`, i.e. `git branch --merged`. A branch merged by squash or rebase has new
    commits, so git cannot see it as merged."""
    if not base_ref:
        return set()
    refs = ["refs/heads"] + (["refs/remotes"] if remotes else [])
    rc, out, _ = git(cwd, "for-each-ref", f"--merged={base_ref}", "--format=%(refname)",
                     *refs)
    if rc != 0:
        return set()
    names = set()
    for ref in out.splitlines():
        for prefix in ("refs/heads/", "refs/remotes/"):
            if ref.startswith(prefix):
                names.add(ref[len(prefix):])
    return names


def sort_branches(branches, mode):
    """A new, sorted list. Ties break by name.

    opened: the current branch first, then max(opened_at, commit_at), newest first.
    created: created_at (commit_at when unknown), newest first.
    name: case-insensitive; local branches before remote ones.
    """
    items = list(branches or [])
    try:
        if mode == SORT_CREATED:
            return sorted(items, key=lambda b: (-(b.get("created_at") or b.get("commit_at") or 0),
                                                b.get("name", "")))
        if mode == SORT_NAME:
            return sorted(items, key=lambda b: (bool(b.get("remote")),
                                                b.get("name", "").casefold(), b.get("name", "")))
        return sorted(items, key=lambda b: (
            not b.get("current"),
            -max(b.get("opened_at") or 0, b.get("commit_at") or 0),
            b.get("name", "")))
    except Exception:  # noqa: BLE001 - never raises: keep the order we were given
        return items


@_safe(lambda exc, *a, **k: "")
def default_branch(cwd, branches=None):
    """The default branch: local `main`, else the local branch `origin/HEAD` points at,
    else local `master`, else "" (none)."""
    if branches is None:
        branches = list_branches(cwd)
    local = {_name_of(b) for b in branches if not (isinstance(b, dict) and b.get("remote"))}
    if "main" in local:
        return "main"
    rc, out, _ = git(cwd, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    target = _trim(out)
    if rc == 0 and target.startswith("origin/") and target[len("origin/"):] in local:
        return target[len("origin/"):]
    if "master" in local:
        return "master"
    return ""


def merge_target_default(current, branches, default, cursor=None):
    """The branch the merge picker starts on, "" when there is no other local branch.

    The default branch when the current branch is not it. Otherwise the branch under the
    cursor if it is a local branch other than the current one, else the first local branch
    in the list's order other than the current one.
    """
    local = [_name_of(b) for b in branches or []
             if not (isinstance(b, dict) and b.get("remote"))]
    others = [n for n in local if n and n != current]
    if default and default != current and default in local:
        return default
    under = _name_of(cursor)
    if isinstance(cursor, dict) and cursor.get("remote"):
        under = ""
    if under and under != current and under in local:
        return under
    return others[0] if others else ""


@_safe(lambda exc, *a, **k: [])
def list_tags(cwd):
    """Every tag: name, at (creator date, unix), sha (the commit), subject, annotated."""
    fmt = _FS.join(("%(refname)", "%(creatordate:unix)", "%(objectname)", "%(objecttype)",
                    "%(subject)", "%(*objectname)")) + "%00"
    rc, out, _ = git(cwd, "for-each-ref", "--format=" + fmt, "refs/tags")
    if rc != 0:
        return []
    tags = []
    for record in out.split(_RS):
        record = record.strip("\n")
        if not record:
            continue
        parts = record.split(_FS)
        if len(parts) < 6:
            continue
        ref, stamp, sha, kind, subject, target = parts[:6]
        if not ref.startswith("refs/tags/"):
            continue
        tags.append({
            "name": ref[len("refs/tags/"):], "at": _int(stamp),
            "sha": target or sha, "subject": subject, "annotated": kind == "tag",
        })
    return tags


@_safe(lambda exc, *a, **k: None)
def latest_tag(cwd):
    """{"name", "distance"} for the nearest tag in the history of HEAD, or None.

    distance is the number of commits between that tag and HEAD (0 at HEAD).
    """
    rc, out, _ = git(cwd, "describe", "--tags", "--abbrev=0", "HEAD")
    name = _trim(out)
    if rc != 0 or not name:
        return None
    rc, out, _ = git(cwd, "rev-list", "--count", f"refs/tags/{name}..HEAD")
    return {"name": name, "distance": _int(out) if rc == 0 else 0}


def sort_tags(tags, mode):
    """A new, sorted list. newest: by date, newest first. name: case-insensitive."""
    items = list(tags or [])
    try:
        if mode == SORT_NAME:
            return sorted(items, key=lambda t: (t.get("name", "").casefold(), t.get("name", "")))
        return sorted(items, key=lambda t: (-(t.get("at") or 0), t.get("name", "").casefold()))
    except Exception:  # noqa: BLE001
        return items


@_safe(lambda exc, *a, **k: [])
def dirty_files(cwd):
    """Paths of tracked files with uncommitted changes (untracked files do not count)."""
    rc, out, _ = git(cwd, "status", "--porcelain", "-z", "--untracked-files=no")
    if rc != 0:
        return []
    paths = []
    entries = out.split(_RS)
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC" or entry[1] in "RC":
            i += 1  # a rename or copy is followed by its original path
    return paths


@_safe(lambda exc, *a, **k: False)
def merge_in_progress(cwd):
    """True when a merge has stopped and is waiting (MERGE_HEAD exists)."""
    rc, _, _ = git(cwd, "rev-parse", "-q", "--verify", "MERGE_HEAD")
    return rc == 0


# ── Write functions ───────────────────────────────────────────────────────

def _write(cwd, *args):
    return git(cwd, *args, timeout=WRITE_TIMEOUT, readonly=False)


def _message(rc, out, err):
    text = _trim(err) or _trim(out)
    return text if text or rc == 0 else f"git exited with {rc}"


@_safe(lambda exc, cwd, branch, *a, **k: {
    "ok": False, "branch": _name_of(branch), "message": f"switch failed: {exc}"})
def switch_branch(cwd, branch):
    """Switch to a branch: a list_branches dict or a local name.

    A local branch: `git switch <name>`. A remote one: `git switch <short>` when that local
    branch exists, else `git switch --track <name>`. Returns {"ok", "branch", "message"};
    on failure `message` is git's own text, trimmed. Never stashes: git refuses a switch
    that would overwrite changes.
    """
    name = _name_of(branch)
    if not name:
        return {"ok": False, "branch": "", "message": "No branch given"}
    remote = isinstance(branch, dict) and bool(branch.get("remote"))
    if remote:
        short = branch.get("short") or name.split("/", 1)[-1]
        if _is_local_branch(cwd, short):
            target, args = short, ("switch", short)
        else:
            target, args = short, ("switch", "--track", name)
    else:
        target, args = name, ("switch", name)
    rc, out, err = _write(cwd, *args)
    return {"ok": rc == 0, "branch": target, "message": _message(rc, out, err)}


def _merge_result(ok, stage, source, target, message, **extra):
    result = {"ok": ok, "stage": stage, "source": source, "target": target, "message": message}
    result.update(extra)
    return result


@_safe(lambda exc, cwd, target, *a, **k: _merge_result(
    False, "refused", "", target or "", f"merge failed: {exc}"))
def merge_into(cwd, target):
    """Merge the current branch into `target`, leaving `target` checked out.

    Git merges into the checked-out branch, so this is `git switch <target>` then
    `git merge --no-edit <source>`. Returns {"ok", "stage", "source", "target", "message"}:
    - refused: nothing was run (not on a branch, target is the current branch or not a local
      branch, a merge is already in progress, or tracked files have uncommitted changes)
    - switch: the switch to the target failed; still on the source
    - done: merged (also `fast_forward`, `already`); now on the target
    - conflict: the merge stopped with conflicts, nothing undone, now on the target
      (also `conflicts`, the files); call abort_merge to go back
    - merge: the merge failed for another reason; switched back to the source
    """
    source = current_branch(cwd)
    target = _name_of(target)

    def refused(why):
        return _merge_result(False, "refused", source, target, why)

    if not source:
        return refused("Not on a branch: check one out first")
    if not target or target == source:
        return refused("Pick a branch other than the current one")
    if not _is_local_branch(cwd, target):
        return refused(f"{target} is not a local branch")
    if merge_in_progress(cwd):
        return refused("A merge is already in progress")
    dirty = dirty_files(cwd)
    if dirty:
        return refused(f"{len(dirty)} tracked file(s) have uncommitted changes: "
                       "commit or discard them first")

    rc, out, err = _write(cwd, "switch", target)
    if rc != 0:
        return _merge_result(False, "switch", source, target, _message(rc, out, err))
    before = _trim(git(cwd, "rev-parse", "HEAD")[1])
    source_sha = _trim(git(cwd, "rev-parse", f"refs/heads/{source}")[1])

    rc, out, err = _write(cwd, "merge", "--no-edit", source)
    text = "\n".join(t for t in (_trim(out), _trim(err)) if t)
    if rc == 0:
        after = _trim(git(cwd, "rev-parse", "HEAD")[1])
        return _merge_result(True, "done", source, target, text or "Merged",
                             already=after == before,
                             fast_forward=after != before and after == source_sha)
    if merge_in_progress(cwd):
        _, files, _ = git(cwd, "diff", "--name-only", "--diff-filter=U")
        return _merge_result(False, "conflict", source, target, text,
                             conflicts=[f for f in files.splitlines() if f])
    back_rc, back_out, back_err = _write(cwd, "switch", source)
    if back_rc != 0:
        text += f"\nCould not switch back to {source}: {_message(back_rc, back_out, back_err)}"
    return _merge_result(False, "merge", source, target, text)


@_safe(lambda exc, *a, **k: None)
def pull_source(cwd, name):
    """(remote, branch on that remote) the local branch `name` pulls from: its upstream,
    else `origin/<name>` when that exists. None when there is neither."""
    name = _name_of(name)
    if not name:
        return None
    rc, out, _ = git(cwd, "for-each-ref",
                     "--format=%(upstream:remotename)" + _FS + "%(upstream:remoteref)",
                     f"refs/heads/{name}")
    remote, _, ref = out.rstrip("\n").partition(_FS) if rc == 0 else ("", "", "")
    if remote and remote != "." and ref.startswith("refs/heads/"):
        return remote, ref[len("refs/heads/"):]
    rc, _, _ = git(cwd, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{name}")
    return ("origin", name) if rc == 0 else None


def _pull_result(ok, branch, message, before="", after="", cwd=None):
    commits = 0
    if ok and cwd is not None and before and after and before != after:
        commits = _int(git(cwd, "rev-list", "--count", f"{before}..{after}")[1])
    return {"ok": ok, "branch": branch, "message": message,
            "updated": bool(ok and before != after), "commits": commits}


@_safe(lambda exc, cwd, name, *a, **k: _pull_result(False, _name_of(name), f"pull failed: {exc}"))
def pull_branch(cwd, name):
    """Bring a branch up to date with its remote, fast-forward only.

    A local branch pulls from `pull_source`: `git pull --ff-only <remote> <branch>` when it
    is checked out here, else `git fetch <remote> <branch>:<name>` (git refuses that when
    the branch is not a fast-forward or is checked out in another worktree). A remote
    branch (`origin/main`, no local one of that name) is fetched. Returns {"ok", "branch",
    "message", "updated", "commits"}: commits is the number of new commits.
    """
    name = _name_of(name)
    if not name:
        return _pull_result(False, "", "No branch given")
    if not _is_local_branch(cwd, name):
        remote, _, short = name.partition("/")
        rc, _, _ = git(cwd, "show-ref", "--verify", "--quiet", f"refs/remotes/{name}")
        if rc != 0 or not short:
            return _pull_result(False, name, f"{name} is not a branch")
        ref = f"refs/remotes/{name}"
        before = _trim(git(cwd, "rev-parse", ref)[1])
        rc, out, err = _write(cwd, "fetch", remote, short)
        after = _trim(git(cwd, "rev-parse", ref)[1])
        return _pull_result(rc == 0, name, _message(rc, out, err), before, after, cwd)
    source = pull_source(cwd, name)
    if not source:
        return _pull_result(False, name, f"{name} has no remote branch to pull from")
    remote, upstream = source
    ref = f"refs/heads/{name}"
    before = _trim(git(cwd, "rev-parse", ref)[1])
    if current_branch(cwd) == name:
        rc, out, err = _write(cwd, "pull", "--ff-only", "--no-rebase", remote, upstream)
    else:
        rc, out, err = _write(cwd, "fetch", remote, f"refs/heads/{upstream}:{ref}")
    after = _trim(git(cwd, "rev-parse", ref)[1])
    return _pull_result(rc == 0, name, _message(rc, out, err), before, after, cwd)


@_safe(lambda exc, cwd, name, *a, **k: {
    "ok": False, "branch": _name_of(name), "message": f"delete failed: {exc}", "unmerged": False})
def delete_local_branch(cwd, name, force=False):
    """Delete a local branch. `force` uses -D (even when the branch is not fully merged).

    Returns {"ok", "branch", "message", "unmerged"}: `unmerged` is True when `-d` failed
    because git says the branch is not fully merged.
    """
    name = _name_of(name)
    if not name:
        return {"ok": False, "branch": "", "message": "No branch given", "unmerged": False}
    if current_branch(cwd) == name:
        return {"ok": False, "branch": name,
                "message": "Cannot delete the checked-out branch", "unmerged": False}
    if not _is_local_branch(cwd, name):
        return {"ok": False, "branch": name,
                "message": f"{name} is not a local branch", "unmerged": False}
    flag = "-D" if force else "-d"
    rc, out, err = _write(cwd, "branch", flag, name)
    msg = _message(rc, out, err)
    unmerged = rc != 0 and "not fully merged" in msg.lower()
    return {"ok": rc == 0, "branch": name, "message": msg, "unmerged": unmerged}


@_safe(lambda exc, cwd, remote, branch, *a, **k: {
    "ok": False, "remote": remote or "", "branch": branch or "",
    "message": f"delete failed: {exc}"})
def delete_remote_branch(cwd, remote, branch):
    """Delete a branch from a remote: `git push <remote> --delete <branch>`.

    Returns {"ok", "remote", "branch", "message"}.
    """
    if not remote or not branch:
        return {"ok": False, "remote": remote or "", "branch": branch or "",
                "message": "No remote or branch given"}
    rc, out, err = _write(cwd, "push", remote, "--delete", branch)
    return {"ok": rc == 0, "remote": remote, "branch": branch,
            "message": _message(rc, out, err)}


@_safe(lambda exc, cwd, back_to, *a, **k: {"ok": False, "message": f"abort failed: {exc}"})
def abort_merge(cwd, back_to):
    """`git merge --abort`, then `git switch <back_to>`. Returns {"ok", "message"}."""
    rc, out, err = _write(cwd, "merge", "--abort")
    if rc != 0:
        return {"ok": False, "message": _message(rc, out, err)}
    if back_to:
        rc, out, err = _write(cwd, "switch", _name_of(back_to))
        if rc != 0:
            return {"ok": False, "message": "Merge aborted, but " + _message(rc, out, err)}
    return {"ok": True, "message": f"Merge aborted; back on {_name_of(back_to)}"
            if back_to else "Merge aborted"}


# ── Plain listing ─────────────────────────────────────────────────────────

def age_text(when, now=None):
    """A short age: `now`, `5m`, `2h`, `3d`, `4w`, `5mo`, `2y`. "" when `when` is 0."""
    if not when:
        return ""
    secs = max(0, int(now if now is not None else time.time()) - int(when))
    for limit, unit, size in ((60, "", 0), (3600, "m", 60), (86400, "h", 3600),
                              (7 * 86400, "d", 86400), (30 * 86400, "w", 7 * 86400),
                              (365 * 86400, "mo", 30 * 86400)):
        if secs < limit:
            return "now" if not unit else f"{secs // size}{unit}"
    return f"{secs // (365 * 86400)}y"


def render_branches(branches, mode=SORT_OPENED, now=None):
    """The listing as plain rows, in the order `sort_branches` gives for `mode`."""
    lines = []
    for b in sort_branches(branches, mode):
        when = (b.get("created_at") or b.get("commit_at")) if mode == SORT_CREATED \
            else (max(b.get("opened_at") or 0, b.get("commit_at") or 0)
                  if mode == SORT_OPENED else b.get("commit_at"))
        lines.append("{mark} {name}  {age}  {author}  {subject}".format(
            mark="●" if b.get("current") else " ", name=b.get("name", ""),
            age=age_text(when, now), author=b.get("author", ""), subject=b.get("subject", "")
        ).rstrip())
    return "\n".join(lines)


def render_tags(tags, latest, mode=TAG_SORT_NEWEST, now=None):
    """Tags as plain rows under a header that names the latest tag in the history of HEAD."""
    if latest is None:
        header = "No tag in the history of HEAD"
    elif latest["distance"] == 0:
        header = f"Latest tag in history: {latest['name']} (at HEAD)"
    else:
        header = (f"Latest tag in history: {latest['name']} "
                  f"({latest['distance']} commits before HEAD)")
    lines = [header]
    for t in sort_tags(tags, mode):
        mark = "◆" if latest and t["name"] == latest["name"] else " "
        lines.append(f"{mark} {t['name']}  {age_text(t.get('at'), now)}  {t.get('subject', '')}"
                     .rstrip())
    if not tags:
        lines.append("No tags")
    return "\n".join(lines)


def _main(argv):
    parser = argparse.ArgumentParser(description="List the branches or tags of a git repo.")
    parser.add_argument("--dir", default=os.getcwd(), help="repo folder (default: here)")
    parser.add_argument("--sort", default=None,
                        help="branches: " + ", ".join(SORT_MODES)
                        + "; tags: " + ", ".join(TAG_SORT_MODES))
    parser.add_argument("--remotes", action="store_true", help="include remote branches")
    parser.add_argument("--tags", action="store_true", help="list tags instead of branches")
    args = parser.parse_args(argv)
    if not is_repo(args.dir):
        print(f"Not a git repository: {args.dir}", file=sys.stderr)
        return 1
    modes = TAG_SORT_MODES if args.tags else SORT_MODES
    mode = args.sort or modes[0]
    if mode not in modes:
        print(f"Unknown sort {mode!r}; use one of: {', '.join(modes)}", file=sys.stderr)
        return 2
    if args.tags:
        print(render_tags(list_tags(args.dir), latest_tag(args.dir), mode))
    else:
        print(render_branches(list_branches(args.dir, remotes=args.remotes), mode))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
