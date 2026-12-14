#!/usr/bin/env python3
"""sbagents-install: build the single-file `sbagents` and install it.

The install also links `sarban` to it in the same folder, so either name
opens the dashboard, and writes two small shims beside it, `claude-chain` and
`chain-watch`, that run `sbagents chain` and `sbagents chain-watch`.

Usage:
  ./sb agents-install [--bin-dir DIR] [--force]      build, then copy to <bin-dir>/sbagents,
                                                     link <bin-dir>/sarban to it and write the
                                                     claude-chain and chain-watch shims
  ./sb agents-install --build-only [--output PATH]   build only (default: tmp/sbagents/sbagents)
  ./sb agents-install --status [--bin-dir DIR]       installed? which version? same as this checkout?
  ./sb agents-install --uninstall [--bin-dir DIR]    remove it
  ./sb agents-install --list-payload                 print the files the bundle packs, one per line
  ./sb agents-install --build-only --release TAG     build a release file (scripts/package-release.sh)
  ./sb agents-install --from-bundle FILE             install that built file instead of building one

Options:
  --source-root DIR  the checkout to pack and record as source_root
                     (default: the checkout this script is in)
  --bin-dir DIR      where sbagents and sarban go
                     (default: $SBAGENTS_INSTALL_BIN_DIR, else ~/.local/bin)
  --force            move aside a file at sbagents that is not an sbagents bundle, or
                     one at sarban that is not our link, as <name>.bak-<timestamp>.
                     A claude-chain or chain-watch that is not our shim (a link from
                     ./sb chain-install, or any other file) is never replaced
  --release TAG      record TAG (vX.Y.Z) as the release and no source checkout. Refused
                     outside the top of a git repo, and when a packed file is untracked or
                     differs from HEAD, so nothing local gets into a release
  --from-bundle FILE with an install: copy FILE (a built sbagents file) instead of building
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
import re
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
# Chain commands as small shell files beside NAME: name -> the launcher's word.
# A shim runs the NAME beside itself, so it never names the code root and
# keeps working when a new bundle version is installed.
SHIMS = {"claude-chain": "chain", "chain-watch": "chain-watch"}
SHIM_MARKER = "# sarban-shim"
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


# A release tag: v1.2.3, optionally with a suffix such as -rc.1 or -test.
RELEASE_TAG_RE = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$")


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


def release_check(source_root: Path, paths: list[str]) -> None:
    """Raise InstallError unless every path (relative to `source_root`) is a
    file git tracks there, unchanged from HEAD. The check uses each file's real
    path, so a file reached through a symlink is checked where it lives."""
    def git(*args):
        try:
            return subprocess.run(["git", "--literal-pathspecs", "-C", str(source_root), *args],
                                  capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            raise InstallError(f"--release: cannot run git: {exc}") from exc

    top = git("rev-parse", "--show-toplevel")
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != source_root:
        raise InstallError(f"--release: {source_root} is not the top of a git repository")
    if git("rev-parse", "--verify", "--quiet", "HEAD").returncode != 0:
        raise InstallError(f"--release: {source_root} has no commit yet")

    real: list[str] = []
    outside: list[str] = []
    for rel in paths:
        target = Path(os.path.realpath(source_root / rel))
        try:
            real.append(target.relative_to(source_root).as_posix())
        except ValueError:
            outside.append(f"{rel} -> {target}")
    if outside:
        raise InstallError("--release: these files are outside the checkout:\n  "
                           + "\n  ".join(outside))
    real = sorted(set(real))

    listed = git("ls-files", "-z", "--", *real)
    if listed.returncode != 0:
        raise InstallError(f"--release: git ls-files failed: {listed.stderr.strip()}")
    tracked = set(p for p in listed.stdout.split("\0") if p)
    untracked = [p for p in real if p not in tracked]
    if untracked:
        raise InstallError("--release: these files are not tracked by git:\n  "
                           + "\n  ".join(untracked))

    changed = git("diff", "--name-only", "-z", "HEAD", "--", *real)
    if changed.returncode != 0:
        raise InstallError(f"--release: git diff failed: {changed.stderr.strip()}")
    names = sorted(p for p in changed.stdout.split("\0") if p)
    if names:
        raise InstallError("--release: these files differ from HEAD (commit them first):\n  "
                           + "\n  ".join(names))


def build_bytes(source_root: Path, release: str = "") -> tuple[bytes, dict]:
    source_root = source_root.resolve()
    files = collect(source_root)
    launcher = launcher_bytes(source_root)
    paths = [f["path"] for f in files] + [LAUNCHER]
    if release:
        if not RELEASE_TAG_RE.match(release):
            raise InstallError(f"--release: {release!r} is not a tag like v1.2.3")
        release_check(source_root, paths)
    commit, dirty = git_info(source_root, paths)
    manifest = {
        "name": NAME,
        "format": FORMAT,
        "version": compute_version(files, launcher),
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        # A release runs its own copy wherever it is installed: no checkout.
        "source_root": "" if release else str(source_root),
        "commit": commit,
        "dirty": dirty,
        "files": [{"path": f["path"], "mode": f["mode"]} for f in files],
    }
    if release:
        manifest["release"] = release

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


def shim_text(word: str) -> str:
    return ("#!/bin/sh\n"
            f"{SHIM_MARKER}: runs `{NAME} {word}`. Written by sarban install, which also removes it.\n"
            f'exec "$(dirname "$0")/{NAME}" {word} "$@"\n')


def shim_state(path: Path) -> str:
    """'shim' (ours), 'link' (any symlink, e.g. from ./sb chain-install),
    'missing', or 'other' (a file or folder that is not ours)."""
    if os.path.islink(path):
        return "link"
    if not os.path.lexists(path):
        return "missing"
    try:
        if path.is_file():
            with open(path, "rb") as fh:
                head = fh.read(512).decode("utf-8", "replace").splitlines()[:3]
            if any(line.startswith(SHIM_MARKER) for line in head):
                return "shim"
    except OSError:
        pass
    return "other"


def describe_shim(path: Path) -> str:
    """The --status word for one shim name."""
    state = shim_state(path)
    if state == "link":
        try:
            return f"link to {os.readlink(path)}"
        except OSError:
            return "link"
    return {"shim": "shim", "missing": "missing"}.get(state, "other file")


def write_shims(bin_dir: Path) -> list[str]:
    """Write our shim at each SHIMS name that is missing or already ours.
    A symlink or any other file there is left as it is. Returns the names
    that now hold our shim."""
    written = []
    for name, word in SHIMS.items():
        path = bin_dir / name
        state = shim_state(path)
        if state == "link":
            print(f"  kept     {path} -> {os.readlink(path)} "
                  "(a link, e.g. from ./sb chain-install; left as it is)")
            continue
        if state == "other":
            print(f"  kept     {path} is not our shim; left as it is")
            continue
        try:
            text = shim_text(word).encode()
            if state == "shim" and path.read_bytes() == text:
                print(f"  shim     {path} (already exists)")
            else:
                write_atomic(path, text)
                print(f"  shim     {path} -> {NAME} {word}")
            written.append(name)
        except OSError as exc:
            print(f"  warning  could not write {path}: {exc}", file=sys.stderr)
    return written


def remove_shims(bin_dir: Path) -> None:
    for name in SHIMS:
        path = bin_dir / name
        if shim_state(path) == "shim":
            os.remove(path)
            print(f"  removed  {path} (shim)")


def path_note(bin_dir: Path) -> None:
    dirs = [os.path.realpath(d) for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    if os.path.realpath(bin_dir) not in dirs:
        print("")
        print(f"Note: {bin_dir} is not on your PATH. Add this to your shell profile:")
        print(f'  export PATH="{bin_dir}:$PATH"')


# ── Modes ───────────────────────────────────────────────────────────────────


def describe(m: dict) -> str:
    """'version X' plus ', release TAG' when the manifest has one."""
    text = f"version {m.get('version')}"
    return text + (f", release {m['release']}" if m.get("release") else "")


def do_build_only(source_root: Path, output: Path, release: str = "") -> int:
    data, m = build_bytes(source_root, release)
    write_atomic(output, data)
    print(f"  built    {output} ({describe(m)}, {len(m['files'])} files)")
    return 0


def read_bundle(path: Path) -> tuple[bytes, dict]:
    """The bytes and manifest of a built sbagents file, for --from-bundle."""
    m = bundle_manifest(path)
    if m is None:
        raise InstallError(f"--from-bundle: {path} is not an sbagents bundle")
    return path.read_bytes(), m


def do_list_payload(source_root: Path) -> int:
    for f in collect(source_root):
        print(f["path"])
    return 0


def do_install(source_root: Path, bin_dir: Path, force: bool,
               release: str = "", from_bundle: Path | None = None) -> int:
    target = bin_dir / NAME
    # Read or build first: a bad --from-bundle file or a refused release
    # leaves whatever is installed as it is.
    data, m = read_bundle(from_bundle) if from_bundle else build_bytes(source_root, release)
    if os.path.lexists(target) and bundle_manifest(target) is None:
        if not force:
            print(f"  skipped  {target} exists and is not an sbagents bundle; "
                  "pass --force to move it aside", file=sys.stderr)
            return 1
        backup = target.with_name(f"{NAME}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        os.rename(target, backup)
        print(f"  moved    {target} -> {backup}")
    write_atomic(target, data)
    print(f"  installed {target} ({describe(m)})")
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
    shims = write_shims(bin_dir)
    path_note(bin_dir)
    print("")
    names = f"{NAME} (or {', '.join(linked)})" if linked else NAME
    print(f"Done. From any folder: {names}, {NAME} cli <cmd>, {NAME} --where.")
    if shims:
        print(f"Chains: {' and '.join(shims)} (= {NAME} chain, {NAME} chain-watch).")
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
    for name in SHIMS:
        state = describe_shim(bin_dir / name)
        # A link or another file is someone's choice: only a missing name fails.
        if state == "missing":
            missing.append(name)
        print(f"  chain    {bin_dir / name}: {state}")
    path_note(bin_dir)
    if m.get("version") != now:
        print(f"  out of date: this checkout would build {now}; run ./sb agents-install")
        return 1
    if missing:
        what = "alias is" if len(missing) == 1 and missing[0] in ALIASES else "names are"
        print(f"  up to date with this checkout, but the {', '.join(missing)} {what} "
              "missing; run ./sb agents-install")
        return 1
    print("  up to date with this checkout")
    return 0


def do_uninstall(bin_dir: Path) -> int:
    target = bin_dir / NAME
    if not os.path.lexists(target):
        remove_aliases(bin_dir)  # a link left behind points at nothing
        remove_shims(bin_dir)
        print(f"  missing  {target} (nothing to remove)")
        return 0
    if bundle_manifest(target) is None:
        print(f"  skipped  {target} is not an sbagents bundle", file=sys.stderr)
        return 1
    remove_aliases(bin_dir)
    remove_shims(bin_dir)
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
    mode.add_argument("--from-bundle", default="")
    p.add_argument("--release", default="")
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

    if args.release and (args.status or args.uninstall or args.list_payload or args.from_bundle):
        print("--release goes with --build-only or a plain install", file=sys.stderr)
        return 1
    source_root = Path(args.source_root).expanduser().resolve() if args.source_root else THIS_CHECKOUT
    bin_dir = Path(args.bin_dir or os.environ.get("SBAGENTS_INSTALL_BIN_DIR")
                   or Path.home() / ".local" / "bin").expanduser().absolute()
    try:
        if args.build_only:
            output = Path(args.output).expanduser().absolute() if args.output \
                else source_root / "tmp" / "sbagents" / NAME
            return do_build_only(source_root, output, args.release)
        if args.status:
            return do_status(source_root, bin_dir)
        if args.uninstall:
            return do_uninstall(bin_dir)
        if args.list_payload:
            return do_list_payload(source_root)
        from_bundle = Path(args.from_bundle).expanduser().absolute() if args.from_bundle else None
        return do_install(source_root, bin_dir, args.force, args.release, from_bundle)
    except InstallError as exc:
        print(f"sbagents-install: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
