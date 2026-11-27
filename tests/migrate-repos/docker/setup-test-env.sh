#!/usr/bin/env bash
# =============================================================================
# setup-test-env.sh — Populate the Docker container with mock data
#
# Creates:
#   ~/projects/old-repos/          — 3 mock git repos + 1 plain dir
#   ~/projects/my-org/          — The workspace (with migrate-repos.sh)
#   ~/.claude/                     — Mock Claude session history
#   ~/.bashrc, ~/.bash_profile     — Shell configs with old-path aliases
# =============================================================================

set -euo pipefail

HOME_DIR="/home/testuser"
OLD_REPOS_DIR="$HOME_DIR/projects/old-repos"
WORKSPACE_DIR="$HOME_DIR/projects/my-org"
CLAUDE_DIR="$HOME_DIR/.claude"

# Git config (needed for commits)
git config --global user.email "testuser@example.com"
git config --global user.name "Test User"
git config --global init.defaultBranch main

# ─── Create mock git repos at the "old" location ────────────────────────────

create_mock_repo() {
  local path="$1"
  local name="$(basename "$path")"

  mkdir -p "$path/src"
  cd "$path"
  git init
  echo "# $name" > README.md
  echo "export const main = () => console.log('$name');" > src/index.ts
  echo '{ "name": "'$name'", "version": "1.0.0" }' > package.json
  git add -A
  git commit -m "init $name"

  # Some repos have .claude/settings.local.json with absolute paths
  mkdir -p .claude
  cat > .claude/settings.local.json <<EOF
{
  "permissions": {
    "allow": [
      "Bash(find $path/src -type f)",
      "Read($path/src/**)"
    ]
  }
}
EOF
}

mkdir -p "$OLD_REPOS_DIR"

create_mock_repo "$OLD_REPOS_DIR/my-backend"
create_mock_repo "$OLD_REPOS_DIR/my-common"
create_mock_repo "$OLD_REPOS_DIR/my-frontend"

# A non-git directory (should be skipped during migration)
mkdir -p "$OLD_REPOS_DIR/not-a-repo"
echo "just a folder" > "$OLD_REPOS_DIR/not-a-repo/readme.txt"

# ─── Create the workspace (my-org meta-repo) ─────────────────────────────

mkdir -p "$WORKSPACE_DIR/repos"
mkdir -p "$WORKSPACE_DIR/.claude"

# Minimal CLAUDE.md referencing old paths
cat > "$WORKSPACE_DIR/CLAUDE.md" <<'EOF'
# Test Workspace

## Repos
- my-backend/ — Backend
- my-common/ — Shared code
- my-frontend/ — Frontend
EOF

cat > "$WORKSPACE_DIR/.gitignore" <<'EOF'
*
!CLAUDE.md
!.claude/
!.claude/**
EOF

# Workspace .claude/settings.local.json
cat > "$WORKSPACE_DIR/.claude/settings.local.json" <<EOF
{
  "permissions": {
    "allow": [
      "Bash(find $OLD_REPOS_DIR/my-backend/src -type f)"
    ]
  }
}
EOF

# Create scripts directory and install migrate-repos.sh
mkdir -p "$WORKSPACE_DIR/scripts"
cp "$HOME_DIR/_migrate-repos.sh" "$WORKSPACE_DIR/scripts/migrate-repos.sh"
chmod +x "$WORKSPACE_DIR/scripts/migrate-repos.sh"

# Stub setup.sh (referenced by migrate script output)
mkdir -p "$WORKSPACE_DIR/scripts/setup"
cat > "$WORKSPACE_DIR/scripts/setup/setup.sh" <<'EOF'
#!/bin/bash
echo "setup stub"
EOF
chmod +x "$WORKSPACE_DIR/scripts/setup/setup.sh"

# ─── Create mock ~/.claude/ with session history ─────────────────────────────

mkdir -p "$CLAUDE_DIR/projects"

# Helper: create a Claude project dir with mock session data
create_claude_project() {
  local repo_path="$1"
  local session_id="$2"

  # Convert path to Claude dir format: /home/testuser/projects/old-repos/my-backend → -home-testuser-projects-old-repos-my-backend
  local dir_name
  dir_name=$(echo "$repo_path" | sed 's|^/||; s|/|-|g; s|^|-|')

  local proj_dir="$CLAUDE_DIR/projects/$dir_name"
  mkdir -p "$proj_dir"

  # Session file with old paths embedded
  cat > "$proj_dir/$session_id.jsonl" <<EOF
{"type":"tool_use","name":"Read","input":{"file_path":"$repo_path/src/index.ts"}}
{"type":"tool_result","content":"export const main = () => {}"}
{"type":"tool_use","name":"Bash","input":{"command":"cd $repo_path && npm test"}}
{"type":"assistant","content":"I found the file at $repo_path/src/index.ts"}
EOF

  # sessions-index.json
  cat > "$proj_dir/sessions-index.json" <<EOF
{"sessions":[{"id":"$session_id","timestamp":1700000000}]}
EOF
}

create_claude_project "$OLD_REPOS_DIR/my-backend" "aaaa-1111-my-session"
create_claude_project "$OLD_REPOS_DIR/my-common" "bbbb-2222-common-session"
create_claude_project "$OLD_REPOS_DIR/my-frontend" "cccc-3333-frontend-session"

# history.jsonl
cat > "$CLAUDE_DIR/history.jsonl" <<EOF
{"display":"work on my-backend","timestamp":1700000001,"project":"$OLD_REPOS_DIR/my-backend","sessionId":"aaaa-1111-my-session"}
{"display":"fix common bug","timestamp":1700000002,"project":"$OLD_REPOS_DIR/my-common","sessionId":"bbbb-2222-common-session"}
{"display":"frontend drawer","timestamp":1700000003,"project":"$OLD_REPOS_DIR/my-frontend","sessionId":"cccc-3333-frontend-session"}
{"display":"unrelated project","timestamp":1700000099,"project":"$HOME_DIR/projects/other-thing","sessionId":"dddd-4444-other"}
EOF

# ─── Create shell configs with old-path references ───────────────────────────

cat > "$HOME_DIR/.bash_profile" <<EOF
#!/bin/bash
export PROJECTS_DIR="\$HOME/projects"

# Absolute path to a specific repo
export BACKEND_DIR="$OLD_REPOS_DIR/my-backend"
alias mytool="$OLD_REPOS_DIR/my-backend/bin/my-backend"

# Tilde-form aliases
alias gorepo="cd ~/projects/old-repos/my-backend"
alias gocommon="cd ~/projects/old-repos/my-common"

# \$HOME-form export
export BACKEND_PATH="\$HOME/projects/old-repos/my-backend"
EOF

cat > "$HOME_DIR/.bashrc" <<EOF
#!/bin/bash
alias gofrontend="cd $OLD_REPOS_DIR/my-frontend"
alias goother="cd /some/other/unrelated/path"
EOF

cat > "$HOME_DIR/.zshrc" <<EOF
# zsh config
export ZSH_REPO="$OLD_REPOS_DIR/my-backend"
EOF

cat > "$HOME_DIR/.zprofile" <<EOF
# empty zprofile
EOF

echo "Test environment setup complete."
echo "Old repos at: $OLD_REPOS_DIR"
echo "Workspace at: $WORKSPACE_DIR"
echo "Claude dir at: $CLAUDE_DIR"
