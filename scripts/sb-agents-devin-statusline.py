#!/usr/bin/env python3
"""Devin statusline for the sb-agents tmux status bar.

Mirrors ~/.claude/statusline.sh using Devin's local sessions.db. Prints one
line of tmux format markup:

    sb-agents-devin-statusline.py --line {1,2} <session-id | devin-<id>>

Never raises: any failure degrades to a minimal line and exit code 0.
"""

import argparse
import difflib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time

EFFORTS = ("low", "medium", "high", "xhigh", "max")
EFFORT_COLORS = {
    "low": "green", "medium": "yellow", "high": "cyan",
    "xhigh": "magenta", "max": "red",
}
CACHE_TTL = 2.0
FALLBACK_LINE1 = "#[fg=magenta][Devin]#[default]"


def _title(tokens):
    out = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isdigit():
            j = i
            while j < len(tokens) and tokens[j].isdigit():
                j += 1
            out.append(".".join(tokens[i:j]))
            i = j
        else:
            out.append(tok.capitalize())
            i += 1
    return " ".join(out)


def parse_model(model_str, label=None):
    model_str = model_str or ""
    fusion = model_str.startswith("fusion-")
    effort = ""
    if label:
        words = label.split()
        if words and words[-1].lower() in EFFORTS:
            effort = words[-1].lower()
            words = words[:-1]
        display = " ".join(words)
    else:
        base = model_str[len("fusion-"):] if fusion else model_str
        base = base.split("-sidekick-")[0]
        tokens = [t for t in base.split("-") if t]
        if tokens and tokens[-1].lower() in EFFORTS:
            effort = tokens.pop().lower()
        display = _title(tokens)
    if not display:
        display = "Devin"
    if fusion:
        display = "Fusion: " + display
    return display, effort


CONTEXT_FOOTER_RE = re.compile(
    r"Context:\s*([\d.]+)\s*([kKM]?)\s*/\s*([\d.]+)\s*([kKM]?)\s*tokens\s*\((\d+)%\)"
)
_UNITS = {"": 1, "k": 1_000, "K": 1_000, "M": 1_000_000}


def parse_context_footer(text):
    matches = CONTEXT_FOOTER_RE.findall(text or "")
    if not matches:
        return None
    used, used_u, window, window_u, pct = matches[-1]
    try:
        return {
            "pct": int(pct),
            "used": int(float(used) * _UNITS[used_u]),
            "window": int(float(window) * _UNITS[window_u]),
        }
    except ValueError:
        return None


def capture_pane(socket_path, session_name):
    try:
        res = subprocess.run(
            ["tmux", "-S", socket_path, "capture-pane", "-p", "-t", "=" + session_name + ":"],
            capture_output=True, text=True, timeout=1,
        )
        return res.stdout if res.returncode == 0 else ""
    except Exception:
        return ""


def format_duration(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60}m {seconds % 60}s"


def context_bar(pct):
    pct = max(0, min(100, int(pct)))
    filled = pct // 10
    bar = "█" * filled + "░" * (10 - filled)
    color = "red" if pct >= 90 else "yellow" if pct >= 70 else "green"
    return bar, color


def short_dir(path):
    parts = [p for p in (path or "").split("/") if p]
    if len(parts) >= 2:
        return "/".join(parts[-2:])
    return parts[-1] if parts else ""


def active_seconds(node_timestamps, now, idle_gap=900):
    stamps = sorted(node_timestamps)
    total = 0
    for prev, cur in zip(stamps, stamps[1:]):
        gap = cur - prev
        if gap <= idle_gap:
            total += gap
    if stamps and 0 <= now - stamps[-1] <= idle_gap:
        total += now - stamps[-1]
    return total


def line_delta(old, new):
    added = removed = 0
    matcher = difflib.SequenceMatcher(
        None, (old or "").splitlines(), (new or "").splitlines(), autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed += i2 - i1
        if tag in ("replace", "insert"):
            added += j2 - j1
    return added, removed


def render_line1(seg):
    effort = seg.get("effort") or ""
    block = ""
    if effort:
        color = EFFORT_COLORS.get(effort)
        if color:
            block = f" | #[fg={color}]⚡ {effort}#[default] |"
        else:
            block = f" | ⚡ {effort} |"
    return (
        f"#[fg=magenta][{seg.get('model') or 'Devin'}]#[default]{block} "
        f"#[fg=brightwhite]📁 {seg.get('short_dir', '')} | "
        f"{seg.get('acu', 0.0):.2f} ACU | "
        f"⏱️  {format_duration(seg.get('active_seconds', 0))}#[default]"
    )


def render_line2(seg):
    pct = min(100, int(seg.get("pct", 0)))
    bar, color = context_bar(pct)
    lines = ""
    added, removed = seg.get("added", 0), seg.get("removed", 0)
    if added > 0 or removed > 0:
        lines = f" | #[fg=green]+{added}#[default]/#[fg=red]-{removed}#[default]"
    branch = seg.get("branch") or ""
    repo = seg.get("repo") or ""
    out = f"#[fg={color}]{bar}#[default] #[fg=brightwhite]{pct}%{lines}"
    if branch:
        out += f" | 🌿 {branch}"
    if repo:
        out += f" | #[fg=cyan]🔗 {repo}#[default]"
    return out + "#[fg=brightwhite]#[default]"


def _data_dir():
    return os.environ.get("SB_AGENTS_DEVIN_DATA_DIR") or os.path.expanduser(
        "~/.local/share/devin/cli"
    )


def _default_model():
    try:
        with open(os.path.expanduser("~/.config/devin/config.json")) as fh:
            return (json.load(fh).get("agent") or {}).get("model") or ""
    except Exception:
        return ""


def _git(cwd, *args):
    try:
        res = subprocess.run(
            ["git", "-C", cwd, *args], capture_output=True, text=True, timeout=1
        )
        return res.stdout.strip() if res.returncode == 0 else ""
    except Exception:
        return ""


def _repo_name(cwd):
    remote = _git(cwd, "remote", "get-url", "origin")
    if remote.endswith(".git"):
        remote = remote[:-4]
    return remote.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]


def _model_label(chat):
    for dim in chat.get("metadata", {}).get("response_dimensions") or []:
        if dim.get("uid") == "model":
            return ((dim.get("kind") or {}).get("Metric") or {}).get("value")
    return None


def compute_segments(session_id, now=None, tmux_session=None, socket=None):
    now = time.time() if now is None else now
    db = os.path.join(_data_dir(), "sessions.db")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1)
    try:
        row = conn.execute(
            "select working_directory, model from sessions where id=?",
            (session_id,),
        ).fetchone()
        if row is None:
            raise LookupError(session_id)
        cwd, model = row[0] or "", row[1] or _default_model()

        sidekick = model.split("-sidekick-", 1)[1] if "-sidekick-" in model else None
        stamps, acu, label = [], 0.0, None
        ctx_tokens, ctx_node = 0, -1
        edits = []
        for node_id, chat_json, meta_json, created in conn.execute(
            "select node_id, chat_message, metadata, created_at "
            "from message_nodes where session_id=? order by node_id",
            (session_id,),
        ):
            if created:
                stamps.append(created)
            try:
                chat = json.loads(chat_json)
            except Exception:
                continue
            cmeta = chat.get("metadata") or {}
            acu += float(cmeta.get("committed_acu_cost") or 0)
            if chat.get("role") == "assistant":
                found = _model_label({"metadata": cmeta})
                if found and cmeta.get("generation_model") != sidekick:
                    label = found
                for call in chat.get("tool_calls") or []:
                    if call.get("name") in ("edit", "write"):
                        edits.append(call)
            try:
                meta = json.loads(meta_json) if meta_json else None
            except Exception:
                meta = None
            is_lead = sidekick is None or cmeta.get("generation_model") != sidekick
            if (is_lead and isinstance(meta, dict)
                    and meta.get("num_tokens_preceding") is not None):
                ctx_tokens = int(meta["num_tokens_preceding"]) + int(
                    cmeta.get("num_tokens") or 0
                )
                ctx_node = node_id

        completed = set()
        for tcid, upd in conn.execute(
            "select tool_call_id, tool_call_update_json from tool_call_state "
            "where session_id=?",
            (session_id,),
        ):
            try:
                if json.loads(upd).get("status") == "completed":
                    completed.add(tcid)
            except Exception:
                pass
    finally:
        conn.close()

    added = removed = 0
    for call in edits:
        if call.get("id") not in completed:
            continue
        args = call.get("arguments") or {}
        if call.get("name") == "edit":
            a, r = line_delta(args.get("old_string", ""), args.get("new_string", ""))
        else:
            a, r = len((args.get("content") or "").splitlines()), 0
        added += a
        removed += r

    window = int(os.environ.get("SB_DEVIN_CONTEXT_WINDOW") or 1_000_000)
    pct = int(ctx_tokens / window * 100) if ctx_node >= 0 and window > 0 else 0
    ctx_source = "db"
    footer = None
    if socket:
        footer = parse_context_footer(
            capture_pane(socket, tmux_session or "devin-" + session_id)
        )
    if footer:
        pct, ctx_source = footer["pct"], "footer"
    display, effort = parse_model(model, label)
    return {
        "model": display,
        "effort": effort,
        "short_dir": short_dir(cwd),
        "acu": round(acu, 4),
        "active_seconds": active_seconds(stamps, now),
        "pct": pct,
        "ctx_source": ctx_source,
        "added": added,
        "removed": removed,
        "branch": _git(cwd, "branch", "--show-current") if cwd else "",
        "repo": _repo_name(cwd) if cwd else "",
    }


def _cache_path(session_id):
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in session_id)
    return os.path.join(
        os.environ.get("TMPDIR") or tempfile.gettempdir(),
        f"sb-devin-statusline-{safe}.json",
    )


def load_segments(session_id, tmux_session=None, socket=None):
    path = _cache_path(session_id)
    try:
        if time.time() - os.path.getmtime(path) < CACHE_TTL:
            with open(path) as fh:
                return json.load(fh)
    except Exception:
        pass
    seg = compute_segments(session_id, tmux_session=tmux_session, socket=socket)
    try:
        tmp = f"{path}.{os.getpid()}"
        with open(tmp, "w") as fh:
            json.dump(seg, fh)
        os.replace(tmp, path)
    except Exception:
        pass
    return seg


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--line", type=int, choices=(1, 2), required=True)
    parser.add_argument("--socket", default=None)
    parser.add_argument("session")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        print(FALLBACK_LINE1)
        return 0
    tmux_session = args.session
    session_id = args.session
    if session_id.startswith("devin-"):
        session_id = session_id[len("devin-"):]
    try:
        seg = load_segments(session_id, tmux_session=tmux_session, socket=args.socket)
        print(render_line1(seg) if args.line == 1 else render_line2(seg))
    except Exception:
        print(FALLBACK_LINE1 if args.line == 1 else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
