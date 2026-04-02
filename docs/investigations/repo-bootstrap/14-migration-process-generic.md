# Generic Migration Process: Moving Repos into a Centralized Workspace

This documents the generic process for moving existing git repositories (from any location) into the `repos/` subdirectory of this workspace, and updating all path references system-wide.

---

## Overview

When a developer moves repos from scattered locations (e.g., `~/projects/mfd-repos/`, `~/work/cloudbeds/`, etc.) into `./repos/` under this workspace, every reference to the old paths must be updated. This includes Claude Code internal files, shell configs, IDE settings, and more.

---

## Locations Requiring Path Updates

### Tier 1: Always Required

| Location | What to update | Format |
|----------|---------------|--------|
| **`~/.claude/projects/`** (directory names) | Folder names encode paths with `-` instead of `/`. E.g., `-Users-dev-projects-mfd` → `-Users-dev-projects-cloudbeds-repos-mfd` | Directory rename |
| **`~/.claude/projects/*/` (file contents)** | Session `.jsonl` files contain absolute paths in tool calls, file references, and context | Text replacement in `.jsonl` and `.json` files |
| **`~/.claude/history.jsonl`** | `project` field contains absolute path to the working directory for each session | Text replacement |
| **`~/.bash_profile`** | Aliases, exports, PATH entries referencing repo locations | Text replacement |
| **`~/.bashrc`** | Same as above | Text replacement |
| **`.claude/settings.local.json`** (per-repo) | Each repo may have permission rules with absolute paths | Text replacement |

### Tier 2: Common / Likely

| Location | What to update | How to detect |
|----------|---------------|--------------|
| **`~/.zshrc`** | Aliases, exports (if using zsh) | `grep "old_path" ~/.zshrc` |
| **`~/.zprofile`** | Login shell config (zsh equivalent of `.bash_profile`) | `grep "old_path" ~/.zprofile` |
| **`~/scripts/`** or similar utility dirs | Developer scripts referencing repo paths | `grep -rn "old_path" ~/scripts/` |
| **`.claude/settings.local.json`** (workspace) | Permission rules with absolute paths to repos | `grep "old_path" .claude/settings.local.json` |
| **Staged skills / docs** | Skill files or documentation referencing repo paths | `grep -rn "old_path" docs/` |
| **`.gitconfig` (`includeIf`)** | Conditional git config based on directory paths | `grep "old_path" ~/.gitconfig` |

### Tier 3: Possible / Environment-Dependent

| Location | What to update | How to detect |
|----------|---------------|--------------|
| **VS Code workspace files** (`*.code-workspace`) | `folders[].path` entries | `find ~ -name "*.code-workspace" -exec grep -l "old_path" {} \;` |
| **VS Code settings** (`~/.vscode/`, `~/Library/Application Support/Code/User/`) | Recent files, workspace storage | `grep -rn "old_path" ~/Library/Application\ Support/Code/User/` |
| **JetBrains IDE** (`~/.config/JetBrains/`, `~/Library/Application Support/JetBrains/`) | Recent projects, workspace.xml | `grep -rn "old_path" ~/Library/Application\ Support/JetBrains/` |
| **Docker Compose files** | Volume mount paths (e.g., `../mfd-common:/app`) | `grep -rn "old_path" repos/*/docker-compose*.yml` |
| **Git worktree configs** | `.git` files in worktrees point to main repo | `find repos/ -name ".git" -type f -exec grep -l "old_path" {} \;` |
| **tmux/screen session files** | Saved layouts with directory paths | `grep -rn "old_path" ~/.tmux/` |
| **SSH config** (`~/.ssh/config`) | Match/ProxyCommand entries with paths | `grep "old_path" ~/.ssh/config` |
| **Crontab entries** | Scheduled scripts referencing repo paths | `crontab -l \| grep "old_path"` |
| **npm/yarn global configs** | `link` references, workspace configs | `grep -rn "old_path" ~/.npmrc ~/.yarnrc` |
| **Homebrew services** | LaunchAgent plists with paths | `grep -rn "old_path" ~/Library/LaunchAgents/` |
| **Shell history** (`~/.bash_history`, `~/.zsh_history`) | Not critical but contains old paths | Low priority — history rotates naturally |
| **Alfred/Raycast bookmarks** | Saved workflow paths | App-specific |
| **Finder sidebar favorites** | Pinned folders | Manual — cannot be scripted reliably |
| **Terminal app profiles** (iTerm2, Terminal.app) | Startup directory settings | App-specific config files |
| **Claude Code `~/.claude/statsig/`** | May contain path references | `grep -rn "old_path" ~/.claude/statsig/` |
| **Environment variables in running shells** | Exported vars with old paths | Cannot be fixed retroactively — requires new shell |

### Tier 4: Edge Cases

| Location | Notes |
|----------|-------|
| **Filesystem symlinks** | Symlinks pointing to old locations will break silently |
| **macOS Spotlight metadata** | Indexes old paths — rebuilds automatically over time |
| **Time Machine exclusions** | If repos were excluded by path in Time Machine settings |
| **Backup tool configs** (rsync, rclone, etc.) | Scripts or configs referencing old paths |
| **CI/CD local configs** | `.github/`, Atlantis, ArgoCD local overrides |
| **Database connection strings** | If any local DB configs reference repo paths for migrations/seeds |

---

## Migration Algorithm

For each repo being moved from `OLD_PATH` to `NEW_PATH`:

1. **Move the directory:** `mv OLD_PATH NEW_PATH`
2. **For each location in Tiers 1-3:**
   a. Search for `OLD_PATH` (both absolute and `~/`-relative forms)
   b. Replace with `NEW_PATH` (preserving the original form — absolute stays absolute, `~/` stays `~/`)
   c. For `~/.claude/projects/` directory names: convert path separators (`/` → `-`)
3. **Verify:** Run a comprehensive grep across all known locations to confirm no stale refs remain

### Path Forms to Search For

A single repo path can appear in multiple forms:
```
/Users/dev/projects/mfd-folio           # Absolute
~/projects/mfd-folio                     # Tilde-relative
$HOME/projects/mfd-folio                 # Variable-relative
projects/mfd-folio                       # Partial/relative
-Users-dev-projects-mfd-folio            # Claude projects dir format (/ → -)
```

The script must handle all of these.

---

## Safety Considerations

1. **Always back up before modifying:** `~/.claude/`, `~/.bashrc`, `~/.bash_profile`
2. **Binary files:** Skip binary files during text replacement (`.jsonl` and `.json` are safe; avoid `.sqlite`, images, etc.)
3. **Atomic operations:** If a replacement fails midway, the backup allows full recovery
4. **Running processes:** Close IDEs and Docker before moving repos to avoid file lock issues
5. **Git worktrees:** If any repos have active worktrees, those paths also need updating
6. **Nested repos:** If a monorepo contains child repos (like payment-sdk-workspaces), the parent move handles everything — no need to update internal paths
