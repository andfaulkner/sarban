# Potential Experts (Skills) for the Cloudbeds Workspace

**Date:** 2026-04-02
**Status:** Proposal / Prioritized Backlog
**Context:** Comprehensive skill plan for `~/projects/cloudbeds/`, the meta-repo that orchestrates 20+ child git repos for the MFD ecosystem (PHP backend + React micro-frontends).

---

## What Already Exists

### Installed Skills (27 total)

| Skill | Type | Purpose |
|-------|------|---------|
| 20x `repo-expert-<name>` | Per-repo | Auto-generated architectural guidance for each selected repo |
| `commit` | Workflow | Quick commit with auto-generated message (haiku model) |
| `create-pr` | Workflow | PR creation with auto-generated title and description |
| `write-standup-info` | Reporting | Verbal standup from git history across all repos |
| `write-standup-info-async` | Reporting | Async standup with Jira/PR/Slack links, optional Slack posting |
| `claude-expertise` | Reference | Claude Code configuration, skills, agents, hooks, MCP reference |
| `qc` | Workflow | Alias for quick commit |
| `test-runner` | Workflow | Test runner agent |

### Staged but Not Installed (3 total, in `docs/skills-to-install/`)

| Skill | Status | Blocker |
|-------|--------|---------|
| `enrich-ticket` | Ready to install | None -- investigation 03 gave green light |
| `git-worktrees-monorepos` | Ready to install | None -- already generalized |
| `git-worktrees-payment-sdk` | Ready to install | None -- repo-specific variant |

### Skills in Child Repos (not workspace-level)

These exist inside individual repos and are available when working in that repo's context. They are **not** candidates for lifting to the workspace level because they are deeply repo-specific.

| Repo | Skills / Agents | Examples |
|------|----------------|----------|
| `mfd` | 9 skills, 9 agents | domain-architect, symfony-api-builder, fix-script-builder, mfd-translate, stripe-api, test-runner, sync-phpunit11-composer, error-handler-guide, mapi-extender, meta-agent, sqs-daemon-setup, inventory-analyzer |
| `mfd-common` | 3 agents | query-hook-creator, mutation-hook-creator, meta-agent |
| `mfd-heads-and-beds` | 4 agents | test-writer, translation-manager, pr-comments, meta-agent |
| `payment-sdk-workspaces` | 4 skills, 7 agents | claude-expertise, enrich-ticket, git-worktrees, promptpay-expert + 7 agents |
| `mfd-nextgen-components` | 1 skill | (component-related) |
| `gx-whistle-guest` | 1 skill | (repo-specific) |

### Available MCP Integrations

These MCP servers are configured and usable by any skill:

- **Atlassian** -- Jira read/write, Confluence read/write, issue search
- **Slack** -- Channel reading, message sending/scheduling, search
- **Unblocked** -- Organizational context, code history, PR context, Jira data at rest
- **claude-in-chrome** -- Full browser automation via real Chrome with existing auth
- **Puppeteer** -- Headless browser automation
- **Pencil** -- Design file (.pen) tools
- **Google Calendar** -- Calendar management

---

## Proposed Skills

Skills are grouped into tiers by priority. Each entry includes a name, what it does, priority reasoning, effort estimate, and dependencies.

---

### TIER 1: HIGH PRIORITY

These address daily workflow pain points, fill knowledge gaps that cause repeated mistakes, or enable capabilities that multiple other skills depend on.

---

#### 1. `/review-pr` -- Code Review Assistant

**One-line:** AI-assisted code review that checks PR changes against repo-specific coding standards and common anti-patterns.

**What it would do:** Given a PR URL or `repo#number`, fetches the diff, description, and existing comments via `gh`. Loads the target repo's CLAUDE.md to understand its coding standards, then analyzes the changes for: pattern violations (use of `any`, default exports, `data-testid` instead of `data-hook`, jQuery in React, single-letter variables), missing tests, untranslated strings, feature flag hygiene, and architectural concerns. Outputs a structured review with severity levels. Can also summarize what the PR does for faster understanding during review.

**Priority:** HIGH -- Code review is one of the most time-consuming daily tasks. Catching mechanical issues automatically frees up reviewer time for design and architecture feedback. The coding standards are already documented in per-repo CLAUDE.md files -- this skill operationalizes them.

**Effort:** MEDIUM -- Needs `gh` integration for fetching PR diffs, repo detection to load the right CLAUDE.md, and rule encoding for each repo's standards. The repo-expert skills already contain the standards; this skill applies them to diffs.

**Dependencies:** `gh` CLI (exists), repo-expert skills (exist), per-repo CLAUDE.md files (exist).

---

#### 2. `/vue-to-react` -- Vue to React Migration Expert

**One-line:** Guided conversion of Vue 2 components to React 18 functional components following Cloudbeds patterns.

**What it would do:** Takes a Vue SFC file path (or component name) in mfd-core as input. Reads the Vue component, its tests, its store connections, and its route registration. Produces a complete React conversion plan: the new React component (using `@cloudbeds/ui-library`, React Query, `react-hook-form`), converted tests (Vue Test Utils to React Testing Library with `data-hook` selectors), updated route registration in `REACT_MICROAPP_ROUTE_PATHS`, and Module Federation expose config. Follows the documented rules in `repos/mfd-core/.github/ai-rules-for-vue-to-react-conversion.md` and the mfd-core CLAUDE.md conventions.

**Priority:** HIGH -- Vue-to-React migration is an active, ongoing effort across mfd-core. The conversion rules are documented but applying them consistently is error-prone. Every conversion follows the same pattern: SFC to functional component, Vuex to hooks, v-directives to JSX, Stylus to Chakra, Vue Test Utils to RTL. A dedicated skill ensures consistency and catches the nuances (e.g., `{ virtual: true }` mocks, `data-hook` not `data-testid`, `type` not `interface`).

**Effort:** MEDIUM -- The conversion rules document (`ai-rules-for-vue-to-react-conversion.md`) already defines the mapping. This skill codifies those rules into an interactive workflow that reads the source component and generates the converted output.

**Dependencies:** `repos/mfd-core/.github/ai-rules-for-vue-to-react-conversion.md` (exists), mfd-core CLAUDE.md (exists), `@cloudbeds/ui-library` patterns (documented in CLAUDE.md).

---

#### 3. `/module-federation` -- Module Federation Expert

**One-line:** Expert knowledge on Webpack Module Federation patterns, troubleshooting, and cross-MFD integration specific to the Cloudbeds ecosystem.

**What it would do:** Answers questions about how modules are shared, exposed, and consumed across the MFD ecosystem. Knows the `wmfShare.ts` pattern for exposing public APIs, the federation alias conventions (`mfdCommon/Libs`, `mfdCommonPermissions/FeatureFlags`), the type generation and download pipeline (`npm run download-types`, `npm run make-types`), and the remote entry manifest system (`mfd-remotes`). Troubleshoots common issues: stale types in `src/@types/remotes/`, "Module not found" errors from federation, type mismatches after branch switches, and first-time container startup race conditions. Guides creation of new shared modules and new micro-frontend integrations.

**Priority:** HIGH -- Module Federation is the most complex and least-understood part of the frontend architecture. It spans every MFD repo. Debugging federation issues requires cross-repo knowledge that no single repo's CLAUDE.md fully covers. The "Common Issues" section of the workspace CLAUDE.md already documents three federation-related problems -- this skill provides deep expertise to resolve them and prevent new ones.

**Effort:** MEDIUM -- Requires synthesizing Module Federation patterns from CLAUDE.md, mfd-common's `wmfShare.ts` files, mfd-root's webpack config, and the mfd-remotes manifest. The knowledge exists but is scattered across repos.

**Dependencies:** CLAUDE.md (exists), mfd-common, mfd-root, mfd-remotes repos (exist).

---

#### 4. `/ticket` -- Jira Ticket Workflow

**One-line:** View, transition, and comment on Jira tickets without leaving the terminal.

**What it would do:** Wraps the Atlassian MCP tools into a clean interface: `/ticket FOLIO-123` shows summary, status, assignee, and recent comments. `/ticket FOLIO-123 move "In Progress"` transitions the ticket. `/ticket FOLIO-123 comment "PR created: <url>"` adds a comment. `/ticket FOLIO-123 link PR` auto-detects the current branch's Jira key and links the PR. Knows Cloudbeds project keys (PAYM, DIST, BOOK, PS, RES, INVENTORY, DEV, FOLIO, COMMON, HEB) and the `cloudbeds.atlassian.net` instance.

**Priority:** HIGH -- Every development task starts and ends with a Jira ticket. Developers currently context-switch to the browser for every ticket operation. The Atlassian MCP tools are already available but require knowing specific tool names and parameter formats. This skill makes them accessible via a simple command interface.

**Effort:** SMALL-MEDIUM -- Thin wrapper over existing Atlassian MCP tools. The main work is designing a clean argument parsing interface and handling the cloudId lookup.

**Dependencies:** Atlassian MCP (exists and configured).

---

#### 5. `/cross-repo-change` -- Multi-Repo Change Coordinator

**One-line:** Plan and execute a code change that spans multiple repos with coordinated branches and PRs.

**What it would do:** When a feature or fix touches multiple repos (common in the MFD ecosystem -- e.g., a new query hook in mfd-common + consumption in mfd-folio + tests in both), this skill orchestrates the workflow. It asks which repos are involved, creates a feature branch with the same name in each (from `dev`), guides the implementation in dependency order (mfd-common first, consumers second), validates that cross-repo imports are correct, and creates coordinated PRs with cross-links (e.g., "Depends on: mfd-common#456") and shared Jira ticket references. Knows the Module Federation dependency graph to suggest the right implementation order.

**Priority:** HIGH -- Cross-repo changes are the defining challenge of the MFD micro-frontend architecture. A change to mfd-common frequently requires corresponding changes in 2-5 consumer MFDs. Without coordination, developers create branches and PRs ad hoc, miss cross-links, and forget dependency ordering. This is the highest-leverage skill for the workspace specifically because it addresses a pain point that exists only at the workspace level, not within individual repos.

**Effort:** LARGE -- Requires branch management across multiple repos, understanding of Module Federation dependencies, PR creation and cross-linking, and Jira integration. Can build on the existing `cb-git` utility and `create-pr` skill.

**Dependencies:** `cb-git` (exists), `create-pr` skill (exists), `gh` CLI (exists), Atlassian MCP (exists).

---

#### 6. `/debug-env` -- Environment Diagnostics Expert

**One-line:** Diagnose and fix common development environment issues across the full MFD stack.

**What it would do:** When a developer hits a confusing error, this skill gathers diagnostic information and provides targeted fixes. It knows about: Docker container health (`bin/mfd` status), frontend container logs, federation type staleness, `node_modules` corruption, `package-lock.json` conflicts, `.env` misconfiguration, port conflicts, SSL/TLS issues with Traefik, Xdebug configuration, Kafka consumer issues, protos-php uncommitted changes errors, and `gRPC` extension problems. It reads the "Troubleshooting" sections from relevant CLAUDE.md files, checks container status, verifies tool versions (Node 18+, Docker, gh), and walks the developer through resolution steps.

**Priority:** HIGH -- Environment issues are the top time-waster for developers in this ecosystem. The CLAUDE.md files document many troubleshooting steps but they are scattered across repos. When something breaks, developers waste 15-60 minutes hunting for the right fix. A single diagnostic skill that knows all the common issues saves significant time.

**Effort:** MEDIUM -- Aggregates troubleshooting knowledge from CLAUDE.md files across all repos. Needs Docker status checks, tool version validation, and log reading capabilities.

**Dependencies:** Docker (exists), `bin/mfd` (exists), per-repo CLAUDE.md files (exist).

---

### TIER 2: MEDIUM PRIORITY

These improve specific workflows or encode specialized knowledge. Valuable but not blocking other work.

---

#### 7. `/feature-flag` -- Feature Flag Lifecycle Expert

**One-line:** Create, find, audit, and clean up LaunchDarkly feature flags across frontend and backend.

**What it would do:** Covers the full feature flag lifecycle:
- **Create:** Generates the per-file `PropertyFeature` class (backend) or `FeatureFlag` enum entry (frontend) following the documented patterns. Ensures property-scoped by default, never hard-codes `propertyId`, places files in the correct squad subdirectory.
- **Find:** Searches all repos for references to a specific flag, showing where it is checked and what it controls.
- **Audit:** Lists all flags referenced across repos, identifies flags that exist in code but may be fully rolled out (candidates for cleanup), and flags that are only partially adopted (missing from some consumer repos).
- **Clean up:** Guides removal of a flag after full rollout -- removes the feature class, all conditional checks, and dead code branches.

**Priority:** MEDIUM -- Feature flags are used extensively in both frontend and backend. The creation pattern is well-documented but has strict rules (per-file classes, property-scoped, no hard-coded IDs) that are easy to violate. The audit capability addresses technical debt from unremoved flags.

**Effort:** MEDIUM -- Creation is pattern-based (template generation). Find/audit requires cross-repo grep. Cleanup requires understanding conditional logic removal.

**Dependencies:** Per-repo CLAUDE.md files (exist, document flag patterns), backend `classes/FeatureManagement/` (exists).

---

#### 8. `/translation` -- Translation Workflow Expert

**One-line:** Find, add, and manage translation keys across the MFD frontend and backend.

**What it would do:** Handles translation operations that span both systems:
- **Frontend:** Finds existing translation keys in mfd-translations, suggests keys for new strings following naming conventions, adds keys to the correct JSON files.
- **Backend:** Adds `lang()` keys to both `application/language/MFD_BE/source.php` and `application/language/MFD_BE/en_US.php` following the documented MFD_BE pattern (value = key in source.php, human-readable text in en_US.php). Knows the `logs/` prefix convention for activity log translations.
- **Cross-system:** When a feature spans frontend and backend, ensures translation keys are consistent and added in both places.

Builds on the existing `mfd-translate` skill (in `repos/mfd/`) and `translation-manager` agent (in `repos/mfd-heads-and-beds/`) but operates at the workspace level for cross-repo consistency.

**Priority:** MEDIUM -- Translation is a frequent task that touches multiple files in specific patterns. Getting the pattern wrong (e.g., adding keys to `lang_MFD_FE.php` instead of `MFD_BE/`) causes bugs that are hard to trace. The mfd backend CLAUDE.md explicitly calls out the correct pattern, but it is easy to forget.

**Effort:** SMALL-MEDIUM -- The patterns are well-documented. The skill primarily needs to know which files to edit and the naming conventions.

**Dependencies:** mfd-translations repo (exists), mfd backend language files (exist), per-repo translation agents (exist for reference).

---

#### 9. `/kafka` -- Kafka Event Pattern Expert

**One-line:** Guide implementation of Kafka consumers, producers, and event-driven patterns in the MFD backend.

**What it would do:** Provides expert guidance for the Kafka infrastructure in `symfony-flex/src/[DomainName]/Kafka/`. Knows the handler/message patterns, the Symfony Messenger integration, SQS daemon configuration, and event serialization. Can scaffold new consumers (handler class, message class, routing config) following existing patterns. Understands the event-driven architecture decisions documented in historical context.

**Priority:** MEDIUM -- Kafka is a critical infrastructure component that newer developers find complex. The mfd repo already has an `sqs-daemon-setup` agent, but this skill would cover the broader Kafka pattern: producers, consumers, event schemas, and the DDD integration layer.

**Effort:** MEDIUM -- Requires deep reading of the Symfony Kafka infrastructure in `mfd/symfony-flex/`. The patterns exist in code but are not fully documented in the CLAUDE.md.

**Dependencies:** `repos/mfd/` (exists), `mfd` CLAUDE.md (exists), `sqs-daemon-setup` agent (exists for reference).

---

#### 10. `/migration` -- Database Migration Expert

**One-line:** Create, review, and validate database migrations following MFD's strict schema rules.

**What it would do:** Generates migration files with the correct naming convention (`{number}_{descriptive_name}.php` with class `Migration_{descriptive_name}`), auto-detecting the next migration number. Reviews existing migrations for violations of the critical schema rules: BIGINT UNSIGNED for PKs/FKs, no AUTO_INCREMENT, no AFTER/FIRST clauses, ALGORITHM=INSTANT in ALTER TABLE, and proper UNSIGNED usage. Flags violations as DANGER or WARNING with explanations. Knows that migrations require approval in the `#mfd-migration-review-process` Slack channel and can prepare the migration description for that review.

**Priority:** MEDIUM -- Migration schema rules are strict and violations can break DMS replication or cause production issues. The rules are documented in `mfd/CLAUDE.md` but are easy to forget. The mfd repo already has a `migrations/migrations.md` agent file; this skill surfaces that knowledge at the workspace level and adds validation capabilities.

**Effort:** SMALL-MEDIUM -- The rules are clearly documented. The skill needs to generate templates, validate SQL statements against rules, and auto-detect migration numbers.

**Dependencies:** `repos/mfd/` (exists), `mfd` CLAUDE.md (exists), migration agent reference (exists at `repos/mfd/.claude/agents/migrations/`).

---

#### 11. `/react-query-model` -- React Query Model Creator

**One-line:** Scaffold a new domain model with query and mutation hooks following mfd-common patterns.

**What it would do:** Given a domain name (e.g., `fiscalDocuments`) and API endpoint, scaffolds the complete model structure in mfd-common: the model directory (`src/models/fiscalDocuments/`), TypeScript types, `useQuery*` hook(s) with proper query key registration in `src/libs/api/reactQuery/keys/`, `useMutation*` hook(s) with cache invalidation, and the `wmfShare.ts` export. Follows the naming conventions: camelCase folders, PascalCase types, `useQuery*`/`useMutation*` prefixes. Ensures the new model is properly exported through the Module Federation boundary.

Builds on the existing `query-hook-creator` and `mutation-hook-creator` agents in `repos/mfd-common/` but provides the complete scaffolding at a higher level.

**Priority:** MEDIUM -- mfd-common has 48 domain models, and adding new ones is a frequent task. The pattern is consistent but involves touching 4-6 files. A scaffolding skill ensures nothing is missed (especially the query key registration and wmfShare export).

**Effort:** SMALL-MEDIUM -- The pattern is highly repetitive across the 48 existing models. Template generation is straightforward.

**Dependencies:** `repos/mfd-common/` (exists), `query-hook-creator` and `mutation-hook-creator` agents (exist for reference).

---

#### 12. `/slack-check` -- Slack Channel Monitor

**One-line:** Check relevant Slack channels for messages mentioning you, your PRs, or your tickets.

**What it would do:** Reads recent messages from configured channels (from `.env` or discovered from recent PR/Jira activity), filters for messages that mention the developer (by name or GitHub username), reference their open PRs, or discuss their active Jira tickets. Summarizes what needs attention: unread PR review requests, questions about your code, deployment notifications, migration review requests in `#mfd-migration-review-process`. Pairs well with the standup skills as a morning routine.

**Priority:** MEDIUM -- Reduces the need to manually scan multiple Slack channels. Engineers frequently miss relevant messages in busy channels.

**Effort:** SMALL-MEDIUM -- Uses Slack MCP `slack_search_public_and_private` and `slack_read_channel` tools. Channel list can be configured in `.env`.

**Dependencies:** Slack MCP (exists), `.env` config (exists).

---

#### 13. `/test-affected` -- Multi-Repo Test Runner

**One-line:** Run tests only in repos affected by current uncommitted changes.

**What it would do:** Scans all selected repos for uncommitted changes, identifies the appropriate test command for each repo (Jest, Vitest, PHPUnit, Biome -- per the build tools table in CLAUDE.md), and runs tests only in affected repos. For frontend repos, can optionally use `--findRelatedTests` to run only tests for changed files. For the PHP backend, detects whether changed files are in `tests/` or `tests-phpunit11/` and runs the correct PHPUnit variant. Outputs a unified pass/fail summary across all repos.

**Priority:** MEDIUM -- Valuable for confidence during multi-repo changes. Currently developers must navigate to each repo and run tests manually, remembering which test runner each repo uses (Jest vs Vitest vs Biome vs PHPUnit 9 vs PHPUnit 11).

**Effort:** MEDIUM -- Needs to know the test command per repo (derivable from `package.json` or CLAUDE.md build tools table). Running tests and aggregating results across repos adds complexity.

**Dependencies:** Per-repo test configurations (exist), `cb-git` (exists for change detection).

---

### TIER 3: LOW PRIORITY

These are specialized, periodic, or dependent on higher-priority work being complete.

---

#### 14. `/fed-graph` -- Module Federation Dependency Visualizer

**One-line:** Show which micro-frontends depend on which shared modules, and the blast radius of a change.

**What it would do:** Scans frontend repos' Webpack/Rspack configs for Module Federation `remotes` and `exposes` declarations. Builds a dependency graph: which MFDs consume which modules from mfd-common, mfd-common-libs, mfd-common-permissions, and mfd-common-externals. Answers questions like "If I change `mfdCommon/Components/ConfigurableTable`, which MFDs are affected?" and "What does mfd-folio import from mfd-common?" Outputs as text tree or Mermaid diagram.

**Priority:** LOW -- Valuable for understanding change impact in shared modules, but most developers know their own repo's dependencies. Useful for onboarding and for rare large-scale refactors.

**Effort:** MEDIUM -- Parsing Webpack/Rspack configs and `wmfShare.ts` files. The configs have different formats across repos (Webpack in mfd-root, Rspack in most others, Rollup in mfd-nextgen-components).

**Dependencies:** Frontend repos cloned locally.

---

#### 15. `/flag-audit` -- Feature Flag Hygiene Audit

**One-line:** Find all LaunchDarkly feature flag references across all repos and identify stale flags.

**What it would do:** Greps all repos for `FeatureFlag.`, `useFeatureFlag(`, `PropertyFeature`, and related patterns. Lists every flag in use, which repos reference it, and how it is used (gating a whole route vs. a single component vs. a backend behavior). Identifies flags that appear to be fully rolled out (always true) or dead (referenced but never evaluated). Produces a cleanup candidates report.

**Priority:** LOW -- Feature flag hygiene is important but periodic, not daily. This is an audit tool to run monthly or quarterly.

**Effort:** MEDIUM -- Cross-repo grep is straightforward. The challenge is distinguishing active flags from stale ones without LaunchDarkly API access.

**Dependencies:** Frontend and backend repos cloned locally. Optional: LaunchDarkly API key for live status.

---

#### 16. `/onboard` -- Interactive Workspace Walkthrough

**One-line:** Guided tour of the Cloudbeds workspace for developers new to the codebase.

**What it would do:** Walks a developer through the workspace step by step: explains the meta-repo structure, shows how repos relate (Module Federation diagram), demonstrates key commands (`cb-git`, skills, setup), explains the dev environment startup sequence, and offers to run setup if not already done. Adapts based on the developer's role: frontend-focused devs get more detail on Module Federation and the MFD component lifecycle; backend-focused devs get more detail on Symfony DDD patterns and Kafka; full-stack devs get the complete picture.

**Priority:** LOW -- Valuable for team scaling and onboarding. The current team is small and knows the ecosystem. Worth building when onboarding becomes a recurring need.

**Effort:** MEDIUM -- Conversational skill with branching paths. Content exists across CLAUDE.md files; the skill structures it into an interactive flow.

**Dependencies:** Settled workspace structure, working setup scripts.

---

#### 17. `/hotfix` -- Hotfix Workflow Expert

**One-line:** Guide the hotfix upward-merge workflow, including conflict resolution for `merge/` port branches.

**What it would do:** When a hotfix needs to be created or a hotfix merge PR has conflicts, this skill walks through the correct process. Critically, it enforces the "never rebase merge/ port branches" rule documented in `mfd/CLAUDE.md` -- a rule that is easy to forget and catastrophic to violate (it breaks merge topology and risks duplicate/lost commits). The skill detects when you are on a `merge/*/into/*` branch and blocks rebase attempts, provides the correct conflict resolution commands (`git merge origin/<target>` into the port branch), and explains why.

**Priority:** LOW -- Hotfixes are infrequent but high-stakes. The consequence of getting the merge topology wrong is severe. However, the frequency is low enough that a reference in CLAUDE.md may suffice.

**Effort:** SMALL -- The workflow is well-documented in `mfd/CLAUDE.md`. The skill adds guardrails and interactive guidance.

**Dependencies:** `repos/mfd/` CLAUDE.md (exists, documents the workflow).

---

#### 18. `/symfony-endpoint` -- Symfony API Endpoint Builder

**One-line:** Scaffold a new Symfony API endpoint with DDD layers following MFD patterns.

**What it would do:** Generates the full stack for a new API endpoint in `mfd/symfony-flex/`: controller, DTO (request/response), service, repository, schema definition, and route configuration. Follows the established patterns documented in `symfony-flex/README.md` and the `symfony-api-builder` skill already in the mfd repo. This workspace-level version would add cross-cutting concerns: Kafka event emission, feature flag gating, and API documentation registration.

**Priority:** LOW -- The mfd repo already has a `symfony-api-builder` skill that covers this well at the repo level. A workspace-level version adds marginal value unless the endpoint involves cross-repo integration (e.g., a backend endpoint that a frontend MFD needs to consume).

**Effort:** MEDIUM -- The mfd repo's skill handles the core work. The workspace addition is primarily about ensuring frontend consumption is also scaffolded.

**Dependencies:** `repos/mfd/.claude/skills/symfony-api-builder/` (exists).

---

#### 19. `/test-reservation` -- Chrome-Based Test Reservation Creator

**One-line:** Create a test reservation on staging using browser automation.

**What it would do:** Navigates to the staging environment's new reservation form via chrome-in-chrome, fills in test data (source, dates, room type), progresses through the 5-step wizard (Availability, Details, Guests, Add-ons -- stopping before payment), and creates a draft reservation. Parameterized for property, dates, and room type. Investigation 10 confirmed the Chrome integration can identify all 79 interactive elements on the reservation page.

**Priority:** LOW -- Test reservation creation is manual but not frequent enough to justify high priority. The payment step limitation (cannot automate for security) means the workflow is only partially automated.

**Effort:** MEDIUM -- Multi-step browser automation with form filling. Requires careful sequencing through the wizard steps.

**Dependencies:** chrome-in-chrome MCP (exists, confirmed working in investigation 10).

---

#### 20. `/ui-check` -- Visual Smoke Test

**One-line:** Screenshot a page and verify expected elements are present.

**What it would do:** Given a URL path, navigates to staging via chrome-in-chrome, takes a screenshot, reads the accessibility tree, and verifies a checklist: navigation present, key buttons visible, no error banners, console clean (no uncaught errors). Can maintain page-specific checklists that evolve over time.

**Priority:** LOW -- Nice to have for post-deploy verification. Basic and useful but not addressing a significant pain point.

**Effort:** SMALL-MEDIUM -- Basic version is simple (navigate, screenshot, check for errors). Page-specific checklists add maintenance.

**Dependencies:** chrome-in-chrome MCP (exists).

---

## Skills NOT Proposed (and why)

| Idea | Why Not |
|------|---------|
| **Per-repo test runners** | Already exist inside repos (mfd has test-runner, mfd-heads-and-beds has test-writer) |
| **Query/mutation hook creators** | Already exist as agents in mfd-common -- `/react-query-model` (#11) elevates this to workspace level |
| **Meta-agent / agent creator** | Already exists in mfd and mfd-heads-and-beds repos |
| **Stripe API helper** | Exists in mfd repo (`stripe-api` skill) -- too payment-specific for workspace level |
| **Fix script builder** | Exists in mfd repo -- deeply backend-specific |
| **SQS daemon setup** | Exists in mfd repo as agent -- too infrastructure-specific |
| **Inventory analyzer** | Exists in mfd repo -- deeply domain-specific |
| **Promptpay expert** | Exists in payment-sdk -- too payment-specific |
| **Docker Compose management** | mfd's `bin/mfd` wrapper already handles this; duplicating knowledge adds confusion |
| **CI/CD pipeline skills** | CI is GitHub Actions in each repo -- modifying pipelines is infrequent and repo-specific |
| **Performance benchmarking** | No baseline established; premature |

---

## Summary and Prioritized Implementation Plan

### Wave 1: Immediate High-Value Skills

These can be built independently and provide standalone value immediately.

| # | Skill | Effort | Type |
|---|-------|--------|------|
| 4 | `/ticket` | Small-Medium | Workflow (MCP wrapper) |
| 6 | `/debug-env` | Medium | Diagnostic |
| 3 | `/module-federation` | Medium | Knowledge/troubleshooting |

**Rationale:** `/ticket` is the fastest to build (MCP wrapper) with the highest daily usage frequency. `/debug-env` addresses the top time-waster. `/module-federation` fills the biggest knowledge gap in the ecosystem.

### Wave 2: Development Workflow Skills

These directly accelerate code writing and review.

| # | Skill | Effort | Type |
|---|-------|--------|------|
| 1 | `/review-pr` | Medium | Code quality |
| 2 | `/vue-to-react` | Medium | Migration |
| 5 | `/cross-repo-change` | Large | Coordination |

**Rationale:** `/review-pr` and `/vue-to-react` address ongoing repetitive tasks. `/cross-repo-change` is the highest-leverage workspace-specific skill but also the most complex to build.

### Wave 3: Specialized Knowledge Skills

These encode expert knowledge that is currently scattered or tribal.

| # | Skill | Effort | Type |
|---|-------|--------|------|
| 7 | `/feature-flag` | Medium | Lifecycle management |
| 8 | `/translation` | Small-Medium | Cross-system workflow |
| 10 | `/migration` | Small-Medium | Backend workflow |
| 11 | `/react-query-model` | Small-Medium | Scaffolding |

**Rationale:** These skills codify specific patterns that have strict rules and are easy to get wrong. They provide guardrails alongside generation.

### Wave 4: Communication and Testing

| # | Skill | Effort | Type |
|---|-------|--------|------|
| 12 | `/slack-check` | Small-Medium | Communication |
| 13 | `/test-affected` | Medium | Testing |
| 9 | `/kafka` | Medium | Backend knowledge |

### Wave 5: Specialized and Periodic Tools

| # | Skill | Effort | Type |
|---|-------|--------|------|
| 14 | `/fed-graph` | Medium | Analysis |
| 15 | `/flag-audit` | Medium | Audit |
| 16 | `/onboard` | Medium | Onboarding |
| 17 | `/hotfix` | Small | Workflow |
| 18 | `/symfony-endpoint` | Medium | Scaffolding |
| 19 | `/test-reservation` | Medium | Testing |
| 20 | `/ui-check` | Small-Medium | Testing |

---

## Summary Statistics

| Category | Count |
|----------|-------|
| High priority | 6 |
| Medium priority | 7 |
| Low priority | 7 |
| Small effort | 1 |
| Small-Medium effort | 6 |
| Medium effort | 11 |
| Large effort | 1 |
| Knowledge / Reference | 5 |
| Workflow / Coordination | 6 |
| Scaffolding / Generation | 4 |
| Diagnostic / Testing | 5 |
| **Total proposed** | **20** |

---

## Relationship to Existing Investigation: Features and Scripts (#12)

Investigation 12 (`12-potential-features-and-scripts.md`) covers scripts and tools. Some proposals overlap:

| This Document (Skills) | Investigation 12 (Scripts) | Relationship |
|------------------------|---------------------------|--------------|
| `/ticket` (#4) | Jira Ticket Workflow (#12) | Same concept -- skill is the right form factor |
| `/cross-repo-change` (#5) | Cross-Repo PR Coordinator (#1) | Complementary -- skill handles the full workflow, script handles the git mechanics |
| `/debug-env` (#6) | Dependency Health Check (#6) | Complementary -- skill provides interactive diagnosis, script provides automated check |
| `/slack-check` (#12) | Slack Channel Monitor (#13) | Same concept |
| `/test-affected` (#13) | Test Runner for Affected Repos (#9) | Same concept |
| `/review-pr` (#1) | PR Review Helper (#14) | Same concept |

The general pattern: **scripts** (`cb-git`, `cb-check`) are best for automated, non-interactive operations that can be piped or cron'd. **Skills** are best for interactive, knowledge-intensive workflows that benefit from Claude's reasoning (code review, migration guidance, troubleshooting). In overlapping cases, the skill wraps or extends the script.
