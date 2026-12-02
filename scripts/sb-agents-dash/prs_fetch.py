# Part of scripts/sb-agents-dash.py: clock, TableLayout, PR checks, fetch_prs, review channels, Slack token, review store.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

# ── PRs tab ────────────────────────────────────────────────────────────────

TAB_JOBS = "jobs"
TAB_PRS = "prs"
TAB_JIRA = "jira"
TAB_DOCKER = "docker"
TABS = [TAB_JOBS, TAB_PRS, TAB_JIRA, TAB_DOCKER]
ROW_DOCKER = "docker"
# main-screen rows, top to bottom
def format_clock(now=None):
    """Local time as a 24-hour HH:MM:SS string."""
    return (now or datetime.datetime.now()).strftime("%H:%M:%S")


TABS_TOP_Y = 0
TABS_Y = 1
TABS_BASE_Y = 2
MODELS_Y = 3
MSG_Y = 4
# Jobs tab only: the sort / group boxes sit on the rule that marks the table.
VIEW_TOP_Y = 5      # ╭──╮ tops of the boxes
VIEW_Y = 6          # │ sort: age │ │ group: none │
TABLE_TOP_Y = 7     # ─┴──┴─┴───┴─── rule above the table; box bases merge into it
HEADER_Y = 8
SEP_Y = 9
ROWS_Y = 10


class TableLayout(NamedTuple):
    header_y: int
    sep_y: int
    rows_y: int


JOBS_LAYOUT = TableLayout(HEADER_Y, SEP_Y, ROWS_Y)
PLAIN_LAYOUT = TableLayout(5, 6, 7)   # PRs, Jira, zombie mode: no view block
JIRA_FOOTER_HINTS = (
    FooterHint("Enter", "view"), FooterHint("s", "status"), FooterHint("a", "assign"),
    FooterHint("n", "implement"), FooterHint("/", "filter"),
    FooterHint("F", "presets", "preset"), FooterHint(".", "actions", "menu"),
    FooterHint("Space", "select"), FooterHint("o", "browser"),
    FooterHint("!", "active"), FooterHint("c", "current"),
    FooterHint("t", "pin"), FooterHint("e", "expand"), FooterHint("r", "sync"),
    FooterHint("q", "quit"),
)
JIRA_EMPTY_FOOTER_HINTS = {
    "nocreds": (FooterHint("Enter", "set credentials"), FooterHint("S", "settings"),
                FooterHint("q", "quit")),
    "syncing": (FooterHint("r", "sync"), FooterHint("S", "settings"), FooterHint("q", "quit")),
    "empty": (FooterHint("W", "watch key"), FooterHint("r", "sync"),
              FooterHint("S", "settings"), FooterHint("q", "quit")),
    "filtered": JIRA_FOOTER_HINTS,
    "board": JIRA_FOOTER_HINTS,
}
JIRA_MODAL_FOOTER_HINTS = tuple(FooterHint(k, label) for k, label in (
    ("↑↓", "field"), ("Enter", "edit"), ("Space", "toggle"), ("Ctrl-S", "save"),
    ("s", "status"), ("a", "assign"), ("D", "desc"), ("[/]", "prev/next"),
    ("o", "browser"), ("n", "implement"), ("L", "link"), ("P", "PRs"), ("J", "jobs"),
    ("e", "expand"), ("v", "comments"), ("y", "copy"),
))
JIRA_MODAL_FOOTER_TAIL = FooterHint("Esc", "close")
JIRA_DESC_EDITOR_HINT = (
    "Jira wiki markup · Enter=save · Shift-Enter=newline · Esc=discard"
)
JIRA_COMMENT_EDITOR_HINT = (
    "Jira wiki markup · Enter=post · Shift-Enter=newline · Esc=discard"
)
SLACK_REPLY_EDITOR_HINT = (
    "Slack mrkdwn · Enter=send · Shift-Enter=newline · Esc=discard"
)

ROW_PR = "pr"
ROW_PR_SECTION = "pr_section"
ROW_PR_JOB = "pr_job"

# GitHub's search API budget is shared org-wide, so never poll faster than this
# by default. SB_AGENTS_PR_REFRESH_SECS overrides; 0 or less turns it off.
PR_REFRESH_SECS = 180

PR_FIELDS = "number,title,url,repository,isDraft,createdAt,updatedAt,author"
ISSUE_FIELDS = "number,title,url,repository,isPullRequest,createdAt,updatedAt,author"

PR_KINDS = ("mine", "assigned", "review", "involves")
PR_SECTION_TITLES = {
    "mine": "My PRs",
    "assigned": "Assigned to me",
    "review": "Review requested",
    "involves": "Wider scope",
}
PR_PINNED_SECTION_ID = "prsec:pinned"

PR_COLUMN_HEADER = (
    "     State Checks  Repo               #       Age  Author            Title"
)
PR_CHECKS_CELLS = 7
PR_CI_GLYPH = {
    "SUCCESS": "✓", "FAILURE": "✗", "ERROR": "✗", "PENDING": "●", "EXPECTED": "●",
}
PR_REVIEW_GLYPH = {"APPROVED": "A", "CHANGES_REQUESTED": "C", "REVIEW_REQUIRED": "R"}
PR_CI_BAD = ("FAILURE", "ERROR")
PR_CI_PENDING = ("PENDING", "EXPECTED")


def pr_checks_text(pr):
    """
    Fixed PR_CHECKS_CELLS-wide "CI review conflict threads" cell, e.g.
    `✓ A  2⚑`, `✗ R! 1⚑`, `· ·    `. Issues and PRs without state
    data (old caches) render as unknown / blank.
    """
    if pr.get("is_issue"):
        return " " * PR_CHECKS_CELLS
    ci = PR_CI_GLYPH.get(pr.get("ci"), "·")
    review = PR_REVIEW_GLYPH.get(pr.get("review_decision"), "·")
    conflict = "!" if pr.get("mergeable") == "CONFLICTING" else " "
    n = pr.get("unresolved_threads") or 0
    if n <= 0:
        threads = "   "
    elif n < 10:
        threads = f" {n}⚑"
    else:
        threads = f"{min(n, 99)}⚑"
    return f"{ci} {review}{conflict}{threads}"


def pr_card_glyph(pr):
    """Compact PR state for a Jira card badge: `✓A`, `✗`, `●`, `·C`, or `⇡`
    (merged / closed / not in the cache)."""
    if pr is None:
        return "⇡"
    if pr.get("is_issue"):
        return ""
    if pr.get("state") in ("MERGED", "CLOSED"):
        return "⇡"
    ci = pr.get("ci")
    if ci == "SUCCESS":
        glyph = "✓"
    elif ci in PR_CI_BAD or pr.get("mergeable") == "CONFLICTING":
        glyph = "✗"
    elif ci in PR_CI_PENDING:
        glyph = "●"
    else:
        glyph = "·"
    review = pr.get("review_decision")
    return glyph + ("A" if review == "APPROVED" else "C" if review == "CHANGES_REQUESTED" else "")


def pr_checks_tone(pr):
    """
    "bad" (CI failed, changes requested or conflicting), "ok" (CI green
    and approved), "pending" (CI running), "none" (no state data) or
    "mixed" (known but neither clearly good nor bad).
    """
    if pr.get("is_issue"):
        return "none"
    ci, review = pr.get("ci"), pr.get("review_decision")
    if (ci in PR_CI_BAD or review == "CHANGES_REQUESTED"
            or pr.get("mergeable") == "CONFLICTING"):
        return "bad"
    if ci == "SUCCESS" and review == "APPROVED":
        return "ok"
    if ci in PR_CI_PENDING:
        return "pending"
    if ci is None and review is None and pr.get("mergeable") is None:
        return "none"
    return "mixed"


def pr_refresh_secs():
    """PR re-fetch interval in seconds. 0 means auto re-fetch is off."""
    raw = os.environ.get("SB_AGENTS_PR_REFRESH_SECS", "").strip()
    if not raw:
        return PR_REFRESH_SECS
    try:
        secs = float(raw)
    except ValueError:
        return PR_REFRESH_SECS
    return secs if secs > 0 else 0


def gh_search_prs_argv(kind):
    if kind == "assigned":
        return ["gh", "search", "issues", "--assignee=@me", "--state=open",
                "--limit", "100", "--sort", "created", "--order", "desc",
                "--json", ISSUE_FIELDS]
    flag = {
        "mine": "--author=@me",
        "review": "--review-requested=@me",
        "involves": "--involves=@me",
    }[kind]
    return ["gh", "search", "prs", flag, "--state=open", "--limit", "100",
            "--sort", "created", "--order", "desc", "--json", PR_FIELDS]


def normalize_prs(raw, kind):
    """Map `gh search prs --json` items to PR dicts, newest created first."""
    prs = []
    is_issue = kind == "assigned"
    for item in raw or []:
        if is_issue and item.get("isPullRequest"):
            continue
        repo = item.get("repository") or {}
        author = item.get("author") or {}
        prs.append({
            "id": item.get("url", ""),
            "kind": kind,
            "repo": repo.get("nameWithOwner", ""),
            "repo_short": repo.get("name", ""),
            "number": int(item.get("number") or 0),
            "title": item.get("title") or "",
            "url": item.get("url") or "",
            "author": author.get("login") or "",
            "is_draft": False if is_issue else bool(item.get("isDraft")),
            "is_issue": is_issue,
            "created": item.get("createdAt") or "",
            "updated": item.get("updatedAt") or "",
        })
    prs.sort(key=lambda p: p["created"], reverse=True)
    return prs


def fetch_prs(kind, runner=subprocess.run):
    """Returns (list_of_pr_dicts, error_str). Never raises."""
    try:
        proc = runner(
            gh_search_prs_argv(kind), capture_output=True, text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            lines = (proc.stderr or proc.stdout or "").strip().splitlines()
            return [], (lines[0][:80] if lines else "gh failed")
        return normalize_prs(json.loads(proc.stdout or "[]"), kind), ""
    except Exception as exc:  # noqa: BLE001 - the dashboard must never crash on a fetch
        return [], (str(exc).splitlines() or ["gh failed"])[0][:80]


SLACK_REVIEW_LOOKBACK_DAYS = 10
SLACK_API_URL = "https://slack.com/api/"
SLACK_HISTORY_MAX_PAGES = 5
SLACK_CONVERSATIONS_MAX_PAGES = 5
GRAPHQL_BATCH = 50
SLACK_MCP_URL = "https://mcp.slack.com/mcp"
CLAUDE_KEYCHAIN_SERVICE = "Claude Code-credentials"
SLACK_CHANNEL_ID_RE = re.compile(r"^[CG][A-Z0-9]{8,}$")
PR_URL_RE = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
SLACK_USER_RE = re.compile(r"<@(U[A-Z0-9]+)>")
REVIEWERS_LINE_RE = re.compile(r"\*reviewers\*:?[ \t]*([^\n]*)", re.IGNORECASE)
REQUESTED_BY_RE = re.compile(
    r"\*requested by\*:?[ \t]*<@(U[A-Z0-9]+)>", re.IGNORECASE
)
SLACK_REVIEWS_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-slack-reviews.json"
SLACK_MCP_DEFAULT_SERVER = "plugin:slack:slack"
SLACK_SIGNIN_HINT = "Settings › PRs › Slack sign-in"
SLACK_TOKEN_EXPIRED = f"Claude Code Slack login expired — sign in again ({SLACK_SIGNIN_HINT})"
SLACK_NO_TOKEN = f"not signed in to Slack — {SLACK_SIGNIN_HINT}"
SLACK_APPS_URL = "https://api.slack.com/apps"
SLACK_WINDOW_HINTS = ("slack.com",)
SLACK_SIGNIN_CHOICES = (
    ("claude", "Sign in with Slack in the browser (Claude Code login — runs `claude mcp login`)"),
    ("token", "Paste a Slack user token (saved as SLACK_USER_TOKEN in .env)"),
)


def _first_line(exc, fallback, limit=80):
    return (str(exc).splitlines() or [fallback])[0][:limit]


def _iso_utc(epoch):
    return datetime.datetime.fromtimestamp(
        float(epoch), datetime.timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


read_env_file = _helper.read_env_file
workspace_env_path = _helper.workspace_env_path
_env_value = _helper.env_value


REVIEW_CHANNELS_PREF = "review_channels"


def normalize_review_channels(raw):
    """Channel names (no '#') or IDs, blanks dropped, deduped keeping order."""
    out = []
    for c in raw:
        name = str(c).strip().lstrip("#").strip()
        if name and name not in out:
            out.append(name)
    return out


def env_review_channels():
    return normalize_review_channels(_env_value("SB_AGENTS_REVIEW_CHANNELS").split(","))


def review_channel_config(prefs=None):
    """(channels, slack_user_id). The review_channels dash pref wins when it is a list
    (an empty list means none); otherwise SB_AGENTS_REVIEW_CHANNELS (process env, then .env)."""
    prefs = _load_dash_prefs() if prefs is None else prefs
    stored = prefs.get(REVIEW_CHANNELS_PREF)
    channels = normalize_review_channels(stored) if isinstance(stored, list) else env_review_channels()
    return channels, _env_value("slack_user_id")


def _claude_credentials_json(runner=None, credentials_path=None):
    """Raw Claude Code credentials JSON text: macOS keychain, else the file."""
    runner = runner or subprocess.run
    if sys.platform == "darwin":
        try:
            proc = runner(
                ["security", "find-generic-password",
                 "-s", CLAUDE_KEYCHAIN_SERVICE, "-w"],
                capture_output=True, text=True, timeout=10,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        except (OSError, subprocess.SubprocessError):
            pass
    path = credentials_path or Path.home() / ".claude" / ".credentials.json"
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def _claude_slack_entries(runner=None, credentials_path=None):
    """Claude Code mcpOAuth entries for the Slack MCP server, with or without a token."""
    try:
        data = json.loads(_claude_credentials_json(runner, credentials_path))
        return [v for v in (data.get("mcpOAuth") or {}).values()
                if isinstance(v, dict) and v.get("serverUrl") == SLACK_MCP_URL]
    except (ValueError, AttributeError):
        return []


def claude_slack_server_name(runner=None, credentials_path=None):
    """Server name `claude mcp login` takes for Slack: the credentials entry's
    serverName, else the Slack plugin's default."""
    for entry in _claude_slack_entries(runner, credentials_path):
        if entry.get("serverName"):
            return entry["serverName"]
    return SLACK_MCP_DEFAULT_SERVER


def claude_code_slack_token(now=None, runner=None, credentials_path=None):
    """(token, err) from Claude Code's Slack MCP login. Read-only: never refreshes."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    entries = [
        v for v in _claude_slack_entries(runner, credentials_path)
        if v.get("accessToken")
    ]
    if not entries:
        return "", SLACK_NO_TOKEN
    entries.sort(key=lambda v: not (v.get("expiresAt") or v.get("refreshToken")))
    expired = False
    for entry in entries:
        expires_at = entry.get("expiresAt")
        if isinstance(expires_at, (int, float)) and expires_at / 1000 < now.timestamp():
            expired = True
            continue
        return entry["accessToken"], ""
    return "", SLACK_TOKEN_EXPIRED if expired else SLACK_NO_TOKEN


def slack_token(now=None):
    """(token, err): SLACK_USER_TOKEN from env/.env, else Claude Code's login."""
    token = _env_value("SLACK_USER_TOKEN")
    if token:
        return token, ""
    return claude_code_slack_token(now)


def slack_token_source(now=None):
    """Where the Slack token comes from: "env" (SLACK_USER_TOKEN exported in the shell),
    "dotenv" (SLACK_USER_TOKEN in .env), "claude" (Claude Code login), "expired", or ""."""
    if os.environ.get(_helper.SLACK_USER_TOKEN_KEY):
        return "env"
    if read_env_file(workspace_env_path()).get(_helper.SLACK_USER_TOKEN_KEY):
        return "dotenv"
    token, err = claude_code_slack_token(now)
    if token:
        return "claude"
    return "expired" if err == SLACK_TOKEN_EXPIRED else ""


SLACK_SOURCE_LABELS = {
    "env": "SLACK_USER_TOKEN (shell env)", "dotenv": "SLACK_USER_TOKEN (.env)",
    "claude": "Claude Code login", "expired": "Claude Code login expired", "": "not signed in",
}


SLACK_CHANNELS_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-slack-channels.json"
SLACK_SEARCH_MAX_PAGES = 5
REVIEW_CHANNEL_SORTS = ("activity", "name")
REVIEW_CHANNEL_SORT_PREF = "review_channel_sort"
SLACK_ACTIVITY_SOURCE_LABELS = {"search": "your posts", "last_read": "read markers"}


def slack_reviews_cache_path():
    raw = os.environ.get("SB_AGENTS_SLACK_REVIEWS_CACHE", "").strip()
    return Path(raw) if raw else SLACK_REVIEWS_CACHE_FILE


def fresh_review_store():
    return {"version": 1, "identity": {}, "channels": {}, "requests": {}, "prs": {},
            "threads": {}}


def load_review_store(path=None):
    store = fresh_review_store()
    try:
        data = json.loads((path or slack_reviews_cache_path()).read_text())
    except (OSError, ValueError):
        return store
    if not isinstance(data, dict):
        return store
    for key in ("identity", "channels", "requests", "prs", "threads"):
        if isinstance(data.get(key), dict):
            store[key] = data[key]
    if "threads" not in data:
        # pre-threads store: re-read the lookback window once to backfill
        for entry in store["channels"].values():
            if isinstance(entry, dict):
                entry["last_ts"] = ""
    return store


def save_review_store(store, path=None, now=None, live_urls=None):
    """Prune expired requests/threads and orphaned PR entries, then write atomically.

    Threads of PRs in live_urls outlive the lookback; live_urls=None keeps every thread.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cutoff = now.timestamp() - SLACK_REVIEW_LOOKBACK_DAYS * 86400
    if live_urls is not None:
        store["threads"] = {
            url: t for url, t in store["threads"].items()
            if float(t.get("ts") or 0) >= cutoff or url in live_urls
        }
    store["requests"] = {
        url: req for url, req in store["requests"].items()
        if float(req.get("ts") or 0) >= cutoff
    }
    store["prs"] = {
        url: pr for url, pr in store["prs"].items() if url in store["requests"]
    }
    path = path or slack_reviews_cache_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(store))
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def prune_unlisted_channels(store, channels):
    """Drop sync state, requests and threads from channels no longer configured, so a
    channel removed in Settings stops feeding "Assigned to me" on the next fetch."""
    keep = set(channels)
    store["channels"] = {k: v for k, v in store["channels"].items() if k in keep}
    for key in ("requests", "threads"):
        store[key] = {
            url: v for url, v in store[key].items() if v.get("channel") in keep
        }
