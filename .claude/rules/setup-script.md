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
5. **resolve_github_org** — Read `GITHUB_ORG` from `.env` (or prompt and save it); the org/user used for repo listing and cloning
6. **install_pinchtab** — Install PinchTab CLI for browser automation
7. **setup_plugins** — Install Claude Code plugins
8. **discover_repos** — Find repos in `repos/` and any other `REPO_SOURCES`
9. **verify_github_repos** — Cross-reference against the configured `GITHUB_ORG` repo list (cached for 10 min)
10. **detect_backups** — Identify duplicate/backup repo directories
11. **load_previous_selections** — Restore selections from last run
12. **interactive_select** — Let user choose which repos to include
13. **prompt_custom_repos** — Allow adding repos by directory name
14. **clone_additional_repos** — Browse and clone more repos from the configured org/user
15. **integrate_cloned_repos** — Add newly cloned repos to selections
16. **setup_git_credentials** — Configure git credential helper for GitHub token caching
17. **generate_missing_claude_md** — Use Claude to generate CLAUDE.md for repos that lack one
18. **generate_context_file** — Write `.claude/local-repos.md`
19. **generate_repo_list** — Write `.claude/selected-repos.txt`
20. **generate_base_branches** — Write `.claude/base-branches.txt` (`dev` if the repo has `origin/dev`, else `main`, or `master` when only that exists)
21. **generate_skills** — Remove old per-repo `/repo-expert-*` skills and make sure the single `/repo-expert` skill exists
22. **generate_repo_details** — Use Claude to write `.claude/repo-details.md`
23. **generate_repo_oneliners** — Use Claude to write `.claude/repo-oneliners.txt`
24. **generate_integration_map** — Use Claude agent to write `.claude/integration-map/`
25. **generate_additional_directories** — Add repos that live outside `repos/` to `permissions.additionalDirectories` in `.claude/settings.local.json`
26. **setup_statusline** — Configure Claude Code status line
