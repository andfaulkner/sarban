# Part of scripts/sb-agents-dash.py: a chain queued as a queue step: its header row and its step rows.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── A chain as a queue step ────────────────────────────────────────────────
# A queue entry with "chain_path" (see "Chains as queue steps" in
# sb-agents-helper.py) is not a job waiting to run, so it is not drawn as
# one. Its row in the queue is a chain header: the ↳ of the queued rows, a
# fold arrow, the chain glyph and the same text a chain header has. Unfolded,
# its steps follow, one level in: the jobs of its run once it has started
# (taken out of the rest of the list, in the groupings that nest chains) and
# a `queued` line for every step that has not been launched yet, named from
# the chain file. The row stays a ROW_QUEUED row, so every queue action
# (remove, pause, move, queue after it) works on it as on any queued row.
#
# Row fields a queued chain adds to its queued row: chain_header (True),
# chain_name (the name its step jobs cluster under), chain_category,
# expanded, step_count, total, summary, all_done, step_ids (the run's jobs),
# pending_count, chain_started, chain_running. Its step rows carry
# queue_chain = the entry's id.

QUEUE_CHAIN_PENDING_PREFIX = "chain_pending:queued:"
QUEUE_CHAIN_RUNNING_MSG = "The chain is running: K stops its step, Z pauses it"
QUEUE_CHAIN_EDIT_MSG = "A queued chain runs its file as it is: nothing to edit here"

_QUEUE_CHAIN_FILES = {}     # chain path -> (file stamp, category, step names)


def chain_cluster_name(title, category=""):
    """The name the Jobs tab files a chain's step jobs under: what
    match_chain reads from `[<category>] <title> [n/N] <step>`."""
    full = _chains.chain_job_title(title, category)
    m = _helper.match_chain(f"{full} [1/1] x")
    return m.group(1).strip() if m else full


def queue_chain_info(entry):
    """(category, step names, step metadata) of a chain entry: what it
    recorded when it was queued or, for an entry that recorded nothing, what
    its file says now. step metadata is a list parallel to step names with
    {model, effort} per step."""
    if "chain_steps" in entry or "chain_category" in entry:
        return (
            entry.get("chain_category") or "",
            list(entry.get("chain_steps") or []),
            list(entry.get("chain_step_metadata") or []),
        )
    path = entry.get("chain_path") or ""
    stamp = _file_stamp(path)
    hit = _QUEUE_CHAIN_FILES.get(path)
    if hit is None or hit[0] != stamp:
        info = _chains.read_chain_file(path) if stamp else {}
        hit = _QUEUE_CHAIN_FILES[path] = (
            stamp,
            info.get("category") or "",
            list(info.get("step_names") or []),
            list(info.get("step_metadata") or []),
        )
    return hit[1], list(hit[2]), list(hit[3])


def queue_chain_name(entry):
    category = queue_chain_info(entry)[0]
    return chain_cluster_name(entry.get("name") or "", category)


def queue_chain_key(qid):
    """A queued chain's key in the expanded-chains set: its row id."""
    return f"{_helper.QUEUE_PREFIX}{qid}"


def queue_chain_keys(queue):
    return {queue_chain_key(e["id"]) for e in queue or [] if _helper.entry_is_chain(e)}


def _step_total(step):
    m = _helper.match_chain(step.get("name") or "")
    return int(m.group(3)) if m else 0


def queue_chain_clusters(enriched, queue):
    """{entry id: chain cluster} for every started chain entry of `queue`
    that has step jobs in `enriched`: {name, steps, total} with the steps of
    its own run only. A job is in the run when it carries the chain's name
    and was created no earlier than the entry first started; when two
    entries of one chain have started, the later one takes its own jobs."""
    started = [e for e in queue or [] if _helper.chain_entry_started(e)]
    if not started:
        return {}
    clusters, _ = _cluster_chains(enriched)
    started.sort(key=_helper.chain_entry_since, reverse=True)
    taken, out = set(), {}
    for entry in started:
        cluster = clusters.get(queue_chain_name(entry))
        if not cluster:
            continue
        floor = _helper.chain_entry_since(entry) - _helper.CHAIN_RUN_SLACK_SECS
        steps = [
            s for s in cluster["steps"]
            if s["id"] not in taken
            and (floor <= 0 or (_helper._iso_to_epoch(s.get("created")) or 0) >= floor)
        ]
        if not steps:
            continue
        taken.update(s["id"] for s in steps)
        out[entry["id"]] = {
            "name": cluster["name"], "steps": steps,
            "total": max(_step_total(s) for s in steps),
        }
    return out


def queue_chain_steps(entry, cluster=None):
    """(steps, total): every step of a queued chain in step order. The jobs
    of its run (`cluster`) as they are, and a pending entry (state `queued`)
    for each step with no job yet, named from the chain's step names and
    carrying each step's model/effort from the chain file."""
    qid = entry["id"]
    _category, names, metadata = queue_chain_info(entry)
    cname = queue_chain_name(entry)
    steps = list(cluster["steps"]) if cluster else []
    total = max(
        [len(names), cluster["total"] if cluster else 0]
        + [s["_step_num"] for s in steps]
    )
    have = {s["_step_num"] for s in steps}
    for n in range(1, total + 1):
        if n in have:
            continue
        meta = metadata[n - 1] if n <= len(metadata) else {}
        step = _pending_chain_step(
            cname, n, total, names[n - 1] if n <= len(names) else f"step-{n}",
            model=meta.get("model") or "",
            effort=meta.get("effort") or "",
        )
        step["id"] = f"{QUEUE_CHAIN_PENDING_PREFIX}{qid}:{n}"
        steps.append(step)
    steps.sort(key=lambda s: (s["_step_num"], s.get("created") or "~"))
    return steps, total


def queue_chain_block(entry, cluster=None, expanded_chains=(), list_jobs=True):
    """(fields, rows) for a chain entry: the fields its queued row gets (see
    the top of this file) and its step rows at indent 0, each marked
    `queue_chain`. With `list_jobs` off (a grouping that lists chain steps
    flat, among the other jobs) only the steps not launched yet are rows;
    the header still counts every step."""
    category, _names, _metadata = queue_chain_info(entry)
    cname = queue_chain_name(entry)
    steps, total = queue_chain_steps(entry, cluster)
    header = _chain_header_for_steps(
        cname, steps, total, queue_chain_key(entry["id"]) in expanded_chains,
    )
    fields = {
        key: header[key] for key in (
            "expanded", "step_count", "total", "summary", "all_done",
            "step_ids", "pending_count",
        )
    }
    fields.update(
        chain_header=True, chain_name=cname, chain_category=category,
        chain_started=_helper.chain_entry_started(entry),
        chain_running=_helper.chain_entry_running(entry),
    )
    rows = []
    for step in steps:
        if not list_jobs and not step.get("_pending"):
            continue
        row = _make_job_row(step, kind=ROW_CHAIN_STEP, indent=0)
        row["queue_chain"] = entry["id"]
        rows.append(row)
    return fields, rows


def queued_chain_shell(row, selected=False):
    """A queued chain's row dressed as a chain header at its parent's
    indent, for the code that draws chain headers (header_row_lead,
    chain_header_link, _chain_header_text). `queue_entry` puts its ↳ under
    the ↳ of the queued rows around it. It never gets the ✅ of a complete
    chain: a chain that completed has left the queue, and one whose steps
    have all ended while it is still here has failed."""
    return {
        "kind": ROW_CHAIN_HEADER, "id": row["id"], "name": row["chain_name"],
        "indent": queued_col_indent(row), "queue_entry": True,
        "expanded": row.get("expanded"), "step_count": row.get("step_count", 0),
        "total": row.get("total", 0), "summary": row.get("summary", ""),
        "all_done": False,
        "category": row.get("chain_category") or "",
        "pinned": False, "current": False, "active": False, "done": False,
        "_selected": selected,
    }


def queued_chain_text(row):
    """The header text of a queued chain: a chain header's, or the bare name
    when its steps are not known (its file cannot be read)."""
    shell = queued_chain_shell(row)
    return _chain_header_text(shell) if shell["total"] else shell["name"]


def queued_chain_tail(row, hidden=None):
    """(text, style) notes after a queued chain's header text: `paused`,
    then what a queued row's tail says (its error, a missing parent). Styles:
    paused / failed / note."""
    notes = []
    if row.get("paused") and not row.get("error") and not row.get("chain_running"):
        notes.append(("  · paused", "paused"))
    tail = _queued_label_tail(row, hidden or set())[1]
    if tail:
        notes.append((tail, "failed" if row.get("error") else "note"))
    return notes


def queue_block_row(row):
    """True for a row that is part of a queue's block under its job: a queued
    row, or a step row of a queued chain."""
    return row.get("kind") == ROW_QUEUED or bool(row.get("queue_chain"))


def queue_block_glyph_x(row, hidden=None):
    """Screen x of the queue's ↳ column for a row of a queue block."""
    if row.get("kind") == ROW_QUEUED:
        level = queued_col_indent(row)
    else:
        level = max(0, (row.get("indent") or 0) - 1)
    return queued_glyph_x(hidden, level)
