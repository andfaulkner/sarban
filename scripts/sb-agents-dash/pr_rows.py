# Part of scripts/sb-agents-dash.py: PR cache and pins, PR rows, chain tree, queued row cells.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

def fetch_all_prs():
    """(prs_by_kind, gh_err, slack_err). Never raises."""
    prs, gh_err = {}, ""
    for kind in PR_KINDS:
        prs[kind], err = fetch_prs(kind)
        gh_err = gh_err or err
    channels, user_id = review_channel_config()
    slack_err = ""
    if channels:
        try:
            now = datetime.datetime.now(datetime.timezone.utc)
            store = load_review_store()
            prune_unlisted_channels(store, channels)
            token, slack_err = slack_token(now)
            if token:
                slack_err = sync_slack_requests(store, channels, token, user_id, now)
            refresh_slack_pr_state(store, prs, now)
            attach_slack_threads(prs, store)
            live_urls = None if gh_err else {p["url"] for k in PR_KINDS for p in prs[k]}
            save_review_store(store, now=now, live_urls=live_urls)
            merge_slack_assigned(prs, slack_assigned_items(store))
        except Exception as exc:  # noqa: BLE001 - the dashboard must never crash on a fetch
            slack_err = slack_err or _first_line(exc, "slack failed")
    attach_pr_states(prs)
    return prs, gh_err, slack_err


def pr_age(created_iso, now=None):
    """Short age string: 5m, 3h, 2d, 3w, 4mo."""
    if not created_iso:
        return ""
    try:
        dt = datetime.datetime.fromisoformat(created_iso.replace("Z", "+00:00"))
    except ValueError:
        return ""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    days = secs // 86400
    if days < 14:
        return f"{days}d"
    if days < 60:
        return f"{days // 7}w"
    return f"{days // 30}mo"


def _pr_matches(pr, query):
    hay = " ".join((
        pr["repo"], pr["title"], pr["author"], f"#{pr['number']}",
        pr.get("slack_channel", ""), pr.get("jobs_text", ""), pr.get("jira_text", ""),
    ))
    return search_matches(
        query, hay, matcher=lambda term, hay_: term.lower() in hay_.lower()
    )


PRS_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-prs.json"


def prs_cache_path():
    raw = os.environ.get("SB_AGENTS_PRS_CACHE", "").strip()
    return Path(raw) if raw else PRS_CACHE_FILE


def load_prs_cache(path=None):
    """(prs_by_kind, fetched_at_iso) from the on-disk cache, else None."""
    try:
        data = json.loads((path or prs_cache_path()).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("mine"), list) or not isinstance(
        data.get("review"), list
    ):
        return None
    prs = {
        k: data[k] if isinstance(data.get(k), list) else [] for k in PR_KINDS
    }
    stamp = data.get("fetched_at")
    return prs, stamp if isinstance(stamp, str) else ""


def save_prs_cache(prs, path=None, now=None):
    """Atomic write; returns the ISO timestamp written. Never raises."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    path = path or prs_cache_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(
            {"fetched_at": stamp, **{k: prs.get(k, []) for k in PR_KINDS}}))
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
    return stamp


def read_pr_pins(jobs_dir):
    """(pinned_urls, current_urls, active_urls) from pr-pins.json;
    ([], [], []) if unusable."""
    try:
        data = json.loads((Path(jobs_dir) / "pr-pins.json").read_text())
    except (OSError, ValueError):
        return [], [], []
    if not isinstance(data, dict):
        return [], [], []
    pinned, current = data.get("pinned"), data.get("current")
    active = data.get("active") or []
    if not isinstance(pinned, list) or not isinstance(current, list) or not isinstance(
        active, list
    ):
        return [], [], []
    return list(pinned), list(current), list(active)


def write_pr_pins(jobs_dir, pinned, current, active=()):
    with open(Path(jobs_dir) / "pr-pins.json", "w") as f:
        json.dump(
            {"pinned": list(pinned), "current": list(current), "active": list(active)},
            f,
        )


def sort_jobs_running_first(enriched):
    """Live states first (blocked, working, idle, stale, then terminal),
    newest created first within a rank."""
    by_created = sorted(enriched, key=lambda e: e["created"], reverse=True)
    return sorted(by_created, key=lambda e: state_rank(e["state"]))


def _pr_job_children(url, job_links, jobs_by_id):
    return sort_jobs_running_first(
        [jobs_by_id[j] for j in job_links.get(url, []) if j in jobs_by_id]
    )


def _pr_job_row(url, e, source="manual"):
    return {
        "source": source,
        "kind": ROW_PR_JOB, "id": f"prjob:{url}:{e['id']}", "job_id": e["id"],
        "pr_url": url, "selectable": True, "name": e["name"],
        "state": e["state"], "backend": e.get("backend", "claude"),
        "session_id": e.get("session_id", ""), "cwd": e.get("cwd", ""),
        "category": e["category"], "age": e["age"],
        "date_display": e["date_display"],
    }


def build_pr_rows(prs, filter_query="", loading=False, pinned=(), current=(),
                  active=(), job_links=None, jobs_by_id=None, expanded_prs=(),
                  job_sources=None, jira_keys=None):
    """
    Pinned section (when non-empty), then one section per PR kind. PRs with
    linked jobs carry job_count; expanded ones are followed by one
    ROW_PR_JOB child per job.
    """
    pinned, current, active = set(pinned), set(current), set(active)
    job_links = job_links or {}
    jobs_by_id = jobs_by_id or {}
    job_sources = job_sources or {}
    expanded_prs = set(expanded_prs)
    seen = set()
    per_kind = {}
    for kind in PR_KINDS:
        items = prs.get(kind, [])
        items = [p for p in items if p["url"] not in seen]
        seen.update(p["url"] for p in prs.get(kind, []))
        if filter_query:
            items = [
                p for p in items if _pr_matches({
                    **p, "jobs_text": " ".join(
                        f"{e['name']} {e['id']}" for e in
                        _pr_job_children(p["url"], job_links, jobs_by_id)
                    ),
                    "jira_text": " ".join((jira_keys or {}).get(p["url"], [])),
                }, filter_query)
            ]
        per_kind[kind] = items
    if not any(per_kind.values()) and not filter_query:
        if loading:
            return [{"kind": ROW_PR_SECTION, "id": "prsec:loading",
                     "name": "Fetching PRs…", "selectable": False}]
        return [{"kind": ROW_PR_SECTION, "id": "prsec:empty",
                 "name": "No open PRs", "selectable": False}]

    def tier(p):
        return (
            3 if p["url"] in active
            else 2 if p["url"] in current
            else 1 if p["url"] in pinned else 0
        )

    hoisted = []
    for kind in PR_KINDS:
        hoisted.extend(p for p in per_kind[kind] if tier(p))
        per_kind[kind] = [p for p in per_kind[kind] if not tier(p)]
    hoisted.sort(key=lambda p: p["created"], reverse=True)
    hoisted.sort(key=lambda p: -tier(p))

    rows = []
    sections = [(PR_PINNED_SECTION_ID, "Current / pinned", hoisted)] if hoisted else []
    sections += [(f"prsec:{k}", PR_SECTION_TITLES[k], per_kind[k]) for k in PR_KINDS]
    for sec_id, title, items in sections:
        rows.append({"kind": ROW_PR_SECTION, "id": sec_id,
                     "name": f"{title} ({len(items)})", "selectable": False})
        for p in items:
            children = _pr_job_children(p["url"], job_links, jobs_by_id)
            expanded = p["url"] in expanded_prs
            rows.append({
                **p, "kind": ROW_PR, "selectable": True, "tier": tier(p),
                "job_count": len(children), "expanded": expanded,
            })
            if expanded:
                rows.extend(
                    _pr_job_row(
                        p["url"], e,
                        job_sources.get(e["id"], {}).get(p["url"], "manual"),
                    )
                    for e in children
                )
    return rows


def _fit(text, width):
    """Truncate to `width` cells (with an ellipsis) and pad to it."""
    text = text.replace("\n", " ")
    if display_width(text) > width:
        out, used = "", 0
        for c in text:
            cw = char_width(c)
            if used + cw > width - 1:
                break
            out += c
            used += cw
        text = out + "…"
    return text + " " * (width - display_width(text))


def pr_row_parts(row, width, selected=False):
    """(prefix, state, checks, repo, num, age, author, title) with fixed widths."""
    glyph = {3: "⭐", 2: "🔥", 1: "📌"}.get(row.get("tier", 0), "  ")
    jobs_n = row.get("job_count", 0)
    arrow = ("▾" if row.get("expanded") else "▸") if jobs_n else " "
    prefix = glyph + ("●" if selected else " ") + arrow + " "
    if row.get("is_issue"):
        state = "Issue "
    else:
        state = "Draft " if row.get("is_draft") else "Ready "
    checks = pr_checks_text(row) + " "
    repo = _fit(row.get("repo_short", ""), 18) + " "
    num = _fit(f"#{row.get('number', 0)}", 7)
    age = pr_age(row.get("created", "")).rjust(4) + "  "
    author = _fit(row.get("author", ""), 17) + " "
    used = (display_width(prefix) + len(state) + display_width(checks)
            + len(repo) + len(num) + len(age) + len(author))
    title = row.get("title", "").replace("\n", " ")
    if not row.get("is_issue"):
        title = PR_DIFF_GLYPH + " " + title
    if row.get("slack_permalink"):
        title = "💬 " + title
    if jobs_n:
        title += f"  [{jobs_n} job{'s' if jobs_n != 1 else ''}]"
    title_w = max(0, width - used)
    if display_width(title) > title_w:
        title = _fit(title, title_w).rstrip() if title_w else ""
    return prefix, state, checks, repo, num, age, author, title


def pr_thread_button_span(row, width, selected=False):
    """(x0, x1) cells of the 💬 button on a PR row, or None."""
    if row.get("kind") != ROW_PR or not row.get("slack_permalink"):
        return None
    parts = pr_row_parts(row, width, selected)
    if not parts[-1].startswith("💬"):
        return None
    x0 = sum(display_width(p) for p in parts[:-1])
    return x0, x0 + 2


def pr_diff_button_span(row, width, selected=False):
    """(x0, x1) cells of the ± button (glyph + space) on a PR row, or None."""
    if row.get("kind") != ROW_PR or row.get("is_issue"):
        return None
    parts = pr_row_parts(row, width, selected)
    title = parts[-1]
    thread_prefix = "💬 " if title.startswith("💬 ") else ""
    if not title[len(thread_prefix):].startswith(PR_DIFF_GLYPH):
        return None
    x0 = sum(display_width(p) for p in parts[:-1]) + display_width(thread_prefix)
    return x0, x0 + 2


PR_JOB_SOURCE_NOTE = {"jira": " ?suggested", "transcript": " ~transcript"}


def pr_job_row_parts(row, width):
    """(prefix, state, rest) for a job linked under an expanded PR."""
    prefix = "     ├ "
    state = f"{row.get('state', ''):8s} "
    glyph = "⛅ " if row.get("backend") == "devin" else "   "
    note = PR_JOB_SOURCE_NOTE.get(row.get("source"), "")
    rest = f"{glyph}{row.get('job_id', '')[:8]}  {row.get('age', ''):>4}  {row.get('name', '')}{note}"
    rest = fit_cells(rest, max(0, width - len(prefix) - len(state)))
    return prefix, state, rest


def chain_tree_nodes(root_id, root_label, root_state, queue):
    """Display-ordered nodes of a job and everything queued behind it:
    the root, then all queued descendants flat at depth 1 (sequential,
    no nesting).  A multi-parent entry hangs under its first parent."""
    nodes = [{
        "kind": "root", "id": root_id, "qid": "", "depth": 0,
        "label": root_label, "state": root_state, "backend": "", "after": [],
        "paused": False, "error": "",
    }]
    children = {}
    for entry in queue:
        children.setdefault(entry["after"][0], []).append(entry)
    seen = set()
    pending = list(children.get(root_id, []))
    while pending:
        entry = pending.pop(0)
        if entry["id"] in seen:
            continue
        seen.add(entry["id"])
        cat = entry.get("category") or ""
        name = f"[{cat}] {entry.get('name', '')}" if cat else entry.get("name", "")
        error = entry.get("error") or ""
        held = _helper.entry_is_held(entry)
        paused = bool(entry.get("paused")) and not held
        nodes.append({
            "kind": "queued", "id": f"queued:{entry['id']}",
            "qid": entry["id"], "depth": 1, "label": name,
            "state": (
                "failed" if error else _helper.STATE_PARKED if held
                else "paused" if paused else "queued"
            ),
            "backend": entry.get("backend", "claude"),
            "after": list(entry["after"]), "paused": paused, "error": error,
            "model": entry.get("model") or "", "effort": entry.get("effort") or "",
            "held": held, "job_id": entry.get("job_id") or "",
        })
        pending.extend(children.get(f"queued:{entry['id']}", []))

    return nodes


def chain_node_line(node):
    glyph = QUEUED_GLYPH if node["kind"] == "queued" else "●"
    devin = DEVIN_GLYPH + " " if node.get("backend") == "devin" else ""
    tail = ""
    if node.get("error"):
        tail = "  · " + node["error"]
    elif len(node["after"]) > 1:
        tail = f"  · also after {len(node['after']) - 1} more"
    mtext = _queued_model_text(node)
    model = f"  [{mtext}]" if mtext and not node.get("error") else ""
    return f"  {'  ' * node['depth']}{glyph} {node['state']:8s} {devin}{node['label']}{model}{tail}"


QUEUED_STATE_CELLS = 6      # queued / paused / parked / failed


def queued_col_indent(row):
    """Indent level a queued row is laid out at: its parent's (a queued row's
    own `indent` is one deeper; an orphan has no parent and sits at 0)."""
    return max(0, (row.get("indent") or 0) - 1)


def queued_model_cell(row):
    """A queued row's model as the Model column shows a job's ("opus 4.6",
    whatever context suffix the id has). An id with no short form that fits
    the cell (a Devin fusion slug) falls back to its display name."""
    model = row.get("model") or ""
    short = short_model(model)
    if display_width(short) <= MODEL_COL_CELLS:
        return short
    return model_display_name(model)


def _queued_shell(row, selected=False):
    """A queued row dressed as a job row at its parent's indent, so
    job_row_cells() puts its cells under the parent's columns. The state
    cell carries the ↳: glyph + space + a 6-char state fill the 8-cell State
    column exactly, so the ↳ lands under the first cell of the parent's
    state. A parked row whose job is known gets the job's own cells (id,
    dates, run, mem, PRs, marks, icon); a fresh queued row leaves them blank."""
    shell = {
        "kind": ROW_QUEUED, "id": " " * 8, "indent": queued_col_indent(row),
        "state": f"{QUEUED_GLYPH} {row['state'][:QUEUED_STATE_CELLS]}",
        "date_display": row.get("date_display") or "",
        "age": row.get("age") or "", "run": " ", "mem": " ", "prs": [],
        "category": row.get("category") or "", "group_name": "",
        "pinned": False, "name": "", "_selected": selected,
        "model": queued_model_cell(row), "effort": row.get("effort") or "",
    }
    if row.get("held") and row.get("job_known"):
        shell.update(
            held=True, id=row.get("job_id") or shell["id"],
            run=row.get("run") or "", mem=row.get("mem") or "",
            prs=row.get("prs") or [],
            opened_display=row.get("opened_display") or "",
            pinned=bool(row.get("pinned")), current=bool(row.get("current")),
            active=bool(row.get("active")), done=bool(row.get("done")),
        )
    return shell


# The columns a fresh queued row has after its state. It is a prompt waiting
# to run, with no memory, run time, PRs or opened date yet, so it skips those
# cells and its name follows straight on: no wide blank run to read across.
QUEUED_COMPACT_COLUMNS = ("datetime", "model", "effort")
QUEUED_OPTIONAL_COLUMNS = ("model", "effort")
# On a narrow screen the name comes first: these cells go, in this order,
# until it has QUEUED_NAME_MIN_CELLS.
QUEUED_DROP_ORDER = ("effort", "model", "datetime")
QUEUED_NAME_MIN_CELLS = 20


def queue_optional_columns(entries):
    """Which of Model / Effort the steps of one queue get a cell for: only
    the ones some step sets. Every step of the queue gets the same cells
    (blank where it sets nothing), so the names in a queue share a left edge;
    a queue that sets neither has its names right beside the date."""
    return tuple(
        col for col in QUEUED_OPTIONAL_COLUMNS if any(e.get(col) for e in entries)
    )


def queued_row_is_compact(row):
    """False for a parked row whose job is known: that one is a real job
    and keeps every job column."""
    return not row.get("job_known")


def queued_row_cells(row, hidden=None, show_group=False, plain=False,
                     selected=False, width=None):
    """[(col_id, text)] for everything left of a queued row's name: the one
    description of the row that the curses draw, the --render line and
    queued_row_parts() all use. The lead cells are a job row's at the
    parent's indent, then come the ↳ ("glyph") and the state, so the ↳ sits
    under the parent's state whatever the nesting or the hidden columns.
    With State hidden the ↳ takes the last two blank cells of the lead
    instead, so the later columns do not shift.
    After the state a parked row with a known job has every job column; a
    fresh queued row has QUEUED_COMPACT_COLUMNS only, Model and Effort only
    when a step of its queue sets one (`queue_cols`, see
    queue_optional_columns). With `width`, a fresh row also gives up cells
    (QUEUED_DROP_ORDER) so its name keeps QUEUED_NAME_MIN_CELLS; what goes
    depends only on the width and the queue, so the names of a queue still
    share a left edge."""
    hidden = set() if hidden is None else hidden
    cells = job_row_cells(
        _queued_shell(row, selected), hidden, show_group, plain=plain,
    )
    lead = [(col, text) for col, text in cells if col in LEAD_COLUMNS]
    rest = [(col, text) for col, text in cells if col not in LEAD_COLUMNS]
    glyph = QUEUED_GLYPH + " "
    if rest and rest[0][0] == "state":
        out = lead + [("glyph", glyph), ("state", rest.pop(0)[1][len(glyph):])]
    else:
        if lead and lead[-1][1].endswith("  "):
            lead[-1] = (lead[-1][0], lead[-1][1][:-2])
        out = lead + [("glyph", glyph)]
    if not queued_row_is_compact(row):
        return out + rest
    optional = row.get("queue_cols")
    if optional is None:        # a row built outside attach_queued_rows
        optional = tuple(c for c in QUEUED_OPTIONAL_COLUMNS if row.get(c))
    compact = [
        (col, text) for col, text in rest
        if col in QUEUED_COMPACT_COLUMNS
        and (col not in QUEUED_OPTIONAL_COLUMNS or col in optional)
    ]
    if width is not None:
        used = sum(display_width(text) for _col, text in out + compact)
        for drop in QUEUED_DROP_ORDER:
            if width - used >= QUEUED_NAME_MIN_CELLS:
                break
            used -= sum(display_width(text) for col, text in compact if col == drop)
            compact = [(col, text) for col, text in compact if col != drop]
    return out + compact


def _queued_label_tail(row, hidden):
    """(label, tail): the name and its dim note. A parked row with a known
    job has a Category column, so its name drops the [CAT] prefix unless that
    column is hidden; a fresh queued row has no such cell and keeps it."""
    if queued_row_is_compact(row) or "category" in hidden:
        label = row["name"]
    else:
        label = row.get("bare_name") or row["name"]
    if row.get("backend") == "devin":
        label = DEVIN_GLYPH + " " + label
    if row.get("error"):
        tail = "  · " + row["error"]
    elif len(row["after"]) > 1:
        tail = f"  · also after {len(row['after']) - 1} more"
    elif row.get("orphan"):
        tail = f"  · after {row['after_primary'][:8]} (job not found)"
    else:
        tail = ""
    return label, tail


_QUEUED_PART = {"glyph": 1, "state": 2, "category": 4, "group": 5}


def queued_row_parts(row, width, hidden=None, show_group=False, selected=False):
    """(prefix, glyph, state_text, mid, cat_text, group_text, label, tail)
    for a job queued behind another, grouped from queued_row_cells(): prefix
    is the cells left of the ↳, mid the ones between the state and the name
    (cat_text and group_text are empty on a fresh queued row). The label and
    the tail are cut so the parts together fit in `width` cells."""
    hidden = set() if hidden is None else hidden
    parts = ["", "", "", "", "", ""]
    for col, text in queued_row_cells(
        row, hidden, show_group, selected=selected, width=width,
    ):
        parts[_QUEUED_PART.get(col, 0 if col in LEAD_COLUMNS else 3)] += text
    label, tail = _queued_label_tail(row, hidden)
    used = sum(display_width(p) for p in parts)
    label = fit_cells(label, max(0, width - used))
    tail = fit_cells(tail, max(0, width - used - display_width(label)))
    return (*parts, label, tail)


JOB_PR_MIN_CELLS = 24
JOB_PR_BUTTONS = (("± diff", "_action_pr_diff"), ("R review", "_action_pr_review"), ("F fix", "_action_pr_fix"), ("U loop", "_action_pr_fix_loop"))
JOB_PR_BUTTONS_GAP = 2


def _job_pr_prefix_label(row, width, name_x):
    """The ├ hangs just left of the parent's name column (name_x); left margin when that
    leaves too few cells."""
    if name_x is None or width - name_x < JOB_PR_MIN_CELLS:
        prefix = "    " * (row.get("indent") or 0) + "     ├ "
    else:
        prefix = " " * max(0, name_x - 2) + "├ "
    return prefix, row["name"]


def job_pr_row_parts(row, width, name_x=None, reserve=0):
    """(prefix, label, title) for a PR linked under an expanded job; `reserve` cells at the
    right are kept free for the buttons."""
    prefix, label = _job_pr_prefix_label(row, width, name_x)
    title = ("  " + row["title"]) if row.get("title") else ""
    if row.get("checks"):
        title += "  " + row["checks"]
    title = fit_cells(
        title, max(0, width - display_width(prefix) - display_width(label) - reserve)
    )
    return prefix, label, title


def job_pr_button_spans(row, width, name_x=None):
    """[(x0, x1, method)] for the right-aligned PR-row buttons; [] when the row is too narrow."""
    texts = [f"[{text}]" for text, _ in JOB_PR_BUTTONS]
    total = sum(display_width(t) for t in texts) + JOB_PR_BUTTONS_GAP * (len(texts) - 1)
    prefix, label = _job_pr_prefix_label(row, width, name_x)
    if width - display_width(prefix) - display_width(label) - total < JOB_PR_MIN_CELLS:
        return []
    spans = []
    x = width - 1 - total
    for text, (_, method) in zip(texts, JOB_PR_BUTTONS):
        x1 = x + display_width(text)
        spans.append((x, x1, method))
        x = x1 + JOB_PR_BUTTONS_GAP
    return spans


def pr_titles_from_prs(prs):
    return {p["url"]: p["title"] for items in (prs or {}).values() for p in items}


def format_pr_row_plain(row):
    if row["kind"] == ROW_PR_SECTION:
        return f"   {row['name']}"
    if row["kind"] == ROW_PR_JOB:
        return "".join(pr_job_row_parts(row, 120)).rstrip()
    parts = pr_row_parts(row, 120)
    title = parts[-1].replace(PR_DIFF_GLYPH + " ", "", 1)
    return "".join((*parts[:-1], title)).rstrip()
