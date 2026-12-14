#!/usr/bin/env python3
"""sbagents: the agent dashboard (./sb agents) from any folder.

This file runs two ways:
  - straight from a Sarban checkout: python3 scripts/sbagents.py ...
  - as __main__.py of the single-file bundle that ./sb agents-install builds.

It picks a code root (a checkout, or the bundle's copy unpacked into the
user's cache), then execs the real command there, keeping the current folder
and the arguments. Plan: docs/todos/todo-sbagents-global-executable.md.

Keep the syntax valid for Python 3.9, so an old python3 still gets a clear
message instead of a SyntaxError.
"""

import json
import os
import secrets
import shutil
import subprocess
import sys
import zipfile

MIN_PYTHON = (3, 10)
MARKER = ".sbagents-bundle.json"
KEEP_VERSIONS = 3
# Words that go to scripts/sarban-project.sh: they work on the current folder.
PROJECT_COMMANDS = ("setup", "git", "status", "branches", "changes", "pull",
                    "regenerate-context")
# Words that run the chain runner and its watcher shipped in the code root.
CHAIN_COMMANDS = ("chain", "chain-watch")

USAGE = """\
sbagents: the Sarban agent dashboard, from any folder

Usage:
  sbagents [dashboard options]    the dashboard (= ./sb agents), e.g. sbagents --open <id>
  sbagents cli <subcommand> ...   = ./sb agents-cli <subcommand> ... (sbagents cli help)
  sbagents prs [options]          = ./sb prs
  sbagents jira [options]         = ./sb jira
  sbagents setup [options]        set up Sarban in this folder, or run it again
                                  (sbagents setup -h for the options)
  sbagents git <cmd> [args]       git across a polyrepo workspace's repos
  sbagents status | branches | changes | pull
                                  short for sbagents git <cmd>
  sbagents regenerate-context     rebuild a polyrepo workspace's repo details and map
  sbagents chain <file> [options] run a chain file (= claude-chain; sbagents chain --help)
  sbagents chain-watch <cmd> ...  launch a chain detached and watch it (= chain-watch)
  sbagents install [--bin-dir DIR] [--force]
                                  install this file as <bin-dir>/sbagents and sarban,
                                  with claude-chain and chain-watch beside them
                                  (default ~/.local/bin); only the built file does this
  sbagents --version              bundle version, release, build time, source checkout, commit
  sbagents --where                the launcher file and which code it runs
  sbagents --help | -h            this text

`sarban` is the same command: ./sb agents-install links it beside sbagents.

Environment:
  SBAGENTS_SOURCE      bundle | checkout | <path to a Sarban checkout>
  SBAGENTS_CACHE_DIR   where the bundle unpacks (default ~/.cache/sarban/sbagents)
  SBAGENTS_CONFIG_DIR  settings when the checkout is gone (default ~/.config/sarban)
"""


class LaunchError(Exception):
    pass


# ── Where this launcher is ──────────────────────────────────────────────────


def own_archive():
    """The bundle file this launcher runs from, or None for a plain file.

    In a zipapp __file__ is <archive>/__main__.py. The archive path is what
    the shell passed (a symlink or a PATH hit is fine: zipfile follows it)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.isfile(here) and zipfile.is_zipfile(here):
        return here
    return None


def read_manifest(archive):
    with zipfile.ZipFile(archive) as zf:
        return json.loads(zf.read("manifest.json").decode("utf-8"))


def is_checkout(root, need_launcher=False):
    if not root:
        return False
    scripts = os.path.join(root, "scripts")
    if not os.path.isfile(os.path.join(scripts, "sb-agents")):
        return False
    return not need_launcher or os.path.isfile(os.path.join(scripts, "sbagents.py"))


def plain_checkout_root():
    """<root> when this file is <root>/scripts/sbagents.py beside sb-agents."""
    real = os.path.realpath(os.path.abspath(__file__))
    scripts = os.path.dirname(real)
    if os.path.basename(real) != "sbagents.py" or os.path.basename(scripts) != "scripts":
        return None
    root = os.path.dirname(scripts)
    return root if is_checkout(root) else None


# ── Unpacking ───────────────────────────────────────────────────────────────


def cache_root():
    env = os.environ.get("SBAGENTS_CACHE_DIR")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "sarban", "sbagents")


def safe_rel(path):
    """True for a relative archive path with no '..' part."""
    if not path or path.startswith("/") or os.path.isabs(path) or "\\" in path:
        return False
    return ".." not in path.split("/")


def prune_versions(root, keep=KEEP_VERSIONS):
    """Keep the newest `keep` v-* folders (by mtime). Touch nothing else."""
    found = []
    for name in os.listdir(root):
        path = os.path.join(root, name)
        if name.startswith("v-") and os.path.isdir(path) and not os.path.islink(path):
            try:
                found.append((os.stat(path).st_mtime, path))
            except OSError:
                pass
    found.sort(reverse=True)
    for _mtime, path in found[keep:]:
        shutil.rmtree(path, ignore_errors=True)


def unpack(archive, manifest):
    """Return the unpacked code root for this bundle, unpacking it if needed."""
    version = str(manifest.get("version") or "")
    if not version or not safe_rel(version):
        raise LaunchError("the bundle's manifest has no usable version")
    root = cache_root()
    os.makedirs(root, mode=0o700, exist_ok=True)
    final = os.path.join(root, "v-" + version)
    if os.path.isfile(os.path.join(final, MARKER)):
        # Reused: bump its mtime so pruning keeps the version in use.
        try:
            os.utime(final)
        except OSError:
            pass
        return final
    if os.path.lexists(final):
        # No marker: a broken leftover from an interrupted unpack.
        if os.path.isdir(final) and not os.path.islink(final):
            shutil.rmtree(final)
        else:
            os.remove(final)

    tmp = os.path.join(root, ".tmp-%d-%s" % (os.getpid(), secrets.token_hex(4)))
    os.mkdir(tmp, 0o700)
    try:
        with zipfile.ZipFile(archive) as zf:
            for entry in manifest.get("files") or []:
                rel = entry.get("path", "")
                if not safe_rel(rel):
                    continue
                dest = os.path.join(tmp, *rel.split("/"))
                os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
                with open(dest, "wb") as fh:
                    fh.write(zf.read("payload/" + rel))
                os.chmod(dest, int(entry.get("mode", 0o644)) & 0o777)
        with open(os.path.join(tmp, MARKER), "w") as fh:
            json.dump(manifest, fh, indent=2)
            fh.write("\n")
        try:
            os.rename(tmp, final)
        except OSError:
            # Another start finished first: use its copy.
            shutil.rmtree(tmp, ignore_errors=True)
            if not os.path.isfile(os.path.join(final, MARKER)):
                raise
            return final
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    prune_versions(root)
    return final


# ── Choosing the code root ──────────────────────────────────────────────────


def choose_root():
    """(root, how) for this run. `how` is a short reason for --where."""
    archive = own_archive()
    manifest = read_manifest(archive) if archive else None
    source = (manifest or {}).get("source_root") or ""
    plain = None if archive else plain_checkout_root()
    if not archive and not plain:
        raise LaunchError("cannot find scripts/sb-agents beside this launcher "
                          "(%s)" % os.path.abspath(__file__))

    forced = os.environ.get("SBAGENTS_SOURCE", "")
    if forced == "bundle":
        if not archive:
            raise LaunchError("SBAGENTS_SOURCE=bundle needs the built sbagents file "
                              "(./sb agents-install), not scripts/sbagents.py")
        return unpack(archive, manifest), "bundle copy (SBAGENTS_SOURCE=bundle)"
    if forced == "checkout":
        if plain:
            return plain, "checkout (SBAGENTS_SOURCE=checkout)"
        if is_checkout(source, need_launcher=True):
            return source, "source checkout (SBAGENTS_SOURCE=checkout)"
        raise LaunchError("SBAGENTS_SOURCE=checkout, but the checkout this bundle was built "
                          "from is gone (%s)" % (source or "none recorded"))
    if forced:
        path = os.path.abspath(os.path.expanduser(forced))
        if not is_checkout(path):
            raise LaunchError("SBAGENTS_SOURCE=%s is not a Sarban checkout "
                              "(no scripts/sb-agents there)" % forced)
        return path, "checkout from SBAGENTS_SOURCE"

    if plain:
        return plain, "checkout this launcher is in"
    if is_checkout(source, need_launcher=True):
        return source, "source checkout (live code)"
    return unpack(archive, manifest), "bundle copy (source checkout not found)"


# ── Checks before exec ──────────────────────────────────────────────────────


def check_tools():
    """python3 on PATH must be new enough, and bash must exist."""
    py = shutil.which("python3")
    if not py:
        raise LaunchError("sbagents needs python3 %d.%d or newer on PATH (found none)" % MIN_PYTHON)
    if os.path.realpath(py) == os.path.realpath(sys.executable):
        found = tuple(sys.version_info[:2])
    else:
        try:
            out = subprocess.run(
                [py, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                capture_output=True, text=True, timeout=20,
            ).stdout.strip()
            found = tuple(int(x) for x in out.split("."))
        except (OSError, ValueError, subprocess.SubprocessError):
            found = (0, 0)
    if found < MIN_PYTHON:
        raise LaunchError("sbagents needs python3 %d.%d or newer on PATH (found %s)"
                          % (MIN_PYTHON + (".".join(str(x) for x in found) or "?",)))
    if not shutil.which("bash"):
        raise LaunchError("sbagents needs bash on PATH")


# ── Commands ────────────────────────────────────────────────────────────────


def cmd_version():
    archive = own_archive()
    if not archive:
        print("sbagents (not bundled): %s" % (plain_checkout_root() or os.path.abspath(__file__)))
        return 0
    m = read_manifest(archive)
    commit = m.get("commit") or "-"
    if m.get("dirty"):
        commit += " (dirty)"
    print("sbagents %s" % m.get("version", "?"))
    print("release: %s" % (m.get("release") or "-"))
    print("built:  %s" % m.get("built_at", "-"))
    print("source: %s" % (m.get("source_root") or "-"))
    print("commit: %s" % commit)
    return 0


INSTALL_USAGE = """\
Usage: sarban install [--bin-dir DIR] [--force]

Installs this file as <bin-dir>/sbagents, with sarban linked to it, and writes
the claude-chain and chain-watch shims beside it (they run sbagents chain and
sbagents chain-watch). A claude-chain or chain-watch that is not our shim is kept.
  --bin-dir DIR  where they go (default: $SBAGENTS_INSTALL_BIN_DIR, else ~/.local/bin)
  --force        move aside an sbagents or sarban there that is not ours, as
                 <name>.bak-<time>
"""


def install_command(args):
    """The command that installs this bundle: the installer of its own unpacked
    copy, run with --from-bundle <this file>. Raises LaunchError on bad use."""
    archive = own_archive()
    if not archive:
        raise LaunchError("install works on the built sarban file; in a Sarban checkout "
                          "run ./sb agents-install")
    passed = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--force":
            passed.append(arg)
        elif arg == "--bin-dir":
            if i + 1 >= len(args) or not args[i + 1]:
                raise LaunchError("install: --bin-dir needs a folder")
            passed += [arg, args[i + 1]]
            i += 1
        elif arg.startswith("--bin-dir="):
            passed.append(arg)
        else:
            raise LaunchError("install: unknown option %s\n\n%s" % (arg, INSTALL_USAGE))
        i += 1
    root = unpack(archive, read_manifest(archive))
    installer = os.path.join(root, "scripts", "sbagents-install.py")
    if not os.path.isfile(installer):
        raise LaunchError("this bundle has no scripts/sbagents-install.py")
    return ["python3", installer, "--from-bundle", os.path.realpath(archive)] + passed


def command_for(root, args):
    scripts = os.path.join(root, "scripts")
    sb_agents = os.path.join(scripts, "sb-agents")
    dash = os.path.join(scripts, "sb-agents-dash.py")
    if args and args[0] == "cli":
        return ["bash", sb_agents] + args[1:]
    if args and args[0] in PROJECT_COMMANDS:
        return ["bash", os.path.join(scripts, "sarban-project.sh")] + args
    if args and args[0] == "chain":
        return ["bash", os.path.join(scripts, "claude-chain")] + args[1:]
    if args and args[0] == "chain-watch":
        return ["python3", os.path.join(scripts, "chain-watch.py")] + args[1:]
    if args and args[0] == "prs":
        return ["python3", dash, "--render", "--tab", "prs", "--prs-from-cache",
                "--expand-prs"] + args[1:]
    if args and args[0] == "jira":
        return ["python3", dash, "--render", "--tab", "jira", "--jira-from-cache"] + args[1:]
    return ["bash", sb_agents, "dash"] + args


def in_git_work_tree(cwd):
    """True when `cwd` is inside a git work tree, asked the way claude-chain
    asks (git rev-parse --show-toplevel)."""
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd,
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return top.returncode == 0 and bool(top.stdout.strip())


def setup_root(root, cwd):
    """The root of the folder Sarban set up that covers `cwd` (setup state),
    or None when there is none or the state cannot be read."""
    helper = os.path.join(root, "scripts", "sb-agents-helper.py")
    try:
        out = subprocess.run(["python3", helper, "setup", "state", "--json", "--dir", cwd],
                             capture_output=True, text=True, timeout=30)
        state = json.loads(out.stdout) if out.returncode == 0 else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(state, dict):
        return None
    if state.get("kind") != "project" or state.get("status") != "done":
        return None
    return state.get("root") or None


def chain_env(root, env=None, cwd=None):
    """The environment for `sarban chain` / `sarban chain-watch`.

    The runner's project is CHAIN_ROOT, else the git repository it runs in,
    else the current folder. Outside any git repository (a polyrepo root, or a
    folder below it) that would be wherever the user stands, so CHAIN_ROOT is
    set to the set-up root instead: the folder the dashboard's Chains button
    uses. A CHAIN_ROOT the caller set is kept. CHAIN_CMD names `sarban chain`
    in the runner's resume hints when no claude-chain is on PATH."""
    env = dict(os.environ if env is None else env)
    cwd = cwd or os.getcwd()
    if not env.get("CHAIN_ROOT") and not in_git_work_tree(cwd):
        found = setup_root(root, cwd)
        if found:
            env["CHAIN_ROOT"] = found
    if not env.get("CHAIN_CMD") and not shutil.which("claude-chain") and shutil.which("sarban"):
        env["CHAIN_CMD"] = "sarban chain"
    return env


def main(argv):
    args = list(argv)
    first = args[0] if args else ""
    if first in ("--help", "-h"):
        sys.stdout.write(USAGE)
        return 0
    if first == "--version":
        return cmd_version()
    known = ("cli", "prs", "jira", "install") + PROJECT_COMMANDS + CHAIN_COMMANDS
    if first and not first.startswith("-") and first not in known:
        sys.stderr.write("sbagents: unknown command: %s\n\n%s" % (first, USAGE))
        return 2
    if first == "install" and len(args) > 1 and args[1] in ("-h", "--help"):
        sys.stdout.write(INSTALL_USAGE)
        return 0

    try:
        check_tools()
        if first == "install":
            # Always this file's own copy: never a source checkout's installer.
            cmd = install_command(args[1:])
            os.execvp(cmd[0], cmd)
        root, how = choose_root()
    except LaunchError as exc:
        sys.stderr.write("sbagents: %s\n" % exc)
        return 1
    except OSError as exc:
        sys.stderr.write("sbagents: %s\n" % exc)
        return 1

    if first == "--where":
        archive = own_archive()
        print("launcher:  %s" % os.path.realpath(archive or os.path.abspath(__file__)))
        print("kind:      %s" % ("bundle" if archive else "plain file"))
        print("runs:      %s" % root)
        print("because:   %s" % how)
        print("")
        sys.stdout.flush()
        cmd = ["bash", os.path.join(root, "scripts", "sb-agents"), "where"] + args[1:]
    else:
        cmd = command_for(root, args)
    try:
        if first in CHAIN_COMMANDS:
            os.execvpe(cmd[0], cmd, chain_env(root))
        os.execvp(cmd[0], cmd)
    except OSError as exc:
        sys.stderr.write("sbagents: cannot run %s: %s\n" % (cmd[0], exc))
        return 1
    return 1  # not reached


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
