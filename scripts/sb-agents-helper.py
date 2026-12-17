#!/usr/bin/env python3
"""
sb-agents-helper — JSON-heavy operations for the sb agents CLI.

Called by scripts/sb-agents (bash wrapper). Not intended for direct use.
Subcommands mirror the bash wrapper's dispatch: list, tag, archive, restore,
prompts, rename, zombies, pins, doctor. Chain-runner helpers: wrap-prompt,
devin-sessions, devin-state.
"""

import argparse
import contextlib
import fcntl
import functools
import importlib.util
import json
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

# ── Paths ───────────────────────────────────────────────────────────────────

# WORKSPACE is the code root: the folder that holds scripts/sb-agents. It is a
# Sarban checkout (checkout mode, `./sb agents`) or a copy unpacked from the
# `sbagents` bundle (bundle mode: BUNDLE_MARKER sits in its root). The mode
# comes from the code's own location only, never from an env switch, because
# detached watchers, tmux panes and launched jobs inherit the environment.
# The project is the folder the command is started in (os.getcwd()).
WORKSPACE = Path(__file__).resolve().parent.parent
WORKSPACE_STR = str(WORKSPACE)
SCRIPT_DIR = Path(__file__).resolve().parent
HELPER_PATH = Path(__file__).resolve()
BUNDLE_MARKER = ".sbagents-bundle.json"


@functools.lru_cache(maxsize=1)
def bundle_info():
    """The bundle marker's JSON as a dict in bundle mode, else None."""
    try:
        data = json.loads((WORKSPACE / BUNDLE_MARKER).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def config_dir():
    """User-level Sarban settings used when there is no checkout to read:
    $SBAGENTS_CONFIG_DIR, else ${XDG_CONFIG_HOME:-~/.config}/sarban."""
    raw = os.environ.get("SBAGENTS_CONFIG_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return Path(xdg).expanduser() / "sarban" if xdg else Path.home() / ".config" / "sarban"


def is_sarban_workspace(path):
    """True when `path` is a Sarban checkout (has `sb` and scripts/sb-agents)."""
    path = Path(path)
    return (path / "sb").is_file() and (path / "scripts" / "sb-agents").is_file()


def bundle_source_root():
    """The checkout a bundle was built from, when the manifest names one; else None."""
    raw = (bundle_info() or {}).get("source_root") or ""
    return Path(raw) if isinstance(raw, str) and raw else None


def settings_root():
    """The Sarban checkout whose settings apply: WORKSPACE in checkout mode,
    the bundle's source_root while it is still a checkout, else None."""
    if bundle_info() is None:
        return WORKSPACE
    src = bundle_source_root()
    return src if src is not None and is_sarban_workspace(src) else None


def categories_file():
    """Category registry. Checkout mode: <checkout>/.claude/agent-categories.txt.
    Bundle mode: <config dir>/agent-categories.txt when it exists, else the
    copy shipped in the bundle at the same place as in a checkout."""
    shipped = WORKSPACE / ".claude" / "agent-categories.txt"
    if bundle_info() is None:
        return shipped
    override = config_dir() / "agent-categories.txt"
    return override if override.is_file() else shipped


def project_tmp_dir(project_dir=None, create=False):
    """Per-project temp folder of the dashboard: <project>/tmp in a Sarban
    workspace (gitignored there), else <project>/.sarban. Nothing is made
    unless create=True; then the folder is made, and a .sarban folder gets a
    .gitignore holding `*` when it has none, so the host repo stays clean."""
    project = Path(project_dir or os.getcwd())
    if is_sarban_workspace(project):
        return _ensure_dir(project / "tmp") if create else project / "tmp"
    path = project / ".sarban"
    if create:
        _ensure_dir(path)
        ignore = path / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n")
    return path


def _ensure_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    return path


CATEGORIES_FILE = categories_file()

DEFAULT_JOBS_DIR = Path.home() / ".claude" / "jobs"
DEFAULT_SIDECAR = Path.home() / ".claude" / "aiw-agents-meta.json"
DEFAULT_ARCHIVE_DIR = Path.home() / ".claude" / "jobs-archive"
DEFAULT_ARCHIVE_LOG = Path.home() / ".claude" / "aiw-agents-archive.log"
# SB_AGENTS_DASH_PREFS points tests and manual runs at their own prefs file.
DASH_PREFS_FILE = Path(
    os.environ.get("SB_AGENTS_DASH_PREFS")
    or Path.home() / ".claude" / "aiw-dash-prefs.json"
).expanduser()


def read_env_file(path):
    """KEY=VALUE pairs from a dotenv file; {} when unreadable."""
    env = {}
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return env
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        env[key.strip()] = value
    return env


def workspace_env_path():
    """The .env with Jira / Slack / username settings: $SB_AGENTS_ENV_FILE,
    else <checkout>/.env in checkout mode. Bundle mode: <source_root>/.env
    when that file exists, else <config dir>/.env."""
    raw = os.environ.get("SB_AGENTS_ENV_FILE", "").strip()
    if raw:
        return Path(raw)
    if bundle_info() is None:
        return WORKSPACE / ".env"
    src = bundle_source_root()
    if src is not None and (src / ".env").is_file():
        return src / ".env"
    return config_dir() / ".env"


_SETUP_MODULE = None


def _setup_module():
    """scripts/sb-agents-setup.py: setup state, records and the folder file."""
    global _SETUP_MODULE
    if _SETUP_MODULE is None:
        spec = importlib.util.spec_from_file_location(
            "sb_agents_setup", SCRIPT_DIR / "sb-agents-setup.py"
        )
        _SETUP_MODULE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_SETUP_MODULE)
    return _SETUP_MODULE


# How long project_env_path() keeps its answer for one folder. The answer
# walks up the disk, and env_value() is called often.
SETTINGS_CACHE_SECS = 5.0
_PROJECT_ENV_CACHE = {}


def drop_settings_cache():
    """Forget project_env_path()'s answers (after a setup run)."""
    _PROJECT_ENV_CACHE.clear()


def project_env_path():
    """The folder file (<root>/.sarban/.env) of the set-up project that covers
    the current folder, when it exists. None in a Sarban checkout, when
    $SB_AGENTS_ENV_FILE is set, and when no set-up project covers the folder."""
    if os.environ.get("SB_AGENTS_ENV_FILE", "").strip():
        return None
    cwd = os.getcwd()
    now = time.monotonic()
    hit = _PROJECT_ENV_CACHE.get(cwd)
    if hit is not None and now - hit[0] < SETTINGS_CACHE_SECS:
        return hit[1]
    path = _setup_module().project_env(cwd, Path.home())
    _PROJECT_ENV_CACHE[cwd] = (now, path)
    return path


def env_values():
    """The settings as one dict: the base file's pairs with the folder file's
    laid over them. A key the folder file has wins even when its value is
    empty (a setting the user said not to use in this folder)."""
    values = read_env_file(workspace_env_path())
    folder = project_env_path()
    if folder is not None:
        values.update(read_env_file(folder))
    return values


def env_value(key):
    """A setting: the process environment, then env_values()."""
    return os.environ.get(key) or env_values().get(key, "")


def env_write_path(key):
    """Where a setting is saved: the folder file when it already has `key`,
    else the base file (workspace_env_path())."""
    folder = project_env_path()
    if folder is not None and key in read_env_file(folder):
        return folder
    return workspace_env_path()


def env_write_paths_text(keys):
    """Where `keys` are saved, for a message: the env_write_path of each,
    each path once, joined with ` and `."""
    paths = []
    for key in keys:
        path = str(env_write_path(key))
        if path not in paths:
            paths.append(path)
    return " and ".join(paths)


def _write_env_by_key(updates):
    """Write each KEY=VALUE to env_write_path(KEY). Returns the paths written."""
    by_path = {}
    for key, value in updates.items():
        by_path.setdefault(env_write_path(key), {})[key] = value
    for path, values in by_path.items():
        write_env_values(path, values)
    return list(by_path)


USERNAME_KEY = "username"


def write_env_values(path, updates):
    """Set KEY=VALUE lines in a dotenv file in place, appending keys it lacks.
    Comments, blank lines and other keys are left untouched."""
    path = Path(path)
    created = not path.exists()
    try:
        lines = path.read_text().splitlines()
    except OSError:
        lines = []
    pending = dict(updates)
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in pending:
            lines[i] = f"{key}={pending.pop(key)}"
    lines += [f"{k}={v}" for k, v in pending.items()]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    if created:
        path.chmod(0o600)


def username():
    """Shared handle (GitHub / Slack / elsewhere) from env or .env; '' when unset."""
    return env_value(USERNAME_KEY).strip().lstrip("@")


def save_username(value, path=None):
    """Write username= to .env, also filling github_username= when it is unset.
    Returns the sorted list of keys written. Without `path` each key goes to
    env_write_path(key), and github_username counts as set when any settings
    file gives it a value."""
    value = value.strip().lstrip("@")
    updates = {USERNAME_KEY: value}
    have = read_env_file(path) if path else env_values()
    if value and not have.get("github_username"):
        updates["github_username"] = value
    if path:
        write_env_values(path, updates)
    else:
        _write_env_by_key(updates)
    return sorted(updates)


JIRA_EMAIL_KEY = "JIRA_EMAIL"
JIRA_TOKEN_KEY = "JIRA_API_TOKEN"


def save_jira_credentials(email, token, path=None):
    """Write JIRA_EMAIL / JIRA_API_TOKEN to .env. A None token keeps the
    existing one. Returns the sorted list of keys written. Without `path`
    each key goes to env_write_path(key)."""
    updates = {JIRA_EMAIL_KEY: email.strip()}
    if token is not None:
        updates[JIRA_TOKEN_KEY] = token.strip()
    if path:
        write_env_values(path, updates)
    else:
        _write_env_by_key(updates)
    return sorted(updates)


SLACK_USER_TOKEN_KEY = "SLACK_USER_TOKEN"


def save_slack_user_token(token, path=None):
    """Write SLACK_USER_TOKEN to .env (env_write_path without `path`).
    Returns the sorted list of keys written."""
    path = path or env_write_path(SLACK_USER_TOKEN_KEY)
    write_env_values(path, {SLACK_USER_TOKEN_KEY: token.strip()})
    return [SLACK_USER_TOKEN_KEY]


# ── Chain regex ─────────────────────────────────────────────────────────────

CHAIN_RE = re.compile(r"^(.*) Chain \[(\d+)/(\d+)\]\s*(.*)")
CHAIN_RE_BARE = re.compile(r"^(.+) \[(\d+)/(\d+)\]\s*(.*)")


def match_chain(name):
    """Match a job name against chain patterns.

    Tries the explicit 'Chain' format first, then the bare [n/m] format.
    Returns the match object or None.
    """
    return CHAIN_RE.match(name) or CHAIN_RE_BARE.match(name)


# ── Category auto-detection ─────────────────────────────────────────────────

JIRA_KEY_RE = re.compile(r"\b([A-Z]{2,}-\d+)\b")

# Static mapping: patterns in the name → category (checked in order)
CATEGORY_RULES = [
    (re.compile(r"(?:\bChain\s+)?\[\d+/\d+\]"), "C"),
    (re.compile(r"\b(PR|pull request)\b", re.IGNORECASE), "PR"),
    (re.compile(r"\breview\b", re.IGNORECASE), "REVIEW"),
    (re.compile(r"\bstandup\b", re.IGNORECASE), "INSIGHTS"),
    (re.compile(r"\bbriefing\b", re.IGNORECASE), "INSIGHTS"),
    (re.compile(r"\binsights?\b", re.IGNORECASE), "INSIGHTS"),
    (re.compile(r"\bslack\b", re.IGNORECASE), "SLACK"),
    (re.compile(r"\bjira\b", re.IGNORECASE), "JIRA"),
    (re.compile(r"\bwcag\b", re.IGNORECASE), "WCAG"),
    (re.compile(r"\[AIW\]", re.IGNORECASE), "AIW"),
    (re.compile(r"\[CLAUDE\]", re.IGNORECASE), "CLAUDE"),
]


def resolve_paths(args):
    """Resolve jobs_dir, sidecar, archive_dir, archive_log from args/env."""
    jobs_dir = Path(
        os.environ.get("SB_AGENTS_JOBS_DIR", "")
        or getattr(args, "jobs_dir", "")
        or str(DEFAULT_JOBS_DIR)
    )
    sidecar = Path(
        os.environ.get("SB_AGENTS_SIDECAR", "")
        or getattr(args, "sidecar", "")
        or str(DEFAULT_SIDECAR)
    )
    archive_dir = Path(
        os.environ.get("SB_AGENTS_ARCHIVE_DIR", "")
        or getattr(args, "archive_dir", "")
        or str(DEFAULT_ARCHIVE_DIR)
    )
    archive_log = Path(
        os.environ.get("SB_AGENTS_ARCHIVE_LOG", "")
        or getattr(args, "archive_log", "")
        or str(DEFAULT_ARCHIVE_LOG)
    )
    return jobs_dir, sidecar, archive_dir, archive_log


# ── Sidecar I/O ────────────────────────────────────────────────────────────

def load_sidecar(path):
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return {}


def save_sidecar(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


@contextlib.contextmanager
def meta_lock(jobs_dir):
    """Exclusive flock held across every sidecar / groups.json read-modify-write
    (the dash and the detached queue watcher both write them)."""
    Path(jobs_dir).mkdir(parents=True, exist_ok=True)
    with open(Path(jobs_dir) / "meta.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


# ── PR ↔ job link caches (written by the dashboard, read by doctor/hooks) ──

PR_LINKS_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-pr-links.json"
REPO_ABBREVS_FILE = Path.home() / ".claude" / "aiw-repo-abbrevs.json"


def pr_links_cache_path():
    raw = os.environ.get("SB_AGENTS_PR_LINKS_CACHE", "").strip()
    return Path(raw) if raw else PR_LINKS_CACHE_FILE


def _clean_scan(raw):
    scan = {}
    for jid, entry in (raw or {}).items():
        if (isinstance(entry, dict)
                and isinstance(entry.get("path"), str)
                and isinstance(entry.get("offset"), int)
                and isinstance(entry.get("urls"), list)):
            scan[jid] = {
                "path": entry["path"],
                "offset": entry["offset"],
                "urls": [u for u in entry["urls"] if isinstance(u, str)],
            }
    return scan


def load_pr_links_data(path=None):
    """{"scan", "links", "abbrevs", "abbrevs_prev"} from disk (v1 flat files
    migrate into scan); empties on any problem."""
    empty = {"scan": {}, "links": {}, "abbrevs": {}, "abbrevs_prev": {}}
    try:
        data = json.loads((path or pr_links_cache_path()).read_text())
    except (OSError, ValueError):
        return empty
    if not isinstance(data, dict):
        return empty
    if data.get("version") != 2:
        return {**empty, "scan": _clean_scan(data)}
    out = {"scan": _clean_scan(data.get("scan"))}
    for key in ("links", "abbrevs", "abbrevs_prev"):
        out[key] = data[key] if isinstance(data.get(key), dict) else {}
    return out


def load_pr_links_cache(path=None):
    """{job_id: {path, offset, urls}} scan state; {} on any problem."""
    return load_pr_links_data(path)["scan"]


def save_pr_links_cache(scan, links=None, abbrevs=None, path=None,
                        abbrevs_prev=None):
    """Atomic v2 write. Never raises."""
    path = path or pr_links_cache_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({
            "version": 2, "scan": scan,
            "links": links or {}, "abbrevs": abbrevs or {},
            "abbrevs_prev": abbrevs_prev or {},
        }))
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass


LIVE_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-live-cache.json"
# Bump when the transcript parsers change what they count, so stamps worked
# out by the old rules are parsed again. 2: away_summary is not output.
LIVE_CACHE_VERSION = 2


def live_cache_path():
    raw = os.environ.get("SB_AGENTS_LIVE_CACHE", "").strip()
    return Path(raw) if raw else LIVE_CACHE_FILE


class LiveCache(dict):
    """Transcript parse cache; dirty once anything was (re)parsed."""

    dirty = False

    def __setitem__(self, key, value):
        self.dirty = True
        super().__setitem__(key, value)


def load_live_cache(path=None):
    """LiveCache from disk; empty on any problem."""
    cache = LiveCache()
    try:
        data = json.loads((path or live_cache_path()).read_text())
        if data.get("version") != LIVE_CACHE_VERSION:
            return cache
        for tpath, (mtime, size, result) in (data.get("last_ts") or {}).items():
            # stamps must be tuples: the parsers compare against (mtime, size)
            dict.__setitem__(cache, tpath, ((mtime, size), result))
        for tpath, state in (data.get("turns") or {}).items():
            state["stamp"] = tuple(state["stamp"])
            dict.__setitem__(cache, ("turns", tpath), state)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        cache.clear()
    cache.dirty = False
    return cache


def save_live_cache(cache, path=None):
    """Atomic write of the entries whose transcript still exists. Never raises."""
    path = path or live_cache_path()
    last_ts, turns = {}, {}
    for key, value in list(cache.items()):
        if isinstance(key, tuple):
            if key[0] == "turns" and os.path.exists(key[1]):
                turns[key[1]] = value
        elif os.path.exists(key):
            last_ts[key] = [value[0][0], value[0][1], value[1]]
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({
            "version": LIVE_CACHE_VERSION, "last_ts": last_ts, "turns": turns,
        }))
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass
        return
    cache.dirty = False


def merge_abbrev_drift(prev, stored, new):
    """
    abbrevs_prev for a recompute: remember the label a repo had before it
    changed (the oldest one wins), forget repos whose label is back to what
    was remembered or that left the map.
    """
    prev = prev or {}
    out = {r: lbl for r, lbl in prev.items() if new.get(r, lbl) != lbl}
    for repo, label in (stored or {}).items():
        if repo in new and new[repo] != label and repo not in prev:
            out[repo] = label
    return out


JIRA_LINK_KEYS = ("jiraLinks", "jiraUnlinks")


def toggle_jira_link(meta, key, auto_linked):
    """Sidecar meta copy with Jira `key` toggled for the job; `auto_linked`
    = the key would still link by name/prompt/branch, so unlinking is remembered."""
    links = list(meta.get("jiraLinks") or [])
    unlinks = list(meta.get("jiraUnlinks") or [])
    if key in links:
        links.remove(key)
        if auto_linked and key not in unlinks:
            unlinks.append(key)
    elif key in unlinks:
        unlinks.remove(key)
    elif auto_linked:
        unlinks.append(key)
    else:
        links.append(key)
    out = {k: v for k, v in meta.items() if k not in JIRA_LINK_KEYS}
    if links:
        out["jiraLinks"] = links
    if unlinks:
        out["jiraUnlinks"] = unlinks
    return out


def prune_jira_links(sidecar, ids):
    """Drop Jira link overrides for `ids` from the sidecar in place; returns
    how many entries were touched."""
    touched = 0
    for jid in ids:
        meta = sidecar.get(jid)
        if not isinstance(meta, dict) or not any(k in meta for k in JIRA_LINK_KEYS):
            continue
        for k in JIRA_LINK_KEYS:
            meta.pop(k, None)
        if not meta:
            del sidecar[jid]
        touched += 1
    return touched


def prune_pr_links_cache(ids, path=None):
    """Drop `ids` from the cache's scan and links; returns how many ids were
    present. Rewrites the file only when something was removed."""
    ids = set(ids)
    data = load_pr_links_data(path)
    hit = ids & (set(data["scan"]) | set(data["links"]))
    if not hit:
        return 0
    save_pr_links_cache(
        {k: v for k, v in data["scan"].items() if k not in hit},
        {k: v for k, v in data["links"].items() if k not in hit},
        data["abbrevs"], path, data["abbrevs_prev"],
    )
    return len(hit)


def pr_for_job(job_id, path=None):
    """First (highest-priority) PR url linked to the job, else ""."""
    links = load_pr_links_data(path)["links"]
    entries = links.get(job_id)
    if entries is None:
        hits = [k for k in links if job_id and k.startswith(job_id)]
        entries = links[hits[0]] if len(hits) == 1 else []
    for entry in entries or []:
        if isinstance(entry, dict) and isinstance(entry.get("url"), str):
            return entry["url"]
    return ""


_JIRA_MODULE = None


def _jira_module():
    global _JIRA_MODULE
    if _JIRA_MODULE is None:
        spec = importlib.util.spec_from_file_location(
            "sb_agents_jira", Path(__file__).resolve().parent / "sb-agents-jira.py"
        )
        _JIRA_MODULE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_JIRA_MODULE)
    return _JIRA_MODULE


def _make_jira_client(jira):
    email, token = jira.jira_credentials(env_value)
    if not (email and token):
        return None
    return jira.JiraClient(jira.jira_base_url(env_value), email, token)


def repo_abbrevs_path():
    raw = os.environ.get("SB_AGENTS_REPO_ABBREVS", "").strip()
    return Path(raw) if raw else REPO_ABBREVS_FILE


def load_repo_abbrev_overrides(path=None):
    try:
        data = json.loads((path or repo_abbrevs_path()).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        k: v.strip() for k, v in data.items()
        if isinstance(k, str) and isinstance(v, str) and v.strip()
    }


def save_repo_abbrev_overrides(overrides, path=None):
    path = path or repo_abbrevs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(overrides, indent=2, ensure_ascii=False) + "\n")


TASK_PREFIX_RE = re.compile(
    r"^(?P<tag>\s*\[[A-Za-z][A-Za-z0-9-]*\]\s*)?\s*#+\s*task\b[\s:\-–—]*"
    r"(?:in\s+[/~]\S*[\s:\-–—]*)?",
    re.IGNORECASE,
)
TASK_FOOTER_RE = re.compile(
    r"\s*(?:Commit what you change\.\s+When a piece of work\b"
    r"|Begin this task now\.?\s*Do not ask what to work on\b).*$",
    re.IGNORECASE | re.DOTALL,
)


def strip_task_prefix(name):
    """Drop the "## Task" launch header (after any "[CAT] " tag) from a job
    name, and the "Commit what you change…" note and "Begin this task now…"
    footer if a title swallowed them.

    wrap_devin_prompt heads every Devin prompt with "## Task"; Devin's own
    early session title collapses that header onto the prompt's first
    line ("## Task In ./sb agents, …"), and some launchers write
    "## Task in <path>". Only the header goes: a prompt that itself starts
    with "in …" keeps its first word. Non-strings pass through.
    """
    if not isinstance(name, str):
        return name
    m = TASK_PREFIX_RE.match(name)
    if not m:
        return name
    rest = TASK_FOOTER_RE.sub("", name[m.end():]).strip()
    if rest and rest[0].isalpha():
        rest = rest[0].upper() + rest[1:]
    tag = (m.group("tag") or "").strip()
    return f"{tag} {rest}".strip() if tag else rest


def display_name(job, meta):
    """Sidecar display name if one was recorded, else the job's own name,
    with any leading "## Task in " dropped (strip_task_prefix).

    Devin sessions have no state.json to rename, so their renames live in
    the sidecar; Claude jobs never set displayName.
    """
    return strip_task_prefix(meta.get("displayName") or job.get("name", ""))


def devin_archived_ids(sidecar):
    """IDs of Devin sessions archived in the sidecar.

    Claude archives move the job dir into archive_dir; a Devin session has
    no dir, so the backend marker is what makes the record unambiguous.
    """
    return {
        jid for jid, m in sidecar.items()
        if m.get("backend") == "devin" and m.get("archivedAt")
    }


# ── Devin sessions ─────────────────────────────────────────────────────────

DEVIN_BIN = os.environ.get("SB_AGENTS_DEVIN_BIN", "devin")
DEVIN_DEFAULT_ARGS = "--permission-mode dangerous --respect-workspace-trust false"
DEVIN_DATA_DIR = Path(
    os.environ.get("SB_AGENTS_DEVIN_DATA_DIR", "")
    or Path.home() / ".local/share/devin/cli"
)
DEVIN_LOCKS_DIR = DEVIN_DATA_DIR / "session_locks"
DEVIN_TRANSCRIPTS_DIR = DEVIN_DATA_DIR / "transcripts"
DEVIN_SESSIONS_DB = DEVIN_DATA_DIR / "sessions.db"


def devin_lock_pid(session_id, locks_dir=DEVIN_LOCKS_DIR):
    """PID holding the session's lock if that process is alive, else None."""
    try:
        pid = int((Path(locks_dir) / f"{session_id}.lock").read_text().strip())
    except (OSError, ValueError):
        return None
    if pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    except OSError:
        return None
    return pid


def _pid_alive(pid):
    """True while `pid` exists (EPERM counts as alive)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")


def _shell_quote(s):
    """Quote a string for safe embedding in a shell command.

    The commands built here go through the bash wrapper loop's resume
    file, which is line-based (line 1 = command, line 2 = job to
    re-select), so the quoted form must never contain a raw newline.
    shlex.quote keeps newlines verbatim inside '...'; a string with a
    newline or any other control character is therefore emitted as
    bash's $'...' form, where they become \\n, \\t, \\xHH escapes.
    Everything else keeps shlex.quote's output.
    """
    if not _CONTROL_CHAR_RE.search(s):
        return shlex.quote(s)
    out = []
    for ch in s:
        if ch == "\\":
            out.append("\\\\")
        elif ch == "'":
            out.append("\\'")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            # Always two hex digits so a following hex-digit character
            # can't be read as part of the escape.
            out.append(f"\\x{ord(ch):02x}")
        else:
            out.append(ch)
    return "$'" + "".join(out) + "'"


def devin_launch_argv(prompt, model=""):
    """Devin command line that starts a new interactive session."""
    extra = shlex.split(os.environ.get("SB_AGENTS_DEVIN_ARGS", DEVIN_DEFAULT_ARGS))
    model_args = ["--model", model] if model else []
    return [DEVIN_BIN, *extra, *model_args, "--", wrap_devin_prompt(prompt)]


def devin_resume_argv(session_id):
    """Devin command line that resumes an existing session."""
    return [DEVIN_BIN, "--resume", session_id]


def devin_attach_cmd(devin_argv, run_cwd, session_id="", detached=False):
    """Shell command the bash wrapper loop runs to open a Devin session:
    the sb-agents-attach tmux outer around `devin_argv`. ← at an empty idle
    prompt quits Devin; mid-turn it detaches and Devin keeps running in
    tmux. Either way the dashboard comes back. With the same session open
    in another tab, ← just detaches this tab."""
    attach = str(SCRIPT_DIR / "sb-agents-attach.py")
    sid = f"--session-id {_shell_quote(session_id)} " if session_id else ""
    flag = "--detached " if detached else ""
    return (
        f"{_shell_quote(sys.executable)} {_shell_quote(attach)} --devin-tmux "
        f"{flag}{sid}--cwd {_shell_quote(run_cwd)} -- "
        + " ".join(_shell_quote(a) for a in devin_argv)
    )


def devin_launch_cmd(prompt, cwd, detached=False, model=""):
    """Shell command that starts a new interactive Devin session (in tmux),
    left running unattached when `detached`."""
    return devin_attach_cmd(
        devin_launch_argv(prompt, model=model), cwd, detached=detached
    )


def devin_resume_cmd(session_id, cwd):
    """Shell command that resumes (or reattaches to) a Devin session."""
    return devin_attach_cmd(devin_resume_argv(session_id), cwd, session_id)


def attach_handoff_cmd(jid, run_cwd):
    """Shell command the bash wrapper loop runs to open a job: the
    sb-agents-attach supervisor around `claude attach <jid>`."""
    attach = str(SCRIPT_DIR / "sb-agents-attach.py")
    return (
        f"{_shell_quote(sys.executable)} {_shell_quote(attach)} "
        f"{_shell_quote(jid)} --cwd {_shell_quote(run_cwd)}"
    )


def _wait_pid_gone(pid, timeout_s, poll_s=0.05):
    """Poll until `pid` is gone; True if it went away within `timeout_s`."""
    deadline = time.monotonic() + timeout_s
    while _pid_alive(pid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll_s)
    return True


def _ps_parent(pid):
    """(ppid, parent argv[0]) of `pid` via ps, or (None, "") when unknown."""
    try:
        out = subprocess.run(
            ["ps", "-o", "ppid=", "-p", str(pid)],
            capture_output=True, text=True, timeout=5,
        ).stdout
        ppid = int(out.strip())
        cmd = subprocess.run(
            ["ps", "-o", "command=", "-p", str(ppid)],
            capture_output=True, text=True, timeout=5,
        ).stdout.split()
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, ""
    return ppid, (cmd[0] if cmd else "")


def devin_frontend_pid(lock_pid):
    """PID of the `devin` frontend (TUI or `devin -p`) whose `devin acp`
    backend holds the session lock, or None when the backend is orphaned or
    its parent is not a devin binary.

    The lock names the backend; signalling only it leaves the frontend
    alive ("Agent connection lost") and the frontend re-saves the session on
    exit, resurrecting a deleted row.
    """
    ppid, argv0 = _ps_parent(lock_pid)
    if not ppid or ppid <= 1:
        return None
    if os.path.basename(argv0) != os.path.basename(DEVIN_BIN):
        return None
    return ppid


def _signal(pid, sig):
    """os.kill that treats an already-gone process as success."""
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return True


def stop_devin_session(lock_pid, grace_s=5.0):
    """Terminate the process tree behind a live Devin session and wait for
    the lock holder to go away. Returns True once nothing holds the lock.

    SIGTERM the frontend first — it exits in ~250 ms and takes the ACP
    backend with it — then fall back to SIGTERM and SIGKILL on the lock
    holder itself (orphaned backend, or a frontend that would not exit).
    """
    frontend = devin_frontend_pid(lock_pid)
    if frontend:
        _signal(frontend, signal.SIGTERM)
        if _wait_pid_gone(lock_pid, grace_s):
            return True
    _signal(lock_pid, signal.SIGTERM)
    if _wait_pid_gone(lock_pid, grace_s):
        return True
    _signal(lock_pid, signal.SIGKILL)
    return _wait_pid_gone(lock_pid, 1.0)


def remove_devin_lock(session_id, locks_dir=DEVIN_LOCKS_DIR):
    """Best-effort removal of a session's lock file (`devin rm` leaves it)."""
    try:
        (Path(locks_dir) / f"{session_id}.lock").unlink()
    except OSError:
        pass


# Devin's title generator sometimes leaks a raw tool call instead of a title.
DEVIN_LEAKED_TITLE_RE = re.compile(r"^\s*functions\.[\w.-]+:\d+\s*\{")


def devin_title_from_prompt(prompt, limit=80):
    """First non-empty line of the (unwrapped) first user prompt, ≤ limit chars."""
    text = unwrap_devin_prompt(prompt)
    if not isinstance(text, str):
        return ""
    for line in text.splitlines():
        line = strip_task_prefix(line.strip())
        if line:
            return line if len(line) <= limit else line[:limit - 1] + "…"
    return ""


def devin_first_prompt(con, session_id):
    """Content of the session's first user-typed message, "" if none/unreadable."""
    try:
        for (raw,) in con.execute(
            "SELECT chat_message FROM message_nodes WHERE session_id = ?"
            " ORDER BY node_id",
            (session_id,),
        ):
            try:
                msg = json.loads(raw)
                if not isinstance(msg, dict) or msg.get("role") != "user":
                    continue
                if not (msg.get("metadata") or {}).get("is_user_input"):
                    continue
            except (ValueError, TypeError, AttributeError):
                continue
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                return content
    except sqlite3.Error:
        return ""
    return ""


def list_devin_sessions(cwd, timeout=5, db_path=DEVIN_SESSIONS_DB):
    """
    Devin sessions for `cwd`; [] on any failure. `cwd=None` lists every
    working directory (from sessions.db only: the `devin list` fallback is
    cwd-scoped and then lists the current directory's).

    `devin list` boots every configured MCP server per call, so read the same
    rows from sessions.db and only shell out when the DB is unusable.
    """
    if Path(db_path).is_file():
        try:
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
            try:
                where = (
                    "hidden = 0" if cwd is None
                    else "working_directory = ? AND hidden = 0"
                )
                rows = con.execute(
                    "SELECT id, title, working_directory, last_activity_at"
                    f" FROM sessions WHERE {where}"
                    " ORDER BY last_activity_at DESC",
                    () if cwd is None else (cwd,),
                ).fetchall()
                sessions = []
                for sid, title, wd, ts in rows:
                    if not sid:
                        continue
                    first_prompt = devin_first_prompt(con, sid)
                    if (not title or DEVIN_LEAKED_TITLE_RE.match(title)
                            or TASK_PREFIX_RE.match(title)):
                        title = devin_title_from_prompt(first_prompt) or (
                            title or ""
                        )
                    sessions.append({
                        "id": sid,
                        "short_id": sid,
                        "title": title,
                        "working_directory": wd,
                        "last_activity_at": str(ts) if ts is not None else "",
                        "intent": unwrap_devin_prompt(first_prompt) or "",
                    })
            finally:
                con.close()
            return sessions
        except (sqlite3.Error, OSError):
            pass
    try:
        proc = subprocess.run(
            [DEVIN_BIN, "list", "--format", "json"],
            cwd=cwd or os.getcwd(), capture_output=True, text=True,
            timeout=timeout,
        )
        if proc.returncode != 0:
            return []
        data = json.loads(proc.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return []
    return [s for s in data if isinstance(s, dict) and s.get("id")] \
        if isinstance(data, list) else []


DEVIN_TASK_HEADER = "## Task"
DEVIN_TASK_FOOTER = "Begin this task now. Do not ask what to work on — the task is above."
# Sits between the task and the footer of every wrapped prompt, so a Devin
# session commits its own work like a Claude job does. Devin loads CLAUDE.md
# as an always-on rule, but the Stop hook (auto-commit-check.sh) only reads
# Claude Code transcripts, so the prompt is what backs the rule for Devin. TASK_FOOTER_RE matches
# the opening words. SB_AUTO_COMMIT=0 leaves the note out.
DEVIN_COMMIT_NOTE = (
    "Commit what you change. When a piece of work is done and checked, "
    "commit it without being asked: `git add -- <files>`, then "
    "`git commit -m \"...\" -- <files>`, naming only the files you changed. "
    "Never `git add -A`, `git commit -a` or a bare `git commit`: other jobs "
    "share this working tree and its index. Do not push. The full rules are under "
    '"Background Jobs Commit Their Own Work" in CLAUDE.md.'
)

DEVIN_GREETING_RE = re.compile(
    r"(?is)\b(?:i'm|i’m|i am)\s+(?:all\s+)?(?:set up|ready(?:\s+to\s+help)?)\b"
    r".*\bwhat would you like to work on\b"
)
DEVIN_GREETING_MAX_CHARS = 300


def auto_commit_enabled():
    """False when SB_AUTO_COMMIT=0: jobs are then not told to commit."""
    return os.environ.get("SB_AUTO_COMMIT", "").strip() != "0"


def wrap_devin_prompt(prompt):
    """Prompt as Devin receives it: a delimited task block the model can't
    mistake for the system context around it, closed by the commit note
    (unless SB_AUTO_COMMIT=0) and the footer. Idempotent; blank passes
    through."""
    if not prompt or not prompt.strip():
        return prompt
    body = prompt.strip()
    lines = body.splitlines()
    if lines and lines[0].strip() == DEVIN_TASK_HEADER \
            and body.endswith(DEVIN_TASK_FOOTER):
        return prompt
    note = f"{DEVIN_COMMIT_NOTE}\n\n" if auto_commit_enabled() else ""
    return f"{DEVIN_TASK_HEADER}\n\n{body}\n\n{note}{DEVIN_TASK_FOOTER}\n"


def unwrap_devin_prompt(text):
    """Inverse of wrap_devin_prompt, with or without the commit note; text
    that isn't wrapped comes back unchanged."""
    if not isinstance(text, str):
        return text
    body = text.strip()
    lines = body.splitlines()
    if not (lines and lines[0].strip() == DEVIN_TASK_HEADER
            and body.endswith(DEVIN_TASK_FOOTER)):
        return text
    inner = body[len(lines[0]):len(body) - len(DEVIN_TASK_FOOTER)].strip()
    if inner.endswith(DEVIN_COMMIT_NOTE):
        inner = inner[:-len(DEVIN_COMMIT_NOTE)].strip()
    return inner


def devin_session_signals(db_path=DEVIN_SESSIONS_DB):
    """(pending, ignored): session ids whose newest node is an unanswered
    ask_user_question (pending) or a tool-less greeting that shows Devin
    never picked up its prompt (ignored). Read-only; any failure → (set(), set()).

    Devin CLI stores each session's conversation in sessions.db
    (message_nodes); the answer to a question arrives as a later `tool`
    node, so "newest node is an unanswered ask" is exactly "needs input".
    """
    path = Path(db_path)
    if not path.is_file():
        return set(), set()
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.5)
    except sqlite3.Error:
        return set(), set()
    try:
        rows = con.execute(
            "SELECT m.session_id, m.chat_message FROM message_nodes m"
            " JOIN (SELECT session_id, MAX(node_id) AS mx"
            "       FROM message_nodes GROUP BY session_id) h"
            " ON h.session_id = m.session_id AND h.mx = m.node_id"
        ).fetchall()
    except sqlite3.Error:
        return set(), set()
    finally:
        con.close()
    pending, ignored = set(), set()
    for sid, raw in rows:
        try:
            msg = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        calls = msg.get("tool_calls") or []
        if any(
            isinstance(c, dict) and c.get("name") == "ask_user_question"
            for c in calls
        ):
            pending.add(sid)
            continue
        content = msg.get("content")
        if (not calls and isinstance(content, str)
                and len(content) <= DEVIN_GREETING_MAX_CHARS
                and DEVIN_GREETING_RE.search(content)):
            ignored.add(sid)
    return pending, ignored


def devin_pending_question_ids(db_path=DEVIN_SESSIONS_DB):
    """IDs of Devin sessions waiting on an answer from the user."""
    return devin_session_signals(db_path)[0]


def devin_ignored_prompt_ids(db_path=DEVIN_SESSIONS_DB):
    """IDs of Devin sessions that greeted instead of starting their prompt."""
    return devin_session_signals(db_path)[1]


def devin_session_to_job(sess, locks_dir=DEVIN_LOCKS_DIR, pending=None,
                         ignored=None):
    """
    Map a `devin list` entry onto the job-dict shape read_jobs returns.

    A live session in `pending` (waiting on the user) or `ignored` (greeted
    instead of starting its prompt) is "blocked", otherwise "open".
    """
    sid = sess["id"]
    pid = devin_lock_pid(sid, locks_dir)
    detail = ""
    if not pid:
        state = "stopped"
    elif pending and sid in pending:
        state = "blocked"
    elif ignored and sid in ignored:
        state = "blocked"
        detail = "prompt not picked up — resend it"
    else:
        state = "open"
    stamp = ""
    try:
        stamp = datetime.fromtimestamp(
            int(sess["last_activity_at"]), timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        pass
    job = {
        "_id": sid,
        "_dir": "",
        "backend": "devin",
        "name": sess.get("title") or sid,
        "state": state,
        "_pid": pid,
        "createdAt": stamp,
        "updatedAt": stamp,
        "cwd": sess.get("working_directory", ""),
        "sessionId": sid,
        "template": "devin",
        "intent": sess.get("intent", ""),
    }
    if detail:
        job["detail"] = detail
    return job


def find_devin_transcript(session_id, transcripts_dir=DEVIN_TRANSCRIPTS_DIR):
    """Locate a Devin session's ATIF transcript, or "" if not written yet."""
    if not session_id:
        return ""
    path = Path(transcripts_dir) / f"{session_id}.json"
    return str(path) if path.is_file() else ""


def _devin_tool_hint(args):
    """First line of the most informative tool-call argument, ~80 chars."""
    if not isinstance(args, dict):
        return ""
    for key in ("command", "file_path", "pattern", "message"):
        val = args.get(key)
        if val:
            lines = str(val).strip().splitlines()
            if lines:
                return lines[0][:80]
    return json.dumps(args, ensure_ascii=False)[:80] if args else ""


def parse_devin_transcript(path):
    """
    Parse a Devin ATIF transcript into the same (kind, text) segments as
    parse_transcript. System steps are skipped; missing or invalid files
    yield [].
    """
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError, TypeError):
        return []
    steps = data.get("steps") if isinstance(data, dict) else None
    if not isinstance(steps, list):
        return []
    segments = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        source = step.get("source")
        message = step.get("message")
        message = message.strip() if isinstance(message, str) else ""
        if source == "user":
            message = unwrap_devin_prompt(message)
            if message:
                segments.append(("user", message))
        elif source == "agent":
            if message:
                segments.append(("assistant", message))
            for call in step.get("tool_calls") or []:
                if not isinstance(call, dict):
                    continue
                name = call.get("function_name") or "?"
                hint = _devin_tool_hint(call.get("arguments"))
                segments.append(("tool", f"{name}: {hint}" if hint else name))
    return segments


def devin_session_by_id(session_id, db_path=DEVIN_SESSIONS_DB):
    """{id, title, working_directory, last_activity_at, acu} for one Devin
    session, or None when missing/unreadable. `acu` is the session's
    total_acu_cost when the DB carries it, else None."""
    if Path(db_path).is_file():
        try:
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
            try:
                row = con.execute(
                    "SELECT id, title, working_directory, last_activity_at,"
                    " metadata FROM sessions WHERE id = ?",
                    (session_id,),
                ).fetchone()
            finally:
                con.close()
            if not row:
                return None
            acu = None
            try:
                meta = json.loads(row[4]) if row[4] else {}
                cost = meta.get("total_acu_cost") if isinstance(meta, dict) else None
                if isinstance(cost, (int, float)) and not isinstance(cost, bool):
                    acu = float(cost)
            except (TypeError, ValueError):
                pass
            return {
                "id": row[0], "title": row[1] or "",
                "working_directory": row[2],
                "last_activity_at": str(row[3]) if row[3] is not None else "",
                "acu": acu,
            }
        except (sqlite3.Error, OSError):
            pass
    for sess in list_devin_sessions(os.getcwd()):
        if sess.get("id") == session_id:
            return {
                "id": sess["id"], "title": sess.get("title") or "",
                "working_directory": sess.get("working_directory", ""),
                "last_activity_at": sess.get("last_activity_at", ""),
                "acu": None,
            }
    return None


def devin_jobs_split(sidecar, cwd=None):
    """(live, archived) Devin job dicts for `cwd` from a single `devin list`."""
    archived_ids = devin_archived_ids(sidecar)
    pending, ignored = devin_session_signals()
    live, archived = [], []
    for sess in list_devin_sessions(cwd or os.getcwd()):
        job = devin_session_to_job(sess, pending=pending, ignored=ignored)
        (archived if job["_id"] in archived_ids else live).append(job)
    return live, archived


def devin_jobs(sidecar, archived=False, cwd=None):
    """Devin sessions for `cwd` as job dicts, live or sidecar-archived."""
    return devin_jobs_split(sidecar, cwd)[1 if archived else 0]


def is_devin(job):
    return job.get("backend") == "devin"


def job_backend(job):
    """"devin" or "claude" for a job dict. Claude Code writes a "backend" of
    its own into state.json ("daemon"): that is still a Claude job here."""
    return "devin" if is_devin(job) else "claude"


def job_category(job, meta):
    """Sidecar category, else auto-detected from the display name."""
    return meta.get("category") or auto_categorize(display_name(job, meta))


def write_devin_name(sidecar, jid, new_name, current_name, cwd=""):
    """Record a Devin display name in `sidecar` (caller saves). Returns None,
    or "Name unchanged" when nothing would change."""
    if new_name == current_name:
        return "Name unchanged"
    meta = sidecar.setdefault(jid, {})
    meta["backend"] = "devin"
    if cwd:
        meta["cwd"] = cwd
    meta["displayName"] = new_name
    meta["renamedAt"] = datetime.now(timezone.utc).isoformat()
    meta.setdefault("originalName", current_name)
    cat_match = re.match(r"^\[([A-Z0-9-]+)\]", new_name)
    if cat_match:
        meta["category"] = cat_match.group(1)
    return None


def is_zombie(job, activity=None):
    """Raw state: Claude blocked/working, Devin live lock. With live activity:
    a worker that is idle, waiting on the user, stuck on a background shell,
    or gone but marked active."""
    if activity is not None:
        return effective_state(job, activity) in {
            STATE_IDLE, "blocked", STATE_STUCK, STATE_STALE
        }
    if is_devin(job):
        return job.get("state") in {"open", "blocked"}
    return job.get("state") in {"blocked", "working"}


def load_hidden_columns():
    if DASH_PREFS_FILE.exists():
        try:
            with open(DASH_PREFS_FILE) as f:
                return set(json.load(f).get("hidden_columns", []))
        except (json.JSONDecodeError, TypeError):
            pass
    return set()


# ── Categories ──────────────────────────────────────────────────────────────

def load_categories():
    if not CATEGORIES_FILE.exists():
        return []
    return [
        line.strip()
        for line in CATEGORIES_FILE.read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


@functools.lru_cache(maxsize=4096)
def _real_dir(path):
    """os.path.realpath, cached: job cwds are compared on every dash poll."""
    return os.path.realpath(path)


def _dir_contains(root, path):
    root = root.rstrip("/") or "/"
    path = path.rstrip("/") or "/"
    return path == root or root == "/" or path.startswith(root + "/")


def job_in_dir(job, root):
    """True when the job's cwd is `root` or a directory under it.

    A job with no recorded cwd cannot be placed anywhere else, so it counts
    as inside. Paths are also compared resolved, so a repo reached through a
    symlink and its real location are one project."""
    cwd = job.get("cwd", "")
    if not cwd or not root:
        return True
    if _dir_contains(root, cwd):
        return True
    return _dir_contains(_real_dir(root), _real_dir(cwd))


def job_scope_root(cwd=None):
    """Root of "this project" for CLI calls: the workspace when the current
    folder is inside it (every `./sb agents-cli` call), else the current
    folder, so `sbagents cli archive --older-than 30d` in another repo works
    on that repo's jobs."""
    cwd = cwd or os.getcwd()
    if job_in_dir({"cwd": cwd}, WORKSPACE_STR):
        return WORKSPACE_STR
    return cwd


def is_workspace_job(job):
    """True if the job's cwd is inside the current project (or has no cwd)."""
    return job_in_dir(job, job_scope_root())


def auto_categorize(name):
    """Return a category string for the given job name, or '' if none matches."""
    # Check for explicit [CAT] prefix already present
    bracket_match = re.match(r"^\[([A-Z0-9-]+)\]", name)
    if bracket_match:
        return bracket_match.group(1)

    # Check Jira key first (most specific)
    jira_match = JIRA_KEY_RE.search(name)

    # Check static rules
    for pattern, cat in CATEGORY_RULES:
        if pattern.search(name):
            return cat

    # Jira key as fallback category
    if jira_match:
        jira_key = jira_match.group(1)
        project = jira_key.split("-")[0]
        return project

    return ""


# ── Prompt extraction ───────────────────────────────────────────────────────

# Harness-injected user-role content that is not a typed prompt.
SKIP_PROMPT_PREFIXES = (
    "<system-reminder>",
    "<task-notification>",
    "<command-name>",
    "<command-message>",
    "<local-command-stdout>",
    "<bash-input>",
    "<bash-stdout>",
    "<bash-stderr>",
)

SYSTEM_REMINDER_RE = re.compile(
    r"<system-reminder>.*?</system-reminder>", re.DOTALL
)
INTERRUPT_RE = re.compile(r"^\[Request interrupted by user[^\]]*\]\s*")


def transcript_path(job):
    """Locate the session transcript JSONL for a job.

    Prefers the state.json linkScanPath; falls back to deriving
    ~/.claude/projects/<cwd-slug>/<sessionId>.jsonl. Returns None when
    neither exists on disk.
    """
    link = job.get("linkScanPath", "")
    if link and Path(link).exists():
        return Path(link)
    session_id = job.get("sessionId", "")
    cwd = job.get("cwd", "")
    if session_id and cwd:
        slug = re.sub(r"[^A-Za-z0-9-]", "-", cwd)
        candidate = (
            Path.home() / ".claude" / "projects" / slug / f"{session_id}.jsonl"
        )
        if candidate.exists():
            return candidate
    return None


def extract_prompts(transcript):
    """Extract only user-typed prompts from a session transcript JSONL.

    Keeps user-role text entries and drops everything else:
    - tool_result blocks (command/tool output echoed back as user role);
    - isMeta and isSidechain (subagent) entries;
    - harness-injected content (system-reminders, task notifications,
      slash-command echoes and their stdout);
    - bare interrupt placeholders.

    Embedded <system-reminder> blocks and interrupt prefixes are stripped
    from otherwise-genuine prompts. Order is preserved.
    """
    prompts = []
    with open(transcript) as f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("type") != "user":
                continue
            if entry.get("isMeta") or entry.get("isSidechain"):
                continue
            content = (entry.get("message") or {}).get("content")
            if isinstance(content, str):
                texts = [content]
            elif isinstance(content, list):
                texts = [
                    block.get("text", "")
                    for block in content
                    if isinstance(block, dict) and block.get("type") == "text"
                ]
            else:
                continue
            for text in texts:
                if text.lstrip().startswith(SKIP_PROMPT_PREFIXES):
                    continue
                text = SYSTEM_REMINDER_RE.sub("", text)
                text = INTERRUPT_RE.sub("", text).strip()
                if text:
                    prompts.append(text)
    return prompts


# ── Job reading ─────────────────────────────────────────────────────────────

def read_jobs(jobs_dir):
    """Read all state.json files from jobs_dir. Returns list of dicts."""
    jobs = []
    if not jobs_dir.exists():
        return jobs
    for entry in sorted(jobs_dir.iterdir()):
        state_file = entry / "state.json"
        if not entry.is_dir() or not state_file.exists():
            continue
        # pins.json lives alongside job dirs — skip non-dir entries
        if entry.name == "pins.json":
            continue
        try:
            with open(state_file) as f:
                data = json.load(f)
            data["_id"] = entry.name
            data["_dir"] = str(entry)
            jobs.append(data)
        except (json.JSONDecodeError, OSError):
            continue
    return jobs


def read_pins(jobs_dir):
    """Read pins.json from the jobs directory."""
    pins_file = jobs_dir / "pins.json"
    if pins_file.exists():
        try:
            with open(pins_file) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return []


def read_groups(jobs_dir):
    """groups.json from the jobs dir: [{"id","name","created","jobs":[...], optional "parent"}, ...]. [] when missing/corrupt.

    "parent" (one nesting level) survives only when it names another group in
    the file that is not itself nested; otherwise the key is dropped."""
    groups_file = jobs_dir / "groups.json"
    try:
        with open(groups_file) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(data, list):
        return []
    groups = [
        g for g in data
        if isinstance(g, dict)
        and g.get("id") and isinstance(g.get("id"), str)
        and g.get("name") and isinstance(g.get("name"), str)
        and isinstance(g.get("jobs"), list)
    ]
    by_id = {g["id"]: g for g in groups}
    invalid = []
    for g in groups:
        if "parent" not in g:
            continue
        parent = g["parent"]
        if (
            not parent
            or not isinstance(parent, str)
            or parent == g["id"]
            or parent not in by_id
            or isinstance(by_id[parent].get("parent"), str)
        ):
            invalid.append(g)
    for g in invalid:
        del g["parent"]
    return groups


def write_groups(jobs_dir, groups):
    """Write groups.json (json.dump, indent=2)."""
    path = jobs_dir / "groups.json"
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(groups, f, indent=2)
    os.replace(tmp, path)


def new_group(name, job_ids, now=None, parent=None):
    """A new job-group record with a short random id and a UTC created stamp."""
    now = now or datetime.now(timezone.utc)
    created = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + (
        f"{now.microsecond // 1000:03d}Z"
    )
    group = {
        "id": uuid.uuid4().hex[:8],
        "name": name,
        "created": created,
        "jobs": list(dict.fromkeys(job_ids)),
    }
    if parent:
        group["parent"] = parent
    return group


def prune_empty_groups(groups):
    """Drop groups with no jobs and no child groups, repeatedly. -> (kept, dropped_ids)."""
    kept = list(groups)
    dropped = []
    while True:
        parents = {g.get("parent") for g in kept if g.get("parent")}
        empty = [g for g in kept if not g.get("jobs") and g["id"] not in parents]
        if not empty:
            return kept, dropped
        gone = {g["id"] for g in empty}
        dropped.extend(g["id"] for g in empty)
        kept = [g for g in kept if g["id"] not in gone]


_roster_last_good = {}


def roster_path():
    return Path.home() / ".claude" / "daemon" / "roster.json"


def read_roster():
    """Read daemon roster.json. Returns {short_id: pid} for live workers.

    A file that is there but cannot be parsed (caught mid-write) is read
    once more, then answered with the last roster that did parse: an empty
    answer would show every live job as stale until the next poll."""
    global _roster_last_good
    roster_file = roster_path()
    for attempt in range(2):
        if not roster_file.exists():
            _roster_last_good = {}
            return {}
        try:
            with open(roster_file) as f:
                data = json.load(f)
            roster = {
                short: w["pid"]
                for short, w in data.get("workers", {}).items()
                if isinstance(w, dict) and "pid" in w
            }
        except (json.JSONDecodeError, OSError, AttributeError):
            if attempt == 0:
                time.sleep(0.05)
            continue
        _roster_last_good = roster
        return dict(roster)
    return dict(_roster_last_good)


def parse_cpu_time(text):
    """Parse ps `time` ([[dd-]hh:]mm:ss[.cs]) into seconds; None if invalid."""
    try:
        days = 0
        if "-" in text:
            d, text = text.split("-", 1)
            days = int(d)
        fields = [float(p) for p in text.split(":")]
        if not 1 <= len(fields) <= 3:
            return None
        secs = 0.0
        for f in fields:
            secs = secs * 60 + f
        return days * 86400 + secs
    except ValueError:
        return None


def read_process_table():
    """Return (procs, children) from a single ps call.

    procs[pid] = {"ppid", "rss" (KB), "cpu" (cumulative seconds), "comm",
    "stopped" (ps state T)}.
    """
    try:
        out = subprocess.check_output(
            ["ps", "-eo", "pid=,ppid=,rss=,time=,stat=,comm="],
            text=True, stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, OSError):
        return {}, {}
    procs = {}
    children = {}
    for line in out.strip().splitlines():
        parts = line.split(None, 5)
        if len(parts) < 5:
            continue
        try:
            pid, ppid, rss = int(parts[0]), int(parts[1]), int(parts[2])
        except ValueError:
            continue
        cpu = parse_cpu_time(parts[3])
        procs[pid] = {
            "ppid": ppid,
            "rss": rss,
            "cpu": cpu or 0.0,
            "stopped": parts[4].startswith("T"),
            "comm": parts[5] if len(parts) > 5 else "",
        }
        children.setdefault(ppid, []).append(pid)
    return procs, children


def _read_process_table():
    """Return (pid_to_rss, pid_to_children) from a single ps call."""
    procs, children = read_process_table()
    return {pid: p["rss"] for pid, p in procs.items()}, children


def get_tree_rss_kb(pid, rss_map, children):
    """Return total RSS in KB for a PID and all its descendants."""
    if pid not in rss_map:
        return None
    total = rss_map.get(pid, 0)
    stack = list(children.get(pid, []))
    while stack:
        child = stack.pop()
        total += rss_map.get(child, 0)
        stack.extend(children.get(child, []))
    return total


def format_mem(kb):
    """Format kilobytes as a human-readable string (e.g. '42M', '1.2G')."""
    if kb is None:
        return "  -  "
    if kb < 1024:
        return f"{kb}K"
    mb = kb / 1024
    if mb < 1024:
        return f"{mb:.0f}M"
    return f"{mb / 1024:.1f}G"


# ── Live activity ───────────────────────────────────────────────────────────

ACTIVITY_WINDOW_SECS = 90      # newest transcript entry younger than this = output is landing
ACTIVITY_CPU_BUSY = 0.10       # tree cpu-seconds per wall-second; idle TUIs sit at ~0.015
TOOL_SHELLS = {"bash", "zsh", "sh", "dash", "fish"}
ACTIVITY_ACTIVE, ACTIVITY_IDLE, ACTIVITY_STALE, ACTIVITY_NONE = (
    "active", "idle", "stale", "none"
)
ACTIVITY_BLOCKED = "blocked"
# The turn is over and the job waits on background shells in which nothing
# has run for BG_QUIET_SECS (see "Background shells that have stopped").
ACTIVITY_STUCK = STATE_STUCK = "stuck"
STATE_IDLE, STATE_STALE = "idle", "stale"
ACTIVITY_PAUSED = STATE_PAUSED = "paused"
# A job moved onto a queue (a queue.json entry with job_id): paused, or its
# process gone, and continued as the same session when the queue reaches it.
STATE_PARKED = "parked"
# The old name of STATE_PARKED. Internal names still say "held"; nothing
# shows "held" any more.
STATE_HELD = STATE_PARKED
TERMINAL_STATES = {"done", "failed", "stopped"}
TRANSCRIPT_TAIL_BYTES = 64 * 1024
# `system` entries Claude Code writes on its own while no turn is running.
# away_summary is its recap, written minutes (or hours) after a turn ended.
NON_OUTPUT_SYSTEM_SUBTYPES = {"away_summary"}
# A state.json that says "turn over" is believed unless the transcript has
# output this much newer than the file's own updatedAt. The end-of-turn
# bookkeeping lands about 0.3 s after the file is written.
STATE_TRUST_SLACK_SECS = 10
# A hook event and a state.json write about the same moment land within this
# of each other, in either order.
TURN_HOOK_SLACK_SECS = 2
# After a Stop, a state.json that still says the turn is running keeps the
# job working this long: another Stop hook sent it back to work, and the next
# hook event (a tool call, the real Stop) has not come yet.
TURN_SETTLE_SECS = 120
# A state.json "turn over" that no hook reported is believed once it has
# stood this long with nothing written after it.
TURN_END_QUIET_SECS = 15
SUBAGENT_MAX_AGE_SECS = 24 * 3600  # skip older subagent files without reading them
FUTURE_TS_SLACK_SECS = 300  # clock skew allowance; later stamps are bogus


def tree_pids(pid, children):
    """The pid plus every descendant."""
    seen = []
    stack = [pid]
    while stack:
        cur = stack.pop()
        seen.append(cur)
        stack.extend(children.get(cur, []))
    return seen


def pause_targets(backend, pid, children, procs=None):
    """Roots of the subtrees a pause freezes. Devin: the frontend's tree (the
    lock holder when orphaned). Claude: the session processes under the
    daemon's pty host; the host stays running because the daemon heartbeats it
    and respawns the job ~2 min after it stops answering."""
    if backend == "devin":
        if procs is None:
            return [devin_frontend_pid(pid) or pid]
        ppid = procs.get(pid, {}).get("ppid") or 0
        parent_comm = _comm_basename(procs.get(ppid, {}).get("comm"))
        is_frontend = ppid > 1 and parent_comm == os.path.basename(DEVIN_BIN)
        return [ppid if is_frontend else pid]
    return list(children.get(pid, []))


def job_paused(backend, pid, procs, children):
    """True when every live pause target is stopped (derived from ps, never stored)."""
    targets = pause_targets(backend, pid, children, procs)
    present = [t for t in targets if t in procs]
    return bool(present) and all(procs[t].get("stopped") for t in present)


def _signal_trees(targets, children, sig, parents_first):
    count = 0
    for target in targets:
        pids = tree_pids(target, children)
        if not parents_first:
            pids.reverse()
        for p in pids:
            _signal(p, sig)
            count += 1
    return count


def pause_tree(backend, pid, procs, children):
    """SIGSTOP each pause target's tree, parents first. Returns processes signalled."""
    targets = [t for t in pause_targets(backend, pid, children, procs) if t in procs]
    return _signal_trees(targets, children, signal.SIGSTOP, True)


def resume_tree(backend, pid, procs, children):
    """SIGCONT each pause target's tree, children first. Returns processes signalled."""
    targets = [t for t in pause_targets(backend, pid, children, procs) if t in procs]
    return _signal_trees(targets, children, signal.SIGCONT, False)


def tree_cpu_secs(pid, procs, children):
    """Cumulative cpu seconds across a process tree."""
    return sum(procs[p]["cpu"] for p in tree_pids(pid, children) if p in procs)


def _comm_basename(comm):
    parts = (comm or "").split()
    # login shells show up as "-zsh"
    return os.path.basename(parts[0]).lstrip("-") if parts else ""


def tree_tool_shells(pid, procs, children):
    """Shell descendants: a running Bash tool call shows as one."""
    return sum(
        1 for p in tree_pids(pid, children)[1:]
        if p in procs and _comm_basename(procs[p]["comm"]) in TOOL_SHELLS
    )


def _iso_to_epoch(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _is_output_entry(entry):
    """False for a transcript entry that is not the agent's work (see
    NON_OUTPUT_SYSTEM_SUBTYPES): it must not make a finished job look busy."""
    return not (entry.get("type") == "system"
                and entry.get("subtype") in NON_OUTPUT_SYSTEM_SUBTYPES)


def transcript_last_ts(path, cache=None, now=None):
    """Epoch of the newest top-level entry "timestamp" in the last 64 KiB of a JSONL, or None.

    Nested timestamps (tool results, API payloads), future-dated ones and
    entries that are not output (_is_output_entry) are ignored.
    """
    path = str(path)
    now = time.time() if now is None else now
    try:
        st = os.stat(path)
    except OSError:
        return None
    stamp = (st.st_mtime, st.st_size)
    if cache is not None:
        hit = cache.get(path)
        if hit and hit[0] == stamp:
            return hit[1]
    result = None
    try:
        with open(path, "rb") as f:
            offset = max(0, st.st_size - TRANSCRIPT_TAIL_BYTES)
            f.seek(offset)
            tail = f.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    lines = tail.split("\n")
    if offset > 0:
        lines = lines[1:]
    for line in lines:
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or not _is_output_entry(entry):
            continue
        ts = _iso_to_epoch(entry.get("timestamp"))
        if ts is None or ts > now + FUTURE_TS_SLACK_SECS:
            continue
        if result is None or ts > result:
            result = ts
    if cache is not None:
        cache[path] = (stamp, result)
    return result


def subagent_transcripts(job, now=None):
    """agent-*.jsonl files under the job's subagents dir, touched in the last 24 h."""
    link = job.get("linkScanPath") or ""
    sid = job.get("sessionId") or ""
    if not link or not sid:
        return []
    now = time.time() if now is None else now
    found = []
    try:
        for p in (Path(link).parent / sid / "subagents").glob("agent-*.jsonl"):
            try:
                if now - p.stat().st_mtime <= SUBAGENT_MAX_AGE_SECS:
                    found.append(p)
            except OSError:
                continue
    except OSError:
        return []
    return found


def job_last_output(job, cache=None, now=None):
    """(epoch of newest output or None, count of subagents active right now)."""
    now = time.time() if now is None else now
    stamps = []
    updated = _iso_to_epoch(job.get("updatedAt"))
    if updated is not None:
        stamps.append(updated)
    if is_devin(job):
        tpath = find_devin_transcript(job.get("sessionId", ""))
        if tpath:
            try:
                stamps.append(os.stat(tpath).st_mtime)
            except OSError:
                pass
    else:
        tpath = transcript_path(job)
        if tpath:
            ts = transcript_last_ts(tpath, cache, now)
            if ts is not None:
                stamps.append(ts)
    bg_active = 0
    for sub in subagent_transcripts(job, now):
        ts = transcript_last_ts(sub, cache, now)
        if ts is None:
            continue
        stamps.append(ts)
        if now - ts <= ACTIVITY_WINDOW_SECS:
            bg_active += 1
    return (max(stamps) if stamps else None), bg_active


DEVIN_LOGS_DIR = DEVIN_DATA_DIR / "logs"
_DEVIN_PROMPT_SPAN = b'acp_bridge_dispatch{method="session/prompt"'
_DEVIN_PROMPT_CLOSED_RE = re.compile(rb'acp_bridge_dispatch\{method="session/prompt"[^}]*\}: \S+: close ')
_acp_log_state = {}  # log path -> (bytes consumed, verdict)


def devin_acp_log(pid, logs_dir=DEVIN_LOGS_DIR):
    """Newest `devin acp` log for `pid`, or "" (names embed the start time, so name order is time order)."""
    try:
        names = sorted(
            n for n in os.listdir(logs_dir)
            if n.startswith("devin_") and n.endswith(f"_{pid}.log")
        )
    except OSError:
        return ""
    return str(Path(logs_dir) / names[-1]) if names else ""


def devin_turn_in_flight(pid, logs_dir=DEVIN_LOGS_DIR, state=None):
    """True while ACP backend `pid` has a session/prompt dispatch open (model
    thinking, tool running, ask_user_question waiting), False once its last
    one closed, None when the log is missing or shows no prompt yet.

    The log is append-only with a 15 s heartbeat, so only bytes added since
    the previous call are read; a partial trailing line waits for the next call."""
    path = devin_acp_log(pid, logs_dir)
    if not path:
        return None
    state = _acp_log_state if state is None else state
    offset, verdict = state.get(path, (0, None))
    try:
        size = os.path.getsize(path)
        if size < offset:
            offset, verdict = 0, None
        if size == offset:
            return verdict
        with open(path, "rb") as f:
            f.seek(offset)
            chunk = f.read(size - offset)
    except OSError:
        return None
    end = chunk.rfind(b"\n")
    if end < 0:
        return verdict
    for line in chunk[:end].split(b"\n"):
        if _DEVIN_PROMPT_SPAN in line:
            verdict = _DEVIN_PROMPT_CLOSED_RE.search(line) is None
    state[path] = (offset + end + 1, verdict)
    return verdict


def _read_state_file(path, *, _retries=1):
    try:
        with open(path) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        if _retries > 0:
            time.sleep(0.05)
            return _read_state_file(path, _retries=_retries - 1)
        return None
    return data if isinstance(data, dict) else None


def job_state_now(job):
    """A Claude job's state.json read now; the job dict, read at the last
    reload, when the file is missing or unreadable. None for a Devin session."""
    if is_devin(job):
        return None
    if job.get("_dir"):
        state = _read_state_file(Path(job["_dir"]) / "state.json")
        if state is not None:
            return state
    return job


def job_blocked_now(job, devin_blocked=None, state=None):
    """Fresh "waiting on you" signal: Devin from sessions.db (`devin_blocked` =
    pending | ignored ids, None = not sampled), Claude from its state.json
    (`state` = job_state_now(job) when the caller already read it); the job
    dict's state, read at the last reload, is the fallback.

    For Claude jobs, `tempo` is the primary signal: Claude Code writes
    `tempo: "blocked"` as soon as the job blocks and `tempo: "active"` as
    soon as the user answers, before it updates the `state` field.  Reading
    `state` alone leaves a window where the job is working again but the
    dashboard still shows "blocked" because `state` lags."""
    if is_devin(job):
        if devin_blocked is None:
            return job.get("state") == "blocked"
        return job.get("_id") in devin_blocked
    state = job_state_now(job) if state is None else state
    tempo = state.get("tempo")
    if tempo is not None:
        return tempo == "blocked"
    return state.get("state") == "blocked"


def claude_turn_over(state, last_output=None):
    """True when a Claude state.json says the turn has ended and nothing the
    job started is still running. This is what stops a finished job from
    showing as working: recent output, a leftover shell and cpu all outlive
    the turn.

    `tempo` is the field to read, not `state`. Claude Code writes `active` as
    a turn starts, before the first transcript entry, and `idle` as it ends or
    is interrupted; `state` still says `done` for the first seconds of a new
    turn, and stays `working` after an interrupt. `inFlight.queued` is not
    read either: it can stay at 1 for days on a finished job, and a message
    that really is queued flips `tempo` at once.

    A background task, a scheduled wake or an open subagent means the job may
    start again by itself, so the caller's evidence decides. So does output
    (`last_output`) newer than the file's own `updatedAt`: the file is behind.
    """
    if state.get("tempo") != "idle":
        return False
    if not claude_state_settled(state, count_queued=False):
        return False
    if last_output is None:
        return True
    updated = _iso_to_epoch(state.get("updatedAt"))
    return updated is not None and last_output <= updated + STATE_TRUST_SLACK_SECS


_TURNS_MODULE = None


def _turns_module():
    """scripts/sb-agents-turns.py: the turn hook's records and installer."""
    global _TURNS_MODULE
    if _TURNS_MODULE is None:
        spec = importlib.util.spec_from_file_location(
            "sb_agents_turns", SCRIPT_DIR / "sb-agents-turns.py"
        )
        _TURNS_MODULE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_TURNS_MODULE)
    return _TURNS_MODULE


_SIDEKICK_MODULE = None


def _sidekick_module():
    """scripts/sb-agents-sidekick.py: installs the sidekick agent and rule
    for every project."""
    global _SIDEKICK_MODULE
    if _SIDEKICK_MODULE is None:
        spec = importlib.util.spec_from_file_location(
            "sb_agents_sidekick", SCRIPT_DIR / "sb-agents-sidekick.py"
        )
        _SIDEKICK_MODULE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_SIDEKICK_MODULE)
    return _SIDEKICK_MODULE


def claude_background_tasks(state):
    """How many background tasks (shells, subagents) a Claude state.json
    counts as running, leaving out monitors and scheduled wakes, which never
    end by themselves. None when the file has no `inFlight`."""
    inflight = state.get("inFlight")
    if not isinstance(inflight, dict):
        return None
    count = _as_int(inflight.get("tasks")) - _as_int(inflight.get("drainableMonitors"))
    kinds = inflight.get("kinds")
    if isinstance(kinds, list):
        if "session_cron" in kinds:
            count -= 1
        if not [k for k in kinds if k != "session_cron"]:
            return 0
    return max(count, 0)


# ── Background shells that have stopped ─────────────────────────────────────

# A job whose turn is over still counts as working while a background shell
# it started runs: Claude Code starts a new turn when the shell ends. A shell
# that hangs never ends, so neither does that wait, nor the wait of a queue
# behind the job (seen: a test script blocked in waitpid for 13 hours). Once
# the turn has been over this long and nothing under the job's shells has run
# at all since (no cpu time, no context switch, no process started or ended),
# the job shows as `stuck` and a queue stops waiting for it. Nothing is
# killed: a shell that is only slow to speak (a silent ssh, a long sleep) is
# cut off by nobody, and the job is working again the moment it carries on.
BG_QUIET_SECS = 900
# inFlight.kinds values that are shells. Anything else (a subagent, a
# workflow) runs inside Claude Code: no process says whether it is alive.
BG_SHELL_KINDS = {"local_bash"}
# In the job's own folder, so every dashboard, the queue watcher and the CLI
# read one clock, and it goes when the job does.
BG_WATCH_FILE = "sb-bg-watch.json"
# What a person can say about the background commands a job waits on (the
# `ack` in BG_WATCH_FILE, set from the dashboard's W or `sb agents-cli
# stuck`). It holds for those commands only: once the job has a background
# command the answer was not given for, the check starts again.
BG_ACK_WAIT = "wait"    # only quiet: the job is working, however long it takes
BG_ACK_LEAVE = "leave"  # meant to keep running (a server): the job is idle
BG_ACKS = (BG_ACK_WAIT, BG_ACK_LEAVE)
BG_ACK_TEXT = {
    BG_ACK_WAIT: "keep waiting",
    BG_ACK_LEAVE: "left running",
}


def bg_quiet_limit():
    """Seconds of silence after which background shells are stuck:
    BG_QUIET_SECS, or SB_AGENTS_BG_QUIET_SECS (0 turns the check off)."""
    raw = os.environ.get("SB_AGENTS_BG_QUIET_SECS", "").strip()
    try:
        return float(raw) if raw else float(BG_QUIET_SECS)
    except ValueError:
        return float(BG_QUIET_SECS)


def bg_stuck(bg_quiet):
    """True when bg_quiet_secs() has reached the limit."""
    limit = bg_quiet_limit()
    return bg_quiet is not None and limit > 0 and bg_quiet >= limit


def bg_shells_only(state):
    """How many background shells a Claude state.json counts when they are
    all that is in flight: the turn is over, no wake is scheduled and nothing
    but shells is counted. 0 otherwise."""
    if not isinstance(state, dict) or state.get("tempo") != "idle":
        return 0
    inflight = state.get("inFlight")
    if not isinstance(inflight, dict) or inflight.get("wake") is not None:
        return 0
    kinds = inflight.get("kinds")
    if (not isinstance(kinds, list) or not kinds
            or any(k not in BG_SHELL_KINDS for k in kinds)):
        return 0
    fan = state.get("fan")
    if isinstance(fan, list) and any(
        isinstance(f, dict) and f.get("doneAt") is None and f.get("kind") != "shell"
        for f in fan
    ):
        return 0
    return claude_background_tasks(state) or 0


def bg_shell_roots(pid, procs, children):
    """The shells the job started: the first shell on each way down from the
    job's process."""
    found, stack = [], list(children.get(pid, []))
    while stack:
        cur = stack.pop()
        if cur not in procs:
            continue
        if _comm_basename(procs[cur]["comm"]) in TOOL_SHELLS:
            found.append(cur)
        else:
            stack.extend(children.get(cur, []))
    return sorted(found)


def bg_shell_pids(pid, procs, children):
    """Every process under a shell the job started, the shells included.
    What Claude Code runs beside them (MCP servers) is left out: those tick
    over for as long as the session is open."""
    found = []
    for root in bg_shell_roots(pid, procs, children):
        found.extend(p for p in tree_pids(root, children) if p in procs)
    return sorted(found)


_LIBPROC = None  # (libproc, the proc_taskinfo struct), loaded on first use


def _darwin_pulse(pid):
    """proc_pidinfo(PROC_PIDTASKINFO): cpu time in Mach ticks, context
    switches and system calls, as one string."""
    global _LIBPROC
    import ctypes
    import ctypes.util

    if _LIBPROC is None:
        class TaskInfo(ctypes.Structure):  # struct proc_taskinfo, <sys/proc_info.h>
            _fields_ = (
                [(n, ctypes.c_uint64) for n in (
                    "virtual_size", "resident_size", "total_user", "total_system",
                    "threads_user", "threads_system")]
                + [(n, ctypes.c_int32) for n in (
                    "policy", "faults", "pageins", "cow_faults", "messages_sent",
                    "messages_received", "syscalls_mach", "syscalls_unix", "csw",
                    "threadnum", "numrunning", "priority")]
            )

        _LIBPROC = (
            ctypes.CDLL(ctypes.util.find_library("proc") or "libproc.dylib"),
            TaskInfo,
        )
    lib, task_info = _LIBPROC
    info = task_info()
    size = ctypes.sizeof(info)
    if lib.proc_pidinfo(int(pid), 4, ctypes.c_uint64(0),
                        ctypes.byref(info), size) != size:
        return None
    return (f"{info.total_user + info.total_system}/{info.csw}/"
            f"{info.syscalls_mach + info.syscalls_unix}")


def process_pulse(pid):
    """A value that changes whenever the process runs at all, however
    briefly: ps shows cpu time in hundredths of a second, which a script
    that wakes once a minute never fills. None when it cannot be read (the
    process is gone or exiting, another user's, or inside a sandbox); the ps
    cpu time is then all the mark has."""
    try:
        if sys.platform == "darwin":
            return _darwin_pulse(pid)
        # run time, wait time and the number of time slices
        return Path(f"/proc/{int(pid)}/schedstat").read_text().strip() or None
    except Exception:  # noqa: BLE001 - a missing counter must not break the list
        return None


def bg_mark(pid, procs, children, pulse=None):
    """One string for everything under the job's shells. It changes when any
    of those processes runs, starts or ends, and when one is frozen or let
    go (Ctrl-P, a park): time spent frozen is not time spent hung."""
    pulse = pulse or process_pulse
    return " ".join(
        f"{p}:{procs[p]['cpu']:.2f}:{pulse(p) or ''}"
        f"{':T' if procs[p].get('stopped') else ''}"
        for p in bg_shell_pids(pid, procs, children)
    )


def read_bg_watch(job_dir):
    """BG_WATCH_FILE of a job as a dict ({} when missing or broken)."""
    try:
        data = json.loads((Path(job_dir) / BG_WATCH_FILE).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_bg_watch(job_dir, data):
    """Replace BG_WATCH_FILE in one step. False when it cannot be written."""
    path = Path(job_dir) / BG_WATCH_FILE
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data))
        os.replace(tmp, path)
        return True
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()
        return False


def _bg_quiet_since(job_dir, mark, now):
    """When `mark` was first seen for the job. A new mark starts the clock
    and is written to BG_WATCH_FILE (an `ack` in it is kept); a folder that
    cannot be written gives `now` every time, so nothing is ever called
    stuck from there."""
    data = read_bg_watch(job_dir)
    since = data.get("since")
    if (data.get("mark") == mark and isinstance(since, (int, float))
            and not isinstance(since, bool) and since <= now):
        return float(since)
    fresh = {"mark": mark, "since": now}
    if isinstance(data.get("ack"), dict):
        fresh["ack"] = data["ack"]
    _write_bg_watch(job_dir, fresh)
    return now


def bg_open_shells(state):
    """The background shells a Claude state.json lists as still running
    (its `fan` entries), oldest first."""
    fan = state.get("fan") if isinstance(state, dict) else None
    return [
        f for f in (fan if isinstance(fan, list) else [])
        if isinstance(f, dict) and f.get("kind") == "shell"
        and f.get("doneAt") is None
    ]


def bg_ack_keys(state, pid=None, procs=None, children=None):
    """What an ack is given for: the ids Claude Code gave the background
    shells still running, or, when the state file lists none, the pids of
    the shells under the job's process."""
    keys = sorted({str(f["id"]) for f in bg_open_shells(state) if f.get("id")})
    if keys or not pid or procs is None:
        return keys
    return [f"pid:{p}" for p in bg_shell_roots(pid, procs, children or {})]


def bg_ack(job_dir, state, pid=None, procs=None, children=None):
    """BG_ACK_WAIT, BG_ACK_LEAVE or None: what was said about the background
    commands the job has now. An ack given for other commands (the job has
    started a new one since) does not count."""
    ack = read_bg_watch(job_dir).get("ack") if job_dir else None
    if not isinstance(ack, dict) or ack.get("as") not in BG_ACKS:
        return None
    given = ack.get("shells")
    keys = bg_ack_keys(state, pid, procs, children)
    if not keys or not isinstance(given, list) or not set(keys) <= set(given):
        return None
    return ack["as"]


def set_bg_ack(job_dir, kind, state, pid=None, procs=None, children=None,
               now=None):
    """Record `kind` (BG_ACK_WAIT / BG_ACK_LEAVE) for the background commands
    the job has now; None takes the ack away. False when there is no command
    to say it about, or the job's folder cannot be written."""
    data = read_bg_watch(job_dir)
    if kind is None:
        if "ack" not in data:
            return True
        data.pop("ack")
        return _write_bg_watch(job_dir, data)
    keys = bg_ack_keys(state, pid, procs, children)
    if kind not in BG_ACKS or not keys:
        return False
    data["ack"] = {"as": kind, "shells": keys,
                   "at": time.time() if now is None else now}
    return _write_bg_watch(job_dir, data)


def bg_quiet_secs(job, state, pid, procs, children, now=None, pulse=None):
    """Seconds for which nothing under the job's background shells has run,
    counted from the end of the turn at the earliest. None when the job is
    not waiting on background shells alone (bg_shells_only), or has no
    folder (`_dir`) to keep the clock in."""
    job_dir = (job or {}).get("_dir")
    if not job_dir or not pid or not bg_shells_only(state):
        return None
    now = time.time() if now is None else now
    since = _bg_quiet_since(job_dir, bg_mark(pid, procs, children, pulse), now)
    turn_end = _iso_to_epoch(state.get("updatedAt"))
    if turn_end is not None:
        since = max(since, min(turn_end, now))
    return max(0.0, now - since)


def _bg_stuck_text(count, bg_quiet):
    return (f"{count} background shell{' has' if count == 1 else 's have'} "
            f"not run for {format_duration_short(bg_quiet)}")


def _bg_left_text(count):
    return (f"{count} background shell{'' if count == 1 else 's'} left running "
            "on purpose (marked so)")


def bg_auto_stop_due(bg_quiet, extra):
    """True when a stuck job's background command is to be stopped by
    itself: `extra` seconds (None = never) after it was first called stuck."""
    return (extra is not None and bg_stuck(bg_quiet)
            and bg_quiet >= bg_quiet_limit() + max(0.0, float(extra)))


def bg_commands(job_dir, state, pid, procs, children, now=None):
    """What a job has running in the background, for the dashboard's W and
    `sb agents-cli stuck`:
    commands: [{"id", "label", "started" (epoch or None)}], from the state
              file's `fan`;
    pids:     every process under the shells the job started;
    quiet:    bg_quiet_secs(), None while the job does not wait on them alone;
    limit:    bg_quiet_limit();
    stuck:    quiet has reached the limit;
    ack:      bg_ack()."""
    now = time.time() if now is None else now
    commands = []
    for f in bg_open_shells(state):
        started = f.get("startedAt")
        commands.append({
            "id": str(f.get("id") or ""),
            "label": " ".join(str(f.get("label") or "").split()),
            "started": (started / 1000.0 if isinstance(started, (int, float))
                        and not isinstance(started, bool) else None),
        })
    quiet = bg_quiet_secs({"_dir": str(job_dir)}, state, pid, procs, children, now)
    return {
        "commands": commands,
        "pids": bg_shell_pids(pid, procs, children) if pid else [],
        "quiet": quiet,
        "limit": bg_quiet_limit(),
        "stuck": bg_stuck(quiet),
        "ack": bg_ack(job_dir, state, pid, procs, children),
    }


def stop_bg_shells(pid, procs, children):
    """SIGKILL everything under the shells a job started (bg_shell_pids),
    children first. Claude Code then tells the job its background command
    ended, and the job carries on. Returns the processes signalled."""
    pids = bg_shell_pids(pid, procs, children)
    for p in reversed(pids):
        _signal(p, signal.SIGKILL)
    return len(pids)


def job_turn_record(job, state=None, procs=None, children=None, pid=None):
    """(record, note): the turn hook's record for a Claude job, or None with
    the reason. A record written by a process outside the job's own process
    tree is from an earlier run of the session and is not used."""
    state = state or job
    try:
        record = _turns_module().job_record(
            job.get("_id") or "", state.get("sessionId") or job.get("sessionId") or ""
        )
    except Exception:  # noqa: BLE001 - a broken record must not break the list
        record = None
    if record is None:
        return None, "no hook record"
    hook_pid = record.get("pid")
    if pid and children is not None and hook_pid:
        if hook_pid not in tree_pids(pid, children):
            return None, (f"hook record ignored: written by pid {hook_pid}, "
                          "not part of this job's process now")
    return record, ""


def claude_turn_verdict(state, hook=None, last_output=None, now=None,
                        bg_quiet=None, bg_ack=None):
    """(level, why) for a live Claude job: ACTIVITY_ACTIVE, ACTIVITY_BLOCKED,
    ACTIVITY_IDLE, ACTIVITY_STUCK, or None when the caller's evidence has to
    decide.

    `bg_quiet` is bg_quiet_secs(): where a turn that is over would be working
    because of its background tasks, it is ACTIVITY_STUCK instead once those
    are shells in which nothing has run for bg_quiet_limit(). `bg_ack` is
    bg_ack(), what a person said about those shells: BG_ACK_WAIT keeps the
    job working however long they are quiet, BG_ACK_LEAVE (they are meant to
    keep running) makes the job idle at once.

    `hook` is the turn hook's record (job_turn_record) and is what decides
    working or not: it comes from Claude Code's documented hook events, one
    at every turn start (UserPromptSubmit) and end (Stop, StopFailure,
    Interrupt). `state` (state.json, a private file) only adds what hooks
    cannot say, each time checked against the hook's time:

    - blocked: a permission prompt, or a turn that ended with a question;
    - a Stop that another Stop hook answered by sending the job back to
      work: the state file still says running, believed for TURN_SETTLE_SECS;
    - a net for a turn end that no hook reported (Esc before Claude Code
      2.1.335, which added Interrupt; a hook that timed out): the state file
      says the turn ended after the last hook event and has stood quiet for
      TURN_END_QUIET_SECS.

    Without a record (the hook is not installed, or the session started
    before it was) the state file decides alone: `tempo` active is working,
    idle with background tasks is working, idle and settled is idle.
    """
    now = time.time() if now is None else now
    state = state if isinstance(state, dict) else {}
    tempo = state.get("tempo")
    s_at = _iso_to_epoch(state.get("updatedAt"))
    bg_state = claude_background_tasks(state)
    stuck = bg_stuck(bg_quiet) and bg_ack != BG_ACK_WAIT
    left = bg_ack == BG_ACK_LEAVE and bg_quiet is not None

    if hook is None:
        if tempo == "blocked" or (tempo is None and state.get("state") == "blocked"):
            return ACTIVITY_BLOCKED, "state file: waiting on you"
        if tempo == "active":
            return ACTIVITY_ACTIVE, "state file: turn running"
        if tempo == "idle":
            if bg_state and left:
                return ACTIVITY_IDLE, f"state file: turn over; {_bg_left_text(bg_state)}"
            if bg_state and stuck:
                return ACTIVITY_STUCK, (
                    f"state file: turn over; {_bg_stuck_text(bg_state, bg_quiet)}")
            if bg_state:
                return ACTIVITY_ACTIVE, (
                    f"state file: turn over, {bg_state} background task(s) running")
            if claude_turn_over(state, last_output):
                return ACTIVITY_IDLE, "state file: turn over"
        return None, "the state file does not say; evidence decides"

    h_state, h_at, event = hook["state"], hook["at"], hook.get("event") or "?"
    state_blocked = (tempo == "blocked" and s_at is not None
                     and s_at >= h_at - TURN_HOOK_SLACK_SECS)
    hook_bg = None
    if h_state in ("working", "blocked"):
        if (tempo == "idle" and s_at is not None
              and s_at > h_at + TURN_HOOK_SLACK_SECS
              and (last_output is None or last_output <= s_at + STATE_TRUST_SLACK_SECS)
              and now - s_at >= TURN_END_QUIET_SECS):
            over = "no Stop event, but the state file says the turn ended since"
        elif h_state == "working":
            if state_blocked:
                return ACTIVITY_BLOCKED, (
                    f"hook: turn running ({event}); state file: a prompt is waiting on you")
            return ACTIVITY_ACTIVE, f"hook: turn running ({event})"
        else:
            if tempo == "active" and s_at is not None and s_at > h_at:
                return ACTIVITY_ACTIVE, (
                    f"hook: asked ({event}); state file: answered, turn running")
            return ACTIVITY_BLOCKED, f"hook: waiting on you ({event})"
    else:
        over = f"hook: turn over ({event})"
        if tempo == "active":
            if now - h_at <= TURN_SETTLE_SECS:
                return ACTIVITY_ACTIVE, (
                    f"hook: {event}, but the state file says a turn is running "
                    "(starting, or a Stop hook sent it back to work)")
            if last_output is not None and last_output > h_at + STATE_TRUST_SLACK_SECS:
                return None, (f"output after the last {event} and no hook event "
                              "since; evidence decides")
        hook_bg = hook.get("bg")
    if state_blocked:
        return ACTIVITY_BLOCKED, f"{over}; state file: waiting on you"
    if left and bg_state and (hook_bg or hook_bg is None):
        return ACTIVITY_IDLE, f"{over}; {_bg_left_text(bg_state)}"
    if stuck and bg_state and (hook_bg or hook_bg is None):
        return ACTIVITY_STUCK, f"{over}; {_bg_stuck_text(bg_state, bg_quiet)}"
    if hook_bg:
        if bg_state is None or bg_state > 0:
            return ACTIVITY_ACTIVE, f"{over}, {hook_bg} background task(s) still running"
        return None, (f"{over}; the hook saw {hook_bg} background task(s) but the "
                      "state file counts none; evidence decides")
    if hook_bg is None and bg_state:
        return ACTIVITY_ACTIVE, (
            f"{over}; state file: {bg_state} background task(s) running")
    return ACTIVITY_IDLE, over


def job_activity(job, roster, procs, children, prev_cpu=None, now=None,
                 cache=None, mono=None, blocked=None, state=None):
    """Live evidence for one job -> dict(alive, pid, last_output, bg_active, bg_quiet, bg_ack, tool_shells, cpu_secs, cpu_busy, turn_open, turn_over, level, paused, blocked, why, hook).

    `state` is the job's state.json read now (job_state_now), read here when
    not passed. A live Claude job is settled by claude_turn_verdict (the turn
    hook's record first, then the state file) before any evidence is weighed;
    output age, shells and cpu only decide when that returns no answer.
    `blocked`, when passed, is the caller's own fresh signal and wins.
    `why` says in words where the level came from; `hook` is the hook record
    used, or None."""
    now = time.time() if now is None else now
    mono = time.monotonic() if mono is None else mono
    if state is None:
        state = job_state_now(job)
    devin = is_devin(job)
    if blocked is None and devin:
        blocked = job_blocked_now(job, state=state)
    pid = job.get("_pid") if devin else roster.get(job.get("_id"))
    alive = bool(pid) and pid in procs
    last_output, bg_active = job_last_output(job, cache, now)
    hook, verdict, why = None, None, ""
    bg_quiet = bg_ack_kind = None
    if alive and not devin and state is not None:
        hook, why = job_turn_record(job, state, procs, children, pid)
        bg_quiet = bg_quiet_secs(job, state, pid, procs, children, now)
        if bg_quiet is not None:
            bg_ack_kind = bg_ack(job.get("_dir"), state, pid, procs, children)
        verdict, reason = claude_turn_verdict(state, hook, last_output, now,
                                              bg_quiet, bg_ack_kind)
        why = f"{why}; {reason}" if why else reason
        if blocked is None:
            blocked = verdict == ACTIVITY_BLOCKED
        elif blocked:
            verdict, why = ACTIVITY_BLOCKED, "the caller's blocked signal"
        elif verdict == ACTIVITY_BLOCKED:
            verdict, why = None, "the caller says it is not blocked; evidence decides"
    blocked = alive and bool(blocked)
    turn_over = verdict == ACTIVITY_IDLE
    tool_shells = 0
    cpu_secs = None
    cpu_busy = False
    if alive:
        tool_shells = tree_tool_shells(pid, procs, children)
        cpu_secs = tree_cpu_secs(pid, procs, children)
        prev = (prev_cpu or {}).get(job.get("_id"))
        if prev:
            elapsed = max(mono - prev[1], 1)
            cpu_busy = (cpu_secs - prev[0]) / elapsed >= ACTIVITY_CPU_BUSY
    paused = alive and job_paused(job_backend(job), pid, procs, children)
    turn_open = None
    if alive and is_devin(job) and not blocked:
        turn_open = devin_turn_in_flight(pid)
    if paused:
        level, why = ACTIVITY_PAUSED, "every process of the job is stopped (SIGSTOP)"
    elif not alive:
        level = (ACTIVITY_NONE if job.get("state") in TERMINAL_STATES
                 else ACTIVITY_STALE)
        why = "no live process for the job"
    elif blocked:
        level = ACTIVITY_BLOCKED
        why = why or "waiting on you"
    elif verdict is not None:
        level = verdict
    else:
        recent = (turn_open if turn_open is not None else
                  last_output is not None
                  and now - last_output <= ACTIVITY_WINDOW_SECS)
        busy = recent or bg_active > 0 or tool_shells > 0 or cpu_busy
        level = ACTIVITY_ACTIVE if busy else ACTIVITY_IDLE
        signs = [text for on, text in (
            (turn_open, "a prompt is in flight (acp log)"),
            (turn_open is None and recent, f"output in the last {ACTIVITY_WINDOW_SECS} s"),
            (bg_active > 0, f"{bg_active} subagent(s) writing"),
            (tool_shells > 0, f"{tool_shells} shell(s) running"),
            (cpu_busy, "cpu busy"),
        ) if on]
        evidence = ", ".join(signs) if signs else "no output, shell or cpu activity"
        why = f"{why}: {evidence}" if why else evidence
    return {
        "why": why,
        "hook": hook,
        "turn_open": turn_open,
        "turn_over": turn_over,
        "alive": alive,
        "pid": pid,
        "last_output": last_output,
        "bg_active": bg_active,
        "bg_quiet": bg_quiet,
        "bg_ack": bg_ack_kind,
        "tool_shells": tool_shells,
        "cpu_secs": cpu_secs,
        "cpu_mono": mono,
        "cpu_busy": cpu_busy,
        "level": level,
        "paused": paused,
        "blocked": blocked,
    }


def effective_state(job, activity=None):
    """State shown to the user; raw state file is only trusted without activity (blocked comes from the activity's fresh signal)."""
    raw = job.get("state", "?")
    if job.get("_pending"):
        return "starting"
    if activity is None:
        return raw
    level = activity.get("level")
    if level == ACTIVITY_BLOCKED:
        return "blocked"
    if level == ACTIVITY_STUCK:
        return STATE_STUCK
    if level == ACTIVITY_ACTIVE:
        return "working"
    if level == ACTIVITY_IDLE:
        return STATE_IDLE
    if level == ACTIVITY_STALE:
        return STATE_STALE
    if level == ACTIVITY_PAUSED:
        return STATE_PAUSED
    return raw


def listed_state(job, activity, held=()):
    """effective_state, with every job parked in a queue (a held entry names
    it) as `parked`, whatever its process is doing, or `paused` when its
    entry is paused. `held` is held_job_ids(), or just the job ids."""
    jid = job.get("_id")
    if jid in held:
        entry = held.get(jid) if isinstance(held, dict) else None
        return STATE_PAUSED if entry and entry.get("paused") else STATE_PARKED
    return effective_state(job, activity)


def build_activity_map(jobs, prev_cpu=None, now=None, cache=None):
    """One roster + ps pass for all jobs -> (activity_by_job, cpu_sample, mem_by_job)."""
    roster = read_roster()
    procs, children = read_process_table()
    rss_map = {p: v["rss"] for p, v in procs.items()}
    activity, cpu_sample, mem = {}, {}, {}
    devin_blocked = None
    if any(is_devin(j) and j.get("_pid") for j in jobs):
        pending, ignored = devin_session_signals()
        devin_blocked = pending | ignored
    for job in jobs:
        jid = job.get("_id")
        if not jid:
            continue
        state = job_state_now(job)
        # A Claude job's blocked comes out of job_activity's own verdict.
        blocked = (job_blocked_now(job, devin_blocked, state)
                   if is_devin(job) else None)
        act = job_activity(job, roster, procs, children, prev_cpu, now, cache,
                           blocked=blocked, state=state)
        activity[jid] = act
        if act["alive"]:
            cpu_sample[jid] = (act["cpu_secs"], act["cpu_mono"])
            mem[jid] = get_tree_rss_kb(act["pid"], rss_map, children)
    return activity, cpu_sample, mem


def _is_prompt_entry(entry):
    """A real user prompt (turn start) in a Claude transcript, slash-command launches included."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return True
    if not isinstance(content, list):
        return False
    kinds = {b.get("type") for b in content if isinstance(b, dict)}
    return "text" in kinds and "tool_result" not in kinds


def _advance_turn(state, is_prompt, ts):
    cur = state["open"]
    if is_prompt:
        if cur:
            state["closed"] += max(0.0, cur[1] - cur[0])
        state["open"] = [ts, ts]
    elif cur and ts > cur[1]:
        cur[1] = ts


def _turns_result(state):
    return state["closed"], (tuple(state["open"]) if state["open"] else None)


def transcript_turns(path, cache=None, now=None):
    """(closed_secs, open_turn) for a Claude JSONL; open_turn = (start_epoch, last_epoch) or None.

    A turn runs from a user prompt to the last timestamped entry before the next prompt.
    Parsed incrementally: only complete lines past the cached offset are read.
    """
    path = str(path)
    now = time.time() if now is None else now
    try:
        st = os.stat(path)
    except OSError:
        return None
    stamp = (st.st_mtime, st.st_size)
    key = ("turns", path)
    state = cache.get(key) if cache is not None else None
    if state and state["stamp"] == stamp:
        return _turns_result(state)
    if not state or st.st_size < state["offset"]:
        state = {"stamp": stamp, "offset": 0, "closed": 0.0, "open": None}
    try:
        with open(path, "rb") as f:
            f.seek(state["offset"])
            data = f.read()
    except OSError:
        return None
    end = data.rfind(b"\n") + 1
    for raw in data[:end].split(b"\n"):
        if b'"timestamp"' not in raw:
            continue
        try:
            entry = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        if not isinstance(entry, dict) or not _is_output_entry(entry):
            continue
        ts = _iso_to_epoch(entry.get("timestamp"))
        if ts is None or ts > now + FUTURE_TS_SLACK_SECS:
            continue
        _advance_turn(state, _is_prompt_entry(entry), ts)
    state["offset"] += end
    state["stamp"] = stamp
    if cache is not None:
        cache[key] = state
    return _turns_result(state)


def devin_transcript_turns(path, cache=None, now=None):
    """Same shape as transcript_turns for a Devin transcript (steps with source == "user" start turns)."""
    path = str(path)
    now = time.time() if now is None else now
    try:
        st = os.stat(path)
    except OSError:
        return None
    stamp = (st.st_mtime, st.st_size)
    key = ("turns", path)
    hit = cache.get(key) if cache is not None else None
    if hit and hit["stamp"] == stamp:
        return _turns_result(hit)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            steps = json.load(f).get("steps") or []
    except (OSError, ValueError, AttributeError):
        return None
    state = {"stamp": stamp, "closed": 0.0, "open": None}
    for step in steps:
        if not isinstance(step, dict):
            continue
        ts = _iso_to_epoch(step.get("timestamp"))
        if ts is None or ts > now + FUTURE_TS_SLACK_SECS:
            continue
        _advance_turn(state, step.get("source") == "user", ts)
    if cache is not None:
        cache[key] = state
    return _turns_result(state)


def job_run_secs(job, activity, cache=None, now=None):
    """Seconds the agent has actually been working (sum of turns), or None without a transcript."""
    now = time.time() if now is None else now
    if is_devin(job):
        tpath = find_devin_transcript(job.get("sessionId", ""))
        turns = devin_transcript_turns(tpath, cache, now) if tpath else None
    else:
        tpath = transcript_path(job)
        turns = transcript_turns(tpath, cache, now) if tpath else None
    if turns is None:
        return None
    closed, cur = turns
    total = closed
    if cur:
        end = now if activity and activity.get("level") == ACTIVITY_ACTIVE else cur[1]
        total += end - cur[0]
    return max(0.0, total)


def build_run_map(jobs, activity_map, cache=None, now=None):
    """{job id: run seconds or None}; kept apart from the activity map so list/zombies skip the parse."""
    run = {}
    for job in jobs:
        jid = job.get("_id")
        if jid:
            run[jid] = job_run_secs(job, (activity_map or {}).get(jid), cache, now)
    return run


def format_duration_short(secs):
    """Compact duration (<=4 chars): 12s, 45m, 1h05, 26h, 3d; None -> '-'."""
    if secs is None:
        return "-"
    secs = max(0, int(secs))
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 10 * 3600:
        return f"{secs // 3600}h{secs % 3600 // 60:02d}"
    if secs < 48 * 3600:
        return f"{secs // 3600}h"
    return f"{secs // 86400}d"


def format_age_fine(value):
    """Compact age (<=4 chars) from an epoch or ISO string: 12s, 5m, 3h, 2d, 2w, 3mo."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        epoch = float(value)
    else:
        epoch = _iso_to_epoch(value)
    if epoch is None:
        return "   "
    secs = max(0, int(time.time() - epoch))
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    days = secs // 86400
    if days < 7:
        return f"{days}d"
    if days < 30:
        return f"{days // 7}w"
    return f"{days // 30}mo"


# ── Chain clustering ────────────────────────────────────────────────────────

def cluster_chains(jobs):
    """Group jobs into chain clusters. Returns (clusters, standalone).

    Each cluster is a dict with keys: chain_name, steps (list of jobs),
    total, done_count, state_summary.
    """
    clusters = {}
    standalone = []

    for job in jobs:
        name = job.get("name", "")
        m = match_chain(name)
        is_chain = m is not None or job.get("template") == "bg"

        if m:
            chain_name = m.group(1).strip()
            step_num = int(m.group(2))
            total = int(m.group(3))

            if chain_name not in clusters:
                clusters[chain_name] = {
                    "chain_name": chain_name,
                    "steps": [],
                    "total": total,
                }
            clusters[chain_name]["steps"].append(
                {**job, "_step_num": step_num}
            )
            clusters[chain_name]["total"] = max(
                clusters[chain_name]["total"], total
            )
        else:
            standalone.append(job)

    # Compute per-cluster summaries
    for cluster in clusters.values():
        cluster["steps"].sort(key=lambda s: s.get("_step_num", 0))
        states = [s.get("state", "?") for s in cluster["steps"]]
        from collections import Counter

        counts = Counter(states)
        cluster["done_count"] = counts.get("done", 0)
        cluster["state_summary"] = ", ".join(
            f"{v} {k}" for k, v in sorted(counts.items())
        )

    return list(clusters.values()), standalone


# ── Formatting helpers ──────────────────────────────────────────────────────

def format_date(iso_str):
    """Format ISO date to YY-MM-DD HH:MM (local time)."""
    if not iso_str:
        return "              "
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        local = dt.astimezone()
        return local.strftime("%y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return iso_str[:14] if len(iso_str) >= 14 else iso_str


def format_day(iso_str):
    """Format ISO date to YY-MM-DD (local time) — the day bucket behind format_date."""
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%y-%m-%d")
    except (ValueError, TypeError):
        return iso_str[:10]


def format_age(iso_str):
    """Return human-readable age like '3d', '2w', '1mo'."""
    if not iso_str:
        return "   "
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        delta = now - dt
        days = delta.days
        if days < 1:
            return "<1d"
        if days < 7:
            return f"{days}d"
        if days < 30:
            return f"{days // 7}w"
        return f"{days // 30}mo"
    except (ValueError, TypeError):
        return "   "


def state_color(state):
    """Return ANSI color code for a job state."""
    colors = {
        "done": "\033[32m",      # green
        "failed": "\033[31m",    # red
        "blocked": "\033[33m",   # yellow
        "stuck": "\033[31m",     # red
        "working": "\033[36m",   # cyan
        "running": "\033[36m",   # cyan
        "open": "\033[36m",      # cyan
        "starting": "\033[36m",  # cyan
        "stale": "\033[2m",      # dim
        "stopped": "\033[2m",    # dim
        "paused": "\033[34m",    # blue
        "parked": "\033[35m",    # magenta
    }
    return colors.get(state, "")


RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
YELLOW = "\033[33m"
GREEN = "\033[32m"
RED = "\033[31m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
# Black text on a white background (fg 30 + bg 47), used for [C] chain jobs.
BLACK_ON_WHITE = "\033[30;47m"

# Per-category colour override; anything not listed renders in the default
# YELLOW. Kept in sync with CATEGORY_COLORS in sb-agents-dash.py (curses
# pairs there). Every place a category is printed must go through cat_color()
# so the mapping stays consistent across surfaces.
_DEFAULT_CATEGORY_COLORS = {
    "AIW": BOLD + BLUE,
    "PR": BOLD + MAGENTA,
    "C": BLACK_ON_WHITE,
}

_ANSI_COLOR_MAP = {
    "green": BOLD + GREEN,
    "red": BOLD + RED,
    "yellow": YELLOW,
    "cyan": BOLD + CYAN,
    "blue": BOLD + BLUE,
    "grey": DIM,
    "magenta": BOLD + MAGENTA,
    "inverse": BLACK_ON_WHITE,
}

TAG_COLORS_FILE = Path.home() / ".claude" / "aiw-tag-colors.json"


def _load_ansi_tag_colors():
    if TAG_COLORS_FILE.exists():
        try:
            with open(TAG_COLORS_FILE) as f:
                raw = json.load(f)
            return {k: _ANSI_COLOR_MAP[v] for k, v in raw.items() if v in _ANSI_COLOR_MAP}
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    return {}


CATEGORY_COLORS = dict(_DEFAULT_CATEGORY_COLORS)
CATEGORY_COLORS.update(_load_ansi_tag_colors())


def cat_color(cat):
    """ANSI colour for a category chip — the single source of truth."""
    return CATEGORY_COLORS.get(cat, YELLOW)

USE_COLOR = sys.stdout.isatty()


def c(code, text):
    """Apply ANSI color if stdout is a TTY."""
    if not USE_COLOR:
        return text
    return f"{code}{text}{RESET}"


# ── Subcommands ─────────────────────────────────────────────────────────────

def cmd_list(args):
    jobs_dir, sidecar_path, archive_dir, _ = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)
    pins = read_pins(jobs_dir)
    pin_set = set(pins)
    hidden = load_hidden_columns()

    source_dir = archive_dir if args.archived else jobs_dir
    jobs = read_jobs(source_dir) + devin_jobs(sidecar, archived=args.archived)
    if args.backend != "all":
        jobs = [
            j for j in jobs
            if job_backend(j) == args.backend
        ]

    if not jobs:
        label = "archived" if args.archived else "live"
        print(f"No {label} jobs found.")
        return

    activity_map = {}
    held = {}
    if not args.archived:
        activity_map = build_activity_map(jobs)[0]
        held = held_job_ids(read_queue(jobs_dir))

    def state_of(job):
        return listed_state(job, activity_map.get(job["_id"]), held)

    # Apply filters
    if args.state:
        states = set(args.state.split(","))
        jobs = [
            j for j in jobs
            if j.get("state") in states
            or state_of(j) in states
        ]
    if args.tag:
        tags_filter = set(args.tag.split(","))
        jobs = [
            j for j in jobs
            if tags_filter & set(sidecar.get(j["_id"], {}).get("tags", []))
            or job_category(j, sidecar.get(j["_id"], {})) in tags_filter
        ]
    if args.since:
        jobs = [
            j for j in jobs
            if (j.get("createdAt") or "") >= args.since
        ]
    if args.before:
        jobs = [
            j for j in jobs
            if (j.get("createdAt") or "") < args.before
        ]

    # Sort
    sort_key = args.sort or "date"
    if sort_key == "date":
        jobs.sort(key=lambda j: j.get("createdAt", ""), reverse=True)
    elif sort_key == "name":
        jobs.sort(
            key=lambda j: display_name(j, sidecar.get(j["_id"], {})).lower()
        )
    elif sort_key == "state":
        jobs.sort(key=state_of)
    elif sort_key == "category":
        jobs.sort(key=lambda j: job_category(j, sidecar.get(j["_id"], {})))

    if args.json_output:
        output = []
        for job in jobs:
            meta = sidecar.get(job["_id"], {})
            act = activity_map.get(job["_id"])
            last_out = act["last_output"] if act else None
            output.append({
                "id": job["_id"],
                "backend": job_backend(job),
                "name": display_name(job, meta),
                "nameSource": job.get("nameSource", ""),
                "state": job.get("state", ""),
                "rawState": job.get("state", ""),
                "effectiveState": state_of(job),
                "activity": act["level"] if act else "",
                "lastOutputAt": (
                    datetime.fromtimestamp(last_out, timezone.utc)
                    .strftime("%Y-%m-%dT%H:%M:%SZ") if last_out else ""
                ),
                "bgActive": act["bg_active"] if act else 0,
                "template": job.get("template", ""),
                "createdAt": job.get("createdAt", ""),
                "updatedAt": job.get("updatedAt", ""),
                "category": job_category(job, meta),
                "tags": meta.get("tags", []),
                "pinned": job["_id"] in pin_set,
            })
        print(json.dumps(output, indent=2))
        return

    # Chain clustering
    if args.chain:
        clusters, standalone = cluster_chains(jobs)

        for cl in clusters:
            step_count = len(cl["steps"])
            total = cl["total"]
            print(
                f"  {c(CYAN, '▸')} {c(BOLD, cl['chain_name'])} "
                f"({step_count}/{total} steps: {cl['state_summary']})"
            )
            for step in cl["steps"]:
                sid = step["_id"][:8]
                st = state_of(step)
                print(f"      {c(DIM, sid)} {c(state_color(st), st):18s}")
        if standalone:
            print()
            for job in standalone:
                _print_job_row(job, sidecar, pin_set, hidden,
                               activity_map.get(job["_id"]), held)
        return

    # Flat listing
    for job in jobs:
        _print_job_row(job, sidecar, pin_set, hidden,
                       activity_map.get(job["_id"]), held)


def _print_job_row(job, sidecar, pin_set, hidden=None, activity=None, held=()):
    if hidden is None:
        hidden = set()
    jid = job["_id"][:8]
    meta = sidecar.get(job["_id"], {})
    name = display_name(job, meta) or "(unnamed)"
    state = listed_state(job, activity, held)
    created = format_date(job.get("createdAt", ""))
    if activity is not None:
        age = format_age_fine(activity["last_output"] or job.get("updatedAt"))
    else:
        age = format_age(job.get("updatedAt", ""))
    cat = job_category(job, meta)
    pinned = "📌" if job["_id"] in pin_set else "  "

    cat_display = f"[{cat}]" if cat else ""
    cat_padded = c(cat_color(cat), cat_display) + " " * max(0, 12 - len(cat_display))

    parts = ["  "]
    if "id" not in hidden:
        parts.append(f"{c(DIM, jid)} ")
    if "state" not in hidden:
        parts.append(f"{c(state_color(state), state):18s} ")
    if "datetime" not in hidden:
        parts.append(f"{c(DIM, created)} ")
    if "age" not in hidden:
        parts.append(f"{age:>4s} ")
    if "pin" not in hidden:
        parts.append(f"{pinned} ")
    if "category" not in hidden:
        parts.append(f"{cat_padded} ")
    parts.append(name[:60])
    print("".join(parts))


def cmd_tag(args):
    jobs_dir, sidecar_path, _, _ = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)

    if args.auto:
        jobs = read_jobs(jobs_dir) + devin_jobs(sidecar)
        tagged_count = 0
        for job in jobs:
            jid = job["_id"]
            meta = sidecar.get(jid, {})
            name = display_name(job, meta)

            if meta.get("category"):
                continue

            cat = auto_categorize(name)
            if cat:
                if jid not in sidecar:
                    sidecar[jid] = {}
                sidecar[jid]["category"] = cat
                tagged_count += 1
                print(f"  {c(DIM, jid[:8])} → {c(cat_color(cat), f'[{cat}]'):18s} {name[:60]}")

        save_sidecar(sidecar_path, sidecar)
        print(f"\nTagged {tagged_count} job(s).")
        return

    if not args.job_id:
        print("Error: job ID required (or use --auto)", file=sys.stderr)
        sys.exit(1)

    devin_ids = [j["_id"] for j in devin_jobs(sidecar)]
    jid = _resolve_job_id(args.job_id, jobs_dir, devin_ids)
    if not jid:
        print(f"Error: no job matching '{args.job_id}'", file=sys.stderr)
        sys.exit(1)

    if jid not in sidecar:
        sidecar[jid] = {}

    if args.category:
        sidecar[jid]["category"] = args.category
        print(
            f"Set category {c(cat_color(args.category), f'[{args.category}]')} "
            f"on {jid[:8]}"
        )

    if args.tags:
        existing = set(sidecar[jid].get("tags", []))
        existing.update(args.tags)
        sidecar[jid]["tags"] = sorted(existing)
        print(f"Tags on {jid[:8]}: {', '.join(sorted(existing))}")

    save_sidecar(sidecar_path, sidecar)


def cmd_archive(args):
    jobs_dir, sidecar_path, archive_dir, archive_log = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)
    pins = read_pins(jobs_dir)
    pin_set = set(pins)
    jobs = read_jobs(jobs_dir) + devin_jobs(sidecar)

    terminal_states = {"done", "failed", "stopped"}
    skipped_external = 0

    if args.job_id:
        # Archive specific job
        jid = _resolve_job_id(
            args.job_id, jobs_dir, [j["_id"] for j in jobs if is_devin(j)]
        )
        if not jid:
            print(f"Error: no job matching '{args.job_id}'", file=sys.stderr)
            sys.exit(1)
        candidates = [j for j in jobs if j["_id"] == jid]
        non_terminal = [
            j for j in candidates
            if j.get("state") not in terminal_states
        ]
        if non_terminal:
            st = non_terminal[0].get("state", "?")
            if is_devin(non_terminal[0]):
                print(
                    f"Error: Devin session {jid[:8]} is still open — "
                    f"stop it before archiving",
                    file=sys.stderr,
                )
                sys.exit(1)
            print(
                f"Error: job {jid[:8]} is in non-terminal state '{st}' "
                f"(only done/failed/stopped can be archived)",
                file=sys.stderr,
            )
            sys.exit(1)
    elif args.older_than:
        days = _parse_duration(args.older_than)
        cutoff = datetime.now(timezone.utc).timestamp() - (days * 86400)
        candidates = []
        for j in jobs:
            state = j.get("state", "")
            if state not in terminal_states:
                continue
            if j["_id"] in pin_set:
                continue
            if not is_workspace_job(j):
                skipped_external += 1
                continue
            meta = sidecar.get(j["_id"], {})
            if "keep" in meta.get("tags", []):
                continue
            updated = j.get("updatedAt", "")
            if not updated:
                continue
            try:
                dt = datetime.fromisoformat(
                    updated.replace("Z", "+00:00")
                )
                if dt.timestamp() < cutoff:
                    candidates.append(j)
            except (ValueError, TypeError):
                continue
    else:
        print("Error: provide a job ID or --older-than", file=sys.stderr)
        sys.exit(1)

    if not candidates:
        msg = "No jobs eligible for archiving."
        if skipped_external:
            msg += (
                f" ({skipped_external} external-project job(s) skipped"
                " — use archive <id> to target individually)"
            )
        print(msg)
        return

    dry_run = not args.yes

    if dry_run:
        print(f"Would archive {len(candidates)} job(s) (pass --yes to execute):\n")
    elif any(not is_devin(j) for j in candidates):
        archive_dir.mkdir(parents=True, exist_ok=True)

    for job in candidates:
        jid = job["_id"]
        name = display_name(job, sidecar.get(jid, {})) or "(unnamed)"
        created = job.get("createdAt", "")
        date_str = format_date(created)

        if is_devin(job):
            if dry_run:
                print(f"  {c(DIM, jid[:8])} [devin] {name[:50]}")
            else:
                meta = sidecar.setdefault(jid, {})
                meta["backend"] = "devin"
                if job.get("cwd"):
                    meta["cwd"] = job["cwd"]
                meta["archivedAt"] = datetime.now(timezone.utc).isoformat()
                meta.setdefault("originalName", name)
                cat = job_category(job, meta)
                if cat and not meta.get("category"):
                    meta["category"] = cat
                archive_log.parent.mkdir(parents=True, exist_ok=True)
                with open(archive_log, "a") as f:
                    f.write(
                        f"{datetime.now(timezone.utc).isoformat()} "
                        f"ARCHIVE {jid} \"{name}\" → \"{name}\"\n"
                    )
                print(f"  Archived {c(DIM, jid[:8])} [devin] {name[:50]}")
            continue

        # Build archived name: YY-MM-DD [CAT] Title
        cat = (
            sidecar.get(jid, {}).get("category", "")
            or auto_categorize(name)
        )
        # Strip existing date/bracket prefixes to avoid duplication
        clean_name = re.sub(r"^\d{2}-\d{2}-\d{2}\s+", "", name)
        clean_name = re.sub(r"^\[\d{4}-\d{2}-\d{2}\]\s+", "", clean_name)
        clean_name = re.sub(r"^\[[\w-]+\]\s*", "", clean_name)
        clean_name = re.sub(r"^\[[\w-]+\]\s*", "", clean_name)

        archived_name = f"{date_str}"
        if cat:
            archived_name += f" [{cat}]"

        # Chain steps: move n/m right after [C] tag
        chain_m = match_chain(clean_name)
        if chain_m:
            n, total = chain_m.group(2), chain_m.group(3)
            chain_title = chain_m.group(1).strip()
            step_rest = re.sub(
                r"^(?:Step\s*)?\d+\s*[—–\-:]\s*", "",
                chain_m.group(4),
            ).strip()
            if step_rest:
                archived_name += f" {n}/{total}: {chain_title} — {step_rest}"
            else:
                archived_name += f" {n}/{total}: {chain_title}"
        else:
            archived_name += f" {clean_name}"

        if dry_run:
            print(f"  {c(DIM, jid[:8])} {name[:50]}")
            print(f"         → {archived_name[:60]}")
        else:
            # Store original name in sidecar
            if jid not in sidecar:
                sidecar[jid] = {}
            sidecar[jid]["originalName"] = name
            sidecar[jid]["archivedAt"] = datetime.now(
                timezone.utc
            ).isoformat()
            if cat and not sidecar[jid].get("category"):
                sidecar[jid]["category"] = cat

            # Update name in state.json
            state_file = Path(job["_dir"]) / "state.json"
            with open(state_file) as f:
                state_data = json.load(f)
            state_data["name"] = archived_name
            with open(state_file, "w") as f:
                json.dump(state_data, f, indent=2, ensure_ascii=False)

            # Move directory
            src = Path(job["_dir"])
            dst = archive_dir / jid
            shutil.move(str(src), str(dst))

            # Append to archive log
            log_entry = (
                f"{datetime.now(timezone.utc).isoformat()} "
                f"ARCHIVE {jid} \"{name}\" → \"{archived_name}\"\n"
            )
            with open(archive_log, "a") as f:
                f.write(log_entry)

            print(f"  Archived {c(DIM, jid[:8])} {name[:50]}")

    if not dry_run:
        prune_jira_links(sidecar, [j["_id"] for j in candidates])
        save_sidecar(sidecar_path, sidecar)
        prune_pr_links_cache([j["_id"] for j in candidates])
        print(f"\nArchived {len(candidates)} job(s).")
    else:
        print(f"\nDry run — {len(candidates)} job(s) would be archived.")
    if skipped_external:
        print(
            f"  ({skipped_external} external-project job(s) skipped)"
        )


def cmd_restore(args):
    jobs_dir, sidecar_path, archive_dir, archive_log = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)

    if not args.job_id:
        print("Error: job ID required", file=sys.stderr)
        sys.exit(1)

    archived_devin = {
        j["_id"]: j for j in devin_jobs(sidecar, archived=True)
    }
    jid = _resolve_job_id(args.job_id, archive_dir, list(archived_devin))
    if not jid:
        print(
            f"Error: no archived job matching '{args.job_id}'",
            file=sys.stderr,
        )
        sys.exit(1)

    if jid in archived_devin:
        sidecar[jid].pop("archivedAt", None)
        save_sidecar(sidecar_path, sidecar)
        name = display_name(archived_devin[jid], sidecar[jid])
        archive_log.parent.mkdir(parents=True, exist_ok=True)
        with open(archive_log, "a") as f:
            f.write(
                f"{datetime.now(timezone.utc).isoformat()} "
                f"RESTORE {jid} \"{name}\"\n"
            )
        print(f"Restored {c(DIM, jid[:8])} [devin] {name[:60]}")
        return

    src = archive_dir / jid
    dst = jobs_dir / jid

    if dst.exists():
        print(f"Error: {jid} already exists in live jobs", file=sys.stderr)
        sys.exit(1)

    # Restore original name from sidecar
    meta = sidecar.get(jid, {})
    original_name = meta.get("originalName")

    if original_name:
        state_file = src / "state.json"
        with open(state_file) as f:
            state_data = json.load(f)
        state_data["name"] = original_name
        with open(state_file, "w") as f:
            json.dump(state_data, f, indent=2, ensure_ascii=False)

    # Move back
    shutil.move(str(src), str(dst))

    # Update sidecar
    if jid in sidecar:
        sidecar[jid].pop("archivedAt", None)
        sidecar[jid].pop("originalName", None)
        if not sidecar[jid]:
            del sidecar[jid]
    save_sidecar(sidecar_path, sidecar)

    # Log
    restored_name = original_name or "(unknown)"
    log_entry = (
        f"{datetime.now(timezone.utc).isoformat()} "
        f"RESTORE {jid} \"{restored_name}\"\n"
    )
    with open(archive_log, "a") as f:
        f.write(log_entry)

    print(f"Restored {c(DIM, jid[:8])} {restored_name[:60]}")


def _load_job(partial_id, jobs_dir, archive_dir, devin_job_list=()):
    """Resolve a partial ID against live then archived jobs, plus any Devin
    jobs passed in.

    Returns (job_dict, state_file_path) with _id/_dir set, or (None, None).
    Devin jobs come back as (job, None): they have no state.json.
    """
    devin_by_id = {j["_id"]: j for j in devin_job_list}
    for search_dir in (jobs_dir, archive_dir):
        jid = _resolve_job_id(
            partial_id, search_dir,
            devin_by_id if search_dir == jobs_dir else (),
        )
        if not jid:
            continue
        if jid in devin_by_id:
            return devin_by_id[jid], None
        state_file = search_dir / jid / "state.json"
        if not state_file.exists():
            continue
        try:
            with open(state_file) as f:
                job = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
        job["_id"] = jid
        job["_dir"] = str(search_dir / jid)
        return job, state_file
    return None, None


def cmd_prompts(args):
    jobs_dir, sidecar_path, archive_dir, _ = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)
    job, _ = _load_job(
        args.job_id, jobs_dir, archive_dir,
        sum(devin_jobs_split(sidecar), []),
    )
    if not job:
        print(f"Error: no job matching '{args.job_id}'", file=sys.stderr)
        sys.exit(1)

    if is_devin(job):
        transcript = find_devin_transcript(job.get("sessionId", ""))
    else:
        transcript = transcript_path(job)
    if not transcript:
        print(
            f"Error: no transcript found for job {job['_id'][:8]} "
            f"(sessionId={job.get('sessionId', '?')})",
            file=sys.stderr,
        )
        sys.exit(1)

    if is_devin(job):
        prompts = [
            text for kind, text in parse_devin_transcript(transcript)
            if kind == "user"
        ]
    else:
        prompts = extract_prompts(transcript)
    if args.max_chars > 0:
        prompts = [
            p if len(p) <= args.max_chars else p[: args.max_chars] + " …[truncated]"
            for p in prompts
        ]

    if args.json_output:
        print(json.dumps({
            "id": job["_id"],
            "name": display_name(job, sidecar.get(job["_id"], {})),
            "state": job.get("state", ""),
            "transcript": str(transcript),
            "prompts": prompts,
        }, indent=2, ensure_ascii=False))
        return

    if not prompts:
        print("No user prompts found in transcript.")
        return

    shown = display_name(job, sidecar.get(job["_id"], {})) or "(unnamed)"
    print(f"{c(BOLD, shown)} {c(DIM, job['_id'][:8])}\n")
    for i, prompt in enumerate(prompts, 1):
        print(c(CYAN, f"── prompt {i}/{len(prompts)} " + "─" * 40))
        print(prompt)
        print()


def cmd_rename(args):
    jobs_dir, sidecar_path, archive_dir, archive_log = resolve_paths(args)

    new_name = " ".join(args.name).strip()
    if not new_name:
        print("Error: new name must not be empty", file=sys.stderr)
        sys.exit(1)

    sidecar = load_sidecar(sidecar_path)
    job, state_file = _load_job(
        args.job_id, jobs_dir, archive_dir,
        sum(devin_jobs_split(sidecar), []),
    )
    if not job:
        print(f"Error: no job matching '{args.job_id}'", file=sys.stderr)
        sys.exit(1)

    jid = job["_id"]
    if is_devin(job):
        _rename_devin(job, new_name, sidecar, sidecar_path, archive_log)
        return

    old_name = job.get("name", "")
    if old_name == new_name:
        print(f"Name unchanged on {jid[:8]}: {new_name[:60]}")
        return

    # Live jobs hold state in the daemon; a rename would be silently
    # overwritten on the next state flush. Only terminal jobs are safe.
    terminal_states = {"done", "failed", "stopped"}
    if job.get("state") not in terminal_states and not args.force:
        print(
            f"Error: job {jid[:8]} is in non-terminal state "
            f"'{job.get('state', '?')}' — the daemon may overwrite the "
            f"rename. Pass --force to rename anyway.",
            file=sys.stderr,
        )
        sys.exit(1)

    if jid not in sidecar:
        sidecar[jid] = {}
    # Keep the earliest pre-rename name so repeated renames stay auditable.
    sidecar[jid].setdefault("originalName", old_name)
    sidecar[jid]["renamedAt"] = datetime.now(timezone.utc).isoformat()

    # A [CAT] prefix on the new name is authoritative — sync the sidecar
    # category so a separate `tag` call isn't needed.
    cat_match = re.match(r"^\[([A-Z0-9-]+)\]", new_name)
    if cat_match:
        sidecar[jid]["category"] = cat_match.group(1)

    job["name"] = new_name
    job["nameSource"] = "user"
    state_data = {k: v for k, v in job.items() if not k.startswith("_")}
    with open(state_file, "w") as f:
        json.dump(state_data, f, indent=2, ensure_ascii=False)

    save_sidecar(sidecar_path, sidecar)

    log_entry = (
        f"{datetime.now(timezone.utc).isoformat()} "
        f"RENAME {jid} \"{old_name}\" → \"{new_name}\"\n"
    )
    archive_log.parent.mkdir(parents=True, exist_ok=True)
    with open(archive_log, "a") as f:
        f.write(log_entry)

    print(f"Renamed {c(DIM, jid[:8])}")
    print(f"  {c(DIM, old_name[:70] or '(unnamed)')}")
    print(f"  → {new_name[:70]}")
    if cat_match:
        synced = cat_match.group(1)
        print(f"  Category synced: {c(cat_color(synced), f'[{synced}]')}")


def _rename_devin(job, new_name, sidecar, sidecar_path, archive_log):
    jid = job["_id"]
    old_name = display_name(job, sidecar.get(jid, {}))
    if write_devin_name(
        sidecar, jid, new_name, old_name, job.get("cwd", "")
    ):
        print(f"Name unchanged on {jid[:8]}: {new_name[:60]}")
        return
    save_sidecar(sidecar_path, sidecar)

    archive_log.parent.mkdir(parents=True, exist_ok=True)
    with open(archive_log, "a") as f:
        f.write(
            f"{datetime.now(timezone.utc).isoformat()} "
            f"RENAME {jid} \"{old_name}\" → \"{new_name}\"\n"
        )

    print(f"Renamed {c(DIM, jid[:8])} [devin]")
    print(f"  {c(DIM, old_name[:70] or '(unnamed)')}")
    print(f"  → {new_name[:70]}")
    cat_match = re.match(r"^\[([A-Z0-9-]+)\]", new_name)
    if cat_match:
        synced = cat_match.group(1)
        print(f"  Category synced: {c(cat_color(synced), f'[{synced}]')}")


def cmd_wrap_prompt(args):
    sys.stdout.write(wrap_devin_prompt(sys.stdin.read()))


def cmd_devin_sessions(args):
    try:
        sessions = list_devin_sessions(args.cwd or os.getcwd())
    except Exception:
        return
    for sess in sessions:
        sid = sess.get("id") if isinstance(sess, dict) else None
        if sid:
            print(sid)


def cmd_devin_state(args):
    """One line: state<TAB>signal<TAB>acu (acu/signal "-" when absent)."""
    try:
        sess = devin_session_by_id(args.session_id)
        if not sess:
            print("unknown\t-\t-")
            sys.exit(1)
        pending, ignored = devin_session_signals()
        state = devin_session_to_job(
            sess, pending=pending, ignored=ignored
        )["state"]
        sid = sess["id"]
        signal_name = (
            "pending" if sid in pending
            else "ignored" if sid in ignored else "-"
        )
        acu = sess.get("acu")
        acu_text = f"{acu:.2f}" if isinstance(acu, (int, float)) else "-"
    except SystemExit:
        raise
    except Exception:
        print("unknown\t-\t-")
        sys.exit(1)
    print(f"{state}\t{signal_name}\t{acu_text}")


def cmd_zombies(args):
    jobs_dir, sidecar_path, _, _ = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)
    jobs = read_jobs(jobs_dir) + devin_jobs(sidecar)

    activity_map, _, mem_map = build_activity_map(jobs)
    zombies = [j for j in jobs if is_zombie(j, activity_map.get(j["_id"]))]

    if not zombies:
        print("No zombie jobs found.")
        return

    # Oldest output first
    zombies.sort(
        key=lambda j: activity_map[j["_id"]]["last_output"] or 0
    )

    print(f"Found {len(zombies)} zombie job(s):\n")
    for job in zombies:
        jid = job["_id"][:8]
        tag = "[devin] " if is_devin(job) else ""
        name = tag + (
            display_name(job, sidecar.get(job["_id"], {})) or "(unnamed)"
        )
        act = activity_map[job["_id"]]
        state = effective_state(job, act)
        age = format_age_fine(act["last_output"] or job.get("updatedAt"))
        created = format_date(job.get("createdAt", ""))
        mem = format_mem(mem_map.get(job["_id"]))
        print(
            f"  {c(DIM, jid)} {c(state_color(state), state):18s} "
            f"{c(DIM, created)} {age:>4s}  {mem:>5s}  {name[:60]}"
        )

    print(
        f"\n  {c(DIM, 'To remove, use: claude rm <id> (interactive, per-job)')}"
    )
    if any(is_devin(j) for j in zombies):
        print(f"  {c(DIM, 'Devin sessions: devin rm <id>')}")


def cmd_pins(args):
    jobs_dir, sidecar_path, _, _ = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)
    pins = read_pins(jobs_dir)
    live_devin, archived_devin = devin_jobs_split(sidecar)
    jobs = read_jobs(jobs_dir) + live_devin + archived_devin
    job_ids = {j["_id"] for j in jobs}
    archived_ids = {j["_id"] for j in archived_devin}

    if not pins:
        print("No pinned jobs.")
        return

    print(f"Pinned jobs ({len(pins)}):\n")
    orphaned = []
    for pid in pins:
        if pid in job_ids:
            job = next(j for j in jobs if j["_id"] == pid)
            name = display_name(job, sidecar.get(pid, {})) or "(unnamed)"
            state = "archived" if pid in archived_ids else job.get("state", "?")
            if is_devin(job):
                name = f"[devin] {name}"
            print(
                f"  📌 {c(DIM, pid[:8])} "
                f"{c(state_color(state), state):18s} {name[:60]}"
            )
        else:
            orphaned.append(pid)
            print(f"  ⚠  {c(DIM, pid[:8])} {c(RED, 'ORPHANED')}")

    if orphaned:
        print(f"\n{len(orphaned)} orphaned pin(s) found.")
        print(
            f"  {c(DIM, 'Orphaned pins reference jobs that no longer exist.')}"
        )


# ── Run-after queue ─────────────────────────────────────────────────────────

QUEUE_SETTLE_SECS = 120
QUEUE_POLL_SECS = 5
QUEUE_PREFIX = "queued:"
# How long a claimed entry may stay "launching" before the steps behind it
# give up. launch_queued's own limits are 92 s (Claude) and 90 s (Devin).
QUEUE_LAUNCH_GRACE_SECS = 300
QUEUE_GONE_KEEP = 200
QUEUE_LOST_ERROR = (
    "launched, but the new session could not be identified; "
    "chained entries need a new parent"
)


def _queue_path(jobs_dir):
    return Path(jobs_dir) / "queue.json"


@contextlib.contextmanager
def queue_lock(jobs_dir):
    """Exclusive flock held across every queue.json read-modify-write."""
    Path(jobs_dir).mkdir(parents=True, exist_ok=True)
    with open(Path(jobs_dir) / "queue.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def read_queue(jobs_dir):
    """queue.json entries; [] when missing/corrupt, invalid items dropped."""
    try:
        with open(_queue_path(jobs_dir)) as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(data, list):
        return []
    entries = []
    for e in data:
        if not isinstance(e, dict):
            continue
        if not isinstance(e.get("id"), str) or not e.get("id"):
            continue
        if not isinstance(e.get("prompt"), str):
            continue
        if not e.get("prompt") and not e.get("chain_path"):
            continue
        after = e.get("after")
        if isinstance(after, str):
            after = [after]
        if (not isinstance(after, list) or not after
                or not all(isinstance(a, str) and a for a in after)):
            continue
        entries.append({**e, "after": after})
    straighten_queue(entries)
    return entries


def entry_parents(entry):
    after = entry.get("after")
    return [after] if isinstance(after, str) else list(after or [])


# ── Queued ids that left the queue ──────────────────────────────────────────
# A `queued:<id>` parent names a queue entry, and the entry goes away when it
# launches or is removed. Anything written afterwards that still names it (a
# prompt typed while the parent launched, a watcher tick in the middle of a
# launch) would find no parent. queue-gone.json records what each departed id
# became, so those references can follow it:
#   {"<qid>": {"at": <epoch>, "to": [<parent id>, ...] | null, "lost": bool}}
# `to` is the job it launched as, or the parents of a removed entry; null
# means the launch is still in flight, `lost` that it gave no job id.
# Written only under queue_lock.

def _queue_gone_path(jobs_dir):
    return Path(jobs_dir) / "queue-gone.json"


def read_queue_gone(jobs_dir):
    """queue-gone.json records; {} when missing/corrupt, bad items dropped."""
    try:
        data = json.loads(_queue_gone_path(jobs_dir).read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    gone = {}
    for qid, rec in data.items():
        if not isinstance(rec, dict):
            continue
        to = rec.get("to")
        if to is not None and not (
            isinstance(to, list) and to
            and all(isinstance(t, str) and t for t in to)
        ):
            continue
        at = rec.get("at")
        if isinstance(at, bool) or not isinstance(at, (int, float)):
            at = 0
        gone[qid] = {"at": at, "to": to, "lost": bool(rec.get("lost"))}
        after = rec.get("after")
        if (isinstance(after, list) and after
                and all(isinstance(a, str) and a for a in after)):
            gone[qid]["after"] = after
    return gone


def _write_queue_gone(jobs_dir, gone):
    """Atomic replace of queue-gone.json, newest QUEUE_GONE_KEEP kept."""
    newest = sorted(gone.items(), key=lambda kv: kv[1]["at"])[-QUEUE_GONE_KEEP:]
    path = _queue_gone_path(jobs_dir)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(dict(newest), f, indent=2)
    os.replace(tmp, path)


def _note_gone(jobs_dir, qid, to=None, lost=False, after=None):
    """Record what queued id `qid` became. The caller holds queue_lock.
    `after` is what a launched entry waited behind (see queue_heirs); a later
    note for the same id keeps it."""
    gone = read_queue_gone(jobs_dir)
    after = after or (gone.get(qid) or {}).get("after")
    gone[qid] = {"at": time.time(), "to": to, "lost": lost}
    if after:
        gone[qid]["after"] = list(after)
    _write_queue_gone(jobs_dir, gone)


def _forget_gone(jobs_dir, qid):
    """`qid` is back in the queue. The caller holds queue_lock."""
    gone = read_queue_gone(jobs_dir)
    if gone.pop(qid, None) is not None:
        _write_queue_gone(jobs_dir, gone)


def queue_heirs(gone):
    """{job: [job, ...]}: for each job a launched step waited behind, the
    jobs those steps became, newest launch first. A queue hangs off its root
    job, so when the root finishes and the first step launches, the queue
    hangs off that new job: this is how to find it again. Steps taken out,
    still launching or lost are left out."""
    heirs = {}
    for rec in sorted(gone.values(), key=lambda r: r["at"], reverse=True):
        after, to = rec.get("after") or [], rec.get("to") or []
        if rec.get("lost") or not after or len(to) != 1:
            continue
        old, new = after[0], to[0]
        if old == new or old.startswith(QUEUE_PREFIX) or new.startswith(QUEUE_PREFIX):
            continue
        heirs.setdefault(old, []).append(new)
    return heirs


def queue_heir(job_id, heirs, roots):
    """The job the queue that hung off job_id hangs off now: followed through
    queue_heirs until a job in `roots` (the jobs that head a queue now). With
    no such job, the newest launch at each hop. job_id itself when it still
    heads a queue or nothing was launched from behind it."""
    cur, seen = job_id, {job_id}
    while cur not in roots:
        options = [j for j in heirs.get(cur, []) if j not in seen]
        if not options:
            break
        cur = next((j for j in options if j in roots), options[0])
        seen.add(cur)
    return cur


def _follow_gone(after, live, gone):
    """`after` with each departed `queued:<id>` swapped for what it became,
    followed through chains of departures. Order kept, duplicates dropped."""
    out, todo, seen = [], list(after), set()
    while todo:
        ref = todo.pop(0)
        if ref in seen:
            continue
        seen.add(ref)
        qid = ref[len(QUEUE_PREFIX):] if ref.startswith(QUEUE_PREFIX) else ""
        to = gone[qid]["to"] if qid in gone and qid not in live else None
        if to:
            todo = list(to) + todo
        else:
            out.append(ref)
    return out or list(after)


def resolve_gone_parents(entries, gone):
    """Re-point, in place, every entry whose parent has left the queue at
    what that parent became. Returns the ids of the entries changed."""
    if not gone:
        return []
    live = {e["id"] for e in entries}
    changed = []
    for e in entries:
        after = _follow_gone(e["after"], live, gone)
        if after != e["after"]:
            e["after"] = after
            changed.append(e["id"])
    return changed


def queue_root_job(entry, by_id, gone=None):
    """The real job an entry ultimately waits behind: its first parent,
    followed through queued parents. None on a missing parent or a cycle.
    With `gone` (read_queue_gone), a parent that is launching counts as
    still there: it is out of the queue and has no job yet, so until it
    does its queue is still the queue of the job it waited behind."""
    rid, seen = (entry_parents(entry) or [""])[0], set()
    while rid.startswith(QUEUE_PREFIX):
        if rid in seen:
            return None
        seen.add(rid)
        qid = rid[len(QUEUE_PREFIX):]
        parent = by_id.get(qid)
        if parent is None:
            rec = (gone or {}).get(qid)
            if not (rec and rec["to"] is None and not rec["lost"]
                    and rec.get("after")
                    and time.time() - rec["at"] < QUEUE_LAUNCH_GRACE_SECS):
                return None
            rid = rec["after"][0]
            continue
        rid = (entry_parents(parent) or [""])[0]
    return rid


# ── Held jobs: a session parked as a queue step ─────────────────────────────
#
# A held entry is a normal queue entry plus "job_id" (shown as `parked`; the
# code still says held). A live job is paused (SIGSTOP) while it waits and
# resumed (SIGCONT) when the queue reaches it, so it stays the same session
# with its transcript intact. When its process is gone by then, or was
# replaced, the same session is woken with `claude --bg --resume` instead.
# The optional "hold" object records what the job was doing when parked:
# {"pid": <process then, 0 = none>, "mid_turn": bool, "at": <stamp>}. An
# entry without one counts as {"pid": 0, "mid_turn": true}.
#
# Parked is not paused. "paused" on a held entry means what it means on any
# entry: the watcher skips it, so the job is not resumed at its turn and the
# steps behind it wait, until the flag is cleared. The job stays frozen and
# parked the whole time.

def entry_is_held(entry):
    return bool(entry.get("job_id"))


def queue_entry_state(entry):
    """The state a queue entry is shown with: `failed`, `running` (a chain
    whose run is under way), `paused`, `parked` or `queued`."""
    if entry.get("error"):
        return "failed"
    if chain_entry_running(entry):
        return "running"
    if entry.get("paused"):
        return STATE_PAUSED
    return STATE_PARKED if entry_is_held(entry) else "queued"


def held_job_ids(entries):
    """{job_id: entry} for every held entry."""
    return {e["job_id"]: e for e in entries if entry_is_held(e)}


def queue_listed(entries, parent_ref):
    """The entries that wait behind parent_ref (a job id or `queued:<id>`),
    in the order a queue is listed: breadth-first over first parents, file
    order among entries that share one. The dashboard draws a queue as this
    one flat list (_collect_queue_entries, chain_tree_nodes), also when two
    steps wait behind the same step, so the end of a queue (queue_tail_ref)
    and a move (move_queue_entry) go by it too."""
    by_after = {}
    for e in entries:
        by_after.setdefault((entry_parents(e) or [""])[0], []).append(e)
    pending, seen, listed = list(by_after.get(parent_ref, [])), set(), []
    while pending:
        e = pending.pop(0)
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        listed.append(e)
        pending.extend(by_after.get(f"{QUEUE_PREFIX}{e['id']}", []))
    return listed


def queue_tail_ref(entries, root_id):
    """What a step added at the end of root_id's queue waits behind: the last
    entry of the queue as listed (queue_listed), or root_id when nothing
    waits behind it."""
    listed = queue_listed(entries, root_id)
    return f"{QUEUE_PREFIX}{listed[-1]['id']}" if listed else root_id


# ── A queue is a straight line ──────────────────────────────────────────────
# Each step waits behind exactly one other thing in its queue: the job the
# queue hangs off, or the step listed just above it. Two steps never wait
# behind the same one, so the order a queue is listed in is the order it runs
# in. read_queue and write_queue both run straighten_queue, so no caller sees
# or stores anything else, and a queue.json written before this rule (when A
# on a row that already had a step behind it made a fork) is read as the
# list it was shown as. enqueue gives a new step its place (_place_in_line).
# An entry may still name parents outside its queue after the first (A on a
# selection of jobs): those are extra things to wait for, not a place.

def _queue_top_refs(entries):
    """What each queue hangs off, in file order: every first parent that is
    not a step still in the queue (a job id, or a queued id that is gone)."""
    ids = {e["id"] for e in entries}
    tops = []
    for e in entries:
        ref = e["after"][0]
        if ref.startswith(QUEUE_PREFIX) and ref[len(QUEUE_PREFIX):] in ids:
            continue
        if ref not in tops:
            tops.append(ref)
    return tops


def straighten_queue(entries):
    """Make every queue a straight line, in place -> True when anything
    changed. Each queue keeps its listed order (queue_listed): every step is
    re-pointed at the step listed above it, the first at what the queue hangs
    off. Parents after the first are kept unless they are in the same queue
    (already implied by the order, or a deadlock). Entries whose parents
    loop hang off nothing and are left as they are."""
    lines = [(top, queue_listed(entries, top)) for top in _queue_top_refs(entries)]
    changed = False
    for top, listed in lines:
        own = {top} | {f"{QUEUE_PREFIX}{e['id']}" for e in listed}
        prev = top
        for e in listed:
            after = [prev] + list(dict.fromkeys(
                a for a in e["after"][1:] if a not in own
            ))
            if after != e["after"]:
                e["after"] = after
                changed = True
            prev = f"{QUEUE_PREFIX}{e['id']}"
    return changed


def _place_in_line(entries, entry):
    """Give a new entry (not yet in `entries`, a straight-line queue) its
    place, changing both in place. It goes behind the parent it names that
    is listed last in that queue: right after it when that is a queued step
    (the step that waited there now waits behind the new one), or at the end
    of the queue when it is the job the queue hangs off. Its other parents
    in that queue are dropped; parents outside it are kept. An entry nothing
    else shares a first parent with stays as it is: that covers a step put
    back after a failed launch, whose followers still name it."""
    first = entry["after"][0]
    by_id = {e["id"]: e for e in entries}
    parent = by_id.get(first[len(QUEUE_PREFIX):]) if first.startswith(QUEUE_PREFIX) else None
    listed = queue_listed_with(entries, parent) if parent else queue_listed(entries, first)
    if not listed:
        return
    top = listed[0]["after"][0]
    refs = [top] + [f"{QUEUE_PREFIX}{e['id']}" for e in listed]
    anchor = max((a for a in entry["after"] if a in refs), key=refs.index)
    others = [a for a in entry["after"] if a not in refs]
    if anchor == top:
        anchor = refs[-1]
    else:
        ref = f"{QUEUE_PREFIX}{entry['id']}"
        for e in listed:
            if e["after"][0] == anchor:
                e["after"][0] = ref
    entry["after"] = [anchor] + others


def queue_end_now(entries, gone, root, seen_tail=""):
    """What a step added at the end of a queue waits behind, when the caller
    chose that queue from an older read of queue.json: `root` is the job it
    hung off then and `seen_tail` the last step it had (a `queued:<id>` ref;
    "" when it had none). The watcher may have moved the queue on since:
    the root finished and the first step launched, so the queue hangs off
    the new job and nothing waits behind `root` any more. The last step
    seen says where the queue is now: still in it, launching (its ref is
    kept, settle_queue_dependents re-points it), launched (the job it
    became) or taken out (what it waited behind). The answer is the end of
    the queue that is in now. With no step seen, or one nothing is known
    of, it is the end of what waits behind `root`."""
    anchor = root
    if seen_tail.startswith(QUEUE_PREFIX):
        live = {e["id"] for e in entries}
        now = _follow_gone([seen_tail], live, gone)[0]
        qid = now[len(QUEUE_PREFIX):] if now.startswith(QUEUE_PREFIX) else ""
        rec = gone.get(qid)
        if not qid or qid in live or (rec and not rec["lost"]):
            anchor = now
    return queue_tail_ref(entries, anchor)


def hold_job_in_queue(jobs_dir, job_id, target_root, *, backend, name,
                      category, prompt, cwd, group_id="", hold=None,
                      seen_tail=""):
    """Put a job at the end of target_root's queue as a held (parked) step,
    and move the steps queued behind it along, order kept -> (entry, error).
    `hold`, when given, is stored on the entry as is. `seen_tail` is the
    last step the caller saw in that queue: the job goes to the end of the
    queue that step is in now (queue_end_now), also when the queue no longer
    hangs off target_root."""
    if target_root == job_id:
        return None, "the job is the root of that queue"
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        gone = read_queue_gone(jobs_dir)
        resolve_gone_parents(entries, gone)
        held = held_job_ids(entries)
        if job_id in held:
            return None, "the job is already parked in a queue"
        if target_root in held:
            return None, "that queue's root is a parked job"
        tail = queue_end_now(entries, gone, target_root, seen_tail)
        by_id = {e["id"]: e for e in entries}
        if queue_root_job({"after": [tail]}, by_id) == job_id:
            return None, "moving the job there would make a cycle"
        entry = {
            **new_queue_entry(tail, backend, category, name,
                              prompt or name or job_id, cwd, group_id),
            "job_id": job_id,
        }
        if hold is not None:
            entry["hold"] = dict(hold)
        ref = f"{QUEUE_PREFIX}{entry['id']}"
        for e in entries:
            if job_id in e["after"]:
                e["after"] = list(dict.fromkeys(
                    ref if a == job_id else a for a in e["after"]
                ))
        entries.append(entry)
        resolve_gone_parents(entries, read_queue_gone(jobs_dir))
        write_queue(jobs_dir, entries)
    return entry, ""


def _held_job_pid(job_id, roster):
    """(backend, pid) of a held job's live session; pid is 0 when gone."""
    if job_id in roster:
        return "claude", roster[job_id]
    return "devin", devin_lock_pid(job_id) or 0


def job_mid_turn(state):
    """True when a Claude state.json shows work in flight: the job is working,
    or something (a tool call, a background task) is not settled."""
    return state.get("state") == "working" or not claude_state_settled(state)


_CAT_PREFIX_RE = re.compile(r"^\[[A-Z0-9-]+\]\s*")


def park_job(jobs_dir, job_id, target_root, *, sidecar_path=None, group_id="",
             backend="", name="", category="", prompt="", cwd="",
             seen_tail=""):
    """Park a job at the end of target_root's queue -> (entry, error). A live
    job that is not paused yet is paused first (and resumed again when the
    entry cannot be written). A stopped or stale Claude job is parked with
    no signal. The dashboard and `queue --park` both come through here.
    `seen_tail`: the last step the caller saw in that queue, so the job
    still goes to its end when the queue has moved on (queue_end_now)."""
    state = None
    sess = None
    # Only "claude" and "devin" narrow the lookup; anything else (a row that
    # still carries Claude Code's own "daemon") means work it out.
    if backend != "devin":
        state = _read_state_file(Path(jobs_dir) / job_id / "state.json")
    if state is None and backend != "claude":
        sess = devin_session_by_id(job_id)
    if state is None and sess is None:
        return None, "job not found"
    if state is not None:
        backend = "claude"
        if state.get("state") in ("done", "failed"):
            return None, "the job is finished"
        job = state
    else:
        backend = "devin"
        job = {"name": sess.get("title") or "", "cwd": sess.get("working_directory") or ""}
    meta = {}
    if sidecar_path:
        meta = load_sidecar(sidecar_path).get(job_id) or {}
        meta = meta if isinstance(meta, dict) else {}
    shown = display_name(job, meta) or ""
    if not category:
        category = job_category(job, meta) if shown else (meta.get("category") or "")
    if not name:
        name = _CAT_PREFIX_RE.sub("", shown, count=1) if shown else ""
    if not prompt:
        prompt = (job.get("intent") if backend == "claude" else "") or name or job_id
    if not cwd:
        cwd = job.get("cwd") or ""

    roster = read_roster()
    procs, children = read_process_table()
    if backend == "claude":
        pid = roster.get(job_id) or 0
    else:
        pid = devin_lock_pid(job_id) or 0
    alive = bool(pid) and pid in procs
    if backend == "devin":
        if not alive:
            return None, "the session is not running"
        mid_turn = False
    else:
        mid_turn = job_mid_turn(state) if alive else True

    froze = 0
    if alive and not job_paused(backend, pid, procs, children):
        froze = pause_tree(backend, pid, procs, children)
        after_procs, after_children = read_process_table()
        if not froze or not job_paused(backend, pid, after_procs, after_children):
            if froze:
                resume_tree(backend, pid, after_procs, after_children)
            return None, "could not pause the job"

    hold = {"pid": pid if alive else 0, "mid_turn": mid_turn, "at": _queue_stamp()}
    try:
        entry, error = hold_job_in_queue(
            jobs_dir, job_id, target_root, backend=backend, name=name,
            category=category, prompt=prompt, cwd=cwd, group_id=group_id,
            hold=hold, seen_tail=seen_tail,
        )
    except OSError as exc:
        entry, error = None, f"could not write queue.json: {exc}"
    if entry is None:
        if froze:
            procs, children = read_process_table()
            resume_tree(backend, pid, procs, children)
        return None, error
    return entry, ""


QUEUE_WAKE_PROMPT = (
    "This session was paused while it waited for its turn in a queue, and it "
    "had to be restarted. Carry on with the task from where you left off. If a "
    "command or a background task was running when you were paused, check what "
    "it produced and run it again if you need to."
)
QUEUE_STOP_TIMEOUT_SECS = 30
QUEUE_STOP_WAIT_SECS = 15
QUEUE_WAKE_TIMEOUT_SECS = 90
_BACKGROUNDED_RE = re.compile(r"backgrounded\s*·\s*(\S+)\s*·")


def _quiet_queue_log(jobs_dir, line):
    with contextlib.suppress(OSError):
        _queue_log(jobs_dir, line)


def stop_parked_job(job_id):
    """`claude stop` a parked job and wait for it to leave the daemon roster,
    so a wake cannot start a copy -> error text ("" once it is gone)."""
    with contextlib.suppress(subprocess.SubprocessError, OSError):
        subprocess.run(["claude", "stop", job_id], capture_output=True,
                       text=True, timeout=QUEUE_STOP_TIMEOUT_SECS)
    deadline = time.monotonic() + QUEUE_STOP_WAIT_SECS
    while job_id in read_roster():
        if time.monotonic() >= deadline:
            return "could not stop the parked job before waking it"
        time.sleep(0.5)
    return ""


# ── A parked job's model ────────────────────────────────────────────────────
#
# `model` / `effort` on a held entry of a Claude job ask for a different
# model from the job's turn on. A running session cannot change its model,
# and flags on `claude --bg --resume` do not change it either: Claude Code
# then starts a copy under a new job id ("keeps its own saved options").
# Those saved options are `respawnFlags` in the job's state.json, read each
# time the session is woken. So the change is made while the session is
# stopped: `claude stop`, rewrite the two flags, wake it with no flags.
# Measured on Claude Code 2.1.339: same job id, same transcript, and the
# next reply came from the new model.

def respawn_model_effort(flags):
    """(model, effort) named in a job's `respawnFlags`; '' for one that is
    not there (the session default applies)."""
    found = {"--model": "", "--effort": ""}
    flags = flags if isinstance(flags, list) else []
    i = 0
    while i < len(flags) - 1:
        if flags[i] in found and isinstance(flags[i + 1], str):
            found[flags[i]] = flags[i + 1]
            i += 2
        elif flags[i] == "--name":
            i += 2  # a name may itself read like a flag
        else:
            i += 1
    return found["--model"], found["--effort"]


def respawn_flags_with(flags, model="", effort=""):
    """`flags` with --model / --effort set -> a new list. An empty value
    leaves that flag as it is."""
    out = list(flags) if isinstance(flags, list) else []
    for flag, value in (("--model", model), ("--effort", effort)):
        if not value:
            continue
        i, at = 0, -1
        while i < len(out) - 1:
            if out[i] == flag:
                at = i
                i += 2
            elif out[i] == "--name":
                i += 2
            else:
                i += 1
        if at >= 0:
            out[at + 1] = value
        else:
            out += [flag, value]
    return out


def parked_model_change(entry, jobs_dir):
    """(model, effort) a held entry asks for that its job does not have yet;
    '' for each one that stays. ('', '') for a Devin session or a job with
    no state file."""
    if not entry_is_held(entry) or entry.get("backend") == "devin":
        return "", ""
    want_model, want_effort = entry.get("model") or "", entry.get("effort") or ""
    if not (want_model or want_effort):
        return "", ""
    state = _read_state_file(Path(jobs_dir) / entry["job_id"] / "state.json")
    if state is None:
        return "", ""
    model, effort = respawn_model_effort(state.get("respawnFlags"))
    return (want_model if want_model != model else "",
            want_effort if want_effort != effort else "")


def write_parked_model(jobs_dir, job_id, model, effort):
    """Save a new model / effort in a stopped job's `respawnFlags` -> error
    text. Only for a job that is off the daemon roster: a live one's daemon
    writes the file again from memory."""
    path = Path(jobs_dir) / job_id / "state.json"
    state = _read_state_file(path)
    if state is None:
        return "parked job not found"
    state["respawnFlags"] = respawn_flags_with(
        state.get("respawnFlags"), model, effort)
    tmp = path.with_name(f"state.json.model-{os.getpid()}")
    try:
        with open(tmp, "w") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as exc:
        with contextlib.suppress(OSError):
            tmp.unlink()
        return f"could not save the new model: {exc}"
    return ""


def wake_parked_job(entry, jobs_dir, prompt, why="process gone"):
    """Continue a parked job whose process is gone as the same session ->
    (job_id, error). Claude: `claude --bg --resume <session> <prompt>`; a
    different id in its output means Claude started a copy, and that id is
    returned so the steps behind follow it. With an empty prompt the session
    comes up idle (used for a job that was idle when parked). Devin:
    `devin --resume`, detached, no prompt. Never launches the entry's own
    prompt."""
    jid, qid = entry["job_id"], entry.get("id", "-")
    entry_cwd = entry.get("cwd") or ""
    if entry.get("backend") == "devin":
        cwd = entry_cwd if os.path.isdir(entry_cwd) else os.getcwd()
        try:
            proc = subprocess.run(
                devin_attach_cmd(devin_resume_argv(jid), cwd, jid, detached=True),
                shell=True, capture_output=True, text=True, timeout=30,
                env={**os.environ, "COLUMNS": "200", "LINES": "50"},
            )
        except (subprocess.SubprocessError, OSError) as exc:
            return "", str(exc)
        if proc.returncode != 0:
            return "", _first_line(proc.stderr or proc.stdout) or "devin resume failed"
        _quiet_queue_log(jobs_dir, f"{qid} woke {jid} ({why})")
        return jid, ""
    state = _read_state_file(Path(jobs_dir) / jid / "state.json")
    if state is None:
        return "", "parked job not found"
    session = state.get("resumeSessionId") or state.get("sessionId") or ""
    if not session:
        return "", "parked job has no session id"
    cwd = next((d for d in (state.get("cwd") or "", entry_cwd)
                if d and os.path.isdir(d)), os.getcwd())
    try:
        proc = subprocess.run(
            ["claude", "--bg", "--resume", session] + ([prompt] if prompt else []),
            cwd=cwd, capture_output=True, text=True,
            stdin=subprocess.DEVNULL, timeout=QUEUE_WAKE_TIMEOUT_SECS,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return "", str(exc)
    if proc.returncode != 0:
        return "", _first_line(proc.stderr or proc.stdout) or "claude resume failed"
    _quiet_queue_log(jobs_dir, f"{qid} woke {jid} ({why})")
    m = _BACKGROUNDED_RE.search(f"{proc.stdout or ''}\n{proc.stderr or ''}")
    new_id = m.group(1) if m else jid
    if new_id != jid:
        _quiet_queue_log(jobs_dir, f"{qid} wake of {jid} started a copy {new_id}")
    return new_id, ""


def _resume_with_model(entry, jobs_dir, model, effort, *, alive, mid_turn,
                       unfreeze):
    """Continue a parked Claude job on a new model / effort -> (job_id,
    error): stop its process when it has one (`unfreeze` lets a frozen one
    go first, so the stop reaches it), save the flags, wake the session.
    A job that was idle when parked is woken with no prompt, so it comes up
    idle; one with no process either is left stopped, and the saved model
    applies when it is next opened."""
    jid, qid = entry["job_id"], entry.get("id", "-")
    if alive:
        unfreeze()
        error = stop_parked_job(jid)
        if error:
            return "", error
    error = write_parked_model(jobs_dir, jid, model, effort)
    if error:
        return "", error
    what = " ".join(x for x in (model, effort) if x)
    _quiet_queue_log(jobs_dir, f"{qid} model of {jid} set to {what}")
    if not alive and not mid_turn:
        return jid, ""
    new_id, error = wake_parked_job(
        entry, jobs_dir, QUEUE_WAKE_PROMPT if mid_turn else "",
        why="model changed")
    if not error and new_id == jid and any(parked_model_change(entry, jobs_dir)):
        _quiet_queue_log(jobs_dir, f"{qid} model change of {jid} did not take")
    return new_id, error


def resume_held_job(entry, jobs_dir):
    """Continue a parked job's session -> (job_id, error). Never relaunches
    the entry's prompt. SIGCONT when the frozen process is still there; a
    wake of the same session when its process is gone or was replaced while
    it was in the middle of a turn; nothing when it was idle and nothing was
    lost. An entry that asks for another model (parked_model_change) always
    goes through a stop and a wake instead."""
    jid = entry["job_id"]
    hold = entry.get("hold") if isinstance(entry.get("hold"), dict) else {}
    held_pid = _as_int(hold.get("pid"))
    mid_turn = hold.get("mid_turn", True) is not False
    backend, pid = _held_job_pid(jid, read_roster())
    procs, children = read_process_table()
    alive = bool(pid) and pid in procs
    paused = alive and job_paused(backend, pid, procs, children)
    model, effort = parked_model_change(entry, jobs_dir)
    if model or effort:
        return _resume_with_model(
            entry, jobs_dir, model, effort, alive=alive, mid_turn=mid_turn,
            unfreeze=lambda: paused and resume_tree(backend, pid, procs, children),
        )
    if alive and held_pid in (0, pid):
        if paused and not resume_tree(backend, pid, procs, children):
            return "", "could not resume the parked job"
        return jid, ""
    if alive:
        # A different process: the session was restarted while it was parked.
        if paused:
            resume_tree(backend, pid, procs, children)
        if not mid_turn or backend == "devin":
            return jid, ""
        error = stop_parked_job(jid)
        if error:
            return "", error
        return wake_parked_job(entry, jobs_dir, QUEUE_WAKE_PROMPT,
                               why="session was restarted")
    # A Devin session with no process is always resumed (no prompt is sent);
    # an idle Claude job is left be and the queue moves on.
    if not mid_turn and entry.get("backend") != "devin":
        return jid, ""
    return wake_parked_job(entry, jobs_dir, QUEUE_WAKE_PROMPT, why="process gone")


def enforce_holds(jobs_dir, roster, procs, children):
    """Re-freeze held jobs that something resumed -> job ids re-frozen. The
    queue is re-read under the lock first, so a job just claimed for
    "launch now" (or taken out with x) is left alone."""
    refrozen = []
    for jid in held_job_ids(read_queue(jobs_dir)):
        backend, pid = _held_job_pid(jid, roster)
        if not pid or pid not in procs or job_paused(backend, pid, procs, children):
            continue
        with queue_lock(jobs_dir):
            if jid not in held_job_ids(read_queue(jobs_dir)):
                continue
            if pause_tree(backend, pid, procs, children):
                refrozen.append(jid)
    return refrozen


def regroup_queue(entries, group_of, known_jobs):
    """Point each entry's group_id at the group of the job it waits behind
    (`group_of`: job id -> group id). A root that is a known job in no group
    clears the group_id; an unknown root leaves the entry alone.
    -> (entries, number changed)."""
    by_id = {e["id"]: e for e in entries}
    out, changed = [], 0
    for e in entries:
        root = queue_root_job(e, by_id)
        if root is None or (root not in known_jobs and root not in group_of):
            out.append(e)
            continue
        gid = group_of.get(root, "")
        if (e.get("group_id") or "") == gid:
            out.append(e)
            continue
        out.append({**e, "group_id": gid})
        changed += 1
    return out, changed


def sync_queue_groups(jobs_dir, group_of, known_jobs):
    """regroup_queue against queue.json under the queue lock (re-read there so
    a concurrent queue-watch launch is never clobbered); returns the entries."""
    with queue_lock(jobs_dir):
        entries, changed = regroup_queue(read_queue(jobs_dir), group_of, known_jobs)
        if changed:
            write_queue(jobs_dir, entries)
    return entries


def write_queue(jobs_dir, entries):
    """Atomic replace of queue.json. Every queue is written as a straight
    line (straighten_queue, which changes `entries` in place)."""
    straighten_queue(entries)
    path = _queue_path(jobs_dir)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as f:
        json.dump(entries, f, indent=2)
    os.replace(tmp, path)


def _queue_stamp(now=None):
    """UTC time as 2026-11-30T05:43:41.123Z (queue entries' "created")."""
    now = now or datetime.now(timezone.utc)
    return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + (
        f"{now.microsecond // 1000:03d}Z"
    )


def new_queue_entry(after, backend, category, name, prompt, cwd, group_id="",
                    now=None, chain_path="", chain_category="", chain_steps=None,
                    chain_step_metadata=None):
    """A queue entry. With `chain_path` it is a chain step (see "Chains as
    queue steps"): `name` is the chain's title, `chain_category` and
    `chain_steps` (step names) what its file said when it was queued.
    `chain_step_metadata` is a list parallel to `chain_steps` with
    {model, effort} per step."""
    created = _queue_stamp(now)
    entry = {
        "id": uuid.uuid4().hex[:8],
        "after": [after] if isinstance(after, str) else list(after),
        "backend": backend,
        "category": category or "",
        "name": name,
        "prompt": prompt,
        "cwd": cwd,
        "group_id": group_id or "",
        "created": created,
    }
    if chain_path:
        entry["chain_path"] = chain_path
        entry["chain_category"] = chain_category or ""
        entry["chain_steps"] = [str(s) for s in chain_steps or []]
        if chain_step_metadata:
            entry["chain_step_metadata"] = [
                {"model": m.get("model") or "", "effort": m.get("effort") or ""}
                for m in chain_step_metadata
            ]
    return entry


def enqueue(jobs_dir, entry, seen_tail=""):
    """Append an entry and return it as stored. A parent that left the queue
    while the entry was being written (it launched, or was removed) is
    swapped for what it became. `seen_tail`, for an entry whose first parent
    is a job (A on a job: the end of that job's queue), is the last step the
    caller saw in that queue: the entry goes to the end of the queue that
    step is in now (queue_end_now), also when the watcher moved the queue
    on to another job while the prompt was being typed."""
    entry = {**entry, "after": entry_parents(entry)}
    with queue_lock(jobs_dir):
        _forget_gone(jobs_dir, entry["id"])
        gone = read_queue_gone(jobs_dir)
        entries = read_queue(jobs_dir)
        resolve_gone_parents(entries + [entry], gone)
        straighten_queue(entries)
        first = entry["after"][0]
        if seen_tail and not first.startswith(QUEUE_PREFIX):
            end = queue_end_now(entries, gone, first, seen_tail)
            entry["after"] = list(dict.fromkeys([end] + entry["after"][1:]))
        _place_in_line(entries, entry)
        entries.append(entry)
        write_queue(jobs_dir, entries)
    return entry


def remove_queue_entry(jobs_dir, qid):
    """Drop an entry. Steps queued behind it now wait on what it waited on,
    so taking one step out of a queue does not strand the rest."""
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        removed = next((e for e in entries if e["id"] == qid), None)
        if removed is None:
            return False
        kept = [e for e in entries if e["id"] != qid]
        _note_gone(jobs_dir, qid, to=list(removed["after"]))
        resolve_gone_parents(kept, read_queue_gone(jobs_dir))
        write_queue(jobs_dir, kept)
        return True


def release_queue_dependents(jobs_dir, qid, after):
    """A claimed entry left its queue for good without becoming a step of
    it (launched on its own, see launch_queued_paused): the steps queued
    behind it now wait on `after`, what it waited on."""
    with queue_lock(jobs_dir):
        _note_gone(jobs_dir, qid, to=list(after))
        entries = read_queue(jobs_dir)
        if resolve_gone_parents(entries, read_queue_gone(jobs_dir)):
            write_queue(jobs_dir, entries)


QUEUE_PAUSE_WAIT_SECS = 20


def pause_launched_job(job_id, backend, wait=QUEUE_PAUSE_WAIT_SECS,
                       sleep=time.sleep):
    """Pause a job that was launched a moment ago -> True once it is frozen.
    Its session may not have a process yet, so this waits up to `wait`
    seconds for one to pause."""
    deadline = time.monotonic() + wait
    while True:
        if backend == "devin":
            pid = devin_lock_pid(job_id) or 0
        else:
            pid = read_roster().get(job_id) or 0
        procs, children = read_process_table()
        if pid and pid in procs:
            if not job_paused(backend, pid, procs, children):
                pause_tree(backend, pid, procs, children)
                procs, children = read_process_table()
            if job_paused(backend, pid, procs, children):
                return True
        if time.monotonic() >= deadline:
            return False
        sleep(0.5)


def launch_queued_paused(jobs_dir, qid, sidecar_path, launch=None, pause=None):
    """Take a queued job out of its queue as a paused job ->
    (outcome, job_id, detail). A queued job has no session yet, so it is
    launched and paused at once; the steps queued behind it go on without
    it (they wait on what it waited on). Outcomes: `paused`; `running`
    (launched, but it could not be paused); `lost` (a Devin session that
    started but could not be identified); `error` (the launch failed: the
    entry is back in its place with the error); `refused` (a chain or a
    parked job, left alone); `gone` (already launched or removed)."""
    launch = launch or launch_queued
    pause = pause or pause_launched_job
    entry = next((e for e in read_queue(jobs_dir) if e["id"] == qid), None)
    if entry is None:
        return "gone", "", ""
    if entry_is_chain(entry) or entry_is_held(entry):
        return "refused", "", "not a queued job"
    claimed = claim_queue_entry(jobs_dir, qid)
    if claimed is None:
        return "gone", "", ""
    try:
        jid, err = launch(claimed, jobs_dir, sidecar_path)
    except Exception as exc:
        jid, err = "", f"launch error: {exc}"[:200]
    if err:
        enqueue(jobs_dir, {**claimed, "error": err})
        return "error", "", err
    release_queue_dependents(jobs_dir, qid, entry_parents(claimed))
    if not jid:
        return "lost", "", ""
    backend = "devin" if claimed.get("backend") == "devin" else "claude"
    return ("paused" if pause(jid, backend) else "running"), jid, ""


def set_queue_error(jobs_dir, qid, text):
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        changed = False
        for e in entries:
            if e["id"] == qid:
                e["error"] = text
                changed = True
        if changed:
            write_queue(jobs_dir, entries)


def claim_queue_entry(jobs_dir, qid):
    """Pop and return the entry, or None when someone else already took it.
    The id is noted as launching first, so steps queued behind it wait for
    settle_queue_dependents instead of finding no parent."""
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        claimed = next((e for e in entries if e["id"] == qid), None)
        if claimed is None:
            return None
        _note_gone(jobs_dir, qid, after=entry_parents(claimed))
        write_queue(jobs_dir, [e for e in entries if e["id"] != qid])
        return claimed


def rewrite_queue_after(jobs_dir, old, new):
    """Replace parent `old` with `new` inside every entry's after list."""
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        changed = False
        for e in entries:
            if old in e["after"]:
                e["after"] = list(dict.fromkeys(
                    new if a == old else a for a in e["after"]
                ))
                changed = True
        if changed:
            write_queue(jobs_dir, entries)


def queue_pending(entries):
    """The entries waiting for their turn: not failed, not paused, and not a
    chain that is already running."""
    return [e for e in entries
            if not e.get("error") and not e.get("paused")
            and not chain_entry_running(e)]


def queue_needs_watcher(entries):
    """True while the watcher has work: an entry to launch or resume, a
    paused parked job, which only the watcher keeps frozen (enforce_holds),
    or a running chain, whose end only the watcher notices."""
    return bool(queue_pending(entries)) or any(
        (entry_is_held(e) and e.get("paused") and not e.get("error"))
        or chain_entry_running(e)
        for e in entries
    )


QUEUE_EDITABLE_FIELDS = ("name", "prompt", "backend", "category", "paused", "after",
                         "model", "effort", "mode")


def update_queue_entry(jobs_dir, qid, **fields):
    """Set editable fields on one entry; re-pointing `after` clears its error.
    Returns the updated entry, or None when it is gone."""
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        entry = next((e for e in entries if e["id"] == qid), None)
        if entry is None:
            return None
        for key, value in fields.items():
            if key not in QUEUE_EDITABLE_FIELDS:
                continue
            if key == "after":
                value = [value] if isinstance(value, str) else list(value)
                entry.pop("error", None)
            if key in ("paused", "model", "effort", "mode") and not value:
                entry.pop(key, None)
                continue
            entry[key] = value
        write_queue(jobs_dir, entries)
        return entry


def set_queue_paused(jobs_dir, qids, paused):
    """Pause or resume entries; returns how many changed. On a parked job
    this is the entry's flag only: its process is not signalled."""
    qids = set(qids)
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        changed = 0
        for e in entries:
            if e["id"] in qids and bool(e.get("paused")) != bool(paused):
                if paused:
                    e["paused"] = True
                else:
                    e.pop("paused", None)
                changed += 1
        if changed:
            write_queue(jobs_dir, entries)
        return changed


def _chain_swap(entries, a, b):
    """Make two entries trade places in a queue: each takes the other's
    first parent, every entry listed behind one is now listed behind the
    other, and they swap file positions. The shape of the queue stays as it
    was, so in the listed order (queue_listed) only these two change places,
    whatever they are to each other. Parents after the first are not a
    place: they stay with their entry."""
    ref_a, ref_b = f"{QUEUE_PREFIX}{a['id']}", f"{QUEUE_PREFIX}{b['id']}"
    trade = {ref_a: ref_b, ref_b: ref_a}
    first_a, first_b = a["after"][0], b["after"][0]
    a["after"][0] = trade.get(first_b, first_b)
    b["after"][0] = trade.get(first_a, first_a)
    for e in entries:
        if e is not a and e is not b:
            e["after"][0] = trade.get(e["after"][0], e["after"][0])
    i, j = entries.index(a), entries.index(b)
    entries[i], entries[j] = entries[j], entries[i]


def queue_listed_with(entries, entry):
    """The whole queue `entry` is in, in listed order (queue_listed); empty
    when its parents loop. A queue whose top step waits behind a queued
    step that is gone is listed as that step and what waits behind it."""
    by_id = {e["id"]: e for e in entries}
    top, seen = entry, {entry["id"]}
    while True:
        ref = top["after"][0]
        parent = (
            by_id.get(ref[len(QUEUE_PREFIX):])
            if ref.startswith(QUEUE_PREFIX) else None
        )
        if parent is None:
            break
        if parent["id"] in seen:
            return []
        seen.add(parent["id"])
        top = parent
    if ref.startswith(QUEUE_PREFIX):
        return [top] + queue_listed(entries, f"{QUEUE_PREFIX}{top['id']}")
    return queue_listed(entries, ref)


def move_queue_entry(jobs_dir, qid, delta):
    """Move a queued entry one place up (delta<0) or down (delta>0) in its
    queue as listed, by trading places with the entry listed next to it.
    False when it is already first / last, or is not in the queue."""
    if not delta:
        return False
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        entry = next((e for e in entries if e["id"] == qid), None)
        if entry is None:
            return False
        listed = queue_listed_with(entries, entry)
        at = next((i for i, e in enumerate(listed) if e is entry), None)
        if at is None:
            return False
        to = at + (-1 if delta < 0 else 1)
        if not 0 <= to < len(listed):
            return False
        _chain_swap(entries, entry, listed[to])
        write_queue(jobs_dir, entries)
        return True


def _as_int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def claude_state_settled(state, count_queued=True):
    """Nothing left in flight (mirrors claude-chain's job_is_settled).
    `count_queued=False` leaves out `inFlight.queued`, for claude_turn_over."""
    if state.get("tempo") == "active":
        return False
    inflight = state.get("inFlight")
    inflight = inflight if isinstance(inflight, dict) else {}
    if count_queued and _as_int(inflight.get("queued")) > 0:
        return False
    if _as_int(inflight.get("tasks")) - _as_int(inflight.get("drainableMonitors")) > 0:
        return False
    if inflight.get("wake") is not None:
        return False
    fan = state.get("fan")
    if isinstance(fan, list) and any(
        isinstance(f, dict) and f.get("doneAt") is None for f in fan
    ):
        return False
    return True


def _unchanged_for_settle(marks, key, mark, now):
    """True once `mark` has held steady for QUEUE_SETTLE_SECS."""
    prev = marks.get(key)
    if prev is None or prev[0] != mark:
        marks[key] = (mark, now)
        return False
    return now - prev[1] >= QUEUE_SETTLE_SECS


def parent_status(after, jobs_dir, archive_dir, marks, now, roster=None,
                  procs=None, children=None):
    """"finished" | "running" | "failed" for the job a queued entry waits
    on. A parent that no longer exists counts as finished."""
    if after.startswith(QUEUE_PREFIX):
        return "running"
    state_file = Path(jobs_dir) / after / "state.json"
    if state_file.is_file():
        state = _read_state_file(state_file)
        if state is None:
            return "running"
        status = state.get("state") or "unknown"
        if status == "failed":
            return "failed"
        if status in TERMINAL_STATES or state.get("output"):
            return "finished"
        if status == "blocked":
            marks.pop(after, None)
            return "running"
        roster = read_roster() if roster is None else roster
        bg_quiet = ack = None
        if after in roster and not claude_state_settled(state):
            # Still in flight, unless all that is left is background shells
            # in which nothing has run for the limit (those never end), or
            # that a person marked as meant to keep running. Shells marked
            # "keep waiting" are waited for however quiet they are.
            if procs is None:
                procs, children = read_process_table()
            bg_quiet = bg_quiet_secs({"_dir": str(state_file.parent)}, state,
                                     roster[after], procs, children, now)
            if bg_quiet is not None:
                ack = bg_ack(state_file.parent, state, roster[after], procs,
                             children)
            if ack != BG_ACK_LEAVE and (ack == BG_ACK_WAIT
                                        or not bg_stuck(bg_quiet)):
                marks.pop(after, None)
                return "running"
        if after in roster:
            if procs is None:
                procs, children = read_process_table()
            if job_paused("claude", roster[after], procs, children):
                marks.pop(after, None)
                return "running"
        mark = (status, state.get("tempo"), state.get("updatedAt"))
        if _unchanged_for_settle(marks, after, mark, now):
            if bg_quiet is not None and marks.get(("stuck", after)) != mark:
                marks[("stuck", after)] = mark  # say it once per watcher
                shells = bg_shells_only(state)
                _quiet_queue_log(jobs_dir, (
                    f"- {after}: {_bg_left_text(shells)}; the queue goes on"
                    if ack == BG_ACK_LEAVE else
                    f"- {after} stuck: {_bg_stuck_text(shells, bg_quiet)}"
                    "; the queue goes on"))
            return "finished"
        return "running"
    if (Path(archive_dir) / after / "state.json").is_file():
        return "finished"
    try:
        sess = devin_session_by_id(after)
        if sess is None:
            return "finished"
        pending, ignored = devin_session_signals()
        job = devin_session_to_job(sess, pending=pending, ignored=ignored)
        if job["state"] == "stopped":
            return "finished"
        if job["state"] == "blocked":
            marks.pop(after, None)
            return "running"
        if procs is None:
            procs, children = read_process_table()
        act = job_activity(job, {}, procs, children, now=now)
    except (sqlite3.Error, OSError):
        return "running"
    if act["level"] in (ACTIVITY_ACTIVE, ACTIVITY_PAUSED):
        marks.pop(after, None)
        return "running"
    if _unchanged_for_settle(marks, after, ("idle", act["last_output"]), now):
        return "finished"
    return "running"


def find_new_job(jobs_dir, before, full_name, attempts=10):
    """
    Poll the jobs dir (up to ~2s) for the job that appeared after a
    launch. Prefers a new id whose name matches; falls back to the
    single new id if only one appeared. Returns "" when none shows up.
    """
    for _ in range(attempts):
        jobs = read_jobs(Path(jobs_dir))
        new = [j for j in jobs if j["_id"] not in before]
        named = [j for j in new if j.get("name") == full_name]
        if named:
            named.sort(key=lambda j: j.get("createdAt", ""))
            return named[-1]["_id"]
        if len(new) == 1:
            return new[0]["_id"]
        time.sleep(0.2)
    return ""


def add_job_to_group(jobs_dir, gid, job_id):
    """Append job_id to group gid; returns the group, or None when it is gone."""
    with meta_lock(Path(jobs_dir)):
        groups = read_groups(Path(jobs_dir))
        group = next((g for g in groups if g["id"] == gid), None)
        if group is None:
            return None
        if job_id not in group["jobs"]:
            group["jobs"] = group["jobs"] + [job_id]
            write_groups(Path(jobs_dir), groups)
        return group


def _first_line(text, limit=120):
    lines = (text or "").strip().splitlines()
    return lines[0][:limit] if lines else ""


def _launch_queued_devin(entry, cwd, env_override=None):
    before = {s["id"] for s in list_devin_sessions(cwd)}
    launch_env = {**os.environ, "COLUMNS": "200", "LINES": "50"}
    if env_override:
        launch_env.update(env_override)
    try:
        proc = subprocess.run(
            devin_launch_cmd(entry["prompt"], cwd, detached=True),
            shell=True, capture_output=True, text=True, timeout=30,
            env=launch_env,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return "", str(exc)
    if proc.returncode != 0:
        return "", _first_line(proc.stderr or proc.stdout) or "devin launch failed"
    deadline = time.monotonic() + 60
    while True:
        new = [s for s in list_devin_sessions(cwd) if s["id"] not in before]
        if new:
            return max(new, key=lambda s: str(s.get("last_activity_at", "")))["id"], ""
        if time.monotonic() >= deadline:
            return "", ""
        time.sleep(1)


def _claude_config_file():
    """Claude Code's own config file (the one that holds the trusted
    folders): $SB_AGENTS_CLAUDE_CONFIG, else .claude.json in
    $CLAUDE_CONFIG_DIR when Claude Code is told to keep its files there,
    else ~/.claude.json."""
    override = os.environ.get("SB_AGENTS_CLAUDE_CONFIG")
    if override:
        return Path(override)
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(config_dir) if config_dir else Path.home()) / ".claude.json"


CLAUDE_CONFIG_FILE = _claude_config_file()


def dir_trusted(cwd, config_path=None):
    """True when Claude Code already trusts `cwd` (or a parent of it).
    `claude --bg` exits at once in an untrusted directory, so the job
    vanishes. Unreadable config counts as trusted: don't block on guesses."""
    path = Path(config_path or CLAUDE_CONFIG_FILE)
    try:
        projects = json.loads(path.read_text()).get("projects") or {}
    except FileNotFoundError:
        projects = {}
    except (OSError, ValueError, AttributeError):
        return True
    cur = Path(os.path.realpath(cwd or os.getcwd()))
    for d in [cur, *cur.parents]:
        if (projects.get(str(d)) or {}).get("hasTrustDialogAccepted"):
            return True
    return False


def write_trust(cwd, config_path=None):
    """Set the trust flag for `cwd` in Claude Code's config.
    Returns "" on success, else why not."""
    path = Path(config_path or CLAUDE_CONFIG_FILE)
    cwd_str = str(Path(os.path.realpath(cwd or os.getcwd())))
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            data = {}
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        return "could not read config"
    projects = data.setdefault("projects", {})
    if not isinstance(projects, dict):
        projects = {}
        data["projects"] = projects
    entry = projects.setdefault(cwd_str, {})
    if not isinstance(entry, dict):
        entry = {}
        projects[cwd_str] = entry
    entry["hasTrustDialogAccepted"] = True
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n")
        tmp.rename(path)
    except OSError as exc:
        return str(exc)
    return ""


# Claude Code started with this asks its own "Is this a project you trust?"
# question in an untrusted folder. On "Yes" it saves the answer and goes on
# to the prompt it was given, `/exit`, so it closes by itself; on "No" it
# exits at once.
TRUST_PROMPT_ARGV = ("claude", "/exit")
# How long Claude Code may stay open after it saved the answer before it is
# closed from here (a version that does not take `/exit` as a first prompt).
TRUST_CLOSE_SECS = 5.0
TRUST_POLL_SECS = 0.25
TRUST_NOT_TRUSTED = "folder not trusted"


def ask_trust(cwd=None, argv=None, config_path=None):
    """Open Claude Code in `cwd` on this terminal so the user can answer its
    trust prompt there, and wait for it to close. Returns "" when the folder
    is trusted afterwards, else why not. Nothing is opened when the folder
    is trusted already. The caller owns the terminal: a curses program
    releases it first."""
    cwd = os.path.realpath(cwd or os.getcwd())
    if dir_trusted(cwd, config_path):
        return ""
    # Keys typed before the prompt is up must not answer it: its first
    # choice is "No, exit", and Enter takes it.
    with contextlib.suppress(Exception):
        if sys.stdin.isatty():
            import termios
            termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
    try:
        proc = subprocess.Popen(list(argv or TRUST_PROMPT_ARGV), cwd=cwd)
    except OSError as exc:
        return _first_line(str(exc)) or "could not run claude"
    trusted_at = None
    while True:
        try:
            proc.wait(timeout=TRUST_POLL_SECS)
            break
        except subprocess.TimeoutExpired:
            pass
        except KeyboardInterrupt:
            continue  # Ctrl-C went to Claude Code too: wait for it to end
        if trusted_at is None:
            if dir_trusted(cwd, config_path):
                trusted_at = time.monotonic()
        elif time.monotonic() - trusted_at >= TRUST_CLOSE_SECS:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            break
    return "" if dir_trusted(cwd, config_path) else TRUST_NOT_TRUSTED


# ── Chains as queue steps ───────────────────────────────────────────────────
#
# A chain entry is a queue entry with "chain_path" (backend "chain", an empty
# prompt, and what the file said when it was queued: "chain_category" and
# "chain_steps"). It is never claimed and launched as one job. When its turn
# comes its runner is started with chain-watch.py, which leaves a run record
# and the runner's exit code beside the runner's own state file, and the
# entry stays where it is in the queue, with "chain_started", until that run
# ends ("chain_since" keeps the first start when a failed run is resumed).
# Steps queued behind it wait on the entry, so on the whole chain.
#   finished  the entry leaves the queue and the steps behind it go on
#   failed    the entry gets an "error" and stays; the steps behind it wait
#             until it is started again (it resumes) or taken out
# "chain_pid" marks an entry the first version started (its runner has no run
# record): that one is followed by its process until it ends.

CHAIN_DONE_STATUSES = ("done", "done (prev)", "skipped")
# A run record older than the entry's start by more than the slack belongs to
# an earlier run; with no record at all, the start gets the grace to write one.
CHAIN_RUN_SLACK_SECS = 5
CHAIN_START_GRACE_SECS = 60
CHAIN_RUNNER_GONE_ERROR = (
    "the chain's runner stopped without finishing "
    "(killed, or the machine restarted)"
)
CHAIN_NOT_A_JOB_ERROR = "a chain step is started in place (start_chain_entry)"

_CHAINS_MODULE = None


def _chains_module():
    """scripts/sb-agents-chains.py: chain files, run records, runner state."""
    global _CHAINS_MODULE
    if _CHAINS_MODULE is None:
        spec = importlib.util.spec_from_file_location(
            "sb_agents_chains", SCRIPT_DIR / "sb-agents-chains.py"
        )
        _CHAINS_MODULE = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_CHAINS_MODULE)
    return _CHAINS_MODULE


def entry_is_chain(entry):
    return bool(entry.get("chain_path"))


def chain_entry_started(entry):
    """A chain entry whose runner was started at some point (it may have
    failed since: see chain_entry_running)."""
    return entry_is_chain(entry) and bool(
        entry.get("chain_started") or entry.get("chain_pid")
    )


def chain_entry_running(entry):
    """A chain entry whose run is under way: started and not marked failed."""
    return chain_entry_started(entry) and not entry.get("error")


def chain_entry_since(entry):
    """When the entry's chain first started, as epoch seconds (a run that is
    resumed keeps it): step jobs created from then on are this entry's. 0
    for an entry that never started or does not say."""
    return entry.get("chain_since") or entry.get("chain_started") or 0


def chain_entry_root(entry):
    """The project the entry's chain runs in: the folder it was queued from."""
    cwd = entry.get("cwd") or ""
    return cwd if os.path.isdir(cwd) else os.getcwd()


def chain_entry_paths(entry):
    """The runner's state file and chain-watch's run record for the entry."""
    return _chains_module().chain_run_paths(
        chain_entry_root(entry), entry["chain_path"]
    )


def _pid_is_zombie(pid):
    """True when `pid` has ended and only waits for its parent to collect it
    (such a process still answers a signal)."""
    try:
        out = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return False
    return out.strip().startswith("Z")


def chain_runner_gone(pid):
    """True once process `pid` has ended. One this process started itself is
    collected here: left alone it would stay a zombie and look alive."""
    try:
        done, _status = os.waitpid(pid, os.WNOHANG)
        return done == pid
    except ChildProcessError:
        pass                    # not this process's child
    except OSError:
        return True
    return not _pid_alive(pid) or _pid_is_zombie(pid)


def chain_first_open_step(state_file):
    """The first step the runner's state file does not list as completed, as
    {step, status, name}; None when every step is (the runner deletes the
    file then) or there is no file."""
    for step in _chains_module().read_state_steps(state_file):
        if step["status"] not in CHAIN_DONE_STATUSES:
            return step
    return None


def _chain_failure_text(open_step, exit_code):
    if open_step:
        name = f": {open_step['name']}" if open_step.get("name") else ""
        return f"chain stopped at step {open_step['step']}{name} ({open_step['status']})"
    return f"the chain's runner exited with code {exit_code}"


def chain_entry_phase(entry, now=None):
    """("running" | "finished" | "failed", detail) for a started chain entry.
    Read from files only: chain-watch's run record (the runner's pid and the
    exit code its wrapper wrote) and the runner's state file. Finished means
    the runner exited 0 with every step completed."""
    now = time.time() if now is None else now
    paths = chain_entry_paths(entry)
    started = entry.get("chain_started") or 0
    if not started:
        # First version: no run record, the entry names the runner's pid.
        pid = entry.get("chain_pid")
        if pid and not chain_runner_gone(pid):
            return "running", ""
        open_step = chain_first_open_step(paths["state_file"])
        if open_step is None:
            return "finished", ""
        return "failed", _chain_failure_text(open_step, None)
    record = _chains_module().read_run_record(paths)
    if record is None or (record["started_at"] or 0) < started - CHAIN_RUN_SLACK_SECS:
        if now - started < CHAIN_START_GRACE_SECS:
            return "running", ""
        return "failed", "no run record for the chain: it did not start"
    if record["alive"]:
        return "running", ""
    if record["exit_code"] is None:
        return "failed", CHAIN_RUNNER_GONE_ERROR
    open_step = chain_first_open_step(paths["state_file"])
    if record["exit_code"] == 0 and open_step is None:
        return "finished", ""
    return "failed", _chain_failure_text(open_step, record["exit_code"])


def chain_last_step_job(jobs_dir, entry):
    """Id of the Claude job that ran the highest step of the entry's run, ''
    when none is found. The steps queued behind a finished chain hang off it."""
    chains = _chains_module()
    floor = chain_entry_since(entry) - CHAIN_RUN_SLACK_SECS
    best = None
    for job in read_jobs(Path(jobs_dir)):
        parsed = chains.parse_chain_job_name(job.get("name", ""))
        if not parsed or parsed[0] != entry.get("name"):
            continue
        created = chains.job_timestamp(job)
        if floor > 0 and created < floor:
            continue
        key = (parsed[1], created)
        if best is None or key > best[0]:
            best = (key, job["_id"])
    return best[1] if best else ""


def finish_chain_entry(jobs_dir, entry):
    """Take a finished chain entry out of the queue and point the steps
    behind it at the job of its last step (a job that is done, so they go
    on), or at the entry's own id when that job is unknown (no such job
    counts as finished too). Returns what they point at now."""
    qid = entry["id"]
    anchor = chain_last_step_job(jobs_dir, entry) or qid
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        write_queue(jobs_dir, [e for e in entries if e["id"] != qid])
        _note_gone(jobs_dir, qid, to=[anchor], after=entry_parents(entry))
    rewrite_queue_after(jobs_dir, f"{QUEUE_PREFIX}{qid}", anchor)
    return anchor


def settle_chain_entries(jobs_dir, entries, now=None, phase=None):
    """Follow up every running chain entry in `entries`: a finished one
    leaves the queue, a failed one is marked (in the file and in `entries`).
    -> [(qid, outcome, detail)] with outcome chain_finished / chain_failed."""
    phase = phase or chain_entry_phase
    events = []
    for entry in entries:
        if not chain_entry_running(entry):
            continue
        qid = entry["id"]
        try:
            verdict, detail = phase(entry, now)
        except Exception as exc:  # a bad read must not end the run's watch
            events.append((qid, "chain_check_error", str(exc)[:200]))
            continue
        if verdict == "failed":
            set_queue_error(jobs_dir, qid, detail)
            entry["error"] = detail
            events.append((qid, "chain_failed", detail))
        elif verdict == "finished":
            anchor = finish_chain_entry(jobs_dir, entry)
            events.append((qid, "chain_finished", anchor))
    return events


def claim_chain_start(jobs_dir, qid, now=None):
    """Mark chain entry `qid` as starting, under the queue lock, and return
    it as it was before; None when it is gone, not a chain, or running. The
    mark keeps a second watcher pass or dashboard from starting it too."""
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        entry = next((e for e in entries if e["id"] == qid), None)
        if entry is None or not entry_is_chain(entry) or chain_entry_running(entry):
            return None
        before = dict(entry)
        entry["chain_started"] = int(time.time() if now is None else now)
        entry.pop("error", None)
        entry.pop("chain_pid", None)
        write_queue(jobs_dir, entries)
        return before


def _chain_watch_start(entry, resume=False):
    """Start the entry's chain with chain-watch.py -> (started_at, error).
    The runner runs detached, in the entry's project, and belongs to no job:
    a CLAUDE_JOB_DIR in this process's environment is not passed on."""
    chain_path = entry.get("chain_path") or ""
    if not os.path.isfile(chain_path):
        return 0, f"chain file not found: {chain_path}"
    root = chain_entry_root(entry)
    argv = [sys.executable, str(SCRIPT_DIR / "chain-watch.py"), "start", chain_path]
    if resume:
        argv.append("--resume")
    env = {
        k: v for k, v in os.environ.items()
        if k not in ("CLAUDE_JOB_DIR", "SB_CHAIN_WATCH_ROOT")
    }
    env["CHAIN_ROOT"] = root
    try:
        proc = subprocess.run(
            argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return 0, f"chain launch failed: {exc}"[:200]
    if proc.returncode != 0:
        return 0, _first_line(proc.stderr or proc.stdout) or "chain launch failed"
    record = _chains_module().read_run_record(chain_entry_paths(entry))
    started = (record or {}).get("started_at") or time.time()
    return int(started), ""


def start_chain_entry(jobs_dir, qid, start=None):
    """Start the chain of queue entry `qid` where it stands in the queue ->
    ("chain_started", "") | ("error", text) | ("gone", ""). An entry whose
    earlier run failed is resumed: the steps that completed are skipped."""
    start = start or _chain_watch_start
    before = claim_chain_start(jobs_dir, qid)
    if before is None:
        return "gone", ""
    ran_before = chain_entry_started(before)
    try:
        started, err = start(before, resume=ran_before)
    except Exception as exc:
        started, err = 0, f"launch error: {exc}"[:200]
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        entry = next((e for e in entries if e["id"] == qid), None)
        if entry is not None:
            if err:
                entry["error"] = err
                # Back to what it was: a run that failed earlier still
                # resumes at the next try, one that never ran starts fresh.
                for key in ("chain_started", "chain_pid"):
                    if before.get(key):
                        entry[key] = before[key]
                    else:
                        entry.pop(key, None)
            else:
                entry["chain_started"] = started
                entry.setdefault("chain_since", started)
            write_queue(jobs_dir, entries)
    return ("error", err) if err else ("chain_started", "")


# Modes a new Claude job can start in: the choices of `claude
# --permission-mode`. The dashboard's M key picks one for the jobs it
# launches (dash pref `job_mode`); a queued entry keeps the one that was set
# when it was queued, as `mode`. '' means no flag: Claude Code's own setting.
PERMISSION_MODES = (
    "plan", "acceptEdits", "auto", "manual", "dontAsk", "bypassPermissions",
)


def permission_mode_args(mode):
    """`--permission-mode <mode>` for a `claude --bg` launch; [] for '' or
    for a value Claude Code has no mode for."""
    return ["--permission-mode", mode] if mode in PERMISSION_MODES else []


def launch_queued(entry, jobs_dir, sidecar_path):
    """Start a queued entry -> (job_id, error). Devin may return ("", "") when
    the session started but could not be identified. A held entry resumes
    its frozen job instead of launching anything. A chain entry is not a
    job: it is refused here and started with start_chain_entry."""
    if entry_is_chain(entry):
        return "", CHAIN_NOT_A_JOB_ERROR
    if entry_is_held(entry):
        return resume_held_job(entry, jobs_dir)
    cat = entry.get("category") or ""
    cwd = entry.get("cwd") or ""
    cwd = cwd if os.path.isdir(cwd) else os.getcwd()
    if entry.get("backend") == "devin":
        model = entry.get("model") or ""
        env_override = {}
        if model:
            env_override["DEVIN_MODEL"] = model
        jid, err = _launch_queued_devin(entry, cwd, env_override=env_override)
    else:
        full_name = f"[{cat}] {entry['name']}" if cat else entry["name"]
        before = {j["_id"] for j in read_jobs(Path(jobs_dir))}
        cmd = ["claude", "--bg", "--name", full_name]
        model = entry.get("model") or ""
        effort = entry.get("effort") or ""
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["--effort", effort]
        cmd += permission_mode_args(entry.get("mode") or "")
        cmd.append(entry["prompt"])
        try:
            proc = subprocess.run(
                cmd,
                cwd=cwd, capture_output=True, text=True, timeout=90,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            return "", str(exc)
        if proc.returncode != 0:
            err = _first_line(proc.stderr or proc.stdout) or "claude launch failed"
            return "", err
        jid = find_new_job(jobs_dir, before, full_name)
        err = "" if jid else "launched but the new job id was not found"
    if jid:
        with meta_lock(jobs_dir):
            sidecar = load_sidecar(sidecar_path)
            meta = sidecar.setdefault(jid, {})
            now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            meta["opened_at"] = now
            if cat:
                meta["category"] = cat
            save_sidecar(sidecar_path, sidecar)
        if entry.get("group_id"):
            add_job_to_group(jobs_dir, entry["group_id"], jid)
    return jid, err


def entry_verdict(entry, by_id, status_fn, gone=None, now=None):
    """("finished" | "running" | "error", detail) over all of an entry's
    parents; `status_fn(parent_id)` gives the verdict for a real job. `gone`
    (read_queue_gone) says what became of a queued parent that is no longer
    in the queue: one still launching is waited on."""
    now = time.time() if now is None else now
    queued_parents, job_parents, launching = [], [], False
    for parent in entry_parents(entry):
        if not parent.startswith(QUEUE_PREFIX):
            job_parents.append(parent)
            continue
        qid = parent[len(QUEUE_PREFIX):]
        if qid in by_id:
            queued_parents.append(by_id[qid])
            continue
        rec = (gone or {}).get(qid) or {}
        if rec.get("lost"):
            return "error", QUEUE_LOST_ERROR
        if (rec and rec["to"] is None
                and now - rec["at"] < QUEUE_LAUNCH_GRACE_SECS):
            launching = True
            continue
        if not rec:
            continue
        return "error", "parent job not found"
    # A failed chain can be started again (it resumes), so what is queued
    # behind it waits; a job that failed to launch never becomes a parent.
    if any(p.get("error") and not entry_is_chain(p) for p in queued_parents):
        return "error", "parent queued job failed to launch"
    verdicts = {pid: status_fn(pid) for pid in job_parents}
    for pid in list(verdicts):
        if verdicts[pid] == "missing":
            verdicts[pid] = "finished"
    for pid, verdict in verdicts.items():
        if verdict == "failed":
            return "error", f"parent {pid[:8]} failed"
    if (launching or queued_parents
            or any(v != "finished" for v in verdicts.values())):
        return "running", ""
    return "finished", ""


def settle_queue_dependents(jobs_dir, qid, jid):
    """Entries chained behind a launched one now wait on the real job; when
    the launch could not be identified they get an error instead. Either way
    the outcome is noted, for entries that name `qid` later."""
    behind = f"{QUEUE_PREFIX}{qid}"
    with queue_lock(jobs_dir):
        _note_gone(jobs_dir, qid, to=[jid] if jid else None, lost=not jid)
    if jid:
        rewrite_queue_after(jobs_dir, behind, jid)
        return
    for dep in read_queue(jobs_dir):
        if behind in dep["after"]:
            set_queue_error(jobs_dir, dep["id"], QUEUE_LOST_ERROR)


def queue_snapshot(jobs_dir):
    """(entries, gone, ids re-pointed): the queue and the gone records read
    under one lock, with stale parents re-pointed and saved first."""
    with queue_lock(jobs_dir):
        entries = read_queue(jobs_dir)
        gone = read_queue_gone(jobs_dir)
        moved = resolve_gone_parents(entries, gone)
        if moved:
            write_queue(jobs_dir, entries)
    return entries, gone, moved


def queue_tick(jobs_dir, sidecar_path, archive_dir, marks, now=None,
               launch=None, status=None, start_chain=None):
    """One watcher pass -> [(qid, outcome, detail)] events for the log."""
    launch = launch or launch_queued
    status = status or parent_status
    start_chain = start_chain or start_chain_entry
    now = time.time() if now is None else now
    entries, gone, moved = queue_snapshot(jobs_dir)
    by_id = {e["id"]: e for e in entries}
    events = [(qid, "reparented", ",".join(by_id[qid]["after"])) for qid in moved]
    # Running chains first: one that ended leaves the queue (or is marked
    # failed), and the steps behind it are re-pointed, so read again.
    chain_events = settle_chain_entries(jobs_dir, entries, now)
    if chain_events:
        events += chain_events
        entries, gone, _ = queue_snapshot(jobs_dir)
        by_id = {e["id"]: e for e in entries}
    pending = queue_pending(entries)
    held = held_job_ids(entries)
    if not pending and not held:
        return events
    roster = read_roster()
    procs, children = read_process_table()
    for jid in enforce_holds(jobs_dir, roster, procs, children):
        events.append((held[jid]["id"], "re-held", jid))
    if not pending:
        return events
    for entry in pending:
        qid = entry["id"]
        verdict, detail = entry_verdict(
            entry, by_id,
            lambda pid: status(pid, jobs_dir, archive_dir, marks, now,
                               roster=roster, procs=procs, children=children),
            gone=gone, now=now,
        )
        if verdict == "error":
            set_queue_error(jobs_dir, qid, detail)
            events.append((qid, "error", detail))
            continue
        if verdict != "finished":
            continue
        if entry_is_chain(entry):
            # Started in place: the entry stays until its run ends.
            outcome, detail = start_chain(jobs_dir, qid)
            if outcome != "gone":
                events.append((qid, outcome, detail))
            continue
        claimed = claim_queue_entry(jobs_dir, qid)
        if claimed is None:
            continue
        try:
            jid, err = launch(claimed, jobs_dir, sidecar_path)
        except Exception as exc:
            jid, err = "", f"launch error: {exc}"[:200]
        if err:
            enqueue(jobs_dir, {**claimed, "error": err})
            events.append((qid, "error", err))
            continue
        settle_queue_dependents(jobs_dir, qid, jid)
        outcome = "resumed" if entry_is_held(claimed) else "launched"
        events.append((qid, outcome, jid or "session not identified"))
    return events


def _queue_pidfile(jobs_dir):
    return Path(jobs_dir) / "queue-watch.pid"


def _queue_watcher_alive(jobs_dir, ignore_pid=0):
    """True when the pid file names a live watcher other than `ignore_pid`
    (a watcher that restarted itself with execv keeps its pid)."""
    try:
        pid = int(_queue_pidfile(jobs_dir).read_text().strip())
    except (OSError, ValueError):
        return False
    return pid > 0 and pid != ignore_pid and _pid_alive(pid)


def ensure_queue_watcher(jobs_dir, sidecar_path, archive_dir,
                         spawn=subprocess.Popen):
    """Start the detached watcher when it has work (queue_needs_watcher) and
    none is running."""
    if not queue_needs_watcher(read_queue(jobs_dir)) or _queue_watcher_alive(jobs_dir):
        return False
    argv = [
        sys.executable, str(HELPER_PATH),
        "--jobs-dir", str(jobs_dir), "--sidecar", str(sidecar_path),
        "--archive-dir", str(archive_dir), "queue-watch",
    ]
    try:
        with open(Path(jobs_dir) / "queue-watch.log", "ab") as log:
            spawn(
                argv, stdin=subprocess.DEVNULL, stdout=log,
                stderr=subprocess.STDOUT, start_new_session=True,
                cwd=str(WORKSPACE),
            )
    except OSError:
        return False
    return True


def _queue_log(jobs_dir, line):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(Path(jobs_dir) / "queue-watch.log", "a") as f:
        f.write(f"{stamp} {line}\n")


_compiled_mtimes = {}


def watcher_should_restart(started_mtime_ns, path=None, run=None):
    """True when the watcher should exec itself into new helper code: the
    reload switch is on (SB_AGENTS_QUEUE_WATCH_RELOAD is not 0), the file
    changed since the watcher started, it compiles, and it matches HEAD (a
    file a job is still editing is never loaded). Any doubt means False."""
    if os.environ.get("SB_AGENTS_QUEUE_WATCH_RELOAD", "").strip() == "0":
        return False
    if bundle_info() is not None:
        # An unpacked bundle never changes in place and is not a git repo.
        return False
    path = Path(path or HELPER_PATH)
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return False
    if mtime == started_mtime_ns:
        return False
    key = (str(path), mtime)
    if key not in _compiled_mtimes:
        try:
            compile(path.read_bytes(), str(path), "exec")
            _compiled_mtimes[key] = True
        except (OSError, SyntaxError, ValueError):
            _compiled_mtimes[key] = False
    if not _compiled_mtimes[key]:
        return False
    run = run or subprocess.run
    try:
        proc = run(
            ["git", "-C", str(WORKSPACE), "diff", "--quiet", "HEAD", "--", str(path)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=10,
        )
    except (subprocess.SubprocessError, OSError):
        return False
    return proc.returncode == 0


def _helper_mtime_ns():
    try:
        return HELPER_PATH.stat().st_mtime_ns
    except OSError:
        return None


def cmd_queue_watch(args):
    jobs_dir, sidecar_path, archive_dir, _ = resolve_paths(args)
    if _queue_watcher_alive(jobs_dir, ignore_pid=os.getpid()):
        return
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    pidfile = _queue_pidfile(jobs_dir)
    pidfile.write_text(str(os.getpid()))
    marks = {}
    started = _helper_mtime_ns()
    try:
        while True:
            # Only here, between passes: never between a claim and its settle.
            if started is not None and watcher_should_restart(started):
                _queue_log(jobs_dir, "- restart new helper code")
                try:
                    # Same pid; the pid file stays (finally does not run).
                    os.execv(sys.executable,
                             [sys.executable, str(HELPER_PATH), *sys.argv[1:]])
                except OSError as exc:
                    _queue_log(jobs_dir, f"- restart-error {exc}")
                    started = _helper_mtime_ns()
            try:
                for qid, outcome, detail in queue_tick(
                    jobs_dir, sidecar_path, archive_dir, marks
                ):
                    _queue_log(jobs_dir, f"{qid} {outcome} {detail}")
            except Exception as exc:  # keep watching through a bad tick
                _queue_log(jobs_dir, f"- tick-error {exc}")
            if not queue_needs_watcher(read_queue(jobs_dir)):
                return
            time.sleep(args.poll)
    finally:
        with contextlib.suppress(OSError):
            pidfile.unlink()


def _park_from_cli(args, jobs_dir, sidecar_path):
    if not (args.park and args.after):
        print("queue: --park and --after are needed together "
              "(queue --park <job id> --after <job id>)", file=sys.stderr)
        sys.exit(1)
    job_id = _resolve_job_id(args.park, jobs_dir) or args.park
    after = _resolve_job_id(args.after, jobs_dir) or args.after
    entry, error = park_job(jobs_dir, job_id, after, sidecar_path=sidecar_path)
    if entry is None:
        print(f"Not parked: {error}", file=sys.stderr)
        sys.exit(1)
    print(f"Parked {job_id} behind {after} (step {entry['id']})")


def cmd_queue(args):
    jobs_dir, sidecar_path, _, _ = resolve_paths(args)
    if getattr(args, "park", "") or getattr(args, "after", ""):
        _park_from_cli(args, jobs_dir, sidecar_path)
        return
    if args.rm:
        if remove_queue_entry(jobs_dir, args.rm):
            print(f"Removed queued job {args.rm}")
            return
        print(f"No queued job {args.rm}", file=sys.stderr)
        sys.exit(1)
    for qid, paused, verb in ((args.pause, True, "Paused"),
                              (args.resume, False, "Resumed")):
        if qid:
            if set_queue_paused(jobs_dir, [qid], paused) or any(
                e["id"] == qid for e in read_queue(jobs_dir)
            ):
                print(f"{verb} queued job {qid}")
                return
            print(f"No queued job {qid}", file=sys.stderr)
            sys.exit(1)
    entries = read_queue(jobs_dir)
    if args.json_output:
        print(json.dumps(entries, indent=2))
        return
    if not entries:
        print("No queued jobs.")
        return
    for e in entries:
        label = f"[{e['category']}] {e.get('name', '')}" if e.get("category") else e.get("name", "")
        tail = f"  {c(RED, '(' + e['error'] + ')')}" if e.get("error") else ""
        state = queue_entry_state(e)
        after = ",".join(a[:8] for a in e["after"])
        job = f"  job {e['job_id'][:8]}" if entry_is_held(e) else ""
        print(f"{e['id']}  {state:6s}  {e.get('backend', 'claude'):6s}  {after:8s}  "
              f"{label}{tail}{job}")


def _doctor_queue(jobs_dir, archive_dir, known_ids, issues):
    entries = read_queue(jobs_dir)
    if not entries:
        return []
    queued_ids = {e["id"] for e in entries}
    left = read_queue_gone(jobs_dir)
    gone = []

    def launching(qid):
        rec = left.get(qid)
        return bool(
            rec and rec["to"] is None and not rec["lost"]
            and time.time() - rec["at"] < QUEUE_LAUNCH_GRACE_SECS
        )

    def parent_alive(after):
        if after.startswith(QUEUE_PREFIX):
            qid = after[len(QUEUE_PREFIX):]
            return qid in queued_ids or launching(qid)
        return (
            after in known_ids
            or (Path(archive_dir) / after / "state.json").is_file()
            or devin_session_by_id(after) is not None
        )

    def held_job_alive(jid):
        return (
            jid in known_ids
            or (Path(archive_dir) / jid / "state.json").is_file()
            or devin_session_by_id(jid) is not None
        )

    for e in entries:
        lost = next((a for a in e["after"] if not parent_alive(a)), None)
        if entry_is_held(e) and not held_job_alive(e["job_id"]):
            gone.append(e["id"])
            issues.append(f"queue {e['id']}: parked job {e['job_id'][:8]} not found")
        elif lost is not None:
            gone.append(e["id"])
            issues.append(f"queue {e['id']}: parent {lost[:8]} not found")
        elif e.get("error"):
            issues.append(f"queue {e['id']}: {e['error']}")
    if not gone:
        return []

    def fix():
        for qid in gone:
            remove_queue_entry(jobs_dir, qid)

    return [(f"Remove {len(gone)} queued job(s) whose parent is gone", fix)]


def cmd_doctor(args):
    jobs_dir, sidecar_path, archive_dir, _ = resolve_paths(args)
    issues = []

    # 1. Check jobs directory exists
    if not jobs_dir.exists():
        issues.append(f"Jobs directory does not exist: {jobs_dir}")
        _doctor_report(issues)
        sys.exit(1)

    sidecar = load_sidecar(sidecar_path)
    jobs = read_jobs(jobs_dir)
    print(f"Scanned {len(jobs)} live job(s).\n")
    live_devin, archived_devin = devin_jobs_split(sidecar)
    devin_known = {j["_id"] for j in live_devin + archived_devin}

    # 2. Validate state.json schema for each job
    required_fields = ["state", "name", "createdAt", "sessionId"]
    expected_fields = [
        "state", "name", "nameSource", "template", "createdAt",
        "updatedAt", "tokens", "cwd", "sessionId", "daemonShort",
    ]

    for job in jobs:
        if is_devin(job):
            continue
        jid = job["_id"]
        missing = [f for f in required_fields if f not in job]
        if missing:
            issues.append(
                f"{jid[:8]}: missing required fields: {', '.join(missing)}"
            )

    # 3. Check for unexpected states
    known_states = {"done", "failed", "blocked", "working", "stopped", "open"}
    for job in jobs:
        state = job.get("state", "")
        if state and state not in known_states:
            issues.append(f"{job['_id'][:8]}: unknown state '{state}'")

    # 4. Validate pins.json
    pins = read_pins(jobs_dir)
    job_id_set = {j["_id"] for j in jobs} | devin_known
    orphaned_pins = [p for p in pins if p not in job_id_set]
    if orphaned_pins:
        issues.append(
            f"pins.json has {len(orphaned_pins)} orphaned entries: "
            + ", ".join(p[:8] for p in orphaned_pins[:5])
        )

    # 5. Validate sidecar
    if sidecar:
        archived_ids = set()
        if archive_dir.exists():
            archived_ids = {
                e.name
                for e in archive_dir.iterdir()
                if e.is_dir()
            }
        all_known = job_id_set | archived_ids
        orphaned_meta = [
            k for k, m in sidecar.items()
            if k not in all_known and m.get("backend") != "devin"
        ]
        if orphaned_meta:
            issues.append(
                f"Sidecar has {len(orphaned_meta)} entries for "
                f"unknown job IDs"
            )

    # 6. Stale Devin sidecar records. `devin list` is cwd-scoped, so only
    # records made in this cwd can be judged; it is also skipped when the
    # list is empty (indistinguishable from the CLI being unavailable).
    if devin_known:
        here = os.getcwd()
        stale = [
            k for k, m in sidecar.items()
            if m.get("backend") == "devin"
            and m.get("cwd") == here
            and k not in devin_known
        ]
        if stale:
            issues.append(
                f"Sidecar has {len(stale)} stale Devin record(s) not in "
                f"`devin list`: " + ", ".join(k[:8] for k in stale[:5])
            )

    # 7. Check categories file
    if not CATEGORIES_FILE.exists():
        issues.append(
            f"Category registry missing: {CATEGORIES_FILE}"
        )

    recs = []
    recs += _doctor_dead_pr_links(sidecar, sidecar_path, issues)
    recs += _doctor_stale_pr_cache(
        job_id_set | (archived_ids_for_doctor(archive_dir)),
        devin_known, sidecar, issues,
    )
    recs += _doctor_abbrev_drift(issues)
    recs += _doctor_jira(sidecar, sidecar_path, jobs_dir, issues)
    recs += _doctor_queue(
        jobs_dir, archive_dir,
        job_id_set | archived_ids_for_doctor(archive_dir), issues,
    )

    _doctor_report(issues)
    _doctor_recommend(recs, args)
    if issues:
        sys.exit(1)


GITHUB_PR_URL_RE = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)$")
DEAD_PR_STATES = ("CLOSED", "MERGED", "NOT_FOUND")
GH_GRAPHQL_BATCH = 50


def archived_ids_for_doctor(archive_dir):
    if not archive_dir.exists():
        return set()
    return {e.name for e in archive_dir.iterdir() if e.is_dir()}


def _pr_state_query(urls):
    """One GraphQL query aliasing p0..pN to each PR's state."""
    parts = []
    for i, url in enumerate(urls):
        m = GITHUB_PR_URL_RE.match(url)
        if not m:
            continue
        owner, repo, number = m.groups()
        parts.append(
            f"p{i}: repository(owner: {json.dumps(owner)}, "
            f"name: {json.dumps(repo)}) "
            f"{{ pullRequest(number: {int(number)}) {{ state }} }}"
        )
    return "query { " + " ".join(parts) + " }"


def _run_gh(argv):
    return subprocess.run(
        argv, capture_output=True, text=True, timeout=60,
    )


def fetch_pr_states(urls, run=None):
    """
    {url: "OPEN"|"CLOSED"|"MERGED"|"NOT_FOUND"} via batched `gh api graphql`;
    None when gh is missing or a batch fails outright.
    """
    run = run or _run_gh
    valid = [u for u in dict.fromkeys(urls) if GITHUB_PR_URL_RE.match(u)]
    states = {}
    for start in range(0, len(valid), GH_GRAPHQL_BATCH):
        batch = valid[start:start + GH_GRAPHQL_BATCH]
        try:
            proc = run([
                "gh", "api", "graphql", "-f", f"query={_pr_state_query(batch)}",
            ])
            data = json.loads(proc.stdout or "")["data"]
        except (OSError, subprocess.SubprocessError, ValueError,
                KeyError, TypeError):
            return None
        if not isinstance(data, dict):
            return None
        for i, url in enumerate(batch):
            repo = data.get(f"p{i}")
            pr = repo.get("pullRequest") if isinstance(repo, dict) else None
            states[url] = (
                pr.get("state") if isinstance(pr, dict) and pr.get("state")
                else "NOT_FOUND"
            )
    return states


def _doctor_dead_pr_links(sidecar, sidecar_path, issues):
    urls = [
        u for meta in sidecar.values() if isinstance(meta, dict)
        for key in ("prLinks", "prUnlinks") for u in meta.get(key) or []
        if isinstance(u, str)
    ]
    if not urls:
        return []
    states = fetch_pr_states(urls)
    if states is None:
        issues_note = "PR link check skipped: gh unavailable"
        print(f"  {c(DIM, issues_note)}")
        return []
    dead = {u for u, st in states.items() if st in DEAD_PR_STATES}
    if not dead:
        return []
    issues.append(
        f"Sidecar has {len(dead)} manual PR link(s) to closed/merged/missing PRs"
    )

    def fix():
        for jid in list(sidecar):
            meta = sidecar[jid]
            touched = False
            for key in ("prLinks", "prUnlinks"):
                if key in meta:
                    touched = True
                    kept = [u for u in meta[key] if u not in dead]
                    if kept:
                        meta[key] = kept
                    else:
                        del meta[key]
            if touched and not meta:
                del sidecar[jid]
        save_sidecar(sidecar_path, sidecar)

    return [(f"Remove {len(dead)} dead manual link(s)", fix)]


def _doctor_stale_pr_cache(known_ids, devin_known, sidecar, issues):
    data = load_pr_links_data()
    here = os.getcwd()

    def stale(jid):
        if jid in known_ids:
            return False
        entry = data["scan"].get(jid)
        devin_like = (
            (entry or {}).get("path", "").startswith("db:")
            or sidecar.get(jid, {}).get("backend") == "devin"
        )
        if not devin_like:
            return True
        # devin list is cwd-scoped: only judge sessions from this cwd
        return bool(devin_known) and sidecar.get(jid, {}).get("cwd", here) == here

    ids = sorted(j for j in set(data["scan"]) | set(data["links"]) if stale(j))
    if not ids:
        return []
    issues.append(
        f"PR link cache has {len(ids)} entr{'y' if len(ids) == 1 else 'ies'} "
        "for unknown job IDs"
    )
    n = len(ids)
    return [(
        f"Prune {n} stale cache entr{'y' if n == 1 else 'ies'}",
        lambda: prune_pr_links_cache(ids),
    )]


def abbrev_drift(data):
    """{repo: (previous label, current label)} for repos whose label changed."""
    return {
        repo: (old, data["abbrevs"][repo])
        for repo, old in data["abbrevs_prev"].items()
        if repo in data["abbrevs"] and data["abbrevs"][repo] != old
    }


def _doctor_abbrev_drift(issues):
    data = load_pr_links_data()
    drift = abbrev_drift(data)
    if not drift:
        return []
    issues.append(
        "Repo abbreviations changed: "
        + ", ".join(f"{r}: {o} → {n}" for r, (o, n) in sorted(drift.items()))
    )

    def fix():
        overrides = load_repo_abbrev_overrides()
        overrides.update({r: o for r, (o, _n) in drift.items()})
        save_repo_abbrev_overrides(overrides)
        fresh = load_pr_links_data()
        save_pr_links_cache(
            fresh["scan"], fresh["links"], fresh["abbrevs"],
            abbrevs_prev={},
        )

    n = len(drift)
    return [(f"Pin {n} changed abbreviation(s) to their previous label", fix)]


def _doctor_jira(sidecar, sidecar_path, jobs_dir, issues):
    jira = _jira_module()
    cache = jira.load_jira_cache()
    pins = jira.load_jira_pins(jobs_dir)
    link_keys = {
        str(k).upper() for meta in sidecar.values() if isinstance(meta, dict)
        for key in JIRA_LINK_KEYS for k in meta.get(key) or []
    }
    watched = set(pins["watched"])
    if not cache.get("synced_at") and not link_keys and not watched:
        return []
    now = time.time()
    prefs = {}
    if DASH_PREFS_FILE.exists():
        try:
            with open(DASH_PREFS_FILE) as f:
                prefs = json.load(f)
        except (json.JSONDecodeError, TypeError):
            pass
    recs = []
    ghost_keys = jira.stale_ghost_keys(cache, jira.jira_ghost_ttl_mins(prefs), now)
    hidden_keys = jira.stale_hidden_keys(cache, now)
    if ghost_keys:
        issues.append(f"Jira cache has {len(ghost_keys)} ghost(s) past the TTL")
    if hidden_keys:
        n = len(hidden_keys)
        issues.append(
            f"Jira cache has {n} hidden entr{'y' if n == 1 else 'ies'} older than 30 days"
        )
    if ghost_keys or hidden_keys:
        parts = []
        if ghost_keys:
            parts.append(f"{len(ghost_keys)} stale Jira ghost(s)")
        if hidden_keys:
            n = len(hidden_keys)
            parts.append(f"{n} hidden entr{'y' if n == 1 else 'ies'}")

        def prune():
            jira.prune_cache_keys(
                cache, ghost_keys, hidden_keys, watched=pins["watched"],
                protected=pins["pinned"] + pins["current"],
            )
            jira.save_jira_cache(cache)

        recs.append(("Prune " + " / ".join(parts), prune))

    unknown = sorted((link_keys | watched) - set(cache["issues"]))
    if not unknown:
        return recs
    client = _make_jira_client(jira)
    if client is None:
        print(f"  {c(DIM, 'Jira link check skipped: no credentials')}")
        return recs
    dead = set()
    for key in unknown:
        try:
            status, _data = client.issue(key, "summary")
        except jira.JiraError as exc:
            print(f"  {c(DIM, f'Jira link check skipped: {exc.msg}')}")
            return recs
        if status == 404:
            dead.add(key)
        elif status != 200:
            print(f"  {c(DIM, f'Jira link check skipped: HTTP {status}')}")
            return recs
    dead_links = dead & link_keys
    if dead_links:
        n = len(dead_links)
        issues.append(f"Sidecar has {n} Jira link(s) to missing tickets")

        def fix_links():
            for jid in list(sidecar):
                meta = sidecar[jid]
                if not isinstance(meta, dict):
                    continue
                touched = False
                for key in JIRA_LINK_KEYS:
                    if key in meta:
                        touched = True
                        kept = [k for k in meta[key] if str(k).upper() not in dead_links]
                        if kept:
                            meta[key] = kept
                        else:
                            del meta[key]
                if touched and not meta:
                    del sidecar[jid]
            save_sidecar(sidecar_path, sidecar)

        recs.append((f"Remove {n} dead Jira link(s)", fix_links))
    dead_watched = dead & watched
    if dead_watched:
        n = len(dead_watched)
        issues.append(f"jira-pins.json watches {n} missing ticket(s)")

        def fix_watched():
            pins["watched"] = [k for k in pins["watched"] if k not in dead_watched]
            jira.save_jira_pins(jobs_dir, pins)

        recs.append((f"Unwatch {n} missing ticket(s)", fix_watched))
    return recs


def pick_recommendations(items, read_key, write):
    """
    Checklist over `items` (labels). Digits toggle, a = all, n = none,
    Enter applies, q/Esc/Ctrl-C/EOF quits. Returns the chosen indices
    (empty when quitting).
    """
    chosen = set()
    drawn = [False]

    def draw():
        if drawn[0]:
            write(f"\x1b[{len(items) + 1}A")
        for i, label in enumerate(items):
            mark = "x" if i in chosen else " "
            write(f"\x1b[2K  [{mark}] {i + 1}. {label}\n")
        write("\x1b[2K  digits=toggle  a=all  n=none  Enter=apply  q=quit\n")
        drawn[0] = True

    draw()
    while True:
        key = read_key()
        if key in ("\r", "\n"):
            return sorted(chosen)
        if key in ("q", "\x1b", "\x03", ""):
            return []
        if key == "a":
            chosen = set(range(len(items)))
        elif key == "n":
            chosen = set()
        elif key.isdigit() and 1 <= int(key) <= len(items):
            chosen ^= {int(key) - 1}
        else:
            continue
        draw()


def _read_key_cbreak():
    """One keypress from stdin; arrow-key escape sequences read as "other"."""
    import select
    fd = sys.stdin.fileno()
    first = os.read(fd, 1).decode("utf-8", "ignore")
    if first == "\x1b" and select.select([fd], [], [], 0.05)[0]:
        os.read(fd, 8)
        return "other"
    return first


def _interactive_pick(labels):
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        return pick_recommendations(
            labels, _read_key_cbreak,
            lambda text: (sys.stdout.write(text), sys.stdout.flush()),
        )
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _doctor_recommend(recs, args):
    if not recs:
        return
    labels = [label for label, _fn in recs]
    print(f"\n  {c(BOLD, 'Recommended fixes:')}")
    if getattr(args, "fix", False):
        chosen = range(len(recs))
    elif getattr(args, "no_fix", False) or not sys.stdin.isatty():
        for i, label in enumerate(labels, 1):
            print(f"  [ ] {i}. {label}")
        print(c(DIM, "\n  Re-run with --fix to apply, or in a terminal to pick."))
        return
    else:
        chosen = _interactive_pick(labels)
    for i in chosen:
        recs[i][1]()
        print(f"  {c(GREEN, '✓')} applied {labels[i]}")


def _doctor_report(issues):
    if not issues:
        print(f"  {c(GREEN, '✓')} All checks passed.")
    else:
        print(f"  {c(RED, f'{len(issues)} issue(s) found:')}\n")
        for issue in issues:
            print(f"  {c(YELLOW, '⚠')}  {issue}")


# ── Helpers ─────────────────────────────────────────────────────────────────

def _resolve_job_id(partial, search_dir, extra_ids=()):
    """Resolve a partial job ID to a full ID by prefix match.

    extra_ids (e.g. Devin session ids) are matched alongside directory entries.
    """
    candidates = []
    if search_dir.exists():
        candidates = [
            e.name
            for e in search_dir.iterdir()
            if e.is_dir() and e.name.startswith(partial)
        ]
    candidates += [
        i for i in extra_ids
        if i.startswith(partial) and i not in candidates
    ]
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        print(
            f"Ambiguous ID '{partial}' — matches: "
            + ", ".join(c[:8] for c in candidates),
            file=sys.stderr,
        )
        return None
    # Try exact match
    if (search_dir / partial).is_dir():
        return partial
    return None


def _parse_duration(spec):
    """Parse duration like '30d' or '2w' into days."""
    m = re.match(r"^(\d+)([dwm])$", spec)
    if not m:
        print(
            f"Error: invalid duration '{spec}' (use e.g. 30d, 4w, 2m)",
            file=sys.stderr,
        )
        sys.exit(1)
    val = int(m.group(1))
    unit = m.group(2)
    if unit == "d":
        return val
    if unit == "w":
        return val * 7
    if unit == "m":
        return val * 30
    return val


# ── CLI parser ──────────────────────────────────────────────────────────────

def cmd_pr_for(args):
    url = pr_for_job(args.job_id)
    if url:
        print(url)


def _jira_link_target(args):
    jobs_dir, sidecar_path, _, _ = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)
    jid = _resolve_job_id(args.job_id, jobs_dir, extra_ids=list(sidecar))
    if jid is None:
        print(f"Unknown job: {args.job_id}", file=sys.stderr)
        sys.exit(1)
    return jobs_dir, sidecar_path, sidecar, jid


def _jira_link_key(args):
    key = args.key.strip().upper()
    if not JIRA_KEY_RE.fullmatch(key):
        print(f"Not a Jira key: {key}", file=sys.stderr)
        sys.exit(1)
    return key


def cmd_link(args):
    _, sidecar_path, sidecar, jid = _jira_link_target(args)
    key = _jira_link_key(args)
    meta = sidecar.setdefault(jid, {})
    links = list(meta.get("jiraLinks") or [])
    if key not in links:
        links.append(key)
    meta["jiraLinks"] = links
    unlinks = [k for k in meta.get("jiraUnlinks") or [] if k != key]
    if unlinks:
        meta["jiraUnlinks"] = unlinks
    else:
        meta.pop("jiraUnlinks", None)
    save_sidecar(sidecar_path, sidecar)
    print(f"Linked {jid[:8]} → {key}")


def cmd_unlink(args):
    _, sidecar_path, sidecar, jid = _jira_link_target(args)
    key = _jira_link_key(args)
    meta = sidecar.setdefault(jid, {})
    links = [k for k in meta.get("jiraLinks") or [] if k != key]
    if links:
        meta["jiraLinks"] = links
    else:
        meta.pop("jiraLinks", None)
    unlinks = list(meta.get("jiraUnlinks") or [])
    if key not in unlinks:
        unlinks.append(key)
    meta["jiraUnlinks"] = unlinks
    save_sidecar(sidecar_path, sidecar)
    print(f"Unlinked {jid[:8]} ✗ {key}")


def cmd_jira_for(args):
    jobs_dir, _, sidecar, jid = _jira_link_target(args)
    job = next((j for j in read_jobs(jobs_dir) if j["_id"] == jid), None)
    if job is None:
        links = (sidecar.get(jid) or {}).get("jiraLinks") or []
        if links:
            print(links[0])
        return
    jira = _jira_module()
    rank = {"manual": 0, "name": 1, "branch": 2}
    found = [
        (rank.get(source, 3), key)
        for key, entry in jira.jira_links_map([job], sidecar, (), {}).items()
        for job_id, source in entry["jobs"] if job_id == jid
    ]
    if found:
        print(min(found)[1])


# ── Launched-by links (a chain step job → the job that started the chain) ──
# The chain runner writes them (scripts/claude-chain record_launcher); the
# dashboard nests a chain under the job they name. See
# docs/todos/todo-agents-nested-chains.md.

LAUNCHED_BY_KEY = "launchedBy"
_LAUNCH_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def valid_launch_id(value):
    """True for a Claude job id or a Devin session id (no paths, no spaces)."""
    return isinstance(value, str) and bool(_LAUNCH_ID_RE.fullmatch(value))


def _check_launch_ids(ids):
    for jid in ids:
        if not valid_launch_id(jid):
            raise ValueError(f"Not a job id: {jid!r}")


def set_launched_by(jobs_dir, sidecar_path, parent_id, job_ids):
    """Record `parent_id` as the launching job of every id in `job_ids`.
    Keeps every other sidecar key; idempotent. Raises ValueError for a bad id
    or a job linked to itself, before anything is written."""
    job_ids = list(job_ids)
    _check_launch_ids([parent_id] + job_ids)
    for jid in job_ids:
        if jid == parent_id:
            raise ValueError(f"A job cannot be launched by itself: {jid}")
    sidecar_path = Path(sidecar_path)
    with meta_lock(jobs_dir):
        sidecar = load_sidecar(sidecar_path)
        for jid in job_ids:
            meta = sidecar.get(jid)
            if not isinstance(meta, dict):
                meta = sidecar[jid] = {}
            meta[LAUNCHED_BY_KEY] = parent_id
        save_sidecar(sidecar_path, sidecar)


def clear_launched_by(jobs_dir, sidecar_path, job_ids):
    """Remove the launching-job link from every id in `job_ids`. An entry left
    empty is deleted. Returns how many links were removed."""
    job_ids = list(job_ids)
    _check_launch_ids(job_ids)
    sidecar_path = Path(sidecar_path)
    cleared = 0
    with meta_lock(jobs_dir):
        sidecar = load_sidecar(sidecar_path)
        for jid in job_ids:
            meta = sidecar.get(jid)
            if not isinstance(meta, dict) or LAUNCHED_BY_KEY not in meta:
                continue
            del meta[LAUNCHED_BY_KEY]
            cleared += 1
            if not meta:
                del sidecar[jid]
        if cleared:
            save_sidecar(sidecar_path, sidecar)
    return cleared


def launched_by_map(sidecar):
    """{job id: launching job id} for every sidecar entry with a valid link."""
    out = {}
    for jid, meta in (sidecar or {}).items():
        if isinstance(meta, dict):
            parent = meta.get(LAUNCHED_BY_KEY)
            if valid_launch_id(parent):
                out[jid] = parent
    return out


def sync_launched_by(mem, disk):
    """Make the in-memory sidecar's links match the file's: the dashboard
    writes its sidecar whole, and must neither drop a link the runner wrote
    nor bring back one cleared with the CLI. The file is the only source of
    links, so a job the file no longer holds loses its link too (`clear`
    deletes an entry that held nothing else); an entry left empty that way
    is removed."""
    disk = disk or {}
    for jid, disk_meta in disk.items():
        parent = disk_meta.get(LAUNCHED_BY_KEY) if isinstance(disk_meta, dict) else None
        meta = mem.get(jid)
        if parent is not None:
            if not isinstance(meta, dict):
                meta = mem[jid] = {}
            meta[LAUNCHED_BY_KEY] = parent
        elif isinstance(meta, dict) and LAUNCHED_BY_KEY in meta:
            del meta[LAUNCHED_BY_KEY]
    for jid in [j for j in mem if j not in disk]:
        meta = mem[jid]
        if isinstance(meta, dict) and LAUNCHED_BY_KEY in meta:
            del meta[LAUNCHED_BY_KEY]
            if not meta:
                del mem[jid]
    return mem


def cmd_launched_by(args):
    jobs_dir, sidecar_path, _, _ = resolve_paths(args)
    try:
        if args.action == "set":
            if not args.ids:
                print("launched-by set needs a parent id and at least one job id",
                      file=sys.stderr)
                sys.exit(1)
            set_launched_by(jobs_dir, sidecar_path, args.parent, args.ids)
            print(f"Linked {len(args.ids)} job(s) to {args.parent}")
        elif args.action == "clear":
            if not args.parent:
                print("launched-by clear needs at least one job id", file=sys.stderr)
                sys.exit(1)
            ids = [args.parent] + list(args.ids)
            n = clear_launched_by(jobs_dir, sidecar_path, ids)
            print(f"Cleared {n} link(s)")
        else:
            ids = ([args.parent] if args.parent else []) + list(args.ids)
            _check_launch_ids(ids)
            links = launched_by_map(load_sidecar(sidecar_path))
            for jid in sorted(links):
                if not ids or jid in ids:
                    print(f"{jid}\t{links[jid]}")
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


def pause_resume_ids(ids, action, jobs_dir=None):
    """SIGSTOP / SIGCONT the sessions behind `ids`. Returns True when all
    succeeded. With `jobs_dir`, a job parked in a queue is never resumed."""
    roster = read_roster()
    procs, children = read_process_table()
    act = pause_tree if action == "pause" else resume_tree
    done = "paused" if action == "pause" else "resumed"
    held = held_job_ids(read_queue(jobs_dir)) if jobs_dir and action == "resume" else {}
    ok = True
    for jid in ids:
        if jid in held:
            qid = held[jid]["id"]
            print(f"{jid}: parked in a queue (step {qid}) — "
                  f"sb agents-cli queue --rm {qid} takes it out first")
            ok = False
            continue
        if jid in roster:
            backend, pid = "claude", roster[jid]
        else:
            pid = devin_lock_pid(jid)
            backend = "devin"
        if not pid:
            print(f"{jid}: not running")
            ok = False
            continue
        count = act(backend, pid, procs, children)
        if count:
            print(f"{done} {jid} ({count} processes)")
        else:
            print(f"{jid}: nothing to {action}")
            ok = False
    return ok


def cmd_pause_resume(args):
    if not pause_resume_ids(args.job_id, args.command, resolve_paths(args)[0]):
        sys.exit(1)


def where_info(cwd=None):
    """What this run resolved: code root, mode, env and categories files,
    project and its temp folder, config dir. Keys are stable (sbagents --where)."""
    info = bundle_info()
    project = cwd or os.getcwd()
    src = bundle_source_root()
    setup = _setup_module().state(project, Path.home())
    folder_env = None
    if not os.environ.get("SB_AGENTS_ENV_FILE", "").strip():
        folder_env = _setup_module().project_env(project, Path.home())
    return {
        "code_root": WORKSPACE_STR,
        "mode": "checkout" if info is None else "bundle",
        "bundle_version": (info or {}).get("version") or None,
        "source_root": str(src) if src is not None else None,
        "env_file": str(workspace_env_path()),
        "categories_file": str(CATEGORIES_FILE),
        "project": project,
        "project_tmp_dir": str(project_tmp_dir(project)),
        "config_dir": str(config_dir()),
        "setup": setup_summary(setup),
        "project_env_file": str(folder_env) if folder_env is not None else None,
    }


# ── Setup in any folder (sb-agents-setup.py) ────────────────────────────────


def setup_summary(state):
    """`<status> <type> <root>` for `where`; the type is `-` when there is none
    (a checkout, or a folder not set up)."""
    return f"{state['status']} {state.get('type') or '-'} {state['root']}"


def _split_list(raw):
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


def setup_base_env():
    """The base file a setup reuses: $SB_SETUP_BASE_ENV when set (`none` means
    no base file, returned as None), else workspace_env_path()."""
    raw = os.environ.get("SB_SETUP_BASE_ENV", "").strip()
    if raw == "none":
        return None
    return Path(raw).expanduser() if raw else workspace_env_path()


def setup_sarban_info():
    """The record's `sarban` part: which Sarban wrote it."""
    info = bundle_info() or {}
    return {
        "version": info.get("version") or "checkout",
        "release": info.get("release") or None,
        "code_root": WORKSPACE_STR,
    }


def setup_record_fields(args, old):
    """The record fields the `setup record` options give, laid over `old`'s
    settings and kit parts. An option not given keeps the old value."""
    fields = {"sarban": setup_sarban_info()}
    base = setup_base_env()
    settings = dict(old.get("settings") or {})
    settings["base"] = str(base) if base is not None else None
    for key in ("reused", "declined", "own"):
        raw = getattr(args, key)
        if raw is not None:
            settings[key] = _split_list(raw)
        settings.setdefault(key, [])
    fields["settings"] = settings
    if args.base_branch is not None:
        fields["base_branch"] = args.base_branch
    if args.groups is not None:
        kit = dict(old.get("kit") or {})
        kit["groups"] = _split_list(args.groups)
        kit.setdefault("files", {})
        fields["kit"] = kit
    if args.git_exclude is not None:
        fields["git_exclude"] = args.git_exclude == "1"
    if args.repos is not None:
        fields["repos"] = _split_list(args.repos)
    return fields


def _setup_root_arg(setup, args, home):
    """--root as a Path, after the checks every write needs; exits on error."""
    if not args.root:
        print(f"Error: setup {args.action} needs --root", file=sys.stderr)
        sys.exit(2)
    root = Path(args.root).expanduser()
    if not root.is_dir():
        print(f"Error: no such folder: {root}", file=sys.stderr)
        sys.exit(1)
    refused = setup.root_refused(root, home)
    if refused:
        print(f"Error: {root} cannot be set up: {refused}", file=sys.stderr)
        sys.exit(1)
    return root


def _setup_set_values(pairs):
    values = {}
    for pair in pairs or []:
        key, sep, value = pair.partition("=")
        if not sep or not key.strip():
            print(f"Error: --set needs KEY=VALUE, got {pair!r}", file=sys.stderr)
            sys.exit(2)
        values[key.strip()] = value
    return values


def cmd_setup_kit(setup, args, home):
    """setup kit-groups | kit-install | kit-status | exclude (Part 3 of the
    plan): the kit files setup copies into a root, and its git exclude block."""
    action = args.action
    try:
        if action == "kit-groups":
            if args.type not in setup.TYPES:
                print("Error: setup kit-groups needs --type single|polyrepo",
                      file=sys.stderr)
                sys.exit(2)
            groups = setup.kit_groups(WORKSPACE, args.type)
            if args.json_output:
                print(json.dumps(groups, indent=2))
                return
            for g in groups:
                mark = "required" if g["required"] else ("yes" if g["default"] else "no")
                print(f"{g['id']}\t{mark}\t{g['title']}")
        elif action == "kit-install":
            if args.type not in setup.TYPES:
                print("Error: setup kit-install needs --type single|polyrepo",
                      file=sys.stderr)
                sys.exit(2)
            root = _setup_root_arg(setup, args, home)
            results = setup.kit_install(WORKSPACE, root, args.type,
                                        _split_list(args.groups or ""),
                                        _setup_set_values(args.set_values))
            if args.json_output:
                print(json.dumps([{"dest": d, "state": st} for d, st in results], indent=2))
                return
            for dest, state in results:
                print(f"{state}\t{dest}")
        elif action == "kit-status":
            root = _setup_root_arg(setup, args, home)
            if setup.read_record(root) is None:
                print(f"Error: {root} is not set up", file=sys.stderr)
                sys.exit(1)
            rows = setup.kit_status(WORKSPACE, root)
            if args.json_output:
                print(json.dumps(rows, indent=2))
                return
            for row in rows:
                print(f"{row['state']}\t{row['dest']}")
        elif action == "exclude":
            root = _setup_root_arg(setup, args, home)
            path = setup.git_exclude(root, setup.kit_exclude_paths(WORKSPACE, root))
            if path is None:
                print(f"Error: {root} is not in a git repository", file=sys.stderr)
                sys.exit(1)
            print(path)
    except (setup.KitError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


def cmd_setup(args):
    """setup state | signs | rerun-text | base-env | record | kit-groups |
    kit-install | kit-status | exclude: the data layer of Sarban setup in any
    folder (docs/todos/todo-sarban-project-setup.md)."""
    setup = _setup_module()
    if args.action in ("kit-groups", "kit-install", "kit-status", "exclude"):
        cmd_setup_kit(setup, args, Path.home())
        return
    folder = str(Path(args.dir).expanduser()) if getattr(args, "dir", None) else os.getcwd()
    home = Path.home()
    action = args.action
    if action == "state":
        state = setup.state(folder, home)
        if args.json_output:
            print(json.dumps(state, indent=2))
        else:
            print(setup_summary(state))
    elif action == "signs":
        signs = setup.codebase_signs(folder)
        if args.json_output:
            print(json.dumps(signs))
        else:
            for sign in signs:
                print(sign)
    elif action == "rerun-text":
        for line in setup.rerun_lines(setup.state(folder, home), home):
            print(line)
    elif action == "base-env":
        base = setup_base_env()
        print(base if base is not None else "none")
    elif action == "record":
        if not args.root or args.type not in setup.TYPES:
            print("Error: setup record needs --root and --type single|polyrepo",
                  file=sys.stderr)
            sys.exit(2)
        root = Path(args.root).expanduser()
        if not root.is_dir():
            print(f"Error: no such folder: {root}", file=sys.stderr)
            sys.exit(1)
        refused = setup.root_refused(root, home)
        if refused:
            print(f"Error: {root} cannot be set up: {refused}", file=sys.stderr)
            sys.exit(1)
        old = setup.read_record(root) or {}
        if old.get("type") not in (None, args.type):
            print(f"Error: this folder was set up as {old['type']}; "
                  "a rerun keeps the type", file=sys.stderr)
            sys.exit(1)
        record = setup.write_record(root, args.type, **setup_record_fields(args, old))
        drop_settings_cache()
        if args.json_output:
            print(json.dumps(record, indent=2))
        else:
            print(f"Recorded {args.type} setup of {record['root']} "
                  f"(run {record['runs']})")


def cmd_where(args):
    info = where_info()
    if args.json_output:
        print(json.dumps(info, indent=2))
        return
    width = max(len(k) for k in info)
    for key, value in info.items():
        print(f"{key + ':':<{width + 1}} {'-' if value is None else value}")


def cmd_trust(args):
    """trust [--check] [DIR]: exit 0 when Claude Code trusts DIR (default:
    the current folder). When it does not, open Claude Code there so its own
    trust prompt can be answered (not with --check, and only on a terminal),
    then exit 0 if the answer was yes, else 1."""
    cwd = os.path.realpath(args.dir or os.getcwd())
    if dir_trusted(cwd):
        return
    if args.check:
        sys.exit(1)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(f"Claude Code does not trust {cwd} yet. Run this on a terminal "
              "to answer its trust prompt.", file=sys.stderr)
        sys.exit(1)
    print(f"Claude Code does not trust {cwd} yet. Opening it so you can "
          "answer its trust prompt; it closes once you have.", flush=True)
    err = ask_trust(cwd)
    if err:
        print(f"Not trusted: {err}", file=sys.stderr)
        sys.exit(1)


def cmd_turn_hooks(args):
    """turn-hooks status | install | uninstall: the Claude Code hook that
    tells the dashboard when a turn starts and ends (sb-agents-turn-hook.py),
    registered in the user's own settings so it covers every project."""
    turns = _turns_module()
    if args.action == "install":
        message, error = turns.install(config_dir())
    elif args.action == "uninstall":
        message, error = turns.uninstall(config_dir())
    else:
        info = turns.status(config_dir())
        if args.json_output:
            print(json.dumps(info, indent=2))
            sys.exit(0 if info["installed"] else 1)
        if info["error"]:
            print(f"Error: {info['error']}", file=sys.stderr)
            sys.exit(1)
        if info["installed"]:
            print(f"Turn hook: installed in {info['settings_file']}")
            if not info["hook_script_current"]:
                print("  The installed hook script is older than this code's: "
                      "run `sb agents-cli turn-hooks install` to update it.")
        else:
            print(f"Turn hook: not installed in {info['settings_file']}")
            if info["events"]:
                print(f"  Missing events: {', '.join(info['missing_events'])}")
            print("  Jobs fall back to Claude Code's own state file. "
                  "Install with: sb agents-cli turn-hooks install")
        print(f"  Hook script: {info['hook_script']}"
              + ("" if info["hook_script_exists"] else " (missing)"))
        print(f"  Records: {info['records']} in {info['turns_dir']}")
        sys.exit(0 if info["installed"] else 1)
    if error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    print(message)


SIDEKICK_STATE_TEXT = {
    "missing": "missing",
    "current": "installed",
    "outdated": "installed, older than this code's (run install to update)",
    "changed": "not written by this command, or edited since",
    "linked": "your own link to this code's file",
}


def cmd_sidekick(args):
    """sidekick status | install | uninstall: the sidekick agent and its rule
    (.claude/agents/sidekick.md, .claude/rules/sidekick.md), copied to the
    user's own Claude Code folder so every project has them."""
    sidekick = _sidekick_module()
    if args.action == "install":
        message, error = sidekick.install(config_dir())
    elif args.action == "uninstall":
        message, error = sidekick.uninstall(config_dir())
    else:
        info = sidekick.status(config_dir())
        if args.json_output:
            print(json.dumps(info, indent=2))
            sys.exit(0 if info["installed"] else 1)
        if info["installed"]:
            print(f"Sidekick: installed for every project in {info['claude_home']}")
        else:
            print(f"Sidekick: not installed in {info['claude_home']}")
            print("  Only sessions in a folder with its own "
                  ".claude/agents/sidekick.md have it. "
                  "Install with: sb agents-cli sidekick install")
        for entry in info["files"]:
            print(f"  {entry['path']}: {SIDEKICK_STATE_TEXT[entry['state']]}")
        sys.exit(0 if info["installed"] else 1)
    if error:
        print(f"Error: {error}", file=sys.stderr)
        sys.exit(1)
    print(message)


def _age_text(epoch, now):
    return "-" if epoch is None else f"{format_duration_short(now - epoch)} ago"


def why_lines(job, activity, state, now=None):
    """The lines `why` prints for one job: the state shown, where it came
    from, and every signal that was read."""
    now = time.time() if now is None else now
    lines = [f"{job['_id'][:8]}  {effective_state(job, activity)}  "
             f"{(job.get('name') or '')[:60]}"]
    lines.append(f"  because: {activity.get('why') or '-'}")
    hook = activity.get("hook")
    if hook:
        bg = hook.get("bg")
        lines.append(
            f"  hook record: {hook['state']} since {hook.get('event')} "
            f"{_age_text(hook['at'], now)}"
            + (f", {bg} background task(s) still running then"
               if hook["state"] == "idle" and bg is not None else "")
        )
    elif not is_devin(job):
        lines.append("  hook record: none")
    if state is not None and not is_devin(job):
        inflight = state.get("inFlight") if isinstance(state.get("inFlight"), dict) else {}
        lines.append(
            f"  state file: state={state.get('state')} tempo={state.get('tempo')} "
            f"tasks={inflight.get('tasks')} kinds={inflight.get('kinds')} "
            f"wake={'yes' if inflight.get('wake') else 'no'} "
            f"updated {_age_text(_iso_to_epoch(state.get('updatedAt')), now)}"
        )
    bg_quiet = activity.get("bg_quiet")
    if bg_quiet is not None:
        limit = bg_quiet_limit()
        lines.append(
            "  background shells: nothing under them has run for "
            f"{format_duration_short(bg_quiet)} ("
            + (f"stuck after {format_duration_short(limit)}" if limit > 0
               else "the stuck check is off")
            + ")"
        )
        ack = activity.get("bg_ack")
        if ack:
            lines.append(
                f"  background shells: marked '{BG_ACK_TEXT[ack]}' "
                + ("(the job is working until they end)" if ack == BG_ACK_WAIT
                   else "(meant to keep running: the job is idle)")
                + f" — sb agents-cli stuck clear {job['_id'][:8]} takes the mark away"
            )
    lines.append(
        f"  process: {'alive, pid ' + str(activity.get('pid')) if activity.get('alive') else 'none'}"
        f"; last output {_age_text(activity.get('last_output'), now)}"
        f"; shells {activity.get('tool_shells')}; subagents writing {activity.get('bg_active')}"
        f"; cpu busy {'yes' if activity.get('cpu_busy') else 'no'}"
    )
    return lines


def cmd_why(args):
    """why [<job>...]: for each job (default: every job with a live
    process), the state the Jobs tab shows and what it was worked out from."""
    jobs_dir, sidecar_path, archive_dir, _ = resolve_paths(args)
    sidecar = load_sidecar(sidecar_path)
    jobs = read_jobs(jobs_dir) + devin_jobs(sidecar)
    activity_map = build_activity_map(jobs)[0]
    if args.job_id:
        wanted = []
        for partial in args.job_id:
            hits = [j for j in jobs if j["_id"].startswith(partial)]
            if len(hits) != 1:
                print(f"Error: no single job matches '{partial}'", file=sys.stderr)
                sys.exit(1)
            wanted.append(hits[0])
    else:
        wanted = [j for j in jobs if activity_map[j["_id"]]["alive"]]
    if args.json_output:
        print(json.dumps([
            {"id": j["_id"], "state": effective_state(j, activity_map[j["_id"]]),
             "why": activity_map[j["_id"]].get("why"),
             "hook": activity_map[j["_id"]].get("hook")}
            for j in wanted
        ], indent=2))
        return
    if not wanted:
        print("No jobs with a live process.")
        return
    now = time.time()
    for job in wanted:
        print("\n".join(why_lines(job, activity_map[job["_id"]], job_state_now(job), now)))


def bg_quiet_text(info):
    """One line on a bg_commands() result: what the job's background
    commands are doing, in words."""
    quiet, ack = info.get("quiet"), info.get("ack")
    if quiet is None:
        return "the job is mid-turn, or waits on more than background commands"
    text = f"nothing under it has run for {format_duration_short(quiet)}"
    if ack:
        return f"{text} (marked '{BG_ACK_TEXT[ack]}')"
    limit = info.get("limit") or 0
    if info.get("stuck"):
        return text
    return text + (f" (stuck after {format_duration_short(limit)})" if limit > 0
                   else " (the stuck check is off)")


def stuck_jobs(jobs, activity_map, roster=None, procs=None, children=None,
               now=None):
    """Every live Claude job that is stuck or carries a mark on its
    background commands -> [{"id", "name", "state", "pid", **bg_commands()}],
    stuck ones first, longest quiet first."""
    found = []
    for job in jobs:
        act = activity_map.get(job.get("_id")) or {}
        if is_devin(job) or not act.get("alive") or not job.get("_dir"):
            continue
        if act.get("level") != ACTIVITY_STUCK and not act.get("bg_ack"):
            continue
        if procs is None:
            procs, children = read_process_table()
        info = bg_commands(job["_dir"], job_state_now(job), act["pid"], procs,
                           children, now)
        found.append({"id": job["_id"], "name": job.get("name") or "",
                      "state": effective_state(job, act), "pid": act["pid"],
                      **info})
    found.sort(key=lambda r: (r["state"] != STATE_STUCK, -(r["quiet"] or 0)))
    return found


STUCK_USAGE = """sb agents-cli stuck               List stuck jobs and jobs with a mark on their background command
sb agents-cli stuck stop <id>...   Stop the background command: the job is told and carries on
sb agents-cli stuck wait <id>...   The command is only quiet: the job shows working until it ends
sb agents-cli stuck leave <id>...  The command is meant to keep running: the job shows idle
sb agents-cli stuck clear <id>...  Take a wait / leave mark away"""


def cmd_stuck(args):
    """stuck [list | stop | wait | leave | clear <job>...]: see and answer
    jobs that wait on a background command in which nothing runs."""
    jobs_dir, _, _, _ = resolve_paths(args)
    jobs = read_jobs(jobs_dir)
    roster = read_roster()
    procs, children = read_process_table()
    if args.action == "list":
        rows = stuck_jobs(jobs, build_activity_map(jobs)[0], roster, procs, children)
        if args.json_output:
            print(json.dumps(rows, indent=2))
            return
        if not rows:
            print("No stuck jobs, and no marks on background commands.")
            return
        for row in rows:
            print(f"{row['id'][:8]}  {c(state_color(row['state']), row['state'])}  "
                  f"{row['name'][:60]}")
            print(f"  {bg_quiet_text(row)}")
            for cmd in row["commands"]:
                print(f"    {cmd['label'][:100]}")
        print()
        print(STUCK_USAGE)
        return
    if not args.job_id:
        print(f"Error: stuck {args.action} needs at least one job id\n\n{STUCK_USAGE}",
              file=sys.stderr)
        sys.exit(1)
    ok = True
    for partial in args.job_id:
        hits = [j for j in jobs if j["_id"].startswith(partial)]
        if len(hits) != 1:
            print(f"Error: no single job matches '{partial}'", file=sys.stderr)
            sys.exit(1)
        job, jid = hits[0], hits[0]["_id"]
        short, pid = jid[:8], roster.get(jid)
        if args.action == "clear":
            done = set_bg_ack(job["_dir"], None, None)
            print(f"{short}: mark cleared" if done else f"{short}: could not write the mark")
            ok = ok and done
            continue
        if not pid or pid not in procs:
            print(f"{short}: not running")
            ok = False
            continue
        if args.action == "stop":
            count = stop_bg_shells(pid, procs, children)
            if count:
                print(f"{short}: stopped the background command ({count} "
                      "process(es)) — the job is told and carries on")
            else:
                print(f"{short}: no background command is running under it")
                ok = False
            continue
        kind = BG_ACK_WAIT if args.action == "wait" else BG_ACK_LEAVE
        if set_bg_ack(job["_dir"], kind, job_state_now(job), pid, procs, children):
            print(f"{short}: marked '{BG_ACK_TEXT[kind]}' — "
                  + ("it shows working until the command ends"
                     if kind == BG_ACK_WAIT else
                     "it shows idle, and a queue behind it goes on"))
        else:
            print(f"{short}: no background command to mark (or its folder "
                  "cannot be written)")
            ok = False
    if not ok:
        sys.exit(1)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="sb-agents-helper",
        description="JSON operations for sb agents CLI",
    )

    # Global overrides for testing
    parser.add_argument("--jobs-dir", default="")
    parser.add_argument("--sidecar", default="")
    parser.add_argument("--archive-dir", default="")
    parser.add_argument("--archive-log", default="")

    sub = parser.add_subparsers(dest="command")

    # list
    p_list = sub.add_parser("list")
    p_list.add_argument("--state", default="")
    p_list.add_argument("--tag", default="")
    p_list.add_argument("--since", default="")
    p_list.add_argument("--before", default="")
    p_list.add_argument("--sort", default="date")
    p_list.add_argument("--chain", action="store_true")
    p_list.add_argument("--archived", action="store_true")
    p_list.add_argument(
        "--backend", choices=["all", "claude", "devin"], default="all"
    )
    p_list.add_argument("--json", dest="json_output", action="store_true")

    # tag
    p_tag = sub.add_parser("tag")
    p_tag.add_argument("job_id", nargs="?", default="")
    p_tag.add_argument("--auto", action="store_true")
    p_tag.add_argument("--category", default="")
    p_tag.add_argument("tags", nargs="*", default=[])

    # archive
    p_archive = sub.add_parser("archive")
    p_archive.add_argument("job_id", nargs="?", default="")
    p_archive.add_argument("--older-than", default="")
    p_archive.add_argument("--yes", action="store_true")

    # restore
    p_restore = sub.add_parser("restore")
    p_restore.add_argument("job_id", default="")

    # prompts
    p_prompts = sub.add_parser("prompts")
    p_prompts.add_argument("job_id")
    p_prompts.add_argument("--json", dest="json_output", action="store_true")
    p_prompts.add_argument("--max-chars", type=int, default=1000)

    # rename
    p_rename = sub.add_parser("rename")
    p_rename.add_argument("job_id")
    p_rename.add_argument("name", nargs="+")
    p_rename.add_argument("--force", action="store_true")

    # zombies
    sub.add_parser("zombies")

    # pins
    sub.add_parser("pins")

    # doctor
    p_doctor = sub.add_parser("doctor")
    p_doctor.add_argument("--fix", action="store_true")
    p_doctor.add_argument("--no-fix", dest="no_fix", action="store_true")

    # pr-for
    p_prfor = sub.add_parser("pr-for")
    p_prfor.add_argument("job_id")

    # link / unlink / jira-for
    for name in ("link", "unlink"):
        p_link = sub.add_parser(name)
        p_link.add_argument("job_id")
        p_link.add_argument("key")
    p_jirafor = sub.add_parser("jira-for")
    p_jirafor.add_argument("job_id")

    # launched-by set <parent> <job>… | clear <job>… | show [<job>…]
    p_lby = sub.add_parser("launched-by")
    p_lby.add_argument("action", choices=["set", "clear", "show"])
    p_lby.add_argument("parent", nargs="?", default="")
    p_lby.add_argument("ids", nargs="*", default=[])

    # queue / queue-watch
    p_queue = sub.add_parser("queue")
    p_queue.add_argument("--rm", default="")
    p_queue.add_argument("--pause", default="")
    p_queue.add_argument("--resume", default="")
    p_queue.add_argument("--json", dest="json_output", action="store_true")
    p_queue.add_argument("--park", default="", metavar="JOB_ID",
                         help="park this job at the end of --after's queue")
    p_queue.add_argument("--after", default="", metavar="JOB_ID",
                         help="the job whose queue --park adds to")
    p_qwatch = sub.add_parser("queue-watch")
    p_qwatch.add_argument("--poll", type=float, default=QUEUE_POLL_SECS)

    # pause / resume
    for name in ("pause", "resume"):
        sub.add_parser(name).add_argument("job_id", nargs="+")

    # wrap-prompt
    sub.add_parser("wrap-prompt")

    # devin-sessions
    p_dsessions = sub.add_parser("devin-sessions")
    p_dsessions.add_argument("--cwd", default="")

    # devin-state
    p_dstate = sub.add_parser("devin-state")
    p_dstate.add_argument("session_id")

    # turn-hooks: the Claude Code hook that reports turn starts and ends
    p_turns = sub.add_parser("turn-hooks")
    p_turns.add_argument("action", nargs="?", default="status",
                         choices=["status", "install", "uninstall"])
    p_turns.add_argument("--json", dest="json_output", action="store_true")

    # sidekick: the sidekick agent and rule, for every project
    p_sidekick = sub.add_parser("sidekick")
    p_sidekick.add_argument("action", nargs="?", default="status",
                            choices=["status", "install", "uninstall"])
    p_sidekick.add_argument("--json", dest="json_output", action="store_true")

    # why: where each job's shown state came from
    p_why = sub.add_parser("why")
    p_why.add_argument("job_id", nargs="*")
    p_why.add_argument("--json", dest="json_output", action="store_true")

    # stuck: jobs that wait on a background command in which nothing runs
    p_stuck = sub.add_parser("stuck")
    p_stuck.add_argument("action", nargs="?", default="list",
                         choices=["list", "stop", "wait", "leave", "clear"])
    p_stuck.add_argument("job_id", nargs="*")
    p_stuck.add_argument("--json", dest="json_output", action="store_true")

    # trust: is this folder trusted by Claude Code; if not, open its prompt
    p_trust = sub.add_parser("trust")
    p_trust.add_argument("dir", nargs="?")
    p_trust.add_argument("--check", action="store_true")

    # where: what this run resolved (code root, mode, env file, project, ...)
    p_where = sub.add_parser("where")
    p_where.add_argument("--json", dest="json_output", action="store_true")

    # setup: Sarban setup in any folder (state, signs, rerun text, record, kit)
    p_setup = sub.add_parser("setup")
    p_setup.add_argument("action",
                         choices=["state", "signs", "rerun-text", "base-env", "record",
                                  "kit-groups", "kit-install", "kit-status", "exclude"])
    p_setup.add_argument("--json", dest="json_output", action="store_true")
    p_setup.add_argument("--dir", help="folder to look at (default: the current one)")
    p_setup.add_argument("--root")
    p_setup.add_argument("--type", choices=["single", "polyrepo"])
    p_setup.add_argument("--base-branch")
    p_setup.add_argument("--groups")
    p_setup.add_argument("--git-exclude", choices=["0", "1"])
    p_setup.add_argument("--repos")
    p_setup.add_argument("--reused")
    p_setup.add_argument("--declined")
    p_setup.add_argument("--own")
    p_setup.add_argument("--set", dest="set_values", action="append", metavar="KEY=VALUE",
                         help="kit-install: a template value (BASE_BRANCH, DATE, ...)")

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    dispatch = {
        "list": cmd_list,
        "tag": cmd_tag,
        "archive": cmd_archive,
        "restore": cmd_restore,
        "prompts": cmd_prompts,
        "rename": cmd_rename,
        "zombies": cmd_zombies,
        "pins": cmd_pins,
        "doctor": cmd_doctor,
        "pr-for": cmd_pr_for,
        "link": cmd_link,
        "unlink": cmd_unlink,
        "jira-for": cmd_jira_for,
        "launched-by": cmd_launched_by,
        "queue": cmd_queue,
        "queue-watch": cmd_queue_watch,
        "pause": cmd_pause_resume,
        "resume": cmd_pause_resume,
        "wrap-prompt": cmd_wrap_prompt,
        "devin-sessions": cmd_devin_sessions,
        "devin-state": cmd_devin_state,
        "where": cmd_where,
        "trust": cmd_trust,
        "turn-hooks": cmd_turn_hooks,
        "sidekick": cmd_sidekick,
        "setup": cmd_setup,
        "why": cmd_why,
        "stuck": cmd_stuck,
    }

    fn = dispatch.get(args.command)
    if fn:
        fn(args)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
