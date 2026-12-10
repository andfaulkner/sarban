#!/usr/bin/env python3
"""
sb-agents-views — curses-free data layer for saved Jobs-tab views in `./sb agents`.

A view is a named copy of the settings that shape the Jobs tab list: hidden
columns, sort mode, group mode, the "active" button, flat view and group
clustering. Views live in one JSON file:

    {"version": 1, "views": [{"name": ..., "saved_at": ISO, "settings": {...}}]}

oldest first. Names are unique (case-insensitive), trimmed, 1 to 40 characters.

Default views (DEFAULT_VIEWS) are written here, in the code, not in the file.
They are there before anything is saved, are listed ahead of the saved views
(all_views), and cannot be saved over or deleted: their names are taken.
The dashboard (scripts/sb-agents-dash.py) imports this file via importlib, the
same way it imports sb-agents-chains.py; nothing here touches curses.

Design and assumptions: docs/todos/todo-agents-saved-views.md.

Plain print for debugging:  python3 scripts/sb-agents-views.py
"""

import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

VERSION = 1
MAX_NAME_LEN = 40
ENV_VAR = "SB_AGENTS_VIEWS"
DEFAULT_PATH = Path.home() / ".claude" / "aiw-agents-views.json"

# Sort mode shown only while a Group column is drawn (mirrors sb-agents-dash.py).
SORT_GROUP = "group"
# Group modes that draw a Group column by themselves (GROUP_COLUMN_MODES there).
DEFAULT_GROUP_COLUMN_MODES = ("state",)

SETTING_KEYS = (
    "hidden_columns", "sort_mode", "group_mode",
    "hide_done", "prioritize", "flat_view", "group_clustering",
    "only_chains", "only_groups", "only_queues",
)

# Columns every default view hides.
_DEFAULT_HIDDEN = ("age", "category", "datetime", "id", "prs", "run")


def _default(name, sort_mode, group_mode, hide_done=True, prioritize=False,
             only_chains=False, only_queues=False, extra_hidden=()):
    return name, {
        "hidden_columns": sorted(set(_DEFAULT_HIDDEN) | set(extra_hidden)),
        "sort_mode": sort_mode,
        "group_mode": group_mode,
        "hide_done": hide_done,
        "prioritize": prioritize,
        "flat_view": True,
        "group_clustering": True,
        "only_chains": only_chains,
        "only_groups": False,
        "only_queues": only_queues,
    }


# The default views, in the order they are listed. Each is (name, settings).
# A name here is taken: a view in the file with the same name is not shown.
# tests/sb-agents/test_dash_saved_views.py checks every value against the
# dashboard's own sort modes, group modes and columns.
DEFAULT_VIEWS = (
    _default("Last opened", "opened", "none"),
    _default("Last opened - prioritized", "opened", "none", prioritize=True),
    _default("Job state", "state", "state", prioritize=True),
    _default("Memory", "mem", "state", hide_done=False, extra_hidden=("group",)),
    _default("Chains only", "opened", "chain", only_chains=True),
    _default("Queues only", "opened", "none", prioritize=True, only_queues=True),
)


def views_path():
    """The views file: $SB_AGENTS_VIEWS if set, else ~/.claude/aiw-agents-views.json."""
    override = os.environ.get(ENV_VAR)
    return Path(override).expanduser() if override else DEFAULT_PATH


def clean_name(name):
    """Trim and collapse whitespace. Returns None for an empty or over-long name."""
    if not isinstance(name, str):
        return None
    cleaned = " ".join(name.split())
    if not cleaned or len(cleaned) > MAX_NAME_LEN:
        return None
    return cleaned


def default_views():
    """The default views as view entries (fresh copies), in list order. Each
    has `default: True` and an empty `saved_at`."""
    return [
        {"name": name, "saved_at": "", "default": True,
         "settings": dict(settings, hidden_columns=list(settings["hidden_columns"]))}
        for name, settings in DEFAULT_VIEWS
    ]


def default_view_name(name):
    """The default view's own spelling of `name` (trimmed, case-insensitive),
    or None when no default view has that name."""
    cleaned = clean_name(name)
    if cleaned is None:
        return None
    for default_name, _ in DEFAULT_VIEWS:
        if default_name.casefold() == cleaned.casefold():
            return default_name
    return None


def is_default_view(entry):
    """True for an entry that default_views() made."""
    return isinstance(entry, dict) and entry.get("default") is True


def snapshot_settings(prefs):
    """Build the settings dict of a view from a dash prefs dict (defaults filled in)."""
    prefs = prefs if isinstance(prefs, dict) else {}
    hidden = prefs.get("hidden_columns", [])
    return {
        "hidden_columns": sorted({c for c in hidden if isinstance(c, str)})
        if isinstance(hidden, (list, tuple, set)) else [],
        "sort_mode": prefs.get("sort_mode"),
        "group_mode": prefs.get("group_mode"),
        "hide_done": prefs.get("hide_done") is True,
        "prioritize": prefs.get("prioritize")
        if isinstance(prefs.get("prioritize"), bool) else True,
        "flat_view": prefs.get("flat_view") is True,
        "group_clustering": prefs.get("group_clustering")
        if isinstance(prefs.get("group_clustering"), bool) else True,
        "only_chains": prefs.get("only_chains") is True,
        "only_groups": prefs.get("only_groups") is True,
        "only_queues": prefs.get("only_queues") is True,
    }


def sanitize_settings(settings, hideable_ids, sort_modes, group_modes,
                      group_column_modes=DEFAULT_GROUP_COLUMN_MODES):
    """Return `settings` with every field valid, defaulting what is stale.

    - unknown column ids are dropped; the rest are sorted and de-duplicated;
    - a sort or group mode that no longer exists becomes the first entry of
      `sort_modes` / `group_modes`;
    - sort "group" falls back to `sort_modes[0]` when no Group column would be
      drawn (the "group" column is hidden, or grouping does not draw it and
      neither flat view nor clustering-off does), as `_load_view_mode` does;
    - booleans that are not booleans take their defaults (False, False, True).
    """
    settings = settings if isinstance(settings, dict) else {}
    known = set(hideable_ids)
    raw_hidden = settings.get("hidden_columns")
    hidden = sorted({c for c in raw_hidden if isinstance(c, str) and c in known}
                    ) if isinstance(raw_hidden, (list, tuple, set)) else []
    sort_mode = settings.get("sort_mode")
    if sort_mode not in sort_modes:
        sort_mode = sort_modes[0]
    group_mode = settings.get("group_mode")
    if group_mode not in group_modes:
        group_mode = group_modes[0]

    def flag(key, default):
        value = settings.get(key)
        return value if isinstance(value, bool) else default

    prioritize = flag("prioritize", True)
    flat_view = flag("flat_view", False)
    clustering = flag("group_clustering", True)
    only_chains = flag("only_chains", False)
    only_groups = flag("only_groups", False)
    only_queues = flag("only_queues", False)
    if only_chains and only_groups:
        only_groups = False
    if only_queues and (only_chains or only_groups):
        only_queues = False
    group_shown = (
        flat_view or group_mode in group_column_modes or not clustering
    ) and "group" not in hidden
    if sort_mode == SORT_GROUP and not group_shown:
        sort_mode = sort_modes[0]
    return {
        "hidden_columns": hidden,
        "sort_mode": sort_mode,
        "group_mode": group_mode,
        "hide_done": flag("hide_done", False),
        "prioritize": prioritize,
        "flat_view": flat_view,
        "group_clustering": clustering,
        "only_chains": only_chains,
        "only_groups": only_groups,
        "only_queues": only_queues,
    }


def _valid_entry(entry):
    if not isinstance(entry, dict):
        return None
    name = clean_name(entry.get("name"))
    settings = entry.get("settings")
    if name is None or not isinstance(settings, dict):
        return None
    saved_at = entry.get("saved_at")
    return {
        "name": name,
        "saved_at": saved_at if isinstance(saved_at, str) else "",
        "settings": settings,
    }


def _file_views(path):
    """Every valid view in the file, oldest first, one per name. Includes a
    view that has a default view's name (load_views leaves those out)."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    entries = data.get("views") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    views, seen = [], set()
    for entry in entries:
        view = _valid_entry(entry)
        if view is None or view["name"].casefold() in seen:
            continue
        seen.add(view["name"].casefold())
        views.append(view)
    return views


def load_views(path=None):
    """The views the user saved, oldest first. A missing, unreadable or
    malformed file gives []; a bad entry is skipped and a repeated name keeps
    the first one. A view with a default view's name is left out: the default
    view stands in its place. Default views are not in this list (all_views)."""
    path = Path(path) if path else views_path()
    return [v for v in _file_views(path) if default_view_name(v["name"]) is None]


def all_views(path=None):
    """Every view there is to load: the default views first, in their own
    order, then the saved ones, oldest first."""
    return default_views() + load_views(path)


def find_view(views, name):
    """The view called `name` (trimmed, case-insensitive), or None."""
    cleaned = clean_name(name)
    if cleaned is None:
        return None
    for view in views:
        if view["name"].casefold() == cleaned.casefold():
            return view
    return None


def _write(views, path):
    """Atomic write: temp file in the same directory, then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump({"version": VERSION, "views": views}, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_view(name, settings, path=None, now=None):
    """Add a view, or replace the one with the same name (case-insensitive).

    A replaced view keeps its place in the list and takes the new spelling of
    the name. `now` is a datetime for tests. Returns the saved entry; raises
    ValueError for a bad name or the name of a default view, which is never
    saved over.
    """
    cleaned = clean_name(name)
    if cleaned is None:
        raise ValueError(f"view name must be 1 to {MAX_NAME_LEN} characters")
    taken = default_view_name(cleaned)
    if taken is not None:
        raise ValueError(f'"{taken}" is a default view and cannot be overwritten')
    path = Path(path) if path else views_path()
    now = now or datetime.datetime.now(datetime.timezone.utc)
    entry = {
        "name": cleaned,
        "saved_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "settings": dict(settings),
    }
    # The whole file, so a view hidden behind a default view's name stays in it.
    views = _file_views(path)
    for i, view in enumerate(views):
        if view["name"].casefold() == cleaned.casefold():
            views[i] = entry
            break
    else:
        views.append(entry)
    _write(views, path)
    return entry


def delete_view(name, path=None):
    """Remove the saved view called `name`. Returns True if one was removed;
    False for a default view, which is never removed."""
    if default_view_name(name) is not None:
        return False
    path = Path(path) if path else views_path()
    views = _file_views(path)
    kept = [v for v in views if clean_name(name) is None
            or v["name"].casefold() != clean_name(name).casefold()]
    if len(kept) == len(views):
        return False
    _write(kept, path)
    return True


def render(views):
    """Plain-text listing, for debugging and tests."""
    lines = []
    for view in views:
        s = view["settings"]
        extra = ""
        if s.get("only_chains"):
            extra += " chains-only"
        if s.get("only_groups"):
            extra += " groups-only"
        if s.get("only_queues"):
            extra += " queues-only"
        when = "default" if is_default_view(view) else view["saved_at"] or "-"
        lines.append(
            f"{view['name']}  ({when})  sort={s.get('sort_mode')} "
            f"group={s.get('group_mode')} active={s.get('hide_done')} "
            f"hidden={','.join(s.get('hidden_columns') or []) or '-'}{extra}"
        )
    return "\n".join(lines)


def _main(argv):
    print(render(all_views()))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
