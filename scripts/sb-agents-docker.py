#!/usr/bin/env python3
"""
sb-agents-docker — curses-free Docker data layer for the sb agents dashboard.

Container snapshots via the docker CLI (subprocess only), lifecycle-phase
detection for dev-server containers whose names start with a prefix in
SB_DOCKER_DEV_PREFIXES (a port of scripts/docker-monitor's
status.js), parsing, sorting, filtering, fixed-column row formatting and the
shared pin file. The dashboard (scripts/sb-agents-dash.py) imports this file
via importlib, the same way it imports sb-agents-helper.py and
sb-agents-jira.py; nothing here touches curses.
"""

import datetime
import json
import os
import re
import subprocess
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple, Optional

# ── Constants ───────────────────────────────────────────────────────────────

DOCKER_BIN = os.environ.get("SB_AGENTS_DOCKER_BIN", "docker")
DOCKER_REFRESH_SECS = 3
DOCKER_SERVING_SECS = 10
DOCKER_LOG_TAIL = 150
DOCKER_LOG_LINES = 5000
DOCKER_TIMEOUT = 8
DOCKER_PROBE_TIMEOUT = 4
DOCKER_WORKERS = 8
DOCKER_STOP_TIMEOUT = 10
DOCKER_PINS_FILE = Path.home() / ".config" / "sb-docker-monitor" / "pins.json"
DOCKER_SORT_KEYS = ("name", "state", "phase", "uptime", "cpu", "mem", "net")
DOCKER_PHASES = (
    "stopped", "running", "starting", "installing", "compiling", "ready", "error",
)
DOCKER_PENDING_LABELS = {
    "restart": "restarting…", "stop": "stopping…", "start": "starting…",
}
DOCKER_ACTION_DONE = {
    "restart": "Restarted", "stop": "Stopped", "start": "Started",
}

TONE_RUNNING = "state.running"
TONE_STOPPED = "state.stopped"
TONE_READY = "phase.ready"
TONE_BUSY = "phase.busy"
TONE_ERROR = "phase.error"
TONE_TRANSITION = "phase.transition"
TONE_MUTED = "muted"
TONE_PIN = "pin"
TONE_PLAIN = "plain"

PHASE_TONES = {
    "ready": TONE_READY,
    "starting": TONE_BUSY,
    "installing": TONE_BUSY,
    "compiling": TONE_BUSY,
    "error": TONE_ERROR,
    "running": TONE_MUTED,
    "stopped": TONE_MUTED,
}

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
SECRET_ENV_RE = re.compile(r"PASS|SECRET|TOKEN|KEY|PWD", re.IGNORECASE)
DEV_PORT_RE = re.compile(r"^DEV_SERVER_PORT=(\d+)\s*$", re.MULTILINE)
UPTIME_RE = re.compile(r"(\d+)\s*(second|minute|hour|day|week|month|year)")
UPTIME_UNIT_SECS = {
    "second": 1, "minute": 60, "hour": 3600, "day": 86400,
    "week": 604800, "month": 2592000, "year": 31536000,
}
SIZE_UNITS = {
    "b": 1, "kb": 1000, "mb": 1000 ** 2, "gb": 1000 ** 3, "tb": 1000 ** 4,
    "kib": 1 << 10, "mib": 1 << 20, "gib": 1 << 30, "tib": 1 << 40,
}
SIZE_RE = re.compile(r"^\s*([\d.]+)\s*([A-Za-z]*)\s*$")
PROBE_JS = (
    "require('http').get('http://localhost:%d/',{timeout:2000},"
    "r=>{process.exit(r.statusCode<500?0:1)}).on('error',()=>process.exit(1))"
)
DOCKER_APP = "/Applications/Docker.app"


def docker_refresh_secs():
    """Auto-refresh interval in seconds. 0 means auto refresh is off."""
    raw = os.environ.get("SB_AGENTS_DOCKER_REFRESH_SECS", "").strip()
    if not raw:
        return DOCKER_REFRESH_SECS
    try:
        secs = float(raw)
    except ValueError:
        return DOCKER_REFRESH_SECS
    return secs if secs > 0 else 0


def docker_pins_path():
    override = os.environ.get("SB_AGENTS_DOCKER_PINS", "").strip()
    return Path(override) if override else DOCKER_PINS_FILE


# ── Types ───────────────────────────────────────────────────────────────────

class Container(NamedTuple):
    id: str
    name: str
    image: str
    state: str
    status: str
    uptime_secs: int
    phase: str
    serving: Optional[bool]
    cpu_pct: Optional[float]
    mem_bytes: Optional[int]
    mem_limit: Optional[int]
    mem_pct: Optional[float]
    net_rx: Optional[int]
    net_tx: Optional[int]
    pids: Optional[int]
    ports: str


class DockerSnapshot(NamedTuple):
    containers: tuple
    error: str
    fetched_mono: float
    mem_limit: int


def is_running(c):
    return c.state == "running"


# ── Phase detection (port of docker-monitor/src/status.js) ──────────────────

def dev_prefixes():
    """Container-name prefixes of dev-server containers (comma-separated
    SB_DOCKER_DEV_PREFIXES, e.g. "web-,ui-"; SB_AGENTS_DOCKER_DEV_PREFIXES is
    still read as a fallback). Empty: no phase detection."""
    raw = os.environ.get("SB_DOCKER_DEV_PREFIXES") or os.environ.get(
        "SB_AGENTS_DOCKER_DEV_PREFIXES", ""
    )
    return tuple(p.strip() for p in raw.split(",") if p.strip())


def is_dev_container(name):
    prefixes = dev_prefixes()
    return bool(prefixes) and name.startswith(prefixes)


def _clean_lines(logs):
    return [ANSI_RE.sub("", ln).lower() for ln in logs.split("\n")]


def _has_success_after(lines, from_index):
    for line in lines[from_index + 1:]:
        if ("compiled successfully" in line or "rspack compiled" in line
                or "webpack compiled" in line or "listening at" in line
                or "listening on" in line):
            return True
    return False


def _phase_from_logs(logs):
    lines = _clean_lines(logs)
    for i in range(len(lines) - 1, -1, -1):
        line = lines[i]
        stripped = line.lstrip()

        if ("compiled successfully" in line
                or "rspack compiled successfully" in line
                or "rspack compiled with" in line
                or "webpack compiled" in line
                or (stripped.startswith("ready") and "built in" in line)
                or "listening at " in line
                or "listening on " in line
                or ("modulefederationtypesplugin" in line
                    and "types compiled" in line)):
            return "ready"

        if (("error:" in line or "cannot find module" in line
                or "module not found" in line or "failed to compile" in line
                or "module build failed" in line)
                and "[browser]" not in line
                and "script error" not in line
                and "console.error" not in line):
            if not _has_success_after(lines, i):
                return "error"

        if ("compiling..." in line or "wait until bundle finished" in line
                or "building..." in line
                or (stripped.startswith("start") and "build started" in line)):
            return "compiling"

        if (("npm warn" in line and "deprecated" not in line)
                or ("added" in line and "packages" in line)
                or "npm install" in line
                or "installing dependencies" in line):
            return "installing"

    return "running"


def detect_phase(state, name, logs, uptime_secs, serving):
    """Lifecycle phase of a container. For dev containers (see dev_prefixes) the logs are
    the primary signal and a successful HTTP probe is ground truth for
    "ready": a compiled bundle that is not serving yet is still "starting"."""
    if state != "running":
        return "stopped"
    if not is_dev_container(name):
        return "running"
    if serving is True:
        return "ready"
    if logs:
        from_logs = _phase_from_logs(logs)
        if from_logs == "ready":
            return "starting" if serving is False else "ready"
        if from_logs != "running":
            return from_logs
    if uptime_secs is not None:
        if uptime_secs < 15:
            return "starting"
        if uptime_secs < 90:
            return "installing"
        if uptime_secs < 300:
            return "compiling"
    return "starting"


# ── Parsing ─────────────────────────────────────────────────────────────────

def _uptime_text(status):
    s = (status or "").lower()
    if not s.startswith("up "):
        return None
    up = s[3:]
    paren = up.find(" (")
    return up[:paren] if paren >= 0 else up


def parse_uptime_secs(status):
    up = _uptime_text(status)
    if up is None:
        return 0
    m = UPTIME_RE.search(up)
    if m:
        return int(m.group(1)) * UPTIME_UNIT_SECS.get(m.group(2), 0)
    if "minute" in up:
        return 60
    if "hour" in up:
        return 3600
    return 0


def short_uptime(status):
    up = _uptime_text(status)
    if up is None:
        return "-"
    if up.startswith("about a minute") or up.startswith("about an minute"):
        return "~1 min"
    return re.sub(r"\bminutes?\b", "min", up)


def parse_size(text):
    """Bytes in a docker size string such as "60.06MiB" or "1.78kB"."""
    m = SIZE_RE.match(text or "")
    if not m:
        return 0
    unit = SIZE_UNITS.get(m.group(2).lower(), 1)
    try:
        return int(float(m.group(1)) * unit)
    except ValueError:
        return 0


def fmt_bytes(n):
    if n >= 1 << 30:
        return f"{n / (1 << 30):.1f}G"
    if n >= 1 << 20:
        return f"{round(n / (1 << 20))}M"
    if n >= 1 << 10:
        return f"{round(n / (1 << 10))}K"
    return f"{n}B"


def local_stamp(stamp):
    """HH:MM:SS in local time for a docker `--timestamps` prefix; falls back to the raw clock part."""
    try:
        utc = datetime.datetime.strptime(
            stamp[:19], "%Y-%m-%dT%H:%M:%S"
        ).replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return stamp[11:19]
    return utc.astimezone().strftime("%H:%M:%S")


def _json_lines(text):
    for raw in (text or "").splitlines():
        raw = raw.strip()
        if not raw.startswith("{"):
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if isinstance(obj, dict):
            yield obj


def parse_ps_json(text):
    """Rows of `docker ps -a --format '{{json .}}'` as plain dicts."""
    rows = []
    for obj in _json_lines(text):
        cid = str(obj.get("ID") or "")
        if not cid:
            continue
        rows.append({
            "id": cid,
            "name": str(obj.get("Names") or "").split(",")[0],
            "image": str(obj.get("Image") or ""),
            "state": str(obj.get("State") or ""),
            "status": str(obj.get("Status") or ""),
            "ports": str(obj.get("Ports") or ""),
        })
    return rows


def _percent(text):
    try:
        return float(str(text or "").strip().rstrip("%"))
    except ValueError:
        return None


def _pair_sizes(text):
    left, _, right = str(text or "").partition("/")
    return parse_size(left), parse_size(right)


def parse_stats_json(text):
    """Rows of `docker stats --no-stream --format '{{json .}}'`; blank and
    garbage lines are skipped."""
    rows = []
    for obj in _json_lines(text):
        mem, limit = _pair_sizes(obj.get("MemUsage"))
        rx, tx = _pair_sizes(obj.get("NetIO"))
        try:
            pids = int(obj.get("PIDs"))
        except (TypeError, ValueError):
            pids = None
        rows.append({
            "id": str(obj.get("ID") or obj.get("Container") or ""),
            "name": str(obj.get("Name") or ""),
            "cpu_pct": _percent(obj.get("CPUPerc")),
            "mem_bytes": mem,
            "mem_limit": limit,
            "mem_pct": _percent(obj.get("MemPerc")),
            "net_rx": rx,
            "net_tx": tx,
            "pids": pids,
        })
    return rows


# ── Sorting, filtering, totals ──────────────────────────────────────────────

def _sort_value(c, key):
    if key == "state":
        value = c.state
    elif key == "phase":
        value = DOCKER_PHASES.index(c.phase) if c.phase in DOCKER_PHASES else -1
    elif key == "uptime":
        value = c.uptime_secs
    elif key == "cpu":
        value = -1 if c.cpu_pct is None else c.cpu_pct
    elif key == "mem":
        value = -1 if c.mem_bytes is None else c.mem_bytes
    elif key == "net":
        value = (
            -1 if c.net_rx is None and c.net_tx is None
            else (c.net_rx or 0) + (c.net_tx or 0)
        )
    else:
        value = c.name.lower()
    return (value, c.name.lower())


def sort_containers(containers, key, descending, pins):
    """Pinned first, running before stopped, then `key`; `descending` flips
    only the order inside each group."""
    ordered = sorted(
        containers, key=lambda c: _sort_value(c, key), reverse=descending
    )
    ordered.sort(key=lambda c: (c.name not in pins, not is_running(c)))
    return ordered


def filter_containers(containers, query):
    """Space-separated terms, each a substring of name/image/state/phase;
    `-word` excludes."""
    include, exclude = [], []
    for tok in (query or "").lower().split():
        if tok.startswith("-"):
            if len(tok) > 1:
                exclude.append(tok[1:])
        else:
            include.append(tok)
    if not include and not exclude:
        return list(containers)
    kept = []
    for c in containers:
        hay = f"{c.name} {c.image} {c.state} {c.phase}".lower()
        if any(t in hay for t in exclude):
            continue
        if all(t in hay for t in include):
            kept.append(c)
    return kept


def totals(containers):
    """(cpu_sum, mem_sum, mem_pct_of_host) over the containers' stats."""
    cpu = sum(c.cpu_pct for c in containers if c.cpu_pct is not None)
    mem = sum(c.mem_bytes for c in containers if c.mem_bytes is not None)
    limit = max((c.mem_limit or 0 for c in containers), default=0)
    return cpu, mem, (mem / limit * 100 if limit else 0.0)


# ── Row formatting ──────────────────────────────────────────────────────────

class Column(NamedTuple):
    id: str
    label: str
    sort_key: Optional[str]
    width: int
    right: bool


DOCKER_COLUMNS = (
    Column("pin", "", None, 2, False),
    Column("name", "NAME", "name", 0, False),
    Column("state", "STATE", "state", 9, False),
    Column("phase", "PHASE", "phase", 12, False),
    Column("uptime", "UPTIME", "uptime", 11, False),
    Column("cpu", "CPU%", "cpu", 7, True),
    Column("mem", "MEM", "mem", 7, True),
    Column("mempct", "MEM%", "mem", 7, True),
    Column("net", "NET I/O", "net", 13, False),
)
NAME_MIN_W = 4
SHOW_STATE_FROM_W = 49
SHOW_MEMPCT_FROM_W = 56
SHOW_UPTIME_FROM_W = 67
SHOW_NET_FROM_W = 80


class Cell(NamedTuple):
    column: Column
    x0: int
    x1: int


def _cell_width(ch):
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    if unicodedata.category(ch) in ("Mn", "Me", "Cf", "Cc"):
        return 0
    return 1


def _cells(text):
    return sum(_cell_width(ch) for ch in text)


def _fit(text, width):
    used = 0
    for i, ch in enumerate(text):
        cw = _cell_width(ch)
        if used + cw > width:
            return text[:i]
        used += cw
    return text


def _pad(text, width, right=False):
    text = _fit(text, width)
    gap = " " * (width - _cells(text))
    return gap + text if right else text + gap


def docker_layout(w):
    """Visible columns with their x extents for a `w`-cell wide table."""
    visible = [
        col for col in DOCKER_COLUMNS
        if (col.id != "net" or w >= SHOW_NET_FROM_W)
        and (col.id != "uptime" or w >= SHOW_UPTIME_FROM_W)
        and (col.id != "mempct" or w >= SHOW_MEMPCT_FROM_W)
        and (col.id != "state" or w >= SHOW_STATE_FROM_W)
    ]
    fixed = sum(col.width for col in visible)
    name_w = max(NAME_MIN_W, w - fixed)
    cells, x = [], 0
    for col in visible:
        width = name_w if col.id == "name" else col.width
        cells.append(Cell(col._replace(width=width), x, x + width))
        x += width
    return cells


def docker_sort_key_at_x(x, w):
    for cell in docker_layout(w):
        if cell.x0 <= x < cell.x1:
            return cell.column.sort_key
    return None


def _cell_text(c, col, pending):
    if col.id == "pin":
        return ""
    if col.id == "name":
        return c.name
    if col.id == "state":
        return c.state
    if col.id == "phase":
        return pending or c.phase
    if col.id == "uptime":
        return short_uptime(c.status)
    if col.id == "cpu":
        return "-" if c.cpu_pct is None else f"{c.cpu_pct:.1f}%"
    if col.id == "mem":
        return "-" if c.mem_bytes is None else fmt_bytes(c.mem_bytes)
    if col.id == "mempct":
        return "-" if c.mem_pct is None else f"{c.mem_pct:.1f}%"
    if c.net_rx is None and c.net_tx is None:
        return "-"
    return f"{fmt_bytes(c.net_rx or 0)}/{fmt_bytes(c.net_tx or 0)}"


def _cell_tone(c, col, pending):
    if not is_running(c):
        return TONE_MUTED
    if col.id == "state":
        return TONE_RUNNING
    if col.id == "phase":
        return TONE_TRANSITION if pending else PHASE_TONES.get(c.phase, TONE_PLAIN)
    return TONE_PLAIN


def format_container_row(c, w, pinned, pending=None):
    """(text, tone) segments for one container, one per visible column,
    each padded to its column so the row fits `w` cells."""
    segments = []
    for cell in docker_layout(w):
        col = cell.column
        if col.id == "pin":
            segments.append(("★ " if pinned else "  ", TONE_PIN))
            continue
        gap = 0 if cell.x1 - cell.x0 <= 1 or col.id == DOCKER_COLUMNS[-1].id else 1
        text = _pad(_cell_text(c, col, pending), cell.x1 - cell.x0 - gap, col.right)
        segments.append((text + " " * gap, _cell_tone(c, col, pending)))
    return segments


def format_container_header(w, sort_key=None, descending=False):
    """(text, sort_key, x0, x1) per visible column for the table header; the
    column that sorts by `sort_key` carries the ▲/▼ marker."""
    out = []
    for cell in docker_layout(w):
        col = cell.column
        gap = 0 if col.id == DOCKER_COLUMNS[-1].id else 1
        label = col.label
        if sort_key and col.sort_key == sort_key and col.id != "mempct":
            label += "▼" if descending else "▲"
        text = _pad(label, cell.x1 - cell.x0 - gap, col.right) + " " * gap
        out.append((text, col.sort_key, cell.x0, cell.x1))
    return out


def format_container_plain(c, pinned):
    cpu = "-" if c.cpu_pct is None else f"{c.cpu_pct:.1f}%"
    mem = "-" if c.mem_bytes is None else fmt_bytes(c.mem_bytes)
    memp = "-" if c.mem_pct is None else f"{c.mem_pct:.1f}%"
    net = _cell_text(c, DOCKER_COLUMNS[-1], None)
    return (
        ("★ " if pinned else "  ")
        + _pad(c.name, 30) + _pad(c.state, 10) + _pad(c.phase, 12)
        + _pad(short_uptime(c.status), 12)
        + cpu.rjust(6) + mem.rjust(8) + memp.rjust(6) + "    " + net
    )


def format_plain_header():
    return (
        "  " + "NAME".ljust(30) + "STATE".ljust(10) + "PHASE".ljust(12)
        + "UPTIME".ljust(12) + "CPU%".rjust(6) + "MEM".rjust(8)
        + "MEM%".rjust(6) + "    NET I/O"
    )


def format_totals(containers):
    cpu, mem, pct = totals(containers)
    return f" TOTAL  cpu {cpu:.1f}%  mem {fmt_bytes(mem)} ({pct:.0f}% of host)"


# ── Pins (shared with ./sb docker-monitor) ──────────────────────────────────

def load_docker_pins():
    try:
        data = json.loads(docker_pins_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [n for n in data if isinstance(n, str)] if isinstance(data, list) else []


def save_docker_pins(names):
    path = docker_pins_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sorted(names)), encoding="utf-8")
    except OSError:
        return False
    return True


# ── Docker CLI ──────────────────────────────────────────────────────────────

def _docker(run, args, timeout=DOCKER_TIMEOUT):
    return run(
        [DOCKER_BIN, *args], capture_output=True, text=True, errors="replace",
        timeout=timeout,
    )


def unreachable_message():
    if os.path.isdir(DOCKER_APP):
        return "Docker daemon not reachable — start Docker Desktop (`open -a Docker`)"
    return "Docker daemon not reachable — start your Docker runtime or set DOCKER_HOST"


def _stats_by_container(stats_rows):
    by_key = {}
    for row in stats_rows:
        if row["id"]:
            by_key[row["id"]] = row
        if row["name"]:
            by_key[row["name"]] = row
    return by_key


def _find_stats(by_key, cid, name):
    if name in by_key:
        return by_key[name]
    if cid in by_key:
        return by_key[cid]
    for key, row in by_key.items():
        if key and (cid.startswith(key) or key.startswith(cid)):
            return row
    return None


def _dev_port(run, cid, dev_ports):
    if cid not in dev_ports:
        port = 0
        try:
            proc = _docker(run, [
                "inspect", "--format",
                "{{range .Config.Env}}{{println .}}{{end}}", cid,
            ])
            if proc.returncode == 0:
                m = DEV_PORT_RE.search(proc.stdout or "")
                port = int(m.group(1)) if m else 0
        except (OSError, subprocess.SubprocessError):
            port = 0
        dev_ports[cid] = port
    return dev_ports[cid]


def _probe_serving(run, cid, port):
    try:
        proc = _docker(
            run, ["exec", cid, "node", "-e", PROBE_JS % port],
            timeout=DOCKER_PROBE_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def _dev_signals(run, cid, dev_ports, prev_serving, probe_serving):
    logs = ""
    try:
        proc = _docker(run, ["logs", "--tail", str(DOCKER_LOG_TAIL), cid])
        logs = (proc.stdout or "") + (proc.stderr or "")
    except (OSError, subprocess.SubprocessError):
        pass
    if not probe_serving:
        return logs, prev_serving.get(cid)
    port = _dev_port(run, cid, dev_ports)
    return logs, (_probe_serving(run, cid, port) if port else None)


def fetch_snapshot(dev_ports, prev_serving, probe_serving, run=subprocess.run):
    now = time.monotonic()

    def failed(message):
        return DockerSnapshot((), message, now, 0)

    def list_containers():
        return _docker(run, ["ps", "-a", "--format", "{{json .}}"])

    def read_stats():
        try:
            proc = _docker(run, ["stats", "--no-stream", "--format", "{{json .}}"])
        except (OSError, subprocess.SubprocessError):
            return []
        return parse_stats_json(proc.stdout) if proc.returncode == 0 else []

    with ThreadPoolExecutor(max_workers=2) as pool:
        ps_future = pool.submit(list_containers)
        stats_future = pool.submit(read_stats)
        try:
            ps = ps_future.result()
        except FileNotFoundError:
            return failed("docker not found (SB_AGENTS_DOCKER_BIN)")
        except (OSError, subprocess.SubprocessError):
            return failed(unreachable_message())
        stats_rows = stats_future.result()
    if ps.returncode != 0:
        return failed(unreachable_message())

    rows = parse_ps_json(ps.stdout)
    by_key = _stats_by_container(stats_rows)
    dev_ids = [r["id"] for r in rows if r["state"] == "running" and is_dev_container(r["name"])]
    signals = {}
    if dev_ids:
        with ThreadPoolExecutor(max_workers=DOCKER_WORKERS) as pool:
            futures = {
                cid: pool.submit(
                    _dev_signals, run, cid, dev_ports, prev_serving, probe_serving
                )
                for cid in dev_ids
            }
            signals = {cid: f.result() for cid, f in futures.items()}

    containers = []
    for r in rows:
        logs, serving = signals.get(r["id"], ("", None))
        uptime = parse_uptime_secs(r["status"])
        s = _find_stats(by_key, r["id"], r["name"]) if r["state"] == "running" else None
        containers.append(Container(
            id=r["id"], name=r["name"], image=r["image"], state=r["state"],
            status=r["status"], uptime_secs=uptime,
            phase=detect_phase(r["state"], r["name"], logs, uptime, serving),
            serving=serving,
            cpu_pct=s["cpu_pct"] if s else None,
            mem_bytes=s["mem_bytes"] if s else None,
            mem_limit=s["mem_limit"] if s else None,
            mem_pct=s["mem_pct"] if s else None,
            net_rx=s["net_rx"] if s else None,
            net_tx=s["net_tx"] if s else None,
            pids=s["pids"] if s else None,
            ports=r["ports"],
        ))
    host_limit = max((row["mem_limit"] for row in stats_rows), default=0)
    return DockerSnapshot(tuple(containers), "", now, host_limit)


def _first_line(text, fallback):
    lines = [ln for ln in (text or "").strip().splitlines() if ln.strip()]
    return lines[-1].strip() if lines else fallback


def container_action(action, ids, run=subprocess.run):
    """start / stop / restart `ids`; returns (ok, message)."""
    args = [action]
    if action in ("stop", "restart"):
        args += ["-t", str(DOCKER_STOP_TIMEOUT)]
    timeout = DOCKER_TIMEOUT + DOCKER_STOP_TIMEOUT * max(1, len(ids))
    try:
        proc = _docker(run, [*args, *ids], timeout=timeout)
    except FileNotFoundError:
        return False, "docker not found (SB_AGENTS_DOCKER_BIN)"
    except subprocess.TimeoutExpired:
        return False, f"docker {action} timed out"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"docker {action} failed: {exc}"
    if proc.returncode != 0:
        return False, _first_line(proc.stderr, f"docker {action} failed")
    done = DOCKER_ACTION_DONE.get(action, action.title())
    return True, f"{done} {len(ids)} container(s)"


def _mask_env(line):
    key, sep, _value = line.partition("=")
    return f"{key}=***" if sep and SECRET_ENV_RE.search(key) else line


def _lines(items):
    return "\n".join(items) if items else "(none)"


def _inspect_ports(info):
    ports = (info.get("NetworkSettings") or {}).get("Ports") or {}
    out = []
    for container_port, bindings in sorted(ports.items()):
        if not bindings:
            out.append(container_port)
            continue
        for b in bindings:
            out.append(
                f"{b.get('HostIp') or '0.0.0.0'}:{b.get('HostPort')} → {container_port}"
            )
    return out


def inspect_sections(cid, run=subprocess.run):
    """[(heading, text)] describing one container for the info modal."""
    try:
        proc = _docker(run, ["inspect", cid])
        info = json.loads(proc.stdout)[0] if proc.returncode == 0 else None
    except FileNotFoundError:
        return [("Error", "docker not found (SB_AGENTS_DOCKER_BIN)")]
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        info = None
    if not isinstance(info, dict):
        return [("Error", "docker inspect failed")]
    config = info.get("Config") or {}
    state = info.get("State") or {}
    nets = (info.get("NetworkSettings") or {}).get("Networks") or {}
    state_lines = [f"Status: {state.get('Status', '?')}"]
    for label, key in (
        ("Started", "StartedAt"), ("Finished", "FinishedAt"),
        ("Exit code", "ExitCode"), ("Restarts", None),
    ):
        value = info.get("RestartCount") if key is None else state.get(key)
        if value not in (None, ""):
            state_lines.append(f"{label}: {value}")
    health = (state.get("Health") or {}).get("Status")
    if health:
        state_lines.append(f"Health: {health}")
    command = " ".join(
        [info.get("Path") or "", *(info.get("Args") or [])]
    ).strip()
    return [
        ("Image", f"{config.get('Image', '')}\n{info.get('Image', '')}".strip()),
        ("State", "\n".join(state_lines)),
        ("Command", command or "(none)"),
        ("Ports", _lines(_inspect_ports(info))),
        ("Networks", _lines([
            f"{name}: {(n or {}).get('IPAddress') or '-'}"
            for name, n in sorted(nets.items())
        ])),
        ("Mounts", _lines([
            f"{m.get('Type', '?')}: {m.get('Source', '')} → {m.get('Destination', '')}"
            + (" (ro)" if m.get("RW") is False else "")
            for m in info.get("Mounts") or []
        ])),
        ("Env", _lines([_mask_env(e) for e in config.get("Env") or []])),
        ("Created", str(info.get("Created", ""))),
    ]
