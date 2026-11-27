---
paths:
  - "scripts/setup/**"
---

# `./sb setup` — The Setup Script

The setup script (`scripts/setup/setup.sh`) configures the entire workspace. The order of operations:

1. **maybe_migrate_repos** — Offer to migrate repos into `repos/` or symlink to an external folder
2. **setup_env** — Configure `.env` (developer name, email, GitHub username)
3. **check_dependencies** — Verify git, gh CLI availability
4. **resolve_github_org** — Read `GITHUB_ORG` from `.env` (or prompt and save it); the org/user used for repo listing and cloning
5. **install_pinchtab** — Install PinchTab CLI for browser automation
6. **setup_plugins** — Install Claude Code plugins
7. **discover_repos** — Scan `repos/` for all git repositories
8. **verify_github_repos** — Cross-reference against the configured `GITHUB_ORG` repo list (cached for 10 min)
9. **detect_backups** — Identify duplicate/backup repo directories
10. **load_previous_selections** — Restore selections from last run
11. **interactive_select** — Let user choose which repos to include
12. **prompt_custom_repos** — Allow adding repos by directory name
13. **clone_additional_repos** — Browse and clone more repos from the configured org/user
14. **integrate_cloned_repos** — Add newly cloned repos to selections
15. **setup_git_credentials** — Configure git credential helper for GitHub token caching
16. **generate_missing_claude_md** — Use Claude to generate CLAUDE.md for repos that lack one
17. **generate_context_file** — Write `.claude/local-repos.md`
18. **generate_repo_list** — Write `.claude/selected-repos.txt`
19. **generate_base_branches** — Write `.claude/base-branches.txt` (dev or main per repo)
20. **generate_skills** — Create `/repo-expert-*` skills for each selected repo
21. **generate_repo_details** — Use Claude to write `.claude/repo-details.md`
22. **generate_repo_oneliners** — Use Claude to write `.claude/repo-oneliners.txt`
23. **generate_integration_map** — Use Claude agent to write `.claude/integration-map/`
24. **setup_statusline** — Configure Claude Code status line
