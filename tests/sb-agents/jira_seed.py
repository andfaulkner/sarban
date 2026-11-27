#!/usr/bin/env python3
"""Seed an isolated Jira-tab board for the sb-agents dash and serve a fake Jira.

  jira_seed.py --root PATH --state ok|hang|auth|rate|down [--cache auto|none|ghost|full] [--cl 1|2|3]

Writes every fixture under ROOT (home/.claude prefs, jobs, sidecar, pins, PR
cache, Jira cache, env file), writes the fake server base URL to ROOT/run/port,
then serves until killed. Nothing outside ROOT is read or written.
"""

import argparse
import datetime
import importlib.util
import json
import os
import shutil
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: F401
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
_root_arg = argparse.ArgumentParser(add_help=False)
_root_arg.add_argument("--root", type=Path)
_early, _ = _root_arg.parse_known_args()
ROOT = (_early.root or HERE).resolve()
sys.path.insert(0, str(HERE))
import fake_jira  # noqa: E402
from fake_jira import ME, OTHER, raw_issue, raw_comment  # noqa: E402

spec = importlib.util.spec_from_file_location("cbjira", REPO / "scripts" / "sb-agents-jira.py")
cbjira = importlib.util.module_from_spec(spec)
os.environ["CB_AGENTS_JIRA_CACHE"] = str(ROOT / "state" / "jira-cache.json")
spec.loader.exec_module(cbjira)

BOB = {"accountId": "712020:bob", "displayName": "Bob Stone"}
NOW = time.time()


def ts(days_ago=0.0, hours_ago=0.0):
    t = NOW - days_ago * 86400 - hours_ago * 3600
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.000+0000")


SPRINT = [{"id": 1234, "name": "PAYM 2026-20", "state": "active"}]
WIKI = "\n".join(
    ["h2. Background",
     "The checkout widget drops the retry token when the gateway answers 202.",
     "Customers see a spinner that never resolves; support has 14 open cases.",
     "",
     "h2. Steps to reproduce",
     "# Open a reservation with a stored card",
     "# Click *Charge now*",
     "# Throttle the network to Slow 3G",
     "# Observe the spinner",
     "",
     "h2. Expected",
     "* Widget retries with the same idempotency key",
     "* Spinner resolves within 10s",
     "* Error banner on final failure",
     "",
     "h2. Snippet",
     "{code:java}",
     "public Result charge(Request r) {",
     "    String key = r.idempotencyKey();",
     "    for (int i = 0; i < 3; i++) {",
     "        Result res = gateway.submit(r, key);",
     "        if (res.isFinal()) return res;",
     "    }",
     "    throw new ChargeTimeout(key);",
     "}",
     "{code}",
     "",
     "h2. Gateway responses",
     "||Code||Meaning||Action||",
     "|200|Captured|Done|",
     "|202|Accepted, pending|Poll|",
     "|402|Declined|Show banner|",
     "|504|Gateway timeout|Retry|",
     "",
     "h2. Notes",
     "* See {{PaymentRetryPolicy}} for backoff",
     "* Related: [PAYM-12|https://example.com/browse/PAYM-12]",
     "",
     "h2. Rollout",
     "* Behind flag {{payments.retry-token}}",
     "* Stage first, then prod-us2"])
assert len(WIKI.splitlines()) >= 40, len(WIKI.splitlines())

TYPES = ["Task", "Story", "Bug", "Improvement", "Sub-task", "Epic"]
PRIOS = ["Blocker", "Critical", "Major", "Standard", "Minor", "Trivial"]
LONG = ("Checkout widget retries the charge with a stale idempotency token after the gateway "
        "answers 202 and leaves the spinner running forever")


def build_issues(include_ghost):
    def mk(*args, **kw):
        kw.setdefault("created", ts(13))
        return raw_issue(*args, **kw)

    out = []
    for i in range(1, 7):
        out.append(mk("PAYM-%d" % (100 + i), summary="Ready item %d: refund flow polish" % i,
                      status="Ready for Development", status_category="new",
                      issue_type=TYPES[i % 4], priority=PRIOS[i % 6], updated=ts(1)))
    for i in range(1, 33):
        key = "PAYM-%d" % (200 + i)
        out.append(mk(key, summary="In-progress item %d: webhook retry handling" % i,
                      issue_type=TYPES[i % 6], priority=PRIOS[(i // 2) % 6],
                      updated=ts(0.2 * (i % 5) + 0.1),
                      labels=["payments"] if i % 4 == 0 else (), sprint=SPRINT if i % 3 == 0 else None))
    by_key = {i["key"]: i for i in out}

    def put(key, **kw):
        old = by_key[key]["fields"]
        new = mk(key, **kw)
        by_key[key]["fields"] = new["fields"]
        return by_key[key]

    # kitchen sink #1 (In Progress, current + stale + PR + 2 jobs)
    put("PAYM-207", summary=LONG[:120].ljust(120, "."), issue_type="Bug", priority="Blocker",
        labels=["payments", "widget", "regression"], sprint=SPRINT,
        parent=("PAYM-90", "Payments reliability epic"), description=WIKI,
        updated=ts(12), feature_flag="payments.retry-token")
    put("PAYM-208", summary="Pinned item: audit the ledger export", issue_type="Task",
        priority="Major", updated=ts(0.5))
    put("PAYM-209", summary="日本語のサマリー テスト 決済ウィジェット", issue_type="Story",
        priority="Major", updated=ts(0.5), description="CJK summary")
    put("PAYM-210", summary="Fix 🔥 hot path ✅ done", issue_type="Bug", priority="Critical",
        updated=ts(0.5), description="emoji summary")
    put("PAYM-211", summary="No description on this one", issue_type="Task",
        priority="Standard", updated=ts(0.5), description="")
    put("PAYM-212", summary="Sub-task of the retry epic", issue_type="Sub-task",
        priority="Minor", updated=ts(0.5), parent=("PAYM-90", "Payments reliability epic"),
        description="child")
    # blocked
    out.append(mk("PAYM-301", summary="Flagged while in review: PCI scope question",
                  status="In Review", flagged=True, priority="Critical", issue_type="Task",
                  updated=ts(1)))
    out.append(mk("PAYM-302", summary=LONG[:120].ljust(120, "!"), status="In Progress",
                  flagged=True, issue_type="Bug", priority="Blocker", updated=ts(9),
                  labels=["payments", "widget"], sprint=SPRINT,
                  parent=("PAYM-90", "Payments reliability epic"), description=WIKI))
    for i in range(1, 5):
        out.append(mk("PAYM-%d" % (400 + i), summary="In review item %d: ledger totals" % i,
                      status="In Review", issue_type=TYPES[i % 3], priority=PRIOS[i % 6],
                      updated=ts(1)))
    for i, st in enumerate(["Staged", "Testing", "QA"], 1):
        out.append(mk("PAYM-%d" % (500 + i), summary="Stage item %d" % i, status=st,
                      issue_type="Task", priority="Major", updated=ts(1)))
    for i in (1, 2):
        out.append(mk("PAYM-%d" % (600 + i), summary="Deployed item %d: widget copy" % i,
                      status="Deployed", status_category="done", issue_type="Task",
                      priority="Minor", updated=ts(1), resolved=ts(1)))
    for i in (1, 2, 3):
        out.append(mk("PAYM-%d" % (700 + i), summary="Done item %d: invoice PDF" % i,
                      status="Done", status_category="done", issue_type="Story",
                      priority="Standard", updated=ts(i), resolved=ts(i)))
    for i, st in enumerate(["Backlog", "Product Definition", "In Refinement"], 1):
        out.append(mk("PAYM-%d" % (800 + i), summary="Unmapped status: %s" % st, status=st,
                      status_category="new", issue_type="Story", priority="Standard",
                      updated=ts(2)))
    out.append(mk("BENG-12", summary="Booking engine promo banner", project="BENG",
                  issue_type="Story", priority="Major", updated=ts(1)))
    out.append(mk("BENG-1234", summary="Booking engine cache warmup", project="BENG",
                  status="In Review", issue_type="Bug", priority="Critical", updated=ts(1)))
    out.append(mk("PAYM-901", summary="Watched: Jane's chargeback dashboard", status="In Review",
                  assignee=OTHER, reporter=BOB, issue_type="Task", priority="Major",
                  updated=ts(1)))
    ghost = mk("PAYM-950", summary="Reassigned away from me", issue_type="Task",
               priority="Major", updated=ts(0.3))
    if include_ghost:
        out.append(ghost)
    return out, ghost


COMMENTS = {
    "PAYM-207": [
        raw_comment(1, "Reproduced on stage. The retry token is dropped when the gateway "
                    "answers 202.", OTHER, ts(3)),
        raw_comment(2, "h2. Findings\n* idempotency key regenerated per attempt\n* {{202}} treated "
                    "as final", BOB, ts(2)),
        raw_comment(3, "Picking this up today, PR incoming.", ME, ts(0.1)),
    ]
}


class StateJira(fake_jira.FakeJira):
    mode = "ok"

    def _route(self, method, path, query, body):
        if self.mode == "auth":
            self.calls.append((method, path, query, body))
            return 401, {"errorMessages": ["Unauthorized"]}, {}
        if self.mode == "rate":
            self.calls.append((method, path, query, body))
            return 429, {"errorMessages": ["rate"]}, {"Retry-After": "42"}
        return super()._route(method, path, query, body)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


def job(jid, name, state):
    return {"name": name, "state": state, "backend": "claude", "createdAt": ts(1),
            "updatedAt": ts(0.01), "sessionId": jid, "cwd": str(ROOT)}


def build_cache(fake, ghost_only, full_age_hours=3):
    """Run real syncs against the fake in-process; make the ghost via a second full sync."""
    client = cbjira.JiraClient("http://fake", "me@example.com", "tok", opener=fake)
    cfg = cbjira.load_columns_config()
    cache = cbjira.fresh_cache("http://fake")
    watched = ["PAYM-901"]
    saved_issues = fake.issues
    ghost = next((i for i in saved_issues if i["key"] == "PAYM-950"), None)
    fake.issues = [ghost] if ghost else []
    res = cbjira.perform_sync(client, cache, "full", cfg, watched=watched)
    cache, _, _ = cbjira.apply_sync_result(cache, res, NOW - 600, watched=watched)
    if not ghost_only:
        fake.issues = [i for i in saved_issues if i["key"] != "PAYM-950"]
        res = cbjira.perform_sync(client, cache, "full", cfg, watched=watched)
        cache, _, _ = cbjira.apply_sync_result(cache, res, NOW - 60, watched=watched)
    fake.issues = saved_issues
    old = cbjira.iso_utc(NOW - full_age_hours * 3600)
    cache["full_synced_at"] = old
    cache["synced_at"] = old
    cache["error"] = None
    if ghost_only:
        cache["full_synced_at"] = ""
        cache["synced_at"] = ""
    for g in cache.get("ghosts", {}).values():
        g["at"] = cbjira.iso_utc(NOW - 120)
    return cache


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="ok", choices=["ok", "hang", "auth", "rate", "down"])
    ap.add_argument("--cache", default="auto", choices=["auto", "none", "ghost", "full"])
    ap.add_argument("--cl", type=int, default=2)
    ap.add_argument("--creds", default="yes", choices=["yes", "no"])
    ap.add_argument("--root", required=True, type=Path)
    a = ap.parse_args()

    for d in ("state", "run", "jobs", "logs"):
        (ROOT / d).mkdir(exist_ok=True)
    shutil.rmtree(ROOT / "jobs")
    (ROOT / "jobs").mkdir()
    for f in (ROOT / "state").glob("*"):
        f.unlink()

    prefs = ROOT / "home" / ".claude" / "aiw-dash-prefs.json"
    write_json(prefs, {"jira_card_lines": a.cl})

    # jobs + sidecar (linked jobs)
    jobs = {"jobaaaa1": ("implement widget retry", "working"),
            "jobbbbb2": ("investigate gateway 202", "blocked"),
            "jobccccc3": ("pin audit", "working"),
            "jobddddd4": ("pci question", "blocked")}
    for jid, (name, st) in jobs.items():
        write_json(ROOT / "jobs" / jid / "state.json", job(jid, name, st))
    write_json(ROOT / "state" / "sidecar.json", {
        "jobaaaa1": {"jiraLinks": ["PAYM-207"]},
        "jobbbbb2": {"jiraLinks": ["PAYM-207"]},
        "jobccccc3": {"jiraLinks": ["PAYM-210"]},
        "jobddddd4": {"jiraLinks": ["PAYM-302"]},
    })
    write_json(ROOT / "jobs" / "jira-pins.json", {
        "pinned": ["PAYM-208"], "current": ["PAYM-207"], "watched": ["PAYM-901"]})

    # PR cache: one passing PR on PAYM-207, one failing on PAYM-301
    def pr(repo, n, title, ci, head):
        url = "https://github.com/cloudbeds/%s/pull/%d" % (repo, n)
        return {"id": url, "url": url, "repo": "cloudbeds/" + repo, "repo_short": repo,
                "number": n, "title": title, "author": "me", "is_draft": False,
                "is_issue": False, "created": ts(2), "updated": ts(1), "kind": "mine",
                "ci": ci, "review_decision": "APPROVED", "head_ref": head}
    prs = {"mine": [pr("mfd-payments-widget", 547, "fix: PAYM-207 retry token", "SUCCESS",
                       "fix/PAYM-207-retry"),
                    pr("mfd-core", 99, "chore: PAYM-301 pci scope", "FAILURE",
                       "chore/PAYM-301-pci")],
           "review": [], "fetched_at": ts(0.01)}
    for k in ("assigned", "mentioned", "involves"):
        prs.setdefault(k, [])
    write_json(ROOT / "state" / "prs.json", prs)

    # env file / creds
    (ROOT / "state" / "env").write_text(
        "JIRA_EMAIL=me@example.com\nJIRA_API_TOKEN=fake-token\n" if a.creds == "yes" else "")
    (ROOT / "state" / "env.empty").write_text("")

    fake = StateJira(comments=COMMENTS)
    issues, ghost = build_issues(True)
    fake.issues = [i for i in issues if i["key"] != "PAYM-950"]
    fake.mode = a.state

    cache_mode = a.cache
    if cache_mode == "auto":
        cache_mode = ("none" if a.creds == "no" else
                      "full" if a.state in ("hang", "auth", "rate", "down") else "ghost")
    if cache_mode != "none":
        fake.issues.append(ghost)
        fake.mode = "ok"
        cache = build_cache(fake, ghost_only=cache_mode == "ghost")
        fake.issues = [i for i in fake.issues if i["key"] != "PAYM-950"]
        fake.mode = a.state
        write_json(ROOT / "state" / "jira-cache.json", cache)

    port_file = ROOT / "run" / "port"
    if a.state == "down":
        port_file.write_text("http://127.0.0.1:9")
        print("down (nothing listening)", flush=True)
        while True:
            time.sleep(60)
    url, stop = fake.serve(hang_secs=600 if a.state == "hang" else 0)
    port_file.write_text(url)
    print("serving", url, flush=True)
    try:
        while True:
            time.sleep(60)
    finally:
        stop()


if __name__ == "__main__":
    main()
