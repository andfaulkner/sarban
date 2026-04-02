# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Overview

This directory contains the Cloudbeds MyFrontDesk (MFD) ecosystem — both the **PHP backend monolith** and the **React micro-frontend ecosystem**. The micro-frontends use Webpack Module Federation to compose a single application, while the backend is a hybrid CodeIgniter/Symfony PHP application.

All git repositories live under the **`repos/`** subdirectory (e.g., `repos/mfd/`, `repos/mfd-common/`, `repos/mfd-docker-frontend/`). Project-level documentation lives in `docs/`.

Each sub-repository has its own CLAUDE.md with detailed, repo-specific guidance. This file covers the cross-cutting concerns and "big picture."

## Two Systems, One Product

### MFD Backend (`repos/mfd/`)
A PHP 8.2+ property management system transitioning from CodeIgniter 3.x to Symfony 5.x with DDD patterns. Uses Kafka for event-driven messaging. All development commands go through the `bin/mfd` CLI wrapper — never run docker or composer directly.

See `repos/mfd/CLAUDE.md` for full backend documentation.

### MFD Frontend (micro-frontend ecosystem)
A React 18 micro-frontend architecture using Module Federation, orchestrated by Docker containers via `repos/mfd-docker-frontend/`. Each `mfd-*` repo is an independently deployable micro-frontend that shares code through `mfd-common`.

## Development Environment

### Prerequisites
- Docker and Docker Compose
- Node.js (v18+)
- npm configured for `@cloudbeds` scoped packages via GitHub Package Registry

### Starting the Frontend
```bash
cd repos/mfd-docker-frontend
./start.sh                                    # Interactive menu to select apps
./start.sh mfd-root mfd-remotes mfd-common   # Start specific apps
./setup.sh                                    # Reconfigure which apps run locally
```

Apps not selected run from remote dev bundles. The `docker-compose.yml` is auto-generated based on selections.

To load local frontend in browser:
```javascript
document.cookie = 'front_url=https://mfd-root.cloudbeds-local.com/app.js'
```

Or set `FRONT_URL=https://mfd-root.cloudbeds-local.com/app.js` in `repos/mfd/secrets/.env.local` for the backend to serve local frontend automatically.

### Starting the Backend
```bash
cd repos/mfd
bin/mfd start    # Start all Docker containers
bin/mfd stop     # Stop environment
```

## Common Frontend Commands (All mfd-* Projects)

| Command | Description |
|---------|-------------|
| `npm start` / `npm run serve` | Dev server (Rspack). **Exception:** mfd-common should NOT be started directly — runs in Docker |
| `npm run build` | Production build |
| `npm run lint` | ESLint |
| `npm run lint:fix` | Auto-fix lint issues |
| `npm run lint:ts` | TypeScript type checking (`tsc --noEmit`) |
| `npm test` | Jest tests (Vitest for mfd-nextgen-components) |
| `npm test -- path/to/test.test.ts` | Run a single test file |
| `npm run test:coverage:changes` | Coverage for files changed since `dev` branch |
| `npm run download-types` | Refresh federated type definitions from remote entries |

### Project-Specific Commands

**mfd-nextgen-components (@cloudbeds/ui-library):**
- `npm run storybook` — Storybook on port 6006
- `npm run build-watch` — Watch mode for library builds
- Uses **Vitest** (not Jest) and **Rollup** (not Rspack)
- `npx vitest run src/components/Button` — Run a single Vitest test

**mfd-common:**
- `npm run make-types` — Generate TypeScript types for other MFDs to consume
- `npm run check` — Full quality suite (lint + type-checking + tests)

**mfd-remotes:**
- `npm start` — Express manifest server with nodemon

**mfd-docker-frontend:**
- `make help` — List all Makefile targets
- `make upd app=heads-and-beds` — Start a single app

## Backend Commands (repos/mfd/)

| Command | Description |
|---------|-------------|
| `bin/mfd test path/to/TestFile.php` | PHPUnit 9.x tests (in `/tests/`) |
| `bin/mfd test path/to/TestFile.php --filter testCase` | Run a single test case |
| `bin/mfd phpunit --variant=11 --run tests-phpunit11/path/to/TestFile.php` | PHPUnit 11.x tests (preferred for new code) |
| `bin/mfd phpcs path/to/files.php` | Code style check (PHP_CodeSniffer) |
| `bin/mfd composer code-fix` | Auto-fix code style |
| `bin/mfd phpstan path/to/files.php` | Static analysis (PHPStan) |
| `bin/mfd migrations` | Run pending database migrations |
| `bin/mfd xdebug on/off` | Toggle Xdebug |
| `bin/mfd logs` | View container logs |

**All three quality checks must pass before committing PHP code:** phpcs, phpstan, tests.

## Architecture

### Module Federation Structure

```
mfd-root (Shell Host / Webpack)
    ├── mfd-common (Shared modules, utilities, components, React Query, routing)
    │       ├── mfd-translations (i18n strings, loaded at runtime)
    │       ├── mfd-common-externals (Shared external libraries like faker)
    │       ├── mfd-common-libs (Cookie, drawer, monitoring, global events managers)
    │       └── mfd-common-permissions (LaunchDarkly feature flags, user permissions)
    │
    ├── mfd-core (Legacy Vue 2.6 monolith, gradual React migration)
    ├── mfd-folio (Folio/payment drawers and modals)
    ├── mfd-payments (Payment portal and configuration)
    ├── mfd-heads-and-beds (Reservation and guest management)
    ├── mfd-modules (React modules and modals)
    └── [other mfd-* micro-frontends]
```

**mfd-remotes** is the Express server that serves remote entry manifests, telling the shell where to find each micro-frontend's bundle.

### How Module Federation Imports Work

Each mfd-common subdirectory exposes modules via `wmfShare.ts` files that define the public API boundary. Consumers import using federation aliases:

```typescript
// From mfd-common
import { useQuery } from 'mfdCommon/Libs';
import { SomeComponent } from 'mfdCommon/Components';
import { SomeModel } from 'mfdCommon/Models';

// From mfd-common-permissions
import { FeatureFlag, useFeatureFlag } from 'mfdCommonPermissions/FeatureFlags';

// UI Library (via mfd-common re-export or direct)
import { Button, Box } from 'mfdCommon/ui-library';
import { Button } from '@cloudbeds/ui-library';
```

Federation mocks use `{ virtual: true }`:
```typescript
jest.mock('mfdCommon/Libs', () => ({
  ...mockMfdCommonLibs,
}), { virtual: true });
```

### mfd-common Internal Organization

mfd-common is the central hub. Key directories:
- `src/models/` — Domain-specific data models with `useQuery*`/`useMutation*` hooks (48 domains)
- `src/libs/` — Shared utilities: API client, React Query setup, currency, datetime, navigation, store (Zustand)
- `src/libs/api/reactQuery/keys/` — Centralized query key management
- `src/components/` — Reusable UI components (ConfigurableTable, FormFieldsWithValidation, etc.)
- `src/features/` — Feature modules (AppLayout, Navbar, SharedStore, etc.)
- `src/shell/` — Application shell, provider stack, and routing
- `src/routes/` — Route definitions with feature flag integration

### mfd-core: Vue + React Coexistence

mfd-core is a hybrid Vue 2 / React 18 application:
- **Vue** (legacy): Class components with TypeScript decorators, Vuex, Stylus, Bootstrap 3
- **React** (new code): Functional components, React Query, `@cloudbeds/ui-library` (Chakra/Nebula)
- React components are exposed via Module Federation for other micro-frontends
- Routes listed as React are in `src/router/reactRoutes.ts` (`REACT_MICROAPP_ROUTE_PATHS`)
- **Never use jQuery in new code**
- See `repos/mfd-core/.github/ai-rules-for-vue-to-react-conversion.md` for migration patterns

### MFD Backend Architecture

The PHP backend (`repos/mfd/`) is a hybrid:
- **`/application/`** — Legacy CodeIgniter (controllers, models, migrations)
- **`/classes/`** — Modern OOP code organized by domain
- **`/symfony-flex/`** — Symfony 5.x API with DDD structure (`Domain/`, `Kafka/`)
- **`/tests/`** — PHPUnit 9.x tests; **`/tests-phpunit11/`** — PHPUnit 11.x (preferred for new code)

Key patterns: Repository pattern, service layer, Kafka event-driven messaging, LaunchDarkly feature flags. See `repos/mfd/CLAUDE.md` for coding standards, migration rules, and detailed architecture.

### Key Shared Dependencies (via mfd-common)
- `@cloudbeds/ui-library` — Chakra UI component library with Nebula theme
- `@tanstack/react-query` — Data fetching and server state caching
- `react-hook-form` — Form management
- `date-fns` / `date-fns-tz` — Date utilities
- `react-dnd` — Drag and drop
- `@tanstack/react-table` — Table components (except mfd-heads-and-beds which uses custom `ConfigurableTable`)
- `jotai` / `zustand` — Client state management

### Build Tools

| Repository | Bundler | Test Runner | Linter |
|-----------|---------|-------------|--------|
| Most mfd-* repos | Rspack (via `@cloudbeds/mfd-bundler`) | Jest | ESLint |
| mfd-root | Webpack | Jest | ESLint |
| mfd-nextgen-components | Rollup | Vitest | ESLint |
| mfd-heads-and-beds | Rspack | Jest | **Biome** (not ESLint) |
| mfd-common-externals | Rspack | Jest | **Biome** (not ESLint) |
| mfd-common-libs | Rspack | Jest | **Biome** (not ESLint) |
| mfd (backend) | N/A (PHP) | PHPUnit 9.x / 11.x | phpcs/phpstan |

## Code Standards (Frontend)

### TypeScript
- **Never use `any`** — Use `unknown` for uncertain types
- **Use `type` over `interface`** for all type definitions
- **No single-letter variable names** — Use descriptive names (`item` not `i`, `event` not `e`)
- Files in `src/@types/remotes/` are auto-generated — never edit manually

### Naming Conventions
- **Model folders**: camelCase (`fiscalDocuments`, `cashDrawers`)
- **Query hooks**: `useQuery*` prefix, **Mutation hooks**: `useMutation*` prefix
- **Types**: PascalCase (`InvoicingSettings`, `ApiResponse`)
- **Feature flags**: PascalCase with domain prefix (`FeatureFlag.AccountingFiscalDocuments`)

### React Patterns
- Named exports over default exports
- Import React hooks directly: `import { useState } from 'react'`
- Use `satisfies` keyword with form field names for type safety
- Nebula color scheme names: `fog` (gray), `mint` (green), `lightning` (blue), `dusk` (red), `solar` (yellow)
- Prefer spread with nullish coalescing: `[...(items ?? [])]` over ternaries
- Use optional chaining and nullish coalescing over nested conditionals
- Test selectors use `data-hook` (not `data-testid`)

## Feature Flags

Managed via LaunchDarkly, accessed through `mfd-common-permissions`:

```typescript
import { FeatureFlag, useFeatureFlag } from 'mfdCommonPermissions/FeatureFlags';

const isEnabled = useFeatureFlag(FeatureFlag.AccountingFiscalDocuments);

// Multiple flags (all must be enabled)
const allEnabled = useFeatureFlag([
  FeatureFlag.AccountingFiscalDocuments,
  FeatureFlag.AccountingNightAudit
]);
```

Backend feature flags: see `repos/mfd/CLAUDE.md` for the per-file `PropertyFeature` pattern.

## Git Workflow

- `dev` branch — Development (deploys to dev environment)
- `main` branch — Release (deploys to stage/prod)
- Feature branches: `feature/JIRA-123-description` or `feat/JIRA-123-description`
- Defect branches: `defect/JIRA-456-description` or `fix/JIRA-456-description`

### Commit Messages
```
type(scope): JIRA-ID description

feat(folio): FOLIO-123 add payment method selector
fix(common): COMMON-456 resolve race condition in query cache
```

**mfd-nextgen-components** uses semantic-release: `fix:` = PATCH, `feat:` = MINOR, `BREAKING CHANGE:` = MAJOR.

## Common Issues

### Type Errors After Branch Switch
Run `npm run download-types` in the affected project to refresh federated type definitions.

### Module Federation Type Mismatches
1. Ensure the remote is running and accessible
2. Run `npm run download-types` in the consumer
3. Check `src/@types/remotes/` for stale types

### First-Time Container Startup
On first run, bundlers try to fetch types from remotes that may not be ready. Restart containers once all services are up.

## Local Repository Context

All repositories are located under the `repos/` subdirectory. Different developers have different repos cloned locally. Run `.claude/setup-local-context.sh` to configure which repos you work with. This generates:

- **`.claude/local-repos.md`** — Which repos are available in this workspace
- **`.claude/repo-details.md`** — Architecture, commands, and conventions for each selected repo (read this for detailed per-repo reference)
- **`.claude/skills/repo-expert-<repo>/`** — Invoke `/repo-expert-<repo>` for repo-specific expertise

If `.claude/repo-details.md` exists, read it when you need details about a specific repository's architecture, commands, or conventions.

### MCP Server Configuration

Run `.claude/setup-mcp-config.sh` (also called by `setup-local-context.sh`) to create `.mcp.json` from the `.mcp.json.example` template. If `.mcp.json` already exists, the script prompts before overwriting and backs up the existing file to `tmp/mcp/settings/`. The template includes example configs for puppeteer (stdio) and Slack (HTTP/OAuth) MCP servers.

### Repository-Specific CLAUDE.md Files

Most sub-repositories under `repos/` have their own CLAUDE.md with detailed, repo-specific guidance. When working in a specific repo, read its CLAUDE.md first.
