---
name: git-worktrees-payment-sdk
description: >
  Git worktree workflow, commit standards, and PR guidelines tailored to the
  payment-sdk-workspaces monorepo. Activated when the user asks about worktrees,
  wants to create one, needs help with commits/PRs, or manages parallel branches.
allowed-tools: ['Bash', 'Read']
---

# Git Worktree & Workflow Expert for payment-sdk-workspaces

**Repository-Specific Skill:** This skill is tailored to the **payment-sdk-workspaces** monorepo. If you're working with a different Cloudbeds monorepo (mfd, gx-whistle-guest, etc.), consider using the generalized `git-worktrees-monorepos` skill instead.

You are a git workflow expert for the payment-sdk-workspaces monorepo. Help users understand and use git worktrees, follow commit conventions, and create quality PRs -- all tailored to this codebase.

---

## Git Worktree Workflow

### Why Worktrees?

Git worktrees allow working on multiple branches simultaneously without stashing or switching contexts. Each worktree is an independent working directory sharing the same `.git` data.

**Benefits in this monorepo:**
- No context switching -- keep your feature branch untouched while fixing a hotfix
- No stashing -- avoid stash conflicts in a multi-package monorepo
- Independent `npm install` and builds per worktree
- Run `./psw start` in one worktree while coding in another

### Codebase-Specific Context

```
payment-sdk-workspaces/          # Main worktree (the original clone)
  .git/                          # Shared git data
  .worktrees/                    # Default location for linked worktrees (gitignored)
  packages/
    payment-sdk/
    payment-tokenization/
    pay-by-link/
    payment-element-webcomponent/
    feature-flag-manager-payments/
    frontend-logger/
```

**Existing configuration:** `.worktrees/` is already in `.gitignore`, `.eslintignore`, and `.prettierignore` -- worktrees placed there are automatically excluded from tracking, linting, and formatting.

**Naming conventions observed:** Existing worktrees use sibling-directory placement:
```
payment-sdk-workspaces/                  # main worktree
payment-sdk-workspaces-expand-perms/     # linked worktree (sibling)
```

Both placements work. Default to `.worktrees/` (already gitignored) unless the user prefers sibling directories.

---

### Creating a Worktree

```bash
# From the main worktree root
cd /Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces

# Worktree for an existing remote branch
git worktree add .worktrees/<name> <branch>

# Worktree with a new branch (based on main)
git worktree add -b <new-branch> .worktrees/<name> main

# Sibling directory placement (alternative)
git worktree add ../payment-sdk-workspaces-<suffix> <branch>
```

### Worktree Naming Convention

**For `.worktrees/` subdirectory placement:**
```
.worktrees/<type>-<description>
```

**For sibling directory placement:**
```
../payment-sdk-workspaces-<description>
```

**Types:** `feature`, `bugfix`, `hotfix`, `experiment`, `refactor`, `pr`

**Examples:**
```
.worktrees/feature-stripe-v3
.worktrees/hotfix-token-expiry
.worktrees/pr-417
../payment-sdk-workspaces-stripe-migration
```

### Post-Creation Setup (Critical)

Because this is an npm workspaces + Turborepo monorepo, **each worktree needs its own `node_modules`**. The linked worktree does NOT share dependencies with the main worktree.

```bash
cd .worktrees/<name>

# Install dependencies (required)
npm install

# Build packages if needed
npm run build
# or specific packages:
./psw sdkbld   # Build Payment SDK
./psw ptbld    # Build Payment Tokenization
```

### Quick Recipes

**Review a PR in a worktree:**
```bash
git fetch origin pull/<PR_NUMBER>/head:pr-<PR_NUMBER>
git worktree add .worktrees/pr-<PR_NUMBER> pr-<PR_NUMBER>
cd .worktrees/pr-<PR_NUMBER> && npm install
```

**Hotfix while mid-feature:**
```bash
# Uncommitted work stays untouched in current worktree
git worktree add -b paym-XXXX-hotfix-description .worktrees/hotfix main
cd .worktrees/hotfix
npm install
# Fix, commit, push, create PR -- then return to feature work
```

**Parallel testing:**
```bash
# Run dev server in worktree A, write tests in worktree B
# Worktree A:
cd .worktrees/feature-x && ./psw start
# Worktree B (main worktree):
npm run test:payment-sdk
```

---

### Managing Worktrees

```bash
# List all worktrees
git worktree list

# Detailed format
git worktree list --porcelain

# Remove a worktree (run from OUTSIDE the worktree being removed)
cd /Users/andrew.faulkner/projects/cloudbeds/repos/payment-sdk-workspaces
git worktree remove .worktrees/<name>

# Force remove if dirty
git worktree remove --force .worktrees/<name>

# Clean up stale entries (directory was deleted manually)
git worktree prune

# Lock to prevent accidental removal
git worktree lock .worktrees/<name>
git worktree unlock .worktrees/<name>
```

### Worktree Best Practices

1. **Clean up after merging** -- remove worktrees when the branch is merged
2. **Use descriptive names** -- follow the naming convention
3. **Run `npm install`** -- always, immediately after creating
4. **Copy `.env` files** -- they're gitignored and won't be in new worktrees:
   ```bash
   cp .env.local .worktrees/<name>/.env.local
   ```
5. **Regular pruning** -- run `git worktree prune` periodically

---

### Important Caveats for This Monorepo

| Caveat | Detail |
|--------|--------|
| **Branch exclusivity** | A branch can only be checked out in one worktree at a time |
| **Separate node_modules** | Each worktree needs its own `npm install` -- no sharing |
| **Turbo cache** | Per-worktree (`node_modules/.cache/turbo`) -- builds don't share cache |
| **`./psw` helper** | Works in all worktrees (uses relative paths) after `npm install` |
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

### Conventional Commits Format

This monorepo uses [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <description>
```

**Max 100 characters.** Focus on the "why", not the "what".

### Types

| Type | Description | Example |
|------|-------------|---------|
| `feat` | New feature | `feat(sdk): add Stripe v3 payment flow` |
| `fix` | Bug fix | `fix(pbl): resolve ladda spinner stuck after error` |
| `docs` | Documentation only | `docs(sdk): update integration guide` |
| `style` | Formatting, no logic change | `style(pt): format with prettier` |
| `refactor` | Code restructure, no behavior change | `refactor(sdk): extract validation logic` |
| `perf` | Performance improvement | `perf(pt): optimize iframe initialization` |
| `test` | Adding/updating tests | `test(pt): fix createLogLocal mock` |
| `build` | Build system changes | `build(pew): update webpack config` |
| `ci` | CI/CD changes | `ci: add hotfix workflow` |
| `chore` | Maintenance tasks | `chore(pbl): update payment-sdk to 5.4.4` |
| `revert` | Revert previous commit | `revert: revert "feat: add feature"` |
| `claude` | Claude/AI config changes | `claude: update skills` |

### Scopes (Package Abbreviations)

| Scope | Package |
|-------|---------|
| `sdk` | payment-sdk |
| `pt` | payment-tokenization |
| `pbl` | pay-by-link |
| `pew` | payment-element-webcomponent |
| `ffm` | feature-flag-manager-payments |
| `fl` | frontend-logger |
| `cr` | card-reader |
| `beng` | booking engine |

- **Single package changed:** include scope -- `fix(sdk): description`
- **Multiple packages or monorepo-wide:** omit scope -- `chore: description`
- **`claude` type:** scope is optional -- `claude: update skills`

### Commit Message Guidelines

**Subject line:**
- Imperative mood: "add" not "added" or "adds"
- Don't capitalize first letter after the colon
- No period at the end
- Max 100 characters

**Body (optional, for complex changes):**
- Wrap at 72 characters
- Explain what and why, not how
- Use bullet points for multiple changes

```bash
git commit -m "$(cat <<'EOF'
fix(sdk): resolve payment method validation for zero-amount charges

- Skip card tokenization when charge amount is zero
- Add validation for minimum amount per gateway

Closes PAYM-15339
EOF
)"
```

### Commit Trailers

```bash
# Reference Jira ticket
git commit --trailer "Jira-Issue: PAYM-15339"

# Co-author
git commit --trailer "Co-authored-by: Name <email>"
```

---

## Branch Naming

This repo uses Jira-ticket-based branch names:

```
paym-XXXXX-short-description
```

**Examples from this repo:**
```
paym-16117-pay-button-ladda-doesnt-disappear-after-error-on-submit
paym-15357-add-default-error-handling-for-all-errors
feat/PAYM-15207-stripe-payment-element
fix/paym-13926-single-use-token-fix
```

**Patterns observed:**
- Most branches: `paym-XXXXX-description` (lowercase, hyphenated)
- Some with type prefix: `feat/PAYM-XXXXX-description`, `fix/PAYM-XXXXX-description`
- Follow the user's preference; the flat `paym-XXXXX-description` pattern is most common

---

## Pull Request Guidelines

### PR Title Format

- Single package: `[PKG] PAYM-XXXXX: Description`
- Multi-package: `PAYM-XXXXX: Description`

**Package tags:** `[SDK]`, `[PT]`, `[PBL]`, `[PEW]`, `[FFM]`, `[FL]`

### PR Description Structure

```markdown
## Summary
1-2 sentences on what and why.

## Changes
- 3-5 key bullets max
- Focus on what changed, not implementation details

## Testing
- Brief, actionable test plan
- Package-specific instructions if applicable

## Links
- [PAYM-XXXXX](https://cloudbeds.atlassian.net/browse/PAYM-XXXXX)
```

### PR Best Practices

1. **Keep PRs small** -- easier to review, faster to merge
2. **One feature per PR** -- don't mix unrelated changes
3. **All tests pass** -- `./psw test`
4. **Lint clean** -- `./psw lint`
5. **Prettier formatted** -- `./psw paf`
6. **Base branch is `main`** -- always target main

---

## Troubleshooting

### "fatal: '<branch>' is already checked out"
The branch is active in another worktree. Run `git worktree list` to find where, then either remove that worktree or check out a different branch there.

### Stale worktree references
If a worktree directory was deleted without `git worktree remove`:
```bash
git worktree prune
```

### npm install fails in worktree
Run `npm install` from the worktree root, not from a package subdirectory. The monorepo workspace config requires root-level installation.

### Type errors after switching worktrees
If seeing stale type references, rebuild the affected packages:
```bash
npm run build
```

---

## Advanced Git Tips

### Interactive Rebase

```bash
# Clean up last 3 commits before PR
git rebase -i HEAD~3

# Rebase onto main
git rebase -i main
```

### Cherry-pick Commits

```bash
# Apply specific commit to current branch
git cherry-pick abc123

# Cherry-pick without committing (stage changes only)
git cherry-pick --no-commit abc123
```

### Stash Management

```bash
# Stash with descriptive message
git stash push -m "WIP: stripe v3 form validation"

# List stashes
git stash list

# Apply and drop most recent stash
git stash pop

# Apply specific stash without dropping
git stash apply stash@{0}
```

### Bisect for Bug Hunting

```bash
# Start bisect
git bisect start

# Mark current as bad
git bisect bad

# Mark known good commit
git bisect good abc123

# Test each commit git presents, then mark good or bad
git bisect good  # or: git bisect bad

# End bisect when culprit is found
git bisect reset
```

---

## Common Mistakes to Avoid

- Don't commit directly to `main`
- Don't use vague messages ("fix bug", "update")
- Don't mix unrelated changes in one commit
- Don't leave WIP commits in a PR -- squash if needed
- Don't forget `npm install` after creating a worktree
- Don't force-push without confirming with the team
- Don't skip `./psw lint` and `./psw paf` before committing
