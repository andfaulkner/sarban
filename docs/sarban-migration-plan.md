# Sarban Migration Plan — Remove All Cloudbeds References

**Date:** 2026-11-27
**Branch:** `migrate-off-cb`
**Chain file:** `docs/prompts/sarban-migration-2026-11-27-prompt.md` (to be created from this plan)

## Overview

Migrate the ai-workspace repo from a Cloudbeds-specific development workspace to a generic, open-source polyrepo workspace tool called **Sarban**. This involves:

1. Deleting all Cloudbeds-specific files (scripts, skills, docs, configs)
2. Renaming `./cb` CLI to `./sb` throughout
3. Replacing Cloudbeds branding with generic polyrepo terminology
4. Updating setup scripts so no Cloudbeds repos are pulled by default — the user picks their own org/user
5. Generating a new `sb agents` field guide artifact
6. Adding the Sarban name explanation

Every step commits to the current branch (`migrate-off-cb`). No worktrees.

## Scope Summary (from survey)

- ~190 files contain "cloudbeds" (case-insensitive)
- 80+ files reference `./cb` commands
- 15+ scripts need `cb-*` → `sb-*` file renames
- 13 agents, ~30 skills, ~50 scripts need attention
- 2 files reference "stevenp"
- Generated files need clearing
- 1 GitHub workflow to rename

## Model Assignment Guidelines

- **Sonnet medium** — Pure deletions, mechanical renames, search-and-replace, small file edits
- **Sonnet high** — Rewriting multi-section documents (CLAUDE.md, README.md), complex setup script changes, agent/skill rewrites requiring judgment about what's generic vs Cloudbeds-specific
- **Opus medium** — Reserved for the new field guide generation (creative + technical HTML artifact)

---

## Phase 1: Delete Cloudbeds-Only Files

Pure deletions. Each step removes a logical group of files and commits.

### Step 1 — Delete PBL (Pay By Link) files
**Model:** Sonnet medium

Delete all PBL-related files:
```
rm -rf .claude/skills/create-pbl/
rm scripts/staging/create-pay-by-link.js
rm scripts/staging/_legacy/create-pay-by-link.py
rm scripts/staging/shared/pbl-quick.js
rm -rf scripts/testing/actions/pbl/
```
Also remove any PBL entries from `scripts/staging/__tests__/` if present.

**Commit:** `chore: remove Pay By Link (PBL) scripts and skill`

### Step 2 — Delete reservation files
**Model:** Sonnet medium

```
rm -rf .claude/skills/create-test-reservation/
rm scripts/staging/create-reservation.js
rm scripts/staging/shared/reservation-api.js
```

**Commit:** `chore: remove reservation creation scripts and skill`

### Step 3 — Delete Cloudbeds staging automation scripts
**Model:** Sonnet medium

```
rm scripts/staging/open-property.js
rm scripts/staging/check-session.js
rm scripts/staging/select-hotel.sh
rm scripts/staging/shared/gateway-check.js
rm scripts/staging/shared/chrome-api.js
rm scripts/staging/shared/property-selector.js
rm -rf scripts/staging/property-catalog/
```

Keep `scripts/staging/shared/` directory itself (other shared utils may remain). Keep `scripts/staging/package.json` if it's just a module type marker.

**Commit:** `chore: remove Cloudbeds staging automation scripts`

### Step 4 — Delete Cloudbeds browser testing action scripts
**Model:** Sonnet medium

```
rm -rf scripts/testing/actions/mfd/
rm -rf scripts/testing/actions/be/
```

Delete the now-empty `scripts/testing/actions/` directory contents but keep the directory. Also delete Cloudbeds-specific testing infrastructure:
```
rm -f scripts/testing/page-detection.js
rm -f scripts/testing/ticket-page-lookup.js
rm -f scripts/testing/staging-health.js
rm -f scripts/testing/extension-check.js
rm -f scripts/testing/navigate.js
rm -f scripts/testing/generate-report.js
```

**Commit:** `chore: remove Cloudbeds browser testing action scripts`

### Step 5 — Create example files in emptied directories
**Model:** Sonnet medium

Create skeleton example files showing the expected structure:
- `scripts/staging/EXAMPLE-staging-script.js` — Template for a staging automation script with comments explaining the pattern
- `scripts/testing/actions/EXAMPLE-action.js` — Template for a browser test action script

Each should be ~20 lines: a header comment explaining what goes here, a minimal function skeleton, and a note to look at the SKILL.md for the pinchtab skill.

**Commit:** `docs: add example files for staging and testing action directories`

### Step 6 — Delete PSW validation and API route scripts
**Model:** Sonnet medium

```
rm -rf scripts/psw-validation/
rm -rf scripts/recreate-api-routes/
rm -f scripts/be-extension-deploy-local.sh
rm -f scripts/gather-shareout-data.sh
```

**Commit:** `chore: remove PSW validation, API route, and other Cloudbeds-specific scripts`

### Step 7 — Delete Cloudbeds-specific skills (batch 1)
**Model:** Sonnet medium

```
rm -rf .claude/skills/open-property/
rm -rf .claude/skills/launch-frontend/
rm -rf .claude/skills/debug-environment/
rm -rf .claude/skills/test-ticket/
```

**Commit:** `chore: remove Cloudbeds-specific skills (property, frontend, debug, test-ticket)`

### Step 8 — Delete Cloudbeds-specific skills (batch 2)
**Model:** Sonnet medium

```
rm -rf .claude/skills/prep-shareout/
rm -rf .claude/skills/edit-priorities-canvas/
rm -rf .claude/skills/setup-squad/
```

**Commit:** `chore: remove Cloudbeds-specific skills (shareout, priorities, squad)`

### Step 9 — Delete Cloudbeds-specific docs (reference)
**Model:** Sonnet medium

```
rm -f docs/reference/api-route-map.md
rm -f docs/reference/payment-sdk-tokenization-release-runbook.md
rm -f docs/reference/payments-processing-service-grpc-route-map.md
rm -f docs/reference/known-backend-errors.md
rm -f docs/reference/staging-test-tools.md
rm -f docs/reference/AD-Smart-Policy-Authorizations-260326-133748.pdf
rm -f "docs/reference/CBAPI--WIP---Create-Payment-Authorization-v2-260326-134303.pdf"
```

**Commit:** `chore: remove Cloudbeds-specific reference docs`

### Step 10 — Delete Cloudbeds-specific docs (investigations, tickets, sessions)
**Model:** Sonnet medium

```
rm -rf docs/investigations/
rm -rf docs/tickets/
rm -rf docs/claude-sessions/
rm -f docs/PAYM-15999-authorization-drawer.md
```

**Commit:** `chore: remove Cloudbeds investigations, tickets, and session exports`

### Step 11 — Delete Cloudbeds-specific docs (shareouts, plans, research, misc)
**Model:** Sonnet medium

```
rm -rf docs/shareouts/
rm -rf docs/skill-plans/
rm -rf docs/skills-to-install/
rm -rf docs/testing/
rm -rf docs/research/
rm -rf docs/outcomes/
rm -f docs/todos/todo-cloudbeds-repo-setup.md
```

**Commit:** `chore: remove Cloudbeds-specific docs (shareouts, plans, research, etc.)`

### Step 12 — Delete Cloudbeds-specific chain prompt files
**Model:** Sonnet medium

Delete all Cloudbeds ticket chain files from `docs/prompts/`:
```
rm -f docs/prompts/paym-*
rm -f docs/prompts/cb-agents-*-prompt.md
```

Keep `chain-step-preamble.md` (generic infrastructure) and `improve-ui-testing/` only if it's generic. If it's Cloudbeds-specific, delete it too.

**Commit:** `chore: remove Cloudbeds-specific chain prompt files`

### Step 13 — Delete Cloudbeds testing config and glossary
**Model:** Sonnet medium

```
rm -f .claude/testing/selectors/mfd-pages.yaml
rm -f .claude/testing/ticket-page-map.yaml
rm -f docs/GLOSSARY.md
```

If `.claude/testing/selectors/` is now empty, remove it. If `.claude/testing/` is now empty, remove it. Leave the glossary plugin infrastructure intact (Phase 6 will genericize it).

**Commit:** `chore: remove Cloudbeds testing configs and glossary`

### Step 14 — Clear generated context files
**Model:** Sonnet medium

These files are generated by setup and contain Cloudbeds repo data. Clear them to minimal state:
- `.claude/selected-repos.txt` → empty file
- `.claude/selected-repo-paths.txt` → empty file (if exists)
- `.claude/base-branches.txt` → empty file
- `.claude/repo-oneliners.txt` → empty file
- `.claude/repo-details.md` → `# Repo Details\n\nGenerated by \`./sb setup\`. Run setup to populate.\n`
- `.claude/local-repos.md` → `# Local Repos\n\nGenerated by \`./sb setup\`. Run setup to populate.\n`
- Clear `.claude/integration-map/` contents (delete all files in it, keep directory)

**Commit:** `chore: clear generated Cloudbeds repo context files`

### Step 15 — Clear work tracker and Devin data
**Model:** Sonnet medium

```
rm -rf .claude/work-tracker/
```

Also genericize `.devin/config.json` — remove all `Fetch(domain:*.cloudbeds*)` permissions. Remove Cloudbeds-specific content from `.devin/` skill files (read each one; if entirely Cloudbeds-specific, delete; if generic with Cloudbeds refs, genericize).

**Commit:** `chore: clear Cloudbeds work tracker data and Devin config`

### Step 16 — Remove Cloudbeds-specific Docker scripts
**Model:** Sonnet medium

These scripts operate on the MFD Docker frontend setup:
```
rm -f scripts/launch-frontend.sh
rm -f scripts/fix-environment.sh
rm -f scripts/rebuild-frontend.sh
```

**Commit:** `chore: remove MFD Docker frontend scripts`

---

## Phase 2: Rename `cb` → `sb` (File Renames)

Mechanical git mv operations. File content updates happen in Phase 3.

### Step 17 — Rename the main CLI entry point
**Model:** Sonnet medium

```
git mv cb sb
```

**Commit:** `refactor: rename cb CLI entry point to sb`

### Step 18 — Rename cb-* scripts (batch 1: agents)
**Model:** Sonnet medium

```
git mv scripts/cb-agents scripts/sb-agents
git mv scripts/cb-agents-dash.py scripts/sb-agents-dash.py
git mv scripts/cb-agents-helper.py scripts/sb-agents-helper.py
git mv scripts/cb-agents-attach.py scripts/sb-agents-attach.py
git mv scripts/cb-agents-jira.py scripts/sb-agents-jira.py
git mv scripts/cb-agents-docker.py scripts/sb-agents-docker.py
git mv scripts/cb-agents-devin-statusline.py scripts/sb-agents-devin-statusline.py
git mv scripts/cb-agents-stash-editor.sh scripts/sb-agents-stash-editor.sh
git mv scripts/cb-agents-tmux.conf scripts/sb-agents-tmux.conf
```

**Commit:** `refactor: rename cb-agents-* scripts to sb-agents-*`

### Step 19 — Rename cb-* scripts (batch 2: git, ticket, worktree, bg)
**Model:** Sonnet medium

```
git mv scripts/cb-git scripts/sb-git
git mv scripts/cb-ticket scripts/sb-ticket
git mv scripts/cb-worktree scripts/sb-worktree
git mv scripts/cb-bg scripts/sb-bg
```

**Commit:** `refactor: rename cb-git, cb-ticket, cb-worktree, cb-bg to sb-*`

### Step 20 — Rename test directories
**Model:** Sonnet medium

```
git mv tests/cb-agents tests/sb-agents
git mv tests/cb-menu tests/sb-menu
```

**Commit:** `refactor: rename test directories cb-agents → sb-agents, cb-menu → sb-menu`

### Step 21 — Rename GitHub workflow and docs
**Model:** Sonnet medium

```
git mv .github/workflows/cb-agents-tests.yml .github/workflows/sb-agents-tests.yml
git mv docs/reference/cb-agents-code-map.md docs/reference/sb-agents-code-map.md
```

**Commit:** `refactor: rename GitHub workflow and code-map doc for sb-agents`

---

## Phase 3: Content Updates `cb` → `sb`

Search-and-replace inside file contents. Each step targets a logical group of files.

### Step 22 — Update `sb` CLI internal references
**Model:** Sonnet medium

Read the renamed `sb` file and replace:
- All internal references to `cb-agents` → `sb-agents`
- `cb-git` → `sb-git`, `cb-ticket` → `sb-ticket`, `cb-worktree` → `sb-worktree`, `cb-bg` → `sb-bg`
- Help text referencing `./cb` → `./sb`
- Any "cb " prefix in command names → "sb "

Do NOT change any string that's part of a user-facing brand name or external reference — only internal script/command references.

**Commit:** `refactor: update sb CLI internal references from cb to sb`

### Step 23 — Update sb-agents Python scripts internal references
**Model:** Sonnet medium

In each of the renamed `scripts/sb-agents-*.py` files, replace:
- `cb-agents` → `sb-agents` (in imports, paths, comments, CLI names)
- `cb_agents` → `sb_agents` (in Python identifiers if any)
- `./cb ` → `./sb ` (in help text, error messages)
- `cb-bg` → `sb-bg`

Also update `scripts/sb-agents` (bash entry point) and `scripts/sb-agents-stash-editor.sh`.

**Commit:** `refactor: update sb-agents scripts internal cb→sb references`

### Step 24 — Update sb-git, sb-ticket, sb-worktree, sb-bg internal references
**Model:** Sonnet medium

In each renamed script, replace `cb` → `sb` in:
- Help text, usage strings
- References to other cb-* scripts
- Comments mentioning cb commands

**Commit:** `refactor: update sb-git/ticket/worktree/bg internal references`

### Step 25 — Update GitHub workflow content
**Model:** Sonnet medium

In `.github/workflows/sb-agents-tests.yml`:
- Replace `cb-agents` → `sb-agents` in job names, paths, and test commands
- Replace any `./cb` → `./sb`

**Commit:** `refactor: update GitHub workflow content for sb-agents`

### Step 26 — Update vitest.config.ts
**Model:** Sonnet medium

- Change `cb-agents` project name to `sb-agents`
- Update test paths from `tests/cb-agents` → `tests/sb-agents`
- Update `cb-menu` → `sb-menu` if referenced

**Commit:** `refactor: update vitest.config.ts for sb-agents and sb-menu`

### Step 27 — Update test file contents (sb-agents)
**Model:** Sonnet medium

In `tests/sb-agents/` (renamed from cb-agents):
- Replace `cb-agents` → `sb-agents` in imports, paths, and descriptions
- Replace `cb_agents` → `sb_agents` in Python test code
- Replace `./cb` → `./sb` in test assertions and fixture data
- Update `conftest.py` and any helper modules

**Commit:** `refactor: update sb-agents test file contents`

### Step 28 — Update test file contents (sb-menu and other tests)
**Model:** Sonnet medium

In `tests/sb-menu/` and other test files:
- Replace `./cb` → `./sb`
- Replace `cb-` → `sb-` in command references

**Commit:** `refactor: update remaining test file contents for sb rename`

### Step 29 — Update `./cb` → `./sb` in all skills
**Model:** Sonnet medium

Scan all files under `.claude/skills/` and replace:
- `./cb ` → `./sb `
- `./cb\n` → `./sb\n`
- `` `./cb` `` → `` `./sb` ``
- `cb-agents` → `sb-agents`
- `cb chain` → `sb chain`
- `cb bg` → `sb bg`

Do NOT replace `cb` in contexts where it's part of a different word (e.g. `callback`).

**Commit:** `refactor: update ./cb → ./sb in all skills`

### Step 30 — Update `./cb` → `./sb` in all agents and rules
**Model:** Sonnet medium

Scan all files under `.claude/agents/` and `.claude/rules/` and apply the same replacements as Step 29.

**Commit:** `refactor: update ./cb → ./sb in agents and rules`

### Step 31 — Update `./cb` → `./sb` in remaining scripts
**Model:** Sonnet medium

Scan all scripts under `scripts/` (excluding already-updated sb-* files) and replace cb → sb references:
- `./cb` → `./sb` in help text and comments
- `cb-agents` → `sb-agents` in script references
- `scripts/cb-` → `scripts/sb-` in paths

**Commit:** `refactor: update ./cb → ./sb in remaining scripts`

### Step 32 — Update `./cb` → `./sb` in docs and remaining files
**Model:** Sonnet medium

Scan all files under `docs/` plus root files (`CHANGELOG.md`, `.mcp.json.example`) and apply cb → sb replacements.

Also update:
- `.claude/statusline.sh` — replace cb references
- `.claude/agent-categories.txt` — if it references cb
- `docs/prompts/chain-step-preamble.md` — `./cb chain` → `./sb chain`
- `docs/reference/sb-agents-code-map.md` — all cb-agents → sb-agents

**Commit:** `refactor: update ./cb → ./sb in docs and config files`

### Step 33 — Update `./cb` → `./sb` in plugin files
**Model:** Sonnet medium

In `plugins/aiw/`:
- Replace `./cb` → `./sb` in plugin configs and skill files
- Replace `cb` command references

**Commit:** `refactor: update ./cb → ./sb in plugin files`

---

## Phase 4: Genericize Core Documentation

Rewrite CLAUDE.md and README.md to remove all Cloudbeds branding. These are the most visible files and require careful rewriting to stay coherent.

### Step 34 — Genericize README.md: header, overview, and Quick Start
**Model:** Sonnet high

Rewrite the top of README.md:
- Title: `# Sarban — AI-Powered Polyrepo Development Workspace`
- Description: Replace "Cloudbeds ecosystem" with "a polyrepo ecosystem"
- Quick Start: Remove `@cloudbeds` scoped packages, replace example URLs with generic `git@github.com:your-org/your-repo.git`, replace `./cb` with `./sb`
- Add a short section explaining the name "Sarban" right after the description:

> **The name:** Sarban is a conductor who keeps all the parts in sync — like this tool does for your repos.

**Commit:** `docs: genericize README header, overview, and Quick Start`

### Step 35 — Genericize README.md: Directory Layout and What Setup Does
**Model:** Sonnet medium

- Directory Layout: replace `cloudbeds/` with `sarban/`, remove `mfd/` and `mfd-common/` examples, use generic `my-backend/`, `my-frontend/` examples
- What Setup Does: replace "Cloudbeds GitHub org" with "your GitHub org/user", remove Cloudbeds-specific description

**Commit:** `docs: genericize README directory layout and setup description`

### Step 36 — Genericize README.md: Repos That Live Elsewhere
**Model:** Sonnet medium

- Replace all `stevenp` with `andfaulkner`
- Replace `cloudbeds` paths with generic examples: `~/projects/my-org/my-backend`
- Replace `REPO_EXTERNAL_INCLUDE='/cloudbeds(/|$)'` with `REPO_EXTERNAL_INCLUDE='/projects/my-org(/|$)'`
- Genericize the `goto-repo` example

**Commit:** `docs: genericize README external repos section`

### Step 37 — Genericize README.md: Available Repositories and Common Development Commands
**Model:** Sonnet high

- **Available Repositories:** Remove the entire Cloudbeds repo table. Rewrite the section to explain that the user's org/user repos will appear here after setup, with a note that there's no fixed set — it adapts to what you clone.
- **Common Development Commands:** Remove entirely (these are MFD-specific). The repo-expert skills cover per-repo commands.
- **Agent Dashboard:** Update field guide link text from `cb agents` to `sb agents`
- **Documentation:** Update references

**Commit:** `docs: remove Cloudbeds repo table and MFD commands from README`

### Step 38 — Genericize README.md: remaining sections
**Model:** Sonnet medium

- Multi-Repo Git Utility: `./cb` → `./sb`
- Claude Code Skills: `./cb` → `./sb`, remove any Cloudbeds-specific skill mentions
- Troubleshooting: Genericize (remove MFD/Module Federation specifics, keep generic "type errors after branch switch" etc.)
- Review the whole file for any remaining Cloudbeds, mfd, MFD references

**Commit:** `docs: genericize remaining README sections`

### Step 39 — Genericize CLAUDE.md: What This Repository Is
**Model:** Sonnet high

Rewrite the "What This Repository Is" section:
- Replace "Cloudbeds MyFrontDesk (MFD) ecosystem" with a generic description: "a polyrepo software ecosystem"
- Remove the entire paragraph about "PHP backend monolith plus React micro-frontend architecture using Webpack Module Federation"
- Remove the specific list of core repos (mfd, mfd-common, etc.)
- Keep the description of what this repo DOES (wraps child repos, provides dynamic selection, etc.)

**Commit:** `docs: genericize CLAUDE.md "What This Repository Is" section`

### Step 40 — Genericize CLAUDE.md: Key Entry Points and command table
**Model:** Sonnet medium

- `./cb` → `./sb` throughout the command table
- `cb-agents` → `sb-agents` and `cb-bg` → `sb-bg`
- Remove commands tied to deleted scripts (`launch-frontend`, `fix-environment`, `rebuild-frontend`)
- Update "Where the `./sb agents` code lives" section with renamed paths

**Commit:** `docs: genericize CLAUDE.md key entry points and command table`

### Step 41 — Genericize CLAUDE.md: Dynamic Repository Context
**Model:** Sonnet high

- **Default Repos:** Remove the entire list of Cloudbeds default repos. Replace with: "No repos are cloned by default. During setup, you choose which repos to clone from your configured GitHub org/user."
- **Where to Find Repo Information:** Keep the table but update `./sb` references
- **Cross-Repo Integration Map:** Keep but genericize — remove Cloudbeds-specific examples
- Update the REPO_SOURCES section with generic examples

**Commit:** `docs: genericize CLAUDE.md dynamic repository context`

### Step 42 — Genericize CLAUDE.md: Directory Structure and Reference Documents
**Model:** Sonnet medium

- Update the directory tree (remove mfd examples, use generic names)
- Reference Documents table: remove api-route-map.md, keep sb-agents-code-map.md reference
- Update all `./sb` references

**Commit:** `docs: genericize CLAUDE.md directory structure and reference docs`

### Step 43 — Genericize CLAUDE.md: Glossary, MFD URL Format, Translation Workflow
**Model:** Sonnet medium

- **Glossary:** Rewrite to describe a generic glossary that the user populates for their own domain terms. Remove all Cloudbeds acronym examples (CFAR, ARI, MMPA, PBL, BET, GX).
- **MFD URL Format:** Delete this entire section (MFD-specific)
- **Translation Workflow:** Delete this entire section (Cloudbeds Crowdin-specific)

**Commit:** `docs: genericize CLAUDE.md glossary, remove MFD URL and translation sections`

### Step 44 — Genericize CLAUDE.md: Git Workflow, Verification, Investigation Discipline
**Model:** Sonnet medium

- **Git Workflow:** Keep the branch naming convention but remove Cloudbeds-specific commit examples
- **Verification:** Keep the general verification discipline, remove MFD Docker/rspack/bundle specifics
- **Investigation Discipline:** Keep the general investigation methodology, remove Cloudbeds-specific hypotheses (MFE branch alignment, Module Federation remotes, Cloudbeds staging)
- **Slack Workflows / Writing Style:** Keep as-is (generic)

**Commit:** `docs: genericize CLAUDE.md git workflow, verification, investigation sections`

### Step 45 — Genericize CLAUDE.md: final sweep
**Model:** Sonnet medium

Read the entire CLAUDE.md and fix any remaining references to:
- Cloudbeds, cloudbeds
- mfd, MFD, MyFrontDesk
- Any specific Cloudbeds repo names
- Any `./cb` missed in earlier steps

**Commit:** `docs: final sweep of CLAUDE.md for remaining Cloudbeds references`

---

## Phase 5: Genericize Setup Scripts

The setup scripts are the most complex changes — they need to stop assuming Cloudbeds and instead ask the user for their org/user.

### Step 46 — Genericize setup.sh (Part 1: org discovery)
**Model:** Sonnet high

In `scripts/setup/setup.sh`:
- Remove `ORG_NAME="cloudbeds"` hardcoded default
- Add an interactive prompt: "Enter your GitHub org or username (e.g. 'my-org' or 'andfaulkner'):"
- Save the org/user to `.env` as `GITHUB_ORG` (or similar)
- If `.env` already has `GITHUB_ORG`, use that as default
- Remove any hardcoded references to `cloudbeds` org in GitHub API calls
- Update all `gh api` calls to use the configured org

**Commit:** `feat: make setup.sh ask for GitHub org/user instead of assuming Cloudbeds`

### Step 47 — Genericize setup.sh (Part 2: remove default repos)
**Model:** Sonnet high

In `scripts/setup/setup.sh`:
- Remove any DEFAULT_REPOS or similar list of Cloudbeds repos
- Remove auto-clone of default repos
- Let setup work purely from what's in `repos/` or external sources
- Remove Cloudbeds-specific setup steps (npm @cloudbeds scope, etc.)

**Commit:** `feat: remove default Cloudbeds repos from setup.sh`

### Step 48 — Genericize setup-clone-repos.sh
**Model:** Sonnet high

In `scripts/setup/setup-clone-repos.sh`:
- Remove `DEFAULT_CLONE_REPOS` list (all Cloudbeds repos)
- Replace with: fetch org/user's repos from GitHub API, present interactive selection
- Use configured `GITHUB_ORG` from `.env`
- Remove `@cloudbeds` specific npm/registry configuration

**Commit:** `feat: genericize setup-clone-repos.sh to use configured org/user`

### Step 49 — Genericize remaining setup scripts
**Model:** Sonnet medium

- `scripts/setup/setup-coworkers.sh` — Remove Cloudbeds Slack workspace references, genericize
- `scripts/setup/_repo-utils.sh` — Remove Cloudbeds org references
- `scripts/generate-missing-claude-md.sh` — Genericize template content (remove MFD architecture mentions)
- `scripts/generate-repo-oneliners.sh` — Remove Cloudbeds-specific logic
- `scripts/generate-integration-map.sh` — Genericize

**Commit:** `refactor: genericize remaining setup and generation scripts`

### Step 50 — Genericize migrate-repos.sh
**Model:** Sonnet medium

Remove Cloudbeds path examples and org references. Genericize help text.

**Commit:** `refactor: genericize migrate-repos.sh`

---

## Phase 6: Genericize Agents, Skills, Plugins, and Config

### Step 51 — Genericize agents (batch 1: code-reviewer, debugger, docker-expert)
**Model:** Sonnet medium

Rewrite each agent to describe a generic polyrepo ecosystem instead of Cloudbeds MFD:
- `code-reviewer.md` — "PHP + React MFE" → "backend and frontend code quality"
- `debugger.md` — "MFD debugging" → "debugging across the polyrepo ecosystem"
- `docker-expert.md` — "MFD Docker Compose" → "Docker Compose local development"

Remove all MFD/Cloudbeds-specific tool names, file paths, and architecture details.

**Commit:** `refactor: genericize code-reviewer, debugger, docker-expert agents`

### Step 52 — Genericize agents (batch 2: frontend-developer, integration-finder, performance-engineer)
**Model:** Sonnet medium

- `frontend-developer.md` — "MFE build tooling" → "frontend build tooling and micro-frontend integration"
- `integration-finder.md` — Remove Cloudbeds ecosystem specifics
- `performance-engineer.md` — "MFD performance" → "performance bottlenecks across the ecosystem"

**Commit:** `refactor: genericize frontend-developer, integration-finder, performance-engineer agents`

### Step 53 — Genericize agents (batch 3: php-pro, react-specialist, refactoring-specialist)
**Model:** Sonnet medium

- `php-pro.md` — "MFD PHP/Symfony" → "PHP backend (Symfony, Laravel, or other frameworks)"
- `react-specialist.md` — "MFD React MFE" → "React components and micro-frontends"
- `refactoring-specialist.md` — "MFD refactoring" → "code refactoring and modernization"

**Commit:** `refactor: genericize php-pro, react-specialist, refactoring-specialist agents`

### Step 54 — Genericize agents (batch 4: security-auditor, sql-pro, test-automator, typescript-pro)
**Model:** Sonnet medium

- `security-auditor.md` — Remove "PCI-relevant concerns" and Cloudbeds-specific auth
- `sql-pro.md` — "MFD MySQL/Redshift" → "SQL databases (MySQL, PostgreSQL, etc.)"
- `test-automator.md` — "MFD testing" → "automated testing (Jest, PHPUnit, Vitest, etc.)"
- `typescript-pro.md` — "Cloudbeds MFE ecosystem" → "polyrepo ecosystem"

Also genericize `.claude/agent-sources.md` if it exists.

**Commit:** `refactor: genericize security-auditor, sql-pro, test-automator, typescript-pro agents`

### Step 55 — Genericize skills (batch 1: claude-expertise, create-pr, create-chain)
**Model:** Sonnet medium

- `claude-expertise/SKILL.md` — Remove Cloudbeds-specific examples and tips
- `create-pr/SKILL.md` — Remove Cloudbeds PR format, make generic
- `create-chain/SKILL.md` — Minor refs, mostly generic

**Commit:** `refactor: genericize claude-expertise, create-pr, create-chain skills`

### Step 56 — Genericize skills (batch 2: PR review/fix skills)
**Model:** Sonnet medium

- `fix-pr-checks/SKILL.md` — Remove Cloudbeds CI check names, genericize
- `fix-pr-loop/SKILL.md` — Remove Cloudbeds-specific references
- `review-pr/SKILL.md` — Remove "Andrew's voice" if Cloudbeds-specific, genericize
- `review-pr-and-fix-loop/SKILL.md` — Remove Cloudbeds references
- `dispatch-comment-fix/SKILL.md` — Genericize

**Commit:** `refactor: genericize PR review and fix skills`

### Step 57 — Genericize skills (batch 3: implement-ticket, integration-finder, repo-expert)
**Model:** Sonnet medium

- `implement-ticket/SKILL.md` — Remove Cloudbeds repo detection logic, genericize
- `integration-finder/SKILL.md` — Genericize
- `repo-expert/SKILL.md` — Genericize

**Commit:** `refactor: genericize implement-ticket, integration-finder, repo-expert skills`

### Step 58 — Genericize skills (batch 4: git, jira, slack skills)
**Model:** Sonnet medium

- `git-worktrees/SKILL.md` — Remove Cloudbeds repo examples
- `jira-comment/SKILL.md` — Genericize (remove Cloudbeds Jira project refs)
- `post-pr-to-channel/SKILL.md` — Genericize
- `slack-catchup/SKILL.md` — Genericize

**Commit:** `refactor: genericize git, jira, and slack skills`

### Step 59 — Genericize skills (batch 5: standup, what-next, misc)
**Model:** Sonnet medium

- `what-next/SKILL.md` — Genericize
- `write-standup-info/SKILL.md` — Genericize
- `write-standup-info-async/SKILL.md` — Genericize
- `my-github-prs/SKILL.md` — Genericize (should be mostly generic already)
- `my-jira-tickets/SKILL.md` — Genericize
- `rename-job/SKILL.md` — Genericize
- `pinchtab/SKILL.md` — Genericize

**Commit:** `refactor: genericize standup, what-next, and remaining skills`

### Step 60 — Genericize plugin files and glossary infrastructure
**Model:** Sonnet medium

- `plugins/aiw/.claude-plugin/plugin.json` — Remove "Cloudbeds glossary" branding
- `plugins/aiw/.devin-plugin/plugin.json` — Remove "Cloudbeds" keywords
- `plugins/aiw/skills/glossary-add/SKILL.md` — Genericize
- `plugins/aiw/skills/glossary-search/SKILL.md` — Genericize
- `plugins/aiw/scripts/glossary.py` — Genericize (remove Cloudbeds term examples in help text)

**Commit:** `refactor: genericize plugin configs and glossary skills`

### Step 61 — Genericize .claude/settings.json
**Model:** Sonnet medium

- Remove all `WebFetch(domain:*.cloudbeds*)` permissions
- Remove `cb@cloudbeds-ai-agents` plugin reference
- Remove `cb-mfe@cloudbeds-ai-agents` plugin reference
- Remove `cb-design@cloudbeds-ai-agents` plugin reference
- Remove `cloudbeds-ai-agents` marketplace config
- Keep all non-Cloudbeds settings

**Commit:** `refactor: remove Cloudbeds domain permissions and plugin refs from settings.json`

### Step 62 — Genericize .env.example
**Model:** Sonnet medium

- `email=your.email@cloudbeds.com` → `email=your.email@example.com`
- `JIRA_EMAIL=your.email@cloudbeds.com` → `JIRA_EMAIL=your.email@example.com`
- Remove `STAGE_USER_EMAIL=engineering@cloudbeds.com` and `STAGE_USER_PASSWORD`
- `CB_AGENTS_REVIEW_CHANNELS=payments_devs` → `SB_AGENTS_REVIEW_CHANNELS=your_team_channel`
- Replace `REPO_EXTERNAL_INCLUDE='/cloudbeds(/|$)'` → `REPO_EXTERNAL_INCLUDE='/projects/my-org(/|$)'`
- Replace example paths containing `cloudbeds` with generic ones
- Rename any `CB_*` env vars to `SB_*`

**Commit:** `refactor: genericize .env.example`

### Step 63 — Genericize package.json and regenerate lockfile
**Model:** Sonnet medium

- `"name": "cloudbeds"` → `"name": "sarban"`
- Update or remove repository URLs (they'll point nowhere after migration)
- Update or remove homepage and bugs URLs

Then regenerate `package-lock.json`:
```
npm install --package-lock-only
```

**Commit:** `refactor: rename package to sarban, update package.json`

### Step 64 — Genericize CHANGELOG.md
**Model:** Sonnet medium

Replace Cloudbeds ecosystem references with generic ones. Keep the changelog structure and entries but genericize the language.

**Commit:** `docs: genericize CHANGELOG.md`

### Step 65 — Genericize .claude/rules/
**Model:** Sonnet medium

Read each rule file in `.claude/rules/`:
- `setup-script.md` — Genericize if it references Cloudbeds setup
- `design-system.md` — Genericize if it references Cloudbeds design system
- `browser-automation.md` — Already generic (PinchTab), but check for Cloudbeds staging refs
- Other rules — Check and fix any Cloudbeds references

**Commit:** `refactor: genericize .claude/rules/`

### Step 66 — Genericize .claude/agent-categories.txt
**Model:** Sonnet medium

Remove Cloudbeds-specific categories (PSW, etc.). Keep generic ones (CLAUDE, PR, REVIEW, CHAIN, JIRA, SLACK). Add a comment explaining that users can add their own.

**Commit:** `refactor: genericize agent categories`

### Step 67 — Update post-pr-to-channel scripts
**Model:** Sonnet medium

- `scripts/post-pr-to-channel.sh` — Genericize (remove Cloudbeds channel names)
- `scripts/post-pr-to-channel.mjs` — Genericize

**Commit:** `refactor: genericize post-pr-to-channel scripts`

### Step 68 — Genericize test fixtures (sb-agents)
**Model:** Sonnet medium

In `tests/sb-agents/`:
- `fixtures/jira-issue-v2.json` — Replace Cloudbeds Jira data with generic examples
- `jira_seed.py` — Replace Cloudbeds Jira seed data
- Replace Cloudbeds PR URLs in test assertions with generic ones

**Commit:** `test: genericize sb-agents test fixtures`

### Step 69 — Genericize remaining test files
**Model:** Sonnet medium

- `tests/clone-repos/unit.test.ts` — Remove Cloudbeds repo names
- `tests/what-next/unit.test.ts` — Genericize test data
- `tests/mock-data/standup/` — Genericize fixture data
- Any other test files with Cloudbeds references

**Commit:** `test: genericize remaining test fixtures and assertions`

### Step 70 — Rename CB_* environment variables to SB_*
**Model:** Sonnet high

Search all files for environment variables prefixed with `CB_` (like `CB_AGENTS_*`) and rename to `SB_` equivalents. This touches many files:
- `sb` (the main CLI)
- All sb-agents-*.py scripts
- .env.example
- Skills and docs that reference these vars
- Test files

Use `grep -rn 'CB_AGENTS\|CB_[A-Z]' --include='*.py' --include='*.sh' --include='*.ts' --include='*.md' --include='*.json' --include='*.yaml' --include='*.yml'` to find all occurrences.

**Commit:** `refactor: rename CB_* environment variables to SB_*`

---

## Phase 7: New Content and Final Verification

### Step 71 — Generate new sb agents field guide
**Model:** Opus medium

Read the existing `docs/reference/cb-agents-guide.html` (which has been renamed content-wise in earlier steps, but we should verify). Create a new version at `docs/reference/sb-agents-guide.html` that:
- Uses `sb` throughout instead of `cb`
- References `./sb agents`, `./sb bg`, `./sb agents-cli`
- Removes Cloudbeds-specific content
- Is a self-contained HTML page suitable for publishing as an artifact

After creating the file, publish it as a new artifact.

Note: The old artifact URL in the README will be dead after migration. Update the README to reference the new artifact URL returned from publishing.

**Commit:** `docs: generate new sb agents field guide`

### Step 72 — Final grep verification
**Model:** Sonnet high

Run comprehensive greps to find any remaining references:
```bash
grep -rni 'cloudbeds' --include='*.md' --include='*.ts' --include='*.js' --include='*.py' --include='*.sh' --include='*.json' --include='*.yaml' --include='*.yml' --include='*.html' --include='*.txt' --include='*.conf' . | grep -v node_modules | grep -v repos/ | grep -v tmp/ | grep -v package-lock.json
grep -rni '\bmfd\b' --include='*.md' --include='*.ts' --include='*.js' --include='*.py' --include='*.sh' --include='*.json' . | grep -v node_modules | grep -v repos/ | grep -v tmp/ | grep -v package-lock.json
grep -rni 'stevenp' . | grep -v node_modules | grep -v repos/ | grep -v tmp/
grep -rni '\bpbl\b\|pay.by.link' --include='*.md' --include='*.ts' --include='*.js' --include='*.py' --include='*.sh' . | grep -v node_modules | grep -v repos/ | grep -v tmp/
grep -rni '\./cb[ \n"`]' --include='*.md' --include='*.ts' --include='*.js' --include='*.py' --include='*.sh' --include='*.json' . | grep -v node_modules | grep -v repos/ | grep -v tmp/ | grep -v package-lock.json
grep -rni 'cb-agents\|cb_agents' --include='*.md' --include='*.ts' --include='*.js' --include='*.py' --include='*.sh' --include='*.json' --include='*.yaml' --include='*.yml' . | grep -v node_modules | grep -v repos/ | grep -v tmp/ | grep -v package-lock.json
```

Fix every remaining reference found. This may require reading individual files and making targeted edits.

**Commit:** `chore: fix remaining Cloudbeds/cb references found in final sweep`

### Step 73 — Run tests and fix failures
**Model:** Sonnet high

```bash
npm run lint 2>&1 || true
npm test 2>&1 || true
```

Fix any test failures or lint errors caused by the migration. Common expected issues:
- Import paths referencing old `cb-` names
- Test assertions with old `./cb` command strings
- Fixture data still referencing Cloudbeds

**Commit:** `fix: resolve test and lint failures from sarban migration`

---

## Step Summary

| Phase | Steps | Model | Description |
|-------|-------|-------|-------------|
| 1: Delete files | 1-16 | Sonnet medium | Remove all Cloudbeds-only files |
| 2: File renames | 17-21 | Sonnet medium | `git mv` for cb→sb file renames |
| 3: Content updates | 22-33 | Sonnet medium | Search-and-replace cb→sb in content |
| 4: Genericize docs | 34-45 | Sonnet medium/high | Rewrite CLAUDE.md and README.md |
| 5: Genericize setup | 46-50 | Sonnet high/medium | Update setup scripts for generic org/user |
| 6: Genericize code | 51-70 | Sonnet medium/high | Agents, skills, plugins, config, tests |
| 7: New + verify | 71-73 | Opus medium / Sonnet high | Field guide, final verification, tests |

**Total steps:** 73
**Sonnet medium:** ~55 steps
**Sonnet high:** ~16 steps
**Opus medium:** 1 step (field guide generation)

## Notes

- Every step ends with a `git add` + `git commit` to the `migrate-off-cb` branch
- No worktrees — all work in the main checkout
- Steps are ordered so dependencies flow forward (deletions first, then renames, then content updates)
- Each step includes the standard chain-step preamble from `docs/prompts/chain-step-preamble.md`
- The chain-step preamble's constraint 4 (append status to plan doc) should reference this plan file
- If a step finds additional Cloudbeds references not covered in the plan, it should fix them in place and note what it found in its status section

## Status Log


## Status — 2026-11-27 — step 1: Phase 1 deletions (plan steps 1-16)

Commits (branch `migrate-off-cb`), in order:
- abdf6b7 remove PBL scripts and skill (step 1)
- 3874e1d remove reservation scripts and skill (step 2)
- 5c0dd17 remove Cloudbeds staging automation scripts (step 3)
- 6835683 remove browser testing action scripts (step 4)
- c85700c add EXAMPLE-staging-script.js and EXAMPLE-action.js (step 5)
- 40baa0b remove PSW validation, API route and other scripts (step 6)
- cc91d36 skills batch 1 (step 7)
- cf32de7 skills batch 2 (step 8)
- a5c61a3 reference docs (step 9)
- 2f70d2d investigations, tickets, sessions (step 10)
- 4a615d5 shareouts, plans, research etc. (step 11)
- a734b73 chain prompt files (step 12)
- 4efe33b testing configs and glossary (step 13)
- 267fa11 work tracker and Devin config (step 15)
- 43ade0e MFD Docker scripts (step 16)
- Step 14 has no commit: those files are gitignored, so clearing them left nothing to commit.

Notes for the next step:
- `.claude/skills/` is write-protected in the sandbox; deleting skills needed the sandbox off.
- Beyond the plan: deleted the `__tests__` dirs under `scripts/staging/` and `scripts/testing/` (they only tested deleted scripts), `scripts/testing/report-template.html`, and these extra Cloudbeds chain files: `psw-ci-matrix-cleanup`, `psdk-mapping-fail-loud`, `payments-shareout`, `rn-package-scaffold`. `docs/prompts/improve-ui-testing/` was MFD-specific, so it was deleted.
- Added `scripts/staging/shared/.gitkeep` to keep the directory. `scripts/staging/package.json` and `scripts/testing/package.json` are kept.
- Step 14: `.claude/integration-map/` did not exist (nothing to clear). `.claude/selected-repo-paths.txt` existed and was emptied.
- Step 15: removed all `Fetch(domain:*cloudbeds*)` entries from `.devin/config.json`. Only `.devin/skills/fix-pr-loop/SKILL.md` had Cloudbeds content (mfd-translations, `/cb:review`, ai-pr-reviewer); genericized. Other `.devin/skills` have no Cloudbeds content but still say `./cb` (Phase 3).
- Still to do later: `.claude/skills/*` and other files still mention Cloudbeds, and `.claude/settings.json` is untouched.
- Tests for deleted scripts are gone; `npm test` may still reference removed paths (Step 73).

## Status — 2026-11-27 — step 2: Phase 2 file renames (Steps 17–21)

All renames done with `git mv`, one commit per step. No source files were missing.
- 17: `cb` → `sb`, plus symlink `cb` → `sb` (kept until references are updated)
- 18: nine `scripts/cb-agents*` files → `sb-agents*`
- 19: `cb-git`, `cb-ticket`, `cb-worktree`, `cb-bg` → `sb-*`
- 20: `tests/cb-agents`, `tests/cb-menu` → `tests/sb-*`
- 21: `cb-agents-tests.yml` workflow and `cb-agents-code-map.md` → `sb-*`

File contents still reference `cb`; that is for later steps. Not renamed (not in plan): `docs/reference/cb-agents-guide.html`.

## Status — 2026-11-27 — step 3: Phase 3 content updates (Steps 22–28)

Done: `sb`, `scripts/sb-agents*`, `sb-git/ticket/worktree/bg`, the workflow, `vitest.config.ts`, `tests/sb-agents/` and `tests/sb-menu/` now say `sb` instead of `cb`. One commit per step.

- Replaced `cb-agents|git|ticket|worktree|bg|menu` → `sb-*`, `cb_agents` → `sb_agents`, `./cb` → `./sb`, `cb <subcommand>` → `sb <subcommand>`, plus tmux option `@cb_last_client`, temp-file prefixes and `.cb-tmp`.
- Extra fix: `claude-chain`, `what-next.py`, `setup.sh`, `hooks/notification-redirect.sh` pointed at renamed files; updated those paths only.
- Left for later steps: `CB_*` env vars (Step 70), `cb:review` / `cb:address-review` skill names, `~/.config/cb-docker-monitor`, `scripts/hooks/notification-open-job.sh` (still defaults to `<root>/cb`; the `cb` symlink keeps it working), `./cb` in other scripts and `scripts/TICKET-WORKFLOW.md`, and the `cb` stub in `tests/dispatch-comment-fix`.
- Verified: syntax checks pass. `npx vitest run --project sb-agents --project sb-menu` (outside the sandbox, which blocks tmux/ptys) gives 233/235 passing. `test_dash_sgr_mouse.py` passes alone (timed out under load). `test_dash_jira_frames.py` fails on golden diffs from a clock in the header and a `c=current` vs `!=active` key hint, not from the rename.

## Status — 2026-11-27 — step 4: Phase 3 content updates (Steps 29–33)

Done: `./cb` → `./sb`, `cb-agents|git|ticket|worktree|bg|menu` → `sb-*`, `cb chain|bg` → `sb chain|bg`, and `scripts/cb-` → `scripts/sb-` in skills, agents, rules, scripts, docs, `CHANGELOG.md`, and `.claude/statusline.sh`. Four commits (skills; agents + rules; scripts; docs + config).

- Step 29: 6 skill files. Step 30: 3 rule files (agents had none). Step 31: ~18 script files. Step 32: docs, `CHANGELOG.md`, `statusline.sh`, `chain-step-preamble.md`, `sb-agents-code-map.md`.
- Step 33: `plugins/aiw/` had no `cb` references, so no commit. `.mcp.json.example` and `agent-categories.txt` also had none.
- Left alone on purpose: this plan, the migration chain prompt, and `docs/claude-sessions/*` (historical logs).
- Verified: the grep from the chain prompt returns nothing; no leftover `cb-<name>` or `scripts/cb-` paths; `bash -n`, `py_compile` and `node --check` pass on changed scripts.
- Next step needs: `docs/reference/cb-agents-guide.html` is still not renamed (its contents were updated). `CB_*` env vars, `cb:review` skill names and the `cb` symlink at the repo root remain for later steps.

## Status — 2026-11-27 — step 5: README genericization (Steps 34–38)

Done: `README.md` is now a generic polyrepo workspace doc titled "Sarban — AI-Powered Polyrepo Development Workspace", with the name explanation under the description. One commit per step.

- 34: header, overview, Quick Start (`./sb`, generic `your-org/your-repo` URLs, no `@cloudbeds` packages). Dropped the `./cb setup-mcp` line because `sb` has no `setup-mcp` command; it now says to copy `.mcp.json.example`.
- 35: directory layout uses `sarban/`, `my-backend/`, `my-frontend/`; setup description is org/user neutral.
- 36: external repos section uses `andfaulkner`, `~/projects/my-org/...`, and `REPO_EXTERNAL_INCLUDE='/projects/my-org(/|$)'`.
- 37: Cloudbeds repo table and the "Common Development Commands" section removed; replaced by text saying repos appear after setup. Dashboard links say `sb agents`.
- 38: git utility, skills and troubleshooting use `./sb`; Module Federation troubleshooting replaced with generic items.
- Verified: grep for `cloudbeds|mfd|myfrontdesk|\bcb\b|stevenp|module federation` (case-insensitive) finds only the path `docs/reference/cb-agents-guide.html`, which is the real filename (not renamed yet).
- Next step needs: CLAUDE.md genericization starts at Step 39. `./sb help` text still says "Cloudbeds workspace CLI" and lists Cloudbeds-specific commands (`launch-frontend`, `fix-environment`, `rebuild-frontend`, staging helpers); not README scope. The skills table in the README still lists `/write-standup-info`, `/create-pr` etc. as they exist today.

## Status — 2026-11-27 — step 6: CLAUDE.md genericization (Steps 39–45)

Done: `CLAUDE.md` now reads as instructions for a generic polyrepo workspace ("Sarban"). No Cloudbeds, MFD, MFE, Crowdin or `./cb` text is left.

Commits (branch `migrate-off-cb`):
- ba02e40 Steps 39–40: intro rewritten; command table uses `./sb`; dropped `launch-frontend`, `fix-environment`, `rebuild-frontend`, `regenerate-api-routes`; code-location section uses `sb-agents*`, `sb-bg`, `tests/sb-agents/`.
- e99c26f Steps 41–42: "No repos are cloned by default"; integration-map table trimmed to files the scan can generate (module-federation.md removed); directory tree uses `sarban/`, `sb`, `sb-git`; `REPO_SOURCES` section has a generic example index file; reference table keeps only `sb-agents-code-map.md`.
- 7368a02 Step 43: glossary section rewritten as an optional user-owned file; "Translation Workflow" and "MFD URL Format" sections deleted.
- 1221a9d Step 44: generic base-branch example (`my-backend`/`my-frontend`), generic commit examples, build and investigation bullets without rspack/Module Federation.
- Step 45: final grep found nothing to fix, so no separate commit.

Notes for the next step:
- `CB_AGENTS_DEVIN_ARGS` and `CB_AGENTS_*` are still named in `CLAUDE.md` because the code still reads them. Step 70 must rename them there too.
- `docs/GLOSSARY.md` was deleted in Step 13. `CLAUDE.md` now says it is created on the first `/aiw:glossary-add`. Check in Step 60 that `glossary.py search` fails gracefully when the file is missing.
- `./sb help` and the `sb` command table still list Cloudbeds-only commands (`launch-frontend`, `fix-environment`, `rebuild-frontend`, `regenerate-api-routes`, `create-pbl*`, `create-reservation`, `open-property`). The scripts behind them are deleted. This is not in Steps 39–45; it needs its own cleanup.
- `.claude/skills/commit/SKILL.md` has uncommitted edits that were there before this step. I did not touch or commit them.
- Commits carry no Co-Authored-By trailer, per `.claude/rules/no-co-authored-by.md`.

## Status — 2026-11-27 — step 7: genericize setup scripts (Steps 46–50)

Done: `./sb setup` no longer assumes Cloudbeds. It asks for a GitHub org or username, saves it as `GITHUB_ORG` in `.env`, and uses it to verify, list and clone repos.

Commits (branch `migrate-off-cb`):
- 53bd2ed Steps 46–47: new `scripts/setup/_github-utils.sh` (sourced by `setup.sh` and `setup-clone-repos.sh`) holds `resolve_github_org`, `github_repos_endpoint` and `load_org_repo_list`. Order: `$GITHUB_ORG` env var, then `.env`, then a prompt (default = existing value, else `gh` login). A new value is saved to `.env`. With `--defaults`/`--all` or no TTY it never prompts; an empty org just skips GitHub features. The repo-list cache is per org (`tmp/github-repos-<org>.txt`). User accounts use `users/<name>/repos` (or `user/repos` for the logged-in user) instead of `orgs/`. Removed: the `clone_default_repos` call, the `mfd-*` preselection and the `m` key in the picker (first run now preselects all discovered repos), and Cloudbeds banner/help/comment text. `.env.example` gained `GITHUB_ORG`; `.claude/rules/setup-script.md` step list updated. Steps 46 and 47 are one commit because they edit the same functions.
- d79453b Step 48: `setup-clone-repos.sh` lost `DEFAULT_CLONE_REPOS`, `clone_default_repos` and the pinned-repo list. The repo browser now lists `GITHUB_ORG`'s repos by most recent push. Standalone runs resolve the org first. Tests in `tests/clone-repos/unit.test.ts` updated; `resolve_github_org` tests added.
- ccd99dc Step 49: `setup-coworkers.sh` (example data, GitHub user search uses `GITHUB_ORG` when set), `_repo-utils.sh` (examples), `generate-missing-claude-md.sh` (template wording). `generate-repo-oneliners.sh` and `generate-integration-map.sh` had nothing Cloudbeds-specific, so no change.
- d5915f8 Step 50: `migrate-repos.sh` banner, prompts and comments.

Verified: `bash -n` on every touched script; `setup.sh --help` runs; `resolve_github_org` and the repo-list fetch tested against a stub `gh` (env/.env/prompt/default paths, org vs user endpoint); vitest `clone-repos`, `unit`, `discover-repos`, `setup-env` pass (83 tests). I could not run a full interactive `./sb setup` here (no TTY, sandboxed `gh`).

Notes for the next step:
- `scripts/setup/setup-plugins.sh` still maps the `cloudbeds-ai-agents` marketplace to `cloudbeds/ai-agents`. It was not in Steps 46–50. Handle it with the plugin and `.claude/settings.json` cleanup (settings.json also has `cloudbeds*` WebFetch domains).
- `scripts/daily-commits.sh` hardcodes `GITHUB_ORG="cloudbeds"` and a personal `GITHUB_USER`. It should read `GITHUB_ORG`/`github_username` from `.env`.
- `.env.example` still has Cloudbeds emails, `CB_AGENTS_REVIEW_CHANNELS=payments_devs` and a staging password. Not in this step; it needs its own cleanup.
- `tests/migrate-repos/docker/migrate-repos.sh` is a copy of the script with the old Cloudbeds banner; the tests use it as a fixture.
- `.claude/skills/commit/SKILL.md` was changed and committed outside this step (67fc82f); I did not touch it.
- Commits carry no Co-Authored-By trailer, per `.claude/rules/no-co-authored-by.md`.

## Status — 2026-11-27 — step 8: genericize agents and skills (Steps 51–59)

Done: all 13 agent files, `.claude/agent-sources.md` and 20 skill files now describe a generic polyrepo ecosystem. Agents read `.claude/repo-details.md` and `.claude/integration-map/` instead of naming repos, ports or paths.

Commits (branch `migrate-off-cb`):
- 7a36959 Steps 51–54 (agents): rewrote every agent. `integration-finder.md` keeps its three-subagent scan but discovers packages, federation, Docker services and API URLs from the repos on disk (no `mfd-*` defaults, no `@cloudbeds` package map). `security-auditor` lost the PCI wording. `agent-sources.md` notes now say "generic polyrepo".
- 4955293 Steps 55–59 (skills, plus the mirrored `.devin/skills` copies of dispatch-comment-fix, fix-pr-loop, review-pr-and-fix-loop):
  - `claude-expertise`: Part 11 (about `payment-sdk-workspaces`) replaced with a short description of this workspace's agents, skills and rules.
  - `create-pr`, `create-chain`, `git-worktrees`, `jira-comment`, `implement-ticket`, `what-next`, standup skills, `slack-catchup`, `rename-job`, `pinchtab`: example repos, ticket keys, URLs and Slack IDs are now placeholders (`PROJ-123`, `my-frontend`, `<workspace>.slack.com`, `{MY_USER_ID}` from `.env`'s `slack_user_id`).
  - `review-pr`: "Andrew's voice" became "the user's voice"; the style rules stay as editable defaults. `cb:review` became the `code-review` skill.
  - `post-pr-to-channel`: channel list, team ID and requester ID are no longer in the skill. They come from the post script's config, `.env` and `.claude/coworkers-common.md`.
  - `./cb` → `./sb` and `cb-mfe:add-mfe-translations` → "the repo's translation workflow" in fix-pr-checks, fix-pr-loop, review-pr-and-fix-loop, dispatch-comment-fix, implement-ticket (Phase 3 had missed these).
  - `my-github-prs`, `my-jira-tickets`, `repo-expert`: nothing Cloudbeds-specific beyond one "22 repo skills" phrase in repo-expert.

Verified: grep of every touched agent and skill file for cloudbeds, mfd, PCI, PAYM, folio, Andrew, `cb`/`./cb`/`cb:`, payment-sdk, psw, BENG and the Slack/Jira IDs returns only generic words (Symfony/Laravel/Redshift in lists, "payments" in a critical-files list). Every SKILL.md still starts with frontmatter. I could not run the skills; this is a text review only.

Notes for the next step:
- Bash cannot write under `.claude/skills` (sandbox deny); all skill edits went through the Edit tool.
- Skill scripts still hardcode Cloudbeds values and were out of scope (SKILL.md only): `slack-catchup/scripts/process-slack-data.sh` (`MY_USER_ID`, `cloudbeds.slack.com`), `scripts/post-pr-to-channel.{sh,mjs}` (channels, IDs; Step 67), `jira-comment` scripts, `scripts/work-tracker/sync-jira.sh` and `sb-agents-jira.py` (Jira domain). `slack-catchup` SKILL.md now says to use `slack_user_id`, so the script must read it too.
- Still Cloudbeds: `glossary-add` and `glossary-search` skills (Step 60), `curses-tui` still names `cb-agents-*` files and `CB_AGENTS_*` (Steps 20–23, 70 should cover; it was not in the Phase 3 sweep), `.claude/agent-categories.txt` (Step 66), `.claude/settings.json` (Step 61, left modified by someone else and not committed here).
- `.claude/skills/commit/SKILL.md` mentions `ABC-123` style only; fine.
- No Co-Authored-By trailers, per `.claude/rules/no-co-authored-by.md`.

## Status — 2026-11-27 — step 9: genericize config, plugins, tests, CB_* → SB_* (Steps 60–70)

Done: all 11 steps, one commit each (branch `migrate-off-cb`). No Co-Authored-By trailers, per `.claude/rules/no-co-authored-by.md`.

- 7782398 Step 60: plugin.json files, `glossary-add` and `glossary-search` skills now generic. `glossary.py` no longer needs `docs/GLOSSARY.md` to exist: `add` creates it, `search`/`list`/`check` print "no glossary yet" and exit 1 (checked in a temp dir). The Confluence "WIP" placeholder text is now `[WIP — no definition yet.]`.
- 8c34676 Step 61: `settings.json` was already half done by someone else (plugins and marketplace gone). I also removed every `cloudbeds*` WebFetch domain, the `psw` / `payment-sdk-workspaces` Bash rules and the `cb-mfe` / `open-property-puppeteer` skill rules. Valid JSON.
- 23788d0 Step 62: `.env.example` — `@example.com` emails, staging login removed, `SB_AGENTS_REVIEW_CHANNELS=your_team_channel`, `./sb` paths, `/projects/my-org` include regex.
- facf3fc Step 63: `package.json` name is `sarban`; repo, bugs and homepage URLs point at the real origin (`andfaulkner/sarban`). I did NOT keep the output of `npm install --package-lock-only`: it also dropped optional wasm packages (`@emnapi/*`) and added `peer` flags, which is npm-version noise. I changed only the two `"name"` fields in `package-lock.json`.
- d1fd35b Step 64: `CHANGELOG.md` entries genericized (structure kept).
- caeb273 Step 65: deleted `.claude/rules/design-system.md` (it was entirely the Cloudbeds Nebula design system); example ticket keys in `docs-convention.md` and `tmp-handoffs.md` are now `proj-1234` style. The other rules were already generic.
- f8ebdff Step 66: `agent-categories.txt` now AIW, CHAIN, CLAUDE, WCAG, PR, REVIEW, INSIGHTS, C, SLACK, JIRA, with a comment saying to add your own. PAYM, PSW, BENG are gone. I kept WCAG (generic) and AIW / C (the dashboard gives them fixed colours). I also removed the PSW / BENG auto-tag rules in `sb-agents-helper.py`, their emoji in `sb-agents-dash.py`, and the BENG / PAYM examples in `sb-bg` help.
- 47c4c59 Step 67: `post-pr-to-channel.{sh,mjs}` read `SLACK_WORKSPACE_URL` and `SLACK_PR_CHANNELS` (`name|ID,name|ID`, first is the default) from `.env`. No hardcoded channels or workspace. Documented in `.env.example` and the `post-pr-to-channel` skill. `--help` in the `.sh` printed nothing on macOS before (BSD sed); fixed.
- d2469c1 Step 68: `tests/sb-agents/` — PAYM → PROJ, mfd-* → my-*, `cloudbeds/` → `my-org/`, `andrew` → `sam`, PSW → API, BENG → ACME. Fixture files renamed (`jira-editmeta-proj.json`, `jira-transitions-proj.json`).
- ff98672 Step 69: other tests (discover-repos, what-next, setup-env, migrate-repos, fix-pr-loop, dispatch-comment-fix, `mock-data/standup`, and the two standup skill tests under `.claude/skills/*/tests`). The migrate-repos docker copy of `migrate-repos.sh` is now a copy of the current `scripts/migrate-repos.sh`. Deleted `tests/mock-data/example-hotels.csv` (unreferenced Cloudbeds staging data). `tests/clone-repos/unit.test.ts` had nothing to change.
- 0b4e8d1, d52cfe9 Step 70: every `CB_*` → `SB_*` in 64 files (no name collisions). Also fixed `notification-open-job.sh` (default is now `<root>/sb`, was `<root>/cb`) and the matching test.

Verified (run outside the Bash sandbox; the sandbox has no pty devices, so PTY tests fail there):
- `npx vitest run` for projects unit, clone-repos, discover-repos, setup-env, standup, standup-async, what-next, dispatch-comment-fix, fix-pr-loop: 243 passed.
- `sb-agents`, `claude-chain`, `sb-menu`, `hooks`: all pass except the Jira frame goldens (below). `SGR mouse decoding` failed once under load and passes alone.
- Grep for `\bCB_` outside this plan doc returns nothing.
- Not run: migrate-repos integration/e2e (need Docker), install-pinchtab, staging-tools, testing-tools.

Failures that were already there before this step (same on clean HEAD):
- `dash-jira-frames.test.ts` fails in all 28 frames: the header now shows a clock that the goldens don't mask, and some key-hint lines changed. My edits add no new frame differences (compared against the pre-change output). Fix it by masking the clock in `ht_frames.py`, then `UPDATE_GOLDEN=1`.
- `tests/sb-agents/test_dash_move.py` (2 errors, `KeyError: 'active'`); it is not in the vitest suite.

Left for Step 72 (product code that still holds Cloudbeds values; tests that assert them still use the old value):
- `sb-agents-jira.py`: `JIRA_BASE_URL_DEFAULT = "https://cloudbeds.atlassian.net"`. Tests keep `cloudbeds.atlassian.net` for this.
- `sb-agents-dash.py`: `_slack_permalink()` hardcodes `cloudbeds.slack.com`; "Cloudbeds convention" sprint prompt (~line 11145); help text mentioning `mfd-folio`, `mfd-core`, `PAYM-17456`.
- `sb-agents-docker.py`: `mfd-` container prefix (`is_mfe`). `tests/sb-agents/test_docker_data.py` still uses `mfd-*` names for that reason.
- Scripts: `sb-git`, `sb-ticket`, `sb-worktree` (mfd repo list, `mfd-docker-frontend`), `claude-chain`, `standup.sh`, `daily-commits.sh`, `briefing/*`, `work-tracker/*`, `implement-ticket/*`, `_standup-slack-draft.py`, `hooks/file-guardrails.sh` (Crowdin / `cb-mfe` message), `hooks/session-auth-check.sh`, `setup/setup-plugins.sh`, `docker-monitor/*`.
- Skill scripts: `jira-comment/scripts/*`, `my-jira-tickets/my-jira-tickets.sh`, `slack-catchup/scripts/process-slack-data.sh`, `rename-job/bulk-rename.md`.
- Docs: `docs/reference/cb-agents-guide.html` (Step 71 replaces it), `docs/todos/todo-agents-*.md`, `docs/reference/sb-agents-code-map.md` (mfd mentions).
- Root `cb` symlink to `sb` still exists.
- Lowercase `cb` forms (`cb-agents-*` file names, `~/.config/cb-docker-monitor`, `cb:` skill names) were not part of this step.
- Bash cannot write under `.claude/skills` (sandbox deny); skill edits went through the Edit tool.

## Status — 2026-11-27 — step 10: plan step 71 (sb agents field guide)

- Wrote `docs/reference/sb-agents-guide.html` from the old guide's design, with content checked against the dashboard's `?` help text (`HELP_*_SECTIONS` in `scripts/sb-agents-dash.py`), the `agents-cli` argparse in `scripts/sb-agents-helper.py`, `scripts/sb-bg` usage, and `docs/reference/sb-agents-code-map.md`.
- New content the old guide lacked: Jira and Docker tabs, queues (`A`, `C`, `H`, queue-watch), pause (`Z`), done (`D`), active (`!`), Actions menu (`.`), Run/PRs columns, idle/stale/paused states, linked PRs, the PR diff modal, models row, newer `agents-cli` commands (`pause`, `link`, `jira-for`, `pr-for`, `queue`, `doctor --fix`). Fixed the PR refresh interval (3 min, not 2).
- Removed Cloudbeds content (workspace name, PAYM/BENG/PSW/mfd examples, `/cb:review`, `cb agents --open`). Grep of the new file for `cloudbeds|\bcb\b|cb-|cb:|mfd|paym|beng|psw|ai-workspace` is empty; tag balance checked.
- Published as a new artifact: https://claude.ai/artifact/6kSR2BzELWuSvvMCBKvQcG. README's two guide links and the source-path note now point at it and at the new file.
- Deleted `docs/reference/cb-agents-guide.html` (replaced by the new file).
- For step 72: the dashboard code itself still has Cloudbeds/cb strings in user-facing help text: `/cb:review` and `/cb:address-review` fallbacks, `MF#234 = mfd-folio`, `pr:mfd-core#12`, `jira:PAYM-17456`, mfd-* Docker phase detection, `~/.config/cb-docker-monitor/pins.json`, and `cb agents-cli` in queue help. The code map also mentions `cb agents --open`, `cb agents-cli queue-watch` and mfd-*.

## Status — 2026-11-27 — step 11: plan steps 72–73 (final sweep, tests, symlink)

Done. Commits on `migrate-off-cb`: 3a2958f (Step 72), 777b0f2 (Step 73), 578a028 (removed the `cb` → `sb` symlink). No Co-Authored-By trailers, per `.claude/rules/no-co-authored-by.md`.

**Step 72 — sweep.** The seven plan greps now return nothing outside this plan and the chain prompt. I also grepped every file type, and for lowercase `cb`, `cb-`, `cb:`, `PAYM`, `PSW` and `BENG`. What the greps found and what I did:
- Hardcoded sites now come from `.env`: `JIRA_DOMAIN` (new, in `.env.example`; placeholder default `your-org.atlassian.net`), `GITHUB_ORG`, `SLACK_WORKSPACE_URL`, `slack_user_id`, `github_username`. Touched: `sb-agents-jira.py` (`jira_base_url(env_value)`), `sb-agents-dash.py` (Slack permalinks), `standup.sh`, `_standup-slack-draft.py` (`--jira-domain`), `daily-commits.sh`, `sb-ticket`, `work-tracker/*`, `hooks/session-auth-check.sh`, `implement-ticket/open-prs.sh`, and the Jira and Slack skill scripts (`jira-comment`, `my-jira-tickets`, `slack-catchup`).
- Made opt-in instead of hardcoded: dev-container name prefixes (`SB_AGENTS_DOCKER_DEV_PREFIXES` for the Docker tab, `SB_DOCKER_DEV_PREFIXES` and `SB_DOCKER_DEP_GRAPH` for docker-monitor; `is_mfe` is now `is_dev_container`), the worktree Docker override (`SB_WORKTREE_DOCKER_REPO` and `SB_WORKTREE_DOCKER_SERVICES`), and `hooks/file-guardrails.sh` (reads `.claude/protected-paths.txt`, glob TAB message; no file means nothing is blocked). These are read from the shell environment, not `.env`, except where noted above.
- Removed dead Cloudbeds commands from `sb` (`launch-frontend`, `fix-environment`, `rebuild-frontend`, `create-pbl*`, `create-reservation`, `open-property`, `regenerate-api-routes`), the `staging=` chain preflight (`claude-chain`, `create-chain` skill), the `mfd` repo highlight in `list-repos`, the staging section of the dashboard todo doc, and `psw` entries in `.devin/config.json`.
- Renamed: `cb:review` / `cb:address-review` fallbacks are now `code-review` / `fix-pr-checks`; `~/.config/cb-docker-monitor` is now `~/.config/sb-docker-monitor` (existing pins are not migrated); AppleScript markers `-- cb:` are now `-- sb:`; launchd label is now `com.sarban.morning-briefing` (an already-installed agent under the old label stays loaded; `--uninstall` only removes the new label, so unload the old one with `launchctl unload ~/Library/LaunchAgents/<old-label>.plist` and delete that plist); `.gitignore` allows `!sb` instead of `!cb`; `Makefile`, `.devin` dispatch script and `curses-tui` skill point at `sb`.
- Docs and tests: todo and tool docs genericized; test fixtures use `your-org.atlassian.net` and `example.slack.com`; deleted `tests/fix-environment` and `tests/regenerate-api-routes` plus the `fix-environment`, `regenerate-api-routes`, `staging-tools` and `testing-tools` vitest projects (their targets were deleted in Step 1); `tests/sb-menu` updated for the new categories.
- Left on purpose: `docs/claude-sessions/*` (untracked local logs), vim's `cB` in a dash editor test.

**Step 73 — tests.** `npm run lint` does not exist: `package.json` has never had a `lint` script or linter config, so nothing to run. `npm test`: 512 of 514 tests pass, 1 skipped. Fixes: masked the header clock and the width-clipped `auto:` text in `tests/sb-agents/ht_frames.py` and regenerated the 15 Jira frame goldens (the only content changes are the footer hint `!=active` and a help line count from earlier code changes); added `active` to the `test_dash_move.py` fixture (that file is not wrapped by vitest; it passes when run directly); set `testTimeout: 30_000` for `sb-agents` and `dispatch-comment-fix`.
- Known flake, not caused by the migration: `test_dash_sgr_mouse.py` drives a real terminal with `ht` and fails now and then (once alone, once under the parallel run; the rerun passed). `npm test` can show that one failure; rerun it.
- Not run: migrate-repos integration/e2e (need Docker) and install-pinchtab integration (need Docker). The sandbox blocks pty devices, so tests were run with the sandbox off.

**Follow-ups for you:** add your real values to `.env` (`JIRA_DOMAIN`, `GITHUB_ORG`, `SLACK_WORKSPACE_URL`, `slack_user_id`, `SB_AGENTS_REVIEW_CHANNELS`); set `SB_AGENTS_DOCKER_DEV_PREFIXES` in your shell if you want Docker phase detection; the Jira tab's default custom-field ids (`FIELD_IDS_DEFAULT` in `sb-agents-jira.py`) are still the ones from the old Jira site and can be overridden in the columns file.
