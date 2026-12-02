# Part of scripts/sb-agents-dash.py: skill discovery, fuzzy match, search and filter queries, action sorting.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Slash-command (skill) autocompletion ───────────────────────────────────


def _skill_name_from_md(path, fallback):
    """Frontmatter `name:` of a SKILL.md/command file, else fallback."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(2000)
    except OSError:
        return fallback
    if not head.startswith("---"):
        return fallback
    m = re.search(r"^name:\s*(\S+)\s*$", head, re.M)
    return m.group(1) if m else fallback


def _skill_info_from_md(path, fallback_name):
    """(name, argument_hint, description) from a SKILL.md/command frontmatter."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(2000)
    except OSError:
        return (fallback_name, "", "")
    if not head.startswith("---"):
        return (fallback_name, "", "")
    nm = re.search(r"^name:\s*(\S+)\s*$", head, re.M)
    name = nm.group(1) if nm else fallback_name
    hm = re.search(r'^argument-hint:\s*"?(.+?)"?\s*$', head, re.M)
    hint = hm.group(1).strip() if hm else ""
    dm = re.search(r"^description:\s*>?\s*\n((?:[ \t]+.+\n?)+)", head, re.M)
    if dm:
        desc = " ".join(dm.group(1).split())
    else:
        dm = re.search(r"^description:\s*(.+)$", head, re.M)
        desc = dm.group(1).strip() if dm else ""
    return (name, hint, desc)


def discover_skills(project_dir=None, home_dir=None):
    """
    Names usable after "/" in a prompt: project and user skills
    (.claude/skills/*/SKILL.md) and commands (.claude/commands/*.md), plus
    installed plugin skills/commands as "plugin:name". Sorted, de-duped;
    unreadable locations are skipped. The project is the current folder:
    `claude --bg` started there reads that folder's skills.
    """
    project_dir = Path(project_dir or os.getcwd())
    home_dir = Path(home_dir or Path.home())
    names = set()

    def add_dir(base):
        for md in glob.glob(str(base / "skills" / "*" / "SKILL.md")):
            names.add(_skill_name_from_md(md, Path(md).parent.name))
        for md in glob.glob(str(base / "commands" / "*.md")):
            names.add(_skill_name_from_md(md, Path(md).stem))

    add_dir(project_dir / ".claude")
    add_dir(home_dir / ".claude")

    installed = home_dir / ".claude" / "plugins" / "installed_plugins.json"
    try:
        with open(installed) as f:
            plugins = json.load(f).get("plugins", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        plugins = {}
    for key, entries in plugins.items():
        plugin = key.split("@", 1)[0]
        for entry in entries or []:
            base = Path(entry.get("installPath", ""))
            if not base.is_dir():
                continue
            for md in glob.glob(str(base / "skills" / "*" / "SKILL.md")):
                names.add(f"{plugin}:{Path(md).parent.name}")
            for md in glob.glob(str(base / "commands" / "*.md")):
                names.add(f"{plugin}:{Path(md).stem}")
    return sorted(n for n in names if n)


def discover_skill_hints(project_dir=None, home_dir=None):
    """Like discover_skills but returns {name: (argument_hint, description)}."""
    project_dir = Path(project_dir or os.getcwd())
    home_dir = Path(home_dir or Path.home())
    result = {}

    def add_dir(base, prefix=""):
        for md in glob.glob(str(base / "skills" / "*" / "SKILL.md")):
            name, hint, desc = _skill_info_from_md(md, Path(md).parent.name)
            result[prefix + name] = (hint, desc)
        for md in glob.glob(str(base / "commands" / "*.md")):
            name, hint, desc = _skill_info_from_md(md, Path(md).stem)
            result[prefix + name] = (hint, desc)

    add_dir(project_dir / ".claude")
    add_dir(home_dir / ".claude")

    installed = home_dir / ".claude" / "plugins" / "installed_plugins.json"
    try:
        with open(installed) as f:
            plugins = json.load(f).get("plugins", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        plugins = {}
    for key, entries in plugins.items():
        plugin = key.split("@", 1)[0]
        for entry in entries or []:
            base = Path(entry.get("installPath", ""))
            if not base.is_dir():
                continue
            add_dir(base, prefix=f"{plugin}:")
    return result


# Claude Code built-in slash commands offered next to skills in the new-job
# editor. name -> (argument_hint, description). Skills with the same name win.
BUILTIN_COMMANDS = {
    "usage": ("", "Show plan usage and rate-limit status"),
    "insights": ("", "Generate a report analysing your Claude Code sessions"),
    "plugins": ("", "Manage Claude Code plugins and marketplaces"),
    "cost": ("", "Show token usage and cost for the session"),
    "context": ("", "Show how much of the context window is used"),
    "mcp": ("", "Manage MCP server connections"),
    "doctor": ("", "Check the health of the Claude Code install"),
    "status": ("", "Show version, model, account and connectivity"),
    "model": ("[model]", "Set the AI model for the session"),
    "memory": ("", "Edit Claude memory files"),
    "compact": ("[instructions]", "Summarise the conversation to free context"),
    "review": ("[PR]", "Review a pull request"),
    "init": ("", "Create a CLAUDE.md for the project"),
}


def slash_token(buf, cur):
    """
    The slash-command being typed, or None. The buffer must start with
    "/" and the cursor must sit inside that first whitespace-free token.
    Returns the token text without the leading "/".
    """
    if not buf.startswith("/"):
        return None
    m = re.match(r"/(\S*)", buf)
    end = m.end()
    if cur < 1 or cur > end:
        return None
    return m.group(1)


def match_skills(skills, query, limit=16):
    """Prefix matches first, then substring matches; case-insensitive."""
    q = query.lower()
    prefix = [s_ for s_ in skills if s_.lower().startswith(q)]
    if q:
        contains = [
            s_ for s_ in skills
            if q in s_.lower() and not s_.lower().startswith(q)
        ]
    else:
        contains = []
    return (prefix + contains)[:limit]


# ── Pure data functions (testable via --render-json) ───────────────────────


def fuzzy_match(query, target):
    """Case-insensitive subsequence match."""
    if not query:
        return True
    q, t = query.lower(), target.lower()
    qi = 0
    for ch in t:
        if qi < len(q) and ch == q[qi]:
            qi += 1
    return qi == len(q)


def fuzzy_rank(query, target):
    """0 = a word of target starts with query, 1 = substring, 2 = subsequence only."""
    if not query:
        return 0
    q, t = query.lower(), target.lower()
    if any(w.startswith(q) for w in t.split()):
        return 0
    return 1 if q in t else 2


def filter_settings_items(sections, query):
    """Settings rows for `query`: every (section, item) in menu order when
    empty, else the fuzzy matches on "section label" ranked best-first."""
    entries = [(name, item) for name, items in sections for item in items]
    if not query.strip():
        return entries
    matched = [
        (e, f"{e[0]} {e[1][0]}") for e in entries
        if fuzzy_match(query, f"{e[0]} {e[1][0]}")
    ]
    matched.sort(key=lambda m: fuzzy_rank(query, m[1]))
    return [e for e, _ in matched]


def parse_search_terms(query):
    """Whitespace-split `query` into (include, exclude) term lists; a term
    written `-foo` excludes `foo`. A bare `-` is ignored so rows do not
    vanish while the user is still typing."""
    include, exclude = [], []
    for tok in query.split():
        if tok.startswith("-"):
            if len(tok) > 1:
                exclude.append(tok[1:])
        else:
            include.append(tok)
    return include, exclude


def search_matches(query, haystack, matcher=fuzzy_match):
    """True when every include term matches `haystack` via `matcher` and no
    exclude term appears in it. Exclusion is always a case-insensitive
    substring test — negating a fuzzy subsequence would wipe out nearly
    every row."""
    include, exclude = parse_search_terms(query)
    hay = haystack.lower()
    if any(term.lower() in hay for term in exclude):
        return False
    return all(matcher(term, haystack) for term in include)


def help_lines(sections, query="", width=None):
    """Flatten help sections into overlay lines; with a query keep only
    the rows whose section, key or description contains every term
    (`-word` excludes) and drop sections left empty."""
    lines = []
    for section, keys in sections:
        rows = [
            (key, desc) for key, desc in keys
            if not query or search_matches(
                query, f"{section} {key} {desc}",
                lambda term, hay: term.lower() in hay.lower(),
            )
        ]
        if not rows:
            continue
        lines.append(("section", section))
        for key, desc in rows:
            pieces = textwrap.wrap(desc, max(10, width - 27)) if width and desc else [desc]
            lines.append(("key", key, pieces[0] if pieces else ""))
            lines.extend(("key", "", piece) for piece in pieces[1:])
        lines.append(("blank",))
    if lines:
        lines.pop()
    return lines


def parse_filter_query(query):
    """
    Split the filter box into `prefix:value` tokens and free text:
    ({"pr": ["none"]}, "review") for "pr:none review". Values are listed
    per prefix so repeated tokens all have to match. A prefix with no
    value yet (mid-typing "pr:") is dropped rather than treated as text.
    """
    tokens = {}
    free = []
    for word in (query or "").split():
        prefix, sep, value = word.partition(":")
        if sep and prefix.lower() in FILTER_TOKEN_PREFIXES:
            if value:
                tokens.setdefault(prefix.lower(), []).append(value)
        else:
            free.append(word)
    return tokens, " ".join(free)


_PR_TOKEN_REPO_RE = re.compile(r"(?:([\w.-]+)/)?([\w.-]+)#(\d+)")
_PR_TOKEN_NUM_RE = re.compile(r"#?(\d+)")


def pr_lookup_by_url(prs_by_kind):
    """{url: pr} across every fetched PR list (first kind wins)."""
    out = {}
    for items in (prs_by_kind or {}).values():
        for p in items or []:
            out.setdefault(p.get("url", ""), p)
    return out


def job_matches_jira_token(value, keys):
    """
    Does a job linked to Jira `keys` satisfy one `jira:` filter value?
    none / any test for links; an exact key matches case-insensitively; a
    bare project (PROJ) matches that project's keys; anything else is a
    substring of any key.
    """
    v = (value or "").strip().lower()
    if v == "none":
        return not keys
    if v == "any":
        return bool(keys)
    if not v:
        return True
    lowered = [k.lower() for k in keys]
    if re.fullmatch(r"[a-z]{2,}-\d+", v):
        return v in lowered
    if not re.search(r"[\d-]", v):
        return any(k.split("-")[0] == v for k in lowered)
    return any(v in k for k in lowered)


def job_matches_pr_token(value, prs, abbrevs, pr_by_url=None):
    """
    Does a job whose linked PRs are `prs` satisfy one `pr:` filter value?
    none / any test for the presence of links; repo#N, owner/repo#N and
    the short label (MF#234) match one PR exactly; #N or N match the
    number in any repo; a bare label (MF) matches its repo; anything else
    is a case-insensitive substring of the url, label or PR title.
    """
    v = (value or "").strip().lower()
    if v == "none":
        return not prs
    if v == "any":
        return bool(prs)
    if not v:
        return True
    if not prs:
        return False
    pr_by_url = pr_by_url or {}
    repo_m = _PR_TOKEN_REPO_RE.fullmatch(v)
    num_m = None if repo_m else _PR_TOKEN_NUM_RE.fullmatch(v)
    # A value that is exactly a repo's short label ("mf") means that repo,
    # never a substring of other urls ("mf" in "mf-core").
    is_abbrev = v in {a.lower() for a in abbrevs.values()}
    for url in prs:
        um = PR_URL_RE.search(url)
        owner, repo, num = (
            (um.group(1).lower(), um.group(2).lower(), int(um.group(3)))
            if um else ("", "", None)
        )
        label = pr_short_label(url, abbrevs).lower()
        if repo_m:
            o, r, n = repo_m.groups()
            if int(n) != num or (o and o != owner):
                continue
            if r == repo or f"{r}#{n}" == label:
                return True
            continue
        if num_m:
            if int(num_m.group(1)) == num:
                return True
            continue
        if v == label or v == label.split("#")[0]:
            return True
        if is_abbrev:
            continue
        title = ((pr_by_url.get(url) or {}).get("title") or "").lower()
        if v in url.lower() or v in label or v in title:
            return True
    return False


GROUP_PICKER_SORTS = ("created", "name")

ACTION_MENU_SORTS = ("menu", "name", "key")

_HOTKEY_MODIFIERS = ("Ctrl-Alt-", "Ctrl-", "Alt-", "Shift-", "S-")


def hotkey_sort_key(key):
    """Order hotkeys by their base key so `g`, `G` and `Ctrl-G` sit together:
    single-character keys first (A→Z, lower before upper, unmodified before
    modified), then named keys (Enter, Space, ←) alphabetically."""
    first = key.split(" / ")[0].strip()
    mods = 0
    base = first
    changed = True
    while changed:
        changed = False
        for m in _HOTKEY_MODIFIERS:
            if base.startswith(m):
                base = base[len(m):]
                mods += 1
                changed = True
    single = len(base) == 1
    return (
        0 if single else 1, base.lower(),
        0 if base.islower() or not single else 1, mods, key,
    )


def sort_action_entries(entries, sort_mode):
    """Actions-menu entries in `sort_mode` order: "menu" = as built,
    "name" = label A→Z (case-insensitive), "key" = by hotkey_sort_key."""
    if sort_mode == "name":
        return sorted(entries, key=lambda e: e[0].lower())
    if sort_mode == "key":
        return sorted(entries, key=lambda e: hotkey_sort_key(e[1]))
    return list(entries)


def filter_sort_groups(groups, query, sort_mode, label_of=None):
    """Groups whose name (or `label_of(group)`) fuzzy-matches `query`
    (fuzzy_match), ordered by sort_mode: "created" = newest first (ISO
    string desc, ties by name), "name" = case-insensitive A→Z (ties by
    created desc)."""
    matches = [
        g for g in groups
        if fuzzy_match(query, label_of(g) if label_of else g["name"])
    ]
    if sort_mode == "name":
        matches.sort(key=lambda g: g.get("created", ""), reverse=True)
        matches.sort(key=lambda g: g["name"].lower())
        return matches
    matches.sort(key=lambda g: g["name"].lower())
    matches.sort(key=lambda g: g.get("created", ""), reverse=True)
    return matches
