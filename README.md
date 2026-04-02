# Cloudbeds MyFrontDesk (MFD) Ecosystem

Welcome to the Cloudbeds MyFrontDesk ecosystem—a modern property management system built as a scalable, distributed application with a **PHP backend monolith** and a **React micro-frontend architecture**.

This repository is a **meta-repository** containing 20 carefully selected sub-repositories that together form a complete development environment. Whether you're new to the codebase or returning after a break, this guide will get you oriented.

---

## Quick Start

### Prerequisites

- **Docker** and Docker Compose (for orchestrating services)
- **Node.js** v18+ (for frontend development)
- **npm** configured for `@cloudbeds` scoped packages via GitHub Package Registry
- **PHP 8.2+** (for backend development; optional if using Docker)

### Clone & Setup

```bash
# Clone the meta-repository (this directory)
git clone https://github.com/cloudbeds/cloudbeds.git
cd cloudbeds

# Configure your local workspace (select which repos you work with)
./.claude/setup-local-context.sh

# Set up MCP server configuration for tooling
./.claude/setup-mcp-config.sh
```

### Start Developing (5 Minutes)

**Start the Frontend:**
```bash
cd repos/mfd-docker-frontend
./start.sh                    # Interactive menu to select which micro-frontends to run locally
```

**Start the Backend:**
```bash
cd repos/mfd
bin/mfd start                # Start all Docker containers
```

**Load the Local Frontend (optional):**
```javascript
// In browser console:
document.cookie = 'front_url=https://mfd-root.cloudbeds-local.com/app.js'
```

**That's it!** The application will be available at `https://mfd.cloudbeds-local.com/` (adjust hostname as needed).

For more details, see [**CLAUDE.md**](./CLAUDE.md) or the individual repo guides below.

---

## Repository Structure

All child git repositories live under the **`repos/`** directory. Supporting documentation lives in **`docs/`**, while `scratch/` and `tmp/` remain at the top level.

### The 20 Core Repositories (under `repos/`)

#### Backend (PHP/Symfony)
- **`repos/mfd/`** — The PHP backend monolith: property management system, Kafka event-driven messaging, transitioning from CodeIgniter 3 to Symfony 5 with DDD patterns.

#### Shared Infrastructure
- **`repos/mfd-common/`** — Central hub for shared React code: domain models, API client, React Query setup, routing, and reusable UI components.
- **`repos/mfd-common-libs/`** — Shared utility libraries: cookie management, drawer manager, monitoring, global event managers.
- **`repos/mfd-common-externals/`** — Vendor libraries and external dependencies for Module Federation.
- **`repos/mfd-common-permissions/`** — Feature flag configuration (LaunchDarkly) and user permission checks.
- **`repos/mfd-translations/`** — Internationalization (i18n) strings loaded at runtime.

#### Micro-Frontend Shell & Orchestration
- **`repos/mfd-root/`** — The shell host (Webpack) that composes all micro-frontends into a single application.
- **`repos/mfd-remotes/`** — Express.js manifest server that tells the shell where to find each micro-frontend bundle.
- **`repos/mfd-docker-frontend/`** — Docker and orchestration configuration for running the frontend ecosystem locally.

#### Micro-Frontends (Feature-Based)
- **`repos/mfd-core/`** — Legacy Vue 2.6 monolith undergoing gradual migration to React. Includes most legacy routes and UI.
- **`repos/mfd-folio/`** — Folio (guest billing) drawers and pages.
- **`repos/mfd-heads-and-beds/`** — Reservation and guest management micro-frontend.
- **`repos/mfd-payments/`** — Payment portal and configuration.
- **`repos/mfd-modules/`** — Additional modules and modals (React).

#### Design System & Components
- **`repos/mfd-nextgen-components/`** (published as **`@cloudbeds/ui-library`**) — Shared React component library built on Chakra UI with Nebula theme.

#### Related Repositories
- **`repos/bookingengine-front/`** — External booking engine for hotel room reservations (React TypeScript).
- **`repos/gx-whistle-guest/`** — Next.js guest-facing application deployed on Vercel.
- **`repos/payment-sdk-workspaces/`** — Payment processing monorepo (payment orchestration SDK and plugins).
- **`repos/webpack-module-federation-types-plugin/`** — Webpack tooling for sharing types across Module Federation boundaries.
- **`repos/myfrontdesk-docker-local/`** — Local Docker Compose setup for MFD, CRM, BP, and RM services.

### High-Level Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  mfd-root (Webpack Shell)                                   │
│  ┌───────────────────────────────────────────────────────┐  │
│  │ mfd-core (Vue 2 + React)                              │  │
│  │ mfd-folio, mfd-heads-and-beds, mfd-payments, etc.     │  │
│  │                                                       │  │
│  │ ┌─────────────────────────────────────────────────┐  │  │
│  │ │ mfd-common (Shared Domain Models, UI, Routing)  │  │  │
│  │ │ ├── src/models/              (48+ domains)      │  │  │
│  │ │ ├── src/libs/                (API, routing)     │  │  │
│  │ │ ├── src/components/          (UI components)    │  │  │
│  │ │ └── src/shell/               (AppLayout, nav)   │  │  │
│  │ └─────────────────────────────────────────────────┘  │  │
│  │ ┌─────────────────────────────────────────────────┐  │  │
│  │ │ @cloudbeds/ui-library (Chakra + Nebula)        │  │  │
│  │ │ mfd-common-permissions (Feature Flags)         │  │  │
│  │ │ mfd-common-libs (Utilities)                     │  │  │
│  │ └─────────────────────────────────────────────────┘  │  │
│  └───────────────────────────────────────────────────────┘  │
│                         (Webpack Module Federation)          │
└─────────────────────────────────────────────────────────────┘
                                 ↓
             ┌──────────────────────────────┐
             │  mfd (PHP Backend)           │
             │  ├── /application/          │
             │  ├── /classes/              │
             │  ├── /symfony-flex/         │
             │  └── /tests/                │
             └──────────────────────────────┘
```

---

## Development Workflow

### Frontend Development

**Common Commands** (works in all `mfd-*` projects):

| Command | Purpose |
|---------|---------|
| `npm start` / `npm run serve` | Start Rspack dev server |
| `npm run build` | Production build |
| `npm run lint` | Run ESLint |
| `npm run lint:fix` | Auto-fix linting issues |
| `npm run lint:ts` | TypeScript type check |
| `npm test` | Run Jest tests (Vitest for mfd-nextgen-components) |
| `npm test -- path/to/test.test.ts` | Run a single test file |
| `npm run download-types` | Refresh federated type definitions |

**Project-Specific Commands:**
- **mfd-nextgen-components**: `npm run storybook` (port 6006), `npm run build-watch`
- **mfd-common**: `npm run make-types`, `npm run check` (lint + types + tests)
- **mfd-remotes**: `npm start` (Express manifest server with nodemon)
- **mfd-docker-frontend**: `make help`, `make upd app=heads-and-beds`

### Backend Development

All commands go through the `bin/mfd` CLI wrapper (never run docker or composer directly):

| Command | Purpose |
|---------|---------|
| `bin/mfd start` | Start all Docker containers |
| `bin/mfd stop` | Stop environment |
| `bin/mfd test path/to/TestFile.php` | Run PHPUnit 9.x tests |
| `bin/mfd phpunit --variant=11 --run tests-phpunit11/...` | Run PHPUnit 11.x tests (preferred) |
| `bin/mfd phpcs path/to/files.php` | Code style check (PHP_CodeSniffer) |
| `bin/mfd composer code-fix` | Auto-fix code style |
| `bin/mfd phpstan path/to/files.php` | Static analysis (PHPStan) |
| `bin/mfd migrations` | Run pending database migrations |
| `bin/mfd xdebug on/off` | Toggle Xdebug |
| `bin/mfd logs` | View container logs |

**Quality Checks:** All three must pass before committing PHP code:
```bash
bin/mfd phpcs path/to/files.php
bin/mfd phpstan path/to/files.php
bin/mfd test path/to/TestFile.php
```

### Git Workflow

**Branch Naming:**
- `dev` — Development branch (deploys to dev environment)
- `main` — Release branch (deploys to stage/prod)
- Feature: `feature/JIRA-123-description` or `feat/JIRA-123-description`
- Defect: `defect/JIRA-456-description` or `fix/JIRA-456-description`

**Commit Format:**
```
type(scope): JIRA-ID description

feat(folio): FOLIO-123 add payment method selector
fix(common): COMMON-456 resolve race condition in query cache
```

### Feature Flags

Feature flags are managed via **LaunchDarkly** and accessed through `mfd-common-permissions`:

```typescript
import { FeatureFlag, useFeatureFlag } from 'mfdCommonPermissions/FeatureFlags';

const isEnabled = useFeatureFlag(FeatureFlag.AccountingFiscalDocuments);

// Multiple flags (all must be enabled)
const allEnabled = useFeatureFlag([
  FeatureFlag.AccountingFiscalDocuments,
  FeatureFlag.AccountingNightAudit
]);
```

See `repos/mfd/CLAUDE.md` for backend feature flag patterns (per-file `PropertyFeature`).

### Module Federation for Micro-Frontends

Each `mfd-*` repo is an independently deployable micro-frontend that imports shared code via federation aliases:

```typescript
// From mfd-common
import { useQuery } from 'mfdCommon/Libs';
import { SomeComponent } from 'mfdCommon/Components';

// From mfd-common-permissions
import { FeatureFlag, useFeatureFlag } from 'mfdCommonPermissions/FeatureFlags';

// From @cloudbeds/ui-library (Chakra + Nebula)
import { Button, Box } from '@cloudbeds/ui-library';
```

**Mocking in tests:**
```typescript
jest.mock('mfdCommon/Libs', () => ({
  ...mockMfdCommonLibs,
}), { virtual: true });
```

---

## For More Details

### Project Documentation

- **[CLAUDE.md](./CLAUDE.md)** — Comprehensive guide to the ecosystem, architecture decisions, and cross-cutting concerns.
- **Individual repo CLAUDE.md files** — Each `repos/mfd-*` repository has its own detailed CLAUDE.md. Check `.claude/repo-details.md` for a summary of all repos.

### Setup & Configuration

- **`.claude/setup-local-context.sh`** — Configure which repositories you work with locally. Generates `.claude/local-repos.md` and `.claude/repo-details.md`.
- **`.claude/setup-mcp-config.sh`** — Set up MCP server configuration (Puppeteer, Slack, etc.) from `.mcp.json.example`.
- **`.claude/local-repos.md`** — Auto-generated list of active repositories in your workspace.
- **`.claude/repo-details.md`** — Architecture, commands, and conventions for each selected repo (read when you need detailed per-repo reference).

### Investigation & Research

- **`docs/investigations/`** — Past research, problem-solving docs, and architectural decisions.
- **`docs/skills-to-install/`** — Custom Claude Code skills for common tasks.

### CLI Skills

Use the `/` slash command to invoke skills for common tasks:

- `/commit` — Quick commit (stages all changes and commits)
- `/create-pr` — Create a pull request with auto-generated description
- `/repo-expert-<repo>` — Invoke repo-specific expertise (e.g., `/repo-expert-mfd-common`)
- `/test-runner` — Run tests across the ecosystem
- `/write-standup-info` — Generate daily standup write-ups

---

## Common Tasks

### Starting Your Day

1. Ensure Docker is running and latest images are pulled
2. Start the backend: `cd repos/mfd && bin/mfd start`
3. Start the frontend: `cd repos/mfd-docker-frontend && ./start.sh`
4. Load the local frontend in browser (if needed): `document.cookie = 'front_url=https://mfd-root.cloudbeds-local.com/app.js'`
5. Check `.claude/repo-details.md` to review recent changes in repos you work with

### Running Tests

**Frontend (all mfd-* projects):**
```bash
npm test                      # All tests
npm test -- src/MyFile.test.ts  # Single file
npm run test:coverage:changes # Coverage for changes since dev branch
```

**Backend (repos/mfd/):**
```bash
bin/mfd test path/to/TestFile.php
bin/mfd test path/to/TestFile.php --filter testCase
```

### Creating a Pull Request

```bash
# Make changes in your branch
git checkout -b feature/JIRA-123-description

# Commit using the skill
/commit

# Create PR with auto-generated description
/create-pr
```

### Debugging Issues

- **Type mismatches after branch switch?** → `npm run download-types` to refresh federated types
- **Module Federation errors?** → Ensure all remotes are running (`npm start` in affected repos)
- **Container startup issues?** → Containers try to fetch types before services are ready. Restart once all services are up.

### Viewing Logs

**Backend:**
```bash
cd repos/mfd
bin/mfd logs              # All containers
bin/mfd logs <container>  # Specific container (php, mysql, etc.)
```

**Frontend:**
- Check browser console (F12)
- Check Docker logs for each container

---

## Resources

### Communication & Tracking

- **[Jira (Cloudbeds.atlassian.net)](https://cloudbeds.atlassian.net)** — Issue tracking, sprint planning, and team collaboration
- **[GitHub Organization](https://github.com/cloudbeds)** — Source code, pull requests, and release notes
- **Slack Channels** — Ask in `#engineering` or `#mfd-frontend` for team-specific channels

### Code Standards & Conventions

**TypeScript:**
- Never use `any` — use `unknown` for uncertain types
- Use `type` over `interface` for all type definitions
- No single-letter variable names (`item` not `i`, `event` not `e`)

**React:**
- Named exports over default exports
- Use `satisfies` keyword with form field names for type safety
- Nebula color scheme: `fog` (gray), `mint` (green), `lightning` (blue), `dusk` (red), `solar` (yellow)
- Test selectors use `data-hook` (not `data-testid`)

**PHP (Backend):**
- Follow PSR standards (enforced by phpcs)
- Use DDD patterns in new code (see `repos/mfd/CLAUDE.md`)
- Prefer newer PHPUnit 11.x for new tests

### Build Tools by Repository

| Repository | Bundler | Test Runner | Linter |
|-----------|---------|-------------|--------|
| Most mfd-* | Rspack | Jest | ESLint |
| mfd-root | Webpack | Jest | ESLint |
| mfd-nextgen-components | Rollup | Vitest | ESLint |
| mfd-heads-and-beds | Rspack | Jest | **Biome** |
| mfd-common-externals | Rspack | Jest | **Biome** |
| mfd-common-libs | Rspack | Jest | **Biome** |
| mfd (backend) | N/A | PHPUnit 9.x / 11.x | phpcs / phpstan |

### Learning Resources

- **Vue → React Migration Guide** — See `repos/mfd-core/.github/ai-rules-for-vue-to-react-conversion.md`
- **Shared Dependencies** — React Query, Chakra UI, react-hook-form, date-fns, react-dnd, Zustand
- **API Documentation** — Check `repos/mfd-common/src/libs/api/` for client setup; `repos/mfd/symfony-flex/` for backend endpoints

---

## Need Help?

1. **Check CLAUDE.md files** — Start with `./CLAUDE.md` or the repo-specific guides
2. **Search `docs/investigations/`** — Past solutions and architectural decisions
3. **Use `/repo-expert-<repo>`** — Get repo-specific expertise on any micro-frontend
4. **Run `.claude/setup-local-context.sh`** — Ensure your workspace is configured correctly
5. **Ask the team** — Slack channels and Jira are your best resources

---

**Last Updated:** April 2026  
**Main Repository:** [cloudbeds/cloudbeds](https://github.com/cloudbeds/cloudbeds)  
**Current Branches:** `dev` (development) and `main` (release)
