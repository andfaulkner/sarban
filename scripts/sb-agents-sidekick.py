#!/usr/bin/env python3
"""Installs the sidekick for every project.

The sidekick is a cheaper helper agent (.claude/agents/sidekick.md) and the
rule that tells Opus and Fable sessions when to hand work to it
(.claude/rules/sidekick.md). Both are project files of the Sarban workspace,
so a session in any other folder does not have them. `install` copies them to
the user's own Claude Code folder (~/.claude/agents, ~/.claude/rules), which
Claude Code reads for every project. A project that has its own
.claude/agents/sidekick.md keeps using that one: Claude Code prefers the
project's agent over the user's.

sb-agents-helper.py loads this module (`_sidekick_module`), and
`sb agents-cli sidekick install | uninstall | status` is its command line.
The dashboard calls `refresh_installed` at start so installed copies follow
this code's files.

Copies, not links: a bundle unpacks to a folder named after its version, so a
link into it would break at the next version. A record in the Sarban config
folder keeps the sha256 of each file as it was written. A file that no longer
matches its record was edited by hand, and is never overwritten or removed.
"""
import hashlib
import json
import os
import shutil
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parent.parent
# Path below the code root's .claude/ and below the user's ~/.claude/.
FILES = ("agents/sidekick.md", "rules/sidekick.md")
RECORD_FILE = "sidekick-install.json"
RECORD_VERSION = 1


def claude_home(env=None):
    """The user's Claude Code folder: $SB_AGENTS_CLAUDE_HOME (tests), else
    ~/.claude."""
    env = os.environ if env is None else env
    raw = (env.get("SB_AGENTS_CLAUDE_HOME") or "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".claude"


def source_dir(code_root=None):
    return Path(code_root or CODE_ROOT) / ".claude"


def record_path(config_dir):
    return Path(config_dir) / RECORD_FILE


def _digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def _load_record(config_dir):
    """{file: sha256 as written} from the record; {} when there is none."""
    try:
        data = json.loads(record_path(config_dir).read_text())
    except (OSError, ValueError):
        return {}
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        return {}
    return {k: v for k, v in files.items() if k in FILES and isinstance(v, str)}


def _write_record(config_dir, files):
    path = record_path(config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"v": RECORD_VERSION, "files": files}, indent=2) + "\n")
    os.replace(tmp, path)


def _copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
    shutil.copyfile(source, tmp)
    os.chmod(tmp, 0o644)
    os.replace(tmp, dest)


def _is_link_to(dest, source):
    """True when dest is a symlink that ends at the source file: a link the
    user made by hand, always current, left as it is."""
    try:
        return dest.is_symlink() and dest.resolve() == source.resolve()
    except OSError:
        return False


def file_state(name, config_dir, home=None, code_root=None):
    """One of: missing, current, outdated, changed, linked.

    outdated: our copy, older than this code's file. changed: a file we did
    not write, or one edited since we wrote it."""
    source = source_dir(code_root) / name
    dest = Path(home or claude_home()) / name
    if _is_link_to(dest, source):
        return "linked"
    have = _digest(dest)
    if not have:
        return "missing"
    if have == _digest(source):
        return "current"
    return "outdated" if have == _load_record(config_dir).get(name) else "changed"


def status(config_dir, home=None, code_root=None):
    """What `sidekick status` reports, as a dict."""
    home = Path(home or claude_home())
    files = [
        {"name": name, "path": str(home / name),
         "state": file_state(name, config_dir, home, code_root)}
        for name in FILES
    ]
    states = [f["state"] for f in files]
    return {
        "claude_home": str(home),
        "source": str(source_dir(code_root)),
        "record": str(record_path(config_dir)),
        "installed": all(s in ("current", "outdated", "linked") for s in states),
        "current": all(s in ("current", "linked") for s in states),
        "files": files,
    }


def install(config_dir, home=None, code_root=None):
    """Copy the agent and the rule to the user's Claude Code folder. Safe to
    run again. Writes nothing when a file there is not ours. Returns
    (message, error)."""
    home = Path(home or claude_home())
    src = source_dir(code_root)
    missing = [name for name in FILES if not (src / name).is_file()]
    if missing:
        return "", "this code has no " + ", ".join(f".claude/{n}" for n in missing)
    states = {name: file_state(name, config_dir, home, code_root) for name in FILES}
    changed = [str(home / name) for name in FILES if states[name] == "changed"]
    if changed:
        return "", ("not written by this command, or edited since: "
                    + ", ".join(changed)
                    + ". Move or delete it, then run install again.")
    record = _load_record(config_dir)
    try:
        for name in FILES:
            if states[name] == "linked":
                record.pop(name, None)
                continue
            _copy(src / name, home / name)
            record[name] = _digest(home / name)
        _write_record(config_dir, record)
    except OSError as exc:
        return "", f"cannot install the sidekick in {home}: {exc.strerror or exc}"
    lines = [f"Sidekick installed for every project in {home}"]
    lines += [f"  {home / name}" + (" (your own link, left as it is)"
                                    if states[name] == "linked" else "")
              for name in FILES]
    lines.append("New sessions have it from the start. A session already "
                 "running keeps the agents and rules it started with.")
    return "\n".join(lines), ""


def uninstall(config_dir, home=None):
    """Remove the copies this command wrote and the record. A copy edited
    since is left where it is. Returns (message, error)."""
    home = Path(home or claude_home())
    record = _load_record(config_dir)
    removed, kept = [], []
    for name in FILES:
        dest = home / name
        if name not in record or not _digest(dest):
            continue
        if _digest(dest) != record[name]:
            kept.append(str(dest))
            continue
        try:
            dest.unlink()
            removed.append(str(dest))
        except OSError as exc:
            return "", f"cannot remove {dest}: {exc.strerror or exc}"
    try:
        record_path(config_dir).unlink()
    except OSError:
        pass
    if not removed and not kept:
        return f"Sidekick was not installed in {home}", ""
    lines = [f"Sidekick removed from {home}"] if removed else []
    lines += [f"  removed {p}" for p in removed]
    lines += [f"  left (edited since it was installed): {p}" for p in kept]
    return "\n".join(lines), ""


def refresh_installed(config_dir, home=None, code_root=None):
    """Bring installed copies up to date with this code's files. Does nothing
    when the sidekick is not installed, and never touches a file that is not
    ours. Returns the names it wrote. Never raises."""
    wrote = []
    try:
        home = Path(home or claude_home())
        src = source_dir(code_root)
        record = _load_record(config_dir)
        for name in FILES:
            if name not in record or not (src / name).is_file():
                continue
            if file_state(name, config_dir, home, code_root) != "outdated":
                continue
            _copy(src / name, home / name)
            record[name] = _digest(home / name)
            wrote.append(name)
        if wrote:
            _write_record(config_dir, record)
    except OSError:
        pass
    return wrote


if __name__ == "__main__":
    print(json.dumps(status(os.environ.get("SBAGENTS_CONFIG_DIR")
                            or Path.home() / ".config" / "sarban"), indent=2))
