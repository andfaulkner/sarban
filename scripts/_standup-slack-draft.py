#!/usr/bin/env python3
"""Render '=== Slack Draft ===' from standup.sh's intermediate files: a
composer-safe paste block wrapped in '=== Paste into Slack ===' / '=== End
paste ===' markers. Invoked by standup.sh after the activity log; never run
directly.

Reads the same tmp/* artifacts _standup-activity-log.py parses (pr_data_*.json,
prdetail_*, jira_assigned_raw, jira_account_id, the commit TSVs, slack/day_*)
rather than importing that module — its filename has a hyphen, which is not a
valid Python import target without importlib machinery, and this script does
not need its day-by-day bucketing, only the flat Bucket A/B/Jira picture.
"""

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")
TICKET_RE = re.compile(r"[A-Z][A-Z0-9]+-[0-9]+")
JIRA_BASE = "https://your-org.atlassian.net/browse/"  # overridden by --jira-domain

# Same state ladder as scripts/_standup-prs.py's cmd_detail, in plain English.
STATE_PHRASES = {
    "OPENED": "PR opened",
    "DRAFT": "Draft PR opened",
    "APPROVED": "PR approved",
    "CHANGES_REQUESTED": "Changes requested",
    "MERGED": "PR merged",
}


def parse_iso(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def eastern_day(dt):
    return dt.astimezone(EASTERN).strftime("%Y-%m-%d")


def day_range(start_dt, end_dt):
    start = datetime.strptime(eastern_day(start_dt), "%Y-%m-%d")
    end = datetime.strptime(eastern_day(end_dt), "%Y-%m-%d")
    days = []
    d = start
    while d <= end:
        days.append(d.strftime("%Y-%m-%d"))
        d += timedelta(days=1)
    return days


def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def load_squad_first_names(coworkers_path):
    """Maps GitHub login -> first name for coworkers-common.md entries marked
    'Same squad: true'. Mirrors scripts/_standup-prs.py's helper of the same
    name so both scripts read the roster identically."""
    names = {}
    if not coworkers_path:
        return names
    try:
        with open(coworkers_path) as f:
            text = f.read()
    except OSError:
        return names
    for entry in re.split(r"\n(?=- )", text):
        name_match = re.match(r"- ([^:\n]+):", entry)
        if not name_match:
            continue
        gh_match = re.search(r"GitHub:\s*(\S+)", entry)
        squad_match = re.search(r"Same squad:\s*(\w+)", entry)
        if not gh_match or not squad_match:
            continue
        if squad_match.group(1).lower() != "true":
            continue
        login = gh_match.group(1)
        if login in ("N/A", "-"):
            continue
        names[login] = name_match.group(1).strip().split()[0]
    return names


def pr_state(data):
    if data.get("mergedAt"):
        return "MERGED"
    if data.get("isDraft", False):
        return "DRAFT"
    if data.get("reviewDecision") == "APPROVED":
        return "APPROVED"
    if data.get("reviewDecision") == "CHANGES_REQUESTED":
        return "CHANGES_REQUESTED"
    return "OPENED"


def ticket_keys(text):
    return TICKET_RE.findall(text or "")


def first_ticket(text):
    keys = ticket_keys(text)
    return keys[0] if keys else None


def load_detail_prs(tmp):
    """(repo, num) -> raw 'gh pr view' JSON, for every PR standup.sh fetched
    detail on (Bucket A and B alike — author.login decides the bucket)."""
    detail_prs = {}
    for path in glob.glob(os.path.join(tmp, "prdetail_*")):
        base = os.path.basename(path)[len("prdetail_"):]
        if "_" not in base:
            continue
        repo, num_str = base.rsplit("_", 1)
        if not num_str.isdigit():
            continue
        data = load_json(path)
        if data is None:
            continue
        detail_prs[(repo, int(num_str))] = data
    return detail_prs


def load_bucket_a_source_keys(tmp):
    """Ticket keys reachable from a Bucket A commit subject or authored PR
    title — every file here only ever contains the current user's own work,
    so no author filtering is needed."""
    texts = []
    for name in ("activity_local_commits.tsv", "activity_unselected_commits.tsv"):
        path = os.path.join(tmp, name)
        if os.path.isfile(path):
            with open(path) as f:
                for line in f:
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) == 4:
                        texts.append(parts[3])
    commits_window = load_json(os.path.join(tmp, "commits_window.json"), default=[]) or []
    for c in commits_window:
        msg = ((c.get("commit") or {}).get("message")) or ""
        texts.append(msg.split("\n")[0])
    for path in glob.glob(os.path.join(tmp, "pr_data_*.json")):
        for pr in load_json(path, default=[]) or []:
            texts.append(pr.get("title") or "")

    keys = set()
    for text in texts:
        keys.update(ticket_keys(text))
    return keys


def load_jira_issues(tmp, window_start_dt, window_end_dt):
    """key -> {summary, status, had_window_comment} for every issue in the
    assignee/updated JQL result, mirroring _standup-activity-log.py's check."""
    jira_raw = load_json(os.path.join(tmp, "jira_assigned_raw"))
    account_id = ""
    account_id_path = os.path.join(tmp, "jira_account_id")
    if os.path.isfile(account_id_path):
        with open(account_id_path) as f:
            account_id = f.read().strip()

    issues = {}
    if not jira_raw or not account_id:
        return issues

    day_set = set(day_range(window_start_dt, window_end_dt))
    for issue in jira_raw.get("issues", []):
        key = issue.get("key", "")
        if not key:
            continue
        f = issue.get("fields", {})
        status = (f.get("status") or {}).get("name", "")
        summary = f.get("summary", "")
        comments = ((f.get("comment") or {}).get("comments")) or []
        had_window_comment = False
        for c in comments:
            author_id = (c.get("author") or {}).get("accountId", "")
            if author_id != account_id:
                continue
            created_dt = parse_iso(c.get("created"))
            if created_dt and eastern_day(created_dt) in day_set:
                had_window_comment = True
                break
        issues[key] = {
            "summary": summary,
            "status": status,
            "had_window_comment": had_window_comment,
        }
    return issues


def squad_reviewer_for(data, squad_names):
    reviewers = [
        r.get("login") or r.get("name")
        for r in (data.get("reviewRequests") or [])
        if (r.get("login") or r.get("name"))
    ]
    for login in reviewers:
        if login in squad_names:
            return squad_names[login]
    return None


def bucket_a_pr_bullets(detail_prs, me, squad_names, window_start_dt, window_end_dt):
    """One bullet per Bucket A PR, sorted so PRs sharing a ticket key sit
    together (requirement C: 'grouped by ticket key'). Returns the bullets
    plus the set of ticket keys they already cover, so standalone ticket
    bullets don't duplicate them.

    Only headlines a PR that was actually created or merged inside the
    window — same predicate _standup-activity-log.py uses to decide
    opened_by_day_repo/merged_by_day_repo membership. A PR that's merely
    still open or was touched (commented, re-reviewed) from before the
    window is real "in progress" work, not something that happened
    yesterday — it surfaces via today_bullets() instead, so nothing here
    is lost, only mislabeled headlines are dropped."""
    rows = []
    for (repo, num), data in detail_prs.items():
        author_login = (data.get("author") or {}).get("login", "")
        if author_login != me:
            continue
        created_dt = parse_iso(data.get("createdAt"))
        merged_dt = parse_iso(data.get("mergedAt"))
        created_in_window = bool(
            created_dt and window_start_dt <= created_dt <= window_end_dt
        )
        merged_in_window = bool(
            merged_dt and window_start_dt <= merged_dt <= window_end_dt
        )
        if not (created_in_window or merged_in_window):
            continue
        title = data.get("title") or ""
        url = data.get("url") or ""
        ticket = first_ticket(title)
        state = pr_state(data)
        phrase = STATE_PHRASES.get(state, "PR opened")
        subject = f"{ticket}: {title}" if ticket else f"{repo}#{num}: {title}"
        squad = squad_reviewer_for(data, squad_names)
        if squad:
            line = f"• {squad}: {phrase} for {subject} {url}"
        else:
            line = f"• {phrase} for {subject} {url}"
        rows.append((ticket or "~", repo, num, line))

    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    covered_tickets = {r[0] for r in rows if r[0] != "~"}
    return [r[3] for r in rows], covered_tickets


def standalone_ticket_bullets(jira_issues, bucket_a_source_keys, covered_tickets):
    """One bullet per qualifying Jira ticket that has no Bucket A PR bullet
    of its own: an in-window comment, or a key seen in a Bucket A commit or
    PR title (requirement C's 'qualifying' definition)."""
    bullets = []
    for key in sorted(jira_issues):
        if key in covered_tickets:
            continue
        info = jira_issues[key]
        if not (info["had_window_comment"] or key in bucket_a_source_keys):
            continue
        summary = info.get("summary") or ""
        subject = f"{key}: {summary}" if summary else key
        bullets.append(f"• {subject} {JIRA_BASE}{key}")
    return bullets


def notable_slack_bullets(tmp):
    """One bullet per Slack message that references a Jira ticket or a
    GitHub PR link — the cheap, deterministic definition of 'notable' for a
    thread the model should carry into the paste block."""
    bullets = []
    seen = set()
    for path in sorted(glob.glob(os.path.join(tmp, "slack", "day_*"))):
        data = load_json(path)
        if not data:
            continue
        for m in data.get("messages", {}).get("matches", []):
            text = (m.get("text") or "").strip()
            if not text:
                continue
            if not (ticket_keys(text) or "/pull/" in text):
                continue
            permalink = m.get("permalink", "")
            dedup_key = (text, permalink)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            # Strip any URL already in the message text — the permalink at
            # the end is the one link this bullet keeps (requirement B).
            snippet_text = re.sub(r"https?://\S+", "", text).strip()
            snippet = " ".join(snippet_text[:160].split())
            line = f"• {snippet} {permalink}".rstrip() if permalink else f"• {snippet}"
            bullets.append(line)
    return bullets


def reviews_bullet(detail_prs, me):
    entries = [
        f"{repo}#{num}"
        for (repo, num), data in sorted(detail_prs.items())
        if (data.get("author") or {}).get("login", "") != me
    ]
    if not entries:
        return None
    return "• Reviews: " + ", ".join(entries)


def today_bullets(detail_prs, me, jira_issues):
    bullets = []
    for (repo, num), data in sorted(detail_prs.items()):
        if (data.get("author") or {}).get("login", "") != me:
            continue
        if data.get("state") != "OPEN":
            continue
        title = data.get("title") or ""
        url = data.get("url") or ""
        ticket = first_ticket(title)
        subject = f"{ticket}: {title}" if ticket else f"{repo}#{num}: {title}"
        bullets.append(f"• Continue {subject} {url}")
    for key in sorted(jira_issues):
        status = (jira_issues[key].get("status") or "").lower()
        if "progress" not in status:
            continue
        summary = jira_issues[key].get("summary") or ""
        subject = f"{key}: {summary}" if summary else key
        bullets.append(f"• Continue {subject} {JIRA_BASE}{key}")
    return bullets


def blocker_bullets(tmp):
    """Parses the plain-text '=== Slack Blocker Signals ===' body standup.sh
    writes to activity_slack_blockers.txt (one 'DATE #channel: text' line,
    optionally followed by an indented permalink line, per message)."""
    path = os.path.join(tmp, "activity_slack_blockers.txt")
    if not os.path.isfile(path):
        return []
    with open(path) as f:
        text = f.read().strip()
    if not text:
        return []

    bullets = []
    lines = text.splitlines()
    i = 0
    header_re = re.compile(r"^\S+\s+\S+\s+#\S+:\s*(.*)$")
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        m = header_re.match(line)
        snippet = m.group(1) if m else line
        permalink = ""
        if i + 1 < len(lines) and lines[i + 1].strip().startswith("http"):
            permalink = lines[i + 1].strip()
            i += 1
        line_out = f"• {snippet} {permalink}".rstrip() if permalink else f"• {snippet}"
        bullets.append(line_out)
        i += 1
    return bullets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmpdir", required=True)
    ap.add_argument("--window-start", required=True, help="ISO8601, e.g. 2026-09-16T00:00:00-04:00")
    ap.add_argument("--window-end", required=True, help="ISO8601, e.g. 2026-09-17T09:15:00-04:00")
    ap.add_argument("--github-username", required=True)
    ap.add_argument("--header-hint", required=True, help="e.g. 'yesterday' or 'since Friday'")
    ap.add_argument("--coworkers", default=None, help="Path to coworkers-common.md")
    ap.add_argument("--jira-domain", default="", help="Jira site host, e.g. your-org.atlassian.net")
    args = ap.parse_args()

    global JIRA_BASE
    if args.jira_domain:
        JIRA_BASE = f"https://{args.jira_domain}/browse/"

    tmp = args.tmpdir
    me = args.github_username
    window_start_dt = parse_iso(args.window_start)
    window_end_dt = parse_iso(args.window_end)
    squad_names = load_squad_first_names(args.coworkers)

    detail_prs = load_detail_prs(tmp)
    bucket_a_source_keys = load_bucket_a_source_keys(tmp)
    jira_issues = load_jira_issues(tmp, window_start_dt, window_end_dt)

    pr_bullets, covered_tickets = bucket_a_pr_bullets(
        detail_prs, me, squad_names, window_start_dt, window_end_dt
    )
    ticket_bullets = standalone_ticket_bullets(jira_issues, bucket_a_source_keys, covered_tickets)
    slack_bullets = notable_slack_bullets(tmp)
    reviews = reviews_bullet(detail_prs, me)

    label = args.header_hint[:1].upper() + args.header_hint[1:] if args.header_hint else "Since last update"

    out = ["=== Slack Draft ===", "", "=== Paste into Slack ===", f"*{label}*"]

    section_bullets = pr_bullets + ticket_bullets + slack_bullets
    if reviews:
        section_bullets.append(reviews)
    if section_bullets:
        out.extend(section_bullets)
    else:
        out.append("• Nothing new to report")

    out.append("*Today*")
    today = today_bullets(detail_prs, me, jira_issues)
    if today:
        out.extend(today)
    else:
        out.append("• (placeholder — fill in today's plan)")

    blockers = blocker_bullets(tmp)
    if blockers:
        out.append("*Blockers*")
        out.extend(blockers)

    out.append("=== End paste ===")
    print("\n".join(out))


if __name__ == "__main__":
    main()
