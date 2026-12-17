"""Headless-terminal (ht) driver that captures sb-agents-dash frames in an isolated root."""

import difflib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

REPO = Path(__file__).resolve().parent.parent.parent
HERE = Path(__file__).resolve().parent
SHIMS = HERE / "shims"
DASH = REPO / "scripts" / "sb-agents-dash.py"
SEED = HERE / "jira_seed.py"

SYNCED_RE = re.compile(r"synced \d+s ago")
RAM_RE = re.compile(r"RAM: .*? used")
RETRY_RE = re.compile(r"retry in \d+s")
ELAPSED_RE = re.compile(r"tickets… \d+s")
CACHED_RE = re.compile(r"cached (?:\d+[smhd]|now) ago")


def sh(*args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw)


class FrameEnv(NamedTuple):
    root: Path
    jira_url: str
    creds: bool = True

    def env(self) -> dict:
        r = self.root
        return {
            "HOME": str(r / "home"), "NO_COLOR": "1", "TERM": "xterm-256color",
            "SB_AGENTS_JIRA_NOTIFY": "0",
            "SB_AGENTS_JIRA_CACHE": str(r / "state/jira-cache.json"),
            "SB_AGENTS_JIRA_COLUMNS": str(r / "state/jira-columns.json"),
            "SB_AGENTS_JIRA_BASE_URL": self.jira_url,
            "SB_AGENTS_ENV_FILE": str(r / ("state/env" if self.creds else "state/env.empty")),
            "SB_AGENTS_PRS_CACHE": str(r / "state/prs.json"),
            "SB_AGENTS_PR_LINKS_CACHE": str(r / "state/pr-links.json"),
            "SB_AGENTS_LIVE_CACHE": str(r / "state/live-cache.json"),
            "SB_AGENTS_SLACK_REVIEWS_CACHE": str(r / "state/slack-reviews.json"),
            "SB_AGENTS_PROMPT_HISTORY": str(r / "state/prompt-history.json"),
            "SB_AGENTS_DEVIN_DATA_DIR": str(r / "state/devin"),
            "SB_AGENTS_REPO_ABBREVS": str(r / "state/abbrevs.json"),
            "SB_AGENTS_JOBS_DIR": str(r / "jobs"),
            "SB_AGENTS_SIDECAR": str(r / "state/sidecar.json"),
            "SB_AGENTS_ARCHIVE_DIR": str(r / "state/archive"),
            "SB_AGENTS_ARCHIVE_LOG": str(r / "state/archive.log"),
            "PATH": str(SHIMS) + ":" + os.environ["PATH"],
        }


class Seed:
    def __init__(self, root: Path, state: str = "ok", cl: int = 2, cache: str = "auto",
                 creds: str = "yes"):
        self.root = root
        self.creds = creds == "yes"
        (root / "run").mkdir(parents=True, exist_ok=True)
        (root / "logs").mkdir(exist_ok=True)
        self.port_file = root / "run" / "port"
        if self.port_file.exists():
            self.port_file.unlink()
        self.log = open(root / "logs" / ("seed-%s-cl%s.log" % (state, cl)), "w")
        self.p = subprocess.Popen(
            [sys.executable, str(SEED), "--root", str(root), "--state", state, "--cl", str(cl),
             "--cache", cache, "--creds", creds],
            stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(200):
            if self.port_file.exists() and self.port_file.read_text().startswith("http"):
                break
            time.sleep(0.1)
        else:
            self.stop()
            raise RuntimeError("seed did not start; see %s" % self.log.name)
        self.url = self.port_file.read_text().strip()

    @property
    def frame_env(self) -> FrameEnv:
        return FrameEnv(self.root, self.url, self.creds)

    def stop(self):
        self.p.terminate()
        self.p.wait()
        self.log.close()


class Dash:
    def __init__(self, fenv: FrameEnv, name: str, size: str):
        root = fenv.root
        self.name, self.size = name, size
        envargs = []
        for k, v in fenv.env().items():
            envargs += ["--env", "%s=%s" % (k, v)]
        cmd = ("env -u JIRA_EMAIL -u JIRA_API_TOKEN -u SLACK_USER_TOKEN %s "
               "%s --tab jira --jobs-dir %s/jobs --sidecar %s/state/sidecar.json "
               "--archive-dir %s/state/archive --archive-log %s/state/archive.log "
               "2>%s/logs/%s.stderr") % (shlex.quote(sys.executable), DASH, root, root, root, root, root, name)
        r = sh("ht", "run", "--size", size, *envargs, "bash", "-c", cmd)
        if r.returncode:
            raise RuntimeError(r.stderr)
        self.sid = json.loads(r.stdout)["id"]

    def send(self, *keys, idle="700ms"):
        return sh("ht", "send", "--wait-idle", idle, "--timeout", "15s", self.sid, *keys)

    def view(self) -> str:
        return sh("ht", "view", self.sid).stdout

    def wait_synced(self, secs=25, marker="") -> bool:
        end = time.time() + secs
        while time.time() < end:
            t = self.view()
            if marker:
                if marker in t:
                    return True
            elif SYNCED_RE.search(t) and "syncing" not in t:
                return True
            time.sleep(0.5)
        return False

    def close(self):
        sh("ht", "stop", self.sid)
        time.sleep(0.5)
        sh("ht", "kill", self.sid)
        sh("ht", "remove", self.sid)


CLOCK_RE = re.compile(r"\s+\d{2}:\d{2}(?::\d{2})?\s*$")
# At 80 columns the header is clipped mid-"auto:120s"; where it is clipped depends
# on the digit count of the (masked) sync age, so every clipped form maps to one.
# Row 0 folds as it narrows: "☕ Stay Awake" may lose its words (or be
# dropped) and "⚙ Settings" may lose "Settings".
AWAKE_RE = re.compile(
    r"\s+(?:(?:▸ )?☕(?: Stay Awake)?(?: \d+h\d{2}m)?(?: ◂)?\s+)?"
    r"(?:▸ )?⚙(?: Settings)?(?: ◂)?\s*$")
AUTO_CLIPPED_RE = re.compile(r"auto:(?:1(?:20?)?)?$")


def normalize_frame(text: str) -> str:
    lines = [l for l in text.splitlines() if not l.startswith("cursor:")]
    out = []
    for i, line in enumerate(lines):
        if i == 0:
            # The tab strip shows a live clock at the right edge, and the
            # keep-awake button just left of it.
            line = AWAKE_RE.sub("", CLOCK_RE.sub("", line))
        line = SYNCED_RE.sub("synced Ns ago", line)
        line = RAM_RE.sub("RAM: … used", line)
        line = RETRY_RE.sub("retry in Ns", line)
        line = ELAPSED_RE.sub("tickets… Ns", line)
        line = CACHED_RE.sub("cached N ago", line).rstrip()
        out.append(AUTO_CLIPPED_RE.sub("auto:12~", line))
    return "\n".join(out) + "\n"


def frame_diff(expected: str, actual: str, name: str) -> str:
    return "".join(difflib.unified_diff(
        expected.splitlines(keepends=True), actual.splitlines(keepends=True),
        fromfile="golden/" + name, tofile="actual/" + name))
