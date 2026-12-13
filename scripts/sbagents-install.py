#!/usr/bin/env python3
"""sbagents-install: build the single-file `sbagents` and install it.

The install also links `sarban` to it in the same folder, so either name
opens the dashboard.

Usage:
  ./sb agents-install [--bin-dir DIR] [--force]      build, then copy to <bin-dir>/sbagents
                                                     and link <bin-dir>/sarban to it
  ./sb agents-install --build-only [--output PATH]   build only (default: tmp/sbagents/sbagents)
  ./sb agents-install --status [--bin-dir DIR]       installed? which version? same as this checkout?
  ./sb agents-install --uninstall [--bin-dir DIR]    remove it
  ./sb agents-install --list-payload                 print the files the bundle packs, one per line

Options:
  --source-root DIR  the checkout to pack and record as source_root
                     (default: the checkout this script is in)
  --bin-dir DIR      where sbagents and sarban go
                     (default: $SBAGENTS_INSTALL_BIN_DIR, else ~/.local/bin)
  --force            move aside a file at sbagents that is not an sbagents bundle, or
                     one at sarban that is not our link, as <name>.bak-<timestamp>
  -h, --help         show this help

The bundle is a zip with a `#!/usr/bin/env python3` first line (Python's zipapp
format): __main__.py (scripts/sbagents.py), manifest.json, and the dashboard's
files under payload/. Plan: docs/todos/todo-sbagents-global-executable.md.
"""

import argparse
import hashlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

NAME = "sbagents"
# Other names for the same command: relative symlinks to NAME, beside it.
ALIASES = ["sarban"]
FORMAT = 1
SHEBANG = b"#!/usr/bin/env python3\n"
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
LAUNCHER = "scripts/sbagents.py"
THIS_CHECKOUT = Path(__file__).resolve().parent.parent

# Every file the dashboard needs at run time, relative to the checkout.
PAYLOAD_GLOBS = [
    "scripts/sb-agents",
    "scripts/sb-agents-*.py",
    "scripts/sb-agents-dash/*.py",
    "scripts/sb-agents-*.conf",
    "scripts/sb-agents-*.sh",
    "scripts/claude-chain",
    "scripts/chain-watch.py",
    "docs/prompts/chain-step-preamble.md",
    ".claude/agent-categories.txt",
    ".claude/agents/sidekick.md",
    ".claude/rules/sidekick.md",
    # Setup in any folder (sarban setup, sarban git, sarban regenerate-context).
    "scripts/setup/*.sh",
    "scripts/setup/kit.json",
    "scripts/setup/templates/*",
    "scripts/generate-missing-claude-md.sh",
    "scripts/generate-repo-oneliners.sh",
    "scripts/generate-integration-map.sh",
    "scripts/regenerate-context.sh",
    "scripts/_load-repo-paths.sh",
    "scripts/sb-git",
    "scripts/sarban-project.sh",
    "scripts/sbagents-install.py",
    ".env.example",
    ".claude/settings.json",
]
# The data layer that reads kit.json. Every `src` there is packed too: a file
# as is, a folder whole with the kit's own skip rules.
SETUP_MODULE = "scripts/sb-agents-setup.py"


class InstallError(Exception):
    pass


# ── Building ────────────────────────────────────────────────────────────────


def file_mode(path: Path) -> int:
    """0o755 for anything with an execute bit, else 0o644 (umask-proof)."""
    return 0o755 if os.stat(path).st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH) else 0o644


def setup_module(source_root: Path):
    """sb-agents-setup.py of `source_root`, loaded as a module."""
    path = source_root / SETUP_MODULE
    spec = importlib.util.spec_from_file_location("sbagents_install_setup", path)
    if spec is None or spec.loader is None or not path.is_file():
        raise InstallError(f"{source_root}: {SETUP_MODULE} is missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def kit_paths(source_root: Path) -> list[Path]:
    """Every file the kit copies from `source_root`: each `src` of kit.json, a
    folder walked with the kit's skip rules. A missing `src` is an error."""
    setup = setup_module(source_root)
    try:
        kit = setup.load_kit(source_root)
    except setup.KitError as exc:
        raise InstallError(str(exc)) from exc
    paths: list[Path] = []
    for group in kit["groups"]:
        for entry in group["files"]:
            src = source_root / entry["src"]
            if src.is_dir() and not src.is_symlink():
                walked = [src / rel for rel in setup._walk_files(src)]
                if not walked:
                    raise InstallError(f"{source_root}: kit folder {entry['src']} has no files")
                paths.extend(walked)
            elif src.is_file():
                paths.append(src)
            else:
                raise InstallError(f"{source_root}: kit file {entry['src']} is missing")
    return paths


def collect(source_root: Path) -> list[dict]:
    """Sorted [{path, mode, data}] for the payload: PAYLOAD_GLOBS (every glob
    must match) and the kit's files."""
    found: dict[str, dict] = {}

    def add(p: Path) -> None:
        rel = p.relative_to(source_root).as_posix()
        found[rel] = {"path": rel, "mode": file_mode(p), "data": p.read_bytes()}

    for pattern in PAYLOAD_GLOBS:
        hits = [p for p in sorted(source_root.glob(pattern)) if p.is_file()]
        if not hits:
            raise InstallError(f"{source_root}: nothing matches {pattern}")
        for p in hits:
            add(p)
    for p in kit_paths(source_root):
        add(p)
    return [found[k] for k in sorted(found)]


def launcher_bytes(source_root: Path) -> bytes:
    path = source_root / LAUNCHER
    if not path.is_file():
        raise InstallError(f"{source_root}: {LAUNCHER} is missing")
    return path.read_bytes()


def compute_version(files: list[dict], launcher: bytes) -> str:
    h = hashlib.sha256()
    for f in files:
        h.update(f["path"].encode() + b"\0" + str(f["mode"]).encode() + b"\0")
        h.update(str(len(f["data"])).encode() + b"\0" + f["data"])
    h.update(b"launcher\0" + launcher)
    return h.hexdigest()[:16]


def git_info(source_root: Path, paths: list[str]) -> tuple[str, bool]:
    """(short commit, dirty) for the checkout; ('', False) outside git.
    `dirty` looks only at the files that go into the bundle."""
    def git(*args):
        return subprocess.run(["git", "-C", str(source_root), *args],
                              capture_output=True, text=True, timeout=10)
    try:
        top = git("rev-parse", "--show-toplevel")
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != source_root.resolve():
            return "", False
        commit = git("rev-parse", "--short", "HEAD").stdout.strip()
        dirty = bool(git("status", "--porcelain", "--", *paths).stdout.strip())
        return commit, dirty
    except (OSError, subprocess.SubprocessError):
        return "", False


def current_version(source_root: Path) -> str:
    return compute_version(collect(source_root), launcher_bytes(source_root))


def build_bytes(source_root: Path) -> tuple[bytes, dict]:
    source_root = source_root.resolve()
    files = collect(source_root)
    launcher = launcher_bytes(source_root)
    commit, dirty = git_info(source_root, [f["path"] for f in files] + [LAUNCHER])
    manifest = {
        "name": NAME,
        "format": FORMAT,
        "version": compute_version(files, launcher),
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_root": str(source_root),
        "commit": commit,
        "dirty": dirty,
        "files": [{"path": f["path"], "mode": f["mode"]} for f in files],
    }

    def add(zf, name, data, mode):
        info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = ((stat.S_IFREG | mode) & 0xFFFF) << 16
        zf.writestr(info, data)

    buf = io.BytesIO()
    buf.write(SHEBANG)  # zipapp layout: offsets in the zip are past the shebang
    with zipfile.ZipFile(buf, "w") as zf:
        add(zf, "__main__.py", launcher, 0o644)
        add(zf, "manifest.json", json.dumps(manifest, indent=2) + "\n", 0o644)
        for f in files:
            add(zf, "payload/" + f["path"], f["data"], f["mode"])
    return buf.getvalue(), manifest


def write_atomic(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.tmp-{os.getpid()}"
    try:
        tmp.write_bytes(data)
        os.chmod(tmp, 0o755)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()


# ── Reading an installed file ───────────────────────────────────────────────


def bundle_manifest(path: Path) -> dict | None:
    """The manifest when `path` is an sbagents bundle, else None."""
    try:
        if not path.is_file() or not zipfile.is_zipfile(path):
            return None
        with zipfile.ZipFile(path) as zf:
            m = json.loads(zf.read("manifest.json").decode("utf-8"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    return m if isinstance(m, dict) and m.get("name") == NAME else None


def alias_is_ours(link: Path) -> bool:
    """True when `link` is the symlink the install makes (it points at NAME)."""
    try:
        return os.path.islink(link) and os.readlink(link) == NAME
    except OSError:
        return False


def remove_aliases(bin_dir: Path) -> None:
    for alias in ALIASES:
        link = bin_dir / alias
        if alias_is_ours(link):
            os.remove(link)
            print(f"  removed  {link} (alias)")


def path_note(bin_dir: Path) -> None:
    dirs = [os.path.realpath(d) for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    if os.path.realpath(bin_dir) not in dirs:
        print("")
        print(f"Note: {bin_dir} is not on your PATH. Add this to your shell profile:")
        print(f'  export PATH="{bin_dir}:$PATH"')


# ── Modes ───────────────────────────────────────────────────────────────────


def do_build_only(source_root: Path, output: Path) -> int:
    data, m = build_bytes(source_root)
    write_atomic(output, data)
    print(f"  built    {output} (version {m['version']}, {len(m['files'])} files)")
    return 0


def do_list_payload(source_root: Path) -> int:
    for f in collect(source_root):
        print(f["path"])
    return 0


def do_install(source_root: Path, bin_dir: Path, force: bool) -> int:
    target = bin_dir / NAME
    if os.path.lexists(target) and bundle_manifest(target) is None:
        if not force:
            print(f"  skipped  {target} exists and is not an sbagents bundle; "
                  "pass --force to move it aside", file=sys.stderr)
            return 1
        backup = target.with_name(f"{NAME}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        os.rename(target, backup)
        print(f"  moved    {target} -> {backup}")
    data, m = build_bytes(source_root)
    write_atomic(target, data)
    print(f"  installed {target} (version {m['version']})")
    linked = []
    for alias in ALIASES:
        link = bin_dir / alias
        try:
            if os.path.lexists(link):
                if alias_is_ours(link):
                    print(f"  alias    {link} -> {NAME} (already exists)")
                    linked.append(alias)
                    continue
                if not force:
                    print(f"  skipped  {link} exists and is not our symlink; "
                          "pass --force to move it aside", file=sys.stderr)
                    continue
                backup = link.with_name(f"{alias}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
                os.rename(link, backup)
                print(f"  moved    {link} -> {backup}")
            os.symlink(NAME, link)
            print(f"  alias    {link} -> {NAME}")
            linked.append(alias)
        except OSError as exc:
            print(f"  warning  could not create alias {link}: {exc}", file=sys.stderr)
    path_note(bin_dir)
    print("")
    names = f"{NAME} (or {', '.join(linked)})" if linked else NAME
    print(f"Done. From any folder: {names}, {NAME} cli <cmd>, {NAME} --where.")
    return 0


def do_status(source_root: Path, bin_dir: Path) -> int:
    target = bin_dir / NAME
    if not os.path.lexists(target):
        print(f"  missing  {target}")
        path_note(bin_dir)
        return 1
    m = bundle_manifest(target)
    if m is None:
        print(f"  other    {target} is not an sbagents bundle")
        return 1
    now = current_version(source_root)
    print(f"  installed {target}")
    print(f"  version  {m.get('version')} (built {m.get('built_at', '-')}, "
          f"commit {m.get('commit') or '-'}{' dirty' if m.get('dirty') else ''})")
    print(f"  source   {m.get('source_root') or '-'}")
    missing = []
    for alias in ALIASES:
        link = bin_dir / alias
        if alias_is_ours(link):
            print(f"  alias    {link} -> {NAME}")
        elif os.path.lexists(link):
            # Someone else's file: a note, not a failure. Only --force replaces it.
            print(f"  alias    {link} exists but is not our symlink "
                  "(./sb agents-install --force moves it aside)")
        else:
            missing.append(alias)
            print(f"  alias    {link} missing")
    path_note(bin_dir)
    if m.get("version") != now:
        print(f"  out of date: this checkout would build {now}; run ./sb agents-install")
        return 1
    if missing:
        print(f"  up to date with this checkout, but the {', '.join(missing)} alias is "
              "missing; run ./sb agents-install")
        return 1
    print("  up to date with this checkout")
    return 0


def do_uninstall(bin_dir: Path) -> int:
    target = bin_dir / NAME
    if not os.path.lexists(target):
        remove_aliases(bin_dir)  # a link left behind points at nothing
        print(f"  missing  {target} (nothing to remove)")
        return 0
    if bundle_manifest(target) is None:
        print(f"  skipped  {target} is not an sbagents bundle", file=sys.stderr)
        return 1
    remove_aliases(bin_dir)
    os.remove(target)
    print(f"  removed  {target}")
    return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="./sb agents-install", add_help=False)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--build-only", action="store_true")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--uninstall", action="store_true")
    mode.add_argument("--list-payload", action="store_true")
    p.add_argument("--output", default="")
    p.add_argument("--bin-dir", default="")
    p.add_argument("--source-root", default="")
    p.add_argument("--force", action="store_true")
    p.add_argument("-h", "--help", action="store_true")
    args, unknown = p.parse_known_args(argv)
    if args.help:
        print(__doc__.split("\n", 1)[1].strip("\n"))
        return 0
    if unknown:
        print(f"Unknown option: {' '.join(unknown)}", file=sys.stderr)
        print(__doc__.split("\n", 1)[1].strip("\n"), file=sys.stderr)
        return 1

    source_root = Path(args.source_root).expanduser().resolve() if args.source_root else THIS_CHECKOUT
    bin_dir = Path(args.bin_dir or os.environ.get("SBAGENTS_INSTALL_BIN_DIR")
                   or Path.home() / ".local" / "bin").expanduser().absolute()
    try:
        if args.build_only:
            output = Path(args.output).expanduser().absolute() if args.output \
                else source_root / "tmp" / "sbagents" / NAME
            return do_build_only(source_root, output)
        if args.status:
            return do_status(source_root, bin_dir)
        if args.uninstall:
            return do_uninstall(bin_dir)
        if args.list_payload:
            return do_list_payload(source_root)
        return do_install(source_root, bin_dir, args.force)
    except InstallError as exc:
        print(f"sbagents-install: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
