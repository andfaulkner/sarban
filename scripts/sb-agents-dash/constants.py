# Part of scripts/sb-agents-dash.py: constants, state ranks, refresh intervals, icons and palette, pins readers.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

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

_devin_available_cache = None
# Devin shut off by the user (dash pref `devin_off`, Settings › Model). The
# dashboard reads the pref once at start (Dashboard.__init__); nothing reads
# it lazily, so a Dashboard built by hand in a test is never off by accident.
_devin_off = False
DEVIN_OFF_MSG = "Devin is off (turn it on in Settings › Model)"
DEVIN_MISSING_MSG = "devin CLI not found"


def devin_off():
    """True when Devin is shut off in Settings. Off wins over SB_DEVIN=1."""
    return _devin_off


def set_devin_off(off):
    global _devin_off
    _devin_off = bool(off)


def devin_refusal(missing=DEVIN_MISSING_MSG):
    """Why a Devin session cannot be started now, '' when it can: Devin is
    off, or the CLI is not installed (`missing` is the text for that)."""
    if devin_off():
        return DEVIN_OFF_MSG
    if shutil.which(DEVIN_BIN) is None:
        return missing
    return ""


def devin_available():
    """True when Devin is not shut off (devin_off) and the devin CLI is on
    PATH (or forced via SB_DEVIN=1). Everything that offers Devin asks this:
    the Models row, the keys, the menus, the help. The CLI check is cached
    for the session. Set _devin_available_cache directly in tests."""
    global _devin_available_cache
    if _devin_off:
        return False
    if _devin_available_cache is None:
        force = os.environ.get("SB_DEVIN")
        if force is not None:
            _devin_available_cache = force != "0"
        else:
            _devin_available_cache = shutil.which(DEVIN_BIN) is not None
    return _devin_available_cache

SORT_MODES = ["date", "name", "category", "state", "age", "run", "mem", "prs", "opened", "group", "manual"]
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


def effective_group_mode(group_mode, flat):
    """The grouping the Jobs tab builds its rows with. Flat view drops the
    groupings that nest jobs under a header (chain, pr). A section grouping
    only puts a foldable title above each run of jobs, so it stays."""
    if flat and group_mode not in SECTION_GROUP_MODES:
        return "none"
    return group_mode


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
ROW_QUEUE_HEADER = "queue_header"
# The dashed line that closes an unfolded queue or chain (see layout_blocks).
ROW_BLOCK_END = "block_end"
QUEUED_GLYPH = "↳"
JOB_ROW_KINDS = (ROW_JOB, ROW_CHAIN_STEP, ROW_JOBGROUP_MEMBER)
KEY_MOVE_UP = curses.KEY_MAX + 1
KEY_MOVE_DOWN = curses.KEY_MAX + 2
KEY_NEW_DEVIN = curses.KEY_MAX + 3
KEY_QUEUE_DEVIN = curses.KEY_MAX + 4
KEY_TOOLTIP = curses.KEY_MAX + 5
KEY_PANEL_SWITCH = curses.KEY_MAX + 6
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
STATE_ORDER = ["starting", "blocked", "stuck", "working", "idle", "open",
               "running", "paused", "stale", "done", "failed", "stopped"]
# Live states that need the user, most urgent first. Jobs in these states
# float to the top of their pin tier; anything else keeps the column order.
ATTENTION_ORDER = ["starting", "blocked", "stuck", "working", "idle", "open"]
# `stuck`: the turn is over and the job waits on a background command in
# which nothing has run for a while (the helper's BG_QUIET_SECS).
STOP_BG_ROW_MSG = "Move to a running Claude job first"
STOP_BG_NONE_MSG = "No background command is running under this job"
PENDING_PREFIX = "pending:"
PENDING_ROW_MSG = "Still starting — try again in a moment (x removes it)"
TAB_NO_PANEL_MSG = "Tab moves to the side panel, and none is open (s cycles the sort)"
# A held row: a job parked as a queue step (queue.json entry with job_id),
# shown with state `parked`. The code keeps the name "held".
HELD_ROW_MSG = "Parked in a queue — Ctrl-P resumes it now, X takes it out"
HELD_EDIT_MSG = (
    "A parked job can't be edited (Ctrl-O changes its model) — "
    "take it out of the queue first"
)
PARKED_DEVIN_MODEL_MSG = "A parked Devin session keeps its model"
PARKED_MODEL_TITLE = " Parked job: model & effort from its turn on"
PARKED_KEEP_OWN = "keep its own"
HELD_STOP_MSG = "Parked job — X takes it out of the queue first (x deletes it)"
# X: take a queued or parked row out of its queue as a paused job.
UNQUEUE_ROW_MSG = "Move to a queued or parked row first"
UNQUEUE_CHAIN_MSG = "A queued chain can't be taken out paused — x removes it"
MOVE_NOT_LIVE_MSG = "Only an unfinished job can be moved to a queue"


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
BUTTON_JUMP = 5  # Shift-←/→ in a button row moves focus this many buttons
# Pointers left and right of a focused chip on the tabs row (1-cell, text
# presentation, drawn outside the chip), so focus shows without colour too.
BUTTON_FOCUS_MARKS = ("▸", "◂")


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
AUTO_REFRESH_SECS = 15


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
    """Far-left done column: ✅ or blank cells, plus the column gap; "" when hidden."""
    if hidden and "done" in hidden:
        return ""
    return _col_cell(_COLS["done"], DONE_CELL if row.get("done") else "")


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


# The I column of a queue header: work waiting its turn. A fixed mark, not
# a tag icon, so no tag's icon setting changes it.
QUEUE_HEADER_ICON = icon_cell("⏳")


def _row_icon(row):
    if row.get("kind") == ROW_QUEUE_HEADER:
        return QUEUE_HEADER_ICON
    if row.get("kind") == ROW_QUEUED and not row.get("held"):
        return ICON_CELL_BLANK         # nothing left of a queued row's ↳
    return icon_cell(icon_for_tag(row.get("category")))


def icon_cell_for_row(row):
    """A row's tag icon (2 cells, blank when it has none) plus the column gap."""
    return _col_cell(_COLS["icon"], _row_icon(row))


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
