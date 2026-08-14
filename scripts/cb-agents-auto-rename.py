#!/usr/bin/env python3
"""
cb-agents-auto-rename — background hook: rename a job from its user prompts.

Fired by the cb agents dash wrapper when the user exits a job back to the
dashboard (see scripts/cb-agents). Composes a name from the session's
user prompts only — via a cheap `claude -p` haiku call — and applies it
through cb-agents-helper rename (which auto-syncs the [CAT] sidecar
category and logs a RENAME audit line).

Guards:
- no prompts in the transcript → no-op;
- prompt count unchanged since the last auto-rename → no-op (bouncing in
  and out of a job never re-fires the model call);
- implausible model output (multi-line garbage, wrong shape) → no-op.

This runs detached in the background and must never disturb the dash:
every failure is a silent exit 0 (set CB_AUTO_RENAME_DEBUG=1 to see why).

Env overrides: CB_AUTO_RENAME_CLAUDE_BIN (claude binary; tests use a stub),
CB_AUTO_RENAME_MODEL, plus the CB_AGENTS_* dir/sidecar overrides shared
with cb-agents-helper.py.
"""

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

_spec = importlib.util.spec_from_file_location(
    "cb_agents_helper", SCRIPT_DIR / "cb-agents-helper.py"
)
_helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_helper)

CLAUDE_BIN = os.environ.get("CB_AUTO_RENAME_CLAUDE_BIN", "claude")
MODEL = os.environ.get("CB_AUTO_RENAME_MODEL", "claude-haiku-4-5-20251001")
MAX_PROMPT_CHARS = 600
CLAUDE_TIMEOUT = 90

# "[TAG] Name" or bare "Name": one line, 3–60 chars after the optional tag.
NAME_RE = re.compile(r"^(?:\[[A-Z0-9-]{1,12}\] )?\S[^\n]{1,58}\S$")

NAMING_PROMPT = """\
You name background coding-agent jobs. Given the user prompts of a session \
(in order), output ONLY the name — one line, nothing else.

Rules: name where the thread ended up (later corrections outweigh the \
opening ask); at most 60 characters; sentence case; no trailing period; no \
filler like "task", "session", "work on"; include a Jira key verbatim when \
one is mentioned.

Optional prefix "[TAG] " only when the dominant subject clearly fits one \
bucket: AIW (the ai-workspace itself — cb scripts, agents dashboard/tooling, \
workspace skills and hooks; prefer AIW over CLAUDE whenever the work lives \
in this workspace, even if it configures Claude Code), CLAUDE (Claude Code \
itself — global config, CLI behaviour, plugins outside this workspace), PSW \
(payment-sdk-workspaces), BENG (booking engine), WCAG, PR, REVIEW, \
INSIGHTS, SLACK, JIRA, or a Jira project code from the prompts (e.g. PAYM). \
Mixed or unclear subject: no tag.

Prompts:
{prompts}

Name:"""


LOG_FILE = Path(
    os.environ.get("CB_AUTO_RENAME_LOG", "")
    or str(Path.home() / ".claude" / "aiw-agents-auto-rename.log")
)


def _debug(msg):
    """Record every attempt/outcome to the log file (the hook runs detached
    with stdio on /dev/null, so this file is the only diagnosable trail).
    Also echoes to stderr when CB_AUTO_RENAME_DEBUG is set."""
    try:
        from datetime import datetime, timezone
        with open(LOG_FILE, "a") as f:
            f.write(f"{datetime.now(timezone.utc).isoformat()} "
                    f"[{os.getpid()}] {msg}\n")
    except OSError:
        pass
    if os.environ.get("CB_AUTO_RENAME_DEBUG"):
        print(f"cb-agents-auto-rename: {msg}", file=sys.stderr)


def _paths():
    jobs_dir = Path(
        os.environ.get("CB_AGENTS_JOBS_DIR", "") or str(_helper.DEFAULT_JOBS_DIR)
    )
    sidecar = Path(
        os.environ.get("CB_AGENTS_SIDECAR", "") or str(_helper.DEFAULT_SIDECAR)
    )
    return jobs_dir, sidecar


def compose_name(prompts):
    """Ask a cheap model for a name; return it, or None on any failure."""
    numbered = "\n".join(
        f"{i}. {p[:MAX_PROMPT_CHARS]}" for i, p in enumerate(prompts, 1)
    )
    try:
        proc = subprocess.run(
            [CLAUDE_BIN, "-p", "--model", MODEL,
             NAMING_PROMPT.format(prompts=numbered)],
            capture_output=True,
            text=True,
            timeout=CLAUDE_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        _debug(f"claude call failed: {exc}")
        return None
    if proc.returncode != 0:
        _debug(f"claude exited {proc.returncode}: {proc.stderr[:200]}")
        return None

    lines = [ln.strip().strip("\"'`") for ln in proc.stdout.splitlines()]
    lines = [ln for ln in lines if ln]
    if not lines:
        _debug("claude returned no output")
        return None
    name = lines[0]
    if not NAME_RE.match(name):
        _debug(f"implausible name rejected: {name[:80]!r}")
        return None
    return name


def main():
    parser = argparse.ArgumentParser(prog="cb-agents-auto-rename")
    parser.add_argument("job_id")
    parser.add_argument(
        "--idle-wait", type=int, default=0, metavar="SECONDS",
        help="debounce: sleep, then abort if any new prompt arrived while "
             "sleeping — so the rename fires only once the thread has gone "
             "quiet (i.e. the user finished/left it), never mid-conversation",
    )
    try:
        args = parser.parse_args()
    except SystemExit:
        _debug(f"bad usage: {sys.argv[1:]}")
        return 0
    partial = args.job_id
    _debug(f"start job={partial} idle_wait={args.idle_wait}")
    jobs_dir, sidecar_path = _paths()

    jid = _helper._resolve_job_id(partial, jobs_dir)
    if not jid:
        _debug(f"no live job matching {partial!r}")
        return 0
    state_file = jobs_dir / jid / "state.json"
    try:
        with open(state_file) as f:
            job = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        _debug(f"unreadable state.json: {exc}")
        return 0
    job["_id"] = jid

    transcript = _helper.transcript_path(job)
    if not transcript:
        _debug("no transcript")
        return 0
    prompts = _helper.extract_prompts(transcript)
    if not prompts:
        _debug("no user prompts")
        return 0

    sidecar = _helper.load_sidecar(sidecar_path)
    meta = sidecar.get(jid, {})
    if meta.get("autoRenamePromptCount") == len(prompts):
        _debug("prompt count unchanged since last auto-rename")
        return 0

    if args.idle_wait > 0:
        count_at_schedule = len(prompts)
        name_at_schedule = job.get("name", "")
        time.sleep(args.idle_wait)
        prompts = _helper.extract_prompts(transcript)
        if len(prompts) != count_at_schedule:
            # A newer prompt spawned a newer debouncer; this one stands down.
            _debug("thread still active during idle wait — deferring")
            return 0
        try:
            with open(jobs_dir / jid / "state.json") as f:
                job = json.load(f)
            job["_id"] = jid
        except (json.JSONDecodeError, OSError):
            return 0
        if job.get("name", "") != name_at_schedule:
            # A manual rename with no newer prompts is authoritative.
            _debug("name changed during idle wait (manual rename) — skipping")
            return 0

    name = compose_name(prompts)
    if not name:
        return 0

    if name != job.get("name", ""):
        env = dict(os.environ)
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "cb-agents-helper.py"),
             "rename", jid, "--force", name],
            capture_output=True,
            text=True,
            env=env,
        )
        if proc.returncode != 0:
            _debug(f"rename failed: {proc.stderr[:200]}")
            return 0
        _debug(f"renamed to {name!r}")

    # Record the prompt count AFTER the rename (rename rewrites the sidecar).
    sidecar = _helper.load_sidecar(sidecar_path)
    sidecar.setdefault(jid, {})["autoRenamePromptCount"] = len(prompts)
    _helper.save_sidecar(sidecar_path, sidecar)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # never disturb the dash
        _debug(f"unexpected error: {exc}")
        sys.exit(0)
