# `sbagents`: the agent dashboard from any folder

## Goal

Today the agent dashboard only starts as `./sb agents` from a Sarban checkout. This feature adds one global command, `sbagents`, that opens the same dashboard from any folder, with no Sarban checkout in that folder. `sbagents` is a single executable file that carries its own copy of the dashboard code, so it also works when the checkout is moved or missing.

## Scope

In:
- The dashboard code (`scripts/sb-agents*`) stops assuming the current folder is the Sarban workspace.
- A launcher, `scripts/sbagents.py`, and a builder / installer, `scripts/sbagents-install.py` (`./sb agents-install`), that packs the dashboard into one executable file named `sbagents`.
- `sbagents` (dashboard), `sbagents cli …` (`./sb agents-cli`), `sbagents prs`, `sbagents jira`, `sbagents --version`, `sbagents --where`.
- A `./.sarban/` folder, made on demand in a folder that is not a Sarban workspace, for the dashboard's per-project temp files.
- Tests, README, `CLAUDE.md`, `docs/reference/sb-agents-code-map.md`.

Out:
- `./sb bg`, `./sb chain`, `./sb chain-watch` and every other `./sb` command. Chains are already global through `./sb chain-install`.
- Installing skills or hooks into other repos. The Sarban hooks and `CLAUDE.md` rules (auto-commit and so on) apply only to jobs whose folder is the Sarban workspace.
- Windows. Self-update of an installed `sbagents`.
- Moving any existing state file. Everything under `~/.claude/` stays where it is.

## Assumptions

- "A single executable file" means one self-contained file: a zip archive with a `#!/usr/bin/env python3` first line (Python's zipapp format) that holds the launcher and a copy of every file the dashboard needs. It is not a symlink into the checkout.
- The dashboard has many files that must exist on disk (tmux reads the `.conf` files, bash runs `sb-agents`, the helper starts itself as a subprocess). So the bundle unpacks itself once per version into the user's cache and runs from there. The unpacked code does not go in `./.sarban/`: that would copy 2 MB into every folder.
- "You continue to have access anyway" means the Sarban settings still apply. When the checkout the bundle was built from still exists, `sbagents` runs the live code from that checkout, so it is always current and reads the checkout's `.env` and `.claude/agent-categories.txt` exactly as `./sb agents` does. When the checkout is gone, `sbagents` runs its own copy and keeps settings in `~/.config/sarban/`.
- `./.sarban/` is for the dashboard's own per-project temp files. Today that is one thing: images pasted into the new-job prompt (`tmp/agent-images/` in the workspace). It is made only when something is first written, never just by opening the dashboard, and it holds a `.gitignore` containing `*` so the host repo's `git status` stays clean.
- Inside a Sarban workspace nothing moves: temp files stay in `tmp/`.
- Chain files stay in `<project>/docs/prompts/` and chain state in `<project>/tmp/chain-runs/`. `claude-chain`, `chain-watch` and `/feature-chain` already use those places from any repo, so the dashboard keeps them.
- The install target is `~/.local/bin/sbagents`, the same directory `./sb chain-install` uses.
- The chain does not run the real install. Chain steps may not write outside the workspace and temp dirs. The user runs `./sb agents-install` once at the end.
- `sbagents` needs `python3` 3.10 or newer and `bash` on `PATH`, the same as `./sb agents` today. macOS and Linux only.
- "The project" for `sbagents` is the folder it is started in. The dashboard already works this way (`Dashboard.project_dir = os.getcwd()`, dash pref `job_scope`).

## Repos and branches

Only the Sarban workspace repo, `/Users/andfaulkner/projects/ai-tools/sarban`. Work in place on the current branch (`main`). No worktree. Do not push. Do not open a PR.

## Commit format

`type(scope): description`, lines under 100 characters, no ticket ID, no `Co-Authored-By` or other trailers. Scope `agents`. Examples: `feat(agents): add the sbagents launcher and bundle builder`, `test(agents): cover the dashboard run from another folder`, `docs(agents): document sbagents`.

Other jobs share this working tree. Name your files on both commands: `git add -- <file>…` then `git commit -m "…" -- <file>…`. Never `git add -A`, `git add .`, `git commit -a` or a bare `git commit`.

## Design

### Words used below

- **Code root**: the folder that holds `scripts/sb-agents`. `WORKSPACE` in `scripts/sb-agents-helper.py` (`Path(__file__).resolve().parent.parent`). It is either a Sarban checkout or an unpacked bundle.
- **Checkout mode**: the code root is a Sarban checkout. This is `./sb agents`, and also `sbagents` when it runs the live checkout.
- **Bundle mode**: the code root is an unpacked bundle. It has the marker file `.sbagents-bundle.json` in its root (a copy of the bundle's manifest).
- **Project**: the folder the command is started in (`os.getcwd()`).

### What already works

`./sb agents` does not `cd`, and the dashboard already takes the project from `os.getcwd()` for the job list, new jobs, Devin sessions and the queue. Running `python3 /path/to/sarban/scripts/sb-agents-dash.py --render` from another folder works today. The places below are the ones that still assume the Sarban folder.

### Part 1: path independence (`scripts/sb-agents-helper.py`, `scripts/sb-agents-dash.py`, `scripts/sb-agents-chains.py`, `scripts/sb-agents-attach.py`)

All mode decisions come from the code's own location plus the marker file, never from an environment variable set by the launcher. The dashboard starts detached processes (the queue watcher, tmux panes, chain runners) and launches jobs that inherit its environment, so an env switch would leak or go missing.

`scripts/sb-agents-helper.py`, next to the `WORKSPACE` block:

| Add / change | What it does |
|---|---|
| `BUNDLE_MARKER = ".sbagents-bundle.json"` | Name of the marker file |
| `bundle_info()` | The marker's JSON as a dict when `WORKSPACE / BUNDLE_MARKER` exists and parses, else `None`. Cached |
| `config_dir()` | `$SBAGENTS_CONFIG_DIR`, else `${XDG_CONFIG_HOME:-~/.config}/sarban` |
| `workspace_env_path()` | `$SB_AGENTS_ENV_FILE` first, as now. Checkout mode: `WORKSPACE / ".env"`, as now. Bundle mode: `<source_root>/.env` when the manifest's `source_root` has that file, else `config_dir() / ".env"` |
| `CATEGORIES_FILE` | Checkout mode: unchanged. Bundle mode: `config_dir() / "agent-categories.txt"` when it exists, else the copy shipped in the bundle at `WORKSPACE / ".claude" / "agent-categories.txt"` |
| `is_sarban_workspace(path)` | True when `path/sb` and `path/scripts/sb-agents` are both files |
| `project_tmp_dir(project_dir=None, create=False)` | `<project>/tmp` when the project is a Sarban workspace, else `<project>/.sarban`. With `create=True` it makes the folder, and a newly made `.sarban` gets a `.gitignore` containing `*`. Never creates anything with `create=False` |
| `is_workspace_job(job)` | Scope root is `WORKSPACE_STR` when the current folder is inside the workspace (today's behaviour for every `./sb agents-cli` call), else the current folder. So `sbagents cli archive --older-than 30d` in another repo archives that repo's jobs, not Sarban's |
| `where` subcommand (`cmd_where`, `--json`) | Prints what this run resolved: code root, mode (`checkout` / `bundle`), bundle version, env file, categories file, project, project temp dir, config dir. `./sb agents-cli where` works too |
| `watcher_should_restart` | Returns False in bundle mode before it calls git (an unpacked bundle never changes in place and is not a git repo) |

`scripts/sb-agents-dash.py`:

| Where | Change |
|---|---|
| `AGENT_IMAGES_DIR` (module constant, `SCRIPT_DIR.parent / "tmp" / "agent-images"`) and `clipboard_image_to_file` | Replace the constant with `agent_images_dir(project_dir=None)` = `_helper.project_tmp_dir(project_dir or os.getcwd()) / "agent-images"`, resolved at paste time. `clipboard_image_to_file` makes the folder through `project_tmp_dir(..., create=True)` so `.sarban/.gitignore` is written. Update the comment block above it |
| `discover_skills`, `discover_skill_hints` | Default `project_dir` is the current folder, not `SCRIPT_DIR.parent`. `claude --bg` started in another repo sees that repo's skills, so the `/` completion must list those |
| `chain_launch_cmd` | The runner is `SCRIPT_DIR / "claude-chain"` (the one shipped with this code), not `<project>/scripts/claude-chain`, which does not exist in other repos |
| `_launch_chain_file`, `_action_chain_launcher` | `repo_root` comes from a new `project_root()` in `scripts/sb-agents-chains.py`, not bare `os.getcwd()` |
| `_action_pr_fix_loop` | Before launching, when the backend is Claude the skill is already known to exist. When it falls back to Devin and `<project>/.devin/skills/fix-pr-loop/SKILL.md` does not exist, flash `fix-pr-loop skill is not installed for this project (see the README: sbagents)` and launch nothing. In the Sarban workspace both exist, so nothing changes there |
| Help text and docstrings | Where a line says `./sb agents` as the only way to start it, leave it. Do not do a bulk rename |

`scripts/sb-agents-chains.py`: add `project_root(cwd=None)`, resolved the way `repo_root()` in `scripts/chain-watch.py` does it: `$CHAIN_ROOT`, else `git rev-parse --show-toplevel` (10 s timeout), else the current folder. Its `__main__` listing uses it too. This keeps the launcher's chain list and logs in the same project the runner will use when the dashboard is started in a subfolder of a repo.

`scripts/sb-agents-attach.py`: `capture_dir_from_env` default is `<code root>/tmp/attach-debug`. In bundle mode (marker file present in the code root) use `<code root>/../attach-debug`, so captures survive when old bundle versions are removed.

Audit: grep every `scripts/sb-agents*` file for `SCRIPT_DIR.parent`, `WORKSPACE`, `dirname(os.path.dirname(`, `"scripts"`, `"tmp"`, `"docs"`, `".claude"` and `".devin"`. For each hit decide: code-root relative and shipped in the bundle (fine), project relative (must use the current folder), or user-level (fine). List anything not covered above in the status section and fix it.

Do not edit `scripts/claude-chain` or `scripts/chain-watch.py`. They run this chain. If one of them seems to need a change, write it in the status section instead.

### Part 2: the launcher, `scripts/sbagents.py`

One Python file. It is run directly from a checkout (`python3 scripts/sbagents.py`) and is also the `__main__.py` of the bundle. Keep its syntax valid for Python 3.9 so it can print a clear message when `python3` is too old.

Commands:

```
sbagents [dashboard options]    the dashboard (= ./sb agents), e.g. sbagents --open <id>
sbagents cli <subcommand> ...   = ./sb agents-cli <subcommand> ...
sbagents prs [options]          = ./sb prs
sbagents jira [options]         = ./sb jira
sbagents --version              bundle version, build time, source checkout, commit
sbagents --where                the launcher file and which code it runs, then the helper's `where` output
sbagents --help | -h            usage
```

No arguments, or a first argument starting with `-` other than the three flags above, means the dashboard. Any other first word is an error with the usage text.

Choosing the code root, first match wins:

1. `$SBAGENTS_SOURCE`: `bundle` forces the bundle's own copy; `checkout` forces the source checkout (error when there is none); any other value is a path to a checkout.
2. The launcher is a plain file at `<root>/scripts/sbagents.py` with `<root>/scripts/sb-agents` beside it (symlinks resolved): run from `<root>`.
3. The launcher is a bundle and the manifest's `source_root` still has both `scripts/sb-agents` and `scripts/sbagents.py`: run from that checkout (live code).
4. Otherwise unpack the bundle if needed and run from the unpacked copy.

Then it replaces itself with the real command (`os.execv`), keeping the current folder and arguments:

- dashboard: `bash <root>/scripts/sb-agents dash <args>`
- `cli`: `bash <root>/scripts/sb-agents <args>`
- `prs`: `python3 <root>/scripts/sb-agents-dash.py --render --tab prs --prs-from-cache --expand-prs <args>`
- `jira`: `python3 <root>/scripts/sb-agents-dash.py --render --tab jira --jira-from-cache <args>`

Before that it checks that `python3` on `PATH` is 3.10 or newer and otherwise exits 1 with `sbagents needs python3 3.10 or newer on PATH (found X.Y)`.

Unpacking:

- Cache root: `$SBAGENTS_CACHE_DIR`, else `${XDG_CACHE_HOME:-~/.cache}/sarban/sbagents`.
- One folder per version: `<cache root>/v-<version>/`, laid out like a checkout (`scripts/…`, `docs/prompts/chain-step-preamble.md`, `.claude/agent-categories.txt`) plus the marker `.sbagents-bundle.json`, written last. A folder with the marker is complete and is reused as is.
- Unpack into `<cache root>/.tmp-<pid>-<random>/`, set each file's mode from the manifest, write the marker, then `os.rename` to the final name. If the final name appeared meanwhile (two starts at once), drop the temp folder and use the existing one. A final folder without a marker is a broken leftover: remove it and unpack again.
- Create folders with mode `0700`. Skip any archive name that is absolute or contains `..`.
- After a fresh unpack, keep the three newest `v-*` folders (by mtime) and delete older ones. Never touch anything that does not match `v-*`.

Finding its own archive: in a zipapp, `__file__` of `__main__` is `<archive>/__main__.py`. Check with `zipfile.is_zipfile`. It must work when started through a symlink and through a `PATH` lookup.

### Part 3: the builder and installer, `scripts/sbagents-install.py` (`./sb agents-install`)

```
./sb agents-install [--bin-dir DIR] [--force]      build, then copy to <bin-dir>/sbagents
./sb agents-install --build-only [--output PATH]   build only (default output: tmp/sbagents/sbagents)
./sb agents-install --status                       is it installed, which version, same as this checkout?
./sb agents-install --uninstall [--bin-dir DIR]    remove it
```

Other options: `--source-root DIR` (the checkout to pack and to record as `source_root`; default: the checkout this script is in; tests use a temp copy). `--bin-dir` defaults to `$SBAGENTS_INSTALL_BIN_DIR`, else `~/.local/bin`.

Bundle contents, as an explicit list of globs in the script:

- `scripts/sb-agents`, `scripts/sb-agents-*.py`, `scripts/sb-agents-*.conf`, `scripts/sb-agents-*.sh`
- `scripts/claude-chain`, `scripts/chain-watch.py`
- `docs/prompts/chain-step-preamble.md`
- `.claude/agent-categories.txt`

In the archive they sit under `payload/` with the same relative paths. The archive also has `__main__.py` (a copy of `scripts/sbagents.py`) and `manifest.json`:

```json
{"name": "sbagents", "format": 1, "version": "<first 16 hex of sha256>", "built_at": "<UTC ISO time>",
 "source_root": "/abs/path/to/checkout", "commit": "<short sha or ''>", "dirty": false,
 "files": [{"path": "scripts/sb-agents", "mode": 493}]}
```

`version` is a sha256 over the sorted payload (path, mode, bytes) plus the launcher's bytes, so the same tree always gives the same version. Write the zip with fixed timestamps. The output file starts with `#!/usr/bin/env python3\n` and has mode `0755`.

Install: write to a temp file in the bin dir, `chmod 755`, rename over the target. When the target exists and is not an sbagents bundle (not a zip whose `manifest.json` has `"name": "sbagents"`), refuse unless `--force`, which moves it aside as `sbagents.bak-<timestamp>`. Print a note when the bin dir is not on `PATH`, like `scripts/chain-install.sh` does. `--uninstall` removes only a file that is an sbagents bundle. `--status` prints the installed version and whether it equals what this checkout would build now, and exits 1 when it is missing or out of date.

`sb`: add an `agents-install)` case that execs `python3 "$SCRIPTS_DIR/sbagents-install.py" "$@"`, a help row next to `chain-install`, and `agents-install` in the list of commands that skip `check_setup` in `main()`.

### Where things live at run time

| What | Checkout mode | Bundle mode |
|---|---|---|
| Code | the checkout | `~/.cache/sarban/sbagents/v-<version>/` |
| `.env` (Jira, Slack, username) | `<checkout>/.env` | `<source_root>/.env` if it exists, else `~/.config/sarban/.env` |
| Categories | `<checkout>/.claude/agent-categories.txt` | `~/.config/sarban/agent-categories.txt` if it exists, else the shipped copy |
| Attach debug captures | `<checkout>/tmp/attach-debug/` | `~/.cache/sarban/sbagents/attach-debug/` |
| Pasted images | `<project>/tmp/agent-images/` in a Sarban workspace, else `<project>/.sarban/agent-images/` | same rule |
| Chain files, chain state | `<chain project>/docs/prompts/`, `<chain project>/tmp/chain-runs/` | same |
| Jobs, sidecar, prefs, caches | `~/.claude/…` as now | same |

## Steps

### Step 1: the dashboard code works from any folder

Delivers Part 1 and the helper's `where` subcommand, with tests.

Tests: a new `tests/sb-agents/test_anywhere.py` (unittest, same style as `tests/sb-agents/test_views.py`), driven by a new `tests/sb-agents/anywhere.test.ts` (same pattern as `tests/sb-agents/panel.test.ts`). Every test uses temp folders, sets `HOME`, `SB_AGENTS_DASH_PREFS`, `SBAGENTS_CONFIG_DIR` to temp paths, and never reads the real `~/.claude` or the checkout's real `.env`. Cover:

- Bundle mode, by copying `scripts/sb-agents-helper.py` and the files it loads into `<tmp>/scripts/` and writing a marker file: `bundle_info()`, the three `workspace_env_path()` cases (`SB_AGENTS_ENV_FILE`, `source_root/.env`, config dir), `CATEGORIES_FILE` with and without the override, `watcher_should_restart` False without calling git.
- Checkout mode is unchanged: `workspace_env_path()` is `WORKSPACE / ".env"`, `bundle_info()` is `None`.
- `project_tmp_dir`: `tmp` for a folder with `sb` and `scripts/sb-agents`, `.sarban` otherwise; nothing is created with `create=False`; `create=True` makes `.sarban/.gitignore` with `*` and does not rewrite an existing one.
- `is_workspace_job` from inside the workspace and from another folder.
- Dashboard: `agent_images_dir()` from another folder, `discover_skills()` default reads the current folder's `.claude/skills`, `chain_launch_cmd` points at `scripts/claude-chain` beside the dashboard, `project_root()` returns the git top level from a subfolder and the folder itself outside git, the fix-loop guard.
- A real run: from a temp folder, `python3 scripts/sb-agents-dash.py --render --jobs-dir …` with one seeded job whose `cwd` is that folder exits 0 and shows the job, and leaves no `.sarban` or `tmp` behind in that folder. `python3 scripts/sb-agents-helper.py where --json` from that folder reports `mode: checkout` and the temp folder as project.

Update the existing tests that pin the old behaviour (`tests/sb-agents/test_dash_run_chain.py` pins `<repo>/scripts/claude-chain`).

Checks:

```bash
python3 -m py_compile scripts/sb-agents-helper.py scripts/sb-agents-dash.py scripts/sb-agents-chains.py scripts/sb-agents-attach.py
npx vitest run --project sb-agents
npx vitest run --project claude-chain --project chain-watch
```

Every `npx vitest run …` command needs the Bash sandbox off. If a test there fails for a reason that has nothing to do with your change (read the failure to decide), note it in the status section and move on.

Leaves committed: the four scripts, the new and updated tests, a status section in this doc.

### Step 2: the launcher, the bundle and the installer

Delivers Parts 2 and 3: `scripts/sbagents.py`, `scripts/sbagents-install.py`, the `sb` changes, and tests.

Tests: a new Vitest project `sbagents` in `vitest.config.ts` (`include: ["tests/sbagents/*.test.ts"]`, `testTimeout: 60_000`), files under `tests/sbagents/`. Write them in TypeScript with `execa` like `tests/claude-chain/global.test.ts`, or as Python unittest files driven from a `.test.ts`; use `PYTHON` from `tests/python-bin.ts` to start Python. Every test builds from a temp "fake checkout" (a copy of the bundle's input files plus `scripts/sbagents.py` and an empty `sb` file, passed as `--source-root`), and sets `HOME`, `SBAGENTS_CACHE_DIR`, `SBAGENTS_CONFIG_DIR`, `SB_AGENTS_DASH_PREFS` and `--bin-dir` to temp paths. No test may write to the real `~/.local/bin`, `~/.cache`, `~/.config` or `~/.claude`. No test needs a terminal. Cover:

- Build: the output is executable, starts with the shebang, is a zip with `__main__.py`, `manifest.json` and every listed payload file; two builds of the same tree give the same `version`; changing one payload file changes it.
- `--version` and `--help` work on the bundle without unpacking anything.
- `SBAGENTS_SOURCE=bundle`: the first run unpacks to `<cache>/v-<version>/` with the marker and with the execute bit on `scripts/sb-agents`, `scripts/claude-chain` and `scripts/sb-agents-stash-editor.sh`; the second run reuses it; a folder without a marker is replaced; only the three newest `v-*` folders survive a fresh unpack and other folders are left alone.
- From a temp git repo that is not a Sarban workspace, with `SBAGENTS_SOURCE=bundle`: `sbagents --render --jobs-dir … --sidecar … --archive-dir …` shows a seeded job whose `cwd` is that repo; `sbagents cli list --json --jobs-dir …` lists it; `sbagents cli where --json` reports `mode: bundle`, a code root under the cache, and the env file `<fake checkout>/.env` when that file exists, else `<config dir>/.env`.
- Live checkout: a bundle built from the fake checkout runs the fake checkout's code (`cli where --json` reports `mode: checkout` and that root). After `scripts/sbagents.py` is removed from the fake checkout, or the whole fake checkout is removed, the same bundle runs its own copy. `SBAGENTS_SOURCE=checkout` then fails with a clear message. `SBAGENTS_SOURCE=<path>` picks that checkout.
- The bundle works when started through a symlink and when found on `PATH`.
- `python3 scripts/sbagents.py cli where --json` (no bundle) reports this checkout.
- Installer: install into a temp bin dir, `--status` (exit 0, "up to date"), change a payload file in the fake checkout and `--status` exits 1, `--uninstall` removes it, a foreign file at the target is refused without `--force` and moved aside with it.
- An unknown first word exits non-zero with the usage text.

If `python3` on the test machine's `PATH` is older than 3.10 while `PYTHON` is newer, put a temp dir with a `python3` symlink to `PYTHON` first on `PATH` for the runs.

Checks:

```bash
python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py
bash -n sb
npx vitest run --project sbagents
npx vitest run --project sb-agents --project sb-menu
./sb agents-install --build-only && python3 tmp/sbagents/sbagents --version
```

Leaves committed: the two new scripts, `sb`, `vitest.config.ts`, `tests/sbagents/`, a status section in this doc. `tmp/sbagents/` is gitignored and is not committed.

### Step 3: run it for real in a terminal, then write the docs

Delivers proof that the real curses dashboard works from the bundle in a folder that is not Sarban, fixes for whatever that shows, and the docs.

Real run, with the headless terminal `ht` (`/opt/homebrew/bin/ht`; needs the Bash sandbox off). `tests/sb-agents/ht_frames.py` has the pieces: `FrameEnv(root, jira_url).env()` gives an isolated environment (temp `HOME`, jobs dir, sidecar, shims for `claude` / `devin` / `gh`). Special keys are written `<Down>`, `<Enter>`, `<Home>`. Use `ht run --size 170x40 --env K=V … bash -c "…"`, `ht view <sid>`, `ht send --wait-idle 700ms <sid> <keys>`. Steps:

1. `./sb agents-install --bin-dir <tmp bin>` (a temp folder, not `~/.local/bin`).
2. Make a temp git repo with one commit, a `docs/prompts/demo-2026-11-30-prompt.md` chain file, and seeded jobs (some with `cwd` in that repo, one elsewhere).
3. From that repo, with the isolated environment plus `SBAGENTS_CACHE_DIR`, `SBAGENTS_CONFIG_DIR`, `SB_AGENTS_DASH_PREFS`, `SB_AGENTS_USAGE_POLL_SECS=0` and `SBAGENTS_SOURCE=bundle`, run `<tmp bin>/sbagents --jobs-dir … --sidecar … --archive-dir …` under `ht`, once with `SB_AGENTS_PANEL=0` and once with the panel on and a private socket (`SB_AGENTS_PANEL_SOCKET=sb-panel-test-<pid>`).
4. Check: the Jobs tab draws and lists only the repo's jobs; `*` shows all; `?` opens Help; `H` lists the demo chain; `n` opens the new-job editor and Esc leaves it; tabs `2`, `3`, `4` draw without a traceback; `q` quits and the terminal is restored. Nothing was created in the repo by opening and closing the dashboard (`git status --porcelain` is empty, no `.sarban`).
5. Repeat step 4's first check without `SBAGENTS_SOURCE` (live checkout mode).
6. Kill any `ht` sessions and private tmux servers you started.

Fix what breaks, add a test for each fix, and rerun the step 1 and step 2 checks for the files you touched.

Docs:

- `README.md`: a section after "Chains From Any Repo" named "The Dashboard From Any Folder": install, the commands, live checkout versus the bundled copy, `--where`, `.sarban/`, where settings live without a checkout, updating (`./sb agents-install` again), uninstall, and the limits (Sarban hooks and rules do not apply in other repos; `U` needs the `fix-pr-loop` skill installed for that project or user, with the `ln -s <checkout>/.devin/skills/fix-pr-loop ~/.claude/skills/fix-pr-loop` line).
- `CLAUDE.md`: a row for `./sb agents-install` in the command table, a short "The dashboard from any folder" section after "Chains from any repo", and the two new scripts in the directory tree.
- `docs/reference/sb-agents-code-map.md`: rows for `scripts/sbagents.py` and `scripts/sbagents-install.py`, the new helper functions, the `SBAGENTS_*` variables, the cache and config locations, and the tests.
- `CHANGELOG.md`: one line under `## Unreleased` › `### Features`, if `scripts/changelog.sh` leaves hand-written Unreleased lines alone (read it first; skip the changelog if it would be overwritten).

Checks:

```bash
npx vitest run --project sbagents --project sb-agents --project sb-menu
```

Leaves committed: fixes and their tests, the four docs, a status section in this doc with what was seen in the terminal.

### Step 4: check the whole feature

Run everything, compare with this plan, and write the final status.

```bash
python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py scripts/sb-agents-*.py
bash -n sb scripts/sb-agents
npx vitest run --project sbagents --project sb-agents --project sb-menu --project hooks --project statusline
npx vitest run --project claude-chain --project chain-watch      # sandbox off
./sb agents-install --build-only && python3 tmp/sbagents/sbagents --version
./sb agents-install --status --bin-dir "$(mktemp -d)"            # expected: not installed, exit 1
git status --short
```

Then, from a temp folder outside the workspace with temp `HOME`, cache and config dirs: run the built bundle with `SBAGENTS_SOURCE=bundle` for `--where`, `cli where --json`, `cli list --json --jobs-dir <temp>` and `--render --jobs-dir <temp>`, and once more without `SBAGENTS_SOURCE`.

Go through Scope, Assumptions and each Design table row and confirm each is done or say why not. Read the diff of the whole feature (`git log --oneline` from the commit before step 1) for leftovers: debug prints, real home paths in tests, files outside the plan. Small fixes are fine here; anything larger is reported, not attempted. Do not run the real install.

Leaves committed: any small fixes, and a "Final status" section in this doc that says what works, what does not, and the one command the user runs to install (`./sb agents-install`).

## Risks

- **A path assumption is missed.** The step 1 audit and the step 3 real run are there to find them. A missed one shows as a traceback or as a file written into the cache folder. Fix it under the Part 1 rules.
- **Tests touch the real home.** Every new test sets `HOME`, cache, config and bin dirs to temp paths. A test that needs the real `~/.claude` is wrong.
- **The helper is shared with the running chain.** `scripts/claude-chain` calls `sb-agents-helper.py launched-by set` when it launches each step. Keep the helper importable at every commit (`python3 -m py_compile`), and do not edit `scripts/claude-chain` or `scripts/chain-watch.py`.
- **Old bundle versions in use.** A queue watcher or a Devin tmux session started from one version keeps using that folder. Keeping three versions makes it unlikely that a folder in use is deleted. If it happens the next start of the dashboard recovers.
- **The embedded copy goes stale.** While the checkout exists `sbagents` runs live code, so the copy inside the installed file is only as new as the last `./sb agents-install`. `sbagents --version` and `./sb agents-install --status` show it. This is accepted.
- **The sandbox.** `ht`, tmux and every `npx vitest run …` command need the Bash sandbox off (PTYs, tmux sockets, `nohup`). Single-file runs such as `python3 tests/sb-agents/test_anywhere.py`, and the bundle's `--version`, `--where`, `cli` and `--render`, run inside it. Temp files go under `$TMPDIR`.
- **Other jobs share the tree.** If a file you need to change has someone else's uncommitted edits, leave it uncommitted, say so in your status section and carry on.

## Status


## Status — 2026-11-30 — step 1: dashboard code works from any folder

Done. Commits `318dbfe` (code + the updated chain-runner test) and `7d8b678` (new tests).

### What changed

`scripts/sb-agents-helper.py` (next to the `WORKSPACE` block, plus `where`):

| Name | Signature / value | Notes |
|---|---|---|
| `BUNDLE_MARKER` | `".sbagents-bundle.json"` | |
| `bundle_info()` | `() -> dict \| None` | `functools.lru_cache`; `None` when the marker is missing, unreadable, not JSON or not an object |
| `config_dir()` | `() -> Path` | `$SBAGENTS_CONFIG_DIR`, else `$XDG_CONFIG_HOME/sarban`, else `~/.config/sarban` |
| `is_sarban_workspace(path)` | `(path) -> bool` | `path/sb` and `path/scripts/sb-agents` both files |
| `bundle_source_root()` | `() -> Path \| None` | manifest `source_root` (new, not in the plan) |
| `settings_root()` | `() -> Path \| None` | `WORKSPACE` in checkout mode; in bundle mode `source_root` while it is still a workspace, else `None` (new) |
| `categories_file()` | `() -> Path` | the rule from the plan; `CATEGORIES_FILE = categories_file()` at import |
| `workspace_env_path()` | `() -> Path` | `SB_AGENTS_ENV_FILE`; checkout: `WORKSPACE/.env`; bundle: `<source_root>/.env` if it is a file, else `config_dir()/.env` |
| `project_tmp_dir(project_dir=None, create=False)` | `-> Path` | `<project>/tmp` in a workspace, else `<project>/.sarban`. `create=True` makes it; `.sarban/.gitignore` (`*\n`) is written when missing, never rewritten |
| `job_scope_root(cwd=None)` | `-> str` | `WORKSPACE_STR` when cwd is inside it, else cwd (new) |
| `is_workspace_job(job)` | `-> bool` | `job_in_dir(job, job_scope_root())` |
| `watcher_should_restart` | unchanged signature | returns False in bundle mode right after the reload-switch check, before mtime / compile / git |
| `where_info(cwd=None)` | `-> dict` | data behind `where` |
| `cmd_where(args)` / `where [--json]` | | `./sb agents-cli where` works (the bash entry passes it through) |

`where --json` keys, in order: `code_root`, `mode` (`"checkout"` / `"bundle"`), `bundle_version` (manifest `version` or `null`), `source_root` (manifest `source_root` or `null`), `env_file`, `categories_file`, `project` (`os.getcwd()`), `project_tmp_dir` (never created by `where`), `config_dir`. Plain `where` prints `key: value` lines, `-` for `null`.

`scripts/sb-agents-dash.py`: `AGENT_IMAGES_DIR` replaced by `agent_images_dir(project_dir=None)`; `clipboard_image_to_file()` with no `dest_dir` calls `project_tmp_dir(os.getcwd(), create=True)` first. `discover_skills` / `discover_skill_hints` default to `os.getcwd()`. `chain_launch_cmd(repo_root, path, stop_on_fail=True)` keeps its signature and returns `[str(SCRIPT_DIR / "claude-chain"), path, ...]`. `_launch_chain_file` and `_action_chain_launcher` use `_chains.project_root()`. New `LOOP_FIX_MISSING_MSG` and `loop_fix_devin_skill_installed(project_dir=None)`. `scripts/sb-agents-chains.py`: `project_root(cwd=None) -> str`, used by its `__main__` too. `scripts/sb-agents-attach.py`: `capture_dir_from_env` uses `<code root>/../attach-debug` when the marker is in the code root.

### Assumptions and departures

- `project_root` only runs `git rev-parse` when a `.git` (folder or file) exists in the folder or above it. Outside any repo it returns the folder with no subprocess. This keeps `test_dash_chain_launcher.py` unchanged: it mocks `Popen` around the whole launcher and asserts nothing is started. `CHAIN_ROOT` is `abspath`'d. The fallback folder is not resolved, so a test that patches `os.getcwd` still sees its own path. `SB_CHAIN_WATCH_ROOT` is not read, because `claude-chain` does not read it either.
- `_launch_chain_file` resolves the project after the two confirms, not before.
- The fix-loop guard covers all three `U` paths, not only `_action_pr_fix_loop`: the Jira card (`_action_jira_fix_loop` area), the PR diff modal (`_pr_diff_fix_loop`) and the PR rows. All three had the same Devin fallback. It also applies when Devin is forced (`devin=True`). In the Sarban workspace `.devin/skills/fix-pr-loop/SKILL.md` exists, so nothing changes there.
- `--render` lists every project's jobs, as before (it never applied `job_scope`). The real-run test checks that the seeded job shows. It does not check that other jobs are hidden.

### Audit (`SCRIPT_DIR.parent`, `WORKSPACE`, `dirname(os.path.dirname(`, `"scripts"`, `"tmp"`, `"docs"`, `".claude"`, `".devin"` in `scripts/sb-agents*`)

- Code-root relative and shipped, fine: `WORKSPACE`, `SCRIPT_DIR`, `HELPER_PATH`, the shipped categories copy, the panel / tmux confs, the stash editor, the Devin status line, the attach script path.
- Project relative, already right: `sb-agents-chains.py` `docs/prompts` and `tmp/chain-runs` (built from `repo_root`), `chain_launch_log` and `list_chain_files` in the dash (same), `effort_settings_files` (uses `Path.cwd()`).
- User level, fine: every `Path.home() / ".claude" / ...` constant in helper, dash, jira, views and awake.
- Fixed beyond the plan: the Slack sign-in (`_slack_signin_claude`) ran `claude mcp login` with `cwd=_helper.WORKSPACE_STR`. In bundle mode that is the cache folder. It now uses `settings_root() or os.getcwd()`, which is still `WORKSPACE` in checkout mode.
- Left as is: `ensure_queue_watcher` starts the watcher with `cwd=str(WORKSPACE)`. That is the code root, which always exists, and queued jobs launch with their own recorded `cwd`. Fine in both modes.
- Not changed: `scripts/sb-agents` (bash) has no `where` line in its header help. Step 3's docs can add one. `scripts/claude-chain` and `scripts/chain-watch.py` need nothing for this step.

### Checks

- `python3 -m py_compile` on the four scripts: OK.
- `python3 tests/sb-agents/test_anywhere.py`: 44 tests, OK.
- `npx vitest run --project sb-agents`: 228 passed, 8 failed, all in `tests/sb-agents/unit.test.ts`: cursor navigation (`decode_csi_arrow("[1;2C")`), four Jira tab suites, Shift-N CSI-u, Ctrl-R rename and `_action_new_job` (`SPLITS_CAT`, a source-text grep that no longer matches). The same 8 fail on a clean `git archive HEAD` copy, so they were broken before this step. A first run also had one flaky extra failure that did not repeat.
- `npx vitest run --project claude-chain --project chain-watch`: 54 passed.
- `~/.config/sarban` was not created. The tests left nothing in the checkout.

### For step 2

- The launcher must write the marker `.sbagents-bundle.json` into the unpacked root (`<cache>/v-<version>/`). Its JSON needs at least `version` and `source_root`. The helper reads nothing else from it.
- `sbagents cli where --json` goes through `bash <root>/scripts/sb-agents where --json`. That already works from any folder.
- The unpacked tree must contain `scripts/sb-agents-jira.py` (the helper loads it lazily) and `.claude/agent-categories.txt` (the shipped categories copy). Both are on the plan's bundle list.

## Status — 2026-11-30 — step 2: launcher, bundle and installer

Done. Commits `5cb1209` (`scripts/sbagents.py`, `scripts/sbagents-install.py`, `sb`) and `b48b74d` (`tests/sbagents/sbagents.test.ts`, the `sbagents` project in `vitest.config.ts`).

### What was built

- `scripts/sbagents.py` (mode 755, parses under Python 3.9): the commands, code-root order, exec targets and unpack rules from Part 2. `--version` and `--help` read only the manifest, so they never unpack and skip the `python3` check. An unknown first word exits 2 with the usage on stderr. `--where` prints `launcher:`, `kind:` (`bundle` / `plain file`), `runs:` and `because:`, a blank line, then execs `bash <root>/scripts/sb-agents where <rest of args>`.
- `scripts/sbagents-install.py` (mode 755): `--build-only [--output]`, install, `--status`, `--uninstall`, `--source-root`, `--bin-dir`, `--force`, `-h`. Bundle is shebang + zip (fixed 1980 timestamps), entries `__main__.py`, `manifest.json`, `payload/<path>`; 18 payload files from this checkout. Manifest fields as in the plan.
- `sb`: `agents-install)` case, help row after `chain-install`, and `agents-install` in the `check_setup` skip list.

### Assumptions

- File modes are stored as `0o755` (any execute bit) or `0o644`, so the version does not depend on the builder's umask.
- `dirty` looks only at the bundled files and `scripts/sbagents.py` (`git status --porcelain -- <those paths>`). `commit` is `''` and `dirty` false when `--source-root` is not the top of a git repo (the tests' fake checkout).
- Rule 3 and `SBAGENTS_SOURCE=checkout` need both `scripts/sb-agents` and `scripts/sbagents.py` in `source_root`. `SBAGENTS_SOURCE=<path>` needs only `scripts/sb-agents`. `SBAGENTS_SOURCE=bundle` from the plain `scripts/sbagents.py` is an error (there is no archive to unpack).
- A reused `v-*` folder gets its mtime bumped, so pruning keeps the version in use.
- `--build-only` without `--output` writes to `<source root>/tmp/sbagents/sbagents` (the same as the plan's default when `--source-root` is not given).
- Install always rewrites the target, even at the same version. `--uninstall` on a foreign file prints `skipped` and exits 1; on a missing file it exits 0.
- The helper's global options come before the subcommand: `sbagents cli --jobs-dir J list --json`, not `cli list --json --jobs-dir J` (argparse in `sb-agents-helper.py`). The tests use that order.

### Checks

- `python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py`: OK. `/usr/bin/python3` (3.9.6) parses `scripts/sbagents.py`.
- `bash -n sb`: OK.
- `npx vitest run --project sbagents`: 18 passed.
- `npx vitest run --project sb-agents --project sb-menu`: 247 passed, 9 failed, all in `tests/sb-agents/unit.test.ts`. 8 are the ones step 1 recorded as already broken. The 9th (`SGR mouse decoding`, 32 s under load) passes when run alone (`-t "SGR mouse"`): a timeout flake. No step 2 file is involved.
- `./sb agents-install --build-only && python3 tmp/sbagents/sbagents --version`: built 18 files, version `d9e2d08e350ce99c`.

### Hand run outside the workspace

From `$TMPDIR/sba-hand.00pP/proj` (empty), with `HOME`, `SBAGENTS_CACHE_DIR`, `SBAGENTS_CONFIG_DIR` in that temp folder and an empty `--jobs-dir`. The project folder was still empty afterwards.

`SBAGENTS_SOURCE=bundle python3 <workspace>/tmp/sbagents/sbagents cli --jobs-dir $T/jobs where --json`:

```json
{
  "code_root": "/private/tmp/claude-501/sba-hand.00pP/cache/v-d9e2d08e350ce99c",
  "mode": "bundle",
  "bundle_version": "d9e2d08e350ce99c",
  "source_root": "/Users/andfaulkner/projects/ai-tools/sarban",
  "env_file": "/Users/andfaulkner/projects/ai-tools/sarban/.env",
  "categories_file": "/private/tmp/claude-501/sba-hand.00pP/cache/v-d9e2d08e350ce99c/.claude/agent-categories.txt",
  "project": "/private/tmp/claude-501/sba-hand.00pP/proj",
  "project_tmp_dir": "/private/tmp/claude-501/sba-hand.00pP/proj/.sarban",
  "config_dir": "/tmp/claude-501/sba-hand.00pP/config"
}
```

The same without `SBAGENTS_SOURCE`:

```json
{
  "code_root": "/Users/andfaulkner/projects/ai-tools/sarban",
  "mode": "checkout",
  "bundle_version": null,
  "source_root": null,
  "env_file": "/Users/andfaulkner/projects/ai-tools/sarban/.env",
  "categories_file": "/Users/andfaulkner/projects/ai-tools/sarban/.claude/agent-categories.txt",
  "project": "/private/tmp/claude-501/sba-hand.00pP/proj",
  "project_tmp_dir": "/private/tmp/claude-501/sba-hand.00pP/proj/.sarban",
  "config_dir": "/tmp/claude-501/sba-hand.00pP/config"
}
```

`config_dir` is not passed through `realpath`, so it shows `/tmp/...` while the other paths show `/private/tmp/...`. This is cosmetic and comes from step 1's `config_dir()`.

### For step 3

- Build and install into a temp bin dir (never `~/.local/bin`):
  `BIN=$(mktemp -d); ./sb agents-install --bin-dir "$BIN"` (it prints a PATH note, which is expected).
- Run with temp state: `HOME=… SBAGENTS_CACHE_DIR=… SBAGENTS_CONFIG_DIR=… SB_AGENTS_DASH_PREFS=… SBAGENTS_SOURCE=bundle "$BIN/sbagents" --jobs-dir … --sidecar … --archive-dir …`. Drop `SBAGENTS_SOURCE` for live checkout mode.
- `"$BIN/sbagents" --where` shows which code a run uses. `"$BIN/sbagents" cli --jobs-dir … list --json` lists jobs.
- `./sb agents-install --status --bin-dir "$BIN"` should say `up to date`. `--uninstall --bin-dir "$BIN"` removes it.
- `scripts/claude-chain` and `scripts/chain-watch.py` needed no change.

## Status — 2026-11-30 — step 3: real terminal run and docs

Done. Commits `1e41d8c` (fix + test), `dc7bae7` (`where` row in the `scripts/sb-agents` help), `aedf027` (README, `CLAUDE.md`, code map, changelog).

### Setup

- `ht` is installed (`/opt/homebrew/bin/ht`). tmux is on `PATH`.
- `./sb agents-install --bin-dir $TMPDIR/sba3.*/bin` (temp folder). It printed the PATH note, as expected.
- Temp git repo `demo-repo` (two commits), `docs/prompts/demo-2026-11-30-prompt.md` (two steps), three jobs: `cafe0001` with `cwd` = the repo, `cafe0002` with `cwd` = `demo-repo/docs`, `cafe0003` in another folder.
- Each run: `ht run --size 170x40` with `FrameEnv(...).env()` plus temp `HOME`, `SBAGENTS_CACHE_DIR`, `SBAGENTS_CONFIG_DIR`, `SB_AGENTS_DASH_PREFS`, `SB_AGENTS_USAGE_POLL_SECS=0`, a private `SB_AGENTS_PANEL_SOCKET=sb-panel-test-<pid>`, and `--jobs-dir`, `--sidecar`, `--archive-dir` with temp paths.
- Assumption: `FrameEnv` sets `SB_AGENTS_JOBS_DIR`, `SB_AGENTS_SIDECAR` and `SB_AGENTS_ARCHIVE_DIR`, and in `resolve_paths` those env vars beat the `--jobs-dir` / `--sidecar` / `--archive-dir` flags. The first run therefore showed `0/0 jobs` (it read `FrameEnv`'s empty jobs dir). That is existing behaviour, not a bundle bug. The later runs drop those three vars and pass the flags.

### Terminal checks

| Check | Bundle, `SB_AGENTS_PANEL=0` | Bundle, panel on | Live checkout |
|---|---|---|---|
| Jobs tab draws, lists only the repo's jobs | pass: `2/2 jobs · demo-repo`, alpha + beta | pass (same) | pass (same) |
| `*` shows all | pass: `3/3 jobs · all projects`, adds `Other folder job`; `*` again goes back | pass | pass |
| `?` opens Help | pass (`Keyboard shortcuts 1-36/193`) | pass | not repeated (plan asks only the first check) |
| `H` lists the demo chain | pass: `Demo Widget Plan  2 steps  not run` | pass | — |
| `n` opens the new-job editor, Esc leaves it | pass | pass | — |
| Tabs `2`, `3`, `4` draw, no traceback | pass: PRs (`gh shim: blocked`), Jira (`No Jira credentials`), Docker (`daemon not reachable`) | pass | — |
| `q` → `y` quits, terminal restored | pass: screen cleared, `EXIT=0`, stderr empty | pass: tmux printed `[exited]`, `EXIT=0`, the private tmux server was gone | pass |
| Repo untouched after open / close | pass: `git status --porcelain --ignored` empty, no `.sarban` | pass | pass |

Also seen:

- `sbagents --where` live: `kind: bundle`, `runs: <checkout>`, `because: source checkout (live code)`, `mode: checkout`. With `SBAGENTS_SOURCE=bundle`: `runs: <cache>/v-<version>`, `mode: bundle`, `env_file: <checkout>/.env`, `categories_file: <cache copy>`, `project_tmp_dir: demo-repo/.sarban` (not created).
- `sbagents prs` and `sbagents jira` from the bundle in the repo: exit 0 with the "no cache yet" lines. `--version` shows the version, build time, source and commit.
- Only `v-*` folders appeared in the cache; `~/.config/sarban` (the temp config dir) stayed empty; the temp `HOME` got only `.claude/` and the shim log.

### Fixed

- **Chain launch left `tmp/` in the repo's git status.** `H` → Enter → `y` in bundle mode ran the bundled `claude-chain` (the `claude` shim got `--bg --name Demo Widget Plan [1/2] Step one …`). The shim exits 1, so the runner stopped before `ensure_state_dir` wrote `tmp/chain-runs/.gitignore`, but the dash had already made `tmp/chain-runs/logs/` and its launch log. `git status` showed `?? tmp/`. `chain_launch_log` now writes the same `*` `.gitignore` in `tmp/chain-runs/` when it is missing (never rewrites one). Tests: `test_state_dir_gets_the_runners_gitignore`, `test_existing_gitignore_is_left_alone` in `tests/sb-agents/test_dash_run_chain.py`. Rerun with the reinstalled bundle (`v-82a79011e36ce0a0`): `Chain started: … → tmp/chain-runs/logs/…`, `git status --porcelain` empty.

### Checks

- `python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py scripts/sb-agents-*.py`: OK.
- `bash -n scripts/sb-agents`: OK.
- `python3 tests/sb-agents/test_dash_run_chain.py`: 19 tests, OK.
- `npx vitest run --project sbagents --project sb-agents --project sb-menu`: 266 passed, 8 failed, all in `tests/sb-agents/unit.test.ts`. They are the same 8 that step 1 found already broken on a clean `HEAD` (cursor navigation, four Jira tab suites, Shift-N CSI-u, Ctrl-R rename, `_action_new_job` `SPLITS_CAT`). The first run also had the `SGR mouse` timeout flake (32 s) that step 2 saw; it passed on the rerun and alone.

### Cleanup

All six `ht` sessions I started were stopped and removed, and their private tmux sockets (`sb-panel-test-<pid>` and `-devin`) killed. `sb-agents` and `sb-agents-ui` were not touched. Other `sb-panel-test-*` socket files in `/private/tmp/tmux-501/` come from earlier Vitest runs and were left alone.

### Still open / for step 4

- In bundle mode the categories file is the shipped copy (or `~/.config/sarban/agent-categories.txt`) even while the source checkout exists, but `.env` comes from the source checkout. This matches the plan's table but is uneven. Step 4 can decide whether `categories_file()` should also use `settings_root()`.
- `SB_AGENTS_JOBS_DIR` and friends beat the matching flags (`resolve_paths`). Not changed; worth knowing for anyone driving the dash in tests.
- The 8 `unit.test.ts` failures predate this feature.
- `scripts/claude-chain` and `scripts/chain-watch.py` needed no change.
- The chain file under `docs/prompts/` and `tmp/` stay uncommitted.

## Final status — 2026-11-30

**The feature works.** `sbagents` builds into one executable file. It opens the dashboard, the CLI and the PR and Jira printouts from any folder. It runs the live checkout while that exists, else its own copy unpacked into the cache. It leaves nothing in the folder it runs in. Step 4 needed no code fixes. The only open items are the 8 old `unit.test.ts` failures and two small quirks listed under "Does not work / open".

### Checks (run by step 4, not copied from earlier steps)

| Check | Result |
|---|---|
| `python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py scripts/sb-agents-*.py` | OK |
| `bash -n sb scripts/sb-agents` | OK |
| `npx vitest run --project sbagents --project sb-agents --project sb-menu --project hooks --project statusline` | 302 passed, 8 failed, all in `tests/sb-agents/unit.test.ts` (cursor navigation, four Jira tab suites, `_action_new_job`, Ctrl-R rename, Shift-N CSI-u). The same 8 also fail on a `git archive 1925054` copy (the commit before step 1), along with 4 more that fail there only because that copy has no git data. They predate this feature |
| `npx vitest run --project claude-chain --project chain-watch` | 54 passed |
| `./sb agents-install --build-only && python3 tmp/sbagents/sbagents --version` | built 18 files, version `3b8436355e5bf76e`, commit `0a8a444` |
| `./sb agents-install --status --bin-dir "$(mktemp -d)"` | `missing …/sbagents` plus the PATH note, exit 1 (expected) |
| `git status --short` | clean |
| Real home | `~/.cache/sarban`, `~/.config/sarban` and `~/.local/bin/sbagents` do not exist |

### Hand run from outside the workspace

From an empty `$TMPDIR/sba4.*/proj`, with temp `HOME`, `SBAGENTS_CACHE_DIR`, `SBAGENTS_CONFIG_DIR`, `SB_AGENTS_DASH_PREFS`, and temp `--jobs-dir` / `--sidecar` / `--archive-dir` holding one job (`cafe4001`, `cwd` = that folder):

| Command | `SBAGENTS_SOURCE=bundle` | No `SBAGENTS_SOURCE` |
|---|---|---|
| `--where` | `kind: bundle`, `runs: <cache>/v-3b8436355e5bf76e`, `mode: bundle`, `env_file: <checkout>/.env`, categories = the cached copy | `kind: bundle`, `runs: <checkout>`, `because: source checkout (live code)`, `mode: checkout` |
| `cli where --json` | `mode: bundle`, `code_root` under the temp cache, `project` = the temp folder | `mode: checkout`, `code_root` = this checkout |
| `cli --jobs-dir … list --json` | lists `cafe4001`, exit 0 | same |
| `--render --jobs-dir …` | shows `Step four demo job`, exit 0 | same |

Afterwards the project folder was empty: no `.sarban`, no `tmp`. The cache held only `v-3b8436355e5bf76e`. The config dir was empty.

### Plan items, one by one

Scope:
- Dashboard code stops assuming the cwd is Sarban: done (Part 1 below; `RealRunTests.test_render_from_another_folder`).
- Launcher and builder / installer packing one `sbagents` file: done (`scripts/sbagents.py`, `scripts/sbagents-install.py`; `tests/sbagents/sbagents.test.ts` "writes an executable zipapp…").
- `sbagents`, `cli`, `prs`, `jira`, `--version`, `--where`: done (`command_for`, `cmd_version`, `main`). `prs` / `jira` were checked by hand in step 3. The tests cover `--version`, `--where`, `cli` and `--render`.
- `./.sarban/` made on demand: done (`project_tmp_dir`; `ProjectTmpDirTests`, `DashboardPathTests.test_clipboard_paste_makes_sarban_with_gitignore`).
- Tests, README, `CLAUDE.md`, code map: done. The changelog line is in too.
- Out of scope, left alone: `sb bg` / `chain` / `chain-watch`, hooks in other repos, Windows, self-update, moving state. `scripts/claude-chain` and `scripts/chain-watch.py` are unchanged (`git diff 1925054 HEAD -- scripts/claude-chain scripts/chain-watch.py` is empty).

Assumptions:
- Zipapp with the shebang, not a symlink: done (`build_bytes`; the zipapp test).
- Unpacks once per version into the user cache, not `.sarban`: done (`unpack`; "unpacks once per version…").
- Live checkout while it exists, else own copy with settings in `~/.config/sarban`: done (`choose_root`, `workspace_env_path`, `categories_file`; "runs the source checkout while it exists, else its own copy", "falls back to its own copy when the whole checkout is gone").
- `.sarban/` holds only pasted images, is made only on write, and has a `*` `.gitignore`: done (as above).
- Nothing moves inside a workspace: done (`ProjectTmpDirTests.test_workspace_uses_tmp`, `CheckoutModeTests`).
- Chain files and state stay in the project's `docs/prompts/` and `tmp/chain-runs/`: done (`project_root`, `chain_launch_log`; `ProjectRootTests`, `test_state_dir_gets_the_runners_gitignore`).
- Install target `~/.local/bin`: done (`main` default `--bin-dir`).
- The chain did not run the real install: confirmed (real home checked above).
- Needs `python3` 3.10+ and `bash`: done (`check_tools`; "refuses to start when python3 on PATH is too old").
- The project is the cwd: done (`where_info`, `job_scope_root`).

Part 1 helper table:
- `BUNDLE_MARKER`, `bundle_info()`: `test_bundle_info_reads_the_marker`, `test_unreadable_marker_is_checkout_mode`.
- `config_dir()`: `test_config_dir_defaults_to_xdg`.
- `workspace_env_path()`: `test_env_file_from_override`, `_from_source_root`, `_from_config_dir_without_source_env`, `_when_source_is_gone`, `CheckoutModeTests.test_env_file_is_the_checkout_env`.
- `CATEGORIES_FILE`: `test_categories_shipped_copy`, `test_categories_override_in_config_dir`, `test_categories_file_is_the_checkout_copy`.
- `is_sarban_workspace`: `test_this_checkout_is_a_workspace`, `test_only_sb_or_only_scripts_is_not_a_workspace`.
- `project_tmp_dir`: `ProjectTmpDirTests` (5 tests).
- `is_workspace_job`: `WorkspaceJobScopeTests`.
- `where` / `cmd_where`: `test_where_from_another_folder`, `test_where_plain_text`, `test_where_through_the_bash_entry_point`.
- `watcher_should_restart`: `test_watcher_never_restarts_and_never_calls_git`, `test_watcher_check_still_reaches_git_in_checkout_mode`.

Part 1 dash table:
- `agent_images_dir` / `clipboard_image_to_file`: `test_agent_images_dir_from_another_folder`, `_in_a_workspace`, `test_clipboard_paste_makes_sarban_with_gitignore`.
- `discover_skills` / `discover_skill_hints`: `test_discover_skills_reads_the_current_folder`.
- `chain_launch_cmd`: `test_chain_runner_is_beside_the_dashboard`.
- `_launch_chain_file`, `_action_chain_launcher` use `project_root()`: done in code. The function is covered by `ProjectRootTests`. The calls were exercised by hand in step 3 (`H`).
- `_action_pr_fix_loop` guard: `FixLoopGuardTests` (3 tests). It covers all three `U` paths.
- Help text not bulk-renamed: confirmed in the diff.
- `sb-agents-chains.py` `project_root`: `ProjectRootTests` (4 tests).
- `sb-agents-attach.py` capture dir: `test_attach_captures_beside_the_versions`, `test_attach_captures_in_checkout_tmp`.

Part 2 launcher: the command set, the code-root order 1–4, the exec targets, the python check, the unpack rules (temp folder + rename, marker written last, broken leftover replaced, `0700`, `..` skipped, three newest `v-*` kept) and finding its own archive through a symlink and `PATH`. All done in `scripts/sbagents.py`. Covered by the 14 launcher tests in `tests/sbagents/sbagents.test.ts` ("unpacks once per version…", "keeps the three newest v-* folders…", "finds its own archive either way", "an unknown first word…").

Part 3 installer: build, `--build-only [--output]`, `--status`, `--uninstall`, `--source-root`, `--bin-dir`, `--force`, the payload globs, the manifest fields, the deterministic version, fixed zip times, the shebang and `0755`, the atomic install, refusing a foreign file, the PATH note, and the `sb` case, help row and `check_setup` skip. All done. Tests: "gives the same version…", "installs, reports status, notices a change and uninstalls", "leaves a foreign file alone unless --force…", "./sb agents-install is wired and skips the setup check".

Runtime-location table: every row matches the hand run above and `where_info`.

### Diff review (`git diff 1925054 HEAD`, 18 files)

- No debug prints, `breakpoint`s or TODOs in the changed scripts.
- No real home paths in the tests. The one `Path.home()` in `test_anywhere.py` (`test_config_dir_defaults_to_xdg`) only compares a path, and `HOME` is a temp folder there.
- Every test points `HOME`, the cache, config and bin dirs and the dash prefs at temp folders (`box()` in `sbagents.test.ts`; the module setup and `RealRunTests` in `test_anywhere.py`). The "./sb agents-install is wired" test runs only `--help`.
- Every changed file is one the plan names. The changelog line is the plan's optional item.
- The docs (README section, `CLAUDE.md` row / section / tree, code map rows) match the code.

### Does not work / open

- The 8 `unit.test.ts` failures above predate this feature and were not fixed here.
- In bundle mode, while the source checkout still exists, `.env` comes from the checkout but the categories come from the shipped copy (or `~/.config/sarban/agent-categories.txt`). This is what the plan's table says, so it was left as is. To make it consistent, `categories_file()` could check `settings_root()` first. That is a one-line change, but it changes the plan, so it is left for the user to decide.
- Cosmetic: `config_dir` and the launcher's `runs:` line are not passed through `realpath`, so on macOS they print `/tmp/...` where the other lines print `/private/tmp/...`.
- `--render` in a temp `HOME` still calls the real `devin` CLI if one is installed. That is existing dashboard behaviour (it lists Devin sessions). In the sandbox its network calls were refused, which did no harm.
- `SB_AGENTS_JOBS_DIR` and the other env vars beat `--jobs-dir` and the matching flags (`resolve_paths`). This is existing behaviour, noted by step 3.

### Assumptions made in step 4

- The "Step 4" check list ran with Vitest outside the sandbox, as the plan says.
- Failures that also happen on the commit before step 1 count as pre-existing, not as failures of this feature.
- No small fix was worth making: nothing found was a bug.

### Install it for real

```bash
./sb agents-install
```

Then check it from another folder:

```bash
cd ~ && sbagents --where
```

It should print `kind: bundle` and `runs: /Users/andfaulkner/projects/ai-tools/sarban` (live code). If `sbagents` is not found, add `~/.local/bin` to your `PATH`; the installer prints the line to use.
