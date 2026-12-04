#!/usr/bin/env python3
"""chain-watch — launch a chain (claude-chain / ./sb chain) detached and watch it to the end.

  chain-watch.py start  <chain-file> [--resume] [--force] [-- <claude-chain args>]
  chain-watch.py status <chain-file> [--json]
  chain-watch.py wait   <chain-file> [--timeout S] [--stall-after S]
                                     [--blocked-after S] [--dead-after S]
                                     [--poll S] [--json]

`start` runs `scripts/claude-chain <file> --stop-on-fail` in its own session,
the same way the `H` key in `./sb agents` does, so every step is an ordinary
chain job in the dashboard. Output goes to
tmp/chain-runs/logs/<stem>-launch-<timestamp>.log and a run record is written
beside the runner's own state file. It must run outside the Bash sandbox: the
runner calls `claude --bg`, which the sandbox blocks.

`wait` blocks until the chain needs a look, then prints one report. Exit code:

  0  finished         every step completed
  1  failed           the runner exited with a step not completed
  2  needs attention  a step is blocked, a step has gone quiet, or the runner died
  3  still running    --timeout passed with nothing wrong (a check-in)
  4  no run found, or a usage error

Everything `status` and `wait` read is a file (the launch log, the runner's
state file, each step job's state.json and transcript), so both work inside
the sandbox. The runner's liveness is the launch log's mtime: the runner
reprints a status line every poll (10 s by default) while it waits on a step.

"quiet" is a prompt to look, not proof of a stall: a step running one long
command writes nothing for the whole of it.

To rerun a chain from step N after a failure, use
`start <chain-file> -- --start-from N`. It works whatever the runner's saved
state says; `--resume` reruns steps an earlier --start-from run skipped.

If the runner dies while a step's job is still working, `wait` keeps waiting
for that job to stop before it reports `runner-dead`, so a restart never runs
beside an orphaned copy of the same step.

Works from any repository: `./sb chain-install` links it onto PATH as
`chain-watch`. The project is resolved the way claude-chain resolves it:
CHAIN_ROOT, else the git repository this is run from, else the current
directory (`./sb chain-watch` sets CHAIN_ROOT to the workspace). State lives in
the project's tmp/chain-runs/ (CHAIN_STATE_DIR overrides), and the runner is
started in the project root.

Env overrides (tests): SB_CHAIN_WATCH_ROOT (project root, wins over
CHAIN_ROOT), SB_CHAIN_WATCH_RUNNER (the claude-chain script),
SB_AGENTS_JOBS_DIR (~/.claude/jobs).
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SELF_DIR = Path(__file__).resolve().parent

EXIT_FINISHED = 0
EXIT_FAILED = 1
EXIT_ATTENTION = 2
EXIT_RUNNING = 3
EXIT_USAGE = 4

DONE_STATUSES = {"done", "done (prev)", "skipped"}
# Same idea as claude-chain's --settle-timeout: a job that reports "working"
# but has been idle with nothing in flight this long has really finished.
ORPHAN_SETTLE_SECS = 120

CHAIN_RE = re.compile(r"^Chain: (.*) \((\d+) steps?\)$")
STEP_RE = re.compile(r"^\[(\d+)/(\d+)\] (.*)$")
SKIP_SUFFIX = " — done in previous run, skipping"
BG_ID_RE = re.compile(r"backgrounded\s+\S+\s+([0-9a-f]{8})\b")
HEX8_RE = re.compile(r"\b[0-9a-f]{8}\b")
SUMMARY_RE = re.compile(r"^\s+\[(\d+)\] (.*)$")
SUMMARY_STATUSES = (
    "done (prev)", "preflight-failed", "launch-failed", "not-run", "dry-run",
    "skipped", "stopped", "failed", "pending", "done",
)
SUMMARY_NOTE_RE = re.compile(r"\s{2,}devin \S.*$")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def repo_root():
    """The project the chain belongs to, resolved as scripts/claude-chain does."""
    explicit = os.environ.get("SB_CHAIN_WATCH_ROOT") or os.environ.get("CHAIN_ROOT")
    if explicit:
        return Path(explicit).resolve()
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=10,
        )
        if top.returncode == 0 and top.stdout.strip():
            return Path(top.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        pass
    return Path.cwd().resolve()


def state_dir():
    override = os.environ.get("CHAIN_STATE_DIR")
    return Path(override) if override else repo_root() / "tmp" / "chain-runs"


def self_cmd():
    """How to name this command in a hint the reader will run."""
    explicit = os.environ.get("CHAIN_WATCH_CMD")
    if explicit:
        return explicit
    import shutil
    return "chain-watch" if shutil.which("chain-watch") else str(SELF_DIR / "chain-watch.py")


def runner_path():
    return os.environ.get("SB_CHAIN_WATCH_RUNNER") or str(SELF_DIR / "claude-chain")


def jobs_dir():
    return Path(os.environ.get("SB_AGENTS_JOBS_DIR") or Path.home() / ".claude" / "jobs")


def chain_paths(chain_file):
    """File names derived the way scripts/claude-chain derives its state file,
    so the run record sits beside it."""
    abs_path = os.path.abspath(chain_file)
    path_hash = hashlib.sha256(abs_path.encode()).hexdigest()[:8]
    stem = os.path.basename(abs_path)
    if stem.endswith(".md"):
        stem = stem[:-3]
    slug = re.sub(r"[^a-zA-Z0-9._-]", "-", stem)
    sdir = state_dir()
    return {
        "chain_file": abs_path,
        "stem": stem,
        "state_dir": sdir,
        "state_file": sdir / f"{slug}-{path_hash}.state",
        "run_file": sdir / f"{slug}-{path_hash}.run.json",
    }


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


def parse_iso(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# ─── Launch ──────────────────────────────────────────────────────────────────


def run_is_live(run, dead_after):
    """A recorded run with no exit code whose log was written recently."""
    if not run or mtime(run.get("exit_file", "")) is not None:
        return False
    beat = mtime(run.get("log", ""))
    return beat is not None and time.time() - beat < dead_after


def cmd_start(args):
    paths = chain_paths(args.chain_file)
    if not os.path.isfile(paths["chain_file"]):
        print(f"chain file not found: {paths['chain_file']}", file=sys.stderr)
        return EXIT_USAGE
    previous = read_json(paths["run_file"])
    if run_is_live(previous, args.dead_after) and not args.force:
        print(
            "A run of this chain is still going (log written in the last "
            f"{args.dead_after}s): {previous.get('log')}\n"
            "Starting a second runner would launch duplicate step jobs. "
            "Wait for it, or pass --force if you know it is dead.",
            file=sys.stderr,
        )
        return EXIT_USAGE

    extra = list(args.runner_args)
    cmd = [runner_path(), paths["chain_file"]]
    if "--stop-on-fail" not in extra:
        cmd.append("--stop-on-fail")
    if args.resume and "--resume" not in extra:
        cmd.append("--resume")
    cmd += extra

    logs_dir = paths["state_dir"] / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    # Same as the runner: keep the state dir out of the project's git status.
    ignore = paths["state_dir"] / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    log = logs_dir / f"{paths['stem']}-launch-{stamp}.log"
    exit_file = logs_dir / f"{paths['stem']}-launch-{stamp}.exit"
    # A second start in the same second (a run that failed at once, started
    # again) must not share the first one's files: its exit code would be
    # read as this run's before this run has done anything.
    attempt = 1
    while log.exists() or exit_file.exists():
        attempt += 1
        log = logs_dir / f"{paths['stem']}-launch-{stamp}-{attempt}.log"
        exit_file = logs_dir / f"{paths['stem']}-launch-{stamp}-{attempt}.exit"

    # The wrapper records the runner's exit code, so a later `wait` (which may
    # be sandboxed and unable to see this process) knows it ended and how.
    wrapper = 'rc=0; "$@" || rc=$?; printf "%s\\n" "$rc" > "$SB_CHAIN_WATCH_EXIT_FILE"'
    # CHAIN_ROOT pins the runner to this workspace, so its state file is the
    # one chain_paths() names whatever directory this was started from.
    env = dict(os.environ, SB_CHAIN_WATCH_EXIT_FILE=str(exit_file),
               CHAIN_ROOT=str(repo_root()), CHAIN_STATE_DIR=str(paths["state_dir"]))
    with open(log, "ab") as log_handle:
        proc = subprocess.Popen(
            ["bash", "-c", wrapper, "chain-watch"] + cmd,
            cwd=str(repo_root()), env=env, stdin=subprocess.DEVNULL,
            stdout=log_handle, stderr=subprocess.STDOUT, start_new_session=True,
        )

    run = {
        "chain_file": paths["chain_file"],
        "log": str(log),
        "exit_file": str(exit_file),
        "pid": proc.pid,
        "argv": cmd,
        "started_at": int(time.time()),
        "launches": (previous or {}).get("launches", 0) + 1,
        "earlier_logs": ((previous or {}).get("earlier_logs", [])
                         + ([previous["log"]] if previous and previous.get("log") else [])),
    }
    paths["run_file"].write_text(json.dumps(run, indent=2) + "\n")
    print(f"started: {' '.join(cmd)}")
    print(f"log: {log}")
    print(f"run record: {paths['run_file']}")
    return 0


# ─── Reading the run ─────────────────────────────────────────────────────────


def parse_log(text):
    """Chain name, step list and summary from one launch log. The runner
    redraws its status line with carriage returns, so split on those too."""
    info = {"name": "", "step_count": 0, "steps": {}, "summary": {}, "last_status": "",
            "aborted": False, "preflight_failed": False}
    current = None
    in_summary = False
    for raw in re.split(r"[\r\n]", ANSI_RE.sub("", text)):
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("=== Chain Summary ==="):
            in_summary = True
            current = None
            continue
        if in_summary:
            m = SUMMARY_RE.match(line)
            if m:
                rest = SUMMARY_NOTE_RE.sub("", m.group(2))
                for status in SUMMARY_STATUSES:
                    if rest.endswith(" " + status):
                        info["summary"][int(m.group(1))] = status
                        break
            continue
        m = CHAIN_RE.match(line)
        if m and not info["name"]:
            info["name"], info["step_count"] = m.group(1), int(m.group(2))
            continue
        m = STEP_RE.match(line)
        if m:
            num, name = int(m.group(1)), m.group(3)
            info["step_count"] = info["step_count"] or int(m.group(2))
            skipped = name.endswith(SKIP_SUFFIX)
            if skipped:
                name = name[: -len(SKIP_SUFFIX)]
            current = {"num": num, "name": name, "attempts": [], "outcome": "",
                       "prev_done": skipped, "awaiting_id": False, "devin_log": ""}
            info["steps"][num] = current
            if skipped:
                current = None
            continue
        stripped = line.strip()
        if stripped.startswith("Aborting chain"):
            info["aborted"] = True
        if stripped.startswith("Preflight still failing"):
            info["preflight_failed"] = True
        if current is None:
            continue
        if stripped.startswith("launching..."):
            current["awaiting_id"] = True
            current["outcome"] = ""
            continue
        if stripped.startswith("status:"):
            info["last_status"] = stripped
            current["awaiting_id"] = False
            continue
        if stripped.startswith("session: "):
            current["attempts"].append({"backend": "devin", "id": stripped[9:].strip()})
            current["awaiting_id"] = False
            continue
        if stripped.startswith("log: "):
            current["devin_log"] = stripped[5:].strip()
            continue
        if stripped.startswith("->"):
            current["outcome"] = stripped[2:].strip()
            current["awaiting_id"] = False
            continue
        if current["awaiting_id"]:
            m = BG_ID_RE.search(stripped) or HEX8_RE.search(stripped)
            if m:
                job_id = m.group(1) if m.re is BG_ID_RE else m.group(0)
                current["attempts"].append({"backend": "claude", "id": job_id})
                current["awaiting_id"] = False
    return info


def outcome_status(outcome):
    low = outcome.lower()
    if low.startswith("completed"):
        return "done"
    if low.startswith("stopped"):
        return "stopped"
    if low.startswith("failed to launch"):
        return "launch-failed"
    if low.startswith("failed") or low.startswith("blocked for over"):
        return "failed"
    return ""


def read_state_file(path):
    statuses = {}
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return statuses
    for line in lines:
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].isdigit():
            statuses[int(parts[0])] = parts[1]
    return statuses


def transcript_beat(state):
    """Newest write to the job's transcript or its subagents' transcripts."""
    path = state.get("linkScanPath")
    if not isinstance(path, str) or not path:
        return None, ""
    newest = mtime(path)
    sub_dir = Path(path[:-6] if path.endswith(".jsonl") else path) / "subagents"
    try:
        for entry in sub_dir.glob("agent-*.jsonl"):
            stamp = mtime(entry)
            if stamp and (newest is None or stamp > newest):
                newest = stamp
    except OSError:
        pass
    return newest, path


def job_info(job_id, now):
    """What the step's Claude job is doing, from its state.json."""
    state_path = jobs_dir() / job_id / "state.json"
    state = read_json(state_path)
    if not isinstance(state, dict):
        return {"id": job_id, "state": "unknown", "state_json": str(state_path)}
    in_flight = state.get("inFlight") or {}
    block = state.get("block") or {}
    questions = []
    for q in block.get("questions") or []:
        questions.append(q.get("question") or q.get("text") or json.dumps(q) if isinstance(q, dict) else str(q))
    beat, transcript = transcript_beat(state)
    stamps = [s for s in (beat, mtime(state_path), parse_iso(state.get("updatedAt"))) if s]
    last_activity = max(stamps) if stamps else None
    output = state.get("output")
    if isinstance(output, dict) and isinstance(output.get("result"), str):
        output = "result: " + output["result"]
    elif isinstance(output, (dict, list)):
        output = json.dumps(output)
    return {
        "id": job_id,
        "name": state.get("name", ""),
        "state": state.get("state", "unknown"),
        "tempo": state.get("tempo") or "",
        "detail": state.get("detail") or "",
        "needs": state.get("needs") or "",
        "questions": questions,
        "tasks_in_flight": int(in_flight.get("tasks") or 0),
        "task_kinds": in_flight.get("kinds") or [],
        "has_wake": in_flight.get("wake") is not None,
        "quiet_for": int(now - last_activity) if last_activity else None,
        "output": (output or "")[-600:] if isinstance(output, str) else "",
        "state_json": str(state_path),
        "transcript": transcript,
    }


def step_result(job_id):
    """The `result:` line a finished Claude step closed with, if it left one."""
    state = read_json(jobs_dir() / job_id / "state.json")
    output = state.get("output") if isinstance(state, dict) else None
    if isinstance(output, dict) and isinstance(output.get("result"), str):
        return output["result"].strip()[:400]
    return ""


def devin_info(session_id, log_path, now):
    info = {"id": session_id, "backend": "devin", "state": "running", "log": log_path}
    beat = mtime(log_path) if log_path else None
    info["quiet_for"] = int(now - beat) if beat else None
    try:
        out = subprocess.run(
            [sys.executable, str(SELF_DIR / "sb-agents-helper.py"), "devin-state", session_id],
            capture_output=True, text=True, timeout=15,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    parts = out.split("\t")
    if len(parts) >= 2 and parts[1] == "pending":
        info["state"] = "blocked"
        info["needs"] = f"Devin is waiting on a question (resume: devin -r {session_id})"
    return info


def job_busy(job):
    """The step's job is still doing something: used once the runner is gone,
    when nothing else will notice the job finishing."""
    if not job or job.get("state") not in ("working", "running"):
        return False
    if job.get("tempo") == "active" or job.get("tasks_in_flight") or job.get("has_wake"):
        return True
    quiet = job.get("quiet_for")
    return quiet is not None and quiet < ORPHAN_SETTLE_SECS


def collect(chain_file, opts):
    """One snapshot of the run: phase, per-step statuses, the current step's job."""
    now = time.time()
    paths = chain_paths(chain_file)
    run = read_json(paths["run_file"])
    snap = {
        "chain_file": paths["chain_file"],
        "run_file": str(paths["run_file"]),
        "state_file": str(paths["state_file"]),
        "phase": "no-run",
        "reason": "",
        "steps": [],
        "current": None,
    }
    if not run:
        saved = read_state_file(paths["state_file"])
        if saved:
            snap["reason"] = ("no chain-watch run record, but the runner left a state file "
                              "(the chain was started some other way)")
            snap["steps"] = [{"num": n, "name": "", "status": s, "jobs": []}
                             for n, s in sorted(saved.items())]
        else:
            snap["reason"] = "no run record for this chain file — run `start` first"
        return snap

    log_path = run.get("log", "")
    try:
        text = Path(log_path).read_text(errors="replace")
    except OSError:
        text = ""
    log = parse_log(text)
    saved = read_state_file(paths["state_file"])
    exit_raw = None
    try:
        exit_raw = Path(run.get("exit_file", "")).read_text().strip()
    except OSError:
        pass
    exited = exit_raw is not None
    beat = mtime(log_path)
    heartbeat_age = int(now - beat) if beat else None

    count = log["step_count"] or (max(saved) if saved else 0)
    seen = sorted(log["steps"])
    last_seen = seen[-1] if seen else 0
    steps = []
    for num in range(1, count + 1):
        parsed = log["steps"].get(num)
        status = log["summary"].get(num, "")
        if not status and parsed:
            if parsed["prev_done"]:
                status = "done (prev)"
            elif num == last_seen and not exited and not outcome_status(parsed["outcome"]):
                status = "running"
            else:
                status = outcome_status(parsed["outcome"]) or ("running" if not exited else "unknown")
        if not status and num < last_seen:
            # No header in the log: --start-from skipped it.
            status = saved.get(num) or "skipped"
        if not status:
            status = "not-run" if exited else "pending"
        steps.append({
            "num": num,
            "name": parsed["name"] if parsed else "",
            "status": status,
            "jobs": [a["id"] for a in parsed["attempts"]] if parsed else [],
            "result": (step_result(parsed["attempts"][-1]["id"])
                       if parsed and parsed["attempts"]
                       and parsed["attempts"][-1]["backend"] == "claude" else ""),
        })

    snap.update({
        "name": log["name"],
        "log": log_path,
        "launches": run.get("launches", 1),
        "started_at": run.get("started_at"),
        "elapsed": (int((mtime(run.get("exit_file", "")) if exited else now) - run["started_at"])
                    if run.get("started_at") else None),
        "heartbeat_age": heartbeat_age,
        "exit_code": int(exit_raw) if exited and exit_raw.lstrip("-").isdigit() else None,
        "last_status": log["last_status"],
        "steps": steps,
    })

    if exited:
        not_done = [s for s in steps if s["status"] not in DONE_STATUSES]
        if not steps:
            snap["phase"] = "failed"
            snap["reason"] = f"the runner exited ({exit_raw}) before any step started — read the log"
        elif not not_done and snap["exit_code"] == 0:
            snap["phase"] = "finished"
        else:
            snap["phase"] = "failed"
            first = not_done[0] if not_done else None
            if log["preflight_failed"]:
                snap["reason"] = "a preflight check kept failing — read the log for which one"
            elif first:
                snap["reason"] = f"step {first['num']} ({first['name']}) ended as {first['status']}"
            else:
                snap["reason"] = f"the runner exited with code {exit_raw}"
            if first:
                snap["failed_step"] = first["num"]
                snap["restart_from"] = first["num"]
        current = None
        if snap["phase"] == "failed" and not_done:
            current = log["steps"].get(not_done[0]["num"])
    else:
        current = log["steps"].get(last_seen) if last_seen else None

    if current and current["attempts"]:
        attempt = current["attempts"][-1]
        if attempt["backend"] == "devin":
            job = devin_info(attempt["id"], current["devin_log"], now)
        else:
            job = job_info(attempt["id"], now)
        job["step"] = current["num"]
        job["step_name"] = current["name"]
        job["attempt"] = len(current["attempts"])
        snap["current"] = job

    if exited:
        return snap

    snap["phase"] = "running"
    job = snap["current"]
    dead = heartbeat_age is None or heartbeat_age >= opts.dead_after
    if dead and job_busy(job):
        # Resuming now would launch a second copy of this step beside the
        # orphaned job, so keep waiting until that job stops.
        dead = False
        snap["runner_dead"] = True
        snap["reason"] = (
            f"the runner is gone, but step {job['step']}'s job is still working — "
            "waiting for it to stop before anything is relaunched"
        )
    if dead:
        snap["phase"] = "runner-dead"
        snap["reason"] = (
            f"the launch log has not been written for {heartbeat_age}s and no exit code was "
            "recorded: the runner process is gone (killed, crashed, or the machine slept)"
        )
        if job:
            finished = job.get("state") == "done" or job.get("output", "").startswith("result:")
            snap["restart_from"] = job["step"] + 1 if finished else job["step"]
    elif job and job.get("state") == "blocked":
        quiet = job.get("quiet_for") or 0
        if quiet >= opts.blocked_after:
            snap["phase"] = "blocked"
            snap["reason"] = (
                f"step {job['step']}'s job has been blocked for about {quiet}s"
                + (f": {job['needs']}" if job.get("needs") else "")
            )
    elif job and job.get("quiet_for") is not None and job["quiet_for"] >= opts.stall_after:
        snap["phase"] = "quiet"
        waiting = ""
        if job.get("tasks_in_flight"):
            waiting = (f" It has {job['tasks_in_flight']} background task(s) in flight "
                       f"({', '.join(job.get('task_kinds') or []) or 'unknown kind'}), "
                       "so it may just be waiting on its own command.")
        snap["reason"] = (
            f"step {job['step']}'s job has written nothing for {job['quiet_for']}s "
            f"(state {job.get('state')}, tempo {job.get('tempo') or '-'}).{waiting}"
        )
    return snap


# ─── Output ──────────────────────────────────────────────────────────────────


def fmt_secs(value):
    if value is None:
        return "?"
    value = int(value)
    if value < 120:
        return f"{value}s"
    if value < 7200:
        return f"{value // 60}m"
    return f"{value // 3600}h{(value % 3600) // 60:02d}m"


def render(snap):
    lines = [f"phase: {snap['phase']}" + (f" — {snap['reason']}" if snap["reason"] else "")]
    if snap.get("name"):
        done = sum(1 for s in snap["steps"] if s["status"] in DONE_STATUSES)
        lines.append(
            f"chain: {snap['name']} — {done}/{len(snap['steps'])} steps done, "
            f"elapsed {fmt_secs(snap.get('elapsed'))}, launch #{snap.get('launches', 1)}"
        )
    for step in snap["steps"]:
        jobs = f"  jobs: {', '.join(step['jobs'])}" if step["jobs"] else ""
        lines.append(f"  [{step['num']}] {step['status']:<12} {step['name']}{jobs}")
        if step.get("result"):
            lines.append(f"      result: {step['result']}")
    job = snap.get("current")
    if job:
        lines.append(
            f"step {job['step']} job {job['id']} (attempt {job['attempt']}): "
            f"state {job.get('state')}"
            + (f", tempo {job['tempo']}" if job.get("tempo") else "")
            + f", quiet for {fmt_secs(job.get('quiet_for'))}"
            + (f", {job['tasks_in_flight']} task(s) in flight" if job.get("tasks_in_flight") else "")
        )
        if job.get("detail"):
            lines.append(f"  doing: {job['detail']}")
        if job.get("needs"):
            lines.append(f"  needs: {job['needs']}")
        for question in job.get("questions") or []:
            lines.append(f"  question: {question}")
        if job.get("output"):
            lines.append(f"  output (tail): {job['output'].strip()[-300:]}")
        for key in ("state_json", "transcript", "log"):
            if job.get(key):
                lines.append(f"  {key}: {job[key]}")
    if snap.get("last_status") and snap["phase"] not in ("finished", "failed"):
        lines.append(f"runner: {snap['last_status']} (log written {fmt_secs(snap.get('heartbeat_age'))} ago)")
    if snap.get("log"):
        lines.append(f"log: {snap['log']}")
    restart = snap.get("restart_from")
    if restart and restart > len(snap["steps"]):
        lines.append("next: the last step's job finished, so there is nothing left to run")
    elif restart:
        lines.append(
            f"rerun from step {restart}: {self_cmd()} start "
            f"{snap['chain_file']} -- --start-from {restart}"
        )
    return "\n".join(lines)


def emit(snap, as_json):
    print(json.dumps(snap, indent=2) if as_json else render(snap))


def phase_exit(phase):
    return {
        "finished": EXIT_FINISHED,
        "failed": EXIT_FAILED,
        "blocked": EXIT_ATTENTION,
        "quiet": EXIT_ATTENTION,
        "runner-dead": EXIT_ATTENTION,
        "running": EXIT_RUNNING,
    }.get(phase, EXIT_USAGE)


def cmd_status(args):
    snap = collect(args.chain_file, args)
    emit(snap, args.json)
    return phase_exit(snap["phase"])


def cmd_wait(args):
    deadline = time.time() + args.timeout
    pending = ""
    while True:
        snap = collect(args.chain_file, args)
        phase = snap["phase"]
        if phase in ("finished", "failed", "no-run"):
            break
        if phase in ("blocked", "quiet", "runner-dead"):
            # Report only what two polls in a row agree on: right after the
            # machine wakes, the log looks stale until the runner's next poll.
            if pending == phase:
                break
            pending = phase
        else:
            pending = ""
        if time.time() >= deadline:
            if phase != "running":
                snap["phase"] = "running"
                snap["reason"] = ""
            break
        time.sleep(max(0.05, min(args.poll, deadline - time.time())))
    emit(snap, args.json)
    return phase_exit(snap["phase"])


def add_thresholds(parser):
    parser.add_argument("--stall-after", type=float, default=1200,
                        help="report a step whose job has written nothing for S seconds (default 1200)")
    parser.add_argument("--blocked-after", type=float, default=120,
                        help="report a step that has sat blocked for S seconds (default 120)")
    parser.add_argument("--dead-after", type=float, default=180,
                        help="treat the runner as gone when its log is S seconds old (default 180)")
    parser.add_argument("--json", action="store_true")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="chain-watch.py",
        description=__doc__.split("\n\n")[0],
        epilog="Run with no arguments for the full notes at the top of this file.",
    )
    sub = parser.add_subparsers(dest="command")
    p_start = sub.add_parser("start", help="launch the chain detached")
    p_start.add_argument("chain_file")
    p_start.add_argument("--resume", action="store_true",
                         help="skip steps a previous run completed")
    p_start.add_argument("--force", action="store_true",
                         help="start even if a run of this chain looks alive")
    p_start.add_argument("--dead-after", type=float, default=180, help=argparse.SUPPRESS)
    p_status = sub.add_parser("status", help="print one snapshot")
    p_status.add_argument("chain_file")
    add_thresholds(p_status)
    p_wait = sub.add_parser("wait", help="block until the chain needs a look")
    p_wait.add_argument("chain_file")
    p_wait.add_argument("--timeout", type=float, default=1800,
                        help="give up waiting after S seconds and report (default 1800)")
    p_wait.add_argument("--poll", type=float, default=15,
                        help="seconds between checks (default 15)")
    add_thresholds(p_wait)
    return parser


def main():
    argv = sys.argv[1:]
    runner_args = []
    if "--" in argv:
        split = argv.index("--")
        argv, runner_args = argv[:split], argv[split + 1:]
    args = build_parser().parse_args(argv)
    args.runner_args = runner_args
    if args.command == "start":
        return cmd_start(args)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "wait":
        return cmd_wait(args)
    print(__doc__)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
