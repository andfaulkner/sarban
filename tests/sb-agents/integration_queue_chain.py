#!/usr/bin/env python3
"""A chain queued as a queue step, end to end: the real dashboard (driven
through the headless terminal `ht`), the real queue watcher, the real
chain-watch.py and the real chain runner (scripts/claude-chain). Only `claude`
is a stand-in (queue_chain_fake_claude.py). Everything is isolated: temp
HOME, temp jobs dir, a temp project with two chain files.

What it covers:
  - H, then Q queues a chain behind a live job; the launcher says `queued`
  - in the Jobs tab the queued chain is a chain header at the queue's ↳, and
    Enter unfolds it to its steps, each `queued`, named from the chain file
  - A queues a job behind the chain
  - when the job at the head ends the watcher starts the chain where it
    stands; its step jobs show under it in the queue and nowhere else; the
    job behind it is not launched while the chain runs
  - when the chain ends it leaves the queue (an ordinary chain from then
    on) and the job behind it is launched
  - a chain whose step fails stays in the queue marked failed with the step
    named, and what is queued behind it waits, unfailed
  - "Start again" on it resumes the run; when that finishes the queue goes on

Run directly:  python3 tests/sb-agents/integration_queue_chain.py
Needs a PTY, so not inside the Bash sandbox. Prints SKIP and exits 0 when `ht`
or `jq` is missing. Ends with ALL PASS; exits 1 when a check fails.
"""
import importlib.util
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

for tool, hint in (("ht", "brew install montanaflynn/tap/ht"), ("jq", "brew install jq")):
    if shutil.which(tool) is None:
        print(f"SKIP: {tool} not installed: {hint}")
        sys.exit(0)

_spec = importlib.util.spec_from_file_location(
    "helper", REPO / "scripts" / "sb-agents-helper.py")
helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helper)

root = Path(tempfile.mkdtemp(prefix="sb-queue-chain-")).resolve()
jobs = root / "home/.claude/jobs"
proj = root / "proj"
for d in ("home/.claude/daemon", "home/.claude/jobs", "state", "logs", "bin",
          "fail", "proj/docs/prompts"):
    (root / d).mkdir(parents=True)
(root / "state/env").write_text("")
shutil.copy(HERE / "queue_chain_fake_claude.py", root / "bin/claude")
os.chmod(root / "bin/claude", 0o755)
# The real runner, polling every second instead of every ten.
runner = root / "bin/claude-chain-fast"
runner.write_text(
    f'#!/usr/bin/env bash\nexec "{REPO}/scripts/claude-chain" "$@" --poll-interval 1\n'
)
os.chmod(runner, 0o755)
prefs = root / "state/prefs.json"
prefs.write_text(json.dumps({"sort_mode": "date", "group_mode": "none"}))
roster_path = root / "home/.claude/daemon/roster.json"
roster_path.write_text(json.dumps({"workers": {}}))
cwd = str(proj)
# Claude Code trusts the project, as it would any folder a job runs in: in an
# untrusted one the dashboard opens Claude Code's trust prompt before a chain
# is queued or started (integration_trust.py covers that).
(root / "home/.claude.json").write_text(json.dumps(
    {"projects": {os.path.realpath(cwd): {"hasTrustDialogAccepted": True}}}))
results = []

DEMO = proj / "docs/prompts/demo-2026-01-02-prompt.md"
DEMO.write_text(
    "# Demo\n\ncategory: C\n\n## plan\n\nPlan it.\n"
    "-----[NEXT_PROMPT]-----\n## build\n\nBuild it.\n"
    "-----[NEXT_PROMPT]-----\n## verify\n\nVerify it.\n"
)
FLAKY = proj / "docs/prompts/flaky-2026-01-01-prompt.md"
FLAKY.write_text(
    "# Flaky\n\ncategory: C\n\n## steady\n\nDo the first thing.\n"
    "-----[NEXT_PROMPT]-----\n## wobble\n\nDo the second thing.\n"
)


def check(label, ok, detail=""):
    results.append((label, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail and not ok else ""))


def state_path(jid):
    return jobs / jid / "state.json"


def job(jid, name, state, created):
    state_path(jid).parent.mkdir()
    state_path(jid).write_text(json.dumps({
        "state": state, "tempo": "active" if state == "working" else "idle",
        "name": name, "nameSource": "user", "template": "bg",
        "sessionId": jid + "-sess", "resumeSessionId": jid + "-sess",
        "daemonShort": jid, "cwd": cwd, "backend": "daemon",
        "intent": "prompt of " + name, "createdAt": created, "updatedAt": created}))


def spawn(jid):
    p = subprocess.Popen(["bash", "-c", "sleep 900 & wait"], start_new_session=True)
    time.sleep(0.3)
    with open(root / "pids.txt", "a") as f:
        f.write(f"{p.pid}\n")
    data = json.loads(roster_path.read_text())
    data["workers"][jid] = {"pid": p.pid}
    roster_path.write_text(json.dumps(data))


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
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass


def queue():
    return helper.read_queue(jobs)


def chain_entry(path):
    return next((e for e in queue() if e.get("chain_path") == str(path)), None)


def claude_calls():
    try:
        lines = (root / "logs/fake-claude.log").read_text().splitlines()
    except OSError:
        return []
    return [json.loads(line) for line in lines]


def launched(word):
    """Names of the jobs the fake claude was asked to start with `word` in them."""
    return [c[c.index("--name") + 1] for c in claude_calls()
            if "--bg" in c and word in c[c.index("--name") + 1]]


def step_jobs(title):
    out = {}
    for path in jobs.glob("*/state.json"):
        s = json.loads(path.read_text())
        if s.get("name", "").startswith(f"[C] {title} ["):
            out[s["name"]] = s.get("state")
    return out


def watch_log():
    try:
        return (jobs / "queue-watch.log").read_text()
    except OSError:
        return ""


def wait_for(cond, secs=60):
    end = time.time() + secs
    while time.time() < end:
        try:
            if cond():
                return True
        except (OSError, ValueError, KeyError, StopIteration):
            pass
        time.sleep(0.5)
    return False


job("head0001", "HEAD: job the first queue hangs off", "working", "2026-12-01T06:00:00Z")
job("lone0002", "LONE: job the second queue hangs off", "working", "2026-12-01T06:01:00Z")
for j in ("head0001", "lone0002"):
    spawn(j)

fenv = hf.FrameEnv(root, "http://127.0.0.1:9")
env = fenv.env()
env.update({
    "SB_AGENTS_JOBS_DIR": str(jobs),
    "SB_AGENTS_DASH_PREFS": str(prefs), "SB_AGENTS_PANEL": "0",
    "SB_AGENTS_USAGE_POLL_SECS": "0", "SB_AGENTS_VIEWS": str(root / "state/views.json"),
    "SB_AGENTS_QUEUE_WATCH_RELOAD": "0", "E2E_ROOT": str(root),
    "SB_CHAIN_WATCH_RUNNER": str(runner), "FAKE_STEP_SECS": "4",
    "PATH": str(root / "bin") + ":" + env["PATH"],
})
envargs = []
for k, v in env.items():
    envargs += ["--env", f"{k}={v}"]
cmd = (f"cd {cwd} && env -u JIRA_EMAIL -u JIRA_API_TOKEN -u SLACK_USER_TOKEN "
       f"-u CLAUDE_JOB_DIR -u CHAIN_ROOT -u CHAIN_STATE_DIR -u SB_CHAIN_WATCH_ROOT "
       f"{sys.executable} {hf.DASH} --jobs-dir {jobs} --sidecar {root}/state/sidecar.json "
       f"--archive-dir {root}/state/archive --archive-log {root}/state/archive.log "
       f"2>{root}/logs/dash.stderr")
r = hf.sh("ht", "run", "--size", "170x46", *envargs, "bash", "-c", cmd)
sid = json.loads(r.stdout)["id"]


def send(*keys, idle="900ms"):
    hf.sh("ht", "send", "--wait-idle", idle, "--timeout", "15s", sid, *keys)


def view():
    return hf.sh("ht", "view", sid).stdout


def refreshed():
    send("r")
    time.sleep(2.5)
    return view()


def lines_with(text, needle):
    return [line for line in text.splitlines() if needle in line]


def show(title, text, grep=None):
    print(f"\n----- {title} -----")
    for line in text.splitlines():
        if line.strip() and (grep is None or any(g in line for g in grep)):
            print(line.rstrip()[:170])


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


ROWS = ["HEAD:", "LONE:", "FOLLOW", "AFTER", "Demo", "Flaky", "queued", "▾", "▸"]
BOX = ["│", "┌", "└"]

try:
    time.sleep(4)
    send("<Home>")
    show("start", view(), ROWS)

    # ── A. queue a chain from the launcher ──────────────────────────────
    send("H")
    launcher = view()
    show("chain launcher", launcher, BOX)
    check("A the launcher lists both chain files, not run",
          len(lines_with(launcher, "not run")) == 2 and "Demo" in launcher
          and "Flaky" in launcher)
    check("A its hint offers Q=queue", "Q=queue" in launcher)
    send("Q")
    picker = view()
    show("queue picker", picker, BOX)
    check("A the picker offers to start a queue behind each live job",
          "Queue chain: Demo" in picker
          and len(lines_with(picker, "(starts a queue)")) == 2)
    send("first queue")     # only HEAD's name has it
    send("<Enter>")
    time.sleep(1.5)
    launcher = view()
    show("launcher after Q", launcher, BOX)
    # The launcher's own row: in its box (the line ends with the box's
    # border), not the table row behind it, which has a block's line.
    demo_line = next(
        (line for line in lines_with(launcher, "Demo")
         if line.rstrip().endswith("│") and "3 steps" in line), "")
    check("A the launcher says the chain is queued",
          "↳ Demo" in demo_line and "queued" in demo_line, demo_line)
    check("A a queued chain that never ran has nothing to unfold there",
          "▸" not in demo_line, demo_line)
    send("<Esc>")
    time.sleep(1.0)
    entry = chain_entry(DEMO)
    check("A the queue has the chain behind the job, with what its file says",
          entry is not None and entry["after"] == ["head0001"]
          and entry["backend"] == "chain" and entry["chain_category"] == "C"
          and entry["chain_steps"] == ["plan", "build", "verify"]
          and entry["cwd"] == cwd, str(entry))
    table = view()
    show("queued chain, folded", table, ROWS)
    header = (lines_with(table, "⛓ [C] Demo") or [""])[0]
    check("A the queued chain is a chain header at the queue's ↳",
          "↳ ▸ ⛓ [C] Demo (3/3 steps: 3 queued)" in header, header)
    check("A it is not drawn as a queued job", "↳ queued" not in header, header)

    goto("⛓ [C] Demo")
    send("<Enter>")
    table = view()
    show("queued chain, unfolded", table, ROWS)
    steps = [line for line in table.splitlines() if "[C] Demo [" in line]
    check("A Enter unfolds it to its three steps, each queued, named from the file",
          len(steps) == 3 and all("queued" in s for s in steps)
          and "[1/3] plan" in steps[0] and "[2/3] build" in steps[1]
          and "[3/3] verify" in steps[2], "\n".join(steps))
    check("A Enter did not start it", chain_entry(DEMO) is not None
          and not chain_entry(DEMO).get("chain_started") and not launched("Demo"))

    send("A")
    send("FOLLOW: runs after the whole chain")
    send("<Enter>")
    time.sleep(1.5)
    follow = next((e for e in queue() if "FOLLOW" in e.get("name", "")), None)
    check("A a job can be queued behind the chain",
          follow is not None and follow["after"] == [f"queued:{entry['id']}"],
          str(follow))
    table = view()
    show("with a job behind the chain", table, ROWS)
    order = [i for i, line in enumerate(table.splitlines())
             if "[3/3] verify" in line or ("FOLLOW" in line and "↳" in line)]
    check("A that job is listed after the chain's steps",
          len(order) == 2 and order[0] < order[1], str(order))

    # ── B. the queue reaches the chain ──────────────────────────────────
    finish("head0001")
    ok = wait_for(lambda: chain_entry(DEMO).get("chain_started"))
    check("B the watcher starts the chain when the job at the head ends", ok,
          watch_log()[-300:])
    check("B it stays in the queue, where it was, while it runs",
          chain_entry(DEMO) is not None and chain_entry(DEMO)["after"] == ["head0001"]
          and helper.queue_entry_state(chain_entry(DEMO)) == "running")
    ok = wait_for(lambda: "[C] Demo [1/3] plan" in step_jobs("Demo"))
    check("B the runner launches the first step", ok, str(claude_calls()))
    table = refreshed()
    show("chain running", table, ROWS)
    check("B the step job shows once, under the chain in the queue",
          len(lines_with(table, "[C] Demo [1/3] plan")) == 1
          and len(lines_with(table, "⛓ [C] Demo (")) == 1
          and "↳" in (lines_with(table, "⛓ [C] Demo (") or [""])[0], table[-600:])
    lines = table.splitlines()
    at = {key: next((i for i, line in enumerate(lines) if text in line), -1)
          for key, text in (("header", "⛓ [C] Demo ("), ("step", "[C] Demo [1/3] plan"),
                            ("follow", "FOLLOW"))}
    check("B between the chain's header and the job behind it",
          0 <= at["header"] < at["step"] < at["follow"], str(at))
    check("B the steps not launched yet are still listed as queued",
          any("queued" in line for line in lines_with(table, "[3/3] verify")))
    check("B the job behind the chain is not launched while it runs",
          not launched("FOLLOW"))

    ok = wait_for(lambda: chain_entry(DEMO) is None, 90)
    check("B the chain leaves the queue when it ends", ok, watch_log()[-400:])
    check("B all three steps ran, in order",
          [n.split("] ")[-1] for n in launched("Demo")] == ["plan", "build", "verify"],
          str(launched("Demo")))
    ok = wait_for(lambda: launched("FOLLOW"), 30)
    check("B then the job behind it is launched", ok, watch_log()[-400:])
    check("B the queue is empty", wait_for(lambda: queue() == [], 15), str(queue()))
    log = watch_log()
    check("B the watcher logged the start and the end",
          "chain_started" in log and "chain_finished" in log, log[-400:])
    table = refreshed()
    show("chain finished", table, ROWS)
    done = (lines_with(table, "⛓ ✅ [C] Demo") or [""])[0]
    check("B the finished chain is an ordinary chain, out of the queue",
          "(3/3 steps: 3 done)" in done and "↳" not in done, done)

    # ── C. a chain whose step fails ─────────────────────────────────────
    (root / "fail/wobble").write_text("")
    chains = helper._chains_module()
    info = chains.read_chain_file(str(FLAKY))
    flaky = helper.new_queue_entry(
        "lone0002", "chain", "", info["title"], "", cwd, chain_path=str(FLAKY),
        chain_category=info["category"], chain_steps=info["step_names"],
    )
    helper.enqueue(jobs, flaky)
    helper.enqueue(jobs, helper.new_queue_entry(
        f"queued:{flaky['id']}", "claude", "", "AFTER-FLAKY: runs after the flaky chain",
        "do it", cwd,
    ))
    table = refreshed()
    show("second queue", table, ROWS)
    check("C a chain queued from outside shows the same way",
          "↳ ▸ ⛓ [C] Flaky (2/2 steps: 2 queued)" in table)
    finish("lone0002")
    send("r")       # a reload starts the watcher again (it left when idle)
    ok = wait_for(lambda: chain_entry(FLAKY).get("error"), 90)
    failed = chain_entry(FLAKY)
    check("C the failed chain stays in the queue, marked, with the step named",
          ok and "step 2" in failed["error"] and "wobble" in failed["error"],
          str(failed) + watch_log()[-300:])
    after = next(e for e in queue() if "AFTER-FLAKY" in e["name"])
    check("C the job behind it waits and is not failed",
          not after.get("error") and not launched("AFTER-FLAKY"), str(after))
    time.sleep(6)       # one more watcher pass changes nothing
    check("C nothing is retried or launched untold",
          len(launched("wobble")) == 2 and not launched("AFTER-FLAKY")
          and chain_entry(FLAKY) is not None, str(launched("Flaky")))
    table = refreshed()
    show("chain failed", table, ROWS)
    header = (lines_with(table, "⛓ [C] Flaky") or [""])[0]
    check("C its header says where it stopped", "chain stopped at step 2" in header,
          header)

    (root / "fail/wobble").unlink()
    goto("⛓ [C] Flaky")
    send(".")
    menu = view()
    show("actions on the failed chain", menu, BOX)
    check("C the menu offers to start it again", "Start again" in menu)
    send("Start again")
    send("<Enter>")
    confirm = view()
    show("confirm", confirm, BOX)
    check("C it asks first, and says it resumes",
          "Start this chain again?" in confirm and "resumes" in confirm)
    send("y")
    ok = wait_for(lambda: chain_entry(FLAKY) is None, 90)
    check("C started again, it runs to its end and leaves the queue", ok,
          watch_log()[-400:])
    run_file = next((proj / "tmp/chain-runs").glob("flaky-*.run.json"))
    check("C the second run resumed the first",
          "--resume" in json.loads(run_file.read_text())["argv"])
    check("C the step that had completed was not run again",
          len(launched("steady")) == 1, str(launched("Flaky")))
    ok = wait_for(lambda: launched("AFTER-FLAKY"), 30)
    check("C then the job behind it is launched", ok, watch_log()[-400:])

    table = refreshed()
    show("end", table, ROWS)
    print("\n----- queue-watch.log -----")
    print(watch_log())
    err = (root / "logs/dash.stderr").read_text().strip()
    check("the dashboard wrote nothing to stderr", not err, err[-800:])
finally:
    hf.sh("ht", "stop", sid)
    time.sleep(0.5)
    hf.sh("ht", "kill", sid)
    hf.sh("ht", "remove", sid)
    try:
        os.kill(int((jobs / "queue-watch.pid").read_text()), signal.SIGTERM)
    except (OSError, ValueError):
        pass
    subprocess.run(["pkill", "-f", f"--jobs-dir {jobs}"], capture_output=True)
    subprocess.run(["pkill", "-f", str(root)], capture_output=True)
    for line in (root / "pids.txt").read_text().split() if (root / "pids.txt").exists() else []:
        try:
            os.killpg(int(line), signal.SIGKILL)
        except OSError:
            pass
    shutil.rmtree(root, ignore_errors=True)
    bad = [label for label, ok in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} checks passed")
if bad or not results:
    print("FAILED: " + "; ".join(bad or ["no check ran"]))
    sys.exit(1)
print("ALL PASS")
