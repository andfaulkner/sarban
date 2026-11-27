#!/usr/bin/env python3
"""what-next — deterministic signal gather for the /what-next skill.

Usage: ./sb what-next [--json] [--sources git,github,jira,agents]
       [--cache-max-age MIN] [--offline] [--no-snapshot] [--now ISO8601] [--root DIR]
"""
import argparse
import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ALL_SOURCES = ("git", "github", "jira", "agents")
TICKET_RE = re.compile(r"[A-Z][A-Z0-9]+-\d+")
LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "composer.lock"}
SNAPSHOT_KEEP = 30
SNAPSHOT_GLOB = "what-next-items-*.json"

# EXAMPLE map from Jira status names to buckets. Status names are per site, so
# edit this to match your workflow; unknown statuses fall into "other".
STATUS_BUCKETS = {
    "In Progress": "in-progress",
    "Staged": "verify-stage",
    "Staging": "verify-stage",
    "Deployed": "verify-prod",
    "In Review": "in-review",
    "Code Review": "in-review",
    "Ready for Development": "ready",
    "To Do": "ready",
    "Open": "ready",
    "Selected for Development": "ready",
    "Blocked": "blocked",
    "On Hold": "blocked",
    "In Refinement": "not-ready",
    "Product Definition": "not-ready",
    "Pending": "not-ready",
    "Backlog": "not-ready",
    "New": "not-ready",
    "Done": "done",
    "Done - Deployed": "done",
    "Closed": "done",
    "Resolved": "done",
    "Cancelled": "done",
}
BUCKET_ORDER = (
    "in-progress", "verify-stage", "verify-prod", "in-review", "blocked",
    "ready-sprint", "ready-backlog", "not-ready", "done", "other",
)
COMPACT_BUCKETS = {"not-ready", "done"}
STALE_BUCKETS = {"in-progress", "in-review", "verify-stage", "verify-prod", "ready-sprint"}
SNAPSHOT_JIRA_BUCKETS = {
    "in-progress", "verify-stage", "verify-prod", "in-review", "ready-sprint", "blocked",
}
BASE_LIKE = {"main", "master", "dev", "develop"}
ATTENTION_STATES = {"done", "stopped", "error", "failed"}
STATE_RANK = {"done": 0, "error": 0, "failed": 0, "idle": 1, "stopped": 2}
CACHE_CAP = 100
ACTIONABLE_FLAGS = ("approved", "changes-requested", "ci-failing", "conflicts")
RAW_STATUS_KEYS = {"snapshot", "slack", "calendar", "confluence", "slack_catchup_raw"}
SOURCE_OF_PREFIX = {"git": "git", "pr": "github", "review": "github", "jira": "jira", "agent": "agents"}


def info(msg):
    print(f"[what-next] {msg}", file=sys.stderr)


def die(msg):
    info(msg)
    sys.exit(1)


def parse_ts(value):
    if not value or not isinstance(value, str):
        return None
    s = value.strip().replace("Z", "+00:00")
    s = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", s)
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.astimezone()
    return d


def secs_between(now, then):
    return max(0, int((now - then).total_seconds())) if then else None


def short(secs):
    if secs is None:
        return "?"
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    return f"{secs // 86400}d"


def hm(secs):
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h{secs % 3600 // 60:02d}m"
    return f"{secs // 86400}d{secs % 86400 // 3600}h"


def clean(text):
    return " ".join(str(text or "").split())


def utc_stamp(d):
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def load_json(path):
    """(data, state, reason): state is ok | missing | failed."""
    p = Path(path)
    if not p.is_file():
        return None, "missing", ""
    try:
        data = json.loads(p.read_text())
    except (OSError, ValueError) as exc:
        return None, "failed", f"unreadable {p.name}: {clean(exc)[:80]}"
    if not isinstance(data, dict):
        return None, "failed", f"malformed {p.name}"
    return data, "ok", ""


def load_env(path):
    if not Path(path).is_file():
        die(f"No .env file found at {path}. Copy .env.example to .env and fill in your details.")
    vals = {}
    for line in Path(path).read_text().splitlines():
        line = line.split("#", 1)[0]
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        val = val.strip()
        for q in ('"', "'"):
            if val.startswith(q):
                val = val[1:]
            if val.endswith(q):
                val = val[:-1]
        vals[key.strip()] = val
    missing = [k for k in ("full_name", "email", "github_username") if not vals.get(k)]
    if missing:
        die(f"Missing required .env values ({path}): {', '.join(missing)}")
    return vals


def read_tsv(path):
    out = {}
    try:
        for line in Path(path).read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2:
                out[parts[0]] = parts[1]
    except OSError:
        pass
    return out


def run(cmd, cwd=None, timeout=30):
    return subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )


def ticket_of(text):
    m = TICKET_RE.search(text or "")
    return m.group(0) if m else None


# ─── git ─────────────────────────────────────────────────────────────────────

def scan_checkout(path, name, base, label_path=None):
    def git(*args):
        return run(["git", "-C", str(path), *args])

    status = git("status", "--porcelain=v1")
    if status.returncode != 0:
        return None
    paths = []
    for line in status.stdout.splitlines():
        p = line[3:].split(" -> ")[-1].strip().strip('"')
        paths.append(os.path.basename(p))
    lockfile_only = bool(paths) and all(p in LOCKFILES for p in paths)
    uncommitted = 0 if lockfile_only else len(paths)
    branch = git("branch", "--show-current").stdout.strip() or "(detached)"
    up = git("log", "@{u}..HEAD", "--no-merges", "--format=%h")
    unpushed = len(up.stdout.split()) if up.returncode == 0 else None
    off_base = branch not in BASE_LIKE and branch != base
    in_flight = off_base or uncommitted > 0 or bool(unpushed)
    return {
        "repo": name, "worktree": label_path, "branch": branch, "base": base,
        "ticket": ticket_of(branch), "uncommitted": uncommitted,
        "lockfile_only": lockfile_only, "unpushed": unpushed,
        "in_flight": in_flight, "pr": None,
    }


def gather_git(root, selected, paths, bases):
    entries, repos = [], 0
    for name in selected:
        repo_path = Path(paths.get(name) or root / "repos" / name)
        if not repo_path.is_dir():
            continue
        base = bases.get(name, "main")
        main = scan_checkout(repo_path, name, base)
        if main is None:
            info(f"skipping {name}: not a git checkout")
            continue
        repos += 1
        entries.append(main)
        wt = run(["git", "-C", str(repo_path), "worktree", "list", "--porcelain"])
        for block in wt.stdout.split("\n\n") if wt.returncode == 0 else []:
            m = re.search(r"^worktree (.+)$", block, re.M)
            if not m or os.path.realpath(m.group(1)) == os.path.realpath(repo_path):
                continue
            if not os.path.isdir(m.group(1)):
                continue
            e = scan_checkout(m.group(1), name, base, m.group(1))
            if e:
                entries.append(e)
    return entries, repos


# ─── github ──────────────────────────────────────────────────────────────────

def refresh_prs(cache_path):
    """Reuses the dashboard's fetch + cache writer so no new gh call shapes exist."""
    try:
        module = os.environ.get("SB_WHATNEXT_DASH_MODULE") or SCRIPTS_DIR / "sb-agents-dash.py"
        spec = importlib.util.spec_from_file_location("sb_agents_dash", module)
        dash = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dash)
        prs, gh_err, _slack_err = dash.fetch_all_prs()
        if gh_err:
            return None, clean(gh_err)[:120]
        stamp = dash.save_prs_cache(prs, path=cache_path)
        return {**{k: prs.get(k, []) for k in ("mine", "review", "involves")}, "fetched_at": stamp}, ""
    except Exception as exc:  # noqa: BLE001 - a failed refresh must degrade to the stale cache
        return None, clean(exc)[:120]


def pr_flags(pr, now):
    flags = []
    decision, ci, mergeable = pr.get("review_decision"), pr.get("ci"), pr.get("mergeable")
    updated_age = secs_between(now, parse_ts(pr.get("updated")))
    if decision == "APPROVED" and ci != "FAILURE" and mergeable != "CONFLICTING":
        flags.append("approved")
    if decision == "CHANGES_REQUESTED":
        flags.append("changes-requested")
    if ci == "FAILURE":
        flags.append("ci-failing")
    if mergeable == "CONFLICTING":
        flags.append("conflicts")
    threads = pr.get("unresolved_threads")
    if isinstance(threads, int) and threads > 0:
        flags.append(f"{threads}-unresolved")
    draft = bool(pr.get("is_draft"))
    if draft and updated_age is not None and updated_age > 7 * 86400:
        flags.append("stale-draft")
    if not draft and updated_age is not None and updated_age > 3 * 86400 and decision != "APPROVED":
        flags.append("no-activity")
    if ci == "PENDING":
        flags.append("pending-ci")
    return flags


def shape_pr(pr, now, with_flags=False):
    created = secs_between(now, parse_ts(pr.get("created")))
    updated = secs_between(now, parse_ts(pr.get("updated")))
    keys = list(dict.fromkeys(TICKET_RE.findall(f"{pr.get('title') or ''} {pr.get('head_ref') or ''}")))
    out = {
        "repo": pr.get("repo_short") or pr.get("repo") or "?",
        "number": pr.get("number"), "title": clean(pr.get("title")), "url": pr.get("url") or "",
        "author": pr.get("author") or "", "draft": bool(pr.get("is_draft")),
        "head_ref": pr.get("head_ref") or "", "ci": pr.get("ci"),
        "review_decision": pr.get("review_decision"), "mergeable": pr.get("mergeable"),
        "threads": pr.get("unresolved_threads"),
        "age_s": created, "age": short(created), "updated_s": updated, "updated": short(updated),
        "updated_iso": pr.get("updated") or "", "tickets": keys,
        "is_bot": (pr.get("author") or "").endswith("[bot]"),
    }
    if with_flags:
        out["flags"] = pr_flags(pr, now)
    return out


def usable_prs(items):
    return [p for p in items if isinstance(p, dict) and not p.get("is_issue")]


def pr_line(p, mine):
    state = "draft" if p["draft"] else "ready"
    tickets = ",".join(p["tickets"]) or "none"
    if mine:
        threads = "?" if p["threads"] is None else p["threads"]
        flags = ",".join(p["flags"]) or "none"
        return (
            f"#{p['number']} {p['repo']} | {state} | ci={p['ci'] or 'none'} | "
            f"review={p['review_decision'] or 'none'} | mergeable={p['mergeable'] or 'none'} | "
            f"threads={threads} | age={p['age']} | updated={p['updated']} | tickets={tickets} | "
            f"flags={flags} | {p['url']} | {p['title']}"
        )
    return (
        f"#{p['number']} {p['repo']} | author={p['author']} | {state} | ci={p['ci'] or 'none'} | "
        f"updated={p['updated']} | tickets={tickets} | {p['url']} | {p['title']}"
    )


def bot_summary(prs):
    by_author = {}
    for p in prs:
        repos = by_author.setdefault(p["author"], {})
        repos[p["repo"]] = repos.get(p["repo"], 0) + 1
    ordered = sorted(by_author.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    parts = []
    for author, repos in ordered:
        detail = ", ".join(f"{r} ×{n}" for r, n in sorted(repos.items(), key=lambda kv: (-kv[1], kv[0])))
        parts.append(f"{author} ×{sum(repos.values())} ({detail})")
    return "bots: " + ", ".join(parts)


def sort_mine(prs):
    def key(p):
        actionable = any(f in ACTIONABLE_FLAGS or f.endswith("-unresolved") for f in p["flags"])
        return (0 if actionable else 1, p["updated_s"] if p["updated_s"] is not None else 1 << 60)
    return sorted(prs, key=key)


# ─── jira ────────────────────────────────────────────────────────────────────

def jira_bucket(issue):
    status = clean(issue.get("status"))
    low = status.lower()
    lookup = {k.lower(): v for k, v in STATUS_BUCKETS.items()}
    mapped = lookup.get(low)
    if issue.get("resolved") or mapped == "done":
        return "done"
    if issue.get("flagged") is True or mapped == "blocked":
        return "blocked"
    if mapped == "ready":
        sprint = issue.get("sprint") or {}
        return "ready-sprint" if sprint.get("state") == "active" else "ready-backlog"
    return mapped or "other"


def shape_jira(issue, now):
    updated = secs_between(now, parse_ts(issue.get("updated")))
    bucket = jira_bucket(issue)
    age_days = None if updated is None else updated // 86400
    sprint = issue.get("sprint") or {}
    return {
        "key": issue.get("key"), "status": clean(issue.get("status")), "bucket": bucket,
        "summary": clean(issue.get("summary")),
        "sprint": f"{sprint.get('name')}({sprint.get('state')})" if sprint.get("name") else None,
        "age_s": updated, "age": short(updated),
        "stale": bool(age_days is not None and age_days > 14 and bucket in STALE_BUCKETS),
        "prs": [], "branches": [],
    }


def jira_line(j):
    if j["bucket"] in COMPACT_BUCKETS:
        return f"{j['key']} | {j['status']} | {j['summary']}"
    prs = ",".join(f"#{n}" for n in j["prs"]) or "none"
    branches = ",".join(j["branches"]) or "none"
    line = (
        f"{j['key']} | {j['status']} | sprint={j['sprint'] or 'none'} | age={j['age']} | "
        f"prs={prs} | branches={branches} | {j['summary']}"
    )
    return line + (" | stale" if j["stale"] else "")


def bucket_map_lines():
    lines = []
    for status, bucket in STATUS_BUCKETS.items():
        if bucket == "ready":
            lines.append(f"{status} -> ready (ready-sprint if sprint.state=active, else ready-backlog)")
        else:
            lines.append(f"{status} -> {bucket}")
    lines += ["flagged=true -> blocked (overrides status)", "resolved -> done", "<unknown> -> other"]
    return lines


def bucket_map_json():
    return {
        **STATUS_BUCKETS,
        "flagged=true": "blocked",
        "resolved": "done",
        "<unknown>": "other",
    }


# ─── agents ──────────────────────────────────────────────────────────────────

def gather_agents(root, now):
    cmd = os.environ.get("SB_WHATNEXT_AGENTS_CMD") or "./sb agents-cli list --json"
    try:
        res = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired:
        return None, "agents command timed out"
    if res.returncode != 0:
        return None, clean(res.stderr or f"exit {res.returncode}")[:120]
    try:
        jobs = json.loads(res.stdout)
    except ValueError:
        return None, "agents output is not JSON"
    if not isinstance(jobs, list):
        return None, "agents output is not a list"
    out = []
    for j in jobs:
        if not isinstance(j, dict):
            continue
        state = j.get("state") or ""
        idle = j.get("effectiveState") == "idle"
        if state not in ATTENTION_STATES and not idle:
            continue
        stamps = [parse_ts(j.get("updatedAt")), parse_ts(j.get("lastOutputAt"))]
        stamps = [s for s in stamps if s]
        if not stamps:
            continue
        age = secs_between(now, max(stamps))
        if age > 7 * 86400:
            continue
        out.append({
            "id": j.get("id"), "backend": j.get("backend") or "", "name": clean(j.get("name")),
            "state": "idle" if state not in ATTENTION_STATES else state,
            "category": j.get("category") or "", "updated_s": age, "updated": short(age),
        })
    out.sort(key=lambda a: (STATE_RANK[a["state"]], a["updated_s"]))
    return out, ""


# ─── snapshot ────────────────────────────────────────────────────────────────

def build_items(report):
    items = {}
    for e in report["git"]:
        if e["in_flight"]:
            items[f"git:{e['repo']}:{e['branch']}"] = (
                f"{e['repo']} {e['branch']} (uncommitted={e['uncommitted']}, unpushed={e['unpushed']})"
            )
    for p in report["my_prs"]:
        items[f"pr:{p['url']}"] = f"#{p['number']} {p['repo']} {p['title']}"
    for p in report["review_prs"]:
        if p["is_bot"]:
            continue
        items[f"review:{p['url']}"] = f"#{p['number']} {p['repo']} {p['title']}"
    for bucket, lst in report["jira"].items():
        if bucket in SNAPSHOT_JIRA_BUCKETS:
            for j in lst:
                items[f"jira:{j['key']}"] = f"{j['key']} {j['summary']}"
    for a in report["agents"]:
        items[f"agent:{a['id']}"] = a["name"]
    return items


def snapshot(report, now, root, snap_dir, held_sources):
    files = sorted(Path(snap_dir).glob(SNAPSHOT_GLOB)) if Path(snap_dir).is_dir() else []
    prior, prior_file = {}, None
    for f in reversed(files):
        try:
            data = json.loads(f.read_text())
            prior, prior_file = data.get("items") or {}, f
            prior_now = parse_ts(data.get("now"))
            break
        except (OSError, ValueError, AttributeError):
            continue
    result = {"previous": None, "new": [], "cleared": [], "carried": [], "written": None}
    if prior_file:
        age = secs_between(now, prior_now) if prior_now else 0
        result["previous"] = {"file": prior_file.name, "age_s": age, "age": short(age)}

    current = build_items(report)
    iso_now = now.isoformat(timespec="seconds")
    stored = {}
    for item_id, label in current.items():
        if item_id in prior:
            p = prior[item_id]
            runs = int(p.get("runs", 1)) + 1
            first = p.get("first_seen") or iso_now
            result["carried"].append({"id": item_id, "label": label, "runs": runs, "first_seen": first})
        else:
            runs, first = 1, iso_now
            result["new"].append({"id": item_id, "label": label})
        stored[item_id] = {"label": label, "runs": runs, "first_seen": first}
    for item_id, p in prior.items():
        if item_id in current:
            continue
        if SOURCE_OF_PREFIX.get(item_id.split(":", 1)[0]) in held_sources:
            stored[item_id] = p
        else:
            result["cleared"].append({"id": item_id, "label": p.get("label", "")})
    result["carried"].sort(key=lambda c: -c["runs"])

    ts = now.strftime("%Y-%m-%d_%H-%M")
    out = Path(snap_dir) / f"what-next-items-{ts}.json"
    Path(snap_dir).mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"timestamp": ts, "now": iso_now, "items": stored}, indent=2))
    for old in sorted(Path(snap_dir).glob(SNAPSHOT_GLOB))[:-SNAPSHOT_KEEP]:
        old.unlink()
    try:
        result["written"] = str(out.relative_to(root))
    except ValueError:
        result["written"] = str(out)
    return result


# ─── render ──────────────────────────────────────────────────────────────────

def status_text(key, st):
    if key in RAW_STATUS_KEYS:
        return st.get("detail") or st["state"]
    return f"{st['state']} ({st['detail']})" if st.get("detail") else st["state"]


def render_text(r, sources, snap_enabled):
    L = ["=== Status ===", f"now: {r['now']} ({r['weekday']})", f"timestamp: {r['timestamp']}"]
    i = r["identity"]
    L.append(
        f"identity: full_name={i['full_name']} github={i['github']} "
        f"slack_user_id={i['slack_user_id'] or 'none'} jira_email={i['jira_email'] or 'none'}"
    )
    for key in ("git", "github", "jira", "agents", "snapshot", "slack", "calendar", "confluence", "slack_catchup_raw"):
        label = "slack-catchup raw" if key == "slack_catchup_raw" else key
        L.append(f"{label}: {status_text(key, r['status'][key])}")

    if "git" in sources:
        L += ["", "=== In-Flight (git) ==="]
        flight = [e for e in r["git"] if e["in_flight"]]
        for e in flight:
            name = f"{e['repo']} [worktree {e['worktree']}]" if e["worktree"] else e["repo"]
            unc = f"{e['uncommitted']} (lockfile-only)" if e["lockfile_only"] else e["uncommitted"]
            unp = "no upstream" if e["unpushed"] is None else e["unpushed"]
            pr = f"#{e['pr']}" if e["pr"] else "none"
            L.append(
                f"{name} | {e['branch']} | base={e['base']} | ticket={e['ticket'] or 'none'} | "
                f"uncommitted={unc} | unpushed={unp} | pr={pr}"
            )
        if not flight:
            L.append("(none)")
        clean_repos = [e["repo"] for e in r["git"] if not e["in_flight"] and not e["worktree"]]
        if clean_repos:
            L.append(f"clean: {', '.join(clean_repos)} ({len(clean_repos)} repos)")

    if "github" in sources:
        for title, key, mine in (
            ("My PRs", "my_prs", True),
            ("PRs Awaiting My Review", "review_prs", False),
            ("PRs I'm Involved In", "involved_prs", False),
        ):
            L += ["", f"=== {title} ==="]
            humans = [p for p in r[key] if not p["is_bot"]]
            bots = [p for p in r[key] if p["is_bot"]]
            L += [pr_line(p, mine) for p in humans] or ([] if bots else ["(none)"])
            if bots:
                L.append(bot_summary(bots))

    if "jira" in sources:
        L += ["", "=== Jira ==="]
        if not r["jira"]:
            L.append("(none)")
        for bucket in BUCKET_ORDER if r["jira"] else ():
            lst = r["jira"].get(bucket, [])
            L.append(f"-- {bucket} (recent) ({len(lst)})" if bucket == "done" else f"-- {bucket} ({len(lst)})")
            L += [jira_line(j) for j in lst]
        if r["status"]["jira"]["state"] != "ok":
            L += ["", "=== Jira Bucket Map ==="] + bucket_map_lines()

    if "agents" in sources:
        L += ["", "=== Background Agents ==="]
        L += [
            f"{a['id']} | {a['backend']} | {a['state']} | updated={a['updated']} | {a['category'] or '-'} | {a['name']}"
            for a in r["agents"]
        ] or ["(none)"]

    L += ["", "=== Cross-Reference ==="]
    for key, v in r["crossref"].items():
        parts = []
        if v["jira"]:
            parts.append(f"jira={v['jira']['status']} (age {v['jira']['age']})")
        for p in v["prs"]:
            bits = ["draft" if p["draft"] else "ready", f"ci={p['ci'] or 'none'}",
                    f"review={p['review_decision'] or 'none'}"] + p["flags"]
            parts.append(f"pr=#{p['number']} ({', '.join(bits)})")
        for b in v["branches"]:
            unp = "no upstream" if b["unpushed"] is None else b["unpushed"]
            parts.append(f"branch={b['repo']}:{b['branch']} (uncommitted={b['uncommitted']}, unpushed={unp})")
        L.append(f"{key}: {' | '.join(parts)}")
    if not r["crossref"]:
        L.append("(none)")

    L += ["", "=== Snapshot Delta ==="]
    s = r["snapshot"]
    if not snap_enabled:
        L.append("(disabled)")
    else:
        prev = s["previous"]
        L.append(f"previous: {prev['file']} (age {prev['age']})" if prev else "previous: none")
        for name in ("new", "cleared"):
            L.append(f"{name} ({len(s[name])}): " + " ; ".join(f"{x['id']} — {x['label']}" for x in s[name]))
        hot = [c for c in s["carried"] if c["runs"] >= 3]
        L.append(f"carried ({len(s['carried'])}):")
        for c in hot:
            L.append(f"  {c['id']} — {c['label']} (runs={c['runs']}, first_seen={c['first_seen'][:10]})")
        rest = len(s["carried"]) - len(hot)
        if rest:
            L.append(f"  (+{rest} more carried, runs<3)")
        L.append(f"written: {s['written']}")
    return "\n".join(L) + "\n"


# ─── main ────────────────────────────────────────────────────────────────────

def parse_args():
    ap = argparse.ArgumentParser(prog="what-next")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--sources", default=",".join(ALL_SOURCES))
    ap.add_argument("--cache-max-age", type=int, default=180, metavar="MIN")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--no-snapshot", action="store_true")
    ap.add_argument("--now")
    ap.add_argument("--root", default=str(SCRIPTS_DIR.parent))
    args = ap.parse_args()
    args.sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    bad = [s for s in args.sources if s not in ALL_SOURCES]
    if bad:
        die(f"unknown --sources: {', '.join(bad)} (choose from {', '.join(ALL_SOURCES)})")
    return args


def cache_freshness(stamp, now, max_min):
    when = parse_ts(stamp)
    if not when:
        return None, None
    age = secs_between(now, when)
    return age, age <= max_min * 60


def main():
    args = parse_args()
    root = Path(args.root).resolve()
    if args.now:
        now = parse_ts(args.now)
        if not now:
            die(f"invalid --now: {args.now}")
    else:
        now = dt.datetime.now().astimezone()
    sources = args.sources
    env = load_env(os.environ.get("SB_AGENTS_ENV_FILE") or root / ".env")
    claude = root / ".claude"
    selected = [
        s.strip() for s in (claude / "selected-repos.txt").read_text().splitlines() if s.strip()
    ] if (claude / "selected-repos.txt").is_file() else []
    paths = read_tsv(claude / "selected-repo-paths.txt")
    bases = read_tsv(claude / "base-branches.txt")
    prs_cache = Path(os.environ.get("SB_AGENTS_PRS_CACHE") or Path.home() / ".claude" / "aiw-agents-prs.json")
    jira_cache = Path(os.environ.get("SB_AGENTS_JIRA_CACHE") or Path.home() / ".claude" / "aiw-agents-jira.json")
    snap_dir = Path(os.environ.get("SB_WHATNEXT_SNAPSHOT_DIR") or root / "docs" / "todos" / "user")

    status = {k: {"state": "skipped", "detail": ""} for k in ALL_SOURCES}
    report = {
        "status": status, "now": now.isoformat(timespec="seconds"), "weekday": now.strftime("%A"),
        "timestamp": now.strftime("%Y-%m-%d_%H-%M"),
        "identity": {
            "full_name": env["full_name"], "github": env["github_username"],
            "slack_user_id": env.get("slack_user_id", ""), "jira_email": env.get("JIRA_EMAIL", ""),
        },
        "git": [], "my_prs": [], "review_prs": [], "involved_prs": [], "jira": {}, "agents": [],
        "jira_bucket_map": bucket_map_json(), "crossref": {},
        "snapshot": {"previous": None, "new": [], "cleared": [], "carried": [], "written": None},
    }

    if "git" in sources:
        try:
            report["git"], repos = gather_git(root, selected, paths, bases)
            flight = sum(1 for e in report["git"] if e["in_flight"])
            wts = sum(1 for e in report["git"] if e["worktree"])
            status["git"] = {
                "state": "ok",
                "detail": f"{repos} repos, {flight} in flight, {wts} worktree{'' if wts == 1 else 's'}",
            }
        except (OSError, subprocess.SubprocessError) as exc:
            status["git"] = {"state": "failed", "detail": clean(exc)[:120]}

    if "github" in sources:
        data, state, reason = load_json(prs_cache)
        age, fresh = cache_freshness(data.get("fetched_at"), now, args.cache_max_age) if data else (None, None)
        refresh_note = ""
        if state != "failed" and (data is None or not fresh) and not args.offline:
            fresh_data, err = refresh_prs(prs_cache)
            if fresh_data:
                data, state = fresh_data, "ok"
                age, fresh = cache_freshness(fresh_data["fetched_at"], now, args.cache_max_age)
                refresh_note = "refreshed"
            else:
                refresh_note = f"refresh failed ({err}), using stale cache"
                if data is None:
                    state, reason = "failed", f"refresh failed ({err})"
        if state == "ok" and data is not None:
            when = parse_ts(data.get("fetched_at"))
            base = f"cache fetched {utc_stamp(when)}, age {hm(age)}" if when else "cache has no fetched_at"
            counts = " ".join(
                f"{k}={len(data.get(k) or [])}" + (" [cap]" if len(data.get(k) or []) == CACHE_CAP else "")
                for k in ("mine", "review", "involves")
            )
            if refresh_note == "refreshed":
                status["github"] = {"state": "refreshed", "detail": f"{base}; {counts}"}
            elif fresh:
                status["github"] = {"state": "ok", "detail": f"{base}, fresh; {counts}"}
            else:
                extra = f", {refresh_note}" if refresh_note else ""
                status["github"] = {"state": "stale", "detail": f"{base}, stale{extra}; {counts}"}
            mine = [shape_pr(p, now, True) for p in usable_prs(data.get("mine") or [])]
            review = [shape_pr(p, now) for p in usable_prs(data.get("review") or [])]
            known = {p["url"] for p in mine + review}
            involved = [
                shape_pr(p, now) for p in usable_prs(data.get("involves") or []) if p.get("url") not in known
            ]
            report["my_prs"] = sort_mine(mine)
            report["review_prs"] = sorted(review, key=lambda p: p["updated_iso"])
            report["involved_prs"] = sorted(
                involved, key=lambda p: p["updated_s"] if p["updated_s"] is not None else 1 << 60
            )
        elif state == "failed":
            status["github"] = {"state": "failed", "detail": reason}
        else:
            status["github"] = {"state": "missing", "detail": ""}

    if "jira" in sources:
        data, state, reason = load_json(jira_cache)
        issues = data.get("issues") if data else None
        if state == "ok" and not isinstance(issues, dict):
            state, reason = "failed", "malformed jira cache (no issues)"
        if state == "ok":
            stamp = data.get("synced_at") or data.get("full_synced_at")
            age, fresh = cache_freshness(stamp, now, args.cache_max_age)
            when = parse_ts(stamp)
            base = f"cache synced {utc_stamp(when)}, age {hm(age)}" if when else "cache has no synced_at"
            detail = f"{base}, {'fresh' if fresh else 'stale'}, {len(issues)} issues"
            err = data.get("error")
            if isinstance(err, dict) and err.get("msg"):
                detail += f"; last sync error: {clean(err['msg'])[:80]}"
            status["jira"] = {"state": "ok" if fresh else "stale", "detail": detail}
            buckets = {b: [] for b in BUCKET_ORDER}
            for issue in issues.values():
                if isinstance(issue, dict) and issue.get("key"):
                    j = shape_jira(issue, now)
                    if j["bucket"] == "done" and (j["age_s"] is None or j["age_s"] > 14 * 86400):
                        continue
                    buckets[j["bucket"]].append(j)
            for lst in buckets.values():
                lst.sort(key=lambda j: j["age_s"] if j["age_s"] is not None else 1 << 60)
            report["jira"] = buckets
        elif state == "failed":
            status["jira"] = {"state": "failed", "detail": reason}
        else:
            status["jira"] = {"state": "missing", "detail": ""}

    if "agents" in sources:
        agents, err = gather_agents(root, now)
        if agents is None:
            status["agents"] = {"state": "unavailable", "detail": err}
        else:
            total = len(agents)
            report["agents"] = agents[:15]
            counts = {k: sum(1 for a in agents if a["state"] == k) for k in ("done", "idle", "stopped")}
            counts["done"] += sum(1 for a in agents if a["state"] in ("error", "failed"))
            note = (
                f"{total} need attention (done={counts['done']} idle={counts['idle']} stopped={counts['stopped']})"
                + (", showing 15" if total > 15 else "")
            )
            status["agents"] = {"state": "ok", "detail": note}

    for e in report["git"]:
        for p in report["my_prs"]:
            if p["head_ref"] == e["branch"] and p["repo"] == e["repo"]:
                e["pr"] = p["number"]
                break

    for lst in report["jira"].values():
        for j in lst:
            j["prs"] = [p["number"] for p in report["my_prs"] if j["key"] in p["tickets"]]
            j["branches"] = [f"{e['repo']}:{e['branch']}" for e in report["git"] if e["ticket"] == j["key"]]

    crossref = {}
    for e in report["git"]:
        if e["ticket"]:
            crossref.setdefault(e["ticket"], {"jira": None, "prs": [], "branches": []})["branches"].append(e)
    for p in report["my_prs"]:
        for key in p["tickets"]:
            crossref.setdefault(key, {"jira": None, "prs": [], "branches": []})["prs"].append(p)
    for lst in report["jira"].values():
        for j in lst:
            crossref.setdefault(j["key"], {"jira": None, "prs": [], "branches": []})["jira"] = j
    report["crossref"] = {
        k: v for k, v in sorted(crossref.items())
        if sum(bool(v[x]) for x in ("jira", "prs", "branches")) >= 2
    }

    snap_enabled = not args.no_snapshot
    if snap_enabled:
        held = {s for s in ALL_SOURCES if status[s]["state"] in ("skipped", "missing", "failed", "unavailable")}
        report["snapshot"] = snapshot(report, now, root, snap_dir, held)
        prev = report["snapshot"]["previous"]
        status["snapshot"] = {
            "state": "ok" if prev else "none",
            "detail": f"previous={prev['file']} (age {prev['age']})" if prev else "none",
        }
    else:
        status["snapshot"] = {"state": "disabled", "detail": "disabled"}

    uid = report["identity"]["slack_user_id"] or "unknown"
    status["slack"] = {
        "state": "skill",
        "detail": f"skill (MCP) — search <@{uid}>, to:<@{uid}>, im/mpim; last 7d",
    }
    status["calendar"] = {"state": "skill", "detail": "skill (MCP)"}
    status["confluence"] = {"state": "skill", "detail": "skill (MCP, full mode only)"}
    raw = next((p for p in (root / "temp" / "slack-catchup-raw", root / "tmp" / "slack-catchup-raw") if p.exists()), None)
    if raw:
        age = secs_between(now, dt.datetime.fromtimestamp(raw.stat().st_mtime).astimezone())
        status["slack_catchup_raw"] = {
            "state": "ok", "detail": f"{raw.relative_to(root)} (age {short(age)})",
        }
    else:
        status["slack_catchup_raw"] = {"state": "none", "detail": "none"}

    if args.json:
        out = {k: v for k, v in report.items() if k != "weekday"}
        out["crossref"] = {
            k: {
                "jira": v["jira"],
                "prs": v["prs"],
                "branches": v["branches"],
            }
            for k, v in report["crossref"].items()
        }
        print(json.dumps(out, indent=2))
    else:
        sys.stdout.write(render_text(report, sources, snap_enabled))


if __name__ == "__main__":
    main()
