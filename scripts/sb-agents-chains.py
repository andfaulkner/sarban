#!/usr/bin/env python3
"""
sb-agents-chains — curses-free data layer for the chain launcher in `./sb agents`.

Joins every chain file (docs/prompts/**/*-prompt.md) to what is known about
its runs: the jobs `scripts/claude-chain` named after it, the run record
`scripts/chain-watch.py` writes, and the runner's own state file. The
dashboard (scripts/sb-agents-dash.py) imports this file via importlib, the
same way it imports sb-agents-docker.py; nothing here touches curses.

How a chain file is matched to jobs, and what "ran" / "running" mean, is
written down in docs/todos/todo-agents-chain-launcher.md (Assumptions).

Plain print for debugging:  python3 scripts/sb-agents-chains.py [--root DIR]
"""

import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# ── Constants ───────────────────────────────────────────────────────────────

# Same set as TERMINAL_STATES in sb-agents-dash.py.
TERMINAL_STATES = {"done", "failed", "stopped"}

STATUSES = ("never", "running", "done", "failed", "partial")

STEP_SEPARATOR = "-----[NEXT_PROMPT]-----"

# A job created before the run record's start (minus this slack, for the
# whole-second rounding of `started_at`) belongs to an earlier run.
RUN_START_SLACK_SECS = 5

# A runner started without chain-watch leaves no run record. Its state file is
# rewritten on every step change, so a pending step in a file touched this
# recently means the runner is alive. Long steps are covered by their job
# being non-terminal.
STATE_FRESH_SECS = 300

# Chain job names, as claude-chain writes them: `[C] <title> [n/N] <step>`.
# The dash may also put a date in front, and archiving rewrites the prefix.
_CHAIN_NAME_RE = re.compile(r"^(.+?) \[(\d+)/(\d+)\]\s*(.*)$")
_PREFIX_RES = (
    re.compile(r"^\d{2}-\d{2}-\d{2}\s+"),
    re.compile(r"^\[?\d{4}-\d{2}-\d{2}\]?\s+"),
    re.compile(r"^\[[\w-]+\]\s*"),
)


# ── Chain files ─────────────────────────────────────────────────────────────

def list_chain_files(repo_root):
    """Chain prompt files under docs/prompts/ (recursive): date descending,
    then path; files without a date in the name last. Same result as
    list_chain_files in sb-agents-dash.py."""
    prompts_dir = os.path.join(repo_root, "docs", "prompts")
    paths = glob.glob(os.path.join(prompts_dir, "**", "*-prompt.md"), recursive=True)
    date_re = re.compile(r"(\d{4}-\d{2}-\d{2})-prompt\.md$")
    items = []
    for path in paths:
        m = date_re.search(os.path.basename(path))
        items.append({
            "path": path,
            "rel": os.path.relpath(path, repo_root),
            "date": m.group(1) if m else "",
            **read_chain_file(path),
        })
    items.sort(key=lambda it: it["rel"])
    items.sort(key=lambda it: it["date"], reverse=True)
    items.sort(key=lambda it: it["date"] == "")
    return items


def read_chain_file(path):
    """What a chain file says about itself: {title, category, steps,
    step_names, step_metadata}. `title` is the first `# ` heading (the file
    name without one), `category` the chain-level `category:` line, which
    the runner puts in front of every step job's name. `step_metadata` is a
    list parallel to `step_names` with {model, effort} per step, resolved
    with chain-level defaults. An unreadable file gives the file name, one
    step and no names."""
    try:
        text = Path(path).read_text()
    except OSError:
        text = ""
    title = ""
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break
    return {
        "title": title or os.path.basename(path),
        "category": parse_chain_category(text),
        "steps": text.count(STEP_SEPARATOR) + 1,
        "step_names": parse_step_names(text),
        "step_metadata": parse_step_metadata(text),
    }


def parse_chain_category(text):
    """The chain-level `category:` value: a metadata line between the `# `
    heading and the first `## ` heading, as scripts/claude-chain reads it
    (the last one wins). '' if none."""
    in_meta, category = False, ""
    for line in (text or "").splitlines():
        if not in_meta:
            in_meta = line.startswith("# ")
            continue
        if line.startswith("## "):
            break
        m = re.match(r"^category: *(.+)$", line)
        if m:
            category = m.group(1).strip()
    return category


def chain_job_title(title, category=""):
    """The text the runner puts in front of ` [n/N] <step>` in a step job's
    name: `[<category>] <title>`, or the bare title without a category."""
    return f"[{category}] {title}" if category else title


def parse_step_names(text):
    """Extract step names from a chain markdown file's text.

    Reads ## headings (step names) from the chain format; steps without
    a heading get a fallback ``step-N`` name.  Returns one name per step,
    in file order."""
    names = []
    current_name = ""
    in_header = True  # between H1 and the first step content
    has_content = False  # whether the current step has any non-meta content
    for line in (text or "").splitlines():
        if in_header:
            if line.startswith("# "):
                continue
            if line.startswith("## "):
                current_name = line[3:].strip()
                in_header = False
                continue
            if line == STEP_SEPARATOR:
                # A separator in the header area: the text before it was
                # the first step (no ## heading).
                names.append(f"step-{len(names) + 1}")
                in_header = False
                continue
            # Detect non-metadata lines: metadata is `key: value`.
            stripped = line.strip()
            if stripped and not re.match(r"^[a-z_]+:\s", stripped):
                in_header = False
                has_content = True
            continue
        if line == STEP_SEPARATOR:
            names.append(current_name or f"step-{len(names) + 1}")
            current_name = ""
            has_content = False
            continue
        if line.startswith("## "):
            current_name = line[3:].strip()
            continue
        if line.strip():
            has_content = True
    # Finalize the last step
    if not in_header and (current_name or has_content):
        names.append(current_name or f"step-{len(names) + 1}")
    return names


def parse_step_metadata(text):
    """Extract per-step {model, effort} from a chain markdown file's text.

    Reads chain-level defaults and per-step overrides the same way
    scripts/claude-chain does. Returns one dict per step, in file order,
    with chain-level values filled in where the step sets nothing."""
    chain_model, chain_effort = "", ""
    steps = []
    in_header = True
    cur_model, cur_effort = "", ""
    in_step_meta = True
    has_step = False

    for line in (text or "").splitlines():
        if in_header:
            if line.startswith("# "):
                continue
            if line.startswith("## "):
                in_header = False
                has_step = True
                cur_model, cur_effort = "", ""
                in_step_meta = True
                continue
            if line == STEP_SEPARATOR:
                steps.append({"model": "", "effort": ""})
                in_header = False
                cur_model, cur_effort = "", ""
                in_step_meta = True
                continue
            m = re.match(r"^([a-z_]+):\s*(.+)$", line)
            if m:
                key, val = m.group(1), m.group(2).strip()
                if key == "model":
                    chain_model = val
                elif key == "effort":
                    chain_effort = val
                continue
            stripped = line.strip()
            if stripped and not re.match(r"^[a-z_]+:\s", stripped):
                in_header = False
                has_step = True
                in_step_meta = False
            continue

        if line == STEP_SEPARATOR:
            if has_step:
                steps.append({"model": cur_model, "effort": cur_effort})
            cur_model, cur_effort = "", ""
            in_step_meta = True
            has_step = True
            continue

        if line.startswith("## "):
            has_step = True
            in_step_meta = True
            continue

        if has_step and in_step_meta:
            if not line.strip():
                continue
            m = re.match(r"^([a-z_]+):\s*(.+)$", line)
            if m:
                key, val = m.group(1), m.group(2).strip()
                if key == "model":
                    cur_model = val
                elif key == "effort":
                    cur_effort = val
                continue
            in_step_meta = False

    if has_step:
        steps.append({"model": cur_model, "effort": cur_effort})

    for s in steps:
        if not s["model"]:
            s["model"] = chain_model
        if not s["effort"]:
            s["effort"] = chain_effort
    return steps


def read_state_steps(state_file):
    """Parse the runner's state file into a list of step dicts.

    Each dict has ``step`` (int), ``status`` (str) and ``name`` (str).
    Returns an empty list when the file is missing or corrupt."""
    try:
        lines = Path(state_file).read_text().splitlines()
    except OSError:
        return []
    steps = []
    for line in lines:
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].isdigit():
            name = parts[3] if len(parts) >= 4 else ""
            steps.append({
                "step": int(parts[0]),
                "status": parts[1],
                "name": name,
            })
    return steps


def chain_run_paths(repo_root, chain_file):
    """The runner's state file and chain-watch's run record for a chain file,
    named the way scripts/chain-watch.py chain_paths() names them."""
    abs_path = os.path.abspath(chain_file)
    path_hash = hashlib.sha256(abs_path.encode()).hexdigest()[:8]
    stem = os.path.basename(abs_path)
    if stem.endswith(".md"):
        stem = stem[:-3]
    slug = re.sub(r"[^a-zA-Z0-9._-]", "-", stem)
    override = os.environ.get("CHAIN_STATE_DIR")
    sdir = Path(override) if override else Path(repo_root) / "tmp" / "chain-runs"
    return {
        "state_file": sdir / f"{slug}-{path_hash}.state",
        "run_file": sdir / f"{slug}-{path_hash}.run.json",
    }


# ── Jobs ────────────────────────────────────────────────────────────────────

def parse_chain_job_name(name):
    """(title, step, total, step_name) for a chain job name, else None.

    Leading date and category tags are dropped first, so
    `[C] My chain [2/4] write tests` and `05-14-26 [C] My chain [2/4] ...`
    both give title "My chain"."""
    clean = name or ""
    for _ in range(2):  # a date, then up to two tags: "[2026-05-14] [C] ..."
        for rx in _PREFIX_RES:
            clean = rx.sub("", clean, count=1)
    m = _CHAIN_NAME_RE.match(clean)
    if not m:
        return None
    return m.group(1).strip(), int(m.group(2)), int(m.group(3)), m.group(4).strip()


def job_timestamp(job):
    """Epoch seconds of a job's createdAt (ISO, `Z` or offset), or 0.0."""
    value = job.get("createdAt") or ""
    try:
        dt = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.timestamp()


def _chain_job(job, parsed):
    title, step, total, step_name = parsed
    return {
        "id": job.get("_id", ""),
        "step": step,
        "total": total,
        "name": step_name,
        "state": job.get("state") or "unknown",
        "backend": job.get("backend") or "claude",
        "created": job_timestamp(job),
    }


def split_runs(chain_jobs):
    """Group one chain's jobs into runs, oldest first.

    Sorted by creation time (then step); a job whose step number is not above
    the highest so far starts a new run. Each run is in step order."""
    ordered = sorted(chain_jobs, key=lambda j: (j["created"], j["step"]))
    runs, current, top = [], [], 0
    for job in ordered:
        if current and job["step"] <= top:
            runs.append(current)
            current, top = [], 0
        current.append(job)
        top = max(top, job["step"])
    if current:
        runs.append(current)
    return [sorted(run, key=lambda j: j["step"]) for run in runs]


# ── Run record, runner state ────────────────────────────────────────────────

def _read_json(path):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def read_run_record(paths):
    """chain-watch's run record: {started_at, alive, exit_code} or None.

    `alive` is true while its pid exists and the exit file the launch wrapper
    writes is not there yet. `exit_code` is that file's number, else None."""
    run = _read_json(paths["run_file"])
    if not run:
        return None
    started = run.get("started_at")
    started = float(started) if isinstance(started, (int, float)) else None
    exit_code = None
    exit_file = run.get("exit_file") or ""
    exited = bool(exit_file) and os.path.exists(exit_file)
    if exited:
        try:
            exit_code = int(Path(exit_file).read_text().strip())
        except (OSError, ValueError):
            exit_code = None
    return {
        "started_at": started,
        "alive": (not exited) and pid_alive(run.get("pid")),
        "exit_code": exit_code,
    }


def state_has_pending_step(state_file, now):
    """True when the runner's state file has a step that is not done or failed
    and the file was written within STATE_FRESH_SECS."""
    try:
        mtime = os.path.getmtime(state_file)
        lines = Path(state_file).read_text().splitlines()
    except OSError:
        return False
    if now - mtime > STATE_FRESH_SECS:
        return False
    for line in lines:
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].isdigit():
            if not (parts[1].startswith("done") or parts[1].startswith("failed")):
                return True
    return False


# ── The rules ───────────────────────────────────────────────────────────────

def is_running(run_jobs, record, state_file, now):
    """The one "running" rule: a job of the latest run is not terminal, or
    chain-watch's runner is alive, or the runner's state file has a pending
    step and is fresh."""
    if any(j["state"] not in TERMINAL_STATES for j in run_jobs):
        return True
    if record and record["alive"]:
        return True
    return state_has_pending_step(state_file, now)


def run_status(run_jobs, record, running):
    """never / running / done / failed / partial for the latest run.

    done: every job done and the last step is the chain's final step.
    failed: a job failed, or (no jobs left) the runner exited non-zero.
    partial: anything else that ran, e.g. stopped, cut short, or no outcome
    left to read."""
    if running:
        return "running"
    if run_jobs:
        if any(j["state"] == "failed" for j in run_jobs):
            return "failed"
        total = max(j["total"] for j in run_jobs)
        if all(j["state"] == "done" for j in run_jobs) and run_jobs[-1]["step"] >= total:
            return "done"
        return "partial"
    if record:
        if record["exit_code"] == 0:
            return "done"
        if record["exit_code"] is not None:
            return "failed"
        return "partial"
    return "never"


def format_run_date(ts):
    """`YYYY-MM-DD HH:MM` in local time, "" for no time."""
    if not ts:
        return ""
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


# ── collect_chains ──────────────────────────────────────────────────────────

def collect_chains(repo_root, jobs, now=None):
    """One dict per chain file:

        path, rel, title, date (from the file name), steps (in the file),
        step_names    step names parsed from the chain file's ## headings,
        status   one of STATUSES,
        last_run  "YYYY-MM-DD HH:MM" of the latest run, "" if never run,
        last_run_ts  the same as epoch seconds (0.0 if never run),
        jobs     the latest run's jobs in step order, each
                 {id, step, total, name, state, backend, created},
        all_step_names  the chain file's step names (same as step_names),
        pending_steps   steps not yet launched, each
                 {step, total, name, state: "queued"}; non-empty only
                 when the chain is running.

    `jobs` is the dashboard's job list (Claude state.json dicts and Devin
    sessions as the helper maps them). Jobs match a file when their chain
    title equals the file's first `# ` heading; two files with one title
    share their jobs."""
    now = time.time() if now is None else now
    by_title = {}
    for job in jobs or []:
        parsed = parse_chain_job_name(job.get("name", ""))
        if parsed:
            by_title.setdefault(parsed[0], []).append(_chain_job(job, parsed))

    chains = []
    for item in list_chain_files(repo_root):
        paths = chain_run_paths(repo_root, item["path"])
        record = read_run_record(paths)
        runs = split_runs(by_title.get(item["title"], []))
        run_jobs = runs[-1] if runs else []

        started = record["started_at"] if record else None
        if run_jobs and started is not None:
            first = min(j["created"] for j in run_jobs)
            if first < started - RUN_START_SLACK_SECS:
                # The run record is newer: its jobs are not in the list (yet),
                # and the ones listed belong to an earlier run.
                run_jobs = []

        running = is_running(run_jobs, record, paths["state_file"], now)
        status = run_status(run_jobs, record, running)
        if run_jobs:
            first_step = next((j for j in run_jobs if j["step"] == 1), run_jobs[0])
            run_ts = first_step["created"] or started or 0.0
        else:
            run_ts = started or 0.0
        all_names = item.get("step_names") or []
        all_meta = item.get("step_metadata") or []
        total = item["steps"]
        pending = []
        if status == "running":
            existing = {j["step"] for j in run_jobs}
            for step_num in range(1, total + 1):
                if step_num not in existing:
                    name = all_names[step_num - 1] if step_num <= len(all_names) else f"step-{step_num}"
                    meta = all_meta[step_num - 1] if step_num <= len(all_meta) else {}
                    pending.append({
                        "step": step_num,
                        "total": total,
                        "name": name,
                        "state": "queued",
                        "model": meta.get("model") or "",
                        "effort": meta.get("effort") or "",
                    })
        chains.append({
            **item,
            "status": status,
            "last_run": format_run_date(run_ts),
            "last_run_ts": run_ts,
            "jobs": run_jobs,
            "all_step_names": all_names,
            "pending_steps": pending,
        })
    return chains


# ── Plain print ─────────────────────────────────────────────────────────────

def render(chains):
    """Plain-text listing, for debugging and tests."""
    lines = []
    for c in chains:
        lines.append(f"{c['status']:<8} {c['last_run'] or '-':<16} "
                     f"{c['steps']} steps  {c['title']}  ({c['rel']})")
        for j in c["jobs"]:
            lines.append(f"           {j['step']}/{j['total']} {j['state']:<8} {j['name']}")
        for p in c.get("pending_steps") or []:
            lines.append(f"           {p['step']}/{p['total']} {p['state']:<8} {p['name']}")
    return "\n".join(lines)


def project_root(cwd=None):
    """The chain project for the dashboard started in `cwd` (default: the
    current folder), resolved as scripts/chain-watch.py's repo_root() does:
    $CHAIN_ROOT, else the git top level, else the folder itself. Keeps the
    launcher's list and logs in the project the runner will use. git is
    asked only when a .git sits in the folder or above it, so a folder
    outside any repo costs no subprocess."""
    explicit = os.environ.get("CHAIN_ROOT", "").strip()
    if explicit:
        return os.path.abspath(explicit)
    cwd = cwd or os.getcwd()
    if not _inside_git(cwd):
        return cwd
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=cwd,
            capture_output=True, text=True, timeout=10,
        )
        if top.returncode == 0 and isinstance(top.stdout, str) and top.stdout.strip():
            return top.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return cwd


def _inside_git(path):
    """True when `path` or a parent holds a .git (folder, or file for a worktree)."""
    path = os.path.abspath(path)
    while True:
        if os.path.exists(os.path.join(path, ".git")):
            return True
        parent = os.path.dirname(path)
        if parent == path:
            return False
        path = parent


def _main(argv):
    root = project_root()
    if "--root" in argv:
        root = argv[argv.index("--root") + 1]
    spec_path = Path(__file__).resolve().parent / "sb-agents-helper.py"
    import importlib.util
    spec = importlib.util.spec_from_file_location("helper", spec_path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    jobs = helper.read_jobs(helper.DEFAULT_JOBS_DIR)
    print(render(collect_chains(root, jobs)))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
