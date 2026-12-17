# Part of scripts/sb-agents-dash.py: dash prefs, prompt history and templates, view-mode loaders, colours.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Curses TUI ─────────────────────────────────────────────────────────────

C_DEFAULT = 0
C_GREEN = 1
C_RED = 2
C_YELLOW = 3
C_CYAN = 4
C_BLUE = 5
C_DIM = 6
C_MAGENTA = 7
C_BLACK_ON_WHITE = 8
C_DARK = 9
C_QUEUE = 10                    # a queue header's arrow and name
C_SETUP = 11                    # the Setup button: white on blue

TAG_COLORS_FILE = Path.home() / ".claude" / "aiw-tag-colors.json"
# SB_AGENTS_DASH_PREFS points tests and manual runs at their own prefs file.
DASH_PREFS_FILE = Path(
    os.environ.get("SB_AGENTS_DASH_PREFS")
    or Path.home() / ".claude" / "aiw-dash-prefs.json"
).expanduser()


def _load_dash_prefs():
    if DASH_PREFS_FILE.exists():
        try:
            with open(DASH_PREFS_FILE) as f:
                return json.load(f)
        except (json.JSONDecodeError, TypeError):
            pass
    return {}


def _save_dash_prefs(prefs):
    DASH_PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(DASH_PREFS_FILE, "w") as f:
        json.dump(prefs, f, indent=2, ensure_ascii=False)
        f.write("\n")


CLAUDE_USER_SETTINGS = Path.home() / ".claude" / "settings.json"
EDITOR_MODES = ("vim", "normal")


def _load_claude_user_settings():
    try:
        with open(CLAUDE_USER_SETTINGS) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_editor_mode(prefs=None) -> str:
    """Prompt-editor mode: dash pref, else Claude Code's editorMode."""
    if prefs is None:
        prefs = _load_dash_prefs()
    mode = prefs.get("editor_mode")
    if mode in EDITOR_MODES:
        return mode
    mode = _load_claude_user_settings().get("editorMode")
    return mode if mode in EDITOR_MODES else "normal"


def vim_insert_remaps() -> dict:
    """vimInsertModeRemaps from the user settings file ("jj": "<Esc>")."""
    raw = _load_claude_user_settings().get("vimInsertModeRemaps")
    if not isinstance(raw, dict):
        return {}
    return {
        k: v for k, v in raw.items()
        if isinstance(k, str) and len(k) == 2 and k.isprintable()
        and v == "<Esc>"
    }


PROMPT_HISTORY_FILE = Path.home() / ".claude" / "aiw-agents-prompt-history.json"
PROMPT_HISTORY_MAX = 200


def prompt_history_path():
    raw = os.environ.get("SB_AGENTS_PROMPT_HISTORY", "").strip()
    return Path(raw) if raw else PROMPT_HISTORY_FILE


def load_prompt_history(path=None):
    """Prompts launched from the editor, oldest first. [] when missing/corrupt."""
    try:
        data = json.loads((path or prompt_history_path()).read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [p for p in data if isinstance(p, str)]


def record_prompt_history(prompt, path=None):
    """
    Append `prompt` as newest; an identical earlier entry is moved rather
    than duplicated; keep the newest PROMPT_HISTORY_MAX. Returns the list.
    """
    path = path or prompt_history_path()
    history = load_prompt_history(path)
    if not prompt.strip():
        return history
    history = [p for p in history if p != prompt] + [prompt]
    history = history[-PROMPT_HISTORY_MAX:]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return history


# ── Prompt templates ────────────────────────────────────────────────
# Ctrl-T in the new-job editor inserts a saved template; Settings › Prompt editor ›
# "Manage prompt templates" edits them. Each is {name, text, replacement}:
# `text` is inserted into the prompt, and when the prompt starts with it the
# job name is derived with that text swapped for `replacement`.

PROMPT_TEMPLATES_FILE = Path.home() / ".claude" / "aiw-agents-prompt-templates.json"


def prompt_templates_path():
    raw = os.environ.get("SB_AGENTS_PROMPT_TEMPLATES", "").strip()
    return Path(raw) if raw else PROMPT_TEMPLATES_FILE


def load_prompt_templates(path=None):
    """Saved templates in stored order. [] when missing or corrupt."""
    try:
        data = json.loads((path or prompt_templates_path()).read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for t in data:
        if (isinstance(t, dict) and isinstance(t.get("name"), str)
                and isinstance(t.get("text"), str) and t["text"].strip()):
            rep = t.get("replacement")
            out.append({
                "name": t["name"], "text": t["text"],
                "replacement": rep if isinstance(rep, str) else "",
            })
    return out


def save_prompt_templates(templates, path=None):
    path = path or prompt_templates_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(templates, f, indent=2, ensure_ascii=False)
        f.write("\n")


def apply_template_name(prompt, templates):
    """
    The text to derive a job name from: `prompt` with a leading template's
    text swapped for its replacement (an optional "[CAT] " prefix stays in
    front). The longest matching template wins; templates with no
    replacement are skipped. Returns `prompt` unchanged when none match.
    """
    m = re.match(r"^(\s*\[[A-Za-z][A-Za-z0-9-]*\]\s*)?(.*)$", prompt or "", re.S)
    prefix, body = (m.group(1) or ""), m.group(2).lstrip()
    best = None
    for t in templates:
        text = t["text"].strip()
        if (t.get("replacement", "").strip() and body.startswith(text)
                and (best is None or len(text) > len(best["text"].strip()))):
            best = t
    if best is None:
        return prompt
    rest = body[len(best["text"].strip()):]
    return prefix + best["replacement"].strip() + rest


def _load_expanded_chains(prefs=None):
    """Chain names that were expanded when the dashboard last exited."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("expanded_chains", [])
    if not isinstance(stored, list):
        return set()
    return {n for n in stored if isinstance(n, str)}


def _save_expanded_chains(names):
    """Persist the expanded-chain set (sorted, so the file stays stable)."""
    prefs = _load_dash_prefs()
    prefs["expanded_chains"] = sorted(names)
    _save_dash_prefs(prefs)


GROUP_MODE_DESCRIPTIONS = {
    "none": "Flat list; chains and job groups fold in place",
    "chain": "One accordion per chain, standalone jobs below",
    "pr": "One header per linked PR (open jobs first); \"No PR\" tail",
    "category": "Sections by category tag",
    "date": "Sections by creation date",
    "state": "Sections by live state (done + stopped share one); adds a Group column",
}

SORT_MODE_DESCRIPTIONS = {
    "date": "Newest first (creation time)",
    "name": "Alphabetical by name",
    "category": "By category tag",
    "state": "By live state: blocked, stuck, working, idle, then finished",
    "age": "Most recent output first",
    "run": "Longest running time first",
    "mem": "Most memory first",
    "prs": "By first linked PR; jobs without a PR last",
    "opened": "Most recently opened first",
    "group": "By job group (only while the Group column is shown)",
    "manual": "Your own order (< / > move rows)",
}


def _load_pinned_group_modes(prefs=None):
    """Pinned grouping modes, in pin order."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("pinned_group_modes", [])
    if not isinstance(stored, list):
        return []
    modes = []
    for m in stored:
        if isinstance(m, str) and m in GROUP_MODES and m not in modes:
            modes.append(m)
    return modes


def _save_pinned_group_modes(modes):
    prefs = _load_dash_prefs()
    prefs["pinned_group_modes"] = list(modes)
    _save_dash_prefs(prefs)


def _load_group_clustering(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("group_clustering", True)
    return stored if isinstance(stored, bool) else True


def _load_prioritize(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("prioritize", True)
    return stored if isinstance(stored, bool) else True


def _load_flat_view(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("flat_view", False)
    return stored if isinstance(stored, bool) else False


def _load_action_menu_sort(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("action_menu_sort")
    return stored if stored in ACTION_MENU_SORTS else ACTION_MENU_SORTS[0]


def _save_action_menu_sort(sort_mode):
    prefs = _load_dash_prefs()
    prefs["action_menu_sort"] = sort_mode
    _save_dash_prefs(prefs)


def _load_open_new_jobs(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("open_new_jobs", False)
    return stored if isinstance(stored, bool) else False


def _load_devin_off(prefs=None):
    """True when the user shut Devin off (Settings › Model). See devin_off."""
    if prefs is None:
        prefs = _load_dash_prefs()
    return prefs.get("devin_off") is True


def _save_devin_off(off):
    prefs = _load_dash_prefs()
    if off:
        prefs["devin_off"] = True
    else:
        prefs.pop("devin_off", None)
    _save_dash_prefs(prefs)


JOB_SCOPE_PROJECT = "project"
JOB_SCOPE_ALL = "all"
JOB_SCOPES = (JOB_SCOPE_PROJECT, JOB_SCOPE_ALL)


def _load_job_scope(prefs=None):
    """Which jobs the Jobs tab lists: "project" (launched from the current
    directory or one below it — the default) or "all" (every project)."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("job_scope", JOB_SCOPE_PROJECT)
    return stored if stored in JOB_SCOPES else JOB_SCOPE_PROJECT


def _save_job_scope(scope):
    prefs = _load_dash_prefs()
    prefs["job_scope"] = scope
    _save_dash_prefs(prefs)


def _load_hide_done(prefs=None):
    """Whether the Jobs tab hides finished jobs (the "active" button)."""
    if prefs is None:
        prefs = _load_dash_prefs()
    return prefs.get("hide_done") is True


def _save_hide_done(on):
    prefs = _load_dash_prefs()
    prefs["hide_done"] = bool(on)
    _save_dash_prefs(prefs)


def _load_only_chains(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    return prefs.get("only_chains") is True


def _load_only_queues(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    return prefs.get("only_queues") is True


def queue_base_ids(queue):
    """Ids of the jobs (or parked jobs) that queues hang off: for each entry,
    follow `after` through `queued:<id>` links to the job it started from."""
    by_id = {e["id"]: e for e in queue or []}
    bases = set()
    for entry in queue or []:
        cur, hops = entry, 0
        while hops <= len(by_id):
            after = (cur.get("after") or [""])[0]
            if after.startswith("queued:") and after[7:] in by_id:
                cur = by_id[after[7:]]
                hops += 1
                continue
            bases.add(after)
            break
    return bases


def _load_only_groups(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    return prefs.get("only_groups") is True


def _load_name_display(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("name_display", "name")
    return stored if stored in NAME_DISPLAY_MODES else "name"


def group_column_shown(group_mode, cluster_groups=True):
    return group_mode in GROUP_COLUMN_MODES or not cluster_groups


# Saved Jobs-tab views (docs/todos/todo-agents-saved-views.md).
VIEW_NEW_ENTRY = {"name": "＋ New view…", "new": True}
# Beside the name of the view that is the live view, in the Save and Load
# boxes. Not "active": that is the name of the hide-done box and its views.
VIEW_CURRENT_TAG = "✓ current"


def view_typed_entry(query, views):
    """The Save picker's first row for a name typed into its filter line: a
    new view with that name, or the view that already has the name (the same
    object as in `views`). None when nothing is typed; `bad` marks a name
    that cannot be saved, `locked` the name of a default view."""
    if not query.strip():
        return None
    name = _views.clean_name(query)
    if name is None:
        return {"name": " ".join(query.split()), "typed": True, "bad": True}
    taken = _views.default_view_name(name)
    if taken is not None:
        return {"name": taken, "typed": True, "locked": True}
    return _views.find_view(views, name) or {"name": name, "typed": True}


def view_locked_message(name):
    """Flash line when a save names a default view."""
    return f'Not saved: "{name}" is a default view. Save under another name'


def is_view_row(entry):
    """True for a picker row that is a view (default or saved), not
    `＋ New view…` or the row for a name being typed."""
    return isinstance(entry, dict) and isinstance(entry.get("settings"), dict)


def is_saved_view(entry):
    """True for a picker row that is a view the user saved (on disk): not a
    default view, `＋ New view…` or the row for a name being typed."""
    return is_view_row(entry) and not _views.is_default_view(entry)


def saved_views_count_text(shown, total, filtering=False, defaults=0):
    """The count beside a view picker's filter line. `total` counts saved
    views only, so the Save box (which also lists `＋ New view…`) and the Load
    box give the same number for the same file. The Load box also lists the
    default views: it passes how many as `defaults`, names them apart
    ("6 default, 2 saved views"), and `shown` then counts every view row."""
    if defaults:
        if filtering:
            return f"{shown} of {defaults + total} views match"
        if total == 0:
            noun = "default view" if defaults == 1 else "default views"
            return f"{defaults} {noun}, none saved yet"
        noun = "saved view" if total == 1 else "saved views"
        return f"{defaults} default, {total} {noun}"
    if total == 0:
        return "no saved views yet"
    noun = "saved view" if total == 1 else "saved views"
    if filtering:
        return f"{shown} of {total} {noun} match"
    return f"{total} {noun}"


def view_saved_message(name, total, replaced=False):
    """Flash line after a save: the name and how many views are on disk now."""
    verb = "Updated" if replaced else "Saved"
    noun = "view" if total == 1 else "views"
    return f'{verb} view "{name}" ({total} {noun} saved)'


def view_saved_when(saved_at):
    """A view's `saved_at` (ISO, UTC) as local "YYYY-MM-DD HH:MM"; the raw
    text when it does not parse, "unknown" when empty."""
    if not saved_at:
        return "unknown"
    try:
        when = datetime.datetime.fromisoformat(saved_at.replace("Z", "+00:00"))
    except ValueError:
        return saved_at
    if when.tzinfo is not None:
        when = when.astimezone()
    return when.strftime("%Y-%m-%d %H:%M")


def view_settings_summary(settings):
    """One line naming what a view sets, e.g.
    "sort date · group none · all jobs · hidden: id, mem"."""
    s = settings if isinstance(settings, dict) else {}
    parts = [
        f"sort {s.get('sort_mode') or '?'}",
        f"group {s.get('group_mode') or '?'}",
        "active only" if s.get("hide_done") else "all jobs",
    ]
    if s.get("prioritize") is False:
        parts.append("not prioritized")
    if s.get("flat_view"):
        parts.append("flat")
    if s.get("group_clustering") is False:
        parts.append("no clustering")
    if s.get("only_chains"):
        parts.append("chains only")
    if s.get("only_groups"):
        parts.append("groups only")
    if s.get("only_queues"):
        parts.append("queues only")
    hidden = s.get("hidden_columns") or []
    parts.append("hidden: " + (", ".join(hidden) if hidden else "none"))
    return " · ".join(parts)


def _load_view_mode(prefs=None):
    """(sort_key, group_mode) the dashboard last used; defaults when unset/unknown."""
    if prefs is None:
        prefs = _load_dash_prefs()
    sort_key = prefs.get("sort_mode")
    group_mode = prefs.get("group_mode")
    group_mode = group_mode if group_mode in GROUP_MODES else GROUP_MODES[0]
    if sort_key not in SORT_MODES or (
        sort_key == "group"
        and not _load_flat_view(prefs)
        and not group_column_shown(group_mode, _load_group_clustering(prefs))
    ):
        sort_key = SORT_MODES[0]
    return sort_key, group_mode


def sort_modes_for(show_group):
    """Sort keys reachable from the s cycle; "group" only while the Group column is drawn."""
    return list(SORT_MODES) if show_group else [m for m in SORT_MODES if m != "group"]


def _load_pinned_sort_modes(prefs=None):
    """Pinned sort modes, in pin order."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("pinned_sort_modes", [])
    if not isinstance(stored, list):
        return []
    modes = []
    for m in stored:
        if isinstance(m, str) and m in SORT_MODES and m not in modes:
            modes.append(m)
    return modes


def _save_pinned_sort_modes(modes):
    prefs = _load_dash_prefs()
    prefs["pinned_sort_modes"] = list(modes)
    _save_dash_prefs(prefs)


def _load_pinned_views(prefs=None):
    """Names of the pinned saved views, in pin order."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("pinned_views", [])
    if not isinstance(stored, list):
        return []
    return list(dict.fromkeys(n for n in stored if isinstance(n, str)))


def _save_pinned_views(names):
    prefs = _load_dash_prefs()
    prefs["pinned_views"] = list(names)
    _save_dash_prefs(prefs)


JIRA_SORT_MODE_DESCRIPTIONS = {
    "rank": "Jira board rank (the order on your board)",
    "priority": "Blocker first, then Critical, Major, …",
    "updated": "Most recently updated first",
    "created": "Newest first",
    "group": "Each ticket group as its own section at the top; ungrouped tickets stay under their status",
}


def _load_pinned_jira_sort_modes(prefs=None):
    """Pinned Jira sort modes, in pin order."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("pinned_jira_sort_modes", [])
    if not isinstance(stored, list):
        return []
    modes = []
    for m in stored:
        if isinstance(m, str) and m in _jira.JIRA_SORT_MODES and m not in modes:
            modes.append(m)
    return modes


def _save_pinned_jira_sort_modes(modes):
    prefs = _load_dash_prefs()
    prefs["pinned_jira_sort_modes"] = list(modes)
    _save_dash_prefs(prefs)


def mode_cycle(offered, pinned):
    """Pinned modes still on offer, in pin order; every offered mode when none are."""
    return [m for m in pinned if m in offered] or list(offered)


def mode_picker_entries(offered, pinned):
    """(mode, is_pinned) rows: pinned first in pin order, then the rest."""
    head = [m for m in pinned if m in offered]
    return [(m, True) for m in head] + [(m, False) for m in offered if m not in head]


def next_mode(current, offered, pinned=()):
    modes = mode_cycle(offered, pinned)
    if current not in modes:
        return modes[0]
    return modes[(modes.index(current) + 1) % len(modes)]


def sort_mode_cycle(pinned, show_group):
    """Modes s steps through: the pinned ones still offered (group needs the Group column), else every offered mode."""
    return mode_cycle(sort_modes_for(show_group), pinned)


def sort_cycle_summary(pinned):
    """Settings-menu value: "all" when nothing is pinned, else the s cycle in order."""
    return "all" if not pinned else ", ".join(pinned)


def next_sort_mode(current, show_group, pinned=()):
    return next_mode(current, sort_modes_for(show_group), pinned)


def sort_picker_entries(pinned, show_group):
    """(mode, is_pinned) rows: pinned first in pin order, then the rest — only modes on offer."""
    return mode_picker_entries(sort_modes_for(show_group), pinned)


def _save_view_mode(sort_key, group_mode):
    prefs = _load_dash_prefs()
    prefs["sort_mode"] = sort_key
    prefs["group_mode"] = group_mode
    _save_dash_prefs(prefs)


def group_mode_cycle(pinned):
    if not pinned:
        return list(GROUP_MODES)
    return ["none"] + [m for m in pinned if m != "none"]


def group_cycle_summary(pinned):
    """Settings-menu value: "all" when nothing is pinned, else the g cycle in order."""
    return "all" if not pinned else ", ".join(group_mode_cycle(pinned))


def next_group_mode(current, pinned):
    cycle = group_mode_cycle(pinned)
    if current in cycle:
        return cycle[(cycle.index(current) + 1) % len(cycle)]
    return cycle[0]


def group_picker_entries(pinned):
    """(mode, is_pinned) rows: pinned first in pin order, then the rest."""
    head = [(m, True) for m in pinned]
    return head + [(m, False) for m in GROUP_MODES if m not in pinned]


def _load_expanded_prs(prefs=None):
    """PR URLs whose linked-job rows were expanded at last exit."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("expanded_prs", [])
    if not isinstance(stored, list):
        return set()
    return {u for u in stored if isinstance(u, str)}


def _save_expanded_prs(urls):
    prefs = _load_dash_prefs()
    prefs["expanded_prs"] = sorted(urls)
    _save_dash_prefs(prefs)


def _load_expanded_job_prs(prefs=None):
    """Job ids whose linked-PR rows were expanded at last exit."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("expanded_job_prs", [])
    if not isinstance(stored, list):
        return set()
    return {j for j in stored if isinstance(j, str)}


def _save_expanded_job_prs(ids):
    prefs = _load_dash_prefs()
    prefs["expanded_job_prs"] = sorted(ids)
    _save_dash_prefs(prefs)


def _load_expanded_groups(prefs=None):
    """Job-group ids that were expanded when the dashboard last exited."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("expanded_groups", [])
    if not isinstance(stored, list):
        return set()
    return {n for n in stored if isinstance(n, str)}


def _save_expanded_groups(ids):
    prefs = _load_dash_prefs()
    prefs["expanded_groups"] = sorted(ids)
    _save_dash_prefs(prefs)


def _load_collapsed_pr_groups(prefs=None):
    """PR urls whose "pr" grouping header was collapsed when the dashboard
    last exited (PR groups default to expanded, so the pref is the inverse
    of expanded_groups)."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("collapsed_pr_groups", [])
    if not isinstance(stored, list):
        return set()
    return {u for u in stored if isinstance(u, str)}


def _save_collapsed_pr_groups(urls):
    prefs = _load_dash_prefs()
    prefs["collapsed_pr_groups"] = sorted(urls)
    _save_dash_prefs(prefs)


def _load_collapsed_sections(prefs=None):
    """Section pseudo-group ids (`date:26-01-01`, `state:running`, ...) whose
    category/date/state grouping header was collapsed when the dashboard last
    exited (sections default to expanded). Folds in the pre-sections
    `collapsed_date_groups` pref, which held bare day buckets."""
    if prefs is None:
        prefs = _load_dash_prefs()
    ids = set()
    stored = prefs.get("collapsed_sections", [])
    if isinstance(stored, list):
        ids |= {s for s in stored if isinstance(s, str)}
    legacy = prefs.get("collapsed_date_groups", [])
    if isinstance(legacy, list):
        ids |= {f"date:{d}" for d in legacy if isinstance(d, str)}
    return ids


def _save_collapsed_sections(ids):
    prefs = _load_dash_prefs()
    prefs["collapsed_sections"] = sorted(ids)
    prefs.pop("collapsed_date_groups", None)
    _save_dash_prefs(prefs)


def _load_collapsed_queues(prefs=None):
    """Parent job ids whose queue accordion is collapsed (queues default to
    expanded, so the pref records the collapsed ones)."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("collapsed_queues", [])
    if not isinstance(stored, list):
        return set()
    return {s for s in stored if isinstance(s, str)}


def _save_collapsed_queues(ids):
    prefs = _load_dash_prefs()
    prefs["collapsed_queues"] = sorted(ids)
    _save_dash_prefs(prefs)


def _load_queue_names(prefs=None):
    """Custom names for queues, keyed by parent job id."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("queue_names", {})
    if not isinstance(stored, dict):
        return {}
    return {k: v for k, v in stored.items() if isinstance(k, str) and isinstance(v, str)}


def _save_queue_names(names):
    prefs = _load_dash_prefs()
    prefs["queue_names"] = names
    _save_dash_prefs(prefs)


COLOR_CHOICES = OrderedDict([
    ("green", C_GREEN),
    ("red", C_RED),
    ("yellow", C_YELLOW),
    ("cyan", C_CYAN),
    ("blue", C_BLUE),
    ("grey", C_DIM),
    ("magenta", C_MAGENTA),
    ("inverse", C_BLACK_ON_WHITE),
])

COLOR_PAIR_TO_NAME = {v: k for k, v in COLOR_CHOICES.items()}


def _load_tag_colors():
    if TAG_COLORS_FILE.exists():
        try:
            with open(TAG_COLORS_FILE) as f:
                raw = json.load(f)
            return {k: COLOR_CHOICES[v] for k, v in raw.items() if v in COLOR_CHOICES}
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    return {}


def _save_tag_colors(overrides):
    TAG_COLORS_FILE.parent.mkdir(parents=True, exist_ok=True)
    raw = {k: COLOR_PAIR_TO_NAME[v] for k, v in overrides.items() if v in COLOR_PAIR_TO_NAME}
    with open(TAG_COLORS_FILE, "w") as f:
        json.dump(raw, f, indent=2, ensure_ascii=False)
        f.write("\n")


# True once C_DARK is initialised: only on terminals with a real grey
# (≥16 colours) and not under NO_COLOR; dark_attr() falls back otherwise.
_dark_pair_ok = False
# True once C_QUEUE is initialised: only with 256 colours and not under
# NO_COLOR; queue_header_attr() falls back to blue otherwise.
_queue_pair_ok = False
# Orange from the fixed part of the 256-colour table, so a theme cannot
# remap it onto one of the eight colours the other pairs use.
QUEUE_HEADER_COLOR = 208
# True once C_SETUP is initialised: colour on and not under NO_COLOR;
# setup_button_attr() falls back to a reversed button otherwise.
_setup_pair_ok = False


def _init_colors():
    global _dark_pair_ok, _queue_pair_ok, _setup_pair_ok
    curses.start_color()
    curses.use_default_colors()
    hues = {
        C_GREEN: curses.COLOR_GREEN, C_RED: curses.COLOR_RED,
        C_YELLOW: curses.COLOR_YELLOW, C_CYAN: curses.COLOR_CYAN,
        C_BLUE: curses.COLOR_BLUE, C_DIM: curses.COLOR_WHITE,
        C_MAGENTA: curses.COLOR_MAGENTA,
    }
    no_color = bool(os.environ.get("NO_COLOR"))
    for pair, hue in hues.items():
        curses.init_pair(pair, -1 if no_color else hue, -1)
    curses.init_pair(C_BLACK_ON_WHITE, curses.COLOR_BLACK, curses.COLOR_WHITE)
    colors = getattr(curses, "COLORS", 8)
    _dark_pair_ok = not no_color and colors >= 16
    if _dark_pair_ok:
        curses.init_pair(C_DARK, 240 if colors >= 256 else 8, -1)
    _queue_pair_ok = not no_color and colors >= 256
    if _queue_pair_ok:
        curses.init_pair(C_QUEUE, QUEUE_HEADER_COLOR, -1)
    try:
        has_colors = curses.has_colors()
    except curses.error:  # no initscr (tests)
        has_colors = False
    _setup_pair_ok = not no_color and has_colors
    if _setup_pair_ok:
        curses.init_pair(C_SETUP, curses.COLOR_WHITE, curses.COLOR_BLUE)


def queue_header_attr():
    """Attribute of a queue header's fold arrow and name: bold, in a colour
    nothing else in the table uses (orange); bold blue on a terminal with
    fewer than 256 colours."""
    pair = C_QUEUE if _queue_pair_ok else C_BLUE
    return curses.color_pair(pair) | curses.A_BOLD


def setup_button_attr():
    """Attribute of the Setup button: bold white on blue; a bold reversed
    button under NO_COLOR or with no colour. The label carries the meaning,
    the colour only draws the eye."""
    if _setup_pair_ok:
        return curses.color_pair(C_SETUP) | curses.A_BOLD
    return curses.color_pair(C_DIM) | curses.A_REVERSE | curses.A_BOLD


def dark_attr():
    """Attribute for ambient status text (RAM) a step darker than C_DIM."""
    if _dark_pair_ok:
        return curses.color_pair(C_DARK)
    return curses.color_pair(C_DIM) | curses.A_DIM



STATE_COLORS = {
    "done": C_GREEN,
    "failed": C_RED,
    "blocked": C_YELLOW,
    "stuck": C_RED,  # waits on a background command that no longer runs
    "working": C_CYAN,
    "stopped": C_DIM,
    "open": C_CYAN,
    "starting": C_CYAN,
    "running": C_CYAN,
    "idle": C_DEFAULT,
    "stale": C_DIM,
    "queued": C_DIM,
    "paused": C_BLUE,
    "parked": C_MAGENTA,  # a job frozen in a queue; the queue resumes it
}

# Per-category colour for the Category column; categories not listed here
# draw in the row's base attribute. Kept in sync with the ANSI equivalent
# in sb-agents-helper.py (CATEGORY_COLORS there).
_DEFAULT_CATEGORY_COLORS = {
    "AIW": C_BLUE,
    "PR": C_MAGENTA,
    "C": C_BLACK_ON_WHITE,
}
CATEGORY_COLORS = dict(_DEFAULT_CATEGORY_COLORS)
CATEGORY_COLORS.update(_load_tag_colors())

# Pairs that carry their own background; bold is skipped for these because
# bold black renders as grey on many terminals and muddies the contrast.
BACKGROUND_PAIRS = {C_BLACK_ON_WHITE, C_SETUP}

_PASTE_SEQ = "<PASTE>"
_SGR_MOUSE_RE = re.compile(r"\[<(\d+);(\d+);(\d+)([Mm])")
_SGR_MOUSE_FULL_RE = re.compile(r"(?:\x1b)?(?:\[<\d+;\d+;\d+[Mm])(?:\x1b\[<\d+;\d+;\d+[Mm])*")

_BARE_KEY_SEQS = {
    "[A": curses.KEY_UP, "OA": curses.KEY_UP,
    "[B": curses.KEY_DOWN, "OB": curses.KEY_DOWN,
    "[C": curses.KEY_RIGHT, "OC": curses.KEY_RIGHT,
    "[D": curses.KEY_LEFT, "OD": curses.KEY_LEFT,
    "[H": curses.KEY_HOME, "OH": curses.KEY_HOME, "[1~": curses.KEY_HOME, "[7~": curses.KEY_HOME,
    "[F": curses.KEY_END, "OF": curses.KEY_END, "[4~": curses.KEY_END, "[8~": curses.KEY_END,
    "[3~": curses.KEY_DC,
    "[5~": curses.KEY_PPAGE, "[6~": curses.KEY_NPAGE,
}


def category_attr(cat):
    """curses attribute for a category chip, or None if it has no override."""
    cp = CATEGORY_COLORS.get(cat or "")
    if cp is None:
        return None
    attr = curses.color_pair(cp)
    if cp not in BACKGROUND_PAIRS:
        attr |= curses.A_BOLD
    return attr
