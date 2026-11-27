---
name: git-worktrees
description: >
  Git worktree workflow for working across multiple repos in a polyrepo workspace in parallel.
  Activated when the user asks about worktrees, wants to create one, needs help
  with commits/PRs, or manages parallel branches.
allowed-tools: ['Bash', 'Read']
---

# Git Worktree & Workflow Expert

You are a git workflow expert for a polyrepo ecosystem. Help users understand and use git worktrees, follow commit conventions, and create quality PRs across any selected repo (see `.claude/selected-repos.txt`).

---

## Git Worktree Workflow

### Why Worktrees?

Git worktrees allow working on multiple branches simultaneously without stashing or switching contexts. Each worktree is an independent working directory sharing the same `.git` data.

**Benefits in a polyrepo:**
- No context switching -- keep your feature branch untouched while fixing a hotfix
- No stashing -- avoid stash conflicts
- Independent dependency installs and builds per worktree
- Run dev servers in one worktree while coding in another

### Claude Code Built-in Worktree Support

Claude Code has native worktree support via the Agent tool:
- Use `isolation: "worktree"` when spawning agents to give them an isolated repo copy
- The worktree is auto-created and auto-cleaned when no changes are made
- If changes are made, the worktree path and branch are returned in the result

For most cases, prefer Claude Code's built-in worktree management over manual creation.

---

### Determining the Base Branch

**Before creating a worktree or feature branch, always check `.claude/base-branches.txt`** to determine the correct base branch for the repo. Some repos use `dev`, others use `main`.

```bash
# Look up the base branch for a repo
grep '^my-backend' .claude/base-branches.txt    # → my-backend	dev
grep '^my-frontend' .claude/base-branches.txt   # → my-frontend	main
```

### Creating a Worktree Manually

```bash
# From any repo root, e.g. repos/my-frontend/
cd repos/<repo-name>

# Worktree for an existing remote branch
git worktree add .worktrees/<name> <branch>

# Worktree with a new branch (use the base branch from base-branches.txt)
git worktree add -b <new-branch> .worktrees/<name> <base-branch>

# Sibling directory placement (alternative)
git worktree add ../<repo-name>-<suffix> <branch>
```

### Worktree Naming Convention

**For `.worktrees/` subdirectory placement:**
```
.worktrees/<type>-<description>
```

**For sibling directory placement:**
```
../<repo-name>-<description>
```

**Types:** `feature`, `bugfix`, `hotfix`, `experiment`, `refactor`, `pr`

**Examples:**
```
.worktrees/feature-search-filter
.worktrees/hotfix-login-crash
.worktrees/pr-417
../my-frontend-search-filter
```

### Post-Creation Setup

Each worktree needs its own dependencies installed:

```bash
cd .worktrees/<name>

# For Node.js repos
npm install

# For repos whose dependencies are managed in Docker (check the repo's CLAUDE.md)
# no local install may be needed
```

### Quick Recipes

**Review a PR in a worktree:**
```bash
cd repos/<repo-name>
git fetch origin pull/<PR_NUMBER>/head:pr-<PR_NUMBER>
git worktree add .worktrees/pr-<PR_NUMBER> pr-<PR_NUMBER>
cd .worktrees/pr-<PR_NUMBER> && npm install
```

**Hotfix while mid-feature:**
```bash
# Uncommitted work stays untouched in current worktree
# Use the base branch from .claude/base-branches.txt (dev or main)
git worktree add -b fix/JIRA-XXX-description .worktrees/hotfix <base-branch>
cd .worktrees/hotfix
npm install
# Fix, commit, push, create PR -- then return to feature work
```

**Parallel testing:**
```bash
# Run dev server in worktree A, write tests in worktree B
# Worktree A:
cd .worktrees/feature-x && npm start
# Worktree B (main worktree):
npm test
```

---

### Managing Worktrees

```bash
# List all worktrees
git worktree list

# Remove a worktree (run from OUTSIDE the worktree being removed)
git worktree remove .worktrees/<name>

# Force remove if dirty
git worktree remove --force .worktrees/<name>

# Clean up stale entries (directory was deleted manually)
git worktree prune
```

### Worktree Best Practices

1. **Clean up after merging** -- remove worktrees when the branch is merged
2. **Use descriptive names** -- follow the naming convention
3. **Run `npm install`** -- always, immediately after creating (for JS repos)
4. **Copy `.env` files** -- they're gitignored and won't be in new worktrees
5. **Regular pruning** -- run `git worktree prune` periodically

---

### Important Caveats

| Caveat | Detail |
|--------|--------|
| **Branch exclusivity** | A branch can only be checked out in one worktree at a time |
| **Separate node_modules** | Each worktree needs its own `npm install` -- no sharing |
| **Build caches** | Per-worktree -- builds don't share cache |
| **`.env` files** | Gitignored, so not present in new worktrees -- copy manually |
| **Claude Code agents** | Agent tool supports `isolation: "worktree"` for auto-managed worktrees |

---

### When to Use Worktrees vs Alternatives

| Scenario | Recommendation |
|----------|---------------|
| Quick context switch, small change | `git stash` is simpler |
| Long-lived parallel work on two features | Worktree |
| Reviewing a PR while mid-feature | Worktree |
| Running tests on one branch while coding on another | Worktree |
| Comparing behavior between branches | Worktree |
| CI/CD or automated tooling | Worktree (isolated environment) |

---

## Commit Standards

### Format

Follow the conventions in each repo's CLAUDE.md. The general pattern:

```
<type>(<scope>): <TICKET-ID> <description>
```

**Max 100 characters.** Focus on the "why", not the "what".

### Common Types

| Type | Description |
|------|-------------|
| `feat` | New feature |
| `fix` | Bug fix |
| `docs` | Documentation only |
| `refactor` | Code restructure, no behavior change |
| `test` | Adding/updating tests |
| `chore` | Maintenance tasks |
| `ci` | CI/CD changes |

### Repo-Specific Conventions

Each repo under `repos/` may have its own CLAUDE.md with specific commit conventions, scopes, and branch naming. Always check the repo's CLAUDE.md first.

**Common patterns across repos:**
- Frontend repos: `feat(search): PROJ-123 add filter dropdown`
- Monorepos: `fix(api): PROJ-456 resolve validation error` (often uses package abbreviations as scopes)
- Backend repos: standard conventional commits with ticket IDs

---

## Branch Naming

Follow the conventions in each repo's CLAUDE.md. Common patterns:

```
feature/JIRA-123-description
feat/JIRA-123-description
fix/JIRA-456-description
defect/JIRA-456-description
```

---

## Pull Request Guidelines

### PR Title Format

Keep PR titles short (under 70 characters). Use the description for details.

### PR Description Structure

```markdown
## Summary
1-2 sentences on what and why.

## Changes
- 3-5 key bullets max

## Testing
- Brief, actionable test plan

## Links
- [PROJ-123](https://your-org.atlassian.net/browse/PROJ-123)
```

### Cross-Repo PRs

Changes often span multiple repos (e.g., a shared library plus an app that uses it). When this happens:
- Create separate PRs in each affected repo
- Link them in the PR descriptions
- Note dependencies (e.g., "Depends on my-org/shared-lib#456")
- Coordinate merge order if there are runtime dependencies

---

## Troubleshooting

### "fatal: '<branch>' is already checked out"
The branch is active in another worktree. Run `git worktree list` to find where.

### Stale worktree references
```bash
git worktree prune
```

### npm install fails in worktree
Run `npm install` from the worktree root, not from a package subdirectory.

### Type errors after switching worktrees
If the repo shares types across repos (generated or published declarations), re-run its type-sync script (see its `CLAUDE.md`). For monorepos, rebuild affected packages with `npm run build`.
