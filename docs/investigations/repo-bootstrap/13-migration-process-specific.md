# Migration Process: Specific Record (2026-04-02)

This documents the exact steps taken to migrate the Cloudbeds workspace from a flat structure (repos at top level) to the new `repos/` subdirectory structure.

---

## Pre-Migration State

- 27 child git repos at top level alongside meta-repo files
- Meta-docs in `.cb-docs/`
- Orphaned files: `.context-files/`, `claude-generated-research/`, `test-replays/`, `fix-login.sh`, `rg` symlink
- `scratch/` and `tmp/` at top level

## Migration Steps Executed

### Phase 1: Create structure and relocate non-repo content

```bash
mkdir -p repos docs/investigations docs/reference docs/research docs/skills-to-install docs/todos

# Move .cb-docs → docs
mv .cb-docs/investigations/* docs/investigations/
mv .cb-docs/skills-to-install/* docs/skills-to-install/
mv .cb-docs/todos/* docs/todos/
rmdir .cb-docs/investigations .cb-docs/skills-to-install .cb-docs/todos
rmdir .cb-docs

# Relocate orphaned files
mv .context-files/*.pdf docs/reference/
rmdir .context-files
mv claude-generated-research/*.md docs/research/
rmdir claude-generated-research
mv test-replays scratch/
mv fix-login.sh scratch/
rm rg   # symlink to /opt/homebrew/bin/rg
```

### Phase 2: Move all child repos into `repos/`

```bash
for d in bookingengine-front credit-card-validator docker-compose-tools \
  ens-php-events gx-whistle-guest mfd mfd-common mfd-common-externals \
  mfd-common-libs mfd-common-permissions mfd-core mfd-docker-frontend \
  mfd-folio mfd-heads-and-beds mfd-modules mfd-nextgen-components \
  mfd-payments mfd-remotes mfd-root mfd-translations myfrontdesk-docker-local \
  payment-sdk-workspaces payment-sdk-workspaces-expand-perms \
  payments-configuration-service shared-tools \
  webpack-module-federation-types-plugin booking-engine-dev-tools; do
  mv "$d" repos/
done

# Clean up empty dirs left behind
rmdir mfd-core  # empty dir left after move
```

### Phase 3: Update in-repo configuration files

**`.gitignore`** — Rewrote to simplified deny-all strategy:
- Removed `.cb-docs/` whitelist
- Added `docs/` whitelist
- Simplified `.claude/` rules with explicit gitignore-within entries

**`CLAUDE.md`** — Updated all filesystem path references:
- `cd mfd-docker-frontend` → `cd repos/mfd-docker-frontend`
- `mfd/CLAUDE.md` → `repos/mfd/CLAUDE.md`
- `mfd/secrets/.env.local` → `repos/mfd/secrets/.env.local`
- `mfd-core/.github/...` → `repos/mfd-core/.github/...`
- Added note about `repos/` structure in Repository Overview

**`README.md`** — Updated all filesystem paths and references to `.cb-docs/` → `docs/`

**`.claude/setup-local-context.sh`** — 10 lines updated:
- Line 77: Scan loop `"$WORKSPACE"/*/` → `"$WORKSPACE"/repos/*/`
- Line 217: `$WORKSPACE/$1` → `$WORKSPACE/repos/$1`
- Line 503: Custom dir validation
- Line 545: CLAUDE.md existence check
- Lines 625, 633, 635, 636, 639, 640, 645: Skill generation paths
- Lines 649, 651: Skill template read instructions
- Lines 657, 675, 676, 677: Skill template key paths

**`.claude/settings.local.json`** — Updated permission rules:
- `cloudbeds/mfd-folio/src` → `cloudbeds/repos/mfd-folio/src`
- `cloudbeds/mfd` → `cloudbeds/repos/mfd` (in find commands)

**`docs/skills-to-install/git-worktrees-payment-sdk/SKILL.md`** — Updated absolute paths
**`docs/skills-to-install/git-worktrees-monorepos/SKILL.md`** — Updated absolute paths for all 3 example repos

### Phase 4: Update Claude Code internal files (`~/.claude/`)

**Directory renames in `~/.claude/projects/`:**
```bash
cd ~/.claude/projects
for dir in \
  "-Users-andrew-faulkner-projects-cloudbeds-bookingengine-front" \
  "-Users-andrew-faulkner-projects-cloudbeds-mfd" \
  "-Users-andrew-faulkner-projects-cloudbeds-mfd-core" \
  "-Users-andrew-faulkner-projects-cloudbeds-mfd-folio" \
  "-Users-andrew-faulkner-projects-cloudbeds-payment-sdk-workspaces"; do
  newdir=$(echo "$dir" | sed 's/cloudbeds-/cloudbeds-repos-/')
  mv -- "./$dir" "./$newdir"
done
```

**`~/.claude/history.jsonl`:**
- Backed up to `~/.claude/history.jsonl.bak`
- Used Python regex to add `repos/` after `projects/cloudbeds/` for child repo paths
- Pattern: `(projects/cloudbeds)/(?!repos/)([a-zA-Z])` → `\1/repos/\2`
- 1,460 lines updated out of 2,081 total
- 6 remaining stale refs were in user-typed `display` fields (verbatim messages, not executable paths)

**Session files in `~/.claude/projects/*/`:**
- Same regex applied to all `.jsonl` and `.json` files
- 149 files updated in 5 renamed project directories
- 15 files updated in the top-level cloudbeds project directory
- `sessions-index.json` files checked — no changes needed

### Phase 5: Update shell configuration

**`~/.bash_profile`:**
- `CLOUDBEDS_DIR="$PROJECTS_DIR/cloudbeds"` → `"$PROJECTS_DIR/cloudbeds/repos"`
- `alias psw="~/projects/cloudbeds/payment-sdk-workspaces/psw"` → `"~/projects/cloudbeds/repos/payment-sdk-workspaces/psw"`
- psw autocomplete init path updated similarly

**`~/.bashrc`** — No changes needed (no cloudbeds refs)
**`~/.zshrc`**, **`~/.zprofile`** — No changes needed

### Phase 6: Update external scripts

**`~/scripts/bash/docker/troubleshoot-mfd-containers.sh`:**
- `$HOME/projects/cloudbeds/mfd-docker-frontend` → `$HOME/projects/cloudbeds/repos/mfd-docker-frontend`

**`~/scripts/doc/troubleshooting-mfd-translations.md`:**
- 5 path references updated (`mfd-docker-frontend` and `mfd-translations`)

**`~/scripts/bash/aliases.sh`** — Already had correct path (updated independently)

## Post-Migration Verification

Full sweep confirmed clean across:
- All `.claude/` config files
- All committed files (CLAUDE.md, README.md, .gitignore, skills, scripts)
- `~/.claude/history.jsonl` and `~/.claude/projects/`
- `~/.bash_profile`, `~/.bashrc`, `~/.zshrc`, `~/.zprofile`
- `~/scripts/` (all files)
- `~/.gitconfig`
- IDE configs (none existed)
- Docker frontend configs (uses relative paths — no changes needed)
- Symlinks (none found)
- Git worktree refs (none found)
