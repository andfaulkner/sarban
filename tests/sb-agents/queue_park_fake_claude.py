#!/usr/bin/env python3
"""Stand-in for `claude` in integration_queue_park.py and
integration_queue_unqueue.py: `--bg` makes a job dir with a live fake
process, `--bg --resume` brings a session's process back, `stop` ends one,
`rm` removes its job dir. Everything lives under $E2E_ROOT; each call is
logged to logs/fake-claude.log and each process it starts to pids.txt."""
import fcntl, json, os, shutil, subprocess, sys, time, uuid
from datetime import datetime, timezone

args = sys.argv[1:]
root = os.environ["E2E_ROOT"]
jobs = os.path.join(root, "jobs")
roster_path = os.path.join(os.environ["HOME"], ".claude", "daemon", "roster.json")
with open(os.path.join(root, "logs", "fake-claude.log"), "a") as f:
    f.write(json.dumps(args) + "\n")


def spawn():
    p = subprocess.Popen(["bash", "-c", "sleep 900 & wait"], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    time.sleep(0.3)
    with open(os.path.join(root, "pids.txt"), "a") as f:
        f.write(f"{p.pid}\n")
    return p.pid


def roster_set(jid, pid):
    with open(os.path.join(root, "roster.lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.load(open(roster_path))
        if pid:
            data["workers"][jid] = {"pid": pid}
        else:
            data["workers"].pop(jid, None)
        tmp = roster_path + ".tmp"
        json.dump(data, open(tmp, "w"))
        os.replace(tmp, roster_path)


def write_state(jid, **fields):
    path = os.path.join(jobs, jid, "state.json")
    state = json.load(open(path)) if os.path.exists(path) else {}
    state.update(fields)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(state, open(path + ".tmp", "w"))
    os.replace(path + ".tmp", path)


now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
if args[:1] == ["stop"]:
    roster_set(args[1], 0)
    sys.exit(0)
if args[:1] == ["rm"]:
    shutil.rmtree(os.path.join(jobs, args[1]), ignore_errors=True)
    sys.exit(0)
if "--bg" in args and "--resume" in args:
    session = args[args.index("--resume") + 1]
    for jid in os.listdir(jobs):
        path = os.path.join(jobs, jid, "state.json")
        if os.path.isfile(path) and json.load(open(path)).get("sessionId") == session:
            roster_set(jid, spawn())
            write_state(jid, state="working", tempo="active", updatedAt=now)
            print(f"backgrounded · {jid} · resumed")
            sys.exit(0)
    print("no such session", file=sys.stderr)
    sys.exit(1)
if "--bg" in args:
    name = args[args.index("--name") + 1]
    jid = uuid.uuid4().hex[:8]
    write_state(jid, state="working", tempo="active", name=name, nameSource="user",
                template="bg", sessionId=jid + "-sess", resumeSessionId=jid + "-sess",
                daemonShort=jid, cwd=os.getcwd(), backend="daemon", intent=args[-1],
                createdAt=now, updatedAt=now)
    roster_set(jid, spawn())
    print(f"backgrounded · {jid} · started")
    sys.exit(0)
sys.exit(1)
