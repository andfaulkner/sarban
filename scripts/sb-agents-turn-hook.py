#!/usr/bin/env python3
"""Claude Code hook: record whether this session is mid-turn, for ./sb agents.

The Jobs tab used to work out "working" from side effects (output in the
last 90 s, a shell, cpu), so a job that thought for two minutes showed
"idle". Hooks are Claude Code's documented way to be told when a turn starts
and ends, so this hook writes that down and the dashboard reads it
(sb-agents-turns.py, job_activity in sb-agents-helper.py).

`sb agents-cli turn-hooks install` registers it for these events:

    UserPromptSubmit                 a turn starts            -> working
        (also fires for turns Claude Code starts by itself: a background
        task or subagent that finished, a scheduled wake)
    PreToolUse, PostToolUse,
    PostToolUseFailure               the turn is running      -> working
    PreToolUse of AskUserQuestion /
    ExitPlanMode                     a question on screen     -> blocked
    Notification permission_prompt /
    elicitation_dialog               waiting for an answer    -> blocked
    Stop, StopFailure, Interrupt     the turn is over         -> idle
    PostToolUseFailure is_interrupt  the user pressed Esc     -> idle
    SessionStart (not compact)       a fresh process          -> idle
    SessionEnd                       the process is leaving   -> record removed

An event raised by a subagent (it carries `agent_id`) says nothing about the
session's own turn and is skipped.

One small JSON file per session, replaced with a rename so a reader never
sees half of it. It is named after the background job when there is one
($CLAUDE_JOB_DIR), else after the session id:

    <dir>/<job id or session id>.json
    {"v": 1, "state": "working", "event": "PreToolUse", "at": 1796288000.12,
     "turn_at": 1796287990.5, "bg": 0, "pid": 1266, "job": "e669422b",
     "session_id": "e669422b-...", "cwd": "..."}

`bg` is how many background tasks were still running when the turn ended
(Stop's `background_tasks`), or null when Claude Code did not say. `pid` is
the Claude Code process that ran the hook.

<dir> is $SB_AGENTS_TURNS_DIR, else ~/.claude/aiw-agents-turns. With
$SB_AGENTS_TURN_LOG set to a file, every event is also appended there as one
JSON line (for working out what Claude Code sent).

The hook never blocks, prints nothing and always exits 0: a problem here
must not get in the way of the session. It imports nothing outside the
standard library and is run with `python3 -S` to start fast (about 20 ms).
"""
import json
import os
import sys
import time

VERSION = 1
WORKING, IDLE, BLOCKED = "working", "idle", "blocked"

# The events `turn-hooks install` registers. Interrupt (the user pressed
# Esc) exists from Claude Code 2.1.335; older versions ignore the unknown key
# and report no event for Esc, where the dashboard falls back to the job's
# state file (claude_turn_verdict in sb-agents-helper.py).
HOOK_EVENTS = (
    "SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse",
    "PostToolUse", "PostToolUseFailure", "Notification", "Stop",
    "StopFailure", "Interrupt",
)
TURN_START_EVENTS = {"UserPromptSubmit"}
TOOL_EVENTS = {"PreToolUse", "PostToolUse", "PostToolUseFailure"}
TURN_END_EVENTS = {"Stop", "StopFailure", "Interrupt"}
# Tools that put a question in front of the user and wait.
ASKING_TOOLS = {"AskUserQuestion", "ExitPlanMode"}
BLOCKING_NOTIFICATIONS = {"permission_prompt", "elicitation_dialog"}
# SessionStart sources that mean "this process has no turn running".
FRESH_SOURCES = {"startup", "resume", "clear", "fork"}
# Background task types that never end by themselves, so they are not
# "work still running".
STANDING_TASK_TYPES = {"monitor"}
FINISHED_TASK_STATUSES = {"completed", "failed", "killed", "stopped", "done"}


def turns_dir(env=None):
    env = os.environ if env is None else env
    raw = (env.get("SB_AGENTS_TURNS_DIR") or "").strip()
    return raw or os.path.join(os.path.expanduser("~"), ".claude", "aiw-agents-turns")


def safe_name(value):
    """`value` as a file name, or "" when it is not usable as one."""
    name = str(value or "")
    if not name or len(name) > 128:
        return ""
    if not all(c.isalnum() or c in "-_" for c in name):
        return ""
    return name


def record_name(payload, env=None):
    """The record's file stem: the job id for a background job, else the
    session id."""
    env = os.environ if env is None else env
    job_dir = (env.get("CLAUDE_JOB_DIR") or "").rstrip("/")
    job = safe_name(os.path.basename(job_dir)) if job_dir else ""
    return job or safe_name(payload.get("session_id"))


def running_background_tasks(payload):
    """How many background tasks Stop's payload lists as still running; None
    when the payload does not have the list."""
    tasks = payload.get("background_tasks")
    if not isinstance(tasks, list):
        return None
    count = 0
    for task in tasks:
        if not isinstance(task, dict):
            continue
        if task.get("type") in STANDING_TASK_TYPES:
            continue
        if task.get("status") in FINISHED_TASK_STATUSES:
            continue
        count += 1
    return count


def next_state(event, payload, prev):
    """The session's state after `event`, or None to leave it alone."""
    if event in TURN_START_EVENTS:
        return WORKING
    if event in TOOL_EVENTS:
        if event == "PostToolUseFailure" and payload.get("is_interrupt"):
            return IDLE
        if event == "PreToolUse" and payload.get("tool_name") in ASKING_TOOLS:
            return BLOCKED
        return WORKING
    if event in TURN_END_EVENTS:
        return IDLE
    if event == "Notification":
        if (payload.get("notification_type") or "") in BLOCKING_NOTIFICATIONS:
            # Only a turn that is running can be waiting on a dialog.
            return BLOCKED if prev.get("state") in (WORKING, BLOCKED) else None
        return None
    if event == "SessionStart":
        if (payload.get("source") or "startup") in FRESH_SOURCES or not prev:
            return IDLE
        return None
    return None


def read_record(path):
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_record(path, record):
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(record, f)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def apply_event(payload, now, env=None, directory=None, pid=None):
    """Fold one hook payload into the session's record. Returns the record
    written, {} when the record was removed, None when nothing changed."""
    env = os.environ if env is None else env
    event = payload.get("hook_event_name") or ""
    name = record_name(payload, env)
    if not event or not name:
        return None
    if payload.get("agent_id"):
        return None  # a subagent's event
    directory = directory or turns_dir(env)
    path = os.path.join(directory, name + ".json")
    if event == "SessionEnd":
        try:
            os.unlink(path)
        except OSError:
            return None
        return {}
    prev = read_record(path)
    state = next_state(event, payload, prev)
    if state is None:
        return None
    record = dict(prev)
    if state == WORKING and prev.get("state") != WORKING:
        # Blocked -> working is the same turn going on.
        if prev.get("state") != BLOCKED or not prev.get("turn_at"):
            record["turn_at"] = now
    if state == IDLE:
        record["bg"] = running_background_tasks(payload) if event == "Stop" else 0
    elif state == WORKING:
        record["bg"] = 0
    job_dir = (env.get("CLAUDE_JOB_DIR") or "").rstrip("/")
    record.update({
        "v": VERSION,
        "state": state,
        "event": event,
        "at": now,
        "pid": os.getppid() if pid is None else pid,
        "job": safe_name(os.path.basename(job_dir)) if job_dir else "",
        "session_id": str(payload.get("session_id") or ""),
        "cwd": payload.get("cwd") or record.get("cwd", ""),
    })
    os.makedirs(directory, exist_ok=True)
    write_record(path, record)
    return record


def log_event(payload, now, env=None):
    env = os.environ if env is None else env
    log = (env.get("SB_AGENTS_TURN_LOG") or "").strip()
    if not log:
        return
    keep = {
        k: payload.get(k) for k in (
            "hook_event_name", "session_id", "agent_id", "agent_type",
            "tool_name", "notification_type", "source", "reason", "trigger",
            "stop_hook_active", "permission_mode", "message", "is_interrupt",
            "error", "background_tasks", "session_crons",
        ) if payload.get(k) is not None
    }
    keep["t"] = round(now, 3)
    keep["job"] = os.path.basename((env.get("CLAUDE_JOB_DIR") or "").rstrip("/"))
    keep["ppid"] = os.getppid()
    prompt = payload.get("prompt")
    if isinstance(prompt, str):
        keep["prompt"] = prompt[:80]
    keep["keys"] = sorted(payload)
    try:
        with open(log, "a") as f:
            f.write(json.dumps(keep) + "\n")
    except OSError:
        pass


def main():
    now = time.time()
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        log_event(payload, now)
        apply_event(payload, now)
    except Exception:  # noqa: BLE001 - never get in the session's way
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
