#!/usr/bin/env python3
"""Render '=== Comprehensive Activity Log ===' from standup.sh's intermediate
files. Invoked by standup.sh when --activity-log is passed; never run directly.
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
BOTS = {"greptile-apps", "unblocked", "github-advanced-security",
        "dependabot", "dependabot[bot]"}


def parse_iso(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def eastern_day(dt):
    return dt.astimezone(EASTERN).strftime("%Y-%m-%d")


def day_heading(day_str):
    d = datetime.strptime(day_str, "%Y-%m-%d")
    return f"### {d.strftime('%A')} {d.strftime('%b')} {d.day}"


def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def flatten_adf(node):
    if isinstance(node, dict):
        if node.get("type") == "text":
            return node.get("text", "")
        parts = [flatten_adf(c) for c in node.get("content", [])]
        text = " ".join(p for p in parts if p)
        return text + " " if node.get("type") == "paragraph" else text
    if isinstance(node, list):
        return " ".join(flatten_adf(n) for n in node)
    return ""


def day_range(cutoff_date, today_date):
    start = datetime.strptime(cutoff_date, "%Y-%m-%d")
    end = datetime.strptime(today_date, "%Y-%m-%d")
    days = []
    d = start
    while d <= end:
        days.append(d.strftime("%Y-%m-%d"))
        d += timedelta(days=1)
    return days


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tmpdir", required=True)
    ap.add_argument("--window-start", required=True, help="ISO8601, e.g. 2026-09-16T00:00:00-04:00")
    ap.add_argument("--window-end", required=True, help="ISO8601, e.g. 2026-09-17T09:15:00-04:00")
    ap.add_argument("--github-username", required=True)
    args = ap.parse_args()

    tmp = args.tmpdir
    me = args.github_username
    cutoff_dt = parse_iso(args.window_start)
    window_end_dt = parse_iso(args.window_end)
    cutoff_date = eastern_day(cutoff_dt)
    today_date = eastern_day(window_end_dt)
    days = day_range(cutoff_date, today_date)
    day_set = set(days)

    referenced_text_blobs = []

    # ─── Local commits: day, repo, sha8, subject ────────────────────────────
    # day -> repo -> {sha8: subject} (ordered by first insertion)
    commits_by_day_repo = {d: {} for d in days}
    local_tsv = os.path.join(tmp, "activity_local_commits.tsv")
    if os.path.isfile(local_tsv):
        with open(local_tsv) as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) != 4:
                    continue
                day, repo, sha, subject = parts
                if day not in day_set:
                    continue
                commits_by_day_repo.setdefault(day, {}).setdefault(repo, {})
                commits_by_day_repo[day][repo][sha] = subject
                referenced_text_blobs.append(subject)

    # ─── GitHub commits in window (bucketed by real Toronto day, deduped) ──
    commits_window = load_json(os.path.join(tmp, "commits_window.json"), default=[])
    for c in commits_window or []:
        repo = ((c.get("repository") or {}).get("name")) or "unknown"
        sha = (c.get("sha") or "")[:8]
        commit = c.get("commit") or {}
        author = commit.get("author") or {}
        dt = parse_iso(author.get("date"))
        msg = commit.get("message") or ""
        subject = msg.split("\n")[0]
        referenced_text_blobs.append(msg)
        if not dt or not sha:
            continue
        day = eastern_day(dt)
        if day not in day_set:
            continue
        commits_by_day_repo.setdefault(day, {}).setdefault(repo, {})
        commits_by_day_repo[day][repo].setdefault(sha, subject)

    # ─── Authored PRs (all-time, per repo — superset used for opened/merged/
    # other-open/filtered) ────────────────────────────────────────────────
    authored_prs = {}  # (repo, num) -> dict
    for path in glob.glob(os.path.join(tmp, "pr_data_*.json")):
        repo = os.path.basename(path)[len("pr_data_"):-len(".json")]
        for pr in load_json(path, default=[]) or []:
            num = pr.get("number")
            if num is None:
                continue
            authored_prs[(repo, num)] = pr
            referenced_text_blobs.append(pr.get("title") or "")

    # ─── Per-PR detail (createdAt/mergedAt/reviews for PRs touched this
    # window, own or others') ────────────────────────────────────────────
    detail_prs = {}  # (repo, num) -> dict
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
        referenced_text_blobs.append(data.get("title") or "")

    # ─── PRs opened / merged that day, per repo ─────────────────────────────
    opened_by_day_repo = {d: {} for d in days}
    merged_by_day_repo = {d: {} for d in days}
    filtered_pr_lines = []
    other_open_prs = []

    for (repo, num), pr in authored_prs.items():
        created_dt = parse_iso(pr.get("createdAt"))
        merged_dt = parse_iso(pr.get("mergedAt"))
        updated_dt = parse_iso(pr.get("updatedAt"))
        title = pr.get("title") or ""
        url = pr.get("url") or ""
        state = pr.get("state") or ""

        merged_day = eastern_day(merged_dt) if merged_dt else None
        merged_in_window = merged_day in day_set if merged_day else False

        created_day = eastern_day(created_dt) if created_dt else None
        if created_day in day_set:
            opened_by_day_repo.setdefault(created_day, {}).setdefault(repo, [])
            opened_by_day_repo[created_day][repo].append((num, title, url))

        if merged_in_window:
            merged_by_day_repo.setdefault(merged_day, {}).setdefault(repo, [])
            context_note = ""
            if created_day and created_day < cutoff_date:
                context_note = f" (opened {created_day}, context only)"
            merged_by_day_repo[merged_day][repo].append((num, title, url, context_note))

        # "Other open" is about surfacing in-flight work regardless of how
        # recently it was touched.
        if state == "OPEN" and created_day and created_day < cutoff_date:
            other_open_prs.append((repo, num, title, url))

        # Only PRs with an in-window signal (touched since the cutoff) are
        # candidates for "excluded as a headline" — otherwise every PR the
        # user has ever authored in every repo (up to the 15-per-repo scan
        # limit) would show up here.
        in_window_signal = bool(updated_dt and cutoff_dt and updated_dt >= cutoff_dt)
        if in_window_signal and not merged_in_window and created_day and created_day < cutoff_date:
            filtered_pr_lines.append(
                f"Filtered: PR #{num} in {repo} excluded as a headline, created {created_day}"
            )

    # ─── Bucket B PRs reviewed that day (+ filtered pre-window reviews) ────
    reviewed_by_day_repo = {d: {} for d in days}
    filtered_review_lines = []
    seen_reviewed = set()  # (day, repo, num) — collapse multiple review events
    seen_filtered_review = set()  # (repo, num) — one pre-window notice per PR

    for (repo, num), data in detail_prs.items():
        author_login = (data.get("author") or {}).get("login", "")
        bucket = "B" if author_login != me else "A"
        if bucket != "B":
            continue
        title = data.get("title") or ""
        url = data.get("url") or ""
        for rv in data.get("reviews") or []:
            rlogin = (rv.get("author") or {}).get("login", "")
            if rlogin != me or rlogin in BOTS:
                continue
            submitted_dt = parse_iso(rv.get("submittedAt"))
            if not submitted_dt:
                continue
            submitted_day = eastern_day(submitted_dt)
            if submitted_day in day_set:
                key = (submitted_day, repo, num)
                if key in seen_reviewed:
                    continue
                seen_reviewed.add(key)
                reviewed_by_day_repo.setdefault(submitted_day, {}).setdefault(repo, [])
                reviewed_by_day_repo[submitted_day][repo].append((num, title, author_login, url))
            elif submitted_day < cutoff_date and (repo, num) not in seen_filtered_review:
                seen_filtered_review.add((repo, num))
                filtered_review_lines.append(
                    f"Filtered: review by you on PR #{num} in {repo} excluded, "
                    f"submitted {rv.get('submittedAt')}"
                )

    # ─── PRs awaiting review (dependabot collapsed) ─────────────────────────
    awaiting = load_json(os.path.join(tmp, "review_awaiting.json"), default=[]) or []
    awaiting_lines = []
    dependabot_count = 0
    for pr in awaiting:
        author_login = (pr.get("author") or {}).get("login", "") or ""
        if author_login in BOTS and "dependabot" in author_login:
            dependabot_count += 1
            continue
        repo_name = ((pr.get("repository") or {}).get("name")) or "unknown"
        draft = " (draft)" if pr.get("isDraft") else ""
        awaiting_lines.append(
            f"  #{pr.get('number')} [{repo_name}] {pr.get('title')}{draft}\n"
            f"    URL: {pr.get('url')}"
        )
        referenced_text_blobs.append(pr.get("title") or "")
    if dependabot_count:
        awaiting_lines.append(f"  Dependabot PRs awaiting review: {dependabot_count}")

    # ─── Uncommitted / unpushed (verbatim passthrough) ──────────────────────
    uncommitted_path = os.path.join(tmp, "activity_uncommitted_unpushed.txt")
    uncommitted_text = ""
    if os.path.isfile(uncommitted_path):
        with open(uncommitted_path) as f:
            uncommitted_text = f.read().rstrip("\n")

    # ─── Commits in unselected repos + worktrees (G4/G6/D9), flat by repo ───
    unselected_by_repo = {}  # repo -> [(sha, subject), ...]
    unselected_tsv = os.path.join(tmp, "activity_unselected_commits.tsv")
    if os.path.isfile(unselected_tsv):
        with open(unselected_tsv) as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) != 4:
                    continue
                day, repo, sha, subject = parts
                if day not in day_set:
                    continue
                unselected_by_repo.setdefault(repo, []).append((sha, subject))
                referenced_text_blobs.append(subject)

    # ─── Slack messages, bucketed by real Toronto day of the message ts ─────
    slack_by_day = {d: [] for d in days}
    for path in glob.glob(os.path.join(tmp, "slack", "day_*")):
        data = load_json(path)
        if not data:
            continue
        for m in data.get("messages", {}).get("matches", []):
            try:
                ts = float(m.get("ts", 0))
            except (TypeError, ValueError):
                continue
            dt = datetime.fromtimestamp(ts, tz=ZoneInfo("UTC"))
            day = eastern_day(dt)
            if day not in day_set:
                continue
            hhmm = dt.astimezone(EASTERN).strftime("%H:%M")
            channel = (m.get("channel") or {}).get("name", "unknown")
            text = " ".join((m.get("text") or "")[:200].split())
            permalink = m.get("permalink", "")
            line = f"Slack: {hhmm} #{channel}: {text}"
            if permalink:
                line += f" ({permalink})"
            slack_by_day[day].append(line)

    # ─── Jira: assigned + updated, grouped by comment day; filtered check ───
    jira_by_day = {d: [] for d in days}
    filtered_jira_lines = []
    jira_raw = load_json(os.path.join(tmp, "jira_assigned_raw"))
    account_id_path = os.path.join(tmp, "jira_account_id")
    account_id = ""
    if os.path.isfile(account_id_path):
        with open(account_id_path) as f:
            account_id = f.read().strip()

    referenced_ids = set()
    for blob in referenced_text_blobs:
        referenced_ids.update(TICKET_RE.findall(blob or ""))

    if jira_raw and account_id:
        for issue in jira_raw.get("issues", []):
            key = issue.get("key", "")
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
                if not created_dt:
                    continue
                day = eastern_day(created_dt)
                if day not in day_set:
                    continue
                had_window_comment = True
                body_text = " ".join(flatten_adf(c.get("body") or {}).split())[:300]
                jira_by_day.setdefault(day, []).append(
                    f"Jira: {key} | {status} | {summary} — comment: {body_text}"
                )
            if not had_window_comment and key not in referenced_ids:
                filtered_jira_lines.append(
                    f"Filtered: {key} excluded, no user activity in window"
                )

    # ─── Render ──────────────────────────────────────────────────────────────

    out = ["=== Comprehensive Activity Log ==="]

    for day in days:
        repos = set()
        repos.update(commits_by_day_repo.get(day, {}).keys())
        repos.update(opened_by_day_repo.get(day, {}).keys())
        repos.update(merged_by_day_repo.get(day, {}).keys())
        repos.update(reviewed_by_day_repo.get(day, {}).keys())

        out.append("")
        out.append(day_heading(day))

        for repo in sorted(repos):
            commits = commits_by_day_repo.get(day, {}).get(repo, {})
            opened = opened_by_day_repo.get(day, {}).get(repo, [])
            merged = merged_by_day_repo.get(day, {}).get(repo, [])
            reviewed = reviewed_by_day_repo.get(day, {}).get(repo, [])

            out.append("")
            out.append(
                f"**{repo}** ({len(commits)} commits, {len(opened)} PRs opened, "
                f"{len(merged)} PRs merged)"
            )
            for sha, subject in commits.items():
                out.append(f"  - {sha} {subject}")
            for num, title, url in opened:
                out.append(f"  - PR #{num} opened: {title} {url}")
            for num, title, url, context_note in merged:
                out.append(f"  - PR #{num} merged: {title} {url}{context_note}")
            for num, title, author_login, url in reviewed:
                out.append(f"  - Reviewed (bucket B): #{num} {title} by {author_login} {url}")

        for line in slack_by_day.get(day, []):
            out.append(line)
        for line in jira_by_day.get(day, []):
            out.append(line)

    if uncommitted_text:
        out.append("")
        out.append("**Uncommitted / unpushed**")
        out.append(uncommitted_text)

    if unselected_by_repo:
        out.append("")
        out.append("**Commits In Unselected Repos**")
        for repo in sorted(unselected_by_repo):
            out.append(f"  [{repo}] (not in selected-repos.txt)")
            for sha, subject in unselected_by_repo[repo]:
                out.append(f"    - {sha} {subject}")

    if other_open_prs:
        out.append("")
        out.append("**Other open PRs (pre-window)**")
        for repo, num, title, url in other_open_prs:
            out.append(f"  - PR #{num} in {repo}: {title} {url}")

    if awaiting_lines:
        out.append("")
        out.append("**PRs awaiting your review**")
        out.extend(awaiting_lines)

    filtered_all = filtered_pr_lines + filtered_review_lines + filtered_jira_lines
    if filtered_all:
        out.append("")
        out.extend(filtered_all)

    print("\n".join(out))


if __name__ == "__main__":
    main()
