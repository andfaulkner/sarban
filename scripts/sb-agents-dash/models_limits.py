# Part of scripts/sb-agents-dash.py: RAM, rate limits, effort, model resolution, processes, clipboard, hand-off.
# Not a module. sb-agents-dash.py runs this file in its own namespace (see
# PARTS there), so imports and names from earlier parts are in scope.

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

# Same colours as the effort badge in .claude/statusline.sh, also used for
# the Effort column of job rows. Plain text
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
    # ── Sonnet ──
    ("sonnet", "Sonnet"),
    ("claude-sonnet-5-5", "Sonnet 5.5"),
    # ── Opus ──
    ("opus", "Opus"),
    ("claude-opus-5-5", "Opus 5.5"),
    ("claude-opus-4-6", "Opus 4.6"),
    ("claude-opus-4-6[1m]", "Opus 4.6 [1m]"),
    # ── Fable ──
    ("fable", "Fable"),
    ("claude-fable-5-2", "Fable 5.2"),
    # ── Haiku ──
    ("claude-haiku-5-5", "Haiku 5.5"),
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
    name = model_display_name(model_id).lower()
    for family, cp in MODEL_COLORS.items():
        if name.startswith(family):
            return cp
    return C_DIM


def _short_model_color_pair(short_name):
    """Color pair for a model from its short display name (e.g. 'sonnet 5.5')."""
    if not short_name:
        return C_DEFAULT
    family = short_name.split()[0].lower()
    return MODEL_COLORS.get(family, C_DIM)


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


# ── Mode for new jobs (M on the Jobs tab) ───────────────────────────────────
# The mode a Claude job launched from the dashboard starts in: one of the
# choices of `claude --permission-mode` (_helper.PERMISSION_MODES), or "" for
# no flag, which leaves it to Claude Code's own setting. Kept in the dash
# pref `job_mode`; _launch_job passes it on, and a job queued with A keeps
# it on its queue entry (`mode`). Devin sessions have no such mode.
# Each row: (mode, what it means). A row's text has to fit the picker box
# beside an 18-cell name.
JOB_MODE_DEFAULT = ""
JOB_MODES = (
    (JOB_MODE_DEFAULT, "Claude Code's own setting"),
    ("plan", "Plans first; changes nothing until you approve"),
    ("acceptEdits", "Edits files without asking; asks before commands"),
    ("auto", "Never asks; a classifier blocks risky actions"),
    ("manual", "Asks before each edit and command"),
    ("dontAsk", "Never asks; refuses what is not already allowed"),
    ("bypassPermissions", "Skips every permission check"),
)
JOB_MODE_COLORS = {
    "plan": C_CYAN,
    "acceptEdits": C_MAGENTA,
    "auto": C_YELLOW,
    "manual": C_GREEN,
    "dontAsk": C_BLUE,
    "bypassPermissions": C_RED,
}
# The one mode that is asked about before it is set.
JOB_MODE_UNCHECKED = "bypassPermissions"


def job_mode_label(mode):
    """Short name of a mode, for the Models row chip and messages."""
    if mode == JOB_MODE_UNCHECKED:
        return "bypass"
    return mode or "default"


def job_mode_chip(mode):
    """Text of the Models row chip, written like the effort chip beside it."""
    return f"mode: {job_mode_label(mode)}"


def job_mode_message(mode):
    """What picking `mode` did, in words."""
    if not mode:
        return "New Claude jobs start in Claude Code's own mode"
    return f"New Claude jobs start in {job_mode_label(mode)} mode"


def _job_mode_attr(mode):
    cp = JOB_MODE_COLORS.get(mode, C_DIM)
    attr = curses.color_pair(cp)
    return attr | (curses.A_DIM if cp == C_DIM else curses.A_BOLD)


def _load_job_mode(prefs=None):
    if prefs is None:
        prefs = _load_dash_prefs()
    stored = prefs.get("job_mode", JOB_MODE_DEFAULT)
    return stored if stored in _helper.PERMISSION_MODES else JOB_MODE_DEFAULT


def _save_job_mode(mode):
    prefs = _load_dash_prefs()
    if mode:
        prefs["job_mode"] = mode
    else:
        prefs.pop("job_mode", None)
    _save_dash_prefs(prefs)


def resolve_default_mode(settings_list):
    """`permissions.defaultMode` from a list of parsed settings dicts
    (highest precedence first); '' when nothing sets it."""
    for d in settings_list:
        perms = d.get("permissions") if isinstance(d, dict) else None
        mode = perms.get("defaultMode") if isinstance(perms, dict) else None
        if isinstance(mode, str) and mode.strip():
            return mode.strip()
    return ""


def _get_default_mode() -> str:
    """The mode Claude Code's settings files ask for, '' when none does:
    what a job launched with no mode flag starts in."""
    parsed = []
    for f in effort_settings_files():
        try:
            with open(f) as fh:
                parsed.append(json.load(fh))
        except Exception:
            continue
    return resolve_default_mode(parsed)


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


def _read_mem_processes() -> list:
    """Every process ps lists: {rss, pid, ppid, name, path, etime, pcpu}.

    `path` is ps's comm, the executable's full path on macOS; `name` is
    its last part.
    """
    out = subprocess.check_output(
        ["/bin/ps", "-eo", "rss=,pid=,ppid=,etime=,pcpu=,comm="],
        stderr=subprocess.DEVNULL,
    ).decode("utf-8", "replace")
    procs = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 5)
        if len(parts) < 6:
            continue
        try:
            rss = int(parts[0]) * 1024
            pid = int(parts[1])
            ppid = int(parts[2])
        except ValueError:
            continue
        procs.append({
            "rss": rss, "pid": pid, "ppid": ppid,
            "name": os.path.basename(parts[5]), "path": parts[5],
            "etime": parts[3], "pcpu": parts[4],
        })
    return procs


def _group_mem_processes(procs, n: int = 20) -> list:
    """Top-n process groups by summed resident memory.

    Processes with the same executable name (or the same alias in
    _MEM_GROUP_ALIASES) are collapsed into one group dict:
    {name, total_rss, count, children: [process dicts]}, largest first.
    """
    groups: dict = {}
    for proc in procs:
        display = _MEM_GROUP_ALIASES.get(proc["name"], proc["name"])
        if display not in groups:
            groups[display] = {
                "name": display, "total_rss": 0, "count": 0, "children": [],
            }
        groups[display]["total_rss"] += proc["rss"]
        groups[display]["count"] += 1
        groups[display]["children"].append(proc)
    result = sorted(groups.values(), key=lambda g: g["total_rss"], reverse=True)
    for g in result:
        g["children"].sort(key=lambda c: c["rss"], reverse=True)
    return result[:n]


def _top_mem_processes(n: int = 20) -> list:
    """Top-n process groups of the processes running now."""
    return _group_mem_processes(_read_mem_processes(), n)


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
