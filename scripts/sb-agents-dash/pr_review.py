# Part of scripts/sb-agents-dash.py: diff parsing, review threads, approve / reply / resolve.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── PR diff & review threads ──────────────────────────────────────────────

class DiffLine(NamedTuple):
    kind: str
    text: str
    path: str
    old_no: Optional[int]
    new_no: Optional[int]


class ReviewComment(NamedTuple):
    id: int
    author: str
    body: str
    created: str
    url: str


class ReviewThread(NamedTuple):
    id: str
    path: str
    line: Optional[int]
    side: str
    resolved: bool
    outdated: bool
    comments: tuple[ReviewComment, ...]


class PrReviewData(NamedTuple):
    title: str
    author: str
    state: str
    is_draft: bool
    head_ref: str
    base_ref: str
    body: str
    additions: int
    deletions: int
    changed_files: int
    threads: tuple[ReviewThread, ...]
    viewer_login: str = ""
    viewer_is_author: bool = False
    review_decision: str = ""
    approvers: tuple[str, ...] = ()
    my_review: str = ""


class ReviewRow(NamedTuple):
    segments: tuple[tuple[str, str], ...]
    thread_id: Optional[str]
    is_header: bool
    file_idx: Optional[int]


DIFF_FILE_RE = re.compile(r"^diff --git a/(.*) b/(.*)$")
DIFF_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
REVIEW_THREAD_MAX_PAGES = 10
REVIEW_THREAD_INDENT = 8
REVIEW_GUTTER_CELLS = 5
REVIEW_DIVIDER_TITLE = "Other review threads"
REVIEW_THREADS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!,$cursor:String){ "
    "viewer{login} "
    "repository(owner:$owner,name:$name){ pullRequest(number:$number){ "
    "title isDraft state baseRefName headRefName body additions deletions "
    "changedFiles author{login} viewerDidAuthor reviewDecision "
    "latestReviews(first:100){ nodes{ author{login} state } } "
    "reviewThreads(first:100, after:$cursor){ pageInfo{hasNextPage endCursor} "
    "nodes{ id isResolved isOutdated path line originalLine diffSide "
    "comments(first:100){ nodes{ databaseId author{login} body createdAt url } } "
    "} } } } }"
)


def parse_unified_diff(text):
    """DiffLines for a `git diff` / `gh pr diff` text; never raises on odd input."""
    out = []
    path = ""
    old_no = new_no = 0
    old_left = new_left = 0
    lines = (text or "").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    for raw in lines:
        raw = raw.rstrip("\r")
        if raw.startswith("\\"):
            out.append(DiffLine("meta", raw, path, None, None))
            continue
        if old_left > 0 or new_left > 0:
            mark, body = raw[:1], raw[1:]
            if mark == "+":
                out.append(DiffLine("add", body, path, None, new_no))
                new_no += 1
                new_left -= 1
                continue
            if mark == "-":
                out.append(DiffLine("del", body, path, old_no, None))
                old_no += 1
                old_left -= 1
                continue
            if mark in (" ", ""):
                out.append(DiffLine("ctx", body, path, old_no, new_no))
                old_no += 1
                new_no += 1
                old_left -= 1
                new_left -= 1
                continue
            old_left = new_left = 0
        m = DIFF_FILE_RE.match(raw)
        if m:
            old_path, path = m.groups()
            label = path if old_path == path else f"{old_path} → {path}"
            out.append(DiffLine("file", label, path, None, None))
            continue
        m = DIFF_HUNK_RE.match(raw)
        if m:
            old_no, old_left = int(m.group(1)), int(m.group(2) or 1)
            new_no, new_left = int(m.group(3)), int(m.group(4) or 1)
            out.append(DiffLine("hunk", raw, path, None, None))
            continue
        out.append(DiffLine("meta", raw, path, None, None))
    return out


def _gh_call(args, runner, timeout=30):
    """(stdout, err) for a gh invocation; err is "" on success."""
    try:
        proc = runner(
            ["gh", *args], capture_output=True, text=True, timeout=timeout
        )
    except Exception as exc:  # noqa: BLE001 - becomes a status line
        return "", _first_line(exc, "gh failed")
    if proc.returncode != 0:
        return proc.stdout or "", _first_line(
            proc.stderr or proc.stdout or "", "gh failed"
        )
    return proc.stdout or "", ""


def _gh_graphql(query, variables, runner):
    """(data dict, err) for a GraphQL call; variables are passed as typed fields."""
    args = ["api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        if value is None:
            continue
        args += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    stdout, err = _gh_call(args, runner)
    try:
        payload = json.loads(stdout or "{}")
    except ValueError:
        return {}, err or "bad JSON from gh"
    if not isinstance(payload, dict):
        return {}, err or "bad JSON from gh"
    data = payload.get("data")
    errors = payload.get("errors")
    if errors and not isinstance(data, dict):
        first = errors[0] if isinstance(errors, list) and errors else {}
        message = first.get("message") if isinstance(first, dict) else str(errors)
        return {}, _first_line(message or "", "graphql error")
    if err and not isinstance(data, dict):
        return {}, err
    return data or {}, ""


def fetch_pr_diff(url, runner=subprocess.run):
    """(diff text, err) for a PR via `gh pr diff`."""
    stdout, err = _gh_call(["pr", "diff", url], runner, timeout=60)
    return ("", err) if err else (stdout, "")


def _review_comment(node):
    node = node or {}
    return ReviewComment(
        id=int(node.get("databaseId") or 0),
        author=(node.get("author") or {}).get("login") or "ghost",
        body=node.get("body") or "",
        created=node.get("createdAt") or "",
        url=node.get("url") or "",
    )


def pr_review_threads(nodes):
    """ReviewThreads from GraphQL reviewThreads nodes; outdated threads use originalLine."""
    threads = []
    for node in nodes or ():
        if not isinstance(node, dict):
            continue
        line = node.get("line")
        outdated = bool(node.get("isOutdated"))
        if line is None:
            line = node.get("originalLine")
            outdated = True
        comments = tuple(
            _review_comment(c)
            for c in ((node.get("comments") or {}).get("nodes") or ())
        )
        threads.append(ReviewThread(
            id=node.get("id") or "", path=node.get("path") or "", line=line,
            side=node.get("diffSide") or "RIGHT",
            resolved=bool(node.get("isResolved")), outdated=outdated,
            comments=comments,
        ))
    return tuple(threads)


def fetch_pr_review(url, runner=subprocess.run):
    """(PrReviewData or None, err): PR header fields plus every review thread."""
    m = PR_URL_RE.search(url or "")
    if not m:
        return None, "not a PR URL"
    owner, repo, number = m.group(1), m.group(2), int(m.group(3))
    nodes, cursor, pr, viewer = [], None, None, ""
    for _ in range(REVIEW_THREAD_MAX_PAGES):
        data, err = _gh_graphql(
            REVIEW_THREADS_QUERY,
            {"owner": owner, "name": repo, "number": number, "cursor": cursor},
            runner,
        )
        if err:
            return None, err
        node = ((data.get("repository") or {}).get("pullRequest"))
        if not node:
            return None, "PR not found"
        if pr is None:
            pr, viewer = node, (data.get("viewer") or {}).get("login") or ""
        threads = node.get("reviewThreads") or {}
        nodes.extend(threads.get("nodes") or ())
        page = threads.get("pageInfo") or {}
        cursor = page.get("endCursor")
        if not page.get("hasNextPage") or not cursor:
            break
    reviews = [
        ((r.get("author") or {}).get("login") or "", r.get("state") or "")
        for r in ((pr.get("latestReviews") or {}).get("nodes") or ())
        if isinstance(r, dict)
    ]
    return PrReviewData(
        title=pr.get("title") or "",
        author=(pr.get("author") or {}).get("login") or "",
        state=pr.get("state") or "",
        is_draft=bool(pr.get("isDraft")),
        head_ref=pr.get("headRefName") or "",
        base_ref=pr.get("baseRefName") or "",
        body=pr.get("body") or "",
        additions=int(pr.get("additions") or 0),
        deletions=int(pr.get("deletions") or 0),
        changed_files=int(pr.get("changedFiles") or 0),
        threads=pr_review_threads(nodes),
        viewer_login=viewer,
        viewer_is_author=bool(pr.get("viewerDidAuthor")),
        review_decision=pr.get("reviewDecision") or "",
        approvers=tuple(a for a, st in reviews if st == "APPROVED" and a),
        my_review=next((st for a, st in reviews if viewer and a == viewer), ""),
    ), ""


def pr_approval_block(data):
    """Why the viewer can't approve this PR, or "" when they can."""
    if data.viewer_is_author:
        return "You can't approve your own PR"
    if data.my_review == "APPROVED":
        return "You already approved this PR"
    return ""


def approve_pr(url, body, runner=subprocess.run):
    """err ("" on success) after `gh pr review --approve`."""
    args = ["pr", "review", url, "--approve"] + (["--body", body] if body else [])
    return _gh_call(args, runner)[1]


def post_pr_review_reply(owner, repo, number, comment_id, body, runner=subprocess.run):
    """(ReviewComment or None, err) after replying to a review comment."""
    stdout, err = _gh_call([
        "api", f"repos/{owner}/{repo}/pulls/{int(number)}/comments/{comment_id}/replies",
        "-f", f"body={body}",
    ], runner)
    if err:
        return None, err
    try:
        node = json.loads(stdout or "{}")
    except ValueError:
        return None, "bad JSON from gh"
    if not isinstance(node, dict) or not node.get("id"):
        return None, "unexpected reply from gh"
    return ReviewComment(
        id=int(node["id"]),
        author=(node.get("user") or {}).get("login") or "ghost",
        body=node.get("body") or body,
        created=node.get("created_at") or "",
        url=node.get("html_url") or "",
    ), ""


def resolve_pr_review_thread(thread_id, resolved, runner=subprocess.run):
    """err ("" on success) after resolving or reopening a review thread."""
    mutation = "resolveReviewThread" if resolved else "unresolveReviewThread"
    query = (
        f"mutation($id:ID!){{ {mutation}(input:{{threadId:$id}}) "
        "{ thread { isResolved } } }"
    )
    _, err = _gh_graphql(query, {"id": thread_id}, runner)
    return err


def anchor_review_threads(diff_lines, threads):
    """({diff line index: [threads]}, unplaced threads); no line match falls back to the file row."""
    by_line = {}
    file_row = {}
    for i, dl in enumerate(diff_lines):
        if dl.kind == "file":
            file_row.setdefault(dl.path, i)
        elif dl.kind in ("add", "ctx") and dl.new_no is not None:
            by_line.setdefault((dl.path, "RIGHT", dl.new_no), i)
        if dl.kind in ("del", "ctx") and dl.old_no is not None:
            by_line.setdefault((dl.path, "LEFT", dl.old_no), i)
    anchors, unplaced = {}, []
    for thread in threads:
        idx = by_line.get((thread.path, thread.side, thread.line))
        if idx is None:
            idx = file_row.get(thread.path)
        if idx is None:
            unplaced.append(thread)
        else:
            anchors.setdefault(idx, []).append(thread)
    return anchors, unplaced


def _ellipsize(text, cells):
    if display_width(text) <= cells:
        return text
    return fit_cells(text, cells - 1) + "…" if cells > 1 else fit_cells(text, cells)


def _review_location(thread):
    return thread.path if thread.line is None else f"{thread.path}:{thread.line}"


def _review_thread_rows(thread, expanded, width, now, file_idx, show_path=False):
    tid = thread.id
    count = len(thread.comments)
    noun = "comment" if count == 1 else "comments"
    is_open = tid in expanded
    suffix = []
    if thread.resolved:
        suffix.append((" ✓ resolved", "ci.pass"))
    if thread.outdated:
        suffix.append((" ⚠ outdated", "ci.pending"))
    lead = "      ▾ 💬 " if is_open else "      ▸ 💬 "
    where = f"{_review_location(thread)} · " if show_path else ""
    if is_open:
        summary, tone = f"{where}{count} {noun}", "emphasis"
    else:
        first = thread.comments[0] if thread.comments else None
        first_line = (first.body.strip().splitlines() or [""])[0] if first else ""
        who = f"{first.author}: {first_line}" if first else "(empty)"
        summary, tone = f"{where}{count} {noun} · {who}", "muted"
    summary = strip_control_chars(summary, keep="")
    room = width - BTN_CELLS - 1 - display_width(lead) - sum(
        display_width(t) for t, _ in suffix
    )
    segments = [(lead, "thread"), (_ellipsize(summary, max(0, room)), tone), *suffix]
    rows = [ReviewRow(tuple(segments), tid, True, file_idx)]
    if is_open:
        indent = " " * REVIEW_THREAD_INDENT
        body_w = max(1, width - REVIEW_THREAD_INDENT - 2)
        for c in thread.comments:
            age = _jira.age_text(c.created, now)
            head = f"{c.author} · {age}" if age else c.author
            rows.append(ReviewRow(((indent, ""), (head, "emphasis")), tid, False, file_idx))
            for raw in strip_control_chars(c.body, keep="\n").split("\n"):
                for chunk in wrap_cells(raw.expandtabs(4), body_w):
                    rows.append(ReviewRow(((indent, ""), (chunk, "")), tid, False, file_idx))
            rows.append(ReviewRow((("", ""),), tid, False, file_idx))
    return rows


def _review_rule(title, width):
    label = f"── {_ellipsize(title, max(1, width - 5))} "
    return label + "─" * max(0, width - display_width(label))


def pr_review_rows(diff_lines, anchors, unplaced, expanded, width, now):
    """Display rows: diff lines (meta hidden) with threads under their anchors."""
    rows = []
    file_idx = None
    for i, dl in enumerate(diff_lines):
        if dl.kind == "meta":
            continue
        if dl.kind == "file":
            file_idx = len(rows)
            rows.append(ReviewRow(
                ((_review_rule(dl.text, width), "emphasis"),), None, False, file_idx
            ))
        elif dl.kind == "hunk":
            rows.append(ReviewRow(((dl.text, "hunk"),), None, False, file_idx))
        else:
            tone, mark = {"add": ("add", "+"), "del": ("del", "-")}.get(dl.kind, ("", " "))
            number = dl.old_no if dl.kind == "del" else dl.new_no
            gutter = f"{number if number is not None else '':>{REVIEW_GUTTER_CELLS}} "
            text = strip_control_chars(dl.text.expandtabs(4), keep="")
            rows.append(ReviewRow(
                ((gutter, "muted"), (mark, tone), (text, tone)), None, False, file_idx
            ))
        for thread in anchors.get(i, ()):
            rows.extend(_review_thread_rows(thread, expanded, width, now, file_idx))
    if unplaced:
        file_idx = len(rows)
        rows.append(ReviewRow(
            ((_review_rule(REVIEW_DIVIDER_TITLE, width), "emphasis"),), None, False, file_idx
        ))
        for thread in unplaced:
            rows.extend(
                _review_thread_rows(thread, expanded, width, now, file_idx, show_path=True)
            )
    return rows
