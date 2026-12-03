#!/usr/bin/env python3
"""Curses-free data layer for the turn hook (scripts/sb-agents-turn-hook.py).

The hook writes one record per Claude Code session saying whether a turn is
running. This module reads those records for the dashboard and installs /
removes the hook in a Claude Code settings file. sb-agents-helper.py loads it
(`_turns_module`), and `sb agents-cli turn-hooks install | uninstall |
status` is its command line.

Nothing here reads Claude Code's own job files.
"""
import hashlib
import json
import os
import shlex
import shutil
import time
from pathlib import Path

HOOK_FILE = "sb-agents-turn-hook.py"
HOOK_SOURCE = Path(__file__).resolve().parent / HOOK_FILE
RECORD_VERSION = 1
STATES = ("working", "idle", "blocked")
HOOK_TIMEOUT_SECS = 5
# Kept in step with HOOK_EVENTS in the hook (a test compares them).
HOOK_EVENTS = (
    "SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse",
    "PostToolUse", "PostToolUseFailure", "Notification", "Stop",
    "StopFailure", "Interrupt",
)
# Records of sessions that ended without a SessionEnd (a crash, kill -9) are
# removed once they are this old.
STALE_RECORD_SECS = 14 * 86400


def turns_dir(env=None):
    env = os.environ if env is None else env
    raw = (env.get("SB_AGENTS_TURNS_DIR") or "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".claude" / "aiw-agents-turns"


def settings_path(env=None):
    """The Claude Code settings file the hook is installed in: the user's
    own, which applies to every project."""
    env = os.environ if env is None else env
    raw = (env.get("SB_AGENTS_CLAUDE_SETTINGS") or "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".claude" / "settings.json"


# ── Reading records ─────────────────────────────────────────────────────────

def _valid(record):
    if not isinstance(record, dict) or record.get("v") != RECORD_VERSION:
        return None
    if record.get("state") not in STATES:
        return None
    at = record.get("at")
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return None
    return record


def read_record(name, directory=None):
    """The record named `name` (a job id or session id), or None when there
    is none or it cannot be read."""
    if not name:
        return None
    try:
        with open(Path(directory or turns_dir()) / f"{name}.json") as f:
            return _valid(json.load(f))
    except (OSError, ValueError):
        return None


def job_record(job_id, session_id="", directory=None):
    """A job's record: under its job id (what the hook uses for a background
    job), else under its session id."""
    return read_record(job_id, directory) or read_record(session_id, directory)


def prune_records(directory=None, now=None, max_age=STALE_RECORD_SECS):
    """Remove records not written for `max_age` seconds. Returns the count."""
    directory = Path(directory or turns_dir())
    now = time.time() if now is None else now
    removed = 0
    try:
        entries = list(directory.glob("*.json"))
    except OSError:
        return 0
    for path in entries:
        try:
            if now - path.stat().st_mtime > max_age:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


# ── Installing the hook ─────────────────────────────────────────────────────

def installed_hook_path(config_dir):
    """Where `install` puts its own copy of the hook: outside any checkout,
    so the settings file keeps working when a checkout moves or is deleted."""
    return Path(config_dir) / HOOK_FILE


def hook_command(hook_path):
    return f"python3 -S {shlex.quote(str(hook_path))}"


def _is_ours(hook):
    return isinstance(hook, dict) and HOOK_FILE in str(hook.get("command") or "")


def _file_digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def _load_settings(path):
    """(settings dict, error). A missing file is an empty dict."""
    try:
        text = Path(path).read_text()
    except FileNotFoundError:
        return {}, ""
    except OSError as exc:
        return None, f"cannot read {path}: {exc.strerror or exc}"
    if not text.strip():
        return {}, ""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"{path} is not valid JSON ({exc}); not touching it"
    if not isinstance(data, dict):
        return None, f"{path} is not a JSON object; not touching it"
    return data, ""


def _write_settings(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        mode = 0o600
    try:
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        return f"cannot write {path}: {exc.strerror or exc}"
    return ""


def _strip_ours(hooks):
    """`hooks` (the settings' "hooks" object) without this hook. Returns
    (new hooks, events it was removed from)."""
    out, removed = {}, []
    for event, groups in (hooks or {}).items():
        if not isinstance(groups, list):
            out[event] = groups
            continue
        kept_groups = []
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                kept_groups.append(group)
                continue
            kept = [h for h in group["hooks"] if not _is_ours(h)]
            if len(kept) != len(group["hooks"]):
                removed.append(event)
            if kept:
                kept_groups.append({**group, "hooks": kept})
        if kept_groups:
            out[event] = kept_groups
    return out, removed


def installed_events(settings):
    """The events this hook is registered for in a settings dict."""
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    found = []
    for event, groups in (hooks or {}).items():
        if not isinstance(groups, list):
            continue
        for group in groups:
            entries = group.get("hooks") if isinstance(group, dict) else None
            if isinstance(entries, list) and any(_is_ours(h) for h in entries):
                found.append(event)
                break
    return found


def install(config_dir, settings_file=None, source=None):
    """Copy the hook to `config_dir` and register it for HOOK_EVENTS in the
    settings file, leaving every other setting and hook as it was. Safe to
    run again. Returns (message, error)."""
    settings_file = Path(settings_file or settings_path())
    source = Path(source or HOOK_SOURCE)
    dest = installed_hook_path(config_dir)
    settings, error = _load_settings(settings_file)
    if error:
        return "", error
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
        shutil.copyfile(source, tmp)
        os.chmod(tmp, 0o755)
        os.replace(tmp, dest)
    except OSError as exc:
        return "", f"cannot copy the hook to {dest}: {exc.strerror or exc}"
    hooks, _ = _strip_ours(settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {})
    entry = {"type": "command", "command": hook_command(dest),
             "timeout": HOOK_TIMEOUT_SECS}
    for event in HOOK_EVENTS:
        hooks.setdefault(event, []).append({"hooks": [dict(entry)]})
    before = json.dumps(settings, sort_keys=True)
    settings["hooks"] = hooks
    if json.dumps(settings, sort_keys=True) != before:
        if settings_file.exists():
            backup = settings_file.with_name(settings_file.name + ".before-turn-hooks")
            if not backup.exists():
                try:
                    shutil.copy2(settings_file, backup)  # keeps the file mode
                except OSError:
                    pass
        error = _write_settings(settings_file, settings)
        if error:
            return "", error
    return (f"Turn hook installed for {len(HOOK_EVENTS)} events in {settings_file}\n"
            f"Hook script: {dest}\n"
            "New sessions report their turns from the start; a session already "
            "running picks the hook up at its next prompt or tool call."), ""


def uninstall(config_dir, settings_file=None, directory=None):
    """Take the hook out of the settings file, and remove its copy and the
    records it wrote. Returns (message, error)."""
    settings_file = Path(settings_file or settings_path())
    settings, error = _load_settings(settings_file)
    if error:
        return "", error
    hooks, removed = _strip_ours(settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {})
    if removed:
        if hooks:
            settings["hooks"] = hooks
        else:
            settings.pop("hooks", None)
        error = _write_settings(settings_file, settings)
        if error:
            return "", error
    try:
        installed_hook_path(config_dir).unlink()
    except OSError:
        pass
    # Records with no hook behind them would go stale, so they go too.
    directory = Path(directory or turns_dir())
    try:
        for path in directory.glob("*.json"):
            path.unlink()
    except OSError:
        pass
    if not removed:
        return f"Turn hook was not installed in {settings_file}", ""
    return f"Turn hook removed from {settings_file}", ""


def status(config_dir, settings_file=None, source=None, directory=None):
    """What `turn-hooks status` reports, as a dict."""
    settings_file = Path(settings_file or settings_path())
    source = Path(source or HOOK_SOURCE)
    dest = installed_hook_path(config_dir)
    settings, error = _load_settings(settings_file)
    events = installed_events(settings or {})
    missing = [e for e in HOOK_EVENTS if e not in events]
    directory = Path(directory or turns_dir())
    try:
        records = len(list(directory.glob("*.json")))
    except OSError:
        records = 0
    return {
        "settings_file": str(settings_file),
        "error": error,
        "installed": bool(events) and not missing and dest.is_file(),
        "events": events,
        "missing_events": missing,
        "hook_script": str(dest),
        "hook_script_exists": dest.is_file(),
        "hook_script_current": bool(_file_digest(dest)) and _file_digest(dest) == _file_digest(source),
        "turns_dir": str(directory),
        "records": records,
    }


def refresh_installed_hook(config_dir, source=None):
    """Bring an installed copy of the hook up to date with this code's copy.
    Does nothing when the hook is not installed. Returns True when it wrote."""
    source = Path(source or HOOK_SOURCE)
    dest = installed_hook_path(config_dir)
    if not dest.is_file() or not source.is_file():
        return False
    if _file_digest(dest) == _file_digest(source):
        return False
    try:
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
        shutil.copyfile(source, tmp)
        os.chmod(tmp, 0o755)
        os.replace(tmp, dest)
    except OSError:
        return False
    return True
