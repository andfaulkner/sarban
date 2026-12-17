#!/usr/bin/env python3
"""Sarban setup from the real dashboard, driven through the headless terminal
`ht` (plan docs/todos/todo-sarban-project-setup.md, Part 6). Everything is
isolated: temp HOME, jobs dir, prefs, settings file and stub commands first
on PATH (claude only answers its trust prompt, gh fails, pinchtab is
"installed", npm installs nothing).

Scenario 1, a temp git repo and a stub setup program ($SB_AGENTS_SETUP_BIN):
  - the empty Jobs tab shows the setup block and its Setup button, and the
    Models row has Setup left of ⛓ Chains
  - Enter opens the type picker on Single repo; Esc there changes nothing
  - Enter, Enter runs the stub on the terminal, which writes the record; the
    dashboard waits for Enter, then comes back with keys working, says
    `Setup finished: single`, the button is gone, and the block is gone
  - the rerun box (via the ≡ menu) shows the rerun text and opens on Cancel;
    Esc leaves the record as it was

Scenario 2, an empty folder with two repos under repos/ and the real
scripts/setup/setup-project.sh:
  - the picker's Polyrepo workspace runs the real setup with no codebase box
  - its prompts are answered on the terminal, and the repo selector (raw
    keys from /dev/tty) is driven for real: Space drops alpha, Enter keeps beta
  - setup opens Claude Code's trust prompt for the folder (a stand-in claude
    that asks on the terminal); "y" makes the folder trusted
  - the dashboard comes back showing `Setup finished: polyrepo`; the record says polyrepo
    and .claude/selected-repos.txt lists beta only

Run directly:  python3 tests/sb-agents/integration_setup.py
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
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import ht_frames as hf  # noqa: E402

if shutil.which("ht") is None:
    print("SKIP: ht not installed: brew install montanaflynn/tap/ht")
    sys.exit(0)

HELPER = REPO / "scripts" / "sb-agents-helper.py"
HARD_LIMIT_SECS = 200
STARTED = time.time()

root = Path(tempfile.mkdtemp(prefix="sb-setup-")).resolve()
for d in ("home/.claude", "jobs", "state", "logs", "bin", "turns"):
    (root / d).mkdir(parents=True)
base_env = root / "state/env"
# Identity keys set, so setup asks no identity question.
base_env.write_text("full_name=Test User\nemail=test@example.com\n"
                    "username=testuser\ngithub_username=testuser\n")
(root / "home/.gitconfig").write_text(
    "[user]\n\tname = Git Name\n\temail = git@example.com\n[init]\n\tdefaultBranch = main\n")
results = []


def stub(name, body):
    path = root / "bin" / name
    path.write_text(f"#!/usr/bin/env bash\necho \"{name} $*\" >> {root}/calls.log\n{body}\n")
    path.chmod(0o755)


# claude: `claude /exit` is how setup and the dashboard open Claude Code's
# trust prompt. This one asks on the terminal and saves a "y" in the temp
# ~/.claude.json as Claude Code does; every other call fails.
stub("claude", f"""
[ "$1" = /exit ] || exit 1
printf 'FAKE CLAUDE CODE: trust %s? [y/N] ' "$(pwd -P)"
read -r answer </dev/tty
[ "$answer" = y ] || exit 1
{sys.executable} -c 'import json, sys
json.dump({{"projects": {{sys.argv[2]: {{"hasTrustDialogAccepted": True}}}}}}, open(sys.argv[1], "w"))' \
  "$HOME/.claude.json" "$(pwd -P)"
""")
stub("gh", "exit 1")
stub("npm", "exit 1")
stub("pinchtab", 'echo "pinchtab 1.0.0"')
# The stub setup program for scenario 1: records its argv and writes the
# record through the helper, as the real setup does at its end.
stub("setup-stub.sh", f"""
echo "stub setup: $*"
rootdir="" ; stype=""
while [ $# -gt 0 ]; do
  case "$1" in --root) rootdir=$2; shift ;; --type) stype=$2; shift ;; esac
  shift
done
{sys.executable} {HELPER} setup record --root "$rootdir" --type "$stype" >/dev/null
echo "stub setup done"
""")


def check(label, ok, detail=""):
    results.append((label, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail and not ok else ""))


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          env=run_env(), check=True).stdout


def run_env():
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("SB_", "CLAUDE_JOB", "GIT_", "JIRA_", "SLACK_"))}
    env.update({"HOME": str(root / "home"), "GIT_CONFIG_GLOBAL": str(root / "home/.gitconfig"),
                "GIT_CONFIG_NOSYSTEM": "1"})
    return env


def bare_repo(name):
    """A bare repo with one commit on main; returns its file:// URL."""
    src = root / "src" / name
    src.mkdir(parents=True)
    git("init", "-q", "-b", "main", cwd=src)
    (src / "README.md").write_text(f"# {name}\n\nThe {name} service.\n")
    git("add", "README.md", cwd=src)
    git("commit", "-q", "-m", "init", cwd=src)
    bare = root / "bare" / f"{name}.git"
    bare.parent.mkdir(exist_ok=True)
    git("clone", "-q", "--bare", str(src), str(bare))
    return f"file://{bare}"


class Dash:
    def __init__(self, cwd, extra=None, size="120x40"):
        fenv = hf.FrameEnv(root, "http://127.0.0.1:9")
        env = fenv.env()
        env.update({
            "SB_AGENTS_DASH_PREFS": str(root / "state/prefs.json"),
            "SB_AGENTS_PANEL": "0", "SB_AGENTS_USAGE_POLL_SECS": "0",
            "SB_AGENTS_VIEWS": str(root / "state/views.json"),
            "SB_AGENTS_TURNS_DIR": str(root / "turns"),
            "SB_AGENTS_ENV_FILE": str(base_env), "SB_SETUP_BASE_ENV": str(base_env),
            "SB_AGENTS_CLAUDE_SETTINGS": str(root / "home/.claude/settings.json"),
            "SBAGENTS_CONFIG_DIR": str(root / "home/.config/sarban"),
            "XDG_CONFIG_HOME": str(root / "home/.config"),
            "GIT_CONFIG_GLOBAL": str(root / "home/.gitconfig"), "GIT_CONFIG_NOSYSTEM": "1",
            "PATH": f"{root}/bin:" + env["PATH"],
        })
        env.update(extra or {})
        envargs = []
        for k, v in env.items():
            envargs += ["--env", f"{k}={v}"]
        cmd = (f"cd {cwd} && env -u JIRA_EMAIL -u JIRA_API_TOKEN -u SLACK_USER_TOKEN "
               f"-u CLAUDE_JOB_DIR -u TMUX -u TMUX_PANE "
               f"{sys.executable} {hf.DASH} --jobs-dir {root}/jobs "
               f"--sidecar {root}/state/sidecar.json --archive-dir {root}/state/archive "
               f"--archive-log {root}/state/archive.log 2>{root}/logs/dash.stderr")
        r = hf.sh("ht", "run", "--size", size, *envargs, "bash", "-c", cmd)
        if r.returncode:
            raise RuntimeError(r.stderr)
        self.sid = json.loads(r.stdout)["id"]

    def send(self, *keys, idle="700ms", raw=False):
        if time.time() - STARTED > HARD_LIMIT_SECS:
            raise TimeoutError(f"over {HARD_LIMIT_SECS}s")
        flags = ["--raw"] if raw else []
        hf.sh("ht", "send", *flags, "--wait-idle", idle, "--timeout", "15s", self.sid, *keys)

    def view(self):
        return hf.sh("ht", "view", self.sid).stdout

    def wait(self, text, secs=20):
        end = time.time() + secs
        while time.time() < end:
            if text in self.view():
                return True
            time.sleep(0.3)
        return False

    def click(self, x, y):
        """A left click at 0-based cell (x, y), as an SGR mouse report."""
        self.send(f"\x1b[<0;{x + 1};{y + 1}M\x1b[<0;{x + 1};{y + 1}m", raw=True)

    def right_click(self, x, y):
        """A right click at 0-based cell (x, y), as an SGR mouse report."""
        self.send(f"\x1b[<2;{x + 1};{y + 1}M\x1b[<2;{x + 1};{y + 1}m", raw=True)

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


def line_with(frame, text):
    return next((line for line in frame.splitlines() if text in line), "")


def record_of(folder):
    path = folder / ".sarban/setup.json"
    return json.loads(path.read_text()) if path.exists() else None


# ── Scenario 1: stub setup in a git repo ──────────────────────────────────

def scenario_stub():
    repo = root / "work" / "my-app"
    repo.mkdir(parents=True)
    git("init", "-q", "-b", "main", cwd=repo)
    d = Dash(repo, {"SB_AGENTS_SETUP_BIN": str(root / "bin/setup-stub.sh")})
    try:
        ok = d.wait("Sarban is not set up in this folder.")
        frame = d.view()
        show("1 start", frame)
        check("1 the empty job area shows the setup block", ok)
        check("1 the block has the Setup button and its hint",
              "▸ Setup ◂  Enter or click" in frame)
        models = line_with(frame, "⛓ Chains")
        check("1 the Models row has Setup left of ⛓ Chains",
              "Setup" in models and models.index("Setup") < models.index("⛓ Chains"), models)

        d.send("<Enter>")
        frame = d.view()
        show("1 picker", frame)
        check("1 Enter opens the type picker",
              "Set up Sarban in my-app" in frame and "Single repo" in frame
              and "Polyrepo workspace" in frame)
        d.send("<Escape>")
        frame = d.view()
        check("1 Esc in the picker runs nothing and says so",
              "Setup not run" in frame and not (repo / ".sarban").exists())

        d.send("<Enter>")
        d.send("<Enter>")
        ok = d.wait("Press Enter to return to the dashboard")
        frame = d.view()
        show("1 run", frame)
        check("1 the stub runs on the terminal and the dashboard waits", ok
              and "stub setup done" in frame)
        check("1 the stub got the type and the root",
              f"--type single --root {repo}" in frame, line_with(frame, "stub setup:"))
        rec = record_of(repo)
        check("1 the stub wrote the record", rec and rec.get("type") == "single")

        d.send("<Enter>", idle="1200ms")
        ok = d.wait("Setup finished: single")
        frame = d.view()
        show("1 back", frame)
        check("1 the dashboard comes back and says setup finished", ok)
        check("1 the Setup button is gone from the Models row",
              "Rerun setup" not in line_with(frame, "⛓ Chains"))
        check("1 the setup block is gone", "Sarban is not set up" not in frame)

        # Open the rerun box via the ≡ menu: right-click on empty space
        # in the job area opens _global_menu which includes Rerun setup.
        time.sleep(0.5)
        d.right_click(10, 10)
        ok = d.wait("Rerun setup", secs=10)
        frame = d.view()
        show("1 after right-click", frame)
        d.send("<Enter>")
        frame = d.view()
        show("1 rerun box", frame)
        check("1 the ≡ menu has Rerun setup and it opens the rerun box",
              "Rerun the single-repo setup?" in frame, line_with(frame, "Rerun"))
        check("1 the rerun box describes the rerun",
              "Folder: " in frame and "work/my-app" in frame
              and "as a single repo. Run 1 time." in frame
              and "It does not touch your code" in frame)
        check("1 the cursor starts on Cancel", "1  Cancel" in frame)
        d.send("<Escape>")
        frame = d.view()
        rec2 = record_of(repo)
        check("1 Esc in the rerun box changes nothing",
              "Setup not run" in frame and rec2 == rec)
    finally:
        d.stop()


# ── Scenario 2: the real setup, polyrepo, with the repo selector ─────────

# What to type at each prompt of the real setup, by the prompt's text. A
# prompt not listed gets Enter (its default).
ANSWERS = (
    ("FAKE CLAUDE CODE: trust", "y"),
    ("with Claude", "n"),
    ("Install the turn hook", "n"),
    ("Claude Code plugins", "n"),
    ("Install PinchTab", "n"),
)


def prompt_line(frame):
    """The last line on screen: where a waiting prompt ends."""
    lines = prompt_lines(frame)
    return lines[-1] if lines else ""


def prompt_lines(frame):
    return [line for line in frame.splitlines()
            if line.strip() and not line.startswith("cursor:")]


def prompt_text(frame):
    """The last two lines joined, so a prompt that wrapped is matched whole."""
    return "".join(prompt_lines(frame)[-2:])


def scenario_real():
    ws = root / "work" / "ws"
    for name in ("alpha", "beta"):
        url = bare_repo(name)
        git("clone", "-q", url, str(ws / "repos" / name))
    d = Dash(ws, size="120x40")
    try:
        check("2 the empty folder shows the setup block",
              d.wait("Sarban is not set up in this folder."))
        d.send("<Enter>")
        d.send("<Down>")
        d.send("<Enter>", idle="1500ms")
        seen, selector, done = [], False, False
        end = time.time() + 120
        while time.time() < end:
            frame = d.view()
            if "Press Enter to return to the dashboard" in frame:
                done = True
                break
            if "Select repositories to include" in frame and not selector:
                selector = True
                show("2 selector", frame)
                check("2 the selector lists both repos", "alpha" in frame and "beta" in frame)
                sel = line_with(frame, "alpha")
                check("2 both start selected", "[x]" in sel or "[✓]" in sel or "[*]" in sel, sel)
                d.send(" ")
                d.send("<Enter>", idle="1500ms")
                continue
            last = prompt_line(frame)
            if last.rstrip().endswith((":", "?", "]", ")")) or "[Y/n]" in last or "[y/N]" in last:
                if last in seen[-1:]:
                    time.sleep(0.5)
                    if prompt_line(d.view()) != last:
                        continue
                seen.append(last)
                text = prompt_text(frame)
                answer = next((a for k, a in ANSWERS if k in text), "")
                print(f"  prompt: {text.strip()[-100:]!r} -> {answer or '<Enter>'}")
                if answer:
                    d.send(answer)
                d.send("<Enter>", idle="1500ms")
                continue
            time.sleep(0.5)
        frame = d.view()
        show("2 end of setup", frame)
        check("2 the real setup ran to the end", done)
        check("2 the repo selector was shown and driven", selector)
        d.send("<Enter>", idle="1500ms")
        check("2 the dashboard comes back after setup",
              d.wait("Setup finished: polyrepo"))
        frame = d.view()
        show("2 back", frame)
        check("2 it says the setup finished", "Setup finished: polyrepo" in frame,
              line_with(frame, "Setup"))
        rec = record_of(ws)
        check("2 the record says polyrepo", rec and rec.get("type") == "polyrepo", rec)
        sel = (ws / ".claude/selected-repos.txt")
        check("2 only beta is selected",
              sel.exists() and sel.read_text().split() == ["beta"],
              sel.read_text() if sel.exists() else "missing")
        calls = (root / "calls.log").read_text() if (root / "calls.log").exists() else ""
        check("2 claude -p was never called", "claude -p" not in calls, calls)
        check("2 setup opened Claude Code's trust prompt once",
              calls.count("claude /exit") == 1, calls)
        try:
            projects = json.loads((root / "home/.claude.json").read_text())["projects"]
        except (OSError, KeyError, ValueError):
            projects = {}
        check("2 the answer made the folder trusted",
              projects.get(str(ws), {}).get("hasTrustDialogAccepted") is True, projects)
    finally:
        d.stop()


try:
    scenario_stub()
    if shutil.which("gum"):
        print("SKIP scenario 2: gum is installed, so setup would use it, not the bash selector")
    else:
        scenario_real()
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
