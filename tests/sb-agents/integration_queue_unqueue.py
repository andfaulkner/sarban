#!/usr/bin/env python3
"""x and X on the rows of a queue, in the real dashboard (driven through the
headless terminal `ht`) with the real queue watcher. Everything is isolated:
temp HOME, temp jobs dir, a fake `claude` (queue_park_fake_claude.py) and
fake job processes this script owns.

What it covers:
  - the `.` menu of a parked row and of a queued row offers both keys
  - X on a parked row takes it out of the queue: the job stays frozen and
    shows as a paused job, and the step behind it closes the gap
  - x on a parked row deletes the job: out of the queue, let go, `claude
    stop` and `claude rm`, its row gone
  - X on a queued row that has not started launches it and pauses it at
    once: a new paused job outside the queue, and the step behind it waits
    on what it waited on, not on the new job
  - Ctrl-P resumes that paused job and pauses it again, Shift-Z does
    nothing, and Ctrl-P on a queued row pauses and resumes its step
  - x on a queued row deletes it: no job is launched
  - a declined question changes nothing

Run directly:  python3 tests/sb-agents/integration_queue_unqueue.py
Needs a PTY, so not inside the Bash sandbox. Prints SKIP and exits 0 when `ht`
is missing. Ends with ALL PASS; exits 1 when a check fails.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import ht_frames as hf  # noqa: E402

if shutil.which("ht") is None:
    print("SKIP: ht not installed: brew install montanaflynn/tap/ht")
    sys.exit(0)

root = Path(tempfile.mkdtemp(prefix="sb-queue-unqueue-"))
for d in ("home/.claude/daemon", "jobs", "state", "logs", "bin"):
    (root / d).mkdir(parents=True)
(root / "state/env").write_text("")
shutil.copy(HERE / "queue_park_fake_claude.py", root / "bin/claude")
os.chmod(root / "bin/claude", 0o755)
prefs = root / "state/prefs.json"
roster_path = root / "home/.claude/daemon/roster.json"
cwd = str(REPO)
results = []


def check(label, ok, detail=""):
    results.append((label, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail and not ok else ""))


def state_path(jid):
    return root / "jobs" / jid / "state.json"


def job(jid, name, created):
    state_path(jid).parent.mkdir()
    state_path(jid).write_text(json.dumps({
        "state": "working", "tempo": "active",
        "name": name, "nameSource": "user", "template": "bg",
        "sessionId": jid + "-sess", "resumeSessionId": jid + "-sess",
        "daemonShort": jid, "cwd": cwd, "backend": "daemon",
        "intent": "prompt of " + name, "createdAt": created, "updatedAt": created}))


def kids(pid):
    out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout
    return [int(k) for k in out.split()]


def stat(pid):
    return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                          capture_output=True, text=True).stdout.strip()


def roster():
    return {j: w["pid"] for j, w in json.loads(roster_path.read_text())["workers"].items()}


def pid_frozen(pid):
    ks = kids(pid) if pid else []
    return bool(ks) and all(stat(k).startswith("T") for k in ks)


def pid_running(pid):
    ks = kids(pid) if pid else []
    return bool(ks) and not any(stat(k).startswith("T") for k in ks)


def frozen(jid):
    return pid_frozen(roster().get(jid))


def running(jid):
    return pid_running(roster().get(jid))


def spawn(jid):
    p = subprocess.Popen(["bash", "-c", "sleep 900 & wait"], start_new_session=True)
    time.sleep(0.3)
    with open(root / "pids.txt", "a") as f:
        f.write(f"{p.pid}\n")
    data = json.loads(roster_path.read_text()) if roster_path.exists() else {"workers": {}}
    data["workers"][jid] = {"pid": p.pid}
    roster_path.write_text(json.dumps(data))
    return p.pid


def queue():
    try:
        return json.loads((root / "jobs/queue.json").read_text())
    except (OSError, ValueError):
        return []


def after_of(qid):
    return next((e["after"] for e in queue() if e["id"] == qid), None)


def claude_calls():
    path = root / "logs/fake-claude.log"
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


def wait_for(cond, secs=45):
    end = time.time() + secs
    while time.time() < end:
        try:
            if cond():
                return True
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.5)
    return False


job("head0001", "HEAD: job at the head of the queue", "2026-12-01T06:00:00Z")
job("keep0002", "KEEP: parked job to take out", "2026-12-01T06:01:00Z")
job("gone0003", "GONE: parked job to delete", "2026-12-01T06:02:00Z")
pids = {j: spawn(j) for j in ("head0001", "keep0002", "gone0003")}
for j in ("keep0002", "gone0003"):
    for k in kids(pids[j]):
        os.kill(k, signal.SIGSTOP)


def entry(qid, after, name, **kw):
    return {"id": qid, "after": [after], "backend": "claude", "category": "",
            "name": name, "prompt": "do " + name, "cwd": cwd, "group_id": "",
            "created": "2026-12-01T06:06:00.000Z", **kw}


def parked(qid, after, jid, name):
    return entry(qid, after, name, job_id=jid,
                 hold={"pid": pids[jid], "mid_turn": False,
                       "at": "2026-12-01T06:06:00.000Z"})


(root / "jobs/queue.json").write_text(json.dumps([
    entry("q1q1q1q1", "head0001", "STEP ONE"),
    parked("h2h2h2h2", "queued:q1q1q1q1", "keep0002", "KEEP: parked job to take out"),
    parked("h3h3h3h3", "queued:h2h2h2h2", "gone0003", "GONE: parked job to delete"),
    entry("q4q4q4q4", "queued:h3h3h3h3", "STEP FOUR: launched paused"),
    entry("q5q5q5q5", "queued:q4q4q4q4", "STEP FIVE: deleted"),
    entry("q6q6q6q6", "queued:q5q5q5q5", "STEP SIX: stays queued"),
]))
prefs.write_text(json.dumps({"sort_mode": "date", "group_mode": "none"}))

fenv = hf.FrameEnv(root, "http://127.0.0.1:9")
env = fenv.env()
env.update({"SB_AGENTS_DASH_PREFS": str(prefs), "SB_AGENTS_PANEL": "0",
            "SB_AGENTS_USAGE_POLL_SECS": "0", "SB_AGENTS_VIEWS": str(root / "state/views.json"),
            "SB_AGENTS_QUEUE_WATCH_RELOAD": "0", "E2E_ROOT": str(root),
            "PATH": str(root / "bin") + ":" + env["PATH"]})
envargs = []
for k, v in env.items():
    envargs += ["--env", f"{k}={v}"]
cmd = (f"cd {cwd} && env -u JIRA_EMAIL -u JIRA_API_TOKEN -u SLACK_USER_TOKEN -u CLAUDE_JOB_DIR "
       f"{sys.executable} {hf.DASH} --jobs-dir {root}/jobs --sidecar {root}/state/sidecar.json "
       f"--archive-dir {root}/state/archive --archive-log {root}/state/archive.log "
       f"2>{root}/logs/dash.stderr")
r = hf.sh("ht", "run", "--size", "150x44", *envargs, "bash", "-c", cmd)
sid = json.loads(r.stdout)["id"]


def send(*keys, idle="900ms"):
    hf.sh("ht", "send", "--wait-idle", idle, "--timeout", "15s", sid, *keys)


def view():
    return hf.sh("ht", "view", sid).stdout


def show(title, text, grep=None):
    print(f"\n----- {title} -----")
    for line in text.splitlines():
        if line.strip() and (grep is None or any(g in line for g in grep)):
            print(line.rstrip()[:150])


def goto(text):
    """Cursor on the first table row that shows `text`."""
    send("<Home>")
    lines = view().splitlines()
    top = next(i for i, line in enumerate(lines) if line.startswith("✓")) + 2
    idx = next(i for i, line in enumerate(lines[top:]) if text in line)
    # The dashed line that closes a queue or chain is not a row the cursor
    # stops on.
    idx -= sum(1 for line in lines[top:top + idx] if "└╌" in line)
    if idx:
        send(*["<Down>"] * idx)


def row(text, frame=None):
    return next((l for l in (frame or view()).splitlines() if text in l), "")


def press(text, key, answer="y", settle=1.5):
    """Cursor on the row showing `text`, press `key`, answer the question.
    Returns (the frame with the question, the frame after)."""
    goto(text)
    send(key)
    asked = view()
    send(answer)
    time.sleep(settle)
    return asked, view()


ROWS = ["HEAD:", "KEEP:", "GONE:", "STEP", "queued", "parked", "paused", "▾", "▸"]
BOX = ["│", "┌", "└"]

try:
    time.sleep(4)
    send("<Home>")
    start = view()
    show("start", start, ROWS)
    check("the queue lists its six steps", "(6 queued)" in start)
    check("both parked jobs show as parked",
          "↳ parked" in row("keep0002", start) and "↳ parked" in row("gone0003", start))

    # ── menus ───────────────────────────────────────────────────────────
    goto("keep0002")
    send(".")
    menu = view()
    send("<Escape>")
    show("menu of a parked row", menu, ["Take out", "Delete"])
    take = row("Take out of the queue (stays paused)", menu)
    check("a parked row's menu offers X: take out of the queue (stays paused)",
          take and " X" in take, take)
    check("a parked row's menu offers x: Delete", " x" in row("Delete", menu), row("Delete", menu))
    goto("STEP SIX")  # not STEP ONE: the queue's header shows that name too
    send(".")
    menu = view()
    send("<Escape>")
    show("menu of a queued row", menu, ["Take out", "Delete"])
    take = row("Take out of the queue (launches it paused)", menu)
    check("a queued row's menu offers X: take out of the queue (launches it paused)",
          take and " X" in take, take)
    check("a queued row's menu offers x: Delete", " x" in row("Delete", menu), row("Delete", menu))

    # ── A. X on a parked row: out of the queue, still paused ────────────
    before = queue()
    asked, _ = press("keep0002", "X", answer="n")
    show("X on a parked row asks", asked, BOX)
    check("A X asks before taking a parked job out",
          "Take this job out of the queue? It stays paused" in asked)
    check("A answering no changes nothing", queue() == before and frozen("keep0002"))
    asked, after = press("keep0002", "X")
    check("A it says the job is out and still paused",
          "Taken out of the queue (still paused): KEEP: parked job to take out" in after,
          row("Taken out", after))
    check("A its step is out of the queue", after_of("h2h2h2h2") is None)
    check("A the step behind it waits on what it waited on",
          after_of("h3h3h3h3") == ["queued:q1q1q1q1"], str(after_of("h3h3h3h3")))
    check("A the job is still frozen, as the same process",
          frozen("keep0002") and roster().get("keep0002") == pids["keep0002"])
    line = row("keep0002", after)
    check("A it shows as a paused job outside the queue",
          "paused" in line and "↳" not in line, line)
    check("A no claude command was run", claude_calls() == [], str(claude_calls()))

    # ── B. x on a parked row: the job is deleted ────────────────────────
    before = queue()
    asked, _ = press("gone0003", "x", answer="n")
    show("x on a parked row asks", asked, BOX)
    check("B x asks before deleting a parked job",
          "Delete this parked job? (cannot undo)" in asked)
    check("B the question says X keeps the job",
          "X takes it out of the queue instead" in asked)
    check("B answering no changes nothing",
          queue() == before and frozen("gone0003") and claude_calls() == [])
    asked, after = press("gone0003", "x", settle=2.5)
    check("B it says the parked job is deleted",
          "Deleted parked job: GONE: parked job to delete" in after, row("Deleted", after))
    check("B its step is out of the queue", after_of("h3h3h3h3") is None)
    check("B the step behind it waits on what it waited on",
          after_of("q4q4q4q4") == ["queued:q1q1q1q1"], str(after_of("q4q4q4q4")))
    check("B claude stop, then claude rm, for that job only",
          claude_calls() == [["stop", "gone0003"], ["rm", "gone0003"]], str(claude_calls()))
    check("B its frozen process was let go before the stop",
          pid_running(pids["gone0003"]))
    check("B the job is gone: no job dir, off the roster, no row",
          not state_path("gone0003").exists() and "gone0003" not in roster()
          and not row("gone0003", after))

    # ── C. X on a queued row: launched, then paused at once ─────────────
    known = {p.name for p in (root / "jobs").iterdir() if p.is_dir()}
    asked, _ = press("STEP FOUR", "X", answer="n")
    show("X on a queued row asks", asked, BOX)
    check("C X asks before taking a queued job out",
          "Take this job out of the queue and pause it?" in asked)
    check("C the question says it is launched now and paused at once",
          "launched now and paused at once" in asked)
    check("C answering no launches nothing",
          after_of("q4q4q4q4") == ["queued:q1q1q1q1"]
          and not any("--bg" in c for c in claude_calls()))
    asked, after = press("STEP FOUR", "X", settle=4)
    new = [p.name for p in (root / "jobs").iterdir() if p.is_dir() and p.name not in known]
    check("C one new job was launched", len(new) == 1, str(new))
    jid = new[0] if new else ""
    launch = next((c for c in claude_calls() if "--bg" in c), [])
    check("C it was launched from the queued step's name and prompt",
          launch[:3] == ["--bg", "--name", "STEP FOUR: launched paused"]
          and launch[-1] == "do STEP FOUR: launched paused", str(launch))
    check("C the new job is paused", bool(jid) and frozen(jid))
    check("C it says the job is out of the queue and paused",
          "Out of the queue, paused: STEP FOUR: launched paused" in after,
          row("Out of the queue", after))
    check("C its step is out of the queue", after_of("q4q4q4q4") is None)
    check("C the step behind it waits on what it waited on, not on the new job",
          after_of("q5q5q5q5") == ["queued:q1q1q1q1"], str(after_of("q5q5q5q5")))
    line = row(jid, after) if jid else ""
    check("C it shows as a paused job outside the queue",
          "paused" in line and "↳" not in line, line)
    time.sleep(8)  # more than a watcher pass
    check("C the watcher leaves it paused and launches nothing behind it",
          bool(jid) and frozen(jid) and after_of("q5q5q5q5") == ["queued:q1q1q1q1"]
          and sum(1 for c in claude_calls() if "--bg" in c) == 1)

    # ── D. Ctrl-P resumes the job that was launched paused ──────────────
    send("r")
    time.sleep(2.5)
    goto(jid)
    send("<C-p>")
    time.sleep(1.5)
    check("D Ctrl-P resumes it", bool(jid) and running(jid),
          "\n".join(l for l in view().splitlines() if "Resumed" in l or "No running" in l))
    goto(jid)
    send("Z")
    time.sleep(1.5)
    check("D Shift-Z is not a key any more: the job runs on",
          bool(jid) and running(jid))
    goto(jid)
    send("<C-p>")
    time.sleep(1.5)
    check("D Ctrl-P pauses it again", bool(jid) and frozen(jid),
          "\n".join(l for l in view().splitlines() if "Paused" in l or "No running" in l))
    goto(jid)
    send("<C-p>")
    time.sleep(1.5)
    check("D Ctrl-P resumes it once more", bool(jid) and running(jid))

    def step_paused(qid):
        return bool(next(e for e in queue() if e["id"] == qid).get("paused"))

    goto("STEP FIVE")
    send("<C-p>")
    time.sleep(1.0)
    check("D Ctrl-P on a queued row that has not started pauses its step",
          step_paused("q5q5q5q5"),
          "\n".join(l for l in view().splitlines() if "STEP FIVE" in l))
    goto("STEP FIVE")
    send("<C-p>")
    time.sleep(1.0)
    check("D Ctrl-P again resumes the step", not step_paused("q5q5q5q5"))

    # ── E. x on a queued row: deleted, nothing launched ─────────────────
    before = queue()
    asked, _ = press("STEP FIVE", "x", answer="n")
    check("E x asks before deleting a queued job",
          "Delete the queued job? (it will not run)" in asked)
    check("E answering no changes nothing", queue() == before)
    asked, after = press("STEP FIVE", "x")
    check("E it says the queued job is deleted",
          "Deleted queued job: STEP FIVE: deleted" in after, row("Deleted", after))
    check("E its step is out of the queue", after_of("q5q5q5q5") is None)
    check("E the step behind it waits on what it waited on",
          after_of("q6q6q6q6") == ["queued:q1q1q1q1"], str(after_of("q6q6q6q6")))
    check("E nothing was launched, stopped or removed for it",
          claude_calls() == [["stop", "gone0003"], ["rm", "gone0003"], launch],
          str(claude_calls()))
    check("the queue ends with the two steps nothing touched",
          [e["id"] for e in queue()] == ["q1q1q1q1", "q6q6q6q6"], str(queue()))

    # ── F. X off a queue row, and K on a parked row ─────────────────────
    goto("head0001")
    send("X")
    time.sleep(0.5)
    check("F X on a job row is refused with a reason",
          "Move to a queued or parked row first" in view())
    send("<Home>")
    show("end", view(), ROWS)
    err = (root / "logs/dash.stderr").read_text().strip()
    check("the dashboard wrote nothing to stderr", not err, err[-800:])
finally:
    hf.sh("ht", "stop", sid)
    time.sleep(0.5)
    hf.sh("ht", "kill", sid)
    hf.sh("ht", "remove", sid)
    try:
        os.kill(int((root / "jobs/queue-watch.pid").read_text()), signal.SIGTERM)
    except (OSError, ValueError):
        pass
    subprocess.run(["pkill", "-f", f"--jobs-dir {root}/jobs"], capture_output=True)
    for line in (root / "pids.txt").read_text().split() if (root / "pids.txt").exists() else []:
        pid = int(line)
        for k in kids(pid):
            for sig in (signal.SIGCONT, signal.SIGKILL):
                try:
                    os.kill(k, sig)
                except OSError:
                    pass
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    shutil.rmtree(root, ignore_errors=True)
    bad = [label for label, ok in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks passed")
if bad or not results:
    print("FAILED: " + "; ".join(bad or ["no check ran"]))
    sys.exit(1)
print("ALL PASS")
