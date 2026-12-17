#!/usr/bin/env python3
"""Claude Code's trust prompt from the real dashboard, driven through the
headless terminal `ht`. Everything is isolated: temp HOME (so a temp
~/.claude.json), jobs dir, prefs and a stand-in `claude` first on PATH.

The stand-in does what the real one does for the dashboard:
  claude /exit        asks "trust <folder>? [y/N]" on the terminal; y saves the
                      answer in ~/.claude.json and exits 0, anything else
                      exits 1
  claude --bg …       refuses in a folder ~/.claude.json does not trust, with
                      Claude Code's own "Workspace not trusted" line; else
                      makes a job dir

In a git repo Claude Code does not trust:
  - n, a prompt, Enter: the dashboard leaves the screen to Claude Code, which
    asks its question; "n" brings the dashboard back with
    `Launch cancelled: folder not trusted`, and no job was started
  - the same again with "y": the job starts, and the folder is trusted
  - a third job starts with no question

Run directly:  python3 tests/sb-agents/integration_trust.py
Needs a PTY, so not inside the Bash sandbox. Prints SKIP and exits 0 when `ht`
is missing. Ends with ALL PASS; exits 1 when a check fails.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ht_frames as hf  # noqa: E402

if shutil.which("ht") is None:
    print("SKIP: ht not installed: brew install montanaflynn/tap/ht")
    sys.exit(0)

HARD_LIMIT_SECS = 120
STARTED = time.time()
QUESTION = "FAKE CLAUDE CODE: trust"

root = Path(tempfile.mkdtemp(prefix="sb-trust-")).resolve()
for d in ("home/.claude", "jobs", "state", "logs", "bin", "turns"):
    (root / d).mkdir(parents=True)
(root / "state/env").write_text("")
(root / "home/.gitconfig").write_text(
    "[user]\n\tname = Git Name\n\temail = git@example.com\n[init]\n\tdefaultBranch = main\n")
config = root / "home/.claude.json"
calls_log = root / "calls.log"
results = []

FAKE_CLAUDE = f"""#!{sys.executable}
import json, os, sys, uuid
args = sys.argv[1:]
with open({str(calls_log)!r}, "a") as log:
    log.write(json.dumps(args) + "\\n")
config = {str(config)!r}
cwd = os.path.realpath(os.getcwd())
try:
    projects = json.load(open(config)).get("projects", {{}})
except OSError:
    projects = {{}}
if args == ["/exit"]:
    tty = open("/dev/tty", "r+")
    tty.write("{QUESTION} %s? [y/N] " % cwd)
    tty.flush()
    if tty.readline().strip() != "y":
        sys.exit(1)
    projects.setdefault(cwd, {{}})["hasTrustDialogAccepted"] = True
    json.dump({{"projects": projects}}, open(config, "w"))
    sys.exit(0)
if args[:1] == ["--bg"]:
    if not (projects.get(cwd) or {{}}).get("hasTrustDialogAccepted"):
        sys.exit("Workspace not trusted. Run `claude` in %s once and accept "
                 "the trust prompt, then retry." % cwd)
    jid = uuid.uuid4().hex[:8]
    folder = os.path.join({str(root / "jobs")!r}, jid)
    os.makedirs(folder)
    stamp = "2026-02-01T00:00:00Z"
    json.dump({{"name": args[args.index("--name") + 1], "state": "working",
               "cwd": cwd, "createdAt": stamp, "updatedAt": stamp}},
              open(os.path.join(folder, "state.json"), "w"))
    print("backgrounded " + jid)
    sys.exit(0)
sys.exit(1)
"""
(root / "bin/claude").write_text(FAKE_CLAUDE)
(root / "bin/claude").chmod(0o755)


def check(label, ok, detail=""):
    results.append((label, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail and not ok else ""))


def calls():
    if not calls_log.exists():
        return []
    return [json.loads(line) for line in calls_log.read_text().splitlines()]


def trusted(folder):
    try:
        projects = json.loads(config.read_text())["projects"]
    except (OSError, KeyError, ValueError):
        return False
    return bool(projects.get(str(folder), {}).get("hasTrustDialogAccepted"))


class Dash:
    def __init__(self, cwd, size="120x40"):
        env = hf.FrameEnv(root, "http://127.0.0.1:9").env()
        env.update({
            "SB_AGENTS_DASH_PREFS": str(root / "state/prefs.json"),
            "SB_AGENTS_PANEL": "0", "SB_AGENTS_USAGE_POLL_SECS": "0",
            "SB_AGENTS_VIEWS": str(root / "state/views.json"),
            "SB_AGENTS_TURNS_DIR": str(root / "turns"),
            "SB_AGENTS_ENV_FILE": str(root / "state/env"),
            "SB_SETUP_BASE_ENV": str(root / "state/env"),
            "SB_AGENTS_CLAUDE_SETTINGS": str(root / "home/.claude/settings.json"),
            "SBAGENTS_CONFIG_DIR": str(root / "home/.config/sarban"),
            "XDG_CONFIG_HOME": str(root / "home/.config"),
            "GIT_CONFIG_GLOBAL": str(root / "home/.gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
            "PATH": f"{root}/bin:" + env["PATH"],
        })
        envargs = []
        for k, v in env.items():
            envargs += ["--env", f"{k}={v}"]
        cmd = (f"cd {cwd} && env -u JIRA_EMAIL -u JIRA_API_TOKEN -u SLACK_USER_TOKEN "
               f"-u CLAUDE_JOB_DIR -u CLAUDE_CONFIG_DIR -u SB_AGENTS_CLAUDE_CONFIG "
               f"-u TMUX -u TMUX_PANE "
               f"{sys.executable} {hf.DASH} --jobs-dir {root}/jobs "
               f"--sidecar {root}/state/sidecar.json --archive-dir {root}/state/archive "
               f"--archive-log {root}/state/archive.log 2>{root}/logs/dash.stderr")
        r = hf.sh("ht", "run", "--size", size, *envargs, "bash", "-c", cmd)
        if r.returncode:
            raise RuntimeError(r.stderr)
        self.sid = json.loads(r.stdout)["id"]

    def send(self, *keys, idle="700ms"):
        if time.time() - STARTED > HARD_LIMIT_SECS:
            raise TimeoutError(f"over {HARD_LIMIT_SECS}s")
        hf.sh("ht", "send", "--wait-idle", idle, "--timeout", "15s", self.sid, *keys)

    def view(self):
        return hf.sh("ht", "view", self.sid).stdout

    def wait(self, text, secs=20):
        end = time.time() + secs
        while time.time() < end:
            if text in self.view():
                return True
            time.sleep(0.3)
        return False

    def stop(self):
        hf.sh("ht", "stop", self.sid)
        time.sleep(0.4)
        hf.sh("ht", "kill", self.sid)
        hf.sh("ht", "remove", self.sid)


def show(title, text):
    print(f"\n----- {title} -----")
    for line in text.splitlines():
        if line.strip():
            print(line.rstrip()[:130])


def new_job(d, prompt):
    """n, the prompt, Enter: the new-job editor and its launch."""
    d.send("n")
    d.send(prompt)
    d.send("<Enter>", idle="1500ms")


def scenario():
    repo = root / "work" / "my-app"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    d = Dash(repo)
    try:
        check("the dashboard starts in the untrusted folder", d.wait("Chains"))
        check("nothing asks about trust before a job is started", calls() == [], calls())

        new_job(d, "first job")
        ok = d.wait(QUESTION)
        frame = d.view()
        show("Claude Code asks", frame)
        check("starting a job opens Claude Code, which asks its question", ok)
        check("the screen says why it opened, and names the folder",
              "Claude Code does not trust this folder yet" in frame and str(repo) in frame)
        check("it was opened as `claude /exit`, in the folder", calls() == [["/exit"]], calls())
        d.send("n")
        d.send("<Enter>", idle="1500ms")
        ok = d.wait("Launch cancelled: folder not trusted")
        show("after no", d.view())
        check("no brings the dashboard back, saying the launch was cancelled", ok)
        check("no job was started", calls() == [["/exit"]] and not trusted(repo), calls())

        new_job(d, "second job")
        check("the next job asks again", d.wait(QUESTION))
        d.send("y")
        d.send("<Enter>", idle="1500ms")
        ok = d.wait("Launched: Second job")
        frame = d.view()
        show("after yes", frame)
        check("yes starts the job", ok)
        check("the folder is trusted in Claude Code's config", trusted(repo))
        bg = [c for c in calls() if c[:1] == ["--bg"]]
        check("claude --bg ran once, after the answer",
              len(bg) == 1 and "second job" in bg[0] and calls()[-1] == bg[0], calls())
        check("the dashboard's keys still work: the job is the selected row",
              any("Second job" in line for line in frame.splitlines()))

        new_job(d, "third job")
        ok = d.wait("Launched: Third job")
        show("third job", d.view())
        check("a third job starts with no question",
              ok and sum(1 for c in calls() if c == ["/exit"]) == 2, calls())
    finally:
        d.stop()


try:
    scenario()
    err = (root / "logs/dash.stderr").read_text().strip()
    check("the dashboard wrote nothing to stderr", not err, err[-800:])
except TimeoutError as exc:
    check("finished in time", False, str(exc))
finally:
    subprocess.run(["pkill", "-f", f"--jobs-dir {root}/jobs"], capture_output=True)

failed = [label for label, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} FAILED of {len(results)}: " + "; ".join(failed))
    print(f"(kept {root})")
    sys.exit(1)
shutil.rmtree(root, ignore_errors=True)
print(f"ALL PASS ({len(results)} checks)")
