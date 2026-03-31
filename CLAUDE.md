# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository Overview

This is the Cloudbeds MyFrontDesk (MFD) micro-frontend ecosystem. It contains multiple repositories that work together using Webpack Module Federation to create a cohesive application. Each `mfd-*` repository is a separate micro-frontend that can be developed and deployed independently.

## Development Environment Setup

### Prerequisites
- Docker and Docker Compose
- Node.js (v18+)
- GitHub CLI for authentication
- Configure npm for `@cloudbeds` scoped packages:
  ```bash
  npm config set @cloudbeds:registry https://npm.pkg.github.com
  npm config set //npm.pkg.github.com/:_authToken YOUR_GITHUB_TOKEN
  ```

### Starting Development
Use `mfd-docker-frontend` to orchestrate the development environment:
```bash
cd mfd-docker-frontend
./start.sh                                    # Interactive menu to select apps
./start.sh mfd-root mfd-remotes mfd-common   # Start specific apps
./setup.sh                                    # Configure which apps to run locally
```

### Loading in Browser
Set the cookie in browser devtools to load local frontend:
```javascript
document.cookie = 'front_url=https://mfd-root.cloudbeds-local.com/app.js'
```

## Common Commands (All MFD Projects)

| Command | Description |
|---------|-------------|
| `npm start` / `npm run serve` | Start development server with Rspack DevServer |
| `npm run build` | Production build |
| `npm run lint` | Run ESLint |
| `npm run lint:fix` | Auto-fix linting issues |
| `npm run lint:ts` | TypeScript type checking (`tsc --noEmit`) |
| `npm test` | Run Jest tests |
| `npm run test:coverage` | Run tests with coverage |
| `npm run test:coverage:changes` | Coverage for files changed since `dev` branch |
| `npm run download-types` | Download federated types from remote entries |

### Project-Specific Commands

**mfd-nextgen-components (UI Library):**
- `npm run storybook` - Start Storybook on port 6006
- `npm run build-watch` - Watch mode for library builds
- Uses Vitest instead of Jest: `npm test` runs Vitest

**mfd-remotes:**
- `npm start` - Start manifest server with nodemon

## Architecture

### Module Federation Structure

```
mfd-root (Shell Host)
    ├── mfd-common (Shared modules, utilities, components)
    │       ├── mfd-translations (i18n strings)
    │       ├── mfd-common-externals (Shared external libraries)
    │       └── mfd-common-permissions (Feature flags, permissions)
    │
    ├── mfd-core (Legacy Vue.js monolith, gradual React migration)
    ├── mfd-folio (Folio/payment drawers and modals)
    ├── mfd-payments (Payment portal and configuration pages)
    └── [other mfd-* micro-frontends]
```

### Key Shared Dependencies (via mfd-common)
- `@cloudbeds/ui-library` - Chakra UI-based component library (Nebula theme)
- `@tanstack/react-query` - Data fetching and caching
- `react-hook-form` - Form management
- `date-fns` / `date-fns-tz` - Date utilities
- `react-dnd` - Drag and drop
- `@tanstack/react-table` - Table components

### Import Patterns for Module Federation
```typescript
// From mfd-common (most common shared imports)
import { useQuery } from 'mfdCommon/Libs';
import { SomeComponent } from 'mfdCommon/Components';
import { SomeModel } from 'mfdCommon/Models';

// From mfd-common-permissions
import { FeatureFlag, useFeatureFlag } from 'mfdCommonPermissions/FeatureFlags';
import { useUserPermissions } from 'mfdCommonPermissions/UserPermissions';

// UI Library
import { Button, Box, Text } from 'mfdCommon/ui-library';
// or directly
import { Button } from '@cloudbeds/ui-library';
```

## Code Standards

### TypeScript
- **NEVER use `any` type** - Use `unknown` for uncertain types
- **Use `type` over `interface`** for all type definitions
- **No single-letter variable names** - Use descriptive names (`item` not `i`, `event` not `e`)
- Generated `.d.ts` files in `src/@types/remotes/` are auto-generated - never edit manually

### Naming Conventions
- **Model folders**: camelCase (`fiscalDocuments`, `cashDrawers`)
- **Query hooks**: `useQuery*` prefix (`useQueryInvoicingSettings`)
- **Mutation hooks**: `useMutation*` prefix (`useMutationUpdateSettings`)
- **Types/interfaces**: PascalCase (`InvoicingSettings`, `ApiResponse`)
- **Feature flags**: PascalCase with domain prefix (`FeatureFlag.AccountingFiscalDocuments`)

### React Patterns
- Import React hooks directly: `import { useState } from 'react'`
- Never call hooks conditionally
- Use `satisfies` keyword with form field names for type safety
- Use Nebula color scheme names: `fog` (gray), `mint` (green), `lightning` (blue), `dusk` (red), `solar` (yellow)

### Code Style
- Named exports over default exports
- Prefer spread with nullish coalescing: `[...(items ?? [])]` over ternaries
- Use optional chaining and nullish coalescing over nested conditionals
- Write concise, self-documenting code - minimize comments

## Testing

### Test Setup Pattern
```typescript
import { mockMfdCommonLibs } from '@cloudbeds/mfd-common-mocks';

jest.mock('mfdCommon/Libs', () => ({
  ...mockMfdCommonLibs,
  // Custom overrides
}), { virtual: true });
```

### Running Single Tests
```bash
npm test -- path/to/test.test.ts           # Jest
npx vitest run src/components/Button       # Vitest (ui-library)
```

## Feature Flags and Permissions

Feature flags are managed via LaunchDarkly and accessed through `mfd-common-permissions`:

```typescript
import { FeatureFlag, useFeatureFlag } from 'mfdCommonPermissions/FeatureFlags';

// In a component
const isEnabled = useFeatureFlag(FeatureFlag.AccountingFiscalDocuments);

// Multiple flags (all must be enabled)
const allEnabled = useFeatureFlag([
  FeatureFlag.AccountingFiscalDocuments,
  FeatureFlag.AccountingNightAudit
]);
```

## Repository-Specific Notes

### mfd-common
- Central hub for shared code across all micro-frontends
- **DO NOT run `npm run serve`** - dev server runs in Docker from `mfd-docker-frontend`
- Use `npm run make-types` to generate types for other MFDs to consume
- Query keys are centralized in `src/libs/api/reactQuery/keys/`

### mfd-core
- Legacy Vue.js 2.6 application being migrated to React
- Uses both Vue (legacy) and React (new features)
- **Never use jQuery in new code**
- Prefer React for new features

### mfd-nextgen-components (@cloudbeds/ui-library)
- Published to GitHub Package Registry as `@cloudbeds/ui-library`
- Uses Rollup for library build, Vitest for testing
- Storybook for component development and documentation
- Follow conventional commits for automatic releases:
  - `fix:` = PATCH, `feat:` = MINOR, `BREAKING CHANGE:` = MAJOR

### mfd-folio
- Folio-related drawers and modals (payments, charges, fiscal documents)
- All forms use React Hook Form with `FormProvider` pattern
- Features are self-contained in `/src/features/`

### mfd-payments
- Payment portal and payment configuration pages
- Stripe integration components

### mfd-remotes
- Express server managing remote entry manifests
- Run with `npm start` to serve local manifests for development

### mfd-translations
- Hosts translation strings and i18n utilities
- Loaded by mfd-common at runtime
- Lang files in `/lang/` directory

### mfd-heads-and-beds
- Micro-frontend for reservation and guest management (Reservation page)
- Exposes components via module federation: `HeadsAndBedsRoutes`, `ReservationDetailsDrawer`, `GuestProfileDrawer`, `ReservationStatusSelect`, `FiscalDocuments`
- Uses custom `ConfigurableTable` system (not `@tanstack/react-table`) with `ConfigurableTableProvider`
- Path alias: `@/` maps to `src/`
- Features are self-contained in `/src/features/`

### mfd-modules
- Micro-frontend containing React modules and modals
- Uses `BaseModal` from `mfdCommon/Portal` for consistent modal structure
- Supports two modal types: Route Modals (path-based) and Component Modals (programmatic)
- Modals are exported as arrays with `path`/`element` (route) or `id`/`component` (component) properties
- Uses zustand for local state management

### mfd-common-libs
- Common libraries shared across micro-frontends
- **cookieManager**: Cookie utilities with `CookieManager.ts` and `useSetupCookieManager` hook
- **drawerManager**: Drawer state management using URL query strings and localStorage
- **monitoringManager**: Centralized analytics and monitoring (Datadog, Grafana Faro)
- **globalEvents**: Global event broadcasting and listening for cross-module communication

### payment-tokenization (in payment-sdk-workspaces)
- PCI-compliant card tokenization library (`@cloudbeds/payment-tokenization`)
- Located at `payment-sdk-workspaces/packages/payment-tokenization`
- Uses secure iframe for card data collection (PCI compliance requirement)
- Built with Webpack (not RSpack) - `npm run build` for production, `npm run demo` for dev server
- Uses Chakra UI, react-hook-form, zustand, and i18next
- Part of the payment-sdk-workspaces monorepo (npm workspaces + Turborepo)
- See `payment-sdk-workspaces/CLAUDE.md` for full monorepo documentation

## Git Workflow

- `dev` branch - Development (deploys to dev environment)
- `main` branch - Release (deploys to stage/prod)
- Feature branches: `feature/JIRA-123-description`
- Defect branches: `defect/JIRA-456-description`

### Commit Messages
Follow conventional commits format:
```
type(scope): JIRA-ID description

feat(folio): FOLIO-123 add payment method selector
fix(common): COMMON-456 resolve race condition in query cache
```

## Common Issues

### Type Errors After Branch Switch
Run `npm run download-types` to refresh federated type definitions.

### Module Federation Type Mismatches
If seeing type errors from remote modules, ensure:
1. Remote is running and accessible
2. Run `npm run download-types` in the consumer
3. Check `src/@types/remotes/` for stale types

### First-Time Container Startup
When running containers for the first time, webpack tries to fetch types from remotes that may not be ready. Restart containers once all services are up.
