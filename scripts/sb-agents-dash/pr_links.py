# Part of scripts/sb-agents-dash.py: PR <-> job links, repo labels, opening URLs, review / fix prompts, chain launch command.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── PR ↔ job links ─────────────────────────────────────────────────────────

PR_SHORTHAND_RE = re.compile(r"(?<![\w/])(?:[\w.-]+/)?([A-Za-z][\w.-]*)#(\d+)\b")
PR_LINK_SOURCES = ("manual", "name", "transcript", "jira")   # priority order
PR_LINK_CONFIDENCE = {"manual": 3, "name": 3, "transcript": 2, "jira": 1}
PR_LINK_GLYPH = {"manual": "", "name": "", "transcript": "~", "jira": "?"}
PR_LINK_MIN_CHOICES = ("any", "medium", "certain")           # → min confidence 1 / 2 / 3


pr_links_cache_path = _helper.pr_links_cache_path
load_pr_links_data = _helper.load_pr_links_data
load_pr_links_cache = _helper.load_pr_links_cache
save_pr_links_cache = _helper.save_pr_links_cache
repo_abbrevs_path = _helper.repo_abbrevs_path
load_repo_abbrev_overrides = _helper.load_repo_abbrev_overrides
save_repo_abbrev_overrides = _helper.save_repo_abbrev_overrides


def canonical_pr_url(owner, repo, number):
    return f"https://github.com/{owner}/{repo}/pull/{int(number)}"


def known_repos_from_prs(prs_by_kind):
    """{repo_short: "owner/repo"} for every repo in the PR cache."""
    known = {}
    for items in (prs_by_kind or {}).values():
        for p in items:
            short, full = p.get("repo_short"), p.get("repo")
            if short and full and "/" in full:
                known.setdefault(short, full)
    return known


def pr_urls_in_text(text, known_repos):
    """
    PR URLs in `text`, in order of appearance, de-duplicated. `repo#N` and
    `owner/repo#N` count only for repos in `known_repos`, so `C#5` or an
    unknown repo never matches.
    """
    found = []
    for m in PR_URL_RE.finditer(text or ""):
        found.append((m.start(), canonical_pr_url(*m.groups())))
    for m in PR_SHORTHAND_RE.finditer(text or ""):
        full = known_repos.get(m.group(1))
        if full:
            owner, _, repo = full.partition("/")
            found.append((m.start(), canonical_pr_url(owner, repo, m.group(2))))
    found.sort(key=lambda t: t[0])
    return list(dict.fromkeys(url for _, url in found))


def _claude_entry_texts(entry):
    """Text a Claude job itself wrote or ran; never tool output."""
    msg = entry.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    blocks = content if isinstance(content, list) else []
    kind = entry.get("type")
    if kind == "user":
        if entry.get("isMeta") or entry.get("isSidechain"):
            return
        if isinstance(content, str):
            yield content
    elif kind != "assistant":
        return
    for b in blocks:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and isinstance(b.get("text"), str):
            yield b["text"]
        elif kind == "assistant" and b.get("type") == "tool_use":
            args = b.get("input")
            if isinstance(args, dict):
                yield from (v for v in args.values() if isinstance(v, str))


def _scan_claude_jsonl(path, offset):
    urls, pos = [], offset
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            for line in iter(f.readline, b""):
                if not line.endswith(b"\n"):
                    break
                pos += len(line)
                if b"/pull/" not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                for text in _claude_entry_texts(entry):
                    urls.extend(
                        canonical_pr_url(*m.groups())
                        for m in PR_URL_RE.finditer(text)
                    )
    except OSError:
        return [], offset
    return list(dict.fromkeys(urls)), pos


def scan_transcript_pr_urls(path, offset):
    """
    (new PR URLs, new offset) for the transcript at `path`. Claude .jsonl
    files are read incrementally from `offset`; Devin .json files are
    rewritten wholesale, so `offset` is their last seen size and a matching
    size skips the parse. Pass 0 to force a full parse.
    """
    path = str(path)
    try:
        if path.endswith(".json"):
            size = os.path.getsize(path)
            if size == offset:
                return [], offset
            urls = []
            for _kind, text in parse_devin_transcript(path):
                urls.extend(
                    canonical_pr_url(*m.groups())
                    for m in PR_URL_RE.finditer(text)
                )
            return list(dict.fromkeys(urls)), size
        return _scan_claude_jsonl(path, offset)
    except OSError:
        return [], offset


def job_transcript_path(job):
    if job.get("backend") == "devin":
        return find_devin_transcript(job.get("sessionId") or job.get("_id")) or None
    path = _helper.transcript_path(job)
    return str(path) if path else None


def scan_devin_db_pr_urls(session_id, after_row_id, db_path=None):
    """
    (PR URLs, last row id) from a Devin session's own user/assistant
    messages and tool-call arguments in sessions.db, newer than
    `after_row_id`. `tool` and `system` nodes are tool output, so skipped.
    Raises sqlite3.Error when the db is missing or unreadable.
    """
    path = Path(db_path or _helper.DEVIN_SESSIONS_DB)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.5)
    try:
        rows = con.execute(
            "SELECT row_id, chat_message FROM message_nodes"
            " WHERE session_id=? AND row_id>? ORDER BY row_id",
            (session_id, after_row_id),
        ).fetchall()
    finally:
        con.close()
    urls, last = [], after_row_id
    for row_id, raw in rows:
        last = row_id
        try:
            msg = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(msg, dict) or msg.get("role") not in ("user", "assistant"):
            continue
        texts = [msg["content"]] if isinstance(msg.get("content"), str) else []
        for call in msg.get("tool_calls") or []:
            args = call.get("arguments") if isinstance(call, dict) else None
            if isinstance(args, dict):
                texts.extend(v for v in args.values() if isinstance(v, str))
        for text in texts:
            urls.extend(
                canonical_pr_url(*m.groups()) for m in PR_URL_RE.finditer(text)
            )
    return list(dict.fromkeys(urls)), last


def _scan_devin_job(job, entry):
    """New scan entry for a Devin job: sessions.db first, ATIF file when the
    db is unavailable. URLs already found survive either route."""
    sid = job.get("sessionId") or job["_id"]
    old = list(entry.get("urls", []))
    key = f"db:{sid}"
    try:
        offset = entry.get("offset", 0) if entry.get("path") == key else 0
        new, last = scan_devin_db_pr_urls(sid, offset)
        return {"path": key, "offset": last,
                "urls": list(dict.fromkeys(old + new))}
    except (sqlite3.Error, OSError):
        pass
    path = find_devin_transcript(sid)
    if not path:
        return None
    # Devin rewrites its .json transcript wholesale, so a rewrite that lands
    # on the same byte length looks unchanged to a size check. Re-parse it
    # every time instead: the URL set is unioned with `old`, so that is
    # idempotent, and this path only runs while sessions.db is unreadable.
    new, size = scan_transcript_pr_urls(path, 0)
    return {"path": path, "offset": size,
            "urls": list(dict.fromkeys(old + new))}


def build_pr_link_scan(jobs, cache):
    """New scan cache after reading what each job's transcript gained."""
    out = {jid: dict(entry) for jid, entry in cache.items()}
    for job in jobs:
        try:
            jid = job["_id"]
            entry = cache.get(jid) or {}
            if job.get("backend") == "devin":
                fresh = _scan_devin_job(job, entry)
                if fresh:
                    out[jid] = fresh
                continue
            path = job_transcript_path(job)
            if not path:
                continue
            same = entry.get("path") == path
            offset = entry.get("offset", 0) if same else 0
            old = list(entry.get("urls", [])) if same else []
            if os.path.getsize(path) < offset:
                offset = 0
            new, new_offset = scan_transcript_pr_urls(path, offset)
            out[jid] = {
                "path": path,
                "offset": new_offset,
                "urls": list(dict.fromkeys(old + new)),
            }
        except Exception:
            continue
    return out


def branch_of_cwd(cwd):
    """Branch checked out in `cwd`, read from .git/HEAD ("" when detached or
    not a repo). A worktree's .git file is followed once."""
    if not cwd:
        return ""
    try:
        git = Path(cwd) / ".git"
        gitdir = git
        if git.is_file():
            line = git.read_text().strip()
            if not line.startswith("gitdir:"):
                return ""
            gitdir = Path(line[len("gitdir:"):].strip())
            if not gitdir.is_absolute():
                gitdir = Path(cwd) / gitdir
        head = (gitdir / "HEAD").read_text().strip()
    except (OSError, ValueError):
        return ""
    prefix = "ref: refs/heads/"
    return head[len(prefix):] if head.startswith(prefix) else ""


def _jira_pr_index(prs):
    """{jira key: {url: pr}} over the cached PRs (issues excluded)."""
    index = {}
    for items in (prs or {}).values():
        for p in items:
            if p.get("is_issue") or not p.get("url"):
                continue
            text = f"{p.get('title', '')} {p.get('head_ref') or ''}"
            for key in _helper.JIRA_KEY_RE.findall(text):
                index.setdefault(key, {})[p["url"]] = p
    return index


def jira_pr_candidates(jobs, sidecar, known_repos, prs):
    """
    {job_id: {url: pr}} of PRs sharing a Jira key with the job (its name,
    prompt or checked-out branch). A job running in a known repo's directory
    only matches that repo's PRs.
    """
    index = _jira_pr_index(prs)
    if not index:
        return {}
    branches = {}
    out = {}
    for job in jobs:
        jid = job["_id"]
        name = _helper.display_name(job, sidecar.get(jid, {}))
        cwd = job.get("cwd") or ""
        if cwd not in branches:
            branches[cwd] = branch_of_cwd(cwd)
        keys = set(_helper.JIRA_KEY_RE.findall(
            f"{name}\n{job.get('intent') or ''}\n{branches[cwd]}"
        ))
        if not keys & index.keys():
            continue
        repo = os.path.basename(cwd.rstrip("/"))
        only_repo = repo if repo in known_repos else None
        found = {}
        for key in keys:
            for url, pr in index.get(key, {}).items():
                if only_repo is None or pr.get("repo_short") == only_repo:
                    found[url] = pr
        if found:
            out[jid] = found
    return out


def job_pr_links(job, meta, scan_urls, known_repos, jira_prs=None):
    """
    {url: source} linked to a job, in priority order (manual, name,
    transcript, jira); the first source wins. prUnlinks drops everything
    but manual links.
    """
    manual = list(meta.get("prLinks") or [])
    name = _helper.display_name(job, meta)
    text = f"{name}\n{job.get('intent') or ''}"
    found = {}
    for source, urls in (
        ("manual", manual),
        ("name", pr_urls_in_text(text, known_repos)),
        ("transcript", scan_urls or []),
        ("jira", jira_prs or {}),
    ):
        for u in urls:
            found.setdefault(u, source)
    unlinked = set(meta.get("prUnlinks") or []) - set(manual)
    return {u: s for u, s in found.items() if u not in unlinked}


def pr_links_map(jobs, sidecar, scan_cache, known_repos, prs=None):
    """({job_id: [urls]}, {url: [job_ids]}, {job_id: {url: source}}), in job order."""
    by_job, by_pr, sources = {}, {}, {}
    jira = jira_pr_candidates(jobs, sidecar, known_repos, prs)
    for job in jobs:
        jid = job["_id"]
        scan = (scan_cache.get(jid) or {}).get("urls", [])
        linked = job_pr_links(
            job, sidecar.get(jid, {}), scan, known_repos, jira.get(jid)
        )
        if linked:
            by_job[jid] = list(linked)
            sources[jid] = linked
            for u in linked:
                by_pr.setdefault(u, []).append(jid)
    return by_job, by_pr, sources


def pr_links_at_least(urls, sources_for_job, min_choice):
    """URLs whose link confidence reaches `min_choice` ("any"/"medium"/"certain")."""
    floor = PR_LINK_MIN_CHOICES.index(min_choice) + 1 \
        if min_choice in PR_LINK_MIN_CHOICES else 1
    return [
        u for u in urls
        if PR_LINK_CONFIDENCE[sources_for_job.get(u, "manual")] >= floor
    ]


def toggle_pr_link(meta, url, auto_linked, suggested=False):
    """
    Sidecar meta copy with `url` toggled for the job. `auto_linked` = the
    URL would still be linked automatically (name/transcript/jira), so
    unlinking it must be remembered in prUnlinks. `suggested` = the visible
    link is only a Jira suggestion: toggling confirms it as a manual link.
    """
    links = list(meta.get("prLinks") or [])
    unlinks = list(meta.get("prUnlinks") or [])
    if suggested and url not in links:
        links.append(url)
        if url in unlinks:
            unlinks.remove(url)
    elif url in links:
        links.remove(url)
        if auto_linked and url not in unlinks:
            unlinks.append(url)
    elif url in unlinks:
        unlinks.remove(url)
    elif auto_linked:
        unlinks.append(url)
    else:
        links.append(url)
    out = {k: v for k, v in meta.items() if k not in ("prLinks", "prUnlinks")}
    if links:
        out["prLinks"] = links
    if unlinks:
        out["prUnlinks"] = unlinks
    return out


def repo_abbrev(repo_short):
    segments = [s for s in re.split(r"[-_]", repo_short) if s]
    return "".join(s[0].upper() for s in segments) or repo_short[:1].upper()


def _grown_abbrev(name, k):
    segs = [s for s in re.split(r"[-_]", name) if s] or [name]
    head = "".join(s[0].upper() for s in segs[:-1])
    return head + segs[-1][0].upper() + segs[-1][1:k]


def repo_abbrevs(repo_names, overrides=None):
    """
    {repo: short label}: segment initials (`my-frontend` → `MF`); repos whose
    initials collide grow their last segment letter by letter (`MCor`,
    `MCom`) until distinct. Overridden repos keep their override verbatim
    and reserve it, so other repos grow past it.
    """
    overrides = overrides or {}
    names = sorted(set(repo_names))
    out = {n: overrides[n] for n in names if overrides.get(n)}
    reserved = set(out.values())
    groups = {}
    for n in names:
        if n not in out:
            groups.setdefault(repo_abbrev(n), []).append(n)
    for initials, group in groups.items():
        if len(group) == 1 and initials not in reserved:
            out[group[0]] = initials
            continue
        longest = max(len(re.split(r"[-_]", n)[-1]) or 1 for n in group)
        for k in range(1, longest + 1):
            labels = {n: _grown_abbrev(n, k) for n in group}
            if (len(set(labels.values())) == len(group)
                    and not set(labels.values()) & reserved):
                break
        out.update(labels)
    return out


def pr_links_and_abbrevs(jobs, sidecar, scan_cache, prs, abbrev_overrides=None):
    """(by_job, by_pr, abbrevs, sources) for the jobs and the cached PR lists."""
    known = known_repos_from_prs(prs)
    by_job, by_pr, sources = pr_links_map(jobs, sidecar, scan_cache, known, prs)
    repos = set(known)
    for url in by_pr:
        m = PR_URL_RE.search(url)
        if m:
            repos.add(m.group(2))
    return by_job, by_pr, repo_abbrevs(repos, abbrev_overrides), sources


def resolved_links_for_disk(by_job, sources):
    return {
        jid: [{"url": u, "source": sources[jid][u]} for u in urls]
        for jid, urls in by_job.items()
    }


def render_pr_links(jobs, sidecar, prs):
    """Synchronous scan + link map for the --render paths."""
    cache = build_pr_link_scan(jobs, load_pr_links_cache())
    by_job, by_pr, abbrevs, sources = pr_links_and_abbrevs(
        jobs, sidecar, cache, prs, load_repo_abbrev_overrides()
    )
    save_pr_links_cache(
        cache, resolved_links_for_disk(by_job, sources), abbrevs
    )
    return by_job, by_pr, abbrevs, sources


def pr_short_label(url, abbrevs, source=None, state=None):
    """`MF#234✓~`: abbrev#number, then the CI glyph (when `state`, the PR
    dict, carries one) and the link-source glyph."""
    m = PR_URL_RE.search(url)
    if not m:
        return url
    repo = m.group(2)
    ci = PR_CI_GLYPH.get((state or {}).get("ci"), "")
    glyph = PR_LINK_GLYPH.get(source, "")
    return f"{abbrevs.get(repo) or repo_abbrev(repo)}#{m.group(3)}{ci}{glyph}"


def format_job_prs(urls, abbrevs, sources=None, pr_by_url=None):
    sources = sources or {}
    pr_by_url = pr_by_url or {}
    return ", ".join(
        pr_short_label(u, abbrevs, sources.get(u), pr_by_url.get(u))
        for u in urls
    )


def open_urls(urls, opener=None):
    """Open each URL in the default browser. Returns the number opened."""
    opener = opener or (
        lambda argv: subprocess.Popen(
            argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    )
    cmd = "open" if sys.platform == "darwin" else "xdg-open"
    count = 0
    for url in urls:
        try:
            opener([cmd, url])
            count += 1
        except OSError:
            pass
    return count


ATLASSIAN_TOKENS_URL = "https://id.atlassian.com/manage-profile/security/api-tokens"
ATLASSIAN_WINDOW_HINTS = ("atlassian.net", "atlassian.com")

# Open the URL as a new tab in the first Chrome window that already has an
# Atlassian tab (that profile is the one logged in), and bring it to front.
_CHROME_OPEN_IN_MATCHING_WINDOW = '''
on run argv
    set theUrl to item 1 of argv
    set hints to items 2 thru -1 of argv
    tell application "Google Chrome"
        repeat with w in windows
            repeat with t in tabs of w
                repeat with h in hints
                    if URL of t contains h then
                        tell w to make new tab with properties {URL:theUrl}
                        set index of w to 1
                        activate
                        return "window"
                    end if
                end repeat
            end repeat
        end repeat
    end tell
    return "none"
end run
'''


def open_in_logged_in_chrome(url, hints, run=None):
    """Open `url` in the Chrome window that already has a tab matching one of
    `hints`; else Chrome's default profile; else the system browser.
    Returns "window", "chrome", "browser" or None (nothing could be opened)."""
    if sys.platform != "darwin":
        return "browser" if open_urls([url]) else None
    run = run or subprocess.run
    try:
        res = run(
            ["osascript", "-", url, *hints],
            input=_CHROME_OPEN_IN_MATCHING_WINDOW,
            capture_output=True, text=True, timeout=8,
        )
        if res.returncode == 0 and res.stdout.strip() == "window":
            return "window"
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        res = run(
            ["open", "-a", "Google Chrome", url],
            capture_output=True, timeout=5,
        )
        if res.returncode == 0:
            return "chrome"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "browser" if open_urls([url]) else None


def review_skill_name(skills):
    return "review-pr" if "review-pr" in skills else "code-review"


def review_job_name(pr):
    title = f": {pr['title']}" if pr["title"] else ""
    return f"Review {pr['repo_short']}#{pr['number']}{title}"[:60]


def review_job_prompt(skill, pr):
    return f"/{skill} {pr['url']}"


FIX_CATEGORY = "FIX"


def fix_skill_name(skills):
    return "fix-pr-checks" if "fix-pr-checks" in skills else "fix-pr-checks"


def fix_job_name(pr):
    title = f": {pr['title']}" if pr["title"] else ""
    return f"Fix {pr['repo_short']}#{pr['number']}{title}"[:60]


def fix_job_prompt(skill, pr):
    return f"/{skill} {pr['url']}"


def fix_job_category(categories):
    """FIX when the registry knows it, else "" (the editor's [CAT] prefix decides)."""
    return FIX_CATEGORY if FIX_CATEGORY in (categories or ()) else ""


LOOP_FIX_SKILL = "fix-pr-loop"


def loop_fix_backend(skills):
    """Claude only when the skill is on Claude's search path; it ships under .devin/skills, which only Devin reads."""
    return "claude" if LOOP_FIX_SKILL in skills else "devin"


LOOP_FIX_NO_DEVIN_MSG = "devin CLI not found — /fix-pr-loop runs as a Devin session"
LOOP_FIX_MISSING_MSG = (
    f"{LOOP_FIX_SKILL} skill is not installed for this project (see the README: sbagents)"
)


def loop_fix_devin_skill_installed(project_dir=None):
    """True when Devin can find /fix-pr-loop in the project (the current
    folder): <project>/.devin/skills/fix-pr-loop/SKILL.md. Claude needs no
    check: loop_fix_backend picks Claude only when the skill was found."""
    project = Path(project_dir or os.getcwd())
    return (project / ".devin" / "skills" / LOOP_FIX_SKILL / "SKILL.md").is_file()


def loop_fix_job_name(pr):
    title = f": {pr['title']}" if pr["title"] else ""
    return f"Fix-loop {pr['repo_short']}#{pr['number']}{title}"[:60]


def loop_fix_job_prompt(pr):
    return f"/{LOOP_FIX_SKILL} {pr['url']}"


def thread_job_name(repo_short, number, thread):
    """Job name for a thread-address job: `Fix my-repo#5 a.py:2 — bob: first line`, capped at 60 chars like fix_job_name."""
    first = thread.comments[0] if thread.comments else None
    tail = ""
    if first:
        first_line = (first.body.strip().splitlines() or [""])[0]
        tail = f" — {first.author}: {first_line}"
    return f"Fix {repo_short}#{number} {_review_location(thread)}{tail}"[:60]


def thread_job_prompt(url, data, thread):
    """Prompt for a job that addresses one review thread: location, every comment, and the thread id to resolve."""
    branch = f" (branch {data.head_ref} → {data.base_ref})" if data and data.head_ref else ""
    where = _review_location(thread)
    link = f" — {thread.comments[0].url}" if thread.comments and thread.comments[0].url else ""
    flags = "".join(
        f" ({f})" for f, on in (("resolved", thread.resolved), ("outdated", thread.outdated)) if on
    )
    lines = [f"Address this review thread on {url}{branch}.", "", f"Thread on {where}{flags}{link}"]
    for c in thread.comments:
        body = strip_control_chars(c.body, keep="\n").strip().split("\n")
        lines.append(f"- {c.author}: {body[0]}")
        lines.extend(f"  {extra}" for extra in body[1:])
    lines += [
        "",
        "Check out the PR branch, make the change the thread asks for (push back in the "
        "thread instead if the request is wrong), run the tests that cover it, commit and "
        "push to the PR branch. Then reply in the thread with what changed and resolve it "
        f"(GraphQL thread id {thread.id}); leave it open if you pushed back.",
    ]
    return "\n".join(lines)


def _job_row_finished(row):
    if row.get("kind") == ROW_CHAIN_HEADER:
        return bool(row.get("all_done"))
    return row.get("state") in TERMINAL_STATES


def list_chain_files(repo_root):
    """Chain prompt files under docs/prompts/ (recursive), for the `H` launcher.
    Mirrors pick_chain_file in scripts/claude-chain: only *-prompt.md files match,
    so chain-step-preamble.md (no such suffix) is never listed."""
    prompts_dir = os.path.join(repo_root, "docs", "prompts")
    paths = glob.glob(os.path.join(prompts_dir, "**", "*-prompt.md"), recursive=True)
    date_re = re.compile(r"(\d{4}-\d{2}-\d{2})-prompt\.md$")
    items = []
    for path in paths:
        rel = os.path.relpath(path, repo_root)
        try:
            text = Path(path).read_text()
        except OSError:
            text = ""
        title = ""
        for line in text.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        title = title or os.path.basename(path)
        m = date_re.search(os.path.basename(path))
        date = m.group(1) if m else ""
        steps = text.count("-----[NEXT_PROMPT]-----") + 1
        items.append({"path": path, "rel": rel, "title": title, "date": date,
                      "steps": steps})
    # Stable composite sort: date descending, then rel ascending, undated last.
    items.sort(key=lambda it: it["rel"])
    items.sort(key=lambda it: it["date"], reverse=True)
    items.sort(key=lambda it: it["date"] == "")
    return items


def chain_launch_cmd(repo_root, path, stop_on_fail=True):
    """argv for `claude-chain <path> [--stop-on-fail]`. The runner is the one
    shipped beside this code (other repos have no scripts/claude-chain); it
    takes its project from the folder it is started in, so `repo_root` is
    only the caller's cwd and does not pick the runner."""
    cmd = [str(SCRIPT_DIR / "claude-chain"), path]
    if stop_on_fail:
        cmd.append("--stop-on-fail")
    return cmd


def chain_launch_log(repo_root, path, now=None):
    """Log path under the same tmp/chain-runs/logs/ dir claude-chain uses for
    Devin step logs. Creates the directory, with the same `*` .gitignore in
    tmp/chain-runs/ that claude-chain's ensure_state_dir writes: in a repo that
    is not a Sarban workspace tmp/ is not ignored, and a run that stops before
    the runner writes its own would leave `tmp/` in git status. `now` is
    injectable for tests."""
    now = now or datetime.datetime.now()
    state_dir = Path(repo_root) / "tmp" / "chain-runs"
    logs_dir = state_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    ignore = state_dir / ".gitignore"
    if not ignore.exists():
        try:
            ignore.write_text("*\n")
        except OSError:
            pass
    stem = Path(path).stem
    return str(logs_dir / f"{stem}-launch-{now.strftime('%Y%m%d-%H%M%S')}.log")
