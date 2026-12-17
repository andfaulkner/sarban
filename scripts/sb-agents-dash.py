#!/usr/bin/env python3
"""
sb-agents-dash — Interactive curses TUI for Claude Code agent management.

Displays a filterable, sortable, groupable table of background jobs
with bulk-select and mutating actions (archive, pin/unpin, current-task,
tier promote/demote, stop, delete) plus in-dash job creation (n launches
a new background job). Tagging/categorising lives in `sb agents-cli tag`.

Enter/→ (or a mouse click on the row) opens the selected job via
`claude attach` under the sb-agents-attach supervisor: the real Claude
thread view, with ← wired to return HERE (not to Claude's built-in
agents view). Devin sessions open under the same supervisor inside tmux:
← at an empty idle prompt quits Devin, mid-turn it detaches (Devin keeps
running; the row shows as open) and lands back here too. v opens a quick
in-dash transcript peek instead.

Mouse: click a column header to sort by it, click a job row to open it,
click group:… in the title bar to pick a grouping,
scroll wheel moves the cursor. Pinned jobs always sort to the top, and
p toggles the pin on the current/selected jobs. Within a tier, blocked jobs
come first, then working, then idle (date/age/mem sorts). q, Esc and Ctrl-C all ask before quitting.

The table polls the jobs dir every 30s so a job that starts, changes state
or finishes shows up on its own; r forces a reload. Set
SB_AGENTS_REFRESH_SECS to change the interval, or 0 to turn polling off.

Non-interactive modes (for testing):
  --render         Plain-text table to stdout
  --render-json    Row data as JSON to stdout

`--open <job-id>` skips the table and attaches to that job straight away
(the notification-click path); leaving the job with ← lands on the table
with that job selected, the same as opening it from the table.

Side panel (docs/todos/todo-agents-job-panel.md): when `scripts/sb-agents`
starts the dashboard inside its tmux host (scripts/sb-agents-panel.py, on by
default with tmux 3.2+; SB_AGENTS_PANEL=0 turns it off), a job opens in a
pane to the right instead and the table stays live. Ctrl-Shift-← →
switch panes (Shift-Tab too, once Settings turns it on; Tab on the Jobs tab
moves to the job), Ctrl-Alt-← → move to the pane on that side
(wrapping at the edge), Ctrl-Shift-↑ ↓ go full screen and back, O opens
full screen, o finds the open job, ← on its row or in the job closes the
panel. The dashboard asks tmux for the panel's state only after a focus
report, a resize or a panel action (plus every 2 s while a panel is open),
never on a quiet tick. Every panel code path is skipped outside the host.
"""

import argparse
import contextlib
import copy
import curses
import datetime
import functools
import glob
import importlib.util
import json
import re
import shlex
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import termios
import textwrap
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import Counter, OrderedDict
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple, Optional

# ── Import helper ──────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "helper", SCRIPT_DIR / "sb-agents-helper.py"
)
_helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_helper)

_jira_spec = importlib.util.spec_from_file_location(
    "jira", SCRIPT_DIR / "sb-agents-jira.py"
)
_jira = importlib.util.module_from_spec(_jira_spec)
_jira_spec.loader.exec_module(_jira)
FooterHint = _jira.FooterHint

_docker_spec = importlib.util.spec_from_file_location(
    "docker_data", SCRIPT_DIR / "sb-agents-docker.py"
)
_docker = importlib.util.module_from_spec(_docker_spec)
_docker_spec.loader.exec_module(_docker)

# Chain launcher data (docs/todos/todo-agents-chain-launcher.md): curses-free.
_chains_spec = importlib.util.spec_from_file_location(
    "chains_data", SCRIPT_DIR / "sb-agents-chains.py"
)
_chains = importlib.util.module_from_spec(_chains_spec)
_chains_spec.loader.exec_module(_chains)

# Saved Jobs-tab views (docs/todos/todo-agents-saved-views.md): curses-free.
_views_spec = importlib.util.spec_from_file_location(
    "views_data", SCRIPT_DIR / "sb-agents-views.py"
)
_views = importlib.util.module_from_spec(_views_spec)
_views_spec.loader.exec_module(_views)

# Git branches and tags for the branch modal (docs/todos/todo-agents-branch-modal.md): curses-free.
_branches_spec = importlib.util.spec_from_file_location(
    "branches_data", SCRIPT_DIR / "sb-agents-branches.py"
)
_branches = importlib.util.module_from_spec(_branches_spec)
_branches_spec.loader.exec_module(_branches)

_awake_spec = importlib.util.spec_from_file_location(
    "awake", SCRIPT_DIR / "sb-agents-awake.py"
)
_awake = importlib.util.module_from_spec(_awake_spec)
_awake_spec.loader.exec_module(_awake)

# Side panel (docs/todos/todo-agents-job-panel.md): curses-free tmux backend.
# Every panel code path is skipped unless the dashboard runs in the host.
_panel_spec = importlib.util.spec_from_file_location(
    "sb_agents_panel", SCRIPT_DIR / "sb-agents-panel.py"
)
_panel = importlib.util.module_from_spec(_panel_spec)
_panel_spec.loader.exec_module(_panel)

# ── Parts ──────────────────────────────────────────────────────────────────
# The dashboard's code lives in scripts/sb-agents-dash/, at most 1000 lines a
# file. A part is not a module: it runs in this file's namespace, in this
# order, so a name from an earlier part (or an import above) is in scope and
# tests can still patch any of them on the loaded module.
PARTS_DIR = SCRIPT_DIR / "sb-agents-dash"
PARTS = (
    "constants.py",
    "job_columns.py",
    "editor_text.py",
    "vim_editor.py",
    "skills_search.py",
    "job_rows.py",
    "job_grouping.py",
    "queue_chains.py",
    "prompt_attachments.py",
    "prefs.py",
    "models_limits.py",
    "mem_apps.py",
    "mem_chrome.py",
    "prs_fetch.py",
    "slack_reviews.py",
    "pr_rows.py",
    "pr_review.py",
    "pr_links.py",
    "chain_launcher_rows.py",
    "side_panel.py",
    "undo.py",
    "dash_init.py",
    "dash_reload.py",
    "dash_docker.py",
    "dash_jira_board.py",
    "dash_jira_actions.py",
    "dash_jira_edit.py",
    "dash_jira_modal.py",
    "dash_rows_views.py",
    "dash_legend_scroll.py",
    "dash_input.py",
    "dash_keys_mouse.py",
    "dash_expand.py",
    "dash_queue_open.py",
    "dash_panel.py",
    "dash_draw.py",
    "dash_draw_rows.py",
    "dash_awake.py",
    "dash_editor.py",
    "dash_actions_launch.py",
    "dash_park_launch.py",
    "dash_groups_pickers.py",
    "dash_pin_move_archive.py",
    "dash_undo.py",
    "dash_rename_stop.py",
    "dash_stuck.py",
    "dash_branch.py",
    "dash_setup.py",
    "dash_help_prompts.py",
    "dash_memory_batch.py",
    "dash_help_memory.py",
    "dash_settings_models.py",
    "dash_settings_tags_slack.py",
    "dash_settings_more.py",
    "dash_settings_values.py",
    "dash_pr_actions.py",
    "dash_pr_diff.py",
    "dash_pr_review_zombie.py",
    "dashboard.py",
    "cli.py",
)
PART_FILES = tuple((PARTS_DIR / name).resolve() for name in PARTS)

# ── Code on disk newer than the code running ───────────────────────────────
# A dashboard keeps the code it started with, and one in the side panel host
# stays open for days, so a fix on disk does not reach it until it restarts.
# These say which of its own files changed since it started; the tabs row
# then shows RESTART_LABEL and a click (or the Actions menu) relaunches it.
CODE_FILES = (Path(__file__).resolve(),) + PART_FILES + tuple(
    Path(m.__file__).resolve()
    for m in (_helper, _jira, _docker, _chains, _views, _branches, _awake, _panel,
              _helper._turns_module(), _helper._sidekick_module(),
              _helper._setup_module())
)
CODE_CHECK_SECS = 5.0
RESTART_LABEL = " ⟳ new code: restart "


def code_stamp(files=None):
    """{path: mtime in ns} of the dashboard's code files (a missing one: None)."""
    stamp = {}
    for path in files or CODE_FILES:
        try:
            stamp[str(path)] = os.stat(path).st_mtime_ns
        except OSError:
            stamp[str(path)] = None
    return stamp


CODE_STAMP_AT_START = code_stamp()


def _code_name(path):
    """A code file's name as code_edit_in_progress takes it: its path below
    SCRIPT_DIR (sb-agents-dash/prefs.py for a part), or its bare name for a
    file outside it."""
    try:
        return Path(path).relative_to(SCRIPT_DIR).as_posix()
    except ValueError:
        return Path(path).name


def stale_code_files(start=None, now=None):
    """Names of the code files that changed on disk since `start` (default:
    since this process loaded them), in CODE_FILES order."""
    start = CODE_STAMP_AT_START if start is None else start
    now = code_stamp([Path(p) for p in start]) if now is None else now
    return [_code_name(p) for p in start if now.get(p) != start[p]]


def code_edit_in_progress(names, run=None):
    """True when one of these code files (names in SCRIPT_DIR) differs from
    HEAD: a job is still editing it, so the restart notice waits for the
    commit. False when they match HEAD, and when git cannot say (no git, not
    a checkout), where the file on disk is all there is."""
    run = run or subprocess.run
    # No optional locks: every open dashboard asks this while it is stale,
    # and none of them may hold the index against a job's commit.
    git = ["git", "--no-optional-locks", "-C", str(SCRIPT_DIR)]
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
             "stderr": subprocess.DEVNULL, "timeout": 5}
    try:
        # Outside a work tree `git diff` compares its two arguments as plain
        # paths and exits 1, which would read as "differs from HEAD".
        if run(git + ["rev-parse", "--is-inside-work-tree"], **quiet).returncode != 0:
            return False
        proc = run(
            git + ["diff", "--quiet", "HEAD", "--", *[str(SCRIPT_DIR / n) for n in names]],
            **quiet,
        )
    except (subprocess.SubprocessError, OSError):
        return False
    return proc.returncode == 1


def broken_code_files(files=None):
    """Names of the code files that do not compile right now (a job may be
    half way through an edit), so a restart would not come back up."""
    bad = []
    for path in files or CODE_FILES:
        try:
            compile(Path(path).read_bytes(), str(path), "exec")
        except (OSError, SyntaxError, ValueError):
            bad.append(_code_name(path))
    return bad


def _load_part(path):
    """Run one part in this module's namespace (see PARTS)."""
    exec(compile(path.read_bytes(), str(path), "exec"), globals())


for _part in PART_FILES:
    _load_part(_part)
del _part


if __name__ == "__main__":
    main()
