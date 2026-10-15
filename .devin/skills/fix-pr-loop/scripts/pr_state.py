#!/usr/bin/env python3
"""One-call PR convergence gate: checks, review threads, conflicts; optional bounded wait."""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field

# Org-wide GitHub API quota is shared across sessions; never poll faster than this.
MIN_INTERVAL = 120
DEFAULT_TIMEOUT = 1800
MAX_TIMEOUT = 3600

QUERY = """
query($owner:String!,$repo:String!,$number:Int!){
  repository(owner:$owner,name:$repo){
    pullRequest(number:$number){
      url headRefName baseRefName isDraft mergeable mergeStateStatus
      author{login}
      commits(last:1){nodes{commit{oid statusCheckRollup{state contexts(first:100){nodes{
        __typename
        ... on CheckRun{name status conclusion detailsUrl isRequired(pullRequestNumber:$number)}
        ... on StatusContext{context state targetUrl isRequired(pullRequestNumber:$number)}
      }}}}}}
      reviewThreads(first:100){nodes{isResolved isOutdated comments(first:50){nodes{author{login}}}}}
      latestReviews(first:50){nodes{state author{login}}}
    }
  }
}
"""

URL_RE = re.compile(r"^https://github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)(?:[/?#].*)?$")
SHORT_RE = re.compile(r"^([^/\s#]+)/([^/\s#]+)#(\d+)$")

PASSING_CONCLUSIONS = {"SUCCESS", "NEUTRAL"}
PENDING_STATES = {"PENDING", "EXPECTED"}
PASSING_STATES = {"SUCCESS"}

SOURCE_BY_LOGIN = {
    "devin-ai-integration": "devin",
    "unblocked": "unblocked",
    **dict.fromkeys(
        ["github-advanced-security", "copilot-pull-request-reviewer", "copilot", "github-actions"],
        "github",
    ),
    **dict.fromkeys(
        ["cbmicrofrontends", "dependabot", "renovate", "greptile-apps", "sonarcloud",
         "codecov", "greenkeeper"],
        "bot",
    ),
}
SOURCES = ("devin", "unblocked", "github", "bot", "human")


@dataclass
class Pr:
    repo: str
    number: int
    url: str
    head_ref: str
    base_ref: str
    head_sha: str
    author: str
    is_draft: bool
    mergeable: str
    merge_state_status: str


@dataclass
class FailingCheck:
    name: str
    url: str
    required: bool
    conclusion: str


@dataclass
class Checks:
    total: int = 0
    passing: int = 0
    failing: int = 0
    pending: int = 0
    skipped: int = 0
    failing_names: list[str] = field(default_factory=list)
    pending_names: list[str] = field(default_factory=list)
    failing_checks: list[FailingCheck] = field(default_factory=list)


@dataclass
class Threads:
    unresolved: int = 0
    needs_action: int = 0
    by_source: dict[str, int] = field(default_factory=lambda: dict.fromkeys(SOURCES, 0))


@dataclass
class Reviews:
    changes_requested_by: list[str] = field(default_factory=list)
    approved_by: list[str] = field(default_factory=list)


def die(msg: str, code: int = 2):
    print(msg, file=sys.stderr)
    sys.exit(code)


def parse_target(target: str):
    m = URL_RE.match(target) or SHORT_RE.match(target)
    if not m:
        return None
    return m.group(1), m.group(2), int(m.group(3))


def clamp_interval(requested: int, min_interval: int | None = None) -> int:
    if min_interval is None:
        min_interval = int(os.environ.get("PR_STATE_MIN_INTERVAL", MIN_INTERVAL))
    return max(requested, min_interval)


def clamp_timeout(requested: int) -> int:
    return max(0, min(requested, MAX_TIMEOUT))


def classify_check(node: dict) -> str:
    """Return 'passing' | 'failing' | 'pending' | 'skipped'."""
    if node.get("__typename") == "StatusContext":
        state = node.get("state")
        if state in PASSING_STATES:
            return "passing"
        if state in PENDING_STATES:
            return "pending"
        return "failing"
    if node.get("status") != "COMPLETED":
        return "pending"
    conclusion = node.get("conclusion")
    if conclusion in PASSING_CONCLUSIONS:
        return "passing"
    if conclusion == "SKIPPED":
        return "skipped"
    return "failing"


def thread_source(login: str) -> str:
    return SOURCE_BY_LOGIN.get(login.removesuffix("[bot]"), "human")


def login_of(node: dict | None) -> str:
    return ((node or {}).get("author") or {}).get("login", "")


def summarize_checks(nodes: list[dict]) -> Checks:
    checks = Checks()
    for n in nodes:
        is_status = n.get("__typename") == "StatusContext"
        name = (n.get("context") if is_status else n.get("name")) or ""
        kind = classify_check(n)
        checks.total += 1
        if kind == "passing":
            checks.passing += 1
        elif kind == "skipped":
            checks.skipped += 1
        elif kind == "pending":
            checks.pending += 1
            checks.pending_names.append(name)
        else:
            checks.failing += 1
            checks.failing_names.append(name)
            checks.failing_checks.append(FailingCheck(
                name=name,
                url=(n.get("targetUrl") if is_status else n.get("detailsUrl")) or "",
                required=bool(n.get("isRequired")),
                conclusion=(n.get("state") if is_status else n.get("conclusion")) or "",
            ))
    checks.failing_names.sort()
    checks.pending_names.sort()
    return checks


def summarize_threads(nodes: list[dict], pr_author: str) -> Threads:
    threads = Threads()
    for t in nodes:
        if t.get("isResolved"):
            continue
        comments = (t.get("comments") or {}).get("nodes") or []
        threads.unresolved += 1
        threads.by_source[thread_source(login_of(comments[0]) if comments else "")] += 1
        if (login_of(comments[-1]) if comments else "") != pr_author:
            threads.needs_action += 1
    return threads


def summarize_reviews(nodes: list[dict]) -> Reviews:
    reviews = Reviews()
    for r in nodes:
        if r.get("state") == "CHANGES_REQUESTED":
            reviews.changes_requested_by.append(login_of(r))
        elif r.get("state") == "APPROVED":
            reviews.approved_by.append(login_of(r))
    return reviews


def fetch_node(owner: str, repo: str, number: int) -> dict:
    gh = os.environ.get("GH_BIN") or "gh"
    cmd = [gh, "api", "graphql", "-f", f"query={QUERY}", "-F", f"owner={owner}",
           "-F", f"repo={repo}", "-F", f"number={number}"]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as e:
        die(f"cannot run gh: {e}")
    if res.returncode != 0:
        die(res.stderr.strip() or "gh api graphql failed")
    try:
        node = json.loads(res.stdout)["data"]["repository"]["pullRequest"]
    except (ValueError, KeyError, TypeError):
        die("unexpected gh response (PR not found?)")
    if not node:
        die(f"PR {owner}/{repo}#{number} not found")
    return node


def build_state(node: dict, owner: str, repo: str, number: int):
    commit_nodes = (node.get("commits") or {}).get("nodes") or []
    commit = (commit_nodes[0] if commit_nodes else {}).get("commit") or {}
    rollup = commit.get("statusCheckRollup")
    check_nodes = ((rollup or {}).get("contexts") or {}).get("nodes") or []
    pr = Pr(
        repo=f"{owner}/{repo}",
        number=number,
        url=node.get("url") or f"https://github.com/{owner}/{repo}/pull/{number}",
        head_ref=node.get("headRefName") or "",
        base_ref=node.get("baseRefName") or "",
        head_sha=commit.get("oid") or "",
        author=login_of(node),
        is_draft=bool(node.get("isDraft")),
        mergeable=node.get("mergeable") or "UNKNOWN",
        merge_state_status=node.get("mergeStateStatus") or "",
    )
    checks = summarize_checks(check_nodes)
    threads = summarize_threads((node.get("reviewThreads") or {}).get("nodes") or [], pr.author)
    reviews = summarize_reviews((node.get("latestReviews") or {}).get("nodes") or [])
    return pr, checks, threads, reviews


def blockers_for(pr: Pr, checks: Checks, threads: Threads) -> list[str]:
    blockers = []
    if pr.mergeable == "CONFLICTING":
        blockers.append("conflicts")
    if checks.failing:
        blockers.append("checks_failing")
    if checks.pending:
        blockers.append("checks_pending")
    if threads.unresolved:
        blockers.append("threads_unresolved")
    return blockers


def render(pr, checks, threads, reviews, waited: int, timed_out: bool) -> dict:
    blockers = blockers_for(pr, checks, threads)
    human_gates = []
    if reviews.changes_requested_by:
        human_gates.append("changes_requested")
    if pr.is_draft:
        human_gates.append("draft")
    checks_out = asdict(checks)
    checks_out["failing"] = checks_out.pop("failing_checks") and [
        asdict(c) for c in checks.failing_checks
    ] or []
    checks_out = {**asdict(checks), "failing": checks.failing, "failing_checks": None}
    del checks_out["failing_checks"]
    checks_out["failing"] = checks.failing
    return {
        "pr": asdict(pr),
        "checks": checks_out,
        "threads": asdict(threads),
        "reviews": asdict(reviews),
        "clean": not blockers,
        "blockers": blockers,
        "human_gates": human_gates,
        "waited_seconds": waited,
        "timed_out": timed_out,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("target")
    ap.add_argument("--wait", action="store_true")
    ap.add_argument("--interval", type=int, default=MIN_INTERVAL)
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    ap.add_argument("--pretty", action="store_true")
    args = ap.parse_args()

    parsed = parse_target(args.target)
    if not parsed:
        die("usage: pr_state.py <PR URL | owner/repo#N> [--wait] [--interval SECS] "
            "[--timeout SECS] [--pretty]")
    owner, repo, number = parsed
    interval = clamp_interval(args.interval)
    timeout = clamp_timeout(args.timeout)

    start = time.monotonic()
    timed_out = False
    while True:
        state = build_state(fetch_node(owner, repo, number), owner, repo, number)
        checks = state[1]
        if not args.wait or checks.pending == 0:
            break
        elapsed = time.monotonic() - start
        if elapsed + interval > timeout:
            timed_out = True
            break
        print(f"waiting: {checks.pending} pending ({', '.join(checks.pending_names)}), "
              f"next poll in {interval}s", file=sys.stderr)
        time.sleep(interval)
    waited = int(time.monotonic() - start) if args.wait else 0

    out = render(*state, waited, timed_out)
    print(json.dumps(out, indent=2 if args.pretty else None))
    if timed_out:
        return 3
    return 0 if out["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
