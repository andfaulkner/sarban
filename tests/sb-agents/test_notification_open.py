#!/usr/bin/env python3
"""
Behavioural tests for scripts/hooks/notification-open-job.sh using a fake
osascript (fake-osascript.py). Verifies the tab-vs-window control flow and
the exact command handed to iTerm2, without touching a real terminal.

Run: python3 tests/sb-agents/test_notification_open.py   (prints ALL PASS)
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
OPENER = os.path.join(HERE, "..", "..", "scripts", "hooks",
                      "notification-open-job.sh")
FAKE = os.path.join(HERE, "fake-osascript.py")

failures = []


def run(job="job1234", project="/tmp/proj", iterm_session=None,
        own_window="", target="", opentab_rc=0, create_rc=0,
        extra_env=None, pr_url=None, open_log=None):
    """Run the opener with a fake osascript; return (rc, stdout, calls)."""
    logf = tempfile.NamedTemporaryFile(
        mode="w", suffix=".log", delete=False)
    logf.close()
    fake_bin = tempfile.mkdtemp()
    wrapper = os.path.join(fake_bin, "osascript")
    with open(wrapper, "w") as f:
        f.write("#!/bin/sh\nexec %s %s \"$@\"\n"
                % (sys.executable, FAKE))
    os.chmod(wrapper, 0o755)

    env = dict(os.environ)
    env.pop("ITERM_SESSION_ID", None)
    if iterm_session is not None:
        env["ITERM_SESSION_ID"] = iterm_session
    env["CB_OSASCRIPT"] = wrapper
    env["CB_FAKE_LOG"] = logf.name
    env["CB_FAKE_OWN_WINDOW"] = own_window
    env["CB_FAKE_TARGET"] = target
    env["CB_FAKE_OPENTAB_RC"] = str(opentab_rc)
    env["CB_FAKE_CREATE_RC"] = str(create_rc)
    env.setdefault("CB_CLOSE_DELAY", "0")
    if extra_env:
        env.update(extra_env)

    if open_log:
        open_bin = os.path.join(fake_bin, "open")
        with open(open_bin, "w") as f:
            f.write("#!/bin/sh\necho \"$@\" >> %s\n" % open_log)
        os.chmod(open_bin, 0o755)
        env["PATH"] = fake_bin + os.pathsep + env["PATH"]

    argv = ["bash", OPENER, job, project] + ([pr_url] if pr_url else [])
    proc = subprocess.run(
        argv, capture_output=True, text=True, env=env, timeout=30,
    )

    def read_calls():
        with open(logf.name) as f:
            return [ln.rstrip("\n").split("\t") for ln in f if ln.strip()]

    calls = read_calls()
    # The close-window osascript runs detached after CB_CLOSE_DELAY; when we
    # expect it, poll briefly so the log settles before we assert.
    if own_window and target and iterm_session is not None and opentab_rc == 0:
        import time
        for _ in range(40):  # up to ~2s
            if any(c[0] == "close-window" for c in calls):
                break
            time.sleep(0.05)
            calls = read_calls()
    os.unlink(logf.name)
    return proc.returncode, proc.stdout.strip(), calls, proc.stderr


def markers(calls):
    return [c[0] for c in calls]


def check(name, cond, detail=""):
    if cond:
        print("PASS", name)
    else:
        print("FAIL", name, detail)
        failures.append(name)


# ── Scenario A: native click — own window + another target window ──────────
rc, out, calls, err = run(
    job="abc12345", project="/tmp/proj",
    iterm_session="w0t0p0:SESSION-UUID-1", own_window="100", target="200",
)
ms = markers(calls)
check("A: exit 0", rc == 0, f"rc={rc} err={err}")
check("A: stdout is target window", out == "200", f"out={out!r}")
check("A: finds own window", "find-own-window" in ms, ms)
check("A: picks target window", "pick-target-window" in ms, ms)
check("A: opens the tab", "open-tab" in ms, ms)
check("A: closes own window", "close-window" in ms, ms)
opentab = next(c for c in calls if c[0] == "open-tab")
# open-tab args: <targetId> <cmd>
check("A: opens tab in target window", opentab[1] == "200", opentab)
check("A: opens the job through sb agents --open",
      "agents --open 'abc12345'" in opentab[2]
      and "cd '/tmp/proj'" in opentab[2]
      and "/cb' agents" in opentab[2]
      and "attach" not in opentab[2],
      opentab)
# find-own-window is asked for OUR session uuid (after the "w..:" prefix)
own = next(c for c in calls if c[0] == "find-own-window")
check("A: looks up own session uuid", own[1] == "SESSION-UUID-1", own)
# close-window targets our own window id
clos = next(c for c in calls if c[0] == "close-window")
check("A: closes the right window id", clos[1] == "100", clos)

# ── Scenario B: native click — we are the only window ──────────────────────
rc, out, calls, err = run(
    iterm_session="x:SESSION-UUID-2", own_window="100", target="",
)
ms = markers(calls)
check("B: exit 3 (run in place)", rc == 3, f"rc={rc}")
check("B: no tab opened", "open-tab" not in ms, ms)
check("B: no window closed", "close-window" not in ms, ms)

# ── Scenario C: terminal-notifier click — no ITERM_SESSION_ID, target exists ─
rc, out, calls, err = run(
    iterm_session=None, target="300",
)
ms = markers(calls)
check("C: exit 0", rc == 0, f"rc={rc} err={err}")
check("C: stdout is target", out == "300", out)
check("C: never looks up own window", "find-own-window" not in ms, ms)
check("C: opens the tab", "open-tab" in ms, ms)
check("C: closes nothing (not our window)", "close-window" not in ms, ms)

# ── Scenario D: terminal-notifier click — no windows at all ─────────────────
rc, out, calls, err = run(
    iterm_session=None, target="",
)
ms = markers(calls)
check("D: exit 0", rc == 0, f"rc={rc} err={err}")
check("D: reports new-window", out == "new-window", out)
check("D: creates a window", "create-window" in ms, ms)
create = next(c for c in calls if c[0] == "create-window")
check("D: new window runs sb agents --open",
      "agents --open 'job1234'" in create[1], create)

# ── Scenario E: open-tab fails ─────────────────────────────────────────────
rc, out, calls, err = run(
    iterm_session="x:UUID", own_window="100", target="200", opentab_rc=1,
)
check("E: exit 1 on AppleScript failure", rc == 1, f"rc={rc}")

# ── Scenario F: CB_OPEN_JOB_CMD override is used verbatim ───────────────────
rc, out, calls, err = run(
    iterm_session=None, target="400",
    extra_env={"CB_OPEN_JOB_CMD": "echo custom-command-here"},
)
opentab = next(c for c in calls if c[0] == "open-tab")
check("F: custom command passed through",
      opentab[1] == "400" and opentab[2] == "echo custom-command-here",
      opentab)

# ── Scenario F2: CB_BIN override picks the cb executable ───────────────────
rc, out, calls, err = run(
    iterm_session=None, target="400",
    extra_env={"CB_BIN": "/opt/elsewhere/cb"},
)
opentab = next(c for c in calls if c[0] == "open-tab")
check("F2: CB_BIN used for the command",
      "'/opt/elsewhere/cb' agents --open 'job1234'" in opentab[2], opentab)

# ── Scenario G: missing job id is a usage error ────────────────────────────
proc = subprocess.run(["bash", OPENER], capture_output=True, text=True)
check("G: no job id → exit 1", proc.returncode == 1, proc.returncode)


# ── Scenario H: PR url argument is opened in the browser ───────────────────
def opened_urls(pr_url):
    log = tempfile.NamedTemporaryFile(mode="w", suffix=".open", delete=False)
    log.close()
    run(iterm_session=None, target="400", pr_url=pr_url, open_log=log.name)
    with open(log.name) as f:
        urls = f.read().split()
    os.unlink(log.name)
    return urls


check("H: github pr url opened",
      opened_urls("https://github.com/cloudbeds/mfd-core/pull/2674")
      == ["https://github.com/cloudbeds/mfd-core/pull/2674"])
check("H2: non-github url ignored", opened_urls("https://evil.example/x") == [])
check("H3: no url → nothing opened", opened_urls(None) == [])

# ── Scenario I: redirect hook names the PR and passes the url to the opener ─
REDIRECT = os.path.join(HERE, "..", "..", "scripts", "hooks",
                        "notification-redirect.sh")
HELPER = os.path.join(HERE, "..", "..", "scripts", "sb-agents-helper.py")


def redirect_argv(links):
    tmp = tempfile.mkdtemp()
    job_dir = os.path.join(tmp, "jobs", "job1234")
    os.makedirs(job_dir)
    with open(os.path.join(job_dir, "state.json"), "w") as f:
        json.dump({"name": "My job"}, f)
    cache = os.path.join(tmp, "links.json")
    with open(cache, "w") as f:
        json.dump({"version": 2, "scan": {}, "links": links,
                   "abbrevs": {}}, f)
    bin_dir = os.path.join(tmp, "bin")
    os.makedirs(bin_dir)
    argv_log = os.path.join(tmp, "argv.log")
    with open(os.path.join(bin_dir, "terminal-notifier"), "w") as f:
        f.write("#!/bin/bash\nfor a in \"$@\"; do echo \"$a\"; done > %s\n"
                % argv_log)
    os.chmod(os.path.join(bin_dir, "terminal-notifier"), 0o755)
    env = dict(os.environ)
    env.update({
        "CLAUDE_JOB_DIR": job_dir, "CLAUDE_PROJECT_DIR": "/tmp/proj",
        "CB_AGENTS_PR_LINKS_CACHE": cache, "CB_AGENTS_HELPER": HELPER,
        "PATH": bin_dir + os.pathsep + env["PATH"],
    })
    subprocess.run(["bash", REDIRECT], input=json.dumps({"message": "hi"}),
                   capture_output=True, text=True, env=env, timeout=30)
    import time
    for _ in range(60):
        if os.path.exists(argv_log) and os.path.getsize(argv_log):
            break
        time.sleep(0.05)
    with open(argv_log) as f:
        return f.read().splitlines()


pr = "https://github.com/cloudbeds/mfd-core/pull/2674"
argv = redirect_argv({"job1234": [{"url": pr, "source": "name"},
                                  {"url": pr + "9", "source": "jira"}]})
check("I: subtitle names the PR and job",
      argv[argv.index("-subtitle") + 1] == "mfd-core#2674 · My job", argv)
check("I: opener gets the url as 3rd arg",
      argv[argv.index("-execute") + 1].endswith("'job1234' '/tmp/proj' '%s'" % pr),
      argv)
argv = redirect_argv({})
check("I2: no link → subtitle is the job name only",
      argv[argv.index("-subtitle") + 1] == "My job", argv)
check("I2: no link → opener argv unchanged",
      argv[argv.index("-execute") + 1].endswith("'job1234' '/tmp/proj'"), argv)

print()
if failures:
    print("FAILURES:", len(failures))
    sys.exit(1)
print("ALL PASS")
