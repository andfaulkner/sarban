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
"""

import argparse
import contextlib
import copy
import curses
import datetime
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

_awake_spec = importlib.util.spec_from_file_location(
    "awake", SCRIPT_DIR / "sb-agents-awake.py"
)
_awake = importlib.util.module_from_spec(_awake_spec)
_awake_spec.loader.exec_module(_awake)

# ── Constants ──────────────────────────────────────────────────────────────

DEVIN_BIN = _helper.DEVIN_BIN
DEVIN_DEFAULT_ARGS = _helper.DEVIN_DEFAULT_ARGS
DEVIN_DATA_DIR = _helper.DEVIN_DATA_DIR
DEVIN_LOCKS_DIR = _helper.DEVIN_LOCKS_DIR
DEVIN_TRANSCRIPTS_DIR = _helper.DEVIN_TRANSCRIPTS_DIR
devin_lock_pid = _helper.devin_lock_pid
list_devin_sessions = _helper.list_devin_sessions
devin_session_to_job = _helper.devin_session_to_job
find_devin_transcript = _helper.find_devin_transcript
_devin_tool_hint = _helper._devin_tool_hint
parse_devin_transcript = _helper.parse_devin_transcript
DEVIN_CACHE_TTL = 5.0
DEVIN_LAUNCH_POLL_SECS = 0.3
DEVIN_LATEST = "devin:latest"

SORT_MODES = ["date", "name", "category", "state", "age", "run", "mem", "prs", "group", "manual"]
GROUP_MODES = ["none", "chain", "pr", "category", "date", "state"]
GROUP_COLUMN_MODES = ("state",)

# Job-group ids synthesised by the "pr" grouping: one pseudo-group per linked
# PR url. Never written to groups.json; expansion state lives in its own pref.
PR_GROUP_PREFIX = "pr:"
PR_GROUP_NONE = "No PR"

# Pseudo-group ids for the section headers of these groupings
# (`date:26-01-01`, `state:running`); same idea as PR_GROUP_PREFIX.
SECTION_GROUP_MODES = ("category", "date", "state")
NO_DATE_SECTION = "(no date)"

# `prefix:value` words the filter box understands; everything else is fuzzy
# free text.
FILTER_TOKEN_PREFIXES = ("pr", "jira")

ROW_JOB = "job"
ROW_CHAIN_HEADER = "chain_header"
ROW_CHAIN_STEP = "chain_step"
ROW_GROUP_HEADER = "group_header"
ROW_JOBGROUP_HEADER = "jobgroup_header"
ROW_JOBGROUP_MEMBER = "jobgroup_member"
ROW_SEPARATOR = "separator"
ROW_JOB_PR = "job_pr"
ROW_QUEUED = "queued"
QUEUED_GLYPH = "↳"
JOB_ROW_KINDS = (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER)
KEY_MOVE_UP = curses.KEY_MAX + 1
KEY_MOVE_DOWN = curses.KEY_MAX + 2
KEY_NEW_DEVIN = curses.KEY_MAX + 3
KEY_QUEUE_DEVIN = curses.KEY_MAX + 4
BTN_CELLS = 4  # expand/collapse name button: space + "[+]"
PR_DIFF_GLYPH = "±"

# Plain 1-cell glyph (not an emoji) so libc wcwidth and the terminal agree.
JOBGROUP_HEADER_GLYPH = "▣"

# Shown in the Category column for chain step rows instead of "[C]".
# Five links (5 cells) fit the 12-cell Category column. Bare U+26D3 on purpose:
# with VS16 libc wcwidth says 1 cell but terminals draw 2, drifting ncurses'
# cursor; text presentation is 1 cell everywhere.
CHAIN_CATEGORY_GLYPH = "⛓" * 5
# Chain header rows get a single link next to the ▸/▾ arrow; the five-link
# glyph is reserved for the step rows underneath.
CHAIN_HEADER_GLYPH = "⛓"

TERMINAL_STATES = {"done", "failed", "stopped"}
STATE_ORDER = ["starting", "blocked", "working", "idle", "open", "running",
               "paused", "stale", "done", "failed", "stopped"]
# Live states that need the user, most urgent first. Jobs in these states
# float to the top of their pin tier; anything else keeps the column order.
ATTENTION_ORDER = ["starting", "blocked", "working", "idle", "open"]
PENDING_PREFIX = "pending:"
PENDING_ROW_MSG = "Still starting — try again in a moment"


def attention_rank(state):
    try:
        return ATTENTION_ORDER.index(state)
    except ValueError:
        return len(ATTENTION_ORDER)


def pending_launch_job(backend, cat, name, prompt, cwd, now=None):
    """Placeholder row shown from the moment a launch is submitted until
    the real job/session shows up."""
    ts = (now or datetime.datetime.now(datetime.timezone.utc)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    return {
        "_id": PENDING_PREFIX + uuid.uuid4().hex[:8], "_dir": "",
        "_pending": True, "backend": backend,
        "name": f"[{cat}] {name}" if cat else name,
        "state": "starting", "detail": "starting…", "_pid": None,
        "createdAt": ts, "updatedAt": ts, "cwd": cwd, "sessionId": "",
        "template": backend, "intent": prompt,
    }


def _started_before(session, floor):
    try:
        return int(session.get("last_activity_at")) < floor
    except (TypeError, ValueError):
        return False


def is_pending_id(rid):
    return isinstance(rid, str) and rid.startswith(PENDING_PREFIX)


# `state` grouping folds these states into one section (named after the
# first); the rows underneath still show each job's own state.
STATE_SECTION_MERGES = {"stopped": "done"}


def state_section(state):
    """Section a job lands in under the `state` grouping: its own state,
    except that `stopped` jobs share the `done` section."""
    return STATE_SECTION_MERGES.get(state, state)


def state_rank(state):
    """Sort rank of a (live) state; unknown states sort last."""
    try:
        return STATE_ORDER.index(state)
    except ValueError:
        return len(STATE_ORDER)


# How many jobs Ctrl-D / Ctrl-U (and Shift+↓ / Shift+↑) jump past. Fixed
# rather than half-a-screen so the distance is the same on every terminal.
JUMP_ROWS = 5


def menu_nav(ch, sel, count, page, vi=False):
    """New index for a vertical-menu navigation key — ↑/↓, Shift-↑/↓ (JUMP_ROWS),
    PgUp/PgDn (`page` rows), Home/End, plus j/k when `vi` — clamped to
    0..count-1; None when `ch` is not one of them."""
    last = max(count - 1, 0)
    if ch == curses.KEY_DOWN or (vi and ch == ord("j")):
        return min(sel + 1, last)
    if ch == curses.KEY_UP or (vi and ch == ord("k")):
        return max(sel - 1, 0)
    if ch == curses.KEY_SF:
        return min(sel + JUMP_ROWS, last)
    if ch == curses.KEY_SR:
        return max(sel - JUMP_ROWS, 0)
    if ch == curses.KEY_NPAGE:
        return min(sel + max(1, page), last)
    if ch == curses.KEY_PPAGE:
        return max(sel - max(1, page), 0)
    if ch == curses.KEY_HOME:
        return 0
    if ch == curses.KEY_END:
        return last
    return None

# Seconds between automatic reloads of the job list. The main table and the
# zombie sub-view poll the jobs dir on their idle tick, so state changes show
# up without pressing r. SB_AGENTS_REFRESH_SECS overrides it; 0 or less turns
# polling off (tests set it to keep the loop deterministic).
AUTO_REFRESH_SECS = 30


def auto_refresh_secs():
    """Poll interval in seconds. 0 means auto-refresh is switched off."""
    raw = os.environ.get("SB_AGENTS_REFRESH_SECS", "").strip()
    if not raw:
        return AUTO_REFRESH_SECS
    try:
        secs = float(raw)
    except ValueError:
        return AUTO_REFRESH_SECS
    return secs if secs > 0 else 0


# Seconds between live-activity polls (process table + transcript tails),
# independent of the full reload. SB_AGENTS_ACTIVITY_SECS overrides; 0 = off.
ACTIVITY_REFRESH_SECS = 5
# Upper bound on the startup wait for the first live-activity pass.
FIRST_LIVE_MAP_WAIT_SECS = 1.0


def activity_refresh_secs():
    raw = os.environ.get("SB_AGENTS_ACTIVITY_SECS", "").strip()
    if not raw:
        return ACTIVITY_REFRESH_SECS
    try:
        secs = float(raw)
    except ValueError:
        return ACTIVITY_REFRESH_SECS
    return secs if secs > 0 else 0

# 1 char / 2 cells, filling the left margin. Chosen because ncurses' wcwidth
# agrees with the terminal; U+2601+FE0F counts as 1 cell there and drifts the cursor.
DEVIN_GLYPH = "⛅"


def row_indent(row):
    margin = DEVIN_GLYPH if row.get("backend") == "devin" else "  "
    return "    " * (row.get("indent") or 0) + margin


VS16 = "\ufe0f"
ICON_CELL_BLANK = "  "


def icon_cell(emoji):
    """Normalise an emoji to a fixed 2-char/2-cell cell ("  " when empty).
    Only wide-class (W/F) bases are accepted: ncurses' wcwidth gives N-class
    + VS16 one cell while terminals draw two, drifting the cursor (see
    DEVIN_GLYPH). Wide bases get VS16 appended so len() == cells == 2."""
    if not emoji or unicodedata.east_asian_width(emoji[0]) not in ("W", "F"):
        return ICON_CELL_BLANK
    if len(emoji) == 1:
        return emoji + VS16
    if len(emoji) == 2 and emoji[1] == VS16:
        return emoji
    return ICON_CELL_BLANK


DONE_GLYPH = "✅"
DONE_CELL = icon_cell(DONE_GLYPH)


def done_cell(row, hidden=None):
    """Far-left done column: ✅ or 2 blank cells, plus a gap cell; "" when hidden."""
    if hidden and "done" in hidden:
        return ""
    return (DONE_CELL if row.get("done") else ICON_CELL_BLANK) + " "


def _palette_emoji(emoji):
    return emoji + VS16 if len(emoji) == 1 else emoji


def _build_palette(sections):
    palette = []
    for section, lines in sections:
        items = []
        for line in lines:
            emoji, name = line.split(" ", 1)
            emoji = _palette_emoji(emoji)
            if icon_cell(emoji) != emoji:
                raise ValueError(f"palette emoji {emoji!r} is not wide-class")
            items.append((emoji, name))
        palette.append((section, items))
    return palette


EMOJI_PALETTE = _build_palette([
    ("Work & code", [
        "💻 laptop", "🔧 wrench",
        "🔨 hammer", "🧰 toolbox", "🧪 test tube",
        "🧬 dna", "🔬 microscope", "🔭 telescope", "📦 package",
        "📁 folder", "📂 open folder", "📋 clipboard", "📝 memo", "📄 page",
        "📑 bookmark tabs", "📊 bar chart", "📈 chart increasing",
        "📉 chart decreasing", "🧮 abacus", "🔗 link", "🧩 puzzle piece",
        "🧲 magnet", "🤖 robot", "👾 alien monster", "🧠 brain", "📚 books",
        "📖 open book", "🔍 magnifier left", "🔎 magnifier right", "💾 floppy disk",
        "💿 optical disc", "🔌 electric plug", "🔋 battery",
        "📐 triangular ruler", "📏 ruler",
        "🔀 shuffle", "🔃 clockwise arrows", "🧱 brick", "🔩 nut and bolt",
        "📡 satellite antenna", "🧾 receipt",
    ]),
    ("Status & flow", [
        "✅ check mark button", "❌ cross mark", "🚧 construction",
        "🔥 fire", "⭐ star", "🌟 glowing star", "✨ sparkles", "💡 light bulb",
        "🔔 bell", "🔕 bell off", "⏳ hourglass flowing", "⌛ hourglass done", "⏰ alarm clock",
        "🔄 counterclockwise arrows", "🔁 repeat",
        "🚀 rocket", "🏁 chequered flag", "🎯 bullseye", "🎉 party popper",
        "🏆 trophy", "🥇 gold medal", "💯 hundred points", "🆕 new", "🆗 ok", "🆙 up",
        "🔝 top", "🔒 locked", "🔓 unlocked", "🔑 key",
        "🚨 siren", "🩹 bandage", "🐛 bug", "🐞 lady beetle", "🦠 microbe", "💣 bomb",
        "💥 collision", "👻 ghost", "🧯 fire extinguisher",
        "❓ question mark", "❗ exclamation mark", "💤 sleeping", "🚫 prohibited",
        "⛔ no entry", "🆘 sos", "🔙 back", "🔚 end", "➕ plus", "➖ minus",
        "💫 dizzy", "🔰 beginner",
    ]),
    ("Business & hospitality", [
        "🏨 hotel", "🏩 love hotel", "🧳 luggage",
        "🧭 compass", "🌐 globe with meridians", "🏦 bank", "💳 credit card",
        "💰 money bag", "💵 dollar", "💸 money with wings", "📅 calendar", "📆 tear-off calendar",
        "📧 e-mail", "📨 incoming envelope",
        "📬 mailbox", "💬 speech balloon", "💭 thought balloon",
        "📢 loudspeaker", "📣 megaphone", "📞 telephone receiver",
        "🎫 ticket", "🔖 bookmark", "📌 pushpin",
        "📍 round pushpin", "🧷 safety pin", "📎 paperclip",
        "🔐 locked with key", "♿ wheelchair", "🏢 office building", "🏪 convenience store",
        "🛒 shopping cart", "💼 briefcase", "📇 card index",
        "🧹 broom", "🛁 bathtub", "🚿 shower",
    ]),
    ("People", [
        "👤 bust in silhouette", "👥 busts in silhouette", "🧑 person", "👷 construction worker",
        "🧙 mage", "👀 eyes", "💪 flexed biceps", "🤝 handshake",
        "👋 waving hand", "✋ raised hand", "👍 thumbs up", "👎 thumbs down", "🙏 folded hands",
        "👏 clapping hands", "🙌 raising hands", "👆 pointing up",
        "👇 pointing down", "👈 pointing left", "👉 pointing right", "🤞 crossed fingers",
        "👶 baby", "👴 old man", "👵 old woman",
    ]),
    ("Transport", [
        "🚗 car", "🚕 taxi", "🚙 suv", "🚌 bus", "🚒 fire engine", "🚜 tractor",
        "🚲 bicycle", "🛵 motor scooter", "🛫 airplane departure", "🚁 helicopter",
        "🚂 locomotive", "🚢 ship", "⛵ sailboat", "🛸 flying saucer",
        "🚓 police car", "🚑 ambulance", "🚚 delivery truck", "🚤 speedboat", "⚓ anchor",
        "🚦 traffic light", "⛽ fuel pump", "🚏 bus stop",
    ]),
    ("Nature & weather", [
        "⛅ sun behind cloud",
        "🌈 rainbow", "🌊 wave", "🌋 volcano",
        "🌍 globe europe-africa", "🌙 crescent moon", "⚡ lightning", "💧 droplet",
        "🌱 seedling", "🌿 herb", "🍀 four leaf clover", "🌲 evergreen tree",
        "🌳 deciduous tree", "🌵 cactus", "🌸 cherry blossom", "🌻 sunflower", "🍁 maple leaf",
        "🍂 fallen leaf", "🌞 sun with face", "🌛 moon face", "🌠 shooting star",
        "⛄ snowman", "🌅 sunrise",
    ]),
    ("Animals", [
        "🐶 dog", "🐱 cat", "🐭 mouse face", "🐹 hamster", "🐰 rabbit", "🦊 fox",
        "🐻 bear", "🐼 panda", "🐨 koala", "🐯 tiger", "🦁 lion", "🐮 cow", "🐷 pig",
        "🐸 frog", "🐵 monkey", "🐔 chicken", "🐧 penguin", "🐦 bird", "🦅 eagle",
        "🦉 owl", "🦇 bat", "🐺 wolf", "🐴 horse", "🦄 unicorn", "🐝 bee", "🐢 turtle",
        "🐍 snake", "🦎 lizard", "🐙 octopus", "🦑 squid", "🦀 crab", "🐠 tropical fish",
        "🐬 dolphin", "🐳 whale", "🦈 shark", "🐊 crocodile", "🦖 t-rex", "🦕 sauropod",
        "🐘 elephant", "🦒 giraffe", "🦘 kangaroo", "🐪 camel", "🦋 butterfly", "🐌 snail",
        "🦂 scorpion", "🐜 ant",
    ]),
    ("Food & drink", [
        "🍎 apple", "🍊 orange", "🍋 lemon", "🍇 grapes", "🍓 strawberry", "🍒 cherries",
        "🍑 peach", "🥑 avocado", "🍕 pizza", "🍔 hamburger", "🌮 taco",
        "🍣 sushi", "🍜 noodles", "🍩 doughnut", "🍪 cookie", "🎂 birthday cake", "🍰 cake",
        "☕ coffee", "🍵 tea", "🍺 beer", "🍷 wine", "🥂 clinking glasses", "🧃 juice box",
        "🍿 popcorn", "🥐 croissant", "🍞 bread", "🧀 cheese", "🍳 cooking", "🍦 ice cream",
    ]),
    ("Shapes & colours", [
        "🔴 red circle", "🟠 orange circle", "🟡 yellow circle", "🟢 green circle",
        "🔵 blue circle", "🟣 purple circle", "⚫ black circle", "⚪ white circle",
        "🟤 brown circle", "🟥 red square", "🟧 orange square", "🟨 yellow square",
        "🟩 green square", "🟦 blue square", "🟪 purple square", "⬛ black square",
        "⬜ white square", "🔶 large orange diamond", "🔷 large blue diamond",
        "🔸 small orange diamond", "🔹 small blue diamond", "🔺 red triangle up",
        "🔻 red triangle down", "💠 diamond with dot", "🔘 radio button", "💖 sparkling heart",
        "🧡 orange heart", "💛 yellow heart", "💚 green heart", "💙 blue heart",
        "💜 purple heart", "🖤 black heart", "🤍 white heart", "💔 broken heart",
        "🔱 trident",
    ]),
    ("Fun & misc", [
        "🎮 video game", "🎲 dice", "🎨 palette", "🎭 performing arts",
        "🎬 clapper board", "🎤 microphone", "🎧 headphone", "🎵 musical note",
        "🎶 musical notes", "🎸 guitar", "🥁 drum", "🎺 trumpet", "🎻 violin", "🎹 piano",
        "🎪 circus tent", "🎡 ferris wheel", "🎢 roller coaster", "🎈 balloon", "🎁 gift",
        "🎀 ribbon", "🎊 confetti ball", "🔮 crystal ball", "🧸 teddy bear", "📷 camera",
        "📸 camera with flash", "📹 video camera", "🎥 movie camera", "📺 television",
        "📻 radio", "📱 mobile phone", "💎 gem", "👑 crown", "🎩 top hat", "🧢 cap",
        "👓 glasses", "💍 ring", "🌂 closed umbrella",
        "🏀 basketball", "⚽ soccer ball", "🏈 football", "⚾ baseball", "🎾 tennis",
        "🏓 ping pong", "🎳 bowling", "⛳ golf", "🎣 fishing", "🧶 yarn", "🧵 thread",
    ]),
])

_DEFAULT_TAG_ICONS = {
    tag: icon_cell(emoji) for tag, emoji in {
        "AIW": "🧰", "PR": "🔀", "REVIEW": "🔍", "C": "🔗", "JIRA": "🎫",
        "SLACK": "💬", "WCAG": "♿", "INSIGHTS": "📊",
        "CLAUDE": "🤖",
    }.items()
}
TAG_ICONS_FILE = Path.home() / ".claude" / "aiw-tag-icons.json"
EMOJI_NAMES = {emoji: name for _, items in EMOJI_PALETTE for emoji, name in items}


def _load_tag_icons():
    if TAG_ICONS_FILE.exists():
        try:
            with open(TAG_ICONS_FILE) as f:
                raw = json.load(f)
            return {
                k: v for k, v in raw.items()
                if isinstance(v, str) and (v == "" or icon_cell(v) != ICON_CELL_BLANK)
            }
        except (json.JSONDecodeError, AttributeError, TypeError, OSError):
            pass
    return {}


def _save_tag_icons(overrides):
    TAG_ICONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(TAG_ICONS_FILE, "w") as f:
        json.dump(overrides, f, indent=2, ensure_ascii=False)
        f.write("\n")


TAG_ICONS = dict(_DEFAULT_TAG_ICONS)
TAG_ICONS.update(_load_tag_icons())


def icon_for_tag(tag):
    return TAG_ICONS.get(tag or "", "")


def icon_cell_for_row(row):
    return icon_cell(icon_for_tag(row.get("category"))) + " "


TIER_GLYPH_BLANK = "  "


def tier_glyph(row, hidden=None):
    """⭐ / 🔥 / 📌 / 2 blank cells for a row's importance tier; blank when the Pin column is hidden."""
    if hidden and "pin" in hidden:
        return TIER_GLYPH_BLANK
    if row.get("active"):
        return "⭐"
    if row.get("current"):
        return "🔥"
    if row.get("pinned"):
        return "📌"
    return TIER_GLYPH_BLANK


def read_current(jobs_dir):
    """Ids in current.json under jobs_dir; [] when missing or corrupt."""
    try:
        with open(jobs_dir / "current.json") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def read_active(jobs_dir):
    """Ids in active.json under jobs_dir; [] when missing or corrupt."""
    try:
        with open(jobs_dir / "active.json") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def read_order(jobs_dir):
    """Job ids in order.json (manual order, top to bottom); [] when missing or corrupt."""
    try:
        with open(jobs_dir / "order.json") as f:
            order = json.load(f)
    except (json.JSONDecodeError, OSError):
        return []
    return order if isinstance(order, list) else []


# Column-header layout for the job table. Concatenated labels must render the
# exact header line; the second element is the SORT_MODES key a mouse click on
# that segment activates (None = not sortable). Header labels and the row
# fields built by job_row_parts() share these widths — change both together
# (test: "columns align with their data" in tests/sb-agents/unit.test.ts).
# Age is right-aligned (numeric column) and 4 wide to fit values like "12mo".
# Run is the time the agent has actually been working (sum of its turns), same
# 4-char right-aligned shape as Age; jobs with no transcript show "-".
# Mem is the live process-tree RSS of the job's worker (same source as
# `sb agents-cli zombies`); jobs with no live worker show "-".
# Each tuple: (label, sort_key, col_id).  col_id is used for the
# hide-columns setting; None means the column cannot be hidden.
HEADER_SEGMENTS = [
    ("✓  ", None, "done"),                # 2-cell done mark + space
    ("I  ", None, "icon"),               # 2-cell tag icon + space
    ("  ", None, None),                  # left margin
    ("Sel ", None, None),                # space + 1-cell mark + 2 spaces in rows
    ("ID       ", None, "id"),           # 8-char id + space
    ("State    ", "state", "state"),     # 8-char state + space
    ("Date/Time      ", "date", "datetime"),  # 14-char yy-mm-dd hh:mm + space
    (" Age ", "age", "age"),             # 4-char right-aligned age + space
    (" Run ", "run", "run"),             # 4-char right-aligned working time + space
    ("  Mem ", "mem", "mem"),            # 5-char right-aligned RSS + space
    ("Pin ", None, "pin"),               # 2-cell pin glyph + 2 spaces
    ("PRs      ", "prs", "prs"),       # linked-PR count (8 cells) + space
    ("Category     ", "category", "category"), # 12-char category + space
    ("Name", "name", None),
]

PRS_COL_CELLS = 8
GROUP_COL_CELLS = 14
GROUP_SEGMENT = ("Group          ", "group", "group")


def format_pr_count(n, expanded=False):
    if not n:
        return ""
    return f"{'▾' if expanded else '▸'} {n} PR{'s' if n != 1 else ''}"

HIDEABLE_COLUMNS = [
    ("done", "Done"),
    ("icon", "Icon"),
    ("id", "ID"),
    ("state", "State"),
    ("datetime", "Date/Time"),
    ("age", "Age"),
    ("run", "Run"),
    ("mem", "Mem"),
    ("pin", "Pin"),
    ("prs", "PRs"),
    ("category", "Category"),
    ("group", "Group (state grouping / clustering off)"),
]


def visible_segments(hidden=None, show_group=False):
    segs = HEADER_SEGMENTS
    if show_group:
        at = next(
            i for i, seg in enumerate(segs) if seg[2] is None and seg[0] == "Name"
        )
        segs = segs[:at] + [GROUP_SEGMENT] + segs[at:]
    if not hidden:
        return segs
    return [seg for seg in segs if seg[2] not in hidden]


def _group_cell(row):
    cell = fit_cells(row.get("group_name") or "", GROUP_COL_CELLS)
    return cell + " " * (GROUP_COL_CELLS - display_width(cell) + 1)


def sort_key_at_x(x, hidden=None, show_group=False):
    """
    Map a click x-position on the column-header row to a SORT_MODES key,
    or None for non-sortable segments. Clicks beyond the last label fall
    into the Name column (it visually extends to the screen edge).
    """
    segs = visible_segments(hidden, show_group)
    pos = 0
    for label, key, _col_id in segs:
        end = pos + len(label)
        if pos <= x < end:
            return key
        pos = end
    return segs[-1][1] if x >= pos else None


def job_row_parts(row, width, hidden=None, show_group=False):
    """
    Build the six drawn parts of a job row - (prefix, state_text, mid,
    cat_text, group_text, name_text) - with field widths matching
    HEADER_SEGMENTS so every column lines up under its header. Hidden
    columns are omitted; group_text is empty unless show_group.
    """
    if hidden is None:
        hidden = set()
    indent = row_indent(row)
    sel_mark = "●" if row.get("_selected") else " "

    icon_part = icon_cell_for_row(row) if "icon" not in hidden else ""
    prefix = done_cell(row, hidden) + icon_part + indent + " " + sel_mark + "  "
    if "id" not in hidden:
        prefix += f"{row['id'][:8]} "

    state_text = f"{row['state']:8s} " if "state" not in hidden else ""

    mid = ""
    if "datetime" not in hidden:
        mid += f"{row['date_display']:14s} "
    if "age" not in hidden:
        mid += f"{row['age']:>4s} "
    if "run" not in hidden:
        mid += f"{(row.get('run') or '-'):>4s} "
    if "mem" not in hidden:
        mem = row.get("mem", "") or "-"
        mid += f"{mem:>5s} "
    if "pin" not in hidden:
        mid += tier_glyph(row) + "  "
    if "prs" not in hidden:
        prs = fit_cells(
            format_pr_count(len(row.get("prs", [])), row.get("prs_expanded", False)),
            PRS_COL_CELLS,
        )
        mid += prs + " " * (PRS_COL_CELLS - display_width(prs) + 1)

    if row.get("kind") == ROW_CHAIN_STEP:
        cat = CHAIN_CATEGORY_GLYPH
    else:
        cat = f"[{row['category']}]" if row["category"] else ""
    cat_text = f"{cat[:12]:12s} " if "category" not in hidden else ""

    group_text = _group_cell(row) if show_group and "group" not in hidden else ""

    used = sum(
        display_width(p) for p in (prefix, state_text, mid, cat_text, group_text)
    )
    name_text = fit_cells(row["name"], width - used)
    return prefix, state_text, mid, cat_text, group_text, name_text


# ── Text-editor cursor movement (pure, testable) ───────────────────────────


def word_left(buf, cur):
    """Move cursor to the start of the previous word (readline alt-b)."""
    while cur > 0 and buf[cur - 1].isspace():
        cur -= 1
    while cur > 0 and not buf[cur - 1].isspace():
        cur -= 1
    return cur


def word_right(buf, cur):
    """Move cursor past the end of the next word (readline alt-f)."""
    n = len(buf)
    while cur < n and buf[cur].isspace():
        cur += 1
    while cur < n and not buf[cur].isspace():
        cur += 1
    return cur


def delete_word_left(buf, cur):
    """Delete from the previous word start to the cursor (alt-backspace)."""
    start = word_left(buf, cur)
    return buf[:start] + buf[cur:], start


def line_start(buf, cur):
    """Move cursor to the start of the current line."""
    return buf.rfind("\n", 0, cur) + 1


def line_end(buf, cur):
    """Move cursor to the end of the current line."""
    i = buf.find("\n", cur)
    return len(buf) if i < 0 else i


def line_up(buf, cur):
    """Move cursor one line up, keeping the column where possible."""
    ls = line_start(buf, cur)
    if ls == 0:
        return cur
    col = cur - ls
    prev_ls = line_start(buf, ls - 1)
    return min(prev_ls + col, ls - 1)


def line_down(buf, cur):
    """Move cursor one line down, keeping the column where possible."""
    le = line_end(buf, cur)
    if le >= len(buf):
        return cur
    col = cur - line_start(buf, cur)
    next_ls = le + 1
    return min(next_ls + col, line_end(buf, next_ls))


def char_width(c):
    """
    Terminal columns a character occupies: 0 for combining and format
    characters (accents, ZWJ, variation selectors) and controls, 2 for
    wide/fullwidth (emoji, CJK), else 1.
    """
    cat = unicodedata.category(c)
    if cat in ("Mn", "Me", "Cf", "Cc"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1


def display_width(s):
    """Terminal columns `s` occupies (see char_width)."""
    return sum(char_width(c) for c in s)


def fit_cells(s, cells):
    """
    Longest prefix of `s` that fits in `cells` terminal columns. Slicing
    by len() overshoots when the text holds emoji (1 char, 2 cells): the
    row then runs past the right margin and ncurses wraps the tail onto
    the next screen line - on top of a tier divider when the row sits
    right above one. A wide char that would straddle the limit is dropped;
    zero-width marks (VS16, combining accents) stay with their base char.
    """
    if cells <= 0:
        return ""
    used = 0
    for i, c in enumerate(s):
        w = char_width(c)
        if used + w > cells:
            return s[:i]
        used += w
    return s


def wrap_cells(s, cells, first_cells=None):
    """Word-wrap `s` into lines of at most `cells` terminal columns (see
    display_width); the first line may be limited to `first_cells` instead.
    Breaks at spaces; a word wider than the line is hard-split."""
    if cells <= 0:
        return [s]
    if first_cells is None or first_cells <= 0:
        first_cells = cells
    if display_width(s) <= first_cells:
        return [s]

    def limit(lines):
        return cells if lines else first_cells

    lines = []
    cur = ""
    for word in s.split(" "):
        while display_width(word) > limit(lines):
            if cur:
                lines.append(cur)
                cur = ""
            head = fit_cells(word, limit(lines))
            if not head:
                head = word[0]
            lines.append(head)
            word = word[len(head):]
        if not cur:
            cur = word
        elif display_width(cur) + 1 + display_width(word) <= limit(lines):
            cur += " " + word
        else:
            lines.append(cur)
            cur = word
    if cur or not lines:
        lines.append(cur)
    return lines


def strip_control_chars(text, keep="\n"):
    """Drop control characters (category Cc) except those in `keep`."""
    return "".join(
        c for c in text if c in keep or unicodedata.category(c) != "Cc"
    )


def _latin1_to_utf8(s):
    """
    Reassemble text read byte-by-byte through curses getch (each byte
    stored as chr(byte)) into real UTF-8 characters, so emoji and
    accents pasted into the editor survive. Bytes that are not valid
    UTF-8 become U+FFFD rather than being lost.
    """
    return s.encode("latin-1", "ignore").decode("utf-8", "replace")


def utf8_tail_length(lead):
    """Continuation bytes that follow a UTF-8 lead byte, or 0 if not one."""
    if 0xC2 <= lead <= 0xDF:
        return 1
    if 0xE0 <= lead <= 0xEF:
        return 2
    if 0xF0 <= lead <= 0xF4:
        return 3
    return 0


def wrap_segments(buf, width):
    """
    Soft-wrap buf for display at `width` columns. Returns a list of
    (start, end, final) index ranges into buf, one per visual row: each
    logical line (split on "\n") is cut into chunks no wider than width
    display columns (see display_width), breaking after the last space
    that fits when there is one. `final` is True for the last row of a
    logical line (its end is the "\n" or the end of the buffer). An
    empty buffer yields a single empty row.
    """
    width = max(1, width)
    segs = []
    pos = 0
    n = len(buf)
    while True:
        nl = buf.find("\n", pos)
        line_end_ = n if nl < 0 else nl
        start = pos
        while True:
            # Walk forward until one more character would overflow the row.
            cols, i = 0, start
            while i < line_end_:
                cw = char_width(buf[i])
                if cols + cw > width and i > start:
                    break
                cols += cw
                i += 1
            if i >= line_end_:
                break
            cut = buf.rfind(" ", start + 1, i + 1)
            if cut < 0:
                cut = i
            else:
                cut += 1  # the space stays on this row
            segs.append((start, cut, False))
            start = cut
        segs.append((start, line_end_, True))
        if nl < 0:
            return segs
        pos = nl + 1


def cursor_rowcol(buf, segs, cur):
    """
    Visual (row, col) of buffer offset cur within wrap_segments output.
    col is in display columns, so the cursor sits after an emoji's two
    cells rather than one.
    """
    for row, (start, end, final) in enumerate(segs):
        if start <= cur < end or (final and cur == end):
            return row, display_width(buf[start:cur])
    row = len(segs) - 1
    start, end, _ = segs[row]
    return row, display_width(buf[start:end])


def offset_at(buf, segs, row, col):
    """
    Buffer offset for a visual (row, display col), clamped to that row.
    Lands on a character boundary: a column inside a wide character
    maps to the offset before it.
    """
    row = max(0, min(len(segs) - 1, row))
    start, end, final = segs[row]
    last = end if final else max(start, end - 1)
    cols, i = 0, start
    while i < last:
        cw = char_width(buf[i])
        if cols + cw > col:
            break
        cols += cw
        i += 1
    return i


def visual_up(buf, cur, width):
    segs = wrap_segments(buf, width)
    row, col = cursor_rowcol(buf, segs, cur)
    return cur if row == 0 else offset_at(buf, segs, row - 1, col)


def visual_down(buf, cur, width):
    segs = wrap_segments(buf, width)
    row, col = cursor_rowcol(buf, segs, cur)
    return cur if row >= len(segs) - 1 else offset_at(buf, segs, row + 1, col)


# ── Vim editing mode (pure, testable) ──────────────────────────────────────

_VIM_WAIT = object()
_VIM_BRACKETS = {
    "(": "()", ")": "()", "b": "()", "[": "[]", "]": "[]",
    "{": "{}", "}": "{}", "B": "{}", "<": "<>", ">": "<>",
}
_VIM_UNDO_MAX = 100
_VIM_REMAP_WINDOW = 1.0
_VIM_INDENT = "  "


_VIM_CASE_OPS = ("gu", "gU", "g~")
_VIM_NORMAL_PREFIX = "\"mq@`'zZ[]"
_VIM_VISUAL_PREFIX = "\"m`'z"
_VIM_EOL = 1 << 30
_VIM_MOTION_KEYS = "hjkl wWeEbB0$^GgfFtT;,\x7f{}"


def _vim_class(c, big=False):
    if c.isspace():
        return 0
    if big:
        return 1
    return 1 if (c.isalnum() or c == "_") else 2


def vim_word_forward(buf, cur, big=False, eol=False):
    """vim fwd_word(). eol=True is operator-pending on the last count: stop at end of
    line / at the next line start the way vim does for dw / d2w."""
    n = len(buf)
    if cur >= n:
        return n
    sclass = _vim_class(buf[cur], big)
    i = cur + 1
    if i >= n:
        return n
    if eol and (buf[i - 1] == "\n" or buf[i] == "\n"):
        return i
    if sclass != 0:
        while i < n and _vim_class(buf[i], big) == sclass:
            i += 1
            if i >= n:
                return n
            if eol and buf[i] == "\n":
                return i
    while i < n and _vim_class(buf[i], big) == 0:
        if buf[i] == "\n" and (i == 0 or buf[i - 1] == "\n"):
            break
        i += 1
        if i >= n:
            return n
        if eol and (buf[i - 1] == "\n" or buf[i] == "\n"):
            return i
    return i


def vim_word_end(buf, cur, big=False):
    """vim end_word(). Returns n when it ran off the end (caller clamps)."""
    n = len(buf)
    if cur >= n:
        return n
    sclass = _vim_class(buf[cur], big)
    i = cur + 1
    if i < n and sclass != 0 and _vim_class(buf[i], big) == sclass:
        while i < n and _vim_class(buf[i], big) == sclass:
            i += 1
    else:
        while i < n and _vim_class(buf[i], big) == 0:
            i += 1
        if i >= n:
            return n
        c = _vim_class(buf[i], big)
        while i < n and _vim_class(buf[i], big) == c:
            i += 1
    return i - 1


def vim_word_back(buf, cur, big=False):
    """vim bck_word(): empty lines count as words."""
    n = len(buf)
    if cur <= 0:
        return 0

    def cls(i):
        return 0 if i >= n else _vim_class(buf[i], big)

    i = cur - 1
    while cls(i) == 0:
        if buf[i] == "\n" and (i == 0 or buf[i - 1] == "\n"):
            return i
        if i == 0:
            return 0
        i -= 1
    c = cls(i)
    while i > 0 and cls(i - 1) == c:
        i -= 1
    return i


def vim_word_end_back(buf, cur, big=False):
    """vim bckend_word() for ge / gE (inclusive motion)."""
    n = len(buf)
    if cur <= 0:
        return 0

    def cls(i):
        return 0 if i >= n else _vim_class(buf[i], big)

    sclass = cls(cur)
    i = cur - 1
    if sclass != 0:
        while cls(i) == sclass:
            if i == 0:
                return 0
            i -= 1
    while cls(i) == 0:
        if buf[i] == "\n" and (i == 0 or buf[i - 1] == "\n"):
            break
        if i == 0:
            return 0
        i -= 1
    return i


def _vim_first_nonblank(buf, cur):
    ls, le = line_start(buf, cur), line_end(buf, cur)
    i = ls
    while i < le and buf[i] in " \t":
        i += 1
    return i if i < le else max(ls, le - 1)


def _vim_lines(buf):
    """[(start, end)] per line; end is the offset of its newline (or len)."""
    out, s = [], 0
    while True:
        e = buf.find("\n", s)
        if e < 0:
            out.append((s, len(buf)))
            return out
        out.append((s, e))
        s = e + 1


def vim_paragraph_motion(buf, cur, count, forward):
    """vim findpar() for } / {: (target, kind) or None when the count can't be met."""
    lines = _vim_lines(buf)
    last = len(lines) - 1
    curr = buf.count("\n", 0, cur)
    step = 1 if forward else -1
    for left in range(count - 1, -1, -1):
        did_skip, first = False, True
        while True:
            s, e = lines[curr]
            if e > s:
                did_skip = True
            if not first and did_skip and e == s:
                break
            nxt = curr + step
            if nxt < 0 or nxt > last:
                if left:
                    return None
                break
            curr, first = nxt, False
    s, e = lines[curr]
    if forward and curr == last and e > s:
        return e - 1, "incl"
    return s, "excl"


def _vim_paragraph_object(buf, cur, around):
    lines = _vim_lines(buf)
    last = len(lines) - 1

    def blank(i):
        return not buf[lines[i][0]:lines[i][1]].strip()

    idx = buf.count("\n", 0, cur)
    kind = blank(idx)
    first = last_i = idx
    while first > 0 and blank(first - 1) == kind:
        first -= 1
    while last_i < last and blank(last_i + 1) == kind:
        last_i += 1
    if around:
        j = last_i + 1
        if j <= last:
            kind2 = blank(j)
            while j < last and blank(j + 1) == kind2:
                j += 1
            last_i = j
        elif not kind:
            while first > 0 and blank(first - 1):
                first -= 1
    return lines[first][0], lines[last_i][1], True


def _vim_word_object(buf, cur, around, big, count):
    n = len(buf)
    if cur >= n or buf[cur] == "\n":
        return None
    ls, le = line_start(buf, cur), line_end(buf, cur)

    def cls(i):
        return _vim_class(buf[i], big)

    def run_end(i):
        c, j = cls(i), i
        while j < le and cls(j) == c:
            j += 1
        return j

    s = cur
    while s > ls and cls(s - 1) == cls(cur):
        s -= 1
    e = run_end(cur)
    if not around:
        for _ in range(count - 1):
            if e >= le:
                return None
            e = run_end(e)
        return s, e
    on_word = cls(cur) != 0
    trailing = False
    if on_word:
        trailing = e < le and cls(e) == 0
        if trailing:
            e = run_end(e)
    elif e < le:
        e = run_end(e)
    elif count > 1:
        return None
    for _ in range(count - 1):
        if e >= le:
            return None
        if cls(e) == 0:
            e = run_end(e)
            if e >= le:
                return None
        e = run_end(e)
        trailing = on_word and e < le and cls(e) == 0
        if trailing:
            e = run_end(e)
    if on_word and not trailing:
        t = s
        while t > ls and cls(t - 1) == 0:
            t -= 1
        if t > ls:
            s = t
    return s, e


def _vim_quote_object(buf, cur, quote, around):
    ls, le = line_start(buf, cur), line_end(buf, cur)
    idx = [
        i for i in range(ls, le)
        if buf[i] == quote and (i == ls or buf[i - 1] != "\\")
    ]
    pairs = list(zip(idx[0::2], idx[1::2]))
    pick = next((p for p in pairs if p[0] <= cur <= p[1]), None)
    if pick is None:
        pick = next((p for p in pairs if p[0] > cur), None)
    if pick is None:
        return None
    a, b = pick
    if not around:
        return a + 1, b
    e = b + 1
    if e < le and buf[e] in " \t":
        while e < le and buf[e] in " \t":
            e += 1
        return a, e
    s = a
    while s > ls and buf[s - 1] in " \t":
        s -= 1
    return s, b + 1


def _vim_bracket_object(buf, cur, pair, around):
    op, cl = pair
    n = len(buf)
    if cur < n and buf[cur] == op:
        s = cur
    else:
        s, depth, i = -1, 0, cur - 1
        while i >= 0:
            if buf[i] == cl:
                depth += 1
            elif buf[i] == op:
                if depth == 0:
                    s = i
                    break
                depth -= 1
            i -= 1
        if s < 0:
            s = buf.find(op, cur, line_end(buf, cur))
            if s < 0:
                return None
    depth, e = 0, -1
    for i in range(s + 1, n):
        if buf[i] == op:
            depth += 1
        elif buf[i] == cl:
            if depth == 0:
                e = i
                break
            depth -= 1
    if e < 0 or e < cur:
        return None
    return (s, e + 1) if around else (s + 1, e)


def vim_text_object(buf, cur, around, obj, count=1):
    """(start, end, linewise) half-open range of a vim text object, or None."""
    if obj in ("w", "W"):
        rng = _vim_word_object(buf, cur, around, obj == "W", count)
    elif obj in ('"', "'", "`"):
        rng = _vim_quote_object(buf, cur, obj, around)
    elif obj in _VIM_BRACKETS:
        rng = _vim_bracket_object(buf, cur, _VIM_BRACKETS[obj], around)
    elif obj == "p":
        return _vim_paragraph_object(buf, cur, around)
    else:
        return None
    return None if rng is None else (rng[0], rng[1], False)


class VimEditor:
    """Modal editing state machine mirroring Claude Code's vim mode.

    Pure: callers feed one character at a time and read back buf / cur /
    mode. feed() returns an action string for things the host must do
    ("history_prev", "history_next", "help", "search", "cancel", "oldest", "newest")
    or None.
    """

    def __init__(self, buf="", cur=0, multiline=True, remaps=None):
        self.buf = buf
        self.cur = cur
        self.multiline = multiline
        self.remaps = dict(remaps or {})
        self.mode = "insert"
        self.pending = ""
        self.register = ""
        self.register_linewise = False
        self.last_find = None
        self.last_change = None
        self.undo = []
        self.redo = []
        self.anchor = 0
        self.remap_pending = None
        self.remap_time = 0.0
        self.want = None
        self._next_want = None
        self._last_cur = cur
        self._typed = ""
        self._ins_count = None
        self._ins_cur = None
        self._black_hole = False
        self._keep_black_hole = False
        self._op_motion_pos = 0
        self._insert_snap = False
        self._rec = None
        self._replaying = False

    # ── public helpers ────────────────────────────────────────────────

    def mode_tag(self):
        return {
            "insert": "INSERT", "normal": "NORMAL",
            "visual": "VISUAL", "vline": "V-LINE",
        }[self.mode]

    def clamp_normal(self):
        if self.mode == "insert":
            return
        n = len(self.buf)
        self.cur = max(0, min(self.cur, n))
        if n == 0:
            self.cur = 0
            return
        ls, le = line_start(self.buf, self.cur), line_end(self.buf, self.cur)
        top = le if self.mode in ("visual", "vline") else max(ls, le - 1)
        self.cur = min(self.cur, top)

    def selection(self):
        if self.mode not in ("visual", "vline"):
            return None
        s, e, _ = self._visual_range()
        return s, e

    def insert_text(self, text):
        self._restart_insert_if_moved()
        if not self.multiline:
            text = text.replace("\n", "")
            if not text:
                return
        if self.mode != "insert" or not self._insert_snap:
            self._snap()
            self._insert_snap = self.mode == "insert"
        if self.mode == "insert" and len(text) == 1 and self.remaps \
                and not self._replaying:
            if self._try_remap(text):
                return
        self.buf = self.buf[:self.cur] + text + self.buf[self.cur:]
        self.cur += len(text)
        if self.mode == "insert":
            self._typed += text
            if self._rec is not None:
                self._rec[1] += text
        self._ins_cur = self.cur

    def begin_edit(self):
        if self.mode == "insert" and not self._insert_snap:
            self._snap()
            self._insert_snap = True

    def set_text(self, buf, cur):
        self._snap()
        self.buf, self.cur = buf, cur

    def feed(self, key):
        res = self._feed(key)
        self._last_cur = self.cur
        return res

    def _feed(self, key):
        if self.mode == "insert":
            if key == "\x1b":
                self._escape_insert()
            elif key == "\x7f":
                self._insert_backspace()
            elif key == "\x17":
                self._insert_delete_word()
            else:
                self.insert_text(key)
            return None
        if self.cur != self._last_cur:
            self.want = None
        if key == "\x1b":
            if self.pending:
                self.pending = ""
                return None
            if self.mode != "normal":
                self.mode = "normal"
                self.clamp_normal()
                return None
            return "cancel"
        self.pending += key
        self._next_want = None
        self._keep_black_hole = False
        if self.mode == "normal":
            res = self._normal(self.pending)
        else:
            res = self._visual(self.pending)
        if res is _VIM_WAIT:
            return None
        self.pending = ""
        self.want = self._next_want
        if not self._keep_black_hole:
            self._black_hole = False
        self.clamp_normal()
        return res

    # ── insert mode ───────────────────────────────────────────────────

    def _untype(self, k):
        self._typed = self._typed[:max(0, len(self._typed) - k)]
        if self._rec is not None and self._rec[1]:
            self._rec[1] = self._rec[1][:max(0, len(self._rec[1]) - k)]

    def _restart_insert_if_moved(self):
        if self._ins_cur is not None and self.cur != self._ins_cur:
            self._typed = ""
            self._ins_count = None
            if self._rec is not None:
                self._rec[1] = ""

    def _insert_backspace(self):
        self._restart_insert_if_moved()
        self.begin_edit()
        self.remap_pending = None
        if self.cur <= 0:
            return
        self.buf = self.buf[:self.cur - 1] + self.buf[self.cur:]
        self.cur -= 1
        self._untype(1)
        self._ins_cur = self.cur

    def _insert_delete_word(self):
        self._restart_insert_if_moved()
        self.begin_edit()
        self.remap_pending = None
        buf, cur = delete_word_left(self.buf, self.cur)
        removed = self.cur - cur
        self.buf, self.cur = buf, cur
        self._untype(removed)
        self._ins_cur = self.cur

    def _try_remap(self, ch):
        now = time.monotonic()
        pend = self.remap_pending
        self.remap_pending = None
        if pend and now - self.remap_time <= _VIM_REMAP_WINDOW \
                and self.remaps.get(pend + ch) == "<Esc>" \
                and self.cur > 0 and self.buf[self.cur - 1] == pend:
            self.buf = self.buf[:self.cur - 1] + self.buf[self.cur:]
            self.cur -= 1
            self._untype(1)
            if self.undo and self.undo[-1][0] == self.buf:
                self.undo.pop()
            self._escape_insert()
            return True
        if any(k[0] == ch for k in self.remaps):
            self.buf = self.buf[:self.cur] + ch + self.buf[self.cur:]
            self.cur += 1
            self._typed += ch
            if self._rec is not None:
                self._rec[1] += ch
            self._ins_cur = self.cur
            self.remap_pending = ch
            self.remap_time = now
            return True
        return False

    def _repeat_counted_insert(self):
        if self._ins_count is None or not self._typed:
            return
        kind, cnt = self._ins_count
        typed = self._typed
        for _ in range(cnt - 1):
            b = self.buf
            if kind in "oO" and self.multiline:
                le = line_end(b, self.cur)
                self.buf = b[:le] + "\n" + typed + b[le:]
                self.cur = le + 1 + len(typed)
            else:
                self.buf = b[:self.cur] + typed + b[self.cur:]
                self.cur += len(typed)

    def _escape_insert(self):
        self._repeat_counted_insert()
        self._ins_count = None
        self.mode = "normal"
        self.remap_pending = None
        self._insert_snap = False
        if self._rec is not None:
            self.last_change = (self._rec[0], self._rec[1])
            self._rec = None
        if self.cur > line_start(self.buf, self.cur):
            self.cur -= 1
        self.clamp_normal()

    def _begin_insert(self, snapped):
        self.mode = "insert"
        self._insert_snap = snapped
        self.remap_pending = None
        self._typed = ""
        self._ins_count = None
        self._ins_cur = self.cur

    # ── undo / registers ──────────────────────────────────────────────

    def _snap(self):
        self.undo.append((self.buf, self.cur))
        if len(self.undo) > _VIM_UNDO_MAX:
            del self.undo[0]
        self.redo.clear()

    def _set_reg(self, text, linewise):
        if self._black_hole:
            return
        if not self.multiline:
            text, linewise = text.replace("\n", ""), False
        self.register, self.register_linewise = text, linewise

    def _record(self, keys):
        if self._replaying:
            return
        if self.mode == "insert":
            self._rec = [keys, ""]
        else:
            self.last_change = (keys, "")
            self._rec = None

    def _record_visual(self, meta, keys):
        self._record(("\x00visual",) + meta + (keys,))

    # ── motions ───────────────────────────────────────────────────────

    def _line_number_start(self, num):
        b, pos = self.buf, 0
        for _ in range(max(0, num - 1)):
            le = line_end(b, pos)
            if le >= len(b):
                break
            pos = le + 1
        return pos

    def _find(self, kind, ch, cnt, repeat=False):
        b, c = self.buf, self.cur
        ls, le = line_start(b, c), line_end(b, c)
        if kind in "ft":
            p = c
            if repeat and kind == "t" and b[c + 1:c + 2] == ch:
                p = c + 1
            for _ in range(cnt):
                p = b.find(ch, p + 1, le)
                if p < 0:
                    return None
            return (p if kind == "f" else p - 1), "incl"
        p = c
        if repeat and kind == "T" and c > ls and b[c - 1] == ch:
            p = c - 1
        for _ in range(cnt):
            p = b.rfind(ch, ls, p)
            if p < 0:
                return None
        return (p if kind == "F" else p + 1), "excl"

    def _vertical(self, k, cnt, vis):
        b, c = self.buf, self.cur
        ls = line_start(b, c)
        want = self.want if self.want is not None else c - ls
        t_ls = ls
        for _ in range(cnt):
            if k == "j":
                e = line_end(b, t_ls)
                if e >= len(b):
                    break
                t_ls = e + 1
            else:
                if t_ls == 0:
                    break
                t_ls = line_start(b, t_ls - 1)
        self._next_want = want
        if t_ls == ls:
            return c
        t_le = line_end(b, t_ls)
        if want >= _VIM_EOL and vis:
            return t_le
        return min(t_ls + want, max(t_ls, t_le - 1))

    def _motion(self, m, count, op):
        """(target, kind) with kind in excl/incl/line, or None if invalid."""
        b, c = self.buf, self.cur
        n = len(b)
        ls, le = line_start(b, c), line_end(b, c)
        cnt = count or 1
        k = m[0]
        vis = self.mode in ("visual", "vline")
        if k == "h" or k == "\x7f":
            return max(ls, c - cnt), "excl"
        if k in "l ":
            return min(c + cnt, le if (op or vis) else max(ls, le - 1)), "excl"
        if k in "jk":
            return self._vertical(k, cnt, vis), "line"
        if k in "wW":
            big = k == "W"
            t = c
            for i in range(cnt):
                t = vim_word_forward(b, t, big, eol=bool(op) and i == cnt - 1)
            return t, "excl"
        if k in "eE":
            t = c
            for _ in range(cnt):
                t = vim_word_end(b, t, k == "E")
            return t, "incl"
        if k in "bB":
            t = c
            for _ in range(cnt):
                t = vim_word_back(b, t, k == "B")
            return t, "excl"
        if m in ("ge", "gE"):
            t = c
            for _ in range(cnt):
                t = vim_word_end_back(b, t, m == "gE")
            return t, "incl"
        if k == "0":
            return ls, "excl"
        if k == "$":
            t_ls = ls
            for i in range(cnt - 1):
                e = line_end(b, t_ls)
                if e >= n:
                    if i == 0:
                        return None
                    break
                t_ls = e + 1
            t_le = line_end(b, t_ls)
            if op:
                return t_le, "eol"
            self._next_want = _VIM_EOL
            return (t_le if vis else max(t_ls, t_le - 1)), "excl"
        if k == "^":
            return _vim_first_nonblank(b, c), "excl"
        if k == "G" or m == "gg":
            if k == "G":
                pos = line_start(b, n) if count is None else self._line_number_start(count)
            else:
                pos = self._line_number_start(count or 1)
            return _vim_first_nonblank(b, pos), "line"
        if k in "{}":
            return vim_paragraph_motion(b, c, cnt, k == "}")
        if k in "fFtT" and len(m) == 2:
            self.last_find = (k, m[1])
            return self._find(k, m[1], cnt)
        if k in ";,":
            if not self.last_find:
                return None
            kind, ch = self.last_find
            if k == ",":
                kind = kind.swapcase()
            return self._find(kind, ch, cnt, repeat=True)
        return None

    def _op_target(self, key, m, count):
        """Range (s, e, linewise) for operator `key` + motion `m`."""
        b, c = self.buf, self.cur
        self._op_motion_pos = c
        if key == "c" and m in ("w", "W") and c < len(b) and not b[c].isspace():
            big = m == "W"
            t = c
            for i in range(count or 1):
                at_end = (
                    t + 1 >= len(b)
                    or _vim_class(b[t + 1], big) != _vim_class(b[t], big)
                )
                if i == 0 and at_end:
                    continue
                t = vim_word_end(b, t, big)
            return c, min(len(b), t + 1), False
        res = self._motion(m, count, True)
        if res is None:
            return None
        t, kind = res
        if t == c and m[0] in "jkhbB\x7f":
            return None
        if kind == "line":
            self._op_motion_pos = t
            return min(c, t), max(c, t), True
        lo, hi = min(c, t), max(c, t)
        if kind == "incl":
            return lo, min(len(b), hi + 1), False
        if kind == "eol":
            return lo, hi, False
        if hi > lo and b[hi - 1] == "\n":
            in_indent = not b[line_start(b, lo):lo].strip(" \t")
            self._op_motion_pos = t
            return lo, hi - 1, in_indent
        return lo, hi, False

    # ── operators ─────────────────────────────────────────────────────

    def _apply_op(self, op, s, e, linewise, visual=False):
        b = self.buf
        n = len(b)
        if op in _VIM_CASE_OPS:
            if linewise:
                s, e = line_start(b, s), line_end(b, e)
            seg = b[s:e]
            seg = seg.lower() if op == "gu" else (
                seg.upper() if op == "gU" else seg.swapcase())
            self._snap()
            self.buf = b[:s] + seg + b[e:]
            self.cur = s
            return
        if (op == "d" and not linewise and not visual and "\n" in b[s:e]
                and not b[line_start(b, s):s].strip(" \t")
                and not b[e:line_end(b, e - 1)].strip(" \t")):
            e, linewise = e - 1, True
        if linewise:
            s, e = line_start(b, s), line_end(b, e)
            if op == "c":
                self._snap()
                self._set_reg(b[s:e] + "\n", True)
                self.buf = b[:s] + b[e:]
                self.cur = s
                self._begin_insert(True)
                return
            incl_nl = e < n
            self._set_reg(b[s:e + 1] if incl_nl else b[s:e] + "\n", True)
            if op == "y":
                col = self.cur - line_start(b, self.cur)
                self.cur = min(s + col, line_end(b, s))
                return
            self._snap()
            if incl_nl:
                nb, cur = b[:s] + b[e + 1:], s
            elif s > 0:
                nb = b[:s - 1]
                cur = line_start(nb, s - 1)
            else:
                nb, cur = "", 0
            self.buf = nb
            self.cur = _vim_first_nonblank(nb, cur) if nb else 0
            return
        self._set_reg(b[s:e], False)
        if op == "y":
            self.cur = s
            return
        self._snap()
        self.buf = b[:s] + b[e:]
        self.cur = s
        if op == "c":
            self._begin_insert(True)

    def _indent_lines(self, first, last, dedent, times=1):
        b = self.buf
        s = line_start(b, first)
        lines = b[s:line_end(b, last)].split("\n")
        for _ in range(times):
            out = []
            for ln in lines:
                if dedent:
                    if ln.startswith("\t"):
                        ln = ln[1:]
                    else:
                        strip = len(ln) - len(ln.lstrip(" "))
                        ln = ln[min(strip, len(_VIM_INDENT)):]
                elif ln:
                    ln = _VIM_INDENT + ln
                out.append(ln)
            lines = out
        self._snap()
        self.buf = b[:s] + "\n".join(lines) + b[line_end(b, last):]
        self.cur = _vim_first_nonblank(self.buf, s)

    def _join(self, count, spaces=True):
        snapped = False
        for _ in range(max(1, count - 1)):
            b = self.buf
            le = line_end(b, self.cur)
            if le >= len(b):
                return
            if not snapped:
                self._snap()
                snapped = True
            if not spaces:
                self.buf = b[:le] + b[le + 1:]
                self.cur = le
                continue
            j = le + 1
            while j < len(b) and b[j] in " \t":
                j += 1
            no_space = (
                j >= len(b) or b[j] in "\n)"
                or le == line_start(b, le) or b[le - 1] in " \t"
            )
            self.buf = b[:le] + ("" if no_space else " ") + b[j:]
            self.cur = le

    # ── normal mode ───────────────────────────────────────────────────

    @staticmethod
    def _split_count(p):
        i = 0
        while i < len(p) and p[i].isdigit() and not (p[i] == "0" and i == 0):
            i += 1
        return (int(p[:i]) if i else None), p[i:]

    def _normal(self, p):
        c1, rest = self._split_count(p)
        if not rest:
            return _VIM_WAIT
        k = rest[0]
        if k in _VIM_NORMAL_PREFIX:
            if len(rest) < 2:
                return _VIM_WAIT
            if k == '"':
                self._black_hole = rest[1] == "_"
                self._keep_black_hole = True
            return None
        if k in "dcy><":
            return self._normal_operator(p, k, c1, rest[1:])
        cnt = c1 or 1
        if k in "fFtTr" and len(rest) < 2:
            return _VIM_WAIT
        if k == "g":
            if len(rest) < 2:
                return _VIM_WAIT
            g2 = rest[:2]
            if g2 in _VIM_CASE_OPS:
                return self._normal_operator(p, g2, c1, rest[2:])
            if g2 == "gJ":
                if self.multiline:
                    self._join(max(2, cnt), spaces=False)
                    self._record(p)
                return None
            if g2 not in ("gg", "ge", "gE"):
                return None
        if k in _VIM_MOTION_KEYS:
            t = self._motion(rest, c1, False)
            if t is None:
                return None
            if k in "jk" and t[0] == self.cur:
                return "history_next" if k == "j" else "history_prev"
            self.cur = t[0]
            return None
        if k == "D" or k == "C":
            return self._normal((str(c1) if c1 else "") + k.lower() + "$")
        if k == "Y":
            return self._normal((str(c1) if c1 else "") + "yy")
        if k == "?":
            return "help"
        if k == "/":
            return "search"
        if k == "v" or k == "V":
            self.anchor = self.cur
            self.mode = "visual" if k == "v" else "vline"
            return None
        if k == "u":
            if not self.undo:
                return "oldest"
            self.redo.append((self.buf, self.cur))
            self.buf, self.cur = self.undo.pop()
            return None
        if k == "\x12":  # Ctrl-R
            if not self.redo:
                return "newest"
            self.undo.append((self.buf, self.cur))  # not _snap(): must keep the redo stack
            if len(self.undo) > _VIM_UNDO_MAX:
                del self.undo[0]
            self.buf, self.cur = self.redo.pop()
            return None
        if k == ".":
            self._repeat(c1)
            return None
        return self._normal_edit(p, k, c1, cnt, rest)

    def _repeat(self, count=None):
        if not self.last_change:
            return
        keys, ins = self.last_change
        if isinstance(keys, tuple):
            self._repeat_visual(keys, ins)
            return
        if count:
            keys = str(count) + keys.lstrip("0123456789")
            self.last_change = (keys, ins)
        self.pending = ""
        self._replaying = True
        try:
            for ch in keys:
                self.feed(ch)
            if self.mode == "insert":
                if ins:
                    self.insert_text(ins)
                self.feed("\x1b")
        finally:
            self._replaying = False

    def _repeat_visual(self, keys, ins):
        _, mode, nlines, ncols, opkeys = keys
        b, c = self.buf, self.cur
        lines = _vim_lines(b)
        ts, te = lines[min(b.count("\n", 0, c) + nlines, len(lines) - 1)]
        if mode == "vline":
            self.cur = min(ts + c - line_start(b, c), max(ts, te - 1))
        elif nlines == 0:
            self.cur = min(c + ncols, line_end(b, c))
        else:
            self.cur = min(ts + ncols, te)
        self.anchor = c
        self.mode = mode
        self.pending = ""
        self._replaying = True
        try:
            for ch in opkeys:
                self.feed(ch)
            if self.mode == "insert":
                if ins:
                    self.insert_text(ins)
                self.feed("\x1b")
        finally:
            self._replaying = False

    def _normal_edit(self, p, k, c1, cnt, rest):
        b, c = self.buf, self.cur
        n = len(b)
        ls, le = line_start(b, c), line_end(b, c)
        if k == "x":
            if c >= le:
                return None
            self._apply_op("d", c, min(le, c + cnt), False)
            self._record(p)
        elif k == "X":
            d = min(cnt, c - ls)
            if d <= 0:
                return None
            self._apply_op("d", c - d, c, False)
            self._record(p)
        elif k == "r":
            ch = rest[1]
            if c + cnt > le or (ch == "\n" and not self.multiline):
                return None
            self._snap()
            self.buf = b[:c] + ch * cnt + b[c + cnt:]
            self.cur = c + cnt - 1
            self._record(p)
        elif k == "s":
            self._apply_op("c", c, min(le, c + cnt), False)
            self._record(p)
        elif k == "S":
            return self._normal((str(c1) if c1 else "") + "cc")
        elif k in "iIaA":
            if k == "I":
                i = ls
                while i < le and b[i] in " \t":
                    i += 1
                self.cur = i
            elif k == "a":
                self.cur = min(c + 1, le) if le > ls else c
            elif k == "A":
                self.cur = le
            self._begin_insert(False)
            self._ins_count = (k, cnt) if cnt > 1 else None
            self._record(p)
        elif k in "oO":
            self._snap()
            if self.multiline:
                if k == "o":
                    self.buf = b[:le] + "\n" + b[le:]
                    self.cur = le + 1
                else:
                    self.buf = b[:ls] + "\n" + b[ls:]
                    self.cur = ls
            else:
                self.cur = le if k == "o" else ls
            self._begin_insert(True)
            self._ins_count = (k, cnt) if cnt > 1 else None
            self._record(p)
        elif k in "pP":
            self._paste(k, cnt)
            self._record(p)
        elif k == "J":
            if not self.multiline:
                return None
            self._join(max(2, cnt))
            self._record(p)
        elif k == "~":
            if c >= le:
                return None
            e = min(le, c + cnt)
            self._snap()
            self.buf = b[:c] + b[c:e].swapcase() + b[e:]
            self.cur = min(e, max(ls, le - 1))
            self._record(p)
        else:
            return None
        return None

    def _paste(self, k, cnt):
        b, c = self.buf, self.cur
        reg = self.register
        if not reg:
            return
        ls, le = line_start(b, c), line_end(b, c)
        self._snap()
        if self.register_linewise:
            body = reg[:-1] if reg.endswith("\n") else reg
            if k == "p":
                ins = ("\n" + body) * cnt
                self.buf = b[:le] + ins + b[le:]
                self.cur = _vim_first_nonblank(self.buf, le + 1)
            else:
                ins = (body + "\n") * cnt
                self.buf = b[:ls] + ins + b[ls:]
                self.cur = _vim_first_nonblank(self.buf, ls)
            return
        pos = c + 1 if (k == "p" and le > ls) else c
        ins = reg * cnt
        self.buf = b[:pos] + ins + b[pos:]
        self.cur = pos if "\n" in ins else pos + len(ins) - 1

    def _normal_operator(self, p, op, c1, tail):
        j = 0
        while j < len(tail) and tail[j].isdigit() and not (
                tail[j] == "0" and j == 0):
            j += 1
        c2 = int(tail[:j]) if j else None
        mot = tail[j:]
        if not mot:
            return _VIM_WAIT
        count = (c1 or 1) * (c2 or 1) if (c1 or c2) else None
        b, c = self.buf, self.cur
        if mot == op[-1]:
            first = c
            last = c
            if (count or 1) > 1 and line_start(b, line_down(b, c)) == line_start(b, c):
                return None
            for _ in range((count or 1) - 1):
                nxt = line_down(b, last)
                if line_start(b, nxt) == line_start(b, last):
                    break
                last = nxt
            if op in (">", "<"):
                self._indent_lines(first, last, op == "<")
            else:
                self._apply_op(op, first, last, True)
            if op != "y":
                self._record(p)
            return None
        shift = op in (">", "<")
        if mot[0] in "ia":
            if len(mot) < 2:
                return _VIM_WAIT
            rng = vim_text_object(b, c, mot[0] == "a", mot[1], count or 1)
            if rng is None:
                return None
            if shift:
                self._indent_lines(rng[0], max(rng[0], rng[1] - 1), op == "<")
            else:
                self._apply_op(op, rng[0], rng[1], rng[2])
                if op == "y" and rng[2]:
                    self.cur = rng[0]
        else:
            if mot[0] in "fFtT" and len(mot) < 2:
                return _VIM_WAIT
            if mot[0] == "g" and len(mot) < 2:
                return _VIM_WAIT
            tgt = self._op_target(op, mot, count)
            if tgt is None:
                return None
            if shift:
                last = tgt[1] if tgt[2] else max(tgt[0], tgt[1] - 1)
                self._indent_lines(tgt[0], last, op == "<")
            else:
                self._apply_op(op, tgt[0], tgt[1], tgt[2])
                if op == "y" and tgt[2] and self._op_motion_pos < c:
                    self.cur = self._op_motion_pos
        if op != "y":
            self._record(p)
        return None

    # ── visual mode ───────────────────────────────────────────────────

    def _visual_range(self):
        b = self.buf
        lo, hi = min(self.anchor, self.cur), max(self.anchor, self.cur)
        if self.mode == "vline":
            return line_start(b, lo), line_end(b, hi), True
        return lo, min(len(b), hi + 1), False

    def _visual_meta(self, lo, hi):
        nlines = self.buf.count("\n", lo, hi)
        if self.mode == "vline":
            return (self.mode, nlines, 0)
        ncols = hi - lo if nlines == 0 else hi - line_start(self.buf, hi)
        return (self.mode, nlines, ncols)

    def _visual(self, p):
        c1, rest = self._split_count(p)
        if not rest:
            return _VIM_WAIT
        k = rest[0]
        if (k in _VIM_VISUAL_PREFIX or k in "fFtTrgia") and len(rest) < 2:
            return _VIM_WAIT
        if k in _VIM_VISUAL_PREFIX:
            if k == '"':
                self._black_hole = rest[1] == "_"
                self._keep_black_hole = True
            return None
        if k == "g":
            g2 = rest[:2]
            if g2 in _VIM_CASE_OPS:
                k = g2[1]
            elif g2 not in ("gg", "ge", "gE"):
                return None
        b = self.buf
        if k in "ia":
            rng = vim_text_object(b, self.cur, k == "a", rest[1], c1 or 1)
            if rng is not None and rng[1] > rng[0]:
                if rng[2]:
                    self.mode = "vline"
                    self.anchor, self.cur = rng[0], line_start(b, rng[1])
                else:
                    self.mode = "visual"
                    self.anchor, self.cur = rng[0], rng[1] - 1
            return None
        if k in _VIM_MOTION_KEYS:
            t = self._motion(rest, c1, False)
            if t is not None:
                self.cur = t[0]
            return None
        if k == "o":
            self.anchor, self.cur = self.cur, self.anchor
            return None
        if k in "vV":
            target = "visual" if k == "v" else "vline"
            self.mode = "normal" if self.mode == target else target
            return None
        s, e, linewise = self._visual_range()
        lo, hi = min(self.anchor, self.cur), max(self.anchor, self.cur)
        meta = self._visual_meta(lo, hi)
        ls_, le_ = line_start(b, lo), line_end(b, hi)
        record = True
        if k in "dx":
            self.mode = "normal"
            self._apply_op("d", s, e, linewise, visual=True)
        elif k in "DX":
            self.mode = "normal"
            self._apply_op("d", ls_, le_, True)
        elif k in "yY":
            record = False
            if k == "Y":
                s, e, linewise = ls_, le_, True
            self.mode = "normal"
            self._apply_op("y", s, e, linewise)
            self.cur = s
        elif k in "cs":
            self.mode = "normal"
            self._apply_op("c", s, e, linewise)
        elif k in "CSR":
            self.mode = "normal"
            self._apply_op("c", ls_, le_, True)
        elif k == "p":
            self._visual_paste(s, e, linewise)
        elif k == "r":
            self.mode = "normal"
            if rest[1] == "\n" and not self.multiline:
                return None
            self._snap()
            rep = "".join(ch if ch == "\n" else rest[1] for ch in b[s:e])
            self.buf = b[:s] + rep + b[e:]
            self.cur = s
        elif k in "~uU":
            self._snap()
            seg = b[s:e]
            seg = seg.swapcase() if k == "~" else (
                seg.lower() if k == "u" else seg.upper())
            self.buf = b[:s] + seg + b[e:]
            self.cur, self.mode = s, "normal"
        elif k in "<>":
            self.mode = "normal"
            self._indent_lines(s, max(s, e - 1) if not linewise else e,
                               k == "<", c1 or 1)
        elif k == "J":
            self.mode = "normal"
            if self.multiline:
                joinable = line_end(b, s) < len(b)
                if joinable or not self._replaying:
                    self.cur = s
                if joinable:
                    self._join(max(2, b.count("\n", lo, hi) + 1))
        else:
            return None
        if record:
            self._record_visual(meta, p)
        return None

    def _visual_paste(self, s, e, linewise):
        b = self.buf
        reg, reg_lw = self.register, self.register_linewise
        if not reg:
            self.mode = "normal"
            return
        self._snap()
        old = b[s:e]
        self._set_reg(old + ("\n" if linewise else ""), linewise)
        if reg_lw and not linewise:
            body = reg[:-1] if reg.endswith("\n") else reg
            self.buf = b[:s] + "\n" + body + "\n" + b[e:]
            self.cur = _vim_first_nonblank(self.buf, s + 1)
            self.mode = "normal"
            return
        text = reg.rstrip("\n") if (reg_lw or linewise) else reg
        self.buf = b[:s] + text + b[e:]
        if linewise:
            self.cur = _vim_first_nonblank(self.buf, s)
        else:
            self.cur = s + max(0, len(text) - 1) if text else s
        self.mode = "normal"


# ── Slash-command (skill) autocompletion ───────────────────────────────────


def _skill_name_from_md(path, fallback):
    """Frontmatter `name:` of a SKILL.md/command file, else fallback."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(2000)
    except OSError:
        return fallback
    if not head.startswith("---"):
        return fallback
    m = re.search(r"^name:\s*(\S+)\s*$", head, re.M)
    return m.group(1) if m else fallback


def _skill_info_from_md(path, fallback_name):
    """(name, argument_hint, description) from a SKILL.md/command frontmatter."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(2000)
    except OSError:
        return (fallback_name, "", "")
    if not head.startswith("---"):
        return (fallback_name, "", "")
    nm = re.search(r"^name:\s*(\S+)\s*$", head, re.M)
    name = nm.group(1) if nm else fallback_name
    hm = re.search(r'^argument-hint:\s*"?(.+?)"?\s*$', head, re.M)
    hint = hm.group(1).strip() if hm else ""
    dm = re.search(r"^description:\s*>?\s*\n((?:[ \t]+.+\n?)+)", head, re.M)
    if dm:
        desc = " ".join(dm.group(1).split())
    else:
        dm = re.search(r"^description:\s*(.+)$", head, re.M)
        desc = dm.group(1).strip() if dm else ""
    return (name, hint, desc)


def discover_skills(project_dir=None, home_dir=None):
    """
    Names usable after "/" in a prompt: project and user skills
    (.claude/skills/*/SKILL.md) and commands (.claude/commands/*.md), plus
    installed plugin skills/commands as "plugin:name". Sorted, de-duped;
    unreadable locations are skipped.
    """
    project_dir = Path(project_dir or SCRIPT_DIR.parent)
    home_dir = Path(home_dir or Path.home())
    names = set()

    def add_dir(base):
        for md in glob.glob(str(base / "skills" / "*" / "SKILL.md")):
            names.add(_skill_name_from_md(md, Path(md).parent.name))
        for md in glob.glob(str(base / "commands" / "*.md")):
            names.add(_skill_name_from_md(md, Path(md).stem))

    add_dir(project_dir / ".claude")
    add_dir(home_dir / ".claude")

    installed = home_dir / ".claude" / "plugins" / "installed_plugins.json"
    try:
        with open(installed) as f:
            plugins = json.load(f).get("plugins", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        plugins = {}
    for key, entries in plugins.items():
        plugin = key.split("@", 1)[0]
        for entry in entries or []:
            base = Path(entry.get("installPath", ""))
            if not base.is_dir():
                continue
            for md in glob.glob(str(base / "skills" / "*" / "SKILL.md")):
                names.add(f"{plugin}:{Path(md).parent.name}")
            for md in glob.glob(str(base / "commands" / "*.md")):
                names.add(f"{plugin}:{Path(md).stem}")
    return sorted(n for n in names if n)


def discover_skill_hints(project_dir=None, home_dir=None):
    """Like discover_skills but returns {name: (argument_hint, description)}."""
    project_dir = Path(project_dir or SCRIPT_DIR.parent)
    home_dir = Path(home_dir or Path.home())
    result = {}

    def add_dir(base, prefix=""):
        for md in glob.glob(str(base / "skills" / "*" / "SKILL.md")):
            name, hint, desc = _skill_info_from_md(md, Path(md).parent.name)
            result[prefix + name] = (hint, desc)
        for md in glob.glob(str(base / "commands" / "*.md")):
            name, hint, desc = _skill_info_from_md(md, Path(md).stem)
            result[prefix + name] = (hint, desc)

    add_dir(project_dir / ".claude")
    add_dir(home_dir / ".claude")

    installed = home_dir / ".claude" / "plugins" / "installed_plugins.json"
    try:
        with open(installed) as f:
            plugins = json.load(f).get("plugins", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        plugins = {}
    for key, entries in plugins.items():
        plugin = key.split("@", 1)[0]
        for entry in entries or []:
            base = Path(entry.get("installPath", ""))
            if not base.is_dir():
                continue
            add_dir(base, prefix=f"{plugin}:")
    return result


# Claude Code built-in slash commands offered next to skills in the new-job
# editor. name -> (argument_hint, description). Skills with the same name win.
BUILTIN_COMMANDS = {
    "usage": ("", "Show plan usage and rate-limit status"),
    "insights": ("", "Generate a report analysing your Claude Code sessions"),
    "plugins": ("", "Manage Claude Code plugins and marketplaces"),
    "cost": ("", "Show token usage and cost for the session"),
    "context": ("", "Show how much of the context window is used"),
    "mcp": ("", "Manage MCP server connections"),
    "doctor": ("", "Check the health of the Claude Code install"),
    "status": ("", "Show version, model, account and connectivity"),
    "model": ("[model]", "Set the AI model for the session"),
    "memory": ("", "Edit Claude memory files"),
    "compact": ("[instructions]", "Summarise the conversation to free context"),
    "review": ("[PR]", "Review a pull request"),
    "init": ("", "Create a CLAUDE.md for the project"),
}


def slash_token(buf, cur):
    """
    The slash-command being typed, or None. The buffer must start with
    "/" and the cursor must sit inside that first whitespace-free token.
    Returns the token text without the leading "/".
    """
    if not buf.startswith("/"):
        return None
    m = re.match(r"/(\S*)", buf)
    end = m.end()
    if cur < 1 or cur > end:
        return None
    return m.group(1)


def match_skills(skills, query, limit=16):
    """Prefix matches first, then substring matches; case-insensitive."""
    q = query.lower()
    prefix = [s_ for s_ in skills if s_.lower().startswith(q)]
    if q:
        contains = [
            s_ for s_ in skills
            if q in s_.lower() and not s_.lower().startswith(q)
        ]
    else:
        contains = []
    return (prefix + contains)[:limit]


# ── Pure data functions (testable via --render-json) ───────────────────────


def fuzzy_match(query, target):
    """Case-insensitive subsequence match."""
    if not query:
        return True
    q, t = query.lower(), target.lower()
    qi = 0
    for ch in t:
        if qi < len(q) and ch == q[qi]:
            qi += 1
    return qi == len(q)


def fuzzy_rank(query, target):
    """0 = a word of target starts with query, 1 = substring, 2 = subsequence only."""
    if not query:
        return 0
    q, t = query.lower(), target.lower()
    if any(w.startswith(q) for w in t.split()):
        return 0
    return 1 if q in t else 2


def filter_settings_items(sections, query):
    """Settings rows for `query`: every (section, item) in menu order when
    empty, else the fuzzy matches on "section label" ranked best-first."""
    entries = [(name, item) for name, items in sections for item in items]
    if not query.strip():
        return entries
    matched = [
        (e, f"{e[0]} {e[1][0]}") for e in entries
        if fuzzy_match(query, f"{e[0]} {e[1][0]}")
    ]
    matched.sort(key=lambda m: fuzzy_rank(query, m[1]))
    return [e for e, _ in matched]


def parse_search_terms(query):
    """Whitespace-split `query` into (include, exclude) term lists; a term
    written `-foo` excludes `foo`. A bare `-` is ignored so rows do not
    vanish while the user is still typing."""
    include, exclude = [], []
    for tok in query.split():
        if tok.startswith("-"):
            if len(tok) > 1:
                exclude.append(tok[1:])
        else:
            include.append(tok)
    return include, exclude


def search_matches(query, haystack, matcher=fuzzy_match):
    """True when every include term matches `haystack` via `matcher` and no
    exclude term appears in it. Exclusion is always a case-insensitive
    substring test — negating a fuzzy subsequence would wipe out nearly
    every row."""
    include, exclude = parse_search_terms(query)
    hay = haystack.lower()
    if any(term.lower() in hay for term in exclude):
        return False
    return all(matcher(term, haystack) for term in include)


def help_lines(sections, query="", width=None):
    """Flatten help sections into overlay lines; with a query keep only
    the rows whose section, key or description contains every term
    (`-word` excludes) and drop sections left empty."""
    lines = []
    for section, keys in sections:
        rows = [
            (key, desc) for key, desc in keys
            if not query or search_matches(
                query, f"{section} {key} {desc}",
                lambda term, hay: term.lower() in hay.lower(),
            )
        ]
        if not rows:
            continue
        lines.append(("section", section))
        for key, desc in rows:
            pieces = textwrap.wrap(desc, max(10, width - 27)) if width and desc else [desc]
            lines.append(("key", key, pieces[0] if pieces else ""))
            lines.extend(("key", "", piece) for piece in pieces[1:])
        lines.append(("blank",))
    if lines:
        lines.pop()
    return lines


def parse_filter_query(query):
    """
    Split the filter box into `prefix:value` tokens and free text:
    ({"pr": ["none"]}, "review") for "pr:none review". Values are listed
    per prefix so repeated tokens all have to match. A prefix with no
    value yet (mid-typing "pr:") is dropped rather than treated as text.
    """
    tokens = {}
    free = []
    for word in (query or "").split():
        prefix, sep, value = word.partition(":")
        if sep and prefix.lower() in FILTER_TOKEN_PREFIXES:
            if value:
                tokens.setdefault(prefix.lower(), []).append(value)
        else:
            free.append(word)
    return tokens, " ".join(free)


_PR_TOKEN_REPO_RE = re.compile(r"(?:([\w.-]+)/)?([\w.-]+)#(\d+)")
_PR_TOKEN_NUM_RE = re.compile(r"#?(\d+)")


def pr_lookup_by_url(prs_by_kind):
    """{url: pr} across every fetched PR list (first kind wins)."""
    out = {}
    for items in (prs_by_kind or {}).values():
        for p in items or []:
            out.setdefault(p.get("url", ""), p)
    return out


def job_matches_jira_token(value, keys):
    """
    Does a job linked to Jira `keys` satisfy one `jira:` filter value?
    none / any test for links; an exact key matches case-insensitively; a
    bare project (PROJ) matches that project's keys; anything else is a
    substring of any key.
    """
    v = (value or "").strip().lower()
    if v == "none":
        return not keys
    if v == "any":
        return bool(keys)
    if not v:
        return True
    lowered = [k.lower() for k in keys]
    if re.fullmatch(r"[a-z]{2,}-\d+", v):
        return v in lowered
    if not re.search(r"[\d-]", v):
        return any(k.split("-")[0] == v for k in lowered)
    return any(v in k for k in lowered)


def job_matches_pr_token(value, prs, abbrevs, pr_by_url=None):
    """
    Does a job whose linked PRs are `prs` satisfy one `pr:` filter value?
    none / any test for the presence of links; repo#N, owner/repo#N and
    the short label (MF#234) match one PR exactly; #N or N match the
    number in any repo; a bare label (MF) matches its repo; anything else
    is a case-insensitive substring of the url, label or PR title.
    """
    v = (value or "").strip().lower()
    if v == "none":
        return not prs
    if v == "any":
        return bool(prs)
    if not v:
        return True
    if not prs:
        return False
    pr_by_url = pr_by_url or {}
    repo_m = _PR_TOKEN_REPO_RE.fullmatch(v)
    num_m = None if repo_m else _PR_TOKEN_NUM_RE.fullmatch(v)
    # A value that is exactly a repo's short label ("mf") means that repo,
    # never a substring of other urls ("mf" in "mf-core").
    is_abbrev = v in {a.lower() for a in abbrevs.values()}
    for url in prs:
        um = PR_URL_RE.search(url)
        owner, repo, num = (
            (um.group(1).lower(), um.group(2).lower(), int(um.group(3)))
            if um else ("", "", None)
        )
        label = pr_short_label(url, abbrevs).lower()
        if repo_m:
            o, r, n = repo_m.groups()
            if int(n) != num or (o and o != owner):
                continue
            if r == repo or f"{r}#{n}" == label:
                return True
            continue
        if num_m:
            if int(num_m.group(1)) == num:
                return True
            continue
        if v == label or v == label.split("#")[0]:
            return True
        if is_abbrev:
            continue
        title = ((pr_by_url.get(url) or {}).get("title") or "").lower()
        if v in url.lower() or v in label or v in title:
            return True
    return False


GROUP_PICKER_SORTS = ("created", "name")

ACTION_MENU_SORTS = ("menu", "name", "key")

_HOTKEY_MODIFIERS = ("Ctrl-Alt-", "Ctrl-", "Alt-", "Shift-", "S-")


def hotkey_sort_key(key):
    """Order hotkeys by their base key so `g`, `G` and `Ctrl-G` sit together:
    single-character keys first (A→Z, lower before upper, unmodified before
    modified), then named keys (Enter, Space, ←) alphabetically."""
    first = key.split(" / ")[0].strip()
    mods = 0
    base = first
    changed = True
    while changed:
        changed = False
        for m in _HOTKEY_MODIFIERS:
            if base.startswith(m):
                base = base[len(m):]
                mods += 1
                changed = True
    single = len(base) == 1
    return (
        0 if single else 1, base.lower(),
        0 if base.islower() or not single else 1, mods, key,
    )


def sort_action_entries(entries, sort_mode):
    """Actions-menu entries in `sort_mode` order: "menu" = as built,
    "name" = label A→Z (case-insensitive), "key" = by hotkey_sort_key."""
    if sort_mode == "name":
        return sorted(entries, key=lambda e: e[0].lower())
    if sort_mode == "key":
        return sorted(entries, key=lambda e: hotkey_sort_key(e[1]))
    return list(entries)


def filter_sort_groups(groups, query, sort_mode, label_of=None):
    """Groups whose name (or `label_of(group)`) fuzzy-matches `query`
    (fuzzy_match), ordered by sort_mode: "created" = newest first (ISO
    string desc, ties by name), "name" = case-insensitive A→Z (ties by
    created desc)."""
    matches = [
        g for g in groups
        if fuzzy_match(query, label_of(g) if label_of else g["name"])
    ]
    if sort_mode == "name":
        matches.sort(key=lambda g: g.get("created", ""), reverse=True)
        matches.sort(key=lambda g: g["name"].lower())
        return matches
    matches.sort(key=lambda g: g["name"].lower())
    matches.sort(key=lambda g: g.get("created", ""), reverse=True)
    return matches


def format_mem_short(kb):
    """RSS in KB as a compact column value ('42M', '1.2G'); '-' if unknown."""
    if kb is None:
        return "-"
    return _helper.format_mem(kb).strip()


def build_mem_map(jobs):
    """
    {job_id: rss_kb} for jobs with a live worker in the daemon roster
    (or, for Devin sessions, a live lock PID), summing the worker's whole
    process tree (one ps call). Jobs without a worker are omitted.
    """
    roster = _helper.read_roster()
    if not roster and not any(j.get("_pid") for j in jobs):
        return {}
    rss_map, children = _helper._read_process_table()
    mem = {}
    for j in jobs:
        if j.get("backend") == "devin":
            pid = j.get("_pid")
        else:
            pid = roster.get(j["_id"])
        if not pid:
            continue
        kb = _helper.get_tree_rss_kb(pid, rss_map, children)
        if kb is not None:
            mem[j["_id"]] = kb
    return mem


def build_live_map(jobs, prev_cpu=None, cache=None, on_states=None):
    """(mem_map, activity_map, cpu_sample); a patched build_mem_map wins for mem.

    on_states(mem, activity) fires before the slow run-map parse so the UI can
    show live states early.
    """
    activity, cpu_sample, _mem = _helper.build_activity_map(
        jobs, prev_cpu=prev_cpu, cache=cache
    )
    mem = build_mem_map(jobs)
    if on_states is not None:
        # copies: run_secs stamping below must not mutate what the UI thread holds
        on_states(mem, {jid: dict(a) for jid, a in activity.items()})
    for jid, secs in _helper.build_run_map(jobs, activity, cache=cache).items():
        if jid in activity:
            activity[jid]["run_secs"] = secs
    return mem, activity, cpu_sample


def _activity_view(activity_map):
    """What the rows show from live activity; equal views need no rebuild."""
    return {
        jid: (a["level"], a["bg_active"], _helper.format_age_fine(a["last_output"]),
              _helper.format_duration_short(a.get("run_secs")))
        for jid, a in (activity_map or {}).items()
    }


def enrich_job(job, sidecar, pin_set, current_set=None, active_set=None,
               mem_map=None, pr_links=None, pr_abbrevs=None, pr_sources=None,
               pr_min="any", activity_map=None, pr_by_url=None, jira_keys=None):
    """Add computed display fields to a raw job dict."""
    if current_set is None:
        current_set = set()
    if active_set is None:
        active_set = set()
    if mem_map is None:
        mem_map = {}
    jid = job["_id"]
    activity = (activity_map or {}).get(jid)
    last_output = activity["last_output"] if activity else None
    run_secs = activity.get("run_secs") if activity else None
    meta = sidecar.get(jid, {})
    name = _helper.display_name(job, meta) or "(unnamed)"
    backend = job.get("backend", "claude")
    cat = _helper.job_category(job, meta)
    job_sources = (pr_sources or {}).get(jid, {})
    prs = pr_links_at_least(
        (pr_links or {}).get(jid, []), job_sources, pr_min
    )
    return {
        "id": jid,
        "name": name,
        "full_name": full_job_name(job, name),
        "intent": job.get("intent") or "",
        "state": _helper.effective_state(job, activity),
        "raw_state": job.get("state", "?"),
        "activity": activity["level"] if activity else "",
        "bg_active": activity["bg_active"] if activity else 0,
        "last_output": last_output,
        "alive": activity["alive"] if activity else None,
        "created": job.get("createdAt", ""),
        "updated": job.get("updatedAt", ""),
        "date_display": _helper.format_date(job.get("createdAt", "")),
        "age": (
            _helper.format_age_fine(last_output or job.get("updatedAt"))
            if activity else _helper.format_age(job.get("updatedAt", ""))
        ),
        "run_secs": run_secs,
        "run": _helper.format_duration_short(run_secs),
        "mem_kb": mem_map.get(jid),
        "mem": format_mem_short(mem_map.get(jid)),
        "category": cat,
        "active": jid in active_set,
        "current": jid in current_set,
        "grouped": False,
        "group_active": False,
        "group_current": False,
        "group_pinned": False,
        "group_name": "",
        "pinned": jid in pin_set,
        "done": bool(meta.get("done")),
        "template": job.get("template", ""),
        "tags": meta.get("tags", []),
        "session_id": job.get("sessionId", ""),
        "cwd": job.get("cwd", ""),
        "backend": backend,
        "pid": job.get("_pid") or (activity.get("pid") if activity else None),
        "paused": bool(activity and activity.get("paused")),
        "prs": prs,
        "prs_text": format_job_prs(
            prs, pr_abbrevs or {}, job_sources, pr_by_url=pr_by_url
        ),
        "pr_sources": job_sources,
        "jira_keys": list((jira_keys or {}).get(jid, [])),
    }


def sorted_enriched_jobs(
    jobs, sidecar, pin_set, sort_key, filter_query, current_set, active_set, mem_map,
    groups, group_mode, pr_links, pr_abbrevs, pr_sources, pr_min,
    activity_map, pr_by_url, jira_keys, manual_order=None, cluster_groups=True,
):
    """Enrich, filter, flag group tiers and sort: the job order the row
    builders then fold into chains and groups."""
    enriched = [
        enrich_job(j, sidecar, pin_set, current_set, active_set, mem_map,
                   pr_links, pr_abbrevs, pr_sources, pr_min, activity_map,
                   pr_by_url, jira_keys)
        for j in jobs
    ]

    if filter_query:
        tokens, free_text = parse_filter_query(filter_query)
        pr_values = tokens.get("pr", [])
        jira_values = tokens.get("jira", [])
        enriched = [
            e for e in enriched
            if all(
                job_matches_pr_token(v, e["prs"], pr_abbrevs or {}, pr_by_url)
                for v in pr_values
            )
            and all(job_matches_jira_token(v, e["jira_keys"]) for v in jira_values)
            and search_matches(
                free_text,
                f"{e['name']} {e['category']} {e['state']} "
                f"{e['raw_state']} {e['prs_text']} {' '.join(e['jira_keys'])}"
            )
        ]

    group_by_id = {g["id"]: g for g in groups or []}
    for g in groups or []:
        member_ids = set(g["jobs"])
        top = group_by_id.get(g.get("parent")) or g
        members = [e for e in enriched if e["id"] in member_ids]
        has_active = top.get("active") or any(e["active"] for e in members)
        for e in members:
            e["grouped"] = cluster_groups and group_mode != "state"
            if not e["group_name"]:
                e["group_name"] = g["name"]
            if has_active:
                e["group_active"] = True
            if top.get("current"):
                e["group_current"] = True
            if top.get("pinned"):
                e["group_pinned"] = True

    enriched = _propagate_chain_tiers(enriched)
    return _sort_enriched(enriched, sort_key, manual_order)


def prepare_rows(
    jobs, sidecar, pin_set,
    sort_key="date", group_mode="none",
    filter_query="", expanded_chains=None,
    current_set=None, active_set=None, mem_map=None,
    groups=None, expanded_groups=None,
    pr_links=None, pr_abbrevs=None, pr_sources=None, pr_min="any",
    expanded_job_prs=None, pr_titles=None, activity_map=None,
    collapsed_pr_groups=None, collapsed_sections=None, pr_by_url=None,
    jira_keys=None, cluster_groups=True, manual_order=None, name_display="name",
    queue=None,
):
    """Build display rows from raw job data."""
    folded_groups = groups if cluster_groups else None
    if expanded_chains is None:
        expanded_chains = set()
    if expanded_groups is None:
        expanded_groups = set()
    if current_set is None:
        current_set = set()
    if active_set is None:
        active_set = set()
    hoist = sort_key != "manual"

    enriched = sorted_enriched_jobs(
        jobs, sidecar, pin_set, sort_key, filter_query, current_set, active_set,
        mem_map, groups, group_mode, pr_links, pr_abbrevs, pr_sources, pr_min,
        activity_map, pr_by_url, jira_keys, manual_order, cluster_groups,
    )

    if group_mode == "chain":
        rows = _build_chain_rows(
            enriched, expanded_chains, folded_groups, expanded_groups,
            hoist_attention=hoist,
        )
    elif group_mode == "pr":
        rows = _build_pr_group_rows(
            enriched, collapsed_pr_groups or set(), folded_groups,
            expanded_groups,
            pr_abbrevs or {}, pr_by_url=pr_by_url,
            expanded_chains=expanded_chains, hoist_attention=hoist,
        )
    elif group_mode in ("category", "date", "state"):
        rows = _build_grouped_rows(
            enriched, group_mode, folded_groups, expanded_groups,
            collapsed_sections or set(),
            expanded_chains=expanded_chains, hoist_attention=hoist,
        )
    else:
        rows = _build_none_rows(
            enriched, expanded_chains, folded_groups, expanded_groups,
            hoist_attention=hoist,
        )
    rows = attach_job_pr_rows(
        rows, expanded_job_prs or (), pr_titles, pr_by_url, pr_abbrevs
    )
    return apply_name_display(
        attach_queued_rows(rows, queue, {j["_id"] for j in jobs}), name_display
    )


def job_pr_row(parent, url, title="", pr=None, abbrevs=None):
    m = PR_URL_RE.search(url)
    repo, number = (m.group(2), m.group(3)) if m else ("", "")
    source = parent.get("pr_sources", {}).get(url, "manual")
    if abbrevs is None:
        name = f"{repo}#{number}{PR_LINK_GLYPH.get(source, '')}"
    else:
        name = pr_short_label(url, abbrevs, source, pr)
    checks = pr_checks_text(pr) if pr and pr_checks_tone(pr) != "none" else ""
    return {
        "kind": ROW_JOB_PR, "id": f"jobpr:{parent['id']}:{url}",
        "job_id": parent["id"], "url": url, "repo": repo, "number": number,
        "title": title, "checks": checks,
        "source": source,
        "name": name, "selectable": True,
        "indent": parent.get("indent", 0), "state": "", "date_display": "",
        "age": "", "run": "", "mem": "", "category": "", "pinned": False,
        "current": False,
    }


def attach_job_pr_rows(rows, expanded_job_prs, pr_titles=None, pr_by_url=None,
                       abbrevs=None):
    pr_titles = pr_titles or {}
    pr_by_url = pr_by_url or {}
    out = []
    for row in rows:
        out.append(row)
        if row["kind"] not in JOB_ROW_KINDS:
            continue
        row["prs_expanded"] = bool(row.get("prs")) and row["id"] in expanded_job_prs
        if row["prs_expanded"]:
            out.extend(
                job_pr_row(
                    row, url,
                    (pr_by_url.get(url) or {}).get("title")
                    or pr_titles.get(url, ""),
                    pr_by_url.get(url), abbrevs,
                )
                for url in row["prs"]
            )
    return out


def _queued_model_text(row):
    """'<model> <effort>' for a queued row's pinned override, '' when none."""
    parts = []
    if row.get("model"):
        parts.append(model_display_name(row["model"]))
    if row.get("effort"):
        parts.append(row["effort"])
    return " ".join(parts)


def queued_row(entry, parent=None, indent=0, orphan=False):
    cat = entry.get("category") or ""
    name = f"[{cat}] {entry.get('name', '')}" if cat else entry.get("name", "")
    error = entry.get("error") or ""
    paused = bool(entry.get("paused"))
    after = _helper.entry_parents(entry)
    if parent is not None:
        indent = (parent.get("indent") or 0) + 1
    return {
        "kind": ROW_QUEUED, "id": f"queued:{entry['id']}", "qid": entry["id"],
        "after": after, "after_primary": after[0], "paused": paused,
        "backend": entry.get("backend", "claude"),
        "category": cat, "name": name, "full_name": name,
        "prompt": entry["prompt"], "error": error, "orphan": orphan,
        "model": entry.get("model") or "", "effort": entry.get("effort") or "",
        "selectable": True, "indent": indent,
        "state": "failed" if error else "paused" if paused else "queued",
        "date_display": "",
        "age": "", "run": "", "mem": "", "pinned": False, "current": False,
        "group_name": "", "prs": [],
    }


def attach_queued_rows(rows, queue, known_ids=()):
    """Put each queued row under the job it waits on (after that job's PR
    rows).  Queues are flat: every queued entry in a chain sits at the same
    indent level (one deeper than the root job), rendered sequentially.
    Entries whose parent was never emitted are appended as orphans, unless
    the parent is a loaded job that is just hidden (collapsed chain, filter)."""
    if not queue:
        return rows
    by_after = {}
    for entry in queue:
        by_after.setdefault(entry["after"][0], []).append(entry)
    seen = set()
    out = []

    def emit_flat(root_parent, entries, orphan=False):
        """Emit all queued entries under *root_parent* at the same indent."""
        pending = list(entries)
        while pending:
            entry = pending.pop(0)
            if entry["id"] in seen:
                continue
            seen.add(entry["id"])
            row = queued_row(entry, root_parent, orphan=orphan)
            out.append(row)
            pending.extend(by_after.get(row["id"], []))

    i = 0
    while i < len(rows):
        row = rows[i]
        out.append(row)
        i += 1
        if row["kind"] not in JOB_ROW_KINDS:
            continue
        while (i < len(rows) and rows[i]["kind"] == ROW_JOB_PR
               and rows[i].get("job_id") == row["id"]):
            out.append(rows[i])
            i += 1
        emit_flat(row, by_after.get(row["id"], []))
    queued_ids = {e["id"] for e in queue}
    for entry in queue:
        after = entry["after"][0]
        if entry["id"] in seen or after in known_ids:
            continue
        if after.startswith("queued:") and after[len("queued:"):] in queued_ids:
            continue
        seen.add(entry["id"])
        row = queued_row(entry, orphan=True)
        out.append(row)
        emit_flat(row, by_after.get(row["id"], []), orphan=True)
    return out


def _make_separator():
    return {
        "kind": ROW_SEPARATOR,
        "id": "",
        "name": "",
        "state": "",
        "date_display": "",
        "age": "",
        "run": "",
        "mem": "",
        "category": "",
        "current": False,
        "pinned": False,
        "selectable": False,
        "indent": 0,
    }


def _insert_tier_separators(rows):
    """
    Insert thin separator lines between current/pinned/regular tiers.
    Indented rows - chain steps, group members, chains nested in a group -
    are left alone: they never split from their header or trigger a
    separator.
    """
    if not rows:
        return rows
    result = []
    prev_tier = None
    for row in rows:
        if row["kind"] == ROW_SEPARATOR:
            continue
        if row["kind"] in (ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER) or row.get("indent"):
            result.append(row)
            continue
        if row.get("active"):
            tier = "active"
        elif row.get("current"):
            tier = "current"
        elif row.get("pinned"):
            tier = "pinned"
        else:
            tier = "regular"
        if prev_tier is not None and tier != prev_tier:
            result.append(_make_separator())
        result.append(row)
        prev_tier = tier
    return result


def _propagate_chain_tiers(enriched):
    """
    Put every step of a chain on the same importance tier: if any step is
    pinned (or marked current), all of them are. A job that starts into a
    chain that is already pinned - or hoisted to the top with `c` - joins
    it there instead of landing in the regular tier, so sorting can never
    split a chain across sections. Mutates and returns `enriched`.
    """
    match_chain = _helper.match_chain
    by_chain = {}
    for e in enriched:
        m = match_chain(e["name"])
        if m:
            by_chain.setdefault(m.group(1).strip(), []).append(e)

    for steps in by_chain.values():
        for key in (
            "pinned", "current", "active", "grouped",
            "group_current", "group_pinned", "group_active",
        ):
            if any(s.get(key) for s in steps):
                for s in steps:
                    s[key] = True
    return enriched


def _tier(e):
    if e.get("grouped"):
        return (
            3 if e.get("group_active")
            else 2 if e.get("group_current")
            else 1 if e.get("group_pinned") else 0
        )
    return 3 if e["active"] else 2 if e["current"] else 1 if e["pinned"] else 0


def _recency(e):
    """Epoch of the newest output, falling back to the state file's updatedAt."""
    if e.get("last_output"):
        return e["last_output"]
    return _helper._iso_to_epoch(e.get("updated")) or 0


def _sort_enriched(items, sort_key, manual_order=None):
    """Sort enriched jobs; current > pinned > unpinned. Within a tier the
    date/age/mem sorts put blocked, then working, then idle jobs first."""
    def by_attention(ordered):
        return sorted(
            ordered, key=lambda e: (-_tier(e), attention_rank(e["state"]))
        )

    if sort_key == "date":
        return by_attention(
            sorted(items, key=lambda e: e["created"], reverse=True)
        )
    if sort_key == "name":
        return sorted(
            items, key=lambda e: (-_tier(e), e["name"].lower())
        )
    if sort_key == "category":
        return sorted(
            items, key=lambda e: (-_tier(e), e["category"].lower())
        )
    if sort_key == "state":
        return sorted(
            items, key=lambda e: (-_tier(e), state_rank(e["state"]))
        )
    if sort_key == "age":
        return by_attention(sorted(items, key=_recency, reverse=True))
    if sort_key == "run":
        return by_attention(
            sorted(items, key=lambda e: e.get("run_secs") or 0, reverse=True)
        )
    if sort_key == "mem":
        return by_attention(
            sorted(items, key=lambda e: e.get("mem_kb") or 0, reverse=True)
        )
    if sort_key == "prs":
        # Stable second pass so ties (same first PR, or no PR) stay newest-first.
        by_date = sorted(items, key=lambda e: e["created"], reverse=True)
        return sorted(by_date, key=_prs_sort_key)
    if sort_key == "manual":
        # unlisted (new) jobs rank -1: top of their tier, newest first
        rank = {jid: i for i, jid in enumerate(manual_order or [])}
        by_date = sorted(items, key=lambda e: e["created"], reverse=True)
        return sorted(by_date, key=lambda e: (-_tier(e), rank.get(e["id"], -1)))
    if sort_key == "group":
        by_date = sorted(items, key=lambda e: e["created"], reverse=True)
        return sorted(by_date, key=lambda e: (
            -_tier(e), 0 if e.get("group_name") else 1, (e.get("group_name") or "").lower()
        ))
    return items


def _first_pr_repo_number(prs):
    """(repo, number) of a job's first linked PR; unparseable urls sort by text."""
    if not prs:
        return ("", 0)
    m = PR_URL_RE.search(prs[0])
    if not m:
        return (prs[0].lower(), 0)
    return (m.group(2).lower(), int(m.group(3)))


def _prs_sort_key(e):
    repo, number = _first_pr_repo_number(e.get("prs") or [])
    return (-_tier(e), 0 if e.get("prs") else 1, repo, number)


def _make_job_row(e, kind=ROW_JOB, indent=0):
    return {
        "kind": kind,
        "id": e["id"],
        "name": e["name"],
        "full_name": e.get("full_name") or e["name"],
        "intent": e.get("intent", ""),
        "state": e["state"],
        "raw_state": e.get("raw_state", e["state"]),
        "activity": e.get("activity", ""),
        "bg_active": e.get("bg_active", 0),
        "last_output": e.get("last_output"),
        "date_display": e["date_display"],
        "age": e["age"],
        "run": e.get("run", "-"),
        "run_secs": e.get("run_secs"),
        "mem": e.get("mem", "-"),
        "mem_kb": e.get("mem_kb"),
        "category": e["category"],
        "active": e.get("active", False),
        "current": e.get("current", False),
        "group_name": e.get("group_name", ""),
        "pinned": e["pinned"],
        "done": e.get("done", False),
        "selectable": True,
        "indent": indent,
        "tags": e.get("tags", []),
        "session_id": e.get("session_id", ""),
        "cwd": e.get("cwd", ""),
        "backend": e.get("backend", "claude"),
        "pid": e.get("pid"),
        "alive": e.get("alive"),
        "paused": e.get("paused", False),
        "updated": e.get("updated", ""),
        "prs": e.get("prs", []),
        "prs_text": e.get("prs_text", ""),
        "pr_sources": e.get("pr_sources", {}),
    }


def _cluster_chains(enriched):
    """
    Split enriched jobs into chain clusters (keyed by chain name, steps
    sorted by step number) and a standalone list, preserving `enriched`'s
    relative order in both.
    """
    match_chain = _helper.match_chain
    clusters = OrderedDict()
    standalone = []

    for e in enriched:
        m = match_chain(e["name"])
        if m:
            chain_name = m.group(1).strip()
            step_num = int(m.group(2))
            total = int(m.group(3))
            clusters.setdefault(chain_name, {
                "name": chain_name, "steps": [], "total": total,
            })
            clusters[chain_name]["steps"].append(
                {**e, "_step_num": step_num}
            )
            clusters[chain_name]["total"] = max(
                clusters[chain_name]["total"], total
            )
        else:
            standalone.append(e)

    for cl in clusters.values():
        cl["steps"].sort(key=lambda s: s["_step_num"])

    return clusters, standalone


def _chain_header_row(cname, cl, expanded_chains):
    counts = Counter(s["state"] for s in cl["steps"])
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    dates = [s["created"] for s in cl["steps"] if s["created"]]
    updates = [s["updated"] for s in cl["steps"] if s["updated"]]
    expanded = cname in expanded_chains

    return {
        "kind": ROW_CHAIN_HEADER,
        "id": f"chain:{cname}",
        "name": cname,
        "state": summary,
        "date_display": _helper.format_date(min(dates)) if dates else "",
        "age": _helper.format_age(max(updates)) if updates else "",
        "run": _helper.format_duration_short(
            sum(s["run_secs"] for s in cl["steps"] if s.get("run_secs")) or None
        ),
        "mem": format_mem_short(
            sum(s["mem_kb"] for s in cl["steps"] if s.get("mem_kb"))
            or None
        ),
        "category": cl["steps"][0]["category"] if cl["steps"] else "",
        "active": any(s.get("active") for s in cl["steps"]),
        "current": any(s.get("current") for s in cl["steps"]),
        "pinned": any(s["pinned"] for s in cl["steps"]),
        "done": bool(cl["steps"]) and all(s.get("done") for s in cl["steps"]),
        "all_done": all(s["state"] in TERMINAL_STATES for s in cl["steps"]),
        "selectable": True,
        "indent": 0,
        "expanded": expanded,
        "step_count": len(cl["steps"]),
        "total": cl["total"],
        "summary": summary,
        "step_ids": [s["id"] for s in cl["steps"]],
    }


def _chain_header_text(row):
    """
    Chain header descriptor text, flagging hidden steps when collapsed.
    Complete chains (every step in a terminal state) get a ✅ right after
    the chain glyph, before the name.
    """
    check = "✅ " if row.get("all_done") else ""
    text = (
        f"{check}{row['name']} "
        f"({row['step_count']}/{row['total']} steps: "
        f"{row['summary']})"
    )
    if not row.get("expanded"):
        n = row["step_count"]
        text += f" — {n} step{'s' if n != 1 else ''} hidden"
    return text


def rename_chain_step(name, new_chain):
    """
    Rewrite the chain-title part of a step name, keeping the step marker
    and the rest: "Old [2/5] Step 2: x" -> "New [2/5] Step 2: x". A name
    that isn't a chain step comes back unchanged.
    """
    m = _helper.match_chain(name)
    if not m:
        return name
    return new_chain + name[m.end(1):]


def _member_rows(members, expanded_chains, children=(), expanded_groups=(), indent=1):
    """Rows under an expanded group header: plain members at `indent`; a
    chain's steps stay together under a nested chain header (at `indent`,
    steps one deeper when that chain is expanded), placed where the chain's
    first-sorted step fell. A child group's header lands where its first
    member fell, followed by its own rows."""
    child_of = {}
    for c, cids in children:
        for i in cids:
            child_of[i] = (c, cids)
    direct = [m for m in members if m["id"] not in child_of]
    clusters, _ = _cluster_chains(direct)
    emitted = set()
    emitted_children = set()
    rows = []
    for m in members:
        if m["id"] in child_of:
            c, cids = child_of[m["id"]]
            if c["id"] in emitted_children:
                continue
            emitted_children.add(c["id"])
            child_header = _jobgroup_header_row(
                c, [x for x in members if x["id"] in cids],
                expanded_groups, expanded_chains, indent=indent,
            )
            rows.extend(_jobgroup_rows(child_header))
            continue
        match = _helper.match_chain(m["name"])
        if not match:
            rows.append(_make_job_row(m, kind=ROW_JOBGROUP_MEMBER, indent=indent))
            continue
        cname = match.group(1).strip()
        if cname in emitted:
            continue
        emitted.add(cname)
        header = _chain_header_row(cname, clusters[cname], expanded_chains)
        header["indent"] = indent
        rows.append(header)
        if header["expanded"]:
            rows.extend(
                _make_job_row(s, kind=ROW_CHAIN_STEP, indent=indent + 1)
                for s in clusters[cname]["steps"]
            )
    return rows


def _jobgroup_header_row(group, members, expanded_groups, expanded_chains=(),
                         children=(), indent=0):
    counts = Counter(m["state"] for m in members)
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    updates = [m["updated"] for m in members if m["updated"]]
    created = group.get("created", "")
    expanded = group["id"] in expanded_groups

    return {
        "kind": ROW_JOBGROUP_HEADER,
        "id": f"jobgroup:{group['id']}",
        "group_id": group["id"],
        "name": group["name"],
        "state": summary,
        "date_display": _helper.format_date(created) if created else "",
        "age": _helper.format_age(max(updates)) if updates else "",
        "run": _helper.format_duration_short(
            sum(m["run_secs"] for m in members if m.get("run_secs")) or None
        ),
        "mem": format_mem_short(
            sum(m["mem_kb"] for m in members if m.get("mem_kb")) or None
        ),
        "category": "",
        "active": bool(group.get("active")) or any(m.get("active") for m in members),
        "current": bool(group.get("current")),
        "pinned": bool(group.get("pinned")),
        "done": bool(members) and all(m.get("done") for m in members),
        "all_done": all(m["state"] in TERMINAL_STATES for m in members),
        "selectable": True,
        "indent": indent,
        "parent_id": group.get("parent") or "",
        "child_ids": [c["id"] for c, _ in children],
        "expanded": expanded,
        "member_count": len(members),
        "member_ids": [m["id"] for m in members],
        "summary": summary,
        "created": created,
        "member_rows": (
            _member_rows(members, expanded_chains, children, expanded_groups, indent + 1)
            if expanded else []
        ),
    }


def _jobgroup_header_text(row):
    check = "✅ " if row.get("all_done") else ""
    n = row["member_count"]
    if row.get("pr_url"):
        text = f"{check}{row['name']}  [{n} job{'s' if n != 1 else ''}]"
    else:
        text = f"{check}{row['name']} ({n} job{'s' if n != 1 else ''}: {row['summary']})"
    if not row.get("expanded"):
        text += f" — {n} hidden"
    return text


def _member_tier(e):
    """A member's own tier; group_current hoists the header, not its members."""
    return 3 if e["active"] else 2 if e["current"] else 1 if e["pinned"] else 0


def _group_flag_tier(rec):
    return (
        3 if rec.get("active")
        else 2 if rec.get("current")
        else 1 if rec.get("pinned") else 0
    )


def _hoist_attention_members(members, subgroup_tier=None):
    """Within each tier (current > pinned > rest), members needing attention
    come first: blocked, working, idle, open, then the rest. A member of a
    flagged subgroup sorts at the subgroup's tier when that is higher, so the
    child header (placed at its first member) hoists with it."""
    subgroup_tier = subgroup_tier or {}
    return sorted(
        members,
        key=lambda e: (
            -max(_member_tier(e), subgroup_tier.get(e["id"], 0)),
            attention_rank(e["state"]),
        ),
    )


def _fold_jobgroups(enriched, groups, expanded_groups, expanded_chains=(),
                    hoist_attention=True):
    """
    Return (ungrouped_enriched, header_at) where header_at maps the id of
    each group's first (highest-sorted) member present in `enriched` to the
    group's header row, with its member rows attached under "member_rows".
    A job listed in several groups belongs to the first one only; a chain
    belongs wholly to the first group holding any of its steps.
    """
    chain_of = {}
    by_chain = {}
    for e in enriched:
        m = _helper.match_chain(e["name"])
        if m:
            cname = m.group(1).strip()
            chain_of[e["id"]] = cname
            by_chain.setdefault(cname, []).append(e["id"])

    claimed = set()
    owned = []
    for g in groups or []:
        ids = set()
        for j in g["jobs"]:
            if j in claimed:
                continue
            ids.add(j)
            ids.update(by_chain.get(chain_of.get(j), ()))
        ids -= claimed
        claimed |= ids
        owned.append((g, ids))

    present = {e["id"] for e in enriched}
    group_ids = {g["id"] for g, _ in owned}
    children = {}
    for g, ids in owned:
        parent = g.get("parent")
        if parent and parent in group_ids and parent != g["id"]:
            children.setdefault(parent, []).append((g, ids))

    header_at = {}
    grouped_ids = set()
    for g, ids in owned:
        parent = g.get("parent")
        if parent and parent in group_ids and parent != g["id"]:
            continue
        kids = [
            (c, cids & present) for c, cids in children.get(g["id"], [])
            if cids & present
        ]
        all_ids = set(ids)
        for _, cids in kids:
            all_ids |= cids
        members = [e for e in enriched if e["id"] in all_ids]
        if not members:
            continue
        grouped_ids.update(all_ids)
        first_id = members[0]["id"]
        if hoist_attention:
            subgroup_tier = {
                jid: _group_flag_tier(c) for c, cids in kids for jid in cids
            }
            members = _hoist_attention_members(members, subgroup_tier)
        header_at[first_id] = _jobgroup_header_row(
            g, members, expanded_groups, expanded_chains, children=kids,
        )
    ungrouped = [e for e in enriched if e["id"] not in grouped_ids]
    return ungrouped, header_at


def _jobgroup_rows(header):
    """Header followed by its member rows; detaches member_rows from the header."""
    members = header.pop("member_rows")
    return [header, *members]


def _build_chain_rows(enriched, expanded_chains, groups=None, expanded_groups=None,
                      hoist_attention=True):
    enriched, header_at = _fold_jobgroups(
        enriched, groups, expanded_groups or set(), expanded_chains,
        hoist_attention,
    )
    clusters, standalone = _cluster_chains(enriched)

    rows = []
    for header in header_at.values():
        rows.extend(_jobgroup_rows(header))
    for cname, cl in clusters.items():
        header = _chain_header_row(cname, cl, expanded_chains)
        rows.append(header)
        if header["expanded"]:
            for step in cl["steps"]:
                rows.append(_make_job_row(
                    step, kind=ROW_CHAIN_STEP, indent=1
                ))

    for e in standalone:
        rows.append(_make_job_row(e))
    return rows


def _build_none_rows(enriched, expanded_chains, groups=None, expanded_groups=None,
                     hoist_attention=True):
    """
    Default ("none" grouping) rows: preserves the sorted job order, but
    collapses each chain's steps into a single accordion header shown at
    the position of that chain's first (highest-sorted) step. Job groups
    fold the same way, ahead of chain clustering.
    """
    ungrouped, header_at = _fold_jobgroups(
        enriched, groups, expanded_groups or set(), expanded_chains,
        hoist_attention,
    )
    clusters, _ = _cluster_chains(ungrouped)
    ungrouped_ids = {e["id"] for e in ungrouped}
    match_chain = _helper.match_chain
    emitted = set()

    rows = []
    for e in enriched:
        if e["id"] in header_at:
            rows.extend(_jobgroup_rows(header_at[e["id"]]))
            continue
        if e["id"] not in ungrouped_ids:
            continue
        m = match_chain(e["name"])
        if not m:
            rows.append(_make_job_row(e))
            continue
        cname = m.group(1).strip()
        if cname in emitted:
            continue
        emitted.add(cname)
        cl = clusters[cname]
        header = _chain_header_row(cname, cl, expanded_chains)
        rows.append(header)
        if header["expanded"]:
            for step in cl["steps"]:
                rows.append(_make_job_row(
                    step, kind=ROW_CHAIN_STEP, indent=1
                ))

    return _insert_tier_separators(rows)


def find_transcript(session_id):
    """Locate a session's transcript JSONL under ~/.claude/projects/."""
    if not session_id:
        return None
    matches = glob.glob(os.path.expanduser(
        f"~/.claude/projects/*/{session_id}.jsonl"
    ))
    return matches[0] if matches else None


def parse_transcript(path):
    """
    Parse a session transcript JSONL into display segments.

    Returns a list of (kind, text) tuples where kind is:
    - "user" / "assistant" — message text blocks;
    - "tool" — a one-line tool-call summary (name + first-line hint).
    Tool results, thinking blocks, meta records, and unparseable lines
    are skipped.
    """
    segments = []
    try:
        with open(path) as f:
            for raw in f:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    rec = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if rec.get("isMeta"):
                    continue
                rtype = rec.get("type")
                content = (rec.get("message") or {}).get("content")
                if rtype == "user":
                    texts = []
                    if isinstance(content, str):
                        texts = [content]
                    elif isinstance(content, list):
                        texts = [
                            b.get("text") or "" for b in content
                            if isinstance(b, dict) and b.get("type") == "text"
                        ]
                    for text in texts:
                        text = text.strip()
                        if not text:
                            continue
                        # Slash-command records: condense to a dim one-liner;
                        # drop their captured stdout entirely.
                        if text.startswith("<command-name>"):
                            cmd = text.split("</command-name>")[0]
                            cmd = cmd.replace("<command-name>", "").strip()
                            segments.append(("tool", f"⚙ {cmd}"))
                        elif text.startswith("<local-command-stdout>"):
                            continue
                        else:
                            segments.append(("user", text))
                elif rtype == "assistant" and isinstance(content, list):
                    for block in content:
                        if not isinstance(block, dict):
                            continue
                        btype = block.get("type")
                        if btype == "text":
                            if (block.get("text") or "").strip():
                                segments.append(
                                    ("assistant", block["text"].strip())
                                )
                        elif btype == "tool_use":
                            inp = block.get("input") or {}
                            hint = str(
                                inp.get("description")
                                or inp.get("command")
                                or inp.get("file_path")
                                or inp.get("prompt")
                                or ""
                            ).split("\n")[0][:80]
                            segments.append((
                                "tool",
                                f"⚙ {block.get('name', '?')}  {hint}".rstrip()
                            ))
    except OSError:
        return []
    return segments


def wrap_transcript(segments, width):
    """
    Flatten parsed segments into (text, style) lines wrapped to width.
    Styles: user_hdr, asst_hdr, tool, body.
    """
    lines = []
    wrap_w = max(20, width - 4)
    for kind, text in segments:
        if kind == "tool":
            lines.append(("  " + text[:wrap_w], "tool"))
            continue
        lines.append((
            "❯ You" if kind == "user" else "● Claude",
            "user_hdr" if kind == "user" else "asst_hdr",
        ))
        for para in text.split("\n"):
            if not para.strip():
                lines.append(("", "body"))
                continue
            for seg in textwrap.wrap(para, wrap_w) or [""]:
                lines.append(("  " + seg, "body"))
        lines.append(("", "body"))
    return lines


def _file_stamp(path):
    """(mtime, size) change stamp for a file, or None if unreadable."""
    if not path:
        return None
    try:
        st = os.stat(path)
        return (st.st_mtime, st.st_size)
    except OSError:
        return None


def _build_grouped_rows(enriched, group_mode, groups=None, expanded_groups=None,
                        collapsed_sections=None, expanded_chains=(),
                        hoist_attention=True):
    collapsed_sections = collapsed_sections or set()
    if group_mode == "category":
        key_fn = lambda e: e["category"] or "(uncategorized)"
    elif group_mode == "date":
        key_fn = lambda e: _helper.format_day(e["created"]) or NO_DATE_SECTION
    else:
        key_fn = lambda e: state_section(e["state"])

    # status view lists jobs by their own state; a collection header would hide mixed states
    if group_mode == "state":
        ungrouped, header_at = enriched, {}
    else:
        ungrouped, header_at = _fold_jobgroups(
            enriched, groups, expanded_groups or set(), expanded_chains,
            hoist_attention,
        )
    ungrouped_ids = {e["id"] for e in ungrouped}

    sections = OrderedDict()
    for e in enriched:
        if e["id"] in header_at:
            header = header_at[e["id"]]
            section = sections.setdefault(key_fn(e), {"rows": [], "count": 0})
            section["count"] += header["member_count"]
            section["rows"].extend(_jobgroup_rows(header))
        elif e["id"] in ungrouped_ids:
            section = sections.setdefault(key_fn(e), {"rows": [], "count": 0})
            section["count"] += 1
            section["rows"].append(_make_job_row(e))

    if group_mode == "state":
        sections = OrderedDict(
            sorted(sections.items(), key=lambda kv: state_rank(kv[0]))
        )

    rows = []
    for gname, section in sections.items():
        gid = f"{group_mode}:{gname}"
        expanded = gid not in collapsed_sections
        rows.append(_section_header_row(
            gname, section["count"], group_id=gid, expanded=expanded,
        ))
        if expanded:
            rows.extend(section["rows"])
    return rows


def _section_header_row(gname, count, group_id=None, expanded=True):
    """Section divider used by the category/date/state groupings and the
    "No PR" tail of the pr grouping. The category/date/state headers (those
    given a group_id) are selectable and fold via Enter/→/e/←/click/E; the
    "No PR" header is neither selectable nor foldable."""
    collapsible = group_id is not None
    row = {
        "kind": ROW_GROUP_HEADER,
        "id": f"group:{gname}",
        "name": f"── {gname} ({count}) ──",
        "state": "", "date_display": "", "age": "", "run": "", "mem": "",
        "category": "", "pinned": False,
        "selectable": collapsible, "indent": 0,
        "collapsible": collapsible,
    }
    if collapsible:
        row["group_id"] = group_id
        row["expanded"] = expanded
    return row


def _group_header_name(row):
    """Section header text, with a fold arrow when the header is collapsible."""
    if not row.get("collapsible"):
        return row["name"]
    arrow = "▾" if row.get("expanded") else "▸"
    return f"{arrow} {row['name']}"


def pr_group_label(url, abbrevs, pr_by_url=None):
    """`MF#234  <title>` when the PR is in the fetched lists, else `MF#234`."""
    pr = (pr_by_url or {}).get(url) or {}
    label = pr_short_label(url, abbrevs, state=pr)
    title = pr.get("title") or ""
    return f"{label}  {title}" if title else label


def _build_pr_group_rows(enriched, collapsed_pr_groups, groups, expanded_groups,
                         abbrevs, pr_by_url=None, expanded_chains=(),
                         hoist_attention=True):
    """
    "pr" grouping: one collapsible header per linked PR url (a job linked
    to several PRs is listed under each), followed by a "No PR" section.
    PR groups with a non-terminal job come first, then newest member
    first. Headers are expanded unless their url is in collapsed_pr_groups.
    Jobs with no PR fold their user job-groups like the other groupings.
    """
    by_url = OrderedDict()
    for e in enriched:
        for url in e.get("prs") or []:
            by_url.setdefault(url, []).append(e)

    def active(members):
        return any(m["state"] not in TERMINAL_STATES for m in members)

    def newest(members):
        return max((m["created"] for m in members), default="")

    ordered = sorted(by_url.items(), key=lambda kv: newest(kv[1]), reverse=True)
    ordered.sort(key=lambda kv: not active(kv[1]))

    rows = []
    expanded = {
        f"{PR_GROUP_PREFIX}{url}" for url in by_url
        if url not in collapsed_pr_groups
    }
    for url, members in ordered:
        gid = f"{PR_GROUP_PREFIX}{url}"
        pseudo = {
            "id": gid,
            "name": pr_group_label(url, abbrevs, pr_by_url),
            "jobs": [m["id"] for m in members],
            "current": any(m.get("current") for m in members),
            "pinned": any(m["pinned"] for m in members),
        }
        header = _jobgroup_header_row(
            pseudo, _hoist_attention_members(members) if hoist_attention else members,
            expanded, expanded_chains,
        )
        header["pr_url"] = url
        rows.extend(_jobgroup_rows(header))

    no_pr = [e for e in enriched if not e.get("prs")]
    if no_pr:
        ungrouped, header_at = _fold_jobgroups(
            no_pr, groups, expanded_groups or set(), expanded_chains,
            hoist_attention,
        )
        ungrouped_ids = {e["id"] for e in ungrouped}
        rows.append(_section_header_row(PR_GROUP_NONE, len(no_pr)))
        for e in no_pr:
            if e["id"] in header_at:
                rows.extend(_jobgroup_rows(header_at[e["id"]]))
            elif e["id"] in ungrouped_ids:
                rows.append(_make_job_row(e))
    return rows


# ── Image attachments for the new-job prompt ───────────────────────────
#
# `claude --bg` takes the prompt as a plain argument and has no flag for
# attaching an image, and a terminal pastes nothing for picture data on
# the clipboard. So the editor saves the clipboard image to a file
# (Ctrl-V, see clipboard_image_to_file), shows an "[image: /path]" marker
# in the text, and at launch the marker becomes an "[Image #N]" reference
# plus a footer telling the job to view the file with its Read tool.
# The files live in the workspace's gitignored tmp/, i.e. inside the
# launched job's working directory.

AGENT_IMAGES_DIR = SCRIPT_DIR.parent / "tmp" / "agent-images"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
_IMAGE_MARK_RE = re.compile(r"\[image: ([^\]\n]+)\]")


def image_marker(path):
    """Editor placeholder for an attached image: "[image: /abs/path.png]"."""
    return f"[image: {path}]"


def find_image_markers(text):
    """Paths of every [image: …] marker in text, in order of appearance."""
    return [m.group(1).strip() for m in _IMAGE_MARK_RE.finditer(text or "")]


def strip_image_markers(text):
    """text with every [image: …] marker removed."""
    return _IMAGE_MARK_RE.sub("", text or "")


def insert_image_marker(buf, cur, path):
    """
    Insert an [image: …] marker at cur, space-separated from any text it
    touches. Returns (buf, cur) with cur just after the inserted text.
    """
    marker = image_marker(path)
    before = "" if cur == 0 or buf[cur - 1] in " \n" else " "
    after = "" if cur < len(buf) and buf[cur] in " \n" else " "
    text = before + marker + after
    return buf[:cur] + text + buf[cur:], cur + len(text)


def prompt_with_attachments(prompt):
    """
    Turn a prompt's [image: PATH] markers into what the job receives:
    each marker becomes "[Image #N]" inline and a footer lists the paths
    with an instruction to view them with the Read tool. Returns
    (prompt_text, paths); a prompt without markers comes back unchanged.
    """
    paths = find_image_markers(prompt)
    if not paths:
        return prompt, []
    counter = iter(range(1, len(paths) + 1))
    body = _IMAGE_MARK_RE.sub(lambda _m: f"[Image #{next(counter)}]", prompt)
    footer = [
        "",
        "Attached images - view each with the Read tool before starting:",
    ]
    footer += [f"[Image #{i}]: {p}" for i, p in enumerate(paths, 1)]
    return body.rstrip() + "\n" + "\n".join(footer) + "\n", paths


def pasted_image_path(text):
    """
    If a paste is a lone path to an existing image file - what dragging
    a file from Finder into the terminal, or Cmd-V after copying one,
    sends - return its absolute path; else None. Accepts shell-escaped
    paths ("My\\ Shot.png") and file:// URLs.
    """
    line = (text or "").strip()
    if not line or "\n" in line or "\r" in line:
        return None
    cands = [line]
    if line.startswith("file://"):
        from urllib.parse import unquote, urlparse
        cands.append(unquote(urlparse(line).path))
    try:
        cands.extend(shlex.split(line))
    except ValueError:
        pass
    for cand in cands:
        cand = os.path.expanduser(cand)
        if (
            os.path.splitext(cand)[1].lower() in IMAGE_EXTS
            and os.path.isfile(cand)
        ):
            return os.path.abspath(cand)
    return None


def _osascript(script, timeout=10):
    """Run an AppleScript source string. Returns (ok, stdout or stderr)."""
    try:
        proc = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True,
            timeout=timeout,
        )
    except (subprocess.SubprocessError, FileNotFoundError) as exc:
        return False, str(exc)
    out = (proc.stdout if proc.returncode == 0 else proc.stderr).strip()
    return proc.returncode == 0, out


def _applescript_str(s):
    """Quote s as an AppleScript string literal."""
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _deliver_jira_notification(title, subtitle, url):
    try:
        if shutil.which("terminal-notifier"):
            subprocess.Popen(
                ["terminal-notifier", "-title", title, "-subtitle", subtitle, "-open", url],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            _osascript(
                "display notification %s with title %s"
                % (_applescript_str(subtitle), _applescript_str(title))
            )
    except OSError:
        pass


def clipboard_image_to_file(dest_dir=None):
    """
    Save the macOS clipboard image as a PNG under dest_dir (default
    AGENT_IMAGES_DIR) and return (path, ""), or (None, reason) when
    there is nothing usable. A file copied in Finder (a furl on the
    clipboard) is referenced in place when it is an image. Picture data
    - a screenshot taken with Cmd-Ctrl-Shift-4, a copied selection from
    Preview, a browser image - is coerced to PNG by AppleScript and
    written out; text or an empty clipboard fails with AppleScript
    error -1700, reported as "No image on the clipboard".
    """
    if sys.platform != "darwin":
        return None, "Image paste needs macOS (uses the system clipboard)"
    ok, out = _osascript("POSIX path of (the clipboard as «class furl»)")
    if ok and out:
        path = os.path.abspath(out)
        if os.path.isfile(path):
            if os.path.splitext(path)[1].lower() in IMAGE_EXTS:
                return path, ""
            return None, f"Copied file isn't an image: {os.path.basename(path)}"
    dest_dir = Path(dest_dir or AGENT_IMAGES_DIR)
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return None, f"Can't create {dest_dir}: {exc}"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = dest_dir / f"paste-{stamp}.png"
    n = 1
    while dest.exists():
        n += 1
        dest = dest_dir / f"paste-{stamp}-{n}.png"
    target = _applescript_str(str(dest))
    script = "\n".join([
        f"set f to open for access POSIX file {target} with write permission",
        "try",
        "set eof of f to 0",
        "write (the clipboard as «class PNGf») to f",
        "close access f",
        "on error msg number errnum",
        "close access f",
        "error msg number errnum",
        "end try",
    ])
    ok, out = _osascript(script)
    if ok and dest.is_file() and dest.stat().st_size > 0:
        return str(dest), ""
    try:
        dest.unlink()
    except OSError:
        pass
    if "-1700" in out:
        return None, "No image on the clipboard"
    return None, f"Clipboard read failed: {out[:60] or 'unknown error'}"


def name_from_prompt(prompt, max_len=60):
    """
    Derive a job name from a prompt: the first non-empty line with
    bullet/whitespace noise, a leading "## Task in " and [image: …]
    markers removed, first letter
    capitalised, trailing period dropped, and truncated on a word
    boundary to max_len (None = no cap; the dashboard truncates names at
    60). A prompt that is only image markers is named after its first
    image; a blank prompt returns "Untitled job".
    """
    line = ""
    for raw in (prompt or "").splitlines():
        cand = strip_image_markers(raw)
        cand = re.sub(r"^\s*(?:[-*•]+|\d+[.)])\s*", "", cand).strip()
        cand = _helper.strip_task_prefix(cand)
        if cand:
            line = cand
            break
    line = re.sub(r"\s+", " ", line).rstrip(".").strip()
    if not line:
        images = find_image_markers(prompt)
        if not images:
            return "Untitled job"
        line = "Image: " + os.path.basename(images[0])
    if line[0].isalpha():
        line = line[0].upper() + line[1:]
    if max_len is None or len(line) <= max_len:
        return line
    cut = line[: max_len - 1]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:-") + "…"


def split_category(name):
    """
    Split an optional "[CAT] rest" prefix off a job name. Returns
    (category, rest) with the category upper-cased, or ("", name) when
    there is no prefix. A prefix with nothing after it yields
    ("CAT", "Untitled job").
    """
    m = re.match(r"^\[([A-Za-z][A-Za-z0-9-]*)\]\s*(.*)$", name or "")
    if not m:
        return "", name
    rest = m.group(2).strip() or "Untitled job"
    if rest[0].isalpha():
        rest = rest[0].upper() + rest[1:]
    return m.group(1).upper(), rest


def full_job_name(job, name):
    """
    Untruncated name for a job whose stored name was cut at creation
    (name_from_prompt's max_len, trailing "…"): the first line of the
    job's intent (its first prompt), re-prefixed with the name's
    category. Returns name unchanged when it isn't truncated, the job
    has no intent, or it was renamed so the intent no longer matches.
    """
    intent = job.get("intent") if isinstance(job, dict) else None
    if not name or not name.endswith("…") or not intent:
        return name
    cat, stem = split_category(name[:-1])
    _, long = split_category(name_from_prompt(intent, max_len=None))
    if long == "Untitled job" or not long.startswith(stem):
        return name
    return f"[{cat}] {long}" if cat else long


NAME_DISPLAY_MODES = ("name", "prompt")


def given_name(row):
    """The job's stored name even while the Name column shows prompts."""
    return row.get("given_name") or row.get("name") or ""


def prompt_label(intent, category=""):
    """First line of a job's original prompt as a Name-column label, re-prefixed
    with the row's category; "" when there is no usable prompt."""
    if not (intent or "").strip():
        return ""
    _, line = split_category(name_from_prompt(intent, max_len=None))
    if line == "Untitled job":
        return ""
    return f"[{category}] {line}" if category else line


def strip_category_prefix(prompt):
    """The prompt as sent to the agent: leading image markers and the
    "[CAT] " prefix (which only names the job) removed."""
    prompt = re.sub(r"^\s*(?:\[image: [^\]\n]+\]\s*)+", "", prompt, count=1)
    return re.sub(r"^\[([A-Za-z][A-Za-z0-9-]*)\]\s*", "", prompt, count=1)


def apply_name_display(rows, mode):
    """In "prompt" mode relabel job rows with prompt_label, keeping the stored name in given_name."""
    if mode != "prompt":
        return rows
    for row in rows:
        if row.get("kind") not in JOB_ROW_KINDS:
            continue
        label = prompt_label(row.get("intent"), row.get("category"))
        if not label or label == row["name"]:
            continue
        row["given_name"] = row["name"]
        row["name"] = row["full_name"] = label
    return rows


def format_row_plain(row, max_name=55, hidden=None, show_group=False):
    """Format a row as plain text for --render mode."""
    if hidden is None:
        hidden = set()
    if row["kind"] == ROW_SEPARATOR:
        return "  " + "─" * 80
    icon_visible = "icon" not in hidden
    if row["kind"] == ROW_GROUP_HEADER:
        return ("   " if icon_visible else "") + (
            "   " if "done" not in hidden else ""
        ) + _group_header_name(row)
    if row["kind"] == ROW_CHAIN_HEADER:
        arrow = "▾" if row.get("expanded") else "▸"
        icon_part = icon_cell_for_row(row) if icon_visible else ""
        nest = "    " * (row.get("indent") or 0)
        return f"{done_cell(row, hidden)}{icon_part}{nest}{tier_glyph(row, hidden)} {arrow} {CHAIN_HEADER_GLYPH} {_chain_header_text(row)}"
    if row["kind"] == ROW_JOBGROUP_HEADER:
        arrow = "▾" if row.get("expanded") else "▸"
        icon_part = icon_cell_for_row(row) if icon_visible else ""
        nest = "    " * (row.get("indent") or 0)
        return f"{done_cell(row, hidden)}{icon_part}{nest}{tier_glyph(row, hidden)} {arrow} {JOBGROUP_HEADER_GLYPH} {_jobgroup_header_text(row)}"
    if row["kind"] == ROW_QUEUED:
        return "".join(queued_row_parts(row, 120)).rstrip()
    if row["kind"] == ROW_JOB_PR:
        name_x = display_width("".join(_plain_job_parts(row, hidden, show_group)))
        return "".join(job_pr_row_parts(row, 120, name_x)).rstrip()
    parts = _plain_job_parts(row, hidden, show_group)
    parts.append(row["name"][:max_name])
    return "".join(parts)


def _plain_job_parts(row, hidden, show_group):
    icon_visible = "icon" not in hidden
    parts = []
    if "done" not in hidden:
        parts.append("D " if row.get("done") else "  ")
    if icon_visible:
        parts.append(icon_cell_for_row(row))
    parts.append(row_indent(row))
    if "id" not in hidden:
        parts.append(f"{row['id'][:8]} ")
    if "state" not in hidden:
        parts.append(f"{row['state']:8s} ")
    if "datetime" not in hidden:
        parts.append(f"{row['date_display']:14s} ")
    if "age" not in hidden:
        parts.append(f"{row['age']:>4s} ")
    if "run" not in hidden:
        parts.append(f"{(row.get('run') or '-'):>4s} ")
    if "mem" not in hidden:
        mem = row.get("mem", "") or "-"
        parts.append(f"{mem:>5s} ")
    if "pin" not in hidden:
        pin = "C" if row.get("current") else ("P" if row["pinned"] else " ")
        parts.append(f"{pin} ")
    if "prs" not in hidden:
        count = format_pr_count(
            len(row.get("prs", [])), row.get("prs_expanded", False)
        )
        parts.append(f"{fit_cells(count, PRS_COL_CELLS):{PRS_COL_CELLS}s} ")
    if "category" not in hidden:
        if row.get("kind") == ROW_CHAIN_STEP:
            cat = CHAIN_CATEGORY_GLYPH
        else:
            cat = f"[{row['category']}]" if row["category"] else ""
        parts.append(f"{cat:12s} ")
    if show_group and "group" not in hidden:
        parts.append(_group_cell(row))
    return parts


_shell_quote = _helper._shell_quote


def _strip_ansi_text(s):
    """Remove SGR color escapes so subprocess output can be flashed."""
    return re.sub(r"\x1b\[[0-9;]*m", "", s)


# ── Curses TUI ─────────────────────────────────────────────────────────────

C_DEFAULT = 0
C_GREEN = 1
C_RED = 2
C_YELLOW = 3
C_CYAN = 4
C_BLUE = 5
C_DIM = 6
C_MAGENTA = 7
C_BLACK_ON_WHITE = 8
C_DARK = 9

TAG_COLORS_FILE = Path.home() / ".claude" / "aiw-tag-colors.json"
# SB_AGENTS_DASH_PREFS points tests and manual runs at their own prefs file.
DASH_PREFS_FILE = Path(
    os.environ.get("SB_AGENTS_DASH_PREFS")
    or Path.home() / ".claude" / "aiw-dash-prefs.json"
).expanduser()


def _load_dash_prefs():
    if DASH_PREFS_FILE.exists():
        try:
            with open(DASH_PREFS_FILE) as f:
                return json.load(f)
        except (json.JSONDecodeError, TypeError):
            pass
    return {}


def _save_dash_prefs(prefs):
    DASH_PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(DASH_PREFS_FILE, "w") as f:
        json.dump(prefs, f, indent=2, ensure_ascii=False)
        f.write("\n")


CLAUDE_USER_SETTINGS = Path.home() / ".claude" / "settings.json"
EDITOR_MODES = ("vim", "normal")


def _load_claude_user_settings():
    try:
        with open(CLAUDE_USER_SETTINGS) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_editor_mode(prefs=None) -> str:
    """Prompt-editor mode: dash pref, else Claude Code's editorMode."""
    if prefs is None:
        prefs = _load_dash_prefs()
    mode = prefs.get("editor_mode")
    if mode in EDITOR_MODES:
        return mode
    mode = _load_claude_user_settings().get("editorMode")
    return mode if mode in EDITOR_MODES else "normal"


def vim_insert_remaps() -> dict:
    """vimInsertModeRemaps from the user settings file ("jj": "<Esc>")."""
    raw = _load_claude_user_settings().get("vimInsertModeRemaps")
    if not isinstance(raw, dict):
        return {}
    return {
        k: v for k, v in raw.items()
        if isinstance(k, str) and len(k) == 2 and k.isprintable()
        and v == "<Esc>"
    }


PROMPT_HISTORY_FILE = Path.home() / ".claude" / "aiw-agents-prompt-history.json"
PROMPT_HISTORY_MAX = 200


def prompt_history_path():
    raw = os.environ.get("SB_AGENTS_PROMPT_HISTORY", "").strip()
    return Path(raw) if raw else PROMPT_HISTORY_FILE


def load_prompt_history(path=None):
    """Prompts launched from the editor, oldest first. [] when missing/corrupt."""
    try:
        data = json.loads((path or prompt_history_path()).read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [p for p in data if isinstance(p, str)]


def record_prompt_history(prompt, path=None):
    """
    Append `prompt` as newest; an identical earlier entry is moved rather
    than duplicated; keep the newest PROMPT_HISTORY_MAX. Returns the list.
    """
    path = path or prompt_history_path()
    history = load_prompt_history(path)
    if not prompt.strip():
        return history
    history = [p for p in history if p != prompt] + [prompt]
    history = history[-PROMPT_HISTORY_MAX:]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return history


def _load_expanded_chains(prefs=None):
    """Chain names that were expanded when the dashboard last exited."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("expanded_chains", [])
    if not isinstance(stored, list):
        return set()
    return {n for n in stored if isinstance(n, str)}


def _save_expanded_chains(names):
    """Persist the expanded-chain set (sorted, so the file stays stable)."""
    prefs = _load_dash_prefs()
    prefs["expanded_chains"] = sorted(names)
    _save_dash_prefs(prefs)


GROUP_MODE_DESCRIPTIONS = {
    "none": "Flat list; chains and job groups fold in place",
    "chain": "One accordion per chain, standalone jobs below",
    "pr": "One header per linked PR (open jobs first); \"No PR\" tail",
    "category": "Sections by category tag",
    "date": "Sections by creation date",
    "state": "Sections by live state (done + stopped share one); adds a Group column",
}

SORT_MODE_DESCRIPTIONS = {
    "date": "Newest first (creation time)",
    "name": "Alphabetical by name",
    "category": "By category tag",
    "state": "By live state: blocked, working, idle, then finished",
    "age": "Most recent output first",
    "run": "Longest running time first",
    "mem": "Most memory first",
    "prs": "By first linked PR; jobs without a PR last",
    "group": "By job group (only while the Group column is shown)",
    "manual": "Your own order (< / > move rows)",
}


def _load_pinned_group_modes(prefs=None):
    """Pinned grouping modes, in pin order."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("pinned_group_modes", [])
    if not isinstance(stored, list):
        return []
    modes = []
    for m in stored:
        if isinstance(m, str) and m in GROUP_MODES and m not in modes:
            modes.append(m)
    return modes


def _save_pinned_group_modes(modes):
    prefs = _load_dash_prefs()
    prefs["pinned_group_modes"] = list(modes)
    _save_dash_prefs(prefs)


def _load_group_clustering(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("group_clustering", True)
    return stored if isinstance(stored, bool) else True


def _load_action_menu_sort(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("action_menu_sort")
    return stored if stored in ACTION_MENU_SORTS else ACTION_MENU_SORTS[0]


def _save_action_menu_sort(sort_mode):
    prefs = _load_dash_prefs()
    prefs["action_menu_sort"] = sort_mode
    _save_dash_prefs(prefs)


def _load_open_new_jobs(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("open_new_jobs", False)
    return stored if isinstance(stored, bool) else False


JOB_SCOPE_PROJECT = "project"
JOB_SCOPE_ALL = "all"
JOB_SCOPES = (JOB_SCOPE_PROJECT, JOB_SCOPE_ALL)


def _load_job_scope(prefs=None):
    """Which jobs the Jobs tab lists: "project" (launched from the current
    directory or one below it — the default) or "all" (every project)."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("job_scope", JOB_SCOPE_PROJECT)
    return stored if stored in JOB_SCOPES else JOB_SCOPE_PROJECT


def _save_job_scope(scope):
    prefs = _load_dash_prefs()
    prefs["job_scope"] = scope
    _save_dash_prefs(prefs)


def _load_name_display(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("name_display", "name")
    return stored if stored in NAME_DISPLAY_MODES else "name"


def group_column_shown(group_mode, cluster_groups=True):
    return group_mode in GROUP_COLUMN_MODES or not cluster_groups


def _load_view_mode(prefs=None):
    """(sort_key, group_mode) the dashboard last used; defaults when unset/unknown."""
    if prefs is None:
        prefs = _load_dash_prefs()
    sort_key = prefs.get("sort_mode")
    group_mode = prefs.get("group_mode")
    group_mode = group_mode if group_mode in GROUP_MODES else GROUP_MODES[0]
    if sort_key not in SORT_MODES or (
        sort_key == "group"
        and not group_column_shown(group_mode, _load_group_clustering(prefs))
    ):
        sort_key = SORT_MODES[0]
    return sort_key, group_mode


def sort_modes_for(show_group):
    """Sort keys reachable from the s/Tab cycle; "group" only while the Group column is drawn."""
    return list(SORT_MODES) if show_group else [m for m in SORT_MODES if m != "group"]


def _load_pinned_sort_modes(prefs=None):
    """Pinned sort modes, in pin order."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("pinned_sort_modes", [])
    if not isinstance(stored, list):
        return []
    modes = []
    for m in stored:
        if isinstance(m, str) and m in SORT_MODES and m not in modes:
            modes.append(m)
    return modes


def _save_pinned_sort_modes(modes):
    prefs = _load_dash_prefs()
    prefs["pinned_sort_modes"] = list(modes)
    _save_dash_prefs(prefs)


JIRA_SORT_MODE_DESCRIPTIONS = {
    "rank": "Jira board rank (the order on your board)",
    "priority": "Blocker first, then Critical, Major, …",
    "updated": "Most recently updated first",
    "created": "Newest first",
    "group": "Each ticket group as its own section at the top; ungrouped tickets stay under their status",
}


def _load_pinned_jira_sort_modes(prefs=None):
    """Pinned Jira sort modes, in pin order."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("pinned_jira_sort_modes", [])
    if not isinstance(stored, list):
        return []
    modes = []
    for m in stored:
        if isinstance(m, str) and m in _jira.JIRA_SORT_MODES and m not in modes:
            modes.append(m)
    return modes


def _save_pinned_jira_sort_modes(modes):
    prefs = _load_dash_prefs()
    prefs["pinned_jira_sort_modes"] = list(modes)
    _save_dash_prefs(prefs)


def mode_cycle(offered, pinned):
    """Pinned modes still on offer, in pin order; every offered mode when none are."""
    return [m for m in pinned if m in offered] or list(offered)


def mode_picker_entries(offered, pinned):
    """(mode, is_pinned) rows: pinned first in pin order, then the rest."""
    head = [m for m in pinned if m in offered]
    return [(m, True) for m in head] + [(m, False) for m in offered if m not in head]


def next_mode(current, offered, pinned=()):
    modes = mode_cycle(offered, pinned)
    if current not in modes:
        return modes[0]
    return modes[(modes.index(current) + 1) % len(modes)]


def sort_mode_cycle(pinned, show_group):
    """Modes s/Tab step through: the pinned ones still offered (group needs the Group column), else every offered mode."""
    return mode_cycle(sort_modes_for(show_group), pinned)


def sort_cycle_summary(pinned):
    """Settings-menu value: "all" when nothing is pinned, else the s/Tab cycle in order."""
    return "all" if not pinned else ", ".join(pinned)


def next_sort_mode(current, show_group, pinned=()):
    return next_mode(current, sort_modes_for(show_group), pinned)


def sort_picker_entries(pinned, show_group):
    """(mode, is_pinned) rows: pinned first in pin order, then the rest — only modes on offer."""
    return mode_picker_entries(sort_modes_for(show_group), pinned)


def _save_view_mode(sort_key, group_mode):
    prefs = _load_dash_prefs()
    prefs["sort_mode"] = sort_key
    prefs["group_mode"] = group_mode
    _save_dash_prefs(prefs)


def group_mode_cycle(pinned):
    if not pinned:
        return list(GROUP_MODES)
    return ["none"] + [m for m in pinned if m != "none"]


def group_cycle_summary(pinned):
    """Settings-menu value: "all" when nothing is pinned, else the g cycle in order."""
    return "all" if not pinned else ", ".join(group_mode_cycle(pinned))


def next_group_mode(current, pinned):
    cycle = group_mode_cycle(pinned)
    if current in cycle:
        return cycle[(cycle.index(current) + 1) % len(cycle)]
    return cycle[0]


def group_picker_entries(pinned):
    """(mode, is_pinned) rows: pinned first in pin order, then the rest."""
    head = [(m, True) for m in pinned]
    return head + [(m, False) for m in GROUP_MODES if m not in pinned]


def _load_expanded_prs(prefs=None):
    """PR URLs whose linked-job rows were expanded at last exit."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("expanded_prs", [])
    if not isinstance(stored, list):
        return set()
    return {u for u in stored if isinstance(u, str)}


def _save_expanded_prs(urls):
    prefs = _load_dash_prefs()
    prefs["expanded_prs"] = sorted(urls)
    _save_dash_prefs(prefs)


def _load_expanded_job_prs(prefs=None):
    """Job ids whose linked-PR rows were expanded at last exit."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("expanded_job_prs", [])
    if not isinstance(stored, list):
        return set()
    return {j for j in stored if isinstance(j, str)}


def _save_expanded_job_prs(ids):
    prefs = _load_dash_prefs()
    prefs["expanded_job_prs"] = sorted(ids)
    _save_dash_prefs(prefs)


def _load_expanded_groups(prefs=None):
    """Job-group ids that were expanded when the dashboard last exited."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("expanded_groups", [])
    if not isinstance(stored, list):
        return set()
    return {n for n in stored if isinstance(n, str)}


def _save_expanded_groups(ids):
    prefs = _load_dash_prefs()
    prefs["expanded_groups"] = sorted(ids)
    _save_dash_prefs(prefs)


def _load_collapsed_pr_groups(prefs=None):
    """PR urls whose "pr" grouping header was collapsed when the dashboard
    last exited (PR groups default to expanded, so the pref is the inverse
    of expanded_groups)."""
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("collapsed_pr_groups", [])
    if not isinstance(stored, list):
        return set()
    return {u for u in stored if isinstance(u, str)}


def _save_collapsed_pr_groups(urls):
    prefs = _load_dash_prefs()
    prefs["collapsed_pr_groups"] = sorted(urls)
    _save_dash_prefs(prefs)


def _load_collapsed_sections(prefs=None):
    """Section pseudo-group ids (`date:26-01-01`, `state:running`, ...) whose
    category/date/state grouping header was collapsed when the dashboard last
    exited (sections default to expanded). Folds in the pre-sections
    `collapsed_date_groups` pref, which held bare day buckets."""
    if prefs is None:
        prefs = _load_dash_prefs()
    ids = set()
    stored = prefs.get("collapsed_sections", [])
    if isinstance(stored, list):
        ids |= {s for s in stored if isinstance(s, str)}
    legacy = prefs.get("collapsed_date_groups", [])
    if isinstance(legacy, list):
        ids |= {f"date:{d}" for d in legacy if isinstance(d, str)}
    return ids


def _save_collapsed_sections(ids):
    prefs = _load_dash_prefs()
    prefs["collapsed_sections"] = sorted(ids)
    prefs.pop("collapsed_date_groups", None)
    _save_dash_prefs(prefs)

COLOR_CHOICES = OrderedDict([
    ("green", C_GREEN),
    ("red", C_RED),
    ("yellow", C_YELLOW),
    ("cyan", C_CYAN),
    ("blue", C_BLUE),
    ("grey", C_DIM),
    ("magenta", C_MAGENTA),
    ("inverse", C_BLACK_ON_WHITE),
])

COLOR_PAIR_TO_NAME = {v: k for k, v in COLOR_CHOICES.items()}


def _load_tag_colors():
    if TAG_COLORS_FILE.exists():
        try:
            with open(TAG_COLORS_FILE) as f:
                raw = json.load(f)
            return {k: COLOR_CHOICES[v] for k, v in raw.items() if v in COLOR_CHOICES}
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    return {}


def _save_tag_colors(overrides):
    TAG_COLORS_FILE.parent.mkdir(parents=True, exist_ok=True)
    raw = {k: COLOR_PAIR_TO_NAME[v] for k, v in overrides.items() if v in COLOR_PAIR_TO_NAME}
    with open(TAG_COLORS_FILE, "w") as f:
        json.dump(raw, f, indent=2, ensure_ascii=False)
        f.write("\n")


# True once C_DARK is initialised: only on terminals with a real grey
# (≥16 colours) and not under NO_COLOR; dark_attr() falls back otherwise.
_dark_pair_ok = False


def _init_colors():
    global _dark_pair_ok
    curses.start_color()
    curses.use_default_colors()
    hues = {
        C_GREEN: curses.COLOR_GREEN, C_RED: curses.COLOR_RED,
        C_YELLOW: curses.COLOR_YELLOW, C_CYAN: curses.COLOR_CYAN,
        C_BLUE: curses.COLOR_BLUE, C_DIM: curses.COLOR_WHITE,
        C_MAGENTA: curses.COLOR_MAGENTA,
    }
    no_color = bool(os.environ.get("NO_COLOR"))
    for pair, hue in hues.items():
        curses.init_pair(pair, -1 if no_color else hue, -1)
    curses.init_pair(C_BLACK_ON_WHITE, curses.COLOR_BLACK, curses.COLOR_WHITE)
    colors = getattr(curses, "COLORS", 8)
    _dark_pair_ok = not no_color and colors >= 16
    if _dark_pair_ok:
        curses.init_pair(C_DARK, 240 if colors >= 256 else 8, -1)


def dark_attr():
    """Attribute for ambient status text (RAM) a step darker than C_DIM."""
    if _dark_pair_ok:
        return curses.color_pair(C_DARK)
    return curses.color_pair(C_DIM) | curses.A_DIM



STATE_COLORS = {
    "done": C_GREEN,
    "failed": C_RED,
    "blocked": C_YELLOW,
    "working": C_CYAN,
    "stopped": C_DIM,
    "open": C_CYAN,
    "starting": C_CYAN,
    "running": C_CYAN,
    "idle": C_DEFAULT,
    "stale": C_DIM,
    "queued": C_DIM,
    "paused": C_BLUE,
}

# Per-category colour for the Category column; categories not listed here
# draw in the row's base attribute. Kept in sync with the ANSI equivalent
# in sb-agents-helper.py (CATEGORY_COLORS there).
_DEFAULT_CATEGORY_COLORS = {
    "AIW": C_BLUE,
    "PR": C_MAGENTA,
    "C": C_BLACK_ON_WHITE,
}
CATEGORY_COLORS = dict(_DEFAULT_CATEGORY_COLORS)
CATEGORY_COLORS.update(_load_tag_colors())

# Pairs that carry their own background; bold is skipped for these because
# bold black renders as grey on many terminals and muddies the contrast.
BACKGROUND_PAIRS = {C_BLACK_ON_WHITE}

_PASTE_SEQ = "<PASTE>"
_SGR_MOUSE_RE = re.compile(r"\[<(\d+);(\d+);(\d+)([Mm])")
_SGR_MOUSE_FULL_RE = re.compile(r"(?:\x1b)?(?:\[<\d+;\d+;\d+[Mm])(?:\x1b\[<\d+;\d+;\d+[Mm])*")

_BARE_KEY_SEQS = {
    "[A": curses.KEY_UP, "OA": curses.KEY_UP,
    "[B": curses.KEY_DOWN, "OB": curses.KEY_DOWN,
    "[C": curses.KEY_RIGHT, "OC": curses.KEY_RIGHT,
    "[D": curses.KEY_LEFT, "OD": curses.KEY_LEFT,
    "[H": curses.KEY_HOME, "OH": curses.KEY_HOME, "[1~": curses.KEY_HOME, "[7~": curses.KEY_HOME,
    "[F": curses.KEY_END, "OF": curses.KEY_END, "[4~": curses.KEY_END, "[8~": curses.KEY_END,
    "[3~": curses.KEY_DC,
    "[5~": curses.KEY_PPAGE, "[6~": curses.KEY_NPAGE,
}


def category_attr(cat):
    """curses attribute for a category chip, or None if it has no override."""
    cp = CATEGORY_COLORS.get(cat or "")
    if cp is None:
        return None
    attr = curses.color_pair(cp)
    if cp not in BACKGROUND_PAIRS:
        attr |= curses.A_BOLD
    return attr


# ── System RAM ─────────────────────────────────────────────────────────────

_ram_cache: dict = {"text": "", "ts": 0.0}


def _get_system_ram() -> str:
    """Return e.g. 'RAM: 22.8GB / 36GB used', cached for 5 s."""
    now = time.monotonic()
    if now - _ram_cache["ts"] < 5 and _ram_cache["text"]:
        return _ram_cache["text"]
    text = ""
    try:
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        vm = subprocess.check_output(
            ["/usr/bin/vm_stat"], stderr=subprocess.DEVNULL
        ).decode()
        ps = int(re.search(r"page size of (\d+)", vm).group(1))

        def _p(label: str) -> int:
            m = re.search(rf"{label}:\s+(\d+)", vm)
            return int(m.group(1)) if m else 0

        used = (_p("Pages active")
                + _p("Pages wired down")
                + _p("Pages occupied by compressor")) * ps
        text = f"RAM: {used / (1024**3):.1f}GB / {total / (1024**3):.0f}GB used"
    except Exception:
        pass
    _ram_cache.update(text=text, ts=now)
    return text


# ── Claude rate limits (5h / 7d) ────────────────────────────────────────────
# The statusline script (.claude/statusline.sh) receives rate_limits on stdin
# from Claude Code and mirrors them into this file. The dashboard never gets
# that stdin, so it reads the mirror instead. Headless jobs never repaint a
# statusline, so the dashboard also polls the usage endpoint and takes the
# fresher source.

RATE_LIMITS_FILE = Path.home() / ".claude" / "aiw-rate-limits.json"
RATE_LIMITS_STALE_SECS = 15 * 60
USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
USAGE_BETA = "oauth-2025-04-20"
USAGE_POLL_SECS = int(os.environ.get("SB_AGENTS_USAGE_POLL_SECS", "30") or 0)
USAGE_BACKOFF_SECS = 600

_usage_poll: dict = {"data": {}, "next": 0.0, "thread": None, "token": ""}

_rate_cache: dict = {"segs": [], "ts": 0.0}


def _rate_color(pct: float) -> int:
    """Same thresholds as the statusline: red >= 90, yellow >= 70."""
    if pct >= 90:
        return C_RED
    if pct >= 70:
        return C_YELLOW
    return C_GREEN


def _fmt_reset(resets_at, now: float) -> str:
    """'14:30' when the window resets today, else 'Mon 09:00'."""
    try:
        t = time.localtime(float(resets_at))
    except (TypeError, ValueError, OverflowError):
        return ""
    today = time.localtime(now)
    if (t.tm_year, t.tm_yday) == (today.tm_year, today.tm_yday):
        return time.strftime("%H:%M", t)
    return time.strftime("%a %H:%M", t)


def format_rate_limits(data, now=None) -> list:
    """Turn the statusline mirror into [(text, color_pair), ...] segments.

    Windows whose resets_at has passed are dropped (Claude Code does the
    same). Returns [] when nothing is displayable. Appends a dim age note
    when the mirror hasn't been refreshed for RATE_LIMITS_STALE_SECS.
    """
    if now is None:
        now = time.time()
    if not isinstance(data, dict):
        return []
    rl = data.get("rate_limits") or {}
    segs: list = []
    for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
        win = rl.get(key) or {}
        pct = win.get("used_percentage")
        if not isinstance(pct, (int, float)):
            continue
        resets_at = win.get("resets_at")
        if isinstance(resets_at, (int, float)) and resets_at <= now:
            continue
        if segs:
            segs.append(("  ", C_DIM))
        segs.append((f"{label}: {pct:.0f}%", _rate_color(pct)))
        reset = _fmt_reset(resets_at, now) if resets_at is not None else ""
        if reset:
            segs.append((f" ({reset})", C_DIM))
    if not segs:
        return []
    updated = data.get("updated_at")
    if isinstance(updated, (int, float)):
        age = now - updated
        if age > RATE_LIMITS_STALE_SECS:
            mins = int(age // 60)
            age_txt = f"{mins}m" if mins < 120 else f"{mins // 60}h"
            segs.append((f"  ({age_txt} old)", C_DIM))
    return segs


def claude_code_oauth_token(now=None, runner=None, credentials_path=None) -> str:
    """Claude Code's OAuth access token, "" when absent or expired. Never refreshes."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        data = json.loads(_claude_credentials_json(runner, credentials_path))
        oauth = data.get("claudeAiOauth") or {}
        token = oauth.get("accessToken")
        expires_at = oauth.get("expiresAt")
    except (ValueError, AttributeError):
        return ""
    if not isinstance(token, str) or not token:
        return ""
    if isinstance(expires_at, (int, float)) and expires_at / 1000 < now.timestamp():
        return ""
    return token


def fetch_claude_usage(token, opener=None, timeout=10):
    """GET the OAuth usage endpoint; parsed dict, or None on any failure."""
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(USAGE_URL, headers={
        "Authorization": f"Bearer {token}",
        "anthropic-beta": USAGE_BETA,
        "Content-Type": "application/json",
    })
    try:
        with opener(req, timeout=timeout) as resp:
            payload = json.loads(resp.read())
    except (OSError, ValueError, urllib.error.URLError):
        return None
    return payload if isinstance(payload, dict) else None


def usage_to_mirror(payload, now=None) -> dict:
    """Normalise a usage payload to the mirror schema format_rate_limits reads."""
    if not isinstance(payload, dict):
        return {}
    if now is None:
        now = time.time()
    windows: dict = {}
    for key in ("five_hour", "seven_day"):
        win = payload.get(key)
        if not isinstance(win, dict):
            continue
        util = win.get("utilization")
        if isinstance(util, bool) or not isinstance(util, (int, float)):
            continue
        entry = {"used_percentage": float(util)}
        try:
            entry["resets_at"] = datetime.datetime.fromisoformat(
                win.get("resets_at")).timestamp()
        except (TypeError, ValueError):
            pass
        windows[key] = entry
    return {"rate_limits": windows, "updated_at": now, "source": "usage"}


def _pick_rate_source(live, mirror) -> dict:
    """The candidate with the larger numeric updated_at; {} when both empty."""
    def stamp(d):
        v = d.get("updated_at") if isinstance(d, dict) else None
        return v if isinstance(v, (int, float)) else float("-inf")
    cands = [d for d in (live, mirror) if isinstance(d, dict) and d]
    if not cands:
        return {}
    return max(cands, key=stamp)


def _usage_poll_worker() -> None:
    try:
        token = _usage_poll["token"] or claude_code_oauth_token()
        payload = fetch_claude_usage(token) if token else None
        data = usage_to_mirror(payload) if payload is not None else {}
        if not data.get("rate_limits"):
            _usage_poll["token"] = ""
            _usage_poll["next"] = time.monotonic() + USAGE_BACKOFF_SECS
            return
        _usage_poll["token"] = token
        _usage_poll["data"] = data
    except Exception:
        _usage_poll["token"] = ""
        _usage_poll["next"] = time.monotonic() + USAGE_BACKOFF_SECS


def _maybe_poll_usage(now_mono=None) -> None:
    """Start a background usage fetch when one is due; never blocks the draw."""
    if USAGE_POLL_SECS <= 0:
        return
    if now_mono is None:
        now_mono = time.monotonic()
    thread = _usage_poll["thread"]
    if (thread is not None and thread.is_alive()) or now_mono < _usage_poll["next"]:
        return
    _usage_poll["next"] = now_mono + USAGE_POLL_SECS
    thread = threading.Thread(target=_usage_poll_worker, daemon=True)
    _usage_poll["thread"] = thread
    thread.start()


def _get_rate_limits() -> list:
    """Format the fresher of the usage-endpoint poll and RATE_LIMITS_FILE, cached 5 s."""
    now = time.monotonic()
    if now - _rate_cache["ts"] < 5:
        return _rate_cache["segs"]
    _maybe_poll_usage()
    mirror_data: dict = {}
    try:
        with open(RATE_LIMITS_FILE) as f:
            mirror_data = json.load(f)
    except Exception:
        pass
    segs = format_rate_limits(_pick_rate_source(_usage_poll["data"], mirror_data))
    _rate_cache.update(segs=segs, ts=now)
    return segs


# ── Claude effort level ─────────────────────────────────────────────────────
# Jobs launched without --effort run at the effort Claude Code resolves from
# settings (this is what CLAUDE_EFFORT ends up being in the job's env). Same
# precedence as Claude Code: project-local, then project, then user settings;
# within a file, modelSettings[<model>].effortLevel beats effortLevel.

# Same colours as the effort badge in .claude/statusline.sh. Plain text
# rather than its ⚡ glyph: wide glyphs break the title row's cursor math.
EFFORT_COLORS = {
    "low": C_GREEN,
    "medium": C_YELLOW,
    "high": C_CYAN,
    "xhigh": C_MAGENTA,
    "max": C_RED,
}

_effort_cache: dict = {"segs": [], "ts": 0.0}


def effort_settings_files(project_dir=None) -> list:
    """Settings files that can set effortLevel, highest precedence first."""
    project = Path(project_dir) if project_dir else Path.cwd()
    return [
        project / ".claude" / "settings.local.json",
        project / ".claude" / "settings.json",
        Path.home() / ".claude" / "settings.json",
    ]


def _model_key(model) -> str:
    """'claude-fable-5-1[1m]' -> 'claude-fable-5-1' (modelSettings key)."""
    if not isinstance(model, str):
        return ""
    return re.sub(r"\[.*\]$", "", model).strip()


def resolve_effort(settings_list) -> str:
    """Effort level from a list of parsed settings dicts (highest first).

    The model is taken from the first file that names one so a per-model
    override in a lower-precedence file still applies to it. Returns ""
    when nothing sets an effort level.
    """
    dicts = [d for d in settings_list if isinstance(d, dict)]
    model = ""
    for d in dicts:
        model = _model_key(d.get("model"))
        if model:
            break
    for d in dicts:
        per_model = d.get("modelSettings") or {}
        if model and isinstance(per_model, dict):
            entry = per_model.get(model) or {}
            level = entry.get("effortLevel") if isinstance(entry, dict) else None
            if isinstance(level, str) and level:
                return level
        level = d.get("effortLevel")
        if isinstance(level, str) and level:
            return level
    return ""


def format_effort(level) -> list:
    """Turn an effort level into [(text, color_pair)] for the title row."""
    if not isinstance(level, str) or not level:
        return []
    return [(f"effort: {level}", EFFORT_COLORS.get(level, C_DIM))]


def _effort_attr(level):
    cp = EFFORT_COLORS.get(level, C_DIM)
    attr = curses.color_pair(cp)
    if cp != C_DIM:
        attr |= curses.A_BOLD
    return attr


def _get_effort() -> list:
    """Read the settings files and format the effort, cached for 5 s."""
    now = time.monotonic()
    if now - _effort_cache["ts"] < 5:
        return _effort_cache["segs"]
    parsed = []
    for f in effort_settings_files():
        try:
            with open(f) as fh:
                parsed.append(json.load(fh))
        except Exception:
            continue
    segs = format_effort(resolve_effort(parsed))
    _effort_cache.update(segs=segs, ts=now)
    return segs


# ── Model resolution ────────────────────────────────────────────────────────
# Known Claude models (aliases accepted by `claude --model` / `devin --model`).
# The picker shows these; the user can also type a custom model name.

CLAUDE_MODELS = [
    ("claude-opus-4-6", "Opus 4.6"),
    ("claude-opus-4-6[1m]", "Opus 4.6 [1m]"),
    ("claude-opus-5-5", "Opus 5.5"),
    ("claude-sonnet-5-5", "Sonnet 5.5"),
    ("claude-haiku-5-5", "Haiku 5.5"),
    ("claude-fable-5-2", "Fable 5.2"),
]
CLAUDE_MODEL_IDS = [m[0] for m in CLAUDE_MODELS]

# Devin model families from `devin models list`. Each entry is (slug, display).
# The picker is fuzzy-searchable so listing all families is fine.
FUSION_PRIMARY = [
    ("claude-sonnet-5-5", "Sonnet 5.5"),
    ("claude-opus-5-5", "Opus 5.5"),
    ("claude-opus-5", "Opus 5"),
    ("claude-fable-5-2", "Fable 5.2"),
    ("gpt-6-astra", "GPT-6 Astra"),
    ("gpt-6-1-sol", "GPT-6.1 Sol"),
    ("gpt-6-sol", "GPT-6 Sol"),
    ("gpt-5-6-sol", "GPT-5.6 Sol"),
]

FUSION_EFFORTS = [
    ("low", "Low"),
    ("medium", "Medium"),
    ("high", "High"),
    ("xhigh", "XHigh"),
    ("max", "Max"),
]

FUSION_SIDEKICK = [
    ("claude-sonnet-5-5-medium", "Sonnet 5.5"),
    ("swe-2-medium", "SWE-2"),
    ("swe-2-high", "SWE-2 High"),
    ("claude-haiku-5-5-medium", "Haiku 5.5"),
    ("glm-5-2", "GLM-5.2"),
    ("gpt-6-luna-high", "GPT-6 Luna"),
    ("gpt-6-luna-high-priority", "GPT-6 Luna Fast"),
    ("gpt-5-6-luna-high", "GPT-5.6 Luna"),
    ("gpt-5-6-luna-high-priority", "GPT-5.6 Luna Fast"),
    ("gpt-5-6-sol-high", "GPT-5.6 Sol"),
    ("gpt-5-6-sol-high-priority", "GPT-5.6 Sol Fast"),
]

DEVIN_MODELS = [
    ("fusion", "Fusion"),
    # ── Adaptive / SWE ──
    ("adaptive", "Adaptive"),
    ("swe-2", "SWE-2"),
    ("swe-1.7-lightning", "SWE-1.7 Lightning"),
    ("swe-1.7", "SWE-1.7"),
    ("swe-1.6", "SWE-1.6"),
    ("swe-1.6-fast", "SWE-1.6 Fast"),
    # ── Claude ──
    ("claude-opus-5.5", "Claude Opus 5.5"),
    ("claude-opus-5", "Claude Opus 5"),
    ("claude-opus-4.8", "Claude Opus 4.8"),
    ("claude-opus-4.7", "Claude Opus 4.7"),
    ("claude-opus-4.6", "Claude Opus 4.6"),
    ("claude-opus-4.5", "Claude Opus 4.5"),
    ("claude-sonnet-5.5", "Claude Sonnet 5.5"),
    ("claude-sonnet-5", "Claude Sonnet 5"),
    ("claude-sonnet-4.6", "Claude Sonnet 4.6"),
    ("claude-haiku-5.5", "Claude Haiku 5.5"),
    ("claude-haiku-4.5", "Claude Haiku 4.5"),
    ("claude-fable-5.2", "Claude Fable 5.2"),
    ("claude-fable-5", "Claude Fable 5"),
    # ── GPT ──
    ("gpt-6-astra", "GPT-6 Astra"),
    ("gpt-6-sol", "GPT-6 Sol"),
    ("gpt-6-luna", "GPT-6 Luna"),
    ("gpt-6.1-sol", "GPT-6.1 Sol"),
    ("gpt-5.6-sol", "GPT-5.6 Sol"),
    ("gpt-5.6-terra", "GPT-5.6 Terra"),
    ("gpt-5.6-luna", "GPT-5.6 Luna"),
    ("gpt-5.5", "GPT-5.5"),
    ("gpt-5.4", "GPT-5.4"),
    ("gpt-5.4-mini", "GPT-5.4 Mini"),
    ("gpt-5.3-codex", "GPT-5.3 Codex"),
    ("gpt-5.2", "GPT-5.2"),
    ("gpt-5.1", "GPT-5.1"),
    ("gpt-4.1", "GPT-4.1"),
    # ── Gemini ──
    ("gemini-4-argon", "Gemini 4 Argon"),
    ("gemini-3.8-flash", "Gemini 3.8 Flash"),
    ("gemini-3.7-flash", "Gemini 3.7 Flash"),
    ("gemini-3.6-flash", "Gemini 3.6 Flash"),
    ("gemini-3.5-flash", "Gemini 3.5 Flash"),
    ("gemini-3.1-pro", "Gemini 3.1 Pro"),
    ("gemini-3-flash", "Gemini 3 Flash"),
    # ── Other ──
    ("grok-4.7", "Grok 4.7"),
    ("grok-4.6", "Grok 4.6"),
    ("grok-4.5", "Grok 4.5"),
    ("kimi-k3", "Kimi K3"),
    ("kimi-k2.7", "Kimi K2.7"),
    ("kimi-k2.6", "Kimi K2.6"),
    ("glm-5.3", "GLM-5.3"),
    ("glm-5.3-flash", "GLM-5.3 Flash"),
    ("glm-5.2", "GLM-5.2"),
    ("deepseek-v4.1-flash", "DeepSeek V4.1 Flash"),
    ("deepseek-v4-flash", "DeepSeek V4 Flash"),
    ("deepseek-v4-pro", "DeepSeek V4 Pro"),
    ("nemotron-3-ultra", "Nemotron 3 Ultra"),
]

EFFORT_LEVELS = ["low", "medium", "high", "xhigh", "max"]

MODEL_COLORS = {
    "opus": C_MAGENTA,
    "sonnet": C_CYAN,
    "haiku": C_GREEN,
    "fable": C_YELLOW,
    "swe": C_BLUE,
    "gpt": C_RED,
    "gemini": C_BLUE,
    "adaptive": C_CYAN,
    "fusion": C_CYAN,
}


_MODEL_DISPLAY_CACHE: dict = {}


def _build_model_display_cache():
    if _MODEL_DISPLAY_CACHE:
        return
    for mid, alias in CLAUDE_MODELS:
        _MODEL_DISPLAY_CACHE[mid] = alias
    for mid, alias in DEVIN_MODELS:
        _MODEL_DISPLAY_CACHE[mid] = alias


def model_display_name(model_id):
    """Human-readable name: looks up CLAUDE_MODELS / DEVIN_MODELS first,
    then prettifies Fusion slugs, falls back to stripping 'claude-'."""
    if not isinstance(model_id, str) or not model_id:
        return ""
    _build_model_display_cache()
    if model_id in _MODEL_DISPLAY_CACHE:
        return _MODEL_DISPLAY_CACHE[model_id]
    if model_id.startswith("fusion-") and "-sidekick-" in model_id:
        parts = model_id[len("fusion-"):].split("-sidekick-", 1)
        lead = _fusion_part_name(parts[0])
        kick = _fusion_part_name(parts[1]) if len(parts) > 1 else "?"
        return f"Fusion ({lead} + {kick})"
    for mid, _ in FUSION_PRIMARY:
        if model_id == mid or model_id.startswith(mid + "-"):
            return _fusion_part_name(model_id)
    if model_id.startswith("claude-"):
        return model_id[len("claude-"):]
    return model_id


def _fusion_part_name(slug):
    """Best-effort human name for a fusion primary or sidekick slug."""
    for mid, alias in FUSION_SIDEKICK:
        if slug == mid:
            return alias
    for mid, alias in FUSION_PRIMARY:
        if slug.startswith(mid + "-") or slug == mid:
            rest = slug[len(mid):].lstrip("-")
            if rest:
                return f"{alias} {rest.replace('-', ' ').title()}"
            return alias
    pretty = slug.replace("claude-", "").replace("gpt-", "GPT-").replace("-", " ")
    return pretty.title() if pretty == pretty.lower() else pretty


def model_color(model_id):
    """Color pair for a model based on its family name."""
    name = model_display_name(model_id)
    for family, cp in MODEL_COLORS.items():
        if name.startswith(family):
            return cp
    return C_DIM


def resolve_model(settings_list):
    """Model from a list of parsed settings dicts (highest precedence first).
    Returns '' when nothing sets a model."""
    for d in settings_list:
        if not isinstance(d, dict):
            continue
        m = d.get("model")
        if isinstance(m, str) and m.strip():
            return m.strip()
    return ""


_model_cache: dict = {"val": "", "ts": 0.0}


def _get_model() -> str:
    """Read the Claude model from settings files, cached for 5 s."""
    now = time.monotonic()
    if now - _model_cache["ts"] < 5:
        return _model_cache["val"]
    parsed = []
    for f in effort_settings_files():
        try:
            with open(f) as fh:
                parsed.append(json.load(fh))
        except Exception:
            continue
    val = resolve_model(parsed)
    _model_cache.update(val=val, ts=now)
    return val


def _get_devin_model() -> str:
    """Devin model: dash pref > DEVIN_MODEL env > ''."""
    prefs = _load_dash_prefs()
    dm = prefs.get("devin_model")
    if isinstance(dm, str) and dm.strip():
        return dm.strip()
    env = os.environ.get("DEVIN_MODEL", "").strip()
    return env


def _set_devin_model(model):
    prefs = _load_dash_prefs()
    prefs["devin_model"] = model
    _save_dash_prefs(prefs)


def _set_claude_model(model):
    """Write model to the user-level settings.json."""
    path = Path.home() / ".claude" / "settings.json"
    try:
        with open(path) as f:
            data = json.load(f)
    except Exception:
        data = {}
    data["model"] = model
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    _model_cache["ts"] = 0.0


def _set_effort_level(level):
    """Write effortLevel to the user-level settings.json."""
    path = Path.home() / ".claude" / "settings.json"
    try:
        with open(path) as f:
            data = json.load(f)
    except Exception:
        data = {}
    if level:
        data["effortLevel"] = level
    else:
        data.pop("effortLevel", None)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    _effort_cache["ts"] = 0.0


def _get_effort_level() -> str:
    """Raw effort level string (not formatted segments)."""
    parsed = []
    for f in effort_settings_files():
        try:
            with open(f) as fh:
                parsed.append(json.load(fh))
        except Exception:
            continue
    return resolve_effort(parsed)


def format_model(model_id) -> list:
    """Turn a model id into [(text, color_pair)] for the title row."""
    if not model_id:
        return []
    name = model_display_name(model_id)
    return [(name, model_color(model_id))]


# Executable names folded into a single row in the top-memory modal.
_MEM_GROUP_ALIASES = {
    "claude bg-spare": "claude bg-spare + bg-pty-host",
    "claude bg-pty-host": "claude bg-spare + bg-pty-host",
    "Google Chrome Helper": "Google Chrome Helper + GCH Renderer",
    "Google Chrome Helper (Renderer)": "Google Chrome Helper + GCH Renderer",
    "Slack Helper": "Slack Helper + SH Renderer",
    "Slack Helper (Renderer)": "Slack Helper + SH Renderer",
    "Dropbox Helper": "Dropbox Helper + DH Renderer",
    "Dropbox Helper (Renderer)": "Dropbox Helper + DH Renderer",
}


def _top_mem_processes(n: int = 20) -> list:
    """Top-n process groups by summed resident memory.

    Processes with the same executable name (or the same alias in
    _MEM_GROUP_ALIASES) are collapsed into one group dict:
    {name, total_rss, count, children: [{rss, pid, name, etime, pcpu}]},
    largest first.
    """
    out = subprocess.check_output(
        ["/bin/ps", "-eo", "rss=,pid=,etime=,pcpu=,comm="],
        stderr=subprocess.DEVNULL,
    ).decode("utf-8", "replace")
    groups: dict = {}
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        try:
            rss = int(parts[0]) * 1024
            pid = int(parts[1])
        except ValueError:
            continue
        etime = parts[2]
        pcpu = parts[3]
        name = os.path.basename(parts[4])
        display = _MEM_GROUP_ALIASES.get(name, name)
        if display not in groups:
            groups[display] = {
                "name": display, "total_rss": 0, "count": 0, "children": [],
            }
        groups[display]["total_rss"] += rss
        groups[display]["count"] += 1
        groups[display]["children"].append({
            "rss": rss, "pid": pid, "name": name,
            "etime": etime, "pcpu": pcpu,
        })
    result = sorted(groups.values(), key=lambda g: g["total_rss"], reverse=True)
    for g in result:
        g["children"].sort(key=lambda c: c["rss"], reverse=True)
    return result[:n]


def _fetch_process_commands(pids):
    """Full command strings for specific PIDs via ps."""
    if not pids:
        return {}
    try:
        out = subprocess.check_output(
            ["/bin/ps", "-p", ",".join(str(p) for p in pids), "-o", "pid=,command="],
            stderr=subprocess.DEVNULL,
        ).decode("utf-8", "replace")
    except subprocess.CalledProcessError:
        return {}
    result = {}
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) >= 2:
            try:
                result[int(parts[0])] = parts[1]
            except ValueError:
                pass
    return result


def _fmt_bytes(b: float) -> str:
    if b >= 1024 ** 3:
        return f"{b / 1024**3:.1f}G"
    return f"{b / 1024**2:.0f}M"


def _fmt_etime(raw: str) -> str:
    """ps etime like '01-02:34:56' → '1d', '12:34:56' → '12h', '34:56' → '35m'."""
    m = re.match(r"(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)$", raw.strip())
    if not m:
        return raw.strip()[:5]
    days, hours, mins = (
        int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3)),
    )
    if days:
        return f"{days}d"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def _fmt_cpu(raw: str) -> str:
    """ps pcpu like '95.3' → '95%', '0.7' → '<1%', '0.0' → '0%'."""
    try:
        v = float(raw)
    except (ValueError, TypeError):
        return ""
    if v == 0:
        return "0%"
    if v < 1:
        return "<1%"
    return f"{v:.0f}%"


def _disable_tty_extensions(fd=None):
    """
    Clear IEXTEN and IXON on the dashboard's tty. IXON off lets Ctrl-S reach
    the prompt editor as a key (stash) instead of freezing output. macOS maps ^Y to dsusp (SIGTSTP on
    read), ^O to discard and ^T to status; curses cbreak() leaves them on and
    ^Y suspended the dashboard from the prompt editor. endwin() restores the
    shell's modes afterwards, so nothing leaks past exit.
    """
    if fd is None:
        fd = sys.stdin.fileno()
    try:
        attrs = termios.tcgetattr(fd)
        attrs[3] &= ~termios.IEXTEN
        attrs[0] &= ~termios.IXON  # else the tty eats ^S (XOFF) before the editor sees it
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
    except (termios.error, ValueError, OSError):
        return False
    return True


def _copy_to_clipboard(text: str) -> bool:
    try:
        proc = subprocess.Popen(
            ["pbcopy"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        proc.communicate(text.encode("utf-8"), timeout=2)
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ── Hand-off to `claude attach` (shared by the table and `--open`) ─────────


devin_launch_argv = _helper.devin_launch_argv
devin_resume_argv = _helper.devin_resume_argv
devin_attach_cmd = _helper.devin_attach_cmd
devin_launch_cmd = _helper.devin_launch_cmd
devin_resume_cmd = _helper.devin_resume_cmd
attach_handoff_cmd = _helper.attach_handoff_cmd


def write_handoff(resume_file, jid, run_cwd):
    """Line 1: command for the wrapper to run. Line 2: job to re-select
    when the dashboard comes back."""
    with open(resume_file, "w") as f:
        f.write(attach_handoff_cmd(jid, run_cwd) + "\n")
        f.write(jid + "\n")


def job_cwd(jobs_dir, jid):
    """The job's recorded cwd if it still exists, else the current dir."""
    try:
        with open(Path(jobs_dir) / jid / "state.json") as f:
            cwd = json.load(f).get("cwd", "")
    except (OSError, json.JSONDecodeError, AttributeError):
        cwd = ""
    if cwd and os.path.isdir(cwd):
        return cwd
    return os.getcwd()


# ── PRs tab ────────────────────────────────────────────────────────────────

TAB_JOBS = "jobs"
TAB_PRS = "prs"
TAB_JIRA = "jira"
TAB_DOCKER = "docker"
TABS = [TAB_JOBS, TAB_PRS, TAB_JIRA, TAB_DOCKER]
ROW_DOCKER = "docker"
# main-screen rows, top to bottom
def format_clock(now=None):
    """Local time as a 24-hour HH:MM:SS string."""
    return (now or datetime.datetime.now()).strftime("%H:%M:%S")


TABS_TOP_Y = 0
TABS_Y = 1
TABS_BASE_Y = 2
MODELS_Y = 3
MSG_Y = 4
# Jobs tab only: the sort / group boxes sit on the rule that marks the table.
VIEW_TOP_Y = 5      # ╭──╮ tops of the boxes
VIEW_Y = 6          # │ sort: age │ │ group: none │
TABLE_TOP_Y = 7     # ─┴──┴─┴───┴─── rule above the table; box bases merge into it
HEADER_Y = 8
SEP_Y = 9
ROWS_Y = 10


class TableLayout(NamedTuple):
    header_y: int
    sep_y: int
    rows_y: int


JOBS_LAYOUT = TableLayout(HEADER_Y, SEP_Y, ROWS_Y)
PLAIN_LAYOUT = TableLayout(5, 6, 7)   # PRs, Jira, zombie mode: no view block
JIRA_FOOTER_HINTS = (
    FooterHint("Enter", "view"), FooterHint("s", "status"), FooterHint("a", "assign"),
    FooterHint("n", "implement"), FooterHint("/", "filter"),
    FooterHint("F", "presets", "preset"), FooterHint(".", "actions", "menu"),
    FooterHint("Space", "select"), FooterHint("o", "browser"),
    FooterHint("!", "active"), FooterHint("c", "current"),
    FooterHint("t", "pin"), FooterHint("e", "expand"), FooterHint("r", "sync"),
    FooterHint("q", "quit"),
)
JIRA_EMPTY_FOOTER_HINTS = {
    "nocreds": (FooterHint("Enter", "set credentials"), FooterHint("S", "settings"),
                FooterHint("q", "quit")),
    "syncing": (FooterHint("r", "sync"), FooterHint("S", "settings"), FooterHint("q", "quit")),
    "empty": (FooterHint("W", "watch key"), FooterHint("r", "sync"),
              FooterHint("S", "settings"), FooterHint("q", "quit")),
    "filtered": JIRA_FOOTER_HINTS,
    "board": JIRA_FOOTER_HINTS,
}
JIRA_MODAL_FOOTER_HINTS = tuple(FooterHint(k, label) for k, label in (
    ("↑↓", "field"), ("Enter", "edit"), ("Space", "toggle"), ("Ctrl-S", "save"),
    ("s", "status"), ("a", "assign"), ("D", "desc"), ("[/]", "prev/next"),
    ("o", "browser"), ("n", "implement"), ("L", "link"), ("P", "PRs"), ("J", "jobs"),
    ("e", "expand"), ("v", "comments"), ("y", "copy"),
))
JIRA_MODAL_FOOTER_TAIL = FooterHint("Esc", "close")
JIRA_DESC_EDITOR_HINT = (
    "Jira wiki markup · Enter=save · Shift-Enter=newline · Esc=discard"
)
JIRA_COMMENT_EDITOR_HINT = (
    "Jira wiki markup · Enter=post · Shift-Enter=newline · Esc=discard"
)
SLACK_REPLY_EDITOR_HINT = (
    "Slack mrkdwn · Enter=send · Shift-Enter=newline · Esc=discard"
)

ROW_PR = "pr"
ROW_PR_SECTION = "pr_section"
ROW_PR_JOB = "pr_job"

# GitHub's search API budget is shared org-wide, so never poll faster than this
# by default. SB_AGENTS_PR_REFRESH_SECS overrides; 0 or less turns it off.
PR_REFRESH_SECS = 180

PR_FIELDS = "number,title,url,repository,isDraft,createdAt,updatedAt,author"
ISSUE_FIELDS = "number,title,url,repository,isPullRequest,createdAt,updatedAt,author"

PR_KINDS = ("mine", "assigned", "review", "involves")
PR_SECTION_TITLES = {
    "mine": "My PRs",
    "assigned": "Assigned to me",
    "review": "Review requested",
    "involves": "Wider scope",
}
PR_PINNED_SECTION_ID = "prsec:pinned"

PR_COLUMN_HEADER = (
    "     State Checks  Repo               #       Age  Author            Title"
)
PR_CHECKS_CELLS = 7
PR_CI_GLYPH = {
    "SUCCESS": "✓", "FAILURE": "✗", "ERROR": "✗", "PENDING": "●", "EXPECTED": "●",
}
PR_REVIEW_GLYPH = {"APPROVED": "A", "CHANGES_REQUESTED": "C", "REVIEW_REQUIRED": "R"}
PR_CI_BAD = ("FAILURE", "ERROR")
PR_CI_PENDING = ("PENDING", "EXPECTED")


def pr_checks_text(pr):
    """
    Fixed PR_CHECKS_CELLS-wide "CI review conflict threads" cell, e.g.
    `✓ A  2⚑`, `✗ R! 1⚑`, `· ·    `. Issues and PRs without state
    data (old caches) render as unknown / blank.
    """
    if pr.get("is_issue"):
        return " " * PR_CHECKS_CELLS
    ci = PR_CI_GLYPH.get(pr.get("ci"), "·")
    review = PR_REVIEW_GLYPH.get(pr.get("review_decision"), "·")
    conflict = "!" if pr.get("mergeable") == "CONFLICTING" else " "
    n = pr.get("unresolved_threads") or 0
    if n <= 0:
        threads = "   "
    elif n < 10:
        threads = f" {n}⚑"
    else:
        threads = f"{min(n, 99)}⚑"
    return f"{ci} {review}{conflict}{threads}"


def pr_card_glyph(pr):
    """Compact PR state for a Jira card badge: `✓A`, `✗`, `●`, `·C`, or `⇡`
    (merged / closed / not in the cache)."""
    if pr is None:
        return "⇡"
    if pr.get("is_issue"):
        return ""
    if pr.get("state") in ("MERGED", "CLOSED"):
        return "⇡"
    ci = pr.get("ci")
    if ci == "SUCCESS":
        glyph = "✓"
    elif ci in PR_CI_BAD or pr.get("mergeable") == "CONFLICTING":
        glyph = "✗"
    elif ci in PR_CI_PENDING:
        glyph = "●"
    else:
        glyph = "·"
    review = pr.get("review_decision")
    return glyph + ("A" if review == "APPROVED" else "C" if review == "CHANGES_REQUESTED" else "")


def pr_checks_tone(pr):
    """
    "bad" (CI failed, changes requested or conflicting), "ok" (CI green
    and approved), "pending" (CI running), "none" (no state data) or
    "mixed" (known but neither clearly good nor bad).
    """
    if pr.get("is_issue"):
        return "none"
    ci, review = pr.get("ci"), pr.get("review_decision")
    if (ci in PR_CI_BAD or review == "CHANGES_REQUESTED"
            or pr.get("mergeable") == "CONFLICTING"):
        return "bad"
    if ci == "SUCCESS" and review == "APPROVED":
        return "ok"
    if ci in PR_CI_PENDING:
        return "pending"
    if ci is None and review is None and pr.get("mergeable") is None:
        return "none"
    return "mixed"


def pr_refresh_secs():
    """PR re-fetch interval in seconds. 0 means auto re-fetch is off."""
    raw = os.environ.get("SB_AGENTS_PR_REFRESH_SECS", "").strip()
    if not raw:
        return PR_REFRESH_SECS
    try:
        secs = float(raw)
    except ValueError:
        return PR_REFRESH_SECS
    return secs if secs > 0 else 0


def gh_search_prs_argv(kind):
    if kind == "assigned":
        return ["gh", "search", "issues", "--assignee=@me", "--state=open",
                "--limit", "100", "--sort", "created", "--order", "desc",
                "--json", ISSUE_FIELDS]
    flag = {
        "mine": "--author=@me",
        "review": "--review-requested=@me",
        "involves": "--involves=@me",
    }[kind]
    return ["gh", "search", "prs", flag, "--state=open", "--limit", "100",
            "--sort", "created", "--order", "desc", "--json", PR_FIELDS]


def normalize_prs(raw, kind):
    """Map `gh search prs --json` items to PR dicts, newest created first."""
    prs = []
    is_issue = kind == "assigned"
    for item in raw or []:
        if is_issue and item.get("isPullRequest"):
            continue
        repo = item.get("repository") or {}
        author = item.get("author") or {}
        prs.append({
            "id": item.get("url", ""),
            "kind": kind,
            "repo": repo.get("nameWithOwner", ""),
            "repo_short": repo.get("name", ""),
            "number": int(item.get("number") or 0),
            "title": item.get("title") or "",
            "url": item.get("url") or "",
            "author": author.get("login") or "",
            "is_draft": False if is_issue else bool(item.get("isDraft")),
            "is_issue": is_issue,
            "created": item.get("createdAt") or "",
            "updated": item.get("updatedAt") or "",
        })
    prs.sort(key=lambda p: p["created"], reverse=True)
    return prs


def fetch_prs(kind, runner=subprocess.run):
    """Returns (list_of_pr_dicts, error_str). Never raises."""
    try:
        proc = runner(
            gh_search_prs_argv(kind), capture_output=True, text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            lines = (proc.stderr or proc.stdout or "").strip().splitlines()
            return [], (lines[0][:80] if lines else "gh failed")
        return normalize_prs(json.loads(proc.stdout or "[]"), kind), ""
    except Exception as exc:  # noqa: BLE001 - the dashboard must never crash on a fetch
        return [], (str(exc).splitlines() or ["gh failed"])[0][:80]


SLACK_REVIEW_LOOKBACK_DAYS = 10
SLACK_API_URL = "https://slack.com/api/"
SLACK_HISTORY_MAX_PAGES = 5
SLACK_CONVERSATIONS_MAX_PAGES = 5
GRAPHQL_BATCH = 50
SLACK_MCP_URL = "https://mcp.slack.com/mcp"
CLAUDE_KEYCHAIN_SERVICE = "Claude Code-credentials"
SLACK_CHANNEL_ID_RE = re.compile(r"^[CG][A-Z0-9]{8,}$")
PR_URL_RE = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")
SLACK_USER_RE = re.compile(r"<@(U[A-Z0-9]+)>")
REVIEWERS_LINE_RE = re.compile(r"\*reviewers\*:?[ \t]*([^\n]*)", re.IGNORECASE)
REQUESTED_BY_RE = re.compile(
    r"\*requested by\*:?[ \t]*<@(U[A-Z0-9]+)>", re.IGNORECASE
)
SLACK_REVIEWS_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-slack-reviews.json"
SLACK_MCP_DEFAULT_SERVER = "plugin:slack:slack"
SLACK_SIGNIN_HINT = "Settings › PRs › Slack sign-in"
SLACK_TOKEN_EXPIRED = f"Claude Code Slack login expired — sign in again ({SLACK_SIGNIN_HINT})"
SLACK_NO_TOKEN = f"not signed in to Slack — {SLACK_SIGNIN_HINT}"
SLACK_APPS_URL = "https://api.slack.com/apps"
SLACK_WINDOW_HINTS = ("slack.com",)
SLACK_SIGNIN_CHOICES = (
    ("claude", "Sign in with Slack in the browser (Claude Code login — runs `claude mcp login`)"),
    ("token", "Paste a Slack user token (saved as SLACK_USER_TOKEN in .env)"),
)


def _first_line(exc, fallback, limit=80):
    return (str(exc).splitlines() or [fallback])[0][:limit]


def _iso_utc(epoch):
    return datetime.datetime.fromtimestamp(
        float(epoch), datetime.timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


read_env_file = _helper.read_env_file
workspace_env_path = _helper.workspace_env_path
_env_value = _helper.env_value


REVIEW_CHANNELS_PREF = "review_channels"


def normalize_review_channels(raw):
    """Channel names (no '#') or IDs, blanks dropped, deduped keeping order."""
    out = []
    for c in raw:
        name = str(c).strip().lstrip("#").strip()
        if name and name not in out:
            out.append(name)
    return out


def env_review_channels():
    return normalize_review_channels(_env_value("SB_AGENTS_REVIEW_CHANNELS").split(","))


def review_channel_config(prefs=None):
    """(channels, slack_user_id). The review_channels dash pref wins when it is a list
    (an empty list means none); otherwise SB_AGENTS_REVIEW_CHANNELS (process env, then .env)."""
    prefs = _load_dash_prefs() if prefs is None else prefs
    stored = prefs.get(REVIEW_CHANNELS_PREF)
    channels = normalize_review_channels(stored) if isinstance(stored, list) else env_review_channels()
    return channels, _env_value("slack_user_id")


def _claude_credentials_json(runner=None, credentials_path=None):
    """Raw Claude Code credentials JSON text: macOS keychain, else the file."""
    runner = runner or subprocess.run
    if sys.platform == "darwin":
        try:
            proc = runner(
                ["security", "find-generic-password",
                 "-s", CLAUDE_KEYCHAIN_SERVICE, "-w"],
                capture_output=True, text=True, timeout=10,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        except (OSError, subprocess.SubprocessError):
            pass
    path = credentials_path or Path.home() / ".claude" / ".credentials.json"
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def _claude_slack_entries(runner=None, credentials_path=None):
    """Claude Code mcpOAuth entries for the Slack MCP server, with or without a token."""
    try:
        data = json.loads(_claude_credentials_json(runner, credentials_path))
        return [v for v in (data.get("mcpOAuth") or {}).values()
                if isinstance(v, dict) and v.get("serverUrl") == SLACK_MCP_URL]
    except (ValueError, AttributeError):
        return []


def claude_slack_server_name(runner=None, credentials_path=None):
    """Server name `claude mcp login` takes for Slack: the credentials entry's
    serverName, else the Slack plugin's default."""
    for entry in _claude_slack_entries(runner, credentials_path):
        if entry.get("serverName"):
            return entry["serverName"]
    return SLACK_MCP_DEFAULT_SERVER


def claude_code_slack_token(now=None, runner=None, credentials_path=None):
    """(token, err) from Claude Code's Slack MCP login. Read-only: never refreshes."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    entries = [
        v for v in _claude_slack_entries(runner, credentials_path)
        if v.get("accessToken")
    ]
    if not entries:
        return "", SLACK_NO_TOKEN
    entries.sort(key=lambda v: not (v.get("expiresAt") or v.get("refreshToken")))
    expired = False
    for entry in entries:
        expires_at = entry.get("expiresAt")
        if isinstance(expires_at, (int, float)) and expires_at / 1000 < now.timestamp():
            expired = True
            continue
        return entry["accessToken"], ""
    return "", SLACK_TOKEN_EXPIRED if expired else SLACK_NO_TOKEN


def slack_token(now=None):
    """(token, err): SLACK_USER_TOKEN from env/.env, else Claude Code's login."""
    token = _env_value("SLACK_USER_TOKEN")
    if token:
        return token, ""
    return claude_code_slack_token(now)


def slack_token_source(now=None):
    """Where the Slack token comes from: "env" (SLACK_USER_TOKEN exported in the shell),
    "dotenv" (SLACK_USER_TOKEN in .env), "claude" (Claude Code login), "expired", or ""."""
    if os.environ.get(_helper.SLACK_USER_TOKEN_KEY):
        return "env"
    if read_env_file(workspace_env_path()).get(_helper.SLACK_USER_TOKEN_KEY):
        return "dotenv"
    token, err = claude_code_slack_token(now)
    if token:
        return "claude"
    return "expired" if err == SLACK_TOKEN_EXPIRED else ""


SLACK_SOURCE_LABELS = {
    "env": "SLACK_USER_TOKEN (shell env)", "dotenv": "SLACK_USER_TOKEN (.env)",
    "claude": "Claude Code login", "expired": "Claude Code login expired", "": "not signed in",
}


SLACK_CHANNELS_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-slack-channels.json"
SLACK_SEARCH_MAX_PAGES = 5
REVIEW_CHANNEL_SORTS = ("activity", "name")
REVIEW_CHANNEL_SORT_PREF = "review_channel_sort"
SLACK_ACTIVITY_SOURCE_LABELS = {"search": "your posts", "last_read": "read markers"}


def slack_reviews_cache_path():
    raw = os.environ.get("SB_AGENTS_SLACK_REVIEWS_CACHE", "").strip()
    return Path(raw) if raw else SLACK_REVIEWS_CACHE_FILE


def fresh_review_store():
    return {"version": 1, "identity": {}, "channels": {}, "requests": {}, "prs": {},
            "threads": {}}


def load_review_store(path=None):
    store = fresh_review_store()
    try:
        data = json.loads((path or slack_reviews_cache_path()).read_text())
    except (OSError, ValueError):
        return store
    if not isinstance(data, dict):
        return store
    for key in ("identity", "channels", "requests", "prs", "threads"):
        if isinstance(data.get(key), dict):
            store[key] = data[key]
    if "threads" not in data:
        # pre-threads store: re-read the lookback window once to backfill
        for entry in store["channels"].values():
            if isinstance(entry, dict):
                entry["last_ts"] = ""
    return store


def save_review_store(store, path=None, now=None, live_urls=None):
    """Prune expired requests/threads and orphaned PR entries, then write atomically.

    Threads of PRs in live_urls outlive the lookback; live_urls=None keeps every thread.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cutoff = now.timestamp() - SLACK_REVIEW_LOOKBACK_DAYS * 86400
    if live_urls is not None:
        store["threads"] = {
            url: t for url, t in store["threads"].items()
            if float(t.get("ts") or 0) >= cutoff or url in live_urls
        }
    store["requests"] = {
        url: req for url, req in store["requests"].items()
        if float(req.get("ts") or 0) >= cutoff
    }
    store["prs"] = {
        url: pr for url, pr in store["prs"].items() if url in store["requests"]
    }
    path = path or slack_reviews_cache_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(store))
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def prune_unlisted_channels(store, channels):
    """Drop sync state, requests and threads from channels no longer configured, so a
    channel removed in Settings stops feeding "Assigned to me" on the next fetch."""
    keep = set(channels)
    store["channels"] = {k: v for k, v in store["channels"].items() if k in keep}
    for key in ("requests", "threads"):
        store[key] = {
            url: v for url, v in store[key].items() if v.get("channel") in keep
        }


def slack_api_get(method, params, token, timeout=15):
    req = urllib.request.Request(
        f"{SLACK_API_URL}{method}?{urllib.parse.urlencode(params)}",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def slack_whoami(token, api_get=slack_api_get):
    """(label, err): "@user (team)" from auth.test, else the Slack error."""
    try:
        data = api_get("auth.test", {}, token)
    except Exception as exc:  # noqa: BLE001 - network/URL errors become a status line
        return "", _first_line(exc, "slack unreachable")
    if not data.get("ok"):
        return "", str(data.get("error") or "slack error")
    return f"@{data.get('user') or '?'} ({data.get('team') or '?'})", ""


def parse_review_request(text):
    """Parse a "PR review request" Slack post; None when it isn't one."""
    pr = PR_URL_RE.search(text or "")
    reviewers_line = REVIEWERS_LINE_RE.search(text or "")
    if not pr or not reviewers_line:
        return None
    requested_by = REQUESTED_BY_RE.search(text)
    return {
        "url": pr.group(0),
        "owner": pr.group(1),
        "repo": pr.group(2),
        "number": int(pr.group(3)),
        "reviewers": SLACK_USER_RE.findall(reviewers_line.group(1)),
        "requested_by": requested_by.group(1) if requested_by else "",
    }


def _slack_call(store, api_get, method, params, token):
    team_id = store["identity"].get("team_id")
    if team_id:
        params = {**params, "team_id": team_id}
    return api_get(method, params, token)


def slack_channels_cache_path():
    raw = os.environ.get("SB_AGENTS_SLACK_CHANNELS_CACHE", "").strip()
    return Path(raw) if raw else SLACK_CHANNELS_CACHE_FILE


def empty_channel_dir():
    return {"version": 1, "fetched_at": None, "user_id": "", "team_id": "", "channels": [],
            "enriched_at": None, "activity_sources": []}


def load_channel_dir(path=None):
    cache = empty_channel_dir()
    try:
        data = json.loads((path or slack_channels_cache_path()).read_text())
    except (OSError, ValueError):
        return cache
    if not isinstance(data, dict) or not isinstance(data.get("channels"), list):
        return cache
    for key in cache:
        if key in data and key != "channels":
            cache[key] = data[key]
    cache["channels"] = [c for c in data["channels"] if isinstance(c, dict) and c.get("id")]
    if not isinstance(cache["activity_sources"], list):
        cache["activity_sources"] = []
    return cache


def save_channel_dir(cache, path=None):
    path = path or slack_channels_cache_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(cache))
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def clear_channel_dir(path=None):
    try:
        (path or slack_channels_cache_path()).unlink()
    except OSError:
        pass


def channel_activity(chan):
    """(source, epoch secs) from the strongest signal present, else None."""
    for source, key in (("you", "own_last_ts"), ("read", "last_read"),
                        ("updated", "updated"), ("created", "created")):
        if chan.get(key):
            return source, float(chan[key])
    return None


def sort_review_channels(channels, mode):
    by_name = sorted(channels, key=lambda c: (c.get("name") or "").lower())
    if mode != "activity":
        return by_name

    def key(chan):
        act = channel_activity(chan)
        return (act is None, -(act[1] if act else 0))

    return sorted(by_name, key=key)


def filter_review_channels(rows, query, haystack):
    kept = [r for r in rows if fuzzy_match(query, haystack(r))]
    if query:
        kept.sort(key=lambda r: fuzzy_rank(query, haystack(r)))
    return kept


def _epoch_or_none(value):
    try:
        return float(value) if value else None
    except (TypeError, ValueError):
        return None


def enrich_channel_activity(cache, token, user_id, api_get=slack_api_get, sleep=time.sleep,
                            progress=None, deadline_secs=180):
    """Fill own_last_ts (search.messages) and last_read (conversations.info) in place on
    cache["channels"]; returns the sources that worked. Partial results survive the deadline."""
    store = {"identity": {"team_id": cache.get("team_id") or ""}}
    channels = cache["channels"]
    by_id = {c["id"]: c for c in channels}
    sources = []
    started = time.monotonic()

    latest, search_ok = {}, False
    for page in range(1, SLACK_SEARCH_MAX_PAGES + 1):
        params = {"query": f"from:<@{user_id}>", "sort": "timestamp", "sort_dir": "desc",
                  "count": 100, "page": page}
        try:
            data = _slack_call(store, api_get, "search.messages", params, token)
        except Exception:  # noqa: BLE001 - search is best-effort
            break
        if not data.get("ok"):
            break
        search_ok = True
        messages = data.get("messages") or {}
        matches = messages.get("matches") or []
        if not matches:
            break
        for match in matches:
            cid = (match.get("channel") or {}).get("id")
            ts = _epoch_or_none(match.get("ts"))
            if cid and ts and ts > latest.get(cid, 0):
                latest[cid] = ts
        if page >= int((messages.get("paging") or {}).get("pages") or 1):
            break
    if search_ok:
        for cid, ts in latest.items():
            if cid in by_id:
                by_id[cid]["own_last_ts"] = ts
        sources.append("search")

    def read_marker(cid):
        for attempt in range(2):
            try:
                data = _slack_call(store, api_get, "conversations.info", {"channel": cid}, token)
            except urllib.error.HTTPError as exc:
                if exc.code != 429 or attempt:
                    return None
                try:
                    wait = int((exc.headers or {}).get("Retry-After") or 5)
                except (TypeError, ValueError):
                    wait = 5
                sleep(min(wait, 30))
                continue
            except Exception:  # noqa: BLE001
                return None
            if not data.get("ok"):
                return None
            return _epoch_or_none((data.get("channel") or {}).get("last_read"))
        return None

    got_read = False
    for done, chan in enumerate(channels, 1):
        if time.monotonic() - started > deadline_secs:
            break
        marker = read_marker(chan["id"])
        if marker is not None:
            chan["last_read"] = marker
            got_read = True
        if progress:
            progress(done, len(channels))
    if got_read:
        sources.append("last_read")
    cache["enriched_at"] = time.time()
    cache["activity_sources"] = sources
    return sources


def list_slack_channels(store, token, api_get=slack_api_get):
    """(channels, err): [{"name", "id", "is_private", "created", "updated", "last_read",
    "own_last_ts"}] for every channel the user is in, sorted by name. A non-ok page
    returns ([], error)."""
    found, cursor = [], ""
    for _ in range(SLACK_CONVERSATIONS_MAX_PAGES):
        params = {
            "types": "public_channel,private_channel", "exclude_archived": "true",
            "limit": 1000,
        }
        if cursor:
            params["cursor"] = cursor
        data = _slack_call(store, api_get, "users.conversations", params, token)
        if not data.get("ok"):
            return [], str(data.get("error") or "slack error")
        for chan in data.get("channels") or []:
            found.append({
                "name": chan.get("name") or chan.get("id") or "",
                "id": chan.get("id") or "",
                "is_private": bool(chan.get("is_private")),
                "created": _epoch_or_none(chan.get("created")),
                "updated": (_epoch_or_none(chan.get("updated")) or 0) / 1000 or None,
                "last_read": None,
                "own_last_ts": None,
            })
        cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
        if not cursor:
            break
    return sorted(found, key=lambda c: c["name"].lower()), ""


def _ensure_identity(store, token, user_id, api_get):
    """Fill identity once via auth.test + auth.teams.list; returns an error or ''."""
    ident = store["identity"]
    if ident.get("team_id") and (ident.get("user_id") or user_id):
        return ""
    auth = api_get("auth.test", {}, token)
    if not auth.get("ok"):
        return str(auth.get("error") or "slack error")
    team_id = auth.get("team_id") or ""
    teams = api_get("auth.teams.list", {}, token)
    if teams.get("ok") and teams.get("teams"):
        team_id = teams["teams"][0].get("id") or team_id
    ident.update({"user_id": auth.get("user_id") or "", "team_id": team_id})
    return ""


def _resolve_channels(store, names, token, api_get):
    """Resolve channel names to IDs; returns (unresolved_names, error)."""
    chans = store["channels"]
    pending = []
    for name in names:
        if name in chans:
            continue
        if SLACK_CHANNEL_ID_RE.match(name):
            chans[name] = {"id": name, "last_ts": ""}
        else:
            pending.append(name)
    if not pending:
        return [], ""
    cursor = ""
    for _ in range(SLACK_CONVERSATIONS_MAX_PAGES):
        params = {
            "types": "public_channel,private_channel", "exclude_archived": "true",
            "limit": 1000,
        }
        if cursor:
            params["cursor"] = cursor
        data = _slack_call(store, api_get, "users.conversations", params, token)
        if not data.get("ok"):
            return pending, str(data.get("error") or "slack error")
        for chan in data.get("channels") or []:
            if chan.get("name") in pending:
                chans[chan["name"]] = {"id": chan["id"], "last_ts": ""}
                pending.remove(chan["name"])
        cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
        if not cursor or not pending:
            break
    return pending, ""


def _slack_permalink(channel_id, ts):
    base = (_env_value("SLACK_WORKSPACE_URL") or "").strip().rstrip("/") or "https://app.slack.com"
    return f"{base}/archives/{channel_id}/p{ts.replace('.', '')}"


SLACK_PERMALINK_RE = re.compile(r"slack\.com/archives/([A-Z0-9]+)/p(\d{10})(\d{6})")
SLACK_THREAD_MAX_PAGES = 5
SLACK_MENTION_RE = re.compile(r"<([^<>]+)>")


def slack_thread_ref(pr):
    """(channel_id, thread_ts) for a PR row's Slack thread, or None."""
    m = SLACK_PERMALINK_RE.search(pr.get("slack_permalink") or "")
    if not m:
        return None
    return m.group(1), pr.get("slack_ts") or f"{m.group(2)}.{m.group(3)}"


def slack_api_post(method, params, token, timeout=15):
    req = urllib.request.Request(
        f"{SLACK_API_URL}{method}",
        data=urllib.parse.urlencode(params).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_slack_thread(channel_id, thread_ts, token, api_get=slack_api_get):
    """(messages oldest-first, err) for a thread via conversations.replies."""
    messages, cursor = [], ""
    try:
        for _ in range(SLACK_THREAD_MAX_PAGES):
            params = {"channel": channel_id, "ts": thread_ts, "limit": 200}
            if cursor:
                params["cursor"] = cursor
            data = api_get("conversations.replies", params, token)
            if not data.get("ok"):
                return [], str(data.get("error") or "slack error")
            messages.extend(data.get("messages") or [])
            cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
            if not data.get("has_more") or not cursor:
                break
    except Exception as exc:  # noqa: BLE001 - network/URL errors become a status line
        return [], _first_line(exc, "slack unreachable")
    messages.sort(key=lambda m: float(m.get("ts") or 0))
    return messages, ""


def slack_user_names(user_ids, token, cache, api_get=slack_api_get):
    """{id: display name} for `user_ids`; `cache` is filled in place."""
    for uid in user_ids:
        if uid in cache:
            continue
        name = uid
        try:
            data = api_get("users.info", {"user": uid}, token)
            if data.get("ok"):
                user = data.get("user") or {}
                profile = user.get("profile") or {}
                name = (
                    profile.get("display_name") or profile.get("real_name")
                    or user.get("name") or uid
                )
        except Exception:  # noqa: BLE001 - a failed lookup falls back to the raw id
            pass
        cache[uid] = name
    return {uid: cache[uid] for uid in user_ids}


def _slack_token_plain(body, names):
    target, _, label = body.partition("|")
    if target.startswith("@"):
        return "@" + (label or names.get(target[1:], target[1:]))
    if target.startswith("#"):
        return "#" + (label or target[1:])
    if target.startswith("!subteam^"):
        return label if label.startswith("@") else "@" + (label or "group")
    if target.startswith("!date^"):
        return label or target
    if target.startswith("!"):
        return "@" + (label or target[1:])
    return f"{label} ({target})" if label else target


def slack_text_to_plain(text, names):
    """Slack mrkdwn tokens (mentions, links, entities) to readable plain text."""
    out = SLACK_MENTION_RE.sub(lambda m: _slack_token_plain(m.group(1), names), text or "")
    out = out.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return strip_control_chars(out, keep="\n")


def slack_message_author(msg, names):
    if msg.get("user"):
        return names.get(msg["user"], msg["user"])
    return msg.get("username") or (msg.get("bot_profile") or {}).get("name") or "bot"


def slack_thread_lines(messages, names, width, now):
    """Modal lines [(segments, attr)] for a thread, same shape as the Jira comments."""
    if not messages:
        return [([("(no messages)", "muted")], 0)]
    lines = []
    for msg in messages:
        age = _jira.age_text(float(msg.get("ts") or 0), now)
        lines.append(([(f"{slack_message_author(msg, names)} · {age}", "emphasis")], 0))
        for raw in slack_text_to_plain(msg.get("text"), names).split("\n"):
            for chunk in wrap_cells(raw, width - 2):
                lines.append(([("  ", ""), (chunk, "")], 0))
        for f in msg.get("files") or []:
            label = f.get("name") or f.get("title") or "file"
            lines.append(([("  ", ""), (f"[file: {label}]", "muted")], 0))
        reactions = msg.get("reactions") or []
        if reactions:
            summary = "  ".join(f":{r.get('name')}: {r.get('count', 0)}" for r in reactions)
            lines.append(([("  ", ""), (summary, "muted")], 0))
        lines.append(([("", "")], 0))
    return lines


def _thread_wins(prev, ts_val, is_request):
    if not prev:
        return True
    if prev.get("is_request") and not is_request:
        return False
    if is_request and not prev.get("is_request"):
        return True
    return ts_val > float(prev["ts"])


def _sync_channel(store, name, token, user_id, now, api_get):
    entry = store["channels"][name]
    floor = now.timestamp() - SLACK_REVIEW_LOOKBACK_DAYS * 86400
    last_ts = entry.get("last_ts") or ""
    oldest = last_ts if last_ts and float(last_ts) > floor else f"{floor:.6f}"
    newest = last_ts
    cursor = ""
    complete = False
    for _ in range(SLACK_HISTORY_MAX_PAGES):
        params = {"channel": entry["id"], "oldest": oldest, "limit": 200}
        if cursor:
            params["cursor"] = cursor
        data = _slack_call(store, api_get, "conversations.history", params, token)
        if not data.get("ok"):
            return str(data.get("error") or "slack error")
        for msg in data.get("messages") or []:
            ts = str(msg.get("ts") or "")
            try:
                ts_val = float(ts)
            except ValueError:
                continue
            if ts_val > float(newest or 0):
                newest = ts
            text = msg.get("text") or ""
            req = parse_review_request(text)
            permalink = _slack_permalink(entry["id"], ts)
            for url in {m.group(0) for m in PR_URL_RE.finditer(text)}:
                if _thread_wins(store["threads"].get(url), ts_val, req is not None):
                    store["threads"][url] = {
                        "channel": name, "ts": ts, "permalink": permalink,
                        "is_request": req is not None,
                    }
            if not req or user_id not in req["reviewers"]:
                continue
            prev = store["requests"].get(req["url"])
            if prev and float(prev["ts"]) >= ts_val:
                continue
            store["requests"][req["url"]] = {
                "channel": name, "ts": ts, "permalink": permalink,
                "requested_by": req["requested_by"],
            }
        cursor = (data.get("response_metadata") or {}).get("next_cursor") or ""
        if not data.get("has_more") or not cursor:
            complete = True
            break
    # History is newest-first, so advancing last_ts after a sync that ran out
    # of its page budget would skip the older pages for good: only advance
    # once every page was read, and let the next sync pick up where this one
    # stopped.
    if complete:
        entry["last_ts"] = newest
    return ""


def sync_slack_requests(store, channels, token, user_id, now=None,
                        api_get=slack_api_get):
    """Pull new channel history into store["requests"]. Returns an error or ''."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        err = _ensure_identity(store, token, user_id, api_get)
        if err:
            return err
        user_id = user_id or store["identity"].get("user_id", "")
        missing, err = _resolve_channels(store, channels, token, api_get)
        if err:
            return err
        for name in channels:
            if name in store["channels"]:
                err = _sync_channel(store, name, token, user_id, now, api_get)
                if err:
                    return err
        return f"unknown Slack channel: {missing[0]}" if missing else ""
    except Exception as exc:  # noqa: BLE001 - the dashboard must never crash on a fetch
        return _first_line(exc, "slack failed")


PR_STATE_GRAPHQL_FIELDS = (
    "headRefName reviewDecision mergeable "
    "reviewThreads(first:100) { totalCount nodes { isResolved } } "
    "commits(last:1) { nodes { commit { statusCheckRollup { state } } } }"
)


def _graphql_query(urls):
    parts = []
    for i, url in enumerate(urls):
        owner, repo, number = PR_URL_RE.search(url).groups()
        parts.append(
            f'p{i}: repository(owner:"{owner}", name:"{repo}") {{ '
            f"pullRequest(number: {int(number)}) {{ number url title isDraft "
            f"state createdAt updatedAt author {{ login }} "
            f"{PR_STATE_GRAPHQL_FIELDS} }} }}"
        )
    return "query { " + " ".join(parts) + " }"


def _graphql_pr_states(urls, runner):
    """{url: pullRequest dict or None}, or None when gh failed."""
    try:
        proc = runner(
            ["gh", "api", "graphql", "-f", f"query={_graphql_query(urls)}"],
            capture_output=True, text=True, timeout=30,
        )
        data = json.loads(proc.stdout or "{}").get("data")
    except Exception:  # noqa: BLE001 - treated as a gh failure by the caller
        return None
    if proc.returncode != 0 and not isinstance(data, dict):
        return None
    data = data or {}
    return {
        url: ((data.get(f"p{i}") or {}).get("pullRequest"))
        for i, url in enumerate(urls)
    }


def pr_state_fields(node):
    """
    CI / review / mergeability fields from a pullRequest GraphQL node.
    Every value is None (threads: 0) when the node lacks it, so old
    caches and partial responses render as "unknown", never crash.
    """
    node = node or {}
    threads = node.get("reviewThreads") or {}
    nodes = [t for t in (threads.get("nodes") or []) if isinstance(t, dict)]
    unresolved = sum(1 for t in nodes if t.get("isResolved") is False)
    total = threads.get("totalCount")
    if isinstance(total, int) and total > len(nodes):
        # beyond the first page we can't tell resolved from open: count them all
        unresolved += total - len(nodes)
    commits = (node.get("commits") or {}).get("nodes") or [{}]
    commit = (commits[0] or {}).get("commit") or {}
    rollup = commit.get("statusCheckRollup") or {}
    return {
        "head_ref": node.get("headRefName") or None,
        "review_decision": node.get("reviewDecision") or None,
        "mergeable": node.get("mergeable") or None,
        "ci": rollup.get("state") or None,
        "unresolved_threads": unresolved,
    }


def attach_pr_states(prs_by_kind, runner=subprocess.run):
    """
    Stamp pr_state_fields onto every PR dict (issues excluded), batching
    one gh GraphQL call per GRAPHQL_BATCH URLs. The same URL in several
    kinds gets stamped in each; a failed batch leaves its dicts untouched.
    """
    by_url = {}
    for kind in PR_KINDS:
        for pr in prs_by_kind.get(kind, []):
            url = pr.get("url") or ""
            if pr.get("is_issue") or not PR_URL_RE.search(url):
                continue
            by_url.setdefault(url, []).append(pr)
    urls = list(by_url)
    for start in range(0, len(urls), GRAPHQL_BATCH):
        batch = urls[start:start + GRAPHQL_BATCH]
        states = _graphql_pr_states(batch, runner)
        if states is None:
            continue
        for url in batch:
            node = states.get(url)
            if node is None:
                continue
            fields = pr_state_fields(node)
            for pr in by_url[url]:
                pr.update(fields)
    return prs_by_kind


pr_states_by_url = pr_lookup_by_url


def _pr_entry(pr, state, stamp):
    return {
        "title": pr.get("title") or "",
        "author": (pr.get("author") or {}).get("login") or "",
        "is_draft": bool(pr.get("isDraft")),
        "created": pr.get("createdAt") or "",
        "updated": pr.get("updatedAt") or "",
        "state": state, "checked_at": stamp,
    }


def _fallback_pr_entry(url, req, stamp):
    owner, repo, number = PR_URL_RE.search(url).groups()
    posted = _iso_utc(req["ts"])
    return {
        "title": f"{owner}/{repo}#{number} (review requested in #{req['channel']})",
        "author": "", "is_draft": False, "created": posted, "updated": posted,
        "state": "UNKNOWN", "checked_at": stamp,
    }


def refresh_slack_pr_state(store, gh_prs, now=None, runner=subprocess.run):
    """Fill store["prs"] for tracked requests, spending gh calls only when needed."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    stamp = _iso_utc(now.timestamp())
    known_open = {p["url"]: p for kind in PR_KINDS for p in gh_prs.get(kind, [])}
    prs = store["prs"]
    stale = []
    for url in store["requests"]:
        if url in known_open:
            item = known_open[url]
            prs[url] = {
                "title": item["title"], "author": item["author"],
                "is_draft": item["is_draft"], "created": item["created"],
                "updated": item["updated"], "state": "OPEN", "checked_at": stamp,
            }
        elif url not in prs or prs[url].get("state") in ("OPEN", "UNKNOWN"):
            stale.append(url)
    for start in range(0, len(stale), GRAPHQL_BATCH):
        batch = stale[start:start + GRAPHQL_BATCH]
        states = _graphql_pr_states(batch, runner)
        for url in batch:
            if states is None:
                if url not in prs:
                    prs[url] = _fallback_pr_entry(url, store["requests"][url], stamp)
            elif states[url] is None:
                prs[url] = {**prs.get(url, _fallback_pr_entry(
                    url, store["requests"][url], stamp)),
                    "state": "MISSING", "checked_at": stamp}
            else:
                pr = states[url]
                prs[url] = _pr_entry(pr, pr.get("state") or "UNKNOWN", stamp)


def slack_assigned_items(store):
    """PR dicts for tracked review requests that are still open (or unverified)."""
    items = []
    for url, req in store["requests"].items():
        entry = store["prs"].get(url)
        if not entry or entry.get("state") not in ("OPEN", "UNKNOWN"):
            continue
        owner, repo, number = PR_URL_RE.search(url).groups()
        items.append({
            "id": url, "kind": "assigned", "repo": f"{owner}/{repo}",
            "repo_short": repo, "number": int(number), "title": entry["title"],
            "url": url, "author": entry["author"], "is_draft": entry["is_draft"],
            "is_issue": False, "created": entry["created"],
            "updated": entry["updated"], "via": "slack",
            "slack_channel": req["channel"],
            "slack_permalink": req.get("permalink") or "", "slack_ts": req["ts"],
        })
    items.sort(key=lambda p: p["created"], reverse=True)
    return items


def merge_slack_assigned(prs, slack_items):
    """Fold Slack-sourced PRs into prs["assigned"]; my own PRs never qualify."""
    known = {p["url"] for p in prs.get("assigned", [])}
    known.update(p["url"] for p in prs.get("mine", []))
    extra = []
    for item in slack_items:
        if item["url"] not in known:
            known.add(item["url"])
            extra.append(item)
    prs["assigned"] = sorted(
        extra + prs.get("assigned", []), key=lambda p: p["created"], reverse=True
    )
    return prs


def attach_slack_threads(prs, store):
    """Stamp the known Slack thread onto every PR dict."""
    for kind in PR_KINDS:
        for pr in prs[kind]:
            info = store["threads"].get(pr["url"]) or store["requests"].get(pr["url"])
            if info:
                pr["slack_permalink"] = info.get("permalink") or ""
                pr["slack_channel"] = info["channel"]
                pr["slack_ts"] = info["ts"]
    return prs


def fetch_all_prs():
    """(prs_by_kind, gh_err, slack_err). Never raises."""
    prs, gh_err = {}, ""
    for kind in PR_KINDS:
        prs[kind], err = fetch_prs(kind)
        gh_err = gh_err or err
    channels, user_id = review_channel_config()
    slack_err = ""
    if channels:
        try:
            now = datetime.datetime.now(datetime.timezone.utc)
            store = load_review_store()
            prune_unlisted_channels(store, channels)
            token, slack_err = slack_token(now)
            if token:
                slack_err = sync_slack_requests(store, channels, token, user_id, now)
            refresh_slack_pr_state(store, prs, now)
            attach_slack_threads(prs, store)
            live_urls = None if gh_err else {p["url"] for k in PR_KINDS for p in prs[k]}
            save_review_store(store, now=now, live_urls=live_urls)
            merge_slack_assigned(prs, slack_assigned_items(store))
        except Exception as exc:  # noqa: BLE001 - the dashboard must never crash on a fetch
            slack_err = slack_err or _first_line(exc, "slack failed")
    attach_pr_states(prs)
    return prs, gh_err, slack_err


def pr_age(created_iso, now=None):
    """Short age string: 5m, 3h, 2d, 3w, 4mo."""
    if not created_iso:
        return ""
    try:
        dt = datetime.datetime.fromisoformat(created_iso.replace("Z", "+00:00"))
    except ValueError:
        return ""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 3600:
        return f"{secs // 60}m"
    if secs < 86400:
        return f"{secs // 3600}h"
    days = secs // 86400
    if days < 14:
        return f"{days}d"
    if days < 60:
        return f"{days // 7}w"
    return f"{days // 30}mo"


def _pr_matches(pr, query):
    hay = " ".join((
        pr["repo"], pr["title"], pr["author"], f"#{pr['number']}",
        pr.get("slack_channel", ""), pr.get("jobs_text", ""), pr.get("jira_text", ""),
    ))
    return search_matches(
        query, hay, matcher=lambda term, hay_: term.lower() in hay_.lower()
    )


PRS_CACHE_FILE = Path.home() / ".claude" / "aiw-agents-prs.json"


def prs_cache_path():
    raw = os.environ.get("SB_AGENTS_PRS_CACHE", "").strip()
    return Path(raw) if raw else PRS_CACHE_FILE


def load_prs_cache(path=None):
    """(prs_by_kind, fetched_at_iso) from the on-disk cache, else None."""
    try:
        data = json.loads((path or prs_cache_path()).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("mine"), list) or not isinstance(
        data.get("review"), list
    ):
        return None
    prs = {
        k: data[k] if isinstance(data.get(k), list) else [] for k in PR_KINDS
    }
    stamp = data.get("fetched_at")
    return prs, stamp if isinstance(stamp, str) else ""


def save_prs_cache(prs, path=None, now=None):
    """Atomic write; returns the ISO timestamp written. Never raises."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    path = path or prs_cache_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(
            {"fetched_at": stamp, **{k: prs.get(k, []) for k in PR_KINDS}}))
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
    return stamp


def read_pr_pins(jobs_dir):
    """(pinned_urls, current_urls, active_urls) from pr-pins.json;
    ([], [], []) if unusable."""
    try:
        data = json.loads((Path(jobs_dir) / "pr-pins.json").read_text())
    except (OSError, ValueError):
        return [], [], []
    if not isinstance(data, dict):
        return [], [], []
    pinned, current = data.get("pinned"), data.get("current")
    active = data.get("active") or []
    if not isinstance(pinned, list) or not isinstance(current, list) or not isinstance(
        active, list
    ):
        return [], [], []
    return list(pinned), list(current), list(active)


def write_pr_pins(jobs_dir, pinned, current, active=()):
    with open(Path(jobs_dir) / "pr-pins.json", "w") as f:
        json.dump(
            {"pinned": list(pinned), "current": list(current), "active": list(active)},
            f,
        )


def sort_jobs_running_first(enriched):
    """Live states first (blocked, working, idle, stale, then terminal),
    newest created first within a rank."""
    by_created = sorted(enriched, key=lambda e: e["created"], reverse=True)
    return sorted(by_created, key=lambda e: state_rank(e["state"]))


def _pr_job_children(url, job_links, jobs_by_id):
    return sort_jobs_running_first(
        [jobs_by_id[j] for j in job_links.get(url, []) if j in jobs_by_id]
    )


def _pr_job_row(url, e, source="manual"):
    return {
        "source": source,
        "kind": ROW_PR_JOB, "id": f"prjob:{url}:{e['id']}", "job_id": e["id"],
        "pr_url": url, "selectable": True, "name": e["name"],
        "state": e["state"], "backend": e.get("backend", "claude"),
        "session_id": e.get("session_id", ""), "cwd": e.get("cwd", ""),
        "category": e["category"], "age": e["age"],
        "date_display": e["date_display"],
    }


def build_pr_rows(prs, filter_query="", loading=False, pinned=(), current=(),
                  active=(), job_links=None, jobs_by_id=None, expanded_prs=(),
                  job_sources=None, jira_keys=None):
    """
    Pinned section (when non-empty), then one section per PR kind. PRs with
    linked jobs carry job_count; expanded ones are followed by one
    ROW_PR_JOB child per job.
    """
    pinned, current, active = set(pinned), set(current), set(active)
    job_links = job_links or {}
    jobs_by_id = jobs_by_id or {}
    job_sources = job_sources or {}
    expanded_prs = set(expanded_prs)
    seen = set()
    per_kind = {}
    for kind in PR_KINDS:
        items = prs.get(kind, [])
        items = [p for p in items if p["url"] not in seen]
        seen.update(p["url"] for p in prs.get(kind, []))
        if filter_query:
            items = [
                p for p in items if _pr_matches({
                    **p, "jobs_text": " ".join(
                        f"{e['name']} {e['id']}" for e in
                        _pr_job_children(p["url"], job_links, jobs_by_id)
                    ),
                    "jira_text": " ".join((jira_keys or {}).get(p["url"], [])),
                }, filter_query)
            ]
        per_kind[kind] = items
    if not any(per_kind.values()) and not filter_query:
        if loading:
            return [{"kind": ROW_PR_SECTION, "id": "prsec:loading",
                     "name": "Fetching PRs…", "selectable": False}]
        return [{"kind": ROW_PR_SECTION, "id": "prsec:empty",
                 "name": "No open PRs", "selectable": False}]

    def tier(p):
        return (
            3 if p["url"] in active
            else 2 if p["url"] in current
            else 1 if p["url"] in pinned else 0
        )

    hoisted = []
    for kind in PR_KINDS:
        hoisted.extend(p for p in per_kind[kind] if tier(p))
        per_kind[kind] = [p for p in per_kind[kind] if not tier(p)]
    hoisted.sort(key=lambda p: p["created"], reverse=True)
    hoisted.sort(key=lambda p: -tier(p))

    rows = []
    sections = [(PR_PINNED_SECTION_ID, "Current / pinned", hoisted)] if hoisted else []
    sections += [(f"prsec:{k}", PR_SECTION_TITLES[k], per_kind[k]) for k in PR_KINDS]
    for sec_id, title, items in sections:
        rows.append({"kind": ROW_PR_SECTION, "id": sec_id,
                     "name": f"{title} ({len(items)})", "selectable": False})
        for p in items:
            children = _pr_job_children(p["url"], job_links, jobs_by_id)
            expanded = p["url"] in expanded_prs
            rows.append({
                **p, "kind": ROW_PR, "selectable": True, "tier": tier(p),
                "job_count": len(children), "expanded": expanded,
            })
            if expanded:
                rows.extend(
                    _pr_job_row(
                        p["url"], e,
                        job_sources.get(e["id"], {}).get(p["url"], "manual"),
                    )
                    for e in children
                )
    return rows


def _fit(text, width):
    """Truncate to `width` cells (with an ellipsis) and pad to it."""
    text = text.replace("\n", " ")
    if display_width(text) > width:
        out, used = "", 0
        for c in text:
            cw = char_width(c)
            if used + cw > width - 1:
                break
            out += c
            used += cw
        text = out + "…"
    return text + " " * (width - display_width(text))


def pr_row_parts(row, width, selected=False):
    """(prefix, state, checks, repo, num, age, author, title) with fixed widths."""
    glyph = {3: "⭐", 2: "🔥", 1: "📌"}.get(row.get("tier", 0), "  ")
    jobs_n = row.get("job_count", 0)
    arrow = ("▾" if row.get("expanded") else "▸") if jobs_n else " "
    prefix = glyph + ("●" if selected else " ") + arrow + " "
    if row.get("is_issue"):
        state = "Issue "
    else:
        state = "Draft " if row.get("is_draft") else "Ready "
    checks = pr_checks_text(row) + " "
    repo = _fit(row.get("repo_short", ""), 18) + " "
    num = _fit(f"#{row.get('number', 0)}", 7)
    age = pr_age(row.get("created", "")).rjust(4) + "  "
    author = _fit(row.get("author", ""), 17) + " "
    used = (display_width(prefix) + len(state) + display_width(checks)
            + len(repo) + len(num) + len(age) + len(author))
    title = row.get("title", "").replace("\n", " ")
    if not row.get("is_issue"):
        title = PR_DIFF_GLYPH + " " + title
    if row.get("slack_permalink"):
        title = "💬 " + title
    if jobs_n:
        title += f"  [{jobs_n} job{'s' if jobs_n != 1 else ''}]"
    title_w = max(0, width - used)
    if display_width(title) > title_w:
        title = _fit(title, title_w).rstrip() if title_w else ""
    return prefix, state, checks, repo, num, age, author, title


def pr_thread_button_span(row, width, selected=False):
    """(x0, x1) cells of the 💬 button on a PR row, or None."""
    if row.get("kind") != ROW_PR or not row.get("slack_permalink"):
        return None
    parts = pr_row_parts(row, width, selected)
    if not parts[-1].startswith("💬"):
        return None
    x0 = sum(display_width(p) for p in parts[:-1])
    return x0, x0 + 2


def pr_diff_button_span(row, width, selected=False):
    """(x0, x1) cells of the ± button (glyph + space) on a PR row, or None."""
    if row.get("kind") != ROW_PR or row.get("is_issue"):
        return None
    parts = pr_row_parts(row, width, selected)
    title = parts[-1]
    thread_prefix = "💬 " if title.startswith("💬 ") else ""
    if not title[len(thread_prefix):].startswith(PR_DIFF_GLYPH):
        return None
    x0 = sum(display_width(p) for p in parts[:-1]) + display_width(thread_prefix)
    return x0, x0 + 2


PR_JOB_SOURCE_NOTE = {"jira": " ?suggested", "transcript": " ~transcript"}


def pr_job_row_parts(row, width):
    """(prefix, state, rest) for a job linked under an expanded PR."""
    prefix = "     ├ "
    state = f"{row.get('state', ''):8s} "
    glyph = "⛅ " if row.get("backend") == "devin" else "   "
    note = PR_JOB_SOURCE_NOTE.get(row.get("source"), "")
    rest = f"{glyph}{row.get('job_id', '')[:8]}  {row.get('age', ''):>4}  {row.get('name', '')}{note}"
    rest = fit_cells(rest, max(0, width - len(prefix) - len(state)))
    return prefix, state, rest


def chain_tree_nodes(root_id, root_label, root_state, queue):
    """Display-ordered nodes of a job and everything queued behind it:
    the root, then all queued descendants flat at depth 1 (sequential,
    no nesting).  A multi-parent entry hangs under its first parent."""
    nodes = [{
        "kind": "root", "id": root_id, "qid": "", "depth": 0,
        "label": root_label, "state": root_state, "backend": "", "after": [],
        "paused": False, "error": "",
    }]
    children = {}
    for entry in queue:
        children.setdefault(entry["after"][0], []).append(entry)
    seen = set()
    pending = list(children.get(root_id, []))
    while pending:
        entry = pending.pop(0)
        if entry["id"] in seen:
            continue
        seen.add(entry["id"])
        cat = entry.get("category") or ""
        name = f"[{cat}] {entry.get('name', '')}" if cat else entry.get("name", "")
        error = entry.get("error") or ""
        paused = bool(entry.get("paused"))
        nodes.append({
            "kind": "queued", "id": f"queued:{entry['id']}",
            "qid": entry["id"], "depth": 1, "label": name,
            "state": "failed" if error else "paused" if paused else "queued",
            "backend": entry.get("backend", "claude"),
            "after": list(entry["after"]), "paused": paused, "error": error,
            "model": entry.get("model") or "", "effort": entry.get("effort") or "",
        })
        pending.extend(children.get(f"queued:{entry['id']}", []))

    return nodes


def chain_node_line(node):
    glyph = QUEUED_GLYPH if node["kind"] == "queued" else "●"
    devin = DEVIN_GLYPH + " " if node.get("backend") == "devin" else ""
    tail = ""
    if node.get("error"):
        tail = "  · " + node["error"]
    elif len(node["after"]) > 1:
        tail = f"  · also after {len(node['after']) - 1} more"
    mtext = _queued_model_text(node)
    model = f"  [{mtext}]" if mtext and not node.get("error") else ""
    return f"  {'  ' * node['depth']}{glyph} {node['state']:8s} {devin}{node['label']}{model}{tail}"


def queued_row_parts(row, width):
    """(prefix, state_text, label, tail) for a job queued behind another."""
    prefix = "    " * (row.get("indent") or 0) + "     " + QUEUED_GLYPH + " "
    state_text = f"{row['state']:8s} "
    label = (DEVIN_GLYPH + " " if row.get("backend") == "devin" else "") + row["name"]
    if row.get("error"):
        tail = "  · " + row["error"]
    elif len(row["after"]) > 1:
        tail = f"  · also after {len(row['after']) - 1} more"
    elif row.get("orphan"):
        tail = f"  · after {row['after_primary'][:8]} (job not found)"
    else:
        tail = ""
    mtext = _queued_model_text(row)
    if mtext and not row.get("error"):
        tail = f"  [{mtext}]" + tail
    used = display_width(prefix) + display_width(state_text) + display_width(label)
    return prefix, state_text, label, fit_cells(tail, max(0, width - used))


JOB_PR_MIN_CELLS = 24
JOB_PR_BUTTONS = (("± diff", "_action_pr_diff"), ("R review", "_action_pr_review"), ("F fix", "_action_pr_fix"), ("U loop", "_action_pr_fix_loop"))
JOB_PR_BUTTONS_GAP = 2


def _job_pr_prefix_label(row, width, name_x):
    """The ├ hangs just left of the parent's name column (name_x); left margin when that
    leaves too few cells."""
    if name_x is None or width - name_x < JOB_PR_MIN_CELLS:
        prefix = "    " * (row.get("indent") or 0) + "     ├ "
    else:
        prefix = " " * max(0, name_x - 2) + "├ "
    return prefix, row["name"]


def job_pr_row_parts(row, width, name_x=None, reserve=0):
    """(prefix, label, title) for a PR linked under an expanded job; `reserve` cells at the
    right are kept free for the buttons."""
    prefix, label = _job_pr_prefix_label(row, width, name_x)
    title = ("  " + row["title"]) if row.get("title") else ""
    if row.get("checks"):
        title += "  " + row["checks"]
    title = fit_cells(
        title, max(0, width - display_width(prefix) - display_width(label) - reserve)
    )
    return prefix, label, title


def job_pr_button_spans(row, width, name_x=None):
    """[(x0, x1, method)] for the right-aligned PR-row buttons; [] when the row is too narrow."""
    texts = [f"[{text}]" for text, _ in JOB_PR_BUTTONS]
    total = sum(display_width(t) for t in texts) + JOB_PR_BUTTONS_GAP * (len(texts) - 1)
    prefix, label = _job_pr_prefix_label(row, width, name_x)
    if width - display_width(prefix) - display_width(label) - total < JOB_PR_MIN_CELLS:
        return []
    spans = []
    x = width - 1 - total
    for text, (_, method) in zip(texts, JOB_PR_BUTTONS):
        x1 = x + display_width(text)
        spans.append((x, x1, method))
        x = x1 + JOB_PR_BUTTONS_GAP
    return spans


def pr_titles_from_prs(prs):
    return {p["url"]: p["title"] for items in (prs or {}).values() for p in items}


def format_pr_row_plain(row):
    if row["kind"] == ROW_PR_SECTION:
        return f"   {row['name']}"
    if row["kind"] == ROW_PR_JOB:
        return "".join(pr_job_row_parts(row, 120)).rstrip()
    parts = pr_row_parts(row, 120)
    title = parts[-1].replace(PR_DIFF_GLYPH + " ", "", 1)
    return "".join((*parts[:-1], title)).rstrip()


# ── PR diff & review threads ──────────────────────────────────────────────

class DiffLine(NamedTuple):
    kind: str
    text: str
    path: str
    old_no: Optional[int]
    new_no: Optional[int]


class ReviewComment(NamedTuple):
    id: int
    author: str
    body: str
    created: str
    url: str


class ReviewThread(NamedTuple):
    id: str
    path: str
    line: Optional[int]
    side: str
    resolved: bool
    outdated: bool
    comments: tuple[ReviewComment, ...]


class PrReviewData(NamedTuple):
    title: str
    author: str
    state: str
    is_draft: bool
    head_ref: str
    base_ref: str
    body: str
    additions: int
    deletions: int
    changed_files: int
    threads: tuple[ReviewThread, ...]
    viewer_login: str = ""
    viewer_is_author: bool = False
    review_decision: str = ""
    approvers: tuple[str, ...] = ()
    my_review: str = ""


class ReviewRow(NamedTuple):
    segments: tuple[tuple[str, str], ...]
    thread_id: Optional[str]
    is_header: bool
    file_idx: Optional[int]


DIFF_FILE_RE = re.compile(r"^diff --git a/(.*) b/(.*)$")
DIFF_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
REVIEW_THREAD_MAX_PAGES = 10
REVIEW_THREAD_INDENT = 8
REVIEW_GUTTER_CELLS = 5
REVIEW_DIVIDER_TITLE = "Other review threads"
REVIEW_THREADS_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!,$cursor:String){ "
    "viewer{login} "
    "repository(owner:$owner,name:$name){ pullRequest(number:$number){ "
    "title isDraft state baseRefName headRefName body additions deletions "
    "changedFiles author{login} viewerDidAuthor reviewDecision "
    "latestReviews(first:100){ nodes{ author{login} state } } "
    "reviewThreads(first:100, after:$cursor){ pageInfo{hasNextPage endCursor} "
    "nodes{ id isResolved isOutdated path line originalLine diffSide "
    "comments(first:100){ nodes{ databaseId author{login} body createdAt url } } "
    "} } } } }"
)


def parse_unified_diff(text):
    """DiffLines for a `git diff` / `gh pr diff` text; never raises on odd input."""
    out = []
    path = ""
    old_no = new_no = 0
    old_left = new_left = 0
    lines = (text or "").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    for raw in lines:
        raw = raw.rstrip("\r")
        if raw.startswith("\\"):
            out.append(DiffLine("meta", raw, path, None, None))
            continue
        if old_left > 0 or new_left > 0:
            mark, body = raw[:1], raw[1:]
            if mark == "+":
                out.append(DiffLine("add", body, path, None, new_no))
                new_no += 1
                new_left -= 1
                continue
            if mark == "-":
                out.append(DiffLine("del", body, path, old_no, None))
                old_no += 1
                old_left -= 1
                continue
            if mark in (" ", ""):
                out.append(DiffLine("ctx", body, path, old_no, new_no))
                old_no += 1
                new_no += 1
                old_left -= 1
                new_left -= 1
                continue
            old_left = new_left = 0
        m = DIFF_FILE_RE.match(raw)
        if m:
            old_path, path = m.groups()
            label = path if old_path == path else f"{old_path} → {path}"
            out.append(DiffLine("file", label, path, None, None))
            continue
        m = DIFF_HUNK_RE.match(raw)
        if m:
            old_no, old_left = int(m.group(1)), int(m.group(2) or 1)
            new_no, new_left = int(m.group(3)), int(m.group(4) or 1)
            out.append(DiffLine("hunk", raw, path, None, None))
            continue
        out.append(DiffLine("meta", raw, path, None, None))
    return out


def _gh_call(args, runner, timeout=30):
    """(stdout, err) for a gh invocation; err is "" on success."""
    try:
        proc = runner(
            ["gh", *args], capture_output=True, text=True, timeout=timeout
        )
    except Exception as exc:  # noqa: BLE001 - becomes a status line
        return "", _first_line(exc, "gh failed")
    if proc.returncode != 0:
        return proc.stdout or "", _first_line(
            proc.stderr or proc.stdout or "", "gh failed"
        )
    return proc.stdout or "", ""


def _gh_graphql(query, variables, runner):
    """(data dict, err) for a GraphQL call; variables are passed as typed fields."""
    args = ["api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        if value is None:
            continue
        args += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    stdout, err = _gh_call(args, runner)
    try:
        payload = json.loads(stdout or "{}")
    except ValueError:
        return {}, err or "bad JSON from gh"
    if not isinstance(payload, dict):
        return {}, err or "bad JSON from gh"
    data = payload.get("data")
    errors = payload.get("errors")
    if errors and not isinstance(data, dict):
        first = errors[0] if isinstance(errors, list) and errors else {}
        message = first.get("message") if isinstance(first, dict) else str(errors)
        return {}, _first_line(message or "", "graphql error")
    if err and not isinstance(data, dict):
        return {}, err
    return data or {}, ""


def fetch_pr_diff(url, runner=subprocess.run):
    """(diff text, err) for a PR via `gh pr diff`."""
    stdout, err = _gh_call(["pr", "diff", url], runner, timeout=60)
    return ("", err) if err else (stdout, "")


def _review_comment(node):
    node = node or {}
    return ReviewComment(
        id=int(node.get("databaseId") or 0),
        author=(node.get("author") or {}).get("login") or "ghost",
        body=node.get("body") or "",
        created=node.get("createdAt") or "",
        url=node.get("url") or "",
    )


def pr_review_threads(nodes):
    """ReviewThreads from GraphQL reviewThreads nodes; outdated threads use originalLine."""
    threads = []
    for node in nodes or ():
        if not isinstance(node, dict):
            continue
        line = node.get("line")
        outdated = bool(node.get("isOutdated"))
        if line is None:
            line = node.get("originalLine")
            outdated = True
        comments = tuple(
            _review_comment(c)
            for c in ((node.get("comments") or {}).get("nodes") or ())
        )
        threads.append(ReviewThread(
            id=node.get("id") or "", path=node.get("path") or "", line=line,
            side=node.get("diffSide") or "RIGHT",
            resolved=bool(node.get("isResolved")), outdated=outdated,
            comments=comments,
        ))
    return tuple(threads)


def fetch_pr_review(url, runner=subprocess.run):
    """(PrReviewData or None, err): PR header fields plus every review thread."""
    m = PR_URL_RE.search(url or "")
    if not m:
        return None, "not a PR URL"
    owner, repo, number = m.group(1), m.group(2), int(m.group(3))
    nodes, cursor, pr, viewer = [], None, None, ""
    for _ in range(REVIEW_THREAD_MAX_PAGES):
        data, err = _gh_graphql(
            REVIEW_THREADS_QUERY,
            {"owner": owner, "name": repo, "number": number, "cursor": cursor},
            runner,
        )
        if err:
            return None, err
        node = ((data.get("repository") or {}).get("pullRequest"))
        if not node:
            return None, "PR not found"
        if pr is None:
            pr, viewer = node, (data.get("viewer") or {}).get("login") or ""
        threads = node.get("reviewThreads") or {}
        nodes.extend(threads.get("nodes") or ())
        page = threads.get("pageInfo") or {}
        cursor = page.get("endCursor")
        if not page.get("hasNextPage") or not cursor:
            break
    reviews = [
        ((r.get("author") or {}).get("login") or "", r.get("state") or "")
        for r in ((pr.get("latestReviews") or {}).get("nodes") or ())
        if isinstance(r, dict)
    ]
    return PrReviewData(
        title=pr.get("title") or "",
        author=(pr.get("author") or {}).get("login") or "",
        state=pr.get("state") or "",
        is_draft=bool(pr.get("isDraft")),
        head_ref=pr.get("headRefName") or "",
        base_ref=pr.get("baseRefName") or "",
        body=pr.get("body") or "",
        additions=int(pr.get("additions") or 0),
        deletions=int(pr.get("deletions") or 0),
        changed_files=int(pr.get("changedFiles") or 0),
        threads=pr_review_threads(nodes),
        viewer_login=viewer,
        viewer_is_author=bool(pr.get("viewerDidAuthor")),
        review_decision=pr.get("reviewDecision") or "",
        approvers=tuple(a for a, st in reviews if st == "APPROVED" and a),
        my_review=next((st for a, st in reviews if viewer and a == viewer), ""),
    ), ""


def pr_approval_block(data):
    """Why the viewer can't approve this PR, or "" when they can."""
    if data.viewer_is_author:
        return "You can't approve your own PR"
    if data.my_review == "APPROVED":
        return "You already approved this PR"
    return ""


def approve_pr(url, body, runner=subprocess.run):
    """err ("" on success) after `gh pr review --approve`."""
    args = ["pr", "review", url, "--approve"] + (["--body", body] if body else [])
    return _gh_call(args, runner)[1]


def post_pr_review_reply(owner, repo, number, comment_id, body, runner=subprocess.run):
    """(ReviewComment or None, err) after replying to a review comment."""
    stdout, err = _gh_call([
        "api", f"repos/{owner}/{repo}/pulls/{int(number)}/comments/{comment_id}/replies",
        "-f", f"body={body}",
    ], runner)
    if err:
        return None, err
    try:
        node = json.loads(stdout or "{}")
    except ValueError:
        return None, "bad JSON from gh"
    if not isinstance(node, dict) or not node.get("id"):
        return None, "unexpected reply from gh"
    return ReviewComment(
        id=int(node["id"]),
        author=(node.get("user") or {}).get("login") or "ghost",
        body=node.get("body") or body,
        created=node.get("created_at") or "",
        url=node.get("html_url") or "",
    ), ""


def resolve_pr_review_thread(thread_id, resolved, runner=subprocess.run):
    """err ("" on success) after resolving or reopening a review thread."""
    mutation = "resolveReviewThread" if resolved else "unresolveReviewThread"
    query = (
        f"mutation($id:ID!){{ {mutation}(input:{{threadId:$id}}) "
        "{ thread { isResolved } } }"
    )
    _, err = _gh_graphql(query, {"id": thread_id}, runner)
    return err


def anchor_review_threads(diff_lines, threads):
    """({diff line index: [threads]}, unplaced threads); no line match falls back to the file row."""
    by_line = {}
    file_row = {}
    for i, dl in enumerate(diff_lines):
        if dl.kind == "file":
            file_row.setdefault(dl.path, i)
        elif dl.kind in ("add", "ctx") and dl.new_no is not None:
            by_line.setdefault((dl.path, "RIGHT", dl.new_no), i)
        if dl.kind in ("del", "ctx") and dl.old_no is not None:
            by_line.setdefault((dl.path, "LEFT", dl.old_no), i)
    anchors, unplaced = {}, []
    for thread in threads:
        idx = by_line.get((thread.path, thread.side, thread.line))
        if idx is None:
            idx = file_row.get(thread.path)
        if idx is None:
            unplaced.append(thread)
        else:
            anchors.setdefault(idx, []).append(thread)
    return anchors, unplaced


def _ellipsize(text, cells):
    if display_width(text) <= cells:
        return text
    return fit_cells(text, cells - 1) + "…" if cells > 1 else fit_cells(text, cells)


def _review_location(thread):
    return thread.path if thread.line is None else f"{thread.path}:{thread.line}"


def _review_thread_rows(thread, expanded, width, now, file_idx, show_path=False):
    tid = thread.id
    count = len(thread.comments)
    noun = "comment" if count == 1 else "comments"
    is_open = tid in expanded
    suffix = []
    if thread.resolved:
        suffix.append((" ✓ resolved", "ci.pass"))
    if thread.outdated:
        suffix.append((" ⚠ outdated", "ci.pending"))
    lead = "      ▾ 💬 " if is_open else "      ▸ 💬 "
    where = f"{_review_location(thread)} · " if show_path else ""
    if is_open:
        summary, tone = f"{where}{count} {noun}", "emphasis"
    else:
        first = thread.comments[0] if thread.comments else None
        first_line = (first.body.strip().splitlines() or [""])[0] if first else ""
        who = f"{first.author}: {first_line}" if first else "(empty)"
        summary, tone = f"{where}{count} {noun} · {who}", "muted"
    summary = strip_control_chars(summary, keep="")
    room = width - BTN_CELLS - 1 - display_width(lead) - sum(
        display_width(t) for t, _ in suffix
    )
    segments = [(lead, "thread"), (_ellipsize(summary, max(0, room)), tone), *suffix]
    rows = [ReviewRow(tuple(segments), tid, True, file_idx)]
    if is_open:
        indent = " " * REVIEW_THREAD_INDENT
        body_w = max(1, width - REVIEW_THREAD_INDENT - 2)
        for c in thread.comments:
            age = _jira.age_text(c.created, now)
            head = f"{c.author} · {age}" if age else c.author
            rows.append(ReviewRow(((indent, ""), (head, "emphasis")), tid, False, file_idx))
            for raw in strip_control_chars(c.body, keep="\n").split("\n"):
                for chunk in wrap_cells(raw.expandtabs(4), body_w):
                    rows.append(ReviewRow(((indent, ""), (chunk, "")), tid, False, file_idx))
            rows.append(ReviewRow((("", ""),), tid, False, file_idx))
    return rows


def _review_rule(title, width):
    label = f"── {_ellipsize(title, max(1, width - 5))} "
    return label + "─" * max(0, width - display_width(label))


def pr_review_rows(diff_lines, anchors, unplaced, expanded, width, now):
    """Display rows: diff lines (meta hidden) with threads under their anchors."""
    rows = []
    file_idx = None
    for i, dl in enumerate(diff_lines):
        if dl.kind == "meta":
            continue
        if dl.kind == "file":
            file_idx = len(rows)
            rows.append(ReviewRow(
                ((_review_rule(dl.text, width), "emphasis"),), None, False, file_idx
            ))
        elif dl.kind == "hunk":
            rows.append(ReviewRow(((dl.text, "hunk"),), None, False, file_idx))
        else:
            tone, mark = {"add": ("add", "+"), "del": ("del", "-")}.get(dl.kind, ("", " "))
            number = dl.old_no if dl.kind == "del" else dl.new_no
            gutter = f"{number if number is not None else '':>{REVIEW_GUTTER_CELLS}} "
            text = strip_control_chars(dl.text.expandtabs(4), keep="")
            rows.append(ReviewRow(
                ((gutter, "muted"), (mark, tone), (text, tone)), None, False, file_idx
            ))
        for thread in anchors.get(i, ()):
            rows.extend(_review_thread_rows(thread, expanded, width, now, file_idx))
    if unplaced:
        file_idx = len(rows)
        rows.append(ReviewRow(
            ((_review_rule(REVIEW_DIVIDER_TITLE, width), "emphasis"),), None, False, file_idx
        ))
        for thread in unplaced:
            rows.extend(
                _review_thread_rows(thread, expanded, width, now, file_idx, show_path=True)
            )
    return rows


# ── PR ↔ job links ─────────────────────────────────────────────────────────

PR_SHORTHAND_RE = re.compile(r"(?<![\w/])(?:[\w.-]+/)?([A-Za-z][\w.-]*)#(\d+)\b")
PR_LINK_SOURCES = ("manual", "name", "transcript", "jira")   # priority order
PR_LINK_CONFIDENCE = {"manual": 3, "name": 3, "transcript": 2, "jira": 1}
PR_LINK_GLYPH = {"manual": "", "name": "", "transcript": "~", "jira": "?"}
PR_LINK_MIN_CHOICES = ("any", "medium", "certain")           # → min confidence 1 / 2 / 3


pr_links_cache_path = _helper.pr_links_cache_path
load_pr_links_data = _helper.load_pr_links_data
load_pr_links_cache = _helper.load_pr_links_cache
save_pr_links_cache = _helper.save_pr_links_cache
repo_abbrevs_path = _helper.repo_abbrevs_path
load_repo_abbrev_overrides = _helper.load_repo_abbrev_overrides
save_repo_abbrev_overrides = _helper.save_repo_abbrev_overrides


def canonical_pr_url(owner, repo, number):
    return f"https://github.com/{owner}/{repo}/pull/{int(number)}"


def known_repos_from_prs(prs_by_kind):
    """{repo_short: "owner/repo"} for every repo in the PR cache."""
    known = {}
    for items in (prs_by_kind or {}).values():
        for p in items:
            short, full = p.get("repo_short"), p.get("repo")
            if short and full and "/" in full:
                known.setdefault(short, full)
    return known


def pr_urls_in_text(text, known_repos):
    """
    PR URLs in `text`, in order of appearance, de-duplicated. `repo#N` and
    `owner/repo#N` count only for repos in `known_repos`, so `C#5` or an
    unknown repo never matches.
    """
    found = []
    for m in PR_URL_RE.finditer(text or ""):
        found.append((m.start(), canonical_pr_url(*m.groups())))
    for m in PR_SHORTHAND_RE.finditer(text or ""):
        full = known_repos.get(m.group(1))
        if full:
            owner, _, repo = full.partition("/")
            found.append((m.start(), canonical_pr_url(owner, repo, m.group(2))))
    found.sort(key=lambda t: t[0])
    return list(dict.fromkeys(url for _, url in found))


def _claude_entry_texts(entry):
    """Text a Claude job itself wrote or ran; never tool output."""
    msg = entry.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    blocks = content if isinstance(content, list) else []
    kind = entry.get("type")
    if kind == "user":
        if entry.get("isMeta") or entry.get("isSidechain"):
            return
        if isinstance(content, str):
            yield content
    elif kind != "assistant":
        return
    for b in blocks:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and isinstance(b.get("text"), str):
            yield b["text"]
        elif kind == "assistant" and b.get("type") == "tool_use":
            args = b.get("input")
            if isinstance(args, dict):
                yield from (v for v in args.values() if isinstance(v, str))


def _scan_claude_jsonl(path, offset):
    urls, pos = [], offset
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            for line in iter(f.readline, b""):
                if not line.endswith(b"\n"):
                    break
                pos += len(line)
                if b"/pull/" not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                for text in _claude_entry_texts(entry):
                    urls.extend(
                        canonical_pr_url(*m.groups())
                        for m in PR_URL_RE.finditer(text)
                    )
    except OSError:
        return [], offset
    return list(dict.fromkeys(urls)), pos


def scan_transcript_pr_urls(path, offset):
    """
    (new PR URLs, new offset) for the transcript at `path`. Claude .jsonl
    files are read incrementally from `offset`; Devin .json files are
    rewritten wholesale, so `offset` is their last seen size and a matching
    size skips the parse. Pass 0 to force a full parse.
    """
    path = str(path)
    try:
        if path.endswith(".json"):
            size = os.path.getsize(path)
            if size == offset:
                return [], offset
            urls = []
            for _kind, text in parse_devin_transcript(path):
                urls.extend(
                    canonical_pr_url(*m.groups())
                    for m in PR_URL_RE.finditer(text)
                )
            return list(dict.fromkeys(urls)), size
        return _scan_claude_jsonl(path, offset)
    except OSError:
        return [], offset


def job_transcript_path(job):
    if job.get("backend") == "devin":
        return find_devin_transcript(job.get("sessionId") or job.get("_id")) or None
    path = _helper.transcript_path(job)
    return str(path) if path else None


def scan_devin_db_pr_urls(session_id, after_row_id, db_path=None):
    """
    (PR URLs, last row id) from a Devin session's own user/assistant
    messages and tool-call arguments in sessions.db, newer than
    `after_row_id`. `tool` and `system` nodes are tool output, so skipped.
    Raises sqlite3.Error when the db is missing or unreadable.
    """
    path = Path(db_path or _helper.DEVIN_SESSIONS_DB)
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=0.5)
    try:
        rows = con.execute(
            "SELECT row_id, chat_message FROM message_nodes"
            " WHERE session_id=? AND row_id>? ORDER BY row_id",
            (session_id, after_row_id),
        ).fetchall()
    finally:
        con.close()
    urls, last = [], after_row_id
    for row_id, raw in rows:
        last = row_id
        try:
            msg = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(msg, dict) or msg.get("role") not in ("user", "assistant"):
            continue
        texts = [msg["content"]] if isinstance(msg.get("content"), str) else []
        for call in msg.get("tool_calls") or []:
            args = call.get("arguments") if isinstance(call, dict) else None
            if isinstance(args, dict):
                texts.extend(v for v in args.values() if isinstance(v, str))
        for text in texts:
            urls.extend(
                canonical_pr_url(*m.groups()) for m in PR_URL_RE.finditer(text)
            )
    return list(dict.fromkeys(urls)), last


def _scan_devin_job(job, entry):
    """New scan entry for a Devin job: sessions.db first, ATIF file when the
    db is unavailable. URLs already found survive either route."""
    sid = job.get("sessionId") or job["_id"]
    old = list(entry.get("urls", []))
    key = f"db:{sid}"
    try:
        offset = entry.get("offset", 0) if entry.get("path") == key else 0
        new, last = scan_devin_db_pr_urls(sid, offset)
        return {"path": key, "offset": last,
                "urls": list(dict.fromkeys(old + new))}
    except (sqlite3.Error, OSError):
        pass
    path = find_devin_transcript(sid)
    if not path:
        return None
    # Devin rewrites its .json transcript wholesale, so a rewrite that lands
    # on the same byte length looks unchanged to a size check. Re-parse it
    # every time instead: the URL set is unioned with `old`, so that is
    # idempotent, and this path only runs while sessions.db is unreadable.
    new, size = scan_transcript_pr_urls(path, 0)
    return {"path": path, "offset": size,
            "urls": list(dict.fromkeys(old + new))}


def build_pr_link_scan(jobs, cache):
    """New scan cache after reading what each job's transcript gained."""
    out = {jid: dict(entry) for jid, entry in cache.items()}
    for job in jobs:
        try:
            jid = job["_id"]
            entry = cache.get(jid) or {}
            if job.get("backend") == "devin":
                fresh = _scan_devin_job(job, entry)
                if fresh:
                    out[jid] = fresh
                continue
            path = job_transcript_path(job)
            if not path:
                continue
            same = entry.get("path") == path
            offset = entry.get("offset", 0) if same else 0
            old = list(entry.get("urls", [])) if same else []
            if os.path.getsize(path) < offset:
                offset = 0
            new, new_offset = scan_transcript_pr_urls(path, offset)
            out[jid] = {
                "path": path,
                "offset": new_offset,
                "urls": list(dict.fromkeys(old + new)),
            }
        except Exception:
            continue
    return out


def branch_of_cwd(cwd):
    """Branch checked out in `cwd`, read from .git/HEAD ("" when detached or
    not a repo). A worktree's .git file is followed once."""
    if not cwd:
        return ""
    try:
        git = Path(cwd) / ".git"
        gitdir = git
        if git.is_file():
            line = git.read_text().strip()
            if not line.startswith("gitdir:"):
                return ""
            gitdir = Path(line[len("gitdir:"):].strip())
            if not gitdir.is_absolute():
                gitdir = Path(cwd) / gitdir
        head = (gitdir / "HEAD").read_text().strip()
    except (OSError, ValueError):
        return ""
    prefix = "ref: refs/heads/"
    return head[len(prefix):] if head.startswith(prefix) else ""


def _jira_pr_index(prs):
    """{jira key: {url: pr}} over the cached PRs (issues excluded)."""
    index = {}
    for items in (prs or {}).values():
        for p in items:
            if p.get("is_issue") or not p.get("url"):
                continue
            text = f"{p.get('title', '')} {p.get('head_ref') or ''}"
            for key in _helper.JIRA_KEY_RE.findall(text):
                index.setdefault(key, {})[p["url"]] = p
    return index


def jira_pr_candidates(jobs, sidecar, known_repos, prs):
    """
    {job_id: {url: pr}} of PRs sharing a Jira key with the job (its name,
    prompt or checked-out branch). A job running in a known repo's directory
    only matches that repo's PRs.
    """
    index = _jira_pr_index(prs)
    if not index:
        return {}
    branches = {}
    out = {}
    for job in jobs:
        jid = job["_id"]
        name = _helper.display_name(job, sidecar.get(jid, {}))
        cwd = job.get("cwd") or ""
        if cwd not in branches:
            branches[cwd] = branch_of_cwd(cwd)
        keys = set(_helper.JIRA_KEY_RE.findall(
            f"{name}\n{job.get('intent') or ''}\n{branches[cwd]}"
        ))
        if not keys & index.keys():
            continue
        repo = os.path.basename(cwd.rstrip("/"))
        only_repo = repo if repo in known_repos else None
        found = {}
        for key in keys:
            for url, pr in index.get(key, {}).items():
                if only_repo is None or pr.get("repo_short") == only_repo:
                    found[url] = pr
        if found:
            out[jid] = found
    return out


def job_pr_links(job, meta, scan_urls, known_repos, jira_prs=None):
    """
    {url: source} linked to a job, in priority order (manual, name,
    transcript, jira); the first source wins. prUnlinks drops everything
    but manual links.
    """
    manual = list(meta.get("prLinks") or [])
    name = _helper.display_name(job, meta)
    text = f"{name}\n{job.get('intent') or ''}"
    found = {}
    for source, urls in (
        ("manual", manual),
        ("name", pr_urls_in_text(text, known_repos)),
        ("transcript", scan_urls or []),
        ("jira", jira_prs or {}),
    ):
        for u in urls:
            found.setdefault(u, source)
    unlinked = set(meta.get("prUnlinks") or []) - set(manual)
    return {u: s for u, s in found.items() if u not in unlinked}


def pr_links_map(jobs, sidecar, scan_cache, known_repos, prs=None):
    """({job_id: [urls]}, {url: [job_ids]}, {job_id: {url: source}}), in job order."""
    by_job, by_pr, sources = {}, {}, {}
    jira = jira_pr_candidates(jobs, sidecar, known_repos, prs)
    for job in jobs:
        jid = job["_id"]
        scan = (scan_cache.get(jid) or {}).get("urls", [])
        linked = job_pr_links(
            job, sidecar.get(jid, {}), scan, known_repos, jira.get(jid)
        )
        if linked:
            by_job[jid] = list(linked)
            sources[jid] = linked
            for u in linked:
                by_pr.setdefault(u, []).append(jid)
    return by_job, by_pr, sources


def pr_links_at_least(urls, sources_for_job, min_choice):
    """URLs whose link confidence reaches `min_choice` ("any"/"medium"/"certain")."""
    floor = PR_LINK_MIN_CHOICES.index(min_choice) + 1 \
        if min_choice in PR_LINK_MIN_CHOICES else 1
    return [
        u for u in urls
        if PR_LINK_CONFIDENCE[sources_for_job.get(u, "manual")] >= floor
    ]


def toggle_pr_link(meta, url, auto_linked, suggested=False):
    """
    Sidecar meta copy with `url` toggled for the job. `auto_linked` = the
    URL would still be linked automatically (name/transcript/jira), so
    unlinking it must be remembered in prUnlinks. `suggested` = the visible
    link is only a Jira suggestion: toggling confirms it as a manual link.
    """
    links = list(meta.get("prLinks") or [])
    unlinks = list(meta.get("prUnlinks") or [])
    if suggested and url not in links:
        links.append(url)
        if url in unlinks:
            unlinks.remove(url)
    elif url in links:
        links.remove(url)
        if auto_linked and url not in unlinks:
            unlinks.append(url)
    elif url in unlinks:
        unlinks.remove(url)
    elif auto_linked:
        unlinks.append(url)
    else:
        links.append(url)
    out = {k: v for k, v in meta.items() if k not in ("prLinks", "prUnlinks")}
    if links:
        out["prLinks"] = links
    if unlinks:
        out["prUnlinks"] = unlinks
    return out


def repo_abbrev(repo_short):
    segments = [s for s in re.split(r"[-_]", repo_short) if s]
    return "".join(s[0].upper() for s in segments) or repo_short[:1].upper()


def _grown_abbrev(name, k):
    segs = [s for s in re.split(r"[-_]", name) if s] or [name]
    head = "".join(s[0].upper() for s in segs[:-1])
    return head + segs[-1][0].upper() + segs[-1][1:k]


def repo_abbrevs(repo_names, overrides=None):
    """
    {repo: short label}: segment initials (`my-frontend` → `MF`); repos whose
    initials collide grow their last segment letter by letter (`MCor`,
    `MCom`) until distinct. Overridden repos keep their override verbatim
    and reserve it, so other repos grow past it.
    """
    overrides = overrides or {}
    names = sorted(set(repo_names))
    out = {n: overrides[n] for n in names if overrides.get(n)}
    reserved = set(out.values())
    groups = {}
    for n in names:
        if n not in out:
            groups.setdefault(repo_abbrev(n), []).append(n)
    for initials, group in groups.items():
        if len(group) == 1 and initials not in reserved:
            out[group[0]] = initials
            continue
        longest = max(len(re.split(r"[-_]", n)[-1]) or 1 for n in group)
        for k in range(1, longest + 1):
            labels = {n: _grown_abbrev(n, k) for n in group}
            if (len(set(labels.values())) == len(group)
                    and not set(labels.values()) & reserved):
                break
        out.update(labels)
    return out


def pr_links_and_abbrevs(jobs, sidecar, scan_cache, prs, abbrev_overrides=None):
    """(by_job, by_pr, abbrevs, sources) for the jobs and the cached PR lists."""
    known = known_repos_from_prs(prs)
    by_job, by_pr, sources = pr_links_map(jobs, sidecar, scan_cache, known, prs)
    repos = set(known)
    for url in by_pr:
        m = PR_URL_RE.search(url)
        if m:
            repos.add(m.group(2))
    return by_job, by_pr, repo_abbrevs(repos, abbrev_overrides), sources


def resolved_links_for_disk(by_job, sources):
    return {
        jid: [{"url": u, "source": sources[jid][u]} for u in urls]
        for jid, urls in by_job.items()
    }


def render_pr_links(jobs, sidecar, prs):
    """Synchronous scan + link map for the --render paths."""
    cache = build_pr_link_scan(jobs, load_pr_links_cache())
    by_job, by_pr, abbrevs, sources = pr_links_and_abbrevs(
        jobs, sidecar, cache, prs, load_repo_abbrev_overrides()
    )
    save_pr_links_cache(
        cache, resolved_links_for_disk(by_job, sources), abbrevs
    )
    return by_job, by_pr, abbrevs, sources


def pr_short_label(url, abbrevs, source=None, state=None):
    """`MF#234✓~`: abbrev#number, then the CI glyph (when `state`, the PR
    dict, carries one) and the link-source glyph."""
    m = PR_URL_RE.search(url)
    if not m:
        return url
    repo = m.group(2)
    ci = PR_CI_GLYPH.get((state or {}).get("ci"), "")
    glyph = PR_LINK_GLYPH.get(source, "")
    return f"{abbrevs.get(repo) or repo_abbrev(repo)}#{m.group(3)}{ci}{glyph}"


def format_job_prs(urls, abbrevs, sources=None, pr_by_url=None):
    sources = sources or {}
    pr_by_url = pr_by_url or {}
    return ", ".join(
        pr_short_label(u, abbrevs, sources.get(u), pr_by_url.get(u))
        for u in urls
    )


def open_urls(urls, opener=None):
    """Open each URL in the default browser. Returns the number opened."""
    opener = opener or (
        lambda argv: subprocess.Popen(
            argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    )
    cmd = "open" if sys.platform == "darwin" else "xdg-open"
    count = 0
    for url in urls:
        try:
            opener([cmd, url])
            count += 1
        except OSError:
            pass
    return count


ATLASSIAN_TOKENS_URL = "https://id.atlassian.com/manage-profile/security/api-tokens"
ATLASSIAN_WINDOW_HINTS = ("atlassian.net", "atlassian.com")

# Open the URL as a new tab in the first Chrome window that already has an
# Atlassian tab (that profile is the one logged in), and bring it to front.
_CHROME_OPEN_IN_MATCHING_WINDOW = '''
on run argv
    set theUrl to item 1 of argv
    set hints to items 2 thru -1 of argv
    tell application "Google Chrome"
        repeat with w in windows
            repeat with t in tabs of w
                repeat with h in hints
                    if URL of t contains h then
                        tell w to make new tab with properties {URL:theUrl}
                        set index of w to 1
                        activate
                        return "window"
                    end if
                end repeat
            end repeat
        end repeat
    end tell
    return "none"
end run
'''


def open_in_logged_in_chrome(url, hints, run=None):
    """Open `url` in the Chrome window that already has a tab matching one of
    `hints`; else Chrome's default profile; else the system browser.
    Returns "window", "chrome", "browser" or None (nothing could be opened)."""
    if sys.platform != "darwin":
        return "browser" if open_urls([url]) else None
    run = run or subprocess.run
    try:
        res = run(
            ["osascript", "-", url, *hints],
            input=_CHROME_OPEN_IN_MATCHING_WINDOW,
            capture_output=True, text=True, timeout=8,
        )
        if res.returncode == 0 and res.stdout.strip() == "window":
            return "window"
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        res = run(
            ["open", "-a", "Google Chrome", url],
            capture_output=True, timeout=5,
        )
        if res.returncode == 0:
            return "chrome"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "browser" if open_urls([url]) else None


def review_skill_name(skills):
    return "review-pr" if "review-pr" in skills else "code-review"


def review_job_name(pr):
    title = f": {pr['title']}" if pr["title"] else ""
    return f"Review {pr['repo_short']}#{pr['number']}{title}"[:60]


def review_job_prompt(skill, pr):
    return f"/{skill} {pr['url']}"


FIX_CATEGORY = "FIX"


def fix_skill_name(skills):
    return "fix-pr-checks" if "fix-pr-checks" in skills else "fix-pr-checks"


def fix_job_name(pr):
    title = f": {pr['title']}" if pr["title"] else ""
    return f"Fix {pr['repo_short']}#{pr['number']}{title}"[:60]


def fix_job_prompt(skill, pr):
    return f"/{skill} {pr['url']}"


def fix_job_category(categories):
    """FIX when the registry knows it, else "" (the editor's [CAT] prefix decides)."""
    return FIX_CATEGORY if FIX_CATEGORY in (categories or ()) else ""


LOOP_FIX_SKILL = "fix-pr-loop"


def loop_fix_backend(skills):
    """Claude only when the skill is on Claude's search path; it ships under .devin/skills, which only Devin reads."""
    return "claude" if LOOP_FIX_SKILL in skills else "devin"


def loop_fix_job_name(pr):
    title = f": {pr['title']}" if pr["title"] else ""
    return f"Fix-loop {pr['repo_short']}#{pr['number']}{title}"[:60]


def loop_fix_job_prompt(pr):
    return f"/{LOOP_FIX_SKILL} {pr['url']}"


def thread_job_name(repo_short, number, thread):
    """Job name for a thread-address job: `Fix my-repo#5 a.py:2 — bob: first line`, capped at 60 chars like fix_job_name."""
    first = thread.comments[0] if thread.comments else None
    tail = ""
    if first:
        first_line = (first.body.strip().splitlines() or [""])[0]
        tail = f" — {first.author}: {first_line}"
    return f"Fix {repo_short}#{number} {_review_location(thread)}{tail}"[:60]


def thread_job_prompt(url, data, thread):
    """Prompt for a job that addresses one review thread: location, every comment, and the thread id to resolve."""
    branch = f" (branch {data.head_ref} → {data.base_ref})" if data and data.head_ref else ""
    where = _review_location(thread)
    link = f" — {thread.comments[0].url}" if thread.comments and thread.comments[0].url else ""
    flags = "".join(
        f" ({f})" for f, on in (("resolved", thread.resolved), ("outdated", thread.outdated)) if on
    )
    lines = [f"Address this review thread on {url}{branch}.", "", f"Thread on {where}{flags}{link}"]
    for c in thread.comments:
        body = strip_control_chars(c.body, keep="\n").strip().split("\n")
        lines.append(f"- {c.author}: {body[0]}")
        lines.extend(f"  {extra}" for extra in body[1:])
    lines += [
        "",
        "Check out the PR branch, make the change the thread asks for (push back in the "
        "thread instead if the request is wrong), run the tests that cover it, commit and "
        "push to the PR branch. Then reply in the thread with what changed and resolve it "
        f"(GraphQL thread id {thread.id}); leave it open if you pushed back.",
    ]
    return "\n".join(lines)


def _job_row_finished(row):
    if row.get("kind") == ROW_CHAIN_HEADER:
        return bool(row.get("all_done"))
    return row.get("state") in TERMINAL_STATES


def list_chain_files(repo_root):
    """Chain prompt files under docs/prompts/ (recursive), for the `H` launcher.
    Mirrors pick_chain_file in scripts/claude-chain: only *-prompt.md files match,
    so chain-step-preamble.md (no such suffix) is never listed."""
    prompts_dir = os.path.join(repo_root, "docs", "prompts")
    paths = glob.glob(os.path.join(prompts_dir, "**", "*-prompt.md"), recursive=True)
    date_re = re.compile(r"(\d{4}-\d{2}-\d{2})-prompt\.md$")
    items = []
    for path in paths:
        rel = os.path.relpath(path, repo_root)
        try:
            text = Path(path).read_text()
        except OSError:
            text = ""
        title = ""
        for line in text.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        title = title or os.path.basename(path)
        m = date_re.search(os.path.basename(path))
        date = m.group(1) if m else ""
        steps = text.count("-----[NEXT_PROMPT]-----") + 1
        items.append({"path": path, "rel": rel, "title": title, "date": date,
                      "steps": steps})
    # Stable composite sort: date descending, then rel ascending, undated last.
    items.sort(key=lambda it: it["rel"])
    items.sort(key=lambda it: it["date"], reverse=True)
    items.sort(key=lambda it: it["date"] == "")
    return items


def chain_launch_cmd(repo_root, path, stop_on_fail=True):
    """argv for `scripts/claude-chain <path> [--stop-on-fail]`."""
    cmd = [os.path.join(repo_root, "scripts", "claude-chain"), path]
    if stop_on_fail:
        cmd.append("--stop-on-fail")
    return cmd


def chain_launch_log(repo_root, path, now=None):
    """Log path under the same tmp/chain-runs/logs/ dir claude-chain uses for
    Devin step logs. Creates the directory. `now` is injectable for tests."""
    now = now or datetime.datetime.now()
    logs_dir = Path(repo_root) / "tmp" / "chain-runs" / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(path).stem
    return str(logs_dir / f"{stem}-launch-{now.strftime('%Y%m%d-%H%M%S')}.log")


def job_scope_entry(all_projects):
    """Actions-menu entry for *: this project's jobs ↔ every project's."""
    return (
        "Show only this project's jobs" if all_projects
        else "Show jobs from all projects",
        "*", "_action_toggle_scope", (),
    )


def job_action_entries(row, n_selected):
    """Actions-menu entries (label, key, method, args) for the Jobs tab."""
    if row is None:
        return [
            ("New Claude job…", "n / Ctrl-N", "_action_new_job", ()),
            ("Run a chain file…", "H", "_action_run_chain", ()),
            ("New Devin session…", "N / Ctrl-Alt-N", "_action_new_devin", ()),
            ("Prompt history…", "I", "_action_prompt_history", ()),
        ]
    kind = row.get("kind")
    if n_selected > 0:
        return [
            ("Link to a PR…", "L", "_action_link_pr", ()),
            ("Toggle active ⭐", "!", "_action_active", ()),
            ("Toggle current 🔥", "c", "_action_current", ()),
            ("Toggle pin 📌", "t", "_action_pin", ()),
            ("Toggle done ✅", "D", "_action_done", ()),
            ("Promote tier", "+", "_action_tier", (1,)),
            ("Demote tier", "-", "_action_tier", (-1,)),
            ("New group from selection…", "G", "_action_new_group", ()),
            ("Add to a group…", "Ctrl-G", "_action_add_to_group", ()),
            ("Stop", "K", "_action_stop", ()),
            ("Pause / resume", "Z", "_action_pause", ()),
            ("Archive", "a", "_action_archive", ()),
            ("Delete", "x", "_action_kill", ()),
            ("Copy names", "y", "_action_copy", ()),
        ]
    if kind == ROW_SEPARATOR:
        return []
    if kind == ROW_GROUP_HEADER:
        if not row.get("collapsible"):
            return []
        return [("Expand / collapse", "Enter / e", "_toggle_group", (row["group_id"],))]
    if kind == ROW_JOB_PR:
        return [
            ("Open PR in browser", "Enter", "_open_job_pr", (row,)),
            ("Review diff & comments…", "d / v", "_action_pr_diff", ()),
            ("Dispatch AI review…", "R", "_action_pr_review", ()),
            ("New fix job (checks & review comments)…", "F", "_action_pr_fix", ()),
            ("Fix until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            ("Fix until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,)),
            ("Jump to PR in PRs tab", "J", "_action_jump_pr_tab", ()),
            ("Approve the PR…", "", "_action_pr_approve", ()),
            ("Unlink PR from job", "L", "_action_link_pr", ()),
            ("Collapse back to the job", "←", "_collapse_chain_at_cursor", ()),
        ]
    if kind == ROW_QUEUED:
        return [
            ("Launch now (skip the wait)", "Enter", "_enter_job", ()),
            ("View queued prompt", "v", "_peek_job", ()),
            ("Edit queued prompt…", "i", "_action_view_prompt", ()),
            ("Rename queued job…", "Ctrl-R", "_action_rename", ()),
            ("Pause / resume", "p", "_action_pin", ()),
            ("Switch backend (Claude ↔ Devin)", "B", "_action_queued_backend", ()),
            ("Move up among siblings", "<", "_action_move", (-1,)),
            ("Move down among siblings", ">", "_action_move", (1,)),
            ("Queue a Claude job after this one…", "A",
             "_action_queue_after", ()),
            ("Queue a Devin session after this one…", "Ctrl-Alt-A",
             "_action_queue_after_devin", ()),
            ("Queue editor…", "C", "_action_queue_editor", ()),
            ("Remove from queue", "x", "_action_kill", ()),
        ]
    flags = [
        ("Toggle active ⭐", "!", "_action_active", ()),
        ("Toggle current 🔥", "c", "_action_current", ()),
        ("Toggle pin 📌", "t", "_action_pin", ()),
        ("Toggle done ✅", "D", "_action_done", ()),
        ("Promote tier", "+", "_action_tier", (1,)),
        ("Demote tier", "-", "_action_tier", (-1,)),
    ]
    moves = [
        ("Move up", "<", "_action_move", (-1,)),
        ("Move down", ">", "_action_move", (1,)),
    ]
    if kind == ROW_JOBGROUP_HEADER and row.get("pr_url"):
        return [
            ("Expand / collapse group", "Enter / e", "_toggle_expand", ()),
            ("Open PR in browser", "P", "_action_open_job_prs", ()),
            ("Review PR diff & comments…", "d", "_action_pr_diff", ()),
            ("Dispatch AI review…", "R", "_action_pr_review", ()),
            ("New fix job (checks & review comments)…", "F", "_action_pr_fix", ()),
            ("Fix until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            ("Fix until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,)),
            ("Jump to PR in PRs tab", "J", "_action_jump_pr_tab", ()),
            *flags,
            ("New Claude job in this group…", "n / Ctrl-N", "_action_new_job", ()),
            ("Run a chain file…", "H", "_action_run_chain", ()),
            ("New Devin session in this group…", "N / Ctrl-Alt-N", "_action_new_devin", ()),
        ]
    if kind == ROW_JOBGROUP_HEADER:
        return [
            ("Expand / collapse group", "Enter / e", "_toggle_expand", ()),
            ("Rename group…", "Ctrl-R", "_action_rename", ()),
            ("New parent group around this group…", "G", "_action_new_group", ()),
            ("Nest under a group… / un-nest", "Ctrl-G", "_action_add_to_group", ()),
            *flags, *moves,
            ("New Claude job in this group…", "n / Ctrl-N", "_action_new_job", ()),
            ("Run a chain file…", "H", "_action_run_chain", ()),
            ("New Devin session in this group…", "N / Ctrl-Alt-N", "_action_new_devin", ()),
            ("Pause / resume members", "Z", "_action_pause", ()),
            ("Dissolve group (jobs are kept)", "x", "_action_kill", ()),
        ]
    if kind != ROW_CHAIN_HEADER and kind not in JOB_ROW_KINDS:
        return []
    is_chain = kind == ROW_CHAIN_HEADER
    entries = []
    if is_chain:
        entries.append(("Expand / collapse chain", "Enter / e", "_toggle_expand", ()))
    else:
        open_label = (
            "Resume Devin session" if row.get("backend") == "devin"
            else "Open in Claude"
        )
        entries.append((open_label, "Enter", "_enter_job", ()))
        entries.append(("Peek at transcript", "v", "_peek_job", ()))
        entries.append(("Show full name", "w", "_action_toggle_full_name", ()))
        entries.append((
            "View given name" if row.get("given_name")
            else "View original prompt",
            "i", "_action_view_prompt", (),
        ))
        if row.get("prs"):
            entries.append(
                ("Expand / collapse linked PRs", "e", "_toggle_expand", ())
            )
            entries.append(
                ("Open linked PRs in browser", "P", "_action_open_job_prs", ())
            )
            entries.append((
                "Dispatch AI review of a linked PR…", "R", "_action_pr_review", (),
            ))
            entries.append((
                "New fix job for a linked PR…", "F", "_action_pr_fix", (),
            ))
            entries.append((
                "Fix a linked PR until clean (loop)…", "U", "_action_pr_fix_loop", (),
            ))
            entries.append((
                "Fix a linked PR until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,),
            ))
            entries.append((
                "Jump to a linked PR in PRs tab", "J", "_action_jump_pr_tab", (),
            ))
    entries.append(("Link to a PR…", "L", "_action_link_pr", ()))
    if not is_chain:
        entries.append(("Duplicate (same prompt)", "d", "_action_duplicate", ()))
        entries.append((
            "Run a Claude job after this one…", "A",
            "_action_queue_after", (),
        ))
        entries.append((
            "Run a Devin session after this one…", "Ctrl-Alt-A",
            "_action_queue_after_devin", (),
        ))
        entries.append(("Queue editor…", "C", "_action_queue_editor", ()))
    entries.append(("New Claude job…", "n / Ctrl-N", "_action_new_job", ()))
    entries.append(("Run a chain file…", "H", "_action_run_chain", ()))
    entries.append(("New Devin session…", "N / Ctrl-Alt-N", "_action_new_devin", ()))
    entries.append(("Prompt history…", "I", "_action_prompt_history", ()))
    entries.extend(flags + moves)
    entries.append((
        "New group from this chain…" if is_chain else "New group from this job…",
        "G", "_action_new_group", (),
    ))
    entries.append(("Add to a group…", "Ctrl-G", "_action_add_to_group", ()))
    entries.append((
        "Rename chain…" if is_chain else "Rename…", "Ctrl-R", "_action_rename", (),
    ))
    finished = _job_row_finished(row)
    live = not finished or (not is_chain and (
        bool(row.get("mem_kb"))
        or (row.get("backend") == "devin" and bool(row.get("pid")))
    ))
    if live:
        entries.append(("Stop", "K", "_action_stop", ()))
    if is_chain:
        if not finished:
            entries.append(("Pause / resume steps", "Z", "_action_pause", ()))
    elif row.get("paused"):
        entries.append(("Resume", "Z", "_action_pause", ()))
    elif live:
        entries.append(("Pause", "Z", "_action_pause", ()))
    if finished:
        entries.append(("Archive", "a", "_action_archive", ()))
    entries.append(("Delete", "x", "_action_kill", ()))
    entries.append(("Copy chain name" if is_chain else "Copy name", "y", "_action_copy", ()))
    return entries


def global_action_entries(tab, all_projects):
    """Entries (label, key, method, args) for the right-click menu on empty
    space: only actions that belong to no job, PR, ticket or container."""
    tail = [("Help", "?", "_show_help", ())]
    settings = ("Settings", "S", "_action_settings", ())
    if tab == TAB_JIRA:
        return [
            ("Watch a ticket by key…", "W", "_action_jira_watch_key", ()),
            ("Filter presets…", "F", "_action_jira_presets", ()),
            ("Sync now", "r", "_action_jira_sync", ()),
            ("Full sync", "R", "_action_jira_full_sync", ()),
            ("Sort by…", "b", "_action_pick_jira_sort_mode", ()),
            ("Cycle sort", "g", "_jira_cycle_sort", ()),
            settings, *tail,
        ]
    if tab == TAB_DOCKER:
        return [
            ("Refresh now", "r", "_action_docker_refresh", ()),
            settings, *tail,
        ]
    if tab == TAB_PRS:
        return [settings, *tail]
    return [
        *job_action_entries(None, 0),
        job_scope_entry(all_projects),
        settings, *tail,
    ]


def docker_action_entries(container, n_selected):
    """Actions-menu entries (label, key, method, args) for the Docker tab."""
    running = container is not None and _docker.is_running(container)
    entries = [
        ("View logs…", "Enter / l", "_action_docker_logs", ()),
        ("Inspect…", "i", "_action_docker_info", ()),
        ("Restart…", "R", "_action_docker_restart", ()),
        ("Stop…" if running else "Start…", "x", "_action_docker_toggle", ()),
        ("Pin / unpin", "t", "_action_docker_pin", ()),
        ("Copy name", "y", "_action_docker_copy", ()),
        ("Refresh now", "r", "_action_docker_refresh", ()),
    ]
    if n_selected > 1:
        return [e for e in entries if e[2] not in ("_action_docker_logs", "_action_docker_info")]
    return entries


def pr_action_entries(row, targets):
    """Actions-menu entries (label, key, method, args) for the PRs tab."""
    if row is not None and row.get("kind") == ROW_PR_JOB and not targets:
        return [
            ("Open job in Claude", "Enter", "_action_pr_open", ()),
            ("Peek at transcript", "v", "_peek_pr_job", ()),
            ("Review diff & comments…", "d", "_action_pr_diff", ()),
            ("Approve the PR…", "A", "_action_pr_approve", ()),
            ("Unlink job from this PR", "L", "_action_pr_link_job", ()),
            ("New fix job for the PR…", "n", "_action_pr_fix", ()),
            ("Fix the PR until clean (loop)…", "U", "_action_pr_fix_loop", ()),
            ("Fix the PR until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,)),
            ("Open the PR's Slack thread", "s", "_action_pr_open_slack", ()),
            ("View the PR's Slack thread & reply…", "", "_action_pr_thread", ()),
            ("Collapse back to the PR", "←", "_collapse_pr_at_cursor", ()),
        ]
    if not targets:
        return []
    entries = [("Open in browser", "Enter / o", "_action_pr_open", ())]
    if len(targets) == 1 and not targets[0].get("is_issue"):
        entries.append(("Review diff & comments…", "d", "_action_pr_diff", ()))
        entries.append(("Approve PR…", "A", "_action_pr_approve", ()))
    if any(t.get("slack_permalink") for t in targets):
        entries.append(("Open Slack review thread", "s", "_action_pr_open_slack", ()))
        entries.append(("View Slack thread & reply…", "v", "_action_pr_thread", ()))
    if any(not t.get("is_issue") for t in targets):
        entries.append(("Dispatch AI review…", "R", "_action_pr_review", ()))
        entries.append(("New fix job…", "n", "_action_pr_fix", ()))
        entries.append(("Fix until clean (loop)…", "U", "_action_pr_fix_loop", ()))
        entries.append(("Fix until clean (loop) as Devin…", "", "_action_pr_fix_loop", (True,)))
        entries.append(("Link a job…", "L", "_action_pr_link_job", ()))
    if len(targets) == 1 and targets[0].get("job_count"):
        entries.append(("Expand / collapse linked jobs", "e", "_toggle_pr_expand", ()))
    entries.extend([
        ("Toggle active ⭐", "!", "_action_pr_active", ()),
        ("Toggle current 🔥", "c", "_action_pr_current", ()),
        ("Toggle pin 📌", "t", "_action_pr_pin", ()),
        ("Promote tier", "+", "_action_pr_tier", (1,)),
        ("Demote tier", "-", "_action_pr_tier", (-1,)),
        ("Copy URL(s)", "y", "_action_pr_copy", ()),
    ])
    return entries


def jira_action_entries(card, n_selected):
    """Actions-menu entries (label, key, method, args) for the Jira tab."""
    entries = []
    if card is not None or n_selected:
        entries += [
            ("Ticket details", "Enter", "_action_jira_modal", ()),
            ("Open in browser", "o", "_action_jira_open", ()),
            ("Copy key", "y", "_action_jira_copy", ("key", "key")),
            ("Copy URL", "Y", "_action_jira_copy", ("url", "URL")),
            ("Change status…", "s", "_action_jira_status", ()),
            ("Assign…", "a", "_action_jira_assign", ()),
            ("Assign to me", "A", "_action_jira_assign_me", ()),
            ("Hide ghost / Done ticket", "H", "_action_jira_hide", ()),
            ("Implement with Claude…", "n / Ctrl-N", "_action_jira_implement", ()),
            ("Implement with Devin…", "N / Ctrl-Alt-N", "_action_jira_implement_devin", ()),
            ("Fix a linked PR until clean (loop)…", "U", "_action_jira_fix_loop", ()),
            ("Fix a linked PR until clean (loop) as Devin…", "", "_action_jira_fix_loop", (True,)),
            ("Link / unlink a job…", "L", "_action_jira_link_job", ()),
            ("Open linked PRs", "P", "_action_jira_open_prs", ()),
            ("Jump to jobs tab", "J", "_action_jira_jump_jobs", ()),
            ("Toggle active ⭐", "!", "_action_jira_active", ()),
            ("Toggle current 🔥", "c", "_action_jira_current", ()),
            ("Toggle pin 📌", "t", "_action_jira_pin", ()),
            ("New ticket group from selection…", "G", "_action_jira_new_group", ()),
            ("Add to a ticket group… / remove", "Ctrl-G", "_action_jira_add_to_group", ()),
            ("Rename ticket group…", "Ctrl-R", "_action_jira_rename_group", ()),
            ("Promote tier", "+", "_action_jira_tier", (1,)),
            ("Demote tier", "-", "_action_jira_tier", (-1,)),
            ("Watch / unwatch", "w", "_action_jira_watch", ()),
            ("Expand / collapse description", "e", "_action_jira_expand", ()),
            ("Expand / collapse all descriptions", "E", "_action_jira_expand_all", ()),
            ("Edit description…", "D", "_action_jira_edit_description", ()),
            ("Comments…", "v", "_action_jira_comments", ()),
            ("Fold / unfold group", "x", "_jira_fold", ()),
            ("Open current 🔥 ticket(s)", "O", "_action_jira_open_current", ()),
        ]
    entries += [
        ("Watch a ticket by key…", "W", "_action_jira_watch_key", ()),
        ("Filter presets…", "F", "_action_jira_presets", ()),
        ("Sync now", "r", "_action_jira_sync", ()),
        ("Full sync", "R", "_action_jira_full_sync", ()),
        ("Sort by…", "b", "_action_pick_jira_sort_mode", ()),
        ("Cycle sort", "g", "_jira_cycle_sort", ()),
        ("Settings", "S", "_action_settings", ()),
    ]
    return entries


def jira_card_links_from(jira_links, jobs, pr_by_url, pr_abbrevs, activity):
    """{key: {"prs": [(label, url)], "jobs": n, "blocked": n, "working": n}} for the cards."""
    states = {
        job["_id"]: _helper.effective_state(job, activity.get(job["_id"]))
        for job in jobs
    }
    card_links = {}
    for key, entry in jira_links.items():
        labels = []
        for url, _ in entry["prs"]:
            m = PR_URL_RE.search(url)
            repo, number = (m.group(2), m.group(3)) if m else ("", "")
            abbrev = pr_abbrevs.get(repo) or repo_abbrev(repo)
            labels.append((f"{abbrev}#{number}{pr_card_glyph(pr_by_url.get(url))}", url))
        job_states = [states.get(jid, "") for jid, _ in entry["jobs"]]
        card_links[key] = {
            "prs": labels,
            "jobs": len(job_states),
            "blocked": sum(1 for st in job_states if st == "blocked"),
            "working": sum(1 for st in job_states if st not in _helper.TERMINAL_STATES),
        }
    return card_links


class Dashboard:
    # Exit code that signals the bash wrapper to run the resume command.
    EXIT_HANDOFF = 42

    groups = ()
    jira_links = {}
    jira_card_links = {}
    jira_keys_by_job = {}
    jira_keys_by_pr = {}
    expanded_groups = frozenset()
    collapsed_pr_groups = frozenset()
    collapsed_sections = frozenset()
    group_picker_sort = "created"
    action_menu_sort = "menu"
    pinned_group_modes = ()
    pinned_sort_modes = ()
    pinned_jira_sort_modes = ()
    _claude_model_span = None
    _effort_span = None
    _devin_model_span = None
    _topbar_items = ()
    _editor_backdrop = None
    _topbar_focus = None
    _view_items = ()
    _view_focus = None
    _tab_focus = None
    _tab_spans = None
    # Keep-awake button (left of the clock): span, arrow-key focus, cached
    # status, and the first-run check / install threads' results.
    _awake_span = None
    MENU_LABEL = " ☰ "
    _menu_span = None  # ☰ button, right end of the Models row
    _awake_focus = False
    _awake_cache = None
    _awake_first = None
    _awake_install = None
    _esc_pending = None
    _sgr_pending = ()
    _sgr_last_click = (0.0, -1, -1)
    tab = TAB_JOBS
    prs_fetched_at = None

    mem_map = {}  # replaced, never mutated
    activity_map = {}  # replaced, never mutated
    _cpu_sample = None
    _ts_cache = None
    _last_activity_poll = None  # set by _start_mem_map
    sidecar = {}
    prs = {}
    _mem_map_thread = None
    _mem_map_result = None
    _mem_map_rerun = False

    pr_link_scan = {}  # replaced, never mutated
    pr_links_by_job = {}
    pr_links_by_pr = {}
    pr_by_url = {}  # url → PR dict (CI / review state), rebuilt with self.prs
    pr_abbrevs = {}
    pr_link_sources = {}
    pr_link_min = "any"
    abbrev_overrides = {}
    _pr_links_persisted = None
    expanded_prs = frozenset()
    expanded_job_prs = frozenset()
    jira = None
    jira_cursor = 0
    jira_scroll = 0
    jira_groups = ()
    jira_rows = ()
    jira_key_w = 8
    jira_expanded = frozenset()
    _jira_rich_warned = frozenset()
    _jira_render_memo = None
    jira_ghosts_session = frozenset()
    jira_ghost_ttl = _jira.JIRA_GHOST_TTL_MINS
    jira_done_days = _jira.JIRA_DONE_DAYS
    jira_sort = "rank"
    jira_stale_days = _jira.JIRA_STALE_DAYS
    jira_card_lines = 1
    jira_hide_empty = True
    group_clustering = True
    order = ()
    name_display = "name"
    jira_notify = True
    jira_sprint_join = True
    _jira_notified = None
    _jira_sprint_join_session = None
    _jira_sprint_notes = None
    _jira_notifier = None
    jira_preset = ""
    _jira_sort_span = None
    jira_board = None
    jira_hits = ()
    _jira_thread = None
    _jira_result = None
    _jira_announce = False
    _jira_shown = False
    jira_error = ""
    _jira_sync_started_mono = None
    jira_synced_mono = None
    docker_snapshot = None
    docker_error = ""
    docker_sort = "name"
    docker_sort_desc = False
    docker_pins = frozenset()
    docker_fetched_mono = None
    _docker_thread = None
    _docker_result = None
    _docker_announce = False
    _docker_dev_ports = None
    _docker_prev_serving = None
    _docker_last_probe_mono = None
    _docker_pending = {}  # replaced, never mutated
    _docker_queued_actions = ()
    _docker_sort_span = None
    _docker_header_spans = ()
    _pr_scan_thread = None
    _pr_scan_result = None
    _pr_scan_rerun = False
    # Fallback for Dashboard subclasses/fixtures built without reload() -
    # keeps _rebuild_rows and _job_tier working before active.json is read.
    active = ()
    active_set = frozenset()
    pr_active = ()

    def __init__(self, stdscr, paths, resume_file=None, select_id="",
                 tab=TAB_JOBS):
        self.scr = stdscr
        self.tab = TAB_JOBS
        self._tab_state = {}
        self.prs = {k: [] for k in PR_KINDS}
        self.pr_pinned = []
        self.pr_current = []
        self.pr_active = []
        self.prs_fetched_at = None
        self.prs_error = ""
        self.prs_slack_error = ""
        self.prs_data_at = ""
        self._prs_thread = None
        self._prs_result = None
        self._prs_announce = False
        cached = load_prs_cache()
        if cached:
            self.prs, self.prs_data_at = cached
        self.pr_by_url = pr_lookup_by_url(self.prs)
        self._prs_cache_loaded = True
        self.pr_link_scan = load_pr_links_cache()
        self.abbrev_overrides = load_repo_abbrev_overrides()
        stored_min = _load_dash_prefs().get("pr_link_min_confidence")
        self.pr_link_min = (
            stored_min if stored_min in PR_LINK_MIN_CHOICES else "any"
        )
        self.expanded_prs = _load_expanded_prs()
        self.expanded_job_prs = _load_expanded_job_prs()
        self.jobs_dir = paths[0]
        self.pr_pinned, self.pr_current, self.pr_active = read_pr_pins(self.jobs_dir)
        self.sidecar_path = paths[1]
        self.archive_dir = paths[2]
        self.archive_log = paths[3]
        self.resume_file = resume_file

        sort_key, group_mode = _load_view_mode()
        self.sort_idx = SORT_MODES.index(sort_key)
        self.group_idx = GROUP_MODES.index(group_mode)
        self.pinned_group_modes = _load_pinned_group_modes()
        self.pinned_sort_modes = _load_pinned_sort_modes()
        self.group_clustering = _load_group_clustering()
        self.action_menu_sort = _load_action_menu_sort()
        self.open_new_jobs = _load_open_new_jobs()
        self.name_display = _load_name_display()
        self.job_scope = _load_job_scope()
        self.project_dir = os.getcwd()
        self.cursor = 0
        self.scroll = 0
        self.search = ""
        self.searching = False
        self.selected = set()
        self.expanded_chains = _load_expanded_chains()
        self.expanded_groups = _load_expanded_groups()
        self.collapsed_pr_groups = _load_collapsed_pr_groups()
        self.collapsed_sections = _load_collapsed_sections()
        self.groups = []
        self.order = []
        self.flash_msg = ""
        self._pending_launches = []
        self.rows = []
        self.total_jobs = 0
        self.handoff_exit = False
        self.zombie_mode = False  # z: showing the zombie sub-view
        self.hidden_columns = set(_load_dash_prefs().get("hidden_columns", []))
        self.show_full_name = False  # w: wrap the cursor row's full name
        self.expanded_names = set()  # row ids whose name was expanded by click
        self.last_reload = time.monotonic()  # restamped by reload()

        self._paste_buf = None  # set by _drain_paste when bracketed paste arrives

        _init_colors()
        curses.curs_set(0)
        self.scr.keypad(True)
        self.scr.timeout(100)
        self._enable_mouse()
        _disable_tty_extensions()
        self._enable_bracketed_paste()
        self._start_awake_first_run()

        self._init_jira()
        self.docker_pins = frozenset(_docker.load_docker_pins())
        self._docker_dev_ports = {}
        self._docker_prev_serving = {}
        self._ts_cache = _helper.load_live_cache()
        self._live_cache_path = _helper.live_cache_path()
        self.reload(force_devin=select_id.startswith(DEVIN_LATEST))
        self._await_live_map()
        if select_id:
            self._select_by_id(select_id)
        if tab in (TAB_PRS, TAB_JIRA, TAB_DOCKER):
            self._switch_tab(tab)

    def _init_jira(self):
        prefs = _load_dash_prefs()
        self.jira_ghost_ttl = _jira.jira_ghost_ttl_mins(prefs)
        self.jira_done_days = _jira.jira_done_days(prefs)
        self.jira_sort = _jira.jira_sort_mode(prefs)
        self.jira_stale_days = _jira.jira_stale_days(prefs)
        self.jira_card_lines = _jira.jira_card_lines_pref(prefs)
        self.jira_hide_empty = _jira.jira_hide_empty(prefs)
        self.jira_notify = _jira.jira_notify_enabled(prefs)
        self.jira_sprint_join = _jira.jira_sprint_join(prefs)
        self.pinned_jira_sort_modes = _load_pinned_jira_sort_modes(prefs)
        self._jira_notified = {}
        self._jira_sprint_join_session = None
        self._jira_notifier = None
        preset = prefs.get("jira_filters")
        self.jira_preset = preset if isinstance(preset, str) else ""
        if self.jira_preset and TAB_JIRA not in self._tab_state:
            self._tab_state[TAB_JIRA] = (0, 0, set(), self.jira_preset, (None, 0))
        email, token = _jira.jira_credentials(_helper.env_value)
        client = (
            _jira.JiraClient(_jira.jira_base_url(_env_value), email, token)
            if email and token else None
        )
        self.jira = _jira.JiraState(
            cache=_jira.load_jira_cache(),
            columns=_jira.load_columns_config(),
            hidden=prefs.get("jira_hidden_columns", []),
            collapsed=_jira.jira_collapsed_pref(prefs),
            pins=_jira.load_jira_pins(self.jobs_dir),
            client=client,
            groups=_jira.load_jira_groups(self.jobs_dir),
        )
        self.jira_cursor, self.jira_scroll = 0, 0
        self.jira_expanded, self.jira_ghosts_session = set(), set()
        self._jira_rich_warned = set()
        self._jira_render_memo = {}
        self.jira_error = _jira.error_status_text(
            self.jira.cache.get("error"), time.time()
        )

    def _enable_mouse(self):
        """Turn on click + wheel reporting (re-run after curses suspends)."""
        try:
            # REPORT_MOUSE_POSITION is required on mouse-v1 curses builds
            # (macOS python3): they have no BUTTON5 bit, and wheel-down
            # arrives as a bare position event that ALL_MOUSE_EVENTS masks out.
            curses.mousemask(
                curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION
            )
        except curses.error:
            pass
        sys.stdout.write("\x1b[?1006h")
        sys.stdout.flush()

    def _disable_mouse(self):
        """
        Turn mouse reporting off so the terminal's own drag-select (and
        its copy) works again - used while the prompt editor is open.
        """
        try:
            curses.mousemask(0)
        except curses.error:
            pass
        sys.stdout.write("\x1b[?1006l")
        sys.stdout.flush()

    def _enable_bracketed_paste(self):
        sys.stdout.write("\x1b[?2004h")
        sys.stdout.flush()

    def _disable_bracketed_paste(self):
        sys.stdout.write("\x1b[?2004l")
        sys.stdout.flush()

    def _push_kitty_keys(self):
        # iTerm2 ≥3.5 (and kitty/ghostty/wezterm) only tell Shift-Enter apart
        # from Enter under the kitty keyboard protocol; flag 1 keeps plain
        # text, Enter, Tab and arrows in their legacy encodings.
        sys.stdout.write("\x1b[>1u")
        sys.stdout.flush()

    def _pop_kitty_keys(self):
        sys.stdout.write("\x1b[<u")
        sys.stdout.flush()

    def _drain_paste(self):
        """Read remaining bracketed-paste content until ESC[201~.

        Called when _read_escape_seq got [200~ and some content but
        the end marker wasn't in the nodelay burst. Appends to the
        partial content already in self._paste_buf.
        """
        buf = []
        cap = 100_000
        _raw = self.scr.getch
        while len(buf) < cap:
            byte = _raw()
            if byte == -1:
                continue
            if byte == 27:
                trail = ""
                self.scr.nodelay(True)
                try:
                    while True:
                        nxt = _raw()
                        if nxt == -1:
                            break
                        trail += chr(nxt) if 0 <= nxt <= 255 else ""
                finally:
                    self.scr.nodelay(False)
                    self.scr.timeout(100)
                if trail == "[201~":
                    break
                buf.append("\x1b" + trail)
                continue
            if 0 <= byte <= 255:
                buf.append(chr(byte))
        # Decode once the whole paste is in hand: a multi-byte character
        # can straddle the first burst and this drain.
        self._paste_buf = _latin1_to_utf8(self._paste_buf + "".join(buf))

    def _read_current(self):
        """Read current.json from the jobs directory."""
        return read_current(self.jobs_dir)

    def _read_active(self):
        """Read active.json from the jobs directory."""
        return read_active(self.jobs_dir)

    def _write_order(self, ids):
        known = {j["_id"] for j in self.jobs}
        ids = [i for i in ids if i in known and not is_pending_id(i)]
        try:
            with open(self.jobs_dir / "order.json", "w") as f:
                json.dump(ids, f)
        except OSError as exc:
            self.flash_msg = f"Could not write order.json: {exc}"
            return False
        self.order = ids
        return True

    def _write_current(self, ids):
        """Write current.json to the jobs directory."""
        with open(self.jobs_dir / "current.json", "w") as f:
            json.dump(ids, f)

    def _write_active(self, ids):
        """Write active.json to the jobs directory."""
        with open(self.jobs_dir / "active.json", "w") as f:
            json.dump(ids, f)

    def _devin_sessions(self, force=False):
        """
        (sessions, pending, ignored) for the cwd, cached for DEVIN_CACHE_TTL
        seconds. `pending` waits on a user answer; `ignored` greeted instead
        of starting its prompt.
        """
        cached = getattr(self, "_devin_cache", None)
        now = time.monotonic()
        scope = getattr(self, "job_scope", JOB_SCOPE_PROJECT)
        cached_scope = cached[2] if cached and len(cached) > 2 else JOB_SCOPE_PROJECT
        if (not force and cached and cached_scope == scope
                and now - cached[0] < DEVIN_CACHE_TTL):
            return cached[1]
        # sessions.db is per working directory, like the jobs: every
        # directory when all projects are shown.
        sessions = list_devin_sessions(
            None if scope == JOB_SCOPE_ALL else os.getcwd()
        )
        pending, ignored = _helper.devin_session_signals()
        self._devin_cache = (now, (sessions, pending, ignored), scope)
        return sessions, pending, ignored

    def reload(self, force_devin=False):
        cursor_id = (
            self._cursor_row_id() if getattr(self, "_pending_launches", None)
            else None
        )
        self.last_reload = time.monotonic()
        self.sidecar = _helper.load_sidecar(self.sidecar_path)
        self._sidecar_seen = set(self.sidecar)
        devin_archived = _helper.devin_archived_ids(self.sidecar)
        devin_sessions, devin_pending, devin_ignored = \
            self._devin_sessions(force_devin)
        self.jobs = _helper.read_jobs(self.jobs_dir) + [
            j for j in (
                devin_session_to_job(
                    s, pending=devin_pending, ignored=devin_ignored
                )
                for s in devin_sessions
            )
            if j["_id"] not in devin_archived
        ]
        self.pins = _helper.read_pins(self.jobs_dir)
        self.pin_set = set(self.pins)
        self.groups = _helper.read_groups(self.jobs_dir)
        self._groups_seen = {g["id"]: set(g["jobs"]) for g in self.groups}
        self.queue = _helper.read_queue(self.jobs_dir)
        _helper.ensure_queue_watcher(
            self.jobs_dir, self.sidecar_path,
            getattr(self, "archive_dir", _helper.DEFAULT_ARCHIVE_DIR),
        )
        self.current = self._read_current()
        self.current_set = set(self.current)
        self.active = self._read_active()
        self.active_set = set(self.active)
        self.order = read_order(self.jobs_dir)
        landed_id = None
        if getattr(self, "_pending_launches", None):
            landed_id = self._merge_pending_launches(
                devin_sessions, devin_archived, cursor_id
            )
        self._sync_chain_tiers()
        self._sync_chain_groups()
        self._sync_queue_groups()
        # Unbound call: test fakes bind reload() without the other methods.
        self.total_jobs = len(Dashboard._scoped_jobs(self))
        self._recompute_pr_links()
        self._rebuild_rows()
        if landed_id:
            self._select_by_id(landed_id)
        self._start_mem_map()
        self._start_pr_link_scan()

    def _cursor_row_id(self):
        rows = getattr(self, "rows", None)
        cursor = getattr(self, "cursor", 0)
        if rows and 0 <= cursor < len(rows):
            return rows[cursor].get("id")
        return None

    def _groups_for_rows(self):
        """self.groups with each pending launch's placeholder listed in the
        group it was launched into, so the row sits under that header from
        the start; never written back."""
        launches = [
            l for l in getattr(self, "_pending_launches", None) or [] if l.get("gid")
        ]
        if not launches:
            return self.groups
        extra = {}
        for l in launches:
            extra.setdefault(l["gid"], []).append(l["job"]["_id"])
        return [
            {**g, "jobs": g["jobs"] + extra[g["id"]]} if g["id"] in extra else g
            for g in self.groups
        ]

    def _pending_jobs(self):
        return [
            launch["job"]
            for launch in getattr(self, "_pending_launches", None) or []
        ]

    def _next_launch_session(self, launch, sessions, archived, taken):
        """Oldest session this launch could have started, so back-to-back
        launches resolve in submission order."""
        floor = int(launch.get("submitted", 0)) - 1
        candidates = [
            s for s in sessions
            if s["id"] not in launch["before"]
            and s["id"] not in archived and s["id"] not in taken
            and not _started_before(s, floor)
        ]
        if not candidates:
            return None
        return min(
            candidates, key=lambda s: str(s.get("last_activity_at") or "")
        )

    def _land_launch(self, launch, sid):
        """Record the launch's category and group for the session it
        became; returns the joined group, if any."""
        self._pending_launches.remove(launch)
        if launch["cat"]:
            self.sidecar.setdefault(sid, {})["category"] = launch["cat"]
            self._save_sidecar()
        if launch["gid"]:
            return self._add_job_to_group(launch["gid"], sid)
        return None

    def _merge_pending_launches(self, sessions, archived, cursor_id):
        """Keep unresolved placeholders in the fresh job list; a launch whose
        session is already listed lands instead. Returns the id to select
        when the cursor was on a placeholder that landed."""
        launches = self._pending_launches
        taken, landed_id = set(), None
        for launch in list(launches):
            session = self._next_launch_session(
                launch, sessions, archived, taken
            )
            if session is None:
                self.jobs.append(launch["job"])
                continue
            taken.add(session["id"])
            self._land_launch(launch, session["id"])
            landed_job = next(
                (j for j in self.jobs if j["_id"] == session["id"]), None
            )
            if landed_job is not None:
                self._seed_activity(landed_job)
            if launch["job"]["_id"] == cursor_id:
                landed_id = session["id"]
        return landed_id

    def _recompute_pr_links(self):
        self.pr_by_url = pr_lookup_by_url(self.prs)
        (self.pr_links_by_job, self.pr_links_by_pr, self.pr_abbrevs,
         self.pr_link_sources) = pr_links_and_abbrevs(
            self.jobs, self.sidecar, self.pr_link_scan, self.prs,
            self.abbrev_overrides,
        )
        self._persist_pr_links()
        self._recompute_jira_links()

    def _recompute_jira_links(self):
        jira = getattr(self, "jira", None)
        issues = jira.cache["issues"].values() if jira else ()
        self.jira_links = _jira.jira_links_map(
            self.jobs, self.sidecar, issues, self.prs,
            name_of=_helper.display_name, branch_of=branch_of_cwd,
        )
        by_job, by_pr = {}, {}
        for key, entry in self.jira_links.items():
            for jid, _ in entry["jobs"]:
                by_job.setdefault(jid, []).append(key)
            for url, _ in entry["prs"]:
                by_pr.setdefault(url, []).append(key)
        self.jira_keys_by_job = {jid: sorted(keys) for jid, keys in by_job.items()}
        self.jira_keys_by_pr = {url: sorted(keys) for url, keys in by_pr.items()}
        self.jira_card_links = jira_card_links_from(
            self.jira_links, self.jobs, self.pr_by_url, self.pr_abbrevs,
            getattr(self, "activity_map", None) or {},
        )

    def _persist_pr_links(self):
        links = resolved_links_for_disk(
            self.pr_links_by_job, self.pr_link_sources
        )
        state = (self.pr_link_scan, links, self.pr_abbrevs)
        if state != self._pr_links_persisted:
            self._pr_links_persisted = state
            disk = _helper.load_pr_links_data()
            save_pr_links_cache(
                self.pr_link_scan, links, self.pr_abbrevs,
                abbrevs_prev=_helper.merge_abbrev_drift(
                    disk["abbrevs_prev"], disk["abbrevs"], self.pr_abbrevs
                ),
            )

    def _start_pr_link_scan(self):
        """Scan job transcripts for PR URLs off-thread; one follow-up pass if jobs changed."""
        thread = self._pr_scan_thread
        if thread is not None and thread.is_alive():
            self._pr_scan_rerun = True
            return
        self._pr_scan_rerun = False
        jobs, cache = list(self.jobs), dict(self.pr_link_scan)

        def work():
            self._pr_scan_result = build_pr_link_scan(jobs, cache)

        self._pr_scan_thread = threading.Thread(target=work, daemon=True)
        self._pr_scan_thread.start()

    def _poll_pr_link_scan(self):
        """Adopt a finished transcript scan. Returns True when it applied."""
        thread = self._pr_scan_thread
        if (self._pr_scan_rerun
                and thread is not None and not thread.is_alive()):
            self._start_pr_link_scan()
        result = self._pr_scan_result
        if result is None:
            return False
        self._pr_scan_result = None
        if result == self.pr_link_scan:
            return False
        self.pr_link_scan = result
        before = self.pr_links_by_job
        self._recompute_pr_links()
        if self.pr_links_by_job != before:
            self._rebuild_keeping_cursor()
        return True

    def _rebuild_keeping_cursor(self):
        keep_id = (
            self.rows[self.cursor]["id"]
            if self.rows and self.cursor < len(self.rows) else None
        )
        self._rebuild_rows()
        if keep_id:
            self._select_by_id(keep_id)

    def _start_mem_map(self):
        """Compute RSS + live activity per job off-thread; one follow-up pass if jobs changed."""
        thread = self._mem_map_thread
        if thread is not None and thread.is_alive():
            self._mem_map_rerun = True
            return
        self._mem_map_rerun = False
        self._last_activity_poll = time.monotonic()
        jobs = list(self.jobs)
        prev_cpu = getattr(self, "_cpu_sample", None)
        if getattr(self, "_ts_cache", None) is None:
            self._ts_cache = {}
        cache = self._ts_cache

        def work():
            mem, activity, cpu_sample = build_live_map(
                jobs, prev_cpu, cache,
                on_states=lambda m, a: setattr(self, "_mem_map_result", (m, a)),
            )
            self._cpu_sample = cpu_sample
            self._mem_map_result = (mem, activity)
            path = getattr(self, "_live_cache_path", None)
            if getattr(cache, "dirty", False) and path:
                _helper.save_live_cache(cache, path)

        self._mem_map_thread = threading.Thread(target=work, daemon=True)
        self._mem_map_thread.start()

    def _await_live_map(self, timeout=None):
        """Block (bounded) for the first activity pass so the first frame already
        shows live states; the state grouping would otherwise re-section once it lands."""
        thread = self._mem_map_thread
        if thread is not None:
            thread.join(FIRST_LIVE_MAP_WAIT_SECS if timeout is None else timeout)
        return self._poll_mem_map()

    def _poll_mem_map(self):
        """Apply a finished mem-map pass. Returns True when it applied."""
        thread = self._mem_map_thread
        if (self._mem_map_rerun
                and thread is not None and not thread.is_alive()):
            self._start_mem_map()
        result = self._mem_map_result
        if result is None:
            return False
        self._mem_map_result = None
        if isinstance(result, tuple):
            mem, activity = result
            if mem == self.mem_map and _activity_view(
                activity
            ) == _activity_view(getattr(self, "activity_map", None)):
                return False
            self.activity_map = activity
            if hasattr(self, "_recompute_jira_links"):
                self._recompute_jira_links()
        else:
            mem = result
        self.mem_map = mem
        keep_id = (
            self.rows[self.cursor]["id"]
            if self.rows and self.cursor < len(self.rows) else None
        )
        self._rebuild_rows()
        if keep_id:
            self._select_by_id(keep_id)
        return True

    def _apply_state(self, pins=None, current=None, active=None, groups=None):
        """
        Adopt pins/current/active/groups that were just written and rebuild
        the rows from the job list already in memory. Tier and group edits
        never change the job set, so a full reload() - jobs-dir rescan,
        `devin list`, sessions.db, `ps` - is 1-2s of work for nothing.
        """
        if pins is not None:
            self.pins, self.pin_set = list(pins), set(pins)
        if current is not None:
            self.current, self.current_set = list(current), set(current)
        if active is not None:
            self.active, self.active_set = list(active), set(active)
        if groups is not None:
            self.groups = groups
        self._sync_chain_tiers()
        self._sync_chain_groups()
        self._sync_queue_groups()
        self._rebuild_rows()

    def _sync_chain_tiers(self):
        """
        Keep every step of a chain on one importance tier in the stored
        state: a job that starts into a chain that is already pinned (or
        hoisted with `c`) is pinned/hoisted too. Without this the new step
        would sit on the regular tier, and a later pin toggle on the chain
        would pin it while unpinning its siblings.

        Runs on every reload, so a step that appears between refreshes is
        picked up as soon as it shows. Write failures are swallowed - the
        in-memory sets are still corrected, so the display is right even
        if the jobs dir is read-only.
        """
        chains = self._chains_by_name()
        if not chains:
            return

        pins, pin_set = list(self.pins), set(self.pins)
        current, current_set = list(self.current), set(self.current)
        active, active_set = list(self.active), set(self.active)
        for ids in chains.values():
            if any(i in pin_set for i in ids):
                for i in ids:
                    if i not in pin_set:
                        pins.append(i)
                        pin_set.add(i)
            if any(i in current_set for i in ids):
                for i in ids:
                    if i not in current_set:
                        current.append(i)
                        current_set.add(i)
            if any(i in active_set for i in ids):
                for i in ids:
                    if i not in active_set:
                        active.append(i)
                        active_set.add(i)

        if len(pins) != len(self.pins):
            self.pins, self.pin_set = pins, pin_set
            try:
                with open(self.jobs_dir / "pins.json", "w") as f:
                    json.dump(pins, f)
            except OSError:
                pass
        if len(current) != len(self.current):
            self.current, self.current_set = current, current_set
            try:
                self._write_current(current)
            except OSError:
                pass
        if len(active) != len(self.active):
            self.active, self.active_set = active, active_set
            try:
                self._write_active(active)
            except OSError:
                pass

    def _sync_queue_groups(self):
        """A queued step launches into the group its entry names, so keep that
        pointed at the group of the job it waits behind: a chain moved into,
        between or out of groups stays whole when queue-watch starts its later
        steps. Write failures are swallowed; memory is corrected either way."""
        queue = getattr(self, "queue", None)
        if not queue:
            return
        group_of = {}
        for g in self.groups:
            for j in g["jobs"]:
                group_of.setdefault(j, g["id"])
        known = {j["_id"] for j in self.jobs}
        regrouped, changed = _helper.regroup_queue(queue, group_of, known)
        if not changed:
            return
        self.queue = regrouped
        try:
            self.queue = _helper.sync_queue_groups(self.jobs_dir, group_of, known)
        except OSError:
            pass

    def _sync_chain_groups(self):
        """Only whole chains live in groups: a step whose sibling is in a group
        joins that group (the first group holding any step of the chain wins,
        other groups drop the chain). Runs on every reload so a step that starts
        into a grouped chain lands in the group at once. Write failures are
        swallowed; the in-memory list is corrected either way."""
        chains = self._chains_by_name()
        if not chains or not self.groups:
            return
        owner = {}
        for g in self.groups:
            members = set(g["jobs"])
            for cname, ids in chains.items():
                if cname not in owner and members & set(ids):
                    owner[cname] = g["id"]
        chain_of = {i: c for c, ids in chains.items() for i in ids}
        new_groups = []
        for g in self.groups:
            jobs = [
                j for j in g["jobs"]
                if owner.get(chain_of.get(j)) in (None, g["id"])
            ]
            for cname, ids in chains.items():
                if owner.get(cname) == g["id"]:
                    jobs.extend(i for i in ids if i not in jobs)
            new_groups.append({**g, "jobs": jobs})
        new_groups, _ = _helper.prune_empty_groups(new_groups)
        if new_groups == self.groups:
            return
        self.groups = new_groups
        try:
            self.groups = self._save_groups(new_groups)
        except OSError:
            pass

    def _switch_tab(self, name):
        if name == self.tab or name not in TABS:
            return
        self._tab_state[self.tab] = (
            self.cursor, self.scroll, set(self.selected), self.search,
            (self._jira_cursor_key(), self.jira_scroll),
        )
        self.tab = name
        state = self._tab_state.get(name, (0, 0, set(), "", (None, 0)))
        if len(state) == 4:
            state = state + ((None, 0),)
        self.cursor, self.scroll, selected, self.search, jira_state = state
        jira_key, jira_scroll = jira_state
        if not isinstance(jira_key, str):
            jira_key = None
        self.selected = set(selected)
        self.searching = False
        self.rows = []
        if name == TAB_PRS and not self._prs_cache_loaded:
            self._prs_cache_loaded = True
            cached = load_prs_cache()
            if cached:
                self.prs, self.prs_data_at = cached
        if name == TAB_PRS and self.prs_fetched_at is None:
            self._fetch_prs()
        self._rebuild_rows()
        if name == TAB_JIRA and self.jira is not None:
            self._jira_select_key(jira_key)
            self.jira_scroll = jira_scroll
            self._jira_clamp()
            self._jira_shown = True
            self._start_jira_sync()
        if name == TAB_DOCKER:
            self._start_docker_sync()

    # ── Docker tab ────────────────────────────────────────────────────

    def _docker_sync_in_flight(self):
        thread = self._docker_thread
        return thread is not None and thread.is_alive()

    def _start_docker_sync(self, announce=False, actions=None):
        """Background snapshot, run after any `actions` ((verb, ids) pairs).
        While a snapshot is running, actions queue and start right after it;
        otherwise a running sync makes this a no-op."""
        actions = list(actions or ())
        if actions:
            pending = dict(self._docker_pending)
            for verb, ids in actions:
                for cid in ids:
                    pending[cid] = _docker.DOCKER_PENDING_LABELS.get(verb, verb)
            self._docker_pending = pending
        if self._docker_sync_in_flight():
            self._docker_announce = self._docker_announce or announce
            self._docker_queued_actions = (
                list(self._docker_queued_actions) + actions
            )
            return
        self._docker_announce = self._docker_announce or announce
        self._docker_result = None
        if self._docker_dev_ports is None:
            self._docker_dev_ports = {}
        dev_ports = self._docker_dev_ports
        prev_serving = dict(self._docker_prev_serving or {})
        now = time.monotonic()
        probe = (
            self._docker_last_probe_mono is None
            or now - self._docker_last_probe_mono >= _docker.DOCKER_SERVING_SECS
        )
        if probe:
            self._docker_last_probe_mono = now

        def work():
            messages = []
            try:
                for verb, ids in actions:
                    _ok, message = _docker.container_action(verb, ids)
                    messages.append(message)
                snapshot = _docker.fetch_snapshot(dev_ports, prev_serving, probe)
            except Exception as exc:  # noqa: BLE001 - surfaced as the tab error
                snapshot = _docker.DockerSnapshot(
                    (), f"docker: {exc}", time.monotonic(), 0
                )
            acted = [cid for _verb, ids in actions for cid in ids]
            self._docker_result = (snapshot, messages, acted)

        self._docker_thread = threading.Thread(target=work, daemon=True)
        self._docker_thread.start()

    def _poll_docker_sync(self):
        """Apply a finished background snapshot. Returns True when it applied."""
        result = self._docker_result
        if result is None:
            return False
        self._docker_result = None
        snapshot, messages, acted = result
        self.docker_snapshot = snapshot
        self.docker_error = snapshot.error
        self.docker_fetched_mono = time.monotonic()
        if not snapshot.error:
            self._docker_prev_serving = {
                c.id: c.serving for c in snapshot.containers
            }
        self._docker_pending = {
            cid: label for cid, label in self._docker_pending.items()
            if cid not in set(acted)
        }
        if self.tab == TAB_DOCKER and not self.zombie_mode:
            live = {c.id for c in snapshot.containers}
            self.selected &= live
            self._docker_rebuild_keeping_cursor()
        if messages:
            self.flash_msg = "; ".join(messages)
        elif self._docker_announce:
            running = sum(_docker.is_running(c) for c in snapshot.containers)
            self.flash_msg = (
                snapshot.error if snapshot.error
                else f"Refreshed — {len(snapshot.containers)} containers "
                     f"({running} running)"
            )
        self._docker_announce = False
        queued, self._docker_queued_actions = (
            list(self._docker_queued_actions), ()
        )
        if queued:
            self._start_docker_sync(actions=queued)
        return True

    def _docker_rebuild_keeping_cursor(self):
        keep = self.rows[self.cursor]["id"] if self.rows and self.cursor < len(self.rows) else None
        self._rebuild_rows()
        if keep:
            self._select_by_id(keep)

    def _docker_rows(self):
        snapshot = self.docker_snapshot
        if snapshot is None:
            return []
        shown = _docker.filter_containers(snapshot.containers, self.search)
        return [
            {"id": c.id, "kind": ROW_DOCKER, "name": c.name,
             "selectable": True, "container": c}
            for c in _docker.sort_containers(
                shown, self.docker_sort, self.docker_sort_desc, self.docker_pins
            )
        ]

    def _docker_targets(self):
        """Containers of the selected rows (row order), else the cursor row."""
        if self.selected:
            return [
                r["container"] for r in self.rows
                if r["kind"] == ROW_DOCKER and r["id"] in self.selected
            ]
        if self.rows and self.cursor < len(self.rows):
            row = self.rows[self.cursor]
            if row["kind"] == ROW_DOCKER:
                return [row["container"]]
        return []

    def _docker_cycle_sort(self):
        keys = _docker.DOCKER_SORT_KEYS
        idx = keys.index(self.docker_sort) if self.docker_sort in keys else -1
        self._docker_set_sort(keys[(idx + 1) % len(keys)])

    def _docker_set_sort(self, key):
        if key == self.docker_sort:
            self.docker_sort_desc = not self.docker_sort_desc
        else:
            self.docker_sort, self.docker_sort_desc = key, False
        self._docker_rebuild_keeping_cursor()

    def _docker_run_action(self, verb, containers):
        self.selected.clear()
        self._start_docker_sync(actions=[(verb, [c.id for c in containers])])

    def _docker_confirm_action(self, verb, containers):
        count = len(containers)
        noun = "container" if count == 1 else "containers"
        title = f"{verb.title()} {count} {noun}?"
        if self._confirm(title, [c.name for c in containers]):
            self._docker_run_action(verb, containers)

    def _action_docker_restart(self):
        targets = self._docker_targets()
        running = [
            c for c in targets
            if _docker.is_running(c) and c.id not in self._docker_pending
        ]
        if not running:
            self.flash_msg = (
                "Nothing to restart — stopped or busy (x starts a stopped container)"
                if targets else "Select a container first"
            )
            return
        self._docker_confirm_action("restart", running)

    def _action_docker_toggle(self):
        """x: stop the running targets, or start them when none is running."""
        targets = [
            c for c in self._docker_targets() if c.id not in self._docker_pending
        ]
        if not targets:
            self.flash_msg = "Select a container first"
            return
        running = [c for c in targets if _docker.is_running(c)]
        self._docker_confirm_action(
            "stop" if running else "start", running or targets
        )

    def _action_docker_logs(self):
        targets = self._docker_targets()
        if targets:
            self._show_docker_logs(targets[0])

    def _action_docker_info(self):
        targets = self._docker_targets()
        if not targets:
            return
        c = targets[0]
        self._show_text_modal(
            f"{c.name} — docker inspect", _docker.inspect_sections(c.id)
        )

    def _action_docker_pin(self):
        targets = self._docker_targets()
        if not targets:
            self.flash_msg = "Select a container first"
            return
        names = {c.name for c in targets}
        if names <= self.docker_pins:
            self.docker_pins = self.docker_pins - names
            verb = "Unpinned"
        else:
            self.docker_pins = self.docker_pins | names
            verb = "Pinned"
        _docker.save_docker_pins(self.docker_pins)
        self._docker_rebuild_keeping_cursor()
        self.flash_msg = f"{verb} {', '.join(sorted(names))}"

    def _action_docker_copy(self):
        targets = self._docker_targets()
        if not targets:
            self.flash_msg = "Select a container first"
            return
        if _copy_to_clipboard("\n".join(c.name for c in targets)):
            self.flash_msg = f"Copied {len(targets)} name(s)"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _action_docker_refresh(self):
        self._start_docker_sync(announce=True)
        self.flash_msg = "Refreshing containers…"

    def _show_docker_logs(self, container):
        """Full-screen follow viewer over `docker logs -f` for one container."""
        lines, lock = [], threading.Lock()
        try:
            proc = subprocess.Popen(
                [_docker.DOCKER_BIN, "logs", "-f", "--tail", "300",
                 "--timestamps", container.id],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace",
            )
        except OSError as exc:
            self.flash_msg = f"docker logs failed: {exc}"
            return

        def read():
            for raw in proc.stdout:
                stamp, _, body = raw.rstrip("\n").partition(" ")
                text = strip_control_chars(
                    _docker.ANSI_RE.sub("", body).replace("\t", "    "), keep=""
                )
                with lock:
                    lines.append((_docker.local_stamp(stamp), text))
                    del lines[:-_docker.DOCKER_LOG_LINES]

        threading.Thread(target=read, daemon=True).start()
        follow, stamps, scroll = True, True, 0
        self._disable_mouse()
        try:
            while True:
                h, w = self.scr.getmaxyx()
                visible = max(1, h - 3)
                with lock:
                    snap = list(lines)
                top_max = max(0, len(snap) - visible)
                scroll = top_max if follow else max(0, min(scroll, top_max))
                self.scr.erase()
                head = (
                    f" {container.name} — logs  "
                    f"[{'follow' if follow else 'paused'}]  {len(snap)} lines"
                )
                self._safe_addstr(0, 0, head, curses.A_BOLD)
                self._safe_addstr(1, 0, "─" * max(0, w - 1), curses.A_DIM)
                for i, (stamp, text) in enumerate(snap[scroll:scroll + visible]):
                    if stamps:
                        self._safe_addstr(
                            2 + i, 0, stamp, curses.color_pair(C_DIM) | curses.A_DIM
                        )
                        self._safe_addstr(2 + i, 9, text)
                    else:
                        self._safe_addstr(2 + i, 0, text)
                self._safe_addstr(
                    h - 1, 0,
                    " ↑/↓ PgUp/PgDn scroll · G/End=follow · f=follow toggle · "
                    "t=timestamps · q/Esc/← close",
                    curses.color_pair(C_DIM) | curses.A_DIM,
                )
                self.scr.refresh()
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue
                    if ch == 27:
                        return
                if ch in (ord("q"), ord("h"), curses.KEY_LEFT):
                    return
                if ch in (curses.KEY_UP, ord("k")):
                    follow, scroll = False, scroll - 1
                elif ch in (curses.KEY_DOWN, ord("j")):
                    scroll += 1
                elif ch == curses.KEY_PPAGE:
                    follow, scroll = False, scroll - visible
                elif ch in (curses.KEY_NPAGE, ord(" ")):
                    scroll += visible
                elif ch in (curses.KEY_HOME, ord("g")):
                    follow, scroll = False, 0
                elif ch in (curses.KEY_END, ord("G")):
                    follow = True
                elif ch == ord("f"):
                    follow = not follow
                elif ch == ord("t"):
                    stamps = not stamps
                if (not follow and scroll >= top_max
                        and ch in (curses.KEY_DOWN, ord("j"), curses.KEY_NPAGE, ord(" "))):
                    follow = True
        finally:
            self._enable_mouse()
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()

    def _docker_title_counts(self):
        snapshot = self.docker_snapshot
        if snapshot is None:
            return ""
        containers = snapshot.containers
        running = sum(_docker.is_running(c) for c in containers)
        return (
            f" {len(containers)} containers  {running} running  "
            f"{len(containers) - running} stopped"
        )

    def _docker_title_opts(self):
        if self._docker_sync_in_flight() and (
            self.docker_snapshot is None or self._docker_announce
        ):
            return "  fetching…"
        if self.docker_error:
            return "  docker unreachable"
        arrow = "▼" if self.docker_sort_desc else "▲"
        opts = f"  sort:{self.docker_sort}{arrow}"
        if self.docker_fetched_mono is not None:
            ago = int(time.monotonic() - self.docker_fetched_mono)
            opts += f"  fetched {ago}s ago"
        return opts

    def _draw_docker(self, h, w):
        lay = self._layout()
        self._docker_header_spans = []
        for text, key, x0, x1 in _docker.format_container_header(
            w, self.docker_sort, self.docker_sort_desc
        ):
            active = key == self.docker_sort and key is not None
            attr = (
                curses.A_BOLD | curses.A_UNDERLINE if active else curses.A_DIM
            )
            self._safe_addstr(lay.header_y, x0, text.rstrip(), attr)
            if key:
                self._docker_header_spans.append((x0, x1, key))
        self._safe_addstr(lay.sep_y, 0, "─" * max(0, w - 1), curses.A_DIM)
        status = f" {self.cursor + 1 if self.rows else 0}/{len(self.rows)} "
        self._safe_addstr(
            lay.sep_y, max(0, w - len(status) - 2), status, curses.A_DIM
        )
        if not self.rows:
            if self.docker_snapshot is None:
                msg = "Fetching containers…"
            elif self.docker_error:
                msg = f"{self.docker_error}  (r retries)"
            elif self.search:
                msg = "No containers match — Esc clears the filter"
            else:
                msg = "No containers"
            self._safe_addstr(lay.rows_y, 1, msg, curses.color_pair(C_DIM) | curses.A_DIM)
            return
        tone_attrs = self._docker_tone_attrs()
        bottom = h - 2
        row_y = lay.rows_y
        ri = self.scroll
        while row_y < bottom and ri < len(self.rows):
            row = self.rows[ri]
            c = row["container"]
            segments = _docker.format_container_row(
                c, w, c.name in self.docker_pins,
                pending=self._docker_pending.get(c.id),
            )
            base = curses.A_REVERSE if ri == self.cursor else 0
            x = 0
            if row["id"] in self.selected:
                segments[0] = (segments[0][0][0] + "●", segments[0][1])
            for text, tone in segments:
                self._safe_addstr(row_y, x, text, base | tone_attrs.get(tone, 0))
                x += display_width(text)
            if ri == self.cursor:
                self._safe_addstr(row_y, x, " " * max(0, w - 1 - x), base)
            row_y += 1
            ri += 1
        self._safe_addstr(
            h - 2, 0, _docker.format_totals([r["container"] for r in self.rows]),
            curses.color_pair(C_DIM) | curses.A_DIM,
        )

    @staticmethod
    def _docker_tone_attrs():
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        return {
            _docker.TONE_RUNNING: curses.color_pair(C_GREEN),
            _docker.TONE_STOPPED: dim,
            _docker.TONE_READY: curses.color_pair(C_GREEN),
            _docker.TONE_BUSY: curses.color_pair(C_YELLOW),
            _docker.TONE_ERROR: curses.color_pair(C_RED) | curses.A_BOLD,
            _docker.TONE_TRANSITION: curses.color_pair(C_CYAN),
            _docker.TONE_MUTED: dim,
            _docker.TONE_PIN: curses.color_pair(C_YELLOW),
        }

    def _docker_mouse(self, mx, my, bstate):
        if bstate & curses.BUTTON4_PRESSED:
            self._move_cursor(-3)
            return
        if self._is_wheel_down(bstate):
            self._move_cursor(3)
            return
        click = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        if not bstate & click:
            return
        lay = self._layout()
        if my == lay.header_y:
            for x0, x1, key in self._docker_header_spans or ():
                if x0 <= mx < x1:
                    self._docker_set_sort(key)
                    return
            return
        ri = self.scroll + my - lay.rows_y
        if my < lay.rows_y or not 0 <= ri < len(self.rows):
            return
        self.cursor = ri
        self._clamp_scroll()
        if bstate & curses.BUTTON1_DOUBLE_CLICKED:
            self._action_docker_logs()

    def _handle_docker_key(self, ch):
        nrows = len(self.rows)
        if ch == ord("q"):
            return self._confirm_quit()
        elif ch == curses.KEY_DOWN:
            self._move_cursor(1)
        elif ch == curses.KEY_UP:
            if self._cursor_at_top():
                self._tab_focus = TABS.index(TAB_DOCKER)
            else:
                self._move_cursor(-1)
        elif ch in (4, curses.KEY_SF):
            self._jump_cursor(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):
            self._jump_cursor(-JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._move_cursor(self._page_step())
        elif ch == curses.KEY_PPAGE:
            self._move_cursor(-self._page_step())
        elif ch == curses.KEY_HOME:
            self.cursor = 0
            self._clamp_scroll()
        elif ch == curses.KEY_END:
            self.cursor = max(0, nrows - 1)
            self._clamp_scroll()
        elif ch == ord(" "):
            self._toggle_select()
        elif ch == ord("/") or ch == ord("f"):
            self.searching = True
            self.search = ""
        elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l")):
            self._action_docker_logs()
        elif ch == ord("i"):
            self._action_docker_info()
        elif ch == ord("R"):
            self._action_docker_restart()
        elif ch == ord("x"):
            self._action_docker_toggle()
        elif ch in (ord("t"), ord("p")):
            self._action_docker_pin()
        elif ch == ord("s"):
            self._docker_cycle_sort()
        elif ch == ord("r"):
            self._action_docker_refresh()
        elif ch == ord("y"):
            self._action_docker_copy()
        elif ch == ord("."):
            self._action_menu()
        elif ch == ord("S"):
            self._action_settings()
        elif ch == ord("?"):
            self._show_help()
        elif ch == ord("m"):
            self._show_top_memory()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._clamp_scroll()
        return True

    # ── Jira tab ──────────────────────────────────────────────────────

    def _jira_build_board(self):
        if self.jira is None:
            return None
        self._jira_render_memo = {}
        return _jira.build_board(
            self.jira.cache["issues"].values(), self.jira.columns,
            hidden=self.jira.hidden, filter_query=self.search,
            pins=self.jira.pins, ghosts=self.jira.cache.get("ghosts"),
            now=time.time(), hidden_keys=self.jira.cache.get("hidden"),
            ghost_session=self.jira_ghosts_session, ghost_ttl_mins=self.jira_ghost_ttl,
            links=self.jira_card_links, sort_mode=self.jira_sort,
            collapsed=self.jira.collapsed, hide_empty=self.jira_hide_empty,
            identity=self.jira.cache.get("identity"),
            groups=self.jira.groups,
        )

    def _jira_protected_keys(self):
        pins = self.jira.pins
        return set(pins["pinned"]) | set(pins["current"]) | set(pins.get("active") or [])

    def _jira_sync_in_flight(self):
        thread = self._jira_thread
        return thread is not None and thread.is_alive()

    def _start_jira_sync(self, kind=None, announce=False, force=False):
        """Background Jira sync; no-op without credentials or while one runs."""
        jira = self.jira
        if jira is None or jira.client is None:
            return
        if self._jira_sync_in_flight():
            self._jira_announce = self._jira_announce or announce
            return
        if force:
            jira.cache["error"] = None
            self.jira_error = ""
        if kind is None:
            kind = _jira.plan_sync(
                jira.cache, time.time(), visible=self.tab == TAB_JIRA
            )
            if kind is None:
                return
        self._jira_announce = self._jira_announce or announce
        self._jira_result = None
        snapshot = copy.deepcopy(jira.cache)
        client, columns = jira.client, jira.columns
        watched = list(jira.pins["watched"])
        done_days = self.jira_done_days

        def work():
            self._jira_result = _jira.perform_sync(
                client, snapshot, kind, columns, done_days=done_days, watched=watched
            )

        self._jira_sync_started_mono = time.monotonic()
        self._jira_thread = threading.Thread(target=work, daemon=True)
        self._jira_thread.start()

    def _poll_jira_sync(self):
        """Apply a finished background sync. Returns True when it applied."""
        result = self._jira_result
        if result is None or self.searching or self.jira is None:
            return False
        self._jira_result = None
        watched = list(self.jira.pins["watched"])
        now = time.time()
        keep = self._jira_cursor_key()
        before = self.jira.cache["issues"]
        cache, new_ghosts, summary = _jira.apply_sync_result(
            self.jira.cache, result, now, watched=watched,
            protected=self._jira_protected_keys(), session=self.jira_ghosts_session,
            ttl_mins=self.jira_ghost_ttl, done_days=self.jira_done_days,
        )
        self.jira.cache = cache
        pins, _dropped = _jira.prune_jira_pins(self.jira.pins, cache, now)
        if self._jira_pins_signature(pins) != self._jira_pins_signature(self.jira.pins):
            self.jira.pins = pins
            _jira.save_jira_pins(self.jobs_dir, pins)
        self.jira_ghosts_session = (
            set(self.jira_ghosts_session) | set(new_ghosts)
        ) & set(cache.get("ghosts") or {})
        if result.get("ok"):
            self.jira_synced_mono = time.monotonic()
        self.jira_error = _jira.error_status_text(cache.get("error"), now)
        self._recompute_jira_links()
        if result.get("ok") and self.jira_notify:
            keys = set(watched) | self._jira_protected_keys()
            items = _jira.notifications_for(before, cache["issues"], keys)
            deliver, self._jira_notified = _jira.throttle_notifications(
                items, self._jira_notified or {}, now
            )
            self._jira_notify(deliver)
        if self.tab == TAB_JIRA and not self.zombie_mode:
            self._rebuild_rows()
            self._jira_select_key(keep)
        if self._jira_announce:
            self._jira_announce = False
            self.flash_msg = summary
        return True

    def _jira_notify(self, items):
        notifier = self._jira_notifier or _deliver_jira_notification
        for key, text in items:
            issue = self.jira.cache["issues"].get(key) or {}
            notifier(
                _jira.notification_title(key, text), issue.get("summary", ""),
                issue.get("url", ""),
            )

    @staticmethod
    def _jira_pins_signature(pins):
        return (
            list(pins.get("pinned") or []), list(pins.get("current") or []),
            list(pins.get("active") or []),
            list(pins.get("watched") or []), dict(pins.get("seen") or {}),
        )

    def _jira_visible_columns(self):
        return self.jira_board["columns"] if self.jira_board else []

    def _jira_expanded_lines(self, card, width):
        memo = self._jira_render_memo
        key = (card["key"], width, card.get("updated"))
        if memo is not None and key in memo:
            return memo[key]
        lines = _jira.render_wiki_lines(card.get("description"), width)
        if memo is not None:
            memo[key] = lines
        return lines

    def _jira_two_line(self, layout):
        return self.jira_card_lines == 2 or not layout.meta_inline

    def _jira_row_height(self, row):
        if row.kind == "header":
            return 1
        layout = _jira.row_layout(self.scr.getmaxyx()[1], self.jira_key_w)
        height = 2 if self._jira_two_line(layout) else 1
        card = row.card
        if card["key"] in self.jira_expanded:
            w = self.scr.getmaxyx()[1]
            n = len(self._jira_expanded_lines(card, w - 1 - self._jira_summary_x()))
            height += min(n, _jira.JIRA_EXPAND_LINES)
            if n > _jira.JIRA_EXPAND_LINES:
                height += 1
        return height

    def _jira_summary_x(self):
        return _jira.row_layout(self.scr.getmaxyx()[1], self.jira_key_w).summary_x

    def _jira_scroll_into_view(self, avail):
        rows = self.jira_rows
        cursor = max(0, min(self.jira_cursor, len(rows) - 1)) if rows else 0
        scroll = min(max(0, self.jira_scroll), cursor)
        heights = [self._jira_row_height(r) for r in rows]
        while scroll < cursor and sum(heights[scroll:cursor + 1]) > avail:
            scroll += 1
        self.jira_scroll = scroll

    @staticmethod
    def _jira_tone_styles():
        pairs = {"red": C_RED, "yellow": C_YELLOW, "green": C_GREEN}
        styles = {}
        for name, tone in _jira.JIRA_TONES.items():
            attr = (curses.A_BOLD if tone.bold else 0) | (curses.A_DIM if tone.dim else 0)
            if tone.color:
                attr |= curses.color_pair(pairs[tone.color])
            styles[name] = attr
        styles["underline"] = curses.A_UNDERLINE
        return styles

    @staticmethod
    def _review_tone_styles():
        return {
            "add": curses.color_pair(C_GREEN),
            "del": curses.color_pair(C_RED),
            "hunk": curses.color_pair(C_CYAN),
            "thread": curses.color_pair(C_CYAN) | curses.A_BOLD,
            "emphasis": curses.A_BOLD,
            "muted": curses.A_DIM | curses.color_pair(C_DIM),
            "ci.pass": curses.color_pair(C_GREEN),
            "ci.pending": curses.color_pair(C_YELLOW),
            "": 0,
        }

    def _jira_draw_segments(self, y, x, segments, base_attr, width, styles=None):
        styles = styles if styles is not None else self._jira_tone_styles()
        used = 0
        for text, style in segments:
            room = width - used
            if room <= 0:
                break
            shown = text if _jira.text_width(text) <= room else _jira.fit(text, room)
            self._safe_addstr(y, x + used, shown, base_attr | styles.get(style, 0))
            used += _jira.text_width(shown)

    def _jira_draw_card_line(self, y, x, segments, base_attr, width):
        """Whole line in one call, then toned segments overdrawn in place."""
        self._safe_addstr(y, x, "".join(t for t, _ in segments), base_attr)
        styles = self._jira_tone_styles()
        used = 0
        for text, tone in segments:
            if used >= width:
                break
            if tone:
                self._safe_addstr(y, x + used, text, base_attr | styles.get(tone, 0))
            used += _jira.text_width(text)

    def _draw_jira(self, h, w):
        lay = self._layout()
        rows = self.jira_rows
        self.jira_hits = []
        if not rows:
            state = self._jira_state()
            if state == "nocreds":
                msg = "No Jira credentials — press Enter to set JIRA_EMAIL / JIRA_API_TOKEN"
                note = "(saved to .env)"
                if display_width(f" {msg} {note}") < w:
                    msg = f"{msg} {note}"
                else:
                    self._safe_addstr(lay.rows_y + 1, 0, f" {note}", curses.A_DIM)
            elif state == "syncing":
                started = self._jira_sync_started_mono
                elapsed = int(time.monotonic() - started) if started is not None else 0
                msg = "Syncing your tickets…" + (f" {elapsed}s" if elapsed >= 2 else "")
            elif state == "filtered":
                msg = "No tickets match — Esc clears the filter"
            else:
                msg = "No tickets assigned to you — W watches one by key, r syncs again"
            self._safe_addstr(lay.rows_y, 0, " " + msg, curses.A_DIM)
            return
        layout = _jira.row_layout(w, self.jira_key_w)
        avail = h - lay.rows_y - 1
        now = time.time()
        dim = curses.A_DIM
        heads = [("KEY", layout.key_x), ("SUMMARY", layout.summary_x)]
        if layout.type_x is not None:
            if layout.meta_inline:
                heads.append(("T", layout.type_x))
                heads.append(("PRIORITY", layout.prio_x))
                heads.append(("REPORTER", layout.reporter_x))
                heads.append(("FILED", layout.filed_x + _jira.FILED_W - 5))
            else:
                heads.append(("TP" if layout.tp_merged else "T P", layout.type_x))
        if layout.age_x is not None:
            heads.append(("UPD", layout.age_x + _jira.AGE_W - 3))
        heads.append(("LINKS", layout.links_x))
        for text, x in heads:
            self._safe_addstr(lay.header_y, x, text, dim)
        self._safe_addstr(lay.sep_y, 0, "─" * (w - 1), dim)
        position = f" {self.jira_cursor + 1}/{len(rows)} "
        self._safe_addstr(lay.sep_y, max(0, w - 1 - len(position)), position, dim)
        self._jira_scroll_into_view(avail)
        hits = []
        limit = lay.rows_y + avail
        y = lay.rows_y
        for ri in range(self.jira_scroll, len(rows)):
            if y >= limit:
                break
            row = rows[ri]
            is_cursor = ri == self.jira_cursor
            if row.kind == "header":
                segs = _jira.header_segments(row.group, w)
                self._jira_draw_card_line(
                    y, 0, segs, curses.A_REVERSE if is_cursor else 0, w - 1
                )
                hits.append((y, y + 1, 0, w, "header", ri))
                y += 1
                continue
            card = row.card
            height = self._jira_row_height(row)
            attr = curses.A_REVERSE if is_cursor else (
                curses.A_DIM if card.get("ghost") else 0
            )
            wrap = self._jira_two_line(layout)
            segs = _jira.row_segments(
                row, layout, selected=card["key"] in self.selected, now=now,
                stale_days=self.jira_stale_days, wrap=wrap,
            )
            self._jira_draw_card_line(y, 0, segs, attr, w - 1)
            links = card.get("links") or {}
            cell = "".join(t for t, _ in _jira.links_cell(links, layout.links_w))
            if links.get("prs") and not layout.compact_links:
                label, url = links["prs"][0]
                pos = cell.find(label)
                if pos >= 0:
                    x = layout.links_x + _jira.text_width(cell[:pos])
                    hits.append((y, y + 1, x, x + _jira.text_width(label), "pr", url))
            if links.get("jobs", 0) > 0:
                token = "⚙%d%s" % (links["jobs"], "!" if links.get("blocked") else "")
                pos = cell.find(token)
                if pos >= 0:
                    x = layout.links_x + _jira.text_width(cell[:pos])
                    hits.append((y, y + 1, x, x + _jira.text_width(token), "jobs", ri))
            y_next = y + 1
            if wrap:
                split = _jira.summary_split(card, layout.summary_w, wrap)
                if y_next < limit:
                    self._jira_draw_card_line(
                        y_next, 0,
                        _jira.line2_segments(card, layout, split.remainder, now),
                        curses.A_DIM | (curses.A_REVERSE if is_cursor else 0), w - 1,
                    )
                y_next += 1
            if card["key"] in self.jira_expanded:
                desc_w = w - 1 - layout.summary_x
                desc_attr = curses.A_DIM | (curses.A_REVERSE if is_cursor else 0)
                rendered = self._jira_expanded_lines(card, desc_w)
                shown = rendered[:_jira.JIRA_EXPAND_LINES]
                for li, segments in enumerate(shown):
                    if y_next + li >= limit:
                        break
                    self._safe_addstr(y_next + li, 0, " " * (w - 1), desc_attr)
                    self._jira_draw_segments(
                        y_next + li, layout.summary_x, segments, desc_attr, desc_w
                    )
                if len(rendered) > len(shown) and y_next + len(shown) < limit:
                    self._safe_addstr(
                        y_next + len(shown), 0, " " * (w - 1), desc_attr
                    )
                    self._safe_addstr(
                        y_next + len(shown), layout.summary_x,
                        _jira.fit("… (Enter for the full ticket)", desc_w), desc_attr,
                    )
                hits.append((y_next, y + height, 0, w, "desc", ri))
            hits.append((y, y + height, 0, w, "ticket", ri))
            y += height
        self.jira_hits = hits

    def _jira_title_counts(self):
        board = self.jira_board
        if not board or not board["total"]:
            return " No tickets"
        parts = [f"{board['total']} tickets"]
        for col_id, label in (("progress", "in progress"), ("blocked", "blocked")):
            n = board["counts"].get(col_id, 0)
            if n and col_id not in self.jira.hidden:
                parts.append(f"{n} {label}")
        return " " + " · ".join(parts)

    def _jira_title_opts(self):
        return f"  sort:{self.jira_sort}" + self._jira_sync_opts()

    def _jira_sync_opts(self):
        cache = self.jira.cache if self.jira else {}
        synced = cache.get("synced_at")
        cached = (
            f" (cached {_jira.age_text(synced, time.time())} ago)"
            if synced else ""
        )
        wait = self._jira_backoff_secs()
        retry = f" · retry in {wait}s" if wait else (" · retry: r" if self._jira_auth_blocked() else "")
        if self._jira_sync_in_flight():
            return "  syncing…" + cached
        if self.jira_synced_mono is not None:
            ago = int(time.monotonic() - self.jira_synced_mono)
            return f"  synced {ago}s ago" + retry
        if synced:
            return f"  cached {_jira.age_text(synced, time.time())} ago" + retry
        return "  not synced" + retry

    def _jira_auth_blocked(self):
        cache = self.jira.cache if self.jira else {}
        return (cache.get("error") or {}).get("kind") == "auth"

    def _jira_backoff_secs(self):
        cache = self.jira.cache if self.jira else {}
        return _jira.backoff_seconds(cache.get("error"), time.time())

    def _jira_cache_is_stale(self):
        if self.jira is None or self.jira_synced_mono is not None or self._jira_sync_in_flight():
            return False
        synced = _jira.parse_jira_time(self.jira.cache.get("synced_at"))
        every = _jira.jira_refresh_secs()
        return bool(every and synced is not None and time.time() - synced > 2 * every)

    def _jira_state(self):
        if self.jira_rows:
            return "board"
        if self.jira is None or self.jira.client is None:
            return "nocreds"
        if self.search:
            return "filtered"
        if self._jira_sync_in_flight() and not self.jira.cache["issues"]:
            return "syncing"
        return "empty"

    def _jira_cursor_row(self):
        rows = self.jira_rows
        if not rows or not 0 <= self.jira_cursor < len(rows):
            return None
        return rows[self.jira_cursor]

    def _jira_cursor_card(self):
        row = self._jira_cursor_row()
        return row.card if row is not None else None

    def _jira_cursor_key(self):
        card = self._jira_cursor_card()
        return card["key"] if card else None

    def _jira_build_list(self):
        board = self.jira_board
        columns = board["columns"] if board else []
        self.jira_groups = _jira.build_groups(
            board, time.time(), self.jira_stale_days
        ) if board else []
        self.jira_rows = _jira.flatten_rows(self.jira_groups)
        longest = max(
            (len(card["key"]) for col in columns for card in col["cards"]), default=0
        )
        self.jira_key_w = max(8, min(14, longest))

    def _jira_select_key(self, key):
        if key:
            for ri, row in enumerate(self.jira_rows):
                if row.kind == "ticket" and row.card["key"] == key:
                    self.jira_cursor = ri
                    return
            for ri, row in enumerate(self.jira_rows):
                if row.kind == "header" and any(c["key"] == key for c in row.group.cards):
                    self.jira_cursor = ri
                    return
        self._jira_clamp()

    def _jira_select_group(self, group_id):
        for ri, row in enumerate(self.jira_rows):
            if row.kind == "header" and row.group.id == group_id:
                self.jira_cursor = ri
                return
        self._jira_clamp()

    def _jira_clamp(self):
        n = len(self.jira_rows)
        self.jira_cursor = max(0, min(self.jira_cursor, n - 1)) if n else 0
        self.jira_scroll = max(0, min(self.jira_scroll, self.jira_cursor))

    def _jira_at_top(self):
        return self.jira_cursor == 0

    def _jira_move(self, delta):
        if not self.jira_rows:
            return
        self.jira_cursor = max(0, min(len(self.jira_rows) - 1, self.jira_cursor + delta))

    def _jira_move_group(self, delta):
        rows = self.jira_rows
        order = range(self.jira_cursor + 1, len(rows)) if delta > 0 \
            else range(self.jira_cursor - 1, -1, -1)
        for ri in order:
            if rows[ri].kind == "header":
                self.jira_cursor = ri
                return

    def _jira_right(self):
        row = self._jira_cursor_row()
        if row is None:
            return
        if row.group.folded:
            self._jira_fold(False)
        elif row.kind == "header":
            self._jira_move(1)

    def _jira_left(self):
        key = self._jira_cursor_key()
        if key in self.jira_expanded:
            self.jira_expanded.discard(key)
        else:
            self._jira_fold(True)

    def _jira_targets(self):
        """Selected cards in list order, else the card under the cursor."""
        if self.selected:
            return [
                card for group in self.jira_groups
                for card in group.cards if card["key"] in self.selected
            ]
        card = self._jira_cursor_card()
        return [card] if card else []

    def _jira_toggle_select(self):
        key = self._jira_cursor_key()
        if key:
            self.selected.symmetric_difference_update({key})

    def _jira_pin_tier(self, key):
        return _jira.pin_tier(self.jira.pins, key)

    def _commit_jira_pins(self, pinned, current, active=None):
        keep = self._jira_cursor_key()
        pins = dict(self.jira.pins)
        if active is None:
            active = pins.get("active") or []
        pins["pinned"], pins["current"], pins["active"] = pinned, current, active
        self.jira.pins = pins
        _jira.save_jira_pins(self.jobs_dir, pins)
        self.selected.clear()
        self._rebuild_rows()
        self._jira_select_key(keep)

    def _jira_target_keys(self):
        return [c["key"] for c in self._jira_targets()]

    def _action_jira_current(self):
        targets = self._jira_target_keys()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        current, on, off = self._toggle_urls(self.jira.pins["current"], targets)
        self._commit_jira_pins(list(self.jira.pins["pinned"]), current)
        if on and off:
            self.flash_msg = f"Marked {on} current, unmarked {off}"
        elif on:
            self.flash_msg = f"Marked {on} as current"
        else:
            self.flash_msg = f"Unmarked {off} current"

    def _action_jira_active(self):
        targets = self._jira_target_keys()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        active, on, off = self._toggle_urls(
            self.jira.pins.get("active") or [], targets
        )
        pinned = list(self.jira.pins["pinned"])
        current = list(self.jira.pins["current"])
        for key in targets:
            if key in active:
                if key not in pinned:
                    pinned.append(key)
                if key not in current:
                    current.append(key)
        self._commit_jira_pins(pinned, current, active)
        if on and off:
            self.flash_msg = f"Marked {on} active, unmarked {off}"
        elif on:
            self.flash_msg = f"Marked {on} as active"
        else:
            self.flash_msg = f"Unmarked {off} active"

    def _action_jira_pin(self):
        targets = self._jira_target_keys()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        pinned, on, off = self._toggle_urls(self.jira.pins["pinned"], targets)
        self._commit_jira_pins(pinned, list(self.jira.pins["current"]))
        if on and off:
            self.flash_msg = f"Pinned {on}, unpinned {off} ticket(s)"
        elif on:
            self.flash_msg = f"Pinned {on} ticket(s) — moved to top"
        else:
            self.flash_msg = f"Unpinned {off} ticket(s)"

    def _action_jira_tier(self, delta):
        targets = self._jira_target_keys()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        pinned, current, active = (
            list(self.jira.pins["pinned"]), list(self.jira.pins["current"]),
            list(self.jira.pins.get("active") or []),
        )
        changed = Counter()
        for key in targets:
            old = self._jira_pin_tier(key)
            new = max(0, min(3, old + delta))
            if new == old:
                continue
            if new >= 1 and key not in pinned:
                pinned.append(key)
            if new == 0 and key in pinned:
                pinned.remove(key)
            if new >= 2 and key not in current:
                current.append(key)
            if new < 2 and key in current:
                current.remove(key)
            if new == 3 and key not in active:
                active.append(key)
            if new < 3 and key in active:
                active.remove(key)
            changed[self.TIER_NAMES[new]] += 1
        if not changed:
            edge = 3 if delta > 0 else 0
            self.flash_msg = f"Already {self.TIER_NAMES[edge]}"
            return
        self._commit_jira_pins(pinned, current, active)
        verb = "Promoted" if delta > 0 else "Demoted"
        summary = ", ".join(f"{n} to {tier}" for tier, n in changed.items())
        self.flash_msg = f"{verb} {summary}"

    def _commit_jira_groups(self, new_groups):
        new_groups, _dropped = _jira.prune_empty_jira_groups(new_groups)
        if not _jira.save_jira_groups(self.jobs_dir, new_groups):
            self.flash_msg = "Could not write jira-groups.json"
            return False
        keep = self._jira_cursor_key()
        self.jira.groups = new_groups
        self.selected.clear()
        self._rebuild_rows()
        self._jira_select_key(keep)
        return True

    def _jira_new_group_from_prompt(self, keys, initial=""):
        name = self._input_prompt("New ticket group name", initial=initial)
        name = name.strip() if name else ""
        if not name:
            return
        if any(g["name"].lower() == name.lower() for g in self.jira.groups):
            self.flash_msg = f"A ticket group named {name!r} already exists"
            return
        moved = set(keys)
        new_groups = [
            {**g, "keys": [k for k in g["keys"] if k not in moved]}
            for g in self.jira.groups
        ]
        new_groups.append(_jira.new_jira_group(name, keys))
        if not self._commit_jira_groups(new_groups):
            return
        n = len(set(keys))
        tail = " — g sorts by group" if self.jira_sort != "group" else ""
        self.flash_msg = f"Created ticket group {name!r} ({n} ticket{'s' if n != 1 else ''}){tail}"

    def _action_jira_new_group(self):
        keys = self._jira_target_keys()
        if not keys:
            self.flash_msg = "Select a ticket first"
            return
        self._jira_new_group_from_prompt(keys)

    def _action_jira_add_to_group(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        keys = [c["key"] for c in targets]
        keyset = set(keys)
        source = [g for g in self.jira.groups if keyset & set(g["keys"])]
        candidates = [
            g for g in self.jira.groups
            if not (g["keys"] and set(g["keys"]) <= keyset)
        ]
        if not candidates and not source:
            self._jira_new_group_from_prompt(keys)
            return
        n = len(keys)
        plural = "s" if n != 1 else ""
        choice = self._pick_group(
            f"Add {n} ticket{plural} to group", candidates,
            allow_remove=bool(source),
            names=[f"{c['key']}  {c.get('summary', '')}" for c in targets],
            allow_new=True, members_key="keys", unit="ticket",
        )
        if choice is None:
            return
        if isinstance(choice, tuple) and choice[0] == "new":
            self._jira_new_group_from_prompt(keys, initial=choice[1])
            return
        new_groups = []
        for g in self.jira.groups:
            remaining = [k for k in g["keys"] if k not in keyset]
            if isinstance(choice, dict) and g["id"] == choice["id"]:
                remaining = remaining + keys
            new_groups.append({**g, "keys": remaining})
        if not self._commit_jira_groups(new_groups):
            return
        if isinstance(choice, dict):
            self.flash_msg = f"Added {n} ticket{plural} to {choice['name']!r}"
        else:
            self.flash_msg = f"Removed {n} ticket{plural} from {len(source)} group(s)"

    def _action_jira_rename_group(self):
        card = self._jira_cursor_card()
        group = next(
            (g for g in self.jira.groups if card and card["key"] in g["keys"]), None
        )
        if group is None:
            self.flash_msg = "Ticket is not in a group — G creates one"
            return
        old = group["name"]
        name = self._input_prompt("Rename ticket group", initial=old)
        name = name.strip() if name else ""
        if not name or name == old:
            return
        if any(g["id"] != group["id"] and g["name"].lower() == name.lower()
               for g in self.jira.groups):
            self.flash_msg = f"A ticket group named {name!r} already exists"
            return
        new_groups = [
            {**g, "name": name} if g["id"] == group["id"] else g for g in self.jira.groups
        ]
        if self._commit_jira_groups(new_groups):
            self.flash_msg = f"Renamed ticket group {old!r} → {name!r}"

    def _jira_fold(self, fold=None):
        row = self._jira_cursor_row()
        if row is None:
            return
        group = row.group
        want = (not group.folded) if fold is None else fold
        if want == group.folded:
            self._jira_select_group(group.id)
            return
        if want:
            self.jira.collapsed.add(group.pref_id)
        else:
            self.jira.collapsed.discard(group.pref_id)
        prefs = _load_dash_prefs()
        prefs["jira_collapsed_columns"] = sorted(self.jira.collapsed)
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self._jira_select_group(group.id)
        self.flash_msg = f"{'Folded' if want else 'Unfolded'} {group.title}"

    def _jira_set_sort(self, mode):
        keep = self._jira_cursor_key()
        self.jira_sort = mode
        prefs = _load_dash_prefs()
        prefs["jira_sort"] = mode
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self._jira_select_key(keep)
        self.flash_msg = f"Sort within group: {mode}"

    def _jira_cycle_sort(self):
        self._jira_set_sort(next_mode(
            self.jira_sort, _jira.JIRA_SORT_MODES, self.pinned_jira_sort_modes,
        ))

    def _action_jira_open_current(self):
        keys = list((self.jira.pins if self.jira else {}).get("current") or [])
        if not keys:
            self.flash_msg = "No current ticket - press c to mark one"
            return
        issues = self.jira.cache.get("issues") or {}
        base_url = _jira.jira_base_url(_env_value).rstrip("/")
        urls = [
            (issues.get(key) or {}).get("url") or "%s/browse/%s" % (base_url, key)
            for key in keys
        ]
        n = open_urls(urls)
        if len(keys) == 1:
            self.flash_msg = f"Opened {keys[0]} in browser"
        else:
            self.flash_msg = f"Opened {n} current ticket(s) in browser"

    def _jira_save_preset_pref(self):
        tokens = _jira.preset_tokens(self.search)
        prefs = _load_dash_prefs()
        prefs["jira_filters"] = tokens
        _save_dash_prefs(prefs)
        self.jira_preset = tokens

    def _jira_remember_preset(self):
        self._jira_save_preset_pref()
        self.selected.clear()
        self._rebuild_rows()
        self._jira_clamp()
        self.flash_msg = f"Filter: {self.search}" if self.search else "Presets cleared"

    def _jira_escape(self):
        if self.selected:
            self.selected.clear()
            return True
        if self.search:
            self.search = ""
            self._rebuild_rows()
            self.flash_msg = "Filter cleared"
            return True
        if self.jira_expanded:
            self.jira_expanded = set()
            return True
        return False

    def _action_jira_presets(self):
        if self.jira is None:
            return
        sections = _jira.preset_sections(
            self.jira.cache["issues"], self.jira.pins,
            self.jira.cache.get("ghosts"), self.jira.cache.get("identity"),
        )
        flat = [row for _title, rows in sections for row in rows]
        if not flat:
            return
        sel = 0
        click_mask = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED
        )
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def apply(token):
            self.search = _jira.set_token(self.search, token)
            self._jira_remember_preset()

        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Filter presets", curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            active = {t.lower() for t in _jira._raw_tokens(_jira.preset_tokens(self.search))}
            lines, idx = [], 0
            for title, rows in sections:
                lines.append(("hdr", title))
                for _ in rows:
                    lines.append(("row", idx))
                    idx += 1
            room = max(1, h - 5)
            sel_line = next(i for i, (k, v) in enumerate(lines) if k == "row" and v == sel)
            top = max(0, min(sel_line - room + 1, len(lines) - room)) \
                if sel_line >= room else 0
            row_of = {}
            y = 3
            for kind, value in lines[top:top + room]:
                if kind == "hdr":
                    put(y, 2, f"── {value} ──", dim)
                else:
                    token, label, count = flat[value]
                    row_of[y] = value
                    put(
                        y, 2, f" {label:<18}  {count:>4} ",
                        curses.A_REVERSE if value == sel else 0,
                    )
                    if token.lower() in active:
                        put(y, 2 + 26, " ◂ current", dim)
                y += 1
            put(
                h - 1, 0,
                " ↑/↓=move  Enter=apply  click=apply  c=clear presets  Esc/q=cancel", dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == curses.KEY_MOUSE:
                try:
                    _id, _mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    apply(flat[row_of[my]][0])
                    return
            elif (nav := menu_nav(ch, sel, len(flat), room, vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l")):
                apply(flat[sel][0])
                return
            elif ch == ord("c"):
                self.search = _jira.clear_presets(self.search)
                self._jira_remember_preset()
                return
            elif ch == ord("q"):
                return

    def _action_jira_open(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        n = open_urls([c["url"] for c in targets])
        self.flash_msg = f"Opened {n} ticket(s) in browser"

    def _jira_pr_labels(self, key):
        return [label for label, _ in (self.jira_card_links.get(key) or {}).get("prs", [])]

    def _action_jira_implement(self, devin=False):
        if devin:
            card = self._jira_cursor_card()
            targets = [card] if card else []
            if card:
                self._jira_multi_note(card["key"])
        else:
            targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        live = [c for c in targets if not c.get("ghost")]
        if not live:
            self.flash_msg = f"{targets[0]['key']} left your board"
            return
        skills = self._skills()
        if devin:
            if shutil.which(DEVIN_BIN) is None:
                self.flash_msg = "devin CLI not found"
                return
            card = live[0]
            prompt = _jira.implement_prompt(card, self._jira_pr_labels(card["key"]), skills)
            self._edit_and_launch(
                f"Implement {card['key']} — Devin prompt", initial=prompt, backend="devin"
            )
            return
        if len(live) == 1:
            card = live[0]
            key = card["key"]
            prompt = _jira.implement_prompt(card, self._jira_pr_labels(key), skills)
            self._edit_and_launch(
                f"Implement {key} — prompt", initial=prompt,
                name=_jira.implement_job_name(card), link_jira_key=key,
            )
            if self.flash_msg.startswith("Launched"):
                self.flash_msg = f"Launched implement job for {key}"
            return
        n = len(live)
        if not self._confirm(
            f"Launch an implement job for {n} ticket(s)?",
            [f"{c['key']}  {c.get('summary', '')[:50]}" for c in live],
        ):
            return
        for card in live:
            key = card["key"]
            prompt = _jira.implement_prompt(card, self._jira_pr_labels(key), skills)
            body = re.sub(r"^\[[^\]]+\]\s*", "", prompt, count=1)
            self._launch_job(key, _jira.implement_job_name(card), body,
                             link_jira_key=key, open_after=False)
            if self.flash_msg.startswith("Launch failed"):
                return
        self.selected.clear()
        self.flash_msg = f"Launched {n} implement job(s) — see Jobs tab (1)"

    def _apply_jira_link_toggles(self, pairs):
        """Toggle each (job_id, key) in the sidecar; returns (linked, unlinked)
        counts, or None when the sidecar could not be written."""
        jobs = {j["_id"]: j for j in self.jobs}
        kw = {"name_of": _helper.display_name, "branch_of": branch_of_cwd}

        def maps_to(job, key, meta):
            entry = _jira.jira_links_map([job], {job["_id"]: meta}, (), {}, **kw).get(key)
            return bool(entry and entry["jobs"])

        linked = unlinked = 0
        for jid, key in pairs:
            job = jobs.get(jid)
            if job is None:
                continue
            meta = self.sidecar.get(jid, {})
            bare = {**meta, "jiraLinks": [], "jiraUnlinks": []}
            new_meta = _helper.toggle_jira_link(meta, key, maps_to(job, key, bare))
            if new_meta:
                self.sidecar[jid] = new_meta
            else:
                self.sidecar.pop(jid, None)
            if maps_to(job, key, new_meta):
                linked += 1
            else:
                unlinked += 1
        try:
            self._save_sidecar()
        except OSError as exc:
            self.flash_msg = f"Could not write sidecar: {exc}"
            return None
        return linked, unlinked

    def _action_jira_link_job(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        keys = [c["key"] for c in targets]
        linked_ids = {
            jid for k in keys for jid, _ in self.jira_links.get(k, {}).get("jobs", [])
        }
        candidates = sort_jobs_running_first(self._enriched_jobs())
        title = (
            f"Link a job to {keys[0]}" if len(keys) == 1
            else f"Link a job to {len(keys)} tickets"
        )
        jid = self._pick_job(title, candidates, linked_ids)
        if jid is None:
            return
        job = next((j for j in self.jobs if j["_id"] == jid), None)
        counts = self._apply_jira_link_toggles([(jid, k) for k in keys])
        if counts is None:
            return
        self._recompute_pr_links()
        self._rebuild_rows()
        linked, unlinked = counts
        name = _helper.display_name(job, self.sidecar.get(jid, {}))[:30] if job else jid[:8]
        label = keys[0] if len(keys) == 1 else f"{len(keys)} tickets"
        parts = []
        if linked:
            parts.append(f"Linked {name} → {label}")
        if unlinked:
            parts.append(f"Unlinked {name} from {label}")
        self.flash_msg = "; ".join(parts) or "No change"

    def _action_jira_open_prs(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        keys = [c["key"] for c in targets]
        urls = list(dict.fromkeys(
            url for k in keys for url, _ in self.jira_links.get(k, {}).get("prs", [])
        ))
        if not urls:
            self.flash_msg = (
                f"No PRs linked to {keys[0]}" if len(keys) == 1
                else f"No PRs linked to {len(keys)} tickets"
            )
            return
        self.flash_msg = f"Opened {open_urls(urls)} PR(s) in browser"

    def _action_jira_fix_loop(self, devin=False):
        """
        U (Jira tab): launch /fix-pr-loop on the PR linked to the ticket under
        the cursor (a picker when several), linked to the PR and the ticket.
        Claude job when the skill is on Claude's path, else Devin; the
        menu's "as Devin" entry forces a Devin session.
        """
        card = self._jira_cursor_card()
        if card is None:
            self.flash_msg = "Select a ticket first"
            return
        key = card["key"]
        if card.get("ghost"):
            self.flash_msg = f"{key} left your board"
            return
        self._jira_multi_note(key)
        urls = list(dict.fromkeys(
            url for url, _ in self.jira_links.get(key, {}).get("prs", [])
        ))
        if not urls:
            self.flash_msg = f"No PRs linked to {key}"
            return
        prs = [p for p in map(self._pr_dict_for_url, urls) if p]
        if not prs:
            self.flash_msg = f"No PRs linked to {key}"
            return
        if len(prs) == 1:
            pr = prs[0]
        else:
            pr = self._fuzzy_pick(
                f"Fix-loop which PR for {key}?", prs, label=self._pr_label,
                haystack=lambda p: f"{p['repo_short']}#{p['number']} {p['title']}",
            )
            if pr is None:
                return
        backend = "devin" if devin else loop_fix_backend(self._skills())
        if backend == "devin" and shutil.which(DEVIN_BIN) is None:
            self.flash_msg = "devin CLI not found — /fix-pr-loop runs as a Devin session"
            return
        cat = fix_job_category(_helper.load_categories())
        self._fix_loop_launch_one(pr, backend, cat, link_jira_key=key)

    def _action_jira_jump_jobs(self):
        card = self._jira_cursor_card()
        if card is None:
            self.flash_msg = "Select a ticket first"
            return
        key = card["key"]
        self._jira_multi_note(key)
        self._switch_tab(TAB_JOBS)
        self.search = f"jira:{key}"
        self._rebuild_rows()
        self.flash_msg = f"Jobs tab filtered to jira:{key}"

    def _action_jira_copy(self, field, label):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        if _copy_to_clipboard("\n".join(c[field] for c in targets)):
            self.flash_msg = f"Copied {len(targets)} {label}(s)"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _jira_write_ready(self, card):
        if card is None:
            return "Select a ticket first"
        if self.jira is None or self.jira.client is None:
            return "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
        if (self.jira.cache.get("error") or {}).get("kind") == "auth":
            return self.jira_error or "jira: check JIRA_API_TOKEN  (r=retry)"
        if card.get("ghost"):
            return "Ghost tickets are read-only (o/y/Y only)"
        return None

    def _jira_multi_note(self, key):
        if self.selected:
            self.flash_msg = (
                f"Acting on {key} (cursor); {len(self.selected)} selected ignored"
            )

    def _jira_card_for(self, key):
        for col in self._jira_visible_columns():
            for card in col["cards"]:
                if card["key"] == key:
                    return card
        return None

    def _action_jira_expand(self):
        key = self._jira_cursor_key()
        if key is None:
            self.flash_msg = "Select a ticket first"
            return
        self.jira_expanded.symmetric_difference_update({key})
        self._jira_multi_note(key)

    def _action_jira_expand_all(self):
        keys = {
            card["key"] for col in self._jira_visible_columns()
            for card in col["cards"]
        }
        if keys & set(self.jira_expanded):
            self.jira_expanded.clear()
        else:
            self.jira_expanded.update(keys)

    def _jira_merge_issue(self, key, extra_fields=()):
        jira = self.jira
        field_ids = jira.columns.get("field_ids")
        fields = _jira.jira_fields(field_ids)
        if extra_fields:
            fields += "," + ",".join(extra_fields)
        try:
            status, data = jira.client.issue(key, fields)
        except _jira.JiraError:
            return None
        if status != 200 or not isinstance(data, dict):
            return None
        issue = _jira.normalize_issue(data, field_ids, jira.client.base_url)
        old = jira.cache["issues"].get(key) or {}
        issue["custom"] = {**(old.get("custom") or {}), **issue["custom"]}
        jira.cache["issues"][key] = issue
        _jira.prune_hidden(jira.cache)
        _jira.save_jira_cache(jira.cache)
        return issue

    def _jira_reselect(self, key):
        self._rebuild_rows()
        self._jira_select_key(key)

    def _action_jira_edit_description(self):
        card = self._jira_cursor_card()
        err = self._jira_write_ready(card)
        if err:
            self.flash_msg = err
            return
        key = card["key"]
        client = self.jira.client
        self._jira_multi_note(key)
        updated = _jira.parse_jira_time(card.get("updated"))
        if updated is None or time.time() - updated > _jira.JIRA_DESC_CONFLICT_SECS:
            fresh = self._jira_merge_issue(key)
            if fresh and fresh["description"] != card["description"]:
                self.flash_msg = "Description changed on Jira - reloaded"
                self._jira_reselect(key)
            text0 = (fresh or card)["description"]
        else:
            text0 = card["description"]
        prefs = _load_dash_prefs()
        if (
            prefs.get("jira_warn_rich_desc", True)
            and _jira.has_rich_blocks(text0)
            and key not in self._jira_rich_warned
        ):
            self._jira_rich_warned.add(key)
            if not self._confirm(
                f"{key} has media / rich blocks",
                ["Editing here may flatten them.", "Continue?"],
            ):
                return
        initial = text0
        while True:
            text = self._edit_text(
                f"Edit description — {key}", multiline=True, initial=initial,
                confirm_cancel=True, allow_images=False, complete_slash=False,
                hint=JIRA_DESC_EDITOR_HINT,
                cancel_title="Discard the description edit?",
            )
            if text is None:
                return
            if text == text0.strip():
                self.flash_msg = "No changes"
                return
            try:
                status, data = client.set_description(key, text)
            except _jira.JiraError as exc:
                status, data = 0, {"errorMessages": [exc.msg]}
            if status in (200, 204):
                issue = self.jira.cache["issues"][key]
                issue["description"] = text
                issue["updated"] = _jira.iso_utc(time.time())
                _jira.save_jira_cache(self.jira.cache)
                self._jira_reselect(key)
                self.flash_msg = f"Saved description for {key}"
                if self._jira_merge_issue(key):
                    self._jira_reselect(key)
                return
            self.flash_msg = "jira: " + _jira.write_error_message(status, data)
            initial = text

    def _jira_write_targets(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return None
        for card in targets:
            err = self._jira_write_ready(card)
            if err:
                self.flash_msg = err
                return None
        return targets

    def _action_jira_status(self):
        targets = self._jira_write_targets()
        if targets is None:
            return
        keys = [c["key"] for c in targets]
        client = self.jira.client
        per_key = {}
        for key in keys:
            try:
                status, raw = client.transitions(key)
            except _jira.JiraError as exc:
                self.flash_msg = "jira: " + exc.msg
                return
            if raw is None:
                self.flash_msg = "jira: " + _jira.write_error_message(status, None)
                return
            per_key[key] = _jira.dedupe_transitions(raw, self.jira.columns)
        dests = _jira.common_destinations(per_key)
        if not dests:
            self.flash_msg = (
                f"No transitions available for {keys[0]}" if len(keys) == 1
                else f"No common transition for {len(keys)} tickets"
            )
            return
        dest = self._jira_status_menu(keys, per_key, dests)
        if dest is None:
            return
        if len(keys) > 1 and not self._confirm(f"Move {len(keys)} tickets → {dest}?", keys):
            return
        cursor_key = self._jira_cursor_key()
        moved, failed = 0, []
        self._jira_sprint_notes = []
        for key in keys:
            entry = next(e for e in per_key[key] if e["to"] == dest)
            err = self._jira_apply_transition(key, entry, cursor_key)
            if err is None:
                moved += 1
            else:
                failed.append((key, err))
        notes = f" · {'; '.join(self._jira_sprint_notes)}" if self._jira_sprint_notes else ""
        if len(keys) == 1:
            self.flash_msg = (f"{keys[0]} → {dest}" if not failed else failed[0][1]) + notes
            return
        summary = f"Moved {moved} → {dest}"
        if failed:
            summary += "; failed " + ", ".join(f"{k} ({m})" for k, m in failed)
        self.flash_msg = summary + notes

    def _jira_apply_transition(self, key, entry, focus):
        """Optimistic move + POST; returns None on success, else the error text."""
        cache = self.jira.cache
        issue = cache["issues"][key]
        before = copy.deepcopy(issue)
        issue["status"] = entry["to"]
        if entry["category"]:
            issue["status_category"] = entry["category"]
        issue["updated"] = _jira.iso_utc(time.time())
        self._jira_reselect(focus)
        try:
            status, data = self.jira.client.transition(key, entry["id"])
        except _jira.JiraError as exc:
            status, data = 0, {"errorMessages": [exc.msg]}
        if status in (200, 204):
            _jira.save_jira_cache(cache)
            note = self._jira_sprint_join_after(key, entry["to"])
            if note and self._jira_sprint_notes is not None:
                self._jira_sprint_notes.append(note)
            self._jira_merge_issue(key)
            self._jira_reselect(focus)
            return None
        cache["issues"][key] = before
        _jira.save_jira_cache(cache)
        self._jira_reselect(focus)
        return (
            _jira.needs_fields_message(data)
            or "jira: " + _jira.write_error_message(status, data)
        )

    def _jira_sprint_join_after(self, key, status):
        """Add the ticket to its project's active sprint; returns a flash note or ''."""
        jira = self.jira
        if not self.jira_sprint_join or _jira.column_id_for_status(
            status, jira.columns
        ) not in ("progress", "review"):
            return ""
        if self._jira_sprint_join_session is None:
            ok = self._confirm(
                f"Add {key} to the active sprint? (common convention for In Progress / In Review)",
                ['Yes for this session; S → Jira → "Add to active sprint" changes the default'],
            )
            self._jira_sprint_join_session = bool(ok)
            if not ok:
                return "sprint join off for this session"
        if self._jira_sprint_join_session is False:
            return ""
        cache = jira.cache
        issue = cache["issues"][key]
        project = issue.get("project")
        if _jira.issue_active_sprint(issue):
            return ""
        now = time.time()
        sprint = _jira.sibling_active_sprint(cache["issues"], project, exclude_key=key)
        if sprint is None:
            found, sprint = _jira.cached_sprint(cache, project, now)
            if not found:
                try:
                    _status, sprint = jira.client.active_sprint(project)
                except _jira.JiraError as exc:
                    return f"sprint: {exc.msg}"
                _jira.remember_sprint(cache, project, sprint, now)
                _jira.save_jira_cache(cache)
        if sprint is None:
            return f"sprint: no active sprint for {project}"
        try:
            status, data = jira.client.add_to_sprint(sprint["id"], [key])
        except _jira.JiraError as exc:
            return f"sprint: {exc.msg}"
        if status in (200, 204):
            return f"added to {sprint['name']}"
        return "sprint: " + _jira.write_error_message(status, data)

    def _jira_status_menu(self, keys, per_key, dests):
        first = {e["to"]: e for e in per_key[keys[0]]}
        if len(keys) == 1:
            current = (self.jira.cache["issues"].get(keys[0]) or {}).get("status", "")
            dests = [d for d in dests if d != current] or dests
            title = f" Move {keys[0]} ({current}) →"
        else:
            title = f" Move {len(keys)} tickets →"
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, title, curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            row_of = {}
            for i, dest in enumerate(dests):
                y = 3 + i
                row_of[y] = i
                text = f" {i + 1 if i < 9 else ' '}  → {dest}"
                put(y, 2, text, curses.A_REVERSE if i == sel else 0)
                via = first[dest]["via"]
                if via:
                    put(
                        y, 2 + display_width(text), f' (via "{via}")', dim
                    )
            put(
                h - 1, 0,
                " ↑/↓=move  Enter=apply  1-9=pick  click=apply  Esc=cancel", dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return None
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    continue
                ch = decoded
            if ch == curses.KEY_MOUSE:
                try:
                    _id, _mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    return dests[row_of[my]]
            elif (nav := menu_nav(ch, sel, len(dests), max(1, h - 4), vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                return dests[sel]
            elif ord("1") <= ch <= ord("9") and ch - ord("1") < len(dests):
                sel = ch - ord("1")
            elif ch == ord("q"):
                return None

    @staticmethod
    def _jira_assignee_id(issue):
        return (issue.get("assignee") or {}).get("accountId") or None

    def _action_jira_assign(self, to_me=False):
        targets = self._jira_write_targets()
        if targets is None:
            return
        cache = self.jira.cache
        me = cache.get("identity") or {}
        me_id = me.get("accountId") or ""
        keys = [c["key"] for c in targets]
        if to_me:
            keys = [k for k in keys if self._jira_assignee_id(cache["issues"][k]) != me_id]
            if not keys:
                self.flash_msg = (
                    f"{targets[0]['key']} is already yours" if len(targets) == 1
                    else f"All {len(targets)} already yours"
                )
                return
            if len(keys) > 1 and not self._confirm(
                f"Assign {len(keys)} tickets to me?", keys
            ):
                return
            user = {"accountId": me_id, "displayName": me.get("displayName", ""),
                    "kind": "me"}
        else:
            user = self._jira_pick_assignee(keys)
            if user is None:
                return
            if len(keys) > 1 and not self._confirm(
                f"Assign {len(keys)} tickets → {user['displayName']}?", keys
            ):
                return
        cursor_key = self._jira_cursor_key()
        done, failed = 0, []
        for key in keys:
            err = self._jira_apply_assign(key, user, cursor_key)
            if err is None:
                done += 1
            else:
                failed.append((key, err))
        name = user["displayName"]
        if len(keys) == 1:
            if failed:
                self.flash_msg = failed[0][1]
            else:
                shown = "me" if user.get("kind") == "me" else name
                self.flash_msg = f"{keys[0]} → {shown}"
            return
        summary = f"Assigned {done} → {name}"
        if failed:
            summary += "; failed " + ", ".join(f"{k} ({m})" for k, m in failed)
        self.flash_msg = summary

    def _jira_pick_assignee(self, keys):
        cache = self.jira.cache
        client = self.jira.client
        me = cache.get("identity") or {}
        me_id = me.get("accountId") or ""
        items = [
            {"accountId": me_id, "displayName": me.get("displayName", ""),
             "emailAddress": me.get("emailAddress", ""), "kind": "me"},
            {"accountId": None, "displayName": "Unassigned", "kind": "unassigned"},
        ]
        recent = [
            u for u in cache.get("assignees_recent") or []
            if u.get("accountId") and u.get("accountId") != me_id
        ]
        items += [dict(u, kind="recent") for u in recent[:10]]
        current = [self._jira_assignee_id(cache["issues"][k]) for k in keys]

        def label(u):
            mark = "✓ " if all(c == u.get("accountId") for c in current) else "  "
            if u.get("kind") == "me":
                name = f"● Me ({u['displayName']})"
            elif u.get("kind") == "unassigned":
                name = "○ Unassigned"
            else:
                name = u.get("displayName", "")
            segments = [(mark, 0), (name, 0)]
            if u.get("emailAddress"):
                segments.append(("  " + u["emailAddress"], curses.A_DIM))
            return segments

        def fetch(query):
            try:
                status, users = client.assignable_users(keys[0], query)
            except _jira.JiraError:
                return []
            return users or []

        title = f"Assign {keys[0]}" if len(keys) == 1 else f"Assign {len(keys)} tickets"
        return self._fuzzy_pick(
            title, items, label,
            lambda u: f"{u.get('displayName', '')} {u.get('emailAddress', '')}",
            fetch=fetch, ident=lambda u: u.get("accountId"),
            footer=" Type to search Jira users  ↑/↓=move  Enter=assign  Esc=cancel",
        )

    def _jira_apply_assign(self, key, user, focus):
        """Optimistic assign + PUT; returns None on success, else the error text."""
        jira = self.jira
        cache = jira.cache
        me_id = (cache.get("identity") or {}).get("accountId") or ""
        issue = cache["issues"][key]
        ghosts = cache.setdefault("ghosts", {})
        before = copy.deepcopy(issue)
        ghost_before = copy.deepcopy(ghosts.get(key))
        was_session = key in self.jira_ghosts_session
        new_id = user.get("accountId") or None
        name = user.get("displayName", "")
        issue["assignee"] = (
            {"accountId": new_id, "displayName": name} if new_id else None
        )
        issue["updated"] = _jira.iso_utc(time.time())
        keep = set(jira.pins["watched"]) | self._jira_protected_keys()
        if new_id == (me_id or None):
            ghosts.pop(key, None)
            self.jira_ghosts_session = set(self.jira_ghosts_session) - {key}
        elif key not in keep:
            ghosts[key] = {
                "reason": "reassigned", "to": (name if new_id else "") or "unassigned",
                "at": _jira.iso_utc(time.time()),
            }
            self.jira_ghosts_session = set(self.jira_ghosts_session) | {key}
        self._jira_reselect(focus)
        try:
            status, data = jira.client.assign(key, new_id)
        except _jira.JiraError as exc:
            status, data = 0, {"errorMessages": [exc.msg]}
        if status in (200, 204):
            if new_id and new_id != me_id:
                _jira.push_recent_assignee(cache, user)
            _jira.save_jira_cache(cache)
            self._jira_merge_issue(key)
            self._jira_reselect(focus)
            return None
        cache["issues"][key] = before
        if ghost_before is None:
            ghosts.pop(key, None)
        else:
            ghosts[key] = ghost_before
        sessions = set(self.jira_ghosts_session)
        sessions.add(key) if was_session else sessions.discard(key)
        self.jira_ghosts_session = sessions
        _jira.save_jira_cache(cache)
        self._jira_reselect(focus)
        return "jira: " + _jira.write_error_message(status, data)

    def _action_jira_watch(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        jira = self.jira
        cache = jira.cache
        pins = dict(jira.pins)
        watched = list(pins["watched"])
        identity = cache.get("identity") or {}
        keep = self._jira_protected_keys()
        ghosts = cache.setdefault("ghosts", {})
        keep_key = self._jira_cursor_key()
        now = time.time()
        on = off = 0
        for card in targets:
            key = card["key"]
            if key in watched:
                watched.remove(key)
                issue = cache["issues"].get(key) or {}
                if (identity.get("accountId") and not _jira._is_mine(issue, identity)
                        and key not in keep):
                    ghosts[key] = {
                        "reason": "unwatched",
                        "to": (issue.get("assignee") or {}).get("displayName") or "unassigned",
                        "at": _jira.iso_utc(now),
                    }
                    self.jira_ghosts_session = set(self.jira_ghosts_session) | {key}
                off += 1
            else:
                watched.append(key)
                ghosts.pop(key, None)
                self.jira_ghosts_session = set(self.jira_ghosts_session) - {key}
                on += 1
        pins["watched"] = watched
        jira.pins = pins
        _jira.save_jira_pins(self.jobs_dir, pins)
        _jira.save_jira_cache(cache)
        self.selected.clear()
        self._rebuild_rows()
        self._jira_select_key(keep_key)
        if jira.client:
            self._start_jira_sync("incremental", force=True)
        if len(targets) == 1:
            self.flash_msg = f"{'Watching' if on else 'Unwatched'} {targets[0]['key']}"
        else:
            parts = ([f"Watching {on}"] if on else []) + ([f"unwatched {off}"] if off else [])
            self.flash_msg = ", ".join(parts) + " ticket(s)"
            if not on:
                self.flash_msg = self.flash_msg.capitalize()

    def _action_jira_watch_key(self):
        jira = self.jira
        if jira is None or jira.client is None:
            self.flash_msg = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
            return
        text = self._input_prompt("Watch a ticket (key or Jira URL)")
        if text is None:
            return
        key = _jira.extract_jira_key(text)
        if key is None:
            self.flash_msg = f"Not a Jira key: {text[:40]}"
            return
        if key in jira.pins["watched"]:
            self.flash_msg = f"Already watching {key}"
            return
        field_ids = jira.columns.get("field_ids")
        try:
            status, data = jira.client.issue(key, _jira.jira_fields(field_ids))
        except _jira.JiraError as exc:
            self.flash_msg = "jira: " + exc.msg
            return
        if status == 404:
            self.flash_msg = f"{key} not found on Jira"
            return
        if status != 200 or not isinstance(data, dict):
            self.flash_msg = "jira: " + _jira.write_error_message(status, data)
            return
        cache = jira.cache
        issue = _jira.normalize_issue(data, field_ids, jira.client.base_url)
        old = cache["issues"].get(key) or {}
        issue["custom"] = {**(old.get("custom") or {}), **issue["custom"]}
        cache["issues"][key] = issue
        cache.setdefault("ghosts", {}).pop(key, None)
        self.jira_ghosts_session = set(self.jira_ghosts_session) - {key}
        pins = dict(jira.pins)
        pins["watched"] = list(pins["watched"]) + [key]
        jira.pins = pins
        _jira.save_jira_pins(self.jobs_dir, pins)
        _jira.save_jira_cache(cache)
        self._rebuild_rows()
        self._jira_select_key(key)
        self._start_jira_sync("incremental", force=True)
        self.flash_msg = f"Watching {key}"

    def _action_jira_hide(self):
        targets = self._jira_targets()
        if not targets:
            self.flash_msg = "Select a ticket first"
            return
        cache = self.jira.cache
        hidden = []
        for card in targets:
            if not (card.get("ghost") or card["col"] == "done"):
                continue
            key = card["key"]
            cache.setdefault("hidden", {})[key] = cache["issues"][key].get("updated")
            cache.get("ghosts", {}).pop(key, None)
            self.jira_ghosts_session = set(self.jira_ghosts_session) - {key}
            hidden.append(key)
        if not hidden:
            self.flash_msg = "H hides ghosts and Done tickets only"
            return
        _jira.save_jira_cache(cache)
        self.selected.difference_update(hidden)
        self._rebuild_rows()
        self._jira_clamp()
        self.flash_msg = (
            f"Hidden {hidden[0]} until it changes" if len(hidden) == 1
            else f"Hidden {len(hidden)} tickets until they change"
        )

    def _action_jira_comments(self):
        card = self._jira_cursor_card()
        if card is None:
            self.flash_msg = "Select a ticket first"
            return
        if self.jira is None or self.jira.client is None:
            self.flash_msg = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
            return
        self._jira_multi_note(card["key"])
        self._jira_comments(card["key"])

    def _jira_comments_load(self, key, force=False):
        comments = self.jira.cache.setdefault("comments", {})
        entry = comments.get(key)
        stale = entry["items"] if isinstance(entry, dict) else []
        if not force and _jira.comments_fresh(entry, time.time()):
            return entry["items"]
        try:
            status, items = self.jira.client.comments(key)
        except _jira.JiraError as exc:
            self.flash_msg = "jira: " + exc.msg
            return stale
        if status != 200 or items is None:
            self.flash_msg = "jira: " + _jira.write_error_message(status, None)
            return stale
        comments[key] = {"fetched_at": _jira.iso_utc(time.time()), "items": items}
        _jira.save_jira_cache(self.jira.cache)
        return items

    def _jira_comment_lines(self, items, w):
        if not items:
            return [([("(no comments)", "muted")], 0)]
        now = time.time()
        lines = []
        for item in items:
            author = (item.get("author") or {}).get("displayName") or "unknown"
            age = _jira.age_text(item.get("created"), now)
            lines.append(([(f"{author} · {age}", "emphasis")], 0))
            for rendered in _jira.render_wiki_lines(item.get("body"), w - 2):
                lines.append(([("  ", "")] + rendered, 0))
            lines.append(([("", "")], 0))
        return lines

    def _draw_jira_comments(self, key, count, summary, lines, scroll, h, w):
        self.scr.erase()
        title = f" {key} — comments ({count})"
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        self._safe_addstr(
            0, len(title), _jira.fit(f"  {summary}", max(0, w - len(title) - 1)).rstrip(),
            curses.A_DIM,
        )
        self._safe_addstr(1, 0, "─" * (w - 1), curses.A_DIM)
        for i in range(max(1, h - 3)):
            if scroll + i >= len(lines):
                break
            segments, attr = lines[scroll + i]
            self._jira_draw_segments(2 + i, 0, segments, attr, w - 1)
        self._safe_addstr(
            h - 1, 0,
            " ←/q=back  j/k=scroll  PgUp/PgDn  g/G=top/end  a=add comment  "
            "r=refresh  o=browser",
            curses.color_pair(C_DIM) | curses.A_DIM,
        )
        self.scr.refresh()

    def _jira_add_comment(self, key):
        """Returns the posted comment, or None when the user discards it."""
        initial = ""
        while True:
            text = self._edit_text(
                f"Add comment — {key}", multiline=True, required=True,
                confirm_cancel=True, allow_images=False, complete_slash=False,
                hint=JIRA_COMMENT_EDITOR_HINT, cancel_title="Discard this comment?",
                initial=initial,
            )
            if text is None:
                return None
            try:
                status, result = self.jira.client.add_comment(key, text)
            except _jira.JiraError as exc:
                status, result = 0, {"errorMessages": [exc.msg]}
            if status in (200, 201) and isinstance(result, dict):
                return result
            self.flash_msg = "jira: " + _jira.write_error_message(status, result)
            initial = text

    def _jira_comments(self, key):
        card = self._jira_card_for(key) or {}
        items = self._jira_comments_load(key)
        lines, wrapped_w = [], -1
        scroll, follow_end = 0, True
        while True:
            h, w = self.scr.getmaxyx()
            if w != wrapped_w:
                lines = self._jira_comment_lines(items, w)
                wrapped_w = w
            avail = max(1, h - 3)
            max_scroll = max(0, len(lines) - avail)
            if follow_end:
                scroll = max_scroll
            scroll = min(max(0, scroll), max_scroll)
            self._draw_jira_comments(
                key, len(items), card.get("summary", ""), lines, scroll, h, w
            )
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == -1:
                    continue
            if ch in (curses.KEY_LEFT, ord("h"), ord("q"), 27):
                return
            elif ch in (curses.KEY_DOWN, ord("j")):
                scroll += 1
                follow_end = scroll >= max_scroll
            elif ch in (curses.KEY_UP, ord("k")):
                scroll -= 1
                follow_end = False
            elif ch == curses.KEY_SF:
                scroll += JUMP_ROWS
                follow_end = scroll >= max_scroll
            elif ch == curses.KEY_SR:
                scroll -= JUMP_ROWS
                follow_end = False
            elif ch == curses.KEY_NPAGE:
                scroll += avail
                follow_end = scroll >= max_scroll
            elif ch == curses.KEY_PPAGE:
                scroll -= avail
                follow_end = False
            elif ch in (curses.KEY_HOME, ord("g")):
                scroll, follow_end = 0, False
            elif ch in (curses.KEY_END, ord("G")):
                follow_end = True
            elif ch == ord("r"):
                items = self._jira_comments_load(key, force=True)
                wrapped_w = -1
            elif ch == ord("o"):
                if card.get("url"):
                    open_urls([card["url"]])
            elif ch == ord("a"):
                err = self._jira_write_ready(card or None)
                if err:
                    self.flash_msg = err
                    continue
                posted = self._jira_add_comment(key)
                if posted is not None:
                    comments = self.jira.cache.setdefault("comments", {})
                    entry = comments.setdefault(
                        key, {"fetched_at": _jira.iso_utc(time.time()), "items": []}
                    )
                    entry["items"].append(posted)
                    items = entry["items"]
                    _jira.save_jira_cache(self.jira.cache)
                    self.flash_msg = f"Comment added to {key}"
                    follow_end = True
                wrapped_w = -1

    def _action_jira_modal(self):
        card = self._jira_cursor_card()
        if card is None and (self.jira is None or self.jira.client is None):
            self._settings_jira_credentials()
            return
        if card is None:
            self.flash_msg = "Select a ticket first"
            return
        self._jira_multi_note(card["key"])
        self._jira_modal(card["key"])

    def _jira_editmeta(self, issue, force=False):
        jira = self.jira
        if jira is None or jira.client is None:
            return None
        store = jira.cache.setdefault("editmeta", {})
        mk = _jira.editmeta_key(issue)
        entry = store.get(mk)
        stale = entry["fields"] if isinstance(entry, dict) else None
        if not force and _jira.editmeta_fresh(entry, time.time()):
            return stale
        try:
            status, data = jira.client.editmeta(issue["key"])
        except _jira.JiraError as exc:
            self.flash_msg = "jira: " + exc.msg
            return stale
        if status == 200 and data is not None:
            store[mk] = {"fetched_at": _jira.iso_utc(time.time()), "fields": data}
            _jira.save_jira_cache(jira.cache)
            return data
        self.flash_msg = "jira: " + _jira.write_error_message(status, data)
        return stale

    @staticmethod
    def _jira_stage(pending, desc, value, originals):
        if value == originals.get(desc["id"]):
            pending.pop(desc["id"], None)
        else:
            pending[desc["id"]] = value

    def _jira_modal_reload(self, st, refetch_meta=False):
        issue = self.jira.cache["issues"].get(st.key)
        if issue is None:
            self.flash_msg = f"{st.key} is no longer on the board"
            return False
        if refetch_meta:
            meta = self._jira_editmeta(issue, force=True)
            st.descs = _jira.editable_fields(meta, self.jira.columns.get("field_ids"))
            st.extras = _jira.extra_fields_for(st.descs)
        st.issue = issue
        st.originals = {d["id"]: _jira.current_value(issue, d) for d in st.descs}
        return True

    def _jira_modal_open(self, key):
        issue = self.jira.cache["issues"].get(key)
        if issue is None:
            self.flash_msg = f"{key} is no longer on the board"
            return None
        field_ids = self.jira.columns.get("field_ids")
        meta = self._jira_editmeta(issue)
        descs = _jira.editable_fields(meta, field_ids)
        extras = _jira.extra_fields_for(descs)
        fresh = None
        if self.jira.client is not None:
            fresh = self._jira_merge_issue(key, extras)
        st = SimpleNamespace(
            key=key, issue=fresh or issue, descs=descs, extras=extras, originals={},
            pending={}, cursor=0, sub={}, scroll=0, expanded=False,
        )
        if fresh:
            self._jira_reselect(key)
        self._jira_modal_reload(st)
        return st

    def _jira_modal_effective(self, st, desc):
        fid = desc["id"]
        return st.pending[fid] if fid in st.pending else st.originals.get(fid)

    def _jira_modal_sub(self, st, idx):
        desc = st.descs[idx]
        if desc["id"] in st.sub:
            return st.sub[desc["id"]]
        if desc["widget"] == "radio":
            value = self._jira_modal_effective(st, desc)
            ids = [o["id"] for o in desc["options"]]
            return ids.index(value) if value in ids else 0
        return 0

    def _jira_modal_rows(self, key, issue, descs, pending, sub, cursor, expanded, w):
        dim, bold = "muted", "emphasis"
        rows = []
        originals = {d["id"]: _jira.current_value(issue, d) for d in descs}
        room = max(10, w - 15)

        def add(segments, field=None, hits=()):
            rows.append({"segments": segments, "field": field, "hits": list(hits)})

        def emit(idx, desc):
            fid = desc["id"]
            value = pending[fid] if fid in pending else originals[fid]
            widget = desc["widget"]
            if widget == "readonly" and not desc["fixed"] and not value:
                return
            is_cur = cursor == idx
            mark = "*" if fid in pending else " "
            head = [(mark, bold), (_jira.fit(desc["name"], 12), bold if is_cur else ""),
                    (" ", "")]
            whole = (0, w, "field", idx)
            if widget in ("radio", "checkboxes"):
                chosen = value if isinstance(value, list) else [value]
                active = sub.get(fid)
                if active is None and widget == "radio":
                    ids = [o["id"] for o in desc["options"]]
                    active = ids.index(value) if value in ids else 0
                active = active or 0
                line, hits, x = head, [], 14
                for oi, opt in enumerate(desc["options"]):
                    on = opt["id"] in chosen
                    glyph = ("[x] " if on else "[ ] ") if widget == "checkboxes" else (
                        "(•) " if on else "( ) ")
                    token = glyph + opt["value"]
                    tw = _jira.text_width(token)
                    if x > 14 and x + tw > w - 1:
                        add(line, idx, hits + [whole])
                        line, hits, x = [(" " * 14, "")], [], 14
                    style = "underline" if is_cur and oi == active else ""
                    line.append((token, style))
                    hits.append((x, x + tw, "box", (idx, oi)))
                    line.append(("  ", ""))
                    x += tw + 2
                add(line, idx, hits + [whole])
                return
            if widget == "picker":
                shown = _jira.display_value(desc, value)
                tail = [(shown, "")] if shown else [("(none)", dim)]
                add(head + tail + [("  ▸ Enter: choose", dim)], idx, [whole])
                return
            if widget == "readonly":
                text = _jira.display_value(desc, value)
                add(head + [(_jira.fit(text, room).rstrip(), ""),
                            ("  " + desc["readonly_reason"], dim)], idx, [whole])
                return
            text = _jira.display_value(desc, value)
            if widget == "description":
                text = text.split("\n", 1)[0]
            add(head + [(_jira.fit(text, room).rstrip(), "")], idx, [whole])

        for idx, desc in enumerate(descs):
            if desc["fixed"] and desc["id"] != "description":
                emit(idx, desc)
        links = self.jira_card_links.get(key)
        if links and (links.get("prs") or links.get("jobs")):
            segs = [(" ", bold), (_jira.fit("Links", 12), bold if cursor == "links" else ""),
                    (" ", "")]
            hits, x = [], 14
            for label, url in links.get("prs") or []:
                tw = _jira.text_width(label)
                if x > 14:
                    segs.append(("  ", ""))
                    x += 2
                segs.append((label, ""))
                hits.append((x, x + tw, "pr", url))
                x += tw
            if links.get("jobs"):
                text = f"jobs: {links['jobs']}"
                if links.get("working"):
                    text += f" · {links['working']} working"
                if links.get("blocked"):
                    text += f" · {links['blocked']} blocked"
                segs.append(("  " if x > 14 else "", ""))
                segs.append((text, ""))
            segs.append(("  ▸ Enter/P=open PRs · L=link job · J=jobs tab", dim))
            add(segs, "links", hits + [(0, w, "field", "links")])
        add([("─" * max(1, w - 1), dim)])
        add([("Description  (D=edit · e=expand/collapse)", bold)])
        lines = [
            [("  ", "")] + [(t, s or dim) for t, s in line]
            for line in _jira.render_wiki_lines(issue.get("description"), w - 4)
        ]
        if not expanded and len(lines) > _jira.JIRA_MODAL_DESC_LINES:
            lines = lines[:_jira.JIRA_MODAL_DESC_LINES] + [[("  … (e to expand)", dim)]]
        for line in lines:
            add(line)
        add([("─" * max(1, w - 1), dim)])
        entry = (self.jira.cache.get("comments") or {}).get(key)
        if isinstance(entry, dict):
            items = entry.get("items") or []
            add([(f"Comments ({len(items)})  (v=all)", bold)])
            if not items:
                add([("  (no comments)", dim)])
            now = time.time()
            for item in items[-3:]:
                author = (item.get("author") or {}).get("displayName") or "unknown"
                add([("  " + f"{author} · {_jira.age_text(item.get('created'), now)}", bold)])
                for line in _jira.render_wiki_lines(item.get("body"), w - 4)[:2]:
                    add([("    ", "")] + line)
        else:
            add([("Comments  (v=all)", bold)])
            add([("  (v to load)", dim)])
        add([("─" * max(1, w - 1), dim)])
        for idx, desc in enumerate(descs):
            if not desc["fixed"]:
                emit(idx, desc)
        add([(" " * 14, ""), ("[ Save ]", bold if pending else dim)], "save",
            [(14, 22, "save", None), (0, w, "field", "save")])
        return rows

    def _jira_modal_header(self, st, w):
        issue = st.issue
        sprint = (issue.get("sprint") or {}).get("name", "")
        now = time.time()
        updated = _jira.rel_text("updated", issue.get("updated"), now)
        filed = _jira.rel_text("filed", issue.get("created"), now)
        reporter = (issue.get("reporter") or {}).get("displayName")
        if filed and reporter:
            filed += f" by {reporter}"
        pr_labels = self._jira_pr_labels(st.key)
        parts = [issue.get("type"), issue.get("priority"), issue.get("status"), sprint, updated, filed,
                 pr_labels[0] if pr_labels else ""]
        title = f" {st.key}  " + " · ".join(p for p in parts if p)
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        right = w - 1
        browser = "[o=browser]"
        right -= len(browser)
        if right > len(title):
            self._safe_addstr(0, right, browser, curses.A_DIM)
        if st.pending:
            unsaved = f"{len(st.pending)} unsaved  "
            right -= len(unsaved)
            if right > len(title):
                self._safe_addstr(0, right, unsaved, curses.A_BOLD)

    def _jira_modal_draw(self, st, rows, cursor_field, h, w):
        styles = self._jira_tone_styles()
        self.scr.erase()
        self._jira_modal_header(st, w)
        self._safe_addstr(1, 0, "─" * max(1, w - 1), curses.A_DIM)
        avail = max(1, h - 3)
        self.jira_modal_hits = []
        for i in range(avail):
            ri = st.scroll + i
            if ri >= len(rows):
                break
            row, y = rows[ri], 2 + i
            base = curses.A_REVERSE if row["field"] == cursor_field else 0
            x = 0
            for text, style in row["segments"]:
                self._safe_addstr(y, x, text, base | styles.get(style, 0))
                x += _jira.text_width(text)
            if base and x < w - 1:
                self._safe_addstr(y, x, " " * (w - 1 - x), base)
            for x0, x1, kind, payload in row["hits"]:
                self.jira_modal_hits.append((y, x0, x1, kind, payload))
        self._safe_addstr(
            h - 1, 0,
            _jira.footer_hints_text(JIRA_MODAL_FOOTER_HINTS, w, tail=JIRA_MODAL_FOOTER_TAIL),
            curses.color_pair(C_DIM) | curses.A_DIM)
        self.scr.refresh()

    def _jira_modal_phase3(self, st, action):
        saved = self.selected
        self.selected = set()
        self._jira_select_key(st.key)
        try:
            action()
        finally:
            self.selected = saved
        return self._jira_modal_reload(st)

    def _jira_modal_ready(self, st):
        err = self._jira_write_ready(self._jira_card_for(st.key))
        if err:
            self.flash_msg = err
        return err is None

    def _jira_modal_toggle(self, st, idx, option):
        desc = st.descs[idx]
        if not self._jira_modal_ready(st):
            return
        opts = desc["options"]
        if not opts:
            return
        option = max(0, min(option, len(opts) - 1))
        value = self._jira_modal_effective(st, desc)
        if desc["widget"] == "checkboxes":
            ids = set(value or [])
            ids.symmetric_difference_update({opts[option]["id"]})
            self._jira_stage(st.pending, desc, sorted(ids), st.originals)
        elif desc["widget"] == "radio":
            self._jira_stage(st.pending, desc, opts[option]["id"], st.originals)

    def _jira_modal_edit(self, st, idx):
        desc = st.descs[idx]
        widget, name, key = desc["widget"], desc["name"], st.key
        if widget == "readonly":
            self.flash_msg = (
                f"{name} is read-only" if desc["readonly_reason"] == "(read-only)"
                else f"{name}: edit in browser"
            )
            return True
        if widget in ("status", "assignee", "description"):
            action = {
                "status": self._action_jira_status,
                "assignee": self._action_jira_assign,
                "description": self._action_jira_edit_description,
            }[widget]
            return self._jira_modal_phase3(st, action)
        if not self._jira_modal_ready(st):
            return True
        value = self._jira_modal_effective(st, desc)
        title = f"{name} — {key}"
        if widget in ("text", "number", "labels"):
            answer = self._input_prompt(
                title, allow_empty=True, initial=_jira.display_value(desc, value)
            )
            if answer is None:
                return True
            if widget == "text":
                answer = answer.strip()
                if desc["id"] == "summary" and not answer:
                    self.flash_msg = "Summary is required"
                    return True
            elif widget == "number":
                try:
                    answer = _jira.parse_number(answer)
                except ValueError:
                    self.flash_msg = f"{name}: not a number"
                    return True
            else:
                answer = _jira.parse_labels(answer)
            self._jira_stage(st.pending, desc, answer, st.originals)
        elif widget == "radio":
            opts = desc["options"]
            picked = opts[self._jira_modal_sub(st, idx)]["id"]
            if picked == value and not desc["required"]:
                picked = None
            self._jira_stage(st.pending, desc, picked, st.originals)
        elif widget == "checkboxes":
            self._jira_modal_toggle(st, idx, self._jira_modal_sub(st, idx))
        elif widget == "picker":
            items = ([] if desc["required"] else [{"id": None, "value": "(none)"}])
            items += desc["options"]
            choice = self._fuzzy_pick(
                title, items,
                lambda o: ("✓ " if o["id"] == value else "  ") + o["value"],
                lambda o: o["value"],
            )
            if choice is not None:
                self._jira_stage(st.pending, desc, choice["id"], st.originals)
        return True

    def _jira_modal_save(self, st):
        if not st.pending:
            self.flash_msg = "Nothing to save"
            return
        if not self._jira_modal_ready(st):
            return
        body = _jira.build_update_body(st.pending, st.descs, st.originals)
        if not body:
            st.pending = {}
            self.flash_msg = "Nothing to save"
            return
        try:
            status, data = self.jira.client.update_fields(st.key, body)
        except _jira.JiraError as exc:
            status, data = 0, {"errorMessages": [exc.msg]}
        if status in (200, 204):
            names = [d["name"] for d in st.descs if d["id"] in st.pending]
            st.pending = {}
            if self._jira_merge_issue(st.key, st.extras):
                self._jira_reselect(st.key)
            self._jira_modal_reload(st)
            self.flash_msg = "Saved " + ", ".join(names)
            return
        if status == 400 and _jira.error_field_ids(data):
            self._jira_modal_reload(st, refetch_meta=True)
            self.flash_msg = "jira: " + _jira.field_error_text(status, data, st.descs)
            return
        self.flash_msg = "jira: " + _jira.write_error_message(status, data)

    def _jira_modal_confirm_discard(self, st):
        if not st.pending:
            return True
        n = len(st.pending)
        names = [d["name"] for d in st.descs if d["id"] in st.pending]
        return self._confirm(
            f"Discard {n} unsaved change{'s' if n != 1 else ''}?", names
        )

    def _jira_modal_sibling(self, st, delta):
        self._jira_select_key(st.key)
        row = self._jira_cursor_row()
        if row is None or row.kind != "ticket":
            return None
        keys = [c["key"] for c in row.group.cards]
        if st.key not in keys:
            return None
        new = keys[max(0, min(keys.index(st.key) + delta, len(keys) - 1))]
        return new if new != st.key else None

    def _jira_modal(self, key):
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        while key:
            st = self._jira_modal_open(key)
            if st is None:
                return
            self.jira_modal_hits = []
            switch = None
            while switch is None:
                h, w = self.scr.getmaxyx()
                if st.key not in self.jira.cache["issues"]:
                    self.flash_msg = f"{st.key} is no longer on the board"
                    return
                rows = self._jira_modal_rows(
                    st.key, st.issue, st.descs, st.pending, st.sub, None,
                    st.expanded, w,
                )
                order = []
                for r in rows:
                    if r["field"] is not None and r["field"] not in order:
                        order.append(r["field"])
                st.cursor = max(0, min(st.cursor, len(order) - 1))
                cur = order[st.cursor]
                rows = self._jira_modal_rows(
                    st.key, st.issue, st.descs, st.pending, st.sub, cur,
                    st.expanded, w,
                )
                first = next(i for i, r in enumerate(rows) if r["field"] == cur)
                avail = max(1, h - 3)
                st.scroll = max(0, min(st.scroll, len(rows) - avail))
                if first < st.scroll:
                    st.scroll = first
                elif first >= st.scroll + avail:
                    st.scroll = first - avail + 1
                self._jira_modal_draw(st, rows, cur, h, w)
                ch = self._getch()
                if ch == -1:
                    continue
                if ch == 27:
                    seq = self._read_escape_seq()
                    if seq == "":
                        if self._jira_modal_confirm_discard(st):
                            return
                        continue
                    decoded = self.decode_escape_key(seq)
                    if decoded is None:
                        continue
                    ch = decoded
                if ch == curses.KEY_MOUSE:
                    try:
                        _id, mx, my, _z, bstate = curses.getmouse()
                    except curses.error:
                        continue
                    if not bstate & click_mask:
                        continue
                    hit = next((
                        (kind, payload) for y, x0, x1, kind, payload in self.jira_modal_hits
                        if y == my and x0 <= mx < x1
                    ), None)
                    if hit is None:
                        continue
                    kind, payload = hit
                    if kind == "pr":
                        open_urls([payload])
                        self.flash_msg = "Opened PR in browser"
                    elif kind == "save":
                        st.cursor = order.index("save")
                        self._jira_modal_save(st)
                    elif kind == "box":
                        idx, option = payload
                        st.cursor = order.index(idx)
                        st.sub[st.descs[idx]["id"]] = option
                        self._jira_modal_toggle(st, idx, option)
                    elif kind == "field":
                        st.cursor = order.index(payload)
                        if isinstance(payload, int) and st.descs[payload]["widget"] in (
                                "status", "assignee"):
                            if not self._jira_modal_edit(st, payload):
                                return
                    continue
                desc = st.descs[cur] if isinstance(cur, int) else None
                if ch in (curses.KEY_DOWN, ord("j")):
                    st.cursor = min(st.cursor + 1, len(order) - 1)
                elif ch in (curses.KEY_UP, ord("k")):
                    st.cursor = max(st.cursor - 1, 0)
                elif ch == curses.KEY_SF:
                    st.cursor = min(st.cursor + 5, len(order) - 1)
                elif ch == curses.KEY_SR:
                    st.cursor = max(st.cursor - 5, 0)
                elif ch == curses.KEY_NPAGE:
                    st.cursor = min(st.cursor + 5, len(order) - 1)
                elif ch == curses.KEY_PPAGE:
                    st.cursor = max(st.cursor - 5, 0)
                elif ch == curses.KEY_HOME:
                    st.cursor = 0
                elif ch == curses.KEY_END:
                    st.cursor = len(order) - 1
                elif ch in (curses.KEY_LEFT, curses.KEY_RIGHT):
                    if desc and desc["widget"] in ("checkboxes", "radio") and desc["options"]:
                        step = 1 if ch == curses.KEY_RIGHT else -1
                        option = max(0, min(
                            self._jira_modal_sub(st, cur) + step, len(desc["options"]) - 1
                        ))
                        st.sub[desc["id"]] = option
                        if desc["widget"] == "radio":
                            self._jira_modal_toggle(st, cur, option)
                elif ch == ord(" "):
                    if desc and desc["widget"] in ("checkboxes", "radio"):
                        self._jira_modal_toggle(st, cur, self._jira_modal_sub(st, cur))
                elif ch in (10, 13, curses.KEY_ENTER):
                    if cur == "links":
                        if not self._jira_modal_phase3(st, self._action_jira_open_prs):
                            return
                    elif desc is None:
                        self._jira_modal_save(st)
                    elif not self._jira_modal_edit(st, cur):
                        return
                elif ch == 19:
                    self._jira_modal_save(st)
                elif ch in (ord("s"), ord("a"), ord("A"), ord("D")):
                    action = {
                        ord("s"): self._action_jira_status,
                        ord("a"): self._action_jira_assign,
                        ord("A"): lambda: self._action_jira_assign(to_me=True),
                        ord("D"): self._action_jira_edit_description,
                    }[ch]
                    if not self._jira_modal_phase3(st, action):
                        return
                elif ch in (ord("n"), ord("L"), ord("P")):
                    action = {
                        ord("n"): self._action_jira_implement,
                        ord("L"): self._action_jira_link_job,
                        ord("P"): self._action_jira_open_prs,
                    }[ch]
                    if not self._jira_modal_phase3(st, action):
                        return
                elif ch == ord("J"):
                    self._jira_select_key(st.key)
                    self._action_jira_jump_jobs()
                    return
                elif ch == ord("e"):
                    st.expanded = not st.expanded
                elif ch == ord("v"):
                    self._jira_comments(st.key)
                elif ch == ord("o"):
                    open_urls([st.issue["url"]])
                    self.flash_msg = f"Opened {st.key} in browser"
                elif ch == ord("y"):
                    if _copy_to_clipboard(st.key):
                        self.flash_msg = f"Copied {st.key}"
                    else:
                        self.flash_msg = "Copy failed (pbcopy unavailable)"
                elif ch in (ord("["), ord("]")):
                    new = self._jira_modal_sibling(st, 1 if ch == ord("]") else -1)
                    if new is not None and self._jira_modal_confirm_discard(st):
                        self._jira_select_key(new)
                        switch = new
                elif ch == ord("q"):
                    if self._jira_modal_confirm_discard(st):
                        return
            key = switch

    def _confirm_quit(self):
        """False to leave the main loop, True to keep the dashboard open."""
        try:
            return not self._confirm("Quit the dashboard?", [])
        except KeyboardInterrupt:
            return True  # Ctrl-C inside the prompt cancels it, like Esc

    def _handle_jira_key(self, ch):
        h, w = self.scr.getmaxyx()
        two_line = self._jira_two_line(_jira.row_layout(w, self.jira_key_w))
        page = max(1, (h - self._layout().rows_y - 1) // (2 if two_line else 1))
        if ch == ord("q"):
            return self._confirm_quit()
        elif ch == ord("c"):
            self._action_jira_current()
        elif ch == ord("!"):
            self._action_jira_active()
        elif ch in (ord("t"), ord("p")):
            self._action_jira_pin()
        elif ch == ord("+"):
            self._action_jira_tier(1)
        elif ch == ord("-"):
            self._action_jira_tier(-1)
        elif ch == ord("F"):
            self._action_jira_presets()
        elif ch == ord("G"):
            self._action_jira_new_group()
        elif ch == 7:
            self._action_jira_add_to_group()
        elif ch == 18:
            self._action_jira_rename_group()
        elif ch == ord("g"):
            self._jira_cycle_sort()
        elif ch == ord("b"):
            self._action_pick_jira_sort_mode()
        elif ch == ord("x"):
            self._jira_fold()
        elif ch == ord("O"):
            self._action_jira_open_current()
        elif ch == curses.KEY_DOWN:
            self._jira_move(1)
        elif ch == curses.KEY_UP:
            if self._jira_at_top():
                self._tab_focus = TABS.index(TAB_JIRA)
            else:
                self._jira_move(-1)
        elif ch == curses.KEY_RIGHT:
            self._jira_right()
        elif ch == 9:
            self._jira_move_group(1)
        elif ch == curses.KEY_BTAB:
            self._jira_move_group(-1)
        elif ch == curses.KEY_LEFT:
            self._jira_left()
        elif ch == ord("e"):
            self._action_jira_expand()
        elif ch == ord("E"):
            self._action_jira_expand_all()
        elif ch == ord("D"):
            self._action_jira_edit_description()
        elif ch == ord("v"):
            self._action_jira_comments()
        elif ch == ord("s"):
            self._action_jira_status()
        elif ch == ord("a"):
            self._action_jira_assign()
        elif ch == ord("A"):
            self._action_jira_assign(to_me=True)
        elif ch == ord("H"):
            self._action_jira_hide()
        elif ch == ord("w"):
            self._action_jira_watch()
        elif ch == ord("W"):
            self._action_jira_watch_key()
        elif ch in (4, curses.KEY_SF):
            self._jira_move(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):
            self._jira_move(-JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._jira_move(page)
        elif ch == curses.KEY_PPAGE:
            self._jira_move(-page)
        elif ch == curses.KEY_HOME:
            self._jira_move(-10 ** 6)
        elif ch == curses.KEY_END:
            self._jira_move(10 ** 6)
        elif ch == ord(" "):
            self._jira_toggle_select()
        elif ch in (ord("/"), ord("f")):
            self.searching = True
            self.search = ""
            self._rebuild_rows()
        elif ch in (10, curses.KEY_ENTER):
            self._action_jira_modal()
        elif ch == ord("o"):
            self._action_jira_open()
        elif ch in (ord("n"), 14):
            self._action_jira_implement()
        elif ch in (ord("N"), KEY_NEW_DEVIN):
            self._action_jira_implement(devin=True)
        elif ch == ord("L"):
            self._action_jira_link_job()
        elif ch == ord("P"):
            self._action_jira_open_prs()
        elif ch == ord("U"):
            self._action_jira_fix_loop()
        elif ch == ord("J"):
            self._action_jira_jump_jobs()
        elif ch == ord("y"):
            self._action_jira_copy("key", "key")
        elif ch == ord("Y"):
            self._action_jira_copy("url", "URL")
        elif ch == ord("r"):
            self._action_jira_sync()
        elif ch == ord("R"):
            self._action_jira_full_sync()
        elif ch == ord("."):
            self._action_menu()
        elif ch == ord("S"):
            self._action_settings()
        elif ch == ord("?"):
            self._show_help()
        elif ch == ord("m"):
            self._show_top_memory()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._rebuild_rows()
        return True

    def _action_jira_assign_me(self):
        self._action_jira_assign(to_me=True)

    def _action_jira_implement_devin(self):
        self._action_jira_implement(devin=True)

    def _action_jira_sync(self):
        if self.jira is None or self.jira.client is None:
            self.flash_msg = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
            return
        self._start_jira_sync("incremental", announce=True, force=True)
        self.flash_msg = "Syncing Jira…"

    def _action_jira_full_sync(self):
        if self.jira is None or self.jira.client is None:
            self.flash_msg = "jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env"
            return
        self.jira.columns = _jira.load_columns_config()
        self._start_jira_sync("full", announce=True, force=True)
        self.flash_msg = "Full Jira sync…"

    def _jira_mouse(self, mx, my, bstate):
        hits = self.jira_hits or ()
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        if my < MSG_Y:
            return
        if bstate & curses.BUTTON4_PRESSED or self._is_wheel_down(bstate):
            self._jira_move(-3 if bstate & curses.BUTTON4_PRESSED else 3)
            return
        if not bstate & click_mask:
            return
        for y0, y1, x0, x1, kind, payload in hits:
            if not (y0 <= my < y1 and x0 <= mx < x1):
                continue
            if kind == "pr":
                open_urls([payload])
                self.flash_msg = "Opened PR in browser"
            elif kind == "header":
                self.jira_cursor = payload
                self._jira_fold()
            elif kind == "jobs":
                self.jira_cursor = payload
                self._action_jira_jump_jobs()
            elif kind in ("ticket", "desc"):
                self.jira_cursor = payload
                if kind == "desc":
                    self._action_jira_expand()
                elif bstate & curses.BUTTON1_DOUBLE_CLICKED:
                    self._action_jira_modal()
            return

    def _prs_fetch_in_flight(self):
        return self._prs_thread is not None and self._prs_thread.is_alive()

    def _fetch_prs(self, announce=False):
        """Start a background gh fetch; no-op while one is already running."""
        if self._prs_fetch_in_flight():
            return
        self._prs_announce = self._prs_announce or announce
        self._prs_result = None

        def work():
            self._prs_result = fetch_all_prs()

        self._prs_thread = threading.Thread(target=work, daemon=True)
        self._prs_thread.start()

    def _poll_prs_fetch(self):
        """Apply a finished background fetch. Returns True when it applied."""
        result = self._prs_result
        if result is None or self.searching:
            return False
        self._prs_result = None
        prs, err, slack_err = result
        self.prs_error = err
        self.prs_slack_error = slack_err
        self.prs_fetched_at = time.monotonic()
        if not err:
            self.prs = prs
            self.prs_data_at = save_prs_cache(prs)
            self._prune_pr_pins()
        links_before = (self.pr_links_by_job, self.pr_abbrevs, self.pr_by_url)
        self._recompute_pr_links()
        links_changed = links_before != (
            self.pr_links_by_job, self.pr_abbrevs, self.pr_by_url
        )
        if (self.tab == TAB_PRS or links_changed) and not self.zombie_mode:
            self._rebuild_keeping_cursor()
        if self._prs_announce:
            self._prs_announce = False
            n_slack = sum(p.get("via") == "slack" for p in self.prs["assigned"])
            self.flash_msg = (
                f"Refreshed — {len(self.prs['mine'])} mine, "
                f"{len(self.prs['assigned'])} assigned ({n_slack} via Slack), "
                f"{len(self.prs['review'])} to review, "
                f"{len(self.prs['involves'])} wider"
                if not err else f"gh error: {err}"
            )
        return True

    def _prune_pr_pins(self):
        live = {p["url"] for kind in PR_KINDS for p in self.prs.get(kind, [])}
        pinned = [u for u in self.pr_pinned if u in live]
        current = [u for u in self.pr_current if u in live]
        active = [u for u in self.pr_active if u in live]
        if (
            pinned == self.pr_pinned
            and current == self.pr_current
            and active == self.pr_active
        ):
            return
        self.pr_pinned, self.pr_current, self.pr_active = pinned, current, active
        try:
            write_pr_pins(self.jobs_dir, pinned, current, active)
        except OSError:
            pass

    def _rebuild_rows(self):
        if self.zombie_mode:
            self.rows = self._zombie_rows()
        elif self.tab == TAB_JIRA:
            self.rows = []
            self.jira_board = self._jira_build_board()
            self._jira_build_list()
            self._jira_clamp()
        elif self.tab == TAB_DOCKER:
            self.rows = self._docker_rows()
        elif self.tab == TAB_PRS:
            self.rows = build_pr_rows(
                self.prs, self.search,
                loading=self._prs_fetch_in_flight(),
                pinned=self.pr_pinned, current=self.pr_current,
                active=self.pr_active,
                job_links=self.pr_links_by_pr,
                jobs_by_id=self._pr_jobs_by_id(),
                expanded_prs=self.expanded_prs,
                job_sources=self.pr_link_sources,
                jira_keys=self.jira_keys_by_pr,
            )
            if self.cursor < len(self.rows) and not self.rows[self.cursor].get(
                "selectable", True
            ):
                self.cursor = next(
                    (i for i, r in enumerate(self.rows) if r.get("selectable")),
                    self.cursor,
                )
        else:
            self.rows = prepare_rows(
                self._scoped_jobs(), self.sidecar, self.pin_set,
                sort_key=SORT_MODES[self.sort_idx],
                group_mode=GROUP_MODES[self.group_idx],
                filter_query=self.search,
                expanded_chains=self.expanded_chains,
                current_set=self.current_set,
                active_set=self.active_set,
                mem_map=self.mem_map,
                groups=self._groups_for_rows(),
                expanded_groups=self.expanded_groups,
                pr_links=self.pr_links_by_job,
                pr_abbrevs=self.pr_abbrevs,
                pr_sources=self.pr_link_sources,
                pr_min=self.pr_link_min,
                expanded_job_prs=self.expanded_job_prs,
                pr_titles=pr_titles_from_prs(self.prs),
                activity_map=self.activity_map,
                collapsed_pr_groups=self.collapsed_pr_groups,
                collapsed_sections=self.collapsed_sections,
                pr_by_url=self.pr_by_url,
                jira_keys=self.jira_keys_by_job,
                cluster_groups=self.group_clustering,
                manual_order=self.order,
                name_display=self.name_display,
                queue=self._scoped_queue(),
            )
        self._settle_cursor()
        self._clamp_scroll()

    def _sorted_job_ids(self, sort_key):
        """Every job id in on-screen sort order; unfiltered so jobs a search
        hides keep their place."""
        return [
            e["id"] for e in sorted_enriched_jobs(
                self.jobs, self.sidecar, self.pin_set, sort_key, "",
                self.current_set, self.active_set, self.mem_map,
                self._groups_for_rows(),
                GROUP_MODES[self.group_idx], self.pr_links_by_job,
                self.pr_abbrevs, self.pr_link_sources, self.pr_link_min,
                self.activity_map, self.pr_by_url, self.jira_keys_by_job,
                self.order, self.group_clustering,
            )
        ]

    def _pr_jobs_by_id(self):
        if not self.pr_links_by_pr:
            return {}
        return {e["id"]: e for e in self._enriched_jobs()}

    def _enriched_jobs(self):
        return [
            enrich_job(j, self.sidecar, self.pin_set, self.current_set,
                       self.active_set, self.mem_map, self.pr_links_by_job,
                       self.pr_abbrevs, self.pr_link_sources, self.pr_link_min,
                       self.activity_map, self.pr_by_url, self.jira_keys_by_job)
            for j in self.jobs
        ]

    # ── Job scope: this project's jobs / every project's ───────────────

    def _project_dir(self):
        """The directory the dash was started in: what "this project" means."""
        return getattr(self, "project_dir", None) or os.getcwd()

    def _all_projects(self):
        return getattr(self, "job_scope", JOB_SCOPE_PROJECT) == JOB_SCOPE_ALL

    def _scope_label(self):
        if self._all_projects():
            return "all projects"
        root = self._project_dir()
        return os.path.basename(root.rstrip("/")) or root

    def _scoped_jobs(self):
        """self.jobs narrowed to this project (cwd = the current directory or
        one below it) unless every project is shown. self.jobs itself stays
        complete: the chain / group / queue syncs that write files must see
        every job, and PR links keep pointing at jobs from other projects.
        Reads the scope and directory straight from the attributes so it also
        serves reload() on objects that only borrow that method."""
        if getattr(self, "job_scope", JOB_SCOPE_PROJECT) == JOB_SCOPE_ALL:
            return self.jobs
        root = getattr(self, "project_dir", None) or os.getcwd()
        return [j for j in self.jobs if _helper.job_in_dir(j, root)]

    def _scoped_queue(self):
        """Queued rows follow their parent: an entry waiting behind a job the
        scope hides (or behind such an entry) is hidden too, so it never
        shows up as an orphan."""
        queue = getattr(self, "queue", None) or []
        if self._all_projects() or not queue:
            return queue
        hidden = {j["_id"] for j in self.jobs}
        hidden -= {j["_id"] for j in self._scoped_jobs()}
        if not hidden:
            return queue
        hidden_q = set()
        while True:
            newly = {
                e["id"] for e in queue
                if e["id"] not in hidden_q and any(
                    a in hidden or (a.startswith("queued:") and a[7:] in hidden_q)
                    for a in e.get("after", [])
                )
            }
            if not newly:
                break
            hidden_q |= newly
        return [e for e in queue if e["id"] not in hidden_q]

    def _set_job_scope(self, scope):
        if scope not in JOB_SCOPES:
            return
        keep = self._cursor_row_id()
        self.job_scope = scope
        _save_job_scope(scope)
        self._devin_cache = None
        self.reload(force_devin=True)
        if keep:
            self._select_by_id(keep)
        if self._all_projects():
            self.flash_msg = (
                f"Showing jobs from all projects ({self.total_jobs}) — "
                "* goes back to this project's"
            )
        else:
            self.flash_msg = (
                f"Showing this project's jobs only — {self._scope_label()} "
                f"({self.total_jobs}); * shows all projects"
            )

    def _action_toggle_scope(self):
        """*: swap between this project's jobs and every project's."""
        self._set_job_scope(
            JOB_SCOPE_PROJECT if self._all_projects() else JOB_SCOPE_ALL
        )

    def _settle_cursor(self):
        """
        Keep the cursor on a selectable row after the row list changes.
        A rebuild can slide a tier divider (or the "No PR" header) under the
        cursor - delete, stop or archive the last pinned job and the
        divider takes its index. Dividers draw no highlight and ignore
        Enter/Space, so the cursor would seem to vanish. Prefer the next
        job below (where the eye already is), else the nearest one above.
        """
        nrows = len(self.rows)
        if nrows == 0:
            self.cursor = 0
            return
        self.cursor = max(0, min(nrows - 1, self.cursor))
        if self.rows[self.cursor].get("selectable", True):
            return
        for i in (*range(self.cursor + 1, nrows), *range(self.cursor - 1, -1, -1)):
            if self.rows[i].get("selectable", True):
                self.cursor = i
                return

    def _zombie_rows(self):
        """
        Rows for the zombie sub-view: every idle/blocked/stale job, oldest
        output first, as plain job rows (no tiers, grouping, or filter).
        """
        enriched = [
            enrich_job(j, self.sidecar, self.pin_set, self.current_set,
                       self.active_set, self.mem_map, self.pr_links_by_job,
                       self.pr_abbrevs, self.pr_link_sources, self.pr_link_min,
                       self.activity_map)
            for j in self._scoped_jobs()
            if _helper.is_zombie(j, self.activity_map.get(j["_id"]))
        ]
        enriched.sort(key=_recency)
        return apply_name_display(
            [_make_job_row(e) for e in enriched], self.name_display
        )

    def _show_group_column(self):
        return (
            group_column_shown(
                GROUP_MODES[getattr(self, "group_idx", 0)],
                getattr(self, "group_clustering", True),
            )
            and "group" not in getattr(self, "hidden_columns", set())
            and not getattr(self, "zombie_mode", False)
        )

    def _name_geometry(self, row, w):
        parts = job_row_parts(
            row, w, self.hidden_columns, show_group=self._show_group_column()
        )
        name_x = sum(display_width(p) for p in parts[:-1])
        return name_x, w - name_x

    def _name_overflows(self, row, w):
        if not row or row.get("kind") not in JOB_ROW_KINDS:
            return False
        _, width = self._name_geometry(row, w)
        name = row.get("name") or ""
        return (
            display_width(name) > width
            or (row.get("full_name") or name) != name
        )

    def _name_expanded(self, row, is_cursor):
        return (
            (self.show_full_name and is_cursor)
            or row["id"] in self.expanded_names
        )

    def _name_lines(self, row, w, is_cursor=False):
        """(name_x, lines): the wrapped full name when the row's name is
        expanded and overflows (or was truncated at creation); lines ==
        [] otherwise."""
        if not self._name_overflows(row, w) or not self._name_expanded(
            row, is_cursor
        ):
            return 0, []
        name = row.get("full_name") or row.get("name") or ""
        name_x, width = self._name_geometry(row, w)
        if width < 16:
            # no room beside the row's columns: the whole name goes below it
            return 4, [""] + wrap_cells(name, max(1, w - 4))
        return name_x, wrap_cells(name, width, first_cells=width - BTN_CELLS)

    def _cursor_name_lines(self, w):
        if not self.rows or not 0 <= self.cursor < len(self.rows):
            return []
        return self._name_lines(self.rows[self.cursor], w, True)[1]

    def _row_height(self, ri, w):
        lines = self._name_lines(self.rows[ri], w, ri == self.cursor)[1]
        return max(1, len(lines))

    def _toggle_name_expand(self, row):
        rid = row["id"]
        if rid in self.expanded_names:
            self.expanded_names.discard(rid)
        elif self.show_full_name:
            self.show_full_name = False
            self.flash_msg = "Full names: off"
        else:
            self.expanded_names.add(rid)
        self._clamp_scroll()

    def _clamp_scroll(self):
        h, w = self.scr.getmaxyx()
        avail = h - self._layout().rows_y - 1
        if getattr(self, "tab", TAB_JOBS) == TAB_DOCKER:
            avail -= 1  # totals line
        if avail < 1:
            avail = 1
        if not self.rows:
            self.scroll = 0
            return
        if getattr(self, "show_full_name", False) or getattr(
            self, "expanded_names", None
        ):
            height = lambda i: self._row_height(i, w)
        else:
            height = lambda i: 1
        if self.cursor < self.scroll:
            self.scroll = self.cursor
        while (
            self.scroll < self.cursor
            and sum(height(i) for i in range(self.scroll, self.cursor + 1))
            > avail
        ):
            self.scroll += 1
        cap = 0
        total = 0
        for i in range(len(self.rows) - 1, -1, -1):
            total += height(i)
            if total >= avail:
                cap = i if total == avail else min(i + 1, len(self.rows) - 1)
                break
        if self.scroll > cap:
            self.scroll = cap

    def _action_toggle_full_name(self):
        self.show_full_name = not self.show_full_name
        self.flash_msg = (
            "Full names: on" + self._full_name_hint()
            if self.show_full_name
            else "Full names: off"
        )
        self._clamp_scroll()

    def _full_name_hint(self):
        """Why `w` changed nothing on the cursor row ("" when it expands)."""
        if not self.rows or not 0 <= self.cursor < len(self.rows):
            return " — move to a job row to see its full name"
        row = self.rows[self.cursor]
        if row.get("kind") not in JOB_ROW_KINDS:
            return " — move to a job row to see its full name"
        if self._name_overflows(row, self.scr.getmaxyx()[1]):
            return ""
        if (row.get("name") or "").endswith("…"):
            return " — this name was cut at creation and the full text wasn't recorded"
        return " — this name already fits; move to a [+] row to expand one"

    def _select_by_id(self, jid):
        """Position the cursor on the row matching job ID."""
        if jid.startswith(DEVIN_LATEST):
            jid = self._resolve_latest_devin(jid)
            if not jid:
                return
        for i, r in enumerate(self.rows):
            if r["id"] == jid:
                self.cursor = i
                self._clamp_scroll()
                return

    def _resolve_latest_devin(self, token):
        """
        Turn "devin:latest[:CAT][@GID]" into the id of the most recently
        active Devin row, recording CAT as its category and adding it to
        job group GID. Categories are [A-Za-z][A-Za-z0-9-]* and group ids
        are hex, so "@" is unambiguous. Returns "" if none.
        """
        devin_rows = [r for r in self.rows if r.get("backend") == "devin"]
        if not devin_rows:
            return ""
        latest = max(devin_rows, key=lambda r: r.get("updated", ""))
        rest, _, gid = token[len(DEVIN_LATEST):].partition("@")
        cat = rest.lstrip(":")
        if cat:
            self.sidecar.setdefault(latest["id"], {})["category"] = cat
            self._save_sidecar()
        if gid:
            self._add_job_to_group(gid, latest["id"])
        if cat or gid:
            self._rebuild_rows()
        return latest["id"]

    def run(self):
        try:
            while True:
                try:
                    self.draw()
                    ch = self._getch()
                    if ch == -1:
                        self._poll_prs_fetch()
                        self._poll_jira_sync()
                        self._poll_docker_sync()
                        self._poll_mem_map()
                        self._poll_devin_launch()
                        self._poll_pr_link_scan()
                        self._poll_awake()
                        self._maybe_auto_refresh()
                        continue
                    self._keylog(f"key: {ch}")
                    if self.flash_msg:
                        self.flash_msg = ""
                    if self.searching:
                        if not self._handle_search_key(ch):
                            return
                    else:
                        if not self._handle_key(ch):
                            return
                    if self.handoff_exit:
                        return
                except KeyboardInterrupt:
                    if not self._confirm_quit():
                        return
        finally:
            self._disable_bracketed_paste()
            self._disable_mouse()

    def _getch(self):
        """
        Read one key. A raw Ctrl-C byte (ETX) — delivered when the tty is
        not generating SIGINT — is turned into KeyboardInterrupt so Ctrl-C
        always reaches the quit prompt instead of being swallowed.
        """
        if self._sgr_pending:
            return self._deliver_sgr_mouse()
        ch = self.scr.getch()
        if ch == 3:
            raise KeyboardInterrupt
        if ch == 27:
            # macOS ncurses doesn't decode SGR-1006 mouse reports; 1006 is
            # requested so clicks past column 223 work, so decode it here.
            codes = self._burst_codes()
            reports = None
            if codes and all(0 <= c <= 255 for c in codes):
                reports = self.parse_sgr_mouse("".join(map(chr, codes)))
            if reports is None:
                self._esc_pending = codes
                return 27
            events = [
                (x, y, b)
                for btn, x, y, pr in reports
                if (b := self._sgr_bstate(btn, x, y, pr))
            ]
            if not events:
                return -1
            self._sgr_pending = tuple(events)
            return self._deliver_sgr_mouse()
        return ch

    def _deliver_sgr_mouse(self):
        (x, y, bstate), self._sgr_pending = (
            self._sgr_pending[0], self._sgr_pending[1:]
        )
        curses.ungetmouse(0, x, y, 0, bstate)
        return self.scr.getch()

    @staticmethod
    def parse_sgr_mouse(seq):
        """Decode SGR-1006 mouse reports (text after the ESC) to
        [(button, x, y, pressed)] with 0-based cells, or None."""
        if not _SGR_MOUSE_FULL_RE.fullmatch(seq):
            return None
        return [
            (int(b), int(x) - 1, int(y) - 1, f == "M")
            for b, x, y, f in _SGR_MOUSE_RE.findall(seq)
        ]

    def _sgr_bstate(self, button, x, y, pressed):
        """Map an SGR report to a curses bstate; 0 means ignore."""
        button &= ~(4 | 8 | 16)
        if button & 32 or not pressed:
            return 0
        if button == 0:
            last_t, last_x, last_y = self._sgr_last_click
            now = time.monotonic()
            if now - last_t <= 0.4 and (x, y) == (last_x, last_y):
                self._sgr_last_click = (0.0, -1, -1)
                return curses.BUTTON1_DOUBLE_CLICKED
            self._sgr_last_click = (now, x, y)
            return curses.BUTTON1_CLICKED
        if button == 1:
            return curses.BUTTON2_CLICKED
        if button == 2:
            return curses.BUTTON3_CLICKED
        if button == 64:
            return curses.BUTTON4_PRESSED
        if button == 65:
            return (
                getattr(curses, "BUTTON5_PRESSED", 0)
                or curses.REPORT_MOUSE_POSITION
            )
        return 0

    def _burst_codes(self):
        codes = []
        self.scr.nodelay(True)
        try:
            while True:
                nxt = self.scr.getch()
                if nxt == -1:
                    break
                codes.append(nxt)
        finally:
            self.scr.nodelay(False)
            self.scr.timeout(100)
        return codes

    def _keylog(self, msg):
        """Append a line to $SB_AGENTS_KEYLOG when set (key-encoding debugging)."""
        path = os.environ.get("SB_AGENTS_KEYLOG")
        if not path:
            return
        try:
            with open(path, "a") as f:
                f.write(msg + "\n")
        except OSError:
            pass

    @staticmethod
    def _flush_keys():
        try:
            curses.flushinp()
        except curses.error:
            pass

    def _read_escape_seq(self):
        """
        Collect the bytes trailing a just-read ESC. Returns "" for a lone
        Escape keypress; otherwise the sequence chars (e.g. "[1;3D" for
        alt-left on terminals whose sequences ncurses doesn't translate,
        or "b" for meta-b style alt keys). Keys ncurses already translated
        (e.g. the backspace of alt-backspace) are recorded by name, as
        "<KEY_BACKSPACE>", so they are not mistaken for a lone Esc.

        Returns _PASTE_SEQ when a bracketed-paste start marker (ESC[200~)
        is detected; the paste content is stored in self._paste_buf.
        """
        seq = ""
        codes = self._esc_pending
        self._esc_pending = None
        if codes is None:
            codes = self._burst_codes()
        self._esc_codes = codes
        for nxt in codes:
            if 0 <= nxt <= 255:
                seq += chr(nxt)
            else:
                if nxt == curses.KEY_BACKSPACE:
                    name = "KEY_BACKSPACE"
                else:
                    try:
                        name = curses.keyname(nxt).decode()
                    except (ValueError, OverflowError,
                            AttributeError, curses.error):
                        name = str(nxt)
                seq += f"<{name}>"
        self._keylog(f"esc: {seq[:60]!r}")
        if seq == "[27u":
            return ""  # kitty keyboard protocol's lone Esc
        if seq.startswith("[200~"):
            content = seq[5:]
            end = "\x1b[201~"
            idx = content.find(end)
            if idx >= 0:
                self._paste_buf = _latin1_to_utf8(content[:idx])
            else:
                self._paste_buf = content
                self._drain_paste()
            return _PASTE_SEQ
        return seq

    def _real_escape(self):
        """
        True if a just-read ESC was a lone keypress. When ncurses fails to
        translate a terminal sequence (e.g. unknown modifier combos), the
        ESC prefix leaks through — swallow the trailing bytes and treat it
        as no-op instead of quitting.
        """
        return self._read_escape_seq() == ""

    @staticmethod
    def decode_csi_key(seq):
        """
        Decode a CSI-u or xterm modifyOtherKeys escape sequence for a
        Ctrl/letter combo into the C0 control byte the key handler expects
        — e.g. Ctrl-R arrives as "[114;5u" (CSI-u) or "[27;5;114~"
        (modifyOtherKeys) when the terminal has that mode on (as Claude
        Code's /terminal-setup enables for iTerm2), not as raw byte 18.
        Returns the control byte (1-26) or None. Shift-Space ("[27;2;32~"
        / "[32;2u") decodes to a plain space (32) so it acts like the
        spacebar. Only Ctrl+letter and Shift-Space are decoded; other
        modifiers/keys return None.
        """
        m = re.match(r"\[(\d+);(\d+)u$", seq)
        if m:
            codepoint, mods = int(m.group(1)), int(m.group(2))
        else:
            m = re.match(r"\[27;(\d+);(\d+)~$", seq)
            if not m:
                return None
            mods, codepoint = int(m.group(1)), int(m.group(2))
        if codepoint == 32:
            return 32 if mods - 1 == 1 else None  # Shift only
        if not (mods - 1) & 4:  # modifier bitmask: Ctrl is bit 2 (value 4)
            return None
        if 97 <= codepoint <= 122:  # lower-case → upper
            codepoint -= 32
        if 65 <= codepoint <= 90:
            return codepoint - 64  # Ctrl-A=1 … Ctrl-R=18 … Ctrl-Z=26
        return None

    @staticmethod
    def decode_shifted_key(seq):
        """
        The printable ASCII character (33..126) a Shift-only or unmodified
        key arrives as under CSI-u / kitty / modifyOtherKeys — tmux
        `extended-keys always` re-encodes every Shift chord this way, so
        `N` stops being a bare byte — else None.
        """
        m = re.match(r"\[(\d+)(?::(\d*))?(?::\d+)?;(\d+)(?::\d+)?u$", seq)
        if m:
            codepoint, alternate, mods = int(m.group(1)), m.group(2), int(m.group(3))
        else:
            m = re.match(r"\[27;(\d+);(\d+)~$", seq)
            if not m:
                return None
            mods, codepoint, alternate = int(m.group(1)), int(m.group(2)), None
        shift = mods - 1
        if shift not in (0, 1) or not 33 <= codepoint <= 126:
            return None
        if shift and alternate:
            shifted = int(alternate)
            return shifted if 33 <= shifted <= 126 else None
        if shift and 97 <= codepoint <= 122:
            return codepoint - 32
        return codepoint

    @staticmethod
    def decode_alt_key(seq):
        """Codepoint of an Alt-only chord sent as CSI-u "[98;3u" or
        modifyOtherKeys "[27;3;98~" (mods 3 = 1 + Alt), else None."""
        m = re.match(r"\[(\d+);3u$", seq)
        if m:
            return int(m.group(1))
        m = re.match(r"\[27;3;(\d+)~$", seq)
        return int(m.group(1)) if m else None

    @staticmethod
    def decode_ctrl_alt_key(seq):
        """
        Decode a Ctrl+Alt+letter chord to its C0 control byte, or None.
        Terminals send it as ESC + the control byte (iTerm2 "Esc+" option),
        as CSI-u "[110;7u" or as modifyOtherKeys "[27;7;110~" (mods 7 =
        1 + Alt 2 + Ctrl 4); only sequences with BOTH bits set qualify.
        """
        if len(seq) == 1:
            return ord(seq) if 1 <= ord(seq) <= 26 else None
        m = re.match(r"\[(\d+);(\d+)u$", seq)
        if m:
            codepoint, mods = int(m.group(1)), int(m.group(2))
        else:
            m = re.match(r"\[27;(\d+);(\d+)~$", seq)
            if not m:
                return None
            mods, codepoint = int(m.group(1)), int(m.group(2))
        if (mods - 1) & 6 != 6:
            return None
        if 97 <= codepoint <= 122:
            codepoint -= 32
        if 65 <= codepoint <= 90:
            return codepoint - 64
        return None

    @staticmethod
    def decode_csi_arrow(seq):
        """
        Decode a modified up/down arrow ("[1;5A" etc). Ctrl-arrows leak
        through as "[1;5A" when terminfo lacks kUP5/kDN5 and become
        KEY_MOVE_*. Shift-arrows become KEY_SR / KEY_SF. Returns None for
        anything else.
        """
        m = re.match(r"\[1;2([CD])$", seq)
        if m:  # Shift-←/→ (plain Shift only)
            return curses.KEY_SLEFT if m.group(1) == "D" else curses.KEY_SRIGHT
        m = re.match(r"\[1;(\d+)([AB])$", seq)
        if not m:
            return None
        mods = int(m.group(1)) - 1  # bitmask: Shift 1, Alt 2, Ctrl 4
        up = m.group(2) == "A"
        if mods & 1:  # Ctrl+Shift stays a jump
            return curses.KEY_SR if up else curses.KEY_SF
        if mods & 4:
            return KEY_MOVE_UP if up else KEY_MOVE_DOWN
        return None

    @staticmethod
    def decode_bare_key(seq):
        """
        ncurses keycode for an unmodified cursor key the terminal sent in a
        form terminfo lacks — normal-mode "[D" (kitty protocol flag 1 and
        DECCKM-off terminals) or SS3 "OD" — else None.
        """
        return _BARE_KEY_SEQS.get(seq)

    @staticmethod
    def decode_escape_key(seq):
        """Keycode for an Esc-prefixed sequence a menu can act on — a Ctrl /
        Shift-Space chord, a modified ↑/↓ or a bare cursor key terminfo
        lacks — else None."""
        for decode in (Dashboard.decode_csi_key, Dashboard.decode_shifted_key,
                       Dashboard.decode_csi_arrow, Dashboard.decode_bare_key):
            ch = decode(seq)
            if ch is not None:
                return ch
        return None

    def _escape_key(self):
        """After a 27 was read: 27 for a lone Esc, the keycode an Esc-prefixed
        sequence decodes to, or -1 for a sequence (or paste) to ignore."""
        seq = self._read_escape_seq()
        if seq == "":
            return 27
        if seq == _PASTE_SEQ:
            self._paste_buf = None
            return -1
        decoded = self.decode_escape_key(seq)
        return -1 if decoded is None else decoded

    @staticmethod
    def translate_move_key(ch):
        """Map ncurses' extended Ctrl-↑/↓ keycodes (kUP5/kDN5) to KEY_MOVE_*."""
        if ch <= 255:
            return ch
        try:
            name = curses.keyname(ch)
        except (ValueError, OverflowError, AttributeError, curses.error):
            return ch
        if name == b"kUP5":
            return KEY_MOVE_UP
        if name == b"kDN5":
            return KEY_MOVE_DOWN
        return ch

    def _handle_prs_key(self, ch):
        nrows = len(self.rows)
        if ch == ord("q"):
            return self._confirm_quit()
        elif ch == curses.KEY_DOWN:
            self._move_cursor(1)
        elif ch == curses.KEY_UP:
            if self._cursor_at_top():
                self._tab_focus = TABS.index(TAB_PRS)
            else:
                self._move_cursor(-1)
        elif ch in (4, curses.KEY_SF):
            self._jump_cursor(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):
            self._jump_cursor(-JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._move_cursor(self._page_step())
        elif ch == curses.KEY_PPAGE:
            self._move_cursor(-self._page_step())
        elif ch == curses.KEY_HOME:
            self.cursor = next(
                (i for i, r in enumerate(self.rows) if r.get("selectable")), 0
            )
            self._clamp_scroll()
        elif ch == curses.KEY_END:
            self.cursor = next(
                (i for i in range(nrows - 1, -1, -1)
                 if self.rows[i].get("selectable")),
                0,
            )
            self._clamp_scroll()
        elif ch == ord(" "):
            self._toggle_select()
        elif ch == ord("/") or ch == ord("f"):
            self.searching = True
            self.search = ""
        elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l"), ord("o")):
            self._action_pr_open()
        elif ch == ord("e"):
            self._toggle_pr_expand()
        elif ch == ord("."):
            self._action_menu()
        elif ch == ord("E"):
            self._action_pr_expand_all()
        elif ch == curses.KEY_LEFT:
            self._collapse_pr_at_cursor()
        elif ch == ord("v"):
            if self._pr_job_at_cursor():
                self._peek_pr_job()
            else:
                self._action_pr_thread()
        elif ch == ord("d"):
            self._action_pr_diff()
        elif ch == ord("A"):
            self._action_pr_approve()
        elif ch == ord("L"):
            self._action_pr_link_job()
        elif ch == ord("O"):
            self._action_pr_open_all_review()
        elif ch == ord("R"):
            self._action_pr_review()
        elif ch == ord("n"):
            self._action_pr_fix()
        elif ch == ord("U"):
            self._action_pr_fix_loop()
        elif ch == ord("y"):
            self._action_pr_copy()
        elif ch == ord("s"):
            self._action_pr_open_slack()
        elif ch == ord("c"):
            self._action_pr_current()
        elif ch == ord("!"):
            self._action_pr_active()
        elif ch in (ord("t"), ord("p")):
            self._action_pr_pin()
        elif ch in (ord("+"), ord("=")):
            self._action_pr_tier(1)
        elif ch in (ord("_"), ord("-")):
            self._action_pr_tier(-1)
        elif ch == ord("r"):
            self._fetch_prs(announce=True)
            self.flash_msg = "Refreshing PRs…"
        elif ch == ord("S"):
            self._action_settings()
        elif ch == ord("?"):
            self._show_help()
        elif ch == ord("m"):
            self._show_top_memory()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._clamp_scroll()
        return True

    _PENDING_ROW_KEYS = frozenset({
        ord("q"), curses.KEY_UP, curses.KEY_DOWN, 4, 21, curses.KEY_SF,
        curses.KEY_SR, curses.KEY_NPAGE, curses.KEY_PPAGE, curses.KEY_HOME,
        curses.KEY_END, ord("G") - 32, ord("/"), ord("f"), ord("s"), 9,
        ord("g"), ord("b"), ord("n"), ord("N"), 14, KEY_NEW_DEVIN, ord("r"),
        ord("S"), ord("?"), ord("m"), curses.KEY_MOUSE, curses.KEY_RESIZE,
    })

    def _handle_key(self, ch):
        # A bare Esc asks before quitting (so does q); an Esc-prefixed sequence is a modified key the
        # terminal sent in CSI-u / modifyOtherKeys form. Decode Ctrl+letter
        # (so Ctrl-R reaches rename even when the terminal reports it as an
        # escape sequence) and fall through; report anything unrecognised.
        if ch == 27:
            seq = self._read_escape_seq()
            if seq == "":
                if self._tab_focus is not None:
                    self._tab_focus = None
                    return True
                if getattr(self, "_awake_focus", False):
                    self._awake_focus = False
                    return True
                if self._topbar_focus is not None:
                    self._topbar_focus = None
                    return True
                if self._view_focus is not None:
                    self._view_focus = None
                    return True
                if getattr(self, "tab", TAB_JOBS) == TAB_JIRA and self._jira_escape():
                    return True
                if getattr(self, "tab", TAB_JOBS) == TAB_DOCKER and self.search:
                    self.search = ""
                    self._rebuild_rows()
                    return True
                return self._confirm_quit()
            if seq == _PASTE_SEQ:
                nlines = self._paste_buf.count("\n") + self._paste_buf.count("\r")
                self.flash_msg = f"Pasted text ignored ({nlines} lines) — press n first"
                self._paste_buf = None
                return True
            ctrl_alt = self.decode_ctrl_alt_key(seq)
            if ctrl_alt == 14:
                ch = KEY_NEW_DEVIN
            elif ctrl_alt == 1:
                ch = KEY_QUEUE_DEVIN
            else:
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    if re.match(r"\[\d", seq):
                        shown = seq.replace("\x1b", "ESC")
                        self.flash_msg = f"Unrecognised key: ESC{shown!r}"
                    return True
                ch = decoded  # dispatch as the control byte below

        ch = Dashboard.translate_move_key(ch)
        if ch in (ord("1"), ord("2"), ord("3"), ord("4"), ord("["), ord("]")):
            self._topbar_focus = None
            self._view_focus = None
            self._tab_focus = None
            self._awake_focus = False
            if ch == ord("1"):
                self._switch_tab(TAB_JOBS)
            elif ch == ord("2"):
                self._switch_tab(TAB_PRS)
            elif ch == ord("3"):
                self._switch_tab(TAB_JIRA)
            elif ch == ord("4"):
                self._switch_tab(TAB_DOCKER)
            else:
                step = 1 if ch == ord("]") else -1
                idx = (TABS.index(self.tab) + step) % len(TABS)
                self._switch_tab(TABS[idx])
            return True

        # ── Tab strip focus mode ─────────────────────────────────────
        if self._tab_focus is not None and not getattr(self, "zombie_mode", False):
            if ch == curses.KEY_RIGHT:
                if (self._tab_focus == len(TABS) - 1
                        and getattr(self, "_awake_span", None)):
                    self._tab_focus = None
                    self._awake_focus = True
                else:
                    self._tab_focus = min(self._tab_focus + 1, len(TABS) - 1)
                return True
            elif ch == curses.KEY_LEFT:
                self._tab_focus = max(self._tab_focus - 1, 0)
                return True
            elif ch == curses.KEY_SLEFT:
                self._tab_focus = 0
                return True
            elif ch == curses.KEY_SRIGHT:
                self._tab_focus = len(TABS) - 1
                return True
            elif ch in (10, curses.KEY_ENTER, ord(" ")):
                name = TABS[self._tab_focus]
                if name != self.tab:
                    self._switch_tab(name)
                return True
            elif ch == curses.KEY_UP:
                return True
            elif ch in (curses.KEY_DOWN, ord("j")):
                self._tab_focus = None
                if self.tab == TAB_JOBS and self._topbar_items:
                    self._topbar_focus = 0
                elif self.tab == TAB_JOBS and self._view_items:
                    self._view_focus = 0
                return True
            elif ch == ord("q"):
                self._tab_focus = None
                return True
            self._tab_focus = None

        # ── Keep-awake button focus (→ from the last tab) ───────────
        if (getattr(self, "_awake_focus", False)
                and not getattr(self, "zombie_mode", False)):
            if ch in (10, curses.KEY_ENTER, ord(" ")):
                self._awake_menu()
                return True
            elif ch == curses.KEY_LEFT:
                self._awake_focus = False
                self._tab_focus = len(TABS) - 1
                return True
            elif ch == curses.KEY_UP:
                return True
            elif ch in (curses.KEY_DOWN, ord("j")):
                self._awake_focus = False
                if self.tab == TAB_JOBS and self._topbar_items:
                    self._topbar_focus = 0
                elif self.tab == TAB_JOBS and self._view_items:
                    self._view_focus = 0
                return True
            elif ch == ord("q"):
                self._awake_focus = False
                return True
            self._awake_focus = False

        # ── Topbar focus mode ────────────────────────────────────────
        if self._topbar_focus is not None and self._topbar_items:
            if ch == curses.KEY_RIGHT:
                self._topbar_focus = min(
                    self._topbar_focus + 1, len(self._topbar_items) - 1
                )
                return True
            elif ch == curses.KEY_LEFT:
                self._topbar_focus = max(self._topbar_focus - 1, 0)
                return True
            elif ch == curses.KEY_SLEFT:
                self._topbar_focus = 0
                return True
            elif ch == curses.KEY_SRIGHT:
                self._topbar_focus = len(self._topbar_items) - 1
                return True
            elif ch in (10, curses.KEY_ENTER):
                _, _, action = self._topbar_items[self._topbar_focus]
                self._topbar_focus = None
                getattr(self, action)()
                return True
            elif ch == curses.KEY_UP:
                self._topbar_focus = None
                self._tab_focus = TABS.index(self.tab)
                return True
            elif ch in (curses.KEY_DOWN, ord("j")):
                self._topbar_focus = None
                if self._view_items:
                    self._view_focus = 0
                return True
            elif ch == ord("q"):
                self._topbar_focus = None
                return True
            # Any other key exits topbar and falls through
            self._topbar_focus = None

        # ── View block focus mode (sort / group boxes) ───────────────
        if self._view_focus is not None and self._view_items:
            if ch == curses.KEY_RIGHT:
                self._view_focus = min(self._view_focus + 1, len(self._view_items) - 1)
                return True
            elif ch == curses.KEY_LEFT:
                self._view_focus = max(self._view_focus - 1, 0)
                return True
            elif ch == curses.KEY_SLEFT:
                self._view_focus = 0
                return True
            elif ch == curses.KEY_SRIGHT:
                self._view_focus = len(self._view_items) - 1
                return True
            elif ch in (10, curses.KEY_ENTER):
                focus = self._view_focus
                _, _, action = self._view_items[focus]
                getattr(self, action)()
                self._view_focus = focus
                return True
            elif ch == curses.KEY_UP:
                self._view_focus = None
                if self._topbar_items:
                    self._topbar_focus = 0
                else:
                    self._tab_focus = TABS.index(self.tab)
                return True
            elif ch in (curses.KEY_DOWN, ord("j"), ord("q")):
                self._view_focus = None
                return True
            # Any other key exits the view block and falls through
            self._view_focus = None

        if getattr(self, "tab", TAB_JOBS) == TAB_PRS:
            return self._handle_prs_key(ch)
        if getattr(self, "tab", TAB_JOBS) == TAB_JIRA:
            return self._handle_jira_key(ch)
        if getattr(self, "tab", TAB_JOBS) == TAB_DOCKER:
            return self._handle_docker_key(ch)

        nrows = len(self.rows)

        if (is_pending_id(self._cursor_row_id())
                and ch not in self._PENDING_ROW_KEYS):
            self.flash_msg = PENDING_ROW_MSG
            return True

        if ch == ord("q"):
            return self._confirm_quit()
        elif ch == curses.KEY_DOWN:
            self._move_cursor(1)
        elif ch == curses.KEY_UP:
            if not self._cursor_at_top():
                self._move_cursor(-1)
            elif self._view_items:
                self._view_focus = 0
            elif self._topbar_items:
                self._topbar_focus = 0
            else:
                self._tab_focus = TABS.index(self.tab)
        elif ch in (4, curses.KEY_SF):  # Ctrl-D / Shift+↓
            self._jump_cursor(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):  # Ctrl-U / Shift+↑
            self._jump_cursor(-JUMP_ROWS)
        elif ch in (ord("<"), KEY_MOVE_UP):
            self._action_move(-1)
        elif ch in (ord(">"), KEY_MOVE_DOWN):
            self._action_move(1)
        elif ch == curses.KEY_NPAGE:
            self._move_cursor(self._page_step())
        elif ch == curses.KEY_PPAGE:
            self._move_cursor(-self._page_step())
        elif ch == curses.KEY_HOME or ch == ord("G") - 32:
            self.cursor = 0
            self._clamp_scroll()
        elif ch == curses.KEY_END:
            self.cursor = max(0, nrows - 1)
            self._clamp_scroll()
        elif ch == ord(" "):
            self._toggle_select()
        elif ch == ord("/") or ch == ord("f"):
            self.searching = True
            self.search = ""
        elif ch == ord("s") or ch == 9:  # Tab
            self.sort_idx = SORT_MODES.index(
                next_sort_mode(
                    SORT_MODES[self.sort_idx], self._show_group_column(),
                    self.pinned_sort_modes,
                )
            )
            self._persist_view_mode()
            self._rebuild_rows()
        elif ch == ord("g"):
            self._set_group_mode(
                next_group_mode(GROUP_MODES[self.group_idx], self.pinned_group_modes)
            )
        elif ch == ord("b"):
            self._action_pick_group_mode()
        elif ch == ord("."):
            self._action_menu()
        elif ch == ord("*"):
            self._action_toggle_scope()
        elif ch == ord("e"):
            self._toggle_expand()
        elif ch == ord("E"):
            self._action_expand_all()
        elif ch == curses.KEY_LEFT:
            self._collapse_chain_at_cursor()
        elif ch == 10 or ch == curses.KEY_ENTER or ch == curses.KEY_RIGHT or ch == ord("l"):
            self._enter_job()
        elif ch == ord("v"):
            self._peek_job()
        elif ch == ord("w"):
            self._action_toggle_full_name()
        elif ch == ord("i"):
            self._action_view_prompt()
        elif ch == ord("I"):
            self._action_prompt_history()
        elif ch == ord("L"):
            self._action_link_pr()
        elif ch == ord("P"):
            self._action_open_job_prs()
        elif ch == ord("R"):
            self._action_pr_review()
        elif ch == ord("F"):
            self._action_pr_fix()
        elif ch == ord("U"):
            self._action_pr_fix_loop()
        elif ch == ord("J"):
            self._action_jump_pr_tab()
        elif ch in (ord("n"), 14):
            self._action_new_job()
        elif ch in (ord("N"), KEY_NEW_DEVIN):
            self._action_new_devin()
        elif ch == ord("d"):
            row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
            if row is not None and (
                row["kind"] == ROW_JOB_PR
                or (row["kind"] == ROW_JOBGROUP_HEADER and row.get("pr_url"))
            ):
                self._action_pr_diff()
            else:
                self._action_duplicate()
        elif ch == ord("A"):
            self._action_queue_after()
        elif ch == KEY_QUEUE_DEVIN:
            self._action_queue_after_devin()
        elif ch == ord("C"):
            self._action_queue_editor()
        elif ch == ord("H"):
            self._action_run_chain()
        elif ch == ord("B"):
            self._action_queued_backend()
        elif ch == ord("c"):
            self._action_current()
        elif ch == ord("!"):
            self._action_active()
        elif ch == ord("G"):
            self._action_new_group()
        elif ch == 7:
            self._action_add_to_group()
        elif ch == ord("y"):
            self._action_copy()
        elif ch in (ord("p"), ord("t")):
            self._action_pin()
        elif ch == ord("D"):
            self._action_done()
        elif ch in (ord("+"), ord("=")):
            self._action_tier(1)
        elif ch in (ord("_"), ord("-")):
            self._action_tier(-1)
        elif ch == ord("a"):
            self._action_archive()
        elif ch == 18:  # Ctrl-R
            self._action_rename()
        elif ch == ord("K"):
            self._action_stop()
        elif ch == ord("Z"):
            self._action_pause()
        elif ch == ord("x"):
            self._action_kill()
        elif ch == ord("z"):
            self._action_zombie()
        elif ch == ord("r"):
            self._action_refresh()
        elif ch == ord("S"):
            self._action_settings()
        elif ch == ord("?"):
            self._show_help()
        elif ch == ord("m"):
            self._show_top_memory()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._clamp_scroll()
        return True

    def _handle_mouse(self):
        try:
            _, mx, my, _, bstate = curses.getmouse()
        except curses.error as e:
            self._keylog(f"mouse: getmouse failed: {e}")
            return
        self._keylog(
            f"mouse: x={mx} y={my} bstate={bstate:#x} tab={getattr(self, 'tab', '?')} "
            f"scroll={self.scroll} cursor={self.cursor} rows={len(self.rows)} "
            f"searching={self.searching} zombie={getattr(self, 'zombie_mode', False)}"
        )
        self._on_mouse(mx, my, bstate)

    # All press/click/release bits for buttons 1-4, used to tell a real
    # button event apart from a bare wheel-down position event.
    _BUTTON_BITS = 0
    for _b in range(1, 5):
        for _ev in (
            "PRESSED", "RELEASED", "CLICKED",
            "DOUBLE_CLICKED", "TRIPLE_CLICKED",
        ):
            _BUTTON_BITS |= getattr(curses, f"BUTTON{_b}_{_ev}", 0)
    del _b, _ev

    @classmethod
    def _is_wheel_down(cls, bstate):
        """
        Wheel-down is BUTTON5_PRESSED where the curses build defines it.
        Mouse-v1 builds (macOS python3) have no button-5 bit at all and
        deliver wheel-down as a REPORT_MOUSE_POSITION event with no
        button-1..4 bits set.
        """
        b5 = getattr(curses, "BUTTON5_PRESSED", 0)
        if b5:
            return bool(bstate & b5)
        return bool(
            bstate & curses.REPORT_MOUSE_POSITION
            and not bstate & cls._BUTTON_BITS
        )

    def _on_mouse(self, mx, my, bstate):
        """
        Route a mouse event:
        - wheel scrolls the cursor;
        - a click on the sort / group boxes opens their picker;
        - a click on the column-header row sorts by that column;
        - a click on a job row opens it (chain headers toggle expansion),
          except on the PRs cell, which opens the row's first PR instead;
        - a click on a category/date/state section header folds/unfolds it.
        """
        tab_click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        if (my in (TABS_TOP_Y, TABS_Y, TABS_BASE_Y) and bstate & tab_click_mask):
            if getattr(self, "zombie_mode", False):
                return
            span = getattr(self, "_awake_span", None)
            if my == TABS_TOP_Y and span and span[0] <= mx < span[1]:
                self._awake_menu()
                return
            for x0, x1, name in getattr(self, "_tab_spans", None) or ():
                if x0 <= mx < x1 and name != getattr(self, "tab", TAB_JOBS):
                    self._switch_tab(name)
                    return
            if my != TABS_Y:
                return
            span = getattr(self, "_jira_sort_span", None)
            if (span and span[0] <= mx < span[1]
                    and getattr(self, "tab", TAB_JOBS) == TAB_JIRA):
                self._jira_cycle_sort()
            span = getattr(self, "_docker_sort_span", None)
            if (span and span[0] <= mx < span[1]
                    and getattr(self, "tab", TAB_JOBS) == TAB_DOCKER):
                self._docker_cycle_sort()
            return
        span = getattr(self, "_menu_span", None)
        if (my == MODELS_Y and span and span[0] <= mx < span[1]
                and bstate & (tab_click_mask | curses.BUTTON3_CLICKED
                              | curses.BUTTON3_PRESSED)):
            self._global_menu()
            return
        if my == MODELS_Y and bstate & tab_click_mask:
            for x0, x1, action in getattr(self, "_topbar_items", ()):
                if x0 <= mx < x1:
                    getattr(self, action)()
                    return
            return
        if bstate & (curses.BUTTON3_CLICKED | curses.BUTTON3_PRESSED):
            self._right_click(mx, my)
            return
        if (getattr(self, "tab", TAB_JOBS) == TAB_JIRA
                and not getattr(self, "zombie_mode", False)):
            self._jira_mouse(mx, my, bstate)
            return
        if (getattr(self, "tab", TAB_JOBS) == TAB_DOCKER
                and not getattr(self, "zombie_mode", False)):
            self._docker_mouse(mx, my, bstate)
            return
        if bstate & curses.BUTTON4_PRESSED:
            self._move_cursor(-3)
            return
        if self._is_wheel_down(bstate):
            self._move_cursor(3)
            return
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        if not bstate & click_mask:
            return
        lay = self._layout()
        if my in (VIEW_TOP_Y, VIEW_Y, TABLE_TOP_Y) and lay is JOBS_LAYOUT:
            for x0, x1, action in self._view_items:
                if x0 <= mx < x1:
                    getattr(self, action)()
                    return
            return
        if my == lay.header_y:
            if self.zombie_mode or getattr(self, "tab", TAB_JOBS) == TAB_PRS:
                return
            key = sort_key_at_x(
                mx, self.hidden_columns, show_group=self._show_group_column()
            )
            if key:
                self._set_sort_mode(key)
            return
        w = self.scr.getmaxyx()[1]
        y = lay.rows_y
        ri = self.scroll
        while ri < len(self.rows):
            hgt = self._row_height(ri, w)
            if my < y + hgt:
                break
            y += hgt
            ri += 1
        self._keylog(
            f"mouse: row ri={ri} row_y={y} "
            f"kind={self.rows[ri]['kind'] if ri < len(self.rows) else None} "
            f"id={self.rows[ri].get('id') if ri < len(self.rows) else None}"
        )
        if my < lay.rows_y or ri >= len(self.rows):
            return
        if (
            my == y and mx >= w - BTN_CELLS
            and getattr(self, "tab", TAB_JOBS) != TAB_PRS
            and self._name_overflows(self.rows[ri], w)
        ):
            self.cursor = ri
            self._toggle_name_expand(self.rows[ri])
            return
        if (
            self.rows[ri]["kind"] == ROW_GROUP_HEADER
            and self.rows[ri].get("collapsible")
            and getattr(self, "tab", TAB_JOBS) != TAB_PRS
        ):
            self.cursor = ri
            self._toggle_group(self.rows[ri]["group_id"])
            self._clamp_scroll()
            return
        if not self.rows[ri].get("selectable", True):
            return
        self.cursor = ri
        self._clamp_scroll()
        if getattr(self, "tab", TAB_JOBS) == TAB_PRS:
            row = self.rows[ri]
            span = pr_thread_button_span(row, w, row["id"] in self.selected)
            diff_span = pr_diff_button_span(row, w, row["id"] in self.selected)
            if span and my == y and span[0] <= mx < span[1]:
                self._action_pr_thread()
            elif diff_span and my == y and diff_span[0] <= mx < diff_span[1]:
                self._action_pr_diff()
            else:
                self._action_pr_open()
            return
        row = self.rows[ri]
        if row["kind"] == ROW_JOB_PR:
            spans = job_pr_button_spans(row, w, self._name_geometry(row, w)[0])
            method = next(
                (m for x0, x1, m in spans if my == y and x0 <= mx < x1), None
            )
            if method:
                getattr(self, method)()
            else:
                self._open_job_pr(row)
        elif (
            row["kind"] in JOB_ROW_KINDS and row.get("prs")
            and self._x_in_prs_cell(row, mx)
        ):
            self._toggle_job_prs(row)
        else:
            self._enter_job()

    def _right_click(self, mx, my):
        """
        Right-click: move the cursor to the row under the pointer, then show
        the `.` Actions menu as a modal over the live dashboard.
        """
        if getattr(self, "zombie_mode", False):
            return
        tab = getattr(self, "tab", TAB_JOBS)
        lay = self._layout()
        if tab == TAB_JIRA:
            if my < MSG_Y:
                return
            for y0, y1, x0, x1, kind, payload in self.jira_hits or ():
                if y0 <= my < y1 and x0 <= mx < x1:
                    if kind not in ("ticket", "desc", "header", "jobs"):
                        return  # a button or other focusable region
                    self.jira_cursor = payload
                    self._action_menu(modal=True)
                    return
            self._global_menu()
            return
        elif tab == TAB_DOCKER:
            if my < lay.rows_y:
                return
            ri = self.scroll + my - lay.rows_y
            if not 0 <= ri < len(self.rows):
                self._global_menu()
                return
            self.cursor = ri
            self._clamp_scroll()
        else:
            if my < lay.rows_y:
                return
            w = self.scr.getmaxyx()[1]
            y, ri = lay.rows_y, self.scroll
            while ri < len(self.rows):
                hgt = self._row_height(ri, w)
                if my < y + hgt:
                    break
                y += hgt
                ri += 1
            if ri >= len(self.rows):
                self._global_menu()
                return
            self.cursor = ri
            self._clamp_scroll()
        self._action_menu(modal=True)

    def _global_menu(self):
        """Right-click on empty space: a modal over the live dashboard with
        the actions that are not tied to any row (same look as `.`)."""
        entries = global_action_entries(
            getattr(self, "tab", TAB_JOBS), self._all_projects()
        )
        lw = max(display_width(e[0]) for e in entries)

        def label(e):
            pad = " " * (lw - display_width(e[0]))
            return [
                (e[0] + pad, 0),
                (f"  {e[1]}", curses.color_pair(C_DIM) | curses.A_DIM),
            ]

        choice = self._fuzzy_pick(
            "Actions — Dashboard", entries, label, lambda e: f"{e[0]} {e[1]}",
            footer=" Type to filter  ↑/↓=move  Enter=run  Esc=cancel",
            rank=True, modal=True,
        )
        if choice is not None:
            getattr(self, choice[2])(*choice[3])

    def _x_in_prs_cell(self, row, mx):
        if "prs" in self.hidden_columns:
            return False
        w = self.scr.getmaxyx()[1]
        prefix, state_text, mid, *_ = job_row_parts(
            row, w, self.hidden_columns, show_group=self._show_group_column()
        )
        end = display_width(prefix) + display_width(state_text) + display_width(mid)
        return end - PRS_COL_CELLS - 1 <= mx < end

    def _handle_search_key(self, ch):
        if ch == 27 and not self._real_escape():
            return True
        if ch == 27:
            self.searching = False
            self.search = ""
            self._rebuild_rows()
        elif ch == 10 or ch == curses.KEY_ENTER:
            self.searching = False
            if getattr(self, "tab", None) == TAB_JIRA:
                self._jira_save_preset_pref()
        elif ch in (127, curses.KEY_BACKSPACE, 8):
            if self.search:
                self.search = self.search[:-1]
                self.selected.clear()
                self._rebuild_rows()
        elif ch == 21:  # Ctrl-U
            self.search = ""
            self.selected.clear()
            self._rebuild_rows()
        elif 32 <= ch <= 126:
            self.search += chr(ch)
            self.selected.clear()
            self._rebuild_rows()
        return True

    def _layout(self):
        if getattr(self, "tab", TAB_JOBS) == TAB_JOBS and not getattr(self, "zombie_mode", False):
            return JOBS_LAYOUT
        return PLAIN_LAYOUT

    def _page_step(self):
        return max(1, self.scr.getmaxyx()[0] - self._layout().rows_y - 2)

    def _cursor_at_top(self):
        return not any(
            r.get("selectable", True) for r in self.rows[:self.cursor]
        )

    def _move_cursor(self, delta):
        nrows = len(self.rows)
        if nrows == 0:
            return
        self.cursor = max(0, min(nrows - 1, self.cursor + delta))
        # Skip non-selectable group headers
        while (
            0 <= self.cursor < nrows
            and not self.rows[self.cursor].get("selectable", True)
        ):
            self.cursor += (1 if delta > 0 else -1)
        self.cursor = max(0, min(nrows - 1, self.cursor))
        self._clamp_scroll()

    def _jump_cursor(self, count):
        """
        Move the cursor past `count` jobs (negative counts move up).
        Unlike _move_cursor, which steps a raw row delta, section headers and
        other non-job rows do not eat into the count. Stops on the last job
        when there are fewer than `count` left.
        """
        nrows = len(self.rows)
        if nrows == 0:
            return
        step = 1 if count > 0 else -1
        pos, i, moved = self.cursor, self.cursor, 0
        while moved < abs(count):
            i += step
            if not 0 <= i < nrows:
                break
            r = self.rows[i]
            if r.get("selectable", True) and r.get("kind") != ROW_GROUP_HEADER:
                pos = i
                moved += 1
        self.cursor = pos
        self._clamp_scroll()

    def _toggle_select(self):
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if not row.get("selectable") or row["kind"] in (
            ROW_PR_JOB, ROW_JOB_PR, ROW_GROUP_HEADER
        ):
            return
        rid = row["id"]
        if is_pending_id(rid):
            self.flash_msg = PENDING_ROW_MSG
            return
        if rid in self.selected:
            self.selected.discard(rid)
        else:
            self.selected.add(rid)
        self._move_cursor(1)

    def _chains_by_name(self):
        """chain name -> step ids in step order, over every loaded job (ignores
        the grouping and the filter)."""
        chains = {}
        for j in self.jobs:
            m = _helper.match_chain(j.get("name", ""))
            if m:
                chains.setdefault(m.group(1).strip(), []).append((int(m.group(2)), j["_id"]))
        return {c: [i for _, i in sorted(steps)] for c, steps in chains.items()}

    def _known_chain_names(self):
        """Every chain name in the current job list (ignores the filter)."""
        return set(self._chains_by_name())

    def _persist_view_mode(self):
        """Write sort/group mode to the prefs file so they survive the
        exit-and-relaunch that opening a job does."""
        try:
            _save_view_mode(SORT_MODES[self.sort_idx], GROUP_MODES[self.group_idx])
        except OSError:
            pass

    def _persist_expanded(self):
        """Write the expanded-chain set to the prefs file so the accordion
        state survives quitting and reopening `./sb agents`.

        Names for chains that no longer exist are dropped so the file
        doesn't grow forever; anything the current job list doesn't know
        about yet is kept, in case the chain is just not loaded.
        """
        known = self._known_chain_names()
        self.expanded_chains &= known
        try:
            _save_expanded_chains(self.expanded_chains)
        except OSError:
            pass

    def _persist_expanded_groups(self):
        """Write the expanded job-group set to the prefs file, dropping ids
        of groups that no longer exist."""
        self.expanded_groups &= {g["id"] for g in self.groups}
        try:
            _save_expanded_groups(self.expanded_groups)
        except OSError:
            pass

    def _persist_collapsed_pr_groups(self):
        """Write the collapsed PR-group urls to the prefs file, dropping
        urls no job links to any more (skipped while no links are known yet,
        so a not-yet-finished scan cannot wipe the pref)."""
        live = {u for urls in self.pr_links_by_job.values() for u in urls}
        if live:
            self.collapsed_pr_groups = self.collapsed_pr_groups & live
        try:
            _save_collapsed_pr_groups(self.collapsed_pr_groups)
        except OSError:
            pass

    def _persist_collapsed_sections(self):
        """Write the collapsed section ids to the prefs file, dropping days
        and categories no job has any more. `state:` ids are kept: the state
        vocabulary is fixed and a folded state should stay folded while it is
        momentarily empty."""
        live_days = {
            _helper.format_day(j.get("createdAt", "")) or NO_DATE_SECTION
            for j in self.jobs
        }
        live_cats = {
            _helper.job_category(j, self.sidecar.get(j["_id"], {}))
            or "(uncategorized)"
            for j in self.jobs
        }
        keep = set(self.collapsed_sections)
        for sid in self.collapsed_sections:
            mode, _, name = sid.partition(":")
            if mode == "date" and live_days and name not in live_days:
                keep.discard(sid)
            elif mode == "category" and live_cats and name not in live_cats:
                keep.discard(sid)
        self.collapsed_sections = frozenset(keep)
        try:
            _save_collapsed_sections(self.collapsed_sections)
        except OSError:
            pass

    @staticmethod
    def _pr_group_url(gid):
        """The PR url behind a `pr:` pseudo-group id, else None."""
        if gid.startswith(PR_GROUP_PREFIX):
            return gid[len(PR_GROUP_PREFIX):]
        return None

    @staticmethod
    def _section_group_id(gid):
        """gid itself when it is a category/date/state section pseudo-group
        id, else None."""
        mode, sep, _ = gid.partition(":")
        return gid if sep and mode in SECTION_GROUP_MODES else None

    def _group_expanded(self, gid):
        url = self._pr_group_url(gid)
        if url is not None:
            return url not in self.collapsed_pr_groups
        if self._section_group_id(gid) is not None:
            return gid not in self.collapsed_sections
        return gid in self.expanded_groups

    def _set_groups_expanded(self, gids, on):
        """Expand (on) or collapse every group id in gids and persist;
        `pr:` / section pseudo-groups and real job groups each go to their
        own pref."""
        urls = {u for u in map(self._pr_group_url, gids) if u is not None}
        sections = {
            s for s in map(self._section_group_id, gids) if s is not None
        }
        plain = {
            g for g in gids
            if self._pr_group_url(g) is None and self._section_group_id(g) is None
        }
        if sections:
            self.collapsed_sections = (
                self.collapsed_sections - sections if on
                else self.collapsed_sections | sections
            )
            self._persist_collapsed_sections()
        if urls:
            self.collapsed_pr_groups = (
                self.collapsed_pr_groups - urls if on
                else self.collapsed_pr_groups | urls
            )
            self._persist_collapsed_pr_groups()
        if plain:
            self.expanded_groups = (
                self.expanded_groups | plain if on
                else self.expanded_groups - plain
            )
            self._persist_expanded_groups()

    def _toggle_group(self, gid):
        self._set_groups_expanded({gid}, not self._group_expanded(gid))
        self._rebuild_rows()

    def _toggle_expand(self):
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_GROUP_HEADER:
            if row.get("collapsible"):
                self._toggle_group(row["group_id"])
            return
        if row["kind"] == ROW_JOBGROUP_HEADER:
            self._toggle_group(row["group_id"])
            return
        if row["kind"] in JOB_ROW_KINDS:
            self._toggle_job_prs(row)
            return
        if row["kind"] == ROW_JOB_PR:
            self._set_job_prs_expanded(row["job_id"], False)
            return
        if row["kind"] != ROW_CHAIN_HEADER:
            return
        cname = row["name"]
        if cname in self.expanded_chains:
            self.expanded_chains.discard(cname)
        else:
            self.expanded_chains.add(cname)
        self._persist_expanded()
        self._rebuild_rows()

    def _collapse_chain(self, cname):
        """Collapse chain `cname` if expanded (no-op if already collapsed),
        then move the cursor to its header row."""
        if cname not in self.expanded_chains:
            return
        self.expanded_chains.discard(cname)
        self._persist_expanded()
        self._rebuild_rows()
        for i, r in enumerate(self.rows):
            if r["kind"] == ROW_CHAIN_HEADER and r["name"] == cname:
                self.cursor = i
                break
        self._clamp_scroll()

    def _collapse_chain_at_cursor(self):
        """←: collapse an expanded chain (never expands one). On a chain
        step, collapses its parent chain and jumps the cursor to the
        header row."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_QUEUED:
            self._select_by_id(row["after_primary"])
        elif row["kind"] == ROW_JOB_PR:
            self._set_job_prs_expanded(row["job_id"], False)
        elif row["kind"] in JOB_ROW_KINDS and row.get("prs_expanded"):
            self._set_job_prs_expanded(row["id"], False)
        elif row["kind"] == ROW_GROUP_HEADER:
            if row.get("collapsible"):
                self._collapse_section(row["group_id"])
        elif row["kind"] == ROW_CHAIN_HEADER:
            if row["name"] in self.expanded_chains:
                self._collapse_chain(row["name"])
            elif row.get("indent"):
                gid = self._group_id_at_cursor()
                if gid:
                    self._collapse_group(gid)
            else:
                self._collapse_enclosing_section()
        elif row["kind"] == ROW_CHAIN_STEP:
            for i in range(self.cursor - 1, -1, -1):
                if self.rows[i]["kind"] == ROW_CHAIN_HEADER:
                    self._collapse_chain(self.rows[i]["name"])
                    break
        elif row["kind"] == ROW_JOBGROUP_HEADER:
            if self._group_expanded(row["group_id"]):
                self._collapse_group(row["group_id"])
            elif row.get("indent"):
                self._collapse_group(self._enclosing_group_id(self.cursor))
            else:
                self._collapse_enclosing_section()
        elif row["kind"] == ROW_JOBGROUP_MEMBER:
            gid = self._group_id_at_cursor()
            if gid:
                self._collapse_group(gid)
        elif row["kind"] == ROW_JOB and not row.get("indent"):
            self._collapse_enclosing_section()

    def _collapse_enclosing_section(self):
        gid = self._section_id_at_cursor()
        if gid:
            self._collapse_section(gid)

    def _collapse_section(self, gid):
        """Collapse category/date/state section `gid` if expanded, then land
        on its header."""
        if not self._group_expanded(gid):
            return
        self._set_groups_expanded({gid}, False)
        self._rebuild_rows()
        for i, r in enumerate(self.rows):
            if r["kind"] == ROW_GROUP_HEADER and r.get("group_id") == gid:
                self.cursor = i
                break
        self._clamp_scroll()

    def _collapse_group(self, gid):
        """Collapse job group `gid` if expanded, then land on its header."""
        if not gid or not self._group_expanded(gid):
            return
        self._set_groups_expanded({gid}, False)
        self._rebuild_rows()
        for i, r in enumerate(self.rows):
            if r["kind"] == ROW_JOBGROUP_HEADER and r["group_id"] == gid:
                self.cursor = i
                break
        self._clamp_scroll()

    def _action_expand_all(self):
        """E: expand every visible chain and job group, or collapse them
        all if every one is already expanded (one key toggles both ways)."""
        chain_names = {
            row["name"] for row in self.rows
            if row["kind"] == ROW_CHAIN_HEADER
        }
        group_ids = {
            row["group_id"] for row in self.rows
            if row["kind"] == ROW_JOBGROUP_HEADER
            or (row["kind"] == ROW_GROUP_HEADER and row.get("collapsible"))
        }
        if not chain_names and not group_ids:
            self.flash_msg = "No chains or groups to expand"
            return
        total = len(chain_names) + len(group_ids)
        if (chain_names <= self.expanded_chains
                and all(self._group_expanded(g) for g in group_ids)):
            self.expanded_chains -= chain_names
            self._set_groups_expanded(group_ids, False)
            self.flash_msg = f"Collapsed {total} chain(s)/group(s)"
        else:
            self.expanded_chains |= chain_names
            self._set_groups_expanded(group_ids, True)
            self.flash_msg = f"Expanded {total} chain(s)/group(s)"
        self._persist_expanded()
        self._rebuild_rows()

    def _enter_job(self):
        """Enter/→: open the job in Claude, exactly like `claude agents`.

        Chain, group and section headers toggle expansion; job rows hand
        off to the sb-agents-attach supervisor (`claude attach` with
        left-arrow bounce-back to this dashboard).
        """
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if is_pending_id(row["id"]):
            self.flash_msg = PENDING_ROW_MSG
            return
        if row["kind"] in (ROW_CHAIN_HEADER, ROW_JOBGROUP_HEADER, ROW_GROUP_HEADER):
            self._toggle_expand()
        elif row["kind"] in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
            self._open_in_claude(row)
        elif row["kind"] == ROW_JOB_PR:
            self._open_job_pr(row)
        elif row["kind"] == ROW_QUEUED:
            self._action_launch_queued_now(row)

    def _action_launch_queued_now(self, row):
        """Enter on a queued row: start it without waiting for its parent."""
        if not self._confirm(
            "Launch the queued job now, without waiting?", [row["name"]]
        ):
            return
        qid = row["qid"]
        claimed = _helper.claim_queue_entry(self.jobs_dir, qid)
        if claimed is None:
            self.reload()
            self.flash_msg = "Already launched or removed"
            return
        try:
            jid, err = _helper.launch_queued(
                claimed, self.jobs_dir, self.sidecar_path
            )
        except Exception as exc:
            jid, err = "", f"launch error: {exc}"[:200]
        if err:
            _helper.enqueue(self.jobs_dir, {**claimed, "error": err})
            self.reload()
            self._select_by_id(row["id"])
            self.flash_msg = f"Launch failed: {err[:70]}"
            return
        _helper.settle_queue_dependents(self.jobs_dir, qid, jid)
        self.selected.clear()
        self.reload(force_devin=True)
        if jid:
            self._select_by_id(jid)
        self.flash_msg = f"Launched: {row['name']}"

    def _remove_queued(self, row):
        if not self._confirm(
            "Remove the queued job? (it will not run)", [row["name"]]
        ):
            return
        _helper.remove_queue_entry(self.jobs_dir, row["qid"])
        self.reload()
        self._select_by_id(row["after_primary"])
        self.flash_msg = f"Removed queued job: {row['name']}"

    def _view_queued_prompt(self, row):
        sections = [
            ("Queued prompt", row["prompt"]),
            ("Runs after", ", ".join(row["after"])
             + (" (job not found)" if row.get("orphan") else "")),
        ]
        mtext = _queued_model_text(row)
        if mtext:
            sections.append(("Model", mtext))
        self._show_text_modal(f" Queued — {row['qid']}", sections)

    def _queued_after_label(self, ids):
        return ids[0][:8] if len(ids) == 1 else f"{len(ids)} jobs"

    def _queued_reload_to(self, rid):
        self.selected.clear()
        self.reload()
        self._select_by_id(rid)

    def _queued_row(self):
        row = self.rows[self.cursor] if self.rows else None
        if row and row.get("kind") == ROW_QUEUED:
            return row
        self.flash_msg = "Move to a queued row first"
        return None

    def _pause_queued_rows(self, rows):
        """p: pause every row when any is running, else resume them all."""
        pause = any(not r["paused"] for r in rows)
        n = _helper.set_queue_paused(self.jobs_dir, [r["qid"] for r in rows], pause)
        keep = self.rows[self.cursor]["id"]
        self._queued_reload_to(keep)
        self.flash_msg = f"{'Paused' if pause else 'Resumed'} {n}"

    def _action_pin(self):
        queued = [
            r for r in self.rows
            if r["kind"] == ROW_QUEUED and r["id"] in self.selected
        ]
        if queued and len(queued) == len(self.selected):
            self._pause_queued_rows(queued)
            return
        if (not self.selected and self.rows
                and self.rows[self.cursor]["kind"] == ROW_QUEUED):
            self._pause_queued_rows([self.rows[self.cursor]])
            return
        self._action_pin_jobs()
        if queued:
            self.flash_msg += " (queued rows skipped — pause them separately)"

    def _queued_move(self, qid, delta):
        if _helper.move_queue_entry(self.jobs_dir, qid, delta):
            self.flash_msg = "Moved up" if delta < 0 else "Moved down"
            return True
        self.flash_msg = (
            "Already first in the queue" if delta < 0
            else "Already last in the queue"
        )
        return False

    def _queued_rename(self, qid, current):
        new_name = self._input_prompt("Rename queued job", initial=current)
        if not new_name or not new_name.strip():
            return False
        cat, name = split_category(new_name.strip())
        _helper.update_queue_entry(self.jobs_dir, qid, name=name, category=cat or "")
        self.flash_msg = f"Renamed → {new_name.strip()[:50]}"
        return True

    def _queued_edit_prompt(self, entry):
        # Seed the Ctrl-O override from the entry so the edit keeps (or
        # changes) the model/effort it was queued with.
        self._job_backend = entry.get("backend") or "claude"
        self._job_model_override = entry.get("model") or ""
        self._job_effort_override = entry.get("effort") or ""
        tag = _queued_model_text(
            {"model": self._job_model_override, "effort": self._job_effort_override}
        )
        prompt = self._edit_text(
            "Edit queued prompt" + (f" [{tag}]" if tag else ""),
            multiline=True, required=True,
            confirm_cancel=True, complete_slash=True, allow_images=True,
            initial=entry["prompt"], hint=self.JOB_EDITOR_HINT,
        )
        if prompt is None:
            return False
        cat, _ = split_category(name_from_prompt(prompt))
        final, _images = prompt_with_attachments(
            strip_category_prefix(prompt) if cat else prompt
        )
        fields = {
            "prompt": final,
            "model": self._job_model_override,
            "effort": self._job_effort_override,
        }
        if cat:
            fields["category"] = cat
        _helper.update_queue_entry(self.jobs_dir, entry["id"], **fields)
        self.flash_msg = "Updated queued prompt (name unchanged — Ctrl-R renames)"
        return True

    def _queued_toggle_backend(self, entry):
        backend = "claude" if entry.get("backend") == "devin" else "devin"
        if backend == "devin" and shutil.which(DEVIN_BIN) is None:
            self.flash_msg = "devin CLI not found"
            return False
        # Model ids and effort levels differ per backend: drop the override.
        _helper.update_queue_entry(
            self.jobs_dir, entry["id"], backend=backend, model="", effort=""
        )
        self.flash_msg = f"Will run as a {backend} job (model reset to default)"
        return True

    def _action_queued_backend(self):
        row = self._queued_row()
        entry = row and self._queued_entry(row["qid"])
        if entry and self._queued_toggle_backend(entry):
            self._queued_reload_to(row["id"])

    def _queued_entry(self, qid):
        return next(
            (e for e in _helper.read_queue(self.jobs_dir) if e["id"] == qid), None
        )

    def _queued_root_id(self, rid, queue=None):
        """The real job a queued id ultimately waits behind; a non-queued id
        comes back unchanged, a broken chain gives None."""
        if not rid.startswith(_helper.QUEUE_PREFIX):
            return rid
        by_id = {e["id"]: e for e in (self.queue if queue is None else queue)}
        entry = by_id.get(rid[len(_helper.QUEUE_PREFIX):])
        return _helper.queue_root_job(entry, by_id) if entry else None

    def _chain_root_id(self, row):
        """The real job a queued row ultimately waits behind."""
        return self._queued_root_id(row["id"], _helper.read_queue(self.jobs_dir))

    QUEUE_EDITOR_FOOTER = (
        " ↑/↓=move  </>=reorder  Tab/}=nest  S-Tab/{=un-nest  n/a=+Claude  Ctrl-Alt-A=+Devin  "
        "r=rename  e=prompt  b=backend  p=pause  x=remove  Enter=launch  Esc=close"
    )

    def _action_queue_editor(self):
        """C: full-screen tree of the job under the cursor and everything
        queued behind it, with every queue edit available in place."""
        row = self.rows[self.cursor] if self.rows else None
        if not row or row.get("kind") not in JOB_ROW_KINDS + (ROW_QUEUED,):
            self.flash_msg = "Move to a job row first"
            return
        origin = row["id"]
        root = origin if row["kind"] != ROW_QUEUED else self._chain_root_id(row)
        if root is None:
            self.flash_msg = "Parent job not found"
            return
        root_row = next((r for r in self.rows if r["id"] == root), None)
        label = root_row["name"] if root_row else root[:8]
        state = root_row["state"] if root_row else ""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        sel_id, idx = origin, 0
        self._disable_mouse()
        try:
            while True:
                nodes = chain_tree_nodes(
                    root, label, state, _helper.read_queue(self.jobs_dir)
                )
                ids = [n["id"] for n in nodes]
                idx = ids.index(sel_id) if sel_id in ids else min(idx, len(nodes) - 1)
                sel_id = nodes[idx]["id"]
                node = nodes[idx]
                h, w = self.scr.getmaxyx()
                self.scr.erase()
                self._safe_addstr(0, 0, f" Queue — {fit_cells(label, 60)}", curses.A_BOLD)
                self._safe_addstr(1, 0, "─" * max(0, w - 1), curses.A_DIM)
                for i, n in enumerate(nodes[:max(0, h - 4)]):
                    text = chain_node_line(n)
                    attr = curses.A_REVERSE if i == idx else 0
                    self._safe_addstr(2 + i, 0, fit_cells(text, w - 1), attr)
                if self.flash_msg:
                    self._safe_addstr(h - 2, 0, fit_cells(self.flash_msg, w - 1), dim)
                self._safe_addstr(h - 1, 0, fit_cells(self.QUEUE_EDITOR_FOOTER, w - 1), dim)
                self.scr.refresh()
                ch = self._getch()
                if ch == -1:
                    continue
                if ch == 27:
                    seq = self._read_escape_seq()
                    if seq == "":
                        return
                    if self.decode_ctrl_alt_key(seq) == 1:
                        ch = KEY_QUEUE_DEVIN
                    else:
                        ch = self.decode_escape_key(seq) or ch
                self.flash_msg = ""
                if (nav := menu_nav(ch, idx, len(nodes), max(1, h - 4), vi=True)) is not None:
                    idx = nav
                    sel_id = nodes[idx]["id"]
                elif ch == ord("q"):
                    return
                elif ch in (ord("a"), ord("n"), KEY_QUEUE_DEVIN):
                    # Devin sits on a chord, not a bare letter, so a stray
                    # keypress can't launch a Devin session.
                    sel_id = self._queue_editor_add(node, ch == KEY_QUEUE_DEVIN) or sel_id
                elif node["kind"] == "root":
                    self.flash_msg = "Select a queued step first"
                else:
                    sel_id = self._queue_editor_key(ch, node, sel_id)
        finally:
            self._enable_mouse()
            self.reload()
            exists = any(r["id"] == origin for r in self.rows)
            self._select_by_id(origin if exists else root)

    def _queue_editor_add(self, node, devin):
        """Queue a new step after `node`; returns its node id (or None)."""
        if devin and shutil.which(DEVIN_BIN) is None:
            self.flash_msg = "devin CLI not found"
            return None
        before = {e["id"] for e in _helper.read_queue(self.jobs_dir)}
        self._edit_and_launch(
            "Queue after this step — prompt",
            backend="devin" if devin else "claude", after=[node["id"]],
        )
        added = [
            e for e in _helper.read_queue(self.jobs_dir) if e["id"] not in before
        ]
        return f"queued:{added[-1]['id']}" if added else None

    def _queue_editor_key(self, ch, node, sel_id):
        """One key on a queued node of the queue editor; returns the node id
        the cursor should stay on."""
        qid = node["qid"]
        entry = self._queued_entry(qid)
        if entry is None:
            return sel_id
        if ch == ord("<"):
            self._queued_move(qid, -1)
        elif ch == ord(">"):
            self._queued_move(qid, 1)
        elif ch == ord("r"):
            self._queued_rename(qid, node["label"])
        elif ch in (ord("e"), ord("i")):
            self._queued_edit_prompt(entry)
        elif ch == ord("b"):
            self._queued_toggle_backend(entry)
        elif ch == ord("p"):
            _helper.set_queue_paused(self.jobs_dir, [qid], not entry.get("paused"))
        elif ch == ord("x"):
            self._remove_queued(self._queued_stub(node))
        elif ch in (10, curses.KEY_ENTER, ord("l")):
            self._action_launch_queued_now(self._queued_stub(node))
        return sel_id

    @staticmethod
    def _queued_stub(node):
        return {
            "qid": node["qid"], "id": node["id"], "name": node["label"],
            "after_primary": node["after"][0],
        }

    def _open_job_pr(self, row):
        if open_urls([row["url"]]):
            self.flash_msg = f"Opened {row['name']} in browser"
        else:
            self.flash_msg = f"Could not open {row['name']}"

    def _peek_job(self):
        """v: quick in-dash transcript peek (no Claude launch)."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if is_pending_id(row["id"]):
            self.flash_msg = PENDING_ROW_MSG
            return
        if row["kind"] in (ROW_CHAIN_HEADER, ROW_JOBGROUP_HEADER, ROW_GROUP_HEADER):
            self._toggle_expand()
        elif row["kind"] in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
            self._view_thread(row)
        elif row["kind"] == ROW_QUEUED:
            self._view_queued_prompt(row)
        elif row["kind"] == ROW_JOB_PR:
            self._action_pr_diff()

    def _view_thread(self, row):
        """
        In-process transcript viewer: ←/h/q/Esc back, i = interactive.
        Polls the transcript file (~1s) so working jobs stream in live;
        with the view pinned at the end, new turns appear as they land.
        """
        session_id = row.get("session_id", "")
        if row.get("backend") == "devin":
            find_transcript_fn, parse_fn = (
                find_devin_transcript, parse_devin_transcript
            )
        else:
            find_transcript_fn, parse_fn = find_transcript, parse_transcript
        path = find_transcript_fn(session_id)
        segments = parse_fn(path) if path else []
        stamp = _file_stamp(path)
        lines, wrapped_w = [], -1
        scroll, follow_end = 0, True
        ticks = 0

        while True:
            ticks += 1
            if ticks % 10 == 0:  # ~1s at the 100ms getch timeout
                new_path = path or find_transcript_fn(session_id)
                new_stamp = _file_stamp(new_path)
                if new_path != path or new_stamp != stamp:
                    path, stamp = new_path, new_stamp
                    segments = parse_fn(path) if path else []
                    wrapped_w = -1

            h, w = self.scr.getmaxyx()
            if w != wrapped_w:
                lines = wrap_transcript(segments, w)
                wrapped_w = w
            avail = max(1, h - 3)
            max_scroll = max(0, len(lines) - avail)
            if follow_end:
                scroll = max_scroll
            scroll = min(max(0, scroll), max_scroll)
            self._draw_thread(row, lines, scroll, h, w)

            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == -1:
                    continue
            if ch in (curses.KEY_LEFT, ord("h"), ord("q"), 27):
                return
            elif ch in (curses.KEY_DOWN, ord("j")):
                scroll += 1
                follow_end = scroll >= max_scroll
            elif ch in (curses.KEY_UP, ord("k")):
                scroll -= 1
                follow_end = False
            elif ch == curses.KEY_MOUSE:
                try:
                    _, _, _, _, bstate = curses.getmouse()
                except curses.error:
                    continue
                if bstate & curses.BUTTON4_PRESSED:
                    scroll -= 3
                    follow_end = False
                elif self._is_wheel_down(bstate):
                    scroll += 3
                    follow_end = scroll >= max_scroll
            elif ch == curses.KEY_SF:
                scroll += JUMP_ROWS
                follow_end = scroll >= max_scroll
            elif ch == curses.KEY_SR:
                scroll -= JUMP_ROWS
                follow_end = False
            elif ch == curses.KEY_NPAGE:
                scroll += avail
                follow_end = scroll >= max_scroll
            elif ch == curses.KEY_PPAGE:
                scroll -= avail
                follow_end = False
            elif ch in (curses.KEY_HOME, ord("g")):
                scroll, follow_end = 0, False
            elif ch in (curses.KEY_END, ord("G")):
                follow_end = True
            elif ch in (ord("i"), 10, curses.KEY_ENTER):
                self._open_in_claude(row)
                if self.handoff_exit:
                    return
                path = path or find_transcript_fn(session_id)
                stamp = _file_stamp(path)
                segments = parse_fn(path) if path else []
                wrapped_w = -1

    def _draw_thread(self, row, lines, scroll, h, w):
        self.scr.erase()
        state = row.get("state", "?")
        title = f" {row['name'][:w - 20]}"
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        self._safe_addstr(
            0, min(w - 10, len(title) + 2), f"[{state}]",
            curses.color_pair(STATE_COLORS.get(state, C_DIM))
        )
        self._safe_addstr(1, 0, "─" * (w - 1), curses.A_DIM)

        style_attr = {
            "user_hdr": curses.color_pair(C_CYAN) | curses.A_BOLD,
            "asst_hdr": curses.color_pair(C_GREEN) | curses.A_BOLD,
            "tool": curses.color_pair(C_DIM) | curses.A_DIM,
            "body": 0,
        }
        avail = max(1, h - 3)
        if not lines:
            empty = [
                "(no conversation recorded yet)",
                "",
                "The session hasn't written any turns to its transcript.",
                "Working jobs stream in here as output lands (checked ~1s).",
                "Press i to attach interactively, or ←/h/q to go back.",
            ]
            for i, text in enumerate(empty):
                self._safe_addstr(
                    3 + i, 2, text,
                    curses.color_pair(C_DIM) | curses.A_DIM
                )
        for i in range(avail):
            li = scroll + i
            if li >= len(lines):
                break
            text, style = lines[li]
            self._safe_addstr(2 + i, 0, text, style_attr.get(style, 0))

        foot = (
            " ←/h/q=back  j/k/wheel=scroll  PgUp/PgDn  g/G=top/end  "
            "i/Enter=open claude"
        )
        self._safe_addstr(
            h - 1, 0, foot[:w],
            curses.color_pair(C_DIM) | curses.A_DIM
        )
        self.scr.refresh()

    def _open_in_claude(self, row):
        """Open the job with `claude attach` under the bounce supervisor.

        The supervisor (scripts/sb-agents-attach.py) runs the real
        `claude attach <job>` thread view — identical to opening the job
        from `claude agents` — and intercepts the left-arrow navigation to
        Claude's built-in agents view, exiting instead. The bash wrapper
        loop then re-launches this dashboard, so ← lands the user back
        here. Any other exit (Ctrl+Z, Ctrl+D, /exit) returns here too.

        Devin rows run in tmux under the same supervisor: ← at an empty
        idle prompt quits Devin (Ctrl-D); mid-turn it detaches and Devin
        keeps running in tmux. Both return here. Ctrl-S in a Devin job
        stashes the prompt text (on an empty prompt it restores it); the
        supervisor emulates it, Devin has no such action.
        """
        jid = row.get("id", "")
        if row.get("paused") and row.get("pid"):
            self._resume_rows([row])
        self._keylog(f"open: id={jid!r} backend={row.get('backend')} resume_file={bool(self.resume_file)}")
        if not jid or jid.startswith(("chain:", "group:", "jobgroup:")):
            return
        run_cwd = row.get("cwd", "")
        if not (run_cwd and os.path.isdir(run_cwd)):
            run_cwd = os.getcwd()

        if row.get("backend") == "devin":
            self._handoff_or_run(devin_resume_cmd(jid, run_cwd), jid)
            return

        if self.resume_file:
            write_handoff(self.resume_file, jid, run_cwd)
            self.handoff_exit = True
            return

        # Fallback when no resume file (e.g. standalone testing).
        self._run_foreground(attach_handoff_cmd(jid, run_cwd), jid)

    def _handoff_or_run(self, cmd, select_token):
        """Run `cmd` via the wrapper's resume file, else in the foreground."""
        if self.resume_file:
            with open(self.resume_file, "w") as f:
                f.write(cmd + "\n")
                f.write(select_token + "\n")
            self.handoff_exit = True
            return
        self._run_foreground(cmd, select_token)

    @contextlib.contextmanager
    def _terminal_released(self):
        """Hand the tty to a foreground child, then restore curses state."""
        self._disable_mouse()
        curses.def_prog_mode()
        curses.endwin()
        try:
            yield
        finally:
            curses.reset_prog_mode()
            self.scr.keypad(True)
            curses.curs_set(0)
            self.scr.timeout(100)
            self._enable_mouse()
            self._enable_bracketed_paste()

    def _run_foreground(self, cmd, select_token):
        """Suspend curses, run a shell command, then reload and re-select."""
        with self._terminal_released():
            try:
                subprocess.run(cmd, shell=True)
            except (subprocess.SubprocessError, FileNotFoundError):
                pass
        self.reload(force_devin=True)
        self._select_by_id(select_token)

    # ── Drawing ────────────────────────────────────────────────────────

    def _draw_view_block(self, w, sort_name, group_name):
        rule = list("─" * min(w, 84))
        items = []
        x = 1
        for i, (prefix, value, action) in enumerate((
            ("sort: ", sort_name, "_action_pick_sort_mode"),
            ("group: ", group_name, "_action_pick_group_mode"),
        )):
            inner = len(prefix) + len(value) + 2
            self._safe_addstr(VIEW_TOP_Y, x, "╭" + "─" * inner + "╮", curses.A_DIM)
            self._safe_addstr(VIEW_Y, x, "│", curses.A_DIM)
            self._safe_addstr(VIEW_Y, x + inner + 1, "│", curses.A_DIM)
            if self._view_focus == i:
                self._safe_addstr(
                    VIEW_Y, x + 1, f" {prefix}{value} ",
                    curses.A_REVERSE | curses.A_BOLD,
                )
            else:
                self._safe_addstr(VIEW_Y, x + 1, " " + prefix, curses.color_pair(C_DIM) | curses.A_DIM)
                self._safe_addstr(VIEW_Y, x + 1 + 1 + len(prefix), value + " ", 0)
            if x + inner + 2 <= len(rule):
                rule[x:x + inner + 2] = "┴" + "─" * inner + "┴"
            items.append((x, x + inner + 2, action))
            x += inner + 3
        self._safe_addstr(TABLE_TOP_Y, 0, "".join(rule), curses.A_DIM)
        self._view_items = tuple(items)

    def draw(self, flush=True):
        self.scr.erase()
        h, w = self.scr.getmaxyx()
        self._tab_spans = []
        self._awake_span = None
        self._view_items = ()
        lay = self._layout()
        if h < lay.rows_y + 2 or w < 40:
            self._safe_addstr(0, 0, f"Terminal too small — need 40×{lay.rows_y + 2}")
            if flush:
                self.scr.refresh()
            return

        sort_name = SORT_MODES[self.sort_idx]
        group_name = GROUP_MODES[self.group_idx]
        vis = len(self.rows)
        if self.tab == TAB_JIRA and not self.zombie_mode and self.jira_board:
            vis = self.jira_board["total"]
        sel = len(self.selected)

        # Title row: no app name; the counts (and the tab row below) say
        # where we are. Zombie mode keeps a short label since it has no tabs.
        if self.zombie_mode:
            title = " zombies"
            counts = f" {vis} idle/blocked/stale job(s)"
        else:
            title = ""
            if self.tab == TAB_PRS:
                counts = (
                    f" {len(self.prs['mine'])} mine  "
                    f"{len(self.prs['assigned'])} assigned  "
                    f"{len(self.prs['review'])} to review  "
                    f"{len(self.prs['involves'])} wider"
                )
            elif self.tab == TAB_JIRA:
                counts = self._jira_title_counts()
            elif self.tab == TAB_DOCKER:
                counts = self._docker_title_counts()
            else:
                counts = f" {vis}/{self.total_jobs} jobs · {self._scope_label()}"
        if sel:
            counts += f"  [{sel} selected]"
        base_line = "─" * w
        active_base = []
        if title:
            self._safe_addstr(TABS_Y, 0, title, curses.A_BOLD)
        x = len(title)
        if not self.zombie_mode:
            x = 1
            for name, label in (
                (TAB_JOBS, "1:Jobs"), (TAB_PRS, "2:PRs"), (TAB_JIRA, "3:Jira"),
                (TAB_DOCKER, "4:Docker"),
            ):
                inner = len(label) + 2
                active = name == self.tab
                attr = curses.A_BOLD if active else curses.A_DIM
                self._safe_addstr(TABS_TOP_Y, x, "╭" + "─" * inner + "╮", attr)
                if (self._tab_focus is not None
                        and TABS[self._tab_focus] == name):
                    self._safe_addstr(TABS_Y, x, "│", attr)
                    self._safe_addstr(TABS_Y, x + inner + 1, "│", attr)
                    self._safe_addstr(
                        TABS_Y, x + 1, f" {label} ",
                        curses.A_REVERSE | curses.A_BOLD,
                    )
                else:
                    self._safe_addstr(TABS_Y, x, f"│ {label} │", attr)
                if active:
                    active_base.append((x, "╯" + " " * inner + "╰"))
                else:
                    base_line = (
                        base_line[:x] + "┴" + "─" * inner + "┴"
                        + base_line[x + inner + 2:]
                    )
                self._tab_spans.append((x, x + inner + 2, name))
                x += inner + 3
            x -= 1
        counts_x = x + 1 if not self.zombie_mode else 1
        counts_text = counts + " "
        self._safe_addstr(TABS_BASE_Y, 0, base_line, curses.A_DIM)
        for bx, seg in active_base:
            self._safe_addstr(TABS_BASE_Y, bx, seg, curses.A_BOLD)
        self._safe_addstr(
            TABS_BASE_Y, counts_x, counts_text, curses.color_pair(C_DIM)
        )
        # Digital 24-hour clock, top right (row 0 is empty right of the tab tops).
        clock = format_clock()
        clock_x = w - 1 - len(clock)
        if clock_x > x + 2:
            self._safe_addstr(TABS_TOP_Y, clock_x, clock, curses.A_BOLD)
            self._draw_awake_button(clock_x, x)
        if self._awake_focus and not self._awake_span:
            self._awake_focus = False  # button hidden (narrow): drop its focus
        ram_text = _get_system_ram()
        ram_on_tabs_row = self.tab == TAB_JOBS and not self.zombie_mode
        if ram_text and not ram_on_tabs_row:
            ram_full = f" {ram_text} "
            rx = w - 1 - len(ram_full)
            if rx > counts_x + len(counts_text):
                self._safe_addstr(TABS_BASE_Y, rx, ram_full, dark_attr())
        # ── Sort / group / auto — on the tabs row, right side ─────────
        self._jira_sort_span = None
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        if self.zombie_mode:
            opts = "  (oldest first)"
        elif self.tab == TAB_PRS:
            if self._prs_fetch_in_flight():
                opts = "  fetching…"
                if self.prs_data_at:
                    opts += f" (cached {pr_age(self.prs_data_at)} ago)"
            elif self.prs_fetched_at is not None:
                ago = int(time.monotonic() - self.prs_fetched_at)
                opts = f"  fetched {ago}s ago"
            elif self.prs_data_at:
                opts = f"  cached {pr_age(self.prs_data_at)} ago"
            else:
                opts = "  not fetched"
        elif self.tab == TAB_JIRA:
            opts = self._jira_title_opts()
        elif self.tab == TAB_DOCKER:
            opts = self._docker_title_opts()
        else:
            opts = ""
        ram_seg = f"  {ram_text}" if ram_text and ram_on_tabs_row else ""
        if self.tab == TAB_PRS:
            every = pr_refresh_secs()
        elif self.tab == TAB_JIRA:
            every = _jira.jira_refresh_secs()
        elif self.tab == TAB_DOCKER:
            every = _docker.docker_refresh_secs()
        else:
            every = auto_refresh_secs()
        backing_off = self.tab == TAB_JIRA and (
            self._jira_backoff_secs() > 0 or self._jira_auth_blocked()
        )
        if every and not backing_off:
            opts += f"  auto:{every:g}s"
        # Draw on the tabs row, after the tab labels
        opts_x = x
        if ram_seg:
            self._safe_addstr(TABS_Y, opts_x, ram_seg, dark_attr())
            opts_x += display_width(ram_seg)
        self._safe_addstr(TABS_Y, opts_x, opts, dim)
        if self.tab == TAB_JIRA and self._jira_cache_is_stale():
            start = opts.find("cached ")
            end = opts.find(" ago", start) + 4
            self._safe_addstr(
                TABS_Y, opts_x + display_width(opts[:start]), opts[start:end],
                self._jira_tone_styles()["sync.warn"],
            )
        if self.tab == TAB_JIRA and not self.zombie_mode:
            self._jira_sort_span = (opts_x, opts_x + len("  sort:" + self.jira_sort))
        self._docker_sort_span = None
        if self.tab == TAB_DOCKER and not self.zombie_mode:
            if self.docker_error:
                self._safe_addstr(TABS_Y, opts_x, opts, curses.color_pair(C_YELLOW))
            elif opts.startswith("  sort:"):
                self._docker_sort_span = (
                    opts_x, opts_x + len(f"  sort:{self.docker_sort}▲"),
                )

        # ── Models row: Claude model + effort + rate limits + Devin ────
        self._claude_model_span = None
        self._effort_span = None
        self._devin_model_span = None
        self._menu_span = None
        self._topbar_items = ()
        if self.tab == TAB_JOBS:
            rx = 1
            claude_model = _get_model()
            effort_segs = _get_effort()
            rate_segs = _get_rate_limits()
            model_segs = format_model(claude_model)
            topbar = []

            if model_segs or effort_segs or rate_segs:
                self._safe_addstr(MODELS_Y, rx, "Claude ", curses.color_pair(C_DIM))
                rx += len("Claude ")
                if model_segs:
                    m_x0 = rx
                    text, cp = model_segs[0]
                    attr = curses.color_pair(cp)
                    if cp != C_DIM:
                        attr |= curses.A_BOLD
                    self._safe_addstr(MODELS_Y, rx, text, attr)
                    rx += len(text)
                    self._claude_model_span = (m_x0, rx)
                    topbar.append((m_x0, rx, "_action_pick_claude_model"))
                    if effort_segs or rate_segs:
                        self._safe_addstr(MODELS_Y, rx, "  ", curses.color_pair(C_DIM))
                        rx += 2
                if effort_segs:
                    e_x0 = rx
                    text, cp = effort_segs[0]
                    attr = curses.color_pair(cp)
                    if cp != C_DIM:
                        attr |= curses.A_BOLD
                    self._safe_addstr(MODELS_Y, rx, text, attr)
                    rx += len(text)
                    self._effort_span = (e_x0, rx)
                    topbar.append((e_x0, rx, "_action_pick_effort"))
                    if rate_segs:
                        self._safe_addstr(MODELS_Y, rx, "  ", curses.color_pair(C_DIM))
                        rx += 2
                for text, cp in rate_segs:
                    attr = curses.color_pair(cp)
                    if cp != C_DIM:
                        attr |= curses.A_BOLD
                    self._safe_addstr(MODELS_Y, rx, text, attr)
                    rx += len(text)

            # Devin model — always shown (even when not set)
            devin_model = _get_devin_model()
            rx += 3
            self._safe_addstr(MODELS_Y, rx, "Devin ", curses.color_pair(C_DIM))
            rx += len("Devin ")
            d_x0 = rx
            if devin_model:
                d_name = model_display_name(devin_model)
                d_cp = model_color(devin_model)
            else:
                d_name = "not set"
                d_cp = C_DIM
            d_attr = curses.color_pair(d_cp)
            if d_cp != C_DIM:
                d_attr |= curses.A_BOLD
            else:
                d_attr |= curses.A_DIM
            self._safe_addstr(MODELS_Y, rx, d_name, d_attr)
            rx += len(d_name)
            self._devin_model_span = (d_x0, rx)
            topbar.append((d_x0, rx, "_action_pick_devin_model"))

            # ☰ button: global options, right edge of the row. Dropped when
            # the row has no room left for it.
            menu_label = self.MENU_LABEL
            mx0 = w - 1 - display_width(menu_label)
            if mx0 > rx + 2:
                self._safe_addstr(
                    MODELS_Y, mx0, menu_label, curses.A_REVERSE | curses.A_DIM
                )
                self._menu_span = (mx0, mx0 + display_width(menu_label))
                topbar.append((mx0, self._menu_span[1], "_global_menu"))

            self._topbar_items = tuple(topbar)

            # Topbar focus highlight
            tf = self._topbar_focus
            if tf is not None and 0 <= tf < len(topbar):
                x0, x1, _ = topbar[tf]
                try:
                    text = self.scr.instr(MODELS_Y, x0, x1 - x0).decode("utf-8", "replace")
                    self._safe_addstr(MODELS_Y, x0, text, curses.A_UNDERLINE | curses.A_BOLD)
                except curses.error:
                    pass

        # Search bar or flash message
        y = MSG_Y
        if self.searching:
            prompt = f" > {self.search}"
            self._safe_addstr(
                y, 0, prompt, curses.color_pair(C_GREEN)
            )
            filt_count = f"  {vis} match"
            self._safe_addstr(
                y, len(prompt), filt_count,
                curses.color_pair(C_DIM) | curses.A_DIM
            )
        elif self.search:
            prompt = f" filter: {self.search}"
            self._safe_addstr(
                y, 0, prompt, curses.color_pair(C_DIM)
            )
        elif self.flash_msg:
            self._safe_addstr(
                y, 0, f" {self.flash_msg}",
                curses.color_pair(C_YELLOW) | curses.A_BOLD
            )
        elif self.tab == TAB_JIRA and (
            self.jira is None or self.jira.client is None
        ):
            self._safe_addstr(y, 0, "")
        elif self.tab == TAB_JIRA and self.jira_error:
            self._safe_addstr(
                y, 0, f" {self.jira_error}", curses.color_pair(C_YELLOW)
            )
        elif self.tab == TAB_PRS and self.prs_error:
            self._safe_addstr(
                y, 0, f" gh error: {self.prs_error}  (r=retry)",
                curses.color_pair(C_YELLOW)
            )
        elif self.tab == TAB_DOCKER and self.docker_error:
            self._safe_addstr(
                y, 0, f" {self.docker_error}  (r=retry)", curses.color_pair(C_YELLOW)
            )
        elif self.tab == TAB_PRS and self.prs_slack_error:
            self._safe_addstr(
                y, 0, f" slack: {self.prs_slack_error}  (r=retry)",
                curses.color_pair(C_DIM)
            )
        else:
            self._safe_addstr(y, 0, "")

        if lay is JOBS_LAYOUT:
            self._draw_view_block(w, sort_name, group_name)

        if self.tab == TAB_JIRA and not self.zombie_mode:
            self._draw_jira(h, w)
        elif self.tab == TAB_DOCKER and not self.zombie_mode:
            self._draw_docker(h, w)
        else:
            # Column header — segment by segment so clicks map to columns and
            # the active sort column is highlighted.
            y = lay.header_y
            x = 0
            active_sort = SORT_MODES[self.sort_idx]
            if self.tab == TAB_PRS and not self.zombie_mode:
                self._safe_addstr(y, 0, PR_COLUMN_HEADER, curses.A_DIM)
            else:
                for label, key, _col_id in visible_segments(
                    self.hidden_columns, show_group=self._show_group_column()
                ):
                    if key == active_sort:
                        attr = curses.A_BOLD | curses.A_UNDERLINE
                    else:
                        attr = curses.A_DIM
                    self._safe_addstr(y, x, label, attr)
                    x += len(label)

            # Separator
            y = lay.sep_y
            self._safe_addstr(y, 0, "─" * min(w, 84), curses.A_DIM)

            # Rows
            avail = h - lay.rows_y - 1
            row_y = lay.rows_y
            ri = self.scroll
            bottom = lay.rows_y + avail
            while row_y < bottom and ri < len(self.rows):
                row = self.rows[ri]
                is_cursor = (ri == self.cursor)
                is_sel = row["id"] in self.selected
                name_x, lines = self._name_lines(row, w, is_cursor)
                lines = lines[:bottom - row_y]
                self._draw_row(
                    row_y, w, row, is_cursor, is_sel,
                    name_lines=lines, name_x=name_x,
                )
                row_y += max(1, len(lines))
                ri += 1

        # Footer
        foot_y = h - 1
        foot = self._footer_text(w)
        self._safe_addstr(
            foot_y, 0, foot[:w],
            curses.color_pair(C_DIM) | curses.A_DIM
        )

        if flush:
            self.scr.refresh()

    def _footer_text(self, w):
        if self.searching:
            foot = (
                " Type to filter  "
                "Bksp=delete  Esc=clear  Enter=keep"
            )
        elif self.zombie_mode:
            foot = (
                " ↑/↓=nav  Space=sel  Enter/→/click=open  v=peek  w=full name  "
                "K=stop  x=delete  r=refresh  Esc/z/q=back"
            )
        elif self.tab == TAB_JIRA:
            foot = _jira.footer_hints_text(JIRA_EMPTY_FOOTER_HINTS[self._jira_state()], w)
        elif self.tab == TAB_DOCKER:
            foot = (
                " 1-4=tabs  .=actions  ↑/↓=nav  Spc=sel  Enter/l=logs  i=info  "
                "R=restart  x=stop/start  t=pin  s=sort  y=copy  /=filter  "
                "r=refresh  ?=help  q=quit"
            )
        elif self.tab == TAB_PRS:
            foot = (
                " 1/2=tabs  .=actions  ↑/↓=nav  Spc=sel  Enter/o=open  v=thread  "
                "!/c/t/±=tier  O=to-review  R=review  n=fix  "
                "y=copy  e/E=jobs  L=link  /=filter  r=fetch  ?=help  q=quit"
            )
        elif (
            self.rows and self.cursor < len(self.rows)
            and self.rows[self.cursor]["kind"] == ROW_JOB_PR
        ):
            foot = (
                " ↑/↓=nav  Enter/click=open PR  d/v=diff  R=review  F=fix  J=PRs tab  L=unlink  "
                "←=collapse  .=actions  ?=help  q=quit"
            )
        else:
            foot = (
                " 1/2=tabs  .=actions  /=search  s=sort  g=group  e/E=expand  w=full name  n/^n=new job  N/^⌥n=devin  "
                "!/c/t/±=tier  G/^g=group  L=link PR  P=open PRs  R=review  F=fix  K=stop  "
                "x=delete  r=refresh  *=scope  ?=help  q=quit"
            )
        return foot

    def _draw_row(self, y, w, row, is_cursor, is_sel,
                  name_lines=None, name_x=None):
        kind = row["kind"]

        if kind == ROW_SEPARATOR:
            self._safe_addstr(y, 2, "─" * min(w - 4, 80), curses.A_DIM)
            return

        if kind == ROW_PR_SECTION:
            self._safe_addstr(
                y, 0, f"   {row['name']}"[:w],
                curses.color_pair(C_MAGENTA) | curses.A_BOLD,
            )
            return

        if kind == ROW_JOB_PR:
            name_x, _ = self._name_geometry(row, w)
            spans = job_pr_button_spans(row, w, name_x)
            reserve = (w - spans[0][0]) if spans else 0
            prefix, label, title = job_pr_row_parts(row, w, name_x, reserve)
            base = curses.A_REVERSE if is_cursor else 0
            suggested = curses.A_DIM if row.get("source") == "jira" else 0
            x = 0
            for text, attr in (
                (prefix, base | curses.A_DIM),
                (label, base | curses.color_pair(C_MAGENTA) | suggested),
                (title, base | curses.A_DIM),
            ):
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            for (x0, _, _), (text, _) in zip(spans, JOB_PR_BUTTONS):
                self._safe_addstr(
                    y, x0, f"[{text}]",
                    base | curses.color_pair(C_CYAN) | curses.A_BOLD,
                )
            return

        if kind == ROW_QUEUED:
            prefix, state_text, label, tail = queued_row_parts(row, w)
            base = curses.A_REVERSE if is_cursor else 0
            x = 0
            for text, attr in (
                (prefix, base | curses.A_DIM),
                (state_text, base | curses.color_pair(STATE_COLORS[row["state"]])),
                (label, base),
                (tail, base | curses.A_DIM),
            ):
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            return

        if kind == ROW_PR_JOB:
            prefix, state_text, rest = pr_job_row_parts(row, w)
            base = curses.A_REVERSE if is_cursor else 0
            state_cp = STATE_COLORS.get(row["state"], C_DEFAULT)
            suggested = curses.A_DIM if row.get("source") == "jira" else 0
            x = 0
            for text, attr in (
                (prefix, base | curses.A_DIM),
                (state_text, base | curses.color_pair(state_cp) | suggested),
                (rest, base | suggested),
            ):
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            return

        if kind == ROW_PR:
            parts = pr_row_parts(row, w, selected=is_sel)
            base = curses.A_REVERSE if is_cursor else 0
            if row.get("is_issue"):
                state_cp = C_CYAN
            else:
                state_cp = C_YELLOW if row.get("is_draft") else C_GREEN
            checks_attr = {
                "ok": curses.color_pair(C_GREEN),
                "bad": curses.color_pair(C_RED),
                "pending": curses.color_pair(C_YELLOW),
                "none": curses.A_DIM,
            }.get(pr_checks_tone(row), 0)
            attrs = (
                base | curses.A_DIM, base | curses.color_pair(state_cp),
                base | checks_attr,
                base, base, base | curses.A_DIM, base, base,
            )
            x = 0
            for text, attr in zip(parts, attrs):
                self._safe_addstr(y, x, text, attr)
                x += display_width(text)
            if row.get("slack_permalink") and parts[-1].startswith("💬"):
                self._safe_addstr(
                    y, x - display_width(parts[-1]), "💬",
                    base | curses.color_pair(C_CYAN) | curses.A_BOLD,
                )
            diff_span = pr_diff_button_span(row, w, selected=is_sel)
            if diff_span:
                self._safe_addstr(
                    y, diff_span[0], PR_DIFF_GLYPH,
                    base | curses.color_pair(C_CYAN) | curses.A_BOLD,
                )
            return

        if kind == ROW_GROUP_HEADER:
            # Category group headers take the category's own colour (e.g.
            # AIW → blue); other groupings (date/state) stay magenta.
            attr = category_attr(row.get("name", ""))
            if attr is None:
                attr = curses.color_pair(C_MAGENTA) | curses.A_BOLD
            lead = ("   " if "icon" not in self.hidden_columns else "") + (
                "   " if "done" not in self.hidden_columns else ""
            )
            name = _group_header_name(row)
            if row.get("collapsible") and not row.get("expanded"):
                attr &= ~curses.A_BOLD
            if is_cursor:
                attr |= curses.A_REVERSE
            self._safe_addstr(y, 0, f"{lead}  {name}"[:w], attr)
            return

        if kind == ROW_CHAIN_HEADER:
            expanded = row.get("expanded")
            arrow = "▾" if expanded else "▸"
            sel_mark = "●" if is_sel else " "
            icon_part = icon_cell_for_row(row) if "icon" not in self.hidden_columns else ""
            nest = "    " * (row.get("indent") or 0)
            prefix = f"{done_cell(row, self.hidden_columns)}{icon_part}{nest}{tier_glyph(row, self.hidden_columns)} {sel_mark}"
            glyph = f"{arrow} {CHAIN_HEADER_GLYPH} "
            text = _chain_header_text(row)
            attr = curses.A_BOLD if expanded else curses.A_DIM
            if is_cursor:
                attr |= curses.A_REVERSE
            # Name stays full-strength: dim cyan is unreadable off-cursor;
            # arrow already shows collapsed state.
            text_attr = (
                (curses.A_BOLD if expanded else 0)
                | (curses.A_REVERSE if is_cursor else 0)
            )
            glyph_attr = text_attr | (category_attr("C") or curses.color_pair(C_CYAN))
            self._safe_addstr(y, 0, prefix, attr)
            self._safe_addstr(y, display_width(prefix), glyph, glyph_attr)
            x = display_width(prefix) + display_width(glyph)
            self._safe_addstr(
                y, x, text[:max(0, w - x)],
                text_attr | curses.color_pair(C_CYAN)
            )
            return

        if kind == ROW_JOBGROUP_HEADER:
            expanded = row.get("expanded")
            arrow = "▾" if expanded else "▸"
            sel_mark = "●" if is_sel else " "
            icon_part = icon_cell_for_row(row) if "icon" not in self.hidden_columns else ""
            nest = "    " * (row.get("indent") or 0)
            prefix = f"{done_cell(row, self.hidden_columns)}{icon_part}{nest}{tier_glyph(row, self.hidden_columns)} {sel_mark}"
            glyph = f"{arrow} {JOBGROUP_HEADER_GLYPH} "
            text = _jobgroup_header_text(row)
            attr = curses.A_BOLD if expanded else curses.A_DIM
            if is_cursor:
                attr |= curses.A_REVERSE
            # Name stays full-strength: dim magenta is unreadable off-cursor;
            # arrow + "N hidden" already show collapsed state.
            text_attr = (
                (curses.A_BOLD if expanded else 0)
                | (curses.A_REVERSE if is_cursor else 0)
                | curses.color_pair(C_MAGENTA)
            )
            self._safe_addstr(y, 0, prefix, attr)
            self._safe_addstr(y, display_width(prefix), glyph, text_attr)
            x = display_width(prefix) + display_width(glyph)
            self._safe_addstr(y, x, text[:max(0, w - x)], text_attr)
            return

        state = row["state"]
        state_cp = STATE_COLORS.get(state, C_DEFAULT)
        line, state_text, mid, cat_text, group_text, name_text = job_row_parts(
            {**row, "_selected": is_sel}, w, self.hidden_columns,
            show_group=self._show_group_column(),
        )
        state_start = len(line)

        base_attr = curses.A_REVERSE if is_cursor else 0
        cat_override = category_attr(row.get("category", ""))
        cat_attr = base_attr | cat_override if cat_override is not None else base_attr
        # The glyphs in prefix/mid are 1 char / 2 cells; display_width tracks
        # cells (_safe_addstr clamps to the screen width).
        button = ""
        if name_lines:
            name_part, button = name_lines[0], "[-]"
        elif self._name_overflows(row, w):
            room = w - sum(
                display_width(p)
                for p in (line, state_text, mid, cat_text, group_text)
            )
            keep = room - BTN_CELLS - 1
            name = row.get("name") or ""
            if keep <= 0:
                name_part = ""
            elif display_width(name) <= keep:
                name_part = name
            else:
                name_part = fit_cells(name, keep) + "…"
            button = "[+]"
        else:
            name_part = name_text
        x = 0
        for text, attr in (
            (line, base_attr | curses.A_DIM),
            (state_text, base_attr | curses.color_pair(state_cp)),
            (mid, base_attr),
            (cat_text, cat_attr),
            (group_text, base_attr | curses.color_pair(C_MAGENTA)),
            (name_part, base_attr),
        ):
            self._safe_addstr(y, x, text, attr)
            x += display_width(text)
        for i, extra in enumerate(name_lines[1:] if name_lines else ()):
            self._safe_addstr(y + 1 + i, name_x, extra, base_attr)
        if button:
            self._safe_addstr(
                y, w - 3, button, base_attr | curses.color_pair(C_CYAN)
            )

    def _safe_addstr(self, y, x, text, attr=0):
        h, w = self.scr.getmaxyx()
        if y >= h or x >= w:
            return
        # Clip by screen cells, not characters: addnstr's limit counts
        # chars, so text with emoji would still cross the right margin and
        # ncurses would wrap the overflow onto the next line.
        text = fit_cells(text, w - x)
        try:
            self.scr.addnstr(y, x, text, w - x, attr)
        except curses.error:
            pass

    # ── Modal frame for submenus ───────────────────────────────────────

    # Submenus (pickers, settings, confirms) open as a box over the live
    # dashboard. SB_AGENTS_MODAL_MENUS=0 brings back the old full-screen look.
    MODAL_MENUS = os.environ.get("SB_AGENTS_MODAL_MENUS", "1") != "0"

    def _paint_backdrop(self):
        """Paint the live dashboard under a modal box. A dashboard that
        cannot draw (half-built state) falls back to a blank screen
        rather than taking the menu down with it."""
        if not self.MODAL_MENUS:
            self.scr.erase()
            return
        try:
            self.draw(flush=False)
        except Exception:
            self.scr.erase()

    MENU_MAX_COLS = 78
    MENU_MAX_ROWS = 26

    def _menu_frame(self, rows=None, cols=None):
        """Paint the live dashboard, then a blank framed box centred over
        it. Returns (h, w, put): the box's inner size and a `put(y, x,
        text, attr)` that draws in box coordinates, clipped to the box.
        Submenus call this where they used to erase the whole screen."""
        if not self.MODAL_MENUS:
            self.scr.erase()
            self._modal_box = None
            h, w = self.scr.getmaxyx()
            return h, w, self._safe_addstr
        self._paint_backdrop()
        sh, sw = self.scr.getmaxyx()
        bw = max(24, min(sw - 4, cols or self.MENU_MAX_COLS))
        bh = max(7, min(sh - 2, rows or self.MENU_MAX_ROWS))
        oy, ox = max(0, (sh - bh) // 2), max(0, (sw - bw) // 2)
        blank = " " * bw
        for yy in range(bh):
            self._safe_addstr(oy + yy, ox, blank)
        edge = curses.A_DIM
        self._safe_addstr(oy, ox, "┌" + "─" * (bw - 2) + "┐", edge)
        self._safe_addstr(oy + bh - 1, ox, "└" + "─" * (bw - 2) + "┘", edge)
        for yy in range(1, bh - 1):
            self._safe_addstr(oy + yy, ox, "│", edge)
            self._safe_addstr(oy + yy, ox + bw - 1, "│", edge)
        self._modal_box = (oy, ox, bh, bw)
        iy, ix, ih, iw = oy + 1, ox + 1, bh - 2, bw - 2

        def put(y, x, text, attr=0):
            if 0 <= y < ih and x < iw:
                self._safe_addstr(iy + y, ix + max(0, x), fit_cells(text, iw - max(0, x)), attr)

        return ih, iw, put

    def _menu_mouse(self):
        """curses.getmouse(), with the position made relative to the box
        drawn by the last _menu_frame. Same tuple shape as getmouse."""
        mid, mx, my, mz, bst = curses.getmouse()
        box = getattr(self, "_modal_box", None)
        if box:
            mx, my = mx - box[1] - 1, my - box[0] - 1
        return mid, mx, my, mz, bst

    # ── Confirm dialog ─────────────────────────────────────────────────

    def _confirm(self, title, items, max_show=10):
        """Show a confirm dialog. Returns True if confirmed."""
        h, w = self.scr.getmaxyx()
        shown = items[:max_show]
        more = len(items) - max_show
        box_h = len(shown) + 5 + (1 if more > 0 else 0)
        box_w = min(w - 4, 70)
        start_y = max(0, (h - box_h) // 2)
        start_x = max(0, (w - box_w) // 2)

        while True:
            self._paint_backdrop()
            border = "─" * (box_w - 2)
            self._safe_addstr(
                start_y, start_x,
                f"┌{border}┐",
                curses.color_pair(C_YELLOW)
            )
            self._safe_addstr(
                start_y + 1, start_x,
                f"│ {title:{box_w - 4}s} │",
                curses.color_pair(C_YELLOW) | curses.A_BOLD
            )
            self._safe_addstr(
                start_y + 2, start_x,
                f"│{' ' * (box_w - 2)}│",
                curses.color_pair(C_YELLOW)
            )

            for i, item in enumerate(shown):
                line = f"  {item[:box_w - 6]}"
                self._safe_addstr(
                    start_y + 3 + i, start_x,
                    f"│{line:{box_w - 2}s}│"
                )

            extra_y = start_y + 3 + len(shown)
            if more > 0:
                self._safe_addstr(
                    extra_y, start_x,
                    f"│  ... and {more} more{' ' * (box_w - 17 - len(str(more)))}│",
                    curses.A_DIM
                )
                extra_y += 1

            self._safe_addstr(
                extra_y, start_x,
                f"│{' ' * (box_w - 2)}│",
                curses.color_pair(C_YELLOW)
            )
            prompt = " y = confirm, n = cancel"
            self._safe_addstr(
                extra_y + 1, start_x,
                f"│{prompt:{box_w - 2}s}│",
                curses.color_pair(C_DIM)
            )
            self._safe_addstr(
                extra_y + 2, start_x,
                f"└{border}┘",
                curses.color_pair(C_YELLOW)
            )

            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == _PASTE_SEQ:
                    self._paste_buf = None
                    continue
                if seq == "":
                    return False  # real Esc = cancel
                continue  # other escape sequences: ignore
            if ch == ord("y") or ch == ord("Y"):
                return True
            if ch == ord("n") or ch == ord("N"):
                return False

    def _input_prompt(self, prompt_text, allow_empty=False, initial="", mask=False):
        """
        Single-line text input (used by actions like tag). Returns the
        entered string, or None on Esc. A blank Enter returns None unless
        allow_empty is set (then it returns "" so callers can tell
        "skipped" apart from "cancelled"). Plain editing is forced: these
        are one-line field edits where vim NORMAL mode just gets in the way.
        """
        return self._edit_text(
            prompt_text, allow_empty=allow_empty, initial=initial,
            editor_mode="normal", mask=mask,
        )

    # ── Keep-awake button, menu and first-run check ────────────────────
    # Logic lives in sb-agents-awake.py; this is only the UI around it.

    AWAKE_IDLE_LABEL = " ☕ Stay Awake "
    AWAKE_POLL_SECS = 1.0
    AWAKE_CUSTOM_PROMPT = "Keep awake for (90m, 3h, 2h30m)"

    def _awake_state(self):
        """status() at most once per AWAKE_POLL_SECS, so drawing does no
        file or process work per frame. _awake_cache = None forces a read."""
        cached = self._awake_cache
        now = time.monotonic()
        if cached is None or now - cached[1] >= self.AWAKE_POLL_SECS:
            try:
                state = _awake.status()
            except Exception:
                state = {"active": False}
            self._awake_cache = cached = (state, now)
        return cached[0]

    @staticmethod
    def _awake_left(state):
        return max(0, state.get("ends_at", 0) - time.time())

    def _awake_label(self):
        """Button text and whether keep-awake is on."""
        state = self._awake_state()
        if state.get("active"):
            return f" ☕ Stay Awake {_awake.format_remaining(self._awake_left(state))} ", True
        return self.AWAKE_IDLE_LABEL, False

    def _draw_awake_button(self, clock_x, tabs_end):
        """Button two spaces left of the clock; dropped when it will not fit."""
        label, on = self._awake_label()
        bx = clock_x - 2 - display_width(label)
        if bx <= tabs_end + 2:
            return
        if self._awake_focus:
            attr = curses.A_REVERSE | curses.A_BOLD | curses.A_UNDERLINE
        elif on:
            attr = curses.color_pair(C_GREEN) | curses.A_REVERSE | curses.A_BOLD
        else:
            attr = curses.A_REVERSE | curses.A_DIM  # filled chip = clickable
        self._safe_addstr(TABS_TOP_Y, bx, label, attr)
        self._awake_span = (bx, bx + display_width(label))

    def _awake_start(self, seconds):
        """Start (or replace) keep-awake. Errors go to the flash line."""
        try:
            state = _awake.start(seconds)
        except _awake.AwakeError as exc:
            self.flash_msg = f"awake: {exc}"
            self._awake_cache = None
            return
        self._awake_cache = (state, time.monotonic())
        self.flash_msg = f"Keeping awake for {_awake.format_remaining(seconds)}"

    def _awake_stop(self):
        _awake.stop()
        self._awake_cache = None
        self.flash_msg = "Keep-awake off"

    def _awake_custom(self):
        """Ask for a duration until it parses. True once started, False on Esc."""
        text, err = "", ""
        while True:
            text = self._edit_text(
                self.AWAKE_CUSTOM_PROMPT, hint=err, initial=text or "",
                editor_mode="normal",
            )
            if text is None:
                return False
            try:
                seconds = _awake.parse_duration(text)
            except ValueError as exc:
                err = str(exc)
                continue
            self._awake_start(seconds)
            return True

    def _awake_menu(self):
        """Modal: pick how long to keep the computer awake."""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        click_mask = (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        no_tool = None if _awake.find_tool() else _awake.install_hint()
        top = 4 if no_tool else 3
        self._awake_cache = None
        sel = 0
        while True:
            state = self._awake_state()
            active = bool(state.get("active"))
            items = [(label, secs) for label, secs in _awake.MENU_DURATIONS]
            items.append(("Custom…", "custom"))
            if active:
                items.append(("Turn off", "off"))
            sel = min(sel, len(items) - 1)
            h, w, put = self._menu_frame(rows=17, cols=58)
            if active:
                left = _awake.format_remaining(self._awake_left(state))
                put(0, 0, f" Keep awake — {left} left ({state.get('tool')})", curses.A_BOLD)
            else:
                put(0, 0, " Keep awake (off)", curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            if no_tool:
                lines = textwrap.wrap(f"No keep-awake tool found. {no_tool}", max(10, w - 2))
                for i, line in enumerate(lines[:2]):
                    put(2 + i, 1, line, curses.color_pair(C_YELLOW))
            avail = max(1, h - top - 2)
            scroll = max(0, sel - avail + 1)
            row_of = {}
            for vi, (i, (label, _val)) in enumerate(
                list(enumerate(items))[scroll:scroll + avail]
            ):
                y = top + vi
                row_of[y] = i
                hot = f"{i + 1}" if i < len(_awake.MENU_DURATIONS) else " "
                put(y, 2, f" {hot}  {label:<12} ", curses.A_REVERSE if i == sel else 0)
            put(h - 1, 0, " ↑/↓=move  Enter=select  1-7=pick  Esc/q=close", dim)
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            pick = None
            if ch == curses.KEY_MOUSE:
                try:
                    _id, _mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    pick = row_of[my]
            elif (nav := menu_nav(ch, sel, len(items), avail, vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                pick = sel
            elif ord("1") <= ch <= ord("0") + len(_awake.MENU_DURATIONS):
                pick = ch - ord("1")
            elif ch == ord("q"):
                return
            if pick is None:
                continue
            sel = pick
            value = items[pick][1]
            if value == "custom":
                if not self._awake_custom():
                    continue
            elif value == "off":
                self._awake_stop()
            else:
                self._awake_start(value)
            return

    def _start_awake_first_run(self):
        """Check for the keep-awake tool once per machine, off the UI thread."""
        def work():
            try:
                self._awake_first = _awake.first_run_check()
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _poll_awake(self):
        """Idle tick: act on the first-run check and the install result."""
        done, self._awake_install = self._awake_install, None
        if done is not None:
            self._awake_cache = None
            self.flash_msg = done.get("message", "")
        result, self._awake_first = self._awake_first, None
        if not result or not result.get("needed"):
            return
        plan = result["plan"]
        if not plan.installable:
            self.flash_msg = f"No keep-awake tool. {plan.hint}"
            _awake.mark_install_checked()
            return
        if not self._confirm(
            "Install keep-awake support?",
            ["The awake button needs a tool that is not installed.",
             f"This will run: {plan.hint}"],
        ):
            _awake.mark_install_checked()
            return
        self.flash_msg = "Installing keep-awake support…"

        def work():
            try:
                self._awake_install = _awake.install_tool()
            except Exception as exc:
                self._awake_install = {"message": f"Install failed: {exc}"}
        threading.Thread(target=work, daemon=True).start()

    # Visible height cap for the multiline editor box.
    MAX_EDIT_LINES = 8

    def _skills(self):
        """Lazily discovered slash-command names for autocompletion."""
        if getattr(self, "_skills_cache", None) is None:
            self._skills_cache = sorted(
                set(discover_skills()) | set(BUILTIN_COMMANDS)
            )
        return self._skills_cache

    def _skill_hints(self):
        """Lazily discovered {name: argument_hint} map for the popup."""
        if getattr(self, "_skill_hints_cache", None) is None:
            self._skill_hints_cache = {
                **BUILTIN_COMMANDS, **discover_skill_hints(),
            }
        return self._skill_hints_cache

    def _arg_hint_ghost(self, buf):
        """Ghost text for a completed /skill invocation, or empty string."""
        m = re.match(r"^/(\S+)\s*$", buf)
        if not m:
            return ""
        name = m.group(1)
        hint, _ = self._skill_hints().get(name, ("", ""))
        if not hint:
            return ""
        pad = "" if buf.endswith(" ") else " "
        return pad + hint

    def _editor_width(self):
        """Text columns available in the multiline editor box."""
        _, w = self.scr.getmaxyx()
        return max(10, w - 4)  # 2-col indent + right margin

    def _edit_text(
        self, label, multiline=False, allow_empty=False,
        required=False, confirm_cancel=False, hint="", initial="",
        complete_slash=False, allow_images=False, history=None,
        cancel_title="Cancel this new job?", editor_mode=None, mask=False,
    ):
        """
        Full-featured text input with cursor editing. Returns the entered
        string (stripped), "" for a blank submit when allow_empty is set,
        or None when cancelled.

        Keys:
        - ←/→ move one char; alt-←/→ move one word; cmd-←/→ and
          shift-←/→ (also Home/End, Ctrl-A/E) jump to line start/end;
          Backspace/Delete edit at the cursor; alt-Backspace (or Ctrl-W)
          deletes the word before the cursor.
        - An escape sequence the editor doesn't recognise is shown in
          the flash line ("Unrecognised key: ESC…") so unusual terminal
          key encodings can be reported and mapped.
        - multiline: Enter (CR) submits; Shift-Enter inserts a newline.
          The editor pushes the kitty keyboard protocol (flag 1) while
          open so terminals with no Shift-Enter key mapping (iTerm2 ≥3.5
          once Claude Code stopped installing its LF mapping) send
          CSI 13;2u. Under that protocol arrows arrive as normal-mode
          CSI A-D, which terminfo lacks, so the editor decodes them itself.
          The legacy bare-LF mapping (the editor runs with
          nonl()), CSI 27;2;13~, ESC CR, Alt-Enter, Ctrl-J and Ctrl-N
          still insert a newline. Long lines soft-wrap at the box
          width and ↑/↓ move between visual rows.
        - required: a blank Enter is ignored instead of cancelling.
        - confirm_cancel: Esc asks "press y to discard" before returning
          None instead of cancelling immediately.
        - complete_slash: when the text starts with "/" and the cursor is
          in that first word, a popup lists matching skills/commands
          (see discover_skills). ↑/↓ pick, Tab or Enter accept (Enter
          submits once the word already is a listed name), Esc hides the
          popup until the word changes.
        - Ctrl-S stashes the text (clears the box); on an empty box it
          restores the stash, like Claude Code. Kept for the dashboard's life.
        - Ctrl-Y copies the whole text to the clipboard. Mouse reporting
          is off while the editor is open, so dragging over the box
          selects text the normal terminal way and Cmd-C copies it.
        - allow_images: Ctrl-V saves the clipboard image to a file and
          inserts an "[image: /path]" marker at the cursor (see
          clipboard_image_to_file); a paste that is just the path of an
          existing image file (a Finder drag-and-drop) becomes a marker
          too. Markers are highlighted in the box. _launch_job turns them
          into "[Image #N]" references for the job.
        - history: prompts, oldest first. ↑ in an empty box recalls the
          newest; while the recalled text is unmodified ↑/↓ (on its
          first/last visual row) step older/newer, and ↓ past the newest
          empties the box. Any edit leaves history browsing.
        - vim mode (Settings toggle, see resolve_editor_mode()): starts in INSERT;
          Esc enters NORMAL (see VimEditor) and Esc again cancels. Enter
          submits in every mode. Backspace/Ctrl-W in INSERT go through the
          engine (undoable, repeatable by `.`); NORMAL ignores the readline
          deletes. Single-line _input_prompt callers pass
          editor_mode="normal", so the pref only affects multiline editors.
        """
        buf, cur = initial, len(initial)
        mode_name = editor_mode if editor_mode is not None else resolve_editor_mode()
        vim = (
            VimEditor(initial, len(initial), multiline, remaps=vim_insert_remaps())
            if mode_name == "vim" else None
        )
        cursor_shape = 1
        hist_idx = hist_text = None
        ac_sel, ac_hidden_for = 0, None
        self._ac = None  # (candidates, selected) while the popup shows
        if not hasattr(self, "_ac_expand"):
            prefs = _load_dash_prefs()
            self._ac_expand = prefs.get("skill_desc_expanded", True)
        curses.curs_set(1)
        self._disable_mouse()
        if multiline:
            # The tty translates CR to LF by default, which makes Enter (CR)
            # and iTerm2's Shift-Enter mapping (bare LF) arrive as the same
            # byte. Turn that off so LF can mean newline and CR submit.
            curses.nonl()
            self._push_kitty_keys()
            self._keylog("multiline editor start (nonl)")
        submit_keys = (13, curses.KEY_ENTER) if multiline else (9, 10, 13, curses.KEY_ENTER)

        def insert_at(text):
            nonlocal buf, cur
            if vim is None:
                buf = buf[:cur] + text + buf[cur:]
                cur += len(text)
                return
            vim.buf, vim.cur = buf, cur
            vim.insert_text(text)
            buf, cur = vim.buf, vim.cur

        def history_prev():
            nonlocal buf, cur, hist_idx, hist_text
            if history is not None and buf == "":
                if not history:
                    self.flash_msg = "No prior prompts"
                else:
                    hist_idx = len(history) - 1
                    buf = hist_text = history[hist_idx]
                    cur = len(buf)
                    self.flash_msg = self._history_flash(hist_idx, history)
                return True
            if hist_row == 0:
                if hist_idx == 0:
                    self.flash_msg = "Oldest prompt"
                else:
                    hist_idx -= 1
                    buf = hist_text = history[hist_idx]
                    cur = len(buf)
                    self.flash_msg = self._history_flash(hist_idx, history)
                return True
            return False

        def history_next():
            nonlocal buf, cur, hist_idx, hist_text
            if hist_row is None or hist_row != hist_last:
                return False
            if hist_idx == len(history) - 1:
                buf, cur, hist_idx, hist_text = "", 0, None, None
            else:
                hist_idx += 1
                buf = hist_text = history[hist_idx]
                cur = len(buf)
                self.flash_msg = self._history_flash(hist_idx, history)
            return True

        def snap_replaced_text(before):
            nonlocal buf, cur
            if buf != before:
                vim.buf, vim.cur = before, cur
                vim.set_text(buf, cur)
                vim.clamp_normal()
                buf, cur = vim.buf, vim.cur

        def recall(step):
            before = buf
            done = step()
            if done and vim is not None and vim.mode != "insert":
                snap_replaced_text(before)
            return done

        def vim_char(text):
            nonlocal buf, cur
            vim.buf, vim.cur = buf, cur
            if vim.mode == "insert":
                if text in ("\x7f", "\x17"):
                    vim.feed(text)
                else:
                    vim.insert_text(text)
                buf, cur = vim.buf, vim.cur
                return
            act = None
            for c in text:
                act = vim.feed(c) or act
            before = buf
            buf, cur = vim.buf, vim.cur
            if act == "history_prev":
                history_prev()
            elif act == "history_next":
                history_next()
            elif act == "help":
                self.flash_msg = (
                    "Vim NORMAL mode — Esc Esc cancels, Enter submits, i/a/o insert"
                )
            elif act == "search":
                self.flash_msg = (
                    "History search isn't available here — use ↑/k on an empty prompt"
                )
            elif act == "oldest":
                self.flash_msg = "Already at oldest change"
            elif act == "newest":
                self.flash_msg = "Already at newest change"
            if act in ("history_prev", "history_next"):
                snap_replaced_text(before)

        try:
            while True:
                cands = []
                draw_kw = {}
                if vim is not None:
                    vim.buf, vim.cur = buf, cur
                    vim.clamp_normal()
                    buf, cur = vim.buf, vim.cur
                    draw_kw = {
                        "mode_tag": vim.mode_tag(), "selection": vim.selection(),
                    }
                    want = 1 if vim.mode == "insert" else 2
                    if want != cursor_shape:
                        cursor_shape = want
                        try:
                            curses.curs_set(want)
                        except curses.error:
                            cursor_shape = 1
                token = (
                    slash_token(buf, cur)
                    if complete_slash and (vim is None or vim.mode == "insert")
                    else None
                )
                if token is not None and token != ac_hidden_for:
                    cands = match_skills(self._skills(), token)
                    ac_sel = min(ac_sel, max(0, len(cands) - 1))
                self._ac = (cands, ac_sel) if cands else None
                self._draw_editor(
                    label, buf, cur, multiline, hint, mask=mask, **draw_kw
                )
                ch = self._getch()
                if ch == -1:
                    continue
                self._keylog(f"key ch={ch}")
                self.flash_msg = ""
                if ch == 27:
                    seq = self._read_escape_seq()
                    self._keylog(f"escape seq={seq!r}")
                    if seq == _PASTE_SEQ:
                        text = self._paste_buf or ""
                        self._paste_buf = None
                        img = pasted_image_path(text) if allow_images else None
                        if img:
                            buf, cur = insert_image_marker(buf, cur, img)
                            self.flash_msg = f"Attached image: {os.path.basename(img)}"
                            continue
                        if multiline:
                            text = text.replace("\r\n", "\n").replace("\r", "\n")
                        else:
                            text = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
                        text = strip_control_chars(text)
                        nlines = text.count("\n")
                        insert_at(text)
                        if nlines > 0:
                            self.flash_msg = f"Pasted {nlines + 1} lines"
                        continue
                    decoded = self.decode_csi_key(seq)
                    if decoded is not None:
                        ch = decoded  # Ctrl+letter / Shift-Space under CSI-u: dispatch as the raw byte
                        if ch == 3:
                            raise KeyboardInterrupt  # the tty never saw ETX, so mirror _getch
                    elif (shifted := self.decode_shifted_key(seq)) is not None:
                        ch = shifted
                    elif (bare := self.decode_bare_key(seq)) is not None:
                        ch = bare  # terminfo lacks the normal-mode arrows the kitty protocol sends
                if vim is not None and vim.mode == "insert" and ch == curses.KEY_DC:
                    vim.buf, vim.cur = buf, cur
                    vim.begin_edit()
                hist_row = hist_last = None
                if history is not None and hist_idx is not None and buf == hist_text:
                    segs = wrap_segments(buf, self._editor_width())
                    hist_row, _ = cursor_rowcol(buf, segs, cur)
                    hist_last = len(segs) - 1
                if cands and ch in (curses.KEY_DOWN, curses.KEY_UP):
                    ac_sel = (ac_sel + (1 if ch == curses.KEY_DOWN else -1)) % len(cands)
                    continue
                if cands and ch == 4:  # Ctrl-D
                    self._ac_expand = not self._ac_expand
                    continue
                if cands and (ch == 9 or (
                        ch in submit_keys and token not in cands)):
                    # Accept the highlighted completion: replace the
                    # slash word with "/name " and continue editing.
                    end = re.match(r"/\S*", buf).end()
                    buf = "/" + cands[ac_sel] + " " + buf[end:].lstrip(" ")
                    cur = len(cands[ac_sel]) + 2
                    ac_sel = 0
                    continue
                if ch == 27:
                    # Replay a batched Esc + NORMAL keys ("Esc 0dw") one at a time;
                    # ESC b/f are iTerm2's ⌥←/⌥→, so they stay alt chords like ⌥⌫/⌥⏎.
                    if seq and vim is not None and seq[0] not in "[O" and not (
                        seq.startswith("<")
                        or seq in ("\x7f", "\x08", "\r", "\n", "b", "B", "f", "F")
                    ):
                        for code in reversed(self._esc_codes):
                            curses.ungetch(code)
                        seq = ""
                    elif seq.startswith("\x1b"):
                        seq = ""
                    alt = self.decode_alt_key(seq)
                    if seq == "" and cands:
                        ac_hidden_for = token  # hide popup, keep editing
                        continue
                    if seq == "" and vim is not None:
                        vim.buf, vim.cur = buf, cur
                        act = vim.feed("\x1b")
                        buf, cur = vim.buf, vim.cur
                        if act != "cancel":
                            continue
                        self._flush_keys()
                    if seq == "":
                        if not confirm_cancel or buf.strip() == "" or (initial and buf == initial):
                            self._flush_keys()
                            return None
                        if self._confirm(
                            cancel_title,
                            ["Your input will be discarded."],
                        ):
                            self._flush_keys()
                            return None
                    # Modified arrows ncurses didn't translate, in xterm
                    # CSI 1;<mod>D/C form: 2=shift, 3=alt/option,
                    # 9=cmd (iTerm2 reports ⌘ as the meta bit). ESC b/f
                    # are the readline-style alt keys.
                    elif (seq in ("b", "B") or seq.endswith("3D")
                            or alt in (ord("b"), ord("B"))):
                        cur = word_left(buf, cur)
                    elif (seq in ("f", "F") or seq.endswith("3C")
                            or alt in (ord("f"), ord("F"))):
                        cur = word_right(buf, cur)
                    elif seq.endswith(("2D", "9D", "<KEY_HOME>")) or seq in (
                            "[H", "OH", "[1~", "[7~"):
                        cur = line_start(buf, cur)  # shift/cmd-←, Home
                    elif seq.endswith(("2C", "9C", "<KEY_END>")) or seq in (
                            "[F", "OF", "[4~", "[8~"):
                        cur = line_end(buf, cur)  # shift/cmd-→, End
                    elif vim is not None and vim.mode != "insert" and (
                        seq in ("\x7f", "\x08", "<KEY_BACKSPACE>")
                        or seq.endswith(("27;2;127~", "127;2u"))
                        or alt in (127, 8)
                    ):
                        pass  # readline deletes would bypass vim's undo
                    elif seq in ("\x7f", "\x08", "<KEY_BACKSPACE>") or alt in (127, 8):
                        buf, cur = delete_word_left(buf, cur)  # alt-⌫
                    elif seq.endswith(("27;2;127~", "127;2u")):
                        if cur > 0:  # shift-⌫ acts as plain backspace
                            buf = buf[:cur - 1] + buf[cur:]
                            cur -= 1
                    elif multiline and (
                        seq in ("\r", "\n", "OM")
                        or seq.endswith(("13;2u", "27;2;13~"))
                        or alt == 13
                    ):
                        # Shift-Enter / Alt-Enter → newline
                        insert_at("\n")
                    else:
                        shown = seq.replace("\x1b", "ESC")
                        self.flash_msg = f"Unrecognised key: ESC{shown!r}"
                elif ch in submit_keys:
                    val = buf.strip()
                    if val or allow_empty:
                        return val
                    if not required:
                        return None
                elif ch in (10, 14) and multiline:  # LF (Shift-Enter, Ctrl-J) or Ctrl-N: newline
                    insert_at("\n")
                elif ch == 15 and multiline:  # Ctrl-O: model/effort override
                    self._pop_kitty_keys()  # the picker's key loop only reads legacy keys
                    curses.nl()  # the editor runs under nonl(): Enter would be 13, pickers expect 10
                    if getattr(self, "_job_backend", "claude") == "devin":
                        m = self._action_pick_job_devin_model()
                        if m is not None:
                            self._job_model_override = m
                            self._job_effort_override = ""
                            self.flash_msg = f"Session override: {model_display_name(m)}"
                    else:
                        m, e = self._action_pick_job_model_effort()
                        if m is not None:
                            self._job_model_override = m
                            self._job_effort_override = e
                            dn = model_display_name(m)
                            self.flash_msg = f"Job override: {dn} {e}"
                    curses.curs_set(1)
                    self._disable_mouse()
                    curses.nonl()
                    self._push_kitty_keys()
                elif ch == 22 and allow_images:  # Ctrl-V: attach clipboard image
                    buf, cur = self._attach_clipboard_image(buf, cur)
                elif ch == 19 and mask:
                    self.flash_msg = "Stash is off for secret fields"
                elif ch == 19:  # Ctrl-S: stash the draft; on an empty box restore it
                    stashed = getattr(self, "_prompt_stash", None)
                    if buf.strip():
                        self._prompt_stash = (buf, cur)
                        buf, cur = "", 0
                        self.flash_msg = "Stashed prompt (Ctrl-S again to restore)"
                    elif stashed:
                        buf, cur = stashed
                        self._prompt_stash = None
                        self.flash_msg = "Restored stashed prompt"
                    else:
                        self.flash_msg = "Nothing stashed"
                    hist_idx = hist_text = None
                    if vim is not None:
                        vim.set_text(buf, cur)
                elif ch == 25 and mask:
                    self.flash_msg = "Copy is off for secret fields"
                elif ch == 25:  # Ctrl-Y: copy the whole text
                    self._copy_editor_text(buf)
                elif ch == 23:  # Ctrl-W: delete word left
                    if vim is None:
                        buf, cur = delete_word_left(buf, cur)
                    elif vim.mode == "insert":
                        vim_char("\x17")
                elif ch == 18 and vim is not None and vim.mode != "insert":
                    vim_char("\x12")
                elif vim is not None and vim.mode != "insert" and ch in (
                        127, curses.KEY_BACKSPACE, 8, curses.KEY_LEFT,
                        curses.KEY_RIGHT, curses.KEY_DC):
                    vim_char({curses.KEY_RIGHT: "l", curses.KEY_DC: "x"}.get(ch, "h"))
                elif vim is not None and ch in (127, curses.KEY_BACKSPACE, 8):
                    vim_char("\x7f")
                elif ch in (127, curses.KEY_BACKSPACE, 8):
                    if cur > 0:
                        buf = buf[:cur - 1] + buf[cur:]
                        cur -= 1
                elif ch == curses.KEY_DC:
                    if cur < len(buf):
                        buf = buf[:cur] + buf[cur + 1:]
                elif ch == curses.KEY_LEFT:
                    cur = max(0, cur - 1)
                elif ch == curses.KEY_RIGHT:
                    cur = min(len(buf), cur + 1)
                elif ch in (curses.KEY_SLEFT, curses.KEY_HOME, 1):
                    cur = line_start(buf, cur)
                elif ch in (curses.KEY_SRIGHT, curses.KEY_END, 5):
                    cur = line_end(buf, cur)
                elif ch == curses.KEY_UP and recall(history_prev):
                    pass
                elif ch == curses.KEY_DOWN and recall(history_next):
                    pass
                elif ch == curses.KEY_UP and multiline:
                    cur = visual_up(buf, cur, self._editor_width())
                elif ch == curses.KEY_DOWN and multiline:
                    cur = visual_down(buf, cur, self._editor_width())
                elif 32 <= ch <= 126:
                    if vim is not None:
                        vim_char(chr(ch))
                    else:
                        insert_at(chr(ch))
                elif utf8_tail_length(ch):
                    # A typed emoji or accented letter arrives as its
                    # UTF-8 bytes one getch at a time; read the rest.
                    text = self._read_utf8_tail(ch)
                    if vim is not None and text:
                        vim_char(text)
                    else:
                        insert_at(text)
                else:
                    # Terminfo-translated alt-arrows arrive as extended
                    # keycodes with no python constant — match by name.
                    try:
                        name = curses.keyname(ch)
                    except (ValueError, OverflowError):
                        name = b""
                    if name in (b"kLFT3", b"kLFT9"):
                        cur = word_left(buf, cur)
                    elif name in (b"kRIT3", b"kRIT9"):
                        cur = word_right(buf, cur)
        finally:
            if multiline:
                curses.nl()
                self._pop_kitty_keys()
            self._ac = None
            curses.curs_set(0)
            self._enable_mouse()

    @staticmethod
    def _history_flash(idx, history):
        return f"Prompt {idx + 1}/{len(history)} from history (↑ older · ↓ newer)"

    def _read_utf8_tail(self, lead):
        """
        Finish reading a UTF-8 character whose lead byte `lead` was just
        read. Returns the decoded character, or "" if the continuation
        bytes did not arrive (getch timeout) or were not valid UTF-8.
        """
        raw = bytes([lead])
        for _ in range(utf8_tail_length(lead)):
            nxt = self._getch()
            if not (0x80 <= nxt <= 0xBF):
                return ""
            raw += bytes([nxt])
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return ""

    def _copy_editor_text(self, buf):
        """Ctrl-Y in the editor: put the whole buffer on the clipboard."""
        if not buf:
            self.flash_msg = "Nothing to copy"
        elif _copy_to_clipboard(buf):
            n = buf.count("\n") + 1
            self.flash_msg = f"Copied prompt ({n} line{'s' if n != 1 else ''})"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _attach_clipboard_image(self, buf, cur):
        """
        Ctrl-V in an image-enabled editor: save the clipboard image (or
        reference the image file copied in Finder) and insert its
        [image: …] marker at the cursor. When the clipboard holds no
        image the reason is flashed and the text is left alone.
        """
        path, err = clipboard_image_to_file()
        if not path:
            self.flash_msg = err
            return buf, cur
        buf, cur = insert_image_marker(buf, cur, path)
        self.flash_msg = f"Attached image: {os.path.basename(path)}"
        return buf, cur

    def _wrap_text(self, text, width):
        """Word-wrap text into lines of at most `width` columns."""
        lines = []
        for chunk in text.split("\n"):
            while len(chunk) > width:
                brk = chunk.rfind(" ", 0, width + 1)
                if brk <= 0:
                    brk = width
                lines.append(chunk[:brk])
                chunk = chunk[brk:].lstrip()
            lines.append(chunk)
        return lines

    def _draw_completions(self, top, w):
        """Draw the slash-command popup in the rows above the editor box."""
        cands, sel = self._ac
        info = self._skill_hints()
        expand = getattr(self, "_ac_expand", True)
        rows = min(len(cands), max(0, top - 1))
        if rows <= 0:
            return
        desc_col = max((len(c) for c in cands[:rows]), default=0) + 5
        inner_w = w - 4
        sel_extra = 0
        if expand and 0 <= sel < rows:
            sel_hint, sel_desc = info.get(cands[sel], ("", ""))
            if sel_desc:
                desc_lines = self._wrap_text(sel_desc, inner_w)
                hint_lines = (
                    self._wrap_text(sel_hint, inner_w) if sel_hint else []
                )
                sel_extra = len(hint_lines) + len(desc_lines) + 1
        total_h = rows + sel_extra + 1
        first = top - total_h
        if first < 0:
            rows = max(1, rows + first)
            sel_extra = max(0, min(sel_extra, top - rows - 1))
            total_h = rows + sel_extra + 1
            first = max(0, top - total_h)
        h, _ = self.scr.getmaxyx()
        self._safe_addstr(h - 1, 0, " " * w)
        border = curses.color_pair(C_DIM)
        faint = curses.color_pair(C_DIM) | curses.A_DIM
        mode_tag = " ^D=details " if not expand else " ^D=compact "
        tip = " Tab/Enter ↑↓ Esc" + mode_tag
        pad = w - 2 - len(tip)
        top_line = "┌" + "─" * max(0, pad) + tip + "┐"
        self._safe_addstr(first, 0, top_line[:w], border)
        y = first + 1
        for i in range(rows):
            name = f"  /{cands[i]}"
            hint, desc = info.get(cands[i], ("", ""))
            is_sel = i == sel
            self._safe_addstr(y, 0, "│", border)
            if is_sel:
                self._safe_addstr(y, 1, " " * (w - 2), curses.A_REVERSE)
            else:
                self._safe_addstr(y, 1, " " * (w - 2))
            self._safe_addstr(y, w - 1, "│", border)
            name_attr = curses.A_REVERSE | curses.A_BOLD if is_sel else curses.color_pair(C_CYAN)
            self._safe_addstr(y, 1, name[: w - 4], name_attr)
            after_name = len(name) + 1
            if hint:
                if after_name < w - 4:
                    hint_attr = (
                        curses.A_REVERSE | curses.A_DIM if is_sel
                        else faint
                    )
                    self._safe_addstr(
                        y, after_name, hint[: w - after_name - 2],
                        hint_attr,
                    )
                after_name += len(hint) + 1
            if not (expand and is_sel and desc):
                dc = max(desc_col, after_name + 1)
                if desc and dc < w - 6:
                    avail = w - dc - 2
                    if avail > 8:
                        shown = (
                            (desc[:avail - 1] + "…")
                            if len(desc) > avail else desc
                        )
                        desc_attr = curses.A_REVERSE | curses.A_DIM if is_sel else faint
                        self._safe_addstr(y, dc, shown, desc_attr)
            y += 1
            if expand and is_sel and desc and sel_extra > 0:
                detail_lines = []
                if hint:
                    for hl in self._wrap_text(hint, inner_w):
                        detail_lines.append((hl, curses.color_pair(C_DIM)))
                for dl in self._wrap_text(desc, inner_w):
                    detail_lines.append((dl, faint))
                for line, line_attr in detail_lines[:sel_extra - 1]:
                    self._safe_addstr(y, 0, "│", border)
                    self._safe_addstr(y, 1, " " * (w - 2))
                    self._safe_addstr(y, w - 1, "│", border)
                    self._safe_addstr(
                        y, 3, line[:inner_w],
                        line_attr,
                    )
                    y += 1
                sep = "├" + "┄" * (w - 2) + "┤"
                self._safe_addstr(y, 0, sep[:w], faint)
                y += 1

    def _draw_editor(
        self, label, buf, cur, multiline, hint, mode_tag="", selection=None,
        mask=False,
    ):
        """
        Repaint the dashboard, then draw the input editor over the bottom
        of the screen with the terminal cursor at the edit position.
        Single-line inputs use the last row; multiline inputs use a boxed
        region that grows with the buffer (capped at MAX_EDIT_LINES, then
        scrolls to keep the cursor line visible).
        """
        (getattr(self, "_editor_backdrop", None) or self.draw)(flush=False)
        h, w = self.scr.getmaxyx()
        tag_text = f" -- {mode_tag} -- " if mode_tag else ""
        tag_attr = curses.A_BOLD | curses.color_pair(
            {"INSERT": C_GREEN, "NORMAL": C_YELLOW}.get(mode_tag, C_MAGENTA)
        )
        if not multiline:
            shown = "•" * len(buf) if mask else buf
            prefix = f" {label}: "
            max_text = max(10, w - len(prefix) - 2 - len(tag_text))
            off = max(0, cur - max_text + 1)
            self._safe_addstr(h - 1, 0, " " * w)
            self._safe_addstr(
                h - 1, 0, prefix,
                curses.color_pair(C_CYAN) | curses.A_BOLD
            )
            self._safe_addstr(
                h - 1, len(prefix), shown[off:off + max_text]
            )
            if selection:
                a, b = max(off, selection[0]), min(off + max_text, selection[1])
                if a < b:
                    self._safe_addstr(
                        h - 1, len(prefix) + display_width(shown[off:a]),
                        shown[a:b], curses.A_REVERSE,
                    )
            if tag_text:
                self._safe_addstr(h - 1, max(0, w - 1 - len(tag_text)), tag_text, tag_attr)
            cy, cx = h - 1, min(w - 1, len(prefix) + display_width(shown[off:cur]))
        else:
            width = self._editor_width()
            segs = wrap_segments(buf, width)
            cl, col = cursor_rowcol(buf, segs, cur)
            box_h = min(self.MAX_EDIT_LINES, max(3, len(segs)))
            top = max(0, h - box_h - 2)
            voff = max(0, cl - box_h + 1)
            has_popup = getattr(self, "_ac", None)
            if has_popup:
                self._draw_completions(top, w)
            if has_popup:
                sep = "└" + "─" * (w - 2) + "┘"
                sep_attr = curses.color_pair(C_DIM)
            else:
                sep = "─" * w
                sep_attr = curses.A_DIM
            self._safe_addstr(top, 0, sep[:w], sep_attr)
            self._safe_addstr(top + 1, 0, " " * w)
            self._safe_addstr(
                top + 1, 0, f" {label}",
                curses.color_pair(C_CYAN) | curses.A_BOLD
            )
            if hint:
                self._safe_addstr(
                    top + 1, min(len(label) + 3, w - 1), hint,
                    curses.color_pair(C_DIM) | curses.A_DIM
                )
            if tag_text:
                self._safe_addstr(
                    top + 1, max(0, w - 1 - len(tag_text)), tag_text, tag_attr
                )
            ghost = self._arg_hint_ghost(buf)
            marks = [(m.start(), m.end()) for m in _IMAGE_MARK_RE.finditer(buf)]
            mark_attr = curses.color_pair(C_MAGENTA) | curses.A_BOLD
            cy, cx = top + 2, 2
            for i in range(box_h):
                y = top + 2 + i
                li = voff + i
                self._safe_addstr(y, 0, " " * w)
                if li >= len(segs):
                    continue
                start, end, _ = segs[li]
                self._safe_addstr(y, 2, buf[start:end])
                for ms, me in marks:  # [image: …] markers stand out
                    a, b = max(start, ms), min(end, me)
                    if a < b:
                        self._safe_addstr(
                            y, 2 + display_width(buf[start:a]), buf[a:b], mark_attr
                        )
                if selection:
                    a, b = max(start, selection[0]), min(end, selection[1])
                    if a < b:
                        self._safe_addstr(
                            y, 2 + display_width(buf[start:a]), buf[a:b],
                            curses.A_REVERSE,
                        )
                if li == 0 and ghost:
                    gcol = 2 + display_width(buf[start:end])
                    if gcol < w - 2:
                        self._safe_addstr(
                            y, gcol, ghost[: w - gcol - 1],
                            curses.color_pair(C_DIM) | curses.A_DIM,
                        )
                if li == cl:
                    cy, cx = y, min(w - 1, 2 + col)
        try:
            self.scr.move(cy, cx)
        except curses.error:
            pass
        self.scr.refresh()

    # ── Actions ────────────────────────────────────────────────────────

    def _get_action_ids(self):
        """Get job IDs for the current action scope."""
        return [i for i in self._action_scope_ids() if not is_pending_id(i)]

    def _action_scope_ids(self):
        if self.selected:
            return list(self.selected)
        if self.rows and self.rows[self.cursor].get("selectable"):
            row = self.rows[self.cursor]
            if row["kind"] in (ROW_JOB_PR, ROW_GROUP_HEADER):
                return []
            if row["kind"] == ROW_CHAIN_HEADER:
                return row.get("step_ids", [])
            if row["kind"] == ROW_JOBGROUP_HEADER:
                return row["member_ids"]
            return [row["id"]]
        return []

    def _resolve_ids(self, ids):
        """Expand chain: IDs to their step IDs."""
        result = []
        for rid in ids:
            if rid.startswith("chain:"):
                for row in self.rows:
                    if (
                        row["kind"] == ROW_CHAIN_HEADER
                        and row["id"] == rid
                    ):
                        result.extend(row.get("step_ids", []))
                        break
            elif rid.startswith("jobgroup:"):
                for row in self.rows:
                    if (
                        row["kind"] == ROW_JOBGROUP_HEADER
                        and row["id"] == rid
                    ):
                        result.extend(row["member_ids"])
                        break
            else:
                result.append(rid)
        return [
            i for i in dict.fromkeys(result) if not is_pending_id(i)
        ]

    def _chain_ids_for_step(self, step_id):
        """If step_id belongs to a chain, return every step ID of that
        chain (across every loaded job, regardless of grouping or filter);
        otherwise return [step_id] unchanged."""
        for ids in self._chains_by_name().values():
            if step_id in ids:
                return ids
        return [step_id]

    def _get_action_ids_wholechain(self):
        """Like _resolve_ids(_get_action_ids()), but a single chain step
        (cursor or selected) always pulls in every step of its chain —
        chains can only be pinned/tiered/marked current as a whole, never
        one step at a time."""
        ids = [
            i for i in self._resolve_ids(self._get_action_ids())
            if not i.startswith("queued:")
        ]
        expanded = []
        for i in ids:
            expanded.extend(self._chain_ids_for_step(i))
        return list(dict.fromkeys(expanded))

    def _chain_label_for_ids(self, ids):
        """If ids exactly match one chain's steps, return that chain's
        step count (for a "chain (N steps)" flash message); else None."""
        idset = set(ids)
        for step_ids in self._chains_by_name().values():
            if set(step_ids) == idset:
                return len(step_ids)
        return None

    JOB_EDITOR_HINT = (
        "Enter=launch · Shift-Enter=newline · Ctrl-O=model/effort · Ctrl-V=attach clipboard image · "
        "Ctrl-Y=copy prompt · ↑ (empty)=prior prompts · [CAT] prefix sets category · /skill autocompletes · "
        "Esc=cancel"
    )

    def _action_menu(self, modal=None):
        """
        .: command palette listing every action that applies to the row
        under the cursor (or the selection); Enter runs the chosen one.
        """
        row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
        if getattr(self, "tab", TAB_JOBS) == TAB_JIRA:
            card = self._jira_cursor_card()
            n_sel = len(self.selected)
            entries = jira_action_entries(card, n_sel)
            if n_sel:
                title = f"Actions — {n_sel} selected"
            elif card is not None:
                title = "Actions — " + card["key"]
            else:
                title = "Actions — Jira"
        elif getattr(self, "tab", TAB_JOBS) == TAB_DOCKER:
            targets = self._docker_targets()
            if not targets:
                self.flash_msg = "No container to act on"
                return
            entries = docker_action_entries(targets[0], len(targets))
            title = (
                f"Actions — {len(targets)} selected" if len(targets) > 1
                else "Actions — " + targets[0].name
            )
        elif getattr(self, "tab", TAB_JOBS) == TAB_PRS:
            targets = self._pr_targets()
            entries = pr_action_entries(row, targets)
            if not entries:
                self.flash_msg = "Select a PR first"
                return
            if len(targets) > 1:
                title = f"Actions — {len(targets)} PRs selected"
            elif targets:
                title = "Actions — " + self._pr_label(targets[0])
            else:
                title = "Actions — job " + str(row.get("name", ""))
        else:
            n_sel = len(self.selected)
            entries = job_action_entries(row, n_sel)
            if not entries:
                self.flash_msg = "Nothing to act on here"
                return
            entries = entries + [job_scope_entry(self._all_projects())]
            if row is None:
                title = "Actions — Jobs"
            else:
                name = str(row.get("name", ""))
                kind = row.get("kind")
                if n_sel:
                    title = f"Actions — {n_sel} selected"
                elif kind == ROW_CHAIN_HEADER:
                    title = "Actions — ⛓ " + name
                elif kind == ROW_JOBGROUP_HEADER:
                    title = "Actions — group " + name
                elif kind == ROW_GROUP_HEADER:
                    title = "Actions — section " + name
                elif kind == ROW_JOB_PR:
                    title = "Actions — PR " + name
                else:
                    title = "Actions — " + name
        title = fit_cells(title, 60)
        lw = max(display_width(e[0]) for e in entries)

        def label(e):
            pad = " " * (lw - display_width(e[0]))
            return [
                (e[0] + pad, 0),
                (f"  {e[1]}", curses.color_pair(C_DIM) | curses.A_DIM),
            ]

        choice = self._fuzzy_pick(
            title, entries, label, lambda e: f"{e[0]} {e[1]}",
            footer=" Type to filter  ↑/↓=move  Tab=sort  Enter=run  Esc=cancel",
            rank=True, sort_modes=ACTION_MENU_SORTS,
            sort_mode=self.action_menu_sort, sorter=sort_action_entries,
            on_sort=self._set_action_menu_sort, modal=modal,
        )
        if choice is None:
            return
        getattr(self, choice[2])(*choice[3])

    def _set_action_menu_sort(self, sort_mode):
        self.action_menu_sort = sort_mode
        _save_action_menu_sort(sort_mode)

    def _action_new_job(self):
        """
        n / Ctrl-N: launch a new background Claude job without leaving the
        dashboard.
        One step: the prompt (required, multiline) - see _edit_and_launch.
        On a queued row the new job is queued after it instead.
        """
        if self._cursor_on_queued():
            self._action_queue_after()
            return
        self._edit_and_launch("New job — prompt")

    def _cursor_on_queued(self):
        row = self.rows[self.cursor] if self.rows else None
        return bool(row) and row.get("kind") == ROW_QUEUED

    def _action_run_chain(self):
        """H: pick a docs/prompts/*-prompt.md chain and run it via
        scripts/claude-chain, detached, so its steps fold into one chain
        accordion in the Jobs tab on the next poll."""
        repo_root = os.getcwd()
        items = list_chain_files(repo_root)
        if not items:
            self.flash_msg = "No chain files under docs/prompts/"
            return
        choice = self._fuzzy_pick(
            "Run a chain file", items,
            lambda it: f"{it['date'] or '          '}  {it['title']}  "
                       f"({it['steps']} steps)  {it['rel']}",
            lambda it: f"{it['title']} {it['rel']}",
        )
        if choice is None:
            return
        if not self._confirm(
            f"Run chain: {choice['title']}",
            [f"{choice['steps']} steps, --stop-on-fail", choice["rel"]],
        ):
            return
        try:
            result = subprocess.run(
                ["pgrep", "-f", choice["path"]],
                capture_output=True, timeout=5,
            )
            if result.returncode == 0:
                if not self._confirm(
                    "Chain already running",
                    [f"A process matching {choice['rel']} is already running.",
                     "Launch another? This risks corrupted chain state."],
                ):
                    return
        except (OSError, subprocess.TimeoutExpired):
            pass
        log_path = chain_launch_log(repo_root, choice["path"])
        cmd = chain_launch_cmd(repo_root, choice["path"])
        try:
            with open(log_path, "ab") as log_file:
                subprocess.Popen(
                    cmd, cwd=repo_root, stdin=subprocess.DEVNULL,
                    stdout=log_file, stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
        except OSError as exc:
            self.flash_msg = f"Chain launch failed: {exc}"
            return
        rel_log = os.path.relpath(log_path, repo_root)
        self.flash_msg = f"Chain started: {choice['title']} → {rel_log}"
        self.reload()

    def _action_new_devin(self):
        """N / Ctrl-Alt-N: start a new Devin CLI session (in tmux; opened at once only when open_new_jobs is on)."""
        if shutil.which(DEVIN_BIN) is None:
            self.flash_msg = "devin CLI not found"
            return
        if self._cursor_on_queued():
            self._action_queue_after("devin")
            return
        self._edit_and_launch("New Devin session — prompt", backend="devin")

    def _launch_devin(self, cat, prompt, group_id=None, model=""):
        """Start `devin -- <prompt>` in tmux: opened at once when
        open_new_jobs is on, else detached with the table following it."""
        prompt, _images = prompt_with_attachments(prompt)
        model = model or _get_devin_model()
        if getattr(self, "open_new_jobs", False):
            cmd = devin_launch_cmd(prompt, os.getcwd(), model=model)
            token = f"{DEVIN_LATEST}:{cat}" if cat else DEVIN_LATEST
            if group_id:
                token += f"@{group_id}"
            self._handoff_or_run(cmd, token)
            return
        before = {j["_id"] for j in self.jobs if j.get("backend") == "devin"}
        cmd = devin_launch_cmd(prompt, os.getcwd(), detached=True, model=model)
        h, w = self.scr.getmaxyx()
        try:
            proc = subprocess.run(
                cmd, shell=True, capture_output=True, text=True, timeout=30,
                env={**os.environ, "COLUMNS": str(w), "LINES": str(h)},
            )
            failed = proc.returncode != 0
            err = proc.stderr or proc.stdout or ""
        except (subprocess.SubprocessError, OSError) as exc:
            failed, err = True, str(exc)
        if failed:
            err_lines = _strip_ansi_text(err).strip().splitlines()
            detail = err_lines[0][:70] if err_lines else "unknown error"
            self.flash_msg = f"Devin launch failed: {detail}"
            return
        placeholder = pending_launch_job(
            "devin", cat, _helper.devin_title_from_prompt(prompt), prompt,
            os.getcwd(),
        )
        self.jobs.append(placeholder)
        if not hasattr(self, "_pending_launches"):
            self._pending_launches = []
        self._pending_launches.append({
            "job": placeholder, "before": before, "cat": cat or "",
            "gid": group_id or "", "deadline": time.monotonic() + 60,
            "next_poll": 0.0, "submitted": time.time(),
        })
        if any(g["id"] == group_id for g in self.groups):
            self._expand_group(group_id)
        self._rebuild_rows()
        self._select_by_id(placeholder["_id"])
        self.flash_msg = "Starting Devin session…"

    def _poll_devin_launch(self):
        """Idle tick: swap each launch's placeholder row for the Devin
        session it started once that shows up in sessions.db."""
        launches = getattr(self, "_pending_launches", None)
        if not launches:
            return
        now = time.monotonic()
        if all(now < launch["next_poll"] for launch in launches):
            return
        for launch in launches:
            launch["next_poll"] = now + DEVIN_LAUNCH_POLL_SECS
        archived = _helper.devin_archived_ids(self.sidecar)
        sessions = list_devin_sessions(os.getcwd())
        listed = {j["_id"] for j in self.jobs if not j.get("_pending")}
        signals = None
        taken = set(listed)
        landed = None
        expired = False
        for launch in list(launches):
            placeholder = launch["job"]
            session = self._next_launch_session(
                launch, sessions, archived, taken
            )
            if session is None:
                if now >= launch["deadline"]:
                    launches.remove(launch)
                    self._drop_job(placeholder["_id"])
                    expired = True
                continue
            sid = session["id"]
            taken.add(sid)
            joined = self._land_launch(launch, sid)
            if signals is None:
                signals = _helper.devin_session_signals()
            real = devin_session_to_job(
                session, pending=signals[0], ignored=signals[1]
            )
            self._seed_activity(real)
            idx = next(
                (i for i, j in enumerate(self.jobs)
                 if j["_id"] == placeholder["_id"]), None,
            )
            if idx is None:
                self.jobs.append(real)
            else:
                self.jobs[idx] = real
            title = session.get("title") or session.get("name") or sid
            msg = f"Launched Devin session: {title}"
            if joined:
                msg += f" → {joined['name']!r}"
            landed = (sid, msg)
        if landed is None and not expired:
            return
        if landed:
            self._devin_cache = None
        self._rebuild_rows()
        if landed:
            sid, msg = landed
            self._start_mem_map()
            if getattr(self, "tab", TAB_JOBS) == TAB_JOBS:
                self._select_by_id(sid)
                self.flash_msg = msg
            else:
                self.flash_msg = f"{msg} — see Jobs tab (1)"
        else:
            self.flash_msg = (
                "Devin session started but is not listed yet — "
                "press r to refresh"
            )

    def _seed_activity(self, job):
        """Until the mem map lands, a fresh session's raw "open" state would
        hide its row in a collapsed state section and the cursor would miss it."""
        activity = getattr(self, "activity_map", None)
        if activity is None:
            return
        activity[job["_id"]] = {
            "alive": True, "pid": job.get("_pid"), "last_output": None,
            "bg_active": 0, "tool_shells": 0, "cpu_secs": None,
            "cpu_mono": time.monotonic(), "cpu_busy": False,
            "level": _helper.ACTIVITY_ACTIVE, "paused": False,
        }

    def _drop_job(self, jid):
        self.jobs = [j for j in self.jobs if j["_id"] != jid]

    def _edit_and_launch(self, label, initial="", backend="claude",
                         name=None, link_pr_url=None, link_jira_key=None,
                         after=None):
        """
        Shared tail of new-job and duplicate: run the prompt editor (with
        image attachments enabled), then launch. The job name is the
        prompt's first text line (see name_from_prompt) unless `name` is
        given; an optional "[CAT] " prefix on that line sets the category
        and is dropped from the prompt sent to Claude. `link_pr_url` is
        recorded as a manual PR link on the new job, `link_jira_key` as a
        manual Jira link. Esc asks for
        confirmation before discarding. If an [image: …] marker points at
        a file that no longer exists, the editor reopens with the text
        intact and the missing path flashed so the marker can be fixed
        or removed. With `after` (a job or queued-row id) the prompt is
        queued to run once that job finishes instead of launching now.
        """
        group_id = self._group_id_at_cursor()
        pr_group_url = self._pr_group_url(group_id) if group_id else None
        if pr_group_url:
            link_pr_url = link_pr_url or pr_group_url
            group_id = None
        self._job_model_override = ""
        self._job_effort_override = ""
        self._job_backend = backend
        history = load_prompt_history()
        while True:
            override_tag = ""
            mo = getattr(self, "_job_model_override", "")
            eo = getattr(self, "_job_effort_override", "")
            if mo or eo:
                parts = []
                if mo:
                    parts.append(model_display_name(mo))
                if eo:
                    parts.append(eo)
                override_tag = f" [{' '.join(parts)}]"
            prompt = self._edit_text(
                label + override_tag, multiline=True, required=True,
                confirm_cancel=True, complete_slash=True, allow_images=True,
                initial=initial, hint=self.JOB_EDITOR_HINT, history=history,
            )
            if prompt is None:
                return
            missing = [
                p for p in find_image_markers(prompt) if not os.path.isfile(p)
            ]
            if not missing:
                break
            self.flash_msg = f"Image not found: {missing[0]}"
            initial = prompt
        record_prompt_history(prompt)
        job_model = getattr(self, "_job_model_override", "")
        job_effort = getattr(self, "_job_effort_override", "")
        cat, derived = split_category(name_from_prompt(prompt))
        name = name or derived
        stripped_prompt = prompt
        if cat:
            stripped_prompt = strip_category_prefix(prompt)
        if after:
            final_prompt, images = prompt_with_attachments(stripped_prompt)
            self._enqueue_after(
                after, backend, cat, name, final_prompt, group_id, len(images),
                model=job_model, effort=job_effort,
            )
        elif backend == "devin":
            self._launch_devin(cat, stripped_prompt, group_id=group_id,
                               model=job_model)
        else:
            self._launch_job(cat, name, stripped_prompt, group_id=group_id,
                             link_pr_url=link_pr_url, link_jira_key=link_jira_key,
                             model=job_model, effort=job_effort)

    def _action_queue_after(self, backend="claude"):
        """A: queue a Claude background job to start once the job
        under the cursor (or the queued row it chains behind) finishes."""
        picked = [
            r["id"] for r in self.rows
            if r["id"] in self.selected
            and r.get("kind") in JOB_ROW_KINDS + (ROW_QUEUED,)
        ]
        if picked:
            self._edit_and_launch(
                f"After {len(picked)} jobs — prompt" if len(picked) > 1
                else f'After "{fit_cells(self._row_name(picked[0]), 40)}" — prompt',
                backend=backend, after=picked,
            )
            return
        row = self.rows[self.cursor] if self.rows else None
        if not row or row.get("kind") not in JOB_ROW_KINDS + (ROW_QUEUED,):
            self.flash_msg = "Move to a job row first"
            return
        name = fit_cells(str(row.get("name", "")), 40)
        self._edit_and_launch(
            f'After "{name}" — prompt', backend=backend, after=[row["id"]]
        )

    def _row_name(self, rid):
        row = next((r for r in self.rows if r["id"] == rid), None)
        return str(row["name"]) if row else rid[:8]

    def _action_queue_after_devin(self):
        """Ctrl-Alt-A: like A, as a Devin session."""
        if shutil.which(DEVIN_BIN) is None:
            self.flash_msg = "devin CLI not found"
            return
        self._action_queue_after("devin")

    def _enqueue_after(self, after, backend, cat, name, prompt, group_id,
                       n_images=0, model="", effort=""):
        entry = _helper.new_queue_entry(
            after, backend, cat, name, prompt, os.getcwd(), group_id or ""
        )
        if model:
            entry["model"] = model
        if effort:
            entry["effort"] = effort
        try:
            _helper.enqueue(self.jobs_dir, entry)
        except OSError as exc:
            self.flash_msg = f"Could not write queue.json: {exc}"
            return
        self.selected.clear()
        if self.search:
            self.search = ""
        self.reload()
        self._select_by_id(f"queued:{entry['id']}")
        parents = [after] if isinstance(after, str) else list(after)
        parent_short = (
            fit_cells(self._row_name(parents[0]), 30) if len(parents) == 1
            else f"{len(parents)} jobs"
        )
        full_name = f"[{cat}] {name}" if cat else name
        self.flash_msg = f"Queued after {parent_short}: {full_name}"
        if n_images:
            self.flash_msg += f" (+{n_images} image{'s' if n_images > 1 else ''})"

    def _original_prompt_for_row(self, row):
        """
        Best-effort recovery of the prompt a job was launched with, from
        its session transcript's first user message. Returns "" if the
        job has no session or transcript, or the transcript has no user
        message to recover.
        """
        session_id = row.get("session_id", "")
        if row.get("backend") == "devin":
            path = find_devin_transcript(session_id)
            parse_fn = parse_devin_transcript
        else:
            path = find_transcript(session_id)
            parse_fn = parse_transcript
        if not path:
            return ""
        for kind, text in parse_fn(path):
            if kind == "user":
                return text
        return ""

    def _action_duplicate(self):
        """
        d: duplicate the job under the cursor - opens the new-job editor
        pre-populated with its original prompt (recovered from the
        session transcript) so it can be tweaked before relaunching.
        Falls back to the job name when the prompt can't be recovered.
        """
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row.get("kind") == ROW_QUEUED:
            self._edit_and_launch(
                "Duplicate queued job — prompt", initial=row["prompt"],
                backend=row["backend"],
            )
            return
        if row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
            return

        initial = (
            row.get("intent")
            or self._original_prompt_for_row(row)
            or given_name(row)
        )
        if row.get("backend") == "devin":
            self._edit_and_launch(
                "Duplicate Devin session — prompt", initial=initial,
                backend="devin",
            )
            return
        self._edit_and_launch("Duplicate job — prompt", initial=initial)

    def _launch_job(self, cat, name, prompt, group_id=None, link_pr_url=None,
                    link_jira_key=None, open_after=None, model="", effort=""):
        """
        Launch a named background job via `claude --bg --name`. The name
        carries the "[CAT] " prefix when a category was given, and the
        category is also recorded in the sidecar for the new job, as is
        `link_pr_url` (a manual prLinks entry) and `link_jira_key` (a manual
        jiraLinks entry). Any [image: …] markers in
        the prompt become "[Image #N]" references plus a footer of paths
        (see prompt_with_attachments). `model` and `effort` are per-job
        overrides passed as --model/--effort to claude.
        """
        full_name = f"[{cat}] {name}" if cat else name
        cwd = os.getcwd()
        if not _helper.dir_trusted(cwd):
            if not self._confirm(
                "Trust this directory? Claude can't launch jobs here until you do",
                [cwd],
            ):
                self.flash_msg = "Launch cancelled: directory not trusted"
                return
            err = _helper.trust_dir(cwd)
            if err:
                self.flash_msg = f"Could not save trust: {err[:60]}"
                return
        before = {j["_id"] for j in self.jobs}
        prompt, images = prompt_with_attachments(prompt)
        cmd = ["claude", "--bg", "--name", full_name]
        if model:
            cmd += ["--model", model]
        if effort:
            cmd += ["--effort", effort]
        cmd.append(prompt)
        placeholder = pending_launch_job(
            "claude", "", full_name, prompt, os.getcwd()
        )
        self.jobs.append(placeholder)
        self._rebuild_rows()
        self._select_by_id(placeholder["_id"])
        self.flash_msg = "Starting job…"
        (getattr(self, "_editor_backdrop", None) or self.draw)(flush=True)
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=90,
            )
        except (subprocess.SubprocessError, FileNotFoundError) as exc:
            self._drop_job(placeholder["_id"])
            self._rebuild_rows()
            self.flash_msg = f"Launch failed: {exc}"
            return
        self._drop_job(placeholder["_id"])

        if proc.returncode != 0:
            self._rebuild_rows()
            err_lines = _strip_ansi_text(
                proc.stderr or proc.stdout or ""
            ).strip().splitlines()
            detail = err_lines[0][:70] if err_lines else "unknown error"
            self.flash_msg = f"Launch failed: {detail}"
            return

        new_id = self._find_new_job(before, full_name)
        if new_id and (cat or link_pr_url or link_jira_key):
            meta = self.sidecar.setdefault(new_id, {})
            if cat:
                meta["category"] = cat
            if link_pr_url:
                self.sidecar[new_id] = toggle_pr_link(
                    meta, link_pr_url, auto_linked=True, suggested=True
                )
            if link_jira_key:
                meta = self.sidecar[new_id]
                links = list(meta.get("jiraLinks") or [])
                if link_jira_key not in links:
                    meta["jiraLinks"] = links + [link_jira_key]
            self._save_sidecar()
        joined = None
        if new_id and group_id:
            joined = self._add_job_to_group(group_id, new_id)
        # Land the cursor on the new job: drop any filter that would hide
        # it, then select it by id.
        if new_id and self.search:
            self.search = ""
        self.selected.clear()
        self.reload()
        if new_id:
            self._select_by_id(new_id)
        if joined:
            self.flash_msg = f"Launched: {full_name} → {joined['name']!r}"
        else:
            self.flash_msg = f"Launched: {full_name}"
        if images:
            self.flash_msg += f" (+{len(images)} image{'s' if len(images) > 1 else ''})"
        if open_after is None:
            open_after = getattr(self, "open_new_jobs", False)
        if new_id and open_after:
            self._open_in_claude({
                "id": new_id, "kind": ROW_JOB, "backend": "claude",
                "cwd": job_cwd(self.jobs_dir, new_id),
            })

    def _find_new_job(self, before, full_name, attempts=10):
        return _helper.find_new_job(self.jobs_dir, before, full_name, attempts)

    def _action_current(self):
        """c: toggle current-task on the cursor/selected job(s). A chain
        step (cursor or selected) always acts on its whole chain. A group
        header toggles the group's own current flag, not its members."""
        ids = [
            i for i in self._get_action_ids_wholechain()
            if not i.startswith(("chain:", "group:", "jobgroup:"))
        ]
        if not ids:
            self.flash_msg = "No jobs selected"
            return

        chain_steps = self._chain_label_for_ids(ids)

        group = self._group_under_cursor()
        new_groups = None
        if group:
            gid = group["group_id"]
            turn_on = not any(
                g.get("current") for g in self.groups if g["id"] == gid
            )
            if turn_on:
                new_groups = [
                    {**g, "current": True} if g["id"] == gid else g
                    for g in self.groups
                ]
                to_remove, to_add = [], []
            else:
                new_groups = [
                    {k: v for k, v in g.items() if k != "current"}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
                to_remove, to_add = [], []
            merged = self._write_groups_or_flash(new_groups)
            if merged is None:
                return
            new_groups = merged
        else:
            to_remove = [i for i in ids if i in self.current_set]
            to_add = [i for i in ids if i not in self.current_set]
        new_current = [c for c in self.current if c not in to_remove] + to_add
        if new_current != self.current:
            self._write_current(new_current)

        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        self._apply_state(current=new_current, groups=new_groups)
        if keep_id:
            for i, r in enumerate(self.rows):
                if r["id"] == keep_id:
                    self.cursor = i
                    break
            self._clamp_scroll()

        if group:
            verb = "Marked" if turn_on else "Unmarked"
            tail = " as current" if turn_on else ""
            self.flash_msg = f"{verb} group {group['name']!r}{tail}"
        elif to_add and to_remove:
            self.flash_msg = (
                f"Marked {len(to_add)} current, unmarked {len(to_remove)}"
            )
        elif to_add and chain_steps:
            self.flash_msg = f"Marked chain ({chain_steps} steps) as current task"
        elif to_add:
            self.flash_msg = f"Marked {len(to_add)} as current task"
        elif chain_steps:
            self.flash_msg = f"Unmarked chain ({chain_steps} steps) current task"
        else:
            self.flash_msg = f"Unmarked {len(to_remove)} current task(s)"

    def _action_active(self):
        """!: toggle active (highest-priority) status on the cursor/selected
        job(s). A chain step (cursor or selected) always acts on its whole
        chain. A group header toggles the group's own active flag, not its
        members. Marking a job active also keeps it current and pinned;
        unmarking it only drops the active flag."""
        ids = [
            i for i in self._get_action_ids_wholechain()
            if not i.startswith(("chain:", "group:", "jobgroup:"))
        ]
        if not ids:
            self.flash_msg = "No jobs selected"
            return

        chain_steps = self._chain_label_for_ids(ids)

        group = self._group_under_cursor()
        new_groups = None
        if group:
            gid = group["group_id"]
            turn_on = not any(
                g.get("active") for g in self.groups if g["id"] == gid
            )
            if turn_on:
                new_groups = [
                    {**g, "active": True, "current": True, "pinned": True}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
                to_remove, to_add = [], []
            else:
                new_groups = [
                    {k: v for k, v in g.items() if k != "active"}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
                to_remove, to_add = [], []
            merged = self._write_groups_or_flash(new_groups)
            if merged is None:
                return
            new_groups = merged
        else:
            to_remove = [i for i in ids if i in self.active_set]
            to_add = [i for i in ids if i not in self.active_set]
        new_active = [c for c in self.active if c not in to_remove] + to_add

        new_pins = list(self.pins)
        new_current = list(self.current)
        if not group:
            for jid in to_add:
                if jid not in new_pins:
                    new_pins.append(jid)
                if jid not in new_current:
                    new_current.append(jid)

        if not group:
            if new_pins != self.pins:
                with open(self.jobs_dir / "pins.json", "w") as f:
                    json.dump(new_pins, f)
            if new_current != self.current:
                self._write_current(new_current)
        if new_active != self.active:
            self._write_active(new_active)

        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        self._apply_state(
            pins=new_pins, current=new_current, active=new_active, groups=new_groups
        )
        if keep_id:
            for i, r in enumerate(self.rows):
                if r["id"] == keep_id:
                    self.cursor = i
                    break
            self._clamp_scroll()

        if group:
            verb = "Marked" if turn_on else "Unmarked"
            tail = " as active" if turn_on else ""
            self.flash_msg = f"{verb} group {group['name']!r}{tail}"
        elif to_add and to_remove:
            self.flash_msg = (
                f"Marked {len(to_add)} active, unmarked {len(to_remove)}"
            )
        elif to_add and chain_steps:
            self.flash_msg = f"Marked chain ({chain_steps} steps) as active"
        elif to_add:
            self.flash_msg = f"Marked {len(to_add)} as active"
        elif chain_steps:
            self.flash_msg = f"Unmarked chain ({chain_steps} steps) active"
        else:
            self.flash_msg = f"Unmarked {len(to_remove)} active"

    def _action_copy(self):
        """
        y: copy job name(s) to the clipboard. With a multi-select active,
        copies every selected row's name (one per line, chain headers
        copy the chain name, not their steps). Otherwise copies the name
        of the row under the cursor.
        """
        if self.selected:
            ids = set(self.selected)
            names = [
                row["name"] for row in self.rows if row["id"] in ids
            ]
            if not names:
                self.flash_msg = "No jobs selected"
                return
            if _copy_to_clipboard("\n".join(names)):
                self.flash_msg = f"Copied {len(names)} job name(s)"
            else:
                self.flash_msg = "Copy failed (pbcopy unavailable)"
            return

        if (
            not self.rows
            or not self.rows[self.cursor].get("selectable")
            or self.rows[self.cursor]["kind"] == ROW_GROUP_HEADER
        ):
            self.flash_msg = "Nothing to copy"
            return

        name = self.rows[self.cursor]["name"]
        if _copy_to_clipboard(name):
            self.flash_msg = f"Copied: {name}"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _group_id_at_cursor(self):
        """Group id when the cursor is on a group header or anywhere in its
        indented block (members, a chain nested in it, that chain's steps);
        the innermost group for rows inside a subgroup."""
        if not self.rows or not 0 <= self.cursor < len(self.rows):
            return None
        at = self.rows[self.cursor]
        if at.get("kind") == ROW_JOBGROUP_HEADER:
            return at["group_id"]
        want = at.get("indent") or 0
        for i in range(self.cursor - 1, -1, -1):
            if want == 0:
                return None
            row = self.rows[i]
            indent = row.get("indent") or 0
            if indent >= want:
                continue
            if row.get("kind") == ROW_JOBGROUP_HEADER:
                return row["group_id"]
            want = indent
        return None

    def _enclosing_group_id(self, index):
        """Group id of the nearest header above row `index` with a smaller indent."""
        indent = self.rows[index].get("indent") or 0
        for i in range(index - 1, -1, -1):
            row = self.rows[i]
            if (
                row.get("kind") == ROW_JOBGROUP_HEADER
                and (row.get("indent") or 0) < indent
            ):
                return row["group_id"]
        return None

    def _section_id_at_cursor(self):
        """Group id of the collapsible section header at or above the cursor."""
        if not self.rows or not 0 <= self.cursor < len(self.rows):
            return None
        for i in range(self.cursor, -1, -1):
            row = self.rows[i]
            if row.get("kind") == ROW_GROUP_HEADER:
                return row["group_id"] if row.get("collapsible") else None
        return None

    def _add_job_to_group(self, gid, job_id):
        """Append job_id to group gid and expand it. Returns the group, or
        None when the group is gone or groups.json could not be written."""
        group = next((g for g in self.groups if g["id"] == gid), None)
        if group is None:
            return None
        updated = group
        if job_id not in group["jobs"]:
            updated = {**group, "jobs": group["jobs"] + [job_id]}
        new_groups = [updated if g["id"] == gid else g for g in self.groups]
        try:
            new_groups = self._save_groups(new_groups)
        except OSError as exc:
            self.flash_msg = f"Could not write groups.json: {exc}"
            return None
        self.groups = new_groups
        self._expand_group(gid)
        return updated

    def _expand_group(self, gid):
        group = next((g for g in self.groups if g["id"] == gid), None)
        parent = group.get("parent") if group else None
        self.expanded_groups = self.expanded_groups | {gid} | ({parent} if parent else set())
        self._persist_expanded_groups()

    def _selected_job_ids(self, queued_roots=False):
        """Action ids (whole chains) minus chain/group header pseudo-ids. With
        queued_roots a queued row stands for the job its chain waits behind, so
        G / Ctrl-G on a queued step moves the whole chain."""
        ids = []
        for i in self._resolve_ids(self._get_action_ids()):
            if queued_roots:
                i = self._queued_root_id(i)
            if i is None or i.startswith(_helper.QUEUE_PREFIX):
                continue
            ids.extend(self._chain_ids_for_step(i))
        return [
            i for i in dict.fromkeys(ids)
            if not i.startswith(("chain:", "group:", "jobgroup:", PENDING_PREFIX))
        ]

    def _ordered_ids(self, ids):
        """ids in on-screen row order; ids without a visible row trail in
        their given order."""
        pos = {}
        for i, r in enumerate(self.rows):
            pos.setdefault(r["id"], i)
        ids = list(dict.fromkeys(ids))
        visible = sorted((i for i in ids if i in pos), key=pos.__getitem__)
        return visible + [i for i in ids if i not in pos]

    def _action_add_to_group(self):
        """Ctrl-G: add the selected jobs (or the one under the cursor) to
        an existing group chosen from a fuzzy picker, put them in a new
        group (the picker's last row, name prefilled with the filter
        text), or remove them from their current group(s). With no
        groups to offer at all it goes straight to the new-group name
        prompt."""
        row = self._group_under_cursor()
        if row:
            return self._action_nest_group(row)
        ids = self._selected_job_ids(queued_roots=True)
        if not ids:
            self.flash_msg = "No jobs selected"
            return
        ids = self._ordered_ids(ids)
        idset = set(ids)
        source_gids = {
            g["id"] for g in self.groups if idset & set(g["jobs"])
        }
        candidates = [
            g for g in self.groups
            if not (g["jobs"] and set(g["jobs"]) <= idset)
        ]
        if not candidates and not source_gids:
            self._new_group_from_prompt(ids)
            return
        n = len(ids)
        plural = "s" if n != 1 else ""
        by_id = {j["_id"]: j.get("name") or j["_id"] for j in self.jobs}
        chain_at = {}
        for cname, step_ids in self._chains_by_name().items():
            if set(step_ids) <= idset:
                for i in step_ids:
                    chain_at[i] = (cname, step_ids)
        names = []
        listed = set()
        for i in ids:
            if i not in chain_at:
                names.append(by_id.get(i, i))
            elif chain_at[i][0] not in listed:
                cname, step_ids = chain_at[i]
                listed.add(cname)
                names.append(f"⛓ {cname} ({len(step_ids)} steps)")
        chain_n = self._chain_label_for_ids(ids)
        what = f"chain ({chain_n} steps)" if chain_n else f"{n} job{plural}"
        choice = self._pick_group(
            f"Add {n} job{plural} to group", candidates,
            allow_remove=bool(source_gids),
            names=names,
            allow_new=True,
        )
        if choice is None:
            return
        if isinstance(choice, tuple) and choice[0] == "new":
            self._new_group_from_prompt(ids, initial=choice[1])
            return

        new_groups = []
        for g in self.groups:
            remaining = [j for j in g["jobs"] if j not in idset]
            if isinstance(choice, dict) and g["id"] == choice["id"]:
                remaining = remaining + ids
            new_groups.append({**g, "jobs": remaining})
        new_groups, dropped = _helper.prune_empty_groups(new_groups)
        dropped = set(dropped)
        try:
            new_groups = self._save_groups(new_groups)
        except OSError as exc:
            self.flash_msg = f"Could not write groups.json: {exc}"
            return

        self.groups = new_groups
        self.expanded_groups = self.expanded_groups - dropped
        if isinstance(choice, dict):
            self.expanded_groups = self.expanded_groups | {choice["id"]}
        self._persist_expanded_groups()
        self.selected.clear()
        self._apply_state()
        if isinstance(choice, dict):
            self._select_by_id(f"jobgroup:{choice['id']}")
            self.flash_msg = f"Added {what} to {choice['name']!r}"
        else:
            self._select_by_id(ids[0])
            self.flash_msg = (
                f"Removed {what} from {len(source_gids)} group(s)"
            )

    @staticmethod
    def _picker_name_block(names, w, max_lines=8):
        """Screen lines listing `names` (wrapped), capped at `max_lines`
        with a trailing "… and N more" when some names are dropped."""
        blocks = []
        for name in names:
            chunks = wrap_cells(name, max(1, w - 4))
            blocks.append(
                ["  • " + chunks[0]] + ["    " + c for c in chunks[1:]]
            )
        if sum(len(b) for b in blocks) <= max_lines:
            return [line for b in blocks for line in b]
        lines = []
        shown = 0
        for b in blocks:
            if len(lines) + len(b) > max_lines - 1:
                break
            lines.extend(b)
            shown += 1
        lines.append(f"  … and {len(blocks) - shown} more")
        return lines

    def _pick_group(self, title, groups, allow_remove=False, names=(),
                    allow_new=False, remove_label=" ✕ Remove from current group ",
                    members_key="jobs", unit="job"):
        """Full-screen fuzzy picker over `groups`. Returns a group dict,
        "remove" (when allow_remove and the ✕ row is chosen),
        ("new", query) (when allow_new and the + row is chosen; `query`
        is the filter text at that moment) or None. The ✕ row is always
        first and the + row always last; neither is filtered out.
        `names` are listed under the title (the jobs being added)."""
        query = ""
        cursor = 0

        def build(matches):
            return (
                (["remove"] if allow_remove else [])
                + matches
                + (["new"] if allow_new else [])
            )

        while True:
            matches = filter_sort_groups(
                groups, query, self.group_picker_sort, self._group_label
            )
            entries = build(matches)
            cursor = max(0, min(cursor, len(entries) - 1))
            sort_mode = self.group_picker_sort
            other = GROUP_PICKER_SORTS[
                (GROUP_PICKER_SORTS.index(sort_mode) + 1)
                % len(GROUP_PICKER_SORTS)
            ]

            h, w, put = self._menu_frame()
            put(0, 0, f" {title}", curses.A_BOLD)
            name_lines = self._picker_name_block(names, w) if names else []
            k = len(name_lines)
            for i, line in enumerate(name_lines):
                put(
                    1 + i, 0, line, curses.color_pair(C_DIM) | curses.A_DIM
                )
            put(1 + k, 0, "─" * min(w, 60), curses.A_DIM)
            bar = f" > {query}"
            put(2 + k, 0, bar, curses.color_pair(C_GREEN))
            put(
                2 + k, display_width(bar),
                f"  {len(matches)} match(es)",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            put(
                3 + k, 0, f" sort: {sort_mode}  (Tab switches to {other})",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            name_w = min(40, max(
                (len(self._group_label(g)) for g in matches), default=0
            ))
            avail = max(1, h - 6 - k)
            scroll = max(0, cursor - avail + 1)
            for row_i, entry in enumerate(entries[scroll:scroll + avail]):
                if entry == "remove":
                    label = remove_label
                elif entry == "new":
                    label = " + New group… "
                else:
                    gname = self._group_label(entry)
                    if len(gname) > name_w:
                        gname = gname[:max(0, name_w - 1)] + "…"
                    count = len(entry[members_key])
                    label = (
                        f" {gname:<{name_w}} {count} {unit}"
                        f"{'s' if count != 1 else ''}  "
                        f"{_helper.format_date(entry.get('created', ''))}"
                    )
                attr = curses.A_REVERSE if scroll + row_i == cursor else 0
                put(5 + k + row_i, 0, label, attr)
            put(
                h - 1, 0,
                " Type to filter  ↑/↓=move  Tab=sort  Enter=pick  Esc=cancel",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()

            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return None
                if seq == _PASTE_SEQ:
                    self._paste_buf = None
                    continue
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    continue
                ch = decoded
            if (nav := menu_nav(ch, cursor, len(entries), avail)) is not None:
                cursor = nav
            elif ch == 9:
                current = (
                    entries[cursor] if entries and cursor < len(entries)
                    else None
                )
                self.group_picker_sort = other
                matches = filter_sort_groups(
                    groups, query, other, self._group_label
                )
                entries = build(matches)
                cursor = 0
                if current is not None:
                    for i, e in enumerate(entries):
                        if e is current or (
                            isinstance(e, dict) and isinstance(current, dict)
                            and e["id"] == current["id"]
                        ):
                            cursor = i
                            break
            elif ch in (10, curses.KEY_ENTER):
                if not entries:
                    return None
                entry = entries[cursor]
                if entry == "new":
                    return ("new", query)
                return entry
            elif ch in (127, 8, curses.KEY_BACKSPACE):
                query = query[:-1]
                cursor = 0
            elif ch == 21:
                query = ""
                cursor = 0
            elif 32 <= ch <= 126:
                query += chr(ch)
                cursor = 0

    PICK_FETCH_DEBOUNCE_SECS = 0.3
    _pick_fetch_thread = None

    def _fuzzy_pick(self, title, items, label, haystack, empty_hint="",
                    synthetic=None, fetch=None, ident=None, footer=None,
                    rank=False, sort_modes=(), sort_mode=None, sorter=None,
                    on_sort=None, modal=None):
        """Fuzzy picker: a centred box over the live dashboard (full
        screen when `modal` is False). `synthetic(query)` may return an extra
        entry shown first. `fetch(query)` (debounced, one in flight) appends
        remote rows after the fuzzy matches; `ident` dedupes them. `label`
        returns text or a list of (text, attr) segments. With `sort_modes`,
        Tab cycles them: `sorter(items, mode)` sets the base order and
        `on_sort(mode)` is told the new mode. Returns the chosen entry, or
        None on Esc."""
        if modal is None:
            modal = self.MODAL_MENUS
        query = ""
        cursor = 0
        relocate = None
        fetch_query_at = time.monotonic()
        fetched, fetched_for = [], None
        slot = {}
        self._pick_fetch_thread = None
        while True:
            if fetch is not None:
                thread = self._pick_fetch_thread
                if thread is not None and thread.is_alive():
                    pass
                else:
                    if "result" in slot:
                        fetched, fetched_for = slot.pop("result")
                    if not query:
                        fetched, fetched_for = [], None
                    elif (
                        query != fetched_for
                        and time.monotonic() - fetch_query_at >= self.PICK_FETCH_DEBOUNCE_SECS
                    ):
                        def run(q=query):
                            try:
                                rows = list(fetch(q) or [])
                            except Exception:
                                rows = []
                            slot["result"] = (rows, q)

                        self._pick_fetch_thread = threading.Thread(target=run, daemon=True)
                        self._pick_fetch_thread.start()
            extra = synthetic(query) if synthetic else None
            ordered = sorter(items, sort_mode) if sorter else items
            matches = [i for i in ordered if fuzzy_match(query, haystack(i))]
            if rank and query:
                matches = sorted(
                    matches, key=lambda i: fuzzy_rank(query, haystack(i))
                )
            seen = {ident(m) for m in matches} if ident else set()
            remote = [f for f in fetched if ident is None or ident(f) not in seen]
            entries = ([extra] if extra else []) + matches + remote
            cursor = max(0, min(cursor, len(entries) - 1))
            if relocate is not None:
                for i, e in enumerate(entries):
                    if e is relocate:
                        cursor = i
                        break
                relocate = None
            if sort_modes:
                next_sort = sort_modes[
                    (sort_modes.index(sort_mode) + 1) % len(sort_modes)
                ]

            if modal:
                self._paint_backdrop()
                h, w = self.scr.getmaxyx()
                cw = max(20, min(w - 4, 76))
                ch_rows = min(h - 2, len(entries) + 6 + (1 if sort_modes else 0))
                ch_rows = max(7, ch_rows)
                ox, oy = max(0, (w - cw) // 2), max(0, (h - ch_rows) // 2)
                blank = " " * cw
                for yy in range(ch_rows):
                    self._safe_addstr(oy + yy, ox, blank)
                edge = curses.A_DIM
                self._safe_addstr(oy, ox, "┌" + "─" * (cw - 2) + "┐", edge)
                self._safe_addstr(oy + ch_rows - 1, ox, "└" + "─" * (cw - 2) + "┘", edge)
                for yy in range(1, ch_rows - 1):
                    self._safe_addstr(oy + yy, ox, "│", edge)
                    self._safe_addstr(oy + yy, ox + cw - 1, "│", edge)
                inner = cw - 2
                top, foot = oy + 1, oy + ch_rows - 2
                self._modal_box = (oy, ox, ch_rows, cw)

                def put(yy, xx, text, attr=0):
                    self._safe_addstr(
                        top + yy, ox + 1 + xx, fit_cells(text, max(0, inner - xx)), attr
                    )
            else:
                self.scr.erase()
                h, w = self.scr.getmaxyx()
                cw, inner, top, ox = w, w, 0, 0
                foot = h - 1
                self._modal_box = None

                def put(yy, xx, text, attr=0):
                    self._safe_addstr(yy, xx, text, attr)

            put(0, 0, f" {title}", curses.A_BOLD)
            put(1, 0, "─" * min(inner, 60), curses.A_DIM)
            bar = f" > {query}"
            put(2, 0, bar, curses.color_pair(C_GREEN))
            put(
                2, display_width(bar), f"  {len(entries)} match(es)",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            if sort_modes:
                put(
                    3, 0, f" sort: {sort_mode}  (Tab switches to {next_sort})",
                    curses.color_pair(C_DIM) | curses.A_DIM,
                )
            avail = max(1, foot - top - 4)
            scroll = max(0, cursor - avail + 1)
            for row_i, entry in enumerate(entries[scroll:scroll + avail]):
                is_cur = scroll + row_i == cursor
                rendered = label(entry)
                if isinstance(rendered, str):
                    put(4 + row_i, 0, f" {rendered}", curses.A_REVERSE if is_cur else 0)
                    continue
                x = 1
                if is_cur:
                    put(4 + row_i, 0, " " * max(0, inner - 1), curses.A_REVERSE)
                for text, attr in rendered:
                    put(4 + row_i, x, text, attr | (curses.A_REVERSE if is_cur else 0))
                    x += display_width(text)
            self._pick_list_y = top + 4
            self._pick_avail = avail
            self._pick_scroll = scroll
            if not entries and empty_hint and not items:
                put(4, 0, f" {empty_hint}", curses.A_DIM)
            self._safe_addstr(
                foot, ox + (1 if modal else 0),
                fit_cells(
                    footer or " Type to filter  ↑/↓=move  Enter=toggle link  Esc=cancel",
                    inner,
                ),
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()

            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return None
                if seq == _PASTE_SEQ:
                    pasted = (self._paste_buf or "").strip().splitlines()
                    query += pasted[0].strip() if pasted else ""
                    self._paste_buf = None
                    cursor = 0
                    fetch_query_at = time.monotonic()
                    continue
                decoded = self.decode_escape_key(seq)
                if decoded is None:
                    continue
                ch = decoded
            if ch == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, bst = curses.getmouse()
                except curses.error:
                    continue
                if bst & curses.BUTTON4_PRESSED:
                    cursor = max(cursor - 3, 0)
                elif self._is_wheel_down(bst):
                    cursor = min(cursor + 3, max(0, len(entries) - 1))
                elif modal and bst & (
                    curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
                    | curses.BUTTON1_DOUBLE_CLICKED | curses.BUTTON3_CLICKED
                    | curses.BUTTON3_PRESSED
                ):
                    by, bx, bh, bw_ = self._modal_box
                    if not (by <= my < by + bh and bx <= mx < bx + bw_):
                        return None
                    idx = self._pick_scroll + my - self._pick_list_y
                    if (
                        my >= self._pick_list_y
                        and idx < min(len(entries), self._pick_scroll + self._pick_avail)
                        and bst & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
                                   | curses.BUTTON1_DOUBLE_CLICKED)
                    ):
                        return entries[idx]
                continue
            if ch == curses.KEY_DOWN:
                cursor = min(cursor + 1, len(entries) - 1)
            elif ch == curses.KEY_UP:
                cursor = max(cursor - 1, 0)
            elif ch in (curses.KEY_SF, 4):  # Shift+↓ / Ctrl-D
                cursor = min(cursor + 10, len(entries) - 1)
            elif ch in (curses.KEY_SR, 21):  # Shift+↑ / Ctrl-U
                cursor = max(cursor - 10, 0)
            elif ch == curses.KEY_NPAGE:
                cursor = min(cursor + avail, len(entries) - 1)
            elif ch == curses.KEY_PPAGE:
                cursor = max(cursor - avail, 0)
            elif ch == curses.KEY_HOME:
                cursor = 0
            elif ch == curses.KEY_END:
                cursor = max(0, len(entries) - 1)
            elif ch == 9 and sort_modes:
                relocate = entries[cursor] if entries else None
                sort_mode = next_sort
                if on_sort:
                    on_sort(sort_mode)
            elif ch in (10, curses.KEY_ENTER):
                return entries[cursor] if entries else None
            elif ch in (127, 8, curses.KEY_BACKSPACE):
                query = query[:-1]
                cursor = 0
                fetch_query_at = time.monotonic()
            elif ch == 21:
                query = ""
                cursor = 0
                fetch_query_at = time.monotonic()
            elif 32 <= ch <= 126:
                query += chr(ch)
                cursor = 0
                fetch_query_at = time.monotonic()

    def _pick_pr(self, title, candidates, linked_urls, suggested_urls=()):
        """Pick a PR (or paste a PR URL). Returns its canonical URL or None.
        ✓ = linked, ? = suggested via a shared Jira key."""
        def synthetic(query):
            m = PR_URL_RE.search(query)
            if not m:
                return None
            return {"url": canonical_pr_url(*m.groups()), "synthetic": True}

        def label(p):
            if p.get("synthetic"):
                return f"+ Link {p['url']}"
            mark = (
                "✓" if p["url"] in linked_urls
                else "?" if p["url"] in suggested_urls else " "
            )
            return f"{mark} {p['repo_short']}#{p['number']:<6} {p['title'][:60]}"

        def haystack(p):
            return f"{p['repo_short']}#{p['number']} {p['title']} {p.get('author', '')}"

        choice = self._fuzzy_pick(
            title, candidates, label, haystack,
            empty_hint="No PRs loaded — press 2 to open the PRs tab, "
                       "or paste a PR URL",
            synthetic=synthetic,
        )
        return choice["url"] if choice else None

    def _pick_job(self, title, candidates, linked_ids):
        """Pick a job from enriched `candidates`. Returns its id or None."""
        def label(e):
            mark = "✓" if e["id"] in linked_ids else " "
            glyph = "⛅" if e.get("backend") == "devin" else "  "
            return f"{mark} {e['state']:8s} {glyph} {e['id'][:8]}  {e['name']}"

        choice = self._fuzzy_pick(
            title, candidates, label,
            lambda e: f"{e['name']} {e['category']} {e['state']} {e['id']}",
        )
        return choice["id"] if choice else None

    def _action_new_group(self):
        """G: put the selected jobs (or the job under the cursor) into a
        new named job group. Membership is exclusive: the jobs leave any
        group they were in, and groups left empty are dropped. On a group
        header it wraps that group in a new parent group instead."""
        row = self._group_under_cursor()
        if row:
            if row.get("child_ids"):
                self.flash_msg = (
                    f"{row['name']!r} has subgroups — groups nest one level deep"
                )
                return
            g = next((x for x in self.groups if x["id"] == row["group_id"]), None)
            if g is not None:
                self._new_parent_group_from_prompt(g)
            return
        ids = self._selected_job_ids(queued_roots=True)
        if not ids:
            self.flash_msg = "No jobs selected"
            return
        self._new_group_from_prompt(ids)

    def _new_parent_group_from_prompt(self, g, initial=""):
        """Ask for a name and make a jobless group that becomes `g`'s parent."""
        name = self._input_prompt("New parent group name", initial=initial)
        name = name.strip() if name else ""
        if not name:
            return
        if any(x["name"].lower() == name.lower() for x in self.groups):
            self.flash_msg = f"A group named {name!r} already exists"
            return
        new = _helper.new_group(name, [])
        new_groups, dropped = _helper.prune_empty_groups([
            {**x, "parent": new["id"]} if x["id"] == g["id"] else x
            for x in self.groups
        ] + [new])
        merged = self._write_groups_or_flash(new_groups)
        if merged is None:
            return
        self.groups = merged
        self.expanded_groups = (self.expanded_groups - set(dropped)) | {new["id"], g["id"]}
        self._persist_expanded_groups()
        self._apply_state()
        self._select_by_id(f"jobgroup:{new['id']}")
        self.flash_msg = f"Created group {name!r} around {g['name']!r}"

    def _action_nest_group(self, row):
        """Ctrl-G on a group header: nest it under another top-level group,
        or un-nest it. Groups nest one level deep."""
        g = next((x for x in self.groups if x["id"] == row["group_id"]), None)
        if g is None:
            return
        if any(x.get("parent") == g["id"] for x in self.groups):
            self.flash_msg = (
                f"{g['name']!r} has subgroups — groups nest one level deep"
            )
            return
        candidates = [
            x for x in self.groups if not x.get("parent") and x["id"] != g["id"]
        ]
        if not candidates and not g.get("parent"):
            self._new_parent_group_from_prompt(g)
            return
        choice = self._pick_group(
            f"Nest group {g['name']!r} under", candidates,
            allow_remove=bool(g.get("parent")),
            names=[self._group_label(g)],
            allow_new=True,
            remove_label=" ✕ Un-nest (make top-level) ",
        )
        if choice is None:
            return
        if isinstance(choice, tuple) and choice[0] == "new":
            self._new_parent_group_from_prompt(g, initial=choice[1])
            return
        dropped = []
        if choice == "remove":
            new_groups, dropped = _helper.prune_empty_groups([
                {k: v for k, v in x.items() if k != "parent"}
                if x["id"] == g["id"] else x
                for x in self.groups
            ])
            flash = f"Un-nested {g['name']!r}"
        else:
            new_groups, dropped = _helper.prune_empty_groups([
                {**x, "parent": choice["id"]} if x["id"] == g["id"] else x
                for x in self.groups
            ])
            flash = f"Nested {g['name']!r} under {choice['name']!r}"
        merged = self._write_groups_or_flash(new_groups)
        if merged is None:
            return
        self.groups = merged
        self.expanded_groups = self.expanded_groups - set(dropped)
        if choice != "remove":
            self._expand_group(choice["id"])
        self._persist_expanded_groups()
        self._apply_state()
        self._select_by_id(f"jobgroup:{g['id']}")
        self.flash_msg = flash

    def _group_label(self, g):
        parent = next(
            (x for x in self.groups if x["id"] == g.get("parent")), None
        )
        return f"{parent['name']} › {g['name']}" if parent else g["name"]

    def _new_group_from_prompt(self, ids, initial=""):
        """Ask for a group name (prefilled with `initial`) and move `ids`
        into a new group of that name. Blank or Esc does nothing; a
        case-insensitive duplicate name is refused with a flash."""
        name = self._input_prompt("New group name", initial=initial)
        name = name.strip() if name else ""
        if not name:
            return
        if any(g["name"].lower() == name.lower() for g in self.groups):
            self.flash_msg = f"A group named {name!r} already exists"
            return

        moved = set(ids)
        new_groups = [
            {**g, "jobs": [j for j in g["jobs"] if j not in moved]}
            for g in self.groups
        ]
        g = _helper.new_group(name, self._ordered_ids(ids))
        new_groups, dropped = _helper.prune_empty_groups(new_groups)
        dropped = set(dropped)
        new_groups.append(g)
        try:
            new_groups = self._save_groups(new_groups)
        except OSError as exc:
            self.flash_msg = f"Could not write groups.json: {exc}"
            return

        self.groups = new_groups
        self.expanded_groups = (self.expanded_groups - dropped) | {g["id"]}
        self._persist_expanded_groups()
        self.selected.clear()
        self._apply_state()
        self._select_by_id(f"jobgroup:{g['id']}")
        n = len(g["jobs"])
        self.flash_msg = f"Created group {name!r} ({n} job{'s' if n != 1 else ''})"

    def _action_pin_jobs(self):
        """
        p: toggle pins on the current/selected job(s). Newly pinned jobs
        jump straight to the top of the list (pinned-first sorting); the
        cursor follows the job it was on. A chain step (cursor or
        selected) always acts on its whole chain — chains pin/unpin as a
        group, never one step at a time. A group header toggles the
        group's own pinned flag in groups.json; member jobs are untouched.
        """
        ids = [
            i for i in self._get_action_ids_wholechain()
            if not i.startswith(("chain:", "group:", "jobgroup:"))
        ]
        if not ids:
            self.flash_msg = "No jobs selected"
            return

        chain_steps = self._chain_label_for_ids(ids)

        group = self._group_under_cursor()
        new_groups = None
        new_pins = self.pins
        if group:
            gid = group["group_id"]
            to_pin = not any(
                g.get("pinned") for g in self.groups if g["id"] == gid
            )
            if to_pin:
                new_groups = [
                    {**g, "pinned": True} if g["id"] == gid else g
                    for g in self.groups
                ]
            else:
                new_groups = [
                    {k: v for k, v in g.items() if k != "pinned"}
                    if g["id"] == gid else g
                    for g in self.groups
                ]
            merged = self._write_groups_or_flash(new_groups)
            if merged is None:
                return
            new_groups = merged
        else:
            to_unpin = [i for i in ids if i in self.pin_set]
            to_pin = [i for i in ids if i not in self.pin_set]
            new_pins = [p for p in self.pins if p not in to_unpin] + to_pin
            pins_file = self.jobs_dir / "pins.json"
            with open(pins_file, "w") as f:
                json.dump(new_pins, f)

        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        self._apply_state(pins=new_pins, groups=new_groups)
        if keep_id:
            for i, r in enumerate(self.rows):
                if r["id"] == keep_id:
                    self.cursor = i
                    break
            self._clamp_scroll()

        if group:
            verb = "Pinned" if to_pin else "Unpinned"
            self.flash_msg = f"{verb} group {group['name']!r}"
        elif to_pin and to_unpin:
            self.flash_msg = (
                f"Pinned {len(to_pin)}, unpinned {len(to_unpin)} job(s)"
            )
        elif to_pin and chain_steps:
            self.flash_msg = f"Pinned chain ({chain_steps} steps)"
        elif to_pin:
            self.flash_msg = f"Pinned {len(to_pin)} job(s) — moved to top"
        elif chain_steps:
            self.flash_msg = f"Unpinned chain ({chain_steps} steps)"
        else:
            self.flash_msg = f"Unpinned {len(to_unpin)} job(s)"

    def _action_done(self):
        """D: toggle the done mark (✅) on the cursor/selected job(s). A chain or
        group header marks every step / member; a single step marks only itself.
        When every target is already done the mark is cleared, else all are marked."""
        ids = [
            i for i in self._resolve_ids(self._get_action_ids())
            if not i.startswith(("chain:", "group:", "jobgroup:", "queued:"))
        ]
        if not ids:
            self.flash_msg = "No jobs selected"
            return
        mark = not all(self.sidecar.get(i, {}).get("done") for i in ids)
        for i in ids:
            meta = self.sidecar.setdefault(i, {})
            if mark:
                meta["done"] = True
            else:
                meta.pop("done", None)
        self._save_sidecar()
        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        self._rebuild_rows()
        if keep_id:
            for i, r in enumerate(self.rows):
                if r["id"] == keep_id:
                    self.cursor = i
                    break
            self._clamp_scroll()
        n = len(ids)
        self.flash_msg = (
            f"Marked {n} job(s) done" if mark else f"Cleared done on {n} job(s)"
        )

    # Importance tiers, lowest to highest. A job is "active" (3) when in
    # active.json, "current" (2) when in current.json, "pinned" (1) when
    # only in pins.json, else standard (0).
    TIER_NAMES = ("standard", "pinned", "current", "active")

    def _job_tier(self, jid):
        if jid in self.active_set:
            return 3
        if jid in self.current_set:
            return 2
        if jid in self.pin_set:
            return 1
        return 0

    def _group_tier(self, group_row):
        """The group's own tier from its flags in groups.json; member
        jobs' tiers are not considered."""
        rec = next(
            (g for g in self.groups if g["id"] == group_row["group_id"]), {}
        )
        return _group_flag_tier(rec)

    def _group_under_cursor(self):
        """The job-group header row under the cursor when nothing is
        selected, else None; tier actions treat it as one unit."""
        if self.selected or not self.rows:
            return None
        row = self.rows[self.cursor]
        if row["kind"] != ROW_JOBGROUP_HEADER or row.get("pr_url"):
            return None
        return row

    def _move_block_ids(self, row):
        if row["kind"] == ROW_CHAIN_HEADER:
            return list(row["step_ids"])
        if row["kind"] == ROW_JOBGROUP_HEADER:
            return list(row["member_ids"])
        return [row["id"]]

    def _move_target_row(self, delta):
        """(row, why): first row past the cursor row, in direction delta, at
        its indent or shallower; nested rows and decoration are skipped."""
        indent = self.rows[self.cursor].get("indent", 0)
        i = self.cursor + delta
        while 0 <= i < len(self.rows):
            r = self.rows[i]
            if r["kind"] in (ROW_SEPARATOR, ROW_JOB_PR) or r.get("indent", 0) > indent:
                i += delta
                continue
            if r["kind"] == ROW_GROUP_HEADER:
                return None, "Can't move past the section"
            if r.get("indent", 0) < indent:
                return None, "Jobs stay inside their group"
            return r, ""
        return None, "Already at the " + ("top" if delta < 0 else "bottom")

    def _action_move(self, delta):
        """
        < / > (Ctrl-↑/↓ alias): move the row under the cursor (job, chain or group block)
        one slot within its importance tier, then switch to sort:manual so
        the order is kept in order.json.
        """
        if self.selected:
            self.flash_msg = "Move works on one row — deselect first"
            return
        if not self.rows or self.cursor >= len(self.rows):
            return
        row = self.rows[self.cursor]
        kind = row["kind"]
        if kind == ROW_QUEUED:
            if self._queued_move(row["qid"], delta):
                self._queued_reload_to(row["id"])
            return
        if kind == ROW_CHAIN_STEP:
            self.flash_msg = "Chain steps keep their step order"
            return
        if kind not in (
            ROW_JOB, ROW_CHAIN_HEADER, ROW_JOBGROUP_HEADER, ROW_JOBGROUP_MEMBER
        ):
            return
        target, why = self._move_target_row(delta)
        if target is None:
            self.flash_msg = why
            return
        if not row.get("indent", 0):
            tier = 2 if row.get("current") else 1 if row.get("pinned") else 0
            target_tier = (
                2 if target.get("current") else 1 if target.get("pinned") else 0
            )
            if tier != target_tier:
                self.flash_msg = (
                    f"{self.TIER_NAMES[tier].capitalize()} jobs stay "
                    f"{'above' if tier > target_tier else 'below'} "
                    f"{self.TIER_NAMES[target_tier]} ones"
                )
                return

        block = self._move_block_ids(row)
        target_block = self._move_block_ids(target)
        ids = self._sorted_job_ids(SORT_MODES[self.sort_idx])
        ids = [i for i in ids if i not in block]
        spots = [ids.index(i) for i in target_block if i in ids]
        if not spots:
            return
        at = min(spots) if delta < 0 else max(spots) + 1
        ids[at:at] = block
        if not self._write_order(ids):
            return
        word = "up" if delta < 0 else "down"
        if SORT_MODES[self.sort_idx] != "manual":
            self.sort_idx = SORT_MODES.index("manual")
            self._persist_view_mode()
            self.flash_msg = f"Moved {word} · sort is now manual (s/Tab cycles)"
        else:
            self.flash_msg = f"Moved {word}"
        self._rebuild_rows()
        self._select_by_id(row["id"])
        self._clamp_scroll()

    def _action_tier(self, delta):
        """
        +/-: promote or demote the cursor/selected job(s) one importance
        tier (standard → pinned → current → active, and back). A current
        job is also kept pinned, and an active job is also kept current
        and pinned, so demoting it lands on the next tier down. A
        chain step (cursor or selected) always acts on its whole chain —
        chains move between tiers as a group, never one step at a time.
        On a group header only the group's own active/current/pinned
        flags change; member jobs are never touched.
        """
        ids = [
            i for i in self._get_action_ids_wholechain()
            if not i.startswith(("chain:", "group:", "jobgroup:"))
        ]
        if not ids:
            self.flash_msg = "No jobs selected"
            return

        chain_steps = self._chain_label_for_ids(ids)

        group = self._group_under_cursor()
        new_groups = None
        if group:
            top = self._group_tier(group)
            target = max(0, min(3, top + delta))
            if target == top:
                self.flash_msg = f"Already {self.TIER_NAMES[top]}"
                return
            gid = group["group_id"]
            drop = (
                {"active", "current", "pinned"} if target == 0 else
                {"active", "current"} if target == 1 else
                {"active"} if target == 2 else
                set()
            )
            flags = (
                {} if target == 0 else
                {"pinned": True} if target == 1 else
                {"current": True, "pinned": True} if target == 2 else
                {"active": True, "current": True, "pinned": True}
            )
            new_groups = [
                {**{k: v for k, v in g.items() if k not in drop}, **flags}
                if g["id"] == gid else g
                for g in self.groups
            ]
            merged = self._write_groups_or_flash(new_groups)
            if merged is None:
                return
            new_groups = merged

        pins = list(self.pins)
        current = list(self.current)
        active = list(self.active)
        changed = Counter()
        for jid in () if group else ids:
            old = self._job_tier(jid)
            new = max(0, min(3, old + delta))
            if new == old:
                continue
            if new >= 1 and jid not in pins:
                pins.append(jid)
            if new == 0 and jid in pins:
                pins.remove(jid)
            if new >= 2 and jid not in current:
                current.append(jid)
            if new < 2 and jid in current:
                current.remove(jid)
            if new == 3 and jid not in active:
                active.append(jid)
            if new < 3 and jid in active:
                active.remove(jid)
            changed[self.TIER_NAMES[new]] += 1

        if not group and not changed:
            edge = "active" if delta > 0 else "standard"
            self.flash_msg = f"Already {edge}"
            return

        if not group:
            with open(self.jobs_dir / "pins.json", "w") as f:
                json.dump(pins, f)
            self._write_current(current)
            self._write_active(active)

        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.selected.clear()
        self._apply_state(pins=pins, current=current, active=active, groups=new_groups)
        if keep_id:
            self._select_by_id(keep_id)

        verb = "Promoted" if delta > 0 else "Demoted"
        summary = ", ".join(
            f"{n} to {tier}" for tier, n in changed.items()
        )
        if group:
            self.flash_msg = (
                f"{verb} group {group['name']!r} to {self.TIER_NAMES[target]}"
            )
        elif chain_steps and len(changed) == 1 and sum(changed.values()) == chain_steps:
            self.flash_msg = f"{verb} chain ({chain_steps} steps) to {next(iter(changed))}"
        else:
            self.flash_msg = f"{verb} {summary}"

    def _action_archive(self):
        ids = self._resolve_ids(self._get_action_ids())
        eligible = []
        devin_open = False
        for row in self.rows:
            if (
                row["id"] not in ids
                or row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER)
            ):
                continue
            if row.get("backend") == "devin" and row.get("state") != "stopped":
                devin_open = True
            elif row.get("state") in TERMINAL_STATES:
                eligible.append(row)
        if not eligible:
            self.flash_msg = (
                "Stop the Devin session before archiving it" if devin_open
                else "No terminal-state jobs selected"
            )
            return

        items = [
            f"{r['id'][:8]}  {r['state']:8s}  "
            f"{'[devin] ' if r.get('backend') == 'devin' else ''}"
            f"{r['name'][:40]}"
            for r in eligible
        ]
        if not self._confirm(
            f"Archive {len(eligible)} job(s)?", items
        ):
            return

        if any(r.get("backend") != "devin" for r in eligible):
            self.archive_dir.mkdir(parents=True, exist_ok=True)
        count = 0
        for row in eligible:
            jid = row["id"]
            if row.get("backend") == "devin":
                self._archive_devin_row(row)
                count += 1
                continue
            job_dir = self.jobs_dir / jid
            if not job_dir.exists():
                continue

            name = given_name(row)
            date_str = row["date_display"]
            cat = row["category"]

            import re
            clean = re.sub(r"^\d{2}-\d{2}-\d{2}\s+", "", name)
            clean = re.sub(r"^\[\d{4}-\d{2}-\d{2}\]\s+", "", clean)
            clean = re.sub(r"^\[[\w-]+\]\s*", "", clean)
            clean = re.sub(r"^\[[\w-]+\]\s*", "", clean)
            archived_name = f"{date_str}"
            if cat:
                archived_name += f" [{cat}]"

            chain_m = _helper.match_chain(clean)
            if chain_m:
                n, total = chain_m.group(2), chain_m.group(3)
                chain_title = chain_m.group(1).strip()
                step_rest = re.sub(
                    r"^(?:Step\s*)?\d+\s*[—–\-:]\s*", "",
                    chain_m.group(4),
                ).strip()
                if step_rest:
                    archived_name += (
                        f" {n}/{total}: {chain_title} — {step_rest}"
                    )
                else:
                    archived_name += f" {n}/{total}: {chain_title}"
            else:
                archived_name += f" {clean}"

            if jid not in self.sidecar:
                self.sidecar[jid] = {}
            self.sidecar[jid]["originalName"] = name
            from datetime import datetime, timezone
            self.sidecar[jid]["archivedAt"] = (
                datetime.now(timezone.utc).isoformat()
            )
            if cat and not self.sidecar[jid].get("category"):
                self.sidecar[jid]["category"] = cat

            state_file = job_dir / "state.json"
            with open(state_file) as f:
                sdata = json.load(f)
            sdata["name"] = archived_name
            with open(state_file, "w") as f:
                json.dump(sdata, f, indent=2, ensure_ascii=False)

            import shutil
            dst = self.archive_dir / jid
            shutil.move(str(job_dir), str(dst))

            log_entry = (
                f"{datetime.now(timezone.utc).isoformat()} "
                f"ARCHIVE {jid} \"{name}\" -> "
                f"\"{archived_name}\"\n"
            )
            with open(self.archive_log, "a") as f:
                f.write(log_entry)
            count += 1

        _helper.prune_jira_links(self.sidecar, [r["id"] for r in eligible])
        self._save_sidecar()
        self.selected.clear()
        self.reload(force_devin=True)
        self.flash_msg = f"Archived {count} job(s)"

    def _archive_devin_row(self, row):
        meta = self.sidecar.setdefault(row["id"], {})
        meta["backend"] = "devin"
        meta["archivedAt"] = datetime.datetime.now(
            datetime.timezone.utc
        ).isoformat()
        meta.setdefault("originalName", given_name(row))
        if row.get("category") and not meta.get("category"):
            meta["category"] = row["category"]
        for key in _helper.JIRA_LINK_KEYS:
            meta.pop(key, None)

    def _action_unpin(self):
        ids = self._resolve_ids(self._get_action_ids())
        pinned_ids = [i for i in ids if i in self.pin_set]
        if not pinned_ids:
            self.flash_msg = "No pinned jobs selected"
            return

        items = []
        for row in self.rows:
            if row["id"] in pinned_ids:
                items.append(
                    f"{row['id'][:8]}  {row['name'][:45]}"
                )
        if not self._confirm(
            f"Unpin {len(pinned_ids)} job(s)?", items
        ):
            return

        new_pins = [p for p in self.pins if p not in pinned_ids]
        pins_file = self.jobs_dir / "pins.json"
        with open(pins_file, "w") as f:
            json.dump(new_pins, f)

        self.selected.clear()
        self._apply_state(pins=new_pins)
        self.flash_msg = f"Unpinned {len(pinned_ids)} job(s)"

    def _save_sidecar(self):
        """Write self.sidecar under the shared lock, first folding in entries the
        queue watcher added for jobs this dash has not loaded yet."""
        seen = getattr(self, "_sidecar_seen", None)
        if seen is None:
            seen = self._sidecar_seen = set()
        with _helper.meta_lock(self.jobs_dir):
            for jid, meta in _helper.load_sidecar(self.sidecar_path).items():
                if jid not in seen:
                    self.sidecar.setdefault(jid, meta)
            seen.update(self.sidecar)
            _helper.save_sidecar(self.sidecar_path, self.sidecar)

    def _save_groups(self, new_groups):
        """Write new_groups under the shared lock, keeping job ids the queue
        watcher appended to a group since this dash last loaded it. Returns the
        list actually written."""
        seen = getattr(self, "_groups_seen", None)
        if seen is None:
            seen = self._groups_seen = {}
        with _helper.meta_lock(self.jobs_dir):
            on_disk = {g["id"]: g for g in _helper.read_groups(self.jobs_dir)}
            merged = []
            for g in new_groups:
                disk = on_disk.get(g["id"])
                if disk:
                    known = seen.get(g["id"], set())
                    extra = [j for j in disk["jobs"]
                             if j not in known and j not in g["jobs"]]
                    if extra:
                        g = {**g, "jobs": g["jobs"] + extra}
                merged.append(g)
            seen.clear()
            seen.update({g["id"]: set(g["jobs"]) for g in merged})
            _helper.write_groups(self.jobs_dir, merged)
        return merged

    def _write_groups_or_flash(self, new_groups):
        """Write groups.json; flash and return None when it fails, else the
        list written."""
        try:
            return self._save_groups(new_groups)
        except OSError as exc:
            self.flash_msg = f"Could not write groups.json: {exc}"
            return None

    def _prune_groups(self, gone_ids):
        """Drop deleted jobs from groups.json (and groups left empty).
        Best effort: the jobs are already gone, so a write error is ignored."""
        gone = set(gone_ids)
        if not gone or not any(gone & set(g["jobs"]) for g in self.groups):
            return
        new_groups, dropped = _helper.prune_empty_groups([
            {**g, "jobs": [j for j in g["jobs"] if j not in gone]}
            for g in self.groups
        ])
        dropped = set(dropped)
        try:
            merged = self._save_groups(new_groups)
        except OSError:
            return
        self.groups = merged
        self.expanded_groups = self.expanded_groups - dropped
        self._persist_expanded_groups()

    def _rename_group(self, row):
        if row.get("pr_url"):
            self.flash_msg = "PR groups follow the PR — use L to change links"
            return
        new = self._input_prompt("Rename group", initial=row["name"])
        new = new.strip() if new else ""
        if not new:
            return
        if new == row["name"]:
            self.flash_msg = "Name unchanged"
            return
        gid = row["group_id"]
        if any(
            g["id"] != gid and g["name"].lower() == new.lower()
            for g in self.groups
        ):
            self.flash_msg = f"A group named {new!r} already exists"
            return
        new_groups = [
            {**g, "name": new} if g["id"] == gid else g for g in self.groups
        ]
        merged = self._write_groups_or_flash(new_groups)
        if merged is None:
            return
        self.groups = merged
        self._apply_state()
        self._select_by_id(row["id"])
        self.flash_msg = f"Renamed group → {new[:50]}"

    def _dissolve_group(self, row):
        if row.get("pr_url"):
            self.flash_msg = "PR groups follow the PR — use L to change links"
            return
        n = len(row["member_ids"])
        by_id = {j["_id"]: j for j in self.jobs}
        items = []
        for jid in row["member_ids"]:
            if jid not in by_id:
                continue
            e = enrich_job(by_id[jid], self.sidecar, self.pin_set,
                           self.current_set, self.active_set, self.mem_map,
                           activity_map=self.activity_map)
            items.append(f"{jid[:8]}  {e['state']:8s}  {e['name'][:40]}")
        gid = row["group_id"]
        k = len(row.get("child_ids") or [])
        subgroups = f", {k} subgroup{'s' if k != 1 else ''} move to top level" if k else ""
        if not self._confirm(
            f"Dissolve group {row['name']!r}? ({n} jobs are kept{subgroups})", items
        ):
            return
        new_groups, dropped = _helper.prune_empty_groups([
            {k_: v for k_, v in g.items() if k_ != "parent"}
            if g.get("parent") == gid else g
            for g in self.groups if g["id"] != gid
        ])
        merged = self._write_groups_or_flash(new_groups)
        if merged is None:
            return
        self.groups = merged
        self.expanded_groups = self.expanded_groups - {gid} - set(dropped)
        self._persist_expanded_groups()
        self._apply_state()
        self._select_by_id(row["member_ids"][0])
        self.flash_msg = (
            f"Dissolved group {row['name']!r} ({n} job{'s' if n != 1 else ''})"
        )

    def _action_rename(self):
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row.get("kind") == ROW_JOBGROUP_HEADER:
            self._rename_group(row)
            return
        if row.get("kind") == ROW_CHAIN_HEADER:
            self._rename_chain(row)
            return
        if row.get("kind") == ROW_QUEUED:
            if self._queued_rename(row["qid"], row["name"]):
                self._queued_reload_to(row["id"])
            return
        if row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
            return
        jid = row["id"]

        new_name = self._input_prompt(
            f"Rename {jid[:8]}", initial=given_name(row),
        )
        if not new_name:
            return

        if row.get("backend") == "devin":
            problem = self._write_devin_name(jid, new_name)
        else:
            problem = self._write_job_name(jid, new_name)
        if problem:
            self.flash_msg = problem
            return

        self.reload()
        self._select_by_id(jid)
        self.flash_msg = f"Renamed → {new_name[:50]}"

    def _write_job_name(self, jid, new_name):
        """
        Write new_name into the job's state.json and note the rename in
        the sidecar (original name, timestamp, [CAT] prefix). Returns None
        on success, else the flash message explaining why nothing changed.
        """
        state_file = self.jobs_dir / jid / "state.json"
        if not state_file.exists():
            return "state.json not found"

        try:
            with open(state_file) as f:
                sdata = json.load(f)
        except (OSError, json.JSONDecodeError):
            return "Failed to read state.json"

        old_name = sdata.get("name", "")
        if old_name == new_name:
            return "Name unchanged"

        sdata["name"] = new_name
        sdata["nameSource"] = "user"
        with open(state_file, "w") as f:
            json.dump(sdata, f, indent=2, ensure_ascii=False)

        if jid not in self.sidecar:
            self.sidecar[jid] = {}
        self.sidecar[jid].setdefault("originalName", old_name)
        from datetime import datetime, timezone
        self.sidecar[jid]["renamedAt"] = (
            datetime.now(timezone.utc).isoformat()
        )
        cat_match = re.match(r"^\[([A-Z0-9-]+)\]", new_name)
        if cat_match:
            self.sidecar[jid]["category"] = cat_match.group(1)
        self._save_sidecar()
        return None

    def _write_devin_name(self, jid, new_name):
        """
        Record a Devin session's display name in the sidecar only (Devin
        has no rename). Same None-or-flash-message contract as
        _write_job_name.
        """
        row = next((r for r in self.rows if r["id"] == jid), {})
        problem = _helper.write_devin_name(
            self.sidecar, jid, new_name, row.get("name", ""),
            row.get("cwd", ""),
        )
        if problem:
            return problem
        self._save_sidecar()
        return None

    def _rename_chain(self, row):
        """
        Ctrl-R on a chain header: rename the whole chain. The title part of
        every step's name is rewritten ("Old [n/m] rest" -> "New [n/m]
        rest") so the steps keep clustering under one header, the
        expanded/collapsed state follows the new name, and the cursor
        lands back on the renamed header.
        """
        old = row["name"]
        new = self._input_prompt("Rename chain", initial=old)
        if new is None:
            return
        new = new.strip()
        if not new or new == old:
            self.flash_msg = "Name unchanged"
            return

        renamed = 0
        failed = 0
        for jid in row.get("step_ids", []):
            state_file = self.jobs_dir / jid / "state.json"
            try:
                with open(state_file) as f:
                    step_name = json.load(f).get("name", "")
            except (OSError, json.JSONDecodeError):
                failed += 1
                continue
            new_step = rename_chain_step(step_name, new)
            if new_step == step_name:
                failed += 1
                continue
            if self._write_job_name(jid, new_step) is None:
                renamed += 1
            else:
                failed += 1

        if renamed == 0:
            self.flash_msg = "Rename failed: no step could be renamed"
            return

        if old in self.expanded_chains:
            self.expanded_chains.discard(old)
            self.expanded_chains.add(new)
        self.reload()
        self._persist_expanded()
        self._select_by_id(f"chain:{new}")
        msg = f"Renamed chain ({renamed} steps) → {new[:40]}"
        if failed:
            msg += f" ({failed} step(s) skipped)"
        self.flash_msg = msg

    def _pause_eligible_rows(self, ids):
        eligible = []
        for row in self.rows:
            if row["id"] not in ids:
                continue
            if row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
                continue
            if row.get("alive") or (row.get("backend") == "devin" and row.get("pid")):
                eligible.append(row)
        return eligible

    def _resume_rows(self, rows):
        """SIGCONT paused rows; a frozen process can't act on stop / SIGTERM or draw an attach."""
        if not rows:
            return []
        procs, children = _helper.read_process_table()
        return [
            r["id"] for r in rows
            if not _helper.resume_tree(r.get("backend", "claude"), r["pid"], procs, children)
        ]

    def _action_pause(self):
        if (self.rows and not self.selected
                and self.rows[self.cursor]["kind"] == ROW_QUEUED):
            self.flash_msg = "Queued job is not running yet"
            return
        ids = self._resolve_ids(self._get_action_ids())
        eligible = self._pause_eligible_rows(ids)
        paused = [r for r in eligible if r.get("state") == "paused"]
        running = [r for r in eligible if r.get("state") != "paused"]
        if running:
            targets, resuming = running, False
        elif paused:
            targets, resuming = paused, True
        else:
            self.flash_msg = "No running jobs to pause"
            return

        procs, children = _helper.read_process_table()
        act = _helper.resume_tree if resuming else _helper.pause_tree
        done = 0
        failed = []
        for row in targets:
            if act(row.get("backend", "claude"), row["pid"], procs, children) > 0:
                done += 1
            else:
                failed.append(row["id"][:8])

        self.selected.clear()
        self.reload(force_devin=True)
        if resuming:
            self.flash_msg = f"Resumed {done} job(s)"
        else:
            self.flash_msg = f"Paused {done} job(s) — Z resumes"
        if failed:
            self.flash_msg += f" — {len(failed)} not {'resumed' if resuming else 'paused'}: {failed[0]}"

    def _action_stop(self):
        if (self.rows and not self.selected
                and self.rows[self.cursor]["kind"] == ROW_QUEUED):
            self.flash_msg = "Queued job is not running — x removes it"
            return
        ids = self._resolve_ids(self._get_action_ids())
        live_rows = []
        for row in self.rows:
            if row["id"] not in ids:
                continue
            if row.get("kind") not in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER):
                continue
            if row.get("backend") == "devin":
                if row.get("pid"):
                    live_rows.append(row)
                continue
            if row.get("state") not in TERMINAL_STATES:
                live_rows.append(row)
            elif row.get("mem_kb"):
                live_rows.append(row)

        if not live_rows:
            self.flash_msg = "No running jobs selected"
            return

        items = [
            f"{r['id'][:8]}  {r['state']:8s}  "
            f"{'[devin] ' if r.get('backend') == 'devin' else ''}"
            f"{r['name'][:40]}"
            for r in live_rows
        ]
        if not self._confirm(
            f"Stop {len(live_rows)} job(s)? (claude stop / SIGTERM for devin)",
            items,
        ):
            return

        self._resume_rows([r for r in live_rows if r.get("state") == "paused"])
        stopped = 0
        still_running = []
        for row in live_rows:
            if row.get("backend") == "devin":
                if _helper.stop_devin_session(row["pid"]):
                    stopped += 1
                else:
                    still_running.append(row["id"][:8])
                continue
            try:
                subprocess.run(
                    ["claude", "stop", row["id"]],
                    capture_output=True, timeout=10,
                )
                stopped += 1
            except (subprocess.SubprocessError, FileNotFoundError):
                pass

        self.selected.clear()
        self.reload(force_devin=True)
        self.flash_msg = f"Stopped {stopped} job(s)"
        if still_running:
            self.flash_msg += (
                f" — {len(still_running)} still running: {still_running[0]}"
            )

    def _action_kill(self):
        if self.rows and not self.selected:
            row = self.rows[self.cursor]
            if row["kind"] == ROW_JOBGROUP_HEADER:
                self._dissolve_group(row)
                return
            if row["kind"] == ROW_QUEUED:
                self._remove_queued(row)
                return
        queued = [
            r for r in self.rows
            if r["kind"] == ROW_QUEUED and r["id"] in self.selected
        ]
        if queued:
            if not self._confirm(
                f"Remove {len(queued)} queued job(s)? (they will not run)",
                [r["name"][:60] for r in queued],
            ):
                return
            for r in queued:
                _helper.remove_queue_entry(self.jobs_dir, r["qid"])
            self.selected -= {r["id"] for r in queued}
            if not self.selected:
                self.reload()
                self.flash_msg = f"Removed {len(queued)} queued job(s)"
                return
        ids = self._resolve_ids(self._get_action_ids())
        eligible = []
        for row in self.rows:
            if (
                row["id"] in ids
                and row.get("kind") in (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER)
            ):
                eligible.append(row)

        if not eligible:
            self.flash_msg = "No jobs selected"
            return

        items = [
            f"{r['id'][:8]}  {r['state']:8s}  "
            f"{'[devin] ' if r.get('backend') == 'devin' else ''}"
            f"{r['name'][:40]}"
            for r in eligible
        ]
        if not self._confirm(
            f"Delete {len(eligible)} job(s)? (cannot undo)", items
        ):
            return

        self._resume_rows([r for r in eligible if r.get("state") == "paused"])
        deleted = 0
        deleted_ids = []
        failures = []
        sidecar_dirty = False
        for row in eligible:
            jid = row["id"]
            if row.get("backend") == "devin":
                if row.get("pid") and not _helper.stop_devin_session(row["pid"]):
                    failures.append(f"{jid[:8]}: still running (pid {row['pid']})")
                    continue
                try:
                    # devin rm prompts y/N without --force
                    res = subprocess.run(
                        [DEVIN_BIN, "rm", "--force", jid],
                        capture_output=True, text=True,
                        stdin=subprocess.DEVNULL, timeout=10,
                    )
                except (subprocess.SubprocessError, FileNotFoundError) as exc:
                    failures.append(f"{jid[:8]}: {exc}")
                    continue
                if res.returncode != 0:
                    err = (res.stderr or "").strip().splitlines()
                    failures.append(
                        f"{jid[:8]}: {err[0] if err else f'exit {res.returncode}'}"
                    )
                    continue
                deleted += 1
                deleted_ids.append(jid)
                _helper.remove_devin_lock(jid)
                if self.sidecar.pop(jid, None) is not None:
                    sidecar_dirty = True
                continue
            try:
                if row.get("state") not in TERMINAL_STATES:
                    subprocess.run(
                        ["claude", "stop", jid],
                        capture_output=True, timeout=10,
                    )
                subprocess.run(
                    ["claude", "rm", jid],
                    capture_output=True, timeout=10,
                )
                deleted += 1
                deleted_ids.append(jid)
            except (subprocess.SubprocessError, FileNotFoundError):
                pass

        if sidecar_dirty:
            self._save_sidecar()
        self._prune_groups(deleted_ids)
        _helper.prune_pr_links_cache(deleted_ids)
        self.selected.clear()
        self.reload(force_devin=True)
        self.flash_msg = f"Deleted {deleted} job(s)"
        if failures:
            self.flash_msg += f" — {len(failures)} failed: {failures[0]}"

    # ── Help overlay ──────────────────────────────────────────────────

    HELP_TABS = [
        ("Tabs", [
            ("1 / 2 / 3 / 4", "Jobs tab / PRs tab / Jira tab / Docker tab"),
            ("[ / ]", "Previous / next tab"),
            ("↑ (at the top)", "Focus the tab strip; ← / → pick a tab, Space / Enter switch to it, ↓ / Esc leave"),
        ]),
    ]

    HELP_PRS_SECTIONS = [
        ("PRs", [
            ("↑ / ↓", "Move cursor"),
            ("Ctrl-D / Ctrl-U", f"Jump {JUMP_ROWS} PRs down / up (Shift+↓/↑)"),
            ("PgUp / PgDn", "Page up / down"),
            ("Home / End", "Jump to first / last PR"),
            ("Enter / o / click", "Open the PR in the browser"),
            (".", "Actions menu for the selected PR(s) — or the job row under the cursor — with hotkeys; type to filter, Tab sorts by menu order / name / hotkey, Enter runs it"),
            ("O", "Open every PR awaiting your review (confirms first)"),
            ("R", "Dispatch an AI review job (/review-pr if installed, else /code-review) — confirms first"),
            ("n", "New job to fix the PR (/fix-pr-checks if installed): one PR opens the prompt editor pre-filled, a selection confirms and launches one job each; the job is linked to the PR (category FIX when registered)"),
            ("U", "Fix the PR until clean (/fix-pr-loop): loops over failing checks, review threads and a self-review until everything is green and resolved, asking in-session when something is ambiguous. Launches a Claude job (the skill is symlinked into .claude/skills); the . menu's 'as Devin' entry launches a Devin session instead. One PR opens the prompt editor pre-filled, a selection confirms and launches one each; linked to the PR (category FIX when registered)"),
            ("y", "Copy PR URL(s)"),
            ("s", "Open the PR's Slack review thread (💬 = one is known)"),
            ("v / click 💬", "View the PR's Slack review thread in a modal and reply from its chat box: Enter / a opens the reply editor (Enter sends, Shift-Enter newline, Esc discards); r refreshes, o opens it in Slack, y copies the link. Posts with your Slack user token (chat:write)"),
            ("d / click ±", "Review the PR inline: unified diff with the review threads under the lines they're on; ↑/↓ move a row cursor through the diff, n/p jump it between threads, ]/[ between files, Enter/e expands or collapses the current thread ([+]/[-] button is clickable), E toggles all, a replies in a mini chat box (Enter posts via gh, Shift-Enter newline, Esc discards), x resolves/reopens the thread, F / D launch a Claude job / Devin session pre-filled to address the current thread (prompt editor opens; job linked to the PR, category FIX when registered), U launches /fix-pr-loop for the whole PR (fix until clean), r refreshes, o opens in the browser, A approves (when you haven't yet)"),
            ("A", "Approve the PR under the cursor (optional comment; refused when you authored it or already approved) — also A inside the diff modal"),
            ("Space", "Select PRs for O/R/n/U/y/s and the pin keys"),
            ("", "Checks column: ✓ / ✗ / ● CI passed / failed / running · A / C / R review approved / changes requested / required · ! merge conflict · N⚑ unresolved review threads · green = mergeable, red = needs work, yellow = CI running"),
            ("/ or f", "Filter by repo, title, author or #number (-word excludes)"),
            ("r", "Re-fetch from GitHub (runs in the background)"),
            ("", "Shows the last fetched list instantly (~/.claude/aiw-agents-prs.json); a fresh fetch replaces it when it lands"),
            ("", f"(auto re-fetch every {PR_REFRESH_SECS}s; SB_AGENTS_PR_REFRESH_SECS overrides, 0 = off)"),
            ("", "Sections: My PRs, Assigned to me (issues), Review requested, Wider scope (involves you, deduped)"),
            ("", "Slack threads: any PR URL posted in the channels picked in Settings › PRs › Slack review channels (default: SB_AGENTS_REVIEW_CHANNELS in .env) (review-request posts win over plain mentions); kept in aiw-agents-slack-reviews.json and on the PR row in aiw-agents-prs.json"),
        ]),
        ("Prioritise", [
            ("!", "Toggle active (⭐, highest priority, hoisted above current)"),
            ("c", "Toggle current (🔥, hoisted to the top section)"),
            ("t or p", "Toggle pin (📌, hoisted to the top section)"),
            ("+ / -", "Promote / demote: regular → pinned → current → active"),
            ("", "Stored by URL in pr-pins.json next to pins.json; pins for PRs that disappear from GitHub are dropped on the next fetch"),
        ]),
        ("Linked jobs", [
            ("e / E", "Expand / collapse the jobs linked to a PR / to all PRs (toggles)"),
            ("←", "Collapse the PR's jobs (never expands)"),
            ("Enter / o / click", "On a job row: open the job in Claude (← returns here)"),
            ("v", "On a job row: peek at its transcript"),
            ("L", "Link a job to the selected PR(s) (fuzzy picker; ✓ = linked, Enter toggles); on a job row: unlink it"),
            ("", "Links come from: L, a PR URL or repo#N in the job's name or prompt, and PR URLs the job itself typed or ran (never tool output)"),
            ("", "Manual links and removed auto links are the prLinks / prUnlinks lists in aiw-agents-meta.json"),
            ("", "Scanned URLs are cached in ~/.claude/aiw-agents-pr-links.json (SB_AGENTS_PR_LINKS_CACHE overrides)"),
        ]),
        ("Elsewhere", [
            ("S", "Settings (username, tag colours, icons, columns, grouping cycle, group clustering, editor mode, name column, model, effort; type to filter)"),
            ("m", "Top processes by memory (system-wide)"),
            ("?", "This help"),
            ("/", "Search these shortcuts (-word excludes); Enter keeps the filter, Esc clears it"),
            ("q / Esc / Ctrl-C", "Quit (asks for confirmation)"),
        ]),
    ]

    HELP_JOBS_SECTIONS = [
        ("Find a job", [
            ("/ or f", "Search / filter by name, category, state, PR label (-word excludes)"),
            ("", "pr:none / pr:any / pr:MF#234 / pr:my-core#12 / pr:#234 / pr:<text> narrows by linked PR; the rest of the query is fuzzy text"),
            ("", "jira:none / jira:any / jira:PROJ-17456 / jira:PROJ narrows by linked Jira ticket (name, prompt, branch or L on the Jira tab)"),
            ("s or Tab", "Cycle sort (or click a column header; PRs sorts by first linked PR; Group is offered only while the Group column is shown) — all modes, or just your ★ pinned ones when any are pinned (Settings, or p in the Sort-by picker)"),
            ("↑ (at top row) / click the sort box", "Sort-by picker: choose date, name, category, state, age, run, mem, prs, group, manual; p pins a favourite (remembered)"),
            ("g", "Cycle grouping (all modes, or just your ★ pinned ones plus none when any are pinned) — set in Settings or by pinning in the Group-by picker"),
            ("b / click the group box", "Group-by picker: choose chain, pr, category, date, state; p pins a favourite (remembered)"),
            ("", "pr: one collapsible header per linked PR (open jobs first), jobs without a PR under \"No PR\"; collapsed headers are remembered"),
            ("click header / E", "category, date and state: click a section header to fold / unfold it (E toggles all); folded headers are remembered"),
            ("↑ / ↓", "Move cursor"),
            ("Ctrl-D / Ctrl-U", f"Jump {JUMP_ROWS} jobs down / up (Shift+↓/↑)"),
            ("PgUp / PgDn", "Page up / down"),
            ("Home / End", "Jump to top / bottom"),
            ("", "Shift+↓/↑, PgUp/PgDn and Home/End also work in every menu, picker and viewer"),
        ]),
        ("Open a job", [
            ("Enter / → / click", "Attach in Claude (← returns here)"),
            ("", "On a Devin row (⛅ in the left margin): resume it with `devin --resume`"),
            ("", "Inside a Devin job: wheel / PgUp scroll the output (also after it finished — reopening replays the transcript); wheel-down or PgDn back to the bottom, ← or q return to the live view; a second ← returns here"),
            ("v", "Peek at the transcript without leaving"),
            ("w", "Show the full name of the row under the cursor, wrapped onto extra lines — including the rest of the first prompt when the name was cut to 60 chars at creation (toggles; this session only)"),
            ("i", "View the job's original prompt in a scrollable modal (y copies it, Esc/q closes); when Settings shows prompts in the Name column, the given / generated name is shown first instead"),
            ("I", "Prompt history: scroll previously launched prompts (3 lines each), Enter/→ opens the job, v views the full prompt, / filters"),
            ("click [+] / [-]", "Expand / collapse a long name in place (also selects the row)"),
        ]),
        ("Chain accordions", [
            ("Enter / → / e", "Expand / collapse the chain under cursor"),
            ("E", "Expand / collapse all chains (toggles)"),
            ("←", "Collapse the chain (never expands)"),
            ("", "Expansion is remembered between sessions"),
        ]),
        ("Job groups", [
            ("G", "New group from the selected jobs (or the job under cursor)"),
            ("Ctrl-G", "Add selected jobs to a group (fuzzy picker; Tab sorts by date/name; last row makes a new group)"),
            ("", "In the picker, ✕ removes the jobs from their current group"),
            ("", "Chains move as a whole: G / Ctrl-G on any step (or a step queued behind the job) takes every step; the chain stays one accordion in the group and queued steps launch into it"),
            ("Ctrl-R (on header)", "Rename the group"),
            ("G (on header)", "Wrap the group in a new parent group (groups nest one level deep)"),
            ("Ctrl-G (on header)", "Nest the group under another group; ✕ in the picker un-nests it"),
            ("x (on header)", "Dissolve the group — jobs are kept; subgroups move to top level"),
            ("t/p (on header)", "Pin / unpin the group itself (members untouched); a pinned subgroup rises within its parent"),
            ("c, +/- (on header)", "Mark the group itself current (members untouched); a current subgroup rises within its parent, not the parent itself"),
            ("Enter / → / e / ←", "Expand / collapse a group, like chains"),
            ("", "n / N / Ctrl-N / Ctrl-Alt-N / d with a group highlighted: the new job joins that group"),
            ("", "Groups live in groups.json next to pins.json"),
            ("", "Settings → Cluster jobs by their group: off lists members flat with a Group column in every grouping mode"),
        ]),
        ("Section headers", [
            ("Enter / → / e", "Expand / collapse the category / date / state section under the cursor"),
            ("←", "Collapse the section (on a row inside it, collapses the section and lands on its header)"),
            ("E", "Expand / collapse every section, chain and group (toggles)"),
            ("", "Collapsed sections are remembered between sessions"),
        ]),
        ("PR links", [
            ("L", "Link the selected job(s) to a PR: fuzzy picker (✓ = linked, Enter toggles); paste a PR URL to link one outside the list"),
            ("P", "Open every PR linked to the job under the cursor"),
            ("R (PR row / pr: group / job with linked PRs)", "Dispatch an AI review job for that PR (/review-pr if installed, else /code-review) — confirms first; a job with several linked PRs asks which"),
            ("F (same rows)", "New job to fix that PR's failing checks and review comments (/fix-pr-checks if installed): prompt editor pre-filled, job linked to the PR (category FIX when registered)"),
            ("U (same rows)", "Fix that PR until clean via /fix-pr-loop (see the PRs tab help)"),
            ("J (same rows)", "Jump to that PR in the PRs tab (a job with several linked PRs asks which); bounces back if the PRs tab doesn't list it"),
            ("click [± diff] / [R review] / [F fix] / [U loop]", "Buttons at the right of an expanded PR row — same as d / R / F / U"),
            ("", "PRs column: how many PRs are linked; MF#234-style labels show once expanded"),
            ("e / click PRs cell", "Expand / collapse the job's linked PRs below it"),
            ("Enter / click (on a PR row)", "Open that PR in the browser"),
            ("d / v (on a PR row)", "Review that PR's diff and comment threads inline (same modal as d on the PRs tab)"),
            ("← (on a PR row)", "Collapse back to the job"),
            ("L (on a PR row)", "Unlink that PR from the job"),
            ("", "MF#234 = my-frontend #234, then CI ✓ / ✗ / ● (passed / failed / running, from the PRs tab fetch) and ~ / ? (link found in the transcript / suggested via Jira)"),
            ("", "Links come from: L, a PR URL or repo#N in the job's name or prompt, and PR URLs the job itself typed or ran (never tool output)"),
            ("", "Scanned URLs are cached in ~/.claude/aiw-agents-pr-links.json (SB_AGENTS_PR_LINKS_CACHE overrides)"),
        ]),
        ("Prioritise", [
            ("!", "Toggle active (⭐, highest priority, sorts above current)"),
            ("c", "Toggle current task (🔥, sorts to top)"),
            ("t or p", "Toggle pin (📌, sorts above regular)"),
            ("D", "Toggle done (✅ in the far-left column; a chain / group header marks every step / member; stored as done in aiw-agents-meta.json)"),
            ("+ / -", "Promote / demote: regular → pinned → current → active"),
            ("< / >", "Move the job (or chain / group) up / down within its tier — switches to sort:manual, remembered in order.json (also Ctrl-↑/↓ where the OS doesn't grab it)"),
        ]),
        ("Manage jobs", [
            (".", "Actions menu: every action for the job / chain / group under the cursor (or for the selection) with its hotkey; type to filter, Tab sorts by menu order / name / hotkey (remembered), Enter runs it"),
            ("Space", "Select for a bulk action"),
            ("n / Ctrl-N", "New background job (Claude; Settings › Open new jobs "
                  "opens it straight away)"),
            ("N / Ctrl-Alt-N", "New Devin session (runs in tmux; Enter opens it)"),
            ("d", "Duplicate: relaunch with the same prompt"),
            ("A", "Queue a Claude job to run after the job under the cursor finishes — the ↳ queued row sits under it; A on a queued row chains a sub-step (with jobs selected: waits for all of them)"),
            ("Ctrl-Alt-A", "Same, as a Devin session"),
            ("C", "Queue editor: tree of a job and everything queued behind it, with every queue edit in place"),
            ("H", "Run a chain file: pick a docs/prompts/*-prompt.md and start ./sb chain "
                  "--stop-on-fail on it, detached; its steps fold into one chain row"),
            ("Enter (on a queued row)", "Launch it now without waiting (also for failed or paused ones)"),
            ("x (on a queued row)", "Remove it from the queue (works on a selection of queued rows)"),
            ("p (on a queued row)", "Pause / resume it — the watcher skips paused rows and everything nested under them"),
            ("< / > (on a queued row)", "Reorder among its siblings"),
            ("Ctrl-R (on a queued row)", "Rename it ([CAT] prefix sets the category)"),
            ("i (on a queued row)", "Edit its prompt (the name is unchanged — Ctrl-R renames)"),
            ("v (on a queued row)", "Read-only view of the prompt and what it waits on"),
            ("B (on a queued row)", "Switch it between Claude and Devin"),
            ("Space (on a queued row)", "Select it for a bulk pause / remove"),
            ("", "Queued rows are flat and sequential: each runs after the one above it finishes, all at one level under their parent job"),
            ("", "Finished = done, stopped, final answer written, or idle and unchanged for 2 min (blocked jobs are waited on). A parent that failed holds the row (red failed — Enter launches anyway). A multi-parent row waits for all its parents"),
            ("", "Queued jobs live in queue.json next to pins.json; a detached `sb agents-cli queue-watch` process polls every 5s and skips paused entries; `sb agents-cli queue` lists them (--pause/--resume/--rm ID)"),
            ("↑ (at top row)", "Enter the sort / group boxes above the table — ←/→ switch box, Enter opens its picker, ↑ again reaches the models row (Claude model, effort, Devin model); ↓/Esc exits"),
            ("Ctrl-O (in editor)", "Pick model and effort level for this job launch — a Devin session's model when launching Devin (one-time override, does not change defaults)"),
            ("Ctrl-V (in editor)", "Attach the clipboard image to the prompt"),
            ("Ctrl-Y (in editor)", "Copy the whole prompt to the clipboard"),
            ("↑ (in editor, empty)", "Recall prior prompts (↓ back toward newest)"),
            ("Esc (in editor, vim mode)", "NORMAL mode: counts, hjkl/w/b/e/ge/{ }, x/X, d/c/y/gu/gU/g~ + motions & text objects (iw aw ip ap …), v/V, u, . — Esc again cancels"),
            ("", "Vim mode is a Settings (S) toggle; falls back to Claude Code's editorMode"),
            ("", "(mouse drag-select also works while the editor is open)"),
            ("Ctrl-R", "Rename (on a chain header: the whole chain)"),
            ("K", "Stop a running job (SIGTERM for a Devin session)"),
            ("Z", "Pause the job under the cursor or the selection — SIGSTOP on its processes, so no tokens or API calls while paused; Z again resumes where it left off (SIGCONT). Mixed selection: pauses the running ones; once all are paused, Z resumes them. Enter / K / x on a paused job resume it first"),
            ("a", "Archive (done / failed / stopped only; stop Devin first)"),
            ("x", "Delete (stops first if running)"),
            ("y", "Copy job name(s) to clipboard"),
        ]),
        ("State column", [
            ("", "Live: working = output landing now (incl. background subagents), idle = worker"),
            ("", "alive but quiet, blocked = waiting on you, stale = state file says active but"),
            ("", "no process. Age = time since last output."),
            ("", "paused = frozen with Z (the Claude session under the daemon's pty host; the host keeps answering the daemon so the job isn't respawned)."),
            ("", "Run = time the agent has actually been working (sum of its turns; waiting on you doesn't count)."),
        ]),
        ("Elsewhere", [
            ("r", "Refresh: re-read jobs from disk"),
            ("*", "Show jobs from all projects / only this project's. By default the table lists the jobs and Devin sessions launched from the current directory or a directory below it (jobs with no recorded directory always show); the job count in the title row names the scope. Remembered in the dash prefs (job_scope); also in Settings › General and the . menu"),
            ("", f"(the table also polls every {AUTO_REFRESH_SECS}s on its own)"),
            ("z", "Zombie view: idle / blocked / stale jobs (workers not producing output)"),
            ("S", "Settings (username, tag colours, icons, columns, grouping cycle, group clustering, editor mode, name column, model, effort; type to filter)"),
            ("m", "Top processes by memory (system-wide)"),
            ("?", "This help"),
            ("/", "Search these shortcuts (-word excludes); Enter keeps the filter, Esc clears it"),
            ("q / Esc / Ctrl-C", "Quit (asks for confirmation)"),
        ]),
        ]

    HELP_JIRA_SECTIONS = [
        ("List", [
            ("↑ / ↓", "Move to the previous / next row (group headers are rows too)"),
            ("← / →", "← folds the group (collapses an expanded ticket first); → unfolds it, or steps into the group from its header"),
            ("Tab / Shift-Tab", "Jump to the next / previous group header"),
            ("Ctrl-D / Ctrl-U", f"Jump {JUMP_ROWS} tickets down / up (Shift+↓/↑)"),
            ("PgUp / PgDn", "Page up / down"),
            ("Home / End", "Jump to the first / last row"),
            ("Space", "Select for a bulk action (Esc clears the selection)"),
            ("/ or f", "Filter by text (key, summary, labels, status, assignee, sprint); "
                       "tokens: type: pri: label: sprint:active|future|none|<name> proj: "
                       "pr:any|none job:any|none flag:any|none group:any|none|<name> is:mine|watched|ghost; "
                       "-word or -token excludes"),
            ("r", "Sync: fetch what changed since the last sync (also lifts an error block)"),
            ("R", "Full sync: re-read the columns file and the whole board"),
            ("", f"(auto-sync every {_jira.JIRA_REFRESH_SECS}s on this tab; SB_AGENTS_JIRA_REFRESH_SECS, 0 = off)"),
            ("", "Cache: ~/.claude/aiw-agents-jira.json (SB_AGENTS_JIRA_CACHE)"),
            ("", "Columns: ~/.claude/aiw-jira-columns.json (SB_AGENTS_JIRA_COLUMNS)"),
            ("", "Blocked = flagged tickets (real status after the summary); statuses outside the column map get their own group"),
            ("", "Row: 🔥/📌 KEY  summary  ✹ Bug ◆ Epic ↳ Sub-task  !!!/!!/! Blocker/Critical/Major (⚑ flagged)  age (◷ = stale)  PR label · ⚙N jobs (⚙N! = one blocked)"),
            ("", "↷ marks a ticket that left your board (reassigned or resolved); H hides it, see Change"),
        ]),
        ("Ticket", [
            ("Enter / click", "Ticket details: edit summary, priority, labels and the custom fields Jira allows; one Save = one PUT"),
            ("o", "Open the ticket(s) in the browser"),
            ("y", "Copy ticket key(s)"),
            ("Y", "Copy ticket URL(s)"),
            ("e / E", "Expand / collapse the description under the row, full width (E = every ticket)"),
            ("← on an expanded card", "Collapse it"),
            ("D", "Edit the description in the prompt editor (Jira wiki markup, saved with PUT)"),
            ("v", "Comments: newest 25, a = add one, r = refresh, G = end"),
        ]),
        ("Details", [
            ("↑ / ↓", "Previous / next field (the [ Save ] row is last)"),
            ("Enter", "Edit the field: prompt, picker, or toggle; on [ Save ] saves"),
            ("Space", "Toggle the highlighted checkbox / pick the highlighted radio option"),
            ("← / →", "Move between options (radio options are picked as you move)"),
            ("Ctrl-S", "Save every staged change in one PUT"),
            ("s / a / A", "Status menu / assignee picker / assign to me"),
            ("D / e / v", "Edit description / expand or collapse it / comments"),
            ("[ / ]", "Previous / next ticket in the group (asks before discarding)"),
            ("o / y", "Open in the browser / copy the key"),
            ("Esc", "Close (asks before discarding unsaved changes)"),
        ]),
        ("Change", [
            ("s / click [Status]", "Status menu: one row per destination (real transitions), Enter applies; selection → bulk after a confirm"),
            ("a", "Assignee picker: Me, Unassigned, recent people, then live Jira user search as you type"),
            ("A", "Assign to me (confirms when several are selected)"),
            ("H", "Hide a ghost or Done ticket until it changes on Jira"),
            ("", "Moving a ticket to In Progress / In Review adds it to the project's active sprint "
                 "(asks once per session; S → Jira → \"Add to active sprint\" toggles; a failure only flashes)"),
            ("", "Keep-visible 1: a ticket that leaves your board stays for this session (↷ ghost)"),
            ("", f"Keep-visible 2: after a restart it stays for the ghost TTL ({_jira.JIRA_GHOST_TTL_MINS} min default; S → Jira → Ghost TTL)"),
            ("", "Keep-visible 3: H hides it now; it comes back only when the ticket changes"),
        ]),
        ("Jobs & PRs", [
            ("n / Ctrl-N", "New job \"Implement <KEY>\" with the ticket as the prompt (editor pre-filled; a selection confirms and launches one job each); the job is linked to the ticket"),
            ("N / Ctrl-Alt-N", "Same, as a Devin session (cursor ticket)"),
            ("L", "Link / unlink a job to the ticket(s): fuzzy job picker, ✓ = linked; stored in the jobs sidecar"),
            ("P", "Open the PR(s) linked to the ticket(s) in the browser"),
            ("U", "Fix the ticket's linked PR until clean via /fix-pr-loop (asks which PR when several): Claude job linked to the PR and the ticket, category FIX when registered; '… as Devin' in the . menu runs it as a Devin session"),
            ("J", "Jump to the Jobs tab filtered to jira:<KEY>"),
            ("", "LINKS column: MC#2674✓A = first linked PR (repo abbrev#n, CI ✓/✗/●/·, review A/C, ⇡ merged; narrow terminals show PR✓); ⚙N = N linked jobs, ⚙N! when one is blocked; dim \"no PR\" on In Review tickets without a PR"),
            ("", "Links come from the Jira key in a job's name / prompt / checked-out branch and in a PR's title / branch; L overrides them"),
        ]),
        ("Prioritise", [
            ("!", "Mark active ⭐ — highest priority, hoisted above current; stored in jira-pins.json next to pins.json"),
            ("c", "Mark current 🔥 — hoisted to the top of its group; stored in jira-pins.json next to pins.json"),
            ("t / p", "Pin 📌 — hoisted under current"),
            ("+/-", "Promote / demote standard → pinned → current → active"),
            ("F", "Filter presets: project, sprint, type, scope — sets proj:/sprint:/type:/is: tokens, "
                  "remembered across restarts; Esc in the picker clears them"),
            ("x", "Fold / unfold the cursor row's group (a folded header shows its count and 🔥 tickets); "
                  "click a header to toggle it; stored in jira_collapsed_columns"),
            ("O", "Open the current 🔥 ticket(s) in the browser"),
            ("w", "Watch / unwatch the ticket(s): keeps a ticket on the board when it is not assigned to you "
                  "(@assignee on the row); unwatching a ticket that is not yours fades it out as a ↷ ghost"),
            ("W", "Watch a ticket by key or Jira URL (validated with one GET)"),
            ("", "Notifications: a status or assignee change on a watched / pinned / current ticket between "
                 "two syncs raises one desktop notification per ticket per 10 min (terminal-notifier, else "
                 "osascript); SB_AGENTS_JIRA_NOTIFY=0 or S → Jira → \"Notify…\" silences them"),
            ("", "Sort within a group: g / b, S → Jira → \"Sort within group\" or click sort: in the title row "
                 "(rank / priority / updated / created / group; 🔥 then 📌 always first; "
                 "group = each ticket group its own section above the status sections)"),
            ("", "Cues: key red = Blocker/Critical (!!! / !!), yellow = Major (!); "
                 "age dim < 2d, yellow > 7d, ◷ + red = stale (S → Jira → Stale after N days); "
                 "⚑ = flagged/blocked; PR ✓/✗/●/⇡ = CI pass/fail/pending/merged"),
        ]),
        ("Groups", [
            ("G", "New ticket group from the selection (or the cursor ticket); prompts for a name"),
            ("Ctrl-G", "Add the ticket(s) to a ticket group: fuzzy picker, + New group… last, ✕ removes them from their group"),
            ("Ctrl-R", "Rename the cursor ticket's ticket group"),
            ("g", "Cycle the sort: rank → priority → updated → created → group (ticket groups become sections); "
                  "★ pinned modes only when any are pinned (S → Jira → \"Sort modes in g cycle\")"),
            ("b", "Sort by… picker — p pins a mode into the g cycle"),
            ("", "Row shows ▣ <group> after the summary (omitted inside a group's own section, where rows show "
                 "their status instead); stored in jira-groups.json next to jira-pins.json; "
                 "a ticket is in at most one group"),
        ]),
        ("Elsewhere", [
            (".", "Actions menu: every Jira action for the cursor ticket or selection, with its key"),
            ("S", "Settings — General (tag colours, icons, columns, grouping cycle, group clustering, editor mode, open new jobs, name column; type to filter), "
                  "Model (Claude Code model, effort level, Devin model), "
                  "PRs (PR link confidence, repo abbreviations) "
                  "and Jira (columns: ✓/-/hidden + e edits statuses; rich-description warning; ghost TTL; done window; "
                  "sort within group; sort modes in g cycle; stale days; card lines; hide empty groups; sprint join; notifications)"),
            ("m", "Top processes by memory (system-wide)"),
            ("?", "This help"),
            ("/", "Search these shortcuts (-word excludes); Enter keeps the filter, Esc clears it"),
            ("q / Esc / Ctrl-C", "Quit (asks for confirmation)"),
        ]),
    ]

    HELP_DOCKER_SECTIONS = [
        ("Containers", [
            ("↑ / ↓", "Move cursor"),
            ("Ctrl-D / Ctrl-U", f"Jump {JUMP_ROWS} containers down / up (Shift+↓/↑)"),
            ("PgUp / PgDn", "Page up / down"),
            ("Home / End", "Jump to first / last container"),
            ("Enter / l / → / double-click", "Follow the container's logs (docker logs -f) full screen: ↑/↓ PgUp/PgDn scroll and pause, G/End resume following, f toggles follow, t toggles timestamps, q/Esc/← close"),
            ("i", "Inspect: image, state, command, ports, networks, mounts, env (secret-looking values masked), created"),
            ("R", "Restart the running container(s) under the cursor or selected — confirms first"),
            ("x", "Stop running container(s), or start stopped ones — confirms first"),
            ("t / p", "Pin / unpin: pinned containers sort first; the pin list is shared with ./sb docker-monitor"),
            ("s", "Cycle the sort key (name / state / phase / uptime / cpu / mem / net); click a column header to sort by it, again to flip direction"),
            ("y", "Copy container name(s)"),
            ("Space", "Select containers for R / x / t / y"),
            ("/ or f", "Filter by name, image, state or phase (-word excludes; Esc clears)"),
            ("r", "Refresh now; the list also refreshes every few seconds (SB_AGENTS_DOCKER_REFRESH_SECS, 0 = off) while this tab is open"),
            (".", "Actions menu for the container under the cursor, with hotkeys"),
            ("", "PHASE for dev containers (name prefixes in SB_DOCKER_DEV_PREFIXES): starting → installing → compiling → ready, or error; read from the container logs, and ready only once the dev server answers an HTTP probe (SERVING). Other containers show running"),
        ]),
    ]

    HELP_SECTIONS = HELP_TABS + HELP_JOBS_SECTIONS

    def _help_sections(self):
        if getattr(self, "tab", TAB_JOBS) == TAB_PRS:
            return self.HELP_TABS + self.HELP_PRS_SECTIONS
        if getattr(self, "tab", TAB_JOBS) == TAB_JIRA:
            return self.HELP_TABS + self.HELP_JIRA_SECTIONS
        if getattr(self, "tab", TAB_JOBS) == TAB_DOCKER:
            return self.HELP_TABS + self.HELP_DOCKER_SECTIONS
        return self.HELP_SECTIONS

    @staticmethod
    def _prompt_view_lines(sections, width):
        """Display lines for the prompt modal: (kind, text) with kind in
        "head" / "body" / "dim" / "blank"; bodies wrap to the width."""
        lines = []
        for i, (title, body) in enumerate(sections):
            if i:
                lines.append(("blank", ""))
            lines.append(("head", title))
            if not (body or "").strip():
                lines.append(("dim", "  (no prompt recorded)"))
                continue
            for raw in body.split("\n"):
                if not raw.strip():
                    lines.append(("body", ""))
                    continue
                for part in wrap_cells(raw.rstrip(), max(1, width - 4)):
                    lines.append(("body", "  " + part))
        return lines

    def _action_view_prompt(self):
        """i: read-only scrollable modal with the job's original prompt and
        its given name (the one the Name column is not showing first); on a
        queued row, edit its prompt (the name stays — Ctrl-R renames)."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row.get("kind") == ROW_QUEUED:
            entry = self._queued_entry(row["qid"])
            if entry and self._queued_edit_prompt(entry):
                self._queued_reload_to(row["id"])
            return
        if row.get("kind") not in JOB_ROW_KINDS:
            return
        prompt = row.get("intent") or self._original_prompt_for_row(row)
        name = given_name(row)
        name_first = bool(row.get("given_name"))
        sections = [("Original prompt", prompt), ("Name", name)]
        if name_first:
            sections.reverse()
        if not (name or "").strip():
            sections = [s for s in sections if s[0] != "Name"]
        self._show_text_modal(
            f" {sections[0][0]} — {row['id'][:8]}", sections, copy_text=prompt
        )

    def _action_prompt_history(self):
        """I: pick a previously launched prompt and open the associated job."""
        history = load_prompt_history()
        if not history:
            self.flash_msg = "No prompt history"
            return

        # Build intent → row lookup from current jobs (first match wins).
        intent_to_row = {}
        for row in self.rows:
            if row.get("kind") not in JOB_ROW_KINDS:
                continue
            intent = (row.get("intent") or "").strip()
            if intent and intent not in intent_to_row:
                intent_to_row[intent] = row

        all_entries = []
        for prompt in reversed(history):
            stripped = strip_category_prefix(prompt).strip()
            all_entries.append({"prompt": prompt, "stripped": stripped})

        def _find_row(entry):
            s = entry["stripped"]
            r = intent_to_row.get(s)
            if r is None:
                for intent, candidate in intent_to_row.items():
                    if intent.startswith(s):
                        return candidate
            return r

        LINES_PER = 3
        SEP_LINE = 1
        BLOCK_H = LINES_PER + SEP_LINE  # 4 lines per entry (last has no sep)
        HEADER_H = 3  # title + rule + filter bar / hint
        FOOTER_H = 1

        query = ""
        typing = False
        cursor = 0
        scroll = 0
        self._disable_mouse()
        try:
            while True:
                h, w, put = self._menu_frame()
                content_w = max(10, w - 6)
                avail = max(1, h - HEADER_H - FOOTER_H)

                # Filter.
                if query:
                    entries = [e for e in all_entries
                               if fuzzy_match(query, e["prompt"])]
                else:
                    entries = list(all_entries)
                cursor = max(0, min(cursor, len(entries) - 1))

                # Pre-compute wrapped display lines per entry.
                blocks = []
                for entry in entries:
                    lines = []
                    for raw in entry["prompt"].split("\n"):
                        if not raw.strip():
                            lines.append("")
                        else:
                            lines.extend(wrap_cells(raw.rstrip(), content_w))
                        if len(lines) >= LINES_PER:
                            break
                    lines = lines[:LINES_PER]
                    while len(lines) < LINES_PER:
                        lines.append("")
                    blocks.append(lines)

                # Total content height.
                if entries:
                    total_h = len(entries) * BLOCK_H - SEP_LINE
                else:
                    total_h = 0

                # Scroll to keep cursor visible.
                cur_top = cursor * BLOCK_H
                cur_bot = cur_top + LINES_PER - 1
                if cur_top < scroll:
                    scroll = cur_top
                if cur_bot >= scroll + avail:
                    scroll = cur_bot - avail + 1
                scroll = max(0, min(scroll, max(0, total_h - avail)))

                # ── Draw ─────────────────────────────────────────────
                put(0, 0, " Prompt History", curses.A_BOLD)
                count_s = f"{len(entries)} prompt(s)"
                cx = max(0, w - len(count_s) - 1)
                if cx > 16:
                    put(0, cx, count_s, curses.A_DIM)
                put(1, 0, "─" * max(0, w - 1), curses.A_DIM)

                if typing:
                    bar = f" > {query}"
                    put(2, 0, bar, curses.color_pair(C_GREEN))
                elif query:
                    put(
                        2, 0, f" filter: {query}",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                else:
                    put(
                        2, 0, " / to filter",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )

                for idx, entry in enumerate(entries):
                    is_sel = idx == cursor
                    bl = blocks[idx]
                    for li in range(LINES_PER):
                        cy = idx * BLOCK_H + li - scroll
                        sy = HEADER_H + cy
                        if sy < HEADER_H or sy >= h - FOOTER_H:
                            continue
                        text = bl[li]
                        pad = "  "
                        if is_sel:
                            # Fill the row for the reverse highlight.
                            put(
                                sy, 0, " " * max(0, w - 1), curses.A_REVERSE,
                            )
                            if li == 0:
                                btn = " [v view] "
                                main = pad + fit_cells(
                                    text, max(10, content_w - len(btn)),
                                )
                                put(sy, 0, main, curses.A_REVERSE)
                                bx = max(0, w - len(btn))
                                put(
                                    sy, bx, btn,
                                    curses.color_pair(C_DIM) | curses.A_REVERSE,
                                )
                            else:
                                put(
                                    sy, 0, pad + text, curses.A_REVERSE,
                                )
                        else:
                            if text:
                                put(sy, 0, pad + text)

                    # Separator (between entries, not after the last).
                    if idx < len(entries) - 1:
                        sep_cy = idx * BLOCK_H + LINES_PER - scroll
                        sep_sy = HEADER_H + sep_cy
                        if HEADER_H <= sep_sy < h - FOOTER_H:
                            dots = pad + "· " * min(30, content_w // 2)
                            put(
                                sep_sy, 0, dots,
                                curses.color_pair(C_DIM) | curses.A_DIM,
                            )

                if not entries:
                    put(
                        HEADER_H, 0, "  No prompts match",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )

                if typing:
                    footer = (
                        " type to filter · Enter keeps it · Esc clears ·"
                        " ↑/↓ move"
                    )
                else:
                    footer = (
                        " ↑/↓=move  Enter/→=open job  v=view prompt"
                        "  /=filter  Esc=cancel"
                    )
                put(
                    h - 1, 0, footer,
                    curses.color_pair(C_DIM) | curses.A_DIM,
                )
                self.scr.refresh()

                # ── Input ────────────────────────────────────────────
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue

                # Navigation (always active).
                if ch == curses.KEY_DOWN or (not typing and ch == ord("j")):
                    cursor = min(cursor + 1, len(entries) - 1)
                elif ch == curses.KEY_UP or (not typing and ch == ord("k")):
                    cursor = max(cursor - 1, 0)
                elif ch == curses.KEY_NPAGE:
                    page = max(1, avail // BLOCK_H)
                    cursor = min(cursor + page, len(entries) - 1)
                elif ch == curses.KEY_PPAGE:
                    page = max(1, avail // BLOCK_H)
                    cursor = max(cursor - page, 0)
                elif ch == curses.KEY_HOME:
                    cursor = 0
                elif ch == curses.KEY_END:
                    cursor = max(0, len(entries) - 1)
                elif typing:
                    if ch == 27:
                        query = ""
                        typing = False
                        cursor = 0
                    elif ch in (10, curses.KEY_ENTER):
                        typing = False
                    elif ch in (127, curses.KEY_BACKSPACE, 8):
                        query = query[:-1]
                        cursor = 0
                    elif ch == 21:  # Ctrl-U
                        query = ""
                        cursor = 0
                    elif 32 <= ch <= 126:
                        query += chr(ch)
                        cursor = 0
                elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT):
                    if not entries:
                        continue
                    row = _find_row(entries[cursor])
                    if row is None:
                        self.flash_msg = "No matching job found"
                        return
                    self._open_in_claude(row)
                    return
                elif ch == ord("v"):
                    if entries:
                        self._show_text_modal(
                            " Full prompt",
                            [("Prompt", entries[cursor]["prompt"])],
                        )
                elif ch == ord("y"):
                    if entries:
                        text = entries[cursor]["prompt"]
                        self.flash_msg = (
                            "Copied prompt" if _copy_to_clipboard(text)
                            else "Copy failed"
                        )
                        return
                elif ch == ord("/"):
                    typing = True
                    query = ""
                    cursor = 0
                elif ch == 27 and query:
                    query = ""
                    cursor = 0
                elif ch in (27, ord("q")):
                    return
        finally:
            self._enable_mouse()

    def _show_text_modal(self, title, sections, copy_text=None):
        """Scrollable read-only modal over (heading, text) sections; y copies
        `copy_text` (default: the first section)."""
        prompt = sections[0][1] if copy_text is None else copy_text
        top = 2
        scroll = 0
        lines_for = {}
        self._disable_mouse()
        try:
            while True:
                h, w = self.scr.getmaxyx()
                lines = lines_for.get(w)
                if lines is None:
                    lines = lines_for[w] = self._prompt_view_lines(sections, w)
                visible = max(1, h - top - 1)
                scroll = max(0, min(scroll, len(lines) - visible))
                scrollable = len(lines) > visible
                self.scr.erase()
                self._safe_addstr(0, 0, title, curses.A_BOLD)
                if scrollable:
                    indicator = (
                        f"{scroll + 1}-{min(scroll + visible, len(lines))}"
                        f"/{len(lines)}"
                    )
                    col = max(0, w - len(indicator) - 1)
                    if col > len(title):
                        self._safe_addstr(0, col, indicator, curses.A_DIM)
                self._safe_addstr(1, 0, "─" * max(0, w - 1), curses.A_DIM)
                for i, (kind, text) in enumerate(lines[scroll:scroll + visible]):
                    y = top + i
                    if kind == "head":
                        self._safe_addstr(
                            y, 1, text,
                            curses.color_pair(C_CYAN) | curses.A_BOLD,
                        )
                    elif kind == "dim":
                        self._safe_addstr(
                            y, 0, text,
                            curses.color_pair(C_DIM) | curses.A_DIM,
                        )
                    elif text:
                        self._safe_addstr(y, 0, text)
                self._safe_addstr(
                    h - 1, 0,
                    " ↑/↓ PgUp/PgDn scroll · y copy prompt · q/Esc/← close",
                    curses.color_pair(C_DIM) | curses.A_DIM,
                )
                self.scr.refresh()
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue
                if ch in (curses.KEY_DOWN, ord("j")):
                    scroll += 1
                elif ch in (curses.KEY_UP, ord("k")):
                    scroll -= 1
                elif ch == curses.KEY_SF:
                    scroll += JUMP_ROWS
                elif ch == curses.KEY_SR:
                    scroll -= JUMP_ROWS
                elif ch in (curses.KEY_NPAGE, ord(" ")):
                    scroll += visible
                elif ch in (curses.KEY_PPAGE, ord("b")):
                    scroll -= visible
                elif ch in (curses.KEY_HOME, ord("g")):
                    scroll = 0
                elif ch in (curses.KEY_END, ord("G")):
                    scroll = len(lines)
                elif ch == ord("y"):
                    if not prompt:
                        self.flash_msg = "No prompt to copy"
                    else:
                        self.flash_msg = (
                            "Copied prompt" if _copy_to_clipboard(prompt)
                            else "Copy failed"
                        )
                    return
                elif ch in (ord("q"), ord("h"), curses.KEY_LEFT):
                    return
                elif ch == 27:
                    return
        finally:
            self._enable_mouse()

    def _show_help(self):
        """? : scrollable full-screen hotkey reference.

        Arrows/j/k/PgUp/PgDn/Home/End scroll; / filters the shortcuts
        (Enter keeps the filter, Esc clears it); any other key closes it.
        Mouse reporting is off while it is open so the terminal's own
        drag-select can copy a shortcut; clicks never dismiss it.
        """
        sections = self._help_sections()
        query = ""
        typing = False
        top = 3
        scroll = 0
        self._disable_mouse()
        try:
            while True:
                h, w = self.scr.getmaxyx()
                lines = help_lines(sections, query, width=w)
                visible = max(1, h - top - 1)
                scroll = max(0, min(scroll, len(lines) - visible))
                scrollable = len(lines) > visible
                self.scr.erase()
                title = " Keyboard shortcuts"
                self._safe_addstr(0, 0, title, curses.A_BOLD)
                if scrollable:
                    indicator = (
                        f"{scroll + 1}-{min(scroll + visible, len(lines))}"
                        f"/{len(lines)}"
                    )
                    col = max(0, w - len(indicator) - 1)
                    if col > len(title):
                        self._safe_addstr(0, col, indicator, curses.A_DIM)
                self._safe_addstr(1, 0, "─" * min(w, 50), curses.A_DIM)
                if typing:
                    prompt = f" > {query}"
                    self._safe_addstr(2, 0, prompt, curses.color_pair(C_GREEN))
                    count = sum(1 for ln in lines if ln[0] == "key")
                    self._safe_addstr(
                        2, len(prompt), f"  {count} match",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                elif query:
                    self._safe_addstr(
                        2, 0, f" filter: {query}",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                if query and not lines:
                    self._safe_addstr(
                        top, 0, "  No shortcuts match",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                for i, line in enumerate(lines[scroll:scroll + visible]):
                    y = top + i
                    if line[0] == "section":
                        self._safe_addstr(
                            y, 2, line[1],
                            curses.color_pair(C_CYAN) | curses.A_BOLD,
                        )
                    elif line[0] == "key":
                        self._safe_addstr(y, 4, f"{line[1]:22s}", curses.A_BOLD)
                        self._safe_addstr(y, 26, line[2])
                if typing:
                    footer = (
                        " type to filter · Enter keeps it · Esc clears · "
                        "↑/↓ scroll"
                    )
                elif scrollable:
                    footer = (
                        " / search · ↑/↓ scroll · ←/→ page · Esc/q close · "
                        "drag with the mouse to select & copy"
                    )
                else:
                    footer = (
                        " / search · Esc/q close · "
                        "drag with the mouse to select & copy"
                    )
                self._safe_addstr(
                    h - 1, 0, footer, curses.color_pair(C_DIM) | curses.A_DIM,
                )
                self.scr.refresh()
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue
                if ch == curses.KEY_DOWN or (not typing and ch == ord("j")):
                    scroll += 1
                elif ch == curses.KEY_UP or (not typing and ch == ord("k")):
                    scroll -= 1
                elif ch == curses.KEY_SF:
                    scroll += JUMP_ROWS
                elif ch == curses.KEY_SR:
                    scroll -= JUMP_ROWS
                elif ch in (curses.KEY_NPAGE, curses.KEY_RIGHT) or (
                    not typing and ch in (ord(" "), 4, ord("l"))
                ):
                    scroll += visible
                elif ch in (curses.KEY_PPAGE, curses.KEY_LEFT) or (
                    not typing and ch in (ord("b"), 21, ord("h"))
                ):
                    scroll -= visible
                elif ch == curses.KEY_HOME or (not typing and ch == ord("g")):
                    scroll = 0
                elif ch == curses.KEY_END or (not typing and ch == ord("G")):
                    scroll = len(lines)
                elif typing:
                    if ch == 27:
                        query = ""
                        typing = False
                        scroll = 0
                    elif ch in (10, curses.KEY_ENTER):
                        typing = False
                    elif ch in (127, curses.KEY_BACKSPACE, 8):
                        query = query[:-1]
                        scroll = 0
                    elif ch == 21:
                        query = ""
                        scroll = 0
                    elif 32 <= ch <= 126:
                        query += chr(ch)
                        scroll = 0
                elif ch == ord("/"):
                    typing = True
                    query = ""
                    scroll = 0
                elif ch == 27 and query:
                    query = ""
                    scroll = 0
                elif ch in (27, ord("q"), ord("?"), 10, curses.KEY_ENTER):
                    return
        finally:
            self._enable_mouse()

    def _show_top_memory(self):
        """m : interactive modal listing top processes by resident memory.

        ↑/↓ or mouse wheel navigate between items, Enter/→ expand grouped
        processes to show individual PIDs, names, and wrapped full
        commands (Enter/→ on a "(N more)" row shows the rest of that
        group). K/x stop/force-kill the process or group under the
        cursor (confirmation required). ←/Esc/q close. Refreshes every
        2 s.
        """
        procs = []
        fetched = 0.0
        cursor = 0
        scroll = 0
        expanded = set()
        fully_expanded = set()
        cmd_cache = {}
        MAX_EXPAND = 20
        CMD_INDENT = 14

        while True:
            if time.monotonic() - fetched > 2:
                try:
                    procs = _top_mem_processes(30)
                except Exception:
                    self.flash_msg = "Could not read process list (ps failed)"
                    return
                fetched = time.monotonic()
                live_pids = set()
                for g in procs:
                    for c in g["children"]:
                        live_pids.add(c["pid"])
                cmd_cache = {
                    k: v for k, v in cmd_cache.items() if k in live_pids
                }

            h, w = self.scr.getmaxyx()
            has_expanded = bool(expanded)
            box_w = min(w - 2, 120) if has_expanded else min(w - 4, 60)
            inner = box_w - 2
            cmd_wrap_w = max(20, inner - CMD_INDENT)

            # Each visual row: (type, ..., is_anchor).
            # Anchors are cursor stops; non-anchors are continuation lines
            # highlighted with their parent child_head.
            vis = []
            for g in procs:
                vis.append(("group", g, True))
                if g["name"] in expanded:
                    limit = (
                        None if g["name"] in fully_expanded else MAX_EXPAND
                    )
                    shown_children = (
                        g["children"] if limit is None
                        else g["children"][:limit]
                    )
                    for child in shown_children:
                        cmd = cmd_cache.get(child["pid"], "")
                        vis.append(("child_head", child, True))
                        if cmd:
                            for cl in textwrap.wrap(cmd, cmd_wrap_w):
                                vis.append((
                                    "child_cmd", cl, child["pid"], False,
                                ))
                    if limit is not None:
                        remaining = len(g["children"]) - limit
                        if remaining > 0:
                            vis.append(("more", remaining, g["name"], True))

            if not vis:
                cursor, scroll = 0, 0
            else:
                cursor = max(0, min(cursor, len(vis) - 1))
                if not vis[cursor][-1]:
                    for i in range(cursor, -1, -1):
                        if vis[i][-1]:
                            cursor = i
                            break

            max_visible = max(1, h - 8)
            shown = min(len(vis), max_visible)

            if cursor < scroll:
                scroll = cursor
            if cursor >= scroll + max_visible:
                scroll = cursor - max_visible + 1
            scroll = max(
                0, min(scroll, max(0, len(vis) - max_visible))
            )

            box_h = shown + 6
            sy = max(0, (h - box_h) // 2)
            sx = max(0, (w - box_w) // 2)
            border_line = "─" * inner
            yellow = curses.color_pair(C_YELLOW)

            sel_pid = None
            if vis and vis[cursor][0] == "child_head":
                sel_pid = vis[cursor][1]["pid"]

            self.scr.erase()
            self._safe_addstr(sy, sx, f"┌{border_line}┐", yellow)
            title = "Top processes by memory"
            ram = _get_system_ram()
            head = f" {title}"
            if ram and len(head) + len(ram) + 3 <= inner:
                head = (
                    f"{head}"
                    f"{' ' * (inner - len(head) - len(ram) - 1)}"
                    f"{ram} "
                )
            self._safe_addstr(
                sy + 1, sx, f"│{head:{inner}s}│",
                yellow | curses.A_BOLD,
            )
            if self.flash_msg:
                flash = f" {self.flash_msg}"
                self._safe_addstr(
                    sy + 2, sx, f"│{flash:{inner}s}│",
                    curses.color_pair(C_GREEN) | curses.A_BOLD,
                )
            else:
                cols = f"  {'RSS':>7}  Process"
                self._safe_addstr(
                    sy + 2, sx, f"│{cols:{inner}s}│", curses.A_DIM
                )

            for vi in range(shown):
                ri = scroll + vi
                if ri >= len(vis):
                    break
                row = vis[ri]
                rtype = row[0]
                is_cur = ri == cursor
                y_pos = sy + 3 + vi

                if rtype == "group":
                    g = row[1]
                    suffix = f" ({g['count']})" if g["count"] > 1 else ""
                    if g["count"] > 1:
                        arrow = "▾ " if g["name"] in expanded else "▸ "
                    else:
                        arrow = ""
                    max_name = max(
                        0, inner - 13 - len(suffix) - len(arrow)
                    )
                    gname = g["name"][:max_name]
                    line = (
                        f"  {_fmt_bytes(g['total_rss']):>7}"
                        f"  {arrow}{gname}{suffix}"
                    )
                    attr = curses.A_REVERSE if is_cur else 0
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == "child_head":
                    child = row[1]
                    pid_s = str(child["pid"])
                    cpu = _fmt_cpu(child.get("pcpu", ""))
                    age = _fmt_etime(child.get("etime", ""))
                    fixed = 20 + len(pid_s) + len(cpu) + len(age)
                    max_cname = max(0, inner - fixed)
                    cname = child["name"][:max_cname]
                    line = (
                        f"    {_fmt_bytes(child['rss']):>7}"
                        f"  {pid_s}  {cpu:>4}  {age:>4}  {cname}"
                    )
                    attr = curses.A_REVERSE if is_cur else 0
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == "child_cmd":
                    text = row[1]
                    cpid = row[2]
                    line = " " * CMD_INDENT + text
                    highlight = cpid == sel_pid
                    attr = (
                        curses.A_REVERSE if highlight
                        else curses.color_pair(C_DIM)
                    )
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

                elif rtype == "more":
                    remaining = row[1]
                    line = f"    ({remaining} more)"
                    attr = curses.A_REVERSE if is_cur else curses.A_DIM
                    self._safe_addstr(
                        y_pos, sx, f"│{line:{inner}s}│", attr
                    )

            y_foot = sy + 3 + shown
            self._safe_addstr(y_foot, sx, f"│{' ' * inner}│", yellow)
            hint = (
                " ↑/↓=nav  Enter/→=expand  c=copy  K=stop  x=kill"
                "  ←/Esc/q=close"
            )
            self._safe_addstr(
                y_foot + 1, sx, f"│{hint:{inner}s}│",
                curses.color_pair(C_DIM),
            )
            self._safe_addstr(y_foot + 2, sx, f"└{border_line}┘", yellow)
            self.scr.refresh()

            ch = self._getch()
            if ch == -1 or ch == curses.KEY_RESIZE:
                continue
            if ch == curses.KEY_MOUSE:
                try:
                    _, _, _, _, bstate = curses.getmouse()
                except curses.error:
                    continue
                if bstate & curses.BUTTON4_PRESSED:
                    for _ in range(3):
                        i = cursor - 1
                        while i >= 0 and not vis[i][-1]:
                            i -= 1
                        if i >= 0:
                            cursor = i
                elif self._is_wheel_down(bstate):
                    for _ in range(3):
                        i = cursor + 1
                        while i < len(vis) and not vis[i][-1]:
                            i += 1
                        if i < len(vis):
                            cursor = i
                continue
            if self.flash_msg:
                self.flash_msg = ""
            if ch == ord("q"):
                return
            if ch == ord("c"):
                if vis:
                    row = vis[cursor]
                    if row[0] == "child_head":
                        child = row[1]
                        cmd = cmd_cache.get(child["pid"], "")
                        text = cmd or f"PID {child['pid']} {child['name']}"
                        if _copy_to_clipboard(text):
                            snip = text[:50] + ("..." if len(text) > 50 else "")
                            self.flash_msg = f"Copied: {snip}"
                    elif row[0] == "group":
                        g = row[1]
                        text = f"{g['name']} ({g['count']} processes, {_fmt_bytes(g['total_rss'])})"
                        if _copy_to_clipboard(text):
                            self.flash_msg = f"Copied: {text}"
                continue
            if ch in (ord("K"), ord("x")):
                targets = []
                label = ""
                if vis:
                    row = vis[cursor]
                    if row[0] == "child_head":
                        child = row[1]
                        targets = [child]
                        label = f"PID {child['pid']} ({child['name']})"
                    elif row[0] == "group":
                        g = row[1]
                        targets = g["children"]
                        plural = "es" if len(targets) != 1 else ""
                        label = f"{g['name']} ({len(targets)} process{plural})"
                if not targets:
                    self.flash_msg = "Select a process or group first"
                    continue
                is_force = ch == ord("x")
                sig = signal.SIGKILL if is_force else signal.SIGTERM
                action = "Force kill" if is_force else "Stop"
                verb = "Force killed" if is_force else "Stopped"
                items = [
                    f"{c['pid']:<8} {_fmt_bytes(c['rss']):>7}  {c['name']}"
                    for c in targets
                ]
                if not self._confirm(f"{action} {label}?", items):
                    continue
                ok = 0
                for c in targets:
                    try:
                        os.kill(c["pid"], sig)
                        ok += 1
                    except (ProcessLookupError, PermissionError):
                        pass
                fetched = 0.0
                self.flash_msg = f"{verb} {ok}/{len(targets)} process(es)"
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == 27:
                    return
                if ch == -1:
                    continue
            if ch == curses.KEY_DOWN:
                i = cursor + 1
                while i < len(vis) and not vis[i][-1]:
                    i += 1
                if i < len(vis):
                    cursor = i
            elif ch == curses.KEY_UP:
                i = cursor - 1
                while i >= 0 and not vis[i][-1]:
                    i -= 1
                if i >= 0:
                    cursor = i
            elif ch == curses.KEY_SF:
                target = min(cursor + JUMP_ROWS, len(vis) - 1)
                while target > cursor and not vis[target][-1]:
                    target -= 1
                if target > cursor:
                    cursor = target
            elif ch == curses.KEY_SR:
                target = max(cursor - JUMP_ROWS, 0)
                while target < cursor and not vis[target][-1]:
                    target += 1
                if target < cursor:
                    cursor = target
            elif ch == curses.KEY_NPAGE:
                target = min(
                    cursor + max_visible, len(vis) - 1
                )
                while target > cursor and not vis[target][-1]:
                    target -= 1
                if target > cursor:
                    cursor = target
            elif ch == curses.KEY_PPAGE:
                target = max(cursor - max_visible, 0)
                while target < cursor and not vis[target][-1]:
                    target += 1
                if target < cursor:
                    cursor = target
            elif ch == curses.KEY_HOME:
                cursor = 0
            elif ch == curses.KEY_END:
                i = len(vis) - 1
                while i > 0 and not vis[i][-1]:
                    i -= 1
                cursor = i
            elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT):
                if vis and vis[cursor][0] == "group":
                    g = vis[cursor][1]
                    if g["count"] > 1:
                        if g["name"] in expanded:
                            expanded.discard(g["name"])
                        else:
                            expanded.add(g["name"])
                            pids = [
                                c["pid"] for c in g["children"]
                                if c["pid"] not in cmd_cache
                            ]
                            if pids:
                                cmd_cache.update(
                                    _fetch_process_commands(pids)
                                )
                elif vis and vis[cursor][0] == "more":
                    gname = vis[cursor][2]
                    fully_expanded.add(gname)
                    group = next(
                        (g for g in procs if g["name"] == gname), None
                    )
                    if group:
                        pids = [
                            c["pid"] for c in group["children"]
                            if c["pid"] not in cmd_cache
                        ]
                        if pids:
                            cmd_cache.update(
                                _fetch_process_commands(pids)
                            )
            elif ch == curses.KEY_LEFT:
                collapsed = False
                if vis and vis[cursor][0] in (
                    "child_head", "child_cmd", "more",
                ):
                    for i in range(cursor, -1, -1):
                        if vis[i][0] == "group":
                            expanded.discard(vis[i][1]["name"])
                            cursor = i
                            collapsed = True
                            break
                elif vis and vis[cursor][0] == "group":
                    g = vis[cursor][1]
                    if g["name"] in expanded:
                        expanded.discard(g["name"])
                        collapsed = True
                if not collapsed:
                    return

    # ── Settings menu ──────────────────────────────────────────────────

    def _action_settings(self):
        self._slack_signin_status = None
        SECTIONS = [
            ("General", [
                ("Username (GitHub / Slack handle)", self._settings_username,
                 self._settings_username_value),
                ("Customize tag colours", self._settings_tag_colours),
                ("Customize tag icons", self._settings_tag_icons),
                ("Hide/show columns", self._settings_columns),
                ("Sort modes in s/Tab cycle", self._settings_sort_cycle,
                 self._settings_sort_cycle_value),
                ("Grouping modes in g cycle", self._settings_group_cycle,
                 self._settings_group_cycle_value),
                ("Cluster jobs by their group", self._settings_group_clustering,
                 self._settings_group_clustering_value),
                ("Editor mode: vim keybindings in multiline prompts",
                 self._settings_editor_mode, self._settings_editor_mode_value),
                ("Open new jobs as they launch (n / N / Ctrl-N / Ctrl-Alt-N / d)",
                 self._settings_open_new_jobs,
                 self._settings_open_new_jobs_value),
                ("Name column: given name / original prompt",
                 self._settings_name_display, self._settings_name_display_value),
                ("Jobs shown: this project only / all projects (*)",
                 self._settings_job_scope, self._settings_job_scope_value),
            ]),
            ("Model", [
                ("Claude Code model", self._settings_claude_model,
                 self._settings_claude_model_value),
                ("Claude Code effort level", self._settings_claude_effort,
                 self._settings_claude_effort_value),
                ("Devin model", self._settings_devin_model,
                 self._settings_devin_model_value),
            ]),
            ("PRs", [
                ("Slack sign-in (Claude Code login / SLACK_USER_TOKEN in .env)",
                 self._settings_slack_signin, self._settings_slack_signin_value),
                ("Slack review channels", self._settings_review_channels,
                 self._settings_review_channels_value),
                ("Min PR link confidence", self._settings_pr_confidence),
                ("Repo abbreviations", self._settings_repo_abbrevs),
            ]),
            ("Jira", [
                ("Credentials (JIRA_EMAIL / JIRA_API_TOKEN in .env)",
                 self._settings_jira_credentials,
                 self._settings_jira_credentials_value),
                ("Columns", self._settings_jira_columns,
                 self._settings_jira_columns_value),
                ("Warn before editing rich descriptions",
                 self._settings_jira_rich_warning,
                 self._settings_jira_rich_warning_value),
                ("Ghost TTL", self._settings_jira_ghost_ttl,
                 self._settings_jira_ghost_ttl_value),
                ("Done window", self._settings_jira_done_days,
                 self._settings_jira_done_days_value),
                ("Sort within group", self._settings_jira_sort,
                 self._settings_jira_sort_value),
                ("Sort modes in g cycle", self._settings_jira_sort_cycle,
                 self._settings_jira_sort_cycle_value),
                ("Stale after N days", self._settings_jira_stale_days,
                 self._settings_jira_stale_days_value),
                ("Card lines (1 = one row, 2 = adds sprint · labels · parent)",
                 self._settings_jira_card_lines,
                 self._settings_jira_card_lines_value),
                ("Hide empty groups", self._settings_jira_hide_empty,
                 self._settings_jira_hide_empty_value),
                ("Add to active sprint on In Progress / In Review",
                 self._settings_jira_sprint_join,
                 self._settings_jira_sprint_join_value),
                ("Notify on watched/pinned ticket changes", self._settings_jira_notify,
                 self._settings_jira_notify_value),
            ]),
        ]
        # Items may carry a third element: a callable returning the current
        # value, drawn dimmed after the label and re-read on every repaint so
        # a toggle shows its new state without leaving the menu.
        sel = 0
        top = 0
        query = ""
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            h, w, put = self._menu_frame()
            entries = filter_settings_items(SECTIONS, query)
            sel = max(0, min(sel, len(entries) - 1))
            put(0, 0, " Settings", curses.A_BOLD)
            put(1, 0, "─" * min(w, 40), curses.A_DIM)
            bar = f" > {query}"
            put(2, 0, bar, curses.color_pair(C_GREEN))
            if query:
                put(
                    2, display_width(bar), f"  {len(entries)} match(es)", dim
                )
            # Lay the menu out as (rel_y, x, text, attr) lines first, then
            # draw the window of them that fits between the rule and the
            # footer. On a short terminal the list is taller than the
            # screen, so the window scrolls to keep the selected item in
            # view instead of letting ↑/↓ walk onto rows that never draw.
            lines, y, sel_y = [], 0, 0
            item_rows = []
            if not entries:
                lines.append((0, 1, " No settings match", dim))
            elif query:
                for i, (name, item) in enumerate(entries):
                    chosen = i == sel
                    item_rows.append(y)
                    crumb = f" {name} › "
                    label = f"{item[0]} "
                    lines.append(
                        (y, 2, crumb, curses.A_REVERSE if chosen else dim)
                    )
                    lines.append(
                        (y, 2 + len(crumb), label, curses.A_REVERSE if chosen else 0)
                    )
                    if len(item) > 2:
                        lines.append(
                            (y, 2 + len(crumb) + len(label) + 1, item[2](), dim)
                        )
                    if chosen:
                        sel_y = y
                    y += 1
            else:
                current = None
                for i, (name, item) in enumerate(entries):
                    if name != current:
                        if current is not None:
                            y += 1
                        current = name
                        lines.append((y, 2, f"── {name} ──", dim))
                        y += 1
                    text = f" {item[0]} "
                    item_rows.append(y)
                    if i == sel:
                        sel_y = y
                    lines.append(
                        (y, 2, text, curses.A_REVERSE if i == sel else 0)
                    )
                    if len(item) > 2:
                        lines.append((y, 2 + len(text) + 1, item[2](), dim))
                    y += 1
            visible = max(1, h - 4)  # rows 3 .. h-2; footer owns h-1
            if sel_y < top:
                top = sel_y
            elif sel_y >= top + visible:
                top = sel_y - visible + 1
            for rel_y, x, text, attr in lines:
                if top <= rel_y < top + visible:
                    put(3 + rel_y - top, x, text, attr)
            footer = (
                " ↑/↓=navigate  Enter=select  Backspace=edit  Ctrl-U=clear  Esc=clear filter"
                if query else
                " Type to filter  ↑/↓=navigate  Enter=select  Esc/q=back"
            )
            put(h - 1, 0, footer, dim)
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    if query:
                        query = ""
                        sel = 0
                        continue
                    return
                if seq == _PASTE_SEQ:
                    text = (self._paste_buf or "").strip()
                    self._paste_buf = None
                    query += text.splitlines()[0].strip() if text else ""
                    sel = 0
                    continue
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == curses.KEY_DOWN:
                sel = min(sel + 1, len(entries) - 1)
            elif ch == curses.KEY_UP:
                sel = max(sel - 1, 0)
            elif ch == curses.KEY_SF:
                sel = min(sel + 5, len(entries) - 1)
            elif ch == curses.KEY_SR:
                sel = max(sel - 5, 0)
            elif ch == curses.KEY_NPAGE and entries:
                target = item_rows[sel] + visible
                below = max(i for i, r in enumerate(item_rows) if r <= target)
                sel = min(max(below, sel + 1), len(entries) - 1)
            elif ch == curses.KEY_PPAGE and entries:
                target = item_rows[sel] - visible
                above = min(i for i, r in enumerate(item_rows) if r >= target)
                sel = max(min(above, sel - 1), 0)
            elif ch == curses.KEY_HOME:
                sel = 0
            elif ch == curses.KEY_END:
                sel = max(len(entries) - 1, 0)
            elif ch in (10, curses.KEY_ENTER):
                if entries:
                    entries[sel][1][1]()
            elif ch in (127, 8, curses.KEY_BACKSPACE):
                query = query[:-1]
                sel = 0
            elif ch == 21:
                query = ""
                sel = 0
            elif ch == ord("q") and not query:
                return
            elif 32 <= ch <= 126:
                query += chr(ch)
                sel = 0

    def _set_group_mode(self, mode):
        self.group_idx = GROUP_MODES.index(mode)
        reset_sort = (
            SORT_MODES[self.sort_idx] == "group" and not self._show_group_column()
        )
        if reset_sort:
            self.sort_idx = 0
        self._persist_view_mode()
        self.selected.clear()
        self._rebuild_rows()
        flash = "Grouping off" if mode == "none" else f"Grouped by {mode}"
        self.flash_msg = f"{flash} (sort by group → date)" if reset_sort else flash

    def _pick_mode(self, title, entries, descriptions, current, apply, toggle_pin, pin_hint):
        modes = [m for m, _ in entries]
        sel = modes.index(current) if current in modes else 0
        click_mask = (
            curses.BUTTON1_CLICKED
            | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        )
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, title, curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            y = 3
            row_of = {}
            n_pinned = len([1 for _, p in entries if p])
            for i, (mode, is_pinned) in enumerate(entries):
                if n_pinned and i == 0:
                    put(y, 2, "── Pinned ──", dim)
                    y += 1
                elif n_pinned and i == n_pinned:
                    put(y, 2, "── All ──", dim)
                    y += 1
                row_of[y] = i
                hotkey = str(i + 1) if i < 9 else "0"
                label = f" {hotkey}:{'★' if is_pinned else ' '} {mode:<9} "
                put(y, 2, label, curses.A_REVERSE if i == sel else 0)
                x = 2 + len(label) + 1
                desc = descriptions[mode]
                put(y, x, desc, dim)
                if mode == current:
                    put(y, x + len(desc), " ◂ current", dim)
                y += 1
            put(h - 2, 0, pin_hint, dim)
            put(
                h - 1, 0,
                " ↑/↓=move  Enter=select  1-9/0=pick  p=pin/unpin  Esc/q=cancel",
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == curses.KEY_MOUSE:
                try:
                    _id, mx, my, _z, bstate = self._menu_mouse()
                except curses.error:
                    continue
                if bstate & click_mask and my in row_of:
                    apply(modes[row_of[my]])
                    return
            elif (nav := menu_nav(ch, sel, len(entries), len(entries), vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l")):
                apply(modes[sel])
                return
            elif ord("0") <= ch <= ord("9"):
                idx = 9 if ch == ord("0") else ch - ord("1")
                if idx < len(modes):
                    apply(modes[idx])
                    return
            elif ch in (ord("p"), ord("t"), ord("*")):
                mode = modes[sel]
                entries = toggle_pin(mode)
                modes = [m for m, _ in entries]
                sel = modes.index(mode)
            elif ch == ord("q"):
                return

    def _action_pick_group_mode(self):
        def toggle_pin(mode):
            pinned = list(self.pinned_group_modes)
            if mode in pinned:
                pinned.remove(mode)
            else:
                pinned.append(mode)
            self.pinned_group_modes = pinned
            _save_pinned_group_modes(pinned)
            return group_picker_entries(pinned)

        self._pick_mode(
            " Group by", group_picker_entries(list(self.pinned_group_modes)),
            GROUP_MODE_DESCRIPTIONS, GROUP_MODES[self.group_idx], self._set_group_mode,
            toggle_pin, " ★ pinned modes are what g cycles through (plus none)",
        )

    def _set_sort_mode(self, mode):
        self.sort_idx = SORT_MODES.index(mode)
        self._persist_view_mode()
        self._rebuild_rows()
        self.flash_msg = f"Sorted by {mode}"

    def _action_pick_sort_mode(self):
        show_group = self._show_group_column()

        def toggle_pin(mode):
            pinned = list(self.pinned_sort_modes)
            if mode in pinned:
                pinned.remove(mode)
            else:
                pinned.append(mode)
            self.pinned_sort_modes = pinned
            _save_pinned_sort_modes(pinned)
            return sort_picker_entries(pinned, show_group)

        self._pick_mode(
            " Sort by", sort_picker_entries(list(self.pinned_sort_modes), show_group),
            SORT_MODE_DESCRIPTIONS, SORT_MODES[self.sort_idx], self._set_sort_mode,
            toggle_pin, " ★ pinned modes are what s/Tab cycle through",
        )

    def _action_pick_jira_sort_mode(self):
        offered = _jira.JIRA_SORT_MODES

        def toggle_pin(mode):
            pinned = list(self.pinned_jira_sort_modes)
            if mode in pinned:
                pinned.remove(mode)
            else:
                pinned.append(mode)
            self.pinned_jira_sort_modes = pinned
            _save_pinned_jira_sort_modes(pinned)
            return mode_picker_entries(offered, pinned)

        self._pick_mode(
            " Sort by (Jira)", mode_picker_entries(offered, list(self.pinned_jira_sort_modes)),
            JIRA_SORT_MODE_DESCRIPTIONS, self.jira_sort, self._jira_set_sort,
            toggle_pin, " ★ pinned modes are what g cycles through · 🔥/📌 always sort first",
        )

    # ── Model / effort pickers ───────────────────────────────────────

    def _action_pick_claude_model(self):
        """Pick the default Claude Code model (writes to ~/.claude/settings.json)."""
        current = _get_model()
        self._model_picker("Claude Code model", current, self._apply_claude_model,
                           CLAUDE_MODELS)

    def _action_pick_devin_model(self):
        """Pick the default Devin model (writes to dash prefs).
        Selecting Fusion opens a 2-step sub-picker for primary + sidekick."""
        current = _get_devin_model()
        self._model_picker("Devin model", current, self._apply_devin_model_or_fusion,
                           DEVIN_MODELS)

    def _apply_devin_model_or_fusion(self, model):
        if model == "fusion":
            slug = self._fusion_picker()
            if slug is None:
                return
            self._apply_devin_model(slug)
        else:
            self._apply_devin_model(model)

    def _fusion_picker(self):
        """Two-step Fusion picker: primary model (family + effort/speed)
        then sidekick. Returns the full slug or None."""
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def colored_label(entry, pad=20):
            mid, alias = entry
            cp = model_color(mid)
            attr = curses.color_pair(cp)
            if cp != C_DIM:
                attr |= curses.A_BOLD
            return [(f"{alias:<{pad}}", attr)]

        # Step 1: pick primary family
        primary = self._fuzzy_pick(
            "Fusion — pick the lead model", list(FUSION_PRIMARY),
            lambda e: colored_label(e, 20),
            lambda e: f"{e[0]} {e[1]}",
            footer=" ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if primary is None:
            return None
        p_slug, p_name = primary

        # Step 2: pick effort + speed
        effort_items = []
        for eff_slug, eff_name in FUSION_EFFORTS:
            effort_items.append((f"{p_slug}-{eff_slug}", eff_name))
            effort_items.append((f"{p_slug}-{eff_slug}-fast", f"{eff_name} Fast"))

        def eff_label(entry):
            mid, alias = entry
            lvl = "medium"
            for es, _ in FUSION_EFFORTS:
                if f"-{es}" in mid:
                    lvl = es
                    break
            fast_tag = ""
            if mid.endswith("-fast"):
                fast_tag = "  ⚡"
            return [(f"{alias:<14}", _effort_attr(lvl)), (fast_tag, dim)]

        effort = self._fuzzy_pick(
            f"Fusion {p_name} — pick effort & speed", effort_items, eff_label,
            lambda e: f"{e[0]} {e[1]}",
            footer=" ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if effort is None:
            return None

        # Step 3: pick sidekick
        sidekick = self._fuzzy_pick(
            f"Fusion {p_name} — pick the sidekick", list(FUSION_SIDEKICK),
            lambda e: colored_label(e, 24),
            lambda e: f"{e[0]} {e[1]}",
            footer=" ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if sidekick is None:
            return None

        return f"fusion-{effort[0]}-sidekick-{sidekick[0]}"

    def _apply_claude_model(self, model):
        _set_claude_model(model)
        _model_cache["ts"] = 0.0
        self.flash_msg = f"Claude model → {model_display_name(model)}"

    def _apply_devin_model(self, model):
        _set_devin_model(model)
        self.flash_msg = f"Devin model → {model_display_name(model)}"

    def _model_picker(self, title, current, apply_fn, models):
        """Model picker using fuzzy search. Works for both short (Claude)
        and long (Devin) model lists. Type to filter, Enter selects,
        c types a custom name."""
        current_display = model_display_name(current) if current else ""

        def label(entry):
            mid, alias = entry
            cp = model_color(mid)
            attr = curses.color_pair(cp)
            if cp != C_DIM:
                attr |= curses.A_BOLD
            dim = curses.color_pair(C_DIM) | curses.A_DIM
            marker = " ◂" if mid == current else ""
            return [
                (f"{alias:<22}", attr),
                (f" {mid}{marker}", dim),
            ]

        def synthetic(query):
            if not query:
                return None
            q = query.strip()
            if any(m[0] == q or m[1].lower() == q.lower() for m in models):
                return None
            return (q, f"custom: {q}")

        choice = self._fuzzy_pick(
            title, list(models), label,
            lambda e: f"{e[0]} {e[1]}",
            empty_hint="Type to search models, or c for custom",
            synthetic=synthetic,
            footer=" Type to filter  ↑/↓=move  Enter=select  Esc/q=cancel",
            rank=True,
        )
        if choice is None:
            return
        apply_fn(choice[0])

    def _action_pick_effort(self):
        """Pick the default effort level (writes to ~/.claude/settings.json)."""
        current = _get_effort_level()
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        entries = EFFORT_LEVELS
        sel = 0
        for i, lvl in enumerate(entries):
            if lvl == current:
                sel = i
                break
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Effort level", curses.A_BOLD)
            put(1, 0, "─" * min(w, 40), curses.A_DIM)
            for i, lvl in enumerate(entries):
                attr = curses.A_REVERSE if i == sel else 0
                marker = " ◂" if lvl == current else ""
                cp = EFFORT_COLORS.get(lvl, C_DIM)
                label_attr = curses.color_pair(cp)
                if cp != C_DIM:
                    label_attr |= curses.A_BOLD
                put(3 + i, 2, f" {lvl:<8}", attr | label_attr)
                if marker:
                    put(3 + i, 12, marker, dim)
            put(
                h - 1, 0, " ↑/↓=move  Enter=select  Esc/q=cancel", dim
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(entries), len(entries), vi=True)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                _set_effort_level(entries[sel])
                self.flash_msg = f"Effort → {entries[sel]}"
                return
            elif ch == ord("q"):
                return

    def _action_pick_job_model_effort(self):
        """Modal for picking per-job model + effort override. Returns
        (model, effort) or (None, None) on cancel. Used by the prompt
        editor's Ctrl-O hotkey (Claude jobs; Devin sessions use
        _action_pick_job_devin_model)."""
        cur_model = getattr(self, "_job_model_override", "") or _get_model()
        cur_effort = getattr(self, "_job_effort_override", "") or _get_effort_level()
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        field = 0  # 0=model, 1=effort
        model_sel = 0
        for i, (mid, _) in enumerate(CLAUDE_MODELS):
            if mid == cur_model:
                model_sel = i
                break
        effort_sel = 0
        for i, lvl in enumerate(EFFORT_LEVELS):
            if lvl == cur_effort:
                effort_sel = i
                break
        chosen_model = cur_model
        chosen_effort = cur_effort
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Job model & effort (one-time override)", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)

            # Model section
            section_attr = curses.A_BOLD if field == 0 else dim
            put(3, 2, "Model:", section_attr)
            for i, (mid, alias) in enumerate(CLAUDE_MODELS):
                y = 4 + i
                is_sel = (field == 0 and i == model_sel)
                attr = curses.A_REVERSE if is_sel else 0
                marker = " ◂" if mid == chosen_model else ""
                cp = model_color(mid)
                label_attr = curses.color_pair(cp)
                if cp != C_DIM:
                    label_attr |= curses.A_BOLD
                put(y, 4, f" {alias:<16}", attr | label_attr)
                if marker:
                    put(y, 22, marker, dim)

            # Effort section
            effort_y = 4 + len(CLAUDE_MODELS) + 1
            section_attr = curses.A_BOLD if field == 1 else dim
            put(effort_y, 2, "Effort:", section_attr)
            for i, lvl in enumerate(EFFORT_LEVELS):
                y = effort_y + 1 + i
                is_sel = (field == 1 and i == effort_sel)
                attr = curses.A_REVERSE if is_sel else 0
                marker = " ◂" if lvl == chosen_effort else ""
                cp = EFFORT_COLORS.get(lvl, C_DIM)
                label_attr = curses.color_pair(cp)
                if cp != C_DIM:
                    label_attr |= curses.A_BOLD
                put(y, 4, f" {lvl:<8}", attr | label_attr)
                if marker:
                    put(y, 14, marker, dim)

            put(
                h - 1, 0,
                " ↑/↓=move  Tab=switch section  Enter=confirm  Esc/q=cancel",
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return None, None
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == 9:  # Tab
                if field == 0:
                    chosen_model = CLAUDE_MODELS[model_sel][0]
                    field = 1
                else:
                    chosen_effort = EFFORT_LEVELS[effort_sel]
                    field = 0
            elif (nav := (
                menu_nav(ch, model_sel, len(CLAUDE_MODELS), len(CLAUDE_MODELS), vi=True)
                if field == 0 else
                menu_nav(ch, effort_sel, len(EFFORT_LEVELS), len(EFFORT_LEVELS), vi=True)
            )) is not None:
                if field == 0:
                    model_sel = nav
                else:
                    effort_sel = nav
            elif ch in (10, curses.KEY_ENTER):
                chosen_model = CLAUDE_MODELS[model_sel][0]
                chosen_effort = EFFORT_LEVELS[effort_sel]
                return chosen_model, chosen_effort
            elif ch == ord("q"):
                return None, None

    def _action_pick_job_devin_model(self):
        """Per-launch Devin model override. Returns a model slug/UID or
        None on cancel."""
        current = getattr(self, "_job_model_override", "") or _get_devin_model()
        chosen = []
        self._model_picker(
            "Devin model (one-time override)", current, chosen.append, DEVIN_MODELS
        )
        if not chosen:
            return None
        if chosen[0] == "fusion":
            return self._fusion_picker()
        return self._devin_effort_picker(chosen[0])

    def _devin_effort_picker(self, family):
        """Second step: append the effort suffix for families with the
        low..max ladder. Returns the slug or None on cancel."""
        base = family.replace(".", "-")
        if not any(mid == base for mid, _ in FUSION_PRIMARY):
            return family
        items = [(family, "Default")] + [
            (f"{base}-{eff}", name) for eff, name in FUSION_EFFORTS
        ]
        dim = curses.color_pair(C_DIM) | curses.A_DIM

        def label(entry):
            mid, alias = entry
            level = ""
            for es, _ in FUSION_EFFORTS:
                if f"-{es}" in mid:
                    level = es
                    break
            return [(f"{alias:<14}", _effort_attr(level)), (f" {mid}", dim)]

        choice = self._fuzzy_pick(
            f"{model_display_name(family)} — pick effort", items, label,
            lambda e: f"{e[0]} {e[1]}",
            footer=" ↑/↓=move  Enter=select  Esc=cancel",
            rank=True,
        )
        if choice is None:
            return None
        return choice[0]

    def _settings_tag_colours(self):
        registry = set(_helper.load_categories())
        detected = {r.get("category", "") for r in self.rows if r.get("category")}
        all_tags = registry | detected
        if not all_tags:
            self.flash_msg = "No tags found"
            return
        defaults = sorted(t for t in all_tags if t in _DEFAULT_CATEGORY_COLORS)
        others = sorted(t for t in all_tags if t not in _DEFAULT_CATEGORY_COLORS)
        # Build display list: defaults, separator, others. Each entry is
        # either ("tag", name) or ("sep", label).
        items = [("tag", t) for t in defaults]
        if defaults and others:
            items.append(("sep", "Other tags"))
        items += [("tag", t) for t in others]
        # Selectable indices (skip separators)
        selectable = [i for i, (kind, _) in enumerate(items) if kind == "tag"]
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Tag colours", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            avail = h - 5
            scroll = max(0, selectable[sel] - avail + 1)
            for vi in range(min(avail, len(items) - scroll)):
                i = scroll + vi
                if i >= len(items):
                    break
                kind, val = items[i]
                if kind == "sep":
                    put(
                        3 + vi, 2, f"── {val} ──",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
                    continue
                tag = val
                cp = CATEGORY_COLORS.get(tag)
                is_customised = tag not in _DEFAULT_CATEGORY_COLORS or CATEGORY_COLORS.get(tag) != _DEFAULT_CATEGORY_COLORS.get(tag)
                color_name = COLOR_PAIR_TO_NAME.get(cp, "default")
                marker = " *" if is_customised and cp is not None else ""
                row_attr = curses.A_REVERSE if i == selectable[sel] else 0
                tag_display = f" [{tag}]"
                put(3 + vi, 2, tag_display, row_attr)
                swatch_x = 2 + len(tag_display) + 2
                if cp is not None:
                    swatch_attr = curses.color_pair(cp)
                    if cp not in BACKGROUND_PAIRS:
                        swatch_attr |= curses.A_BOLD
                    put(3 + vi, swatch_x, f"■ {color_name}{marker}", swatch_attr)
                else:
                    put(
                        3 + vi, swatch_x, f"  default",
                        curses.color_pair(C_DIM) | curses.A_DIM,
                    )
            put(
                h - 1, 0,
                " ↑/↓=navigate  Enter=change colour  Esc/q=back",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(selectable), avail)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                _, tag = items[selectable[sel]]
                self._pick_tag_colour(tag)
            elif ch == ord("q"):
                return

    def _pick_tag_colour(self, tag):
        names = list(COLOR_CHOICES.keys()) + ["default"]
        pairs = list(COLOR_CHOICES.values()) + [None]
        current = CATEGORY_COLORS.get(tag)
        sel = 0
        for i, cp in enumerate(pairs):
            if cp == current:
                sel = i
                break
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, f" Colour for [{tag}]", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            x = 3
            for i, (name, cp) in enumerate(zip(names, pairs)):
                label = f" {i + 1}:{name} "
                if i == sel:
                    attr = curses.A_REVERSE
                elif cp is not None:
                    attr = curses.color_pair(cp)
                    if cp not in BACKGROUND_PAIRS:
                        attr |= curses.A_BOLD
                else:
                    attr = curses.color_pair(C_DIM) | curses.A_DIM
                put(3, x, label, attr)
                x += len(label) + 1
            preview_cp = pairs[sel]
            preview_attr = 0
            if preview_cp is not None:
                preview_attr = curses.color_pair(preview_cp)
                if preview_cp not in BACKGROUND_PAIRS:
                    preview_attr |= curses.A_BOLD
            put(5, 3, f"[{tag}]", preview_attr)
            put(5, 3 + len(tag) + 3, f" preview", curses.color_pair(C_DIM) | curses.A_DIM)
            put(
                h - 1, 0,
                " ←/→=navigate  1-9=pick  Enter=confirm  Esc=cancel",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == curses.KEY_RIGHT:
                sel = min(sel + 1, len(names) - 1)
            elif ch == curses.KEY_LEFT:
                sel = max(sel - 1, 0)
            elif ch == curses.KEY_HOME:
                sel = 0
            elif ch == curses.KEY_END:
                sel = len(names) - 1
            elif ord("1") <= ch <= ord("9"):
                idx = ch - ord("1")
                if idx < len(names):
                    sel = idx
            elif ch in (10, curses.KEY_ENTER):
                chosen_cp = pairs[sel]
                if chosen_cp is None:
                    CATEGORY_COLORS.pop(tag, None)
                else:
                    CATEGORY_COLORS[tag] = chosen_cp
                overrides = {
                    k: v for k, v in CATEGORY_COLORS.items()
                    if _DEFAULT_CATEGORY_COLORS.get(k) != v
                }
                _save_tag_colors(overrides)
                self.flash_msg = f"[{tag}] colour set to {names[sel]}"
                return
            elif ch == ord("q"):
                return

    def _settings_tag_icons(self):
        registry = set(_helper.load_categories())
        detected = {r.get("category", "") for r in self.rows if r.get("category")}
        all_tags = registry | detected | set(TAG_ICONS)
        if not all_tags:
            self.flash_msg = "No tags found"
            return
        defaults = sorted(t for t in all_tags if t in _DEFAULT_TAG_ICONS)
        others = sorted(t for t in all_tags if t not in _DEFAULT_TAG_ICONS)
        items = [("tag", t) for t in defaults]
        if defaults and others:
            items.append(("sep", "Other tags"))
        items += [("tag", t) for t in others]
        selectable = [i for i, (kind, _) in enumerate(items) if kind == "tag"]
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Tag icons", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            avail = h - 5
            scroll = max(0, selectable[sel] - avail + 1)
            for vi in range(min(avail, len(items) - scroll)):
                i = scroll + vi
                kind, val = items[i]
                if kind == "sep":
                    put(3 + vi, 2, f"── {val} ──", dim)
                    continue
                tag = val
                icon = TAG_ICONS.get(tag, "")
                is_customised = icon != _DEFAULT_TAG_ICONS.get(tag, "")
                marker = " *" if is_customised else ""
                row_attr = curses.A_REVERSE if i == selectable[sel] else 0
                tag_display = f" [{tag}]"
                put(3 + vi, 2, tag_display, row_attr)
                icon_x = 2 + len(tag_display) + 2
                if icon:
                    put(3 + vi, icon_x, icon_cell(icon), 0)
                    put(
                        3 + vi, icon_x + 3,
                        f"{EMOJI_NAMES.get(icon_cell(icon), '')}{marker}", 0,
                    )
                else:
                    put(3 + vi, icon_x, f"  (none){marker}", dim)
            put(
                h - 1, 0,
                " ↑/↓=navigate  Enter=change icon  Esc/q=back",
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(selectable), avail)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                _, tag = items[selectable[sel]]
                self._pick_tag_icon(tag)
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _pick_tag_icon(self, tag):
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        header_attr = curses.color_pair(C_CYAN) | curses.A_BOLD
        current = icon_cell(TAG_ICONS.get(tag, ""))
        filter_text = ""
        flat = []
        cursor = 0

        def rebuild(keep_current):
            needle = filter_text.lower()
            sections = [("None", [("", "none")])]
            for section, entries in EMOJI_PALETTE:
                matched = [e for e in entries if needle in e[1].lower()]
                if matched:
                    sections.append((section, matched))
            items = [(sec, e) for sec, entries in sections for e in entries]
            idx = 0
            if keep_current:
                for i, (_, (emoji, _name)) in enumerate(items):
                    if emoji and emoji == current:
                        idx = i
                        break
            return sections, items, idx

        sections, flat, cursor = rebuild(True)
        while True:
            h, w, put = self._menu_frame()
            cols = max(1, (w - 4) // 4)
            put(0, 0, f" Icon for [{tag}]", curses.A_BOLD)
            if filter_text:
                put(1, 0, f" filter: {filter_text}")
            else:
                put(1, 0, " filter: (type to filter)", dim)
            put(2, 0, "─" * min(w, 50), curses.A_DIM)

            lines = []
            cursor_line = 0
            flat_i = 0
            for section, entries in sections:
                lines.append(("hdr", section))
                for start in range(0, len(entries), cols):
                    chunk = list(range(flat_i + start, flat_i + min(start + cols, len(entries))))
                    if cursor in chunk:
                        cursor_line = len(lines)
                    lines.append(("cells", chunk))
                flat_i += len(entries)

            top = 3
            avail = max(1, h - top - 2)
            scroll = 0
            if cursor_line >= avail:
                scroll = cursor_line - avail + 1
            for vi, (kind, val) in enumerate(lines[scroll:scroll + avail]):
                y = top + vi
                if kind == "hdr":
                    put(y, 1, f" {val} ", header_attr)
                    continue
                for col, fi in enumerate(val):
                    emoji = flat[fi][1][0]
                    cell = icon_cell(emoji) if emoji else "--"
                    attr = curses.A_REVERSE if fi == cursor else 0
                    put(y, 2 + col * 4, cell, attr)

            put(h - 2, 1, f" {flat[cursor][1][1]}", curses.A_BOLD)
            put(
                h - 1, 0,
                " ←/→/↑/↓=navigate  type=filter  Enter=confirm  Esc=back",
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    if filter_text:
                        filter_text = ""
                        sections, flat, cursor = rebuild(False)
                        continue
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if ch == curses.KEY_RIGHT:
                cursor = (cursor + 1) % len(flat)
            elif ch == curses.KEY_LEFT:
                cursor = (cursor - 1) % len(flat)
            elif ch == curses.KEY_DOWN:
                cursor = min(cursor + cols, len(flat) - 1)
            elif ch == curses.KEY_UP:
                cursor = max(cursor - cols, 0)
            elif ch == curses.KEY_SF:
                cursor = min(cursor + cols * JUMP_ROWS, len(flat) - 1)
            elif ch == curses.KEY_SR:
                cursor = max(cursor - cols * JUMP_ROWS, 0)
            elif ch == curses.KEY_NPAGE:
                cursor = min(cursor + cols * avail, len(flat) - 1)
            elif ch == curses.KEY_PPAGE:
                cursor = max(cursor - cols * avail, 0)
            elif ch == curses.KEY_HOME:
                cursor = 0
            elif ch == curses.KEY_END:
                cursor = len(flat) - 1
            elif ch in (10, curses.KEY_ENTER):
                chosen, name = flat[cursor][1]
                TAG_ICONS[tag] = chosen
                _save_tag_icons({
                    k: v for k, v in TAG_ICONS.items()
                    if _DEFAULT_TAG_ICONS.get(k, "") != v
                })
                self.flash_msg = f"[{tag}] icon set to {name}"
                return
            elif ch in (curses.KEY_BACKSPACE, 127, 8):
                if filter_text:
                    filter_text = filter_text[:-1]
                    sections, flat, cursor = rebuild(False)
            elif 32 <= ch < 127:
                filter_text += chr(ch)
                sections, flat, cursor = rebuild(False)

    def _settings_review_channels_value(self):
        prefs = _load_dash_prefs()
        channels, _ = review_channel_config(prefs)
        text = ", ".join(channels) or "none"
        if not isinstance(prefs.get(REVIEW_CHANNELS_PREF), list):
            text += " (from .env)"
        return text[:60]

    def _fetch_slack_channel_dir(self):
        """(channels, err); stashes token/identity for the enrichment thread."""
        token, err = slack_token()
        if not token:
            return [], err
        store = load_review_store()
        try:
            err = _ensure_identity(store, token, "", slack_api_get)
            if err:
                return [], err
            channels, err = list_slack_channels(store, token)
        except Exception as exc:  # noqa: BLE001 - network/URL errors become a status line
            return [], _first_line(exc, "slack unreachable")
        ident = store.get("identity") or {}
        self._slack_fetch_ident = {
            "token": token, "user_id": ident.get("user_id", ""),
            "team_id": ident.get("team_id", ""),
        }
        return channels, err

    def _start_channel_enrichment(self, cache):
        """Background activity enrichment of a directory snapshot; one thread at a time."""
        thread = getattr(self, "_channel_enrich_thread", None)
        ident = getattr(self, "_slack_fetch_ident", None)
        if (thread is not None and thread.is_alive()) or not ident or not cache["channels"]:
            return
        snapshot = copy.deepcopy(cache)
        snapshot["team_id"] = ident["team_id"]
        slot = {"done": 0, "total": len(snapshot["channels"]), "result": None}
        self._channel_enrich = slot

        def progress(done, total):
            slot["done"], slot["total"] = done, total

        def run():
            try:
                enrich_channel_activity(
                    snapshot, ident["token"], ident["user_id"], progress=progress,
                )
                if load_channel_dir().get("user_id") == snapshot.get("user_id"):
                    save_channel_dir(snapshot)
            except Exception:  # noqa: BLE001 - enrichment is best-effort
                pass
            slot["result"] = snapshot

        self._channel_enrich_thread = threading.Thread(target=run, daemon=True)
        self._channel_enrich_thread.start()

    def _settings_review_channels(self):
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        selected = list(review_channel_config()[0])
        filter_text = ""
        cursor = 0
        changed = False
        relocate = None
        cache = load_channel_dir()
        if cache["fetched_at"] is None:
            self._slack_channel_dir = None
        elif getattr(self, "_slack_channel_dir", "") is not None:
            self._slack_channel_dir = (cache["channels"], "")
        sort_mode = _load_dash_prefs().get(REVIEW_CHANNEL_SORT_PREF)
        if sort_mode not in REVIEW_CHANNEL_SORTS:
            sort_mode = REVIEW_CHANNEL_SORTS[0]

        def save():
            prefs = _load_dash_prefs()
            prefs[REVIEW_CHANNELS_PREF] = selected
            _save_dash_prefs(prefs)

        while True:
            if getattr(self, "_slack_channel_dir", None) is None:
                _h, _w, put = self._menu_frame(rows=7)
                put(0, 0, " Slack review channels", curses.A_BOLD)
                put(2, 1, "Loading Slack channels…", dim)
                self.scr.refresh()
                fetched, fetch_err = self._fetch_slack_channel_dir()
                self._slack_channel_dir = (fetched, fetch_err)
                if not fetch_err:
                    ident = getattr(self, "_slack_fetch_ident", {})
                    old = {c["id"]: c for c in cache["channels"]}
                    for chan in fetched:
                        prev = old.get(chan["id"], {})
                        chan["last_read"] = prev.get("last_read")
                        chan["own_last_ts"] = prev.get("own_last_ts")
                    cache = {
                        **empty_channel_dir(), "fetched_at": time.time(),
                        "user_id": ident.get("user_id", ""), "team_id": ident.get("team_id", ""),
                        "channels": fetched, "enriched_at": cache["enriched_at"],
                        "activity_sources": cache["activity_sources"],
                    }
                    save_channel_dir(cache)
                    self._start_channel_enrichment(cache)
            dir_err = self._slack_channel_dir[1]
            slot = getattr(self, "_channel_enrich", None)
            thread = getattr(self, "_channel_enrich_thread", None)
            enriching = thread is not None and thread.is_alive()
            if slot and slot["result"] is not None and not enriching:
                done_cache, slot["result"] = slot["result"], None
                if done_cache.get("user_id") == cache.get("user_id"):
                    fresh = {c["id"]: c for c in done_cache["channels"]}
                    for chan in cache["channels"]:
                        src = fresh.get(chan["id"])
                        if src:
                            chan["last_read"] = src.get("last_read")
                            chan["own_last_ts"] = src.get("own_last_ts")
                    cache["enriched_at"] = done_cache["enriched_at"]
                    cache["activity_sources"] = done_cache["activity_sources"]
                    save_channel_dir(cache)
            directory = cache["channels"]
            by_name = {c["name"]: c for c in directory}
            by_id = {c["id"]: c for c in directory}

            def entry(name, info):
                return {**(info or {}), "name": name, "_info": info}

            def haystack(e):
                return f"{e['name']} {e.get('id', '')}"

            chosen_entries = [
                entry(name, by_name.get(name) or by_id.get(name)) for name in selected
            ]
            rest_entries = [
                entry(info["name"], info) for info in directory
                if info["name"] not in selected and info["id"] not in selected
            ]
            rows = [
                (e["name"], True, e["_info"]) for e in filter_review_channels(
                    sort_review_channels(chosen_entries, sort_mode), filter_text, haystack)
            ] + [
                (e["name"], False, e["_info"]) for e in filter_review_channels(
                    sort_review_channels(rest_entries, sort_mode), filter_text, haystack)
            ]
            cursor = max(0, min(cursor, len(rows) - 1))
            if relocate is not None:
                for i, row in enumerate(rows):
                    if row[0] == relocate:
                        cursor = i
                        break
                relocate = None

            h, w, put = self._menu_frame()
            put(0, 0, " Slack review channels", curses.A_BOLD)
            filter_line = f" filter: {filter_text}" if filter_text else " filter: (type to filter)"
            put(1, 0, filter_line, 0 if filter_text else dim)
            put(1, len(filter_line) + 2, f"sort: {sort_mode} (Tab)", dim)
            put(2, 0, "─" * min(w, 50), curses.A_DIM)
            avail = max(1, h - 5)
            scroll = max(0, cursor - avail + 1)
            for vi, (name, checked, info) in enumerate(rows[scroll:scroll + avail]):
                i = scroll + vi
                label = f" [{'✓' if checked else ' '}] {name} "
                put(
                    3 + vi, 0, label, curses.A_REVERSE if i == cursor else 0,
                )
                if info:
                    note = info["id"] + (" private" if info["is_private"] else "")
                    activity = channel_activity(info)
                    if activity:
                        note += f" · {activity[0]} {_helper.format_age_fine(activity[1])}"
                elif not dir_err:
                    note = "not in your Slack channel list"
                else:
                    note = ""
                if note:
                    put(3 + vi, len(label) + 1, note, dim)
            if dir_err:
                status = f" slack: {dir_err}"
            else:
                status = f" {len(selected)} selected · {len(directory)} channels you're in"
                if cache["fetched_at"]:
                    status += f" · fetched {_helper.format_age_fine(cache['fetched_at'])} ago"
                if enriching:
                    status += f" · activity: {slot['done']}/{slot['total']}…"
                elif cache["enriched_at"]:
                    labels = [SLACK_ACTIVITY_SOURCE_LABELS.get(s, s)
                              for s in cache["activity_sources"]]
                    status += f" · activity from: {', '.join(labels) or 'updated/created only'}"
            put(h - 2, 0, status, dim)
            needs_signin = dir_err in (SLACK_NO_TOKEN, SLACK_TOKEN_EXPIRED)
            enter_hint = "Enter=sign in" if needs_signin and not rows else "Space/Enter=toggle"
            put(
                h - 1, 0,
                f" ↑/↓=navigate  {enter_hint}  type=filter (fuzzy)  Tab=sort"
                "  +=add by name/ID  Ctrl-R=refetch  Esc=back"
                + ("  Ctrl-L=sign in" if needs_signin else ""),
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    if filter_text:
                        filter_text = ""
                        continue
                    break
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, cursor, len(rows), avail)) is not None:
                cursor = nav
            elif ch == 18:
                self._slack_channel_dir = None
            elif ch == 9:
                relocate = rows[cursor][0] if rows else None
                sort_mode = REVIEW_CHANNEL_SORTS[
                    (REVIEW_CHANNEL_SORTS.index(sort_mode) + 1) % len(REVIEW_CHANNEL_SORTS)
                ]
                prefs = _load_dash_prefs()
                prefs[REVIEW_CHANNEL_SORT_PREF] = sort_mode
                _save_dash_prefs(prefs)
            elif ch == 12 and needs_signin:
                if self._settings_slack_signin():
                    cache = empty_channel_dir()
            elif ch in (10, curses.KEY_ENTER, ord(" ")):
                if not rows and needs_signin:
                    if self._settings_slack_signin():
                        cache = empty_channel_dir()
                elif rows:
                    name, checked, _info = rows[cursor]
                    if checked:
                        selected.remove(name)
                    else:
                        selected.append(name)
                    save()
                    changed = True
            elif ch == ord("+"):
                entered = self._input_prompt("Slack channel name (no #) or ID")
                for name in normalize_review_channels([entered or ""]):
                    if name not in selected:
                        selected.append(name)
                        save()
                        changed = True
            elif ch in (curses.KEY_BACKSPACE, 127, 8):
                filter_text = filter_text[:-1]
            elif 32 < ch < 127:
                filter_text += chr(ch)
        if changed:
            self.flash_msg = f"Slack review channels: {', '.join(selected) or 'none'}"
            self._fetch_prs(announce=True)

    def _settings_slack_signin(self):
        """Settings › PRs › Slack sign-in. Returns True once a working token is in place."""
        choice = self._fuzzy_pick(
            "Slack sign-in", list(SLACK_SIGNIN_CHOICES), lambda c: c[1], lambda c: c[1],
        )
        if choice is None:
            return False
        ok = self._slack_signin_claude() if choice[0] == "claude" else self._slack_signin_token()
        self._slack_signin_status = None
        if ok:
            self._slack_channel_dir = None
            clear_channel_dir()
            store = load_review_store()
            store["identity"] = {}
            save_review_store(store)
            if review_channel_config()[0]:
                self._fetch_prs(announce=True)
        return ok

    def _settings_slack_signin_value(self):
        if getattr(self, "_slack_signin_status", None) is None:
            self._slack_signin_status = SLACK_SOURCE_LABELS[slack_token_source()]
        return self._slack_signin_status

    def _slack_signin_claude(self):
        server = claude_slack_server_name()
        if not shutil.which("claude"):
            self.flash_msg = "claude not found on PATH — install Claude Code or paste a SLACK_USER_TOKEN instead"
            return False
        cmd = ["claude", "mcp", "login", server]
        failure = ""
        with self._terminal_released():
            print(f"\nSigning in to Slack through Claude Code: {' '.join(cmd)}\n"
                  "Finish in the browser; Ctrl-C cancels.\n", flush=True)
            try:
                proc = subprocess.run(cmd, cwd=_helper.WORKSPACE_STR)
            except KeyboardInterrupt:
                failure = "cancelled"
            except OSError as exc:
                failure = _first_line(exc, "could not run claude")
            else:
                if proc.returncode != 0:
                    failure = f"failed (claude mcp login exited {proc.returncode})"
                    print(f"\nclaude mcp login exited with status {proc.returncode}"
                          " — press Enter to return to the dashboard", flush=True)
                    with contextlib.suppress(EOFError, KeyboardInterrupt):
                        input()
        if failure:
            self.flash_msg = f"Slack sign-in {failure}"
            return False
        token, err = claude_code_slack_token()
        if not token:
            self.flash_msg = f"Slack sign-in did not complete: {err}"
            return False
        return self._announce_slack_login(token, "Claude Code login")

    def _slack_signin_token(self):
        where = open_in_logged_in_chrome(SLACK_APPS_URL, SLACK_WINDOW_HINTS)
        self.flash_msg = (
            "Opened api.slack.com/apps — your app → OAuth & Permissions → copy the User OAuth Token (xoxp-…) and paste it here"
            if where else f"Could not open a browser — visit {SLACK_APPS_URL}"
        )
        token = self._input_prompt(
            "Slack user token (xoxp-…; needs channels:read, groups:read, channels:history, groups:history)",
            mask=True,
        )
        if token is None or not token.strip():
            return False
        token = token.strip()
        label, err = slack_whoami(token)
        if err:
            self.flash_msg = f"Slack rejected the token ({err}) — not saved"
            return False
        try:
            _helper.save_slack_user_token(token)
        except OSError as exc:
            self.flash_msg = f"Could not save SLACK_USER_TOKEN: {exc}"
            return False
        if os.environ.get(_helper.SLACK_USER_TOKEN_KEY):
            self.flash_msg = f"Signed in to Slack as {label}; saved to .env, but SLACK_USER_TOKEN is exported in this shell and takes precedence"
        else:
            self.flash_msg = f"Signed in to Slack as {label} — SLACK_USER_TOKEN saved to {workspace_env_path()}"
        return True

    def _announce_slack_login(self, token, source):
        label, err = slack_whoami(token)
        if err:
            self.flash_msg = f"{source} stored a token Slack rejects ({err})"
            return False
        self.flash_msg = f"Signed in to Slack as {label} via {source}"
        return True

    PR_CONFIDENCE_HELP = {
        "any": "every link, including Jira-key suggestions (?) and transcript guesses (~)",
        "medium": "hide Jira-key suggestions (?)",
        "certain": "only manual links and PRs named in the job's name or prompt",
    }

    def _settings_pr_confidence(self):
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            h, _w, put = self._menu_frame()
            put(0, 0, " Min PR link confidence", curses.A_BOLD)
            put(1, 0, "─" * 50, curses.A_DIM)
            put(3, 2, f" ◂ {self.pr_link_min} ▸ ", curses.A_REVERSE)
            put(5, 2, self.PR_CONFIDENCE_HELP[self.pr_link_min], dim)
            put(
                h - 1, 0, " ←/→/Enter=change  Esc/q=back", dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            step = {curses.KEY_RIGHT: 1, 10: 1, curses.KEY_ENTER: 1,
                    curses.KEY_LEFT: -1}.get(ch)
            if step:
                idx = PR_LINK_MIN_CHOICES.index(self.pr_link_min)
                self.pr_link_min = PR_LINK_MIN_CHOICES[
                    (idx + step) % len(PR_LINK_MIN_CHOICES)
                ]
                prefs = _load_dash_prefs()
                prefs["pr_link_min_confidence"] = self.pr_link_min
                _save_dash_prefs(prefs)
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _settings_repo_abbrevs(self):
        repos = sorted(self.pr_abbrevs)
        if not repos:
            self.flash_msg = "No repos with PRs yet"
            return
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        sel = 0
        while True:
            h, _w, put = self._menu_frame()
            put(0, 0, " Repo abbreviations", curses.A_BOLD)
            put(1, 0, "─" * 50, curses.A_DIM)
            avail = max(1, h - 5)
            scroll = max(0, sel - avail + 1)
            for vi, repo in enumerate(repos[scroll:scroll + avail]):
                mark = " *" if repo in self.abbrev_overrides else ""
                attr = curses.A_REVERSE if scroll + vi == sel else 0
                put(
                    3 + vi, 2, f" {self.pr_abbrevs[repo]:<8} {repo}{mark} ", attr
                )
            put(
                h - 1, 0,
                " ↑/↓=navigate  Enter=edit (empty clears)  Esc/q=back", dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(repos), avail)) is not None:
                sel = nav
            elif ch in (10, curses.KEY_ENTER):
                repo = repos[sel]
                value = self._input_prompt(
                    f"Abbreviation for {repo}", allow_empty=True,
                    initial=self.abbrev_overrides.get(repo, ""),
                )
                if value is None:
                    continue
                overrides = dict(self.abbrev_overrides)
                if value.strip():
                    overrides[repo] = value.strip()
                else:
                    overrides.pop(repo, None)
                try:
                    save_repo_abbrev_overrides(overrides)
                except OSError as exc:
                    self.flash_msg = f"Could not save abbreviations: {exc}"
                    continue
                self.abbrev_overrides = overrides
                self._recompute_pr_links()
                repos = sorted(self.pr_abbrevs)
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _settings_columns(self):
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Hide/show columns", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            for i, (col_id, col_label) in enumerate(HIDEABLE_COLUMNS):
                visible = col_id not in self.hidden_columns
                mark = "✓" if visible else " "
                attr = curses.A_REVERSE if i == sel else 0
                put(3 + i, 2, f" [{mark}] {col_label} ", attr)
            put(
                h - 1, 0,
                " ↑/↓=navigate  Space/Enter=toggle  Esc/q=back",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(
                    ch, sel, len(HIDEABLE_COLUMNS), len(HIDEABLE_COLUMNS))) is not None:
                sel = nav
            elif ch in (ord(" "), 10, curses.KEY_ENTER):
                col_id = HIDEABLE_COLUMNS[sel][0]
                if col_id in self.hidden_columns:
                    self.hidden_columns.discard(col_id)
                else:
                    self.hidden_columns.add(col_id)
                prefs = _load_dash_prefs()
                prefs["hidden_columns"] = sorted(self.hidden_columns)
                _save_dash_prefs(prefs)
                # Hiding the Group column takes group sorting with it, the
                # same way switching grouping off does, so jobs never sort
                # by a value nobody can see.
                if (SORT_MODES[self.sort_idx] == "group"
                        and not self._show_group_column()):
                    self.sort_idx = 0
                    self._persist_view_mode()
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _settings_sort_cycle_value(self):
        return sort_cycle_summary(self.pinned_sort_modes)

    def _settings_sort_cycle(self):
        self.pinned_sort_modes = self._settings_mode_cycle(
            " Sort modes in s/Tab cycle", SORT_MODES, SORT_MODE_DESCRIPTIONS,
            self.pinned_sort_modes, _save_pinned_sort_modes, "s/Tab", "Sort-by picker",
        )

    def _settings_jira_sort_cycle_value(self):
        return sort_cycle_summary(self.pinned_jira_sort_modes)

    def _settings_jira_sort_cycle(self):
        self.pinned_jira_sort_modes = self._settings_mode_cycle(
            " Sort modes in g cycle", _jira.JIRA_SORT_MODES, JIRA_SORT_MODE_DESCRIPTIONS,
            self.pinned_jira_sort_modes, _save_pinned_jira_sort_modes, "g", "Sort-by picker",
        )

    def _settings_mode_cycle(self, title, modes, descriptions, pinned, save, keys, picker):
        pinned = list(pinned)
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, title, curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            for i, mode in enumerate(modes):
                mark = "✓" if mode in pinned else " "
                attr = curses.A_REVERSE if i == sel else 0
                label = f" [{mark}] {mode:<9} "
                put(3 + i, 2, label, attr)
                put(3 + i, 2 + len(label), descriptions[mode], curses.A_DIM)
            put(
                h - 2, 0,
                f" Nothing checked = {keys} cycles through every mode. "
                f"Same as ★ pins in the {picker}.",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            put(
                h - 1, 0,
                " ↑/↓=navigate  Space/Enter=toggle  Esc/q=back",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return pinned
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(modes), len(modes))) is not None:
                sel = nav
            elif ch in (ord(" "), 10, curses.KEY_ENTER):
                mode = modes[sel]
                if mode in pinned:
                    pinned.remove(mode)
                else:
                    pinned.append(mode)
                save(pinned)
            elif ch == ord("q"):
                return pinned

    def _settings_group_cycle_value(self):
        return group_cycle_summary(self.pinned_group_modes)

    def _settings_group_cycle(self):
        sel = 0
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Grouping modes in g cycle", curses.A_BOLD)
            put(1, 0, "─" * min(w, 60), curses.A_DIM)
            for i, mode in enumerate(GROUP_MODES):
                checked = mode == "none" or mode in self.pinned_group_modes
                mark = "✓" if checked else " "
                attr = curses.A_REVERSE if i == sel else 0
                label = f" [{mark}] {mode:<9} "
                put(3 + i, 2, label, attr)
                desc = GROUP_MODE_DESCRIPTIONS[mode]
                if mode == "none":
                    desc += "  (always in cycle)"
                put(3 + i, 2 + len(label), desc, curses.A_DIM)
            put(
                h - 2, 0,
                " Nothing checked = g cycles through every mode. "
                "Same as ★ pins in the Group-by picker (b).",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            put(
                h - 1, 0,
                " ↑/↓=navigate  Space/Enter=toggle  Esc/q=back",
                curses.color_pair(C_DIM) | curses.A_DIM,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(GROUP_MODES), len(GROUP_MODES))) is not None:
                sel = nav
            elif ch in (ord(" "), 10, curses.KEY_ENTER):
                mode = GROUP_MODES[sel]
                if mode == "none":
                    continue
                pinned = list(self.pinned_group_modes)
                if mode in pinned:
                    pinned.remove(mode)
                else:
                    pinned.append(mode)
                self.pinned_group_modes = pinned
                _save_pinned_group_modes(pinned)
            elif ch == ord("q"):
                return

    def _settings_jira_rich_warning(self):
        prefs = _load_dash_prefs()
        on = not prefs.get("jira_warn_rich_desc", True)
        prefs["jira_warn_rich_desc"] = on
        _save_dash_prefs(prefs)
        self.flash_msg = "Rich-description warning " + ("on" if on else "off")

    def _settings_jira_number(self, prompt, pref, current):
        text = self._input_prompt(prompt, initial=str(current))
        if text is None:
            return None
        text = text.strip()
        if not text.isdigit():
            self.flash_msg = "Enter a whole number of " + (
                "minutes" if pref == "jira_ghost_ttl_mins" else "days"
            )
            return None
        value = int(text)
        prefs = _load_dash_prefs()
        prefs[pref] = value
        _save_dash_prefs(prefs)
        return value

    def _settings_jira_ghost_ttl(self):
        value = self._settings_jira_number(
            "Ghost TTL in minutes (0 = this session only)",
            "jira_ghost_ttl_mins", self.jira_ghost_ttl,
        )
        if value is None:
            return
        self.jira_ghost_ttl = value
        self._rebuild_rows()
        self.flash_msg = f"Ghost TTL: {value} min"

    def _settings_jira_done_days(self):
        value = self._settings_jira_number(
            "Done window in days (0 = hide resolved tickets)",
            "jira_done_days", self.jira_done_days,
        )
        if value is None:
            return
        changed = value != self.jira_done_days
        self.jira_done_days = value
        if changed and self.jira and self.jira.client:
            self._start_jira_sync("full", announce=True, force=True)
            self.flash_msg = f"Done window: {value} days — full sync…"
        else:
            self.flash_msg = f"Done window: {value} days"

    def _settings_jira_sort(self):
        choice = self._fuzzy_pick(
            " Sort within group", list(_jira.JIRA_SORT_MODES),
            label=lambda m: ("✓ " if m == self.jira_sort else "  ") + m,
            haystack=lambda m: m,
        )
        if choice:
            self._jira_set_sort(choice)

    def _settings_jira_stale_days(self):
        value = self._settings_jira_number(
            "Stale after N days (0 = off)", "jira_stale_days", self.jira_stale_days,
        )
        if value is None:
            return
        self.jira_stale_days = value
        self._rebuild_rows()
        self.flash_msg = f"Stale after: {value} days"

    def _settings_jira_card_lines(self):
        choices = _jira.JIRA_CARD_LINE_CHOICES
        nxt = choices[(choices.index(self.jira_card_lines) + 1) % len(choices)] \
            if self.jira_card_lines in choices else 1
        self.jira_card_lines = nxt
        prefs = _load_dash_prefs()
        prefs["jira_card_lines"] = nxt
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self.flash_msg = f"Card lines: {nxt}"

    def _settings_username(self):
        value = self._input_prompt(
            "Username (GitHub / Slack handle; saved to .env)",
            allow_empty=True, initial=_helper.username(),
        )
        if value is None:
            return
        try:
            written = _helper.save_username(value)
        except OSError as exc:
            self.flash_msg = f"Could not save username: {exc}"
            return
        self.flash_msg = (
            f"Saved {', '.join(written)} to {workspace_env_path()}"
            if value.strip() else "Cleared username in .env"
        )

    @staticmethod
    def _settings_username_value():
        return _helper.username() or "not set"

    def _settings_jira_credentials(self):
        """Prompt for JIRA_EMAIL then JIRA_API_TOKEN, save to .env, rebuild the
        client and start a full sync. Returns True when credentials were saved."""
        cur_email, cur_token = _jira.jira_credentials(_helper.env_value)
        email = self._input_prompt(
            "Jira email (saved to .env)", initial=cur_email,
        )
        if email is None or not email.strip():
            return False
        where = open_in_logged_in_chrome(ATLASSIAN_TOKENS_URL, ATLASSIAN_WINDOW_HINTS)
        self.flash_msg = {
            "window": "Opened the API-tokens page in your Atlassian Chrome window — create a token, copy it, paste it here",
            "chrome": "Opened the API-tokens page in Chrome (no logged-in Atlassian window found) — create a token, copy it, paste it here",
            "browser": "Opened the API-tokens page in your browser — create a token, copy it, paste it here",
        }.get(where, f"Could not open a browser — visit {ATLASSIAN_TOKENS_URL}")
        token = self._input_prompt(
            "Jira API token — create one at id.atlassian.com/manage-profile/security/api-tokens"
            + (" (blank = keep current)" if cur_token else ""),
            allow_empty=True, mask=True,
        )
        if token is None:
            return False
        token = token.strip()
        if not token:
            if not cur_token:
                self.flash_msg = "Jira API token is required"
                return False
            token = None
        try:
            written = _helper.save_jira_credentials(email, token)
        except OSError as exc:
            self.flash_msg = f"Could not save Jira credentials: {exc}"
            return False
        new_email, new_token = _jira.jira_credentials(_helper.env_value)
        if self.jira is not None:
            if new_email != cur_email:
                self.jira.cache = _jira.fresh_cache(_jira.jira_base_url(_env_value))
                _jira.save_jira_cache(self.jira.cache)
                self.jira_ghosts_session = set()
                self.jira_cursor, self.jira_scroll = 0, 0
            self.jira.client = _jira.JiraClient(
                _jira.jira_base_url(_env_value), new_email, new_token
            )
            self.jira_error = ""
            self._start_jira_sync("full", announce=True, force=True)
            self._rebuild_rows()
        if os.environ.get("JIRA_EMAIL") or os.environ.get("JIRA_API_TOKEN"):
            self.flash_msg = (
                "Saved to .env, but JIRA_EMAIL/JIRA_API_TOKEN are exported in "
                "this shell and take precedence"
            )
        else:
            self.flash_msg = (
                f"Saved {', '.join(written)} to {workspace_env_path()} — syncing Jira…"
            )
        return True

    @staticmethod
    def _settings_jira_credentials_value():
        email, token = _jira.jira_credentials(_helper.env_value)
        if not email and not token:
            return "not set"
        return f"{email or '(no email)'} · " + ("token set" if token else "no token")

    def _settings_editor_mode(self):
        prefs = _load_dash_prefs()
        nxt = "normal" if resolve_editor_mode(prefs) == "vim" else "vim"
        prefs["editor_mode"] = nxt
        _save_dash_prefs(prefs)
        self.flash_msg = f"Editor mode: {nxt}"

    @staticmethod
    def _settings_editor_mode_value():
        """Current value shown next to the Settings entry: 'vim' or 'normal',
        noting when it comes from Claude Code's settings.json."""
        prefs = _load_dash_prefs()
        mode = resolve_editor_mode(prefs)
        if prefs.get("editor_mode") in EDITOR_MODES:
            return mode
        if _load_claude_user_settings().get("editorMode") in EDITOR_MODES:
            return f"{mode} (from Claude Code settings)"
        return f"{mode} (default)"

    def _settings_group_clustering(self):
        self.group_clustering = not self.group_clustering
        prefs = _load_dash_prefs()
        prefs["group_clustering"] = self.group_clustering
        _save_dash_prefs(prefs)
        reset_sort = (
            SORT_MODES[self.sort_idx] == "group" and not self._show_group_column()
        )
        if reset_sort:
            self.sort_idx = 0
            self._persist_view_mode()
        self.selected.clear()
        self._rebuild_rows()
        state = "on" if self.group_clustering else "off (members listed flat; Group column shown)"
        self.flash_msg = f"Group clustering {state}" + (
            " (sort by group → date)" if reset_sort else ""
        )

    def _settings_name_display(self):
        self.name_display = "name" if self.name_display == "prompt" else "prompt"
        prefs = _load_dash_prefs()
        prefs["name_display"] = self.name_display
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self.flash_msg = (
            "Name column: original prompt" if self.name_display == "prompt"
            else "Name column: given name"
        )

    def _settings_name_display_value(self):
        return "original prompt" if self.name_display == "prompt" else "given name"

    def _settings_group_clustering_value(self):
        return "on" if self.group_clustering else "off"

    def _settings_open_new_jobs(self):
        self.open_new_jobs = not getattr(self, "open_new_jobs", False)
        prefs = _load_dash_prefs()
        prefs["open_new_jobs"] = self.open_new_jobs
        _save_dash_prefs(prefs)
        self.flash_msg = "Open new jobs: " + (
            "on (new jobs open straight away)" if self.open_new_jobs
            else "off (new jobs stay in the table)"
        )

    def _settings_open_new_jobs_value(self):
        return "on" if getattr(self, "open_new_jobs", False) else "off"

    def _settings_job_scope(self):
        self._action_toggle_scope()

    def _settings_job_scope_value(self):
        return "all projects" if self._all_projects() else "this project"

    # ── Model settings handlers ──────────────────────────────────────

    def _settings_claude_model(self):
        self._action_pick_claude_model()

    @staticmethod
    def _settings_claude_model_value():
        m = _get_model()
        return model_display_name(m) if m else "not set"

    def _settings_claude_effort(self):
        self._action_pick_effort()

    @staticmethod
    def _settings_claude_effort_value():
        return _get_effort_level() or "not set"

    def _settings_devin_model(self):
        self._action_pick_devin_model()

    @staticmethod
    def _settings_devin_model_value():
        m = _get_devin_model()
        return model_display_name(m) if m else "not set"

    def _settings_jira_hide_empty(self):
        self.jira_hide_empty = not self.jira_hide_empty
        prefs = _load_dash_prefs()
        prefs["jira_hide_empty_columns"] = self.jira_hide_empty
        _save_dash_prefs(prefs)
        self._rebuild_rows()
        self.flash_msg = "Hide empty groups " + ("on" if self.jira_hide_empty else "off")

    def _settings_jira_sprint_join(self):
        self.jira_sprint_join = not self.jira_sprint_join
        self._jira_sprint_join_session = None
        prefs = _load_dash_prefs()
        prefs["jira_sprint_join"] = self.jira_sprint_join
        _save_dash_prefs(prefs)
        self.flash_msg = "Sprint join " + ("on" if self.jira_sprint_join else "off")

    def _settings_jira_notify(self):
        prefs = _load_dash_prefs()
        prefs["jira_notify_watched"] = not prefs.get("jira_notify_watched", True)
        _save_dash_prefs(prefs)
        self.jira_notify = _jira.jira_notify_enabled(prefs)
        if os.environ.get("SB_AGENTS_JIRA_NOTIFY", "").strip() == "0":
            self.flash_msg = "Jira notifications off (SB_AGENTS_JIRA_NOTIFY=0)"
        else:
            self.flash_msg = "Jira notifications " + ("on" if self.jira_notify else "off")

    @staticmethod
    def _on_off(flag):
        return "on" if flag else "off"

    def _settings_jira_card_lines_value(self):
        return "2 rows" if self.jira_card_lines == 2 else "1 row"

    def _settings_jira_done_days_value(self):
        return f"{self.jira_done_days} days"

    def _settings_jira_ghost_ttl_value(self):
        return f"{self.jira_ghost_ttl} min"

    def _settings_jira_stale_days_value(self):
        return f"{self.jira_stale_days} days" if self.jira_stale_days else "off"

    def _settings_jira_sort_value(self):
        return self.jira_sort

    def _settings_jira_hide_empty_value(self):
        return self._on_off(self.jira_hide_empty)

    def _settings_jira_sprint_join_value(self):
        return self._on_off(self.jira_sprint_join)

    def _settings_jira_notify_value(self):
        env_off = os.environ.get("SB_AGENTS_JIRA_NOTIFY", "").strip() == "0"
        return self._on_off(self.jira_notify and not env_off)

    @staticmethod
    def _settings_jira_rich_warning_value():
        return Dashboard._on_off(_load_dash_prefs().get("jira_warn_rich_desc", True))

    def _settings_jira_columns_value(self):
        jira = getattr(self, "jira", None)
        if jira is None:
            return "unavailable"
        total = len(jira.columns["columns"])
        hidden = len(jira.hidden)
        column_ids = {c["id"] for c in jira.columns["columns"]}
        folded = len(column_ids & jira.collapsed - jira.hidden)
        return f"{total - hidden} shown · {folded} folded · {hidden} hidden"

    def _settings_jira_columns(self):
        if getattr(self, "jira", None) is None:
            self.flash_msg = "Jira is not available"
            return
        columns = self.jira.columns["columns"]
        sel = 0
        dim = curses.color_pair(C_DIM) | curses.A_DIM
        while True:
            h, w, put = self._menu_frame()
            put(0, 0, " Jira columns", curses.A_BOLD)
            put(1, 0, "─" * min(w, 50), curses.A_DIM)
            for i, col in enumerate(columns):
                if col["id"] in self.jira.hidden:
                    mark = " "
                elif col["id"] in self.jira.collapsed:
                    mark = "-"
                else:
                    mark = "✓"
                attr = curses.A_REVERSE if i == sel else 0
                label = f" [{mark}] {col['title']} "
                put(3 + i, 2, label, attr)
                x = 2 + len(label) + 1
                preview = _jira.fit(", ".join(col.get("statuses") or []), max(0, w - x - 1))
                put(3 + i, x, preview.rstrip(), dim)
            put(
                h - 1, 0,
                " ↑/↓=navigate  Space=cycle ✓/-/hidden  e=edit statuses  Esc/q=back",
                dim,
            )
            self.scr.refresh()
            ch = self._getch()
            if ch == -1:
                continue
            if ch == 27:
                seq = self._read_escape_seq()
                if seq == "":
                    self._rebuild_rows()
                    return
                decoded = self.decode_escape_key(seq)
                if decoded is not None:
                    ch = decoded
            if (nav := menu_nav(ch, sel, len(columns), len(columns))) is not None:
                sel = nav
            elif ch in (ord(" "), 10, curses.KEY_ENTER):
                col_id = columns[sel]["id"]
                if col_id in self.jira.hidden:
                    self.jira.hidden.discard(col_id)
                elif col_id in self.jira.collapsed:
                    self.jira.collapsed.discard(col_id)
                    self.jira.hidden.add(col_id)
                else:
                    self.jira.collapsed.add(col_id)
                prefs = _load_dash_prefs()
                prefs["jira_hidden_columns"] = sorted(self.jira.hidden)
                prefs["jira_collapsed_columns"] = sorted(self.jira.collapsed)
                _save_dash_prefs(prefs)
            elif ch == ord("e"):
                col = columns[sel]
                text = self._input_prompt(
                    f"Statuses for {col['title']} (comma-separated)",
                    initial=", ".join(col.get("statuses") or []), allow_empty=True,
                )
                if text is None:
                    continue
                col["statuses"] = _jira.parse_status_list(text)
                if not _jira.save_columns_config(self.jira.columns):
                    self.flash_msg = "jira: could not write columns file"
                else:
                    self.flash_msg = f"Statuses for {col['title']}: {len(col['statuses'])}"
                self._rebuild_rows()
            elif ch == ord("q"):
                self._rebuild_rows()
                return

    def _maybe_auto_refresh(self):
        """
        Idle-tick poll. Once AUTO_REFRESH_SECS has passed, re-read jobs,
        pins and the sidecar from disk so the table keeps up with jobs
        that start, change state or finish while the dashboard sits open.

        Silent by design: it holds the cursor on the same job and leaves
        flash_msg alone, so a poll never stomps the message from the last
        action. Skipped while a search is being typed, so rows do not move
        under a half-finished query.

        Returns True when a reload actually happened.
        """
        if self.searching:
            return False
        reloaded = False
        every = auto_refresh_secs()
        if every and time.monotonic() - self.last_reload >= every:
            keep_id = self.rows[self.cursor]["id"] if self.rows else None
            self.reload()
            if keep_id:
                self._select_by_id(keep_id)
            reloaded = True
        live_every = activity_refresh_secs()
        last_poll = getattr(self, "_last_activity_poll", None)
        if (
            live_every and not reloaded and last_poll is not None
            and time.monotonic() - last_poll >= live_every
        ):
            self._start_mem_map()
        pr_every = pr_refresh_secs()
        if (
            getattr(self, "tab", TAB_JOBS) == TAB_PRS and pr_every
            and not getattr(self, "zombie_mode", False)
            and getattr(self, "prs_fetched_at", None) is not None
            and time.monotonic() - self.prs_fetched_at >= pr_every
        ):
            self._fetch_prs()
        jira = getattr(self, "jira", None)
        if (
            jira is not None and jira.client is not None
            and not getattr(self, "zombie_mode", False)
            and (self._jira_shown or jira.cache.get("synced_at"))
        ):
            self._start_jira_sync()
        docker_every = _docker.docker_refresh_secs()
        if (
            getattr(self, "tab", TAB_JOBS) == TAB_DOCKER and docker_every
            and not getattr(self, "zombie_mode", False)
            and not self._docker_sync_in_flight()
            and (
                self.docker_fetched_mono is None
                or time.monotonic() - self.docker_fetched_mono >= docker_every
            )
        ):
            self._start_docker_sync()
        return reloaded

    def _action_refresh(self):
        """r: re-read jobs, pins and sidecar from disk, keeping the cursor
        on whatever row it was on."""
        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        self.reload()
        if keep_id:
            self._select_by_id(keep_id)
        self.flash_msg = f"Refreshed — {self.total_jobs} job(s)"

    def _pr_targets(self):
        """Selected PR rows (row order), else the PR under the cursor."""
        if self.selected:
            return [
                r for r in self.rows
                if r["kind"] == ROW_PR and r["id"] in self.selected
            ]
        if self.rows and self.cursor < len(self.rows):
            row = self.rows[self.cursor]
            if row["kind"] == ROW_PR:
                return [row]
        return []

    def _pr_dict_for_url(self, url):
        """PRs-tab shaped dict for a linked URL: the fetched PR when the cache has it, else parsed from the URL."""
        pr = self.pr_by_url.get(url)
        if pr:
            return pr
        m = PR_URL_RE.search(url)
        if not m:
            return None
        return {"id": url, "url": url, "repo": f"{m.group(1)}/{m.group(2)}",
                "repo_short": m.group(2), "number": int(m.group(3)), "title": "",
                "is_issue": False}

    def _job_tab_pr_targets(self, verb):
        """PR(s) behind the Jobs-tab cursor row: [] when the row has none, None when the picker was cancelled."""
        if self.selected or not self.rows or self.cursor >= len(self.rows):
            return []
        row = self.rows[self.cursor]
        kind = row.get("kind")
        if kind == ROW_JOB_PR:
            urls = [row["url"]]
        elif kind == ROW_JOBGROUP_HEADER and row.get("pr_url"):
            urls = [row["pr_url"]]
        elif kind in JOB_ROW_KINDS and row.get("prs"):
            urls = list(row["prs"])
        else:
            return []
        prs = [p for p in map(self._pr_dict_for_url, urls) if p]
        if len(prs) <= 1:
            return prs
        choice = self._fuzzy_pick(
            f"{verb} which PR?", prs, label=self._pr_label,
            haystack=lambda p: f"{p['repo_short']}#{p['number']} {p['title']}",
        )
        return None if choice is None else [choice]

    # ── PR ↔ job links ────────────────────────────────────────────────

    @staticmethod
    def _pr_flash_label(url):
        m = PR_URL_RE.search(url)
        return f"{m.group(2)}#{m.group(3)}" if m else url

    def _apply_pr_link_toggles(self, pairs):
        """Toggle each (job_id, url) in the sidecar (a Jira suggestion is
        confirmed instead); returns (linked, unlinked, confirmed) counts, or
        None when the sidecar could not be written."""
        known = known_repos_from_prs(self.prs)
        jobs = {j["_id"]: j for j in self.jobs}
        linked = unlinked = confirmed = 0
        for jid, url in pairs:
            job = jobs.get(jid)
            if job is None:
                continue
            meta = self.sidecar.get(jid, {})
            scan = (self.pr_link_scan.get(jid) or {}).get("urls", [])
            jira = jira_pr_candidates(
                [job], self.sidecar, known, self.prs
            ).get(jid)
            bare = {**meta, "prLinks": [], "prUnlinks": []}
            auto = url in job_pr_links(job, bare, scan, known, jira)
            current = job_pr_links(job, meta, scan, known, jira)
            suggested = current.get(url) == "jira"
            new_meta = toggle_pr_link(meta, url, auto, suggested)
            if new_meta:
                self.sidecar[jid] = new_meta
            else:
                self.sidecar.pop(jid, None)
            if suggested:
                confirmed += 1
            elif url in job_pr_links(job, new_meta, scan, known, jira):
                linked += 1
            else:
                unlinked += 1
        try:
            self._save_sidecar()
        except OSError as exc:
            self.flash_msg = f"Could not write sidecar: {exc}"
            return None
        self._recompute_pr_links()
        return linked, unlinked, confirmed

    @staticmethod
    def _link_flash(counts, label):
        linked, unlinked, confirmed = counts
        parts = []
        if confirmed:
            parts.append(f"Confirmed {confirmed} job(s) → {label}")
        if linked:
            parts.append(f"Linked {linked} job(s) → {label}")
        if unlinked:
            parts.append(f"Unlinked {unlinked} job(s) from {label}")
        return "; ".join(parts) or "No change"

    def _pr_picker_candidates(self):
        seen, prs = set(), []
        for kind in PR_KINDS:
            for p in self.prs.get(kind, []):
                if p["url"] not in seen and not p.get("is_issue"):
                    seen.add(p["url"])
                    prs.append(p)
        prs.sort(key=lambda p: p.get("created", ""), reverse=True)
        prs.sort(key=lambda p: -self._pr_tier(p["url"]))
        return prs

    def _action_link_pr(self):
        """L (Jobs tab): toggle a PR link on the selected job(s); on a PR
        row, unlink that PR."""
        row = self.rows[self.cursor] if self.rows else None
        if not self.selected and row and row["kind"] == ROW_JOB_PR:
            counts = self._apply_pr_link_toggles([(row["job_id"], row["url"])])
            if counts is None:
                return
            self._rebuild_rows()
            self._select_by_id(row["job_id"])
            self.flash_msg = self._link_flash(
                counts, self._pr_flash_label(row["url"])
            )
            return
        ids = self._selected_job_ids()
        if not ids:
            self.flash_msg = "Select a job first"
            return
        by_source = [
            (u, src) for jid in ids
            for u, src in self.pr_link_sources.get(jid, {}).items()
        ]
        linked_urls = {u for u, src in by_source if src != "jira"}
        suggested_urls = {u for u, src in by_source if src == "jira"} - linked_urls
        n = len(ids)
        url = self._pick_pr(
            f"Link PR to {n} job{'s' if n != 1 else ''}",
            self._pr_picker_candidates(), linked_urls, suggested_urls,
        )
        if not url:
            return
        counts = self._apply_pr_link_toggles([(jid, url) for jid in ids])
        if counts is None:
            return
        self._rebuild_keeping_cursor()
        self.flash_msg = self._link_flash(counts, self._pr_flash_label(url))

    def _action_open_job_prs(self):
        """P (Jobs tab): open every PR linked to the job under the cursor."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_JOBGROUP_HEADER and row.get("pr_url"):
            self.flash_msg = f"Opened {open_urls([row['pr_url']])} PR(s) in browser"
            return
        job_id = row["job_id"] if row["kind"] == ROW_JOB_PR else row["id"]
        if row["kind"] not in JOB_ROW_KINDS + (ROW_JOB_PR,):
            return
        urls = self.pr_links_by_job.get(job_id, [])
        if not urls:
            self.flash_msg = "No PRs linked — press L to link one"
            return
        self.flash_msg = f"Opened {open_urls(urls)} PR(s) in browser"

    def _action_jump_pr_tab(self):
        """J (Jobs tab): show the row's linked PR in the PRs tab."""
        targets = self._job_tab_pr_targets("Show")
        if targets is None:
            return
        if not targets:
            self.flash_msg = "No PR here — expand a job's PRs (e) or link one (L)"
            return
        url = targets[0]["url"]
        label = self._pr_flash_label(url)
        self._switch_tab(TAB_PRS)
        if not self._select_pr_row(url) and self.search:
            self.search = ""
            self._rebuild_rows()
            self._select_pr_row(url)
        if self.rows and self.rows[self.cursor].get("id") == url:
            self.flash_msg = f"Showing {label} in the PRs tab"
            return
        self._switch_tab(TAB_JOBS)
        self.flash_msg = (
            f"{label} isn't listed yet — PRs still loading, try again"
            if self._prs_fetch_in_flight()
            else f"{label} isn't in the PRs tab (it only lists PRs involving you)"
        )

    def _select_pr_row(self, url):
        """Cursor onto the PRs-tab row for `url`; False when it isn't listed."""
        for i, r in enumerate(self.rows):
            if r["kind"] == ROW_PR and r["id"] == url:
                self.cursor = i
                self._clamp_scroll()
                return True
        return False

    def _action_pr_link_job(self):
        """L (PRs tab): unlink the highlighted job row, else pick a job to
        toggle on the selected PR(s)."""
        row = self.rows[self.cursor] if self.rows else None
        if row and row["kind"] == ROW_PR_JOB and not self.selected:
            counts = self._apply_pr_link_toggles(
                [(row["job_id"], row["pr_url"])]
            )
            if counts is None:
                return
            self._rebuild_rows()
            self._select_by_id(row["pr_url"])
            self.flash_msg = self._link_flash(
                counts, self._pr_flash_label(row["pr_url"])
            )
            return
        targets = [
            r["url"] for r in self._pr_targets() if not r.get("is_issue")
        ]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        tset = set(targets)
        linked_ids = {
            jid for url in tset for jid in self.pr_links_by_pr.get(url, [])
        }
        candidates = sort_jobs_running_first(self._enriched_jobs())
        n = len(targets)
        jid = self._pick_job(
            f"Link a job to {n} PR{'s' if n != 1 else ''}",
            candidates, linked_ids,
        )
        if not jid:
            return
        counts = self._apply_pr_link_toggles([(jid, url) for url in targets])
        if counts is None:
            return
        self.expanded_prs = set(self.expanded_prs) | tset
        self._persist_expanded_prs()
        self._rebuild_keeping_cursor()
        label = (
            self._pr_flash_label(targets[0]) if n == 1 else f"{n} PRs"
        )
        self.flash_msg = self._link_flash(counts, label)

    def _persist_expanded_prs(self):
        """Write the expanded-PR set to the prefs file, dropping URLs that
        left the PR cache."""
        live = {p["url"] for items in self.prs.values() for p in items}
        if live:
            self.expanded_prs = set(self.expanded_prs) & live
        try:
            _save_expanded_prs(self.expanded_prs)
        except OSError:
            pass

    def _persist_expanded_job_prs(self):
        live = {j["_id"] for j in self.jobs}
        self.expanded_job_prs = set(self.expanded_job_prs) & live
        try:
            _save_expanded_job_prs(self.expanded_job_prs)
        except OSError:
            pass

    def _set_job_prs_expanded(self, jid, expanded):
        current = set(self.expanded_job_prs)
        self.expanded_job_prs = current | {jid} if expanded else current - {jid}
        self._persist_expanded_job_prs()
        self._rebuild_rows()
        self._select_by_id(jid)

    def _toggle_job_prs(self, row):
        if not row.get("prs"):
            self.flash_msg = "No PRs linked — press L to link one"
            return
        self._set_job_prs_expanded(row["id"], row["id"] not in self.expanded_job_prs)

    def _set_pr_expanded(self, urls, expanded, land_on=None):
        urls = set(urls)
        current = set(self.expanded_prs)
        self.expanded_prs = current | urls if expanded else current - urls
        self._persist_expanded_prs()
        self._rebuild_rows()
        if land_on:
            self._select_by_id(land_on)

    def _toggle_pr_expand(self):
        """e (PRs tab): expand / collapse the linked jobs of the PR under
        the cursor (or of a job row's parent PR)."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_PR_JOB:
            url = row["pr_url"]
        elif row["kind"] == ROW_PR:
            url = row["url"]
            if not row.get("job_count"):
                self.flash_msg = "No jobs linked — press L to link one"
                return
        else:
            return
        self._set_pr_expanded(
            [url], url not in self.expanded_prs, land_on=url
        )

    def _action_pr_expand_all(self):
        """E (PRs tab): expand every PR that has linked jobs, or collapse
        them all when every one is already expanded."""
        urls = {
            r["url"] for r in self.rows
            if r["kind"] == ROW_PR and r.get("job_count")
        }
        if not urls:
            self.flash_msg = "No linked jobs to expand"
            return
        expand = not urls <= set(self.expanded_prs)
        self._set_pr_expanded(urls, expand)
        self.flash_msg = (
            f"{'Expanded' if expand else 'Collapsed'} {len(urls)} PR(s)"
        )

    def _collapse_pr_at_cursor(self):
        """←: collapse the PR's job rows (never expands)."""
        if not self.rows:
            return
        row = self.rows[self.cursor]
        if row["kind"] == ROW_PR_JOB:
            url = row["pr_url"]
        elif row["kind"] == ROW_PR and row.get("expanded"):
            url = row["url"]
        else:
            return
        self._set_pr_expanded([url], False, land_on=url)

    def _pr_job_at_cursor(self):
        if self.rows and self.cursor < len(self.rows):
            row = self.rows[self.cursor]
            if row["kind"] == ROW_PR_JOB:
                return {**row, "id": row["job_id"]}
        return None

    def _peek_pr_job(self):
        job = self._pr_job_at_cursor()
        if job:
            self._view_thread(job)

    def _pr_tier(self, url):
        if url in self.pr_active:
            return 3
        if url in self.pr_current:
            return 2
        if url in self.pr_pinned:
            return 1
        return 0

    def _commit_pr_pins(self, pinned, current, active=None):
        keep_id = self.rows[self.cursor]["id"] if self.rows else None
        if active is None:
            active = self.pr_active
        self.pr_pinned, self.pr_current, self.pr_active = pinned, current, active
        write_pr_pins(self.jobs_dir, pinned, current, active)
        self.selected.clear()
        self._rebuild_rows()
        if keep_id:
            self._select_by_id(keep_id)
        self._clamp_scroll()

    @staticmethod
    def _toggle_urls(urls, targets):
        urls = list(urls)
        on = off = 0
        for url in targets:
            if url in urls:
                urls.remove(url)
                off += 1
            else:
                urls.append(url)
                on += 1
        return urls, on, off

    def _action_pr_current(self):
        targets = [r["url"] for r in self._pr_targets()]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        current, on, off = self._toggle_urls(self.pr_current, targets)
        self._commit_pr_pins(list(self.pr_pinned), current)
        if on and off:
            self.flash_msg = f"Marked {on} current, unmarked {off}"
        elif on:
            self.flash_msg = f"Marked {on} as current"
        else:
            self.flash_msg = f"Unmarked {off} current"

    def _action_pr_active(self):
        targets = [r["url"] for r in self._pr_targets()]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        active, on, off = self._toggle_urls(self.pr_active, targets)
        pinned = list(self.pr_pinned)
        current = list(self.pr_current)
        for url in targets:
            if url in active:
                if url not in pinned:
                    pinned.append(url)
                if url not in current:
                    current.append(url)
        self._commit_pr_pins(pinned, current, active)
        if on and off:
            self.flash_msg = f"Marked {on} active, unmarked {off}"
        elif on:
            self.flash_msg = f"Marked {on} as active"
        else:
            self.flash_msg = f"Unmarked {off} active"

    def _action_pr_pin(self):
        targets = [r["url"] for r in self._pr_targets()]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        pinned, on, off = self._toggle_urls(self.pr_pinned, targets)
        self._commit_pr_pins(pinned, list(self.pr_current))
        if on and off:
            self.flash_msg = f"Pinned {on}, unpinned {off} PR(s)"
        elif on:
            self.flash_msg = f"Pinned {on} PR(s) — moved to top"
        else:
            self.flash_msg = f"Unpinned {off} PR(s)"

    def _action_pr_tier(self, delta):
        targets = [r["url"] for r in self._pr_targets()]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        pinned, current, active = (
            list(self.pr_pinned), list(self.pr_current), list(self.pr_active)
        )
        changed = Counter()
        for url in targets:
            old = self._pr_tier(url)
            new = max(0, min(3, old + delta))
            if new == old:
                continue
            if new >= 1 and url not in pinned:
                pinned.append(url)
            if new == 0 and url in pinned:
                pinned.remove(url)
            if new >= 2 and url not in current:
                current.append(url)
            if new < 2 and url in current:
                current.remove(url)
            if new == 3 and url not in active:
                active.append(url)
            if new < 3 and url in active:
                active.remove(url)
            changed[self.TIER_NAMES[new]] += 1
        if not changed:
            edge = 3 if delta > 0 else 0
            self.flash_msg = f"Already {self.TIER_NAMES[edge]}"
            return
        self._commit_pr_pins(pinned, current, active)
        verb = "Promoted" if delta > 0 else "Demoted"
        summary = ", ".join(f"{n} to {tier}" for tier, n in changed.items())
        self.flash_msg = f"{verb} {summary}"

    @staticmethod
    def _pr_label(pr):
        return f"{pr['repo_short']}#{pr['number']}  {pr['title'][:50]}"

    def _action_pr_open(self):
        job = None if self.selected else self._pr_job_at_cursor()
        if job:
            self._open_in_claude(job)
            return
        targets = self._pr_targets()
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        n = open_urls([r["url"] for r in targets])
        self.flash_msg = f"Opened {n} PR(s) in browser"

    def _action_pr_open_slack(self):
        """s (PRs tab): open the Slack review thread of the selected PR(s)."""
        targets = self._pr_targets()
        job = self._pr_job_at_cursor()
        if not targets and job:
            targets = [
                r for r in self.rows
                if r["kind"] == ROW_PR and r["url"] == job["pr_url"]
            ]
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        urls = [t["slack_permalink"] for t in targets if t.get("slack_permalink")]
        if not urls:
            self.flash_msg = "No Slack thread known for " + (
                "these PRs" if len(targets) > 1 else "this PR"
            )
            return
        n = open_urls(urls)
        missing = len(targets) - len(urls)
        self.flash_msg = f"Opened {n} Slack thread(s)" + (
            f" — {missing} PR(s) have none" if missing else ""
        )

    def _action_pr_thread(self):
        """v / click 💬 (PRs tab): Slack thread modal with a reply box."""
        pr = None
        row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
        if row is not None and row["kind"] == ROW_PR:
            pr = row
        elif row is not None and row["kind"] == ROW_PR_JOB:
            pr = next(
                (r for r in self.rows
                 if r["kind"] == ROW_PR and r["url"] == row["pr_url"]),
                None,
            )
        else:
            targets = self._pr_targets()
            pr = targets[0] if targets else None
        if pr is None:
            self.flash_msg = "Select a PR first"
            return
        ref = slack_thread_ref(pr)
        if ref is None:
            self.flash_msg = "No Slack thread known for this PR"
            return
        token, err = slack_token()
        if not token:
            self.flash_msg = err
            return
        self._slack_thread_modal(pr, ref[0], ref[1], token)

    def _slack_thread_load(self, st, token):
        messages, err = fetch_slack_thread(st.channel_id, st.ts, token)
        if err:
            self.flash_msg = "slack: " + err
            return
        st.messages = messages
        self._slack_thread_names(st, token)

    def _slack_thread_names(self, st, token):
        if not hasattr(self, "_slack_user_names"):
            self._slack_user_names = {}
        ids = sorted({m["user"] for m in st.messages if m.get("user")})
        st.names = slack_user_names(ids, token, self._slack_user_names)

    @staticmethod
    def _slack_thread_avail(h):
        return max(1, h - 3 - (3 if h >= 12 else 0))

    def _draw_slack_thread(self, st, h, w, flush=True):
        pr = st.pr
        self.scr.erase()
        title = f" 💬 {pr['repo_short']}#{pr['number']} — #{st.channel} thread ({len(st.messages)})"
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        used = display_width(title)
        self._safe_addstr(
            0, used,
            _jira.fit(f"  {pr.get('title', '')}", max(0, w - used - 1)).rstrip(),
            curses.A_DIM,
        )
        # The rule row doubles as the flash line: the footer is hidden under
        # the reply editor, so a failed post would otherwise go unexplained.
        if self.flash_msg:
            self._safe_addstr(
                1, 0, fit_cells(f" {self.flash_msg}", w - 1),
                curses.color_pair(C_YELLOW) | curses.A_BOLD,
            )
        else:
            self._safe_addstr(1, 0, "─" * (w - 1), curses.A_DIM)
        avail = self._slack_thread_avail(h)
        for i in range(avail):
            if st.scroll + i >= len(st.lines):
                break
            segments, attr = st.lines[st.scroll + i]
            self._jira_draw_segments(2 + i, 0, segments, attr, w - 1)
        if h >= 12:
            inner = max(0, w - 3)
            border = curses.A_DIM
            top = "╭─ Reply " + "─" * max(0, inner - 8) + "╮"
            self._safe_addstr(h - 4, 0, fit_cells(top, w - 1), border)
            self._safe_addstr(h - 3, 0, "│ > ", border)
            hint = fit_cells("Type a reply… (Enter or a)", max(0, inner - 3))
            self._safe_addstr(
                h - 3, 4, hint, curses.color_pair(C_DIM) | curses.A_DIM
            )
            self._safe_addstr(h - 3, w - 2, "│", border)
            self._safe_addstr(h - 2, 0, fit_cells("╰" + "─" * inner + "╯", w - 1), border)
        self._safe_addstr(
            h - 1, 0,
            " ←/q=back  Enter/a=reply  j/k=scroll  PgUp/PgDn  g/G=top/end  "
            "r=refresh  o=Slack  y=copy link",
            curses.color_pair(C_DIM) | curses.A_DIM,
        )
        if flush:
            self.scr.refresh()

    def _slack_thread_reply(self, st, token):
        initial = ""
        self._editor_backdrop = lambda flush=False: self._draw_slack_thread(
            st, *self.scr.getmaxyx(), flush=flush
        )
        try:
            while True:
                text = self._edit_text(
                    f"Reply in #{st.channel}", multiline=True, required=True,
                    confirm_cancel=True, allow_images=False, complete_slash=False,
                    hint=SLACK_REPLY_EDITOR_HINT, cancel_title="Discard this reply?",
                    initial=initial,
                )
                if text is None:
                    return
                try:
                    data = slack_api_post(
                        "chat.postMessage",
                        {"channel": st.channel_id, "thread_ts": st.ts, "text": text},
                        token,
                    )
                except Exception as exc:  # noqa: BLE001 - network/URL errors become a status line
                    self.flash_msg = "slack: " + _first_line(exc, "slack unreachable")
                    initial = text
                    continue
                if data.get("ok"):
                    st.messages.append(data.get("message") or {
                        "user": "", "text": text,
                        "ts": data.get("ts") or f"{time.time():.6f}",
                    })
                    self._slack_thread_names(st, token)
                    st.follow_end = True
                    st.wrapped_w = -1
                    self.flash_msg = f"Reply posted to #{st.channel}"
                    return
                error = data.get("error") or "slack error"
                if error in ("missing_scope", "not_allowed_token_type"):
                    self.flash_msg = (
                        "slack: token can't post (needs chat:write) — paste a user "
                        "token with chat:write (Settings › PRs › Slack sign-in)"
                    )
                else:
                    self.flash_msg = "slack: " + error
                initial = text
        finally:
            self._editor_backdrop = None

    def _slack_thread_modal(self, pr, channel_id, ts, token):
        st = SimpleNamespace(
            pr=pr, channel_id=channel_id, ts=ts,
            channel=pr.get("slack_channel") or channel_id,
            messages=[], names={}, lines=[], wrapped_w=-1, scroll=0, follow_end=True,
        )
        self._slack_thread_load(st, token)
        self._disable_mouse()
        try:
            while True:
                h, w = self.scr.getmaxyx()
                if w != st.wrapped_w:
                    st.lines = slack_thread_lines(st.messages, st.names, w, time.time())
                    st.wrapped_w = w
                avail = self._slack_thread_avail(h)
                max_scroll = max(0, len(st.lines) - avail)
                if st.follow_end:
                    st.scroll = max_scroll
                st.scroll = min(max(0, st.scroll), max_scroll)
                self._draw_slack_thread(st, h, w)
                ch = self._getch()
                if ch in (-1, curses.KEY_MOUSE, curses.KEY_RESIZE):
                    continue
                if ch == 27:
                    ch = self._escape_key()
                    if ch == -1:
                        continue
                if ch in (curses.KEY_LEFT, ord("h"), ord("q"), 27):
                    return
                self.flash_msg = ""
                if ch in (curses.KEY_DOWN, ord("j")):
                    st.scroll += 1
                    st.follow_end = st.scroll >= max_scroll
                elif ch in (curses.KEY_UP, ord("k")):
                    st.scroll -= 1
                    st.follow_end = False
                elif ch == curses.KEY_SF:
                    st.scroll += JUMP_ROWS
                    st.follow_end = st.scroll >= max_scroll
                elif ch == curses.KEY_SR:
                    st.scroll -= JUMP_ROWS
                    st.follow_end = False
                elif ch == curses.KEY_NPAGE:
                    st.scroll += avail
                    st.follow_end = st.scroll >= max_scroll
                elif ch == curses.KEY_PPAGE:
                    st.scroll -= avail
                    st.follow_end = False
                elif ch in (curses.KEY_HOME, ord("g")):
                    st.scroll, st.follow_end = 0, False
                elif ch in (curses.KEY_END, ord("G")):
                    st.follow_end = True
                elif ch == ord("r"):
                    self._slack_thread_load(st, token)
                    st.wrapped_w = -1
                elif ch == ord("o"):
                    open_urls([pr["slack_permalink"]])
                elif ch == ord("y"):
                    ok = _copy_to_clipboard(pr["slack_permalink"])
                    self.flash_msg = "Copied Slack link" if ok else "Copy failed"
                elif ch in (10, 13, curses.KEY_ENTER, ord("a"), ord("i")):
                    self._slack_thread_reply(st, token)
        finally:
            self._enable_mouse()

    PR_DIFF_FOOTER = (
        " ←/q=back  ↑/↓=move  n/p=thread  ]/[=file  Enter/e=expand  E=all  "
        "a=reply  x=resolve  F=fix job  D=Devin  U=fix loop  r=refresh  o=browser  y=copy"
    )
    PR_DIFF_FOOTER_APPROVE = "  A=approve"
    PR_DIFF_NO_ISSUE_MSG = "Issues have no diff to review"
    PR_DIFF_NO_THREAD_MSG = "No review thread here — n / p jump to one"

    def _pr_url_at_cursor(self):
        row = self.rows[self.cursor] if self.rows and self.cursor < len(self.rows) else None
        if row is None:
            return None, ""
        kind = row["kind"]
        if kind == ROW_PR:
            if row.get("is_issue"):
                return None, self.PR_DIFF_NO_ISSUE_MSG
            return row["url"], ""
        if kind in (ROW_PR_JOB, ROW_JOBGROUP_HEADER):
            return row.get("pr_url"), ""
        if kind == ROW_JOB_PR:
            return row["url"], ""
        return None, ""

    def _pr_url_to_review(self):
        """URL for d / A: the row's PR, else the single selected PR; flashes when none."""
        url, msg = self._pr_url_at_cursor()
        if url is None and msg:
            self.flash_msg = msg
            return None
        if url is None:
            targets = [t for t in self._pr_targets() if not t.get("is_issue")]
            url = targets[0]["url"] if len(targets) == 1 else None
        if url is None:
            self.flash_msg = "Select a PR first"
        return url

    def _action_pr_diff(self):
        """d / click ± / v on a job's PR row: diff + review threads modal."""
        url = self._pr_url_to_review()
        if url is not None:
            self._pr_diff_modal(url)

    def _action_pr_approve(self):
        """A (PRs tab): approve the PR under the cursor with an optional comment."""
        url = self._pr_url_to_review()
        if url is None:
            return
        data, err = fetch_pr_review(url)
        if err:
            self.flash_msg = "gh: " + err
            return
        block = pr_approval_block(data)
        if block:
            self.flash_msg = block
            return
        if self._approve_pr_flow(url):
            m = PR_URL_RE.search(url)
            self._fetch_prs()
            self.flash_msg = f"Approved {m.group(2)}#{m.group(3)} ✓"

    @staticmethod
    def _pr_diff_avail(h):
        return max(1, h - 3)

    def _pr_diff_anchor(self, st):
        threads = st.data.threads if st.data else ()
        st.anchors, st.unplaced = anchor_review_threads(st.diff_lines, threads)
        st.wrapped_w = -1

    def _pr_diff_rebuild(self, st, w):
        rows = pr_review_rows(
            st.diff_lines, st.anchors, st.unplaced, st.expanded, w - 1, time.time()
        )
        if st.diff_failed and not st.diff_lines:
            rows.insert(0, ReviewRow((("(diff unavailable)", "muted"),), None, False, None))
        elif not rows:
            rows.append(ReviewRow((("(no changes)", "muted"),), None, False, None))
        st.rows = rows
        st.wrapped_w = w
        header = self._pr_diff_header_row(st, st.reseat) if st.reseat else None
        st.reseat = None
        st.cursor = header if header is not None else min(max(0, st.cursor), len(rows) - 1)

    @staticmethod
    def _pr_diff_thread_at_cursor(st):
        """Thread of the cursor row, or the thread anchored right below a diff line."""
        rows = st.rows
        if not 0 <= st.cursor < len(rows):
            return None
        tid = rows[st.cursor].thread_id
        if tid is None and st.cursor + 1 < len(rows) and rows[st.cursor + 1].is_header:
            tid = rows[st.cursor + 1].thread_id
        return tid

    @staticmethod
    def _pr_diff_header_row(st, thread_id):
        return next(
            (i for i, r in enumerate(st.rows) if r.is_header and r.thread_id == thread_id),
            None,
        )

    def _pr_diff_reveal(self, st, row_idx, avail):
        if row_idx is None:
            return
        if row_idx < st.scroll:
            st.scroll = row_idx
        elif row_idx >= st.scroll + avail:
            st.scroll = row_idx - avail + 1

    def _pr_diff_load(self, st):
        diff, diff_err = fetch_pr_diff(st.url)
        data, review_err = fetch_pr_review(st.url)
        if not diff_err:
            st.diff_lines = parse_unified_diff(diff)
            st.diff_failed = False
        elif not st.diff_lines:
            st.diff_failed = True
        if not review_err:
            st.data = data
        if diff_err or review_err:
            self.flash_msg = "gh: " + (diff_err or review_err)
        self._pr_diff_anchor(st)

    def _pr_diff_thread(self, st, thread_id):
        return next(
            (t for t in (st.data.threads if st.data else ()) if t.id == thread_id), None
        )

    def _pr_diff_move(self, st, target):
        st.cursor = min(max(0, target), max(0, len(st.rows) - 1))

    def _pr_diff_step_thread(self, st, step):
        headers = [i for i, r in enumerate(st.rows) if r.is_header]
        if not headers:
            self.flash_msg = "No review threads"
            return
        targets = (
            [i for i in headers if i > st.cursor] if step > 0
            else [i for i in headers if i < st.cursor][::-1]
        )
        if targets:
            st.cursor = targets[0]
        else:
            self.flash_msg = "No more threads"

    def _pr_diff_step_file(self, st, step):
        files = [i for i, r in enumerate(st.rows) if r.file_idx == i]
        targets = (
            [i for i in files if i > st.cursor] if step > 0
            else [i for i in files if i < st.cursor][::-1]
        )
        if targets:
            st.cursor = targets[0]

    def _pr_diff_toggle(self, st, thread_id, avail):
        st.expanded ^= {thread_id}
        st.reseat = thread_id
        self._pr_diff_rebuild(st, st.wrapped_w)
        header = st.cursor
        if thread_id in st.expanded:
            last = header
            while last + 1 < len(st.rows) and st.rows[last + 1].thread_id == thread_id:
                last += 1
            self._pr_diff_reveal(st, last, avail)
        self._pr_diff_reveal(st, header, avail)

    def _pr_diff_toggle_all(self, st):
        ids = {r.thread_id for r in st.rows if r.is_header}
        st.expanded = set(ids) if ids - st.expanded else set()
        st.reseat = st.rows[st.cursor].thread_id if st.rows else None
        self._pr_diff_rebuild(st, st.wrapped_w)

    def _draw_pr_diff(self, st, h, w, flush=True):
        self.scr.erase()
        if h < 8 or w < 40:
            self._safe_addstr(0, 0, fit_cells("Terminal too small", max(0, w - 1)))
            if flush:
                self.scr.refresh()
            return
        data = st.data
        title = f" {PR_DIFF_GLYPH} {st.repo}#{st.number}"
        if data:
            title += f" — {data.title}"
        title = fit_cells(title, w - 1)
        self._safe_addstr(0, 0, title, curses.A_BOLD)
        if data:
            used = display_width(title)
            open_threads = sum(1 for t in data.threads if not t.resolved)
            meta = (
                f"  {data.author} · {data.head_ref} → {data.base_ref} · "
                f"{'Draft' if data.is_draft else data.state.capitalize()} · "
                f"+{data.additions} −{data.deletions} · {data.changed_files} files · "
                f"{len(data.threads)} threads ({open_threads} open)"
            )
            if data.my_review == "APPROVED":
                meta += " · ✓ you approved"
            elif data.approvers:
                meta += f" · {len(data.approvers)} approval{'s' if len(data.approvers) != 1 else ''}"
            if data.review_decision == "CHANGES_REQUESTED":
                meta += " · changes requested"
            self._safe_addstr(0, used, fit_cells(meta, max(0, w - used - 1)), curses.A_DIM)
        if self.flash_msg:
            self._safe_addstr(
                1, 0, fit_cells(f" {self.flash_msg}", w - 1),
                curses.color_pair(C_YELLOW) | curses.A_BOLD,
            )
        else:
            self._safe_addstr(1, 0, "─" * (w - 1), curses.A_DIM)
        avail = self._pr_diff_avail(h)
        if st.loading:
            self._safe_addstr(2, 0, "Loading PR diff…", curses.A_DIM)
        styles = self._review_tone_styles()
        for i in range(avail):
            if st.scroll + i >= len(st.rows):
                break
            row = st.rows[st.scroll + i]
            is_current = st.scroll + i == st.cursor
            base = curses.A_REVERSE if is_current else 0
            if is_current:
                self._safe_addstr(2 + i, 0, " " * (w - 1), base)
            self._jira_draw_segments(2 + i, 0, row.segments, base, w - 1, styles)
            if row.is_header:
                button = "[-]" if row.thread_id in st.expanded else "[+]"
                self._safe_addstr(2 + i, w - 3, button, base | curses.color_pair(C_CYAN))
        footer = self.PR_DIFF_FOOTER
        if data and not pr_approval_block(data):
            footer += self.PR_DIFF_FOOTER_APPROVE
        self._safe_addstr(
            h - 1, 0, fit_cells(footer, w - 1),
            curses.color_pair(C_DIM) | curses.A_DIM,
        )
        if flush:
            self.scr.refresh()

    def _pr_diff_dispatch(self, st, backend="claude"):
        """F / D: launch a Claude job / Devin session that addresses the thread under the cursor."""
        tid = self._pr_diff_thread_at_cursor(st)
        thread = self._pr_diff_thread(st, tid) if tid else None
        if thread is None:
            self.flash_msg = self.PR_DIFF_NO_THREAD_MSG
            return
        if backend == "devin" and shutil.which(DEVIN_BIN) is None:
            self.flash_msg = "devin CLI not found"
            return
        cat = fix_job_category(_helper.load_categories())
        prompt = thread_job_prompt(st.url, st.data, thread)
        where = _review_location(thread)
        short = self._pr_flash_label(st.url)
        noun = "Devin session" if backend == "devin" else "job"
        self._editor_backdrop = lambda flush=False: self._draw_pr_diff(
            st, *self.scr.getmaxyx(), flush=flush
        )
        try:
            self._edit_and_launch(
                f"Address {short} {where} — {noun} prompt",
                initial=f"[{cat}] {prompt}" if cat else prompt,
                backend=backend, name=thread_job_name(st.repo, st.number, thread),
                link_pr_url=st.url,
            )
        finally:
            self._editor_backdrop = None
        if self.flash_msg.startswith("Launched"):
            self.flash_msg = f"Launched {noun} for {short} {where}" + (
                " — see Jobs tab (1)" if getattr(self, "tab", TAB_JOBS) == TAB_PRS else ""
            )

    def _pr_diff_fix_loop(self, st):
        """U: launch /fix-pr-loop for the whole PR (not the thread under the cursor)."""
        backend = loop_fix_backend(self._skills())
        if backend == "devin" and shutil.which(DEVIN_BIN) is None:
            self.flash_msg = "devin CLI not found — /fix-pr-loop runs as a Devin session"
            return
        cat = fix_job_category(_helper.load_categories())
        pr = {
            "repo_short": st.repo, "number": st.number,
            "title": getattr(st.data, "title", "") or "", "url": st.url,
        }
        prompt = loop_fix_job_prompt(pr)
        short = self._pr_flash_label(st.url)
        self._editor_backdrop = lambda flush=False: self._draw_pr_diff(
            st, *self.scr.getmaxyx(), flush=flush
        )
        try:
            self._edit_and_launch(
                f"Fix {short} until clean — prompt",
                initial=f"[{cat}] {prompt}" if cat else prompt,
                backend=backend, name=loop_fix_job_name(pr), link_pr_url=st.url,
            )
        finally:
            self._editor_backdrop = None
        if self.flash_msg.startswith("Launched"):
            self.flash_msg = f"Launched fix-loop job for {short}" + (
                " — see Jobs tab (1)" if getattr(self, "tab", TAB_JOBS) == TAB_PRS else ""
            )

    def _pr_diff_reply(self, st):
        tid = self._pr_diff_thread_at_cursor(st)
        thread = self._pr_diff_thread(st, tid) if tid else None
        if thread is None:
            self.flash_msg = self.PR_DIFF_NO_THREAD_MSG
            return
        if not thread.comments:
            self.flash_msg = "Thread has no comments to reply to"
            return
        first = thread.comments[0]
        initial = ""
        self._editor_backdrop = lambda flush=False: self._draw_pr_diff(
            st, *self.scr.getmaxyx(), flush=flush
        )
        try:
            while True:
                text = self._edit_text(
                    f"Reply to {first.author} on {_review_location(thread)}",
                    multiline=True, required=True, confirm_cancel=True,
                    allow_images=False, complete_slash=False,
                    hint="Enter=post · Shift-Enter=newline · Esc=discard",
                    cancel_title="Discard this reply?", initial=initial,
                )
                if text is None:
                    return
                comment, err = post_pr_review_reply(
                    st.owner, st.repo, st.number, first.id, text
                )
                if err:
                    self.flash_msg = "gh: " + err
                    initial = text
                    continue
                st.data = st.data._replace(threads=tuple(
                    t._replace(comments=t.comments + (comment,)) if t.id == tid else t
                    for t in st.data.threads
                ))
                st.expanded.add(tid)
                st.reseat = tid
                self._pr_diff_anchor(st)
                self.flash_msg = "Reply posted"
                return
        finally:
            self._editor_backdrop = None

    def _approve_pr_flow(self, url, backdrop=None):
        """Comment editor then `gh pr review --approve`; True once approved."""
        m = PR_URL_RE.search(url)
        label = f"Approve {m.group(2)}#{m.group(3)} — optional comment"
        initial = ""
        self._editor_backdrop = backdrop
        try:
            while True:
                text = self._edit_text(
                    label, multiline=True, allow_empty=True, confirm_cancel=False,
                    allow_images=False, complete_slash=False,
                    hint="Enter=approve · Shift-Enter=newline · Esc=cancel",
                    initial=initial,
                )
                if text is None:
                    return False
                err = approve_pr(url, text)
                if not err:
                    return True
                self.flash_msg = "gh: " + err
                initial = text
        finally:
            self._editor_backdrop = None

    def _pr_diff_approve(self, st):
        data = st.data
        if data is None:
            self.flash_msg = "PR details unavailable — r to retry"
            return
        block = pr_approval_block(data)
        if block:
            self.flash_msg = block
            return
        backdrop = lambda flush=False: self._draw_pr_diff(  # noqa: E731
            st, *self.scr.getmaxyx(), flush=flush
        )
        if not self._approve_pr_flow(st.url, backdrop):
            return
        approvers = data.approvers
        if data.viewer_login and data.viewer_login not in approvers:
            approvers = (*approvers, data.viewer_login)
        st.data = data._replace(
            my_review="APPROVED", approvers=approvers,
            review_decision=(
                "APPROVED" if data.review_decision in ("", "REVIEW_REQUIRED")
                else data.review_decision
            ),
        )
        self.flash_msg = "Approved ✓"

    def _pr_diff_resolve(self, st):
        tid = self._pr_diff_thread_at_cursor(st)
        thread = self._pr_diff_thread(st, tid) if tid else None
        if thread is None:
            self.flash_msg = self.PR_DIFF_NO_THREAD_MSG
            return
        err = resolve_pr_review_thread(tid, not thread.resolved)
        if err:
            self.flash_msg = "gh: " + err
            return
        st.data = st.data._replace(threads=tuple(
            t._replace(resolved=not t.resolved) if t.id == tid else t
            for t in st.data.threads
        ))
        self._pr_diff_anchor(st)
        self.flash_msg = "Thread reopened" if thread.resolved else "Thread resolved"

    def _pr_diff_mouse(self, st, avail):
        try:
            _, _, my, _, bstate = curses.getmouse()
        except curses.error:
            return
        wheel = -3 if bstate & curses.BUTTON4_PRESSED else 3 if self._is_wheel_down(bstate) else 0
        if wheel:
            max_scroll = max(0, len(st.rows) - avail)
            st.scroll = min(max(0, st.scroll + wheel), max_scroll)
            st.cursor = min(max(st.cursor, st.scroll), st.scroll + avail - 1)
            self._pr_diff_move(st, st.cursor)
        elif bstate & (
            curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED
            | curses.BUTTON1_DOUBLE_CLICKED
        ):
            ri = st.scroll + my - 2
            if my < 2 or my - 2 >= avail or ri >= len(st.rows):
                return
            st.cursor = ri
            if st.rows[ri].is_header:
                self._pr_diff_toggle(st, st.rows[ri].thread_id, avail)

    def _pr_diff_key(self, st, ch, avail):
        last = len(st.rows) - 1
        if ch in (curses.KEY_DOWN, ord("j")):
            self._pr_diff_move(st, st.cursor + 1)
        elif ch in (curses.KEY_UP, ord("k")):
            self._pr_diff_move(st, st.cursor - 1)
        elif ch in (curses.KEY_SF, 4):
            self._pr_diff_move(st, st.cursor + JUMP_ROWS)
        elif ch in (curses.KEY_SR, 21):
            self._pr_diff_move(st, st.cursor - JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._pr_diff_move(st, st.cursor + avail)
        elif ch == curses.KEY_PPAGE:
            self._pr_diff_move(st, st.cursor - avail)
        elif ch in (curses.KEY_HOME, ord("g")):
            self._pr_diff_move(st, 0)
        elif ch in (curses.KEY_END, ord("G")):
            self._pr_diff_move(st, last)
        elif ch == ord("n"):
            self._pr_diff_step_thread(st, 1)
        elif ch == ord("p"):
            self._pr_diff_step_thread(st, -1)
        elif ch == ord("]"):
            self._pr_diff_step_file(st, 1)
        elif ch == ord("["):
            self._pr_diff_step_file(st, -1)
        elif ch in (ord("e"), 10, 13, curses.KEY_ENTER, ord(" ")):
            tid = self._pr_diff_thread_at_cursor(st)
            if tid is None:
                self.flash_msg = self.PR_DIFF_NO_THREAD_MSG
            else:
                self._pr_diff_toggle(st, tid, avail)
        elif ch == ord("E"):
            self._pr_diff_toggle_all(st)
        elif ch in (ord("a"), ord("i")):
            self._pr_diff_reply(st)
        elif ch == ord("x"):
            self._pr_diff_resolve(st)
        elif ch == ord("F"):
            self._pr_diff_dispatch(st)
        elif ch == ord("D"):
            self._pr_diff_dispatch(st, backend="devin")
        elif ch == ord("U"):
            self._pr_diff_fix_loop(st)
        elif ch == ord("A"):
            self._pr_diff_approve(st)
        elif ch == ord("r"):
            st.reseat = st.rows[st.cursor].thread_id if st.rows else None
            self._pr_diff_load(st)
        elif ch == ord("o"):
            open_urls([st.url])
        elif ch == ord("y"):
            ok = _copy_to_clipboard(st.url)
            self.flash_msg = "Copied PR URL" if ok else "Copy failed"

    def _pr_diff_modal(self, url):
        m = PR_URL_RE.search(url)
        st = SimpleNamespace(
            url=url, owner=m.group(1), repo=m.group(2), number=int(m.group(3)),
            diff_lines=[], data=None, anchors={}, unplaced=[], expanded=set(),
            rows=[], wrapped_w=-1, scroll=0, cursor=0, reseat=None,
            loading=True, diff_failed=False,
        )
        self._draw_pr_diff(st, *self.scr.getmaxyx())
        st.loading = False
        self._pr_diff_load(st)
        while True:
            h, w = self.scr.getmaxyx()
            if w != st.wrapped_w:
                self._pr_diff_rebuild(st, w)
            avail = self._pr_diff_avail(h)
            self._pr_diff_reveal(st, st.cursor, avail)
            st.scroll = min(max(0, st.scroll), max(0, len(st.rows) - avail))
            self._draw_pr_diff(st, h, w)
            ch = self._getch()
            if ch in (-1, curses.KEY_RESIZE):
                continue
            if ch == curses.KEY_MOUSE:
                self._pr_diff_mouse(st, avail)
                continue
            if ch == 27:
                ch = self._escape_key()
                if ch == -1:
                    continue
            if ch in (curses.KEY_LEFT, ord("h"), ord("q"), 27):
                return
            self.flash_msg = ""
            self._pr_diff_key(st, ch, avail)

    def _action_pr_open_all_review(self):
        prs = self.prs["review"]
        if not prs:
            self.flash_msg = "No PRs awaiting your review"
            return
        if not self._confirm(
            f"Open {len(prs)} PR(s) awaiting review in the browser?",
            [self._pr_label(p) for p in prs],
        ):
            return
        n = open_urls([p["url"] for p in prs])
        self.flash_msg = f"Opened {n} PR(s) in browser"

    def _action_pr_review(self):
        targets = self._pr_targets()
        if not targets and getattr(self, "tab", TAB_JOBS) == TAB_JOBS:
            targets = self._job_tab_pr_targets("Review")
            if targets is None:
                return
            if not targets:
                self.flash_msg = "No PR here — expand a job's PRs (e) or link one (L)"
                return
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        targets = [r for r in targets if not r.get("is_issue")]
        if not targets:
            self.flash_msg = "Issues can't be AI-reviewed — select a PR"
            return
        skill = review_skill_name(self._skills())
        if not self._confirm(
            f"Dispatch AI review via /{skill} for {len(targets)} PR(s)?",
            [self._pr_label(p) for p in targets],
        ):
            return
        launched = 0
        for pr in targets:
            self._launch_job(
                "REVIEW", review_job_name(pr), review_job_prompt(skill, pr),
                open_after=False,
            )
            if self.flash_msg.startswith("Launch failed"):
                return
            launched += 1
        self.selected.clear()
        self.flash_msg = f"Dispatched {launched} review job(s) via /{skill}" + (
            " — see Jobs tab (1)" if self.tab == TAB_PRS else ""
        )

    def _pr_fix_targets(self, verb):
        """PR rows a fix action applies to, or None once it has flashed why not."""
        targets = self._pr_targets()
        job = self._pr_job_at_cursor()
        if not targets and job:
            targets = [
                r for r in self.rows
                if r["kind"] == ROW_PR and r["url"] == job["pr_url"]
            ]
        if not targets and getattr(self, "tab", TAB_JOBS) == TAB_JOBS:
            targets = self._job_tab_pr_targets(verb)
            if targets is None:
                return None
            if not targets:
                self.flash_msg = "No PR here — expand a job's PRs (e) or link one (L)"
                return None
        if not targets:
            self.flash_msg = "Select a PR first"
            return None
        targets = [r for r in targets if not r.get("is_issue")]
        if not targets:
            self.flash_msg = "Issues have no checks to fix — select a PR"
            return None
        return targets

    def _action_pr_fix(self):
        """
        n (PRs tab): launch a job that fixes the PR (failing checks,
        review comments) and link it to the PR. One PR opens the prompt
        editor pre-filled with the fix skill so it can be tweaked; a
        selection confirms and launches one job per PR. On an expanded
        PR's job row the parent PR is the target.
        """
        targets = self._pr_fix_targets("Fix")
        if targets is None:
            return
        skill = fix_skill_name(self._skills())
        cat = fix_job_category(_helper.load_categories())
        if len(targets) == 1:
            pr = targets[0]
            short = self._pr_flash_label(pr["url"])
            prompt = fix_job_prompt(skill, pr)
            self._edit_and_launch(
                f"Fix {short} — prompt",
                initial=f"[{cat}] {prompt}" if cat else prompt,
                name=fix_job_name(pr), link_pr_url=pr["url"],
            )
            if self.flash_msg.startswith("Launched"):
                self.flash_msg = f"Launched fix job for {short}"
            return
        if not self._confirm(
            f"Launch a fix job via /{skill} for {len(targets)} PR(s)?",
            [self._pr_label(p) for p in targets],
        ):
            return
        launched = 0
        for pr in targets:
            self._launch_job(
                cat, fix_job_name(pr), fix_job_prompt(skill, pr),
                link_pr_url=pr["url"], open_after=False,
            )
            if self.flash_msg.startswith("Launch failed"):
                return
            launched += 1
        self.selected.clear()
        self.flash_msg = f"Launched {launched} fix job(s) via /{skill}" + (
            " — see Jobs tab (1)" if self.tab == TAB_PRS else ""
        )

    def _fix_loop_launch_one(self, pr, backend, cat, link_jira_key=None):
        short = self._pr_flash_label(pr["url"])
        prompt = loop_fix_job_prompt(pr)
        self._edit_and_launch(
            f"Fix {short} until clean — prompt",
            initial=f"[{cat}] {prompt}" if cat else prompt,
            backend=backend, name=loop_fix_job_name(pr),
            link_pr_url=pr["url"], link_jira_key=link_jira_key,
        )
        if self.flash_msg.startswith("Launched"):
            self.flash_msg = f"Launched fix-loop job for {short}"

    def _action_pr_fix_loop(self, devin=False):
        """
        U (PRs tab / PR rows in Jobs tab): launch /fix-pr-loop, which fixes
        the PR until checks are green and threads resolved, linked to the
        PR. U = Claude job when /fix-pr-loop is on Claude's skill path (the
        .claude/skills symlink), else Devin; the menu's "as Devin" entry
        forces a Devin session. One PR opens the prompt editor pre-filled; a selection confirms and
        launches one job per PR.
        """
        targets = self._pr_fix_targets("Fix-loop")
        if targets is None:
            return
        backend = "devin" if devin else loop_fix_backend(self._skills())
        if backend == "devin" and shutil.which(DEVIN_BIN) is None:
            self.flash_msg = "devin CLI not found — /fix-pr-loop runs as a Devin session"
            return
        cat = fix_job_category(_helper.load_categories())
        if len(targets) == 1:
            self._fix_loop_launch_one(targets[0], backend, cat)
            return
        if not self._confirm(
            f"Launch a fix-until-clean job via /{LOOP_FIX_SKILL} ({backend}) "
            f"for {len(targets)} PR(s)?",
            [self._pr_label(p) for p in targets],
        ):
            return
        launched = 0
        for pr in targets:
            prompt = loop_fix_job_prompt(pr)
            if backend == "devin":
                self._launch_devin(cat, prompt)
            else:
                self._launch_job(
                    cat, loop_fix_job_name(pr), prompt,
                    link_pr_url=pr["url"], open_after=False,
                )
            if self.flash_msg.startswith(("Launch failed", "Devin launch failed")):
                return
            launched += 1
        self.selected.clear()
        self.flash_msg = f"Launched {launched} fix-loop job(s) via /{LOOP_FIX_SKILL}" + (
            " — see Jobs tab (1)" if self.tab == TAB_PRS else ""
        )

    def _action_pr_copy(self):
        targets = self._pr_targets()
        if not targets:
            self.flash_msg = "Select a PR first"
            return
        if _copy_to_clipboard("\n".join(r["url"] for r in targets)):
            self.flash_msg = f"Copied {len(targets)} URL(s)"
        else:
            self.flash_msg = "Copy failed (pbcopy unavailable)"

    def _action_zombie(self):
        """
        z: enter the zombie sub-view - every idle/blocked/stale job (oldest
        output first) in the same table layout, with age and worker memory. It is
        fully navigable: up/down and Space select, K stops and x deletes the
        selected jobs, Enter/v open or peek. Esc, z or q return to the
        main list.
        """
        if not any(
            _helper.is_zombie(j, self.activity_map.get(j["_id"]))
            for j in self.jobs
        ):
            self.flash_msg = "No zombie jobs (idle / blocked / stale)"
            return

        saved_cursor, saved_scroll = self.cursor, self.scroll
        self.zombie_mode = True
        self._tab_focus = None
        self.selected.clear()
        self.cursor, self.scroll = 0, 0
        self._rebuild_rows()
        try:
            while True:
                if not self.rows:
                    self.flash_msg = "No zombie jobs left"
                    return
                self.draw()
                ch = self._getch()
                if ch == -1:
                    self._maybe_auto_refresh()
                    continue
                if self.flash_msg:
                    self.flash_msg = ""
                if not self._handle_zombie_key(ch):
                    return
                if self.handoff_exit:
                    return
        finally:
            self.zombie_mode = False
            self.selected.clear()
            self.cursor, self.scroll = saved_cursor, saved_scroll
            self._rebuild_rows()

    def _handle_zombie_key(self, ch):
        """Key handling for the zombie sub-view. False = leave the view."""
        nrows = len(self.rows)
        if ch == 27:
            ch = self._escape_key()
            if ch == -1:
                return True
        if ch in (ord("z"), ord("q"), 27):
            return False
        elif ch == curses.KEY_DOWN:
            self._move_cursor(1)
        elif ch == curses.KEY_UP:
            self._move_cursor(-1)
        elif ch in (4, curses.KEY_SF):  # Ctrl-D / Shift+↓
            self._jump_cursor(JUMP_ROWS)
        elif ch in (21, curses.KEY_SR):  # Ctrl-U / Shift+↑
            self._jump_cursor(-JUMP_ROWS)
        elif ch == curses.KEY_NPAGE:
            self._move_cursor(self._page_step())
        elif ch == curses.KEY_PPAGE:
            self._move_cursor(-self._page_step())
        elif ch == curses.KEY_HOME:
            self.cursor = 0
            self._clamp_scroll()
        elif ch == curses.KEY_END:
            self.cursor = max(0, nrows - 1)
            self._clamp_scroll()
        elif ch == ord(" "):
            self._toggle_select()
        elif ch in (10, curses.KEY_ENTER, curses.KEY_RIGHT, ord("l")):
            self._enter_job()
        elif ch == ord("v"):
            self._peek_job()
        elif ch == ord("w"):
            self._action_toggle_full_name()
        elif ch == ord("K"):
            self._action_stop()
        elif ch == ord("Z"):
            self._action_pause()
        elif ch == ord("x"):
            self._action_kill()
        elif ch == ord("r"):
            self._action_refresh()
        elif ch == curses.KEY_MOUSE:
            self._handle_mouse()
        elif ch == curses.KEY_RESIZE:
            self._clamp_scroll()
        return True


# ── CLI ────────────────────────────────────────────────────────────────────

def _build_args():
    p = argparse.ArgumentParser(prog="sb-agents-dash")
    p.add_argument("--render", action="store_true")
    p.add_argument("--render-json", action="store_true")
    p.add_argument("--render-transcript", default="",
                   metavar="SESSION_ID_OR_PATH")
    p.add_argument("--sort", default="date",
                   choices=SORT_MODES)
    p.add_argument("--group", default="none",
                   choices=GROUP_MODES)
    p.add_argument("--filter", default="")
    p.add_argument("--tab", default=TAB_JOBS, choices=TABS,
                   help="Tab to start on (default: jobs)")
    p.add_argument("--expand-chains", action="store_true")
    p.add_argument("--expand-groups", action="store_true")
    p.add_argument("--expand-prs", action="store_true",
                   help="With --tab prs: expand every PR that has linked jobs")
    p.add_argument("--expand-job-prs", action="store_true",
                   help="Expand linked PRs under every job")
    p.add_argument("--prs-from-cache", action="store_true",
                   help="With --tab prs: read the on-disk PR cache, not gh")
    p.add_argument("--jira-from-cache", action="store_true",
                   help="With --tab jira: read the on-disk Jira cache, no HTTP")
    p.add_argument("--hyperlinks", default="auto",
                   choices=["auto", "always", "never"],
                   help="With --tab jira: OSC 8 links on ticket keys")
    p.add_argument("--color", default="auto",
                   choices=["auto", "always", "never"],
                   help="With --tab jira: ANSI colours")
    p.add_argument("--width", type=int, default=None,
                   help="With --tab jira: render rows for N columns (default: the terminal "
                        "width on a tty, else unlimited)")
    p.add_argument("--jobs-dir", default="")
    p.add_argument("--sidecar", default="")
    p.add_argument("--archive-dir", default="")
    p.add_argument("--archive-log", default="")
    p.add_argument("--resume-file", default="",
                   help="Temp file for bash-wrapper hand-off commands")
    p.add_argument("--select", default="",
                   help="Job ID to pre-select on launch (cursor lands here)")
    p.add_argument("--open", default="",
                   help="Job ID to attach to straight away (as if opened "
                        "from the table); ← then returns to the dashboard")
    return p


def _resolve_dash_paths(args):
    jobs_dir = Path(
        os.environ.get("SB_AGENTS_JOBS_DIR", "")
        or args.jobs_dir
        or str(_helper.DEFAULT_JOBS_DIR)
    )
    sidecar = Path(
        os.environ.get("SB_AGENTS_SIDECAR", "")
        or args.sidecar
        or str(_helper.DEFAULT_SIDECAR)
    )
    archive_dir = Path(
        os.environ.get("SB_AGENTS_ARCHIVE_DIR", "")
        or args.archive_dir
        or str(_helper.DEFAULT_ARCHIVE_DIR)
    )
    archive_log = Path(
        os.environ.get("SB_AGENTS_ARCHIVE_LOG", "")
        or args.archive_log
        or str(_helper.DEFAULT_ARCHIVE_LOG)
    )
    return jobs_dir, sidecar, archive_dir, archive_log


def main():
    parser = _build_args()
    args = parser.parse_args()

    if args.render_transcript:
        target = args.render_transcript
        path = target if os.path.isfile(target) else find_transcript(target)
        if not path:
            print(f"No transcript found for {target}", file=sys.stderr)
            sys.exit(1)
        for text, style in wrap_transcript(parse_transcript(path), 100):
            print(f"{style:9s}|{text}" if style != "body" else f"         |{text}")
        return

    paths = _resolve_dash_paths(args)
    jobs_dir, sidecar_path = paths[0], paths[1]

    if (args.render or args.render_json) and args.tab == TAB_JIRA:
        cache = _jira.load_jira_cache()
        config = _jira.load_columns_config()
        if args.jira_from_cache:
            if not cache.get("synced_at"):
                print("No Jira cache yet - open ./sb agents and press 3",
                      file=sys.stderr)
        else:
            email, token = _jira.jira_credentials(_helper.env_value)
            if not (email and token):
                print("jira: set JIRA_EMAIL / JIRA_API_TOKEN in .env",
                      file=sys.stderr)
                sys.exit(1)
            client = _jira.JiraClient(_jira.jira_base_url(_env_value), email, token)
            result = _jira.perform_sync(client, cache, "full", config)
            cache, _, summary = _jira.apply_sync_result(
                cache, result, time.time()
            )
            if not result["ok"]:
                print(summary, file=sys.stderr)
        prefs = _load_dash_prefs()
        jobs = _helper.read_jobs(jobs_dir)
        sidecar = _helper.load_sidecar(sidecar_path)
        cached_prs = load_prs_cache()
        prs = cached_prs[0] if cached_prs else {k: [] for k in PR_KINDS}
        _by_job, _by_pr, abbrevs, _sources = pr_links_and_abbrevs(
            jobs, sidecar, load_pr_links_cache(), prs, load_repo_abbrev_overrides()
        )
        jira_links = _jira.jira_links_map(
            jobs, sidecar, cache["issues"].values(), prs,
            name_of=_helper.display_name, branch_of=branch_of_cwd,
        )
        links = jira_card_links_from(
            jira_links, jobs, pr_lookup_by_url(prs), abbrevs,
            _helper.build_activity_map(jobs)[0],
        )
        board = _jira.build_board(
            cache["issues"].values(), config, links=links,
            hidden=prefs.get("jira_hidden_columns", []),
            filter_query=args.filter, ghosts=cache.get("ghosts"),
            hidden_keys=cache.get("hidden"), ghost_session=(),
            ghost_ttl_mins=_jira.jira_ghost_ttl_mins(prefs),
            sort_mode=_jira.jira_sort_mode(prefs),
            hide_empty=_jira.jira_hide_empty(prefs),
            pins=_jira.load_jira_pins(jobs_dir), collapsed=(),
            groups=_jira.load_jira_groups(jobs_dir),
            identity=cache.get("identity"),
        )
        if args.render_json:
            print(json.dumps(
                {c["id"]: c["cards"] for c in board["columns"]}, indent=2
            ))
        else:
            hyper = args.hyperlinks == "always" or (
                args.hyperlinks == "auto" and sys.stdout.isatty()
            )
            use_ansi = args.color == "always" or (
                args.color == "auto" and sys.stdout.isatty()
                and not os.environ.get("NO_COLOR")
            )
            stale_days = _jira.jira_stale_days(prefs)
            groups = [
                g._replace(folded=False)
                for g in _jira.build_groups(board, time.time(), stale_days)
            ]
            longest = max(
                (len(c["key"]) for g in groups for c in g.cards), default=0
            )
            width = args.width or (
                shutil.get_terminal_size().columns if sys.stdout.isatty() else None
            )
            text = _jira.format_list_plain(
                groups, max(8, min(14, longest)), width=width,
                hyperlinks=hyper, ansi=use_ansi, stale_days=stale_days,
            )
            if text:
                print(text)
        return

    if (args.render or args.render_json) and args.tab == TAB_DOCKER:
        snapshot = _docker.fetch_snapshot({}, {}, True)
        if snapshot.error:
            print(snapshot.error, file=sys.stderr)
            sys.exit(1)
        pins = set(_docker.load_docker_pins())
        shown = _docker.sort_containers(
            _docker.filter_containers(snapshot.containers, args.filter),
            "name", False, pins,
        )
        if args.render_json:
            print(json.dumps([c._asdict() for c in shown], indent=2))
        else:
            running = sum(_docker.is_running(c) for c in snapshot.containers)
            total = len(snapshot.containers)
            print(
                f"Docker — {total} containers ({running} running, "
                f"{total - running} stopped)\n"
            )
            print(_docker.format_plain_header())
            print("─" * 98)
            for c in shown:
                print(_docker.format_container_plain(c, c.name in pins))
            if shown:
                print(_docker.format_totals(shown))
        return

    if (args.render or args.render_json) and args.tab == TAB_PRS:
        if args.prs_from_cache:
            cached = load_prs_cache()
            if not cached:
                print("No PR cache yet - open ./sb agents and press 2 (or r) to fetch.",
                      file=sys.stderr)
            prs = cached[0] if cached else {k: [] for k in PR_KINDS}
        else:
            prs, err, slack_err = fetch_all_prs()
            if slack_err:
                print(f"slack: {slack_err}", file=sys.stderr)
            if err:
                print(f"gh error: {err}", file=sys.stderr)
            else:
                save_prs_cache(prs)
        pr_pinned, pr_current, pr_active = read_pr_pins(jobs_dir)
        jobs = _helper.read_jobs(jobs_dir)
        sidecar = _helper.load_sidecar(sidecar_path)
        by_job, by_pr, abbrevs, sources = render_pr_links(jobs, sidecar, prs)
        enriched = [
            enrich_job(j, sidecar, set(), None, None, None, by_job, abbrevs,
                       sources, pr_by_url=pr_lookup_by_url(prs))
            for j in jobs
        ]
        rows = build_pr_rows(
            prs, args.filter, pinned=pr_pinned, current=pr_current,
            active=pr_active,
            job_links=by_pr, jobs_by_id={e["id"]: e for e in enriched},
            expanded_prs=set(by_pr) if args.expand_prs else (),
            job_sources=sources,
        )
        if args.render_json:
            print(json.dumps(rows, indent=2))
        else:
            for r in rows:
                print(format_pr_row_plain(r))
        return

    jobs = _helper.read_jobs(jobs_dir)
    sidecar = _helper.load_sidecar(sidecar_path)
    pins = _helper.read_pins(jobs_dir)
    pin_set = set(pins)
    groups = _helper.read_groups(jobs_dir)
    expanded_groups = (
        {g["id"] for g in groups} if args.expand_groups else set()
    )

    expanded = set()
    if args.expand_chains:
        for j in jobs:
            m = _helper.match_chain(j.get("name", ""))
            if m:
                expanded.add(m.group(1).strip())

    if args.render or args.render_json:
        cached_prs = load_prs_cache()
        by_job, _by_pr, abbrevs, sources = render_pr_links(
            jobs, sidecar, cached_prs[0] if cached_prs else {}
        )
        min_conf = _load_dash_prefs().get("pr_link_min_confidence")
        cluster_groups = _load_group_clustering()
        rows = prepare_rows(
            jobs, sidecar, pin_set,
            current_set=set(read_current(jobs_dir)),
            active_set=set(read_active(jobs_dir)),
            sort_key=args.sort,
            group_mode=args.group,
            filter_query=args.filter,
            manual_order=read_order(jobs_dir),
            expanded_chains=expanded,
            mem_map=build_mem_map(jobs),
            groups=groups,
            expanded_groups=expanded_groups,
            pr_links=by_job,
            pr_abbrevs=abbrevs,
            pr_sources=sources,
            pr_min=min_conf if min_conf in PR_LINK_MIN_CHOICES else "any",
            expanded_job_prs=(
                {j["_id"] for j in jobs} if args.expand_job_prs else set()
            ),
            pr_titles=pr_titles_from_prs(cached_prs[0] if cached_prs else {}),
            collapsed_pr_groups=_load_collapsed_pr_groups(),
            collapsed_sections=_load_collapsed_sections(),
            pr_by_url=pr_lookup_by_url(cached_prs[0] if cached_prs else {}),
            cluster_groups=cluster_groups,
            name_display=_load_name_display(),
            queue=_helper.read_queue(jobs_dir),
        )
        if args.render_json:
            safe_rows = []
            for r in rows:
                if r["kind"] == ROW_SEPARATOR:
                    continue
                sr = {k: v for k, v in r.items()}
                if "tags" not in sr:
                    sr["tags"] = []
                safe_rows.append(sr)
            print(json.dumps(safe_rows, indent=2))
        else:
            hidden = set(_load_dash_prefs().get("hidden_columns", []))
            for r in rows:
                print(format_row_plain(
                    r, hidden=hidden,
                    show_group=group_column_shown(args.group, cluster_groups),
                ))
        return

    open_id = args.open or ""
    if open_id and args.resume_file and (jobs_dir / open_id).is_dir():
        # `sb agents --open <id>` (notification clicks): hand off to the
        # supervised `claude attach` before drawing anything, exactly as
        # if the job had been opened from the table. The wrapper loop
        # relaunches the dashboard with the job selected on the way back.
        write_handoff(args.resume_file, open_id, job_cwd(jobs_dir, open_id))
        sys.exit(Dashboard.EXIT_HANDOFF)

    if not sys.stdin.isatty():
        print("Not a terminal — use --render or --render-json",
              file=sys.stderr)
        sys.exit(1)

    # ncurses waits ESCDELAY ms after a bare ESC for a sequence
    # continuation; the 1000ms default makes Esc feel dead and swallows
    # Esc-then-key presses. 25ms still catches terminal-emitted bursts
    # (alt-arrows etc.), which arrive within a millisecond.
    os.environ.setdefault("ESCDELAY", "25")

    resume_file = args.resume_file or ""
    select_id = args.select or open_id
    handoff = [False]

    def curses_main(stdscr):
        dash = Dashboard(
            stdscr, paths,
            resume_file=resume_file or None,
            select_id=select_id,
            tab=args.tab,
        )
        dash.run()
        handoff[0] = dash.handoff_exit

    # Make sure Ctrl-C reaches us even if the parent started us with SIGINT
    # ignored (Python then leaves the handler as SIG_IGN and Ctrl-C would be
    # silently dropped).
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        curses.wrapper(curses_main)
    except KeyboardInterrupt:
        # Ctrl-C: curses.wrapper has already restored the terminal. Exit
        # with the conventional SIGINT status so the bash wrapper stops.
        sys.exit(130)
    if handoff[0]:
        sys.exit(Dashboard.EXIT_HANDOFF)


if __name__ == "__main__":
    main()
