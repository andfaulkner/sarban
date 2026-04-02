# Potential Features, Scripts, and Utilities for the Cloudbeds Workspace

**Date:** 2026-04-02
**Status:** Proposal / Prioritized Backlog
**Context:** Comprehensive feature list for the `~/projects/cloudbeds/` meta-repo that orchestrates 20+ child git repos for the MFD ecosystem (PHP backend + React micro-frontends).

---

## What Already Exists

Before proposing new work, here is the inventory of current tooling:

| Tool | Location | Purpose |
|------|----------|---------|
| `setup-local-context.sh` | `.claude/` | Interactive repo selection, context generation, skill generation |
| `setup-mcp-config.sh` | `.claude/` | MCP server configuration from template |
| `statusline.sh` | `.claude/` | Terminal status bar (model, branch, context %, duration) |
| `cb-git` | `.claude/` | Multi-repo git utility (status, branches, changes, diff, pull, checkout, log, pr) |
| `commit` skill | `.claude/skills/commit/` | Quick git commit with auto-generated message |
| `create-pr` skill | `.claude/skills/create-pr/` | PR creation with auto-generated description |
| `write-standup-info` skill | `.claude/skills/` | Verbal standup generation from git history |
| `write-standup-info-async` skill | `.claude/skills/` | Async standup with Jira/PR/Slack links |
| `claude-expertise` skill | `.claude/skills/` | Claude Code configuration and best practices |
| 20 `repo-expert-*` skills | `.claude/skills/` | Per-repo architectural guidance |
| `enrich-ticket` (staged) | `docs/skills-to-install/` | Jira ticket enrichment |
| `git-worktrees-*` (staged) | `docs/skills-to-install/` | Worktree workflow guidance |
| `.env` / `.env.example` | root | Developer identity config |
| `.mcp.json.example` | root | MCP server config template |
| Chrome integration | MCP | Browser automation via claude-in-chrome |
| Atlassian MCP | MCP | Jira/Confluence read/write |
| Slack MCP | MCP | Channel reading, message sending |
| Unblocked MCP | MCP | Organizational context retrieval |

---

## Proposed Features and Scripts

### TIER 1: HIGH PRIORITY

These address daily workflow pain points or foundational gaps that other features depend on.

---

#### 1. Cross-Repo PR Coordinator (`cb-git pr-create`)

**One-line:** Create coordinated PRs across multiple repos from a single command.

**What it would do:** When a feature or fix touches multiple repos (e.g., mfd-common + mfd-folio + mfd-payments), this command creates branches, commits, and PRs across all affected repos in one flow. It links the PRs to each other in their descriptions (e.g., "Related PRs: mfd-common#456, mfd-folio#789") and optionally links them to a shared Jira ticket. This is the single most common multi-repo pain point -- coordinated changes across 2-6 repos with separate PRs that need to reference each other.

**Priority:** HIGH -- Multi-repo PR creation is a frequent manual process that is tedious and error-prone. Every coordinated feature change requires repeating the same steps across N repos.

**Effort:** MEDIUM -- Extends the existing `cb-git` script. Needs: branch creation, PR creation via `gh`, cross-linking logic, Jira ticket extraction from branch names.

**Dependencies:** `cb-git` (exists), `gh` CLI (exists).

---

#### 2. Environment Bootstrap Wizard (`configure-env.sh`)

**One-line:** Interactive wizard that populates `.env` from `.env.example` with prompted user input.

**What it would do:** Walks through each variable in `.env.example`, explains what it is used for, prompts for the value, validates format (e.g., email format, GitHub username existence via `gh api`), and writes the completed `.env`. Falls back to defaults where possible. This should be integrated into the `setup-local-context.sh` flow so first-time setup is a single command.

**Priority:** HIGH -- The `.env` file is required by standup skills and future features. Currently the user must manually copy and edit `.env.example`, which is an unnecessary friction point during initial setup.

**Effort:** SMALL -- Straightforward bash script. 4 fields to prompt for currently. Validation is optional polish.

**Dependencies:** `.env.example` (exists).

---

#### 3. Repo Cloning Helper (`clone-repos.sh`)

**One-line:** Clone selected Cloudbeds repos into `repos/` with proper GitHub org URLs.

**What it would do:** After `setup-local-context.sh` generates the selected repos list, this script clones any repos not yet present locally. It queries the Cloudbeds GitHub org for available repos (via `gh api`), presents them for selection (or uses the existing selected-repos.txt), and clones each into `repos/`. Handles SSH vs HTTPS URL preference, sets up the correct default branch, and runs `npm install` for frontend repos if requested. This is the missing piece between "I chose which repos I want" and "they are actually on my machine."

**Priority:** HIGH -- Currently a developer must manually `git clone` each repo into the right directory. With 20+ repos, this is a real onboarding bottleneck.

**Effort:** SMALL-MEDIUM -- Uses `gh repo list cloudbeds` and `git clone`. Needs URL format handling and optional post-clone hooks.

**Dependencies:** `gh` CLI (exists), `setup-local-context.sh` (exists).

---

#### 4. Setup Script Restructuring

**One-line:** Move setup scripts into `.claude/setup/` and create a thin `./setup` entry point at the repo root.

**What it would do:** Per the folder structure synthesis (investigation 09), consolidate setup scripts into `.claude/setup/` with clear separation: `bootstrap.sh` (orchestrator), `configure-repos.sh` (repo selection), `configure-mcp.sh` (MCP config), `configure-env.sh` (env wizard), `clone-repos.sh` (repo cloning). The top-level `./setup` script runs the full bootstrap flow. This makes the setup experience: clone repo, run `./setup`, done.

**Priority:** HIGH -- Foundation for all other setup improvements. The current setup scripts are scattered (`.claude/setup-local-context.sh`, `.claude/setup-mcp-config.sh`) and the entry point is non-obvious.

**Effort:** MEDIUM -- Primarily file moves and refactoring of the orchestration logic in `setup-local-context.sh`. That script is ~600 lines and does a lot; splitting it into focused modules improves maintainability.

**Dependencies:** Folder structure decision (investigation 09 -- settled), `configure-env.sh` (item 2), `clone-repos.sh` (item 3).

---

#### 5. Install Staged Skills (enrich-ticket, git-worktrees)

**One-line:** Move staged skills from `docs/skills-to-install/` into `.claude/skills/` with necessary generalizations.

**What it would do:** The `enrich-ticket` skill is ready to migrate (investigation 03 confirmed green light -- minimal changes needed). The two `git-worktrees-*` skills need light generalization. This task completes the skill migration that was planned in investigation 02.

**Priority:** HIGH -- These skills are already written and staged. Installing them is low effort and immediately adds value: `enrich-ticket` helps with every Jira ticket workflow, and `git-worktrees` enables parallel development.

**Effort:** SMALL -- For enrich-ticket, copy + update examples. For git-worktrees, copy + update hardcoded paths.

**Dependencies:** Migration assessment (investigation 02 -- complete).

---

#### 6. Dependency Health Check (`cb-check`)

**One-line:** Verify that all selected repos have correct Node.js, npm, Docker, and `gh` versions installed and configured.

**What it would do:** Scans the environment for required tools (Node 18+, npm with GitHub Package Registry configured for `@cloudbeds`, Docker running, `gh` authenticated, git configured) and checks each selected repo for common issues: missing `node_modules`, stale lockfiles, outdated federated types (`src/@types/remotes/`), uncommitted changes on `dev`. Outputs a summary with actionable fix suggestions. Can be run after branch switches or after pulling to catch stale state early.

**Priority:** HIGH -- "Type errors after branch switch" and "Module Federation type mismatches" are documented as common issues in CLAUDE.md. A single command to detect and surface these problems saves significant debugging time.

**Effort:** MEDIUM -- Needs to check multiple tools and per-repo conditions. The logic is straightforward but there are many checks to implement.

**Dependencies:** `selected-repos.txt` (exists), various CLI tools.

---

### TIER 2: MEDIUM PRIORITY

These improve daily workflow quality but are not blocking other work.

---

#### 7. Cross-Repo Branch Synchronizer (`cb-git sync`)

**One-line:** Ensure a feature branch exists in all repos where it is needed, and pull latest.

**What it would do:** Given a branch name (e.g., `feature/FOLIO-123-payment-drawer`), this command checks all selected repos for that branch, creates it where missing (from `dev`), pulls latest where it exists, and reports the synchronization status. Useful when starting multi-repo work: instead of manually creating the same branch in 3-4 repos, run one command. Also useful for pulling a teammate's branch across all repos to review their work.

**Priority:** MEDIUM -- Saves time when starting multi-repo features, but the existing `cb-git checkout` partially covers this. The key addition is branch creation across repos.

**Effort:** SMALL -- Extension of existing `cb-git checkout` with `git checkout -b` fallback.

**Dependencies:** `cb-git` (exists).

---

#### 8. Automated Type Refresh (`cb-types`)

**One-line:** Run `npm run download-types` across all running frontend repos in one command.

**What it would do:** Detects which frontend repos have running dev servers (by checking Docker containers or port usage), then runs `npm run download-types` in each one. Optionally restarts containers afterward. This addresses the documented "First-Time Container Startup" issue where types are stale until all remotes are running. Can be run as a post-startup hook.

**Priority:** MEDIUM -- Type refresh is a recurring manual step. Automating it eliminates a known gotcha, especially for developers who are less familiar with the Module Federation setup.

**Effort:** SMALL -- Shell script that iterates repos, checks for running containers, and runs the command.

**Dependencies:** `mfd-docker-frontend` running, `selected-repos.txt` (exists).

---

#### 9. Test Runner Skill for Multi-Repo Context (`/test-affected`)

**One-line:** Run tests only in repos affected by the current set of uncommitted changes.

**What it would do:** Scans all selected repos for uncommitted changes (using `cb-git changes` logic), identifies the appropriate test command for each repo (Jest, Vitest, PHPUnit, Biome -- per the build tools table in CLAUDE.md), and runs tests only in affected repos. For frontend repos, it can optionally run only tests for changed files using `--findRelatedTests`. Outputs a unified pass/fail summary. This prevents the "did I break anything in other repos?" anxiety during cross-repo work.

**Priority:** MEDIUM -- Valuable for confidence during multi-repo changes. Currently, developers must manually navigate to each repo and run tests.

**Effort:** MEDIUM -- Needs to know the test command per repo (can be derived from `package.json` scripts or `CLAUDE.md` build tools table). Running tests and aggregating results adds complexity.

**Dependencies:** `cb-git` (exists), per-repo test configurations.

---

#### 10. Chrome-Based Test Reservation Creator (`/test-reservation`)

**One-line:** Create a test reservation on staging using chrome-in-chrome browser automation.

**What it would do:** Navigates to the staging environment's new reservation form, fills in test data (source, dates, room type), progresses through the 5-step wizard (Availability, Details, Guests, Add-ons, Payment -- stopping before payment entry for security), and creates a draft reservation. Uses the chrome-in-chrome MCP integration which has been confirmed working (investigation 10). The skill would parameterize the property, dates, and room type.

**Priority:** MEDIUM -- Test reservation creation is a frequent manual task. The Chrome integration is confirmed viable. However, the payment step requires manual intervention, limiting full automation.

**Effort:** MEDIUM -- Multi-step browser automation with form filling. The element identification works (investigation 10 confirmed 79 interactive elements on the reservation page), but the multi-step wizard flow needs careful sequencing.

**Dependencies:** Chrome integration (confirmed working), staging access (exists).

---

#### 11. Daily Dev Environment Startup Script (`cb-start`)

**One-line:** Start the full local development environment with one command.

**What it would do:** Orchestrates the startup sequence: (1) start Docker Desktop if not running, (2) start the MFD backend (`bin/mfd start`), (3) start the frontend Docker containers via `mfd-docker-frontend`, (4) wait for all services to be healthy, (5) run type refresh across frontend repos, (6) open the browser to the local dev URL. Configurable via `.env` to specify which apps to start locally vs. remotely. Also provides `cb-stop` to tear everything down cleanly.

**Priority:** MEDIUM -- Starting the full dev environment involves running commands in 2-3 different repos in the right order. This is a daily task that takes 2-5 minutes manually.

**Effort:** MEDIUM -- Docker health checks, service dependency ordering, and configurable app selection add complexity.

**Dependencies:** Docker, `mfd-docker-frontend/start.sh` (exists), `bin/mfd` (exists).

---

#### 12. Jira Ticket Workflow Skill (`/ticket`)

**One-line:** View, transition, and comment on Jira tickets without leaving the terminal.

**What it would do:** Wraps the Atlassian MCP tools into a convenient skill: `/ticket FOLIO-123` shows the ticket summary, status, assignee, and recent comments. `/ticket FOLIO-123 move "In Progress"` transitions the ticket. `/ticket FOLIO-123 comment "PR created: <url>"` adds a comment. `/ticket create FOLIO "Add payment method"` creates a new ticket. This avoids context-switching to the Jira web UI for common operations during development.

**Priority:** MEDIUM -- Reduces context-switching. The Atlassian MCP tools are already available but require knowing the specific tool names and parameters.

**Effort:** SMALL-MEDIUM -- Thin wrapper skill over existing MCP tools. The main work is designing a clean CLI-like interface for the skill.

**Dependencies:** Atlassian MCP (exists and configured).

---

#### 13. Slack Channel Monitor Skill (`/slack-check`)

**One-line:** Check relevant Slack channels for messages mentioning you, your PRs, or your tickets.

**What it would do:** Reads recent messages from configured channels (e.g., `#squad_payment_proc`, `#mfd-frontend`, relevant review channels), filters for messages that mention the developer (by name or GitHub username from `.env`), reference their open PRs, or discuss their active Jira tickets. Summarizes what needs attention. Useful as a morning check alongside standup preparation.

**Priority:** MEDIUM -- Reduces the need to manually scan multiple Slack channels. Pairs well with the standup skills.

**Effort:** SMALL-MEDIUM -- Uses the Slack MCP `slack_search_public_and_private` and `slack_read_channel` tools. Channel list can be configured in `.env`.

**Dependencies:** Slack MCP (exists), `.env` config.

---

#### 14. PR Review Helper (`/review`)

**One-line:** Summarize, analyze, and provide feedback on a GitHub PR.

**What it would do:** Given a PR URL or `repo#number`, fetches the PR diff, description, and comments. Provides a structured review: summary of changes, potential issues, test coverage assessment, pattern adherence check (against the repo's CLAUDE.md coding standards), and suggested improvements. Can also check for common Cloudbeds anti-patterns (use of `any`, default exports, `data-testid` instead of `data-hook`, jQuery in React code, etc.).

**Priority:** MEDIUM -- Code review is a significant time investment. An AI-assisted first pass can catch mechanical issues and free up review time for architectural and design feedback.

**Effort:** MEDIUM -- Needs to fetch PR diff (via `gh`), parse it, and apply repo-specific rules. The repo-expert skills already contain the coding standards to check against.

**Dependencies:** `gh` CLI (exists), repo-expert skills (exist).

---

### TIER 3: LOW PRIORITY

These are valuable but can wait until higher-priority items are complete.

---

#### 15. Module Federation Dependency Graph (`cb-fed-graph`)

**One-line:** Visualize which micro-frontends depend on which shared modules.

**What it would do:** Scans all frontend repos' Webpack/Rspack configs for Module Federation `remotes` and `exposes` declarations. Builds a dependency graph showing which MFDs consume which shared modules from mfd-common, mfd-common-libs, mfd-common-permissions, etc. Outputs as text tree, DOT format (for Graphviz rendering), or Mermaid diagram. Useful for understanding blast radius of changes to shared modules: "If I change this export in mfd-common, which MFDs are affected?"

**Priority:** LOW -- Very useful for understanding impact of shared module changes, but not a daily need. Most developers know their own repo's dependencies.

**Effort:** MEDIUM -- Parsing Webpack/Rspack configs and Module Federation declarations. Output formatting.

**Dependencies:** Frontend repos cloned locally.

---

#### 16. Feature Flag Audit (`cb-flags`)

**One-line:** Find all LaunchDarkly feature flag references across all repos and check their status.

**What it would do:** Greps all repos for `FeatureFlag.`, `useFeatureFlag(`, and `PropertyFeature::` patterns. Lists every flag in use, which repos reference it, and (optionally, if LaunchDarkly API access is configured) whether the flag is enabled/disabled globally and per-environment. Useful for identifying stale flags that can be cleaned up, or for understanding which flags gate which features across the ecosystem.

**Priority:** LOW -- Feature flag hygiene is important but not urgent. This is a periodic audit tool, not a daily workflow.

**Effort:** MEDIUM -- Cross-repo grep is straightforward. LaunchDarkly API integration is optional and adds complexity.

**Dependencies:** Frontend and backend repos cloned locally. Optional: LaunchDarkly API key.

---

#### 17. Chrome-Based PBL Test Creator (`/test-pbl`)

**One-line:** Create a Pay-by-Link (PBL) from an existing reservation using browser automation.

**What it would do:** Navigates to a specified reservation's folio, creates a PBL payment link, and returns the generated URL. Uses chrome-in-chrome. The investigation (10) confirmed this is viable but hasn't been tested end-to-end.

**Priority:** LOW -- Depends on `/test-reservation` being functional first. PBL testing is important but less frequent than reservation creation.

**Effort:** MEDIUM -- Similar complexity to test-reservation. Requires navigating the folio UI.

**Dependencies:** Chrome integration (exists), a reservation to work with.

---

#### 18. UI Spot-Check Skill (`/ui-check`)

**One-line:** Screenshot a page and verify expected elements are present.

**What it would do:** Given a URL path (e.g., `/connect/reservations`), navigates to it on staging, takes a screenshot, reads the accessibility tree, and verifies a checklist of expected elements (navigation present, key buttons visible, no error banners, console clean). Can be extended with page-specific checklists. Useful as a quick smoke test after deployments.

**Priority:** LOW -- Nice to have for post-deploy verification. The Chrome integration supports all needed operations.

**Effort:** SMALL-MEDIUM -- Basic version is simple (navigate + screenshot + check for errors). Page-specific checklists add ongoing maintenance.

**Dependencies:** Chrome integration (exists).

---

#### 19. README Generator

**One-line:** Generate a comprehensive README.md for the meta-repo based on current state.

**What it would do:** Reads CLAUDE.md, `.env.example`, the skills list, the selected repos, and the folder structure to auto-generate a README.md covering: purpose, prerequisites, quick start (run `./setup`), available skills, repo layout, and links to per-repo documentation. Keeps the README in sync with actual state rather than being a manually maintained document that drifts.

**Priority:** LOW -- Helpful for onboarding but the CLAUDE.md already serves as comprehensive documentation. A README adds a human-friendly entry point.

**Effort:** SMALL -- Template-driven generation from existing data.

**Dependencies:** Settled folder structure, setup script restructuring.

---

#### 20. Repo Health Dashboard (`cb-health`)

**One-line:** Show a dashboard of repo states: branch, dirty/clean, behind remote, lockfile status, test status.

**What it would do:** Extends `cb-git status` with richer per-repo health indicators: how many commits behind `dev` or `main`, whether `package-lock.json` is clean, whether the last CI run passed (via `gh`), and whether there are stale remote types. Outputs a formatted table. Think of it as a "morning dashboard" that answers "what state is everything in?" at a glance.

**Priority:** LOW -- The existing `cb-git status` and `cb-git branches` cover the most critical information. This adds nice-to-have depth.

**Effort:** MEDIUM -- Aggregating data from git, npm, and GitHub CI APIs.

**Dependencies:** `cb-git` (exists), `gh` CLI (exists).

---

#### 21. Onboarding Walkthrough Skill (`/onboard`)

**One-line:** Interactive guided tour of the workspace for new developers.

**What it would do:** Walks a new developer through the workspace step by step: explains the meta-repo structure, shows how repos relate to each other (Module Federation diagram), demonstrates key commands (`cb-git`, skills, setup), explains the dev environment startup sequence, and offers to run setup if not already done. Think of it as an interactive README that can answer questions and adapt to the developer's role (frontend vs backend vs full-stack).

**Priority:** LOW -- Valuable for team scaling but the current team is small. Worth building when onboarding becomes a recurring need.

**Effort:** MEDIUM -- Conversational skill with branching paths. Content exists in CLAUDE.md; the skill structures it into an interactive flow.

**Dependencies:** Settled folder structure, working setup scripts.

---

## Implementation Order

Based on dependencies and value-to-effort ratios, the recommended build order is:

### Wave 1: Foundation (enables everything else)
| # | Feature | Effort | Blocks |
|---|---------|--------|--------|
| 5 | Install staged skills | Small | Nothing (standalone value) |
| 2 | Environment bootstrap wizard | Small | Wave 2 setup restructuring |
| 3 | Repo cloning helper | Small-Medium | Wave 2 setup restructuring |

### Wave 2: Setup consolidation
| # | Feature | Effort | Blocks |
|---|---------|--------|--------|
| 4 | Setup script restructuring | Medium | Clean onboarding experience |

### Wave 3: Daily workflow
| # | Feature | Effort | Blocks |
|---|---------|--------|--------|
| 1 | Cross-repo PR coordinator | Medium | Nothing (standalone value) |
| 6 | Dependency health check | Medium | Nothing (standalone value) |
| 8 | Automated type refresh | Small | Nothing (standalone value) |
| 7 | Cross-repo branch synchronizer | Small | Nothing (standalone value) |

### Wave 4: Enhanced workflows
| # | Feature | Effort | Blocks |
|---|---------|--------|--------|
| 12 | Jira ticket workflow skill | Small-Medium | Nothing |
| 13 | Slack channel monitor | Small-Medium | Nothing |
| 14 | PR review helper | Medium | Nothing |
| 9 | Test runner for affected repos | Medium | Nothing |
| 11 | Daily dev environment startup | Medium | Nothing |

### Wave 5: Testing and analysis
| # | Feature | Effort | Blocks |
|---|---------|--------|--------|
| 10 | Test reservation creator | Medium | Nothing |
| 17 | PBL test creator | Medium | Item 10 |
| 18 | UI spot-check skill | Small-Medium | Nothing |
| 15 | Module Federation dependency graph | Medium | Nothing |
| 16 | Feature flag audit | Medium | Nothing |

### Wave 6: Polish
| # | Feature | Effort | Blocks |
|---|---------|--------|--------|
| 19 | README generator | Small | Setup restructuring |
| 20 | Repo health dashboard | Medium | Nothing |
| 21 | Onboarding walkthrough | Medium | Settled structure |

---

## Features NOT Proposed (and why)

| Idea | Why Not |
|------|---------|
| **Full CI/CD pipeline** | Out of scope -- CI is managed by GitHub Actions in each repo |
| **Shared Kafka dev consumer** | Backend infrastructure concern; belongs in `mfd/` repo |
| **Global state sync across MFDs** | Architecture concern; belongs in `mfd-common` repo |
| **Auto-merge bot** | GitHub-native tooling (Mergify, branch protection) handles this better |
| **Database migration coordinator** | Single-repo concern (`mfd/bin/mfd migrations` already handles this) |
| **Performance benchmarking** | Premature optimization; no baseline established yet |

---

## Summary Statistics

| Category | Count |
|----------|-------|
| High priority | 6 |
| Medium priority | 8 |
| Low priority | 7 |
| Small effort | 5 |
| Small-Medium effort | 4 |
| Medium effort | 12 |
| Large effort | 0 |
| **Total proposed** | **21** |
