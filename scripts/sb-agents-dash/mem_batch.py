# Part of scripts/sb-agents-dash.py: memory modal multi-select helpers.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── Multi-select for the memory modal ─────────────────────────────────────

MEM_SEL_MARK = "✓"


def _mem_sel_key(row):
    """Selection key for a memory modal row, or None if not selectable."""
    rtype = row[0]
    if rtype == "group":
        return ("group", row[1]["name"])
    if rtype == "child_head":
        return ("child", row[1]["pid"])
    if rtype == ROW_TAB:
        return ("tab", row[3]["bundle"], row[2]["id"], row[1]["id"])
    if rtype == ROW_TAB_WINDOW:
        return ("win", row[2]["bundle"], row[1]["id"])
    return None


def _mem_sel_line(line):
    """A line with the first space replaced by the selection mark."""
    return MEM_SEL_MARK + line[1:]


def _mem_batch_plan(vis, selected):
    """Categorize selected items for batch kill.

    Returns (tab_list, apps, groups, procs):
    - tab_list: [(bundle, win_id, [tab_ids], [titles])]
    - apps:     [(group_dict, [target_children])]
    - groups:   [(group_dict, [children])]
    - procs:    [child_dict]

    Children of a selected group and tabs of a selected window are
    deduplicated.
    """
    sel_group_names = set()
    sel_win_keys = set()
    for row in vis:
        sk = _mem_sel_key(row)
        if sk is None or sk not in selected:
            continue
        if sk[0] == "group":
            sel_group_names.add(sk[1])
        elif sk[0] == "win":
            sel_win_keys.add((sk[1], sk[2]))

    child_to_group = {}
    cur_group_name = None
    for row in vis:
        if row[0] == "group":
            cur_group_name = row[1]["name"]
        elif row[0] == "child_head" and cur_group_name:
            child_to_group[row[1]["pid"]] = cur_group_name

    tabs = {}
    app_list = []
    group_list = []
    proc_list = []

    for row in vis:
        sk = _mem_sel_key(row)
        if sk is None or sk not in selected:
            continue
        if row[0] == ROW_TAB:
            tab_obj, win_obj, ctx = row[1], row[2], row[3]
            wkey = (ctx["bundle"], win_obj["id"])
            if wkey in sel_win_keys:
                continue
            entry = tabs.setdefault(wkey, (set(), []))
            if tab_obj["id"] not in entry[0]:
                entry[0].add(tab_obj["id"])
                entry[1].append(chrome_tab_title(tab_obj))
        elif row[0] == ROW_TAB_WINDOW:
            win_obj, ctx = row[1], row[2]
            wkey = (ctx["bundle"], win_obj["id"])
            entry = tabs.setdefault(wkey, (set(), []))
            for t in win_obj["tabs"]:
                if t["id"] not in entry[0]:
                    entry[0].add(t["id"])
                    entry[1].append(chrome_tab_title(t))
        elif row[0] == "group":
            g = row[1]
            if g.get("app"):
                targets = (
                    [c for c in g["children"] if c["pid"] in g["pids"]]
                    or g["children"]
                )
                app_list.append((g, targets))
            else:
                group_list.append((g, g["children"]))
        elif row[0] == "child_head":
            child = row[1]
            parent = child_to_group.get(child["pid"])
            if parent and parent in sel_group_names:
                continue
            proc_list.append(child)

    tab_result = [
        (bw[0], bw[1], list(ids), titles)
        for bw, (ids, titles) in tabs.items()
    ]
    return tab_result, app_list, group_list, proc_list


def _mem_batch_confirm(tab_list, app_list, group_list, proc_list,
                       is_force, apps_mode, own_tree, sel_count):
    """Build the confirmation title and items for a batch kill."""
    total_tabs = sum(len(ids) for _, _, ids, _ in tab_list)
    action = ("Force quit" if is_force else "Quit") if apps_mode else (
        "Force kill" if is_force else "Kill"
    )
    title = f"{action} {sel_count} selected item{'s' if sel_count != 1 else ''}?"

    items = []
    if total_tabs:
        items.append(
            f"── {total_tabs} Chrome tab{'s' if total_tabs != 1 else ''} ──"
        )
        for _, _, _, titles in tab_list:
            items.extend(f"  {t}" for t in titles)
    if app_list:
        n = len(app_list)
        items.append(f"── {n} application{'s' if n != 1 else ''} ──")
        for g, targets in app_list:
            others = g["count"] - len(targets)
            line = f"  {g['name']}"
            if others:
                s = "s" if others != 1 else ""
                v = "end" if others != 1 else "ends"
                line += f" ({others} helper{s} {v} with it)"
            items.append(line)
            if any(c["pid"] in own_tree for c in g["children"]):
                items.append("  ⚠ This dashboard runs inside it")
    if group_list:
        n = len(group_list)
        items.append(f"── {n} process group{'s' if n != 1 else ''} ──")
        for g, children in group_list:
            s = "es" if len(children) != 1 else ""
            items.append(f"  {g['name']} ({len(children)} process{s})")
    if proc_list:
        n = len(proc_list)
        items.append(f"── {n} process{'es' if n != 1 else ''} ──")
        for c in proc_list:
            items.append(
                f"  PID {c['pid']}  {_fmt_bytes(c['rss']):>7}  {c['name']}"
            )
    if not is_force and app_list:
        items.append("Applications: sent as SIGTERM")
    return title, items
