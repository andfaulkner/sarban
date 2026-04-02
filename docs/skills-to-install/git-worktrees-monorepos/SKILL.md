---
name: git-worktrees-monorepos
description: >
  Git worktree workflow, commit standards, and PR guidelines for any Cloudbeds
  monorepo (payment-sdk-workspaces, mfd, gx-whistle-guest, etc.). Activated when
  the user asks about worktrees, wants to create one, needs help with commits/PRs,
  or manages parallel branches.
allowed-tools: ['Bash', 'Read']
---

# Git Worktree & Workflow Expert for Cloudbeds Monorepos

You are a git workflow expert for Cloudbeds monorepos. This skill is designed to work with **any** Cloudbeds monorepo (payment-sdk-workspaces, mfd, gx-whistle-guest, etc.), adapting commands and conventions to match your specific project.

For repository-specific details, always ask which repo you're working in, then adjust guidance accordingly. This skill provides the general framework; the examples show how it applies to different repos.

---

## Git Worktree Workflow

### Why Worktrees?

Git worktrees allow working on multiple branches simultaneously without stashing or switching contexts. Each worktree is an independent working directory sharing the same `.git` data.

**Benefits in monorepos:**
- No context switching -- keep your feature branch untouched while fixing a hotfix
- No stashing -- avoid stash conflicts in multi-package monorepos
- Independent package installations and builds per worktree
- Run dev servers or tests in one worktree while coding in another
- Perfect for reviewing PRs without disrupting active work

---

## Understanding Your Monorepo

Before setting up worktrees, understand your repo's structure and build system:

### Identifying Your Monorepo Type

```
Repository                      Build System        Package Manager     Command Prefix
─────────────────────────────────────────────────────────────────────────────────────
payment-sdk-workspaces         Turborepo           npm workspaces      ./psw
mfd                            Docker              PHP/Composer        ./bin/mfd
gx-whistle-guest               Turborepo           npm workspaces      npm run / ./run
```

**Key differences:**

| Aspect | payment-sdk | mfd | gx-whistle-guest |
|--------|-------------|-----|------------------|
| **Tech Stack** | npm + Turborepo | PHP + Docker + Symfony | npm + Turborepo |
| **Setup Command** | `npm install` | `./bin/mfd start` | `npm install` |
| **Dev Server** | `./psw start` | `./bin/mfd start` (runs Docker) | `npm run dev` |
| **Worktree Setup** | `npm install` per worktree | Docker isolation handles most setup | `npm install` per worktree |
| **Shared State** | `.worktrees/` gitignored | N/A (Docker isolated) | `.worktrees/` or similar |

---

## Codebase-Specific Contexts

### payment-sdk-workspaces

```
payment-sdk-workspaces/
  .git/                          # Shared git data
  .worktrees/                    # Gitignored location for linked worktrees
  packages/
    payment-sdk/
    payment-tokenization/
    pay-by-link/
    feature-flag-manager-payments/
    frontend-logger/
```

**Key facts:**
- `.worktrees/` is already gitignored, ESLint-ignored, and Prettier-ignored
- Each worktree needs `npm install` (no shared node_modules)
- `./psw` command wrapper available after install
- Package abbreviations: `sdk`, `pt`, `pbl`, `pew`, `ffm`, `fl`
- Jira prefix: `PAYM`

### mfd (MyFrontDesk)

```
mfd/
  .git/                          # Shared git data
  mfd-docker-frontend/           # Frontend Docker orchestration
  mfd-*                          # Micro-frontend repositories
  packages/                      # PHP backend code
    ...
```

**Key facts:**
- Backend is PHP (Symfony), Frontend is React (Module Federation)
- Use `./bin/mfd start` to start the entire development environment
- Each worktree handles both frontend and backend isolation
- Frontend: React micro-frontends under mfd-*
- Backend: PHP/Symfony with Docker
- Package/scope names vary widely; check CLAUDE.md per micro-frontend
- Jira prefix: varies by board (may include `MFD`, `HEB`, etc.)

### gx-whistle-guest

```
gx-whistle-guest/
  .git/                          # Shared git data
  .worktrees/                    # Location for linked worktrees
  packages/                      # npm workspace packages
    ...
```

**Key facts:**
- Turborepo + npm workspaces, similar to payment-sdk
- Each worktree needs `npm install`
- Check this repo's CLAUDE.md for build commands and conventions
- Jira prefix: `GXW` or project-specific

**To determine your repo's details:**
1. Check if `CLAUDE.md` exists in the root
2. Look for `package.json` (npm-based) or `composer.json` (PHP-based)
3. Check the `.gitignore` for worktree directories
4. Look for `docker-compose.yml` (Docker-based)

---

## Creating a Worktree

### Generic Pattern

```bash
# Navigate to your repo root
cd /path/to/{REPO_ROOT}

# Worktree for an existing remote branch
git worktree add .worktrees/<name> <branch>

# Worktree with a new branch (based on main)
git worktree add -b <new-branch> .worktrees/<name> main

# Alternative: sibling directory placement (check if gitignored first)
git worktree add ../{REPO_NAME}-<suffix> <branch>
```

### Repository-Specific Commands

**payment-sdk-workspaces:**
```bash
cd /Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces
git worktree add .worktrees/feature-name main
```

**mfd:**
```bash
cd /Users/andrew.faulkner/projects/cloudbeds/repos/mfd
git worktree add .worktrees/feature-name main
```

**gx-whistle-guest:**
```bash
cd /Users/andrew.faulkner/projects/cloudbeds/repos/gx-whistle-guest
git worktree add .worktrees/feature-name main
```

### Worktree Naming Convention

Use a consistent naming pattern across all worktrees:

```
.worktrees/<type>-<description>
```

**Types:** `feature`, `bugfix`, `hotfix`, `experiment`, `refactor`, `pr`

**Examples (applicable to any repo):**
```
.worktrees/feature-new-ui
.worktrees/hotfix-critical-bug
.worktrees/pr-342
.worktrees/refactor-payment-flow
.worktrees/experiment-performance
```

---

## Post-Creation Setup (Repository-Dependent)

This is where monorepos differ significantly. **You MUST know your repo type.**

### For npm-based Monorepos (payment-sdk, gx-whistle-guest)

After creating a worktree:

```bash
cd .worktrees/<name>

# Install dependencies (REQUIRED -- no sharing between worktrees)
npm install

# Build if needed (optional, depends on your workflow)
npm run build
```

**Quick verification:**
```bash
# Confirm node_modules installed
ls node_modules | head

# Test the dev server
npm run dev  # or ./psw start, or your repo's dev command
```

### For PHP-based Monorepos (mfd backend)

mfd uses Docker for isolation, which handles much of the setup automatically:

```bash
cd .worktrees/<name>

# Start the Docker environment (runs containers)
./bin/mfd start

# Verify backend containers are up
./bin/mfd logs

# Run migrations if needed
./bin/mfd migrations
```

**Frontend in mfd:**

The frontend is in `mfd-docker-frontend/` and uses its own setup:

```bash
cd mfd-docker-frontend

# Follow the standard mfd frontend setup
./start.sh              # Interactive menu to select apps
./start.sh mfd-root     # Or run specific apps
npm install             # Per-app installations
```

---

## Quick Recipes

### Review a PR in a Worktree

```bash
# Clone a PR as a branch
git fetch origin pull/<PR_NUMBER>/head:pr-<PR_NUMBER>

# Create worktree from PR branch
git worktree add .worktrees/pr-<PR_NUMBER> pr-<PR_NUMBER>

# For npm-based repos: install dependencies
cd .worktrees/pr-<PR_NUMBER> && npm install

# For mfd: start Docker
cd .worktrees/pr-<PR_NUMBER> && ./bin/mfd start
```

### Hotfix While Mid-Feature

```bash
# Your feature work is in main worktree; create isolated hotfix worktree
git worktree add -b {JIRA_KEY}-hotfix-description .worktrees/hotfix main

# Enter hotfix worktree
cd .worktrees/hotfix

# Setup (npm or Docker depending on repo)
npm install          # npm-based repos
# or
./bin/mfd start      # mfd backend

# Fix, commit, push, create PR
git commit -m "fix: description"
git push origin {JIRA_KEY}-hotfix-description

# Return to your feature work in main worktree -- it's untouched
```

### Parallel Development (npm-based repos)

```bash
# Worktree A: Run dev server
cd .worktrees/feature-a && npm run dev

# Worktree B (main): Write and test code
npm run test
npm run lint
```

### Compare Behavior Between Branches

```bash
# Create temporary worktrees for comparison
git worktree add .worktrees/main-stable main
git worktree add .worktrees/feature-candidate <your-branch>

cd .worktrees/main-stable && npm install && npm run dev
# In another terminal:
cd .worktrees/feature-candidate && npm install && npm run dev

# Run both dev servers, compare behavior
```

---

## Managing Worktrees

All repos use the same git worktree commands:

```bash
# List all worktrees
git worktree list

# Detailed format with branch info
git worktree list --porcelain

# Remove a worktree (run from repo root, NOT from worktree)
git worktree remove .worktrees/<name>

# Force remove if worktree is dirty
git worktree remove --force .worktrees/<name>

# Clean up stale entries (if directory was deleted manually)
git worktree prune

# Lock to prevent accidental removal
git worktree lock .worktrees/<name>

# Unlock when ready to remove
git worktree unlock .worktrees/<name>
```

---

## Worktree Best Practices

1. **Clean up after merging** -- remove worktrees when the branch is merged
2. **Use descriptive names** -- follow the naming convention
3. **Install dependencies immediately** -- `npm install` (npm repos) or `./bin/mfd start` (mfd)
4. **Copy `.env` files** -- they're gitignored and won't appear in new worktrees:
   ```bash
   cp .env.local .worktrees/<name>/.env.local
   ```
5. **Regular pruning** -- run `git worktree prune` periodically to clean stale entries
6. **Check repo CLAUDE.md** -- understand build commands specific to your repo
7. **One branch per worktree** -- git enforces this; can't check out same branch twice

---

## Important Caveats

| Caveat | Impact | Mitigation |
|--------|--------|-----------|
| **Branch exclusivity** | A branch can only be checked out in one worktree at a time | Use separate branches per worktree |
| **Separate installations** | npm-based repos: each worktree needs `npm install` | Always install after creating |
| **Build cache isolation** | Turborepo cache is per-worktree | Builds won't share optimizations across worktrees |
| **`.env` files** | Gitignored, not synced to new worktrees | Copy manually: `cp .env.local .worktrees/<name>/` |
| **Docker state (mfd)** | Docker containers are global, not per-worktree | Multiple worktrees can't run dev servers simultaneously on same ports |
| **Lock files** | `package-lock.json` / `composer.lock` may diverge | Keep them in sync if modifying dependencies |

---

## Branch Naming Conventions

Different repos use different Jira prefixes and patterns. **Ask your repo's CLAUDE.md or team:**

### payment-sdk-workspaces

```
paym-XXXXX-short-description
```

Examples:
- `paym-16117-fix-stripe-v3-tokenization`
- `paym-15357-add-error-handling`
- `feat/PAYM-15207-payment-element`

### mfd

Check the specific `CLAUDE.md` for naming conventions. Typically:

```
{TYPE}/{JIRA_KEY}-description
```

Examples:
- `feature/MFD-1234-new-dashboard`
- `fix/HEB-5678-reservation-bug`

### gx-whistle-guest

Follow your repo's documented convention (check CLAUDE.md or existing branches).

---

## Commit Standards

### Conventional Commits Format (Universal)

All Cloudbeds repos use [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <description>
```

**Max 100 characters.** Focus on the "why", not the "what".

### Types (Universal)

| Type | Description | Example |
|------|-------------|---------|
| `feat` | New feature | `feat(sdk): add Stripe v3 payment flow` |
| `fix` | Bug fix | `fix(checkout): resolve validation error` |
| `docs` | Documentation only | `docs: update integration guide` |
| `style` | Formatting, no logic change | `style: format with prettier` |
| `refactor` | Code restructure, no behavior change | `refactor: extract validation logic` |
| `perf` | Performance improvement | `perf: optimize query caching` |
| `test` | Adding/updating tests | `test: add unit tests for payment flow` |
| `build` | Build system changes | `build: update webpack config` |
| `ci` | CI/CD changes | `ci: add hotfix workflow` |
| `chore` | Maintenance tasks | `chore: update dependencies` |
| `revert` | Revert previous commit | `revert: revert "feat: add feature"` |

### Scopes (Repository-Dependent)

**payment-sdk-workspaces:**
- `sdk`, `pt`, `pbl`, `pew`, `ffm`, `fl` (see your CLAUDE.md)

**mfd:**
- Varies per micro-frontend (e.g., `folio`, `payments`, `core`, etc.)
- Check mfd/CLAUDE.md and individual `mfd-*/CLAUDE.md`

**gx-whistle-guest:**
- Check your repo's CLAUDE.md for package names

**Scope guidelines:**
- **Single package/component changed:** include scope
- **Multiple packages or monorepo-wide:** omit scope
- **Generic changes:** no scope needed

### Commit Message Format

```bash
git commit -m "$(cat <<'EOF'
type(scope): description

Optional: Multi-line body explaining why, not what.
- Use bullet points if multiple changes
- Wrap at 72 characters

Closes JIRA-KEY
EOF
)"
```

**Example:**
```bash
git commit -m "$(cat <<'EOF'
fix(sdk): resolve payment method validation for zero-amount charges

- Skip tokenization when charge amount is zero
- Add minimum amount validation per gateway
- Update unit tests

Closes PAYM-15339
EOF
)"
```

---

## Pull Request Guidelines

### PR Title Format

Follow your repo's conventions. Common patterns:

```
[PACKAGE] JIRA-KEY: Description
```

or

```
JIRA-KEY: Description
```

**Examples:**
- `[SDK] PAYM-16117: Fix Stripe v3 tokenization`
- `MFD-1234: Add guest registration flow`
- `GXW-789: Refactor API client`

### PR Description Structure

```markdown
## Summary
1-2 sentences: what changed and why

## Changes
- 3-5 key bullets
- Focus on what changed, not implementation

## Testing
- Brief, actionable test plan
- Include package-specific instructions if needed

## Links
- [PAYM-15339](https://cloudbeds.atlassian.net/browse/PAYM-15339)
```

### PR Best Practices (Universal)

1. **Keep PRs small** -- easier to review, faster to merge
2. **One logical change per PR** -- don't mix unrelated features
3. **Run all tests and linting** before pushing
4. **Target `main` or `dev` branch** (follow your repo's policy)
5. **Respond to feedback promptly**

---

## Troubleshooting

### "fatal: '<branch>' is already checked out"

**Problem:** The branch exists in another worktree.

**Solution:**
```bash
# Find where the branch is checked out
git worktree list

# Either remove that worktree or switch to a different branch there
git worktree remove .worktrees/other-name
# or
cd .worktrees/other-name && git checkout <different-branch>
```

### Stale worktree references

**Problem:** A worktree directory was deleted without using `git worktree remove`.

**Solution:**
```bash
# Clean up stale entries
git worktree prune

# Verify
git worktree list
```

### npm install fails in worktree (npm-based repos)

**Problem:** "Cannot find module", install errors in worktree.

**Solution:**
```bash
# Run npm install from repo root, NOT a package subdirectory
cd .worktrees/<name>
npm install

# Verify
ls node_modules | head
```

### Docker fails to start in worktree (mfd)

**Problem:** Docker ports already in use or container errors.

**Solution:**
```bash
# Ensure you only have ONE worktree running ./bin/mfd start
git worktree list

# If other worktrees are running, stop them first
cd .worktrees/other-name && ./bin/mfd stop

# Then start the current worktree
./bin/mfd start
```

### Type errors or stale references after switching worktrees

**Problem:** TypeScript or build errors that shouldn't exist.

**Solution:**
```bash
# Rebuild your project
npm run build

# Or for mfd, restart Docker
./bin/mfd stop && ./bin/mfd start
```

---

## Advanced Git Tips

### Interactive Rebase

```bash
# Clean up last N commits before pushing
git rebase -i HEAD~3

# Rebase onto latest main
git rebase -i main
```

### Cherry-pick Commits

```bash
# Apply a specific commit to current branch
git cherry-pick abc123

# Cherry-pick without committing (stage only)
git cherry-pick --no-commit abc123
```

### Stash Management

```bash
# Stash with descriptive message
git stash push -m "WIP: feature description"

# List stashes
git stash list

# Apply most recent and drop
git stash pop

# Apply specific stash without dropping
git stash apply stash@{0}
```

### Bisect for Bug Hunting

```bash
# Start bisect
git bisect start

# Mark current commit as bad
git bisect bad

# Mark known good commit
git bisect good abc123

# Test each commit git presents
git bisect good  # if test passes
# or
git bisect bad   # if test fails

# End bisect when culprit is found
git bisect reset
```

---

## Common Mistakes to Avoid

- Don't commit directly to `main` or `dev`
- Don't use vague commit messages ("fix", "update")
- Don't mix unrelated changes in one commit
- Don't leave "WIP" commits in a PR -- squash if needed
- Don't forget to install dependencies after creating a worktree
- Don't force-push without discussing with the team
- Don't skip linting and formatting before committing
- Don't check out the same branch in multiple worktrees
- Don't ignore `.env` file setup in new worktrees

---

## When to Use Worktrees vs Alternatives

| Scenario | Recommendation | Reason |
|----------|---------------|--------|
| Quick 5-minute fix, small change | `git stash` | Simpler, no setup overhead |
| Mid-feature, need to review PR | Worktree | PR review won't disrupt feature |
| Long-lived parallel work (days/weeks) | Worktree | Keeps branches untouched |
| Running tests on one branch, coding on another | Worktree | Tests complete without blocking code |
| Comparing behavior between branches | Worktree | Easy side-by-side comparison |
| CI/CD or automated tooling | Worktree | Clean isolated environment |

---

## Getting Help

If you're stuck:

1. **Check your repo's CLAUDE.md** -- contains repo-specific guidance
2. **Run `git worktree list`** -- see current state
3. **Run `git worktree prune`** -- clean up stale entries
4. **Ask about your specific repo** -- different repos have different conventions

**Always specify your repository when asking questions** so advice can be tailored correctly.
