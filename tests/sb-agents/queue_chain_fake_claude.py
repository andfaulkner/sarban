#!/usr/bin/env python3
"""Stand-in for `claude` in integration_queue_chain.py. `--bg` makes a job
dir under $HOME/.claude/jobs with a live fake process, then ends the job a
few seconds later: done with a result, or failed while a marker file in
$E2E_ROOT/fail/ names a word of the job's name. `stop` is accepted. Each call
is logged to logs/fake-claude.log and each process it starts to pids.txt."""
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

args = sys.argv[1:]
root = os.environ["E2E_ROOT"]
jobs = os.path.join(os.environ["HOME"], ".claude", "jobs")
roster_path = os.path.join(os.environ["HOME"], ".claude", "daemon", "roster.json")
STEP_SECS = float(os.environ.get("FAKE_STEP_SECS", "4"))


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def roster_set(jid, pid):
    with open(os.path.join(root, "roster.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = json.load(open(roster_path))
        except (OSError, ValueError):
            data = {"workers": {}}
        old = data["workers"].pop(jid, {}).get("pid")
        if pid:
            data["workers"][jid] = {"pid": pid}
        tmp = roster_path + ".tmp"
        json.dump(data, open(tmp, "w"))
        os.replace(tmp, roster_path)
    return old


def write_state(jid, **fields):
    path = os.path.join(jobs, jid, "state.json")
    state = json.load(open(path)) if os.path.exists(path) else {}
    state.update(fields)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(state, open(path + ".tmp", "w"))
    os.replace(path + ".tmp", path)


def fails(name):
    marks = os.path.join(root, "fail")
    return os.path.isdir(marks) and any(word in name for word in os.listdir(marks))


if args[:1] == ["--finish"]:
    # The detached half of --bg: the job's turn ends after a while.
    jid, name = args[1], args[2]
    time.sleep(STEP_SECS)
    if fails(name):
        write_state(jid, state="failed", tempo="idle", updatedAt=stamp())
    else:
        write_state(jid, state="done", tempo="idle", updatedAt=stamp(),
                    output={"result": "did " + name})
    pid = roster_set(jid, 0)
    if pid:
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass
    sys.exit(0)

with open(os.path.join(root, "logs", "fake-claude.log"), "a") as f:
    f.write(json.dumps(args) + "\n")
if args[:1] == ["stop"]:
    sys.exit(0)
if "--bg" in args:
    name = args[args.index("--name") + 1]
    jid = uuid.uuid4().hex[:8]
    now = stamp()
    write_state(jid, state="working", tempo="active", name=name, nameSource="user",
                template="bg", sessionId=jid + "-sess", resumeSessionId=jid + "-sess",
                daemonShort=jid, cwd=os.getcwd(), backend="daemon", intent=args[-1],
                createdAt=now, updatedAt=now)
    worker = subprocess.Popen(
        ["bash", "-c", "sleep 900 & wait"], start_new_session=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    finisher = subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "--finish", jid, name],
        start_new_session=True, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    with open(os.path.join(root, "pids.txt"), "a") as f:
        f.write(f"{worker.pid}\n{finisher.pid}\n")
    roster_set(jid, worker.pid)
    print(f"backgrounded · {jid} · {name}")
    sys.exit(0)
sys.exit(1)
