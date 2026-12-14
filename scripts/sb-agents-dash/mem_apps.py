# Part of scripts/sb-agents-dash.py: the memory modal's Apps mode (app list, memory per app, mode switch).
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Memory modal modes ─────────────────────────────────────────────────────
# The memory modal (m) has two lists. "processes" groups every process by
# executable name. "apps" lists the applications macOS shows in Force Quit
# Applications, each with the memory of every process inside its bundle.

MEM_MODE_PROCESSES = "processes"
MEM_MODE_APPS = "apps"
MEM_MODES = (MEM_MODE_PROCESSES, MEM_MODE_APPS)
MEM_MODE_LABELS = {MEM_MODE_PROCESSES: "Processes", MEM_MODE_APPS: "Apps"}
MEM_MODE_PREF = "mem_modal_mode"
LSAPPINFO = "/usr/bin/lsappinfo"


def _load_mem_mode(prefs=None) -> str:
    """The list the memory modal opens on: the one it was last left on."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get(MEM_MODE_PREF)
    return stored if stored in MEM_MODES else MEM_MODE_PROCESSES


def _save_mem_mode(mode) -> None:
    try:
        prefs = _load_dash_prefs()
        prefs[MEM_MODE_PREF] = mode
        _save_dash_prefs(prefs)
    except OSError:
        pass


def mem_mode_segments(mode) -> list:
    """The Processes / Apps switch as [(text, mode, is_active)]. The open
    list is in brackets, so it is told apart without reverse video; every
    text keeps its width when the switch flips."""
    return [
        (f"[{MEM_MODE_LABELS[m]}]" if m == mode else f" {MEM_MODE_LABELS[m]} ",
         m, m == mode)
        for m in MEM_MODES
    ]


def fit_hint(parts, width, sep="  ") -> str:
    """A hint line from [(text, rank)] in display order, `sep` (two spaces)
    apart. Parts are left out, highest rank first, until the line fits
    `width`."""
    parts = list(parts)
    while parts:
        line = " " + sep.join(text for text, _ in parts)
        if display_width(line) <= width:
            return line
        parts.remove(max(parts, key=lambda p: p[1]))
    return ""


# ── The app list ───────────────────────────────────────────────────────────

_LSAPP_HEAD = re.compile(r'^\s*\d+\)\s+"(.*)"\s+ASN:')
_LSAPP_BUNDLE = re.compile(r'^\s*bundle path="(.*)"\s*$')
_LSAPP_PID = re.compile(r'^\s*pid = (\d+)\b.*?\btype="([^"]*)"')


def parse_lsappinfo(text) -> list:
    """`lsappinfo list` output as [{name, pid, type, bundle}], in its order.
    `type` is Foreground (has a Dock icon), UIElement or BackgroundOnly."""
    apps = []
    cur = None
    for line in text.splitlines():
        m = _LSAPP_HEAD.match(line)
        if m:
            cur = {"name": m.group(1), "pid": 0, "type": "", "bundle": ""}
            apps.append(cur)
            continue
        if cur is None:
            continue
        m = _LSAPP_BUNDLE.match(line)
        if m:
            cur["bundle"] = m.group(1)
            continue
        m = _LSAPP_PID.match(line)
        if m:
            cur["pid"] = int(m.group(1))
            cur["type"] = m.group(2)
    return [a for a in apps if a["pid"]]


def running_apps(run=None):
    """The apps Force Quit Applications lists (macOS, from lsappinfo), as
    parse_lsappinfo entries. None when that cannot be read: not macOS, no
    lsappinfo, or no app in its answer."""
    if sys.platform != "darwin":
        return None
    try:
        out = (run or subprocess.run)(
            [LSAPPINFO, "list"], capture_output=True, timeout=2,
            encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    apps = [a for a in parse_lsappinfo(out.stdout) if a["type"] == "Foreground"]
    return apps or None


def app_bundle(path) -> str:
    """The outermost .app folder of a path, '' when it has none."""
    if path.endswith(".app"):
        path += "/"
    i = path.find(".app/")
    return path[:i + 4] if i > 0 else ""


def _app_name(bundle) -> str:
    name = os.path.basename(bundle)
    return name[:-4] if name.endswith(".app") else name


def apps_from_processes(procs) -> list:
    """The app list worked out from process paths, for when lsappinfo gives
    none. An app is a .app bundle whose own executable
    (<bundle>/Contents/MacOS/<name>) is running. Bundles under a Library
    folder are system and helper agents, not apps; Finder is the one kept."""
    found = {}
    for proc in procs:
        path = proc.get("path") or ""
        bundle = app_bundle(path)
        if not bundle:
            continue
        if not re.fullmatch(r"Contents/MacOS/[^/]+", path[len(bundle) + 1:]):
            continue
        if "/Library/" in bundle and os.path.basename(bundle) != "Finder.app":
            continue
        found.setdefault(bundle, []).append(proc)
    apps = []
    for bundle, mains in found.items():
        name = _app_name(bundle)
        # A bundle with several executables: the one named like the app,
        # else the oldest.
        main = min(mains, key=lambda p: (p["name"] != name, p["pid"]))
        apps.append({
            "name": name, "pid": main["pid"], "type": "Foreground",
            "bundle": bundle,
        })
    return apps


def app_mem_groups(procs, apps) -> list:
    """One group per app, largest first, shaped like _group_mem_processes
    groups plus `app` (True), `bundle` and `pids` (the app's own process
    or processes; `children` also holds its helpers).

    A process belongs to the app whose bundle its executable is in, the
    innermost one when bundles nest. Two entries with one bundle (the app
    opened twice) are one group.
    """
    groups = {}
    for app in apps:
        bundle = app.get("bundle") or ""
        key = bundle or f"pid:{app['pid']}"
        if key not in groups:
            groups[key] = {
                "name": app.get("name") or _app_name(bundle) or f"pid {app['pid']}",
                "bundle": bundle, "pids": [], "app": True,
                "total_rss": 0, "count": 0, "children": [],
            }
        groups[key]["pids"].append(app["pid"])
    by_pid = {pid: g for g in groups.values() for pid in g["pids"]}
    bundles = sorted(
        (g["bundle"] for g in groups.values() if g["bundle"]),
        key=len, reverse=True,
    )
    for proc in procs:
        group = by_pid.get(proc["pid"])
        if group is None:
            path = proc.get("path") or ""
            for bundle in bundles:
                if path == bundle or path.startswith(bundle + "/"):
                    group = groups[bundle]
                    break
        if group is None:
            continue
        group["total_rss"] += proc["rss"]
        group["count"] += 1
        group["children"].append(proc)
    result = [g for g in groups.values() if g["count"]]
    # Rows are told apart by name: two apps with one name get their folder.
    names = Counter(g["name"] for g in result)
    for g in result:
        if names[g["name"]] > 1:
            where = os.path.dirname(g["bundle"]) or f"pid {g['pids'][0]}"
            g["name"] = f"{g['name']} ({where})"
    result.sort(key=lambda g: g["total_rss"], reverse=True)
    for g in result:
        g["children"].sort(key=lambda c: c["rss"], reverse=True)
    return result


def top_mem_apps(procs, apps=None) -> list:
    """App groups for the memory modal: `apps` from running_apps(), or the
    list worked out from the processes when that is None."""
    if apps is None:
        apps = apps_from_processes(procs)
    return app_mem_groups(procs, apps)


def mem_ancestors(procs, pid) -> set:
    """`pid` and every process above it, from a _read_mem_processes list."""
    parents = {p["pid"]: p.get("ppid", 0) for p in procs}
    seen = set()
    while pid and pid not in seen:
        seen.add(pid)
        pid = parents.get(pid, 0)
    return seen
