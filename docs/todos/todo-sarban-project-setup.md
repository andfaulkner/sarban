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

- "The sarban directory" is the Sarban checkout whose settings apply: `settings_root()` in `scripts/sb-agents-helper.py` (the checkout the code runs from, or the checkout a bundle was built from while it still exists). Its settings file is the **base file**: what `workspace_env_path()` returns today (`<checkout>/.env`; with a release install and no checkout, `~/.config/sarban/.env`).
- "Reuse a setting" means the folder uses the base file's value live. Nothing is copied, so no token is written into a repo folder. A set-up folder has its own small file, `<root>/.sarban/.env` (mode 0600), that holds only what differs: a value the user typed for this folder, or `KEY=` with no value for a setting the user said not to use here. The dashboard reads the folder's file first and the base file for every key the folder's file does not have.
- The setup record is `<root>/.sarban/setup.json`. It is per developer. `.sarban/` already ignores itself with a `.gitignore` holding `*`.
- Which folder a record covers: a single-repo record covers the git work tree it is in and nothing else. A polyrepo record covers its root, plain folders under it, and the repos it lists (and anything under `<root>/repos/`). `$HOME` and `/` are refused as a root.
- With no record, a single-repo setup uses the git top level of the current folder (the current folder when it is not in a git repo), and a polyrepo setup uses the current folder.
- Inside a Sarban checkout (the current folder or one above it has `sb` and `scripts/sb-agents`), also inside a repo under its `repos/`, the button runs that checkout's own `./sb setup`. No type is asked. It counts as set up when `.claude/selected-repos.txt` exists there.
- "A layer of AI tools" for a folder means copies of chosen skills, agents and rules under `<root>/.claude/` (the **kit**), plus a rule file `.claude/rules/sarban.md` that tells Claude what the layer is. Claude Code loads `.claude/rules/*.md` by itself, so an existing `CLAUDE.md` is never edited.
- The code stays in one place (the checkout or the unpacked bundle). A set-up folder holds only its settings file, the record, the kit and generated context. So a polyrepo workspace has no `./sb`; its commands are `sarban …`.
- A rerun keeps the type. It never deletes a repo or a file the user edited.
- Steps that call `claude -p` (CLAUDE.md, repo details, one-liners, integration map) ask first, because they use the user's account in the user's own repo.
- The release is `v0.2.0`, tagged on the `sarban-setup` branch. The user said to publish a real release and allowed pushes (2026-12-13). Only the release step pushes.
- The GitHub repo is `andfaulkner/sarban`. It was public on 2026-12-13 (`gh repo view --json visibility`), so the install needs no login.
- bash 4 or newer is needed for setup, as for `./sb setup` today. `install.sh` itself runs on bash 3.2.

## Repos and branches

Only the Sarban workspace repo, `/Users/andfaulkner/projects/ai-tools/sarban`. Work in place on the current branch, `sarban-setup`. No worktree. Steps 1 to 12 do not push. Step 13 pushes the branch and the tag `v0.2.0`. No PR.

## Commit format

`type(scope): description`, lines under 100 characters, no ticket ID, no `Co-Authored-By` or other trailers. Scopes: `setup` for the scripts, `agents` for the dashboard and its helper, `package` for the bundle, installer and release. Examples: `refactor(setup): move the discovery functions into _discovery.sh`, `feat(agents): add the Setup button to the Models row`, `test(setup): cover a rerun of the single-repo setup`.

Other jobs share this working tree. Name your files on both commands: `git add -- <file>…` then `git commit -m "…" -- <file>…`. Never `git add -A`, `git add .`, `git commit -a` or a bare `git commit`. Never `git stash`.

Sandboxed Bash cannot write under `.claude/skills`: change files there with the Edit and Write tools.

## Design

### Words used below

- **Code root**: the folder that holds `scripts/` (a Sarban checkout, or an unpacked bundle). In bash: `SB_CODE_ROOT`. In the helper: `WORKSPACE`.
- **Root**: the folder being set up. In bash: `WORKSPACE` (the name the reused functions already use).
- **Sarban dir**, **base file**: see Assumptions. **Folder file**: `<root>/.sarban/.env`.
- **Kind**: `checkout` (inside a Sarban checkout), else `project`. **Type**: `single` or `polyrepo` (a `project` only).
- **Kit**: the Claude Code files setup copies into a root.

### Facts about the code as it is (checked 2026-12-13)

Setup scripts:
- `scripts/setup/setup.sh` (1408 lines) holds everything between section comments such as `# ─── Phase 0: Environment setup` and `# ─── Coworkers setup`. Three tests cut functions out of it by those comments or by name: `tests/setup-env/unit.test.ts` (line 139), `tests/discover-repos/unit.test.ts` (line 55) and `tests/install-pinchtab/docker/run-install.sh` (line 17, `install_pinchtab`; Docker only, staged by `integration.test.ts`). `tests/clone-repos/unit.test.ts` sources `setup-clone-repos.sh`.
- `setup.sh` computes `WORKSPACE` from its own location and sets `CLAUDE_DIR`, `OUTPUT_FILE`, `ORG_NAME`, `GITHUB_HOST`, `EXCLUDED_REPOS`, `SCRIPT_DIR`, `SCRIPTS_DIR`; the functions read all of them under `set -u`. `SELECTED_REPOS` and `PREVIOUS_SELECTED` are declared at lines 605-606. A `declare -A` inside a function is local, so the libraries must be sourced at top level.
- `setup-clone-repos.sh`, `setup-plugins.sh`, `setup-git-credentials.sh`, `generate-missing-claude-md.sh`, `generate-repo-oneliners.sh` and `generate-integration-map.sh` only compute `WORKSPACE` when it is unset, so they follow a caller. `regenerate-context.sh` (line 19) and `sb-git` (line 19) always compute it. `setup-coworkers.sh` ignores a caller's value.
- The repo selector (`select_with_bash`, `setup.sh` lines 736, 796) and the clone browser (`_repo_browser_tui`, `setup-clone-repos.sh` lines 248, 335) read raw keys from `/dev/tty`. Stdin cannot answer them. What turns them off is the mode argument: `interactive_select "$mode"` (`defaults` / `all`), `clone_additional_repos "$mode"` (returns at once unless `interactive`), `resolve_github_org "$mode"` (also skips its prompt when stdin is not a terminal).
- `_record_repo` drops a repo that has no `origin` remote (`setup.sh` lines 270-275).
- `generate_skills` runs `rm -rf` on `.claude/skills/repo-expert-*` (lines 1006-1009). Generated text names `./sb setup` (lines 874, 1092).
- `_github-utils.sh` sets `REPO_CACHE_DIR` under `$WORKSPACE/tmp` when the file is sourced (line 83) and reads a file's age with `stat -f %m` (line 101), which is macOS only; `regenerate-context.sh` line 76 does the same. On Linux `stat -f` prints something else and fails, so the Linux form must be tried first.
- `setup-clone-repos.sh` line 162 clones `git@${GITHUB_HOST:-github.com}:${ORG_NAME}/${repo}.git` into `$WORKSPACE/repos/$repo`; lines 77-87 give up when `gh` is missing or there is no org.
- `setup-plugins.sh` has `--scope project` twice (lines 85, 105) and reads `$WORKSPACE/.claude/settings.json`.
- `generate_integration_map` needs `$WORKSPACE/.claude/agents/integration-finder.md`.
- The generators' prompts name files relative to the workspace (`.claude/selected-repos.txt`, a temp file in the root), and none of them changes folder, so `claude -p` must be started with the root as the current folder. Claude Code refuses writes under `.claude/`, which is why they write a temp file in the root (`.repo-details-tmp.md`, `.repo-oneliners-tmp.txt`, `.CLAUDE.md.tmp`) and move it; Ctrl-C leaves that file behind.

Dashboard:
- Rows (constants in `prs_fetch.py`): `MODELS_Y = 3` is the Models row, `ROWS_Y = 10` the first job row. `dash_draw.py` lines 415-439 draw `≡` (`MENU_LABEL`, `_menu_span`) at the right edge and `⛓ Chains` (`CHAINS_LABEL`, `_chains_span`) one blank cell left of it, both `C_DIM | A_REVERSE`, each only when it starts right of `rx + 2`. They are appended to `topbar`, which becomes `self._topbar_items` (tuples `(x0, x1, method name)`). Lines 443-466 draw the focused one in `C_CYAN | A_REVERSE | A_BOLD` from a dict of labels by method name. `TOPBAR_RIGHT_ACTIONS` in `dash_input.py` (line 544) lists the right-edge methods for the vertical focus moves. The tooltip text for a topbar item is generic (`dash_input.py` lines 392-398, 408, 439).
- Keys with `_topbar_focus` set are in `dash_keys_mouse.py` lines 244-286 (Enter runs the method). The Models-row click loop is lines 631-639. `_right_click` (lines 764-810) opens the row's `.` menu on a job row and `_global_menu()` on empty space. `_global_menu` (lines 812-837) is a method and builds its list from `global_action_entries` (`side_panel.py` line 217). An entry is `(label, key hint, method name, args)`.
- The Jobs tab draws nothing when there are no rows: the row loop is at `dash_draw.py` line 564 and ends near line 577; the layout's first row is `lay.rows_y`. No early return stops a draw below it. Enter then calls `_enter_job`, which returns at once (`dash_queue_open.py` line 6).
- `_confirm(title, items, max_show=10)` (`dash_draw_rows.py` line 518) cuts each item at 64 characters, does not clip its title (66 fit), and takes only y / n / Esc. `_bg_dialog` (`dash_stuck.py` line 355) is the model for a box with lines of text and a list of choices: built on `_menu_frame`, `menu_nav`, `_menu_mouse`.
- `_terminal_released()` (`dash_queue_open.py` line 892) is the one place that leaves curses; `_slack_signin_claude` (`dash_settings_tags_slack.py` lines 629-660) shows how to run a program on the terminal with it, handle Ctrl-C and wait for Enter. The program runs in the dashboard's own pane, which is narrow while a job is open in the side panel; `scripts/sb-agents-panel.py` has `zoom` / `zoom_active`.
- Colours are in `prefs.py` (`_init_colors`, line 788). No pair has a blue background. `C_QUEUE` and `queue_header_attr()` show how a pair with a fallback is done.
- `workspace_env_path()` in the helper (line 151): `$SB_AGENTS_ENV_FILE`, else `<code root>/.env` in a checkout, else the bundle's source `.env`, else `config_dir()/.env`. `env_value(key)` (line 166) reads the process environment, then that one file. `write_env_values`, `save_username` (line 202), the Jira credentials and the Slack token write to it.
- The helper loads `sb-agents-sidekick.py` and `sb-agents-turns.py` as modules (`_sidekick_module`, `_turns_module`). `sb-agents-sidekick.py` (`file_state`, `install`) is the model for copying files and tracking them by sha256. `CODE_FILES` in `sb-agents-dash.py` (line 201) lists the modules the "new code" check watches.
- Dashboard unit tests build a `Dashboard` with `tj.make_dash(tab=dash.TAB_JOBS)` (`tests/sb-agents/test_dash_jira.py` line 78). `tests/sb-agents/test_dash_chain_entry.py` is the model for a button test. A `test_*.py` runs through its own `*.test.ts` (see `anywhere.test.ts`) or an `it` in `unit.test.ts`; it must print `OK` on stderr. PTY tests (`integration_*.py`, under `ht`) do not run inside the Bash sandbox.

Package:
- `scripts/sbagents-install.py` packs the files in `PAYLOAD_GLOBS`; every glob must match. `tests/sbagents/sbagents.test.ts` (lines 38-74) builds a fake checkout by repeating those globs by hand (`PAYLOAD_RE`, `PAYLOAD_EXTRA`).
- `.claude/skills/fix-pr-loop`, `curses-tui`, `dispatch-comment-fix` and `review-pr-and-fix-loop` are symlinks into `.devin/skills/`. Git commands on a path through such a link see nothing (`git ls-files --error-unmatch` fails, `git status` and `git diff` are silent).
- `package.json` is version `0.1.0`; its `postversion` script runs `git push --tags`, which would push every local tag, so never run `npm version`. The tag `v0.1.0` exists; there is no GitHub release and no release workflow. `.github/workflows/sb-agents-tests.yml` is the only workflow. A pushed tag on any branch starts a workflow that is in the tagged commit.

### Part 1: library files cut from `setup.sh`

**1a, a pure move.** Move these, with their section comment lines and with no change to any function body, into files under `scripts/setup/` that `setup.sh` sources at top level in this order:

| File | Holds |
|---|---|
| `_ui.sh` | the colour variables, `info` / `warn` / `error` / `ok`, `prompt_env_value` |
| `_settings.sh` | `setup_env` |
| `_deps.sh` | `check_dependencies`, `install_pinchtab`, `parse_remote` |
| `_discovery.sh` | the `DIR_*` arrays and the other discovery arrays, `_record_repo`, `discover_from_repos_dir`, `discover_from_external`, `discover_repos`, `verify_github_repos`, `detect_backups`, `extract_description` |
| `_selection.sh` | the `SELECTED_REPOS` / `PREVIOUS_SELECTED` declarations, `load_previous_selections`, `interactive_select`, `select_with_gum`, `select_with_bash`, `prompt_custom_repos`, `integrate_cloned_repos` |
| `_context.sh` | `generate_context_file`, `generate_repo_list`, `generate_base_branches`, `generate_skills`, `generate_repo_details`, `generate_additional_directories` |
| `_statusline.sh` | `setup_statusline` |

`setup.sh` keeps the bash 4 guard, its variables, the `source` lines, `setup_coworkers`, `maybe_migrate_repos` and `main`. The proof that nothing changed: for every function, `declare -f <name>` after sourcing the new files prints the same text as the function cut from `git show HEAD:scripts/setup/setup.sh`. Point the three tests that cut `setup.sh` at the new files.

**1b, new behaviour, all with the old behaviour as the default.** Each library sets a default for every variable it reads, at its top (`: "${SB_ENV_FILE:=$WORKSPACE/.env}"`), so a test can source one file alone:

| Variable | Default | Meaning |
|---|---|---|
| `SB_CODE_ROOT` | the folder above `scripts/` | where Sarban's own files are |
| `WORKSPACE` | `$SB_CODE_ROOT` | the root being set up |
| `CLAUDE_DIR` | `$WORKSPACE/.claude` | |
| `OUTPUT_FILE` | `$CLAUDE_DIR/local-repos.md` | |
| `SB_ENV_FILE` | `$WORKSPACE/.env` | the settings file the functions read and write |
| `SB_ENV_EXAMPLE` | `$SB_CODE_ROOT/.env.example` | |
| `SB_TMP_DIR` | `$WORKSPACE/tmp` | caches (`REPO_CACHE_DIR`) |
| `SB_SETUP_CMD` | `./sb setup` | the command named in generated text |
| `SB_EXCLUDE_ROOTS` | empty | newline-separated folders; `_record_repo` skips a path equal to one or inside one |
| `SB_SETUP_DEFAULTS` | unset | `1`: `ask_yes_no` and `ask_line` return their default without reading |
| `SB_SETUP_SELECT` | unset | `all`, or a comma list of repo names: `interactive_select` takes exactly these, no selector |
| `SB_SETUP_CLONE` | unset | comma list of repo names of the org: `clone_additional_repos` clones exactly these, in any mode, with no browser and without the `gh` checks |
| `SB_CLONE_URL_TEMPLATE` | `git@{host}:{org}/{repo}.git` | the clone URL; `{host}`, `{org}`, `{repo}` are replaced |
| `SB_PLUGIN_SETTINGS` | `$WORKSPACE/.claude/settings.json` | where `setup_plugins` reads the plugin list |
| `SB_PLUGIN_SCOPE` | `project` | the scope on every `claude plugin` call in `setup-plugins.sh` |

Also:
- `_ui.sh`: `ask_yes_no PROMPT DEFAULT` (returns 0 for yes) and `ask_line PROMPT DEFAULT` (prints the answer), both reading stdin.
- Replace every `$WORKSPACE/.env` in `scripts/setup/*.sh` with `$SB_ENV_FILE`, and `$WORKSPACE/tmp` with `$SB_TMP_DIR`.
- A file's age: `stat -c %Y "$f" 2>/dev/null || stat -f %m "$f"` in `_github-utils.sh` and `regenerate-context.sh`.
- `setup-clone-repos.sh`: new `clone_repo_urls URL…`, which clones each git URL into `$WORKSPACE/repos/<name>` (the name is the URL's last part without `.git`; skip one that exists) and adds it to `NEWLY_CLONED_REPOS`.
- `generate-missing-claude-md.sh`: split the per-repo body into `generate_claude_md_for DIR NAME`, which `generate_missing_claude_md` calls.
- `sb-git` and `regenerate-context.sh`: take `WORKSPACE` from `$SB_WORKSPACE` when it is set, and `regenerate-context.sh` changes to that folder first.
- Update `.claude/rules/setup-script.md` to say where the functions live.

### Part 2: the data layer, `scripts/sb-agents-setup.py`

Curses-free, stdlib only, loaded by the helper as `_setup_module()` (the way `_sidekick_module` is). Every function takes what it needs as arguments (`cwd`, `code_root`, `home`), so tests pass temp folders. It finds a git work tree by walking up for a `.git` entry; it never runs `git` except in `git_exclude`. The helper exposes it as the `setup` subcommand (`./sb agents-cli setup …`, `sarban cli setup …`).

```
RECORD_REL = ".sarban/setup.json"      ENV_REL = ".sarban/.env"
find_checkout(cwd)        -> Path | None   nearest folder at or above cwd with sb and scripts/sb-agents
git_top(cwd)              -> Path | None   nearest folder at or above cwd that has a .git entry
find_record(cwd, home)    -> (root, record) | None   see the rule below
new_root(cwd, type)       -> Path          single: git_top(cwd), else cwd; polyrepo: cwd
root_refused(root, home)  -> str | None    why this folder cannot be a root ($HOME, /), else None
state(cwd, home)          -> dict          see below
codebase_signs(path)      -> [str]         why the folder looks like one codebase; [] when it does not
rerun_lines(state)        -> [str]         the description of a rerun (see Part 6)
setup_argv(code_root, state, type, confirmed_codebase=False) -> [str]
read_record(root) / write_record(root, type, **fields)
project_env(cwd, home)    -> Path | None   the folder file of the set-up project that covers cwd, when it exists
kit_groups(code_root, type) / kit_install(code_root, root, type, groups, values) / kit_status(code_root, root)
git_exclude(root, paths)                   writes the marked block in the repo's info/exclude
```

`find_record`: walk up from `cwd`. The nearest folder with a record is the only candidate. A `single` record counts when `git_top(cwd)` is that folder, or when neither `cwd` nor any folder between is in a git work tree. A `polyrepo` record counts when `git_top(cwd)` is `None` or the root itself, or is a path listed in `<root>/.claude/selected-repo-paths.txt`, or is under `<root>/repos/`. Otherwise the answer is `None`. Never look in `home` or `/`.

`state()` returns `{"kind": "checkout" | "project", "status": "none" | "done", "type": "single" | "polyrepo" | None, "root": "<abs path>", "record": {...} | None, "label": "Setup" | "Rerun setup"}`. A checkout is found first; its status is `done` when `<checkout>/.claude/selected-repos.txt` exists. Else a record gives `done`, its type and its root. Else `none`, with `root` the folder a single-repo setup would use.

`codebase_signs(path)` is deterministic and reads only names, never file contents:
- `path` has a `.git` entry: "it is a git repository". A folder above has one: "it is inside the git repository <top>".
- a build file in `path`: `package.json`, `pyproject.toml`, `setup.py`, `requirements.txt`, `Cargo.toml`, `go.mod`, `pom.xml`, `build.gradle`, `build.gradle.kts`, `Gemfile`, `composer.json`, `Makefile`, `CMakeLists.txt`, `mix.exs`, `Package.swift`, `deno.json`, or any `*.sln` / `*.csproj`: "it has <name>".
- a folder `src`, `lib` or `app` in `path` that holds at least one file: "it has a <name>/ folder with files".
- five or more files in `path` itself with a source extension (`.py .js .ts .tsx .jsx .go .rs .java .rb .php .c .cc .cpp .h .cs .swift .kt .sh`): "it has N source files".
A folder that is empty, or holds only `repos/`, `.sarban/`, `.claude/`, `CLAUDE.md`, `README*`, `docs/`, dot files, or sub-folders that are each their own git repo, gives `[]`.

The record (`version` 1):

```json
{"version": 1, "type": "single", "root": "/abs/path", "created_at": "2026-12-13T10:00:00Z",
 "updated_at": "2026-12-13T10:00:00Z", "runs": 1,
 "sarban": {"version": "<bundle version or 'checkout'>", "release": "v0.2.0", "code_root": "/abs"},
 "settings": {"base": "/abs/.env", "reused": ["full_name", "JIRA_DOMAIN"], "declined": ["SLACK_USER_TOKEN"], "own": ["email"]},
 "base_branch": "main",
 "kit": {"groups": ["core", "sidekick"], "files": {".claude/rules/sarban.md": {"sha256": "…"}}},
 "git_exclude": true,
 "repos": ["a", "b"]}
```

`write_record` keeps `created_at`, bumps `runs`, and writes through a temp file and `os.replace`. It makes `.sarban/` with the `*` `.gitignore` (`project_tmp_dir(root, create=True)` already does this).

Subcommands of `setup` in the helper: `state [--json] [--dir D]`, `signs [--json] [--dir D]`, `rerun-text [--dir D]`, `base-env` (prints the base file's path), `record --root R --type T [--base-branch B] [--groups a,b] [--git-exclude 0|1] [--repos a,b] [--reused a,b] [--declined a,b] [--own a,b]`, `kit-groups --type T [--json]`, `kit-install --root R --type T --groups a,b [--set KEY=VALUE…]`, `kit-status --root R`, `exclude --root R`. `where_info()` gains `setup` (`<status> <type> <root>`) and `project_env_file`.

**Settings in the helper.** `workspace_env_path()` stays the base file. New:
- `project_env_path()`: `project_env(os.getcwd(), Path.home())`, `None` in a checkout and when `$SB_AGENTS_ENV_FILE` is set. Cache it for a few seconds and give the dashboard a call that drops the cache.
- `env_values()`: the base file's pairs with the folder file's pairs laid over them; a key the folder file has wins even when its value is empty.
- `env_value(key)`: the process environment, then `env_values()`.
- `env_write_path(key)`: the folder file when it already has that key, else the base file. `save_username`, the Jira credentials and the Slack token use it.
- Every place that reads `read_env_file(workspace_env_path())` for a setting goes through `env_values()` instead. Find them all (the helper, `sb-agents-jira.py`, the dash parts).

### Part 3: the kit

`scripts/setup/kit.json` lists the groups. Each group: `id`, `title` (one line shown in the prompt), `types`, `default` per type, `required`, and `files`: `{"src": "<path in the code root>", "dest": "<path in the root>"}`. Every `src` is a real path, never a path through a symlink (so `.devin/skills/fix-pr-loop`, not `.claude/skills/fix-pr-loop`). A `src` that is a folder is copied whole (`__pycache__`, `node_modules`, `tests` and dot folders skipped). A `src` ending in `.tmpl` is a template: `{{BASE_BRANCH}}`, `{{TYPE}}`, `{{DATE}}`, `{{ROOT_NAME}}` are replaced (`--set`).

| Group | Types | Default | Files |
|---|---|---|---|
| `core` | both | required | `scripts/setup/templates/rule-sarban-single.md.tmpl` or `rule-sarban-polyrepo.md.tmpl` → `.claude/rules/sarban.md` |
| `sidekick` | both | yes | `.claude/agents/sidekick.md`, `.claude/rules/sidekick.md` |
| `chains` | both | yes | skills `create-chain`, `feature-chain` |
| `pr` | both | yes | skills `commit`, `create-pr`, `review-pr`, `fix-pr-checks`, `fix-pr-loop` (to `.claude/skills/fix-pr-loop` and to `.devin/skills/fix-pr-loop`, which the dashboard's `U` needs for Devin) |
| `polyrepo` | polyrepo | required | agent `integration-finder`, skills `integration-finder`, `repo-expert`; `scripts/setup/templates/polyrepo-CLAUDE.md.tmpl` → `CLAUDE.md` (only when the root has no `CLAUDE.md`) |
| `specialists` | both | polyrepo yes, single no | the other agents in `.claude/agents/` except `sidekick`, `integration-finder`, `skill-author` |

Before a file goes into the kit, read it for things a root will not have: `./sb …`, `scripts/…` outside its own skill folder, `tmp/…`, Sarban hooks. For each such file either make the wording work in both places (the way `create-chain` and `feature-chain` already do: "in a Sarban workspace use `./sb chain`"), or leave the file out of `kit.json`. Prefer leaving out when it needs more than a few lines changed. A change to a skill must keep it correct inside the Sarban checkout. Record each decision in the status section.

`rule-sarban-single.md.tmpl` (short, plain): this repo has Sarban set up (date); `sarban` opens the dashboard here; the base branch; `.sarban/` is local and never committed; background jobs and chain steps commit their own work with named paths (copy the rules of "Background Jobs Commit Their Own Work" from `CLAUDE.md`, minus the Sarban-only parts); chain files go in `docs/prompts/`; `sarban setup` reruns setup. `rule-sarban-polyrepo.md.tmpl` adds: this folder is a polyrepo workspace; the repos are listed in `.claude/selected-repos.txt` with paths in `.claude/selected-repo-paths.txt`; read `.claude/repo-details.md` first and `.claude/integration-map/` for cross-repo work; base branches are in `.claude/base-branches.txt`; use `sarban git <cmd>` for git across repos; `sarban regenerate-context` rebuilds the generated files. `polyrepo-CLAUDE.md.tmpl` is a short `CLAUDE.md` that says the same in the shape of the "Dynamic Repository Context" section of Sarban's `CLAUDE.md`.

`kit_install` copies each file and records its sha256 in the record. For a file that already exists at `dest`: same bytes → `current`; the record has its sha and the file still matches it → overwrite (`updated`); otherwise it is the user's or was edited → leave it (`kept`). It returns `(dest, state)` pairs, which the scripts print. It never deletes. `git_exclude` finds the file with `git -C <root> rev-parse --git-path info/exclude` and writes the kit's `dest` paths between `# >>> sarban` and `# <<< sarban`, replacing an older block.

### Part 4: the setup scripts

All three start with the bash 4 guard from `setup.sh`, set `SB_CODE_ROOT` from their own location, source the libraries at top level, and `cd` to the root before any work. The two type scripts set `SB_ENV_FILE="$WORKSPACE/.sarban/.env"`, `SB_TMP_DIR="$WORKSPACE/.sarban/tmp"`, `SB_SETUP_CMD="sarban setup"` and an `EXIT` trap that removes the generators' temp files from the root.

**`scripts/setup/setup-project.sh`**: the one entry point for a folder that is not a Sarban checkout.

```
setup-project.sh [--type single|polyrepo] [--root DIR] [--rerun] [--confirmed-codebase]
                 [--defaults] [--no-ai] [--select all|a,b] [--clone a,b] [--clone-url URL]… [-h]
```

1. Read `setup state --json` for the current folder.
2. Kind `checkout`: `exec <checkout>/scripts/setup/setup.sh` (`--defaults` is passed on).
3. Status `done`: the type is the recorded one. A different `--type` is an error (`this folder was set up as <type>; a rerun keeps the type`). Print `setup rerun-text`. Without `--rerun`, ask `Run setup again? [y/N]`.
4. Status `none`: the type is `--type`, else ask (`1) Single repo  2) Polyrepo workspace  [1]`). A refused root (`root_refused`) ends with its reason. For `polyrepo`, when `setup signs` prints anything and `--confirmed-codebase` was not given, print the signs and ask `Make it a polyrepo workspace anyway? [y/N]`; no ends with exit 1 and the message `Nothing changed.`
5. `exec` the type's script with `--root` and the other flags.

`--defaults` sets `SB_SETUP_DEFAULTS=1` and the mode `defaults`: no question is asked and no selector opens. Each question takes its default (the type is single, the codebase warning is no, a rerun is yes), `resolve_github_org`, `interactive_select` and `clone_additional_repos` get the mode `defaults`. `--no-ai` skips every `claude -p` step. `--select`, `--clone` and `--clone-url` set `SB_SETUP_SELECT`, `SB_SETUP_CLONE` and the URLs for `clone_repo_urls`.

**`scripts/setup/_project-common.sh`**: shared by the two scripts: the banner, `project_settings`, `project_kit` (ask per optional group, call `kit-install`, print the states), `project_machine_tools`, `project_git_exclude`, `project_record`, the closing summary.

- `project_settings TYPE`: make the folder file (0600, a comment line saying what it is) if missing. The base file is `$SB_SETUP_BASE_ENV` (`none` turns reuse off), else `setup base-env`. On a rerun first ask `Go through the settings again? [y/N]`; no keeps every earlier answer and only asks about base keys that are new since. Then `reuse_settings` (below). Then, for `full_name`, `email`, `username`, `github_username` with no value in either file: ask, with the default from `git config` and `gh` as `setup_env` does, and save the answer to the base file when it lacks the key (say `saved to <base file> as your default`), else to the folder file.
- `reuse_settings BASE FOLDER TYPE` (`_settings.sh`): with no base file it returns. For each key of `.env.example` in file order and then any other key of the base file, when the base value is not empty: never offer `REPO_SOURCES` or any `REPO_EXTERNAL_*` key; offer `GITHUB_ORG` only for `polyrepo`. Show `KEY = value` (a key whose name contains `TOKEN`, `SECRET`, `PASSWORD`, `WEBHOOK` or `KEY` shows as the first 4 characters, `…` and the length) and ask `use it in this folder? [Y/n/e=type another value/a=yes to all the rest]`. Yes writes nothing (the folder reads the base value live). No writes `KEY=` to the folder file. `e` writes the typed value to the folder file. The lists of reused, declined and own keys go into the record. With `SB_SETUP_DEFAULTS=1` every answer is yes, so nothing is written.
- `settings_get KEY`: the folder file's value when it has the key, else the base file's. The polyrepo script exports `GITHUB_ORG` from it before `resolve_github_org`.
- `project_machine_tools`: the turn hook (ask `Install the turn hook so the dashboard shows exact working / idle states? [Y/n]` only when the helper's `turn-hooks status` says it is missing; run `turn-hooks install`); PinchTab (`[y/N]`, skipped when installed); Claude Code plugins (`[y/N]` for single, `[Y/n]` for polyrepo; `SB_PLUGIN_SETTINGS="$SB_CODE_ROOT/.claude/settings.json"`; `SB_PLUGIN_SCOPE=project` for polyrepo, and for single `local` when `claude plugin install --help` lists it, else skip with a note).
- `project_git_exclude`: only in a git repo: `Keep Sarban's files out of this repo's git status (info/exclude, local only)? [Y/n]`.

**`scripts/setup/setup-single.sh`**, in order: banner (root, what will happen) → `project_settings` → `check_dependencies` → base branch (`dev` if `origin/dev`, else `main`, or `master` when only that exists; confirm with `ask_line`) → `project_kit` → `CLAUDE.md`: when the root has none, `claude` is on `PATH` and not `--no-ai`, ask `Write a CLAUDE.md for this repo with Claude? [Y/n]` and call `generate_claude_md_for` → `project_git_exclude` → `project_machine_tools` → `project_record` → summary (what was written, `sarban` to open the dashboard, `sarban setup` to rerun).

**`scripts/setup/setup-polyrepo.sh`**, in order:
1. Banner, `mkdir -p repos .claude .sarban`, `project_settings`, `check_dependencies`, `resolve_github_org "$mode"`, `project_kit`.
2. Discovery. `SB_EXCLUDE_ROOTS` is the Sarban dir. `REPO_SOURCES=repos`; the base file's `REPO_*` keys and the Sarban dir's `.claude/selected-repo*.txt` are never read. `discover_repos`. Then git repos that are direct children of the root (not `repos`), offered with `Use the N git repos already in this folder, where they are? [Y/n]` and recorded through `_record_repo` (a repo with no `origin` is listed as skipped, with the reason). `verify_github_repos`, `detect_backups`, `load_previous_selections`, `interactive_select "$mode"`.
3. Cloning. Ask `Git URLs to clone into repos/ (space separated, Enter for none)` and call `clone_repo_urls` with the answer and any `--clone-url`. When there is an org and `gh` works, `clone_additional_repos "$mode"` (the browser); it asks `ssh` or `https` once when `SB_CLONE_URL_TEMPLATE` is unset (default from `gh config get git_protocol`, else ssh). `integrate_cloned_repos`.
4. Generation: `generate_missing_claude_md` (ask first), `generate_context_file`, `generate_repo_list`, `generate_base_branches`, `generate_repo_details` (ask), `generate_repo_oneliners`, `generate_integration_map` (ask; say it can take minutes), `generate_additional_directories`. `generate_skills` is not called: the kit ships `repo-expert`, and that function deletes.
5. `project_machine_tools`, `project_record` (with `repos`), summary.

With no repos selected the script still finishes: it writes the empty lists, skips the Claude steps and says how to add repos (`sarban setup`).

What a rerun does follows from the above, and Part 6 puts it in words. Nothing in either script deletes a repo, a user's file or a setting.

### Part 5: `sarban` on the command line, and the bundle's contents

`scripts/sarban-project.sh <command> [args]` finds the root (`setup state --json`) and runs:

| Command | Runs |
|---|---|
| `setup [options]` | `scripts/setup/setup-project.sh [options]` in the current folder |
| `git <args>`, `status`, `branches`, `changes`, `pull` | `SB_WORKSPACE=<root> scripts/sb-git …`; only in a polyrepo root, else exit 1 with `not in a Sarban polyrepo workspace (run: sarban setup)` |
| `regenerate-context [args]` | `SB_WORKSPACE=<root> scripts/regenerate-context.sh …`; polyrepo only |

In a Sarban checkout these commands say to use `./sb`. `scripts/sbagents.py` forwards the words `setup`, `git`, `status`, `branches`, `changes`, `pull`, `regenerate-context` to `bash <root>/scripts/sarban-project.sh`, and lists them in `USAGE`.

`scripts/sbagents-install.py`: `PAYLOAD_GLOBS` gains what setup needs: `scripts/setup/*.sh`, `scripts/setup/kit.json`, `scripts/setup/templates/*`, `scripts/generate-missing-claude-md.sh`, `scripts/generate-repo-oneliners.sh`, `scripts/generate-integration-map.sh`, `scripts/regenerate-context.sh`, `scripts/_load-repo-paths.sh`, `scripts/sb-git`, `scripts/sarban-project.sh`, `scripts/sbagents-install.py`, `.env.example`, `.claude/settings.json`, and every `src` in `kit.json` (read the file; a folder is packed whole with the kit's skip rules). New option `--list-payload` prints the payload's relative paths, one per line; `tests/sbagents/sbagents.test.ts` builds its fake checkout from that list instead of its own copy of the globs.

### Part 6: the dashboard

New part `scripts/sb-agents-dash/dash_setup.py` (`class DashSetupMixin`), added to `PARTS` and to the bases in `dashboard.py`, and `sb-agents-setup.py` added to `CODE_FILES`. Keep every part at most 1000 lines. Use the `tui-design:tui-design` and `curses-tui` skills for this part.

State: `self._setup_state` holds `state()` for the project folder, read at start and again after a setup run (`_setup_refresh`). Never read it in `draw`.

**Colour**: `C_SETUP` in `prefs.py`: white on blue (`curses.COLOR_WHITE`, `curses.COLOR_BLUE`), set up when colour is on. `setup_button_attr()` returns `color_pair(C_SETUP) | A_BOLD`, or `C_DIM | A_REVERSE | A_BOLD` under `NO_COLOR` or with no colour. The label text carries the meaning; the colour only draws the eye.

**Models row**: labels `SETUP_LABEL = " Setup "` and `RERUN_LABEL = " Rerun setup "`. The button is drawn one blank cell left of `⛓ Chains`, only when Chains is drawn and the button still starts right of `rx + 2` (so on a narrow row it is the first to go; the menus still have it). `Setup` uses `setup_button_attr()`; `Rerun setup` uses `C_DIM | A_REVERSE`, like Chains. Its span is `self._setup_span`, its `_topbar_items` entry is `(x0, x1, "_action_setup")`, placed before Chains. Add it to the focused-label dict in `dash_draw.py`, to `TOPBAR_RIGHT_ACTIONS` (first), and give it its own tooltip text ("Set up Sarban in this folder" / "Run setup again in this folder"). Left / Right, Enter and a click then work through the code that already serves Chains. It shows on the tabs where Chains shows.

**Empty job area**: `_setup_cta_visible()` is true on the Jobs tab when the status is `none`, there are no rows, no search or filter is typed, and the zombie view is off. Then, drawn after the row loop (near `dash_draw.py` line 577), starting at `lay.rows_y + 1`, left-aligned with the table:

```
  Sarban is not set up in this folder.

   Setup    Enter or click

  Setup adds Sarban's tools for Claude Code here: for one repo, or for a
  workspace of several repos. It is optional: n starts a job without it.
```

The button is ` Setup ` in `setup_button_attr()`; while no tab, topbar or view button has the focus it is the focused thing and is drawn with `BUTTON_FOCUS_MARKS` around it. Its position is `self._setup_cta_span = (y, x0, x1)`, `None` when not drawn. Lines that do not fit are cut by the clip that already exists; with fewer than three free rows only the button line is drawn. In `_handle_key`, Enter on the Jobs tab with the CTA visible and no other focus runs `_action_setup`. In `_on_mouse`, a left click inside the span runs it. Up from it moves to the view row or the Models row as an empty table already does.

**Menus**: `_global_menu` puts `("Set up Sarban in this folder…", "", "_action_setup", ())` first when the status is `none`, or `("Rerun setup…", "", "_action_setup", ())` just above Settings when it is `done`. That covers `≡` and the right-click on empty space. The row menus (`job_action_entries` with a row) do not get it. Add a line to the Dashboard section of the `?` help.

**`_choice_dialog(title, lines, choices, default=0)`**: a box built like `_bg_dialog` (`_menu_frame`, `menu_nav`, `_menu_mouse`): a bold title, the lines of text, then the choices `(id, label, text)` with the cursor on `default`. ↑/↓, Enter, the digits, a click on a choice; Esc or `q` returns `None`. Lines are at most 70 cells; the caller wraps. All three setup dialogs use it.

**`_action_setup`**, built from small methods so tests can patch each:

1. Kind `checkout`: `_choice_dialog("Run ./sb setup in this Sarban checkout?", rerun_lines(state), [Cancel, Run ./sb setup])` with the cursor on Cancel, then run.
2. Status `done`: `_choice_dialog("Rerun the <type> setup?", rerun_lines(state), [("cancel", "Cancel", "leave everything as it is"), ("run", "Rerun setup", "go through the steps again")])` with the cursor on Cancel. Anything but `run` leaves everything as it is and flashes `Setup not run`. The type is the recorded one; the type picker is not shown.
3. Status `none`: `_setup_pick_type()`: `_choice_dialog("Set up Sarban in <root name>", ["Setup is optional. The dashboard works without it."], …)` with two choices and the cursor on the first: `Single repo` ("this folder is one codebase; adds the tools on top of it") and `Polyrepo workspace` ("this folder will hold several repos under repos/, with a map of how they connect"). For `Polyrepo workspace`, when `codebase_signs(cwd)` is not empty: `_choice_dialog("This folder looks like one codebase", [each sign, "", "A polyrepo workspace clones other repos into repos/ here and writes", "CLAUDE.md and .claude/ files beside your code."], [("back", "Back", "choose again"), ("go", "Make it a polyrepo workspace anyway", "")])` with the cursor on Back. Back returns to the picker.
4. Run: `_setup_run(argv, root)`. `argv` is `setup_argv(...)`: `bash <code root>/scripts/setup/setup-project.sh --type <type> --root <root>` plus `--rerun` or `--confirmed-codebase` as answered; `$SB_AGENTS_SETUP_BIN` replaces the script path (tests). In the side panel host with a job open, zoom the dashboard's pane for the run and put it back after (the selectors need the width). It runs inside `_terminal_released()` the way `_slack_signin_claude` does: print one line saying what runs, `subprocess.run(argv, cwd=root)`, catch `KeyboardInterrupt` and `OSError`, then always print `Press Enter to return to the dashboard` and wait.
5. After: drop the settings cache, `_setup_refresh()`, `reload()`, and flash `Setup finished: <type>` when the status is now `done`, else `Setup did not finish (exit N)`.

`rerun_lines(state)`, at most 12 lines of at most 70 cells. The root is on its own line with `$HOME` shown as `~`, cut in the middle when long:

- single: `Folder: <root>`; `Set up <date> as a single repo. Run <n> times.`; `A rerun goes through the same steps again. It:`; `  asks about Sarban's settings that are new since, and offers to`, `  go through all of them again`; `  updates Sarban's skills, agents and rules that you have not edited`; `  leaves the ones you edited alone and lists them`; `  offers the tool groups you skipped last time`; `  checks the turn hook and the optional tools again`; `It does not touch your code, commits, jobs, chains or queues.`
- polyrepo: the first six lines of single, then `  scans repos/ again with your selection kept, and can clone more`; `  rewrites the repo lists and base branches`; `  rebuilds repo details and the integration map only when the repo`, `  list changed or they are missing`; `It never deletes a repo. It does not touch commits, jobs or chains.`
- checkout: `Folder: <root>`; `Runs ./sb setup there: settings, repo selection, cloning and the`, `generated context files. Your previous choices are the defaults.`

When the scripts are finished, check each line against what they do and correct the text or the script.

### Part 7: the package and the release

`scripts/sbagents-install.py`:
- `--release TAG`: the manifest gets `"release": TAG` and an empty `source_root`. It refuses (exit 1, naming the files) outside a git repo, and when the real path of any payload file is untracked (`git ls-files --error-unmatch`) or differs from `HEAD` (`git diff --quiet HEAD --`), so nothing local can get into a release.
- `--from-bundle FILE`: install that built file (to `--bin-dir`, with the `sarban` alias, `--force` as now) instead of building one.

`scripts/sbagents.py`: `sarban install [--bin-dir DIR] [--force]`, only when it runs as a bundle: unpack, then run the unpacked `scripts/sbagents-install.py --from-bundle <own archive> …`. `--version` also prints the release tag.

`scripts/install.sh` (bash 3.2 safe, no bash 4 syntax):

```
curl -fsSL https://github.com/andfaulkner/sarban/releases/latest/download/install.sh | bash
install.sh [--version vX.Y.Z] [--bin-dir DIR] [--from DIR_OR_URL] [--force] [-h]
```

It checks for `python3` 3.10 or newer, downloads `sarban` and `SHA256SUMS` into a new temp folder (`curl`, else `wget`; `--from` names a local folder or another base URL; `SARBAN_REPO` overrides `andfaulkner/sarban`), checks the sha256 (`shasum -a 256` or `sha256sum`) and stops on a mismatch, runs `python3 <temp>/sarban install --bin-dir …`, removes the temp folder, and prints what to do next (`cd` into a repo or an empty folder, run `sarban`, press Setup). When no bash 4 or newer is on `PATH` or in `/opt/homebrew/bin` or `/usr/local/bin`, it says that Setup needs one (`brew install bash`); the dashboard itself does not.

`scripts/package-release.sh [--tag vX.Y.Z] [--out DIR] [--source-root DIR]` (default tag: `v` + the version in `package.json`; default out: `dist/`): builds `dist/sarban` with `--release`, copies `install.sh`, writes `SHA256SUMS` for both. `./sb package` runs it. `dist/` is ignored by the deny-all `.gitignore`. Tests pass `--source-root` a temp git copy, never the shared working tree.

`.github/workflows/release.yml`: on a pushed tag `v*`, `permissions: contents: write`. Steps: checkout; Node 22 and `npm ci`; Python 3.12; fail unless the tag equals `v` + `package.json`'s version; `npx vitest run --project setup-project`; `scripts/package-release.sh --tag "$GITHUB_REF_NAME"`; a smoke test with a temp `HOME` (install from `dist/` into a temp bin dir; `sarban --version` names the tag; in a new temp git repo `sarban setup --type single --defaults --no-ai` exits 0 and writes `.sarban/setup.json`; in a new empty folder `sarban setup --type polyrepo --defaults --no-ai --clone-url <a local bare repo> --select all` exits 0 and lists the repo in `.claude/selected-repos.txt`); then `gh release create "$GITHUB_REF_NAME" dist/sarban dist/install.sh dist/SHA256SUMS --generate-notes --notes "<the install line>"` with `env: GH_TOKEN: ${{ github.token }}`.

`.github/workflows/sb-agents-tests.yml`: add `scripts/setup/**` and `tests/setup-project/**` to its paths and a second job that runs `npx vitest run --project setup-project`.

### Tests

| Where | Covers |
|---|---|
| `tests/setup-env`, `tests/discover-repos`, `tests/clone-repos`, `tests/sb-menu` (existing) | still pass after Part 1; new cases for `SB_ENV_FILE`, `SB_EXCLUDE_ROOTS`, the clone URL template, `SB_SETUP_CLONE`, `SB_SETUP_SELECT`, `clone_repo_urls`, `SB_WORKSPACE` |
| `tests/sb-agents/test_setup_state.py` + `setup-state.test.ts` | `state` for every kind and status; `find_record` (a single record does not cover a repo beside or below it, a polyrepo record covers its listed repos, `$HOME` is never a root); `new_root`; `codebase_signs` (each sign, the folder-of-repos case, an empty folder); the record (created, rerun keeps `created_at`); `rerun_lines` (line lengths too); `setup_argv`; `env_values`, `env_value` and `env_write_path` with a folder file (a reused key reads the base value, a declined key reads empty, an own key wins, a checkout ignores a folder file) |
| `tests/sb-agents/test_setup_kit.py` (same `.test.ts`) | every `src` in `kit.json` exists and is not a path through a symlink; groups per type; install, current, updated, kept; templates; the exclude block written once |
| `tests/setup-project/*.test.ts` (new Vitest project `setup-project` in `vitest.config.ts`) | `reuse_settings` (yes writes nothing, no writes `KEY=`, edit, yes to all, masked secrets, `REPO_*` never offered, `GITHUB_ORG` only for polyrepo); the dispatcher (default type is single, rerun keeps the type, a different `--type` fails, the codebase warning and its no, `$HOME` refused); `setup-single.sh` and `setup-polyrepo.sh` end to end in temp folders with a temp `HOME`, stub `claude` / `gh` / `npm` first on `PATH`, answers on stdin, no terminal: a first run, a rerun, a user-edited kit file, no token copied into the folder, a fake Sarban dir with repos that must never appear, in-place child repos (with and without `origin`), `--clone-url` from local bare repos, `--select`, `--defaults`, no repos at all, no temp file left in the root |
| `tests/sb-agents/test_dash_setup.py` + `dash-setup.test.ts` | the label per state; the button's place left of Chains, its attribute (blue, and the `NO_COLOR` fallback), narrow rows; focus and Enter; click; the empty-area button (shown only when not set up, no rows, no search), its Enter and click; the `≡` and empty right-click menus have the entry and a job row's menu does not; `_choice_dialog` (default, keys, Esc); the type picker opens on single; the codebase box is needed for polyrepo and Back returns to the picker; the rerun box shows `rerun_lines`, opens on Cancel, keeps the type and does not run on Cancel; the argv; the pane zoom; the state is read again after a run |
| `tests/sb-agents/integration_setup.py` + `setup-integration.test.ts` (PTY, `ht`) | the real dashboard in a temp git repo: the Setup button is on screen, Enter opens the picker, Enter runs a stub (`SB_AGENTS_SETUP_BIN`) that writes the record, the dashboard comes back and shows `Rerun setup`; a second scenario runs the real `setup-project.sh` and answers its prompts, the repo selector included |
| `tests/sbagents/*.test.ts` | the payload has the setup files; `--list-payload`; `sarban setup` from an unpacked bundle; `--release` refuses a dirty or untracked payload file and a folder that is not a git repo; `sarban install`; `install.sh --from <dir>` (good and bad checksum, old python); `package-release.sh` writes the three files and matching sums |

## Steps

Each step first reads this doc and checks what is already done (`git log --oneline -40`, the files it is to make), so a rerun picks up where the last attempt stopped. Each step ends by appending a section to Status (what was done, what was assumed, anything left) and committing its work, the status section included.

1. **Move `setup.sh`'s functions into library files** (Part 1a). Checks: `for f in scripts/setup/*.sh; do bash -n "$f" || echo "FAIL $f"; done`; the `declare -f` comparison for every moved function; `npx vitest run --project setup-env --project discover-repos --project clone-repos --project sb-menu`; `scripts/setup/setup.sh --help` prints the usage.
2. **New library behaviour** (Part 1b) with tests. Checks: the same four Vitest projects; `bash -n` on every changed script.
3. **Data layer** (Part 2, without the kit functions): `scripts/sb-agents-setup.py`, the helper's `setup` subcommand, the settings functions, `where`, `test_setup_state.py`. Checks: `python3 -m py_compile scripts/sb-agents-setup.py scripts/sb-agents-helper.py`; `npx vitest run --project sb-agents tests/sb-agents/setup-state.test.ts tests/sb-agents/anywhere.test.ts`; then the whole `sb-agents` project, because the settings change touches the Jira and PR code.
4. **Kit** (Part 3): `kit.json`, the templates, the audit of each kit file, `kit_*` and `git_exclude`, `test_setup_kit.py`. Checks: `npx vitest run --project sb-agents tests/sb-agents/setup-state.test.ts`; `npx vitest run --project claude-chain --project chain-watch` if a chain skill changed.
5. **Dispatcher, shared pieces and the single-repo script** (Part 4 except polyrepo), the `setup-project` Vitest project with the settings, dispatcher and single-repo tests. Checks: `npx vitest run --project setup-project`.
6. **The polyrepo script** (rest of Part 4) and its tests. Checks: `npx vitest run --project setup-project --project discover-repos --project clone-repos`.
7. **Command line and bundle contents** (Part 5) with tests. Checks: `npx vitest run --project sbagents --project setup-project`.
8. **Dashboard: state, colour, Models-row button, menus, `_choice_dialog`** (Part 6 up to and including `_choice_dialog`, with `_action_setup` as a stub that flashes a message). Checks: `npx vitest run --project sb-agents`; `python3 scripts/sb-agents-dash.py --render` still prints the jobs.
9. **Dashboard: empty-area button, the setup flow, the PTY test** (rest of Part 6). Checks: `npx vitest run --project sb-agents`; the PTY test outside the sandbox.
10. **Package** (Part 7): the installer options, `sarban install`, `install.sh`, `package-release.sh`, `./sb package`, both workflows, tests. No push, no tag. Checks, after the commit: `npx vitest run --project sbagents`; `scripts/package-release.sh --tag v0.0.0-test --out "$TMPDIR/sarban-dist"` then `bash scripts/install.sh --from "$TMPDIR/sarban-dist" --bin-dir "$TMPDIR/sarban-bin"` with a temp `HOME`.
11. **Docs**: README (install from a release, the Setup button, the two setups, how settings are reused, what a rerun does, `sarban` commands, the limits, that a repo under a checkout's `repos/` gets `./sb setup`), `CLAUDE.md` (a short section plus the command and directory tables), `docs/reference/sb-agents-code-map.md` (the new files, the record, the settings rule, the env overrides), `.claude/rules/setup-script.md`, `./sb help`. Check each claim against the code. Checks: `npx vitest run --project sb-menu`.
12. **Check the whole feature**: run every Vitest project that does not need Docker, and the PTY tests outside the sandbox. Build a bundle and, with a temp `HOME`, cache, config and bin dir, walk the four cases the user named under `ht`: a new git repo shows the Setup button in the job area and setup runs from it; an empty folder becomes a polyrepo workspace with two local repos and generated context (stub `claude`); a job can be started in a folder that was never set up (fake `claude`); a set-up folder shows `Rerun setup`, describes the rerun and keeps its type. Compare the result with this doc point by point, `rerun_lines` included, fix what is small, and write a status: what works, what does not.
13. **Release**: stop if step 12's status says something does not work. Check `gh repo view andfaulkner/sarban --json visibility`. Set `package.json` to `0.2.0` by hand, rename `## Unreleased` in `CHANGELOG.md` (or add the entry in the file's own form), commit. `git push -u origin sarban-setup`. Tag `v0.2.0` on that commit and push only that tag (`git push origin v0.2.0`). Find the run (`gh run list --workflow release.yml --limit 1 --json databaseId,status`) and wait for it with a limit (`gh run watch <id> --exit-status`, at most 30 minutes). Check the release has `sarban`, `install.sh` and `SHA256SUMS`. Then, with a temp `HOME` and bin dir, run the README's install line for real, check `sarban --version` names `v0.2.0`, and run `sarban setup --type single --defaults --no-ai` in a new temp git repo. Write the last status section.

## Risks

- **`setup.sh` changes behaviour in the move.** Step 1 only moves text. If a test that cut `setup.sh` cannot be kept in spirit, say so in the status rather than deleting it.
- **A test waits on the keyboard.** The selectors read `/dev/tty`. No test may reach them: use `--defaults`, `--select`, `--clone`, `--clone-url`, with stdin closed or scripted. Only the PTY test drives the real selector.
- **A kit file that assumes the Sarban checkout.** Leave it out of the kit; do not ship a skill that tells Claude to run a command the folder does not have.
- **`claude -p` in tests.** Never call the real `claude`, `gh` (network) or `npm install -g` in a test: put stubs first on `PATH` and use a temp `HOME`. Never run the real install into `~/.local/bin` or write to the real `~/.claude` or `~/.config`.
- **Tokens.** Setup never copies a base value into a folder. A test checks that no token from the base file is in the root after a run.
- **The dashboard draws on every tick.** No subprocess and no walk of the disk in `draw`; read the setup state at start and after a setup run only.
- **The Models row is tight.** If the new button would push Chains or `≡` off a row where they showed before, the button gives way, never they.
- **Bundle paths move.** Nothing written into a root or into `~/.claude` may point into the code root when that is an unpacked bundle.
- **Linux.** The release workflow runs on Ubuntu. A failure there that is a real portability bug gets fixed; do not weaken the tests or the smoke test.
- **The release.** Never move or delete a pushed tag, and never push other tags. If the workflow fails before it makes the release, fix the cause and release the next patch version (`v0.2.1`: bump `package.json`, commit, push, tag). If a release cannot be made after two tries, stop and say exactly what failed.
- **A step cannot ask.** If this doc is unclear, choose the most reasonable reading, write the assumption in your status section and carry on.
- Do not edit `scripts/claude-chain` or `scripts/chain-watch.py`: they run this chain.

## Status

## Status — 2026-12-13 — step 1: move `setup.sh`'s functions into library files

Done (Part 1a, a pure move). Branch `sarban-setup`, nothing pushed.

New files under `scripts/setup/`, each with a short header comment, then the moved text with its section comment lines:
- `_ui.sh`: colours, `info` / `warn` / `error` / `ok`, `prompt_env_value`
- `_settings.sh`: `setup_env` (with the "Phase 0: Environment setup" comment)
- `_deps.sh`: `check_dependencies`, `install_pinchtab`, `parse_remote`
- `_discovery.sh`: the `DIR_*` arrays and the others, `_record_repo`, `discover_*`, `verify_github_repos`, `detect_backups`, `extract_description`
- `_selection.sh`: the `SELECTED_REPOS` / `PREVIOUS_SELECTED` declarations, `load_previous_selections`, the selectors, `prompt_custom_repos`, `integrate_cloned_repos`
- `_context.sh`: the six `generate_*` functions up to `generate_additional_directories`
- `_statusline.sh`: `setup_statusline`

`setup.sh` (149 lines now) keeps the bash 4 guard, its variables, `setup_coworkers`, `maybe_migrate_repos`, `main`, and the `source` lines. It sources `_ui`, `_settings`, `_deps`, then `_env-utils`, `_github-utils`, `_repo-utils`, then `_discovery`, `_selection`, `_context`, `_statusline`, then `setup-clone-repos`, `setup-git-credentials`, `setup-plugins` and the three generators, all at top level. Order of top-level effects is the same as before.

Tests pointed at the new files:
- `tests/setup-env/unit.test.ts`: `prompt_env_value` cut from `_ui.sh`, `_settings.sh` sourced.
- `tests/discover-repos/unit.test.ts`: cuts from `_discovery.sh`; the scaffold now sources `_repo-utils.sh` itself, because that `source` line stays in `setup.sh`.
- `tests/install-pinchtab/docker/run-install.sh`, its `Dockerfile` and `integration.test.ts` now stage and cut `_deps.sh`; `.gitignore` ignores the staged `tests/install-pinchtab/docker/_deps.sh` instead of `setup.sh`. Docker was not run.

Checks:
- `bash -n` on every `scripts/setup/*.sh` and on `run-install.sh`: no FAIL.
- `declare -f` comparison (throwaway script in `$TMPDIR`): the 29 moved functions (`prompt_env_value info warn error ok setup_env check_dependencies install_pinchtab parse_remote _record_repo discover_from_repos_dir discover_from_external discover_repos verify_github_repos detect_backups extract_description load_previous_selections interactive_select select_with_gum select_with_bash prompt_custom_repos integrate_cloned_repos generate_context_file generate_repo_list generate_base_branches generate_skills generate_repo_details generate_additional_directories setup_statusline`) printed the same text from the new files as from `git archive 0c745195` (the version before step 1): `29 same`, `0 DIFF`.
- Line check: every non-blank line of the old `setup.sh` is in the new set; the only added lines are the file headers and the `source` lines.
- `npx vitest run --project setup-env --project discover-repos --project clone-repos --project sb-menu`: 87 passed.
- `bash scripts/setup/setup.sh --help`: prints the usage, exit 0.

Notes for the next step:
- The `DIR_*` and `SELECTED_REPOS` arrays are declared at top level of their library files, so each library must be sourced at top level, not inside a function.
- Commits 3164271f, 52d43ecf and af9bcd08 were made for this step. The first two test edits were committed with an escaping bug in `tests/setup-env/unit.test.ts` (an awk pattern inside a template literal needs `\\(`); the fix is in the commit that carries this status section.
- `.claude/rules/setup-script.md` still describes `main`'s order correctly. It does not yet say where the functions live; that is listed under step 2.

## Status — 2026-12-13 — step 2: new library behaviour (Part 1b)

Done. Branch `sarban-setup`, nothing pushed. Commits `ff67b656` to `9db4d938`, plus the one that carries this section.

What was added:
- `scripts/setup/_defaults.sh` holds the whole table. Each library sources it at its top: `_ui`, `_settings`, `_deps`, `_github-utils`, `_discovery`, `_selection`, `_context`, `_statusline`, and also `setup-clone-repos.sh`, `setup-plugins.sh`, `setup-git-credentials.sh` and the three `scripts/generate-*.sh`. In the scripts that can run on their own, it is sourced after their standalone bootstrap, because that bootstrap checks for an unset `WORKSPACE`. It also defaults `ORG_NAME`, `GITHUB_HOST`, `GH_AVAILABLE` and `EXCLUDED_REPOS`, so each file can be sourced alone under `set -u`. `_env-utils.sh` and `_repo-utils.sh` read none of these variables and do not source it.
- `_ui.sh`: `ask_yes_no PROMPT y|n` adds the `[Y/n]` / `[y/N]` hint itself, asks again after an answer that is not y or n, and takes the default on Enter or end of input. `ask_line PROMPT DEFAULT` prints the answer. Both write the prompt to stderr. With `SB_SETUP_DEFAULTS=1`, both print `… (default)` to stderr and do not read stdin.
- `$SB_ENV_FILE` replaces `$WORKSPACE/.env` in `setup_env` and `resolve_github_org`, and `setup_env` reads `$SB_ENV_EXAMPLE`. `$SB_TMP_DIR` replaces `$WORKSPACE/tmp` in `REPO_CACHE_DIR` and `setup_git_credentials`. `setup-coworkers.sh` runs as its own process and ignores the caller's `WORKSPACE`, so it uses `${SB_ENV_FILE:-…}` and `${SB_TMP_DIR:-…}`. Those apply only when exported.
- `stat -c %Y` is tried before `stat -f %m` in `_github-utils.sh` and `regenerate-context.sh`.
- `_discovery.sh`: `_sb_path_excluded`, which `_record_repo` calls after the name check. It compares both the path as given and the physical path, so a symlinked spelling matches. A sibling with the same prefix does not match.
- `_selection.sh`: `SB_SETUP_SELECT` is checked in `interactive_select` before the mode, by `_select_from_list`. `all` takes every candidate. A list takes the discovered names in list order, each once, and warns about unknown ones.
- `setup-clone-repos.sh`:
  - `clone_url_for` fills the template.
  - `_clone_one` does the clone and prints the status line. The browser loop uses it too, so with the default template it prints and clones exactly what it did before.
  - `_clone_named_repos` handles `SB_SETUP_CLONE`. It runs before the mode, `REPO_SOURCES` and `gh` checks. It skips excluded names and repos already in `repos/`, and needs `ORG_NAME` only when the template has `{org}`.
  - `clone_repo_urls URL…` takes the name from the URL's last part after the last `/` or `:`, without `.git`.
- `setup-plugins.sh` reads `$SB_PLUGIN_SETTINGS` and passes `--scope "$SB_PLUGIN_SCOPE"` on both `claude plugin` calls.
- `$SB_SETUP_CMD` now appears in the `local-repos.md` header, the `repo-details.md` prompt, the clone and generator "run … first" messages, and `regenerate-context.sh` (`${SB_SETUP_CMD:-./sb setup}`). The repo-details prompt is a quoted heredoc, so the command is put in after the heredoc with `${prompt//"./sb setup"/…}`.
- `generate_claude_md_for DIR NAME` in `generate-missing-claude-md.sh`. It returns 0 when `CLAUDE.md` was written and 1 otherwise, and removes the temp file when Claude fails. `generate_missing_claude_md` calls it for each repo.
- `scripts/sb-git` and `scripts/regenerate-context.sh` take `WORKSPACE` from `$SB_WORKSPACE` when it is set. `regenerate-context.sh` then `cd`s there. It does not `cd` when `SB_WORKSPACE` is unset, as before.
- `.claude/rules/setup-script.md` now has a table of which file holds which function, the variable table, and the `/dev/tty` warning for tests.

Assumptions:
- `SB_CLONE_URL_TEMPLATE` stays unset in `_defaults.sh`. The default is `SB_CLONE_URL_TEMPLATE_DEFAULT='git@{host}:{org}/{repo}.git'`, which `clone_url_for` uses when the variable is unset or empty. This lets step 6 tell whether the user chose a template before it asks ssh or https.
- The defaults are set when a file is sourced, so a caller sets `WORKSPACE`, `SB_ENV_FILE` and the rest before sourcing the libraries.
- `sb-git`'s own "Run 'sb setup' first" text was left as it was. Its exit 1 for a missing repo list happens inside a process substitution, so `branches` still exits 0, as before. The test checks the message only.

Checks:
- `bash -n` on `scripts/setup/*.sh`, `scripts/sb-git`, `scripts/regenerate-context.sh` and `scripts/generate-*.sh`: no FAIL.
- I compared `declare -f` for every function of the sourced files against `git archive 87e41214`, the commit before this step. 35 functions are the same. Nine are new. Twelve changed, and each is one of the intended changes above.
- `npx vitest run --project setup-env --project discover-repos --project clone-repos --project sb-menu`: 146 passed, up from 87. New tests:
  - `tests/setup-env/overrides.test.ts`: the defaults (each library alone under `set -u`), `ask_yes_no`, `ask_line`, `SB_ENV_FILE`, `SB_TMP_DIR` with the cache age, `SB_SETUP_CMD`, the plugin variables (stub `claude`), `generate_claude_md_for`, and `SB_WORKSPACE` for `sb-git` and `regenerate-context.sh`.
  - `tests/discover-repos/overrides.test.ts`: `SB_EXCLUDE_ROOTS` and `SB_SETUP_SELECT`. A stub `gum` shows that no selector ran.
  - `tests/clone-repos/unit.test.ts`: `clone_url_for`, `SB_SETUP_CLONE` and `clone_repo_urls`, using local bare repos over `file://`.
- `bash scripts/setup/setup.sh --help` prints the usage.

Note for the next steps: my edits were committed by something else in the session as I made them (the commits above). The work tree was clean before this section.

## Status — 2026-12-13 — step 3: data layer (Part 2, without the kit)

Done. Branch `sarban-setup`, nothing pushed. My edits were again committed by something else in the session as I made them (13 commits after `7a1ed151`); this section is committed with the commit that carries it.

What was added:
- `scripts/sb-agents-setup.py`: `find_checkout`, `git_top`, `find_record`, `new_root`, `root_refused`, `state`, `codebase_signs`, `rerun_lines`, `setup_argv`, `read_record`, `write_record`, `project_env`, plus `sarban_dir(root, create)` (makes `.sarban/` with the `*` `.gitignore`; the module cannot use the helper's `project_tmp_dir`). `kit_*` and `git_exclude` are left for step 4.
- `scripts/sb-agents-helper.py`:
  - `_setup_module()`; `project_env_path()` (cached 5 s per cwd, `drop_settings_cache()`), `env_values()`, `env_value()` (process env, then `env_values()`), `env_write_path()`, `env_write_paths_text(keys)` for messages.
  - `save_username`, `save_jira_credentials`, `save_slack_user_token` write each key to `env_write_path(key)` when no `path` is passed; with `path` they behave as before. `save_username` checks `github_username` in `env_values()`.
  - `setup state [--json] [--dir D]`, `signs [--json] [--dir D]`, `rerun-text [--dir D]`, `base-env`, `record --root R --type T [...]`. `record` refuses `$HOME` and `/`, a missing folder, and a type that differs from the recorded one (`a rerun keeps the type`).
  - `where` gains `setup` (`<status> <type or -> <root>`) and `project_env_file`.
- Readers and writers routed: `prs_fetch.slack_token_source` reads `env_values()`. The three "Saved … to <path>" messages in `dash_settings_more.py` and `dash_settings_tags_slack.py` name `env_write_path`. Every other reader already went through `env_value` (the Jira module takes it as an argument). `scripts/what-next.py` reads `<root>/.env` itself; it is a checkout-only tool, so it was left alone.
- `docs/reference/sb-agents-code-map.md`: a row for `sb-agents-setup.py` and the settings rule.
- Tests: `tests/sb-agents/test_setup_state.py` (39 tests) + `setup-state.test.ts`. `test_anywhere.py`'s hand-made bundle now copies `sb-agents-setup.py` and expects the two new `where` keys. The real bundle already packs it (`scripts/sb-agents-*.py`).

Assumptions:
- `find_record`: the walk stops at `$HOME` (never looks in it or above it) and at `/`. A record whose root sits inside a git work tree above it (a polyrepo folder inside some repo) still covers its root and plain folders under it. A record with an unknown type is ignored.
- `project_env()` is also None in a Sarban checkout, so the helper and `where` agree.
- `setup_argv` for a checkout is `bash <checkout>/sb setup` (that checkout's own `./sb setup`); `SB_AGENTS_SETUP_BIN` replaces the script path there too, with `setup` as its argument.
- `rerun_lines` for polyrepo is the first six single lines (line 2 says "as a polyrepo workspace") plus the five polyrepo lines: 11 lines. "Run 1 time" / "Run N times". It returns `[]` for a folder that is not set up. It takes an optional `home` for the `~`.
- The record's `settings.base` is `$SB_SETUP_BASE_ENV` when set (`none` → `null`), else `workspace_env_path()`. `sarban.version` is the bundle version or `checkout`; `sarban.release` is the manifest's `release` or `null`. An option not given to `setup record` keeps the old value; `--groups` sets `kit.groups` and keeps `kit.files`.
- `sb-agents-setup.py` is not yet in the dashboard's `CODE_FILES`: Part 6 (step 8) adds it.

Checks:
- `python3 -m py_compile scripts/sb-agents-setup.py scripts/sb-agents-helper.py`: OK.
- `npx vitest run --project sb-agents tests/sb-agents/setup-state.test.ts tests/sb-agents/anywhere.test.ts`: 4 passed.
- `npx vitest run --project sb-agents` (outside the sandbox): 262 passed, 2 failed. Both fail the same way on `HEAD` before this step's code (checked from a `git archive` copy), so they are not from this step:
  - `test_dash_auto_refresh.py`: expects 30 s, but `7bd28c20` set `AUTO_REFRESH_SECS = 15` without updating the test.
  - `integration_panel.py`: the four `narrow:` scenarios (tmux zoom state).

## Status — 2026-12-13 — step 4: the kit (Part 3)

Done. Branch `sarban-setup`, nothing pushed. My edits were again committed by something else in the session as I made them (`82c50367` to `f14de02b`). This section is committed with the commit that carries it.

What was added:
- `scripts/setup/kit.json`: groups `core` (required), `sidekick`, `pr`, `polyrepo` (polyrepo, required) and `specialists`. A file entry can carry `types` (applies to those types only) and `if_missing`. Every `src` is a real path: `fix-pr-loop` comes from `.devin/skills/fix-pr-loop` and goes to both `.claude/skills/` and `.devin/skills/`.
- `scripts/setup/templates/`: `rule-sarban-single.md.tmpl`, `rule-sarban-polyrepo.md.tmpl` and `polyrepo-CLAUDE.md.tmpl`. Both rule files carry the "Background Jobs Commit Their Own Work" rules without the Sarban-only parts (no Stop hook, no `SB_AUTO_COMMIT`, no `./sb bg`).
- `scripts/sb-agents-setup.py`:
  - `load_kit`, `kit_groups`, `kit_values`, `kit_files`, `kit_install`, `kit_status`, `kit_exclude_paths`, `exclude_block`, `git_exclude`.
  - `update_record`, which writes fields without counting a run.
  - `KitError`.
  - Atomic writes are shared by the record and the kit (`_write_atomic`).
- `scripts/sb-agents-helper.py`: `setup kit-groups --type T [--json]`, `kit-install --root R --type T --groups a,b [--set KEY=VALUE]… [--json]`, `kit-status --root R [--json]` and `exclude --root R`. Text output is `<state><TAB><dest>`. `kit-groups` prints `<id><TAB>required|yes|no<TAB><title>`. Errors exit 1, usage errors exit 2.
- `tests/sb-agents/test_setup_kit.py` (26 tests), run as a third `it` in `setup-state.test.ts`.

The audit, file by file:

| File | Decision | Why |
|---|---|---|
| `.claude/agents/sidekick.md` | ship as is | nothing Sarban-only |
| `.claude/rules/sidekick.md` | ship as is | written to work in every project already (`sidekick install` copies it to `~/.claude`). The status-bar and `SB_SIDEKICK` lines stay true or harmless |
| `commit` skill | ship as is | git only |
| `create-pr` skill | reworded (2 lines) | it read `.claude/base-branches.txt`, which a single repo does not have. Now: that file when the project has one, else the base branch the project's rules or `CLAUDE.md` name (the single rule names it), else `main` |
| `fix-pr-checks` skill + scripts | ship as is | its scripts are called by `<skill-dir>`. `navigate-to-repo.sh` checks `repos/` only when it exists, then the current repo, then a child folder |
| `fix-pr-loop` skill (`.devin/skills`) | reworded (1 line) | `WS` was "the directory holding `./sb`". Now it is the project root whose `.claude/skills/` holds `fix-pr-checks`, which is the same folder in a Sarban workspace. The `./sb bg` in its list of non-interactive runs is only an example, not a command to run |
| `review-pr` skill | **left out** | written in one person's voice, reads `SLACK_REACTIONS_ENABLED` from a `.env` a project folder does not have, and uses Slack MCP tools |
| `create-chain`, `feature-chain` skills | **left out (whole `chains` group dropped)** | both need `claude-chain` / `chain-watch` on `PATH`. Only `./sb chain-install` from a checkout puts them there, and that same install already links both skills into `~/.claude/skills` for every project. A copy in the root would shadow that live link with a stale copy. With a release install, the skills would tell the user to run `./sb chain-install` from a checkout they do not have |
| `integration-finder` agent + skill | ship as is | they read `.claude/selected-repos.txt` and `selected-repo-paths.txt`, which a polyrepo root has |
| `repo-expert` skill | reworded (4 lines) | it read `repos/<repo>/…`. Now it takes the folder from `.claude/selected-repo-paths.txt`, else `repos/<repo>/`, so repos kept in place in a polyrepo root work |
| `debugger` agent | reworded (1 line) | `./sb branches` → "`./sb branches` in a Sarban checkout, `sarban branches` in another workspace" (Part 5 adds `sarban branches`) |
| `react-specialist` agent | reworded (1 line) | `repos/<name>/CLAUDE.md`, or the folder `selected-repo-paths.txt` gives |
| other specialists (`code-reviewer`, `docker-expert`, `frontend-developer`, `performance-engineer`, `php-pro`, `refactoring-specialist`, `security-auditor`, `sql-pro`, `test-automator`, `typescript-pro`) | ship as is, **polyrepo only** | each one reads `.claude/repo-details.md` and `.claude/integration-map/`, which only a polyrepo root has. In a single repo they would point at missing files |

Assumptions:
- The `specialists` group is polyrepo only, not "both, default no for single" as the plan's table said. Same reason as in the audit table.
- `kit_install` writes the record through `update_record`. With no record yet, it makes one with `runs: 0`, and `write_record` at the end of the run makes it 1. So `state()` says `done` once the kit is in, even if the run stops after that. A rerun then picks it up with its type kept. Step 5 can check `runs` if it needs "finished at least once".
- Template values are layered:
  1. Defaults: `TYPE`; `ROOT_NAME`; `DATE` (the record's `created_at` day, so reruns render the same text); `BASE_BRANCH` (the record's `base_branch`, else `main`).
  2. The values the last `kit_install` used (`kit.values` in the record).
  3. `--set`.
  So a rerun without `--set` keeps the earlier base branch.
- The record's `kit.groups` is the groups installed this run, required ones included. `kit.files` keeps entries from earlier runs: nothing is deleted, and an edited file keeps Sarban's old sha, so it counts as edited.
- A dest that is a symlink, or sits under one in the root, is `kept` and never written through. Inside a folder `src`, symlinks are skipped too, like `__pycache__`, `node_modules`, `tests` and dot folders.
- `if_missing` (the polyrepo `CLAUDE.md`) behaves like the general rule: a `CLAUDE.md` Sarban did not write is never replaced.
- `kit_status` states: `current`, `stale` (Sarban's copy, unedited, older than the code), `edited`, `kept` (the user's own file, never recorded) and `missing`.
- `exclude` lists only files Sarban wrote (in `kit.files`). A kit folder goes in as `/dest/`, and paths are anchored with a leading `/` (prefixed when the root is below the work-tree top). An empty list removes the block. The caller records `git_exclude: true` itself (`setup record --git-exclude 1`).

Checks:
- `python3 -m py_compile scripts/sb-agents-setup.py scripts/sb-agents-helper.py`: OK.
- `python3 -c "import json,sys; json.load(open('scripts/setup/kit.json'))"`: OK.
- `npx vitest run --project sb-agents tests/sb-agents/setup-state.test.ts`: 3 passed (`py_compile`, the 39 state tests, the 26 kit tests).
- `npx vitest run --project fix-pr-loop`: 2 passed, after the `fix-pr-loop` rewording.
- No chain skill changed, so the `claude-chain` / `chain-watch` tests were not needed.

For the next steps:
- Step 7 must pack every `src` of `kit.json` into the bundle. The helper uses `WORKSPACE` (the code root) as the kit's root.
- The README's skills and subagents sections still describe the checkout only. Step 11 should say which of them a set-up folder gets.

## Status — 2026-12-13 — step 5: dispatcher, shared pieces and the single-repo script

Done. Branch `sarban-setup`, nothing pushed. As in steps 2 to 4, my edits were committed by something else in the session as I made them (`327f7cc4` to `8c762e7d`). This section and the last doc edits are in the commit that carries it.

What was added:
- `scripts/setup/_settings.sh`: `reuse_settings BASE FOLDER TYPE [KNOWN]`, `settings_get KEY`, `settings_lists BASE FOLDER TYPE` (sets `SB_SETTINGS_REUSED` / `_DECLINED` / `_OWN`), and the small helpers `_env_has`, `_env_keys`, `_env_unset`. It now sources `_env-utils.sh` itself, so it can be sourced alone.
- `scripts/setup/_project-common.sh`:
  - `project_parse_args`, `project_init TYPE` (the root, its checks, the variables, the clean-up trap, `cd`), `project_read_state` (the `STATE_*` variables from `setup state --json`), `project_refused`.
  - `project_banner`, `project_settings`, `project_kit`, `project_machine_tools`, `project_git_exclude`, `project_record`, `project_summary`.
  - It sources no library: the libraries fill `WORKSPACE` when sourced, so a type script calls `project_parse_args` and `project_init` first and sources the libraries after.
- `scripts/setup/setup-single.sh`: banner → settings → `check_dependencies` → base branch → kit → CLAUDE.md (asks; `generate_claude_md_for`) → git exclude → machine tools → record → summary.
- `scripts/setup/setup-project.sh`: Part 4 steps 1 to 5. When `setup-<type>.sh` is missing it prints `The polyrepo setup is not available yet: … does not exist` and exits 1.
- `vitest.config.ts`: project `setup-project` (`tests/setup-project/*.test.ts`, 120 s).
- `tests/setup-project/`:
  - `harness.ts`: temp folders, temp `HOME`, stub `gh` / `npm` / `pinchtab` / `claude` first on `PATH`, a base file with a token, answers on stdin.
  - `settings.test.ts` (20 tests), `dispatcher.test.ts` (21), `single.test.ts` (24).
  - The scripts run from the real `scripts/` against roots in temp folders. The dispatcher tests that need `setup-polyrepo.sh` absent, or a stand-in for it, use a code root made of links to the real files (`linkedCodeRoot`). So they keep passing once step 6 adds the real script.
- `.claude/rules/setup-script.md`: the new functions and scripts.

Assumptions:
- **Identity keys.** `full_name`, `email`, `username` and `github_username` are asked only when neither file has a value. A key declined here whose base value is set counts as answered. When the base file lacks the key, the answer goes there; if that file does not exist yet, it is created (0600). With `SB_SETUP_BASE_ENV=none`, answers go to the folder file.
- **Settings on a rerun:**
  - "Go through the settings again?" no: the keys in the record's `reused` / `declined` / `own` lists are skipped, so only base keys that are new since are asked.
  - For a key the folder file already has, the prompt shows the earlier answer. Enter, `a` and `--defaults` keep it, so a rerun never undoes a typed value by accident. An explicit `y` removes the folder entry, so the base value is read live again.
- **The record's lists** come from the two files after the questions (`settings_lists`): a folder key with no value is declined, a folder key with a value is own, and an offered base key the folder lacks is reused.
- **Kit groups on a rerun.** The default for each optional group is whether the last run installed it. A group skipped last time is offered again, with no as the default.
- **Flags.** The type scripts accept every option of the dispatcher. The dispatcher passes the user's arguments on, plus `--type T --root R` (the last one wins). `setup-single.sh` warns that `--select`, `--clone` and `--clone-url` do not apply and ignores them.
- **Exit codes.** The dispatcher's rerun question is yes under `--defaults`. A no there prints `Nothing changed.` and exits 0. A no to the codebase warning exits 1.
- **Refused roots.** `project_refused` repeats `root_refused` in bash ($HOME, /). The helper has no subcommand for it, and the record write refuses those roots too.
- **The trap.** The EXIT trap removes `.repo-details-tmp.md`, `.repo-oneliners-tmp.txt` and `.CLAUDE.md.tmp` from the root, and `.CLAUDE.md.tmp` from `repos/*/`. INT and TERM exit with 130 / 143, so the EXIT trap runs for them too.
- **Plugins.** Skipped with a note when `claude` is not on `PATH`. The single type's `local` scope check reads `claude plugin install --help` into a variable, not through a pipe, so `pipefail` cannot turn a match into a failure.
- **The turn hook** defaults to yes, so `--defaults` installs it into the user's own Claude settings, as the plan says. The tests point it at the temp `HOME` (`SB_AGENTS_CLAUDE_SETTINGS`).

Checks:
- `for f in scripts/setup/*.sh; do bash -n "$f" || echo "FAIL $f"; done`: no FAIL.
- `npx vitest run --project setup-project --project setup-env`: 5 files, 123 passed.
- `npx vitest run --project discover-repos --project clone-repos --project sb-menu`: 88 passed (`_settings.sh` now sources `_env-utils.sh`).
- A test checks that the base file's token and Jira domain are nowhere under the root after a run, `.git` included.
- `--defaults` with "n" answers on stdin still gives the default result, and runs with stdin closed.
- No generator temp file is left after a run that finished, after a run whose record write failed, or after SIGTERM.

For step 6:
- `setup-polyrepo.sh` follows `setup-single.sh`: guard, `SB_CODE_ROOT`, `source _project-common.sh`, `project_parse_args "$@"`, `project_init polyrepo`, then the libraries at top level. `PROJECT_MODE`, `PROJECT_SELECT`, `PROJECT_CLONE`, `PROJECT_CLONE_URLS` and `PROJECT_NO_AI` are set. Pass the repos with `project_record polyrepo --repos a,b`. Export `GITHUB_ORG` from `settings_get GITHUB_ORG` before `resolve_github_org`.
- A loop that reads a list must not read it from stdin when its body asks a question (`ask_yes_no` reads stdin): use another fd (`read -u 3 … done 3<<<"$list"`), as `project_kit` does.
- `dispatcher.test.ts` already covers the hand-over to `setup-polyrepo.sh` (with a stand-in) and the codebase warning. Step 6 adds the end-to-end polyrepo cases.

## Status — 2026-12-13 — step 6: the polyrepo script

Done. Branch `sarban-setup`, nothing pushed. As in steps 2 to 5, my edits were committed by something else in the session as I made them (`87028d31` to `38e7a3af`). This section is in the commit that carries it.

What was added:
- `scripts/setup/setup-polyrepo.sh`, in Part 4's order: banner, `mkdir -p repos .claude .sarban`, `project_settings`, `check_dependencies`, `GITHUB_ORG` from `settings_get` then `resolve_github_org`, `project_kit` → discovery → cloning → generation → `project_git_exclude` → `project_machine_tools` → `project_record polyrepo --repos …` → summary.
- `_project-common.sh`: `project_set_traps` (the EXIT / INT / TERM traps), called by `project_init`. The repo selector and the clone browser end with `trap - EXIT INT TERM`, so the polyrepo script sets the traps again after them.
- `tests/setup-project/polyrepo.test.ts` (19 tests) and two harness helpers: `bareRepo(name)` (a bare repo with a README, returns its `file://` URL) and `repoAt(dir, origin?)`. A stub `gum` logs and fails, so a test fails if a selector opens. A stub `claude` writes the file each generator expects (CLAUDE.md temp file, repo details, one-liners, integration map) and logs the folder it ran in.

How the script keeps the Sarban dir out:
- `REPO_SOURCES=repos` is set and every `REPO_EXTERNAL_*` variable is unset in the script, so neither the base file nor the caller's environment can add a source.
- `SB_EXCLUDE_ROOTS` is the code root plus the base file's folder when that folder is a Sarban checkout (`sb` and `scripts/sb-agents`). A base file elsewhere (`~/.config/sarban/.env`, a file in `$HOME`) adds nothing, so it cannot hide the user's own repos.
- The Sarban dir's `.claude/selected-repo*.txt` are never read: every generator reads `$WORKSPACE/.claude`.
- A test builds a fake Sarban dir (`sb`, `scripts/sb-agents`, `repos/x`, both repo lists, a `.env` with `REPO_SOURCES=external,repos` and `REPO_EXTERNAL_FILE` naming another repo), also exports `REPO_SOURCES` / `REPO_EXTERNAL_FILE`, and checks that none of it reaches the workspace. A second test puts the Sarban dir in the root as a git repo with an origin: it is skipped with `Skipped my-sarban/: it is Sarban's own folder`.

Assumptions:
- **Order of the context steps.** `generate_repo_list` runs first, then `generate_missing_claude_md`, `generate_context_file`, `generate_base_branches`, repo details, one-liners, integration map, `generate_additional_directories`. Part 4 lists the CLAUDE.md step first, but it reads `.claude/selected-repos.txt`, which does not exist yet on a first run. Writing CLAUDE.md before `local-repos.md` keeps its "CLAUDE.md: Yes" column right.
- **Claude steps.** Each asks first, defaulting to yes, the one-liners included, because the plan's Assumptions say every `claude -p` step asks. The details, one-liners and map questions are only asked when the repo list changed or the file is missing; else the script says it keeps them. A no to the one-liners, `--no-ai`, no `claude`, or no repos writes `repo-oneliners.txt` from each repo's files, the same way the generator falls back.
- **No terminal.** An interactive run whose stdin is not a terminal uses the `defaults` mode for the selector and the clone browser. It says so (`No terminal for the repo selector…`). Both read keys from `/dev/tty`, so stdin answers cannot drive them. `--select` still applies.
- **Repos already in the folder.** These are direct children of the root (not `repos/`, not dot folders) that have a `.git` entry. One question covers all of them. A child with no `origin` is listed as skipped, with the reason, and is not recorded. Folders under `SB_EXCLUDE_ROOTS` are skipped with a message.
- **Cloning.** The URL question comes first, then the `--clone-url` URLs. `--clone` calls `clone_additional_repos` in any mode, with no `gh` check, as `SB_SETUP_CLONE` is defined. The browser runs only in interactive mode with a terminal, an org and a working `gh`. The ssh / https question is asked only before cloning from the org, and only when `SB_CLONE_URL_TEMPLATE` is unset. https sets `https://{host}/{org}/{repo}.git`.
- **`--select` and `--clone-url` in one run.** A repo cloned in the same run is added by `integrate_cloned_repos` whatever `--select` says, because selection happens before cloning (Part 4's order). `--select` naming such a repo warns `Repo not found` first, then the repo is added anyway.
- **git exclude.** `project_git_exclude` is called, which Part 4 does not list for polyrepo. It does nothing outside a git repo, and a polyrepo root inside one gets the same offer a single repo gets.
- **Plugins.** Under `--defaults` the polyrepo plugin question is yes, as Part 4 says. `--no-ai` does not skip it, because it does not run `claude -p`.

Checks:
- `for f in scripts/setup/*.sh; do bash -n "$f" || echo "FAIL $f"; done`: no FAIL.
- `npx vitest run --project setup-project --project discover-repos --project clone-repos`: 7 files, 152 passed.
- The polyrepo tests cover these cases:
  - a first run with two `--clone-url` bare repos, `--select all`, `--defaults --no-ai`
  - a `--select` subset, and every repo selected under `--defaults` without `--select`
  - `n` answers on stdin that `--defaults` never reads
  - `--clone` with a `file://…/{repo}.git` template
  - no token, Jira domain or org copied into the root
  - repos kept in place, with and without an origin, and a no to using them, with stdin answers and no terminal
  - the fake Sarban dir, both ways
  - a rerun through the dispatcher: the selection kept, `runs` 2, `created_at` kept, `repos/beta` and the user's files left alone, an edited kit file and an edited `CLAUDE.md` kept
  - a rerun that clones one more repo
  - no repos at all, with and without `claude`
  - the Claude steps run from the root and leave no temp file; no to each skips it; a rerun with the same repo list does not call Claude again; a failed step's temp files are removed
  - the dispatcher's `--type polyrepo --defaults --no-ai --clone-url … --select all` in an empty folder (the release smoke test's case)
- `rerun_lines` for polyrepo checked against the script: selection kept and more clones possible, repo lists and base branches rewritten, details and map rebuilt only when the list changed or they are missing, nothing deleted. All true.

For the next steps:
- Step 7 must pack `scripts/setup/setup-polyrepo.sh` (covered by `scripts/setup/*.sh`) and the three generators.
- A manual run outside the tests, with the real `claude` on `PATH`, tried `claude plugin` under a temp HOME. The tests stub `claude`. Any later manual check should do the same, or answer no to the plugins.

## Status — 2026-12-13 — step 7: command line and bundle contents

Done. Branch `sarban-setup`, nothing pushed. As in steps 2 to 6, my edits were committed by something else in the session as I made them (`2cfce357` to `ee1bb489`). This section and the code map edit are in the commit that carries them.

What was added:
- `scripts/sarban-project.sh`: the bash 4 guard from `setup.sh`, then:
  - `setup` → `scripts/setup/setup-project.sh` with the same arguments (the dispatcher already finds the root and handles a checkout).
  - `git <args>`, `status`, `branches`, `changes`, `pull` → `sb-git`, and `regenerate-context` → `regenerate-context.sh`. Both run with `SB_WORKSPACE` = the root from `setup state --json --dir $PWD`, plus `SB_ENV_FILE` / `SB_TMP_DIR` under `<root>/.sarban/` and `SB_SETUP_CMD="sarban setup"`, so the generators that `regenerate-context.sh` sources use the root's own files.
  - Outside a polyrepo root they exit 1 with `not in a Sarban polyrepo workspace (run: sarban setup)`. In a Sarban checkout they say `use ./sb <cmd> there` and exit 1.
  - `help` / `-h` prints the commands. An unknown word exits 2.
- `scripts/sbagents.py`: `PROJECT_COMMANDS` (the seven words) go to `bash <root>/scripts/sarban-project.sh <word> …`; `USAGE` lists them. Parses under the system Python 3.9 (`ast.parse` with `/usr/bin/python3`).
- `scripts/sbagents-install.py`:
  - `PAYLOAD_GLOBS` gains Part 5's list.
  - `kit_paths()` loads the source root's own `sb-agents-setup.py` and reads `kit.json` with its `load_kit`. A folder `src` is walked with its `_walk_files`, so the bundle uses the kit's own skip rules (`__pycache__`, `node_modules`, `tests`, dot folders, symlinks). A missing `src` fails the build.
  - `--list-payload` prints the payload, one path per line: 141 files today.
- `scripts/sb-git` (fix): `status` and `changes` failed with exit 128 when the workspace root is not a git repo. `git -C <root> status | head` fails under `pipefail`. A polyrepo root made by `sarban setup` is usually a plain folder. Both lines now end in `|| true`. A root that is a git repo behaves as before.
- `tests/sbagents/sbagents.test.ts`:
  - `fakeCheckout()` copies the `--list-payload` list plus `scripts/sbagents.py`. `PAYLOAD_RE` is gone. `run()` takes optional stdin input.
  - New tests (27 in all, up from 22):
    - the list names the setup files and every kit source, and the build packs exactly that list;
    - a missing kit source fails the build;
    - `sarban setup --type single --defaults --no-ai` runs from the unpacked bundle (`SBAGENTS_SOURCE=bundle`, temp `HOME`, cache, config; stub `claude` / `gh` / `npm` / `pinchtab`) in a temp git repo and writes the record. The record's `code_root` is in the cache, and the record has `.claude/rules/sarban.md`;
    - `sarban git status` from the polyrepo root and from `repos/alpha` shows alpha's branch and untracked file, and `sarban branches` works;
    - `git status`, `status` and `regenerate-context` fail with the plan's message in an empty folder and in a single-repo folder, and `status` says `use ./sb status` in a checkout;
    - `--help` lists the commands.
- `docs/reference/sb-agents-code-map.md`: the `sbagents.py` and `sbagents-install.py` rows, and a row for `sarban-project.sh`.

Assumptions:
- "In a Sarban checkout these commands say to use `./sb`" applies to the git commands and `regenerate-context`. `sarban setup` in a checkout goes to the dispatcher, which runs that checkout's own `setup.sh` (Part 4 step 2), so the dashboard's button and the command line agree.
- The polyrepo record in the git test is written with `sarban cli setup record`, not by a full polyrepo setup. Full setups are covered in `tests/setup-project`.
- Packing `.claude/settings.json` ships the checkout's shared settings file, which is committed and holds no secrets. It is read only as the plugin list (`SB_PLUGIN_SETTINGS`).

Checks:
- `python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py` and `bash -n scripts/sarban-project.sh`: OK.
- `npx vitest run --project sbagents --project setup-project --project setup-env --project sb-menu`: 8 files, 189 passed. (`setup-env` and `sb-menu` because `sb-git` changed.)
- `npx vitest run --project sb-agents tests/sb-agents/anywhere.test.ts tests/sb-agents/setup-state.test.ts`: 5 passed.
- No real install was run. Every build went to a temp folder with `--build-only`.

For the next steps:
- Step 10's `--release` check must cover the kit files under `.claude/skills/` and `.devin/skills/` too. `git_info`'s dirty check already looks at every payload path.

## Status — 2026-12-13 — step 8: dashboard state, colour, Models-row button, menus, `_choice_dialog`

Done. Branch `sarban-setup`, nothing pushed. As in steps 2 to 7, my edits were committed by something else in the session as I made them (`41bb0651` to `5842585e`, some with the scope `setup`, `dash` or none instead of `agents`). This section is in the commit that carries it.

What was added:
- `scripts/sb-agents-dash/dash_setup.py` (`DashSetupMixin`, 166 lines), in `PARTS` after `dash_stuck.py` and in the bases of `dashboard.py` in the same place. It has:
  - `_setup_state` (class default `None`) and `_setup_refresh()`, which reads `_helper._setup_module().state(os.getcwd(), Path.home())`. It returns `None` on `OSError` / `ValueError`. It is called in `__init__` before the first `reload()`, and never from `draw`.
  - `_setup_label()`, `_setup_tooltip()`, `_draw_setup_button(chains_x0, rx)` and `_setup_button_attr()`.
  - `with_setup_entry(entries, state)` (module level) and `_with_setup_entry`.
  - `_choice_dialog(title, lines, choices, default=0)`.
  - `_action_setup`, a stub that flashes `Setup: coming in the next step`.
- `sb-agents-setup.py` is in `CODE_FILES`, through `_helper._setup_module()`.
- `prefs.py`:
  - `C_SETUP = 11`, white on blue. It is set up when `NO_COLOR` is unset and `curses.has_colors()` is true; a `curses.error` from `has_colors` counts as no colour.
  - `setup_button_attr()` returns `color_pair(C_SETUP) | A_BOLD`, else `C_DIM | A_REVERSE | A_BOLD`.
  - `C_SETUP` is added to `BACKGROUND_PAIRS`.
- `dash_draw.py`: the button is drawn one blank cell left of `⛓ Chains`. It is drawn only inside the branch that drew Chains, and only when it starts right of `rx + 2`. Its `_topbar_items` entry comes just before Chains. `_setup_span` is reset with the other spans. The focused-label dict has `_action_setup`.
- `dash_input.py`: `TOPBAR_RIGHT_ACTIONS` starts with `_action_setup`. `_tooltip_text` gives the button its own text:
  - `Set up Sarban in this folder — Enter to choose how`
  - `Run setup again in this folder — Enter to see what it does`
- Left / Right, Enter and a click go through the existing topbar code. Nothing new was needed there.
- `dash_keys_mouse.py`: `_global_menu` passes its entries through `_with_setup_entry`:
  - status `none`: `Set up Sarban in this folder…` comes first;
  - status `done`: `Rerun setup…` comes just above Settings, on every tab;
  - no state: the menu is unchanged.
  This covers `≡` and the right-click on empty space. A job row's `.` menu is built from `job_action_entries` and does not get the entry.
- `?` help: a `click Setup` line in the Jobs tab's Dashboard section.
- Tests:
  - `tests/sb-agents/test_dash_setup.py` (44 tests) + `dash-setup.test.ts`. They cover the state (read, error, never in draw, read in `__init__`), the colour (pair, `NO_COLOR`, no colour), and the button: label per state, checkout labels, no state, place, attributes, every width from 24 to 160, Jobs tab only, click, Enter, Left / Right, right-edge stops, focused redraw, tooltip. They also cover the menus (first / above Settings / none, empty right-click, a job row's menu without it, the chosen entry runs), the help line, the stub, and `_choice_dialog`: default, cursor, arrows, j/k, digits, Esc, q, an escape-sequence arrow, a click on a choice and elsewhere, the 70-cell cut, no choices, the frame size.
  - `test_dash_parts.py` and `test_dash_restart.py` now expect `sb-agents-setup.py` among the code files (11 + parts).
- `docs/reference/sb-agents-code-map.md`: 57 parts, a row for `dash_setup.py`.

Assumptions:
- When the state cannot be read (`None`), there is no button and no menu entry. A wrong label would be worse than none.
- In a Sarban checkout the label follows the status as for a project: `Setup` until `.claude/selected-repos.txt` exists, then `Rerun setup`.
- `_choice_dialog`'s box is 76 columns (70 for text plus margins). A choice's text starts after the longest label and is cut at the box edge. Digits pick the first nine choices. `q` cancels like Esc.
- The plan's Tests-table row for `test_dash_setup.py` also lists the empty-area button, the type picker, the codebase box, the rerun box, the argv, the pane zoom and a re-read after a run. Those are step 9's work and get their tests then.

Checks:
- `python3 -m py_compile scripts/sb-agents-dash.py scripts/sb-agents-dash/*.py`: OK.
- `python3 scripts/sb-agents-dash.py --render | head -5`: prints job rows.
- `npx vitest run --project sb-agents` (outside the sandbox): 263 passed, 3 failed. Two of the failures were from this step and are fixed: `test_dash_restart.py` listed the code files by hand, and `_init_colors` called `has_colors()` without `initscr` in `test_dash_jira.py`. After the fix, `unit.test.ts`, `dash-setup.test.ts`, `anywhere.test.ts` and `setup-state.test.ts` give 246 passed and 1 failed. The 3 failures that remain also failed before this step (see step 3):
  - `test_dash_auto_refresh.py` (`15 != 30`);
  - the four `narrow:` scenarios of `integration_panel.py`.
- No file in `scripts/sb-agents-dash/` is over 1000 lines (`test_dash_parts.py` OK; `prefs.py` is 905).
- The real screen under `ht`, in a temp git repo that is not set up (temp `HOME`, jobs dir, prefs, `SB_AGENTS_PANEL=0`):
  - At 120 columns the Models row reads `Claude mode: default   Devin not set   …   Setup   ⛓ Chains   ≡`. `Setup` sits one cell left of Chains. The colour PNG shows it bold white on blue.
  - At 80 columns the row reads `Claude mode: default   Devin not set   Setup   ⛓ Chains   ≡`. All three fit.
  - The unit tests check every width from 24 to 160: Chains and `≡` sit at the same place with and without the button, and at some widths the button is dropped while Chains stays.

For step 9:
- `_choice_dialog` returns the choice id or `None`. Call it for the checkout, rerun, type-picker and codebase boxes.
- `_setup_refresh()` is the call that re-reads the state after a run. Call `_helper.drop_settings_cache()` before it.
- `_action_setup` is the method to replace. The button, the menus and the help already call it.

## Status — 2026-12-13 — step 9: empty-area button, the setup flow, the PTY test

Done. Branch `sarban-setup`, nothing pushed. As in steps 2 to 8, my edits were committed by something else in the session as I made them (`1870a0ce` to `4f2082f4`, with the scope `dash`). This section and the code map row are in the commit that carries them.

What was added, all in `scripts/sb-agents-dash/dash_setup.py` (424 lines) unless named:
- **The empty-area block.** `_setup_cta_visible()`, `_setup_cta_focused()`, `_draw_setup_cta(top, bottom)` and `_setup_cta_span = (y, x0, x1)`.
  - `dash_draw.py` draws the block after the row loop and resets the span every frame.
  - It follows Part 6's sketch: the head line at `rows_y + 1`, the button at `rows_y + 3` (x 3), the two lines of text two rows below.
  - With fewer than three free rows only the button is drawn, at `rows_y`.
  - The button has `▸` / `◂` around it while no tab, topbar, view or tabs-row button has the focus.
- **Enter and click.** `_setup_cta_key` sits in `_handle_key` (`dash_keys_mouse.py`) just before the Enter → `_enter_job` branch. Any other focus has already taken Enter by then. `_setup_cta_click` runs from `_on_mouse` for a click on the rows area. Up from the empty table still moves to the view row, as before.
- **`_action_setup`.** It reads the state again first, then:
  - `_setup_plan` asks what to run:
    - checkout box;
    - rerun box (title `Rerun the single-repo setup?` / `Rerun the polyrepo workspace setup?`, the text from `rerun_lines`, cursor on Cancel);
    - type picker (cursor on Single repo);
    - codebase box for polyrepo (cursor on Back). Back returns to the picker with the cursor on Polyrepo workspace.
  - A refused root ($HOME, /) flashes its reason and runs nothing.
  - `setup_argv(_helper.WORKSPACE, …)` builds the command.
  - `_setup_run` runs it.
  - `_setup_after` drops the settings cache, calls `_setup_refresh()` and `reload()`, then flashes `Setup finished: <type>` (exit 0 and now done) or `Setup did not finish (exit N)`.
- **`_setup_run`.**
  - In the side panel host with a job open and not zoomed: `focus("dash")` then `zoom_active()` (zooms the dashboard's own pane). `zoom("off")` puts it back in a `finally`.
  - Inside `_terminal_released()` it prints what runs, runs the program, says how it ended, then waits on `Press Enter to return to the dashboard`. Ctrl-C and EOF at that prompt are fine.
  - `curses.flushinp()` after.
- **`_run_setup_program`** (module level):
  - Ctrl-C: while the program runs, SIGINT in the dashboard goes to a Python handler that does nothing. The setup program alone handles it (its trap cleans up and exits 130) and the dashboard waits for it to end. Plain `subprocess.run` would SIGKILL the child 0.25 s after Ctrl-C, before its trap is done. `SIG_IGN` would be inherited across exec, and bash cannot trap a signal ignored on entry.
  - 127 when the program cannot start.
  - New, found by the PTY test: the setup scripts ask on stderr. When the dashboard's stderr is not a terminal but its stdout is, the program's stderr goes to stdout. Otherwise the prompts are invisible. `scripts/sb-agents` does not redirect stderr, but a caller can.

Tests:
- `tests/sb-agents/test_dash_setup.py`: 85 tests, up from 44. The stub test is replaced by:
  - `CtaTests` (14): drawn, 80-column fit, attr and focus marks, no marks with other focus, short screen, every hidden case, Enter, Enter otherwise, Enter with another button focused, click, click beside, Up.
  - `FlowTests` (19): picker on single, Esc, single argv, polyrepo with and without signs, polyrepo root = cwd, Back, Esc in both boxes, the rerun box (text = `rerun_lines`, cursor on Cancel, no picker, Cancel / Esc run nothing, keeps the type, `--rerun`), checkout box and Cancel, $HOME refused, `SB_AGENTS_SETUP_BIN`, state read again with the cache dropped and `reload`, failed run, no state, and Cancel / Back / Esc leave a real temp repo's files unchanged.
  - `RunTests` (10): runs in the root and waits for Enter, stderr routing, program missing, Ctrl-C reaches the program while the dashboard waits and the old handler comes back, Ctrl-C / EOF at the prompt, no zoom outside the host or with no open job, zoom in → run → zoom off in that order, an already zoomed window left alone, zoom put back when the run raises.
- `tests/sb-agents/integration_setup.py` + `setup-integration.test.ts` (PTY, `ht`, 28 checks), both scenarios of the plan's row:
  1. A temp git repo with a stub `SB_AGENTS_SETUP_BIN` that writes the record through the helper. Checked: the block and the Models-row button on screen; Enter opens the picker; Esc changes nothing; Enter, Enter runs the stub with `--type single --root <repo>`; the dashboard waits for Enter, then comes back with `Setup finished: single` and `Rerun setup`, and the block is gone. Then keys work (Up, Up, Left ×3, Enter opens the rerun box with its text, cursor on Cancel), Esc and `q` leave the record as it was, and an SGR mouse click on the button opens the box (the mouse is back).
  2. An empty folder with `repos/alpha` and `repos/beta` (origins are local bare repos) and the real `setup-project.sh`. The picker's Polyrepo workspace runs it with no codebase box. The test answers each prompt from a table by its text (Claude steps, turn hook and plugins: n; everything else: Enter). It drives the real repo selector (Space drops alpha, Enter). The dashboard comes back with `Setup finished: polyrepo`; the record says polyrepo, `selected-repos.txt` is `beta`, and `claude -p` was never called.
  - If `gum` is installed, scenario 2 prints SKIP: setup would use gum's selector, not the bash one.

`rerun_lines` checked against the scripts (run twice each in temp folders with a temp `HOME` and stubs):
- `setup-project.sh --type single --defaults --no-ai`, twice, plus a third run after editing `.claude/rules/sidekick.md`. Every line holds: the settings question ("Go through the settings again?") and new keys, unedited kit files `current` / updated, the edited one `kept … left as it is` and listed, the groups offered again, the turn hook, PinchTab and plugins checked again. Nothing else is touched; `.git/info/exclude` is local, not a commit.
- `setup-project.sh --type polyrepo --defaults --no-ai`, twice: selection kept (`Found 1 previously selected repos`), the clone question, the repo lists and base branches rewritten, details and map only when the list changed or they are missing (step 6's tests cover the Claude path), nothing deleted.
- `setup.sh --defaults` in a `git archive` copy of the checkout, twice: the settings (`.env already exists — reconfigure? [y/N]`), the earlier repo selection restored, the clone browser, then the context files. "Your previous choices are the defaults" holds.
- **No text or script was changed.** All three texts agree with what the scripts do.

Found while checking `setup.sh`, outside this step, left as they were (for step 12):
- `setup.sh --defaults` with stdin closed exits 1 at the first question of `migrate-repos.sh`, because `read` hits EOF. Fed Enter on stdin, it runs. `--defaults` does not reach the migrate tool. The dashboard runs `./sb setup` on a terminal, so the button is not affected.
- `setup-plugins.sh` line 75, `installed_list=$(claude plugin list 2>/dev/null)`, exits `setup.sh` under `set -e` when `claude plugin list` fails. Seen with a stub `claude` that fails. The project scripts call it where errexit is off, so they go on. The fix is `|| true`.
- The CLI rerun title in `setup-project.sh` is `Rerun the single setup?`; the dashboard's box says `single-repo`. Cosmetic.

Assumptions:
- "No search or filter is typed" also counts the only-chains / only-groups / only-queues filters, because each of them can empty the list by itself. The project scope (`*`) and hide-done do not count.
- Enter only (not → or `l`) runs the block's button.
- `_action_setup` reads the state again before it asks, so a setup done in another terminal is seen.
- The PTY test sends its mouse click as a raw SGR report through `ht send --raw`.

Checks:
- `python3 -m py_compile scripts/sb-agents-dash.py scripts/sb-agents-dash/*.py`: OK.
- `python3 tests/sb-agents/test_dash_setup.py`: 85 tests OK.
- `python3 tests/sb-agents/integration_setup.py` (outside the sandbox): ALL PASS (28 checks), three runs.
- `npx vitest run --project sb-agents` (outside the sandbox), twice:
  - Second run: 265 passed, 2 failed. Both failures also failed before this step: `test_dash_auto_refresh.py` (`15 != 30`, see step 3) and the four `narrow:` scenarios of `integration_panel.py`.
  - First run: one more failure, `test_dash_sgr_mouse.py` (`ht send` exit 3, a timeout under load). It passed in the second run and alone.
- `npx vitest run --project sb-agents tests/sb-agents/setup-integration.test.ts tests/sb-agents/dash-setup.test.ts tests/sb-agents/setup-state.test.ts tests/sb-agents/anywhere.test.ts`: 7 passed.
- No script under `scripts/setup/` changed, so the `setup-project` project was not run.
- Every part is at most 1000 lines (`dash_keys_mouse.py` 875, `dash_draw.py` 600).

## Status — 2026-12-13 — step 10: the package (Part 7)

Done. Branch `sarban-setup`, nothing pushed, no tag. As in steps 2 to 9, my edits were committed by something else in the session as I made them (`8d9d4b4a` to `598f4cea`, scope `install` or `ci`, not `package`). This section is in the commit that carries it.

What was added:
- `scripts/sbagents-install.py`:
  - `--release TAG` (with `--build-only` or a plain install). The manifest gets `"release": TAG` and `source_root: ""`.
  - `release_check` refuses, naming the files:
    - a source root that is not the top of a git repo, or has no commit;
    - a payload file whose real path is outside the checkout;
    - a payload file that is untracked (`git ls-files`);
    - a payload file that differs from `HEAD` (`git diff --name-only HEAD`), which also catches staged edits and mode changes.
  - The launcher is checked too. A tag must look like `v1.2.3` (a suffix such as `-test` is fine).
  - `--from-bundle FILE` installs that file, with the alias and `--force` as before. It reads the file before touching the bin folder, so a file that is not a bundle changes nothing.
  - The install and build lines print `release TAG` when there is one.
- `scripts/sbagents.py`:
  - `sarban install [--bin-dir DIR] [--force]` works only from the built file. It unpacks its own copy (never a source checkout's installer) and execs that copy's `sbagents-install.py --from-bundle <own archive>`.
  - From `scripts/sbagents.py` it says to run `./sb agents-install`.
  - `install --help` prints its usage. An unknown option fails.
  - `--version` prints `release: <tag or ->` on its second line.
  - The file still parses under Python 3.9.
- `scripts/install.sh` (bash 3.2): the options from Part 7, `SARBAN_REPO`, and the python3 3.10 check. It gets `sarban` and `SHA256SUMS` from a local folder, or downloads them with curl (else wget) from a URL. It checks the sum and stops on a mismatch or a missing line. Then it runs `python3 <temp>/sarban install`, removes the temp folder (EXIT trap), prints the next steps, and notes when no bash 4 or newer is found.
- `scripts/package-release.sh` and `./sb package` (case, `./sb help` row, no setup check).
  - The defaults are the tag from `package.json` and `<source root>/dist`. It runs the source root's own installer with `--release` and copies `install.sh`. It writes `SHA256SUMS` through a temp file.
  - It removes the three files of an older build first, so a refused build leaves none behind.
- `.github/workflows/release.yml`, as Part 7 lists. The two smoke runs put stub `claude` / `gh` / `npm` / `pinchtab` first on `PATH` and use a temp `HOME`, cache, config and Claude settings file. `gh release create` also passes `--title`.
- `.github/workflows/sb-agents-tests.yml`: `scripts/setup/**` and `tests/setup-project/**` in both path lists, and a second job, `setup-project`.
- `tests/sbagents/sbagents.test.ts`: a `release package` block with 15 tests. Every build is a temp git copy of the payload plus `install.sh`, `package-release.sh` and `package.json`. The tests cover:
  - the release manifest, `--version`, and `--where` running its own copy;
  - refusals for a changed, staged, mode-only or untracked file, and no refusal for a non-payload change;
  - refusals for not a git repo, not the top of one, a bad tag, and `--release` with `--status`;
  - `sarban install`: the alias, over itself, a foreign file and `--force`, a bad option, `--help`, and the plain file refusing;
  - `--from-bundle` with a file that is not a bundle;
  - `package-release.sh`: three files with matching sums, the default tag and out folder, a dirty payload leaving nothing;
  - `./sb package` being wired;
  - `install.sh`: `/bin/bash -n`, a folder, a `file://` URL through curl, a bad sum, a missing `sarban` line, an old python, a missing file, `--help`, an unknown option, and the temp folder removed.

Assumptions:
- `--release` is allowed with a plain install as well as `--build-only`. It is refused with `--status`, `--uninstall`, `--list-payload` and `--from-bundle`.
- `install.sh` adds a missing `v` to `--version`. With no `--bin-dir` it lets the installer choose (`$SBAGENTS_INSTALL_BIN_DIR`, else `~/.local/bin`).
- The release `install.sh` is copied as is, so it installs the latest release unless `--version` is given.
- The new CI job runs only `setup-project`, as Part 7 says. The `sbagents` tests are not in CI.

Checks (after the commits):
- `python3 -m py_compile scripts/sbagents.py scripts/sbagents-install.py`, `/bin/bash -n scripts/install.sh`, `bash -n scripts/package-release.sh`: OK.
- `npx vitest run --project sbagents --project sb-menu`: 2 files, 62 passed.
- `scripts/package-release.sh --tag v0.0.0-test --out "$TMPDIR/sarban-dist"` on this working tree: built (142 files), sums written. Then, with a temp `HOME`, `bash scripts/install.sh --from "$TMPDIR/sarban-dist" --bin-dir "$TMPDIR/sarban-bin"`: checksum OK, installed with the `sarban` link. `"$TMPDIR/sarban-bin/sarban" --version` prints `release: v0.0.0-test`, `source: -`.
- I also ran the smoke step of `release.yml` locally, taken from the YAML with `GITHUB_REF_NAME=v0.0.0-test`, against that dist. It exited 0: the install, the version check, the single-repo setup, and the polyrepo setup that cloned a local bare repo and listed it in `selected-repos.txt`.
- I read `release.yml` against Part 7 again. It has `permissions: contents: write`, `GH_TOKEN: ${{ github.token }}` on the publish step, the tag-vs-`package.json` check, `npm ci`, Python 3.12, the `setup-project` tests, the build, both smoke runs, and `gh release create` with the three files, `--generate-notes` and the install line.

For step 13:
- `package.json` is still `0.1.0`. The release workflow fails unless the tag is `v` + that version, so set `0.2.0` before tagging.
- The workflow has not run on GitHub, and the `setup-project` tests have not run on Linux yet.

## Status — 2026-12-13 — step 11: docs

Done. Branch `sarban-setup`, nothing pushed. As in steps 2 to 10, my edits were committed by something else in the session as I made them (`5ae376aa..7828257a`, 16 commits, scopes `readme`, `claude`, `code-map`, `setup-rule`, `agents-install`). This section is in the commit that carries it.

What was written:
- `README.md`:
  - New sections: "Install From a Release" (the `curl` line, what it needs, where it puts things, options, update and removal, `./sb package` and the release workflow), "Set Up Any Folder" (starting setup from the three places in the dashboard and from `sarban setup`, its options, which folder, the checkout case, both setups step by step with tables of what each writes, "Settings in a set-up folder", "What a rerun does"), "The `sarban` Commands" and "Limits Outside a Checkout".
  - Updated: the Contents list, How It Works, a "Quick Start without a checkout", the `./sb package` row, "The Dashboard From Any Folder", "What Claude Code Loads Here" (what a set-up folder gets), the directory layout, Tests (the `setup-project` project, CI) and Troubleshooting.
- `CLAUDE.md`: a "Setup in other folders" section (scripts and libraries, the record and folder file, the kit, the `sarban` commands, the env a test must set, pointer to the code map), the `./sb package` row, `agents-install`'s new flags, and the new files in the tree (`dist/` too).
- `docs/reference/sb-agents-code-map.md`: the record's fields, the kit functions and states, the helper's new `setup` subcommands and `test_setup_kit.py` in the `sb-agents-setup.py` row; new rows for the four setup scripts, `install.sh` and `package-release.sh` (with `release.yml`); `sbagents install` and `--version`'s release line; `--release` / `--from-bundle` in the installer row; the release tests in the `tests/sbagents/` row; a "Setup in any folder" paragraph with the state locations, the settings rule and every new env variable. `dash_setup.py` already had its row and the part count (57) was already right.
- `.claude/rules/setup-script.md`: the `setup.sh` `main` order was checked and is unchanged; the table gains `_project-common.sh`, `setup-single.sh`, `setup-polyrepo.sh` and the new helper functions; a "Setup in other folders" section gives both scripts' `main` order and what they never call.
- `./sb help`: no command was missing (`package` was added in step 10). The `agents-install` row now lists `--release` and `--from-bundle`.

How the claims were checked:
- Ran `setup-project.sh --type single --defaults --no-ai` in a temp git repo and `--type polyrepo --defaults --no-ai --clone-url <bare repo> --select all` in an empty folder (temp `HOME`, stubs first on `PATH`). The "writes" tables in the README list what those runs wrote. `.sarban/.env` is mode 600.
- Read the help of `install.sh`, `sarban-project.sh`, `setup-project.sh` and `sbagents.py`, and the prompts in `_settings.sh`, `_project-common.sh` and `setup-project.sh`.
- Grepped every path, function, env variable and dashboard string the docs name: all exist.
- `npx vitest run --project sb-menu`: 20 passed.

Assumptions:
- The README documents the release install line even though `v0.2.0` is not published yet (step 13 publishes it).
- `install.sh` options are shown as passed through `bash -s --` after the pipe, which is plain bash behaviour.

For step 12: compare the README's "Set Up Any Folder" steps and the dashboard texts against a real run, as the plan asks; nothing in this step changed code.

## Status — 2026-12-13 — step 12: check the whole feature

Done. Branch `sarban-setup`, nothing pushed. As in steps 2 to 11, my edits were committed by something else in the session as I made them (`df2a9827` to `5c7349b5`). This section is in the commit that carries it.

### 1. Tests

Every Vitest project that needs no Docker was run outside the sandbox, one by one (Docker was down, so `integration`, `e2e` and `install-pinchtab` were skipped). First run: all passed except three.
- `setup-project`, `dispatcher.test.ts` "describes the rerun…": **fixed**. The test matched `Folder: <whole temp path>`. Outside the sandbox the temp path is long and `rerun_lines` cuts it in the middle, as designed. The test now matches the line's ends.
- `sb-agents`, `test_dash_auto_refresh.py`: **fixed**. `7bd28c20` set the interval to 15 s on purpose and left the test at 30 s.
- `sb-agents`, `integration_panel.py`, the four `narrow:` scenarios (tmux zoom state): **not fixed**. This branch never touched the panel host (`git log main..HEAD` on its files is empty), so the failure comes from `main`. It is not part of this feature.

Results after the fixes:
- `unit` 16, `clone-repos` 27, `sb-menu` 20, `discover-repos` 42, `setup-env` 59, `setup-project` 84, `standup` 59, `standup-async` 74, `what-next` 23, `dispatch-comment-fix` 2, `scrape-site` 4, `fix-pr-loop` 2, `claude-chain` 42, `chain-watch` 13, `hooks` 19, `statusline` 18: all passed. The four setup projects were rerun after the last code change.
- `sbagents` 42 and `sb-agents` (rerun after the last change, together): 307 passed, 2 failed. The failures:
  - `integration_panel.py`, the `narrow:` scenarios, which come from `main` (see above);
  - `test_dash_sgr_mouse.py` (`ht send` timeout under load, as in step 9). Alone it passes: 16 OK.
- `setup-integration.test.ts` (the PTY setup test, both scenarios) passed after the dialog and selector changes.

### 2. The four cases on the real screen

Bundle: `sbagents-install.py --build-only` into a temp folder, rebuilt after each code fix. Each case ran `python3 <bundle>` under `ht` (120x40, `SB_AGENTS_PANEL=0`), started in the case's folder, with `SBAGENTS_SOURCE=bundle`. Each case had its own temp `HOME`, cache, config, jobs dir and prefs. The base settings file was a temp file with identity keys, a Jira domain and a fake Slack token (`SB_AGENTS_ENV_FILE`, `SB_SETUP_BASE_ENV`). Stubs were first on `PATH`: `claude` (`--bg` → `queue_park_fake_claude.py`; `-p` → writes each generator's file), `gh` and `npm` fail, `pinchtab` is installed. `--where` showed the code running from the cache and the temp settings file.

1. **New git repo, two commits.** The dashboard showed `0/0 jobs`, the block `Sarban is not set up in this folder.` / `▸ Setup ◂  Enter or click` / the two lines of text, and `Setup   ⛓ Chains   ≡` on the Models row (blue in the PNG). Enter opened `Set up Sarban in my-app` with Single repo and Polyrepo workspace. Enter ran `setup-project.sh --type single --root <repo>` from the bundle's cache. The six base settings were offered one by one (the token as `xoxp… (28 characters)`). Then: base branch `main`, the Sidekick and Commits and PRs groups, CLAUDE.md through the stub, info/exclude, turn hook, PinchTab and plugins (no). It ended with `Done: … is set up as a single repo` and `Press Enter to return to the dashboard`. Back in the dashboard: `Setup finished: single` and `Rerun setup   ⛓ Chains   ≡`, and the block was gone. `.sarban/.env` is mode 600 and holds only its comment lines. `git status` shows only the new `CLAUDE.md`.
2. **New empty folder, polyrepo.** In the picker, Down, Enter: no codebase box. Setup ran in this order: settings, the org question (Enter), the three tool groups, the polyrepo and specialist files, the repo selector (empty), then `Git URLs to clone into repos/`. Two `file://` bare repos were typed there and cloned. Each Claude step asked first and was answered yes: CLAUDE.md for both repos, repo details, one-liners, integration map. The stub was called 5 times with `-p`. The run wrote `selected-repos.txt` (alpha, beta), `selected-repo-paths.txt`, `local-repos.md`, `base-branches.txt` (main, main), `repo-oneliners.txt`, `repo-details.md`, `.claude/integration-map/README.md` and a workspace `CLAUDE.md`. The dashboard came back with `Setup finished: polyrepo` and `Rerun setup`. `sarban git status` from the root listed alpha and beta (`main`, untracked `CLAUDE.md` in each). `sarban branches` from `repos/alpha` listed both. `grep` for the token under the root found nothing.
3. **Folder never set up, job with `n`.** `n` opened the new-job editor. Enter launched the job after Claude Code's trust prompt (`y`). The fake `claude` logged `--bg --name "Say hello from the walk" …`, and the row `77d8145d working` appeared, with `Launched: …` and `1/1 jobs`. The block went away (there is a row), and `Setup` stayed on the Models row left of `⛓ Chains`. A click on `≡` and a right-click on empty space each opened `Actions — Dashboard` with `Set up Sarban in this folder…` first. A right-click on the job row opened `Actions — Say hello from the walk` (32 entries). Filtered by `set`, it lists 5 entries and none is a setup entry.
4. **Set-up folder** (case 1's repo, reopened). The empty area is blank and the Models row says `Rerun setup`. A click on it opened `Rerun the single-repo setup?` with the 10 lines of `rerun_lines`, exactly as Part 6 gives them, then `1 Cancel` / `2 Rerun setup`. Enter (Cancel) flashed `Setup not run`; the record and every file's sha were unchanged. `≡` → filter `rerun` → `Rerun setup…` (it sits just above Settings) → `2` ran the setup again with no type picker. It asked `Go through the settings again? [y/N]`, reported kit files as current, said `✔ Turn hook installed` without asking, and ended with `Recorded single setup … (run 2)`. Record: type single, `runs` 2, `created_at` kept.
   **Polyrepo in a folder with `package.json`**: `This folder looks like one codebase` / `it has package.json` / the two lines / `1 Back` (cursor) / `2 Make it a polyrepo workspace anyway`. Enter (Back) went back to the picker, still on Polyrepo. Enter showed the box again. `2` ran `… --type polyrepo --root … --confirmed-codebase`. A real Ctrl-C at the first prompt printed `Setup ended with exit status 130.`, then Enter showed `Setup did not finish (exit 130)`, and the folder still showed the Setup block.

Found and fixed during the walk:
- **The picker's choice text was cut at the box edge** (`…adds the tools on t`, `…under repos/`). `_choice_dialog` now wraps a choice's text under itself, and every row of a choice picks it on a click (`edf76b40`, test `97a2cb1f`). Checked on screen afterwards.
- **An empty repo selector** (`0/0 selected`) opened before the clone question in an empty folder. `interactive_select` now says `No repos found to select yet` and skips the selector when there is nothing to choose (`f1df3e47`). This also applies to `./sb setup`. README updated (`ebe0bce5`).
- **The CLI rerun title** said `Rerun the single setup?`; it now says `single-repo` / `polyrepo workspace`, as the dashboard does (`df2a9827`).
- **`setup-plugins.sh`** stopped a `set -e` caller (`./sb setup`) when `claude plugin list` failed (found in step 9). Now `|| true`, with a test that fails on the old code (`5c7349b5`, `715a43bb`).

### 3. The plan, point by point

Matches the plan: Part 1 (step statuses 1, 2; tests pass), Part 2 (all subcommands present; `where` keys), Part 4 (options, order, prompts as seen above), Part 5 (`sarban setup`, `git`, `status`, `branches` seen working from the bundle), Part 6 (colour, Models-row button, the empty-area block, menus, `?` line, `_choice_dialog`, all three boxes, argv, Ctrl-C, flash messages, re-read after a run), Part 7 code (step 10), and every row of the Tests table (the files exist and pass).

Different from the plan, each already recorded by its step and kept:
- Kit: the `chains` group is dropped, `review-pr` is left out, and `specialists` is polyrepo only (step 4's audit).
- Polyrepo: `generate_repo_list` runs before the CLAUDE.md step, and the git-exclude offer is also made in a polyrepo root inside a git repo (step 6).
- CI runs only `setup-project` in the new job; the `sbagents` tests are not in CI (step 10).
- Commit scopes on this branch are often `dash`, `install`, `ci`, `readme` rather than `agents` / `package`, because another process made the commits.

Not checked or not done:
- **The side panel host zoom** during a setup run (Part 6 step 4) is covered by unit tests only (`RunTests`: zoom in, run, zoom off, the order, an already zoomed window). It was not checked on a real tmux host with a job open.
- **The release** (Scope: a published release, `install.sh` from GitHub, the workflow on Linux) is step 13's work. `release.yml` has not run.
- An interrupted polyrepo run leaves empty `repos/` and `.claude/` folders and `.sarban/.env` in the folder (Part 4 makes them first). A rerun uses them. Left as is.
- `setup.sh --defaults` with stdin closed still stops at `migrate-repos.sh`'s first question (step 9). That is checkout only and not reached from the dashboard. Left as is.

README and `CLAUDE.md` were read against the walk: the three places to start setup, the picker and codebase box, the order of both setups, the files each writes, the settings prompt and masking, `Rerun setup…` above Settings, the rerun text, the flash messages and the `sarban` commands all match. One README line was updated for the skipped empty selector.

### Verdict

What works: all four cases the user named, start to end, from a built bundle with a clean `HOME`, plus the codebase warning, Cancel, the rerun, Ctrl-C, the menus and `sarban git`. Every test written for this feature passes.

What does not: nothing in this feature that I found. Outside it, the `narrow:` panel-host scenarios fail on `main` too. The panel-host zoom during setup and the release workflow on GitHub have not been seen running (step 13 runs the workflow).

Ready to release

## Status — 2026-12-13 — step 13: release

Done. Release `v0.2.0` is published: https://github.com/andfaulkner/sarban/releases/tag/v0.2.0 (not a draft, not a prerelease).

What was done:
- Checked first: step 12's status ends with `Ready to release`; `gh repo view andfaulkner/sarban --json visibility` gave `PUBLIC`.
- `package.json` and the root entries of `package-lock.json` set to `0.2.0` by hand (no `npm version`). In `CHANGELOG.md`, `## Unreleased` became `## v0.2.0 — 2026-12-13`, with three new lines for setup, the `sarban` commands and the release install. As in earlier steps, another process committed the edits as I made them: `7b85b84c` (version) and `fe0ac5de` (changelog).
- Payload check: `python3 scripts/sbagents-install.py --list-payload` lists 142 files, all tracked (by real path); the only `.env` file is `.env.example`.
- `git push -u origin sarban-setup` (the remote already had `fe0ac5de`), then `git tag v0.2.0` on `fe0ac5de` and `git push origin v0.2.0`. No other tag was pushed.
- Workflow run `49088274627` (`release.yml`) passed on the first try in 1m0s: tag check, `setup-project` tests on Linux, build, both smoke runs, publish. Its one note: GitHub forces the v4/v5 actions from Node 20 onto Node 24 (a deprecation warning, not an error).
- `gh release view v0.2.0` lists `install.sh`, `sarban` and `SHA256SUMS`.

The real install (temp `HOME`, cache, config, XDG dir and bin dir, stub `claude` / `gh` / `npm` / `pinchtab` first on `PATH`):
- `curl -fsSL https://github.com/andfaulkner/sarban/releases/latest/download/install.sh | bash -s -- --bin-dir <temp>/bin`: `Checksum OK (e063fe35…665d)`, installed `sbagents (version 8e0f2b746d5a8590, release v0.2.0)` and the `sarban -> sbagents` link, exit 0.
- `<temp>/bin/sarban --version`: `sbagents 8e0f2b746d5a8590`, `release: v0.2.0`, `source: -`, `commit: fe0ac5d`.
- In a new temp git repo, `sarban setup --type single --defaults --no-ai < /dev/null`: exit 0. It wrote `.sarban/setup.json` (type `single`, runs 1, release `v0.2.0`, code root in the temp cache), `.sarban/.env` (mode 600) and 16 kit files under `.claude/`.

Did not work / not done: nothing failed. The side panel zoom during a setup run is still checked by unit tests only (see step 12). No PR, no merge, as planned.
