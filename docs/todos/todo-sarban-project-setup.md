# Sarban setup in any folder, and an install that needs no checkout

## Goal

Today Sarban is only set up by `./sb setup` inside a Sarban checkout, and the only way to get the `sarban` command is to clone the repo and run `./sb agents-install`. This feature lets a person install `sarban` from a GitHub release, run it in any folder, and press a **Setup** button in the dashboard to set that folder up: either as a **single repo** (Sarban's settings, skills, agents and rules on top of one codebase) or as a **polyrepo workspace** (a folder that holds several cloned repos plus the generated map of how they connect, like the Sarban checkout itself). Setup stays optional: the dashboard keeps working in a folder that was never set up. A folder that was set up shows **Rerun setup** instead.

## Scope

In:
- A Setup button in the dashboard: in the empty job area, on the Models row left of `⛓ Chains`, in the `≡` menu and in the right-click menu on empty space.
- A choice between single repo (default) and polyrepo, a warning when polyrepo is picked in a folder that looks like one codebase, and a confirm with a description before a rerun.
- `scripts/setup/setup-single.sh`, `scripts/setup/setup-polyrepo.sh` and a small dispatcher, `scripts/setup/setup-project.sh`. The parts of `scripts/setup/setup.sh` they reuse move into library files that `setup.sh` also sources.
- Reuse of settings from the Sarban directory, one prompt per value. Never any use of the repos in the Sarban directory.
- A record of the setup in the folder, so the dashboard knows the folder is set up and which type it is.
- `sarban setup`, `sarban git …` and `sarban regenerate-context` from the command line.
- A release package on GitHub (the `sarban` bundle, `install.sh`, checksums), a release workflow, and one published release.
- Tests for all of it, README, `CLAUDE.md`, `docs/reference/sb-agents-code-map.md`, `.claude/rules/setup-script.md`.

Out:
- Sarban's hooks (`scripts/hooks/*`) in other folders. They stay tied to the Sarban checkout.
- The status line, `setup-coworkers.sh`, `migrate-repos.sh` and `setup-git-credentials.sh` in the new scripts. Their paths point into the code root, which moves with each bundle version.
- `./sb ticket`, `./sb worktree`, `./sb standup`, `./sb post-pr`, `./sb what-next`, `./sb docker-monitor` outside the Sarban checkout.
- Windows. Self-update of an installed `sarban` (running `install.sh` again updates it).
- Merging to `main` or opening a PR.

## Assumptions

- "The sarban directory" is the Sarban checkout whose settings apply: `settings_root()` in `scripts/sb-agents-helper.py` (the checkout the code runs from, or the checkout a bundle was built from while it still exists). With a release install there is none; then the settings to reuse come from `~/.config/sarban/.env` (`config_dir()`), if that file exists.
- A set-up folder keeps its own settings in `<root>/.sarban/.env` (mode 0600), not in `<root>/.env`: an existing repo usually has its own `.env`. The dashboard reads that file when it exists. `.sarban/` already ignores itself with a `.gitignore` holding `*`, so tokens are never committed.
- The setup record is `<root>/.sarban/setup.json`. It is per developer, like `.env`.
- The setup root: the nearest folder at or above the current one that has `.sarban/setup.json` (never `$HOME` or `/`). With no record, a single-repo setup uses the git top level of the current folder (the current folder when it is not in a git repo), and a polyrepo setup uses the current folder.
- Inside a Sarban checkout (the current folder or one above it has `sb` and `scripts/sb-agents`) the button runs that checkout's own `./sb setup`. No type is asked. It counts as set up when `.claude/selected-repos.txt` exists there.
- "A layer of AI tools" for a folder means copies of chosen skills, agents and rules under `<root>/.claude/` (the **kit**), plus a rule file `.claude/rules/sarban.md` that tells Claude what the layer is. Claude Code loads `.claude/rules/*.md` by itself, so an existing `CLAUDE.md` is never edited.
- The code stays in one place (the checkout or the unpacked bundle). A set-up folder holds only settings, the record, the kit and generated context. So a polyrepo workspace has no `./sb`; its commands are `sarban …`.
- A rerun keeps the type. It never deletes a repo or a file the user edited.
- Steps that call `claude -p` (CLAUDE.md, repo details, one-liners, integration map) ask first, because they use the user's account in the user's own repo.
- The release is `v0.2.0`, tagged on the `sarban-setup` branch. The user said to publish a real release and allowed pushes (2026-12-13). Only the release step pushes.
- The GitHub repo is `andfaulkner/sarban`, public, so the install needs no login.
- bash 4 or newer is needed for setup, as for `./sb setup` today. `install.sh` itself runs on bash 3.2.

## Repos and branches

Only the Sarban workspace repo, `/Users/andfaulkner/projects/ai-tools/sarban`. Work in place on the current branch, `sarban-setup`. No worktree. Steps 1 to 11 do not push. Step 12 pushes the branch and the tag `v0.2.0`. No PR.

## Commit format

`type(scope): description`, lines under 100 characters, no ticket ID, no `Co-Authored-By` or other trailers. Scopes: `setup` for the scripts, `agents` for the dashboard and its helper, `package` for the bundle, installer and release. Examples: `refactor(setup): move the discovery functions into _discovery.sh`, `feat(agents): add the Setup button to the Models row`, `test(setup): cover a rerun of the single-repo setup`.

Other jobs share this working tree. Name your files on both commands: `git add -- <file>…` then `git commit -m "…" -- <file>…`. Never `git add -A`, `git add .`, `git commit -a` or a bare `git commit`. Never `git stash`.

## Design

### Words used below

- **Code root**: the folder that holds `scripts/` (a Sarban checkout, or an unpacked bundle). In bash: `SB_CODE_ROOT`. In the helper: `WORKSPACE`.
- **Root**: the folder being set up. In bash: `WORKSPACE` (the name the reused functions already use).
- **Sarban dir**: see Assumptions.
- **Kind**: `checkout` (inside a Sarban checkout), else `project`. **Type**: `single` or `polyrepo` (a `project` only).
- **Kit**: the Claude Code files setup copies into a root.

### Facts about the code as it is (checked 2026-12-13)

- `scripts/setup/setup.sh` (1408 lines) holds everything between section comments such as `# ─── Phase 0: Environment setup` and `# ─── Coworkers setup`. `tests/setup-env/unit.test.ts` (line 139) and `tests/discover-repos/unit.test.ts` (line 55) cut functions out of `setup.sh` with `awk` between those comments. `tests/clone-repos/unit.test.ts` sources `setup-clone-repos.sh`.
- `setup.sh` computes `WORKSPACE` from its own location. `setup-clone-repos.sh`, `setup-plugins.sh`, `setup-git-credentials.sh`, `generate-missing-claude-md.sh`, `generate-repo-oneliners.sh` and `generate-integration-map.sh` only compute it when `WORKSPACE` is unset, so they follow a caller. `regenerate-context.sh` (line 19) and `sb-git` (line 19) always compute it. `setup-coworkers.sh` ignores a caller's value.
- `load_org_repo_list` in `_github-utils.sh` caches in `$WORKSPACE/tmp/` and uses `stat -f %m`, which only works on macOS.
- `setup-clone-repos.sh` line 162 clones `git@${GITHUB_HOST:-github.com}:${ORG_NAME}/${repo}.git` into `$WORKSPACE/repos/$repo`, and `clone_additional_repos` returns at once unless the mode is `interactive`.
- `generate_integration_map` needs `$WORKSPACE/.claude/agents/integration-finder.md`.
- The generators' prompts name files relative to the workspace (`.claude/selected-repos.txt`), so `claude -p` must run with the root as the current folder. Claude Code refuses writes under `.claude/`, which is why they write a temp file in the root and move it.
- Dashboard rows (constants in `prs_fetch.py`): `MODELS_Y = 3` is the Models row, `ROWS_Y = 10` the first job row. `dash_draw.py` lines 415-439 draw `≡` (`MENU_LABEL`, `_menu_span`) at the right edge and `⛓ Chains` (`CHAINS_LABEL`, `_chains_span`) one blank cell left of it, both `C_DIM | A_REVERSE`, each only when it starts right of `rx + 2`. They are appended to `topbar`, which becomes `self._topbar_items` (tuples `(x0, x1, method name)`). Lines 443-466 draw the focused one in `C_CYAN | A_REVERSE | A_BOLD` from a dict of labels by method name. `TOPBAR_RIGHT_ACTIONS` in `dash_input.py` (line 544) lists the right-edge methods for the vertical focus moves; the tooltip code reads `_topbar_items` at lines 408 and 439.
- Keys with `_topbar_focus` set are in `dash_keys_mouse.py` lines 244-286 (Enter runs the method). The Models-row click loop is lines 631-639. `_right_click` (lines 764-810) opens the row's `.` menu on a job row and `_global_menu()` on empty space. `_global_menu` (lines 812-837) builds its list from `global_action_entries` (`side_panel.py` line 217). An entry is `(label, key hint, method name, args)`.
- The Jobs tab draws nothing when there are no rows. Enter then calls `_enter_job`, which returns at once (`dash_queue_open.py` line 6).
- `_confirm(title, items, max_show=10)` (`dash_draw_rows.py` line 518): y / n, Esc cancels, Enter does nothing. `_bg_dialog` (`dash_stuck.py` line 355) is the model for a list of choices with a default. `_terminal_released()` (`dash_queue_open.py` line 892) is the one place that leaves curses; `_slack_signin_claude` (`dash_settings_tags_slack.py` lines 629-660) shows how to run a program on the terminal with it, handle Ctrl-C and wait for Enter.
- Colours are in `prefs.py` (`_init_colors`, line 788). No pair has a blue background. `C_QUEUE` and `queue_header_attr()` show how a pair with a fallback is done.
- `workspace_env_path()` in the helper (line 151): `$SB_AGENTS_ENV_FILE`, else `<code root>/.env` in a checkout, else the bundle's source `.env`, else `config_dir()/.env`.
- The helper loads `sb-agents-sidekick.py` and `sb-agents-turns.py` as modules (`_sidekick_module`, `_turns_module`). `sb-agents-sidekick.py` (`file_state`, `install`) is the model for copying files and tracking them by sha256. `CODE_FILES` in `sb-agents-dash.py` (line 201) lists the modules the "new code" check watches.
- Dashboard unit tests build a `Dashboard` with `tj.make_dash(tab=dash.TAB_JOBS)` (`tests/sb-agents/test_dash_jira.py` line 78). `tests/sb-agents/test_dash_chain_entry.py` is the model for a button test. A `test_*.py` runs through its own `*.test.ts` (see `anywhere.test.ts`) or an `it` in `unit.test.ts`; it must print `OK` on stderr. PTY tests (`integration_*.py`, under `ht`) do not run inside the Bash sandbox.
- `scripts/sbagents-install.py` packs the files in `PAYLOAD_GLOBS`; every glob must match. `tests/sbagents/sbagents.test.ts` builds a fake checkout by repeating those globs by hand (`PAYLOAD_RE`, `PAYLOAD_EXTRA`).
- `package.json` is version `0.1.0`. The tag `v0.1.0` exists; there is no GitHub release and no release workflow. `.github/workflows/sb-agents-tests.yml` is the only workflow.

### Part 1: library files cut from `setup.sh`

Move, without changing behaviour, into files under `scripts/setup/` that `setup.sh` sources in this order. Keep each section comment line with its functions.

| File | Holds |
|---|---|
| `_ui.sh` | the colour variables, `info` / `warn` / `error` / `ok`, `prompt_env_value`, and new `ask_yes_no PROMPT DEFAULT` and `ask_line PROMPT DEFAULT` (see below) |
| `_settings.sh` | `setup_env`; new `import_settings` (Part 3) |
| `_deps.sh` | `check_dependencies`, `install_pinchtab`, `parse_remote` |
| `_discovery.sh` | the `DIR_*` arrays, `_record_repo`, `discover_from_repos_dir`, `discover_from_external`, `discover_repos`, `verify_github_repos`, `detect_backups`, `extract_description` |
| `_selection.sh` | `load_previous_selections`, `interactive_select`, `select_with_gum`, `select_with_bash`, `prompt_custom_repos`, `integrate_cloned_repos` |
| `_context.sh` | `generate_context_file`, `generate_repo_list`, `generate_base_branches`, `generate_skills`, `generate_repo_details`, `generate_additional_directories` |
| `_statusline.sh` | `setup_statusline` |

`setup.sh` keeps the bash 4 guard, its variables, the `source` lines, `setup_coworkers`, `maybe_migrate_repos` and `main`. `./sb setup` must behave exactly as before.

Variables every library reads, with the defaults `setup.sh` sets:

| Variable | Default in `setup.sh` | Meaning |
|---|---|---|
| `SB_CODE_ROOT` | the folder above `scripts/` | where Sarban's own files are |
| `WORKSPACE` | `$SB_CODE_ROOT` | the root being set up |
| `CLAUDE_DIR` | `$WORKSPACE/.claude` | |
| `SB_ENV_FILE` | `$WORKSPACE/.env` | the settings file |
| `SB_ENV_EXAMPLE` | `$SB_CODE_ROOT/.env.example` | |
| `SB_TMP_DIR` | `$WORKSPACE/tmp` | caches (`REPO_CACHE_DIR`) |
| `SB_EXCLUDE_ROOTS` | empty | newline-separated folders; `_record_repo` skips a path equal to one or inside one |
| `SB_SETUP_DEFAULTS` | unset | `1`: `ask_yes_no` and `ask_line` return their default without reading |

Replace every `$WORKSPACE/.env` in `scripts/setup/*.sh` with `$SB_ENV_FILE` and `$WORKSPACE/tmp` with `$SB_TMP_DIR`. `_github-utils.sh`: read the cache file's age with `stat -f %m "$f" 2>/dev/null || stat -c %Y "$f"`. `setup-clone-repos.sh`: build the clone URL from `SB_CLONE_URL_TEMPLATE` (default `git@{host}:{org}/{repo}.git`; `{host}`, `{org}`, `{repo}` are replaced), and when `SB_SETUP_CLONE` holds a comma-separated list, clone exactly those names with no browser, in any mode. `setup-plugins.sh`: read the plugin list from `SB_PLUGIN_SETTINGS` (default `$WORKSPACE/.claude/settings.json`) and pass `SB_PLUGIN_SCOPE` (default `project`). `generate-missing-claude-md.sh`: split the per-repo body into `generate_claude_md_for DIR NAME`, which `generate_missing_claude_md` calls.

Update `tests/setup-env/unit.test.ts` and `tests/discover-repos/unit.test.ts` to source the new files instead of cutting `setup.sh` with `awk`. Update `.claude/rules/setup-script.md` to say where the functions live.

### Part 2: the data layer, `scripts/sb-agents-setup.py`

Curses-free, stdlib only, loaded by the helper as `_setup_module()` (the way `_sidekick_module` is). Every function takes what it needs as arguments (`cwd`, `code_root`, `home`), so tests pass temp folders. The helper exposes it as the `setup` subcommand (`./sb agents-cli setup …`, `sarban cli setup …`).

```
RECORD_REL = ".sarban/setup.json"      ENV_REL = ".sarban/.env"
find_checkout(cwd)        -> Path | None   nearest folder at or above cwd with sb and scripts/sb-agents
find_record(cwd, home)    -> (root, record) | None   nearest .sarban/setup.json at or above cwd; never home or /
new_root(cwd, type)       -> Path          single: git top level of cwd, else cwd; polyrepo: cwd
state(cwd, home)          -> dict          see below
codebase_signs(path)      -> [str]         why the folder looks like one codebase; [] when it does not
rerun_lines(state)        -> [str]         the description of a rerun (see Part 6)
setup_argv(code_root, state, type, confirmed_codebase=False) -> [str]
read_record(root) / write_record(root, type, **fields)
settings_source(settings_root, config_dir) -> Path | None
project_env(cwd, home)    -> Path | None   <root>/.sarban/.env of a set-up project when the file exists
kit_groups(code_root, type) / kit_install(code_root, root, type, groups, values) / kit_status(code_root, root)
git_exclude(root, paths)                   writes the marked block in .git/info/exclude
```

`state()` returns `{"kind": "checkout" | "project", "status": "none" | "done", "type": "single" | "polyrepo" | None, "root": "<abs path>", "record": {...} | None, "label": "Setup" | "Rerun setup"}`. A checkout is found first; its status is `done` when `<checkout>/.claude/selected-repos.txt` exists. Else a record gives `done`, its type and its root. Else `none`, with `root` the folder a single-repo setup would use.

`codebase_signs(path)` is deterministic and reads only names, never file contents:
- `path` is inside a git work tree (`.git` in `path`, or `git -C path rev-parse --show-toplevel` succeeds): "it is a git repository" / "it is inside the git repository <top>".
- a build file in `path`: `package.json`, `pyproject.toml`, `setup.py`, `requirements.txt`, `Cargo.toml`, `go.mod`, `pom.xml`, `build.gradle`, `build.gradle.kts`, `Gemfile`, `composer.json`, `Makefile`, `CMakeLists.txt`, `mix.exs`, `Package.swift`, `deno.json`, or any `*.sln` / `*.csproj`: "it has <name>".
- a folder `src`, `lib` or `app` in `path` that holds at least one file: "it has a <name>/ folder with files".
- five or more files in `path` itself with a source extension (`.py .js .ts .tsx .jsx .go .rs .java .rb .php .c .cc .cpp .h .cs .swift .kt .sh`): "it has N source files".
A folder that is empty, or holds only `repos/`, `.sarban/`, `.claude/`, `CLAUDE.md`, `README*`, `docs/`, dot files, or sub-folders that are each their own git repo, gives `[]`.

The record (`version` 1):

```json
{"version": 1, "type": "single", "root": "/abs/path", "created_at": "2026-12-13T10:00:00Z",
 "updated_at": "2026-12-13T10:00:00Z", "runs": 1,
 "sarban": {"version": "<bundle version or 'checkout'>", "release": "v0.2.0", "code_root": "/abs"},
 "settings_source": "/abs/.env",
 "base_branch": "main",
 "kit": {"groups": ["core", "sidekick"], "files": {".claude/rules/sarban.md": {"sha256": "…"}}},
 "git_exclude": true,
 "repos": ["a", "b"]}
```

`write_record` keeps `created_at`, bumps `runs`, and writes through a temp file and `os.replace`. It makes `.sarban/` with the `*` `.gitignore` (`project_tmp_dir(root, create=True)` already does this).

Subcommands of `setup` in the helper: `state [--json] [--dir D]`, `signs [--json] [--dir D]`, `rerun-text [--dir D]`, `settings-source`, `record --root R --type T [--base-branch B] [--groups a,b] [--git-exclude 0|1] [--repos a,b] [--settings-source P]`, `kit-groups --type T [--json]`, `kit-install --root R --type T --groups a,b [--set KEY=VALUE…]`, `kit-status --root R`, `exclude --root R`. `where_info()` gains `setup` (`<status> <type> <root>`).

The dashboard's settings: `workspace_env_path()` gains one rule after `$SB_AGENTS_ENV_FILE`: when `project_env(os.getcwd(), Path.home())` gives a file, use it. Keep the lookup cheap (cache the answer for a few seconds; give the dashboard a way to drop the cache after a setup run).

### Part 3: the kit

`scripts/setup/kit.json` lists the groups. Each group: `id`, `title` (one line shown in the prompt), `types`, `default` per type, `required`, and `files`: `{"src": "<path in the code root>", "dest": "<path in the root>"}`; a `src` that is a folder is copied whole (symlinks followed, `__pycache__`, `node_modules`, `tests` and dot folders skipped). A `src` ending in `.tmpl` is a template: `{{BASE_BRANCH}}`, `{{TYPE}}`, `{{DATE}}`, `{{ROOT_NAME}}` are replaced (`--set`).

| Group | Types | Default | Files |
|---|---|---|---|
| `core` | both | required | `scripts/setup/templates/rule-sarban-single.md.tmpl` or `rule-sarban-polyrepo.md.tmpl` → `.claude/rules/sarban.md` |
| `sidekick` | both | yes | `.claude/agents/sidekick.md`, `.claude/rules/sidekick.md` |
| `chains` | both | yes | skills `create-chain`, `feature-chain` |
| `pr` | both | yes | skills `commit`, `create-pr`, `review-pr`, `fix-pr-checks`, `fix-pr-loop` (also to `.devin/skills/fix-pr-loop`, which the dashboard's `U` needs for Devin) |
| `polyrepo` | polyrepo | required | agent `integration-finder`, skills `integration-finder`, `repo-expert`; `scripts/setup/templates/polyrepo-CLAUDE.md.tmpl` → `CLAUDE.md` (only when the root has no `CLAUDE.md`) |
| `specialists` | both | polyrepo yes, single no | the other agents in `.claude/agents/` except `sidekick`, `integration-finder`, `skill-author` |

Before a file goes into the kit, read it for things a root will not have: `./sb …`, `scripts/…` outside its own skill folder, `tmp/…`, Sarban hooks. For each such file either make the wording work in both places (the way `create-chain` and `feature-chain` already do: "in a Sarban workspace use `./sb chain`"), or leave the file out of `kit.json`. Prefer leaving out when it needs more than a few lines changed. A change to a skill must keep it correct inside the Sarban checkout. Record each decision in the status section.

`rule-sarban-single.md.tmpl` (short, plain): this repo has Sarban set up (date); `sarban` opens the dashboard here; the base branch; `.sarban/` is local and never committed; background jobs and chain steps commit their own work with named paths (copy the rules of "Background Jobs Commit Their Own Work" from `CLAUDE.md`, minus the Sarban-only parts); chain files go in `docs/prompts/`; `sarban setup` reruns setup. `rule-sarban-polyrepo.md.tmpl` adds: this folder is a polyrepo workspace; the repos are listed in `.claude/selected-repos.txt` with paths in `.claude/selected-repo-paths.txt`; read `.claude/repo-details.md` first and `.claude/integration-map/` for cross-repo work; base branches are in `.claude/base-branches.txt`; use `sarban git <cmd>` for git across repos; `sarban regenerate-context` rebuilds the generated files. `polyrepo-CLAUDE.md.tmpl` is a short `CLAUDE.md` that says the same in the shape of the "Dynamic Repository Context" section of Sarban's `CLAUDE.md`.

`kit_install` copies each file and records its sha256 in the record. For a file that already exists at `dest`: same bytes → `current`; the record has its sha and the file still matches it → overwrite (`updated`); otherwise it is the user's or was edited → leave it (`kept`). It returns `(dest, state)` pairs, which the scripts print. It never deletes.

### Part 4: the setup scripts

All three start with the bash 4 guard from `setup.sh`, set `SB_CODE_ROOT` from their own location, and `cd` to the root before any work.

**`scripts/setup/setup-project.sh`**: the one entry point for a folder that is not a Sarban checkout.

```
setup-project.sh [--type single|polyrepo] [--root DIR] [--rerun] [--confirmed-codebase]
                 [--defaults] [--no-ai] [--clone a,b] [-h]
```

1. Read `setup state --json` for the current folder.
2. Kind `checkout`: `exec <checkout>/scripts/setup/setup.sh` (`--defaults` is passed on).
3. Status `done`: the type is the recorded one. A different `--type` is an error (`this folder was set up as <type>; a rerun keeps the type`). Print `setup rerun-text`. Without `--rerun`, ask `Run setup again? [y/N]`.
4. Status `none`: the type is `--type`, else ask (`1) Single repo  2) Polyrepo workspace  [1]`). For `polyrepo`, when `setup signs` prints anything and `--confirmed-codebase` was not given, print the signs and ask `Make it a polyrepo workspace anyway? [y/N]`; no ends with exit 1 and the message `Nothing changed.`
5. `exec` the type's script with `--root`, and the other flags.

`--defaults` sets `SB_SETUP_DEFAULTS=1`: no question is asked, each takes its default (the type defaults to single, the codebase warning to no, a rerun to yes). `--no-ai` skips every `claude -p` step.

**`scripts/setup/_project-common.sh`**: shared by the two scripts: the banner, `project_settings` (below), `project_kit` (ask per optional group, call `kit-install`, print the states), `project_machine_tools`, `project_git_exclude`, `project_record`, the closing summary.

- `project_settings`: `SB_ENV_FILE="$WORKSPACE/.sarban/.env"`; create it (0600) if missing. Then `import_settings`, then prompts for `full_name`, `email`, `username`, `github_username` that still have no value (defaults from `git config` and `gh`, as `setup_env` does).
- `import_settings SRC DEST TYPE` (`_settings.sh`): `SRC` is `$SB_SETUP_SETTINGS_SOURCE` (`none` turns it off), else `setup settings-source`. With no source it returns. It first asks `Reuse settings from <SRC>? You choose for each value. [Y/n]`. Then, for each key of `.env.example` in file order and then any other key of `SRC`: skip a key that already has a value in `DEST`; skip an empty value; never offer `REPO_SOURCES` or any `REPO_EXTERNAL_*` key; never offer a value that contains the Sarban dir's path; offer `GITHUB_ORG` only for `polyrepo`. Show `KEY = value` (a key whose name contains `TOKEN`, `SECRET`, `PASSWORD`, `WEBHOOK` or `KEY` shows as the first 4 characters, `…`, and the length) and ask `keep? [Y/n/e=edit/a=keep all the rest]`. Write kept values with `env_set`.
- `project_machine_tools`: the turn hook (`setup` asks `Install the turn hook so the dashboard shows exact working / idle states? [Y/n]` only when `turn-hooks status` says it is missing; it runs the helper's `turn-hooks install`); PinchTab (`[y/N]`, skipped when installed); Claude Code plugins (`[y/N]` for single, `[Y/n]` for polyrepo; `SB_PLUGIN_SETTINGS="$SB_CODE_ROOT/.claude/settings.json"`; scope `project` for polyrepo, and for single `local` when `claude plugin install --help` lists it, else skip with a note).
- `project_git_exclude`: only in a git repo: `Keep Sarban's files out of this repo's git status (.git/info/exclude, local only)? [Y/n]`. Writes the kit's `dest` paths between `# >>> sarban` and `# <<< sarban`, replacing an older block.

**`scripts/setup/setup-single.sh`**, in order: banner (root, what will happen) → `project_settings` → `check_dependencies` → base branch (`dev` if `origin/dev`, else `main`, or `master` when only that exists; confirm with `ask_line`) → `project_kit` → `CLAUDE.md`: when the root has none, `claude` is on `PATH` and not `--no-ai`, ask `Write a CLAUDE.md for this repo with Claude? [Y/n]` and call `generate_claude_md_for` → `project_git_exclude` → `project_machine_tools` → `project_record` → summary (what was written, `sarban` to open the dashboard, `sarban setup` to rerun).

**`scripts/setup/setup-polyrepo.sh`**, in order: banner → `mkdir -p repos .claude .sarban` → `project_settings` → `check_dependencies` → `resolve_github_org` → `project_kit` → discovery: `SB_EXCLUDE_ROOTS` = the Sarban dir; `REPO_SOURCES=repos` (the Sarban dir's own `REPO_*` settings are never read); `discover_repos`; then git repos that are direct children of the root (not `repos`), offered with `Use the N git repos already in this folder, where they are? [Y/n]` and recorded through `_record_repo`; `verify_github_repos`; `detect_backups`; `load_previous_selections`; `interactive_select`; `clone_additional_repos` (asks `ssh` or `https` once when `SB_CLONE_URL_TEMPLATE` is unset; default from `gh config get git_protocol`, else ssh; `--clone a,b` sets `SB_SETUP_CLONE`); `integrate_cloned_repos` → generation: `generate_missing_claude_md` (ask first), `generate_context_file`, `generate_repo_list`, `generate_base_branches`, `generate_skills`, `generate_repo_details` (ask), `generate_repo_oneliners`, `generate_integration_map` (ask; say it can take minutes), `generate_additional_directories` → `project_machine_tools` → `project_record` (with `repos`) → summary.

With no repos selected the script still finishes: it writes the empty lists, skips the Claude steps and says how to add repos (`sarban setup`).

What a rerun does follows from the above, and Part 6 puts it in words. Nothing in either script deletes a repo, a user's file or a setting.

### Part 5: `sarban` on the command line

`scripts/sarban-project.sh <command> [args]` finds the root (`setup state --json`) and runs:

| Command | Runs |
|---|---|
| `setup [options]` | `scripts/setup/setup-project.sh [options]` in the current folder |
| `git <args>`, `status`, `branches`, `changes`, `pull` | `SB_WORKSPACE=<root> scripts/sb-git …`; only in a polyrepo root, else exit 1 with `not in a Sarban polyrepo workspace (run: sarban setup)` |
| `regenerate-context [args]` | `SB_WORKSPACE=<root> scripts/regenerate-context.sh …`; polyrepo only |

`sb-git` and `regenerate-context.sh` take `WORKSPACE` from `$SB_WORKSPACE` when it is set. In a Sarban checkout these commands say to use `./sb`. `scripts/sbagents.py` forwards the words `setup`, `git`, `status`, `branches`, `changes`, `pull`, `regenerate-context` to `bash <root>/scripts/sarban-project.sh`, and lists them in `USAGE`.

### Part 6: the dashboard

New part `scripts/sb-agents-dash/dash_setup.py` (`class DashSetupMixin`), added to `PARTS` and to the bases in `dashboard.py`, and `sb-agents-setup.py` added to `CODE_FILES`. Keep every part at most 1000 lines. Use the `tui-design:tui-design` and `curses-tui` skills for this part.

State: `self._setup_state` holds `state()` for the project folder, read at start and again after a setup run (`_setup_refresh`). Reading it must not slow the draw: never call git in `draw`.

**Colour**: `C_SETUP` in `prefs.py`: white on blue (`curses.COLOR_WHITE`, `curses.COLOR_BLUE`), set up when colour is on. `setup_button_attr()` returns `color_pair(C_SETUP) | A_BOLD`, or `C_DIM | A_REVERSE | A_BOLD` under `NO_COLOR` or with no colour. The label text carries the meaning; the colour only draws the eye.

**Models row**: labels `SETUP_LABEL = " Setup "` and `RERUN_LABEL = " Rerun setup "`. The button is drawn one blank cell left of `⛓ Chains`, only when Chains is drawn and the button still starts right of `rx + 2` (so on a narrow row it is the first to go; the menus still have it). `Setup` uses `setup_button_attr()`; `Rerun setup` uses `C_DIM | A_REVERSE`, like Chains. Its span is `self._setup_span`, its `_topbar_items` entry is `(x0, x1, "_action_setup")`, placed before Chains. Add it to the focused-label dict in `dash_draw.py`, to `TOPBAR_RIGHT_ACTIONS` (first) and to the tooltip text ("Set up Sarban in this folder" / "Run setup again in this folder"). Left / Right, Enter and a click then work through the code that already serves Chains. It shows on the tabs where Chains shows.

**Empty job area**: `_setup_cta_visible()` is true on the Jobs tab when the status is `none`, there are no rows, and no search or filter is typed. Then, starting at `ROWS_Y + 1`, left-aligned with the table:

```
  Sarban is not set up in this folder.

   Setup    Enter or click

  Setup adds Sarban's tools for Claude Code here: for one repo, or for a
  workspace of several repos. It is optional: n starts a job without it.
```

The button is ` Setup ` in `setup_button_attr()`; while no tab, topbar or view button has the focus it is the focused thing and is drawn with `BUTTON_FOCUS_MARKS` around it. Its position is `self._setup_cta_span = (y, x0, x1)`, `None` when not drawn. Lines that do not fit are cut by the clip that already exists; with fewer than three free rows only the button line is drawn. In `_handle_key`, Enter on the Jobs tab with the CTA visible and no other focus runs `_action_setup`. In `_on_mouse`, a left click inside the span runs it. Up from it moves to the view row or the Models row as an empty table already does.

**Menus**: `_global_menu` puts `("Set up Sarban in this folder…", "", "_action_setup", ())` first when the status is `none`, or `("Rerun setup…", "", "_action_setup", ())` just above Settings when it is `done`. That covers `≡` and the right-click on empty space. The row menus (`job_action_entries` with a row) do not get it. Add a line to the Dashboard section of the `?` help.

**`_action_setup`**, built from small methods so tests can patch each:

1. Kind `checkout`: `_confirm("Run ./sb setup in this Sarban checkout?", rerun_lines(state))`, then run.
2. Status `done`: `_confirm("Rerun the <type> setup of <root name>?", rerun_lines(state), max_show=16)`. No, Esc or anything but `y` leaves everything as it is and flashes `Setup not run`. The type is the recorded one; the type picker is not shown.
3. Status `none`: `_setup_pick_type()`, a box like `_bg_dialog` with the title `Set up Sarban in <root name>`, one line saying setup is optional, and two choices with the cursor on the first: `Single repo` ("this folder is one codebase; adds the tools on top of it") and `Polyrepo workspace` ("this folder will hold several repos under repos/, with a map of how they connect"). ↑/↓, Enter, `1` / `2`, a click; Esc or `q` cancels. For `Polyrepo workspace`, when `codebase_signs(cwd)` is not empty: `_confirm("This folder looks like one codebase. Make it a polyrepo workspace anyway?", [the signs, then "A polyrepo workspace clones other repos into repos/ here and writes", "CLAUDE.md and .claude/ files beside your code."])`. No goes back to the picker.
4. Run: `_setup_run(argv, root)`. `argv` is `setup_argv(...)`: `bash <code root>/scripts/setup/setup-project.sh --type <type> --root <root>` plus `--rerun` or `--confirmed-codebase` as answered; `$SB_AGENTS_SETUP_BIN` replaces the script path (tests). It runs inside `_terminal_released()` the way `_slack_signin_claude` does: print one line saying what runs, `subprocess.run(argv, cwd=root)`, catch `KeyboardInterrupt` and `OSError`, then always print `Press Enter to return to the dashboard` and wait.
5. After: drop the env-file cache, `_setup_refresh()`, `reload()`, and flash `Setup finished: <type>` when the status is now `done`, else `Setup did not finish (exit N)`.

`rerun_lines(state)`, at most 12 lines of at most 72 cells:

- single: `Folder: <root>  (set up <date>, single repo, run <n> times)`; `A rerun goes through the same steps again. It:`; `  asks about each setting it has no value for, and keeps the rest`; `  updates Sarban's skills, agents and rules that you have not edited`; `  leaves the ones you edited alone and lists them`; `  offers the tool groups you skipped last time`; `  checks the turn hook and the optional tools again`; `It does not touch your code, commits, jobs, chains or queues.`
- polyrepo: the same, plus `  scans repos/ again with your selection kept, and can clone more`; `  rewrites the repo lists and base branches`; `  rebuilds repo details and the integration map only when the repo`, `  list changed or they are missing`; and the last line `It never deletes a repo. It does not touch commits, jobs, chains or queues.`
- checkout: `Runs ./sb setup in <root>: settings, repo selection, cloning,`, `and the generated context files. Your previous choices are the defaults.`

### Part 7: the package and the release

`scripts/sbagents-install.py`:
- `PAYLOAD_GLOBS` gains what setup needs: `scripts/setup/*.sh`, `scripts/setup/kit.json`, `scripts/setup/templates/*`, `scripts/generate-missing-claude-md.sh`, `scripts/generate-repo-oneliners.sh`, `scripts/generate-integration-map.sh`, `scripts/regenerate-context.sh`, `scripts/_load-repo-paths.sh`, `scripts/sb-git`, `scripts/sarban-project.sh`, `scripts/sbagents-install.py`, `.env.example`, `.claude/settings.json`, and every `src` in `kit.json` (read the file; a folder is packed whole with the same skip rules as the kit).
- `--list-payload`: print the payload's relative paths, one per line. `tests/sbagents/sbagents.test.ts` builds its fake checkout from this list instead of its own copy of the globs.
- `--release TAG`: the manifest gets `"release": TAG` and an empty `source_root`. It refuses (exit 1, naming the files) when a payload file is untracked or differs from `HEAD`, so nothing local can get into a release.
- `--from-bundle FILE`: install that built file (to `--bin-dir`, with the `sarban` alias, `--force` as now) instead of building one.

`scripts/sbagents.py`: `sarban install [--bin-dir DIR] [--force]`, only when it runs as a bundle: unpack, then run the unpacked `scripts/sbagents-install.py --from-bundle <own archive> …`. `--version` also prints the release tag.

`scripts/install.sh` (bash 3.2 safe, no bash 4 syntax):

```
curl -fsSL https://github.com/andfaulkner/sarban/releases/latest/download/install.sh | bash
install.sh [--version vX.Y.Z] [--bin-dir DIR] [--from DIR_OR_URL] [--force] [-h]
```

It checks for `python3` 3.10 or newer, downloads `sarban` and `SHA256SUMS` into a new temp folder (`curl`, else `wget`; `--from` names a local folder or another base URL; `SARBAN_REPO` overrides `andfaulkner/sarban`), checks the sha256 (`shasum -a 256` or `sha256sum`) and stops on a mismatch, runs `python3 <temp>/sarban install --bin-dir …`, removes the temp folder, and prints what to do next (`cd` into a repo or an empty folder, run `sarban`, press Setup).

`scripts/package-release.sh [--tag vX.Y.Z] [--out DIR]` (default tag: `v` + the version in `package.json`; default out: `dist/`): builds `dist/sarban` with `--release`, copies `install.sh`, writes `SHA256SUMS` for both. `./sb package` runs it. `dist/` is ignored by the deny-all `.gitignore`.

`.github/workflows/release.yml`: on a pushed tag `v*`. Steps: checkout, Python 3.12, fail unless the tag equals `v` + `package.json`'s version, `scripts/package-release.sh --tag "$GITHUB_REF_NAME"`, a smoke test (install from `dist/` into a temp bin dir with a temp `HOME`; `sarban --version` names the tag; in a new temp git repo `sarban setup --type single --defaults --no-ai` exits 0 and writes `.sarban/setup.json`), then `gh release create "$GITHUB_REF_NAME" dist/sarban dist/install.sh dist/SHA256SUMS --generate-notes` with `permissions: contents: write`.

### Tests

| Where | Covers |
|---|---|
| `tests/setup-env`, `tests/discover-repos`, `tests/clone-repos`, `tests/sb-menu` (existing) | still pass after Part 1; new cases for `SB_ENV_FILE`, `SB_EXCLUDE_ROOTS`, the clone URL template, `SB_SETUP_CLONE` |
| `tests/sb-agents/test_setup_state.py` + `setup-state.test.ts` | `state` for every kind and status, the walk up, `new_root`, `codebase_signs` (each sign, the folder-of-repos case, an empty folder), the record (created, rerun keeps `created_at`), `rerun_lines`, `setup_argv`, `settings_source`, `project_env` and `workspace_env_path` |
| `tests/sb-agents/test_setup_kit.py` (same `.test.ts`) | every `src` in `kit.json` exists; groups per type; install, current, updated, kept; templates; `git_exclude` block written once |
| `tests/setup-project/*.test.ts` (new Vitest project `setup-project` in `vitest.config.ts`) | `import_settings` (keep, skip, edit, keep all, masked secrets, `REPO_*` never offered, values inside the Sarban dir dropped); the dispatcher (default type is single, rerun keeps the type, a different `--type` fails, the codebase warning and its no); `setup-single.sh` and `setup-polyrepo.sh` end to end in temp folders with a temp `HOME`, stub `claude` / `gh` / `npm` first on `PATH`, answers on stdin, including a rerun, a user-edited kit file, a fake Sarban dir with repos that must never appear, in-place child repos, `--clone` from local bare repos, and no repos at all |
| `tests/sb-agents/test_dash_setup.py` + `dash-setup.test.ts` | the label per state; the button's place left of Chains, its attribute (blue, and the `NO_COLOR` fallback), narrow rows; focus and Enter; click; the empty-area button (shown only when not set up, no rows, no search), its Enter and click; the `≡` and empty right-click menus have the entry and a job row's menu does not; the type picker opens on single; the codebase confirm is needed for polyrepo and its no returns to the picker; the rerun confirm shows `rerun_lines`, keeps the type and does not run on no; the argv; the state is read again after a run |
| `tests/sb-agents/integration_setup.py` + `setup-integration.test.ts` (PTY, `ht`) | the real dashboard in a temp git repo: the Setup button is on screen, Enter opens the picker, Enter runs a stub (`SB_AGENTS_SETUP_BIN`) that writes the record, the dashboard comes back and shows `Rerun setup`; a second scenario runs the real `setup-project.sh` with default answers typed in |
| `tests/sbagents/*.test.ts` | the payload has the setup files; `--list-payload`; `--release` refuses a dirty or untracked payload file; `sarban setup` from an unpacked bundle; `sarban install`; `install.sh --from <dir>` (good and bad checksum, old python); `package-release.sh` writes the three files and matching sums |

## Steps

Each step first reads this doc and checks what is already done (`git log --oneline -30`, the files it is to make), so a rerun picks up where the last attempt stopped. Each step ends by appending a section to Status (what was done, what was assumed, anything left) and committing its work, the status section included.

1. **Library files from `setup.sh`** (Part 1). Checks: `bash -n scripts/setup/*.sh scripts/*.sh`; `npx vitest run --project setup-env --project discover-repos --project clone-repos --project sb-menu`; `scripts/setup/setup.sh --help` prints the usage.
2. **Data layer** (Part 2, without the kit functions): `scripts/sb-agents-setup.py`, the helper's `setup` subcommand, `workspace_env_path`, `where`, `test_setup_state.py`. Checks: `python3 -m py_compile scripts/sb-agents-setup.py scripts/sb-agents-helper.py`; `npx vitest run --project sb-agents -t "setup"`; `npx vitest run --project sb-agents anywhere`.
3. **Kit** (Part 3): `kit.json`, the templates, the audit of each kit file, `kit_*` and `git_exclude`, `test_setup_kit.py`. Checks: the kit tests; `npx vitest run --project claude-chain --project chain-watch` if a chain skill changed.
4. **Dispatcher, shared pieces and the single-repo script** (Part 4 except polyrepo): `_project-common.sh`, `import_settings`, `setup-project.sh`, `setup-single.sh`, the `setup-project` Vitest project with the settings, dispatcher and single-repo tests. Checks: `npx vitest run --project setup-project`.
5. **The polyrepo script** (rest of Part 4) and its tests. Checks: `npx vitest run --project setup-project --project discover-repos --project clone-repos`.
6. **Command line** (Part 5): `sarban-project.sh`, the `SB_WORKSPACE` override, the launcher words, tests. Checks: `npx vitest run --project sbagents --project setup-project`.
7. **Dashboard: state, colour, Models-row button, menus** (Part 6 up to and including Menus, with `_action_setup` as a stub that flashes a message). Checks: `npx vitest run --project sb-agents` (all of it); `python3 scripts/sb-agents-dash.py --render` still prints the jobs.
8. **Dashboard: empty-area button, the setup flow, the PTY test** (rest of Part 6). Checks: `npx vitest run --project sb-agents`; the PTY test outside the sandbox.
9. **Package** (Part 7): the installer options, `sarban install`, `install.sh`, `package-release.sh`, `./sb package`, `release.yml`, tests. No push, no tag. Checks: `npx vitest run --project sbagents`; `scripts/package-release.sh --tag v0.0.0-test --out "$TMPDIR/sarban-dist"` then `bash scripts/install.sh --from "$TMPDIR/sarban-dist" --bin-dir "$TMPDIR/sarban-bin"` with a temp `HOME`.
10. **Docs**: README (install from a release, the Setup button, the two setups, what a rerun does, `sarban` commands, the limits), `CLAUDE.md` (a short section plus the command and directory tables), `docs/reference/sb-agents-code-map.md` (the new files, the record, the env rule, the env overrides), `.claude/rules/setup-script.md`, `./sb help`. Check each claim against the code. Checks: `npx vitest run --project sb-menu`.
11. **Check the whole feature**: run every Vitest project that does not need Docker, and the PTY tests outside the sandbox. Build a bundle and, with a temp `HOME`, cache, config and bin dir, walk the four cases the user named under `ht`: a new git repo shows the Setup button in the job area and setup runs from it; an empty folder becomes a polyrepo workspace with two local repos and generated context (stub `claude`); a job can be started in a folder that was never set up (fake `claude`); a set-up folder shows `Rerun setup`, describes the rerun and keeps its type. Compare the result with this doc point by point, fix what is small, and write a final status: what works, what does not.
12. **Release**: set `package.json` to `0.2.0`, add the `CHANGELOG.md` entry, commit. Push `sarban-setup` (`git push -u origin sarban-setup`). Tag `v0.2.0` on that commit and push the tag. Watch the release workflow to its end (`gh run watch`). Check the release has `sarban`, `install.sh` and `SHA256SUMS`. Then, with a temp `HOME` and bin dir, run the README's install line for real, check `sarban --version` names `v0.2.0`, and run `sarban setup --type single --defaults --no-ai` in a new temp git repo. Write the last status section.

## Risks

- **`setup.sh` changes behaviour in the move.** Step 1 moves text and adds variables with the old values as defaults; nothing else. If a test that cut `setup.sh` with `awk` cannot be kept in spirit, say so in the status rather than deleting it.
- **A kit file that assumes the Sarban checkout.** Leave it out of the kit; do not ship a skill that tells Claude to run a command the folder does not have.
- **`claude -p` in tests.** Never call the real `claude`, `gh` (network) or `npm install -g` in a test: put stubs first on `PATH` and use a temp `HOME`. Never run the real install into `~/.local/bin` or write to the real `~/.claude`.
- **The dashboard draws on every tick.** No subprocess and no walk of the disk in `draw`; read the setup state at start and after a setup run only.
- **The Models row is tight.** If the new button pushes Chains or `≡` off a row where they showed before, the button gives way, never they.
- **Bundle paths move.** Nothing written into a root or into `~/.claude` may point into the code root when that is an unpacked bundle.
- **Linux.** The release smoke test runs on Ubuntu. A failure there that is a real portability bug gets fixed; do not weaken the smoke test.
- **The release.** Never move or delete a pushed tag. If the workflow fails before it makes the release, fix the cause and release the next patch version (`v0.2.1`: bump `package.json`, commit, push, tag). If a release cannot be made after two tries, stop and say exactly what failed. Do not publish from a tree where step 11's checks failed.
- **A step cannot ask.** If this doc is unclear, choose the most reasonable reading, write the assumption in your status section and carry on.
- Do not edit `scripts/claude-chain` or `scripts/chain-watch.py`: they run this chain.

## Status
