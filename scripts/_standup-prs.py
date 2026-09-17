#!/usr/bin/env python3
"""PR-related JSON-to-text formatters for standup.sh.

Extracted from inline `python3 -c` blocks that broke on this Python version:
an f-string expression can't contain a backslash-escaped quote
(`f"{pr[\"number\"]}"` is a SyntaxError), and the three affected blocks were
wrapped in `2>/dev/null || true`, so the breakage was silent (G1-G3). Keeping
this logic in a real file makes it something `python3 -m py_compile` can
catch, and something a test can run directly instead of only via the shell.
"""

import argparse
import json
import re
import sys

BOTS = {
    "greptile-apps",
    "unblocked",
    "github-advanced-security",
    "dependabot",
    "dependabot[bot]",
}


def load_squad_first_names(coworkers_path):
    """Maps GitHub login -> first name for coworkers-common.md entries marked
    'Same squad: true'. Returns {} if the file is missing or unreadable."""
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


def cmd_created(args):
    prs = json.load(sys.stdin)
    for pr in prs:
        repo = (pr.get("repository") or {}).get("name", "unknown")
        draft = " (draft)" if pr.get("isDraft") else ""
        print(f"  #{pr['number']} [{repo}] {pr['state']}{draft} created={pr['createdAt']}")
        print(f"    URL: {pr['url']}")


def cmd_created_ids(args):
    prs = json.load(sys.stdin)
    for pr in prs:
        repo = (pr.get("repository") or {}).get("name", "unknown")
        print(f"{repo},{pr['number']}")


def cmd_detail(args):
    data = json.load(sys.stdin)
    squad_names = load_squad_first_names(args.coworkers)

    author = (data.get("author") or {}).get("login", "")
    state_raw = data.get("state", "")
    created = data.get("createdAt", "")
    merged = data.get("mergedAt") or "-"
    merged_by = (data.get("mergedBy") or {}).get("login") or "-"
    bucket = "A" if author == args.me else "B"

    checks = data.get("statusCheckRollup") or []
    total = len(checks)
    success = sum(
        1
        for c in checks
        if (c.get("conclusion") or c.get("state") or "").upper() in ("SUCCESS", "NEUTRAL")
    )

    rr = data.get("reviewRequests") or []
    reviewers = [
        r.get("login") or r.get("name")
        for r in rr
        if (r.get("login") or r.get("name")) and (r.get("login") or r.get("name")) not in BOTS
    ]
    rev_str = ", ".join(reviewers) if reviewers else "-"

    if data.get("mergedAt"):
        state = "MERGED"
    elif data.get("isDraft", False):
        state = "DRAFT"
    elif data.get("reviewDecision") == "APPROVED":
        state = "APPROVED"
    elif data.get("reviewDecision") == "CHANGES_REQUESTED":
        state = "CHANGES_REQUESTED"
    else:
        state = "OPENED"

    squad_reviewer_names = sorted({squad_names[r] for r in reviewers if r in squad_names})
    squad_str = ", ".join(squad_reviewer_names) if squad_reviewer_names else "-"

    print(
        f"#{args.num} {args.repo} | {state_raw} | author={author} | created={created} | "
        f"merged={merged} by={merged_by} | bucket={bucket} | state={state} | "
        f"checks={success}/{total} | reviewers={rev_str} | squad_reviewers={squad_str}"
    )
    for rv in data.get("reviews") or []:
        rlogin = (rv.get("author") or {}).get("login", "")
        if rlogin != args.me or rlogin in BOTS:
            continue
        print(f"  review: {rv.get('state', '')} {rv.get('submittedAt', '')}")


def _load_json_file(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def cmd_reviewed(args):
    """Merges formal reviews (reviewed-by) with comment-only PRs (G8) into one
    'PRs reviewed:' block, deduplicated by (repo, number). Formal reviews win
    on overlap; comment-only entries are marked '(comments only)'."""
    reviewed_nodes = _load_json_file(args.reviewed) or []
    commenter_prs = _load_json_file(args.commenter) or []

    merged = {}
    for node in reviewed_nodes:
        repo = (node.get("repository") or {}).get("name", "unknown")
        key = (repo, node.get("number"))
        merged[key] = {
            "repo": repo,
            "number": node.get("number"),
            "state": node.get("state", ""),
            "title": node.get("title", ""),
            "url": node.get("url", ""),
            "comments_only": False,
        }
    for pr in commenter_prs:
        repo = (pr.get("repository") or {}).get("name", "unknown")
        key = (repo, pr.get("number"))
        if key in merged:
            continue
        merged[key] = {
            "repo": repo,
            "number": pr.get("number"),
            "state": pr.get("state", ""),
            "title": pr.get("title", ""),
            "url": pr.get("url", ""),
            "comments_only": True,
        }

    ids = [f"{item['repo']},{item['number']}" for item in merged.values()]
    if args.ids_out:
        with open(args.ids_out, "w") as f:
            f.write("\n".join(ids))
            if ids:
                f.write("\n")

    if merged:
        print("PRs reviewed:")
        for item in merged.values():
            suffix = " (comments only)" if item["comments_only"] else ""
            print(
                f"  #{item['number']} [{item['state']}] {item['title']} "
                f"({item['repo']}) — {item['url']}{suffix}"
            )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="subcommand", required=True)

    sub.add_parser("created", help="Format gh search prs --author output for prs_created")
    sub.add_parser("created-ids", help="Emit repo,number pairs from the same input")

    p_detail = sub.add_parser("detail", help="Format one gh pr view JSON blob for PR Detail")
    p_detail.add_argument("repo")
    p_detail.add_argument("num")
    p_detail.add_argument("me")
    p_detail.add_argument("--coworkers", default=None, help="Path to coworkers-common.md")

    p_reviewed = sub.add_parser("reviewed", help="Merge reviewed-by + commenter PRs")
    p_reviewed.add_argument("--reviewed", required=True, help="JSON array of reviewed-by nodes")
    p_reviewed.add_argument("--commenter", required=True, help="JSON array of commenter PRs")
    p_reviewed.add_argument("--ids-out", required=True, help="Where to write repo,number pairs")

    args = ap.parse_args()
    {
        "created": cmd_created,
        "created-ids": cmd_created_ids,
        "detail": cmd_detail,
        "reviewed": cmd_reviewed,
    }[args.subcommand](args)


if __name__ == "__main__":
    main()
