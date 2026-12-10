# Part of scripts/sb-agents-dash.py: chain and job-group rows, nested chains, transcripts, section and PR-group rows.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

def _cluster_chains(enriched):
    """
    Split enriched jobs into chain clusters (keyed by chain name, steps
    sorted by step number) and a standalone list, preserving `enriched`'s
    relative order in both.
    """
    match_chain = _helper.match_chain
    clusters = OrderedDict()
    standalone = []

    for e in enriched:
        m = match_chain(e["name"])
        if m:
            chain_name = m.group(1).strip()
            step_num = int(m.group(2))
            total = int(m.group(3))
            clusters.setdefault(chain_name, {
                "name": chain_name, "steps": [], "total": total,
            })
            clusters[chain_name]["steps"].append(
                {**e, "_step_num": step_num}
            )
            clusters[chain_name]["total"] = max(
                clusters[chain_name]["total"], total
            )
        else:
            standalone.append(e)

    for cl in clusters.values():
        cl["steps"].sort(key=lambda s: s["_step_num"])

    return clusters, standalone


def _pending_chain_step(cname, step_num, total, step_name, model="", effort=""):
    """Synthetic enriched-job entry for a chain step not yet launched."""
    return {
        "id": f"chain_pending:{cname}:{step_num}",
        "name": f"{cname} [{step_num}/{total}] {step_name}",
        "full_name": f"{cname} [{step_num}/{total}] {step_name}",
        "state": "queued",
        "raw_state": "queued",
        "date_display": "",
        "age": "",
        "run": "",
        "run_secs": None,
        "mem": "",
        "mem_kb": None,
        "category": "",
        "pinned": False,
        "current": False,
        "active": False,
        "done": False,
        "created": "",
        "updated": "",
        "intent": "",
        "activity": "",
        "bg_active": 0,
        "last_output": None,
        "opened_at": "",
        "opened_display": "",
        "tags": [],
        "session_id": "",
        "cwd": "",
        "backend": "claude",
        "pid": None,
        "alive": None,
        "paused": False,
        "model": model,
        "effort": effort,
        "prs": [],
        "prs_text": "",
        "pr_sources": {},
        "group_name": "",
        "_step_num": step_num,
        "_pending": True,
    }


def _augment_chain_pending(cl, pending_names):
    """Add synthetic pending entries for chain steps not yet launched.

    Returns ``cl["steps"]`` unchanged when the chain is complete (every step
    in a terminal state) or has all its steps already. When steps are
    missing and the chain is still running, synthetic entries with
    ``state="queued"`` are appended in step-number order.

    ``pending_names`` maps chain name to ``{"names": [...], "metadata":
    [{model, effort}, ...]}`` or just a list of names for backwards compat."""
    steps = cl["steps"]
    total = cl["total"]
    if len(steps) >= total:
        return steps
    if not steps or all(s["state"] in TERMINAL_STATES for s in steps):
        return steps
    existing = {s["_step_num"] for s in steps}
    cname = cl["name"]
    info = pending_names.get(cname)
    if isinstance(info, dict):
        names = info.get("names") or []
        metadata = info.get("metadata") or []
    else:
        names = info or []
        metadata = []
    pending = []
    for n in range(1, total + 1):
        if n not in existing:
            sname = names[n - 1] if n <= len(names) else f"step-{n}"
            meta = metadata[n - 1] if n <= len(metadata) else {}
            pending.append(_pending_chain_step(
                cname, n, total, sname,
                model=meta.get("model") or "",
                effort=meta.get("effort") or "",
            ))
    return list(steps) + pending


def _chain_header_row(cname, cl, expanded_chains, pending_chain_names=None):
    all_steps = _augment_chain_pending(cl, pending_chain_names or {})
    return _chain_header_for_steps(
        cname, all_steps, cl["total"], cname in expanded_chains,
    )


def _chain_header_for_steps(cname, all_steps, total, expanded):
    """A chain header row over `all_steps` (launched steps and pending
    entries), which it keeps under "_all_steps" for the caller to pop."""
    real_steps = [s for s in all_steps if not s.get("_pending")]
    counts = Counter(s["state"] for s in all_steps)
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    dates = [s["created"] for s in real_steps if s["created"]]
    updates = [s["updated"] for s in real_steps if s["updated"]]

    return {
        "kind": ROW_CHAIN_HEADER,
        "id": f"chain:{cname}",
        "name": cname,
        "state": summary,
        "date_display": _helper.format_date(min(dates)) if dates else "",
        "age": _helper.format_age(max(updates)) if updates else "",
        "run": _helper.format_duration_short(
            sum(s["run_secs"] for s in real_steps if s.get("run_secs")) or None
        ),
        "mem": format_mem_short(
            sum(s["mem_kb"] for s in real_steps if s.get("mem_kb"))
            or None
        ),
        "category": real_steps[0]["category"] if real_steps else "",
        "active": any(s.get("active") for s in real_steps),
        "current": any(s.get("current") for s in real_steps),
        "pinned": any(s["pinned"] for s in real_steps),
        "done": bool(all_steps) and all(s.get("done") for s in all_steps),
        "all_done": all(s["state"] in TERMINAL_STATES for s in all_steps),
        "selectable": True,
        "indent": 0,
        "expanded": expanded,
        "step_count": len(all_steps),
        "total": total,
        "summary": summary,
        "step_ids": [s["id"] for s in real_steps],
        "pending_count": sum(1 for s in all_steps if s.get("_pending")),
        "_all_steps": all_steps,
    }


def _chain_header_text(row):
    """
    Chain header descriptor text, flagging hidden steps when collapsed.
    Complete chains (every step in a terminal state) get a ✅ right after
    the chain glyph, before the name.
    """
    check = "✅ " if row.get("all_done") else ""
    text = (
        f"{check}{row['name']} "
        f"({row['step_count']}/{row['total']} steps: "
        f"{row['summary']})"
    )
    if not row.get("expanded"):
        n = row["step_count"]
        text += f" — {n} step{'s' if n != 1 else ''} hidden"
    return text


CHAIN_PENDING_PREFIX = "chain_pending:"


def _pop_all_steps(header):
    """Remove and return _all_steps from a chain header row."""
    return header.pop("_all_steps", header.get("steps", []))


def rename_chain_step(name, new_chain):
    """
    Rewrite the chain-title part of a step name, keeping the step marker
    and the rest: "Old [2/5] Step 2: x" -> "New [2/5] Step 2: x". A name
    that isn't a chain step comes back unchanged.
    """
    m = _helper.match_chain(name)
    if not m:
        return name
    return new_chain + name[m.end(1):]


def _member_rows(members, expanded_chains, children=(), expanded_groups=(),
                 indent=1, pending_chain_names=None):
    """Rows under an expanded group header: plain members at `indent`; a
    chain's steps stay together under a nested chain header (at `indent`,
    steps one deeper when that chain is expanded), placed where the chain's
    first-sorted step fell. A child group's header lands where its first
    member fell, followed by its own rows."""
    child_of = {}
    for c, cids in children:
        for i in cids:
            child_of[i] = (c, cids)
    direct = [m for m in members if m["id"] not in child_of]
    clusters, _ = _cluster_chains(direct)
    emitted = set()
    emitted_children = set()
    rows = []
    for m in members:
        if m["id"] in child_of:
            c, cids = child_of[m["id"]]
            if c["id"] in emitted_children:
                continue
            emitted_children.add(c["id"])
            child_header = _jobgroup_header_row(
                c, [x for x in members if x["id"] in cids],
                expanded_groups, expanded_chains, indent=indent,
            )
            rows.extend(_jobgroup_rows(child_header))
            continue
        match = _helper.match_chain(m["name"])
        if not match:
            rows.append(_make_job_row(m, kind=ROW_JOBGROUP_MEMBER, indent=indent))
            continue
        cname = match.group(1).strip()
        if cname in emitted:
            continue
        emitted.add(cname)
        header = _chain_header_row(cname, clusters[cname], expanded_chains,
                                   pending_chain_names=pending_chain_names)
        all_steps = _pop_all_steps(header)
        header["indent"] = indent
        rows.append(header)
        if header["expanded"] and all_steps:
            rows.extend(
                _make_job_row(s, kind=ROW_CHAIN_STEP, indent=indent + 1)
                for s in all_steps
            )
            rows.append(block_end_row(header))
    return rows


def _jobgroup_header_row(group, members, expanded_groups, expanded_chains=(),
                         children=(), indent=0, pending_chain_names=None):
    counts = Counter(m["state"] for m in members)
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    updates = [m["updated"] for m in members if m["updated"]]
    created = group.get("created", "")
    expanded = group["id"] in expanded_groups

    return {
        "kind": ROW_JOBGROUP_HEADER,
        "id": f"jobgroup:{group['id']}",
        "group_id": group["id"],
        "name": group["name"],
        "state": summary,
        "date_display": _helper.format_date(created) if created else "",
        "age": _helper.format_age(max(updates)) if updates else "",
        "run": _helper.format_duration_short(
            sum(m["run_secs"] for m in members if m.get("run_secs")) or None
        ),
        "mem": format_mem_short(
            sum(m["mem_kb"] for m in members if m.get("mem_kb")) or None
        ),
        "category": "",
        "active": bool(group.get("active")) or any(m.get("active") for m in members),
        "current": bool(group.get("current")),
        "pinned": bool(group.get("pinned")),
        "done": bool(members) and all(m.get("done") for m in members),
        "all_done": all(m["state"] in TERMINAL_STATES for m in members),
        "selectable": True,
        "indent": indent,
        "parent_id": group.get("parent") or "",
        "child_ids": [c["id"] for c, _ in children],
        "expanded": expanded,
        "member_count": len(members),
        "member_ids": [m["id"] for m in members],
        "summary": summary,
        "created": created,
        "member_rows": (
            _member_rows(members, expanded_chains, children, expanded_groups,
                         indent + 1, pending_chain_names=pending_chain_names)
            if expanded else []
        ),
    }


def _jobgroup_header_text(row):
    check = "✅ " if row.get("all_done") else ""
    n = row["member_count"]
    if row.get("pr_url"):
        text = f"{check}{row['name']}  [{n} job{'s' if n != 1 else ''}]"
    else:
        text = f"{check}{row['name']} ({n} job{'s' if n != 1 else ''}: {row['summary']})"
    if not row.get("expanded"):
        text += f" — {n} hidden"
    return text


def _member_tier(e):
    """A member's own tier; group_current hoists the header, not its members."""
    return 3 if e["active"] else 2 if e["current"] else 1 if e["pinned"] else 0


def _group_flag_tier(rec):
    return (
        3 if rec.get("active")
        else 2 if rec.get("current")
        else 1 if rec.get("pinned") else 0
    )


def _hoist_attention_members(members, subgroup_tier=None):
    """Within each tier (current > pinned > rest), members needing attention
    come first: blocked, working, idle, open, then the rest. A member of a
    flagged subgroup sorts at the subgroup's tier when that is higher, so the
    child header (placed at its first member) hoists with it."""
    subgroup_tier = subgroup_tier or {}
    return sorted(
        members,
        key=lambda e: (
            -max(_member_tier(e), subgroup_tier.get(e["id"], 0)),
            attention_rank(e["state"]),
        ),
    )


def _jobgroup_ownership(enriched, groups):
    """[(group, owned job ids)] in `groups` order: which group owns which
    job. A job listed in several groups belongs to the first one only; a
    chain (by the step names in `enriched`) belongs wholly to the first group
    holding any of its steps. `_fold_jobgroups` and `_nested_chain_parents`
    both use it, so they always agree."""
    chain_of = {}
    by_chain = {}
    for e in enriched:
        m = _helper.match_chain(e["name"])
        if m:
            cname = m.group(1).strip()
            chain_of[e["id"]] = cname
            by_chain.setdefault(cname, []).append(e["id"])

    claimed = set()
    owned = []
    for g in groups or []:
        ids = set()
        for j in g["jobs"]:
            if j in claimed:
                continue
            ids.add(j)
            ids.update(by_chain.get(chain_of.get(j), ()))
        ids -= claimed
        claimed |= ids
        owned.append((g, ids))
    return owned


def _fold_jobgroups(enriched, groups, expanded_groups, expanded_chains=(),
                    hoist_attention=True, pending_chain_names=None):
    """
    Return (ungrouped_enriched, header_at) where header_at maps the id of
    each group's first (highest-sorted) member present in `enriched` to the
    group's header row, with its member rows attached under "member_rows".
    A job listed in several groups belongs to the first one only; a chain
    belongs wholly to the first group holding any of its steps.
    """
    owned = _jobgroup_ownership(enriched, groups)

    present = {e["id"] for e in enriched}
    group_ids = {g["id"] for g, _ in owned}
    children = {}
    for g, ids in owned:
        parent = g.get("parent")
        if parent and parent in group_ids and parent != g["id"]:
            children.setdefault(parent, []).append((g, ids))

    header_at = {}
    grouped_ids = set()
    for g, ids in owned:
        parent = g.get("parent")
        if parent and parent in group_ids and parent != g["id"]:
            continue
        kids = [
            (c, cids & present) for c, cids in children.get(g["id"], [])
            if cids & present
        ]
        all_ids = set(ids)
        for _, cids in kids:
            all_ids |= cids
        members = [e for e in enriched if e["id"] in all_ids]
        if not members:
            continue
        grouped_ids.update(all_ids)
        first_id = members[0]["id"]
        if hoist_attention:
            subgroup_tier = {
                jid: _group_flag_tier(c) for c, cids in kids for jid in cids
            }
            members = _hoist_attention_members(members, subgroup_tier)
        header_at[first_id] = _jobgroup_header_row(
            g, members, expanded_groups, expanded_chains, children=kids,
            pending_chain_names=pending_chain_names,
        )
    ungrouped = [e for e in enriched if e["id"] not in grouped_ids]
    return ungrouped, header_at


def _jobgroup_rows(header):
    """Header followed by its member rows; detaches member_rows from the header."""
    members = header.pop("member_rows")
    return [header, *members]


def _build_chain_rows(enriched, expanded_chains, groups=None, expanded_groups=None,
                      hoist_attention=True, pending_chain_names=None):
    enriched, header_at = _fold_jobgroups(
        enriched, groups, expanded_groups or set(), expanded_chains,
        hoist_attention, pending_chain_names=pending_chain_names,
    )
    clusters, standalone = _cluster_chains(enriched)

    rows = []
    for header in header_at.values():
        rows.extend(_jobgroup_rows(header))
    for cname, cl in clusters.items():
        header = _chain_header_row(cname, cl, expanded_chains,
                                   pending_chain_names=pending_chain_names)
        all_steps = _pop_all_steps(header)
        rows.append(header)
        if header["expanded"] and all_steps:
            for step in all_steps:
                rows.append(_make_job_row(
                    step, kind=ROW_CHAIN_STEP, indent=1
                ))
            rows.append(block_end_row(header))

    for e in standalone:
        rows.append(_make_job_row(e))
    return rows


def _build_none_rows(enriched, expanded_chains, groups=None, expanded_groups=None,
                     hoist_attention=True, pending_chain_names=None):
    """
    Default ("none" grouping) rows: preserves the sorted job order, but
    collapses each chain's steps into a single accordion header shown at
    the position of that chain's first (highest-sorted) step. Job groups
    fold the same way, ahead of chain clustering.
    """
    ungrouped, header_at = _fold_jobgroups(
        enriched, groups, expanded_groups or set(), expanded_chains,
        hoist_attention, pending_chain_names=pending_chain_names,
    )
    clusters, _ = _cluster_chains(ungrouped)
    ungrouped_ids = {e["id"] for e in ungrouped}
    match_chain = _helper.match_chain
    emitted = set()

    rows = []
    for e in enriched:
        if e["id"] in header_at:
            rows.extend(_jobgroup_rows(header_at[e["id"]]))
            continue
        if e["id"] not in ungrouped_ids:
            continue
        m = match_chain(e["name"])
        if not m:
            rows.append(_make_job_row(e))
            continue
        cname = m.group(1).strip()
        if cname in emitted:
            continue
        emitted.add(cname)
        cl = clusters[cname]
        header = _chain_header_row(cname, cl, expanded_chains,
                                   pending_chain_names=pending_chain_names)
        all_steps = _pop_all_steps(header)
        rows.append(header)
        if header["expanded"] and all_steps:
            for step in all_steps:
                rows.append(_make_job_row(
                    step, kind=ROW_CHAIN_STEP, indent=1
                ))
            rows.append(block_end_row(header))

    if enriched and enriched[0].get("_flat"):
        # Prioritize is off: a flat list, no lines between tiers.
        return rows
    return _insert_tier_separators(rows)


# Grouping modes where a chain launched from a job shows under that job.
NESTED_CHAIN_GROUP_MODES = ("none", "chain")
# Flash for < / > on a nested chain header: it follows its parent job.
NESTED_CHAIN_MOVE_MSG = "A nested chain stays under the job that launched it"


def _nested_chain_parents(enriched, groups=None):
    """{chain name: parent job id} for each chain in `enriched` that nests
    under the job that launched it. The parent is the `launched_by` of the
    newest linked step (ties: higher step number); it must be a job in
    `enriched` that is not itself a chain step. With `groups` (folded job
    groups), a chain owned by a group other than the parent's owning group
    stays where it is: an explicit group wins."""
    clusters, _ = _cluster_chains(enriched)
    if not clusters:
        return {}
    by_id = {e["id"]: e for e in enriched}
    owner = None
    if groups is not None:
        owner = {}
        for g, ids in _jobgroup_ownership(enriched, groups):
            for jid in ids:
                owner.setdefault(jid, g["id"])
    parents = {}
    for cname, cl in clusters.items():
        linked = [s for s in cl["steps"] if s.get("launched_by")]
        if not linked:
            continue
        newest = max(
            linked, key=lambda s: (s.get("created") or "", s["_step_num"])
        )
        pid = newest["launched_by"]
        parent = by_id.get(pid)
        if parent is None or _helper.match_chain(parent["name"]):
            continue
        if owner is not None:
            parent_group = owner.get(pid)
            if any(owner.get(s["id"]) not in (None, parent_group)
                   for s in cl["steps"]):
                continue
        parents[cname] = pid
    return parents


def _split_nested_chains(enriched, parents):
    """(remaining, nested): `enriched` without the steps of the chains in
    `parents` (order kept), and {parent id: [chain cluster, ...]} in the
    order the chains first appear in `enriched`."""
    if not parents:
        return enriched, {}
    clusters, _ = _cluster_chains(enriched)
    match_chain = _helper.match_chain
    remaining = []
    nested = {}
    placed = set()
    for e in enriched:
        m = match_chain(e["name"])
        cname = m.group(1).strip() if m else None
        if cname is None or cname not in parents:
            remaining.append(e)
            continue
        if cname not in placed:
            placed.add(cname)
            nested.setdefault(parents[cname], []).append(clusters[cname])
    return remaining, nested


def _attach_nested_chains(rows, nested, expanded_chains,
                          pending_chain_names=None):
    """Insert each nested chain right after its parent's row (the first
    ROW_JOB / ROW_JOBGROUP_MEMBER row with that id): the header at the
    parent's level, its steps one deeper when the chain is expanded, then
    the row that closes its block. Every inserted row carries
    `nested_under` = the parent's id. A parent that is not in `rows` (folded
    away) takes its chains with it."""
    if not nested:
        return rows
    out = []
    attached = set()
    for row in rows:
        out.append(row)
        pid = row.get("id")
        if (row["kind"] not in (ROW_JOB, ROW_JOBGROUP_MEMBER)
                or pid not in nested or pid in attached):
            continue
        attached.add(pid)
        base = row.get("indent") or 0
        for cl in nested[pid]:
            header = _chain_header_row(cl["name"], cl, expanded_chains,
                                       pending_chain_names=pending_chain_names)
            all_steps = _pop_all_steps(header)
            header["indent"] = base
            header["nested_under"] = pid
            out.append(header)
            if not header["expanded"] or not all_steps:
                continue
            for step in all_steps:
                step_row = _make_job_row(step, kind=ROW_CHAIN_STEP, indent=base + 1)
                step_row["nested_under"] = pid
                out.append(step_row)
            out.append(block_end_row(header, nested_under=pid))
    return out


def find_transcript(session_id):
    """Locate a session's transcript JSONL under ~/.claude/projects/."""
    if not session_id:
        return None
    matches = glob.glob(os.path.expanduser(
        f"~/.claude/projects/*/{session_id}.jsonl"
    ))
    return matches[0] if matches else None


def parse_transcript(path):
    """
    Parse a session transcript JSONL into display segments.

    Returns a list of (kind, text) tuples where kind is:
    - "user" / "assistant" — message text blocks;
    - "tool" — a one-line tool-call summary (name + first-line hint).
    Tool results, thinking blocks, meta records, and unparseable lines
    are skipped.
    """
    segments = []
    try:
        with open(path) as f:
            for raw in f:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    rec = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if rec.get("isMeta"):
                    continue
                rtype = rec.get("type")
                content = (rec.get("message") or {}).get("content")
                if rtype == "user":
                    texts = []
                    if isinstance(content, str):
                        texts = [content]
                    elif isinstance(content, list):
                        texts = [
                            b.get("text") or "" for b in content
                            if isinstance(b, dict) and b.get("type") == "text"
                        ]
                    for text in texts:
                        text = text.strip()
                        if not text:
                            continue
                        # Slash-command records: condense to a dim one-liner;
                        # drop their captured stdout entirely.
                        if text.startswith("<command-name>"):
                            cmd = text.split("</command-name>")[0]
                            cmd = cmd.replace("<command-name>", "").strip()
                            segments.append(("tool", f"⚙ {cmd}"))
                        elif text.startswith("<local-command-stdout>"):
                            continue
                        else:
                            segments.append(("user", text))
                elif rtype == "assistant" and isinstance(content, list):
                    for block in content:
                        if not isinstance(block, dict):
                            continue
                        btype = block.get("type")
                        if btype == "text":
                            if (block.get("text") or "").strip():
                                segments.append(
                                    ("assistant", block["text"].strip())
                                )
                        elif btype == "tool_use":
                            inp = block.get("input") or {}
                            hint = str(
                                inp.get("description")
                                or inp.get("command")
                                or inp.get("file_path")
                                or inp.get("prompt")
                                or ""
                            ).split("\n")[0][:80]
                            segments.append((
                                "tool",
                                f"⚙ {block.get('name', '?')}  {hint}".rstrip()
                            ))
    except OSError:
        return []
    return segments


def wrap_transcript(segments, width):
    """
    Flatten parsed segments into (text, style) lines wrapped to width.
    Styles: user_hdr, asst_hdr, tool, body.
    """
    lines = []
    wrap_w = max(20, width - 4)
    for kind, text in segments:
        if kind == "tool":
            lines.append(("  " + text[:wrap_w], "tool"))
            continue
        lines.append((
            "❯ You" if kind == "user" else "● Claude",
            "user_hdr" if kind == "user" else "asst_hdr",
        ))
        for para in text.split("\n"):
            if not para.strip():
                lines.append(("", "body"))
                continue
            for seg in textwrap.wrap(para, wrap_w) or [""]:
                lines.append(("  " + seg, "body"))
        lines.append(("", "body"))
    return lines


def _file_stamp(path):
    """(mtime, size) change stamp for a file, or None if unreadable."""
    if not path:
        return None
    try:
        st = os.stat(path)
        return (st.st_mtime, st.st_size)
    except OSError:
        return None


def _build_grouped_rows(enriched, group_mode, groups=None, expanded_groups=None,
                        collapsed_sections=None, expanded_chains=(),
                        hoist_attention=True, pending_chain_names=None):
    collapsed_sections = collapsed_sections or set()
    if group_mode == "category":
        key_fn = lambda e: e["category"] or "(uncategorized)"
    elif group_mode == "date":
        key_fn = lambda e: _helper.format_day(e["created"]) or NO_DATE_SECTION
    else:
        key_fn = lambda e: state_section(e["state"])

    # status view lists jobs by their own state; a collection header would hide mixed states
    if group_mode == "state":
        ungrouped, header_at = enriched, {}
    else:
        ungrouped, header_at = _fold_jobgroups(
            enriched, groups, expanded_groups or set(), expanded_chains,
            hoist_attention, pending_chain_names=pending_chain_names,
        )
    ungrouped_ids = {e["id"] for e in ungrouped}

    sections = OrderedDict()
    for e in enriched:
        if e["id"] in header_at:
            header = header_at[e["id"]]
            section = sections.setdefault(key_fn(e), {"rows": [], "count": 0})
            section["count"] += header["member_count"]
            section["rows"].extend(_jobgroup_rows(header))
        elif e["id"] in ungrouped_ids:
            section = sections.setdefault(key_fn(e), {"rows": [], "count": 0})
            section["count"] += 1
            section["rows"].append(_make_job_row(e))

    if group_mode == "state":
        sections = OrderedDict(
            sorted(sections.items(), key=lambda kv: state_rank(kv[0]))
        )

    rows = []
    for gname, section in sections.items():
        gid = f"{group_mode}:{gname}"
        expanded = gid not in collapsed_sections
        rows.append(_section_header_row(
            gname, section["count"], group_id=gid, expanded=expanded,
        ))
        if expanded:
            rows.extend(section["rows"])
    return rows


def _section_header_row(gname, count, group_id=None, expanded=True):
    """Section divider used by the category/date/state groupings and the
    "No PR" tail of the pr grouping. The category/date/state headers (those
    given a group_id) are selectable and fold via Enter/→/e/←/click/E; the
    "No PR" header is neither selectable nor foldable."""
    collapsible = group_id is not None
    row = {
        "kind": ROW_GROUP_HEADER,
        "id": f"group:{gname}",
        "name": f"── {gname} ({count}) ──",
        "state": "", "date_display": "", "age": "", "run": "", "mem": "",
        "category": "", "pinned": False,
        "selectable": collapsible, "indent": 0,
        "collapsible": collapsible,
    }
    if collapsible:
        row["group_id"] = group_id
        row["expanded"] = expanded
    return row


def _group_header_name(row):
    """Section header text, with a fold arrow when the header is collapsible."""
    if not row.get("collapsible"):
        return row["name"]
    arrow = "▾" if row.get("expanded") else "▸"
    return f"{arrow} {row['name']}"


def pr_group_label(url, abbrevs, pr_by_url=None):
    """`MF#234  <title>` when the PR is in the fetched lists, else `MF#234`."""
    pr = (pr_by_url or {}).get(url) or {}
    label = pr_short_label(url, abbrevs, state=pr)
    title = pr.get("title") or ""
    return f"{label}  {title}" if title else label


def _build_pr_group_rows(enriched, collapsed_pr_groups, groups, expanded_groups,
                         abbrevs, pr_by_url=None, expanded_chains=(),
                         hoist_attention=True, pending_chain_names=None):
    """
    "pr" grouping: one collapsible header per linked PR url (a job linked
    to several PRs is listed under each), followed by a "No PR" section.
    PR groups with a non-terminal job come first, then newest member
    first. Headers are expanded unless their url is in collapsed_pr_groups.
    Jobs with no PR fold their user job-groups like the other groupings.
    """
    by_url = OrderedDict()
    for e in enriched:
        for url in e.get("prs") or []:
            by_url.setdefault(url, []).append(e)

    def active(members):
        return any(m["state"] not in TERMINAL_STATES for m in members)

    def newest(members):
        return max((m["created"] for m in members), default="")

    ordered = sorted(by_url.items(), key=lambda kv: newest(kv[1]), reverse=True)
    ordered.sort(key=lambda kv: not active(kv[1]))

    rows = []
    expanded = {
        f"{PR_GROUP_PREFIX}{url}" for url in by_url
        if url not in collapsed_pr_groups
    }
    for url, members in ordered:
        gid = f"{PR_GROUP_PREFIX}{url}"
        pseudo = {
            "id": gid,
            "name": pr_group_label(url, abbrevs, pr_by_url),
            "jobs": [m["id"] for m in members],
            "current": any(m.get("current") for m in members),
            "pinned": any(m["pinned"] for m in members),
        }
        header = _jobgroup_header_row(
            pseudo, _hoist_attention_members(members) if hoist_attention else members,
            expanded, expanded_chains,
            pending_chain_names=pending_chain_names,
        )
        header["pr_url"] = url
        rows.extend(_jobgroup_rows(header))

    no_pr = [e for e in enriched if not e.get("prs")]
    if no_pr:
        ungrouped, header_at = _fold_jobgroups(
            no_pr, groups, expanded_groups or set(), expanded_chains,
            hoist_attention, pending_chain_names=pending_chain_names,
        )
        ungrouped_ids = {e["id"] for e in ungrouped}
        rows.append(_section_header_row(PR_GROUP_NONE, len(no_pr)))
        for e in no_pr:
            if e["id"] in header_at:
                rows.extend(_jobgroup_rows(header_at[e["id"]]))
            elif e["id"] in ungrouped_ids:
                rows.append(_make_job_row(e))
    return rows
