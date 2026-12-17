#!/usr/bin/env python3
"""The branch name and the branch modal in the real dashboard (driven through
the headless terminal `ht`). Everything is isolated: a temp HOME, temp jobs
dir and prefs, and a temp git repo made here with `git init` (never this
workspace): `main` with two commits, a feature branch, a remote branch on a
bare `origin`, and two tags. The dashboard starts in that repo; after the
switch and after the merge the script checks the repo with `git`.

What it covers:
  - the title line shows `🌿 main`; the folder name is a focus stop and
    → moves the focus from it to the branch name
  - Enter on the branch name opens the modal on the Branches tab: the current
    branch is marked, the footer lists the keys, remote branches are hidden,
    the merged column says `base` on main and `not merged` on the feature
  - `p` pulls main: already up to date
  - `s` cycles the three sorts and saves the pref; `r` shows and hides the
    remote branches and saves the pref
  - Tab opens the Tags tab: the header names the latest tag in the history of
    HEAD and how far HEAD is from it, `◆` marks it, both tags are listed;
    Tab comes back to Branches
  - `/` filters by name; Esc clears the filter, then Esc closes
  - Enter on another branch switches the repo to it (checked with `git`) and
    the title line shows it
  - `m` picks `main` as the merge target and asks whether to pull it first;
    "Pull, then merge" fast-forwards main from origin (a commit pushed by
    another clone) and merges: the repo is on `main` with a merge commit, the
    feature file and the pulled file, and origin is unchanged (checked with
    `git`)
  - the workspace repo itself stayed on its branch; the dashboard wrote
    nothing to stderr

Run directly:  python3 tests/sb-agents/integration_branch_modal.py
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

root = Path(tempfile.mkdtemp(prefix="sb-bm-"))
for d in ("home/.claude/daemon", "jobs", "state", "logs", "turns", "repo"):
    (root / d).mkdir(parents=True)
(root / "state/env").write_text("")
prefs = root / "state/prefs.json"
repo = root / "repo"
origin = root / "origin.git"
results = []

GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.com",
               GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.com",
               GIT_TERMINAL_PROMPT="0")


def check(label, ok, detail=""):
    results.append((label, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"   [{detail}]" if detail and not ok else ""))


def git(*args, cwd=None):
    """Run git in the temp repo (or `cwd`); refuses a folder outside the temp root."""
    where = Path(cwd or repo).resolve()
    assert str(where).startswith(str(root.resolve())), f"git outside the temp root: {where}"
    r = subprocess.run(["git", *args], cwd=where, capture_output=True, text=True, env=GIT_ENV)
    return r.stdout.strip() if r.returncode == 0 else f"ERR {r.returncode}: {r.stderr.strip()}"


def commit(name, text, when):
    (repo / name).write_text(text)
    git("add", name)
    env_date = {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    GIT_ENV.update(env_date)
    git("commit", "-q", "-m", f"add {name}")
    for k in env_date:
        GIT_ENV.pop(k, None)


# main: first (v1.0), second (v1.1); feature/login: one more commit; main: one
# more commit after the branch point, so the merge is a true merge. Start on main.
git("init", "-q", "-b", "main")
commit("first.txt", "1\n", "2026-01-01T10:00:00")
GIT_ENV["GIT_COMMITTER_DATE"] = "2026-01-01T10:05:00"
git("tag", "-a", "v1.0", "-m", "release one")
GIT_ENV.pop("GIT_COMMITTER_DATE")
commit("second.txt", "2\n", "2026-01-02T10:00:00")
git("tag", "v1.1")
git("switch", "-q", "-c", "feature/login")
commit("login.txt", "login\n", "2026-01-03T10:00:00")
git("switch", "-q", "main")
commit("main-only.txt", "m\n", "2026-01-04T10:00:00")
git("switch", "-q", "-c", "release/2.0")
git("init", "-q", "--bare", "-b", "main", str(origin), cwd=root)
git("remote", "add", "origin", str(origin))
git("push", "-q", "origin", "release/2.0")
git("push", "-q", "-u", "origin", "main")
git("switch", "-q", "main")
git("branch", "-q", "-D", "release/2.0")   # the remote branch stays: origin/release/2.0
check("the temp repo is set up",
      git("branch", "--show-current") == "main"
      and git("tag", "--list").split() == ["v1.0", "v1.1"]
      and git("branch", "-r", "--list", "origin/release/2.0") != "",
      git("branch", "-a"))
workspace_branch = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--abbrev-ref", "HEAD"],
                                  capture_output=True, text=True).stdout.strip()

fenv = hf.FrameEnv(root, "http://127.0.0.1:9")
env = fenv.env()
env.update({"SB_AGENTS_DASH_PREFS": str(prefs), "SB_AGENTS_PANEL": "0",
            "SB_AGENTS_USAGE_POLL_SECS": "0", "SB_AGENTS_VIEWS": str(root / "state/views.json"),
            "SB_AGENTS_REFRESH_SECS": "2", "SB_AGENTS_TURNS_DIR": str(root / "turns")})
envargs = []
for k, v in env.items():
    envargs += ["--env", f"{k}={v}"]
cmd = (f"cd {repo} && env -u JIRA_EMAIL -u JIRA_API_TOKEN -u SLACK_USER_TOKEN -u CLAUDE_JOB_DIR "
       f"{sys.executable} {hf.DASH} --jobs-dir {root}/jobs --sidecar {root}/state/sidecar.json "
       f"--archive-dir {root}/state/archive --archive-log {root}/state/archive.log "
       f"2>{root}/logs/dash.stderr")
r = hf.sh("ht", "run", "--size", "150x40", *envargs, "bash", "-c", cmd)
sid = json.loads(r.stdout)["id"]


def send(*keys, idle="900ms"):
    hf.sh("ht", "send", "--wait-idle", idle, "--timeout", "15s", sid, *keys)


def view():
    return hf.sh("ht", "view", sid).stdout


def wait_view(text, secs=15):
    end = time.time() + secs
    while time.time() < end:
        frame = view()
        if text in frame:
            return frame
        time.sleep(0.4)
    return view()


def show(title, text):
    print(f"\n----- {title} -----")
    for line in text.splitlines():
        if line.strip():
            print(line.rstrip()[:150])


def line_of(frame, text):
    return next((line for line in frame.splitlines() if text in line), "")


def title_line(frame):
    return line_of(frame, "📂")


def saved_prefs():
    try:
        return json.loads(prefs.read_text())
    except (OSError, ValueError):
        return {}


try:
    frame = wait_view("🌿 main")
    show("start", frame)
    check("A the title line shows the folder and 🌿 main", "📂" in title_line(frame)
          and "🌿 main" in title_line(frame), title_line(frame))

    # The tabs row is three Ups from the first stop; →×3 reaches the folder name.
    send("<Up>", "<Up>", "<Up>", "<Up>")
    send("<Right>", "<Right>", "<Right>")
    send("<Enter>")
    frame = view()
    show("folder modal", frame)
    check("B Enter on the folder name opens its own modal, not the branch one",
          str(repo.name) in frame and " Git " not in frame and "[Branches]" not in frame)
    send("<Escape>")
    time.sleep(1.0)
    send("<Right>")
    send("<Enter>")
    frame = wait_view("[Branches]")
    show("branch modal", frame)
    check("C → from the folder name focuses the branch name; Enter opens the modal",
          " Git " in frame and "[Branches]" in frame and " Tags " in frame)
    check("C the title row shows the sort and remotes switches",
          "sort: last opened" in frame and "remotes: off" in frame)
    row_main = line_of(frame, "main")
    check("C the current branch is marked ●", "● main" in frame, row_main)
    check("C the other local branch is listed, the remote one is not",
          "feature/login" in frame and "origin/release/2.0" not in frame)
    check("C the footer lists the keys",
          "Enter=switch" in frame and "m=merge into…" in frame and "Esc=close" in frame
          and "p=pull main" in frame, line_of(frame, "Esc=close"))
    check("C the merged column: base on main, not merged on the feature",
          " base " in line_of(frame, "● main")
          and "not merged" in line_of(frame, "feature/login")
          and "merged into: main" in frame, line_of(frame, "feature/login"))
    send("p")
    frame = wait_view("main is already up to date")
    check("C p pulls main: already up to date", "main is already up to date" in frame,
          line_of(frame, "branches"))

    # Sort.
    send("s")
    frame = view()
    check("D s: date created", "sort: date created" in frame
          and saved_prefs().get("branch_sort") == "created", str(saved_prefs()))
    send("s")
    frame = view()
    check("D s again: alphabetical, feature/login before main",
          "sort: alphabetical" in frame and saved_prefs().get("branch_sort") == "name"
          and frame.index("feature/login") < frame.index("● main"), frame)
    send("s")
    check("D a third s is back to last opened",
          "sort: last opened" in view() and saved_prefs().get("branch_sort") == "opened",
          str(saved_prefs()))

    # Remote branches.
    send("r")
    frame = view()
    show("remotes on", frame)
    check("E r: the remote branch is listed, the switch says on, the pref is saved",
          "origin/release/2.0" in frame and "remotes: on" in frame
          and saved_prefs().get("branch_show_remotes") is True, str(saved_prefs()))
    send("r")
    frame = view()
    check("E r again: the remote branch is hidden",
          "origin/release/2.0" not in frame and "remotes: off" in frame
          and saved_prefs().get("branch_show_remotes") is False)

    # Tags tab.
    send("<Tab>")
    frame = wait_view("Latest tag in history")
    show("tags tab", frame)
    check("F Tab opens Tags; the header names the latest tag and the distance",
          "[Tags]" in frame and "Latest tag in history: v1.1 (1 commit before HEAD)" in frame,
          line_of(frame, "Latest tag"))
    check("F both tags are listed, ◆ is on v1.1",
          "v1.0" in frame and "◆ v1.1" in frame.replace("  ", " "), line_of(frame, "v1.1"))
    check("F the Tags footer has its keys", "Tab=branches" in frame and "s=sort" in frame)
    send("<Tab>")
    frame = view()
    check("F Tab again is back on Branches", "[Branches]" in frame and "feature/login" in frame)

    # Filter.
    send("/")
    send("feat")
    frame = view()
    check("G / filters by name: feature/login stays, main goes",
          "feature/login" in frame and "● main" not in frame and "1 of 2" in frame,
          line_of(frame, "of 2"))
    send("<Escape>")
    frame = view()
    check("G Esc clears the filter and keeps the modal open",
          "[Branches]" in frame and "● main" in frame)

    # Switch to feature/login with Enter.
    lines = view().splitlines()
    top = next(i for i, line in enumerate(lines) if "feature/login" in line)
    mine = next(i for i, line in enumerate(lines) if "● main" in line)
    steps = top - mine
    send(*(["<Down>"] * steps if steps > 0 else ["<Up>"] * -steps))
    send("<Enter>")
    ok = False
    end = time.time() + 15
    while time.time() < end:
        if git("branch", "--show-current") == "feature/login":
            ok = True
            break
        time.sleep(0.4)
    frame = wait_view("🌿 feature/login")
    show("after the switch", frame)
    check("H Enter on feature/login: git says the repo is on it", ok,
          git("branch", "--show-current"))
    check("H the modal closed and the title line shows the new branch",
          "[Branches]" not in frame and "🌿 feature/login" in title_line(frame),
          title_line(frame))
    check("H the switch changed the work tree: login.txt there, main-only.txt gone",
          (repo / "login.txt").exists() and not (repo / "main-only.txt").exists())

    # Another clone pushes a commit to origin's main, for "Pull, then merge".
    other = root / "other"
    git("clone", "-q", str(origin), str(other), cwd=root)
    (other / "upstream.txt").write_text("u\n")
    git("add", "upstream.txt", cwd=other)
    git("commit", "-q", "-m", "upstream work", cwd=other)
    git("push", "-q", "origin", "main", cwd=other)
    upstream_sha = git("rev-parse", "HEAD", cwd=other)

    # Merge feature/login into main.
    send("<Enter>")
    frame = wait_view("[Branches]")
    if "[Branches]" not in frame:   # the focus left the branch name: refocus it
        send("<Escape>")
        send("<Up>", "<Up>", "<Up>", "<Up>")
        send("<Right>", "<Right>", "<Right>", "<Right>")
        send("<Enter>")
        frame = wait_view("[Branches]")
    check("I the modal opens again, with the cursor on the current branch", "[Branches]" in frame)
    send("m")
    frame = wait_view("Merge feature/login into")
    show("merge picker", frame)
    check("I m opens the target picker titled with the current branch",
          "Merge feature/login into…" in frame and "main" in frame)
    check("I the picker's footer names its own keys, not the link hint",
          "Enter=merge into this one" in frame and "toggle link" not in frame,
          line_of(frame, "Esc=cancel"))
    send("<Enter>")
    frame = wait_view("Merge feature/login into main?")
    show("merge confirm", frame)
    check("I the default target is main; the question says what happens",
          "Merge feature/login into main?" in frame
          and "Then main is checked out. Nothing is pushed." in frame)
    check("I it asks whether to pull main first",
          "Pull main from origin/main first?" in frame and "Pull, then merge" in frame
          and "Merge without pulling" in frame)
    send("<Enter>")
    ok = False
    end = time.time() + 20
    while time.time() < end:
        if git("branch", "--show-current") == "main" and git("log", "--merges", "--oneline"):
            ok = True
            break
        time.sleep(0.4)
    frame = wait_view("Merged feature/login into main")
    show("after the merge", frame)
    check("J git says the repo is on main with a merge commit", ok,
          git("log", "--oneline", "--graph", "-8"))
    check("J main has the feature's file, its own and the pulled one, and a clean tree",
          (repo / "login.txt").exists() and (repo / "main-only.txt").exists()
          and (repo / "upstream.txt").exists()
          and git("merge-base", "--is-ancestor", upstream_sha, "main") == ""
          and git("status", "--porcelain", "--untracked-files=no") == "")
    check("J the message says so and the title line shows main",
          "Merged feature/login into main; now on main (Pulled main: 1 new commit)"
          in frame
          and "🌿 main" in title_line(frame), title_line(frame))
    check("J the feature branch is still there, merged, and nothing was pushed",
          "feature/login" in git("branch", "--merged", "main")
          and git("ls-remote", "--heads", "origin").count("refs/heads/") == 2
          and "refs/heads/release/2.0" in git("ls-remote", "--heads", "origin")
          and git("ls-remote", "origin", "refs/heads/main").split()[0] == upstream_sha)
    after = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--abbrev-ref", "HEAD"],
                           capture_output=True, text=True).stdout.strip()
    check("K the workspace repo stayed on its own branch", after == workspace_branch,
          f"{workspace_branch} -> {after}")
    err = (root / "logs/dash.stderr").read_text().strip()
    check("the dashboard wrote nothing to stderr", not err, err[-800:])
finally:
    hf.sh("ht", "stop", sid)
    time.sleep(0.5)
    hf.sh("ht", "kill", sid)
    hf.sh("ht", "remove", sid)
    subprocess.run(["pkill", "-f", f"--jobs-dir {root}/jobs"], capture_output=True)

failed = [label for label, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} FAILED of {len(results)}: " + "; ".join(failed))
    print(f"(kept {root})")
    sys.exit(1)
shutil.rmtree(root, ignore_errors=True)
print(f"ALL PASS ({len(results)} checks)")
