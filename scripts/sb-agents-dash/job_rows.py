# Part of scripts/sb-agents-dash.py: mem / live maps, enrich_job, prepare_rows, PR and queued rows, tiers, sorting.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

def format_mem_short(kb):
    """RSS in KB as a compact column value ('42M', '1.2G'); '-' if unknown."""
    if kb is None:
        return "-"
    return _helper.format_mem(kb).strip()


def build_mem_map(jobs):
    """
    {job_id: rss_kb} for jobs with a live worker in the daemon roster
    (or, for Devin sessions, a live lock PID), summing the worker's whole
    process tree (one ps call). Jobs without a worker are omitted.
    """
    roster = _helper.read_roster()
    if not roster and not any(j.get("_pid") for j in jobs):
        return {}
    rss_map, children = _helper._read_process_table()
    mem = {}
    for j in jobs:
        if j.get("backend") == "devin":
            pid = j.get("_pid")
        else:
            pid = roster.get(j["_id"])
        if not pid:
            continue
        kb = _helper.get_tree_rss_kb(pid, rss_map, children)
        if kb is not None:
            mem[j["_id"]] = kb
    return mem


def build_live_map(jobs, prev_cpu=None, cache=None, on_states=None):
    """(mem_map, activity_map, cpu_sample); a patched build_mem_map wins for mem.

    on_states(mem, activity) fires before the slow run-map parse so the UI can
    show live states early.
    """
    activity, cpu_sample, _mem = _helper.build_activity_map(
        jobs, prev_cpu=prev_cpu, cache=cache
    )
    mem = build_mem_map(jobs)
    if on_states is not None:
        # copies: run_secs stamping below must not mutate what the UI thread holds
        on_states(mem, {jid: dict(a) for jid, a in activity.items()})
    for jid, secs in _helper.build_run_map(jobs, activity, cache=cache).items():
        if jid in activity:
            activity[jid]["run_secs"] = secs
    return mem, activity, cpu_sample


def _activity_view(activity_map):
    """What the rows show from live activity; equal views need no rebuild."""
    return {
        jid: (a["level"], a["bg_active"], _helper.format_age_fine(a["last_output"]),
              _helper.format_duration_short(a.get("run_secs")), a.get("bg_ack"))
        for jid, a in (activity_map or {}).items()
    }


def enrich_job(job, sidecar, pin_set, current_set=None, active_set=None,
               mem_map=None, pr_links=None, pr_abbrevs=None, pr_sources=None,
               pr_min="any", activity_map=None, pr_by_url=None, jira_keys=None):
    """Add computed display fields to a raw job dict."""
    if current_set is None:
        current_set = set()
    if active_set is None:
        active_set = set()
    if mem_map is None:
        mem_map = {}
    jid = job["_id"]
    activity = (activity_map or {}).get(jid)
    last_output = activity["last_output"] if activity else None
    run_secs = activity.get("run_secs") if activity else None
    meta = sidecar.get(jid, {})
    name = _helper.display_name(job, meta) or "(unnamed)"
    # Not job["backend"]: Claude Code writes its own value there ("daemon").
    backend = _helper.job_backend(job)
    cat = _helper.job_category(job, meta)
    job_sources = (pr_sources or {}).get(jid, {})
    prs = pr_links_at_least(
        (pr_links or {}).get(jid, []), job_sources, pr_min
    )
    return {
        "id": jid,
        "name": name,
        "full_name": full_job_name(job, name),
        "intent": job.get("intent") or meta.get("launch_intent") or "",
        "state": _helper.effective_state(job, activity),
        "raw_state": job.get("state", "?"),
        "activity": activity["level"] if activity else "",
        "bg_active": activity["bg_active"] if activity else 0,
        # What was said about the background command it waits on (W):
        # the helper's BG_ACK_WAIT / BG_ACK_LEAVE, or None.
        "bg_ack": activity.get("bg_ack") if activity else None,
        "last_output": last_output,
        "alive": activity["alive"] if activity else None,
        "created": job.get("createdAt", ""),
        "updated": job.get("updatedAt", ""),
        "date_display": _helper.format_date(job.get("createdAt", "")),
        "age": (
            _helper.format_age_fine(last_output or job.get("updatedAt"))
            if activity else _helper.format_age(job.get("updatedAt", ""))
        ),
        "run_secs": run_secs,
        "run": _helper.format_duration_short(run_secs),
        "mem_kb": mem_map.get(jid),
        "mem": format_mem_short(mem_map.get(jid)),
        "model": job_model_effort(job)[0],
        "effort": job_model_effort(job)[1],
        "category": cat,
        "active": jid in active_set,
        "current": jid in current_set,
        "grouped": False,
        "group_active": False,
        "group_current": False,
        "group_pinned": False,
        "group_name": "",
        "pinned": jid in pin_set,
        "done": bool(meta.get("done")),
        "opened_at": meta.get("opened_at") or job.get("createdAt", ""),
        "opened_display": _helper.format_date(
            meta.get("opened_at") or job.get("createdAt", "")
        ),
        "template": job.get("template", ""),
        "tags": meta.get("tags", []),
        "session_id": job.get("sessionId", ""),
        "cwd": job.get("cwd", ""),
        "backend": backend,
        "pid": job.get("_pid") or (activity.get("pid") if activity else None),
        "paused": bool(activity and activity.get("paused")),
        "prs": prs,
        "prs_text": format_job_prs(
            prs, pr_abbrevs or {}, job_sources, pr_by_url=pr_by_url
        ),
        "pr_sources": job_sources,
        "jira_keys": list((jira_keys or {}).get(jid, [])),
        "launched_by": _launched_by(meta),
    }


def _launched_by(meta):
    """The sidecar's `launchedBy` for a job (the job that launched it), or ''."""
    value = meta.get(_helper.LAUNCHED_BY_KEY) if isinstance(meta, dict) else None
    return value if isinstance(value, str) and value else ""


def sorted_enriched_jobs(
    jobs, sidecar, pin_set, sort_key, filter_query, current_set, active_set, mem_map,
    groups, group_mode, pr_links, pr_abbrevs, pr_sources, pr_min,
    activity_map, pr_by_url, jira_keys, manual_order=None, cluster_groups=True,
    prioritize=True,
):
    """Enrich, filter, flag group tiers and sort: the job order the row
    builders then fold into chains and groups. `prioritize=False` drops the
    current / pinned / active tiers and the blocked-first hoist, so only the
    chosen sort applies."""
    enriched = [
        enrich_job(j, sidecar, pin_set, current_set, active_set, mem_map,
                   pr_links, pr_abbrevs, pr_sources, pr_min, activity_map,
                   pr_by_url, jira_keys)
        for j in jobs
    ]

    if filter_query:
        tokens, free_text = parse_filter_query(filter_query)
        pr_values = tokens.get("pr", [])
        jira_values = tokens.get("jira", [])
        enriched = [
            e for e in enriched
            if all(
                job_matches_pr_token(v, e["prs"], pr_abbrevs or {}, pr_by_url)
                for v in pr_values
            )
            and all(job_matches_jira_token(v, e["jira_keys"]) for v in jira_values)
            and search_matches(
                free_text,
                f"{e['name']} {e['category']} {e['state']} "
                f"{e['raw_state']} {e['prs_text']} {' '.join(e['jira_keys'])}"
            )
        ]

    group_by_id = {g["id"]: g for g in groups or []}
    for g in groups or []:
        member_ids = set(g["jobs"])
        top = group_by_id.get(g.get("parent")) or g
        members = [e for e in enriched if e["id"] in member_ids]
        has_active = top.get("active") or any(e["active"] for e in members)
        for e in members:
            e["grouped"] = cluster_groups and group_mode != "state"
            if not e["group_name"]:
                e["group_name"] = g["name"]
            if has_active:
                e["group_active"] = True
            if top.get("current"):
                e["group_current"] = True
            if top.get("pinned"):
                e["group_pinned"] = True

    enriched = _propagate_chain_tiers(enriched)
    if not prioritize:
        for e in enriched:
            e["_flat"] = True
    return _sort_enriched(enriched, sort_key, manual_order)


def prepare_rows(
    jobs, sidecar, pin_set,
    sort_key="date", group_mode="none",
    filter_query="", expanded_chains=None,
    current_set=None, active_set=None, mem_map=None,
    groups=None, expanded_groups=None,
    pr_links=None, pr_abbrevs=None, pr_sources=None, pr_min="any",
    expanded_job_prs=None, pr_titles=None, activity_map=None,
    collapsed_pr_groups=None, collapsed_sections=None, pr_by_url=None,
    jira_keys=None, cluster_groups=True, manual_order=None, name_display="name",
    queue=None, collapsed_queues=None, queue_names=None, held_pool=None,
    prioritize=True, pending_chain_names=None,
):
    """Build display rows from raw job data. `held_pool` is where a held
    job's own fields are looked up (default `jobs`; the dashboard passes
    every job, so a held job the scope filter drops still shows them)."""
    folded_groups = groups if cluster_groups else None
    if expanded_chains is None:
        expanded_chains = set()
    if expanded_groups is None:
        expanded_groups = set()
    if current_set is None:
        current_set = set()
    if active_set is None:
        active_set = set()
    # The manual and opened sorts keep their own order inside a tier: no
    # blocked / working / idle first.
    hoist = sort_key not in ("manual", "opened") and prioritize
    # A held job (a live job frozen as a queue step) shows only as its row
    # inside the queue: it gets no normal row in any grouping mode.
    held_ids = _helper.held_job_ids(queue or [])
    shown = [j for j in jobs if j["_id"] not in held_ids]
    held_jobs = {
        e["id"]: e for e in (
            enrich_job(j, sidecar, pin_set, current_set, active_set, mem_map,
                       pr_links, pr_abbrevs, pr_sources, pr_min, activity_map,
                       pr_by_url, jira_keys)
            for j in (jobs if held_pool is None else held_pool)
            if j["_id"] in held_ids
        )
    }

    def enriched_for(job_list):
        return sorted_enriched_jobs(
            job_list, sidecar, pin_set, sort_key, filter_query, current_set,
            active_set, mem_map, groups, group_mode, pr_links, pr_abbrevs,
            pr_sources, pr_min, activity_map, pr_by_url, jira_keys,
            manual_order, cluster_groups, prioritize,
        )

    enriched = enriched_for(shown)
    # A chain queued as a queue step shows as that step (queue_chains.py):
    # once it runs, its jobs are listed under its row in the queue. A chain
    # launched from a job nests under it. Either way the builders never see
    # those steps, and the chain rows go in after the parent's row.
    nests = group_mode in NESTED_CHAIN_GROUP_MODES
    queue_clusters = queue_chain_clusters(enriched, queue)
    hidden_ids = {
        s["id"] for cl in queue_clusters.values() for s in cl["steps"]
    } if nests else set()
    nested = {}
    if nests:
        unqueued = [e for e in enriched if e["id"] not in hidden_ids]
        _, nested = _split_nested_chains(
            unqueued, _nested_chain_parents(unqueued, folded_groups)
        )
    if nested or hidden_ids:
        # Everything else is built as if those steps were not there. A
        # nested chain is part of its parent: its own pins and tiers must
        # not hoist a job group it shares with the parent, and its steps
        # are not counted in that group's header.
        hidden_ids |= {
            s["id"] for cls in nested.values() for cl in cls for s in cl["steps"]
        }
        enriched = enriched_for(
            [j for j in shown if j["_id"] not in hidden_ids]
        )

    # A queue is as recently opened as the newest job inside it, and the
    # opened sort places it by that time alone (see queue_untiered_ids).
    queue_opened = queue_opened_times(
        queue, held_jobs, queue_clusters if nests else None,
    )
    untiered = queue_untiered_ids(enriched, queue, sort_key)
    if queue_opened or untiered:
        for e in enriched:
            if e["id"] in queue_opened:
                e["queue_opened"] = queue_opened[e["id"]]
            if e["id"] in untiered:
                e["untiered"] = True
        enriched = _sort_enriched(enriched, sort_key, manual_order)

    pnames = pending_chain_names or {}
    if group_mode == "chain":
        rows = _build_chain_rows(
            enriched, expanded_chains, folded_groups, expanded_groups,
            hoist_attention=hoist, pending_chain_names=pnames,
        )
    elif group_mode == "pr":
        rows = _build_pr_group_rows(
            enriched, collapsed_pr_groups or set(), folded_groups,
            expanded_groups,
            pr_abbrevs or {}, pr_by_url=pr_by_url,
            expanded_chains=expanded_chains, hoist_attention=hoist,
            pending_chain_names=pnames,
        )
    elif group_mode in ("category", "date", "state"):
        rows = _build_grouped_rows(
            enriched, group_mode, folded_groups, expanded_groups,
            collapsed_sections or set(),
            expanded_chains=expanded_chains, hoist_attention=hoist,
            pending_chain_names=pnames,
        )
    else:
        rows = _build_none_rows(
            enriched, expanded_chains, folded_groups, expanded_groups,
            hoist_attention=hoist, pending_chain_names=pnames,
        )
    rows = _attach_nested_chains(rows, nested, expanded_chains,
                                 pending_chain_names=pnames)
    rows = attach_job_pr_rows(
        rows, expanded_job_prs or (), pr_titles, pr_by_url, pr_abbrevs
    )
    chain_blocks = {}
    for entry in queue or []:
        if not _helper.entry_is_chain(entry):
            continue
        fields, step_rows = queue_chain_block(
            entry, queue_clusters.get(entry["id"]), expanded_chains,
            list_jobs=nests,
        )
        chain_blocks[entry["id"]] = (fields, attach_job_pr_rows(
            step_rows, expanded_job_prs or (), pr_titles, pr_by_url, pr_abbrevs
        ))
    return apply_name_display(
        layout_blocks(attach_queued_rows(
            rows, queue, {j["_id"] for j in jobs},
            collapsed_queues=collapsed_queues or set(),
            queue_names=queue_names, held_jobs=held_jobs,
            chain_blocks=chain_blocks,
        )),
        name_display,
    )


def job_pr_row(parent, url, title="", pr=None, abbrevs=None):
    m = PR_URL_RE.search(url)
    repo, number = (m.group(2), m.group(3)) if m else ("", "")
    source = parent.get("pr_sources", {}).get(url, "manual")
    if abbrevs is None:
        name = f"{repo}#{number}{PR_LINK_GLYPH.get(source, '')}"
    else:
        name = pr_short_label(url, abbrevs, source, pr)
    checks = pr_checks_text(pr) if pr and pr_checks_tone(pr) != "none" else ""
    return {
        "kind": ROW_JOB_PR, "id": f"jobpr:{parent['id']}:{url}",
        "job_id": parent["id"], "url": url, "repo": repo, "number": number,
        "title": title, "checks": checks,
        "source": source,
        "name": name, "selectable": True,
        "indent": parent.get("indent", 0), "state": "", "date_display": "",
        "age": "", "run": "", "mem": "", "category": "", "pinned": False,
        "current": False,
    }


def attach_job_pr_rows(rows, expanded_job_prs, pr_titles=None, pr_by_url=None,
                       abbrevs=None):
    pr_titles = pr_titles or {}
    pr_by_url = pr_by_url or {}
    out = []
    for row in rows:
        out.append(row)
        if row["kind"] not in JOB_ROW_KINDS:
            continue
        row["prs_expanded"] = bool(row.get("prs")) and row["id"] in expanded_job_prs
        if row["prs_expanded"]:
            for url in row["prs"]:
                pr_row = job_pr_row(
                    row, url,
                    (pr_by_url.get(url) or {}).get("title")
                    or pr_titles.get(url, ""),
                    pr_by_url.get(url), abbrevs,
                )
                if row.get("nested_under"):
                    pr_row["nested_under"] = row["nested_under"]
                out.append(pr_row)
    return out


def _queued_model_text(row):
    """'<model> <effort>' for a queued row's pinned override, '' when none."""
    parts = []
    if row.get("model"):
        parts.append(model_display_name(row["model"]))
    if row.get("effort"):
        parts.append(row["effort"])
    return " ".join(parts)


def queued_row(entry, parent=None, indent=0, orphan=False, job=None):
    """One ↳ row for a queue entry. A held entry (a job parked as a queue
    step) gets state `parked` (`paused` once p pauses it: the queue then
    skips it at its turn), the `held` flag, its `job_id` and, from `job`
    (an enriched row or a raw job) when known, the job's own fields: its
    cells, its name and what the read-only views need (see
    _copy_held_job_fields)."""
    cat = entry.get("category") or ""
    name = f"[{cat}] {entry.get('name', '')}" if cat else entry.get("name", "")
    error = entry.get("error") or ""
    held = _helper.entry_is_held(entry)
    paused = bool(entry.get("paused"))
    after = _helper.entry_parents(entry)
    if parent is not None:
        indent = (parent.get("indent") or 0) + 1
    created = entry.get("created") or ""
    row = {
        "kind": ROW_QUEUED, "id": f"queued:{entry['id']}", "qid": entry["id"],
        "after": after, "after_primary": after[0], "paused": paused,
        "backend": entry.get("backend", "claude"),
        "category": cat, "name": name, "full_name": name,
        "bare_name": entry.get("name", ""),
        "prompt": entry.get("prompt") or "", "error": error, "orphan": orphan,
        "chain_path": entry.get("chain_path") or "",
        "model": entry.get("model") or "", "effort": entry.get("effort") or "",
        "mode": entry.get("mode") or "",
        "selectable": True, "indent": indent,
        "state": _helper.queue_entry_state(entry),
        # Date/Time and Age count from when the entry was queued (a parked
        # row with a known job shows the job's own instead).
        "date_display": _helper.format_date(created) if created else "",
        "age": _helper.format_age(created) if created else "",
        "run": "", "mem": "", "pinned": False, "current": False,
        "group_name": "", "prs": [],
    }
    if held:
        row.update(held=True, job_id=entry["job_id"])
        if job:
            _copy_held_job_fields(row, job)
        # A model picked for a parked job (Ctrl-O) is what it carries on
        # with, so the row shows it in place of the job's own.
        for key in ("model", "effort"):
            if entry.get(key) and entry.get("backend") != "devin":
                row[key] = entry[key]
                row["model_pending"] = True
    return row


# What a parked row takes from an enriched job, as is: its cells and marks.
HELD_JOB_FIELDS = (
    "date_display", "age", "run", "run_secs", "mem", "mem_kb", "model", "effort", "prs",
    "prs_text", "pr_sources", "opened_at", "opened_display", "pinned",
    "current", "active", "done", "tags", "jira_keys", "created", "updated",
    "last_output", "raw_state",
)


def _copy_held_job_fields(row, job):
    """Give a parked row its job's own fields, from an enriched row (`id`,
    `session_id`) or a raw job (`_id`, `sessionId`): what the read-only
    views (v, i) need, the cells the row is drawn with and the job's name.
    `id`, `kind` and `paused` stay the queue row's (`paused` is the entry's
    own flag); the process's pause state goes in `job_paused`. From a raw
    job only what it has is copied."""
    raw = "_id" in job
    row["session_id"] = job.get("sessionId" if raw else "session_id") or ""
    row["cwd"] = job.get("cwd") or row.get("cwd") or ""
    row["pid"] = job.get("_pid" if raw else "pid")
    if job.get("backend"):
        row["backend"] = _helper.job_backend(job)
    row["alive"] = job.get("alive")
    row["intent"] = job.get("intent") or ""
    row["job_known"] = True
    if raw:
        created = job.get("createdAt") or ""
        if created:
            row["created"] = created
            row["date_display"] = _helper.format_date(created)
        if job.get("updatedAt"):
            row["updated"] = job["updatedAt"]
            row["age"] = _helper.format_age(job["updatedAt"])
        if job.get("state"):
            row["raw_state"] = job["state"]
        name = _helper.display_name(job, {})
        category = _helper.job_category(job, {})
    else:
        for key in HELD_JOB_FIELDS:
            if key in job:
                row[key] = job[key]
        row["job_paused"] = bool(job.get("paused"))
        name = job.get("name") or ""
        category = job.get("category") or ""
    if name:
        row["name"] = name
        row["full_name"] = (job.get("full_name") if not raw else None) or name
        row["category"] = category
        row["bare_name"] = (
            re.sub(r"^\[[A-Za-z][A-Za-z0-9-]*\]\s*", "", name, count=1) or name
        )


def _queue_header_row(parent_id, entries, parent=None, collapsed_queues=(),
                      queue_names=None):
    """Build a collapsible accordion header for the queue under *parent_id*."""
    parent_indent = (parent.get("indent") or 0) if parent else 0
    expanded = parent_id not in collapsed_queues
    first_name = entries[0].get("name", "") if entries else ""
    custom_name = (queue_names or {}).get(parent_id, "")
    name = custom_name or first_name or "Queue"
    # A chain that is running is a step of the queue that is under way,
    # not one still queued.
    running = sum(1 for e in entries if _helper.chain_entry_running(e))
    return {
        "kind": ROW_QUEUE_HEADER,
        "id": f"queuehdr:{parent_id}",
        "parent_id": parent_id,
        "name": name,
        "queue_count": len(entries) - running,
        "queue_running": running,
        "qids": [e["id"] for e in entries],
        "queue_failed": sum(1 for e in entries if e.get("error")),
        # State of the job the queue hangs off: a folded header hides that
        # job's row, so the header shows it (see queue_header_segments).
        # While one of its chains runs, that is what the queue is doing.
        "head_state": "running" if running else (
            (parent.get("state") or "") if parent else ""
        ),
        "expanded": expanded,
        "selectable": True,
        "indent": parent_indent,
        "state": "",
        "date_display": "",
        "age": "", "run": "", "mem": "",
        "category": "",
        "pinned": parent.get("pinned", False) if parent else False,
        "current": parent.get("current", False) if parent else False,
        "active": parent.get("active", False) if parent else False,
        "untiered": parent.get("untiered", False) if parent else False,
        "group_name": "", "prs": [],
    }


def _collect_queue_entries(parent_id, by_after, seen_collector):
    """Gather all entries in a queue chain starting from parent_id, in order."""
    entries = []
    pending = list(by_after.get(parent_id, []))
    while pending:
        entry = pending.pop(0)
        if entry["id"] in seen_collector:
            continue
        seen_collector.add(entry["id"])
        entries.append(entry)
        pending.extend(by_after.get(f"queued:{entry['id']}", []))
    return entries


def attach_queued_rows(rows, queue, known_ids=(), collapsed_queues=(),
                       queue_names=None, held_jobs=None, chain_blocks=None):
    """Put each queued row under the job it waits on (after that job's PR
    rows and any chain nested under the job).  Queues are flat: every
    queued entry in a chain sits at the same indent level (one deeper than
    the root job), rendered sequentially.
    A collapsible queue header sits above the queued rows; when collapsed
    the queued rows are hidden. An unfolded queue is a block: the job, what
    hangs off it and its queued rows, closed by a block_end_row (so is an
    unfolded chain step of the queue with its step rows). The header of a
    chain nested under a job with queued rows is flagged `queue_nested`.
    Entries whose parent was never emitted are appended as orphans, unless
    the parent is a loaded job that is just hidden (collapsed chain, filter).
    `held_jobs` maps a held entry's job id to its job (enriched or raw) so
    the held row can carry the job's fields. `chain_blocks` maps a chain
    entry's id to (fields, step rows) from queue_chain_block: its queued row
    takes the fields (it is drawn as a chain header) and, unfolded, its step
    rows follow it, one level deeper than the job the queue hangs off."""
    if not queue:
        return rows
    held_jobs = held_jobs or {}
    chain_blocks = chain_blocks or {}

    def qrows(entry, parent=None, orphan=False, cols=()):
        """The entry's queued row and, for an unfolded chain, its steps."""
        row = queued_row(entry, parent, orphan=orphan,
                         job=held_jobs.get(entry.get("job_id") or ""))
        row["queue_cols"] = cols
        block = chain_blocks.get(entry["id"])
        if block is None:
            return [row]
        row.update(block[0])
        if not row["expanded"] or not block[1]:
            return [row]
        level = queued_col_indent(row) + 1
        steps = [
            {**step, "indent": (step.get("indent") or 0) + level}
            for step in block[1]
        ]
        # A step with its own queue behind it keeps it.
        return [row] + place(steps) + [block_end_row(row)]
    by_after = {}
    for entry in queue:
        by_after.setdefault(entry["after"][0], []).append(entry)
    seen = set()

    def place(rows):
        """`rows` with each job's queue attached. A job's block is its row,
        its PR rows, the chains nested under it (their steps placed the same
        way), then its queued rows, so a chain stays right under the job that
        launched it however long that job's queue is."""
        out = []
        i = 0
        while i < len(rows):
            row = rows[i]
            i += 1
            if row["kind"] not in JOB_ROW_KINDS:
                out.append(row)
                continue
            pr_rows = []
            while (i < len(rows) and rows[i]["kind"] == ROW_JOB_PR
                   and rows[i].get("job_id") == row["id"]):
                pr_rows.append(rows[i])
                i += 1
            nested_rows = []
            while (i < len(rows)
                   and rows[i].get("nested_under") == row["id"]):
                nested_rows.append(rows[i])
                i += 1
            entries = (
                _collect_queue_entries(row["id"], by_after, seen)
                if row["id"] in by_after else []
            )
            header = None
            if entries:
                header = _queue_header_row(
                    row["id"], entries, row, collapsed_queues, queue_names,
                )
                out.append(header)
                if not header["expanded"]:
                    # The job is folded into its queue header: so are the
                    # chains nested under it (and their PR rows).
                    continue
                # A chain this job launched is part of its queue's block:
                # its header gets a ↳ (see header_link_offset).
                for nested in nested_rows:
                    if nested["kind"] == ROW_CHAIN_HEADER:
                        nested["queue_nested"] = True
            out.append(row)
            out.extend(pr_rows)
            out.extend(place(nested_rows))
            cols = queue_optional_columns(entries)
            for entry in entries:
                out.extend(qrows(entry, row, cols=cols))
            if header is not None:
                out.append(block_end_row(header))
        return out

    out = place(rows)
    queued_ids = {e["id"] for e in queue}
    for entry in queue:
        after = entry["after"][0]
        if entry["id"] in seen or after in known_ids:
            continue
        if after.startswith("queued:") and after[len("queued:"):] in queued_ids:
            continue
        seen.add(entry["id"])
        entries = [entry] + _collect_queue_entries(
            f"queued:{entry['id']}", by_after, seen,
        )
        header = _queue_header_row(
            after, entries, None, collapsed_queues, queue_names,
        )
        out.append(header)
        if header["expanded"]:
            cols = queue_optional_columns(entries)
            for e in entries:
                out.extend(qrows(e, orphan=True, cols=cols))
            out.append(block_end_row(header))
    return out


def _make_separator():
    return {
        "kind": ROW_SEPARATOR,
        "id": "",
        "name": "",
        "state": "",
        "date_display": "",
        "age": "",
        "run": "",
        "mem": "",
        "category": "",
        "current": False,
        "pinned": False,
        "selectable": False,
        "indent": 0,
    }


def _insert_tier_separators(rows):
    """
    Insert thin separator lines between current/pinned/regular tiers.
    Indented rows - chain steps, group members, chains nested in a group -
    are left alone: they never split from their header or trigger a
    separator.
    """
    if not rows:
        return rows
    result = []
    prev_tier = None
    for row in rows:
        if row["kind"] == ROW_SEPARATOR:
            continue
        if (row["kind"] in (ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER, ROW_QUEUED,
                           ROW_QUEUE_HEADER, ROW_JOB_PR)
                or row.get("indent")
                or row.get("nested_under")):
            result.append(row)
            continue
        if row.get("untiered"):
            tier = "regular"
        elif row.get("active"):
            tier = "active"
        elif row.get("current"):
            tier = "current"
        elif row.get("pinned"):
            tier = "pinned"
        else:
            tier = "regular"
        if prev_tier is not None and tier != prev_tier:
            result.append(_make_separator())
        result.append(row)
        prev_tier = tier
    return result


def _propagate_chain_tiers(enriched):
    """
    Put every step of a chain on the same importance tier: if any step is
    pinned (or marked current), all of them are. A job that starts into a
    chain that is already pinned - or hoisted to the top with `c` - joins
    it there instead of landing in the regular tier, so sorting can never
    split a chain across sections. Mutates and returns `enriched`.
    """
    match_chain = _helper.match_chain
    by_chain = {}
    for e in enriched:
        m = match_chain(e["name"])
        if m:
            by_chain.setdefault(m.group(1).strip(), []).append(e)

    for steps in by_chain.values():
        for key in (
            "pinned", "current", "active", "grouped",
            "group_current", "group_pinned", "group_active",
        ):
            if any(s.get(key) for s in steps):
                for s in steps:
                    s[key] = True
    return enriched


def _tier(e):
    if e.get("_flat"):
        return 0
    if e.get("grouped"):
        return (
            3 if e.get("group_active")
            else 2 if e.get("group_current")
            else 1 if e.get("group_pinned") else 0
        )
    if e.get("untiered"):
        return 0
    return 3 if e["active"] else 2 if e["current"] else 1 if e["pinned"] else 0


def _recency(e):
    """Epoch of the newest output, falling back to the state file's updatedAt."""
    if e.get("last_output"):
        return e["last_output"]
    return _helper._iso_to_epoch(e.get("updated")) or 0


def _opened_key(e):
    """When a job was last opened; a job never opened counts from creation.
    A job a queue hangs off counts as opened when the newest job inside
    that queue was (`queue_opened`, see queue_opened_times)."""
    opened = e.get("opened_at") or e["created"]
    queue_opened = e.get("queue_opened")
    return max(opened, queue_opened) if queue_opened else opened


def queue_opened_times(queue, held_jobs, queue_clusters=None):
    """{job id: newest opened time among the jobs inside the queue that
    hangs off that job}: the jobs parked in it (`held_jobs`, by job id) and
    the step jobs of the chains it runs (`queue_clusters`, by entry id).
    A queue is drawn at the row of the job it hangs off, so the `opened`
    sort places that job by this time when it is the later one."""
    by_id = {e["id"]: e for e in queue or []}
    out = {}
    for entry in queue or []:
        jobs = [held_jobs.get(entry.get("job_id") or "")]
        jobs += (queue_clusters or {}).get(entry["id"], {}).get("steps", [])
        stamps = [_opened_key(j) for j in jobs if j]
        root = _helper.queue_root_job(entry, by_id) if stamps else None
        if root:
            out[root] = max([out.get(root, "")] + stamps)
    return out


# Flash tail when a job a queue hangs off is pinned or marked under the
# opened sort: the queue stays where it is (see queue_untiered_ids).
QUEUE_MARK_NOTE = " · sort: opened lists a queue by opened time, not by its mark"


def queue_untiered_ids(enriched, queue, sort_key):
    """Ids of the jobs whose own pin, current or active mark does not place
    them under the `opened` sort: each job a queue hangs off.
    A queue is drawn at that job's row, so in its tier it would stay above
    every unmarked job, however recently one was opened. Under this sort a
    queue goes by opened time alone, among the unmarked jobs; the mark still
    shows on its header and counts again in every other sort.
    Left as they are: a job in a job group (the group's own mark places it)
    and a chain step (a chain keeps one tier for all its steps)."""
    if sort_key != "opened" or not queue:
        return set()
    heads = queue_base_ids(queue)
    return {
        e["id"] for e in enriched
        if e["id"] in heads and not e.get("grouped")
        and not _helper.match_chain(e["name"])
    }


def _sort_enriched(items, sort_key, manual_order=None):
    """Sort enriched jobs; current > pinned > unpinned. Within a tier the
    date/age/run/mem sorts put blocked, then working, then idle jobs first.
    The opened sort does not: inside a tier it is newest-opened first and
    nothing else, so a job opened just now is above a working job (and the
    queue behind it) that was opened earlier. A job a queue hangs off has
    no tier under it (`untiered`, see queue_untiered_ids).
    Jobs that tie on the chosen sort (no memory, same category, same state)
    are listed newest-opened first: every sort below is stable and starts
    from that order, never from the order the job folders were read in.
    The prs, manual and group sorts break ties by creation date instead."""
    items = sorted(items, key=_opened_key, reverse=True)

    def by_attention(ordered):
        if items and items[0].get("_flat"):
            return ordered
        return sorted(
            ordered, key=lambda e: (-_tier(e), attention_rank(e["state"]))
        )

    if sort_key == "date":
        return by_attention(
            sorted(items, key=lambda e: e["created"], reverse=True)
        )
    if sort_key == "name":
        return sorted(
            items, key=lambda e: (-_tier(e), e["name"].lower())
        )
    if sort_key == "category":
        return sorted(
            items, key=lambda e: (-_tier(e), e["category"].lower())
        )
    if sort_key == "state":
        return sorted(
            items, key=lambda e: (-_tier(e), state_rank(e["state"]))
        )
    if sort_key == "age":
        return by_attention(sorted(items, key=_recency, reverse=True))
    if sort_key == "run":
        return by_attention(
            sorted(items, key=lambda e: e.get("run_secs") or 0, reverse=True)
        )
    if sort_key == "mem":
        return by_attention(
            sorted(items, key=lambda e: e.get("mem_kb") or 0, reverse=True)
        )
    if sort_key == "prs":
        # Stable second pass so ties (same first PR, or no PR) stay newest-first.
        by_date = sorted(items, key=lambda e: e["created"], reverse=True)
        return sorted(by_date, key=_prs_sort_key)
    if sort_key == "opened":
        return sorted(items, key=lambda e: -_tier(e))
    if sort_key == "manual":
        # unlisted (new) jobs rank -1: top of their tier, newest first
        rank = {jid: i for i, jid in enumerate(manual_order or [])}
        by_date = sorted(items, key=lambda e: e["created"], reverse=True)
        return sorted(by_date, key=lambda e: (-_tier(e), rank.get(e["id"], -1)))
    if sort_key == "group":
        by_date = sorted(items, key=lambda e: e["created"], reverse=True)
        return sorted(by_date, key=lambda e: (
            -_tier(e), 0 if e.get("group_name") else 1, (e.get("group_name") or "").lower()
        ))
    return items


def _first_pr_repo_number(prs):
    """(repo, number) of a job's first linked PR; unparseable urls sort by text."""
    if not prs:
        return ("", 0)
    m = PR_URL_RE.search(prs[0])
    if not m:
        return (prs[0].lower(), 0)
    return (m.group(2).lower(), int(m.group(3)))


def _prs_sort_key(e):
    repo, number = _first_pr_repo_number(e.get("prs") or [])
    return (-_tier(e), 0 if e.get("prs") else 1, repo, number)


def _make_job_row(e, kind=ROW_JOB, indent=0):
    return {
        "kind": kind,
        "id": e["id"],
        "name": e["name"],
        "full_name": e.get("full_name") or e["name"],
        "intent": e.get("intent", ""),
        "state": e["state"],
        "raw_state": e.get("raw_state", e["state"]),
        "activity": e.get("activity", ""),
        "bg_active": e.get("bg_active", 0),
        "bg_ack": e.get("bg_ack"),
        "last_output": e.get("last_output"),
        "date_display": e["date_display"],
        "age": e["age"],
        "run": e.get("run", "-"),
        "run_secs": e.get("run_secs"),
        "mem": e.get("mem", "-"),
        "mem_kb": e.get("mem_kb"),
        "category": e["category"],
        "active": e.get("active", False),
        "current": e.get("current", False),
        "group_name": e.get("group_name", ""),
        "pinned": e["pinned"],
        "untiered": e.get("untiered", False),
        "done": e.get("done", False),
        "opened_at": e.get("opened_at", ""),
        "opened_display": e.get("opened_display", ""),
        "selectable": True,
        "indent": indent,
        "tags": e.get("tags", []),
        "session_id": e.get("session_id", ""),
        "cwd": e.get("cwd", ""),
        "backend": e.get("backend", "claude"),
        "pid": e.get("pid"),
        "alive": e.get("alive"),
        "paused": e.get("paused", False),
        "updated": e.get("updated", ""),
        "model": e.get("model") or "",
        "effort": e.get("effort") or "",
        "prs": e.get("prs", []),
        "prs_text": e.get("prs_text", ""),
        "pr_sources": e.get("pr_sources", {}),
        "_pending": e.get("_pending", False),
    }
