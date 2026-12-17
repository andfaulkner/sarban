---
paths:
  - "scripts/setup/**"
---

# `./sb setup` — The Setup Script

The setup script (`scripts/setup/setup.sh`) configures the entire workspace. The order of operations is the body of `main` at the bottom of that file — if you add, remove or reorder a step there, update this list:

1. **maybe_migrate_repos** — Offer to migrate repos into `repos/` or symlink to an external folder
2. **setup_env** — Configure `.env` (developer name, email, GitHub username)
3. **setup_coworkers** — Run `setup-coworkers.sh` to record teammates (writes `.claude/coworkers-common.md`; renames an old `squad-members.md`). Non-interactive runs only fill in an existing file. `setup-squad.sh` is the old name and still works
4. **check_dependencies** — Verify git, gh CLI availability
5. **setup_trust_folder** — When Claude Code does not trust the workspace folder yet, open it (`claude /exit`, through the helper's `trust` command) so its own trust prompt can be answered; `claude --bg` starts no job in an untrusted folder. Opens nothing with `--defaults` / `--all` or without a terminal, and never stops setup
6. **resolve_github_org** — Read `GITHUB_ORG` from `.env` (or prompt and save it); the org/user used for repo listing and cloning
7. **install_pinchtab** — Install PinchTab CLI for browser automation
8. **setup_plugins** — Install Claude Code plugins
9. **discover_repos** — Find repos in `repos/` and any other `REPO_SOURCES`
10. **verify_github_repos** — Cross-reference against the configured `GITHUB_ORG` repo list (cached for 10 min)
11. **detect_backups** — Identify duplicate/backup repo directories
12. **load_previous_selections** — Restore selections from last run
13. **interactive_select** — Let user choose which repos to include
14. **prompt_custom_repos** — Allow adding repos by directory name
15. **clone_additional_repos** — Browse and clone more repos from the configured org/user
16. **integrate_cloned_repos** — Add newly cloned repos to selections
17. **setup_git_credentials** — Configure git credential helper for GitHub token caching
18. **generate_missing_claude_md** — Use Claude to generate CLAUDE.md for repos that lack one
19. **generate_context_file** — Write `.claude/local-repos.md`
20. **generate_repo_list** — Write `.claude/selected-repos.txt`
21. **generate_base_branches** — Write `.claude/base-branches.txt` (`dev` if the repo has `origin/dev`, else `main`, or `master` when only that exists)
22. **generate_skills** — Remove old per-repo `/repo-expert-*` skills and make sure the single `/repo-expert` skill exists
23. **generate_repo_details** — Use Claude to write `.claude/repo-details.md`
24. **generate_repo_oneliners** — Use Claude to write `.claude/repo-oneliners.txt`
25. **generate_integration_map** — Use Claude agent to write `.claude/integration-map/`
26. **generate_additional_directories** — Add repos that live outside `repos/` to `permissions.additionalDirectories` in `.claude/settings.local.json`
27. **setup_statusline** — Configure Claude Code status line

## Where the functions live

`setup.sh` keeps only the bash 4 guard, its variables, `setup_coworkers`, `maybe_migrate_repos` and `main`. It sources the rest at top level (the `DIR_*` and `SELECTED_REPOS` arrays are declared there, and a `declare -A` inside a function is local):

| File | Holds |
|---|---|
| `scripts/setup/_defaults.sh` | the default of every variable below; each library sources it at its top |
| `scripts/setup/_ui.sh` | colours, `info` / `warn` / `error` / `ok`, `prompt_env_value`, `ask_yes_no`, `ask_line` |
| `scripts/setup/_settings.sh` | `setup_env`; for a set-up folder `reuse_settings`, `settings_get`, `settings_lists` |
| `scripts/setup/_deps.sh` | `check_dependencies`, `install_pinchtab`, `parse_remote`, `setup_trust_folder` |
| `scripts/setup/_env-utils.sh` | `env_get`, `env_set` |
| `scripts/setup/_github-utils.sh` | `resolve_github_org`, the org repo list and its cache |
| `scripts/setup/_repo-utils.sh` | `is_git_repo`, `parse_external_row`, `derive_worktree_id`, `display_path` |
| `scripts/setup/_discovery.sh` | the `DIR_*` arrays, `_sb_path_excluded`, `_record_repo`, `discover_*`, `verify_github_repos`, `detect_backups`, `extract_description` |
| `scripts/setup/_selection.sh` | `SELECTED_REPOS`, `load_previous_selections`, `interactive_select` (`_select_from_list` for `SB_SETUP_SELECT`) and the selectors, `prompt_custom_repos`, `integrate_cloned_repos` |
| `scripts/setup/_context.sh` | `generate_context_file`, `generate_repo_list`, `generate_base_branches`, `generate_skills`, `generate_repo_details`, `generate_additional_directories` |
| `scripts/setup/_statusline.sh` | `setup_statusline` |
| `scripts/setup/setup-clone-repos.sh` | `clone_additional_repos` (the browser), `clone_url_for`, `_clone_one`, `_clone_named_repos` (`SB_SETUP_CLONE`), `clone_repo_urls` |
| `scripts/setup/setup-plugins.sh`, `setup-git-credentials.sh` | `setup_plugins`, `setup_git_credentials` |
| `scripts/generate-missing-claude-md.sh` | `generate_missing_claude_md`, `generate_claude_md_for DIR NAME` |
| `scripts/generate-repo-oneliners.sh`, `generate-integration-map.sh` | `generate_repo_oneliners`, `generate_integration_map` |
| `scripts/setup/_project-common.sh` | only for the two project scripts: `project_parse_args`, `project_init` (root, checks, variables, traps, `cd`), `project_read_state`, `project_refused`, `project_banner`, `project_base_env`, `project_settings`, `project_kit`, `project_git_exclude`, `project_machine_tools`, `project_record`, `project_summary`; `sb_helper` calls `$SB_HELPER` |
| `scripts/setup/setup-single.sh` | `single_base_branch`, `single_claude_md`, `main` |
| `scripts/setup/setup-polyrepo.sh` | `polyrepo_exclude_roots`, `polyrepo_in_place`, `polyrepo_discover`, `polyrepo_clone`, `polyrepo_clone_protocol`, `polyrepo_generate`, `polyrepo_oneliners_plain`, `main` |

Tests cut functions out of these files by name or by section comment (`tests/setup-env`, `tests/discover-repos`, `tests/install-pinchtab`), so keep the `# ─── Phase N` comments when you move code.

## Setup in other folders

`scripts/setup/setup-project.sh` is the entry point for a folder that is not a Sarban checkout (`sarban setup`, the dashboard's Setup button). In a checkout it execs that checkout's `setup.sh`; otherwise it picks the type (a rerun keeps it) and execs `setup-single.sh` or `setup-polyrepo.sh` with `--type T --root R`. Those two source `_project-common.sh` first, call `project_parse_args` and `project_init` (which sets `WORKSPACE` to the root, `SB_ENV_FILE` and `SB_TMP_DIR` under `<root>/.sarban/`, `SB_SETUP_CMD="sarban setup"`, the clean-up traps, and `cd`s there), and only then source the libraries above. They never call `setup_coworkers`, `maybe_migrate_repos`, `setup_git_credentials`, `generate_skills` or `setup_statusline`. Their `main` runs, in order:

- `setup-single.sh`: `project_banner` → `project_settings` → `check_dependencies` → `setup_trust_folder` → `single_base_branch` → `project_kit` → `single_claude_md` → `project_git_exclude` → `project_machine_tools` → `project_record` → `project_summary`.
- `setup-polyrepo.sh`: `project_banner` → `_project_made` and `mkdir` `repos/ .claude/ .sarban/` → `project_settings` → `check_dependencies` → `setup_trust_folder` → `GITHUB_ORG` from `settings_get`, `resolve_github_org` → `project_kit` → `polyrepo_discover` (`discover_repos` with `REPO_SOURCES=repos`, repos in place, `verify_github_repos`, `detect_backups`, `load_previous_selections`, `interactive_select`) → `polyrepo_clone` (`clone_repo_urls`, `clone_additional_repos`, `integrate_cloned_repos`) → `polyrepo_generate` (`generate_repo_list`, `generate_missing_claude_md`, `generate_context_file`, `generate_base_branches`, repo details, one-liners, integration map, `generate_additional_directories`; each Claude step asks first) → `project_git_exclude` → `project_machine_tools` → `project_record` → `project_summary`.

A first run that ends before `project_record` takes back what it made. Note a path with `_project_made <path>` before you create it (`_project_folder_file` already does for `.sarban/`, `.sarban/.gitignore` and `.sarban/.env`). The `EXIT` trap, `_project_cleanup`, then calls `_project_undo`: unless the record was written or this is a rerun, it walks that list backwards, `rmdir`s each folder (so only an empty one goes) and removes a file only when `_project_unused_file` says it holds nothing (`.env`: comments and blank lines; `.gitignore`: only `*`). Never `rm -r`, never a glob. The trap must use builtins only: after a SIGINT, bash 5.2 on Linux was seen to fail `$(…)` command substitutions in it. Tests: `tests/setup-project/interrupt.test.ts`.

If you change either `main`, update this list and the README's "Set Up Any Folder" steps. Tests: `npx vitest run --project setup-project`.

## Variables a caller can set

Each has the old behaviour as its default (`_defaults.sh`), so `./sb setup` sets none of them. A caller sets them before sourcing the libraries.

| Variable | Default | Meaning |
|---|---|---|
| `SB_CODE_ROOT` | the folder above `scripts/` | where Sarban's own files are |
| `WORKSPACE` | `$SB_CODE_ROOT` | the root being set up |
| `CLAUDE_DIR`, `OUTPUT_FILE` | `$WORKSPACE/.claude`, `$CLAUDE_DIR/local-repos.md` | |
| `SB_ENV_FILE` | `$WORKSPACE/.env` | the settings file the functions read and write |
| `SB_ENV_EXAMPLE` | `$SB_CODE_ROOT/.env.example` | |
| `SB_TMP_DIR` | `$WORKSPACE/tmp` | caches (the org repo list, the gh token cache) |
| `SB_SETUP_CMD` | `./sb setup` | the command named in generated text and messages |
| `SB_EXCLUDE_ROOTS` | empty | newline-separated folders; `_record_repo` skips a repo at or under one |
| `SB_SETUP_DEFAULTS` | unset | `1`: `ask_yes_no` and `ask_line` take their default without reading |
| `SB_SETUP_SELECT` | unset | `all` or a comma list: `interactive_select` takes exactly these, no selector |
| `SB_SETUP_CLONE` | unset | comma list: `clone_additional_repos` clones exactly these, in any mode, no browser, no `gh` checks |
| `SB_CLONE_URL_TEMPLATE` | unset, read as `git@{host}:{org}/{repo}.git` | the clone URL (`clone_url_for`) |
| `SB_PLUGIN_SETTINGS` | `$WORKSPACE/.claude/settings.json` | where `setup_plugins` reads `enabledPlugins` |
| `SB_PLUGIN_SCOPE` | `project` | the `--scope` of every `claude plugin` call |

`scripts/sb-git` and `scripts/regenerate-context.sh` take their root from `$SB_WORKSPACE` when it is set (`regenerate-context.sh` also changes to it, because its Claude prompt names files relative to the root).

The selectors (`select_with_bash`, the clone browser) read keys from `/dev/tty`, so stdin cannot answer them. A test must never reach them: use the `defaults` / `all` modes, `SB_SETUP_SELECT` and `SB_SETUP_CLONE`, with stdin closed.
