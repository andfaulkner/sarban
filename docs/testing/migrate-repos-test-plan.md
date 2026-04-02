# Test Plan: migrate-repos.sh

## Overview

Tests for the repo migration script (`.claude/migrate-repos.sh`). All E2E and integration tests run inside a Docker container that simulates a real developer workstation — complete with Claude Code, shell configs, mock repos, and a mock `~/.claude/` directory.

---

## Sandboxed Test Environment

### Why Docker

The migration script modifies `~/.claude/`, `~/.bashrc`, `~/.bash_profile`, and renames directories. Running this against a real developer machine during testing is dangerous. Docker provides:

- Full filesystem isolation (freely modify `~/`, `~/.claude/`, shell configs)
- Claude Code CLI installed and auth'd via `ANTHROPIC_API_KEY`
- Reproducible environment (same state every test run)
- Realistic setup (git repos, shell aliases, Claude session history)

### Docker Image Contents

The test image simulates a developer workstation with repos at an "old" location that will be migrated:

```
/home/testuser/
  .bashrc                        # Aliases referencing old repo paths
  .bash_profile                  # Exports referencing old repo paths
  .claude/
    history.jsonl                # Mock session history with old paths
    projects/
      -home-testuser-projects-old-repos-mfd/
        <uuid>.jsonl             # Mock session file with old paths
      -home-testuser-projects-old-repos-mfd-common/
        <uuid>.jsonl
      -home-testuser-projects-old-repos-mfd-folio/
        <uuid>.jsonl

  projects/
    old-repos/                   # "Old" location — repos to migrate FROM
      mfd/                       # Mock git repo (git init + commit)
        .git/
        .claude/
          settings.local.json    # Contains absolute paths to old location
        CLAUDE.md
        src/index.ts
      mfd-common/                # Mock git repo
        .git/
        package.json
      mfd-folio/                 # Mock git repo
        .git/
      not-a-repo/                # Plain directory (should be skipped)

    cloudbeds/                   # The workspace — repos migrate TO here
      repos/                     # Target directory
      .claude/
        migrate-repos.sh         # The script under test
        setup-local-context.sh   # (stub)
        settings.local.json      # May contain paths to update
      CLAUDE.md
      .gitignore
```

### Pre-populated Shell Configs

**`~/.bashrc`:**
```bash
export PROJECTS_DIR="$HOME/projects"
export OLD_REPOS_DIR="$HOME/projects/old-repos"
alias gomfd="cd ~/projects/old-repos/mfd"
alias gocommon="cd ~/projects/old-repos/mfd-common"
```

**`~/.bash_profile`:**
```bash
export CLOUDBEDS_DIR="$HOME/projects/old-repos"
alias psw="~/projects/old-repos/payment-sdk-workspaces/psw"
```

### Pre-populated `~/.claude/history.jsonl`

```json
{"display":"test prompt","timestamp":1700000000,"project":"/home/testuser/projects/old-repos/mfd","sessionId":"aaaa-1111"}
{"display":"another prompt","timestamp":1700000001,"project":"/home/testuser/projects/old-repos/mfd-common","sessionId":"bbbb-2222"}
{"display":"unrelated project","timestamp":1700000002,"project":"/home/testuser/projects/other-thing","sessionId":"cccc-3333"}
```

### Pre-populated `~/.claude/projects/` Session Files

Each mock project dir contains a `.jsonl` file with tool calls referencing old paths:

```json
{"type":"tool_use","name":"Read","input":{"file_path":"/home/testuser/projects/old-repos/mfd/src/index.ts"}}
{"type":"tool_result","content":"export const main = () => {}"}
```

---

## Dockerfile

```dockerfile
FROM node:18-slim

RUN apt-get update && apt-get install -y git python3 perl bash curl && rm -rf /var/lib/apt/lists/*

# Install Claude Code CLI
RUN npm install -g @anthropic-ai/claude-code

# Create test user
RUN useradd -m -s /bin/bash testuser
USER testuser
WORKDIR /home/testuser

# The test setup script populates everything at runtime
# (so we can parameterize UUIDs, paths, etc.)
```

The actual file population happens via a **setup script** that runs inside the container before tests execute. This keeps the Dockerfile simple and the test fixtures configurable.

---

## Test Categories

### 1. Unit Tests (No Docker Needed)

These test pure logic extracted into helper functions. Run on the host via Vitest.

| Test | What it verifies |
|------|-----------------|
| `pathToClaudeDir()` | `/home/dev/projects/foo` → `-home-dev-projects-foo` |
| `claudeDirToPath()` | Reverse of above |
| `parsePaths()` | Comma-separated input with quoted entries |
| `derivePathForms()` | Absolute → tilde, `$HOME`, partial |
| `isGitRepo()` | Detects `.git/` dir and `.git` file (worktree) |

These helpers are extracted into a shared TypeScript module (`tests/migrate-repos/helpers/paths.ts`) that mirrors the bash logic, ensuring the test assertions use the same algorithms.

### 2. Integration Tests (Docker, No Claude Auth)

These run the actual bash script inside Docker with mock data. No API key needed — they test filesystem operations only.

#### 2a. Repo Moving

| Test | Setup | Assert |
|------|-------|--------|
| Moves git repos | 3 mock repos in `old-repos/` | All 3 in `repos/`, removed from source |
| Skips non-git dirs | Plain dir in `old-repos/` | Plain dir stays in source |
| Skips existing repos | Pre-place `mfd/` in `repos/` | Original untouched, logs skip |
| Multiple source dirs | Repos in 2 different source dirs | All moved correctly |
| Empty source dir | Source dir with no git repos | Script completes gracefully |

#### 2b. Backup Creation

| Test | Assert |
|------|--------|
| Backup structure | `~/backups/YYYY-MM-DD/dot-claude/` exists with correct contents |
| Shell config backup | `.bashrc`, `.bash_profile` copied to backup dir |
| Backup matches original | `diff -r` shows no differences |

#### 2c. Path Replacement — `~/.claude/`

| Test | Setup | Assert |
|------|-------|--------|
| `history.jsonl` paths updated | Old paths in `project` field | New paths in `project` field |
| `history.jsonl` unrelated preserved | Entry for `/projects/other-thing` | Unchanged |
| Project dir renamed | `-home-testuser-projects-old-repos-mfd/` | → `-home-testuser-projects-cloudbeds-repos-mfd/` |
| Subpath project dirs | `-home-testuser-projects-old-repos-mfd-.claude/` | Also renamed |
| Session `.jsonl` contents | Old paths in tool calls | Updated to new paths |

#### 2d. Path Replacement — Shell Configs

| Test | Setup | Assert |
|------|-------|--------|
| Absolute paths in `.bash_profile` | `export CLOUDBEDS_DIR="/home/testuser/projects/old-repos"` | Updated to new path |
| Tilde paths in `.bashrc` | `alias gomfd="cd ~/projects/old-repos/mfd"` | Updated |
| `$HOME` paths | `export FOO="$HOME/projects/old-repos/mfd"` | Updated |
| Unrelated lines | Other exports, aliases, functions | Completely unchanged |

#### 2e. Per-Repo Settings

| Test | Setup | Assert |
|------|-------|--------|
| `.claude/settings.local.json` | Permission rules with old absolute path | Updated to new path |

#### 2f. Verification Sweep

| Test | Assert |
|------|--------|
| Clean migration | Verification reports no stale refs (exit 0) |
| Intentionally stale | Leave one old ref in a file | Verification detects it |

### 3. E2E Test (Docker, With Claude Auth)

The "gold standard" test. Runs inside Docker with `ANTHROPIC_API_KEY` passed in.

**This test is optional** — skipped if `ANTHROPIC_API_KEY` is not set. It costs a small number of API tokens (~2 cheap `claude -p` calls with haiku).

#### Steps

**Setup (inside container):**
1. Generate `TEST_UUID=$(uuidgen)`
2. Create mock git repo at `~/projects/old-repos/e2e-test-<TEST_UUID>/`
   ```bash
   mkdir -p ~/projects/old-repos/e2e-test-$TEST_UUID
   cd ~/projects/old-repos/e2e-test-$TEST_UUID
   git init && echo "test" > file.txt && git add . && git commit -m "init"
   ```
3. Run Claude to create a session with a unique marker:
   ```bash
   cd ~/projects/old-repos/e2e-test-$TEST_UUID
   RESULT=$(claude -p "Remember this marker: $TEST_UUID" \
     --output-format json --model haiku --bare \
     --dangerously-skip-permissions 2>/dev/null)
   SESSION_ID=$(echo "$RESULT" | jq -r '.session_id')
   ```
4. Verify session files exist:
   ```bash
   CLAUDE_DIR=$(echo ~/projects/old-repos/e2e-test-$TEST_UUID | sed 's|^/||; s|/|-|g; s|^|-|')
   ls ~/.claude/projects/$CLAUDE_DIR/
   ```

**Migration:**
5. Run `migrate-repos.sh` with input piped:
   ```bash
   cd ~/projects/cloudbeds
   echo "~/projects/old-repos" | .claude/migrate-repos.sh
   ```

**Verification:**
6. Assert repo moved: `test -d ~/projects/cloudbeds/repos/e2e-test-$TEST_UUID`
7. Assert source gone: `test ! -d ~/projects/old-repos/e2e-test-$TEST_UUID`
8. Assert Claude project dir renamed to new path format
9. Assert session files contain new paths (grep for new path)
10. Resume session from new location and verify context:
    ```bash
    cd ~/projects/cloudbeds/repos/e2e-test-$TEST_UUID
    RESUME_RESULT=$(claude -p "What was the marker I asked you to remember?" \
      --resume $SESSION_ID --output-format json --model haiku --bare \
      --dangerously-skip-permissions 2>/dev/null)
    ```
11. Assert response contains `TEST_UUID`

**Cleanup:**
12. Remove `~/projects/cloudbeds/repos/e2e-test-$TEST_UUID/`
13. Remove corresponding `~/.claude/projects/` entries
14. Remove test entries from `~/.claude/history.jsonl` (grep out the TEST_UUID)
15. Restore shell configs from backup

---

## Test Infrastructure

### File Structure

```
tests/
  migrate-repos/
    docker/
      Dockerfile                 # Test environment image
      setup-test-env.sh          # Populates mock data inside container
      docker-compose.test.yml    # Orchestrates test runs
    unit.test.ts                 # Unit tests (run on host)
    integration.test.ts          # Integration tests (run in Docker)
    e2e.test.ts                  # E2E test (run in Docker, needs API key)
    helpers/
      paths.ts                   # Path conversion utilities
      docker.ts                  # Docker build/exec helpers
      fixtures.ts                # Test data generators (UUIDs, mock repos, mock sessions)
      cleanup.ts                 # Test cleanup utilities
  vitest.config.ts               # Vitest configuration
package.json                     # Dependencies (vitest, execa, uuid)
tsconfig.json                    # TypeScript config
```

### Docker Workflow

```
Host (Vitest)
  │
  ├── Unit tests run directly on host (no Docker)
  │
  ├── Integration tests:
  │   1. Build Docker image (cached)
  │   2. Start container with workspace mounted read-only
  │   3. Run setup-test-env.sh inside container (populate mock data)
  │   4. Run migrate-repos.sh with piped input
  │   5. Assert filesystem state inside container
  │   6. Destroy container
  │
  └── E2E test:
      1. Build same Docker image
      2. Start container with ANTHROPIC_API_KEY env var
      3. Run setup + Claude session creation
      4. Run migrate-repos.sh
      5. Resume Claude session, verify context
      6. Cleanup + destroy container
```

### Running Tests

```bash
# Install dependencies
npm install

# Unit tests only (fast, no Docker)
npm run test:unit

# Integration tests (requires Docker)
npm run test:integration

# E2E test (requires Docker + ANTHROPIC_API_KEY)
ANTHROPIC_API_KEY=sk-... npm run test:e2e

# All tests
npm test
```

### Environment Variables

| Variable | Required | Purpose |
|----------|----------|---------|
| `ANTHROPIC_API_KEY` | E2E only | Auth for Claude CLI inside container |
| `DOCKER_BUILDKIT` | No | Speeds up Docker builds (default: 1) |

### Script Modifications for Testability

The migration script needs minor changes to support environment variable overrides:

```bash
# At the top of migrate-repos.sh, add:
HOME_DIR="${MIGRATE_HOME:-$HOME}"
CLAUDE_DIR="${MIGRATE_CLAUDE_DIR:-$HOME_DIR/.claude}"
BACKUP_DIR="${MIGRATE_BACKUP_DIR:-$HOME_DIR/backups/$DATE_STAMP}"
```

This allows integration tests to point at a mock home without Docker (for simpler local development of tests), while the Docker-based tests use the container's real `$HOME`.

---

## Notes

- **E2E test cost:** ~$0.01-0.02 per run (2 haiku calls)
- **E2E is optional:** Skipped when `ANTHROPIC_API_KEY` is not set
- **Docker image is cached:** Rebuild only when Dockerfile changes
- **Integration tests are deterministic:** All UUIDs generated per-test, all state in the container
- **No host filesystem mutation:** Integration and E2E tests never touch the host's `~/.claude/` or shell configs
- **Claude `--bare` flag:** Skips hooks, LSP, CLAUDE.md discovery — keeps test sessions fast and minimal
- **Claude `--model haiku`:** Cheapest model, sufficient for echo/recall tests
