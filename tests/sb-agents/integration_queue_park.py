#!/usr/bin/env python3
"""Park jobs in a queue with Q and run the queue to its end, in the real
dashboard (driven through the headless terminal `ht`) with the real queue
watcher. Everything is isolated: temp HOME, temp jobs dir, a fake `claude`
(queue_park_fake_claude.py) and fake job processes this script owns.

What it covers, with state.json files shaped like Claude Code's (they carry
"backend": "daemon"):
  - Q parks a paused job, a running job (freezing it) and a stopped job at
    the end of a named queue, and a paused job behind a job with no queue
  - the picker names the queue, its head job and its step count
  - Q is refused on a parked row and on a queued step
  - the watcher launches each queued step, then resumes each parked job as
    the same process (the stopped one is woken with --resume), in order
  - the queue keeps its name each time it moves on to a new head job
  - p pauses a parked job: the row shows paused, the queue reaches it and
    does not resume it, the watcher stays up, and after p again it is resumed

Run directly:  python3 tests/sb-agents/integration_queue_park.py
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

root = Path(tempfile.mkdtemp(prefix="sb-queue-park-"))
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


def job(jid, name, state, created, **kw):
    state_path(jid).parent.mkdir()
    state_path(jid).write_text(json.dumps({
        "state": state, "tempo": "active" if state == "working" else "idle",
        "name": name, "nameSource": "user", "template": "bg",
        "sessionId": jid + "-sess", "resumeSessionId": jid + "-sess",
        "daemonShort": jid, "cwd": cwd, "backend": "daemon",
        "intent": "prompt of " + name, "createdAt": created, "updatedAt": created, **kw}))


def kids(pid):
    out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout
    return [int(k) for k in out.split()]


def stat(pid):
    return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                          capture_output=True, text=True).stdout.strip()


def roster():
    return {j: w["pid"] for j, w in json.loads(roster_path.read_text())["workers"].items()}


def frozen(jid):
    pid = roster().get(jid)
    ks = kids(pid) if pid else []
    return bool(ks) and all(stat(k).startswith("T") for k in ks)


def running(jid):
    pid = roster().get(jid)
    ks = kids(pid) if pid else []
    return bool(ks) and not any(stat(k).startswith("T") for k in ks)


def spawn(jid):
    p = subprocess.Popen(["bash", "-c", "sleep 900 & wait"], start_new_session=True)
    time.sleep(0.3)
    with open(root / "pids.txt", "a") as f:
        f.write(f"{p.pid}\n")
    data = json.loads(roster_path.read_text()) if roster_path.exists() else {"workers": {}}
    data["workers"][jid] = {"pid": p.pid}
    roster_path.write_text(json.dumps(data))
    return p.pid


def finish(jid):
    """The job ends: state done, process gone, off the roster."""
    s = json.loads(state_path(jid).read_text())
    s.update(state="done", tempo="idle")
    state_path(jid).write_text(json.dumps(s))
    data = json.loads(roster_path.read_text())
    pid = data["workers"].pop(jid, {}).get("pid")
    tmp = str(roster_path) + ".t"
    Path(tmp).write_text(json.dumps(data))
    os.replace(tmp, roster_path)
    if pid:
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


def queue():
    try:
        return json.loads((root / "jobs/queue.json").read_text())
    except (OSError, ValueError):
        return []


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


def names():
    return json.loads(prefs.read_text()).get("queue_names", {})


job("head0001", "HEAD: job at the head of the queue", "working", "2026-12-01T06:00:00Z")
job("run00002", "RUNNING: job to park while it runs", "working", "2026-12-01T06:01:00Z")
job("paus0003", "PAUSED: job to park", "working", "2026-12-01T06:02:00Z")
job("stop0004", "STOPPED: job with no process", "stopped", "2026-12-01T06:03:00Z")
job("lone0005", "LONE: live job with no queue", "working", "2026-12-01T06:04:00Z")
job("extr0006", "EXTRA: paused job for a new queue", "working", "2026-12-01T06:05:00Z")
for j in ("head0001", "run00002", "paus0003", "lone0005", "extr0006"):
    spawn(j)
for j in ("paus0003", "extr0006"):
    for k in kids(roster()[j]):
        os.kill(k, signal.SIGSTOP)


def entry(qid, after, name):
    return {"id": qid, "after": [after], "backend": "claude", "category": "",
            "name": name, "prompt": "do " + name, "cwd": cwd, "group_id": "",
            "created": "2026-12-01T06:06:00.000Z"}


(root / "jobs/queue.json").write_text(json.dumps([
    entry("q1q1q1q1", "head0001", "STEP ONE: a queued step with a fairly long name to clip"),
    entry("q2q2q2q2", "queued:q1q1q1q1", "STEP TWO"),
]))
prefs.write_text(json.dumps({"queue_names": {"head0001": "MY NAMED QUEUE"},
                             "sort_mode": "date", "group_mode": "none"}))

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
    """Cursor on the first table row that shows `text` (search can't do
    this: it does not match queued or parked rows)."""
    send("<Home>")
    lines = view().splitlines()
    top = next(i for i, line in enumerate(lines) if line.startswith("✓")) + 2
    idx = next(i for i, line in enumerate(lines[top:]) if text in line)
    # The dashed line that closes a queue or chain is not a row the cursor
    # stops on.
    idx -= sum(1 for line in lines[top:top + idx] if "└╌" in line)
    if idx:
        send(*["<Down>"] * idx)


def clear():
    """Drop the Jobs tab search filter (a refused Q leaves it on)."""
    send("/")
    send("<Enter>")


ROWS = ["HEAD:", "RUNNING:", "PAUSED:", "STOPPED:", "LONE:", "EXTRA:", "STEP", "MY NAMED", "queued", "parked", "▾", "▸"]
BOX = ["│", "┌", "└"]


def park(search, pick, label):
    """Cursor on the job matching `search`, Q, filter the picker with `pick`, Enter."""
    send("/")
    send(search)
    send("<Enter>")
    send("Q")
    picker = view()
    send(pick)
    filtered = view()
    send("<Enter>")
    time.sleep(1.5)
    after = view()
    flash = next((l.strip() for l in after.splitlines()
                  if "Parked" in l or "Not moved" in l or "can't" in l), "")
    print(f"\n>>> {label}: {flash}")
    return picker, filtered, after, flash


try:
    time.sleep(4)
    send("<Home>")
    show("start", view(), ROWS)

    # ── A. a paused job onto the named queue ────────────────────────────
    picker, filtered, after, flash = park("PAUSED: job", "MY NAMED", "A paused job")
    show("picker (paused job)", picker, BOX)
    qline = next((l for l in picker.splitlines() if "MY NAMED QUEUE  —  after" in l), "")
    check("A picker lists the queue by its name, with its head job and step count",
          "after HEAD: job at the head of the q" in qline and "(2 steps)" in qline, qline)
    check("A picker offers the job with no queue as 'starts a queue'",
          any("after LONE: live job with no queue  (starts a queue)" in l for l in picker.splitlines()))
    check("A picker does not offer the queue's head job as a separate target",
          not any("after HEAD:" in l and "starts a queue" in l for l in picker.splitlines()))
    check("A typing the queue's name filters the picker to it",
          "1 match(es)" in filtered and "MY NAMED QUEUE  —  after" in filtered)
    check("A paused job parked (no 'job not found')",
          flash.startswith("Parked in queue MY NAMED QUEUE: PAUSED: job to park"), flash)
    q = {e.get("job_id"): e for e in queue()}
    check("A entry written: job_id, backend claude, waits behind step two",
          q.get("paus0003", {}).get("backend") == "claude"
          and q.get("paus0003", {}).get("after") == ["queued:q2q2q2q2"], str(q.get("paus0003")))
    check("A the paused job is still frozen", frozen("paus0003"))

    # ── B. a running job: paused by the park ────────────────────────────
    check("B the running job runs before the park", running("run00002"))
    picker, filtered, after, flash = park("RUNNING: job", "MY NAMED", "B running job")
    check("B running job parked", flash.startswith("Parked in queue MY NAMED QUEUE: RUNNING: job to park"), flash)
    check("B the park froze its process", frozen("run00002"))
    q = {e.get("job_id"): e for e in queue()}
    check("B it waits behind the first parked job",
          q.get("run00002", {}).get("after") == [f"queued:{q['paus0003']['id']}"], str(q.get("run00002")))

    # ── C. a stopped job with no process ────────────────────────────────
    picker, filtered, after, flash = park("STOPPED: job", "MY NAMED", "C stopped job")
    check("C stopped job parked", flash.startswith("Parked in queue MY NAMED QUEUE: STOPPED: job with no proc"), flash)
    q = {e.get("job_id"): e for e in queue()}
    check("C its hold records no process", q.get("stop0004", {}).get("hold", {}).get("pid") == 0, str(q.get("stop0004")))

    # ── D. a paused job behind a job with no queue ──────────────────────
    picker, filtered, after, flash = park("EXTRA: paused", "LONE", "D new queue")
    check("D parked behind the lone job, starting a queue",
          flash.startswith("Parked in a new queue after LONE: live job with no queue"), flash)
    q = {e.get("job_id"): e for e in queue()}
    check("D entry waits behind the lone job", q.get("extr0006", {}).get("after") == ["lone0005"], str(q.get("extr0006")))
    send("<Home>")
    frame = view()
    show("after the four parks", frame, ROWS)
    check("the queue shows 5 steps under its name", "MY NAMED QUEUE (5 queued)" in frame)
    check("three parked rows under it", sum("↳ parked" in l for l in frame.splitlines()) >= 3)

    # A parked job can't be parked again, and a queued step can't be parked.
    before = queue()
    goto("paus0003")
    send("Q")
    time.sleep(0.5)
    refusal = view()
    check("Q on a parked row is refused with a reason",
          "Already in a queue" in refusal,
          "\n".join(line for line in refusal.splitlines() if "queue" in line.lower()))
    goto("STEP TWO")
    send("Q")
    time.sleep(0.5)
    refusal = view()
    check("Q on a queued step is refused with a reason",
          "Queued job is not running yet" in refusal,
          "\n".join(line for line in refusal.splitlines() if "queue" in line.lower()))
    check("the refused Q presses changed nothing", queue() == before)
    watcher = root / "jobs/queue-watch.pid"
    check("the queue watcher is running", wait_for(lambda: watcher.exists(), 15))

    # ── E. the head job finishes: step one launches ─────────────────────
    finish("head0001")
    ok = wait_for(lambda: not any(e["id"] == "q1q1q1q1" for e in queue())
                  and all(not a.startswith("queued:q1q1q1q1") for e in queue() for a in e["after"]))
    check("E step one launched and the steps behind it were re-pointed", ok)
    n1 = next((e["after"][0] for e in queue() if e["id"] == "q2q2q2q2"), "")
    check("E step two now waits behind a real new job", bool(n1) and state_path(n1).exists(), n1)
    send("r")
    time.sleep(2.5)
    send("<Home>")
    frame = view()
    show("after step one launched", frame, ROWS)
    check("E the queue kept its name after moving on", "MY NAMED QUEUE (4 queued)" in frame)
    check("E the name is now stored under the new head job", names() == {n1: "MY NAMED QUEUE"}, str(names()))
    # the picker, as a user moving a paused job would see it now
    job("late0007", "LATE: another paused job", "working", "2026-12-01T06:20:00Z")
    spawn("late0007")
    for k in kids(roster()["late0007"]):
        os.kill(k, signal.SIGSTOP)
    send("r")
    time.sleep(2.5)
    send("/")
    send("LATE: another")
    send("<Enter>")
    send("Q")
    picker = view()
    show("picker after the queue moved on", picker, BOX)
    qline = next((l for l in picker.splitlines() if "MY NAMED QUEUE  —  after" in l), "")
    check("E picker still lists the queue by name, after its new head job",
          "after STEP ONE: a queued step with a" in qline and "(4 steps)" in qline, qline)
    send("<Enter>")
    time.sleep(1.5)
    flash = next((l.strip() for l in view().splitlines() if "Parked" in l or "Not moved" in l), "")
    check("E a paused job parks onto the queue after it moved on",
          flash.startswith("Parked in queue MY NAMED QUEUE: LATE: another paused job"), flash)

    # ── F. step one's job finishes: step two launches ───────────────────
    finish(n1)
    ok = wait_for(lambda: not any(e["id"] == "q2q2q2q2" for e in queue())
                  and not any(a.startswith("queued:q2q2q2q2") for e in queue() for a in e["after"]))
    check("F step two launched", ok)
    n2 = next((e["after"][0] for e in queue() if e.get("job_id") == "paus0003"), "")
    check("F the first parked job now waits behind step two's job", bool(n2) and n2 != n1 and state_path(n2).exists(), n2)
    check("F the parked jobs stay frozen while they wait", frozen("paus0003") and frozen("run00002"))
    send("r")
    time.sleep(2.5)
    check("F name followed to step two's job", names() == {n2: "MY NAMED QUEUE"}, str(names()))

    # ── G. the queue reaches the parked (paused) job: resumed, same job ──
    pid_before = roster()["paus0003"]
    finish(n2)
    ok = wait_for(lambda: not any(e.get("job_id") == "paus0003" for e in queue()) and running("paus0003"))
    check("G the parked job was resumed (its process runs again)", ok)
    check("G same process as before: resumed, not restarted", roster().get("paus0003") == pid_before)
    log = (root / "jobs/queue-watch.log").read_text()
    check("G the watcher logged a resume, not a launch", "resumed paus0003" in log, log[-300:])
    check("G the next parked job is still frozen", frozen("run00002"))
    check("G it now waits behind the resumed job",
          next((e["after"] for e in queue() if e.get("job_id") == "run00002"), None) == ["paus0003"])
    send("r")
    time.sleep(2.5)
    send("<Home>")
    frame = view()
    show("after the parked job was resumed", frame, ROWS)
    check("G name followed to the resumed job", names() == {"paus0003": "MY NAMED QUEUE"}, str(names()))
    check("G header shows the name with the 3 steps left", "MY NAMED QUEUE (3 queued)" in frame)

    # ── H. … then the job that was running when parked ──────────────────
    pid_before = roster()["run00002"]
    finish("paus0003")
    ok = wait_for(lambda: not any(e.get("job_id") == "run00002" for e in queue()) and running("run00002"))
    check("H the job parked while running was resumed", ok)
    check("H same process as before", roster().get("run00002") == pid_before)

    # ── I. … then the stopped job: woken as the same session ────────────
    finish("run00002")
    ok = wait_for(lambda: not any(e.get("job_id") == "stop0004" for e in queue()) and running("stop0004"), 60)
    check("I the stopped job was woken and runs", ok)
    calls = [json.loads(l) for l in (root / "logs/fake-claude.log").read_text().splitlines()]
    check("I woken with --resume of its own session, not relaunched from its prompt",
          any(c[:3] == ["--bg", "--resume", "stop0004-sess"] for c in calls), str(calls))
    launches = [c for c in calls if "--name" in c]
    check("only the two real steps were launched as new jobs",
          sorted(c[c.index("--name") + 1][:8] for c in launches) == ["STEP ONE", "STEP TWO"], str(launches))

    # ── J. … then the job parked after the queue had moved on ───────────
    pid_before = roster()["late0007"]
    finish("stop0004")
    ok = wait_for(lambda: not any(e.get("job_id") == "late0007" for e in queue()) and running("late0007"))
    check("J the job parked after the queue moved on was resumed", ok and roster().get("late0007") == pid_before)

    # ── K. the second queue (started by a park): p pauses its parked job ─
    check("K the other queue's parked job is still frozen", frozen("extr0006"))
    pid_before = roster()["extr0006"]
    send("r")
    time.sleep(2.5)
    goto("extr0006")
    send("p")
    time.sleep(1.5)
    frame = view()
    show("after p on the parked row", frame, ROWS + ["Paused", "paused"])
    check("K p on a parked row is not refused", "already paused" not in frame)
    check("K p says the queue will skip the parked job",
          "Paused 1 — the queue will skip the parked job until p again" in frame)
    check("K the row shows paused, not parked",
          any("extr0006" in l and "↳ paused" in l for l in frame.splitlines()))
    held = next((e for e in queue() if e.get("job_id") == "extr0006"), {})
    check("K the entry is flagged paused and is still a parked entry",
          held.get("paused") is True and held.get("after") == ["lone0005"], str(held))
    check("K the paused parked job is still frozen", frozen("extr0006"))
    finish("lone0005")
    # The queue reaches it now. A parked job would be resumed within a pass
    # or two (5 s each): a paused one must not be.
    time.sleep(20)
    check("K the queue reached it and did not resume it",
          any(e.get("job_id") == "extr0006" for e in queue()) and frozen("extr0006"))
    log = (root / "jobs/queue-watch.log").read_text()
    check("K the watcher logged no resume of it", "resumed extr0006" not in log, log[-300:])
    check("K the watcher stays up for the paused parked job",
          watcher.exists() and hf.sh("kill", "-0", watcher.read_text().strip()).returncode == 0)
    send("r")
    time.sleep(2.5)
    goto("extr0006")
    send("p")
    time.sleep(1.5)
    frame = view()
    check("K p again says the queue resumes it at its turn",
          "Unpaused 1 — the queue resumes the parked job at its turn" in frame,
          "\n".join(l for l in frame.splitlines() if "npaused" in l or "Resumed" in l))
    ok = wait_for(lambda: not any(e.get("job_id") == "extr0006" for e in queue()) and running("extr0006"))
    check("K once un-paused it was resumed, as the same process",
          ok and roster().get("extr0006") == pid_before)
    check("the queue is empty at the end", queue() == [], str(queue()))
    send("r")
    time.sleep(2.5)
    send("<Home>")
    show("end", view(), ROWS)
    print("\n----- queue-watch.log -----")
    print((root / "jobs/queue-watch.log").read_text())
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
