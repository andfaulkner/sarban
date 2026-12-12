#!/usr/bin/env python3
"""Deal with stuck jobs in the real dashboard (driven through the headless
terminal `ht`). Everything is isolated: temp HOME, temp jobs dir, and two
fake jobs this script owns, each a real process tree (a host, a stand-in for
Claude Code, a background shell and a `sleep` under it in which nothing ever
runs) with a state.json that says the turn is over and one shell is in
flight.

What it covers:
  - both jobs show `stuck` once nothing under their shells has run for the
    limit, and the tabs row shows the `2 stuck: W` chip
  - the footer leads with W on a stuck row
  - W opens the dialog: the job, how long nothing has run, the command
  - Esc changes nothing
  - the chip is a focus stop of the tabs row (→ past the last tab), drawn
    with a pointer on each side; Enter on it lists both stuck jobs with
    their commands; Enter on one opens its dialog, Esc there comes back to
    the list, Esc in the list closes it with nothing changed, and one more
    Esc takes the focus off the chip
  - a job that a search hides from the table is still counted on the chip
    and listed; its dialog says so and has no row to stop or open
  - Keep waiting: the row shows working, the chip counts one job less, and
    `sb agents-cli stuck` names the mark
  - Clear the mark: stuck again
  - Leave it running: the row shows idle
  - Stop the command: the shell and what ran under it are gone, the stand-in
    for Claude Code is not
  - Settings › Stuck jobs › at once: the other job's command is stopped by
    the dashboard, and the queue log says so

Run directly:  python3 tests/sb-agents/integration_stuck.py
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
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import ht_frames as hf  # noqa: E402

if shutil.which("ht") is None:
    print("SKIP: ht not installed: brew install montanaflynn/tap/ht")
    sys.exit(0)

HELPER = REPO / "scripts" / "sb-agents-helper.py"
QUIET_SECS = 6

root = Path(tempfile.mkdtemp(prefix="sb-stuck-"))
for d in ("home/.claude/daemon", "jobs", "state", "logs", "bin", "turns"):
    (root / d).mkdir(parents=True)
(root / "state/env").write_text("")
prefs = root / "state/prefs.json"
roster_path = root / "home/.claude/daemon/roster.json"
cwd = str(REPO)
results = []

# The host is the process the roster names; "Claude Code" under it starts the
# background shell and collects it when it ends, as the real one does.
(root / "bin/host.py").write_text(
    "import signal, subprocess, sys\n"
    "subprocess.Popen([sys.executable, sys.argv[1]])\n"
    "signal.pause()\n")
(root / "bin/fake_claude_code.py").write_text(
    "import signal, subprocess\n"
    "subprocess.Popen(['bash', '-c', 'sleep 100000; true']).wait()\n"
    "signal.pause()\n")


def check(label, ok, detail=""):
    results.append((label, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail and not ok else ""))


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def state_path(jid):
    return root / "jobs" / jid / "state.json"


def job(jid, name, label, tempo="idle"):
    """A job whose turn ended two minutes ago with one shell in flight."""
    state_path(jid).parent.mkdir(exist_ok=True)
    ended = time.time() - 120
    tmp = state_path(jid).with_suffix(".tmp")
    tmp.write_text(json.dumps({
        "state": "working", "tempo": tempo, "name": name, "nameSource": "user",
        "template": "bg", "sessionId": jid + "-sess", "daemonShort": jid,
        "cwd": cwd, "backend": "daemon", "intent": "prompt of " + name,
        "createdAt": iso(ended - 600), "updatedAt": iso(ended),
        "inFlight": {"tasks": 1, "queued": 0, "kinds": ["local_bash"],
                     "drainableMonitors": 0},
        "fan": [{"id": "sh-" + jid, "kind": "shell", "label": label,
                 "startedAt": int((ended - 300) * 1000)}],
    }))
    os.replace(tmp, state_path(jid))


def spawn(jid):
    p = subprocess.Popen(
        [sys.executable, str(root / "bin/host.py"), str(root / "bin/fake_claude_code.py")],
        start_new_session=True)
    with open(root / "pids.txt", "a") as f:
        f.write(f"{p.pid}\n")
    data = json.loads(roster_path.read_text()) if roster_path.exists() else {"workers": {}}
    data["workers"][jid] = {"pid": p.pid}
    roster_path.write_text(json.dumps(data))
    return p.pid


def tree(pid):
    """Every process under pid as {pid: command name}."""
    out = subprocess.run(["ps", "-eo", "pid=,ppid=,comm="], capture_output=True, text=True).stdout
    kids, names = {}, {}
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3:
            kids.setdefault(int(parts[1]), []).append(int(parts[0]))
            names[int(parts[0])] = os.path.basename(parts[2])
    found, stack = {}, list(kids.get(pid, []))
    while stack:
        cur = stack.pop()
        found[cur] = names.get(cur, "")
        stack.extend(kids.get(cur, []))
    return found


def shells(pid):
    return [p for p, name in tree(pid).items() if name in ("bash", "sleep")]


def wait_for(cond, secs=40):
    end = time.time() + secs
    while time.time() < end:
        try:
            if cond():
                return True
        except (OSError, ValueError, KeyError, StopIteration):
            pass
        time.sleep(0.5)
    return False


job("hung0001", "HAND: answered by hand", "python3 tests/slow.py > out.log")
job("auto0002", "AUTO: stopped by the setting", "npm run watch")
host1, host2 = spawn("hung0001"), spawn("auto0002")
check("each fake job has a shell and a sleep under it",
      wait_for(lambda: len(shells(host1)) == 2 and len(shells(host2)) == 2, 10))
prefs.write_text(json.dumps({"sort_mode": "name", "group_mode": "none",
                             "job_scope": "all"}))

fenv = hf.FrameEnv(root, "http://127.0.0.1:9")
env = fenv.env()
env.update({"SB_AGENTS_DASH_PREFS": str(prefs), "SB_AGENTS_PANEL": "0",
            "SB_AGENTS_USAGE_POLL_SECS": "0", "SB_AGENTS_VIEWS": str(root / "state/views.json"),
            "SB_AGENTS_BG_QUIET_SECS": str(QUIET_SECS), "SB_AGENTS_REFRESH_SECS": "2",
            "SB_AGENTS_TURNS_DIR": str(root / "turns")})
envargs = []
for k, v in env.items():
    envargs += ["--env", f"{k}={v}"]
cmd = (f"cd {cwd} && env -u JIRA_EMAIL -u JIRA_API_TOKEN -u SLACK_USER_TOKEN -u CLAUDE_JOB_DIR "
       f"{sys.executable} {hf.DASH} --jobs-dir {root}/jobs --sidecar {root}/state/sidecar.json "
       f"--archive-dir {root}/state/archive --archive-log {root}/state/archive.log "
       f"2>{root}/logs/dash.stderr")
r = hf.sh("ht", "run", "--size", "150x40", *envargs, "bash", "-c", cmd)
sid = json.loads(r.stdout)["id"]


def send(*keys, idle="900ms"):
    hf.sh("ht", "send", "--wait-idle", idle, "--timeout", "15s", sid, *keys)


def view():
    return hf.sh("ht", "view", sid).stdout


def line_of(text):
    return next(line for line in view().splitlines() if text in line)


def show(title, text):
    print(f"\n----- {title} -----")
    for line in text.splitlines():
        if line.strip():
            print(line.rstrip()[:150])


def goto(text):
    send("<Home>")
    lines = view().splitlines()
    top = next(i for i, line in enumerate(lines) if "HAND:" in line or "AUTO:" in line)
    idx = next(i for i, line in enumerate(lines[top:]) if text in line)
    if idx:
        send(*["<Down>"] * idx)


def cli(*argv):
    full = dict(os.environ, **env)
    full.pop("CLAUDE_JOB_DIR", None)
    return subprocess.run(
        [sys.executable, str(HELPER), "--jobs-dir", str(root / "jobs"), "stuck", *argv],
        capture_output=True, text=True, env=full).stdout


def watch_file(jid):
    return json.loads((root / "jobs" / jid / "sb-bg-watch.json").read_text())


try:
    ok = wait_for(lambda: " stuck " in line_of("HAND:") and " stuck " in line_of("AUTO:"))
    frame = view()
    show("both stuck", frame)
    check("A both jobs show stuck once nothing has run for the limit", ok)
    check("A the tabs row has the 2 stuck chip", "  2 stuck: W" in frame)

    goto("HAND:")
    frame = view()
    check("B the footer leads with W on a stuck row",
          any(line.startswith(" W=stuck: what it waits on") for line in frame.splitlines()))

    send("W")
    frame = view()
    show("W dialog", frame)
    check("C W opens the dialog for the job", "Background command — hung0001 HAND:" in frame)
    check("C it says how long nothing has run", "stuck: nothing under it has run for" in frame)
    check("C it names the command", "python3 tests/slow.py > out.log" in frame)
    check("C it offers the three answers, then the job actions",
          all(f" {n}  {label}" in frame for n, label in (
              (1, "Stop the command"), (2, "Keep waiting"), (3, "Leave it running"),
              (4, "Stop the job"), (5, "Open the job"))))
    send("<Escape>")
    time.sleep(1.2)
    check("D Esc closes it and changes nothing",
          "Background command —" not in view() and " stuck " in line_of("HAND:")
          and "ack" not in watch_file("hung0001") and len(shells(host1)) == 2)

    # The chip from the keyboard: ↑ from the first row climbs the button rows
    # to the tabs row, → walks its stops.
    FOCUSED_CHIP = "▸ 2 stuck: W ◂"

    def focus_chip():
        send("<Home>")
        send("<Up>", "<Up>", "<Up>")
        for _ in range(len("1234") + 3):
            if FOCUSED_CHIP in view():
                break
            send("<Right>")

    def in_list(frame):
        return [line for line in frame.splitlines()
                if "│" in line and ("hung0001" in line or "auto0002" in line)]

    focus_chip()
    frame = view()
    show("chip focused", frame)
    check("D2 the chip takes the focus, with a pointer on each side",
          FOCUSED_CHIP in frame)
    send("<Enter>")
    frame = view()
    show("stuck jobs list", frame)
    check("D2 Enter on it lists the stuck jobs", "Stuck jobs (2)" in frame)
    listed = in_list(frame)
    check("D2 both are in the list, with what they wait on",
          len(listed) == 2
          and any("python3 tests/slow.py > out.log" in line for line in listed)
          and any("npm run watch" in line for line in listed), "\n".join(listed))
    first = "hung0001" if "hung0001" in listed[0] else "auto0002"
    send("<Enter>")
    frame = view()
    show("dialog from the list", frame)
    check("D2 Enter on a job opens its dialog",
          f"Background command — {first}" in frame)
    send("<Escape>")
    time.sleep(1.2)
    check("D2 Esc there comes back to the list",
          "Stuck jobs (2)" in view() and "Background command —" not in view())
    send("<Escape>")
    time.sleep(1.2)
    frame = view()
    check("D2 Esc in the list closes it: nothing changed, the chip keeps the focus",
          "Stuck jobs (2)" not in frame and FOCUSED_CHIP in frame
          and " stuck " in line_of("HAND:") and " stuck " in line_of("AUTO:")
          and "ack" not in watch_file("hung0001")
          and len(shells(host1)) == 2 and len(shells(host2)) == 2)
    send("<Escape>")
    time.sleep(1.2)
    frame = view()
    check("D2 one more Esc takes the focus off the chip, and asks nothing",
          "  2 stuck: W" in frame and "▸" not in frame and "Quit" not in frame)

    # A search that leaves one stuck job out of the table.
    send("/")
    send("AUTO:")
    send("<Enter>")
    frame = view()
    check("D3 a search hides one stuck job; the chip still counts it",
          "HAND:" not in frame and "AUTO:" in frame and "  2 stuck: W" in frame)
    focus_chip()
    send("<Enter>")
    check("D3 the list still has both", len(in_list(view())) == 2)
    send("hung")
    send("<Enter>")
    frame = view()
    show("dialog of a hidden job", frame)
    check("D3 the hidden job's dialog opens and says the table hides it",
          "Background command — hung0001" in frame
          and "not in the table now" in frame)
    check("D3 it has the answers, and no row to stop or open",
          " 3  Leave it running" in frame and "Stop the job" not in frame
          and "Open the job" not in frame)
    for _ in range(3):  # the dialog, the list, the chip's focus
        send("<Escape>")
        time.sleep(1.2)
    send("/")
    send("<Escape>")
    time.sleep(1.2)
    check("D3 nothing changed, and the search is cleared",
          " stuck " in line_of("HAND:") and " stuck " in line_of("AUTO:")
          and "ack" not in watch_file("hung0001") and len(shells(host1)) == 2)

    goto("HAND:")
    send("W")
    send("2")
    ok = wait_for(lambda: " working " in line_of("HAND:"))
    frame = view()
    show("keep waiting", frame)
    check("E Keep waiting: the row shows working", ok)
    check("E the message says so", "Keep waiting: hung0001 shows working" in frame)
    check("E the chip counts one job less", "  1 stuck: W" in frame)
    check("E the mark is in the job's folder", watch_file("hung0001")["ack"]["as"] == "wait")
    listing = cli()
    check("E sb agents-cli stuck names the mark and the other stuck job",
          "marked 'keep waiting'" in listing and "auto0002" in listing, listing)

    goto("HAND:")
    send("W")
    frame = view()
    check("F a marked job's dialog offers to clear the mark", "Clear the mark" in frame)
    send("4")
    ok = wait_for(lambda: " stuck " in line_of("HAND:"))
    check("F Clear the mark: stuck again", ok and "ack" not in watch_file("hung0001"))

    goto("HAND:")
    send("W")
    send("3")
    ok = wait_for(lambda: " idle " in line_of("HAND:"))
    frame = view()
    show("leave it running", frame)
    check("G Leave it running: the row shows idle", ok)
    check("G the message says so", "Left running: hung0001 shows idle" in frame)
    check("G its processes were left alone", len(shells(host1)) == 2)
    check("G sb agents-cli stuck clear takes the mark away",
          "mark cleared" in cli("clear", "hung0001")
          and wait_for(lambda: " stuck " in line_of("HAND:")))

    goto("HAND:")
    send("W")
    send("1")
    ok = wait_for(lambda: not shells(host1), 10)
    frame = view()
    show("stop the command", frame)
    check("H Stop the command: the shell and its sleep are gone", ok)
    check("H Claude Code's own process is not", len(tree(host1)) == 1, str(tree(host1)))
    check("H the message says the job carries on",
          "Stopped the background command of hung0001 (2 process(es))" in frame)
    # What Claude Code does next: it tells the job, which starts a turn.
    job("hung0001", "HAND: answered by hand", "", tempo="active")
    check("H the job is working again once its turn starts",
          wait_for(lambda: " working " in line_of("HAND:")))
    check("H the other job is untouched while the setting is off",
          len(shells(host2)) == 2 and " stuck " in line_of("AUTO:"))

    send("S")
    send("hung")
    frame = view()
    show("settings", frame)
    check("I Settings has the row, set to never",
          "Stop a hung background command by itself" in frame and "never" in frame)
    send("<Enter>")
    send("at once")
    send("<Enter>")
    for _ in range(2):  # the first Esc clears the filter, the second closes
        send("<Escape>")
        time.sleep(1.2)
    ok = wait_for(lambda: not shells(host2), 20)
    check("I at once: the dashboard stops the other job's command", ok)
    check("I the pref is saved", json.loads(prefs.read_text()).get("stuck_auto_stop") == 0)
    log = (root / "jobs/queue-watch.log").read_text() if (root / "jobs/queue-watch.log").exists() else ""
    check("I the queue log says who stopped it",
          "auto0002: nothing under its background command had run for" in log
          and "the dashboard stopped the command" in log, log)
    show("end", view())
    err = (root / "logs/dash.stderr").read_text().strip()
    check("the dashboard wrote nothing to stderr", not err, err[-800:])
finally:
    hf.sh("ht", "stop", sid)
    time.sleep(0.5)
    hf.sh("ht", "kill", sid)
    hf.sh("ht", "remove", sid)
    subprocess.run(["pkill", "-f", f"--jobs-dir {root}/jobs"], capture_output=True)
    for line in (root / "pids.txt").read_text().split() if (root / "pids.txt").exists() else []:
        pid = int(line)
        for victim in list(tree(pid)) + [pid]:
            try:
                os.kill(victim, signal.SIGKILL)
            except OSError:
                pass

failed = [label for label, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} FAILED of {len(results)}: " + "; ".join(failed))
    print(f"(kept {root})")
    sys.exit(1)
shutil.rmtree(root, ignore_errors=True)
print(f"ALL PASS ({len(results)} checks)")
